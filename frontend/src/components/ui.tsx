import { AnimatePresence, motion } from "framer-motion";
import { Check, ChevronRight, Copy, Loader2 } from "lucide-react";
import { cloneElement, useEffect, useId, useRef, useState, type ButtonHTMLAttributes, type ReactElement, type ReactNode, type Ref } from "react";
import { createPortal } from "react-dom";
import { useStore } from "../lib/store";
import { tone as toneOf, words } from "../lib/format";

/* One easing curve and three durations for the whole interface. */
export const EASE = [0.22, 1, 0.36, 1] as const;
export const FAST = 0.15, BASE = 0.2, SLOW = 0.4;
export const rise = { initial: { opacity: 0, y: 8 }, animate: { opacity: 1, y: 0 }, transition: { duration: SLOW, ease: EASE } };
export const fade = { initial: { opacity: 0 }, animate: { opacity: 1 }, exit: { opacity: 0 }, transition: { duration: BASE, ease: EASE } };

export const cx = (...parts: (string | false | null | undefined)[]) => parts.filter(Boolean).join(" ");

export const logoUrl = `${import.meta.env.BASE_URL}logo.png`;

export function Logo({ size = 24, withName = true }: { size?: number; withName?: boolean }) {
  return (
    <span className="inline-flex items-center gap-2.5">
      <img src={logoUrl} alt="" width={size} height={size} className="block shrink-0" />
      {withName && (
        <span className="text-[18px] font-extrabold leading-6 tracking-[-0.02em]">
          <span className="text-fg">Kernel</span>
          <span className="text-accent-text">Agent</span>
        </span>
      )}
    </span>
  );
}

type Variant = "primary" | "secondary" | "ghost" | "danger";
type Size = "sm" | "md" | "lg";
const VARIANTS: Record<Variant, string> = {
  primary: "bg-accent text-accent-fg hover:brightness-110 font-medium",
  secondary: "bg-raised text-fg border border-line-strong hover:bg-hover",
  ghost: "text-fg2 hover:bg-hover hover:text-fg",
  danger: "text-danger border border-line-strong hover:bg-hover",
};
const SIZES: Record<Size, string> = {
  sm: "h-7 px-2.5 text-sm rounded-md gap-1.5",
  md: "h-9 px-3.5 rounded-lg gap-2",
  lg: "h-11 px-5 text-[15px] rounded-lg gap-2",
};

export function Button({ variant = "secondary", size = "md", busy, className, children, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: Size; busy?: boolean; ref?: Ref<HTMLButtonElement> }) {
  return (
    <button type="button" {...rest} disabled={rest.disabled || busy}
      className={cx("inline-flex shrink-0 items-center justify-center whitespace-nowrap select-none",
        "transition-[background-color,border-color,color,filter,transform] duration-150 ease-out active:scale-[0.98]",
        "disabled:opacity-50 disabled:pointer-events-none", VARIANTS[variant], SIZES[size], className)}>
      {busy && <Loader2 size={15} className="animate-spin" aria-hidden />}
      {children}
    </button>
  );
}

export function IconButton({ label, children, className, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button type="button" aria-label={label} title={label} {...rest}
      className={cx("inline-grid size-8 shrink-0 place-items-center rounded-lg text-fg2 transition-colors duration-150 ease-out",
        "hover:bg-hover hover:text-fg active:scale-[0.98]", className)}>
      {children}
    </button>
  );
}

/* A labelled control. The hint describes the control without becoming part of its name. */
export function Field({ label, hint, children, className }: { label: string; hint?: ReactNode; children: ReactElement<{ id?: string; "aria-describedby"?: string }>; className?: string }) {
  const id = useId();
  return (
    <div className={cx("grid content-start gap-1.5 text-sm", className)}>
      <label htmlFor={id} className="font-medium text-fg2">{label}</label>
      {cloneElement(children, { id, "aria-describedby": hint ? `${id}-hint` : undefined })}
      {hint && <p id={`${id}-hint`} className="text-xs text-muted">{hint}</p>}
    </div>
  );
}

export function Check2({ checked, onChange, children }: { checked: boolean; onChange: (value: boolean) => void; children: ReactNode }) {
  return (
    <label className="flex items-start gap-2.5 text-sm text-fg2">
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="mt-[3px] size-4 accent-[var(--accent)]" />
      <span>{children}</span>
    </label>
  );
}

/* A quiet status word: a small dot and text, no pill. */
export function Status({ value, label, live }: { value: string; label?: string; live?: boolean }) {
  const t = toneOf(value);
  const colour = { ok: "bg-ok", warn: "bg-warn", danger: "bg-danger", accent: "bg-accent-text", muted: "bg-muted" }[t];
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap text-xs text-fg2">
      <span className={cx("size-1.5 rounded-full", colour, live && "animate-pulse")} aria-hidden />
      {label ?? words(value)}
    </span>
  );
}

export function Card({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cx("pane rounded-2xl border border-line bg-surface p-5", className)}>{children}</div>;
}

/* The signature detail: a command is always host, prompt sign, command, in mono. */
export function Cmd({ host, prefix = "$", children, className }: { host?: string; prefix?: string; children: ReactNode; className?: string }) {
  return (
    <div className={cx("rounded-md border border-line bg-code px-2.5 py-1.5 font-mono text-[12.5px] leading-5 [overflow-wrap:anywhere] whitespace-pre-wrap", className)}>
      {host && <span className="text-muted">{host} </span>}
      <span className="text-muted select-none">{prefix} </span>
      {children}
    </div>
  );
}

export function Note({ state, children }: { state: "idle" | "busy" | "ok" | "bad"; children: ReactNode }) {
  if (!children) return null;
  return (
    <motion.p {...fade} role={state === "bad" ? "alert" : "status"}
      className={cx("mr-auto flex min-w-0 items-start gap-2 text-sm", state === "ok" && "text-ok", state === "bad" && "text-danger", (state === "busy" || state === "idle") && "text-fg2")}>
      {state === "busy" && <Loader2 size={15} className="mt-[3px] shrink-0 animate-spin" aria-hidden />}
      {state === "ok" && <Check size={15} className="mt-[3px] shrink-0" aria-hidden />}
      <span className="min-w-0 break-words">{children}</span>
    </motion.p>
  );
}

/* Run an action and keep its progress and outcome next to the button that started it. */
export function useAction() {
  const [state, setState] = useState<{ state: "idle" | "busy" | "ok" | "bad"; text: string }>({ state: "idle", text: "" });
  const run = async (fn: () => Promise<string | void>, working = "Working") => {
    setState({ state: "busy", text: working });
    try {
      const text = await fn();
      setState({ state: text ? "ok" : "idle", text: text || "" });
      return true;
    } catch (err) {
      setState({ state: "bad", text: (err as Error).message });
      return false;
    }
  };
  return { ...state, busy: state.state === "busy", run, clear: () => setState({ state: "idle", text: "" }) };
}

export async function copyText(text: string): Promise<void> {
  try {
    await navigator.clipboard.writeText(text);
  } catch {                                     // plain http from another machine: no clipboard API
    const area = document.createElement("textarea");
    area.value = text;
    area.style.cssText = "position:fixed;opacity:0";
    document.body.append(area);
    area.select();
    document.execCommand("copy");
    area.remove();
  }
}

/* Copy something and say so for a moment. `text` may be a function, for text that is read when asked for. */
export function useCopy(text: string | (() => string)) {
  const [copied, setCopied] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  const copy = async () => {
    await copyText(typeof text === "function" ? text() : text);
    setCopied(true);
    clearTimeout(timer.current);
    timer.current = setTimeout(() => setCopied(false), 1500);
  };
  return { copied, copy };
}

export function CopyButton({ text, children, variant = "secondary" }: { text: string; children: ReactNode; variant?: Variant }) {
  const { copied, copy } = useCopy(text);
  return (
    <Button size="sm" variant={variant} onClick={copy}>
      {copied ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
      {copied ? "Copied" : children}
    </Button>
  );
}

/* A small icon-only action, as under a chat message or in the corner of a code block. */
export function Act({ label, children, className, ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { label: string }) {
  return (
    <button type="button" aria-label={label} title={label} {...rest}
      className={cx("inline-grid size-7 shrink-0 place-items-center rounded-md text-muted transition-colors duration-150 ease-out",
        "hover:bg-hover hover:text-fg active:scale-[0.97] disabled:pointer-events-none disabled:opacity-40", className)}>
      {children}
    </button>
  );
}

export function CopyAct({ text, label = "Copy", className }: { text: string | (() => string); label?: string; className?: string }) {
  const { copied, copy } = useCopy(text);
  return (
    <Act label={copied ? "Copied" : label} onClick={copy} className={cx(copied && "text-ok hover:text-ok", className)}>
      {copied ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
    </Act>
  );
}

/* A name edited in place: Enter or leaving the field saves, Escape gives up. `onDone` gets the text, or null. */
export function RenameInput({ value, label, onDone, className }: { value: string; label: string; onDone: (next: string | null) => void; className?: string }) {
  const [text, setText] = useState(value);
  const finished = useRef(false);
  const finish = (next: string | null) => {
    if (finished.current) return;
    finished.current = true;
    onDone(next);
  };
  return (
    <input autoFocus aria-label={label} value={text} maxLength={120} onChange={(e) => setText(e.target.value)}
      onFocus={(e) => e.target.select()} onBlur={() => finish(text)}
      onKeyDown={(e) => {
        if (e.key === "Enter") { e.preventDefault(); finish(text); }
        else if (e.key === "Escape") { e.preventDefault(); finish(null); }
      }}
      className={cx("min-w-0 rounded-md border border-accent-text bg-surface px-2 outline-none", className)} />
  );
}

/* A section that opens in place. The chevron turns; the content fades in. */
export function Disclosure({ summary, children, defaultOpen = false, open: controlled, onToggle, className }:
  { summary: ReactNode; children: ReactNode; defaultOpen?: boolean; open?: boolean; onToggle?: (open: boolean) => void; className?: string }) {
  const [own, setOwn] = useState(defaultOpen);
  const open = controlled ?? own;
  const toggle = () => { setOwn(!open); onToggle?.(!open); };
  return (
    <div className={className}>
      <button type="button" onClick={toggle} aria-expanded={open}
        className="flex w-full items-center gap-2 rounded-md text-left text-sm text-fg2 transition-colors duration-150 ease-out hover:text-fg">
        <ChevronRight size={14} aria-hidden className={cx("shrink-0 transition-transform duration-150 ease-out", open && "rotate-90")} />
        <span className="min-w-0 flex-1">{summary}</span>
      </button>
      {open && <motion.div initial={{ opacity: 0, y: -4 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: BASE, ease: EASE }} className="pt-2">{children}</motion.div>}
    </div>
  );
}

export function Segmented<T extends string>({ value, options, onChange, label, fill }:
  { value: T; options: { value: T; label: string }[]; onChange: (value: T) => void; label: string; fill?: boolean }) {
  return (
    <div role="radiogroup" aria-label={label} className={cx("rounded-lg border border-line bg-page/60 p-0.5", fill ? "flex" : "inline-flex")}>
      {options.map((option) => (
        <button key={option.value} type="button" role="radio" aria-checked={option.value === value} onClick={() => onChange(option.value)}
          className={cx("h-7 rounded-md px-3 text-sm transition-colors duration-150 ease-out", fill && "flex-1",
            option.value === value ? "bg-raised text-fg shadow-[0_0_0_1px_var(--line-strong)]" : "text-muted hover:text-fg")}>
          {option.label}
        </button>
      ))}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="rounded-2xl border border-dashed border-line-strong bg-surface px-6 py-10 text-center">
      <p className="font-medium">{title}</p>
      {children && <p className="mx-auto mt-1 max-w-md text-sm text-muted">{children}</p>}
    </div>
  );
}

/* Modal used for confirmations and for the one place that needs a typed reason. */
export function AskDialog() {
  const ask = useStore((s) => s.ask);
  const [text, setText] = useState("");
  const confirmRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!ask) return;
    setText("");
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") ask.resolve(null); };
    window.addEventListener("keydown", onKey);
    if (!ask.input) confirmRef.current?.focus();
    return () => window.removeEventListener("keydown", onKey);
  }, [ask]);
  return (
    <AnimatePresence>
      {ask && (
        <motion.div {...fade} className="fixed inset-0 z-50 grid place-items-center bg-scrim p-4 backdrop-blur-sm" onMouseDown={(e) => { if (e.target === e.currentTarget) ask.resolve(null); }}>
          <motion.form role="dialog" aria-modal="true" aria-label={ask.title}
            initial={{ opacity: 0, y: 8, scale: 0.98 }} animate={{ opacity: 1, y: 0, scale: 1 }} exit={{ opacity: 0, y: 4 }}
            transition={{ duration: BASE, ease: EASE }}
            onSubmit={(e) => { e.preventDefault(); ask.resolve(ask.input ? text : "yes"); }}
            className="popover grid w-full max-w-md gap-4 rounded-2xl p-6">
            <div className="grid gap-1.5">
              <h2 className="text-lg font-semibold">{ask.title}</h2>
              {ask.body && <p className="text-sm text-fg2">{ask.body}</p>}
            </div>
            {ask.input && (
              <Field label={ask.input.label}>
                <input autoFocus className="control" value={text} placeholder={ask.input.placeholder} onChange={(e) => setText(e.target.value)} />
              </Field>
            )}
            <div className="flex justify-end gap-2">
              <Button onClick={() => ask.resolve(null)}>Cancel</Button>
              <Button ref={confirmRef} type="submit" variant={ask.danger ? "danger" : "primary"}>{ask.confirm}</Button>
            </div>
          </motion.form>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

export function Toasts() {
  const toasts = useStore((s) => s.toasts);
  return (
    <div className="pointer-events-none fixed bottom-5 left-1/2 z-50 grid -translate-x-1/2 gap-2" aria-live="polite">
      <AnimatePresence>
        {toasts.map((t) => (
          <motion.div key={t.id} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: BASE, ease: EASE }}
            className={cx("popover pointer-events-auto max-w-md rounded-xl px-3.5 py-2 text-sm", t.bad && "text-danger")}>
            {t.text}
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  );
}

export function PageHeader({ title, children, actions }: { title: string; children?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="flex flex-wrap items-start justify-between gap-4 md:flex-nowrap">
      <div className="min-w-0 max-w-2xl">
        <h1 className="text-[22px] font-semibold leading-7">{title}</h1>
        {children && <p className="mt-1.5 text-fg2">{children}</p>}
      </div>
      {actions}
    </div>
  );
}

/* A soft tooltip beside what is pointed at or focused. Drawn on the body, so no scrolling or blurred parent can
   clip it. It only repeats what the control already says to assistive technology, so it is hidden from it. */
export function Tip({ text, children, className }: { text: string; children: ReactNode; className?: string }) {
  const ref = useRef<HTMLSpanElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const [at, setAt] = useState<{ top: number; left: number } | null>(null);
  const hide = () => { clearTimeout(timer.current); setAt(null); };
  const show = () => {
    if (!matchMedia("(hover: hover)").matches) return;
    clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      const box = ref.current?.getBoundingClientRect();
      if (box) setAt({ top: box.top + box.height / 2, left: box.right + 8 });
    }, 450);
  };
  useEffect(() => () => clearTimeout(timer.current), []);
  return (
    <span ref={ref} className={cx("block min-w-0", className)} onPointerEnter={show} onPointerLeave={hide} onPointerDown={hide} onFocus={show} onBlur={hide}>
      {children}
      {at && createPortal(
        <motion.span aria-hidden initial={{ opacity: 0, x: -4 }} animate={{ opacity: 1, x: 0 }} transition={{ duration: FAST, ease: EASE }}
          style={{ top: at.top, left: at.left, translateY: "-50%" }}
          className="popover pointer-events-none fixed z-[60] max-w-[280px] rounded-lg px-2.5 py-1.5 text-xs break-words text-fg">
          {text}
        </motion.span>, document.body)}
    </span>
  );
}
