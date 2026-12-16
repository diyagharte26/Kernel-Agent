import { useState, type FormEvent } from "react";
import { Button, Card, Field, Note, PageHeader, useAction } from "../../components/ui";
import { api, type Me } from "../../lib/api";
import { useStore } from "../../lib/store";
import { ownZone, zones } from "../../lib/when";
import { ThemePicker } from "../ThemePicker";
import { SectionTitle } from "./shared";

/* ── you: your name, your time zone and how KernelAgent looks ────────────── */

function About({ me }: { me: Me }) {
  const setMe = useStore((s) => s.setMe);
  const [name, setName] = useState(me.name);
  const [timezone, setTimezone] = useState(me.preferences.timezone || ownZone());
  const action = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void action.run(async () => { setMe(await api<Me>("/api/me", { method: "PATCH", body: { name, timezone } })); return "Saved"; });
  };
  return (
    <Card>
      <form className="grid gap-4" onSubmit={submit}>
        <SectionTitle>About you</SectionTitle>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="Name" hint="Recorded with every plan you decide on">
            <input className="control" maxLength={60} autoComplete="name" value={name} placeholder="operator" onChange={(e) => { setName(e.target.value); action.clear(); }} />
          </Field>
          <Field label="Time zone" hint="Filled in when you schedule a task">
            <select className="control" value={timezone} onChange={(e) => { setTimezone(e.target.value); action.clear(); }}>
              {zones(timezone).map((z) => <option key={z}>{z}</option>)}
            </select>
          </Field>
        </div>
        <div className="flex items-center justify-end gap-2">
          <Note state={action.state}>{action.text}</Note>
          <Button type="submit" busy={action.busy}>Save</Button>
        </div>
      </form>
    </Card>
  );
}

export function Appearance() {
  const { me, forget, confirm } = useStore();
  const disconnect = async () => {
    const yes = await confirm({ title: "Forget the token in this browser", confirm: "Forget",
      body: "This browser asks for the token again next time. Work that is running on KernelAgent goes on." });
    if (yes !== null) forget();
  };
  return (
    <>
      <PageHeader title="You and appearance">Saved with KernelAgent on this machine, so it is the same in every browser you open it in.</PageHeader>
      {me && <About key={me.name} me={me} />}
      <Card className="grid gap-4">
        <SectionTitle>Theme</SectionTitle>
        <ThemePicker />
      </Card>
      <Card className="flex flex-wrap items-center justify-between gap-3">
        <div className="min-w-0 flex-1 basis-64">
          <SectionTitle>This browser</SectionTitle>
          <p className="mt-1 text-sm text-fg2">It is connected with the local token of KernelAgent. Forget it here to use another token.</p>
        </div>
        <Button onClick={() => void disconnect()}>Forget the token</Button>
      </Card>
    </>
  );
}
