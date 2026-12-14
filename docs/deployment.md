# Deployment

This page covers installing SysPilot Engine for a team. For a first look on your own machine see
[Getting started](getting-started.md). Every setting named here is listed in [Configuration](configuration.md).

## Choose a setup

| Setup | Where | What you get |
|---|---|---|
| [Docker Compose](#docker-compose) | One machine with Docker | TLS reverse proxy (Caddy), engine, PostgreSQL |
| [Kubernetes](#kubernetes) | Kubernetes 1.25+ (RKE2, k3s, others) | Engine, PostgreSQL or one you already run, Ingress, network policies |
| [From source](#from-source) | One machine with Python | The engine alone; you provide PostgreSQL and TLS |

All three run the same engine. The first two use one container image that holds the engine and the web UI.

## Before you install

**Where to put it.** On a machine or cluster in the administration network of the fleet, next to Trento and SUSE
Multi-Linux Manager. The engine keeps credentials for your hosts. Do not put it on an SAP host or a cluster node,
and do not make it reachable from the internet.

**One engine, not several.** Scheduled tasks, SSH connections and rate limits live in the process. Run exactly
one instance per installation. Both packaged setups do.

**Network.**

| Direction | To | Port | For |
|---|---|---|---|
| In | The proxy or ingress | 443 (and 80 for redirects) | People and API clients |
| Out | Your hosts | 22 | Diagnostics and approved changes over SSH |
| Out | MCP servers (Trento, Multi-Linux Manager, Prometheus, Loki, yours) | As configured | Queries |
| Out | Your model endpoint | 443 or as configured | The agent's model |
| Out | documentation.suse.com | 443 | Building the documentation index, once |
| Out | Your SMTP server, Microsoft Teams | As configured | Mail and notifications (optional) |

**Sizing.** The chart requests 100m CPU and 256 MiB of memory for the engine and limits it to 1 GiB; PostgreSQL
gets the same. The engine's data volume defaults to 2 GiB and the database volume to 8 GiB. The model runs
elsewhere, so the engine itself is light.

## The image

```bash
docker build -t syspilot-engine:0.1.0 .          # in the project folder
```

The image runs as an unprivileged user (uid 10001) on a read-only file system and writes only to `/data`. It
includes the fonts used for PDF reports. For a cluster, push it to a registry the cluster can pull from.

## Docker Compose

```bash
cd deploy/docker
./setup.sh syspilot.example.internal     # writes .env: the address and two generated database passwords
docker compose up -d --build
docker compose exec engine syspilot open --no-browser     # a sign-in link for the first account
```

Open the printed link, create the first account, and continue with [Administration](administration.md).

- **Certificate.** Set `SYSPILOT_TLS` in `.env`:

  | Value | Certificate from |
  |---|---|
  | `internal` (default) | Caddy's own CA. Import its root certificate, or expect a browser warning |
  | `/certs/tls.crt /certs/tls.key` | Your certificate and key, placed in `deploy/docker/certs/` |
  | An email address | Let's Encrypt, when the name is public and ports 80 and 443 are reachable from outside |

- **Network.** Only the proxy is published (80 and 443). PostgreSQL is on a network without a route out. Change
  the listening address and ports with `SYSPILOT_BIND`, `SYSPILOT_HTTP_PORT` and `SYSPILOT_HTTPS_PORT`; with
  another HTTPS port, add it to `SYSPILOT_PUBLIC_URL` as well.
- **Documentation index.** Built in the background on first start. `ENGINE_KB_INGEST=off` skips it;
  `docker compose exec engine docker-entrypoint.sh ingest` builds it later.
- **Outgoing proxy.** Set `HTTPS_PROXY` and `NO_PROXY` in `.env`. Keep `db` in `NO_PROXY`.
- **Passwords.** The database passwords in `.env` are set when the database is first created. Changing them in
  `.env` later does not change them in the database.
- **A prebuilt image.** Set `SYSPILOT_IMAGE` to an image you pushed and run `docker compose up -d` without
  `--build`.

## Kubernetes

```bash
helm install syspilot deploy/helm/syspilot -n syspilot --create-namespace \
  --set image.repository=registry.example.internal/syspilot-engine --set image.tag=0.1.0 \
  --set ingress.enabled=true --set ingress.className=nginx --set ingress.host=syspilot.example.internal
kubectl -n syspilot exec deploy/syspilot -- syspilot open --no-browser
```

Create the TLS secret (default name `<release>-syspilot-tls`), or let cert-manager do it. Values worth setting:

| Value | Set it to |
|---|---|
| `engine.publicUrl` | The address people open, if it is not `https://<ingress.host>` |
| `engine.trustedProxies` | The pod network of your ingress controller. The default covers all private ranges |
| `networkPolicy.ingressFrom` | The namespace of your ingress controller, so that nothing else reaches the engine |
| `engine.existingSecret` | A Secret with `ENGINE_SECRET_KEY` (and optionally `ENGINE_API_TOKEN`), if the encryption key should not live on the data volume |
| `postgresql.auth.password`, `adminPassword` or `existingSecret` | Fixed passwords, when the chart is rendered without asking the cluster (Argo CD, `helm template`) |
| `postgresql.enabled=false` and `externalDatabase.*` | A PostgreSQL server you already run |
| `engine.extraEnv` | An outgoing proxy (`HTTPS_PROXY`, `NO_PROXY`) or any other engine setting |

**Ingress and streaming.** Answers in the chat are a stream. The ingress must not buffer them or cut them off.
The chart sets the needed annotations for ingress-nginx; Traefik needs none.

**Uninstall.** `helm uninstall` keeps the engine's data volume, the database volume and the database passwords.
Delete the two PersistentVolumeClaims and the Secret yourself when you mean it.

## From source

```bash
./run.sh db      # or set ENGINE_DATABASE_URL in .env for your own PostgreSQL
./run.sh
```

The engine binds to `127.0.0.1:8010`. To serve other machines, do one of these:

- **A reverse proxy with TLS** in front (recommended). Keep `ENGINE_HOST=127.0.0.1`, set `ENGINE_PUBLIC_URL` to the
  address people open, and set `ENGINE_TRUSTED_PROXIES` to the proxy's address. The proxy must not buffer
  responses of `/api/sessions/*/chat`.
- **TLS in the engine.** Set `ENGINE_HOST=0.0.0.0`, `ENGINE_TLS_CERT` and `ENGINE_TLS_KEY` (PEM files), and
  `ENGINE_PUBLIC_URL`.

Without either, the engine warns at start that passwords and sessions can be read on the network.

To keep it running, start it from your service manager. An example unit for systemd; adapt the user and paths:

```ini
[Unit]
Description=SysPilot Engine
After=network-online.target docker.service
Wants=network-online.target

[Service]
User=syspilot
WorkingDirectory=/opt/syspilot-engine
ExecStart=/opt/syspilot-engine/run.sh
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

## The database

The engine needs PostgreSQL (the packaged setups run version 17) and a role that **owns its database and is
neither a superuser nor BYPASSRLS**. Row level security keeps organisations apart and binds the engine itself.
With a role it does not bind, the engine refuses to start. The engine creates and updates its own tables.

Both packaged setups create that role when the database is first initialised. The engine gets the address without
the password (`ENGINE_DATABASE_URL=postgresql://syspilot@host:5432/syspilot`) and the password in `PGPASSWORD`.

For a server you already run:

```sql
CREATE ROLE syspilot LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD '...';
CREATE DATABASE syspilot OWNER syspilot;
REVOKE ALL ON DATABASE syspilot FROM PUBLIC;
```

## Health check

`GET /api/health` needs no credentials and answers `{"status":"ok","version":"…"}`. The image and the chart use
it for their health checks.

## Backup and restore

Back up two things, always together: the **database** and the engine's **data volume**. The volume holds
`secret.key`; without it the credentials stored in the database cannot be decrypted.

```bash
# Docker Compose, in deploy/docker
docker compose exec -T db pg_dump -U postgres -Fc syspilot > syspilot-$(date +%F).dump
docker run --rm --volumes-from "$(docker compose ps -q engine)":ro alpine tar czf - -C /data . > syspilot-data-$(date +%F).tar.gz

# Kubernetes
kubectl -n syspilot exec syspilot-postgresql-0 -- pg_dump -U postgres -Fc syspilot > syspilot-$(date +%F).dump
kubectl -n syspilot exec deploy/syspilot -- tar czf - -C /data . > syspilot-data-$(date +%F).tar.gz
```

Running from source, dump the database with `pg_dump` and copy the `data/` folder and `.env`.

To restore: stop the engine, load the dump with `pg_restore -U postgres -d syspilot --clean --if-exists`, unpack
the archive into the data volume, and start the engine.

Keep the Compose `.env` in your backup as well: it holds the database passwords.

## Upgrade

1. Back up the database and the data volume.
2. Put the new source or image in place.
3. Restart:

   | Setup | Command |
   |---|---|
   | Docker Compose | `docker compose up -d --build` |
   | Kubernetes | `helm upgrade syspilot deploy/helm/syspilot -n syspilot --reuse-values --set image.tag=<new>` |
   | From source | Stop the engine and run `./run.sh` again |

The engine brings the database schema up to date when it starts. Running chats are interrupted by a restart and
can be continued afterwards; pending plans and scheduled tasks are kept in the database.

Coming from a version that kept its data in `data/engine.sqlite`, run `./run.sh migrate` once before the first
start. It moves everything in one transaction and only reads the old file. Everybody signs in again afterwards.

## After installing

1. Create the first account with the sign-in link.
2. Set the public address and, if you want mail, the SMTP server: **Settings → Sign-in and mail**.
3. Add a model, hosts and connectors: [Administration](administration.md).
4. Invite your team.
5. Schedule a backup.
