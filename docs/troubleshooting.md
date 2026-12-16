# Troubleshooting

Find the symptom, then the cause and what to do. Where a message is quoted, it is what KernelAgent or the agent
says.

## First checks

| Check | How |
|---|---|
| Is KernelAgent up? | `curl -s http://127.0.0.1:8010/api/health` |
| What is it connected to? | `kernelagent status`, or **Connectors** and **Settings → Hosts** in the UI |
| What does the log say? | The terminal where `kernelagent serve` runs. Lines start with `[kernelagent]` |
| What did the agent actually do? | Open the tool rows in the chat, or **Settings → Audit log** |
| Which version is it? | `kernelagent --version` |

## It does not start

| Symptom | Cause | What to do |
|---|---|---|
| macOS: "cannot be opened because the developer cannot be verified", or the process is killed at once | The binary is not signed and carries the quarantine flag from the download | `xattr -d com.apple.quarantine /usr/local/bin/kernelagent` (the path where you put it) |
| "address already in use" for port 8010 | Another program, or another KernelAgent, listens there | Stop it, or start with `kernelagent serve --port 8020` (or `KERNELAGENT_PORT`). Check with `lsof -i :8010` or `ss -ltnp` |
| "KernelAgent cannot start: …" | The data folder cannot be created or read, or a file in it is damaged | Check that `~/.kernelagent` (or `KERNELAGENT_HOME`) is writable for your user |
| `./run.sh` fails while creating `.venv` | No Python 3.11 or newer, or no `venv` module | Install Python 3.11+ with `venv` (or install `uv`), delete `.venv` and run again |
| A warning that KernelAgent is reachable from other machines over plain HTTP | It listens on an address other than `127.0.0.1` | Go back to `127.0.0.1`, or put a TLS reverse proxy in front. See [Security](security.md) |
| The browser does not open | No desktop session, or `--no-browser` / `KERNELAGENT_NO_BROWSER` | Copy the **Open** link from the terminal, or run `kernelagent open` |

## The token

| Symptom | Cause | What to do |
|---|---|---|
| The web UI asks for a token, or says "This browser's token was not accepted" | The page was opened without the link, or the token was replaced | Open the link from `kernelagent open`, or paste the token from `~/.kernelagent/api_token` |
| `401` from the API: "Open KernelAgent with the link `kernelagent open` prints, or paste the token from ~/.kernelagent/api_token" | No `Authorization: Bearer` header, or the wrong token | Send `Authorization: Bearer $(cat ~/.kernelagent/api_token)` |
| The terminal client: "KernelAgent did not accept the token" | It runs as another user, or with another `KERNELAGENT_HOME`, than the server | Run it as the same user with the same data folder, or set `KERNELAGENT_TOKEN` |
| `kernelagent open`: "Nothing answers at …" | No server is running at that address | Start one with `kernelagent serve` |
| The token was leaked | | Run `kernelagent token rotate`, restart KernelAgent, and open the new link from `kernelagent open` |
| `400` "Unknown host name" | The page was opened under a name other than `127.0.0.1` or `localhost` (for example the machine's host name) | Open it at `http://127.0.0.1:8010`, or add the name to `KERNELAGENT_ALLOWED_HOSTS` |
| `429` after several wrong tokens | Wrong tokens are limited per address | Wait a minute and use the right token |

## Role profiles

| Symptom | Cause | What to do |
|---|---|---|
| Saving a profile fails with a message such as "'name' must be lowercase letters, digits and dashes (2-63 characters)" (`422` from the API) | The file is not a valid profile | Fix what the message names. The editor checks as you type; `POST /api/profiles/check` does the same |
| "A profile must start with a YAML frontmatter block delimited by --- lines" | The file does not begin with `---`, or the closing `---` is missing | Start the file with the frontmatter, as in `kernelagent profiles new NAME` |
| "Invalid frontmatter YAML: …" | A YAML syntax error, often an unquoted `:` or `*` | Quote the value, for example `deny_tools: ["mcp_mlm_*"]` |
| "'skills' must be a list of strings" (or `deny_tools`, `starters`) | A single value instead of a list | Write `[a, b]` or one `- item` per line |
| A profile you put into `~/.kernelagent/profiles/` does not appear | Files there are read at start, or the file is not valid | Restart KernelAgent. Invalid files are skipped and listed on the Role profiles page and under `errors` in `GET /api/profiles` |
| "These runbooks do not exist and are skipped: …" | The profile lists a skill name that is not installed | Correct the name (`kernelagent skills list`) or install the skill |
| `kernelagent chat -p NAME`: "No profile is called NAME. Known: …" | A typo, or the profile is not installed | Use one of the names listed |
| "… is built in and cannot be removed" | Only your own profiles can be removed | Save a profile of the same name to change it |
| "Refused: … is not available in the role …, which does not allow it" in a tool row | The chat's role denies that tool (`read_only` or `deny_tools`) | Expected. Switch the chat to a role that allows it, or to no role, if you want the agent to do it |
| "Wait until the agent has answered before you change its role" | The role of a chat cannot change during a turn | Wait, or press **Stop** first |
| A scheduled run ended as "Refused": "The profile … of this task no longer exists" | The task's profile was deleted | Choose another profile for the task |

## The model

| Symptom | Cause | What to do |
|---|---|---|
| **Save and test** fails | Wrong base URL, key or model name | An OpenAI-compatible base URL usually ends in `/v1`. Check the key and the exact model id |
| "No model is connected yet" | No provider is set up | **Settings → Model providers**, or `kernelagent model add` |
| The agent answers but never uses tools | The model does not support tool calling | Choose a model that does |
| A note in the chat that another provider took over | The default had an outage, hit a limit or refused its key | Check the default provider; the turn continued on the reserve |
| "This answer was cut off at the model's output limit" | The reply hit the model's maximum length | Ask it to continue, or ask for less at once |
| The agent mixes up machines or states guesses as facts | A small model | Use a more capable model. KernelAgent refuses the worst cases (below) but cannot make a weak model reliable |
| Old parts of a long chat seem forgotten | The chat was compacted with a summary | Set the provider's context size if the model can read more than 110,000 tokens |

## Connectors

| Symptom | Cause | What to do |
|---|---|---|
| A connector is shown as down | The MCP server does not answer at the address given | Check the URL from the machine KernelAgent runs on. It is tried again after 20 seconds; **Reconnect all** forces it |
| The address is refused when saving | It is a cloud metadata or link-local address, or KernelAgent's own port | Use the server's real address |
| A connector behind an HTTP proxy cannot be reached | Connections to connectors and models do not use `HTTPS_PROXY` | Make the server reachable directly from this machine |
| A tool is listed as "withheld" | The server does not mark it read-only | If it does not change anything, name it under **Also allow** |
| The agent says it cannot query logs or metrics | The connector's query tool is withheld, the connector is not recognised as a metrics or logs connector, or the chat's role denies it | Give the connector a description that says what it holds ("Logs", "Metrics"), then **Reconnect all**. Check the role's `deny_tools` |
| The agent uses wrong label or machine names in queries | KernelAgent could not read the connector's labels | Check the connector's state. KernelAgent asks it for labels and machines every ten minutes |
| Queries return nothing for a time range | Some servers accept only absolute timestamps | Ask with explicit times; the agent is told to use UTC timestamps |

## Hosts and SSH

| Symptom | Cause | What to do |
|---|---|---|
| **Save and test** fails with a refused login | Wrong user, password or key, or KernelAgent's key is not in `authorized_keys` | Run the one-line command from Settings (or `kernelagent hosts key`) on the host as the login user |
| "Not connected, so not run there" | The agent named a machine KernelAgent has no login for | Connect it (the form in the chat, or **Settings → Hosts**), or let the agent answer from the connectors |
| The host key changed | The machine was reinstalled, or something is in the way | Verify the machine, then **Forget host key** |
| Commands on a host answer at once with a login error | A refused login is not repeated for a minute, to avoid locking the account | Fix the login, wait a minute, test again |
| "Not executed: … ssh_run only runs commands that are provably read-only" | The command is not on the read-only allowlist | Ask for the change, so that it becomes a plan. For a harmless diagnostic, add it under `policy.extra_readonly_commands` |
| A non-root login cannot read what it needs | No passwordless sudo | Allow passwordless sudo for the login user and tick **Run commands through sudo** |
| Entries from the inventory file are missing | The file could not be read | Settings → Hosts shows why. Fix the file, then **Reload file** |

## The agent's behaviour

| Symptom | Why | What to do |
|---|---|---|
| "No form was shown yet: the … connector holds the logs of …" | The agent asked for a login before reading the logs. KernelAgent sent it back to read them | Nothing; it continues. To get the form at once, say "connect *host*" |
| "Not run: the operator asked about X, which is not connected, and Y is a different machine" | You named one machine and the agent tried another | To include the other machine, name it: "compare X with Y" |
| "Not run: … is a point in time (seconds since 1970)" | The agent wrote a metrics query that takes the rate of a boot or start time, or multiplies or divides it, so the answer would mean nothing | Nothing to do: the message tells the agent which query to use, such as `time() - node_boot_time_seconds` for uptime |
| "Not proposed: this plan is about X, which is not connected, but it would change Y" | The agent wrote a plan for a look-alike machine | Connect X, then ask again |
| The agent only recommends a fix and never proposes a plan | The chat runs in a read-only role | Switch the chat to a role that may propose changes, or to no role |
| The agent stops after many steps | A turn is limited to `KERNELAGENT_MAX_ITERATIONS` tool rounds | Ask it to continue, or narrow the question |
| The agent recalls an old incident that does not fit | Recall matches on hosts and terms | Delete the record under **Incident memory** if it misleads |
| "The knowledge base is empty" | The documentation index was not built | `kernelagent ingest`. It needs access to documentation.suse.com; behind a proxy set `HTTPS_PROXY` |

## Plans

| Symptom | Cause | What to do |
|---|---|---|
| A plan disappeared from the pending list | It expired after 24 hours | Ask the agent to diagnose and propose again |
| "High-risk plan: acknowledge the risk explicitly to approve it" | A high-risk plan was approved without the acknowledgement | Tick the acknowledgement in the UI, or approve interactively in the terminal (`--yes` is refused for high risk) |
| "Hosts no longer in the inventory: …" | A host of the plan was removed after it was proposed | Connect the host again, or ask for a new plan |
| A plan failed on the first host | A step or its verification failed; that host was rolled back and the rest were not touched | Read the step's output in the plan, then ask the agent to look into it |
| Rollback did not restore everything | A step had no rollback command or backup, which the plan flagged | Read the rollback results per action; fix the rest by hand or with a new plan |
| A plan shows "interrupted" | KernelAgent stopped while the plan ran | Read what was done, then roll it back or ask for a new plan |

## Reports

| Symptom | Why | What to do |
|---|---|---|
| The report took two attempts | KernelAgent sent it back once: documentation or runbook not consulted, an unverified link, or "confirmed" without a check on the machine | Nothing; the tool rows show what was missing |
| A reference lost its link | No tool in the chat returned that link, so it was removed | Ask the agent to search the documentation for it |
| The last line says "commands run on: no machine" | The analysis rests on logs and metrics alone | Connect the machine and ask for the open points to be checked |
| The PDF shows boxes or question marks for some characters | No Unicode font found on this machine | Install DejaVu, Liberation or Noto fonts |
| The download fails with 404 | The chat was deleted | Reports are deleted with their chat |

## Scheduled tasks

| Symptom | Cause | What to do |
|---|---|---|
| A task did not run | `KERNELAGENT_SCHEDULER=false`; or KernelAgent was not running at the time and longer than the catch-up window (24 hours for a one-off task, 2 hours for a repeated one) | Scheduled tasks run only while KernelAgent runs; keep `kernelagent serve` running. Check **Runs**; use **Run now** |
| A run ended as "Refused" | The task's role profile no longer exists | Choose another profile |
| No notification | The channel fails, or **Only with findings** and there was nothing to report | Test the channel under **Settings → Notifications** |
| A run was cut off | It exceeded `KERNELAGENT_SCHEDULE_TIMEOUT` (30 minutes by default) | Narrow the task or raise the limit |

## The web UI

| Symptom | Cause | What to do |
|---|---|---|
| Answers arrive all at once instead of as they are written | A proxy in front of KernelAgent buffers the stream | Turn off buffering for `/api/sessions/*/chat` in the proxy |
| The UI looks outdated after an upgrade | The browser kept the old files | Reload the page |
| "Too many requests. Try again in … seconds" | More than `KERNELAGENT_RATE_LIMIT` requests a minute, or more than 30 chat messages a minute | Slow the script down or raise the limit |

## Data

| Symptom | Cause | What to do |
|---|---|---|
| "Stored secret cannot be decrypted: the KernelAgent secret key (secret.key) changed." | `secret.key` does not match the database, for example after restoring only `state.db` | Restore the `secret.key` that belongs to the database. Without it, enter the passwords and keys again |
| The audit check reports a broken chain | An entry was altered or removed | Treat it as an incident: find out who could write `~/.kernelagent/state.db` |
| The data folder grows | Chats, tool output and the documentation index | Shorten retention under **Settings → General**. `kb.sqlite` can be deleted and rebuilt with `kernelagent ingest` |

## Still stuck

Collect the terminal output of `kernelagent serve` around the time of the problem, the tool rows of the chat, and
the entry in the audit log. Remove credentials and host data before you share them, and open an issue at
[github.com/diyagharte2610/KernelAgent](https://github.com/diyagharte2610/KernelAgent/issues).
