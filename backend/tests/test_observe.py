"""The engine asks the metrics and logs connectors what they hold, by the tools' names and schemas alone."""
from __future__ import annotations

import json

from kernelagent.inventory import McpServer
from kernelagent.mcp_client import McpTool
from kernelagent.observe import Catalog, other_machine


class FakeBridge:
    def __init__(self, servers: dict[str, McpServer], tools: list[McpTool], answers):
        self.servers, self.tools, self.answers, self.calls = servers, tools, answers, []

    def exposed_tools(self):
        return self.tools

    async def call(self, name, args):
        self.calls.append((name, args))
        return self.answers(name, args)


def tool(server, name, props=()):
    return McpTool(server, name, f"mcp_{server}_{name}", "", {"properties": {p: {"type": "string"} for p in props}}, True)


def vector(rows):
    return json.dumps({"resultType": "vector", "result": [{"metric": m, "value": [1, v]} for m, v in rows]})


async def test_the_labels_and_machines_of_the_logs_connector_are_found_out():
    servers = {"weblogs": McpServer(name="weblogs", url="http://x", description="Logs")}
    tools = [tool("weblogs", "logs_label_names", ("start", "end")), tool("weblogs", "logs_label_values", ("label", "start")),
             tool("weblogs", "logs_query", ("query", "start", "end"))]

    def answers(name, args):
        if name.endswith("label_names"):
            return "filename\nhostname\njob\n__stream_shard__"
        return "alpha\nbeta" if args["label"] == "hostname" else ""
    bridge = FakeBridge(servers, tools, answers)
    catalog = Catalog(bridge)
    await catalog.refresh()
    line = catalog.lines["weblogs"]
    assert "labels filename, hostname, job" in line and "__stream" not in line
    assert "the machine is the label hostname, with logs in the last day from 2: alpha, beta" in line
    assert "where a line comes from: filename, job" in line and 'mcp_weblogs_logs_query, for example {hostname="<machine>"}' in line
    assert "UTC timestamps" in line
    assert catalog.machines == {"weblogs": ("hostname", ["alpha", "beta"])}
    # Times are sent as timestamps, and only to tools that take them.
    assert all(args["start"].endswith("Z") for _, args in bridge.calls)
    # Within the refresh time nothing is asked again.
    await catalog.refresh()
    assert len(bridge.calls) == 2


async def test_the_jobs_and_node_metrics_of_the_metrics_connector_are_found_out():
    servers = {"metrics": McpServer(name="metrics", url="http://x", description="Prometheus metrics"),
               "cmdb": McpServer(name="cmdb", url="http://y", description="Asset records")}
    tools = [tool("metrics", "execute_range_query", ("query",)), tool("metrics", "execute_query", ("query",)),
             tool("cmdb", "query", ("query",))]

    def answers(name, args):
        assert name == "mcp_metrics_execute_query"           # the instant query, and only on the metrics connector
        if args["query"].startswith("count by (job)"):
            return vector([({"job": "node"}, "12"), ({"job": "hana"}, "2")])
        return vector([({"__name__": "node_os_info"}, "12"), ({"__name__": "node_systemd_unit_state"}, "900")])
    catalog = Catalog(FakeBridge(servers, tools, answers))
    await catalog.refresh()
    assert set(catalog.lines) == {"metrics"}
    line = catalog.lines["metrics"]
    assert "14 targets in the jobs node (12), hana (2)" in line
    assert "node exporter metrics present: node_os_info, node_systemd_unit_state" in line
    assert catalog.summary().startswith("What the metrics and logs connectors hold")


async def test_a_connector_that_fails_leaves_no_line():
    servers = {"logs": McpServer(name="logs", url="http://x")}
    tools = [tool("logs", "label_names"), tool("logs", "label_values", ("label",))]

    def answers(name, args):
        from kernelagent.mcp_client import McpError
        raise McpError("down")
    catalog = Catalog(FakeBridge(servers, tools, answers))
    await catalog.refresh()
    assert catalog.lines == {} and catalog.summary() == ""


def test_a_logs_query_about_another_machine_than_the_one_asked_about_is_flagged():
    values = ["app-n2-dev", "app-node2", "db1"]
    warn = other_machine('{host="app-node2"} |~ "error"', "check app-n2-dev's logs", "host", values)
    assert "asked about app-n2-dev, but this query selects app-node2" in warn and 'host="app-n2-dev"' in warn
    assert other_machine('{host="app-n2-dev"} |= "x"', "check app-n2-dev's logs", "host", values) == ""
    assert other_machine('{host=~"app-node2|app-n2-dev"}', "check app-n2-dev's logs", "host", values) == ""
    assert other_machine('{host="db1"}', "any errors today?", "host", values) == ""       # no machine named
    assert other_machine('{job="x"}', "check app-n2-dev's logs", "host", values) == ""     # no machine selected
