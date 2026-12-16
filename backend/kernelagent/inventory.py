"""Fleet inventory: the SSH hosts and MCP servers this engine may reach.

Entries come from the UI (see ``connections.py``) or from an optional YAML file kept out of git.
"""
from __future__ import annotations

import fnmatch
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

_ENV_REF = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}")
_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$")


def _expand(value):
    """Replace ${VAR} with the environment value so secrets can live outside the file."""
    if isinstance(value, str):
        return _ENV_REF.sub(lambda m: os.environ.get(m.group(1), ""), value)
    if isinstance(value, list):
        return [_expand(v) for v in value]
    if isinstance(value, dict):
        return {k: _expand(v) for k, v in value.items()}
    return value


@dataclass
class Host:
    name: str
    address: str
    user: str = "root"
    port: int = 22
    password: str = ""
    key_file: str = ""
    private_key: str = ""  # key material held by the engine (UI-managed hosts); never leaves the process
    become: bool = False  # wrap commands in `sudo -n` when not logging in as root
    tags: list[str] = field(default_factory=list)
    os: str = ""
    description: str = ""
    auth: str = ""         # how the entry was configured; derived from the fields when empty
    source: str = "file"   # file | ui

    def public(self) -> dict:
        """What may be shown to the operator and the model: never a secret."""
        auth = self.auth or ("key_file" if self.key_file else "password" if self.password else "agent")
        return {
            "name": self.name, "address": self.address, "user": self.user, "port": self.port, "become": self.become,
            "tags": self.tags, "os": self.os, "description": self.description, "auth": auth, "source": self.source,
            "key_file": self.key_file if auth == "key_file" else "",
        }


@dataclass
class McpServer:
    name: str
    url: str
    api_key: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    enabled: bool = True
    allow_tools: list[str] = field(default_factory=list)  # extra tools exposed besides read-only ones
    deny_tools: list[str] = field(default_factory=list)
    description: str = ""
    timeout: int = 30
    source: str = "file"   # file | ui


@dataclass
class Inventory:
    hosts: dict[str, Host] = field(default_factory=dict)
    mcp_servers: dict[str, McpServer] = field(default_factory=dict)
    extra_readonly_commands: list[str] = field(default_factory=list)

    def find(self, name: str) -> Host | None:
        """The host that a name from somewhere else means: its inventory name, its address, or its fully qualified
        name (hana-node1.example.com for hana-node1), as integrations such as Trento and MLM report it. None when
        that is not one host."""
        name = name.strip().lower()
        hits = [h for h in self.hosts.values() if name in (h.name.lower(), h.address.lower())]
        if not hits and "." in name and not name.replace(".", "").isdigit():
            hits = [h for h in self.hosts.values() if h.name.lower() == name.split(".", 1)[0]]
        return hits[0] if len(hits) == 1 else None

    def resolve(self, selectors: list[str]) -> list[Host]:
        """Turn host names, `tag:<tag>` selectors, globs and `all` into a de-duplicated host list."""
        hosts, missing = self.split(selectors)
        if missing:
            raise KeyError(f"No host matches '{missing[0]}'. Known hosts: {', '.join(self.hosts) or 'none'}. "
                           "A machine that is not in the inventory is connected with request_host_access.")
        return hosts

    def split(self, selectors: list[str]) -> tuple[list[Host], list[str]]:
        """Like resolve, but the selectors that match no host are returned in a second list instead of raising."""
        out: dict[str, Host] = {}
        missing: list[str] = []
        for sel in selectors:
            sel = sel.strip()
            if not sel:
                continue
            if sel == "all":
                matched = list(self.hosts.values())
            elif sel.startswith("tag:"):
                matched = [h for h in self.hosts.values() if sel[4:] in h.tags]
            elif sel in self.hosts:
                matched = [self.hosts[sel]]
            else:
                matched = [h for h in self.hosts.values() if fnmatch.fnmatch(h.name, sel) or h.address == sel]
                if not matched and (host := self.find(sel)):
                    matched = [host]
            if not matched:
                missing.append(sel)
            for h in matched:
                out[h.name] = h
        return list(out.values()), missing


def load_inventory(path: Path) -> Inventory:
    inv = Inventory()
    if not path.is_file():
        return inv
    raw = _expand(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
    for item in raw.get("hosts") or []:
        name = str(item.get("name", ""))
        if not _NAME.match(name):
            raise ValueError(f"Invalid host name in inventory: {name!r}")
        if not item.get("address"):
            raise ValueError(f"Host {name} has no address")
        inv.hosts[name] = Host(
            name=name, address=str(item["address"]), user=str(item.get("user", "root")),
            port=int(item.get("port", 22)), password=str(item.get("password", "") or ""),
            key_file=str(item.get("key_file", "") or ""), become=bool(item.get("become", False)),
            tags=[str(t) for t in item.get("tags") or []], os=str(item.get("os", "")),
            description=str(item.get("description", "")),
        )
    for item in raw.get("mcp_servers") or []:
        name = str(item.get("name", ""))
        if not re.match(r"^[A-Za-z0-9_]{1,24}$", name):
            raise ValueError(f"Invalid MCP server name: {name!r} (letters, digits, underscore)")
        if not item.get("url"):
            continue
        inv.mcp_servers[name] = McpServer(
            name=name, url=str(item["url"]), api_key=str(item.get("api_key", "") or ""),
            headers={str(k): str(v) for k, v in (item.get("headers") or {}).items()},
            enabled=bool(item.get("enabled", True)),
            allow_tools=[str(t) for t in item.get("allow_tools") or []],
            deny_tools=[str(t) for t in item.get("deny_tools") or []],
            description=str(item.get("description", "")), timeout=int(item.get("timeout", 30)),
        )
    policy = raw.get("policy") or {}
    inv.extra_readonly_commands = [str(c) for c in policy.get("extra_readonly_commands") or []]
    return inv
