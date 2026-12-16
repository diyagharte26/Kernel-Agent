# Getting started

This page takes you from download to a first answer. KernelAgent runs on your own machine (a laptop or an admin
box) and keeps everything it stores in `~/.kernelagent`.

## What you need

| Requirement | Why |
|---|---|
| Linux (x86_64 or arm64), macOS (Apple silicon or Intel) or Windows (x86_64) | The standalone binary. From source: Python 3.11 or newer |
| An LLM endpoint and key, with tool calling | The agent's model |
| Network access to your hosts (SSH) and connectors (HTTP) | What the agent reads from |
| Access to documentation.suse.com on first start | To build the local documentation index (optional) |

No database server, container runtime or Node is needed.

## 1. Install

### The binary

Download the archive for your platform from the
[latest release](https://github.com/diyagharte2610/KernelAgent/releases/latest). It holds one file with the
server, the terminal client, the web UI, the built-in skills and the built-in role profiles.

| Platform | File |
|---|---|
| Linux x86_64 | `kernelagent-<version>-linux-x86_64.tar.gz` |
| Linux arm64 | `kernelagent-<version>-linux-arm64.tar.gz` |
| macOS Apple silicon | `kernelagent-<version>-macos-arm64.tar.gz` |
| macOS Intel | `kernelagent-<version>-macos-x86_64.tar.gz` |
| Windows x86_64 | `kernelagent-<version>-windows-x86_64.zip` |

Each archive has a `.sha256` file next to it.

```bash
sha256sum -c kernelagent-*-linux-x86_64.tar.gz.sha256      # macOS: shasum -a 256 -c …
tar -xzf kernelagent-*-linux-x86_64.tar.gz
sudo mv kernelagent-*/kernelagent /usr/local/bin/
kernelagent --version
```

On macOS the binary is not signed. Before the first start, remove the quarantine flag:

```bash
xattr -d com.apple.quarantine /usr/local/bin/kernelagent
```

On Windows, unpack the zip and run `kernelagent.exe` from PowerShell.

### From source

```bash
git clone https://github.com/diyagharte2610/KernelAgent.git
cd KernelAgent
./run.sh            # creates .venv, installs the dependencies, starts KernelAgent
```

In a source checkout, `./kernelagent` at the top of the repository is the same program as the binary; use it
wherever these documents write `kernelagent`.

## 2. Start it

```bash
kernelagent serve
```

KernelAgent listens on `http://127.0.0.1:8010` and opens the web UI in your browser. The terminal shows the address,
the link to open, the data folder and what is connected:

```text
KernelAgent      http://127.0.0.1:8010
Open             http://127.0.0.1:8010/#token=…
Data             /home/you/.kernelagent
```

The link carries the local token, which is created on first start in `~/.kernelagent/api_token`. There is no
account and no sign-in: whoever has the token uses KernelAgent. If the browser did not open, or you open it later,
`kernelagent open` prints the link again (the server has to be running).

| Option | Effect |
|---|---|
| `--port 8020` | Listen on another port |
| `--host ADDRESS` | Listen on another address. Read [Security](security.md) first |
| `--no-browser` | Do not open the browser |

On the first start KernelAgent downloads and indexes the SUSE documentation in the background. This takes a few
minutes, once; the agent answers in the meantime.

## 3. Follow the guided setup

The web UI offers three steps. Each can be skipped and changed later under **Settings**.

1. **A model.** Pick a preset (Anthropic, OpenAI, OpenRouter, Ollama) or enter a base URL, a model name and a key,
   then **Save and test**.
2. **A host.** Enter a name and address and choose how KernelAgent logs in. The recommended way is KernelAgent's
   own SSH key: the UI shows a one-line command that you run on the host to authorise it.
3. **Connectors.** Enter the addresses of your Trento, SUSE Multi-Linux Manager, Prometheus and Loki MCP servers.

The same steps are available in a terminal with `kernelagent setup`.

You do not need a host to begin. With connectors alone the agent can answer fleet-wide questions from monitoring
and management data.

## 4. Pick a role and ask something

The start screen offers the role profiles. Pick one, such as **On-call SRE** or **RCA Investigator**, or start
without a role. The role holds for the whole chat; see [the user guide](user-guide.md#role-profiles).

Try these, in the web UI or with `kernelagent`:

| Question | What happens |
|---|---|
| "Which hosts need a reboot?" | A query to the systems management connector, or a read-only command on the connected hosts |
| "Show me CPU usage across the fleet for the last hour" | A Prometheus query, drawn as a chart |
| "Check the cluster logs of *host*" | A Loki query for that machine, summarised |
| "Do an RCA for *what happened* on *host* and give me the report" | An investigation that ends with a downloadable report |
| "Restart chronyd on *host*" | A plan that waits in **Approvals**. Nothing runs until you approve it |

In the terminal, `kernelagent chat -p rca-investigator` starts a chat in a role.

## 5. Approve a change

When the agent proposes a plan, a card appears in the chat and in **Approvals**. Open it, read every command, its
rollback and its verification, then approve or reject. The result is reported in the same chat.

## Everyday commands

| Command | What it does |
|---|---|
| `kernelagent serve` | Start KernelAgent and open the web UI |
| `kernelagent open` | Print the link with the token, and open it |
| `kernelagent` | Chat in the terminal (starts KernelAgent for the duration if it is not running) |
| `kernelagent chat -p NAME` | Chat in a role profile |
| `kernelagent profiles` | List the role profiles |
| `kernelagent status` | Show what KernelAgent is connected to |
| `kernelagent ingest` | Rebuild the documentation index |
| `kernelagent --help` | Every command |

From source, `./run.sh` has a few more:

| Command | What it does |
|---|---|
| `./run.sh` | Start KernelAgent (same as `./kernelagent serve`) |
| `./run.sh test` | Run the backend tests |
| `./run.sh ui` | Rebuild the web UI into `frontend/dist/` after changing `frontend/src/` (needs Node 20+) |
| `./run.sh ingest` | Rebuild the documentation index |
| `./run.sh binary` | Build the standalone binary into `dist/` with PyInstaller |
| `./run.sh setup` | Only create the virtualenv |

## Next

- [User guide](user-guide.md): everything you can do in the chat.
- [Administration](administration.md): models, hosts, connectors, role profiles and skills in detail.
- [Security](security.md): what to know before you connect production systems.
