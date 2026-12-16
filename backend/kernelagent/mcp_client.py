"""Minimal MCP client (Streamable HTTP, JSON-RPC 2.0) for Trento, Prometheus, Loki and similar servers.

Tools that read are called by the agent directly: those the server annotates as read-only and those whose name is
plainly a query. A tool that changes something is never called directly. If the operator lists it under
``allow_tools``, the agent may put it into an action plan (propose_action), which runs only after a person approves
it; otherwise it is withheld. A tool that is neither recognisably a query nor a change is withheld unless the
operator lists it, and is then treated as a query.

The client announces no elicitation capability. Servers that ask their own "Continue?" question through elicitation
treat such a client as responsible for confirmation, and KernelAgent is: a change tool only ever runs from a plan
that a person approved.
"""
from __future__ import annotations

import asyncio
import fnmatch
import json
import re
import time
from dataclasses import dataclass, field

import httpx

from . import net
from .inventory import McpServer

PROTOCOL_VERSION = "2025-03-26"
FRESH_FOR = 120.0          # seconds a discovery is trusted before a chat turn looks again
RETRY_DOWN_AFTER = 20.0    # ... and this soon while a server is unreachable, so it is picked up when it returns
CHECK_BUDGET = 8.0         # seconds a chat turn waits for that look; after it the turn goes on with what is known
_READ_WORDS = ("get|list|read|query|search|describe|show|fetch|find|count|label|labels|series|metadata|health|status|"
               "info|targets|alerts|rules|stats|version|index|overview|catalog|last|details|summarize|summary|check|"
               "lookup|inspect")
_READ_NAME = re.compile(rf"(^|[_\-.])({_READ_WORDS})([_\-.]|$)", re.I)
# The verb a tool's name starts with decides when it is a query: list_systems_needing_update_for_cve lists systems,
# list_systems_needing_reboot reboots nothing. Split on separators and on camelCase (listSystems).
_LEADING_READ = re.compile(rf"^({_READ_WORDS})(?:[_\-.]|(?=[A-Z])|$)")
# A connector whose job is to observe (metrics, logs) answers queries and changes nothing that the agent could use to
# change a host. Some of these servers mark every tool as state-changing (the Grafana Loki MCP server does), which
# would leave the agent without logs; on such a connector a tool whose name is a query counts as one.
_OBSERVES = re.compile(r"\b(metrics?|logs?|logging|monitoring|observability|prometheus|loki)\b", re.I)


def observes(server: McpServer) -> bool:
    """Whether a connector is there for metrics or logs, by its name and description."""
    return bool(_OBSERVES.search(f"{server.name} {server.description}"))
_WRITE_NAME = re.compile(
    r"(^|[_\-.])(create|delete|remove|update|set|put|post|patch|apply|execute_operation|start|stop|restart|"
    r"request|silence|push|write|deregister|cleanup|schedule|cancel|add|reboot|sync|run|trigger|enable|disable|"
    r"register|install|upgrade|rollback|assign|unassign|subscribe|unsubscribe|kill|reset|import|clone|promote|build|"
    r"deploy|migrate|bootstrap|rename|move|send|archive|attach|detach|lock|unlock|approve|revoke|grant|provision)"
    r"([_\-.]|$)", re.I)


class McpError(Exception):
    pass


@dataclass
class McpTool:
    server: str
    name: str            # name on the MCP server
    exposed_as: str      # name the model sees
    description: str
    schema: dict
    exposed: bool        # called by the agent directly: it reads
    reason: str = ""
    action: bool = False # changes something and the operator allows it: only in an approved action plan
    destructive: bool = False


@dataclass
class McpStatus:
    name: str
    url: str
    ok: bool = False
    error: str = ""
    tools: list[McpTool] = field(default_factory=list)


def _parse_response(resp: httpx.Response, request_id: int) -> dict:
    """A Streamable HTTP server answers with plain JSON or with an SSE stream carrying the reply."""
    ctype = resp.headers.get("content-type", "")
    if "text/event-stream" in ctype:
        fallback = None
        for line in resp.text.splitlines():
            if not line.startswith("data:"):
                continue
            try:
                msg = json.loads(line[5:].strip())
            except ValueError:
                continue
            if isinstance(msg, dict) and msg.get("id") == request_id:
                return msg
            fallback = fallback or (msg if isinstance(msg, dict) and ("result" in msg or "error" in msg) else None)
        if fallback:
            return fallback
        raise McpError("no JSON-RPC reply in event stream")
    try:
        return resp.json()
    except ValueError as exc:
        raise McpError(f"non-JSON reply (HTTP {resp.status_code}): {resp.text[:200]}") from exc


class McpBridge:
    def __init__(self, servers: dict[str, McpServer], private: bool = False):
        self.private = private
        self.servers = {n: s for n, s in servers.items() if s.enabled}
        self.status: dict[str, McpStatus] = {}
        self._by_exposed: dict[str, McpTool] = {}
        self.checked_at = 0.0                          # time.monotonic() of the last finished discovery
        self._checking: asyncio.Task | None = None

    def _headers(self, server: McpServer) -> dict:
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}
        if server.api_key:
            headers["Authorization"] = f"Bearer {server.api_key}"
        headers.update(server.headers)
        return headers

    async def _rpc(self, server: McpServer, method: str, params: dict) -> dict:
        """One short-lived session per request: initialize, acknowledge, call."""
        headers = self._headers(server)
        async with net.client(self.private, timeout=server.timeout) as client:
            async def send(payload: dict) -> httpx.Response:
                try:
                    resp = await client.post(server.url, headers=headers, json=payload)
                except httpx.HTTPError as exc:
                    raise McpError(f"cannot reach {server.url}: {exc.__class__.__name__}: {exc}") from exc
                if resp.status_code >= 400:
                    raise McpError(f"HTTP {resp.status_code} from {server.url}: {resp.text[:200]}")
                return resp

            init = await send({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
                "protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                "clientInfo": {"name": "kernelagent", "version": "0.1"}}})
            reply = _parse_response(init, 1)
            if "error" in reply:
                raise McpError(f"initialize failed: {reply['error'].get('message', reply['error'])}")
            if init.headers.get("mcp-session-id"):
                headers["Mcp-Session-Id"] = init.headers["mcp-session-id"]
            negotiated = (reply.get("result") or {}).get("protocolVersion")
            if negotiated:
                headers["MCP-Protocol-Version"] = negotiated
            await send({"jsonrpc": "2.0", "method": "notifications/initialized"})
            reply = _parse_response(await send({"jsonrpc": "2.0", "id": 2, "method": method, "params": params}), 2)
        if "error" in reply:
            err = reply["error"]
            raise McpError(str(err.get("message", err)) if isinstance(err, dict) else str(err))
        return reply.get("result") or {}

    def _classify(self, server: McpServer, tool: dict) -> tuple[bool, str, bool]:
        """(called directly, why, offered for approved action plans)."""
        name = tool.get("name", "")
        if any(fnmatch.fnmatch(name, pat) for pat in server.deny_tools):
            return False, "denied in inventory", False
        allowed = any(fnmatch.fnmatch(name, pat) for pat in server.allow_tools)
        nature, why = self._nature(server, tool)
        if nature == "read":
            return True, why, False
        if nature == "write":
            if allowed:
                return False, f"{why}; allowed in inventory, so only through an approved action plan", True
            return False, f"{why} (add it to allow_tools to let the agent propose it for approval)", False
        if allowed:
            return True, "allowed in inventory", False
        return False, "not recognisably read-only (add it to allow_tools to expose it)", False

    @staticmethod
    def _nature(server: McpServer, tool: dict) -> tuple[str, str]:
        name, hints = tool.get("name", ""), tool.get("annotations") or {}
        if hints.get("readOnlyHint") is True:
            return "read", "server marks it read-only"
        if observes(server) and _READ_NAME.search(name) and not _WRITE_NAME.search(name):
            return "read", "a query on a metrics or logs connector"
        if hints.get("readOnlyHint") is False or hints.get("destructiveHint") is True:
            return "write", "server marks it as state-changing"
        if _LEADING_READ.match(name.lower()) or _LEADING_READ.match(name):
            return "read", "name is a query"
        if _WRITE_NAME.search(name):
            return "write", "name suggests a state change"
        if _READ_NAME.search(name):
            return "read", "name is a query"
        return "unknown", ""

    async def refresh(self) -> dict[str, McpStatus]:
        """Ask every server for its tools, concurrently. The new view replaces the old one in a single step, so a
        chat turn that is running during a refresh keeps a consistent tool list, and one slow server holds up nobody."""
        async def discover(server: McpServer) -> tuple[McpStatus, dict[str, McpTool]]:
            status, exposed_here = McpStatus(name=server.name, url=server.url), {}
            try:
                tools, cursor = [], None
                for _ in range(20):
                    result = await self._rpc(server, "tools/list", {"cursor": cursor} if cursor else {})
                    tools += result.get("tools") or []
                    cursor = result.get("nextCursor")
                    if not cursor:
                        break
                for tool in tools:
                    exposed, reason, action = self._classify(server, tool)
                    alias = re.sub(r"[^A-Za-z0-9_-]", "_", f"mcp_{server.name}_{tool.get('name', '')}")[:64]
                    schema = tool.get("inputSchema") or {"type": "object", "properties": {}}
                    hints = tool.get("annotations") or {}
                    item = McpTool(server.name, tool.get("name", ""), alias, (tool.get("description") or "")[:1024],
                                   schema, exposed, reason, action, hints.get("destructiveHint") is True)
                    status.tools.append(item)
                    if exposed or action:
                        exposed_here[alias] = item
                status.ok = True
            except McpError as exc:
                status.error = str(exc)
            except Exception as exc:  # noqa: BLE001 - a misbehaving server must not break the others
                status.error = f"{exc.__class__.__name__}: {exc}"
            return status, exposed_here

        found = await asyncio.gather(*(discover(server) for server in list(self.servers.values())))
        self.status = {status.name: status for status, _ in found}
        self._by_exposed = {alias: tool for _, tools in found for alias, tool in tools.items()}
        self.checked_at = time.monotonic()
        return self.status

    async def ensure_fresh(self) -> None:
        """Look at the servers again if the last look is old, or sooner while one of them is unreachable.

        A chat turn calls this before it starts, so the agent is told which integrations are connected now and
        not which were when the engine started. It never raises and never waits longer than CHECK_BUDGET: a
        discovery that takes longer finishes in the background and counts for the next turn."""
        if not self.servers:
            return
        down = set(self.status) != set(self.servers) or any(not status.ok for status in self.status.values())
        if self.checked_at and time.monotonic() - self.checked_at < (RETRY_DOWN_AFTER if down else FRESH_FOR):
            return
        if self._checking is None or self._checking.done():
            self._checking = asyncio.create_task(self.refresh())
            self._checking.add_done_callback(lambda task: task.cancelled() or task.exception())
        try:
            await asyncio.wait_for(asyncio.shield(self._checking), CHECK_BUDGET)
        except Exception:  # noqa: BLE001 - slow or failing discovery must not hold up or break a chat turn
            pass

    def exposed_tools(self) -> list[McpTool]:
        """The tools the agent calls directly: the ones that read."""
        return [tool for tool in self._by_exposed.values() if tool.exposed]

    def action_tools(self) -> list[McpTool]:
        """The tools that change something and that the operator allows in approved action plans."""
        return [tool for tool in self._by_exposed.values() if tool.action]

    def has(self, exposed_name: str) -> bool:
        tool = self._by_exposed.get(exposed_name)
        return tool is not None and tool.exposed

    def action_tool(self, exposed_name: str) -> McpTool | None:
        tool = self._by_exposed.get(exposed_name)
        return tool if tool is not None and tool.action else None

    async def call(self, exposed_name: str, arguments: dict, approved: bool = False) -> str:
        """Call a tool. A change tool is called only with approved=True, which the action plan executor alone passes
        after a person approved the plan."""
        tool = self._by_exposed.get(exposed_name)
        if tool is None or not (tool.exposed or (approved and tool.action)):
            raise McpError(f"Unknown MCP tool: {exposed_name}")
        server = self.servers.get(tool.server)
        if server is None:
            raise McpError(f"MCP server {tool.server} is no longer configured")
        result = await self._rpc(server, "tools/call", {"name": tool.name, "arguments": arguments})
        parts = []
        for block in result.get("content") or []:
            if block.get("type") == "text":
                parts.append(block.get("text", ""))
            elif block.get("type") == "resource":
                parts.append(str((block.get("resource") or {}).get("text", "")))
            else:
                parts.append(f"[{block.get('type', 'content')} omitted]")
        text = "\n".join(p for p in parts if p)
        if not text and result.get("structuredContent") is not None:
            text = json.dumps(result["structuredContent"], indent=1)
        return ("MCP tool reported an error:\n" + text) if result.get("isError") else (text or "(empty result)")
