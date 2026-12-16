import React from "react";
import { AbsoluteFill, Img, interpolate, staticFile, useCurrentFrame } from "remotion";
import { Backdrop } from "../components/Backdrop";
import { Icon } from "../components/Icons";
import { Focus, Screen } from "../components/Screen";
import { Eyebrow, Kinetic } from "../components/Type";
import { C, EASE_IN_OUT, EASE_OUT, MONO, SANS, clamp } from "../theme";

/* 6 · Architecture: one agent between the model you choose and the infrastructure you already run. */
type Node = { label: string; tag: string; x: number; y: number; at: number; color: string };
const CORE = { x: 960, y: 560, w: 400, h: 190 };
const LEFT: Node[] = ["OpenAI", "Anthropic", "OpenRouter", "Ollama", "Any OpenAI-compatible"].map((label, i) => ({ label, tag: "API", x: 150, y: 350 + i * 92, at: 40 + i * 6, color: C.accentText }));
const RIGHT: Node[] = [
  ["Trento", "MCP"], ["SUSE Multi-Linux Manager", "MCP"], ["Prometheus", "MCP"], ["Loki", "MCP"], ["Linux & SAP hosts", "SSH · read-only"],
].map(([label, tag], i) => ({ label, tag, x: 1350, y: 350 + i * 92, at: 92 + i * 6, color: C.green }));
const BOTTOM: Node[] = [
  ["SUSE documentation", "4,847 sections"], ["Runbooks", "21 skills"], ["Incident memory", "learns"],
].map(([label, tag], i) => ({ label, tag, x: 240 + i * 500, y: 880, at: 150 + i * 8, color: C.warn }));
const NODE_W = 420, NODE_H = 68, BOTTOM_W = 440;

function cubic(t: number, p0: number, p1: number, p2: number, p3: number) {
  const u = 1 - t;
  return u * u * u * p0 + 3 * u * u * t * p1 + 3 * u * t * t * p2 + t * t * t * p3;
}

const NodeCard: React.FC<{ n: Node; width: number }> = ({ n, width }) => {
  const f = useCurrentFrame();
  const t = interpolate(f, [n.at, n.at + 20], [0, 1], { ...clamp, easing: EASE_OUT });
  return (
    <div
      style={{
        position: "absolute",
        left: n.x,
        top: n.y,
        width,
        height: NODE_H,
        opacity: t,
        translate: `0px ${(1 - t) * 24}px`,
        display: "flex",
        alignItems: "center",
        gap: 14,
        padding: "0 22px",
        borderRadius: 16,
        background: "rgba(8,19,38,0.86)",
        border: `1px solid color-mix(in srgb, ${n.color} 30%, transparent)`,
        boxShadow: "0 18px 40px rgba(0,0,0,0.4)",
        fontFamily: SANS,
      }}
    >
      <span style={{ width: 10, height: 10, borderRadius: 99, background: n.color, boxShadow: `0 0 14px ${n.color}` }} />
      <span style={{ flex: 1, fontSize: 26, fontWeight: 600, color: C.fg, whiteSpace: "nowrap" }}>{n.label}</span>
      <span style={{ fontFamily: MONO, fontSize: 17, color: n.color, whiteSpace: "nowrap" }}>{n.tag}</span>
    </div>
  );
};

export const Architecture: React.FC = () => {
  const f = useCurrentFrame();
  const core = interpolate(f, [14, 40], [0, 1], { ...clamp, easing: EASE_OUT });
  const links = [
    ...LEFT.map((n) => ({ n, from: [n.x + NODE_W, n.y + NODE_H / 2], to: [CORE.x - CORE.w / 2, CORE.y], horiz: true })),
    ...RIGHT.map((n) => ({ n, from: [n.x, n.y + NODE_H / 2], to: [CORE.x + CORE.w / 2, CORE.y], horiz: true })),
    ...BOTTOM.map((n) => ({ n, from: [n.x + BOTTOM_W / 2, n.y], to: [CORE.x + (n.x + BOTTOM_W / 2 - 960) * 0.25, CORE.y + CORE.h / 2], horiz: false })),
  ];
  return (
    <AbsoluteFill>
      <Backdrop glow={0.7} grid={false} />
      <AbsoluteFill style={{ alignItems: "center", paddingTop: 70, gap: 22 }}>
        <Eyebrow at={0}>How it fits</Eyebrow>
        <Kinetic text="One agent. *Your* model. *Your* infrastructure." at={6} size={66} />
      </AbsoluteFill>
      <div style={{ position: "absolute", left: 150, top: 300, fontFamily: MONO, fontSize: 19, letterSpacing: "0.14em", color: C.accentText, opacity: interpolate(f, [34, 48], [0, 1], clamp) }}>BRING YOUR OWN LLM</div>
      <div style={{ position: "absolute", left: 1350, top: 300, fontFamily: MONO, fontSize: 19, letterSpacing: "0.14em", color: C.green, opacity: interpolate(f, [86, 100], [0, 1], clamp) }}>YOUR INFRASTRUCTURE</div>
      <svg width={1920} height={1080} style={{ position: "absolute", inset: 0 }}>
        <defs>
          <filter id="glow"><feGaussianBlur stdDeviation="3" /></filter>
        </defs>
        {links.map(({ n, from, to, horiz }, i) => {
          const [x0, y0] = from, [x3, y3] = to;
          const [x1, y1, x2, y2] = horiz ? [(x0 + x3) / 2, y0, (x0 + x3) / 2, y3] : [x0, (y0 + y3) / 2, x3, (y0 + y3) / 2];
          const d = `M${x0},${y0} C${x1},${y1} ${x2},${y2} ${x3},${y3}`;
          const draw = interpolate(f, [n.at + 14, n.at + 44], [0, 1], { ...clamp, easing: EASE_IN_OUT });
          // Data flowing towards the agent from the infrastructure and back out to the model.
          const period = 70;
          const t = ((f - n.at - 44 + i * 11) % period) / period;
          const toward = n.color !== C.accentText;
          const tt = toward ? t : 1 - t;
          const px = cubic(tt, x0, x1, x2, x3), py = cubic(tt, y0, y1, y2, y3);
          return (
            <g key={i}>
              <path d={d} pathLength={1} stroke={n.color} strokeOpacity={0.35} strokeWidth={2} fill="none" strokeDasharray={1} strokeDashoffset={1 - draw} />
              {f > n.at + 44 && (
                <>
                  <circle cx={px} cy={py} r={7} fill={n.color} opacity={0.5} filter="url(#glow)" />
                  <circle cx={px} cy={py} r={3.5} fill="#fff" />
                </>
              )}
            </g>
          );
        })}
      </svg>
      {LEFT.map((n) => <NodeCard key={n.label} n={n} width={NODE_W} />)}
      {RIGHT.map((n) => <NodeCard key={n.label} n={n} width={NODE_W} />)}
      {BOTTOM.map((n) => <NodeCard key={n.label} n={n} width={BOTTOM_W} />)}
      <div
        style={{
          position: "absolute",
          left: CORE.x - CORE.w / 2,
          top: CORE.y - CORE.h / 2,
          width: CORE.w,
          height: CORE.h,
          opacity: core,
          scale: String(interpolate(core, [0, 1], [0.8, 1])),
          borderRadius: 26,
          background: "linear-gradient(160deg, rgba(20,40,80,0.95), rgba(6,14,30,0.95))",
          border: "1px solid rgba(79,240,160,0.45)",
          boxShadow: `0 0 ${60 + 20 * Math.sin(f / 12)}px rgba(34,229,132,0.45), 0 30px 80px rgba(0,0,0,0.5)`,
          display: "flex",
          flexDirection: "column",
          alignItems: "center",
          justifyContent: "center",
          gap: 14,
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: 16 }}>
          <Img src={staticFile("brand/logo.png")} style={{ width: 58, height: 58 }} />
          <span style={{ fontFamily: SANS, fontWeight: 800, fontSize: 46, letterSpacing: "-0.03em" }}>
            <span style={{ color: C.fg }}>Kernel</span><span style={{ color: C.accentText }}>Agent</span>
          </span>
        </div>
        <span style={{ fontFamily: MONO, fontSize: 18, color: C.fg2 }}>agent · policy · approvals</span>
      </div>
      <div style={{ position: "absolute", left: 0, right: 0, top: 990, textAlign: "center", fontFamily: SANS, fontSize: 24, color: C.muted, opacity: interpolate(f, [200, 220], [0, 1], clamp) }}>
        One binary and one SQLite file. Runs on your own machine, next to your fleet.
      </div>
    </AbsoluteFill>
  );
};

/* 7 · Live metrics: a real Prometheus range query, drawn in the chat. */
export const Metrics: React.FC = () => {
  return (
    <AbsoluteFill>
      <Backdrop glow={0.8} tint="green" />
      <Screen
        width={1460}
        enter={0}
        tilt={[{ at: 0, rx: 18, ry: 0 }, { at: 50, rx: 0, ry: 0 }]}
        cam={[
          { at: 0, x: 720, y: 450, zoom: 0.86, cy: 640 },
          { at: 60, x: 720, y: 450, zoom: 0.86, cy: 640 },
          { at: 110, x: 850, y: 400, zoom: 1.5, cy: 610 },
          { at: 250, x: 850, y: 410, zoom: 1.58, cy: 610 },
        ]}
        overlay={<Focus x={334} y={225} w={1032} h={352} at={118} label="Prometheus range query, drawn by the engine" side="bottom" color={C.green} fontSize={14} dim={0.5} />}
      >
        <Img src={staticFile("ui/live-chart.png")} style={{ width: 1440, height: 900, display: "block" }} />
      </Screen>
      <AbsoluteFill style={{ height: 300, background: "linear-gradient(#0a0d0b 30%, rgba(4,9,21,0))" }} />
      <AbsoluteFill style={{ alignItems: "center", paddingTop: 64, gap: 20 }}>
        <Eyebrow at={4} color={C.green}>Live metrics</Eyebrow>
        <Kinetic text="Numbers from your monitoring. *Never from the model.*" at={10} size={64} />
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

export { Icon };
