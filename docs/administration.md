# Administration

This page covers setting KernelAgent up for your fleet and keeping it in shape: the local token, models, hosts,
connectors, role profiles, skills, notifications, retention, backup and the audit log. Everything here is under
**Settings** in the web UI unless stated otherwise; most of it is also available in the terminal client and the
[API](api.md).

KernelAgent has one user: whoever holds the local token. There are no accounts or permissions for people. What
limits the agent is the read-only policy for its own commands, the approval every change waits for, and the role
profile a chat runs in.

## The local token

The token in `~/.kernelagent/api_token` is created on first start. It opens the web UI and the API, and the
terminal client reads it from that file.

- A link to the web UI with the token: `kernelagent open` (`--no-browser` only prints it).
- To replace the token: stop KernelAgent, delete `~/.kernelagent/api_token`, start again. Open the new link in
  every browser you use.
- To set it yourself instead: `KERNELAGENT_API_TOKEN` (see [Configuration](configuration.md)).

## Model providers

**Settings → Model providers**, or `kernelagent model list|add|test|default|remove`.

| API type | Works with | Base URL example |
|---|---|---|
| OpenAI-compatible | OpenAI, OpenRouter, Ollama, vLLM, LiteLLM, SUSE AI, Mistral, any gateway that speaks `/chat/completions` | `http://localhost:11434/v1` |
| Anthropic | Claude models through the Messages API | `https://api.anthropic.com` |

- The model must support **tool calling**. **Save and test** sends a one-line prompt and shows the reply.
- `kernelagent model add` takes a preset (`anthropic`, `openai`, `ollama`, `other`) and reads the key from
  `--api-key-env VAR` or a hidden prompt, never from the command line.
- One provider is the **default** and answers all chats. Others can be marked as a **reserve**: when the default
  has an outage, hits a limit or refuses its key, the next one takes over for that turn and the chat says so.
- Set a provider's **context size** if it is not the assumed 110,000 tokens; long chats are compacted against it.
- The API key is stored encrypted and never returned.

**Choosing a model.** The agent's judgement is the model's. A small model mixes up similar machine names and
states guesses as findings more often; KernelAgent catches some of this (it refuses checks on the wrong machine
and reviews reports), but not all. Use the most capable model you are allowed to send your data to.

**Data.** Command output and query results from your fleet are sent to the model you configure. For sensitive
landscapes that usually means a self-hosted endpoint.

## Hosts

**Settings → Hosts**, or `kernelagent hosts list|add|test|remove|key`.

| Login method | What you provide |
|---|---|
| KernelAgent key (recommended) | Nothing secret. KernelAgent has its own ed25519 key pair. Settings (or `kernelagent hosts key`) shows a one-line command that adds the public key to `authorized_keys`; run it on the host as the login user. To revoke access, delete that line |
| Password | The login password, stored encrypted |
| Private key | An unencrypted OpenSSH or PEM key pasted into the form, stored encrypted |
| Key file | A path on the machine KernelAgent runs on |
| SSH agent | Nothing; your SSH agent or default keys are used |

- **Save and test** logs in and shows the host name, kernel and operating system.
- A non-root login can run commands through passwordless sudo (**Run commands through sudo**, `--become`).
- **Tags** group hosts (`tag:prod`). The agent addresses hosts only by the names you give them.
- **Host keys** are pinned on first contact in `~/.kernelagent/known_hosts`. A changed key is refused until you
  clear it with **Forget host key** on the host.
- A host can also be connected from a chat: when the agent needs a machine it has no login for, it shows a form.
  The address in that form comes from your systems management connector when it knows the machine.

You do not have to add every machine. Fleet-wide questions are answered from the connectors.

## Connectors

**Settings → Connectors**, or `kernelagent mcp list|add|remove|refresh`.

Connectors are MCP servers. **Trento**, **SUSE Multi-Linux Manager** (`mlm`), **Prometheus** and **Loki** are always
listed and need only an address. **Add a connector** adds any other server that speaks MCP over Streamable HTTP: a
name, the URL and, if needed, a bearer token.

**Which tools the agent gets.** KernelAgent lists each server's tools and gives the agent the ones that read.

| A tool is given to the agent when | Example |
|---|---|
| The server marks it read-only | Most list and get tools |
| It is a query on a metrics or logs connector | A Prometheus or Loki query tool |
| Its name is a query (`list_…`, `get_…`, `find_…`, `summarize_…`, `check_…`) and the server does not mark it as a change | `summarize_fleet_updates` |
| You named it under "Also allow" (`--allow`) and it is not recognisably a change | A tool-name pattern of your choice |

A tool that **changes something** (the server marks it so, or its name says `schedule`, `cancel`, `reboot`, `add`,
`remove`, `sync`, …) is never called by the agent directly. If you name it under "Also allow", the agent can put it
into an **action plan**, and it runs only after you approve that plan. Otherwise it is shown as **withheld**.
"Never allow" withholds a tool in any case. A role profile can take connector tools away again for its chats
(`deny_tools`), and a read-only role cannot propose action plans at all.

Some MCP servers, the Uyuni one among them, ask the client to confirm a change themselves (MCP elicitation).
KernelAgent does not offer that: the change has already been approved by you in KernelAgent before it is called.

**Descriptions matter.** Give each connector a description: it is what the agent reads to decide which one to
ask, and how KernelAgent recognises a metrics or logs connector.

**What KernelAgent finds out by itself.** For metrics and logs connectors it asks which labels, machines and
metric families they hold and tells the agent, refreshed every ten minutes. You do not configure label names.

**State.** At the start of every turn KernelAgent checks which connectors answer. One that was down is tried again
after 20 seconds. **Reconnect all** connects again and re-reads the tool lists.

Changing a connector's address means entering its secret again, so a stored token is never sent to a new place.

### Multi-Linux Manager API

**Settings → Connectors → Multi-Linux Manager API**: the `https://` address, a user and a password. This is separate
from the `mlm` MCP connector and reaches everything Multi-Linux Manager's API offers: systems, patches, software
channels and their sync, content lifecycle projects, snapshots, configuration channels, Ansible control nodes and
playbooks, scheduled actions. Create a user of its own for KernelAgent with only the roles it needs; a read-only
user is enough for questions.

- The agent looks methods up in the server's own description of its API (`api.getApiCallList`) and never guesses
  a method or a parameter.
- Methods that read (`get…`, `list…`, `lookup…`, `find…`, …) it calls directly. Every other method only goes into an
  action plan for your approval. Methods about sign-in or credentials are never called.
- An approved plan runs step by step. When a step schedules actions in Multi-Linux Manager, KernelAgent follows them
  until every system reported back; a failed system fails the step and, with automatic rollback, the steps that ran
  are undone (for example `schedule.cancelActions` withdraws what has not run yet).
- **Ansible**: a playbook runs for real only after the same playbook on the same control node ran in test mode
  (Ansible check mode) in the same chat without a failed system. Both plans show the playbook's contents and the
  output per system.
- The password is stored encrypted and never returned. It is sent only to the address it was entered for: changing
  the address asks for it again. For a private CA, paste its certificate; turning off certificate checks is possible
  but not advised.

## Role profiles

**Settings → Role profiles**, or `kernelagent profiles list|show|new|add|remove`.

A role profile is one Markdown file: YAML frontmatter between `---` lines, then the role's instructions. The six
built-in profiles ship with KernelAgent; yours live in `~/.kernelagent/profiles/NAME.md`. A profile of yours with
the same `name` as a built-in one is used instead of it.

```markdown
---
name: k8s-rca
title: Kubernetes RCA
description: Finds the root cause of failing pods and nodes and writes the RCA report.
icon: search
read_only: true
skills: [rca-report, service-triage, performance-triage]
deny_tools: ["mcp_mlm_*"]
starters:
  - Why did the payments pods restart last night?
---
You are the incident investigator for the Kubernetes nodes of this fleet. ...

## What you deliver
- ...

## How you work
1. ...
```

| Field | Required | Meaning |
|---|---|---|
| `name` | Yes | Lowercase letters, digits and dashes, 2 to 63 characters, starting with a letter or digit. The file is stored as `NAME.md` |
| `description` | Yes | What the role does, at least 10 characters. Shown in the UI and given to the agent |
| `title` | No | The display name. Default: the name in title case |
| `read_only` | No | `true`: the role investigates and reports only. `propose_remediation` and `request_host_access` are taken away. Default `false` |
| `skills` | No | Runbooks loaded, in this order, before the agent starts. Names that do not exist are skipped and reported |
| `deny_tools` | No | Further tools to take away: exact names or shell-style patterns (`*`, `?`, `[…]`), case-sensitive. Built-in tools by name (`ssh_run`, `report_save`, …), connector tools as `mcp_<server>_<tool>` |
| `starters` | No | Up to six first questions, offered on the start screen and in the terminal |
| `icon` | No | An icon name for the UI, such as `search`, `activity`, `shield`, `package`, `gauge`, `siren`, `stethoscope`, `server`, `database` |

The body below the frontmatter is the role's instructions, at least 20 characters. It becomes part of the system
prompt. Say who the agent is in this role, what it delivers, and how it works. The whole file is limited to 16,000
characters.

**Writing one.**

- In the web UI: **New profile** starts from the template; **Customise** on a built-in one starts from its text;
  **Load a file** reads one from disk. The editor checks the file as you type and shows a preview with any
  runbooks that do not exist. **Save profile** stores it in `~/.kernelagent/profiles/`.
- In a terminal: `kernelagent profiles new k8s-rca` writes `k8s-rca.md` from the template (`-o DIR` for another
  folder). Edit it, then `kernelagent profiles add k8s-rca.md` installs it, replacing yours of the same name.
- As a file: put `NAME.md` into `~/.kernelagent/profiles/` and restart KernelAgent. A file that is not valid is
  skipped; the error is shown on the Role profiles page and returned by `GET /api/profiles`.

**Removing one.** **Delete** in the UI or `kernelagent profiles remove NAME` removes your file. If it replaced a
built-in profile, the built-in one is used again. Built-in profiles cannot be removed; customise one to change it.

**What a profile cannot do.** It can only take tools away, never add any. A profile that is not read-only still
cannot change a machine without your approval, and the read-only policy for `ssh_run` applies in every role.
Chats and scheduled tasks name their profile; a chat whose profile was deleted continues without a role, and a
scheduled task whose profile was deleted is refused until you choose another.

## Skills

**Settings → Skills**, or `kernelagent skills list|show|new|add|remove`.

- **New skill.** Start from the template or load a `SKILL.md` file, press **Check**, then save.
- **Customise** a built-in skill: your copy is used instead of the original. Delete the copy to go back.
- **Files.** Put a folder with a `SKILL.md` into `~/.kernelagent/skills/` and restart.
- **Learned skills** were written by the agent after finished work, in `~/.kernelagent/skills-learned/`. They are
  marked "learned" and can be deleted.

A skill is YAML frontmatter plus Markdown with the sections **Diagnose**, **Interpret**, **Remediation
patterns**, **Never** and **Documentation**, limited to 24,000 characters. **Check** tells you which commands in
`## Diagnose` the read-only policy would refuse. That is advice: the skill is saved, but the agent cannot run those
commands on its own and proposes them as plan steps instead.

## Notifications

**Settings → Notifications.** Channels deliver the results of scheduled tasks: email addresses (needs the mail
server below) or a Microsoft Teams webhook. A channel can also announce every plan that waits for approval. Each
channel has a test button.

**Mail server.** **Settings → General → Mail server**: host, port, security (STARTTLS, TLS or none), user, sender
and password, with a test message. Links in notifications start with `KERNELAGENT_PUBLIC_URL`, or with the address
KernelAgent listens on.

## Knowledge and memory

- **Notes** (Settings → Notes): facts about your environment (up to 3,000 characters) and how you want to be worked
  with (up to 1,500). When the notes are full the agent has to merge or remove entries; nothing is dropped silently.
- **Incident memory**: browse and delete records. Delete a record when it would mislead later chats.
- **Documentation** (Settings → Documentation): what is indexed. `kernelagent ingest` rebuilds it.

Review what appears under Skills and Incident memory from time to time: it steers later answers.

## Retention

**Settings → General → How long data is kept.**

| Setting | Default | Meaning |
|---|---|---|
| Tool output | 30 days | After this, old tool output in chats is cut to a few lines |
| Chats | kept | Days after which chats are deleted; 0 keeps them until you delete them |
| Audit log | 365 days | Entries older than this are deleted |

The last 50 runs of each scheduled task are kept.

## Audit log

**Settings → Audit log.** Configuration changes, agent runs, every command the agent ran, refused tool calls, role
changes of a chat, and every decision on a plan. Entries are append-only and hash-chained; **Verify the log**
recomputes the chain and reports an altered or removed entry.

The chain shows tampering. It does not stop somebody who can write `~/.kernelagent/state.db` from rewriting all of
it; copy the log elsewhere if you need that.

## Backup and restore

Everything KernelAgent keeps is in the data folder, `~/.kernelagent` (see
[Configuration](configuration.md#the-data-folder)). To back it up, stop KernelAgent and copy the folder. With
KernelAgent running, copy the database with `sqlite3 ~/.kernelagent/state.db ".backup state-copy.db"` and the other
files as they are.

Keep `secret.key` with the database: without it, the stored passwords, keys and tokens cannot be decrypted. Store
backups as carefully as the folder itself; they hold the credentials for your fleet. `kb.sqlite` need not be backed
up; `kernelagent ingest` rebuilds it.

To restore, stop KernelAgent, put the folder back, and start again.

## Upgrading

Replace the binary with the one from the new release, or `git pull` in a source checkout, and restart. The
database is migrated on start. Back up the data folder first.

## Routine work

| When | Do |
|---|---|
| Daily | Check **Approvals** if you use scheduled tasks that propose plans |
| Weekly | Look at failed scheduled runs and at connectors shown as down |
| Monthly | Review learned skills, incident memory and your role profiles; verify the audit chain |
| Before an upgrade | Back up the data folder |
| When a host is retired | Remove it under **Settings → Hosts** and remove KernelAgent's key from its `authorized_keys` |
