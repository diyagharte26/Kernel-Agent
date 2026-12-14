"""Members, invitations and settings of an organisation, its audit log, and the settings of the installation."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..access import level
from ..accounts import display, public
from ..db import DEFAULT_ORG, RETENTION
from ..notify import ADDRESS, SECURITY
from ..schema import ROLES
from .deps import Caller, installation, limited, need

router = APIRouter(prefix="/api")


class UserIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    name: str = Field(default="", max_length=60)
    password: str = Field(default="", max_length=200)          # empty: the person signs in with Google
    role: str = Field(default="operator", max_length=20)


class UserChange(BaseModel):
    role: str | None = Field(default=None, max_length=20)
    disabled: bool | None = None


class InviteIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    role: str = Field(default="operator", max_length=20)


class OrgIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    tool_output_days: int = Field(default=30, ge=0, le=3650)
    chat_days: int = Field(default=0, ge=0, le=3650)
    audit_days: int = Field(default=365, ge=0, le=3650)


class MailIn(BaseModel):
    host: str = Field(min_length=1, max_length=253)
    port: int = Field(default=587, ge=1, le=65535)
    security: str = "starttls"
    user: str = Field(default="", max_length=254)
    sender: str = Field(min_length=3, max_length=254)
    password: str | None = Field(default=None, max_length=500)   # None keeps the stored one


class GoogleSettingsIn(BaseModel):
    client_id: str = Field(default="", max_length=200)
    allowed: list[str] = Field(default_factory=list, max_length=100)
    role: str = Field(default="viewer", max_length=20)


class SiteIn(BaseModel):
    public_url: str = Field(default="", max_length=300, pattern=r"^$|^https?://[^/\s?#@]+$")


class OrgAccess(BaseModel):
    private_network: bool


class EmailIn(BaseModel):
    to: str = Field(min_length=3, max_length=254)


# ── members ────────────────────────────────────────────────────────────────

@router.get("/users")
def users(call: Caller = Depends(need("members"))) -> dict:
    db = call.ws.db
    return {"users": [{**public(u), "manageable": call.who.may_manage(u) and u["id"] != call.who.user_id} for u in db.list_users()],
            "invites": [{"id": i["hash"], "email": i["data"]["email"], "role": i["data"]["role"], "by": i["data"].get("by", ""),
                         "expires_at": i["expires_at"]} for i in db.list_invites()],
            "roles": [r for r in ROLES if level(r) <= level(call.who.role)]}


def member(call: Caller, uid: str) -> dict:
    """Somebody of the same organisation whom the caller may manage."""
    user = call.ws.db.get_user(uid)
    if user is None:
        raise HTTPException(404, "No such account")
    if user["id"] == call.who.user_id:
        raise HTTPException(409, "You cannot do this to your own account")
    if not call.who.may_manage(user):
        call.audit("access.refused", {"needs": "manage", "account": user["email"]})
        raise HTTPException(403, "This account has more rights than you can manage")
    return user


def keep_an_owner(call: Caller, user: dict) -> None:
    if user["role"] == "owner" and not user["disabled"] and call.ws.db.count_owners() <= 1:
        raise HTTPException(409, "This is the last owner. Make somebody else an owner first")


def grantable(call: Caller, role: str) -> str:
    if role not in ROLES or level(role) > level(call.who.role):
        raise HTTPException(403, "You can give at most the role you have yourself")
    return role


@router.post("/users")
async def add_user(body: UserIn, call: Caller = Depends(need("members"))) -> dict:
    accounts = call.platform.accounts
    user = accounts.create(body.email, body.name, body.password, role=grantable(call, body.role), org_id=call.who.org_id)
    call.audit("user.created", {"email": user["email"], "method": "password" if body.password else "google", "role": user["role"]})
    if user["must_verify"]:
        await accounts.send_verification(user)
    return public(user)


@router.patch("/users/{uid}")
def change_user(uid: str, body: UserChange, call: Caller = Depends(need("members"))) -> dict:
    user = member(call, uid)
    fields = body.model_dump(exclude_none=True)
    if "role" in fields:
        grantable(call, fields["role"])
    if (fields.get("role", "owner") != "owner" or fields.get("disabled")) and user["role"] == "owner":
        keep_an_owner(call, user)
    if not fields:
        return public(user)
    saved = call.platform.db.update_user(uid, **fields)
    if fields.get("disabled"):
        call.platform.db.end_sessions(uid)
    call.audit("user.changed", {"email": user["email"], **{k: {"from": user[k], "to": v} for k, v in fields.items()}})
    return public(saved)                                                       # type: ignore[arg-type]


@router.delete("/users/{uid}")
def remove_user(uid: str, call: Caller = Depends(need("members"))) -> dict:
    user = member(call, uid)
    keep_an_owner(call, user)
    call.ws.db.delete_user(uid)
    call.audit("user.removed", {"email": user["email"]})
    return {"deleted": True}


@router.post("/users/{uid}/recover")
async def recover_user(uid: str, call: Caller = Depends(need("members"))) -> dict:
    """A link with which this person sets a new password: mailed to them, or shown when no mail can be sent."""
    user = member(call, uid)
    result = await call.platform.accounts.recovery_link(user)
    call.audit("user.recovery_started", {"email": user["email"], "mailed": result["mailed"]})
    return result


@router.delete("/users/{uid}/sessions")
def sign_out_user(uid: str, call: Caller = Depends(need("members"))) -> dict:
    user = member(call, uid)
    ended = call.platform.db.end_sessions(uid)
    call.audit("user.signed_out", {"email": user["email"], "count": ended})
    return {"ended": ended}


@router.post("/invites")
async def invite(body: InviteIn, call: Caller = Depends(need("members"))) -> dict:
    limited(call.platform, f"invite:{call.who.org_id}", 30, 3600)
    result = await call.platform.accounts.invite(call.who, body.email, grantable(call, body.role))
    call.audit("user.invited", {"email": result["email"], "role": result["role"], "mailed": result["mailed"]})
    return result


@router.delete("/invites/{iid}")
def withdraw(iid: str, call: Caller = Depends(need("members"))) -> dict:
    if not call.ws.db.delete_invite(iid):
        raise HTTPException(404, "No such invitation")
    call.audit("user.invite_withdrawn", {})
    return {"deleted": True}


# ── the organisation ───────────────────────────────────────────────────────

@router.get("/org")
def org(call: Caller = Depends(need("read"))) -> dict:
    info = call.ws.db.info()
    return {"id": info["id"], "name": info["name"], "private_network": info["private_network"],
            "retention": {**RETENTION, **(info["settings"].get("retention") or {})}}


@router.put("/org")
def save_org(body: OrgIn, call: Caller = Depends(need("org"))) -> dict:
    info = call.ws.db.info()
    retention = {"tool_output_days": body.tool_output_days, "chat_days": body.chat_days, "audit_days": body.audit_days}
    call.platform.db.update_org(call.who.org_id, name=" ".join(body.name.split()), settings={**info["settings"], "retention": retention})
    call.audit("org.changed", {"name": body.name, "retention": retention})
    return org(call)


@router.get("/audit")
def audit(limit: int = 200, call: Caller = Depends(need("audit"))) -> list[dict]:
    return call.ws.db.list_audit(max(1, min(limit, 1000)))


@router.get("/audit/verify")
def verify_audit(call: Caller = Depends(need("audit"))) -> dict:
    return call.ws.db.verify_audit()


# ── the installation ───────────────────────────────────────────────────────

def platform_out(call: Caller) -> dict:
    p = call.platform
    stored = p.db.get_setting("mail")
    google = p.accounts.google_settings()
    return {"mail": {**stored["value"], "has_password": bool(stored["secret_enc"])}, "google": google,
            "google_fixed": bool(p.settings.google_client_id), "public_url": p.accounts.public_url(), "public_url_fixed": bool(p.settings.public_url),
            "open_signup": p.settings.open_signup, "tls": bool(p.settings.tls_cert),
            "orgs": [{"id": o["id"], "name": o["name"], "members": o["members"], "private_network": o["private_network"],
                      "created_at": o["created_at"], "own": o["id"] == call.who.org_id} for o in p.db.list_orgs()]}


@router.get("/platform")
def platform(call: Caller = Depends(installation)) -> dict:
    return platform_out(call)


@router.put("/platform/mail")
def save_mail(body: MailIn, call: Caller = Depends(installation)) -> dict:
    if body.security not in SECURITY:
        raise HTTPException(422, f"security must be one of: {', '.join(SECURITY)}")
    call.platform.mailer.save(body.host.strip(), body.port, body.security, body.user.strip(), body.sender.strip(), body.password)
    call.audit("platform.mail_changed", {"host": body.host, "port": body.port, "security": body.security, "from": body.sender})
    return platform_out(call)


@router.delete("/platform/mail")
def remove_mail(call: Caller = Depends(installation)) -> dict:
    call.platform.db.set_setting("mail", {})
    call.audit("platform.mail_removed", {})
    return platform_out(call)


@router.post("/platform/mail/test")
async def test_mail(body: EmailIn, call: Caller = Depends(installation)) -> dict:
    if not ADDRESS.match(body.to.strip()):
        raise HTTPException(422, "Enter an email address")
    limited(call.platform, "mailtest", 10, 600)
    await call.platform.mailer.send([body.to.strip()], "SysPilot test message", "The mail server of this SysPilot installation works.")
    return {"sent": True}


@router.put("/platform/google")
def save_google(body: GoogleSettingsIn, call: Caller = Depends(installation)) -> dict:
    if call.platform.settings.google_client_id:
        raise HTTPException(409, "Google sign-in is set with ENGINE_GOOGLE_CLIENT_ID; change it there")
    client_id = body.client_id.strip()
    if client_id and not client_id.endswith(".apps.googleusercontent.com"):
        raise HTTPException(422, "A Google client ID ends with .apps.googleusercontent.com")
    allowed = [a.strip().lower() for a in body.allowed if a.strip()]
    bad = [a for a in allowed if not ADDRESS.match(a) and not ADDRESS.match("x" + a)]
    if bad:
        raise HTTPException(422, f"Neither an address nor a @domain: {bad[0][:80]}")
    if body.role not in ROLES[:3]:
        raise HTTPException(422, "Accounts created this way can be viewer, operator or admin")
    call.platform.db.set_setting("google", {"client_id": client_id, "allowed": allowed, "role": body.role})
    call.audit("platform.google_changed", {"client_id": client_id, "allowed": allowed, "role": body.role})
    return platform_out(call)


@router.put("/platform/site")
def save_site(body: SiteIn, call: Caller = Depends(installation)) -> dict:
    if call.platform.settings.public_url:
        raise HTTPException(409, "The address is set with ENGINE_PUBLIC_URL; change it there")
    call.platform.db.set_setting("site", {"public_url": body.public_url})
    call.audit("platform.address_changed", {"public_url": body.public_url})
    return platform_out(call)


@router.patch("/platform/orgs/{org_id}")
async def org_access(org_id: str, body: OrgAccess, call: Caller = Depends(installation)) -> dict:
    """Whether an organisation may connect to private addresses, which are reachable from the engine's network."""
    if call.platform.db.update_org(org_id, private_network=body.private_network) is None:
        raise HTTPException(404, "No such organisation")
    await call.platform.drop_workspace(org_id)
    call.audit("platform.org_changed", {"org": org_id, "private_network": body.private_network})
    return platform_out(call)


@router.delete("/platform/orgs/{org_id}")
async def remove_org(org_id: str, call: Caller = Depends(installation)) -> dict:
    """Remove an organisation with everything it stored in the database."""
    if org_id in (DEFAULT_ORG, call.who.org_id):
        raise HTTPException(409, "The organisation that runs this installation cannot be removed")
    row = call.platform.db.get_org(org_id)
    if row is None:
        raise HTTPException(404, "No such organisation")
    await call.platform.drop_workspace(org_id)
    call.platform.db.delete_org(org_id)
    call.audit("platform.org_removed", {"org": org_id, "name": row["name"]})
    return platform_out(call)


__all__ = ["display", "router"]
