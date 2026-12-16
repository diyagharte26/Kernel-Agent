"""SUSE Multi-Linux Manager (Uyuni) through its own HTTP API, signed in with a user and password.

The API reaches everything Multi-Linux Manager can do: systems, patches, software channels and their sync, Content
Lifecycle Management, snapshots, Ansible control nodes and playbooks, scheduled actions. It also describes itself
(``api.getApiCallList``), so the agent finds the method it needs instead of guessing one.

Calling convention (as the server implements it): ``namespace.sub.method`` is ``/rhn/manager/api/namespace/sub/method``;
a method that reads is a GET with its parameters in the query string, a method that changes something is a POST with a
JSON body; parameters go by their documented names, without ``sessionKey``, because the session is a cookie set by
``/rhn/manager/api/login``. Replies look like ``{"success": true, "result": ...}``.

Safety: the agent calls methods that read directly. A method that changes something runs only from an action plan a
person approved (see remediation.py). Methods about sign-in and credentials are never called, and every result is
masked for secrets before the model sees it.
"""
from __future__ import annotations

import asyncio
import json
import re
import ssl
import time
from dataclasses import dataclass, field

import httpx

from . import net
from .crypto import SecretBox
from .db import Database

SETTING = "mlm_api"
API = "/rhn/manager/api"
CATALOG_FOR = 6 * 3600          # seconds the method catalog is trusted
STATUS_FOR = 300.0              # seconds a successful check is trusted before a chat turn checks again
_METHOD = re.compile(r"^[a-z][A-Za-z0-9]*(\.[a-z][A-Za-z0-9]*)+$")
# The verb a method's name starts with. Methods that read start with one of these.
_READ_VERBS = frozenset({"get", "list", "lookup", "find", "search", "is", "has", "show", "describe", "count", "check",
                         "fetch", "discover", "introspect", "compare", "product", "system", "version"})
# Methods that only read but that the server defines as POST.
_POST_READS = frozenset({"ansible.discoverPlaybooks", "ansible.fetchPlaybookContents", "ansible.introspectInventory"})
# Never called, neither to read nor to change: sign-in, and anything that hands out or sets a credential.
_FORBIDDEN = re.compile(r"(^auth\.)|password|credential|secret|privatekey|private_key|sessionkey|token|"
                        r"getRegistrationKey|getCertificate|keyPair", re.I)
# Methods whose result is the id (or ids) of a scheduled action that can be followed until it finishes.
_NOT_ACTIONS = frozenset({"actionchain.scheduleChain"})
_HIGH = re.compile(r"reboot|delete|remove|rollback|wipe|unentitle|deregister|scriptrun|applyhighstate|applystates|"
                   r"changechannels|productmigration|distupgrade|promoteproject|disable|setchildchannels|setbasechannel",
                   re.I)


class MlmError(Exception):
    """A failure the agent and the operator are shown as it is."""


def verb(method: str) -> str:
    last = method.rsplit(".", 1)[-1]
    found = re.match(r"[a-z]+", last)
    return found.group(0) if found else ""


def forbidden(method: str) -> bool:
    return bool(_FORBIDDEN.search(method))


def reads(method: str) -> bool:
    """Whether a method only reads, judged by its name: the API names its methods consistently."""
    namespace = method.rsplit(".", 1)[0]
    return method in _POST_READS or namespace == "api" or namespace.endswith(".search") or verb(method) in _READ_VERBS


def schedules(method: str) -> bool:
    """Whether a method's result is a scheduled action to follow."""
    return verb(method) == "schedule" and method not in _NOT_ACTIONS


def risk(method: str, params: dict) -> tuple[str, str]:
    """(risk, reason) of one change through the API."""
    if method == "ansible.schedulePlaybook":
        if params.get("testMode") is True:
            return "medium", "runs an Ansible playbook in test mode (check mode); a task marked check_mode: false still runs"
        return "high", "runs an Ansible playbook: it can change anything on every host of its inventory"
    if _HIGH.search(method):
        return "high", f"{method} cannot be taken back easily"
    return "medium", f"{method} changes Multi-Linux Manager or the systems it manages"


def _params_text(raw) -> list[str]:
    """A method's parameters as "type name" strings, without the session key."""
    if isinstance(raw, str):
        items = [p.strip() for p in raw.strip("[]() ").split(",")]
    elif isinstance(raw, list):
        items = [str(p).strip() for p in raw]
    else:
        items = []
    return [p for p in items if p and "sessionkey" not in p.replace(" ", "").lower() and "loggedinuser" not in p.lower()]


@dataclass
class Method:
    name: str                      # namespace.method
    params: list[str]              # "type name", one overload
    returns: str = ""

    def line(self) -> str:
        kind = "reads" if reads(self.name) else "CHANGES (propose_action)"
        return f"{self.name}({', '.join(self.params)}) -> {self.returns or '?'}   [{kind}]"


def parse_catalog(result) -> list[Method]:
    """``api.getApiCallList`` groups methods by namespace: {namespace: {signature: {name, parameters, return}}}. Other
    shapes (a list, one namespace) are read as well, so a server version that differs a little still works."""
    found: list[Method] = []

    def add(namespace: str, info: dict, signature: str = "") -> None:
        name = str(info.get("name") or signature.split("(")[0]).strip()
        if not name:
            return
        full = name if "." in name and not namespace else f"{namespace}.{name}" if namespace else name
        found.append(Method(full, _params_text(info.get("parameters")), str(info.get("return") or "").strip()))

    if isinstance(result, dict):
        for namespace, calls in result.items():
            if isinstance(calls, dict) and "name" in calls and isinstance(calls.get("name"), str):
                add("", calls)
            elif isinstance(calls, dict):
                for signature, info in calls.items():
                    if isinstance(info, dict):
                        add(str(namespace), info, str(signature))
            elif isinstance(calls, list):
                for info in calls:
                    if isinstance(info, dict):
                        add(str(namespace), info)
    elif isinstance(result, list):
        for info in result:
            if isinstance(info, dict):
                add(str(info.get("namespace") or ""), info)
    return [m for m in found if _METHOD.match(m.name)]


@dataclass
class MlmConfig:
    url: str = ""
    user: str = ""
    password: str = ""
    verify: bool = True
    ca_pem: str = ""

    @property
    def configured(self) -> bool:
        return bool(self.url and self.user and self.password)


@dataclass
class MlmStatus:
    ok: bool = False
    error: str = ""
    version: str = ""
    checked_at: float = 0.0


@dataclass
class _Session:
    cookies: httpx.Cookies = field(default_factory=httpx.Cookies)
    signed_in: bool = False


class MlmApi:
    def __init__(self, db: Database, box: SecretBox, private: bool = True, transport: httpx.AsyncBaseTransport | None = None,
                 poll_seconds: float = 10.0):
        self.db, self.box, self.private = db, box, private
        self.transport = transport              # tests hand in a fake server
        self.poll_seconds = poll_seconds
        self.status = MlmStatus()
        self._session = _Session()
        self._lock = asyncio.Lock()
        self._catalog: list[Method] = []
        self._catalog_at = 0.0
        self.config = self._load()

    # ── settings ───────────────────────────────────────────────────────────
    def _load(self) -> MlmConfig:
        stored = self.db.get_setting(SETTING)
        value = stored["value"] or {}
        try:
            password = self.box.decrypt(stored["secret_enc"]) if stored["secret_enc"] else ""
        except ValueError:
            password = ""
        return MlmConfig(str(value.get("url") or ""), str(value.get("user") or ""), password,
                         value.get("verify", True) is not False, str(value.get("ca_pem") or ""))

    @property
    def configured(self) -> bool:
        return self.config.configured

    def public(self) -> dict:
        c = self.config
        return {"url": c.url, "user": c.user, "has_password": bool(c.password), "verify": c.verify,
                "has_ca": bool(c.ca_pem), "configured": c.configured,
                "status": {"ok": self.status.ok, "error": self.status.error, "version": self.status.version}}

    def save(self, url: str, user: str, password: str | None, verify: bool, ca_pem: str | None) -> None:
        """password or ca_pem None keeps the stored value; "" removes it."""
        old = self.config
        url = url.strip().rstrip("/")
        if url.endswith(API):
            url = url[: -len(API)]
        if password is None:
            if old.password and old.url and url != old.url:
                raise MlmError("Enter the password again: a saved one is only sent to the server it was entered for")
            password = old.password
        ca = old.ca_pem if ca_pem is None else ca_pem.strip()
        if ca:
            try:
                ssl.create_default_context(cadata=ca)
            except (ssl.SSLError, ValueError) as exc:
                raise MlmError(f"The CA certificate is not a valid PEM certificate: {exc}") from exc
        self.db.set_setting(SETTING, {"url": url, "user": user.strip(), "verify": bool(verify), "ca_pem": ca},
                            self.box.encrypt(password) if password else "")
        self.config = self._load()
        self.forget()

    def remove(self) -> None:
        self.db.set_setting(SETTING, {}, "")
        self.config = MlmConfig()
        self.forget()

    def forget(self) -> None:
        self._session = _Session()
        self.status = MlmStatus()
        self._catalog, self._catalog_at = [], 0.0

    # ── transport ──────────────────────────────────────────────────────────
    def _verify(self):
        if self.config.ca_pem:
            return ssl.create_default_context(cadata=self.config.ca_pem)
        return self.config.verify

    def _client(self, timeout: float) -> httpx.AsyncClient:
        options = {"timeout": httpx.Timeout(timeout, connect=10.0), "cookies": self._session.cookies}
        if self.transport is not None:
            return httpx.AsyncClient(transport=self.transport, follow_redirects=False, trust_env=False, **options)
        return net.client(self.private, verify=self._verify(), **options)

    async def _login(self, client: httpx.AsyncClient) -> None:
        try:
            resp = await client.post(f"{self.config.url}{API}/login",
                                     json={"login": self.config.user, "password": self.config.password})
        except httpx.HTTPError as exc:
            raise MlmError(f"cannot reach {self.config.url}: {exc.__class__.__name__}: {exc}") from exc
        body = _json(resp)
        if resp.status_code in (401, 403) or (isinstance(body, dict) and body.get("success") is False):
            raise MlmError("Multi-Linux Manager refused the user name or password")
        if resp.status_code >= 400:
            raise MlmError(f"HTTP {resp.status_code} from {self.config.url} at sign-in: {resp.text[:200]}")
        self._session.cookies = httpx.Cookies(client.cookies)
        self._session.signed_in = True

    async def call(self, method: str, params: dict | None = None, *, approved: bool = False, timeout: float = 60.0):
        """Call one API method and return its result. A method that changes something needs approved=True, which only
        the executor of an approved action plan passes."""
        if not self.configured:
            raise MlmError("The Multi-Linux Manager API is not set up: add its address, user and password under "
                           "Settings, Connectors")
        if not _METHOD.match(method or ""):
            raise MlmError(f"{method!r} is not a method name such as system.listSystems")
        if forbidden(method):
            raise MlmError(f"{method} is about sign-in or credentials and is never called")
        is_read = reads(method)
        if not is_read and not approved:
            raise MlmError(f"{method} changes something: put it into propose_action for the operator to approve")
        params = params or {}
        post = not is_read or method in _POST_READS
        path = f"{self.config.url}{API}/{method.replace('.', '/')}"
        async with self._lock:
            for attempt in (1, 2):
                async with self._client(timeout) as client:
                    if not self._session.signed_in:
                        await self._login(client)
                    try:
                        resp = await self._send(client, path, params, post)
                        if resp.status_code == 405 and is_read:
                            # For a read, the verb is inferred from the method's name and the server knows better. A
                            # method that changes something is only ever sent as POST, never retried as a GET.
                            resp = await self._send(client, path, params, not post)
                    except httpx.HTTPError as exc:
                        raise MlmError(f"cannot reach {self.config.url}: {exc.__class__.__name__}: {exc}") from exc
                    self._session.cookies = httpx.Cookies(client.cookies)
                body = _json(resp)
                expired = resp.status_code in (401, 403) or (
                    isinstance(body, dict) and body.get("success") is False and
                    re.search(r"session|log ?in|authenticat", str(body.get("message") or ""), re.I))
                if expired and attempt == 1:
                    self._session.signed_in = False
                    continue
                if resp.status_code >= 400:
                    detail = body.get("message") if isinstance(body, dict) else resp.text[:300]
                    raise MlmError(f"HTTP {resp.status_code} from {method}: {detail}")
                if isinstance(body, dict) and "success" in body:
                    if not body.get("success"):
                        raise MlmError(f"{method} failed: {body.get('message') or body}")
                    return body.get("result")
                return body
        raise MlmError(f"{method}: the session could not be renewed")

    @staticmethod
    async def _send(client: httpx.AsyncClient, path: str, params: dict, post: bool) -> httpx.Response:
        if post:
            return await client.post(path, json=params)
        return await client.get(path, params={k: _query(v) for k, v in params.items()})

    # ── what the server offers ─────────────────────────────────────────────
    async def check(self, force: bool = False) -> MlmStatus:
        """Sign in and read the API version, at most every few minutes. Never raises."""
        if not self.configured:
            self.status = MlmStatus()
            return self.status
        if not force and self.status.ok and time.time() - self.status.checked_at < STATUS_FOR:
            return self.status
        try:
            version = await self.call("api.getVersion", timeout=15.0)
            self.status = MlmStatus(True, "", str(version), time.time())
        except MlmError as exc:
            self.status = MlmStatus(False, str(exc)[:300], "", time.time())
        return self.status

    async def catalog(self) -> list[Method]:
        if self._catalog and time.time() - self._catalog_at < CATALOG_FOR:
            return self._catalog
        methods = parse_catalog(await self.call("api.getApiCallList", timeout=60.0))
        if not methods:                                   # one namespace at a time
            namespaces = await self.call("api.getApiNamespaces", timeout=30.0) or {}
            names = list(namespaces) if isinstance(namespaces, dict) else [
                str(n.get("namespace")) for n in namespaces if isinstance(n, dict)]
            for name in names[:200]:
                listed = await self.call("api.getApiNamespaceCallList", {"namespace": name}, timeout=30.0)
                methods += parse_catalog({name: listed})
        if not methods:
            raise MlmError("Multi-Linux Manager did not describe its API (api.getApiCallList returned nothing usable)")
        self._catalog, self._catalog_at = methods, time.time()
        return methods

    async def find(self, query: str, limit: int = 25) -> list[Method]:
        """Methods whose name or parameters match the words of a query, best first. A namespace name lists it."""
        methods = [m for m in await self.catalog() if not forbidden(m.name)]
        query = query.strip()
        prefix = [m for m in methods if m.name.startswith(query.rstrip(".") + ".")]
        if prefix:
            return prefix[: max(limit, 60)]
        words = [w for w in re.split(r"[^a-z0-9]+", query.lower()) if len(w) > 1]

        def score(m: Method) -> int:
            name, rest = m.name.lower(), " ".join(m.params).lower()
            return sum(3 if w in name else 1 if w in rest else 0 for w in words)

        ranked = sorted((m for m in methods if score(m)), key=lambda m: (-score(m), len(m.name)))
        return ranked[:limit]

    async def known(self, method: str) -> bool | None:
        """Whether the server has this method; None when the catalog cannot be read."""
        try:
            return any(m.name == method for m in await self.catalog())
        except MlmError:
            return None

    # ── following a scheduled action ───────────────────────────────────────
    async def follow(self, action_ids: list[int], timeout: float) -> dict:
        """Wait until the systems of each action finished, or the time is up. Per action: the systems that completed,
        failed (with the message Multi-Linux Manager recorded) and are still in progress."""
        deadline = time.monotonic() + timeout
        while True:
            outcome: dict[str, dict] = {}
            for action in action_ids:
                lists: dict = {}
                for state, method in (("completed", "schedule.listCompletedSystems"),
                                      ("failed", "schedule.listFailedSystems"),
                                      ("in_progress", "schedule.listInProgressSystems")):
                    rows = await self.call(method, {"actionId": action}, timeout=30.0) or []
                    lists[state] = [{"id": r.get("server_id"), "name": r.get("server_name"),
                                     "message": str(r.get("message") or "")[:4000]} for r in rows if isinstance(r, dict)]
                lists["finished"] = not lists["in_progress"] and bool(lists["completed"] or lists["failed"])
                outcome[str(action)] = lists
            if all(o["finished"] for o in outcome.values()) or time.monotonic() >= deadline:
                return outcome
            await asyncio.sleep(self.poll_seconds)

    # ── Ansible ────────────────────────────────────────────────────────────
    async def playbook_text(self, control_node: int, playbook_path: str) -> str:
        """The contents of a playbook on a control node, for the person who approves running it."""
        paths = await self.call("ansible.listAnsiblePaths", {"controlNodeId": control_node}, timeout=30.0) or []
        for entry in paths:
            if not isinstance(entry, dict):
                continue
            base = str(entry.get("path") or "").rstrip("/")
            kind = str(entry.get("type") or "").lower()
            if base and "playbook" in kind and playbook_path.startswith(base + "/"):
                return str(await self.call("ansible.fetchPlaybookContents",
                                           {"pathId": entry.get("id"), "playbookRelPath": playbook_path[len(base) + 1:]},
                                           timeout=60.0) or "")
        raise MlmError(f"{playbook_path} is not under a playbook directory of control node {control_node} "
                       "(ansible.listAnsiblePaths)")


def _json(resp: httpx.Response):
    try:
        return resp.json()
    except ValueError:
        return None


def _query(value):
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value)
    return value


def action_ids(result) -> list[int]:
    """The action ids in a scheduling method's result: one id, or a list of them."""
    if isinstance(result, bool):
        return []
    if isinstance(result, int):
        return [result]
    if isinstance(result, list):
        return [r for r in result if isinstance(r, int) and not isinstance(r, bool)]
    return []
