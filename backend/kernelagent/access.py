"""Who an action is recorded for.

KernelAgent is a single-user tool: whoever holds the local token is its operator, and there are no roles. What
limits the agent is not who asks but what it is allowed to do: the read-only policy for its own commands, the
approval every change waits for, and the tool limits of the role profile a chat runs under (see ``profiles.py``).
Nothing a model writes is read as a decision about access.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Principal:
    """Who a request or a run acts for, as it appears in the audit log."""
    name: str = "you"


def engine_itself() -> Principal:
    """KernelAgent's own background work (learning from finished work, scheduled runs)."""
    return Principal("kernelagent")
