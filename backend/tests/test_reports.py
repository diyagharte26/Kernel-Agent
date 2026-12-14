"""Reports the agent writes: saved as Markdown, served as Markdown and PDF, to those who may see the chat."""
from __future__ import annotations

import pytest

from engine import reports
from engine.access import Principal
from engine.tools import Turn

AUTH = {"Authorization": "Bearer test-token"}
REPORT = """# Root cause analysis: service down on app1

**Scope:** app1 · **Status:** recovered

## Timeline
| Time (UTC) | Source | Event |
|---|---|---|
| 08:12 | logs | `unit failed` with **exit 1** |

## Evidence
1. The journal:

```text
Jan 10 08:12:40 app1 systemd[1]: demo.service: Failed with result 'exit-code'.
```

## Root cause
- The configuration file was missing → the unit could not start.
"""


def test_a_report_becomes_a_pdf_with_and_without_system_fonts(monkeypatch):
    pdf = reports.to_pdf("Root cause analysis: service down on app1", REPORT, 1_800_000_000, "ada")
    assert pdf.startswith(b"%PDF-") and len(pdf) > 2000
    monkeypatch.setattr(reports, "_fonts", lambda: None)         # a machine without fonts: the built-in ones, in ASCII
    plain = reports.to_pdf("Analysis — “quoted” → done", REPORT + "\nGrüße, 日本語, ≥ 5\n")
    assert plain.startswith(b"%PDF-")
    assert reports.slug("Root cause analysis: Über-Node — app1!") == "root-cause-analysis-uber-node-app1"
    assert reports.slug("???") == "report"


def test_a_link_to_a_heading_of_the_report_does_not_stop_the_pdf():
    markdown = "# Report\n\nSee [the root cause](#root-cause) and [a page](https://documentation.suse.com/x/#y).\n\n## Root cause\ntext\n"
    assert reports.to_pdf("Report", reports.clean(markdown)).startswith(b"%PDF-")


def test_a_report_is_data_images_and_html_in_it_are_not_followed():
    html = reports._html("![logo](http://169.254.169.254/latest)\n\n<img src=x onerror=alert(1)>\n\n<script>x</script>\n")
    assert "<img" not in html and "<script" not in html
    # A table cell holds text only, whatever formatting the Markdown put into it.
    table = reports._html("| a | b |\n|---|---|\n| `code` | **bold** [link](https://example.com) |\n")
    assert "<code>" not in table and "code" in table and "bold link" in table and 'width="' in table
    with pytest.raises(reports.ReportError, match="full text"):
        reports.clean("too short")
    with pytest.raises(reports.ReportError, match="too long"):
        reports.clean("x" * (reports.MAX_CHARS + 1))


async def test_the_agent_saves_a_report_and_the_operator_downloads_it(engine, client):
    sid = engine.db.create_session()["id"]
    turn = Turn(Principal("default", "ada", "operator", None), sid)
    await engine.toolbox.call("skill_view", {"name": "service-triage"}, turn)
    text, meta = await engine.toolbox.call("report_save", {"title": "Root cause analysis: service down on app1",
                                                           "markdown": REPORT + "\npassword=hunter2hunter2\n", "hosts": ["app1"]}, turn)
    rid = meta["report"]["id"]
    assert "Report " + rid in text and meta["report"]["hosts"] == ["app1"] and "Do not repeat the report" in text
    stored = engine.db.get_report(rid)
    assert stored["chat_id"] == sid and stored["created_by"] == "ada" and "hunter2" not in stored["markdown"]
    assert any(e["action"] == "report.saved" for e in engine.db.list_audit(20))

    md = client.get(f"/api/reports/{rid}", headers=AUTH)
    assert md.status_code == 200 and md.text.startswith("# Root cause analysis") and "text/markdown" in md.headers["content-type"]
    assert md.headers["content-disposition"] == 'attachment; filename="root-cause-analysis-service-down-on-app1.md"'
    pdf = client.get(f"/api/reports/{rid}?format=pdf", headers=AUTH)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-") and pdf.headers["content-type"] == "application/pdf"
    assert client.get(f"/api/reports/{rid}?format=docx", headers=AUTH).status_code == 422
    assert client.get("/api/reports/nope", headers=AUTH).status_code == 404
    assert client.get(f"/api/reports/{rid}").status_code == 401
    assert [r["id"] for r in client.get("/api/reports", headers=AUTH).json()] == [rid]

    # Without a title or a text there is nothing to save.
    text, meta = await engine.toolbox.call("report_save", {"title": "RCA", "markdown": REPORT}, turn)
    assert meta.get("error")
    text, meta = await engine.toolbox.call("report_save", {"title": "Root cause analysis", "markdown": "short"}, turn)
    assert meta.get("error") and "Not saved" in text

    # The report goes with its chat.
    engine.db.delete_session(sid)
    assert engine.db.get_report(rid) is None


async def test_a_report_of_somebody_elses_chat_cannot_be_read(engine, client, person):
    ann, bob = person("ann"), person("bob")
    sid = ann("POST", "/api/sessions").json()["id"]
    turn = Turn(Principal("default", "ann", "operator", ann.user["id"]), sid)
    await engine.toolbox.call("skill_view", {"name": "service-triage"}, turn)
    _, meta = await engine.toolbox.call("report_save", {"title": "Root cause analysis: private", "markdown": REPORT}, turn)
    rid = meta["report"]["id"]
    assert ann("GET", f"/api/reports/{rid}").status_code == 200 and len(ann("GET", "/api/reports").json()) == 1
    assert bob("GET", f"/api/reports/{rid}").status_code == 404 and bob("GET", "/api/reports").json() == []


async def test_a_report_is_compared_with_what_was_done_in_the_chat(engine, ssh):
    """The model writes 'confirmed', cites a link it never saw and read no runbook. The engine sends the report back
    once, saying what is missing; what is still unverified after that is taken out, and the basis is stamped on it."""
    sid = engine.db.create_session()["id"]
    turn = Turn(Principal("default", "ada", "operator", None), sid, asked="RCA for app9, see https://wiki.example.com/app9")
    claims = (REPORT + "\nConfidence: **confirmed**\n\n## References\n- [Made up](https://docs.example.com/made-up#fix)\n"
              "- https://wiki.example.com/app9\n")
    report = {"title": "Root cause analysis: service down on app9", "markdown": claims, "hosts": ["app9"]}
    text, meta = await engine.toolbox.call("report_save", report, turn)
    assert meta.get("error") and meta["review"] == 3 and "report" not in meta and engine.db.list_reports() == []
    assert "No runbook for this kind of problem was read" in text
    assert "https://docs.example.com/made-up#fix" in text and "wiki.example.com" not in text      # the operator gave that one
    assert "calls the cause confirmed, but no command ran on app9" in text

    # Sent again unchanged: saved, without the link nobody saw, and with the engine's own record under it.
    await engine.toolbox.call("skill_view", {"name": "service-triage"}, turn)
    text, meta = await engine.toolbox.call("report_save", report, turn)
    stored = engine.db.get_report(meta["report"]["id"])["markdown"]
    assert "docs.example.com" not in stored and "- Made up" in stored and "https://wiki.example.com/app9" in stored
    assert stored.rstrip().endswith("*Basis of this report, recorded by the engine and not written by the agent: connectors "
                                    "queried: none; documentation searched: no; runbooks read: service-triage; commands "
                                    "run on: no machine; no login to: app9.*")

    # A cause checked on the machine may be called confirmed, and the next report is reviewed afresh.
    ssh.on("uptime", stdout="up 3 days")
    await engine.toolbox.call("ssh_run", {"hosts": ["web1"], "command": "uptime"}, turn)
    checked = {"title": "Root cause analysis: service down on web1", "markdown": REPORT + "\nConfidence: **confirmed**\n", "hosts": ["web1"]}
    text, meta = await engine.toolbox.call("report_save", checked, turn)
    assert "commands run on: web1." in engine.db.get_report(meta["report"]["id"])["markdown"]
    text, meta = await engine.toolbox.call("report_save", report, turn)
    assert meta.get("review") == 2


def test_the_rca_skill_is_built_in_and_the_agent_is_told_when_to_use_it(engine):
    skill = engine.skills.get("rca-report")
    assert skill is not None and skill.source == "builtin" and "report_save" in skill.body and "propose_remediation" in skill.body
    prompt = engine.agent.system_prompt()
    assert "rca-report" in prompt and "report_save" in prompt
