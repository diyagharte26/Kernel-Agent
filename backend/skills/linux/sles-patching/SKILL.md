---
name: sles-patching
description: Assess and install patches on SUSE Linux Enterprise Server hosts with zypper - what is pending (security, recommended), whether a reboot or service restart is needed afterwards, repository and registration problems, and patching a set of hosts one at a time with a snapper snapshot so the change can be undone. Use for "patch these servers", "what updates are pending", "does it need a reboot".
version: 1.0.0
license: Apache-2.0
metadata:
  kernelagent:
    category: linux
    tags: [sles, zypper, patching, updates, snapper, reboot]
---
# SLES patching

If the host is a Pacemaker cluster node (`systemctl is-active pacemaker`), stop here and use
`hana-cluster-maintenance`: cluster nodes are never patched like standalone hosts.
For hosts managed by SUSE Multi-Linux Manager, patch scheduling there is usually the organisation's process -
mention it, and patch locally only if the operator asks.

## Diagnose

```bash
grep -E '^(PRETTY_NAME|VERSION_ID)=' /etc/os-release
uname -r
SUSEConnect --status-text
zypper --non-interactive lr -u
zypper --non-interactive patch-check
zypper --non-interactive lp
zypper --non-interactive lu
zypper needs-rebooting
zypper ps -s
snapper list | tail -8
df -h / /var /boot
btrfs filesystem usage /
systemctl is-active pacemaker
```

## Interpret

- `zypper patch-check` exit codes: **0** nothing pending, **100** patches pending, **101** security patches
  pending. `zypper needs-rebooting` exits **102** when a reboot is required.
- `zypper lp` lists patches (the supported unit of maintenance on SLES); `zypper lu` lists package updates.
  Prefer `zypper patch` over `zypper up`.
- `zypper ps -s` lists processes still using deleted (replaced) files: services to restart, or a reason to reboot.
- Repositories failing to refresh or "not registered" in `SUSEConnect --status-text`: fix registration first,
  otherwise the patch list is incomplete.
- Less than about 2 GB free on `/`, or a Btrfs root with exhausted unallocated space: clean up first
  (`disk-space-triage`); a patch run that fills the root file system is hard to recover from.
- `snapper list` working means the engine can snapshot and undo; if snapper is not configured, say in the plan
  that package changes will not be reversible.

## Remediation patterns

Use `hosts` with several entries for a fleet: the engine patches one host at a time and stops at the first failure.

**A. Install all pending patches.** Risk high. Plan `snapshot: if_available` (or `required` when the operator
wants a guaranteed undo), `precheck_command`: `! systemctl is-active --quiet pacemaker`.

1. Step "Install patches", timeout 3600:
   `zypper --non-interactive patch; rc=$?; [ $rc -eq 103 ] && { zypper --non-interactive patch; rc=$?; }; [ $rc -eq 0 ] || [ $rc -eq 102 ]`
   - 103 means zypper updated the package management stack and must be run again; 102 means success, reboot needed.
   - verify: `zypper --non-interactive patch-check`
   - rollback: handled by the snapshot (`snapper undochange`); add no `rollback_command`.

**B. Security patches only**: same plan with `zypper --non-interactive patch --category security`;
verify `zypper --non-interactive patch-check; [ $? -ne 101 ]`.

**C. One specific patch or CVE**: `zypper --non-interactive patch --cve={CVE}` or
`zypper --non-interactive install -t patch {patch_name}` (see `cve-triage`).

**D. Restart services using replaced libraries** (from `zypper ps -s`): one step per service,
`systemctl restart {unit}`, verify `systemctl is-active --quiet {unit}`. Skip SAP, database and cluster services:
those belong to their own maintenance procedures.

**E. Reboot** when `zypper needs-rebooting` says so: always a separate plan after the operator agrees on timing;
single step `systemctl reboot`, no rollback, risk high. Afterwards confirm with `uname -r` and `uptime`.

## Rollback notes

- `snapper undochange` restores files and the RPM database to the pre-patch state. Processes already restarted
  keep running the new code until restarted again; a new kernel only matters after a reboot.
- If the system does not boot after patching, the fix is booting a read-only snapshot from the boot menu and
  `snapper rollback` - a console task for the operator (`snapper-rollback`).

## Documentation

- Zypper and patching: https://documentation.suse.com/sles/15-SP7/single-html/SLES-administration/
- `kb_search` (product `sles`): "zypper patch", "zypper needs-rebooting", "undoing zypper changes snapper".
