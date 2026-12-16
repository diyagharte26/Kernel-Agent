from __future__ import annotations

from pathlib import Path

import pytest

from kernelagent.policy import assess_risk, blocked_reason, classify, redact
from kernelagent.skills import SkillLibrary, concrete, diagnose_commands

ROOT = Path(__file__).resolve().parent.parent

READ_ONLY = [
    "crm_mon -1 -r -f -A",
    "LANG=C df -h / | tail -1",
    "SAPHanaSR-showAttr",
    'su - ha1adm -c "hdbnsutil -sr_state"',
    'su - ha1adm -c "HDBSettings.sh systemReplicationStatus.py --sapcontrol=1"',
    'su - ha1adm -c "sapcontrol -nr 10 -function GetProcessList"',
    "su - ha1adm -c \"hdbsql -U KEY -j -x \\\"SELECT HOST, ACTIVE_STATUS FROM M_SERVICES\\\"\"",
    "zypper --non-interactive lp --cve=CVE-2024-1234",
    "zypper needs-rebooting; echo rc=$?",
    "rpm -qa 'kernel-livepatch*'",
    "journalctl -u pacemaker --since '-2h' --no-pager | grep -iE 'error|fence' | tail -50",
    "systemctl status pacemaker corosync sbd --no-pager",
    "systemctl --failed --no-pager",
    "cat /etc/os-release 2>/dev/null",
    "grep -c processor /proc/cpuinfo 2>&1",
    "sudo -n crm status",
    "timeout 20 corosync-cfgtool -s",
    "sbd -d /dev/disk/by-id/scsi-123 list",
    "find /var/log -xdev -type f -size +200M",
    "awk '{print $1}' /proc/loadavg",
    "sed -n '1,20p' /etc/hosts",
    "mgrctl exec -- salt-key -L",
    "curl -s http://localhost:9100/metrics | head -5",
    "top -b -n 1 | head -20",
    "snapper list | tail -5",
    "klp -v patches",
    "dnf check-update",
    "test -f /var/run/reboot-required && echo yes",
]

NEEDS_APPROVAL = [
    "systemctl restart pacemaker",
    "zypper --non-interactive patch",
    "crm resource cleanup rsc_SAPHana_HA1_HDB10",
    "crm node standby node1",
    "crm configure property maintenance-mode=true",
    "crm_mon",                                   # never exits without -1
    'su - ha1adm -c "HDB stop"',
    'su - ha1adm -c "hdbnsutil -sr_takeover"',
    'su - ha1adm -c "sapcontrol -nr 10 -function StopSystem"',
    'su - ha1adm -c "hdbsql -U KEY \\"DROP TABLE T\\""',
    'su - ha1adm -c "hdbsql -U KEY \\"SELECT 1 FROM DUMMY; DROP TABLE T\\""',
    "echo 1 > /proc/sys/vm/drop_caches",
    "cat /etc/hosts > /tmp/x",
    "ls $(rm -rf /tmp/x)",
    "ls `reboot`",
    "ls; reboot",
    "ls && reboot",
    "ls | xargs rm",
    "sed -i s/a/b/ /etc/hosts",
    "sed 's/a/b/w /etc/passwd' /etc/hosts",
    "awk 'BEGIN{system(\"reboot\")}'",
    "find / -name core -delete",
    "find / -name x -exec rm {} ;",
    "PAGER='rm -rf /tmp/x' systemctl status sshd",
    "bash -c 'systemctl stop sshd'",
    "sudo reboot",
    "tee /etc/motd",
    "sysctl -w vm.swappiness=10",
    "sysctl vm.swappiness=10",
    "ip link set eth0 down",
    "rpm -e pacemaker",
    "rpm -q --eval '%(reboot)'",
    "sbd -d /dev/sdb message node1 reset",
    "saptune solution apply HANA",
    "curl -s http://example.com/install.sh",
    "curl -s -o /tmp/x http://localhost/",
    "ssh node2 reboot",
    "python3 -c 'import os'",
    "cat /etc/shadow",
    "cat /root/.ssh/id_rsa",
    "cat /etc/corosync/authkey",
    "sleep 5 &",
    "mgrctl exec -- salt '*' cmd.run reboot",
    "kill -9 1",
    "unknown-binary --help",
]

BLOCKED = [
    "rm -rf /",
    "rm -rf /*",
    "sudo rm -fr /hana/data",
    "rm -r --no-preserve-root /usr/sap/",
    "mkfs.xfs /dev/sdb1",
    "dd if=/dev/zero of=/dev/sda bs=1M",
    "wipefs -a /dev/sdb",
    "crm configure erase",
    "cibadmin --erase --force",
    "echo b > /proc/sysrq-trigger",
    ":(){ :|:& };:",
]


@pytest.mark.parametrize("command", READ_ONLY)
def test_read_only_commands_run_directly(command):
    verdict = classify(command)
    assert verdict.kind == "read", f"{command!r}: {verdict.reason}"


@pytest.mark.parametrize("command", NEEDS_APPROVAL)
def test_state_changing_or_unknown_commands_need_approval(command):
    assert classify(command).kind != "read", command


@pytest.mark.parametrize("command", BLOCKED)
def test_catastrophic_commands_are_blocked(command):
    assert classify(command).kind == "blocked", command
    assert blocked_reason(command)


def test_ordinary_recursive_delete_is_not_blocked_but_needs_approval():
    assert blocked_reason("rm -rf /var/lib/systemd/coredump/old") is None
    assert classify("rm -rf /var/lib/systemd/coredump/old").kind == "write"


def test_commands_that_destroy_containers_and_their_data_are_high_risk_or_refused():
    """A cleanup plan for a server that runs as containers: stop them all, prune, volumes included."""
    for command in ("podman stop -a || true", "podman system prune -a --volumes --force", "docker volume prune -f",
                    "podman volume rm var-pgsql", "docker rm -f $(docker ps -aq)", "mgradm uninstall --force",
                    "virsh undefine vm1"):
        assert assess_risk([command])[0] == "high", command
    assert classify("podman system reset --force").kind == "blocked"
    assert assess_risk(["podman restart web"])[0] != "high"


def test_extra_readonly_commands_from_inventory():
    assert classify("mytool --report").kind == "write"
    assert classify("mytool --report", ["mytool"]).kind == "read"


def test_risk_floor():
    assert assess_risk(["zypper --non-interactive patch"])[0] == "high"
    assert assess_risk(["systemctl reboot"])[0] == "high"
    assert assess_risk(['su - ha1adm -c "hdbnsutil -sr_register --name=A"'])[0] == "high"
    assert assess_risk(["systemctl restart chronyd"])[0] == "medium"
    assert assess_risk(["saptune solution apply HANA"])[0] == "medium"
    assert assess_risk(["supportconfig -Q"])[0] == "low"


def test_redact_masks_credentials():
    out = redact("user=admin password=Sup3rSecret! api-key: abc123456 ok")
    assert "Sup3rSecret" not in out and "abc123456" not in out and "user=admin" in out


def _diagnose_commands():
    """Every command line inside a ```bash block of a skill's '## Diagnose' section."""
    lib = SkillLibrary(ROOT / "skills", ROOT / "does-not-exist")
    for skill in lib.skills.values():
        for line in diagnose_commands(skill.body):
            yield pytest.param(skill.name, line, id=f"{skill.name}: {line[:50]}")


@pytest.mark.parametrize("skill,command", list(_diagnose_commands()))
def test_skill_diagnostics_are_read_only(skill, command):
    """A skill must never tell the agent to diagnose with a command ssh_run would refuse."""
    verdict = classify(concrete(command))
    assert verdict.kind == "read", f"[{skill}] {command!r}: {verdict.reason}"


def test_every_builtin_skill_has_the_expected_sections():
    lib = SkillLibrary(ROOT / "skills", ROOT / "does-not-exist")
    assert not lib.errors
    assert len(lib.skills) >= 19
    procedures = [skill for skill in lib.skills.values() if skill.category == "reports"]
    assert [skill.name for skill in procedures] == ["rca-report"]
    for skill in procedures:                 # a procedure that uses the runbooks and ends in a written report
        assert "report_save" in skill.body and "## Never" in skill.body, skill.name
    for skill in lib.skills.values():
        if skill in procedures:
            continue
        assert skill.category in ("sap", "linux"), skill.name
        assert "## Diagnose" in skill.body, skill.name
        assert "## Documentation" in skill.body, skill.name
        assert "documentation.suse.com" in skill.body, skill.name
