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
  profiles: number;
}
/* `profile` is the role profile the agent plays in this chat; "" for none. */
export interface Session { id: string; title: string; created_at: number; updated_at: number; kind?: "chat" | "schedule"; profile: string }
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
  // an action plan's step: a call to an API instead of a shell command
  target?: "mlm" | "mcp"; method?: string; params?: Record<string, unknown>; rollback_method?: string | null;
  rollback_params?: Record<string, unknown>; preview?: string;
}
export interface Plan {
  kind?: "api";                       // absent: commands over SSH; "api": calls to Multi-Linux Manager or an MCP tool
  title: string; summary: string; hosts: string[]; steps: PlanStep[]; snapshot?: string; auto_rollback: boolean;
  precheck_command?: string | null; skill?: string | null; risk_reasons?: string[]; doc_refs?: string[];
}
export interface SystemOutcome { id?: number; name?: string; message?: string }
export interface ActionOutcome { completed: SystemOutcome[]; failed: SystemOutcome[]; in_progress: SystemOutcome[]; finished: boolean }
export interface HostRun {
  status: string; error?: string; changed?: boolean;
  snapshot?: { pre?: number | null; post?: number | null; error?: string };
  precheck?: CommandResult;
  steps?: { title: string; status: string; command?: CommandResult; verify?: CommandResult;
    action_ids?: number[]; systems?: Record<string, ActionOutcome>; details?: Record<string, string>; note?: string }[];
  rollback?: { trigger: string; ok?: boolean; finished_at?: number; actions?: CommandResult[] };
}
export interface Approval {
  id: string; session_id: string | null; title: string; risk: "low" | "medium" | "high"; status: string;
  plan: Plan; created_at: number; decided_by?: string | null; requested_by?: string | null; note?: string | null;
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
export interface McpTool { name: string; exposed: boolean; reason: string; action?: boolean }
export interface MlmSettings {
  url: string; user: string; has_password: boolean; verify: boolean; has_ca: boolean; configured: boolean;
  status: { ok: boolean; error: string; version: string };
}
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
/* ── you, and this installation ─────────────────────────────────────────── */

export interface Preferences { theme?: string; mode?: string; timezone?: string }
/* Whoever uses this KernelAgent: a name recorded with decisions, and how the interface looks. */
export interface Me { name: string; preferences: Preferences; version: string }
export interface Retention { tool_output_days: number; chat_days: number; audit_days: number; runs?: number }
export interface MailServer { host?: string; port?: number; security?: string; user?: string; from?: string; has_password: boolean }
export interface EngineSettings { retention: Retention; mail: MailServer; data_dir: string; base_url: string; version: string }

/* ── role profiles ───────────────────────────────────────────────────────── */

/* A job the agent can take on: its instructions, the runbooks it loads first and what it may not do. */
export interface ProfileSummary {
  name: string; title: string; description: string; skills: string[]; deny_tools: string[]; read_only: boolean;
  starters: string[]; icon: string; source: "builtin" | "user";
}
export interface ProfileDetail extends ProfileSummary { text: string; missing_skills: string[]; overrides_builtin: boolean }
export interface ProfileCheck extends ProfileSummary { missing_skills: string[]; replaces: string | null }
export interface Profiles { profiles: ProfileSummary[]; errors: Record<string, string> }

/* ── scheduled tasks and channels ────────────────────────────────────────── */

export interface Schedule {
  id: string; name: string; role: string; task: string; run_at: number | null; cron: string; timezone: string; channels: string[];
  notify: "always" | "findings"; enabled: boolean; next_run: number | null; last_run: number | null; last_status: string | null;
  profile: string; upcoming: number[];
}
export interface ScheduleTemplate { id: string; name: string; profile: string; role: string; task: string }
export interface Schedules { schedules: Schedule[]; templates: ScheduleTemplate[]; running: boolean; channels: { id: string; name: string; kind: string }[] }
export interface ScheduleRun {
  id: string; trigger: string; status: string; summary: string; error: string; chat_id: string | null; started_at: number; finished_at: number | null;
  delivered: { channel: string; ok: boolean; error: string }[];
}
export interface Channel { id: string; name: string; kind: "email" | "teams"; to: string[]; on_approval: boolean; has_webhook: boolean }
export interface Memory { text: string; limit: number; personal: string; personal_limit: number; has_personal: boolean }

export interface AuditRow { id?: number; ts: number; actor: string; ip?: string; action: string; detail: Record<string, unknown> }

/* ── requests ────────────────────────────────────────────────────────────────

   KernelAgent runs on this machine for one person. The browser holds its local token (from the link that
   `kernelagent open` prints, or pasted from ~/.kernelagent/api_token) and sends it with every request. */
export const auth = { token: "", onUnauthorized: () => {} };

export class ApiError extends Error {
  constructor(message: string, public status: number, public code = "") { super(message); }
}

const UNREACHABLE = "KernelAgent cannot be reached. Is it still running?";

async function reach(path: string, init: RequestInit): Promise<Response> {
  try {
    return await fetch(path, { credentials: "same-origin", ...init });
  } catch (err) {
    if ((err as Error).name === "AbortError") throw err;
    throw new ApiError(UNREACHABLE, 0);
  }
}

function headers(json: boolean): Record<string, string> {
  const out: Record<string, string> = { Authorization: `Bearer ${auth.token}` };
  if (json) out["Content-Type"] = "application/json";
  return out;
}

async function failure(res: Response): Promise<ApiError> {
  let body: { detail?: unknown; code?: string } = {};
  try { body = await res.json(); } catch { /* no JSON body */ }
  const detail = body?.detail;
  const text = typeof detail === "string" ? detail
    : Array.isArray(detail) ? detail.map((d) => `${(d.loc || []).slice(1).join(".")}: ${d.msg}`).join("; ")
    : detail ? JSON.stringify(detail) : `KernelAgent answered with HTTP ${res.status}`;
  return new ApiError(text, res.status, body?.code || "");
}

/* A request with the local token. A 401 means the token is missing or no longer the engine's. */
async function authorised(path: string, init: RequestInit, json: boolean): Promise<Response> {
  const res = await reach(path, { ...init, headers: headers(json) });
  if (res.status === 401) {
    auth.onUnauthorized();
    throw new ApiError("That token was not accepted", 401);
  }
  return res;
}

export async function api<T = unknown>(path: string, opts: { method?: string; body?: unknown; signal?: AbortSignal } = {}): Promise<T> {
  const json = opts.body !== undefined;
  const init: RequestInit = { method: opts.method || (json ? "POST" : "GET"), body: json ? JSON.stringify(opts.body) : undefined, signal: opts.signal };
  const res = await authorised(path, init, json);
  if (!res.ok) throw await failure(res);
  return (await res.json()) as T;
}

/* Fetch a file with the token and hand it to the browser to save. A plain link cannot do this: the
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
