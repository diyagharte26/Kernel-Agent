import { useEffect, useState, type FormEvent } from "react";
import { Button, Card, CopyAct, Empty, Field, Note, PageHeader, Status, useAction } from "../../components/ui";
import { api, type AuditRow, type EngineSettings } from "../../lib/api";
import { words } from "../../lib/format";
import { useStore } from "../../lib/store";
import { Pending, SectionTitle, td, th, useLoad } from "./shared";

/* ── general: this KernelAgent, how long data is kept, and the mail server ── */

function Install({ data }: { data: EngineSettings }) {
  const rows: [string, string][] = [["Version", data.version], ["Data folder", data.data_dir], ["Address", data.base_url || location.origin]];
  return (
    <Card className="grid gap-3">
      <SectionTitle>This KernelAgent</SectionTitle>
      <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[140px_minmax(0,1fr)]">
        {rows.map(([label, value]) => (
          <div key={label} className="contents">
            <dt className="text-muted">{label}</dt>
            <dd className="flex min-w-0 items-center gap-1 font-mono text-[13px] text-fg2"><span className="min-w-0 break-all">{value}</span>{label !== "Version" && <CopyAct text={value} label={`Copy the ${label.toLowerCase()}`} />}</dd>
          </div>
        ))}
      </dl>
      <p className="text-sm text-fg2">Everything you connect, every chat and the audit log are kept in the data folder, with credentials encrypted.</p>
    </Card>
  );
}

function Retention({ data, onChange }: { data: EngineSettings; onChange: (next: EngineSettings) => void }) {
  const [f, setF] = useState({ tool_output_days: "30", chat_days: "0", audit_days: "365" });
  const action = useAction();
  useEffect(() => {
    const r = data.retention;
    setF({ tool_output_days: String(r.tool_output_days), chat_days: String(r.chat_days), audit_days: String(r.audit_days) });
  }, [data.retention]);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void action.run(async () => {
      onChange(await api<EngineSettings>("/api/settings/retention", { method: "PUT", body: { tool_output_days: Number(f.tool_output_days), chat_days: Number(f.chat_days), audit_days: Number(f.audit_days) } }));
      return "Saved";
    });
  };
  const days = (key: keyof typeof f, label: string, hint: string) => (
    <Field label={label} hint={hint}>
      <input className="control" type="number" required min={0} max={3650} value={f[key]} onChange={(e) => { setF({ ...f, [key]: e.target.value }); action.clear(); }} />
    </Field>
  );
  return (
    <Card>
      <form className="grid gap-4" onSubmit={submit}>
        <SectionTitle>How long data is kept</SectionTitle>
        <p className="text-sm text-fg2">In days. 0 keeps it for good. Plans, incident records, reports and notes are kept until you delete them.</p>
        <div className="grid gap-4 sm:grid-cols-3">
          {days("tool_output_days", "Command output", "What commands and connectors returned. The answers stay")}
          {days("chat_days", "Chats", "Counted from the last message")}
          {days("audit_days", "Audit log", "Older entries are removed in order, so the rest stays verifiable")}
        </div>
        <div className="flex items-center justify-end gap-2">
          <Note state={action.state}>{action.text}</Note>
          <Button variant="primary" type="submit" busy={action.busy}>Save</Button>
        </div>
      </form>
    </Card>
  );
}

const PORTS: Record<string, string> = { starttls: "587", tls: "465", none: "25" };

function Mail({ data, onChange }: { data: EngineSettings; onChange: (next: EngineSettings) => void }) {
  const confirm = useStore((s) => s.confirm);
  const blank = { host: "", port: "587", security: "starttls", user: "", sender: "", password: "" };
  const [f, setF] = useState({ host: data.mail.host ?? "", port: String(data.mail.port ?? 587), security: data.mail.security ?? "starttls", user: data.mail.user ?? "", sender: data.mail.from ?? "", password: "" });
  const [to, setTo] = useState("");
  const set = (patch: Partial<typeof f>) => setF((old) => ({ ...old, ...patch }));
  const action = useAction(), test = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void action.run(async () => {
      onChange(await api<EngineSettings>("/api/settings/mail", { method: "PUT", body: { ...f, port: Number(f.port) || 587, password: f.password || (data.mail.has_password ? null : "") } }));
      set({ password: "" });
      return "Saved. Send a test message to see whether it works";
    });
  };
  const remove = async () => {
    const yes = await confirm({ title: "Remove the mail server", body: "KernelAgent sends no more mail: no reports of scheduled tasks and no notices about waiting plans by email.", confirm: "Remove", danger: true });
    if (yes !== null) await action.run(async () => { onChange(await api<EngineSettings>("/api/settings/mail", { method: "DELETE" })); setF(blank); });
  };
  return (
    <Card className="grid gap-4">
      <SectionTitle aside={<Status value={data.mail.host ? "ok" : "skipped"} label={data.mail.host ? "Set up" : "Not set up"} />}>Mail server</SectionTitle>
      <p className="text-sm text-fg2">Sends the reports of scheduled tasks and notices about plans that wait for approval to the email channels under Notifications.</p>
      <form className="grid gap-4" onSubmit={submit} autoComplete="off">
        <div className="grid gap-4 sm:grid-cols-[2fr_0.8fr_1.2fr]">
          <Field label="Server"><input className="control font-mono" required maxLength={253} value={f.host} placeholder="smtp.example.com" onChange={(e) => set({ host: e.target.value })} /></Field>
          <Field label="Port"><input className="control font-mono" type="number" required min={1} max={65535} value={f.port} onChange={(e) => set({ port: e.target.value })} /></Field>
          <Field label="Encryption">
            <select className="control" value={f.security} onChange={(e) => set({ security: e.target.value, port: PORTS[e.target.value] ?? f.port })}>
              <option value="starttls">STARTTLS</option><option value="tls">TLS</option><option value="none">None</option>
            </select>
          </Field>
        </div>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Sender address"><input className="control" required maxLength={254} value={f.sender} placeholder="kernelagent@example.com" onChange={(e) => set({ sender: e.target.value })} /></Field>
          <Field label="User"><input className="control" maxLength={254} value={f.user} onChange={(e) => set({ user: e.target.value })} /></Field>
          <Field label="Password" hint={data.mail.has_password ? "Stored. Leave empty to keep it" : "Stored encrypted"}>
            <input className="control" type="password" autoComplete="new-password" maxLength={500} value={f.password} onChange={(e) => set({ password: e.target.value })} />
          </Field>
        </div>
        <div className="flex flex-wrap items-center justify-end gap-2">
          <Note state={action.state}>{action.text}</Note>
          {data.mail.host && <Button variant="danger" onClick={() => void remove()}>Remove</Button>}
          <Button variant="primary" type="submit" busy={action.busy}>Save mail server</Button>
        </div>
      </form>
      {data.mail.host && (
        <form className="flex flex-wrap items-end gap-3 border-t border-line pt-4" onSubmit={(e) => { e.preventDefault(); void test.run(async () => { await api<{ sent: boolean }>("/api/settings/mail/test", { body: { to } }); return `The server accepted a message to ${to}`; }, "Sending"); }}>
          <Field label="Send a test message to" className="min-w-[220px] flex-1"><input className="control" type="email" required value={to} placeholder="you@example.com" onChange={(e) => setTo(e.target.value)} /></Field>
          <Button type="submit" busy={test.busy}>Send</Button>
          <div className="w-full empty:hidden"><Note state={test.state}>{test.text}</Note></div>
        </form>
      )}
    </Card>
  );
}

export function General() {
  const { data, error, setData } = useLoad<EngineSettings>("/api/settings");
  if (!data) return <Pending error={error} />;
  return (
    <>
      <PageHeader title="General">How long KernelAgent keeps what it records, and the mail server it sends reports with.</PageHeader>
      <Install data={data} />
      <Retention data={data} onChange={setData} />
      <Mail data={data} onChange={setData} />
    </>
  );
}

/* ── audit log ───────────────────────────────────────────────────────────── */

/* A value of an audit entry in words: a list, or what something was changed from and to. */
function show(value: unknown): string {
  if (Array.isArray(value)) return value.map(show).join(", ") || "none";
  if (value && typeof value === "object") {
    const entry = value as Record<string, unknown>;
    if ("from" in entry && "to" in entry) return `${show(entry.from)} → ${show(entry.to)}`;
    return Object.entries(entry).map(([key, inner]) => `${words(key)} ${show(inner)}`).join(", ");
  }
  return value === true ? "yes" : value === false ? "no" : String(value ?? "none");
}

function auditDetail(row: AuditRow): { mono: boolean; text: string } {
  const d = row.detail || {};
  if (typeof d.command === "string") return { mono: true, text: `${([] as unknown[]).concat(d.hosts ?? []).join(", ")} $ ${d.command}` };
  const text = Object.entries(d).map(([key, value]) => `${words(key)}: ${show(value)}`).join(" · ");
  return { mono: false, text };
}

export function Audit() {
  const [limit, setLimit] = useState(200);
  const { data, error } = useLoad<AuditRow[]>(`/api/audit?limit=${limit}`);
  const [query, setQuery] = useState("");
  const check = useAction();
  if (!data) return <Pending error={error} />;
  const wanted = query.trim().toLowerCase();
  const rows = data.filter((row) => !wanted || `${row.actor} ${row.ip ?? ""} ${row.action} ${auditDetail(row).text}`.toLowerCase().includes(wanted));
  const verify = () => void check.run(async () => {
    const result = await api<{ ok: boolean; entries: number; broken_at: number | null }>("/api/audit/verify");
    if (!result.ok) throw new Error(`Entry ${result.broken_at} does not fit the one before it: the log was changed outside KernelAgent`);
    return `${result.entries.toLocaleString()} entries checked, none changed or missing`;
  }, "Checking");
  return (
    <>
      <PageHeader title="Audit log" actions={<Button busy={check.busy} onClick={verify}>Verify the log</Button>}>
        Changes of settings, every command the agent ran and every decision on a plan, newest first. Each entry is chained to the one before it, so a change made behind the engine's back shows up.
      </PageHeader>
      <Note state={check.state}>{check.text}</Note>
      <input type="search" className="control" placeholder="Filter by person, action, host or command" aria-label="Filter the audit log" value={query} onChange={(e) => setQuery(e.target.value)} />
      {rows.length === 0 ? <Empty title={wanted ? "No entry matches" : "Nothing recorded yet"} /> : (
        <div className="pane overflow-x-auto rounded-2xl border border-line bg-surface">
          <table className="w-full min-w-[560px] table-fixed border-collapse">
            <thead><tr className="border-b border-line"><th className={`${th} w-[120px]`}>When</th><th className={`${th} w-[190px]`}>Who</th><th className={th}>What</th></tr></thead>
            <tbody className="[&>tr+tr]:border-t [&>tr+tr]:border-line">
              {rows.map((row, i) => {
                const detail = auditDetail(row);
                return (
                  <tr key={row.id ?? i}>
                    <td className={`${td} text-xs text-muted tabular-nums`}>{new Date(row.ts * 1000).toLocaleString()}</td>
                    <td className={`${td} break-words`}>{row.actor}{row.ip && <span className="block font-mono text-[11.5px] text-muted">{row.ip}</span>}</td>
                    <td className={`${td} [overflow-wrap:anywhere]`}>
                      <span className="font-mono text-[12.5px]">{row.action}</span>
                      {detail.text && <span className={`mt-0.5 block text-fg2 ${detail.mono ? "font-mono text-[12.5px]" : "text-[13px]"}`}>{detail.text}</span>}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {data.length >= limit && limit < 1000 && <div className="flex justify-center"><Button onClick={() => setLimit(1000)}>Show up to 1,000 entries</Button></div>}
    </>
  );
}
