import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";
import { C, EASE_IN_OUT, EASE_OUT, MONO, SANS, clamp } from "../theme";

/* Every capture of the real UI was taken at 1440×900 CSS pixels (2× device pixels). All coordinates given to the
   camera and callouts below are in those UI pixels, so they can be read straight off a screenshot. */
export const UI_W = 1440;
export const UI_H = 900;
const BAR = 46;

export type Cam = { at: number; x: number; y: number; zoom: number; cx?: number; cy?: number };
export type Tilt = { at: number; rx: number; ry: number; rz?: number };

function track(f: number, keys: { at: number }[], pick: (k: any) => number, log = false) {
  if (keys.length === 1) return pick(keys[0]);
  const vals = keys.map((k) => (log ? Math.log(pick(k)) : pick(k)));
  const v = interpolate(f, keys.map((k) => k.at), vals, { ...clamp, easing: EASE_IN_OUT });
  return log ? Math.exp(v) : v;
}

/* A browser window showing the real UI, under a virtual camera. */
export const Screen: React.FC<{
  width?: number;
  cam?: Cam[];
  tilt?: Tilt[];
  enter?: number;
  url?: string;
  shadow?: boolean;
  children: React.ReactNode;
  overlay?: React.ReactNode;
}> = ({ width = 1560, cam = [{ at: 0, x: UI_W / 2, y: UI_H / 2, zoom: 1 }], tilt, enter, url = "127.0.0.1:8010", shadow = true, children, overlay }) => {
  const f = useCurrentFrame();
  const s = width / UI_W;
  const x = track(f, cam, (k) => k.x);
  const y = track(f, cam, (k) => k.y);
  const z = track(f, cam, (k) => k.zoom, true);
  const cx = track(f, cam, (k) => k.cx ?? 960);
  const cy = track(f, cam, (k) => k.cy ?? 540);
  const rx = tilt ? track(f, tilt, (k) => k.rx) : 0;
  const ry = tilt ? track(f, tilt, (k) => k.ry) : 0;
  const rz = tilt ? track(f, tilt, (k) => k.rz ?? 0) : 0;
  const rise = enter === undefined ? 1 : interpolate(f, [enter, enter + 34], [0, 1], { ...clamp, easing: EASE_OUT });
  const fx = x * s;
  const fy = BAR + y * s;

  return (
    <AbsoluteFill style={{ perspective: 2400, opacity: interpolate(rise, [0, 0.4], [0, 1], clamp) }}>
      <AbsoluteFill style={{ transformOrigin: "960px 540px", transformStyle: "preserve-3d", transform: `translateY(${(1 - rise) * 160}px) rotateX(${rx}deg) rotateY(${ry}deg) rotateZ(${rz}deg)` }}>
        <div
          style={{
            position: "absolute",
            left: 0,
            top: 0,
            width,
            transformOrigin: "0 0",
            transform: `translate(${cx}px, ${cy}px) scale(${z}) translate(${-fx}px, ${-fy}px)`,
          }}
        >
          <div
            style={{
              borderRadius: 18,
              overflow: "hidden",
              background: C.side,
              border: `1px solid ${C.lineStrong}`,
              boxShadow: shadow ? "0 60px 140px rgba(0,0,0,0.65), 0 0 0 1px rgba(79,240,160,0.08), 0 0 120px rgba(37,99,235,0.22)" : undefined,
            }}
          >
            <div style={{ height: BAR, display: "flex", alignItems: "center", gap: 9, padding: "0 18px", background: "linear-gradient(#111813, #0c120e)", borderBottom: `1px solid ${C.line}` }}>
              {["#ff5f57", "#febc2e", "#28c840"].map((c) => (
                <span key={c} style={{ width: 13, height: 13, borderRadius: 99, background: c, opacity: 0.9 }} />
              ))}
              <div style={{ flex: 1, display: "flex", justifyContent: "center" }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8, height: 28, padding: "0 18px", borderRadius: 8, background: "rgba(240,247,255,0.06)", border: `1px solid ${C.line}`, fontFamily: SANS, fontSize: 14, color: C.fg2 }}>
                  <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke={C.green} strokeWidth="2.4"><rect x="4" y="11" width="16" height="10" rx="2" /><path d="M8 11V7a4 4 0 0 1 8 0v4" /></svg>
                  {url}
                </div>
              </div>
              <span style={{ width: 57 }} />
            </div>
            <div style={{ width, height: UI_H * s, position: "relative", overflow: "hidden" }}>
              <div style={{ position: "absolute", left: 0, top: 0, width: UI_W, height: UI_H, transformOrigin: "0 0", transform: `scale(${s})` }}>
                {children}
                {overlay}
              </div>
            </div>
          </div>
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

/* A spotlight on part of the UI: the rest dims, the region gets a glowing outline and an optional label. */
export const Focus: React.FC<{
  x: number;
  y: number;
  w: number;
  h: number;
  at: number;
  out?: number;
  label?: string;
  side?: "top" | "bottom" | "left" | "right";
  color?: string;
  dim?: number;
  radius?: number;
  fontSize?: number;
}> = ({ x, y, w, h, at, out, label, side = "top", color = C.accentText, dim = 0.62, radius = 12, fontSize = 15 }) => {
  const f = useCurrentFrame();
  const show = interpolate(f, [at, at + 16], [0, 1], { ...clamp, easing: EASE_OUT }) * (out === undefined ? 1 : interpolate(f, [out, out + 12], [1, 0], clamp));
  const grow = interpolate(f, [at, at + 22], [10, 0], { ...clamp, easing: EASE_OUT });
  const pad = 6;
  const pulse = 0.55 + 0.45 * Math.sin((f - at) / 9);
  const labelPos: React.CSSProperties =
    side === "top" ? { left: 0, bottom: "100%", marginBottom: 12 }
    : side === "bottom" ? { left: 0, top: "100%", marginTop: 12 }
    : side === "left" ? { right: "100%", top: 0, marginRight: 14 }
    : { left: "100%", top: 0, marginLeft: 14 };
  return (
    <div style={{ position: "absolute", inset: 0, pointerEvents: "none", opacity: show }}>
      <div
        style={{
          position: "absolute",
          left: x - pad - grow,
          top: y - pad - grow,
          width: w + 2 * (pad + grow),
          height: h + 2 * (pad + grow),
          borderRadius: radius,
          boxShadow: `0 0 0 4000px rgba(2,5,14,${dim}), 0 0 ${18 + 14 * pulse}px color-mix(in srgb, ${color} 55%, transparent)`,
          border: `2px solid ${color}`,
        }}
      >
        {label && (
          <div
            style={{
              position: "absolute",
              ...labelPos,
              whiteSpace: "nowrap",
              padding: `${fontSize * 0.4}px ${fontSize * 0.8}px`,
              borderRadius: 999,
              background: color,
              color: "#03101f",
              fontFamily: SANS,
              fontWeight: 700,
              fontSize,
              boxShadow: `0 8px 28px color-mix(in srgb, ${color} 45%, transparent)`,
            }}
          >
            {label}
          </div>
        )}
      </div>
    </div>
  );
};

/* The speed a recording is played at, shown honestly in the corner. */
export const SpeedBadge: React.FC<{ rate: number; at?: number; out?: number; x?: number; y?: number }> = ({ rate, at = 0, out, x = 1700, y = 70 }) => {
  const f = useCurrentFrame();
  const o = interpolate(f, [at, at + 12], [0, 1], clamp) * (out === undefined ? 1 : interpolate(f, [out, out + 10], [1, 0], clamp));
  return (
    <div style={{ position: "absolute", left: x, top: y, opacity: o, display: "flex", alignItems: "center", gap: 8, padding: "8px 16px", borderRadius: 999, background: "rgba(4,9,21,0.78)", border: `1px solid ${C.lineStrong}`, fontFamily: MONO, fontSize: 18, fontWeight: 600, color: C.fg2 }}>
      <svg width="16" height="16" viewBox="0 0 24 24" fill={C.accentText}><path d="M3 5v14l9-7zM12 5v14l9-7z" /></svg>
      {rate}× · real session
    </div>
  );
};
