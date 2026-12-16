---
name: pacemaker-cluster-triage
description: Triage a SUSE Linux Enterprise High Availability cluster (Pacemaker, Corosync, SBD) - failed resource actions, a node that is offline, standby or unclean, fencing/STONITH history, SBD device and watchdog state, quorum and corosync ring problems, and leftover maintenance or unmanaged flags. Use for any "cluster is unhealthy / resource failed / node got fenced" question.
version: 1.0.0
license: Apache-2.0
metadata:
  kernelagent:
    category: sap
    tags: [pacemaker, corosync, sbd, stonith, cluster, ha, fencing]
---
# Pacemaker cluster triage

Run every command on **all** cluster nodes unless noted (`hosts: ["tag:cluster"]` or the node names). A cluster
problem is usually visible as a difference between nodes.

## Diagnose

State:

```bash
crm_mon -1 -r -f -A
crm status
crm configure show
crm_verify -L -V
```

Membership, quorum, fencing:

```bash
corosync-cfgtool -s
corosync-quorumtool -s
stonith_admin -H '*'
grep -E '^SBD_' /etc/sysconfig/sbd
systemctl status pacemaker corosync sbd --no-pager
chronyc tracking
```

For each device listed in `SBD_DEVICE`:

```bash
sbd -d {sbd_device} list
sbd -d {sbd_device} dump
```

What happened:

```bash
journalctl -u pacemaker -u corosync -u sbd --since "-3h" --no-pager | grep -iE 'error|warn|fence|stonith|quorum|token|unclean|fail' | tail -120
journalctl -b -1 -n 80 --no-pager
```

(`journalctl -b -1` shows the end of the previous boot: what the node logged right before it was fenced or rebooted.)

## Interpret

- **Failed Resource Actions** in `crm_mon`: note resource, node, operation, exit reason and time. A fail count at
  the `migration-threshold` bans the resource from that node until it is cleaned up. Find the cause in the journal
  (and in the application: for HANA load `hana-system-replication`) before cleaning up.
- **Node `UNCLEAN (offline)`**: the cluster could not confirm the node is down; fencing is pending or failed.
  Check `stonith_admin -H`, the SBD device from the surviving node, and whether the node is really off.
- **Node `standby`** or **resources `unmanaged` / `maintenance`**: someone set a maintenance flag
  (`crm configure show | grep -iE 'maintenance|standby|is-managed'`). Ask before clearing it; it may be intended.
- **`sbd list`** should show every node with `clear`. A `reset`/`off` message left on a slot means the node was
  fenced and the slot was not cleared; pacemaker will not start on that node until it is
  (`SBD_STARTMODE=clean`).
- **Quorum**: a two-node cluster needs `two_node: 1` (and normally `wait_for_all`). `corosync-cfgtool -s` must
  show every ring/link connected on both nodes; one faulty link is a network problem, not a cluster bug.
- **Time**: `chronyc tracking` offsets of more than a second between nodes make logs misleading and can upset
  the cluster; report it.

## Remediation patterns

| Situation (cause already understood and fixed) | Step | Rollback | Verify |
|---|---|---|---|
| Failed action / fail count left on a resource | `crm resource cleanup {resource} {node}` | not needed | `! crm_mon -1 -f \| grep -q 'Failed Resource Actions'` |
| Node left in standby | `crm node online {node}` | `crm node standby {node}` | `! crm_mon -1 \| grep -qi 'standby'` |
| Node left in maintenance | `crm node ready {node}` | `crm node maintenance {node}` | `! crm_mon -1 \| grep -qi 'maintenance'` |
| Cluster-wide maintenance left on | `crm maintenance off` | `crm maintenance on` | `! crm configure show \| grep -q 'maintenance-mode=true'` |
| Resource left unmanaged | `crm resource maintenance {resource} off` | `crm resource maintenance {resource} on` | `crm_mon -1 -r \| grep -v unmanaged \| grep -q {resource}` |
| SBD slot not cleared after fencing, node otherwise healthy | `sbd -d {sbd_device} message {node} clear` | not needed | `sbd -d {sbd_device} list \| grep {node} \| grep -q clear` |
| Cluster stack stopped on a healthy node | `crm cluster start` | `crm cluster stop` | `crm_mon -1 \| grep -q 'Online:.*{node}'` (timeout 600) |

Rules for these plans:

- Risk is at least medium; high when the action can trigger a resource start, stop or move (cleanup on a HANA
  resource, bringing a node online, leaving maintenance).
- Before bringing a fenced HANA node back (`crm cluster start`, clearing its SBD slot), check with
  `hana-system-replication` whether it must first be registered as secondary. Starting a former primary
  unregistered creates a dual-primary risk.
- Before leaving any maintenance mode, the resource state must match what the cluster expects
  (`crm resource refresh {resource}` first for HANA after manual work).
- Cluster configuration changes (`crm configure ...`) are beyond triage: look up the documented procedure with
  `kb_search` (product `sle-ha`), back up with a first step `crm configure save /root/cib-backup-$(date +%F-%H%M).crm`,
  and explain the change line by line in the plan summary.

## Never

- Never set `stonith-enabled=false` or remove a fencing resource to get resources running.
- Never clean up a failed resource without knowing why it failed; the cluster will start it again immediately.
- Never restart pacemaker or corosync on more than one node at a time.
- Never use `systemctl stop/restart` on a service that is a cluster resource.

## Documentation

- HA Administration Guide: https://documentation.suse.com/sle-ha/15-SP7/single-html/SLE-HA-administration/
- `kb_search` (product `sle-ha`): "maintenance mode options", "SBD stonith fencing", "cleanup failed resource",
  "corosync two_node quorum".
