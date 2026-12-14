# Configuration

The engine is configured in two places:

- **Environment variables** for how the process runs: database, address, TLS, limits. Listed on this page.
- **The web UI (Settings)** for everything about your fleet and team: model providers, hosts, connectors, members,
  mail, notifications, retention. Stored in the database. See [Administration](administration.md).

Nothing about a particular site is built in: no host, address, URL or credential is in the code.

## Where environment variables come from

| Setup | Where to set them |
|---|---|
| From source | `.env` in the project folder (see `.env.example`). The real environment wins over the file |
| Docker Compose | `deploy/docker/.env`, written by `setup.sh`. Only the variables named in `compose.yaml` reach the engine |
| Kubernetes | Chart values; anything else through `engine.extraEnv` or `engine.existingSecret` |

In the container image, a secret can be handed over as a file: `NAME_FILE=/run/secrets/x` sets `NAME`. This works
for `PGPASSWORD`, `ENGINE_DATABASE_URL`, `ENGINE_SECRET_KEY` and `ENGINE_API_TOKEN`.

## Engine settings

### Database and storage

| Variable | Default | Meaning |
|---|---|---|
| `ENGINE_DATABASE_URL` | none, required | `postgresql://role[:password]@host:port/database`. The role must own the database and must not be a superuser |
| `PGPASSWORD` | none | The database password, when it is not part of the URL |
| `ENGINE_DATA_DIR` | `./data` (`/data` in the image) | The data folder (see [below](#the-data-folder)) |
| `ENGINE_SECRET_KEY` | generated into `data/secret.key` | Fernet key that encrypts stored secrets. To change it: `new,old` |
| `ENGINE_API_TOKEN` | generated into `data/api_token` | The engine token |
| `ENGINE_INVENTORY` | `backend/config/inventory.yaml` | Optional inventory file (see [below](#the-inventory-file)) |
| `ENGINE_UI_DIR` | `frontend/dist` | The built web UI the engine serves |

### How the engine is reached

| Variable | Default | Meaning |
|---|---|---|
| `ENGINE_HOST` | `127.0.0.1` (`0.0.0.0` in the image) | Address to listen on |
| `ENGINE_PORT` | `8010` | Port to listen on |
| `ENGINE_PUBLIC_URL` | empty | The address people open, for example `https://syspilot.example.com`. Links in mails start with it. Can also be set in the UI |
| `ENGINE_TLS_CERT`, `ENGINE_TLS_KEY` | empty | PEM files to serve HTTPS directly |
| `ENGINE_TRUSTED_PROXIES` | `127.0.0.1` | Proxies whose `X-Forwarded-For` and `X-Forwarded-Proto` are believed |
| `ENGINE_CORS_ORIGINS` | empty | Other web origins that may call the API, comma-separated. `*` is ignored |
| `ENGINE_RATE_LIMIT` | `300` | API requests per minute and caller (minimum 30) |
| `ENGINE_API_DOCS` | `false` | Serve the generated API reference at `/docs` |

### Accounts and sessions

| Variable | Default | Meaning |
|---|---|---|
| `ENGINE_OPEN_SIGNUP` | `false` | `true`: anybody who confirms an email address may register an organisation of their own |
| `ENGINE_GOOGLE_CLIENT_ID` | empty | OAuth client ID of type "Web application"; turns on Google sign-in. Can also be set in the UI |
| `ENGINE_GOOGLE_ALLOWED` | empty | Addresses or `@domains` that may create an account with Google, comma-separated |
| `ENGINE_SESSION_DAYS` | `14` | A browser not used for this long has to sign in again |
| `ENGINE_ACCESS_MINUTES` | `15` | Life of an access token (1 to 60); it is renewed with a rotating refresh token |

### The agent

| Variable | Default | Meaning |
|---|---|---|
| `ENGINE_MAX_ITERATIONS` | `30` | Tool rounds per chat message |
| `ENGINE_TOOL_TIMEOUT` | `1000` | Seconds one tool call may take before it is abandoned |
| `ENGINE_TOOL_OUTPUT_CHARS` | `12000` | How much of one tool result the model is shown |
| `ENGINE_SUGGESTIONS` | `true` | Offer three follow-up questions under each answer (one small extra model call) |
| `ENGINE_AUTO_LEARN` | `true` | Background review after finished work: completes incidents, may write skills |
| `ENGINE_REVIEW_MIN_TOOL_CALLS` | `5` | Tool calls a turn needs before it is reviewed |

### SSH and changes

| Variable | Default | Meaning |
|---|---|---|
| `ENGINE_SSH_CONNECT_TIMEOUT` | `15` | Seconds to wait for a login |
| `ENGINE_SSH_COMMAND_TIMEOUT` | `120` | Seconds a read-only command may run |
| `ENGINE_SSH_FANOUT` | `10` | Hosts a read-only command runs on at the same time |
| `ENGINE_APPROVAL_TTL_HOURS` | `24` | Pending plans expire after this |
| `ENGINE_REMOTE_BACKUP_DIR` | `/var/lib/syspilot/backups` | Folder on a host where files are backed up before a step changes them |

### Scheduled tasks

| Variable | Default | Meaning |
|---|---|---|
| `ENGINE_SCHEDULER` | `true` | `false`: do not run scheduled tasks in this process |
| `ENGINE_SCHEDULE_TIMEOUT` | `1800` | Seconds one scheduled run may take (minimum 60) |

### Container image only

| Variable | Default | Meaning |
|---|---|---|
| `ENGINE_KB_INGEST` | `auto` | `auto`: build the documentation index on first start. `off`: do not |
| `ENGINE_DB_WAIT` | `90` | Seconds to wait for PostgreSQL at start |
| `HTTPS_PROXY`, `NO_PROXY` | empty | Outgoing proxy for the model, connectors and documentation |

## Docker Compose settings

In `deploy/docker/.env`:

| Variable | Default | Meaning |
|---|---|---|
| `SYSPILOT_DOMAIN` | asked by `setup.sh` | The name people open in the browser |
| `SYSPILOT_PUBLIC_URL` | `https://<domain>` | Passed to the engine as `ENGINE_PUBLIC_URL` |
| `SYSPILOT_TLS` | `internal` | Certificate source: `internal`, `/certs/tls.crt /certs/tls.key`, or an email address for Let's Encrypt |
| `SYSPILOT_BIND` | `0.0.0.0` | Address the proxy listens on |
| `SYSPILOT_HTTP_PORT`, `SYSPILOT_HTTPS_PORT` | `80`, `443` | Published ports |
| `SYSPILOT_IMAGE` | `syspilot-engine:local` | An image you built and pushed, instead of building here |
| `SYSPILOT_DB_ADMIN_PASSWORD`, `SYSPILOT_DB_PASSWORD` | generated | Database passwords, set when the database is first created |
| `ENGINE_KB_INGEST`, `ENGINE_OPEN_SIGNUP`, `ENGINE_GOOGLE_CLIENT_ID`, `ENGINE_GOOGLE_ALLOWED`, `HTTPS_PROXY`, `NO_PROXY` | as above | Passed through to the engine |

To pass another engine setting, add it to the `environment` of the `engine` service in `compose.yaml`.

## Helm values

The full list with comments is in `deploy/helm/syspilot/values.yaml`. The main groups:

| Group | Holds |
|---|---|
| `image.*` | Repository, tag, pull policy |
| `engine.*` | Public URL, trusted proxies, documentation ingest, scheduler, sign-up, Google, `existingSecret`, `extraEnv` |
| `persistence.*` | The engine's data volume (2 GiB by default) |
| `ingress.*` | Host, class, TLS secret, annotations for streaming |
| `postgresql.*` | The bundled PostgreSQL: image, passwords, volume (8 GiB), resources |
| `externalDatabase.*` | A PostgreSQL server you already run |
| `networkPolicy.*` | Who may reach the engine |
| `resources`, `nodeSelector`, `tolerations`, `affinity` | Scheduling of the engine pod |

## The data folder

`data/` from source, `/data` in the image. Protect it like a credential store and back it up together with the
database.

| Path | Holds |
|---|---|
| `secret.key` | The key that decrypts every stored secret (unless `ENGINE_SECRET_KEY` is set) |
| `api_token` | The engine token (unless `ENGINE_API_TOKEN` is set). Delete it and restart to get a new one |
| `known_hosts` | Pinned SSH host keys of the first organisation |
| `skills/` | Your own skills |
| `skills-learned/` | Skills the agent wrote |
| `kb.sqlite` | The documentation index. Can be rebuilt at any time |
| `orgs/<id>/` | The same files for each further organisation |
| `db.env` | Database passwords written by `./run.sh db` (from source only) |
| `kb-ingest.log`, `kb.ready` | Log and marker of the documentation ingest (image only) |

## The inventory file

Hosts and connectors are normally added in the UI. A YAML file is supported for people who keep their fleet in
version control: copy `backend/config/inventory.example.yaml` to `backend/config/inventory.yaml`. Secrets can be
`${ENV_VAR}` references. Its entries appear in Settings marked "inventory file" and are changed in the file, then
re-read with **Reload file** under Settings → Hosts or `POST /api/inventory/reload`. The file belongs to the first organisation.

Under `policy.extra_readonly_commands` the file can also allow additional read-only commands for the agent.

## Terminal client

| Variable | Default | Meaning |
|---|---|---|
| `SYSPILOT_URL` | the local engine | Use an engine on another machine |
| `SYSPILOT_TOKEN` | the local engine token | That engine's token |
| `SYSPILOT_OPERATOR` | your login name | The name recorded with your decisions |

## Documentation index

The guides to index are listed in `backend/engine/kb/sources.yaml`. To add one, append a line and rebuild:

```bash
./run.sh ingest                                           # everything
cd backend && python -m engine.kb ingest --only <key>     # one document
cd backend && python -m engine.kb status                  # what is indexed
```
