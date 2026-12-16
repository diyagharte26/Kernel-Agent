"""Start KernelAgent's server and web UI: ``kernelagent serve`` (or ``python -m kernelagent``)."""
from __future__ import annotations

import contextlib
import os
import sys
import threading
import warnings
import webbrowser

import uvicorn

from .app import create_app
from .config import load_settings
from .workspace import build_engine


def _index_in_background(engine) -> None:
    """The first start builds the local documentation index while KernelAgent already answers."""
    from .kb.ingest import ingest

    def run() -> None:
        try:
            stats = ingest(engine.kb)
            print(f"[kernelagent] documentation index ready: {stats['chunks']} sections", flush=True)
        except Exception as exc:  # noqa: BLE001 - the index is optional; `kernelagent ingest` retries
            print(f"[kernelagent] documentation index failed ({exc.__class__.__name__}); retry with: kernelagent ingest", flush=True)

    threading.Thread(target=run, name="kb-ingest", daemon=True).start()


def shows_secrets() -> bool:
    """Whether the start banner may show the link with the access token: only to a person at a terminal. Under
    systemd, or with the output sent to a file, it would end up in the system journal or a log that others read."""
    try:
        return sys.stdout.isatty() and not os.environ.get("INVOCATION_ID")
    except (AttributeError, ValueError):
        return False


def main(host: str = "", port: int = 0, browser: bool = True) -> None:
    warnings.filterwarnings("ignore", message=".*DSA is deprecated.*")
    settings = load_settings()
    settings.host, settings.port = host or settings.host, port or settings.port
    try:
        engine = build_engine(settings)
    except (RuntimeError, OSError) as exc:
        sys.exit(f"KernelAgent cannot start: {exc}")
    link = f"{settings.base_url}/#token={engine.api_token}"
    hosts, servers = len(engine.inventory.hosts), len(engine.inventory.mcp_servers)
    print(f"KernelAgent      {settings.base_url}")
    print(f"Open             {link if shows_secrets() else 'the link holds the access token, so it is not logged: kernelagent open'}")
    print(f"Data             {settings.data_dir}")
    print(f"Connections      {hosts} hosts, {servers} MCP servers" + ("" if hosts else "   (add yours in the UI, or: kernelagent hosts add)"))
    print(f"Skills           {len(engine.skills.skills)}    Profiles  {len(engine.profiles.profiles)}    "
          f"Docs index  {engine.kb.status()['chunks']} sections")
    if not engine.kb.status()["chunks"] and os.environ.get("KERNELAGENT_AUTO_INGEST", "true").lower() not in ("0", "false", "no", "off"):
        print("                 building the SUSE documentation index in the background (one time, a few minutes)")
        _index_in_background(engine)
    if settings.host not in ("127.0.0.1", "localhost", "::1"):
        print("WARNING: KernelAgent is reachable from other machines over plain HTTP, and holds the credentials of your "
              "fleet. Keep it on 127.0.0.1, or put a TLS reverse proxy in front of it.")
    sys.stdout.flush()
    if browser and os.environ.get("KERNELAGENT_NO_BROWSER", "").lower() not in ("1", "true", "yes"):
        def open_later() -> None:
            with contextlib.suppress(webbrowser.Error):
                webbrowser.open(link)
        threading.Timer(1.5, open_later).start()
    uvicorn.run(create_app(engine), host=settings.host, port=settings.port, log_level="warning", server_header=False)


if __name__ == "__main__":
    main()
