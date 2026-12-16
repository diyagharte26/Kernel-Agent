"""Action plans: changes made through a management system's API instead of a shell on a host.

A remediation plan (remediation.py) logs in to hosts and runs commands. An action plan calls the API of a system that
already manages the fleet: SUSE Multi-Linux Manager (sync a channel, apply patches, run an Ansible playbook, roll back
to a snapshot, promote a content project) or the change tools of an MCP server the operator allowed for this. Both
kinds share the same approval queue, the same Approve and Reject buttons and the same audit trail; an action plan is
stored with ``plan["kind"] == "api"``.

What the agent cannot do on its own:
* call a method that changes something. It can only describe the call in a plan; the plan runs after a person
  approved it, and only then are the MLM client and the MCP bridge called with ``approved=True``;
* run an Ansible playbook for real before the same playbook ran in test mode (Ansible check mode) in the same chat,
  on the same control node, without a failed system. The person who approves sees the playbook's contents;
* call a method about sign-in or credentials, or one Multi-Linux Manager does not have.

A scheduled Multi-Linux Manager action is followed until every system reported back, and a system that failed fails
the step. ``rollback_method`` undoes a step; ``"$action_ids"`` in its parameters stands for the ids of the actions
the step scheduled, so ``schedule.cancelActions`` can withdraw what has not run yet.
"""
from __future__ import annotations

import json
import time
from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from .db import Database
from .guard import visible
from .mcp_client import McpBridge, McpError
from .mlm import MlmApi, MlmError, action_ids, forbidden, reads, risk as method_risk, schedules
from .remediation import RISK_ORDER, PlanError
from .ssh import clip

MLM = "Multi-Linux Manager"
PLAYBOOK = "ansible.schedulePlaybook"
_PARAMS_LIMIT = 20000          # characters of JSON per step's parameters
_RESULT_LIMIT = 20000          # characters of a step's result that are stored
_PREVIEW_LIMIT = 30000         # characters of a playbook shown to the person who approves
_MCP_ERROR = "MCP tool reported an error:"
_LATER = 120                   # seconds: an action scheduled further ahead than this is not waited for


class ApiStep(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    target: Literal["mlm", "mcp"] = "mlm"
    method: str = Field(min_length=3, max_length=200)
    params: dict = Field(default_factory=dict)
    rollback_method: str | None = Field(default=None, max_length=200)
    rollback_params: dict = Field(default_factory=dict)
    follow: bool = True
    timeout: int = Field(default=1800, ge=10, le=14400)
    # Filled in by the engine, never by the agent.
    command: str = ""
    preview: str = ""


class ApiPlan(BaseModel):
    kind: Literal["api"] = "api"
    title: str = Field(min_length=3, max_length=160)
    summary: str = Field(min_length=3, max_length=4000)
    risk: Literal["low", "medium", "high"] = "medium"
    steps: list[ApiStep] = Field(min_length=1, max_length=15)
    auto_rollback: bool = True
    doc_refs: list[str] = Field(default_factory=list, max_length=12)
    skill: str | None = None
    hosts: list[str] = Field(default_factory=list)        # the system the plan changes, set by the engine


def is_api(plan: dict) -> bool:
    return isinstance(plan, dict) and plan.get("kind") == "api"


def _dumps(value) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


def _display(step: ApiStep, label: str) -> str:
    where = "MLM" if step.target == "mlm" else label
    return f"{where}: {step.method}({_dumps(step.params)})"


def _later(params: dict) -> str:
    """The earliestOccurrence of a scheduling call when it lies in the future, else ""."""
    value = params.get("earliestOccurrence")
    if not isinstance(value, str) or not value.strip():
        return ""
    try:
        when = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return ""
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return value if when.timestamp() > time.time() + _LATER else ""


def _substitute(value, record: dict):
    """Fill the placeholders of a rollback's parameters from what the step returned."""
    if isinstance(value, dict):
        return {k: _substitute(v, record) for k, v in value.items()}
    if isinstance(value, list):
        return [_substitute(v, record) for v in value]
    if value == "$action_ids":
        if not record.get("action_ids"):
            raise PlanError("the step scheduled no action, so $action_ids has nothing to stand for")
        return list(record["action_ids"])
    if value == "$action_id":
        if not record.get("action_ids"):
            raise PlanError("the step scheduled no action, so $action_id has nothing to stand for")
        return record["action_ids"][0]
    return value


def _same_playbook(a: dict, b: dict) -> bool:
    return (str(a.get("playbookPath") or "").strip() == str(b.get("playbookPath") or "").strip()
            and str(a.get("controlNodeId")) == str(b.get("controlNodeId")))


class ActionRunner:
    """Checks action plans when they are proposed and carries them out once approved."""

    def __init__(self, db: Database, mlm: MlmApi, mcp: McpBridge):
        self.db, self.mlm, self.mcp = db, mlm, mcp

    # ── proposal ───────────────────────────────────────────────────────────
    async def prepare(self, raw: dict, session_id: str | None, concerns: list[str] | None = None) -> dict:
        """The plan as it is stored for a decision, with its risk worked out by the engine. Raises PlanError with a
        message the agent can act on."""
        try:
            plan = ApiPlan.model_validate({**raw, "kind": "api"})
        except ValidationError as exc:
            problems = "; ".join(f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors())
            raise PlanError(f"Invalid action plan: {problems}") from exc

        labels = set()
        for step in plan.steps:
            labels.add(MLM if step.target == "mlm" else self._mcp_label(step.method))
        if len(labels) > 1:
            raise PlanError("One action plan changes one system. Split it into one plan for " + " and one for ".join(sorted(labels)) + ".")
        label = labels.pop()

        floor, reasons = "low", []
        for index, step in enumerate(plan.steps, 1):
            for text in (step.title, _dumps(step.params), _dumps(step.rollback_params)):
                if visible(text) != text:
                    raise PlanError("Refused: a step contains characters that cannot be seen. Whoever approves a plan must "
                                    "see exactly what runs; write it in plain characters.")
            if len(_dumps(step.params)) > _PARAMS_LIMIT or len(_dumps(step.rollback_params)) > _PARAMS_LIMIT:
                raise PlanError(f"Step {index}: the parameters are longer than {_PARAMS_LIMIT} characters.")
            level, why = await (self._check_mlm(step, index, session_id) if step.target == "mlm" else self._check_mcp(step, index))
            if RISK_ORDER[level] > RISK_ORDER[floor]:
                floor = level
            reasons.append(f"step {index}: {why}")
            step.command = _display(step, label)
            if step.target == "mlm" and step.method == PLAYBOOK:
                step.preview, problem = await self._playbook(step.params)
                if problem:
                    if step.params.get("testMode") is not True:
                        raise PlanError(f"Step {index}: the playbook's contents cannot be shown to the person who approves "
                                        f"it ({problem}). Check playbookPath and controlNodeId with ansible.listAnsiblePaths "
                                        "and ansible.discoverPlaybooks.")
                    reasons.append(f"step {index}: the playbook's contents could not be read ({problem})")

        irreversible = [s.title for s in plan.steps if not s.rollback_method]
        if irreversible:
            reasons.append(f"{len(irreversible)} step(s) have no rollback")
            if RISK_ORDER[floor] < RISK_ORDER["medium"]:
                floor = "medium"
        if concerns:
            floor = "high"
            reasons.append("the agent read output that tried to instruct it (" + "; ".join(concerns) + "): check each step")
        if RISK_ORDER[floor] > RISK_ORDER[plan.risk]:
            plan.risk = floor  # type: ignore[assignment]
        plan.hosts = [label]
        stored = plan.model_dump()
        stored["risk_reasons"] = reasons
        stored["irreversible_steps"] = irreversible
        return stored

    def _mcp_label(self, name: str) -> str:
        tool = self.mcp.action_tool(name)
        return f"MCP {tool.server}" if tool else f"MCP {name}"

    async def _check_mlm(self, step: ApiStep, index: int, session_id: str | None) -> tuple[str, str]:
        if not self.mlm.configured:
            raise PlanError("The Multi-Linux Manager API is not set up: the operator adds its address, user and password "
                            "under Settings, Connectors.")
        for method, role in ((step.method, "method"), (step.rollback_method, "rollback_method")):
            if not method:
                continue
            if forbidden(method):
                raise PlanError(f"Step {index}: {method} is about sign-in or credentials and is never called.")
            known = await self.mlm.known(method)
            if known is False:
                raise PlanError(f"Step {index}: Multi-Linux Manager has no {role} {method}. Find the right one with "
                                "mlm_api_find; never guess a method name.")
            if role == "method" and reads(method):
                raise PlanError(f"Step {index}: {method} only reads. Call it with mlm_api_call; an action plan holds changes.")
        level, why = method_risk(step.method, step.params)
        if step.method == PLAYBOOK:
            missing = [k for k in ("playbookPath", "controlNodeId") if step.params.get(k) in (None, "")]
            if missing:
                raise PlanError(f"Step {index}: ansible.schedulePlaybook needs {', '.join(missing)}.")
            if step.params.get("testMode") is not True and not self._tested(session_id, step.params):
                raise PlanError(
                    f"Step {index}: a playbook runs for real only after the same playbook ran in test mode in this chat, on "
                    "the same control node, and no system failed. Propose it first with \"testMode\": true; once that plan "
                    "is applied, read what it would change, show the operator, and then propose the real run.")
        if self.mlm.status.error:
            why += f"; the last check of the API failed ({self.mlm.status.error[:120]})"
        return level, why

    async def _check_mcp(self, step: ApiStep, index: int) -> tuple[str, str]:
        for method, role in ((step.method, "tool"), (step.rollback_method, "rollback tool")):
            if not method:
                continue
            if self.mcp.action_tool(method) is None:
                if self.mcp.has(method):
                    raise PlanError(f"Step {index}: {method} only reads. Call it directly; an action plan holds changes.")
                raise PlanError(f"Step {index}: {method} is not an MCP tool allowed for changes. The operator allows one by "
                                "adding it to the server's allow_tools under Settings, Connectors.")
        tool = self.mcp.action_tool(step.method)
        if tool.destructive:                                                                       # type: ignore[union-attr]
            return "high", f"{tool.name} on {tool.server} is marked destructive by its server"     # type: ignore[union-attr]
        level, _ = method_risk(tool.name, {})                                                      # type: ignore[union-attr]
        return level, f"{tool.name} on {tool.server} changes what that server manages"            # type: ignore[union-attr]

    def _tested(self, session_id: str | None, params: dict) -> bool:
        """Whether this chat holds an applied test-mode run of the same playbook in which no system failed."""
        if not session_id:
            return False
        for approval in self.db.list_approvals("applied", session_id, 200):
            plan = approval.get("plan") or {}
            if not is_api(plan):
                continue
            records = next(iter(((approval.get("result") or {}).get("hosts") or {}).values()), {}).get("steps") or []
            for step, record in zip(plan.get("steps") or [], records):
                if (step.get("method") == PLAYBOOK and (step.get("params") or {}).get("testMode") is True
                        and _same_playbook(step.get("params") or {}, params) and record.get("status") == "ok"):
                    systems = (record.get("systems") or {}).values()
                    if systems and all(s.get("finished") and not s.get("failed") and s.get("completed") for s in systems):
                        return True
        return False

    async def _playbook(self, params: dict) -> tuple[str, str]:
        try:
            control = int(params.get("controlNodeId"))
            text = await self.mlm.playbook_text(control, str(params.get("playbookPath") or ""))
        except (MlmError, TypeError, ValueError) as exc:
            return "", str(exc)[:300]
        if not text.strip():
            return "", "Multi-Linux Manager returned it empty"
        return clip(visible(text), _PREVIEW_LIMIT), ""

    def ready(self, plan: dict) -> str:
        """Why an approved plan cannot run now, or ""."""
        if any(s.get("target") == "mlm" for s in plan.get("steps") or []) and not self.mlm.configured:
            return "The Multi-Linux Manager API is no longer set up; set it up again under Settings, Connectors."
        return ""

    # ── execution ──────────────────────────────────────────────────────────
    async def _call(self, target: str, method: str, params: dict, timeout: int):
        if target == "mlm":
            return await self.mlm.call(method, params, approved=True, timeout=float(min(timeout, 600)))
        if self.mcp.action_tool(method) is None:
            await self.mcp.refresh()
            if self.mcp.action_tool(method) is None:
                raise McpError(f"{method} is no longer offered for changes by its MCP server")
        text = await self.mcp.call(method, params, approved=True)
        if text.startswith(_MCP_ERROR):
            raise McpError(text[len(_MCP_ERROR):].strip()[:4000] or "the tool reported an error")
        return text

    async def _follow(self, step: ApiStep, method: str, params: dict, out, record: dict, save) -> str:
        """For a call that scheduled actions in Multi-Linux Manager: wait for them. Returns why it failed, or ""."""
        if step.target != "mlm" or not schedules(method):
            return ""
        ids = action_ids(out)
        record["action_ids"] = ids
        if not ids or not step.follow:
            return ""
        later = _later(params)
        if later:
            record["note"] = f"Scheduled for {later}; KernelAgent does not wait for it. Follow it with schedule.listInProgressSystems."
            return ""
        record["status"] = "waiting"
        save()
        systems = await self.mlm.follow(ids, step.timeout)
        record["systems"] = systems
        if method == PLAYBOOK:
            record["details"] = await self._details(systems)
        failed = sum(len(s["failed"]) for s in systems.values())
        pending = sum(len(s["in_progress"]) for s in systems.values())
        if failed:
            return f"{failed} system(s) reported a failure"
        if pending or not all(s["finished"] for s in systems.values()):
            return (f"not finished after {step.timeout}s ({pending} system(s) still in progress or not picked up). It may "
                    "still run: check with schedule.listInProgressSystems")
        return ""

    async def _details(self, systems: dict) -> dict:
        """What the playbook printed, per system, as Multi-Linux Manager recorded it for the action."""
        details: dict = {}
        for action, lists in systems.items():
            for system in (lists.get("completed") or []) + (lists.get("failed") or []):
                try:
                    event = await self.mlm.call("system.getEventDetails", {"sid": system["id"], "eid": int(action)}, timeout=30.0)
                except (MlmError, TypeError, ValueError) as exc:
                    details[f"{system.get('name')} ({action})"] = f"(could not read the output: {str(exc)[:200]})"
                    continue
                text = event.get("result_msg") if isinstance(event, dict) else event
                details[f"{system.get('name')} ({action})"] = clip(visible(str(text or "")), 8000)
        return details

    async def run(self, raw: dict, state: dict, save) -> bool:
        """Carry out an approved plan, step by step. ``state`` is the plan's result entry and is saved as it changes."""
        plan = ApiPlan.model_validate(raw)
        state.update(status="running", changed=False, steps=[{"title": s.title, "status": "pending"} for s in plan.steps])
        save()
        for index, step in enumerate(plan.steps):
            record = state["steps"][index]
            record["status"] = "running"
            state["changed"] = True
            save()
            started = time.time()
            try:
                out = await self._call(step.target, step.method, step.params, step.timeout)
                text = out if isinstance(out, str) else _dumps(out)
                record["command"] = {"exit": 0, "stdout": clip(text, _RESULT_LIMIT), "stderr": "", "error": None,
                                     "duration": round(time.time() - started, 2), "timed_out": False}
                problem = await self._follow(step, step.method, step.params, out, record, save)
            except (MlmError, McpError, PlanError) as exc:
                record["command"] = {"exit": 1, "stdout": "", "stderr": str(exc)[:4000], "error": str(exc)[:4000],
                                     "duration": round(time.time() - started, 2), "timed_out": False}
                problem = str(exc)[:500]
            if not problem:
                record["status"] = "ok"
                save()
                continue
            record["status"] = "failed"
            state.update(status="failed", error=f"Step {index + 1} ({step.title}) failed: {problem}")
            save()
            if plan.auto_rollback:
                await self.undo(raw, state, "auto")
            save()
            return False
        state["status"] = "applied"
        save()
        return True

    async def undo(self, raw: dict, state: dict, trigger: str) -> bool:
        """Run the rollback of every step that ran, newest first."""
        plan = ApiPlan.model_validate(raw)
        actions: list[dict] = []
        state["rollback"] = {"trigger": trigger, "started_at": time.time(), "actions": actions}
        ok = True
        records = state.get("steps") or []
        for index in range(len(plan.steps) - 1, -1, -1):
            step = plan.steps[index]
            record = records[index] if index < len(records) else {}
            if record.get("status") not in ("ok", "failed", "running", "waiting") or not step.rollback_method:
                continue
            label = f"Undo step {index + 1}: {step.title}"
            started = time.time()
            try:
                params = _substitute(step.rollback_params, record)
                command = f"{step.rollback_method}({_dumps(params)})"
                out = await self._call(step.target, step.rollback_method, params, step.timeout)
                text = out if isinstance(out, str) else _dumps(out)
                entry = {"kind": "step", "label": label, "command": command, "exit": 0, "stdout": clip(text, 4000),
                         "stderr": "", "duration": round(time.time() - started, 2)}
                follow_record: dict = {}
                problem = await self._follow(step, step.rollback_method, params, out, follow_record, lambda: None)
                if problem:
                    entry.update(exit=1, stderr=problem)
                if follow_record.get("systems"):
                    entry["systems"] = follow_record["systems"]
            except (MlmError, McpError, PlanError) as exc:
                entry = {"kind": "step", "label": label, "command": step.rollback_method, "exit": 1, "stdout": "",
                         "stderr": str(exc)[:4000], "duration": round(time.time() - started, 2)}
            actions.append(entry)
            ok &= entry["exit"] == 0
        state["rollback"]["ok"] = ok
        state["rollback"]["finished_at"] = time.time()
        state["status"] = "rolled_back" if ok else "rollback_failed"
        if ok:
            state["changed"] = False
        return ok
