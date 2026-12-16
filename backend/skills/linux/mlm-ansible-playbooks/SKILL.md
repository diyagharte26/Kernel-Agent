---
name: mlm-ansible-playbooks
description: Run an Ansible playbook on managed hosts through SUSE Multi-Linux Manager's API - find the control node and the playbook, read it, run it in test mode (check mode) first, show what it would change, then run it for real with approval and follow the result per host. Use when the operator asks to run, apply or test an Ansible playbook, or to change hosts "with Ansible".
version: 1.0.0
license: Apache-2.0
metadata:
  kernelagent:
    category: linux
    tags: [mlm, ansible, playbook, automation, uyuni, api]
---
# Ansible playbooks through Multi-Linux Manager

Multi-Linux Manager runs playbooks on an **Ansible control node**: a managed client with the Ansible control node
system type. Playbooks live in a *playbook directory* registered on that node, and they run against an
inventory file on the same node. KernelAgent never runs `ansible-playbook` itself over SSH for this: the run goes
through the Multi-Linux Manager API, so it is scheduled, logged and visible in Multi-Linux Manager like any other
action.

This needs the Multi-Linux Manager API under Settings, Connectors (address, user, password). Without it, say so
and stop.

## Diagnose

All of this reads; call it with `mlm_api_call`. Check every method and its parameters with `mlm_api_find` first:
names and parameters differ between versions.

```text
mlm_api_find "ansible"                                         # what this server offers
system.listSystems                                             # find the control node's system id (sid)
ansible.listAnsiblePaths       {"controlNodeId": <sid>}         # playbook and inventory directories: id, type, path
ansible.discoverPlaybooks      {"pathId": <playbook dir id>}    # the playbooks in a directory
ansible.fetchPlaybookContents  {"pathId": <id>, "playbookRelPath": "<file relative to the directory>"}
ansible.introspectInventory    {"pathId": <inventory dir id>}   # which hosts the inventory holds
```

Before proposing anything, know and state:

1. the control node (name and sid) and the full `playbookPath` (directory path + relative path);
2. the `inventoryPath` and which hosts it covers: a playbook with `hosts: all` changes every one of them;
3. what the playbook does, task by task, from its contents. Name any task that restarts a service, reboots,
   removes packages or edits files that a cluster or SAP system depends on.

If no control node or playbook directory exists, say so and point to the documentation below; do not create one
unasked (`ansible.createAnsiblePath` is a change and goes through an action plan like any other).

## Interpret

- **Test mode** is Ansible's check mode: tasks report what they *would* change. A task with `check_mode: false`
  still runs for real, and a task that depends on an earlier change can fail in check mode although the real run
  would succeed. Read the playbook for `check_mode: false` and say so before the test run.
- The engine follows the scheduled action: `schedule.listCompletedSystems` / `listFailedSystems` /
  `listInProgressSystems` with the action id. The playbook's output per system is in the action's event details
  (`system.getEventDetails` with the control node's sid and the action id as `eid`); the plan's outcome already
  includes it.
- In the output, `changed=N` in the PLAY RECAP is what would change (test mode) or what changed (real run);
  `failed=N` or `unreachable=N` above 0 is a failure for that host.

## Remediation patterns

Two action plans, in this order, each with `propose_action` (target `mlm`).

**1. Test run** (risk medium):

```text
method: ansible.schedulePlaybook
params: {"playbookPath": "<full path>", "inventoryPath": "<full path>", "controlNodeId": <sid>,
         "earliestOccurrence": "<now, ISO 8601 with time zone>", "testMode": true}
rollback_method: schedule.cancelActions   rollback_params: {"actionIds": "$action_ids"}
```

When it is applied, summarise for the operator what the playbook *would* change on which host, quoting the
output, and ask whether to run it for real.

**2. Real run** (risk high), only when the operator asks for it after seeing the test result: the same step
with `"testMode": false`. KernelAgent refuses the real run unless the same playbook on the same control node
had an applied test run in this chat without a failed system. The approval shows the playbook's contents.

There is no automatic undo for what a playbook changed. If the hosts are Btrfs SLES with snapper, propose a
snapshot first or name the snapshot to roll back to (`system.provisioning.snapshot.listSnapshots`); otherwise
say plainly that the change cannot be rolled back by KernelAgent.

Schedule for later by giving a future `earliestOccurrence`; KernelAgent then records the action id and does not
wait. Follow it later with `schedule.listInProgressSystems`.

## Never

- Never run a playbook for real without the test run and the operator's go-ahead after seeing its result.
- Never guess a path, an id or a parameter name: list them with the read methods above.
- Never run a playbook against an inventory you have not looked at, and never widen `--limit`/`hosts` beyond
  what the operator asked for. If the inventory holds more hosts than they named, say so and stop.
- Never pass passwords or vault secrets in `extraVars`: they would be stored with the plan. Use Ansible Vault on
  the control node instead.
- Never run cluster or SAP HANA changes this way without the maintenance steps the matching skill describes.

## Documentation

- https://documentation.suse.com/multi-linux-manager/5.1/en/docs/administration/ansible-integration.html
- https://documentation.suse.com/multi-linux-manager/5.1/en/docs/administration/ansible-setup-control-node.html
- https://www.uyuni-project.org/uyuni-docs-api/uyuni/api/ansible.html
- https://www.uyuni-project.org/uyuni-docs-api/uyuni/api/schedule.html
- https://www.uyuni-project.org/uyuni-docs-api/uyuni/api/system.provisioning.snapshot.html
