"""What KernelAgent is connected to: models, hosts and MCP servers."""
from __future__ import annotations

import time
from dataclasses import asdict
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import net
from ..connections import AUTH_METHODS, REQUIRED_MCP
from ..crypto import mask
from ..db import Conflict
from ..llm import KINDS, LLMClient, LLMError, build_client, chat_models, make_client
from ..mlm import MlmError
from ..workspace import Engine
from .deps import Caller, caller

router = APIRouter(prefix="/api")


class ProviderIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    kind: str
    base_url: str = Field(default="", max_length=400)
    model: str = Field(min_length=1, max_length=200)
    api_key: str | None = Field(default=None, max_length=2000)
    max_tokens: int | None = Field(default=None, ge=256, le=200000)
    temperature: float | None = Field(default=None, ge=0, le=2)
    context_tokens: int | None = Field(default=None, ge=4000, le=10_000_000)
    fallback: bool = False


class HostIn(BaseModel):
    name: str = Field(min_length=1, max_length=63)
    address: str = Field(min_length=1, max_length=254)
    user: str = Field(default="root", max_length=64)
    port: int = Field(default=22, ge=1, le=65535)
    auth: str = "engine_key"
    secret: str | None = Field(default=None, max_length=20000)   # password or private key; None keeps the stored one
    key_file: str = Field(default="", max_length=400)
    become: bool = False
    tags: list[str] = Field(default_factory=list, max_length=16)
    os: str = Field(default="", max_length=80)
    description: str = Field(default="", max_length=200)


class McpIn(BaseModel):
    name: str = Field(min_length=1, max_length=24)
    url: str = Field(min_length=1, max_length=400)
    api_key: str | None = Field(default=None, max_length=4000)    # None keeps the stored one
    enabled: bool = True
    allow_tools: list[str] = Field(default_factory=list, max_length=64)
    deny_tools: list[str] = Field(default_factory=list, max_length=64)
    description: str = Field(default="", max_length=200)
    timeout: int = Field(default=30, ge=5, le=300)


# ── model providers ────────────────────────────────────────────────────────

def provider_out(ws: Engine, row: dict) -> dict:
    try:
        key = ws.box.decrypt(row.get("api_key_enc") or "")
    except ValueError:
        key = ""
    return {**{k: row[k] for k in ("id", "name", "kind", "base_url", "model", "max_tokens", "temperature", "context_tokens", "fallback", "is_default")},
            "api_key_hint": mask(key), "has_key": bool(key)}


@router.get("/llm")
def providers(call: Caller = Depends(caller)) -> dict:
    return {"kinds": KINDS, "providers": [provider_out(call.ws, p) for p in call.ws.db.list_providers()]}


async def save_provider(call: Caller, pid: str | None, body: ProviderIn) -> dict:
    ws = call.ws
    existing = ws.db.get_provider(pid) if pid else None
    if pid and existing is None:
        raise HTTPException(404, "No such provider")
    if body.kind not in KINDS:
        raise HTTPException(422, f"kind must be one of: {', '.join(KINDS)}")
    base_url = (body.base_url.strip() or ("https://api.anthropic.com" if body.kind == "anthropic" else "")).rstrip("/")
    if not base_url.startswith(("http://", "https://")):
        raise HTTPException(422, "base_url must start with http:// or https://")
    await net.check_url(base_url, ws.private)
    fields = {"name": body.name.strip(), "kind": body.kind, "base_url": base_url, "model": body.model.strip(), "max_tokens": body.max_tokens,
              "temperature": body.temperature, "context_tokens": body.context_tokens, "fallback": body.fallback}
    if body.api_key is not None and (body.api_key or existing is None):
        fields["api_key_enc"] = ws.box.encrypt(body.api_key.strip())
    elif existing and existing["api_key_enc"] and urlsplit(existing["base_url"])[:2] != urlsplit(base_url)[:2]:
        raise HTTPException(422, "Enter the API key again: a saved one is only sent to the server it was entered for")
    try:
        row = ws.db.upsert_provider(pid, fields)
    except Conflict as exc:
        raise HTTPException(409, "A provider with this name already exists") from exc
    call.audit("llm.saved", {"id": row["id"], "name": row["name"], "model": row["model"], "url": base_url})
    return provider_out(ws, row)


@router.post("/llm")
async def add_provider(body: ProviderIn, call: Caller = Depends(caller)) -> dict:
    return await save_provider(call, None, body)


@router.put("/llm/{pid}")
async def update_provider(pid: str, body: ProviderIn, call: Caller = Depends(caller)) -> dict:
    return await save_provider(call, pid, body)


@router.delete("/llm/{pid}")
def delete_provider(pid: str, call: Caller = Depends(caller)) -> dict:
    call.ws.db.delete_provider(pid)
    call.audit("llm.deleted", {"id": pid})
    return {"deleted": True}


@router.post("/llm/{pid}/default")
def default_provider(pid: str, call: Caller = Depends(caller)) -> dict:
    row = call.ws.db.get_provider(pid)
    if row is None:
        raise HTTPException(404, "No such provider")
    call.ws.db.set_default_provider(pid)
    call.audit("llm.default", {"id": pid, "name": row["name"]})
    return {"ok": True}


def llm_client(ws: Engine, pid: str) -> LLMClient:
    row = ws.db.get_provider(pid)
    if row is None:
        raise HTTPException(404, "No such provider")
    try:
        return build_client(row, ws.box, ws.private)
    except (LLMError, ValueError) as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/llm/{pid}/test")
async def test_provider(pid: str, call: Caller = Depends(caller)) -> dict:
    client = llm_client(call.ws, pid)
    started = time.monotonic()
    try:
        reply = await client.complete("You are a connectivity check.",
                                      [{"role": "user", "content": "Reply with the single word: ready"}], [])
    except LLMError as exc:
        return {"ok": False, "error": str(exc)}
    return {"ok": True, "latency_ms": int((time.monotonic() - started) * 1000), "reply": reply.text.strip()[:200]}


async def listed_models(client: LLMClient) -> dict:
    try:
        return {"models": chat_models(await client.list_models())}
    except Exception as exc:  # noqa: BLE001 - shown next to the field, which can still be typed in
        return {"models": [], "error": str(exc)[:300]}


@router.get("/llm/{pid}/models")
async def provider_models(pid: str, call: Caller = Depends(caller)) -> dict:
    return await listed_models(llm_client(call.ws, pid))


class ModelsQuery(BaseModel):
    kind: str
    base_url: str = Field(default="", max_length=400)
    api_key: str | None = Field(default=None, max_length=2000)
    provider_id: str | None = Field(default=None, max_length=64)   # editing: an empty key means the stored one


@router.post("/llm/models")
async def models_for(body: ModelsQuery, call: Caller = Depends(caller)) -> dict:
    """The models an endpoint offers, for the model list of the provider form, before anything is saved."""
    ws = call.ws
    if body.kind not in KINDS:
        raise HTTPException(422, f"kind must be one of: {', '.join(KINDS)}")
    base_url = (body.base_url.strip() or ("https://api.anthropic.com" if body.kind == "anthropic" else "")).rstrip("/")
    if not base_url.startswith(("http://", "https://")):
        raise HTTPException(422, "base_url must start with http:// or https://")
    await net.check_url(base_url, ws.private)
    key = (body.api_key or "").strip()
    existing = ws.db.get_provider(body.provider_id) if body.provider_id and not key else None
    if existing and urlsplit(existing["base_url"])[:2] == urlsplit(base_url)[:2]:
        # The same rule as saving: a stored key only goes to the server it was entered for.
        try:
            key = ws.box.decrypt(existing.get("api_key_enc") or "")
        except ValueError:
            key = ""
    return await listed_models(make_client(body.kind, base_url, "", key, private=ws.private))


# ── hosts ──────────────────────────────────────────────────────────────────

def drop_connection(ws: Engine, name: str) -> None:
    host, forget = ws.inventory.hosts.get(name), getattr(ws.ssh, "forget", None)
    if host is not None and forget is not None:
        forget(host)


def editable_host(ws: Engine, name: str) -> None:
    host = ws.inventory.hosts.get(name)
    if host is None:
        raise HTTPException(404, "No such host")
    if host.source != "ui":
        raise HTTPException(409, f"{name} comes from {ws.settings.inventory_path.name}; change it in that file")


@router.get("/hosts")
def hosts(call: Caller = Depends(caller)) -> list[dict]:
    return [h.public() for h in call.ws.inventory.hosts.values()]


@router.get("/connections")
def connections(call: Caller = Depends(caller)) -> dict:
    ws = call.ws
    return {"auth_methods": AUTH_METHODS,
            "public_key": ws.connections.public_key(), "authorize_command": ws.connections.authorize_command(),
            "inventory_file": str(ws.settings.inventory_path), "file_error": ws.connections.file_error}


@router.post("/hosts")
async def add_host(body: HostIn, call: Caller = Depends(caller)) -> dict:
    ws = call.ws
    existing = ws.inventory.hosts.get(body.name.strip())
    if existing is not None and existing.source != "ui":
        raise HTTPException(409, f"{existing.name} is already defined in {ws.settings.inventory_path.name}")
    await net.check_host(body.address.strip(), body.port, ws.private)
    saved = ws.connections.save_host(body.model_dump(), on_engine=True)
    await ws.resync()
    call.audit("host.added", {"host": saved["name"], "address": saved["address"], "auth": saved["auth"]})
    return ws.inventory.hosts[saved["name"]].public()


@router.put("/hosts/{name}")
async def update_host(name: str, body: HostIn, call: Caller = Depends(caller)) -> dict:
    ws = call.ws
    editable_host(ws, name)
    await net.check_host(body.address.strip(), body.port, ws.private)
    saved = ws.connections.save_host(body.model_dump(), existing_name=name, on_engine=True)
    drop_connection(ws, name)
    await ws.resync()
    call.audit("host.updated", {"host": name, "address": saved["address"], "auth": saved["auth"]})
    return ws.inventory.hosts[name].public()


@router.delete("/hosts/{name}")
async def remove_host(name: str, call: Caller = Depends(caller)) -> dict:
    ws = call.ws
    editable_host(ws, name)
    drop_connection(ws, name)
    ws.db.delete_host(name)
    await ws.resync()
    call.audit("host.removed", {"host": name})
    return {"removed": True}


@router.post("/hosts/{name}/test")
async def test_host(name: str, call: Caller = Depends(caller)) -> dict:
    host = call.ws.inventory.hosts.get(name)
    if host is None:
        raise HTTPException(404, "No such host")
    res = await call.ws.ssh.run(host, "hostname; uname -sr; grep -E '^PRETTY_NAME=' /etc/os-release", 20)
    call.audit("host.tested", {"host": name, "ok": res.ok})
    return {"ok": res.ok, "output": res.stdout.strip(), "error": res.error or res.stderr.strip()}


@router.post("/hosts/{name}/forget-key")
def forget_host_key(name: str, call: Caller = Depends(caller)) -> dict:
    ws = call.ws
    host, keys = ws.inventory.hosts.get(name), getattr(ws.ssh, "keys", None)
    if host is None or keys is None:
        raise HTTPException(404, "No such host")
    drop_connection(ws, name)
    call.audit("ssh.host_key_forgotten", {"host": name})
    return {"forgotten": keys.forget(host)}


@router.post("/inventory/reload")
async def reload_inventory(call: Caller = Depends(caller)) -> dict:
    ws = call.ws
    await ws.resync(mcp_changed=True)
    if ws.connections.file_error:
        raise HTTPException(422, ws.connections.file_error)
    return {"hosts": len(ws.inventory.hosts), "mcp_servers": len(ws.mcp.servers)}


# ── MCP servers ────────────────────────────────────────────────────────────

def mcp_view(ws: Engine) -> list[dict]:
    """The servers every installation has, then the others, with settings (never a key) and live status. One of the
    first that has no address yet is listed too."""
    missing = ws.connections.missing_mcp(ws.inventory)
    out = []
    for name in [*REQUIRED_MCP, *(n for n in ws.inventory.mcp_servers if n not in REQUIRED_MCP)]:
        if name in missing:
            out.append({"name": name, "url": "", "ok": False, "error": "", "tools": [], "enabled": False, "required": True, "configured": False,
                        "has_key": False, "allow_tools": [], "deny_tools": [], "description": missing[name], "timeout": 30, "source": "ui"})
            continue
        server = ws.inventory.mcp_servers[name]
        status = ws.mcp.status.get(name)
        live = asdict(status) if status else {"ok": False, "error": "" if server.enabled else "disabled", "tools": []}
        out.append({**live, **ws.connections.mcp_public(server), "description": server.description or REQUIRED_MCP.get(name, "")})
    return out


@router.get("/mcp")
def mcp(call: Caller = Depends(caller)) -> list[dict]:
    return mcp_view(call.ws)


@router.post("/mcp/refresh")
async def mcp_refresh(call: Caller = Depends(caller)) -> list[dict]:
    await call.ws.mcp.refresh()
    return mcp_view(call.ws)


@router.post("/mcp")
async def add_mcp(body: McpIn, call: Caller = Depends(caller)) -> list[dict]:
    ws = call.ws
    existing = ws.inventory.mcp_servers.get(body.name.strip())
    if existing is not None and existing.source != "ui":
        raise HTTPException(409, f"{existing.name} is already defined in {ws.settings.inventory_path.name}")
    await net.check_url(body.url.strip(), ws.private)
    saved = ws.connections.save_mcp(body.model_dump())
    await ws.resync(mcp_changed=True)
    call.audit("mcp.added", {"server": saved["name"], "url": saved["url"], "allow_tools": saved["allow_tools"]})
    return mcp_view(ws)


@router.put("/mcp/{name}")
async def update_mcp(name: str, body: McpIn, call: Caller = Depends(caller)) -> list[dict]:
    ws = call.ws
    server = ws.inventory.mcp_servers.get(name)
    if server is None:
        raise HTTPException(404, "No such MCP server")
    if server.source != "ui":
        raise HTTPException(409, f"{name} comes from {ws.settings.inventory_path.name}; change it in that file")
    if name in REQUIRED_MCP and not body.enabled:
        raise HTTPException(409, f"{name} is a standard connector and cannot be switched off")
    await net.check_url(body.url.strip(), ws.private)
    saved = ws.connections.save_mcp(body.model_dump(), existing_name=name)
    await ws.resync(mcp_changed=True)
    call.audit("mcp.updated", {"server": name, "url": saved["url"], "allow_tools": saved["allow_tools"]})
    return mcp_view(ws)


@router.delete("/mcp/{name}")
async def remove_mcp(name: str, call: Caller = Depends(caller)) -> list[dict]:
    ws = call.ws
    if name in REQUIRED_MCP:
        raise HTTPException(409, f"{name} is a standard connector and cannot be removed. You can change its address")
    server = ws.inventory.mcp_servers.get(name)
    if server is None:
        raise HTTPException(404, "No such MCP server")
    if server.source != "ui":
        raise HTTPException(409, f"{name} comes from {ws.settings.inventory_path.name}; change it in that file")
    ws.db.delete_mcp_server(name)
    await ws.resync(mcp_changed=True)
    call.audit("mcp.removed", {"server": name})
    return mcp_view(ws)


# ── Multi-Linux Manager API ────────────────────────────────────────────────

class MlmIn(BaseModel):
    url: str = Field(min_length=8, max_length=400)
    user: str = Field(min_length=1, max_length=120)
    password: str | None = Field(default=None, max_length=400)    # None keeps the stored one
    verify: bool = True
    ca_pem: str | None = Field(default=None, max_length=20000)     # None keeps the stored one, "" removes it


def _mlm(call: Caller):
    if call.ws.mlm is None:
        raise HTTPException(404, "The Multi-Linux Manager API is not available in this engine")
    return call.ws.mlm


@router.get("/mlm")
def mlm_settings(call: Caller = Depends(caller)) -> dict:
    return _mlm(call).public()


@router.put("/mlm")
async def save_mlm(body: MlmIn, call: Caller = Depends(caller)) -> dict:
    mlm, url = _mlm(call), body.url.strip()
    if urlsplit(url).scheme != "https":
        raise HTTPException(422, "Use the https:// address of Multi-Linux Manager: the password is sent to it")
    await net.check_url(url, call.ws.private)
    try:
        mlm.save(url, body.user, body.password, body.verify, body.ca_pem)
    except MlmError as exc:
        raise HTTPException(422, str(exc)) from exc
    await mlm.check(force=True)
    call.audit("mlm.saved", {"url": mlm.config.url, "user": mlm.config.user, "verify": mlm.config.verify,
                             "ca": bool(mlm.config.ca_pem), "ok": mlm.status.ok})
    return mlm.public()


@router.delete("/mlm")
def remove_mlm(call: Caller = Depends(caller)) -> dict:
    mlm = _mlm(call)
    mlm.remove()
    call.audit("mlm.removed", {})
    return mlm.public()


@router.post("/mlm/test")
async def test_mlm(call: Caller = Depends(caller)) -> dict:
    mlm = _mlm(call)
    if not mlm.configured:
        raise HTTPException(409, "Add the address, user and password of Multi-Linux Manager first")
    status = await mlm.check(force=True)
    call.audit("mlm.tested", {"url": mlm.config.url, "ok": status.ok})
    return mlm.public()
