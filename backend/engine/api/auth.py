"""Signing in and out, registration, recovery, and a person's own account."""
from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ..access import PERMISSIONS, allows
from ..accounts import AccountError, display, public
from ..notify import NotifyError
from ..workspace import Platform
from .deps import Caller, caller, client_ip, is_engine_token, limit_ip, platform_of

router = APIRouter(prefix="/api/auth")
COOKIE, COOKIE_PATH = "syspilot_refresh", "/api/auth"


class SignupIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    name: str = Field(default="", max_length=60)
    password: str = Field(min_length=1, max_length=200)
    engine_token: str = Field(default="", max_length=200)


class RegisterIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    name: str = Field(default="", max_length=60)
    password: str = Field(min_length=1, max_length=200)
    organisation: str = Field(default="", max_length=80)


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=200)


class GoogleIn(BaseModel):
    credential: str = Field(min_length=20, max_length=5000)   # the ID token from Google Identity Services
    engine_token: str = Field(default="", max_length=200)


class EmailIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)


class TokenIn(BaseModel):
    token: str = Field(min_length=20, max_length=200)


class VerifyIn(TokenIn):
    purpose: str = Field(max_length=20)


class ResetIn(TokenIn):
    password: str = Field(min_length=1, max_length=200)


class AcceptIn(ResetIn):
    name: str = Field(default="", max_length=60)


class PasswordIn(BaseModel):
    current: str = Field(default="", max_length=200)
    new: str = Field(min_length=1, max_length=200)


class ChangeEmailIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(default="", max_length=200)


class ProfileIn(BaseModel):
    name: str | None = Field(default=None, max_length=60)
    theme: str | None = Field(default=None, max_length=40)
    mode: str | None = Field(default=None, pattern="^(light|dark|auto)$")
    timezone: str | None = Field(default=None, max_length=60)


def own_client(request: Request) -> None:
    """For the routes that act on the cookie: a page of another origin cannot add this header without a CORS
    permission it does not get. SameSite=Strict and the Origin check stand in front of this."""
    if request.headers.get("x-syspilot-client") != "web":
        raise HTTPException(403, "This request did not come from the SysPilot client")


def account(call: Caller = Depends(caller)) -> dict:
    if call.user is None:
        raise HTTPException(400, "The engine token is not an account. Sign in with an account for this")
    return call.user


def me_out(user: dict) -> dict:
    return {**public(user), "preferences": user["preferences"], "permissions": [p for p in PERMISSIONS if allows(user["role"], p)]}


def set_cookie(request: Request, response: Response, platform: Platform, value: str) -> None:
    secure = request.url.scheme == "https" or platform.accounts.public_url().startswith("https://")
    response.set_cookie(COOKIE, value, max_age=platform.settings.session_days * 86400, path=COOKIE_PATH, httponly=True,
                        samesite="strict", secure=secure)


def signed_in(request: Request, response: Response, platform: Platform, user: dict, method: str) -> dict:
    access, refresh = platform.accounts.start_session(user, client_ip(request), request.headers.get("user-agent", ""))
    platform.db.org(user["org_id"]).audit(display(user), "auth.signed_in", {"method": method})
    set_cookie(request, response, platform, refresh)
    return {**access, "user": me_out(platform.db.get_user(user["id"]))}        # type: ignore[arg-type]


sign_in_limit = Depends(limit_ip("signin", 30, 60))
mail_limit = Depends(limit_ip("mail", 10, 600))          # routes that make the engine send mail


@router.get("/config")
def config(platform: Platform = Depends(platform_of)) -> dict:
    return platform.accounts.config()


@router.post("/signup", dependencies=[sign_in_limit])
def signup(body: SignupIn, request: Request, response: Response, platform: Platform = Depends(platform_of)) -> dict:
    """The first accounts: whoever has the engine token has access to the engine's machine and runs the installation."""
    if not is_engine_token(platform, body.engine_token):
        raise HTTPException(403, "Creating an account here needs the engine token, which is in data/api_token on the engine's machine. "
                                 "Otherwise ask somebody in your organisation for an invitation")
    user = platform.accounts.create(body.email, body.name, body.password, role="owner", platform_admin=True, verified=True)
    platform.db.org(user["org_id"]).audit(display(user), "user.created", {"email": user["email"], "method": "engine token", "role": "owner"})
    return signed_in(request, response, platform, user, "password")


@router.post("/register", dependencies=[sign_in_limit, mail_limit])
async def register(body: RegisterIn, platform: Platform = Depends(platform_of)) -> dict:
    await platform.accounts.register(body.email, body.name, body.password, body.organisation)
    return {"sent": True}


@router.post("/login", dependencies=[sign_in_limit])
def login(body: LoginIn, request: Request, response: Response, platform: Platform = Depends(platform_of)) -> dict:
    return signed_in(request, response, platform, platform.accounts.login(body.email, body.password, client_ip(request)), "password")


@router.post("/google", dependencies=[sign_in_limit])
async def google(body: GoogleIn, request: Request, response: Response, platform: Platform = Depends(platform_of)) -> dict:
    user, created = await platform.accounts.google_login(body.credential, is_engine_token(platform, body.engine_token))
    if created:
        platform.db.org(user["org_id"]).audit(display(user), "user.created", {"email": user["email"], "method": "google", "role": user["role"]})
    return signed_in(request, response, platform, user, "google")


@router.post("/verify/resend", dependencies=[sign_in_limit, mail_limit])
async def resend(body: LoginIn, request: Request, platform: Platform = Depends(platform_of)) -> dict:
    """Asks for the password, so that nobody can have mail sent to somebody else."""
    try:
        platform.accounts.login(body.email, body.password, client_ip(request))
    except AccountError as exc:
        if exc.code != "unverified":
            raise
        user = platform.db.get_user_by_email(body.email.strip().lower())
        if user:
            await platform.accounts.send_verification(user)
    return {"sent": True}


@router.post("/verify", dependencies=[sign_in_limit])
def verify(body: VerifyIn, platform: Platform = Depends(platform_of)) -> dict:
    """The link proves the address, not who opened it: the person signs in afterwards."""
    return {"verified": True, "email": platform.accounts.verify(body.purpose, body.token)["email"]}


@router.post("/forgot", dependencies=[mail_limit])
async def forgot(body: EmailIn, later: BackgroundTasks, platform: Platform = Depends(platform_of)) -> dict:
    """The same reply, as fast, whether or not there is such an account: the mail goes out afterwards."""
    async def send() -> None:
        try:
            await platform.accounts.forgot(body.email)
        except (NotifyError, AccountError) as exc:
            print(f"[engine] recovery mail was not sent: {exc}", flush=True)

    later.add_task(send)
    return {"sent": platform.mailer.ready}


@router.post("/reset", dependencies=[sign_in_limit])
def reset(body: ResetIn, platform: Platform = Depends(platform_of)) -> dict:
    return {"saved": True, "email": platform.accounts.reset_password(body.token, body.password)["email"]}


@router.post("/invitation", dependencies=[sign_in_limit])
def invitation(body: TokenIn, platform: Platform = Depends(platform_of)) -> dict:
    return platform.accounts.invitation(body.token)


@router.post("/accept", dependencies=[sign_in_limit])
def accept(body: AcceptIn, request: Request, response: Response, platform: Platform = Depends(platform_of)) -> dict:
    user = platform.accounts.accept_invitation(body.token, body.name, body.password)
    platform.db.org(user["org_id"]).audit(display(user), "user.created", {"email": user["email"], "method": "invitation", "role": user["role"]})
    return signed_in(request, response, platform, user, "invitation")


@router.post("/refresh", dependencies=[Depends(own_client), Depends(limit_ip("refresh", 120, 60))])
def refresh(request: Request, response: Response, platform: Platform = Depends(platform_of)) -> dict:
    access, replacement, user = platform.accounts.refresh(request.cookies.get(COOKIE, ""))
    if replacement:
        set_cookie(request, response, platform, replacement)
    return {**access, "user": me_out(user)}


@router.post("/logout", dependencies=[Depends(own_client)])
def logout(request: Request, response: Response, platform: Platform = Depends(platform_of)) -> dict:
    """Works with an expired access token too: the cookie says which session ends."""
    platform.accounts.end(request.cookies.get(COOKIE, ""))
    response.delete_cookie(COOKIE, path=COOKIE_PATH, httponly=True, samesite="strict")
    return {"signed_out": True}


# ── one's own account ──────────────────────────────────────────────────────

@router.get("/me")
def me(call: Caller = Depends(caller)) -> dict:
    if call.user is None:
        return {"via": "token", "user": None, "permissions": list(PERMISSIONS), "platform_admin": True}
    org = call.platform.db.get_org(call.who.org_id) or {}
    return {"via": "account", "user": me_out(call.user), "organisation": org.get("name", "")}


@router.patch("/me")
def profile(body: ProfileIn, user: dict = Depends(account), platform: Platform = Depends(platform_of)) -> dict:
    changed = body.model_dump(exclude_none=True)
    fields: dict = {}
    if "name" in changed:
        fields["name"] = " ".join(changed.pop("name").split())
    if changed:
        fields["preferences"] = {**user["preferences"], **changed}
    return me_out(platform.db.update_user(user["id"], **fields) if fields else user)     # type: ignore[arg-type]


@router.post("/password")
def password(body: PasswordIn, call: Caller = Depends(caller), user: dict = Depends(account)) -> dict:
    """Ends every other session of this account."""
    call.platform.accounts.set_password(user, body.current, body.new)
    call.audit("user.password_changed", {})
    return {"saved": True}


@router.post("/email", dependencies=[mail_limit])
async def email(body: ChangeEmailIn, call: Caller = Depends(caller), user: dict = Depends(account)) -> dict:
    await call.platform.accounts.change_email(user, body.password, body.email)
    call.audit("user.email_change_requested", {"to": body.email.strip().lower()})
    return {"sent": True}


@router.post("/google/link")
async def link(body: GoogleIn, call: Caller = Depends(caller), user: dict = Depends(account)) -> dict:
    saved = await call.platform.accounts.link_google(user, body.credential)
    call.audit("user.google_connected", {})
    return me_out(saved)


@router.delete("/google/link")
def unlink(call: Caller = Depends(caller), user: dict = Depends(account)) -> dict:
    if not user["password_hash"]:
        raise HTTPException(409, "Set a password first, or you could not sign in any more")
    saved = call.platform.db.update_user(user["id"], google_sub=None)
    call.audit("user.google_disconnected", {})
    return me_out(saved)                                                       # type: ignore[arg-type]


@router.get("/sessions")
def sessions(user: dict = Depends(account), platform: Platform = Depends(platform_of)) -> list[dict]:
    return [{**s, "current": s["id"] == user["session_id"]} for s in platform.db.list_auth_sessions(user["id"])]


@router.delete("/sessions/{sid}")
def end_session(sid: str, call: Caller = Depends(caller), user: dict = Depends(account)) -> dict:
    """`others` ends every session but the one that asks."""
    db = call.platform.db
    ended = db.end_sessions(user["id"], keep=user["session_id"]) if sid == "others" else db.end_sessions(user["id"], only=sid)
    call.audit("auth.sessions_ended", {"count": ended})
    return {"ended": ended}
