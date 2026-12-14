# Deploying SysPilot Engine

The full guide, with configuration, upgrade and troubleshooting, is [docs/deployment.md](../docs/deployment.md).
This page is the short version.

One image holds the engine and the web UI it serves. Around it there are two ways to run it:

| | Where | What you get |
|---|---|---|
| [docker/](docker/) | One machine with Docker | TLS reverse proxy (Caddy), engine, PostgreSQL |
| [helm/syspilot/](helm/syspilot/) | Kubernetes 1.25+ (RKE2, k3s, any other) | Engine, PostgreSQL or one you already run, Ingress, network policies |

**Where to put it.** On a machine or cluster in the administration network of the fleet, next to Trento and SUSE
Multi-Linux Manager: it keeps credentials for your hosts and must reach them over SSH, and the MCP servers and the
model over HTTPS. Not on an SAP host or a cluster node, and not reachable from the internet.

**One engine, not several.** Scheduled tasks, SSH connections and rate limits live in the process. Both setups run
exactly one.

## The image

```bash
docker build -t syspilot-engine:0.1.0 .          # in the project folder
```

It runs as an unprivileged user (uid 10001) on a read-only file system and writes only to `/data`. For a
cluster, push it to a registry the cluster can pull from and name it in `image.repository` and `image.tag`.

## Docker Compose

```bash
cd deploy/docker
./setup.sh syspilot.example.internal     # writes .env: the address and two generated database passwords
docker compose up -d --build
docker compose exec engine syspilot open --no-browser     # a sign-in link for the first account
```

- **Certificate.** `SYSPILOT_TLS` in `.env`: `internal` (Caddy's own CA, the default), `/certs/tls.crt /certs/tls.key`
  (yours, from `certs/`), or an e-mail address for Let's Encrypt when the name is public.
- **Network.** Only the proxy is published (80, 443). PostgreSQL is on a network without a route out.
- **Documentation index.** Built in the background on first start (needs documentation.suse.com, a few minutes);
  `ENGINE_KB_INGEST=off` skips it, `docker compose exec engine docker-entrypoint.sh ingest` builds it later.
- **Update.** With the new source in place: `docker compose up -d --build`. The engine brings the database schema up to date when it starts.

## Kubernetes

```bash
helm install syspilot deploy/helm/syspilot -n syspilot --create-namespace \
  --set image.repository=registry.example.internal/syspilot-engine --set image.tag=0.1.0 \
  --set ingress.enabled=true --set ingress.className=nginx --set ingress.host=syspilot.example.internal
kubectl -n syspilot exec deploy/syspilot -- syspilot open --no-browser
```

Create the TLS secret `syspilot-tls` (or let cert-manager do it), and see [values.yaml](helm/syspilot/values.yaml)
for the rest. Worth setting:

- `engine.trustedProxies`: the pod network of your ingress controller.
- `networkPolicy.ingressFrom`: the namespace of your ingress controller, so that nothing else reaches the engine.
- `engine.existingSecret`: a Secret with `ENGINE_SECRET_KEY`, if the key that encrypts stored credentials should not
  live on the data volume.
- `postgresql.auth.password` and `adminPassword`, or `existingSecret`, when the chart is rendered by something that
  does not ask the cluster (Argo CD, `helm template`): generated passwords cannot be kept there.

`helm uninstall` keeps the engine's data volume, the database volume and the database passwords. Delete the two
PersistentVolumeClaims and the Secret yourself when you mean it.

## The database

The engine needs PostgreSQL (both setups run version 17) and a role that **owns its database and is neither a superuser nor
BYPASSRLS**. Row level security keeps organisations apart and binds the engine itself; with a role it does not
bind, the engine refuses to start. It creates and updates its tables itself.

Both setups create that role when the database is first initialised
([10-syspilot-role.sh](docker/initdb/10-syspilot-role.sh)). The engine gets the address without the password
(`ENGINE_DATABASE_URL=postgresql://syspilot@host:5432/syspilot`) and the password in `PGPASSWORD`.

To use a server you already run (chart: `postgresql.enabled=false` and `externalDatabase.*`):

```sql
CREATE ROLE syspilot LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD '...';
CREATE DATABASE syspilot OWNER syspilot;
REVOKE ALL ON DATABASE syspilot FROM PUBLIC;
```

## Backup

Two things, always together: the database, and the engine's data volume. The volume holds `secret.key`; without
it the credentials stored in the database cannot be decrypted.

```bash
# Docker Compose, in deploy/docker
docker compose exec -T db pg_dump -U postgres -Fc syspilot > syspilot-$(date +%F).dump
docker run --rm --volumes-from "$(docker compose ps -q engine)":ro alpine tar czf - -C /data . > syspilot-data-$(date +%F).tar.gz

# Kubernetes
kubectl -n syspilot exec syspilot-postgresql-0 -- pg_dump -U postgres -Fc syspilot > syspilot-$(date +%F).dump
kubectl -n syspilot exec deploy/syspilot -- tar czf - -C /data . > syspilot-data-$(date +%F).tar.gz
```

To restore, stop the engine, load the dump with `pg_restore -U postgres -d syspilot --clean --if-exists`, unpack
the archive into the data volume, and start the engine.
