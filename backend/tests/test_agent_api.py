from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from kernelagent.app import create_app
from kernelagent.kb.ingest import parse_antora, parse_docbook
from kernelagent.llm.anthropic import AnthropicClient
from kernelagent.llm.openai_compat import OpenAICompatClient
from kernelagent.mcp_client import McpBridge, McpError
from kernelagent.inventory import McpServer
from conftest import ALICE, OWNER

AUTH = {"Authorization": "Bearer test-token"}


async def collect(agent, session_id, text):
    return [event async for event in agent.run_turn(session_id, text, OWNER) if event["type"] != "start"]


async def test_turn_runs_tools_and_persists_a_consistent_history(engine, ssh, llm):
    ssh.on("crm_mon", stdout="2 nodes configured\nOnline: [ node1 node2 ]")
    llm.script = [[("ssh_run", {"hosts": ["tag:cluster"], "command": "crm_mon -1 -r"})], "Both nodes are online."]
    sid = engine.db.create_session()["id"]
    events = await collect(engine.agent, sid, "is the cluster ok?")
    assert [e["type"] for e in events] == ["tool_call", "tool_result", "text", "done"]
    assert "Online: [ node1 node2 ]" in events[1]["output"]
    assert sorted(h for h, _ in ssh.calls) == ["node1", "node2"]
    roles = [m["role"] for m in engine.db.get_messages(sid)]
    assert roles == ["user", "assistant", "tool", "assistant"]
    assert engine.db.get_session(sid)["title"] == "is the cluster ok?"
    # The second model call saw the tool result.
    assert llm.requests[1]["messages"][-1]["role"] == "tool"
    assert "node1" in llm.requests[0]["system"] and "hana-system-replication" in llm.requests[0]["system"]


async def test_agent_cannot_change_state_through_ssh_run(engine, ssh, llm):
    llm.script = [[("ssh_run", {"hosts": ["web1"], "command": "systemctl restart sshd"})],
                  [("ssh_run", {"hosts": ["web1"], "command": "rm -rf /"})], "ok"]
    sid = engine.db.create_session()["id"]
    events = await collect(engine.agent, sid, "restart ssh")
    results = [e for e in events if e["type"] == "tool_result"]
    assert "Not executed" in results[0]["output"] and "propose_remediation" in results[0]["output"]
    assert "Refused" in results[1]["output"]
    assert ssh.calls == []


async def test_proposal_waits_for_the_operator_and_outcome_returns_to_the_chat(engine, ssh, llm):
    plan = {"title": "Restart chronyd", "summary": "Time sync is stopped.", "hosts": ["web1"],
            "steps": [{"title": "restart", "command": "systemctl restart chronyd",
                       "verify_command": "systemctl is-active --quiet chronyd"}]}
    llm.script = [[("propose_remediation", plan)], "The plan is waiting for your approval."]
    sid = engine.db.create_session()["id"]
    events = await collect(engine.agent, sid, "fix time sync on web1")
    result = next(e for e in events if e["type"] == "tool_result")
    approval_id = result["meta"]["approval_id"]
    assert "PENDING" in result["output"] and ssh.calls == []

    engine.remediation.approve(approval_id, ALICE)
    await engine.remediation.drain()
    assert ssh.commands("web1") == ["systemctl restart chronyd", "systemctl is-active --quiet chronyd"]
    last = engine.db.get_messages(sid)[-1]
    assert last["role"] == "event" and "APPLIED" in last["content"]
    assert engine.db.get_approval(approval_id)["decided_by"] == "alice"


async def test_tool_errors_reach_the_model_as_text(engine, llm):
    llm.script = [[("skill_view", {"name": "nope"}), ("ssh_run", {"hosts": ["ghost"], "command": "uptime"}),
                   ("no_such_tool", {})], "sorry"]
    sid = engine.db.create_session()["id"]
    events = await collect(engine.agent, sid, "hi")
    outputs = [e["output"] for e in events if e["type"] == "tool_result"]
    assert "No skill named" in outputs[0] and "Not connected" in outputs[1] and "Unknown tool" in outputs[2]


async def test_hosts_that_are_not_connected_do_not_stop_the_others(engine, ssh, llm):
    """An integration's list of systems mixes connected and unknown hosts: run on the first, name the second."""
    ssh.on("systemctl", stdout="chronyd.service\nsshd.service")
    llm.script = [[("ssh_run", {"hosts": ["ha-n1", "web1", "kvm2"], "command": "systemctl list-units --type=service"})],
                  [("ssh_run", {"hosts": ["ha-n1", "kvm2"], "command": "uptime"})], "done"]
    sid = engine.db.create_session()["id"]
    events = await collect(engine.agent, sid, "which services run on the SUSE hosts?")
    results = [e for e in events if e["type"] == "tool_result"]
    assert [h for h, _ in ssh.calls] == ["web1"]
    assert results[0]["output"].startswith("Not connected, so not run there: ha-n1, kvm2.")
    assert "sshd.service" in results[0]["output"] and results[0]["meta"]["not_connected"] == ["ha-n1", "kvm2"]
    # None of them connected: nothing runs, and the model is told to show the list and ask, not to promise a form.
    assert results[1]["meta"]["error"] and "Nothing was run" in results[1]["output"]
    assert "No form is shown until you call it" in results[1]["output"]


async def test_iteration_limit_stops_a_runaway_loop(engine, llm):
    engine.settings.max_iterations = 3
    llm.script = [[("list_hosts", {})]] * 10
    sid = engine.db.create_session()["id"]
    events = await collect(engine.agent, sid, "loop")
    assert len(llm.requests) == 3 and "stopped after 3" in events[-2]["text"]


async def test_skill_view_and_memory(engine, llm):
    llm.script = [[("skill_view", {"name": "sles-patching"}), ("memory_save", {"operations": [{"op": "add", "text": "SID HA1, instance 10"}]})], "noted"]
    sid = engine.db.create_session()["id"]
    events = await collect(engine.agent, sid, "learn")
    results = {e["name"]: e["output"] for e in events if e["type"] == "tool_result"}
    assert "zypper" in results["skill_view"]
    assert "SID HA1" in engine.memory.read()
    assert "SID HA1" in engine.agent.system_prompt()


def _exchange(i, size=12000):
    return [{"role": "user", "content": f"q{i}"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": f"c{i}", "name": "ssh_run", "arguments": {}}]},
            {"role": "tool", "tool_call_id": f"c{i}", "name": "ssh_run", "content": "x" * size},
            {"role": "assistant", "content": "a", "tool_calls": []}]




def test_claude_replies_are_replayed_block_for_block():
    raw = {"kind": "anthropic", "model": "claude-opus-5-5", "content": [
        {"type": "thinking", "thinking": "", "signature": "sig1"},
        {"type": "text", "text": "Checking the cluster."},
        {"type": "tool_use", "id": "t1", "name": "ssh_run", "input": {"hosts": ["hana-node1"]}}]}
    history = [
        {"role": "user", "content": "check"},
        {"role": "assistant", "content": "Checking the cluster.", "raw": raw,
         "tool_calls": [{"id": "t1", "name": "ssh_run", "arguments": {"hosts": ["hana-node1"]}}]},
        {"role": "tool", "tool_call_id": "t1", "name": "ssh_run", "content": "ok"},
    ]
    kept = AnthropicClient.convert(history)
    assert kept[1]["content"] == raw["content"]               # thinking goes back unmodified
    stripped = AnthropicClient.convert(history, keep_thinking=False)
    assert [b["type"] for b in stripped[1]["content"]] == ["text", "tool_use"]
    oai = OpenAICompatClient.convert("sys", history)          # other providers never see Claude's native blocks
    assert "raw" not in oai[2] and oai[2]["tool_calls"][0]["id"] == "t1"


def test_anthropic_client_recovers_and_reports(monkeypatch):
    import asyncio
    import kernelagent.llm.anthropic as mod
    from kernelagent.llm.base import LLMError
    sent = []
    replies = [LLMError("HTTP 400 from x: Invalid `signature` in `thinking` block. The block is bound to a different conversation."),
               {"stop_reason": "end_turn", "model": "claude-opus-5-5",
                "content": [{"type": "thinking", "thinking": "", "signature": "s2"}, {"type": "text", "text": "done"}]},
               {"stop_reason": "refusal", "stop_details": {"category": "cyber"}, "content": []}]

    async def fake_post(url, headers, payload, **_):
        sent.append(payload)
        reply = replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(mod, "post_json", fake_post)
    history = [{"role": "user", "content": "one"},
               {"role": "assistant", "content": "hi", "tool_calls": [], "raw": {"kind": "anthropic", "content": [
                   {"type": "thinking", "thinking": "", "signature": "s1"}, {"type": "text", "text": "hi"}]}},
               {"role": "user", "content": "two"}]
    client = AnthropicClient("", "claude-opus-5-5", "k")
    first = asyncio.run(client.complete("sys", history, []))
    assert [b["type"] for b in sent[0]["messages"][1]["content"]] == ["thinking", "text"]
    assert [b["type"] for b in sent[1]["messages"][1]["content"]] == ["text"]     # retried without thinking
    assert sent[1]["messages"][-1]["content"][-1]["cache_control"] == {"type": "ephemeral"}
    assert first.text == "done" and first.raw["content"][0]["type"] == "thinking"
    refused = asyncio.run(client.complete("sys", history, []))
    assert "declined" in refused.text and "cyber" in refused.text and refused.raw is None and not refused.tool_calls


def test_provider_message_conversion():
    history = [
        {"role": "user", "content": "check"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "t1", "name": "ssh_run", "arguments": {"a": 1}},
                                                            {"id": "t2", "name": "kb_search", "arguments": {}}]},
        {"role": "tool", "tool_call_id": "t1", "name": "ssh_run", "content": "out1"},
        {"role": "tool", "tool_call_id": "t2", "name": "kb_search", "content": ""},
        {"role": "event", "content": "Remediation applied"},
        {"role": "user", "content": "thanks"},
    ]
    claude = AnthropicClient.convert(history)
    assert [m["role"] for m in claude] == ["user", "assistant", "user"]
    assert [b["type"] for b in claude[1]["content"]] == ["tool_use", "tool_use"]
    assert [b["type"] for b in claude[2]["content"]] == ["tool_result", "tool_result", "text", "text"]
    assert claude[2]["content"][1]["content"] == "(no output)"
    oai = OpenAICompatClient.convert("sys", history)
    assert [m["role"] for m in oai] == ["system", "user", "assistant", "tool", "tool", "user", "user"]
    assert json.loads(oai[2]["tool_calls"][0]["function"]["arguments"]) == {"a": 1}


def test_mcp_only_exposes_read_only_tools():
    bridge = McpBridge({})
    server = McpServer(name="t", url="http://x", allow_tools=["Catalog_*"], deny_tools=["Settings_*"])
    exposed = lambda name, **ann: bridge._classify(server, {"name": name, "annotations": ann})[0]  # noqa: E731
    assert exposed("Host_list") and exposed("execute_query") and exposed("Catalog_catalog")
    assert exposed("anything", readOnlyHint=True)
    assert not exposed("Cluster_request_checks_execution")
    assert not exposed("Settings_get_api_key_settings")
    assert not exposed("frobnicate") and not exposed("anything", readOnlyHint=False)
    assert not exposed("logs_query", readOnlyHint=False)        # a connector that is not for metrics or logs
    # A logs or metrics connector whose server marks its queries as state-changing: the queries are queries. A tool
    # whose name is a change stays hidden, and a deny entry still wins.
    logs = McpServer(name="central", url="http://x", description="Logs of the fleet")
    on_logs = lambda name, **ann: bridge._classify(logs, {"name": name, "annotations": ann})[0]  # noqa: E731
    assert on_logs("logs_query", readOnlyHint=False) and on_logs("logs_label_values", destructiveHint=True)
    assert not on_logs("delete_series", readOnlyHint=False) and not on_logs("frobnicate", readOnlyHint=False)
    denied = McpServer(name="loki", url="http://x", deny_tools=["*_query"])
    assert not bridge._classify(denied, {"name": "loki_query", "annotations": {"readOnlyHint": False}})[0]


def test_doc_parsers_split_by_section():
    docbook = """<html><head><title>Admin Guide | SLES 15 SP7</title></head><body><main><article class="documentation">
      <section class="chapter" id="cha-x" data-id-title="Snapper"><div class="titlepage"><h1>Snapper</h1></div>
        <p>%s</p>
        <section class="sect1" id="sec-undo" data-id-title="Undoing changes"><div class="titlepage"><h2>Undoing</h2></div>
          <p>%s</p><pre class="screen">snapper undochange 1..2</pre></section>
      </section></article></main></body></html>""" % ("Intro text. " * 10, "Use undochange to revert. " * 5)
    title, chunks = parse_docbook(docbook, "https://d/x/")
    assert title == "Admin Guide | SLES 15 SP7"
    assert [c["section"] for c in chunks] == ["Snapper", "Snapper > Undoing changes"]
    assert chunks[1]["url"] == "https://d/x/#sec-undo" and "snapper undochange 1..2" in chunks[1]["body"]
    antora = """<html><body><article class="doc"><h1 class="page">Patch Management</h1><p>%s</p>
      <h2 id="_create"><a class="anchor" href="#_create"></a>1. Create patches</h2><p>%s</p></article></body></html>""" % (
        "Overview of patching. " * 6, "How to create a patch. " * 6)
    title, chunks = parse_antora(antora, "https://d/p.html")
    assert title.endswith("Patch Management") and chunks[-1]["section"] == "Patch Management > Create patches"
    assert chunks[-1]["url"] == "https://d/p.html#_create"


def test_kb_search_ranks_and_filters(engine):
    engine.kb.replace_source("a", "sles", "https://d/a", "Admin Guide", [
        {"section": "Snapper > Undoing changes", "url": "https://d/a#u", "body": "Use snapper undochange to revert zypper changes."},
        {"section": "Zypper", "url": "https://d/a#z", "body": "Install patches with zypper patch."}])
    engine.kb.replace_source("b", "sle-ha", "https://d/b", "HA Guide", [
        {"section": "Maintenance", "url": "https://d/b#m", "body": "Put the node into maintenance mode before updating."}])
    hits = engine.kb.search("how do I undo zypper changes with snapper?")
    assert hits[0]["url"] == "https://d/a#u"
    assert engine.kb.search("maintenance", product="sles") == []
    assert engine.kb.search("AND OR NOT \" ( *") == [] or True      # FTS operators in user text never raise
    engine.kb.replace_source("a", "sles", "https://d/a", "Admin Guide", [])
    assert engine.kb.search("snapper") == []


# ── HTTP API ────────────────────────────────────────────────────────────────

@pytest.fixture
def client(engine):
    with TestClient(create_app(engine)) as c:
        yield c


def test_api_requires_the_token(client):
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/status").status_code == 401
    assert client.get("/api/status", headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert client.get("/api/status", headers=AUTH).json()["skills"] >= 18


def test_hosts_api_never_returns_credentials(client):
    body = client.get("/api/hosts", headers=AUTH).text
    assert "node1" in body and "s3cr3t-pw" not in body
    assert set(json.loads(body)[0]) == {"name", "address", "user", "port", "become", "tags", "os", "description", "auth",
                                        "source", "key_file"}
    assert json.loads(body)[0]["source"] == "file" and json.loads(body)[0]["auth"] == "password"


def test_llm_provider_crud_keeps_keys_secret(client, engine):
    made = client.post("/api/llm", headers=AUTH, json={"name": "local", "kind": "openai", "base_url": "http://localhost:11434/v1",
                                                         "model": "llama3.1", "api_key": "sk-secret-123456"}).json()
    assert made["is_default"] and made["has_key"] and made["api_key_hint"] == "…3456"
    assert "sk-secret" not in client.get("/api/llm", headers=AUTH).text
    assert "sk-secret" not in engine.db.get_provider(made["id"])["api_key_enc"]
    second = client.post("/api/llm", headers=AUTH, json={"name": "claude", "kind": "anthropic", "model": "claude-sonnet-5-5",
                                                           "api_key": "k2-abcdefghij"}).json()
    assert second["base_url"] == "https://api.anthropic.com" and not second["is_default"]
    # Editing without a key keeps the stored one.
    edited = client.put(f"/api/llm/{made['id']}", headers=AUTH, json={"name": "local", "kind": "openai",
                        "base_url": "http://localhost:11434/v1", "model": "qwen3"}).json()
    assert edited["model"] == "qwen3" and edited["has_key"]
    assert client.post("/api/llm", headers=AUTH, json={"name": "local", "kind": "openai", "base_url": "http://x", "model": "m"}).status_code == 409
    assert client.post("/api/llm", headers=AUTH, json={"name": "bad", "kind": "openai", "base_url": "ftp://x", "model": "m"}).status_code == 422
    client.post(f"/api/llm/{second['id']}/default", headers=AUTH)
    assert engine.db.default_provider()["name"] == "claude"
    client.delete(f"/api/llm/{second['id']}", headers=AUTH)
    assert engine.db.default_provider()["name"] == "local"


def test_chat_stream_and_approval_flow_over_http(client, engine, ssh, llm):
    plan = {"title": "Restart chronyd", "summary": "Time sync is stopped.", "hosts": ["web1"],
            "steps": [{"title": "restart", "command": "systemctl restart chronyd", "rollback_command": "systemctl stop chronyd"}]}
    llm.script = [[("propose_remediation", plan)], "Waiting for approval."]
    sid = client.post("/api/sessions", headers=AUTH).json()["id"]
    resp = client.post(f"/api/sessions/{sid}/chat", headers=AUTH, json={"message": "fix chrony"})
    events = [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: ")]
    assert events[-1]["type"] == "done" and events[-1]["stats"]["tool_calls"] == 1
    assert events[-2]["text"] == "Waiting for approval."

    pending = client.get("/api/approvals?status=pending", headers=AUTH).json()
    assert len(pending) == 1 and pending[0]["risk"] == "medium" and ssh.calls == []
    aid = pending[0]["id"]
    assert client.post(f"/api/approvals/{aid}/approve", headers=AUTH, json={}).status_code == 200
    client.portal.call(engine.remediation.drain)
    done = client.get(f"/api/approvals/{aid}", headers=AUTH).json()
    assert done["status"] == "applied" and done["decided_by"] == "you"
    assert client.post(f"/api/approvals/{aid}/approve", headers=AUTH, json={}).status_code == 409
    assert client.post(f"/api/approvals/{aid}/rollback", headers=AUTH).status_code == 200
    client.portal.call(engine.remediation.drain)
    assert client.get(f"/api/approvals/{aid}", headers=AUTH).json()["status"] == "rolled_back"
    assert ssh.commands("web1") == ["systemctl restart chronyd", "systemctl stop chronyd"]
    messages = client.get(f"/api/sessions/{sid}", headers=AUTH).json()["messages"]
    assert [m["role"] for m in messages][-2:] == ["event", "event"]
    actions = [a["action"] for a in client.get("/api/audit", headers=AUTH).json()]
    assert {"remediation.proposed", "remediation.approved", "remediation.applied", "remediation.rollback_requested"} <= set(actions)


def test_user_skills_can_be_added_and_removed(client, engine):
    text = "---\nname: my-runbook\ndescription: Site-specific runbook used only in this test suite.\n---\n# Mine\n\n## Diagnose\n"
    assert client.post("/api/skills", headers=AUTH, json={"text": text}).json()["source"] == "user"
    assert "my-runbook" in engine.agent.system_prompt()
    assert client.post("/api/skills", headers=AUTH, json={"text": "no frontmatter"}).status_code == 422
    assert client.delete("/api/skills/sles-patching", headers=AUTH).status_code == 409
    assert client.delete("/api/skills/my-runbook", headers=AUTH).status_code == 200
    assert engine.skills.get("my-runbook") is None


def test_a_404_from_a_base_url_without_its_version_path_says_so(monkeypatch):
    import asyncio
    import kernelagent.llm.openai_compat as mod
    from kernelagent.llm.base import LLMError

    async def not_found(url, headers, payload, **_):
        raise LLMError(f'HTTP 404 from {url}: {{"error":{{"message":"Not Found","code":404}}}}')

    monkeypatch.setattr(mod, "post_json", not_found)
    ask = [{"role": "user", "content": "hi"}]
    with pytest.raises(LLMError, match=r"end in /v1 .*this one is https://openrouter\.ai/api$"):
        asyncio.run(OpenAICompatClient("https://openrouter.ai/api/", "m").complete("sys", ask, []))
    # With the version path in place a 404 is about something else, such as the model name: left as it is.
    with pytest.raises(LLMError) as plain:
        asyncio.run(OpenAICompatClient("https://openrouter.ai/api/v1", "m").complete("sys", ask, []))
    assert "Check the base URL" not in str(plain.value)


def _chat(client, sid, message, **extra):
    resp = client.post(f"/api/sessions/{sid}/chat", headers=AUTH, json={"message": message, **extra})
    assert resp.status_code == 200, resp.text
    return [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: ")]


def test_a_message_is_edited_and_an_answer_asked_for_again_by_cutting_the_chat_back(client, engine, llm):
    llm.script = ["first answer", "second answer", "edited answer", "another answer"]
    sid = client.post("/api/sessions", headers=AUTH).json()["id"]
    one = _chat(client, sid, "first question")
    assert one[0]["type"] == "start"
    _chat(client, sid, "second question")
    stored = client.get(f"/api/sessions/{sid}", headers=AUTH).json()["messages"]
    assert [m["role"] for m in stored] == ["user", "assistant", "user", "assistant"]
    assert stored[0]["mid"] == one[0]["message_id"] and all("raw" not in m for m in stored)

    # Editing the second question replaces it and its answer; what came before is still sent to the model.
    _chat(client, sid, "second question, reworded", replace_from=stored[2]["mid"])
    now = client.get(f"/api/sessions/{sid}", headers=AUTH).json()["messages"]
    assert [m["content"] for m in now] == ["first question", "first answer", "second question, reworded", "edited answer"]
    assert [m["content"].split("\n\n[Sent ")[0] for m in llm.requests[-1]["messages"]] == ["first question", "first answer", "second question, reworded"]
    assert all("mid" not in m and "created_at" not in m for m in llm.requests[-1]["messages"])

    # Asking again from the first question drops everything after it. The chat is named after its first message.
    again = _chat(client, sid, "first question", replace_from=now[0]["mid"])
    assert again[-1]["type"] == "done"
    final = client.get(f"/api/sessions/{sid}", headers=AUTH).json()
    assert [m["content"] for m in final["messages"]] == ["first question", "another answer"]
    assert final["title"] == "first question"

    # A message that is gone, or that is not the operator's, cannot be the place to cut.
    assert client.post(f"/api/sessions/{sid}/chat", headers=AUTH, json={"message": "x", "replace_from": stored[2]["mid"]}).status_code == 409
    assert client.post(f"/api/sessions/{sid}/chat", headers=AUTH,
                       json={"message": "x", "replace_from": final["messages"][1]["mid"]}).status_code == 409
    assert len(client.get(f"/api/sessions/{sid}", headers=AUTH).json()["messages"]) == 2


def test_a_chat_is_renamed_and_keeps_the_name_the_operator_gave_it(client, engine, llm):
    sid = client.post("/api/sessions", headers=AUTH).json()["id"]
    first = _chat(client, sid, "is the cluster ok?")[0]["message_id"]
    assert client.get(f"/api/sessions/{sid}", headers=AUTH).json()["title"] == "is the cluster ok?"
    _chat(client, sid, "what about fencing on node2?", replace_from=first)       # an edited first message renames it
    assert client.get(f"/api/sessions/{sid}", headers=AUTH).json()["title"] == "what about fencing on node2?"

    assert client.patch(f"/api/sessions/{sid}", headers=AUTH, json={"title": "   "}).status_code == 422
    assert client.patch("/api/sessions/nope", headers=AUTH, json={"title": "x"}).status_code == 404
    assert client.patch(f"/api/sessions/{sid}", json={"title": "x"}).status_code == 401
    renamed = client.patch(f"/api/sessions/{sid}", headers=AUTH, json={"title": "  Cluster  check, node2 "})
    assert renamed.status_code == 200 and renamed.json()["title"] == "Cluster check, node2"
    first = client.get(f"/api/sessions/{sid}", headers=AUTH).json()["messages"][0]["mid"]
    _chat(client, sid, "something else entirely", replace_from=first)
    assert client.get(f"/api/sessions/{sid}", headers=AUTH).json()["title"] == "Cluster check, node2"
    assert [s["title"] for s in client.get("/api/sessions", headers=AUTH).json()] == ["Cluster check, node2"]


def test_cutting_a_chat_back_drops_the_suggestions_of_the_removed_answer(engine):
    sid = engine.db.create_session()["id"]
    ids = engine.db.add_messages(sid, [{"role": "user", "content": "q"}, {"role": "assistant", "content": "a", "tool_calls": []}])
    engine.db.set_suggestions(sid, 2, ["next?"])
    assert engine.db.message_role(sid, ids[0]) == "user" and engine.db.message_role("other", ids[0]) is None
    assert engine.db.truncate_messages(sid, ids[1]) == 1
    assert engine.db.get_suggestions(sid) is None and [m["mid"] for m in engine.db.get_messages(sid)] == [ids[0]]


async def test_the_agent_is_told_which_integrations_are_connected_and_to_use_them_first(engine, llm, monkeypatch):
    from kernelagent.inventory import McpServer
    servers = {"mlm": McpServer(name="mlm", url="http://mlm.invalid/mcp", description="Patch and CVE status of every system"),
               "trento": McpServer(name="trento", url="http://trento.invalid/mcp")}
    engine.mcp.servers = servers
    seen = []

    async def rpc(server, method, params):
        seen.append(server.name)
        if server.name == "trento":
            raise McpError("cannot reach http://trento.invalid/mcp: ConnectError")
        return {"tools": [{"name": "list_systems", "description": "All systems"}, {"name": "remove_system"}]}

    monkeypatch.setattr(engine.mcp, "_rpc", rpc)
    sid = engine.db.create_session()["id"]
    await collect(engine.agent, sid, "how is the fleet?")
    system, tools = llm.requests[-1]["system"], llm.requests[-1]["tools"]
    # Checked at the start of the turn, not only when the engine started.
    assert sorted(seen) == ["mlm", "trento"]
    assert "mcp_mlm_list_systems" in tools and "mcp_mlm_remove_system" not in tools
    assert "- mlm: Patch and CVE status of every system. Connected, 1 read-only tools named mcp_mlm_*" in system
    assert "- trento. UNREACHABLE right now" in system
    assert "Go to them FIRST" in system and "deep analysis" in system
    # A server that is down is looked at again soon; one that answered is trusted for a while.
    await collect(engine.agent, sid, "and now?")
    assert len(seen) == 2
    engine.mcp.checked_at -= 30
    await collect(engine.agent, sid, "and now?")
    assert len(seen) == 4

    engine.mcp.servers = {}
    assert "- loki: Logs of the hosts and services. NOT SET UP YET" in engine.agent.system_prompt()


def test_the_model_list_only_offers_models_that_can_chat():
    from kernelagent.llm import chat_models
    listed = ["gpt-5", "text-embedding-3-large", "whisper-1", "gpt-5", "tts-1-hd", "dall-e-3", "omni-moderation-latest",
              "nomic-embed-text:latest", "llama3.1:8b", "gpt-4o-realtime-preview", " ", 7]
    assert chat_models(listed) == ["gpt-5", "llama3.1:8b"]


def test_the_provider_form_lists_models_before_saving_and_keeps_a_stored_key_on_its_own_server(client, monkeypatch):
    import kernelagent.api.connections as mod
    asked = []

    class Listing:
        def __init__(self, kind, base_url, key):
            self.kind, self.base_url, self.key = kind, base_url, key

        async def list_models(self):
            asked.append((self.kind, self.base_url, self.key))
            if "broken" in self.key:
                raise RuntimeError("HTTP 401 listing models: invalid key")
            return ["model-b", "text-embedding-3-small", "model-a"]

    monkeypatch.setattr(mod, "make_client", lambda kind, base_url, model, key="", **_: Listing(kind, base_url, key))
    ask = lambda **body: client.post("/api/llm/models", headers=AUTH, json=body)  # noqa: E731

    fresh = ask(kind="openai", base_url="http://localhost:11434/v1/", api_key="sk-new-key").json()
    assert fresh == {"models": ["model-b", "model-a"]} and asked[-1] == ("openai", "http://localhost:11434/v1", "sk-new-key")
    assert ask(kind="anthropic").status_code == 200 and asked[-1] == ("anthropic", "https://api.anthropic.com", "")

    saved = client.post("/api/llm", headers=AUTH, json={"name": "local", "kind": "openai", "base_url": "http://localhost:11434/v1",
                                                          "model": "m", "api_key": "sk-stored-key"}).json()
    ask(kind="openai", base_url="http://localhost:11434/v1", provider_id=saved["id"])
    assert asked[-1][2] == "sk-stored-key"                     # editing, same server: the stored key is used
    ask(kind="openai", base_url="http://127.0.0.1:9999/v1", provider_id=saved["id"])
    assert asked[-1][2] == ""                                  # another server never receives it
    ask(kind="openai", base_url="http://localhost:11434/v1", provider_id=saved["id"], api_key="sk-typed")
    assert asked[-1][2] == "sk-typed"                          # a key typed into the form wins

    failed = ask(kind="openai", base_url="http://localhost:11434/v1", api_key="broken").json()
    assert failed["models"] == [] and "401" in failed["error"]
    assert ask(kind="nope", base_url="http://localhost:1/v1").status_code == 422
    assert ask(kind="openai", base_url="ftp://localhost/v1").status_code == 422
    assert client.post("/api/llm/models", json={"kind": "openai"}).status_code == 401
