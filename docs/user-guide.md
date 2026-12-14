# User guide

This page is for people who work with the agent: asking questions, reading its answers, approving changes. What
you can do depends on your role; see [Administration](administration.md#roles).

## The screen

| Part | What it is for |
|---|---|
| Sidebar | New chat, your chats by day, and the pages below. Collapse it with the button next to the logo |
| Chat | Your messages, the agent's tool calls and answers |
| Approvals | Plans waiting for a decision, and past ones |
| Scheduled tasks | Tasks the agent runs on its own at a set time |
| Connectors | The state of the MCP servers the agent can query |
| Skills | The runbooks the agent can load |
| Incident memory | What the engine remembers of past work |
| Settings | Your account and, for admins, the organisation |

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
to the engine; the model never sees it. The agent first tells you what the logs and metrics already show. It does
not investigate a different machine in place of the one you named. To include others, say so: "compare it with
*other host*".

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

Ask for the change: "Restart chronyd on *host*", "Apply the pending security patches on the test nodes".

The agent cannot change anything on its own. It prepares a **plan** and the chat shows a plan card.

1. Open the plan in the chat or under **Approvals**.
2. Read every step: the command, its rollback, its verification, and the files that are backed up first. Check
   the hosts and the risk level. Steps without a rollback are flagged.
3. **Approve** or **Reject**. A high-risk plan needs an admin and a tick that you accept the risk.
4. The engine runs the plan one host at a time and stops at the first failure. The result appears in the chat.

| Situation | What happens |
|---|---|
| A step fails | That host is rolled back automatically; the remaining hosts are not touched |
| You want to undo a finished plan | **Roll back** on the plan |
| Nobody decides | The plan expires after 24 hours, because the diagnosis goes stale |
| The plan is for a machine that is not connected | The agent asks you to connect it first |

Read the commands before approving. The approval is the control that matters.

## Root cause analysis with a report

Ask: "Do an RCA for *what happened* on *host* and give me the report."

The agent gathers evidence from logs, metrics, past incidents, the runbook for the component and the
documentation, and on the machine where it has a login. Then a report card appears in the chat with two buttons:
**Markdown** and **PDF**.

A report contains a summary, impact, timeline, evidence, root cause with a confidence, what was ruled out, a
recommended remediation, open points and references.

How to read it:

- **Confidence.** "Confirmed" means a command on the machine or a quoted log line shows the cause itself.
  "Probable" means the evidence fits but one check is missing. "Not determined" is a valid result.
- **The last line** is written by the engine, not by the agent. It says which connectors were queried, whether
  the documentation was searched, which runbooks were read, which machines a command ran on, and which machines
  had no login. Use it to judge how much the report rests on.
- **Open points** list what a login or a further check would add.

To act on it, answer "yes, prepare the remediation". The fix becomes a plan and goes through approval like any
other change. The analysis itself never changes anything.

The quality of the conclusion depends on the model your organisation uses. Treat the report as a well-organised
draft and check its evidence.

## Scheduled tasks

Under **Scheduled tasks**, create a task with:

- a **role** and a **task** for the agent (templates: root cause analysis, fleet health report, capacity review,
  patch and CVE compliance, SAP HANA backup and replication);
- a **time**: once at a date, or daily, on weekdays, weekly, monthly, or a cron expression, in a time zone;
- optionally **where to send the result**: email addresses or a Microsoft Teams channel. Under **When to send**, choose every time or only
  with findings.

Each run is a chat of its own that you can open and continue. A run has the rights you have at that moment. It
may propose a plan, which then waits for a person. **Run now** starts a task at once.

## Skills

**Skills** lists the runbooks. Open one to read what the agent will check and how it would fix things. You can
ask the agent to follow one by name: "use the disk-space-triage skill on *host*". Admins can add and customise
skills; see [Administration](administration.md#skills).

## Memory

- **Incident memory** lists past work with its outcome. When your message resembles a past incident, the record
  is added to the conversation, marked as a record of the past.
- **Notes** (Settings → Notes) hold facts about your environment, shared by the organisation, and how you want to
  be worked with, used only in your own chats. Ask the agent to remember something, or edit the notes yourself.

## Your account

Under **Settings**:

| Section | What you can do |
|---|---|
| Security | Change your password and email address, link Google, see and sign out the browsers that are signed in |
| Notes | Edit your personal notes |
| Appearance | Pick a theme, dark or light, or follow the device |

## In the terminal

`./syspilot` is a client of the same API with the same rules.

```text
$ ./syspilot
SysPilot · 6 hosts · 19 skills · type /help

› which hosts need a reboot?
  ssh_run all $ zypper needs-rebooting done
  Two of six hosts need a reboot: app-03 and app-07.
```

| Command | What it does |
|---|---|
| `./syspilot` or `./syspilot chat` | Interactive chat. A proposed plan is shown with every command and you are asked to approve it |
| `./syspilot chat -m "…"` | One message, print the answer, exit. A proposed plan is left waiting |
| `./syspilot status` | What the engine is connected to |
| `./syspilot approvals [list\|show\|approve\|reject\|rollback]` | Plans. `approve --yes` is refused for a high-risk plan |
| `./syspilot skills list\|show` | Runbooks |
| `./syspilot incidents [query]` | What the engine remembers |
| `./syspilot open` | Print the sign-in link for the web UI |

In the chat, `/help` lists the slash commands: `/approvals`, `/approve ID`, `/reject ID`, `/rollback ID`,
`/skills`, `/sessions`, `/resume N`, `/status`.

To use an engine on another machine, set `SYSPILOT_URL` and `SYSPILOT_TOKEN`.

## Good to know

- Command output from your hosts is sent to the model your organisation configured.
- The agent can be wrong. It shows its queries and commands so that you can check what an answer rests on.
- Totals in answers about metrics come from the engine's count of the result, not from the model counting rows.
