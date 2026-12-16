"""The web application: what every request passes through, the API routes, and the UI."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .api import chat, connections, knowledge, profiles, schedules, settings
from .connections import ConnectionRejected
from .db import CLIENT_IP
from .limits import TooMany
from .memory import MemoryRefused
from .net import AddressRefused
from .notify import NotifyError
from .profiles import ProfileError
from .remediation import PlanError
from .scheduler import ScheduleError
from .skills import SkillError
from .workspace import Engine, build_engine, discover

MAX_BODY = 1024 * 1024
STATUS = {AddressRefused: 422, ConnectionRejected: 422, MemoryRefused: 422, NotifyError: 422, PlanError: 409,
          ProfileError: 422, ScheduleError: 422, SkillError: 422}
CSP = ("default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self' data:; "
       "connect-src 'self'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'")


def allowed_hosts(settings) -> frozenset[str] | None:
    """The host names a request may be addressed to. While KernelAgent listens on this machine only, a request for
    any other name comes from a web page that pointed its own domain at 127.0.0.1 (DNS rebinding) and is refused.
    Listening on all addresses, the names are not known in advance: only KERNELAGENT_ALLOWED_HOSTS, if set, applies."""
    if settings.host in ("0.0.0.0", "::", "") and not settings.allowed_hosts:
        return None
    names = {"127.0.0.1", "localhost", "::1", settings.host, *settings.allowed_hosts}
    if settings.public_url:
        names.add(urlsplit(settings.public_url).hostname or "")
    return frozenset(n.lower().strip("[]") for n in names if n)


class Gate:
    """Runs around every request: which host it is addressed to, where it came from, how large it is, and the
    response headers that limit what a browser does with the answer. Plain ASGI on purpose: it must not buffer the
    event streams of the chat."""

    def __init__(self, app, hosts: frozenset[str] | None = None):
        self.app, self.hosts = app, hosts

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope["headers"]}
        CLIENT_IP.set(scope["client"][0] if scope.get("client") else "")
        origin, api = headers.get("origin", ""), scope["path"].startswith("/api/")
        same_site = not origin or urlsplit(origin).netloc == headers.get("host", "")
        length = headers.get("content-length", "0")
        refusal = None
        host = (urlsplit("//" + headers.get("host", "")).hostname or "") if self.hosts is not None else ""
        if self.hosts is not None and host not in self.hosts:
            refusal = JSONResponse({"detail": "Unknown host name. Open KernelAgent at 127.0.0.1, or add the name to "
                                              "KERNELAGENT_ALLOWED_HOSTS"}, 400)
        elif scope["method"] == "OPTIONS" and origin:
            refusal = JSONResponse(None, 403)
        elif not same_site and scope["method"] not in ("GET", "HEAD"):
            refusal = JSONResponse({"detail": "This request came from a page of another site"}, 403)
        elif not length.isdigit() or int(length) > MAX_BODY:
            refusal = JSONResponse({"detail": "The request is too large"}, 413)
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
                add("content-security-policy", "default-src 'none'; frame-ancestors 'none'" if api else CSP)
                add("referrer-policy", "no-referrer")       # the token travels in the address once: never pass it on
                add("permissions-policy", "camera=(), microphone=(), geolocation=()")
                add("cross-origin-opener-policy", "same-origin")      # no other window keeps a handle on this one
                add("cross-origin-resource-policy", "same-origin")    # no other site embeds what this one serves
                if api:
                    add("cache-control", "no-store")
                message = {**message, "headers": out}
            await send(message)

        try:
            await (refusal or self.app)(scope, limited_receive, guarded_send)
        except TooLarge:
            await JSONResponse({"detail": "The request is too large"}, 413)(scope, receive, guarded_send)


class TooLarge(Exception):
    pass


def create_app(engine: Engine | None = None) -> FastAPI:
    engine = engine or build_engine()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        interrupted = engine.db.interrupt_approvals()
        if interrupted:
            print(f"[kernelagent] {interrupted} remediation run(s) were interrupted by the last shutdown.")
        # In the background: an unreachable MCP server must not delay startup.
        discovery = asyncio.create_task(discover(engine))
        engine.scheduler.start()
        yield
        discovery.cancel()
        await engine.scheduler.stop()
        await engine.shutdown()

    docs = engine.settings.api_docs
    app = FastAPI(title="KernelAgent", version=__version__, lifespan=lifespan, docs_url="/docs" if docs else None,
                  redoc_url=None, openapi_url="/openapi.json" if docs else None)
    app.state.engine = engine
    app.add_middleware(Gate, hosts=allowed_hosts(engine.settings))

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok", "version": __version__}

    for module in (chat, connections, knowledge, profiles, schedules, settings):
        app.include_router(module.router)

    ui = engine.settings.ui_dir
    if (ui / "index.html").is_file():
        @app.get("/", include_in_schema=False)
        def index() -> FileResponse:
            return FileResponse(ui / "index.html", headers={"Cache-Control": "no-cache"})

        app.mount("/ui", StaticFiles(directory=ui), name="ui")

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


__all__ = ["build_engine", "create_app"]
