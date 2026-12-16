import { AnimatePresence, motion } from "framer-motion";
import {
  Activity, BookOpen, Bug, Check, ChevronDown, CircleSlash, ClipboardList, Cloud, Cpu, Database, Eye, FileText, Flame, Gauge,
  HardDrive, HeartPulse, LifeBuoy, Lock, Network, Package, Radar, ScanSearch, Search, Server, Settings2, Shield, ShieldCheck, Siren,
  SquareTerminal, Stethoscope, UserRound, Wrench, Zap, type LucideIcon,
} from "lucide-react";
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { BASE, EASE, cx } from "../components/ui";
import type { ProfileSummary } from "../lib/api";
import { useStore } from "../lib/store";

/* Role profiles in the interface: their icon, what they may do, and the menu that gives a chat a role. */

const ICONS: Record<string, LucideIcon> = {
  search: Search, "scan-search": ScanSearch, activity: Activity, siren: Siren, package: Package, shield: Shield,
  "shield-check": ShieldCheck, gauge: Gauge, stethoscope: Stethoscope, bug: Bug, server: Server, database: Database, cpu: Cpu,
  wrench: Wrench, "file-text": FileText, report: FileText, clipboard: ClipboardList, lock: Lock, eye: Eye, zap: Zap,
  network: Network, cloud: Cloud, "hard-drive": HardDrive, disk: HardDrive, terminal: SquareTerminal, flame: Flame,
  "heart-pulse": HeartPulse, health: HeartPulse, "life-buoy": LifeBuoy, radar: Radar, book: BookOpen,
};

export const iconOf = (name: string | undefined): LucideIcon => (name && ICONS[name.toLowerCase()]) || UserRound;

export function ProfileIcon({ icon, size = 16, className }: { icon?: string; size?: number; className?: string }) {
  const Icon = iconOf(icon);
  return <Icon size={size} strokeWidth={1.75} className={className} aria-hidden />;
}

/* The icon on a tinted tile, as on the cards of the start screen and the profiles page. */
export function ProfileTile({ icon, size = "md", muted }: { icon?: string; size?: "sm" | "md"; muted?: boolean }) {
  return (
    <span className={cx("grid shrink-0 place-items-center rounded-xl ring-1 ring-inset",
      size === "sm" ? "size-8" : "size-10",
      muted ? "bg-hover text-muted ring-line" : "bg-accent/12 text-accent-text ring-accent-text/20")}>
      <ProfileIcon icon={icon} size={size === "sm" ? 15 : 18} />
    </span>
  );
}

/* What the role may do. KernelAgent enforces it; the model is not asked to. */
export function Access({ readOnly, compact }: { readOnly: boolean; compact?: boolean }) {
  return readOnly ? (
    <span className="inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-ok/12 px-2 py-0.5 text-[11.5px] font-medium text-ok ring-1 ring-inset ring-ok/25">
      <Eye size={11} strokeWidth={2} aria-hidden />{compact ? "Read only" : "Read only, reports"}
    </span>
  ) : (
    <span className="inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-warn/12 px-2 py-0.5 text-[11.5px] font-medium text-warn ring-1 ring-inset ring-warn/25">
      <Wrench size={11} strokeWidth={2} aria-hidden />{compact ? "Proposes changes" : "Can propose changes"}
    </span>
  );
}

export function SkillChips({ skills, missing = [] }: { skills: string[]; missing?: string[] }) {
  if (!skills.length) return null;
  return (
    <span className="flex flex-wrap gap-1.5">
      {skills.map((skill) => {
        const absent = missing.includes(skill);
        return (
          <span key={skill} title={absent ? "No runbook of this name is installed" : "Loaded before the agent starts"}
            className={cx("inline-flex items-center gap-1 rounded-md border px-1.5 py-0.5 font-mono text-[11.5px]",
              absent ? "border-warn/40 bg-warn/10 text-warn" : "border-line bg-page/50 text-fg2")}>
            <BookOpen size={11} strokeWidth={1.75} aria-hidden />{skill}
          </span>
        );
      })}
    </span>
  );
}

/* The profile of that name, if this engine has it. */
export const useProfileOf = (name: string): ProfileSummary | undefined => useStore((s) => (name ? s.profiles.find((p) => p.name === name) : undefined));

/* "Act as": the role of the open chat, or the one the next new chat starts in. A menu changes it or takes it away. */
export function RoleMenu({ className }: { className?: string }) {
  const { profile, profiles, current, streaming, setProfile, open: openPage, toast } = useStore();
  const active = useProfileOf(profile);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("mousedown", away);
    const chosen = list.current?.querySelector<HTMLElement>("[aria-checked=true]") ?? list.current?.querySelector<HTMLElement>("[role=menuitemradio]");
    chosen?.focus();
    return () => document.removeEventListener("mousedown", away);
  }, [open]);

  const choose = async (name: string) => {
    setOpen(false);
    button.current?.focus();
    if (name === profile) return;
    setBusy(true);
    try {
      await setProfile(name);
      if (current) {
        const title = profiles.find((p) => p.name === name)?.title;
        toast(title ? `The agent acts as ${title} from the next message on` : "The role was taken away. The next answer comes from the general assistant");
      }
    } catch (err) {
      toast((err as Error).message, true);
    } finally {
      setBusy(false);
    }
  };

  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key === "Escape") { e.preventDefault(); setOpen(false); button.current?.focus(); return; }
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp" && e.key !== "Home" && e.key !== "End") return;
    e.preventDefault();
    const items = [...(list.current?.querySelectorAll<HTMLElement>("[role=menuitemradio],[role=menuitem]") ?? [])];
    const at = items.indexOf(document.activeElement as HTMLElement);
    const next = e.key === "Home" ? 0 : e.key === "End" ? items.length - 1
      : (at + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
    items[next]?.focus();
  };

  const label = active ? `Role: ${active.title}` : profile ? `Role: ${profile}, which no longer exists` : "Act as: no role";
  const item = "flex w-full items-start gap-3 rounded-lg px-2.5 py-2 text-left outline-none transition-colors duration-150 ease-out hover:bg-hover focus-visible:bg-hover";

  return (
    <div ref={box} className={cx("relative", className)} onKeyDown={onKey}>
      <button ref={button} type="button" aria-haspopup="menu" aria-expanded={open} aria-label={label} title={streaming ? "Wait until the agent has answered" : "Change the role the agent plays"}
        disabled={busy || streaming} onClick={() => setOpen(!open)}
        className={cx("inline-flex h-8 max-w-[260px] items-center gap-1.5 rounded-full border px-2.5 text-sm transition-[background-color,border-color,opacity] duration-150 ease-out disabled:opacity-60",
          active ? "border-accent-text/40 bg-accent/12 text-fg hover:bg-accent/20"
            : profile ? "border-warn/40 bg-warn/10 text-warn hover:bg-warn/15"
            : "border-dashed border-line-strong text-fg2 hover:border-line-strong hover:bg-hover hover:text-fg")}>
        {active ? <ProfileIcon icon={active.icon} size={14} className="shrink-0 text-accent-text" /> : <span className="shrink-0 text-muted">Act as</span>}
        <span className={cx("min-w-0 truncate", active ? "font-medium" : profile ? "font-mono text-xs" : "")}>{active ? active.title : profile || "No role"}</span>
        {active?.read_only && <Lock size={11} strokeWidth={2} className="shrink-0 text-ok" aria-hidden />}
        <ChevronDown size={14} className={cx("shrink-0 text-muted transition-transform duration-150 ease-out", open && "rotate-180")} aria-hidden />
      </button>
      <AnimatePresence>
        {open && (
          <motion.div ref={list} role="menu" aria-label="Act as" initial={{ opacity: 0, y: -4, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: -4 }}
            transition={{ duration: BASE, ease: EASE }}
            className="popover absolute right-0 top-[calc(100%+6px)] z-40 grid max-h-[min(520px,70vh)] w-[min(380px,calc(100vw-24px))] origin-top-right content-start gap-0.5 overflow-y-auto rounded-xl p-1.5">
            <p className="px-2.5 pt-1.5 pb-1 text-xs text-muted">{current ? "The new role counts from the next message on" : "The role this chat starts in"}</p>
            <button type="button" role="menuitemradio" aria-checked={!profile} onClick={() => void choose("")} className={item}>
              <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-hover text-muted"><CircleSlash size={15} strokeWidth={1.75} aria-hidden /></span>
              <span className="grid min-w-0 flex-1">
                <span className="text-sm font-medium">{current && profile ? "Remove the role" : "No role"}</span>
                <span className="text-xs text-muted">The general assistant, with every runbook</span>
              </span>
              {!profile && <Check size={15} className="mt-1 shrink-0 text-accent-text" aria-hidden />}
            </button>
            {profiles.length > 0 && <span className="mx-2.5 my-1 h-px bg-line" aria-hidden />}
            {profiles.map((p) => (
              <button key={p.name} type="button" role="menuitemradio" aria-checked={p.name === profile} onClick={() => void choose(p.name)} className={item}>
                <span className="grid size-8 shrink-0 place-items-center rounded-lg bg-accent/12 text-accent-text"><ProfileIcon icon={p.icon} size={15} /></span>
                <span className="grid min-w-0 flex-1 gap-0.5">
                  <span className="flex items-center gap-2">
                    <span className="truncate text-sm font-medium">{p.title}</span>
                    {p.source === "user" && <span className="shrink-0 text-[11px] text-muted">yours</span>}
                  </span>
                  <span className="line-clamp-2 text-xs leading-[18px] text-muted">{p.description}</span>
                  <span className="mt-0.5"><Access readOnly={p.read_only} compact /></span>
                </span>
                {p.name === profile && <Check size={15} className="mt-1 shrink-0 text-accent-text" aria-hidden />}
              </button>
            ))}
            <span className="mx-2.5 my-1 h-px bg-line" aria-hidden />
            <button type="button" role="menuitem" onClick={() => { setOpen(false); openPage({ name: "settings", tab: "profiles" }); }}
              className="flex w-full items-center gap-2 rounded-lg px-2.5 py-2 text-left text-sm text-fg2 outline-none transition-colors duration-150 ease-out hover:bg-hover hover:text-fg focus-visible:bg-hover">
              <Settings2 size={14} aria-hidden />Manage profiles
            </button>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
