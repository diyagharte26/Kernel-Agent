# SysPilot Engine: architecture and agentic workflow

This document explains how the engine is put together and what happens, step by step, when someone asks it
to do something. It describes the code in `syspilot-engine/` as it is; file names in brackets say where each
part lives.

## The idea in five sentences

There is one agent. It is a loop: a language model is shown the conversation and a set of tools, asks for
some of them, sees the results, and repeats until it has an answer. On its own the agent can only *read*:
runbooks, documentation, and the output of commands that are provably read-only. To *change* a machine it has
to write a plan, and a person has to approve that plan before the engine runs it, with a rollback ready.
Afterwards the engine records what happened, so the next conversation about the same problem starts from
experience.

Everything specific to a site (the model, the machines, the MCP servers, their credentials) is entered by an
admin at runtime; secrets are stored encrypted. Nothing of that kind is in the code.

## Components

```
 Browser / CLI                         Engine process (FastAPI, one Python process)                    Outside
┌──────────────────┐   HTTPS/SSE   ┌──────────────────────────────────────────────────────────┐
│ Chat             │──────────────▶│ app.py + api/  limits, sign-in, role check, SSE stream   │
│ Approvals        │◀──────────────│                                                          │
│ Scheduled tasks  │               │ Platform: database, accounts, mail, docs index, scheduler│
│ Settings         │               │   └── Engine: one workspace per organisation             │
└──────────────────┘               │        agent.py      the loop                            │
                                   │         ├── context.py    what is sent of a long chat    │
                                   │         ├── llm/ ────────────────────────────────────────┼──▶ your model (any provider)
                                   │         └── tools.py      role check, then the handler   │
                                   │              ├── skills.py, kb/   runbooks, SUSE docs    │
                                   │              ├── policy.py ─▶ ssh.py ────────────────────┼──▶ your hosts (SSH)
                                   │              ├── mcp_client.py ──────────────────────────┼──▶ your MCP servers
                                   │              ├── memory.py, learning.py                  │
                                   │              └── remediation.py ─▶ ssh.py ───────────────┼──▶ your hosts (SSH)
                                   │        notify.py ────────────────────────────────────────┼──▶ SMTP server, Microsoft Teams
                                   │        db.py + crypto.py ────────────────────────────────┼──▶ PostgreSQL
                                   └──────────────────────────────────────────────────────────┘
                                     data/  secret.key, api_token, kb.sqlite (docs index), known_hosts, skills*/
                                            orgs/<id>/ for the skills and host keys of further organisations
```

| Part | File | Responsibility |
|---|---|---|
| HTTP surface | `backend/engine/app.py`, `backend/engine/api/` | Security headers, Origin check, size and rate limits; routes by subject, each with the permission it needs |
| Assembly | `backend/engine/workspace.py` | `Platform`: what the installation has once. `Engine`: the workspace of one organisation, created when first needed |
| Roles | `backend/engine/access.py` | The table of permissions, and `Principal`: who a request, a tool call or a run acts for |
| Accounts | `backend/engine/accounts.py` | Passwords, Google, confirmation, recovery, invitations, sessions |
| Scheduled tasks | `backend/engine/scheduler.py` | Claims what is due, runs it as a chat with the rights of its owner, delivers the report |
| Delivery | `backend/engine/notify.py` | Mail and Microsoft Teams |
| Outgoing connections | `backend/engine/net.py` | Checks addresses people typed in, when saved and again when connecting |
| Agent loop | `backend/engine/agent.py` | One turn: model ⇄ tools until an answer; recall; hand-off to review |
| Context | `backend/engine/context.py` | The view of a long chat that the model is sent; compaction with a summary |
| Memory | `backend/engine/memory.py` | Two small curated sets of notes: the environment, and the person |
| Untrusted text | `backend/engine/guard.py` | Marks tool output as data, removes invisible characters, notices text that addresses the model |
| Tools | `backend/engine/tools.py` | Tool schemas shown to the model and their handlers; role check; argument checks; per-call timeout |
| What the connectors hold | `backend/engine/observe.py` | Asks the metrics and logs connectors for their labels, machines and metric families, by the tools' names and schemas; no machine or label name is written into the engine or its instructions |
| Reports | `backend/engine/reports.py` | Turns a report's Markdown into a PDF; images and HTML in it are not followed |
| Policy | `backend/engine/policy.py` | Decides whether a shell command is read-only, needs approval, or is never allowed; risk scoring |
| SSH | `backend/engine/ssh.py` | Connection pool, host-key pinning, remote timeouts, sudo |
| Remediation | `backend/engine/remediation.py` | Plan validation, approval lifecycle, execution, verification, rollback |
| Learning | `backend/engine/learning.py` | Incident records, recall, the background review that completes incidents and writes skills |
| Skills | `backend/engine/skills.py` | Loads runbooks from three places: built-in, yours, learned |
| Knowledge base | `backend/engine/kb/` | Downloads SUSE guides, splits them by section, SQLite FTS5 search |
| Model adapters | `backend/engine/llm/` | Translate one internal message format to the OpenAI-compatible and Anthropic APIs. `stream()` yields the answer text piece by piece and then the complete reply; `complete()` is the fallback for endpoints that cannot stream. `chain.py` goes on with a reserve provider when one fails |
| Charts | `backend/engine/charts.py` | Recognises metric samples in an MCP tool result (Prometheus matrix or vector), cuts them to a drawable size for the UI (`meta.chart` of the tool result, stored with the message) and writes the exact per-series summary the model reads instead of the raw samples |
| MCP client | `backend/engine/mcp_client.py` | Discovers tools on MCP servers, exposes only the read-only ones, and checks again at the start of a turn which servers are connected. The agent asks them first for fleet-wide questions and uses SSH for deep analysis of particular hosts |
| Connections | `backend/engine/connections.py` | Validates and stores the hosts and MCP servers an admin adds; the four required servers; the organisation's SSH key |
| Storage | `backend/engine/db.py`, `backend/engine/schema.py`, `backend/engine/crypto.py` | PostgreSQL through `OrgDatabase`, which is bound to one organisation; row level security; secrets encrypted |
| Web UI | `frontend/` → `frontend/dist/` | React 19, TypeScript, Vite, Tailwind v4. Built into `frontend/dist/`, which the engine serves. Introduction, sign-in, guided setup, chat, approvals, scheduled tasks, settings |
| Terminal client | `backend/engine/cli.py`, `./syspilot` | The same HTTP API as the web UI: chat, approvals, skills, connections. Starts an engine in-process when none is running |

There is no message broker, no worker process and no second agent. Long-running work (executing a plan, a
scheduled task, the background review) runs as asyncio tasks inside the same process. The scheduler is a loop over
a PostgreSQL table; a workflow service such as Temporal would add a server to run and secure for tasks that are one
agent turn each.

## What the model is given

**A system prompt** [`backend/engine/prompts.py`], rebuilt for every request from current state: the working rules,
the inventory (host names, addresses, tags, descriptions, never credentials), the name and one-line description
of every skill, what the knowledge base covers, the available MCP tools, and the curated notes about the environment
and the person. The notes are a copy made when the chat starts, so saving one does not change the prompt of a
running chat.

**Thirteen built-in tools**, plus one tool per read-only MCP tool:

| Tool | Does | Can it change a host? |
|---|---|---|
| `skill_view` | Loads a runbook's full text | No |
| `kb_search`, `kb_read` | Searches and reads the indexed SUSE documentation | No |
| `list_hosts` | Lists the inventory | No |
| `request_host_access` | Shows the person a form for a host's login; the model never sees what is entered | No |
| `ssh_run` | Runs a command on hosts, **only if the policy classifies it as read-only** | No |
| `mcp_<server>_<tool>` | Calls a read-only tool on an MCP server | No (write tools are withheld) |
| `incident_search` | Searches past incidents | No |
| `memory_save`, `incident_save`, `skill_save` | Saves a note, an incident record, a runbook on the engine | No (engine-side only) |
| `report_save` | Saves a written report (a root cause analysis) with its chat, for download as Markdown or PDF | No (engine-side only) |
| `remediation_status` | Reads the state of a plan | No |
| `propose_remediation` | **Submits a plan for a person to approve** | Only after approval |

There is exactly one path to a change, and it ends at a person. Before any handler runs, `tools.py` checks that the
person the turn runs for may use that tool; tools they may not use are not shown to the model either.

Some rules about *where* the agent looks are enforced in `tools.py` as well, because a model follows them only most
of the time. They use what `observe.py` found out from the connectors, never a list of names:

- **Logs before a login.** `request_host_access` shows no form for a machine whose logs a connector holds until the
  chat has queried them, unless the operator asked to connect it.
- **The machine that was asked about.** When the operator's message names a machine that is not connected,
  `ssh_run` on other machines is refused unless the message names them too or asks about the others, a logs query
  for another machine is flagged, and a plan that would change another machine is refused. A machine's address
  comes from the systems management connector, not from the model.
- **What a report rests on.** The toolbox keeps a ledger per chat of connectors queried, documentation searched,
  runbooks read, machines a command ran on and links that tool results contained. `report_save` compares the
  report with it (see the README) and writes the ledger under the report.

## One turn, step by step

This is the agentic workflow. `Agent.run_turn` in `backend/engine/agent.py` does all of it.

```
 operator message
      │
      ▼
 ┌─ 1. lock the chat (one turn at a time; engine events wait)
 │  2. store the message
 │  3. recall: search incident memory for similar past incidents ──▶ append up to 3 as a labelled record
 │  4. build system prompt + tool list
 │
 │      ┌──────────────────────────── loop, at most 30 rounds ───────────────────────────┐
 │      │ 5. build the view of the history (compact it when the context window fills up)  │
 │      │ 6. call the model                                                              │
 │      │        ├── error ───────────────▶ show it, end the turn                        │
 │      │        ├── empty reply ─────────▶ retry once                                   │
 │      │        ├── text only ───────────▶ store it, leave the loop ────────────────────┼──▶ 9
 │      │        └── tool calls                                                          │
 │      │ 7. for each call: unique id ▸ arguments present? ▸ same call > 3 times? ▸      │
 │      │    run with a time limit                                                       │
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

- **1. One turn per chat.** A lock per chat keeps two messages from interleaving. Engine events (a plan
  finished, something was learned) take the same lock, so they are written between turns, never inside one.
- **3. Recall.** Strict on purpose: an incident is shown only when it shares the host and at least one topical
  term with the message, or at least three topical terms; never from the same chat; never twice in a chat. It
  is appended *after* the operator's message, labelled as a record of the past, so it cannot be mistaken for an
  instruction.
- **5. Context window.** Between two compactions, what is sent only grows at the end, because providers cache the
  unchanged prefix and some verify that replayed reasoning blocks sit in the conversation that produced them. When
  72 % of the window is used, a separate model call writes a summary of the older part (goal, constraints, what was
  checked, plans and decisions); the most recent 28 % stays word for word. The next compaction updates that summary.
  The database always keeps the whole chat.
- **6. Model call.** The adapter turns the internal history into the provider's format. For Anthropic, the
  model's own content blocks (including reasoning blocks) are replayed exactly as received. A refusal or a
  reply cut off at the output limit is reported in plain words instead of failing silently. On an outage, a limit
  or a refused key the next reserve provider takes over for the rest of the turn, unless text is already on screen.
- **7. Tool calls.** Nothing a model sends can raise an exception into the loop. Unknown tool, missing
  argument, wrong type, invalid JSON: each becomes a result the model can read and correct. A call that hangs
  is abandoned after the time limit. Results from outside are put between markers they cannot forge; if one
  addresses the model, the memory tools are refused for the rest of the turn and a plan from it carries a warning. The fourth identical call in a turn is not run; the model is told the
  result will not change.
- **8. Consistent history.** The reply and its results are written in one step, in a `finally` block. If the
  operator presses Stop mid-way, calls that did not finish are recorded as cancelled. The stored conversation
  is therefore always valid for the next request, and anything that did happen (a plan was proposed) stays
  visible.

The browser receives the turn as server-sent events (`text`, `tool_call`, `tool_result`, `event`, `error`,
`done`) and draws each as it arrives.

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

## Changing a system: the approval workflow

```
 agent: propose_remediation(plan)
      │  validate ▸ refuse catastrophic commands ▸ compute risk floor ▸ flag steps without rollback
      ▼
   pending ───────────────▶ rejected          (operator says no; recorded as an incident)
      │   └──────────────▶ expired            (24 h: the diagnosis has gone stale)
      │ operator approves (high risk: an admin, with an explicit acknowledgement)
      ▼
  executing     one host at a time; the first failure stops the rollout
      │         per host: pre-check ▸ snapper pre-snapshot ▸ back up declared files ▸
      │                   each step: run ▸ verify ▸  … ▸ post-snapshot
      ├──────────────────▶ applied  ───────────┐
      └──────────────────▶ failed              │   (the failing host is rolled back automatically)
                              │                │
                              ▼                ▼   operator presses Roll back
                         rolling_back   newest step first: restore files ▸ rollback command ▸ snapper undochange
                              │
                              ├─────────▶ rolled_back
                              └─────────▶ rollback_failed     (shown per action; can be retried)

  executing / rolling_back when the engine stops ──▶ interrupted   (found at next start; can be rolled back)
```

A plan [`backend/engine/remediation.py`] names its hosts and, for every step, the command, a rollback command, a
verify command and the files to back up. Three things are decided by the engine and cannot be talked around by
the model: catastrophic commands are refused at proposal time; the risk level has a floor computed from the
commands (a reboot cannot be labelled low); and status changes are compare-and-set in the database, so a plan
cannot be approved twice or approved after it expired.

When a plan reaches an outcome the engine writes it into the chat as an event, records the incident, and
schedules the review. The agent sees the outcome on its next turn and reports on it.

## Learning workflow

```
 remediation outcome ──▶ engine writes an incident record (what, where, how it ended)     deterministic
 long investigation  ──▶                                                                         │
                                                                                                 ▼
                          background review: one short model conversation over the transcript, with three
                          tools and nothing else: incident_save · skill_save · memory_save
                                   │                    │                   │
                     completes symptom, cause,   writes a runbook     adds an environment note
                     lesson of the incident      (data/skills-learned)    (table memory)
                                   │                    │                   │
                                   └────────────┬───────┴───────────────────┘
                                                ▼
                         "Learned from this work: …" appears in the chat
                                                │
     later chat ──▶ recall (step 3 above) ──▶ the record is in front of the agent before it starts
```

The rules that keep this safe [`backend/engine/learning.py`, `backend/engine/skills.py`]:

- The fact that something was changed, and how it ended, is recorded by the engine from the approval record.
  The model can add the explanation but cannot alter the outcome.
- Everything learned is cleaned before storage: control and invisible characters removed, credential-looking
  strings masked, every field length-limited.
- A learned skill cannot replace a built-in or operator-written one, and every command in its `## Diagnose`
  section must pass the read-only policy. Its remediation advice still goes through approval like any plan.
- The review cannot run commands. It has no `ssh_run` and no `propose_remediation`.
- Incidents and learned skills are listed in Settings and can be deleted there.

## Connections and secrets

```
 operator ──▶ Settings ──▶ connections.py: validate ──▶ encrypt secret (Fernet, data/secret.key) ──▶ PostgreSQL
                                                                                                        │
                    engine start / any change ──▶ load: inventory file (optional) + database ──▶ in-memory inventory
                                                                                                        │
                                             ssh.py and mcp_client.py read credentials from here ◀──────┘
                                             API responses and the system prompt never contain them
```

- **Hosts** can sign in with the organisation's own key pair (an admin adds the public key to the host's
  `authorized_keys`; no secret is typed anywhere), a password, a pasted private key, a key file on the engine
  host, or the SSH agent. Host keys are pinned on first contact and a changed key is refused.
- **MCP servers** are a URL and an optional bearer token. Trento, MLM, Prometheus and Loki are always listed. Tools are classified on discovery; only read-only
  ones are handed to the agent. Discovery runs for all servers at once and replaces the tool list in one step.
- **Model providers** are a base URL, a model name and an API key.
- A YAML inventory file remains as an alternative for sites that manage their fleet as code. Entries from it
  are read-only in the UI.

Trust boundaries worth knowing: the engine process holds credentials for the fleet, so the machine it runs on
must be trusted; output of commands run on hosts is sent to the configured model.

### How SSH works

1. `ssh_run` gets a command and host names. `access.py` decides whether the person may, `policy.py` whether the
   command is read-only. Neither asks the model.
2. `ssh.py` (asyncssh) resolves the address, checks it with `net.py` and dials exactly that address.
3. The host key is compared with `known_hosts`; the first contact pins it, a changed key is refused.
4. One connection per host is kept and shared. Several hosts run at the same time, ten by default.
5. Each command runs under `timeout` on the host, and through `sudo -n` if the host is set up that way.
6. The output is stripped of credential-looking text, cut to size, marked as data and given to the model. The
   command is in the audit log.

A refused login is not tried again for a minute, so a wrong password does not lock the account.

## Who may do what

```
 request ──▶ app.py: size, Origin, rate limit ──▶ token ──▶ session and account, read from the database
                                                                   │
                                                                   ▼
                                  Principal (organisation, name, role) ──▶ the permission of the route
                                                                   │
                     ┌─────────────────────────────────────────────┼──────────────────────────────┐
                     ▼                                             ▼                              ▼
         OrgDatabase: sets app.org_id for           chat turn: tools.py checks         scheduled run: Principal
         the transaction; row level security        the role for each tool call        of the owner, looked up
         hides every other organisation                                                when the run starts
```

- Three layers keep organisations apart: each has its own `Engine` object, its database handle adds the
  organisation to every query, and PostgreSQL refuses other rows. The engine's role is neither a superuser nor
  allowed to bypass the policies, and `FORCE ROW LEVEL SECURITY` binds it although it owns the tables.
- The session is read at every request, so the 15-minute access token is never trusted beyond a sign-out, a changed
  role or a disabled account.
- The refresh token is the only credential in a cookie. It is sent to `/api/auth` alone, with SameSite=Strict, and
  the two routes that read it require a header that another site cannot set.
- The audit log accepts new entries only (a trigger refuses changes; only retention may delete), and each entry
  contains a hash over itself and the one before.

## Scheduled tasks

```
 every 15 s ──▶ claim what is due (next time set in the same transaction) ──▶ owner still there and allowed?
                                                                                │ no ──▶ run marked as refused
                                                                                ▼ yes
             new chat with the role and task ──▶ one agent turn, tools limited ──▶ report stored with the run
                                                                                │
                                             nothing to report and "only findings" chosen ──▶ silent
                                                                                ▼
                                                              email / Teams channels of the task
```

## Data model

PostgreSQL [`backend/engine/schema.py`, `backend/engine/db.py`]. Every table except those of the installation carries `org_id` and a
row level security policy.

| Table | Holds |
|---|---|
| `orgs`, `users` | Organisations and accounts (role, password hash, linked Google account) |
| `auth_sessions`, `auth_tokens` | Signed-in browsers and unused mailed links; only hashes of the tokens |
| `chats`, `messages` | Chats and their messages (operator, assistant, tool results, engine events) |
| `approvals` | Plans with who asked, status, decisions, per-host and per-step results, rollback results |
| `llm_providers`, `hosts`, `mcp_servers`, `channels`, `org_secrets` | Connections and the organisation's SSH key, secrets encrypted |
| `memory`, `incidents`, `skill_usage` | Curated notes, incident records with a search index, use of skills |
| `schedules`, `schedule_runs` | Scheduled tasks and their last 50 runs |
| `audit` | Sign-ins, commands, decisions, configuration changes, the cost of every turn; hash-chained |
| `platform_settings` | Mail, Google and the public address of the installation |

The documentation index is a SQLite file, `data/kb.sqlite`: it is public text, the same for everybody, and can be
rebuilt at any time. Expired sessions and links, old tool output and old audit entries are removed regularly, as set
under Settings → Organisation.

## What is verified, and what is not

Verified by the test suite (561 tests, `./run.sh test`, against a real PostgreSQL): the read-only policy including
every skill's diagnostic commands; plan validation, execution, verification and rollback (also against a real
shell); the loop guarantees listed above; compaction and provider failover; isolation of organisations in the API and
in the database; roles, sign-in, token rotation and reuse, recovery and invitations; SSRF, Origin and rate limits;
detection of injected instructions; schedules; the migration from SQLite; the terminal client driven through its real
argument parser. The web UI has its own tests (`cd frontend && npm test`).

Verified in a headless browser (desktop and phone width) against a scratch engine with a scripted SSH executor, model
and mail server: registration and confirmation, guided setup, every settings page, invitation, a plan proposed and
approved by an operator, a scheduled task with a mailed report, password reset, a demoted role, sign-out of other
browsers, themes.

Verified against a real installation: sign-in, the four required MCP servers, a metrics question answered by a real
model with a chart, and a scheduled task started by the clock (without delivery).

Not yet verified: a real SMTP server, a real Teams webhook, a completed Google sign-in (the button loads; it needs a
client ID), and `snapper undochange` on a real host.

Known limits: the engine is one process and a single point of failure. Rate limits are counted in its memory. A
second process on the same database would not start a scheduled task twice, but chats and plans are not designed to
be shared between processes. There is no multi-factor sign-in for passwords.

## Where to change things

| To … | Touch |
|---|---|
| Allow another read-only command | A rule in `backend/engine/policy.py` and a test in `backend/tests/test_policy.py` |
| Add a runbook | A folder with `SKILL.md` under `backend/skills/`, or Settings → Skills |
| Add a tool | A spec and a `_t_<name>` handler in `backend/engine/tools.py`; its permission in `TOOLS` in `backend/engine/access.py` if "chat" is not enough; add it to `PARALLEL_SAFE` in `backend/engine/agent.py` only if it reads |
| Support another model API | A class in `backend/engine/llm/` implementing `complete()`, and `stream()` if answers should appear as they are written |
| Add a permission or change a role | `PERMISSIONS` in `backend/engine/access.py` and a test in `backend/tests/test_security.py` |
| Add a table | `backend/engine/schema.py`, with `org_id` and in the list of tables that get the policy |
| Add a template for scheduled tasks | `TEMPLATES` in `backend/engine/scheduler.py` |
| Index another document | A line in `backend/engine/kb/sources.yaml`, then `./run.sh ingest` |
| Add a colour theme | An entry in `frontend/src/lib/theme.ts`, then `./run.sh ui` |
| Add your own runbook | Skills → New skill in the web UI, or `./syspilot skills new NAME` and `./syspilot skills add PATH` |
