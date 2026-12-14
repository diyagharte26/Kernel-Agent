"""The agent loop's guarantees: bounded, consistent, and unable to be knocked over by what a model sends."""
from __future__ import annotations

import asyncio
import time

from engine.agent import CANCELLED_NOTE, MAX_IDENTICAL_CALLS
from engine.inventory import McpServer
from engine.llm import LLMResponse, ToolCall
from engine.mcp_client import McpBridge
from conftest import OWNER


async def collect(agent, session_id, text):
    return [event async for event in agent.run_turn(session_id, text, OWNER) if event["type"] != "start"]


def paired(history: list[dict]) -> bool:
    """Every tool call in the stored history has exactly one result, directly after the reply that made it."""
    for i, message in enumerate(history):
        if message["role"] != "assistant" or not message.get("tool_calls"):
            continue
        wanted = [c["id"] for c in message["tool_calls"]]
        got = [m["tool_call_id"] for m in history[i + 1:i + 1 + len(wanted)] if m["role"] == "tool"]
        if wanted != got:
            return False
    return True


async def test_read_only_calls_in_one_reply_run_at_the_same_time(engine, ssh, llm):
    ssh.delay = 0.2
    llm.script = [[("ssh_run", {"hosts": ["node1"], "command": "uptime"}),
                   ("ssh_run", {"hosts": ["node2"], "command": "df -h"}),
                   ("ssh_run", {"hosts": ["web1"], "command": "free -m"})], "All fine."]
    sid = engine.db.create_session()["id"]
    started = time.monotonic()
    events = await collect(engine.agent, sid, "check everything")
    assert time.monotonic() - started < 0.45                       # three 0.2 s checks, not 0.6 s
    assert [e["type"] for e in events[:3]] == ["tool_call"] * 3
    history = engine.db.get_messages(sid)
    assert paired(history)
    assert [m["content"].split()[1] for m in history if m["role"] == "tool"] == ["node1", "node2", "web1"] or \
        [m["tool_call_id"] for m in history if m["role"] == "tool"] == ["call_1_0", "call_1_1", "call_1_2"]


async def test_a_reply_that_changes_something_runs_its_calls_in_order(engine, ssh, llm):
    ssh.delay = 0.05
    llm.script = [[("ssh_run", {"hosts": ["node1"], "command": "uptime"}),
                   ("memory_save", {"note": "node1 is the primary"})], "ok"]
    sid = engine.db.create_session()["id"]
    events = await collect(engine.agent, sid, "note it")
    assert [e["name"] for e in events if e["type"] == "tool_result"] == ["ssh_run", "memory_save"]


async def test_the_same_call_is_not_repeated_forever(engine, ssh, llm):
    same = [("ssh_run", {"hosts": ["node1"], "command": "crm_mon -1"})]
    llm.script = [same] * (MAX_IDENTICAL_CALLS + 2) + ["I could not get further."]
    sid = engine.db.create_session()["id"]
    events = await collect(engine.agent, sid, "is the cluster ok?")
    results = [e for e in events if e["type"] == "tool_result"]
    assert len(ssh.calls) == MAX_IDENTICAL_CALLS                   # the host is not asked a fourth time
    assert [bool(r["meta"].get("repeated")) for r in results] == [False] * MAX_IDENTICAL_CALLS + [True, True]
    assert "Not run again" in results[-1]["output"]

    llm.script = [same, "fresh turn"]                              # the limit is per turn, not per chat
    await collect(engine.agent, sid, "check again")
    assert len(ssh.calls) == MAX_IDENTICAL_CALLS + 1


async def test_stopping_a_turn_leaves_a_complete_history_and_a_usable_chat(engine, ssh, llm):
    ssh.delay = 5
    llm.script = [[("ssh_run", {"hosts": ["node1"], "command": "uptime"}),
                   ("ssh_run", {"hosts": ["node2"], "command": "uptime"})]]
    sid = engine.db.create_session()["id"]
    turn = asyncio.create_task(collect(engine.agent, sid, "check"))
    await asyncio.sleep(0.1)
    turn.cancel()                                                  # the operator pressed Stop
    try:
        await turn
    except asyncio.CancelledError:
        pass
    history = engine.db.get_messages(sid)
    assert paired(history) and not engine.agent.busy(sid)
    stopped = [m for m in history if m["role"] == "tool"]
    assert len(stopped) == 2 and all(m["content"] == CANCELLED_NOTE and m["meta"]["cancelled"] for m in stopped)

    ssh.delay = 0
    llm.script = ["Carrying on."]
    events = await collect(engine.agent, sid, "never mind, summarise")
    assert events[-2]["text"] == "Carrying on."
    assert paired(llm.requests[-1]["messages"])                    # what the model is sent is well formed too


async def test_a_tool_call_that_hangs_is_abandoned(engine, ssh, llm):
    engine.settings.tool_timeout = 0.05
    ssh.delay = 5
    llm.script = [[("ssh_run", {"hosts": ["node1"], "command": "uptime"})], "It did not answer."]
    sid = engine.db.create_session()["id"]
    events = await collect(engine.agent, sid, "check")
    result = next(e for e in events if e["type"] == "tool_result")
    assert result["meta"]["timed_out"] and "did not finish" in result["output"]
    assert events[-1]["type"] == "done"


async def test_malformed_calls_come_back_as_text_the_model_can_act_on(engine, ssh, llm):
    llm.script = [[("ssh_run", {"hosts": ["node1"]}),                       # no command
                   ("kb_search", {}),                                       # no query
                   ("call", {"name": "ssh_run"}),                           # a method name, not a tool
                   ("no_such_tool", {"x": 1}),
                   ("skill_view", {"name": ["not", "a", "string"]})], "ok"]
    sid = engine.db.create_session()["id"]
    events = await collect(engine.agent, sid, "go")
    results = {e["id"]: e for e in events if e["type"] == "tool_result"}
    assert len(results) == 5 and all(r["meta"].get("error") for r in results.values())
    assert "Missing required argument(s) for ssh_run: command" in results["call_1_0"]["output"]
    assert "Unknown tool: call" in results["call_1_2"]["output"]
    assert ssh.calls == [] and events[-1]["type"] == "done"


async def test_reused_or_missing_tool_call_ids_are_made_unique(engine, ssh, llm):
    """Some endpoints answer every request with the id "call_0" or with none; results must still match their calls."""
    def reply(ids):
        return LLMResponse(text="", tool_calls=[ToolCall(id=i, name="ssh_run", arguments={"hosts": ["node1"], "command": c})
                                                 for i, c in zip(ids, ("uptime", "df -h"), strict=True)],
                           raw={"kind": "anthropic", "content": []})
    llm.script = [reply(["call_0", "call_0"]), "one", reply(["call_0", ""]), "two"]
    sid = engine.db.create_session()["id"]
    await collect(engine.agent, sid, "first")
    await collect(engine.agent, sid, "second")
    history = engine.db.get_messages(sid)
    ids = [c["id"] for m in history for c in m.get("tool_calls") or ()]
    assert len(ids) == 4 and len(set(ids)) == 4 and all(ids) and ids[0] == "call_0"
    assert paired(history)
    # a reply whose ids had to change is stored without its provider-native copy, which still holds the old ids
    assert all("raw" not in m for m in history if m.get("tool_calls"))


async def test_an_empty_model_reply_is_retried_once(engine, llm):
    llm.script = ["", "Here is the answer."]
    sid = engine.db.create_session()["id"]
    events = await collect(engine.agent, sid, "hello")
    assert events[0]["text"] == "Here is the answer." and events[-1]["stats"]["rounds"] == 2

    llm.script = ["", ""]
    events = await collect(engine.agent, sid, "hello again")
    assert "empty reply" in events[0]["text"] and len(llm.requests) == 4


async def test_a_cut_off_answer_says_so(engine, llm):
    llm.script = [LLMResponse(text="The first half of", stop_reason="max_tokens",
                              usage={"input_tokens": 900, "output_tokens": 100, "cache_read_input_tokens": 100})]
    sid = engine.db.create_session()["id"]
    events = await collect(engine.agent, sid, "explain")
    assert "cut off at the model's output limit" in events[0]["text"]
    assert events[-1]["stats"] == {"rounds": 1, "input_tokens": 1000, "output_tokens": 100, "seconds": 0}
    stored = engine.db.get_messages(sid)[-1]
    assert "cut off" in stored["content"] and "raw" not in stored


async def test_every_turn_is_audited_with_its_cost(engine, ssh, llm):
    llm.script = [[("list_hosts", {})], "Three hosts."]
    sid = engine.db.create_session()["id"]
    await collect(engine.agent, sid, "what do you manage?")
    entry = next(a for a in engine.db.list_audit(50) if a["action"] == "turn")
    assert entry["detail"]["session"] == sid and entry["detail"]["tool_calls"] == 1 and entry["detail"]["rounds"] == 2


async def test_deleting_a_chat_drops_its_loop_state(engine, llm):
    llm.script = ["hi"]
    sid = engine.db.create_session()["id"]
    await collect(engine.agent, sid, "hello")
    assert sid in engine.agent._locks
    engine.agent.forget(sid)
    assert sid not in engine.agent._locks and sid not in engine.agent._notes


async def test_mcp_discovery_is_concurrent_and_one_bad_server_does_not_hide_the_others(monkeypatch):
    servers = {n: McpServer(name=n, url=f"http://{n}.invalid/mcp") for n in ("fast", "slow", "down")}
    bridge = McpBridge(servers)

    async def rpc(server, method, params):
        if server.name == "down":
            raise RuntimeError("connection reset")
        await asyncio.sleep(0.2)
        if method == "tools/call":
            return {"content": [{"type": "text", "text": "ok"}]}
        return {"tools": [{"name": "things_list", "description": "List things", "inputSchema": {"type": "object"},
                           "annotations": {"readOnlyHint": True}}]}

    monkeypatch.setattr(bridge, "_rpc", rpc)
    started = time.monotonic()
    status = await bridge.refresh()
    assert time.monotonic() - started < 0.35                       # two 0.2 s servers, asked together
    assert status["fast"].ok and status["slow"].ok and not status["down"].ok
    assert "connection reset" in status["down"].error
    assert {t.exposed_as for t in bridge.exposed_tools()} == {"mcp_fast_things_list", "mcp_slow_things_list"}

    del bridge.servers["fast"]                                     # removed in Settings while a turn still holds the tool
    try:
        await bridge.call("mcp_fast_things_list", {})
        raise AssertionError("expected McpError")
    except Exception as exc:  # noqa: BLE001
        assert "no longer configured" in str(exc)


async def test_a_refused_login_is_not_repeated_by_the_commands_queued_behind_it(settings, monkeypatch):
    import asyncssh
    import engine.ssh as ssh_mod
    from engine.inventory import Host

    executor, attempts = ssh_mod.SSHExecutor(settings), []

    async def refuse(host):
        attempts.append(host.name)
        raise asyncssh.PermissionDenied("Permission denied")

    monkeypatch.setattr(executor, "_connect", refuse)
    host = Host(name="db1", address="192.0.2.9", user="root", password="wrong")
    results = await asyncio.gather(*(executor.run(host, "uptime") for _ in range(6)))
    assert attempts == ["db1"]                                         # one login, not six: accounts get locked for that
    assert sum("authentication failed" in r.error for r in results) == 6
    assert sum("not tried again" in r.error for r in results) == 5
    executor.forget(host)                                              # the operator corrected the sign-in details
    await executor.run(host, "uptime")
    assert attempts == ["db1", "db1"]
    monkeypatch.setattr(ssh_mod, "AUTH_RETRY_AFTER", 0.0)              # and it is tried again once the wait is over
    await executor.run(host, "uptime")
    assert len(attempts) == 3


def test_an_incomplete_result_says_so_before_anything_else():
    from engine.tools import _clipped
    assert _clipped("short", 100) == "short"
    cut = _clipped("a" * 500 + "health: down" + "b" * 500, 200)
    assert cut.startswith("[Incomplete: 812 of 1012 characters") and "down" not in cut


def test_a_host_is_found_by_the_name_an_integration_gives_it():
    import pytest
    from engine.inventory import Host, Inventory
    inv = Inventory()
    for name, address in (("hana-node1", "192.0.2.1"), ("hana-node2", "192.0.2.2")):
        inv.hosts[name] = Host(name=name, address=address, user="root")
    assert inv.find("hana-node1.example.com").name == "hana-node1"
    assert inv.find("192.0.2.2").name == "hana-node2"
    assert inv.find("HANA-NODE1").name == "hana-node1"
    assert inv.find("hana-node3.example.com") is None and inv.find("192.0.2.9") is None
    assert [h.name for h in inv.resolve(["hana-node2.example.com"])] == ["hana-node2"]
    with pytest.raises(KeyError, match="request_host_access"):
        inv.resolve(["hana-node3.example.com"])


def test_a_list_of_systems_from_an_integration_says_which_are_connected():
    from engine.inventory import Host, Inventory
    from engine.tools import connections_note
    inv = Inventory()
    inv.hosts["hana-node1"] = Host(name="hana-node1", address="192.0.2.1", user="root")
    mlm = '{"items":[{"system_name":"ha-n1","system_id":"1"},{"system_name":"hana-node1.example.com","system_id":"2"}]}'
    note = connections_note(mlm, inv)
    assert "lists 2 systems" in note and "ssh_run works: hana-node1.example.com (as hana-node1)." in note
    assert "Not connected, no login: ha-n1." in note
    trento = 'HTTP GET /api/v1/hosts | Status: 200\n[{"hostname": "hana-node1"}, {"hostname": "kvm1"}]'
    assert "ssh_run works: hana-node1." in connections_note(trento, inv)
    # Metric samples carry a hostname label, but they are not a list of systems.
    metrics = '{"resultType":"vector","result":[{"metric":{"hostname":"a"}},{"metric":{"hostname":"b"}}]}'
    assert connections_note(metrics, inv) == ""
    # One system (its details), or none, needs no note.
    assert connections_note('{"system_name":"ha-n1","os":"SLES"}', inv) == "" and connections_note("[]", inv) == ""


async def test_a_host_the_engine_cannot_reach_by_name_gets_no_form(engine):
    from engine.access import Principal
    from engine.tools import Turn
    turn = Turn(Principal("default", "ada", "admin", None), "s1")
    text, meta = await engine.toolbox.call("request_host_access", {"reason": "r", "address": "no-such-host.invalid"}, turn)
    assert meta.get("error") and "host_request" not in meta and "IP address" in text
    text, meta = await engine.toolbox.call("request_host_access", {"reason": "r", "address": "192.0.2.77", "name": "db1"}, turn)
    assert meta["host_request"]["address"] == "192.0.2.77"
    text, meta = await engine.toolbox.call("request_host_access", {"reason": "r"}, turn)
    assert meta["host_request"]["address"] == ""
    # A name with another machine's address: refused, so that one host is never taken for another.
    text, meta = await engine.toolbox.call("request_host_access", {"reason": "r", "address": "192.0.2.3", "name": "web1-dev"}, turn)
    assert meta.get("error") and "host_request" not in meta and "192.0.2.3 is web1, a different machine from web1-dev" in text
    text, meta = await engine.toolbox.call("request_host_access", {"reason": "r", "address": "192.0.2.3", "name": "web1"}, turn)
    assert "already in the inventory as web1" in text


async def test_the_address_of_a_machine_comes_from_the_systems_manager(engine, monkeypatch):
    """The model gives hana-n2-dev the address of another machine; Multi-Linux Manager's own answer is used."""
    from engine.access import Principal
    from engine.tools import Turn
    turn = Turn(Principal("default", "ada", "admin", None), "s1")

    async def reported(name):
        return "192.0.2.120" if name == "hana-n2-dev" else ""
    monkeypatch.setattr(engine.toolbox, "_reported_address", reported)
    for given in ("192.0.2.3", "192.0.2.156", ""):          # an inventory host's, a made-up one, none
        text, meta = await engine.toolbox.call("request_host_access", {"reason": "r", "address": given, "name": "hana-n2-dev"}, turn)
        assert meta["host_request"]["address"] == "192.0.2.120", given
        assert "Multi-Linux Manager reports hana-n2-dev at 192.0.2.120" in text
    text, meta = await engine.toolbox.call("request_host_access", {"reason": "r", "address": "192.0.2.77", "name": "db1"}, turn)
    assert meta["host_request"]["address"] == "192.0.2.77" and "Multi-Linux Manager" not in text


async def test_a_plan_about_one_machine_for_another_is_refused(engine, ssh, monkeypatch):
    """The logs of hana-n2-dev (not connected) show a problem; the model proposes the fix for web1 (connected)."""
    from engine.access import Principal
    from engine.tools import Turn
    turn = Turn(Principal("default", "ada", "admin", None), "s1")

    async def reported(name):
        return "192.0.2.120" if name == "hana-n2-dev" else ""
    monkeypatch.setattr(engine.toolbox, "_reported_address", reported)
    step = [{"title": "restart", "command": "systemctl restart chronyd", "verify_command": "systemctl is-active chronyd"}]
    plan = {"title": "Restart chronyd on web1", "summary": "hana-n2-dev's logs show chronyd failing.", "hosts": ["web1"], "steps": step}
    text, meta = await engine.toolbox.call("propose_remediation", plan, turn)
    assert meta.get("error") and "approval_id" not in meta
    assert "about hana-n2-dev, which is not connected, but it would change web1" in text
    # Worded without it, the plan is still about the machine the operator asked about.
    plan["summary"] = "web1's time-sync daemon stopped."
    asked = Turn(Principal("default", "ada", "admin", None), "s1", asked="check hana-n2-dev's cluster logs")
    text, meta = await engine.toolbox.call("propose_remediation", plan, asked)
    assert meta.get("error") and "about hana-n2-dev" in text
    # A plan about the machine it changes goes through, also when it names an unknown word with a dash.
    text, meta = await engine.toolbox.call("propose_remediation", plan, turn)
    assert meta.get("approval_id") and ssh.calls == []


async def test_a_check_on_another_machine_than_the_one_asked_about_is_not_run(engine, ssh):
    """The operator asks about app-n2-dev, which only the logs know; the model runs its check on web1."""
    from engine.access import Principal
    from engine.tools import Turn
    who = Principal("default", "ada", "admin", None)
    engine.toolbox.catalog.machines = {"logs": ("host", ["app-n2-dev", "web1"])}
    ssh.on("uptime", stdout="up 3 days")
    text, meta = await engine.toolbox.call("ssh_run", {"hosts": ["web1"], "command": "uptime"},
                                           Turn(who, "s1", asked="check app-n2-dev's cluster logs"))
    assert meta.get("refused") and ssh.calls == []
    assert text.startswith("Not run: the operator asked about app-n2-dev, which is not connected, and web1 is a different machine")
    # The operator names the other machine too, or widens the question: it runs, and says whose output it is.
    for message in ("compare app-n2-dev with web1", "does any other host show what app-n2-dev shows?"):
        text, meta = await engine.toolbox.call("ssh_run", {"hosts": ["web1"], "command": "uptime"}, Turn(who, "s1", asked=message))
        assert not meta.get("refused"), message
        assert text.startswith("[Engine: the operator asked about app-n2-dev, which is not connected. This ran on web1"), message
    # Asked about the connected machine itself, or about no machine: nothing to say.
    for message in ("check web1", "is everything fine?"):
        text, _ = await engine.toolbox.call("ssh_run", {"hosts": ["web1"], "command": "uptime"}, Turn(who, "s1", asked=message))
        assert text.startswith("[web1]"), message


async def test_a_login_is_not_asked_for_before_the_logs_of_the_machine_were_read(engine, monkeypatch):
    """The logs connector holds app-n2-dev's logs. Until this chat has queried them, no form is shown."""
    from engine.access import Principal
    from engine.mcp_client import McpTool
    from engine.tools import Turn
    who = Principal("default", "ada", "admin", None)
    box = engine.toolbox
    box.catalog.machines = {"weblogs": ("host", ["app-n2-dev", "app-n2"])}
    box.catalog.query_tools = {"weblogs": "mcp_weblogs_query"}
    query = McpTool("weblogs", "query", "mcp_weblogs_query", "", {"properties": {"query": {"type": "string"}}}, True)
    monkeypatch.setattr(box.mcp, "exposed_tools", lambda: [query])
    monkeypatch.setattr(box.mcp, "has", lambda name: name == "mcp_weblogs_query")

    async def call(name, args):
        return "2026-01-31T08:00:00Z pacemaker: warning"
    monkeypatch.setattr(box.mcp, "call", call)
    turn = Turn(who, "chat-1", asked="check app-n2-dev's cluster logs")
    ask = {"reason": "read the cluster logs", "address": "192.0.2.120", "name": "app-n2-dev"}
    text, meta = await box.call("request_host_access", ask, turn)
    assert meta.get("logs_first") and "host_request" not in meta
    assert 'Read them first with mcp_weblogs_query: select host="app-n2-dev"' in text
    # Without a name the request is still about the machine the operator asked about.
    _, meta = await box.call("request_host_access", {"reason": "read the cluster logs"}, turn)
    assert meta.get("logs_first")
    # The logs of a machine with a similar name do not count.
    await box.call("mcp_weblogs_query", {"query": '{host="app-n2"} |= "pacemaker"'}, turn)
    _, meta = await box.call("request_host_access", ask, turn)
    assert meta.get("logs_first")
    await box.call("mcp_weblogs_query", {"query": '{host="app-n2-dev"} |= "pacemaker"'}, turn)
    _, meta = await box.call("request_host_access", ask, turn)
    assert meta["host_request"]["address"] == "192.0.2.120"
    # It holds for the chat: a later message there gets the form at once, another chat does not.
    _, meta = await box.call("request_host_access", ask, Turn(who, "chat-1", asked="yes, check it on the machine"))
    assert meta.get("host_request")
    _, meta = await box.call("request_host_access", ask, Turn(who, "chat-2", asked="check app-n2-dev's cluster logs"))
    assert meta.get("logs_first")
    # An operator who asks to connect the machine gets the form, and so does a machine the logs do not know.
    _, meta = await box.call("request_host_access", ask, Turn(who, "chat-3", asked="connect app-n2-dev"))
    assert meta.get("host_request")
    _, meta = await box.call("request_host_access", {"reason": "r", "address": "192.0.2.77", "name": "db1"},
                             Turn(who, "chat-4", asked="what runs on db1?"))
    assert meta.get("host_request")


async def test_a_meaningless_uptime_query_never_reaches_the_connector(engine, monkeypatch):
    from engine.access import Principal
    from engine.tools import Turn
    box, sent = engine.toolbox, []
    monkeypatch.setattr(box.mcp, "has", lambda name: name == "mcp_metrics_query")

    async def call(name, args):
        sent.append(args["query"])
        return "{}"
    monkeypatch.setattr(box.mcp, "call", call)
    turn = Turn(Principal("default", "ada", "admin", None), "chat-1", asked="uptime of the hosts?")
    text, meta = await box.call("mcp_metrics_query", {"query": "rate(node_boot_time_seconds[5m])"}, turn)
    assert meta.get("error") and "time() - node_boot_time_seconds" in text and not sent
    await box.call("mcp_metrics_query", {"query": "time() - node_boot_time_seconds"}, turn)
    assert sent == ["time() - node_boot_time_seconds"]


def test_a_rejected_plan_is_not_recalled_as_a_finding():
    from engine.learning import render
    incident = {"id": "i1", "created_at": 0, "title": "Install x on app1", "outcome": "rejected", "hosts": ["app1"],
                "symptom": "errors", "cause": "x missing", "resolution": "", "lesson": "", "approval_id": "a1"}
    assert "The operator REJECTED this plan" in render(incident)
    assert "REJECTED" not in render({**incident, "outcome": "applied"})
