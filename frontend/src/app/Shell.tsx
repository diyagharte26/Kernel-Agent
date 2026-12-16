import { AnimatePresence, motion } from "framer-motion";
import { BookOpen, CalendarClock, ClipboardCheck, History, Info, PanelLeftClose, PanelLeftOpen, Pencil, Plug, Plus, Search, Settings as SettingsIcon, Trash2, TriangleAlert, UserRound, Drama, X, type LucideIcon } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Ambient } from "../components/Ambient";
import { IconButton, Logo, RenameInput, Tip, cx, fade } from "../components/ui";
import { ago, groupChats, plural } from "../lib/format";
import { useStore, type SettingsTab } from "../lib/store";
import { Approvals } from "./Approvals";
import { Chat } from "./Chat";
import { Schedules } from "./Schedules";
import { ProfileIcon } from "./roles";
import { Settings } from "./settings";

function NavRow({ icon: Icon, active, onClick, children, meta }: { icon: LucideIcon; active?: boolean; onClick: () => void; children: ReactNode; meta?: ReactNode }) {
  return (
    <button type="button" onClick={onClick} aria-current={active ? "page" : undefined}
      className={cx("flex h-8 w-full items-center gap-2.5 rounded-md px-2.5 text-left text-sm transition-colors duration-150 ease-out",
        active ? "bg-hover text-fg" : "text-fg2 hover:bg-hover hover:text-fg")}>
      <Icon size={16} strokeWidth={1.5} className="shrink-0" aria-hidden />
      <span className="min-w-0 flex-1 truncate">{children}</span>
      {meta}
    </button>
  );
}

/* Settings pages with their own entry in the sidebar: "Settings" is not highlighted for them. */
const SHORTCUTS: SettingsTab[] = ["mcp", "skills", "incidents", "profiles"];

function Sidebar() {
  const { sessions, current, page, status, approvals, me, profiles, streaming, newChat, openSession, deleteSession, renameSession, open, go, set, confirm, toast, toggleSide } = useStore();
  const [query, setQuery] = useState("");
  const [renaming, setRenaming] = useState<string | null>(null);
  const waiting = approvals.filter((a) => a.status === "pending").length;
  const tab = page.name === "settings" ? page.tab : null;
  const connectors = Object.values(status?.mcp || {}).filter((s) => s.ok).length;
  const roleOf = (name: string) => profiles.find((p) => p.name === name);

  const remove = async (id: string, title: string) => {
    const yes = await confirm({ title: "Delete this chat", body: `"${title}" and its messages are removed. Plans and incident records stay.`, confirm: "Delete", danger: true });
    if (yes !== null) await deleteSession(id).catch((err) => toast((err as Error).message, true));
  };
  const rename = (id: string, title: string, next: string | null) => {
    setRenaming(null);
    const name = next?.trim();
    if (name && name !== title) void renameSession(id, name).catch((err) => toast((err as Error).message, true));
  };
  const wanted = query.trim().toLowerCase();
  const groups = groupChats(wanted ? sessions.filter((chat) => chat.title.toLowerCase().includes(wanted)) : sessions);
  const rowAct = "grid size-6 place-items-center rounded text-muted transition-colors duration-150 ease-out hover:bg-hover";

  return (
    <>
      <div className="flex h-14 shrink-0 items-center justify-between pr-2 pl-4">
        <Logo size={26} />
        <IconButton label="Collapse the sidebar" className="max-lg:hidden" onClick={toggleSide}><PanelLeftClose size={17} strokeWidth={1.5} aria-hidden /></IconButton>
      </div>
      <div className="px-3">
        <button type="button" onClick={() => newChat()} disabled={streaming}
          className="pane flex h-9 w-full items-center gap-2 rounded-xl border border-line-strong bg-surface px-3 text-sm font-medium transition-[background-color,border-color,transform] duration-200 ease-out hover:border-accent-text/60 hover:bg-raised active:scale-[0.98] disabled:opacity-50">
          <Plus size={16} strokeWidth={1.5} aria-hidden />New chat
        </button>
      </div>

      {sessions.length > 5 && (
        <div className="mt-3 px-3">
          <label className="flex h-8 items-center gap-2 rounded-md border border-line px-2.5 text-sm transition-colors duration-150 ease-out focus-within:border-accent-text">
            <Search size={14} aria-hidden className="shrink-0 text-muted" />
            <input value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search chats" aria-label="Search chats"
              onKeyDown={(e) => { if (e.key === "Escape") setQuery(""); }}
              className="min-w-0 flex-1 bg-transparent outline-none placeholder:text-muted" />
            {query && <button type="button" aria-label="Clear the search" onClick={() => setQuery("")} className="grid size-5 shrink-0 place-items-center rounded text-muted hover:text-fg"><X size={13} aria-hidden /></button>}
          </label>
        </div>
      )}

      <nav aria-label="Chats" className="mt-3 min-h-0 flex-1 overflow-y-auto px-3 pb-2">
        {sessions.length === 0 && <p className="px-2.5 py-1 text-sm text-muted">No chats yet</p>}
        {sessions.length > 0 && groups.length === 0 && <p className="px-2.5 py-1 text-sm text-muted">No chat is named like that</p>}
        {groups.map((group) => (
          <section key={group.label} className="mb-3 last:mb-0">
            <h2 className="px-2.5 pb-1.5 text-xs text-muted">{group.label}</h2>
            <ul className="flex flex-col gap-px">
              {group.chats.map((session) => {
                const active = page.name === "chat" && session.id === current;
                const role = session.profile ? roleOf(session.profile) : undefined;
                if (renaming === session.id) {
                  return (
                    <li key={session.id}>
                      <RenameInput value={session.title} label="Chat name" className="h-8 w-full text-sm" onDone={(next) => rename(session.id, session.title, next)} />
                    </li>
                  );
                }
                return (
                  <li key={session.id} className="group relative">
                    <Tip text={`${session.title} · ${ago(session.updated_at)}${session.profile ? ` · as ${role?.title ?? session.profile}` : ""}`}>
                    <button type="button" onClick={() => void openSession(session.id).catch((err) => toast((err as Error).message, true))}
                      onDoubleClick={() => setRenaming(session.id)}
                      aria-current={active ? "page" : undefined}
                      className={cx("flex h-8 w-full items-center gap-2 rounded-md pr-2.5 pl-2.5 text-left text-sm transition-colors duration-150 ease-out",
                        "group-focus-within:pr-14 group-hover:pr-14", active ? "bg-hover text-fg [@media(hover:none)]:pr-14" : "text-fg2 hover:bg-hover hover:text-fg")}>
                      {session.kind === "schedule" && <CalendarClock size={13} strokeWidth={1.5} className="shrink-0 text-muted" aria-label="Scheduled task" />}
                      {session.profile && (
                        <span className="grid size-[18px] shrink-0 place-items-center rounded-md bg-accent/12 text-accent-text" role="img" aria-label={`As ${role?.title ?? session.profile}`}>
                          <ProfileIcon icon={role?.icon} size={11} />
                        </span>
                      )}
                      <span className="min-w-0 flex-1 truncate">{session.title}</span>
                    </button>
                    </Tip>
                    <span className={cx("absolute top-1 right-1 flex opacity-0 transition-opacity duration-150 ease-out group-focus-within:opacity-100 group-hover:opacity-100",
                      active && "[@media(hover:none)]:opacity-100")}>
                      <button type="button" aria-label={`Rename chat ${session.title}`} title="Rename" onClick={() => setRenaming(session.id)} className={cx(rowAct, "hover:text-fg")}>
                        <Pencil size={13} aria-hidden />
                      </button>
                      <button type="button" aria-label={`Delete chat ${session.title}`} title="Delete" onClick={() => void remove(session.id, session.title)} className={cx(rowAct, "hover:text-danger")}>
                        <Trash2 size={13} aria-hidden />
                      </button>
                    </span>
                  </li>
                );
              })}
            </ul>
          </section>
        ))}
      </nav>

      <nav aria-label="Workspace" className="grid gap-px border-t border-line px-3 py-3">
        <NavRow icon={ClipboardCheck} onClick={() => set({ panelOpen: true, page: { name: "chat" }, navOpen: false })}
          meta={waiting > 0 && <span className="font-mono text-xs text-warn tabular-nums">{waiting}</span>}>Approvals</NavRow>
        <NavRow icon={CalendarClock} active={page.name === "schedules"} onClick={() => open({ name: "schedules" })}>Scheduled tasks</NavRow>
        <NavRow icon={Drama} active={tab === "profiles"} onClick={() => open({ name: "settings", tab: "profiles" })}
          meta={status && <span className="font-mono text-xs text-muted tabular-nums">{status.profiles ?? profiles.length}</span>}>Role profiles</NavRow>
        <NavRow icon={Plug} active={tab === "mcp"} onClick={() => open({ name: "settings", tab: "mcp" })}
          meta={status && <span className={cx("font-mono text-xs tabular-nums", status.mcp_missing.length ? "text-warn" : "text-muted")} title={status.mcp_missing.length ? `No address yet: ${status.mcp_missing.join(", ")}` : undefined}>{connectors}/{Object.keys(status.mcp).length + status.mcp_missing.length}</span>}>Connectors</NavRow>
        <NavRow icon={BookOpen} active={tab === "skills"} onClick={() => open({ name: "settings", tab: "skills" })}
          meta={status && <span className="font-mono text-xs text-muted tabular-nums">{status.skills}</span>}>Skills</NavRow>
        <NavRow icon={History} active={tab === "incidents"} onClick={() => open({ name: "settings", tab: "incidents" })}
          meta={status && status.incidents > 0 && <span className="font-mono text-xs text-muted tabular-nums">{status.incidents}</span>}>Incident memory</NavRow>
        <NavRow icon={SettingsIcon} active={tab !== null && !SHORTCUTS.includes(tab)} onClick={() => open({ name: "settings", tab: "appearance" })}>Settings</NavRow>
        <NavRow icon={Info} onClick={() => go("about")}>About KernelAgent</NavRow>
      </nav>

      <div className="flex items-center gap-2 border-t border-line py-3 pr-3 pl-5 text-xs text-muted">
        {status ? (
          <div className="min-w-0 flex-1">
            <p className="truncate text-sm text-fg2">{me?.name || "KernelAgent"}</p>
            <p className="truncate">Local, on this machine</p>
            <p className="mt-1.5 flex min-w-0 items-center gap-1.5">
              {status.hosts > 0 ? <span className="shrink-0">{plural(status.hosts, "host")}</span> : (
                <button type="button" onClick={() => open({ name: "settings", tab: "hosts" })} title="Add a host"
                  className="inline-flex shrink-0 items-center gap-1 rounded-full bg-warn/15 px-2 py-0.5 font-medium text-warn ring-1 ring-inset ring-warn/30 transition-colors duration-150 hover:bg-warn/25">
                  <TriangleAlert size={11} aria-hidden />0 hosts
                </button>
              )}
              <span aria-hidden>·</span>
              <span className="min-w-0 truncate" title={`KernelAgent v${status.version}`}>
                {status.llm ? <span className="font-mono">{status.llm.model}</span> : <span className="text-warn">no model</span>}
                {/* The badge takes the room; the version would be cut mid-way. */}
                {status.hosts > 0 && ` · v${status.version}`}
              </span>
            </p>
          </div>
        ) : <p className="flex-1">Connecting to KernelAgent</p>}
        <IconButton label="You and appearance" onClick={() => open({ name: "settings", tab: "appearance" })}><UserRound size={15} strokeWidth={1.5} aria-hidden /></IconButton>
      </div>
    </>
  );
}

/* The sidebar collapsed on a wide screen: the same places, as icons. */
function Rail() {
  const { page, status, approvals, streaming, newChat, open, go, set, toggleSide } = useStore();
  const waiting = approvals.filter((a) => a.status === "pending").length;
  const tab = page.name === "settings" ? page.tab : null;
  const item = (active: boolean) => cx("relative", active && "bg-hover text-fg");
  return (
    <div className="flex h-full flex-col items-center gap-1 py-3">
      <IconButton label="Expand the sidebar" onClick={toggleSide}><PanelLeftOpen size={17} strokeWidth={1.5} aria-hidden /></IconButton>
      <IconButton label="New chat" disabled={streaming} onClick={() => newChat()} className="mt-2 border border-line-strong bg-surface disabled:opacity-50">
        <Plus size={16} strokeWidth={1.5} aria-hidden />
      </IconButton>
      <nav aria-label="Workspace" className="mt-auto flex flex-col items-center gap-1">
        <IconButton label={waiting ? `Approvals, ${waiting} waiting` : "Approvals"} className="relative" onClick={() => set({ panelOpen: true, page: { name: "chat" } })}>
          <ClipboardCheck size={16} strokeWidth={1.5} aria-hidden />
          {waiting > 0 && <span className="absolute top-1 right-1 size-2 rounded-full bg-warn" aria-hidden />}
        </IconButton>
        <IconButton label="Scheduled tasks" className={item(page.name === "schedules")} onClick={() => open({ name: "schedules" })}><CalendarClock size={16} strokeWidth={1.5} aria-hidden /></IconButton>
        <IconButton label="Role profiles" className={item(tab === "profiles")} onClick={() => open({ name: "settings", tab: "profiles" })}><Drama size={16} strokeWidth={1.5} aria-hidden /></IconButton>
        <IconButton label="Connectors" className={item(tab === "mcp")} onClick={() => open({ name: "settings", tab: "mcp" })}>
          <Plug size={16} strokeWidth={1.5} aria-hidden />
          {status && status.mcp_missing.length > 0 && <span className="absolute top-1 right-1 size-2 rounded-full bg-warn" aria-hidden />}
        </IconButton>
        <IconButton label="Skills" className={item(tab === "skills")} onClick={() => open({ name: "settings", tab: "skills" })}><BookOpen size={16} strokeWidth={1.5} aria-hidden /></IconButton>
        <IconButton label="Incident memory" className={item(tab === "incidents")} onClick={() => open({ name: "settings", tab: "incidents" })}><History size={16} strokeWidth={1.5} aria-hidden /></IconButton>
        <IconButton label="Settings" className={item(tab !== null && !SHORTCUTS.includes(tab))} onClick={() => open({ name: "settings", tab: "appearance" })}><SettingsIcon size={16} strokeWidth={1.5} aria-hidden /></IconButton>
        <span className="my-1 h-px w-6 bg-line" aria-hidden />
        <IconButton label="About KernelAgent" onClick={() => go("about")}><Info size={16} strokeWidth={1.5} aria-hidden /></IconButton>
      </nav>
    </div>
  );
}

/* Wide enough for the sidebar to sit beside the page (Tailwind's lg). */
function useWide() {
  const query = "(min-width: 1024px)";
  const [wide, setWide] = useState(() => typeof window !== "undefined" && window.matchMedia(query).matches);
  useEffect(() => {
    const media = window.matchMedia(query);
    const change = () => setWide(media.matches);
    media.addEventListener("change", change);
    return () => media.removeEventListener("change", change);
  }, []);
  return wide;
}

export function Shell() {
  const { page, navOpen, sideCollapsed, set, loadStatus } = useStore();
  const rail = useWide() && sideCollapsed;
  useEffect(() => {
    const timer = setInterval(() => void loadStatus().catch(() => {}), 30000);
    return () => clearInterval(timer);
  }, [loadStatus]);

  return (
    <div className="app-glass relative isolate flex h-dvh overflow-hidden bg-page">
      <Ambient />
      <AnimatePresence>
        {navOpen && <motion.div {...fade} className="fixed inset-0 z-30 bg-scrim lg:hidden" onClick={() => set({ navOpen: false })} />}
      </AnimatePresence>
      <aside className={cx("blurred fixed inset-y-0 left-0 z-40 flex shrink-0 flex-col border-r border-line bg-side transition-[transform,width] duration-200 ease-out lg:static lg:z-auto lg:translate-x-0",
        rail ? "w-14" : "w-[260px]", navOpen ? "translate-x-0" : "-translate-x-full max-lg:invisible")}>
        {rail ? <Rail /> : <Sidebar />}
      </aside>
      <main className="flex min-w-0 flex-1">{page.name === "chat" ? <Chat /> : page.name === "schedules" ? <Schedules /> : <Settings />}</main>
      <Approvals />
    </div>
  );
}
