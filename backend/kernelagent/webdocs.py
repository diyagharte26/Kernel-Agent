"""Read a page of official SUSE (and Uyuni) documentation from the web, on an allowlist.

The local knowledge base holds the main guides, indexed at first start. Answers often need a page it does not hold:
a support knowledge-base article (TID), a CVE page, a patch announcement, a guide for another service pack, the
Uyuni API reference. ``docs_fetch`` reads such a page live, and nothing else:

* only ``https`` on port 443, only the hosts and paths in ``ALLOWED``; no user name or password in the address;
* a redirect is followed only when its target is on the allowlist as well (at most ``MAX_REDIRECTS``);
* connections go through ``net.client`` with private addresses refused, so a name that resolves into your own
  network is never reached, and no proxy from the environment is used;
* at most ``MAX_BYTES`` are read; only HTML and plain text are accepted;
* the text is untrusted data like any tool result: guard.py marks it when it tries to instruct the model.

Nothing is sent but the GET request for the page; no cookie, no token, nothing about the chat.
"""
from __future__ import annotations

import asyncio
import re
import time
from collections import OrderedDict
from urllib.parse import urljoin, urlsplit, urlunsplit

import httpx
from bs4 import BeautifulSoup, Tag

from . import net

# host -> path prefixes that may be read (empty tuple: the whole host)
ALLOWED: dict[str, tuple[str, ...]] = {
    "documentation.suse.com": (),
    "www.suse.com": ("/support/kb/", "/security/cve/", "/support/update/"),
    "www.uyuni-project.org": ("/uyuni-docs/", "/uyuni-docs-api/"),
}
MAX_BYTES = 20 * 1024 * 1024          # single-page SUSE guides are large
MAX_REDIRECTS = 3
CACHE_FOR = 15 * 60
CACHE_PAGES = 32
TIMEOUT = 30.0
USER_AGENT = "kernelagent-docs/0.1 (documentation reader)"
_CHROME = ("script", "style", "noscript", "nav", "header", "footer", "aside", "form", "iframe", "svg", ".toc", ".side-toc",
           ".breadcrumbs", ".page-versions", ".edit-this-page", ".permalink", "a.anchor", "#_footer", ".cookie")


class DocsRefused(ValueError):
    """The address is not one docs_fetch may read, or the page could not be read; the message says why."""


def allowed_list() -> str:
    return ", ".join(f"{host}{' (' + ', '.join(paths) + ')' if paths else ''}" for host, paths in ALLOWED.items())


def check(url: str) -> str:
    """The address as it will be fetched, without its fragment; raises DocsRefused otherwise."""
    parts = urlsplit(url.strip())
    if parts.scheme != "https":
        raise DocsRefused("Only https:// addresses are read.")
    if parts.username or parts.password:
        raise DocsRefused("An address with a user name or password is never read.")
    host = (parts.hostname or "").lower()
    try:
        port = parts.port
    except ValueError as exc:
        raise DocsRefused("The port in that address is not valid.") from exc
    if port not in (None, 443):
        raise DocsRefused("Only the standard https port is read.")
    if host not in ALLOWED:
        raise DocsRefused(f"{host or 'That address'} is not on the documentation allowlist: {allowed_list()}.")
    path = parts.path or "/"
    if ".." in path.split("/"):
        raise DocsRefused("That path is not allowed.")
    prefixes = ALLOWED[host]
    if prefixes and not any(path.startswith(p) for p in prefixes):
        raise DocsRefused(f"On {host} only {', '.join(prefixes)} may be read.")
    return urlunsplit(("https", host, path, parts.query, ""))


def _text(node: Tag) -> str:
    """Readable text: headings marked, code kept as blocks, list items on their own lines."""
    for pre in node.find_all("pre"):
        pre.replace_with(f"\n```\n{pre.get_text().strip()}\n```\n")
    for level in range(1, 5):
        for heading in node.find_all(f"h{level}"):
            heading.replace_with(f"\n\n{'#' * level} {' '.join(heading.get_text().split())}\n")
    for item in node.find_all("li"):
        item.insert(0, "\n- ")
    for block in node.find_all(["p", "div", "tr", "dt", "dd", "table", "section"]):
        block.append("\n\n")
    text = node.get_text().replace("\xa0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    text = re.sub(r"^-\n+(?=\S)", "- ", text, flags=re.M)          # a bullet and its text on one line
    text = re.sub(r"\n\n(?=- )", "\n", text)                       # list items one under the other
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def extract(html: str, url: str, anchor: str = "") -> tuple[str, str, list[str]]:
    """(title, text, links) of a page, or of the section with id ``anchor`` when the page has one."""
    soup = BeautifulSoup(html, "html.parser")
    title = " ".join(soup.title.get_text().split()) if soup.title else url
    root = (soup.select_one("article.documentation") or soup.select_one("article.doc") or soup.select_one("main")
            or soup.body or soup)
    if anchor:
        target = root.find(id=anchor) or soup.find(id=anchor)
        if isinstance(target, Tag):
            section = target if target.name in ("section", "div", "article") else target.find_parent(["section", "div"])
            root = section or target
            title = f"{title} > {target.get('data-id-title') or ' '.join(target.get_text().split())[:120]}"
    for selector in _CHROME:
        for element in root.select(selector):
            element.decompose()
    links: list[str] = []
    for a in root.find_all("a", href=True):
        href = urljoin(url, a["href"])
        try:
            check(href)
        except DocsRefused:
            continue
        if href not in links:
            links.append(href)
    return title, _text(root), links[:60]


def around(text: str, find: str, width: int = 1800, most: int = 5) -> str:
    """The passages of a text where ``find`` occurs, or "" if it does not. A heading that names it comes first, so
    asking for a method of an API reference returns that method's section and not the menu entries listing it."""
    words = [w for w in re.split(r"\W+", find.lower()) if len(w) > 1]
    if not words:
        return ""
    low = text.lower()
    phrase = " ".join(words)
    starts = [m.start() for m in re.finditer(re.escape(phrase), low)] or \
        sorted({m.start() for w in words for m in re.finditer(re.escape(w), low)})
    if not starts:
        return ""

    def line_of(pos: int) -> str:
        return text[text.rfind("\n", 0, pos) + 1: (text.find("\n", pos) + 1 or len(text) + 1) - 1]

    def rank(pos: int) -> int:
        line = line_of(pos).strip()
        if line.startswith("#"):
            return 0                                   # a heading: the section about it
        return 2 if len(line) < len(phrase) + 6 else 1  # a bare menu entry or list item last

    ranks = {pos: rank(pos) for pos in starts}
    best = min(ranks.values())
    picked: list[tuple[int, int]] = []
    for pos in sorted(starts, key=lambda p: (ranks[p], p)):
        if len(picked) >= most or (ranks[pos] == 2 and best < 2):
            break
        begin = text.rfind("\n", 0, pos) + 1 if ranks[pos] == 0 else text.rfind("\n", 0, max(0, pos - 200)) + 1
        stop = min(len(text), begin + width)
        if any(b <= pos < e for b, e in picked):
            continue
        picked.append((begin, stop))
    picked.sort()
    return "\n\n[...]\n\n".join(text[b:e].strip() for b, e in picked)


class DocsFetcher:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None):
        self.transport = transport            # tests hand in a fake web
        self._cache: OrderedDict[str, tuple[float, str, str]] = OrderedDict()

    def _client(self) -> httpx.AsyncClient:
        options = {"timeout": httpx.Timeout(TIMEOUT, connect=10.0), "headers": {"User-Agent": USER_AGENT}}
        if self.transport is not None:
            return httpx.AsyncClient(transport=self.transport, follow_redirects=False, trust_env=False, **options)
        return net.client(False, **options)

    async def _get(self, url: str) -> tuple[str, str]:
        """(final address, body) of a page; follows allowlisted redirects only."""
        cached = self._cache.get(url)
        if cached and time.time() - cached[0] < CACHE_FOR:
            self._cache.move_to_end(url)
            return cached[1], cached[2]
        address, text = url, None
        async with self._client() as client:
            for _ in range(MAX_REDIRECTS + 1):
                if self.transport is None:
                    await net.check_url(address, False)
                async with client.stream("GET", address) as resp:
                    if resp.is_redirect:
                        target = urljoin(address, resp.headers.get("location", ""))
                        try:
                            address = check(target)
                        except DocsRefused as exc:
                            raise DocsRefused(f"The page redirects to {target}, which is not read: {exc}") from exc
                        continue
                    if resp.status_code == 404:
                        raise DocsRefused(f"{address} does not exist (HTTP 404). Find the right page with kb_search or "
                                          "follow a link from a page you read; never guess an address.")
                    if resp.status_code >= 400:
                        raise DocsRefused(f"HTTP {resp.status_code} from {address}.")
                    kind = resp.headers.get("content-type", "").split(";")[0].strip().lower()
                    if kind not in ("text/html", "text/plain", "application/xhtml+xml"):
                        raise DocsRefused(f"{address} is {kind or 'not text'}; only web pages are read.")
                    body = bytearray()
                    async for piece in resp.aiter_bytes():
                        body += piece
                        if len(body) > MAX_BYTES:
                            raise DocsRefused(f"{address} is larger than {MAX_BYTES // (1024 * 1024)} MB.")
                    text = body.decode(resp.encoding or "utf-8", errors="replace")
                    break
        if text is None:
            raise DocsRefused(f"{url} redirects more than {MAX_REDIRECTS} times.")
        self._cache[url] = (time.time(), address, text)
        while len(self._cache) > CACHE_PAGES:
            self._cache.popitem(last=False)
        return address, text

    async def fetch(self, url: str, find: str = "") -> dict:
        """The readable content of a documentation page: title, address, text (whole, or around ``find``), links."""
        address = check(url)
        anchor = urlsplit(url.strip()).fragment
        try:
            final, body = await self._get(address)
        except httpx.HTTPError as exc:
            raise DocsRefused(f"Could not read {address}: {exc.__class__.__name__}: {exc}") from exc
        except net.AddressRefused as exc:
            raise DocsRefused(f"Could not read {address}: {exc}") from exc
        if body.lstrip()[:1] == "<":
            title, text, links = await asyncio.to_thread(extract, body, final, anchor)
        else:
            title, text, links = final, body, []
        shown = around(text, find) if find else ""
        return {"url": final + (f"#{anchor}" if anchor else ""), "title": title, "text": shown or text,
                "matched": bool(shown) if find else None, "links": links}
