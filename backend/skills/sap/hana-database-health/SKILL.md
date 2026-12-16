---
name: hana-database-health
description: Check the health of an SAP HANA database from the operating system and with read-only SQL - service status, memory use against the allocation limit, data/log/shared volume fill level, backup recency, current HANA alerts and recent errors in trace files. Use for "is HANA healthy", slow or stopped HANA, disk-full or out-of-memory situations.
version: 1.0.0
license: Apache-2.0
metadata:
  kernelagent:
    category: sap
    tags: [sap, hana, health, memory, backup, disk]
---
# SAP HANA database health

Needs SID, instance number and `<sid>adm` (see `sap-landscape-discovery`). If the host is a cluster node, also
load `hana-system-replication`: a HANA problem on a cluster node is a replication and fail-over question too.

## Diagnose

Operating-system level:

```bash
su - {sid}adm -c "HDB info"
su - {sid}adm -c "sapcontrol -nr {NN} -function GetProcessList"
df -h /hana/data /hana/log /hana/shared /usr/sap
free -g
grep -E 'MemTotal|MemAvailable|SwapTotal|SwapFree|AnonHugePages' /proc/meminfo
cat /sys/kernel/mm/transparent_hugepage/enabled
dmesg -T | grep -iE 'out of memory|oom-kill|killed process|I/O error' | tail -20
ls -lt /usr/sap/{SID}/HDB{NN}/{hostname}/trace | head -20
grep -iE 'error|crash|oom|out of memory' /usr/sap/{SID}/HDB{NN}/{hostname}/trace/indexserver_alert_{hostname}.trc | tail -30
```

SQL level. `hdbsql` needs a secure user store key; list the keys first and use one that exists. If there is no
key, say so and work from the OS-level evidence - do not ask for or handle database passwords.

```bash
su - {sid}adm -c "hdbuserstore list"
su - {sid}adm -c "hdbsql -U {key} -j -x \"SELECT HOST, SERVICE_NAME, ACTIVE_STATUS FROM M_SERVICES\""
su - {sid}adm -c "hdbsql -U {key} -j -x \"SELECT HOST, ROUND(INSTANCE_TOTAL_MEMORY_USED_SIZE/1024/1024/1024,1) AS USED_GB, ROUND(ALLOCATION_LIMIT/1024/1024/1024,1) AS LIMIT_GB FROM M_HOST_RESOURCE_UTILIZATION\""
su - {sid}adm -c "hdbsql -U {key} -j -x \"SELECT USAGE_TYPE, PATH, ROUND(USED_SIZE/1024/1024/1024,1) AS USED_GB, ROUND(TOTAL_SIZE/1024/1024/1024,1) AS TOTAL_GB FROM M_DISKS\""
su - {sid}adm -c "hdbsql -U {key} -j -x \"SELECT TOP 5 ENTRY_TYPE_NAME, STATE_NAME, SYS_START_TIME FROM M_BACKUP_CATALOG WHERE ENTRY_TYPE_NAME = 'complete data backup' ORDER BY SYS_START_TIME DESC\""
su - {sid}adm -c "hdbsql -U {key} -j -x \"SELECT ALERT_RATING, ALERT_NAME, ALERT_TIMESTAMP FROM _SYS_STATISTICS.STATISTICS_CURRENT_ALERTS ORDER BY ALERT_RATING DESC\""
```

## Interpret

- `GetProcessList` exit code 3 = everything GREEN, 4 = everything stopped; anything YELLOW/GRAY is starting or
  stopped. `hdbdaemon` must be running for any other service to be.
- Used memory close to `ALLOCATION_LIMIT` plus OOM lines in `dmesg` or `*_alert_*.trc`: memory pressure. Check
  `saptune-tuning` (THP must show `[never]` or `madvise` as the SAP note for the release requires) before
  suggesting sizing changes.
- `/hana/log` near 100%: almost always log backups failing or a secondary that stopped receiving. Find out why
  log segments are not freed (backup catalog, replication status) - the fix is never deleting log segment files.
- No successful complete data backup for longer than the customer's policy: report it prominently.
- Alert ratings: 4/5 = high/error.

## Remediation patterns

HANA changes are business-critical. Keep plans small, mark them at least medium risk, and prefer telling the
operator what the database team needs to do over doing it by SQL.

- **Start a stopped, non-clustered HANA**: step `su - {sid}adm -c "HDB start"`, rollback `su - {sid}adm -c "HDB stop"`,
  verify `su - {sid}adm -c "sapcontrol -nr {NN} -function GetProcessList"; [ $? -eq 3 ]`, timeout 1800.
  On a cluster node do not do this: use the cluster (`crm resource cleanup` / `refresh`, see `pacemaker-cluster-triage`).
- **Full file system**: follow `disk-space-triage`, with these limits - never delete anything under `/hana/data`
  or `/hana/log`; old trace files under the `trace` directory may be removed only on the operator's explicit request.
- **Kernel/OS tuning for HANA**: `saptune-tuning`.

## Never

- Never delete or truncate files in `/hana/data` or `/hana/log`.
- Never stop HANA to "free memory".
- Never read key store files (`SSFS_*.DAT`, `.hdb/`) or ask for database passwords.

## Documentation

- SLES for SAP guide: https://documentation.suse.com/sles-sap/15-SP7/single-html/SLES-SAP-guide/
- OS hardening and settings for HANA: https://documentation.suse.com/sbp/sap-15/single-html/OS_Security_Hardening_Guide_for_SAP_HANA_SLES15_SP2_and_later/
