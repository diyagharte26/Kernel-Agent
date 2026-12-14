# Getting started

This page takes you from the source folder to a first answer on one machine. To install the engine for a team,
use [Deployment](deployment.md) instead.

## What you need

| Requirement | Why |
|---|---|
| Python 3.11 or newer | The engine |
| Docker, or a PostgreSQL server you already run | The engine's database |
| An LLM endpoint and key, with tool calling | The agent's model |
| Network access to your hosts (SSH) and connectors (HTTP) | What the agent reads from |
| Access to documentation.suse.com on first start | To build the documentation index (optional) |

Node is not needed: the built web UI is part of the source tree.

## 1. Start the database and the engine

```bash
cd syspilot-engine
./run.sh db      # once: PostgreSQL in Docker, the engine's database and role; writes ENGINE_DATABASE_URL to .env
./run.sh         # creates the virtualenv, indexes the SUSE documentation (a few minutes, once), starts the engine
```

The engine listens on `http://127.0.0.1:8010`. It is not reachable from other machines unless you change
`ENGINE_HOST`; read [Security](security.md) before you do.

To use your own PostgreSQL server, skip `./run.sh db` and set `ENGINE_DATABASE_URL` in `.env`. The role must own
its database and must not be a superuser; see [Deployment](deployment.md#the-database).

## 2. Create the first account

```bash
./syspilot open
```

This prints and opens a sign-in link that carries the engine token, so you can create the first account without
typing the token. The first account becomes the owner of the first organisation.

## 3. Follow the guided setup

After you sign in, the UI offers three steps. Each can be skipped and changed later under **Settings**.

1. **A model.** Choose the API type, enter the base URL, the model name and the key, then **Save and test**.
2. **A host.** Enter a name and address and choose how the engine signs in. The recommended way is the engine's
   own SSH key: the UI shows a one-line command that you run on the host to authorise it.
3. **Connectors.** Enter the addresses of your Trento, SUSE Multi-Linux Manager, Prometheus and Loki MCP servers.

The same steps are available in a terminal with `./syspilot setup`.

You do not need a host to begin. With connectors alone the agent can answer fleet-wide questions from monitoring
and management data.

## 4. Ask something

Try these, in the web UI or with `./syspilot`:

| Question | What happens |
|---|---|
| "Which hosts need a reboot?" | A query to the systems management connector, or a read-only command on the connected hosts |
| "Show me CPU usage across the fleet for the last hour" | A Prometheus query, drawn as a chart |
| "Check the cluster logs of *host*" | A Loki query for that machine, summarised |
| "Do an RCA for *what happened* on *host* and give me the report" | An investigation that ends with a downloadable report |
| "Restart chronyd on *host*" | A plan that waits in **Approvals**. Nothing runs until you approve it |

## 5. Approve a change

When the agent proposes a plan, a card appears in the chat and in **Approvals**. Open it, read every command, its
rollback and its verification, then approve or reject. The result is reported in the same chat.

## Everyday commands

| Command | What it does |
|---|---|
| `./run.sh` | Start the engine and the web UI |
| `./run.sh db` | Start PostgreSQL in Docker and create the database and role (safe to repeat) |
| `./run.sh ingest` | Rebuild the documentation index |
| `./run.sh test` | Run the engine's test suite |
| `./run.sh ui` | Rebuild the web UI after changing `frontend/src/` (needs Node 20+) |
| `./syspilot` | Chat in the terminal |
| `./syspilot status` | Show what the engine is connected to |
| `./syspilot open` | Print the sign-in link |

## Next

- [User guide](user-guide.md): everything you can do in the chat.
- [Administration](administration.md): accounts, hosts, connectors and models in detail.
- [Deployment](deployment.md): a proper installation with TLS and backup.
