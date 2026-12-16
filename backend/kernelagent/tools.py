"""The tools the agent can call. Everything that touches a host goes through here.

A call is carried out for the person (or scheduled task) the turn belongs to. Which tools that person's role allows
is checked when the tools are offered and again on every call, against ``access.py`` and not against anything the
model says."""
from __future__ import annotations

import asyncio
import collections
import ipaddress
import json
import re
from dataclasses import dataclass, field
from typing import Callable

from . import charts, guard, reports
from .access import Principal
from .config import Settings
from .connections import _ADDRESS, _HOST_NAME, _USER
from .db import Database
from .inventory import Inventory
from .kb import KnowledgeBase
from .learning import IncidentMemory, OUTCOMES, render
from .llm import ToolSpec
from .mcp_client import McpBridge, McpError
from .mlm import MlmApi, MlmError, forbidden as mlm_forbidden, reads as mlm_reads
from .observe import Catalog, other_machine
from .memory import Memory, MemoryRefused
from .policy import classify, redact
from .profiles import Profile
from .webdocs import DocsFetcher
from .remediation import PlanError, RemediationService, summarize
from .skills import SkillLibrary
from .ssh import Executor, clip

UNATTENDED = frozenset({"request_host_access", "memory_save", "skill_save"})     # not offered when nobody is watching

_STEP_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "description": "What this step does, in a few words."},
        "command": {"type": "string", "description": "Exact shell command, run as the inventory user (usually root)."},
        "rollback_command": {"type": "string", "description": "Command that undoes this step. On rollback it runs after this step's backup_paths have been restored, so a service restart given here picks up the restored file. Omit only if the step cannot be undone or backup_paths/snapshot cover it."},
        "verify_command": {"type": "string", "description": "Read-only command that exits 0 only if the step worked."},
        "backup_paths": {"type": "array", "items": {"type": "string"}, "description": "Absolute paths of files this step edits or creates; saved before the plan starts and restored on rollback."},
        "timeout": {"type": "integer", "description": "Seconds allowed for the command (default 300)."},
    },
    "required": ["title", "command"],
}


def _spec(name: str, description: str, properties: dict, required: list[str]) -> ToolSpec:
    return ToolSpec(name, description, {"type": "object", "properties": properties, "required": required})


BUILTIN_SPECS = [
    _spec("skill_view", "Load the full runbook of a skill listed in the system prompt. Do this before working on the topic it covers.",
          {"name": {"type": "string", "description": "Skill name, e.g. hana-system-replication"}}, ["name"]),
    _spec("kb_search", "Search the indexed official SUSE documentation. Returns matching sections with their URL. Use it to find the documented procedure before recommending a change.",
          {"query": {"type": "string", "description": "Keywords: product terms, command names, error text."},
           "product": {"type": "string", "description": "Optional filter, comma-separated: sles, sle-ha, sles-sap, sbp-sap, trento, mlm, liberty."},
           "limit": {"type": "integer", "description": "Number of results (default 6, max 20)."}}, ["query"]),
    _spec("kb_read", "Read the full text of one documentation section returned by kb_search.",
          {"id": {"type": "integer", "description": "Section id from kb_search."}}, ["id"]),
    _spec("docs_fetch", "Read one page of official documentation from the web: documentation.suse.com (every SUSE guide, any version), SUSE support articles (www.suse.com/support/kb/), CVE pages (www.suse.com/security/cve/), patch announcements (www.suse.com/support/update/) and the Uyuni documentation and API reference (www.uyuni-project.org). Other sites are refused. Use it when the indexed documentation (kb_search) does not hold what you need. Give an address from kb_search, a tool result or a page you read; never guess one. Returns the page's text and the documentation links on it.",
          {"url": {"type": "string", "description": "https address of the page. A #fragment selects that section of a long single-page guide."},
           "find": {"type": "string", "description": "Optional words to look for: only the passages around them are returned."}}, ["url"]),
    _spec("list_hosts", "List the hosts in the inventory, optionally filtered by tag.",
          {"tag": {"type": "string"}}, []),
    _spec("request_host_access", "Ask the operator to connect a machine that is not in the inventory, for instance one that Trento or Multi-Linux Manager reports, when you need to log in to it. They get a form in the chat; the sign-in details go from that form to the engine and never pass through this conversation. Use it when the operator names a host you cannot find, or when the inventory is empty. Never ask for a password or a key in the chat instead.",
          {"reason": {"type": "string", "description": "One sentence for the operator: what you need the machine for."},
           "address": {"type": "string", "description": "IP address or DNS name, as the operator or an integration's result gave it. Never guess it."},
           "name": {"type": "string", "description": "Short inventory name to suggest: the host name the integration uses, without the domain, e.g. db-prod-1."},
           "user": {"type": "string", "description": "Login user, only if the operator named one."}}, ["reason"]),
    _spec("ssh_run", "Run one READ-ONLY diagnostic shell command on one or more hosts over SSH and return the output of each. Commands that could change state are refused; put those in propose_remediation. Pipelines of read-only commands are fine.",
          {"hosts": {"type": "array", "items": {"type": "string"}, "description": "Host names, `tag:<tag>` selectors, or `all`."},
           "command": {"type": "string"},
           "timeout": {"type": "integer", "description": "Seconds (default 120, max 900)."}}, ["hosts", "command"]),
    _spec("propose_remediation", "Submit a remediation plan for the operator to approve. They see it in the chat with every command and an Approve and a Reject button; nothing runs until they approve. Hosts are processed one at a time; a failing host stops the rollout and, with auto_rollback, is rolled back.",
          {"title": {"type": "string"},
           "summary": {"type": "string", "description": "Why this is needed, the evidence, and what the plan will do. The operator decides based on this."},
           "hosts": {"type": "array", "items": {"type": "string"}, "description": "Host names, `tag:<tag>` selectors, or `all`."},
           "risk": {"type": "string", "enum": ["low", "medium", "high"], "description": "Your assessment. The engine raises it if the commands warrant."},
           "steps": {"type": "array", "items": _STEP_SCHEMA},
           "precheck_command": {"type": "string", "description": "Read-only command that must exit 0 on a host before anything is changed there."},
           "snapshot": {"type": "string", "enum": ["none", "if_available", "required"], "description": "Take a snapper pre/post snapshot pair around the plan so file and package changes can be undone with snapper undochange."},
           "auto_rollback": {"type": "boolean", "description": "Roll a host back automatically when a step fails (default true)."},
           "doc_refs": {"type": "array", "items": {"type": "string"}, "description": "URLs of the SUSE documentation the plan follows."},
           "skill": {"type": "string", "description": "Skill the plan is based on, if any."}},
          ["title", "summary", "hosts", "steps"]),
    _spec("remediation_status", "Get the current status and per-host results of a remediation plan.",
          {"id": {"type": "string"}}, ["id"]),
    _spec("memory_save", "Keep durable facts for future chats. Target \"environment\" holds facts about the systems (SIDs, instance numbers, cluster layout, site conventions) target \"user\" holds how the operator wants to be worked with (language, level of detail, preferences they stated). The space is small: one short fact per note, no task progress, nothing that can be looked up quickly. Several operations are applied together, so merge or remove an outdated note in the same call in which you add its replacement.",
          {"target": {"type": "string", "enum": ["environment", "user"], "description": "Default environment."},
           "operations": {"type": "array", "items": {"type": "object", "properties": {
               "op": {"type": "string", "enum": ["add", "patch", "remove"]},
               "text": {"type": "string", "description": "The note, for add and patch."},
               "old": {"type": "string", "description": "For patch and remove: text that occurs in exactly one existing note."}},
               "required": ["op"]}}}, ["operations"]),
    _spec("incident_search", "Search KernelAgent's memory of past incidents and remediations on this fleet: what the symptom was, what caused it, what fixed it and how it ended. Use it at the start of troubleshooting to see whether this has happened before. Results are records of the past; verify current state before relying on them.",
          {"query": {"type": "string", "description": "Keywords: host names, service or resource names, error text. Empty lists the most recent incidents."},
           "limit": {"type": "integer", "description": "Number of results (default 5, max 20)."}}, []),
    _spec("incident_save", "Record an incident in KernelAgent's memory so later chats can recall it, or complete an existing record. Use it when an investigation reached a finding and no remediation plan was involved (remediation outcomes are recorded automatically). State only what the evidence supports.",
          {"id": {"type": "string", "description": "Id of an existing incident to update. Omit to create a new record."},
           "title": {"type": "string", "description": "What happened, in one line, naming the component."},
           "hosts": {"type": "array", "items": {"type": "string"}, "description": "Inventory hosts involved."},
           "symptom": {"type": "string", "description": "What was observed: the error, the failed check, the alert."},
           "cause": {"type": "string", "description": "Root cause as established by evidence, or 'not established'."},
           "resolution": {"type": "string", "description": "What resolved it or what was tried, with the key commands."},
           "lesson": {"type": "string", "description": "The one thing that would save time if this recurs."},
           "outcome": {"type": "string", "enum": ["diagnosed", "resolved", "unresolved"]},
           "tags": {"type": "array", "items": {"type": "string"}, "description": "Short keywords, e.g. pacemaker, hana-sr, disk-space."}},
          []),
    _spec("report_save", "Save a written report (a root cause analysis, an incident review, a health report) so the operator can download it as Markdown and as PDF from a card in this chat. Call it once, at the end, when the investigation is done and you have the evidence; the rca-report skill gives the structure. Pass the complete document in Markdown: it must stand on its own for a reader who has not seen this chat. Every statement in it must come from a tool result in this chat; quote the lines that are evidence. Saving a report changes nothing on any host.",
          {"title": {"type": "string", "description": "The report's title, naming what happened and where, for example 'Root cause analysis: <what> on <machine>'."},
           "markdown": {"type": "string", "description": "The whole report in Markdown: headings, tables, quoted evidence in code blocks, documentation links. No images and no HTML."},
           "hosts": {"type": "array", "items": {"type": "string"}, "description": "The machines the report is about, by the names used in it."}},
          ["title", "markdown"]),
    _spec("skill_save", "Save a skill you learned on this fleet so future chats can load it with skill_view. Use it when a multi-step procedure worked and is likely to recur, when the working path was only found after errors or dead ends, or when the operator corrected your approach - and no existing skill covers it. Saving again under the same name replaces your earlier version. Built-in skills cannot be replaced. Pass the complete SKILL.md: YAML frontmatter between --- lines with name (lowercase letters, digits, dashes), description (when to use the skill, one or two sentences), version, and metadata.kernelagent.category (sap or linux) and tags; then Markdown sections '## Diagnose' (read-only commands in ```bash blocks, one per line, {placeholders} for variable parts - each must be a command ssh_run accepts), '## Interpret' (what the output means), '## Remediation patterns' (steps with command, rollback and verify, for propose_remediation), '## Never' (pitfalls) and '## Documentation' (URLs).",
          {"content": {"type": "string", "description": "The complete SKILL.md text."}}, ["content"]),
]


_API_STEP_SCHEMA = {
    "type": "object",
    "properties": {
        "title": {"type": "string", "description": "What this step does, in a few words."},
        "target": {"type": "string", "enum": ["mlm", "mcp"], "description": "mlm: a Multi-Linux Manager API method (default). mcp: an MCP tool listed as allowed for action plans."},
        "method": {"type": "string", "description": "For mlm, the method's full name as mlm_api_find shows it, e.g. channel.software.syncRepo. For mcp, the tool name listed under MCP integrations, e.g. mcp_uyuni_schedule_apply_patches."},
        "params": {"type": "object", "description": "Parameters by their documented names, without sessionKey. Dates in ISO 8601 with a time zone, e.g. 2026-12-16T22:00:00Z."},
        "rollback_method": {"type": "string", "description": "Method or tool that undoes this step, e.g. schedule.cancelActions or system.provisioning.snapshot.rollbackToSnapshot. Omit only when nothing can undo it."},
        "rollback_params": {"type": "object", "description": "Its parameters. \"$action_ids\" stands for the ids of the actions this step scheduled, \"$action_id\" for the first one."},
        "follow": {"type": "boolean", "description": "Wait until the actions this step scheduled finished on every system before the next step (default true)."},
        "timeout": {"type": "integer", "description": "Seconds to wait for scheduled actions (default 1800)."},
    },
    "required": ["title", "method"],
}

MLM_SPECS = [
    _spec("mlm_api_find", "Find methods of the SUSE Multi-Linux Manager API: give words (\"sync channel\", \"ansible playbook\", \"snapshot rollback\", \"apply errata\") or a namespace (\"ansible\", \"system.provisioning.snapshot\"). Returns each method with its parameters and return type, and whether it reads or changes. Use it before every mlm_api_call or action-plan step: never guess a method name or its parameters.",
          {"query": {"type": "string", "description": "Words, or a namespace to list."},
           "limit": {"type": "integer", "description": "Number of methods (default 25)."}}, ["query"]),
    _spec("mlm_api_call", "Call a Multi-Linux Manager API method that READS (get, list, lookup, find, search, ...), for instance system.listSystems, ansible.listAnsiblePaths, ansible.discoverPlaybooks, schedule.listFailedSystems, system.provisioning.snapshot.listSnapshots. Methods that change something are refused here; put those in propose_action.",
          {"method": {"type": "string", "description": "Full method name as mlm_api_find shows it."},
           "params": {"type": "object", "description": "Parameters by name, without sessionKey."}}, ["method"]),
    _spec("propose_action", "Submit an action plan for the operator to approve: changes made through the Multi-Linux Manager API (sync a channel, apply patches, reboot, run an Ansible playbook, roll back to a snapshot, promote a content project) or through an MCP tool the operator allowed for changes. They see every call with its parameters and an Approve and a Reject button; nothing runs until they approve. Steps run in order; scheduled actions are followed until every system reported back, and a failure stops the plan and, with auto_rollback, undoes the steps that ran. An Ansible playbook runs for real only after the same playbook ran with testMode true in this chat without a failure.",
          {"title": {"type": "string"},
           "summary": {"type": "string", "description": "Why this is needed, the evidence, and what the plan will do. The operator decides based on this."},
           "risk": {"type": "string", "enum": ["low", "medium", "high"], "description": "Your assessment. The engine raises it if the calls warrant."},
           "steps": {"type": "array", "items": _API_STEP_SCHEMA},
           "auto_rollback": {"type": "boolean", "description": "Undo the steps that ran when one fails (default true)."},
           "doc_refs": {"type": "array", "items": {"type": "string"}, "description": "URLs of the SUSE documentation the plan follows."},
           "skill": {"type": "string", "description": "Skill the plan is based on, if any."}},
          ["title", "summary", "steps"]),
]
MLM_TOOLS = frozenset(spec.name for spec in MLM_SPECS[:2])

_REQUIRED = {spec.name: tuple(spec.parameters.get("required") or ()) for spec in BUILTIN_SPECS + MLM_SPECS}


@dataclass
class Ledger:
    """What a chat has consulted so far, as the engine saw it happen. A report's basis is taken from here and not from
    what the model says it did, and so is whether a machine's logs were read before a login is asked for."""
    read: set[str] = field(default_factory=set)             # machines whose logs were queried
    sources: collections.Counter = field(default_factory=collections.Counter)   # queries per connector
    documentation: int = 0                                  # searches and reads of the knowledge base
    skills: set[str] = field(default_factory=set)           # runbooks read
    ran_on: set[str] = field(default_factory=set)           # machines a command ran on
    links: set[str] = field(default_factory=set)            # links that tool results contained
    reviewed: bool = False                                  # the report in work was sent back once already


@dataclass
class Turn:
    """What a tool call belongs to: who it is recorded for, in which chat, under which role profile, and what this
    turn has read so far."""
    who: Principal
    session_id: str | None = None
    profile: Profile | None = None   # the role the agent plays; its tool limits are enforced here, not by the model
    unattended: bool = False         # a scheduled run: nobody is there to answer
    asked: str = ""                  # the operator's message this turn answers
    suspicious: set[str] = field(default_factory=set)      # what tool results in this turn tried (see guard.py)
    ledger: Ledger = field(default_factory=Ledger)         # used when the call belongs to no chat; else the toolbox keeps one per chat


_LINK = re.compile(r"https?://[^\s<>\"'`)\]]+")
_CONFIRMED = re.compile(r"confidence\W{0,6}confirmed", re.I)


def _link_key(link: str) -> str:
    """A link as compared: without its anchor, closing punctuation or case."""
    return link.split("#")[0].rstrip(".,;:/").lower()


_WIDER = re.compile(r"\b(all|other|others|every|each|both|fleet|compare|comparison|rest|peers?|hosts|nodes|machines|"
                    r"systems|servers|everywhere)\b", re.I)
_CONNECT = re.compile(r"\b(connect|log ?in|login|logon|ssh|credentials?|password|add (the |this |that )?(host|machine|server))\b", re.I)


def _names(machine: str, text: str) -> bool:
    """Whether a text names this machine exactly: hana-n2 is not named by hana-n2-dev, nor node2 by node20."""
    return bool(machine) and re.search(rf"(?<![\w.-]){re.escape(machine)}(?![\w-])", text or "", re.I) is not None


async def _resolves(address: str) -> bool:
    """Whether a name the model suggests for a new host leads anywhere. An IP address always does."""
    try:
        ipaddress.ip_address(address)
        return True
    except ValueError:
        pass
    try:
        async with asyncio.timeout(3):
            return bool(await asyncio.get_running_loop().getaddrinfo(address, 22))
    except (OSError, TimeoutError):
        return False


def _clipped(text: str, limit: int) -> str:
    """What an integration returned, cut to size. A gap in the middle of a long list is easily overlooked, and a model
    then takes what it does not see for absent, so the result says so before anything else."""
    if len(text) <= limit:
        return text
    return (f"[Incomplete: {len(text) - limit} of {len(text)} characters are left out of the middle. Do not conclude anything "
            "from what is not shown; ask again with a filter or a narrower query.]\n" + clip(text, limit))


_SYSTEM_NAME = re.compile(r'"(?:system_name|hostname|host_name|fqdn)"\s*:\s*"([A-Za-z0-9][A-Za-z0-9._-]{0,252})"')


def connections_note(text: str, inventory: Inventory) -> str:
    """For a result that lists systems (Multi-Linux Manager's systems, Trento's hosts): which of them the engine can log
    in to. A model left to match names itself tends to answer for the inventory alone and forget the rest."""
    if '"resultType"' in text[:4000]:
        return ""                    # metric samples: a hostname label is not a list of systems, and the rows are not hosts
    names = list(dict.fromkeys(_SYSTEM_NAME.findall(text)))[:300]
    if len(names) < 2:
        return ""
    connected, other = [], []
    for name in names:
        host = inventory.find(name)
        (connected if host else other).append(name if host is None or host.name == name else f"{name} (as {host.name})")
    return (f"[Engine: this result lists {len(names)} systems. Connected, ssh_run works: {', '.join(connected) or 'none'}. "
            f"Not connected, no login: {', '.join(other) or 'none'}. When the operator asks about these systems, show them "
            "the list and say which ones are not connected; to log in to one, ask the operator before calling "
            "request_host_access for it.]\n")


class Toolbox:
    def __init__(self, settings: Settings, db: Database, inventory: Inventory, ssh: Executor, kb: KnowledgeBase,
                 skills: SkillLibrary, remediation: RemediationService, mcp: McpBridge, incidents: IncidentMemory,
                 memory: Memory, missing_mcp: Callable[[], dict[str, str]] = dict, mlm: MlmApi | None = None):
        self.settings, self.db, self.inventory, self.ssh = settings, db, inventory, ssh
        self.kb, self.skills, self.remediation, self.mcp, self.incidents = kb, skills, remediation, mcp, incidents
        self.memory, self.missing_mcp, self.mlm = memory, missing_mcp, mlm
        self.docs = DocsFetcher()
        self.catalog = Catalog(mcp)
        self._ledgers: collections.OrderedDict[str, Ledger] = collections.OrderedDict()   # per chat

    @staticmethod
    def permitted(name: str, turn: Turn) -> bool:
        if turn.profile is not None and turn.profile.denies(name):
            return False
        return not (turn.unattended and name in UNATTENDED)

    def specs(self, turn: Turn) -> list[ToolSpec]:
        specs = [spec for spec in BUILTIN_SPECS if self.permitted(spec.name, turn)
                 and (spec.name != "docs_fetch" or self.settings.docs_fetch)]
        mlm = self.mlm is not None and self.mlm.configured
        for spec in MLM_SPECS:
            # propose_action also carries the MCP tools the operator allowed for changes
            offered = mlm if spec.name in MLM_TOOLS else (mlm or bool(self.mcp.action_tools()))
            if offered and self.permitted(spec.name, turn):
                specs.append(spec)
        for tool in self.mcp.exposed_tools():
            if not self.permitted(tool.exposed_as, turn):
                continue
            specs.append(ToolSpec(tool.exposed_as, f"[MCP {tool.server}] {tool.description}"[:1024], tool.schema))
        return specs

    async def check_integrations(self) -> None:
        """Before a chat turn: make sure what the agent is told about the MCP servers is current."""
        await self.mcp.ensure_fresh()
        if self.mlm is not None and self.mlm.configured:
            try:
                async with asyncio.timeout(15):
                    await self.mlm.check()
            except TimeoutError:
                pass
        try:                                  # what the metrics and logs connectors hold; a slow one holds up nothing
            async with asyncio.timeout(20):
                await self.catalog.refresh()
        except TimeoutError:
            pass

    def mcp_summary(self) -> str:
        """One line per configured MCP server: whether it is connected right now and what it is for."""
        lines = []
        for name, server in self.mcp.servers.items():
            status = self.mcp.status.get(name)
            about = f": {server.description}" if server.description else ""
            if status is None:
                lines.append(f"- {name}{about}. NOT CHECKED YET, its tools are not available in this turn")
            elif not status.ok:
                lines.append(f"- {name}{about}. UNREACHABLE right now, its tools are not available in this turn")
            else:
                count = sum(1 for tool in status.tools if tool.exposed)
                lines.append(f"- {name}{about}. Connected, {count} read-only tools named mcp_{name}_*" if count else
                             f"- {name}{about}. Connected, but it offers no read-only tools")
                changes = [tool for tool in status.tools if tool.action]
                if changes:
                    lines.append("  Allowed for action plans (propose_action, target mcp; never called directly): " + "; ".join(
                        f"{tool.exposed_as}({', '.join((tool.schema.get('properties') or {}).keys())})" for tool in changes[:30]))
        if self.mlm is not None and self.mlm.configured:
            state = self.mlm.status
            where = self.mlm.config.url
            if state.ok:
                lines.append(f"- Multi-Linux Manager API at {where}, API version {state.version}. Connected: find methods with "
                             "mlm_api_find, read with mlm_api_call, change through propose_action. It reaches what the "
                             "Multi-Linux Manager web UI can do: systems, patches, channels and their sync, content lifecycle, "
                             "snapshots, Ansible control nodes and playbooks, configuration channels, scheduled actions.")
            else:
                lines.append(f"- Multi-Linux Manager API at {where}. " + (
                    f"UNREACHABLE right now ({state.error[:200]}); its calls will fail until it is back" if state.error else
                    "NOT CHECKED YET"))
        for name, purpose in self.missing_mcp().items():
            lines.append(f"- {name}: {purpose}. NOT SET UP YET: the user adds its address under Settings, Connectors")
        held = self.catalog.summary()
        return "\n".join(lines) + (f"\n\n{held}" if held and lines else "")

    async def call(self, name: str, args: dict, turn: Turn) -> tuple[str, dict]:
        """Run a tool. Returns (text for the model, metadata for the UI). Never raises, never hangs."""
        if not self.permitted(name, turn):
            profile = turn.profile.title if turn.profile is not None and turn.profile.denies(name) else ""
            self.db.audit(turn.who.name, "tool.refused", {"tool": name[:80], "profile": profile, "session": turn.session_id})
            return (f"Refused: {name} is not available " + (f"in the role {profile}, which does not allow it. Say so, and give your "
                    "recommendation as text instead; there is no way around it." if profile else "in a scheduled run.")), {"error": True, "refused": True}
        if turn.suspicious and name in guard.PERSISTENT:
            return guard.REFUSED.format(reasons="; ".join(sorted(turn.suspicious))), {"error": True, "refused": True}
        output, meta = guard.checked(name, *await self._run(name, args, turn))
        self._record(name, args, output, meta, turn)
        if meta.get("suspicious"):
            turn.suspicious.update(meta["suspicious"])
            self.db.audit("engine", "guard.suspicious_output", {"tool": name, "session": turn.session_id, "reasons": meta["suspicious"]})
        return output, meta

    async def _run(self, name: str, args: dict, turn: Turn) -> tuple[str, dict]:
        """A model can send anything: unknown names, missing arguments, wrong types. Every such case comes back as
        text the model can act on, and every call is bounded in time."""
        handler = getattr(self, f"_t_{name}", None) if name in _REQUIRED else None
        if not isinstance(args, dict):
            return "Arguments must be a JSON object.", {"error": True}
        missing = [key for key in _REQUIRED.get(name, ()) if args.get(key) in (None, "", [])]
        if missing:
            return f"Missing required argument(s) for {name}: {', '.join(missing)}.", {"error": True}
        try:
            async with asyncio.timeout(self.settings.tool_timeout):
                if handler is not None:
                    return await handler(args, turn)
                if self.mcp.has(name):
                    if wrong := charts.timestamp_misuse(str(args.get("query") or "")):
                        return wrong, {"error": True}
                    text = await self.mcp.call(name, args)
                    # Metric samples are drawn for the operator, from the full result and not the clipped text.
                    chart = charts.from_result(text, str(args.get("query") or ""))
                    if chart:
                        return charts.for_model(chart, text, self.settings.tool_output_chars), {"chart": chart}
                    head = (self._wrong_machine(name, args, turn) + connections_note(text, self.inventory) + charts.series_count(text)
                            + charts.ages(text, str(args.get("query") or "")))
                    return head + _clipped(text, self.settings.tool_output_chars), {}
            return f"Unknown tool: {name}. Use only the tools you were given.", {"error": True}
        except TimeoutError:
            return (f"{name} did not finish within {self.settings.tool_timeout}s and was abandoned.",
                    {"error": True, "timed_out": True})
        except (PlanError, McpError, MlmError, MemoryRefused, KeyError, ValueError, TypeError) as exc:
            message = exc.args[0] if isinstance(exc, KeyError) and exc.args else str(exc)
            return f"Error: {message}", {"error": True}
        except Exception as exc:  # noqa: BLE001 - a tool bug must reach the model as text, not kill the turn
            return f"Tool {name} failed: {exc.__class__.__name__}: {exc}", {"error": True}

    # ── handlers ───────────────────────────────────────────────────────────
    async def _t_skill_view(self, args: dict, turn: Turn) -> tuple[str, dict]:
        skill = self.skills.get(str(args.get("name", "")))
        if skill is None:
            return f"No skill named '{args.get('name')}'. Available: {', '.join(sorted(self.skills.skills))}", {"error": True}
        self.db.touch_skill(skill.name)
        origin = "\n(Learned on this fleet by KernelAgent, not a vetted built-in runbook.)" if skill.source == "learned" else ""
        return f"# Skill: {skill.name} (v{skill.version}){origin}\n\n{skill.body}", {"skill": skill.name}

    async def _t_kb_search(self, args: dict, turn: Turn) -> tuple[str, dict]:
        hits = self.kb.search(str(args.get("query", "")), args.get("product") or None, int(args.get("limit") or 6))
        if not hits:
            empty = self.kb.status()["chunks"] == 0
            return ("The knowledge base is empty; the user needs to run `kernelagent ingest`."
                    if empty else "No documentation sections matched. Try different or fewer keywords."), {}
        blocks = [
            f"[{h['id']}] {h['doc_title']} :: {h['section']}\n    {h['url']}\n    {h['snippet'].strip()}"
            for h in hits
        ]
        return "\n\n".join(blocks) + "\n\nUse kb_read(id) for the full section.", {"hits": len(hits)}

    async def _t_kb_read(self, args: dict, turn: Turn) -> tuple[str, dict]:
        chunk = self.kb.get(int(args.get("id", 0)))
        if chunk is None:
            return "No such documentation section.", {"error": True}
        return f"{chunk['doc_title']} :: {chunk['section']}\nSource: {chunk['url']}\n\n{chunk['body']}", {}

    async def _t_docs_fetch(self, args: dict, turn: Turn) -> tuple[str, dict]:
        if not self.settings.docs_fetch:
            return "Reading documentation from the web is switched off on this installation.", {"error": True}
        page = await self.docs.fetch(str(args["url"])[:2000], str(args.get("find") or "")[:200])
        head = f"{page['title']}\n{page['url']}\n"
        if page["matched"] is False:
            head += f"[Nothing on this page matches {args.get('find')!r}; the whole page follows.]\n"
        links = ("\n\nDocumentation links on this page:\n" + "\n".join(page["links"][:40])) if page["links"] else ""
        room = max(2000, self.settings.tool_output_chars - len(head) - len(links))
        return head + "\n" + _clipped(page["text"], room) + links, {"url": page["url"]}

    async def _t_list_hosts(self, args: dict, turn: Turn) -> tuple[str, dict]:
        tag = str(args.get("tag") or "")
        hosts = [h.public() for h in self.inventory.hosts.values() if not tag or tag in h.tags]
        for h in hosts:
            h.pop("auth", None)
        return json.dumps(hosts, indent=1) if hosts else "No hosts match.", {}

    def _logs_of(self, machine: str) -> tuple[str, str, str] | None:
        """(connector, machine label, exact name) when a logs connector holds logs of this machine."""
        short = machine.lower().split(".")[0]
        for server, (label, values) in self.catalog.machines.items():
            for value in values:
                if short and value.lower().split(".")[0] == short:
                    return server, label, value
        return None

    def _ledger(self, turn: Turn) -> Ledger:
        """The chat's ledger. Kept per chat, so a follow-up message does not start over."""
        if not turn.session_id:
            return turn.ledger
        ledger = self._ledgers.setdefault(turn.session_id, Ledger())
        self._ledgers.move_to_end(turn.session_id)
        while len(self._ledgers) > 500:
            self._ledgers.popitem(last=False)
        return ledger

    def _record(self, name: str, args: dict, output: str, meta: dict, turn: Turn) -> None:
        """Note what a successful call consulted."""
        if meta.get("error"):
            return
        ledger = self._ledger(turn)
        if len(ledger.links) < 2000:
            ledger.links.update(_link_key(link) for link in _LINK.findall(output))
        if name in ("kb_search", "kb_read", "docs_fetch"):
            ledger.documentation += 1
        elif name == "skill_view" and meta.get("skill"):
            ledger.skills.add(meta["skill"])
        elif name == "ssh_run":
            ledger.ran_on.update(meta.get("ran_on") or [])
        elif tool := next((t for t in self.mcp.exposed_tools() if t.exposed_as == name), None):
            ledger.sources[tool.server] += 1
            if tool.server in self.catalog.machines:
                said = json.dumps(args, default=str)
                ledger.read.update(v.lower() for v in self.catalog.machines[tool.server][1] if _names(v, said))

    def _asked_about(self, turn: Turn) -> list[str]:
        """Machines the operator's message names that the observing connectors know and that are not connected."""
        known = {value for _, values in self.catalog.machines.values() for value in values}
        return sorted(m for m in known if self.inventory.find(m) is None and _names(m, turn.asked))

    def _elsewhere(self, turn: Turn, hosts: list) -> tuple[str, bool]:
        """For ssh_run, when the operator asked about a machine that is not connected and the command is for other
        machines: (what to tell the model, whether to refuse). A model that cannot log in to the machine it was asked
        about tends to investigate a connected one with a similar name and report that. The engine refuses it, unless
        the operator's own message names those machines too or widens the question to the others."""
        named = self._asked_about(turn)
        if not named or not hosts:
            return "", False
        about, ran = ", ".join(named), ", ".join(h.name for h in hosts)
        wanted = _WIDER.search(turn.asked) or any(_names(h.name, turn.asked) or _names(h.address, turn.asked) for h in hosts)
        if not wanted:
            return (f"Not run: the operator asked about {about}, which is not connected, and {ran} is a different "
                    f"machine. Nothing {ran} shows says anything about {about}. Work from what the logs and metrics "
                    f"connectors hold about {about}, and name what only a login there could add. If a comparison with "
                    f"{ran} would help, say so and let the operator ask for it."), True
        return (f"[Engine: the operator asked about {about}, which is not connected. This ran on {ran}: what follows is "
                f"about {ran} only. Do not conclude anything about {about} from it, and do not propose a change from it.]\n\n"), False

    def _wrong_machine(self, name: str, args: dict, turn: Turn) -> str:
        """For a logs query: a warning when it selects another machine than the one the operator asked about."""
        tool = next((t for t in self.mcp.exposed_tools() if t.exposed_as == name), None)
        if tool is None or tool.server not in self.catalog.machines or not turn.asked:
            return ""
        label, values = self.catalog.machines[tool.server]
        return other_machine(str(args.get("query") or ""), turn.asked, label, values)

    async def _reported_address(self, name: str) -> str:
        """The IP address the systems management integration (Multi-Linux Manager's system details) reports for a
        machine, or "". The engine asks itself: a model tends to give one machine another's address."""
        tool = next((t.exposed_as for t in self.mcp.exposed_tools() if t.exposed_as.endswith("_get_system_details")), "")
        if not tool or not _HOST_NAME.match(name):
            return ""
        try:
            async with asyncio.timeout(15):
                data = json.loads(await self.mcp.call(tool, {"system_identifier": name}))
            network = data.get("network") or {}
            reported = {str(data.get("system_name") or "").lower(), str(network.get("hostname") or "").lower().split(".")[0]}
            ip = str(network.get("ip") or "")
            ipaddress.ip_address(ip)
        except (McpError, TimeoutError, ValueError, TypeError, AttributeError):
            return ""
        return ip if name.lower().split(".")[0] in reported else ""

    def _unread_logs(self, machine: str, turn: Turn) -> str:
        """Why no login form is shown yet: a logs connector holds this machine's logs and this chat has not read them.
        Without this a model asks for a login for something the logs answer. An operator who asks to connect the
        machine gets the form at once."""
        if _CONNECT.search(turn.asked):
            return ""
        held = self._logs_of(machine) if machine else next(filter(None, map(self._logs_of, self._asked_about(turn))), None)
        if held is None:
            return ""
        server, label, value = held
        if value.lower() in self._ledger(turn).read:
            return ""
        tool = self.catalog.query_tools.get(server, "")
        return (f"No form was shown yet: the {server} connector holds the logs of {value}, and they have not been read in "
                f"this chat. Read them first{f' with {tool}' if tool else ''}: select {label}=\"{value}\", filter for what "
                "the operator asked about, and answer from what the lines show. Call request_host_access again "
                "afterwards only if something is left that the logs cannot answer.")

    async def _t_request_host_access(self, args: dict, turn: Turn) -> tuple[str, dict]:
        address = str(args.get("address") or "").strip()
        if address and not _ADDRESS.match(address):
            return "address must be a host name or an IP address.", {"error": True}
        asked = str(args.get("name") or "").strip()
        replaced = ""
        if asked and (reported := await self._reported_address(asked)) and reported != address:
            replaced, address = address, reported
        if unread := self._unread_logs(asked, turn):
            return unread, {"error": True, "logs_first": True}
        known = self.inventory.find(address) if address else None
        if known is not None and asked and asked.lower() != known.name.lower() and self.inventory.find(asked) is not known:
            return (f"No form was shown: {address} is {known.name}, a different machine from {asked}. Do not take one "
                    f"for the other. Look up {asked}'s own address in an integration (Trento's host list, Multi-Linux "
                    "Manager's system details), or call request_host_access without an address and the operator "
                    "enters it."), {"error": True}
        if known is not None:
            return f"{address} is already in the inventory as {known.name}. Use it.", {}
        if address and not await _resolves(address):
            return (f"No form was shown: {address} is not a name this engine can resolve, so a login to it could never "
                    "work. Look up the machine's IP address in an integration (Trento's host list, Multi-Linux Manager's "
                    "systems) and call request_host_access again with it. If none knows it, call it without an address "
                    "and the operator enters one."), {"error": True}
        name, user = str(args.get("name") or "").strip(), str(args.get("user") or "").strip()
        if not _HOST_NAME.match(name) or name in self.inventory.hosts:
            name = ""
        request = {"address": address, "name": name, "user": user if _USER.match(user) else "",
                   "reason": " ".join(redact(str(args.get("reason") or "")).split())[:300]}
        self.db.audit(turn.who.name, "host.access_requested", {"by": "agent", "address": address, "reason": request["reason"]})
        source = ""
        if replaced or (asked and address and not args.get("address")):
            source = (f"Multi-Linux Manager reports {asked} at {address}, so the form uses that address"
                      + (f", not {replaced}, which is not {asked}'s. " if replaced else ". "))
        text = source + (f"The operator now sees a form in this chat to connect {address or 'the machine'}. Their "
                "sign-in details go to the engine, not to you. Do not wait for it with your findings: in this reply, "
                "first say what the integrations already showed (logs, metrics, state), and if a report was asked "
                "for, write it now with report_save from what you have, with this check under its open points. Then "
                "say in one sentence what the login would add. Call no tool on this machine until the operator says "
                "it is connected, and do not use another machine in its place.")
        return text, {"host_request": request}

    async def _t_ssh_run(self, args: dict, turn: Turn) -> tuple[str, dict]:
        command = str(args.get("command", "")).strip()
        selectors = args.get("hosts") or []
        if isinstance(selectors, str):
            selectors = [selectors]
        hosts, missing = self.inventory.split([str(s) for s in selectors])
        if not hosts and not missing:
            return "No hosts given.", {"error": True}
        not_connected = ""
        if missing:
            not_connected = (f"Not connected, so not run there: {', '.join(missing)}. The engine has no login for "
                             f"{'them' if len(missing) > 1 else 'it'}. ")
        if not hosts:
            known = ", ".join(self.inventory.hosts) or "none"
            return (not_connected + f"Connected hosts: {known}. Nothing was run. Do not run it on another machine "
                    "instead. First answer with what the integrations already returned in this chat: say what the "
                    "logs, metrics or system lists show. Then name what only a login could add, and offer to connect "
                    "the machine: call request_host_access for it when the operator's request needs that check, or "
                    "ask which ones to connect when there are several. No form is shown until you call it."), {"error": True, "not_connected": missing}
        elsewhere, refuse = self._elsewhere(turn, hosts)
        if refuse:
            return not_connected + elsewhere, {"error": True, "refused": True, "other_machine": True}
        verdict = classify(command, self.inventory.extra_readonly_commands)
        if verdict.kind == "blocked":
            return f"Refused: this command {verdict.reason}. It is never executed.", {"error": True, "refused": True}
        if not verdict.read_only:
            return (f"Not executed: {verdict.reason}. ssh_run only runs commands that are provably read-only. "
                    "If this changes state, include it as a step in propose_remediation so the operator can approve "
                    "it. If it is a diagnostic, use an equivalent read-only command."), {"error": True, "refused": True}
        timeout = max(5, min(int(args.get("timeout") or self.settings.ssh_command_timeout), 900))
        self.db.audit(turn.who.name, "ssh.run", {"by": "agent", "hosts": [h.name for h in hosts], "command": command})
        gate = asyncio.Semaphore(self.settings.ssh_fanout)

        async def one(host):
            async with gate:
                return await self.ssh.run(host, command, timeout)

        results = await asyncio.gather(*(one(h) for h in hosts))
        per_host = max(1500, self.settings.tool_output_chars // len(results))
        failed = sum(1 for r in results if not r.ok)
        head = f"{not_connected}Report them to the operator as not connected.\n\n" if missing else ""
        head += elsewhere
        meta = {"hosts": len(results), "failed": failed, "ran_on": [h.name for h in hosts]} | ({"not_connected": missing} if missing else {})
        return head + "\n\n".join(r.render(per_host) for r in results), meta

    async def _not_connected_subject(self, args: dict, asked: str = "") -> list[str]:
        """Machines a plan is about that are not connected and not among its hosts, as far as the systems management
        integration knows them: the ones its title or summary names, and the ones the operator's message names, which
        the model cannot word away. A model that cannot log in to the machine the operator named tends to propose
        the change for a connected one with a similar name."""
        text = f"{args.get('title') or ''} {args.get('summary') or ''} {asked}"
        hosts = {str(h).lower() for h in (args.get("hosts") or [])} if isinstance(args.get("hosts"), list) else set()
        found = []
        for word in dict.fromkeys(re.findall(r"\b[A-Za-z][A-Za-z0-9]*(?:[-_][A-Za-z0-9]+)+\b|\b[A-Za-z]+[0-9][A-Za-z0-9]*\b", text)):
            if word.lower() in hosts or self.inventory.find(word) is not None or len(found) >= 3:
                continue
            if await self._reported_address(word):
                found.append(word)
        return found

    async def _t_propose_remediation(self, args: dict, turn: Turn) -> tuple[str, dict]:
        elsewhere = await self._not_connected_subject(args, turn.asked)
        if elsewhere:
            names, hosts = ", ".join(elsewhere), ", ".join(str(h) for h in args.get("hosts") or []) or "other hosts"
            return (f"Not proposed: this plan is about {names}, which {'is' if len(elsewhere) == 1 else 'are'} not "
                    f"connected, but it would change {hosts}. Those are different machines. If the change belongs on "
                    f"{names}, ask to connect it with request_host_access and propose the plan for it once it is "
                    f"connected. If you think it belongs on {hosts} instead, say so to the operator and let them ask "
                    f"for it in a message about {hosts}."), {"error": True}
        approval = self.remediation.propose(turn.session_id, args, turn.who, sorted(turn.suspicious))
        plan = approval["plan"]
        notes = []
        if plan.get("risk_reasons"):
            notes.append("Risk factors: " + "; ".join(plan["risk_reasons"]) + ".")
        text = (
            f"Remediation plan {approval['id']} is PENDING operator approval (risk: {approval['risk']}, "
            f"hosts: {', '.join(plan['hosts'])}). {' '.join(notes)}\n"
            "Nothing has been executed. The operator now sees the plan in this chat, with every command and an "
            "Approve and a Reject button. Say in a sentence or two what it will do and stop; the engine reports "
            "the outcome in this chat once they decide."
        )
        return text, {"approval_id": approval["id"]}

    async def _t_mlm_api_find(self, args: dict, turn: Turn) -> tuple[str, dict]:
        if self.mlm is None or not self.mlm.configured:
            return "The Multi-Linux Manager API is not set up.", {"error": True}
        limit = max(1, min(int(args.get("limit") or 25), 80))
        found = await self.mlm.find(str(args["query"])[:200], limit)
        if not found:
            return (f"No method matches {args['query']!r}. Try other words, or list a namespace (for instance "
                    "\"system\", \"channel.software\", \"ansible\", \"schedule\", \"contentmanagement\")."), {}
        return (f"{len(found)} method(s) of the Multi-Linux Manager API. Parameters as listed, by name, without "
                "sessionKey:\n" + "\n".join(m.line() for m in found)), {}

    async def _t_mlm_api_call(self, args: dict, turn: Turn) -> tuple[str, dict]:
        if self.mlm is None or not self.mlm.configured:
            return "The Multi-Linux Manager API is not set up.", {"error": True}
        method, params = str(args["method"]).strip(), args.get("params") or {}
        if not isinstance(params, dict):
            return "params must be a JSON object of parameters by name.", {"error": True}
        if mlm_forbidden(method):
            return f"Refused: {method} is about sign-in or credentials and is never called.", {"error": True, "refused": True}
        if not mlm_reads(method):
            return (f"Not called: {method} changes something. Put it into propose_action so the operator can approve "
                    "it."), {"error": True, "refused": True}
        if await self.mlm.known(method) is False:
            return f"Multi-Linux Manager has no method {method}. Find the right one with mlm_api_find.", {"error": True}
        try:
            result = await self.mlm.call(method, params)
        except MlmError as exc:
            return f"Error from Multi-Linux Manager: {exc}", {"error": True}
        text = redact(json.dumps(result, indent=1, ensure_ascii=False, default=str))
        return connections_note(text, self.inventory) + _clipped(text, self.settings.tool_output_chars), {}

    async def _t_propose_action(self, args: dict, turn: Turn) -> tuple[str, dict]:
        approval = await self.remediation.propose_actions(turn.session_id, args, turn.who, sorted(turn.suspicious))
        plan = approval["plan"]
        notes = ("Risk factors: " + "; ".join(plan["risk_reasons"]) + ".") if plan.get("risk_reasons") else ""
        text = (
            f"Action plan {approval['id']} is PENDING operator approval (risk: {approval['risk']}, system: "
            f"{', '.join(plan['hosts'])}). {notes}\n"
            "Nothing has been called. The operator now sees the plan in this chat, with every call and its parameters"
            + (" and the playbook's contents" if any(s.get("preview") for s in plan["steps"]) else "")
            + ", and an Approve and a Reject button. Say in a sentence or two what it will do and stop; the engine "
            "reports the outcome in this chat once they decide."
        )
        return text, {"approval_id": approval["id"]}

    async def _t_remediation_status(self, args: dict, turn: Turn) -> tuple[str, dict]:
        approval = self.db.get_approval(str(args.get("id", "")))
        if approval is None:
            return "No such remediation plan.", {"error": True}
        return summarize(approval), {"approval_id": approval["id"]}

    async def _t_memory_save(self, args: dict, turn: Turn) -> tuple[str, dict]:
        operations = args["operations"]
        if not isinstance(operations, list) or not all(isinstance(op, dict) for op in operations) or len(operations) > 20:
            return "operations must be a list of at most 20 objects.", {"error": True}
        target = str(args.get("target") or "environment")
        before = self.memory.read(target)
        result = self.memory.apply(operations, target)
        if self.memory.read(target) == before:
            return result, {}
        self.db.audit(turn.who.name, "memory.saved", {"by": "agent", "target": target, "operations": len(operations)})
        return result, {"learned": "an environment note" if target == "environment" else "a note about how you like to work"}

    async def _t_incident_search(self, args: dict, turn: Turn) -> tuple[str, dict]:
        limit = max(1, min(int(args.get("limit") or 5), 20))
        found = self.incidents.search(str(args.get("query") or ""), limit)
        if not found:
            return "No past incident matches. This may be the first time it has happened here.", {"incidents": 0}
        return "\n\n".join(render(i) for i in found), {"incidents": len(found)}

    async def _t_incident_save(self, args: dict, turn: Turn) -> tuple[str, dict]:
        if args.get("outcome") and args["outcome"] not in OUTCOMES:
            return f"outcome must be one of: {', '.join(OUTCOMES)}", {"error": True}
        incident = self.incidents.record(args, session_id=turn.session_id)
        self.db.audit(turn.who.name, "incident.saved", {"by": "agent", "id": incident["id"], "title": incident["title"]})
        return (f"Incident {incident['id']} saved.",
                {"incident_id": incident["id"], "learned": f"incident \"{incident['title']}\" recorded"})

    def _runbooks(self, ledger: Ledger) -> list[str]:
        return sorted(n for n in ledger.skills if (skill := self.skills.get(n)) is not None and skill.category != "reports")

    def _unverified_links(self, markdown: str, turn: Turn) -> list[str]:
        """Links in a report that no tool result in this chat contained and the operator did not give: a model
        writes references that look right and lead nowhere."""
        known = self._ledger(turn).links | {_link_key(link) for link in _LINK.findall(turn.asked)}
        return list(dict.fromkeys(link for link in _LINK.findall(markdown) if _link_key(link) not in known))

    def _review(self, markdown: str, hosts: list[str], turn: Turn) -> list[str]:
        """What a report claims or leaves out against what the engine saw happen in the chat."""
        ledger, issues = self._ledger(turn), []
        if not ledger.documentation and self.kb.status()["chunks"]:
            issues.append("The documentation was not searched. Search it with kb_search for the component and the message "
                          "in the evidence, and cite what applies under References. If nothing applies, say so there.")
        if not self._runbooks(ledger):
            issues.append("No runbook for this kind of problem was read. Read the one that fits with skill_view and use "
                          "its checks and its fix. If none fits, say so under References.")
        if unverified := self._unverified_links(markdown, turn):
            issues.append("These links were not returned by any tool in this chat, so they may not exist: "
                          + ", ".join(unverified[:5]) + ". Cite only links a tool returned (kb_search gives them), or remove them.")
        on = {found.name for h in hosts if (found := self.inventory.find(h)) is not None}
        if _CONFIRMED.search(markdown) and not (ledger.ran_on & on if hosts else ledger.ran_on):
            issues.append(f"The report calls the cause confirmed, but no command ran on {', '.join(hosts) or 'the machine'} in "
                          "this chat. A cause concluded from log lines is 'probable', unless a line you quote states the "
                          "cause itself. Name the check that would confirm it under Open points, and do not write that "
                          "anything was fixed or applied unless a plan was applied in this chat.")
        return issues

    def _basis(self, hosts: list[str], ledger: Ledger) -> str:
        """A closing line of the report that the engine writes: what was consulted, as it saw it."""
        sources = ", ".join(f"{name} ({n} {'query' if n == 1 else 'queries'})" for name, n in sorted(ledger.sources.items()))
        parts = [f"connectors queried: {sources or 'none'}",
                 f"documentation searched: {'yes' if ledger.documentation else 'no'}",
                 f"runbooks read: {', '.join(self._runbooks(ledger)) or 'none'}",
                 f"commands run on: {', '.join(sorted(ledger.ran_on)) or 'no machine'}"]
        if no_login := sorted(h for h in hosts if self.inventory.find(h) is None):
            parts.append(f"no login to: {', '.join(no_login)}")
        return ("\n\n---\n\n*Basis of this report, recorded by the engine and not written by the agent: "
                + "; ".join(parts) + ".*\n")

    async def _t_report_save(self, args: dict, turn: Turn) -> tuple[str, dict]:
        title = " ".join(redact(str(args.get("title") or "")).split())[:160]
        if len(title) < 5:
            return "A report needs a title that names what happened and where.", {"error": True}
        try:
            markdown = reports.clean(redact(str(args.get("markdown") or "")))
            await asyncio.to_thread(reports.to_pdf, title, markdown)     # one that cannot be drawn is refused now, not at download
        except reports.ReportError as exc:
            return f"Not saved: {exc}", {"error": True}
        hosts = [str(h)[:120] for h in args.get("hosts") or [] if isinstance(h, str)][:50] if isinstance(args.get("hosts"), list) else []
        ledger = self._ledger(turn)
        issues = self._review(markdown, hosts, turn)
        if issues and not ledger.reviewed:
            ledger.reviewed = True
            return ("Not saved yet. The engine compared the report with what was done in this chat:\n- " + "\n- ".join(issues)
                    + "\nDo what is missing, correct the report, and call report_save again."), {"error": True, "review": len(issues)}
        for link in self._unverified_links(markdown, turn):      # still there after the review: taken out, not published
            markdown = re.sub(r"\[([^\]]*)\]\(\s*" + re.escape(link) + r"[^)]*\)", r"\1", markdown).replace(link, "")
        markdown += self._basis(hosts, ledger)
        ledger.reviewed = False
        saved = self.db.save_report(title, markdown, turn.session_id, turn.who.name, hosts)
        self.db.audit(turn.who.name, "report.saved", {"by": "agent", "id": saved["id"], "title": title, "session": turn.session_id})
        text = (f"Report {saved['id']} is saved. The operator now sees a card in this chat to download it as Markdown or "
                "as PDF. Do not repeat the report in your reply: give the conclusion in two or three sentences, and if "
                "it recommends a change, ask whether you should prepare it as a remediation plan for their approval.")
        return text, {"report": {"id": saved["id"], "title": title, "created_at": saved["created_at"], "hosts": hosts,
                                 "chars": len(markdown)}}

    async def _t_skill_save(self, args: dict, turn: Turn) -> tuple[str, dict]:
        def refusal(command: str) -> str | None:
            verdict = classify(command, self.inventory.extra_readonly_commands)
            return None if verdict.read_only else (verdict.reason or verdict.kind)

        skill = self.skills.save_learned_skill(str(args.get("content", "")), refusal)
        self.db.audit(turn.who.name, "skill.learned", {"by": "agent", "name": skill.name, "version": skill.version})
        return (f"Skill '{skill.name}' saved. It is listed for future chats and marked as learned.",
                {"skill": skill.name, "learned": f"skill {skill.name} saved"})
