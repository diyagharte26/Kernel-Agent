---
name: sap-landscape-discovery
description: Identify what SAP software runs on a host before any SAP work - SIDs, instance numbers, HANA vs. ASCS/ERS/application server roles, the <sid>adm users, installed cluster agents (SAPHanaSR classic or angi) and whether the host is a cluster node. Use first whenever the SID or instance number is not yet known.
version: 1.0.0
license: Apache-2.0
metadata:
  kernelagent:
    category: sap
    tags: [sap, hana, discovery, inventory]
---
# SAP landscape discovery

Every other SAP skill needs three facts: the **SID** (three characters, e.g. `HA1`), the **instance number**
(two digits, e.g. `10`) and the OS user **`<sid>adm`** (lower-case SID + `adm`, e.g. `ha1adm`). Never guess
them. Check the environment notes in the system prompt first; if they are not there, discover them.

In all skills `{SID}` is the upper-case SID, `{sid}` the lower-case SID and `{NN}` the instance number.

## Diagnose

```bash
ls /usr/sap
cat /usr/sap/sapservices
/usr/sap/hostctrl/exe/saphostctrl -function ListInstances
ps -eo user,pid,etime,args | grep -E 'hdbnameserver|hdbindexserver|sapstartsrv|enq\.sap|enqr\.sap|dw\.sap|ms\.sap' | grep -v grep
getent passwd | grep -E '^[a-z0-9]{3}adm:'
rpm -q SAPHanaSR SAPHanaSR-angi SAPHanaSR-ScaleOut sapstartsrv-resource-agents sap-suse-cluster-connector saptune trento-agent
systemctl is-active pacemaker corosync sbd
```

Once the SID and instance number are known:

```bash
su - {sid}adm -c "sapcontrol -nr {NN} -function GetProcessList"
su - {sid}adm -c "sapcontrol -nr {NN} -function GetSystemInstanceList"
su - {sid}adm -c "HDB version"
```

## Interpret

- Directories under `/usr/sap` named with three upper-case characters are SIDs (ignore `hostctrl`, `tmp`, `trans`,
  `sapservices`). Inside, `HDB{NN}` is a HANA instance, `ASCS{NN}` / `ERS{NN}` central services, `D{NN}` or
  `DVEBMGS{NN}` application servers.
- `sapcontrol ... GetProcessList` exits **3** when all processes are running and **4** when all are stopped. A
  non-zero exit code here is information, not a failure of the command.
- `rpm -q` tells you which HANA cluster agent generation is installed: `SAPHanaSR` (classic, resource agent
  `SAPHana`, hook `SAPHanaSR.py`) or `SAPHanaSR-angi` (resource agent `SAPHanaController`, hook `susHanaSR.py`).
  The resource names and hook sections differ between the two, so establish this before touching the cluster.
- If `pacemaker` is active the host is a cluster node: SAP instances managed by the cluster must be started and
  stopped through the cluster, never with `HDB start/stop` or `sapcontrol ... Start/Stop` directly.

## After discovery

Save the durable facts with `memory_save`, one line per system, for example:
`hanadb1/hanadb2: HANA scale-up cluster, SID PRD, instance 00, user prdadm, SAPHanaSR-angi, sites SITE_A/SITE_B`.

## Documentation

- SLES for SAP applications guide: https://documentation.suse.com/sles-sap/15-SP7/single-html/SLES-SAP-guide/
