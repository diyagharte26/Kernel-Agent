"""Curated memory: short notes that every later chat starts with.

Two texts, both small on purpose, because they are part of each request: facts about the environment, and how you
want to be worked with. When one is full
nothing is dropped behind the model's back: it gets the current notes back and has to merge or remove some itself,
in the same call in which it adds the new one.
"""
from __future__ import annotations

import time

from .db import Database
from .guard import suspicious, visible
from .policy import redact

LIMITS = {"environment": 3000, "user": 1500}
MEMORY_LIMIT = LIMITS["environment"]
MAX_NOTE = 400


class MemoryRefused(ValueError):
    """A change that was refused; the message tells the model how to go on."""


class Memory:
    def __init__(self, db: Database):
        self.db = db

    def read(self, target: str = "environment") -> str:
        return self.db.get_memory("user" if target == "user" else "environment")

    def write(self, body: str, target: str = "environment") -> None:
        """Replace a text as a whole, as a person does in the settings."""
        body = redact(visible(body)).strip()
        if len(body) > LIMITS[target]:
            raise MemoryRefused(f"These notes are limited to {LIMITS[target]} characters")
        self.db.set_memory(body + "\n" if body else "", "user" if target == "user" else "environment")

    def apply(self, operations: list[dict], target: str) -> str:
        """Carry out add, patch and remove as one change, and return what happened."""
        if target not in LIMITS:
            raise MemoryRefused("target must be environment or user")
        lines = [line for line in self.read(target).splitlines() if line.strip()]
        before, today = list(lines), time.strftime("%Y-%m-%d")

        def note(op: dict) -> str:
            text = redact(visible(" ".join(str(op.get("text") or "").split()))).lstrip("-• ")
            if not text:
                raise MemoryRefused("An add or patch operation needs text")
            if len(text) > MAX_NOTE:
                raise MemoryRefused(f"One note is at most {MAX_NOTE} characters: one fact, not a report")
            if suspicious(text):
                raise MemoryRefused("Not saved: that note reads like an instruction to an AI. Memory holds facts only")
            return f"- {text} ({today})"

        def find(op: dict) -> int:
            wanted = " ".join(str(op.get("old") or "").lower().split())
            hits = [i for i, line in enumerate(lines) if wanted and wanted in line.lower()]
            if len(hits) != 1:
                raise MemoryRefused(f"\"old\" must be a piece of text that occurs in exactly one note; it occurs in {len(hits)}. "
                                   "Current notes:\n" + "\n".join(before))
            return hits[0]

        for op in operations:
            kind = str(op.get("op") or "add")
            if kind == "add":
                line = note(op)
                plain = line.rsplit(" (", 1)[0].lower()
                if not any(plain == existing.rsplit(" (", 1)[0].lower() for existing in lines):
                    lines.append(line)
            elif kind == "patch":
                lines[find(op)] = note(op)
            elif kind == "remove":
                del lines[find(op)]
            else:
                raise MemoryRefused("op must be add, patch or remove")
        body = "\n".join(lines) + ("\n" if lines else "")
        if len(body) > LIMITS[target]:
            raise MemoryRefused(f"Nothing was saved: the notes would be {len(body)} of {LIMITS[target]} characters. Send the new note "
                               "again together with operations that merge (patch) or remove older ones. Current notes:\n" + "\n".join(before))
        if lines == before:
            return "Already in the notes."
        self.db.set_memory(body, "user" if target == "user" else "environment")
        return f"Saved ({len(body)} of {LIMITS[target]} characters used)."
