---
name: multi-linux-patching
description: Assess and install updates on non-SUSE Linux hosts in the fleet - RHEL and RHEL-compatible systems covered by SUSE Multi-Linux Support / Liberty Linux (dnf), and Debian or Ubuntu (apt) - including security-only updates, reboot detection and what can and cannot be undone on each. Use when a host to patch is not SLES.
version: 1.0.0
license: Apache-2.0
metadata:
  kernelagent:
    category: linux
    tags: [rhel, liberty, dnf, ubuntu, apt, patching, multi-linux]
---
# Patching RHEL-compatible and Debian/Ubuntu hosts

Identify the distribution first; never run a package manager that does not belong to the host.
SLES hosts: `sles-patching`. Cluster nodes of any distribution: not from this skill.

## Diagnose

Any host:

```bash
grep -E '^(PRETTY_NAME|ID|ID_LIKE|VERSION_ID)=' /etc/os-release
uname -r
uptime
df -h / /var /boot
```

RHEL-compatible (`ID_LIKE` contains `rhel` or `fedora`):

```bash
dnf repolist
dnf check-update
dnf updateinfo list --security
dnf history list
needs-restarting -r
needs-restarting -s
```

Debian / Ubuntu:

```bash
apt list --upgradable
apt-get -s upgrade
apt-mark showhold
ls -l /var/run/reboot-required /var/run/reboot-required.pkgs
```

## Interpret

- `dnf check-update` exits **100** when updates are available, **0** when none, **1** on error (broken or
  unreachable repositories - fix those first: registration with RMT / Multi-Linux Manager, see `mlm-client-management`).
- `needs-restarting -r` exits **1** when a reboot is required; `-s` lists services to restart instead.
- `apt list --upgradable` reflects the last `apt-get update`; package lists may be stale. Refreshing them is a
  state change and belongs in the plan.
- `/var/run/reboot-required` exists on Debian/Ubuntu when a reboot is pending.
- Held packages (`apt-mark showhold`, dnf `versionlock`) are deliberate; report them, do not release them.

## Remediation patterns

**RHEL-compatible.** Risk high. Hosts one at a time.

1. `dnf -y upgrade --security` (or `dnf -y upgrade` for everything), timeout 3600
   - rollback: `dnf -y history undo last`
   - verify: `dnf check-update --security; [ $? -eq 0 ]`

   `history undo` reinstalls the previous package versions and works only while they are still available in the
   enabled repositories; it does not undo a kernel that has been booted, and scriptlet side effects stay. State
   this in the plan summary. For a stronger guarantee the operator should take a VM or LVM snapshot first.

**Debian / Ubuntu.** Risk high; **no package-level rollback** - say so plainly and recommend a VM snapshot.

1. `apt-get update && DEBIAN_FRONTEND=noninteractive apt-get -y -o Dpkg::Options::=--force-confold upgrade`, timeout 3600
   - verify: `[ "$(apt list --upgradable 2>/dev/null | grep -c upgradable)" -eq 0 ]`

   `--force-confold` keeps locally modified configuration files, which avoids interactive prompts and surprises.
   Use `upgrade`, not `dist-upgrade`/`full-upgrade`, unless the operator asks: the latter may remove packages.

**Reboot** when required: separate plan, single step `systemctl reboot`, after the operator agrees on timing.

**Service restarts** from `needs-restarting -s`: one step per service with `systemctl restart {unit}` and
verify `systemctl is-active --quiet {unit}`; never databases or application servers without the owner's consent.

## Documentation

- SUSE Multi-Linux Support for RHEL 9: https://documentation.suse.com/liberty/9/single-html/quickstart/
- Registering RHEL-compatible clients with Multi-Linux Manager: https://documentation.suse.com/multi-linux-manager/5.1/en/docs/client-configuration/clients-sleses.html
- `kb_search` (product `mlm,liberty`): "register RHEL", "patch management", "Ubuntu clients".
