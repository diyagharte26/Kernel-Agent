---
name: kernel-live-patching
description: Check and manage SUSE Linux Enterprise Live Patching (KLP) - whether live patching is active, which kernel live patch is loaded and which CVEs it fixes, whether the running kernel is still covered by live patches, enabling the Live Patching module, installing or downgrading a live patch without rebooting. Use for "is this kernel CVE fixed without a reboot" and live patch status across hosts.
version: 1.0.0
license: Apache-2.0
metadata:
  kernelagent:
    category: linux
    tags: [sles, klp, livepatch, kernel, cve, zero-downtime]
---
# Kernel live patching (KLP)

Live patching fixes kernel vulnerabilities in the running kernel without a reboot. It needs the SUSE Linux
Enterprise Live Patching module (included in SLES for SAP applications subscriptions; a separate subscription on
plain SLES) and the `kernel-livepatch-*` package matching the **running** kernel.

## Diagnose

```bash
uname -r
klp status
klp -v patches
rpm -qa 'kernel-livepatch*'
rpm -qa 'kernel-default*'
SUSEConnect --list-extensions | grep -i -A1 'live patching'
zypper --non-interactive lr | grep -i live
zypper lifecycle
zypper --non-interactive lp | grep -iE 'livepatch|kernel'
ls /sys/kernel/livepatch
dmesg -T | grep -i livepatch | tail -20
zypper needs-rebooting
```

## Interpret

- `klp status` reports `ready` when the loaded patch has been applied to all tasks. `in_progress` for a long time
  means a task is blocking the transition: `klp blocking` names it.
- `klp -v patches` lists the loaded live patch RPM and the CVEs and bug numbers it fixes. To answer "is CVE-X
  fixed live": look for it in that list. Not listed → check `cve-triage` for a pending patch.
- `zypper lifecycle` shows until when live patches are provided for the installed kernel. A kernel is covered for
  a limited time after release (about one year); once that has passed, new fixes require a kernel update and reboot.
- No `kernel-livepatch` package for the running kernel, or the module not activated: the host is not live patched,
  whatever is installed for other kernels.
- `zypper needs-rebooting` is still honest on live-patched hosts: a pending kernel *package* update shows as
  reboot needed even though current CVEs are already fixed live.

## Remediation patterns

**A. Install pending live patches** (module already active). Risk medium; no reboot, no service restart.

1. `zypper --non-interactive patch --category security; rc=$?; [ $rc -eq 0 ] || [ $rc -eq 102 ] || [ $rc -eq 103 ]`
   - plan `snapshot: if_available`, timeout 1800
   - verify: `klp status | grep -q ready`

To touch only the live patch packages instead of all security patches:
`zypper --non-interactive update 'kernel-livepatch-*'`.

**B. Enable live patching on a host that does not have it.** Needs the module activated with the customer's
registration; ask the operator how the host is registered (SCC, RMT or Multi-Linux Manager). Do not invent
registration codes. With SCC/RMT the steps are:

1. `SUSEConnect -p sle-module-live-patching/{VERSION_ID}/x86_64` (SLES for SAP; plain SLES adds `-r {regcode}`
   supplied by the operator) - rollback `SUSEConnect -d -p sle-module-live-patching/{VERSION_ID}/x86_64`
2. `zypper --non-interactive install -t pattern lp_sles` - rollback `zypper --non-interactive remove -t pattern lp_sles`
   - verify: `klp status`

**C. Downgrade a problematic live patch** (documented manual procedure). Risk high.

1. Find the running patch (`klp -v patches`, line `RPM:`) and the available versions:
   `zypper search -s kernel-livepatch-{RUNNING_KERNEL_VERSION}-default` - pick the release one lower.
2. Step: `zypper --non-interactive install --oldpackage kernel-livepatch-{RUNNING_KERNEL_VERSION}-default={PREVIOUS_VERSION}`
   - verify: `klp status | grep -q ready`
   The documentation warns that a system already showing kernel warnings or traces may not be suitable for a
   downgrade; check `dmesg` first and involve SUSE support in that case.

## Never

- Never present a host as "patched" on the basis of installed packages alone; `klp -v patches` on the running
  kernel is the evidence.
- Never reboot as part of a live patching plan.

## Documentation

- Live kernel patching with KLP: https://documentation.suse.com/sles/15-SP7/single-html/SLES-administration/#sec-klp-perform
- Manual patch downgrade: https://documentation.suse.com/sles/15-SP7/single-html/SLES-administration/#sec-klp-man-patch-downgrade
- With Multi-Linux Manager: `kb_search "live patching"` (product `mlm`).
