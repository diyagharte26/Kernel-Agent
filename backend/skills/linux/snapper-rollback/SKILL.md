---
name: snapper-rollback
description: Undo system changes on SLES with snapper and Btrfs snapshots - inspect what a package installation or a KernelAgent remediation changed, compare snapshots, restore individual files or a whole change set with undochange, and prepare a full system rollback to an earlier snapshot. Use for "undo that update", "what did this change touch", and recovery after a bad patch.
version: 1.0.0
license: Apache-2.0
metadata:
  kernelagent:
    category: linux
    tags: [snapper, btrfs, rollback, undo, snapshots, recovery]
---
# Snapper rollback

There are two different operations; choose deliberately.

- **`snapper undochange PRE..POST`** reverts the file differences between two snapshots on the running system.
  No reboot. Right for undoing a package installation or configuration change.
- **`snapper rollback N`** makes a snapshot the new default root; the system must be **rebooted** into it.
  Right when the system is badly broken or does not boot properly. Data outside the root snapshot subvolume
  (`/home`, `/var`, `/opt`, `/srv`, databases on other file systems) is not rolled back.

Remediation plans executed by this engine with `snapshot` enabled create a pre/post pair described as
`kernelagent <plan id> pre: <title>` / `kernelagent <plan id> post`. The Approvals panel's **Roll back** button runs
the undochange for that pair; prefer it over a manual plan, because it also runs the plan's step rollbacks.

## Diagnose

```bash
snapper list-configs
snapper list
snapper list | grep -i kernelagent
snapper get-config
btrfs subvolume get-default /
btrfs filesystem usage /
findmnt /
```

To see what a change touched (numbers from `snapper list`):

```bash
snapper status {PRE}..{POST}
snapper diff {PRE}..{POST} {file}
```

## Interpret

- `snapper list` columns: type `single`, `pre`, `post`; a `post` row names its `pre` number. Pairs created by
  zypper carry the zypper command as description; pairs created by YaST say `yast <module>`.
- `snapper status` prefixes each path: `+` created, `-` deleted, `c` content changed, `p` permissions changed.
  Read it before any undo: it is exactly what `undochange` will revert.
- `btrfs subvolume get-default /` shows which snapshot the system boots; if it differs from the mounted root
  (`findmnt /`), a rollback has been prepared and takes effect at the next reboot.
- No `root` configuration in `snapper list-configs`: the root file system is not Btrfs with snapshots; nothing
  here applies and package changes have to be undone with the package manager.

## Remediation patterns

**A. Undo a package or configuration change on the running system.** Risk high.

1. `snapper undochange {PRE}..{POST}` - timeout 1800
   - rollback: leave `rollback_command` empty and set the plan's `snapshot: required`. The engine then takes its
     own snapshot pair around this undo, so the undo can itself be undone from the Approvals panel.
   - verify: `snapper status {PRE}..{POST} | wc -l` (report the count; pick a package-specific check such as
     `rpm -q {package}` when undoing an installation)

   Include in the plan summary the output of `snapper status {PRE}..{POST}` (abbreviated) so the operator sees
   which files will change. Afterwards restart services whose files were reverted, and check `zypper ps -s`.

**B. Restore single files from a snapshot**: `snapper undochange {PRE}..{POST} {file1} {file2}`, with the files
listed in `backup_paths` so the current versions are kept.

**C. Full system rollback** (needs a reboot; operator decision with a maintenance window). Risk high. Two plans:

1. `snapper rollback {N}` - verify `btrfs subvolume get-default /`. This creates a read-only backup snapshot of
   the current state and a new read-write copy of `{N}` as default; until the reboot nothing changes for the
   running system, and the step can be reversed with another `snapper rollback` to the backup snapshot number
   it prints.
2. After the operator confirms the window: single step `systemctl reboot`.

If the system does not boot at all, the path is the boot menu entry "Start bootloader from a read-only
snapshot", then `snapper rollback` from the booted snapshot - a console task; describe it to the operator.

## Never

- Never roll back a database or SAP HANA host across a time when the database was running and writing: database
  files live outside the root snapshot and would no longer match the binaries. Involve the database team.
- Never delete snapshots to "tidy up" while a remediation may still need them.

## Documentation

- System recovery and snapshot management with Snapper: https://documentation.suse.com/sles/15-SP7/single-html/SLES-administration/#sec-snapper-undo-yast
- `kb_search` (product `sles`): "snapper undochange", "system rollback by booting from snapshots".
