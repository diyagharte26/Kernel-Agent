import type { Approval, ChartSpec, HostRequest, Message, ReportRef, ToolMeta, TurnStats } from "./api";

export function ago(ts: number): string {
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(ts * 1000).toLocaleDateString();
}

export const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;
export const listOf = (text: string) => text.split(/[\s,]+/).map((item) => item.trim()).filter(Boolean);
export const words = (text: string) => text.replace(/_/g, " ");

type Args = Record<string, unknown>;
const hostsOf = (args: Args) => ([] as unknown[]).concat(args.hosts ?? []).join(", ");

/* What a tool call is about, for its row in the transcript. A command is always "host $ command". */
export function toolSummary(name: string, args: Args = {}): { host?: string; text: string } {
  const s = (key: string) => (args[key] == null ? "" : String(args[key]));
  if (name === "ssh_run") return { host: hostsOf(args), text: s("command") };
  if (name === "kb_search" || name === "incident_search") return { text: s("query") || (name === "incident_search" ? "recent incidents" : "") };
  if (name === "kb_read") return { text: `section ${s("id")}` };
  if (name === "skill_view") return { text: s("name") };
  if (name === "propose_remediation" || name === "propose_action" || name === "report_save") return { text: s("title") };
  if (name === "mlm_api_find") return { text: s("query") };
  if (name === "mlm_api_call") return { text: args.params && Object.keys(args.params as Args).length ? `${s("method")} ${JSON.stringify(args.params)}` : s("method") };
  if (name === "docs_fetch") return { text: s("url") + (args.find ? ` · "${s("find")}"` : "") };
  if (name === "request_host_access") return { text: s("address") || s("name") || "a host" };
  if (name === "remediation_status") return { text: s("id") };
  if (name === "memory_save") return { text: s("note") };
  if (name === "incident_save") return { text: s("title") || (args.id ? `update ${s("id")}` : "") };
  if (name === "skill_save") return { text: (s("content").match(/^name:\s*(\S+)/m) || [])[1] || "" };
  const text = JSON.stringify(args);
  return { text: text === "{}" ? "" : text };
}

/* What the agent is doing right now, in words. */
export function workingLabel(name: string, args: Args = {}): string {
  if (name === "ssh_run") return `Running a check on ${hostsOf(args) || "the hosts"}`;
  if (name === "kb_search" || name === "kb_read") return "Reading the SUSE documentation";
  if (name === "skill_view") return `Loading the ${String(args.name ?? "")} runbook`;
  if (name === "propose_remediation") return "Writing a remediation plan";
  if (name === "propose_action") return "Writing an action plan";
  if (name === "mlm_api_find") return "Looking up the Multi-Linux Manager API";
  if (name === "mlm_api_call") return "Asking Multi-Linux Manager";
  if (name === "docs_fetch") return "Reading a SUSE documentation page";
  if (name === "report_save") return "Writing the report";
  if (name === "request_host_access") return "Asking for access to a host";
  if (name === "incident_search") return "Checking past incidents";
  if (name === "incident_save" || name === "skill_save" || name === "memory_save") return "Saving what was learned";
  if (name.startsWith("mcp_")) return `Asking ${name.split("_")[1]}`;
  return "Working";
}

/* The words shown in turn while the model thinks, before its first tool and after a tool result. A tool's own label
   ("Asking mlm", "Running a check on db1") stays as it is: it says exactly what happens. */
const THINKING = ["Thinking", "Reading the question", "Planning the next step", "Pondering", "Choosing a source", "Reasoning"];
const READING = ["Reading the results", "Analyzing", "Cross-checking", "Correlating", "Connecting the dots", "Weighing the evidence"];

export function workingWords(label: string): string[] {
  if (label === "Thinking") return THINKING;
  if (label === "Reading the results") return READING;
  return [label || "Thinking"];
}

export function turnStats(stats: TurnStats): string {
  const tokens = (stats.input_tokens || 0) + (stats.output_tokens || 0);
  return [
    plural(stats.tool_calls || 0, "tool call"),
    plural(stats.rounds, "model round"),
    `${stats.seconds} s`,
    tokens ? `${tokens >= 10000 ? `${Math.round(tokens / 1000)}k` : tokens.toLocaleString()} tokens` : "",
  ].filter(Boolean).join(" · ");
}

/* The transcript as the chat renders it. */
export type Item =
  | { key: string; kind: "user"; text: string; mid?: number; fresh?: boolean }
  | { key: string; kind: "assistant"; text: string; live?: boolean; fresh?: boolean }      // live: still being written
  | { key: string; kind: "tool"; id: string; name: string; args: Args; state: "running" | "done" | "failed"; label: string; output: string; suspicious?: string[]; fresh?: boolean }
  | { key: string; kind: "event"; tone: EventTone; text: string; fresh?: boolean }
  | { key: string; kind: "plan"; approvalId: string; fresh?: boolean }
  | { key: string; kind: "host"; request: HostRequest; fresh?: boolean }
  | { key: string; kind: "chart"; chart: ChartSpec; fresh?: boolean }
  | { key: string; kind: "report"; report: ReportRef; fresh?: boolean }
  | { key: string; kind: "error"; text: string; fresh?: boolean }
  | { key: string; kind: "stats"; text: string; fresh?: boolean };

export function resultState(meta: ToolMeta | null | undefined): { state: "done" | "failed"; label: string } {
  if (!meta?.error) return { state: "done", label: "done" };
  const label = meta.refused ? "refused" : meta.cancelled ? "stopped" : meta.timed_out ? "timed out" : meta.repeated ? "not repeated" : "error";
  return { state: "failed", label };
}

const TONES = ["recall", "learned", "compact", "provider", "grounding"] as const;
export type EventTone = "engine" | (typeof TONES)[number];
export const eventTone = (kind?: string): EventTone => TONES.find((tone) => tone === kind) ?? "engine";

/* Apply one tool result to the most recent call with that id (ids can repeat with some model endpoints). */
export function resolveTool(items: Item[], id: string, output: string, meta: ToolMeta | null | undefined, name: string, keyPrefix: string, fresh = false): Item[] {
  let at = -1;
  for (let i = items.length - 1; i >= 0; i--) {
    const item = items[i];
    if (item.kind === "tool" && item.id === id) { at = i; break; }
  }
  if (at < 0) return items;
  const next = items.slice();
  next[at] = { ...(next[at] as Extract<Item, { kind: "tool" }>), ...resultState(meta), output, ...(meta?.suspicious?.length ? { suspicious: meta.suspicious } : {}) };
  if (meta?.approval_id && (name === "propose_remediation" || name === "propose_action")) {
    next.splice(at + 1, 0, { key: `${keyPrefix}-plan`, kind: "plan", approvalId: meta.approval_id, fresh });
  }
  if (meta?.host_request && name === "request_host_access") {
    next.splice(at + 1, 0, { key: `${keyPrefix}-host`, kind: "host", request: meta.host_request, fresh });
  }
  if (meta?.report?.id && name === "report_save") {
    next.splice(at + 1, 0, { key: `${keyPrefix}-report`, kind: "report", report: meta.report, fresh });
  }
  if (meta?.chart && (meta.chart.kind === "line" || meta.chart.kind === "bar")) {
    next.splice(at + 1, 0, { key: `${keyPrefix}-chart`, kind: "chart", chart: meta.chart, fresh });
  }
  return next;
}

/* Stored messages (from index `offset`) as transcript items, appended to `base`. */
export function itemsFrom(messages: Message[], offset = 0, base: Item[] = [], fresh = false): Item[] {
  let items = base;
  messages.forEach((m, n) => {
    const key = `m${offset + n}`;
    if (m.role === "user") items = [...items, { key, kind: "user", text: m.content, mid: m.mid, fresh }];
    else if (m.role === "event") items = [...items, { key, kind: "event", tone: eventTone(m.meta?.kind), text: m.content, fresh }];
    else if (m.role === "assistant") {
      const add: Item[] = [];
      if (m.content?.trim()) add.push({ key, kind: "assistant", text: m.content, fresh });
      (m.tool_calls || []).forEach((call, j) => add.push({
        key: `${key}-t${j}`, kind: "tool", id: call.id, name: call.name, args: call.arguments || {},
        state: "failed", label: "no result", output: "", fresh,
      }));
      items = [...items, ...add];
    } else if (m.role === "tool" && m.tool_call_id) {
      items = resolveTool(items, m.tool_call_id, m.content, m.meta, m.name || "", key, fresh);
    }
  });
  return items;
}

/* What each row of the transcript belongs to: the operator message that opened its turn (which is what an edit
   or a new answer refers to), whether the row is that turn's final answer, and whether the turn is the last one. */
export interface TurnInfo { mid?: number; question: string; answer: boolean; last: boolean }

export function turnsOf(items: Item[]): TurnInfo[] {
  const out: TurnInfo[] = [];
  let lastUser = -1;
  for (let i = items.length - 1; i >= 0 && lastUser < 0; i--) if (items[i].kind === "user") lastUser = i;
  let mid: number | undefined, question = "", userAt = -1, answerAt = -1;
  const close = () => { if (answerAt >= 0) out[answerAt].answer = true; answerAt = -1; };
  items.forEach((item, i) => {
    if (item.kind === "user") { close(); mid = item.mid; question = item.text; userAt = i; }
    out.push({ mid, question, answer: false, last: userAt === lastUser });
    if (item.kind === "assistant") answerAt = i;
    else if (item.kind === "tool") answerAt = -1;       // text followed by tool calls was a remark on the way
  });
  close();
  return out;
}

/* Chats for the sidebar, which arrive newest first, under the day they were last used. */
export function groupChats<T extends { updated_at: number }>(chats: T[], now = Date.now()): { label: string; chats: T[] }[] {
  const midnight = new Date(now);
  midnight.setHours(0, 0, 0, 0);
  const today = midnight.getTime(), day = 86_400_000;
  const groups: { label: string; chats: T[] }[] = [];
  for (const chat of chats) {
    const at = chat.updated_at * 1000;
    const label = at >= today ? "Today" : at >= today - day ? "Yesterday" : at >= today - 7 * day ? "Previous 7 days"
      : at >= today - 30 * day ? "Previous 30 days" : "Older";
    const open = groups[groups.length - 1];
    if (open?.label === label) open.chats.push(chat);
    else groups.push({ label, chats: [chat] });
  }
  return groups;
}

const ACTIVE = new Set(["executing", "rolling_back"]);
export const isActive = (a: Approval) => ACTIVE.has(a.status);

export function canRollBack(a: Approval): boolean {
  if (!["applied", "failed", "rollback_failed", "interrupted"].includes(a.status)) return false;
  return Object.values(a.result?.hosts || {}).some((run) =>
    ["applied", "rollback_failed"].includes(run.status) || (["failed", "running"].includes(run.status) && !!run.changed));
}

/* Tone of a status word, shared by plans, hosts, incidents and steps. */
export function tone(status: string): "ok" | "warn" | "danger" | "muted" | "accent" {
  if (["applied", "ok", "low", "resolved", "connected", "learned", "done", "nothing"].includes(status)) return "ok";
  if (["failed", "high", "rollback_failed", "unreachable", "error"].includes(status)) return "danger";
  if (["pending", "medium", "executing", "rolling_back", "running", "interrupted", "expired", "unresolved", "refused"].includes(status)) return "warn";
  if (["diagnosed", "user", "file"].includes(status)) return "accent";
  return "muted";
}

/* The top of the first screen: what it says depends on how far the setup has come. */
export function setupProgress(model: boolean, host: boolean): { done: number; total: 2; title: string; lead: string } {
  const done = Number(model) + Number(host);
  const title = done === 2 ? "What should we look at?" : done === 1 ? "Almost ready! One step remaining" : "Two steps to get started";
  const lead = done === 2 ? "I investigate with read-only commands, cite the SUSE documentation, and change a system only through a plan you approve."
    : model ? "The agent has a model connected. Now add at least one host to inspect your fleet."
      : host ? "A host is added. Now connect a model for the agent to think with."
        : "The agent needs a model to think with and at least one host to look at.";
  return { done, total: 2, title, lead };
}
