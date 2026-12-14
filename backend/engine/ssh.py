"""SSH execution over asyncssh with trust-on-first-use host keys and server-side timeouts."""
from __future__ import annotations

import asyncio
import json
import shlex
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Protocol

import asyncssh

from . import net
from .config import Settings
from .inventory import Host
from .policy import redact

MAX_CAPTURE = 200_000  # characters kept per stream


@dataclass
class CommandResult:
    host: str
    command: str
    exit_status: int | None = None
    stdout: str = ""
    stderr: str = ""
    duration: float = 0.0
    error: str = ""
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return self.exit_status == 0 and not self.error

    def to_dict(self) -> dict:
        return asdict(self)

    def render(self, limit: int = 12000) -> str:
        """Compact text form for the model: exit code, then stdout/stderr clipped head+tail."""
        if self.error:
            return f"[{self.host}] ERROR: {self.error}"
        parts = [f"[{self.host}] exit={self.exit_status} ({self.duration:.1f}s)"]
        if self.timed_out:
            parts.append("TIMED OUT")
        if self.stdout.strip():
            parts.append(clip(self.stdout.rstrip(), limit))
        if self.stderr.strip():
            parts.append("--- stderr ---\n" + clip(self.stderr.rstrip(), max(limit // 4, 500)))
        return "\n".join(parts)


def clip(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    head, tail = int(limit * 0.6), int(limit * 0.4)
    return f"{text[:head]}\n… [{len(text) - head - tail} characters omitted] …\n{text[-tail:]}"


class Executor(Protocol):
    async def run(self, host: Host, command: str, timeout: int | None = None) -> CommandResult: ...
    async def close(self) -> None: ...


class HostKeyStore:
    """Trust on first use: the first key seen for an address is pinned; a later change is refused."""

    def __init__(self, path: Path):
        self.path = path
        self._keys: dict[str, str] = json.loads(path.read_text()) if path.is_file() else {}

    def get(self, host: Host) -> str | None:
        return self._keys.get(f"{host.address}:{host.port}")

    def pin(self, host: Host, key: str) -> None:
        self._keys[f"{host.address}:{host.port}"] = key
        self.path.write_text(json.dumps(self._keys, indent=2))

    def forget(self, host: Host) -> bool:
        removed = self._keys.pop(f"{host.address}:{host.port}", None) is not None
        if removed:
            self.path.write_text(json.dumps(self._keys, indent=2))
        return removed


AUTH_RETRY_AFTER = 60.0     # seconds a refused login is remembered before the same sign-in details are tried again


class LoginRefusedRecently(Exception):
    pass


class SSHExecutor:
    def __init__(self, settings: Settings, private: bool = False):
        self.settings, self.private = settings, private
        self.keys = HostKeyStore(settings.known_hosts_path)
        self._conns: dict[str, asyncssh.SSHClientConnection] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._refused: dict[str, float] = {}     # host name -> when its login was last refused (time.monotonic())

    async def _connect(self, host: Host) -> asyncssh.SSHClientConnection:
        # The address that was checked is the one that is dialled; a name is not resolved a second time.
        address = (await net.resolve(host.address, host.port, self.private))[0]
        pinned = self.keys.get(host)
        if pinned is None:
            key = await asyncio.wait_for(
                asyncssh.get_server_host_key(address, host.port), self.settings.ssh_connect_timeout
            )
            if key is None:
                raise ConnectionError("server did not present a host key")
            pinned = key.export_public_key("openssh").decode().strip()
            self.keys.pin(host, pinned)
        pattern = address if host.port == 22 else f"[{address}]:{host.port}"
        options: dict = {
            "username": host.user,
            "known_hosts": asyncssh.import_known_hosts(f"{pattern} {pinned}\n"),
            "connect_timeout": self.settings.ssh_connect_timeout,
            "keepalive_interval": 30,
        }
        if host.private_key:
            options["client_keys"] = [asyncssh.import_private_key(host.private_key)]
        elif host.key_file:
            options["client_keys"] = [str(Path(host.key_file).expanduser())]
        if host.password:
            options["password"] = host.password
            if not host.key_file and not host.private_key:
                options["client_keys"] = None
        return await asyncssh.connect(address, host.port, **options)

    async def _connection(self, host: Host) -> asyncssh.SSHClientConnection:
        lock = self._locks.setdefault(host.name, asyncio.Lock())
        async with lock:
            conn = self._conns.get(host.name)
            if conn is None or conn.is_closed():
                # An agent sends several commands at once. If the first login is refused, the ones queued behind
                # it must not each try the same password again: hosts lock accounts and block addresses for that.
                refused = self._refused.get(host.name)
                if refused is not None and time.monotonic() - refused < AUTH_RETRY_AFTER:
                    raise LoginRefusedRecently
                try:
                    conn = await self._connect(host)
                except asyncssh.PermissionDenied:
                    self._refused[host.name] = time.monotonic()
                    raise
                self._refused.pop(host.name, None)
                self._conns[host.name] = conn
            return conn

    def _wrap(self, host: Host, command: str, timeout: int) -> str:
        # The remote `timeout` kills the process tree on the host; closing the channel alone would not.
        wrapped = f"timeout -k 10 {int(timeout)} bash -c {shlex.quote(command)}"
        if host.become and host.user != "root":
            wrapped = f"sudo -n {wrapped}"
        return wrapped

    async def run(self, host: Host, command: str, timeout: int | None = None) -> CommandResult:
        timeout = timeout or self.settings.ssh_command_timeout
        result = CommandResult(host=host.name, command=command)
        started = time.monotonic()
        try:
            conn = await self._connection(host)
            proc = await asyncio.wait_for(
                conn.run(self._wrap(host, command, timeout), check=False, stdin=asyncssh.DEVNULL,
                         encoding="utf-8", errors="replace"),
                timeout + 20,
            )
            result.exit_status = proc.exit_status if proc.exit_status is not None else -1
            result.stdout = redact(str(proc.stdout or "")[:MAX_CAPTURE])
            result.stderr = redact(str(proc.stderr or "")[:MAX_CAPTURE])
            result.timed_out = result.exit_status in (124, 137)
        except asyncssh.HostKeyNotVerifiable:
            result.error = (
                f"Host key for {host.address} does not match the key pinned on first contact. "
                "If the host was reinstalled, an operator must clear the pinned key before reconnecting."
            )
        except asyncssh.PermissionDenied:
            result.error = f"SSH authentication failed for {host.user}@{host.address}"
        except LoginRefusedRecently:
            result.error = (f"SSH authentication failed for {host.user}@{host.address} a moment ago. It is not tried again "
                            f"for {int(AUTH_RETRY_AFTER)} s, so that the account is not locked. The operator needs to "
                            f"correct the sign-in details of {host.name} (Settings, Hosts); do not retry until then.")
        except (asyncssh.KeyImportError, asyncssh.KeyEncryptionError, FileNotFoundError) as exc:
            result.error = f"The SSH key configured for {host.name} cannot be used: {exc}"
        except (asyncio.TimeoutError, TimeoutError):
            result.error, result.timed_out = f"No response within {timeout + 20}s", True
            self._drop(host)
        except net.AddressRefused as exc:
            result.error = f"SSH refused: {exc}"
        except (OSError, asyncssh.Error) as exc:
            result.error = f"SSH failure: {exc}"
            self._drop(host)
        result.duration = round(time.monotonic() - started, 2)
        return result

    def forget(self, host: Host) -> None:
        """Close the cached connection: the host's entry changed or was removed."""
        self._refused.pop(host.name, None)       # new sign-in details deserve a try straight away
        self._drop(host)

    def _drop(self, host: Host) -> None:
        conn = self._conns.pop(host.name, None)
        if conn is not None:
            conn.close()

    async def close(self) -> None:
        for conn in self._conns.values():
            conn.close()
        self._conns.clear()
