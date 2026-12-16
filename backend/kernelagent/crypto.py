"""Secrets at rest: everything secret in the database is Fernet-encrypted (AES-128-CBC with HMAC-SHA256) with a key
kept outside it. To change the key, put the new one first and keep the old one behind a comma in KERNELAGENT_SECRET_KEY:
new values use the first, existing ones are still readable."""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken, MultiFernet


def _read_or_create(path: Path, factory) -> str:
    if path.is_file():
        return path.read_text(encoding="utf-8").strip()
    value = factory()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(value)
    return value


class SecretBox:
    def __init__(self, data_dir: Path, key: str = ""):
        key = key or _read_or_create(data_dir / "secret.key", lambda: Fernet.generate_key().decode())
        keys = [k.strip() for k in key.split(",") if k.strip()]
        self._fernet = MultiFernet([Fernet(k.encode()) for k in keys])
        self._derived = hmac.new(keys[0].encode(), b"kernelagent access tokens", hashlib.sha256).digest()

    def sign(self, message: bytes) -> bytes:
        """A MAC for tokens the engine hands out and checks itself, under a key of its own."""
        return hmac.new(self._derived, message, hashlib.sha256).digest()

    def encrypt(self, plain: str) -> str:
        return self._fernet.encrypt(plain.encode()).decode() if plain else ""

    def decrypt(self, token: str) -> str:
        if not token:
            return ""
        try:
            return self._fernet.decrypt(token.encode()).decode()
        except InvalidToken as exc:
            raise ValueError("Stored secret cannot be decrypted: the KernelAgent secret key (secret.key) changed.") from exc


def resolve_api_token(data_dir: Path, configured: str = "") -> str:
    """The bearer token that guards the API. Generated on first start if not configured."""
    return configured or _read_or_create(data_dir / "api_token", lambda: secrets.token_urlsafe(32))


def rotate_api_token(data_dir: Path) -> str:
    """Replace the stored token with a new one. Written to a private file first and moved into place, so the token
    file is never readable by others nor half written. A running server keeps the old token until it restarts."""
    value = secrets.token_urlsafe(32)
    data_dir.mkdir(parents=True, exist_ok=True)
    temp = data_dir / f".api_token.{secrets.token_hex(4)}"
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(value)
    os.replace(temp, data_dir / "api_token")
    return value


def mask(secret: str) -> str:
    if not secret:
        return ""
    return "…" + secret[-4:] if len(secret) > 8 else "…"
