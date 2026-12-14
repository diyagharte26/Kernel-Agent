"""Who is calling, what they may do, and whose data they get.

``need("permission")`` is the only way a route gets hold of a workspace, so a route cannot forget the check: without
it there is nothing to work on. The organisation comes from the account, never from the request.
"""
from __future__ import annotations

import hmac
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..access import PERMISSIONS, Principal
from ..accounts import display
from ..db import DEFAULT_ORG
from ..limits import TooMany
from ..workspace import Engine, Platform

PUBLIC_PATHS: set[str] = set()       # filled by `public`; tests compare it with the routes that have no check


@dataclass
class Caller:
    who: Principal
    user: dict | None                # None for the engine token
    platform: Platform

    @property
    def ws(self) -> Engine:
        return self.platform.workspace(self.who.org_id)

    def audit(self, action: str, detail: dict | None = None) -> None:
        self.platform.db.org(self.who.org_id).audit(self.who.name, action, detail)


def platform_of(request: Request) -> Platform:
    return request.app.state.platform


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


def limited(platform: Platform, key: str, limit: int, window: float) -> None:
    try:
        platform.limits.hit(key, limit, window)
    except TooMany as exc:
        raise HTTPException(429, str(exc), {"Retry-After": str(exc.retry_after)}) from exc


def is_engine_token(platform: Platform, supplied: str) -> bool:
    return bool(supplied) and hmac.compare_digest(supplied.encode(), platform.api_token.encode())


def caller(request: Request, platform: Platform = Depends(platform_of)) -> Caller:
    """The engine token stands for whoever runs the installation; anything else must be an access token."""
    header = request.headers.get("authorization", "")
    supplied = header[7:] if header.lower().startswith("bearer ") else ""
    if is_engine_token(platform, supplied):
        name = " ".join(request.headers.get("x-operator", "").split())[:64]
        who = Principal(DEFAULT_ORG, f"{name or 'operator'} (engine token)", "owner", None, True)
        limited(platform, "api:token", platform.settings.rate_limit * 4, 60)
        return Caller(who, None, platform)
    user = platform.accounts.session_user(supplied) if supplied else None
    if user is None:
        if supplied:
            limited(platform, f"badtoken:{client_ip(request)}", 60, 60)
        raise HTTPException(401, "Sign in again: the session is missing or no longer valid")
    limited(platform, f"api:{user['id']}", platform.settings.rate_limit, 60)
    return Caller(Principal(user["org_id"], display(user), user["role"], user["id"], user["platform_admin"], user["session_id"]), user, platform)


def need(permission: str):
    """Dependency: the caller, if their role has the permission."""
    assert permission in PERMISSIONS, permission

    def check(request: Request, call: Caller = Depends(caller)) -> Caller:
        if not call.who.can(permission):
            call.audit("access.refused", {"needs": permission, "role": call.who.role, "path": request.url.path[:200]})
            raise HTTPException(403, f"This needs the role {PERMISSIONS[permission]} or higher. You have the role {call.who.role}")
        return call

    check.permission = permission                                              # type: ignore[attr-defined]
    return check


def installation(request: Request, call: Caller = Depends(caller)) -> Caller:
    """Dependency: somebody who runs this installation, as opposed to one organisation on it."""
    if not call.who.platform_admin:
        call.audit("access.refused", {"needs": "platform_admin", "role": call.who.role, "path": request.url.path[:200]})
        raise HTTPException(403, "Only the administrator of this installation can do that")
    return call


def limit_ip(name: str, limit: int, window: float):
    """Dependency for routes without a sign-in: a limit per address they are called from."""
    def check(request: Request, platform: Platform = Depends(platform_of)) -> None:
        limited(platform, f"{name}:{client_ip(request)}", limit, window)
    return check


class TextIn(BaseModel):
    text: str = Field(max_length=100000)
