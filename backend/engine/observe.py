"""What the metrics and logs connectors hold, asked of them rather than written into the engine.

Every fleet labels its logs and metrics in its own way: the label that names a machine may be host, hostname or
instance, and an exporter may or may not be installed. Before a chat turn (at most every few minutes) the engine asks
each connector that observes the fleet what it has, and the agent's instructions list the answer: the log labels and
the machines they name, the metric jobs and targets, and which node exporter metrics exist. The tools are found by
their names and input schemas, so this works with any metrics or logs server whose tools follow the usual names.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from datetime import UTC, datetime, timedelta

from .mcp_client import McpError, McpTool, observes

REFRESH_SECONDS = 600
CALL_SECONDS = 10
MAX_VALUES = 40
# Labels that name the machine a log line or a series comes from, in the order they are preferred.
MACHINE_LABELS = ("host", "hostname", "nodename", "node", "machine", "server", "instance")
# Labels that say where in a machine a log line comes from.
SOURCE_LABELS = ("filename", "file", "path", "unit", "systemd_unit", "service_name", "job", "app", "container")
# Metrics of the node exporter that the agent's standard queries use.
NODE_METRICS = ("node_os_info", "node_systemd_unit_state", "node_cpu_seconds_total", "node_memory_MemAvailable_bytes",
                "node_filesystem_avail_bytes", "node_load1", "node_network_receive_bytes_total")

_LABEL_NAMES = re.compile(r"(^|_)(label_?names|labels)$", re.I)
_LABEL_VALUES = re.compile(r"(^|_)label_?values$", re.I)
_INSTANT_QUERY = re.compile(r"(^|_)(execute_|instant_)?query$", re.I)


def _props(tool: McpTool) -> dict:
    props = (tool.schema or {}).get("properties")
    return props if isinstance(props, dict) else {}


def _window(tool: McpTool, hours: int = 24) -> dict:
    """A time range for tools that take one, as UTC timestamps (the form every such server accepts)."""
    props = _props(tool)
    now = datetime.now(UTC).replace(microsecond=0)
    args = {}
    if "start" in props:
        args["start"] = (now - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")
    if "end" in props:
        args["end"] = now.strftime("%Y-%m-%dT%H:%M:%SZ")
    return args


def _strings(text: str) -> list[str]:
    """Label names or values from a result: a JSON list, {"data": [...]}, or one per line."""
    text = text.strip()
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            data = data.get("data", data.get("values", data.get("labels", [])))
        if isinstance(data, list):
            return [str(v) for v in data if isinstance(v, (str, int, float))]
    except ValueError:
        pass
    return [line.strip() for line in text.splitlines() if line.strip() and len(line.strip()) < 200 and " " not in line.strip()]


def _vector(text: str) -> list[tuple[dict, str]]:
    """(labels, value) per series of a Prometheus instant query result, wrapped or not."""
    start = text.find("{")
    if start < 0:
        return []
    try:
        data = json.loads(text[start:])
    except ValueError:
        return []
    if isinstance(data, dict) and isinstance(data.get("data"), dict):
        data = data["data"]
    rows = data.get("result") if isinstance(data, dict) else None
    out = []
    for row in rows if isinstance(rows, list) else []:
        if isinstance(row, dict) and isinstance(row.get("value"), list) and len(row["value"]) == 2:
            out.append((row.get("metric") or {}, str(row["value"][1])))
    return out


def _listing(values: list[str]) -> str:
    shown = ", ".join(values[:MAX_VALUES])
    return f"{shown} and {len(values) - MAX_VALUES} more" if len(values) > MAX_VALUES else shown


class Catalog:
    """The engine's current knowledge of what the observing connectors hold, one line per connector."""

    def __init__(self, mcp) -> None:
        self.mcp = mcp
        self.lines: dict[str, str] = {}
        self.machines: dict[str, tuple[str, list[str]]] = {}   # per logs connector: the machine label and its values
        self.query_tools: dict[str, str] = {}                  # per logs connector: the tool that queries it
        self.checked = ""                # UTC time of the last look, for the instructions
        self._at = 0.0
        self._key: tuple = ()
        self._lock = asyncio.Lock()

    def _observing(self) -> dict[str, list[McpTool]]:
        tools: dict[str, list[McpTool]] = {}
        for tool in self.mcp.exposed_tools():
            server = self.mcp.servers.get(tool.server)
            if server is not None and observes(server):
                tools.setdefault(tool.server, []).append(tool)
        return tools

    async def refresh(self, force: bool = False) -> None:
        observing = self._observing()
        key = tuple(sorted((name, tuple(sorted(t.exposed_as for t in tools))) for name, tools in observing.items()))
        if not force and key == self._key and time.monotonic() - self._at < REFRESH_SECONDS:
            return
        async with self._lock:
            names = list(observing)
            machines: dict[str, tuple[str, list[str]]] = {}
            found = await asyncio.gather(*(self._look(observing[name], machines, name) for name in names), return_exceptions=True)
            self.machines = machines
            self.lines = {name: line for name, line in zip(names, found) if isinstance(line, str) and line}
            self._key, self._at = key, time.monotonic()
            self.checked = datetime.now(UTC).strftime("%H:%M UTC")

    async def _call(self, tool: McpTool, args: dict) -> str:
        async with asyncio.timeout(CALL_SECONDS):
            return await self.mcp.call(tool.exposed_as, args)

    async def _look(self, tools: list[McpTool], machines: dict, name: str) -> str:
        by = lambda pattern: next((t for t in tools if pattern.search(t.name) and "range" not in t.name.lower()), None)  # noqa: E731
        names_tool, values_tool, query_tool = by(_LABEL_NAMES), by(_LABEL_VALUES), by(_INSTANT_QUERY)
        try:
            if names_tool is not None and values_tool is not None:
                return await self._look_at_logs(names_tool, values_tool, query_tool, machines, name)
            if query_tool is not None and "query" in _props(query_tool):
                return await self._look_at_metrics(query_tool)
        except (McpError, TimeoutError, ValueError, TypeError):
            return ""
        return ""

    async def _look_at_logs(self, names_tool: McpTool, values_tool: McpTool, query_tool: McpTool | None,
                            machines: dict, server: str) -> str:
        labels = [name for name in _strings(await self._call(names_tool, _window(names_tool))) if not name.startswith("__")]
        if not labels:
            return ""
        parts = [f"labels {', '.join(labels)}"]
        machine = next((label for label in MACHINE_LABELS if label in labels), "")
        key = next((k for k in ("label", "label_name", "name") if k in _props(values_tool)), "label")
        if machine:
            values = _strings(await self._call(values_tool, {key: machine, **_window(values_tool)}))
            machines[server] = (machine, values)
            if query_tool is not None:
                self.query_tools[server] = query_tool.exposed_as
            parts.append(f'the machine is the label {machine}, with logs in the last day from {len(values)}: {_listing(values)}'
                         if values else f"the machine is the label {machine}")
        sources = [label for label in SOURCE_LABELS if label in labels]
        if sources:
            parts.append(f"where a line comes from: {', '.join(sources)} (list their values with {values_tool.exposed_as})")
        if query_tool is not None:
            example = f'{{{machine}="<machine>"}} |~ "(?i)error|fail"' if machine else '{<label>="<value>"} |~ "(?i)error"'
            timing = (" Give start and end as UTC timestamps such as 2026-01-31T08:00:00Z; relative times are not "
                      "accepted everywhere.") if "start" in _props(query_tool) else ""
            parts.append(f"query with {query_tool.exposed_as}, for example {example}.{timing}")
        return "Logs. " + "; ".join(parts)

    async def _look_at_metrics(self, query_tool: McpTool) -> str:
        jobs = _vector(await self._call(query_tool, {"query": "count by (job) (up)"}))
        if not jobs:
            return ""
        total = sum(int(float(value)) for _, value in jobs)
        parts = [f"{total} targets in the jobs " + ", ".join(f"{labels.get('job', '?')} ({int(float(value))})" for labels, value in jobs)]
        families = _vector(await self._call(query_tool, {"query": f'count by (__name__) ({{__name__=~"{"|".join(NODE_METRICS)}"}})'}))
        present = sorted(labels.get("__name__", "") for labels, _ in families if labels.get("__name__"))
        if present:
            parts.append("node exporter metrics present: " + ", ".join(present) + "; the machine is the instance label "
                         "(host:port), and one machine can appear under its name and under its address")
        else:
            parts.append("no node exporter metrics: list the metric names with the connector's own tools first")
        return f"Metrics, queried with {query_tool.exposed_as}. " + "; ".join(parts) + "."

    def summary(self) -> str:
        if not self.lines:
            return ""
        return (f"What the metrics and logs connectors hold, asked at {self.checked}:\n"
                + "\n".join(f"- {name}: {line}" for name, line in self.lines.items()))


def other_machine(query: str, asked: str, label: str, values: list[str]) -> str:
    """A warning when the operator's message names a machine the logs know, but a query selects only other ones.
    Names that look alike (node2 and n2-dev) are easily swapped by a model; the engine compares them exactly."""
    selected = " ".join(re.findall(rf'\b{re.escape(label)}\s*=~?\s*"([^"]*)"', query))
    if not selected:
        return ""
    def mentions(text: str) -> list[str]:
        return [v for v in values if re.search(rf"(?<![\w.-]){re.escape(v)}(?![\w-])", text, re.I)]
    named, chosen = mentions(asked), mentions(selected.replace("|", " "))
    if not named or not chosen or set(named) & set(chosen):
        return ""
    return (f"[Engine: the operator asked about {', '.join(named)}, but this query selects {', '.join(chosen)}, a "
            f"different machine. These lines are not about {', '.join(named)}: query {label}=\"{named[0]}\" instead "
            "and answer from that.]\n")
