"""Accounts and sign-in: passwords, Google, email verification, recovery, invitations and sessions.

An account belongs to one organisation and has one role in it (see ``access.py``). It comes into being in one of
these ways, and no other:

* an invitation from somebody who may manage members;
* directly by such a person, or with the engine token (which proves access to the engine's machine);
* a Google address on the allow-list of this installation;
* open registration, if switched on. That founds a *new* organisation, without access to anything of the others,
  and nothing is stored as an account until the address has been verified.

**Passwords** are scrypt hashes (64 MiB per guess). **Sessions** are a row in the database. The browser holds two
things for it: an access token, signed and valid for minutes, in memory; and a refresh token in an HttpOnly cookie,
replaced at each use. Presenting a refresh token that was already replaced ends the session, because it means that
somebody has a copy. Every request looks the session up, so signing out, a changed role or a disabled account take
effect at once and not when a token runs out. **Links** sent by mail work once, for a short time, and only their
SHA-256 is stored.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from typing import Awaitable, Callable

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from .access import Principal, level
from .config import Settings
from .crypto import SecretBox
from .db import DEFAULT_ORG, Conflict, Database
from .limits import RateLimiter, TooMany
from .notify import ADDRESS, Mailer
from .schema import ROLES

USERNAME = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")       # a sign-in name without an address, such as "admin"
MIN_PASSWORD, MAX_PASSWORD = 10, 200
GOOGLE_CERTS = "https://www.googleapis.com/oauth2/v3/certs"
GOOGLE_ISSUERS = ("accounts.google.com", "https://accounts.google.com")
_SCRYPT = {"n": 2 ** 16, "r": 8, "p": 2}
_HASHING = threading.BoundedSemaphore(4)      # each hash takes 64 MiB: a flood of sign-ins must not take the memory
_ATTEMPTS, _WINDOW = 8, 600           # failed sign-ins per account and address they come from, in ten minutes
_ATTEMPTS_ALL = 60                    # ... and per account from anywhere, against a distributed attempt
REFRESH_GRACE = 30                    # seconds in which the previous refresh token is taken for another tab's
RECENT = 600                          # seconds after signing in during which no password is asked again
LIFETIME = {"register": 86400, "verify": 86400, "reset": 1800, "email": 3600, "invite": 7 * 86400}
COMMON = {"password", "passw0rd", "letmein", "qwerty", "welcome", "syspilot", "changeme", "administrator", "iloveyou",
          "abc123", "123456", "1234567890", "qwertyuiop", "password1", "password123", "welcome1", "admin123"}


class AccountError(Exception):
    def __init__(self, message: str, status: int = 400, code: str = ""):
        super().__init__(message)
        self.status, self.code = status, code


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int, size: int) -> bytes:
    with _HASHING:
        return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, dklen=size, maxmem=256 * 1024 * 1024)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, size=32, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = _unb64(digest)
        actual = _scrypt(password, _unb64(salt), int(n), int(r), int(p), len(expected))
    except (ValueError, binascii.Error):
        return False
    return hmac.compare_digest(actual, expected)


def outdated(stored: str) -> bool:
    """Whether a hash was made with weaker settings than today's; it is replaced at the next sign-in."""
    return stored.split("$")[1:4] != [str(_SCRYPT[k]) for k in ("n", "r", "p")]


_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))      # so a sign-in for an unknown email costs the same


async def _fetch_google_keys() -> list[dict]:
    async with httpx.AsyncClient(timeout=10) as client:
        response = await client.get(GOOGLE_CERTS)
        response.raise_for_status()
        return response.json().get("keys", [])


class GoogleVerifier:
    """Checks a Google ID token (the credential Google Identity Services hands the browser): signature against
    Google's published keys, issuer, audience, expiry, and that Google has verified the address."""

    def __init__(self, client_id: str, fetch_keys: Callable[[], Awaitable[list[dict]]] = _fetch_google_keys):
        self.client_id = client_id
        self._fetch_keys = fetch_keys
        self._keys: dict[str, dict] = {}
        self._fetched = 0.0

    async def _key(self, kid: str) -> dict:
        age = time.time() - self._fetched
        if age > 6 * 3600 or (kid not in self._keys and age > 60):      # keys rotate; do not refetch on every bad token
            try:
                self._keys = {k["kid"]: k for k in await self._fetch_keys() if k.get("kty") == "RSA" and k.get("kid")}
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                raise AccountError(f"Google's signing keys could not be fetched: {exc}", 502) from exc
            self._fetched = time.time()
        if kid not in self._keys:
            raise AccountError("That Google sign-in was not signed by a current Google key", 401)
        return self._keys[kid]

    async def verify(self, credential: str) -> dict:
        try:
            head_b64, body_b64, sig_b64 = credential.split(".")
            header, signature = json.loads(_unb64(head_b64)), _unb64(sig_b64)
            if header.get("alg") != "RS256":
                raise ValueError("unexpected algorithm")
            jwk = await self._key(str(header.get("kid", "")))
            numbers = rsa.RSAPublicNumbers(int.from_bytes(_unb64(jwk["e"]), "big"), int.from_bytes(_unb64(jwk["n"]), "big"))
            numbers.public_key().verify(signature, f"{head_b64}.{body_b64}".encode(), padding.PKCS1v15(), hashes.SHA256())
            claims = json.loads(_unb64(body_b64))
        except (ValueError, KeyError, binascii.Error, InvalidSignature) as exc:
            raise AccountError("That Google sign-in could not be verified", 401) from exc
        if claims.get("iss") not in GOOGLE_ISSUERS or claims.get("aud") != self.client_id:
            raise AccountError("That Google sign-in was issued for another application", 401)
        if float(claims.get("exp", 0)) < time.time():
            raise AccountError("That Google sign-in has expired. Try again", 401)
        if not claims.get("sub") or not claims.get("email") or claims.get("email_verified") not in (True, "true"):
            raise AccountError("Google has not verified this email address", 401)
        return claims


def public(user: dict) -> dict:
    """An account as the API returns it: never the password hash."""
    return {"id": user["id"], "email": user["email"], "name": user["name"], "role": user["role"],
            "platform_admin": user["platform_admin"], "verified": bool(user["verified_at"]), "disabled": user["disabled"],
            "has_password": bool(user["password_hash"]), "google": bool(user["google_sub"]),
            "created_at": user["created_at"], "last_login": user["last_login"]}


def display(user: dict) -> str:
    """How an account is named in the audit log and on a decision."""
    return (f"{user['name']} <{user['email']}>" if user["name"] else user["email"])[:120]


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Accounts:
    def __init__(self, settings: Settings, db: Database, box: SecretBox, mailer: Mailer, google: GoogleVerifier | None = None):
        self.settings, self.db, self.box, self.mailer = settings, db, box, mailer
        self._google = google
        self.limits = RateLimiter()

    # ── how this installation is set up ────────────────────────────────────
    def google_settings(self) -> dict:
        """The environment wins over what was entered in the UI, so a deployment can fix it."""
        stored = self.db.get_setting("google")["value"]
        return {"client_id": self.settings.google_client_id or stored.get("client_id", ""),
                "allowed": self.settings.google_allowed or stored.get("allowed", []),
                "role": stored.get("role", "viewer")}

    @property
    def google(self) -> GoogleVerifier | None:
        client_id = self.google_settings()["client_id"]
        if self._google is None or (self._google.client_id != client_id and client_id):
            self._google = GoogleVerifier(client_id) if client_id else None
        return self._google

    def public_url(self) -> str:
        """Where links in messages lead. Never taken from a request: its Host header is the sender's choice."""
        return (self.settings.public_url or self.db.get_setting("site")["value"].get("public_url")
                or f"http{'s' if self.settings.tls_cert else ''}://127.0.0.1:{self.settings.port}")

    def config(self) -> dict:
        google = self.google
        return {"open_signup": self.settings.open_signup and self.mailer.ready, "google_client_id": google.client_id if google else "",
                "has_users": self.db.count_users() > 0, "min_password": MIN_PASSWORD, "mail": self.mailer.ready}

    # ── sessions ───────────────────────────────────────────────────────────
    def _access_token(self, session_id: str) -> dict:
        lifetime = self.settings.access_minutes * 60
        body = _b64(json.dumps({"s": session_id, "e": int(time.time()) + lifetime}).encode())
        return {"token": f"spa_{body}.{_b64(self.box.sign(body.encode()))}", "expires_in": lifetime}

    def start_session(self, user: dict, ip: str = "", agent: str = "") -> tuple[dict, str]:
        """A new session: the access token for the reply and the refresh token for the cookie."""
        secret = secrets.token_urlsafe(32)
        row = self.db.add_auth_session(user, digest(secret), time.time() + self.settings.session_days * 86400,
                                       ip[:64], " ".join(agent.split())[:200])
        return self._access_token(row["id"]), f"{row['id']}.{secret}"

    def session_user(self, token: str) -> dict | None:
        """The account an access token stands for, with the current state of its session."""
        if not token.startswith("spa_"):
            return None
        body, _, mac = token[4:].partition(".")
        try:
            if not hmac.compare_digest(_unb64(mac), self.box.sign(body.encode())):
                return None
            claims = json.loads(_unb64(body))
        except (ValueError, binascii.Error):
            return None
        now = time.time()
        if claims["e"] < now:
            return None
        user = self.db.session_user(claims["s"], now)
        if user and now - user["last_seen"] > 300:
            self.db.touch_session(claims["s"], now)
        return user

    def refresh(self, cookie: str) -> tuple[dict, str | None, dict]:
        """Renew the access token. Returns it, the replacement for the cookie (None: keep the one there is, another
        tab has just renewed it) and the account."""
        session_id, _, secret = cookie.partition(".")
        now, replacement = time.time(), secrets.token_urlsafe(32)
        user = self.db.session_user(session_id, now)
        outcome = self.db.rotate_session(session_id, digest(secret), digest(replacement), now, REFRESH_GRACE)
        if outcome == "stolen" and user:
            self.db.org(user["org_id"]).audit(display(user), "auth.refresh_token_reused", {"session": session_id[:8], "ended": True})
        if user is None or outcome not in ("rotated", "recent"):
            raise AccountError("Sign in again", 401)
        return self._access_token(session_id), f"{session_id}.{replacement}" if outcome == "rotated" else None, user

    def end(self, cookie: str) -> None:
        """Sign out: end the session the refresh token belongs to."""
        session_id, _, secret = cookie.partition(".")
        user = self.db.session_user(session_id, time.time()) if secret else None
        if user and self.db.rotate_session(session_id, digest(secret), "", time.time(), REFRESH_GRACE) in ("rotated", "recent"):
            self.db.end_sessions(user["id"], only=session_id)

    # ── checks ─────────────────────────────────────────────────────────────
    @staticmethod
    def clean_email(email: str) -> str:
        email = email.strip().lower()
        if not ADDRESS.match(email) and not USERNAME.match(email):
            raise AccountError("Enter an email address, or a user name of 3 to 32 letters, digits, dots and dashes", 422)
        return email

    @staticmethod
    def check_password(password: str, email: str = "") -> None:
        if len(password) < MIN_PASSWORD:
            raise AccountError(f"A password needs at least {MIN_PASSWORD} characters", 422)
        if len(password) > MAX_PASSWORD:
            raise AccountError(f"A password may have at most {MAX_PASSWORD} characters", 422)
        plain = password.lower()
        name = email.split("@")[0]
        if len(set(password)) < 5 or re.sub(r"[^a-z0-9]+$", "", plain) in COMMON or (len(name) >= 4 and plain.strip("0123456789!.@#") == name):
            raise AccountError("That password is too easy to guess. Use a longer phrase", 422)

    def confirm(self, user: dict, password: str) -> None:
        """Before a change to the account itself: the current password, or a sign-in a few minutes ago."""
        if user["password_hash"]:
            key = f"confirm:{user['id']}"
            self.limits.check(key, _ATTEMPTS, _WINDOW)
            if not verify_password(password, user["password_hash"]):
                self.limits.hit(key, _ATTEMPTS, _WINDOW)
                raise AccountError("The current password is wrong", 403)
        elif time.time() - user.get("session_started", 0) > RECENT:
            raise AccountError("Sign out, sign in again and repeat this within ten minutes", 403, "reauthenticate")

    # ── links ──────────────────────────────────────────────────────────────
    def _link(self, purpose: str, org_id: str | None, user_id: str | None = None, data: dict | None = None) -> str:
        token = secrets.token_urlsafe(32)
        self.db.add_auth_token(digest(token), org_id, purpose, time.time() + LIFETIME[purpose], user_id, data)
        # In the fragment: browsers do not send that part, so the token is in no server log and no Referer header.
        return f"{self.public_url()}/#{purpose}={token}"

    async def _mail(self, to: str, subject: str, text: str) -> None:
        await self.mailer.send([to], subject, text + "\n\nIf you did not expect this message, you can ignore it.")

    async def send_verification(self, user: dict) -> None:
        link = self._link("verify", user["org_id"], user["id"])
        await self._mail(user["email"], "Confirm your address for SysPilot",
                         f"Open this link to confirm that {user['email']} is yours. It works once, for 24 hours:\n\n{link}")

    # ── creating accounts ──────────────────────────────────────────────────
    def create(self, email: str, name: str, password: str = "", google_sub: str | None = None, *, role: str = "operator",
               org_id: str = DEFAULT_ORG, verified: bool = False, platform_admin: bool = False) -> dict:
        email = self.clean_email(email)
        if role not in ROLES:
            raise AccountError(f"role must be one of: {', '.join(ROLES)}", 422)
        if password:
            self.check_password(password, email)
        elif "@" not in email:
            raise AccountError("Set a password: a user name cannot sign in with Google", 422)
        elif not google_sub and not self.google:
            raise AccountError("Set a password: Google sign-in is not configured on this engine", 422)
        try:
            return self.db.create_user(org_id, email, " ".join(name.split())[:60], role, hash_password(password) if password else "",
                                       google_sub, verified=verified, platform_admin=platform_admin,
                                       must_verify="@" in email and self.mailer.ready)
        except Conflict as exc:
            raise AccountError("An account with this email or user name already exists", 409) from exc

    async def register(self, email: str, name: str, password: str, organisation: str) -> None:
        """Open registration. The caller learns the same thing whether or not the address has an account."""
        if not self.config()["open_signup"]:
            raise AccountError("Registration is closed. Ask somebody in your organisation for an invitation", 403)
        email = email.strip().lower()
        if not ADDRESS.match(email):
            raise AccountError("Enter your email address", 422)
        self.check_password(password, email)
        hashed = hash_password(password)
        if self.db.get_user_by_email(email):
            await self._mail(email, "You already have a SysPilot account",
                             f"Somebody, perhaps you, tried to register {email} again. Sign in at {self.public_url()}, or use "
                             "\"Forgot password\" there if you no longer know it.")
            return
        link = self._link("register", None, data={"email": email, "name": " ".join(name.split())[:60], "password_hash": hashed,
                                                  "organisation": " ".join(organisation.split())[:80] or "My organisation"})
        await self._mail(email, "Confirm your address for SysPilot",
                         f"Open this link to confirm that {email} is yours and to finish the registration. It works once, for 24 hours:\n\n{link}")

    def verify(self, purpose: str, token: str) -> dict:
        """Use a link from a confirmation mail. Returns the account."""
        row = self.db.take_auth_token(digest(token), purpose) if purpose in ("register", "verify", "email") else None
        if row is None:
            raise AccountError("This link has been used or has expired. Ask for a new one", 410)
        data, now = row["data"], time.time()
        if purpose == "register":
            org = self.db.create_org(data["organisation"])
            try:
                user = self.db.create_user(org["id"], data["email"], data["name"], "owner", data["password_hash"], verified=True)
            except Conflict as exc:
                self.db.delete_org(org["id"])
                raise AccountError("An account with this address already exists. Sign in instead", 409) from exc
            self.db.org(org["id"]).audit(display(user), "org.registered", {"organisation": org["name"]})
            return user
        if purpose == "email":
            try:
                user = self.db.update_user(row["user_id"], email=data["email"], verified_at=now, must_verify=False)
            except Conflict as exc:
                raise AccountError("Another account uses this address by now", 409) from exc
            self.db.end_sessions(row["user_id"])
            self.db.org(user["org_id"]).audit(display(user), "user.email_changed", {"from": data["old"], "to": data["email"]})
            return user
        user = self.db.update_user(row["user_id"], verified_at=now, must_verify=False)
        self.db.org(user["org_id"]).audit(display(user), "user.email_verified", {"email": user["email"]})
        return user

    # ── invitations ────────────────────────────────────────────────────────
    async def invite(self, by: Principal, email: str, role: str) -> dict:
        email = email.strip().lower()
        if not ADDRESS.match(email):
            raise AccountError("Enter an email address", 422)
        if role not in ROLES or level(role) > level(by.role):
            raise AccountError("You can give at most the role you have yourself", 403)
        if self.db.get_user_by_email(email):
            raise AccountError("An account with this address already exists", 409)
        mailed = self.mailer.ready
        link = self._link("invite", by.org_id, data={"email": email, "role": role, "by": by.name, "mailed": mailed})
        if mailed:
            org = self.db.get_org(by.org_id) or {}
            await self._mail(email, "You are invited to SysPilot",
                             f"{by.name} invites you to join {org.get('name')} on SysPilot. Open this link to set up your account. "
                             f"It works once, for 7 days:\n\n{link}")
        # The link is only handed to the inviter when it was not mailed. Otherwise they could open it themselves
        # and own an account whose address counts as verified.
        return {"email": email, "role": role, "mailed": mailed, "link": "" if mailed else link}

    def invitation(self, token: str) -> dict:
        row = self.db.peek_auth_token(digest(token), "invite")
        if row is None:
            raise AccountError("This invitation has been used, withdrawn or has expired", 410)
        org = self.db.get_org(row["org_id"]) or {}
        return {"email": row["data"]["email"], "role": row["data"]["role"], "organisation": org.get("name", "")}

    def accept_invitation(self, token: str, name: str, password: str) -> dict:
        self.check_password(password, self.invitation(token)["email"])
        row = self.db.take_auth_token(digest(token), "invite")
        if row is None:
            raise AccountError("This invitation has been used, withdrawn or has expired", 410)
        data = row["data"]
        try:
            return self.db.create_user(row["org_id"], data["email"], " ".join(name.split())[:60], data["role"], hash_password(password),
                                       verified=data["mailed"])
        except Conflict as exc:
            raise AccountError("An account with this address already exists", 409) from exc

    # ── signing in ─────────────────────────────────────────────────────────
    def login(self, email: str, password: str, ip: str = "") -> dict:
        email = email.strip().lower()[:254]
        near, anywhere = f"login:{email}:{ip}", f"login:{email}"
        try:
            self.limits.check(near, _ATTEMPTS, _WINDOW)
            self.limits.check(anywhere, _ATTEMPTS_ALL, _WINDOW)
        except TooMany as exc:
            raise AccountError("Too many failed sign-ins. Wait a few minutes and try again", 429) from exc
        user = self.db.get_user_by_email(email)
        known = bool(user and user["password_hash"])
        if not verify_password(password, user["password_hash"] if known else _DUMMY_HASH) or not known:
            for key, limit in ((near, _ATTEMPTS), (anywhere, _ATTEMPTS_ALL)):
                self.limits.hit(key, limit, _WINDOW)
            if user:
                self.db.org(user["org_id"]).audit(display(user), "auth.sign_in_failed", {"reason": "password"})
            raise AccountError("The email, user name or password is wrong", 401)
        self.limits.clear(near)
        self.admit(user)
        if outdated(user["password_hash"]):
            self.db.update_user(user["id"], password_hash=hash_password(password))
        return user

    def admit(self, user: dict) -> None:
        """After the password or Google has been checked: may this account sign in at all?"""
        if user["disabled"]:
            raise AccountError("This account is switched off. Ask an administrator of your organisation", 403)
        if user["must_verify"]:
            raise AccountError("Confirm your address first: open the link in the mail we sent you", 403, "unverified")

    def set_password(self, user: dict, current: str, new: str) -> None:
        self.confirm(user, current)
        self.check_password(new, user["email"])
        self.db.update_user(user["id"], password_hash=hash_password(new))
        self.db.end_sessions(user["id"], keep=user.get("session_id", ""))

    async def change_email(self, user: dict, password: str, email: str) -> None:
        """The new address takes effect when the link sent to it is opened; the old one is told."""
        self.confirm(user, password)
        email = email.strip().lower()
        if not ADDRESS.match(email):
            raise AccountError("Enter an email address", 422)
        if not self.mailer.ready:
            raise AccountError("An address can only be changed when this installation can send mail to check it", 409)
        if self.db.get_user_by_email(email):
            raise AccountError("Another account uses this address", 409)
        link = self._link("email", user["org_id"], user["id"], {"email": email, "old": user["email"]})
        await self._mail(email, "Confirm your new address for SysPilot",
                         f"Open this link to use {email} for your SysPilot account. It works once, for an hour:\n\n{link}")
        if ADDRESS.match(user["email"]):
            await self.mailer.send([user["email"]], "Your SysPilot address is being changed",
                                   f"Somebody signed in to your account asked to change its address to {email}. If that was not "
                                   "you, set a new password now and tell your administrator.")

    # ── recovery ───────────────────────────────────────────────────────────
    async def forgot(self, email: str) -> None:
        """Send a recovery link if there is such an account. The caller is told the same either way."""
        user = self.db.get_user_by_email(email.strip().lower()[:254])
        if user and not user["disabled"] and ADDRESS.match(user["email"]) and self.mailer.ready:
            link = self._link("reset", user["org_id"], user["id"], {"mailed": True})
            await self._mail(user["email"], "Set a new SysPilot password",
                             f"Open this link to set a new password. It works once, for 30 minutes:\n\n{link}")
            self.db.org(user["org_id"]).audit(display(user), "auth.recovery_requested", {})

    async def recovery_link(self, user: dict) -> dict:
        """Recovery started by somebody who manages the account. The caller checks that they may."""
        mailed = self.mailer.ready and bool(ADDRESS.match(user["email"]))
        if mailed:
            await self.forgot(user["email"])
            return {"mailed": True, "link": ""}
        return {"mailed": False, "link": self._link("reset", user["org_id"], user["id"], {"mailed": False})}

    def reset_password(self, token: str, password: str) -> dict:
        row = self.db.peek_auth_token(digest(token), "reset")
        user = self.db.get_user(row["user_id"]) if row else None
        if user is None:
            raise AccountError("This link has been used or has expired. Ask for a new one", 410)
        self.check_password(password, user["email"])
        if self.db.take_auth_token(digest(token), "reset") is None:
            raise AccountError("This link has been used or has expired. Ask for a new one", 410)
        fields: dict = {"password_hash": hash_password(password)}
        if row["data"].get("mailed"):                      # whoever opened it reads mail at that address
            fields.update(verified_at=user["verified_at"] or time.time(), must_verify=False)
        self.db.end_sessions(user["id"])
        self.db.org(user["org_id"]).audit(display(user), "auth.password_recovered", {})
        return self.db.update_user(user["id"], **fields)                       # type: ignore[return-value]

    # ── Google ─────────────────────────────────────────────────────────────
    def google_allowed(self, email: str) -> bool:
        """Whether a Google address may create its own account: listed as an address or as @domain."""
        domain = "@" + email.rsplit("@", 1)[-1]
        return any(entry in (email, domain) for entry in self.google_settings()["allowed"])

    async def _google_claims(self, credential: str) -> dict:
        if not self.google:
            raise AccountError("Google sign-in is not configured on this engine", 404)
        return await self.google.verify(credential)

    async def google_login(self, credential: str, by_token: bool = False) -> tuple[dict, bool]:
        """The account for a Google credential, and whether it was created just now."""
        claims = await self._google_claims(credential)
        email, sub = str(claims["email"]).strip().lower(), str(claims["sub"])
        name = str(claims.get("name") or "")
        user = self.db.get_user_by_google(sub)
        if user is None and (user := self.db.get_user_by_email(email)):
            # Google speaks for an address only if it runs the mail for it (a Gmail or Workspace address). For any
            # other, the address may have changed hands since: its owner connects Google from inside the account.
            if not (claims.get("hd") or email.endswith(("@gmail.com", "@googlemail.com"))):
                raise AccountError("Sign in with your password and connect Google under Settings, Security", 403)
            fields: dict = {"google_sub": sub, "verified_at": user["verified_at"] or time.time(), "must_verify": False}
            if not user["verified_at"]:
                # Nobody had shown that the address was theirs, so a password set before now may be a stranger's.
                fields["password_hash"] = ""
                self.db.end_sessions(user["id"])
            user = self.db.update_user(user["id"], **fields)
        if user:
            self.admit(user)
            return user, False
        invited = self.db.invite_for(email)
        if by_token:
            return self.create(email, name, google_sub=sub, role="owner", verified=True, platform_admin=True), True
        if invited and self.db.take_auth_token(invited["hash"], "invite"):
            return self.create(email, name, google_sub=sub, role=invited["data"]["role"], org_id=invited["org_id"], verified=True), True
        if self.google_allowed(email):
            return self.create(email, name, google_sub=sub, role=self.google_settings()["role"], verified=True), True
        if self.settings.open_signup:
            org = self.db.create_org(f"{name or email.split('@')[0]}'s organisation"[:80])
            return self.create(email, name, google_sub=sub, role="owner", org_id=org["id"], verified=True), True
        raise AccountError(f"There is no account for {email}. Ask somebody who manages members for an invitation", 403)

    async def link_google(self, user: dict, credential: str) -> dict:
        claims = await self._google_claims(credential)
        try:
            return self.db.update_user(user["id"], google_sub=str(claims["sub"]))     # type: ignore[return-value]
        except Conflict as exc:
            raise AccountError("That Google account is already connected to another SysPilot account", 409) from exc
