# Features

KernelAgent is one agent behind one chat, running on your own machine. It reads on its own and changes nothing
without your approval. A role profile gives it a job and limits what it may do. This page lists what it does; the
[user guide](user-guide.md) shows how to use each part.

## At a glance

| Area | What you get |
|---|---|
| Chat | Questions about hosts, clusters, SAP systems, patches and CVEs, answered from live data, with the commands and queries shown |
| Role profiles | Six built-in roles (RCA investigator, cluster doctor, security auditor, capacity planner, patch manager, on-call SRE) and your own; their tool limits are enforced by KernelAgent |
| Connectors | Trento, SUSE Multi-Linux Manager, Prometheus and Loki through MCP, plus any MCP server you add |
| Hosts | Read-only diagnostics over SSH on machines you connect |
| Changes | Plans with rollback and verification per step, approved by you, executed host by host |
| Multi-Linux Manager actions | Through Multi-Linux Manager's own API (address, user, password): channel sync, patches, reboots, snapshots, content lifecycle, Ansible playbooks (test mode first), and MCP tools you allow for changes; each as an action plan you approve, followed until every system reported back |
| Root cause analysis | A written report with timeline, evidence and remediation, as Markdown and PDF |
| Runbooks | 20 built-in skills for SAP and Linux; add your own |
| Documentation | The official SUSE guides, indexed locally and cited by section; pages it does not hold (support articles, CVE pages, patch announcements, other versions, the Uyuni API reference) read live from an allowlist of SUSE and Uyuni sites |
| Scheduled tasks | Health reports, compliance checks and analyses on a schedule, in a role, sent by mail or to Microsoft Teams |
| Memory | Incident records of past work, recalled in later chats; curated notes about your environment and about you |
| Audit | A hash-chained log of configuration changes, agent runs, commands and decisions |
| Interfaces | Web UI, terminal client and HTTP API, all with the same rules |
| Install | RPM, install script or container image for Linux; state in one SQLite file |

## Asking questions

- **Integrations first.** For anything fleet-wide (health, patch and reboot status, cluster and SAP state, metrics,
  logs) the agent asks the connectors. One query answers for many machines and logs in to none.
- **SSH for depth.** For detail no connector holds (a configuration file, a journal, a live cluster state) it runs
  read-only commands on the hosts you connected, several hosts at a time.
- **It finds out what your monitoring holds.** KernelAgent asks the metrics and logs connectors for their labels,
  machines and metric families and tells the agent. No machine or label name is built into the product.
- **Logs before a login.** The agent does not ask you to connect a machine before it has read the logs a connector
  holds about it.
- **The machine you asked about.** When you name a machine that is not connected, KernelAgent refuses checks on a
  different machine in its place, and a plan that would change a different machine.
- **Charts.** A metrics result is drawn in the chat: values over time as lines, one value per host as bars, with a
  table of the same figures. The numbers come from the monitoring system, never from the model.
- **Streaming answers** with a live status line, follow-up suggestions, and the ability to edit a message or ask
  for an answer again.

## Role profiles

A role profile is a Markdown file with YAML frontmatter, like a skill. Give a chat or a scheduled task a role and,
for the whole conversation:

- the role's **instructions** become part of the agent's system prompt: who it is, what it delivers, how it works;
- the **runbooks** it names are loaded before the agent starts;
- its **tool limits are enforced by KernelAgent on every tool call**, not left to the model. A `read_only` role
  cannot propose a change or ask for a new login, and `deny_tools` takes away further tools, MCP tools included,
  by name or `*` pattern;
- its **starter questions** are offered on the start screen and in the terminal.

| Built-in role | Does | May propose changes |
|---|---|---|
| `rca-investigator` | Finds the root cause of an incident and writes the RCA report | No |
| `cluster-doctor` | Checks Pacemaker clusters and SAP HANA system replication end to end | No |
| `security-auditor` | Audits CVE exposure, risky configuration and missing hardening | No |
| `capacity-planner` | Reviews resource growth and forecasts when it runs out | No |
| `patch-manager` | Plans and carries out patching, live patching and CVE fixes, host by host | Yes, for approval |
| `oncall-sre` | Triages alerts and outages and proposes a safe fix | Yes, for approval |

Write your own in the web UI or as a file in `~/.kernelagent/profiles/`. A profile of yours with the name of a
built-in one replaces it. See [Administration](administration.md#role-profiles).

## Changing things safely

- The agent runs a command on its own only if KernelAgent's policy classifies it as read-only. Unknown means no.
- Everything else goes into a **plan**: hosts, steps, and per step a command, a rollback command, a verification
  and the files to back up. KernelAgent sets a minimum risk level from the commands themselves.
- You approve in the **Approvals** panel. A high-risk plan needs an explicit acknowledgement of the risk. Pending
  plans expire after 24 hours.
- Execution goes one host at a time and stops at the first failure. A failed host is rolled back automatically;
  a finished plan can be rolled back with a button.

Details: [Security](security.md).

## Root cause analysis with a report

Ask for an RCA (the `rca-investigator` role is made for it) and the agent follows the built-in `rca-report` skill:

1. It builds a timeline from the logs and metrics connectors.
2. It searches past incidents, reads the runbook for the component and the indexed documentation.
3. It checks on the machine where it has a login.
4. It saves a report. The chat shows a card with **Markdown** and **PDF** downloads.
5. The report ends with a recommended remediation. If you ask for it, and the role allows changes, the agent
   submits it as a plan for approval.

KernelAgent checks every report against what was done in the chat. A report that skipped the documentation or the
runbook, calls a cause confirmed without a check on the machine, or cites a link no tool returned is sent back
once. Links that are still unverified are removed. Under each report KernelAgent adds its own line: which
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

Give the agent a role profile, a task and a time: once, every hour, every day, Monday to Friday, on chosen
weekdays, every month or a cron expression, in a time zone you choose. Templates cover root cause analysis, fleet
health, capacity, patch and CVE compliance, and SAP HANA backup and replication, each with a matching role. A run is
a chat of its own; its result can be mailed or posted to Microsoft Teams. A scheduled run can propose a plan but can
never approve one.

## Memory and learning

- **Incident memory.** Every plan that is applied, fails, is rolled back or is rejected becomes an incident
  record. Related records are recalled automatically in later chats. A rejected plan is recalled as rejected, not
  as a finding.
- **Notes.** Two short, visible sets: facts about your environment, and how you want to be worked with.
- **Background review.** After finished work, one extra model call may complete the incident record, write a
  skill or save a note. It cannot run commands.
- **Long chats** are compacted with a summary when the model's context fills up; you still see the whole chat.

## Models

Bring your own: any OpenAI-compatible endpoint (OpenAI, OpenRouter, Ollama, vLLM, LiteLLM, SUSE AI, Mistral) or
Anthropic. The model must support tool calling. A reserve provider takes over when the default has an outage.

## Interfaces

- **Web UI** with colour themes in dark and light, a collapsible sidebar, charts, report cards and a role picker.
- **Terminal client** `kernelagent` for chat (with role profiles), approvals, profiles, skills, hosts, models and
  setup.
- **HTTP API** used by both, with the local token. See [API](api.md).

## Not included, on purpose

KernelAgent is a single-user tool for your own machine. It has no accounts, roles for people or sign-in; whoever has
the local token uses it. It is not a hosted service, has no high availability (it runs as exactly one process), and
has no dashboards or alert routing.
