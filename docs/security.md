# Security

KernelAgent holds credentials for your fleet and lets a language model choose commands. This page explains what
keeps that safe, and what remains your job. The code behind each point is described in
[Architecture](ARCHITECTURE.md).

> **Pre-production.** The read-only check on the agent's own SSH commands has known gaps: some commands that change
> a system can get past it and run without approval. Do not treat it as a security boundary yet. Connect test
> systems, or use an SSH login without root or sudo.

## The principle

**A model's output is never an authorisation.** What the agent may do is decided by KernelAgent, from fixed rules
about commands and from the role profile of the chat. The model proposes; KernelAgent checks; you approve every
change.

## What the agent can do on its own

| Action | Allowed without you? |
|---|---|
| Load a runbook, search the documentation, search past incidents | Yes |
| Read a page of official documentation from the web (`docs_fetch`) | Yes, only https pages on documentation.suse.com, www.suse.com/support/kb, /security/cve and /support/update, and the Uyuni docs. No other site, no private address, redirects only within that list, at most 20 MB. The page is treated as untrusted data. `KERNELAGENT_DOCS_FETCH=false` turns it off |
| Query a connector with a read-only tool | Yes |
| Call a Multi-Linux Manager API method that reads (get, list, lookup, …) | Yes |
| Run a command on a host that the policy classifies as read-only | Yes |
| Save a note, an incident record, a report or a learned skill in KernelAgent | Yes |
| Show a form to connect a host | Yes. You fill it in; the model never sees what is entered |
| Run any other command on a host | **No.** Only as a step of an approved plan |
| Call a Multi-Linux Manager API method that changes something, or an MCP tool you allowed for changes | **No.** Only as a step of an approved action plan |
| Run an Ansible playbook for real | **No.** Only after a test-mode run of the same playbook in the same chat finished without a failed system, and only as an approved plan that shows the playbook |
| Call a Multi-Linux Manager method about sign-in or credentials | **Never** |
| Approve, reject or roll back a plan | **No.** Only you |

A role profile can only narrow this list (below). A scheduled run, where nobody is watching, also cannot show a
login form or save notes and skills.

## Role profiles are enforced, not requested

The tool limits of a role profile are applied by KernelAgent on every tool call:

- A tool the profile denies is **not offered to the model** for that chat, and a call to it anyway is **refused**
  before any handler runs and written to the audit log as `tool.refused`.
- `read_only: true` denies `propose_remediation` and `request_host_access`: the role cannot submit a plan or ask
  for a new login, whatever the model writes.
- `deny_tools` denies further tools by exact name or shell-style pattern, connector tools (`mcp_<server>_<tool>`)
  included.
- A profile can only take tools away. No profile grants a tool, bypasses the read-only policy for `ssh_run`, or
  approves a plan.

The role's instructions also go into the system prompt, but nothing depends on the model following them.

## How changes are kept safe

**1. Read-only by allowlist.** `ssh_run` accepts a command only if every part of it is on an allowlist of
read-only invocations, such as `crm_mon -1`, `zypper lp`, `hdbnsutil -sr_state`, `systemctl status`, or a single
`SELECT` through `hdbsql`. Redirections to files, command substitution, subshells, unknown binaries, and reads of
secret material (`/etc/shadow`, private keys, cluster auth keys, HANA key stores) are refused. Unknown means no.

**2. Changes go through a plan.** A plan names the hosts and, for each step, the command, a rollback command, a
verification and the files to back up. KernelAgent computes a minimum risk level from the commands, so the model
cannot label a reboot "low". It flags steps without a rollback and refuses catastrophic commands outright
(`rm -rf /`, `mkfs`, `dd` to a device, erasing the cluster configuration).

**3. You decide.** The plan is shown with every command. A high-risk plan needs an explicit acknowledgement of the
risk, in the UI, in the terminal, and in the API (`acknowledge_risk`). `kernelagent approvals approve --yes` is
refused for one. Pending plans expire after 24 hours.

**4. Careful execution.** Hosts are processed one at a time; the first failure stops the rollout. Per host:
pre-check, optional snapper pre-snapshot, backup of declared files, each step, its verification, post-snapshot.

**5. Rollback.** Automatic for a host whose step fails, and available afterwards. Steps are undone newest first:
backed-up files are restored, the rollback command runs, and `snapper undochange` reverts package and file
changes when the plan took snapshots.

## Checks on where the agent looks

Models, small ones in particular, confuse machines with similar names and present guesses as findings. KernelAgent
enforces these rules itself, using what your connectors report and no built-in names:

| Rule | What KernelAgent does |
|---|---|
| The machine that was asked about | When your message names a machine that is not connected, a command on other machines is refused unless your message names them too or asks about the others |
| No plan for a look-alike | A plan about a machine that is not connected, written for a different machine, is refused |
| Addresses from the source | The address in a "connect this host" form comes from the systems management connector, not from the model. A name with another machine's address is refused |
| Logs before a login | No login form for a machine whose logs a connector holds until the chat has queried them |
| Rejected plans | A plan you rejected is recalled as rejected, never as a confirmed cause |
| Reports | Compared with a ledger of what was done in the chat; unverified links are removed; the ledger is printed under the report |
| Totals | Counts in metric answers come from KernelAgent, not from the model counting rows |

## Protection overview

| Concern | What KernelAgent does |
|---|---|
| Access | One local token, created on first start in `~/.kernelagent/api_token` (mode 0600), compared in constant time. Every API route except `/api/health` requires it. Wrong tokens are rate-limited per address |
| Network exposure | Listens on `127.0.0.1` by default; prints a warning at start when it listens on any other address |
| DNS rebinding | While it listens on this machine only, a request addressed to any host name other than `127.0.0.1`, `localhost`, `::1`, the `KERNELAGENT_PUBLIC_URL` host or `KERNELAGENT_ALLOWED_HOSTS` is refused, so a web page cannot point its own domain at KernelAgent |
| The token in the browser | Passed once in the address fragment (`#token=`), which is never sent to a server, then kept in the browser's local storage and sent as an `Authorization` header. No cookies. `Referrer-Policy: no-referrer` |
| Cross-site requests | A changing request whose `Origin` is another site is refused; a strict Content-Security-Policy; no CORS; pages cannot be framed; `Cross-Origin-Opener-Policy` and `Cross-Origin-Resource-Policy: same-origin`; API answers are `Cache-Control: no-store` |
| SQL injection | Parameters only, never values in SQL text |
| Outgoing requests (SSRF) | Addresses you enter are checked when saved and again when connecting; cloud metadata, link-local addresses and KernelAgent's own port are never reachable. Private addresses are allowed, since that is where an on-premises fleet lives |
| Prompt injection | Tool output is marked as data and stripped of invisible characters. If it appears to address the model, nothing can be written to memory for the rest of the turn, and a plan from that turn carries a warning |
| Secrets | Encrypted at rest (Fernet, key in `secret.key`), never returned by the API or shown to the model, masked in command output and in reports |
| Files | The data folder is created readable for your user only; `secret.key` and `api_token` are written with mode 0600 |
| Server install | The systemd service runs as its own `kernelagent` user with no capabilities and `NoNewPrivileges`; the system is read-only to it apart from `/var/lib/kernelagent` (mode 0700), and it can't see home folders, devices or other processes. `sudo kernelagent …` runs as that user, never as root. See [Deploy on a Linux server](deploy-linux.md) |
| SSH | Host keys pinned on first contact; a changed key is refused until you clear it. A refused login is not repeated for a minute, so a wrong password does not lock the account |
| Reports | Markdown only. Images and HTML in a report are not fetched or rendered |
| Audit | Configuration changes, agent runs, commands, refused tool calls and decisions, hash-chained and append-only |
| Load | Requests limited per minute and in size |
| Wrong answers (hallucinations) | The system prompt requires evidence for every statement about a system, "not checked" instead of a guess, and a stated level of certainty. After every answer KernelAgent checks the CVE numbers, links and IP addresses in it against the chat's tool results, documents and your messages; anything it cannot find is shown under the answer as **Check this answer**, and the model reads the same notice in its next turn. Reports are checked against what was actually run before they are saved, and links no tool returned are removed |
| Model output in the UI | Rendered as Markdown without raw HTML; `javascript:` and other unsafe links are dropped |
| Supply chain | Weekly dependency scans (`pip-audit`, `npm audit`) and Dependabot updates in CI; release binaries have SHA-256 files and signed build provenance (`gh attestation verify FILE --repo diyagharte2610/KernelAgent`) |

## What remains yours

- **Keep it on `127.0.0.1`.** KernelAgent serves plain HTTP. If you make it reachable from other machines
  (`--host`), put a reverse proxy with TLS in front of it, restrict who can reach it, and treat everyone who can
  reach the token as having full control.
- **Protect the machine and the data folder.** KernelAgent holds credentials for your fleet, often root.
  `secret.key` decrypts every stored secret. Keep backups of `~/.kernelagent` as carefully as the folder itself.
  To change the key, set `KERNELAGENT_SECRET_KEY=new,old`.
- **Treat the local token like a root password.** The `kernelagent open` link carries it. To replace it, run
  `kernelagent token rotate` and restart.
- **Give KernelAgent's logins only what they need.** Prefer KernelAgent's key with a dedicated user and
  passwordless sudo for the commands you accept, where root is not required.
- **Choose the model endpoint deliberately.** Command output and query results from your hosts are sent to it.
  Secrets are masked on a best-effort basis; do not rely on masking alone.
- **Read the commands before approving.** Detection of injected instructions and masking of secrets are best
  effort. The approval step is the control that matters.
- **Allow connector tools with care.** Tools you add under "Also allow" run without approval in every role that
  does not deny them.
- **Review what KernelAgent learned, and the profiles you install.** Learned skills, notes and incident records
  steer later answers; a profile's instructions go into the system prompt.
- **Copy the audit log elsewhere if you need tamper resistance.** The hash chain shows that an entry was altered
  or removed. It does not stop somebody who can write `state.db` from rewriting all of it.
- **Do not run it on SAP hosts or cluster nodes**, and keep it off the internet.

## Known limits

- The read-only allowlist has known gaps (see the note at the top). It is also conservative: a harmless command it
  does not know is refused; add it under `policy.extra_readonly_commands` in the inventory file if you accept it.
- KernelAgent has one user. Anyone with the token, or with read access to `~/.kernelagent`, has full control.
- It runs as one process; there is no high availability.
- The checks on reports, machine names and cited references reduce wrong conclusions; they do not make a weak
  model reliable. Prose ("the service is healthy") cannot be checked mechanically: look at the evidence the answer
  quotes, and treat an answer without evidence as a guess.

## Reporting a problem

Report a suspected vulnerability privately through GitHub:
[Security → Report a vulnerability](https://github.com/diyagharte2610/KernelAgent/security/advisories/new), with the
steps to reproduce it and your KernelAgent version (`kernelagent --version`). Do not open a public issue, and do
not include real credentials or host data. See `SECURITY.md` in the repository.
