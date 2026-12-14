import { useEffect } from "react";
import { Shell } from "./app/Shell";
import { AskDialog, Logo, Toasts } from "./components/ui";
import { useStore } from "./lib/store";
import { applyTheme } from "./lib/theme";
import { Login } from "./pages/Login";
import { Setup } from "./pages/Setup";
import { Welcome } from "./pages/Welcome";

export function App() {
  const screen = useStore((s) => s.screen);
  const boot = useStore((s) => s.boot);
  useEffect(() => {
    applyTheme();
    void boot();
    const onHash = () => {                       // a mailed link opened in a tab that already runs the app
      const { followHash, signedIn, link, enter } = useStore.getState();
      if (followHash() && signedIn && !useStore.getState().link && !link) enter();
    };
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, [boot]);

  return (
    <>
      {screen === "loading" && <div className="grid h-dvh place-items-center"><Logo size={36} withName={false} /></div>}
      {screen === "welcome" && <Welcome />}
      {screen === "signin" && <Login />}
      {screen === "setup" && <Setup />}
      {screen === "app" && <Shell />}
      <AskDialog />
      <Toasts />
    </>
  );
}
