"""Multi-Linux Manager through its HTTP API, action plans, and MCP tools that change something."""
from __future__ import annotations

import json

import httpx
import pytest

from conftest import ALICE
from kernelagent.inventory import McpServer
from kernelagent.mcp_client import McpBridge, McpTool
from kernelagent.mlm import MlmError, parse_catalog, reads, risk
from kernelagent.remediation import PlanError, summarize
from kernelagent.tools import Turn

AUTH = {"Authorization": "Bearer test-token"}
URL = "https://mlm.example.test"
PLAYBOOK = "---\n- hosts: all\n  tasks:\n    - name: Ensure chrony\n      zypper: name=chrony state=present\n"


def _method(name: str, *params: str, returns: str = "int") -> tuple[str, dict]:
    short = name.rsplit(".", 1)[1]
    return f"{short}({', '.join(params)})", {"name": short, "parameters": ["string sessionKey", *params], "return": returns}


CATALOG: dict = {}
for _full, _params, _ret in [
    ("api.getVersion", (), "string"),
    ("channel.software.listAllChannels", (), "array"),
    ("channel.software.syncRepo", ("string channelLabel",), "int"),
    ("system.listSystems", (), "array"),
    ("system.scheduleReboot", ("int sid", "dateTime.iso8601 earliestOccurrence"), "int"),
    ("system.getEventDetails", ("int sid", "int eid"), "struct"),
    ("schedule.listCompletedSystems", ("int actionId",), "array"),
    ("schedule.listFailedSystems", ("int actionId",), "array"),
    ("schedule.listInProgressSystems", ("int actionId",), "array"),
    ("schedule.cancelActions", ("array actionIds",), "int"),
    ("ansible.listAnsiblePaths", ("int controlNodeId",), "array"),
    ("ansible.fetchPlaybookContents", ("int pathId", "string playbookRelPath"), "string"),
    ("ansible.schedulePlaybook", ("string playbookPath", "string inventoryPath", "int controlNodeId",
                                  "dateTime.iso8601 earliestOccurrence", "string actionChainLabel", "boolean testMode"), "int"),
    ("auth.login", ("string username", "string password"), "string"),
]:
    _sig, _info = _method(_full, *_params, returns=_ret)
    CATALOG.setdefault(_full.rsplit(".", 1)[0], {})[_sig] = _info


class FakeMlm:
    """A Multi-Linux Manager that answers the way the real one does: a session cookie from /login, GET for reads with
    the parameters in the query, POST with a JSON body for everything else, and {"success", "result"} replies."""

    def __init__(self):
        self.calls: list[tuple[str, str, dict]] = []
        self.logins = 0
        self.expire = False
        self.wrong_verb: set[tuple[str, str]] = set()
        self.failed: dict[int, list] = {}
        self.next_action = 100
        self.results: dict = {
            "api.getApiCallList": CATALOG, "api.getVersion": "31",
            "channel.software.listAllChannels": [{"label": "sles15-sp6-pool", "name": "SLES 15 SP6 Pool"}],
            "ansible.listAnsiblePaths": [{"id": 4, "type": "playbook", "server_id": 1000010001, "path": "/srv/playbooks"}],
            "ansible.fetchPlaybookContents": PLAYBOOK,
            "schedule.listInProgressSystems": [],
            "system.getEventDetails": {"result_msg": "PLAY RECAP: ok=2 changed=1 failed=0"},
            "schedule.cancelActions": 1,
        }

    def changes(self) -> list[tuple[str, dict]]:
        return [(m, a) for verb, m, a in self.calls if verb == "POST" and m != "ansible.fetchPlaybookContents"]

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/rhn/manager/api/login":
            self.logins += 1
            ok = json.loads(request.content) == {"login": "admin", "password": "pw"}
            headers = {"set-cookie": "pxt-session-cookie=s3ss; Path=/; Secure; HttpOnly"} if ok else {}
            return httpx.Response(200, json={"success": ok, "message": "" if ok else "Either the password or username is incorrect."},
                                  headers=headers)
        if "pxt-session-cookie=s3ss" not in request.headers.get("cookie", "") or self.expire:
            self.expire = False
            return httpx.Response(401, json={"success": False, "message": "Could not authenticate"})
        method = path[len("/rhn/manager/api/"):].replace("/", ".")
        if (request.method, method) in self.wrong_verb:
            self.calls.append((request.method, method, {}))
            return httpx.Response(405, json={"success": False, "message": "Method Not Allowed"})
        args = dict(request.url.params) if request.method == "GET" else json.loads(request.content or b"{}")
        self.calls.append((request.method, method, args))
        if method == "channel.software.syncRepo":                  # starts the sync and answers 1; it schedules no action
            return httpx.Response(200, json={"success": True, "result": 1})
        if method in ("system.scheduleReboot", "ansible.schedulePlaybook"):
            self.next_action += 1
            return httpx.Response(200, json={"success": True, "result": self.next_action})
        if method == "schedule.listCompletedSystems":
            action = int(args["actionId"])
            done = [] if action in self.failed else [{"server_id": 1000010001, "server_name": "ctl-node", "message": "ok"}]
            return httpx.Response(200, json={"success": True, "result": done})
        if method == "schedule.listFailedSystems":
            return httpx.Response(200, json={"success": True, "result": self.failed.get(int(args["actionId"]), [])})
        return httpx.Response(200, json={"success": True, "result": self.results.get(method)})


@pytest.fixture
def mlm(engine):
    fake = FakeMlm()
    engine.mlm.transport = httpx.MockTransport(fake)
    engine.mlm.poll_seconds = 0
    engine.mlm.save(URL, "admin", "pw", True, None)
    return fake


def turn_in(engine) -> Turn:
    return Turn(ALICE, engine.db.create_session()["id"])


async def run_to_end(engine, approval_id, **kwargs):
    engine.remediation.approve(approval_id, ALICE, **kwargs)
    await engine.remediation.drain()
    return engine.db.get_approval(approval_id)


# ── the API client ─────────────────────────────────────────────────────────

async def test_reads_are_gets_with_query_and_the_session_is_kept_and_renewed(engine, mlm):
    assert await engine.mlm.call("system.getEventDetails", {"sid": 1, "eid": 2}) == {"result_msg": "PLAY RECAP: ok=2 changed=1 failed=0"}
    assert mlm.calls[-1] == ("GET", "system.getEventDetails", {"sid": "1", "eid": "2"})
    await engine.mlm.call("channel.software.listAllChannels")
    assert mlm.logins == 1                                       # one sign-in for both calls
    mlm.expire = True                                            # the session ran out on the server
    assert (await engine.mlm.call("channel.software.listAllChannels"))[0]["label"] == "sles15-sp6-pool"
    assert mlm.logins == 2


async def test_changes_need_approval_and_credentials_are_never_touched(engine, mlm):
    with pytest.raises(MlmError, match="propose_action"):
        await engine.mlm.call("channel.software.syncRepo", {"channelLabel": "x"})
    with pytest.raises(MlmError, match="never called"):
        await engine.mlm.call("auth.login", {"username": "a", "password": "b"}, approved=True)
    with pytest.raises(MlmError, match="never called"):
        await engine.mlm.call("user.getPassword", approved=True)
    assert mlm.calls == []
    assert await engine.mlm.call("channel.software.syncRepo", {"channelLabel": "x"}, approved=True) == 1
    assert mlm.calls[-1] == ("POST", "channel.software.syncRepo", {"channelLabel": "x"})


async def test_a_read_the_server_wants_as_post_is_sent_again_but_a_change_never_as_get(engine, mlm):
    mlm.wrong_verb.add(("GET", "channel.software.listAllChannels"))
    assert (await engine.mlm.call("channel.software.listAllChannels"))[0]["label"] == "sles15-sp6-pool"
    assert [c[0] for c in mlm.calls] == ["GET", "POST"]
    mlm.wrong_verb.add(("POST", "channel.software.syncRepo"))
    with pytest.raises(MlmError, match="HTTP 405"):
        await engine.mlm.call("channel.software.syncRepo", {"channelLabel": "x"}, approved=True)
    assert not any(verb == "GET" and m == "channel.software.syncRepo" for verb, m, _ in mlm.calls)


async def test_a_wrong_password_is_reported_and_the_password_never_leaves_the_engine(engine, mlm):
    stored = engine.db.get_setting("mlm_api")
    assert "pw" not in json.dumps(stored["value"]) and stored["secret_enc"] and stored["secret_enc"] != "pw"
    assert engine.mlm.public()["has_password"] and "password" not in engine.mlm.public()
    with pytest.raises(MlmError, match="Enter the password again"):
        engine.mlm.save("https://elsewhere.example.test", "admin", None, True, None)
    engine.mlm.save(URL, "admin", "wrong", True, None)
    status = await engine.mlm.check(force=True)
    assert not status.ok and "refused the user name or password" in status.error


async def test_the_catalog_is_read_and_searched(engine, mlm):
    methods = parse_catalog(CATALOG)
    sync = next(m for m in methods if m.name == "channel.software.syncRepo")
    assert sync.params == ["string channelLabel"] and "CHANGES" in sync.line()
    found = await engine.mlm.find("sync channel")
    assert found[0].name == "channel.software.syncRepo"
    assert {m.name for m in await engine.mlm.find("ansible")} >= {"ansible.schedulePlaybook", "ansible.listAnsiblePaths"}
    assert all(not m.name.startswith("auth.") for m in await engine.mlm.find("login"))
    assert reads("ansible.fetchPlaybookContents") and not reads("ansible.schedulePlaybook")
    assert risk("ansible.schedulePlaybook", {"testMode": True})[0] == "medium"
    assert risk("ansible.schedulePlaybook", {})[0] == "high" and risk("system.scheduleReboot", {})[0] == "high"


# ── the agent's tools ──────────────────────────────────────────────────────

async def test_mlm_tools_are_offered_only_when_it_is_set_up(engine):
    names = lambda: {s.name for s in engine.toolbox.specs(Turn(ALICE))}  # noqa: E731
    assert not {"mlm_api_find", "mlm_api_call", "propose_action"} & names()
    engine.mlm.save(URL, "admin", "pw", True, None)
    assert {"mlm_api_find", "mlm_api_call", "propose_action"} <= names()


async def test_the_agent_reads_directly_but_cannot_change(engine, mlm):
    turn = turn_in(engine)
    text, meta = await engine.toolbox.call("mlm_api_call", {"method": "channel.software.listAllChannels"}, turn)
    assert "sles15-sp6-pool" in text and not meta.get("error")
    text, meta = await engine.toolbox.call("mlm_api_call", {"method": "channel.software.syncRepo",
                                                            "params": {"channelLabel": "sles15-sp6-pool"}}, turn)
    assert meta["refused"] and "propose_action" in text
    text, meta = await engine.toolbox.call("mlm_api_call", {"method": "system.listMadeUpThings"}, turn)
    assert meta["error"] and "no method" in text
    text, meta = await engine.toolbox.call("mlm_api_find", {"query": "reboot"}, turn)
    assert "system.scheduleReboot(int sid, dateTime.iso8601 earliestOccurrence) -> int" in text
    assert not mlm.changes()


async def test_a_channel_sync_runs_only_after_approval_and_is_followed(engine, mlm):
    turn = turn_in(engine)
    text, meta = await engine.toolbox.call("propose_action", {
        "title": "Sync the SLES 15 SP6 pool", "summary": "The channel is 9 days behind.",
        "steps": [{"title": "Sync", "method": "channel.software.syncRepo", "params": {"channelLabel": "sles15-sp6-pool"}}]}, turn)
    assert "PENDING" in text and not mlm.changes()
    approval = engine.db.get_approval(meta["approval_id"])
    step = approval["plan"]["steps"][0]
    assert approval["plan"]["kind"] == "api" and approval["plan"]["hosts"] == ["Multi-Linux Manager"]
    assert step["command"] == 'MLM: channel.software.syncRepo({"channelLabel": "sles15-sp6-pool"})'
    assert approval["risk"] == "medium" and "no rollback" in " ".join(approval["plan"]["risk_reasons"])

    done = await run_to_end(engine, approval["id"])
    assert done["status"] == "applied", done["result"]
    assert mlm.changes() == [("channel.software.syncRepo", {"channelLabel": "sles15-sp6-pool"})]
    record = done["result"]["hosts"]["Multi-Linux Manager"]["steps"][0]
    assert record["status"] == "ok" and record["command"]["stdout"] == "1" and "action_ids" not in record
    assert summarize(done).startswith("Action plan") and "result: 1" in summarize(done)
    with pytest.raises(PlanError, match="no undo calls"):
        engine.remediation.rollback(done["id"], ALICE)


async def test_plans_with_reads_unknown_methods_or_hidden_characters_are_refused(engine, mlm):
    def plan(**step):
        return {"title": "Do it", "summary": "Because.", "steps": [{"title": "x", **step}]}

    with pytest.raises(PlanError, match="only reads"):
        await engine.remediation.propose_actions(None, plan(method="system.listSystems"), ALICE)
    with pytest.raises(PlanError, match="no method"):
        await engine.remediation.propose_actions(None, plan(method="system.wipeEverything"), ALICE)
    with pytest.raises(PlanError, match="never called"):
        await engine.remediation.propose_actions(None, plan(method="auth.login"), ALICE)
    with pytest.raises(PlanError, match="cannot be seen"):
        await engine.remediation.propose_actions(None, plan(method="channel.software.syncRepo",
                                                            params={"channelLabel": "sles​15"}), ALICE)
    assert engine.db.list_approvals() == []


async def test_a_failed_system_fails_the_step_and_the_rollback_cancels_what_was_scheduled(engine, mlm):
    mlm.failed[101] = [{"server_id": 7, "server_name": "hana-n1", "message": "reboot refused: cluster is active"}]
    approval = await engine.remediation.propose_actions(None, {
        "title": "Reboot hana-n1", "summary": "Kernel update needs it.",
        "steps": [{"title": "Reboot", "method": "system.scheduleReboot", "params": {"sid": 7},
                   "rollback_method": "schedule.cancelActions", "rollback_params": {"actionIds": "$action_ids"}}]}, ALICE)
    assert approval["risk"] == "high"
    with pytest.raises(PlanError, match="acknowledge"):
        engine.remediation.approve(approval["id"], ALICE)
    done = await run_to_end(engine, approval["id"], acknowledge_risk=True)
    state = done["result"]["hosts"]["Multi-Linux Manager"]
    assert done["status"] == "failed" and "1 system(s) reported a failure" in state["error"]
    assert ("schedule.cancelActions", {"actionIds": [101]}) in mlm.changes()
    assert state["status"] == "rolled_back" and state["rollback"]["ok"]
    assert "FAILED on hana-n1: reboot refused" in summarize(done)


async def test_a_playbook_runs_for_real_only_after_a_clean_test_run_in_the_same_chat(engine, mlm):
    turn = turn_in(engine)
    params = {"playbookPath": "/srv/playbooks/chrony.yml", "inventoryPath": "/srv/playbooks/hosts", "controlNodeId": 1000010001}

    def step(**extra):
        return {"title": "Run chrony.yml", "summary": "Install chrony on the fleet.",
                "steps": [{"title": "Playbook", "method": "ansible.schedulePlaybook", "params": {**params, **extra}}]}

    text, meta = await engine.toolbox.call("propose_action", step(), turn)
    assert meta["error"] and "test mode" in text and not mlm.changes()

    text, meta = await engine.toolbox.call("propose_action", step(testMode=True), turn)
    assert "PENDING" in text and "playbook's contents" in text
    test = engine.db.get_approval(meta["approval_id"])
    assert test["risk"] == "medium" and test["plan"]["steps"][0]["preview"] == PLAYBOOK
    done = await run_to_end(engine, test["id"])
    assert done["status"] == "applied", done["result"]
    assert "PLAY RECAP" in summarize(done)
    assert mlm.changes()[-1] == ("ansible.schedulePlaybook", {**params, "testMode": True})

    other = turn_in(engine)                                     # a test run in another chat does not count
    text, meta = await engine.toolbox.call("propose_action", step(), other)
    assert meta["error"] and "test mode" in text

    text, meta = await engine.toolbox.call("propose_action", step(), turn)
    real = engine.db.get_approval(meta["approval_id"])
    assert real["risk"] == "high" and real["plan"]["steps"][0]["preview"] == PLAYBOOK


async def test_a_failed_test_run_does_not_open_the_real_run(engine, mlm):
    turn = turn_in(engine)
    params = {"playbookPath": "/srv/playbooks/chrony.yml", "inventoryPath": "/srv/playbooks/hosts", "controlNodeId": 1000010001,
              "testMode": True}
    mlm.failed[101] = [{"server_id": 1000010001, "server_name": "ctl-node", "message": "unreachable: hana-n2"}]
    text, meta = await engine.toolbox.call("propose_action", {"title": "Test chrony.yml", "summary": "Check mode.", "steps": [
        {"title": "Playbook", "method": "ansible.schedulePlaybook", "params": params}]}, turn)
    assert (await run_to_end(engine, meta["approval_id"]))["status"] == "failed"
    text, meta = await engine.toolbox.call("propose_action", {"title": "Run chrony.yml", "summary": "Real run.", "steps": [
        {"title": "Playbook", "method": "ansible.schedulePlaybook", "params": {**params, "testMode": False}}]}, turn)
    assert meta["error"] and "test mode" in text


async def test_an_action_scheduled_for_later_is_not_waited_for(engine, mlm):
    approval = await engine.remediation.propose_actions(None, {
        "title": "Reboot tonight", "summary": "Maintenance window.",
        "steps": [{"title": "Reboot", "method": "system.scheduleReboot",
                   "params": {"sid": 7, "earliestOccurrence": "2099-01-01T22:00:00Z"}}]}, ALICE)
    done = await run_to_end(engine, approval["id"], acknowledge_risk=True)
    record = done["result"]["hosts"]["Multi-Linux Manager"]["steps"][0]
    assert done["status"] == "applied" and "does not wait" in record["note"]
    assert not any(m.startswith("schedule.list") for _, m, _ in mlm.calls)


# ── MCP tools that change something ────────────────────────────────────────

def test_mcp_reads_are_direct_and_allowed_writes_are_for_action_plans_only():
    bridge = McpBridge({})
    server = McpServer(name="uyuni", url="http://x", allow_tools=["schedule_system_reboot"])
    classify = lambda name: bridge._classify(server, {"name": name})  # noqa: E731
    for name in ("summarize_system_updates", "check_all_systems_for_updates", "summarize_fleet_updates",
                 "query_system_updates", "list_systems_needing_reboot", "get_unscheduled_errata"):
        assert classify(name)[0], name
    exposed, _, action = classify("schedule_system_reboot")
    assert not exposed and action
    for name in ("schedule_pending_updates_to_system", "cancel_action", "add_system", "remove_system",
                 "create_system_group", "add_systems_to_group"):
        exposed, _, action = classify(name)
        assert not exposed and not action, name


async def test_an_allowed_mcp_write_runs_only_from_an_approved_plan(engine, monkeypatch):
    server = McpServer(name="uyuni", url="http://uyuni-mcp.example.test/mcp", allow_tools=["schedule_system_reboot"])
    engine.mcp.servers = {"uyuni": server}
    tool = McpTool("uyuni", "schedule_system_reboot", "mcp_uyuni_schedule_system_reboot", "Reboot a system",
                   {"type": "object", "properties": {"system_id": {"type": "integer"}}}, False, "", True)
    engine.mcp._by_exposed = {tool.exposed_as: tool}
    sent = []

    async def rpc(srv, method, params):
        sent.append(params)
        return {"content": [{"type": "text", "text": "Reboot scheduled, action 55"}]}

    monkeypatch.setattr(engine.mcp, "_rpc", rpc)
    turn = turn_in(engine)
    offered = {s.name for s in engine.toolbox.specs(turn)}
    assert "mcp_uyuni_schedule_system_reboot" not in offered and "propose_action" in offered
    text, meta = await engine.toolbox.call("mcp_uyuni_schedule_system_reboot", {"system_id": 7}, turn)
    assert meta["error"] and sent == []
    text, meta = await engine.toolbox.call("propose_action", {"title": "Reboot hana-n1", "summary": "Kernel update.", "steps": [
        {"title": "Reboot", "target": "mcp", "method": "mcp_uyuni_schedule_system_reboot", "params": {"system_id": 7}}]}, turn)
    approval = engine.db.get_approval(meta["approval_id"])
    assert approval["plan"]["hosts"] == ["MCP uyuni"] and sent == []
    done = await run_to_end(engine, approval["id"], acknowledge_risk=approval["risk"] == "high")
    assert done["status"] == "applied" and sent == [{"name": "schedule_system_reboot", "arguments": {"system_id": 7}}]


# ── settings ───────────────────────────────────────────────────────────────

def test_the_settings_api_keeps_the_password_to_itself(client, engine):
    engine.mlm.transport = httpx.MockTransport(FakeMlm())
    assert client.put("/api/mlm", headers=AUTH, json={"url": "http://mlm.example.test", "user": "admin",
                                                       "password": "pw"}).status_code == 422
    saved = client.put("/api/mlm", headers=AUTH, json={"url": URL, "user": "admin", "password": "pw"})
    assert saved.status_code == 200 and saved.json()["status"]["ok"] and saved.json()["status"]["version"] == "31"
    shown = client.get("/api/mlm", headers=AUTH)
    assert '"pw"' not in shown.text and shown.json()["has_password"]
    assert client.post("/api/mlm/test", headers=AUTH).json()["status"]["ok"]
    audit = json.dumps(engine.db.list_audit())
    assert "mlm.saved" in audit and '"pw"' not in audit
    assert client.delete("/api/mlm", headers=AUTH).json()["configured"] is False
