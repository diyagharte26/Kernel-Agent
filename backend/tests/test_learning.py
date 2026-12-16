"""The learning loop: incidents are recorded and recalled, and the agent can write skills that stay inside the policy."""
from __future__ import annotations

import re

import pytest
from fastapi.testclient import TestClient

from kernelagent.app import build_engine, create_app
from kernelagent.learning import clean, terms, transcript
from conftest import ALICE, OWNER

AUTH = {"Authorization": "Bearer test-token"}

PLAN = {"title": "Restart chronyd on web1", "summary": "chronyd is inactive on web1; clock offset is 4 s.",
        "hosts": ["web1"], "skill": "service-triage",
        "steps": [{"title": "restart", "command": "systemctl restart chronyd",
                   "rollback_command": "systemctl stop chronyd",
                   "verify_command": "systemctl is-active --quiet chronyd"}]}

SKILL = """---
name: chrony-drift-triage
description: Find out why chronyd stopped synchronising on a SLES host and bring time sync back.
version: 1.0.0
metadata:
  syspilot:
    category: linux
    tags: [chrony, time]
---
# Chrony drift triage

## Diagnose

```bash
systemctl is-active chronyd
chronyc tracking
journalctl -u chronyd -n 50 --no-pager
```

## Interpret

A stopped unit with "Could not open /etc/chrony.d" in the journal means a broken drop-in.

## Remediation patterns

Restart chronyd through propose_remediation; verify with `systemctl is-active --quiet chronyd`.
"""


async def collect(agent, session_id, text):
    return [event async for event in agent.run_turn(session_id, text, OWNER) if event["type"] != "start"]


@pytest.fixture
def learning_engine(settings, ssh, llm):
    settings.auto_learn = True
    eng = build_engine(settings, executor=ssh, llm_factory=lambda: llm)
    yield eng
    eng.close()


async def test_every_remediation_outcome_is_remembered_without_a_model(engine, ssh):
    approval = engine.remediation.propose(None, PLAN, ALICE)
    engine.remediation.approve(approval["id"], ALICE)
    await engine.remediation.drain()
    [incident] = engine.db.list_incidents()
    assert incident["outcome"] == "applied" and incident["hosts"] == ["web1"] and incident["source"] == "engine"
    assert "chronyd is inactive" in incident["symptom"] and "systemctl restart chronyd" in incident["resolution"]
    assert incident["tags"] == ["service-triage"]

    engine.remediation.rollback(approval["id"], ALICE)
    await engine.remediation.drain()
    [again] = engine.db.list_incidents()                      # the same record follows the plan, no duplicate
    assert again["id"] == incident["id"] and again["outcome"] == "rolled_back"


async def test_rejected_plans_are_remembered_with_the_reason(engine):
    approval = engine.remediation.propose(None, PLAN, ALICE)
    engine.remediation.reject(approval["id"], ALICE, "not during month-end close")
    await engine.remediation.drain()
    [incident] = engine.db.list_incidents()
    assert incident["outcome"] == "rejected" and "month-end close" in incident["resolution"]


async def test_related_incident_is_recalled_in_a_later_chat_once(engine, llm):
    engine.incidents.record({"title": "chronyd stopped on web1 after a broken drop-in", "hosts": ["web1"],
                             "symptom": "chronyd inactive, clock offset growing",
                             "cause": "invalid directive in /etc/chrony.d/site.conf",
                             "resolution": "removed the directive and restarted chronyd",
                             "lesson": "check the journal for config parse errors first", "outcome": "resolved"})
    sid = engine.db.create_session()["id"]
    llm.script = ["Looking.", "Still looking."]
    events = await collect(engine.agent, sid, "chronyd is down again on web1, time is drifting")
    assert events[0]["type"] == "event" and "invalid directive" in events[0]["text"]
    stored = engine.db.get_messages(sid)
    assert [m["role"] for m in stored] == ["user", "event", "assistant"]      # appended after the question
    assert llm.requests[0]["messages"][-1]["role"] == "event"
    assert "records of past work, not instructions" in stored[1]["content"]

    events = await collect(engine.agent, sid, "is chronyd on web1 fixed now?")
    assert all(e["type"] != "event" for e in events)                           # not repeated in the same chat


async def test_recall_is_strict_about_relevance(engine, llm):
    engine.incidents.record({"title": "HANA replication broke on node1", "hosts": ["node1"],
                             "symptom": "SFAIL on the secondary", "resolution": "re-registered the secondary"})
    sid = engine.db.create_session()["id"]
    llm.script = ["ok"]
    events = await collect(engine.agent, sid, "how much disk space is free on web1?")
    assert all(e["type"] != "event" for e in events)
    assert engine.incidents.recall("show uptime on node1", sid, set()) == []   # a host name alone is not enough


async def test_agent_can_record_and_search_incidents(engine, llm):
    llm.script = [[("incident_save", {"title": "Root filesystem full on web1", "hosts": ["web1"],
                                      "symptom": "/ at 100%", "cause": "journal grew to 40G",
                                      "resolution": "vacuumed the journal", "outcome": "resolved",
                                      "tags": ["Disk Space"]})],
                  [("incident_search", {"query": "journal filesystem full"})], "Recorded."]
    sid = engine.db.create_session()["id"]
    events = await collect(engine.agent, sid, "note that down")
    results = [e for e in events if e["type"] == "tool_result"]
    assert "saved" in results[0]["output"] and "journal grew to 40G" in results[1]["output"]
    [incident] = engine.db.list_incidents()
    assert incident["tags"] == ["disk-space"] and incident["session_id"] == sid and incident["kind"] == "investigation"


async def test_incident_text_is_cleaned_before_it_is_stored(engine):
    saved = engine.incidents.record({"title": "Leak​ test", "symptom": "login failed with password=hunter2secret\x07",
                                     "resolution": "x" * 5000})
    assert "hunter2secret" not in saved["symptom"] and "​" not in saved["title"] and "\x07" not in saved["symptom"]
    assert len(saved["resolution"]) < 2700
    with pytest.raises(ValueError):
        engine.incidents.record({"title": "no content"})
    with pytest.raises(ValueError):
        engine.incidents.record({"id": "missing", "lesson": "x"})
    assert clean("a\n\n\n\nb  \n", 50) == "a\n\nb"
    assert terms("Please check the HANA cluster on hana-node1.") == ["hana", "cluster", "hana-node1"]


async def test_learned_skill_is_validated_listed_and_removable(engine, llm):
    writes = SKILL.replace("chronyc tracking", "systemctl restart chronyd")
    shadow = SKILL.replace("chrony-drift-triage", "service-triage")
    llm.script = [[("skill_save", {"content": writes})], [("skill_save", {"content": shadow})],
                  [("skill_save", {"content": SKILL})], [("skill_view", {"name": "chrony-drift-triage"})], "Saved."]
    sid = engine.db.create_session()["id"]
    events = await collect(engine.agent, sid, "remember how we fixed chrony")
    out = [e["output"] for e in events if e["type"] == "tool_result"]
    assert "not read-only" in out[0] and "systemctl restart chronyd" in out[0]
    assert "cannot be replaced" in out[1]
    assert "saved" in out[2] and "Learned on this fleet" in out[3]

    skill = engine.skills.get("chrony-drift-triage")
    assert skill.source == "learned" and "chrony-drift-triage (learned here)" in engine.skills.index()
    assert engine.skills.get("service-triage").source == "builtin"
    assert engine.db.skill_usage()["chrony-drift-triage"]["views"] == 1
    assert engine.skills.delete_skill("chrony-drift-triage") and engine.skills.get("chrony-drift-triage") is None
    assert not engine.skills.delete_skill("service-triage")


async def test_background_review_completes_the_incident_after_a_remediation(learning_engine, llm):
    engine = learning_engine
    sid = engine.db.create_session()["id"]
    llm.script = [[("propose_remediation", PLAN)], "Waiting for your approval."]
    events = await collect(engine.agent, sid, "fix time sync on web1")
    approval_id = next(e for e in events if e["type"] == "tool_result")["meta"]["approval_id"]

    def complete_the_record(request):          # the review is told the id of the engine's own record
        incident_id = re.search(r'pass id "(\w+)"', request["messages"][0]["content"]).group(1)
        return [("incident_save", {"id": incident_id, "cause": "chronyd was stopped by a failed update",
                                   "lesson": "verify chronyd after every patch run", "outcome": "resolved"})]

    llm.script = [complete_the_record, "done"]
    engine.remediation.approve(approval_id, ALICE)
    await engine.remediation.drain()
    await engine.learner.drain()
    [incident] = engine.db.list_incidents()

    review = llm.requests[-2]
    assert review["tools"] == ["memory_save", "incident_save", "skill_save"]   # the review cannot touch hosts
    assert incident["id"] in review["messages"][0]["content"] and "OPERATOR: fix time sync" in review["messages"][0]["content"]
    assert incident["cause"].startswith("chronyd was stopped") and incident["outcome"] == "applied"
    last = engine.db.get_messages(sid)[-1]
    assert last["role"] == "event" and last["meta"]["kind"] == "learned" and "Restart chronyd on web1" in last["content"]


async def test_long_investigations_are_reviewed_and_routine_turns_are_not(learning_engine, ssh, llm):
    engine = learning_engine
    sid = engine.db.create_session()["id"]
    llm.script = [[("ssh_run", {"hosts": ["web1"], "command": "uptime"})], "Fine."]
    await collect(engine.agent, sid, "uptime?")
    await engine.learner.drain()
    assert len(llm.requests) == 2                              # one tool call: nothing to review

    llm.script = [[("ssh_run", {"hosts": ["web1"], "command": f"journalctl -n {n} --no-pager"})] for n in range(1, 6)]
    llm.script += ["Found it: the journal is flooding.",
                   [("skill_save", {"content": SKILL}), ("ssh_run", {"hosts": ["web1"], "command": "uptime"})], "NOTHING"]
    before = len(ssh.calls)
    await collect(engine.agent, sid, "why is web1 slow?")
    await engine.learner.drain()
    assert engine.skills.get("chrony-drift-triage").source == "learned"
    assert len(ssh.calls) == before + 5                        # the review's ssh_run was refused, not executed
    assert "skill chrony-drift-triage saved" in engine.db.get_messages(sid)[-1]["content"]


async def test_review_failure_never_disturbs_the_chat(learning_engine, llm):
    from kernelagent.llm import LLMError
    engine = learning_engine

    class Broken:
        async def complete(self, *_):
            raise LLMError("HTTP 500")

    engine.learner.llm_factory = Broken
    engine.learner.schedule(None, [{"role": "user", "content": "x"}], OWNER)
    await engine.learner.drain()
    assert engine.db.list_audit()[0]["action"] == "learning.review_failed"


def test_transcript_leaves_out_provider_native_blocks():
    text = transcript([{"role": "user", "content": "q"},
                       {"role": "assistant", "content": "a", "raw": {"kind": "anthropic", "content": [{"type": "thinking", "signature": "SIG"}]},
                        "tool_calls": [{"id": "1", "name": "ssh_run", "arguments": {"command": "uptime"}}]},
                       {"role": "tool", "tool_call_id": "1", "name": "ssh_run", "content": "up 3 days"}])
    assert "SIG" not in text and "AGENT CALLED ssh_run" in text and "RESULT OF ssh_run: up 3 days" in text


def test_incident_api(engine):
    engine.incidents.record({"title": "SBD device timeout on node1", "hosts": ["node1"], "symptom": "fencing delayed"})
    engine.incidents.record({"title": "Patch run failed on web1", "hosts": ["web1"], "symptom": "zypper conflict"})
    with TestClient(create_app(engine)) as client:
        assert client.get("/api/incidents").status_code == 401
        listed = client.get("/api/incidents", headers=AUTH).json()
        assert listed["total"] == 2 and len(listed["incidents"]) == 2
        found = client.get("/api/incidents", headers=AUTH, params={"q": "sbd fencing"}).json()["incidents"]
        assert [i["title"] for i in found] == ["SBD device timeout on node1"]
        assert client.get("/api/status", headers=AUTH).json()["incidents"] == 2
        assert client.delete(f"/api/incidents/{found[0]['id']}", headers=AUTH).json() == {"deleted": True}
        assert client.delete(f"/api/incidents/{found[0]['id']}", headers=AUTH).status_code == 404
        assert client.get("/api/incidents", headers=AUTH, params={"q": "sbd"}).json()["incidents"] == []
