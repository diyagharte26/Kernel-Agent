---
name: disk-space-triage
description: Find what is filling a file system on a Linux host and free space safely - full root or /var, Btrfs "no space left" with snapshots holding space, inode exhaustion, large or deleted-but-open log files, journal and package cache growth. Use for disk-full alerts and "no space left on device" errors.
version: 1.0.0
license: Apache-2.0
metadata:
  kernelagent:
    category: linux
    tags: [disk, btrfs, snapper, logs, storage, cleanup]
---
# Disk space triage

## Diagnose

```bash
df -hT
df -i
findmnt -t btrfs,xfs,ext4
du -xh --max-depth=1 / | sort -rh | head -15
du -xh --max-depth=2 /var | sort -rh | head -15
find /var/log /tmp /var/tmp -xdev -type f -size +200M
lsof +L1 | head -20
journalctl --disk-usage
du -sh /var/cache/zypp /var/lib/systemd/coredump /var/crash
```

Btrfs root (SLES default):

```bash
btrfs filesystem usage /
snapper list
snapper get-config
btrfs qgroup show /
```

LVM:

```bash
vgs
lvs
```

## Interpret

- On Btrfs, `df` can show free space while writes fail: look at **Device unallocated** and the data/metadata
  lines in `btrfs filesystem usage`. Metadata full with no unallocated space is the classic "no space" case.
- Snapshots keep deleted data alive. `snapper list` shows how many exist and (with quota enabled) how much space
  each holds exclusively. Many old `number`/`timeline` snapshots are the usual cause on SLES.
- `df -i` at 100% is inode exhaustion: look for directories with millions of small files
  (`du --inodes -x --max-depth=2 /var | sort -rn | head`).
- `lsof +L1` lists deleted files still held open: the space returns when the owning service is restarted, not by
  deleting anything else.
- Identify the owner of the big consumer before proposing anything. Application data (`/hana`, databases,
  `/sapmnt`, `/usr/sap`) is never cleaned from here.

## Remediation patterns

Deleting data cannot be rolled back. Say so in the summary of every plan, list exactly what will be removed
(sizes from the diagnosis), and keep each plan to one kind of cleanup.

| Cause | Step | Verify | Notes |
|---|---|---|---|
| Journal too large | `journalctl --vacuum-size=500M` | `journalctl --disk-usage` | low risk; old log lines are lost |
| zypper package cache | `zypper clean --all` | `du -sh /var/cache/zypp` | low risk; packages are re-downloaded when needed |
| Old snapper snapshots | `snapper cleanup number` (and `snapper cleanup timeline` if timeline snapshots exist) | `snapper list` | medium; removes undo points per the configured limits |
| One specific large snapshot | `snapper delete --sync {number}` | `btrfs filesystem usage /` | medium; name the snapshot and its date; never delete snapshot 0 or the currently mounted one |
| Old core dumps | `find /var/lib/systemd/coredump -type f -mtime +7 -delete` | `du -sh /var/lib/systemd/coredump` | low |
| Deleted-but-open log held by a service | `systemctl restart {unit}` | `lsof +L1` | risk depends on the service (`service-triage`) |
| Btrfs chunks allocated but empty | `btrfs balance start -dusage=10 /` | `btrfs filesystem usage /` | medium; I/O heavy, run outside peak hours, timeout 3600 |
| Volume too small, VG has free extents | `lvextend -r -L +{size}G /dev/{vg}/{lv}` | `df -h {mountpoint}` | high; cannot be shrunk back on XFS |

Rotated application logs (`*.gz`, `*.old`) may be removed only when the operator names the path or agrees to the
exact `find ... -delete` expression shown in the plan. Prefer fixing the rotation (`logrotate`) over deleting.

## Never

- Never delete under `/hana`, `/sapmnt`, `/usr/sap`, database directories or `/var/lib/pacemaker`.
- Never `rm -rf` a directory to free space; remove named files.
- Never delete snapshots that belong to a pending remediation (description starts with `kernelagent`).

## Documentation

- Snapper and Btrfs space: https://documentation.suse.com/sles/15-SP7/single-html/SLES-administration/
- Storage administration: https://documentation.suse.com/sles/15-SP7/single-html/SLES-storage/
- `kb_search` (product `sles`): "snapper cleanup", "btrfs no space left", "journal vacuum".
