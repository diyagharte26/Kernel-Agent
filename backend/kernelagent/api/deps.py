"""Who is calling: KernelAgent has one operator, who proves it with the local token.

The token is made on first start and kept in ``<data dir>/api_token`` (or set with ``KERNELAGENT_API_TOKEN``).
``kernelagent`` opens the web UI with it, and the CLI reads it from that file. ``caller`` is the only way a route gets
hold of the engine, so a route cannot forget the check.
"""
from __future__ import annotations

import hmac
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..access import Principal
from ..limits import TooMany
from ..workspace import Engine

OPERATOR = Principal("you")


@dataclass
class Caller:
    who: Principal
    ws: Engine

    def audit(self, action: str, detail: dict | None = None) -> None:
        self.ws.db.audit(self.who.name, action, detail)


def engine_of(request: Request) -> Engine:
    return request.app.state.engine


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def limited(engine: Engine, key: str, limit: int, window: float) -> None:
    try:
        engine.limits.hit(key, limit, window)
    except TooMany as exc:
        raise HTTPException(429, str(exc), {"Retry-After": str(exc.retry_after)}) from exc


def is_token(engine: Engine, supplied: str) -> bool:
    return bool(supplied) and hmac.compare_digest(supplied.encode(), engine.api_token.encode())


def caller(request: Request, engine: Engine = Depends(engine_of)) -> Caller:
    header = request.headers.get("authorization", "")
    supplied = header[7:] if header.lower().startswith("bearer ") else ""
    if not is_token(engine, supplied):
        limited(engine, f"badtoken:{client_ip(request)}", 60, 60)
        raise HTTPException(401, "Open KernelAgent with the link `kernelagent open` prints, or paste the token from "
                                 "~/.kernelagent/api_token")
    limited(engine, "api", engine.settings.rate_limit, 60)
    return Caller(person(engine), engine)


def person(engine: Engine) -> Principal:
    """The local user, under the name set in Settings (recorded on decisions and in the audit log), else \"you\"."""
    name = str((engine.db.get_setting("operator")["value"] or {}).get("name") or "")
    name = "".join(c for c in name if c.isprintable()).strip()[:80]
    return Principal(name) if name else OPERATOR


class TextIn(BaseModel):
    text: str = Field(max_length=100000)
