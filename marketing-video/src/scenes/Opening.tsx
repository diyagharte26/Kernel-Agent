import React from "react";
import { AbsoluteFill, interpolate, random, useCurrentFrame } from "remotion";
import { Backdrop } from "../components/Backdrop";
import { Wordmark } from "../components/Brand";
import { Body, Kinetic } from "../components/Type";
import { C, EASE_IN, EASE_OUT, MONO, SANS, clamp } from "../theme";

/* 1 · The hook: the problem in two lines. */
export const Hook: React.FC = () => {
  const f = useCurrentFrame();
  return (
    <AbsoluteFill>
      <Backdrop glow={interpolate(f, [0, 60], [0.25, 0.7], clamp)} />
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center", padding: "0 200px" }}>
        <div style={{ position: "absolute" }}>
          <Kinetic text="Your SAP landscape runs on *Linux.*" at={12} size={110} out={92} />
        </div>
        <div style={{ position: "absolute" }}>
          <Kinetic text="When it breaks, the answers are *everywhere.*" at={108} size={104} out={196} maxWidth={1500} />
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};

/* 2 · Everywhere: the real tools and commands an engineer juggles, drifting apart, then pulled into one point. */
const TOOLS = ["Trento", "SUSE Multi-Linux Manager", "Prometheus", "Loki", "SSH × 6 hosts", "SUSE documentation", "Pacemaker", "SAP HANA", "Runbooks", "Tickets"];
const CMDS = ["crm_mon -1 -r", "hdbnsutil -sr_state", "zypper lp", "journalctl -u chronyd", "SAPHanaSR-showAttr", "df -h /hana", "systemctl --failed", "sbd -d /dev/sbd list", "klp status", "free -h"];

export const Scatter: React.FC = () => {
  const f = useCurrentFrame();
  const pull = interpolate(f, [150, 204], [0, 1], { ...clamp, easing: EASE_IN });
  const flash = interpolate(f, [196, 206, 240], [0, 1, 0], clamp);
  const items = [...TOOLS.map((t) => ({ t, mono: false })), ...CMDS.map((t) => ({ t, mono: true }))];
  return (
    <AbsoluteFill>
      <Backdrop glow={0.6} />
      {items.map((it, i) => {
        // An even ring around the headline, jittered so it never looks like a grid.
        const angle = (i / items.length) * Math.PI * 2 + (random(`a${i}`) - 0.5) * 0.25;
        const ring = i % 2 === 0 ? 1 : 0.78;
        const x0 = 960 + Math.cos(angle) * (700 + random(`r${i}`) * 90) * ring;
        const y0 = 540 + Math.sin(angle) * (380 + random(`q${i}`) * 50) * ring;
        const drift = 1 + f / 400;
        const x = 960 + (x0 - 960) * drift + Math.sin(f / 50 + i) * 14;
        const y = 540 + (y0 - 540) * drift + Math.cos(f / 60 + i * 2) * 10;
        const appear = interpolate(f, [4 + i * 4, 22 + i * 4], [0, 1], { ...clamp, easing: EASE_OUT });
        const depth = 0.75 + random(`d${i}`) * 0.5;
        return (
          <div
            key={i}
            style={{
              position: "absolute",
              left: interpolate(pull, [0, 1], [x, 960]),
              top: interpolate(pull, [0, 1], [y, 540]),
              translate: "-50% -50%",
              scale: String(depth * appear * interpolate(pull, [0, 1], [1, 0.15])),
              opacity: appear * interpolate(pull, [0.6, 1], [1, 0], clamp) * (0.55 + 0.45 * depth),
              filter: `blur(${(1.25 - depth) * 4}px)`,
              padding: it.mono ? "14px 22px" : "18px 28px",
              borderRadius: 16,
              background: it.mono ? "rgba(3,7,18,0.85)" : "rgba(12,26,51,0.82)",
              border: `1px solid ${it.mono ? "rgba(163,230,53,0.25)" : C.lineStrong}`,
              boxShadow: "0 20px 50px rgba(0,0,0,0.45)",
              fontFamily: it.mono ? MONO : SANS,
              fontSize: it.mono ? 26 : 32,
              fontWeight: it.mono ? 500 : 650,
              color: it.mono ? "#9be7c4" : C.fg,
              whiteSpace: "nowrap",
            }}
          >
            {it.mono ? <span style={{ color: C.muted }}>$ </span> : null}
            {it.t}
          </div>
        );
      })}
      <AbsoluteFill style={{ justifyContent: "center", alignItems: "center" }}>
        <div style={{ position: "absolute", width: 1300, height: 360, borderRadius: "50%", background: "radial-gradient(closest-side, rgba(4,9,21,0.92), transparent)" }} />
        <Kinetic text="Ten places to look. One *outage.*" at={30} size={92} out={140} />
      </AbsoluteFill>
      <AbsoluteFill style={{ opacity: flash, background: "radial-gradient(circle at 50% 50%, rgba(180,220,255,0.95), rgba(34,229,132,0.5) 25%, transparent 60%)" }} />
    </AbsoluteFill>
  );
};

/* 3 · The answer: KernelAgent, and what it is in one line. */
export const Reveal: React.FC = () => {
  const f = useCurrentFrame();
  const logoIn = interpolate(f, [0, 34], [0, 1], { ...clamp, easing: EASE_OUT });
  const sweep = interpolate(f, [24, 70], [-30, 130], clamp);
  return (
    <AbsoluteFill>
      <Backdrop glow={interpolate(f, [0, 40], [1.2, 0.9], clamp)} />
      {[0, 1, 2].map((i) => {
        const t = interpolate(f, [i * 7, 60 + i * 7], [0, 1], { ...clamp, easing: EASE_OUT });
        return (
          <div key={i} style={{ position: "absolute", left: 960, top: 430, width: 1400 * t, height: 1400 * t, translate: "-50% -50%", borderRadius: "50%", border: `2px solid rgba(79,240,160,${0.5 * (1 - t)})` }} />
        );
      })}
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", flexDirection: "column", gap: 54 }}>
        <div style={{ position: "relative", opacity: logoIn, scale: String(interpolate(logoIn, [0, 1], [0.7, 1])), filter: `blur(${interpolate(logoIn, [0, 1], [20, 0])}px)` }}>
          <Wordmark size={150} />
          <div
            style={{
              position: "absolute",
              inset: 0,
              background: `linear-gradient(105deg, transparent ${sweep - 12}%, rgba(255,255,255,0.55) ${sweep}%, transparent ${sweep + 12}%)`,
              mixBlendMode: "overlay",
            }}
          />
        </div>
        <div style={{ display: "flex", flexDirection: "column", alignItems: "center", gap: 22, marginTop: 10 }}>
          <Kinetic text="Talk to your fleet in *plain English.*" at={44} size={76} weight={650} />
          <Body at={78} size={34} style={{ textAlign: "center" }}>
            The AI operations agent for SAP and Linux fleets on SUSE.
          </Body>
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
