---
name: sap-ensa2-cluster
description: Check and troubleshoot an SAP S/4HANA or NetWeaver central services cluster on SUSE (ASCS/ERS with Enqueue Replication 2, sap-suse-cluster-connector, sapstartsrv resource agents) - ASCS or ERS not running, ERS on the wrong node, HA interface (halib) checks failing, lost enqueue replication.
version: 1.0.0
license: Apache-2.0
metadata:
  kernelagent:
    category: sap
    tags: [sap, s4hana, netweaver, ascs, ers, ensa2, pacemaker]
---
# SAP central services (ASCS/ERS, ENSA2) cluster

ASCS and ERS each have their own instance number and virtual host name. Find them with
`sap-landscape-discovery` (`/usr/sap/sapservices`, `ls /usr/sap/{SID}`) before running anything here.

## Diagnose

```bash
crm_mon -1 -r -f
crm configure show | grep -E 'SAPInstance|SAPStartSrv|IPaddr2|Filesystem|colocation|order|location|IS_ERS|priority'
cat /usr/sap/sapservices
rpm -q sap-suse-cluster-connector sapstartsrv-resource-agents resource-agents
df -h /sapmnt/{SID} /usr/sap/{SID}/SYS
su - {sid}adm -c "sapcontrol -nr {ASCS_NN} -function GetProcessList"
su - {sid}adm -c "sapcontrol -nr {ERS_NN} -function GetProcessList"
su - {sid}adm -c "sapcontrol -nr {ASCS_NN} -function HAGetFailoverConfig"
su - {sid}adm -c "sapcontrol -nr {ASCS_NN} -function HACheckConfig"
su - {sid}adm -c "sapcontrol -nr {ASCS_NN} -function HACheckFailoverConfig"
su - {sid}adm -c "sapcontrol -nr {ASCS_NN} -function EnqGetStatistic"
grep -E 'service/halib|enq/replicatorhost|enque/server/replication|Autostart' /sapmnt/{SID}/profile/{SID}_ASCS{ASCS_NN}_{ascs_vhost} /sapmnt/{SID}/profile/{SID}_ERS{ERS_NN}_{ers_vhost}
journalctl -u pacemaker --since "-3h" --no-pager | grep -iE 'SAPInstance|SAPStartSrv|ASCS|ERS' | tail -60
```

## Interpret

- Normal state: ASCS group on one node, ERS group on the **other** node, both GREEN. After a fail-over ENSA2
  does not require ASCS to follow ERS; the ERS moves away from the node where ASCS now runs when a node is free.
- `HAGetFailoverConfig` must report `HAActive: TRUE` and name `sap-suse-cluster-connector`. `FALSE` means the
  `service/halib` and `service/halib_cluster_connector` profile parameters are missing or the `<sid>adm` user
  is not in the `haclient` group.
- `HACheckConfig` / `HACheckFailoverConfig` list each check with SUCCESS/WARNING/ERROR; quote the failing lines.
- `Autostart = 1` in an ASCS/ERS instance profile is wrong in a cluster: the cluster starts the instances.
- `sapservices` must contain both instances on both nodes (or use the systemd-based `SAPStartSrv` setup,
  depending on the installed guide variant). Compare the nodes.

## Remediation patterns

- **Failed action after the cause is fixed**: `crm resource cleanup {resource} {node}` (see `pacemaker-cluster-triage`).
- **ERS stopped while ASCS is healthy**: clean up the ERS resource; the cluster starts it on the node without ASCS.
  Verify with `su - {sid}adm -c "sapcontrol -nr {ERS_NN} -function GetProcessList"; [ $? -eq 3 ]`.
- **Planned move of ASCS to the other node**: this interrupts enqueue for a moment and is high risk. Use the
  documented test from the guide (`kb_search` "HAFailoverToNode" / "migrate ASCS", product `sbp-sap`) and include
  the step that removes the location constraint afterwards (`crm resource clear {ascs_group}`), otherwise the
  move becomes permanent.
- **Profile or `sapservices` corrections**: list the edited files in `backup_paths`, put the affected resource in
  maintenance for the change, and restart only what the documentation says needs restarting.

## Never

- Never start or stop ASCS/ERS with `sapcontrol ... Start/Stop` while the cluster manages them.
- Never run ASCS and ERS on the same node on purpose; enqueue replication then protects nothing.

## Documentation

- ENSA2 cluster, simple mount: https://documentation.suse.com/sbp/sap-15/single-html/SAP-S4HA10-setupguide-simplemount-sle15/
- ENSA2 cluster, classic file system layout: https://documentation.suse.com/sbp/sap-15/single-html/SAP-S4HA10-setupguide-sle15/
