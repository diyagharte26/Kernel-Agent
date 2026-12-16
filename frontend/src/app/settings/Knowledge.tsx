import { useEffect, useState, type FormEvent } from "react";
import { Button, Card, Disclosure, Empty, Note, PageHeader, Status, useAction } from "../../components/ui";
import { api, type Incident, type KbHit, type KbStatus, type Memory } from "../../lib/api";
import { plural } from "../../lib/format";
import { useStore } from "../../lib/store";
import { Pending, Rows, SectionTitle, td, th, useLoad } from "./shared";

const day = (ts: number) => new Date(ts * 1000).toLocaleDateString();

/* ── incident memory ─────────────────────────────────────────────────────── */

function IncidentRow({ incident, onForget }: { incident: Incident; onForget: () => void }) {
  const confirm = useStore((s) => s.confirm);
  const parts: [string, string | null][] = [
    ["Symptom", incident.symptom], ["Cause", incident.cause], ["Resolution", incident.resolution], ["Lesson", incident.lesson],
    ["Plan", incident.approval_id], ["Recorded by", incident.source],
  ];
  const forget = async () => {
    const yes = await confirm({ title: "Forget this incident", body: `The agent will no longer recall "${incident.title}".`, confirm: "Forget", danger: true });
    if (yes !== null) { await api(`/api/incidents/${incident.id}`, { method: "DELETE" }); onForget(); }
  };
  return (
    <div className="p-4">
      <Disclosure summary={
        <span className="grid gap-1">
          <span className="text-[14.5px] font-medium text-fg">{incident.title}</span>
          <span className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
            <Status value={incident.outcome} />
            <span>{day(incident.created_at)}</span>
            <span className="font-mono">{incident.hosts.join(", ") || "no host"}</span>
            <span>{incident.kind}</span>
            {incident.tags.length > 0 && <span>{incident.tags.map((t) => `#${t}`).join(" ")}</span>}
          </span>
        </span>
      }>
        <dl className="mt-1 grid gap-x-6 gap-y-2 pl-[22px] text-sm sm:grid-cols-[110px_minmax(0,1fr)]">
          {parts.filter(([, text]) => text).map(([label, text]) => (
            <div key={label} className="contents"><dt className="text-muted">{label}</dt><dd className="min-w-0 break-words whitespace-pre-wrap text-fg2">{text}</dd></div>
          ))}
        </dl>
        <div className="mt-3 flex justify-end"><Button size="sm" variant="danger" onClick={() => void forget()}>Forget</Button></div>
      </Disclosure>
    </div>
  );
}

export function Incidents() {
  const [query, setQuery] = useState("");
  const [asked, setAsked] = useState("");
  const { data, error, reload } = useLoad<{ incidents: Incident[]; total: number; auto_learn: boolean }>(`/api/incidents?q=${encodeURIComponent(asked)}`);
  const loadStatus = useStore((s) => s.loadStatus);
  const submit = (e: FormEvent) => { e.preventDefault(); setAsked(query.trim()); };
  return (
    <>
      <PageHeader title="Incident memory">
        Every remediation outcome is recorded by the engine itself. {data && !data.auto_learn
          ? "The background review is switched off (ENGINE_AUTO_LEARN)."
          : "A background review then adds the cause and the lesson, and may save a skill."} When a new problem resembles a past one, the agent is shown the record.
      </PageHeader>
      <form onSubmit={submit} className="flex gap-2">
        <input type="search" className="control" placeholder="A host, a service, an error message" aria-label="Search incidents" value={query} onChange={(e) => setQuery(e.target.value)} />
        <Button type="submit">Search</Button>
      </form>
      {!data ? <Pending error={error} /> : data.incidents.length === 0 ? (
        <Empty title={asked ? "No incident matches" : "Nothing remembered yet"}>{!asked && "The first remediation or recorded investigation appears here."}</Empty>
      ) : (
        <>
          <p className="text-xs text-muted tabular-nums">{asked ? `${data.incidents.length} of ${plural(data.total, "incident")}` : plural(data.total, "incident")}</p>
          <Rows>{data.incidents.map((i) => <IncidentRow key={i.id} incident={i} onForget={() => { void reload(); void loadStatus().catch(() => {}); }} />)}</Rows>
        </>
      )}
    </>
  );
}

/* ── notes: what the agent keeps in mind ─────────────────────────────────── */

function NoteBox({ title, about, stored, limit, path, editable }: { title: string; about: string; stored: string; limit: number; path: string; editable: boolean }) {
  const [text, setText] = useState(stored);
  const action = useAction();
  useEffect(() => setText(stored), [stored]);
  const over = text.length > limit;
  return (
    <Card className="grid gap-3">
      <SectionTitle>{title}</SectionTitle>
      <p className="text-sm text-fg2">{about}</p>
      <textarea className="control min-h-[200px] font-mono text-[12.5px] leading-5" spellCheck={false} aria-label={title} readOnly={!editable}
        placeholder="Nothing noted yet" value={text} onChange={(e) => { setText(e.target.value); action.clear(); }} />
      <div className="flex flex-wrap items-center justify-end gap-3">
        <Note state={action.state}>{action.text}</Note>
        <span className={over ? "text-xs text-danger tabular-nums" : "text-xs text-muted tabular-nums"}>{text.length.toLocaleString()} of {limit.toLocaleString()} characters</span>
        {editable && <Button variant="primary" busy={action.busy} disabled={over || text === stored} onClick={() => void action.run(async () => { await api(path, { method: "PUT", body: { text } }); return "Saved. New chats use it"; })}>Save</Button>}
      </div>
    </Card>
  );
}

export function Notes() {
  const { data, error } = useLoad<Memory>("/api/memory");
  if (!data) return <Pending error={error} />;
  return (
    <>
      <PageHeader title="Notes">
        Short facts the agent keeps in mind in every chat. It adds to them itself, replaces what is outdated, and has to stay within the limit. A chat that is already open keeps the notes it started with.
      </PageHeader>
      <NoteBox title="About the environment" path="/api/memory" editable stored={data.text} limit={data.limit}
        about="Facts about your fleet, such as SIDs or the cluster layout." />
      <NoteBox title="About you" path="/api/memory/personal" editable stored={data.personal} limit={data.personal_limit}
        about="How you like to work, such as how you like reports." />
    </>
  );
}

/* ── documentation index ─────────────────────────────────────────────────── */

export function Kb() {
  const { data, error } = useLoad<KbStatus>("/api/kb/status");
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<KbHit[] | null>(null);
  const action = useAction();
  const search = (e: FormEvent) => {
    e.preventDefault();
    if (query.trim()) void action.run(async () => setHits(await api<KbHit[]>(`/api/kb/search?q=${encodeURIComponent(query)}`)), "Searching");
  };
  if (!data) return <Pending error={error} />;
  return (
    <>
      <PageHeader title="Documentation">
        {data.chunks.toLocaleString()} sections of official SUSE documentation are indexed on this machine. The agent searches them and cites the page it used. Rebuild the index with <span className="font-mono text-[13px]">kernelagent ingest</span>
      </PageHeader>
      <form onSubmit={search} className="flex gap-2">
        <input type="search" className="control" placeholder="register former primary as secondary" aria-label="Search the documentation" value={query} onChange={(e) => setQuery(e.target.value)} />
        <Button type="submit" busy={action.busy}>Search</Button>
      </form>
      {action.state === "bad" && <Note state="bad">{action.text}</Note>}
      {hits && (hits.length === 0 ? <Empty title="No matching section" /> : (
        <Rows>
          {hits.map((hit, i) => (
            <div key={i} className="grid gap-1 p-4">
              <a href={hit.url} target="_blank" rel="noopener noreferrer" className="text-sm font-medium text-accent-text underline-offset-4 hover:underline">{hit.doc_title} › {hit.section}</a>
              <p className="text-sm text-fg2">{hit.snippet}</p>
            </div>
          ))}
        </Rows>
      ))}
      <SectionTitle>Indexed documents</SectionTitle>
      <div className="pane overflow-x-auto rounded-2xl border border-line bg-surface">
        <table className="w-full min-w-[560px] border-collapse">
          <thead><tr className="border-b border-line"><th className={th}>Product</th><th className={th}>Document</th><th className={`${th} text-right`}>Sections</th><th className={th}>Indexed</th></tr></thead>
          <tbody className="[&>tr+tr]:border-t [&>tr+tr]:border-line">
            {data.sources.map((source) => (
              <tr key={source.key}>
                <td className={`${td} whitespace-nowrap text-fg2`}>{source.product}</td>
                <td className={td}>
                  <a href={source.url} target="_blank" rel="noopener noreferrer" className="underline-offset-4 hover:underline">{source.title || source.key}</a>
                  {source.status !== "ok" && <p className="text-xs text-danger">{source.status}</p>}
                </td>
                <td className={`${td} text-right font-mono text-[12.5px] tabular-nums`}>{source.chunks.toLocaleString()}</td>
                <td className={`${td} whitespace-nowrap text-muted`}>{source.fetched_at ? day(source.fetched_at) : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
