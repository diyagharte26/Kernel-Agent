"""Safety of answers and of the API: the hallucination check under answers, the host names the API answers to, the
headers it sends, and rotating the local token."""
from __future__ import annotations

import json
import os
import stat

import pytest
from fastapi.testclient import TestClient

from kernelagent import cli, grounding
from kernelagent.app import allowed_hosts, create_app
from kernelagent.config import Settings
from kernelagent.crypto import resolve_api_token, rotate_api_token
from kernelagent.prompts import BASE

AUTH = {"Authorization": "Bearer test-token"}


def chat(client, sid: str, message: str) -> list[dict]:
    reply = client.post(f"/api/sessions/{sid}/chat", headers=AUTH, json={"message": message})
    assert reply.status_code == 200
    return [json.loads(line[6:]) for line in reply.text.splitlines() if line.startswith("data: ")]


# ── hallucinations ─────────────────────────────────────────────────────────

def test_cited_numbers_links_and_addresses_must_come_from_the_chat():
    answer = ("Patch CVE-2024-1234 and cve-2099-0001, see https://documentation.suse.com/sles/15/real and "
              "https://made.up/guide. node1 is 192.0.2.1, the other one 10.9.9.9; bind to 127.0.0.1 or 0.0.0.0.")
    evidence = ["zypper lp: SUSE-2024-1 fixes CVE-2024-1234", "https://documentation.suse.com/sles/15/real#intro",
                "node1 192.0.2.1"]
    assert grounding.ungrounded(answer, evidence) == ["https://made.up/guide", "CVE-2099-0001", "10.9.9.9"]
    assert grounding.ungrounded("Kernel 5.14.21.150500 is current; version 1.2.3.4.5 too.", []) == []
    assert grounding.ungrounded("It answers on 10.9.9.9.", []) == ["10.9.9.9"]
    assert grounding.ungrounded("All good, nothing to cite.", []) == []


def test_only_what_tools_and_the_person_said_counts_as_evidence():
    messages = [
        {"role": "user", "content": "Is CVE-2024-0001 fixed?"},
        {"role": "assistant", "content": "CVE-2099-9999 is fixed too.", "tool_calls": [{"arguments": {"command": "ping 10.1.1.1"}}]},
        {"role": "tool", "content": "patched: CVE-2024-0002"},
        {"role": "event", "content": "CVE-2099-8888 seen", "meta": {"kind": grounding.KIND}},
        {"role": "event", "content": "Past incident: CVE-2023-0003", "meta": {"kind": "recall"}},
    ]
    text = "\n".join(grounding.evidence_of(messages))
    for real in ("CVE-2024-0001", "CVE-2024-0002", "CVE-2023-0003", "10.1.1.1"):
        assert real in text
    assert "CVE-2099-9999" not in text and "CVE-2099-8888" not in text   # its own words, and this check's notice


def test_an_answer_with_invented_references_gets_a_notice_that_the_model_reads_next_turn(client, engine, llm):
    sid = client.post("/api/sessions", headers=AUTH, json={}).json()["id"]
    llm.script = ["Apply the fix for CVE-2099-0001 from https://made.up/advisory on 10.9.9.9.", "Checked."]
    events = chat(client, sid, "anything to patch on node1?")
    notices = [e for e in events if e.get("type") == "event" and e.get("kind") == grounding.KIND]
    assert len(notices) == 1
    for item in ("CVE-2099-0001", "https://made.up/advisory", "10.9.9.9"):
        assert item in notices[0]["text"]
    stored = [m for m in engine.db.get_messages(sid) if (m.get("meta") or {}).get("kind") == grounding.KIND]
    assert stored and stored[0]["meta"]["items"] == ["https://made.up/advisory", "CVE-2099-0001", "10.9.9.9"]
    chat(client, sid, "are you sure?")
    seen = json.dumps(llm.requests[-1]["messages"])
    assert "may have made them up" in seen


def test_an_answer_that_cites_only_what_the_chat_contains_gets_no_notice(client, engine, llm):
    sid = client.post("/api/sessions", headers=AUTH, json={}).json()["id"]
    llm.script = ["CVE-2024-1234 is the one you asked about; node1 (192.0.2.1) still needs it."]
    events = chat(client, sid, "is CVE-2024-1234 fixed on node1?")
    assert not [e for e in events if e.get("kind") == grounding.KIND]


def test_the_model_is_told_to_tell_facts_from_guesses():
    assert "# Facts, not guesses" in BASE
    for rule in ("not checked", "Never invent", "confirmed", "premise"):
        assert rule in BASE


# ── the API ────────────────────────────────────────────────────────────────

def test_a_request_for_another_host_name_is_refused(client):
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/health", headers={"host": "127.0.0.1:8010"}).status_code == 200
    assert client.get("/api/health", headers={"host": "[::1]:8010"}).status_code == 200
    rebound = client.get("/api/health", headers={"host": "attacker.example:8010"})
    assert rebound.status_code == 400 and "KERNELAGENT_ALLOWED_HOSTS" in rebound.json()["detail"]
    assert client.get("/", headers={"host": "attacker.example"}).status_code == 400


def test_which_host_names_are_allowed(tmp_path):
    local = Settings(data_dir=tmp_path, public_url="https://ka.example.internal")
    assert allowed_hosts(local) >= {"127.0.0.1", "localhost", "::1", "ka.example.internal"}
    assert allowed_hosts(Settings(data_dir=tmp_path, host="0.0.0.0")) is None
    assert allowed_hosts(Settings(data_dir=tmp_path, host="0.0.0.0", allowed_hosts=("ops.lan",))) >= {"ops.lan"}


def test_every_answer_carries_the_headers_that_limit_the_browser(client):
    for path, headers in (("/api/health", {}), ("/api/status", AUTH), ("/", {})):
        res = client.get(path, headers=headers)
        assert res.headers["cross-origin-opener-policy"] == "same-origin"
        assert res.headers["cross-origin-resource-policy"] == "same-origin"
        assert res.headers["x-frame-options"] == "DENY" and res.headers["x-content-type-options"] == "nosniff"
        assert res.headers["referrer-policy"] == "no-referrer"
    assert client.get("/api/status", headers=AUTH).headers["cache-control"] == "no-store"


def test_the_engine_on_all_addresses_answers_any_host_name(engine):
    engine.settings.host = "0.0.0.0"
    engine.settings.allowed_hosts = ()
    with TestClient(create_app(engine)) as c:
        assert c.get("/api/health", headers={"host": "192.168.1.5:8010"}).status_code == 200


# ── the token ──────────────────────────────────────────────────────────────

def test_a_rotated_token_replaces_the_old_one_in_a_private_file(tmp_path):
    old = resolve_api_token(tmp_path)
    new = rotate_api_token(tmp_path)
    assert new != old and len(new) >= 40 and resolve_api_token(tmp_path) == new
    if os.name == "posix":
        assert stat.S_IMODE((tmp_path / "api_token").stat().st_mode) == 0o600
    assert [p.name for p in tmp_path.iterdir()] == ["api_token"]          # no temporary file left behind


def test_the_cli_rotates_the_token_unless_it_is_set_in_the_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("KERNELAGENT_HOME", str(tmp_path))
    monkeypatch.delenv("KERNELAGENT_API_TOKEN", raising=False)
    old = resolve_api_token(tmp_path)
    assert cli.main(["token", "rotate"]) == 0
    assert resolve_api_token(tmp_path) != old
    monkeypatch.setenv("KERNELAGENT_API_TOKEN", "fixed-token-from-env")
    assert cli.main(["token", "rotate"]) == 1


@pytest.mark.parametrize("header", ["", "Bearer ", "Bearer wrong-token", "Basic dGVzdC10b2tlbg==", "test-token"])
def test_the_api_refuses_anything_but_the_token(client, header):
    assert client.get("/api/status", headers={"Authorization": header} if header else {}).status_code == 401
