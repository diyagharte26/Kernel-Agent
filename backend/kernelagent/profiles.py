"""Role profiles: give the agent a job and it acts in it.

A profile is a ``PROFILE.md``-style file, the way a skill is a ``SKILL.md``: YAML frontmatter, then the role's own
instructions in Markdown. Assign one to a chat (or a scheduled task) and the agent takes on that role for the whole
conversation:

* its **instructions** become part of the system prompt (who it is, what it must deliver, how it works);
* the **runbooks** it lists are loaded first, before the agent does anything else;
* its **tool limits are enforced by KernelAgent, not by the model**: a read-only profile cannot propose a change
  even if the model tries, and ``deny_tools`` removes tools (MCP ones too, with ``*`` patterns) from the turn;
* its **starters** are offered as first questions in the UI and the CLI.

Built-in profiles ship in ``profiles/``. Your own live in ``<data dir>/profiles/`` and win on name clashes, so you
can copy a built-in one and change it. Example::

    ---
    name: rca-investigator
    title: RCA Investigator
    description: Finds the root cause of an incident on a cluster, host or service and writes the RCA report.
    read_only: true
    skills: [rca-report, pacemaker-cluster-triage]
    starters:
      - Why did the HANA cluster fail over last night?
    ---
    You are the incident investigator for this fleet. ...
"""
from __future__ import annotations

import fnmatch
import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

_FRONT = re.compile(r"\A---\s*\n(.*?)\n---\s*\n(.*)\Z", re.S)
_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
MAX_PROFILE_CHARS = 16_000
# What a read-only profile may not do: change a machine or what manages it, or ask to log in to a new one.
CHANGES = ("propose_remediation", "propose_action", "request_host_access")


class ProfileError(ValueError):
    pass


@dataclass
class Profile:
    name: str
    title: str
    description: str
    instructions: str
    skills: list[str] = field(default_factory=list)
    deny_tools: list[str] = field(default_factory=list)
    read_only: bool = False
    starters: list[str] = field(default_factory=list)
    icon: str = ""
    source: str = "builtin"          # builtin | user
    path: str = ""
    text: str = ""                   # the whole file, for editing

    def denies(self, tool: str) -> bool:
        if self.read_only and tool in CHANGES:
            return True
        return any(fnmatch.fnmatchcase(tool, pattern) for pattern in self.deny_tools)

    def summary(self) -> dict:
        return {"name": self.name, "title": self.title, "description": self.description, "skills": self.skills,
                "deny_tools": self.deny_tools, "read_only": self.read_only, "starters": self.starters, "icon": self.icon,
                "source": self.source}

    def prompt(self, known_skills: set[str]) -> str:
        """The section of the system prompt that makes the agent take on this role."""
        parts = [f"# Your role: {self.title}\nFor this whole conversation you act as **{self.title}**. {self.description}",
                 self.instructions.strip()]
        listed = [s for s in self.skills if s in known_skills]
        if listed:
            parts.append("Before you start on the first request, load these runbooks with skill_view, in this order: "
                         + ", ".join(listed) + ". Follow them where they apply.")
        if self.read_only:
            parts.append("This role is read-only: you investigate, explain and report. You cannot propose changes to any "
                         "machine; when a fix is needed, describe it as a recommendation in your answer or report.")
        return "\n\n".join(p for p in parts if p)


def _strings(value, what: str) -> list[str]:
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, (str, int, float)) for v in value):
        raise ProfileError(f"'{what}' must be a list of strings")
    return [str(v).strip() for v in value if str(v).strip()]


def parse_profile(text: str, source: str = "builtin", path: str = "") -> Profile:
    if len(text) > MAX_PROFILE_CHARS:
        raise ProfileError(f"A profile is at most {MAX_PROFILE_CHARS} characters")
    match = _FRONT.match(text.lstrip("﻿"))
    if not match:
        raise ProfileError("A profile must start with a YAML frontmatter block delimited by --- lines")
    try:
        meta = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError as exc:
        raise ProfileError(f"Invalid frontmatter YAML: {exc}") from exc
    if not isinstance(meta, dict):
        raise ProfileError("The frontmatter must be a YAML mapping")
    name = str(meta.get("name", "")).strip()
    if not _NAME.match(name):
        raise ProfileError("'name' must be lowercase letters, digits and dashes (2-63 characters)")
    description = " ".join(str(meta.get("description", "")).split())
    if len(description) < 10:
        raise ProfileError("'description' must say what this role does (10+ characters)")
    instructions = match.group(2).strip()
    if len(instructions) < 20:
        raise ProfileError("Write the role's instructions below the frontmatter (20+ characters)")
    return Profile(
        name=name, title=" ".join(str(meta.get("title") or name.replace("-", " ").title()).split())[:80],
        description=description[:400], instructions=instructions, skills=_strings(meta.get("skills"), "skills"),
        deny_tools=_strings(meta.get("deny_tools"), "deny_tools"), read_only=bool(meta.get("read_only", False)),
        starters=_strings(meta.get("starters"), "starters")[:6], icon=str(meta.get("icon") or "")[:30],
        source=source, path=path, text=text,
    )


TEMPLATE = """---
name: {name}
title: My Role
description: One sentence on what this role is for and what it delivers.
read_only: true                 # true: investigate and report only, never propose a change
skills: [service-triage]        # runbooks loaded first, by name
deny_tools: []                  # extra tools to take away, e.g. [ssh_run, "mcp_trento_*"]
starters:
  - A first question this role is good at
---
You are ... (who the agent is in this role)

## What you deliver
- ...

## How you work
1. ...
"""


def template(name: str = "my-role") -> str:
    return TEMPLATE.replace("{name}", name)


class ProfileLibrary:
    def __init__(self, builtin_dir: Path, user_dir: Path):
        self.builtin_dir, self.user_dir = builtin_dir, user_dir
        self.profiles: dict[str, Profile] = {}
        self.errors: dict[str, str] = {}
        self.reload()

    def reload(self) -> None:
        self.profiles, self.errors = {}, {}
        for source, folder in (("builtin", self.builtin_dir), ("user", self.user_dir)):
            if not folder.is_dir():
                continue
            for path in sorted(folder.glob("*.md")):
                try:
                    profile = parse_profile(path.read_text(encoding="utf-8"), source, str(path))
                except (OSError, UnicodeDecodeError, ProfileError) as exc:
                    self.errors[path.name] = str(exc)
                    continue
                self.profiles[profile.name] = profile      # a user profile replaces a built-in one of the same name

    def get(self, name: str) -> Profile | None:
        return self.profiles.get(name) if name else None

    def require(self, name: str) -> Profile | None:
        """The profile of that name, None for '', or an error that says which ones exist."""
        if not name:
            return None
        profile = self.get(name)
        if profile is None:
            raise ProfileError(f"There is no profile called {name[:60]}. Known: {', '.join(sorted(self.profiles)) or 'none'}")
        return profile

    def builtin(self, name: str) -> bool:
        return (self.builtin_dir / f"{name}.md").is_file()

    def save(self, text: str) -> Profile:
        profile = parse_profile(text, "user")
        self.user_dir.mkdir(parents=True, exist_ok=True)
        path = self.user_dir / f"{profile.name}.md"
        path.write_text(text.rstrip() + "\n", encoding="utf-8")
        self.reload()
        return self.profiles[profile.name]

    def delete(self, name: str) -> bool:
        """Remove your own profile. A built-in one of the same name comes back; a built-in one cannot be removed."""
        path = self.user_dir / f"{name}.md"
        if not _NAME.match(name) or not path.is_file():
            if self.builtin(name):
                raise ProfileError(f"{name} is built in and cannot be removed. Save a profile with the same name to change it")
            return False
        path.unlink()
        self.reload()
        return True
