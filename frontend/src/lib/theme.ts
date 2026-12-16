/* Colour themes. A theme names its base colours for a dark and a light variant; hairlines and tints are derived
   in index.css. The choice is kept in this browser, and with your preferences on the server. */

export const KEYS = [
  "page", "side", "surface", "raised", "hover", "fg", "fg2", "muted",
  "accent", "accent-fg", "accent-text", "ok", "warn", "danger", "code",
] as const;
export type Key = (typeof KEYS)[number];
export type Shade = "dark" | "light";
export type Mode = Shade | "auto";
export type Colours = Record<Key, string>;
export interface Palette { label: string; note: string; dark: Colours; light: Colours }

const row = (values: string): Colours =>
  Object.fromEntries(values.trim().split(/\s+/).map((value, i) => [KEYS[i], value])) as Colours;

export const PALETTES: Record<string, Palette> = {
  kernelagent: {
    label: "KernelAgent", note: "Terminal phosphor on graphite",
    dark: row("#0a0d0b #070a08 #0f1511 #151d18 #1c2620 #e8f5ec #b4c8bb #86998c #22e584 #04140b #4ff0a0 #4ade80 #fbbf24 #f87171 #070a08"),
    light: row("#f6f9f7 #edf3ef #ffffff #e6efe9 #dbe7df #0b1a12 #2f4237 #56695d #0f7a46 #ffffff #0f7a46 #15803d #9a5b00 #dc2626 #edf3ef"),
  },
  midnight: {
    label: "Midnight", note: "Deep navy, teal and cream",
    dark: row("#0b1626 #08111e #0f1d31 #16283f #1d334f #f3ead8 #c6c3b8 #96a7bb #35c9b8 #05211f #35c9b8 #5fd39a #f4c95d #f47f73 #08111e"),
    light: row("#f6f1e7 #efe8da #fffdf8 #efe8da #e6ddcb #14233a #3f4c61 #56647a #0a756b #ffffff #0a756b #1d7a46 #8a5d00 #b93a33 #f0eadc"),
  },
  absolutely: {
    label: "Absolutely", note: "Warm paper and terracotta",
    dark: row("#1f1e1b #191816 #262522 #302e2a #3a3833 #f3efe6 #cbc5b8 #aaa497 #e0805f #2a1108 #e0805f #8fc28a #e5b567 #f2776c #191816"),
    light: row("#f5f2ea #ece8dd #fdfcf8 #ece8dd #e3dece #2b2a26 #4d4a42 #666257 #b34a24 #ffffff #b34a24 #3f7a3a #875a06 #b5352b #efebe0"),
  },
  catppuccin: {
    label: "Catppuccin", note: "Mocha and Latte pastels",
    dark: row("#1e1e2e #181825 #232334 #2b2c3f #34364a #cdd6f4 #bac2de #a6adc8 #cba6f7 #1e1e2e #cba6f7 #a6e3a1 #f9e2af #f38ba8 #11111b"),
    light: row("#eff1f5 #e6e9ef #f8f9fc #e6e9ef #dce0e8 #40435c #50536c #5b5e75 #7b2fe0 #ffffff #7b2fe0 #2f7d23 #8f5600 #c00d34 #e9ecf2"),
  },
  codex: {
    label: "Codex", note: "Plain black and white",
    dark: row("#0d0d0d #080808 #141414 #1e1e1e #282828 #ececec #c4c4c4 #9c9c9c #f2f2f2 #0d0d0d #ffffff #2fc59c #e8b84a #f47a6e #080808"),
    light: row("#ffffff #f5f5f5 #fafafa #f0f0f0 #e6e6e6 #0d0d0d #3d3d3d #5f5f5f #0d0d0d #ffffff #0d0d0d #0b7a5f #855b00 #bb3329 #f4f4f4"),
  },
  everforest: {
    label: "Everforest", note: "Soft forest greens",
    dark: row("#2d353b #272e33 #343f44 #3d484d #475258 #e0d5bb #c6bea6 #adb8af #a7c080 #232a2e #a7c080 #83c092 #dbbc7f #f09a9c #232a2e"),
    light: row("#fdf6e3 #f4f0d9 #fffbef #f4f0d9 #ebe7cf #465158 #56626a #606f69 #566f00 #ffffff #566f00 #1f7653 #8a5f00 #c23a35 #f4f0d9"),
  },
  github: {
    label: "GitHub", note: "Familiar blue on slate",
    dark: row("#0d1117 #010409 #161b22 #21262d #2a3038 #e6edf3 #b7c0ca #8d96a0 #1f6feb #ffffff #4c9aff #3fb950 #d9a52f #f9665e #010409"),
    light: row("#ffffff #f6f8fa #ffffff #f6f8fa #eaeef2 #1f2328 #424a53 #59636e #0969da #ffffff #0969da #1a7f37 #8a5d00 #cf222e #f6f8fa"),
  },
  suse: {
    label: "SUSE", note: "Pine and jungle green",
    dark: row("#07130f #050f0c #0b1b16 #12271f #183328 #e9f3ee #b9cdc3 #8fa99c #30ba78 #04231a #30ba78 #4cd693 #ffb057 #ff7a6d #050f0c"),
    light: row("#f0f5f2 #e6efe9 #ffffff #eaf2ed #dfece5 #0c322c #2f4f47 #50695f #147647 #ffffff #147647 #147647 #955000 #bb3327 #f4f8f5"),
  },
  dracula: {
    label: "Dracula", note: "Purple on charcoal",
    dark: row("#282a36 #21222c #2d2f3d #363848 #44475a #f8f8f2 #cfd0d8 #a5abc9 #bd93f9 #21222c #bd93f9 #50fa7b #f1fa8c #ff6e6e #21222c"),
    light: row("#fffbeb #f5f0dc #fffdf5 #f1ecd9 #e6e0cb #1f1f1f #45464f #635f7a #644ac9 #ffffff #644ac9 #14710a #846e15 #cb3a2a #f5f0dc"),
  },
  nord: {
    label: "Nord", note: "Arctic blue-grey and frost",
    dark: row("#2e3440 #272c36 #343b49 #3b4252 #434c5e #eceff4 #d8dee9 #abb5c7 #88c0d0 #2e3440 #88c0d0 #a3be8c #ebcb8b #e8939b #272c36"),
    light: row("#eceff4 #e5e9f0 #f8f9fb #e5e9f0 #d8dee9 #2e3440 #434c5e #56607a #4c6a9c #ffffff #3f5f8f #456b2d #855b00 #b0404b #e5e9f0"),
  },
  gruvbox: {
    label: "Gruvbox", note: "Retro warm browns and orange",
    dark: row("#282828 #1d2021 #32302f #3c3836 #504945 #ebdbb2 #d5c4a1 #b0a08d #fe8019 #1d2021 #fe8019 #b8bb26 #fabd2f #fb6a57 #1d2021"),
    light: row("#fbf1c7 #f2e5bc #fdf6d8 #f2e5bc #ebdbb2 #3c3836 #504945 #665c54 #af3a03 #ffffff #af3a03 #5f6a0d #8a5a00 #9d0006 #f2e5bc"),
  },
  solarized: {
    label: "Solarized", note: "Teal base, precise accents",
    dark: row("#002b36 #00232c #073642 #0b3c49 #14505f #eee8d5 #b5c0c0 #9aa8a8 #3496dc #002b36 #4ea5e6 #9db300 #d4a100 #f47a71 #00232c"),
    light: row("#fdf6e3 #eee8d5 #fffbf0 #eee8d5 #e4ddc8 #073642 #3f5560 #52676e #1a6fb0 #ffffff #1a6fb0 #5a6a00 #8a6500 #c02a27 #eee8d5"),
  },
  tokyonight: {
    label: "Tokyo Night", note: "Indigo night, neon blue",
    dark: row("#1a1b26 #16161e #1f2030 #24283b #2f3549 #c0caf5 #a9b1d6 #8a93bd #7aa2f7 #16161e #7aa2f7 #9ece6a #e0af68 #f7768e #16161e"),
    light: row("#e1e2e7 #d5d6db #eceef3 #d5d6db #c8cad2 #343b58 #454c6d #555b7a #2e5fd0 #ffffff #2a57c4 #3f6212 #7a5200 #b8264f #d5d6db"),
  },
  rosepine: {
    label: "Rosé Pine", note: "Muted plum, iris and gold",
    dark: row("#191724 #14121d #1f1d2e #26233a #302d47 #e0def4 #c1bdd9 #908caa #c4a7e7 #191724 #c4a7e7 #9ccfd8 #f6c177 #eb6f92 #14121d"),
    light: row("#faf4ed #f2e9e1 #fffaf3 #f2e9e1 #e8ddd3 #433d66 #575279 #6a6587 #7c5aa6 #ffffff #7c5aa6 #286983 #8f5d00 #b4374f #f2e9e1"),
  },
  monokai: {
    label: "Monokai", note: "Olive black with vivid cyan",
    dark: row("#272822 #1e1f1c #2d2e27 #383930 #45463b #f8f8f2 #cfcfc2 #a6a492 #66d9ef #1e1f1c #66d9ef #a6e22e #fd971f #ff5c93 #1e1f1c"),
    light: row("#fafaf5 #f0f0e8 #ffffff #f0f0e8 #e6e6dc #272822 #49483e #66654f #0f7c93 #ffffff #0b7186 #4b7a00 #8f5a00 #c4144f #f0f0e8"),
  },
  one: {
    label: "One", note: "Atom's One Dark and One Light",
    dark: row("#282c34 #21252b #2c313a #353b45 #3e4451 #e6e9ef #bcc3cf #9da5b4 #61afef #1b1f27 #61afef #98c379 #e5c07b #e87f87 #21252b"),
    light: row("#fafafa #f0f0f1 #ffffff #f0f0f1 #e5e5e6 #383a42 #4f525e #656873 #2f63e0 #ffffff #2f63e0 #2f7a1f #8a5a00 #c22f24 #f0f0f1"),
  },
};

export const MODES: Mode[] = ["auto", "light", "dark"];
export const DEFAULT: { palette: string; mode: Mode } = { palette: "kernelagent", mode: "dark" };
export interface Choice { palette: string; mode: Mode }

const read = (key: string): string => { try { return localStorage.getItem(key) || ""; } catch { return ""; } };
const write = (key: string, value: string) => { try { localStorage.setItem(key, value); } catch { /* private mode */ } };

/* A stored choice, with the default for anything this version does not know. */
export function themeOf(stored: { theme?: string; mode?: string }): Choice {
  return { palette: stored.theme && Object.hasOwn(PALETTES, stored.theme) ? stored.theme : DEFAULT.palette,
    mode: MODES.includes(stored.mode as Mode) ? (stored.mode as Mode) : DEFAULT.mode };
}

export const getTheme = (): Choice => themeOf({ theme: read("kernelagent.palette"), mode: read("kernelagent.mode") });

export function resolveShade(mode: Mode): Shade {
  if (mode !== "auto") return mode;
  return typeof matchMedia === "function" && matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
}

export function applyTheme(choice: Choice = getTheme()): void {
  const shade = resolveShade(choice.mode), root = document.documentElement;
  for (const key of KEYS) root.style.setProperty(`--${key}`, PALETTES[choice.palette][shade][key]);
  root.dataset.palette = choice.palette;
  root.dataset.mode = shade;
}

/* Every control that shows the choice listens for this, so that two of them on one page agree. */
export const THEME_EVENT = "kernelagent:theme";

/* Store the choice and apply it, cross-fading the page where the browser can. */
export function setTheme(choice: Choice): void {
  write("kernelagent.palette", choice.palette);
  write("kernelagent.mode", choice.mode);
  window.dispatchEvent(new Event(THEME_EVENT));
  const root = document.documentElement;
  const start = (document as Document & { startViewTransition?: (fn: () => void) => { finished: Promise<void> } }).startViewTransition;
  if (!start || matchMedia("(prefers-reduced-motion: reduce)").matches) return applyTheme(choice);
  root.classList.add("theming");
  start.call(document, () => applyTheme(choice)).finished.finally(() => root.classList.remove("theming"));
}

/* The five colours shown as a theme's preview strip. */
export const swatches = (id: string, shade: Shade): string[] =>
  (["page", "accent", "ok", "warn", "danger"] as Key[]).map((key) => PALETTES[id][shade][key]);

/* WCAG contrast ratio of two #rrggbb colours. */
export function contrast(a: string, b: string): number {
  const lum = (hex: string) => {
    const [r, g, bl] = [1, 3, 5].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255)
      .map((v) => (v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4));
    return 0.2126 * r + 0.7152 * g + 0.0722 * bl;
  };
  const [hi, lo] = [lum(a), lum(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}
