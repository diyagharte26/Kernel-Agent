"""Role profiles: list, read, write and remove them. See ``profiles.py`` for what a profile does."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from ..profiles import ProfileError, parse_profile, template
from .deps import Caller, TextIn, caller

router = APIRouter(prefix="/api")


def profile_out(call: Caller, name: str) -> dict:
    profile = call.ws.profiles.get(name)
    if profile is None:
        raise HTTPException(404, "No such profile")
    known = set(call.ws.skills.skills)
    return {**profile.summary(), "text": profile.text, "missing_skills": [s for s in profile.skills if s not in known],
            "overrides_builtin": profile.source == "user" and call.ws.profiles.builtin(name)}


@router.get("/profiles")
def profiles(call: Caller = Depends(caller)) -> dict:
    ordered = sorted(call.ws.profiles.profiles.values(), key=lambda p: (p.source != "builtin", p.title.lower()))
    return {"profiles": [p.summary() for p in ordered], "errors": call.ws.profiles.errors}


@router.get("/profiles/template")
def profile_template(name: str = "my-role", call: Caller = Depends(caller)) -> dict:
    return {"text": template(name)}


@router.post("/profiles/check")
def check_profile(body: TextIn, call: Caller = Depends(caller)) -> dict:
    """Validate a profile without saving it."""
    profile = parse_profile(body.text, "user")
    known = set(call.ws.skills.skills)
    return {**profile.summary(), "missing_skills": [s for s in profile.skills if s not in known],
            "replaces": profile.name if profile.name in call.ws.profiles.profiles else None}


@router.get("/profiles/{name}")
def profile(name: str, call: Caller = Depends(caller)) -> dict:
    return profile_out(call, name)


@router.post("/profiles")
def save_profile(body: TextIn, call: Caller = Depends(caller)) -> dict:
    saved = call.ws.profiles.save(body.text)
    call.audit("profile.saved", {"name": saved.name})
    return profile_out(call, saved.name)


@router.delete("/profiles/{name}")
def delete_profile(name: str, call: Caller = Depends(caller)) -> dict:
    if not call.ws.profiles.delete(name):
        raise HTTPException(404, "No such profile of your own")
    call.audit("profile.deleted", {"name": name})
    return {"deleted": True, "builtin_restored": call.ws.profiles.get(name) is not None}


__all__ = ["ProfileError", "router"]
