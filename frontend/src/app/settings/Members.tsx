import { useState, type FormEvent } from "react";
import { Button, Card, CopyButton, Field, Note, PageHeader, Segmented, Status, useAction } from "../../components/ui";
import { api, type AuthConfig, type Member, type Members as Data, type Role } from "../../lib/api";
import { ago } from "../../lib/format";
import { useStore } from "../../lib/store";
import { Pending, Rows, SectionTitle, useLoad } from "./shared";

/* The people of an organisation, what each may do, and invitations. */

export const ROLES: Record<Role, { label: string; text: string }> = {
  viewer: { label: "Viewer", text: "Reads shared chats, plans, incidents and the state of the fleet" },
  operator: { label: "Operator", text: "Also works with the agent, schedules own tasks and decides on plans of low and medium risk" },
  admin: { label: "Administrator", text: "Also decides on high-risk plans and manages hosts, connectors, models, skills, channels and members" },
  owner: { label: "Owner", text: "Also changes the organisation's settings" },
};

function RoleSelect({ value, roles, onChange, disabled, label, ...rest }: { value: Role; roles: Role[]; onChange: (role: Role) => void; disabled?: boolean; label?: string; id?: string; "aria-describedby"?: string }) {
  return (
    <select {...rest} className="control" aria-label={label} disabled={disabled} value={value} onChange={(e) => onChange(e.target.value as Role)}>
      {(roles.includes(value) ? roles : [value, ...roles]).map((role) => <option key={role} value={role}>{ROLES[role].label}</option>)}
    </select>
  );
}

/* A link to hand over when the engine cannot mail it. It is shown once. */
function LinkBox({ text, link }: { text: string; link: string }) {
  return (
    <div className="grid gap-2 rounded-lg border border-line-strong bg-page p-3">
      <p className="text-sm text-fg2">{text}</p>
      <p className="font-mono text-[12.5px] break-all">{link}</p>
      <div className="flex justify-end"><CopyButton text={link} variant="primary">Copy link</CopyButton></div>
    </div>
  );
}

function Add({ roles, config, onDone, onClose }: { roles: Role[]; config: AuthConfig; onDone: () => void; onClose: () => void }) {
  const [way, setWay] = useState<"invite" | "create">("invite");
  const [f, setF] = useState({ name: "", email: "", password: "", role: "operator" as Role });
  const [link, setLink] = useState<{ email: string; link: string } | null>(null);
  const set = (patch: Partial<typeof f>) => setF((old) => ({ ...old, ...patch }));
  const action = useAction();
  const google = !!config.google_client_id;
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void action.run(async () => {
      if (way === "invite") {
        const sent = await api<{ email: string; mailed: boolean; link: string }>("/api/invites", { body: { email: f.email, role: f.role } });
        setLink(sent.mailed ? null : { email: sent.email, link: sent.link });
        set({ email: "" });
        onDone();
        return sent.mailed ? `Invitation sent to ${sent.email}` : "";
      }
      const made = await api<Member>("/api/users", { body: f });
      set({ name: "", email: "", password: "" });
      onDone();
      return `${made.email} can sign in now${config.mail && made.email.includes("@") ? ", after opening the link in the mail they get" : ""}`;
    });
  };
  return (
    <Card className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <SectionTitle>Add somebody</SectionTitle>
        <Segmented label="How to add somebody" value={way} onChange={(next) => { setWay(next); setLink(null); action.clear(); }}
          options={[{ value: "invite", label: "Invite" }, { value: "create", label: "Create account" }]} />
      </div>
      <form onSubmit={submit} className="grid gap-4" autoComplete="off">
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={way === "invite" ? "Email" : "Email or user name"}>
            <input className="control" type={way === "invite" ? "email" : "text"} required minLength={3} maxLength={254} autoCapitalize="none" spellCheck={false} value={f.email} onChange={(e) => set({ email: e.target.value })} />
          </Field>
          <Field label="Role" hint={ROLES[f.role].text}>
            <RoleSelect value={f.role} roles={roles} onChange={(role) => set({ role })} />
          </Field>
        </div>
        {way === "create" && (
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Name"><input className="control" maxLength={60} value={f.name} onChange={(e) => set({ name: e.target.value })} /></Field>
            <Field label="First password" hint={google ? `At least ${config.min_password} characters, or empty if they sign in with Google` : `At least ${config.min_password} characters. They can change it after signing in`}>
              <input className="control" type="password" autoComplete="new-password" required={!google} minLength={f.password || !google ? config.min_password : undefined} maxLength={200}
                value={f.password} onChange={(e) => set({ password: e.target.value })} />
            </Field>
          </div>
        )}
        <p className="text-xs text-muted">{way === "invite"
          ? config.mail ? "They get a link by mail and choose their own password. It works once, for 7 days." : "This installation cannot send mail, so you get a link to pass on. It works once, for 7 days."
          : "For somebody without a mail address, or when you hand over the password yourself."}</p>
        <div className="flex items-center justify-end gap-2">
          <Note state={action.state}>{action.text}</Note>
          <Button onClick={onClose}>Close</Button>
          <Button variant="primary" type="submit" busy={action.busy}>{way === "invite" ? "Invite" : "Create account"}</Button>
        </div>
      </form>
      {link && <LinkBox text={`Pass this link on to ${link.email}. Whoever opens it first gets the account, so use a private channel. It is shown only now.`} link={link.link} />}
    </Card>
  );
}

function MemberRow({ user, me, roles, onChange }: { user: Member; me?: string; roles: Role[]; onChange: () => void }) {
  const { confirm, toast } = useStore();
  const [link, setLink] = useState("");
  const action = useAction();
  const act = (what: () => Promise<string | void>) => void action.run(async () => { const text = await what(); onChange(); return text; });
  const path = `/api/users/${user.id}`;
  const remove = async () => {
    const yes = await confirm({ title: `Remove ${user.email}`, body: "They are signed out everywhere. Their scheduled tasks stop, and their own chats are deleted. Plans and the audit log keep their name.", confirm: "Remove account", danger: true });
    if (yes === null) return;
    const ok = await action.run(async () => { await api(path, { method: "DELETE" }); });
    if (ok) { toast("Account removed"); onChange(); }
  };
  const facts = [user.name && user.email, [user.has_password && "password", user.google && "Google"].filter(Boolean).join(" and ") || "has not signed in yet",
    user.last_login ? `last signed in ${ago(user.last_login)}` : "never signed in"].filter(Boolean).join(" · ");
  return (
    <div className="grid gap-2 px-4 py-3">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1 basis-52">
          <p className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-sm font-medium">
            <span className="truncate">{user.name || user.email}</span>
            {user.id === me && <span className="text-xs font-normal text-muted">You</span>}
            {user.disabled && <Status value="skipped" label="Switched off" />}
            {user.platform_admin && <Status value="user" label="Runs the installation" />}
          </p>
          <p className="truncate text-xs text-muted">{facts}</p>
        </div>
        <div className="w-40">
          <RoleSelect label={`Role of ${user.email}`} value={user.role} roles={roles} disabled={!user.manageable}
            onChange={(role) => act(async () => { await api(path, { method: "PATCH", body: { role } }); return `Now ${ROLES[role].label.toLowerCase()}`; })} />
        </div>
      </div>
      {user.manageable && (
        <div className="flex flex-wrap items-center justify-end gap-1.5">
          <Note state={action.state}>{action.text}</Note>
          <Button size="sm" onClick={() => act(async () => {
            const made = await api<{ mailed: boolean; link: string }>(`${path}/recover`, { method: "POST" });
            setLink(made.link);
            return made.mailed ? `A link to set a new password was sent to ${user.email}` : "";
          })}>Reset password</Button>
          <Button size="sm" onClick={() => act(async () => { await api(`${path}/sessions`, { method: "DELETE" }); return "Signed out everywhere"; })}>Sign out</Button>
          <Button size="sm" onClick={() => act(async () => { await api(path, { method: "PATCH", body: { disabled: !user.disabled } }); })}>{user.disabled ? "Switch on" : "Switch off"}</Button>
          <Button size="sm" variant="danger" onClick={() => void remove()}>Remove</Button>
        </div>
      )}
      {link && <LinkBox text={`Pass this link on to ${user.name || user.email}. It works once, for 30 minutes, and is shown only now.`} link={link} />}
    </div>
  );
}

export function Members() {
  const me = useStore((s) => s.user?.id);
  const { data, error, reload } = useLoad<Data>("/api/users");
  const config = useLoad<AuthConfig>("/api/auth/config");
  const [adding, setAdding] = useState(false);
  if (!data || !config.data) return <Pending error={error || config.error} />;
  const withdraw = async (id: string) => { await api(`/api/invites/${id}`, { method: "DELETE" }).catch(() => {}); void reload(); };
  return (
    <>
      <PageHeader title="Members" actions={!adding && <Button variant="primary" onClick={() => setAdding(true)}>Add somebody</Button>}>
        Who belongs to this organisation, and what each person may do. The agent works with the rights of the person it works for.
      </PageHeader>
      {adding && <Add roles={data.roles} config={config.data} onDone={() => void reload()} onClose={() => setAdding(false)} />}
      <Rows>{data.users.map((user) => <MemberRow key={user.id} user={user} me={me} roles={data.roles} onChange={() => void reload()} />)}</Rows>
      {data.invites.length > 0 && (
        <div className="grid gap-3">
          <SectionTitle>Open invitations</SectionTitle>
          <Rows>
            {data.invites.map((invite) => (
              <div key={invite.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3">
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-medium">{invite.email}</p>
                  <p className="truncate text-xs text-muted">{ROLES[invite.role].label}{invite.by && ` · invited by ${invite.by}`} · until {new Date(invite.expires_at * 1000).toLocaleDateString()}</p>
                </div>
                <Button size="sm" variant="danger" onClick={() => void withdraw(invite.id)}>Withdraw</Button>
              </div>
            ))}
          </Rows>
        </div>
      )}
      <div className="grid gap-3">
        <SectionTitle>Roles</SectionTitle>
        <dl className="grid gap-x-6 gap-y-2 text-sm sm:grid-cols-[130px_minmax(0,1fr)]">
          {Object.entries(ROLES).map(([id, role]) => <div key={id} className="contents"><dt className="font-medium">{role.label}</dt><dd className="text-fg2">{role.text}</dd></div>)}
        </dl>
      </div>
    </>
  );
}
