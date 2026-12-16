"""Runs remediation backup/restore commands in a real local bash, to prove the shell they generate works."""
from __future__ import annotations

import asyncio

from kernelagent.app import build_engine
from kernelagent.ssh import CommandResult
from conftest import ALICE


class LocalShell:
    """Executor that runs each command with the local bash instead of over SSH."""

    def __init__(self):
        self.calls: list[str] = []

    async def run(self, host, command, timeout=None):
        self.calls.append(command)
        proc = await asyncio.create_subprocess_exec("bash", "-c", command, stdout=asyncio.subprocess.PIPE,
                                                    stderr=asyncio.subprocess.PIPE)
        out, err = await proc.communicate()
        return CommandResult(host.name, command, proc.returncode, out.decode(), err.decode(), 0.0)

    async def close(self):
        pass


async def _engine(settings, tmp_path):
    settings.remote_backup_dir = str(tmp_path / "backups")
    return build_engine(settings, executor=LocalShell(), llm_factory=lambda: None)


async def test_edit_is_applied_then_rolled_back_to_the_original_content(settings, tmp_path):
    engine = await _engine(settings, tmp_path)
    conf = tmp_path / "etc" / "app.conf"
    conf.parent.mkdir()
    conf.write_text("mode=old\n")
    created = tmp_path / "etc" / "new-dropin.conf"
    marker = tmp_path / "service-restarted"
    approval = engine.remediation.propose(None, {
        "title": "Switch mode", "summary": "Local shell test.", "hosts": ["web1"],
        "steps": [
            {"title": "edit config", "command": f"sed -i s/old/new/ {conf} && echo extra=1 > {created}",
             "verify_command": f"grep -q mode=new {conf}", "backup_paths": [str(conf), str(created)],
             # Runs after the files are restored, so it must see the ORIGINAL content again.
             "rollback_command": f"grep -q mode=old {conf} && test ! -e {created} && touch {marker}"},
        ],
    }, ALICE)
    engine.remediation.approve(approval["id"], ALICE)
    await engine.remediation.drain()
    assert engine.db.get_approval(approval["id"])["status"] == "applied"
    assert conf.read_text() == "mode=new\n" and created.read_text() == "extra=1\n"

    engine.remediation.rollback(approval["id"], ALICE)
    await engine.remediation.drain()
    done = engine.db.get_approval(approval["id"])
    assert done["status"] == "rolled_back", done["result"]
    assert conf.read_text() == "mode=old\n"          # restored from the backup copy
    assert not created.exists()                       # did not exist before, so it is removed
    assert marker.exists()                            # rollback command ran after the restore


async def test_failing_step_restores_files_automatically(settings, tmp_path):
    engine = await _engine(settings, tmp_path)
    conf = tmp_path / "app.conf"
    conf.write_text("a=1\n")
    approval = engine.remediation.propose(None, {
        "title": "Break it", "summary": "Local shell test.", "hosts": ["web1"],
        "steps": [{"title": "bad edit", "command": f"echo broken > {conf}", "verify_command": f"grep -q a=2 {conf}",
                   "backup_paths": [str(conf)]}],
    }, ALICE)
    engine.remediation.approve(approval["id"], ALICE)
    await engine.remediation.drain()
    done = engine.db.get_approval(approval["id"])
    assert done["status"] == "failed"
    assert done["result"]["hosts"]["web1"]["status"] == "rolled_back"
    assert conf.read_text() == "a=1\n"


async def test_paths_with_spaces_and_quotes_survive(settings, tmp_path):
    engine = await _engine(settings, tmp_path)
    odd = tmp_path / "dir with space" / "it's.conf"
    odd.parent.mkdir()
    odd.write_text("keep\n")
    approval = engine.remediation.propose(None, {
        "title": "Odd path", "summary": "Local shell test.", "hosts": ["web1"],
        "steps": [{"title": "overwrite", "command": f"echo changed > '{odd.parent}'/it\\'s.conf",
                   "backup_paths": [str(odd)]}],
    }, ALICE)
    engine.remediation.approve(approval["id"], ALICE)
    await engine.remediation.drain()
    assert odd.read_text() == "changed\n"
    engine.remediation.rollback(approval["id"], ALICE)
    await engine.remediation.drain()
    assert odd.read_text() == "keep\n"
