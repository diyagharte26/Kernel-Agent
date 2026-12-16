---
name: supportconfig-collection
description: Collect diagnostic bundles for SUSE support or offline analysis - supportconfig on SLES hosts, crm report on Pacemaker cluster nodes, and the SAP-specific supportconfig plugins - and tell the operator where the archive is. Use when a problem needs a SUSE support case or evidence must be preserved before a restart.
version: 1.0.0
license: Apache-2.0
metadata:
  kernelagent:
    category: linux
    tags: [supportconfig, support, crm-report, diagnostics, logs]
---
# Collecting support data

Collecting data writes archives to disk and takes minutes of CPU and I/O, so it runs as an approved plan, not as
a diagnostic. Collect **before** a restart or cleanup destroys the evidence.

## Diagnose

```bash
rpm -q supportutils supportutils-plugin-ha-sap supportutils-plugin-suse-public-cloud crmsh
df -h /var/log /tmp
ls -lh /var/log/scc_*.txz
systemctl is-active pacemaker
date
```

## Interpret

- `supportutils` provides `supportconfig`. `supportutils-plugin-ha-sap` adds SAP HANA / cluster details and
  should be installed on SLES for SAP cluster nodes.
- A supportconfig archive is typically 5-50 MB; a `crm report` over a few hours a similar size. Make sure
  `/var/log` (or the chosen target) has a few hundred MB free.
- Archives contain host names, IP addresses, configuration and logs. They stay on the host; never print their
  contents into the chat. Tell the operator the path so they can upload it to the support case.

## Remediation patterns

All low risk (no configuration change), no rollback needed beyond deleting the archive.

**A. supportconfig on a host**

1. `supportconfig -Q -B kernelagent_$(date +%Y%m%d_%H%M)` - timeout 1800
   - `-Q` quiet, `-B` sets the archive name tag
   - verify: `ls -lh /var/log/scc_*kernelagent_*.txz | tail -1`
   - rollback: none (leave empty)

**B. Cluster report** (run on one node; it collects from all nodes over SSH)

1. `crm report -f "{start_time}" /var/log/crm_report_$(date +%Y%m%d_%H%M)` - timeout 1800
   - `{start_time}` in a form such as `2026-01-31 14:00`; choose it to cover the incident plus an hour before
   - verify: `ls -lh /var/log/crm_report_*.tar.* | tail -1`

**C. Install the SAP HA plugin first, if missing** (operator agrees to the package installation):
`zypper --non-interactive install supportutils-plugin-ha-sap`, rollback
`zypper --non-interactive remove supportutils-plugin-ha-sap`, verify `rpm -q supportutils-plugin-ha-sap`.

After the plan finishes, report the archive path and size per host, and what time window it covers.

## Documentation

- Gathering system information for support: https://documentation.suse.com/sles/15-SP7/single-html/SLES-administration/
- `kb_search`: "supportconfig" (product `sles`), "crm report" (product `sle-ha`).
