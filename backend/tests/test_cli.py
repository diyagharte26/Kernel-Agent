"""The terminal client and the skill-authoring routes it shares with the web UI.

The CLI is driven through its real argument parser and dispatcher against the real app (in-process HTTP),
with the scripted SSH executor and model from conftest.
"""
from __future__ import annotations

import io

import pytest
from fastapi.testclient import TestClient
from rich.console import Console

from engine import cli
from engine.app import create_app
from engine.skills import diagnose_commands, parse_skill, template

AUTH = {"Authorization": "Bearer test-token"}
PLAN = {"title": "Restart chronyd", "summary": "Clock is off.", "hosts": ["web1"],
        "steps": [{"title": "Restart", "command": "systemctl restart chronyd", "verify_command": "systemctl is-active chronyd",
                   "rollback_command": "systemctl stop chronyd"}]}


@pytest.fixture
def client(engine):
    with TestClient(create_app(engine)) as c:
        yield c


@pytest.fixture
def run(client, monkeypatch):
    """Run one CLI command line; returns (exit code, what was printed)."""
    api = cli.Api("http://testserver", "test-token", "tester")
    api.http = client
    client.headers.update({**AUTH, "X-Operator": "tester"})

    def invoke(*argv: str) -> tuple[int, str]:
        buffer = io.StringIO()
        monkeypatch.setattr(cli, "out", Console(file=buffer, width=200, highlight=False, markup=False))
        try:
            code = cli.dispatch(api, cli.build_parser().parse_args(list(argv)))
        except cli.CliError as exc:
            return 1, buffer.getvalue() + str(exc)
        return code, buffer.getvalue()

    return invoke


# ── skills: template, check, warnings ────────────────────────────────────────

def test_template_is_a_valid_skill_whose_checks_pass_the_policy(client):
    text = client.get("/api/skills/template", headers=AUTH, params={"name": "disk-latency"}).json()["text"]
    skill = parse_skill(text)
    assert skill.name == "disk-latency" and len(diagnose_commands(skill.body)) == 2
    checked = client.post("/api/skills/check", headers=AUTH, json={"text": text}).json()
    assert checked["warnings"] == [] and checked["replaces"] is None
    assert client.get("/api/skills/template", headers=AUTH, params={"name": "Bad Name"}).status_code == 422
    assert client.get("/api/skills/template").status_code == 401


def test_check_reports_what_a_skill_replaces_and_which_commands_need_approval(client, engine):
    text = template("sles-patching").replace("journalctl -u {service} -n 50 --no-pager", "systemctl restart {service}")
    checked = client.post("/api/skills/check", headers=AUTH, json={"text": text}).json()
    assert checked["replaces"] == "builtin"
    assert len(checked["warnings"]) == 1 and "systemctl restart {service}" in checked["warnings"][0]
    assert engine.skills.get("sles-patching").source == "builtin"          # checking saves nothing
    assert client.post("/api/skills/check", headers=AUTH, json={"text": "no frontmatter"}).status_code == 422


def test_saving_a_skill_returns_the_same_warnings_and_its_text_can_be_read_back(client):
    text = template("my-checks").replace("## Diagnose", "## Checks")
    saved = client.post("/api/skills", headers=AUTH, json={"text": text}).json()
    assert saved["source"] == "user" and "no '## Diagnose' section" in saved["warnings"][0]
    assert client.get("/api/skills/my-checks", headers=AUTH).json()["text"] == text
    assert client.post("/api/skills", headers=AUTH, json={"text": text + "x" * 30000}).status_code == 422


# ── the CLI ──────────────────────────────────────────────────────────────────

def test_status_and_lists(run):
    code, text = run("status")
    assert code == 0 and "none connected" in text and "Hosts" in text
    code, text = run("hosts", "list")
    assert "node1" in text and "s3cr3t-pw" not in text
    code, text = run("skills", "list", "--source", "builtin")
    assert "sles-patching" in text and "built in" in text
    assert run("approvals")[1].strip() == "Nothing is waiting for approval"


def test_a_skill_goes_from_template_to_installed_to_removed(run, tmp_path, engine):
    code, text = run("skills", "new", "disk-latency", "-o", str(tmp_path))
    file = tmp_path / "disk-latency" / "SKILL.md"
    assert code == 0 and file.is_file()
    assert run("skills", "new", "disk-latency", "-o", str(tmp_path))[0] == 1           # never overwrites your file

    file.write_text(file.read_text().replace("systemctl status {service} --no-pager", "systemctl restart {service}"))
    code, text = run("skills", "add", str(file), "--check")
    assert code == 0 and "valid skill" in text and "cannot run this Diagnose command" in text
    assert engine.skills.get("disk-latency") is None

    code, text = run("skills", "add", str(tmp_path / "disk-latency"))                  # a folder works too
    assert code == 0 and "Saved disk-latency" in text and "cannot run this Diagnose command" in text
    assert "disk-latency" in engine.agent.system_prompt()
    assert "Read-only checks, one command per line" in run("skills", "show", "disk-latency")[1]

    assert run("skills", "remove", "disk-latency")[0] == 0 and engine.skills.get("disk-latency") is None
    code, text = run("skills", "remove", "sles-patching")
    assert code == 1 and "Only operator-added and learned skills" in text
    assert run("skills", "add", str(tmp_path / "missing.md"))[0] == 1


def test_one_shot_chat_prints_commands_and_leaves_the_plan_waiting(run, llm, ssh, engine):
    ssh.on("chronyc tracking", stdout="Leap status     : Not synchronised")
    llm.script = [[("ssh_run", {"hosts": ["web1"], "command": "chronyc tracking"}), ("ssh_run", {"hosts": ["web1"], "command": "rm -rf /"})],
                  [("propose_remediation", PLAN)], "The plan is waiting."]
    code, text = run("chat", "-m", "check the clock on web1")
    assert code == 0
    assert "ssh_run web1 $ chronyc tracking done" in text and "ssh_run web1 $ rm -rf / refused" in text
    assert "The plan is waiting." in text and "waits for approval: ./syspilot approvals approve" in text
    assert ssh.commands("web1") == ["chronyc tracking"]                                # nothing changed, nothing refused ran

    plan = engine.db.list_approvals("pending")[0]
    assert plan["id"] in run("approvals", "list")[1]
    shown = run("approvals", "show", plan["id"])[1]
    assert "$ systemctl restart chronyd" in shown and "undo $ systemctl stop chronyd" in shown


def test_approve_runs_the_plan_and_rollback_undoes_it(run, llm, ssh, engine, client):
    llm.script = [[("propose_remediation", PLAN)], "Waiting."]
    run("chat", "-m", "fix the clock")
    plan_id = engine.db.list_approvals("pending")[0]["id"]

    code, text = run("approvals", "approve", plan_id, "--yes")
    assert code == 0 and f"Plan {plan_id} is applied" in text
    assert ssh.commands("web1") == ["systemctl restart chronyd", "systemctl is-active chronyd"]
    assert engine.db.get_approval(plan_id)["decided_by"] == "tester (engine token)"

    code, text = run("approvals", "rollback", plan_id, "--yes")
    assert code == 0 and "rolled back" in text and ssh.commands("web1")[-1] == "systemctl stop chronyd"
    assert run("approvals", "approve", plan_id, "--yes")[0] == 1                       # a decided plan cannot be approved again


def test_a_high_risk_plan_is_never_approved_unattended(run, llm, ssh, engine):
    risky = {**PLAN, "title": "Reboot web1", "steps": [{"title": "Reboot", "command": "systemctl reboot"}]}
    llm.script = [[("propose_remediation", risky)], "Waiting."]
    run("chat", "-m", "reboot web1")
    plan = engine.db.list_approvals("pending")[0]
    assert plan["risk"] == "high"
    code, text = run("approvals", "approve", plan["id"], "--yes")
    assert code == 1 and "high-risk" in text and ssh.commands("web1") == []
    assert run("approvals", "reject", plan["id"], "-m", "not today")[0] == 0
    assert engine.db.get_approval(plan["id"])["status"] == "rejected"


def test_secrets_come_from_the_environment_never_from_arguments(run, monkeypatch, engine):
    monkeypatch.setenv("LAB_PASSWORD", "from-env-pw")
    code, text = run("hosts", "add", "db9", "192.0.2.9", "--auth", "password", "--secret-env", "LAB_PASSWORD", "--tag", "db")
    assert code == 0 and "Saved db9" in text and "from-env-pw" not in text
    assert engine.inventory.hosts["db9"].tags == ["db"]
    monkeypatch.delenv("LAB_PASSWORD")
    assert run("hosts", "add", "db10", "192.0.2.10", "--auth", "password", "--secret-env", "LAB_PASSWORD")[0] == 1
    options = {action.dest for action in cli.build_parser()._subparsers._group_actions[0].choices["hosts"]._subparsers._group_actions[0].choices["add"]._actions}
    assert "password" not in options and "secret" not in options
    assert run("hosts", "remove", "db9")[0] == 0 and "db9" not in engine.inventory.hosts


def test_engine_text_is_never_interpreted_as_terminal_markup(run, llm):
    llm.script = ["Use the [bold red]flag[/bold red] and see [link=http://example.com]this[/link]."]
    text = run("chat", "-m", "hi")[1]
    assert "[bold red]flag[/bold red]" in text


def test_sign_in_link_and_engine_address():
    assert cli.sign_in_link("http://127.0.0.1:8010", "abc") == "http://127.0.0.1:8010/#token=abc"
    assert cli.tool_summary("ssh_run", {"hosts": ["a", "b"], "command": "uptime"}) == "a, b $ uptime"
    assert cli.result_label({"error": True, "refused": True}) == ("refused", "yellow")
