---
name: hana-cluster-maintenance
description: Plan and run planned maintenance on a SUSE HANA system replication cluster without causing a fail-over or fencing - patching or rebooting cluster nodes one at a time, HANA maintenance with the resources in maintenance mode, and a planned primary/secondary role swap. Use whenever a change will restart HANA, Pacemaker or a cluster node.
version: 1.0.0
license: Apache-2.0
metadata:
  kernelagent:
    category: sap
    tags: [sap, hana, pacemaker, maintenance, patching, reboot, takeover]
---
# Planned maintenance on a HANA cluster

The rule from the SUSE documentation: **the cluster must not be actively managing a node while its software is
being changed.** Updating packages or stopping HANA under an active cluster leads to fail-over or fencing.
Work on one node at a time, secondary first, and prove the cluster is healthy again before touching the next.

## Diagnose

Establish the starting point; all of it must be clean before any maintenance plan is proposed.

```bash
SAPHanaSR-showAttr
crm_mon -1 -r -f
crm configure show | grep -E 'maintenance|stonith-enabled|AUTOMATED_REGISTER'
corosync-quorumtool -s
su - {sid}adm -c "HDBSettings.sh systemReplicationStatus.py"
zypper --non-interactive patch-check
zypper --non-interactive lu | grep -iE 'pacemaker|corosync|sbd|crmsh|SAPHanaSR|resource-agents|kernel-default'
zypper needs-rebooting
```

## Interpret

- Go only if: both nodes online, no failed resource actions, secondary `SOK`, replication ACTIVE (exit 15), no
  leftover maintenance flags, fencing enabled.
- Decide which documented case applies (HA Administration Guide, "Updating software packages on cluster nodes"):
  - the update touches cluster packages (pacemaker, corosync, sbd, crmsh, resource agents) **or** needs a
    reboot (kernel) → stop the cluster stack on that node first: `crm cluster stop`, later `crm cluster start`;
  - neither applies → put only that node in maintenance: `crm node maintenance {node}`, later `crm node ready {node}`.
- Which node is secondary comes from `SAPHanaSR-showAttr` (`roles` `4:S:`). Patch the secondary first.

## Remediation patterns

Submit **one plan per node** (`hosts` = that node). Do not put both nodes in one plan: the operator must be able
to stop after the first node, and the second plan must be based on a fresh health check.

**A. Patch a node, no reboot and no cluster packages affected.** Risk high (package installation).

1. `crm node maintenance {node}` - rollback `crm node ready {node}` - verify `crm_mon -1 | grep -qi maintenance`
2. `zypper --non-interactive patch; rc=$?; [ $rc -eq 103 ] && { zypper --non-interactive patch; rc=$?; }; [ $rc -eq 0 ] || [ $rc -eq 102 ]`
   with plan `snapshot: if_available`, timeout 3600. (103 = zypper updated itself and must run again; 102 = done, reboot needed.)
3. `crm node ready {node}` - rollback `crm node maintenance {node}` - verify `! crm_mon -1 | grep -qi 'maintenance'`

After the plan: re-run the Diagnose block and wait for `SOK` before proposing the other node.

**B. Patch a node when cluster packages or the kernel are updated (reboot needed).** Risk high.

On the **secondary**:
1. `crm cluster stop` - rollback `crm cluster start` - verify `! systemctl is-active --quiet pacemaker`
   (the cluster stops the secondary HANA cleanly; the primary keeps running, replication shows SFAIL meanwhile).
2. the `zypper patch` step from pattern A, `snapshot: if_available`.
3. Reboot is a separate decision: ask the operator. If approved it is its own plan with the single step
   `systemctl reboot` (no rollback, risk high); after the host is back, a third plan runs `crm cluster start`
   and verifies with `crm_mon -1 -r` and `SAPHanaSR-showAttr | grep -q SOK` (timeout 1800).

For the **primary**, first move the primary role away so the reboot does not hit production: that is pattern C.
Then treat the node, now secondary, as above.

**C. Planned role swap (primary ↔ secondary).** Risk high; needs an agreed downtime window.
Look up the current procedure with `kb_search` ("Migrating an SAP HANA primary", product `sbp-sap`) and follow
the variant for the installed agent. The documented manual sequence is: set the multi-state resource to
maintenance → `HDB stop` on the primary → `hdbnsutil -sr_takeover` on the secondary → `hdbnsutil -sr_register`
on the former primary → `HDB start` there → wait until `SAPHanaSR-showAttr` shows both sides with `roles` starting
with 4 → `crm resource refresh <multi-state-resource>` → set the resource back to managed. Each of those is one
step with its own verify; the registration parameters come from the live configuration, never from examples.

**D. HANA-only maintenance (HANA revision update, parameter change needing restart).** Put the HANA multi-state
resource in maintenance (`crm resource maintenance {resource} on`, rollback `... off`), let the database team do
the work, then `crm resource refresh {resource}` and `crm resource maintenance {resource} off` once
`SAPHanaSR-showAttr` is clean.

## Rollback notes

- Every "enter maintenance" step has the matching "leave maintenance" command as its rollback, so an aborted plan
  never leaves the cluster unmanaged. Verify afterwards with `crm configure show | grep -i maintenance`.
- Package changes are undone by the snapper snapshot pair (`snapper undochange`), which the engine runs on
  rollback. A kernel that is already booted cannot be undone this way; see `snapper-rollback`.

## Never

- Never patch or reboot both nodes in the same plan or at the same time.
- Never start the next node while the secondary is not `SOK`.
- Never leave `maintenance-mode=true` or an unmanaged resource behind; a cluster in maintenance does not protect HANA.
- Never disable STONITH to get through a maintenance window.

## Documentation

- Updating software packages on cluster nodes: https://documentation.suse.com/sle-ha/15-SP7/single-html/SLE-HA-administration/#sec-ha-migration-update
- HANA SR best practice, Administration > Maintenance: https://documentation.suse.com/sbp/sap-15/single-html/SLES4SAP-hana-angi-perfopt-15/
