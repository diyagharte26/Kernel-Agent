import { motion } from "framer-motion";
import { ArrowLeft } from "lucide-react";
import { SignIn } from "../app/SignIn";
import { ThemeToggle } from "../app/ThemePicker";
import { Ambient } from "../components/Ambient";
import { Logo, rise } from "../components/ui";
import { useStore } from "../lib/store";

/* The front door: sign in, create an account, or use the engine token. Nothing else is shown before it. */
export function Login() {
  const { enter, go } = useStore();
  return (
    <div className="relative isolate grid h-full overflow-y-auto px-6 py-16">
      <Ambient />
      <ThemeToggle className="absolute right-5 top-5" />
      <motion.main {...rise} className="m-auto grid w-full max-w-[440px] gap-6">
        <Logo size={28} />
        <div className="glass rounded-2xl p-7 sm:p-8">
          <SignIn onDone={enter} />
        </div>
        <button type="button" onClick={() => go("welcome")} className="inline-flex items-center gap-2 justify-self-start text-sm text-fg2 transition-colors duration-150 ease-out hover:text-fg">
          <ArrowLeft size={14} aria-hidden /> What is SysPilot
        </button>
      </motion.main>
    </div>
  );
}
