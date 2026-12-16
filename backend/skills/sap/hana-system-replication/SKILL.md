---
name: hana-system-replication
description: Diagnose and repair SAP HANA system replication (HSR) in a SUSE Pacemaker cluster - SFAIL/SOK sync state, a secondary that is not replicating, a former primary that must be re-registered after a takeover, missing or failing srHook (SAPHanaSR.py / susHanaSR.py), and cluster attributes that disagree with HANA.
version: 1.0.0
license: Apache-2.0
metadata:
  kernelagent:
    category: sap
    tags: [sap, hana, hsr, replication, pacemaker, SAPHanaSR]
---
# SAP HANA system replication

Run `sap-landscape-discovery` first if SID, instance number or agent generation (classic `SAPHanaSR` vs.
`SAPHanaSR-angi`) are unknown. Always look at **both** nodes: the two sides often disagree, and the disagreement
is the diagnosis.

## Diagnose

Cluster view (any node, as root):

```bash
SAPHanaSR-showAttr
crm_mon -1 -r -f -A
crm configure show | grep -E 'primitive|ms |clone |AUTOMATED_REGISTER|PREFER_SITE_TAKEOVER|DUPLICATE_PRIMARY_TIMEOUT|maintenance'
```

HANA view (each node, as `<sid>adm`):

```bash
su - {sid}adm -c "hdbnsutil -sr_state"
su - {sid}adm -c "HDBSettings.sh systemReplicationStatus.py"
su - {sid}adm -c "HDBSettings.sh landscapeHostConfiguration.py"
su - {sid}adm -c "HDB info"
```

Hook and history:

```bash
grep -A6 -E '^\[ha_dr_provider|^\[system_replication\]|^\[trace\]' /hana/shared/{SID}/global/hdb/custom/config/global.ini
grep -hiE 'ha_dr_|srConnectionChanged|susHanaSR|SAPHanaSR' /usr/sap/{SID}/HDB{NN}/*/trace/nameserver_*.trc | tail -30
journalctl -u pacemaker --since "-3h" --no-pager | grep -iE 'SAPHana|srHook|SOK|SFAIL|promot|demot|fence' | tail -80
ping -c 3 {peer_node}
```

## Interpret

- `systemReplicationStatus.py` exit codes: **15** ACTIVE (all services in sync), **14** SYNCING, **13**
  INITIALIZING, **12** UNKNOWN, **11** ERROR, **10** no system replication. Run it on the primary; on a secondary
  it reports limited information.
- `landscapeHostConfiguration.py` exit codes: **4** OK, **3** info, **2** warning, **1** error, **0** fatal.
- `SAPHanaSR-showAttr`: `sync_state`/`srHook` should be `SOK` for the secondary and `PRIM` for the primary.
  `SFAIL` means the cluster will **not** fail over to that secondary. `roles` starts with `4:P:` for a healthy
  primary and `4:S:` for a healthy secondary; a leading digit below 4 means HANA is not fully up on that node.
  `lpa_*_lpt` is a timestamp on the primary and `10` or `30` on a secondary.
- HANA says ACTIVE but the cluster attribute says SFAIL: the srHook did not report the change. Check the
  `[ha_dr_provider_...]` section in `global.ini`, the nameserver trace for hook load errors, and that `<sid>adm`
  may run the hook's `crm_attribute` call via sudo.
- Secondary HANA is down or the roles show `1:S` / `UNDEFINED` after a takeover and `AUTOMATED_REGISTER=false`:
  the former primary is waiting to be registered by an administrator (pattern B below).
- Both nodes claim primary (`P` on both, "dual primary"): stop and escalate to the operator. Do not start,
  register or clean up anything until a human has decided which side holds the valid data.

## Remediation patterns

**A. Stale failed actions after the cause is fixed** (replication is ACTIVE in HANA, cluster still shows a failed
monitor/start). Risk medium.

- Step: `crm resource cleanup {hana_resource} {node}` - no rollback needed; verify with
  `crm_mon -1 -r -f | grep -c 'Failed Resource Actions'` returning 0 matches (use `! crm_mon -1 -f | grep -q 'Failed Resource Actions'`).

**B. Re-register the former primary as the new secondary** (after a takeover, `AUTOMATED_REGISTER=false`).
Risk high: registration discards the data state of the node being registered.

Precondition to state in the plan summary and check in `precheck_command`: the *other* node is the running
primary (`hdbnsutil -sr_state` there shows `mode: primary`) and HANA on the node to be registered is stopped.
Take the site name, replication mode and operation mode from the existing configuration (`hdbnsutil -sr_state`
on the current primary, `SAPHanaSR-showAttr` for site names); never invent them.

1. `su - {sid}adm -c "hdbnsutil -sr_register --name={site_name} --remoteHost={current_primary_host} --remoteInstance={NN} --replicationMode={sync|syncmem} --operationMode={logreplay|logreplay_readaccess}"`
   - verify: `su - {sid}adm -c "hdbnsutil -sr_state" | grep -qE 'mode: (sync|syncmem)'`
   - rollback: none. Say so in the plan.
2. `crm resource refresh {hana_multistate_resource} {node}` so the cluster re-probes and starts HANA as secondary.
   - verify (allow time, set a generous timeout): `SAPHanaSR-showAttr | grep -q SOK`

**C. srHook not configured or not loading.** Look up the exact `global.ini` stanza for the installed agent with
`kb_search` ("ha_dr_provider SAPHanaSR" or "susHanaSR", product `sbp-sap`) before proposing. The change edits
`/hana/shared/{SID}/global/hdb/custom/config/global.ini` (list it in `backup_paths`) and the sudoers drop-in for
`<sid>adm`; HANA has to reload the providers. Follow the documented order and put the multi-state resource into
maintenance for the duration (see `hana-cluster-maintenance`).

**D. Secondary not syncing although both databases run.** This is usually network, a full log volume on the
secondary, or a blocked replication port. Diagnose with `hana-database-health` and the checks above; do not
re-register a secondary just because it is slow.

## Never

- Never run `hdbnsutil -sr_takeover` on a cluster-managed system outside a documented maintenance procedure.
- Never register a node against a host you have not just confirmed to be the running primary.
- Never "fix" SFAIL by setting cluster attributes by hand (`crm_attribute`), and never disable fencing.
- Never start or stop a cluster-managed HANA with `HDB start/stop` unless the resource is in maintenance.

## Documentation

- Performance-optimized scale-up (classic): https://documentation.suse.com/sbp/sap-15/single-html/SLES4SAP-hana-sr-guide-PerfOpt-15/
- Performance-optimized scale-up (SAPHanaSR-angi): https://documentation.suse.com/sbp/sap-15/single-html/SLES4SAP-hana-angi-perfopt-15/
- Useful `kb_search` queries (product `sbp-sap`): "register former primary as secondary", "srHook SFAIL",
  "testing the cluster crash primary", "AUTOMATED_REGISTER".
