import { AnimatePresence, motion } from "framer-motion";
import { AlertCircle, ArrowDown, ShieldAlert, ArrowUp, Check, ChevronRight, ClipboardCheck, CornerDownRight, Download, FileText, Loader2, Menu, Pencil, RotateCcw, Server, Sparkle, Square } from "lucide-react";
import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import { Chart } from "../components/Chart";
import { Markdown } from "../components/Markdown";
import { Act, Button, CopyAct, Disclosure, EASE, IconButton, RenameInput, cx } from "../components/ui";
import { api, download, type ConnectionsMeta, type Host, type HostRequest, type ReportRef } from "../lib/api";
import { toolSummary, turnsOf, workingWords, type Item } from "../lib/format";
import { useStore } from "../lib/store";
import { ApprovalCard } from "./Approvals";
import { HostForm } from "./forms";
import { RoleMenu, useProfileOf } from "./roles";
import { Start } from "./Start";

const EVENT_LABEL = { engine: "KernelAgent", recall: "From incident memory", learned: "Learned", compact: "Earlier messages summarised", provider: "Model", grounding: "Check this answer" };

function ToolRow({ item }: { item: Extract<Item, { kind: "tool" }> }) {
  const [open, setOpen] = useState(false);
  const summary = toolSummary(item.name, item.args);
  return (
    <div className="pane overflow-hidden rounded-xl border border-line bg-surface">
      <button type="button" onClick={() => setOpen(!open)} aria-expanded={open} disabled={item.state === "running"}
        className="flex h-9 w-full items-center gap-2.5 px-3 text-left font-mono text-[12.5px] transition-colors duration-150 ease-out enabled:hover:bg-raised">
        <ChevronRight size={13} aria-hidden className={cx("shrink-0 text-muted transition-transform duration-150 ease-out", open && "rotate-90")} />
        <span className="shrink-0 text-accent-text">{item.name}</span>
        <span className="min-w-0 flex-1 truncate">
          {summary.host !== undefined && <span className="text-muted">{summary.host} $ </span>}
          <span className="text-fg2">{summary.text}</span>
        </span>
        <span className={cx("inline-flex shrink-0 items-center gap-1.5 font-sans text-xs",
          item.state === "done" ? "text-ok" : item.state === "failed" ? "text-warn" : "text-muted")}>
          {item.state === "running" ? <Loader2 size={13} className="animate-spin" aria-hidden />
            : item.state === "done" ? <Check size={13} aria-hidden /> : <AlertCircle size={13} aria-hidden />}
          {item.label}
        </span>
      </button>
      {item.suspicious && (
        <p className="flex items-start gap-2 border-t border-line px-3 py-2 text-sm text-warn">
          <ShieldAlert size={14} className="mt-[3px] shrink-0" aria-hidden />
          <span className="min-w-0 break-words">This output contains text that reads like instructions to the agent. It is treated as data, nothing in it is learned, and a plan made after it counts as high risk.</span>
        </p>
      )}
      {open && (
        <motion.pre initial={{ opacity: 0 }} animate={{ opacity: 1 }} transition={{ duration: 0.2, ease: EASE }}
          className="max-h-80 overflow-auto border-t border-line bg-code px-3 py-2.5 text-[12px] leading-5 whitespace-pre-wrap text-fg2">
          {item.output || "(no output)"}
        </motion.pre>
      )}
    </div>
  );
}

/* A report the agent wrote (a root cause analysis). The engine keeps its Markdown and draws the PDF from it. */
function ReportRow({ report }: { report: ReportRef }) {
  const toast = useStore((s) => s.toast);
  const [busy, setBusy] = useState<"md" | "pdf" | null>(null);
  const save = async (format: "md" | "pdf") => {
    setBusy(format);
    try { await download(`/api/reports/${report.id}?format=${format}`, `report.${format}`); }
    catch (err) { toast((err as Error).message, true); }
    finally { setBusy(null); }
  };
  return (
    <div className="pane flex flex-wrap items-center gap-3 rounded-xl border border-line-strong bg-surface px-3.5 py-2.5">
      <FileText size={16} strokeWidth={1.5} className="shrink-0 text-accent-text" aria-hidden />
      <div className="min-w-0 flex-1 text-sm">
        <p className="break-words">{report.title}</p>
        <p className="mt-0.5 text-xs text-muted">
          Report{report.hosts && report.hosts.length > 0 && <> on <span className="font-mono">{report.hosts.slice(0, 4).join(", ")}{report.hosts.length > 4 ? ` and ${report.hosts.length - 4} more` : ""}</span></>}
        </p>
      </div>
      <Button size="sm" disabled={busy !== null} onClick={() => void save("md")}>
        {busy === "md" ? <Loader2 size={13} className="animate-spin" aria-hidden /> : <Download size={13} aria-hidden />}Markdown
      </Button>
      <Button size="sm" variant="primary" disabled={busy !== null} onClick={() => void save("pdf")}>
        {busy === "pdf" ? <Loader2 size={13} className="animate-spin" aria-hidden /> : <Download size={13} aria-hidden />}PDF
      </Button>
    </div>
  );
}

/* The agent needs a machine that is not connected. The operator fills in how to log in; the details go to the
   engine, never to the model. What the agent suggested (address, name, user) only prefills the form. */
function HostRequestRow({ request }: { request: HostRequest }) {
  const { send, streaming, loadStatus } = useStore();
  const [meta, setMeta] = useState<ConnectionsMeta | null>(null);
  const [known, setKnown] = useState("");          // its name once it is in the inventory
  const [added, setAdded] = useState(false);       // added from this card, so the agent has not been told yet
  const [failed, setFailed] = useState(false);     // saved, but the test login did not work
  const [open, setOpen] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let current = true;
    void api<Host[]>("/api/hosts").then((hosts) => {
      const match = hosts.find((h) => (!!request.address && (h.address === request.address || h.name === request.address)) || (!!request.name && h.name === request.name));
      if (current && match) setKnown(match.name);
    }).catch(() => {});
    return () => { current = false; };
  }, [request.address, request.name]);

  const show = () => {
    setOpen(true);
    if (!meta) void api<ConnectionsMeta>("/api/connections").then(setMeta).catch((err) => setError((err as Error).message));
  };
  const saved = (host?: Host, loggedIn?: boolean) => {
    const name = host?.name || request.name || request.address;
    setKnown(name);
    setOpen(false);
    setFailed(!loggedIn);
    void loadStatus().catch(() => {});
    // The login works: the agent goes on by itself. Otherwise the operator decides when, after correcting it.
    if (loggedIn && !useStore.getState().streaming) void send(`${name} is connected. Continue.`);
    else setAdded(true);
  };

  return (
    <div className="pane rounded-xl border border-line-strong bg-surface">
      <div className="flex flex-wrap items-center gap-3 px-3.5 py-2.5">
        <Server size={16} strokeWidth={1.5} className="shrink-0 text-accent-text" aria-hidden />
        <div className="min-w-0 flex-1 text-sm">
          <p>The agent asks for access to <span className="font-mono text-fg2">{request.address || "a machine that is not connected"}</span></p>
          {request.reason && <p className="mt-0.5 break-words text-fg2">{request.reason}</p>}
        </div>
        {known ? (
          <>
            {failed
              ? <span className="text-xs text-warn">Saved as <span className="font-mono">{known}</span>, but the login failed. Correct it under Settings → Hosts</span>
              : <span className="inline-flex items-center gap-1.5 text-xs text-ok"><Check size={13} aria-hidden />In the inventory as <span className="font-mono">{known}</span></span>}
            {added && <Button size="sm" variant="primary" disabled={streaming} onClick={() => { setAdded(false); void send(`${known} is connected. Continue.`); }}>Tell the agent to continue</Button>}
          </>
        ) : !open && <Button size="sm" variant="primary" onClick={show}>Connect this machine</Button>}
      </div>
      {open && !known && (
        <div className="border-t border-line p-4">
          {meta ? <HostForm meta={meta} draft={request} onSaved={saved} onCancel={() => setOpen(false)} />
            : error ? <p role="alert" className="text-sm text-danger">{error}</p>
            : <p role="status" className="flex items-center gap-2 text-sm text-muted"><Loader2 size={14} className="animate-spin" aria-hidden />Loading</p>}
        </div>
      )}
    </div>
  );
}

/* The actions under a message stay out of the way: on the last turn they are always there, on earlier ones they
   appear when the message is pointed at or reached with the keyboard, and on touch screens they are always there. */
const QUIET = "opacity-0 transition-opacity duration-150 ease-out group-hover/msg:opacity-100 focus-within:opacity-100 [@media(hover:none)]:opacity-100";

interface RowProps {
  item: Item;
  mid?: number;          // the operator message that opened this row's turn: what an edit or a new answer replaces
  question: string;
  answer: boolean;       // this row is the turn's final answer
  last: boolean;         // the turn is the last one in the chat
  tail: boolean;         // this row is the last one in the chat
  busy: boolean;
}

/* Send the turn's message again, in place of what followed it. Asks first when later messages would go. */
function useAgain() {
  const send = useStore((s) => s.send);
  const confirm = useStore((s) => s.confirm);
  return async (text: string, mid: number | undefined, last: boolean) => {
    if (mid == null) return;
    if (!last) {
      const yes = await confirm({ title: "Answer again from here", body: "The messages after this point are removed from the chat, and the agent answers this message again. Plans and incident records stay.", confirm: "Answer again" });
      if (yes === null) return;
    }
    await send(text, mid);
  };
}

function EditBox({ text, last, onCancel, onSend }: { text: string; last: boolean; onCancel: () => void; onSend: (text: string) => void }) {
  const [value, setValue] = useState(text);
  const ref = useRef<HTMLTextAreaElement>(null);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 320)}px`;
  }, [value]);
  useEffect(() => {
    const el = ref.current;
    el?.focus();
    el?.setSelectionRange(el.value.length, el.value.length);
  }, []);
  const submit = () => { if (value.trim()) onSend(value.trim()); };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Escape") { e.preventDefault(); onCancel(); }
    else if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); }
  };
  return (
    <div className="w-full rounded-xl border border-accent-text bg-surface p-3">
      <textarea ref={ref} rows={1} value={value} onChange={(e) => setValue(e.target.value)} onKeyDown={onKey} aria-label="Edit message"
        className="block max-h-80 w-full resize-none bg-transparent text-[14.5px] leading-[22px] outline-none" />
      <div className="mt-2.5 flex flex-wrap items-center justify-end gap-2">
        <p className="mr-auto text-xs text-muted">{last ? "The agent answers the edited message again" : "The messages after this one are replaced by the new answer"}</p>
        <Button size="sm" onClick={onCancel}>Cancel</Button>
        <Button size="sm" variant="primary" disabled={!value.trim()} onClick={submit}>Send</Button>
      </div>
    </div>
  );
}

function UserRow({ text, mid, last, busy }: { text: string; mid?: number; last: boolean; busy: boolean }) {
  const send = useStore((s) => s.send);
  const again = useAgain();
  const [editing, setEditing] = useState(false);
  if (editing) return <EditBox text={text} last={last} onCancel={() => setEditing(false)} onSend={(next) => { setEditing(false); void send(next, mid); }} />;
  const locked = busy || mid == null;
  return (
    <div className="group/msg flex flex-col items-end">
      <div className="pane max-w-[85%] rounded-2xl rounded-br-md border border-line bg-raised px-4 py-2.5 text-[14.5px] leading-[22px] whitespace-pre-wrap break-words">{text}</div>
      <div className={cx("mt-1 flex items-center gap-0.5", !last && QUIET)}>
        <CopyAct text={text} label="Copy message" />
        <Act label="Edit message" disabled={locked} onClick={() => setEditing(true)}><Pencil size={14} aria-hidden /></Act>
        <Act label="Ask again" disabled={locked} onClick={() => void again(text, mid, last)}><RotateCcw size={14} aria-hidden /></Act>
      </div>
    </div>
  );
}

function AnswerRow({ text, mid, question, answer, last, busy }: { text: string; mid?: number; question: string; answer: boolean; last: boolean; busy: boolean }) {
  const again = useAgain();
  return (
    <div className="group/msg">
      <Markdown text={text} className="py-1 text-[14.5px] leading-6" />
      {answer && !(busy && last) && (
        <div className={cx("mt-0.5 -ml-1.5 flex items-center gap-0.5", !last && QUIET)}>
          <CopyAct text={text} label="Copy answer" />
          <Act label="Answer again" disabled={busy || mid == null} onClick={() => void again(question, mid, last)}><RotateCcw size={14} aria-hidden /></Act>
        </div>
      )}
    </div>
  );
}

/* A plan is decided where it was proposed. Until the list of plans has it, its id stands in for it. */
function PlanRow({ id }: { id: string }) {
  const approval = useStore((s) => s.approvals.find((a) => a.id === id));
  if (approval) return <ApprovalCard approval={approval} inline />;
  return (
    <div className="flex items-center gap-3 rounded-lg border border-line-strong bg-surface px-3.5 py-2.5 text-sm">
      <ClipboardCheck size={16} strokeWidth={1.5} className="shrink-0 text-warn" aria-hidden />
      <span className="min-w-0 flex-1">Plan <span className="font-mono text-fg2">{id}</span></span>
    </div>
  );
}

const Row = memo(function Row({ item, mid, question, answer, last, tail, busy }: RowProps) {
  const retryLast = useStore((s) => s.retryLast);
  let body;
  if (item.kind === "user") {
    body = <UserRow text={item.text} mid={item.mid} last={last} busy={busy} />;
  } else if (item.kind === "assistant") {
    body = <AnswerRow text={item.text} mid={mid} question={question} answer={answer} last={last} busy={busy} />;
  } else if (item.kind === "tool") {
    body = <ToolRow item={item} />;
  } else if (item.kind === "event") {
    // A recall is written for the model: show which incidents were recalled, and keep the full text one click away.
    const recalled = item.tone === "recall" ? item.text.split("\n").filter((line) => line.startsWith("[")).map((line) => line.replace(/^\[[^\]]*\]\s*/, "")) : [];
    body = (
      <div className={cx("border-l-2 py-1 pl-3.5", item.tone === "learned" ? "border-ok" : item.tone === "recall" ? "border-accent-text" : item.tone === "grounding" ? "border-warn" : "border-line-strong")}>
        <p className={cx("text-xs font-medium", item.tone === "grounding" ? "text-warn" : "text-fg2")}>{EVENT_LABEL[item.tone]}</p>
        {recalled.length > 0 ? (
          <>
            {recalled.map((line, i) => <p key={i} className="mt-0.5 text-sm break-words text-fg2">{line}</p>)}
            <Disclosure className="mt-1.5" summary={<span className="text-xs">What the agent was shown</span>}>
              <p className="text-[13px] whitespace-pre-wrap break-words text-muted">{item.text}</p>
            </Disclosure>
          </>
        ) : <p className="mt-0.5 text-sm whitespace-pre-wrap break-words text-fg2">{item.text}</p>}
      </div>
    );
  } else if (item.kind === "plan") {
    body = <PlanRow id={item.approvalId} />;
  } else if (item.kind === "host") {
    body = <HostRequestRow request={item.request} />;
  } else if (item.kind === "report") {
    body = <ReportRow report={item.report} />;
  } else if (item.kind === "chart") {
    body = <Chart chart={item.chart} query />;
  } else if (item.kind === "error") {
    body = (
      <div role="alert" className="pane flex flex-wrap items-start gap-2.5 rounded-xl border border-line-strong bg-surface px-3.5 py-2.5 text-sm">
        <AlertCircle size={15} className="mt-[3px] shrink-0 text-danger" aria-hidden />
        <p className="min-w-0 flex-1 break-words text-danger">{item.text}</p>
        {tail && !busy && <Button size="sm" onClick={() => void retryLast()}><RotateCcw size={13} aria-hidden />Try again</Button>}
      </div>
    );
  } else {
    body = <p className="-mt-1 font-mono text-[11.5px] text-muted tabular-nums">{item.text}</p>;
  }
  return item.fresh
    ? <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, ease: EASE }}>{body}</motion.div>
    : <div>{body}</div>;
});

/* What was typed and not sent, per chat, for as long as the page is open. */
const drafts = new Map<string, string>();

function Composer({ width }: { width: string }) {
  const { streaming, send, stop, current, profile } = useStore();
  const role = useProfileOf(profile);
  const place = current ?? "new";
  const [text, setText] = useState(() => drafts.get(place) ?? "");
  const ref = useRef<HTMLTextAreaElement>(null);
  const shown = useRef(place);
  if (shown.current !== place) {            // another chat was opened: its own draft, not this one's
    shown.current = place;
    setText(drafts.get(place) ?? "");
  }
  useEffect(() => { if (text) drafts.set(place, text); else drafts.delete(place); }, [text, place]);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 200)}px`;
  }, [text]);
  useEffect(() => { if (!streaming) ref.current?.focus(); }, [streaming, place]);
  const submit = (e?: FormEvent) => {
    e?.preventDefault();
    const message = text.trim();
    if (!message || streaming) return;
    setText("");
    drafts.delete(place);
    void send(message);
  };
  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); submit(); }
  };
  return (
    <form onSubmit={submit} className={cx("mx-auto w-full px-6 pb-5", width)}>
      <div className="blurred pane flex items-end gap-2 rounded-2xl border border-line-strong bg-surface py-2 pr-2 pl-4 transition-colors duration-200 ease-out focus-within:border-accent-text">
        <textarea ref={ref} rows={1} value={text} onChange={(e) => setText(e.target.value)} onKeyDown={onKey} aria-label="Message"
          placeholder={role ? `Ask the ${role.title}` : "Ask about a host, a cluster, a CVE"}
          className="max-h-[200px] min-h-8 flex-1 resize-none bg-transparent py-1.5 text-[14.5px] leading-[22px] outline-none placeholder:text-muted" />
        {streaming ? (
          <button type="button" onClick={stop} aria-label="Stop" title="Stop"
            className="grid size-8 shrink-0 place-items-center rounded-lg border border-line-strong text-fg transition-colors duration-150 ease-out hover:bg-hover active:scale-[0.97]">
            <Square size={13} fill="currentColor" aria-hidden />
          </button>
        ) : (
          <button type="submit" aria-label="Send" title="Send" disabled={!text.trim()}
            className="grid size-8 shrink-0 place-items-center rounded-lg bg-accent text-accent-fg transition-[filter,opacity,transform] duration-150 ease-out hover:brightness-110 active:scale-[0.97] disabled:opacity-40">
            <ArrowUp size={16} aria-hidden />
          </button>
        )}
      </div>
      <p className="mt-2 text-center text-xs text-muted">Enter to send, Shift+Enter for a new line. The agent reads on its own and asks before it changes anything. It can be wrong: check the evidence it shows</p>
    </form>
  );
}

function Title() {
  const { title, current, renameSession, toast } = useStore();
  const [editing, setEditing] = useState(false);
  if (!current) return <h1 className="min-w-0 flex-1 truncate text-[15px] font-medium">{title}</h1>;
  if (editing) {
    return (
      <RenameInput value={title} label="Chat name" className="h-8 flex-1 text-[15px] font-medium"
        onDone={(next) => {
          setEditing(false);
          const name = next?.trim();
          if (name && name !== title) void renameSession(current, name).catch((err) => toast((err as Error).message, true));
        }} />
    );
  }
  return (
    <h1 className="flex min-w-0 flex-1 text-[15px] font-medium">
      <button type="button" onClick={() => setEditing(true)} title="Rename this chat"
        className="group/title -mx-2 inline-flex h-8 min-w-0 items-center gap-2 rounded-md px-2 text-left transition-colors duration-150 ease-out hover:bg-hover">
        <span className="truncate">{title}</span>
        <Pencil size={13} aria-hidden className="shrink-0 text-muted opacity-0 transition-opacity duration-150 ease-out group-hover/title:opacity-100 group-focus-visible/title:opacity-100" />
      </button>
    </h1>
  );
}

/* What the agent is doing, while it works: a tool's own label, or words that change every few seconds while the model
   thinks, and how long the turn has taken so far. */
function Working({ label }: { label: string }) {
  const words = useMemo(() => workingWords(label), [label]);
  const [index, setIndex] = useState(0);
  const [start] = useState(() => Date.now());
  const [now, setNow] = useState(start);
  useEffect(() => { setIndex(0); }, [words]);
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  useEffect(() => {
    if (words.length < 2) return;
    const timer = setInterval(() => setIndex((i) => (i + 1) % words.length), 2800);
    return () => clearInterval(timer);
  }, [words]);
  const seconds = Math.floor((now - start) / 1000);
  const word = words[index % words.length];
  return (
    <div className="flex items-center gap-2 py-1 text-sm" role="status" aria-live="polite" aria-label={word}>
      <Sparkle size={14} strokeWidth={1.75} className="breathe shrink-0 text-accent-text" aria-hidden />
      <AnimatePresence mode="wait" initial={false}>
        <motion.span key={word} initial={{ opacity: 0, y: 4 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0, y: -4 }}
          transition={{ duration: 0.2, ease: EASE }} className="shimmer font-medium">{word}…</motion.span>
      </AnimatePresence>
      {seconds >= 2 && <span className="font-mono text-xs text-muted tabular-nums">{seconds}s</span>}
    </div>
  );
}

export function Chat() {
  const { items, current, streaming, working, status, approvals, suggestions, panelOpen, open, set, send } = useStore();
  const box = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  const [away, setAway] = useState(false);       // scrolled up from the latest message
  const waiting = approvals.filter((a) => a.status === "pending").length;
  const turns = useMemo(() => turnsOf(items), [items]);
  const width = items.length === 0 ? "max-w-[1180px]" : "max-w-[1080px]";

  const toEnd = (smooth = false) => {
    const el = box.current;
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: smooth ? "smooth" : "auto" });
  };
  useLayoutEffect(() => { stick.current = true; setAway(false); }, [current]);
  useLayoutEffect(() => { if (streaming) stick.current = true; }, [streaming]);    // a new turn: follow it
  useLayoutEffect(() => { if (stick.current) toEnd(); }, [items, working, current, suggestions]);
  useEffect(() => { document.title = waiting ? `(${waiting}) KernelAgent` : "KernelAgent"; }, [waiting]);

  return (
    <section className="flex min-h-0 min-w-0 flex-1 flex-col">
      <header className="blurred relative z-20 flex h-14 shrink-0 items-center gap-3 border-b border-line bg-side px-4 lg:px-6">
        <IconButton label="Show chats" className="lg:hidden" onClick={() => set({ navOpen: true })}><Menu size={17} aria-hidden /></IconButton>
        <Title key={current ?? "new"} />
        <RoleMenu className="shrink-0" />
        {status?.llm
          ? <span className="hidden truncate font-mono text-xs text-muted sm:block">{status.llm.model}</span>
          : status && <button type="button" onClick={() => open({ name: "settings", tab: "model" })} className="text-sm text-warn underline-offset-4 hover:underline">No model connected</button>}
        <Button size="sm" aria-expanded={panelOpen} onClick={() => set({ panelOpen: !panelOpen })}>
          Approvals{waiting > 0 && <span className="font-mono text-warn tabular-nums">{waiting}</span>}
        </Button>
      </header>

      <div className="relative flex min-h-0 flex-1 flex-col">
        <div ref={box} className="flex min-h-0 flex-1 flex-col overflow-y-auto"
          onScroll={(e) => {
            const el = e.currentTarget;
            const gap = el.scrollHeight - el.scrollTop - el.clientHeight;
            stick.current = gap < 80;
            setAway(gap > 240);
          }}>
          <div key={current ?? "new"} className={cx("mx-auto flex w-full flex-1 flex-col gap-3 px-6 py-6", width)}>
            {items.length === 0 ? <Start /> : items.map((item, i) => (
              // A proposal is shown by its plan card; the tool row above it would only repeat the title.
              item.kind === "tool" && item.state === "done" && items[i + 1]?.kind === "plan" ? null :
              <Row key={item.key} item={item} mid={turns[i].mid} question={turns[i].question} answer={turns[i].answer}
                last={turns[i].last} tail={i === items.length - 1} busy={streaming} />
            ))}
            {streaming && <Working label={working} />}
            {!streaming && items.length > 0 && suggestions.length > 0 && (
              <motion.div initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, ease: EASE }}
                className="flex flex-col items-start gap-1.5 pt-1" aria-label="Suggested next messages">
                {suggestions.map((text) => (
                  <button key={text} type="button" onClick={() => void send(text)}
                    className="flex max-w-full items-start gap-2 rounded-xl border border-line bg-surface px-3 py-1.5 text-left text-sm text-fg2 transition-colors duration-150 ease-out hover:border-line-strong hover:bg-raised hover:text-fg">
                    <CornerDownRight size={14} aria-hidden className="mt-[3px] shrink-0 text-muted" />
                    <span className="min-w-0 break-words">{text}</span>
                  </button>
                ))}
              </motion.div>
            )}
          </div>
        </div>
        {away && (
          <button type="button" aria-label="Go to the latest message" title="Go to the latest message" onClick={() => { stick.current = true; toEnd(true); }}
            className="popover absolute bottom-3 left-1/2 grid size-8 -translate-x-1/2 place-items-center rounded-full text-fg2 transition-colors duration-150 ease-out hover:text-fg">
            <ArrowDown size={15} aria-hidden />
          </button>
        )}
      </div>

      <Composer width={width} />
    </section>
  );
}
