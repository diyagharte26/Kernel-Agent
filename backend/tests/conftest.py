from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kernelagent import net  # noqa: E402
from kernelagent.access import Principal, engine_itself  # noqa: E402
from kernelagent.app import build_engine  # noqa: E402
from kernelagent.config import ROOT as ENGINE_ROOT, Settings  # noqa: E402
from kernelagent.inventory import Host  # noqa: E402
from kernelagent.llm import LLMResponse, ToolCall  # noqa: E402
from kernelagent.ssh import CommandResult  # noqa: E402


OWNER = engine_itself()                 # KernelAgent's own background work
ALICE = Principal("alice")


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    """No test reads or writes the real ~/.kernelagent."""
    monkeypatch.setenv("KERNELAGENT_HOME", str(tmp_path / "home"))
    net.OWN.clear()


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
def settings(tmp_path) -> Settings:
    inv = tmp_path / "inventory.yaml"
    inv.write_text(INVENTORY)
    return Settings(data_dir=tmp_path / "data", inventory_path=inv, allowed_hosts=("testserver",), builtin_skills_dir=ROOT / "skills",
                    builtin_profiles_dir=ROOT / "profiles", ui_dir=ENGINE_ROOT / "frontend" / "dist", api_token="test-token",
                    auto_learn=False)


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
    eng.close()


@pytest.fixture
def outbox(engine, monkeypatch) -> list[dict]:
    """A mail server that keeps what it is given."""
    sent: list[dict] = []
    engine.mailer.save("mail.example.com", 587, "starttls", "", "kernelagent@example.com", None)

    async def send(to, subject, text, body_html=""):
        sent.append({"to": to, "subject": subject, "text": text, "html": body_html})

    monkeypatch.setattr(engine.mailer, "send", send)
    return sent



@pytest.fixture
def client(engine):
    from fastapi.testclient import TestClient

    from kernelagent.app import create_app
    with TestClient(create_app(engine)) as c:
        yield c

