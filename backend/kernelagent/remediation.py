"""Remediation plans: proposed by the agent, approved by a human, applied over SSH, reversible.

Lifecycle of an approval record::

    pending ──approve──▶ executing ──▶ applied ──rollback──▶ rolling_back ──▶ rolled_back
       │                     │                                     │
       ├─reject─▶ rejected   └──▶ failed (auto-rollback per host)   └──▶ rollback_failed
       └─(ttl)──▶ expired

Rollback has three layers. Steps are undone newest first; for each step:
1. the files it declared in ``backup_paths`` are restored from the copy taken before the plan started,
2. then its ``rollback_command`` runs (runtime state: services, cluster resources, tuning).
Finally, 3. a snapper pre/post snapshot pair around the whole plan is undone with ``snapper undochange``.
"""
from __future__ import annotations

import asyncio
import re
import shlex
import time
from typing import Awaitable, Callable, Literal

from pydantic import BaseModel, Field, ValidationError, field_validator

from .access import Principal
from .config import Settings
from .db import Database
from .guard import visible
from .inventory import Host, Inventory
from .policy import assess_risk, blocked_reason
from .ssh import CommandResult, Executor, clip

RISK_ORDER = {"low": 0, "medium": 1, "high": 2}
ROLLBACKABLE = ("applied", "failed", "rollback_failed", "interrupted")
_STORE_LIMIT = 20000


# echo, printf, true and ":" on their own or chained, with no redirect, pipe or substitution
_NOTHING = re.compile(r"""(?:(?:echo|printf|true|:)(?:\s+(?:"[^"$`]*"|'[^']*'|[^\s;&|<>$`"']+))*\s*(?:;|&&|\|\|)?\s*)+""")


class Step(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    command: str = Field(min_length=1, max_length=4000)
    rollback_command: str | None = Field(default=None, max_length=4000)
    verify_command: str | None = Field(default=None, max_length=4000)
    backup_paths: list[str] = Field(default_factory=list, max_length=20)
    timeout: int = Field(default=300, ge=5, le=7200)

    @field_validator("backup_paths")
    @classmethod
    def _paths(cls, paths: list[str]) -> list[str]:
        for p in paths:
            if not p.startswith("/") or ".." in p.split("/") or p.rstrip("/") == "" or re.search(r"[\n*?\[\]]", p):
                raise ValueError(f"backup path must be an absolute path to a single file or directory: {p!r}")
        return paths

    @field_validator("rollback_command", "verify_command")
    @classmethod
    def _blank(cls, v: str | None) -> str | None:
        """A command that only prints or succeeds undoes and verifies nothing: it counts as absent, so that the plan
        is shown as having no rollback or no check there."""
        return v if v and v.strip() and not _NOTHING.fullmatch(v.strip()) else None


class Plan(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    summary: str = Field(min_length=3, max_length=4000)
    hosts: list[str] = Field(min_length=1, max_length=200)
    risk: Literal["low", "medium", "high"] = "medium"
    steps: list[Step] = Field(min_length=1, max_length=25)
    precheck_command: str | None = Field(default=None, max_length=4000)
    snapshot: Literal["none", "if_available", "required"] = "none"
    auto_rollback: bool = True
    doc_refs: list[str] = Field(default_factory=list, max_length=12)
    skill: str | None = None


class PlanError(ValueError):
    """Raised with a message the agent can act on."""


def _cmd(result: CommandResult) -> dict:
    return {
        "exit": result.exit_status, "stdout": clip(result.stdout, _STORE_LIMIT), "stderr": clip(result.stderr, 4000),
        "duration": result.duration, "error": result.error, "timed_out": result.timed_out,
    }


class RemediationService:
    def __init__(self, settings: Settings, db: Database, inventory: Inventory, ssh: Executor,
                 on_finished: Callable[[dict, str], Awaitable[None]] | None = None,
                 on_proposed: Callable[[dict], Awaitable[None]] | None = None, actions=None):
        self.settings, self.db, self.inventory, self.ssh = settings, db, inventory, ssh
        self.on_finished, self.on_proposed = on_finished, on_proposed
        self.actions = actions            # actions.ActionRunner: carries out plans that call an API (plan["kind"] == "api")
        self._host_locks: dict[str, asyncio.Lock] = {}
        self._tasks: set[asyncio.Task] = set()

    # ── proposal ───────────────────────────────────────────────────────────
    def propose(self, session_id: str | None, raw: dict, who: Principal, concerns: list[str] | None = None) -> dict:
        """Store a plan for a decision. `concerns` are signs that text from a system tried to steer the agent."""
        try:
            plan = Plan.model_validate(raw)
        except ValidationError as exc:
            problems = "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors())
            raise PlanError(f"Invalid remediation plan: {problems}") from exc
        try:
            hosts = self.inventory.resolve(plan.hosts)
        except KeyError as exc:
            raise PlanError(str(exc.args[0])) from exc
        plan.hosts = [h.name for h in hosts]

        commands: list[str] = []
        for step in plan.steps:
            commands += [c for c in (step.command, step.rollback_command, step.verify_command) if c]
        if plan.precheck_command:
            commands.append(plan.precheck_command)
        for cmd in commands:
            if visible(cmd) != cmd:
                raise PlanError("Refused: a command contains characters that cannot be seen. Whoever approves a plan must "
                                "see exactly what runs; write the command in plain characters.")
            why = blocked_reason(cmd)
            if why:
                raise PlanError(f"Refused: `{cmd}` {why}. This is never executed, with or without approval.")

        floor, reasons = assess_risk(s.command for s in plan.steps)
        irreversible = [s.title for s in plan.steps if not s.rollback_command and not s.backup_paths]
        if irreversible and plan.snapshot == "none" and RISK_ORDER[floor] < RISK_ORDER["medium"]:
            floor = "medium"
        if irreversible and plan.snapshot == "none":
            reasons.append(f"{len(irreversible)} step(s) have no rollback")
        if concerns:
            floor = "high"
            reasons.append("the agent read output that tried to instruct it (" + "; ".join(concerns) + "): check each command")
        if RISK_ORDER[floor] > RISK_ORDER[plan.risk]:
            plan.risk = floor  # type: ignore[assignment]

        stored = plan.model_dump()
        stored["risk_reasons"] = reasons
        stored["irreversible_steps"] = irreversible
        return self._store(session_id, stored, who)

    async def propose_actions(self, session_id: str | None, raw: dict, who: Principal, concerns: list[str] | None = None) -> dict:
        """Store an action plan (changes through an API, see actions.py) for a decision."""
        if self.actions is None:
            raise PlanError("Action plans are not available in this engine.")
        return self._store(session_id, await self.actions.prepare(raw, session_id, concerns), who)

    def _store(self, session_id: str | None, stored: dict, who: Principal) -> dict:
        approval = self.db.create_approval(session_id, stored["title"], stored["risk"], stored, who.name)
        self.db.audit(who.name, "remediation.proposed", {"by": "agent", "id": approval["id"], "title": stored["title"],
                                                         "hosts": stored["hosts"], "risk": stored["risk"],
                                                         "kind": stored.get("kind", "ssh")})
        if self.on_proposed:
            self._spawn(self._tell(approval))
        return approval

    async def _tell(self, approval: dict) -> None:
        try:
            await self.on_proposed(approval)                                    # type: ignore[misc]
        except Exception as exc:  # noqa: BLE001 - a notice that cannot be sent must not affect the plan
            self.db.audit("engine", "remediation.notify_failed", {"id": approval["id"], "error": repr(exc)[:300]})

    # ── decisions ──────────────────────────────────────────────────────────
    def reject(self, approval_id: str, who: Principal, note: str = "") -> dict:
        actor = who.name
        if not self.db.transition_approval(approval_id, ("pending",), "rejected", decided_at=time.time(),
                                           decided_by=actor, note=note[:1000]):
            raise PlanError("Only a pending request can be rejected.")
        self.db.audit(actor, "remediation.rejected", {"id": approval_id, "note": note})
        approval = self._get(approval_id)
        self._spawn(self._notify(approval, "rejected"))
        return approval

    def approve(self, approval_id: str, who: Principal, acknowledge_risk: bool = False) -> dict:
        approval, actor = self._get(approval_id), who.name
        if approval["status"] != "pending":
            raise PlanError(f"Request is {approval['status']}, not pending.")
        if time.time() - approval["created_at"] > self.settings.approval_ttl_hours * 3600:
            self.db.transition_approval(approval_id, ("pending",), "expired")
            raise PlanError("Request expired: the system state it was based on is stale. Ask the agent to re-diagnose.")
        if approval["risk"] == "high" and not acknowledge_risk:
            raise PlanError("High-risk plan: acknowledge the risk explicitly to approve it.")
        if _is_api(approval["plan"]):
            why = self.actions.ready(approval["plan"]) if self.actions is not None else "Action plans are not available."
            if why:
                raise PlanError(why)
        else:
            missing = [h for h in approval["plan"]["hosts"] if h not in self.inventory.hosts]
            if missing:
                raise PlanError(f"Hosts no longer in the inventory: {', '.join(missing)}")
        if not self.db.transition_approval(approval_id, ("pending",), "executing", decided_at=time.time(),
                                           decided_by=actor):
            raise PlanError("Request was decided by someone else in the meantime.")
        self.db.audit(actor, "remediation.approved", {"id": approval_id, "risk": approval["risk"]})
        self._spawn(self._execute(approval_id))
        return self._get(approval_id)

    def rollback(self, approval_id: str, who: Principal) -> dict:
        approval, actor = self._get(approval_id), who.name
        targets = self._rollback_targets(approval)
        if approval["status"] not in ROLLBACKABLE or not targets:
            raise PlanError("Nothing to roll back for this request.")
        if _is_api(approval["plan"]) and not any(s.get("rollback_method") for s in approval["plan"]["steps"]):
            raise PlanError("This action plan has no undo calls, so there is nothing KernelAgent can roll back.")
        if not self.db.transition_approval(approval_id, ROLLBACKABLE, "rolling_back"):
            raise PlanError("Request changed state in the meantime.")
        self.db.audit(actor, "remediation.rollback_requested", {"id": approval_id, "hosts": targets})
        self._spawn(self._manual_rollback(approval_id, targets))
        return self._get(approval_id)

    async def drain(self) -> None:
        if self._tasks:
            await asyncio.gather(*self._tasks, return_exceptions=True)

    # ── internals ──────────────────────────────────────────────────────────
    def _get(self, approval_id: str) -> dict:
        approval = self.db.get_approval(approval_id)
        if approval is None:
            raise PlanError("No such approval request.")
        return approval

    def _spawn(self, coro) -> None:
        task = asyncio.get_running_loop().create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    @staticmethod
    def _rollback_targets(approval: dict) -> list[str]:
        hosts = approval["result"].get("hosts", {})
        return [name for name, h in hosts.items()
                if h.get("status") in ("applied", "rollback_failed") or
                (h.get("status") in ("failed", "running") and h.get("changed"))]

    async def _notify(self, approval: dict, event: str) -> None:
        if self.on_finished:
            try:
                await self.on_finished(approval, event)
            except Exception as exc:  # noqa: BLE001 - reporting an outcome must never change the outcome
                self.db.audit("engine", "remediation.notify_failed", {"id": approval["id"], "error": repr(exc)[:300]})

    def _backup_dir(self, approval_id: str) -> str:
        return f"{self.settings.remote_backup_dir.rstrip('/')}/{approval_id}"

    async def _execute(self, approval_id: str) -> None:
        approval = self._get(approval_id)
        api = _is_api(approval["plan"])
        plan = approval["plan"] if api else Plan.model_validate(approval["plan"])
        hosts = plan["hosts"] if api else plan.hosts
        result: dict = {"started_at": time.time(), "hosts": {h: {"status": "pending"} for h in hosts}}
        save = lambda: self.db.save_approval_result(approval_id, result)  # noqa: E731
        save()
        failed = False
        try:
            if api:
                failed = not await self.actions.run(plan, result["hosts"][hosts[0]], save)    # type: ignore[union-attr]
            for name in [] if api else hosts:
                if failed:
                    result["hosts"][name] = {"status": "skipped", "error": "An earlier host failed; rollout stopped."}
                    continue
                host = self.inventory.hosts[name]
                async with self._host_locks.setdefault(name, asyncio.Lock()):
                    ok = await self._apply_host(approval_id, plan, host, result["hosts"][name], save)
                failed = not ok
            status = "failed" if failed else "applied"
        except Exception as exc:  # noqa: BLE001
            result["error"] = f"Executor crashed: {exc!r}"
            status = "failed"
        result["finished_at"] = time.time()
        save()
        self.db.transition_approval(approval_id, ("executing",), status)
        self.db.audit("engine", f"remediation.{status}", {"id": approval_id})
        await self._notify(self._get(approval_id), status)

    async def _apply_host(self, aid: str, plan: Plan, host: Host, state: dict, save) -> bool:
        state.update(status="running", changed=False, steps=[
            {"title": s.title, "status": "pending"} for s in plan.steps
        ])
        save()

        async def run(command: str, timeout: int = 120) -> CommandResult:
            return await self.ssh.run(host, command, timeout)

        def fail(message: str) -> bool:
            state.update(status="failed", error=message)
            save()
            return False

        if plan.precheck_command:
            res = await run(plan.precheck_command)
            state["precheck"] = _cmd(res)
            if not res.ok:
                return fail("Pre-check failed; nothing was changed.")

        if plan.snapshot != "none":
            snap = await self._snapshot_pre(aid, plan, run)
            state["snapshot"] = snap
            if snap.get("pre") is None and plan.snapshot == "required":
                return fail("A snapper snapshot is required for this plan but could not be created; nothing was changed.")

        backups: list[dict] = []
        state["backups"] = backups
        bdir = self._backup_dir(aid)
        first_use: dict[str, int] = {}
        for index, step in enumerate(plan.steps):
            for path in step.backup_paths:
                first_use.setdefault(path, index)
        for path, step_index in first_use.items():
            q = shlex.quote(path)
            res = await run(
                f"if [ -e {q} ] || [ -L {q} ]; then mkdir -p {shlex.quote(bdir)} && chmod 700 {shlex.quote(bdir)} && "
                f"cp -a --parents {q} {shlex.quote(bdir)}/ && echo KERNELAGENT_SAVED; else echo KERNELAGENT_ABSENT; fi"
            )
            existed = "KERNELAGENT_SAVED" in res.stdout
            if not res.ok or not (existed or "KERNELAGENT_ABSENT" in res.stdout):
                backups.append({"path": path, "step": step_index, "ok": False, "error": res.error or res.stderr[-500:]})
                return fail(f"Could not back up {path}; nothing was changed.")
            backups.append({"path": path, "step": step_index, "ok": True, "existed": existed})
        save()

        for index, step in enumerate(plan.steps):
            record = state["steps"][index]
            record["status"] = "running"
            state["changed"] = True
            save()
            res = await run(step.command, step.timeout)
            record["command"] = _cmd(res)
            if res.ok and step.verify_command:
                check = await run(step.verify_command, min(step.timeout, 300))
                record["verify"] = _cmd(check)
                res = check
            record["status"] = "ok" if res.ok else "failed"
            save()
            if not res.ok:
                state.update(status="failed", error=f"Step {index + 1} ({step.title}) failed.")
                if plan.auto_rollback:
                    await self._rollback_host(aid, plan, host, state, "auto")
                save()
                return False

        await self._snapshot_post(aid, state, run)
        state["status"] = "applied"
        save()
        return True

    async def _snapshot_pre(self, aid: str, plan: Plan, run) -> dict:
        probe = await run("command -v snapper >/dev/null 2>&1 && snapper list-configs 2>/dev/null | grep -qE '^root\\s'")
        if not probe.ok:
            return {"pre": None, "error": "snapper with a root configuration is not available on this host"}
        desc = shlex.quote(f"kernelagent {aid} pre: {plan.title}"[:120])
        res = await run(f"snapper create --type pre --print-number --cleanup-algorithm number --description {desc}")
        number = res.stdout.strip().splitlines()[-1].strip() if res.ok and res.stdout.strip() else ""
        if not number.isdigit():
            return {"pre": None, "error": (res.error or res.stderr or "snapper create failed")[-500:]}
        return {"pre": int(number)}

    async def _snapshot_post(self, aid: str, state: dict, run) -> None:
        snap = state.get("snapshot") or {}
        if snap.get("pre") is None or snap.get("post") is not None:
            return
        desc = shlex.quote(f"kernelagent {aid} post")
        res = await run(f"snapper create --type post --pre-number {snap['pre']} --print-number "
                        f"--cleanup-algorithm number --description {desc}")
        number = res.stdout.strip().splitlines()[-1].strip() if res.ok and res.stdout.strip() else ""
        if number.isdigit():
            snap["post"] = int(number)
        else:
            snap["post_error"] = (res.error or res.stderr or "snapper create failed")[-500:]

    async def _rollback_host(self, aid: str, plan: Plan, host: Host, state: dict, trigger: str) -> bool:
        """Undo newest step first (restore its files, run its rollback command), then the snapshot."""
        actions: list[dict] = []
        state["rollback"] = {"trigger": trigger, "started_at": time.time(), "actions": actions}

        async def act(kind: str, label: str, command: str, timeout: int = 300) -> bool:
            res = await self.ssh.run(host, command, timeout)
            actions.append({"kind": kind, "label": label, "command": command, **_cmd(res)})
            return res.ok

        ok = True
        steps = state.get("steps", [])
        bdir = self._backup_dir(aid)
        for index in range(len(plan.steps) - 1, -1, -1):
            step = plan.steps[index]
            if index >= len(steps) or steps[index].get("status") not in ("ok", "failed", "running"):
                continue  # never started: nothing to undo
            # Files first, then the step's own undo command, so that e.g. a `systemctl restart`
            # given as rollback_command picks up the restored configuration.
            for backup in state.get("backups") or []:
                if backup.get("step") != index or not backup.get("ok"):
                    continue
                q = shlex.quote(backup["path"])
                if backup.get("existed"):
                    saved = shlex.quote(bdir + backup["path"])
                    ok &= await act("file", f"Restore {backup['path']}", f"cp -a -T {saved} {q}")
                else:
                    ok &= await act("file", f"Remove {backup['path']} (did not exist before)", f"rm -f -- {q}")
            if step.rollback_command:
                ok &= await act("step", f"Undo step {index + 1}: {step.title}", step.rollback_command, step.timeout)

        snap = state.get("snapshot") or {}
        if snap.get("pre") is not None:
            if snap.get("post") is None:
                await self._snapshot_post(aid, state, lambda c, t=120: self.ssh.run(host, c, t))
            if snap.get("post") is not None:
                ok &= await act("snapper", f"snapper undochange {snap['pre']}..{snap['post']}",
                                f"snapper undochange {snap['pre']}..{snap['post']}", 1800)
            else:
                ok = False
                actions.append({"kind": "snapper", "label": "post snapshot missing; undochange skipped", "exit": None})

        state["rollback"]["ok"] = ok
        state["rollback"]["finished_at"] = time.time()
        state["status"] = "rolled_back" if ok else "rollback_failed"
        if ok:
            state["changed"] = False
        return ok

    async def _manual_rollback(self, approval_id: str, targets: list[str]) -> None:
        approval = self._get(approval_id)
        api = _is_api(approval["plan"])
        plan = approval["plan"] if api else Plan.model_validate(approval["plan"])
        result = approval["result"]
        save = lambda: self.db.save_approval_result(approval_id, result)  # noqa: E731
        all_ok = True
        try:
            for name in [] if api else reversed(targets):  # undo the rollout in reverse host order
                host = self.inventory.hosts.get(name)
                state = result["hosts"][name]
                if host is None:
                    state.update(status="rollback_failed", error="Host is no longer in the inventory.")
                    all_ok = False
                    continue
                async with self._host_locks.setdefault(name, asyncio.Lock()):
                    all_ok &= await self._rollback_host(approval_id, plan, host, state, "manual")
                save()
            for name in targets if api else []:
                if self.actions is None:
                    raise PlanError("Action plans are not available in this engine.")
                all_ok &= await self.actions.undo(plan, result["hosts"][name], "manual")
                save()
        except Exception as exc:  # noqa: BLE001
            result["error"] = f"Rollback crashed: {exc!r}"
            all_ok = False
        save()
        status = "rolled_back" if all_ok else "rollback_failed"
        self.db.transition_approval(approval_id, ("rolling_back",), status)
        self.db.audit("engine", f"remediation.{status}", {"id": approval_id})
        await self._notify(self._get(approval_id), status)


def _is_api(plan: dict) -> bool:
    return isinstance(plan, dict) and plan.get("kind") == "api"


def summarize(approval: dict, detail: int = 1500) -> str:
    """Plain-text outcome for the model and the chat transcript."""
    plan, result = approval["plan"], approval.get("result") or {}
    api = _is_api(plan)
    kind = "Action plan" if api else "Remediation"
    lines = [f"{kind} {approval['id']} \"{approval['title']}\" is {approval['status'].upper()} (risk {approval['risk']})."]
    if approval.get("note"):
        lines.append(f"Note: {approval['note']}")
    for name in plan["hosts"]:
        state = (result.get("hosts") or {}).get(name)
        if not state:
            continue
        lines.append(f"- {name}: {state.get('status')}" + (f" - {state['error']}" if state.get("error") else ""))
        for index, step in enumerate(state.get("steps") or []):
            if api:
                lines += _api_step(index, step, detail)
                continue
            if step.get("status") in ("ok", "pending"):
                continue
            out = step.get("verify") or step.get("command") or {}
            text = (out.get("stderr") or out.get("stdout") or out.get("error") or "").strip()
            lines.append(f"    step {index + 1} {step['title']}: {step['status']} (exit {out.get('exit')})")
            if text:
                lines.append("    " + clip(text, detail).replace("\n", "\n    "))
        rb = state.get("rollback")
        if rb:
            lines.append(f"    rollback ({rb.get('trigger')}): {'succeeded' if rb.get('ok') else 'INCOMPLETE'}")
            for action in rb.get("actions", []):
                if action.get("exit") != 0:
                    lines.append(f"      failed: {action['label']} (exit {action.get('exit')})")
    return "\n".join(lines)


def _api_step(index: int, step: dict, detail: int) -> list[str]:
    """One step of an action plan: what the API returned, which actions it scheduled and how each system ended."""
    out = step.get("command") or {}
    lines = [f"    step {index + 1} {step['title']}: {step['status']}"]
    if step.get("status") == "pending":
        return lines
    text = (out.get("error") or out.get("stdout") or "").strip()
    if text:
        lines.append("    result: " + clip(text, min(detail, 600)).replace("\n", "\n    "))
    if step.get("action_ids"):
        lines.append(f"    scheduled action id(s): {', '.join(str(i) for i in step['action_ids'])}")
    if step.get("note"):
        lines.append(f"    {step['note']}")
    for action, systems in (step.get("systems") or {}).items():
        done = ", ".join(s.get("name") or str(s.get("id")) for s in systems.get("completed") or []) or "none"
        lines.append(f"    action {action}: completed on {done}")
        for failed in systems.get("failed") or []:
            lines.append(f"      FAILED on {failed.get('name')}: " + clip(failed.get("message") or "", min(detail, 800)))
        if systems.get("in_progress"):
            lines.append("      still in progress on " + ", ".join(s.get("name") or "" for s in systems["in_progress"]))
    for system, output in (step.get("details") or {}).items():
        lines.append(f"    output on {system}:\n      " + clip(output, detail).replace("\n", "\n      "))
    return lines
