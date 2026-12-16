# KernelAgent: architecture and agentic workflow

This document explains how KernelAgent is put together and what happens, step by step, when you ask it to do
something. It describes the code in this repository as it is; file names in brackets say where each part lives.

## The idea in five sentences

There is one agent. It is a loop: a language model is shown the conversation and a set of tools, asks for some of
them, sees the results, and repeats until it has an answer. On its own the agent can only *read*: runbooks,
documentation, and the output of commands that are provably read-only. To *change* a machine it has to write a
plan, and you have to approve that plan before KernelAgent runs it, with a rollback ready. Afterwards KernelAgent
records what happened, so the next conversation about the same problem starts from experience.

A role profile gives the agent a job for a whole chat: instructions in the system prompt, runbooks loaded first,
and tool limits that the code enforces. Everything specific to a site (the model, the machines, the MCP servers,
their credentials) is entered at runtime and stored encrypted; nothing of that kind is in the code.

## Components

```
 Browser / CLI                       KernelAgent (FastAPI, one Python process)                       Outside
┌──────────────────┐   HTTP/SSE   ┌──────────────────────────────────────────────────────────┐
│ Chat, role menu  │─────────────▶│ app.py + api/   token check, limits, headers, SSE stream │
│ Approvals        │◀─────────────│                                                          │
│ Scheduled tasks  │              │ workspace.py: one Engine                                 │
│ Settings         │              │   agent.py      the loop                                 │
└──────────────────┘              │    ├── profiles.py   the chat's role                     │
                                  │    ├── prompts.py    system prompt (+ role section)      │
                                  │    ├── context.py    what is sent of a long chat         │
                                  │    ├── llm/ ─────────────────────────────────────────────┼──▶ your model (any provider)
                                  │    └── tools.py      profile check, then the handler     │
                                  │         ├── skills.py, kb/   runbooks, SUSE docs         │
                                  │         ├── policy.py ─▶ ssh.py ─────────────────────────┼──▶ your hosts (SSH)
                                  │         ├── mcp_client.py ───────────────────────────────┼──▶ your MCP servers
                                  │         ├── memory.py, learning.py                       │
                                  │         └── remediation.py ─▶ ssh.py ────────────────────┼──▶ your hosts (SSH)
                                  │   scheduler.py   tasks at a set time, in a role          │
                                  │   notify.py ─────────────────────────────────────────────┼──▶ SMTP server, Microsoft Teams
                                  │   db.py + crypto.py                                      │
                                  └──────────────────────────────────────────────────────────┘
                                    ~/.kernelagent/  state.db (SQLite, WAL), secret.key, api_token, known_hosts,
                                                     kb.sqlite (docs index), profiles/, skills/, skills-learned/
```

| Part | File | Responsibility |
|---|---|---|
| HTTP surface | `backend/kernelagent/app.py`, `backend/kernelagent/api/` | Security headers, Origin check, size limit; routes by subject. Every route gets the engine through `deps.caller`, which checks the local token and the rate limit |
| Assembly | `backend/kernelagent/workspace.py` | `build_engine`: one `Engine` that holds the database, key, inventory, SSH, MCP servers, skills, profiles, agent and scheduler |
| Settings | `backend/kernelagent/config.py` | Environment variables and `.env` files; the paths in the data folder |
| Who acted | `backend/kernelagent/access.py` | `Principal`: the name an action is recorded under in the audit log. There is one user and no permission table |
| Role profiles | `backend/kernelagent/profiles.py`, `backend/profiles/` | Parses `NAME.md` profiles, loads built-in and user ones (user wins on a name clash), and decides which tools a profile denies |
| Scheduled tasks | `backend/kernelagent/scheduler.py` | Claims what is due, runs it as a chat in the task's profile, delivers the report |
| Delivery | `backend/kernelagent/notify.py` | Mail and Microsoft Teams |
| Outgoing connections | `backend/kernelagent/net.py` | Checks addresses you typed in, when saved and again when connecting |
| Agent loop | `backend/kernelagent/agent.py` | One turn: model ⇄ tools until an answer; recall; hand-off to review |
| System prompt | `backend/kernelagent/prompts.py` | The working rules, inventory, skills, connectors, notes, and the role section of the chat's profile |
| Context | `backend/kernelagent/context.py` | The view of a long chat that the model is sent; compaction with a summary |
| Memory | `backend/kernelagent/memory.py` | Two small curated sets of notes: the environment, and you |
| Untrusted text | `backend/kernelagent/guard.py` | Marks tool output as data, removes invisible characters, notices text that addresses the model |
| Tools | `backend/kernelagent/tools.py` | Tool schemas shown to the model and their handlers; the profile check (`Toolbox.permitted`); argument checks; per-call timeout |
| What the connectors hold | `backend/kernelagent/observe.py` | Asks the metrics and logs connectors for their labels, machines and metric families, by the tools' names and schemas; no machine or label name is written into the code or its instructions |
| Reports | `backend/kernelagent/reports.py` | Turns a report's Markdown into a PDF; images and HTML in it are not followed |
| Policy | `backend/kernelagent/policy.py` | Decides whether a shell command is read-only, needs approval, or is never allowed; risk scoring |
| SSH | `backend/kernelagent/ssh.py` | Connection pool, host-key pinning, remote timeouts, sudo |
| Remediation | `backend/kernelagent/remediation.py` | Plan validation, approval lifecycle, execution, verification, rollback |
| Learning | `backend/kernelagent/learning.py` | Incident records, recall, the background review that completes incidents and writes skills |
| Skills | `backend/kernelagent/skills.py` | Loads runbooks from three places: built-in, yours, learned |
| Knowledge base | `backend/kernelagent/kb/` | Downloads SUSE guides, splits them by section, SQLite FTS5 search in `kb.sqlite` |
| Model adapters | `backend/kernelagent/llm/` | Translate one internal message format to the OpenAI-compatible and Anthropic APIs. `stream()` yields the answer text piece by piece and then the complete reply; `complete()` is the fallback for endpoints that cannot stream. `chain.py` goes on with a reserve provider when one fails |
| Charts | `backend/kernelagent/charts.py` | Recognises metric samples in an MCP tool result (Prometheus matrix or vector), cuts them to a drawable size for the UI (`meta.chart` of the tool result, stored with the message) and writes the exact per-series summary the model reads instead of the raw samples |
| MCP client | `backend/kernelagent/mcp_client.py` | Discovers tools on MCP servers, exposes only the read-only ones, and checks again at the start of a turn which servers are connected |
| Connections | `backend/kernelagent/connections.py` | Validates and stores the hosts and MCP servers you add; the four standard servers; KernelAgent's own SSH key |
| Storage | `backend/kernelagent/db.py`, `backend/kernelagent/schema.py`, `backend/kernelagent/crypto.py` | SQLite in `state.db`, numbered migrations applied at start; secrets encrypted with Fernet |
| Web UI | `frontend/` → `frontend/dist/` | React 19, TypeScript, Vite, Tailwind v4. Built into `frontend/dist/`, which KernelAgent serves (bundled into the binary). Token screen, guided setup, start screen with roles, chat, approvals, scheduled tasks, settings |
| Terminal client | `backend/kernelagent/cli.py`, `./kernelagent` | The same HTTP API as the web UI: chat (with `-p` and `/profile`), approvals, profiles, skills, connections. Starts a server in-process when none is running |
| Binary | `packaging/kernelagent.spec`, `.github/workflows/release.yml` | PyInstaller builds the server, CLI, web UI, built-in skills and profiles for Linux; `Dockerfile` puts the same into a container image |

There is no database server, no message broker, no worker process and no second agent. Long-running work
(executing a plan, a scheduled task, the background review) runs as asyncio tasks inside the same process. The
scheduler is a loop over a table in the same database.

## What the model is given

**A system prompt** [`backend/kernelagent/prompts.py`], rebuilt for every request from current state: the working
rules, the role section of the chat's profile (if it has one), the inventory (host names, addresses, tags,
descriptions, never credentials), the name and one-line description of every skill, what the knowledge base
covers, the available MCP tools, and the curated notes about the environment and about you. The notes are a copy
made when the chat starts, so saving one does not change the prompt of a running chat.

**Thirteen built-in tools**, plus one tool per read-only MCP tool, minus what the chat's profile denies:

| Tool | Does | Can it change a host? | Denied by `read_only` |
|---|---|---|---|
| `skill_view` | Loads a runbook's full text | No | |
| `kb_search`, `kb_read` | Searches and reads the indexed SUSE documentation | No | |
| `list_hosts` | Lists the inventory | No | |
| `request_host_access` | Shows you a form for a host's login; the model never sees what is entered | No | Yes |
| `ssh_run` | Runs a command on hosts, **only if the policy classifies it as read-only** | No | |
| `mcp_<server>_<tool>` | Calls a read-only tool on an MCP server | No (write tools are withheld) | |
| `incident_search` | Searches past incidents | No | |
| `memory_save`, `incident_save`, `skill_save` | Saves a note, an incident record, a runbook in KernelAgent | No (KernelAgent only) | |
| `report_save` | Saves a written report (a root cause analysis) with its chat, for download as Markdown or PDF | No (KernelAgent only) | |
| `remediation_status` | Reads the state of a plan | No | |
| `propose_remediation` | **Submits a plan for you to approve** | Only after approval | Yes |

There is exactly one path to a change, and it ends at you.

Some rules about *where* the agent looks are enforced in `tools.py` as well, because a model follows them only most
of the time. They use what `observe.py` found out from the connectors, never a list of names:

- **Logs before a login.** `request_host_access` shows no form for a machine whose logs a connector holds until the
  chat has queried them, unless you asked to connect it.
- **The machine that was asked about.** When your message names a machine that is not connected, `ssh_run` on other
  machines is refused unless the message names them too or asks about the others, a logs query for another machine
  is flagged, and a plan that would change another machine is refused. A machine's address comes from the systems
  management connector, not from the model.
- **What a report rests on.** The toolbox keeps a ledger per chat of connectors queried, documentation searched,
  runbooks read, machines a command ran on and links that tool results contained. `report_save` compares the report
  with it and writes the ledger under the report.

## How a role profile is applied

```
 chat (or scheduled task) ──▶ profile name stored with it (chats.profile, schedules.profile)
      │
      ▼  every turn: Agent.profile_of(session) ──▶ ProfileLibrary.get(name)   (deleted meanwhile ──▶ no role)
      │
      ├──▶ prompts.py: Profile.prompt() is inserted after the base rules
      │        "# Your role: <title>" ▸ description ▸ instructions ▸ "load these runbooks first: …"
      │        ▸ for read_only: "you cannot propose changes; give the fix as a recommendation"
      │
      └──▶ tools.py: Turn(profile=…)
               specs():  every tool for which Toolbox.permitted(name, turn) is false is left out
               call():   Toolbox.permitted(name, turn) again ──▶ false: "Refused: … in the role …",
                         audit "tool.refused", handler never runs
```

`Profile.denies(tool)` [`backend/kernelagent/profiles.py`] is the whole rule: a `read_only` profile denies the tools
in `CHANGES` (`propose_remediation`, `request_host_access`), and every profile denies the tools that match one of
its `deny_tools` patterns with `fnmatch.fnmatchcase`. `Toolbox.permitted` adds one more rule: a scheduled run
(`unattended`) is not offered `request_host_access`, `memory_save` or `skill_save`.

The check happens twice on purpose. Leaving a tool out of the list keeps the model from planning around it; checking
again at the call refuses a call to a tool the model was never offered, whatever name it invents. Neither depends on
what the model writes. The profile's text in the system prompt only shapes how the agent works; the limits hold
without it.

Profiles are read from `backend/profiles/` (in the binary, the bundled copy) and `~/.kernelagent/profiles/` at start
and after every save or delete through the API. A file that fails to parse is skipped and reported in
`ProfileLibrary.errors`; saving an invalid profile raises `ProfileError`, which the API answers with `422`. A chat's
profile can be changed between turns (`PATCH /api/sessions/{id}`); the change is audited as `chat.profile`.

## One turn, step by step

This is the agentic workflow. `Agent.run_turn` in `backend/kernelagent/agent.py` does all of it.

```
 your message
      │
      ▼
 ┌─ 1. lock the chat (one turn at a time; KernelAgent's own events wait)
 │  2. store the message
 │  3. recall: search incident memory for similar past incidents ──▶ append up to 3 as a labelled record
 │  4. build system prompt (with the role) + tool list (minus what the role denies)
 │
 │      ┌──────────────────────────── loop, at most 30 rounds ───────────────────────────┐
 │      │ 5. build the view of the history (compact it when the context window fills up)  │
 │      │ 6. call the model                                                              │
 │      │        ├── error ───────────────▶ show it, end the turn                        │
 │      │        ├── empty reply ─────────▶ retry once                                   │
 │      │        ├── text only ───────────▶ store it, leave the loop ────────────────────┼──▶ 9
 │      │        └── tool calls                                                          │
 │      │ 7. for each call: permitted by the role? ▸ arguments present? ▸                │
 │      │    same call > 3 times? ▸ run with a time limit                                │
 │      │        all read-only ──▶ run them at the same time                             │
 │      │        anything else ──▶ run them in order                                     │
 │      │ 8. store the model's reply and one result per call, together                   │
 │      └────────────────────────────────────────────────────────────────────────────────┘
 │
 │  9. audit the turn (rounds, tool calls, tokens, seconds)
 │ 10. enough work and nothing learned yet? ──▶ schedule the background review
 └─ 11. "done" event with the turn's statistics
```

What each step is for:

- **1. One turn per chat.** A lock per chat keeps two messages from interleaving. KernelAgent's own events (a plan
  finished, something was learned) take the same lock, so they are written between turns, never inside one.
- **3. Recall.** Strict on purpose: an incident is shown only when it shares the host and at least one topical
  term with the message, or at least three topical terms; never from the same chat; never twice in a chat. It
  is appended *after* your message, labelled as a record of the past, so it cannot be mistaken for an instruction.
- **5. Context window.** Between two compactions, what is sent only grows at the end, because providers cache the
  unchanged prefix and some verify that replayed reasoning blocks sit in the conversation that produced them. When
  72 % of the window is used, a separate model call writes a summary of the older part (goal, constraints, what was
  checked, plans and decisions); the most recent 28 % stays word for word. The next compaction updates that summary.
  The database always keeps the whole chat.
- **6. Model call.** The adapter turns the internal history into the provider's format. For Anthropic, the
  model's own content blocks (including reasoning blocks) are replayed exactly as received. A refusal or a
  reply cut off at the output limit is reported in plain words instead of failing silently. On an outage, a limit
  or a refused key the next reserve provider takes over for the rest of the turn, unless text is already on screen.
- **7. Tool calls.** Nothing a model sends can raise an exception into the loop. A tool the role denies, an unknown
  tool, a missing argument, a wrong type, invalid JSON: each becomes a result the model can read. A call that hangs
  is abandoned after the time limit. Results from outside are put between markers they cannot forge; if one
  addresses the model, the memory tools are refused for the rest of the turn and a plan from it carries a warning.
  The fourth identical call in a turn is not run; the model is told the result will not change.
- **8. Consistent history.** The reply and its results are written in one step, in a `finally` block. If you
  press Stop mid-way, calls that did not finish are recorded as cancelled. The stored conversation is therefore
  always valid for the next request, and anything that did happen (a plan was proposed) stays visible.

The browser receives the turn as server-sent events (`start`, `delta`, `text`, `tool_call`, `tool_result`, `event`,
`error`, `done`) and draws each as it arrives.

### How `ssh_run` decides

```
 command ──▶ policy.classify ──┬── blocked     (rm -rf /, mkfs, dd to a device …)   never executed
                               ├── not provably read-only                             refused; model is told to
                               │                                                      put it in a plan instead
                               └── read-only   ──▶ audit ──▶ run on each host (limited fan-out) ──▶ output,
                                                                                       secrets masked, clipped
```

The policy is an allowlist: a command is read-only only if every part of it (each side of a pipe, each
argument form) is a known read-only invocation. Redirection to files, command substitution, subshells, unknown
binaries and reads of secret material are not accepted. Unknown means no. A test checks every command in every
skill's `## Diagnose` section against this policy, so a runbook cannot ask for something that would be refused.
The allowlist has known gaps; see [Security](security.md).

## Changing a system: the approval workflow

```
 agent: propose_remediation(plan)          (not offered at all in a read-only role)
      │  validate ▸ refuse catastrophic commands ▸ compute risk floor ▸ flag steps without rollback
      ▼
   pending ───────────────▶ rejected          (you say no; recorded as an incident)
      │   └──────────────▶ expired            (24 h: the diagnosis has gone stale)
      │ you approve (high risk: with an explicit acknowledgement)
      ▼
  executing     one host at a time; the first failure stops the rollout
      │         per host: pre-check ▸ snapper pre-snapshot ▸ back up declared files ▸
      │                   each step: run ▸ verify ▸  … ▸ post-snapshot
      ├──────────────────▶ applied  ───────────┐
      └──────────────────▶ failed              │   (the failing host is rolled back automatically)
                              │                │
                              ▼                ▼   you press Roll back
                         rolling_back   newest step first: restore files ▸ rollback command ▸ snapper undochange
                              │
                              ├─────────▶ rolled_back
                              └─────────▶ rollback_failed     (shown per action; can be retried)

  executing / rolling_back when KernelAgent stops ──▶ interrupted   (found at next start; can be rolled back)
```

A plan [`backend/kernelagent/remediation.py`] names its hosts and, for every step, the command, a rollback command,
a verify command and the files to back up. Three things are decided by KernelAgent and cannot be talked around by
the model: catastrophic commands are refused at proposal time; the risk level has a floor computed from the
commands (a reboot cannot be labelled low); and status changes are compare-and-set in the database, so a plan
cannot be approved twice or approved after it expired. `RemediationService.approve` refuses a high-risk plan unless
`acknowledge_risk` is set.

When a plan is proposed, channels marked for it are told that a plan waits. When a plan reaches an outcome
KernelAgent writes it into the chat as an event, records the incident, and schedules the review. The agent sees the
outcome on its next turn and reports on it.

## Learning workflow

```
 remediation outcome ──▶ KernelAgent writes an incident record (what, where, how it ended)  deterministic
 long investigation  ──▶                                                                         │
                                                                                                 ▼
                          background review: one short model conversation over the transcript, with three
                          tools and nothing else: incident_save · skill_save · memory_save
                                   │                    │                   │
                     completes symptom, cause,   writes a runbook     adds an environment note
                     lesson of the incident      (skills-learned/)    (memory table)
                                   │                    │                   │
                                   └────────────┬───────┴───────────────────┘
                                                ▼
                         "Learned from this work: …" appears in the chat
                                                │
     later chat ──▶ recall (step 3 above) ──▶ the record is in front of the agent before it starts
```

The rules that keep this safe [`backend/kernelagent/learning.py`, `backend/kernelagent/skills.py`]:

- The fact that something was changed, and how it ended, is recorded by KernelAgent from the approval record.
  The model can add the explanation but cannot alter the outcome.
- Everything learned is cleaned before storage: control and invisible characters removed, credential-looking
  strings masked, every field length-limited.
- A learned skill cannot replace a built-in or user-written one, and every command in its `## Diagnose`
  section must pass the read-only policy. Its remediation advice still goes through approval like any plan.
- The review cannot run commands. It has no `ssh_run` and no `propose_remediation`.
- Incidents and learned skills are listed in Settings and can be deleted there.

## Connections and secrets

```
 you ──▶ Settings ──▶ connections.py: validate ──▶ encrypt secret (Fernet, secret.key) ──▶ state.db
                                                                                              │
             start / any change ──▶ load: inventory file (optional) + database ──▶ in-memory inventory
                                                                                              │
                                    ssh.py and mcp_client.py read credentials from here ◀─────┘
                                    API responses and the system prompt never contain them
```

- **Hosts** can log in with KernelAgent's own key pair (you add the public key to the host's `authorized_keys`;
  no secret is typed anywhere), a password, a pasted private key, a key file on this machine, or the SSH agent.
  Host keys are pinned on first contact and a changed key is refused.
- **MCP servers** are a URL and an optional bearer token. Trento, MLM, Prometheus and Loki are always listed.
  Tools are classified on discovery; only read-only ones are handed to the agent. Discovery runs for all servers at
  once and replaces the tool list in one step.
- **Model providers** are a base URL, a model name and an API key.
- A YAML inventory file remains as an alternative for people who manage their fleet as code. Entries from it are
  read-only in the UI.

Trust boundaries worth knowing: the KernelAgent process holds credentials for the fleet, so the machine it runs on
must be trusted; output of commands run on hosts is sent to the configured model.

### How SSH works

1. `ssh_run` gets a command and host names. The chat's profile decides whether `ssh_run` is available at all,
   `policy.py` whether the command is read-only. Neither asks the model.
2. `ssh.py` (asyncssh) resolves the address, checks it with `net.py` and dials exactly that address.
3. The host key is compared with `known_hosts`; the first contact pins it, a changed key is refused.
4. One connection per host is kept and shared. Several hosts run at the same time, ten by default.
5. Each command runs under `timeout` on the host, and through `sudo -n` if the host is set up that way.
6. The output is stripped of credential-looking text, cut to size, marked as data and given to the model. The
   command is in the audit log.

A refused login is not tried again for a minute, so a wrong password does not lock the account.

## Access to the API

```
 request ──▶ app.py Gate: size, Origin, security headers ──▶ deps.caller: Bearer token == api_token? ──▶ route
                                                                    │ no: 401 (60 a minute per address)
                                                                    ▼ yes: rate limit, Principal "you"
```

- There is one credential, the local token in `~/.kernelagent/api_token` (or `KERNELAGENT_API_TOKEN`), compared in
  constant time. `caller` is the only way a route gets hold of the engine, so a route cannot skip the check.
- The browser receives the token once in the URL fragment of the link `kernelagent open` prints, keeps it in local
  storage and sends it as a header. There are no cookies, so a page of another site cannot make the browser send
  it; requests from another origin that would change something are refused anyway.
- What is done is recorded under a `Principal`: `you` for requests, `you (scheduled)` for scheduled runs,
  `kernelagent` for the background review.
- The audit log accepts new entries only (a trigger refuses changes; only retention deletes), and each entry
  contains a hash over itself and the one before.

## Scheduled tasks

```
 every 15 s ──▶ claim what is due (next time set in the same transaction) ──▶ profile still there?
                                                                                │ no ──▶ run marked as refused
                                                                                ▼ yes
             new chat in the task's profile ──▶ one agent turn, unattended ──▶ report stored with the run
                                                                                │
                                             nothing to report and "only findings" chosen ──▶ silent
                                                                                ▼
                                                              email / Teams channels of the task
```

At most three runs go at once, a task runs at most every 15 minutes, and one run may take
`KERNELAGENT_SCHEDULE_TIMEOUT` seconds.

## Data model

SQLite, one file `~/.kernelagent/state.db` in WAL mode [`backend/kernelagent/schema.py`,
`backend/kernelagent/db.py`]. One connection is shared by the process; every call runs in one short transaction
under a lock. Values are always SQL parameters.

| Table | Holds |
|---|---|
| `chats`, `messages` | Chats with their role profile and summary, and their messages (yours, the assistant's, tool results, KernelAgent's events) |
| `approvals` | Plans with status, decisions, per-host and per-step results, rollback results |
| `llm_providers`, `hosts`, `mcp_servers`, `channels`, `secrets` | Connections and KernelAgent's SSH key, secrets encrypted |
| `memory`, `incidents`, `incidents_fts`, `skill_usage` | Curated notes, incident records with an FTS5 search index, use of skills |
| `schedules`, `schedule_runs` | Scheduled tasks with their profile, and their last 50 runs |
| `reports` | Reports the agent wrote, as Markdown |
| `audit` | Configuration changes, commands, decisions, refused tool calls, the cost of every turn; hash-chained |
| `settings` | Your name and preferences, the mail server, retention |

The documentation index is a separate SQLite file, `kb.sqlite`: it is public text and can be rebuilt at any time.
Old tool output, chats and audit entries are removed regularly, as set under Settings → General.

## What is verified, and what is not

Verified by the test suite (`./run.sh test`): the read-only policy including every skill's diagnostic commands;
plan validation, execution, verification and rollback (also against a real shell); the loop guarantees listed
above; role profiles, their parsing and their enforcement on tool lists and tool calls; compaction and provider
failover; the token check, SSRF, Origin and rate limits; detection of injected instructions; schedules; the terminal
client driven through its real argument parser. The web UI has its own tests (`cd frontend && npm test`). Each
release binary is started once in CI (`--version`, `profiles list`).

Not yet verified against real systems: a real SMTP server, a real Teams webhook, and `snapper undochange` on a real
host.

Known limits: KernelAgent is one process and a single point of failure. Rate limits are counted in its memory.
Chats and plans are not designed to be shared between two processes on the same data folder.

## Where to change things

| To … | Touch |
|---|---|
| Allow another read-only command | A rule in `backend/kernelagent/policy.py` and a test in `backend/tests/test_policy.py` |
| Add a runbook | A folder with `SKILL.md` under `backend/skills/`, or Settings → Skills |
| Add a built-in role profile | A `NAME.md` in `backend/profiles/`; `backend/tests/test_profiles.py` checks that every built-in profile parses |
| Add a tool | A spec and a `_t_<name>` handler in `backend/kernelagent/tools.py`; add it to `PARALLEL_SAFE` in `backend/kernelagent/agent.py` only if it reads; add it to `CHANGES` in `backend/kernelagent/profiles.py` if it can lead to a change, so read-only roles lose it |
| Support another model API | A class in `backend/kernelagent/llm/` implementing `complete()`, and `stream()` if answers should appear as they are written |
| Add a table or column | A new migration appended to `MIGRATIONS` in `backend/kernelagent/schema.py` |
| Add a template for scheduled tasks | `TEMPLATES` in `backend/kernelagent/scheduler.py`, with the profile it runs in |
| Index another document | A line in `backend/kernelagent/kb/sources.yaml`, then `./run.sh ingest` |
| Add a colour theme | An entry in `frontend/src/lib/theme.ts`, then `./run.sh ui` |
| Add your own runbook or role without touching the code | Settings → Skills / Role profiles, or `kernelagent skills new NAME` / `kernelagent profiles new NAME` |
