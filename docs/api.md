# API

The web UI and the terminal client use this HTTP API; anything they do, a script can do. All paths start with
`/api`. Bodies and answers are JSON unless stated otherwise. The examples assume KernelAgent runs on the default
address, `http://127.0.0.1:8010`.

Set `KERNELAGENT_API_DOCS=true` to serve a generated reference with every field at `/docs`.

## Authentication

Send the local token with every request:

```bash
TOKEN=$(cat ~/.kernelagent/api_token)
curl -s -H "Authorization: Bearer $TOKEN" http://127.0.0.1:8010/api/status
```

Only `GET /api/health` works without it. There are no accounts and no sessions: the token is the only credential,
and it has every right. A request without a valid token answers `401`; repeated wrong tokens from one address are
limited to 60 a minute.

Other limits: 300 requests a minute in total (`KERNELAGENT_RATE_LIMIT`), 30 chat messages a minute, and 1 MiB per
request body. A request from a web page of another site that would change something is refused with `403`.

## Health and status

| Route | Purpose |
|---|---|
| `GET /api/health` | `{"status": "ok", "version": "…"}`. No token needed |
| `GET /api/status` | What KernelAgent is connected to: model, hosts, connectors, skills, profiles, documentation, pending plans, incidents |

## Chats

| Route | Purpose |
|---|---|
| `GET /api/sessions` | All chats |
| `POST /api/sessions` | Create a chat. Optional body `{"profile": "rca-investigator"}`. Answers the chat with its `id` |
| `GET /api/sessions/{id}` | A chat with its messages and suggested follow-up questions |
| `PATCH /api/sessions/{id}` | Rename: `{"title": "…"}`. Change the role: `{"profile": "NAME"}`, or `{"profile": ""}` to remove it (`409` while the agent is answering) |
| `DELETE /api/sessions/{id}` | Delete the chat with its messages and reports |
| `POST /api/sessions/{id}/chat` | Send a message. The answer is a stream (below) |
| `POST /api/sessions/{id}/suggestions` | Three follow-up questions for the last answer |

An unknown profile name answers `422` with the names that exist.

### Sending a message

```bash
curl -N http://127.0.0.1:8010/api/sessions/$SID/chat \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"message": "Which hosts need a reboot?"}'
```

Body: `message` (up to 20,000 characters) and optionally `replace_from`, the id of an earlier message of yours:
the chat is cut back to that message first (an edit, or the same text for a new answer). A chat answers one message
at a time; a second one while the agent works answers `409`.

The answer is a stream of server-sent events. Each `data:` line is a JSON object with a `type`:

| Type | Meaning |
|---|---|
| `start` | The turn began; carries the id of your stored message |
| `delta` | A piece of the answer as it is written |
| `text` | The complete text of one reply of the model |
| `tool_call` | The agent calls a tool: `name`, `arguments` |
| `tool_result` | The result: `name`, `output`, `meta` |
| `event` | Something KernelAgent did, such as a recalled incident or a compacted chat |
| `error` | The turn failed; `message` says why |
| `done` | The turn ended, with its statistics |

`meta` on a `tool_result` tells a client what to show:

| Key | Meaning |
|---|---|
| `approval_id` | A plan was proposed and waits under that id |
| `host_request` | The agent asks to connect a host: `address`, `name`, `reason` |
| `chart` | Chart data picked from a metrics result |
| `report` | A report was saved: `id`, `title`, `hosts` |
| `error`, `refused` | The call failed, or was refused by a rule or by the chat's role profile |

## Role profiles

| Route | Purpose |
|---|---|
| `GET /api/profiles` | All profiles (built-in first), and `errors`: profile files that could not be loaded, by file name |
| `GET /api/profiles/{name}` | One profile with its full text, `missing_skills`, and whether it replaces a built-in one |
| `GET /api/profiles/template?name=…` | A starting file |
| `POST /api/profiles/check` | Validate `{"text": "…"}` without saving: the parsed profile, `missing_skills`, and the name it would replace |
| `POST /api/profiles` | Save `{"text": "…"}` as your profile, in `~/.kernelagent/profiles/NAME.md` |
| `DELETE /api/profiles/{name}` | Remove your profile. Answers `builtin_restored`: whether a built-in one of that name is used again. A built-in profile cannot be removed (`422`) |

A profile that is not valid answers `422` with what is wrong, for example `'name' must be lowercase letters,
digits and dashes (2-63 characters)`. The file format is in [Administration](administration.md#role-profiles).

## Plans and approvals

| Route | Purpose |
|---|---|
| `GET /api/approvals` | Plans. Filter with `?status=pending` or `?session_id=…` |
| `GET /api/approvals/{id}` | One plan with its steps and results |
| `POST /api/approvals/{id}/approve` | Approve and execute. Body `{"acknowledge_risk": true}` is required for a high-risk plan |
| `POST /api/approvals/{id}/reject` | Reject. Optional `{"note": "…"}` |
| `POST /api/approvals/{id}/rollback` | Roll back an executed plan |

A plan that is not pending, has expired, names a host that is gone, or is high risk without `acknowledge_risk`
answers `409` with the reason.

## Reports

| Route | Purpose |
|---|---|
| `GET /api/reports` | All reports, newest first |
| `GET /api/reports/{id}?format=md` | The report as Markdown (the default) |
| `GET /api/reports/{id}?format=pdf` | The report as PDF |

Both downloads are sent as attachments with a file name made from the title. Each download is written to the
audit log.

```bash
curl -s -H "Authorization: Bearer $TOKEN" -o rca.pdf \
  "http://127.0.0.1:8010/api/reports/$RID?format=pdf"
```

## Scheduled tasks and notifications

| Route | Purpose |
|---|---|
| `GET /api/schedules` | Tasks with their next three times, the templates, whether the scheduler runs, and the channels |
| `POST /api/schedules`, `PUT /api/schedules/{id}` | Create; change. Body: `name`, `task`, `profile`, `role` (extra instructions), `cron` or `run_at`, `timezone`, `channels`, `notify` (`always` or `findings`), `enabled` |
| `DELETE /api/schedules/{id}` | Delete |
| `POST /api/schedules/{id}/run` | Run now (`409` while a run is going) |
| `GET /api/schedules/{id}/runs` | The last 50 runs |
| `GET /api/channels`, `POST /api/channels` | Notification channels: list; create. Body: `name`, `kind` (`email` or `teams`), `to`, `webhook`, `on_approval` |
| `PUT /api/channels/{id}`, `DELETE /api/channels/{id}` | Change; delete |
| `POST /api/channels/{id}/test` | Send a test message |

## Connections

| Route | Purpose |
|---|---|
| `GET /api/hosts`, `POST /api/hosts` | Hosts: list; add |
| `PUT /api/hosts/{name}`, `DELETE /api/hosts/{name}` | Change; remove |
| `POST /api/hosts/{name}/test` | Log in and report host name, kernel and operating system |
| `POST /api/hosts/{name}/forget-key` | Clear the pinned host key |
| `GET /api/connections` | Login methods, KernelAgent's public SSH key and the command that authorises it, the inventory file |
| `POST /api/inventory/reload` | Re-read the inventory file |
| `GET /api/mcp`, `POST /api/mcp` | Connectors: list with tools and state; add |
| `PUT /api/mcp/{name}`, `DELETE /api/mcp/{name}` | Change; remove |
| `POST /api/mcp/refresh` | Connect again and re-read the tool lists |
| `GET /api/mlm`, `PUT /api/mlm` | Multi-Linux Manager API: address, user, whether a password and CA are stored, and the sign-in state; save (https only; `password` and `ca_pem` null keep the stored values) and sign in |
| `DELETE /api/mlm`, `POST /api/mlm/test` | Remove it with its password; sign in again and read the API version |

Secrets are write-only: they are accepted when saving and never returned.

## Model providers

| Route | Purpose |
|---|---|
| `GET /api/llm`, `POST /api/llm` | List; add |
| `PUT /api/llm/{id}`, `DELETE /api/llm/{id}` | Change; remove |
| `POST /api/llm/{id}/test` | Send a one-line prompt and return the reply |
| `POST /api/llm/{id}/default` | Make it the default |
| `GET /api/llm/{id}/models` | Models the endpoint offers |
| `POST /api/llm/models` | Models an endpoint offers before it is saved: `{kind, base_url, api_key?, provider_id?}`. A stored key is only sent to the server it was entered for |

## Knowledge and memory

| Route | Purpose |
|---|---|
| `GET /api/skills`, `GET /api/skills/{name}` | List; read one |
| `POST /api/skills`, `DELETE /api/skills/{name}` | Save `{"text": "…"}`; remove one of yours or a learned one |
| `GET /api/skills/template`, `POST /api/skills/check` | A starting template; validate without saving |
| `GET /api/kb/search?q=…`, `GET /api/kb/status` | Search the documentation index; what is indexed |
| `GET /api/incidents?q=…`, `DELETE /api/incidents/{id}` | Incident memory: list or search; delete a record |
| `GET /api/memory` | Both sets of notes and their limits |
| `PUT /api/memory`, `PUT /api/memory/personal` | Replace the notes about the environment; about you. Body `{"text": "…"}` |

## Settings and audit

| Route | Purpose |
|---|---|
| `GET /api/me`, `PATCH /api/me` | Your name and preferences: `name`, `theme`, `mode` (`light`, `dark`, `auto`), `timezone` |
| `GET /api/settings` | Retention, mail server (without its password), data folder, base URL, version |
| `PUT /api/settings/retention` | `tool_output_days`, `chat_days`, `audit_days` (0 keeps for ever) |
| `PUT /api/settings/mail`, `DELETE /api/settings/mail` | Mail server: `host`, `port`, `security` (`starttls`, `tls`, `none`), `user`, `sender`, `password`; remove it |
| `POST /api/settings/mail/test` | Send a test message to `{"to": "…"}` |
| `GET /api/audit?limit=…` | The newest audit entries (up to 1,000) |
| `GET /api/audit/verify` | Recompute the hash chain and report the first broken entry |

## Example: ask a question in a role and wait for a plan

```bash
BASE=http://127.0.0.1:8010
TOKEN=$(cat ~/.kernelagent/api_token)
SID=$(curl -s -X POST $BASE/api/sessions -H "Authorization: Bearer $TOKEN" \
        -H 'Content-Type: application/json' -d '{"profile": "oncall-sre"}' \
      | python3 -c 'import sys,json; print(json.load(sys.stdin)["id"])')

curl -sN $BASE/api/sessions/$SID/chat -H "Authorization: Bearer $TOKEN" \
     -H 'Content-Type: application/json' -d '{"message": "Restart chronyd on app-03"}'

curl -s "$BASE/api/approvals?status=pending&session_id=$SID" -H "Authorization: Bearer $TOKEN"
```

The plan stays pending until you approve it in the UI, with `kernelagent approvals approve <id>`, or with
`POST /api/approvals/{id}/approve`.

## Errors

Every error answers `{"detail": "…"}`.

| Status | Meaning |
|---|---|
| `401` | No valid token |
| `403` | A request from a page of another site |
| `404` | Not found |
| `409` | The object is in a state that does not allow this: a plan that is no longer pending, a chat that is answering, a task that is running |
| `413` | The request body is larger than 1 MiB |
| `422` | A value is not accepted, such as a profile, skill, schedule, address or connection; `detail` says which |
| `429` | Too many requests; `Retry-After` says when to try again |
