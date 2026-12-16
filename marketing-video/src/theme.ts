import { loadFont } from "@remotion/fonts";
import { Easing, staticFile } from "remotion";

/* The KernelAgent palette (terminal phosphor), taken from the product's default theme (frontend/src/index.css) and logo.
   `blue` is the primary brand colour and `green` the logo's lime end; the names are kept so scenes need no change. */
export const C = {
  page: "#0a0d0b",
  side: "#070a08",
  surface: "#0f1511",
  raised: "#151d18",
  fg: "#e8f5ec",
  fg2: "#b4c8bb",
  muted: "#7d9184",
  line: "rgba(232,245,236,0.09)",
  lineStrong: "rgba(232,245,236,0.17)",
  blue: "#22e584",
  accent: "#19c873",
  accentText: "#4ff0a0",
  green: "#a3e635",
  warn: "#fbbf24",
  danger: "#f87171",
} as const;

export const BRAND_GRADIENT = `linear-gradient(100deg, ${C.blue} 0%, #5cec9c 45%, ${C.green} 100%)`;

export const SANS = "Inter, system-ui, sans-serif";
export const MONO = "JetBrains Mono, ui-monospace, monospace";

loadFont({ family: "Inter", url: staticFile("fonts/inter.woff2"), weight: "100 900" });
loadFont({ family: "JetBrains Mono", url: staticFile("fonts/jbmono.woff2"), weight: "100 800" });

export const FPS = 30;
export const W = 1920;
export const H = 1080;

/* Motion vocabulary: one entrance curve, one camera curve. */
export const EASE_OUT = Easing.bezier(0.16, 1, 0.3, 1);
export const EASE_IN_OUT = Easing.bezier(0.65, 0, 0.35, 1);
export const EASE_IN = Easing.bezier(0.7, 0, 0.84, 0);

export const clamp = { extrapolateLeft: "clamp", extrapolateRight: "clamp" } as const;
