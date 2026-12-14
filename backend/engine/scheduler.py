"""Scheduled tasks: work the agent does at a time somebody chose, in a role they gave it.

A task is claimed in the database before it starts (``Database.due_schedules``), with its next time already set, so
it starts at most once per appointment even when the engine crashes or runs twice. A run has the rights its owner has
at that moment and no others; if the owner is gone, switched off or may no longer schedule, it is refused. It may
propose a remediation, which waits for a person like any other; nothing in here can approve one.
"""
from __future__ import annotations

import asyncio
import time
from datetime import datetime
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from croniter import croniter

from .access import Principal
from .accounts import display
from .db import OrgDatabase
from .prompts import SILENT, task_prompt

if TYPE_CHECKING:
    from .workspace import Platform

TICK = 15.0                      # seconds between two looks at what is due
AT_ONCE = 3                      # runs at the same time, over all organisations
LATE_ONCE, LATE_REPEATED = 24 * 3600, 2 * 3600      # how late a task that was missed is still started
SHORTEST = 15 * 60               # seconds between two runs of one task
MAX_TASKS = 50                   # per organisation
SUMMARY = 4000                   # characters of a report kept with the run; the whole report is in its chat

TEMPLATES = [
    {"id": "rca", "name": "Root cause analysis", "role": "You are the incident investigator for this fleet. You work from evidence, build a timeline, and separate what is proven from what is likely.",
     "task": "Investigate the following problem and write a root cause analysis: <describe the problem, the hosts and when it happened>.\nCover: impact and timeline, the evidence from logs and metrics, the root cause (or the remaining candidates and what would tell them apart), contributing factors, and what prevents it from happening again."},
    {"id": "health", "name": "Fleet health report", "role": "You are the operations lead who hands over to the day shift.",
     "task": "Check the health of the whole fleet: systems that do not answer, failed services and units, cluster and SAP HANA replication state, failed Trento checks, firing alerts, and errors in the logs since the last working day. Rank what you find by urgency and name the host for each point."},
    {"id": "capacity", "name": "Capacity review", "role": "You are the capacity planner for this fleet.",
     "task": "Review CPU, memory and disk usage of every host over the last 7 days. Name the hosts above 80 % at their peak, the filesystems that will fill up within 30 days at the current rate, and recommend what to do about each."},
    {"id": "patch", "name": "Patch and CVE compliance", "role": "You are the patch manager for this fleet.",
     "task": "List the systems with pending security patches or critical CVEs, and those that wait for a reboot. Group them by severity, say which can be patched together without interrupting a cluster, and propose an order."},
    {"id": "backup", "name": "SAP HANA backup and replication check", "role": "You are the SAP Basis administrator on duty.",
     "task": "Check on every SAP HANA system when the last successful data and log backup was made, whether system replication is in sync, and whether the cluster would be able to take over. Report every deviation with the evidence."},
]


class ScheduleError(ValueError):
    """A task that cannot be scheduled like this; the message is shown to the person."""


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise ScheduleError(f"Unknown time zone: {name[:60]}") from exc


def next_run(row: dict, now: float) -> float | None:
    """When a repeated task runs next. A task that runs once has no next time after its claim."""
    if not row["cron"]:
        return None
    return croniter(row["cron"], datetime.fromtimestamp(now, zone(row["timezone"]))).get_next(datetime).timestamp()


def when(fields: dict, now: float) -> float:
    """Check the timing of a new or changed task and return its first time."""
    cron = " ".join(str(fields.get("cron") or "").split())
    if not cron:
        run_at = fields.get("run_at")
        if not run_at or run_at < now - 60:
            raise ScheduleError("Choose a date and time in the future")
        if run_at > now + 5 * 366 * 86400:
            raise ScheduleError("That date is too far away")
        return float(run_at)
    if len(cron.split()) != 5 or not croniter.is_valid(cron):
        raise ScheduleError("That is not a valid schedule. It has five parts: minute, hour, day of month, month, day of week")
    first = next_run({"cron": cron, "timezone": fields["timezone"]}, now)
    assert first is not None
    at = first
    for _ in range(12):                      # looks at real times, so no expression gets around the limit unnoticed
        following = next_run({"cron": cron, "timezone": fields["timezone"]}, at)
        assert following is not None
        if following - at < SHORTEST:
            raise ScheduleError("A task can run every 15 minutes at most")
        at = following
    return first


class Scheduler:
    def __init__(self, platform: Platform):
        self.platform = platform
        self._gate = asyncio.Semaphore(AT_ONCE)
        self._running: set[asyncio.Task] = set()
        self._loop: asyncio.Task | None = None

    # ── the clock ──────────────────────────────────────────────────────────
    def start(self) -> None:
        self.platform.db.interrupt_runs()
        self._loop = asyncio.create_task(self._tick())

    async def stop(self) -> None:
        tasks = [t for t in (self._loop, *self._running) if t is not None]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _tick(self) -> None:
        pruned = 0.0
        while True:
            try:
                if self.platform.settings.scheduler:
                    self.start_due(time.time())
                if time.monotonic() - pruned > 3600 or not pruned:
                    pruned = time.monotonic()
                    await asyncio.to_thread(self.platform.db.prune)
            except Exception as exc:  # noqa: BLE001 - the clock must survive a database that is away for a moment
                print(f"[engine] scheduler: {exc.__class__.__name__}: {str(exc)[:200]}", flush=True)
            await asyncio.sleep(TICK)

    def start_due(self, now: float) -> int:
        """Claim and start everything that is due."""
        due = self.platform.db.due_schedules(now, next_run)
        for row in due:
            late = now - row["next_run"]
            if late > (LATE_REPEATED if row["cron"] else LATE_ONCE):
                db = self.platform.db.org(row["org_id"])
                run = db.add_run(row["id"], "time")
                if run:
                    db.update_run(run["id"], status="failed", finished_at=now,
                                  error=f"Missed: the engine was not running at that time and came back {late / 3600:.0f} hours later")
                continue
            self._spawn(self.run(row, "time"))
        return len(due)

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._running.add(task)
        task.add_done_callback(self._running.discard)

    def run_now(self, row: dict) -> None:
        self._spawn(self.run(row, "manual"))

    async def drain(self) -> None:
        if self._running:
            await asyncio.gather(*self._running, return_exceptions=True)

    # ── one run ────────────────────────────────────────────────────────────
    def _owner(self, db: OrgDatabase, row: dict) -> Principal | str:
        """Who the run acts for, or why it may not run. Looked up now, not remembered from when it was set up."""
        user = db.get_user(row["owner_id"]) if row["owner_id"] else None
        if user is None:
            return "The person who set up this task no longer has an account. Somebody else has to take it over"
        if user["disabled"]:
            return f"The account of {display(user)}, who set up this task, is switched off"
        who = Principal(row["org_id"], display(user), user["role"], user["id"], user["platform_admin"])
        return who if who.can("schedules") and who.can("chat") else f"The role of {display(user)} ({user['role']}) may no longer run scheduled tasks"

    async def run(self, row: dict, trigger: str) -> None:
        db = self.platform.db.org(row["org_id"])
        run = db.add_run(row["id"], trigger)
        if run is None:
            db.audit("scheduler", "schedule.skipped", {"schedule": row["name"], "reason": "the previous run has not finished"})
            return
        outcome: dict = {"status": "failed", "error": "", "summary": ""}
        try:
            async with self._gate:
                who = self._owner(db, row)
                if isinstance(who, str):
                    outcome.update(status="refused", error=who)
                else:
                    await self._work(db, row, run, who, outcome)
        except asyncio.CancelledError:
            db.update_run(run["id"], status="interrupted", error="The engine was stopped during this run", finished_at=time.time())
            raise
        except TimeoutError:
            outcome.update(status="failed", error=f"Stopped after {self.platform.settings.schedule_timeout // 60} minutes")
        except Exception as exc:  # noqa: BLE001 - a run that fails is reported as such
            outcome.update(status="failed", error=f"{exc.__class__.__name__}: {str(exc)[:300]}")
        delivered = await self._deliver(row, outcome)
        db.update_run(run["id"], **{k: v for k, v in outcome.items() if k != "report"}, delivered=delivered, finished_at=time.time())
        db.audit("scheduler", "schedule.run", {"schedule": row["name"], "id": row["id"], "trigger": trigger, "status": outcome["status"],
                                              "delivered": [d["channel"] for d in delivered if d["ok"]]})

    async def _work(self, db: OrgDatabase, row: dict, run: dict, who: Principal, outcome: dict) -> None:
        workspace = self.platform.workspace(row["org_id"])
        day = datetime.now(zone(row["timezone"])).strftime("%d %b %H:%M")
        chat = db.create_session(f"{row['name']} · {day}"[:120], kind="schedule")
        db.update_run(run["id"], chat_id=chat["id"])
        outcome["chat_id"] = chat["id"]
        only_findings, error = row["notify"] == "findings", ""
        async with asyncio.timeout(self.platform.settings.schedule_timeout):
            async for event in workspace.agent.run_turn(chat["id"], row["task"], who, unattended=True,
                                                        instructions=task_prompt(row["role"], only_findings)):
                if event["type"] == "error":
                    error = event["message"]
        if error:
            outcome["error"] = error[:500]
            return
        report = next((m["content"].strip() for m in reversed(db.get_messages(chat["id"]))
                       if m["role"] == "assistant" and (m["content"] or "").strip()), "")
        if only_findings and report.strip("`*_ \n") == SILENT:
            db.delete_session(chat["id"])              # nothing was found: the run says so, its chat is not worth keeping
            workspace.agent.forget(chat["id"])
            outcome.update(status="nothing", chat_id=None)
            return
        outcome.update(status="done", summary=report[:SUMMARY], report=report)

    async def _deliver(self, row: dict, outcome: dict) -> list[dict]:
        if outcome["status"] == "nothing" or not row["channels"]:
            return []
        base = self.platform.accounts.public_url()
        link = f"{base}/#chat={outcome['chat_id']}" if outcome.get("chat_id") else f"{base}/"
        ok = outcome["status"] == "done"
        text = outcome["report"] if ok else f"This scheduled task did not finish.\n\n{outcome['error']}"
        notifier = self.platform.workspace(row["org_id"]).notifier
        return await notifier.broadcast(row["channels"], row["name"] if ok else f"Failed: {row['name']}", text, link)
