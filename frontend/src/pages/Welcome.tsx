import { AnimatePresence, motion, useMotionValueEvent, useReducedMotion, useScroll, type Variants } from "framer-motion";
import {
  ArrowRight, ArrowUp, Ban, Boxes, Braces, ClipboardList, Cpu, Drama, Eye, FileText, Fingerprint, FolderLock, History,
  LayoutDashboard, LockKeyhole, Menu, MessageSquareText, Network, Package, Plug, ScanSearch, ScrollText, Server,
  ShieldCheck, SquareTerminal, Undo2, UserCheck, UserCog, Wand2, X, type LucideIcon,
} from "lucide-react";
import { useEffect, useRef, useState, type KeyboardEvent, type MouseEvent, type ReactNode, type RefObject } from "react";
import { Access, ProfileTile } from "../app/roles";
import { ThemeToggle } from "../app/ThemePicker";
import { Ambient } from "../components/Ambient";
import { Button, CopyAct, EASE, Logo, cx } from "../components/ui";
import { ROLES } from "../lib/builtinRoles";
import { useStore } from "../lib/store";
import { Preview } from "./Preview";

/* What KernelAgent is, before anything is asked of the visitor. Every statement here describes behaviour the
   engine enforces; nothing is a claim about results. */

const NAV: [string, string, LucideIcon][] = [
  ["dashboard", "Dashboard", LayoutDashboard],
  ["roles", "Roles", Drama],
  ["how", "Workflow", ScanSearch],
  ["limits", "Guardrails", ShieldCheck],
  ["skills", "Runbooks", FileText],
  ["deploy", "Deploy", Server],
];

/* Screenshots of the real interface, in public/screens/. Retake them when a screen changes. */
const SCREENS: { id: string; label: string; icon: LucideIcon; file: string; caption: string }[] = [
  { id: "start", label: "Start", icon: LayoutDashboard, file: "start.webp",
    caption: "What is connected, the runbooks and the indexed SUSE documentation, and the first questions to ask." },
  { id: "roles", label: "Act as a role", icon: Drama, file: "roles.webp",
    caption: "Every chat can start in a role. Read-only roles can't propose a change; the others propose, and you approve." },
  { id: "profiles", label: "Role profiles", icon: UserCog, file: "profiles.webp",
    caption: "Each role with its runbooks and its access. Write your own here, or as a Markdown file." },
  { id: "setup", label: "Setup", icon: Wand2, file: "setup.webp",
    caption: "A model, a host and your connectors, in that order. Every step can be skipped and changed later." },
];

const ROLE_EFFECTS: { icon: LucideIcon; title: string; text: string }[] = [
  { icon: MessageSquareText, title: "It works in that role", text: "The profile's instructions become part of what the agent is told." },
  { icon: FileText, title: "It loads the right runbooks first", text: "For example the RCA report and cluster triage runbooks." },
  { icon: LockKeyhole, title: "It only gets that role's tools", text: "Read-only and blocked tools are enforced on every call, not asked of the model." },
];

const PROFILE = `---
name: k8s-rca
title: Kubernetes RCA
description: Root cause of failing pods and nodes.
read_only: true
skills: [rca-report, service-triage]
deny_tools: [ssh_run]
starters:
  - Why is the payments deployment crash-looping?
---
You investigate Kubernetes incidents. Start from
the events and logs of the failing pods, then the
node. Always finish with an RCA report.`;

const DISTROS = ["SLES 15 SP5 and newer", "SLES 16", "SLES for SAP Applications", "openSUSE Leap 15.5+", "openSUSE Tumbleweed"];

const DEPLOY_STEPS: { icon: LucideIcon; title: string; text: string }[] = [
  { icon: Package, title: "Install the package on one admin host",
    text: "The RPM from the release page. Other distributions with glibc 2.31 or newer use the install script." },
  { icon: Server, title: "Start the service",
    text: "A hardened systemd unit, running as its own kernelagent user. Settings go in /etc/kernelagent/kernelagent.env." },
  { icon: Network, title: "Reach the fleet over SSH",
    text: "Nothing is installed on the nodes. Authorise KernelAgent's key on the hosts it may log in to." },
];

const DEPLOY_FACTS: { icon: LucideIcon; text: string }[] = [
  { icon: FolderLock, text: "Data in /var/lib/kernelagent, private to the service" },
  { icon: LockKeyhole, text: "Listens on 127.0.0.1: use an SSH tunnel or a TLS proxy" },
  { icon: ShieldCheck, text: "No root, no new privileges, read-only system" },
];

const PROMISES: { icon: LucideIcon; text: string }[] = [
  { icon: ScanSearch, text: "Investigates over SSH with read-only commands" },
  { icon: ClipboardList, text: "Writes a plan with a rollback for every step" },
  { icon: ShieldCheck, text: "Changes nothing until you approve" },
];

const STEPS: { name: string; text: string; icon: LucideIcon }[] = [
  { name: "Ask", icon: MessageSquareText,
    text: "Describe the problem in plain words. Address hosts by name, by tag, or all at once." },
  { name: "Investigate", icon: ScanSearch,
    text: "It loads the matching runbook, searches the official SUSE documentation and runs read-only checks over SSH. A command it cannot prove read-only is refused." },
  { name: "Plan", icon: ClipboardList,
    text: "To change anything, it writes a plan: the hosts, each command, how to verify it, how to undo it, and which files to back up first." },
  { name: "Approve", icon: ShieldCheck,
    text: "You read the commands and decide. High-risk plans need an explicit acknowledgement. Nothing has run on a host before this point." },
  { name: "Run and roll back", icon: Undo2,
    text: "One host at a time. The first failure stops the rollout and rolls that host back. An applied plan keeps its Roll back button." },
  { name: "Remember", icon: History,
    text: "The outcome is recorded as an incident. When a similar problem comes up, the agent starts from that record, not from zero." },
];

type Tone = "ok" | "warn" | "danger";
const TONES: Record<Tone, { icon: string; edge: string }> = {
  ok: { icon: "bg-ok/12 text-ok ring-ok/25", edge: "via-ok/60" },
  warn: { icon: "bg-warn/12 text-warn ring-warn/25", edge: "via-warn/60" },
  danger: { icon: "bg-danger/12 text-danger ring-danger/25", edge: "via-danger/60" },
};

const LIMITS: { who: string; what: string; text: string; icon: LucideIcon; tone: Tone; examples: string[] }[] = [
  { who: "On its own", what: "Read", icon: Eye, tone: "ok", text: "Checks that only read run without asking.",
    examples: ["crm_mon -1 -r", "zypper lp", "journalctl -u sshd -n 100", "hdbnsutil -sr_state"] },
  { who: "After you approve", what: "Change", icon: UserCheck, tone: "warn", text: "Runs only from a plan you approved, one host at a time.",
    examples: ["zypper patch", "systemctl restart chronyd", "crm resource cleanup"] },
  { who: "Never", what: "Destroy", icon: Ban, tone: "danger", text: "Refused by KernelAgent, even inside an approved plan.",
    examples: ["rm -rf /", "mkfs", "dd to a device", "erasing the cluster configuration"] },
];

const ANATOMY = ["When to use it", "The read-only checks", "How to read their output", "The fixes worth proposing"];
const BUILT_IN = ["SAP HANA", "Pacemaker", "Patching", "CVEs", "Live patching"];

const NEEDS: { icon: LucideIcon; title: string; text: string; options: string[] }[] = [
  { icon: Cpu, title: "A model", options: ["OpenAI-compatible", "Anthropic", "Local endpoint"],
    text: "Your own API key or a local endpoint. Any model that can call tools." },
  { icon: Server, title: "SSH access to a host", options: ["KernelAgent key pair", "Password", "Your own key"],
    text: "KernelAgent has its own key pair. Add its public key to the machines it may log in to." },
  { icon: Plug, title: "MCP servers, if you have them", options: ["Trento", "SUSE Multi-Linux Manager", "Prometheus", "Loki"],
    text: "Any MCP endpoint. The agent is given only their read-only tools." },
];

const SECURITY: { icon: LucideIcon; text: string }[] = [
  { icon: LockKeyhole, text: "Credentials encrypted at rest" },
  { icon: Fingerprint, text: "Host keys pinned on first contact" },
  { icon: ScrollText, text: "Audit log of every decision" },
  { icon: ShieldCheck, text: "Role profiles with enforced limits" },
];
const RUN_IT: { icon: LucideIcon; text: string }[] = [
  { icon: Package, text: "RPM and systemd service for SLES and openSUSE" },
  { icon: Boxes, text: "One binary for Linux, macOS and Windows" },
  { icon: LockKeyhole, text: "Listens on 127.0.0.1, with a local token" },
  { icon: SquareTerminal, text: "From source with ./run.sh" },
];

const SKILL = `---
name: chrony-time-sync
description: Find out why a host's clock is off or chronyd is not
  synchronising. Use for time drift alerts and NTP errors.
metadata:
  kernelagent:
    category: linux
---
# Chrony time sync

## Diagnose
timedatectl
chronyc tracking
chronyc sources -v
journalctl -u chronyd -n 50 --no-pager

## Remediation patterns
Restart after a config fix: step \`systemctl restart chronyd\`,
verify \`chronyc tracking\`, undo by restoring /etc/chrony.conf.`;

/* ── motion ─────────────────────────────────────────────────────────────── */

const group: Variants = { hidden: {}, show: { transition: { staggerChildren: 0.07 } } };
const item: Variants = { hidden: { opacity: 0, y: 18 }, show: { opacity: 1, y: 0, transition: { duration: 0.6, ease: EASE } } };
const inView = { initial: "hidden", whileInView: "show", viewport: { once: true, amount: 0.15 } } as const;

function Reveal({ children, className, delay = 0 }: { children: ReactNode; className?: string; delay?: number }) {
  return (
    <motion.div initial={{ opacity: 0, y: 16 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true, amount: 0.2 }}
      transition={{ duration: 0.6, ease: EASE, delay }} className={className}>
      {children}
    </motion.div>
  );
}

/* ── building blocks ────────────────────────────────────────────────────── */

function Eyebrow({ children }: { children: ReactNode }) {
  return (
    <span className="ka-badge inline-flex items-center gap-2 rounded-full px-3.5 py-1 text-[11px] font-bold uppercase tracking-[0.12em] text-ok backdrop-blur-md">
      <span className="size-1.5 rounded-full bg-accent-text shadow-[0_0_8px_var(--accent)]" aria-hidden />{children}
    </span>
  );
}

function Heading({ eyebrow, title, lead, center }: { eyebrow: string; title: string; lead: ReactNode; center?: boolean }) {
  return (
    <Reveal className={cx("max-w-[820px]", center && "mx-auto text-center")}>
      <Eyebrow>{eyebrow}</Eyebrow>
      <h2 className="mt-4 text-[30px] font-extrabold leading-[1.12] tracking-[-0.03em] text-balance sm:text-[38px]">{title}</h2>
      <p className="mt-4 text-[16px] leading-7 text-fg2">{lead}</p>
    </Reveal>
  );
}

function Section({ id, children, className }: { id: string; children: ReactNode; className?: string }) {
  return (
    <section id={id} className={cx("scroll-mt-20", className)}>
      <div className="w-full px-6 py-14 lg:px-10 lg:py-16 xl:px-14">{children}</div>
    </section>
  );
}

const Tile = ({ icon: Icon, className }: { icon: LucideIcon; className?: string }) => (
  <span className={cx("grid size-11 shrink-0 place-items-center rounded-xl ring-1 ring-inset", className ?? "bg-accent/12 text-accent-text ring-accent-text/20")}>
    <Icon size={20} strokeWidth={1.75} aria-hidden />
  </span>
);

const Chip = ({ children }: { children: ReactNode }) => (
  <span className="rounded-full border border-line bg-surface/60 px-2.5 py-1 text-xs font-medium text-fg2">{children}</span>
);

/* A window with the usual three dots, an active tab and whatever belongs on the right. */
function Window({ tab, icon: Icon, right, children, className }: { tab: string; icon: LucideIcon; right?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <div className={cx("glass-strong overflow-hidden rounded-2xl", className)}>
      <div className="flex h-11 items-center gap-3 border-b border-line px-4">
        <span className="flex gap-1.5" aria-hidden>
          {["#ff5f57", "#febc2e", "#28c840"].map((colour) => <span key={colour} className="size-3 rounded-full" style={{ background: colour }} />)}
        </span>
        <span className="ml-2 inline-flex min-w-0 items-center gap-2 rounded-md border border-line bg-page/60 px-2.5 py-1 font-mono text-xs text-fg2">
          <Icon size={13} className="shrink-0 text-accent-text" aria-hidden /><span className="truncate">{tab}</span>
        </span>
        <span className="ml-auto flex items-center gap-2">{right}</span>
      </div>
      {children}
    </div>
  );
}

/* The skill file with line numbers and colour: front matter keys, headings, commands and inline code. */
function SkillFile() {
  const lines = SKILL.split("\n");
  let fences = 0, section = "";
  const paint = (line: string): ReactNode => {
    if (line === "---") { fences += 1; return <span className="text-muted">---</span>; }
    if (fences === 1) {
      const key = /^(\s*)([\w-]+):(.*)$/.exec(line);
      if (key) return <>{key[1]}<span className="text-accent-text">{key[2]}</span><span className="text-muted">:</span><span className="text-fg">{key[3]}</span></>;
      return <span className="text-fg">{line}</span>;
    }
    const heading = /^(#+)\s(.*)$/.exec(line);
    if (heading) { section = heading[2]; return <><span className="text-muted">{heading[1]} </span><span className="font-semibold text-fg">{heading[2]}</span></>; }
    if (section === "Diagnose") return <span className="text-ok">{line}</span>;
    return line.split(/(`[^`]+`)/).map((part, i) => part.startsWith("`")
      ? <span key={i} className="text-warn">{part}</span>
      : <span key={i} className="text-fg2">{part}</span>);
  };
  return (
    <Window tab="chrony-time-sync/SKILL.md" icon={FileText} right={<CopyAct text={SKILL} label="Copy the skill" />}>
      <pre className="overflow-x-auto bg-code/70 py-4 text-[12.5px] leading-[22px]">
        <code className="grid">
          {lines.map((line, i) => (
            <span key={i} className="grid grid-cols-[44px_1fr] pr-5">
              <span className="select-none pr-4 text-right text-muted/70 tabular-nums" aria-hidden>{i + 1}</span>
              <span className="whitespace-pre">{paint(line)}</span>
            </span>
          ))}
        </code>
      </pre>
    </Window>
  );
}

/* ── the dashboard: real screenshots, one tab per screen ────────────────── */

function Dashboard() {
  const [shown, setShown] = useState(SCREENS[0].id);
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);
  const current = SCREENS.find((s) => s.id === shown) ?? SCREENS[0];
  const onKey = (e: KeyboardEvent, i: number) => {
    const step = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!step) return;
    e.preventDefault();
    const next = (i + step + SCREENS.length) % SCREENS.length;
    setShown(SCREENS[next].id);
    tabs.current[next]?.focus();
  };
  return (
    <div className="mt-10">
      <div role="tablist" aria-label="Screens of KernelAgent" className="flex flex-wrap gap-2">
        {SCREENS.map((s, i) => {
          const on = s.id === shown;
          return (
            <button key={s.id} ref={(el) => { tabs.current[i] = el; }} type="button" role="tab" id={`screen-${s.id}`}
              aria-selected={on} aria-controls="screen-panel" tabIndex={on ? 0 : -1}
              onClick={() => setShown(s.id)} onKeyDown={(e) => onKey(e, i)}
              className={cx("relative inline-flex h-10 items-center gap-2 rounded-full px-4 text-[14px] font-medium transition-colors duration-200 ease-out",
                on ? "text-accent-fg" : "glass text-fg2 hover:text-fg")}>
              {on && <motion.span layoutId="screen-tab" aria-hidden transition={{ type: "spring", stiffness: 420, damping: 36 }}
                className="absolute inset-0 rounded-full bg-accent" />}
              <s.icon size={15} className="relative" aria-hidden /><span className="relative">{s.label}</span>
            </button>
          );
        })}
      </div>
      <Window tab="127.0.0.1:8010" icon={LockKeyhole} className="mt-5"
        right={<span className="hidden text-xs text-muted sm:inline">Screenshot of the real interface</span>}>
        <div id="screen-panel" role="tabpanel" aria-labelledby={`screen-${current.id}`} className="relative aspect-[16/10] bg-page">
          <AnimatePresence initial={false}>
            <motion.img key={current.id} src={`${import.meta.env.BASE_URL}screens/${current.file}`} alt={`KernelAgent, ${current.label}: ${current.caption}`}
              loading="lazy" decoding="async" width={1440} height={900}
              initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.35, ease: EASE }}
              className="absolute inset-0 size-full object-cover object-top" />
          </AnimatePresence>
        </div>
      </Window>
      <p className="mt-4 text-[14.5px] leading-6 text-fg2" aria-live="polite">{current.caption}</p>
    </div>
  );
}

/* A role profile file, as you would write one. */
function ProfileFile() {
  let fences = 0;
  return (
    <Window tab="k8s-rca.md" icon={UserCog} right={<CopyAct text={PROFILE} label="Copy the profile" />}>
      <pre className="overflow-x-auto bg-code/70 p-5 text-[12.5px] leading-[22px]">
        <code className="grid">
          {PROFILE.split("\n").map((line, i) => {
            if (line === "---") fences += 1;
            const key = fences === 1 ? /^(\s*)([\w-]+):(.*)$/.exec(line) : null;
            return (
              <span key={i} className="whitespace-pre">
                {line === "---" ? <span className="text-muted">---</span>
                  : key ? <>{key[1]}<span className="text-accent-text">{key[2]}</span><span className="text-muted">:</span><span className="text-fg">{key[3]}</span></>
                  : <span className={fences === 1 ? "text-fg" : "text-fg2"}>{line}</span>}
              </span>
            );
          })}
        </code>
      </pre>
    </Window>
  );
}

const DEPLOY = `sudo zypper install ./kernelagent-*.x86_64.rpm
sudo systemctl enable --now kernelagent
sudo kernelagent open --no-browser`;

function DeployTerminal() {
  return (
    <Window tab="you@admin-host: ~" icon={SquareTerminal} right={<CopyAct text={DEPLOY} label="Copy the commands" />}>
      <div className="overflow-x-auto bg-code/80 p-5 font-mono text-[12.5px] leading-6">
        {[
          dim("# SLES 15 SP5+, SLES 16, openSUSE: the RPM from the release page"),
          prompt("sudo zypper install ./kernelagent-*.x86_64.rpm"),
          prompt("sudo systemctl enable --now kernelagent"),
          <>{out("  ")}<span className="text-ok">●</span>{out(" kernelagent.service - KernelAgent ")}<span className="text-ok">active (running)</span></>,
          "",
          dim("# the link to the web UI, with the access token"),
          prompt("sudo kernelagent open --no-browser"),
          out("  http://127.0.0.1:8010/#token=…"),
          "",
          dim("# from your laptop: a tunnel, then open the link"),
          prompt("ssh -L 8010:127.0.0.1:8010 admin-host"),
        ].map((line, i) => <div key={i} className="min-h-6 whitespace-pre">{line}</div>)}
      </div>
    </Window>
  );
}

/* ── the terminal, with a tab for each thing it is used for ─────────────── */

const prompt = (command: string, rest?: ReactNode) => (
  <><span className="select-none text-muted">$ </span><span className="font-semibold text-fg">{command}</span>{rest}</>
);
const dim = (text: ReactNode) => <span className="text-muted">{text}</span>;
const out = (text: ReactNode) => <span className="text-fg2">{text}</span>;

type ShellTab = { id: string; label: string; icon: LucideIcon; text: string; lines: ReactNode[] };
const SHELL: ShellTab[] = [
  { id: "chat", label: "Chat", icon: MessageSquareText, text: "Ask in plain words and watch the checks run.", lines: [
    prompt("kernelagent"),
    dim("KernelAgent · 6 hosts · 18 skills · type /help"),
    <><span className="text-accent-text">› </span><span className="font-semibold text-fg">which hosts need a reboot?</span></>,
    <>  <span className="text-accent-text">ssh_run</span> {dim("all $")} <span className="text-fg">zypper needs-rebooting</span> <span className="text-ok">done</span></>,
    out("  Two of six hosts need a reboot: app-03 and app-07."),
    "",
    prompt("kernelagent chat -m", <span className="text-warn"> "is live patching active everywhere?"</span>),
  ] },
  { id: "approvals", label: "Approvals", icon: ShieldCheck, text: "Read a plan, approve it, or roll it back.", lines: [
    prompt("kernelagent approvals"),
    dim("  Plan     Risk    Status   Hosts     Title"),
    <>  <span className="text-accent-text">a3f9c2</span>   <span className="text-warn">medium</span>  {out("pending  sapdb-02  Re-register sapdb-02 as secondary")}</>,
    "",
    prompt("kernelagent approvals approve a3f9c2"),
    dim("  the hosts, every command, how it is verified and undone"),
    <>{out("  Approve and run on 1 host? (y/N)")} <span className="font-semibold text-fg">y</span></>,
    <>{out("  Plan ")}<span className="text-accent-text">a3f9c2</span>{out(" is ")}<span className="text-ok">applied</span></>,
    "",
    prompt("kernelagent approvals rollback a3f9c2"),
  ] },
  { id: "skills", label: "Skills", icon: FileText, text: "Write a runbook of your own and hand it over.", lines: [
    prompt("kernelagent skills new disk-latency"),
    out("  Wrote disk-latency/SKILL.md"),
    dim("  Edit it, then: kernelagent skills add disk-latency/SKILL.md"),
    "",
    prompt("kernelagent skills add ./chrony-time-sync/SKILL.md"),
    <>{out("  Saved ")}<span className="text-accent-text">chrony-time-sync</span>{out(". The agent sees it from the next message on")}</>,
    "",
    prompt("kernelagent skills list --source builtin"),
  ] },
  { id: "api", label: "HTTP API", icon: Braces, text: "Everything above is one HTTP API, the one the web UI uses.", lines: [
    prompt("curl -s http://127.0.0.1:8010/api/health"),
    out('{"status":"ok","version":"0.1.0"}'),
    "",
    prompt('curl -s -H "Authorization: Bearer $TOKEN" \\'),
    <span className="font-semibold text-fg">    http://127.0.0.1:8010/api/approvals</span>,
    "",
    dim("# Chats, plans, hosts, skills and schedules: the same routes"),
  ] },
];

function Terminal({ tab, onSelect }: { tab: string; onSelect: (id: string) => void }) {
  const activeIdx = Math.max(0, SHELL.findIndex((t) => t.id === tab));
  const current = SHELL[activeIdx];
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);
  const onKey = (e: KeyboardEvent, i: number) => {
    const next = e.key === "ArrowDown" || e.key === "ArrowRight" ? i + 1 : e.key === "ArrowUp" || e.key === "ArrowLeft" ? i - 1 : null;
    if (next === null) return;
    e.preventDefault();
    const target = SHELL[(next + SHELL.length) % SHELL.length];
    onSelect(target.id);
    tabs.current[SHELL.indexOf(target)]?.focus();
  };
  return (
    <div className="glass grid grid-cols-1 gap-10 rounded-3xl p-6 sm:p-8 lg:grid-cols-[minmax(0,0.85fr)_minmax(0,1.15fr)] lg:items-center lg:p-10">
      <div>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <Eyebrow>Terminal</Eyebrow>
          <span className="hidden items-center gap-2 font-mono text-xs text-muted lg:inline-flex">
            <span>{String(activeIdx + 1).padStart(2, "0")} / {String(SHELL.length).padStart(2, "0")}</span>
            <span aria-hidden>·</span>
            <span>Scroll to cycle</span>
          </span>
        </div>
        <h2 className="mt-4 text-[30px] font-semibold leading-[1.12] tracking-[-0.025em] text-balance sm:text-[36px]">The same agent in your terminal</h2>
        <p className="mt-4 text-[16px] leading-7 text-fg2">
          Chat, approvals, hosts and skills from the command line, in the shell you already have open on the admin host.
        </p>
        <div role="tablist" aria-label="What the terminal client does" aria-orientation="vertical" className="mt-8 grid gap-1.5">
          {SHELL.map((t, i) => {
            const on = t.id === tab;
            return (
              <button key={t.id} ref={(el) => { tabs.current[i] = el; }} type="button" role="tab" id={`shell-${t.id}`}
                aria-selected={on} aria-controls="shell-panel" tabIndex={on ? 0 : -1}
                onClick={() => onSelect(t.id)} onKeyDown={(e) => onKey(e, i)}
                className={cx("relative flex items-center gap-3.5 rounded-xl px-3.5 py-3 text-left transition-colors duration-200 ease-out",
                  on ? "text-fg" : "text-fg2 hover:bg-hover/50 hover:text-fg")}>
                {on && <motion.span layoutId="shell-tab" aria-hidden transition={{ type: "spring", stiffness: 420, damping: 36 }}
                  className="absolute inset-0 rounded-xl border border-line-strong bg-surface/80" />}
                <span className={cx("relative grid size-9 shrink-0 place-items-center rounded-lg transition-colors duration-200",
                  on ? "bg-accent text-accent-fg" : "bg-hover/70 text-fg2")}>
                  <t.icon size={17} strokeWidth={1.75} aria-hidden />
                </span>
                <span className="relative grid">
                  <span className="text-[15px] font-medium">{t.label}</span>
                  <span className="text-[13px] text-fg2">{t.text}</span>
                </span>
              </button>
            );
          })}
        </div>
      </div>

      <Window tab="you@admin-host: ~" icon={SquareTerminal} right={<span className="hidden text-xs text-muted sm:inline">bash</span>}>
        <div id="shell-panel" role="tabpanel" aria-labelledby={`shell-${tab}`}
          className="h-[336px] overflow-x-auto bg-code/80 p-5 font-mono text-[12.5px] leading-6">
          <AnimatePresence mode="wait" initial={false}>
            <motion.div key={current.id} variants={{ hidden: {}, show: { transition: { staggerChildren: 0.045 } } }}
              initial="hidden" animate="show" exit={{ opacity: 0, transition: { duration: 0.12 } }}>
              {current.lines.map((line, i) => (
                <motion.div key={i} className="min-h-6 whitespace-pre"
                  variants={{ hidden: { opacity: 0, x: -6 }, show: { opacity: 1, x: 0, transition: { duration: 0.28, ease: EASE } } }}>
                  {line}
                </motion.div>
              ))}
            </motion.div>
          </AnimatePresence>
        </div>
      </Window>
    </div>
  );
}

function TerminalSection({ scroller }: { scroller: RefObject<HTMLDivElement | null> }) {
  const sectionRef = useRef<HTMLElement>(null);
  const [tab, setTab] = useState(SHELL[0].id);
  const reduced = useReducedMotion();
  const { scrollYProgress } = useScroll({
    target: sectionRef,
    container: scroller,
    offset: ["start 64px", "end end"],
  });

  useMotionValueEvent(scrollYProgress, "change", (progress) => {
    const idx = Math.min(SHELL.length - 1, Math.max(0, Math.floor(progress * SHELL.length)));
    setTab((prev) => (prev === SHELL[idx].id ? prev : SHELL[idx].id));
  });

  const selectTab = (id: string) => {
    setTab(id);
    const box = scroller.current;
    const sec = sectionRef.current;
    if (!box || !sec || window.innerWidth < 1024) return;
    const idx = SHELL.findIndex((t) => t.id === id);
    const travel = sec.offsetHeight - box.clientHeight + 64;
    if (travel <= 0) return;
    const startTop = sec.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop - 64;
    const targetScroll = startTop + ((idx + 0.5) / SHELL.length) * travel;
    box.scrollTo({ top: targetScroll, behavior: reduced ? "auto" : "smooth" });
  };

  return (
    <section id="terminal" ref={sectionRef} className="scroll-mt-20 lg:h-[300vh]">
      <div className="lg:sticky lg:top-16 lg:flex lg:min-h-[calc(100dvh-64px)] lg:items-center">
        <div className="w-full px-6 py-14 lg:px-10 lg:py-10 xl:px-14">
          <Terminal tab={tab} onSelect={selectTab} />
        </div>
      </div>
    </section>
  );
}

/* ── page furniture ─────────────────────────────────────────────────────── */

function useEngine() {
  const [engine, setEngine] = useState<{ ok: boolean; version?: string } | null>(null);
  useEffect(() => {
    let live = true;
    fetch("/api/health").then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))))
      .then((d: { status?: string; version?: string }) => live && setEngine({ ok: d.status === "ok", version: d.version }))
      .catch(() => live && setEngine({ ok: false }));
    return () => { live = false; };
  }, []);
  return engine;
}

/* Which section is being read, for the navigation; and whether the page has scrolled at all. */
function useReading(scroller: RefObject<HTMLDivElement | null>) {
  const [active, setActive] = useState("");
  const [scrolled, setScrolled] = useState(false);
  const { scrollY } = useScroll({ container: scroller });
  useMotionValueEvent(scrollY, "change", (y) => {
    setScrolled(y > 8);
    if (y < 240) setActive("");
  });
  useEffect(() => {
    const root = scroller.current;
    if (!root) return;
    const seen = new IntersectionObserver((entries) => {
      for (const entry of entries) if (entry.isIntersecting) setActive(entry.target.id);
    }, { root, rootMargin: "-40% 0px -55% 0px" });
    // "terminal" and "needs" have no link of their own: reaching them clears the highlight instead of leaving it on the one before.
    for (const id of [...NAV.map(([id]) => id), "terminal", "needs"]) { const el = document.getElementById(id); if (el) seen.observe(el); }
    return () => seen.disconnect();
  }, [scroller]);
  return { active, scrolled };
}

export function Welcome() {
  const finishIntro = useStore((s) => s.finishIntro);
  const ready = useStore((s) => s.connected && !!s.status?.llm && (s.status?.hosts ?? 0) > 0);
  const connected = useStore((s) => s.connected);
  const cta = ready ? "Open KernelAgent" : connected ? "Set up KernelAgent" : "Connect";
  const scroller = useRef<HTMLDivElement>(null);
  const heroCta = useRef<HTMLDivElement>(null);
  const reduced = useReducedMotion();
  const { active, scrolled } = useReading(scroller);
  const [navCta, setNavCta] = useState(false);
  const [menu, setMenu] = useState(false);
  const engine = useEngine();

  /* The button in the bar appears once the one in the first screen has scrolled away, so there is never two. */
  useEffect(() => {
    const root = scroller.current, target = heroCta.current;
    if (!root || !target) return;
    const seen = new IntersectionObserver(([entry]) => setNavCta(!entry.isIntersecting), { root, rootMargin: "-64px 0px 0px 0px" });
    seen.observe(target);
    return () => seen.disconnect();
  }, []);

  const scrollTo = (id: string) => (e?: MouseEvent) => {
    e?.preventDefault();
    const box = scroller.current, el = id ? document.getElementById(id) : null;
    if (!box) return;
    const top = el ? el.getBoundingClientRect().top - box.getBoundingClientRect().top + box.scrollTop - 64 : 0;
    box.scrollTo({ top, behavior: reduced ? "auto" : "smooth" });
    setMenu(false);
  };

  return (
    <div ref={scroller} data-scroll className="relative isolate h-full overflow-y-auto overflow-x-hidden">
      <Ambient scroller={scroller} />

      <header className="sticky top-3 z-20 mx-auto w-full max-w-[1260px] px-4 sm:px-6">
        <nav className={cx("liquid-glass flex h-14 w-full items-center gap-4 rounded-full px-4 transition-all duration-300 ease-out sm:px-5",
          scrolled && "shadow-[inset_0_1px_1px_color-mix(in_srgb,#ffffff_38%,transparent),0_16px_40px_-10px_rgb(0_0_0/0.7)]")} aria-label="Sections">
          <a href="#" onClick={scrollTo("")} className="rounded-full pl-1 text-fg no-underline" aria-label="KernelAgent, back to the top"><Logo size={26} /></a>
          <div className="hidden items-center gap-1 rounded-full p-1 lg:mx-auto lg:flex">
            {NAV.map(([id, label, Icon]) => (
              <a key={id} href={`#${id}`} onClick={scrollTo(id)} aria-current={active === id ? "true" : undefined}
                className={cx("relative inline-flex items-center gap-2 rounded-full px-4 py-1.5 text-[13.5px] font-medium no-underline transition-colors duration-200 ease-out",
                  active === id ? "text-fg" : "text-fg2 hover:text-fg")}>
                {active === id && <motion.span layoutId="nav-pill" aria-hidden transition={{ type: "spring", stiffness: 420, damping: 36 }}
                  className="liquid-glass-pill absolute inset-0 rounded-full" />}
                <Icon size={14} className={cx("relative transition-colors", active === id ? "text-ok" : "text-fg2")} aria-hidden />
                <span className="relative">{label}</span>
              </a>
            ))}
          </div>
          <div className="ml-auto flex items-center gap-2 lg:ml-0">
            <ThemeToggle />
            <motion.div initial={false} animate={navCta ? { opacity: 1, x: 0 } : { opacity: 0, x: 8 }} transition={{ duration: 0.25, ease: EASE }}
              inert={!navCta} className={cx("hidden sm:block", !navCta && "pointer-events-none")}>
              <Button variant="primary" size="sm" className="ka-btn-gradient h-9 rounded-full border-0 px-4 font-semibold" onClick={finishIntro}>{cta}<ArrowRight size={14} aria-hidden /></Button>
            </motion.div>
            <button type="button" onClick={() => setMenu(!menu)} aria-expanded={menu} aria-controls="mobile-menu" aria-label={menu ? "Close the menu" : "Open the menu"}
              className="grid size-9 place-items-center rounded-full text-fg2 transition-colors duration-150 hover:bg-hover hover:text-fg lg:hidden">
              {menu ? <X size={18} aria-hidden /> : <Menu size={18} aria-hidden />}
            </button>
          </div>
        </nav>
        <AnimatePresence>
          {menu && (
            <motion.div id="mobile-menu" initial={{ height: 0, opacity: 0 }} animate={{ height: "auto", opacity: 1 }} exit={{ height: 0, opacity: 0 }}
              transition={{ duration: 0.25, ease: EASE }} className="liquid-glass mt-2 overflow-hidden rounded-3xl lg:hidden">
              <div className="grid gap-1 p-4">
                {NAV.map(([id, label, Icon]) => (
                  <a key={id} href={`#${id}`} onClick={scrollTo(id)} className="flex items-center gap-2.5 rounded-xl px-3.5 py-2.5 text-[15px] font-medium text-fg no-underline hover:bg-hover">
                    <Icon size={15} className="text-ok" aria-hidden />{label}
                  </a>
                ))}
                <Button variant="primary" size="lg" className="ka-btn-gradient mt-2 border-0 font-bold" onClick={finishIntro}>{cta}<ArrowRight size={16} aria-hidden /></Button>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </header>

      <main>
        <section className="grid w-full grid-cols-1 items-center gap-x-12 gap-y-12 px-6 pb-16 pt-10 lg:min-h-[calc(100dvh-64px)] lg:grid-cols-[minmax(0,1fr)_minmax(0,1.08fr)] lg:px-10 lg:py-12 xl:gap-x-16 xl:px-14">
          <motion.div initial="hidden" animate="show" variants={group}>
            <motion.div variants={item}><Eyebrow>For Linux and SAP fleets on SUSE</Eyebrow></motion.div>
            <motion.h1 variants={item} className="mt-6 text-[38px] font-extrabold leading-[1.08] tracking-[-0.035em] text-balance sm:text-[48px] xl:text-[54px]">
              Diagnose your Linux and SAP fleet in a chat. <span className="ka-hero-text">Approve every change before it runs.</span>
            </motion.h1>
            <motion.p variants={item} className="mt-6 max-w-[640px] text-[17px] leading-7 text-fg2">
              One agent, with SUSE runbooks and the official documentation behind it.
            </motion.p>
            <motion.ul variants={item} className="glass mt-6 grid gap-3 rounded-2xl p-4 sm:p-5">
              {PROMISES.map(({ icon: Icon, text }) => (
                <li key={text} className="flex items-center gap-3 text-[15px] text-fg">
                  <span className="grid size-7 shrink-0 place-items-center rounded-lg bg-accent/15 text-accent-text ring-1 ring-inset ring-accent-text/25">
                    <Icon size={15} strokeWidth={2} aria-hidden />
                  </span>
                  {text}
                </li>
              ))}
            </motion.ul>
            <motion.div variants={item} ref={heroCta} className="mt-9 flex flex-wrap items-center gap-3">
              <Button variant="primary" size="lg" className="ka-btn-gradient h-12 rounded-full border-0 px-6 font-bold" onClick={finishIntro}>
                {cta} <ArrowRight size={16} aria-hidden />
              </Button>
              <a href="#how" onClick={scrollTo("how")}
                className="glass inline-flex h-12 items-center rounded-full px-5 text-[15px] font-medium text-fg no-underline transition-colors duration-200 ease-out hover:bg-hover">
                See how it works
              </a>
            </motion.div>
            <motion.p variants={item} className="mt-6 flex items-center gap-2 text-sm text-fg2">
              <LockKeyhole size={14} className="text-ok" aria-hidden /> Runs on your own host. Your credentials stay there.
            </motion.p>
          </motion.div>
          <motion.div initial={{ opacity: 0, y: 20, scale: 0.985 }} animate={{ opacity: 1, y: 0, scale: 1 }} transition={{ duration: 0.7, ease: EASE, delay: 0.12 }}>
            <Preview />
          </motion.div>
        </section>

        <Section id="dashboard">
          <Heading eyebrow="The dashboard" title="Your fleet, your roles and your approvals in one place"
            lead="KernelAgent serves its own web UI: chats, approvals, scheduled checks, connectors, runbooks and role profiles. These are screenshots of it." />
          <Reveal delay={0.05}><Dashboard /></Reveal>
        </Section>

        <Section id="roles">
          <Heading eyebrow="Role profiles" title="Give the agent a job, and it acts the part"
            lead="A profile is a role in one Markdown file, like a teammate with a job description. Pick one when you start a chat or a scheduled task, or write your own." />
          <motion.ul {...inView} variants={group} className="mt-12 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {ROLES.map((role) => (
              <motion.li key={role.name} variants={item}>
                <div className="glass glass-lift flex h-full flex-col rounded-2xl p-6">
                  <div className="flex items-start justify-between gap-3">
                    <ProfileTile icon={role.icon} />
                    <Access readOnly={role.readOnly} compact />
                  </div>
                  <h3 className="mt-5 text-[18px] font-semibold leading-6">{role.title}</h3>
                  <code className="mt-1 text-[12.5px] text-muted">{role.name}</code>
                  <p className="mt-3 text-[14.5px] leading-6 text-fg2">{role.text}</p>
                </div>
              </motion.li>
            ))}
          </motion.ul>
          <div className="mt-12 grid grid-cols-1 items-center gap-12 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
            <Reveal>
              <h3 className="text-[24px] font-semibold leading-8 tracking-[-0.02em]">What a role changes</h3>
              <ul className="mt-6 grid gap-4">
                {ROLE_EFFECTS.map(({ icon, title, text }) => (
                  <li key={title} className="flex gap-4">
                    <Tile icon={icon} />
                    <span className="grid content-center">
                      <span className="text-[16px] font-semibold">{title}</span>
                      <span className="text-[14.5px] leading-6 text-fg2">{text}</span>
                    </span>
                  </li>
                ))}
              </ul>
              <p className="mt-8 text-[14.5px] leading-6 text-fg2">
                Write one in Settings, or with <code className="rounded-md border border-line bg-code/70 px-1.5 py-0.5 text-fg">kernelagent profiles new</code>.
                From the terminal: <code className="rounded-md border border-line bg-code/70 px-1.5 py-0.5 text-fg">kernelagent chat -p rca-investigator</code>.
              </p>
            </Reveal>
            <Reveal delay={0.08}><ProfileFile /></Reveal>
          </div>
        </Section>

        <Section id="how">
          <Heading eyebrow="How it works" title="From a question to a verified change"
            lead="Six steps, always in this order. The fourth one is yours." />
          <motion.ol {...inView} variants={group} className="mt-12 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {STEPS.map((step, i) => {
              const yours = step.name === "Approve";
              return (
                <motion.li key={step.name} variants={item}>
                  <div className={cx("glass glass-lift relative h-full rounded-2xl p-6", yours && "!border-accent-text/50")}>
                    <div className="flex items-center justify-between gap-3">
                      <Tile icon={step.icon} className={yours ? "bg-accent text-accent-fg ring-accent" : undefined} />
                      <span className="rounded-full bg-accent/12 px-2.5 py-1 font-mono text-[13px] font-bold tabular-nums text-accent-text ring-1 ring-inset ring-accent-text/20">
                        {String(i + 1).padStart(2, "0")}
                      </span>
                    </div>
                    <h3 className="mt-5 flex flex-wrap items-center gap-2 text-[18px] font-semibold leading-6">
                      {step.name}
                      {yours && <span className="rounded-full bg-accent/15 px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide text-accent-text">Your decision</span>}
                    </h3>
                    <p className="mt-2.5 text-[14.5px] leading-6 text-fg2">{step.text}</p>
                  </div>
                </motion.li>
              );
            })}
          </motion.ol>
        </Section>

        <Section id="limits">
          <Heading eyebrow="What it may do" title="Three kinds of command, three rules"
            lead="The limits are enforced by KernelAgent, not requested of the model. A command that is not on the read-only list does not run without you." />
          <motion.div {...inView} variants={group} className="mt-12 grid gap-5 lg:grid-cols-3">
            {LIMITS.map((row) => (
              <motion.div key={row.what} variants={item}>
                <div className="glass glass-lift relative flex h-full flex-col overflow-hidden rounded-2xl p-6">
                  <span aria-hidden className={cx("absolute inset-x-6 top-0 h-px bg-gradient-to-r from-transparent to-transparent", TONES[row.tone].edge)} />
                  <div className="flex items-center gap-3.5">
                    <Tile icon={row.icon} className={TONES[row.tone].icon} />
                    <div>
                      <div className="text-[13px] font-medium text-fg2">{row.who}</div>
                      <div className="text-[22px] font-semibold leading-7">{row.what}</div>
                    </div>
                  </div>
                  <p className="mt-4 text-[14.5px] leading-6 text-fg2">{row.text}</p>
                  <div className="mt-auto flex flex-wrap gap-2 pt-6">
                    {row.examples.map((example) => (
                      <code key={example} className={cx("rounded-lg border border-line bg-code/70 px-2.5 py-1.5 text-[12.5px] text-fg",
                        row.tone === "danger" && "text-fg2 line-through decoration-danger/70")}>{example}</code>
                    ))}
                  </div>
                </div>
              </motion.div>
            ))}
          </motion.div>
          <Reveal className="mt-5">
            <p className="glass flex items-center gap-3 rounded-2xl px-5 py-4 text-[14.5px] text-fg2">
              <ScrollText size={18} className="shrink-0 text-accent-text" aria-hidden />
              Every command and every decision is written to an audit log on this machine.
            </p>
          </Reveal>
        </Section>

        <Section id="skills">
          <div className="grid grid-cols-1 items-center gap-12 lg:grid-cols-[minmax(0,0.9fr)_minmax(0,1.1fr)]">
            <div>
              <Heading eyebrow="Skills" title="Runbooks it follows, and yours"
                lead="A skill is a Markdown file. The agent loads the one that matches the problem before it runs a single check." />
              <Reveal delay={0.05}>
                <ul className="mt-8 grid gap-3 sm:grid-cols-2">
                  {ANATOMY.map((part, i) => (
                    <li key={part} className="glass flex items-center gap-3 rounded-xl px-4 py-3 text-[14.5px] text-fg">
                      <span className="font-mono text-xs font-bold text-accent-text tabular-nums">{String(i + 1).padStart(2, "0")}</span>{part}
                    </li>
                  ))}
                </ul>
                <p className="mt-8 text-sm font-medium text-fg2">Built in</p>
                <div className="mt-3 flex flex-wrap gap-2">{BUILT_IN.map((name) => <Chip key={name}>{name}</Chip>)}</div>
                <p className="mt-6 text-[14.5px] leading-6 text-fg2">
                  Add your own in Settings, or with <code className="rounded-md border border-line bg-code/70 px-1.5 py-0.5 text-fg">kernelagent skills add</code>.
                </p>
              </Reveal>
            </div>
            <Reveal delay={0.08}><SkillFile /></Reveal>
          </div>
        </Section>

        <TerminalSection scroller={scroller} />

        <Section id="deploy">
          <div className="grid grid-cols-1 items-center gap-12 lg:grid-cols-[minmax(0,0.95fr)_minmax(0,1.05fr)]">
            <div>
              <Heading eyebrow="Deploy on Linux" title="One admin host, one systemd service, the whole fleet"
                lead="SAP HANA, Pacemaker clusters and SUSE Multi-Linux Manager run on Linux, and so does KernelAgent. Install it once on an admin host that can reach your machines over SSH." />
              <Reveal delay={0.05}>
                <ol className="mt-8 grid gap-4">
                  {DEPLOY_STEPS.map(({ icon, title, text }, i) => (
                    <li key={title} className="glass flex gap-4 rounded-2xl p-5">
                      <Tile icon={icon} />
                      <span className="grid content-center">
                        <span className="text-[16px] font-semibold"><span className="mr-2 font-mono text-[13px] text-accent-text">{String(i + 1).padStart(2, "0")}</span>{title}</span>
                        <span className="mt-1 text-[14.5px] leading-6 text-fg2">{text}</span>
                      </span>
                    </li>
                  ))}
                </ol>
              </Reveal>
            </div>
            <Reveal delay={0.08}>
              <DeployTerminal />
              <ul className="mt-5 grid gap-3 sm:grid-cols-3">
                {DEPLOY_FACTS.map(({ icon: Icon, text }) => (
                  <li key={text} className="glass flex items-start gap-2.5 rounded-xl px-4 py-3 text-[13.5px] leading-5 text-fg2">
                    <Icon size={15} className="mt-0.5 shrink-0 text-accent-text" aria-hidden />{text}
                  </li>
                ))}
              </ul>
              <p className="mt-6 text-sm font-medium text-fg2">Packaged for</p>
              <div className="mt-3 flex flex-wrap gap-2">{DISTROS.map((name) => <Chip key={name}>{name}</Chip>)}</div>
            </Reveal>
          </div>
        </Section>

        <Section id="needs">
          <Heading center eyebrow="Get started" title="It starts empty. You connect what it should work with"
            lead="No host, address or key is built in. What you enter is stored encrypted on the machine KernelAgent runs on." />
          <motion.ol {...inView} variants={group} className="mt-12 grid gap-5 md:grid-cols-3">
            {NEEDS.map((need, i) => (
              <motion.li key={need.title} variants={item}>
                <div className="glass glass-lift flex h-full flex-col rounded-2xl p-6">
                  <div className="flex items-center justify-between">
                    <Tile icon={need.icon} />
                    <span className="text-xs font-medium text-muted">Step {i + 1}</span>
                  </div>
                  <h3 className="mt-5 text-[18px] font-semibold leading-6">{need.title}</h3>
                  <p className="mt-2.5 text-[14.5px] leading-6 text-fg2">{need.text}</p>
                  <div className="mt-auto flex flex-wrap gap-2 pt-6">{need.options.map((o) => <Chip key={o}>{o}</Chip>)}</div>
                </div>
              </motion.li>
            ))}
          </motion.ol>

          <Reveal className="mt-12">
            <div className="glass relative overflow-hidden rounded-3xl p-8 !border-accent-text/30 sm:p-10">
              <span aria-hidden className="ambient-orb ambient-orb-a -right-40 -top-40 size-[420px]" />
              <div className="relative grid items-center gap-8 lg:grid-cols-[minmax(0,1fr)_auto]">
                <div>
                  <h3 className="text-[24px] font-semibold leading-8 tracking-[-0.02em]">
                    {ready ? "KernelAgent is set up" : "Connect, and a guided setup takes it from there"}
                  </h3>
                  <p className="mt-2 max-w-[560px] text-[15px] leading-6 text-fg2">
                    {ready
                      ? "A model and hosts are connected. Open it and ask your first question."
                      : "It asks for a model, a host and your connectors, in that order. Every step can be skipped and changed later in Settings."}
                  </p>
                  {!ready && (
                    <ol className="mt-5 flex flex-wrap items-center gap-2 text-sm text-fg">
                      {["Model", "Host", "Connectors"].map((name, i) => (
                        <li key={name} className="flex items-center gap-2">
                          {i > 0 && <ArrowRight size={14} className="text-muted" aria-hidden />}
                          <span className="inline-flex items-center gap-2 rounded-full border border-line bg-surface/60 py-1 pl-1 pr-3">
                            <span className="grid size-5 place-items-center rounded-full bg-accent text-[11px] font-bold text-accent-fg">{i + 1}</span>{name}
                          </span>
                        </li>
                      ))}
                    </ol>
                  )}
                </div>
                <div className="grid justify-items-start gap-3 lg:justify-items-end">
                  <Button variant="primary" size="lg" className="ka-btn-gradient h-12 rounded-full border-0 px-6 font-bold" onClick={finishIntro}>
                    {cta} <ArrowRight size={16} aria-hidden />
                  </Button>
                  <span className="flex items-center gap-1 text-sm text-fg2">
                    or in a terminal:
                    <code className="rounded-md border border-line bg-code/70 px-1.5 py-0.5 text-fg">kernelagent setup</code>
                    <CopyAct text="kernelagent setup" label="Copy the command" />
                  </span>
                </div>
              </div>
            </div>
          </Reveal>
        </Section>
      </main>

      <footer className="glass-strong border-x-0 border-b-0 !shadow-none">
        <div className="grid w-full gap-10 px-6 py-14 sm:grid-cols-2 lg:grid-cols-[1.4fr_1fr_1fr_1fr] lg:px-10 xl:px-14">
          <div className="grid content-start gap-4">
            <Logo size={26} />
            <p className="max-w-[380px] text-[14px] leading-6 text-fg2">
              An operations agent for Linux and SAP fleets. Runs on your own host. Your credentials stay there.
            </p>
            <span className="inline-flex w-fit items-center gap-2 rounded-full border border-line bg-surface/60 px-3 py-1 text-xs font-medium text-fg2" role="status">
              <span className={cx("size-1.5 rounded-full", engine === null ? "bg-muted" : engine.ok ? "bg-ok" : "bg-danger")} aria-hidden />
              {engine === null ? "Checking KernelAgent" : engine.ok ? `Online${engine.version ? ` · v${engine.version}` : ""}` : "KernelAgent does not answer"}
            </span>
          </div>
          <FooterList title="Product">
            {[...NAV.map(([id, label]) => [id, label] as [string, string]), ["terminal", "CLI"] as [string, string], ["needs", "Get started"] as [string, string]].map(([id, label]) => (
              <li key={id}><a href={`#${id}`} onClick={scrollTo(id)} className="text-[14px] text-fg2 no-underline transition-colors duration-150 hover:text-fg">{label}</a></li>
            ))}
          </FooterList>
          <FooterList title="Security">
            {SECURITY.map(({ icon: Icon, text }) => <li key={text} className="flex items-center gap-2.5 text-[14px] text-fg2"><Icon size={15} className="shrink-0 text-muted" aria-hidden />{text}</li>)}
          </FooterList>
          <FooterList title="Run it">
            {RUN_IT.map(({ icon: Icon, text }) => <li key={text} className="flex items-center gap-2.5 text-[14px] text-fg2"><Icon size={15} className="shrink-0 text-muted" aria-hidden />{text}</li>)}
          </FooterList>
        </div>
        <div className="border-t border-line">
          <div className="flex w-full flex-wrap items-center justify-between gap-4 px-6 py-5 text-[13px] text-muted lg:px-10 xl:px-14">
            <span>KernelAgent{engine?.version ? ` ${engine.version}` : ""} · runs on your machine</span>
            <div className="flex items-center gap-3">
              <ThemeToggle />
              <button type="button" onClick={() => scrollTo("")()}
                className="inline-flex h-8 items-center gap-1.5 rounded-full border border-line px-3 text-fg2 transition-colors duration-150 hover:bg-hover hover:text-fg">
                <ArrowUp size={14} aria-hidden /> Back to top
              </button>
            </div>
          </div>
        </div>
      </footer>
    </div>
  );
}

function FooterList({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div>
      <h2 className="text-[13px] font-semibold uppercase tracking-wide text-fg">{title}</h2>
      <ul className="mt-4 grid gap-3">{children}</ul>
    </div>
  );
}
