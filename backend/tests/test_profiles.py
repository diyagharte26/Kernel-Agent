"""Role profiles: the built-in ones, your own, and the tool limits KernelAgent enforces for a role."""
from __future__ import annotations

import io
import json
import time

import pytest
from conftest import ALICE
from rich.console import Console

from kernelagent import cli
from kernelagent.profiles import CHANGES, Profile, ProfileError, ProfileLibrary, parse_profile, template
from kernelagent.tools import Turn

AUTH = {"Authorization": "Bearer test-token"}
BUILTIN = {"rca-investigator", "cluster-doctor", "patch-manager", "security-auditor", "capacity-planner", "oncall-sre"}
PLAN = {"title": "Restart chronyd", "summary": "Clock is off.", "hosts": ["web1"],
        "steps": [{"title": "Restart", "command": "systemctl restart chronyd", "rollback_command": "systemctl stop chronyd"}]}


def profile_text(name: str = "night-watch", title: str = "Night Watch", read_only: bool = False, deny: str = "[]",
                 description: str = "Looks over the fleet at night and reports what it finds.") -> str:
    return (f"---\nname: {name}\ntitle: {title}\ndescription: {description}\nread_only: {str(read_only).lower()}\n"
            f"deny_tools: {deny}\nskills: [service-triage, no-such-runbook]\nstarters:\n  - Anything odd tonight?\n---\n"
            "You watch the fleet at night. Report what is wrong, with the evidence for each point.\n")


def names(engine, turn: Turn) -> set[str]:
    return {spec.name for spec in engine.toolbox.specs(turn)}


# ── the library ────────────────────────────────────────────────────────────

def test_the_built_in_profiles_load_without_errors(engine):
    assert set(engine.profiles.profiles) == BUILTIN
    assert engine.profiles.errors == {}
    for profile in engine.profiles.profiles.values():
        assert profile.source == "builtin" and profile.title and profile.instructions
        assert set(profile.skills) <= set(engine.skills.skills), profile.name       # every runbook a built-in role names exists
    assert engine.profiles.get("rca-investigator").read_only


@pytest.mark.parametrize("text,message", [
    ("no frontmatter here, only text that is long enough", "frontmatter"),
    ("---\nname: Bad Name\ndescription: A description that is long enough.\n---\nInstructions that are long enough to pass.\n", "'name'"),
    ("---\nname: x\ndescription: A description that is long enough.\n---\nInstructions that are long enough to pass.\n", "'name'"),
    ("---\nname: ok-name\ndescription: short\n---\nInstructions that are long enough to pass.\n", "'description'"),
    ("---\nname: ok-name\ndescription: A description that is long enough.\n---\ntoo short\n", "instructions"),
    ("---\n- a list\n---\nInstructions that are long enough to pass.\n", "mapping"),
    ("---\nname: ok-name\ndescription: A description that is long enough.\ndeny_tools: ssh_run\n---\nInstructions that are long enough to pass.\n", "deny_tools"),
])
def test_a_profile_that_cannot_be_used_is_refused(text, message):
    with pytest.raises(ProfileError, match=message):
        parse_profile(text)


def test_the_template_is_a_valid_profile():
    profile = parse_profile(template("my-role"), "user")
    assert profile.name == "my-role" and profile.read_only and profile.source == "user"


def test_a_broken_file_is_reported_and_the_others_still_load(tmp_path):
    builtin, mine = tmp_path / "builtin", tmp_path / "mine"
    builtin.mkdir()
    mine.mkdir()
    (builtin / "good.md").write_text(profile_text("good-one", "Good One"))
    (mine / "broken.md").write_text("---\nname: Broken\n---\n")
    library = ProfileLibrary(builtin, mine)
    assert set(library.profiles) == {"good-one"} and "broken.md" in library.errors


def test_your_profile_replaces_a_built_in_one_and_removing_it_brings_that_back(engine):
    original = engine.profiles.get("rca-investigator")
    mine = engine.profiles.save(profile_text("rca-investigator", "My RCA"))
    assert mine.source == "user" and engine.profiles.get("rca-investigator").title == "My RCA"
    assert (engine.settings.user_profiles_dir / "rca-investigator.md").is_file()
    assert engine.profiles.delete("rca-investigator") is True
    restored = engine.profiles.get("rca-investigator")
    assert restored.source == "builtin" and restored.title == original.title
    with pytest.raises(ProfileError, match="built in"):
        engine.profiles.delete("rca-investigator")
    assert engine.profiles.delete("never-existed") is False
    assert engine.profiles.require("") is None
    with pytest.raises(ProfileError, match="no profile called"):
        engine.profiles.require("never-existed")


# ── what a role may do: enforced by KernelAgent, not by the model ──────────

async def test_a_read_only_role_cannot_propose_a_change_even_when_the_model_asks(engine):
    profile = engine.profiles.get("rca-investigator")
    sid = engine.db.create_session(profile="rca-investigator")["id"]
    engine.mlm.save("https://mlm.example.test", "admin", "secret", True, None)     # offers propose_action and the MLM tools
    turn = Turn(ALICE, sid, profile=profile)
    offered = names(engine, turn)
    assert not set(CHANGES) & offered and {"ssh_run", "report_save", "mlm_api_call"} <= offered
    assert set(CHANGES) <= names(engine, Turn(ALICE, sid))                          # without a role they are there

    text, meta = await engine.toolbox.call("propose_remediation", PLAN, turn)
    assert meta == {"error": True, "refused": True}
    assert text.startswith("Refused: propose_remediation is not available in the role RCA Investigator")
    text, meta = await engine.toolbox.call("propose_action", {"title": "Sync", "summary": "Sync the channel", "steps": [
        {"title": "sync", "method": "channel.software.syncRepo", "params": {"channelLabel": "sles15"}}]}, turn)
    assert meta == {"error": True, "refused": True}
    assert engine.db.list_approvals() == []
    refused = engine.db.list_audit()[0]
    assert refused["action"] == "tool.refused" and refused["detail"]["profile"] == "RCA Investigator"
    text, meta = await engine.toolbox.call("request_host_access", {"host": "db9"}, turn)
    assert meta["refused"]


async def test_deny_tools_takes_tools_away_by_pattern(engine, ssh):
    engine.profiles.save(profile_text(deny='["ssh_*", "mcp_trento_*"]'))
    profile = engine.profiles.get("night-watch")
    assert profile.denies("ssh_run") and profile.denies("mcp_trento_get_checks") and not profile.denies("mcp_loki_query")
    assert not profile.denies("propose_remediation")                                # not read-only
    turn = Turn(ALICE, "s1", profile=profile)
    offered = names(engine, turn)
    assert "ssh_run" not in offered and "propose_remediation" in offered
    text, meta = await engine.toolbox.call("ssh_run", {"hosts": ["web1"], "command": "uptime"}, turn)
    assert meta["refused"] and "Night Watch" in text and ssh.calls == []


def test_the_role_becomes_part_of_the_system_prompt(engine):
    profile = engine.profiles.get("rca-investigator")
    prompt = engine.agent.system_prompt(Turn(ALICE, "s1", profile=profile))
    assert "# Your role: RCA Investigator" in prompt and "read-only" in prompt and "rca-report" in prompt
    assert "# Your role:" not in engine.agent.system_prompt(Turn(ALICE, "s2"))
    unknown = Profile("x-role", "X Role", "A role for this test only.", "Do the work of this test.", skills=["no-such-runbook"])
    assert "no-such-runbook" not in unknown.prompt(set(engine.skills.skills))


# ── chats in a role, over the API ──────────────────────────────────────────

def chat(client, sid: str, message: str) -> list[dict]:
    reply = client.post(f"/api/sessions/{sid}/chat", headers=AUTH, json={"message": message})
    assert reply.status_code == 200
    return [json.loads(line[6:]) for line in reply.text.splitlines() if line.startswith("data: ")]


def test_a_chat_in_a_role_is_told_its_role_and_offered_only_its_tools(client, engine, llm):
    made = client.post("/api/sessions", headers=AUTH, json={"profile": "rca-investigator"})
    assert made.status_code == 200 and made.json()["profile"] == "rca-investigator"
    sid = made.json()["id"]
    llm.script = ["Looking into it."]
    assert chat(client, sid, "why did node1 reboot?")[-1]["type"] == "done"
    first = llm.requests[0]
    assert "# Your role: RCA Investigator" in first["system"]
    assert "propose_remediation" not in first["tools"] and "request_host_access" not in first["tools"] and "ssh_run" in first["tools"]


def test_the_role_of_a_chat_is_checked_and_can_be_changed_or_taken_away(client, engine, llm):
    unknown = client.post("/api/sessions", headers=AUTH, json={"profile": "no-such-role"})
    assert unknown.status_code == 422 and "no-such-role" in unknown.json()["detail"]
    plain = client.post("/api/sessions", headers=AUTH)                               # no body: a chat without a role
    assert plain.status_code == 200 and plain.json()["profile"] == ""
    sid = plain.json()["id"]
    changed = client.patch(f"/api/sessions/{sid}", headers=AUTH, json={"profile": "cluster-doctor"})
    assert changed.status_code == 200 and changed.json()["profile"] == "cluster-doctor"
    assert client.patch(f"/api/sessions/{sid}", headers=AUTH, json={"profile": "nope"}).status_code == 422
    assert engine.db.get_session(sid)["profile"] == "cluster-doctor"
    renamed = client.patch(f"/api/sessions/{sid}", headers=AUTH, json={"title": "Cluster check"}).json()
    assert renamed["title"] == "Cluster check" and renamed["profile"] == "cluster-doctor"        # a rename keeps the role
    cleared = client.patch(f"/api/sessions/{sid}", headers=AUTH, json={"profile": ""})
    assert cleared.status_code == 200 and cleared.json()["profile"] == ""
    assert any(e["action"] == "chat.profile" for e in engine.db.list_audit())
    llm.script = ["ok"]
    chat(client, sid, "hello")
    assert "# Your role:" not in llm.requests[0]["system"] and "propose_remediation" in llm.requests[0]["tools"]


def test_a_chat_whose_profile_was_removed_runs_without_a_role(client, engine, llm):
    engine.profiles.save(profile_text(read_only=True))
    sid = client.post("/api/sessions", headers=AUTH, json={"profile": "night-watch"}).json()["id"]
    assert client.delete("/api/profiles/night-watch", headers=AUTH).json() == {"deleted": True, "builtin_restored": False}
    llm.script = ["ok"]
    chat(client, sid, "hello")
    assert "# Your role:" not in llm.requests[0]["system"] and "propose_remediation" in llm.requests[0]["tools"]


# ── the profiles API ───────────────────────────────────────────────────────

def test_profiles_are_listed_read_written_and_removed_over_the_api(client, engine):
    listed = client.get("/api/profiles", headers=AUTH).json()
    assert {p["name"] for p in listed["profiles"]} == BUILTIN and listed["errors"] == {}
    assert all(p["source"] == "builtin" for p in listed["profiles"])
    one = client.get("/api/profiles/rca-investigator", headers=AUTH).json()
    assert one["title"] == "RCA Investigator" and one["read_only"] and one["text"].startswith("---") and one["missing_skills"] == []
    assert client.get("/api/profiles/nope", headers=AUTH).status_code == 404

    text = client.get("/api/profiles/template", headers=AUTH, params={"name": "night-watch"}).json()["text"]
    assert parse_profile(text).name == "night-watch"
    checked = client.post("/api/profiles/check", headers=AUTH, json={"text": profile_text()}).json()
    assert checked["name"] == "night-watch" and checked["replaces"] is None and checked["missing_skills"] == ["no-such-runbook"]
    assert client.post("/api/profiles/check", headers=AUTH, json={"text": "nonsense"}).status_code == 422

    saved = client.post("/api/profiles", headers=AUTH, json={"text": profile_text()})
    assert saved.status_code == 200
    assert saved.json()["source"] == "user" and saved.json()["overrides_builtin"] is False
    assert "night-watch" in {p["name"] for p in client.get("/api/profiles", headers=AUTH).json()["profiles"]}
    assert client.get("/api/profiles/night-watch", headers=AUTH).json()["starters"] == ["Anything odd tonight?"]
    assert client.post("/api/profiles", headers=AUTH, json={"text": "---\nname: Bad\n---\n"}).status_code == 422

    override = client.post("/api/profiles", headers=AUTH, json={"text": profile_text("rca-investigator", "My RCA")}).json()
    assert override["overrides_builtin"] is True and override["title"] == "My RCA"
    assert client.delete("/api/profiles/rca-investigator", headers=AUTH).json() == {"deleted": True, "builtin_restored": True}
    assert client.get("/api/profiles/rca-investigator", headers=AUTH).json()["title"] == "RCA Investigator"
    assert client.delete("/api/profiles/rca-investigator", headers=AUTH).status_code == 422       # a built-in one stays
    assert client.delete("/api/profiles/night-watch", headers=AUTH).json()["deleted"] is True
    assert client.delete("/api/profiles/night-watch", headers=AUTH).status_code == 404
    assert client.get("/api/profiles").status_code == 401
    actions = [e["action"] for e in engine.db.list_audit()]
    assert "profile.saved" in actions and "profile.deleted" in actions


# ── scheduled tasks in a role ──────────────────────────────────────────────

async def test_a_scheduled_task_runs_a_chat_in_its_profile(client, engine, llm):
    saved = client.post("/api/schedules", headers=AUTH, json={
        "name": "Nightly RCA", "profile": "rca-investigator", "task": "Find out why chronyd drifts", "cron": "0 6 * * *"})
    assert saved.status_code == 200 and saved.json()["profile"] == "rca-investigator"
    row = engine.db.get_schedule(saved.json()["id"])
    llm.script = [[("propose_remediation", PLAN)], "## Root cause\nchronyd was stopped."]
    await engine.scheduler.run(row, "manual")
    [run] = engine.db.list_runs(row["id"])
    assert run["status"] == "done"
    session = engine.db.get_session(run["chat_id"])
    assert session["kind"] == "schedule" and session["profile"] == "rca-investigator"
    assert "# Your role: RCA Investigator" in llm.requests[0]["system"] and "propose_remediation" not in llm.requests[0]["tools"]
    assert engine.db.list_approvals() == []


async def test_a_scheduled_run_may_not_ask_for_a_login(engine):
    text, meta = await engine.toolbox.call("request_host_access", {"host": "db9"}, Turn(ALICE, "s1", unattended=True))
    assert meta["refused"] and "scheduled run" in text


def test_a_task_due_now_in_a_removed_profile_is_refused(engine):
    engine.profiles.save(profile_text())
    row = engine.db.save_schedule(None, {"name": "x", "profile": "night-watch", "task": "look around", "cron": "0 6 * * *",
                                         "timezone": "UTC", "next_run": time.time() - 5})
    engine.profiles.delete("night-watch")
    assert "no longer exists" in engine.scheduler._refusal(row)


# ── the CLI ────────────────────────────────────────────────────────────────

@pytest.fixture
def run(client, monkeypatch):
    api = cli.Api("http://testserver", "test-token")
    api.http = client
    client.headers.update(AUTH)

    def invoke(*argv: str) -> tuple[int, str]:
        buffer = io.StringIO()
        monkeypatch.setattr(cli, "out", Console(file=buffer, width=200, highlight=False, markup=False))
        try:
            code = cli.dispatch(api, cli.build_parser().parse_args(list(argv)))
        except cli.CliError as exc:
            return 1, buffer.getvalue() + str(exc)
        return code, buffer.getvalue()

    return invoke


def test_the_cli_lists_adds_and_uses_profiles(run, engine, llm, tmp_path):
    code, text = run("profiles", "list")
    assert code == 0 and "rca-investigator" in text and "--profile" in text
    assert "RCA Investigator" in run("profiles", "show", "rca-investigator")[1]
    assert run("profiles", "new", "night-watch", "--dir", str(tmp_path))[0] == 0
    (tmp_path / "night-watch.md").write_text(profile_text())
    code, text = run("profiles", "add", str(tmp_path / "night-watch.md"))
    assert code == 0 and "night-watch" in text and "no-such-runbook" in text
    assert engine.profiles.get("night-watch").source == "user"

    llm.script = ["On it."]
    assert run("chat", "--profile", "RCA Investigator", "-m", "why did node1 reboot?")[0] == 0        # by title too
    assert engine.db.list_sessions()[0]["profile"] == "rca-investigator"
    assert "# Your role: RCA Investigator" in llm.requests[0]["system"]
    code, text = run("chat", "--profile", "nope", "-m", "x")
    assert code == 1 and "No profile is called nope" in text

    code, text = run("profiles", "remove", "night-watch")
    assert code == 0 and "Removed night-watch" in text and engine.profiles.get("night-watch") is None


def test_the_name_set_in_settings_is_what_the_audit_log_records(client, engine):
    retention = client.get("/api/settings", headers=AUTH).json()["retention"]
    client.put("/api/settings/retention", headers=AUTH, json=retention)
    assert engine.db.list_audit(1)[0]["actor"] == "you"
    assert client.patch("/api/me", headers=AUTH, json={"name": "  Dana   Ops "}).json()["name"] == "Dana Ops"
    client.put("/api/settings/retention", headers=AUTH, json=retention)
    assert engine.db.list_audit(1)[0]["actor"] == "Dana Ops"
