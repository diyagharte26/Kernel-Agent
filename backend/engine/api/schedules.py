"""Scheduled tasks and the channels their reports go to."""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from ..db import Conflict
from ..notify import check_addresses, check_teams_url
from ..scheduler import MAX_TASKS, TEMPLATES, next_run, when, zone
from .deps import Caller, limited, need

router = APIRouter(prefix="/api")


class ScheduleIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    role: str = Field(default="", max_length=2000)
    task: str = Field(min_length=3, max_length=8000)
    run_at: float | None = None                          # once, seconds since the epoch
    cron: str = Field(default="", max_length=100)        # or repeatedly
    timezone: str = Field(default="UTC", max_length=60)
    channels: list[str] = Field(default_factory=list, max_length=10)
    notify: str = Field(default="always", pattern="^(always|findings)$")
    enabled: bool = True


class ChannelIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    kind: str = Field(pattern="^(email|teams)$")
    to: list[str] = Field(default_factory=list, max_length=20)
    webhook: str | None = Field(default=None, max_length=2000)     # None keeps the stored one
    on_approval: bool = False


def mine(call: Caller, row: dict) -> bool:
    return call.who.can("schedules.all") or (call.who.user_id is not None and row.get("owner_id") == call.who.user_id)


def schedule_of(call: Caller, sid: str) -> dict:
    row = call.ws.db.get_schedule(sid)
    if row is None or not mine(call, row):
        raise HTTPException(404, "No such scheduled task")
    return row


def schedule_out(call: Caller, row: dict) -> dict:
    out = {k: v for k, v in row.items() if k != "org_id"}
    out["upcoming"] = []
    if row["enabled"] and row["next_run"]:
        at: float | None = row["next_run"]
        while at and len(out["upcoming"]) < 3:
            out["upcoming"].append(at)
            at = next_run(row, at)
    return out


@router.get("/schedules")
def schedules(call: Caller = Depends(need("schedules"))) -> dict:
    return {"schedules": [schedule_out(call, r) for r in call.ws.db.list_schedules() if mine(call, r)], "templates": TEMPLATES,
            "running": call.platform.settings.scheduler,
            "channels": [{"id": c["id"], "name": c["name"], "kind": c["kind"]} for c in call.ws.db.list_channels()]}


def save(call: Caller, existing: dict | None, body: ScheduleIn) -> dict:
    if call.who.user_id is None:
        raise HTTPException(400, "A scheduled task runs with the rights of the account that set it up. Sign in with an account for this")
    db, now = call.ws.db, time.time()
    fields = body.model_dump()
    fields["name"], fields["cron"] = " ".join(body.name.split()), " ".join(body.cron.split())
    if fields["cron"]:
        fields["run_at"] = None
    zone(body.timezone)
    known = {c["id"] for c in db.list_channels()}
    if not set(body.channels) <= known:
        raise HTTPException(422, "One of the channels no longer exists. Choose again")
    timing = ("cron", "timezone", "run_at", "enabled")
    if body.enabled:
        unchanged = existing and existing["next_run"] and all(existing[k] == fields[k] for k in timing)
        fields["next_run"] = existing["next_run"] if unchanged else when(fields, now)
    else:
        fields["next_run"] = None
    if existing is None:
        if len(db.list_schedules()) >= MAX_TASKS:
            raise HTTPException(409, f"An organisation can have {MAX_TASKS} scheduled tasks")
        fields["owner_id"] = call.who.user_id
    elif any(existing[k] != fields[k] for k in ("role", "task")):
        fields["owner_id"] = call.who.user_id        # whoever changes what is done answers for it: never with somebody else's rights
    row = db.save_schedule(existing["id"] if existing else None, fields)
    call.audit("schedule.saved", {"id": row["id"], "schedule": row["name"], "cron": row["cron"], "run_at": row["run_at"], "enabled": row["enabled"]})
    return schedule_out(call, row)


@router.post("/schedules")
def add_schedule(body: ScheduleIn, call: Caller = Depends(need("schedules"))) -> dict:
    return save(call, None, body)


@router.put("/schedules/{sid}")
def update_schedule(sid: str, body: ScheduleIn, call: Caller = Depends(need("schedules"))) -> dict:
    return save(call, schedule_of(call, sid), body)


@router.delete("/schedules/{sid}")
def delete_schedule(sid: str, call: Caller = Depends(need("schedules"))) -> dict:
    row = schedule_of(call, sid)
    call.ws.db.delete_schedule(sid)
    call.audit("schedule.deleted", {"id": sid, "schedule": row["name"]})
    return {"deleted": True}


@router.post("/schedules/{sid}/run")
async def run_schedule(sid: str, call: Caller = Depends(need("schedules"))) -> dict:
    row = schedule_of(call, sid)
    limited(call.platform, f"run:{call.who.org_id}", 10, 600)
    if any(r["status"] == "running" for r in call.ws.db.list_runs(sid, 1)):
        raise HTTPException(409, "This task is running already")
    call.audit("schedule.started", {"id": sid, "schedule": row["name"]})
    call.platform.scheduler.run_now(row)
    return {"started": True}


@router.get("/schedules/{sid}/runs")
def runs(sid: str, call: Caller = Depends(need("schedules"))) -> list[dict]:
    schedule_of(call, sid)
    return [{k: v for k, v in r.items() if k != "org_id"} for r in call.ws.db.list_runs(sid, 50)]


# ── channels ───────────────────────────────────────────────────────────────

def channel_out(row: dict) -> dict:
    return {"id": row["id"], "name": row["name"], "kind": row["kind"], "to": row["config"].get("to", []), "on_approval": row["on_approval"],
            "has_webhook": bool(row["secret_enc"])}


@router.get("/channels")
def channels(call: Caller = Depends(need("channels"))) -> dict:
    return {"channels": [channel_out(c) for c in call.ws.db.list_channels()], "mail": call.platform.mailer.ready}


def save_channel(call: Caller, existing: dict | None, body: ChannelIn) -> dict:
    ws = call.ws
    fields: dict = {"name": " ".join(body.name.split()), "kind": body.kind, "on_approval": body.on_approval, "config": {}}
    if body.kind == "email":
        fields.update(config={"to": check_addresses(body.to)}, secret_enc="")
    elif body.webhook:
        fields["secret_enc"] = ws.box.encrypt(check_teams_url(body.webhook))
    elif not existing or existing["kind"] != "teams":
        raise HTTPException(422, "Paste the webhook address from Teams")
    try:
        row = ws.db.save_channel(existing["id"] if existing else None, fields)
    except Conflict as exc:
        raise HTTPException(409, "A channel with this name already exists") from exc
    call.audit("channel.saved", {"channel": row["name"], "kind": row["kind"], "to": row["config"].get("to", [])})
    return channel_out(row)


def channel_of(call: Caller, cid: str) -> dict:
    row = call.ws.db.get_channel(cid)
    if row is None:
        raise HTTPException(404, "No such channel")
    return row


@router.post("/channels")
def add_channel(body: ChannelIn, call: Caller = Depends(need("channels"))) -> dict:
    return save_channel(call, None, body)


@router.put("/channels/{cid}")
def update_channel(cid: str, body: ChannelIn, call: Caller = Depends(need("channels"))) -> dict:
    return save_channel(call, channel_of(call, cid), body)


@router.delete("/channels/{cid}")
def delete_channel(cid: str, call: Caller = Depends(need("channels"))) -> dict:
    row = channel_of(call, cid)
    call.ws.db.delete_channel(cid)
    call.audit("channel.deleted", {"channel": row["name"]})
    return {"deleted": True}


@router.post("/channels/{cid}/test")
async def test_channel(cid: str, call: Caller = Depends(need("channels"))) -> dict:
    row = channel_of(call, cid)
    limited(call.platform, f"channeltest:{call.who.org_id}", 10, 600)
    [result] = await call.ws.notifier.broadcast([row["id"]], "SysPilot test message", "This channel works. Reports and notices will arrive here.",
                                                f"{call.platform.accounts.public_url()}/")
    return {"ok": result["ok"], "error": result["error"]}
