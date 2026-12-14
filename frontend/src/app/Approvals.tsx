import { AnimatePresence, motion } from "framer-motion";
import { History, Loader2, ShieldCheck, TriangleAlert, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Markdown } from "../components/Markdown";
import { Button, Check2, Cmd, Disclosure, EASE, IconButton, Segmented, Status, cx, fade } from "../components/ui";
import type { Approval, CommandResult, HostRun, Plan } from "../lib/api";
import { ago, canRollBack, isActive, plural, words } from "../lib/format";
import { useStore } from "../lib/store";

function Output({ label, res }: { label: string; res?: CommandResult | null }) {
  if (!res) return null;
  const text = [res.error, res.stdout, res.stderr && `--- stderr ---\n${res.stderr}`].filter(Boolean).join("\n").trim();
  return (
    <Disclosure summary={<span className="font-mono text-xs">{label}: exit {res.exit ?? "–"}{res.timed_out ? " (timed out)" : ""}</span>}>
      <pre className="max-h-60 overflow-auto rounded-md border border-line bg-code px-2.5 py-2 text-[12px] leading-5 whitespace-pre-wrap text-fg2">{text || "(no output)"}</pre>
    </Disclosure>
  );
}

const Warn = ({ children }: { children: ReactNode }) => (
  <p className="flex items-start gap-2 text-sm text-warn"><TriangleAlert size={14} className="mt-[3px] shrink-0" aria-hidden /><span className="min-w-0 break-words">{children}</span></p>
);

function HostResult({ name, run, plan }: { name: string; run: HostRun; plan: Plan }) {
  const rollback = run.rollback;
  return (
    <div className="grid gap-2 rounded-lg border border-line bg-page p-3">
      <div className="flex items-center justify-between gap-3">
        <span className="font-mono text-[13px]">{name}</span>
        <Status value={run.status} live={run.status === "running"} />
      </div>
      {run.error && <Warn>{run.error}</Warn>}
      {run.snapshot && (
        <p className="text-xs text-muted">
          {run.snapshot.pre != null
            ? `Snapper snapshots: pre ${run.snapshot.pre}${run.snapshot.post != null ? `, post ${run.snapshot.post}` : ""}`
            : `No snapshot: ${run.snapshot.error || "unavailable"}`}
        </p>
      )}
      <Output label="Pre-check" res={run.precheck} />
      {run.steps?.some((s) => s.status !== "pending") && (
        <ol className="grid gap-2">
          {run.steps.map((step, i) => (
            <li key={i} className="grid gap-1">
              <div className="flex items-baseline justify-between gap-3 text-sm">
                <span className="min-w-0"><span className="font-mono text-xs text-muted tabular-nums">{i + 1} </span>{step.title}</span>
                <Status value={step.status} live={step.status === "running"} />
              </div>
              <Output label="Command" res={step.command} />
              <Output label="Verify" res={step.verify} />
              {step.status === "failed" && plan.steps[i] && <Cmd host={name}>{plan.steps[i].command}</Cmd>}
            </li>
          ))}
        </ol>
      )}
      {rollback && (
        <>
          <p className={cx("text-sm", rollback.ok ? "text-fg2" : "text-warn")}>
            Rollback ({rollback.trigger}) {rollback.ok ? "completed" : rollback.finished_at ? "did not complete" : "running"}
          </p>
          {(rollback.actions || []).map((action, i) => <Output key={i} label={action.label || "Action"} res={action} />)}
        </>
      )}
    </div>
  );
}

function PlanBody({ approval }: { approval: Approval }) {
  const plan = approval.plan;
  const refs = (plan.doc_refs || []).filter((url) => /^https?:\/\//.test(url));
  const runs = Object.entries(approval.result?.hosts || {}).filter(([, run]) => run.status !== "pending");
  return (
    <div className="grid gap-3">
      <Markdown text={plan.summary} className="text-sm text-fg2" />
      {(plan.risk_reasons || []).length > 0 && <Warn>Why {approval.risk} risk: {plan.risk_reasons!.join("; ")}</Warn>}
      {plan.precheck_command && <Cmd prefix="pre-check $">{plan.precheck_command}</Cmd>}
      <ol className="grid gap-3">
        {plan.steps.map((step, i) => {
          const backups = step.backup_paths || [];
          return (
            <li key={i} className="grid gap-1.5">
              <p className="text-sm"><span className="font-mono text-xs text-muted tabular-nums">{i + 1} </span>{step.title}</p>
              <Cmd>{step.command}</Cmd>
              {step.verify_command && <Cmd prefix="verify $">{step.verify_command}</Cmd>}
              {step.rollback_command && <Cmd prefix="undo $">{step.rollback_command}</Cmd>}
              {backups.length > 0 && <p className="text-xs text-muted">Backed up first: <span className="font-mono">{backups.join(", ")}</span></p>}
              {!step.rollback_command && backups.length === 0 && plan.snapshot === "none" && <Warn>This step has no rollback</Warn>}
            </li>
          );
        })}
      </ol>
      <p className="text-xs text-muted">
        Snapshot: {words(plan.snapshot)} · on failure: {plan.auto_rollback ? "roll the host back automatically" : "stop without rollback"}
      </p>
      {refs.length > 0 && (
        <p className="text-xs text-muted">
          Documentation: {refs.map((url, i) => {
            const u = new URL(url);
            return <span key={url}>{i > 0 && ", "}<a className="text-accent-text underline-offset-4 hover:underline" href={url} target="_blank" rel="noopener noreferrer">{u.hostname + u.pathname.slice(0, 40)}</a></span>;
          })}
        </p>
      )}
      {runs.map(([name, run]) => <HostResult key={name} name={name} run={run} plan={plan} />)}
    </div>
  );
}

/* One plan, with the buttons that decide it. `inline` is the copy in the chat where it was proposed: the same
   card and the same rules, without the drawer's focus ring and list animation. */
export function ApprovalCard({ approval, inline = false }: { approval: Approval; inline?: boolean }) {
  const { focus, decide, confirm } = useStore();
  const plan = approval.plan;
  const pending = approval.status === "pending";
  const mayDecide = approval.may_decide !== false;
  const active = isActive(approval);
  const focused = !inline && focus === approval.id;
  const [open, setOpen] = useState(pending || active || focused);
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState("");
  const ref = useRef<HTMLElement>(null);

  useEffect(() => { if (active) setOpen(true); }, [active]);
  useEffect(() => {
    if (!focused) return;
    setOpen(true);
    ref.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [focused]);

  const act = async (action: "approve" | "reject" | "rollback") => {
    let body = {};
    if (action === "reject") {
      const note = await confirm({ title: "Reject this plan", body: "The agent is told the reason and can propose something else.", confirm: "Reject plan", danger: true,
        input: { label: "Reason", placeholder: "Not during business hours" } });
      if (note === null) return;
      body = { note };
    } else if (action === "approve") {
      body = { acknowledge_risk: ack };
    } else {
      const yes = await confirm({ title: "Roll back this plan", body: `This undoes the applied steps of "${approval.title}" on ${plan.hosts.join(", ")}.`, confirm: "Roll back", danger: true });
      if (yes === null) return;
    }
    setBusy(action);
    setOpen(true);
    await decide(approval, action, body);
    setBusy("");
  };

  return (
    <motion.article ref={ref} layout={inline ? false : "position"} initial={inline ? false : { opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.3, ease: EASE }}
      aria-label={`Plan: ${approval.title}`}
      className={cx("pane grid shrink-0 gap-3 rounded-2xl border bg-surface p-4", focused ? "border-accent-text" : pending ? "border-line-strong" : "border-line")}>
      <div className="grid gap-1.5">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <Status value={approval.risk} label={`${approval.risk} risk`} />
          <Status value={approval.status} live={active} />
          <span className="ml-auto font-mono text-[11.5px] text-muted">{approval.id} · {ago(approval.created_at)}</span>
        </div>
        <h3 className="text-[15px] font-medium leading-[22px]">{approval.title}</h3>
        <p className="text-xs text-muted">
          <span className="font-mono">{plan.hosts.join(", ")}</span>{plan.hosts.length > 1 && " · one at a time"}
          {plan.skill && <> · runbook {plan.skill}</>}
          {approval.requested_by && <> · asked for by {approval.requested_by}</>}
          {approval.decided_by && <> · {approval.status === "rejected" ? "rejected" : "approved"} by {approval.decided_by}</>}
        </p>
        {approval.note && <Warn>{approval.note}</Warn>}
      </div>

      <Disclosure summary="Plan and results" open={open} onToggle={setOpen}><PlanBody approval={approval} /></Disclosure>

      {pending && !mayDecide && (
        <p className="text-sm text-fg2">{approval.risk === "high" ? "An administrator decides on a plan with high risk." : "An operator or administrator decides on this plan."}</p>
      )}
      {pending && mayDecide && approval.risk === "high" && (
        <Check2 checked={ack} onChange={setAck}>I have read the commands and accept that this plan is high risk</Check2>
      )}
      {pending && mayDecide && (
        <div className="flex flex-wrap justify-end gap-2">
          <Button onClick={() => void act("reject")} busy={busy === "reject"}>Reject</Button>
          <Button variant="primary" onClick={() => void act("approve")} busy={busy === "approve"} disabled={approval.risk === "high" && !ack}>
            Approve and run on {plural(plan.hosts.length, "host")}
          </Button>
        </div>
      )}
      {!pending && active && (
        <p className="flex items-center gap-2 text-sm text-fg2" role="status">
          <Loader2 size={14} className="animate-spin" aria-hidden />{approval.status === "executing" ? "Running" : "Rolling back"}
        </p>
      )}
      {!pending && !active && mayDecide && canRollBack(approval) && (
        <div className="flex justify-end"><Button variant="danger" onClick={() => void act("rollback")} busy={busy === "rollback"}>Roll back</Button></div>
      )}
    </motion.article>
  );
}

/* Every plan, across chats, in a drawer. A plan is decided in the chat that proposed it; this is the overview
   and the history. */
export function Approvals() {
  const { approvals, approvalTab, panelOpen, set } = useStore();
  const waiting = approvals.filter((a) => a.status === "pending" || isActive(a));
  // A plan that finishes while you watch stays in view until you switch tabs, so its result is not lost.
  const seen = useRef(new Set<string>());
  waiting.forEach((a) => seen.current.add(a.id));
  const shown = approvalTab === "pending" ? approvals.filter((a) => seen.current.has(a.id)) : approvals;
  const switchTab = (tab: "pending" | "all") => { seen.current = new Set(); set({ approvalTab: tab }); };

  useEffect(() => {
    if (!panelOpen) return;
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape" && !useStore.getState().ask) set({ panelOpen: false }); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [panelOpen, set]);

  const Glyph = approvalTab === "pending" ? ShieldCheck : History;
  return (
    <>
      <AnimatePresence>
        {panelOpen && <motion.div {...fade} className="fixed inset-0 z-30 bg-scrim xl:hidden" onClick={() => set({ panelOpen: false })} />}
      </AnimatePresence>
      {/* Over the page on narrow screens; a column of its own on wide ones, so it never covers the chat or its input. */}
      <aside aria-label="Approvals"
        className={cx("blurred fixed inset-y-0 right-0 z-40 flex w-full max-w-[440px] flex-col overflow-hidden border-l border-line bg-side transition-[transform,width,visibility] duration-300 ease-out xl:static xl:z-auto xl:max-w-none xl:shrink-0 xl:translate-x-0",
          panelOpen ? "translate-x-0 xl:w-80 2xl:w-96" : "invisible translate-x-full xl:w-0 xl:border-l-0")}>
        <div className="flex h-full min-h-0 w-full flex-col xl:w-80 2xl:w-96">
          <header className="flex h-14 shrink-0 items-center gap-3 border-b border-line px-4">
            <h2 className="flex-1 text-[15px] font-medium">Approvals</h2>
            <IconButton label="Close" onClick={() => set({ panelOpen: false })}><X size={16} aria-hidden /></IconButton>
          </header>
          <div className="px-4 pt-3">
            <Segmented fill label="Which plans to show" value={approvalTab} onChange={switchTab}
              options={[{ value: "pending", label: `Waiting (${waiting.length})` }, { value: "all", label: "History" }]} />
          </div>
          <div className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-4">
            <AnimatePresence initial={false} mode="popLayout">
              {shown.map((approval) => <ApprovalCard key={approval.id} approval={approval} />)}
            </AnimatePresence>
            {shown.length === 0 && (
              <motion.div key={approvalTab} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.3, ease: EASE }}
                className="m-auto grid justify-items-center px-3 py-10 text-center">
                <span className="pane grid size-16 place-items-center rounded-2xl border border-line-strong bg-surface text-accent-text">
                  <Glyph size={30} strokeWidth={1.5} aria-hidden />
                </span>
                <p className="mt-4 text-[15px] font-medium">{approvalTab === "pending" ? "No pending approvals" : "No plans yet"}</p>
                <p className="mx-auto mt-1.5 max-w-[260px] text-sm text-muted">
                  {approvalTab === "pending" ? "When the agent proposes a change to a host, its plan appears in the chat and here, with every command it would run" : "Plans you approve or reject are kept here with their results"}
                </p>
              </motion.div>
            )}
          </div>
        </div>
      </aside>
    </>
  );
}
