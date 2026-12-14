/* The engine's HTTP API: types, one fetch wrapper, and the chat event stream. */

export interface Status {
  version: string;
  llm: { name: string; model: string } | null;
  hosts: number;
  skills: number;
  kb_chunks: number;
  mcp: Record<string, { ok: boolean; tools: number }>;
  mcp_missing: string[];            // required connectors that have no address yet
  pending_approvals: number;
  incidents: number;
}
export interface Session { id: string; title: string; created_at: number; updated_at: number; kind?: "chat" | "schedule"; user_id?: string | null }
export interface ToolCall { id: string; name: string; arguments: Record<string, unknown> }
/* What the agent asked for when it needs a machine that is not connected. Model output: show it, never trust it. */
export interface HostRequest { address: string; name: string; user: string; reason: string }
/* Metric samples the engine picked out of a tool result. The model never writes these. */
export interface ChartRow { name: string; last: number; min: number; avg: number; max: number; peak?: number }   // peak: when the max was
export type ChartSpec =
  | { kind: "line"; title: string; unit: string; lines: { name: string; points: [number, number][] }[]; rows: ChartRow[]; total: number; start?: number; end?: number; label?: string }
  | { kind: "bar"; title: string; unit: string; bars: { name: string; value: number }[]; rows?: { name: string; value: number }[]; total: number; label?: string };
/* A report the agent saved (a root cause analysis). Its text stays on the engine until it is downloaded. */
export interface ReportRef { id: string; title: string; created_at?: number; hosts?: string[]; chars?: number }
export interface ToolMeta {
  error?: boolean; refused?: boolean; repeated?: boolean; cancelled?: boolean; timed_out?: boolean;
  approval_id?: string; kind?: string; incidents?: string[]; hosts?: number; failed?: number;
  host_request?: HostRequest; chart?: ChartSpec; report?: ReportRef;
  suspicious?: string[];            // the output contained text that reads like instructions to the agent
}
export interface Message {
  mid?: number;              // its id in the chat: what an edit or a new answer refers to
  role: "user" | "assistant" | "tool" | "event";
  content: string;
  tool_calls?: ToolCall[];
  tool_call_id?: string;
  name?: string;
  meta?: ToolMeta | null;
}
export type SessionDetail = Session & { messages: Message[]; suggestions?: string[]; busy?: boolean };
export interface TurnStats { rounds: number; tool_calls?: number; input_tokens?: number; output_tokens?: number; seconds: number }
export type ChatEvent =
  | { type: "start"; message_id: number }
  | { type: "delta"; text: string }      // a piece of the answer, as the model writes it
  | { type: "text"; text: string }       // the complete text of a reply; it settles what the deltas showed
  | { type: "event"; kind?: string; text: string }
  | { type: "tool_call"; id: string; name: string; arguments: Record<string, unknown> }
  | { type: "tool_result"; id: string; name: string; output: string; meta?: ToolMeta }
  | { type: "error"; message: string }
  | { type: "done"; stats?: TurnStats };

export interface CommandResult { exit: number | null; stdout?: string; stderr?: string; error?: string; timed_out?: boolean; label?: string }
export interface PlanStep {
  title: string; command: string; rollback_command?: string | null; verify_command?: string | null; backup_paths?: string[];
}
export interface Plan {
  title: string; summary: string; hosts: string[]; steps: PlanStep[]; snapshot: string; auto_rollback: boolean;
  precheck_command?: string | null; skill?: string | null; risk_reasons?: string[]; doc_refs?: string[];
}
export interface HostRun {
  status: string; error?: string; changed?: boolean;
  snapshot?: { pre?: number | null; post?: number | null; error?: string };
  precheck?: CommandResult;
  steps?: { title: string; status: string; command?: CommandResult; verify?: CommandResult }[];
  rollback?: { trigger: string; ok?: boolean; finished_at?: number; actions?: CommandResult[] };
}
export interface Approval {
  id: string; session_id: string | null; title: string; risk: "low" | "medium" | "high"; status: string;
  plan: Plan; created_at: number; decided_by?: string | null; requested_by?: string | null; note?: string | null;
  may_decide?: boolean;             // the engine checks this again when a decision is sent
  result?: { hosts?: Record<string, HostRun>; error?: string } | null;
}
export interface Provider {
  id: string; name: string; kind: string; base_url: string; model: string; is_default: boolean;
  has_key: boolean; api_key_hint: string; max_tokens: number | null; temperature: number | null;
  context_tokens: number | null; fallback: boolean;
}
export interface Host {
  name: string; address: string; user: string; port: number; become: boolean; tags: string[]; os: string;
  description: string; auth: string; source: "ui" | "file"; key_file: string;
}
export interface ConnectionsMeta {
  auth_methods: Record<string, string>; public_key: string; authorize_command: string; inventory_file: string;
  file_error: string | null;
}
export interface McpTool { name: string; exposed: boolean; reason: string }
export interface McpServer {
  name: string; url: string; enabled: boolean; has_key: boolean; allow_tools: string[]; deny_tools: string[];
  description: string; timeout: number; source: "ui" | "file"; ok: boolean; error: string; tools: McpTool[];
  required?: boolean; configured?: boolean;      // required: part of every installation; configured: has an address
}
export interface Skill {
  name: string; description: string; category: string; tags: string[]; source: "builtin" | "user" | "learned";
  views: number; last_used: number | null; body?: string; text?: string;
}
export interface SkillCheck { name: string; description: string; category: string; replaces?: string | null; warnings: string[] }
export interface Incident {
  id: string; title: string; outcome: string; kind: string; hosts: string[]; tags: string[]; created_at: number;
  symptom: string; cause: string; resolution: string; lesson: string; approval_id: string | null; source: string;
}
export interface KbStatus {
  chunks: number;
  sources: { key: string; product: string; url: string; title: string; chunks: number; status: string; fetched_at: number | null }[];
}
export interface KbHit { url: string; doc_title: string; section: string; snippet: string }
/* ── people ──────────────────────────────────────────────────────────────── */

export type Role = "viewer" | "operator" | "admin" | "owner";
export interface Member {
  id: string; email: string; name: string; role: Role; platform_admin: boolean; verified: boolean; disabled: boolean;
  has_password: boolean; google: boolean; created_at: number; last_login: number | null; manageable?: boolean;
}
export interface Preferences { theme?: string; mode?: string; timezone?: string }
/* The account that is signed in. `permissions` decide what the interface offers; the engine checks each request itself. */
export interface User extends Member { preferences: Preferences; permissions: string[] }
export interface Me { via: "account" | "token"; user: User | null; organisation?: string; permissions?: string[]; platform_admin?: boolean }
export interface Invite { id: string; email: string; role: Role; by: string; expires_at: number }
export interface Members { users: Member[]; invites: Invite[]; roles: Role[] }
export interface AuthConfig { open_signup: boolean; google_client_id: string; has_users: boolean; min_password: number; mail: boolean }
export interface SignedIn { token: string; expires_in: number; user: User }
export interface SignedInBrowser { id: string; created_at: number; last_seen: number; ip: string; agent: string; current: boolean }
export interface Org { id: string; name: string; private_network: boolean; retention: { tool_output_days: number; chat_days: number; audit_days: number } }
export interface Installation {
  mail: { host?: string; port?: number; security?: string; user?: string; from?: string; has_password: boolean };
  google: { client_id: string; allowed: string[]; role: Role }; google_fixed: boolean;
  public_url: string; public_url_fixed: boolean; open_signup: boolean; tls: boolean;
  orgs: { id: string; name: string; members: number; private_network: boolean; created_at: number; own: boolean }[];
}

/* ── scheduled tasks and channels ────────────────────────────────────────── */

export interface Schedule {
  id: string; name: string; role: string; task: string; run_at: number | null; cron: string; timezone: string; channels: string[];
  notify: "always" | "findings"; enabled: boolean; next_run: number | null; last_run: number | null; last_status: string | null;
  owner_id: string; owner_name?: string; owner_email?: string; upcoming: number[];
}
export interface ScheduleTemplate { id: string; name: string; role: string; task: string }
export interface Schedules { schedules: Schedule[]; templates: ScheduleTemplate[]; running: boolean; channels: { id: string; name: string; kind: string }[] }
export interface ScheduleRun {
  id: string; trigger: string; status: string; summary: string; error: string; chat_id: string | null; started_at: number; finished_at: number | null;
  delivered: { channel: string; ok: boolean; error: string }[];
}
export interface Channel { id: string; name: string; kind: "email" | "teams"; to: string[]; on_approval: boolean; has_webhook: boolean }
export interface Memory { text: string; limit: number; personal: string; personal_limit: number; has_personal: boolean }

export interface AuditRow { ts: number; actor: string; ip?: string; action: string; detail: Record<string, unknown> }

/* ── requests ────────────────────────────────────────────────────────────────

   An account has a short-lived access token, which lives in this page's memory only, and a refresh token in a
   cookie that scripts cannot read. The access token is renewed shortly before it runs out, or once after a 401.
   With the engine token there is nothing to renew. */
export const auth = {
  token: "", operator: "", account: false, expires: 0,
  onRenewed: (_: SignedIn) => {}, onUnauthorized: () => {},
};

export class ApiError extends Error {
  constructor(message: string, public status: number, public code = "") { super(message); }
}

const UNREACHABLE = "The engine cannot be reached. Is it still running?";
const ENDED = "Your session has ended. Sign in again";

async function reach(path: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(path, { credentials: "same-origin", ...init });
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;
    throw new ApiError(UNREACHABLE, 0);
  }
}

/* An account's access token from here on. */
export function hold(session: SignedIn): void {
  auth.account = true;
  auth.token = session.token;
  auth.expires = Date.now() + session.expires_in * 1000;
}

export function release(): void {
  auth.account = false;
  auth.token = "";
  auth.expires = 0;
}

let renewing: Promise<SignedIn | null> | null = null;

/* A new access token for the cookie's session, or null when there is none. Callers at the same moment share one request. */
export function renew(): Promise<SignedIn | null> {
  renewing ??= (async () => {
    const res = await reach("/api/auth/refresh", { method: "POST", headers: { "X-SysPilot-Client": "web" } });
    if (res.status === 401 || res.status === 403) return null;
    if (!res.ok) throw await failure(res);
    const session = (await res.json()) as SignedIn;
    hold(session);
    auth.onRenewed(session);
    return session;
  })().finally(() => { renewing = null; });
  return renewing;
}

export const endSession = () => reach("/api/auth/logout", { method: "POST", headers: { "X-SysPilot-Client": "web" } }).catch(() => null);

function headers(json: boolean): Record<string, string> {
  const out: Record<string, string> = { Authorization: `Bearer ${auth.token}` };
  const operator = auth.operator.replace(/[^\x20-\x7e]/g, "").trim();
  if (operator && !auth.account) out["X-Operator"] = operator;
  if (json) out["Content-Type"] = "application/json";
  return out;
}

async function failure(res: Response): Promise<ApiError> {
  let body: { detail?: unknown; code?: string } = {};
  try { body = await res.json(); } catch { /* no JSON body */ }
  const detail = body?.detail;
  const text = typeof detail === "string" ? detail
    : Array.isArray(detail) ? detail.map((d) => `${(d.loc || []).slice(1).join(".")}: ${d.msg}`).join("; ")
    : detail ? JSON.stringify(detail) : `The engine answered with HTTP ${res.status}`;
  return new ApiError(text, res.status, body?.code || "");
}

/* A request as the person who is signed in. */
async function authorised(path: string, init: RequestInit, json: boolean): Promise<Response> {
  if (auth.account && Date.now() > auth.expires - 20_000) await renew();
  let res = await reach(path, { ...init, headers: headers(json) });
  if (res.status === 401 && auth.account && await renew()) res = await reach(path, { ...init, headers: headers(json) });
  if (res.status === 401) {
    const account = auth.account;
    auth.onUnauthorized();
    throw new ApiError(account ? ENDED : "That token was not accepted", 401);
  }
  return res;
}

/* `anonymous` is for signing in: no credentials are sent, and a refusal is an answer, not a lost session. */
export async function api<T = unknown>(path: string, opts: { method?: string; body?: unknown; signal?: AbortSignal; anonymous?: boolean } = {}): Promise<T> {
  const json = opts.body !== undefined;
  const init: RequestInit = { method: opts.method || (json ? "POST" : "GET"), body: json ? JSON.stringify(opts.body) : undefined, signal: opts.signal };
  const res = opts.anonymous ? await reach(path, { ...init, headers: { "Content-Type": "application/json" } }) : await authorised(path, init, json);
  if (!res.ok) throw await failure(res);
  return (await res.json()) as T;
}

/* Fetch a file as the person who is signed in and hand it to the browser to save. A plain link cannot do this: the
   engine wants the credentials in a header. The name comes from the engine (Content-Disposition). */
export async function download(path: string, fallbackName: string): Promise<void> {
  const res = await authorised(path, { method: "GET" }, false);
  if (!res.ok) throw await failure(res);
  const named = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") || "");
  const url = URL.createObjectURL(await res.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = named ? named[1] : fallbackName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/* Send a message and read the turn as it happens. With `replaceFrom`, the chat is first cut back to that earlier
   message of the operator: an edited message, or the same one sent again for a new answer. */
export async function streamChat(sessionId: string, message: string, signal: AbortSignal, onEvent: (event: ChatEvent) => void, replaceFrom?: number): Promise<void> {
  const res = await authorised(`/api/sessions/${sessionId}/chat`,
    { method: "POST", body: JSON.stringify({ message, replace_from: replaceFrom ?? null }), signal }, true);
  if (!res.ok || !res.body) throw await failure(res);
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let cut: number;
    while ((cut = buffer.indexOf("\n\n")) >= 0) {
      const frame = buffer.slice(0, cut);
      buffer = buffer.slice(cut + 2);
      for (const line of frame.split("\n")) {
        if (!line.startsWith("data: ")) continue;
        try { onEvent(JSON.parse(line.slice(6)) as ChatEvent); } catch { /* skip a malformed frame */ }
      }
    }
  }
}
