import { useEffect, useState, type FormEvent } from "react";
import { Button, Card, Disclosure, Field, Note, PageHeader, Status, useAction } from "../../components/ui";
import { api, type Installation as Data, type Org, type Role } from "../../lib/api";
import { listOf, plural } from "../../lib/format";
import { useStore } from "../../lib/store";
import { ROLES } from "./Members";
import { Pending, Rows, SectionTitle, useLoad } from "./shared";

/* ── the organisation: its name and how long data is kept ────────────────── */

export function Organisation() {
  const { data, error } = useLoad<Org>("/api/org");
  const loadUser = useStore((s) => s.loadUser);
  const [f, setF] = useState({ name: "", tool_output_days: "30", chat_days: "0", audit_days: "365" });
  const action = useAction();
  useEffect(() => {
    if (data) setF({ name: data.name, tool_output_days: String(data.retention.tool_output_days), chat_days: String(data.retention.chat_days), audit_days: String(data.retention.audit_days) });
  }, [data]);
  if (!data) return <Pending error={error} />;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void action.run(async () => {
      await api<Org>("/api/org", { method: "PUT", body: { name: f.name, tool_output_days: Number(f.tool_output_days), chat_days: Number(f.chat_days), audit_days: Number(f.audit_days) } });
      void loadUser().catch(() => {});
      return "Saved";
    });
  };
  const days = (key: "tool_output_days" | "chat_days" | "audit_days", label: string, hint: string) => (
    <Field label={label} hint={hint}>
      <input className="control" type="number" required min={0} max={3650} value={f[key]} onChange={(e) => setF({ ...f, [key]: e.target.value })} />
    </Field>
  );
  return (
    <>
      <PageHeader title="Organisation">Hosts, chats, plans and members belong to one organisation, and no other can see them.</PageHeader>
      <Card>
        <form className="grid gap-5" onSubmit={submit}>
          <Field label="Name" className="max-w-md"><input className="control" required maxLength={80} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <div className="grid gap-3">
            <SectionTitle>How long data is kept</SectionTitle>
            <p className="text-sm text-fg2">In days. 0 keeps it for good. Plans, incident records and notes are kept until somebody deletes them.</p>
            <div className="grid gap-4 sm:grid-cols-3">
              {days("tool_output_days", "Command output", "What commands and connectors returned. The answers stay")}
              {days("chat_days", "Chats", "Counted from the last message")}
              {days("audit_days", "Audit log", "Older entries are removed in order, so the rest stays verifiable")}
            </div>
          </div>
          <div className="flex items-center justify-end gap-2">
            <Note state={action.state}>{action.text}</Note>
            <Button variant="primary" type="submit" busy={action.busy}>Save</Button>
          </div>
        </form>
      </Card>
    </>
  );
}

/* ── the installation: for whoever runs the engine ───────────────────────── */

function Mail({ data, onChange }: { data: Data; onChange: (next: Data) => void }) {
  const { confirm, user } = useStore();
  const [f, setF] = useState({ host: data.mail.host ?? "", port: String(data.mail.port ?? 587), security: data.mail.security ?? "starttls", user: data.mail.user ?? "", sender: data.mail.from ?? "", password: "" });
  const [to, setTo] = useState(user?.email.includes("@") ? user.email : "");
  const set = (patch: Partial<typeof f>) => setF((old) => ({ ...old, ...patch }));
  const action = useAction(), test = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void action.run(async () => {
      onChange(await api<Data>("/api/platform/mail", { method: "PUT", body: { ...f, port: Number(f.port) || 587, password: f.password || (data.mail.has_password ? null : "") } }));
      set({ password: "" });
      return "Saved. Send a test message to see whether it works";
    });
  };
  const remove = async () => {
    const yes = await confirm({ title: "Remove the mail server", body: "The engine sends no more mail: no confirmations, no password links and no reports by email.", confirm: "Remove", danger: true });
    if (yes !== null) await action.run(async () => { onChange(await api<Data>("/api/platform/mail", { method: "DELETE" })); setF({ host: "", port: "587", security: "starttls", user: "", sender: "", password: "" }); });
  };
  return (
    <Card className="grid gap-4">
      <SectionTitle aside={<Status value={data.mail.host ? "ok" : "skipped"} label={data.mail.host ? "Set up" : "Not set up"} />}>Mail server</SectionTitle>
      <p className="text-sm text-fg2">Sends confirmations of new addresses, invitations, password links and reports. Without it, links are shown to an administrator to pass on.</p>
      <form className="grid gap-4" onSubmit={submit} autoComplete="off">
        <div className="grid gap-4 sm:grid-cols-[2fr_0.8fr_1.2fr]">
          <Field label="Server"><input className="control font-mono" required maxLength={253} value={f.host} placeholder="smtp.example.com" onChange={(e) => set({ host: e.target.value })} /></Field>
          <Field label="Port"><input className="control font-mono" type="number" required min={1} max={65535} value={f.port} onChange={(e) => set({ port: e.target.value })} /></Field>
          <Field label="Encryption">
            <select className="control" value={f.security} onChange={(e) => set({ security: e.target.value, port: ({ starttls: "587", tls: "465", none: "25" } as Record<string, string>)[e.target.value] ?? f.port })}>
              <option value="starttls">STARTTLS</option><option value="tls">TLS</option><option value="none">None</option>
            </select>
          </Field>
        </div>
        <div className="grid gap-4 sm:grid-cols-3">
          <Field label="Sender address"><input className="control" required maxLength={254} value={f.sender} placeholder="syspilot@example.com" onChange={(e) => set({ sender: e.target.value })} /></Field>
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
        <form className="flex flex-wrap items-end gap-3 border-t border-line pt-4" onSubmit={(e) => { e.preventDefault(); void test.run(async () => { await api("/api/platform/mail/test", { body: { to } }); return `The server accepted a message to ${to}`; }, "Sending"); }}>
          <Field label="Send a test message to" className="min-w-[220px] flex-1"><input className="control" type="email" required value={to} onChange={(e) => setTo(e.target.value)} /></Field>
          <Button type="submit" busy={test.busy}>Send</Button>
          <div className="w-full empty:hidden"><Note state={test.state}>{test.text}</Note></div>
        </form>
      )}
    </Card>
  );
}

function GoogleSettings({ data, onChange }: { data: Data; onChange: (next: Data) => void }) {
  const [f, setF] = useState({ client_id: data.google.client_id, allowed: data.google.allowed.join(", "), role: data.google.role });
  const action = useAction();
  const fixed = data.google_fixed;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void action.run(async () => {
      onChange(await api<Data>("/api/platform/google", { method: "PUT", body: { client_id: f.client_id.trim(), allowed: listOf(f.allowed), role: f.role } }));
      return f.client_id.trim() ? "Saved. Reload the sign-in page to see the button" : "Google sign-in is off";
    });
  };
  const origin = location.origin;
  const usable = origin.startsWith("https://") || /^http:\/\/localhost(:|$)/.test(origin);
  return (
    <Card className="grid gap-4">
      <SectionTitle aside={<Status value={data.google.client_id ? "ok" : "skipped"} label={data.google.client_id ? "On" : "Off"} />}>Sign in with Google</SectionTitle>
      <Disclosure defaultOpen={!data.google.client_id} summary="How to get a client ID">
        <ol className="grid list-decimal gap-1 pl-5 text-sm text-fg2">
          <li>In the Google Cloud console, open APIs &amp; Services, then Credentials</li>
          <li>Create an OAuth client ID of type Web application</li>
          <li>Under Authorised JavaScript origins, add <span className="font-mono text-fg">{origin}</span></li>
          <li>Paste the client ID below. The client secret is not needed</li>
        </ol>
        {!usable && <p className="mt-2 text-sm text-warn">Google accepts only https addresses with a domain name, and http://localhost. The address you use now, {origin}, will be refused.</p>}
      </Disclosure>
      <form className="grid gap-4" onSubmit={submit} autoComplete="off">
        <Field label="Client ID" hint={fixed ? "Set with ENGINE_GOOGLE_CLIENT_ID in .env" : "Leave empty to switch Google sign-in off"}>
          <input className="control font-mono" maxLength={200} disabled={fixed} value={f.client_id} placeholder="….apps.googleusercontent.com" onChange={(e) => setF({ ...f, client_id: e.target.value })} />
        </Field>
        <div className="grid gap-4 sm:grid-cols-[2fr_1fr]">
          <Field label="Who gets an account by signing in" hint="Addresses or whole domains such as @example.com. Everybody else needs an account or an invitation first">
            <input className="control" disabled={fixed} value={f.allowed} placeholder="@example.com" onChange={(e) => setF({ ...f, allowed: e.target.value })} />
          </Field>
          <Field label="With the role">
            <select className="control" disabled={fixed} value={f.role} onChange={(e) => setF({ ...f, role: e.target.value as Role })}>
              {(["viewer", "operator", "admin"] as Role[]).map((role) => <option key={role} value={role}>{ROLES[role].label}</option>)}
            </select>
          </Field>
        </div>
        {!fixed && (
          <div className="flex flex-wrap items-center justify-end gap-2">
            <Note state={action.state}>{action.text}</Note>
            <Button variant="primary" type="submit" busy={action.busy}>Save Google sign-in</Button>
          </div>
        )}
      </form>
    </Card>
  );
}

function Site({ data, onChange }: { data: Data; onChange: (next: Data) => void }) {
  const [url, setUrl] = useState(data.public_url);
  const action = useAction();
  return (
    <Card>
      <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); void action.run(async () => { onChange(await api<Data>("/api/platform/site", { method: "PUT", body: { public_url: url.trim().replace(/\/+$/, "") } })); return "Saved"; }); }}>
        <SectionTitle aside={<Status value={data.tls || data.public_url.startsWith("https://") ? "ok" : "pending"} label={data.tls || data.public_url.startsWith("https://") ? "https" : "Not encrypted"} />}>Address</SectionTitle>
        <Field label="Address of this engine" hint={data.public_url_fixed ? "Set with ENGINE_PUBLIC_URL in .env" : "What others open in their browser. Links in mails and Teams messages lead here"}>
          <input className="control font-mono" type="url" maxLength={300} disabled={data.public_url_fixed} value={url} placeholder={location.origin} onChange={(e) => setUrl(e.target.value)} />
        </Field>
        {!(data.tls || location.protocol === "https:") && (
          <p className="text-sm text-warn">Over plain http, passwords and sessions can be read on the network. Set ENGINE_TLS_CERT and ENGINE_TLS_KEY in .env, or put a reverse proxy with a certificate in front.</p>
        )}
        {!data.public_url_fixed && (
          <div className="flex flex-wrap items-center justify-end gap-2">
            <Note state={action.state}>{action.text}</Note>
            {url !== location.origin && <Button onClick={() => setUrl(location.origin)}>Use this page's address</Button>}
            <Button variant="primary" type="submit" busy={action.busy}>Save address</Button>
          </div>
        )}
      </form>
    </Card>
  );
}

function Orgs({ data, onChange }: { data: Data; onChange: (next: Data) => void }) {
  const confirm = useStore((s) => s.confirm);
  const action = useAction();
  const others = data.orgs.filter((org) => !org.own);
  if (!others.length && !data.open_signup) return null;
  const remove = async (org: Data["orgs"][number]) => {
    const yes = await confirm({ title: `Remove ${org.name}`, body: `${plural(org.members, "account")} and everything this organisation stored are deleted for good.`, confirm: "Remove organisation", danger: true });
    if (yes !== null) await action.run(async () => onChange(await api<Data>(`/api/platform/orgs/${org.id}`, { method: "DELETE" })));
  };
  return (
    <div className="grid gap-3">
      <SectionTitle>Other organisations</SectionTitle>
      <p className="text-sm text-fg2">{data.open_signup ? "Registration is open (ENGINE_OPEN_SIGNUP): anybody with a mail address can register an organisation." : "Registration is closed, so no new ones are added."} A new one can connect to public addresses only.</p>
      {others.length > 0 && (
        <Rows>
          {others.map((org) => (
            <div key={org.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
              <div className="min-w-0 flex-1 basis-52">
                <p className="truncate text-sm font-medium">{org.name}</p>
                <p className="text-xs text-muted">{plural(org.members, "account")} · since {new Date(org.created_at * 1000).toLocaleDateString()} · {org.private_network ? "may connect to private addresses" : "public addresses only"}</p>
              </div>
              <Button size="sm" onClick={() => void action.run(async () => onChange(await api<Data>(`/api/platform/orgs/${org.id}`, { method: "PATCH", body: { private_network: !org.private_network } })))}>
                {org.private_network ? "Public addresses only" : "Allow private addresses"}
              </Button>
              <Button size="sm" variant="danger" onClick={() => void remove(org)}>Remove</Button>
            </div>
          ))}
        </Rows>
      )}
      <Note state={action.state}>{action.text}</Note>
    </div>
  );
}

export function Installation() {
  const { data, error, setData } = useLoad<Data>("/api/platform");
  if (!data) return <Pending error={error} />;
  return (
    <>
      <PageHeader title="Sign-in and mail">Settings of the whole installation. Only people who run it see this page.</PageHeader>
      <Site data={data} onChange={setData} />
      <Mail data={data} onChange={setData} />
      <GoogleSettings data={data} onChange={setData} />
      <Orgs data={data} onChange={setData} />
    </>
  );
}
