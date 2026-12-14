import { useState } from "react";
import { Button, Card, Disclosure, Empty, Note, PageHeader, Status, useAction } from "../../components/ui";
import { api, type ConnectionsMeta, type Host, type McpServer, type Provider } from "../../lib/api";
import { plural } from "../../lib/format";
import { useCan, useStore } from "../../lib/store";
import { EngineKey, HostForm, McpForm, ProviderForm, testHost, testProvider } from "../forms";
import { Pending, Rows, SectionTitle, useLoad } from "./shared";

/* ── model providers ─────────────────────────────────────────────────────── */

function ProviderRow({ provider, kinds, onChange }: { provider: Provider; kinds: Record<string, string>; onChange: () => void }) {
  const [editing, setEditing] = useState(false);
  const action = useAction();
  const confirm = useStore((s) => s.confirm);
  if (editing) return <div className="p-4"><ProviderForm kinds={kinds} provider={provider} onSaved={() => { setEditing(false); onChange(); }} onCancel={() => setEditing(false)} /></div>;
  const remove = async () => {
    const yes = await confirm({ title: `Remove ${provider.name}`, body: "The stored API key is deleted with it.", confirm: "Remove", danger: true });
    if (yes !== null) await action.run(async () => { await api(`/api/llm/${provider.id}`, { method: "DELETE" }); onChange(); });
  };
  return (
    <div className="grid gap-2 p-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <div className="min-w-0 flex-1">
          <p className="flex items-center gap-2.5 font-medium">{provider.name}{provider.is_default && <Status value="ok" label="In use" />}{provider.fallback && !provider.is_default && <Status value="user" label="Reserve" />}</p>
          <p className="mt-0.5 truncate font-mono text-xs text-muted">{provider.model} · {provider.base_url || "default endpoint"} · {provider.has_key ? `key ${provider.api_key_hint}` : "no key"}</p>
        </div>
        <div className="flex gap-1.5">
          {!provider.is_default && <Button size="sm" onClick={() => void action.run(async () => { await api(`/api/llm/${provider.id}/default`, { method: "POST" }); onChange(); })}>Use this one</Button>}
          <Button size="sm" onClick={() => void action.run(() => testProvider(provider.id), "Calling the model")}>Test</Button>
          <Button size="sm" onClick={() => setEditing(true)}>Edit</Button>
          <Button size="sm" variant="danger" onClick={() => void remove()}>Remove</Button>
        </div>
      </div>
      <Note state={action.state}>{action.text}</Note>
    </div>
  );
}

export function Model() {
  const { data, error, reload } = useLoad<{ kinds: Record<string, string>; providers: Provider[] }>("/api/llm");
  const loadStatus = useStore((s) => s.loadStatus);
  const [adding, setAdding] = useState(false);
  const changed = () => { void reload(); void loadStatus().catch(() => {}); };
  if (!data) return <Pending error={error} />;
  const none = data.providers.length === 0;
  return (
    <>
      <PageHeader title="Model providers" actions={!none && !adding && <Button variant="primary" onClick={() => setAdding(true)}>Add a provider</Button>}>
        The model the agent thinks with. Output of the commands it runs on your hosts is sent to this endpoint, so choose one you are allowed to send that data to. With a reserve, the agent keeps working when the first one fails.
      </PageHeader>
      {!none && <Rows>{data.providers.map((p) => <ProviderRow key={p.id} provider={p} kinds={data.kinds} onChange={changed} />)}</Rows>}
      {(none || adding) && (
        <Card>
          <SectionTitle>{none ? "Connect your first model" : "Add a provider"}</SectionTitle>
          <div className="mt-4"><ProviderForm kinds={data.kinds} onSaved={() => { setAdding(false); changed(); }} onCancel={none ? undefined : () => setAdding(false)} /></div>
        </Card>
      )}
    </>
  );
}

/* ── hosts ───────────────────────────────────────────────────────────────── */

function HostRow({ host, meta, onChange }: { host: Host; meta: ConnectionsMeta | null; onChange: () => void }) {
  const [editing, setEditing] = useState(false);
  const action = useAction();
  const confirm = useStore((s) => s.confirm);
  const editable = host.source === "ui" && !!meta;
  if (editing && meta) return <div className="p-4"><HostForm meta={meta} host={host} onSaved={() => { setEditing(false); onChange(); }} onCancel={() => setEditing(false)} /></div>;
  const name = encodeURIComponent(host.name);
  const remove = async () => {
    const yes = await confirm({ title: `Remove ${host.name}`, body: "The engine forgets its address and credentials.", confirm: "Remove", danger: true });
    if (yes !== null) await action.run(async () => { await api(`/api/hosts/${name}`, { method: "DELETE" }); onChange(); });
  };
  const method = (meta?.auth_methods[host.auth] || host.auth.replace(/_/g, " ")).split(/[:(]/)[0].trim();
  const extra = [host.description, host.os, host.tags.length ? `tags: ${host.tags.join(", ")}` : ""].filter(Boolean).join(" · ");
  return (
    <div className="grid gap-2 p-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <div className="min-w-0 flex-1">
          <p className="flex items-center gap-2.5 font-mono text-[13.5px] font-medium">{host.name}{host.source !== "ui" && <span className="font-sans text-xs font-normal text-muted">from the inventory file</span>}</p>
          <p className="mt-0.5 truncate text-xs text-muted">
            <span className="font-mono">{host.user}@{host.address}{host.port !== 22 ? `:${host.port}` : ""}</span> · {method}{host.become ? " · sudo" : ""}{extra && ` · ${extra}`}
          </p>
        </div>
        <div className="flex gap-1.5">
          {meta && <Button size="sm" onClick={() => void action.run(() => testHost(host.name), "Connecting")}>Test</Button>}
          {editable && <Button size="sm" onClick={() => setEditing(true)}>Edit</Button>}
          {editable && <Button size="sm" variant="danger" onClick={() => void remove()}>Remove</Button>}
        </div>
      </div>
      <Note state={action.state}>{action.text}</Note>
      {meta && <Disclosure summary={<span className="text-xs">Host key</span>}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="max-w-xl text-xs text-muted">The engine remembers a host's key at the first connection and refuses to connect if it changes. After a reinstall, forget the old key and test again</p>
          <Button size="sm" onClick={() => void action.run(async () => {
            const r = await api<{ forgotten: boolean }>(`/api/hosts/${name}/forget-key`, { method: "POST" });
            return r.forgotten ? "Forgotten. The next connection records the host's current key" : "No key was stored for this host";
          })}>Forget host key</Button>
        </div>
      </Disclosure>}
    </div>
  );
}

/* For people who may look at the fleet but not change its connections. */
function HostList() {
  const { data, error } = useLoad<Host[]>("/api/hosts");
  if (!data) return <Pending error={error} />;
  return (
    <>
      <PageHeader title="Hosts">The machines the agent may log in to. An administrator adds and changes them.</PageHeader>
      {data.length ? <Rows>{data.map((h) => <HostRow key={h.name} host={h} meta={null} onChange={() => {}} />)}</Rows> : <Empty title="No host yet" />}
    </>
  );
}

export const Hosts = () => (useCan("connections") ? <HostEditor /> : <HostList />);

function HostEditor() {
  const hosts = useLoad<Host[]>("/api/hosts");
  const meta = useLoad<ConnectionsMeta>("/api/connections");
  const loadStatus = useStore((s) => s.loadStatus);
  const [adding, setAdding] = useState(false);
  const reloadFile = useAction();
  const changed = () => { void hosts.reload(); void meta.reload(); void loadStatus().catch(() => {}); };
  if (!hosts.data || !meta.data) return <Pending error={hosts.error || meta.error} />;
  const none = hosts.data.length === 0;
  const fromFile = hosts.data.some((h) => h.source !== "ui");
  return (
    <>
      <PageHeader title="Hosts" actions={!none && !adding && <Button variant="primary" onClick={() => setAdding(true)}>Add a host</Button>}>
        The machines the engine may log in to. Credentials are stored encrypted and are never sent to the browser or the model.
      </PageHeader>
      {meta.data.file_error && <p role="alert" className="text-sm text-danger">{meta.data.inventory_file} could not be read: {meta.data.file_error}</p>}
      {!none && <Rows>{hosts.data.map((h) => <HostRow key={h.name} host={h} meta={meta.data!} onChange={changed} />)}</Rows>}
      {(none || adding) && (
        <Card>
          <SectionTitle>{none ? "Add your first host" : "Add a host"}</SectionTitle>
          <div className="mt-4"><HostForm meta={meta.data} onSaved={() => { setAdding(false); changed(); }} onCancel={none ? undefined : () => setAdding(false)} /></div>
        </Card>
      )}
      <Card>
        <Disclosure defaultOpen={none} summary={<span className="text-[15px] font-medium text-fg">Give access with the engine's SSH key</span>}>
          <p className="mb-3 text-sm text-fg2">The recommended way: no password or private key leaves your hands.</p>
          <EngineKey meta={meta.data} />
        </Disclosure>
      </Card>
      {meta.data.inventory_file && <div className="flex flex-wrap items-center justify-between gap-3">
        <p className="text-xs text-muted">
          {fromFile ? `Hosts from the inventory file are defined in ${meta.data.inventory_file} and are changed there` : `Hosts can also be listed in ${meta.data.inventory_file}`}
        </p>
        <div className="flex items-center gap-3">
          <Note state={reloadFile.state}>{reloadFile.text}</Note>
          <Button size="sm" busy={reloadFile.busy} onClick={() => void reloadFile.run(async () => {
            const r = await api<{ hosts: number; mcp_servers: number }>("/api/inventory/reload", { method: "POST" });
            changed();
            return `Loaded ${plural(r.hosts, "host")} and ${plural(r.mcp_servers, "MCP server")}`;
          })}>Reload file</Button>
        </div>
      </div>}
    </>
  );
}

/* ── connectors (MCP servers) ────────────────────────────────────────────── */

const TITLES: Record<string, string> = { trento: "Trento", mlm: "SUSE Multi-Linux Manager", prometheus: "Prometheus", loki: "Loki" };

export function McpRow({ server, onServers }: { server: McpServer; onServers: (servers: McpServer[]) => void }) {
  const [editing, setEditing] = useState(false);
  const action = useAction();
  const confirm = useStore((s) => s.confirm);
  const editable = useCan("connections") && server.source === "ui";
  const missing = server.configured === false;
  if (editing) return <div className="p-4"><McpForm server={server} onSaved={(s) => { setEditing(false); onServers(s); }} onCancel={() => setEditing(false)} /></div>;
  const given = server.tools.filter((t) => t.exposed), withheld = server.tools.filter((t) => !t.exposed);
  const remove = async () => {
    const yes = await confirm({ title: `Remove ${server.name}`, body: "The agent loses this server's tools.", confirm: "Remove", danger: true });
    if (yes !== null) await action.run(async () => onServers(await api<McpServer[]>(`/api/mcp/${encodeURIComponent(server.name)}`, { method: "DELETE" })));
  };
  return (
    <div className="grid gap-2 p-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <div className="min-w-0 flex-1">
          <p className="flex flex-wrap items-center gap-2.5 font-medium">
            {TITLES[server.name] ?? server.name}
            {missing ? <Status value="pending" label="No address yet" /> : !server.enabled ? <Status value="skipped" label="Disabled" /> : server.ok ? <Status value="connected" label="Connected" /> : <Status value="unreachable" label="Unreachable" />}
            {server.source !== "ui" && <span className="text-xs font-normal text-muted">from the inventory file</span>}
          </p>
          {!missing && <p className="mt-0.5 truncate font-mono text-xs text-muted">{server.name in TITLES && `${server.name} · `}{server.url}</p>}
        </div>
        {editable && (
          <div className="flex gap-1.5">
            <Button size="sm" variant={missing ? "primary" : "secondary"} onClick={() => setEditing(true)}>{missing ? "Set the address" : "Edit"}</Button>
            {!server.required && <Button size="sm" variant="danger" onClick={() => void remove()}>Remove</Button>}
          </div>
        )}
      </div>
      {server.description && <p className="text-sm text-fg2">{server.description}</p>}
      {server.error && server.enabled && <p role="alert" className="text-sm text-danger">{server.error}</p>}
      <Note state={action.state}>{action.text}</Note>
      {server.enabled && (
        <Disclosure summary={<span className="text-xs">{plural(given.length, "tool")} given to the agent{withheld.length > 0 && `, ${withheld.length} withheld`}</span>}>
          <div className="grid gap-2 text-xs">
            <p className="font-mono leading-5 text-fg2">{given.map((t) => t.name).join("  ") || "none"}</p>
            {withheld.length > 0 && (
              <ul className="grid gap-0.5 text-muted">
                {withheld.map((t) => <li key={t.name}><span className="font-mono">{t.name}</span> withheld: {t.reason}</li>)}
              </ul>
            )}
          </div>
        </Disclosure>
      )}
    </div>
  );
}

export function Mcp() {
  const { data, error, setData } = useLoad<McpServer[]>("/api/mcp");
  const loadStatus = useStore((s) => s.loadStatus);
  const canEdit = useCan("connections");
  const [adding, setAdding] = useState(false);
  const refresh = useAction();
  const update = (servers: McpServer[]) => { setData(servers); void loadStatus().catch(() => {}); };
  if (!data) return <Pending error={error} />;
  const required = data.filter((s) => s.required), others = data.filter((s) => !s.required);
  return (
    <>
      <PageHeader title="Connectors" actions={
        <div className="flex items-center gap-2">
          <Button busy={refresh.busy} onClick={() => void refresh.run(async () => update(await api<McpServer[]>("/api/mcp/refresh", { method: "POST" })))}>Reconnect all</Button>
          {canEdit && !adding && <Button variant="primary" onClick={() => setAdding(true)}>Add a connector</Button>}
        </div>
      }>
        MCP servers the agent reads from before it logs in anywhere. Their tools run without an approval step, so it receives only the read-only ones. Anything else is withheld unless an administrator allows it by name.
      </PageHeader>
      {refresh.state === "bad" && <Note state="bad">{refresh.text}</Note>}
      {adding && (
        <Card>
          <SectionTitle>Add a connector</SectionTitle>
          <div className="mt-4"><McpForm onSaved={(s) => { setAdding(false); update(s); }} onCancel={() => setAdding(false)} /></div>
        </Card>
      )}
      <div className="grid gap-3">
        <SectionTitle>Part of every installation</SectionTitle>
        <Rows>{required.map((s) => <McpRow key={s.name} server={s} onServers={update} />)}</Rows>
      </div>
      <div className="grid gap-3">
        <SectionTitle>Added by you</SectionTitle>
        {others.length ? <Rows>{others.map((s) => <McpRow key={s.name} server={s} onServers={update} />)}</Rows>
          : <Empty title="No other connector">Any server that speaks MCP over HTTP can be added, for example for tickets or a CMDB.</Empty>}
      </div>
    </>
  );
}
