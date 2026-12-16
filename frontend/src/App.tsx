import { useEffect } from "react";
import { Shell } from "./app/Shell";
import { AskDialog, Logo, Toasts } from "./components/ui";
import { useStore } from "./lib/store";
import { applyTheme } from "./lib/theme";
import { Setup } from "./pages/Setup";
import { Token } from "./pages/Token";
import { Welcome } from "./pages/Welcome";

export function App() {
  const screen = useStore((s) => s.screen);
  const boot = useStore((s) => s.boot);
  useEffect(() => {
    applyTheme();
    void boot();
    /* The link of `kernelagent open`, or one from a notification, opened in a tab that already runs the app. */
    const onHash = () => {
      const { followHash, connected } = useStore.getState();
      if (!followHash()) return;
      if (connected) useStore.getState().enter();
      else void useStore.getState().boot();
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, [boot]);

  return (
    <>
      {screen === "loading" && <div className="grid h-dvh place-items-center"><Logo size={36} withName={false} /></div>}
      {screen === "about" && <Welcome />}
      {screen === "token" && <Token />}
      {screen === "setup" && <Setup />}
      {screen === "app" && <Shell />}
      <AskDialog />
      <Toasts />
    </>
  );
}
