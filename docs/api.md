# API

The web UI and the terminal client use this HTTP API; anything they do, a script can do. All paths start with
`/api`. Bodies and answers are JSON unless stated otherwise.

Set `ENGINE_API_DOCS=true` to serve a generated reference with every field at `/docs`.

## Authentication

Send `Authorization: Bearer <token>` with every request. Only `GET /api/health` and the sign-in routes work
without it.

| Token | Rights | Use it for |
|---|---|---|
| The engine token (`data/api_token`) | All rights in the first organisation | Setup, automation by whoever runs the installation |
| An account's access token | The role of that account | Everything else; the audit log then names the person |

Sign in with an account:

```bash
curl -s https://syspilot.example.internal/api/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email": "ada@example.com", "password": "..."}'
# → {"token": "...", "user": {...}, ...}
```

An access token lives 15 minutes by default (`ENGINE_ACCESS_MINUTES`). The browser renews it with a refresh
cookie; a script signs in again, or uses the engine token.

Every route checks the caller's role. A request the role does not allow answers `403`; an unknown or foreign
object answers `404`. Requests are limited per caller (`429` when exceeded).

## Health and status

| Route | Purpose |
|---|---|
| `GET /api/health` | `{"status": "ok", "version": "…"}`. No credentials |
| `GET /api/status` | What the engine is connected to: hosts, connectors, model, skills, documentation |

## Chats

| Route | Purpose |
|---|---|
| `GET /api/sessions` | Your chats |
| `POST /api/sessions` | Create a chat. Answers its `id` |
| `GET /api/sessions/{id}` | A chat with its messages |
| `PATCH /api/sessions/{id}` | Rename: `{"title": "…"}` |
| `DELETE /api/sessions/{id}` | Delete the chat with its messages and reports |
| `POST /api/sessions/{id}/chat` | Send a message. The answer is a stream (below) |
| `POST /api/sessions/{id}/suggestions` | Three follow-up questions for the last answer |

### Sending a message

```bash
curl -N https://syspilot.example.internal/api/sessions/$SID/chat \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"message": "Which hosts need a reboot?"}'
```

Body: `message` (up to 20,000 characters) and optionally `replace_from`, the id of an earlier message of yours:
the chat is cut back to that message first (an edit, or the same text for a new answer).

The answer is a stream of server-sent events. Each `data:` line is a JSON object with a `type`:

| Type | Meaning |
|---|---|
| `start` | The turn began; carries the id of your stored message |
| `delta` | A piece of the answer as it is written |
| `text` | The complete text of one reply of the model |
| `tool_call` | The agent calls a tool: `name`, `arguments` |
| `tool_result` | The result: `name`, `output`, `meta` |
| `event` | Something the engine did, such as a recalled incident or a compacted chat |
| `error` | The turn failed; `message` says why |
| `done` | The turn ended, with its statistics |

`meta` on a `tool_result` tells a client what to show:

| Key | Meaning |
|---|---|
| `approval_id` | A plan was proposed and waits under that id |
| `host_request` | The agent asks to connect a host: `address`, `name`, `reason` |
| `chart` | Chart data picked from a metrics result |
| `report` | A report was saved: `id`, `title`, `hosts` |
| `error`, `refused` | The call failed or was refused by a rule |

A proxy in front of the engine must not buffer this route.

## Plans and approvals

| Route | Purpose |
|---|---|
| `GET /api/approvals` | Plans. Filter with `?status=pending` or `?session_id=…` |
| `GET /api/approvals/{id}` | One plan with its steps and results |
| `POST /api/approvals/{id}/approve` | Approve and execute. Body `{"acknowledge_risk": true}` is required for a high-risk plan |
| `POST /api/approvals/{id}/reject` | Reject. Optional `{"note": "…"}` |
| `POST /api/approvals/{id}/rollback` | Roll back an executed plan |

Approving a low or medium risk plan needs the operator role, a high-risk plan the admin role.

## Reports

| Route | Purpose |
|---|---|
| `GET /api/reports` | Reports of the chats you can see, newest first |
| `GET /api/reports/{id}?format=md` | The report as Markdown (the default) |
| `GET /api/reports/{id}?format=pdf` | The report as PDF |

Both downloads are sent as attachments with a file name made from the title. Each download is written to the
audit log.

```bash
curl -s -H "Authorization: Bearer $TOKEN" -o rca.pdf \
  "https://syspilot.example.internal/api/reports/$RID?format=pdf"
```

## Scheduled tasks and notifications

| Route | Purpose |
|---|---|
| `GET /api/schedules`, `POST /api/schedules` | List; create |
| `PUT /api/schedules/{id}`, `DELETE /api/schedules/{id}` | Change; delete |
| `POST /api/schedules/{id}/run` | Run now |
| `GET /api/schedules/{id}/runs` | Past runs |
| `GET /api/channels`, `POST /api/channels` | Notification channels: list; create |
| `PUT /api/channels/{id}`, `DELETE /api/channels/{id}`, `POST /api/channels/{id}/test` | Change; delete; send a test |

## Connections

| Route | Purpose |
|---|---|
| `GET /api/hosts`, `POST /api/hosts` | Hosts: list; add |
| `PUT /api/hosts/{name}`, `DELETE /api/hosts/{name}` | Change; remove |
| `POST /api/hosts/{name}/test` | Log in and report host name, kernel and operating system |
| `POST /api/hosts/{name}/forget-key` | Clear the pinned host key |
| `GET /api/mcp`, `POST /api/mcp` | Connectors: list with tools and state; add |
| `PUT /api/mcp/{name}`, `DELETE /api/mcp/{name}` | Change; remove |
| `POST /api/mcp/refresh` | Connect again and re-read the tool lists |
| `GET /api/connections` | Sign-in methods and the engine's public SSH key |
| `POST /api/inventory/reload` | Re-read the inventory file |

Secrets are write-only: they are accepted when saving and never returned.

## Model providers

| Route | Purpose |
|---|---|
| `GET /api/llm`, `POST /api/llm` | List; add |
| `PUT /api/llm/{id}`, `DELETE /api/llm/{id}` | Change; remove |
| `POST /api/llm/{id}/test` | Send a one-line prompt and return the reply |
| `POST /api/llm/{id}/default` | Make it the default |
| `GET /api/llm/{id}/models` | Models the endpoint offers |

## Knowledge and memory

| Route | Purpose |
|---|---|
| `GET /api/skills`, `GET /api/skills/{name}` | List; read one |
| `POST /api/skills`, `DELETE /api/skills/{name}` | Save; remove one of yours or a learned one |
| `GET /api/skills/template`, `POST /api/skills/check` | A starting template; validate without saving |
| `GET /api/kb/search?q=…`, `GET /api/kb/status` | Search the documentation index; what is indexed |
| `GET /api/incidents?q=…`, `DELETE /api/incidents/{id}` | Incident memory: search; delete a record |
| `GET /api/memory`, `PUT /api/memory`, `PUT /api/memory/personal` | Notes of the organisation; your own |

## Accounts

Under `/api/auth`:

| Route | Purpose |
|---|---|
| `GET /config` | Which sign-in methods are on |
| `POST /login`, `POST /google` | Sign in with a password; with a Google ID token |
| `POST /refresh`, `POST /logout` | Renew the access token; sign out. Browser only: they act on the cookie and need the header `X-SysPilot-Client: web` |
| `POST /signup`, `POST /register` | Create an account with the engine token; register a new organisation (open sign-up) |
| `POST /verify`, `POST /verify/resend` | Confirm an email address |
| `POST /forgot`, `POST /reset` | Ask for and use a password reset link |
| `POST /invitation`, `POST /accept` | Look at and accept an invitation |
| `GET /me`, `PATCH /me` | Your account; name, theme, time zone |
| `POST /password`, `POST /email` | Change password; change email address |
| `POST /google/link`, `DELETE /google/link` | Link and unlink Google |
| `GET /sessions`, `DELETE /sessions/{id}` | Browsers that are signed in; sign one out |

## Organisation and installation

| Route | Purpose |
|---|---|
| `GET /api/users`, `POST /api/users` | Members: list; create |
| `PATCH /api/users/{id}`, `DELETE /api/users/{id}` | Change role or switch off; remove |
| `POST /api/users/{id}/recover`, `DELETE /api/users/{id}/sessions` | A link to set a new password; sign out everywhere |
| `POST /api/invites`, `DELETE /api/invites/{id}` | Invite; withdraw |
| `GET /api/org`, `PUT /api/org` | The organisation: name and retention |
| `GET /api/audit`, `GET /api/audit/verify` | The audit log; a check of its hash chain |
| `GET /api/platform`, `PUT /api/platform/site`, `PUT /api/platform/google` | The installation: public address; Google |
| `PUT /api/platform/mail`, `DELETE /api/platform/mail`, `POST /api/platform/mail/test` | Mail server |
| `PATCH /api/platform/orgs/{id}`, `DELETE /api/platform/orgs/{id}` | An organisation: access to private addresses; delete |

## Example: ask a question and wait for a plan

```bash
BASE=https://syspilot.example.internal
TOKEN=$(cat data/api_token)                     # or an access token from /api/auth/login
SID=$(curl -s -X POST $BASE/api/sessions -H "Authorization: Bearer $TOKEN" \
        -H 'Content-Type: application/json' -d '{}' | python3 -c 'import sys,json; print(json.load(sys.stdin)["id"])')

curl -sN $BASE/api/sessions/$SID/chat -H "Authorization: Bearer $TOKEN" \
     -H 'Content-Type: application/json' -d '{"message": "Restart chronyd on app-03"}'

curl -s "$BASE/api/approvals?status=pending&session_id=$SID" -H "Authorization: Bearer $TOKEN"
```

The plan stays pending until a person approves it in the UI, with `./syspilot approvals approve <id>`, or with
`POST /api/approvals/{id}/approve`.

## Errors

| Status | Meaning |
|---|---|
| `400`, `422` | The request is malformed or a value is not accepted; `detail` says which |
| `401` | No valid token |
| `403` | The role does not allow this |
| `404` | Not found, or not visible to the caller |
| `409` | The object is in a state that does not allow this, such as a name that exists already or a task that is running |
| `429` | Too many requests |
