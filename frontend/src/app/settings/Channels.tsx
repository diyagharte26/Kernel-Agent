import { useState, type FormEvent } from "react";
import { Button, Card, Check2, Empty, Field, Note, PageHeader, Segmented, Status, useAction } from "../../components/ui";
import { api, type Channel } from "../../lib/api";
import { listOf } from "../../lib/format";
import { useStore } from "../../lib/store";
import { Pending, Rows, SectionTitle, useLoad } from "./shared";

/* Where reports of scheduled tasks and notices about waiting plans go: mail addresses and Teams channels. */

function ChannelForm({ channel, mail, onSaved, onCancel }: { channel?: Channel; mail: boolean; onSaved: () => void; onCancel?: () => void }) {
  const [f, setF] = useState({ name: channel?.name ?? "", kind: channel?.kind ?? (mail ? "email" as const : "teams" as const), to: (channel?.to ?? []).join(", "), webhook: "", on_approval: channel?.on_approval ?? false });
  const set = (patch: Partial<typeof f>) => setF((old) => ({ ...old, ...patch }));
  const action = useAction();
  const open = useStore((s) => s.open);
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void action.run(async () => {
      const body = { name: f.name, kind: f.kind, to: f.kind === "email" ? listOf(f.to.replace(/;/g, ",")) : [], webhook: f.webhook.trim() || null, on_approval: f.on_approval };
      await (channel ? api(`/api/channels/${channel.id}`, { method: "PUT", body }) : api("/api/channels", { body }));
      onSaved();
    }, "Saving");
  };
  return (
    <form onSubmit={submit} className="grid gap-4" autoComplete="off">
      {!channel && <div><Segmented label="Kind of channel" value={f.kind} onChange={(kind) => set({ kind })} options={[{ value: "email", label: "Email" }, { value: "teams", label: "Microsoft Teams" }]} /></div>}
      <div className="grid gap-4 sm:grid-cols-[1fr_2fr]">
        <Field label="Name" hint="How you pick it for a task"><input className="control" required maxLength={60} value={f.name} placeholder={f.kind === "email" ? "Basis on call" : "Ops channel"} onChange={(e) => set({ name: e.target.value })} /></Field>
        {f.kind === "email" ? (
          <Field label="Addresses" hint="Up to 20, separated by commas">
            <input className="control" required value={f.to} placeholder="basis-team@example.com" onChange={(e) => set({ to: e.target.value })} />
          </Field>
        ) : (
          <Field label="Webhook address" hint={channel?.has_webhook ? "Stored. Leave empty to keep it" : "Stored encrypted. Whoever has this address can post to the channel"}>
            <input className="control font-mono" type="password" autoComplete="off" required={!channel?.has_webhook} maxLength={2000} value={f.webhook} placeholder="https://…logic.azure.com/…" onChange={(e) => set({ webhook: e.target.value })} />
          </Field>
        )}
      </div>
      {f.kind === "teams" && !channel && (
        <p className="text-sm text-muted">In Teams, open the channel's menu, choose Workflows, then "Post to a channel when a webhook request is received", and copy the address it shows at the end.</p>
      )}
      {f.kind === "email" && !mail && (
        <p className="text-sm text-warn">There is no mail server yet, so nothing can be sent to this channel. <button type="button" className="underline underline-offset-4" onClick={() => open({ name: "settings", tab: "general" })}>Set one up under General</button>.</p>
      )}
      <Check2 checked={f.on_approval} onChange={(on_approval) => set({ on_approval })}>Also tell this channel when a plan waits for approval</Check2>
      <div className="flex flex-wrap items-center justify-end gap-2">
        <Note state={action.state}>{action.text}</Note>
        {onCancel && <Button onClick={onCancel}>Cancel</Button>}
        <Button variant="primary" type="submit" busy={action.busy}>Save channel</Button>
      </div>
    </form>
  );
}

function ChannelRow({ channel, mail, onChange }: { channel: Channel; mail: boolean; onChange: () => void }) {
  const confirm = useStore((s) => s.confirm);
  const [editing, setEditing] = useState(false);
  const action = useAction();
  if (editing) return <div className="p-4"><ChannelForm channel={channel} mail={mail} onSaved={() => { setEditing(false); onChange(); }} onCancel={() => setEditing(false)} /></div>;
  const remove = async () => {
    const yes = await confirm({ title: `Remove ${channel.name}`, body: "Scheduled tasks no longer report to it.", confirm: "Remove", danger: true });
    if (yes !== null) await action.run(async () => { await api(`/api/channels/${channel.id}`, { method: "DELETE" }); onChange(); });
  };
  return (
    <div className="grid gap-2 p-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <div className="min-w-0 flex-1 basis-52">
          <p className="flex flex-wrap items-center gap-2.5 font-medium">{channel.name}{channel.on_approval && <Status value="user" label="Waiting plans" />}</p>
          <p className="mt-0.5 truncate text-xs text-muted">{channel.kind === "email" ? `Email · ${channel.to.join(", ")}` : "Microsoft Teams"}</p>
        </div>
        <div className="flex gap-1.5">
          <Button size="sm" busy={action.busy} onClick={() => void action.run(async () => {
            const test = await api<{ ok: boolean; error: string }>(`/api/channels/${channel.id}/test`, { method: "POST" });
            if (!test.ok) throw new Error(test.error || "The message was not accepted");
            return "A test message was sent";
          }, "Sending")}>Test</Button>
          <Button size="sm" onClick={() => setEditing(true)}>Edit</Button>
          <Button size="sm" variant="danger" onClick={() => void remove()}>Remove</Button>
        </div>
      </div>
      <Note state={action.state}>{action.text}</Note>
    </div>
  );
}

export function Channels() {
  const { data, error, reload } = useLoad<{ channels: Channel[]; mail: boolean }>("/api/channels");
  const [adding, setAdding] = useState(false);
  if (!data) return <Pending error={error} />;
  const none = data.channels.length === 0;
  return (
    <>
      <PageHeader title="Notifications" actions={!adding && <Button variant="primary" onClick={() => setAdding(true)}>Add a channel</Button>}>
        Where reports of scheduled tasks go, and who hears about a plan that waits for approval. A message never approves anything: it links back here.
      </PageHeader>
      {adding && (
        <Card>
          <SectionTitle>Add a channel</SectionTitle>
          <div className="mt-4"><ChannelForm mail={data.mail} onSaved={() => { setAdding(false); void reload(); }} onCancel={() => setAdding(false)} /></div>
        </Card>
      )}
      {!none && <Rows>{data.channels.map((c) => <ChannelRow key={c.id} channel={c} mail={data.mail} onChange={() => void reload()} />)}</Rows>}
      {none && !adding && <Empty title="No channel yet">Add an email address or a Teams channel, then choose it in a scheduled task.</Empty>}
    </>
  );
}
