import { motion, type Variants } from "framer-motion";
import { Activity, ArrowRight, ArrowUp, BookOpen, Check, ClipboardCheck, FileSearch, MessageSquare, Network, PackageCheck, Plug, Plus, Server, X, Zap, type LucideIcon } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Button, EASE, cx } from "../components/ui";
import { api, type Host } from "../lib/api";
import { ago, plural, setupProgress } from "../lib/format";
import { useStore, type SettingsTab } from "../lib/store";
import { Access, ProfileIcon, ProfileTile, useProfileOf } from "./roles";

/* The first screen of a chat. While something is missing it shows how to get there; after that it is an overview:
   what is connected, checks to start with, the hosts and the latest chats. Everything on it comes from the engine. */

const CHECKS: { icon: LucideIcon; title: string; text: string }[] = [
  { icon: Activity, title: "Fleet health", text: "Give me a health overview of every host: load, memory, disk space and failed services" },
  { icon: PackageCheck, title: "Patches and reboots", text: "Which hosts have pending security patches, and which of them need a reboot?" },
  { icon: Zap, title: "Live patching", text: "Is kernel live patching active on every host, and which CVEs does the loaded live patch fix?" },
  { icon: Network, title: "Cluster and HANA", text: "Check the Pacemaker cluster and HANA system replication on the hosts that run them" },
];

const list: Variants = { hidden: {}, show: { transition: { staggerChildren: 0.045 } } };
const item: Variants = { hidden: { opacity: 0, y: 10 }, show: { opacity: 1, y: 0, transition: { duration: 0.4, ease: EASE } } };

const card = "pane rounded-2xl border border-line bg-surface";
const press = "transition-[border-color,background-color,transform] duration-200 ease-out hover:-translate-y-0.5 hover:border-line-strong hover:bg-raised";

function Tile({ icon: Icon, label, value, note, warn, onClick }: { icon: LucideIcon; label: string; value: ReactNode; note: string; warn?: boolean; onClick: () => void }) {
  return (
    <motion.button type="button" variants={item} onClick={onClick} className={cx(card, press, "flex items-center gap-3.5 px-4 py-3.5 text-left")}>
      <span className={cx("grid size-10 shrink-0 place-items-center rounded-xl ring-1 ring-inset", warn ? "bg-warn/12 text-warn ring-warn/25" : "bg-accent/12 text-accent-text ring-accent-text/20")}>
        <Icon size={18} strokeWidth={1.75} aria-hidden />
      </span>
      <span className="grid min-w-0">
        <span className="flex items-baseline gap-1.5"><span className="text-[20px] font-semibold leading-6 tabular-nums">{value}</span><span className="truncate text-sm text-fg2">{label}</span></span>
        <span className={cx("truncate text-xs", warn ? "text-warn" : "text-muted")}>{note}</span>
      </span>
    </motion.button>
  );
}

const Heading = ({ children, action }: { children: ReactNode; action?: ReactNode }) => (
  <div className="flex items-center justify-between gap-3 px-1">
    <h3 className="text-[13px] font-semibold uppercase tracking-wide text-fg2">{children}</h3>
    {action}
  </div>
);

const LinkButton = ({ onClick, children }: { onClick: () => void; children: ReactNode }) => (
  <button type="button" onClick={onClick} className="inline-flex items-center gap-1 text-xs text-accent-text underline-offset-4 hover:underline">
    {children}<ArrowRight size={12} aria-hidden />
  </button>
);

function Onboarding() {
  const { status, open } = useStore();
  const model = !!status?.llm, host = (status?.hosts ?? 0) > 0;
  const progress = setupProgress(model, host);
  const steps: { done: boolean; tab: SettingsTab; title: string; text: string; cta: string }[] = [
    { done: model, tab: "model", title: "Connect a model", text: "Your own API key or a local endpoint", cta: "Set up model" },
    { done: host, tab: "hosts", title: "Add a host", text: "A machine KernelAgent may log in to", cta: "Set up host" },
  ];
  const next = steps.find((s) => !s.done)?.tab;
  const extras: { icon: LucideIcon; tab: SettingsTab; title: string; text: string }[] = [
    { icon: Plug, tab: "mcp", title: "Connectors", text: status && Object.keys(status.mcp).length ? `${plural(Object.keys(status.mcp).length, "server")} connected` : "Monitoring and management tools, over MCP" },
    { icon: BookOpen, tab: "skills", title: "Runbooks", text: `${plural(status?.skills ?? 0, "skill")} ready to follow` },
    { icon: FileSearch, tab: "kb", title: "Documentation", text: status?.kb_chunks ? `${status.kb_chunks.toLocaleString("en-US")} sections of SUSE guides indexed` : "The SUSE guides are not indexed yet" },
  ];
  return (
    <motion.div initial="hidden" animate="show" variants={list} className="mx-auto grid w-full max-w-[880px] gap-6">
      <motion.div variants={item} className="grid justify-items-center gap-3 text-center">
        <h2 className="text-[30px] font-semibold leading-9 tracking-[-0.025em] text-balance">{progress.title}</h2>
        <div className="flex items-center gap-3">
          <span className="rounded-full bg-ok/15 px-2.5 py-0.5 text-xs font-semibold text-ok">{progress.done} of {progress.total} completed</span>
          <span role="progressbar" aria-label="Setup progress" aria-valuemin={0} aria-valuemax={progress.total} aria-valuenow={progress.done} className="h-1.5 w-28 overflow-hidden rounded-full bg-hover">
            <motion.span className="block h-full rounded-full bg-ok" initial={{ width: 0 }} animate={{ width: `${(progress.done / progress.total) * 100}%` }} transition={{ duration: 0.6, ease: EASE, delay: 0.15 }} />
          </span>
        </div>
        <p className="max-w-[460px] text-[15px] leading-6 text-fg2">{progress.lead}</p>
      </motion.div>

      <div className="grid gap-3">
        {steps.map((step) => (
          <motion.div key={step.tab} variants={item} className={cx(card, "flex flex-wrap items-center gap-x-4 gap-y-3 px-5 py-4", step.tab === next && "!border-ok/45")}>
            <span className={cx("grid size-7 shrink-0 place-items-center rounded-full border-2", step.done ? "border-transparent bg-ok text-page" : "border-dashed border-line-strong")}>
              {step.done && <Check size={15} strokeWidth={3} aria-hidden />}
            </span>
            <span className="grid min-w-0 flex-1"><span className="text-[15px] font-medium">{step.title}</span><span className="text-sm text-muted">{step.text}</span></span>
            {step.done ? (
              <span className="flex min-w-0 items-center gap-2">
                <span className="max-w-[240px] truncate rounded-lg border border-line bg-page/60 px-2.5 py-1 font-mono text-xs text-fg2">
                  {step.tab === "model" ? status?.llm?.model : plural(status?.hosts ?? 0, "host")}
                </span>
                <Button size="sm" onClick={() => open({ name: "settings", tab: step.tab })}>Change</Button>
              </span>
            ) : step.tab === next ? (
              <button type="button" onClick={() => open({ name: "settings", tab: step.tab })}
                className="inline-flex h-10 items-center gap-2 rounded-xl bg-ok px-4 text-sm font-semibold text-page shadow-[0_10px_26px_-12px_var(--ok)] transition-[filter,transform] duration-150 ease-out hover:brightness-110 active:scale-[0.98]">
                <Plus size={16} strokeWidth={2.5} aria-hidden />{step.cta}
              </button>
            ) : <Button onClick={() => open({ name: "settings", tab: step.tab })}>{step.cta}</Button>}
          </motion.div>
        ))}
      </div>

      <motion.div variants={item} className="grid gap-3 @2xl:grid-cols-3">
        {extras.map((extra) => (
          <button key={extra.tab} type="button" onClick={() => open({ name: "settings", tab: extra.tab })} className={cx(card, press, "grid content-start gap-2 p-4 text-left")}>
            <extra.icon size={18} strokeWidth={1.75} className="text-accent-text" aria-hidden />
            <span className="text-sm font-medium">{extra.title}</span>
            <span className="text-xs leading-5 text-muted">{extra.text}</span>
          </button>
        ))}
      </motion.div>

      <motion.div variants={item} className="grid gap-2.5">
        <Heading>Once connected, you can ask</Heading>
        <ul className="grid gap-2 @2xl:grid-cols-2">
          {CHECKS.map((check) => (
            <li key={check.title} className="flex items-start gap-3 rounded-xl border border-dashed border-line px-3.5 py-3 text-sm text-muted">
              <check.icon size={16} strokeWidth={1.75} className="mt-0.5 shrink-0" aria-hidden />{check.text}
            </li>
          ))}
        </ul>
      </motion.div>
    </motion.div>
  );
}

/* "Act as": the roles this chat can start in. Picking one shows the first questions it is good at. */
function Roles() {
  const { profiles, profile, setProfile, open } = useStore();
  if (!profiles.length) return null;
  return (
    <motion.div variants={item} className="grid gap-2.5">
      <Heading action={<LinkButton onClick={() => open({ name: "settings", tab: "profiles" })}>Manage</LinkButton>}>Act as</Heading>
      <div role="radiogroup" aria-label="The role this chat starts in" className="grid gap-2.5 @xl:grid-cols-2 @4xl:grid-cols-3">
        {profiles.map((p) => {
          const on = p.name === profile;
          return (
            <button key={p.name} type="button" role="radio" aria-checked={on} onClick={() => void setProfile(on ? "" : p.name)}
              className={cx(card, press, "group relative flex items-start gap-3 p-3.5 text-left", on && "!border-accent-text/70 !bg-raised shadow-[0_0_0_1px_var(--accent-text)]")}>
              <ProfileTile icon={p.icon} size="sm" />
              <span className="grid min-w-0 flex-1 gap-1">
                <span className="flex items-center gap-2">
                  <span className="truncate text-sm font-medium">{p.title}</span>
                  {p.source === "user" && <span className="shrink-0 text-[11px] text-muted">yours</span>}
                </span>
                <span className="line-clamp-2 text-xs leading-[18px] text-muted">{p.description}</span>
                <span className="mt-0.5"><Access readOnly={p.read_only} compact /></span>
              </span>
              <span className={cx("grid size-5 shrink-0 place-items-center rounded-full border transition-colors duration-150",
                on ? "border-transparent bg-accent text-accent-fg" : "border-line-strong text-transparent group-hover:border-accent-text/60")} aria-hidden>
                <Check size={12} strokeWidth={3} />
              </span>
            </button>
          );
        })}
      </div>
    </motion.div>
  );
}

/* The first questions of the chosen role, or general checks without one. */
function FirstQuestions() {
  const { send, profile, setProfile } = useStore();
  const role = useProfileOf(profile);
  if (role && role.starters.length) {
    return (
      <motion.div key={role.name} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, ease: EASE }} className="grid gap-2.5">
        <Heading action={<button type="button" onClick={() => void setProfile("")} className="inline-flex items-center gap-1 text-xs text-fg2 hover:text-fg"><X size={12} aria-hidden />No role</button>}>
          Ask the {role.title}
        </Heading>
        <div className="grid gap-3 @xl:grid-cols-2">
          {role.starters.map((text) => (
            <button key={text} type="button" onClick={() => void send(text)} className={cx(card, press, "group flex items-start gap-3 p-4 text-left")}>
              <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-accent/12 text-accent-text ring-1 ring-inset ring-accent-text/20"><ProfileIcon icon={role.icon} size={17} /></span>
              <span className="min-w-0 flex-1 text-[13.5px] leading-5 text-fg">{text}</span>
              <ArrowUp size={15} aria-hidden className="mt-0.5 shrink-0 rotate-45 text-muted transition-colors duration-150 group-hover:text-accent-text" />
            </button>
          ))}
        </div>
      </motion.div>
    );
  }
  return (
    <motion.div variants={item} className="grid gap-2.5">
      <Heading>{role ? `Ask the ${role.title}` : "Start with a check"}</Heading>
      <div className="grid gap-3 @xl:grid-cols-2">
        {CHECKS.map((check) => (
          <button key={check.title} type="button" onClick={() => void send(check.text)} className={cx(card, press, "group grid content-start gap-2 p-4 text-left")}>
            <span className="flex items-center justify-between gap-3">
              <span className="grid size-9 place-items-center rounded-xl bg-accent/12 text-accent-text ring-1 ring-inset ring-accent-text/20"><check.icon size={17} strokeWidth={1.75} aria-hidden /></span>
              <ArrowUp size={15} aria-hidden className="rotate-45 text-muted transition-colors duration-150 group-hover:text-accent-text" />
            </span>
            <span className="text-sm font-medium">{check.title}</span>
            <span className="text-[13px] leading-5 text-fg2">{check.text}</span>
          </button>
        ))}
      </div>
    </motion.div>
  );
}

const SHOWN_HOSTS = 6;

function Overview() {
  const { status, open, send, sessions, openSession, approvals, profiles, set, toast } = useStore();
  const [hosts, setHosts] = useState<Host[] | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    void api<Host[]>("/api/hosts").then((next) => live && setHosts(next)).catch(() => live && setFailed(true));
    return () => { live = false; };
  }, [status?.hosts]);

  const connected = Object.values(status?.mcp || {}).filter((s) => s.ok).length;
  const missing = status?.mcp_missing.length ?? 0;
  const connectors = Object.keys(status?.mcp || {}).length + missing;
  const waiting = approvals.filter((a) => a.status === "pending").length;
  const recent = sessions.slice(0, 5);
  const progress = setupProgress(true, true);

  return (
    <motion.div initial="hidden" animate="show" variants={list} className="grid gap-6">
      <motion.div variants={item}>
        <h2 className="text-[28px] font-semibold leading-9 tracking-[-0.025em]">{progress.title}</h2>
        <p className="mt-1.5 max-w-[640px] text-[15px] leading-6 text-fg2">{progress.lead}</p>
      </motion.div>

      <div className="grid grid-cols-2 gap-3 @4xl:grid-cols-4">
        <Tile icon={Server} value={status?.hosts ?? 0} label={status?.hosts === 1 ? "host" : "hosts"} note="in the inventory" onClick={() => open({ name: "settings", tab: "hosts" })} />
        <Tile icon={Plug} value={`${connected}/${connectors}`} label="connectors" warn={connected < connectors}
          note={missing ? `${missing} without an address` : connected < connectors ? "some do not answer" : "all answering"} onClick={() => open({ name: "settings", tab: "mcp" })} />
        <Tile icon={BookOpen} value={status?.skills ?? 0} label="runbooks" note={status?.kb_chunks ? `${status.kb_chunks.toLocaleString("en-US")} documentation sections` : "documentation not indexed"} onClick={() => open({ name: "settings", tab: "skills" })} />
        <Tile icon={ClipboardCheck} value={waiting} label="to approve" warn={waiting > 0} note={waiting ? "a plan is waiting for you" : "nothing is waiting"} onClick={() => set({ panelOpen: true })} />
      </div>

      <Roles />

      <div className="grid items-start gap-5 @3xl:grid-cols-[minmax(0,1.55fr)_minmax(0,1fr)]">
        <div className="grid gap-5">
          <FirstQuestions />

          {recent.length > 0 && (
            <motion.div variants={item} className="grid gap-2.5">
              <Heading>Recent chats</Heading>
              <ul className={cx(card, "overflow-hidden [&>*+*]:border-t [&>*+*]:border-line")}>
                {recent.map((chat) => (
                  <li key={chat.id}>
                    <button type="button" onClick={() => void openSession(chat.id).catch((err) => toast((err as Error).message, true))}
                      className="flex w-full items-center gap-3 px-4 py-2.5 text-left text-sm transition-colors duration-150 ease-out hover:bg-raised">
                      {chat.profile ? <ProfileIcon icon={profiles.find((p) => p.name === chat.profile)?.icon} size={14} className="shrink-0 text-accent-text" />
                        : <MessageSquare size={14} aria-hidden className="shrink-0 text-muted" />}
                      <span className="min-w-0 flex-1 truncate">{chat.title}</span>
                      <span className="shrink-0 text-xs text-muted">{ago(chat.updated_at)}</span>
                    </button>
                  </li>
                ))}
              </ul>
            </motion.div>
          )}
        </div>

        <motion.div variants={item} className="grid gap-2.5">
          <Heading action={<LinkButton onClick={() => open({ name: "settings", tab: "hosts" })}>Manage</LinkButton>}>Your hosts</Heading>
          <ul className={cx(card, "overflow-hidden [&>*+*]:border-t [&>*+*]:border-line")}>
            {hosts === null && <li className="px-4 py-3 text-sm text-muted">{failed ? "The hosts could not be loaded" : "Loading"}</li>}
            {hosts?.slice(0, SHOWN_HOSTS).map((host) => (
              <li key={host.name} className="flex items-center gap-3 px-4 py-2.5">
                <Server size={14} aria-hidden className="shrink-0 text-muted" />
                <span className="grid min-w-0 flex-1">
                  <span className="truncate font-mono text-[13px]">{host.name}</span>
                  <span className="truncate text-xs text-muted">{[host.os, host.tags.join(", "), host.address !== host.name ? host.address : ""].filter(Boolean).join(" · ")}</span>
                </span>
                <Button size="sm" aria-label={`Check ${host.name}`} onClick={() => void send(`Give me a health overview of ${host.name}: load, memory, disk space and failed services`)}>Check</Button>
              </li>
            ))}
            {hosts && hosts.length > SHOWN_HOSTS && (
              <li className="px-4 py-2.5"><LinkButton onClick={() => open({ name: "settings", tab: "hosts" })}>{`${hosts.length - SHOWN_HOSTS} more`}</LinkButton></li>
            )}
          </ul>
        </motion.div>
      </div>
    </motion.div>
  );
}

export function Start() {
  const status = useStore((s) => s.status);
  const ready = !!status?.llm && (status?.hosts ?? 0) > 0;
  return <div className="@container my-auto w-full py-4">{ready ? <Overview /> : <Onboarding />}</div>;
}
