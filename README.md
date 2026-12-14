# SysPilot Engine

A single-agent harness for operating SAP and Linux fleets on the SUSE stack. One agent, one chat, a library
of runbook **skills**, the official SUSE documentation as its knowledge base, and one rule for changes:
**nothing is changed on a host until a person approves the plan, and every plan can be rolled back.**

It replaces the 21-agent LangGraph platform in `backend/` + `frontend/` with something small enough to read
in a day or two: about 10,500 lines of Python, a web UI and a terminal client that use the same API, PostgreSQL,
no message broker, no workers.

```
you ── chat ──▶ agent loop ──▶ tools ─┬─ skill_view            load a runbook (19 built in, add your own)
                  ▲    │              ├─ kb_search / kb_read    official SUSE docs, indexed locally
                  │    │              ├─ ssh_run                read-only diagnostics on fleet hosts
     outcome ─────┘    │              ├─ mcp_*                  read-only Trento / Prometheus / Loki tools
                       │              └─ propose_remediation ──▶ Approvals panel ──▶ you approve
                       │                                              │
                       └──────────── result reported in chat ◀── SSH execution, verify, rollback
                                                                      │
     recalled in later chats ◀── incident memory, learned skills ◀── review of the finished work
```

## Quick start

```bash
cd syspilot-engine
./run.sh db         # once: PostgreSQL in Docker, its database and role; writes ENGINE_DATABASE_URL to .env
./run.sh            # first run: installs deps, indexes the SUSE docs
```

To use a PostgreSQL server you already have, set `ENGINE_DATABASE_URL` in `.env` instead of running
`./run.sh db`. Connect with an ordinary role that owns the database: the rules that keep organisations apart do
not bind a superuser. Coming from a version that kept its data in `data/engine.sqlite`, run `./run.sh migrate`
once before the first start; it moves everything in one transaction and only reads the old file. Everybody signs
in again afterwards.

Run `./syspilot open` for a **sign-in link**. It opens the sign-in page with the engine token already in hand, so
you can create the first account without typing it. The first visit shows
what SysPilot is and what the agent may and may not do; after you sign in, a guided setup follows:

1. **A model**: your own API key or a local endpoint.
2. **A host**: a machine it may log in to.
3. **Connectors**: the addresses of the Trento, SUSE Multi-Linux Manager, Prometheus and Loki MCP servers.

Everything in the setup can be skipped and changed later under Settings. The same three steps are available in
a terminal with `./syspilot setup`.

Nothing about a particular site is built in: no host, address, URL or credential is in the code or in the
repository. Requirements: Python 3.11+, Docker or a PostgreSQL server, network access to your hosts, to documentation.suse.com (for indexing)
and to your LLM endpoint.

| Command | What it does |
|---|---|
| `./run.sh` | Start the engine and UI |
| `./run.sh db` | Start PostgreSQL in Docker and create the database and role (safe to repeat) |
| `./run.sh migrate` | Move the data of an earlier version from SQLite into PostgreSQL, once |
| `./syspilot` | Chat in the terminal (see below) |
| `./run.sh ingest` | Rebuild the documentation index (`cd backend && python -m engine.kb ingest --only <key>` for one document) |
| `./run.sh test` | Run the engine's test suite |
| `./run.sh ui` | Rebuild the web UI in `frontend/` into `frontend/dist/` (Node 20+; only needed after changing `frontend/src/`) |
| `cd backend && python -m engine.kb search "query"` | Query the index from the shell (with the virtualenv active) |

Settings are environment variables; see `.env.example`.

## Documentation

The guides are in [docs/](docs/README.md):

| | |
|---|---|
| [Features](docs/features.md) | What the product does |
| [Getting started](docs/getting-started.md) | First run and first question |
| [Deployment](docs/deployment.md) | Docker Compose, Kubernetes, database, TLS, backup, upgrade |
| [Configuration](docs/configuration.md) | Every setting and file |
| [User guide](docs/user-guide.md) | Chat, approvals, RCA reports, scheduled tasks, terminal client |
| [Administration](docs/administration.md) | Accounts, hosts, connectors, models, skills, audit log |
| [Security](docs/security.md) | What the agent may do and what remains your job |
| [API](docs/api.md) | The HTTP API |
| [Troubleshooting](docs/troubleshooting.md) | Symptoms, causes and fixes |
| [Architecture](docs/ARCHITECTURE.md) | Components, the agent loop, the approval workflow |

## Deployment

`./run.sh` runs the engine from source on one machine. To run it for a team, use the container image with
Docker Compose or the Helm chart: [docs/deployment.md](docs/deployment.md) has both, the database setup, backup and upgrade.

## In the terminal

`./syspilot` is a client of the same API as the web UI, so the same rules apply: read-only commands run on
their own, a change waits for your approval. If no engine is running it starts one inside the command for as
long as the command runs.

```text
$ ./syspilot
SysPilot · 6 hosts · 19 skills · type /help

› which hosts need a reboot?
  ssh_run all $ zypper needs-rebooting done
  Two of six hosts need a reboot: app-03 and app-07.
```

| Command | What it does |
|---|---|
| `./syspilot` or `./syspilot chat` | Interactive chat. A proposed plan is shown with every command and you are asked to approve it. `/help` lists the slash commands (`/approvals`, `/approve ID`, `/reject ID`, `/rollback ID`, `/skills`, `/sessions`, `/resume N`, `/status`) |
| `./syspilot chat -m "…"` | One message, print the answer, exit. A proposed plan is left waiting |
| `./syspilot setup` | Connect a model, a host and an MCP server, step by step |
| `./syspilot status` | What the engine is connected to |
| `./syspilot model list\|add\|test\|default\|remove` | Model providers |
| `./syspilot hosts list\|add\|test\|remove\|key` | Hosts; `key` prints the command that authorises the engine's SSH key |
| `./syspilot mcp list\|add\|remove\|refresh` | MCP servers |
| `./syspilot skills list\|show\|new\|add\|remove` | Runbooks, including your own (next section) |
| `./syspilot approvals [list\|show\|approve\|reject\|rollback]` | Plans; `approve --yes` is refused for a high-risk plan |
| `./syspilot incidents [query]` | What the engine remembers |
| `./syspilot open` | Print the sign-in link for the web UI and open it |
| `./syspilot serve` | Same as `./run.sh` |

Secrets are never taken from the command line: the CLI asks with a hidden prompt, or reads an environment
variable you name (`--api-key-env`, `--secret-env`). To use an engine on another machine set `SYSPILOT_URL` and
`SYSPILOT_TOKEN`; `SYSPILOT_OPERATOR` is the name recorded with your decisions (default: your login name).

## Accounts, roles and organisations

An account belongs to one organisation and has one role in it. Organisations share nothing: chats, hosts,
connectors, model providers, memory, plans and audit log are separate, in the API and again in the database.

| Role | May |
|---|---|
| Viewer | See status, hosts, plans, incidents and the results of scheduled tasks |
| Operator | Also chat with the agent, schedule tasks, propose plans, and approve or roll back those of low and medium risk |
| Admin | Also approve high-risk plans and manage model providers, hosts, connectors, skills, notifications, members and the audit log |
| Owner | Also change the organisation itself |

Whoever runs the installation is in addition a *platform administrator*: mail server, Google sign-in, public
address, and the list of organisations. The **engine token** (`data/api_token`) has all of these rights in the
first organisation. It is for setting up, for the CLI and for getting back in; people should use accounts, so the
audit log names them.

Permissions are checked in the backend (`backend/engine/access.py`) on every request and on every tool call. The agent
has no rights of its own: it acts with those of the person who sent the message.

**How an account comes into being.** The first one is made with the sign-in link. After that:

- an admin invites somebody or creates the account under **Settings → Members**;
- somebody signs in with a Google address or domain listed in `ENGINE_GOOGLE_ALLOWED`;
- with `ENGINE_OPEN_SIGNUP=true`, anybody who confirms an email address can register. That founds a *new*
  organisation with no access to the others and no access to private network addresses.

**Mail.** Confirming an address, resetting a password, invitations by mail and mailed reports need an SMTP server:
**Settings → Sign-in and mail**. Set the **public address** there too; links in mails start with it. Without mail,
an admin can copy invitation and recovery links and pass them on.

**Google.** Create an OAuth client ID of type *Web application* in the Google Cloud console, add the address
people open to its *Authorised JavaScript origins*, and enter the client ID under **Settings → Sign-in and mail**
(or as `ENGINE_GOOGLE_CLIENT_ID`). Google accepts `https://` addresses with a domain name and
`http://localhost`, not a plain IP address. There is no client secret: the engine checks the signature, audience,
expiry and verified address of the ID token. An existing account is linked to Google under **Settings → Security**.

**Sessions.** The browser keeps a 15-minute access token in memory only, and a refresh token in an HttpOnly,
SameSite=Strict cookie that is replaced at each use. A refresh token used twice ends the session. **Settings →
Security** lists the browsers that are signed in and signs them out; a changed role, a disabled account or a
signed-out browser takes effect at the next request.

## Bring your own LLM

Providers are added at runtime in the UI (or `POST /api/llm`) and stored with the API key encrypted.
Two API types cover practically everything:

| API type | Works with | Base URL example |
|---|---|---|
| OpenAI-compatible | OpenAI, OpenRouter, Ollama, vLLM, LiteLLM, SUSE AI, Mistral, any gateway that speaks `/chat/completions` | `http://localhost:11434/v1` |
| Anthropic | Claude models through the Messages API | `https://api.anthropic.com` |

The model must support tool calling. **Save and test** sends a one-line prompt and shows the reply. One provider
is the default and answers all chats. Others can be marked as a reserve: when the default has an outage, hits a
limit or refuses its key, the next one takes over for that turn and the chat says so.

Be aware that command output from your hosts is sent to whichever model you configure. Use a model endpoint
you are allowed to send that data to; for sensitive landscapes that usually means a self-hosted one.

## Connecting your hosts and MCP servers

An admin adds the organisation's connections in the UI; they are stored with every secret encrypted
(Fernet, key in `data/secret.key` or `ENGINE_SECRET_KEY`) and are never returned by the API or shown to the model.

**Hosts** (Settings → Hosts). Five ways to sign in:

| Method | What you provide |
|---|---|
| Engine key (recommended) | Nothing secret. Each organisation has its own ed25519 key pair, created on first use; the private key is stored encrypted. Settings shows a one-line command that adds its public key to `authorized_keys`; run it on the host as the login user. To revoke access, delete that line. |
| Password | The login password, stored encrypted |
| Private key | An unencrypted OpenSSH or PEM key pasted into the form, stored encrypted |
| Key file | A path on the engine host |
| SSH agent | Nothing; the engine user's agent or default keys are used |

**Save and test** logs in and shows the host name, kernel and OS. A non-root login can run commands through
passwordless sudo. Tags group hosts (`tag:prod`), and the agent addresses hosts only by the names you give them.

**Connectors** (Settings → Connectors) are MCP servers. Trento, SUSE Multi-Linux Manager (`mlm`), Prometheus and
Loki are part of every installation: they are always listed, need only an address, and cannot be removed or
switched off. **Add a connector** adds any other server that speaks MCP over HTTP: a name, the Streamable-HTTP URL and, if needed, a bearer token. The engine lists the server's tools, gives the agent the read-only ones and shows the rest as withheld; "Also
allow" and "Never allow" take tool-name patterns. Changing an address means entering its secret again, so a stored
token or password is never sent to a new place.

**Which one the agent uses.** MCP servers are the management and monitoring systems that already watch the
fleet, so the agent goes to them first for anything fleet-wide: health overviews, patch, CVE and reboot status,
cluster and SAP state, metrics, alerts and logs. One call answers for many machines and logs in to none. It
uses SSH when you ask for a deep analysis of particular hosts, when the answer needs detail no integration
holds (a configuration file, a journal, a live cluster state), when an integration's answer is missing or
contradicts something, to confirm the evidence before it proposes a remediation, and to check the result
afterwards. Changes go through neither: they go through a plan you approve. At the start of every turn the
engine checks which MCP servers are connected (a server that was down is tried again after 20 seconds, the
others every two minutes, and the check never holds a turn up for more than a few seconds) and tells the agent,
which falls back to SSH and says so when the integration it would normally ask is unreachable. Give each MCP
server a description: it is what the agent reads to decide which one to ask.

A YAML file is still supported for people who keep their fleet in version control or configuration
management: copy `backend/config/inventory.example.yaml` to `backend/config/inventory.yaml` (git-ignored; secrets can be
`${ENV_VAR}` references). Its entries appear in Settings marked "inventory file" and are changed in the file.

## Skills

A skill is a folder with a `SKILL.md` (the Hermes agent format: YAML frontmatter + Markdown). The agent sees
every skill's name and description, and loads the full runbook only when a task matches.

| SAP | Linux fleet |
|---|---|
| `sap-landscape-discovery` | `sles-patching` |
| `hana-system-replication` | `kernel-live-patching` |
| `hana-database-health` | `cve-triage` |
| `hana-cluster-maintenance` | `service-triage` |
| `pacemaker-cluster-triage` | `disk-space-triage` |
| `sap-ensa2-cluster` | `performance-triage` |
| `saptune-tuning` | `mlm-client-management` |
| `trento-checks` | `multi-linux-patching` (RHEL-compatible, Ubuntu) |
| | `snapper-rollback` |
| | `supportconfig-collection` |

Each built-in skill has the same shape: **Diagnose** (read-only commands), **Interpret**, **Remediation
patterns** (step / rollback / verify), **Never**, **Documentation**. A test asserts that every command in every
`## Diagnose` block is accepted by the read-only policy, so a skill cannot tell the agent to run something it
would be refused.

### Root cause analysis with a report

Ask for an RCA ("do an RCA for the fencing of node 2 last night and give me the report") and the agent follows the
built-in `rca-report` skill: it builds a timeline from the logs and metrics connectors, looks up past incidents,
reads the runbook for the component and the indexed documentation, checks on the machine where it has a login, and
saves a report with `report_save`. The chat then shows a card to download it as **Markdown** or **PDF**
(`GET /api/reports/{id}?format=md|pdf`; a report belongs to its chat and is seen by whoever may see the chat).

The report ends with the recommended remediation. Nothing is changed by the analysis itself: answer "yes, prepare
it" and the agent submits the fix as a plan for approval, like any other change, on a machine that is connected.

The engine does not take the model's word for what a report rests on. A report that skipped the documentation or
the runbook, calls a cause confirmed without a check on the machine, or cites a link no tool returned is sent back
once; links that are still unverified are taken out; and the engine adds its own line under every report saying
which connectors were queried, whether the documentation was searched, which runbooks were read and which machines
a command ran on.

### Your own skills

Write down how your team checks and fixes something, and the agent follows it.

- **Web UI**: Skills → New skill. Start from the template or load a `SKILL.md` file, press **Check**, then save.
  Any skill can be opened, downloaded, and customised (a copy of a built-in skill that the agent then uses
  instead of the original; delete your copy to go back).
- **Terminal**: `./syspilot skills new disk-latency` writes `disk-latency/SKILL.md` to edit,
  `./syspilot skills add ./disk-latency --check` validates it, `./syspilot skills add ./disk-latency` installs it.
- **Files**: drop a folder with a `SKILL.md` into `data/skills/` and restart.

Check and save tell you which commands in your `## Diagnose` section the read-only policy would refuse. That is
advice, not a refusal: the skill is saved, but the agent cannot run those commands on its own and should
propose them as plan steps instead. A skill is limited to 24,000 characters.

## Scheduled tasks

Under **Scheduled tasks** the agent gets a role, a task and a time: once at a date, or repeatedly (daily, on
weekdays, weekly, monthly, or a cron expression) in a time zone you choose. Templates cover a root cause analysis,
a fleet health report, a capacity review, patch and CVE compliance, and SAP HANA backup and replication.

- The run is a chat of its own, so the report can be read, continued and questioned. The report is also sent to
  the notification channels you pick: email addresses or a Microsoft Teams webhook (**Settings →
  Notifications**). A task can be told to write only when there is something to report.
- A run has the rights its owner has *at that moment*. If the owner was removed, disabled or may no longer
  schedule, it does not start. It may propose a plan, which waits for a person; nothing in a schedule can approve one.
- Each appointment is claimed in the database before it starts, so it runs at most once, also after a crash. A
  one-off task that was missed is made up for up to 24 hours late, a repeated one up to 2 hours.

There is no separate scheduler service: the engine looks every 15 seconds for what is due in PostgreSQL.

## Memory and long chats

The design follows the Hermes agent: memory that is small, curated and visible, instead of a growing pile.

- **Two sets of notes** (Settings → Notes): facts about your environment (3,000 characters, shared by the
  organisation) and how you want to be worked with (1,500 characters, only in your own chats). Both are read at the
  start of a chat. When one is full the agent has to merge or remove notes itself; nothing is dropped silently.
- **Long chats are compacted.** When the model's context window is about 70 % full, the older part is replaced, for
  the model, by a summary; the recent part stays word for word, and the whole chat stays readable for you. Set a
  provider's context size if it is not the assumed 110,000 tokens.
- **Only what is needed is kept.** Old tool output is cut to a few lines after 30 days, audit entries are deleted
  after a year, and the last 50 runs of a task are kept. Chats stay until you delete them. How long tool output, chats and
  the audit log are kept is set under **Settings → Organisation**.

## Learning: incident memory and learned skills

The engine remembers what happened on your fleet and uses it next time. The design follows the Hermes agent's
learning loop (agent-written skills, bounded memory, full-text recall of past work, a background review after
a task), narrowed to what an operations tool should be allowed to learn.

- **Incidents are recorded by the engine, not by the model.** Every remediation that is applied, fails, is
  rolled back or is rejected becomes an incident record (what was changed, where, how it ended). The agent adds
  investigations that ended without a change with `incident_save`.
- **A background review fills in the rest.** After a remediation finishes, or after a turn with five or more
  tool calls, one extra model call reads the transcript and may complete the incident (symptom, cause, lesson),
  write a skill, or save an environment note. It has those three tools and nothing else: it cannot run commands.
  What it saved appears in the chat as a "Learned" note.
- **Recall is automatic.** When a new message resembles a past incident (same host plus a matching term, or
  three matching terms), the record is added to the conversation, labelled as a record of the past. The agent
  can also search with `incident_search`.
- **Learned skills stay inside the rules.** A skill the agent writes is stored in `data/skills-learned/`, shown
  as "learned" in Settings, and can be deleted there. Each command in its `## Diagnose` section must pass the
  read-only policy, and it cannot replace a built-in skill. Its remediation steps still go through approval
  like any other plan.

Browse and delete incidents under Settings → Incident memory. `ENGINE_AUTO_LEARN=false` switches the
background review off (incidents are still recorded); `ENGINE_REVIEW_MIN_TOOL_CALLS` sets how much work a
turn needs before it is reviewed. The review costs one or two extra model calls per reviewed task.

## What the agent loop guarantees

The loop in `backend/engine/agent.py` is small, and these properties are each covered by a test in
`backend/tests/test_harness.py`:

- **Bounded.** At most `ENGINE_MAX_ITERATIONS` tool rounds per message, `ENGINE_TOOL_TIMEOUT` seconds per tool
  call, and three identical calls per turn; after that the model is told the result will not change.
- **Read-only checks run together.** When one model reply asks for several read-only tools, they run
  concurrently. A reply that contains anything else (a plan, a saved note) runs in order.
- **The stored conversation is always well formed.** A model reply with tool calls is written together with
  one result per call, also when you press Stop half way; unfinished calls are recorded as cancelled, and the
  chat can be continued.
- **Malformed model output cannot break a turn.** Unknown tools, missing arguments, wrong types, invalid JSON
  and reused or missing tool-call ids all come back to the model as text it can act on.
- **Empty and cut-off replies are handled.** An empty reply is retried once; an answer that hit the output
  limit says so.
- **The sent history only grows between compactions.** Old messages are not rewritten, which keeps provider
  prompt caches valid and satisfies providers that verify replayed reasoning blocks; when the context window fills
  up, the oldest part is replaced by a summary in one step.
- **A message can be edited and an answer asked for again.** The chat is cut back to that message of yours and
  the turn runs again from there, so the model never sees the replaced part. Plans and incident records that
  came out of the replaced part stay.
- **Answers arrive as they are written.** The reply is streamed from the model and passed on piece by piece;
  an endpoint that cannot stream is asked for the whole reply instead, without you noticing more than a wait.
  What was already written when you press Stop, or when the connection to the model breaks, is kept in the chat.
- **Charts show what the monitoring system returned.** When an MCP tool answers with metric samples (the
  Prometheus result format), the engine picks the numbers out of the result and the UI draws them: values over
  time as lines, one value per host as bars, with a table view of the same data. A chart is headed by what its
  query measures (CPU, Memory, Disk, Swap, Load, Network) with the query itself below, and the agent knows the
  usual node exporter queries for CPU, memory and disk usage in percent. The model never supplies chart
  data, and for a result that is drawn it reads one exact line per series (last, lowest, average, highest, time
  of the highest) instead of the first part of the raw samples.
- **The model knows what time it is.** Every message of yours carries the time it was sent (stored with it, so
  earlier messages never change), which is what "over the last hour" is worked out from.
- **A refused SSH login is not repeated.** The commands queued behind it are answered at once for a minute
  instead of each trying the same password, so a wrong password does not lock the account.
- **Every turn is accounted for.** Rounds, tool calls, tokens and seconds are shown under the answer and
  written to the audit log.

[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) describes the whole workflow with diagrams.

## Knowledge base

`python -m engine.kb ingest` downloads the guides listed in `backend/engine/kb/sources.yaml` from
documentation.suse.com, splits them by section and indexes them in SQLite FTS5 (BM25). No embedding model and
no network access are needed at query time, and every result carries the URL of its section, which the agent
cites. Currently indexed (about 4,800 sections): SLES 15 SP7 administration, tuning, security, storage and
upgrade guides; SLE High Availability administration; SLES for SAP and saptune guides; Trento; the SUSE Best
Practices for SAP HANA system replication (classic and angi, scale-up and scale-out), S/4HANA ENSA2, SAP
monitoring and HANA hardening; SUSE Multi-Linux Manager 5.1 client, administration, workflow, Salt and
spacecmd guides; SUSE Multi-Linux Support for RHEL 9.

To add a document, append a line to `sources.yaml` and re-run the ingest. The index lives in `data/` and is not
committed.

## How changes are kept safe

**1. The agent can only read on its own.** `ssh_run` accepts a command only if every part of it is on an
allowlist of read-only invocations (`backend/engine/policy.py`): `crm_mon -1`, `zypper lp`, `hdbnsutil -sr_state`,
`systemctl status`, a single `SELECT` through `hdbsql`, and so on. Redirections to files, command
substitution, subshells, unknown binaries, and reads of secret material (`/etc/shadow`, private keys, cluster
auth keys, HANA key stores) are not accepted. Unknown means no. Sites can allow extra read-only tools under
`policy.extra_readonly_commands` in the inventory file.

**2. Changes go through a plan.** The agent calls `propose_remediation` with hosts, steps, and for each step
the command, a rollback command, a verify command and the files to back up. The engine computes a risk floor
from the commands (the agent cannot label a reboot "low"), flags steps without a rollback, and refuses
catastrophic commands outright (`rm -rf /`, `mkfs`, `dd` to a device, erasing the cluster configuration).

**3. A person decides.** The plan appears in the **Approvals** panel with every command visible. High-risk
plans need an admin and an explicit acknowledgement. Pending plans expire after 24 hours because the diagnosis goes stale.

**4. Execution is careful.** Hosts are processed one at a time; the first failure stops the rollout. Per host:
pre-check → optional snapper pre-snapshot → back up declared files → run each step → verify it → post-snapshot.

**5. Rollback.** Automatic for a host whose step fails, and available as a button afterwards. Steps are undone
newest first; for each step the engine restores its backed-up files and then runs its rollback command; finally
`snapper undochange PRE..POST` reverts package and file changes when the plan took snapshots. Rollback results
are recorded per action.

Every command the agent runs and every decision is written to the audit log (**Settings → Audit log**).
MCP tools run without approval, so only read-only ones are given to the agent; the rest are listed as
withheld under **Settings → Connectors** and can be exposed per server with `allow_tools`.

## Security

| Concern | What the engine does |
|---|---|
| Authorisation | Roles checked in the backend for every request and tool call. What a model writes is never read as a decision about access |
| Tenant isolation | Every query is bound to one organisation, and PostgreSQL row level security refuses rows of another one, even for the engine's own database role |
| Passwords | scrypt (64 MiB per guess), at least 10 characters, common ones refused; sign-in attempts limited per address and per account |
| Sessions | Short access tokens, rotating refresh tokens with reuse detection, revocation at once |
| Account changes | A new email address has to be confirmed; sensitive changes ask for the password again; recovery links work once, for 30 minutes |
| Cross-site requests | SameSite=Strict cookie used by two routes only, Origin check, no CORS origins unless listed, a strict Content-Security-Policy |
| SQL injection | Parameters only, never values in SQL text |
| SSRF | Addresses people type in are checked when saved and again when connecting; cloud metadata, link-local and the engine's own ports are never reachable |
| Prompt injection | Tool output is marked as data and stripped of invisible characters. If it appears to address the model, nothing can be written to memory for the rest of the turn, and a plan from that turn carries a warning |
| Unauthorised commands | Read-only allowlist for `ssh_run`; everything else needs a plan that a person approves |
| Secrets | Encrypted at rest, never returned by the API or shown to the model, masked in command output |
| Audit | Sign-ins, configuration changes, agent runs, commands and decisions, hash-chained and append-only. **Verify** under Settings → Audit log recomputes the chain |
| Load | Requests limited per account (300 a minute by default) and in size |

What remains yours to do:

- **Use TLS when the engine is reachable by others.** It binds to `127.0.0.1` by default and warns when it serves
  plain HTTP beyond that: passwords and sessions could then be read on the network. Set `ENGINE_TLS_CERT` and
  `ENGINE_TLS_KEY`, or put a TLS reverse proxy in front.
- **Protect the machine and `data/`.** The engine holds credentials for your fleet, often root. `data/secret.key`
  decrypts every stored secret; back it up apart from the database, because one is useless without the other. To
  change it set `ENGINE_SECRET_KEY=new,old`.
- **Treat the engine token like a root password.** To replace it, delete `data/api_token` and restart.
- **Read the commands before approving.** Masking of secrets and detection of injected instructions are best effort;
  the approval step is the control that matters. Review what appears under Skills and Incident memory as well.
- The hash chain shows that an entry was altered or removed. It does not stop somebody with full control of the
  database from rewriting all of it; send the log elsewhere if you need that.
- Host keys are pinned on first contact (`data/known_hosts`); a changed key is refused until an admin clears it.

## Layout

```
backend/            everything the server runs: Python 3.11+, FastAPI
  engine/           the Python package
    agent.py        the loop: model → tool calls → results → model, until it answers
    context.py      what the model is sent of a long chat: compaction with a summary
    memory.py       the two curated sets of notes
    guard.py        marks tool output as data, notices text that addresses the model
    tools.py        tool definitions and handlers
    policy.py       read-only allowlist, blocked commands, risk scoring
    remediation.py  plan validation, approval lifecycle, execution, rollback
    ssh.py          asyncssh executor (host-key pinning, remote timeouts)
    connections.py  hosts and MCP servers added in the UI: validation, encrypted storage, the engine's SSH key
    access.py       roles and permissions, for people and for the agent
    accounts.py     passwords, Google, verification, recovery, invitations, sessions
    scheduler.py    scheduled tasks
    notify.py       mail and Microsoft Teams
    net.py          outgoing connections (SSRF checks); limits.py: rate limits; crypto.py: encryption
    db.py           PostgreSQL access, bound to one organisation; schema.py: tables and row level security
    workspace.py    puts the parts together: the installation, and one workspace per organisation
    skills.py       SKILL.md loader (built-in, yours, learned)
    learning.py     incident memory, recall, and the background review that writes skills
    kb/             documentation ingest (sources.yaml) and FTS5 search
    llm/            OpenAI-compatible and Anthropic adapters, and the switch to a reserve provider
    charts.py       picks metric samples out of a tool result for the chart in the chat
    mcp_client.py   minimal MCP (Streamable HTTP) client
    app.py, api/    FastAPI: security headers and limits; the routes by subject
    cli.py          the terminal client (./syspilot): chat, approvals, skills, connections, setup
  skills/           built-in runbooks (sap/, linux/)
  config/           inventory.example.yaml (optional file-based inventory; inventory.yaml is git-ignored)
  scripts/          setup-db.sh, run by ./run.sh db
  tests/            policy, remediation/rollback, agent loop, security, accounts, schedules, migration, API, CLI
  requirements.txt, requirements-dev.txt, pytest.ini
frontend/           the web UI: React 19, TypeScript, Vite, Tailwind v4, framer-motion, zustand
  src/, public/     its source
  dist/             the built UI, served by the engine (produced by ./run.sh ui; do not edit by hand)
docs/               the guides (start at README.md); ARCHITECTURE.md: components, the agent loop, the workflows
data/               doc index, engine token, encryption key, skills, pinned host keys (git-ignored)
deploy/             docker/: Compose stack (TLS proxy, engine, PostgreSQL); helm/syspilot/: chart for Kubernetes
Dockerfile          the image both use: the engine and the built UI
run.sh, syspilot    start the engine from source; the terminal client
docker-compose.yml  PostgreSQL alone, for running from source (./run.sh db)
.env                settings (git-ignored; see .env.example)
```

## API

All routes need `Authorization: Bearer <token>` (the engine token or an account's access token) except
`/api/health` and the sign-in routes. Each checks the role of the caller. `ENGINE_API_DOCS=true` serves a complete
list at `/docs`.

| Route | Purpose |
|---|---|
| `POST /api/sessions`, `POST /api/sessions/{id}/chat` | Create a chat; send a message (server-sent events: `start` with the id of the stored message, `delta` for each piece of the answer as it is written, `text` with the complete text of that reply, `tool_call`, `tool_result` (its `meta.chart` holds chart data when the result was metric samples), `event`, `error`, `done`). With `replace_from` (the id of an earlier message of yours) the chat is cut back to that message first: an edit, or the same text for a new answer |
| `GET/PATCH/DELETE /api/sessions/{id}` | Read a chat with its messages; rename it (`{"title": …}`); delete it |
| `/api/auth/…` | `config`, `signup`, `register`, `verify`, `login`, `google`, `refresh`, `logout`, `forgot`, `reset`, `accept` (an invitation), `me`, `password`, `email`, `sessions` |
| `/api/users`, `/api/invites` | Members of the organisation, their roles, sessions and recovery links; invitations |
| `GET/PUT /api/org`, `/api/platform/…` | The organisation and how long data is kept; mail, Google, public address and organisations of the installation |
| `GET/POST /api/schedules`, `PUT/DELETE /api/schedules/{id}`, `POST …/run`, `GET …/runs` | Scheduled tasks |
| `GET/POST /api/channels`, `PUT/DELETE /api/channels/{id}`, `POST …/test` | Email and Teams channels |
| `GET/PUT /api/memory`, `PUT /api/memory/personal` | Notes |
| `GET /api/approvals`, `POST /api/approvals/{id}/approve\|reject\|rollback` | Human-in-the-loop decisions |
| `GET/POST/PUT/DELETE /api/llm`, `POST /api/llm/{id}/test\|default` | LLM providers |
| `GET/POST /api/hosts`, `PUT/DELETE /api/hosts/{name}`, `POST /api/hosts/{name}/test\|forget-key` | Hosts |
| `GET/POST /api/mcp`, `PUT/DELETE /api/mcp/{name}`, `POST /api/mcp/refresh` | MCP servers |
| `GET /api/connections`, `POST /api/inventory/reload` | Sign-in methods and the engine's public key; re-read the inventory file |
| `GET/POST/DELETE /api/skills`, `GET /api/skills/template`, `POST /api/skills/check` | Skills: list, read, save, remove; a starting template; validate without saving |
| `GET /api/kb/search`, `GET /api/audit`, `GET /api/audit/verify` | Docs; the audit log and a check of its chain |
| `GET /api/incidents?q=`, `DELETE /api/incidents/{id}` | Incident memory |

## Web UI

The UI is built from `frontend/` (the same stack as the main SysPilot frontend: React 19, TypeScript, Vite,
Tailwind v4, framer-motion, lucide-react, zustand) into `frontend/dist/`, which the engine serves. The built files are
kept in the tree, so running the engine needs no Node. After changing `frontend/src/`:

```bash
./run.sh ui                      # npm install (first time) + type-check + build into frontend/dist/
cd frontend && npm run dev       # or: live reload on :5174, API calls forwarded to a running engine
cd frontend && npm test          # theme contrast and transcript tests
```

In the chat, every message of yours can be copied, edited and sent again, and every answer can be copied or
asked for again; code blocks have their own copy button. Editing or asking again from an earlier message
replaces what came after it, and says so first. Under an answer the agent suggests three follow-up questions.
Chats are listed by the day they were last used, can be searched once there are more than five, and are renamed
(the pencil, a double click, or the title above the chat) and deleted from the list. What you typed and did
not send is kept per chat while the page is open, and a failed turn offers "Try again". Answers appear as they
are written. A metrics result is drawn under its tool call as a chart: point at it (or use the arrow keys) to
read every series at one time, and switch to "Table" for the figures; it is still there when the chat is
opened again.

Design rules live at the top of `frontend/src/index.css`: one accent (the brand blue) used sparingly, green, amber
and red only for meaning, hairline borders instead of shadows, one easing curve, and a command always written
as `host $ command` in mono. Colours are tokens only. Under Settings → Appearance you can pick (and the choice follows your account) SysPilot (the
default), Midnight, Absolutely, Catppuccin, Codex, Everforest, GitHub, SUSE, Dracula, Nord, Gruvbox, Solarized,
Tokyo Night, Rosé Pine, Monokai or One, each dark or light, or Auto to follow the device. A theme is one entry in `frontend/src/lib/theme.ts`, and a test checks every theme for contrast.

## Not included (on purpose)

Dashboards, alert routing, SAML or OIDC sign-on other than Google, multi-factor sign-in with a password, the A2A
gateway and the HANA ML forecasting of the old platform are not part of this engine.
