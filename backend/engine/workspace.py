"""How the engine is put together.

:class:`Platform` is what the installation has once: the database, the encryption key, accounts, mail, the
documentation index and the scheduler. :class:`Engine` is the workspace of one organisation: its own view of the
database, inventory, SSH connections, MCP servers, skills and agent. Nothing in a workspace holds a reference to
another one, and each is created when its organisation first needs it.
"""
from __future__ import annotations

import asyncio
import contextlib
import os
import threading
from dataclasses import dataclass, field
from typing import Callable

from . import net
from .access import Principal, engine_itself
from .accounts import Accounts
from .agent import Agent
from .config import Settings, load_settings
from .connections import Connections
from .crypto import SecretBox, resolve_api_token
from .db import DEFAULT_ORG, Database, OrgDatabase
from .inventory import Inventory
from .kb import KnowledgeBase
from .learning import RECORDED_EVENTS, IncidentMemory, Learner
from .limits import RateLimiter
from .llm import ChainClient, Link, LLMClient, LLMError, build_client
from .mcp_client import McpBridge
from .memory import Memory
from .notify import Mailer, Notifier
from .remediation import RemediationService, summarize
from .scheduler import Scheduler
from .skills import SkillLibrary
from .ssh import Executor, SSHExecutor
from .tools import Toolbox, Turn

REVIEWED = ("applied", "failed", "rolled_back", "rollback_failed")


@dataclass
class Engine:
    platform: Platform
    org_id: str
    private: bool                 # may connect to private addresses
    settings: Settings
    db: OrgDatabase
    box: SecretBox
    inventory: Inventory
    ssh: Executor
    kb: KnowledgeBase
    skills: SkillLibrary
    mcp: McpBridge
    remediation: RemediationService
    toolbox: Toolbox
    agent: Agent
    incidents: IncidentMemory
    learner: Learner
    connections: Connections
    memory: Memory
    notifier: Notifier

    @property
    def api_token(self) -> str:
        return self.platform.api_token

    @property
    def accounts(self) -> Accounts:
        return self.platform.accounts

    async def resync(self, mcp_changed: bool = False) -> None:
        """Read the connections again after one was added, changed or removed."""
        self.connections.load_into(self.inventory)
        if mcp_changed:
            self.mcp.servers = {n: s for n, s in self.inventory.mcp_servers.items() if s.enabled}
            await self.mcp.refresh()

    async def close(self) -> None:
        await self.remediation.drain()
        await self.learner.drain(timeout=5.0)
        await self.ssh.close()


@dataclass
class Platform:
    settings: Settings
    db: Database
    box: SecretBox
    api_token: str
    kb: KnowledgeBase
    mailer: Mailer
    accounts: Accounts
    executor: Executor | None = None
    llm_factory: Callable[[], LLMClient] | None = None
    limits: RateLimiter = field(default_factory=RateLimiter)
    scheduler: Scheduler = field(init=False)
    _workspaces: dict[str, Engine] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def __post_init__(self) -> None:
        self.scheduler = Scheduler(self)

    def workspace(self, org_id: str) -> Engine:
        with self._lock:
            if org_id not in self._workspaces:
                self._workspaces[org_id] = build_workspace(self, org_id)
            return self._workspaces[org_id]

    def open_workspaces(self) -> list[Engine]:
        with self._lock:
            return list(self._workspaces.values())

    async def drop_workspace(self, org_id: str) -> None:
        """Let go of a workspace whose organisation was changed or removed; the next request builds it anew."""
        with self._lock:
            workspace = self._workspaces.pop(org_id, None)
        if workspace is not None:
            await workspace.close()

    def close(self) -> None:
        self.db.close()
        self.kb.close()


def build_platform(settings: Settings | None = None, executor: Executor | None = None,
                   llm_factory: Callable[[], LLMClient] | None = None) -> Platform:
    """`executor` and `llm_factory` replace SSH and the configured models, for tests."""
    settings = settings or load_settings()
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):          # encryption key, engine token and skills live here
        os.chmod(settings.data_dir, 0o700)
    db = Database(settings.database_url)
    net.OWN.update(own_services(settings))
    box = SecretBox(settings.data_dir, settings.secret_key)
    mailer = Mailer(db, box)
    return Platform(settings, db, box, resolve_api_token(settings.data_dir, settings.api_token), KnowledgeBase(settings.kb_path),
                    mailer, Accounts(settings, db, box, mailer), executor, llm_factory)


def own_services(settings: Settings) -> set[tuple[str, int]]:
    """The engine and its database, which no address that a person enters may point at."""
    from psycopg.conninfo import conninfo_to_dict
    info = conninfo_to_dict(settings.database_url)
    own = {(settings.host, settings.port), ("127.0.0.1", settings.port)}
    for host in str(info.get("host") or "127.0.0.1").split(","):
        port = int(str(info.get("port") or 5432).split(",")[0])
        own.add(("127.0.0.1" if host in ("localhost", "") or host.startswith("/") else host, port))
    return own


def build_workspace(platform: Platform, org_id: str) -> Engine:
    org = platform.db.get_org(org_id)
    if org is None:
        raise LookupError("No such organisation")
    settings, box, private = platform.settings.for_org(org_id), platform.box, org["private_network"]
    for folder in (settings.data_dir, settings.user_skills_dir, settings.learned_skills_dir):
        folder.mkdir(parents=True, exist_ok=True)
    db = platform.db.org(org_id)
    connections = Connections(settings, db, box)
    inventory = connections.load_into(Inventory())
    ssh = platform.executor or SSHExecutor(settings, private)
    skills = SkillLibrary(settings.builtin_skills_dir, settings.user_skills_dir, settings.learned_skills_dir)
    incidents = IncidentMemory(db, inventory)
    mcp = McpBridge(inventory.mcp_servers, private)
    memory, notifier = Memory(db), Notifier(db, box, platform.mailer)

    def models() -> LLMClient:
        chain = db.provider_chain()
        if not chain:
            raise LLMError("No model is connected yet. Add one under Settings → Model providers, or with ./syspilot model add")
        return ChainClient([Link(p["name"], lambda p=p: build_client(p, box, private), p["context_tokens"]) for p in chain])

    async def on_finished(approval: dict, event: str) -> None:
        # The engine writes the incident down itself, so the record never depends on a model call succeeding.
        incident = incidents.from_remediation(approval) if event in RECORDED_EVENTS else None
        session_id = approval.get("session_id")
        if session_id:
            await agent.append_event(session_id, summarize(approval))
        if incident and event in REVIEWED:
            context = db.get_messages(session_id)[-60:] if session_id and db.get_session(session_id) else []
            learner.schedule(session_id, context or [{"role": "event", "content": summarize(approval)}], engine_itself(org_id), incident)

    async def on_proposed(approval: dict) -> None:
        await notifier.plan_waiting(approval, f"{platform.accounts.public_url()}/#plan={approval['id']}")

    def review_context() -> str:
        return ("# Skills that already exist\n" + skills.index()
                + "\n\n# Environment notes already saved\n" + (memory.read().strip() or "(none)"))

    llm = platform.llm_factory or models
    remediation = RemediationService(settings, db, inventory, ssh, on_finished, on_proposed)
    toolbox = Toolbox(settings, db, inventory, ssh, platform.kb, skills, remediation, mcp, incidents, memory,
                      lambda: connections.missing_mcp(inventory))
    agent = Agent(settings, db, inventory, skills, platform.kb, toolbox, llm, incidents)

    async def announce(session_id: str, text: str) -> None:
        await agent.append_event(session_id, text, kind="learned")

    async def call_for_review(name: str, args: dict, session_id: str | None, who: Principal) -> tuple[str, dict]:
        return await toolbox.call(name, args, Turn(who, session_id))

    learner = Learner(db, incidents, llm, lambda who: toolbox.specs(Turn(who)), call_for_review, review_context, announce,
                      enabled=settings.auto_learn)
    agent.learner = learner
    return Engine(platform, org_id, private, settings, db, box, inventory, ssh, platform.kb, skills, mcp, remediation, toolbox, agent,
                  incidents, learner, connections, memory, notifier)


def build_engine(settings: Settings | None = None, executor: Executor | None = None,
                 llm_factory: Callable[[], LLMClient] | None = None) -> Engine:
    """The workspace of the first organisation, with the platform behind it as `.platform`."""
    return build_platform(settings, executor, llm_factory).workspace(DEFAULT_ORG)


async def discover(workspace: Engine) -> None:
    try:
        await workspace.mcp.refresh()
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - an MCP server that misbehaves must not stop the engine
        print(f"[engine] MCP discovery failed: {exc}", flush=True)
