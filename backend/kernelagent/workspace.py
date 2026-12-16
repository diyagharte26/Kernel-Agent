"""How KernelAgent is put together: one :class:`Engine` holds the database, the encryption key, the inventory,
SSH, the MCP servers, skills, role profiles, the agent and the scheduler."""
from __future__ import annotations

import asyncio
import contextlib
import os
from dataclasses import dataclass, field
from typing import Callable

from . import net
from .access import Principal, engine_itself
from .agent import Agent
from .config import Settings, load_settings
from .connections import Connections
from .crypto import SecretBox, resolve_api_token
from .db import Database
from .inventory import Inventory
from .kb import KnowledgeBase
from .learning import RECORDED_EVENTS, IncidentMemory, Learner
from .limits import RateLimiter
from .llm import ChainClient, Link, LLMClient, LLMError, build_client
from .actions import ActionRunner
from .mcp_client import McpBridge
from .memory import Memory
from .mlm import MlmApi
from .notify import Mailer, Notifier
from .profiles import ProfileLibrary
from .remediation import RemediationService, summarize
from .scheduler import Scheduler
from .skills import SkillLibrary
from .ssh import Executor, SSHExecutor
from .tools import Toolbox, Turn

REVIEWED = ("applied", "failed", "rolled_back", "rollback_failed")
PRIVATE = True        # a local tool connects to the machines of your own network


@dataclass
class Engine:
    settings: Settings
    db: Database
    box: SecretBox
    api_token: str
    kb: KnowledgeBase
    mailer: Mailer
    inventory: Inventory
    ssh: Executor
    skills: SkillLibrary
    profiles: ProfileLibrary
    mcp: McpBridge
    remediation: RemediationService
    toolbox: Toolbox
    agent: Agent
    incidents: IncidentMemory
    learner: Learner
    connections: Connections
    memory: Memory
    notifier: Notifier
    mlm: MlmApi | None = None
    limits: RateLimiter = field(default_factory=RateLimiter)
    scheduler: Scheduler = field(init=False)
    private: bool = PRIVATE

    def __post_init__(self) -> None:
        self.scheduler = Scheduler(self)

    async def resync(self, mcp_changed: bool = False) -> None:
        """Read the connections again after one was added, changed or removed."""
        self.connections.load_into(self.inventory)
        if mcp_changed:
            self.mcp.servers = {n: s for n, s in self.inventory.mcp_servers.items() if s.enabled}
            await self.mcp.refresh()

    async def shutdown(self) -> None:
        await self.remediation.drain()
        await self.learner.drain(timeout=5.0)
        await self.ssh.close()

    def close(self) -> None:
        self.db.close()
        self.kb.close()


def build_engine(settings: Settings | None = None, executor: Executor | None = None,
                 llm_factory: Callable[[], LLMClient] | None = None) -> Engine:
    """`executor` and `llm_factory` replace SSH and the configured models, for tests."""
    settings = settings or load_settings()
    for folder in (settings.data_dir, settings.user_skills_dir, settings.learned_skills_dir, settings.user_profiles_dir):
        folder.mkdir(parents=True, exist_ok=True)
    with contextlib.suppress(OSError):          # encryption key, local token and skills live here
        os.chmod(settings.data_dir, 0o700)
    db = Database(settings.db_path)
    net.OWN.update({(settings.host, settings.port), ("127.0.0.1", settings.port)})
    box = SecretBox(settings.data_dir, settings.secret_key)
    mailer = Mailer(db, box)
    kb = KnowledgeBase(settings.kb_path)
    connections = Connections(settings, db, box)
    inventory = connections.load_into(Inventory())
    ssh = executor or SSHExecutor(settings, PRIVATE)
    skills = SkillLibrary(settings.builtin_skills_dir, settings.user_skills_dir, settings.learned_skills_dir)
    profiles = ProfileLibrary(settings.builtin_profiles_dir, settings.user_profiles_dir)
    incidents = IncidentMemory(db, inventory)
    mcp = McpBridge(inventory.mcp_servers, PRIVATE)
    mlm = MlmApi(db, box, PRIVATE)
    memory, notifier = Memory(db), Notifier(db, box, mailer)

    def models() -> LLMClient:
        chain = db.provider_chain()
        if not chain:
            raise LLMError("No model is connected yet. Add one under Settings → Models, or with: kernelagent model add")
        return ChainClient([Link(p["name"], lambda p=p: build_client(p, box, PRIVATE), p["context_tokens"]) for p in chain])

    async def on_finished(approval: dict, event: str) -> None:
        # KernelAgent writes the incident down itself, so the record never depends on a model call succeeding.
        incident = incidents.from_remediation(approval) if event in RECORDED_EVENTS else None
        session_id = approval.get("session_id")
        if session_id:
            await agent.append_event(session_id, summarize(approval))
        if incident and event in REVIEWED:
            context = db.get_messages(session_id)[-60:] if session_id and db.get_session(session_id) else []
            learner.schedule(session_id, context or [{"role": "event", "content": summarize(approval)}], engine_itself(), incident)

    async def on_proposed(approval: dict) -> None:
        await notifier.plan_waiting(approval, f"{settings.base_url}/#plan={approval['id']}")

    def review_context() -> str:
        return ("# Skills that already exist\n" + skills.index()
                + "\n\n# Environment notes already saved\n" + (memory.read().strip() or "(none)"))

    llm = llm_factory or models
    remediation = RemediationService(settings, db, inventory, ssh, on_finished, on_proposed, ActionRunner(db, mlm, mcp))
    toolbox = Toolbox(settings, db, inventory, ssh, kb, skills, remediation, mcp, incidents, memory,
                      lambda: connections.missing_mcp(inventory), mlm)
    agent = Agent(settings, db, inventory, skills, kb, toolbox, llm, incidents, profiles)

    async def announce(session_id: str, text: str) -> None:
        await agent.append_event(session_id, text, kind="learned")

    async def call_for_review(name: str, args: dict, session_id: str | None, who: Principal) -> tuple[str, dict]:
        return await toolbox.call(name, args, Turn(who, session_id))

    learner = Learner(db, incidents, llm, lambda who: toolbox.specs(Turn(who)), call_for_review, review_context, announce,
                      enabled=settings.auto_learn)
    agent.learner = learner
    return Engine(settings, db, box, resolve_api_token(settings.data_dir, settings.api_token), kb, mailer, inventory, ssh,
                  skills, profiles, mcp, remediation, toolbox, agent, incidents, learner, connections, memory, notifier, mlm)


async def discover(engine: Engine) -> None:
    try:
        await engine.mcp.refresh()
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # noqa: BLE001 - an MCP server that misbehaves must not stop KernelAgent
        print(f"[kernelagent] MCP discovery failed: {exc}", flush=True)
