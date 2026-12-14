import { useEffect, useRef, useState } from "react";

/* Google's own sign-in button. Its script is loaded once, and only when the engine has a Google client ID. */

interface GoogleId {
  initialize: (options: { client_id: string; callback: (response: { credential: string }) => void }) => void;
  renderButton: (parent: HTMLElement, options: Record<string, string | number>) => void;
}
declare global {
  interface Window { google?: { accounts: { id: GoogleId } } }
}

let gsi: Promise<void> | null = null;
function loadGoogle(): Promise<void> {
  gsi ??= new Promise<void>((resolve, reject) => {
    const script = document.createElement("script");
    script.src = "https://accounts.google.com/gsi/client";
    script.async = true;
    script.onload = () => resolve();
    script.onerror = () => { gsi = null; reject(new Error("Google sign-in could not be loaded. Check the network connection")); };
    document.head.appendChild(script);
  });
  return gsi;
}

export function GoogleButton({ clientId, text, onCredential }: { clientId: string; text: "signin_with" | "signup_with" | "continue_with"; onCredential: (credential: string) => void }) {
  const box = useRef<HTMLDivElement>(null);
  const handler = useRef(onCredential);
  handler.current = onCredential;
  const [error, setError] = useState("");
  useEffect(() => {
    let current = true;
    loadGoogle().then(() => {
      if (!current || !box.current || !window.google) return;
      window.google.accounts.id.initialize({ client_id: clientId, callback: (response) => handler.current(response.credential) });
      box.current.replaceChildren();
      window.google.accounts.id.renderButton(box.current, {
        type: "standard", size: "large", shape: "rectangular", logo_alignment: "left", width: 280, text,
        theme: document.documentElement.dataset.mode === "light" ? "outline" : "filled_black",
      });
    }).catch((err) => { if (current) setError((err as Error).message); });
    return () => { current = false; };
  }, [clientId, text]);
  return error ? <p role="alert" className="text-sm text-danger">{error}</p> : <div ref={box} className="h-10" style={{ colorScheme: "light" }} />;
}
