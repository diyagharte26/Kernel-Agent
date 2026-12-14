import { ArrowLeft, Download, FileUp, Plus, Search, TriangleAlert } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Markdown } from "../../components/Markdown";
import { Button, Card, Cmd, Empty, Note, PageHeader, Segmented, Status, cx, useAction } from "../../components/ui";
import { api, type Skill, type SkillCheck } from "../../lib/api";
import { ago, plural } from "../../lib/format";
import { useCan, useStore } from "../../lib/store";
import { Pending, Rows, useLoad } from "./shared";

type Filter = "all" | "user" | "learned" | "builtin";
type View = { mode: "list" } | { mode: "read"; name: string } | { mode: "write"; text: string; from?: Skill };
const SOURCE: Record<Skill["source"], string> = { builtin: "Built in", user: "Yours", learned: "Learned" };
const SOURCE_TONE: Record<Skill["source"], string> = { builtin: "skipped", user: "user", learned: "learned" };

function Warnings({ items }: { items: string[] }) {
  if (!items.length) return null;
  return (
    <ul className="grid gap-1.5 rounded-lg border border-line-strong bg-surface p-3 text-sm text-warn">
      {items.map((text) => <li key={text} className="flex items-start gap-2"><TriangleAlert size={14} className="mt-[3px] shrink-0" aria-hidden /><span className="min-w-0 break-words">{text}</span></li>)}
    </ul>
  );
}

function Reader({ name, onBack, onEdit, onDeleted }: { name: string; onBack: () => void; onEdit: (skill: Skill) => void; onDeleted: () => void }) {
  const { data: skill, error } = useLoad<Skill>(`/api/skills/${encodeURIComponent(name)}`);
  const confirm = useStore((s) => s.confirm);
  const canEdit = useCan("knowledge");
  const action = useAction();
  if (!skill) return <><BackLink onBack={onBack} /><Pending error={error} /></>;
  const removable = canEdit && skill.source !== "builtin";
  const remove = async () => {
    const yes = await confirm({ title: `Delete ${skill.name}`, confirm: "Delete", danger: true,
      body: skill.source === "learned" ? "The agent wrote this skill from its own work. It will no longer be offered." : "If a built-in skill has this name, the built-in one is used again." });
    if (yes !== null) await action.run(async () => { await api(`/api/skills/${encodeURIComponent(skill.name)}`, { method: "DELETE" }); onDeleted(); });
  };
  const download = () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([skill.text || skill.body || ""], { type: "text/markdown" }));
    link.download = `${skill.name}.SKILL.md`;
    link.click();
    URL.revokeObjectURL(link.href);
  };
  return (
    <>
      <BackLink onBack={onBack} />
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 max-w-2xl">
          <h1 className="font-mono text-[20px] font-semibold leading-7">{skill.name}</h1>
          <p className="mt-1.5 text-fg2">{skill.description}</p>
          <p className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
            <Status value={SOURCE_TONE[skill.source]} label={SOURCE[skill.source]} />
            <span>{skill.category}</span>
            {skill.tags.length > 0 && <span>{skill.tags.map((t) => `#${t}`).join(" ")}</span>}
          </p>
        </div>
        <div className="flex gap-2">
          <Button onClick={download}><Download size={15} strokeWidth={1.5} aria-hidden />Download</Button>
          {canEdit && <Button onClick={() => onEdit(skill)}>{skill.source === "user" ? "Edit" : "Customise"}</Button>}
          {removable && <Button variant="danger" onClick={() => void remove()}>Delete</Button>}
        </div>
      </div>
      <Note state={action.state}>{action.text}</Note>
      <Card><Markdown text={skill.body || ""} /></Card>
    </>
  );
}

const BackLink = ({ onBack }: { onBack: () => void }) => (
  <button type="button" onClick={onBack} className="inline-flex items-center gap-1.5 justify-self-start text-sm text-fg2 transition-colors duration-150 ease-out hover:text-fg">
    <ArrowLeft size={15} strokeWidth={1.5} aria-hidden />All skills
  </button>
);

function Writer({ initial, from, onBack, onSaved }: { initial: string; from?: Skill; onBack: () => void; onSaved: (name: string) => void }) {
  const [text, setText] = useState(initial);
  const [check, setCheck] = useState<SkillCheck | null>(null);
  const action = useAction();
  const file = useRef<HTMLInputElement>(null);
  const toast = useStore((s) => s.toast);

  useEffect(() => { setCheck(null); }, [text]);
  const template = () => action.run(async () => { setText((await api<{ text: string }>("/api/skills/template")).text); });
  const load = async (picked: File | undefined) => {
    if (!picked) return;
    if (picked.size > 100_000) return toast("That file is too large to be a skill", true);
    setText(await picked.text());
  };
  const verify = () => action.run(async () => {
    const result = await api<SkillCheck>("/api/skills/check", { body: { text } });
    setCheck(result);
    return result.warnings.length ? "" : `${result.name} is valid`;
  }, "Checking");
  const save = () => action.run(async () => {
    const saved = await api<SkillCheck>("/api/skills", { body: { text } });
    if (saved.warnings.length) toast(`Saved ${saved.name}. ${plural(saved.warnings.length, "Diagnose command")} did not pass the read-only policy, so the agent cannot run ${saved.warnings.length === 1 ? "it" : "them"} on its own`);
    onSaved(saved.name);
  }, "Saving");

  return (
    <>
      <BackLink onBack={onBack} />
      <PageHeader title={from ? (from.source === "user" ? `Edit ${from.name}` : `Customise ${from.name}`) : "New skill"}>
        {from && from.source !== "user"
          ? "Saving stores your own copy. While it exists, the agent uses it instead of the original. Delete your copy to go back."
          : "A skill is one Markdown file: a name and a description the agent always sees, then the runbook it loads when a task matches."}
      </PageHeader>
      <div className="grid gap-5 xl:grid-cols-[minmax(0,1fr)_300px]">
        <div className="grid content-start gap-3">
          <textarea className="control min-h-[520px] font-mono text-[12.5px] leading-5" spellCheck={false} aria-label="SKILL.md" value={text}
            onChange={(e) => setText(e.target.value)} placeholder="Start from the template, or load a SKILL.md file" />
          {check && check.replaces && check.replaces !== "user" && (
            <p className="text-sm text-fg2">Saving replaces the {check.replaces === "builtin" ? "built-in" : "learned"} skill <span className="font-mono">{check.name}</span> for this engine</p>
          )}
          {check && <Warnings items={check.warnings} />}
          <div className="flex flex-wrap items-center justify-end gap-2">
            <Note state={action.state}>{action.text}</Note>
            <input ref={file} type="file" accept=".md,.markdown,.txt,text/markdown,text/plain" hidden onChange={(e) => { void load(e.target.files?.[0]); e.target.value = ""; }} />
            <Button onClick={() => file.current?.click()}><FileUp size={15} strokeWidth={1.5} aria-hidden />Load a file</Button>
            {!from && <Button onClick={() => void template()}>Use the template</Button>}
            <Button onClick={() => void verify()} disabled={!text.trim()}>Check</Button>
            <Button variant="primary" onClick={() => void save()} disabled={!text.trim()} busy={action.busy}>Save skill</Button>
          </div>
        </div>
        <aside className="grid content-start gap-4 text-sm text-fg2">
          <div className="grid gap-1.5">
            <p className="font-medium text-fg">How the agent uses it</p>
            <p>The name and description are in every conversation. The full text is loaded only when the description matches the task, so write the description as "use this when…".</p>
          </div>
          <div className="grid gap-1.5">
            <p className="font-medium text-fg">Diagnose commands</p>
            <p>Commands in the Diagnose section run without approval, so each must be read-only. Check lists the ones the policy would refuse.</p>
            <Cmd host="{host}">systemctl status {"{service}"} --no-pager</Cmd>
          </div>
          <div className="grid gap-1.5">
            <p className="font-medium text-fg">Changes</p>
            <p>Anything that changes a host belongs under Remediate. The agent turns those steps into a plan, and the plan waits for your approval.</p>
          </div>
          <div className="grid gap-1.5">
            <p className="font-medium text-fg">From a terminal</p>
            <Cmd>./syspilot skills add ./SKILL.md</Cmd>
          </div>
        </aside>
      </div>
    </>
  );
}

export function Skills() {
  const { data, error, reload } = useLoad<{ skills: Skill[]; errors: Record<string, string> }>("/api/skills");
  const loadStatus = useStore((s) => s.loadStatus);
  const [view, setView] = useState<View>({ mode: "list" });
  const [filter, setFilter] = useState<Filter>("all");
  const [query, setQuery] = useState("");
  const canEdit = useCan("knowledge");
  const changed = () => { void reload(); void loadStatus().catch(() => {}); };

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (data?.skills || []).filter((s) => (filter === "all" || s.source === filter)
      && (!q || `${s.name} ${s.description} ${s.category} ${s.tags.join(" ")}`.toLowerCase().includes(q)));
  }, [data, filter, query]);

  if (view.mode === "read") {
    return <Reader key={view.name} name={view.name} onBack={() => setView({ mode: "list" })} onDeleted={() => { changed(); setView({ mode: "list" }); }}
      onEdit={(skill) => setView({ mode: "write", text: skill.text || "", from: skill })} />;
  }
  if (view.mode === "write") {
    return <Writer initial={view.text} from={view.from} onBack={() => setView(view.from ? { mode: "read", name: view.from.name } : { mode: "list" })}
      onSaved={(name) => { changed(); setView({ mode: "read", name }); }} />;
  }
  if (!data) return <Pending error={error} />;

  const count = (source: Filter) => data.skills.filter((s) => s.source === source).length;
  const broken = Object.entries(data.errors);
  return (
    <>
      <PageHeader title="Skills" actions={canEdit && <Button variant="primary" onClick={() => setView({ mode: "write", text: "" })}><Plus size={16} strokeWidth={1.5} aria-hidden />New skill</Button>}>
        The runbooks the agent follows. Add your own for the way your team works: it sees each name and description, and loads the full text when a task matches.
      </PageHeader>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Segmented label="Which skills to show" value={filter} onChange={setFilter} options={[
          { value: "all", label: `All ${data.skills.length}` }, { value: "user", label: `Yours ${count("user")}` },
          { value: "learned", label: `Learned ${count("learned")}` }, { value: "builtin", label: `Built in ${count("builtin")}` },
        ]} />
        <label className="relative w-full sm:w-64">
          <Search size={15} strokeWidth={1.5} className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-muted" aria-hidden />
          <input type="search" className="control pl-9" placeholder="Filter by name or topic" aria-label="Filter skills" value={query} onChange={(e) => setQuery(e.target.value)} />
        </label>
      </div>
      {broken.length > 0 && <Warnings items={broken.map(([path, why]) => `${path} was not loaded: ${why}`)} />}
      {shown.length === 0 ? (
        filter === "user" && !query
          ? <Empty title="You have not added a skill yet">Write down how your team checks and fixes something, and the agent follows it. Start from the template with New skill.</Empty>
          : filter === "learned" && !query
            ? <Empty title="Nothing learned yet">After a remediation or a long investigation, the agent may save a runbook of what worked. It appears here, marked as learned.</Empty>
            : <Empty title="No skill matches" />
      ) : (
        <Rows>
          {shown.map((skill) => (
            <button key={skill.name} type="button" onClick={() => setView({ mode: "read", name: skill.name })}
              className="grid w-full gap-x-6 gap-y-1 px-4 py-3 text-left transition-colors duration-150 ease-out hover:bg-raised md:grid-cols-[240px_minmax(0,1fr)_150px]">
              <span className="min-w-0">
                <span className="block truncate font-mono text-[13px] font-medium">{skill.name}</span>
                <span className="text-xs text-muted">{skill.category}</span>
              </span>
              <span className="line-clamp-2 text-sm text-fg2">{skill.description}</span>
              <span className={cx("grid content-start gap-0.5 md:justify-items-end")}>
                <Status value={SOURCE_TONE[skill.source]} label={SOURCE[skill.source]} />
                <span className="text-xs text-muted tabular-nums">{skill.views && skill.last_used ? `used ${skill.views}×, ${ago(skill.last_used)}` : "not used yet"}</span>
              </span>
            </button>
          ))}
        </Rows>
      )}
    </>
  );
}
