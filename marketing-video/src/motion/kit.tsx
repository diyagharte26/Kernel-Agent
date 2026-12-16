import React from "react";
import type { TransitionPresentation, TransitionPresentationComponentProps } from "@remotion/transitions";
import { AbsoluteFill, Easing, Img, interpolate, staticFile, useCurrentFrame } from "remotion";
import { C, EASE_IN_OUT, EASE_OUT, SANS, clamp } from "../theme";
import { SIZES } from "./sizes";

export type Mode = "dark" | "light";
export const INK: Record<Mode, { bg: string; fg: string; dim: string }> = {
  dark: { bg: "#050806", fg: "#eef8f1", dim: "#8aa094" },
  light: { bg: "#f5f9f6", fg: "#0b1a12", dim: "#56695d" },
};

/* The stage: a deep field lit from below in the brand blue and green, or its light counterpart. */
export const Stage: React.FC<{ mode?: Mode; glow?: number; hue?: "brand" | "danger"; children?: React.ReactNode }> = ({ mode = "dark", glow = 1, hue = "brand", children }) => {
  const f = useCurrentFrame();
  const sway = Math.sin(f / 70) * 60;
  const a = hue === "danger" ? "248,113,113" : "34,229,132";
  const b = hue === "danger" ? "251,191,36" : "163,230,53";
  const light = mode === "light";
  return (
    <AbsoluteFill style={{ backgroundColor: INK[mode].bg, overflow: "hidden" }}>
      <AbsoluteFill
        style={{
          opacity: glow,
          background: [
            `radial-gradient(1500px 620px at ${960 + sway}px 1160px, rgba(${a},${light ? 0.28 : 0.62}), transparent 70%)`,
            `radial-gradient(900px 420px at ${1380 - sway}px 1120px, rgba(${b},${light ? 0.18 : 0.26}), transparent 70%)`,
            `radial-gradient(900px 500px at ${420 + sway}px -120px, rgba(${a},${light ? 0.08 : 0.16}), transparent 70%)`,
          ].join(","),
        }}
      />
      {!light && <AbsoluteFill style={{ background: "radial-gradient(ellipse at 50% 40%, transparent 50%, rgba(0,0,0,0.55) 100%)" }} />}
      {children}
    </AbsoluteFill>
  );
};

/* Text typed letter by letter in a light weight, the newest letters still glowing in the brand colours,
   followed by a thin blinking caret. `cps` is letters per second. */
export const Typed: React.FC<{
  text: string;
  at?: number;
  cps?: number;
  size?: number;
  mode?: Mode;
  weight?: number;
  caret?: boolean;
  out?: number;
  hold?: boolean;
  style?: React.CSSProperties;
}> = ({ text, at = 0, cps = 22, size = 120, mode = "dark", weight = 380, caret = true, out, style }) => {
  const f = useCurrentFrame();
  const shown = Math.max(0, Math.min(text.length, Math.floor(((f - at) / 30) * cps)));
  const done = shown >= text.length;
  const doneAt = at + (text.length / cps) * 30;
  const blink = done ? Math.floor((f - doneAt) / 14) % 2 === 0 : true;
  const exit = out === undefined ? 1 : interpolate(f, [out, out + 10], [1, 0], clamp);
  const fg = INK[mode].fg;
  return (
    <div style={{ fontFamily: SANS, fontSize: size, fontWeight: weight, letterSpacing: "-0.045em", lineHeight: 1.08, color: fg, whiteSpace: "pre", opacity: exit, filter: `blur(${(1 - exit) * 12}px)`, ...style }}>
      {text.slice(0, shown).split("").map((ch, i) => {
        const age = (f - at) / 30 * cps - i;     // letters since this one was typed
        const t = Math.min(1, Math.max(0, age / 7));
        const color = t >= 1 ? fg : mixColor(i % 2 ? C.green : C.accentText, fg, t);
        return <span key={i} style={{ color, opacity: interpolate(age, [0, 1.2], [0.2, 1], clamp) }}>{ch}</span>;
      })}
      {caret && f >= at && f < (out ?? 1e9) && (
        <span style={{ display: "inline-block", width: Math.max(3, size * 0.035), height: size * 0.95, marginLeft: size * 0.04, translate: `0px ${size * 0.14}px`, background: fg, opacity: blink ? 0.9 : 0 }} />
      )}
    </div>
  );
};

function mixColor(a: string, b: string, t: number) {
  const pa = hex(a), pb = hex(b);
  return `rgb(${pa.map((v, i) => Math.round(v + (pb[i] - v) * t)).join(",")})`;
}
function hex(h: string) {
  const n = parseInt(h.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

/* A real UI element, cut out of the running app, floating in depth. `width` is its on-screen width in px. */
export const Cut: React.FC<{
  name: string;
  mode?: Mode;
  width: number;
  x: number;
  y: number;
  at?: number;
  depth?: number;
  rx?: number;
  ry?: number;
  rz?: number;
  drift?: number;
  crop?: number;
  radius?: number;
  glow?: string;
  from?: "below" | "behind" | "left" | "right" | "none";
  out?: number;
  style?: React.CSSProperties;
}> = ({ name, mode = "dark", width, x, y, at = 0, depth = 0, rx = 0, ry = 0, rz = 0, drift = 1, crop, radius = 14, glow, from = "behind", out, style }) => {
  const f = useCurrentFrame();
  const size = SIZES[mode][name];
  const scale = width / size.w;
  const h = (crop ?? size.h) * scale;
  const p = interpolate(f, [at, at + 26], [0, 1], { ...clamp, easing: EASE_OUT });
  const leave = out === undefined ? 0 : interpolate(f, [out, out + 14], [0, 1], { ...clamp, easing: Easing.in(Easing.cubic) });
  const enter =
    from === "below" ? `translate3d(0, ${(1 - p) * 180}px, 0)`
    : from === "left" ? `translate3d(${(1 - p) * -400}px, 0, 0)`
    : from === "right" ? `translate3d(${(1 - p) * 400}px, 0, 0)`
    : from === "behind" ? `translate3d(0, 0, ${(1 - p) * -900}px)`
    : "";
  const bob = Math.sin((f + x) / 45) * 8 * drift;
  return (
    <div
      style={{
        position: "absolute",
        left: x - width / 2,
        top: y - h / 2 + bob,
        width,
        height: h,
        transform: `perspective(1600px) ${enter} rotateX(${rx + (1 - p) * 12}deg) rotateY(${ry}deg) rotateZ(${rz}deg) translateZ(${leave * 500}px)`,
        opacity: p * (1 - leave),
        filter: depth ? `blur(${Math.abs(depth) * 3.5}px) brightness(${1 - Math.abs(depth) * 0.12})` : leave ? `blur(${leave * 16}px)` : undefined,
        borderRadius: radius,
        overflow: "hidden",
        boxShadow: mode === "dark"
          ? `0 40px 90px rgba(0,0,0,0.6), 0 0 0 1px rgba(255,255,255,0.07), 0 0 60px ${glow ?? "rgba(34,229,132,0.18)"}`
          : `0 40px 90px rgba(10,40,25,0.18), 0 0 0 1px rgba(10,40,25,0.06), 0 0 60px ${glow ?? "rgba(34,229,132,0.12)"}`,
        ...style,
      }}
    >
      <Img src={staticFile(`el/${mode}/${name}.png`)} style={{ width, height: size.h * scale, display: "block" }} />
    </div>
  );
};

/* Corner brackets that lock onto a rectangle, as a scanner would. */
export const Brackets: React.FC<{ x: number; y: number; w: number; h: number; at: number; color?: string; len?: number }> = ({ x, y, w, h, at, color = C.accentText, len = 46 }) => {
  const f = useCurrentFrame();
  const p = interpolate(f, [at, at + 20], [0, 1], { ...clamp, easing: EASE_OUT });
  const spread = (1 - p) * 70;
  const corner = (cx: number, cy: number, sx: number, sy: number, k: number) => (
    <div key={k} style={{ position: "absolute", left: cx + sx * spread - (sx < 0 ? 0 : len), top: cy + sy * spread - (sy < 0 ? 0 : len), width: len, height: len, opacity: p,
      borderLeft: sx < 0 ? `4px solid ${color}` : undefined, borderRight: sx > 0 ? `4px solid ${color}` : undefined,
      borderTop: sy < 0 ? `4px solid ${color}` : undefined, borderBottom: sy > 0 ? `4px solid ${color}` : undefined,
      borderRadius: 6, filter: `drop-shadow(0 0 10px ${color})` }} />
  );
  return (
    <>
      {corner(x - 24, y - 24, -1, -1, 0)}
      {corner(x + w + 24, y - 24, 1, -1, 1)}
      {corner(x - 24, y + h + 24, -1, 1, 2)}
      {corner(x + w + 24, y + h + 24, 1, 1, 3)}
    </>
  );
};

/* A highlight box that pops onto one field, with an optional label. */
export const Mark: React.FC<{ x: number; y: number; w: number; h: number; at: number; color?: string; label?: string; side?: "top" | "bottom" | "right" }> = ({ x, y, w, h, at, color = C.accentText, label, side = "bottom" }) => {
  const f = useCurrentFrame();
  const p = interpolate(f, [at, at + 12], [0, 1], { ...clamp, easing: EASE_OUT });
  return (
    <div style={{ position: "absolute", left: x - 6, top: y - 6, width: w + 12, height: h + 12, borderRadius: 10, border: `2.5px solid ${color}`, background: `color-mix(in srgb, ${color} 10%, transparent)`,
      boxShadow: `0 0 24px color-mix(in srgb, ${color} 50%, transparent)`, opacity: p, scale: String(interpolate(p, [0, 1], [1.12, 1])) }}>
      {label && (
        <div style={{ position: "absolute", ...(side === "right" ? { left: "100%", top: "50%", translate: "16px -50%" } : { left: 0, [side === "bottom" ? "top" : "bottom"]: "100%", margin: "10px 0" }), whiteSpace: "nowrap", padding: "6px 14px", borderRadius: 999, background: color, color: "#04140b", fontFamily: SANS, fontWeight: 650, fontSize: 22 }}>
          {label}
        </div>
      )}
    </div>
  );
};

/* A macOS-style hand pointer moving between points, pressing on `clicks`. */
export const Hand: React.FC<{ path: { at: number; x: number; y: number }[]; clicks?: number[]; size?: number; mode?: Mode }> = ({ path, clicks = [], size = 64, mode = "dark" }) => {
  const f = useCurrentFrame();
  if (f < path[0].at - 10) return null;
  const x = interpolate(f, path.map((p) => p.at), path.map((p) => p.x), { ...clamp, easing: EASE_IN_OUT });
  const y = interpolate(f, path.map((p) => p.at), path.map((p) => p.y), { ...clamp, easing: EASE_IN_OUT });
  const press = clicks.reduce((s, c) => Math.max(s, interpolate(f, [c - 4, c, c + 6], [0, 1, 0], clamp)), 0);
  const ring = clicks.map((c) => interpolate(f, [c, c + 16], [0, 1], clamp)).find((r) => r > 0 && r < 1);
  const appear = interpolate(f, [path[0].at - 10, path[0].at], [0, 1], clamp);
  return (
    <>
      {ring !== undefined && (
        <div style={{ position: "absolute", left: x - 40, top: y - 40, width: 80, height: 80, borderRadius: 99, border: `3px solid ${C.accentText}`, opacity: 1 - ring, scale: String(0.5 + ring) }} />
      )}
      <svg width={size} height={size} viewBox="0 0 32 32" style={{ position: "absolute", left: x - size * 0.36, top: y - size * 0.08, opacity: appear, scale: String(1 - press * 0.12), filter: "drop-shadow(0 6px 10px rgba(0,0,0,0.45))" }}>
        <path d="M12.5 3.2c-1.2 0-2.1.9-2.1 2.1v11.2l-1.5-1.6c-.9-.9-2.3-1-3.2-.1-.8.8-.9 2.1-.2 3l4.6 6.4c1.3 1.8 3.4 2.9 5.6 2.9h4.1c3.6 0 6.5-2.9 6.5-6.5v-5.9c0-1.1-.9-2-2-2-.4 0-.8.1-1.1.3v-.3c0-1.1-.9-2-2-2-.5 0-.9.2-1.3.4-.2-.9-1-1.6-2-1.6-.5 0-.9.2-1.3.4V5.3c0-1.2-.9-2.1-2.1-2.1z"
          fill={mode === "dark" ? "#fff" : "#fff"} stroke="#0b1a12" strokeWidth="1.5" strokeLinejoin="round" />
        <path d="M14.6 13.5v6M17.6 13.8v5.7M20.6 14.6v4.9" stroke="#0b1a12" strokeWidth="1.2" strokeLinecap="round" />
      </svg>
    </>
  );
};

/* A glowing pill whose text grows from short to long. */
export const Pill: React.FC<{ short: string; long: string; at: number; grow: number; mode?: Mode; size?: number }> = ({ short, long, at, grow, mode = "dark", size = 40 }) => {
  const f = useCurrentFrame();
  const p = interpolate(f, [at, at + 18], [0, 1], { ...clamp, easing: EASE_OUT });
  const g = interpolate(f, [grow, grow + 22], [0, 1], { ...clamp, easing: EASE_IN_OUT });
  const text = g < 0.5 ? short : long;
  const textO = g < 0.5 ? interpolate(g, [0, 0.5], [1, 0]) : interpolate(g, [0.5, 1], [0, 1]);
  const width = interpolate(g, [0, 1], [short.length, long.length]) * size * 0.52 + size * 3.2;
  return (
    <div style={{ opacity: p, scale: String(interpolate(p, [0, 1], [0.8, 1])), width, height: size * 2.1, borderRadius: 999, display: "grid", placeItems: "center",
      background: mode === "dark" ? "linear-gradient(180deg, rgba(16,34,24,0.92), rgba(6,14,9,0.92))" : "rgba(255,255,255,0.9)",
      border: `1.5px solid rgba(79,240,160,0.6)`,
      boxShadow: `0 0 ${50 + 10 * Math.sin(f / 9)}px rgba(34,229,132,0.55), inset 0 1px 0 rgba(255,255,255,0.25), 0 0 0 6px rgba(34,229,132,0.08)` }}>
      <span style={{ fontFamily: SANS, fontSize: size, fontWeight: 450, letterSpacing: "-0.02em", color: INK[mode].fg, opacity: textO, whiteSpace: "nowrap" }}>
        <span style={{ color: C.green }}>✦ </span>{text}
      </span>
    </div>
  );
};

/* A ring that fills, then becomes a check. */
export const RingCheck: React.FC<{ at: number; label: string; mode?: Mode; size?: number }> = ({ at, label, mode = "dark", size = 220 }) => {
  const f = useCurrentFrame();
  const ring = interpolate(f, [at, at + 34], [0, 1], { ...clamp, easing: EASE_IN_OUT });
  const tick = interpolate(f, [at + 30, at + 46], [0, 1], { ...clamp, easing: EASE_OUT });
  const r = size / 2 - 10;
  return (
    <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 34, opacity: interpolate(f, [at - 8, at], [0, 1], clamp) }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} style={{ filter: `drop-shadow(0 0 24px ${C.green})` }}>
        <circle cx={size / 2} cy={size / 2} r={r} stroke={mode === "dark" ? "rgba(255,255,255,0.1)" : "rgba(10,40,25,0.08)"} strokeWidth={9} fill="none" />
        <circle cx={size / 2} cy={size / 2} r={r} stroke={C.green} strokeWidth={9} fill="none" strokeLinecap="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - ring} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
        <path d={`M${size * 0.34} ${size * 0.52} L${size * 0.45} ${size * 0.63} L${size * 0.67} ${size * 0.4}`} stroke={C.green} strokeWidth={10} fill="none" strokeLinecap="round" strokeLinejoin="round" pathLength={1} strokeDasharray={1} strokeDashoffset={1 - tick} />
      </svg>
      <div style={{ fontFamily: SANS, fontSize: 52, fontWeight: 450, letterSpacing: "-0.03em", color: INK[mode].fg, opacity: tick }}>{label}</div>
    </div>
  );
};

/* The four-pointed spark: soft and huge, or small and inline. */
export const Spark: React.FC<{ size: number; color?: string; soft?: boolean; style?: React.CSSProperties }> = ({ size, color = C.accentText, soft, style }) => (
  <svg width={size} height={size} viewBox="-50 -50 100 100" style={style}>
    <defs>
      <radialGradient id={`sg${soft ? 1 : 0}`} cx="30%" cy="30%" r="80%">
        <stop offset="0" stopColor="#ffffff" stopOpacity={soft ? 0.95 : 1} />
        <stop offset="0.45" stopColor={color} />
        <stop offset="1" stopColor={C.green} />
      </radialGradient>
    </defs>
    <path d="M0 -46 C6 -14 14 -6 46 0 C14 6 6 14 0 46 C-6 14 -14 6 -46 0 C-14 -6 -6 -14 0 -46 Z" fill={`url(#sg${soft ? 1 : 0})`} style={soft ? { filter: "blur(1.5px)" } : undefined} />
  </svg>
);

/* A whip pan between scenes: both move fast sideways under motion blur. */
const Whip: React.FC<TransitionPresentationComponentProps<Record<string, never>>> = ({ children, presentationDirection, presentationProgress: p }) => {
  const entering = presentationDirection === "entering";
  const x = entering ? (1 - p) * 1100 : -p * 1100;
  const blur = entering ? (1 - p) * 40 : p * 40;
  return (
    <AbsoluteFill style={{ translate: `${x}px 0px`, filter: `blur(${blur}px)`, opacity: entering ? interpolate(p, [0, 0.4], [0, 1], clamp) : interpolate(p, [0.6, 1], [1, 0], clamp) }}>
      {children}
    </AbsoluteFill>
  );
};
export const whip = (): TransitionPresentation<Record<string, never>> => ({ component: Whip, props: {} });

/* A flash of light between the dark and the light half. */
const Flash: React.FC<TransitionPresentationComponentProps<Record<string, never>>> = ({ children, presentationDirection, presentationProgress: p }) => {
  const entering = presentationDirection === "entering";
  return (
    <AbsoluteFill style={{ opacity: entering ? interpolate(p, [0.45, 0.75], [0, 1], clamp) : 1 }}>
      {children}
      <AbsoluteFill style={{ background: "#ffffff", opacity: entering ? interpolate(p, [0.45, 1], [1, 0], clamp) : interpolate(p, [0, 0.45], [0, 1], clamp) }} />
    </AbsoluteFill>
  );
};
export const flash = (): TransitionPresentation<Record<string, never>> => ({ component: Flash, props: {} });

/* A gentle forward push for every scene, so nothing ever sits perfectly still. */
export const Push: React.FC<{ from?: number; to?: number; children: React.ReactNode }> = ({ from = 1, to = 1.06, children }) => {
  const f = useCurrentFrame();
  return <AbsoluteFill style={{ scale: String(interpolate(f, [0, 200], [from, to], { extrapolateRight: "extend" })) }}>{children}</AbsoluteFill>;
};
