import { motion } from "framer-motion";
import { ArrowLeft, KeyRound, SquareTerminal } from "lucide-react";
import { useState, type FormEvent } from "react";
import { ThemeToggle } from "../app/ThemePicker";
import { Ambient } from "../components/Ambient";
import { Button, CopyAct, Field, Logo, Note, rise, useAction } from "../components/ui";
import { useStore } from "../lib/store";

/* KernelAgent runs on this machine for one person. The browser needs its local token, which comes with the link
   `kernelagent open` prints; this screen is for when that link was not used, or the token changed. */
export function Token() {
  const { connect, enter, go, refused } = useStore();
  const [token, setToken] = useState("");
  const action = useAction();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    void action.run(async () => {
      await connect(token);
      enter();
    }, "Connecting");
  };
  return (
    <div className="relative isolate grid h-full overflow-y-auto px-6 py-16">
      <Ambient />
      <ThemeToggle className="absolute right-5 top-5" />
      <motion.main {...rise} className="m-auto grid w-full max-w-[460px] gap-6">
        <Logo size={28} />
        <div className="glass grid gap-6 rounded-2xl p-7 sm:p-8">
          <div>
            <h1 className="text-[26px] font-semibold leading-[1.15] tracking-[-0.02em]">{refused ? "Connect again" : "Connect to KernelAgent"}</h1>
            <p className="mt-2 text-[15px] leading-6 text-fg2">
              {refused ? "This browser's token was not accepted, perhaps because it was renewed. " : ""}
              Open KernelAgent with the link from <code className="font-mono text-[13.5px] text-fg">kernelagent open</code>, or paste the token from <code className="font-mono text-[13.5px] text-fg">~/.kernelagent/api_token</code>.
            </p>
          </div>
          <div className="grid gap-2">
            <p className="flex items-center gap-2 text-sm font-medium text-fg2"><SquareTerminal size={15} className="text-accent-text" aria-hidden />In a terminal on this machine</p>
            <div className="flex items-center gap-1 rounded-lg border border-line bg-code px-3 py-1.5 font-mono text-[13px]">
              <span className="text-muted select-none">$&nbsp;</span><span className="flex-1">kernelagent open</span>
              <CopyAct text="kernelagent open" label="Copy the command" />
            </div>
          </div>
          <form onSubmit={submit} className="grid gap-4 border-t border-line pt-5" autoComplete="off">
            <Field label="Token" hint={<>The contents of <code className="font-mono">~/.kernelagent/api_token</code>. It is kept in this browser</>}>
              <input className="control font-mono" type="password" required maxLength={200} autoComplete="off" autoFocus spellCheck={false}
                value={token} onChange={(e) => { setToken(e.target.value); action.clear(); }} />
            </Field>
            <div className="flex flex-wrap items-center justify-end gap-2">
              <Note state={action.state}>{action.text}</Note>
              <Button variant="primary" type="submit" busy={action.busy}><KeyRound size={15} aria-hidden />Connect</Button>
            </div>
          </form>
        </div>
        <button type="button" onClick={() => go("about")} className="inline-flex items-center gap-2 justify-self-start text-sm text-fg2 transition-colors duration-150 ease-out hover:text-fg">
          <ArrowLeft size={14} aria-hidden /> What is KernelAgent
        </button>
      </motion.main>
    </div>
  );
}
