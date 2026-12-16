<div align="center">

<img src="frontend/public/logo.png" alt="KernelAgent" width="96">

# KernelAgent

**An open-source AI SRE for Linux and SAP fleets. Give it a role, point it at your hosts, and ask in plain English.**

[![CI](https://github.com/diyagharte2610/KernelAgent/actions/workflows/ci.yml/badge.svg)](https://github.com/diyagharte2610/KernelAgent/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/diyagharte2610/KernelAgent?include_prereleases&sort=semver)](https://github.com/diyagharte2610/KernelAgent/releases)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue.svg)](LICENSE)
![Platforms](https://img.shields.io/badge/platforms-Linux%20%7C%20macOS%20%7C%20Windows-informational)
[![Stars](https://img.shields.io/github/stars/diyagharte2610/KernelAgent?style=social)](https://github.com/diyagharte2610/KernelAgent/stargazers)

[Install](#install) · [Linux server](#on-a-linux-server-sles-sap-mlm) · [Role profiles](#role-profiles) · [Quick start](#quick-start) · [Safety](#safety) · [Docs](#documentation) · [Contributing](CONTRIBUTING.md)

<a href="docs/media/kernelagent-demo.mp4">
  <img src="docs/media/kernelagent-demo.gif" alt="KernelAgent demo: asking about a cluster, getting evidence, approving a fix" width="760">
</a>

<sub>Click the animation for the full video with sound.</sub>

</div>

---

KernelAgent is a single binary that runs on your laptop or an admin box. It reads live state from your monitoring
over **MCP**, runs **read-only SSH diagnostics** on your hosts, looks things up in the **official SUSE
documentation**, and writes **root-cause reports**. When something needs fixing, it **proposes a plan** with backups,
snapshots and rollback, and nothing runs until you approve it.

Bring any model: **OpenAI, Anthropic, OpenRouter, Ollama**, or any OpenAI-compatible endpoint with tool calling.
Your data stays in one SQLite file in `~/.kernelagent`. There's no account, no server to deploy and no telemetry.

## Why KernelAgent

- 🎭 **Role profiles.** Give the agent a job: *RCA Investigator*, *Cluster Doctor*, *Patch Manager* and more, or
  write your own in Markdown. The role changes what the agent is told, which runbooks it loads first, and which tools
  it may use.
- 🔍 **Real evidence.** Answers come from your Prometheus, Loki, Trento and SUSE Multi-Linux Manager, and from
  commands it runs on your hosts. Each command it ran is quoted in the answer.
- 🛡️ **Changes need your approval.** The agent can't change a server by itself. It proposes a step-by-step plan
  with verification and automatic rollback, and waits for you to click **Approve**.
- 🧪 **Hallucination checks.** Every CVE number, link and IP address in an answer is checked against what tools
  actually returned. Anything unsupported is flagged under the answer, and the model has to answer "not checked"
  instead of guessing.
- 📚 **19 built-in runbooks.** SLES patching, kernel live patching, CVE triage, Pacemaker clusters, HANA system
  replication, ENSA2, saptune and more. It also learns new runbooks from incidents it resolves.
- 📄 **RCA reports.** Timeline, quoted evidence, root cause and prevention, downloadable as Markdown or PDF.
- ⏰ **Scheduled checks.** A morning fleet health report or a nightly capacity forecast, each run under a role
  profile, with results sent to email or Microsoft Teams.
- 🖥️ **Web UI, terminal client and HTTP API**, all in one binary for Linux, macOS and Windows.

![The start screen: setup steps, connectors, runbooks, the documentation index and first questions](docs/images/overview.png)

## Install

Download the binary for your platform from the
[latest release](https://github.com/diyagharte2610/KernelAgent/releases/latest). It includes the web UI, the
runbooks and the role profiles, and doesn't need Python or Node.

| Platform | File |
|---|---|
| SLES 15 SP5+, SLES 16, openSUSE (RPM with a systemd service) | `kernelagent-<version>-0.x86_64.rpm`, `…aarch64.rpm` |
| Linux x86_64 | `kernelagent-<version>-linux-x86_64.tar.gz` |
| Linux arm64 | `kernelagent-<version>-linux-arm64.tar.gz` |
| macOS Apple silicon | `kernelagent-<version>-macos-arm64.tar.gz` |
| macOS Intel | `kernelagent-<version>-macos-x86_64.tar.gz` |
| Windows x86_64 | `kernelagent-<version>-windows-x86_64.zip` |

**Linux** (the archive holds the program folder and an install script)

```bash
tar -xzf kernelagent-*-linux-x86_64.tar.gz
./kernelagent-*/kernelagent --version             # run it in place, or install it as a service:
sudo ./kernelagent-*/install.sh
```

**macOS**

```bash
tar -xzf kernelagent-*-macos-arm64.tar.gz          # or macos-x86_64
sudo mv kernelagent-*/kernelagent /usr/local/bin/
kernelagent --version
```

On macOS, the first time, allow the unsigned binary with `xattr -d com.apple.quarantine /usr/local/bin/kernelagent`.

**Windows (PowerShell)**

```powershell
Expand-Archive kernelagent-*-windows-x86_64.zip -DestinationPath $HOME\kernelagent
& "$HOME\kernelagent\kernelagent-*\kernelagent.exe" --version
```

Every release asset has a `.sha256` file next to it so you can check the download.

### On a Linux server (SLES, SAP, MLM)

SAP HANA, Pacemaker clusters and SUSE Multi-Linux Manager run on Linux, and KernelAgent runs next to them as a
systemd service on one admin host. It reaches your machines over SSH, and nothing is installed on them.

```bash
# SLES 15 SP5 and newer, SLES 16, SLES for SAP Applications, openSUSE
sudo zypper install --allow-unsigned-rpm ./kernelagent-*.rpm
sudo systemctl enable --now kernelagent
sudo kernelagent open --no-browser            # the link to the web UI, with the access token

# from your laptop
ssh -L 8010:127.0.0.1:8010 admin-host
```

On Debian, Ubuntu, RHEL and other distributions with glibc 2.31 or newer, the install script does the same:

```bash
curl -fsSL https://raw.githubusercontent.com/diyagharte2610/KernelAgent/main/packaging/linux/install.sh | sudo sh
```

The service runs as its own `kernelagent` user in a hardened systemd sandbox, with settings in
`/etc/kernelagent/kernelagent.env` and data in `/var/lib/kernelagent`. See
[Deploy on a Linux server](docs/deploy-linux.md) for HTTPS, upgrades, Multi-Linux Manager channels and a zypper
repository.

**From source** (Python 3.11 or newer):

```bash
git clone https://github.com/diyagharte2610/KernelAgent.git
cd KernelAgent
./run.sh            # creates a virtualenv, installs dependencies, starts KernelAgent
```

## Quick start

```bash
kernelagent serve
```

This opens the web UI at `http://127.0.0.1:8010`. The link contains a local access token, which is created once and
stored in `~/.kernelagent/api_token`. A short setup asks for three things, and you can skip any of them:

1. **A model.** Your API key, or a local endpoint such as Ollama.
2. **A host.** A machine KernelAgent may log in to over SSH.
3. **Connectors.** Your Trento, Multi-Linux Manager, Prometheus or Loki MCP servers. These servers are not part of
   this repository.

Then pick a role and ask:

```bash
kernelagent chat -p rca-investigator -m "Why did the HANA cluster fail over last night? Write the RCA."
```

## Role profiles

A **profile** is a role you give the agent. It's one Markdown file: YAML settings at the top and instructions below.
When a chat runs under a profile, the agent:

- **works in that role.** The instructions become part of its system prompt.
- **loads the right runbooks first**, for example the RCA report and cluster triage runbooks.
- **is limited to that role's tools.** `read_only: true` means it can't propose changes, and `deny_tools` blocks any
  tool by name or glob. KernelAgent enforces both on every tool call, so a model can't argue its way past them.

![Settings, Role profiles: each built-in role with its runbooks, its access and a button to start a chat](docs/images/profiles.png)

These profiles come built in:

| Profile | What it does | Changes |
|---|---|---|
| `rca-investigator` | Finds the root cause of an incident on a cluster, host or service, and writes the RCA report | read-only |
| `cluster-doctor` | Checks Pacemaker and HANA system replication end to end, and says whether a takeover would work right now | read-only |
| `security-auditor` | Finds exposed CVEs, risky configuration and missing hardening, and reports them by severity | read-only |
| `capacity-planner` | Forecasts when CPU, memory or disk runs out, and what to do about it | read-only |
| `patch-manager` | Patching, live patching and CVE fixes, host by host, with snapshots and rollback | proposes, you approve |
| `oncall-sre` | First responder: fast triage, then a safe fix for you to approve | proposes, you approve |

Choose a profile under **Act as** when you start a chat in the web UI, or from the terminal:

![The Act as menu: each role with what it does and whether it may propose changes](docs/images/act-as.png)


```bash
kernelagent profiles list
kernelagent chat -p cluster-doctor
# inside a chat:  /profiles   /profile security-auditor   /profile none
```

### Write your own

```bash
kernelagent profiles new k8s-rca          # writes k8s-rca.md from a template
$EDITOR k8s-rca.md
kernelagent profiles add k8s-rca.md       # installs it into ~/.kernelagent/profiles/
```

```markdown
---
name: k8s-rca
title: Kubernetes RCA
description: Root cause of failing pods and nodes, written up as a report.
read_only: true
skills: [rca-report, service-triage]
deny_tools: [ssh_run]          # e.g. only trust metrics and logs for this role
starters:
  - Why is the payments deployment crash-looping?
---
You investigate Kubernetes incidents. Start from the events and the logs of the failing pods,
then the node. Separate symptom from cause, and always finish with an RCA report.
```

You can also create and edit profiles in the web UI under **Settings → Profiles**. A file in
`~/.kernelagent/profiles/` with the same name as a built-in profile replaces the built-in one. Scheduled tasks can
run under a profile too, for example a nightly `capacity-planner` report.

## How it works

```
you ── chat (+ role profile) ──▶ agent loop ──▶ tools ─┬─ skill_view            load a runbook
                                    ▲                   ├─ kb_search / kb_read   SUSE docs, indexed locally
                                    │                   ├─ ssh_run               read-only diagnostics
                                    │                   ├─ mcp_*                 Trento, MLM, Prometheus, Loki
                                    │                   └─ propose_remediation ──▶ plan ──▶ you approve
                                    │                                                          │
                                    └──────────── result in chat ◀── run over SSH, verify, roll back on failure
```

KernelAgent is one Python process (FastAPI) that runs the agent and serves the UI. It keeps its state in SQLite (WAL
mode, with FTS5 for incident and documentation search) under `~/.kernelagent`. It doesn't need a database server,
a message broker or workers. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Safety

> [!WARNING]
> **Pre-production.** The read-only check on the agent's own SSH commands has known gaps: some commands that change
> a system can get past it and run without approval. Don't treat it as a security boundary yet. Connect test
> systems, or use an SSH login without root or sudo.

- **The agent's own commands** must pass a read-only allowlist, which has the gaps described above.
- **Changes** are proposed as a plan. KernelAgent sets the risk level from the commands, refuses catastrophic ones
  such as `mkfs`, and runs nothing until you approve.
- **Execution** goes host by host and stops at the first failure. A failed step rolls that host back.
- **Role profiles** are enforced in code on every tool call, not just written into the prompt.
- **Hallucination checks.** The agent must show evidence for what it says about a system and write "not checked"
  instead of guessing. After every answer, KernelAgent checks each CVE number, link and IP address against what
  tools actually returned, and flags anything it can't find under the answer as **Check this answer**.
- **API hardening.** Local bearer token (constant-time check, rate-limited, `kernelagent token rotate`),
  same-origin and Host-header checks against CSRF and DNS rebinding, strict CSP, no CORS, `no-store` caching,
  request size limits and SSRF checks on every address it connects to.
- **Secrets** are encrypted at rest, never shown to the model, and masked in command output.
- **The audit log** is hash-chained, so you can check that no entry was changed afterwards.
- **Supply chain.** CI scans dependencies weekly, and release binaries come with SHA-256 checksums and signed build
  provenance (`gh attestation verify <file> --repo diyagharte2610/KernelAgent`).

**What KernelAgent doesn't protect for you:**

- **Command output goes to the model you configure.** Use a model you're allowed to send that output to.
- **`~/.kernelagent` holds the credentials for your fleet.** Keep it private.
- **KernelAgent listens on 127.0.0.1 by default.** If you expose it to a network, put TLS in front of it.

See [docs/security.md](docs/security.md) for details. To report a vulnerability, see [SECURITY.md](SECURITY.md).

## Terminal client

```bash
kernelagent                                   # interactive chat, with approvals
kernelagent chat -p oncall-sre -m "which hosts need a reboot?"
kernelagent hosts add node1 10.0.0.11 --user root
kernelagent mcp add prometheus http://prom-mcp:8000/mcp
kernelagent skills list
kernelagent --help                            # every command
```

## Documentation

| Guide | For |
|---|---|
| [Features](docs/features.md) | What KernelAgent does and what it doesn't |
| [Getting started](docs/getting-started.md) | First run and first question |
| [Deploy on a Linux server](docs/deploy-linux.md) | The RPM, the systemd service, HTTPS, upgrades, Multi-Linux Manager |
| [User guide](docs/user-guide.md) | Chat, role profiles, approvals, reports, scheduled tasks |
| [Configuration](docs/configuration.md) | Every setting and file |
| [Administration](docs/administration.md) | Hosts, connectors, models, skills, profiles, audit log |
| [Security](docs/security.md) | What the agent may do and what remains your job |
| [API](docs/api.md) | The HTTP API |
| [Architecture](docs/ARCHITECTURE.md) | Components, agent loop, approval workflow |
| [Troubleshooting](docs/troubleshooting.md) | Symptoms, causes and fixes |

## Development

| Command | What it does |
|---|---|
| `./run.sh` | Start KernelAgent from source |
| `./run.sh test` | Backend tests |
| `cd frontend && npm ci && npm test && npm run typecheck` | UI tests and type check |
| `./run.sh ui` | Rebuild the UI into `frontend/dist/` |
| `./run.sh binary` | Build the standalone binary with PyInstaller |
| `docker run --rm -v "$PWD:/src" -w /src -e VERSION=v0.1.0 registry.suse.com/bci/bci-base:15.5 packaging/linux/build.sh` | Build the Linux archive and the RPM, as a release does |

```
backend/kernelagent/   the server: agent loop, tools, policy, approvals, profiles, API, CLI
backend/profiles/      built-in role profiles
backend/skills/        built-in runbooks (sap/, linux/, reports/)
backend/tests/         backend tests
frontend/              the web UI (React, TypeScript, Vite); the built UI in frontend/dist/ is committed
packaging/             PyInstaller spec; linux/ systemd unit, install script, build; rpm/ the RPM spec
marketing-video/       the demo video (Remotion)
```

To release, push a tag such as `v0.1.0`. [The release workflow](.github/workflows/release.yml) builds the binaries for
all five platforms and the RPMs, and attaches them to a GitHub release.

## Contributing

Contributions are welcome: new runbooks, new role profiles, connectors, fixes and docs. Read
[CONTRIBUTING.md](CONTRIBUTING.md) first. If KernelAgent saves you a night of on-call work, ⭐ **star the repo**. It
helps other SREs find it.

## License

[Apache License 2.0](LICENSE)
