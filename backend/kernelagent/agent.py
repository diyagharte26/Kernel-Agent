"""The agent loop: one model, one conversation, tools in a loop until the model has an answer."""
from __future__ import annotations

import asyncio
import contextlib
import json
import time
import uuid
from collections import Counter
from typing import AsyncIterator, Callable

from . import context, grounding, suggest
from .access import Principal
from .config import Settings
from .db import Database
from .inventory import Inventory
from .kb import KnowledgeBase
from .learning import IncidentMemory, Learner
from .llm import LLMClient, LLMError, ToolCall
from .profiles import Profile, ProfileLibrary
from .prompts import build_system_prompt
from .skills import SkillLibrary
from .ssh import clip
from .tools import Toolbox, Turn

# Tools that only read. Several of them in one model reply run at the same time; anything else runs in order.
PARALLEL_SAFE = frozenset({"skill_view", "kb_search", "kb_read", "list_hosts", "ssh_run", "incident_search",
                           "remediation_status", "mlm_api_find", "mlm_api_call", "docs_fetch"})
MAX_IDENTICAL_CALLS = 3      # the same tool with the same arguments, within one turn
REPEAT_NOTE = ("Not run again: you have already made this exact call {n} times in this turn and the result will not "
               "change. Work with what you have, try a different check, or tell the operator what is blocking you.")
CANCELLED_NOTE = "Not completed: the operator stopped the turn before this call finished."
CUT_OFF_NOTE = ("\n\n*(This answer was cut off at the model's output limit. Ask me to continue, or raise "
                "\"Max output tokens\" for the provider in Settings.)*")
TRUNCATED = ("max_tokens", "length")
SUGGEST_TIMEOUT = 45         # seconds; follow-up suggestions are a convenience and never hold anything up
DEFAULT_TITLE = "New chat"


def _title(text: str) -> str:
    """A chat is named after its first message until the operator renames it."""
    return " ".join(text.split())[:60] or DEFAULT_TITLE


def _unique_ids(calls: list[ToolCall], history: list[dict]) -> bool:
    """Give every tool call an id that is unique in the chat. Results are matched to calls by id, and some
    endpoints (local models mostly) reuse "call_0" in every reply or send none at all. True if anything changed."""
    used = {c["id"] for m in history for c in m.get("tool_calls") or ()}
    changed = False
    for call in calls:
        if not call.id or call.id in used:
            call.id, changed = f"call_{uuid.uuid4().hex[:16]}", True
        used.add(call.id)
    return changed


def _tokens(usage: dict) -> tuple[int, int]:
    """(input, output) tokens of one model call, across the providers' different field names."""
    def n(*keys: str) -> int:
        return sum(int(usage.get(k) or 0) for k in keys)
    return (n("input_tokens", "prompt_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"),
            n("output_tokens", "completion_tokens"))


def clock() -> str:
    """The time an operator message is sent, as the model reads it: UTC for queries, local for conversation."""
    now = time.time()
    return f"{time.strftime('%Y-%m-%d %H:%M UTC', time.gmtime(now))}; {time.strftime('%H:%M %Z', time.localtime(now))} engine local time"


class Agent:
    def __init__(self, settings: Settings, db: Database, inventory: Inventory, skills: SkillLibrary,
                 kb: KnowledgeBase, toolbox: Toolbox, llm_factory: Callable[[], LLMClient],
                 incidents: IncidentMemory | None = None, profiles: ProfileLibrary | None = None):
        self.settings, self.db, self.inventory = settings, db, inventory
        self.profiles = profiles
        self.skills, self.kb, self.toolbox, self.llm_factory = skills, kb, toolbox, llm_factory
        self.incidents = incidents
        self.learner: Learner | None = None   # set once the engine is assembled
        self._locks: dict[str, asyncio.Lock] = {}
        self._notes: dict[str, tuple[str, str]] = {}      # per chat: the memory it started with
        self._suggesting: set[str] = set()  # chats whose follow-up suggestions are being written right now

    def _lock(self, session_id: str) -> asyncio.Lock:
        return self._locks.setdefault(session_id, asyncio.Lock())

    def busy(self, session_id: str) -> bool:
        return self._lock(session_id).locked()

    def system_prompt(self, turn: Turn | None = None, task: str = "") -> str:
        """The instructions of a turn. Saved notes are read once per chat: a note that is added meanwhile counts for
        the next chat and does not change (and so invalidate) the prefix that providers cache."""
        notes = self._notes.get(turn.session_id or "") if turn else None
        if notes is None:
            notes = (self.toolbox.memory.read(), self.toolbox.memory.read("user") if turn else "")
            if turn and turn.session_id:
                self._notes[turn.session_id] = notes
        role = turn.profile.prompt(set(self.skills.skills)) if turn and turn.profile else ""
        return build_system_prompt(self.inventory, self.skills.index(), notes[0], self.toolbox.mcp_summary(),
                                   self.kb.status()["chunks"], notes[1], task, role)

    def profile_of(self, session: dict) -> Profile | None:
        """The role profile a chat runs under; a profile that was removed meanwhile counts as none."""
        return self.profiles.get(session.get("profile") or "") if self.profiles else None

    async def append_event(self, session_id: str, text: str, kind: str = "engine") -> None:
        """Record an engine notice in a chat. Waits for a running turn so tool results stay adjacent to their calls."""
        if self.db.get_session(session_id) is None:
            return
        async with self._lock(session_id):
            self.db.add_messages(session_id, [{"role": "event", "content": text, "meta": {"kind": kind}}])

    def forget(self, session_id: str) -> None:
        """Drop per-chat state when a chat is deleted."""
        self._notes.pop(session_id, None)
        self._suggesting.discard(session_id)
        lock = self._locks.get(session_id)
        if lock is not None and not lock.locked():
            del self._locks[session_id]

    def _store(self, session_id: str, history: list[dict], messages: list[dict]) -> list[int]:
        """Write messages and put them into `history` with the ids they got."""
        ids = self.db.add_messages(session_id, messages)
        history += [{**m, "mid": mid} for m, mid in zip(messages, ids)]
        return ids

    async def _compact(self, client: LLMClient, session_id: str, history: list[dict], chat: dict, tail: int) -> bool:
        """Put a summary in the place of the older part of the chat. False when there is nothing to gain."""
        at = context.cut(history, chat.get("summary_upto") or 0, tail)
        if at is None:
            return False
        older = [m for m in history[:at] if m["mid"] > (chat.get("summary_upto") or 0)]
        previous = chat.get("summary") or ""
        text = await context.summarise(client, previous, older, getattr(client, "context_tokens", None))
        self.db.set_summary(session_id, text, history[at - 1]["mid"], history[-1]["mid"])
        chat.update(summary=text, summary_upto=history[at - 1]["mid"], compacted_at=history[-1]["mid"])
        self._notes.pop(session_id, None)       # the prefix changes anyway: a good moment to read the notes again
        return True

    async def run_turn(self, session_id: str, text: str, who: Principal, replace_from: int | None = None,
                       instructions: str = "", unattended: bool = False) -> AsyncIterator[dict]:
        """One operator message: model and tools alternate until the model answers.

        `who` is who the turn is recorded for. The chat's role profile, if it has one, shapes the system prompt and
        limits the tools. `instructions` are added to the system prompt of a scheduled run.

        With `replace_from` (the id of an earlier operator message) the chat is first cut back to just before
        that message: this is how a message is edited and how an answer is asked for again.

        Guarantees the rest of the engine relies on:
        - one turn per chat at a time, and engine events wait for it;
        - what is stored is always a complete exchange: a model reply with tool calls is written together with
          one result per call, even when the operator stops the turn half way;
        - every round is bounded: tool rounds per turn, time per tool call, identical calls per turn.
        """
        async with self._lock(session_id):
            history = self.db.get_messages(session_id)
            session = self.db.get_session(session_id) or {}
            first = next((str(m["content"]) for m in history if m["role"] == "user"), None)
            # A title the operator typed is kept. One that was taken from the first message follows that message.
            titled_by_operator = session.get("title") not in (DEFAULT_TITLE, _title(first) if first is not None else DEFAULT_TITLE)
            if replace_from is not None:
                at = next((i for i, m in enumerate(history) if m["mid"] == replace_from and m["role"] == "user"), None)
                if at is None:
                    yield {"type": "error", "message": "That message is no longer part of this chat. Reload the chat and try again."}
                    return
                self.db.truncate_messages(session_id, replace_from)
                history = history[:at]
                session = self.db.get_session(session_id) or {}      # the summary went too if it covered what was cut
            if not titled_by_operator and not any(m["role"] == "user" for m in history):
                self.db.rename_session(session_id, _title(text))
            turn = Turn(who, session_id, profile=self.profile_of(session), unattended=unattended, asked=text)
            await self.toolbox.check_integrations()
            opening = [{"role": "user", "content": text, "at": clock()}]
            related = self._recall(session_id, text, history)
            if related:
                # Appended after the operator's message, never inserted earlier: the sent history only grows.
                opening.append({"role": "event", "content": IncidentMemory.recall_note(related),
                                "meta": {"kind": "recall", "incidents": [i["id"] for i in related]}})
            turn_start = len(history)
            stored = self._store(session_id, history, opening)
            # First, so the client can refer to this message later (to edit it, or to ask for the answer again).
            yield {"type": "start", "message_id": stored[0]}
            if related:
                yield {"type": "event", "kind": "recall", "text": opening[1]["content"]}
            try:
                client = self.llm_factory()
            except LLMError as exc:
                yield {"type": "error", "message": str(exc)}
                return
            system, specs = self.system_prompt(turn, instructions), self.toolbox.specs(turn)
            started, stats, seen = time.monotonic(), Counter(), Counter()
            retried_empty = False
            budget = context.Budget(getattr(client, "context_tokens", None), system, specs)
            squeeze = 0                     # how often the provider said the request was too long

            rounds = 0
            while rounds < self.settings.max_iterations:
                rounds += 1
                sent = context.view(history, session)
                if squeeze or sum(map(context.size, sent)) > budget.limit:
                    if await self._compact(client, session_id, history, session, budget.tail // (1 + 2 * squeeze)):
                        system = self.system_prompt(turn, instructions)
                        sent = context.view(history, session)
                        stats.update(compactions=1)
                        yield {"type": "event", "kind": "compact", "text": "This chat got long. Its older part was summarised for the model; you still see all of it."}
                # A client that can stream hands the answer over as it is written: each piece goes to the
                # operator at once as a "delta", and the whole text follows as "text" when the reply is complete.
                response, written, failover = None, [], None
                try:
                    stream = getattr(client, "stream", None)
                    if stream is None:
                        response = await client.complete(system, sent, specs)
                    else:
                        async with contextlib.aclosing(stream(system, sent, specs)) as parts:
                            async for part in parts:
                                if isinstance(part, str):
                                    written.append(part)
                                    yield {"type": "delta", "text": part}
                                else:
                                    response = part
                        if response is None:
                            raise LLMError("the reply ended before it was complete")
                except LLMError as exc:
                    if exc.kind == "context" and not written and squeeze < 2:
                        squeeze += 1               # its window is smaller than assumed: summarise more and ask again
                        rounds -= 1
                        continue
                    self._keep_partial(session_id, written)
                    yield {"type": "error", "message": f"The model call failed: {exc}"}
                    return
                except (GeneratorExit, asyncio.CancelledError):
                    self._keep_partial(session_id, written)     # stopped while the answer was being written
                    raise
                finally:
                    for notice in getattr(client, "notices", list)():
                        self.db.audit("engine", "llm.failover", {"session": session_id, "notice": notice})
                        failover = {"type": "event", "kind": "provider", "text": notice}
                squeeze = 0
                if failover:
                    yield failover
                    budget = context.Budget(getattr(client, "context_tokens", None), system, specs)
                tokens_in, tokens_out = _tokens(response.usage)
                stats.update(rounds=1, input_tokens=tokens_in, output_tokens=tokens_out)
                reply = response.text
                if not response.tool_calls:
                    if not reply.strip() and not retried_empty and response.stop_reason != "refusal":
                        retried_empty = True       # models occasionally return nothing; ask once more before giving up
                        continue
                    if not reply.strip():
                        reply = "(The model returned an empty reply.)"
                    elif response.stop_reason in TRUNCATED:
                        reply += CUT_OFF_NOTE
                renamed = _unique_ids(response.tool_calls, history)
                assistant = {
                    "role": "assistant", "content": reply,
                    "tool_calls": [{"id": c.id, "name": c.name, "arguments": c.arguments} for c in response.tool_calls],
                }
                if response.raw and reply == response.text and not renamed:
                    assistant["raw"] = response.raw
                if reply.strip() or written:
                    yield {"type": "text", "text": reply}       # the complete text; it replaces what was streamed
                if not response.tool_calls:
                    self._store(session_id, history, [assistant])
                    if warning := self._grounding(session_id, reply):
                        yield {"type": "event", "kind": grounding.KIND, "text": warning}
                    break

                calls = response.tool_calls
                stats.update(tool_calls=len(calls))
                results: dict[str, tuple[str, dict]] = {}
                tasks: dict[asyncio.Task, ToolCall] = {}
                batch = [assistant]
                try:
                    for call in calls:
                        yield {"type": "tool_call", "id": call.id, "name": call.name, "arguments": call.arguments}
                    if len(calls) > 1 and all(c.name in PARALLEL_SAFE or c.name.startswith("mcp_") for c in calls):
                        tasks = {asyncio.create_task(self._call(c, turn, seen)): c for c in calls}
                        waiting = set(tasks)
                        while waiting:
                            finished, waiting = await asyncio.wait(waiting, return_when=asyncio.FIRST_COMPLETED)
                            for task in finished:
                                call = tasks[task]
                                results[call.id] = task.result()
                                yield self._result_event(call, *results[call.id])
                    else:
                        for call in calls:
                            results[call.id] = await self._call(call, turn, seen)
                            yield self._result_event(call, *results[call.id])
                finally:
                    # Reached on success and when the operator stops the turn. Either way the calls and one result
                    # per call are stored together, so the history never holds half an exchange and anything that
                    # did run (a proposed plan, a saved incident) stays visible in the chat.
                    for task in tasks:
                        task.cancel()
                    for call in calls:
                        output, meta = results.get(call.id, (CANCELLED_NOTE, {"error": True, "cancelled": True}))
                        batch.append({"role": "tool", "tool_call_id": call.id, "name": call.name, "content": output,
                                      "meta": meta})
                    self._store(session_id, history, batch)
            else:
                note = (f"I stopped after {self.settings.max_iterations} tool rounds without reaching a conclusion. "
                        "Tell me how you would like to continue.")
                self.db.add_messages(session_id, [{"role": "assistant", "content": note, "tool_calls": []}])
                yield {"type": "text", "text": note}
            stats["seconds"] = round(time.monotonic() - started)
            self.db.audit(who.name, "turn", {"session": session_id, **({"scheduled": True} if unattended else {}), **stats})
            self._review(session_id, history[turn_start:], who)
            yield {"type": "done", "stats": dict(stats)}

    def _grounding(self, session_id: str, reply: str) -> str:
        """A notice under an answer that cites CVE numbers, links or addresses nothing in the chat supports (see
        grounding.py). Stored as an event, so the person sees it and the model reads it in its next turn."""
        evidence = grounding.evidence_of(self.db.get_messages(session_id))
        evidence += [f"{h.name} {h.address}" for h in self.inventory.hosts.values()]
        evidence += [s.url for s in self.inventory.mcp_servers.values()]
        items = grounding.ungrounded(reply, evidence)
        if not items:
            return ""
        text = grounding.notice(items)
        self.db.add_messages(session_id, [{"role": "event", "content": text, "meta": {"kind": grounding.KIND, "items": items}}])
        return text

    def _keep_partial(self, session_id: str, written: list[str]) -> None:
        """An answer that was cut short (stopped by the operator, or the connection to the model broke) is kept
        as far as it got: it was on the operator's screen, and the next message should be able to refer to it."""
        text = "".join(written)
        if text.strip():
            self.db.add_messages(session_id, [{"role": "assistant", "content": text, "tool_calls": []}])

    def suggestions(self, session_id: str, messages: list[dict] | None = None) -> list[str]:
        """The stored follow-up suggestions, if they still belong to the last answer in the chat."""
        stored = self.db.get_suggestions(session_id)
        if stored is None:
            return []
        messages = self.db.get_messages(session_id) if messages is None else messages
        return stored[1] if stored[0] == suggest.mark(messages) else []

    async def suggest(self, session_id: str) -> list[str]:
        """Three things the operator might ask next, written once per answer. Never raises: no model, a failed
        call, a busy chat or an unusable reply all mean no suggestions."""
        if not self.settings.suggestions or self.busy(session_id) or session_id in self._suggesting:
            return []
        messages = self.db.get_messages(session_id)
        at = suggest.mark(messages)
        stored = self.db.get_suggestions(session_id)
        if stored is not None and stored[0] == at:
            return stored[1]
        exchange = suggest.last_exchange(messages)
        if exchange is None:
            return []
        self._suggesting.add(session_id)
        try:
            client = self.llm_factory()
            async with asyncio.timeout(SUGGEST_TIMEOUT):
                response = await client.complete(suggest.SYSTEM, suggest.request(*exchange), [])
            items = suggest.parse(response.text)
        except Exception:  # noqa: BLE001 - a convenience: any failure just means the chat shows none
            return []
        finally:
            self._suggesting.discard(session_id)
        # The chat may have moved on, or been deleted, while the model was writing.
        if self.db.get_session(session_id) is None or suggest.mark(self.db.get_messages(session_id)) != at:
            return []
        self.db.set_suggestions(session_id, at, items)
        return items

    async def _call(self, call: ToolCall, turn: Turn, seen: Counter) -> tuple[str, dict]:
        if call.error:
            return call.error, {"error": True}
        key = call.name + json.dumps(call.arguments, sort_keys=True, default=str)
        seen[key] += 1
        if seen[key] > MAX_IDENTICAL_CALLS:
            return REPEAT_NOTE.format(n=MAX_IDENTICAL_CALLS), {"error": True, "repeated": True}
        return await self.toolbox.call(call.name, call.arguments, turn)

    @staticmethod
    def _result_event(call: ToolCall, output: str, meta: dict) -> dict:
        return {"type": "tool_result", "id": call.id, "name": call.name, "output": clip(output, 6000), "meta": meta}

    def _recall(self, session_id: str, text: str, history: list[dict]) -> list[dict]:
        if self.incidents is None:
            return []
        shown = {i for m in history if m["role"] == "event" for i in (m.get("meta") or {}).get("incidents", [])}
        return self.incidents.recall(text, session_id, shown)

    def _review(self, session_id: str, turn: list[dict], who: Principal) -> None:
        """Hand a finished turn to the background review when it took real work and learned nothing yet."""
        if self.learner is None:
            return
        called = [c["name"] for m in turn if m["role"] == "assistant" for c in m.get("tool_calls") or []]
        if len(called) < self.settings.review_min_tool_calls:
            return
        # A proposed plan is reviewed when it reaches an outcome; an explicit save already did the job.
        if {"propose_remediation", "propose_action", "incident_save", "skill_save"} & set(called):
            return
        self.learner.schedule(session_id, turn, who)
