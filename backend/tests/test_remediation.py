from __future__ import annotations

import pytest

from kernelagent.remediation import PlanError, summarize
from conftest import ALICE


def plan(**overrides) -> dict:
    base = {
        "title": "Raise swappiness", "summary": "Test plan for the suite.", "hosts": ["web1"], "risk": "low",
        "steps": [{
            "title": "Write sysctl drop-in",
            "command": "echo vm.swappiness=10 > /etc/sysctl.d/90-test.conf && sysctl --system",
            "rollback_command": "sysctl -w vm.swappiness=60",
            "verify_command": "test \"$(sysctl -n vm.swappiness)\" = 10",
            "backup_paths": ["/etc/sysctl.d/90-test.conf"],
        }],
    }
    base.update(overrides)
    return base


async def run_to_end(engine, approval_id, **kwargs):
    engine.remediation.approve(approval_id, ALICE, **kwargs)
    await engine.remediation.drain()
    return engine.db.get_approval(approval_id)


async def test_nothing_runs_before_approval(engine, ssh):
    approval = engine.remediation.propose(None, plan(), ALICE)
    assert approval["status"] == "pending"
    assert ssh.calls == []


async def test_apply_backs_up_files_then_runs_and_verifies(engine, ssh):
    ssh.on("cp -a --parents", stdout="KERNELAGENT_SAVED")
    approval = engine.remediation.propose(None, plan(), ALICE)
    done = await run_to_end(engine, approval["id"])
    assert done["status"] == "applied"
    cmds = ssh.commands("web1")
    assert "cp -a --parents /etc/sysctl.d/90-test.conf" in cmds[0]           # backup happens first
    assert cmds[1].startswith("echo vm.swappiness=10")
    assert cmds[2].startswith("test ")                                      # then verification
    host = done["result"]["hosts"]["web1"]
    assert host["status"] == "applied" and host["steps"][0]["status"] == "ok"
    assert host["backups"] == [{"path": "/etc/sysctl.d/90-test.conf", "step": 0, "ok": True, "existed": True}]


async def test_failed_verify_triggers_automatic_rollback(engine, ssh):
    ssh.on("cp -a --parents", stdout="KERNELAGENT_ABSENT")
    ssh.on("test \"$(sysctl", exit_status=1)
    approval = engine.remediation.propose(None, plan(), ALICE)
    done = await run_to_end(engine, approval["id"])
    assert done["status"] == "failed"
    host = done["result"]["hosts"]["web1"]
    assert host["status"] == "rolled_back" and host["rollback"]["trigger"] == "auto" and host["rollback"]["ok"]
    cmds = ssh.commands("web1")
    # The file did not exist before, so rollback removes it, and only then runs the step's undo command.
    assert cmds[-2] == "rm -f -- /etc/sysctl.d/90-test.conf"
    assert cmds[-1] == "sysctl -w vm.swappiness=60"
    assert "rolled_back" in summarize(done)


async def test_rollback_undoes_steps_newest_first(engine, ssh):
    steps = [
        {"title": "one", "command": "do-one", "rollback_command": "undo-one"},
        {"title": "two", "command": "do-two", "rollback_command": "undo-two"},
        {"title": "three", "command": "do-three", "rollback_command": "undo-three"},
    ]
    ssh.on("do-three", exit_status=1)
    approval = engine.remediation.propose(None, plan(steps=steps), ALICE)
    done = await run_to_end(engine, approval["id"])
    assert done["status"] == "failed"
    assert ssh.commands("web1") == ["do-one", "do-two", "do-three", "undo-three", "undo-two", "undo-one"]


async def test_manual_rollback_after_success_restores_files(engine, ssh):
    ssh.on("cp -a --parents", stdout="KERNELAGENT_SAVED")
    approval = engine.remediation.propose(None, plan(), ALICE)
    await run_to_end(engine, approval["id"])
    engine.remediation.rollback(approval["id"], ALICE)
    await engine.remediation.drain()
    done = engine.db.get_approval(approval["id"])
    assert done["status"] == "rolled_back"
    cmds = ssh.commands("web1")
    assert cmds[-2].startswith("cp -a -T ") and cmds[-2].endswith("/etc/sysctl.d/90-test.conf")
    assert cmds[-1] == "sysctl -w vm.swappiness=60"
    with pytest.raises(PlanError):
        engine.remediation.rollback(approval["id"], ALICE)        # nothing left to undo


async def test_rolling_execution_stops_at_first_failing_host(engine, ssh):
    steps = [{"title": "patch", "command": "apply-fix", "rollback_command": "undo-fix"}]
    approval = engine.remediation.propose(None, plan(hosts=["tag:cluster", "web1"], steps=steps), ALICE)
    assert approval["plan"]["hosts"] == ["node1", "node2", "web1"]

    async def flaky(host, command, timeout=None):
        from kernelagent.ssh import CommandResult
        ssh.calls.append((host.name, command))
        failed = host.name == "node2" and command == "apply-fix"
        return CommandResult(host.name, command, 1 if failed else 0, "", "bad" if failed else "", 0.01)

    ssh.run = flaky
    done = await run_to_end(engine, approval["id"])
    hosts = done["result"]["hosts"]
    assert done["status"] == "failed"
    assert hosts["node1"]["status"] == "applied"
    assert hosts["node2"]["status"] == "rolled_back"
    assert hosts["web1"]["status"] == "skipped"
    assert ssh.commands("web1") == []
    # A later manual rollback undoes the host that had succeeded.
    engine.remediation.rollback(approval["id"], ALICE)
    await engine.remediation.drain()
    assert engine.db.get_approval(approval["id"])["result"]["hosts"]["node1"]["status"] == "rolled_back"
    assert ssh.commands("node1")[-1] == "undo-fix"


async def test_snapper_snapshot_pair_and_undochange(engine, ssh):
    ssh.on("snapper create --type pre", stdout="41\n")
    ssh.on("snapper create --type post", stdout="42\n")
    steps = [{"title": "patch", "command": "zypper --non-interactive patch"}]
    approval = engine.remediation.propose(None, plan(steps=steps, snapshot="required"), ALICE)
    assert approval["risk"] == "high"
    done = await run_to_end(engine, approval["id"], acknowledge_risk=True)
    assert done["result"]["hosts"]["web1"]["snapshot"] == {"pre": 41, "post": 42}
    engine.remediation.rollback(approval["id"], ALICE)
    await engine.remediation.drain()
    assert ssh.commands("web1")[-1] == "snapper undochange 41..42"


async def test_required_snapshot_unavailable_changes_nothing(engine, ssh):
    ssh.on("snapper list-configs", exit_status=1)
    steps = [{"title": "patch", "command": "zypper --non-interactive patch"}]
    approval = engine.remediation.propose(None, plan(steps=steps, snapshot="required"), ALICE)
    done = await run_to_end(engine, approval["id"], acknowledge_risk=True)
    assert done["status"] == "failed"
    assert not any("zypper" in c for c in ssh.commands())
    assert done["result"]["hosts"]["web1"]["changed"] is False


async def test_failed_precheck_changes_nothing(engine, ssh):
    ssh.on("is-active --quiet pacemaker", exit_status=1)
    approval = engine.remediation.propose(None, plan(precheck_command="! systemctl is-active --quiet pacemaker; systemctl is-active --quiet pacemaker"), ALICE)
    done = await run_to_end(engine, approval["id"])
    assert done["status"] == "failed" and len(ssh.calls) == 1


async def test_high_risk_needs_explicit_acknowledgement(engine):
    approval = engine.remediation.propose(None, plan(steps=[{"title": "reboot", "command": "systemctl reboot"}]), ALICE)
    assert approval["risk"] == "high"                       # raised from the agent's "low"
    with pytest.raises(PlanError, match="acknowledge"):
        engine.remediation.approve(approval["id"], ALICE)
    assert engine.db.get_approval(approval["id"])["status"] == "pending"


async def test_blocked_command_is_refused_at_proposal(engine):
    with pytest.raises(PlanError, match="never executed"):
        engine.remediation.propose(None, plan(steps=[{"title": "wipe", "command": "rm -rf /hana/data"}]), ALICE)
    with pytest.raises(PlanError, match="never executed"):
        engine.remediation.propose(None, plan(steps=[{"title": "x", "command": "true", "rollback_command": "mkfs.xfs /dev/sdb"}]), ALICE)
    assert engine.db.list_approvals() == []


async def test_invalid_plans_are_rejected_with_a_usable_message(engine):
    with pytest.raises(PlanError, match="No host matches"):
        engine.remediation.propose(None, plan(hosts=["nope"]), ALICE)
    with pytest.raises(PlanError, match="backup path"):
        engine.remediation.propose(None, plan(steps=[{"title": "x", "command": "true", "backup_paths": ["../etc/passwd"]}]), ALICE)
    with pytest.raises(PlanError, match="steps"):
        engine.remediation.propose(None, plan(steps=[]), ALICE)


async def test_reject_and_double_decision(engine, ssh):
    approval = engine.remediation.propose(None, plan(), ALICE)
    engine.remediation.reject(approval["id"], ALICE, "not now")
    await engine.remediation.drain()
    assert engine.db.get_approval(approval["id"])["status"] == "rejected"
    with pytest.raises(PlanError):
        engine.remediation.approve(approval["id"], ALICE)
    assert ssh.calls == []


async def test_expired_plan_cannot_be_approved(engine):
    approval = engine.remediation.propose(None, plan(), ALICE)
    engine.db._run("UPDATE approvals SET created_at = created_at - 90000 WHERE id=?", (approval["id"],))
    with pytest.raises(PlanError, match="expired"):
        engine.remediation.approve(approval["id"], ALICE)
    assert engine.db.get_approval(approval["id"])["status"] == "expired"


async def test_irreversible_steps_are_flagged(engine):
    approval = engine.remediation.propose(None, plan(steps=[{"title": "vacuum", "command": "journalctl --vacuum-size=500M"}]), ALICE)
    assert approval["plan"]["irreversible_steps"] == ["vacuum"]
    assert approval["risk"] == "medium"


async def test_interrupted_runs_are_flagged_at_startup(engine):
    approval = engine.remediation.propose(None, plan(), ALICE)
    engine.db.transition_approval(approval["id"], ("pending",), "executing")
    assert engine.db.interrupt_approvals() == 1
    assert engine.db.get_approval(approval["id"])["status"] == "interrupted"
