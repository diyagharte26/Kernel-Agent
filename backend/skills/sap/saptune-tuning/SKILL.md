---
name: saptune-tuning
description: Verify and apply SAP operating-system tuning with saptune on SLES for SAP - which solution and SAP Notes are applied, compliance against them, conflicts with sapconf or tuned, and applying or reverting a solution such as HANA or S4HANA-APPSERVER. Use for "is this host tuned per SAP Notes", Trento saptune findings, or HANA performance complaints tied to OS parameters.
version: 1.0.0
license: Apache-2.0
metadata:
  kernelagent:
    category: sap
    tags: [sap, saptune, tuning, sysctl, performance]
---
# saptune

saptune applies the OS settings from SAP Notes as *solutions* (sets of notes, e.g. `HANA`, `NETWEAVER`,
`S4HANA-APPSERVER`, `S4HANA-DBSERVER`). It has its own undo: every `apply` has a `revert` that restores the
values saved before the change. That makes saptune changes cleanly reversible.

## Diagnose

```bash
saptune version
saptune status
saptune solution enabled
saptune solution list
saptune note applied
saptune note verify
saptune check
systemctl is-active saptune sapconf tuned
tuned-adm active
cat /sys/kernel/mm/transparent_hugepage/enabled
sysctl vm.swappiness vm.max_map_count kernel.numa_balancing
```

## Interpret

- `saptune note verify` exits non-zero when any parameter deviates; the table shows expected vs. actual per SAP
  Note, and footnotes mark parameters that are untunable on this hardware or need a reboot. Quote the deviating
  rows, not the whole table.
- `saptune status` shows whether the service is enabled and active, the configured solution, and whether the
  system is "tuned" or "not tuned". No solution enabled on a HANA host means the host was never tuned.
- `sapconf` active together with saptune is a conflict; only one may manage the system. `saptune check` reports it.
- Pick the solution from what runs on the host (`sap-landscape-discovery`): HANA database → `HANA`;
  S/4HANA application server → `S4HANA-APPSERVER`; NetWeaver → `NETWEAVER`; combined hosts have their own
  solutions - see `saptune solution list`. Ask the operator if it is not unambiguous.

## Remediation patterns

All low-to-medium risk and reversible; parameters change at runtime, running SAP systems are not restarted.

| Goal | Step | Rollback | Verify |
|---|---|---|---|
| Apply a solution | `saptune solution apply {SOLUTION}` | `saptune solution revert {SOLUTION}` | `saptune solution verify {SOLUTION}` |
| Apply one SAP Note | `saptune note apply {NOTE}` | `saptune note revert {NOTE}` | `saptune note verify {NOTE}` |
| Make tuning persistent across reboots | `saptune service enablestart` | `saptune service disablestop` | `systemctl is-active --quiet saptune` |
| sapconf is active instead of saptune | `saptune service takeover` | `saptune service disablestop && systemctl enable --now sapconf` | `saptune status` |
| Switch to a different solution | `saptune solution change --force {NEW}` | `saptune solution change --force {OLD}` | `saptune solution verify {NEW}` |

- Only one solution can be enabled at a time; applying a second one fails. Revert or `change` instead.
- If `verify` still fails after apply, read the footnotes: settings such as THP at boot or the I/O scheduler on
  some devices need a boot parameter or do not apply to the hardware. Report those instead of forcing them.
- On cluster nodes apply to the secondary first and confirm the cluster is unaffected before the primary.

## Documentation

- saptune guide: https://documentation.suse.com/sles-sap/15-SP7/single-html/SLES-SAP-saptune/
- SLES for SAP guide: https://documentation.suse.com/sles-sap/15-SP7/single-html/SLES-SAP-guide/
