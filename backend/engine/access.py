"""Who may do what. Every check is made here or against this table, in the backend, for people and for the agent.

A role is a level; a permission names the lowest level that has it. The agent never has rights of its own: a chat
turn runs with those of the person who sent the message and a scheduled task with those of its owner, looked up
when it runs. Nothing a model writes is read as a decision about access.
"""
from __future__ import annotations

from dataclasses import dataclass

from .schema import ROLES

PERMISSIONS = {
    "read": "viewer",                # status, hosts, plans, incidents, runs
    "chat": "operator",              # talk to the agent, which runs read-only diagnostics
    "plan.propose": "operator",
    "plan.decide": "operator",       # approve, reject or roll back a plan of low or medium risk
    "plan.decide_high": "admin",     # ... of high risk
    "memory.write": "operator",      # let the agent keep a note
    "schedules": "operator",         # tasks of their own
    "schedules.all": "admin",
    "knowledge": "admin",            # skills, notes and incident records everybody's agent reads
    "connections": "admin",          # hosts and MCP servers
    "providers": "admin",
    "channels": "admin",
    "members": "admin",
    "audit": "admin",
    "org": "owner",
}

# What a tool call needs. A tool that is not listed needs "chat", like the conversation it is part of.
TOOLS = {"propose_remediation": "plan.propose", "memory_save": "memory.write", "incident_save": "memory.write",
         "skill_save": "knowledge"}


def level(role: str) -> int:
    return ROLES.index(role) if role in ROLES else -1


def allows(role: str, permission: str) -> bool:
    return level(role) >= level(PERMISSIONS[permission])


@dataclass(frozen=True)
class Principal:
    """Who a request or a run acts for."""
    org_id: str
    name: str                        # as it appears in the audit log
    role: str
    user_id: str | None = None       # None for the engine token and for the engine itself
    platform_admin: bool = False
    session_id: str = ""

    def can(self, permission: str) -> bool:
        return allows(self.role, permission)

    def may_use(self, tool: str) -> bool:
        return self.can(TOOLS.get(tool, "chat"))

    def may_manage(self, user: dict) -> bool:
        """Whether this person may change another account. Nobody reaches above their own level, and accounts that
        run the installation are left to people who do."""
        return (self.can("members") and level(user["role"]) <= level(self.role)
                and (self.platform_admin or not user["platform_admin"]))


def engine_itself(org_id: str) -> Principal:
    """The engine's own background work (learning from finished work). It is offered a fixed set of tools."""
    return Principal(org_id, "engine", "owner")
