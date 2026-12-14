import { AnimatePresence, motion, useInView, useReducedMotion } from "framer-motion";
import { Check, Loader2, RotateCcw } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { EASE, Logo, cx } from "../components/ui";

/* The product itself, built in code: one investigation from question to approved change. It plays once when it
   scrolls into view. The hosts and output are an example, not a recording. */

const CHECKS = [
  { tool: "skill_view", text: "pacemaker-cluster-triage" },
  { tool: "ssh_run", host: "sapdb-01, sapdb-02", text: "crm_mon -1 -r" },
  { tool: "ssh_run", host: "sapdb-01", text: "SAPHanaSR-showAttr" },
  { tool: "kb_search", text: "register former primary as secondary" },
];
const STEPS = [
  "hdbnsutil -sr_register --remoteHost=sapdb-01 --remoteInstance=00 --replicationMode=sync --name=SITE_B",
  "crm resource cleanup msl_SAPHana_PRD_HDB00 sapdb-02",
];

/* Stage n: 0 nothing, 1 question, 2..5 checks arriving, 6 answer, 7 plan waiting, 8 approved and running, 9 applied. */
const TIMING = [500, 900, 800, 800, 800, 1100, 1500, 1800, 1700];
const LAST = TIMING.length;

export function Preview() {
  const ref = useRef<HTMLDivElement>(null);
  const inView = useInView(ref, { once: true, amount: 0.4 });
  const reduced = useReducedMotion();
  const [stage, setStage] = useState(0);
  const [run, setRun] = useState(0);

  useEffect(() => {
    if (!inView) return;
    if (reduced) return setStage(LAST);
    setStage(0);
    let at = 0;
    const timers = TIMING.map((ms, i) => setTimeout(() => setStage(i + 1), (at += ms)));
    return () => timers.forEach(clearTimeout);
  }, [inView, reduced, run]);

  const shown = (n: number) => stage >= n;
  const enter = { initial: { opacity: 0, y: 8 }, animate: { opacity: 1, y: 0 }, transition: { duration: 0.4, ease: EASE } };

  return (
    <div ref={ref} className="glass-strong overflow-hidden rounded-2xl">
      <div className="relative flex h-12 items-center gap-3 border-b border-line px-4">
        <Logo size={18} />
        <span className="ml-auto rounded-full border border-line px-2 py-0.5 text-[11px] font-medium text-fg2">Example</span>
        <button type="button" onClick={() => setRun((n) => n + 1)} disabled={stage < LAST} aria-label="Replay the example"
          className="inline-flex h-7 items-center gap-1.5 rounded-full border border-line-strong px-2.5 text-xs font-medium text-fg2 transition-[opacity,background-color,color] duration-200 ease-out hover:bg-hover hover:text-fg disabled:pointer-events-none disabled:opacity-0">
          <RotateCcw size={12} aria-hidden /> Replay
        </button>
        <span aria-hidden className="absolute inset-x-0 bottom-0 h-px">
          <span className="block h-full bg-accent-text transition-[width,opacity] duration-700 ease-out"
            style={{ width: `${(stage / LAST) * 100}%`, opacity: stage >= LAST ? 0 : 1 }} />
        </span>
      </div>

      <div className="grid min-h-[452px] content-start gap-2.5 bg-page/60 p-4 text-sm">
        {shown(1) && (
          <motion.div {...enter} className="ml-auto max-w-[85%] rounded-2xl rounded-br-sm bg-accent px-3.5 py-2 text-accent-fg">
            Is the HANA cluster on sapdb-01 and sapdb-02 healthy?
          </motion.div>
        )}

        {CHECKS.map((check, i) => shown(i + 2) && (
          <motion.div key={check.text} {...enter} className="flex h-9 items-center gap-2.5 rounded-lg border border-line-strong bg-surface/80 px-2.5 font-mono text-[12.5px]">
            <span className="shrink-0 rounded-md bg-accent/15 px-1.5 py-0.5 text-[11.5px] font-medium text-accent-text">{check.tool}</span>
            <span className="min-w-0 flex-1 truncate text-fg">
              {check.host && <span className="text-fg2">{check.host} <span className="text-muted">$</span> </span>}{check.text}
            </span>
            {stage === i + 2
              ? <Loader2 size={14} className="animate-spin text-muted" aria-hidden />
              : <Check size={14} className="text-ok" aria-hidden />}
          </motion.div>
        ))}

        {shown(6) && (
          <motion.p {...enter} className="px-0.5 pt-1 text-fg2">
            <span className="text-fg">sapdb-02 is online, but its HANA instance is not registered as secondary</span>, so system
            replication shows SFAIL. Re-registering it fixes that. The plan is waiting for you.
          </motion.p>
        )}

        {shown(7) && (
          <motion.div {...enter} className={cx("mt-1 grid gap-3 rounded-xl border bg-surface/90 p-4 transition-colors duration-300 ease-out",
            stage === 7 ? "border-accent-text/60" : stage >= 9 ? "border-ok/40" : "border-line-strong")}>
            <div className="flex items-center justify-between gap-3">
              <span className="font-medium">Re-register sapdb-02 as secondary</span>
              <AnimatePresence mode="wait" initial={false}>
                <motion.span key={stage >= 9 ? "applied" : stage === 8 ? "running" : "waiting"}
                  initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.15 }}
                  className={cx("inline-flex items-center gap-1.5 whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium",
                    stage >= 9 ? "bg-ok/12 text-ok" : "bg-warn/12 text-warn")}>
                  <span className={cx("size-1.5 rounded-full", stage >= 9 ? "bg-ok" : "bg-warn", stage === 8 && "animate-pulse")} />
                  {stage >= 9 ? "applied, verified" : stage === 8 ? "running on sapdb-02" : "waiting for approval"}
                </motion.span>
              </AnimatePresence>
            </div>
            <ol className="grid gap-1.5">
              {STEPS.map((command, i) => (
                <li key={command} className="flex items-start gap-2 rounded-md border border-line bg-code px-2.5 py-1.5 font-mono text-[12px] leading-5 text-fg">
                  <span className="text-muted select-none">{i + 1}</span>
                  <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{command}</span>
                  {stage >= 9 && <Check size={13} className="mt-1 shrink-0 text-ok" aria-hidden />}
                </li>
              ))}
            </ol>
            <div className="flex items-center justify-between gap-3">
              <span className="min-w-0 text-xs text-fg2">Medium risk · snapshot before · rollback for each step</span>
              <div className="flex shrink-0 gap-2 whitespace-nowrap">
                {stage >= 9 ? (
                  <span className="grid h-8 place-items-center rounded-lg border border-line-strong px-3 text-sm text-fg2">Roll back</span>
                ) : (
                  <>
                    <span className="grid h-8 place-items-center rounded-lg border border-line-strong px-3 text-sm text-fg2">Reject</span>
                    <span className={cx("grid h-8 place-items-center rounded-lg bg-accent px-3 text-sm font-medium text-accent-fg transition-transform duration-150 ease-out",
                      stage === 7 && "cue", stage === 8 && "scale-[0.97] brightness-90")}>Approve and run</span>
                  </>
                )}
              </div>
            </div>
          </motion.div>
        )}
      </div>
    </div>
  );
}
