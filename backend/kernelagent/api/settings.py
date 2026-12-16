"""Your own settings: name and look, how long things are kept, the mail server for notifications, and the
audit log."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import __version__
from ..notify import ADDRESS
from .deps import Caller, caller, limited

router = APIRouter(prefix="/api")


class MeIn(BaseModel):
    name: str | None = Field(default=None, max_length=60)
    theme: str | None = Field(default=None, max_length=40)
    mode: str | None = Field(default=None, pattern="^(light|dark|auto)$")
    timezone: str | None = Field(default=None, max_length=60)


class RetentionIn(BaseModel):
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


class EmailIn(BaseModel):
    to: str = Field(min_length=3, max_length=254)


def me_out(call: Caller) -> dict:
    stored = call.ws.db.get_setting("operator")["value"] or {}
    return {"name": stored.get("name") or "", "preferences": {k: v for k, v in stored.items() if k != "name"},
            "version": __version__}


@router.get("/me")
def me(call: Caller = Depends(caller)) -> dict:
    return me_out(call)


@router.patch("/me")
def change_me(body: MeIn, call: Caller = Depends(caller)) -> dict:
    stored = call.ws.db.get_setting("operator")["value"] or {}
    changed = body.model_dump(exclude_none=True)
    if "name" in changed:
        changed["name"] = " ".join(changed["name"].split())
    call.ws.db.set_setting("operator", {**stored, **changed})
    return me_out(call)


def settings_out(call: Caller) -> dict:
    mail = call.ws.db.get_setting("mail")
    return {"retention": call.ws.db.retention(), "mail": {**mail["value"], "has_password": bool(mail["secret_enc"])},
            "data_dir": str(call.ws.settings.data_dir), "base_url": call.ws.settings.base_url, "version": __version__}


@router.get("/settings")
def settings(call: Caller = Depends(caller)) -> dict:
    return settings_out(call)


@router.put("/settings/retention")
def save_retention(body: RetentionIn, call: Caller = Depends(caller)) -> dict:
    current = call.ws.db.retention()
    call.ws.db.set_setting("retention", {**current, **body.model_dump()})
    call.audit("settings.retention", body.model_dump())
    return settings_out(call)


@router.put("/settings/mail")
def save_mail(body: MailIn, call: Caller = Depends(caller)) -> dict:
    call.ws.mailer.save(body.host.strip(), body.port, body.security, body.user.strip(), body.sender.strip(), body.password)
    call.audit("settings.mail", {"host": body.host, "port": body.port, "security": body.security})
    return settings_out(call)


@router.delete("/settings/mail")
def remove_mail(call: Caller = Depends(caller)) -> dict:
    call.ws.db.set_setting("mail", {})
    call.audit("settings.mail_removed", {})
    return settings_out(call)


@router.post("/settings/mail/test")
async def test_mail(body: EmailIn, call: Caller = Depends(caller)) -> dict:
    if not ADDRESS.match(body.to.strip()):
        raise HTTPException(422, "Enter an email address")
    limited(call.ws, "mailtest", 10, 600)
    await call.ws.mailer.send([body.to.strip()], "KernelAgent test message", "The mail server you set up in KernelAgent works.")
    return {"sent": True}


@router.get("/audit")
def audit(limit: int = 200, call: Caller = Depends(caller)) -> list[dict]:
    return call.ws.db.list_audit(max(1, min(limit, 1000)))


@router.get("/audit/verify")
def verify_audit(call: Caller = Depends(caller)) -> dict:
    return call.ws.db.verify_audit()
