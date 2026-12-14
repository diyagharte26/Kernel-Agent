# SysPilot Engine documentation

SysPilot Engine is an operations agent for SAP and Linux fleets on the SUSE stack. You ask in a chat; the agent
reads from your monitoring and management systems and from the hosts, and proposes changes as plans that a person
approves.

| Document | Read it when you want to |
|---|---|
| [Features](features.md) | Know what the product does and what it leaves out |
| [Getting started](getting-started.md) | Run it for the first time and ask the first question |
| [Deployment](deployment.md) | Install it for a team: Docker Compose or Kubernetes, database, TLS, backup, upgrade |
| [Configuration](configuration.md) | Look up an environment variable, a Compose or Helm setting, or a file in the data folder |
| [User guide](user-guide.md) | Work with the agent: chat, approvals, root cause reports, scheduled tasks, the terminal client |
| [Administration](administration.md) | Manage accounts, hosts, connectors, model providers, skills, notifications and the audit log |
| [Security](security.md) | Understand what the agent may do, how changes are kept safe, and what remains your job |
| [API](api.md) | Call the engine from a script or another system |
| [Troubleshooting](troubleshooting.md) | Find out why something does not start, connect or answer as expected |
| [Architecture](ARCHITECTURE.md) | Understand the components, the agent loop and the approval workflow in the code |

## Where to start

- **Trying it on your own machine:** [Getting started](getting-started.md).
- **Installing it for a team:** [Deployment](deployment.md), then [Administration](administration.md).
- **Using an installation somebody else runs:** [User guide](user-guide.md).
- **Reviewing it before it may touch your fleet:** [Security](security.md), then [Architecture](ARCHITECTURE.md).

## Terms used in these documents

| Term | Meaning |
|---|---|
| Engine | The server: the API, the agent and the web UI it serves. One process |
| Agent | The loop that sends your message and tool results to the model until it answers |
| Connector | An MCP server the agent may query: Trento, SUSE Multi-Linux Manager, Prometheus, Loki, or one you add |
| Host | A machine the engine has a login for and can reach over SSH |
| Skill | A runbook (`SKILL.md`) the agent loads when a task matches |
| Plan | A proposed change: hosts, steps, and for each step a command, a rollback and a verification |
| Approval | A person's decision on a plan. Nothing is changed on a host without one |
| Organisation | A tenant. Organisations share nothing with each other |
| Engine token | The installation's master credential, in `data/api_token`. For setup, the CLI and recovery |
