# SysPilot Engine

An operations agent for SAP and Linux fleets on the SUSE stack. You ask in a chat; the agent reads from your
monitoring and management systems and from your hosts, cites the official SUSE documentation, and proposes changes
as plans that a person approves.

> [!WARNING]
> **Pre-production.** The check that limits the agent's own SSH commands to read-only ones has known gaps: some
> commands that change a system pass it and run without approval. Do not treat it as a security boundary yet.
> Connect test systems only, or use an SSH login without root or sudo rights.

![The approvals panel beside a chat: a plan with its commands, rollback and verification, waiting for a decision](docs/images/approvals.png)

## What it does

- **Answers questions about the fleet** from Trento, SUSE Multi-Linux Manager, Prometheus and Loki, and over SSH
  when it needs detail those do not hold.
- **Proposes changes as plans.** Each step has a command, a rollback and a verification. High-risk plans need an
  administrator.
- **Follows runbooks.** 19 skills for SLES patching, live patching, CVE triage, HANA system replication, Pacemaker
  clusters and more, plus your own.
- **Writes root cause reports** with a timeline and sources, downloadable as Markdown or PDF.
- **Runs scheduled tasks** such as a morning health report, and sends them by mail or Microsoft Teams.
- **Remembers incidents** and recalls them when a similar problem comes up.
- **Serves teams.** Accounts, four roles, separate organisations and a tamper-evident audit log.
- **Uses the model you choose**: any OpenAI-compatible endpoint (including a self-hosted one) or Anthropic.

It has a web UI (light and dark, 16 themes), a terminal client and an HTTP API.

![The start screen: hosts, connectors, runbooks and four checks to start with](docs/images/overview.png)

## How it works

```
you ── chat ──▶ agent loop ──▶ tools ─┬─ skill_view            load a runbook
                  ▲                   ├─ kb_search / kb_read   SUSE documentation, indexed locally
                  │                   ├─ ssh_run               diagnostics on your hosts
                  │                   ├─ mcp_*                 Trento, Multi-Linux Manager, Prometheus, Loki
                  │                   └─ propose_remediation ──▶ plan ──▶ a person approves
                  │                                                             │
                  └──────────── result reported in chat ◀── run over SSH, verify, roll back on failure
```

One Python process (FastAPI) holds the agent and serves the UI. It needs PostgreSQL and nothing else: no message
broker and no workers. [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) has the details.

## Quick start

You need Python 3.11 or newer, Docker (or your own PostgreSQL server) and an LLM endpoint with tool calling.

```bash
git clone https://github.com/diyagharte2610/SysPilot-Agent.git
cd SysPilot-Agent
./run.sh db          # once: starts PostgreSQL in Docker and writes its address to .env
./run.sh             # installs dependencies, indexes the SUSE documentation, starts the engine
./syspilot open      # prints a sign-in link for the first account
```

The engine listens on `http://127.0.0.1:8010`. A guided setup then asks for:

1. **A model**: your own API key, or a local endpoint.
2. **A host**: a machine the engine may log in to over SSH.
3. **Connectors**: the addresses of your Trento, Multi-Linux Manager, Prometheus and Loki MCP servers. These
   servers are not part of this repository.

Every step can be skipped and changed later under **Settings**. To use your own PostgreSQL, set
`ENGINE_DATABASE_URL` in `.env` instead of running `./run.sh db`; the role must own the database and must not be a
superuser.

See [Getting started](docs/getting-started.md) for first questions to try.

## Deploy for a team

One container image holds the engine and the UI. Run exactly one instance, on a machine in your administration
network that is not reachable from the internet.

**Docker Compose** (TLS proxy, engine, PostgreSQL):

```bash
cd deploy/docker
./setup.sh syspilot.example.internal
docker compose up -d --build
docker compose exec engine syspilot open --no-browser
```

**Kubernetes** (1.25 or newer), after pushing the image to your registry:

```bash
docker build -t registry.example.internal/syspilot-engine:0.1.0 .
docker push registry.example.internal/syspilot-engine:0.1.0
helm install syspilot deploy/helm/syspilot -n syspilot --create-namespace \
  --set image.repository=registry.example.internal/syspilot-engine --set image.tag=0.1.0 \
  --set ingress.enabled=true --set ingress.host=syspilot.example.internal
```

[Deployment](docs/deployment.md) covers certificates, network rules, an external database, backup and upgrade.

## Safety

- **The agent's own commands** must pass a read-only allowlist. See the warning above: the allowlist has gaps.
- **Changes** are proposed as a plan. The engine sets the risk level from the commands, refuses catastrophic ones
  such as `mkfs`, and runs nothing from the plan until a person approves it.
- **Execution** goes host by host and stops at the first failure. A failed step rolls that host back.
- **Permissions** are checked in the backend on every request and tool call. What a model writes is never read as
  a decision about access.
- **Secrets** are encrypted at rest, never returned by the API or shown to the model, and masked in command output.

What remains yours:

- **Command output from your hosts goes to the model you configure.** Use an endpoint you are allowed to send it to.
- **Protect the engine and its `data/` folder.** It holds credentials for your fleet, and `data/secret.key`
  decrypts them.
- **Use TLS** as soon as others can reach the engine.
- **Read the commands before you approve a plan.**

[Security](docs/security.md) describes the protections and their limits.

## Terminal client

```bash
./syspilot                       # interactive chat, with approvals
./syspilot chat -m "which hosts need a reboot?"
./syspilot hosts list
./syspilot --help                # every command
```

## Documentation

| Guide | For |
|---|---|
| [Features](docs/features.md) | What the product does and what it leaves out |
| [Getting started](docs/getting-started.md) | First run and first question |
| [Deployment](docs/deployment.md) | Docker Compose, Kubernetes, database, TLS, backup, upgrade |
| [Configuration](docs/configuration.md) | Every setting and file |
| [User guide](docs/user-guide.md) | Chat, approvals, reports, scheduled tasks, terminal client |
| [Administration](docs/administration.md) | Accounts, roles, hosts, connectors, models, skills, audit log |
| [Security](docs/security.md) | What the agent may do and what remains your job |
| [API](docs/api.md) | The HTTP API |
| [Architecture](docs/ARCHITECTURE.md) | Components, agent loop, approval workflow |
| [Troubleshooting](docs/troubleshooting.md) | Symptoms, causes and fixes |

## Development

| Command | What it does |
|---|---|
| `./run.sh test` | Backend tests (needs the database from `./run.sh db`) |
| `cd frontend && npm ci && npm test && npm run typecheck` | UI tests and type check |
| `./run.sh ui` | Rebuild the UI into `frontend/dist/` |
| `./run.sh ingest` | Rebuild the documentation index |

The built UI in `frontend/dist/` is committed, so running the engine needs no Node. After changing
`frontend/src/`, rebuild it with Node 24 and commit the result.

```
backend/engine/    the server: agent loop, tools, policy, approvals, accounts, API, CLI
backend/skills/    built-in runbooks (sap/, linux/, reports/)
backend/tests/     backend tests
frontend/          the web UI (React, TypeScript, Vite)
deploy/            Docker Compose stack and Helm chart
docs/              the guides
```
