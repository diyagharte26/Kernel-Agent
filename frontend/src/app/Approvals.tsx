import { AnimatePresence, motion } from "framer-motion";
import { Check, CircleDashed, History, Loader2, ShieldCheck, TriangleAlert, X } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { Markdown } from "../components/Markdown";
import { Button, Check2, Cmd, Disclosure, EASE, IconButton, Segmented, Status, cx, fade } from "../components/ui";
import type { ActionOutcome, Approval, CommandResult, HostRun, Plan, PlanStep } from "../lib/api";
import { ago, canRollBack, isActive, plural, words } from "../lib/format";
import { useStore } from "../lib/store";

const Warn = ({ children }: { children: ReactNode }) => (
  <p className="flex items-start gap-2 text-sm text-warn"><TriangleAlert size={14} className="mt-[3px] shrink-0" aria-hidden /><span className="min-w-0 break-words">{children}</span></p>
);

const Pre = ({ children }: { children: ReactNode }) => (
  <pre className="max-h-72 overflow-auto rounded-md border border-line bg-code px-2.5 py-2 font-mono text-[12px] leading-5 whitespace-pre-wrap text-fg2">{children}</pre>
);

const Label = ({ children }: { children: ReactNode }) => (
  <p className="text-[11px] font-medium tracking-wide text-muted uppercase">{children}</p>
);

/* Output of a command or an API call, folded. Nothing to show and nothing wrong: nothing is shown. */
function Output({ label, res, api = false }: { label: string; res?: CommandResult | null; api?: boolean }) {
  if (!res) return null;
  const stderr = res.stderr && res.stderr !== res.error ? res.stderr : "";
  const text = [res.error, res.stdout, stderr && (res.stdout ? `--- stderr ---\n${stderr}` : stderr)].filter(Boolean).join("\n").trim();
  const failed = res.exit !== 0 && res.exit != null;
  if (!text && !failed && !res.timed_out) return null;
  const status = res.timed_out ? " · timed out" : !api && res.exit != null ? ` · exit ${res.exit}` : api && failed ? " · failed" : "";
  return (
    <Disclosure defaultOpen={failed} summary={<span className={cx("text-xs", failed && "text-warn")}>{label}{status}</span>}>
      <Pre>{text || "(no output)"}</Pre>
    </Disclosure>
  );
}

/* A documentation link, named by its page rather than cut off in the middle of its path. */
function DocLink({ url }: { url: string }) {
  let u: URL;
  try { u = new URL(url); } catch { return null; }
  const page = decodeURIComponent(u.pathname.replace(/\/(index\.html?)?$/, "").split("/").pop() || u.hostname)
    .replace(/\.html?$/, "").replace(/[-_]+/g, " ");
  return (
    <a className="inline-flex max-w-full items-baseline gap-1 rounded-md border border-line px-2 py-0.5 text-xs text-accent-text underline-offset-4 hover:underline"
      href={url} target="_blank" rel="noopener noreferrer" title={url}>
      <span className="text-muted">{u.hostname.replace(/^www\./, "")}</span><span className="truncate">{page}</span>
    </a>
  );
}

/* ── the plan ──────────────────────────────────────────────────────────── */

const isApi = (plan: Plan) => plan.kind === "api";

function value(v: unknown): ReactNode {
  if (v === "$action_ids" || v === "$action_id") return <span className="text-muted italic">{v === "$action_id" ? "the action" : "the actions"} this step scheduled</span>;
  if (typeof v === "string") return v;
  if (typeof v === "boolean") return <span className={v ? "text-accent-text" : "text-muted"}>{String(v)}</span>;
  return JSON.stringify(v);
}

/* One API call: the method on top, its parameters below as name and value, never as one line of JSON. */
function Call({ target, method, params, kind = "call" }: { target: string; method: string; params?: Record<string, unknown>; kind?: "call" | "undo" }) {
  const entries = Object.entries(params || {});
  return (
    <div className={cx("overflow-hidden rounded-md border border-line bg-code font-mono text-[12.5px] leading-5", kind === "undo" && "opacity-90")}>
      <div className={cx("flex flex-wrap items-baseline gap-x-2 px-2.5 py-1.5", entries.length > 0 && "border-b border-line")}>
        <span className="text-muted select-none">{kind === "undo" ? "undo" : target}</span>
        <span className="[overflow-wrap:anywhere] text-fg">{method}</span>
      </div>
      {entries.length > 0 && (
        <dl className="grid grid-cols-[max-content_minmax(0,1fr)] gap-x-4 gap-y-0.5 px-2.5 py-1.5 text-[12px]">
          {entries.map(([k, v]) => (
            <div key={k} className="contents"><dt className="text-muted">{k}</dt><dd className="[overflow-wrap:anywhere] text-fg2">{value(v)}</dd></div>
          ))}
        </dl>
      )}
    </div>
  );
}

function stepMethod(plan: Plan, step: PlanStep, method = step.method || "") {
  // An MCP tool is shown by its own name, not the name the model was given (mcp_<server>_<tool>).
  const server = plan.hosts[0]?.replace(/^MCP /, "");
  return step.target === "mcp" && server ? method.replace(new RegExp(`^mcp_${server}_`), "") : method;
}

function ApiStep({ plan, step }: { plan: Plan; step: PlanStep }) {
  const target = step.target === "mcp" ? plan.hosts[0] : "MLM";
  const playbook = step.method === "ansible.schedulePlaybook";
  return (
    <>
      <Call target={target} method={stepMethod(plan, step)} params={step.params} />
      {step.rollback_method && <Call kind="undo" target={target} method={stepMethod(plan, step, step.rollback_method)} params={step.rollback_params} />}
      {playbook && (
        <p className="text-xs text-muted">{step.params?.testMode === true
          ? "Test mode (Ansible check mode): reports what would change. Tasks marked check_mode: false still run."
          : "Real run: changes every host in the inventory."}</p>
      )}
      {step.preview && <Disclosure summary={<span className="text-xs">Playbook contents · <span className="font-mono">{String(step.params?.playbookPath ?? "")}</span></span>}><Pre>{step.preview}</Pre></Disclosure>}
    </>
  );
}

function ShellStep({ plan, step }: { plan: Plan; step: PlanStep }) {
  const backups = step.backup_paths || [];
  return (
    <>
      <Cmd>{step.command}</Cmd>
      {step.verify_command && <Cmd prefix="verify $">{step.verify_command}</Cmd>}
      {step.rollback_command && <Cmd prefix="undo $">{step.rollback_command}</Cmd>}
      {backups.length > 0 && <p className="text-xs text-muted">Backed up first: <span className="font-mono">{backups.join(", ")}</span></p>}
      {!step.rollback_command && backups.length === 0 && (plan.snapshot || "none") === "none" && <p className="text-xs text-warn">No rollback for this step</p>}
    </>
  );
}

function PlanDetails({ approval }: { approval: Approval }) {
  const plan = approval.plan;
  const api = isApi(plan);
  const refs = (plan.doc_refs || []).filter((url) => /^https?:\/\//.test(url));
  const reasons = plan.risk_reasons || [];
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
      <Markdown text={plan.summary} className="text-sm text-fg2" />
      {reasons.length > 0 && (
        <div className="grid gap-1 rounded-lg border border-warn/30 bg-warn/5 px-3 py-2">
          <p className="flex items-center gap-2 text-xs font-medium text-warn"><TriangleAlert size={13} aria-hidden />Why {approval.risk} risk</p>
          <ul className="grid gap-0.5 pl-5 text-sm text-fg2">{reasons.map((r, i) => <li key={i} className="list-disc break-words">{r.replace(/^step (\d+): /, "Step $1: ")}</li>)}</ul>
        </div>
      )}
      {plan.precheck_command && <div className="grid gap-1.5"><Label>Before anything changes</Label><Cmd prefix="pre-check $">{plan.precheck_command}</Cmd></div>}
      <div className="grid gap-2">
        <Label>{api ? plural(plan.steps.length, "call") : plural(plan.steps.length, "step")}, in this order</Label>
        <ol className="grid gap-3">
          {plan.steps.map((step, i) => (
            <li key={i} className="grid grid-cols-[1.5rem_minmax(0,1fr)] gap-x-1">
              <span className="pt-px font-mono text-xs text-muted tabular-nums">{i + 1}</span>
              <div className="grid min-w-0 gap-1.5">
                <p className="text-sm text-fg">{step.title}</p>
                {api ? <ApiStep plan={plan} step={step} /> : <ShellStep plan={plan} step={step} />}
                {api && !step.rollback_method && <p className="text-xs text-warn">No undo for this call</p>}
              </div>
            </li>
          ))}
        </ol>
      </div>
      <p className="text-xs text-muted">
        {api ? `Runs through ${plan.hosts.join(", ")}, call by call · on failure: ${plan.auto_rollback ? "undo the calls that ran" : "stop without undoing"}`
          : `${plan.hosts.length > 1 ? "One host at a time · " : ""}snapshot: ${words(plan.snapshot || "none")} · on failure: ${plan.auto_rollback ? "roll the host back automatically" : "stop without rollback"}`}
      </p>
      {refs.length > 0 && <div className="flex flex-wrap items-center gap-1.5"><span className="text-xs text-muted">Documentation</span>{refs.map((url) => <DocLink key={url} url={url} />)}</div>}
    </div>
  );
}

/* ── the outcome ───────────────────────────────────────────────────────── */

/* What Multi-Linux Manager reported for the actions a step scheduled: per system, done or failed with its message. */
function Systems({ systems, details }: { systems?: Record<string, ActionOutcome>; details?: Record<string, string> }) {
  const entries = Object.entries(systems || {});
  if (!entries.length && !details) return null;
  return (
    <div className="grid gap-1.5 text-xs">
      {entries.map(([action, o]) => (
        <div key={action} className="grid gap-0.5">
          <p className="text-fg2">
            <span className="text-muted">Action {action}</span>
            {o.completed.length > 0 && <> · done on <span className="font-mono">{o.completed.map((s) => s.name || s.id).join(", ")}</span></>}
            {o.in_progress.length > 0 && <> · still running on <span className="font-mono">{o.in_progress.map((s) => s.name || s.id).join(", ")}</span></>}
          </p>
          {o.failed.map((s, i) => <p key={i} className="text-warn">Failed on <span className="font-mono">{s.name || s.id}</span>: {s.message || "no message"}</p>)}
        </div>
      ))}
      {Object.entries(details || {}).map(([system, text]) => (
        <Disclosure key={system} summary={<span className="text-xs">Output on <span className="font-mono">{system}</span></span>}><Pre>{text || "(no output)"}</Pre></Disclosure>
      ))}
    </div>
  );
}

const StepIcon = ({ status }: { status: string }) =>
  status === "ok" ? <Check size={13} className="text-ok" aria-hidden />
    : status === "failed" ? <X size={13} className="text-danger" aria-hidden />
      : status === "running" || status === "waiting" ? <Loader2 size={13} className="animate-spin text-accent-text" aria-hidden />
        : <CircleDashed size={13} className="text-muted" aria-hidden />;

function TargetOutcome({ name, run, plan }: { name: string; run: HostRun; plan: Plan }) {
  const api = isApi(plan);
  const rollback = run.rollback;
  const precheckFailed = run.precheck && run.precheck.exit !== 0;
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-2.5 rounded-lg border border-line bg-page p-3">
      <div className="flex items-center justify-between gap-3">
        <span className="font-mono text-[13px]">{name}</span>
        <Status value={run.status} live={run.status === "running"} />
      </div>
      {run.error && <Warn>{run.error}</Warn>}
      {precheckFailed && <Output label="Pre-check" res={run.precheck} />}
      {run.snapshot && (
        <p className="text-xs text-muted">{run.snapshot.pre != null
          ? `Snapper snapshots ${run.snapshot.pre}${run.snapshot.post != null ? ` and ${run.snapshot.post}` : ""}`
          : `No snapshot: ${run.snapshot.error || "unavailable"}`}</p>
      )}
      {run.steps?.some((s) => s.status !== "pending") && (
        <ol className="grid gap-2">
          {run.steps.map((step, i) => (
            <li key={i} className="grid grid-cols-[1.25rem_minmax(0,1fr)] items-start gap-x-1.5">
              <span className="pt-[3px]"><StepIcon status={step.status} /></span>
              <div className="grid min-w-0 gap-1">
                <p className="flex items-baseline justify-between gap-3 text-sm">
                  <span className="min-w-0"><span className="font-mono text-xs text-muted tabular-nums">{i + 1} </span>{step.title}</span>
                  {step.status !== "ok" && step.status !== "pending" && <span className="shrink-0 text-xs text-muted">{words(step.status)}</span>}
                </p>
                <Output api={api} label={api ? "What the API returned" : "Output"} res={step.command} />
                <Output label="Check" res={step.verify} />
                {step.note && <p className="text-xs text-muted">{step.note}</p>}
                <Systems systems={step.systems} details={step.details} />
                {step.status === "failed" && !api && plan.steps[i] && <Cmd host={name}>{plan.steps[i].command}</Cmd>}
              </div>
            </li>
          ))}
        </ol>
      )}
      {rollback && (
        <div className="grid gap-1.5 border-t border-line pt-2">
          <p className={cx("text-sm", rollback.ok ? "text-fg2" : rollback.finished_at ? "text-warn" : "text-fg2")}>
            {rollback.trigger === "auto" ? "Automatic rollback" : "Rollback"} {rollback.ok ? "completed" : rollback.finished_at ? "did not complete" : "running"}
          </p>
          {(rollback.actions || []).map((action, i) => (
            <p key={i} className="flex items-start gap-1.5 text-xs text-fg2">
              <span className="pt-px">{action.exit === 0 ? <Check size={12} className="text-ok" aria-hidden /> : <X size={12} className="text-danger" aria-hidden />}</span>
              <span className="min-w-0 break-words">{action.label || "Action"}{action.exit !== 0 && (action.stderr || action.error) ? `: ${action.stderr || action.error}` : ""}</span>
            </p>
          ))}
        </div>
      )}
    </div>
  );
}

function Outcome({ approval }: { approval: Approval }) {
  const runs = Object.entries(approval.result?.hosts || {}).filter(([, run]) => run.status !== "pending");
  if (!runs.length && !approval.result?.error) return null;
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-2">
      {approval.result?.error && <Warn>{approval.result.error}</Warn>}
      {runs.map(([name, run]) => <TargetOutcome key={name} name={name} run={run} plan={approval.plan} />)}
    </div>
  );
}

/* One plan, with the buttons that decide it. `inline` is the copy in the chat where it was proposed: the same
   card and the same rules, without the drawer's focus ring and list animation. While a plan waits for a decision
   it shows what would happen; once decided it shows what did happen, and the plan folds away under it. */
export function ApprovalCard({ approval, inline = false }: { approval: Approval; inline?: boolean }) {
  const { focus, decide, confirm } = useStore();
  const plan = approval.plan;
  const api = isApi(plan);
  const pending = approval.status === "pending";
  const active = isActive(approval);
  const focused = !inline && focus === approval.id;
  const [open, setOpen] = useState(pending || focused);
  const [ack, setAck] = useState(false);
  const [busy, setBusy] = useState("");
  const ref = useRef<HTMLElement>(null);
  const rollbackable = canRollBack(approval) && (!api || plan.steps.some((s) => s.rollback_method));

  useEffect(() => { if (!pending) setOpen(false); }, [pending]);
  useEffect(() => {
    if (!focused) return;
    if (pending) setOpen(true);
    ref.current?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }, [focused, pending]);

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
      const yes = await confirm({ title: "Roll back this plan", body: api ? `This runs the undo calls of "${approval.title}", newest first.` : `This undoes the applied steps of "${approval.title}" on ${plan.hosts.join(", ")}.`, confirm: "Roll back", danger: true });
      if (yes === null) return;
    }
    setBusy(action);
    await decide(approval, action, body);
    setBusy("");
  };

  return (
    <motion.article ref={ref} layout={inline ? false : "position"} initial={inline ? false : { opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.3, ease: EASE }}
      aria-label={`Plan: ${approval.title}`}
      className={cx("pane grid shrink-0 grid-cols-[minmax(0,1fr)] gap-3.5 rounded-2xl border bg-surface p-4", focused ? "border-accent-text" : pending ? "border-line-strong" : "border-line")}>
      <header className="grid min-w-0 gap-1.5">
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
          <span className="text-[11px] font-medium tracking-wide text-muted uppercase">{api ? "Action plan" : "Remediation plan"}</span>
          <Status value={approval.risk} label={`${approval.risk} risk`} />
          <Status value={approval.status} live={active} />
          <span className="ml-auto font-mono text-[11.5px] text-muted" title={approval.id}>{ago(approval.created_at)}</span>
        </div>
        <h3 className="text-[15px] font-medium leading-[22px]">{approval.title}</h3>
        <p className="text-xs text-muted">
          {api ? "Through " : "On "}<span className="font-mono text-fg2">{plan.hosts.join(", ")}</span>
          {plan.skill && <> · runbook <span className="font-mono">{plan.skill}</span></>}
        </p>
        {approval.note && <Warn>{approval.note}</Warn>}
      </header>

      {!pending && <Outcome approval={approval} />}
      {pending ? <PlanDetails approval={approval} />
        : <Disclosure summary={<span className="text-xs">The plan as {approval.status === "rejected" || approval.status === "expired" ? "proposed" : "approved"}</span>} open={open} onToggle={setOpen}><PlanDetails approval={approval} /></Disclosure>}

      {pending && approval.risk === "high" && (
        <Check2 checked={ack} onChange={setAck}>I have read the {api ? "calls" : "commands"} and accept that this plan is high risk</Check2>
      )}
      {pending && (
        <div className="flex flex-wrap justify-end gap-2 border-t border-line pt-3">
          <Button onClick={() => void act("reject")} busy={busy === "reject"}>Reject</Button>
          <Button variant="primary" onClick={() => void act("approve")} busy={busy === "approve"} disabled={approval.risk === "high" && !ack}>
            {api ? `Approve and run through ${plan.hosts[0]}` : `Approve and run on ${plural(plan.hosts.length, "host")}`}
          </Button>
        </div>
      )}
      {!pending && active && (
        <p className="flex items-center gap-2 text-sm text-fg2" role="status">
          <Loader2 size={14} className="animate-spin" aria-hidden />{approval.status === "executing" ? "Running" : "Rolling back"}
        </p>
      )}
      {!pending && !active && rollbackable && (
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
