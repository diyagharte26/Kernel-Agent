"""Start the engine: python -m engine"""
from __future__ import annotations

import sys
import warnings

import uvicorn

from .app import create_app
from .config import load_settings
from .db import DEFAULT_ORG
from .workspace import build_platform


def main() -> None:
    warnings.filterwarnings("ignore", message=".*DSA is deprecated.*")
    settings = load_settings()
    try:
        platform = build_platform(settings)
    except RuntimeError as exc:
        sys.exit(f"The engine cannot start: {exc}")
    engine = platform.workspace(DEFAULT_ORG)
    url = settings.public_url or f"http{'s' if settings.tls_cert else ''}://{settings.host}:{settings.port}"
    print(f"SysPilot Engine  {url}")
    if platform.db.count_users() == 0:
        token = "ENGINE_API_TOKEN" if settings.api_token else str(settings.data_dir / "api_token")
        print(f"First sign-in    run ./syspilot open, or open the address and enter the engine token from {token}")
    hosts, servers = len(engine.inventory.hosts), len(engine.inventory.mcp_servers)
    print(f"Connections      {hosts} hosts, {servers} MCP servers" + ("" if hosts else "   (add yours under Settings → Hosts, or with ./syspilot hosts add)"))
    print(f"Skills           {len(engine.skills.skills)}    Knowledge base  {engine.kb.status()['chunks']} sections")
    if settings.host not in ("127.0.0.1", "localhost", "::1") and not settings.tls_cert and not url.startswith("https://"):
        print("WARNING: reachable from other machines over plain HTTP: passwords and sessions can be read on the network. "
              "Set ENGINE_TLS_CERT and ENGINE_TLS_KEY, or put a TLS reverse proxy in front.")
    sys.stdout.flush()
    uvicorn.run(create_app(platform), host=settings.host, port=settings.port, log_level="warning", server_header=False,
                proxy_headers=True, forwarded_allow_ips=settings.trusted_proxies,
                ssl_certfile=settings.tls_cert or None, ssl_keyfile=settings.tls_key or None)


if __name__ == "__main__":
    main()
