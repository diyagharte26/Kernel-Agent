"""Hosts and MCP servers are given to the engine by its operator, at runtime, and their secrets stay inside it."""
from __future__ import annotations

import asyncssh
import pytest
from fastapi.testclient import TestClient

from engine.app import build_engine, create_app
from engine.config import Settings
from conftest import OWNER

AUTH = {"Authorization": "Bearer test-token"}
ROOT = __import__("pathlib").Path(__file__).resolve().parent.parent


@pytest.fixture
def client(engine):
    with TestClient(create_app(engine)) as c:
        yield c


async def collect(agent, session_id, text):
    return [event async for event in agent.run_turn(session_id, text, OWNER) if event["type"] != "start"]


def test_a_fresh_install_knows_no_hosts_until_the_operator_adds_one(tmp_path, ssh, llm, database_url):
    settings = Settings(database_url=database_url, data_dir=tmp_path / "data", inventory_path=tmp_path / "absent.yaml", builtin_skills_dir=ROOT / "skills",
                        api_token="test-token", auto_learn=False)
    engine = build_engine(settings, executor=ssh, llm_factory=lambda: llm)
    assert engine.inventory.hosts == {} and engine.inventory.mcp_servers == {}
    assert "(none connected yet. Answer from the integrations" in engine.agent.system_prompt()
    with TestClient(create_app(engine)) as c:
        assert c.get("/api/hosts", headers=AUTH).json() == []
        added = c.post("/api/hosts", headers=AUTH, json={"name": "db1", "address": "db1.example.net", "tags": ["SAP", "prod"]})
        assert added.status_code == 200 and added.json()["auth"] == "engine_key" and added.json()["tags"] == ["prod", "sap"]
    assert "db1 | db1.example.net" in engine.agent.system_prompt()
    engine.platform.close()


async def test_host_added_in_the_ui_is_usable_and_its_password_never_comes_back(client, engine, ssh, llm):
    reply = client.post("/api/hosts", headers=AUTH, json={
        "name": "app1", "address": "192.0.2.50", "user": "admin", "port": 2222, "auth": "password",
        "secret": "Tr0ub4dor&3", "become": True, "tags": ["linux", "web"], "os": "SLES 15 SP7"})
    assert reply.status_code == 200, reply.text
    assert reply.json() == {"name": "app1", "address": "192.0.2.50", "user": "admin", "port": 2222, "become": True,
                            "tags": ["linux", "web"], "os": "SLES 15 SP7", "description": "", "auth": "password",
                            "source": "ui", "key_file": ""}
    everything = client.get("/api/hosts", headers=AUTH).text + client.get("/api/connections", headers=AUTH).text \
        + client.get("/api/audit", headers=AUTH).text
    assert "Tr0ub4dor" not in everything
    assert "Tr0ub4dor" not in str(engine.db.get_host("app1"))                             # encrypted at rest
    assert engine.inventory.hosts["app1"].password == "Tr0ub4dor&3"                       # decrypted only in memory

    llm.script = [[("ssh_run", {"hosts": ["tag:web"], "command": "uptime"})], [("list_hosts", {})], "ok"]
    sid = engine.db.create_session()["id"]
    events = await collect(engine.agent, sid, "uptime on the web hosts")
    assert ssh.calls == [("app1", "uptime")]
    assert "Tr0ub4dor" not in str(events) and "Tr0ub4dor" not in llm.requests[0]["system"]


def test_editing_keeps_the_secret_unless_a_new_one_is_given(client, engine):
    base = {"name": "app1", "address": "192.0.2.50", "auth": "password"}
    assert client.post("/api/hosts", headers=AUTH, json={**base, "secret": "first-pw"}).status_code == 200
    assert client.put("/api/hosts/app1", headers=AUTH, json={**base, "description": "x"}).status_code == 200
    host = engine.inventory.hosts["app1"]
    assert (host.description, host.password) == ("x", "first-pw")
    # A saved password is not handed to another machine: that would be a way to read it.
    moved = client.put("/api/hosts/app1", headers=AUTH, json={**base, "address": "192.0.2.51"})
    assert moved.status_code == 422 and "again" in moved.json()["detail"]
    assert client.put("/api/hosts/app1", headers=AUTH, json={**base, "secret": "second-pw"}).status_code == 200
    assert engine.inventory.hosts["app1"].password == "second-pw"
    # Switching to the engine key drops the stored password altogether.
    assert client.put("/api/hosts/app1", headers=AUTH, json={**base, "auth": "engine_key"}).status_code == 200
    host = engine.inventory.hosts["app1"]
    assert host.password == "" and "PRIVATE KEY" in host.private_key
    assert engine.db.get_host("app1")["secret_enc"] == ""
    assert client.put("/api/hosts/app1", headers=AUTH, json=base).status_code == 422    # password auth needs a password again
    assert client.put("/api/hosts/other", headers=AUTH, json=base).status_code == 404
    assert client.delete("/api/hosts/app1", headers=AUTH).json() == {"removed": True}
    assert "app1" not in engine.inventory.hosts and engine.db.get_host("app1") is None


def test_engine_key_is_generated_once_and_kept_private(client, engine):
    first = client.get("/api/connections", headers=AUTH).json()
    assert first["public_key"].startswith("ssh-ed25519 ") and first["public_key"].endswith("syspilot-engine")
    assert first["public_key"] in first["authorize_command"] and "authorized_keys" in first["authorize_command"]
    assert client.get("/api/connections", headers=AUTH).json()["public_key"] == first["public_key"]
    stored = engine.db.get_secret("ssh_key")
    assert "PRIVATE KEY" not in str(stored) and "PRIVATE KEY" in engine.box.decrypt(stored["value_enc"])      # encrypted in the database
    assert "PRIVATE KEY" not in str(first)
    assert set(first["auth_methods"]) == {"engine_key", "password", "private_key", "key_file", "agent"}


def test_pasted_private_key_must_be_usable(client, engine):
    base = {"name": "k1", "address": "192.0.2.60", "auth": "private_key"}
    bad = client.post("/api/hosts", headers=AUTH, json={**base, "secret": "not a key"})
    assert bad.status_code == 422 and "private key" in bad.json()["detail"]
    pem = asyncssh.generate_private_key("ssh-ed25519").export_private_key("openssh").decode()
    assert client.post("/api/hosts", headers=AUTH, json={**base, "secret": pem}).status_code == 200
    assert engine.inventory.hosts["k1"].private_key.startswith("-----BEGIN OPENSSH PRIVATE KEY-----")
    assert "PRIVATE KEY" not in client.get("/api/hosts", headers=AUTH).text


@pytest.mark.parametrize("patch,needle", [
    ({"name": "bad name"}, "Name"), ({"name": "../etc"}, "Name"),
    ({"address": "-oProxyCommand=id"}, "Address"), ({"address": "host name"}, "Address"),
    ({"user": "-l root"}, "User"), ({"auth": "telnet"}, "Authentication"),
    ({"auth": "key_file"}, "key file"), ({"auth": "password"}, "password"),
])
def test_bad_host_entries_are_rejected_with_a_reason(client, patch, needle):
    reply = client.post("/api/hosts", headers=AUTH, json={"name": "ok1", "address": "192.0.2.9", **patch})
    assert reply.status_code == 422 and needle in reply.json()["detail"], reply.text


def test_file_entries_are_read_only_in_the_ui_and_names_cannot_clash(client):
    assert client.post("/api/hosts", headers=AUTH, json={"name": "node1", "address": "192.0.2.9"}).status_code == 409
    assert client.put("/api/hosts/node1", headers=AUTH, json={"name": "node1", "address": "192.0.2.9"}).status_code == 409
    assert client.delete("/api/hosts/node1", headers=AUTH).status_code == 409
    assert client.post("/api/hosts", headers=AUTH, json={"name": "u1", "address": "192.0.2.9"}).status_code == 200
    assert client.post("/api/hosts", headers=AUTH, json={"name": "u1", "address": "192.0.2.9"}).status_code == 422


def test_mcp_servers_are_added_in_the_ui_and_their_key_never_comes_back(client, engine):
    assert client.post("/api/mcp", headers=AUTH, json={"name": "metrics", "url": "ftp://x/mcp"}).status_code == 422
    assert client.post("/api/mcp", headers=AUTH, json={"name": "bad name", "url": "http://127.0.0.1:9/mcp"}).status_code == 422
    added = client.post("/api/mcp", headers=AUTH, json={"name": "metrics", "url": "http://127.0.0.1:9/mcp", "api_key": "mcp-secret-key",
                                                        "allow_tools": ["query_*"], "timeout": 5})
    assert added.status_code == 200, added.text
    assert [s["name"] for s in added.json()] == ["trento", "mlm", "prometheus", "loki", "metrics"]
    server = added.json()[-1]
    assert server["source"] == "ui" and server["has_key"] and server["allow_tools"] == ["query_*"]
    assert server["ok"] is False and server["error"]                                     # nothing listens there
    assert "mcp-secret-key" not in added.text + client.get("/api/mcp", headers=AUTH).text
    assert engine.inventory.mcp_servers["metrics"].api_key == "mcp-secret-key" and "metrics" in engine.mcp.servers

    kept = client.put("/api/mcp/metrics", headers=AUTH, json={"name": "metrics", "url": "http://127.0.0.1:9/mcp", "enabled": False})
    assert kept.status_code == 200 and kept.json()[-1]["enabled"] is False
    assert engine.inventory.mcp_servers["metrics"].api_key == "mcp-secret-key" and "metrics" not in engine.mcp.servers
    assert "metrics" not in [s["name"] for s in client.delete("/api/mcp/metrics", headers=AUTH).json()]
    assert client.delete("/api/mcp/metrics", headers=AUTH).status_code == 404


def test_the_data_directory_is_private_to_the_engine_user(tmp_path, ssh, llm, database_url):
    settings = Settings(database_url=database_url, data_dir=tmp_path / "data", inventory_path=tmp_path / "absent.yaml", builtin_skills_dir=ROOT / "skills",
                        api_token="test-token", auto_learn=False)
    (tmp_path / "data").mkdir(mode=0o775)
    build_engine(settings, executor=ssh, llm_factory=lambda: llm)
    assert (tmp_path / "data").stat().st_mode & 0o777 == 0o700
