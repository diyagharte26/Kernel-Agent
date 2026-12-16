# KernelAgent documentation

KernelAgent is an operations agent for SAP and Linux fleets on the SUSE stack. It runs on your own machine. You
ask in a chat; the agent reads from your monitoring and management systems and from the hosts, and proposes changes
as plans that you approve before anything runs. A role profile turns it into a specialist for one job, such as root
cause analysis or patching. A short demo is in [media/kernelagent-demo.mp4](media/kernelagent-demo.mp4).

| Document | Read it when you want to |
|---|---|
| [Features](features.md) | Know what the product does and what it leaves out |
| [Getting started](getting-started.md) | Install it, start it and ask the first question |
| [Configuration](configuration.md) | Look up an environment variable or a file in `~/.kernelagent` |
| [User guide](user-guide.md) | Work with the agent: chat, role profiles, approvals, root cause reports, scheduled tasks, the terminal client |
| [Administration](administration.md) | Set up models, hosts, connectors, role profiles, skills, notifications, retention, backup and the audit log |
| [Security](security.md) | Understand what the agent may do, how changes are kept safe, and what remains your job |
| [API](api.md) | Call KernelAgent from a script |
| [Troubleshooting](troubleshooting.md) | Find out why something does not start, connect or answer as expected |
| [Architecture](ARCHITECTURE.md) | Understand the components, the agent loop, profile enforcement and the approval workflow in the code |

## Where to start

- **Trying it for the first time:** [Getting started](getting-started.md), then the [User guide](user-guide.md).
- **Connecting your fleet and tailoring the agent:** [Administration](administration.md).
- **Reviewing it before it may touch your fleet:** [Security](security.md), then [Architecture](ARCHITECTURE.md).

## Terms used in these documents

| Term | Meaning |
|---|---|
| KernelAgent | The program: server, agent, web UI and terminal client in one process. `kernelagent serve` runs it |
| Agent | The loop that sends your message and tool results to the model until it answers |
| Role profile | A job description for the agent (`rca-investigator`, `patch-manager`, …): instructions, runbooks to load first, and tool limits that KernelAgent enforces |
| Connector | An MCP server the agent may query: Trento, SUSE Multi-Linux Manager, Prometheus, Loki, or one you add |
| Host | A machine KernelAgent has a login for and can reach over SSH |
| Skill | A runbook (`SKILL.md`) the agent loads when a task matches |
| Plan | A proposed change: hosts, steps, and for each step a command, a rollback and a verification |
| Approval | Your decision on a plan. Nothing is changed on a host without one |
| Local token | The credential for the API and the web UI, in `~/.kernelagent/api_token` |
| Data folder | `~/.kernelagent` (or `KERNELAGENT_HOME`): the database, keys, token, your profiles and skills |
