"""Messages that leave the engine: mail through the configured server, and Microsoft Teams webhooks."""
from __future__ import annotations

import asyncio
import html
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from urllib.parse import urlsplit

import httpx

from . import net
from .crypto import SecretBox
from .db import Database

ADDRESS = re.compile(r"^[^@\s,;<>\"\\]{1,64}@[^@\s,;<>\"\\]{1,190}\.[^@\s.,;<>\"\\]{2,}$")
SECURITY = ("starttls", "tls", "none")
# Teams "Workflows" webhooks and the older connector ones. A webhook address is a credential and this is the only
# kind of host it may name, so a channel cannot be used to post to anything else.
TEAMS_HOSTS = (".webhook.office.com", ".logic.azure.com", ".api.powerplatform.com", ".powerautomate.com",
               ".logic.azure.us", ".webhook.office365.us")
TEAMS_LIMIT = 18_000


class NotifyError(Exception):
    pass


def check_teams_url(url: str) -> str:
    url = url.strip()
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname or parts.username or not parts.hostname.lower().endswith(TEAMS_HOSTS):
        raise NotifyError("Paste the webhook address Teams gave you. It starts with https:// and is on a Microsoft host "
                          "such as …logic.azure.com or …webhook.office.com")
    return url


def check_addresses(raw: list[str]) -> list[str]:
    out = list(dict.fromkeys(a.strip().lower() for a in raw if a.strip()))
    bad = [a for a in out if not ADDRESS.match(a)]
    if bad or not out:
        raise NotifyError(f"Not an email address: {bad[0][:80]}" if bad else "Enter at least one email address")
    return out[:20]


class Mailer:
    """The installation's mail server, configured by whoever runs it (Settings, Sign-in and mail)."""

    def __init__(self, db: Database, box: SecretBox):
        self.db, self.box = db, box

    def config(self) -> dict:
        return self.db.get_setting("mail")["value"]

    @property
    def ready(self) -> bool:
        return bool(self.config().get("host"))

    def save(self, host: str, port: int, security: str, user: str, sender: str, password: str | None) -> None:
        if security not in SECURITY:
            raise NotifyError(f"security must be one of: {', '.join(SECURITY)}")
        if not ADDRESS.match(sender):
            raise NotifyError("The sender must be an email address")
        if password and security == "none":
            raise NotifyError("A password is only sent over an encrypted connection. Choose STARTTLS or TLS")
        stored = self.db.get_setting("mail")
        same_server = stored["value"].get("host") == host        # a stored password never goes to another server
        secret = self.box.encrypt(password) if password else stored["secret_enc"] if password is None and same_server else ""
        self.db.set_setting("mail", {"host": host, "port": port, "security": security, "user": user, "from": sender}, secret)

    def _deliver(self, cfg: dict, password: str, message: EmailMessage) -> None:
        context = ssl.create_default_context()
        smtp = (smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=20, context=context) if cfg["security"] == "tls"
                else smtplib.SMTP(cfg["host"], cfg["port"], timeout=20))
        with smtp:
            if cfg["security"] == "starttls":
                smtp.starttls(context=context)
            if cfg["user"] and password:
                smtp.login(cfg["user"], password)
            smtp.send_message(message)

    async def send(self, to: list[str], subject: str, text: str, body_html: str = "") -> None:
        stored = self.db.get_setting("mail")
        cfg = stored["value"]
        if not cfg.get("host"):
            raise NotifyError("No mail server is set up")
        message = EmailMessage()
        message["Subject"] = " ".join(subject.split())[:200]
        message["From"] = formataddr(("KernelAgent", cfg["from"]))
        message["To"] = ", ".join(to)
        message["Date"], message["Message-ID"] = formatdate(), make_msgid(domain=cfg["from"].rsplit("@", 1)[-1])
        message["Auto-Submitted"] = "auto-generated"
        message.set_content(text)
        if body_html:
            message.add_alternative(body_html, subtype="html")
        try:
            await net.resolve(cfg["host"], cfg["port"], True)
            await asyncio.to_thread(self._deliver, cfg, self.box.decrypt(stored["secret_enc"]), message)
        except (OSError, smtplib.SMTPException, ValueError) as exc:
            raise NotifyError(f"The mail server did not accept the message: {str(exc)[:300]}") from exc


def to_html(text: str) -> str:
    """A report as simple HTML. The text is escaped first: it is model output and can contain anything."""
    out, table, listing = [], [], False

    def inline(line: str) -> str:
        line = html.escape(line)
        line = re.sub(r"`([^`]+)`", r"<code>\1</code>", line)
        return re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", line)

    def close() -> None:
        nonlocal listing
        if table:
            rows = [[c.strip() for c in r.strip().strip("|").split("|")] for r in table if not re.fullmatch(r"[\s|:\-]+", r)]
            cell = 'style="border:1px solid #ccd3df;padding:4px 8px;text-align:left"'
            out.append('<table style="border-collapse:collapse;margin:8px 0">' + "".join(
                "<tr>" + "".join(f"<{'th' if i == 0 else 'td'} {cell}>{inline(c)}</{'th' if i == 0 else 'td'}>" for c in row) + "</tr>"
                for i, row in enumerate(rows)) + "</table>")
            table.clear()
        if listing:
            out.append("</ul>")
            listing = False

    for line in text.splitlines():
        if line.lstrip().startswith("|"):
            table.append(line)
            continue
        bullet = re.match(r"\s*[-*]\s+(.*)", line)
        if bullet and listing:
            out.append(f"<li>{inline(bullet[1])}</li>")
            continue
        close()
        heading = re.match(r"#{1,6}\s+(.*)", line)
        if heading:
            out.append(f"<h3>{inline(heading[1])}</h3>")
        elif bullet:
            out.append(f"<ul><li>{inline(bullet[1])}</li>")
            listing = True
        elif line.strip():
            out.append(f"<p>{inline(line)}</p>")
    close()
    return f'<div style="font-family:sans-serif;font-size:14px;line-height:1.5;color:#1a2233;max-width:720px">{"".join(out)}</div>'


async def post_teams(url: str, title: str, text: str, link: str = "") -> None:
    card: dict = {"$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard", "version": "1.4",
                  "msteams": {"width": "Full"},
                  "body": [{"type": "TextBlock", "text": title[:200], "weight": "Bolder", "size": "Medium", "wrap": True},
                           {"type": "TextBlock", "text": text[:TEAMS_LIMIT], "wrap": True}]}
    if link:
        card["actions"] = [{"type": "Action.OpenUrl", "title": "Open in KernelAgent", "url": link}]
    payload = {"type": "message", "attachments": [{"contentType": "application/vnd.microsoft.card.adaptive", "content": card}]}
    try:
        async with net.client(timeout=20) as client:
            response = await client.post(check_teams_url(url), json=payload)
    except httpx.HTTPError as exc:
        raise NotifyError(f"Teams cannot be reached: {exc.__class__.__name__}") from exc
    if response.status_code >= 300:
        raise NotifyError(f"Teams answered with HTTP {response.status_code}: {response.text[:200]}")


class Notifier:
    """Delivers to the notification channels you set up."""

    def __init__(self, db: Database, box: SecretBox, mailer: Mailer):
        self.db, self.box, self.mailer = db, box, mailer

    async def send(self, channel: dict, title: str, text: str, link: str = "") -> None:
        if channel["kind"] == "email":
            foot = f"\n\nOpen in KernelAgent: {link}" if link else ""
            button = f'<p><a href="{html.escape(link)}">Open in KernelAgent</a></p>' if link else ""
            await self.mailer.send(channel["config"]["to"], title, text + foot, to_html(text) + button)
        else:
            await post_teams(self.box.decrypt(channel["secret_enc"]), title, text, link)

    async def broadcast(self, channel_ids: list[str], title: str, text: str, link: str = "") -> list[dict]:
        """Send to several channels. One that fails does not stop the others; each result says how it went."""
        async def one(channel: dict) -> dict:
            try:
                await self.send(channel, title, text, link)
                return {"channel": channel["name"], "ok": True, "error": ""}
            except Exception as exc:  # noqa: BLE001 - reported per channel
                return {"channel": channel["name"], "ok": False, "error": str(exc)[:300]}

        wanted = [c for c in self.db.list_channels() if c["id"] in channel_ids]
        return list(await asyncio.gather(*(one(c) for c in wanted)))

    async def plan_waiting(self, approval: dict, link: str) -> None:
        ids = [c["id"] for c in self.db.list_channels() if c["on_approval"]]
        if ids:
            plan = approval["plan"]
            await self.broadcast(ids, f"Approval needed: {approval['title']}",
                                 f"**Risk:** {approval['risk']}\n\n**Hosts:** {', '.join(plan['hosts'])}\n\n{plan.get('summary') or ''}\n\n"
                                 "Nothing has been changed. The plan runs only after someone approves it in KernelAgent.", link)
