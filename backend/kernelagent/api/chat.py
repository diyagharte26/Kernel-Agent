"""Chats with the agent (server-sent events) and the decisions on remediation plans."""
from __future__ import annotations

import asyncio
import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from .. import __version__, reports
from ..remediation import summarize
from .deps import Caller, limited, caller

router = APIRouter(prefix="/api")


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=20000)
    replace_from: int | None = None     # id of an earlier operator message: cut the chat back to it first


class SessionIn(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=120)
    profile: str | None = Field(default=None, max_length=64)      # '' takes the role away


class NewSessionIn(BaseModel):
    profile: str = Field(default="", max_length=64)               # the role profile the agent plays in this chat


class ApproveIn(BaseModel):
    acknowledge_risk: bool = False


class RejectIn(BaseModel):
    note: str = Field(default="", max_length=1000)


@router.get("/status")
def status(call: Caller = Depends(caller)) -> dict:
    ws = call.ws
    provider = ws.db.default_provider()
    return {
        "version": __version__,
        "llm": {"name": provider["name"], "model": provider["model"]} if provider else None,
        "hosts": len(ws.inventory.hosts),
        "skills": len(ws.skills.skills),
        "kb_chunks": ws.kb.status()["chunks"],
        "mcp": {name: {"ok": s.ok, "tools": sum(1 for t in s.tools if t.exposed)} for name, s in ws.mcp.status.items()},
        "mcp_missing": list(ws.connections.missing_mcp(ws.inventory)),
        "profiles": len(ws.profiles.profiles),
        "pending_approvals": len(ws.db.list_approvals("pending")),
        "incidents": ws.db.count_incidents(),
    }


def chat_of(call: Caller, sid: str) -> dict:
    row = call.ws.db.get_session(sid)
    if row is None:
        raise HTTPException(404, "No such chat")
    return row


@router.get("/sessions")
def sessions(call: Caller = Depends(caller)) -> list[dict]:
    return call.ws.db.list_sessions()


@router.post("/sessions")
def new_session(body: NewSessionIn | None = None, call: Caller = Depends(caller)) -> dict:
    profile = call.ws.profiles.require((body.profile if body else "").strip())
    return call.ws.db.create_session(profile=profile.name if profile else "")


@router.get("/sessions/{sid}")
def session(sid: str, call: Caller = Depends(caller)) -> dict:
    row, ws = chat_of(call, sid), call.ws
    messages = ws.db.get_messages(sid)
    return {**{k: v for k, v in row.items() if k != "summary"}, "busy": ws.agent.busy(sid),
            "suggestions": ws.agent.suggestions(sid, messages),
            "messages": [{k: v for k, v in m.items() if k != "raw"} for m in messages]}


@router.post("/sessions/{sid}/suggestions")
async def suggestions(sid: str, call: Caller = Depends(caller)) -> dict:
    """Follow-up questions for the last answer. Written on first request, then served from storage."""
    chat_of(call, sid)
    return {"suggestions": await call.ws.agent.suggest(sid)}


@router.patch("/sessions/{sid}")
def change_session(sid: str, body: SessionIn, call: Caller = Depends(caller)) -> dict:
    """Rename a chat, or give it another role profile (it counts from the next message on)."""
    chat_of(call, sid)
    if body.title is not None:
        title = " ".join(body.title.split())
        if not title:
            raise HTTPException(422, "A chat needs a name")
        call.ws.db.rename_session(sid, title)
    if body.profile is not None:
        if call.ws.agent.busy(sid):
            raise HTTPException(409, "Wait until the agent has answered before you change its role")
        profile = call.ws.profiles.require(body.profile.strip())
        call.ws.db.set_session_profile(sid, profile.name if profile else "")
        call.ws.agent.forget(sid)
        call.audit("chat.profile", {"session": sid, "profile": profile.name if profile else ""})
    return {k: v for k, v in (call.ws.db.get_session(sid) or {}).items() if k != "summary"}


@router.delete("/sessions/{sid}")
def delete_session(sid: str, call: Caller = Depends(caller)) -> dict:
    chat_of(call, sid)
    if call.ws.agent.busy(sid):
        raise HTTPException(409, "This chat is still running")
    call.ws.db.delete_session(sid)
    call.ws.agent.forget(sid)
    return {"deleted": True}


@router.post("/sessions/{sid}/chat")
async def chat(sid: str, body: ChatIn, call: Caller = Depends(caller)) -> StreamingResponse:
    chat_of(call, sid)
    ws = call.ws
    if ws.agent.busy(sid):
        raise HTTPException(409, "The agent is still working on the previous message in this chat")
    if body.replace_from is not None and ws.db.message_role(sid, body.replace_from) != "user":
        raise HTTPException(409, "That message is no longer part of this chat. Reload the chat and try again.")
    limited(call.ws, "chat", 30, 60)       # each message costs model calls

    async def stream():
        try:
            async for event in ws.agent.run_turn(sid, body.message, call.who, body.replace_from):
                yield f"data: {json.dumps(event)}\n\n"
        except Exception as exc:  # noqa: BLE001 - surface the failure to the UI instead of a dead stream
            print(f"[kernelagent] chat turn failed: {exc!r}", flush=True)
            yield f"data: {json.dumps({'type': 'error', 'message': f'The engine failed while working on this ({exc.__class__.__name__}). Its log has the details.'})}\n\n"

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ── approvals. The local user decides; RemediationService still requires acknowledge_risk for high-risk plans ─────

def approval_out(call: Caller, approval: dict) -> dict:
    return {**approval, "summary_text": summarize(approval), "may_decide": True}


def report_of(call: Caller, rid: str) -> dict:
    row = call.ws.db.get_report(rid)
    if row is None:
        raise HTTPException(404, "No such report")
    return row


@router.get("/reports")
def list_reports(call: Caller = Depends(caller)) -> list[dict]:
    """The reports, newest first."""
    return call.ws.db.list_reports()


@router.get("/reports/{rid}")
async def download_report(rid: str, format: str = "md", call: Caller = Depends(caller)) -> Response:
    """A report as Markdown (format=md) or as PDF (format=pdf). The PDF is drawn from the stored Markdown."""
    row = report_of(call, rid)
    name = reports.slug(row["title"])
    if format == "md":
        body, media = row["markdown"].encode("utf-8"), "text/markdown; charset=utf-8"
    elif format == "pdf":
        try:
            body = await asyncio.to_thread(reports.to_pdf, row["title"], row["markdown"], row["created_at"], row["created_by"])
        except reports.ReportError as exc:
            raise HTTPException(422, str(exc)) from exc
        media = "application/pdf"
    else:
        raise HTTPException(422, "format must be md or pdf")
    call.ws.db.audit(call.who.name, "report.downloaded", {"id": rid, "format": format})
    return Response(body, media_type=media, headers={
        "Content-Disposition": f'attachment; filename="{name}.{format}"', "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff"})


@router.get("/approvals")
def approvals(status: str | None = None, session_id: str | None = None, call: Caller = Depends(caller)) -> list[dict]:
    return [approval_out(call, a) for a in call.ws.db.list_approvals(status, session_id)]


@router.get("/approvals/{aid}")
def approval(aid: str, call: Caller = Depends(caller)) -> dict:
    row = call.ws.db.get_approval(aid)
    if row is None:
        raise HTTPException(404, "No such approval request")
    return approval_out(call, row)


@router.post("/approvals/{aid}/approve")
async def approve(aid: str, body: ApproveIn, call: Caller = Depends(caller)) -> dict:
    return approval_out(call, call.ws.remediation.approve(aid, call.who, body.acknowledge_risk))


@router.post("/approvals/{aid}/reject")
async def reject(aid: str, body: RejectIn, call: Caller = Depends(caller)) -> dict:
    return approval_out(call, call.ws.remediation.reject(aid, call.who, body.note))


@router.post("/approvals/{aid}/rollback")
async def rollback(aid: str, call: Caller = Depends(caller)) -> dict:
    return approval_out(call, call.ws.remediation.rollback(aid, call.who))
