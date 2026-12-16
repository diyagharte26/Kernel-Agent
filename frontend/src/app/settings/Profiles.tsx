import { motion } from "framer-motion";
import { AlertCircle, ArrowLeft, BookOpen, Check, Download, FileUp, Loader2, MessageSquarePlus, Plus, ShieldOff, TriangleAlert } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Button, Cmd, EASE, Empty, Note, PageHeader, Segmented, Status, cx, useAction } from "../../components/ui";
import { api, type ProfileCheck, type ProfileDetail, type ProfileSummary, type Profiles as Data } from "../../lib/api";
import { plural } from "../../lib/format";
import { useStore } from "../../lib/store";
import { Access, ProfileIcon, ProfileTile, SkillChips } from "../roles";
import { Pending, useLoad } from "./shared";

/* Role profiles: a job the agent takes on for a whole chat or scheduled task. A profile is one Markdown file with
   YAML frontmatter, like a skill. Built-in ones ship with KernelAgent; yours win on a name clash. */

type Filter = "all" | "builtin" | "user";
type View = { mode: "list" } | { mode: "write"; text: string; from?: ProfileDetail };

const SOURCE: Record<ProfileSummary["source"], { label: string; tone: string }> = {
  builtin: { label: "Built in", tone: "skipped" }, user: { label: "Yours", tone: "user" },
};

function Warnings({ items, tone = "warn" }: { items: string[]; tone?: "warn" | "danger" }) {
  if (!items.length) return null;
  return (
    <ul className={cx("grid gap-1.5 rounded-xl border border-line-strong bg-surface p-3 text-sm", tone === "warn" ? "text-warn" : "text-danger")}>
      {items.map((text) => (
        <li key={text} className="flex items-start gap-2">
          {tone === "warn" ? <TriangleAlert size={14} className="mt-[3px] shrink-0" aria-hidden /> : <AlertCircle size={14} className="mt-[3px] shrink-0" aria-hidden />}
          <span className="min-w-0 break-words">{text}</span>
        </li>
      ))}
    </ul>
  );
}

const BackLink = ({ onBack }: { onBack: () => void }) => (
  <button type="button" onClick={onBack} className="inline-flex items-center gap-1.5 justify-self-start text-sm text-fg2 transition-colors duration-150 ease-out hover:text-fg">
    <ArrowLeft size={15} strokeWidth={1.5} aria-hidden />All profiles
  </button>
);

/* What a profile does, drawn the same way on its card and in the editor's preview. */
function Facts({ profile, missing = [] }: { profile: ProfileSummary; missing?: string[] }) {
  return (
    <>
      <div className="flex flex-wrap items-center gap-1.5">
        <Access readOnly={profile.read_only} />
        {profile.deny_tools.length > 0 && (
          <span title={profile.deny_tools.join(", ")} className="inline-flex items-center gap-1 whitespace-nowrap rounded-full bg-hover px-2 py-0.5 text-[11.5px] font-medium text-fg2 ring-1 ring-inset ring-line-strong">
            <ShieldOff size={11} strokeWidth={2} aria-hidden />{plural(profile.deny_tools.length, "tool")} withheld
          </span>
        )}
      </div>
      {profile.skills.length > 0 ? <SkillChips skills={profile.skills} missing={missing} />
        : <p className="text-xs text-muted">No runbook is loaded first. The agent picks them as the task needs.</p>}
    </>
  );
}

function ProfileCard({ profile, onEdit, onDeleted }: { profile: ProfileSummary; onEdit: (detail: ProfileDetail) => void; onDeleted: () => void }) {
  const { newChat, confirm, toast } = useStore();
  const action = useAction();
  const path = `/api/profiles/${encodeURIComponent(profile.name)}`;
  const edit = () => void action.run(async () => { onEdit(await api<ProfileDetail>(path)); }, "Opening");
  const remove = async () => {
    let overrides = false;
    try { overrides = (await api<ProfileDetail>(path)).overrides_builtin; } catch { /* asked below anyway */ }
    const yes = await confirm({
      title: `Delete ${profile.title}`, confirm: "Delete", danger: true,
      body: overrides
        ? `Your copy is removed, and the built-in ${profile.name} profile comes back. Chats and scheduled tasks that use it continue with the built-in one.`
        : `The profile is removed. Chats and scheduled tasks that use ${profile.name} no longer get its instructions.`,
    });
    if (yes === null) return;
    await action.run(async () => {
      const result = await api<{ deleted: boolean; builtin_restored: boolean }>(path, { method: "DELETE" });
      toast(result.builtin_restored ? `Deleted. The built-in ${profile.name} is used again` : `${profile.title} was deleted`);
      onDeleted();
    }, "Deleting");
  };
  return (
    <motion.article layout="position" initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, ease: EASE }}
      aria-label={profile.title} className="pane flex flex-col gap-3 rounded-2xl border border-line bg-surface p-4 transition-colors duration-150 ease-out hover:border-line-strong">
      <div className="flex items-start gap-3">
        <ProfileTile icon={profile.icon} />
        <div className="min-w-0 flex-1">
          <h3 className="truncate text-[15px] font-medium leading-6">{profile.title}</h3>
          <p className="truncate font-mono text-[11.5px] text-muted">{profile.name}</p>
        </div>
        <Status value={SOURCE[profile.source].tone} label={SOURCE[profile.source].label} />
      </div>
      <p className="text-sm leading-[21px] text-fg2">{profile.description}</p>
      <Facts profile={profile} />
      {profile.starters.length > 0 && (
        <p className="truncate text-xs text-muted" title={profile.starters.join("\n")}>
          <span className="text-fg2">Asks like</span> “{profile.starters[0]}”{profile.starters.length > 1 && ` and ${profile.starters.length - 1} more`}
        </p>
      )}
      <div className="mt-auto flex flex-wrap items-center gap-1.5 border-t border-line pt-3">
        <Button size="sm" variant="primary" onClick={() => newChat(profile.name)}><MessageSquarePlus size={14} aria-hidden />Start a chat</Button>
        <Button size="sm" busy={action.busy && action.text === "Opening"} onClick={edit}>{profile.source === "user" ? "Edit" : "Customise"}</Button>
        {profile.source === "user" && <Button size="sm" variant="danger" onClick={() => void remove()}>Delete</Button>}
        {action.state === "bad" && <span className="w-full"><Note state="bad">{action.text}</Note></span>}
      </div>
    </motion.article>
  );
}

type Checked = { state: "idle" | "checking" } | { state: "ok"; result: ProfileCheck } | { state: "bad"; error: string };

/* Validate the text as it is typed, a moment after typing stops. The last valid result stays for the preview. */
function useCheck(text: string) {
  const [checked, setChecked] = useState<Checked>({ state: "idle" });
  const [last, setLast] = useState<ProfileCheck | null>(null);
  useEffect(() => {
    if (!text.trim()) { setChecked({ state: "idle" }); return; }
    setChecked({ state: "checking" });
    const abort = new AbortController();
    const timer = setTimeout(() => {
      api<ProfileCheck>("/api/profiles/check", { body: { text }, signal: abort.signal })
        .then((result) => { setChecked({ state: "ok", result }); setLast(result); })
        .catch((err) => { if ((err as Error).name !== "AbortError") setChecked({ state: "bad", error: (err as Error).message }); });
    }, 450);
    return () => { clearTimeout(timer); abort.abort(); };
  }, [text]);
  return { checked, last };
}

function CheckState({ checked }: { checked: Checked }) {
  const base = "inline-flex items-center gap-1.5 text-xs";
  if (checked.state === "checking") return <span className={cx(base, "text-muted")} role="status"><Loader2 size={12} className="animate-spin" aria-hidden />Checking</span>;
  if (checked.state === "ok") return <span className={cx(base, "text-ok")} role="status"><Check size={13} strokeWidth={2.5} aria-hidden />Valid</span>;
  if (checked.state === "bad") return <span className={cx(base, "text-danger")} role="status"><AlertCircle size={13} aria-hidden />Not valid yet</span>;
  return null;
}

function Writer({ initial, from, onBack, onSaved }: { initial: string; from?: ProfileDetail; onBack: () => void; onSaved: (saved: ProfileDetail) => void }) {
  const { profiles, confirm, toast } = useStore();
  const [text, setText] = useState(initial);
  const { checked, last } = useCheck(text);
  const action = useAction();
  const file = useRef<HTMLInputElement>(null);
  const edited = text !== initial;

  const result = checked.state === "ok" ? checked.result : null;
  const notes = useMemo(() => {
    if (!result) return [];
    const out: string[] = [];
    const existing = profiles.find((p) => p.name === result.name);
    if (from && from.name === result.name) {
      if (from.source === "builtin") out.push(`Saving makes your own copy of ${from.title}. While it exists, it is used instead of the built-in one. Delete your copy to go back.`);
    } else if (from && result.name !== from.name) {
      out.push(`Saving under the new name ${result.name} keeps ${from.name} as it is.`);
      if (existing) out.push(existing.source === "builtin" ? `A built-in profile is called ${result.name}: yours is used instead of it.` : `You already have a profile called ${result.name}: saving replaces it.`);
    } else if (result.replaces && existing) {
      out.push(existing.source === "builtin" ? `A built-in profile is called ${result.name}. Saving overrides it with yours, until you delete yours.` : `You already have a profile called ${result.name}. Saving replaces it.`);
    }
    return out;
  }, [result, from, profiles]);

  const load = async (picked: File | undefined) => {
    if (!picked) return;
    if (picked.size > 16_000) return toast("That file is too large to be a profile (16,000 characters at most)", true);
    setText(await picked.text());
  };
  const download = () => {
    const link = document.createElement("a");
    link.href = URL.createObjectURL(new Blob([text], { type: "text/markdown" }));
    link.download = `${result?.name || last?.name || "profile"}.md`;
    link.click();
    URL.revokeObjectURL(link.href);
  };
  const save = () => {
    if (checked.state !== "ok" || action.busy) return;
    void action.run(async () => { onSaved(await api<ProfileDetail>("/api/profiles", { body: { text } })); }, "Saving");
  };
  const back = async () => {
    if (edited && await confirm({ title: "Leave without saving", body: "Your changes to this profile are lost.", confirm: "Leave", danger: true }) === null) return;
    onBack();
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if ((e.metaKey || e.ctrlKey) && e.key === "s") { e.preventDefault(); save(); }
  };

  const title = !from ? "New profile" : from.source === "user" ? `Edit ${from.title}` : `Customise ${from.title}`;
  const shown = result ?? last;
  return (
    <>
      <BackLink onBack={() => void back()} />
      <PageHeader title={title}>
        {from && from.source === "builtin"
          ? "This is the built-in profile's file. Change it and save: your copy is used instead of the original until you delete it."
          : "A profile is one Markdown file: YAML frontmatter that says what the role is and may do, then the instructions the agent follows in this role."}
      </PageHeader>
      <div className="grid items-start gap-5 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="grid content-start gap-3">
          <div className={cx("pane overflow-hidden rounded-2xl border bg-surface transition-colors duration-150 ease-out focus-within:border-accent-text",
            checked.state === "bad" ? "border-danger/50" : "border-line-strong")}>
            <div className="flex h-10 items-center gap-3 border-b border-line bg-raised/60 px-4">
              <span className="font-mono text-xs text-fg2">{(shown?.name || from?.name || "profile")}.md</span>
              {edited && <span className="text-xs text-muted">edited</span>}
              <span className="ml-auto"><CheckState checked={checked} /></span>
            </div>
            <textarea className="block min-h-[560px] w-full resize-y bg-transparent px-4 py-3 font-mono text-[12.5px] leading-5 outline-none placeholder:text-muted"
              spellCheck={false} aria-label="Profile file" value={text} onKeyDown={onKey} autoFocus
              onChange={(e) => { setText(e.target.value); action.clear(); }} placeholder="---&#10;name: my-role&#10;…" />
          </div>
          {checked.state === "bad" && <Warnings tone="danger" items={[checked.error]} />}
          {result && result.missing_skills.length > 0 && (
            <Warnings items={[`${result.missing_skills.length === 1 ? "This runbook is" : "These runbooks are"} not installed, so the agent cannot load ${result.missing_skills.length === 1 ? "it" : "them"}: ${result.missing_skills.join(", ")}. Check the names under Skills.`]} />
          )}
          {notes.map((note) => <p key={note} className="text-sm text-fg2">{note}</p>)}
          <div className="flex flex-wrap items-center justify-end gap-2">
            <Note state={action.state}>{action.text}</Note>
            <input ref={file} type="file" accept=".md,.markdown,.txt,text/markdown,text/plain" hidden onChange={(e) => { void load(e.target.files?.[0]); e.target.value = ""; }} />
            <Button onClick={() => file.current?.click()}><FileUp size={15} strokeWidth={1.5} aria-hidden />Load a file</Button>
            <Button onClick={download} disabled={!text.trim()}><Download size={15} strokeWidth={1.5} aria-hidden />Download</Button>
            <Button onClick={() => void back()}>Cancel</Button>
            <Button variant="primary" onClick={save} disabled={checked.state !== "ok"} busy={action.busy}>Save profile</Button>
          </div>
        </div>

        <aside className="grid content-start gap-4">
          <div className="grid gap-2">
            <p className="text-xs font-medium uppercase tracking-wide text-muted">Preview</p>
            {shown ? (
              <div className={cx("pane grid gap-3 rounded-2xl border border-line bg-surface p-4 transition-opacity duration-200", !result && "opacity-55")}>
                <div className="flex items-start gap-3">
                  <ProfileTile icon={shown.icon} />
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-[15px] font-medium leading-6">{shown.title}</p>
                    <p className="truncate font-mono text-[11.5px] text-muted">{shown.name}</p>
                  </div>
                </div>
                <p className="text-sm leading-[21px] text-fg2">{shown.description}</p>
                <Facts profile={shown} missing={shown.missing_skills} />
                {shown.starters.length > 0 && (
                  <div className="grid gap-1.5">
                    <p className="text-xs text-muted">First questions offered</p>
                    {shown.starters.map((s) => (
                      <p key={s} className="flex items-start gap-2 rounded-lg border border-line bg-page/40 px-2.5 py-1.5 text-[12.5px] leading-[18px] text-fg2">
                        <ProfileIcon icon={shown.icon} size={12} className="mt-[3px] shrink-0 text-accent-text" />{s}
                      </p>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              <div className="rounded-2xl border border-dashed border-line-strong px-4 py-8 text-center text-sm text-muted">
                {checked.state === "checking" ? "Reading the profile" : "The card appears here once the file is valid"}
              </div>
            )}
          </div>
          <div className="grid gap-3 text-sm text-fg2">
            <p className="font-medium text-fg">The frontmatter</p>
            <dl className="grid grid-cols-[96px_minmax(0,1fr)] gap-x-3 gap-y-1.5 text-[13px]">
              {([
                ["name", "Lowercase letters, digits and dashes. Saving a built-in's name overrides it"],
                ["title", "What the chat shows, such as RCA Investigator"],
                ["description", "One sentence on what the role does and delivers"],
                ["icon", "search, activity, siren, package, shield, gauge, …"],
                ["read_only", "true: KernelAgent refuses every change and host request"],
                ["skills", "Runbooks loaded first, by name"],
                ["deny_tools", "Tools taken away, with * patterns for MCP ones"],
                ["starters", "Up to six first questions"],
              ] as const).map(([key, text]) => (
                <div key={key} className="contents"><dt className="font-mono text-[12px] text-accent-text">{key}</dt><dd className="min-w-0">{text}</dd></div>
              ))}
            </dl>
            <p>Below it, the instructions: who the agent is in this role, what it delivers and how it works.</p>
          </div>
          <div className="grid gap-1.5 text-sm text-fg2">
            <p className="font-medium text-fg">From a terminal</p>
            <Cmd>kernelagent profiles add ./my-role.md</Cmd>
          </div>
        </aside>
      </div>
    </>
  );
}

export function Profiles() {
  const { data, error, reload } = useLoad<Data>("/api/profiles");
  const { loadProfiles, loadStatus, toast } = useStore();
  const [view, setView] = useState<View>({ mode: "list" });
  const [filter, setFilter] = useState<Filter>("all");
  const starting = useAction();
  const changed = () => { void reload(); void loadProfiles().catch(() => {}); void loadStatus().catch(() => {}); };

  const create = () => void starting.run(async () => {
    const { text } = await api<{ text: string }>("/api/profiles/template?name=my-role");
    setView({ mode: "write", text });
  }, "Opening the template");

  if (view.mode === "write") {
    return <Writer key={view.from?.name ?? "new"} initial={view.text} from={view.from} onBack={() => setView({ mode: "list" })}
      onSaved={(saved) => { changed(); setView({ mode: "list" }); toast(`${saved.title} was saved. Pick it under "Act as" when you start a chat`); }} />;
  }
  if (!data) return <Pending error={error} />;

  const count = (source: ProfileSummary["source"]) => data.profiles.filter((p) => p.source === source).length;
  const shown = data.profiles.filter((p) => filter === "all" || p.source === filter);
  const broken = Object.entries(data.errors);
  return (
    <>
      <PageHeader title="Role profiles" actions={<Button variant="primary" busy={starting.busy} onClick={create}><Plus size={16} strokeWidth={1.5} aria-hidden />New profile</Button>}>
        Give the agent a job for a whole chat or scheduled task: an RCA investigator, a cluster doctor, your own. A profile brings its instructions, the runbooks it loads first, and limits that KernelAgent enforces, whatever the model says.
      </PageHeader>
      {starting.state === "bad" && <Note state="bad">{starting.text}</Note>}
      <div className="grid gap-3 sm:grid-cols-3">
        {([
          [BookOpen, "Runbooks first", "The skills it names are loaded before the agent does anything"],
          [ShieldOff, "Enforced limits", "A read-only role cannot propose a change, even if the model tries"],
          [MessageSquarePlus, "One click to start", "Pick it under “Act as” in a new chat, or for a scheduled task"],
        ] as const).map(([Icon, head, text]) => (
          <div key={head} className="flex items-start gap-3 rounded-xl border border-dashed border-line px-3.5 py-3">
            <Icon size={16} strokeWidth={1.75} className="mt-0.5 shrink-0 text-accent-text" aria-hidden />
            <span className="grid gap-0.5"><span className="text-sm font-medium">{head}</span><span className="text-xs leading-[18px] text-muted">{text}</span></span>
          </div>
        ))}
      </div>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Segmented label="Which profiles to show" value={filter} onChange={setFilter} options={[
          { value: "all", label: `All ${data.profiles.length}` }, { value: "builtin", label: `Built in ${count("builtin")}` }, { value: "user", label: `Yours ${count("user")}` },
        ]} />
      </div>
      {broken.length > 0 && <Warnings items={broken.map(([file, why]) => `${file} was not loaded: ${why}`)} />}
      {shown.length === 0 ? (
        filter === "user"
          ? <Empty title="You have no profile of your own yet">Customise a built-in one, or start from the template with New profile.</Empty>
          : <Empty title="No profile yet">Start from the template with New profile.</Empty>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
          {shown.map((p) => (
            <ProfileCard key={`${p.source}:${p.name}`} profile={p} onDeleted={changed}
              onEdit={(detail) => setView({ mode: "write", text: detail.text, from: detail })} />
          ))}
        </div>
      )}
    </>
  );
}
