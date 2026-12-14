"""The web application: what every request passes through, the API routes, and the UI."""
from __future__ import annotations

import asyncio
import time
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .accounts import AccountError
from .api import auth, chat, connections, knowledge, organisation, schedules
from .connections import ConnectionRejected
from .db import CLIENT_IP, DEFAULT_ORG
from .limits import TooMany
from .memory import MemoryRefused
from .net import AddressRefused
from .notify import NotifyError
from .remediation import NotAllowed, PlanError
from .scheduler import ScheduleError
from .skills import SkillError
from .workspace import Engine, Platform, build_engine, build_platform, discover

MAX_BODY = 1024 * 1024
GOOGLE = "https://accounts.google.com/gsi/"
STATUS = {AddressRefused: 422, ConnectionRejected: 422, MemoryRefused: 422, NotAllowed: 403, NotifyError: 422, PlanError: 409,
          ScheduleError: 422, SkillError: 422}


class Gate:
    """Runs around every request: who sent it (for the audit log), where it came from, how large it is, and the
    response headers that limit what a browser does with the answer.

    Plain ASGI on purpose: it must not buffer the event streams of the chat, and what it sets in a context
    variable has to reach the route."""

    def __init__(self, app, platform: Platform):
        self.app, self.platform = app, platform
        self._google, self._csp, self._until = False, "", 0.0

    def _allowed_origin(self, origin: str, host: str) -> bool:
        return (urlsplit(origin).netloc == host or origin in self.platform.settings.cors_origins
                or origin == self.platform.accounts.public_url())

    def _policy(self) -> str:
        """The content security policy of the UI. Google's script is allowed only where it is used."""
        if time.monotonic() > self._until:
            self._google = bool(self.platform.accounts.google_settings()["client_id"])
            script, style, talk, frame = ((f" {GOOGLE}client", f" {GOOGLE}style", f" {GOOGLE}", GOOGLE) if self._google
                                          else ("", "", "", "'none'"))
            self._csp = (f"default-src 'self'; script-src 'self'{script}; style-src 'self' 'unsafe-inline'{style}; img-src 'self' data:; "
                         f"font-src 'self' data:; connect-src 'self'{talk}; frame-src {frame}; object-src 'none'; base-uri 'none'; "
                         "form-action 'self'; frame-ancestors 'none'")
            self._until = time.monotonic() + 15
        return self._csp

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        CLIENT_IP.set(scope["client"][0] if scope.get("client") else "")
        origin, api = headers.get("origin", ""), scope["path"].startswith("/api/")
        allowed = not origin or self._allowed_origin(origin, headers.get("host", ""))
        listed = origin in self.platform.settings.cors_origins
        length = headers.get("content-length", "0")
        refusal = None
        if scope["method"] == "OPTIONS" and origin and "access-control-request-method" in headers:
            refusal = JSONResponse(None, 204 if listed else 403)
        elif not allowed and scope["method"] not in ("GET", "HEAD"):
            refusal = JSONResponse({"detail": "This request came from a page of another site"}, 403)
        elif not length.isdigit() or int(length) > MAX_BODY:
            refusal = JSONResponse({"detail": "The request is too large"}, 413)

        secure = scope.get("scheme") == "https"
        received = 0

        async def limited_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body") or b"")
            if received > MAX_BODY:                    # a body sent in chunks announces no length
                raise TooLarge
            return message

        async def guarded_send(message):
            if message["type"] == "http.response.start":
                out = [(k, v) for k, v in message["headers"]]
                have = {k.lower() for k, _ in out}

                def add(name: str, value: str) -> None:
                    if name.encode() not in have:
                        out.append((name.encode(), value.encode()))

                add("x-content-type-options", "nosniff")
                add("x-frame-options", "DENY")
                add("content-security-policy", "default-src 'none'; frame-ancestors 'none'" if api else self._policy())
                add("referrer-policy", "strict-origin-when-cross-origin" if self._google else "no-referrer")     # Google checks it
                add("permissions-policy", "camera=(), microphone=(), geolocation=()")
                add("cross-origin-opener-policy", "same-origin-allow-popups")       # Google's sign-in window reports back
                if api:
                    add("cache-control", "no-store")
                if secure:
                    add("strict-transport-security", "max-age=31536000")
                if listed:
                    add("access-control-allow-origin", origin)
                    add("vary", "Origin")
                    add("access-control-allow-headers", "Authorization, Content-Type")
                    add("access-control-allow-methods", "GET, POST, PUT, PATCH, DELETE")
                message = {**message, "headers": out}
            await send(message)

        try:
            await (refusal or self.app)(scope, limited_receive, guarded_send)
        except TooLarge:
            await JSONResponse({"detail": "The request is too large"}, 413)(scope, receive, guarded_send)


class TooLarge(Exception):
    pass


def create_app(engine: Engine | Platform | None = None) -> FastAPI:
    platform = engine.platform if isinstance(engine, Engine) else engine or build_platform()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        first = platform.workspace(DEFAULT_ORG)
        for org in platform.db.list_orgs():
            interrupted = platform.db.org(org["id"]).interrupt_approvals()
            if interrupted:
                print(f"[engine] {interrupted} remediation run(s) of {org['name']} were interrupted by the last shutdown.")
        # In the background: an unreachable MCP server must not delay startup.
        discovery = asyncio.create_task(discover(first))
        platform.scheduler.start()
        yield
        discovery.cancel()
        await platform.scheduler.stop()
        for workspace in platform.open_workspaces():
            await workspace.close()

    docs = platform.settings.api_docs
    app = FastAPI(title="SysPilot Engine", version=__version__, lifespan=lifespan, docs_url="/docs" if docs else None,
                  redoc_url=None, openapi_url="/openapi.json" if docs else None)
    app.state.platform = platform
    app.state.engine = engine
    app.add_middleware(Gate, platform=platform)

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    for module in (auth, chat, connections, knowledge, organisation, schedules):
        app.include_router(module.router)

    ui = platform.settings.ui_dir
    if (ui / "index.html").is_file():
        @app.get("/", include_in_schema=False)
        def index() -> FileResponse:
            return FileResponse(ui / "index.html", headers={"Cache-Control": "no-cache"})

        app.mount("/ui", StaticFiles(directory=ui), name="ui")

    @app.exception_handler(AccountError)
    async def _account_error(_request: Request, exc: AccountError):
        return JSONResponse({"detail": str(exc), "code": exc.code}, exc.status)

    @app.exception_handler(TooMany)
    async def _too_many(_request: Request, exc: TooMany):
        return JSONResponse({"detail": str(exc)}, 429, {"Retry-After": str(exc.retry_after)})

    def plain(status: int):
        async def handler(_request: Request, exc: Exception):
            return JSONResponse({"detail": str(exc)}, status)
        return handler

    for kind, status in STATUS.items():
        app.add_exception_handler(kind, plain(status))
    return app


__all__ = ["build_engine", "build_platform", "create_app"]
