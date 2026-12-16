---
name: service-triage
description: Find out why a systemd service is failed, flapping or not starting on a Linux host and bring it back - failed units, exit status and restart counters, journal errors, unit file and drop-in problems, dependency and port conflicts. Use for "service X is down", "systemctl shows failed units", or an application that stopped responding.
version: 1.0.0
license: Apache-2.0
metadata:
  kernelagent:
    category: linux
    tags: [systemd, service, journal, troubleshooting]
---
# Service triage (systemd)

## Diagnose

```bash
systemctl --failed --no-pager
systemctl status {unit} --no-pager -l
systemctl show {unit} -p ActiveState -p SubState -p Result -p ExecMainStatus -p NRestarts -p ActiveEnterTimestamp
journalctl -u {unit} -n 120 --no-pager
journalctl -u {unit} -p err --since "-24h" --no-pager | tail -60
systemctl cat {unit}
systemctl list-dependencies {unit} --no-pager
journalctl -p err -b --no-pager | tail -60
dmesg -T | grep -iE 'oom|killed process|segfault|denied' | tail -20
ss -ltnp
df -h
systemctl is-active pacemaker
```

## Interpret

- `Result=` tells the class of failure: `exit-code` (the program returned an error - read its last journal
  lines), `signal`/`core-dump` (crashed or was killed - check `dmesg` for OOM), `timeout` (did not start or stop
  in time), `start-limit-hit` (systemd gave up after repeated failures - the real error is further up in the journal).
- "Address already in use": find the process holding the port in `ss -ltnp`.
- "No space left on device" or read-only file system errors: go to `disk-space-triage`.
- AppArmor/SELinux `denied` lines in `dmesg` at the time of the failure: report them; do not disable the
  security module.
- If `pacemaker` is active, check whether the unit is a cluster resource
  (`crm configure show | grep -i {unit}`). If it is, systemd is not in charge: use `pacemaker-cluster-triage`.

## Remediation patterns

| Goal | Step | Rollback | Verify |
|---|---|---|---|
| Restart a failed service (cause understood) | `systemctl restart {unit}` | - (state it) | `systemctl is-active --quiet {unit}` |
| Clear `start-limit-hit` then start | `systemctl reset-failed {unit} && systemctl start {unit}` | `systemctl stop {unit}` | `systemctl is-active --quiet {unit}` |
| Enable and start a service that should run | `systemctl enable --now {unit}` | `systemctl disable --now {unit}` | `systemctl is-enabled --quiet {unit} && systemctl is-active --quiet {unit}` |
| Fix a unit setting | write the drop-in `/etc/systemd/system/{unit}.d/override.conf` (listed in `backup_paths`) `&& systemctl daemon-reload && systemctl restart {unit}` | `systemctl daemon-reload && systemctl restart {unit}` | `systemctl is-active --quiet {unit}` |
| Fix an application config file | edit the file (listed in `backup_paths`) `&& systemctl restart {unit}` | `systemctl restart {unit}` | application-specific check |

Notes:

- On rollback the engine first restores a step's `backup_paths` and then runs that step's `rollback_command`.
  So keep the edit and the restart in the **same step** and give it the restart as `rollback_command`: the
  rollback then restores the old file and restarts the service with it.
- Write files with a quoted here-document or `sed -i` in the step command; always list the file in
  `backup_paths`, including files the step creates (they are removed on rollback).
- A restart is low risk for stateless helpers and high for databases, SAP instances and anything users are
  connected to. Say which it is.

## Never

- Never mask or disable a failing unit to make `systemctl --failed` look clean.
- Never restart cluster-managed, SAP or database services from this skill.

## Documentation

- systemd on SLES: https://documentation.suse.com/sles/15-SP7/single-html/SLES-administration/
- `kb_search` (product `sles`): "systemctl", "journalctl filter", "systemd drop-in".
