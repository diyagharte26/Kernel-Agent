import React from "react";
import { Video } from "@remotion/media";
import { AbsoluteFill, Img, interpolate, staticFile, useCurrentFrame } from "remotion";
import { Backdrop } from "../components/Backdrop";
import { IconTile } from "../components/Icons";
import { Focus, Screen, SpeedBadge } from "../components/Screen";
import { Body, Chip, Eyebrow, Kinetic } from "../components/Type";
import { C, EASE_OUT, SANS, clamp } from "../theme";

const pic = (name: string) => <Img src={staticFile(`ui/${name}.png`)} style={{ width: 1440, height: 900, display: "block" }} />;

/* 10 · Root cause analysis: a real report, scrolled through to its Markdown and PDF downloads. */
export const Rca: React.FC = () => (
  <AbsoluteFill>
    <Backdrop glow={0.8} />
    <Screen
      width={1180}
      enter={0}
      tilt={[{ at: 0, rx: 0, ry: -16 }, { at: 40, rx: 0, ry: -7 }, { at: 330, rx: 0, ry: -4 }]}
      cam={[
        { at: 0, x: 760, y: 450, zoom: 1, cx: 1240 },
        { at: 330, x: 740, y: 440, zoom: 1.05, cx: 1250 },
      ]}
      overlay={<Focus x={1160} y={262} w={200} h={40} at={292} label="Markdown · PDF" side="bottom" color={C.green} fontSize={20} dim={0.4} />}
    >
      <Video src={staticFile("rec/rca.mp4")} trimBefore={90} playbackRate={1.6} muted style={{ width: 1440, height: 900, display: "block" }} />
    </Screen>
    <div style={{ position: "absolute", left: 110, top: 290, width: 520 }}>
      <Eyebrow at={6}>Root cause analysis</Eyebrow>
      <div style={{ height: 26 }} />
      <Kinetic text="From symptom to *root cause.* Written up." at={14} size={72} align="left" maxWidth={520} />
      <div style={{ height: 30 }} />
      <Body at={56} size={30}>A timeline from Loki and Trento, quoted command evidence and SUSE documentation links, as Markdown or PDF.</Body>
      <div style={{ display: "flex", flexDirection: "column", gap: 14, marginTop: 36, alignItems: "flex-start" }}>
        <Chip at={110} size={22}>Checked against what was actually run</Chip>
        <Chip at={128} size={22} color={C.green}>Unverified links removed</Chip>
      </div>
    </div>
    <SpeedBadge rate={1.6} at={20} x={110} y={960} />
  </AbsoluteFill>
);

/* 11 · Learning: runbooks, incident memory and the documentation index, each brought to the front in turn. */
const PANELS = [
  { name: "settings-skills", chip: "21 runbooks · 2 learned from your team's work", color: C.accentText },
  { name: "settings-incident-memory", chip: "Every outcome becomes an incident, recalled next time", color: C.warn },
  { name: "settings-documentation", chip: "4,847 sections of SUSE documentation, indexed locally", color: C.green },
];
const TURNS = [30, 125, 220];
const SLOTS = [
  { cx: 960, zoom: 1.0, ry: 0, dim: 0 },
  { cx: 1660, zoom: 0.5, ry: -28, dim: 0.55 },
  { cx: 260, zoom: 0.5, ry: 28, dim: 0.55 },
];

export const Learning: React.FC = () => {
  const f = useCurrentFrame();
  const active = TURNS.filter((t) => f >= t + 10).length - 1;
  return (
    <AbsoluteFill>
      <Backdrop glow={0.8} />
      <AbsoluteFill style={{ alignItems: "center", paddingTop: 70, gap: 20 }}>
        <Eyebrow at={0}>Memory and knowledge</Eyebrow>
        <Kinetic text="It learns *your* environment." at={6} size={80} />
      </AbsoluteFill>
      {PANELS.map((p, i) => {
        // Where this panel stands at each turn (centre, right, left): it moves for 30 frames, then holds.
        const slotAt = (k: number) => SLOTS[(i - k + 3) % 3];
        const stops = TURNS.flatMap((t, k) => [{ at: t, slot: k === 0 ? slotAt(0) : slotAt(k - 1) }, { at: t + 30, slot: slotAt(k) }]);
        const cam = stops.map(({ at, slot }) => ({ at, x: 900, y: 360, zoom: slot.zoom, cx: slot.cx, cy: 640 }));
        const tilt = stops.map(({ at, slot }) => ({ at, rx: 0, ry: slot.ry }));
        const dim = interpolate(f, stops.map(({ at }) => at), stops.map(({ slot }) => slot.dim), clamp);
        const front = (i - Math.max(active, 0) + 3) % 3 === 0;
        return (
          <AbsoluteFill key={p.name} style={{ zIndex: front ? 2 : 1, filter: `brightness(${1 - dim})`, opacity: interpolate(f, [i * 8, i * 8 + 20], [0, 1], clamp) }}>
            <Screen width={1180} cam={cam} tilt={tilt}>{pic(p.name)}</Screen>
          </AbsoluteFill>
        );
      })}
      {PANELS.map((p, i) => {
        const t = TURNS[i];
        const o = interpolate(f, [t + 14, t + 26, (TURNS[i + 1] ?? 999) + 2, (TURNS[i + 1] ?? 999) + 12], [0, 1, 1, 0], clamp);
        return (
          <div key={p.chip} style={{ position: "absolute", left: 960, top: 985, translate: "-50% 0", opacity: o, zIndex: 3 }}>
            <Chip at={t + 14} size={26} color={p.color}>{p.chip}</Chip>
          </div>
        );
      })}
    </AbsoluteFill>
  );
};

/* 12 · Enterprise: governance that already ships, next to the real audit log. */
const BADGES = [
  { icon: "users", title: "Role profiles", text: "RCA investigator, cluster doctor, your own", color: C.accentText },
  { icon: "audit", title: "Tamper-evident audit log", text: "Hash-chained: every command and decision", color: C.green },
  { icon: "lock", title: "Secrets encrypted at rest", text: "Never returned by the API or shown to the model", color: C.warn },
  { icon: "clock", title: "Scheduled checks", text: "Health and compliance reports by email or Teams", color: C.accentText },
  { icon: "box", title: "Runs anywhere", text: "One binary for Linux, macOS and Windows", color: C.green },
  { icon: "terminal", title: "Web, terminal and API", text: "The same permissions everywhere", color: C.warn },
];

export const Enterprise: React.FC = () => {
  const f = useCurrentFrame();
  return (
    <AbsoluteFill>
      <Backdrop glow={0.8} />
      <Screen
        width={980}
        enter={0}
        tilt={[{ at: 0, rx: 4, ry: 26 }, { at: 330, rx: 0, ry: 16 }]}
        cam={[{ at: 0, x: 860, y: 380, zoom: 1.05, cx: 520, cy: 560 }, { at: 330, x: 860, y: 360, zoom: 1.18, cx: 520, cy: 560 }]}
        overlay={<Focus x={1280} y={26} w={122} h={40} at={120} label="Verify the chain" side="bottom" color={C.green} fontSize={18} dim={0.35} />}
      >
        {pic("settings-audit-log")}
      </Screen>
      <div style={{ position: "absolute", left: 1010, top: 150, width: 820 }}>
        <Eyebrow at={8}>Governance</Eyebrow>
        <div style={{ height: 22 }} />
        <Kinetic text="Ready for the *audit,* not just the outage." at={14} size={64} align="left" maxWidth={820} />
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 20, marginTop: 50 }}>
          {BADGES.map((b, i) => {
            const at = 50 + i * 10;
            const t = interpolate(f, [at, at + 22], [0, 1], { ...clamp, easing: EASE_OUT });
            return (
              <div
                key={b.title}
                style={{
                  opacity: t,
                  translate: `0px ${(1 - t) * 30}px`,
                  display: "flex",
                  gap: 18,
                  alignItems: "flex-start",
                  padding: 22,
                  borderRadius: 20,
                  background: "rgba(8,19,38,0.8)",
                  border: `1px solid ${C.line}`,
                  fontFamily: SANS,
                }}
              >
                <IconTile name={b.icon} color={b.color} size={54} />
                <div>
                  <div style={{ fontSize: 25, fontWeight: 650, color: C.fg, letterSpacing: "-0.01em" }}>{b.title}</div>
                  <div style={{ fontSize: 19, lineHeight: 1.35, color: C.fg2, marginTop: 6 }}>{b.text}</div>
                </div>
              </div>
            );
          })}
        </div>
      </div>
    </AbsoluteFill>
  );
};
