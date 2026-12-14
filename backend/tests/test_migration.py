"""Moving the data of an earlier version into PostgreSQL, and what is kept for how long."""
from __future__ import annotations

import json
import sqlite3
import time

import pytest

from engine.migrate_sqlite import Refused, migrate

OLD = """
CREATE TABLE sessions (id TEXT PRIMARY KEY, title TEXT, created_at REAL, updated_at REAL);
CREATE TABLE messages (id INTEGER PRIMARY KEY AUTOINCREMENT, session_id TEXT, role TEXT, body TEXT, created_at REAL);
CREATE TABLE approvals (id TEXT PRIMARY KEY, session_id TEXT, status TEXT, risk TEXT, title TEXT, plan TEXT, result TEXT, created_at REAL, decided_at REAL, decided_by TEXT, note TEXT);
CREATE TABLE llm_providers (id TEXT PRIMARY KEY, name TEXT, kind TEXT, base_url TEXT, model TEXT, api_key_enc TEXT, max_tokens INTEGER, temperature REAL, is_default INTEGER, created_at REAL);
CREATE TABLE audit (id INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, actor TEXT, action TEXT, detail TEXT);
CREATE TABLE incidents (id TEXT PRIMARY KEY, created_at REAL, updated_at REAL, kind TEXT, outcome TEXT, title TEXT, hosts TEXT, symptom TEXT, cause TEXT, resolution TEXT, lesson TEXT, tags TEXT, approval_id TEXT, session_id TEXT, source TEXT);
CREATE TABLE mcp_servers (name TEXT PRIMARY KEY, url TEXT, api_key_enc TEXT, enabled INTEGER, allow_tools TEXT, deny_tools TEXT, description TEXT, timeout INTEGER, created_at REAL);
CREATE TABLE session_suggestions (session_id TEXT PRIMARY KEY, at INTEGER, items TEXT);
CREATE TABLE users (id TEXT PRIMARY KEY, email TEXT, name TEXT, password_hash TEXT, google_sub TEXT, created_at REAL, last_login REAL);
CREATE TABLE user_sessions (token_hash TEXT PRIMARY KEY, user_id TEXT, created_at REAL, expires_at REAL);
"""


@pytest.fixture
def old(tmp_path, engine):
    from engine.accounts import hash_password
    path = tmp_path / "engine.sqlite"
    with sqlite3.connect(path) as db:
        db.executescript(OLD)
        db.execute("INSERT INTO users VALUES ('u1', 'admin', 'Admin', ?, NULL, 1, 2)", (hash_password("Short@123"),))
        db.execute("INSERT INTO sessions VALUES ('c1', 'First', 1, 2)")
        for role, body in (("user", {"role": "user", "content": "hi \x00 there"}), ("assistant", {"role": "assistant", "content": "ok", "tool_calls": []})):
            db.execute("INSERT INTO messages (session_id, role, body, created_at) VALUES ('c1', ?, ?, 1)", (role, json.dumps(body)))
        db.execute("INSERT INTO session_suggestions VALUES ('c1', 2, '[\"next?\"]')")
        db.execute("INSERT INTO approvals VALUES ('a1', 'c1', 'applied', 'low', 'T', '{\"hosts\": []}', '{}', 1, 2, 'x', NULL)")
        db.execute("INSERT INTO llm_providers VALUES ('p1', 'main', 'openai', 'https://x/v1', 'm', ?, NULL, NULL, 1, 1)", (engine.box.encrypt("sk-1"),))
        db.execute("INSERT INTO incidents VALUES ('i1', 1, 2, 'investigation', 'diagnosed', 'Chrony drift', '[\"web1\"]', 'clock off', '', '', '', '[\"chrony\"]', NULL, NULL, 'agent')")
        db.execute("INSERT INTO mcp_servers VALUES ('mlm', 'http://x/mcp', '', 1, '[\"a\"]', '[]', '', 30, 1)")
        for i in range(3):
            db.execute("INSERT INTO audit (ts, actor, action, detail) VALUES (?, 'x', 'y', '{\"n\": 1}')", (i,))
        db.execute("INSERT INTO user_sessions VALUES ('h', 'u1', 1, 2)")
    return path


def test_everything_worth_keeping_arrives_and_the_old_password_still_works(client, engine, old):
    before = old.read_bytes()
    counts = migrate(old, engine.settings, engine.platform.db)
    assert counts["messages"] == 2 and counts["audit"] == 3 and "user_sessions" not in counts and old.read_bytes() == before
    reply = client.post("/api/auth/login", json={"email": "admin", "password": "Short@123"})
    assert reply.status_code == 200 and reply.json()["user"]["role"] == "owner" and reply.json()["user"]["platform_admin"]
    headers = {"Authorization": f"Bearer {reply.json()['token']}"}
    chat = client.get("/api/sessions/c1", headers=headers).json()
    assert [m["content"] for m in chat["messages"]] == ["hi  there", "ok"] and chat["user_id"] == "u1"
    assert engine.box.decrypt(engine.db.default_provider()["api_key_enc"]) == "sk-1"
    assert [i["id"] for i in engine.incidents.search("chrony drifts")] == ["i1"] and engine.db.get_mcp_server("mlm")["allow_tools"] == ["a"]
    assert engine.db.verify_audit()["ok"] and engine.db.get_approval("a1")["plan"] == {"hosts": []}
    with pytest.raises(Refused, match="already has users"):
        migrate(old, engine.settings, engine.platform.db)
    assert engine.platform.db.count_users() == 1


def test_a_move_that_fails_leaves_nothing_behind(engine, old):
    with sqlite3.connect(old) as db:
        db.execute("INSERT INTO approvals VALUES ('a2', 'c1', 'applied', 'low', 'T', 'not json', '{}', 1, 2, 'x', NULL)")
    with pytest.raises(ValueError):
        migrate(old, engine.settings, engine.platform.db)
    assert engine.platform.db.count_users() == 0 and engine.db.list_sessions() == []


def test_the_ssh_key_of_an_earlier_version_is_taken_over(engine):
    import asyncssh
    key = asyncssh.generate_private_key("ssh-ed25519", comment="old")
    folder = engine.settings.data_dir / "ssh"
    folder.mkdir()
    key.write_private_key(str(folder / "id_ed25519"))
    assert engine.connections.public_key().split()[1] == key.export_public_key().decode().split()[1]


def test_old_data_goes_when_its_time_is_over(engine):
    db, now = engine.db, time.time()
    sid = db.create_session()["id"]
    db.add_messages(sid, [{"role": "assistant", "content": "a", "tool_calls": [], "raw": {"big": "x" * 500}},
                          {"role": "tool", "tool_call_id": "1", "name": "ssh_run", "content": "o" * 5000, "meta": {"chart": {"x": 1}, "hosts": 1}}])
    db.audit("x", "old")
    engine.platform.db.prune(now + 10 * 86400)
    assert len(db.get_messages(sid)[1]["content"]) == 5000
    counts = engine.platform.db.prune(now + 31 * 86400)
    first, second = db.get_messages(sid)
    assert counts["tool_outputs"] == 2 and first["content"] == "a" and "raw" not in first
    assert len(second["content"]) < 600 and second["meta"] == {"hosts": 1} and len(db.list_audit()) == 1
    assert engine.platform.db.prune(now + 400 * 86400)["audit"] == 1 and db.get_session(sid)
    engine.platform.db.update_org("default", settings={"retention": {"chat_days": 90}})
    assert engine.platform.db.prune(now + 400 * 86400)["chats"] == 1 and db.get_session(sid) is None
