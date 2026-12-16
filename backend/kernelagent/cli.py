"""KernelAgent in a terminal: the same agent, role profiles, approvals and skills as the web UI.

The CLI is a client of KernelAgent's HTTP API, so it follows exactly the rules the browser does: read-only
commands run on their own, every change waits for an approval. If no server is running, one is started inside
this process for as long as the command runs, so ``kernelagent`` works on its own.
"""
from __future__ import annotations

import argparse
import contextlib
import getpass
import json
import os
import socket
import sys
import threading
import time
import warnings
import webbrowser
from pathlib import Path
from typing import Any, Iterator

import httpx
from rich import box
from rich.console import Console
from rich.markdown import Markdown
from rich.table import Table
from rich.text import Text

from . import __version__
from .config import Settings, default_home, load_environment, load_settings
from .crypto import resolve_api_token

ACTIVE = ("executing", "rolling_back")
GOOD = {"applied", "ok", "low", "resolved", "connected", "done", "rolled_back"}
BAD = {"failed", "high", "rollback_failed", "unreachable", "error"}
PRESETS = {
    "anthropic": ("anthropic", "https://api.anthropic.com", "claude-opus-5-5", "Claude"),
    "openai": ("openai", "https://api.openai.com/v1", "", "OpenAI"),
    "ollama": ("openai", "http://localhost:11434/v1", "", "Ollama"),
    "other": ("openai", "", "", ""),
}
HELP = """\
/new                 start a new chat
/sessions            list chats, /resume N to continue one
/approvals           plans that wait for a decision
/approve ID          approve a plan and watch it run
/reject ID [reason]  reject a plan
/rollback ID         undo an applied plan
/skills              the runbooks the agent can load
/profiles            the roles the agent can take on
/profile NAME        give this chat a role (/profile none to drop it)
/status              what the engine is connected to
/quit                leave (Ctrl+D works too)

Anything else is sent to the agent. Ctrl+C stops the turn that is running."""

out = Console(highlight=False, markup=False)        # styling goes through Text objects; engine text is never markup
err = Console(stderr=True, highlight=False, markup=False)


class CliError(Exception):
    """A failure to report in one line."""


# ── talking to the engine ────────────────────────────────────────────────────

class Api:
    def __init__(self, base_url: str, token: str):
        headers = {"Authorization": f"Bearer {token}"}
        self.base_url = base_url
        self.token = token
        self.http = httpx.Client(base_url=base_url, headers=headers, timeout=httpx.Timeout(180, connect=5))

    def call(self, method: str, path: str, body: Any = None, **params: Any) -> Any:
        try:
            res = self.http.request(method, path, json=body, params=params or None)
        except httpx.HTTPError as exc:
            raise CliError(f"KernelAgent at {self.base_url} cannot be reached: {exc.__class__.__name__}") from exc
        if res.status_code >= 400:
            raise CliError(_detail(res))
        return res.json()

    def get(self, path: str, **params: Any) -> Any:
        return self.call("GET", path, **params)

    def post(self, path: str, body: Any = None) -> Any:
        return self.call("POST", path, body if body is not None else {})

    def stream(self, session_id: str, message: str) -> Iterator[dict]:
        """One chat turn as the engine's events. Closing the iterator stops the turn."""
        try:
            with self.http.stream("POST", f"/api/sessions/{session_id}/chat", json={"message": message}, timeout=None) as res:   # noqa: S113 - a turn has no fixed length
                if res.status_code >= 400:
                    res.read()
                    raise CliError(_detail(res))
                for line in res.iter_lines():
                    if line.startswith("data: "):
                        with contextlib.suppress(ValueError):
                            yield json.loads(line[6:])
        except httpx.HTTPError as exc:
            raise CliError(f"The connection to KernelAgent was lost: {exc.__class__.__name__}") from exc


def _detail(res: httpx.Response) -> str:
    try:
        detail = res.json().get("detail")
    except (ValueError, AttributeError):
        detail = None
    if res.status_code == 401:
        return "KernelAgent did not accept the token. Set KERNELAGENT_TOKEN, or run this as the user who runs KernelAgent."
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        return "; ".join(f"{'.'.join(str(p) for p in d.get('loc', [])[1:])}: {d.get('msg')}" for d in detail)
    return f"KernelAgent answered with HTTP {res.status_code}"


class Embedded:
    """An engine inside this process, on a free localhost port, for when none is running."""

    def __init__(self, settings: Settings):
        import uvicorn

        from .app import build_engine, create_app

        warnings.filterwarnings("ignore", message=".*DSA is deprecated.*")
        self.engine = build_engine(settings)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.bind(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{sock.getsockname()[1]}"
        self.server = uvicorn.Server(uvicorn.Config(create_app(self.engine), log_level="error"))
        self.thread = threading.Thread(target=self.server.run, kwargs={"sockets": [sock]}, daemon=True)
        self.thread.start()
        deadline = time.monotonic() + 30
        while not self.server.started:
            if not self.thread.is_alive() or time.monotonic() > deadline:
                raise CliError("KernelAgent could not be started. Run kernelagent serve to see why.")
            time.sleep(0.05)

    def stop(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=30)


def engine_url(settings: Settings) -> str:
    host = settings.host if settings.host not in ("0.0.0.0", "::", "") else "127.0.0.1"  # noqa: S104 - compared, not bound
    return os.environ.get("KERNELAGENT_URL", "").rstrip("/") or f"http://{host}:{settings.port}"


def running(url: str) -> bool:
    try:
        return httpx.get(f"{url}/api/health", timeout=2).status_code == 200
    except httpx.HTTPError:
        return False


@contextlib.contextmanager
def connect(embed: bool = True) -> Iterator[Api]:
    settings = load_settings()
    url = engine_url(settings)
    token = os.environ.get("KERNELAGENT_TOKEN") or resolve_api_token(settings.data_dir, settings.api_token)
    if running(url):
        yield Api(url, token)
        return
    if os.environ.get("KERNELAGENT_URL") or not embed:
        raise CliError(f"Nothing answers at {url}. Start KernelAgent with kernelagent serve")
    embedded = Embedded(settings)
    try:
        yield Api(embedded.url, embedded.engine.api_token)
    finally:
        embedded.stop()


# ── rendering ────────────────────────────────────────────────────────────────

def tone(status: str) -> str:
    return "green" if status in GOOD else "red" if status in BAD else "yellow" if status not in ("skipped", "rejected") else "dim"


def word(status: str) -> Text:
    return Text(status.replace("_", " "), style=tone(status))


def plural(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def ago(ts: float | None) -> str:
    if not ts:
        return ""
    s = max(0, time.time() - ts)
    if s < 60:
        return "just now"
    if s < 3600:
        return f"{int(s // 60)} min ago"
    if s < 86400:
        return f"{int(s // 3600)} h ago"
    return time.strftime("%Y-%m-%d", time.localtime(ts))


def table(*columns: str) -> Table:
    t = Table(box=box.SIMPLE_HEAD, header_style="dim", pad_edge=False, show_edge=False)
    for column in columns:
        t.add_column(column, overflow="fold")
    return t


def tool_summary(name: str, args: dict) -> str:
    """What a tool call is about. A command is always written `host $ command`."""
    hosts = args.get("hosts")
    hosts = ", ".join(str(h) for h in hosts) if isinstance(hosts, list) else str(hosts or "")
    if name == "ssh_run":
        return f"{hosts} $ {args.get('command', '')}"
    for tool, key in (("kb_search", "query"), ("incident_search", "query"), ("skill_view", "name"), ("kb_read", "id"),
                      ("propose_remediation", "title"), ("remediation_status", "id"), ("memory_save", "note"),
                      ("incident_save", "title")):
        if name == tool:
            return str(args.get(key, ""))
    return "" if not args or name == "skill_save" else json.dumps(args)[:200]


def result_label(meta: dict | None) -> tuple[str, str]:
    meta = meta or {}
    if not meta.get("error"):
        return "done", "green"
    for key, label in (("refused", "refused"), ("cancelled", "stopped"), ("timed_out", "timed out"), ("repeated", "not repeated")):
        if meta.get(key):
            return label, "yellow"
    return "error", "red"


def turn_stats(stats: dict) -> str:
    tokens = (stats.get("input_tokens") or 0) + (stats.get("output_tokens") or 0)
    parts = [plural(stats.get("tool_calls") or 0, "tool call"), plural(stats.get("rounds") or 0, "model round"), f"{stats.get('seconds', 0)} s"]
    if tokens:
        parts.append(f"{round(tokens / 1000)}k tokens" if tokens >= 10000 else f"{tokens:,} tokens")
    return " · ".join(parts)


def command_line(prefix: str, command: str) -> Text:
    return Text.assemble(("    " + prefix + " ", "dim"), command)


def show_output(label: str, res: dict | None) -> None:
    if not res:
        return
    exit_code = "–" if res.get("exit") is None else res["exit"]
    out.print(Text(f"    {label}: exit {exit_code}{' (timed out)' if res.get('timed_out') else ''}", style="dim"))
    text = "\n".join(part for part in (res.get("error"), res.get("stdout"), res.get("stderr")) if part).strip()
    for line in text.splitlines()[:12]:
        out.print(Text("      " + line, style="dim"))


def show_plan(approval: dict, results: bool = True) -> None:
    plan = approval["plan"]
    out.print()
    out.print(Text.assemble(("Plan ", "bold"), (approval["id"], "bold cyan"), "  ", (approval["title"], "bold")))
    out.print(Text.assemble((f"{approval['risk']} risk", tone(approval["risk"])), "  ", word(approval["status"]), "  ",
                            (", ".join(plan["hosts"]) + (" (one at a time)" if len(plan["hosts"]) > 1 else ""), "dim")))
    if approval.get("note"):
        out.print(Text(approval["note"], style="yellow"))
    out.print()
    out.print(Markdown(plan.get("summary") or ""))
    if plan.get("risk_reasons"):
        out.print(Text(f"Why {approval['risk']} risk: {'; '.join(plan['risk_reasons'])}", style="yellow"))
    out.print()
    if plan.get("precheck_command"):
        out.print(command_line("pre-check $", plan["precheck_command"]))
    api = plan.get("kind") == "api"
    for number, step in enumerate(plan["steps"], 1):
        out.print(Text.assemble((f"  {number} ", "dim"), step["title"]))
        out.print(command_line("call" if api else "$", step["command"]))
        if api:
            if step.get("rollback_method"):
                out.print(command_line("undo", f"{step['rollback_method']}({json.dumps(step.get('rollback_params') or {})})"))
            else:
                out.print(Text("    this step has no rollback", style="yellow"))
            if step.get("preview"):
                out.print(Text("    playbook:", style="dim"))
                out.print(Text("\n".join("      " + line for line in step["preview"].splitlines()[:80]), style="dim"))
            continue
        if step.get("verify_command"):
            out.print(command_line("verify $", step["verify_command"]))
        if step.get("rollback_command"):
            out.print(command_line("undo $", step["rollback_command"]))
        if step.get("backup_paths"):
            out.print(Text(f"    backed up first: {', '.join(step['backup_paths'])}", style="dim"))
        if not step.get("rollback_command") and not step.get("backup_paths") and plan.get("snapshot") == "none":
            out.print(Text("    this step has no rollback", style="yellow"))
    if api:
        on_failure = "undo the steps that ran" if plan.get("auto_rollback") else "stop without undoing"
        out.print(Text(f"  through {', '.join(plan['hosts'])} · on failure: {on_failure}", style="dim"))
    else:
        on_failure = "roll the host back automatically" if plan.get("auto_rollback") else "stop without rollback"
        out.print(Text(f"  snapshot: {str(plan.get('snapshot', 'none')).replace('_', ' ')} · on failure: {on_failure}", style="dim"))
    if results:
        show_results(approval)
    out.print()


def show_results(approval: dict) -> None:
    for name, run in ((approval.get("result") or {}).get("hosts") or {}).items():
        if run.get("status") == "pending":
            continue
        out.print()
        out.print(Text.assemble(("  " + name + "  ", "bold"), word(run["status"])))
        if run.get("error"):
            out.print(Text("    " + run["error"], style="yellow"))
        if (run.get("precheck") or {}).get("exit"):
            show_output("pre-check", run["precheck"])
        for step in run.get("steps") or []:
            if step.get("status") == "pending":
                continue
            out.print(Text.assemble("    ", step["title"], "  ", word(step["status"])))
            if step.get("status") == "failed":
                show_output("command", step.get("command"))
                show_output("verify", step.get("verify"))
        rollback = run.get("rollback")
        if rollback:
            state = "completed" if rollback.get("ok") else "did not complete" if rollback.get("finished_at") else "running"
            out.print(Text(f"    rollback ({rollback.get('trigger')}) {state}", style="green" if rollback.get("ok") else "yellow"))


# ── approvals ────────────────────────────────────────────────────────────────

def ask(question: str, default: str = "") -> str:
    try:
        return out.input(Text.assemble(question, (f" [{default}]" if default else "", "dim"), " ")).strip() or default
    except EOFError:
        return default


def yes(question: str) -> bool:
    return ask(f"{question} (y/N)").lower() in ("y", "yes")


def watch(api: Api, approval_id: str) -> dict:
    """Follow a plan until the engine has finished running or rolling it back."""
    with out.status("Running the plan"):
        while True:
            approval = api.get(f"/api/approvals/{approval_id}")
            if approval["status"] not in ACTIVE:
                return approval
            time.sleep(1)


def approve(api: Api, approval_id: str, assume_yes: bool = False) -> dict:
    approval = api.get(f"/api/approvals/{approval_id}")
    if approval["status"] != "pending":
        raise CliError(f"Plan {approval_id} is {approval['status'].replace('_', ' ')}, not waiting for approval")
    hosts = approval["plan"]["hosts"]
    high = approval["risk"] == "high"
    if not assume_yes:
        show_plan(approval, results=False)
        if not yes(f"Approve and run on {plural(len(hosts), 'host')}?"):
            raise CliError("Not approved. The plan is still waiting")
        if high and not yes("This plan is high risk. Have you read every command above?"):
            raise CliError("Not approved. The plan is still waiting")
    elif high:
        raise CliError("A high-risk plan is not approved with --yes. Approve it interactively")
    api.post(f"/api/approvals/{approval_id}/approve", {"acknowledge_risk": high})
    finished = watch(api, approval_id)
    out.print(Text.assemble("Plan ", (approval_id, "cyan"), " is ", word(finished["status"])))
    show_results(finished)
    return finished


def reject(api: Api, approval_id: str, note: str) -> None:
    api.post(f"/api/approvals/{approval_id}/reject", {"note": note})
    out.print(Text.assemble("Plan ", (approval_id, "cyan"), " rejected"))


def rollback(api: Api, approval_id: str, assume_yes: bool = False) -> None:
    approval = api.get(f"/api/approvals/{approval_id}")
    if not assume_yes and not yes(f"Roll back \"{approval['title']}\" on {', '.join(approval['plan']['hosts'])}?"):
        raise CliError("Not rolled back")
    api.post(f"/api/approvals/{approval_id}/rollback")
    finished = watch(api, approval_id)
    out.print(Text.assemble("Plan ", (approval_id, "cyan"), " is ", word(finished["status"])))
    show_results(finished)


def list_approvals(api: Api, everything: bool) -> None:
    rows = api.get("/api/approvals")
    if not everything:
        rows = [a for a in rows if a["status"] == "pending" or a["status"] in ACTIVE]
    if not rows:
        out.print("Nothing is waiting for approval" if not everything else "No plans yet")
        return
    t = table("Plan", "Risk", "Status", "Hosts", "Title", "Created")
    for a in rows:
        t.add_row(Text(a["id"], style="cyan"), word(a["risk"]), word(a["status"]), ", ".join(a["plan"]["hosts"]), a["title"], ago(a["created_at"]))
    out.print(t)


# ── chat ─────────────────────────────────────────────────────────────────────

WORKING = {"ssh_run": "Running a check", "kb_search": "Reading the SUSE documentation", "kb_read": "Reading the SUSE documentation",
           "skill_view": "Loading a runbook", "propose_remediation": "Writing a remediation plan", "incident_search": "Checking past incidents"}


def run_turn(api: Api, session_id: str, message: str) -> tuple[list[str], bool]:
    """Send one message and print the turn as it happens. Returns the ids of plans the agent proposed, and
    whether the turn ended without an error."""
    calls: dict[str, tuple[str, str]] = {}
    proposed: list[str] = []
    ok = True
    events = api.stream(session_id, message)
    try:
        with out.status("Thinking") as status:
            for event in events:
                kind = event.get("type")
                if kind == "text" and event["text"].strip():
                    out.print(Markdown(event["text"]))
                    out.print()
                elif kind == "tool_call":
                    calls[event["id"]] = (event["name"], tool_summary(event["name"], event.get("arguments") or {}))
                    status.update(WORKING.get(event["name"], "Working"))
                elif kind == "tool_result":
                    name, summary = calls.pop(event["id"], (event.get("name", "tool"), ""))
                    label, style = result_label(event.get("meta"))
                    out.print(Text.assemble("  ", (name, "cyan"), " ", summary, " ", (label, style)), soft_wrap=True)
                    if label != "done":
                        first = (event.get("output") or "").strip().splitlines()[:1]
                        out.print(Text("    " + (first[0][:300] if first else ""), style="dim"))
                    if (event.get("meta") or {}).get("approval_id"):
                        proposed.append(event["meta"]["approval_id"])
                    status.update("Thinking")
                elif kind == "event":
                    label = {"recall": "From incident memory", "learned": "Learned"}.get(event.get("kind") or "", "KernelAgent")
                    text = event["text"]
                    if event.get("kind") == "recall":       # the preamble is written for the model; show the records
                        text = "\n".join(line for line in text.split("\n\n", 1)[-1].splitlines() if line.startswith("["))
                    out.print(Text.assemble((label + ": ", "dim"), (text, "dim")))
                elif kind == "error":
                    ok = False
                    out.print(Text(event["message"], style="red"))
                elif kind == "done" and (event.get("stats") or {}).get("tool_calls"):
                    out.print(Text(turn_stats(event["stats"]), style="dim"))
    except KeyboardInterrupt:
        out.print(Text("Stopped. Calls that had not finished were cancelled.", style="yellow"))
    finally:
        events.close()
    return proposed, ok


def banner(api: Api, profile: dict | None = None) -> dict:
    status = api.get("/api/status")
    out.print(Text.assemble(("KernelAgent", "bold"), (f" · {plural(status['hosts'], 'host')} · {plural(status['skills'], 'skill')} · type /help", "dim")))
    if profile:
        show_role(profile)
    if not status["llm"]:
        out.print(Text("No model is connected. Run kernelagent setup, or kernelagent model add", style="yellow"))
    elif not status["hosts"]:
        out.print(Text("No host is connected. Run kernelagent hosts add", style="yellow"))
    return status


def show_status(api: Api) -> None:
    status = api.get("/api/status")
    t = Table(box=None, show_header=False, pad_edge=False)
    t.add_column(style="dim")
    t.add_column()
    llm = status["llm"]
    t.add_row("KernelAgent", f"{api.base_url}  v{status['version']}")
    t.add_row("Model", f"{llm['name']}  {llm['model']}" if llm else Text("none connected", style="yellow"))
    t.add_row("Hosts", str(status["hosts"]))
    t.add_row("Skills", str(status["skills"]))
    t.add_row("Documentation", f"{status['kb_chunks']:,} sections")
    servers = ", ".join(f"{name} ({plural(s['tools'], 'tool') if s['ok'] else 'unreachable'})" for name, s in status["mcp"].items())
    t.add_row("MCP servers", servers or "none")
    t.add_row("Waiting plans", str(status["pending_approvals"]))
    t.add_row("Incidents", str(status["incidents"]))
    out.print(t)


def list_sessions(api: Api) -> list[dict]:
    sessions = api.get("/api/sessions")[:20]
    if not sessions:
        out.print("No chats yet")
    for number, session in enumerate(sessions, 1):
        out.print(Text.assemble((f"{number:>3}  ", "dim"), session["title"], (f"  {ago(session['updated_at'])}", "dim")))
    return sessions


def list_skills(api: Api, source: str = "") -> None:
    skills = [s for s in api.get("/api/skills")["skills"] if not source or s["source"] == source]
    if not skills:
        out.print("No skills" if not source else f"No {source} skills")
        return
    t = Table(box=box.SIMPLE_HEAD, header_style="dim", pad_edge=False, show_edge=False, expand=True)
    t.add_column("Skill", no_wrap=True, min_width=max(len(s["name"]) for s in skills))
    t.add_column("Category", no_wrap=True, min_width=8)
    t.add_column("Source", no_wrap=True, min_width=8)
    t.add_column("When the agent uses it", no_wrap=True, overflow="ellipsis", ratio=1)
    names = {"builtin": "built in", "user": "yours", "learned": "learned"}
    for s in skills:
        t.add_row(Text(s["name"], style="cyan"), s["category"], names.get(s["source"], s["source"]), s["description"])
    out.print(t)
    out.print(Text("Read one with: kernelagent skills show NAME", style="dim"))


def find_profile(api: Api, name: str) -> dict | None:
    """The profile called `name` (also by title, any case), None for none/'' ."""
    name = name.strip()
    if name.lower() in ("", "none", "off", "-"):
        return None
    profiles = api.get("/api/profiles")["profiles"]
    for profile in profiles:
        if name.lower() in (profile["name"], profile["title"].lower()):
            return profile
    raise CliError(f"No profile is called {name}. Known: {', '.join(p['name'] for p in profiles)}")


def show_role(profile: dict) -> None:
    out.print(Text.assemble(("Role ", "dim"), (profile["title"], "bold magenta"), ("  read-only" if profile["read_only"] else "", "dim")))
    out.print(Text(profile["description"], style="dim"))
    for starter in profile.get("starters") or []:
        out.print(Text.assemble(("  try: ", "dim"), starter))


def list_profiles(api: Api) -> None:
    data = api.get("/api/profiles")
    t = Table(box=box.SIMPLE_HEAD, header_style="dim", pad_edge=False, show_edge=False, expand=True)
    t.add_column("Profile", no_wrap=True, min_width=max([len(p["name"]) for p in data["profiles"]] or [7]))
    t.add_column("Mode", no_wrap=True, min_width=9)
    t.add_column("Source", no_wrap=True, min_width=8)
    t.add_column("What it does", no_wrap=True, overflow="ellipsis", ratio=1)
    for p in data["profiles"]:
        t.add_row(Text(p["name"], style="magenta"), "read-only" if p["read_only"] else "changes",
                  "built in" if p["source"] == "builtin" else "yours", p["description"])
    out.print(t)
    for name, problem in data["errors"].items():
        out.print(Text(f"{name}: {problem}", style="red"))
    out.print(Text("Use one with: kernelagent chat --profile NAME, or /profile NAME in a chat", style="dim"))


def new_session(api: Api, profile: dict | None) -> str:
    return api.post("/api/sessions", {"profile": profile["name"] if profile else ""})["id"]


def chat(api: Api, message: str | None, session_id: str | None, profile_name: str = "") -> int:
    profile = find_profile(api, profile_name) if profile_name else None
    if session_id and profile_name:
        api.call("PATCH", f"/api/sessions/{session_id}", {"profile": profile["name"] if profile else ""})
    if message is not None:
        sid = session_id or new_session(api, profile)
        proposed, ok = run_turn(api, sid, message)
        for approval_id in proposed:
            out.print(Text.assemble("Plan ", (approval_id, "cyan"), f" waits for approval: kernelagent approvals approve {approval_id}"))
        return 0 if ok else 1

    with contextlib.suppress(ImportError):
        import readline  # noqa: F401 - line editing and history for the prompt
    banner(api, profile)
    sid = session_id
    listed: list[dict] = []
    while True:
        try:
            line = out.input(Text("\n› ", style="bold blue")).strip()
        except (EOFError, KeyboardInterrupt):
            out.print()
            return 0
        if not line:
            continue
        try:
            if not line.startswith("/"):
                sid = sid or new_session(api, profile)
                out.print()
                for approval_id in run_turn(api, sid, line)[0]:
                    try:
                        approve(api, approval_id)
                    except CliError as exc:
                        out.print(Text(f"{exc}. Decide later with /approve {approval_id} or /reject {approval_id}", style="dim"))
                continue
            command, _, rest = line[1:].partition(" ")
            rest = rest.strip()
            if command in ("quit", "exit", "q"):
                return 0
            if command == "help":
                out.print(HELP)
            elif command == "new":
                sid = None
                out.print("New chat")
            elif command == "sessions":
                listed = list_sessions(api)
            elif command == "resume":
                listed = listed or api.get("/api/sessions")[:20]
                if not rest.isdigit() or not 1 <= int(rest) <= len(listed):
                    raise CliError("Usage: /resume N, with N from /sessions")
                sid = listed[int(rest) - 1]["id"]
                out.print(f"Continuing \"{listed[int(rest) - 1]['title']}\"")
            elif command == "approvals":
                list_approvals(api, everything=rest == "all")
            elif command == "approve" and rest:
                approve(api, rest)
            elif command == "reject" and rest:
                approval_id, _, note = rest.partition(" ")
                reject(api, approval_id, note.strip())
            elif command == "rollback" and rest:
                rollback(api, rest)
            elif command == "skills":
                list_skills(api)
            elif command == "profiles":
                list_profiles(api)
            elif command == "profile":
                if not rest:
                    out.print(f"Role: {profile['title']}" if profile else "No role. Give one with /profile NAME (see /profiles)")
                else:
                    profile = find_profile(api, rest)
                    if sid:
                        api.call("PATCH", f"/api/sessions/{sid}", {"profile": profile["name"] if profile else ""})
                    if profile:
                        show_role(profile)
                    else:
                        out.print("The agent has no role in this chat now")
            elif command == "status":
                show_status(api)
            else:
                out.print("Unknown command. Type /help")
        except CliError as exc:
            out.print(Text(str(exc), style="red"))
        except KeyboardInterrupt:
            out.print()


# ── connections ──────────────────────────────────────────────────────────────

def secret_from(env_name: str | None, prompt: str, required: bool = False) -> str | None:
    """A secret from an environment variable or a hidden prompt, never from the command line."""
    if env_name:
        value = os.environ.get(env_name)
        if not value:
            raise CliError(f"The environment variable {env_name} is empty")
        return value
    if not sys.stdin.isatty():
        if required:
            raise CliError("A secret is needed: pass the name of an environment variable that holds it")
        return None
    return getpass.getpass(prompt) or None


def test_model(api: Api, provider_id: str) -> bool:
    with out.status("Calling the model"):
        result = api.post(f"/api/llm/{provider_id}/test")
    if result.get("ok"):
        out.print(Text(f"The model answered in {result.get('latency_ms')} ms", style="green"))
        return True
    out.print(Text(f"Saved, but the test call failed: {result.get('error')}", style="red"))
    return False


def model_add(api: Api, args: argparse.Namespace) -> int:
    kind, base_url, model, name = PRESETS[args.preset]
    interactive = sys.stdin.isatty() and not args.model
    if interactive:
        base_url = ask("Base URL", args.base_url or base_url)
        model = ask("Model id", model)
    body = {"name": args.name or name or args.preset, "kind": kind, "base_url": args.base_url or base_url, "model": args.model or model,
            "api_key": secret_from(args.api_key_env, "API key (hidden, empty for none): ") or ""}
    if not body["model"]:
        raise CliError("A model id is needed: --model")
    saved = api.post("/api/llm", body)
    out.print(f"Saved {saved['name']} ({saved['model']})")
    return 0 if test_model(api, saved["id"]) else 1


def list_models(api: Api) -> None:
    providers = api.get("/api/llm")["providers"]
    if not providers:
        out.print("No model is connected. Add one with kernelagent model add")
        return
    t = table("Name", "Model", "Endpoint", "Key", "")
    for p in providers:
        t.add_row(p["name"], p["model"], p["base_url"], p["api_key_hint"] if p["has_key"] else "none", Text("in use", style="green") if p["is_default"] else "")
    out.print(t)


def find_provider(api: Api, name: str) -> dict:
    for p in api.get("/api/llm")["providers"]:
        if name in (p["name"], p["id"]):
            return p
    raise CliError(f"No provider is called {name}. See kernelagent model list")


def test_host(api: Api, name: str) -> bool:
    with out.status(f"Connecting to {name}"):
        result = api.post(f"/api/hosts/{name}/test")
    if result.get("ok"):
        summary = " · ".join(result.get("output", "").splitlines()[:3]).replace("PRETTY_NAME=", "").replace('"', "")
        out.print(Text(f"Connected: {summary}", style="green"))
        return True
    out.print(Text(result.get("error") or "The host did not accept the connection", style="red"))
    return False


def show_engine_key(api: Api) -> None:
    meta = api.get("/api/connections")
    out.print("Run this on the host, as the user KernelAgent should log in as. It authorises KernelAgent's public key:\n")
    out.print(Text(meta["authorize_command"]), soft_wrap=True)
    out.print(Text("\nTo take access away, delete that line from authorized_keys on the host.", style="dim"))


def host_add(api: Api, args: argparse.Namespace) -> int:
    name = args.name or ask("Name for this host")
    address = args.address or ask("Address (DNS name or IP)", name)
    user = args.user or (ask("User", "root") if sys.stdin.isatty() and not args.address else "root")
    auth = args.auth
    if not auth:
        auth = ask("Sign-in method: engine_key, password, key_file or agent", "engine_key") if sys.stdin.isatty() else "engine_key"
    secret, key_file = None, args.key_file or ""
    if auth == "engine_key" and sys.stdin.isatty() and not args.yes:
        show_engine_key(api)
        ask("\nPress Enter when the command has been run on the host")
    elif auth == "password":
        secret = secret_from(args.secret_env, f"Password for {user}@{address} (hidden): ", required=True)
    elif auth == "private_key":
        if not args.secret_env:
            raise CliError("For a private key, use --auth key_file --key-file PATH, or --secret-env with a variable that holds the key")
        secret = secret_from(args.secret_env, "")
    elif auth == "key_file" and not key_file:
        key_file = ask("Path of the key file on this machine")
    body = {"name": name, "address": address, "user": user, "port": args.port, "auth": auth, "secret": secret, "key_file": key_file,
            "become": args.become, "tags": args.tag or [], "description": args.description or ""}
    saved = api.post("/api/hosts", body)
    out.print(f"Saved {saved['name']}")
    return 0 if test_host(api, saved["name"]) else 1


def list_hosts(api: Api) -> None:
    hosts = api.get("/api/hosts")
    if not hosts:
        out.print("No host is connected. Add one with kernelagent hosts add")
        return
    t = table("Host", "Login", "Sign-in", "Tags", "From")
    for h in hosts:
        port = f":{h['port']}" if h["port"] != 22 else ""
        t.add_row(Text(h["name"], style="cyan"), f"{h['user']}@{h['address']}{port}", h["auth"].replace("_", " ") + (" · sudo" if h["become"] else ""),
                  ", ".join(h["tags"]), "inventory file" if h["source"] != "ui" else "added here")
    out.print(t)


def show_mcp(servers: list[dict]) -> None:
    if not servers:
        out.print("No MCP server is connected. Add one with kernelagent mcp add NAME URL")
        return
    t = table("Server", "URL", "State", "Tools given", "Withheld")
    for s in servers:
        state = Text("no address yet", style="yellow") if not s.get("configured", True) else Text("disabled", style="dim") if not s["enabled"] else Text("connected", style="green") if s["ok"] else Text(s["error"] or "unreachable", style="red")
        given = sum(1 for tool in s["tools"] if tool["exposed"])
        t.add_row(Text(s["name"], style="cyan"), s["url"], state, str(given), str(len(s["tools"]) - given))
    out.print(t)


# ── skills ───────────────────────────────────────────────────────────────────

def skill_file(path: str) -> str:
    file = Path(path).expanduser()
    if file.is_dir():
        file = file / "SKILL.md"
    try:
        return file.read_text(encoding="utf-8")
    except OSError as exc:
        raise CliError(f"{file} cannot be read: {exc.strerror}") from exc


def show_warnings(warnings_: list[str]) -> None:
    for warning in warnings_:
        out.print(Text("  " + warning, style="yellow"), soft_wrap=True)


def skill_add(api: Api, path: str, check_only: bool) -> int:
    text = skill_file(path)
    checked = api.post("/api/skills/check", {"text": text})
    if check_only:
        out.print(Text.assemble((checked["name"], "cyan"), " is a valid skill"))
        show_warnings(checked["warnings"])
        return 0
    if checked.get("replaces") in ("builtin", "learned"):
        out.print(Text(f"This replaces the {checked['replaces'].replace('builtin', 'built-in')} skill {checked['name']} for this engine. "
                       f"Remove yours to get it back: kernelagent skills remove {checked['name']}", style="dim"))
    saved = api.post("/api/skills", {"text": text})
    out.print(Text.assemble("Saved ", (saved["name"], "cyan"), ". The agent sees it from the next message on"))
    show_warnings(saved["warnings"])
    return 0


def skill_new(api: Api, name: str, directory: str) -> int:
    text = api.get("/api/skills/template", name=name)["text"]
    folder = Path(directory).expanduser() / name
    file = folder / "SKILL.md"
    if file.exists():
        raise CliError(f"{file} already exists")
    folder.mkdir(parents=True, exist_ok=True)
    file.write_text(text, encoding="utf-8")
    out.print(f"Wrote {file}")
    out.print(Text(f"Edit it, then: kernelagent skills add {file}", style="dim"))
    return 0


# ── setup ────────────────────────────────────────────────────────────────────

def setup(api: Api) -> int:
    if not sys.stdin.isatty():
        raise CliError("Setup asks questions. Run it in a terminal, or use the model, hosts and mcp commands")
    status = api.get("/api/status")
    out.print(Text("KernelAgent setup", style="bold"))
    out.print(Text("Three things to connect. Each can be skipped and done later.\n", style="dim"))

    out.print(Text("1  A model", style="bold"))
    if status["llm"]:
        out.print(f"   Connected: {status['llm']['name']} ({status['llm']['model']})")
    if not status["llm"] or yes("   Add another model?"):
        out.print(Text("   Output of commands run on your hosts is sent to this endpoint.", style="dim"))
        preset = ask("   Provider: anthropic, openai, ollama or other", "anthropic")
        if preset in PRESETS:
            with contextlib.suppress(CliError):
                model_add(api, argparse.Namespace(preset=preset, name="", base_url="", model="", api_key_env=None))
        else:
            out.print("   Skipped")

    out.print(Text("\n2  A host", style="bold"))
    if status["hosts"]:
        out.print(f"   {plural(status['hosts'], 'host')} connected")
    if yes("   Add a host now?"):
        try:
            host_add(api, argparse.Namespace(name="", address="", user="", auth="", key_file="", secret_env=None, port=22,
                                             become=False, tag=[], description="", yes=False))
        except CliError as exc:
            out.print(Text(f"   {exc}", style="red"))

    out.print(Text("\n3  An MCP server (optional)", style="bold"))
    out.print(Text("   The agent is given its read-only tools. The rest are withheld.", style="dim"))
    if yes("   Add an MCP server now?"):
        name, url = ask("   Name"), ask("   URL")
        try:
            show_mcp(api.post("/api/mcp", {"name": name, "url": url, "api_key": secret_from(None, "   API key (hidden, empty for none): ")}))
        except CliError as exc:
            out.print(Text(f"   {exc}", style="red"))

    out.print()
    show_status(api)
    out.print(Text("\nStart a chat with kernelagent, or open the web UI with kernelagent open", style="dim"))
    return 0


# ── commands ─────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kernelagent", description="KernelAgent: an AI operations agent for your Linux and SAP fleet. "
                                     "Bring your own LLM, give it a role, approve every change before it runs.")
    parser.add_argument("--version", action="version", version=f"kernelagent {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="command")

    p = sub.add_parser("chat", help="talk to the agent (the default)")
    p.add_argument("-m", "--message", help="send one message, print the answer and exit")
    p.add_argument("-s", "--session", help="continue the chat with this id")
    p.add_argument("-p", "--profile", default="", help="the role the agent takes on, e.g. rca-investigator (see: kernelagent profiles)")

    p = sub.add_parser("serve", help="run KernelAgent and its web UI")
    p.add_argument("--host", default="", help="address to listen on (default 127.0.0.1)")
    p.add_argument("--port", type=int, default=0, help="port (default 8010)")
    p.add_argument("--no-browser", action="store_true", help="do not open the web UI")
    p = sub.add_parser("open", help="print the link to the web UI and open it")
    p.add_argument("--no-browser", action="store_true", help="only print the link")
    sub.add_parser("setup", help="connect a model, a host and an MCP server, step by step")
    sub.add_parser("status", help="what KernelAgent is connected to")
    sub.add_parser("ingest", help="(re)build the local SUSE documentation index")
    p = sub.add_parser("token", help="the local access token of the web UI and the API")
    p.add_argument("action", choices=["rotate"], help="rotate: replace it, so every old link and copy stops working")

    p = sub.add_parser("profiles", help="roles the agent can take on (RCA investigator, cluster doctor, ...), and yours")
    s = p.add_subparsers(dest="action", metavar="action")
    s.add_parser("list", help="list them")
    s.add_parser("show").add_argument("name")
    a = s.add_parser("new", help="write a profile template to edit")
    a.add_argument("name")
    a.add_argument("-o", "--dir", default=".", help="where to create NAME.md")
    s.add_parser("add", help="install a profile file (replaces yours of the same name)").add_argument("path")
    s.add_parser("remove").add_argument("name")

    p = sub.add_parser("model", help="the model the agent thinks with")
    s = p.add_subparsers(dest="action", metavar="action")
    s.add_parser("list", help="list them")
    a = s.add_parser("add")
    a.add_argument("preset", nargs="?", default="anthropic", choices=list(PRESETS))
    a.add_argument("--name", default="")
    a.add_argument("--model", default="")
    a.add_argument("--base-url", default="")
    a.add_argument("--api-key-env", metavar="VAR", help="environment variable that holds the API key (otherwise you are asked)")
    for action in ("test", "default", "remove"):
        s.add_parser(action).add_argument("name")

    p = sub.add_parser("hosts", help="the machines KernelAgent may log in to")
    s = p.add_subparsers(dest="action", metavar="action")
    s.add_parser("list", help="list them")
    s.add_parser("key", help="show the command that authorises KernelAgent's SSH key on a host")
    a = s.add_parser("add")
    a.add_argument("name", nargs="?", default="")
    a.add_argument("address", nargs="?", default="")
    a.add_argument("--user", default="")
    a.add_argument("--port", type=int, default=22)
    a.add_argument("--auth", default="", choices=["", "engine_key", "password", "private_key", "key_file", "agent"])
    a.add_argument("--key-file", default="")
    a.add_argument("--secret-env", metavar="VAR", help="environment variable that holds the password or private key")
    a.add_argument("--become", action="store_true", help="use sudo for commands")
    a.add_argument("--tag", action="append")
    a.add_argument("--description", default="")
    a.add_argument("-y", "--yes", action="store_true", help="do not pause to show the KernelAgent key")
    for action in ("test", "remove"):
        s.add_parser(action).add_argument("name")

    p = sub.add_parser("mcp", help="MCP servers the agent may read from")
    s = p.add_subparsers(dest="action", metavar="action")
    s.add_parser("list", help="list them")
    s.add_parser("refresh")
    a = s.add_parser("add")
    a.add_argument("name")
    a.add_argument("url")
    a.add_argument("--api-key-env", metavar="VAR")
    a.add_argument("--allow", action="append", metavar="TOOL", help="give the agent this tool although it is not read-only")
    s.add_parser("remove").add_argument("name")

    p = sub.add_parser("skills", help="the runbooks the agent follows, and yours")
    s = p.add_subparsers(dest="action", metavar="action")
    s.add_parser("list", help="list them").add_argument("--source", default="", choices=["", "builtin", "user", "learned"])
    s.add_parser("show").add_argument("name")
    a = s.add_parser("new", help="write a SKILL.md template to edit")
    a.add_argument("name")
    a.add_argument("-o", "--dir", default=".", help="where to create NAME/SKILL.md")
    a = s.add_parser("add", help="install a SKILL.md file or a folder that holds one")
    a.add_argument("path")
    a.add_argument("--check", action="store_true", help="validate only, do not install")
    s.add_parser("remove").add_argument("name")

    p = sub.add_parser("approvals", help="plans that wait for a decision")
    s = p.add_subparsers(dest="action", metavar="action")
    s.add_parser("list", help="list them").add_argument("--all", action="store_true")
    s.add_parser("show").add_argument("id")
    a = s.add_parser("approve")
    a.add_argument("id")
    a.add_argument("-y", "--yes", action="store_true", help="do not ask (refused for high-risk plans)")
    a = s.add_parser("reject")
    a.add_argument("id")
    a.add_argument("-m", "--note", default="")
    a = s.add_parser("rollback")
    a.add_argument("id")
    a.add_argument("-y", "--yes", action="store_true")

    sub.add_parser("incidents", help="what KernelAgent remembers").add_argument("query", nargs="?", default="")
    return parser


def dispatch(api: Api, args: argparse.Namespace) -> int:
    command, action = args.command, getattr(args, "action", None)
    if command in (None, "chat"):
        return chat(api, getattr(args, "message", None), getattr(args, "session", None), getattr(args, "profile", ""))
    if command == "profiles":
        return profiles_command(api, args)
    if command == "setup":
        return setup(api)
    if command == "status":
        show_status(api)
    elif command == "model":
        if action == "add":
            return model_add(api, args)
        if action in (None, "list"):
            list_models(api)
        else:
            provider = find_provider(api, args.name)
            if action == "test":
                return 0 if test_model(api, provider["id"]) else 1
            if action == "default":
                api.post(f"/api/llm/{provider['id']}/default")
                out.print(f"The agent now uses {provider['name']}")
            else:
                api.call("DELETE", f"/api/llm/{provider['id']}")
                out.print(f"Removed {provider['name']}")
    elif command == "hosts":
        if action == "add":
            return host_add(api, args)
        if action == "key":
            show_engine_key(api)
        elif action == "test":
            return 0 if test_host(api, args.name) else 1
        elif action == "remove":
            api.call("DELETE", f"/api/hosts/{args.name}")
            out.print(f"Removed {args.name}")
        else:
            list_hosts(api)
    elif command == "mcp":
        if action == "add":
            body = {"name": args.name, "url": args.url, "allow_tools": args.allow or [],
                    "api_key": secret_from(args.api_key_env, "API key (hidden, empty for none): ")}
            show_mcp(api.post("/api/mcp", body))
        elif action == "remove":
            show_mcp(api.call("DELETE", f"/api/mcp/{args.name}"))
        elif action == "refresh":
            show_mcp(api.post("/api/mcp/refresh"))
        else:
            show_mcp(api.get("/api/mcp"))
    elif command == "skills":
        if action == "add":
            return skill_add(api, args.path, args.check)
        if action == "new":
            return skill_new(api, args.name, args.dir)
        if action == "show":
            skill = api.get(f"/api/skills/{args.name}")
            out.print(Text.assemble((skill["name"], "bold cyan"), (f"  {skill['category']} · {skill['source']}", "dim")))
            out.print(skill["description"] + "\n")
            out.print(Markdown(skill["body"]))
        elif action == "remove":
            api.call("DELETE", f"/api/skills/{args.name}")
            out.print(f"Removed {args.name}")
        else:
            list_skills(api, getattr(args, "source", ""))
    elif command == "approvals":
        if action == "show":
            show_plan(api.get(f"/api/approvals/{args.id}"))
        elif action == "approve":
            approve(api, args.id, args.yes)
        elif action == "reject":
            reject(api, args.id, args.note)
        elif action == "rollback":
            rollback(api, args.id, args.yes)
        else:
            list_approvals(api, getattr(args, "all", False))
    elif command == "incidents":
        data = api.get("/api/incidents", q=args.query)
        if not data["incidents"]:
            out.print("No incident matches" if args.query else "Nothing remembered yet")
        for incident in data["incidents"]:
            out.print(Text.assemble(word(incident["outcome"]), "  ", (incident["title"], "bold"),
                                    (f"  {', '.join(incident['hosts']) or 'no host'} · {ago(incident['created_at'])}", "dim")))
            for label in ("symptom", "cause", "resolution", "lesson"):
                if incident.get(label):
                    out.print(Text.assemble((f"  {label}: ", "dim"), incident[label]))
    return 0


def profiles_command(api: Api, args: argparse.Namespace) -> int:
    action = getattr(args, "action", None)
    if action == "show":
        profile = api.get(f"/api/profiles/{args.name}")
        show_role(profile)
        out.print(Text.assemble(("runbooks: ", "dim"), ", ".join(profile["skills"]) or "none"))
        if profile["deny_tools"]:
            out.print(Text.assemble(("denied tools: ", "dim"), ", ".join(profile["deny_tools"])))
        out.print()
        out.print(Markdown(profile["text"].split("---", 2)[-1]))
    elif action == "new":
        folder = Path(args.dir).expanduser()
        folder.mkdir(parents=True, exist_ok=True)
        file = folder / f"{args.name}.md"
        if file.exists():
            raise CliError(f"{file} exists already")
        file.write_text(api.get("/api/profiles/template", name=args.name)["text"], encoding="utf-8")
        out.print(f"Wrote {file}")
        out.print(Text(f"Edit it, then: kernelagent profiles add {file}", style="dim"))
    elif action == "add":
        try:
            text = Path(args.path).expanduser().read_text(encoding="utf-8")
        except OSError as exc:
            raise CliError(f"Cannot read {args.path}: {exc.strerror}") from exc
        saved = api.post("/api/profiles", {"text": text})
        out.print(Text.assemble("Saved profile ", (saved["name"], "magenta")))
        if saved["missing_skills"]:
            out.print(Text(f"These runbooks do not exist and are skipped: {', '.join(saved['missing_skills'])}", style="yellow"))
    elif action == "remove":
        result = api.call("DELETE", f"/api/profiles/{args.name}")
        out.print(f"Removed {args.name}" + (" (the built-in one is back)" if result["builtin_restored"] else ""))
    else:
        list_profiles(api)
    return 0


def rotate_token() -> int:
    settings = load_settings()
    if settings.api_token:
        raise CliError("The token is set with KERNELAGENT_API_TOKEN. Change it there and restart KernelAgent.")
    from .crypto import rotate_api_token
    rotate_api_token(settings.data_dir)
    out.print(f"A new token is in {settings.data_dir / 'api_token'}. Old links and copies no longer work once "
              "KernelAgent restarts.")
    out.print(Text("Restart kernelagent serve, then open the new link with: kernelagent open", style="dim"))
    return 0


def sign_in_link(url: str, token: str) -> str:
    return f"{url}/#token={token}"


def act_as_owner(home: Path) -> str:
    """Under sudo on a server install, become the user who owns the data folder (the kernelagent service user), so
    that everything written there stays theirs and root never owns a file the service must read. Returns the user
    switched to, or "" when nothing changed."""
    if not hasattr(os, "geteuid") or os.geteuid() != 0:
        return ""
    try:
        owner = home.stat()
    except OSError:
        return ""
    if owner.st_uid == 0:
        return ""
    import pwd
    user = pwd.getpwuid(owner.st_uid)
    os.initgroups(user.pw_name, user.pw_gid)
    os.setgid(user.pw_gid)
    os.setuid(user.pw_uid)
    os.environ.update(HOME=user.pw_dir, USER=user.pw_name, LOGNAME=user.pw_name)
    return user.pw_name


def no_access(exc: PermissionError) -> str:
    where = exc.filename or default_home()
    return (f"No access to {where}. On a server install the data belongs to the kernelagent service: run the command "
            "with sudo, or open the web UI.")


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    load_environment()
    act_as_owner(default_home())
    try:
        if args.command == "serve":
            from .__main__ import main as serve
            serve(host=args.host, port=args.port, browser=not args.no_browser)
            return 0
        if args.command == "ingest":
            from .kb.__main__ import main as ingest
            return ingest(["ingest"]) or 0
        if args.command == "token":
            return rotate_token()
        if args.command == "open":
            with connect(embed=False) as api:
                # Behind a reverse proxy the engine answers here on an inner address; people open the public one.
                public = "" if os.environ.get("KERNELAGENT_URL") else load_settings().public_url
                link = sign_in_link(public or api.base_url, api.token)
            out.print(Text(link), soft_wrap=True)
            out.print(Text("The link carries your local token. Treat it like a password.", style="dim"))
            if not args.no_browser:
                with contextlib.suppress(webbrowser.Error):
                    webbrowser.open(link)
            return 0
        with connect() as api:
            return dispatch(api, args)
    except CliError as exc:
        err.print(Text(str(exc), style="red"))
        return 1
    except PermissionError as exc:
        err.print(Text(no_access(exc), style="red"))
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
