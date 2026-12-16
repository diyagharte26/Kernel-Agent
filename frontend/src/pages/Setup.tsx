import { AnimatePresence, motion } from "framer-motion";
import { ArrowLeft, Check } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { EngineKey, HostForm, McpForm, ProviderForm } from "../app/forms";
import { Button, Disclosure, EASE, Logo, cx } from "../components/ui";
import { McpRow } from "../app/settings/Connections";
import { Rows } from "../app/settings/shared";
import { api, type ConnectionsMeta, type McpServer, type Provider } from "../lib/api";
import { plural } from "../lib/format";
import { useStore } from "../lib/store";
import { Ambient } from "../components/Ambient";

/* Guided setup, the first time KernelAgent is opened: connect a model, a first host and, optionally, MCP servers.
   Each step can be skipped and done later in Settings. */

type Step = "model" | "host" | "mcp";
const ORDER: Step[] = ["model", "host", "mcp"];
const TITLES: Record<Step, [string, string]> = {
  model: ["Connect a model", "It answers every chat"],
  host: ["Add a first host", "A machine it may log in to"],
  mcp: ["Connect your tools", "Trento, Multi-Linux Manager, Prometheus, Loki"],
};

export function Setup() {
  const { status, me, loadStatus, go } = useStore();
  const first = (): Step => !status?.llm ? "model" : !status.hosts ? "host" : "mcp";
  const who = `KernelAgent${status?.version ? ` v${status.version}` : ""}${me?.name ? `, for ${me.name}` : ""}, on this machine`;
  const [step, setStep] = useState<Step>(first);
  const [kinds, setKinds] = useState<Record<string, string> | null>(null);
  const [providers, setProviders] = useState<Provider[]>([]);
  const [meta, setMeta] = useState<ConnectionsMeta | null>(null);
  const [servers, setServers] = useState<McpServer[]>([]);
  const [adding, setAdding] = useState(false);

  useEffect(() => {
    if (step === "model") void api<{ kinds: Record<string, string>; providers: Provider[] }>("/api/llm").then((d) => { setKinds(d.kinds); setProviders(d.providers); }).catch(() => {});
    if (step === "host") void api<ConnectionsMeta>("/api/connections").then(setMeta).catch(() => {});
    if (step === "mcp") void api<McpServer[]>("/api/mcp").then(setServers).catch(() => {});
  }, [step]);

  const done: Record<Step, boolean> = {
    model: !!status?.llm, host: (status?.hosts ?? 0) > 0, mcp: Object.keys(status?.mcp ?? {}).length > 0,
  };
  const advance = async () => {
    await loadStatus().catch(() => {});
    const at = ORDER.indexOf(step);
    if (at === ORDER.length - 1) go("app");
    else setStep(ORDER[at + 1]);
  };

  const body: Record<Step, ReactNode> = {
    model: kinds && (
      <>
        {providers.length > 0 && <p className="text-sm text-fg2">{plural(providers.length, "provider")} already saved. Add another, or continue.</p>}
        <ProviderForm kinds={kinds} onSaved={() => void advance()} />
      </>
    ),
    host: meta && (
      <>
        <div className="pane rounded-2xl border border-line bg-surface p-4">
          <Disclosure defaultOpen summary={<span className="font-medium text-fg">Give access with KernelAgent's SSH key</span>}>
            <EngineKey meta={meta} />
          </Disclosure>
        </div>
        <HostForm meta={meta} onSaved={() => void advance()} />
      </>
    ),
    mcp: (
      <>
        {servers.length > 0 && <Rows>{servers.map((s) => <McpRow key={s.name} server={s} onServers={setServers} />)}</Rows>}
        {adding ? <McpForm onSaved={(next) => { setServers(next); setAdding(false); }} onCancel={() => setAdding(false)} />
          : <div><Button onClick={() => setAdding(true)}>Add another connector</Button></div>}
      </>
    ),
  };
  const lead: Record<Step, string> = {
    model: "Bring your own model. Output of commands run on your hosts is sent to it, so choose an endpoint you are allowed to send that data to.",
    host: "The agent reads from the hosts you add here and changes them only through plans you approve.",
    mcp: "The agent asks these first and logs in to a host only when they cannot answer. MCP tools run without an approval step, so the agent is given the read-only ones. The rest are listed as withheld.",
  };

  return (
    <div className="app-glass relative isolate grid h-full grid-cols-1 lg:grid-cols-[340px_1fr]">
      <Ambient />
      <aside className="blurred hidden flex-col border-r border-line bg-side p-8 lg:flex">
        <Logo size={26} />
        <ol className="mt-12 grid gap-1">
          {ORDER.map((id, i) => (
            <li key={id}>
              <button type="button" onClick={() => setStep(id)} aria-current={id === step ? "step" : undefined}
                className={cx("flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left transition-colors duration-150 ease-out disabled:opacity-50",
                  id === step ? "bg-raised" : "hover:bg-hover")}>
                <span className={cx("grid size-6 shrink-0 place-items-center rounded-full border text-xs tabular-nums",
                  done[id] ? "border-transparent bg-ok text-page" : id === step ? "border-accent-text text-fg" : "border-line-strong text-muted")}>
                  {done[id] ? <Check size={13} strokeWidth={2.5} aria-hidden /> : i + 1}
                </span>
                <span className="grid">
                  <span className={cx("text-sm", id === step ? "font-medium text-fg" : "text-fg2")}>{TITLES[id][0]}</span>
                  <span className="text-xs text-muted">{TITLES[id][1]}</span>
                </span>
              </button>
            </li>
          ))}
        </ol>
        <p className="mt-auto truncate text-xs text-muted">{who}</p>
        <button type="button" onClick={() => go("app")} className="mt-1 self-start text-sm text-fg2 underline-offset-4 transition-colors duration-150 ease-out hover:text-fg hover:underline">Skip the setup</button>
        <button type="button" onClick={() => go("about")} className="mt-5 inline-flex items-center gap-2 self-start text-sm text-muted transition-colors duration-150 ease-out hover:text-fg">
          <ArrowLeft size={14} aria-hidden /> What is KernelAgent
        </button>
      </aside>

      <main className="overflow-y-auto">
        <div className="mx-auto max-w-[680px] px-6 py-12 lg:py-20">
          <div className="mb-8 lg:hidden"><Logo size={26} /></div>
          <AnimatePresence mode="wait" initial={false}>
            <motion.div key={step} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }} transition={{ duration: 0.25, ease: EASE }} className="grid gap-6">
              <div>
                <p className="font-mono text-xs text-muted tabular-nums">Step {ORDER.indexOf(step) + 1} of {ORDER.length}</p>
                <h1 className="mt-2 text-[28px] font-semibold leading-[1.15] tracking-[-0.02em]">{TITLES[step][0]}</h1>
                <p className="mt-2 text-[15px] leading-6 text-fg2">{lead[step]}</p>
              </div>
              {body[step]}
              <div className="flex items-center justify-between border-t border-line pt-5">
                <span className="text-sm text-muted">Everything here can be changed later in Settings</span>
                <Button variant="ghost" onClick={() => void advance()}>
                  {step === "mcp" ? "Finish" : done[step] ? "Continue" : "Skip for now"}
                </Button>
              </div>
            </motion.div>
          </AnimatePresence>
        </div>
      </main>
    </div>
  );
}
