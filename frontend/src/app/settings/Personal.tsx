import { useEffect, useState, type FormEvent } from "react";
import { Button, Card, Field, Note, PageHeader, useAction } from "../../components/ui";
import { api, type AuthConfig, type SignedInBrowser, type User } from "../../lib/api";
import { ago, browserName, plural } from "../../lib/format";
import { useStore } from "../../lib/store";
import { ownZone, zones } from "../../lib/when";
import { GoogleButton } from "../Google";
import { ThemePicker } from "../ThemePicker";
import { Pending, Rows, SectionTitle, useLoad } from "./shared";

/* ── appearance ──────────────────────────────────────────────────────────── */

export function Appearance() {
  const user = useStore((s) => s.user);
  return (
    <>
      <PageHeader title="Appearance">{user ? "Saved with your account, so it is the same wherever you sign in." : "Saved in this browser."}</PageHeader>
      <Card><ThemePicker /></Card>
    </>
  );
}

/* ── security: the account of whoever is signed in ───────────────────────── */

function Profile({ user }: { user: User }) {
  const { setUser } = useStore();
  const [name, setName] = useState(user.name);
  const [timezone, setTimezone] = useState(user.preferences.timezone || ownZone());
  const action = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void action.run(async () => { setUser(await api<User>("/api/auth/me", { method: "PATCH", body: { name, timezone } })); return "Saved"; });
  };
  return (
    <Card>
      <form className="grid gap-4" onSubmit={submit}>
        <SectionTitle>Profile</SectionTitle>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name" hint="Recorded with every plan you decide on">
            <input className="control" maxLength={60} autoComplete="name" value={name} onChange={(e) => setName(e.target.value)} />
          </Field>
          <Field label="Time zone" hint="Filled in when you schedule a task">
            <select className="control" value={timezone} onChange={(e) => setTimezone(e.target.value)}>
              {zones(timezone).map((z) => <option key={z}>{z}</option>)}
            </select>
          </Field>
        </div>
        <div className="flex items-center justify-end gap-2">
          <Note state={action.state}>{action.text}</Note>
          <Button type="submit" busy={action.busy}>Save profile</Button>
        </div>
      </form>
    </Card>
  );
}

function Password({ user, min }: { user: User; min: number }) {
  const loadUser = useStore((s) => s.loadUser);
  const [f, setF] = useState({ current: "", new: "" });
  const action = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void action.run(async () => {
      await api("/api/auth/password", { body: f });
      setF({ current: "", new: "" });
      void loadUser();
      return "Password saved. Other browsers were signed out";
    });
  };
  return (
    <Card>
      <form className="grid gap-4" onSubmit={submit}>
        <SectionTitle>Password</SectionTitle>
        <input type="text" hidden readOnly autoComplete="username" value={user.email} />
        <div className="grid gap-4 sm:grid-cols-2">
          {user.has_password && (
            <Field label="Current password">
              <input className="control" type="password" required autoComplete="current-password" maxLength={200} value={f.current} onChange={(e) => setF({ ...f, current: e.target.value })} />
            </Field>
          )}
          <Field label={user.has_password ? "New password" : "Set a password"} hint={`At least ${min} characters`}>
            <input className="control" type="password" required minLength={min} maxLength={200} autoComplete="new-password" value={f.new} onChange={(e) => setF({ ...f, new: e.target.value })} />
          </Field>
        </div>
        <div className="flex items-center justify-end gap-2">
          <Note state={action.state}>{action.text}</Note>
          <Button type="submit" busy={action.busy}>Save password</Button>
        </div>
      </form>
    </Card>
  );
}

function Email({ user, mail }: { user: User; mail: boolean }) {
  const [f, setF] = useState({ email: "", password: "" });
  const action = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void action.run(async () => {
      await api("/api/auth/email", { body: f });
      const to = f.email;
      setF({ email: "", password: "" });
      return `A link was sent to ${to}. The address changes when you open it`;
    }, "Sending the link");
  };
  return (
    <Card>
      <form className="grid gap-4" onSubmit={submit}>
        <SectionTitle>Email address</SectionTitle>
        <p className="text-sm text-fg2">You sign in as <span className="text-fg">{user.email}</span>. {mail ? "A new address is used once you have confirmed it." : "Changing it needs a mail server, which this installation does not have yet."}</p>
        {mail && (
          <>
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="New address">
                <input className="control" type="email" required maxLength={254} autoComplete="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
              </Field>
              {user.has_password && (
                <Field label="Your password">
                  <input className="control" type="password" required maxLength={200} autoComplete="current-password" value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} />
                </Field>
              )}
            </div>
            <div className="flex items-center justify-end gap-2">
              <Note state={action.state}>{action.text}</Note>
              <Button type="submit" busy={action.busy}>Change address</Button>
            </div>
          </>
        )}
      </form>
    </Card>
  );
}

function Google({ user, clientId }: { user: User; clientId: string }) {
  const { setUser } = useStore();
  const action = useAction();
  if (!clientId && !user.google) return null;
  return (
    <Card className="grid gap-3">
      <SectionTitle>Google</SectionTitle>
      {user.google ? (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-fg2">Connected. You can sign in with your Google account.</p>
          <Button busy={action.busy} onClick={() => void action.run(async () => setUser(await api<User>("/api/auth/google/link", { method: "DELETE" })))}>Disconnect</Button>
        </div>
      ) : (
        <>
          <p className="text-sm text-fg2">Connect a Google account to sign in without a password.</p>
          <GoogleButton clientId={clientId} text="continue_with" onCredential={(credential) => void action.run(async () => {
            setUser(await api<User>("/api/auth/google/link", { body: { credential } }));
          })} />
        </>
      )}
      <Note state={action.state}>{action.text}</Note>
    </Card>
  );
}

function Sessions() {
  const { data, error, reload } = useLoad<SignedInBrowser[]>("/api/auth/sessions");
  const { forget, confirm } = useStore();
  const action = useAction();
  if (!data) return <Pending error={error} />;
  const end = (id: string) => void action.run(async () => {
    const { ended } = await api<{ ended: number }>(`/api/auth/sessions/${id}`, { method: "DELETE" });
    await reload();
    return id === "others" ? `${plural(ended, "browser")} signed out` : "Signed out";
  });
  const signOut = async () => {
    const yes = await confirm({ title: "Sign out of this browser", body: "Work that is running on the engine goes on.", confirm: "Sign out" });
    if (yes !== null) forget();
  };
  return (
    <div className="grid gap-3">
      <SectionTitle aside={data.length > 1 && <Button size="sm" busy={action.busy} onClick={() => end("others")}>Sign out everywhere else</Button>}>Where you are signed in</SectionTitle>
      <Rows>
        {data.map((s) => (
          <div key={s.id} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-3">
            <div className="min-w-0 flex-1">
              <p className="truncate text-sm font-medium">{browserName(s.agent)}{s.current && <span className="ml-2 text-xs font-normal text-muted">This browser</span>}</p>
              <p className="truncate text-xs text-muted"><span className="font-mono">{s.ip || "unknown address"}</span> · signed in {ago(s.created_at)} · last used {ago(s.last_seen)}</p>
            </div>
            <Button size="sm" onClick={() => (s.current ? void signOut() : end(s.id))}>Sign out</Button>
          </div>
        ))}
      </Rows>
      <Note state={action.state}>{action.text}</Note>
    </div>
  );
}

function TokenOnly() {
  const { operator, setOperator, forget, toast } = useStore();
  const [name, setName] = useState(operator);
  return (
    <>
      <Card>
        <form className="grid gap-4" onSubmit={(e) => { e.preventDefault(); setOperator(name); toast("Name saved"); }}>
          <SectionTitle>Engine token</SectionTitle>
          <p className="text-sm text-fg2">This tab is signed in with the engine token, which can do everything. For daily work, use an account: create one under Members, or sign out and use an existing one. Scheduled tasks need an account too.</p>
          <Field label="Your name" hint="Recorded with every plan you decide on, marked as given with the engine token">
            <input className="control" maxLength={60} value={name} placeholder="operator" onChange={(e) => setName(e.target.value)} />
          </Field>
          <div className="flex justify-end gap-2">
            <Button onClick={forget}>Sign out</Button>
            <Button type="submit" variant="primary">Save name</Button>
          </div>
        </form>
      </Card>
    </>
  );
}

export function Security() {
  const user = useStore((s) => s.user);
  const [config, setConfig] = useState<AuthConfig | null>(null);
  useEffect(() => { void api<AuthConfig>("/api/auth/config", { anonymous: true }).then(setConfig).catch(() => {}); }, []);
  return (
    <>
      <PageHeader title="Security">{user ? "Your account and the browsers it is signed in on." : "How this tab is signed in."}</PageHeader>
      {user ? (
        <>
          <Profile user={user} />
          <Password user={user} min={config?.min_password ?? 10} />
          {config && <Email user={user} mail={config.mail} />}
          {config && <Google user={user} clientId={config.google_client_id} />}
          <Sessions />
        </>
      ) : <TokenOnly />}
    </>
  );
}
