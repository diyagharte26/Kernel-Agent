"""Scheduled tasks: when they run, with whose rights, and where the report goes. And the channels themselves."""
from __future__ import annotations

import time
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from engine import notify
from engine.notify import NotifyError, check_teams_url, to_html
from engine.scheduler import ScheduleError, next_run, when

BASE = {"name": "Nightly RCA", "role": "You are the incident investigator.", "task": "Find out why chronyd drifts", "timezone": "Asia/Kolkata"}
PLAN = {"title": "Restart chronyd", "summary": "Clock is off.", "hosts": ["web1"], "steps": [{"title": "Restart", "command": "systemctl restart chronyd"}]}


def at(text: str, tz: str = "UTC") -> float:
    return datetime.fromisoformat(text).replace(tzinfo=ZoneInfo(tz)).timestamp()


# ── timing ─────────────────────────────────────────────────────────────────

def test_repeated_tasks_follow_the_clock_of_their_time_zone():
    row = {"cron": "30 7 * * 1-5", "timezone": "Asia/Kolkata"}
    friday = at("2026-12-11T07:30", "Asia/Kolkata")
    assert next_run(row, friday) == at("2026-12-14T07:30", "Asia/Kolkata")              # over the weekend
    berlin = {"cron": "0 9 * * *", "timezone": "Europe/Berlin"}                         # 09:00 stays 09:00 when the clocks change
    assert next_run(berlin, at("2026-10-24T09:00", "Europe/Berlin")) == at("2026-10-25T09:00", "Europe/Berlin")
    assert next_run({"cron": "", "timezone": "UTC"}, 0) is None


@pytest.mark.parametrize("fields,message", [
    ({"run_at": 100.0}, "future"), ({}, "future"), ({"run_at": 9e11}, "too far"), ({"cron": "* * * * *"}, "15 minutes"), ({"cron": "0,5 9 * * *"}, "15 minutes"),
    ({"cron": "61 * * * *"}, "not a valid"), ({"cron": "0 0 0 * * *"}, "not a valid"), ({"cron": "@hourly"}, "not a valid"), ({"cron": "0 9 * * *", "timezone": "Mars/Base"}, "time zone")])
def test_times_that_make_no_sense_are_refused(fields, message):
    with pytest.raises(ScheduleError, match=message):
        when({"timezone": "UTC", "cron": "", "run_at": None, **fields}, time.time())


# ── the API ────────────────────────────────────────────────────────────────

def test_a_task_belongs_to_whoever_set_it_up(client, person):
    ann, bob, boss = person("ann"), person("bob"), person("boss", "admin")
    soon = time.time() + 3600
    made = ann("POST", "/api/schedules", {**BASE, "run_at": soon}).json()
    assert made["next_run"] == soon and made["upcoming"] == [soon] and made["owner_id"] == ann.user["id"]
    assert bob("GET", "/api/schedules").json()["schedules"] == [] and bob("DELETE", f"/api/schedules/{made['id']}").status_code == 404
    assert bob("POST", f"/api/schedules/{made['id']}/run").status_code == 404
    assert len(boss("GET", "/api/schedules").json()["schedules"]) == 1
    renamed = boss("PUT", f"/api/schedules/{made['id']}", {**BASE, "run_at": soon, "name": "Other name"}).json()
    assert renamed["owner_id"] == ann.user["id"]
    changed = boss("PUT", f"/api/schedules/{made['id']}", {**BASE, "run_at": soon, "task": "something else"}).json()
    assert changed["owner_id"] == boss.user["id"]                        # who changes what is done lends it their own rights
    paused = boss("PUT", f"/api/schedules/{made['id']}", {**BASE, "cron": "0 6 * * *", "enabled": False}).json()
    assert paused["next_run"] is None and paused["run_at"] is None
    assert client.post("/api/schedules", headers={"Authorization": "Bearer test-token"}, json={**BASE, "run_at": soon}).status_code == 400
    assert ann("POST", "/api/schedules", {**BASE, "run_at": soon, "channels": ["nope"]}).status_code == 422
    assert {t["id"] for t in ann("GET", "/api/schedules").json()["templates"]} >= {"rca", "health"}


# ── runs ───────────────────────────────────────────────────────────────────

def schedule(engine, owner, **fields) -> dict:
    return engine.db.save_schedule(None, {**BASE, "cron": "0 6 * * *", "owner_id": owner, "next_run": time.time() - 5, **fields})


async def run_due(engine) -> int:
    count = engine.platform.scheduler.start_due(time.time())
    await engine.platform.scheduler.drain()
    return count


async def test_a_task_that_is_due_runs_once_in_its_role_and_reports(engine, person, llm, outbox):
    ann = person("ann")
    channel = engine.db.save_channel(None, {"name": "ops", "kind": "email", "config": {"to": ["ops@example.com"]}})
    row = schedule(engine, ann.user["id"], channels=[channel["id"]])
    llm.script = [[("ssh_run", {"hosts": ["web1"], "command": "chronyc tracking"})], [("propose_remediation", PLAN)], "## Root cause\nA **broken** drop-in <script>"]
    assert await run_due(engine) == 1 and await run_due(engine) == 0               # the next time is set before it starts
    [run] = engine.db.list_runs(row["id"])
    assert run["status"] == "done" and run["trigger"] == "time" and run["summary"].startswith("## Root cause") and run["finished_at"]
    assert run["delivered"] == [{"channel": "ops", "ok": True, "error": ""}]
    system = llm.requests[0]["system"]
    assert "You are the incident investigator." in system and "Nobody is reading along" in system and "[SILENT]" not in system
    assert not {"request_host_access", "memory_save", "skill_save"} & set(llm.requests[0]["tools"])
    [mail] = outbox
    assert mail["to"] == ["ops@example.com"] and mail["subject"] == "Nightly RCA" and "<b>broken</b>" in mail["html"] and "<script>" not in mail["html"]
    assert f"#chat={run['chat_id']}" in mail["text"]
    chat = engine.db.get_session(run["chat_id"])
    assert chat["kind"] == "schedule" and engine.db.get_schedule(row["id"])["next_run"] > time.time()
    [plan] = engine.db.list_approvals()                                             # proposed, and waiting for a person
    assert plan["status"] == "pending" and "ann" in plan["requested_by"]


async def test_a_run_has_the_rights_its_owner_has_now(engine, person, llm):
    ann = person("ann", "admin")
    row = schedule(engine, ann.user["id"])

    async def again() -> dict:
        await engine.platform.scheduler.run(row, "manual")
        return engine.db.list_runs(row["id"])[0]

    engine.platform.db.update_user(ann.user["id"], role="viewer")
    assert (await again())["status"] == "refused"
    engine.platform.db.update_user(ann.user["id"], role="admin", disabled=True)
    assert (await again())["status"] == "refused"
    engine.db.delete_user(ann.user["id"])
    row = engine.db.get_schedule(row["id"])
    assert row["owner_id"] is None and "no longer has an account" in (await again())["error"]
    assert llm.requests == []


async def test_when_only_findings_are_wanted_a_clean_result_is_kept_quiet(engine, person, llm, outbox):
    channel = engine.db.save_channel(None, {"name": "ops", "kind": "email", "config": {"to": ["ops@example.com"]}})
    row = schedule(engine, person("ann").user["id"], notify="findings", channels=[channel["id"]])
    llm.script = ["[SILENT]", "node2 is down"]
    await run_due(engine)
    [run] = engine.db.list_runs(row["id"])
    assert run["status"] == "nothing" and outbox == [] and engine.db.list_sessions() == []
    assert "[SILENT]" in llm.requests[0]["system"]
    await engine.platform.scheduler.run(row, "manual")
    assert outbox[-1]["text"].startswith("node2 is down")


async def test_failures_are_reported_and_late_runs_are_not_made_up_for(engine, person, llm, outbox):
    ann = person("ann").user["id"]
    channel = engine.db.save_channel(None, {"name": "ops", "kind": "email", "config": {"to": ["ops@example.com"]}})

    def down(_request):
        raise RuntimeError("boom")

    llm.script = [down]
    row = schedule(engine, ann, channels=[channel["id"]])
    await run_due(engine)
    assert engine.db.list_runs(row["id"])[0]["status"] == "failed" and outbox[-1]["subject"] == "Failed: Nightly RCA"
    missed = schedule(engine, ann, next_run=time.time() - 5 * 3600)
    once = schedule(engine, ann, cron="", run_at=time.time() - 3600, next_run=time.time() - 3600)
    await run_due(engine)
    assert "Missed" in engine.db.list_runs(missed["id"])[0]["error"]
    assert engine.db.list_runs(once["id"])[0]["status"] == "done" and engine.db.get_schedule(once["id"])["enabled"] is False
    engine.db.add_run(row["id"], "time")
    assert engine.db.add_run(row["id"], "time") is None                             # never twice at the same time
    assert engine.platform.db.interrupt_runs() == 1 and engine.db.list_runs(row["id"])[0]["status"] == "interrupted"


async def test_a_run_that_takes_too_long_is_stopped(engine, person, ssh, llm):
    engine.platform.settings.schedule_timeout = 0.2
    ssh.delay = 5
    llm.script = [[("ssh_run", {"hosts": ["web1"], "command": "uptime"})]]
    row = schedule(engine, person("ann").user["id"])
    started = time.monotonic()
    await run_due(engine)
    assert time.monotonic() - started < 3 and engine.db.list_runs(row["id"])[0]["status"] == "failed"


# ── channels ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("url", ["http://x.webhook.office.com/a", "https://evil.example/hook", "https://webhook.office.com.evil.example/", "https://u:p@x.webhook.office.com/", "https://127.0.0.1/"])
def test_a_teams_channel_can_only_point_at_teams(url):
    with pytest.raises(NotifyError):
        check_teams_url(url)


def test_channels_are_kept_without_showing_the_webhook(person, engine):
    boss = person("boss", "admin")
    hook = "https://prod-1.westeurope.logic.azure.com/workflows/abc?sig=SECRET"
    made = boss("POST", "/api/channels", {"name": "Teams", "kind": "teams", "webhook": hook}).json()
    assert made["has_webhook"] and "SECRET" not in boss("GET", "/api/channels").text and "SECRET" not in str(engine.db.get_channel(made["id"]))
    assert boss("PUT", f"/api/channels/{made['id']}", {"name": "Teams", "kind": "teams", "on_approval": True}).json()["on_approval"]
    assert engine.box.decrypt(engine.db.get_channel(made["id"])["secret_enc"]) == hook
    assert boss("POST", "/api/channels", {"name": "Teams", "kind": "email", "to": ["a@example.com"]}).status_code == 409
    assert boss("POST", "/api/channels", {"name": "x", "kind": "email", "to": ["a@example.com\nBcc: b@example.com"]}).status_code == 422
    row = schedule(engine, boss.user["id"], channels=[made["id"]])
    boss("DELETE", f"/api/channels/{made['id']}")
    assert engine.db.get_schedule(row["id"])["channels"] == []


async def test_a_waiting_plan_is_announced_to_the_channels_that_asked_for_it(engine, outbox):
    from conftest import ALICE
    engine.db.save_channel(None, {"name": "a", "kind": "email", "config": {"to": ["a@example.com"]}, "on_approval": True})
    engine.db.save_channel(None, {"name": "b", "kind": "email", "config": {"to": ["b@example.com"]}})
    engine.remediation.propose(None, PLAN, ALICE)
    await engine.remediation.drain()
    assert [m["to"] for m in outbox] == [["a@example.com"]] and outbox[0]["subject"].startswith("Approval needed")


async def test_teams_gets_a_card_and_an_error_is_reported(monkeypatch):
    import httpx
    seen = []

    def answer(request):
        seen.append(request)
        return httpx.Response(202 if len(seen) == 1 else 410, text="gone")

    monkeypatch.setattr(notify.net, "client", lambda **kw: httpx.AsyncClient(transport=httpx.MockTransport(answer)))
    url = "https://prod-1.westeurope.logic.azure.com/workflows/abc"
    await notify.post_teams(url, "Title", "Body", "https://sys.example/#chat=1")
    assert b"AdaptiveCard" in seen[0].content and b"Action.OpenUrl" in seen[0].content
    with pytest.raises(NotifyError, match="410"):
        await notify.post_teams(url, "Title", "Body")


def test_a_password_for_the_mail_server_is_encrypted_and_stays_with_that_server(engine):
    mailer, db = engine.platform.mailer, engine.platform.db
    mailer.save("mail.example.com", 587, "starttls", "u", "a@example.com", "pa55word")
    assert "pa55word" not in str(db.get_setting("mail"))
    mailer.save("mail.example.com", 465, "tls", "u", "a@example.com", None)
    assert engine.box.decrypt(db.get_setting("mail")["secret_enc"]) == "pa55word"
    mailer.save("collector.example.com", 465, "tls", "u", "a@example.com", None)
    assert db.get_setting("mail")["secret_enc"] == ""
    with pytest.raises(NotifyError, match="encrypted"):
        mailer.save("mail.example.com", 25, "none", "u", "a@example.com", "pa55word")


def test_a_report_becomes_harmless_html():
    page = to_html("# Findings\n- **node1** down\n- ok\n\n| Host | State |\n|---|---|\n| <img src=x onerror=alert(1)> | `bad` |")
    assert "<h3>Findings</h3>" in page and page.count("<li>") == 2 and "<img" not in page and "<code>bad</code>" in page and "---" not in page
