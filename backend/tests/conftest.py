from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from engine import accounts, net  # noqa: E402
from engine.access import Principal, engine_itself  # noqa: E402
from engine.app import build_engine  # noqa: E402
from engine.config import ROOT as ENGINE_ROOT, Settings  # noqa: E402
from engine.db import Database  # noqa: E402
from engine.inventory import Host  # noqa: E402
from engine.llm import LLMResponse, ToolCall  # noqa: E402
from engine.ssh import CommandResult  # noqa: E402


OWNER = engine_itself("default")       # somebody who may do everything in the first organisation
ALICE = Principal("default", "alice", "owner")
accounts._SCRYPT.update(n=2 ** 12, p=1)       # passwords are still hashed, only faster
accounts._DUMMY_HASH = accounts.hash_password("nobody")


def test_database_url() -> str:
    """The database for tests: ENGINE_TEST_DATABASE_URL, or the one next to the engine's own that ./run.sh db makes."""
    url = os.environ.get("ENGINE_TEST_DATABASE_URL", "")
    if not url and (ENGINE_ROOT / ".env").is_file():
        for line in (ENGINE_ROOT / ".env").read_text().splitlines():
            if line.startswith("ENGINE_DATABASE_URL="):
                url = line.split("=", 1)[1].strip().rsplit("/", 1)[0] + "/syspilot_test"
    return url


test_database_url.__test__ = False


def wipe(url: str) -> None:
    """Empty the test database. Refuses any other."""
    assert url.rsplit("/", 1)[-1] == "syspilot_test"
    db = Database(url, 2)
    with db._tx() as conn:
        conn.execute("SELECT set_config('app.retention', 'on', true)")
        conn.execute("DELETE FROM orgs")
        conn.execute("DELETE FROM auth_tokens")
        conn.execute("DELETE FROM platform_settings")
    db._migrate()
    db.close()


@pytest.fixture
def database_url() -> str:
    url = test_database_url()
    if not url:
        pytest.skip("no PostgreSQL for tests: run ./run.sh db")
    wipe(url)
    net.OWN.clear()
    return url


class FakeSSH:
    """Scripted executor: records every command; `rules` maps a substring to (exit, stdout)."""

    def __init__(self):
        self.calls: list[tuple[str, str]] = []
        self.rules: list[tuple[str, int, str]] = []
        self.delay = 0.0            # seconds every command takes, for tests about concurrency and stopping

    def on(self, fragment: str, exit_status: int = 0, stdout: str = "") -> None:
        self.rules.insert(0, (fragment, exit_status, stdout))

    def commands(self, host: str | None = None) -> list[str]:
        return [c for h, c in self.calls if host is None or h == host]

    async def run(self, host: Host, command: str, timeout: int | None = None) -> CommandResult:
        self.calls.append((host.name, command))
        if self.delay:
            await asyncio.sleep(self.delay)
        for fragment, exit_status, stdout in self.rules:
            if fragment in command:
                return CommandResult(host.name, command, exit_status, stdout, "" if exit_status == 0 else "boom", 0.01)
        return CommandResult(host.name, command, 0, "", "", 0.01)

    async def close(self) -> None:
        pass


class FakeLLM:
    """Replays a list of responses; each is text, a list of (tool_name, arguments), a ready LLMResponse, or a
    function of the request."""

    def __init__(self, script: list):
        self.script = list(script)
        self.requests: list[dict] = []

    async def complete(self, system, messages, tools):
        self.requests.append({"system": system, "messages": messages, "tools": [t.name for t in tools]})
        item = self.script.pop(0) if self.script else "done"
        if callable(item):                       # a reply that depends on what the model was shown
            item = item(self.requests[-1])
        if isinstance(item, LLMResponse):
            return item
        if isinstance(item, str):
            return LLMResponse(text=item)
        calls = [ToolCall(id=f"call_{len(self.requests)}_{i}", name=name, arguments=args)
                 for i, (name, args) in enumerate(item)]
        return LLMResponse(text="", tool_calls=calls)

    async def list_models(self):
        return ["fake-1"]


INVENTORY = """
hosts:
  - {name: node1, address: 192.0.2.1, user: root, password: s3cr3t-pw, tags: [cluster, sap], os: SLES for SAP 15 SP7}
  - {name: node2, address: 192.0.2.2, user: root, password: s3cr3t-pw, tags: [cluster, sap]}
  - {name: web1, address: 192.0.2.3, user: root, password: s3cr3t-pw, tags: [linux]}
"""


@pytest.fixture
def settings(tmp_path, database_url) -> Settings:
    inv = tmp_path / "inventory.yaml"
    inv.write_text(INVENTORY)
    return Settings(data_dir=tmp_path / "data", inventory_path=inv, builtin_skills_dir=ROOT / "skills",
                    ui_dir=ENGINE_ROOT / "frontend" / "dist", api_token="test-token", auto_learn=False, database_url=database_url)


@pytest.fixture
def ssh() -> FakeSSH:
    return FakeSSH()


@pytest.fixture
def llm() -> FakeLLM:
    return FakeLLM([])


@pytest.fixture
def engine(settings, ssh, llm):
    eng = build_engine(settings, executor=ssh, llm_factory=lambda: llm)
    yield eng
    eng.platform.close()


@pytest.fixture
def outbox(engine, monkeypatch) -> list[dict]:
    """A mail server that keeps what it is given."""
    sent: list[dict] = []
    engine.platform.mailer.save("mail.example.com", 587, "starttls", "", "syspilot@example.com", None)

    async def send(to, subject, text, body_html=""):
        sent.append({"to": to, "subject": subject, "text": text, "html": body_html})

    monkeypatch.setattr(engine.platform.mailer, "send", send)
    return sent


class Person:
    """Somebody with a browser: an account, its access token and the refresh cookie."""

    def __init__(self, app_client, engine, name: str, role: str, org_id: str = "default", platform_admin: bool = False):
        self.password = "correct horse battery"
        self.user = engine.accounts.create(f"{name}@example.com", name, self.password, role=role, org_id=org_id, verified=True, platform_admin=platform_admin)
        access, self.refresh = engine.accounts.start_session(engine.platform.db.get_user(self.user["id"]))
        self.headers = {"Authorization": f"Bearer {access['token']}"}
        self._client = app_client

    def __call__(self, method: str, path: str, body=None, **headers):
        return self._client.request(method, path, json=body, headers={**self.headers, **headers})


@pytest.fixture
def client(engine):
    from fastapi.testclient import TestClient

    from engine.app import create_app
    with TestClient(create_app(engine)) as c:
        yield c


@pytest.fixture
def person(client, engine):
    return lambda name, role="operator", **kw: Person(client, engine, name, role, **kw)
