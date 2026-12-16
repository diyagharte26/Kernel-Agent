# Configuration

KernelAgent needs no configuration to start. It is configured in two places:

- **Environment variables** for how the process runs: where it keeps its data, the address, limits. Listed on this
  page. All of them are optional.
- **The web UI (Settings)** for everything about your fleet: model providers, hosts, connectors, role profiles,
  skills, notifications, mail, retention. Stored in the data folder. See [Administration](administration.md).

Nothing about a particular site is built in: no host, address, URL or credential is in the code.

## Where environment variables come from

KernelAgent reads, in this order, and the first value found wins:

1. the real environment;
2. `.env` in the folder you start it from;
3. `/etc/kernelagent/kernelagent.env`: the settings of a server install (see
   [Deploy on a Linux server](deploy-linux.md)). A user who can't read it is not affected by it;
4. `~/.kernelagent/.env` (or `.env` in `KERNELAGENT_HOME`).

Each `.env` line is `NAME=value`; lines starting with `#` are ignored. The repository's `.env.example` lists the
common settings with their defaults. `KERNELAGENT_HOME` itself has to come from the environment, the `.env` in the
start folder or `/etc/kernelagent/kernelagent.env`, since it decides where the last one is.

On a server install, `/etc/kernelagent/kernelagent.env` sets `KERNELAGENT_HOME=/var/lib/kernelagent` for every user,
so `sudo kernelagent …` works with the service's data. Under `sudo`, the command runs as the owner of that folder,
the `kernelagent` user, so nothing in it ends up owned by root.

## Settings

### Data and files

| Variable | Default | Meaning |
|---|---|---|
| `KERNELAGENT_HOME` | `~/.kernelagent` | The data folder (see [below](#the-data-folder)). `KERNELAGENT_HOME=./data` keeps it inside a source checkout |
| `KERNELAGENT_SECRET_KEY` | generated into `secret.key` | Fernet key that encrypts stored secrets. To change it: `new,old`; secrets encrypted with the old key can still be read |
| `KERNELAGENT_API_TOKEN` | generated into `api_token` | The local token for the API and the web UI |
| `KERNELAGENT_INVENTORY` | `<data folder>/inventory.yaml` | Optional inventory file (see [below](#the-inventory-file)) |
| `KERNELAGENT_UI_DIR` | the built-in web UI | A folder with a built web UI to serve instead (`frontend/dist` in a source checkout) |

### Server

| Variable | Default | Meaning |
|---|---|---|
| `KERNELAGENT_HOST` | `127.0.0.1` | Address to listen on. `kernelagent serve --host` overrides it. Read [Security](security.md) before you change it |
| `KERNELAGENT_PORT` | `8010` | Port to listen on. `kernelagent serve --port` overrides it |
| `KERNELAGENT_PUBLIC_URL` | `http://<host>:<port>` it listens on | The address used in links of mail and Teams notifications and printed by `kernelagent open` |
| `KERNELAGENT_ALLOWED_HOSTS` | (none) | Extra host names, comma-separated, that requests may be addressed to. Needed only to open KernelAgent under another name than `127.0.0.1` or `localhost` |
| `KERNELAGENT_NO_BROWSER` | `false` | `true`: `kernelagent serve` does not open the browser (same as `--no-browser`) |
| `KERNELAGENT_AUTO_INGEST` | `true` | `false`: do not build the documentation index on first start |
| `KERNELAGENT_RATE_LIMIT` | `300` | API requests per minute (minimum 30) |
| `KERNELAGENT_API_DOCS` | `false` | Serve the generated API reference at `/docs` and `/openapi.json` |

### The agent

| Variable | Default | Meaning |
|---|---|---|
| `KERNELAGENT_MAX_ITERATIONS` | `30` | Tool rounds per chat message |
| `KERNELAGENT_TOOL_TIMEOUT` | `1000` | Seconds one tool call may take before it is abandoned |
| `KERNELAGENT_TOOL_OUTPUT_CHARS` | `12000` | How much of one tool result the model is shown |
| `KERNELAGENT_SUGGESTIONS` | `true` | Offer three follow-up questions under each answer (one small extra model call) |
| `KERNELAGENT_DOCS_FETCH` | `true` | Let the agent read pages from documentation.suse.com, SUSE support articles, CVE pages and patch announcements on www.suse.com, and the Uyuni docs (`docs_fetch`). Nothing else is reachable through it. `false` keeps the agent to the local index |
| `KERNELAGENT_AUTO_LEARN` | `true` | Background review after finished work: completes incidents, may write skills |
| `KERNELAGENT_REVIEW_MIN_TOOL_CALLS` | `5` | Tool calls a turn needs before it is reviewed |

### SSH and changes

| Variable | Default | Meaning |
|---|---|---|
| `KERNELAGENT_SSH_CONNECT_TIMEOUT` | `15` | Seconds to wait for a login |
| `KERNELAGENT_SSH_COMMAND_TIMEOUT` | `120` | Seconds a read-only command may run |
| `KERNELAGENT_SSH_FANOUT` | `10` | Hosts a read-only command runs on at the same time |
| `KERNELAGENT_APPROVAL_TTL_HOURS` | `24` | Pending plans expire after this |
| `KERNELAGENT_REMOTE_BACKUP_DIR` | `/var/lib/kernelagent/backups` | Folder on a host where files are backed up before a step changes them |

### Scheduled tasks

| Variable | Default | Meaning |
|---|---|---|
| `KERNELAGENT_SCHEDULER` | `true` | `false`: do not run scheduled tasks |
| `KERNELAGENT_SCHEDULE_TIMEOUT` | `1800` | Seconds one scheduled run may take (minimum 60) |

### Terminal client

| Variable | Default | Meaning |
|---|---|---|
| `KERNELAGENT_URL` | `http://<KERNELAGENT_HOST>:<KERNELAGENT_PORT>` | The KernelAgent to talk to. When set, the client never starts a server of its own |
| `KERNELAGENT_TOKEN` | the token in `api_token` | That KernelAgent's token |

## The data folder

`~/.kernelagent` unless `KERNELAGENT_HOME` says otherwise. KernelAgent
creates it on first start and makes it readable for your user only. It holds the credentials for your fleet:
protect and back it up like a password store.

| Path | Holds |
|---|---|
| `state.db` | The database (SQLite, WAL mode, with `state.db-wal` and `state.db-shm` next to it while running): chats, plans, hosts, connectors, model providers, schedules, channels, notes, incidents, reports, settings and the audit log. Secrets in it are encrypted |
| `secret.key` | The key that decrypts every stored secret (unless `KERNELAGENT_SECRET_KEY` is set) |
| `api_token` | The local token (unless `KERNELAGENT_API_TOKEN` is set). Replace it with `kernelagent token rotate`, then restart |
| `known_hosts` | Pinned SSH host keys |
| `inventory.yaml` | The optional inventory file |
| `profiles/` | Your role profiles, one `NAME.md` each |
| `skills/` | Your own skills, one folder with a `SKILL.md` each |
| `skills-learned/` | Skills the agent wrote |
| `kb.sqlite` | The documentation index. Can be deleted and rebuilt at any time |
| `.env` | Optional settings, as above |

## The inventory file

Hosts and connectors are normally added in the UI. A YAML file is supported for people who keep their fleet in
version control: copy `backend/config/inventory.example.yaml` from the repository to
`~/.kernelagent/inventory.yaml` (or point `KERNELAGENT_INVENTORY` at it). Secrets can be `${ENV_VAR}` references.
Its entries appear in Settings marked "inventory file" and are changed in the file, then re-read with **Reload
file** under Settings → Hosts or `POST /api/inventory/reload`.

Under `policy.extra_readonly_commands` the file can also allow additional read-only commands for the agent.

## Built-in role profiles and skills

The built-in profiles and skills are part of the binary (in a source checkout: `backend/profiles/` and
`backend/skills/`). Yours in `~/.kernelagent/profiles/` and `~/.kernelagent/skills/` take precedence over a built-in
one of the same name. See [Administration](administration.md#role-profiles).

## Documentation index

The guides to index are listed in `backend/kernelagent/kb/sources.yaml`. To add one in a source checkout, append a
line and rebuild:

```bash
kernelagent ingest                                                  # everything
PYTHONPATH=backend .venv/bin/python -m kernelagent.kb ingest --only <key>     # one document
PYTHONPATH=backend .venv/bin/python -m kernelagent.kb status                  # what is indexed
```

Downloading the documentation honours `HTTPS_PROXY` and `NO_PROXY`. Connections to models, connectors, hosts and
webhooks do not use a proxy.
