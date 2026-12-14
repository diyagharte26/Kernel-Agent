import { motion } from "framer-motion";
import { Check, Moon, Sun, type LucideIcon } from "lucide-react";
import { useEffect, useId, useState } from "react";
import { Segmented, cx } from "../components/ui";
import { api } from "../lib/api";
import { useStore } from "../lib/store";
import { DEFAULT, PALETTES, THEME_EVENT, getTheme, resolveShade, setTheme, swatches, type Choice, type Mode } from "../lib/theme";

const MODE_OPTIONS: { value: Mode; label: string }[] = [
  { value: "auto", label: "Auto" }, { value: "light", label: "Light" }, { value: "dark", label: "Dark" },
];

/* Apply a choice; keep it with the account of whoever is signed in. */
function chooseTheme(next: Choice): void {
  setTheme(next);
  const { user, set, toast } = useStore.getState();
  if (!user) return;
  set({ user: { ...user, preferences: { ...user.preferences, theme: next.palette, mode: next.mode } } });
  void api("/api/auth/me", { method: "PATCH", body: { theme: next.palette, mode: next.mode } })
    .catch((err) => toast(`The theme is used here, but was not saved with your account: ${(err as Error).message}`, true));
}

/* The current choice, kept in step with every other control that changes it, and with the device's setting while
   it is "auto". */
export function useThemeChoice(): [Choice, (next: Choice) => void] {
  const [choice, setChoice] = useState<Choice>(getTheme);

  useEffect(() => {
    const sync = () => setChoice(getTheme());
    window.addEventListener(THEME_EVENT, sync);
    return () => window.removeEventListener(THEME_EVENT, sync);
  }, []);

  useEffect(() => {
    if (choice.mode !== "auto") return;
    const media = matchMedia("(prefers-color-scheme: light)");
    const onChange = () => setTheme(choice);
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, [choice]);

  return [choice, (next: Choice) => { setChoice(next); chooseTheme(next); }];
}

/* A palette and whether it follows the system's light or dark setting: kept in this browser, and with the account. */
export function ThemePicker() {
  const [choice, pick] = useThemeChoice();
  const shade = resolveShade(choice.mode);
  const custom = choice.palette !== DEFAULT.palette || choice.mode !== DEFAULT.mode;
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <Segmented label="Light or dark" value={choice.mode} options={MODE_OPTIONS} onChange={(mode) => pick({ ...choice, mode })} />
        {custom && <button type="button" onClick={() => pick({ ...DEFAULT })} className="text-sm text-fg2 underline-offset-4 hover:text-fg hover:underline">Reset to SysPilot dark</button>}
      </div>
      <div role="radiogroup" aria-label="Palette" className="grid gap-2 sm:grid-cols-2">
        {Object.entries(PALETTES).map(([id, palette]) => {
          const selected = id === choice.palette;
          return (
            <button key={id} type="button" role="radio" aria-checked={selected} onClick={() => pick({ ...choice, palette: id })}
              className={cx("flex items-center gap-3 rounded-lg border px-3 py-2.5 text-left transition-colors duration-150 ease-out",
                selected ? "border-accent-text bg-raised" : "border-line bg-surface hover:bg-raised")}>
              <span className="flex shrink-0 overflow-hidden rounded-md border border-line-strong" aria-hidden>
                {swatches(id, shade).map((colour, i) => <span key={i} className="h-7 w-3.5" style={{ background: colour }} />)}
              </span>
              <span className="grid min-w-0 flex-1">
                <span className="text-sm font-medium">{palette.label}</span>
                <span className="truncate text-xs text-muted">{palette.note}</span>
              </span>
              {selected && <Check size={15} className="shrink-0 text-accent-text" aria-hidden />}
            </button>
          );
        })}
      </div>
    </div>
  );
}

const TOGGLE_MODES: { value: "light" | "dark"; label: string; icon: LucideIcon }[] = [
  { value: "light", label: "Light", icon: Sun },
  { value: "dark", label: "Dark", icon: Moon },
];

/* Light or dark in two small icons, for places without the full picker. The palette stays as it is. */
export function ThemeToggle({ className }: { className?: string }) {
  const [choice, pick] = useThemeChoice();
  const active = resolveShade(choice.mode);
  const id = useId();
  return (
    <div role="radiogroup" aria-label="Colour mode"
      className={cx("inline-flex items-center gap-0.5 rounded-full border border-line bg-surface/50 p-0.5 backdrop-blur-md", className)}>
      {TOGGLE_MODES.map(({ value, label, icon: Icon }) => {
        const on = active === value;
        return (
          <button key={value} type="button" role="radio" aria-checked={on} aria-label={label} title={label}
            onClick={() => pick({ ...choice, mode: value })}
            className={cx("relative grid size-7 place-items-center rounded-full transition-colors duration-200 ease-out",
              on ? "text-fg" : "text-muted hover:text-fg")}>
            {on && <motion.span layoutId={`${id}-mode`} aria-hidden transition={{ type: "spring", stiffness: 520, damping: 38 }}
              className="absolute inset-0 rounded-full bg-raised shadow-[0_0_0_1px_var(--line-strong)]" />}
            <Icon size={14} strokeWidth={1.75} className="relative" aria-hidden />
          </button>
        );
      })}
    </div>
  );
}
