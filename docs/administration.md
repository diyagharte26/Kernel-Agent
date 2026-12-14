# Administration

This page is for admins and owners of an organisation, and for whoever runs the installation. Everything here is
under **Settings** in the web UI unless stated otherwise; most of it is also available in the terminal client and
the [API](api.md).

## Roles

An account belongs to one organisation and has one role in it.

| Role | May |
|---|---|
| Viewer | See status, hosts, plans, incidents and the results of scheduled tasks |
| Operator | Also chat with the agent, schedule tasks, propose plans, and approve or roll back plans of low and medium risk |
| Admin | Also approve high-risk plans and manage model providers, hosts, connectors, skills, notifications, members and the audit log |
| Owner | Also change the organisation itself |

The agent has no rights of its own. A chat turn runs with the rights of the person who sent the message, and a
scheduled task with those of its owner at the moment it runs. Permissions are checked in the backend on every
request and every tool call.

Whoever runs the installation is in addition a **platform administrator**: mail server, Google sign-in, public
address and the list of organisations.

## The engine token

The engine token (`data/api_token`) has all rights in the first organisation. Use it for setting up, for the
terminal client and for getting back in. People should use accounts, so that the audit log names them.

- A sign-in link with the token: `./syspilot open` (in a container: `syspilot open --no-browser`).
- To replace the token: delete `data/api_token` and restart the engine.

## Members

**Settings → Members.**

| Way | How |
|---|---|
| Invite | Enter an address and a role. With a mail server the invitation is mailed; without one, copy the link and pass it on. The link works once, for 7 days, and the person chooses their own password |
| Create account | Enter an email address or user name, a name, a role and a first password, which the person can change after signing in |
| Google | Somebody signs in with an address or domain listed in `ENGINE_GOOGLE_ALLOWED` |
| Open sign-up | With `ENGINE_OPEN_SIGNUP=true`, anybody who confirms an address founds a *new* organisation, with no access to the others and none to private network addresses |

For each member you can change the role, switch the account off, sign out their browsers, reset the password
(a link to set a new one, mailed or to pass on) and remove the account.
Nobody can manage an account above their own level, and the last owner cannot be removed. A changed role or a
disabled account takes effect at the next request.

## Sign-in and mail

**Settings → Sign-in and mail** (platform administrator).

- **Public address.** The address people open. Links in mails start with it.
- **Mail server.** SMTP settings, with a test button. Needed for confirming an address, password resets, mailed
  invitations and mailed reports. Without mail, an admin copies invitation and recovery links by hand.
- **Google.** Create an OAuth client ID of type *Web application* in the Google Cloud console, add the address
  people open to its *Authorised JavaScript origins*, and enter the client ID. Google accepts `https://` addresses
  with a domain name and `http://localhost`, not a plain IP address. There is no client secret.

## Model providers

**Settings → Model providers**, or `./syspilot model list|add|test|default|remove`.

| API type | Works with | Base URL example |
|---|---|---|
| OpenAI-compatible | OpenAI, OpenRouter, Ollama, vLLM, LiteLLM, SUSE AI, Mistral, any gateway that speaks `/chat/completions` | `http://localhost:11434/v1` |
| Anthropic | Claude models through the Messages API | `https://api.anthropic.com` |

- The model must support **tool calling**. **Save and test** sends a one-line prompt and shows the reply.
- One provider is the **default** and answers all chats. Others can be marked as a **reserve**: when the default
  has an outage, hits a limit or refuses its key, the next one takes over for that turn and the chat says so.
- Set a provider's **context size** if it is not the assumed 110,000 tokens; long chats are compacted against it.
- The API key is stored encrypted and never returned.

**Choosing a model.** The agent's judgement is the model's. A small model mixes up similar machine names and
states guesses as findings more often; the engine catches some of this (it refuses checks on the wrong machine
and reviews reports), but not all. Use the most capable model you are allowed to send your data to.

**Data.** Command output and query results from your fleet are sent to the model you configure. For sensitive
landscapes that usually means a self-hosted endpoint.

## Hosts

**Settings → Hosts**, or `./syspilot hosts list|add|test|remove|key`.

| Sign-in method | What you provide |
|---|---|
| Engine key (recommended) | Nothing secret. Each organisation has its own ed25519 key pair. Settings shows a one-line command that adds the public key to `authorized_keys`; run it on the host as the login user. To revoke access, delete that line |
| Password | The login password, stored encrypted |
| Private key | An unencrypted OpenSSH or PEM key pasted into the form, stored encrypted |
| Key file | A path on the engine host |
| SSH agent | Nothing; the engine user's agent or default keys are used |

- **Save and test** logs in and shows the host name, kernel and operating system.
- A non-root login can run commands through passwordless sudo.
- **Tags** group hosts (`tag:prod`). The agent addresses hosts only by the names you give them.
- **Host keys** are pinned on first contact. A changed key is refused until an admin clears it with **Forget
  host key** on the host.
- A host can also be connected from a chat: when the agent needs a machine it has no login for, it shows a form.
  The address in that form comes from your systems management connector when it knows the machine.

You do not have to add every machine. Fleet-wide questions are answered from the connectors.

## Connectors

**Settings → Connectors** (also the **Connectors** page), or `./syspilot mcp list|add|remove|refresh`.

Connectors are MCP servers. **Trento**, **SUSE Multi-Linux Manager** (`mlm`), **Prometheus** and **Loki** are part
of every installation: they are always listed and need only an address. **Add a connector** adds any other server
that speaks MCP over Streamable HTTP: a name, the URL and, if needed, a bearer token.

**Which tools the agent gets.** The engine lists each server's tools and gives the agent the read-only ones.

| A tool is given to the agent when | Example |
|---|---|
| The server marks it read-only | Most list and get tools |
| It is a query on a metrics or logs connector | A Prometheus or Loki query tool |
| You named it under "Also allow" | A tool-name pattern of your choice |

Everything else is shown as **withheld**. "Never allow" withholds a tool that would otherwise be given. Connector
tools run without approval, so only allow tools that do not change anything.

**Descriptions matter.** Give each connector a description: it is what the agent reads to decide which one to
ask, and how the engine recognises a metrics or logs connector.

**What the engine finds out by itself.** For metrics and logs connectors the engine asks which labels, machines
and metric families they hold and tells the agent, refreshed every ten minutes. You do not configure label names.

**State.** At the start of every turn the engine checks which connectors answer. One that was down is tried again
after 20 seconds. **Reconnect all** connects again and re-reads the tool lists.

Changing a connector's address means entering its secret again, so a stored token is never sent to a new place.

## Skills

**Skills** page, or `./syspilot skills list|show|new|add|remove`.

- **New skill.** Start from the template or load a `SKILL.md` file, press **Check**, then save.
- **Customise** a built-in skill: your copy is used instead of the original. Delete the copy to go back.
- **Files.** Drop a folder with a `SKILL.md` into `data/skills/` and restart.
- **Learned skills** were written by the agent after finished work. They are marked "learned" and can be deleted.

A skill is YAML frontmatter plus Markdown with the sections **Diagnose**, **Interpret**, **Remediation
patterns**, **Never** and **Documentation**, limited to 24,000 characters. **Check** tells you which commands in
`## Diagnose` the read-only policy would refuse. That is advice: the skill is saved, but the agent cannot run those
commands on its own and proposes them as plan steps instead.

## Notifications

**Settings → Notifications.** Add channels for the results of scheduled tasks: email addresses (needs the mail
server) or a Microsoft Teams webhook. Each channel has a test button.

## Knowledge and memory

- **Notes** (Settings → Notes): the organisation's facts about its environment, limited to 3,000 characters. When
  the notes are full the agent has to merge or remove entries; nothing is dropped silently.
- **Incident memory**: browse and delete records. Delete a record when it would mislead later chats.
- **Documentation** (Settings → Documentation): what is indexed.

Review what appears under Skills and Incident memory from time to time: it steers later answers.

## Organisation and retention

**Settings → Organisation** (owner).

| Setting | Default | Meaning |
|---|---|---|
| Name | | The organisation's name |
| Tool output | 30 days | After this, old tool output in chats is cut to a few lines |
| Chats | kept | Days after which chats are deleted; 0 keeps them until you delete them |
| Audit log | 365 days | Entries older than this are deleted |

The last 50 runs of each scheduled task are kept.

## Audit log

**Settings → Audit log.** Sign-ins, configuration changes, agent runs, every command the agent ran and every
decision on a plan. Entries are append-only and hash-chained; **Verify the log** recomputes the chain and reports an
altered or removed entry.

The chain shows tampering. It does not stop somebody with full control of the database from rewriting all of it;
send the log elsewhere if you need that.

## Organisations

The platform administrator sees the list of organisations, decides for each whether it may connect to private
network addresses, and can delete one. Organisations share nothing: chats, hosts, connectors, model providers, memory, plans and audit log are separate.

## Routine work

| When | Do |
|---|---|
| Daily | Nothing. Check **Approvals** if your team uses scheduled tasks that propose plans |
| Weekly | Look at failed scheduled runs and at connectors shown as down |
| Monthly | Review learned skills, incident memory and members; verify the audit chain |
| Before an upgrade | Back up the database and the data volume together ([Deployment](deployment.md#backup-and-restore)) |
| When somebody leaves | Switch the account off or remove it; remove the engine key from hosts only they should have reached |
