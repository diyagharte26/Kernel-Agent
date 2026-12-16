# User guide

This page is about working with the agent: asking questions, giving it a role, reading its answers, approving
changes. Setting up models, hosts, connectors and your own profiles is in [Administration](administration.md).

## The screen

| Part | What it is for |
|---|---|
| Sidebar | New chat, your chats by day, and the pages below. Collapse it with the button next to the logo |
| Chat | Your messages, the agent's tool calls and answers. The header shows the chat's role and the model |
| Approvals | Plans waiting for a decision, and past ones |
| Scheduled tasks | Tasks the agent runs on its own at a set time |
| Role profiles | The roles the agent can take on, and yours |
| Connectors | The state of the MCP servers the agent can query |
| Skills | The runbooks the agent can load |
| Incident memory | What KernelAgent remembers of past work |
| Settings | You and appearance, connections, knowledge, retention, mail and the audit log |

## Role profiles

A role profile makes the agent a specialist for one job. It brings its own instructions, loads the runbooks for
that job before it starts, and may be limited to reading. KernelAgent enforces those limits on every tool call: a
read-only role cannot propose a change even if the model tries.

| Role | Use it to | Read-only |
|---|---|---|
| RCA Investigator (`rca-investigator`) | Find the root cause of an incident and get a written RCA report | Yes |
| Cluster Doctor (`cluster-doctor`) | Check Pacemaker clusters and HANA system replication, and whether a takeover would work | Yes |
| Security Auditor (`security-auditor`) | Find CVE exposure and risky configuration, ranked by severity | Yes |
| Capacity Planner (`capacity-planner`) | See what is growing and when it runs out | Yes |
| Patch Manager (`patch-manager`) | Plan and carry out patching and CVE fixes, one host at a time | No: proposes plans for approval |
| On-call SRE (`oncall-sre`) | Triage an alert or outage fast and get a safe fix proposed | No: proposes plans for approval |

Profiles you or others wrote appear next to these; **Role profiles** in the sidebar lists them all with their
runbooks and limits.

### Giving a chat a role

- **New chat:** pick a role on the start screen. Its starter questions appear; pick one or write your own. **No
  role** starts a chat without one.
- **During a chat:** the role button in the chat header changes the role, or removes it. The change counts from
  your next message; it cannot be changed while the agent is answering.
- **In the terminal:** `kernelagent chat -p rca-investigator`, or `/profile NAME` in a running chat (`/profile
  none` removes it). `/profiles` lists them.
- **Scheduled tasks** have a role of their own (below).

When a read-only role reaches a point where a change is needed, the agent says so and gives the fix as a
recommendation in its answer or report. To act on it, switch the chat to a role that may propose changes, or to no
role, and ask for the plan.

## Asking

Write what you want to know in plain words and name the machine, cluster or system it is about.

- "Which SUSE hosts have failed services?"
- "Show me memory usage of the HANA nodes over the last six hours."
- "Check the cluster logs of *host* for fencing in the last day."
- "Is system replication in sync on *SID*?"
- "Which hosts are affected by CVE-2024-…?"

While the agent works, a status line shows what it is doing. Each tool call appears as a row you can open to see
the exact query or command and its result. Answers arrive as they are written.

### Where the agent looks

1. **Connectors first.** For fleet-wide questions and for logs and metrics, the agent queries your monitoring and
   management systems. No login is needed for that.
2. **Hosts for depth.** For detail no connector holds, it runs read-only commands over SSH on connected hosts.
3. **Documentation and runbooks** when it needs to interpret or recommend.

If the agent needs a machine that is not connected, a form appears in the chat to connect it. What you enter goes
to KernelAgent; the model never sees it. The agent first tells you what the logs and metrics already show. It does
not investigate a different machine in place of the one you named. To include others, say so: "compare it with
*other host*". A read-only role does not show this form; connect the machine under **Settings → Hosts** instead.

### Working with answers

| You want to | Do this |
|---|---|
| Stop a running answer | Press **Stop**. What was written so far is kept |
| Change a question | Edit your message. The chat is cut back to it and answered again |
| Get another answer | **Ask again** under the answer |
| Copy | Copy buttons on messages, answers and code blocks |
| Continue a thought | Pick one of the three suggested follow-up questions |
| Find a chat | Search appears above the list once you have more than five chats |
| Rename or delete a chat | The pencil and the bin in the list, or double-click the title |

### Charts

A metrics result is drawn under its tool call: values over time as lines, one value per host as bars. Point at
the chart, or use the arrow keys, to read every series at one moment. Switch to **Table** for the figures. The
chart is still there when you open the chat again.

## Changing something

Ask for the change: "Restart chronyd on *host*", "Apply the pending security patches on the test nodes". Use a role
that may propose changes (Patch Manager, On-call SRE, a profile of yours) or no role.

The agent cannot change anything on its own. It prepares a **plan** and the chat shows a plan card.

1. Open the plan in the chat or under **Approvals**.
2. Read every step: the command, its rollback, its verification, and the files that are backed up first. Check
   the hosts and the risk level. Steps without a rollback are flagged.
3. **Approve** or **Reject**. A high-risk plan needs a tick that you accept the risk.
4. KernelAgent runs the plan one host at a time and stops at the first failure. The result appears in the chat.

| Situation | What happens |
|---|---|
| A step fails | That host is rolled back automatically; the remaining hosts are not touched |
| You want to undo a finished plan | **Roll back** on the plan |
| Nobody decides | The plan expires after 24 hours, because the diagnosis goes stale |
| The plan is for a machine that is not connected | The agent asks you to connect it first |

Read the commands before approving. The approval is the control that matters.

## Root cause analysis with a report

Start a chat as **RCA Investigator** and describe the problem, or ask in any chat: "Do an RCA for *what happened*
on *host* and give me the report."

The agent gathers evidence from logs, metrics, past incidents, the runbook for the component and the
documentation, and on the machine where it has a login. Then a report card appears in the chat with two buttons:
**Markdown** and **PDF**.

A report contains a summary, impact, timeline, evidence, root cause with a confidence, what was ruled out, a
recommended remediation, open points and references.

How to read it:

- **Confidence.** "Confirmed" means a command on the machine or a quoted log line shows the cause itself.
  "Probable" means the evidence fits but one check is missing. "Not determined" is a valid result.
- **The last line** is written by KernelAgent, not by the agent. It says which connectors were queried, whether
  the documentation was searched, which runbooks were read, which machines a command ran on, and which machines
  had no login. Use it to judge how much the report rests on.
- **Open points** list what a login or a further check would add.

The RCA Investigator is read-only, so its report recommends rather than proposes. To act on it, switch the chat to
a role that may propose changes (or to no role) and answer "prepare the remediation". The fix becomes a plan and
goes through approval like any other change.

The quality of the conclusion depends on the model you use. Treat the report as a well-organised draft and check
its evidence.

## Scheduled tasks

Under **Scheduled tasks**, create a task with:

- a **role profile** and the **task** for the agent, optionally with extra instructions on top of the role.
  Templates fill these in: root cause analysis, fleet health report, capacity review, patch and CVE compliance,
  SAP HANA backup and replication;
- a **time**: once at a date, or every hour, every day, Monday to Friday, on chosen weekdays, every month, or a
  cron expression, in a time zone;
- optionally **where to send the result**: a mail or Microsoft Teams channel. Under **When to send**, choose
  **Every time** or **Only with findings**.

Each run is a chat of its own, in the task's role, that you can open and continue. A run may propose a plan, which
then waits for you; it cannot approve one, ask for a login or save notes and skills. If the task's role profile was
removed, the run is refused until you choose another. **Run now** starts a task at once.

## Skills

**Skills** lists the runbooks. Open one to read what the agent will check and how it would fix things. You can
ask the agent to follow one by name: "use the disk-space-triage skill on *host*". Role profiles load the runbooks
they list on their own. To add or customise skills, see [Administration](administration.md#skills).

## Memory

- **Incident memory** lists past work with its outcome. When your message resembles a past incident, the record
  is added to the conversation, marked as a record of the past.
- **Notes** (Settings → Notes) hold facts about your environment and how you want to be worked with. Ask the agent
  to remember something, or edit the notes yourself. A note saved during a chat counts from the next chat.

## You and appearance

**Settings → You and appearance**: your name, your time zone (filled in when you schedule a task), and the theme:
light, dark or following the device. These are stored with KernelAgent, so every browser you open it in shows the
same.

## In the terminal

`kernelagent` is a client of the same API with the same rules. If no server is running, it starts one inside the
command for as long as the command runs.

```text
$ kernelagent chat -p oncall-sre
KernelAgent · 6 hosts · 19 skills · type /help
Role On-call SRE
First responder for alerts and outages - triages fast, finds what is broken, and proposes a safe fix you approve.
  try: An alert fired on web1. What is going on?
  try: Which services are failed across the fleet?
  try: node2 is slow. Find out why and fix it.

› which hosts need a reboot?
```

| Command | What it does |
|---|---|
| `kernelagent` or `kernelagent chat` | Interactive chat. A proposed plan is shown with every command and you are asked to approve it |
| `kernelagent chat -p NAME` | Chat in a role profile |
| `kernelagent chat -m "…"` | One message, print the answer, exit. A proposed plan is left waiting |
| `kernelagent chat -s ID` | Continue a chat by its id |
| `kernelagent status` | What KernelAgent is connected to |
| `kernelagent profiles [list\|show\|new\|add\|remove]` | Role profiles |
| `kernelagent approvals [list\|show\|approve\|reject\|rollback]` | Plans. `approve --yes` is refused for a high-risk plan |
| `kernelagent skills [list\|show\|new\|add\|remove]` | Runbooks |
| `kernelagent incidents [query]` | What KernelAgent remembers |
| `kernelagent open` | Print the link to the web UI |
| `kernelagent token rotate` | Replace the local token; old links stop working after a restart |

In the chat, `/help` lists the slash commands:

| Slash command | What it does |
|---|---|
| `/new` | Start a new chat |
| `/sessions`, `/resume N` | List chats; continue one |
| `/profiles` | List the role profiles |
| `/profile NAME` | Give this chat a role; `/profile none` removes it; `/profile` alone shows the current one |
| `/approvals`, `/approve ID`, `/reject ID [reason]`, `/rollback ID` | Plans |
| `/skills` | Runbooks |
| `/status` | What KernelAgent is connected to |
| `/quit` | Leave (Ctrl+D works too). Ctrl+C stops the running answer |

To talk to a KernelAgent on another port or machine, set `KERNELAGENT_URL` and `KERNELAGENT_TOKEN`.

## Good to know

- Command output from your hosts is sent to the model you configured.
- The agent can be wrong. It shows its queries and commands so that you can check what an answer rests on.
- Totals in answers about metrics come from KernelAgent's count of the result, not from the model counting rows.
