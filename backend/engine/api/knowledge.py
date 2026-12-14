"""What the agent knows: skills, documentation, notes and past incidents."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from ..memory import LIMITS
from ..policy import classify
from ..skills import SkillError, parse_skill, review, template
from .deps import Caller, TextIn, need

router = APIRouter(prefix="/api")


@router.get("/skills")
def skills(call: Caller = Depends(need("read"))) -> dict:
    ws = call.ws
    usage = ws.db.skill_usage()
    ordered = sorted(ws.skills.skills.values(), key=lambda s: (s.category, s.name))
    return {"skills": [{**s.summary(), "views": usage.get(s.name, {}).get("views", 0),
                        "last_used": usage.get(s.name, {}).get("last_used")} for s in ordered],
            "errors": ws.skills.errors if call.who.can("knowledge") else {}}


def notes_on(call: Caller, skill) -> list[str]:
    def refusal(command: str) -> str | None:
        verdict = classify(command, call.ws.inventory.extra_readonly_commands)
        return None if verdict.read_only else (verdict.reason or verdict.kind)
    return review(skill, refusal)


@router.get("/skills/template")
def skill_template(name: str = "my-runbook", call: Caller = Depends(need("read"))) -> dict:
    return {"text": template(name)}


@router.post("/skills/check")
def check_skill(body: TextIn, call: Caller = Depends(need("read"))) -> dict:
    """Validate a SKILL.md without saving it: what it is called, what it would replace, what to fix."""
    parsed = parse_skill(body.text, "user")
    existing = call.ws.skills.get(parsed.name)
    return {**parsed.summary(), "replaces": existing.source if existing else None, "warnings": notes_on(call, parsed)}


@router.get("/skills/{name}")
def skill(name: str, call: Caller = Depends(need("read"))) -> dict:
    found = call.ws.skills.get(name)
    if found is None:
        raise HTTPException(404, "No such skill")
    return {**found.summary(), "body": found.body, "text": call.ws.skills.text(found)}


@router.post("/skills")
def save_skill(body: TextIn, call: Caller = Depends(need("knowledge"))) -> dict:
    saved = call.ws.skills.save_user_skill(body.text)
    call.audit("skill.saved", {"name": saved.name})
    return {**saved.summary(), "warnings": notes_on(call, saved)}


@router.delete("/skills/{name}")
def delete_skill(name: str, call: Caller = Depends(need("knowledge"))) -> dict:
    if not call.ws.skills.delete_skill(name):
        raise HTTPException(409, "Only operator-added and learned skills can be deleted")
    call.ws.db.forget_skill(name)
    call.audit("skill.deleted", {"name": name})
    return {"deleted": True}


@router.get("/kb/status")
def kb_status(call: Caller = Depends(need("read"))) -> dict:
    return call.ws.kb.status()


@router.get("/kb/search")
def kb_search(q: str, product: str | None = None, limit: int = 8, call: Caller = Depends(need("read"))) -> list[dict]:
    return call.ws.kb.search(q[:500], product, max(1, min(limit, 50)))


@router.get("/memory")
def memory(call: Caller = Depends(need("read"))) -> dict:
    """The notes on the environment, and what is kept about the person who asks (nobody else can read those)."""
    ws = call.ws
    return {"text": ws.memory.read(), "limit": LIMITS["environment"], "personal": ws.memory.read("user", call.who.user_id),
            "personal_limit": LIMITS["user"], "has_personal": call.who.user_id is not None}


@router.put("/memory")
def save_memory(body: TextIn, call: Caller = Depends(need("knowledge"))) -> dict:
    call.ws.memory.write(body.text)
    call.audit("memory.edited", {"target": "environment"})
    return {"saved": True}


@router.put("/memory/personal")
def save_personal_memory(body: TextIn, call: Caller = Depends(need("read"))) -> dict:
    if call.who.user_id is None:
        raise HTTPException(400, "The engine token is not a person. Sign in with an account for this")
    call.ws.memory.write(body.text, "user", call.who.user_id)
    return {"saved": True}


@router.get("/incidents")
def incidents(q: str = "", limit: int = 100, call: Caller = Depends(need("read"))) -> dict:
    ws, limit = call.ws, max(1, min(limit, 200))
    found = ws.incidents.search(q[:500], limit) if q.strip() else ws.db.list_incidents(limit)
    return {"incidents": found, "total": ws.db.count_incidents(), "auto_learn": ws.settings.auto_learn}


@router.delete("/incidents/{incident_id}")
def delete_incident(incident_id: str, call: Caller = Depends(need("knowledge"))) -> dict:
    if not call.ws.db.delete_incident(incident_id):
        raise HTTPException(404, "No such incident")
    call.audit("incident.deleted", {"id": incident_id})
    return {"deleted": True}


__all__ = ["SkillError", "router"]
