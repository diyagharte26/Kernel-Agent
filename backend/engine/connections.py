"""Connections: the hosts and MCP servers an operator gives this engine access to.

Nothing about a fleet is built into the engine. Each installation is told what it may reach, in one of two ways:

* **In the UI** (the normal path). Entries are stored in the engine database; passwords, private keys and API
  keys are Fernet-encrypted with the key in ``data/secret.key`` and are never sent back to the browser or shown
  to the model.
* **In ``backend/config/inventory.yaml``** (optional, for people who template their configuration). File entries are
  read-only in the UI.

The preferred way to grant SSH access needs no secret at all: the engine has a key pair of its own for each
organisation, kept encrypted in the database. The operator appends the public key to ``authorized_keys`` on a host,
and can revoke access by removing that line.

Four MCP servers belong to every installation (``REQUIRED_MCP``): they are always listed, also before they have an
address, and can be neither removed nor switched off. Any number of others can be added next to them.
"""
from __future__ import annotations

import re
import shlex
from urllib.parse import urlsplit

import asyncssh

from .config import Settings
from .crypto import SecretBox
from .db import OrgDatabase
from .inventory import Host, Inventory, McpServer, load_inventory

REQUIRED_MCP = {
    "trento": "SAP system, HANA and cluster discovery, and configuration checks",
    "mlm": "Registered systems, patches, CVEs and reboots",
    "prometheus": "Metrics: CPU, memory, disk, network and alerts",
    "loki": "Logs of the hosts and services",
}
SSH_KEY = "ssh_key"                  # name of the engine's private key in the organisation's secrets
ON_ENGINE = ("key_file", "agent")    # ways to sign in that use files or an agent of the machine the engine runs on

AUTH_METHODS = {
    "engine_key": "Engine key (recommended): authorise the engine's public key on the host",
    "password": "Password",
    "private_key": "Private key pasted here",
    "key_file": "Key file on the engine host",
    "agent": "SSH agent or default keys of the engine's user",
}
_HOST_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$")
_ADDRESS = re.compile(r"^[A-Za-z0-9\[][A-Za-z0-9.:_\-\[\]%]{0,253}$")
_USER = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.@\\-]{0,63}$")
_MCP_NAME = re.compile(r"^[A-Za-z0-9_]{1,24}$")
_TAG = re.compile(r"[^a-z0-9_.-]+")


class ConnectionRejected(ValueError):
    """A connection entry the operator supplied is not acceptable; the message is shown to them."""


def _tags(raw) -> list[str]:
    items = raw.split(",") if isinstance(raw, str) else list(raw or [])
    out = [_TAG.sub("-", str(t).strip().lower()).strip("-") for t in items]
    return sorted({t for t in out if t})[:16]


def _patterns(raw) -> list[str]:
    items = raw.split(",") if isinstance(raw, str) else list(raw or [])
    return [str(p).strip() for p in items if str(p).strip()][:64]


class Connections:
    def __init__(self, settings: Settings, db: OrgDatabase, box: SecretBox):
        self.settings, self.db, self.box = settings, db, box
        self.file_error = ""

    # ── the engine's own SSH identity ──────────────────────────────────────
    def _key(self) -> dict:
        """The key pair, made on first use. One that an earlier version kept as a file is taken over."""
        stored = self.db.get_secret(SSH_KEY)
        if stored:
            return stored
        old = self.settings.data_dir / "ssh" / "id_ed25519"
        key = (asyncssh.read_private_key(str(old)) if old.is_file() else
               asyncssh.generate_private_key("ssh-ed25519", comment="syspilot-engine"))
        return self.db.add_secret(SSH_KEY, self.box.encrypt(key.export_private_key("openssh").decode()),
                                  key.export_public_key("openssh").decode().strip())

    def public_key(self) -> str:
        return self._key()["public"]

    def authorize_command(self) -> str:
        """What the operator runs on a host, as the login user, to let the engine in."""
        return ("mkdir -p ~/.ssh && chmod 700 ~/.ssh && "
                f"echo {shlex.quote(self.public_key())} >> ~/.ssh/authorized_keys && chmod 600 ~/.ssh/authorized_keys")

    # ── hosts ──────────────────────────────────────────────────────────────
    def save_host(self, raw: dict, existing_name: str | None = None, on_engine: bool = False) -> dict:
        """Validate and store a host. `secret` None keeps the stored one (used when editing). `on_engine` says that
        whoever asks also runs this installation, and so may use key files and the SSH agent of its machine."""
        name = str(raw.get("name") or "").strip()
        address = str(raw.get("address") or "").strip()
        user = str(raw.get("user") or "root").strip()
        auth = str(raw.get("auth") or "engine_key")
        if not _HOST_NAME.match(name):
            raise ConnectionRejected("Name: letters, digits, dot, dash and underscore only (it is how you and the agent refer to the host)")
        if existing_name and name != existing_name:
            raise ConnectionRejected("A host cannot be renamed; remove it and add it again")
        if not _ADDRESS.match(address):
            raise ConnectionRejected("Address must be a host name or an IP address")
        if not _USER.match(user):
            raise ConnectionRejected("User name is not valid")
        if auth not in AUTH_METHODS:
            raise ConnectionRejected(f"Authentication must be one of: {', '.join(AUTH_METHODS)}")
        if auth in ON_ENGINE and not on_engine:
            raise ConnectionRejected("Keys of the engine's own machine can only be used by the administrator of this installation")
        try:
            port = int(raw.get("port") or 22)
        except (TypeError, ValueError):
            port = 0
        if not 1 <= port <= 65535:
            raise ConnectionRejected("Port must be between 1 and 65535")
        stored = self.db.get_host(name)
        if existing_name is None and stored:
            raise ConnectionRejected(f"A host named {name} already exists")
        secret = raw.get("secret")
        key_file = str(raw.get("key_file") or "").strip() if auth == "key_file" else ""
        if auth in ("password", "private_key"):
            if secret:
                if auth == "private_key":
                    secret = str(secret).strip() + "\n"
                    try:
                        asyncssh.import_private_key(secret)
                    except (asyncssh.KeyImportError, asyncssh.KeyEncryptionError, ValueError) as exc:
                        raise ConnectionRejected("That is not a usable private key. Paste an unencrypted OpenSSH or PEM key "
                                               f"({exc})") from exc
                secret_enc = self.box.encrypt(str(secret))
            elif (stored and stored["auth"] == auth and stored["secret_enc"]
                  and (stored["address"], stored["port"], stored["user"]) == (address, port, user)):
                secret_enc = stored["secret_enc"]
            else:
                moved = " again: a saved one is only used for the address and user it was entered for" if stored and stored["secret_enc"] else ""
                raise ConnectionRejected(("Enter the password" if auth == "password" else "Paste the private key") + moved)
        else:
            secret_enc = ""
        if auth == "key_file" and not key_file:
            raise ConnectionRejected("Give the path of the key file on the engine host")
        fields = {
            "address": address, "user": user, "port": port, "auth": auth, "secret_enc": secret_enc, "key_file": key_file,
            "become": bool(raw.get("become")) and user != "root", "tags": _tags(raw.get("tags")),
            "os": str(raw.get("os") or "").strip()[:80], "description": str(raw.get("description") or "").strip()[:200],
        }
        self.db.save_host(name, fields)
        return self.db.get_host(name)  # type: ignore[return-value]

    def _host(self, row: dict) -> Host:
        secret = self.box.decrypt(row["secret_enc"]) if row["secret_enc"] else ""
        if row["auth"] == "engine_key":
            secret = self.box.decrypt(self._key()["value_enc"])
        return Host(
            name=row["name"], address=row["address"], user=row["user"], port=row["port"],
            password=secret if row["auth"] == "password" else "",
            private_key=secret if row["auth"] in ("private_key", "engine_key") else "",
            key_file=row["key_file"],
            become=bool(row["become"]), tags=row["tags"], os=row["os"], description=row["description"],
            auth=row["auth"], source="ui",
        )

    # ── MCP servers ────────────────────────────────────────────────────────
    def save_mcp(self, raw: dict, existing_name: str | None = None) -> dict:
        name = str(raw.get("name") or "").strip()
        url = str(raw.get("url") or "").strip()
        if not _MCP_NAME.match(name):
            raise ConnectionRejected("Name: up to 24 letters, digits or underscores (it prefixes the tool names)")
        if existing_name and name != existing_name:
            raise ConnectionRejected("An MCP server cannot be renamed; remove it and add it again")
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ConnectionRejected("URL must start with http:// or https://")
        stored = self.db.get_mcp_server(name)
        if existing_name is None and stored:
            raise ConnectionRejected(f"An MCP server named {name} already exists")
        key = raw.get("api_key")
        if key is None and stored and stored["api_key_enc"] and urlsplit(stored["url"])[:2] != parts[:2]:
            raise ConnectionRejected("Enter the API key again: a saved one is only sent to the server it was entered for")
        try:
            timeout = max(5, min(int(raw.get("timeout") or 30), 300))
        except (TypeError, ValueError):
            timeout = 30
        fields = {
            "url": url, "api_key_enc": self.box.encrypt(str(key)) if key else (stored["api_key_enc"] if stored and key is None else ""),
            "enabled": raw.get("enabled", True) is not False or name in REQUIRED_MCP, "allow_tools": _patterns(raw.get("allow_tools")),
            "deny_tools": _patterns(raw.get("deny_tools")), "description": str(raw.get("description") or "").strip()[:200],
            "timeout": timeout,
        }
        self.db.save_mcp_server(name, fields)
        return self.db.get_mcp_server(name)  # type: ignore[return-value]

    def _mcp(self, row: dict) -> McpServer:
        return McpServer(name=row["name"], url=row["url"], api_key=self.box.decrypt(row["api_key_enc"]),
                         enabled=bool(row["enabled"]), allow_tools=row["allow_tools"], deny_tools=row["deny_tools"],
                         description=row["description"], timeout=row["timeout"], source="ui")

    # ── assembling what the engine can reach ───────────────────────────────
    def load_into(self, inventory: Inventory) -> Inventory:
        """Rebuild `inventory` in place from the optional file plus the database. UI entries win on a name clash."""
        self.file_error = ""
        try:
            from_file = load_inventory(self.settings.inventory_path)
        except Exception as exc:  # noqa: BLE001 - a broken optional file must not take the engine down
            from_file, self.file_error = Inventory(), f"{self.settings.inventory_path.name} was not loaded: {exc}"
        hosts = dict(from_file.hosts)
        hosts.update({row["name"]: self._host(row) for row in self.db.list_hosts()})
        servers = dict(from_file.mcp_servers)
        servers.update({row["name"]: self._mcp(row) for row in self.db.list_mcp_servers()})
        inventory.hosts.clear()
        inventory.hosts.update(hosts)
        inventory.mcp_servers.clear()
        inventory.mcp_servers.update(servers)
        for name in REQUIRED_MCP.keys() & servers.keys():
            servers[name].enabled = True
        inventory.extra_readonly_commands[:] = from_file.extra_readonly_commands
        return inventory

    @staticmethod
    def missing_mcp(inventory: Inventory) -> dict[str, str]:
        """The servers that belong to every installation and have no address yet."""
        return {name: purpose for name, purpose in REQUIRED_MCP.items() if name not in inventory.mcp_servers}

    def mcp_public(self, server: McpServer) -> dict:
        return {"name": server.name, "required": server.name in REQUIRED_MCP, "configured": True, "url": server.url, "enabled": server.enabled, "has_key": bool(server.api_key),
                "allow_tools": server.allow_tools, "deny_tools": server.deny_tools, "description": server.description,
                "timeout": server.timeout, "source": server.source}

