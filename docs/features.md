# Features

SysPilot Engine is one agent behind one chat. It reads on its own and changes nothing without a person's
approval. This page lists what it does; the [user guide](user-guide.md) shows how to use each part.

## At a glance

| Area | What you get |
|---|---|
| Chat | Questions about hosts, clusters, SAP systems, patches and CVEs, answered from live data, with the commands and queries shown |
| Connectors | Trento, SUSE Multi-Linux Manager, Prometheus and Loki through MCP, plus any MCP server you add |
| Hosts | Read-only diagnostics over SSH on machines you connect |
| Changes | Plans with rollback and verification per step, approved by a person, executed host by host |
| Root cause analysis | A written report with timeline, evidence and remediation, as Markdown and PDF |
| Runbooks | 19 built-in skills for SAP and Linux; add your own |
| Documentation | The official SUSE guides, indexed locally and cited by section |
| Scheduled tasks | Health reports, compliance checks and analyses on a schedule, sent by mail or to Microsoft Teams |
| Memory | Incident records of past work, recalled in later chats; curated notes about your environment |
| Teams | Accounts, four roles, separate organisations, a hash-chained audit log |
| Interfaces | Web UI, terminal client and HTTP API, all with the same rules |

## Asking questions

- **Integrations first.** For anything fleet-wide (health, patch and reboot status, cluster and SAP state, metrics,
  logs) the agent asks the connectors. One query answers for many machines and logs in to none.
- **SSH for depth.** For detail no connector holds (a configuration file, a journal, a live cluster state) it runs
  read-only commands on the hosts you connected, several hosts at a time.
- **It finds out what your monitoring holds.** The engine asks the metrics and logs connectors for their labels,
  machines and metric families and tells the agent. No machine or label name is built into the product.
- **Logs before a login.** The agent does not ask you to connect a machine before it has read the logs a connector
  holds about it.
- **The machine you asked about.** When you name a machine that is not connected, the engine refuses checks on a
  different machine in its place, and a plan that would change a different machine.
- **Charts.** A metrics result is drawn in the chat: values over time as lines, one value per host as bars, with a
  table of the same figures. The numbers come from the monitoring system, never from the model.
- **Streaming answers** with a live status line, follow-up suggestions, and the ability to edit a message or ask
  for an answer again.

## Changing things safely

- The agent runs a command on its own only if the engine's policy classifies it as read-only. Unknown means no.
- Everything else goes into a **plan**: hosts, steps, and per step a command, a rollback command, a verification
  and the files to back up. The engine sets a minimum risk level from the commands themselves.
- A person approves in the **Approvals** panel. High-risk plans need an admin and an explicit acknowledgement.
  Pending plans expire after 24 hours.
- Execution goes one host at a time and stops at the first failure. A failed host is rolled back automatically;
  a finished plan can be rolled back with a button.

Details: [Security](security.md).

## Root cause analysis with a report

Ask for an RCA and the agent follows the built-in `rca-report` skill:

1. It builds a timeline from the logs and metrics connectors.
2. It searches past incidents, reads the runbook for the component and the indexed documentation.
3. It checks on the machine where it has a login.
4. It saves a report. The chat shows a card with **Markdown** and **PDF** downloads.
5. The report ends with a recommended remediation. If you ask for it, the agent submits it as a plan for approval.

The engine checks every report against what was done in the chat. A report that skipped the documentation or the
runbook, calls a cause confirmed without a check on the machine, or cites a link no tool returned is sent back
once. Links that are still unverified are removed. Under each report the engine adds its own line: which
connectors were queried, whether the documentation was searched, which runbooks were read, and which machines a
command ran on.

## Skills

| SAP | Linux fleet | Reports |
|---|---|---|
| `sap-landscape-discovery` | `sles-patching` | `rca-report` |
| `hana-system-replication` | `kernel-live-patching` | |
| `hana-database-health` | `cve-triage` | |
| `hana-cluster-maintenance` | `service-triage` | |
| `pacemaker-cluster-triage` | `disk-space-triage` | |
| `sap-ensa2-cluster` | `performance-triage` | |
| `saptune-tuning` | `mlm-client-management` | |
| `trento-checks` | `multi-linux-patching` (RHEL-compatible, Ubuntu) | |
| | `snapper-rollback` | |
| | `supportconfig-collection` | |

You can write your own skills, customise a built-in one, and let the agent write skills from finished work. A
skill written by the agent may only contain read-only diagnostic commands and cannot replace a built-in skill.

## Knowledge base

About 4,800 sections of official SUSE documentation, indexed locally with full-text search: SLES 15 SP7, SLE High
Availability, SLES for SAP and saptune, Trento, the SUSE Best Practices for SAP HANA system replication and
S/4HANA ENSA2, SUSE Multi-Linux Manager 5.1 and SUSE Multi-Linux Support for RHEL 9. No embedding model and no
network access are needed at query time. Every result carries the URL of its section.

## Scheduled tasks

Give the agent a role, a task and a time: once, daily, on weekdays, weekly, monthly or a cron expression, in a
time zone you choose. Templates cover root cause analysis, fleet health, capacity, patch and CVE compliance, and
SAP HANA backup and replication. A run is a chat of its own; its result can be mailed or posted to Microsoft
Teams. A scheduled run can propose a plan but can never approve one.

## Memory and learning

- **Incident memory.** Every plan that is applied, fails, is rolled back or is rejected becomes an incident
  record. Related records are recalled automatically in later chats. A rejected plan is recalled as rejected, not
  as a finding.
- **Notes.** Two short, visible sets: facts about your environment (shared by the organisation) and how you want
  to be worked with (personal).
- **Background review.** After finished work, one extra model call may complete the incident record, write a
  skill or save a note. It cannot run commands.
- **Long chats** are compacted with a summary when the model's context fills up; you still see the whole chat.

## Models

Bring your own: any OpenAI-compatible endpoint (OpenAI, OpenRouter, Ollama, vLLM, LiteLLM, SUSE AI, Mistral) or
Anthropic. The model must support tool calling. A reserve provider takes over when the default has an outage.

## Teams and governance

- Accounts with a password or Google sign-in; invitations; four roles (Viewer, Operator, Admin, Owner).
- Separate organisations that share nothing, enforced in the API and by PostgreSQL row level security.
- An append-only, hash-chained audit log of sign-ins, configuration changes, agent runs, commands and decisions.
- Secrets encrypted at rest and never shown to the model.

## Interfaces

- **Web UI** with 16 colour themes in dark and light, a collapsible sidebar, charts and report cards.
- **Terminal client** `./syspilot` for chat, approvals, skills, hosts, models and setup.
- **HTTP API** used by both. See [API](api.md).

## Not included, on purpose

Dashboards, alert routing, SAML or OIDC sign-on other than Google, multi-factor sign-in with a password, and
high availability of the engine itself (it runs as exactly one process).
