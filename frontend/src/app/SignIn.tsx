import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Button, Field, Note, useAction } from "../components/ui";
import { api, type ApiError, type AuthConfig, type Role, type SignedIn } from "../lib/api";
import { useStore, type MailLink } from "../lib/store";
import { GoogleButton } from "./Google";

/* Signing in: with a password or Google, with the engine token, by registering where the engine allows it, by
   setting up the first account, and the steps that start from a mailed link. Accounts are otherwise created by
   invitation. */

type View = "signin" | "first" | "register" | "forgot" | "token";

function Frame({ title, lead, children }: { title: string; lead: ReactNode; children?: ReactNode }) {
  return (
    <div className="grid gap-6">
      <div>
        <h1 className="text-[28px] font-semibold leading-[1.15] tracking-[-0.02em]">{title}</h1>
        <p className="mt-2 text-[15px] leading-6 break-words text-fg2">{lead}</p>
      </div>
      {children}
    </div>
  );
}

function Or() {
  return (
    <div className="flex items-center gap-3 text-xs text-muted" role="separator">
      <span className="h-px flex-1 bg-line" />or<span className="h-px flex-1 bg-line" />
    </div>
  );
}

const TextLink = ({ onClick, children }: { onClick: () => void; children: ReactNode }) => (
  <button type="button" className="text-accent-text underline-offset-4 hover:underline" onClick={onClick}>{children}</button>
);

function Password({ label = "Password", value, onChange, min, autoFocus }: { label?: string; value: string; onChange: (value: string) => void; min?: number; autoFocus?: boolean }) {
  return (
    <Field label={label} hint={min ? `At least ${min} characters. A sentence works well` : undefined}>
      <input className="control" type="password" required maxLength={200} minLength={min} autoFocus={autoFocus}
        autoComplete={min ? "new-password" : "current-password"} value={value} onChange={(e) => onChange(e.target.value)} />
    </Field>
  );
}

const ROLE_TEXT: Record<Role, string> = { viewer: "a viewer", operator: "an operator", admin: "an administrator", owner: "an owner" };

/* The steps behind a mailed link. Nothing happens until the person presses the button, so that a mail scanner that
   opens links does not use it up. */
function FromLink({ link, config, onSignedIn }: { link: MailLink; config: AuthConfig; onSignedIn: (session: SignedIn) => Promise<void> }) {
  const { set, boot } = useStore();
  const [f, setF] = useState({ name: "", password: "" });
  const [invited, setInvited] = useState<{ email: string; role: Role; organisation: string } | null>(null);
  const [failed, setFailed] = useState("");
  const [done, setDone] = useState("");
  const action = useAction();
  const leave = () => { set({ link: null }); void boot(); };

  useEffect(() => {
    if (link.kind !== "invite") return;
    void api<{ email: string; role: Role; organisation: string }>("/api/auth/invitation", { anonymous: true, body: { token: link.secret } })
      .then(setInvited).catch((err) => setFailed((err as Error).message));
  }, [link]);

  const back = <div><Button onClick={leave}>Go to sign-in</Button></div>;
  if (failed) return <Frame title="This link does not work" lead={failed}>{back}</Frame>;
  if (done) return <Frame title="Done" lead={done}><div><Button variant="primary" onClick={leave}>Continue</Button></div></Frame>;

  if (link.kind === "reset") {
    const submit = (e: FormEvent) => {
      e.preventDefault();
      void action.run(async () => {
        const saved = await api<{ email: string }>("/api/auth/reset", { anonymous: true, body: { token: link.secret, password: f.password } });
        setDone(`The password of ${saved.email} was changed, and every session of the account was ended. Sign in with the new password.`);
      }, "Saving");
    };
    return (
      <Frame title="Choose a new password" lead="It replaces the old one, and every browser that was signed in is signed out.">
        <form onSubmit={submit} className="grid gap-4">
          <Password label="New password" min={config.min_password} autoFocus value={f.password} onChange={(password) => setF({ ...f, password })} />
          <div className="flex items-center justify-end gap-2">
            <Note state={action.state}>{action.text}</Note>
            <Button variant="primary" type="submit" busy={action.busy}>Save password</Button>
          </div>
        </form>
        {action.state === "bad" && back}
      </Frame>
    );
  }

  if (link.kind === "invite") {
    if (!invited) return null;
    const submit = (e: FormEvent) => {
      e.preventDefault();
      void action.run(async () => {
        const session = await api<SignedIn>("/api/auth/accept", { anonymous: true, body: { token: link.secret, name: f.name, password: f.password } });
        set({ link: null });
        await onSignedIn(session);
      }, "Creating your account");
    };
    return (
      <Frame title={`Join ${invited.organisation}`} lead={<>You are invited as {ROLE_TEXT[invited.role]}. Your account is <span className="text-fg">{invited.email}</span>.</>}>
        <form onSubmit={submit} className="grid gap-4">
          <input type="text" hidden readOnly autoComplete="username" value={invited.email} />
          <Field label="Your name" hint="Recorded with every plan you decide on">
            <input className="control" maxLength={60} autoComplete="name" autoFocus value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
          </Field>
          <Password min={config.min_password} value={f.password} onChange={(password) => setF({ ...f, password })} />
          <div className="flex items-center justify-end gap-2">
            <Note state={action.state}>{action.text}</Note>
            <Button variant="primary" type="submit" busy={action.busy}>Create account</Button>
          </div>
        </form>
        {config.google_client_id && (
          <>
            <Or />
            <div className="grid gap-2">
              <GoogleButton clientId={config.google_client_id} text="continue_with" onCredential={(credential) => void action.run(async () => {
                const session = await api<SignedIn>("/api/auth/google", { anonymous: true, body: { credential } });
                set({ link: null });
                await onSignedIn(session);
              }, "Signing in with Google")} />
              <p className="text-xs text-muted">Choose the Google account for {invited.email}</p>
            </div>
          </>
        )}
      </Frame>
    );
  }

  const confirm = () => void action.run(async () => {
    const { email } = await api<{ email: string }>("/api/auth/verify", { anonymous: true, body: { purpose: link.kind, token: link.secret } });
    setDone(link.kind === "email" ? `The address of your account is now ${email}.` : `${email} is confirmed. You can sign in now.`);
  }, "Confirming");
  return (
    <Frame title="Confirm your email address" lead={link.kind === "email" ? "Your account uses this address from then on." : "This shows that the address you registered with is yours."}>
      <div className="flex items-center gap-3">
        <Button variant="primary" busy={action.busy} onClick={confirm}>Confirm</Button>
        <Note state={action.state}>{action.text}</Note>
      </div>
      {action.state === "bad" && back}
    </Frame>
  );
}

export function SignIn({ onDone }: { onDone: () => void }) {
  const { connect, signIn, proof, dropProof, link } = useStore();
  const [config, setConfig] = useState<AuthConfig | null>(null);
  const [offline, setOffline] = useState("");
  const [view, setView] = useState<View>("signin");
  const [sent, setSent] = useState<{ title: string; lead: string } | null>(null);
  const [unverified, setUnverified] = useState(false);
  const [f, setF] = useState({ email: "", password: "", name: "", organisation: "", token: proof, operator: useStore.getState().operator });
  const set = (patch: Partial<typeof f>) => setF((old) => ({ ...old, ...patch }));
  const action = useAction();

  const load = () => {
    setOffline("");
    void api<AuthConfig>("/api/auth/config", { anonymous: true })
      .then((loaded) => { setConfig(loaded); if (!loaded.has_users) setView("first"); })
      .catch((err) => setOffline((err as Error).message));
  };
  useEffect(load, []);
  if (offline) return <Frame title="No connection" lead={offline}><div><Button onClick={load}>Try again</Button></div></Frame>;
  if (!config) return null;

  const finish = async (session: SignedIn) => { await signIn(session); onDone(); };
  if (link) return <FromLink link={link} config={config} onSignedIn={finish} />;
  const go = (next: View) => { setView(next); setUnverified(false); setSent(null); action.clear(); };
  if (sent) return <Frame title={sent.title} lead={sent.lead}><div><Button onClick={() => go("signin")}>Back to sign-in</Button></div></Frame>;

  const engineToken = (view === "first" ? f.token : "").trim();
  const withGoogle = (credential: string) => void action.run(async () => {
    await finish(await api<SignedIn>("/api/auth/google", { anonymous: true, body: { credential, engine_token: engineToken } }));
  }, "Signing in with Google");
  const resend = () => void action.run(async () => {
    await api("/api/auth/verify/resend", { anonymous: true, body: { email: f.email, password: f.password } });
    setUnverified(false);
    return "Sent. Open the link in the mail, then sign in";
  }, "Sending");

  const submit = (e: FormEvent) => {
    e.preventDefault();
    setUnverified(false);
    void action.run(async () => {
      if (view === "token") { await connect(f.token, f.operator); onDone(); }
      else if (view === "first") {
        try {
          await finish(await api<SignedIn>("/api/auth/signup", { anonymous: true, body: { email: f.email, name: f.name, password: f.password, engine_token: engineToken } }));
        } catch (err) {
          if (proof && (err as ApiError).status === 403) { dropProof(); set({ token: "" }); }     // not this engine's token: ask for it
          throw err;
        }
      } else if (view === "register") {
        await api("/api/auth/register", { anonymous: true, body: { email: f.email, name: f.name, password: f.password, organisation: f.organisation } });
        set({ password: "" });
        setSent({ title: "Check your mail", lead: `A mail is on its way to ${f.email}. Open the link in it within 24 hours to confirm the address, then sign in.` });
      } else if (view === "forgot") {
        const { sent: mailed } = await api<{ sent: boolean }>("/api/auth/forgot", { anonymous: true, body: { email: f.email } });
        setSent(mailed
          ? { title: "Check your mail", lead: `If there is an account for ${f.email}, a link to choose a new password is on its way. It works for 30 minutes.` }
          : { title: "Ask an administrator", lead: "This engine cannot send mail. Somebody who manages members can create a link for you under Settings, Members. Whoever has the engine token can do so too." });
      } else {
        try {
          await finish(await api<SignedIn>("/api/auth/login", { anonymous: true, body: { email: f.email, password: f.password } }));
        } catch (err) {
          if ((err as ApiError).code === "unverified") setUnverified(true);
          throw err;
        }
      }
    }, { signin: "Signing in", token: "Signing in", first: "Creating the account", register: "Registering", forgot: "Sending" }[view]);
  };

  const google = !!config.google_client_id && (view === "signin" || view === "register" || view === "first");
  const creating = view === "first" || view === "register";
  const heading: Record<View, [string, string]> = {
    signin: ["Sign in to SysPilot", google ? "With your email or user name and password, or your Google account." : "With your email or user name and password."],
    first: ["Create the first account", "This engine has no accounts yet. Yours will own it, and can invite the others."],
    register: ["Create an account", "For you and your own organisation. To join an existing one, ask there for an invitation."],
    forgot: ["Reset your password", "You get a link with which you choose a new one."],
    token: ["Sign in with the engine token", "The key of this installation, as the command line uses it. It is kept for this browser tab only, and the name you type is what is recorded."],
  };
  return (
    <Frame title={heading[view][0]} lead={heading[view][1]}>
      <form onSubmit={submit} className="grid gap-4" autoComplete={view === "token" ? "off" : "on"}>
        {creating && (
          <Field label="Your name" hint="Recorded with every plan you decide on">
            <input className="control" maxLength={60} autoComplete="name" autoFocus value={f.name} onChange={(e) => set({ name: e.target.value })} />
          </Field>
        )}
        {view === "register" && (
          <Field label="Organisation">
            <input className="control" required maxLength={80} autoComplete="organization" value={f.organisation} onChange={(e) => set({ organisation: e.target.value })} />
          </Field>
        )}
        {view !== "token" && (
          <Field label={view === "register" ? "Email" : "Email or user name"}>
            <input className="control" type={view === "register" ? "email" : "text"} required minLength={3} maxLength={254} autoComplete="username" autoCapitalize="none" spellCheck={false}
              autoFocus={!creating} value={f.email} onChange={(e) => set({ email: e.target.value })} />
          </Field>
        )}
        {(view === "signin" || creating) && (
          <Password min={creating ? config.min_password : undefined} value={f.password} onChange={(password) => set({ password })} />
        )}
        {(view === "token" || (view === "first" && !proof)) && (
          <Field label="Engine token" hint={<>In <code>data/api_token</code> on the engine's machine. <code>./syspilot open</code> there opens this page with it filled in</>}>
            <input className="control font-mono" type="password" required maxLength={200} autoComplete="off" autoFocus={view === "token"} value={f.token} onChange={(e) => set({ token: e.target.value })} />
          </Field>
        )}
        {view === "token" && (
          <Field label="Your name" hint="Recorded with every plan you decide on">
            <input className="control" maxLength={60} value={f.operator} placeholder="operator" onChange={(e) => set({ operator: e.target.value })} />
          </Field>
        )}
        <div className="flex flex-wrap items-center justify-end gap-2">
          <Note state={action.state}>{action.text}</Note>
          {unverified && <Button onClick={resend}>Send the link again</Button>}
          <Button variant="primary" type="submit" busy={action.busy}>{{ signin: "Sign in", token: "Sign in", first: "Create account", register: "Create account", forgot: "Send the link" }[view]}</Button>
        </div>
      </form>
      {google && (
        <>
          <Or />
          <GoogleButton clientId={config.google_client_id} text={creating ? "signup_with" : "signin_with"} onCredential={withGoogle} />
        </>
      )}
      <div className="grid gap-1.5 text-sm text-muted">
        {view === "signin" ? (
          <>
            <p><TextLink onClick={() => go("forgot")}>Forgot your password?</TextLink></p>
            <p>No account yet? {config.open_signup ? <TextLink onClick={() => go("register")}>Create one</TextLink> : "Ask an administrator for an invitation."}</p>
            <p><TextLink onClick={() => go("token")}>Use the engine token</TextLink></p>
          </>
        ) : view === "first" ? <p>Or <TextLink onClick={() => go("token")}>sign in with the engine token</TextLink> without an account</p>
          : <p><TextLink onClick={() => go(config.has_users ? "signin" : "first")}>{config.has_users ? "Back to sign-in" : "Create the first account instead"}</TextLink></p>}
      </div>
    </Frame>
  );
}
