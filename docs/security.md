# Security

The engine holds credentials for your fleet and lets a language model choose commands. This page explains what
keeps that safe, and what remains your job. The code behind each point is described in
[Architecture](ARCHITECTURE.md).

## The principle

**A model's output is never an authorisation.** What the agent may do is decided in the backend, from the role of
the person it works for and from fixed rules about commands. The model proposes; the engine checks; a person
approves every change.

## What the agent can do on its own

| Action | Allowed without a person? |
|---|---|
| Load a runbook, search the documentation, search past incidents | Yes |
| Query a connector with a read-only tool | Yes |
| Run a command on a host that the policy classifies as read-only | Yes |
| Save a note, an incident record, a report or a learned skill on the engine | Yes, within the person's role |
| Show a form to connect a host | Yes. The person fills it in; the model never sees what is entered |
| Run any other command on a host | **No.** Only as a step of an approved plan |
| Approve, reject or roll back a plan | **No.** People only |

## How changes are kept safe

**1. Read-only by allowlist.** `ssh_run` accepts a command only if every part of it is on an allowlist of
read-only invocations, such as `crm_mon -1`, `zypper lp`, `hdbnsutil -sr_state`, `systemctl status`, or a single
`SELECT` through `hdbsql`. Redirections to files, command substitution, subshells, unknown binaries, and reads of
secret material (`/etc/shadow`, private keys, cluster auth keys, HANA key stores) are refused. Unknown means no.

**2. Changes go through a plan.** A plan names the hosts and, for each step, the command, a rollback command, a
verification and the files to back up. The engine computes a minimum risk level from the commands, so the model
cannot label a reboot "low". It flags steps without a rollback and refuses catastrophic commands outright
(`rm -rf /`, `mkfs`, `dd` to a device, erasing the cluster configuration).

**3. A person decides.** The plan is shown with every command. High-risk plans need an admin and an explicit
acknowledgement. Pending plans expire after 24 hours.

**4. Careful execution.** Hosts are processed one at a time; the first failure stops the rollout. Per host:
pre-check, optional snapper pre-snapshot, backup of declared files, each step, its verification, post-snapshot.

**5. Rollback.** Automatic for a host whose step fails, and available afterwards. Steps are undone newest first:
backed-up files are restored, the rollback command runs, and `snapper undochange` reverts package and file
changes when the plan took snapshots.

## Checks on where the agent looks

Models, small ones in particular, confuse machines with similar names and present guesses as findings. The engine
enforces these rules itself, using what your connectors report and no built-in names:

| Rule | What the engine does |
|---|---|
| The machine that was asked about | When your message names a machine that is not connected, a command on other machines is refused unless your message names them too or asks about the others |
| No plan for a look-alike | A plan about a machine that is not connected, written for a different machine, is refused |
| Addresses from the source | The address in a "connect this host" form comes from the systems management connector, not from the model. A name with another machine's address is refused |
| Logs before a login | No login form for a machine whose logs a connector holds until the chat has queried them |
| Rejected plans | A plan somebody rejected is recalled as rejected, never as a confirmed cause |
| Reports | Compared with a ledger of what was done in the chat; unverified links are removed; the ledger is printed under the report |
| Totals | Counts in metric answers come from the engine, not from the model counting rows |

## Protection overview

| Concern | What the engine does |
|---|---|
| Authorisation | Roles checked in the backend for every request and tool call |
| Tenant isolation | Every query is bound to one organisation, and PostgreSQL row level security refuses rows of another one, even for the engine's own database role |
| Passwords | scrypt, at least 10 characters, common ones refused; sign-in attempts limited per address and per account |
| Sessions | 15-minute access tokens kept in memory; rotating refresh tokens in an HttpOnly, SameSite=Strict cookie, with reuse detection; revocation takes effect at the next request |
| Account changes | A new email address has to be confirmed; sensitive changes ask for the password again; recovery links work once, for 30 minutes |
| Cross-site requests | SameSite=Strict cookie used by two routes only, Origin check, no CORS origins unless listed, a strict Content-Security-Policy |
| SQL injection | Parameters only, never values in SQL text |
| Outgoing requests (SSRF) | Addresses people enter are checked when saved and again when connecting; cloud metadata, link-local addresses and the engine's own ports are never reachable; an organisation from open sign-up cannot reach private addresses |
| Prompt injection | Tool output is marked as data and stripped of invisible characters. If it appears to address the model, nothing can be written to memory for the rest of the turn, and a plan from that turn carries a warning |
| Secrets | Encrypted at rest (Fernet), never returned by the API or shown to the model, masked in command output and in reports |
| SSH | Host keys pinned on first contact; a changed key is refused until an admin clears it. A refused login is not repeated for a minute, so a wrong password does not lock the account |
| Reports | Markdown only. Images and HTML in a report are not fetched or rendered |
| Audit | Sign-ins, configuration changes, agent runs, commands and decisions, hash-chained and append-only |
| Load | Requests limited per caller (300 a minute by default) and in size |
| Container | Unprivileged user, read-only file system, all capabilities dropped; the database has no route out |

## What remains yours

- **Use TLS when the engine is reachable by others.** It binds to `127.0.0.1` by default and warns when it serves
  plain HTTP beyond that. See [Deployment](deployment.md).
- **Protect the machine and the data folder.** The engine holds credentials for your fleet, often root.
  `secret.key` decrypts every stored secret. Back it up together with the database but store the copies apart.
  To change the key, set `ENGINE_SECRET_KEY=new,old`.
- **Treat the engine token like a root password.** To replace it, delete `data/api_token` and restart.
- **Give the engine's logins only what they need.** Prefer the engine key with a dedicated user and passwordless
  sudo for the commands you accept, where root is not required.
- **Choose the model endpoint deliberately.** Command output and query results from your hosts are sent to it.
  Secrets are masked on a best-effort basis; do not rely on masking alone.
- **Read the commands before approving.** Detection of injected instructions and masking of secrets are best
  effort. The approval step is the control that matters.
- **Allow connector tools with care.** Tools you add under "Also allow" run without approval.
- **Review what the engine learned.** Learned skills, notes and incident records steer later answers.
- **Send the audit log elsewhere if you need tamper resistance.** The hash chain shows that an entry was altered
  or removed. It does not stop somebody with full control of the database from rewriting all of it.
- **Keep it off the internet** and off SAP hosts and cluster nodes.

## Known limits

- The engine runs as one process; there is no high availability.
- Sign-on is by password or Google. There is no SAML, no other OIDC provider and no second factor for passwords.
- The read-only allowlist is conservative. A harmless command it does not know is refused; add it under
  `policy.extra_readonly_commands` in the inventory file if you accept it.
- The engine's checks on reports and machine names reduce wrong conclusions; they do not make a weak model
  reliable.

## Reporting a problem

Report a suspected vulnerability to the people who run your installation and to the maintainers of this
repository, privately, with the steps to reproduce it. Do not include real credentials or host data.
