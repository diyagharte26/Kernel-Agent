---
name: performance-triage
description: Find the cause of a slow or overloaded Linux host - high load average, CPU saturation, memory pressure and swapping, OOM kills, I/O wait and slow disks, runaway processes. Use for "server is slow", high-load or memory alerts, and before blaming an application such as SAP HANA for resource problems.
version: 1.0.0
license: Apache-2.0
metadata:
  kernelagent:
    category: linux
    tags: [performance, cpu, memory, io, load, oom]
---
# Performance triage

Work from the outside in: is the host saturated on CPU, memory or I/O, and which process is responsible? If the
Prometheus MCP tools (`mcp_prometheus_*`) are available, use them for history ("since when?"); SSH shows only now.

## Diagnose

```bash
uptime
nproc
top -b -n 1 | head -25
vmstat 1 5
free -m
cat /proc/pressure/cpu /proc/pressure/memory /proc/pressure/io
ps -eo pid,user,pcpu,pmem,rss,etime,comm --sort=-pcpu | head -15
ps -eo pid,user,pcpu,pmem,rss,etime,comm --sort=-rss | head -15
iostat -xz 1 3
swapon --show
dmesg -T | grep -iE 'out of memory|oom-kill|killed process|hung_task|soft lockup|blocked for more than' | tail -20
journalctl -k --since "-6h" --no-pager | grep -iE 'oom|lockup|hung|throttl' | tail -30
sysctl vm.swappiness vm.dirty_ratio vm.dirty_background_ratio
tuned-adm active
systemd-detect-virt
```

## Interpret

- **Load vs. CPUs**: load average persistently above `nproc` means queuing. In `vmstat`, high `r` = CPU
  contention, high `b` and `wa` = waiting for I/O, non-zero `si`/`so` = swapping, high `st` = the hypervisor is
  taking CPU away (a host-level issue, not solvable in the guest).
- **Pressure stall information** (`/proc/pressure/*`): `avg10` of `some` above roughly 10 means tasks are
  noticeably stalled on that resource right now; it is the quickest way to tell which resource is the bottleneck.
- **Memory**: judge by `available` in `free`, not `free`. Page cache is not a problem. Swapping plus OOM lines
  in `dmesg` is. On SAP HANA hosts HANA is expected to hold most of the RAM; compare against its allocation
  limit (`hana-database-health`) instead of treating it as a leak.
- **I/O** (`iostat -x`): `%util` near 100 with rising `await` on a device means the device is saturated; map the
  device to its mount with `lsblk` and find the writer with `pidstat -d 1 3`.
- **A single runaway process**: note user, command, runtime (`etime`). Find out what it is before proposing
  anything: `ps -fp {pid}` and the service it belongs to (`systemctl status {pid}`).
- SAP hosts not tuned per SAP Notes show up here as swapping or THP stalls: check `saptune-tuning`.

## Remediation patterns

Most findings end in a recommendation, not a command. Where a change is right:

| Finding | Step | Rollback | Verify |
|---|---|---|---|
| Runaway service | `systemctl restart {unit}` | - | `systemctl is-active --quiet {unit}` |
| Runaway process without a unit, owner agrees | `kill -TERM {pid}` | - (cannot be undone; say so) | `! ps -p {pid}` |
| Kernel parameter change | write `/etc/sysctl.d/90-kernelagent.conf` (in `backup_paths`) `&& sysctl --system` | `sysctl -w {key}={old_value}` | `[ "$(sysctl -n {key})" = "{new_value}" ]` |
| SAP host tuning | see `saptune-tuning` | `saptune ... revert` | `saptune note verify` |

- For sysctl changes always record the current value first (from the Diagnose output) and put it in the
  rollback command: removing the file alone does not reset a running kernel.
- `kill -9` only when the operator explicitly asks and `-TERM` has failed; never for database, SAP or cluster
  processes.
- Capacity problems (too little RAM or CPU for the workload, storage too slow) are reported with the evidence;
  they are not fixed by tuning.

## Documentation

- System Analysis and Tuning Guide: https://documentation.suse.com/sles/15-SP7/single-html/SLES-tuning/
- `kb_search` (product `sles`): "pressure stall information", "vmstat", "tuning I/O performance", "memory management".
