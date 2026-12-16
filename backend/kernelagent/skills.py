"""Skills: Hermes-style SKILL.md runbooks with YAML frontmatter.

Only each skill's name and description are placed in the system prompt; the agent loads a full
runbook with the `skill_view` tool when a task calls for it (progressive disclosure).
Built-in skills ship in ``skills/``; operator-authored skills live in ``data/skills/`` and win on name clashes.
Skills the agent writes itself from experience live in ``data/skills-learned/``. They can never replace a
built-in runbook, and their diagnostic commands must pass the same read-only policy as ``ssh_run``.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import yaml

_FRONT = re.compile(r"\A---\s*\n(.*?)\n---\s*\n(.*)\Z", re.S)
_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
_PLACEHOLDER = re.compile(r"\{[A-Za-z_|]+\}")
MAX_SKILL_CHARS = 24_000
REMOVABLE = ("user", "learned")


@dataclass
class Skill:
    name: str
    description: str
    body: str
    category: str = "general"
    tags: list[str] = field(default_factory=list)
    version: str = "1.0.0"
    source: str = "builtin"
    path: str = ""

    def summary(self) -> dict:
        return {"name": self.name, "description": self.description, "category": self.category,
                "tags": self.tags, "version": self.version, "source": self.source}


class SkillError(ValueError):
    pass


def parse_skill(text: str, source: str = "builtin", path: str = "") -> Skill:
    match = _FRONT.match(text.lstrip("﻿"))
    if not match:
        raise SkillError("SKILL.md must start with a YAML frontmatter block delimited by --- lines")
    try:
        meta = yaml.safe_load(match.group(1)) or {}
    except yaml.YAMLError as exc:
        raise SkillError(f"Invalid frontmatter YAML: {exc}") from exc
    name, description = str(meta.get("name", "")), str(meta.get("description", "")).strip()
    if not _NAME.match(name):
        raise SkillError("frontmatter 'name' must be lowercase letters, digits and dashes (2-63 chars)")
    if len(description) < 20:
        raise SkillError("frontmatter 'description' must say when to use the skill (20+ characters)")
    extra = meta.get("metadata") or {}
    ours = extra.get("kernelagent") or extra.get("syspilot") or {}      # syspilot: the name of earlier versions
    return Skill(
        name=name, description=description, body=match.group(2).strip(),
        category=str(ours.get("category", "general")), tags=[str(t) for t in ours.get("tags") or []],
        version=str(meta.get("version", "1.0.0")), source=source, path=path,
    )


def diagnose_commands(body: str) -> list[str]:
    """Every command line inside a ```bash block of the '## Diagnose' section."""
    match = re.search(r"^## Diagnose\n(.*?)(?=^## |\Z)", body, re.S | re.M)
    if not match:
        return []
    lines = [line.strip() for block in re.findall(r"```bash\n(.*?)```", match.group(1), re.S) for line in block.splitlines()]
    return [line for line in lines if line and not line.startswith("#")]


def concrete(command: str) -> str:
    """A runbook command with its {placeholders} filled in, as the policy would see it at run time."""
    return _PLACEHOLDER.sub("x1", command)


TEMPLATE = """---
name: {name}
description: When the agent should use this runbook, in one or two sentences. It is all the agent sees until it loads the skill.
metadata:
  kernelagent:
    category: linux
    tags: []
---
# {title}

## When to use
The symptom or request this runbook is for, and when another runbook fits better.

## Diagnose
Read-only checks, one command per line. The agent runs these on its own, so each must pass the read-only policy.
Curly braces mark values the agent fills in.

```bash
systemctl status {{service}} --no-pager
journalctl -u {{service}} -n 50 --no-pager
```

## Interpret
What the output means: which lines matter, what is normal, what points to which cause.

## Remediate
Changes belong here as steps for a remediation plan. Each needs the command, a command that verifies it,
and a command that undoes it. Nothing here runs without approval.

1. Restart the service: `systemctl restart {{service}}`
   verify: `systemctl is-active {{service}}`
   undo: none needed

## Verify
How to confirm the problem is gone.
"""


def template(name: str = "my-runbook") -> str:
    """A starting SKILL.md, shared by the web UI and the CLI."""
    name = name.strip().lower()
    if not _NAME.match(name):
        raise SkillError("a skill name is lowercase letters, digits and dashes (2-63 chars)")
    return TEMPLATE.format(name=name, title=name.replace("-", " ").capitalize())


def review(skill: Skill, is_read_only: Callable[[str], str | None]) -> list[str]:
    """What an operator should know before relying on a skill they wrote. Advice, never a refusal."""
    if "## Diagnose" not in skill.body:
        return ["There is no '## Diagnose' section, so the agent gets no read-only checks from this skill."]
    notes = []
    for command in diagnose_commands(skill.body):
        reason = is_read_only(concrete(command))
        if reason:
            notes.append(f"The agent cannot run this Diagnose command on its own ({reason}): {command}")
    return notes


class SkillLibrary:
    def __init__(self, builtin_dir: Path, user_dir: Path, learned_dir: Path | None = None):
        self.builtin_dir, self.user_dir, self.learned_dir = builtin_dir, user_dir, learned_dir
        self.skills: dict[str, Skill] = {}
        self.errors: dict[str, str] = {}
        self.reload()

    def reload(self) -> None:
        self.skills, self.errors = {}, {}
        for source, root in (("builtin", self.builtin_dir), ("learned", self.learned_dir), ("user", self.user_dir)):
            if root is None or not root.is_dir():
                continue
            for file in sorted(root.rglob("SKILL.md")):
                try:
                    skill = parse_skill(file.read_text(encoding="utf-8"), source, str(file))
                except (SkillError, OSError) as exc:
                    self.errors[str(file)] = str(exc)
                    continue
                self.skills[skill.name] = skill

    def get(self, name: str) -> Skill | None:
        return self.skills.get(name.strip().lower())

    def index(self) -> str:
        """The compact listing injected into the system prompt."""
        by_cat: dict[str, list[Skill]] = {}
        for s in self.skills.values():
            by_cat.setdefault(s.category, []).append(s)
        lines = []
        for cat in sorted(by_cat):
            lines.append(f"[{cat}]")
            lines += [f"- {s.name}{' (learned here)' if s.source == 'learned' else ''}: {s.description}"
                      for s in sorted(by_cat[cat], key=lambda s: s.name)]
        return "\n".join(lines) or "(no skills installed)"

    def save_user_skill(self, text: str) -> Skill:
        if len(text) > MAX_SKILL_CHARS:
            raise SkillError(f"a skill is limited to {MAX_SKILL_CHARS} characters")
        return self._save(self.user_dir, text, "user")

    def text(self, skill: Skill) -> str:
        """The SKILL.md file as stored, frontmatter included."""
        try:
            return Path(skill.path).read_text(encoding="utf-8")
        except OSError:
            return skill.body

    def save_learned_skill(self, text: str, is_read_only: Callable[[str], str | None]) -> Skill:
        """Store a skill the agent wrote. `is_read_only` returns a reason when a command is not read-only."""
        if self.learned_dir is None:
            raise SkillError("learned skills are not enabled")
        if len(text) > MAX_SKILL_CHARS:
            raise SkillError(f"a skill is limited to {MAX_SKILL_CHARS} characters")
        skill = parse_skill(text, "learned")
        existing = self.skills.get(skill.name)
        if existing and existing.source != "learned":
            raise SkillError(f"'{skill.name}' is a {existing.source} skill and cannot be replaced; "
                             f"save site-specific additions under another name, e.g. {skill.name}-notes")
        if "## Diagnose" not in skill.body:
            raise SkillError("a skill needs a '## Diagnose' section with the read-only checks, in ```bash blocks")
        for command in diagnose_commands(skill.body):
            reason = is_read_only(concrete(command))
            if reason:
                raise SkillError(f"Diagnose command is not read-only ({reason}): {command}. Commands that change "
                                 "state belong in a '## Remediate' section as steps for propose_remediation.")
        return self._save(self.learned_dir, text, "learned")

    def _save(self, root: Path, text: str, source: str) -> Skill:
        skill = parse_skill(text, source)
        folder = root / skill.name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "SKILL.md").write_text(text, encoding="utf-8")
        self.reload()
        return self.skills[skill.name]

    def delete_skill(self, name: str) -> bool:
        skill = self.skills.get(name)
        if not skill or skill.source not in REMOVABLE:
            return False
        file = Path(skill.path)
        file.unlink(missing_ok=True)
        try:
            file.parent.rmdir()
        except OSError:
            pass
        self.reload()
        return True
