# Troubleshooting

Find the symptom, then the cause and what to do. Where a message is quoted, it is what the engine or the agent
says.

## First checks

| Check | How |
|---|---|
| Is the engine up? | `curl -s http://127.0.0.1:8010/api/health` (through the proxy: `https://<address>/api/health`) |
| What is it connected to? | `./syspilot status`, or **Connectors** and **Settings → Hosts** in the UI |
| What does the log say? | From source: the terminal or file the engine writes to. Compose: `docker compose logs engine`. Kubernetes: `kubectl -n syspilot logs deploy/syspilot` |
| What did the agent actually do? | Open the tool rows in the chat, or **Settings → Audit log** |

## The engine does not start

| Symptom | Cause | What to do |
|---|---|---|
| "The database role in ENGINE_DATABASE_URL is a superuser or may bypass row level security" | The role is not bound by the rules that keep organisations apart | Connect with an ordinary role that owns the database. See [Deployment](deployment.md#the-database) |
| "PostgreSQL did not answer in time" (container) | The database is not up or not reachable | Check the `db` container or the database pod; raise `ENGINE_DB_WAIT` for a slow start |
| Compose stops with "run ./setup.sh" | `.env` is missing | Run `./setup.sh <address>` in `deploy/docker` |
| The database rejects the password after you changed `.env` | Passwords are set when the database is first created | Change the password in PostgreSQL too, or restore the old value in `.env` |
| The port is in use | Another process listens on 8010 | Stop it or set `ENGINE_PORT` |
| A warning about plain HTTP at start | The engine listens beyond `127.0.0.1` without TLS | Set `ENGINE_TLS_CERT` and `ENGINE_TLS_KEY`, or put a TLS proxy in front |

## Signing in

| Symptom | Cause | What to do |
|---|---|---|
| Nobody can sign in, or the only owner is locked out | | Get a sign-in link with the engine token: `./syspilot open` (container: `syspilot open --no-browser`) |
| The engine token is lost or leaked | | Delete `data/api_token` and restart; a new one is generated |
| "Too many failed sign-ins" | Sign-in attempts are limited per address and per account | Wait a few minutes and try again |
| The Google button does not appear or fails | The address is not an authorised JavaScript origin, or it is a plain IP address | Use an `https://` address with a domain name (or `http://localhost`) and add it to the OAuth client |
| No mail arrives | No mail server, or it refuses the engine | **Settings → Sign-in and mail**, then the test button. Without mail, copy invitation and reset links by hand |
| Links in mails point to the wrong address | The public address is not set | Set it under **Settings → Sign-in and mail** or with `ENGINE_PUBLIC_URL` |
| Signed out unexpectedly | A refresh token was used twice (for example a restored browser profile), the role changed, or an admin signed the browser out | Sign in again |

## The model

| Symptom | Cause | What to do |
|---|---|---|
| **Save and test** fails | Wrong base URL, key or model name | An OpenAI-compatible base URL usually ends in `/v1`. Check the key and the exact model id |
| The agent answers but never uses tools | The model does not support tool calling | Choose a model that does |
| A note in the chat that another provider took over | The default had an outage, hit a limit or refused its key | Check the default provider; the turn continued on the reserve |
| "This answer was cut off at the model's output limit" | The reply hit the model's maximum length | Ask it to continue, or ask for less at once |
| The agent mixes up machines or states guesses as facts | A small model | Use a more capable model. The engine refuses the worst cases (below) but cannot make a weak model reliable |
| Old parts of a long chat seem forgotten | The chat was compacted with a summary | Set the provider's context size if the model can read more than 110,000 tokens |

## Connectors

| Symptom | Cause | What to do |
|---|---|---|
| A connector is shown as down | The MCP server does not answer at the address given | Check the URL from the engine's machine. It is tried again after 20 seconds; **Reconnect all** forces it |
| The address is refused when saving | It is a cloud metadata or link-local address, the engine's own port, or a private address in an organisation that may not use them | Use the server's real address. For an organisation from open sign-up, the platform administrator allows private addresses |
| A tool is listed as "withheld" | The server does not mark it read-only | If it does not change anything, name it under **Also allow** |
| The agent says it cannot query logs or metrics | The connector's query tool is withheld, or the connector is not recognised as a metrics or logs connector | Give the connector a description that says what it holds ("Logs", "Metrics"), then **Reconnect all** |
| The agent uses wrong label or machine names in queries | The engine could not read the connector's labels | Check the connector's state. The engine asks it for labels and machines every ten minutes |
| Queries return nothing for a time range | Some servers accept only absolute timestamps | Ask with explicit times; the agent is told to use UTC timestamps |

## Hosts and SSH

| Symptom | Cause | What to do |
|---|---|---|
| **Save and test** fails with a refused login | Wrong user, password or key, or the engine key is not in `authorized_keys` | Run the one-line command from Settings on the host as the login user |
| "Not connected, so not run there" | The agent named a machine the engine has no login for | Connect it (the form in the chat, or **Settings → Hosts**), or let the agent answer from the connectors |
| The host key changed | The machine was reinstalled, or something is in the way | Verify the machine, then **Forget host key** |
| Commands on a host answer at once with a login error | A refused login is not repeated for a minute, to avoid locking the account | Fix the login, wait a minute, test again |
| "Not executed: … ssh_run only runs commands that are provably read-only" | The command is not on the read-only allowlist | Ask for the change, so that it becomes a plan. For a harmless diagnostic, add it under `policy.extra_readonly_commands` |
| A non-root login cannot read what it needs | No passwordless sudo | Allow passwordless sudo for the login user |

## The agent's behaviour

| Symptom | Why | What to do |
|---|---|---|
| "No form was shown yet: the … connector holds the logs of …" | The agent asked for a login before reading the logs. The engine sent it back to read them | Nothing; it continues. To get the form at once, say "connect *host*" |
| "Not run: the operator asked about X, which is not connected, and Y is a different machine" | You named one machine and the agent tried another | To include the other machine, name it: "compare X with Y" |
| "Not run: … is a point in time (seconds since 1970)" | The agent wrote a metrics query that takes the rate of a boot or start time, or multiplies or divides it, so the answer would mean nothing | Nothing to do: the message tells the agent which query to use, such as `time() - node_boot_time_seconds` for uptime |
| "Not proposed: this plan is about X, which is not connected, but it would change Y" | The agent wrote a plan for a look-alike machine | Connect X, then ask again |
| The agent stops after many steps | A turn is limited to `ENGINE_MAX_ITERATIONS` tool rounds | Ask it to continue, or narrow the question |
| The agent recalls an old incident that does not fit | Recall matches on hosts and terms | Delete the record under **Incident memory** if it misleads |
| "The knowledge base is empty" | The documentation index was not built | `./run.sh ingest` (container: `docker-entrypoint.sh ingest`). It needs documentation.suse.com; see `kb-ingest.log` in the data folder |

## Plans

| Symptom | Cause | What to do |
|---|---|---|
| A plan disappeared from the pending list | It expired after 24 hours | Ask the agent to diagnose and propose again |
| **Approve** is not available | Your role may not decide this plan: high risk needs an admin, and a viewer cannot decide | Ask an admin |
| A plan failed on the first host | A step or its verification failed; that host was rolled back and the rest were not touched | Read the step's output in the plan, then ask the agent to look into it |
| Rollback did not restore everything | A step had no rollback command or backup, which the plan flagged | Read the rollback results per action; fix the rest by hand or with a new plan |

## Reports

| Symptom | Why | What to do |
|---|---|---|
| The report took two attempts | The engine sent it back once: documentation or runbook not consulted, an unverified link, or "confirmed" without a check on the machine | Nothing; the tool rows show what was missing |
| A reference lost its link | No tool in the chat returned that link, so it was removed | Ask the agent to search the documentation for it |
| The last line says "commands run on: no machine" | The analysis rests on logs and metrics alone | Connect the machine and ask for the open points to be checked |
| The PDF shows boxes or question marks for some characters | No Unicode font on the engine's machine | Install DejaVu, Liberation or Noto fonts. The container image has them |
| The download fails with 404 | The chat was deleted, or it is not a chat you can see | Reports are deleted with their chat |

## Scheduled tasks

| Symptom | Cause | What to do |
|---|---|---|
| A task did not run | Its owner was removed, switched off or may no longer schedule; or `ENGINE_SCHEDULER=false`; or the engine was down longer than the catch-up window (24 hours for a one-off task, 2 hours for a repeated one) | Check the owner and **Runs**; use **Run now** |
| A run ended as "Refused" | The owner's rights at that moment did not allow it | Change the owner's role or recreate the task |
| No notification | The channel fails, or "Only with findings" and there was nothing to report | Test the channel under **Settings → Notifications** |
| A run was cut off | It exceeded `ENGINE_SCHEDULE_TIMEOUT` (30 minutes by default) | Narrow the task or raise the limit |

## The web UI

| Symptom | Cause | What to do |
|---|---|---|
| Answers arrive all at once instead of as they are written | A proxy buffers the stream | Turn off buffering for the chat route. The chart's ingress annotations and the Compose proxy do this already |
| A long answer is cut off behind a proxy | The proxy's read timeout is too short | Raise it (the chart sets 3600 seconds for ingress-nginx) |
| The UI looks outdated after an upgrade | The browser kept the old files | Reload the page |
| "Too many requests. Try again in … seconds" | More than `ENGINE_RATE_LIMIT` requests a minute from one caller | Slow the script down or raise the limit |

## Data

| Symptom | Cause | What to do |
|---|---|---|
| Stored passwords and tokens cannot be used after a restore | `secret.key` does not match the database | Restore the data volume that belongs to the dump. Without the key, enter the secrets again |
| The audit check reports a broken chain | An entry was altered or removed | Treat it as an incident: find out who had database access |
| The data volume fills up | The documentation index and learned skills live there | `kb.sqlite` can be deleted and rebuilt; chats and audit entries are in the database and follow the retention settings |

## Still stuck

Collect the engine's log around the time of the problem, the tool rows of the chat, and the entry in the audit
log. Remove credentials and host data before you share them.
