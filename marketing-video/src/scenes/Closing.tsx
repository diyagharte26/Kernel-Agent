import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";
import { Backdrop } from "../components/Backdrop";
import { Wordmark } from "../components/Brand";
import { Chip, Eyebrow, Kinetic } from "../components/Type";
import { BRAND_GRADIENT, C, EASE_OUT, MONO, SANS, clamp } from "../theme";

/* 13 · What it means for the business. Every figure below comes from the sessions shown in this film. */
const ROWS = [
  { big: "Faster answers.", proof: "23 tool calls on a two-node HANA cluster · one question · 35 s" },
  { big: "Safer changes.", proof: "Every change is a plan with rollback, approved by a person" },
  { big: "Knowledge that stays.", proof: "Every outcome recorded and recalled next time" },
];

export const Value: React.FC = () => {
  const f = useCurrentFrame();
  return (
    <AbsoluteFill>
      <Backdrop glow={0.9} />
      <div style={{ position: "absolute", left: 190, top: 170 }}>
        <Eyebrow at={0}>For the business</Eyebrow>
      </div>
      <div style={{ position: "absolute", left: 190, top: 260, display: "flex", flexDirection: "column", gap: 54 }}>
        {ROWS.map((r, i) => {
          const at = 10 + i * 48;
          const t = interpolate(f, [at, at + 26], [0, 1], { ...clamp, easing: EASE_OUT });
          return (
            <div key={r.big} style={{ display: "flex", flexDirection: "column", gap: 14, opacity: t, translate: `${(1 - t) * -60}px 0px`, filter: `blur(${(1 - t) * 10}px)` }}>
              <div style={{ fontFamily: SANS, fontSize: 104, fontWeight: 760, letterSpacing: "-0.045em", lineHeight: 1, backgroundImage: i === 0 ? BRAND_GRADIENT : undefined, WebkitBackgroundClip: i === 0 ? "text" : undefined, color: i === 0 ? "transparent" : C.fg }}>
                {r.big}
              </div>
              <div style={{ fontFamily: MONO, fontSize: 26, color: C.fg2, opacity: interpolate(f, [at + 16, at + 32], [0, 1], clamp) }}>
                <span style={{ color: C.green }}>▍</span> {r.proof}
              </div>
            </div>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};

/* 14 · The end card. */
export const EndCard: React.FC<{ cta?: string }> = ({ cta = "See it on your own fleet" }) => {
  const f = useCurrentFrame();
  const logo = interpolate(f, [0, 30], [0, 1], { ...clamp, easing: EASE_OUT });
  const out = interpolate(f, [250, 270], [1, 0], clamp);
  return (
    <AbsoluteFill style={{ opacity: out, backgroundColor: "#000" }}>
      <Backdrop glow={1} />
      <AbsoluteFill style={{ alignItems: "center", justifyContent: "center", flexDirection: "column", gap: 46 }}>
        <div style={{ opacity: logo, scale: String(interpolate(logo, [0, 1], [0.85, 1])), filter: `blur(${(1 - logo) * 16}px)` }}>
          <Wordmark size={132} />
        </div>
        <Kinetic text="Bring your own LLM. Connect your infrastructure. *Talk to your fleet.*" at={24} size={52} weight={600} maxWidth={1500} stagger={2} />
        <div style={{ display: "flex", gap: 16, flexWrap: "wrap", justifyContent: "center", maxWidth: 1500 }}>
          <Chip at={70} size={22}>SAP & Linux on SUSE</Chip>
          <Chip at={76} size={22} color={C.green}>Human-approved changes</Chip>
          <Chip at={82} size={22}>OpenAI · Anthropic · OpenRouter · Ollama</Chip>
          <Chip at={88} size={22} color={C.green}>One binary · Linux · macOS · Windows</Chip>
        </div>
        <div
          style={{
            marginTop: 20,
            opacity: interpolate(f, [110, 130], [0, 1], clamp),
            translate: `0px ${interpolate(f, [110, 134], [20, 0], { ...clamp, easing: EASE_OUT })}px`,
            padding: "22px 44px",
            borderRadius: 999,
            background: `linear-gradient(100deg, ${C.blue}, ${C.green})`,
            boxShadow: `0 0 ${50 + 16 * Math.sin(f / 10)}px rgba(34,229,132,0.55)`,
            fontFamily: SANS,
            fontSize: 32,
            fontWeight: 700,
            color: "#04140b",
          }}
        >
          {cta} →
        </div>
      </AbsoluteFill>
    </AbsoluteFill>
  );
};
