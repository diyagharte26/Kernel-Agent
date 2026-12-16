import { motion } from "framer-motion";
import { Menu } from "lucide-react";
import type { ReactNode } from "react";
import { EASE, Empty, IconButton, cx } from "../../components/ui";
import { useStore, type SettingsTab } from "../../lib/store";
import { Channels } from "./Channels";
import { Hosts, Mcp, Model } from "./Connections";
import { Audit, General } from "./General";
import { Incidents, Kb, Notes } from "./Knowledge";
import { Appearance } from "./Personal";
import { Profiles } from "./Profiles";
import { Skills } from "./Skills";

interface Tab { id: SettingsTab; label: string; page: () => ReactNode }
const GROUPS: { title: string; tabs: Tab[] }[] = [
  { title: "You", tabs: [
    { id: "appearance", label: "You and appearance", page: () => <Appearance /> },
  ] },
  { title: "Agent", tabs: [
    { id: "profiles", label: "Role profiles", page: () => <Profiles /> },
    { id: "skills", label: "Skills", page: () => <Skills /> },
  ] },
  { title: "Connections", tabs: [
    { id: "model", label: "Model providers", page: () => <Model /> },
    { id: "hosts", label: "Hosts", page: () => <Hosts /> },
    { id: "mcp", label: "Connectors", page: () => <Mcp /> },
    { id: "channels", label: "Notifications", page: () => <Channels /> },
  ] },
  { title: "Knowledge", tabs: [
    { id: "incidents", label: "Incident memory", page: () => <Incidents /> },
    { id: "notes", label: "Notes", page: () => <Notes /> },
    { id: "kb", label: "Documentation", page: () => <Kb /> },
  ] },
  { title: "System", tabs: [
    { id: "general", label: "General", page: () => <General /> },
    { id: "audit", label: "Audit log", page: () => <Audit /> },
  ] },
];

export function Settings() {
  const { page, open, set } = useStore();
  const groups = GROUPS;
  const wanted: SettingsTab = page.name === "settings" ? page.tab : "appearance";
  const tab = groups.flatMap((group) => group.tabs).find((t) => t.id === wanted);
  return (
    <section className="flex min-h-0 min-w-0 flex-1 flex-col">
      <header className="blurred flex h-14 shrink-0 items-center gap-3 border-b border-line bg-side px-4 lg:hidden">
        <IconButton label="Show navigation" onClick={() => set({ navOpen: true })}><Menu size={17} aria-hidden /></IconButton>
        <select className="control h-9 max-w-[240px]" aria-label="Settings page" value={wanted} onChange={(e) => open({ name: "settings", tab: e.target.value as SettingsTab })}>
          {groups.map((group) => (
            <optgroup key={group.title} label={group.title}>
              {group.tabs.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}
            </optgroup>
          ))}
        </select>
      </header>
      <div className="flex min-h-0 flex-1">
        <nav aria-label="Settings" className="blurred hidden w-[216px] shrink-0 overflow-y-auto border-r border-line bg-side px-3 py-5 lg:block">
          {groups.map((group) => (
            <div key={group.title} className="mb-5">
              <p className="px-2.5 pb-1.5 text-xs text-muted">{group.title}</p>
              {group.tabs.map((t) => (
                <button key={t.id} type="button" onClick={() => open({ name: "settings", tab: t.id })} aria-current={t.id === wanted ? "page" : undefined}
                  className={cx("relative flex h-8 w-full items-center rounded-lg px-2.5 text-left text-sm transition-colors duration-150 ease-out",
                    t.id === wanted ? "text-fg" : "text-fg2 hover:bg-hover hover:text-fg")}>
                  {t.id === wanted && <motion.span layoutId="settings-pill" aria-hidden transition={{ type: "spring", stiffness: 480, damping: 40 }}
                    className="pane absolute inset-0 rounded-lg border border-line bg-raised" />}
                  <span className="relative">{t.label}</span>
                </button>
              ))}
            </div>
          ))}
        </nav>
        <div className="min-w-0 flex-1 overflow-y-auto">
          <motion.div key={wanted} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, ease: EASE }}
            className="mx-auto grid w-full max-w-[1120px] grid-cols-[minmax(0,1fr)] content-start gap-5 px-5 py-7 lg:px-10">
            {tab ? tab.page() : <Empty title="No such page" />}
          </motion.div>
        </div>
      </div>
    </section>
  );
}
