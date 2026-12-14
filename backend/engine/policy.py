"""Command policy: decides what the agent may run on a host without a human.

Three outcomes for a shell command:

* ``read``    - provably read-only; the agent may run it directly over SSH.
* ``write``   - anything else; it can only run as a step of an approved remediation plan.
* ``blocked`` - catastrophic; refused even inside a plan.

The read-only check is an allowlist, not a denylist: a command is ``read`` only if every
pipeline segment starts with a known binary used in a known read-only way. Unknown means write.
"""
from __future__ import annotations

import os
import re
import shlex
from dataclasses import dataclass
from typing import Callable, Iterable

Rule = Callable[[list[str]], "str | None"]


@dataclass
class Verdict:
    kind: str  # read | write | blocked
    reason: str = ""

    @property
    def read_only(self) -> bool:
        return self.kind == "read"


# ── argument helpers ────────────────────────────────────────────────────────

def _has(args: Iterable[str], short: str = "", long: Iterable[str] = ()) -> bool:
    """True if any short flag letter or long option is present (handles -abc and --opt=value)."""
    long = set(long)
    for a in args:
        if a.startswith("--"):
            if a.split("=", 1)[0] in long:
                return True
        elif a.startswith("-") and len(a) > 1 and any(ch in short for ch in a[1:]):
            return True
    return False


def _positionals(args: list[str], value_flags: Iterable[str] = ()) -> list[str]:
    value_flags = set(value_flags)
    out, skip = [], False
    for a in args:
        if skip:
            skip = False
            continue
        if a == "--":
            continue
        if a.startswith("-") and len(a) > 1:
            skip = a in value_flags
            continue
        out.append(a)
    return out


def ANY(_args: list[str]) -> None:
    return None


def deny(short: str = "", long: Iterable[str] = (), why: str = "uses a flag that changes state") -> Rule:
    long = tuple(long)

    def rule(args: list[str]) -> str | None:
        return why if _has(args, short, long) else None
    return rule


def sub(allowed: Iterable[str], value_flags: Iterable[str] = (), allow_none: bool = False) -> Rule:
    """First positional argument (the subcommand) must be one of `allowed`."""
    allowed, value_flags = set(allowed), tuple(value_flags)

    def rule(args: list[str]) -> str | None:
        pos = _positionals(args, value_flags)
        if not pos:
            return None if allow_none else "no subcommand given"
        return None if pos[0] in allowed else f"subcommand '{pos[0]}' is not read-only"
    return rule


def only(flags: Iterable[str], value_flags: Iterable[str] = (), positionals: bool = True) -> Rule:
    """Every flag must be in `flags` (or `value_flags`, which consume the next argument)."""
    flags, value_flags = set(flags), set(value_flags)

    def rule(args: list[str]) -> str | None:
        skip = False
        for a in args:
            if skip:
                skip = False
                continue
            if a.startswith("-") and len(a) > 1:
                name = a.split("=", 1)[0]
                if name in value_flags:
                    skip = "=" not in a
                elif name not in flags:
                    return f"flag '{name}' is not on the read-only list"
            elif not positionals:
                return f"unexpected argument '{a}'"
        return None
    return rule


def need(short: str = "", long: Iterable[str] = (), why: str = "") -> Rule:
    long = tuple(long)

    def rule(args: list[str]) -> str | None:
        return None if _has(args, short, long) else why
    return rule


def both(*rules: Rule) -> Rule:
    def rule(args: list[str]) -> str | None:
        for r in rules:
            reason = r(args)
            if reason:
                return reason
        return None
    return rule


# ── command-specific rules ──────────────────────────────────────────────────

def _awk(args: list[str]) -> str | None:
    if _has(args, "fi", ("--file", "--include", "--load", "--exec")):
        return "awk with a program file or extension"
    joined = " ".join(args)
    if re.search(r"system\s*\(|\||>|getline|close\s*\(", joined):
        return "awk program can run commands or write files"
    return None


def _sed(args: list[str]) -> str | None:
    if _has(args, "if", ("--in-place", "--file")):
        return "sed -i edits files in place"
    for a in args:
        if re.search(r"(?:^|[;{}/\s])[wWe](?:\s|$)", a):
            return "sed script writes files or executes commands"
    return None


def _find(args: list[str]) -> str | None:
    bad = {"-exec", "-execdir", "-ok", "-okdir", "-delete", "-fprint", "-fprint0", "-fprintf", "-fls"}
    hit = bad.intersection(args)
    return f"find {sorted(hit)[0]} changes state" if hit else None


def _curl(args: list[str]) -> str | None:
    rule = only({"-s", "-S", "-k", "-I", "-L", "-f", "-v", "-sS", "-sk", "-ks", "-sf", "-fsS", "-sSf", "--silent",
                 "--insecure", "--head", "--fail", "--show-error", "--location"},
                {"-m", "--max-time", "--connect-timeout"})
    reason = rule(args)
    if reason:
        return "curl " + reason
    urls = _positionals(args, ("-m", "--max-time", "--connect-timeout"))
    for u in urls:
        if not re.match(r"^(https?://)?(localhost|127\.0\.0\.1|\[::1\])([:/]|$)", u):
            return "curl is only auto-approved against localhost"
    return None if urls else "curl without a URL"


def _systemctl(args: list[str]) -> str | None:
    if _has(args, "HM", ("--host", "--machine")):
        return "systemctl against another host"
    values = ("-t", "--type", "--state", "-p", "--property", "-n", "--lines", "-o", "--output")
    pos = _positionals(args, values)
    allowed = {"status", "show", "cat", "is-active", "is-enabled", "is-failed", "is-system-running", "list-units",
               "list-unit-files", "list-timers", "list-sockets", "list-jobs", "list-dependencies", "get-default"}
    if not pos:
        return None  # plain `systemctl` / `systemctl --failed` lists units
    return None if pos[0] in allowed else f"systemctl {pos[0]} changes unit state"


def _rpm(args: list[str]) -> str | None:
    if _has(args, "ED", ("--eval", "--define", "--pipe", "--root", "--dbpath")):
        return "rpm with macro evaluation, pipe or alternate root"
    if not args:
        return "rpm without arguments"
    first = args[0]
    if re.match(r"^-[qV][A-Za-z]*$", first) or first in ("--query", "--verify", "--version", "--querytags"):
        return None
    return "rpm mode is not query/verify"


def _crm(args: list[str]) -> str | None:
    if _has(args, "F", ("--force",)):
        return "crm --force"
    pos = _positionals(args, ("-D", "--display", "-d"))
    if not pos or pos[0] in ("status", "help", "verify"):
        return None
    head, rest = pos[0], pos[1:]
    second = rest[0] if rest else ""
    if head == "configure" and second in ("show", "get_property", "verify", "show_property"):
        return None
    if head == "resource":
        if second in ("status", "list", "show", "constraints", "operations", "scores", "locate"):
            return None
        if second in ("param", "meta", "failcount", "utilization") and "show" in rest and not {"set", "delete"} & set(rest):
            return None
    if head == "node":
        if second in ("list", "show", "status", "server"):
            return None
        if second in ("attribute", "status-attr", "utilization") and "show" in rest and not {"set", "delete"} & set(rest):
            return None
    if head == "cluster" and second == "status":
        return None
    if head == "corosync" and second in ("status", "show", "get"):
        return None
    if head == "sbd" and (second == "status" or rest[:2] == ["configure", "show"]):
        return None
    if head == "ra" and second in ("info", "list", "classes", "providers", "meta"):
        return None
    return f"crm {' '.join(pos[:2])} is not a read-only crmsh command"


def _crm_mon(args: list[str]) -> str | None:
    if _has(args, "dEhp", ("--daemonize", "--external-agent", "--output-to", "--as-html", "--pid-file")):
        return "crm_mon daemon/output-file/external-agent mode"
    if not _has(args, "1", ("--one-shot",)):
        return "crm_mon must be run one-shot: add -1 (otherwise it never exits)"
    return None


def _crm_resource(args: list[str]) -> str | None:
    if _has(args, "CRMBUDpdF", ("--cleanup", "--refresh", "--move", "--ban", "--clear", "--delete", "--set-parameter",
                                "--delete-parameter", "--restart", "--wait", "--fail", "--force-start",
                                "--force-stop", "--force-demote", "--force-promote", "--force-check", "--lifetime")):
        return "crm_resource action changes the cluster"
    if _has(args, "LlOoWqwgaAY", ("--list", "--list-raw", "--list-operations", "--list-all-operations", "--locate",
                                  "--query-xml", "--query-xml-raw", "--get-parameter", "--constraints", "--stack",
                                  "--why", "--list-agents", "--list-standards", "--list-ocf-providers",
                                  "--show-metadata")):
        return None
    return "crm_resource without a query action"


def _query_only(query_short: str, query_long: tuple[str, ...], write_short: str, write_long: tuple[str, ...]) -> Rule:
    def rule(args: list[str]) -> str | None:
        if _has(args, write_short, write_long):
            return "updates or deletes cluster state"
        return None if _has(args, query_short, query_long) else "no query flag given"
    return rule


def _sbd(args: list[str]) -> str | None:
    pos = _positionals(args, ("-d", "-n", "-W", "-w", "-1", "-2", "-3", "-4", "-5"))
    if pos and pos[0] in ("list", "dump", "query-watchdog"):
        return None
    return f"sbd {pos[0] if pos else ''} is not read-only".replace("  ", " ")


def _btrfs(args: list[str]) -> str | None:
    pos = _positionals(args)
    if pos[:1] == ["version"]:
        return None
    ok = {
        ("filesystem", "show"), ("filesystem", "usage"), ("filesystem", "df"), ("filesystem", "du"),
        ("fi", "show"), ("fi", "usage"), ("fi", "df"), ("fi", "du"),
        ("subvolume", "list"), ("subvolume", "show"), ("subvolume", "get-default"),
        ("sub", "list"), ("sub", "show"), ("sub", "get-default"),
        ("device", "stats"), ("device", "usage"), ("dev", "stats"), ("dev", "usage"),
        ("scrub", "status"), ("balance", "status"), ("qgroup", "show"),
    }
    if tuple(pos[:2]) in ok and not _has(args, "z", ("--reset",)):
        return None
    return "btrfs subcommand is not read-only"


def _ip(args: list[str]) -> str | None:
    pos = _positionals(args, ("-n", "-netns", "-f", "-family"))
    writes = {"add", "del", "delete", "set", "flush", "change", "replace", "append", "prepend", "exec", "restore",
              "save", "attach", "detach", "up", "down", "monitor", "netns"}
    hit = writes.intersection(pos)
    return f"ip {sorted(hit)[0]} changes network state" if hit else None


def _sysctl(args: list[str]) -> str | None:
    if _has(args, "wp", ("--write", "--load", "--system")) or any("=" in a for a in args):
        return "sysctl write"
    return None


def _hostname(args: list[str]) -> str | None:
    if _positionals(args) or _has(args, "Fb", ("--file", "--boot")):
        return "hostname with an argument sets the host name"
    return None


def _mount(args: list[str]) -> str | None:
    return None if all(a in ("-l", "-v") for a in args) else "mount with arguments changes mounts"


def _hdb(args: list[str]) -> str | None:
    return None if args[:1] and args[0] in ("info", "version", "proc") else "HDB start/stop/kill changes the database"


def _hdbnsutil(args: list[str]) -> str | None:
    ok = {"-sr_state", "-sr_stateConfiguration", "-sr_stateHostMapping", "-printSystemInformation"}
    for a in args:
        if a not in ok and not re.match(r"^--sapcontrol=\d$", a):
            return f"hdbnsutil {a} is not a read-only action"
    return None if args else "hdbnsutil without an action"


def _hdbsettings(args: list[str]) -> str | None:
    scripts = {"systemReplicationStatus.py", "landscapeHostConfiguration.py", "systemOverview.py",
               "getTakeoverRecommendation.py"}
    if args and os.path.basename(args[0]) in scripts and all(a.startswith("-") for a in args[1:]):
        return None
    return "HDBSettings.sh may only run the read-only HANA status scripts"


def _hdbsql(args: list[str]) -> str | None:
    if _has(args, "Io", ()):
        return "hdbsql with an input or output file"
    values = ("-U", "-u", "-p", "-n", "-i", "-d", "-F", "-c", "-separatorownline", "-resultencoding")
    pos = _positionals(args, values)
    if len(pos) != 1:
        return "hdbsql needs exactly one SQL statement"
    sql = pos[0].strip().rstrip(";").strip()
    if ";" in sql or not re.match(r"^select\b", sql, re.I) or re.search(r"\binto\b", sql, re.I):
        return "only a single SELECT statement is auto-approved for hdbsql"
    return None


_SAPCONTROL_READ = {
    "GetProcessList", "GetSystemInstanceList", "GetVersionInfo", "GetInstanceProperties", "GetAlertTree",
    "GetAlerts", "GetStartProfile", "GetQueueStatistic", "ABAPGetWPTable", "GetAccessPointList", "EnqGetStatistic",
    "EnqGetLockTable", "J2EEGetProcessList", "HAGetFailoverConfig", "HACheckConfig", "HACheckFailoverConfig",
    "GetSystemUpdateList", "ParameterValue", "GetProcessParameter", "ListDeveloperTraces", "ListLogFiles",
}
_SAPHOSTCTRL_READ = {"ListInstances", "ListDatabases", "ListDatabaseSystems", "GetDatabaseStatus",
                     "GetComputerSystem", "GetCIMObject", "Ping"}


def _function_rule(allowed: set[str], tool: str) -> Rule:
    def rule(args: list[str]) -> str | None:
        if "-function" not in args or args.index("-function") + 1 >= len(args):
            return f"{tool} without -function"
        fn = args[args.index("-function") + 1]
        return None if fn in allowed else f"{tool} -function {fn} is not read-only"
    return rule


def _saptune(args: list[str]) -> str | None:
    pos = _positionals(args, ("--format", "--out"))
    if not pos:
        return "saptune without a command"
    if pos[0] in ("status", "version", "check", "help"):
        return None
    if pos[0] in ("daemon", "service") and pos[1:2] == ["status"]:
        return None
    if pos[0] in ("note", "solution") and pos[1:2] and pos[1] in ("list", "verify", "enabled", "applied", "show",
                                                                 "simulate"):
        return None
    if pos[0] == "staging" and pos[1:2] and pos[1] in ("status", "list", "diff", "is-enabled"):
        return None
    return f"saptune {' '.join(pos[:2])} changes tuning"


def _dnf(args: list[str]) -> str | None:
    pos = _positionals(args)
    if not pos:
        return None if _has(args, "", ("--version",)) else "dnf without a command"
    read = {"list", "info", "check-update", "updateinfo", "repolist", "repoquery", "provides", "whatprovides",
            "search", "deplist", "needs-restarting"}
    if pos[0] in read:
        return None
    if pos[0] == "history" and (len(pos) == 1 or pos[1] in ("list", "info", "userinstalled")):
        return None
    if pos[0] == "module" and pos[1:2] and pos[1] in ("list", "info"):
        return None
    return f"dnf {pos[0]} changes packages"


def _apt_get(args: list[str]) -> str | None:
    return None if _has(args, "s", ("--simulate", "--dry-run", "--just-print", "--no-act")) else \
        "apt-get without --simulate"


_SALT_FUNCS = {"test.ping", "test.version", "grains.items", "grains.item", "grains.get", "pkg.version",
               "pkg.list_upgrades", "pkg.list_patches", "pkg.list_pkgs", "status.uptime", "service.status",
               "network.ip_addrs"}


def _salt_call(args: list[str]) -> str | None:
    pos = _positionals(args, ("-l", "--log-level", "--out", "-c", "--config-dir"))
    return None if pos and pos[0] in _SALT_FUNCS else "salt function is not on the read-only list"


def _salt(args: list[str]) -> str | None:
    pos = _positionals(args, ("-l", "--log-level", "--out", "-t", "--timeout", "-b", "--batch"))
    return None if len(pos) >= 2 and pos[1] in _SALT_FUNCS else "salt function is not on the read-only list"


def _spacecmd(args: list[str]) -> str | None:
    pos = _positionals(args, ("-u", "-p", "-s", "--username", "--password", "--server"))
    if not pos:
        return "spacecmd without a command (interactive)"
    cmd = pos[0]
    if cmd in ("whoami", "whoamitalkingto", "get_serverversion", "get_apiversion", "get_certificateexpiration") \
            or cmd.startswith("report_") \
            or re.match(r"^[a-z]+_(list[a-z]*|details|search[a-z]*|find[a-z]*|info|summary|show[a-z]*|errata[a-z]*)$", cmd):
        return None
    return f"spacecmd {cmd} is not a read-only command"


def _podman(args: list[str]) -> str | None:
    pos = _positionals(args, ("-n", "--tail", "--since", "--format", "-f", "--filter"))
    if not pos:
        return "container command missing"
    if pos[0] in ("ps", "logs", "inspect", "images", "version", "info", "port", "top"):
        return "logs --follow never exits" if pos[0] == "logs" and "--follow" in args else None
    if pos[0] == "stats" and "--no-stream" in args:
        return None
    if pos[0] in ("volume", "network", "pod") and pos[1:2] and pos[1] in ("ls", "list", "inspect", "ps"):
        return None
    return f"container command '{pos[0]}' is not read-only"


def _firewall_cmd(args: list[str]) -> str | None:
    pattern = re.compile(r"^--(state|version|permanent|check-config|zone=.*|list-[a-z-]+|get-[a-z-]+|"
                         r"query-[a-z-]+(=.*)?|info-[a-z-]+(=.*)?)$")
    bad = [a for a in args if not pattern.match(a)]
    return f"firewall-cmd {bad[0]} changes the firewall" if bad else None


def _openssl(args: list[str]) -> str | None:
    if not args or args[0] not in ("x509", "verify", "version", "ciphers", "crl"):
        return "openssl subcommand is not on the read-only list"
    return "openssl writes an output file" if {"-out", "-keyout"} & set(args) else None


def _kubectl(args: list[str]) -> str | None:
    pos = _positionals(args, ("-n", "--namespace", "-o", "--output", "-l", "--selector", "--context", "-c",
                              "--container", "--tail", "--since"))
    read = {"get", "describe", "logs", "top", "version", "cluster-info", "api-resources", "explain", "events"}
    if not pos or pos[0] not in read:
        return "kubectl verb is not read-only"
    return "kubectl --watch/--follow never exits" if _has(args, "wf", ("--watch", "--follow")) else None


def _iscsiadm(args: list[str]) -> str | None:
    if _has(args, "ulokRtD", ("--logout", "--login", "--op", "--rescan", "--killiscsid", "--type", "--discover")):
        return "iscsiadm action changes sessions or the node database"
    return None


def _last_is(*words: str) -> Rule:
    def rule(args: list[str]) -> str | None:
        return None if args and args[-1] in words else "not a list/show invocation"
    return rule


RULES: dict[str, Rule] = {name: ANY for name in """
    cat head tail grep egrep fgrep zgrep zcat wc cut tr column nl tac rev fold expand comm strings od hexdump
    ls stat df du free uptime uname whoami id groups ps pgrep pstree vmstat iostat mpstat lscpu lsblk lsmem
    lsmod lspci lsscsi lsusb lsof blkid findmnt nproc getent ss netstat dig nslookup host who w last lastlog ipcs
    file md5sum sha1sum sha256sum diff cmp basename dirname readlink realpath which whereis true false test [
    echo printf pwd cd lvs vgs pvs lvdisplay vgdisplay pvdisplay lvscan numastat nfsstat showmount getenforce
    sestatus aa-status apparmor_status SAPHanaSR-showAttr cs_clusterstate cs_show_sbd_devices lsattr getfacl
    namei tree locale lslocks lsns lsipc lslogins arch dmidecode systemd-detect-virt virt-what lsinitrd modinfo
    crm_verify ausearch aureport dpkg-query apt-cache needs-restarting traceroute tracepath lshw zramctl type
    getsebool
""".split()}

RULES.update({
    "sort": deny("o", ("--output",), "sort -o writes a file"),
    "uniq": lambda a: None if len(_positionals(a, ("-f", "-s", "-w"))) <= 1 else "uniq with an output file",
    "awk": _awk, "gawk": _awk, "sed": _sed, "find": _find, "curl": _curl,
    "date": deny("s", ("--set",), "date --set changes the clock"),
    "hostname": _hostname, "mount": _mount, "sysctl": _sysctl, "ip": _ip,
    "dmesg": deny("cCDEn", ("--clear", "--read-clear", "--console-off", "--console-on", "--console-level")),
    "journalctl": deny("", ("--vacuum-size", "--vacuum-time", "--vacuum-files", "--rotate", "--flush", "--sync",
                            "--relinquish-var", "--setup-keys", "--update-catalog", "--follow"),
                       "journalctl maintenance or follow mode"),
    "top": both(need("b", (), "top must run in batch mode: top -b -n 1"), need("n", (), "top needs -n")),
    "iotop": both(need("b", ("--batch",), "iotop must run with -b"), need("n", ("--iter",), "iotop needs -n")),
    "slabtop": need("o", ("--once",), "slabtop must run with -o"),
    "ping": both(need("c", (), "ping needs -c <count>"), deny("f", ("--flood",), "ping flood")),
    "sar": deny("o", (), "sar -o writes a data file"),
    "pidstat": deny("e", (), "pidstat -e executes a program"),
    "rpcinfo": deny("d", (), "rpcinfo -d removes a registration"),
    "swapon": only({"--show", "-s", "--summary", "--noheadings", "--bytes", "--raw"}, positionals=False),
    "ulimit": lambda a: None if all(re.match(r"^-[A-Za-z]+$", x) for x in a) else "ulimit with a value sets limits",
    "chage": both(need("l", ("--list",), "chage without -l changes password ageing"), deny("dEImMW", ())),
    "passwd": only({"-S", "--status", "-a", "--all"}),
    "faillock": deny("", ("--reset",)),
    "ethtool": only({"-i", "-S", "-k", "-g", "-c", "-a", "-T", "-m", "-P", "--show-features", "--driver",
                     "--statistics", "--show-ring", "--show-coalesce", "--show-pause"}),
    "iptables": only({"-L", "-S", "-n", "-v", "-nL", "-nvL", "-vnL", "--list", "--list-rules", "--line-numbers",
                      "--numeric", "--verbose"}, {"-t", "--table"}),
    "nft": sub({"list"}),
    "wicked": sub({"show", "ifstatus", "show-config", "show-xml"}),
    "resolvectl": sub({"status", "query", "statistics", "dns", "domain"}, allow_none=True),
    "systemctl": _systemctl,
    "systemd-analyze": sub({"blame", "time", "critical-chain", "verify", "security", "dump"}, allow_none=True),
    "timedatectl": sub({"status", "show", "timesync-status", "show-timesync", "list-timezones"}, allow_none=True),
    "hostnamectl": sub({"status"}, allow_none=True),
    "localectl": sub({"status", "list-locales", "list-keymaps"}, allow_none=True),
    "loginctl": sub({"list-sessions", "list-users", "list-seats", "show-session", "show-user", "session-status",
                     "user-status"}, allow_none=True),
    "chronyc": sub({"tracking", "sources", "sourcestats", "activity", "ntpdata", "serverstats", "selectdata",
                    "rtcdata", "clients", "smoothing"}, ("-h", "-p")),
    "firewall-cmd": _firewall_cmd,
    "tuned-adm": sub({"active", "list", "verify", "recommend", "profile_info", "profile_mode"}),
    "cpupower": sub({"frequency-info", "idle-info", "info"}),
    "numactl": only({"-H", "--hardware", "-s", "--show"}, positionals=False),
    "multipath": only({"-l", "-ll", "-d", "-v0", "-v1", "-v2", "-v3"}),
    "multipathd": sub({"show", "list"}),
    "mdadm": only({"--detail", "-D", "--examine", "-E", "--query", "-Q", "--detail-platform", "--scan", "-s", "-v",
                   "--brief", "-b", "--version", "--verbose"}),
    "smartctl": only({"-a", "-H", "-i", "-A", "-x", "-c", "--all", "--health", "--info", "--attributes", "--scan"},
                     {"-l", "-d"}),
    "exportfs": only({"-v", "-s"}, positionals=False),
    "nvme": sub({"list", "smart-log", "id-ctrl", "list-subsys", "version"}),
    "iscsiadm": _iscsiadm,
    "auditctl": only({"-l", "-s"}, positionals=False),
    "kdumpctl": sub({"status", "showmem"}),
    "grub2-editenv": _last_is("list"),
    "efibootmgr": only({"-v", "--verbose"}, positionals=False),
    "mokutil": only({"--sb-state", "--list-enrolled", "--list-new"}, positionals=False),
    "bootctl": sub({"status", "list"}, allow_none=True),
    "openssl": _openssl,
    # ── packages and registration ──
    "zypper": sub({"lu", "list-updates", "lp", "list-patches", "patch-check", "pchk", "lr", "repos", "ls",
                   "services", "info", "if", "se", "search", "patches", "packages", "pa", "patterns", "products",
                   "pd", "lifecycle", "ps", "needs-rebooting", "versioncmp", "licenses", "locks", "ll",
                   "patch-info", "pattern-info", "product-info", "what-provides", "wp", "targetos"}),
    "rpm": _rpm,
    "snapper": sub({"list", "ls", "status", "diff", "get-config", "list-configs"}, ("-c", "--config", "-t", "--type")),
    "btrfs": _btrfs,
    "SUSEConnect": only({"--status", "-s", "--status-text", "--list-extensions", "-l", "--version", "--debug"},
                        positionals=False),
    "suseconnect": only({"--status", "-s", "--status-text", "--list-extensions", "-l", "--version", "--debug"},
                        positionals=False),
    "klp": sub({"status", "patches", "blocking", "info"}),
    "kgr": sub({"status", "patches", "blocking"}),
    "subscription-manager": sub({"status", "list", "identity", "version"}),
    "dnf": _dnf, "yum": _dnf,
    "apt": sub({"list", "show", "policy", "search", "depends", "rdepends"}),
    "apt-get": _apt_get,
    "apt-mark": sub({"showhold", "showauto", "showmanual"}),
    "dpkg": lambda a: None if a[:1] and a[0] in ("-l", "--list", "-s", "--status", "-L", "--listfiles", "-S",
                                                 "--search", "-p", "--print-avail", "--get-selections", "-C",
                                                 "--audit", "--print-architecture", "--verify", "-V") else
    "dpkg mode is not a query",
    # ── Pacemaker / Corosync / SBD ──
    "crm": _crm, "crm_mon": _crm_mon, "crm_resource": _crm_resource,
    "crmadmin": only({"-D", "-S", "-N", "-q", "-V", "--dc_lookup", "--status", "--nodes", "--quiet"}, {"-t"}),
    "crm_attribute": _query_only("G", ("--query",), "vDUB", ("--update", "--delete")),
    "attrd_updater": _query_only("QA", ("--query", "--query-all"), "vUBDR", ("--update", "--delete", "--refresh")),
    "crm_failcount": _query_only("G", ("--query",), "vD", ("--update", "--delete")),
    "crm_standby": _query_only("G", ("--query",), "vD", ("--update", "--delete")),
    "crm_simulate": deny("OGD", ("--save-output", "--save-graph", "--save-dotfile"), "crm_simulate writes a file"),
    "crm_node": only({"-l", "--list", "-n", "--name", "-q", "--quorum", "-p", "--partition", "-i", "--cluster-id"},
                     positionals=False),
    "cibadmin": _query_only("Q", ("--query",), "CMRDEUBS", ("--create", "--modify", "--replace", "--delete",
                                                            "--erase", "--upgrade", "--bump", "--sync")),
    "corosync-cfgtool": only({"-s", "-b", "-n"}, positionals=False),
    "corosync-quorumtool": only({"-s", "-l", "-p", "-i", "-H"}, {"-o"}, positionals=False),
    "corosync-cmapctl": only({"-b"}, {"-g", "-m"}),
    "sbd": _sbd,
    "stonith_admin": only({"-L", "--list-registered", "-I", "--list-installed", "-M", "--metadata", "-V", "-q"},
                          {"-l", "--list", "-Q", "--query", "-H", "--history", "-a", "--agent", "-t",
                           "--output-as", "-s", "--list-targets"}, positionals=False),
    # ── SAP ──
    "HDB": _hdb, "hdbnsutil": _hdbnsutil, "HDBSettings.sh": _hdbsettings, "hdbsql": _hdbsql,
    "hdbuserstore": lambda a: None if a[:1] == ["list"] or a[:1] == ["List"] else "hdbuserstore changes the key store",
    "sapcontrol": _function_rule(_SAPCONTROL_READ, "sapcontrol"),
    "saphostctrl": _function_rule(_SAPHOSTCTRL_READ, "saphostctrl"),
    "saptune": _saptune,
    "disp+work": only({"-v", "-V", "-version"}, positionals=False),
    "trento-agent": sub({"version", "id", "facts", "help"}),
    # ── SUSE Multi-Linux Manager / Salt / containers ──
    "salt-call": _salt_call, "venv-salt-call": _salt_call, "salt": _salt,
    "salt-minion": only({"--version", "--versions-report"}, positionals=False),
    "venv-salt-minion": only({"--version", "--versions-report"}, positionals=False),
    "salt-key": only({"-L", "--list-all", "-F", "--finger-all"}, {"-l", "--list", "-f", "--finger"}, positionals=False),
    "salt-run": sub({"manage.status", "manage.up", "manage.down", "jobs.list_jobs", "jobs.active",
                     "jobs.lookup_jid"}),
    "spacecmd": _spacecmd,
    "mgradm": sub({"status", "version", "inspect"}),
    "mgrpxy": sub({"status", "version"}),
    "podman": _podman, "docker": _podman, "kubectl": _kubectl,
    "helm": sub({"list", "ls", "status", "get", "history", "version"}, ("-n", "--namespace")),
})

_SAFE_ENV = re.compile(r"^(LANG|LANGUAGE|LC_[A-Z]+|TZ|COLUMNS|LINES)$")

_SENSITIVE_PATH = re.compile(
    r"(/etc/g?shadow|/etc/security/opasswd|/etc/sudoers|authkey|ssh_host_[a-z0-9]+_key$|/\.ssh/id_[a-z0-9]+$|"
    r"\.(pem|key|p12|pfx|jks|keytab)$|SSFS_[A-Z0-9]+\.(KEY|DAT)|rsecssfs|/\.hdb(/|$)|/etc/zypp/credentials\.d|"
    r"\.spacecmd/config|\.pgpass$|\.netrc$|/etc/salt/pki|/proc/(\d+|self)/environ|/etc/sysconfig/sbd\.key)",
    re.I,
)

# ── shell splitting ─────────────────────────────────────────────────────────


class _NotReadOnly(Exception):
    pass


def _split_pipeline(command: str) -> list[str]:
    """Split on | || && ; outside quotes; refuse substitution, subshells and file redirection."""
    segments: list[str] = []
    cur: list[str] = []
    quote = ""
    i, n = 0, len(command)

    def flush() -> None:
        seg = "".join(cur).strip()
        if seg:
            segments.append(seg)
        cur.clear()

    while i < n:
        c = command[i]
        nxt = command[i + 1] if i + 1 < n else ""
        if quote == "'":
            cur.append(c)
            if c == "'":
                quote = ""
            i += 1
            continue
        if c == "\\" and nxt:
            cur.append(c + nxt)
            i += 2
            continue
        if c == "`" or (c == "$" and nxt == "("):
            raise _NotReadOnly("command substitution")
        if quote == '"':
            cur.append(c)
            if c == '"':
                quote = ""
            i += 1
            continue
        if c in "'\"":
            quote = c
            cur.append(c)
        elif c in ";\n":
            flush()
        elif c == "|":
            flush()
            if nxt in "|&":
                i += 1
        elif c == "&":
            if nxt == "&":
                flush()
                i += 1
            elif nxt == ">":
                pass  # `&>` handled by the redirect branch on the next character
            else:
                raise _NotReadOnly("background execution (&)")
        elif c == ">":
            while cur and cur[-1].isdigit() and (len(cur) == 1 or cur[-2].isspace()):
                cur.pop()  # drop the fd number of `2>`
            j = i + 1
            if j < n and command[j] == ">":
                j += 1
            while j < n and command[j] == " ":
                j += 1
            k = j
            while k < n and not command[k].isspace() and command[k] not in ";|&<>":
                k += 1
            if k < n and command[j:k] == "" and command[j] == "&":  # `>&1`
                k = j + 1
                while k < n and command[k].isdigit():
                    k += 1
            target = command[j:k]
            if target not in ("/dev/null", "&1", "&2"):
                raise _NotReadOnly(f"output redirection to {target or 'a file'}")
            cur.append(" ")
            i = k
            continue
        elif c == "<":
            if nxt in "(<":
                raise _NotReadOnly("here-document or process substitution")
            cur.append(" ")
        elif c in "()":
            raise _NotReadOnly("subshell or grouping")
        else:
            cur.append(c)
        i += 1
    if quote:
        raise _NotReadOnly("unterminated quote")
    flush()
    return segments


def _classify_tokens(tokens: list[str], extra: frozenset[str], depth: int) -> str | None:
    if depth > 4:
        return "command nesting too deep"
    while tokens and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tokens[0]):
        name = tokens[0].split("=", 1)[0]
        if not _SAFE_ENV.match(name):
            return f"sets environment variable {name}"
        tokens = tokens[1:]
    if not tokens:
        return None
    cmd, args = os.path.basename(tokens[0]), tokens[1:]

    if cmd == "sudo":
        rest = list(args)
        while rest and rest[0].startswith("-"):
            flag = rest.pop(0)
            if flag in ("-u", "-g", "--user", "--group") and rest:
                rest.pop(0)
            elif flag in ("-l", "-ll", "-v") and not rest:
                return None
            elif flag not in ("-n", "-E", "-H", "-i", "--non-interactive"):
                return f"sudo {flag}"
        return _classify_tokens(rest, extra, depth + 1) if rest else "sudo without a command"
    if cmd in ("su", "runuser", "sh", "bash"):
        for idx, a in enumerate(args):
            if re.match(r"^-[a-z]*c$", a) or a == "--command":
                if idx + 1 < len(args):
                    return _classify_string(args[idx + 1], extra, depth + 1)
        return f"{cmd} without -c is an interactive shell"
    if cmd in ("timeout", "nice", "ionice", "time"):
        values = {"timeout": ("-k", "-s", "--kill-after", "--signal"), "nice": ("-n",), "ionice": ("-c", "-n", "-p"),
                  "time": ()}[cmd]
        rest, skip = [], False
        for idx, a in enumerate(args):
            if skip:
                skip = False
                continue
            if a.startswith("-") and len(a) > 1:
                skip = a in values
                continue
            rest = args[idx:]
            break
        if cmd == "timeout":
            rest = rest[1:]  # duration
        return _classify_tokens(rest, extra, depth + 1) if rest else f"{cmd} without a command"
    if cmd == "command":
        return None if args[:1] in (["-v"], ["-V"]) else "command builtin without -v"
    if cmd == "mgrctl":
        if args[:1] == ["exec"]:
            rest = args[1:]
            while rest and rest[0].startswith("-") and rest[0] != "--":
                if rest.pop(0) in ("-e", "--env", "--backend") and rest:
                    rest.pop(0)
            if rest[:1] == ["--"]:
                rest = rest[1:]
            return _classify_string(shlex.join(rest), extra, depth + 1) if rest else "mgrctl exec without a command"
        if args[:2] == ["api", "get"]:
            return None
        return "mgrctl subcommand is not read-only"

    for a in args:
        if _SENSITIVE_PATH.search(a):
            return f"touches secret material ({a})"
    rule = RULES.get(cmd)
    if rule is None:
        return None if cmd in extra else f"'{cmd}' is not on the read-only allowlist"
    return rule(args)


def _classify_string(command: str, extra: frozenset[str], depth: int) -> str | None:
    try:
        segments = _split_pipeline(command)
    except _NotReadOnly as exc:
        return str(exc)
    if not segments:
        return "empty command"
    for seg in segments:
        try:
            tokens = shlex.split(seg)
        except ValueError:
            return "unparseable quoting"
        reason = _classify_tokens(tokens, extra, depth)
        if reason:
            return reason
    return None


# ── catastrophic commands (never allowed, even in an approved plan) ─────────

_PROTECTED_DIRS = {"", "/etc", "/usr", "/var", "/boot", "/bin", "/sbin", "/lib", "/lib64", "/hana", "/hana/data",
                   "/hana/log", "/hana/shared", "/sapmnt", "/usr/sap", "/home", "/root", "/opt", "/srv", "/dev",
                   "/proc", "/sys", "/run", "/var/lib"}

_BLOCKED = [
    (re.compile(r"\bmkfs(\.\w+)?\b"), "formats a filesystem"),
    (re.compile(r"\b(wipefs|shred|blkdiscard)\b"), "wipes a device or file irrecoverably"),
    (re.compile(r"\bdd\b[^|;&]*\bof=/dev/"), "dd onto a block device"),
    (re.compile(r">\s*/dev/(sd|nvme|vd|xvd|dm-|mapper/)"), "writes directly to a block device"),
    (re.compile(r"\bsgdisk\b[^|;&]*(-Z|--zap)"), "destroys a partition table"),
    (re.compile(r":\(\)\s*\{"), "fork bomb"),
    (re.compile(r"/proc/sysrq-trigger"), "kernel sysrq trigger"),
    (re.compile(r"\bcrm\s+configure\s+erase\b"), "erases the whole cluster configuration"),
    (re.compile(r"\bcibadmin\b[^|;&]*(\s-E\b|--erase)"), "erases the cluster CIB"),
    (re.compile(r"\bsbd\b[^|;&]*\btest-watchdog\b"), "resets the node via the watchdog"),
    (re.compile(r"\b(chmod|chown)\b[^|;&]*\s-[A-Za-z]*R[A-Za-z]*\s[^|;&]*\s/(\s|$)"), "recursive permission change on /"),
    (re.compile(r"\b(podman|docker)\s+system\s+reset\b"), "deletes every container, image and volume"),
]


def blocked_reason(command: str) -> str | None:
    """Reason a command is refused outright, or None."""
    for pattern, why in _BLOCKED:
        if pattern.search(command):
            return why
    for seg in re.split(r"[|;&\n]+", command):
        try:
            tokens = shlex.split(seg)
        except ValueError:
            continue
        while tokens and tokens[0] in ("sudo", "-n", "nice", "time"):
            tokens = tokens[1:]
        if tokens and os.path.basename(tokens[0]) == "rm" and _has(tokens[1:], "rR", ("--recursive",)):
            for a in tokens[1:]:
                if a.startswith("-"):
                    continue
                target = re.sub(r"/\*$", "", a).rstrip("/")
                if target in _PROTECTED_DIRS:
                    return f"recursive delete of {a}"
    return None


def classify(command: str, extra_readonly: Iterable[str] = ()) -> Verdict:
    command = command.strip()
    if not command:
        return Verdict("write", "empty command")
    why = blocked_reason(command)
    if why:
        return Verdict("blocked", why)
    reason = _classify_string(command, frozenset(extra_readonly), 0)
    return Verdict("read") if reason is None else Verdict("write", reason)


# ── risk scoring for remediation plans ──────────────────────────────────────

_HIGH = [
    (r"\b(reboot|shutdown|poweroff|halt)\b|\binit\s+[06]\b|systemctl\s+(reboot|poweroff|halt|kexec)", "reboots or powers off the host"),
    (r"\bcrm\s+(-\S+\s+)*node\s+(standby|fence|delete)|\bcrm\s+(-\S+\s+)*cluster\s+(stop|restart|remove)", "takes a cluster node out of service"),
    (r"\bcrm\s+(-\S+\s+)*resource\s+(stop|move|migrate|ban)|crm_resource\b.*(--move|--ban|\s-M\b|\s-B\b)", "stops or moves a cluster resource"),
    (r"\bstonith_admin\b.*(\s-[FB]\b|--fence|--reboot)|\bcrm\s+(-\S+\s+)*configure\s+(delete|load|property\s+stonith-enabled=false)", "fences a node or rewrites cluster configuration"),
    (r"\bHDB\s+(stop|kill|restart)|sapcontrol\b.*-function\s+(Stop|StopSystem|RestartSystem|RestartInstance|StopService|InstanceStop)", "stops SAP HANA or an SAP instance"),
    (r"hdbnsutil\s+-sr_(takeover|register|unregister|disable|cleanup)", "changes HANA system replication topology"),
    (r"systemctl\s+(stop|restart|disable|mask)\s+\S*(pacemaker|corosync|sbd|sapinit|SAP)", "stops cluster or SAP services"),
    (r"\bzypper\b.*\s(dup|dist-upgrade|patch|up|update|rm|remove|migration)\b|\brpm\s+-e\b", "installs patches or removes packages"),
    (r"\b(dnf|yum)\b.*\s(upgrade|update|remove|erase|distro-sync)\b|\bapt(-get)?\b.*\s(upgrade|dist-upgrade|full-upgrade|remove|purge)\b", "updates or removes packages"),
    (r"\brm\s+(-\S+\s+)*-\S*[rR]|\bkill\s+(-9|-KILL|-s\s+KILL)|\bpkill\b", "recursive delete or forced kill"),
    (r"\bsbd\b.*\bcreate\b|\b(fdisk|parted|lvremove|vgremove|pvremove|lvreduce)\b|\bsnapper\b.*\brollback\b", "storage, SBD or snapshot rollback operation"),
    (r"\b(podman|docker)\b[^|;&]*\bvolume\s+(rm|remove|prune)\b|\b(podman|docker)\b[^|;&]*\bprune\b[^|;&]*--volumes", "deletes container volumes and the data in them"),
    (r"\b(podman|docker)\s+(container\s+|image\s+)?(stop|kill|rm|rmi)\b[^|;&]*(\s-[A-Za-z]*a[A-Za-z]*\b|--all\b|\$\()", "stops or removes all containers or images"),
    (r"\b(podman|docker)\s+(system|image|container|network)\s+prune\b", "removes unused containers, images or networks"),
    (r"\b(mgradm|mgrpxy)\s+(stop|uninstall)\b", "stops or removes SUSE Multi-Linux Manager"),
    (r"\bvirsh\s+(-\S+\s+)*(destroy|undefine|vol-delete|pool-delete)\b", "forces off or removes a virtual machine or its storage"),
]
_MEDIUM = [
    (r"systemctl\s+(start|stop|restart|reload|enable|disable|mask|unmask)\b", "changes a systemd unit"),
    (r"\bzypper\b.*\s(in|install|ar|addrepo|rr|removerepo|mr|modifyrepo|al|addlock)\b|\b(dnf|yum|apt|apt-get)\b.*\sinstall\b", "installs packages or changes repositories"),
    (r"\bsaptune\b.*\s(apply|revert|enable|disable|start|stop)\b", "changes saptune tuning"),
    (r"\bcrm\s", "changes the cluster"),
    (r"\bcrm_resource\b|\bcrm_attribute\b|\bcibadmin\b", "changes the cluster"),
    (r"\bsysctl\b|\bsed\s+-\S*i|\btee\b|>>?", "edits system configuration"),
    (r"\b(dracut|mkinitrd|grub2-\w+)\b", "rebuilds boot artefacts"),
]


def assess_risk(commands: Iterable[str]) -> tuple[str, list[str]]:
    """Heuristic risk floor for a set of commands: ('low'|'medium'|'high', reasons)."""
    level, reasons = "low", []
    for cmd in commands:
        for pattern, why in _HIGH:
            if re.search(pattern, cmd) and why not in reasons:
                level = "high"
                reasons.append(why)
        if level != "high":
            for pattern, why in _MEDIUM:
                if re.search(pattern, cmd) and why not in reasons:
                    level = "medium"
                    reasons.append(why)
    return level, reasons


_REDACT = re.compile(
    r"(?i)\b(password|passwd|pwd|secret|token|api[_-]?key|private[_-]?key)(\"?\s*[=:]\s*\"?)([^\s\"',;]{3,})"
)


def redact(text: str) -> str:
    """Mask obvious credentials in command output before it is stored or shown to the model."""
    return _REDACT.sub(lambda m: f"{m.group(1)}{m.group(2)}***", text)
