import { motion } from "framer-motion";
import { ArrowLeft, Menu, MessageSquare, Plus } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { Markdown } from "../components/Markdown";
import { Button, Card, Check2, Disclosure, EASE, Empty, Field, IconButton, Note, PageHeader, Segmented, Status, cx, useAction } from "../components/ui";
import { api, type Schedule, type ScheduleRun, type Schedules as Data } from "../lib/api";
import { ago } from "../lib/format";
import { useStore } from "../lib/store";
import { DAYS, REPEAT, cronOf, describe, moment, ownZone, repeatOf, showTime, wallClock, zones, type Every, type Repeat } from "../lib/when";
import { Access, ProfileIcon } from "./roles";
import { Pending, Rows, SectionTitle } from "./settings/shared";

/* Work the agent does at a time you chose, in a role you gave it. It reads and reports; a change it wants to make
   becomes a plan that waits for you. */

const EVERY: { value: Every; label: string }[] = [
  { value: "hour", label: "Every hour" }, { value: "day", label: "Every day" }, { value: "workday", label: "Monday to Friday" },
  { value: "week", label: "On chosen weekdays" }, { value: "month", label: "Every month" }, { value: "custom", label: "Cron expression" },
];
const OUTCOME: Record<string, string> = { running: "Running", done: "Reported", nothing: "Nothing to report", failed: "Failed", refused: "Refused", interrupted: "Interrupted" };
const BLANK = /<describe [^>]+>/;       // the part of a template only a person can fill in

const timing = (task: Schedule) => (task.cron ? describe(task.cron) : task.run_at ? `Once, ${showTime(task.run_at, task.timezone)}` : "");

function TaskForm({ data, task, onSaved, onCancel }: { data: Data; task?: Schedule; onSaved: () => void; onCancel: () => void }) {
  const me = useStore((s) => s.me);
  const profiles = useStore((s) => s.profiles);
  const open = useStore((s) => s.open);
  const zone = task?.timezone ?? me?.preferences.timezone ?? ownZone();
  const start = wallClock(task?.run_at ?? Date.now() / 1000 + 3600, zone);
  const [f, setF] = useState({
    name: task?.name ?? "", profile: task?.profile ?? "", role: task?.role ?? "", task: task?.task ?? "", once: task ? !task.cron : true, date: start.date, time: start.time,
    timezone: zone, channels: task?.channels ?? [], notify: task?.notify ?? "always" as const, enabled: task?.enabled ?? true,
  });
  const [repeat, setRepeat] = useState<Repeat>(task?.cron ? repeatOf(task.cron) : REPEAT);
  const set = (patch: Partial<typeof f>) => setF((old) => ({ ...old, ...patch }));
  const again = (patch: Partial<Repeat>) => setRepeat((old) => ({ ...old, ...patch, ...(patch.every === "custom" && !old.cron ? { cron: cronOf(old) } : {}) }));
  const action = useAction();
  const box = useRef<HTMLTextAreaElement>(null);
  const [template, setTemplate] = useState("");
  const chosen = profiles.find((p) => p.name === f.profile);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    const blank = f.task.match(BLANK);
    void action.run(async () => {
      if (blank) {
        box.current?.focus();
        box.current?.setSelectionRange(blank.index!, blank.index! + blank[0].length);
        throw new Error("Fill in the part in angle brackets first");
      }
      if (!f.once && repeat.every === "week" && !repeat.days.length) throw new Error("Choose at least one day");
      const body = {
        name: f.name, profile: f.profile, role: f.role, task: f.task, timezone: f.timezone, channels: f.channels, notify: f.notify, enabled: f.enabled,
        run_at: f.once ? moment(f.date, f.time, f.timezone) : null, cron: f.once ? "" : cronOf(repeat),
      };
      await (task ? api(`/api/schedules/${task.id}`, { method: "PUT", body }) : api("/api/schedules", { body }));
      onSaved();
    }, "Saving");
  };

  return (
    <form onSubmit={submit} className="grid gap-5">
      {!task && (
        <div className="grid gap-2">
          <p className="text-sm font-medium text-fg2">Start from a template</p>
          <div className="flex flex-wrap gap-2">
            {data.templates.map((t) => {
              const chosen = template === t.id;
              return (
                <button key={t.id} type="button" aria-pressed={chosen}
                  onClick={() => { setTemplate(t.id); set({ name: t.name, profile: profiles.some((p) => p.name === t.profile) ? t.profile : "", role: t.role, task: t.task, once: t.id === "rca" }); }}
                  className={cx("inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 text-sm transition-colors duration-150 ease-out", chosen ? "border-accent-text bg-raised text-fg" : "border-line-strong text-fg2 hover:bg-hover")}>
                  {t.profile && <ProfileIcon icon={profiles.find((p) => p.name === t.profile)?.icon} size={14} className="text-accent-text" />}
                  {t.name}
                </button>
              );
            })}
          </div>
        </div>
      )}
      <Field label="Name"><input className="control" required maxLength={80} value={f.name} placeholder="Monday health report" onChange={(e) => set({ name: e.target.value })} /></Field>
      <div className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)]">
        <Field label="Profile" hint={chosen ? chosen.description : "The role the agent plays: its instructions, runbooks and limits"}>
          <select className="control" value={f.profile} onChange={(e) => set({ profile: e.target.value })}>
            <option value="">None</option>
            {profiles.map((p) => <option key={p.name} value={p.name}>{p.title}{p.read_only ? " (read only)" : ""}</option>)}
            {f.profile && !chosen && <option value={f.profile}>{f.profile} (no longer exists)</option>}
          </select>
        </Field>
        <Field label="Extra instructions" hint="Added to the profile for this task: who the agent is, what to look after">
          <textarea className="control min-h-[64px]" maxLength={2000} value={f.role} placeholder="You are the SAP Basis administrator on duty." onChange={(e) => set({ role: e.target.value })} />
        </Field>
      </div>
      {chosen && <div className="-mt-2"><Access readOnly={chosen.read_only} /></div>}
      <Field label="Task" hint="What to find out or check, on which hosts, and what the report should say">
        <textarea ref={box} className="control min-h-[140px]" required minLength={3} maxLength={8000} value={f.task} onChange={(e) => set({ task: e.target.value })} />
      </Field>

      <div className="grid gap-3">
        <div><Segmented label="When" value={f.once ? "once" : "repeat"} onChange={(value) => set({ once: value === "once" })} options={[{ value: "once", label: "Once" }, { value: "repeat", label: "Repeatedly" }]} /></div>
        <div className="grid gap-4 sm:grid-cols-3">
          {f.once ? (
            <>
              <Field label="Date"><input className="control" type="date" required min={wallClock(Date.now() / 1000, f.timezone).date} value={f.date} onChange={(e) => set({ date: e.target.value })} /></Field>
              <Field label="Time"><input className="control" type="time" required value={f.time} onChange={(e) => set({ time: e.target.value })} /></Field>
            </>
          ) : (
            <>
              <Field label="How often">
                <select className="control" value={repeat.every} onChange={(e) => again({ every: e.target.value as Every })}>
                  {EVERY.map((every) => <option key={every.value} value={every.value}>{every.label}</option>)}
                </select>
              </Field>
              {repeat.every === "hour" ? (
                <Field label="Minute"><input className="control" type="number" required min={0} max={59} value={repeat.minute} onChange={(e) => again({ minute: Number(e.target.value) })} /></Field>
              ) : repeat.every === "custom" ? (
                <Field label="Expression" hint="Minute, hour, day of month, month, day of week">
                  <input className="control font-mono" required maxLength={100} value={repeat.cron} placeholder="0 6 1,15 * *" onChange={(e) => again({ cron: e.target.value })} />
                </Field>
              ) : <Field label="Time"><input className="control" type="time" required value={repeat.time} onChange={(e) => again({ time: e.target.value })} /></Field>}
            </>
          )}
          <Field label="Time zone">
            <select className="control" value={f.timezone} onChange={(e) => set({ timezone: e.target.value })}>{zones(f.timezone).map((z) => <option key={z}>{z}</option>)}</select>
          </Field>
        </div>
        {!f.once && repeat.every === "week" && (
          <div role="group" aria-label="Weekdays" className="flex flex-wrap gap-1.5">
            {[1, 2, 3, 4, 5, 6, 0].map((day) => {
              const on = repeat.days.includes(day);
              return (
                <button key={day} type="button" aria-pressed={on} onClick={() => again({ days: on ? repeat.days.filter((d) => d !== day) : [...repeat.days, day] })}
                  className={cx("h-8 rounded-md border px-3 text-sm transition-colors duration-150 ease-out", on ? "border-accent-text bg-raised text-fg" : "border-line-strong text-fg2 hover:bg-hover")}>
                  {DAYS[day].slice(0, 3)}
                </button>
              );
            })}
          </div>
        )}
        {!f.once && repeat.every === "month" && (
          <Field label="Day of the month" hint={repeat.date > 28 ? "Months without this day are left out" : undefined} className="max-w-[180px]">
            <input className="control" type="number" required min={1} max={31} value={repeat.date} onChange={(e) => again({ date: Number(e.target.value) })} />
          </Field>
        )}
      </div>

      <div className="grid gap-3">
        <p className="text-sm font-medium text-fg2">Send the report to</p>
        {data.channels.length > 0 ? (
          <div className="flex flex-wrap gap-x-6 gap-y-2">
            {data.channels.map((c) => (
              <Check2 key={c.id} checked={f.channels.includes(c.id)} onChange={(on) => set({ channels: on ? [...f.channels, c.id] : f.channels.filter((id) => id !== c.id) })}>
                {c.name} <span className="text-muted">({c.kind === "email" ? "email" : "Teams"})</span>
              </Check2>
            ))}
          </div>
        ) : (
          <p className="text-sm text-muted">There is no channel yet, so reports are only kept here. <button type="button" className="text-accent-text underline-offset-4 hover:underline" onClick={() => open({ name: "settings", tab: "channels" })}>Add an email address or Teams channel</button></p>
        )}
        {f.channels.length > 0 && (
          <div><Segmented label="When to send" value={f.notify} onChange={(notify) => set({ notify })} options={[{ value: "always", label: "Every time" }, { value: "findings", label: "Only with findings" }]} /></div>
        )}
      </div>
      <div className="flex flex-wrap items-center justify-end gap-2">
        <Note state={action.state}>{action.text}</Note>
        <Button onClick={onCancel}>Cancel</Button>
        <Button variant="primary" type="submit" busy={action.busy}>{task ? "Save" : "Schedule"}</Button>
      </div>
    </form>
  );
}

const lasted = (run: ScheduleRun) => {
  if (!run.finished_at) return "";
  const s = Math.max(1, Math.round(run.finished_at - run.started_at));
  return s < 60 ? `${s} s` : `${Math.round(s / 60)} min`;
};

function History({ task, onBack }: { task: Schedule; onBack: () => void }) {
  const { openSession, toast } = useStore();
  const [runs, setRuns] = useState<ScheduleRun[] | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => api<ScheduleRun[]>(`/api/schedules/${task.id}/runs`).then((list) => { setRuns(list); setError(""); }).catch((err) => setError((err as Error).message)), [task.id]);
  const running = runs?.some((r) => r.status === "running");
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => void load(), 4000);
    return () => clearInterval(timer);
  }, [running, load]);
  return (
    <>
      <button type="button" onClick={onBack} className="inline-flex items-center gap-1.5 justify-self-start text-sm text-fg2 transition-colors duration-150 ease-out hover:text-fg">
        <ArrowLeft size={15} strokeWidth={1.5} aria-hidden />All tasks
      </button>
      <PageHeader title={task.name}>{timing(task)}, {task.timezone}. The last 50 runs.</PageHeader>
      {!runs ? <Pending error={error} /> : runs.length === 0 ? <Empty title="It has not run yet" /> : (
        <Rows>
          {runs.map((run, i) => (
            <div key={run.id} className="grid gap-2 p-4">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                <p className="text-sm font-medium">{showTime(run.started_at, task.timezone)}</p>
                <Status value={run.status} label={OUTCOME[run.status]} live={run.status === "running"} />
                <span className="text-xs text-muted">{[run.trigger === "time" ? "" : "started by hand", lasted(run)].filter(Boolean).join(" · ")}</span>
                {run.chat_id && (
                  <Button size="sm" className="ml-auto" onClick={() => void openSession(run.chat_id!).catch(() => toast("That chat no longer exists", true))}>
                    <MessageSquare size={13} aria-hidden />Open the chat
                  </Button>
                )}
              </div>
              {run.error && <p role="alert" className="text-sm break-words text-danger">{run.error}</p>}
              {run.summary && <Disclosure defaultOpen={i === 0} summary="Report"><Markdown text={run.summary} className="text-sm" /></Disclosure>}
              {run.delivered?.length > 0 && (
                <p className="text-xs text-muted">{run.delivered.map((d, n) => <span key={n} className={d.ok ? "" : "text-danger"}>{n > 0 && " · "}{d.ok ? `Sent to ${d.channel}` : `Not sent to ${d.channel}: ${d.error}`}</span>)}</p>
              )}
            </div>
          ))}
        </Rows>
      )}
    </>
  );
}

function TaskRow({ task, channels, onEdit, onHistory, onChange }: { task: Schedule; channels: Data["channels"]; onEdit: () => void; onHistory: () => void; onChange: () => void }) {
  const confirm = useStore((s) => s.confirm);
  const role = useStore((s) => s.profiles.find((p) => p.name === task.profile));
  const action = useAction();
  const path = `/api/schedules/${task.id}`;
  const passed = !task.cron && !task.next_run;       // a task that ran once
  const toggle = () => void action.run(async () => {
    const { name, profile, role, task: text, run_at, cron, timezone, channels: to, notify } = task;
    await api(path, { method: "PUT", body: { name, profile, role, task: text, run_at, cron, timezone, channels: to, notify, enabled: !task.enabled } });
    onChange();
  });
  const remove = async () => {
    const yes = await confirm({ title: `Delete ${task.name}`, body: "The task and the record of its runs are removed. The chats with its reports stay.", confirm: "Delete", danger: true });
    if (yes !== null) await action.run(async () => { await api(path, { method: "DELETE" }); onChange(); });
  };
  const to = channels.filter((c) => task.channels.includes(c.id)).map((c) => c.name).join(", ");
  return (
    <div className="grid gap-2 p-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-2">
        <div className="min-w-0 flex-1 basis-64">
          <p className="flex flex-wrap items-center gap-x-2.5 gap-y-1 font-medium">
            {task.name}
            {task.profile && (
              <span className="inline-flex items-center gap-1 rounded-full bg-accent/12 px-2 py-0.5 text-[11.5px] font-medium text-accent-text ring-1 ring-inset ring-accent-text/20">
                <ProfileIcon icon={role?.icon} size={11} />{role?.title ?? task.profile}
              </span>
            )}
            {!task.enabled && !passed && <Status value="skipped" label="Paused" />}
            {task.last_status && <Status value={task.last_status} label={OUTCOME[task.last_status]} live={task.last_status === "running"} />}
          </p>
          <p className="mt-0.5 text-xs text-muted">
            {timing(task)}, {task.timezone}
            {task.next_run ? <> · next <span className="text-fg2">{showTime(task.next_run, task.timezone)}</span></> : ""}
            {task.last_run ? ` · last run ${ago(task.last_run)}` : ""}
            {to && ` · reports to ${to}`}
          </p>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <Button size="sm" busy={action.busy} disabled={task.last_status === "running"} onClick={() => void action.run(async () => { await api(`${path}/run`, { method: "POST" }); onChange(); return "Started. The report appears under Runs"; })}>Run now</Button>
          <Button size="sm" onClick={onHistory}>Runs</Button>
          <Button size="sm" onClick={onEdit}>Edit</Button>
          {!passed && <Button size="sm" onClick={toggle}>{task.enabled ? "Pause" : "Resume"}</Button>}
          <Button size="sm" variant="danger" onClick={() => void remove()}>Delete</Button>
        </div>
      </div>
      <Note state={action.state}>{action.text}</Note>
    </div>
  );
}

export function Schedules() {
  const set = useStore((s) => s.set);
  const [data, setData] = useState<Data | null>(null);
  const [error, setError] = useState("");
  const [view, setView] = useState<{ mode: "list" } | { mode: "edit"; task?: Schedule } | { mode: "runs"; task: Schedule }>({ mode: "list" });
  const load = useCallback(() => api<Data>("/api/schedules").then((next) => { setData(next); setError(""); }).catch((err) => setError((err as Error).message)), []);
  const busy = data?.schedules.some((t) => t.last_status === "running");
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {                         // a task can start on its own while the page is open
    if (view.mode !== "list") return;
    const timer = setInterval(() => void load(), busy ? 4000 : 20000);
    return () => clearInterval(timer);
  }, [busy, load, view.mode]);

  const list = () => { setView({ mode: "list" }); void load(); };
  const body = !data ? <Pending error={error} />
    : view.mode === "runs" ? <History task={view.task} onBack={list} />
    : view.mode === "edit" ? (
      <>
        <PageHeader title={view.task ? `Edit ${view.task.name}` : "New task"}>
          The agent does this on its own, in the role you give it, and reads only. If something should be changed, it writes a plan that waits for approval.
        </PageHeader>
        <Card><TaskForm data={data} task={view.task} onSaved={list} onCancel={list} /></Card>
      </>
    ) : (
      <>
        <PageHeader title="Scheduled tasks" actions={<Button variant="primary" onClick={() => setView({ mode: "edit" })}><Plus size={16} strokeWidth={1.5} aria-hidden />New task</Button>}>
          Give the agent a role and a time: a root cause analysis tonight, a health report every morning. It works on its own, reports here and to the channels you choose, and changes nothing without approval.
        </PageHeader>
        {!data.running && <p className="text-sm text-warn">The scheduler is switched off (KERNELAGENT_SCHEDULER), so nothing starts by itself.</p>}
        {data.schedules.length === 0 ? (
          <Empty title="Nothing is scheduled">Start from a template such as root cause analysis or fleet health, or write your own.</Empty>
        ) : (
          <div className="grid gap-3">
            <SectionTitle>{data.schedules.length === 1 ? "1 task" : `${data.schedules.length} tasks`}</SectionTitle>
            <Rows>{data.schedules.map((t) => <TaskRow key={t.id} task={t} channels={data.channels} onEdit={() => setView({ mode: "edit", task: t })} onHistory={() => setView({ mode: "runs", task: t })} onChange={() => void load()} />)}</Rows>
          </div>
        )}
      </>
    );
  return (
    <section className="flex min-h-0 min-w-0 flex-1 flex-col">
      <header className="blurred flex h-14 shrink-0 items-center gap-3 border-b border-line bg-side px-4 lg:hidden">
        <IconButton label="Show navigation" onClick={() => set({ navOpen: true })}><Menu size={17} aria-hidden /></IconButton>
        <p className="text-[15px] font-medium">Scheduled tasks</p>
      </header>
      <div className="min-h-0 flex-1 overflow-y-auto">
        <motion.div key={view.mode} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, ease: EASE }}
          className="mx-auto grid w-full max-w-[1120px] grid-cols-[minmax(0,1fr)] content-start gap-5 px-5 py-7 lg:px-10">{body}</motion.div>
      </div>
    </section>
  );
}
