import { useEffect, useState, type FormEvent } from "react";
import { api, type ConnectionsMeta, type Host, type McpServer, type Provider } from "../lib/api";
import { listOf } from "../lib/format";
import { canList, endpointOf, listError, modelOptions } from "../lib/models";
import { Button, Check2, Cmd, CopyButton, Field, Note, cx, useAction } from "../components/ui";

/* The three things an operator connects: a model, a host, an MCP server. The same forms serve the guided
   setup and Settings. Secrets are write-only: the engine never sends one back. */

const PRESETS: { label: string; kind: string; base_url: string; model: string; name: string }[] = [
  { label: "Anthropic", kind: "anthropic", base_url: "https://api.anthropic.com", model: "claude-opus-5-5", name: "Claude" },
  { label: "OpenAI", kind: "openai", base_url: "https://api.openai.com/v1", model: "", name: "OpenAI" },
  { label: "OpenRouter", kind: "openai", base_url: "https://openrouter.ai/api/v1", model: "", name: "OpenRouter" },
  { label: "Ollama", kind: "openai", base_url: "http://localhost:11434/v1", model: "", name: "Ollama" },
  { label: "Other", kind: "openai", base_url: "", model: "", name: "" },
];

export async function testProvider(id: string): Promise<string> {
  const test = await api<{ ok: boolean; error?: string; latency_ms?: number; reply?: string }>(`/api/llm/${id}/test`, { method: "POST" });
  if (!test.ok) throw new Error(`Saved, but the test call failed: ${test.error}`);
  return `The model answered in ${test.latency_ms} ms`;
}

const TYPE_ONE = "\u0000type";

/* The model as a dropdown of what the endpoint offers, asked for as soon as the endpoint and key allow it.
   An id the list does not hold can still be typed: fine-tunes, deployments and endpoints that list nothing. */
function ModelPicker({ kind, baseUrl, apiKey, provider, value, onChange }:
  { kind: string; baseUrl: string; apiKey: string; provider?: Provider; value: string; onChange: (model: string) => void }) {
  const hasKey = !!apiKey || !!provider?.has_key;
  const can = canList(kind, baseUrl, hasKey);
  const endpoint = `${kind} ${endpointOf(kind, baseUrl)}`;
  const [listing, setListing] = useState<{ endpoint: string; models: string[]; error: string; loading: boolean }>(
    { endpoint: "", models: [], error: "", loading: false });
  const [typing, setTyping] = useState(false);
  const [asked, setAsked] = useState(0);

  useEffect(() => {
    if (!can) return;
    const stop = new AbortController();
    const timer = setTimeout(() => {
      setListing((old) => ({ ...old, loading: true }));
      api<{ models: string[]; error?: string }>("/api/llm/models", { signal: stop.signal,
        body: { kind, base_url: baseUrl.trim(), api_key: apiKey || null, provider_id: provider?.id ?? null } })
        .then((d) => setListing({ endpoint, models: d.models, loading: false,
          error: d.error ? listError(d.error) : d.models.length ? "" : "The endpoint lists no models: type the model id instead" }))
        .catch((e: Error) => { if (!stop.signal.aborted) setListing({ endpoint, models: [], loading: false, error: listError(e.message) }); });
    }, 700);
    return () => { clearTimeout(timer); stop.abort(); };
  }, [can, kind, baseUrl, apiKey, provider?.id, endpoint, asked]);

  const mine = can && listing.endpoint === endpoint;
  const listed = mine ? listing.models : [];
  const loading = can && listing.loading;
  const options = modelOptions(listed, kind, value);
  const asInput = typing || (!options.length && !loading);
  const tools = kind === "anthropic" ? "" : ". It must support tool calling";
  const status = loading ? "Loading the models this endpoint offers…"
    : mine && listing.error ? listing.error
    : listed.length ? `${listed.length} models offered by this endpoint${tools}`
    : !can && !hasKey && endpointOf(kind, baseUrl) ? `Enter the API key to load the models it can use${tools}`
    : `The model id as the endpoint names it${tools}`;
  const link = "text-fg2 underline underline-offset-2 hover:text-fg";
  const hint = (
    <>
      {status}
      {asInput && options.length > 0 && <> · <button type="button" className={link} onClick={() => setTyping(false)}>Choose from the list</button></>}
      {!asInput && can && !loading && <> · <button type="button" className={link} onClick={() => setAsked((n) => n + 1)}>Refresh</button></>}
    </>
  );

  return (
    <Field label="Model" hint={hint}>
      {asInput ? (
        <input className="control font-mono" required autoFocus={typing} value={value} placeholder={loading ? "Loading…" : "model-id"}
          onChange={(e) => { setTyping(true); onChange(e.target.value); }} />
      ) : (
        <select className="control font-mono" required value={value}
          onChange={(e) => (e.target.value === TYPE_ONE ? setTyping(true) : onChange(e.target.value))}>
          <option value="" disabled>{loading ? "Loading models…" : "Choose a model"}</option>
          {options.map((m) => <option key={m} value={m}>{m}</option>)}
          <option value={TYPE_ONE}>Type another model id…</option>
        </select>
      )}
    </Field>
  );
}

export function ProviderForm({ kinds, provider, onSaved, onCancel }:
  { kinds: Record<string, string>; provider?: Provider; onSaved: (saved?: Provider) => void; onCancel?: () => void }) {
  const isNew = !provider;
  const [f, setF] = useState({
    context_tokens: provider?.context_tokens?.toString() ?? "", fallback: provider?.fallback ?? false,
    name: provider?.name ?? "", kind: provider?.kind ?? "anthropic", base_url: provider?.base_url ?? "https://api.anthropic.com",
    model: provider?.model ?? "claude-opus-5-5", api_key: "", max_tokens: provider?.max_tokens?.toString() ?? "", temperature: provider?.temperature?.toString() ?? "",
  });
  const [preset, setPreset] = useState(isNew ? "Anthropic" : "");
  const [advanced, setAdvanced] = useState(false);
  const action = useAction();
  const set = (patch: Partial<typeof f>) => setF((old) => ({ ...old, ...patch }));
  const anthropic = f.kind === "anthropic";

  const save = () => {
    const body = {
      name: f.name.trim() || PRESETS.find((p) => p.label === preset)?.name || "Model", kind: f.kind, base_url: f.base_url.trim(), model: f.model.trim(),
      api_key: f.api_key ? f.api_key : isNew ? "" : null,
      max_tokens: f.max_tokens ? Number(f.max_tokens) : null, temperature: f.temperature !== "" ? Number(f.temperature) : null,
      context_tokens: f.context_tokens ? Number(f.context_tokens) : null, fallback: f.fallback,
    };
    return isNew ? api<Provider>("/api/llm", { body }) : api<Provider>(`/api/llm/${provider.id}`, { method: "PUT", body });
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void action.run(async () => {
      const saved = await save();
      const message = await testProvider(saved.id);
      setTimeout(() => onSaved(saved), 900);
      return message;
    }, "Saving and asking the model to reply");
  };

  return (
    <form onSubmit={submit} className="grid gap-4" autoComplete="off">
      {isNew && (
        <div className="flex flex-wrap gap-2" role="radiogroup" aria-label="Provider">
          {PRESETS.map((p) => (
            <button key={p.label} type="button" role="radio" aria-checked={preset === p.label}
              onClick={() => { setPreset(p.label); set({ kind: p.kind, base_url: p.base_url, model: p.model }); }}
              className={cx("h-9 rounded-lg border px-3.5 text-sm transition-colors duration-150 ease-out",
                preset === p.label ? "border-accent-text bg-raised text-fg" : "border-line-strong text-fg2 hover:bg-hover")}>
              {p.label}
            </button>
          ))}
        </div>
      )}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="API key" hint={provider?.has_key ? `Stored (${provider.api_key_hint}). Leave empty to keep it` : "Stored encrypted on this machine. Leave empty if the endpoint needs none"}>
          <input className="control" type="password" autoComplete="new-password" value={f.api_key} onChange={(e) => set({ api_key: e.target.value })} />
        </Field>
        <ModelPicker key={preset} kind={f.kind} baseUrl={f.base_url} apiKey={f.api_key} provider={provider} value={f.model}
          onChange={(model) => set({ model })} />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Base URL" hint="Must be reachable from this machine">
          <input className="control font-mono" type="url" required={!anthropic} value={f.base_url} placeholder={anthropic ? "https://api.anthropic.com" : "https://…/v1"} onChange={(e) => set({ base_url: e.target.value })} />
        </Field>
        <Field label="Name" hint="How this provider is listed">
          <input className="control" maxLength={60} value={f.name} placeholder={PRESETS.find((p) => p.label === preset)?.name || "My model"} onChange={(e) => set({ name: e.target.value })} />
        </Field>
      </div>
      {advanced ? (
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label="API type">
            <select className="control" value={f.kind} onChange={(e) => set({ kind: e.target.value })}>
              {Object.entries(kinds).map(([id, label]) => <option key={id} value={id}>{label.split(" (")[0]}</option>)}
            </select>
          </Field>
          <Field label="Max output tokens">
            <input className="control" type="number" min={256} value={f.max_tokens} placeholder="Provider default" onChange={(e) => set({ max_tokens: e.target.value })} />
          </Field>
          <Field label="Temperature">
            <input className="control" type="number" min={0} max={2} step={0.1} value={f.temperature} placeholder="Provider default" onChange={(e) => set({ temperature: e.target.value })} />
          </Field>
          <Field label="Context size in tokens" hint="How much the model can read at once. Long chats are summarised before they reach it">
            <input className="control" type="number" min={4000} max={10000000} value={f.context_tokens} placeholder="Estimated from the model" onChange={(e) => set({ context_tokens: e.target.value })} />
          </Field>
        </div>
      ) : (
        <button type="button" onClick={() => setAdvanced(true)} className="justify-self-start text-sm text-muted underline-offset-4 transition-colors duration-150 ease-out hover:text-fg hover:underline">
          More options
        </button>
      )}
      <Check2 checked={f.fallback} onChange={(fallback) => set({ fallback })}>Use as a reserve: when the model in use cannot be reached or is over its limit, the agent continues with this one</Check2>
      <div className="flex flex-wrap items-center justify-end gap-2">
        <Note state={action.state}>{action.text}</Note>
        {onCancel && <Button onClick={onCancel}>Cancel</Button>}
        <Button variant="primary" type="submit" busy={action.busy}>Save and test</Button>
      </div>
    </form>
  );
}

/* The engine's own key: the way to give access without handing over a secret. */
export function EngineKey({ meta }: { meta: ConnectionsMeta }) {
  return (
    <div className="grid gap-3">
      <ol className="grid list-decimal gap-1 pl-5 text-sm text-fg2">
        <li>Log in to the host as the user KernelAgent should use</li>
        <li>Run this command there. It adds KernelAgent's public key to that user's authorized_keys</li>
        <li>Add the host below with the sign-in method "KernelAgent key"</li>
      </ol>
      <Cmd className="max-h-28 overflow-auto">{meta.authorize_command}</Cmd>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs text-muted">To take access away, delete that line from authorized_keys on the host</span>
        <div className="flex gap-2">
          <CopyButton text={meta.public_key}>Public key</CopyButton>
          <CopyButton text={meta.authorize_command} variant="primary">Copy command</CopyButton>
        </div>
      </div>
    </div>
  );
}

export async function testHost(name: string): Promise<string> {
  const r = await api<{ ok: boolean; output: string; error: string }>(`/api/hosts/${encodeURIComponent(name)}/test`, { method: "POST" });
  if (!r.ok) throw new Error(r.error || "The host did not accept the connection");
  return `Connected: ${r.output.split("\n").slice(0, 3).join(" · ").replace(/PRETTY_NAME=|"/g, "")}`;
}

const AUTH_HINT: Record<string, string> = {
  engine_key: "Uses KernelAgent's own key. Authorise it on the host first with the command above",
  agent: "Uses the SSH agent or the default keys of the user KernelAgent runs as",
};

/* `draft` fills in a new host, for example with what the agent asked for. */
export function HostForm({ meta, host, draft, onSaved, onCancel }:
  { meta: ConnectionsMeta; host?: Host; draft?: { name?: string; address?: string; user?: string }; onSaved: (saved?: Host, loggedIn?: boolean) => void; onCancel?: () => void }) {
  const isNew = !host;
  const [f, setF] = useState({
    name: host?.name ?? draft?.name ?? "", address: host?.address ?? draft?.address ?? "", user: host?.user ?? (draft?.user || "root"), port: String(host?.port ?? 22), auth: host?.auth ?? "engine_key",
    password: "", private_key: "", key_file: host?.key_file ?? "", become: host?.become ?? false, tags: (host?.tags ?? []).join(", "),
    os: host?.os ?? "", description: host?.description ?? "",
  });
  const action = useAction();
  const set = (patch: Partial<typeof f>) => setF((old) => ({ ...old, ...patch }));
  const kept = !isNew && host.auth === f.auth;

  const save = () => {
    const body = {
      name: f.name.trim(), address: f.address.trim(), user: f.user.trim() || "root", port: Number(f.port) || 22, auth: f.auth,
      secret: (f.auth === "password" ? f.password : f.auth === "private_key" ? f.private_key : "") || null,
      key_file: f.key_file.trim(), become: f.become, tags: listOf(f.tags), os: f.os.trim(), description: f.description.trim(),
    };
    return isNew ? api<Host>("/api/hosts", { body }) : api<Host>(`/api/hosts/${encodeURIComponent(host.name)}`, { method: "PUT", body });
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void action.run(async () => {
      const saved = await save();
      try {
        const message = await testHost(saved.name);
        setTimeout(() => onSaved(saved, true), 1100);
        return message;
      } catch (err) {
        if (isNew) setTimeout(() => onSaved(saved, false), 3500);       // it is saved; it can be corrected in the list
        throw new Error(`Saved, but the login failed: ${(err as Error).message}`);
      }
    }, "Saving and logging in");
  };

  return (
    <form onSubmit={submit} className="grid gap-4" autoComplete="off">
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Name" hint={isNew ? "How you and the agent refer to it. Letters, digits, dot, dash, underscore" : "A host cannot be renamed"}>
          <input className="control font-mono" required maxLength={63} disabled={!isNew} value={f.name} placeholder="db-prod-1" onChange={(e) => set({ name: e.target.value })} />
        </Field>
        <Field label="Address">
          <input className="control font-mono" required maxLength={254} value={f.address} placeholder="IP address or DNS name" onChange={(e) => set({ address: e.target.value })} />
        </Field>
      </div>
      <div className="grid gap-4 sm:grid-cols-[2fr_1.2fr_0.8fr]">
        <Field label="Sign-in method">
          <select className="control" value={f.auth} onChange={(e) => set({ auth: e.target.value })}>
            {Object.entries(meta.auth_methods).map(([id, label]) => <option key={id} value={id}>{label.split(":")[0]}</option>)}
          </select>
        </Field>
        <Field label="Login user">
          <input className="control font-mono" required maxLength={64} value={f.user} onChange={(e) => set({ user: e.target.value })} />
        </Field>
        <Field label="Port">
          <input className="control font-mono" type="number" min={1} max={65535} value={f.port} onChange={(e) => set({ port: e.target.value })} />
        </Field>
      </div>
      {f.auth === "password" && (
        <Field label="Password" hint="Stored encrypted on this machine. Never shown again, never sent to the model">
          <input className="control" type="password" autoComplete="new-password" value={f.password} placeholder={kept ? "Stored. Leave empty to keep it" : ""} onChange={(e) => set({ password: e.target.value })} />
        </Field>
      )}
      {f.auth === "private_key" && (
        <Field label="Private key" hint="An unencrypted OpenSSH or PEM key. Stored encrypted on this machine, never shown again">
          <textarea className="control min-h-28 font-mono text-[12px] whitespace-pre" spellCheck={false} value={f.private_key}
            placeholder={kept ? "Stored. Leave empty to keep it" : "-----BEGIN OPENSSH PRIVATE KEY-----"} onChange={(e) => set({ private_key: e.target.value })} />
        </Field>
      )}
      {f.auth === "key_file" && (
        <Field label="Key file" hint="A path on this machine, readable by the user KernelAgent runs as">
          <input className="control font-mono" maxLength={400} value={f.key_file} placeholder="/home/you/.ssh/id_ed25519" onChange={(e) => set({ key_file: e.target.value })} />
        </Field>
      )}
      {AUTH_HINT[f.auth] && <p className="text-sm text-muted">{AUTH_HINT[f.auth]}</p>}
      <Check2 checked={f.become} onChange={(become) => set({ become })}>Run commands through sudo, for a login user other than root with passwordless sudo</Check2>
      <div className="grid gap-4 sm:grid-cols-3">
        <Field label="Tags" hint="Address groups of hosts, for example tag:prod">
          <input className="control" value={f.tags} placeholder="prod, cluster" onChange={(e) => set({ tags: e.target.value })} />
        </Field>
        <Field label="Operating system">
          <input className="control" maxLength={80} value={f.os} placeholder="SLES 15 SP7" onChange={(e) => set({ os: e.target.value })} />
        </Field>
        <Field label="Description">
          <input className="control" maxLength={200} value={f.description} placeholder="What this machine is for" onChange={(e) => set({ description: e.target.value })} />
        </Field>
      </div>
      <div className="flex flex-wrap items-center justify-end gap-2">
        <Note state={action.state}>{action.text}</Note>
        {onCancel && <Button onClick={onCancel}>Cancel</Button>}
        <Button variant="primary" type="submit" busy={action.busy}>Save and test</Button>
      </div>
    </form>
  );
}

export function McpForm({ server, onSaved, onCancel }: { server?: McpServer; onSaved: (servers: McpServer[]) => void; onCancel?: () => void }) {
  const isNew = !server || server.configured === false;      // a required server without an address is set up here
  const [f, setF] = useState({
    name: server?.name ?? "", url: server?.url ?? "", api_key: "", timeout: String(server?.timeout ?? 30), allow: (server?.allow_tools ?? []).join(", "),
    deny: (server?.deny_tools ?? []).join(", "), description: server?.description ?? "", enabled: isNew || server.enabled,
  });
  const action = useAction();
  const set = (patch: Partial<typeof f>) => setF((old) => ({ ...old, ...patch }));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void action.run(async () => {
      const body = {
        name: f.name.trim(), url: f.url.trim(), api_key: f.api_key ? f.api_key : isNew ? "" : null, enabled: f.enabled,
        allow_tools: listOf(f.allow), deny_tools: listOf(f.deny), description: f.description.trim(), timeout: Number(f.timeout) || 30,
      };
      const servers = isNew ? await api<McpServer[]>("/api/mcp", { body })
        : await api<McpServer[]>(`/api/mcp/${encodeURIComponent(server.name)}`, { method: "PUT", body });
      const saved = servers.find((s) => s.name === body.name);
      if (saved && saved.enabled && !saved.ok) {
        setTimeout(() => onSaved(servers), 3500);
        throw new Error(`Saved, but the server did not answer: ${saved.error || "no response"}`);
      }
      setTimeout(() => onSaved(servers), 900);
      return saved?.enabled ? `Connected. ${saved.tools.filter((t) => t.exposed).length} read-only tools are available to the agent` : "Saved";
    }, "Saving and connecting");
  };
  return (
    <form onSubmit={submit} className="grid gap-4" autoComplete="off">
      <div className="grid gap-4 sm:grid-cols-[1fr_2fr]">
        <Field label="Name" hint={!server ? "Letters, digits, underscore" : server.required ? "Part of every installation" : "A server cannot be renamed"}>
          <input className="control font-mono" required maxLength={24} disabled={!!server} value={f.name} placeholder="servicenow" onChange={(e) => set({ name: e.target.value })} />
        </Field>
        <Field label="URL" hint="The server's Streamable HTTP endpoint, reachable from this machine">
          <input className="control font-mono" required maxLength={400} value={f.url} placeholder="https://mcp.example.internal/mcp" onChange={(e) => set({ url: e.target.value })} />
        </Field>
      </div>
      <div className="grid gap-4 sm:grid-cols-[2fr_1fr]">
        <Field label="API key or token" hint={server?.has_key ? "Stored. Leave empty to keep it" : "Sent as a Bearer token. Leave empty if the server needs none"}>
          <input className="control" type="password" autoComplete="new-password" value={f.api_key} onChange={(e) => set({ api_key: e.target.value })} />
        </Field>
        <Field label="Timeout in seconds">
          <input className="control font-mono" type="number" min={5} max={300} value={f.timeout} onChange={(e) => set({ timeout: e.target.value })} />
        </Field>
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Also allow" hint="Tool name patterns. A tool that reads is handed to the agent; one that changes something only goes into action plans you approve">
          <input className="control font-mono" value={f.allow} placeholder="Catalog_*" onChange={(e) => set({ allow: e.target.value })} />
        </Field>
        <Field label="Never allow" hint="Tool name patterns to withhold in any case">
          <input className="control font-mono" value={f.deny} placeholder="Settings_*" onChange={(e) => set({ deny: e.target.value })} />
        </Field>
      </div>
      <Field label="Description">
        <input className="control" maxLength={200} value={f.description} onChange={(e) => set({ description: e.target.value })} />
      </Field>
      {!server?.required && <Check2 checked={f.enabled} onChange={(enabled) => set({ enabled })}>Enabled</Check2>}
      <div className="flex flex-wrap items-center justify-end gap-2">
        <Note state={action.state}>{action.text}</Note>
        {onCancel && <Button onClick={onCancel}>Cancel</Button>}
        <Button variant="primary" type="submit" busy={action.busy}>Save and connect</Button>
      </div>
    </form>
  );
}
