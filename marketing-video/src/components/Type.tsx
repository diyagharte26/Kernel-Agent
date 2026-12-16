import React from "react";
import { interpolate, useCurrentFrame } from "remotion";
import { BRAND_GRADIENT, C, EASE_IN, EASE_OUT, MONO, SANS, clamp } from "../theme";

/* Text that arrives word by word: rising, sharpening out of a blur. Wrap words in *asterisks* to paint them in
   the brand gradient. `out` fades the whole line away at that frame. */
export const Kinetic: React.FC<{
  text: string;
  at?: number;
  stagger?: number;
  size?: number;
  weight?: number;
  color?: string;
  out?: number;
  align?: "left" | "center";
  lineHeight?: number;
  maxWidth?: number;
  style?: React.CSSProperties;
}> = ({ text, at = 0, stagger = 3, size = 96, weight = 700, color = C.fg, out, align = "center", lineHeight = 1.06, maxWidth, style }) => {
  const f = useCurrentFrame();
  const words = text.split(" ");
  let painted = false;
  const exit = out === undefined ? 1 : interpolate(f, [out, out + 14], [1, 0], { ...clamp, easing: EASE_IN });
  const exitY = out === undefined ? 0 : interpolate(f, [out, out + 14], [0, -24], { ...clamp, easing: EASE_IN });
  return (
    <div
      style={{
        fontFamily: SANS,
        fontSize: size,
        fontWeight: weight,
        letterSpacing: "-0.035em",
        lineHeight,
        color,
        textAlign: align,
        maxWidth,
        opacity: exit,
        translate: `0px ${exitY}px`,
        textWrap: "balance",
        ...style,
      }}
    >
      {words.map((raw, i) => {
        const startsPaint = raw.startsWith("*");
        if (startsPaint) painted = true;
        const isPainted = painted;
        if (raw.endsWith("*")) painted = false;
        const word = raw.replace(/\*/g, "");
        const t0 = at + i * stagger;
        return (
          <span
            key={i}
            style={{
              display: "inline-block",
              whiteSpace: "pre",
              opacity: interpolate(f, [t0, t0 + 16], [0, 1], clamp),
              translate: `0px ${interpolate(f, [t0, t0 + 22], [0.5 * size, 0], { ...clamp, easing: EASE_OUT })}px`,
              filter: `blur(${interpolate(f, [t0, t0 + 18], [14, 0], clamp)}px)`,
              ...(isPainted
                ? { backgroundImage: BRAND_GRADIENT, WebkitBackgroundClip: "text", backgroundClip: "text", color: "transparent", paddingBottom: "0.08em" }
                : {}),
            }}
          >
            {word}
            {i < words.length - 1 ? " " : ""}
          </span>
        );
      })}
    </div>
  );
};

/* A small mono label above a heading: "01 · INVESTIGATE". */
export const Eyebrow: React.FC<{ children: React.ReactNode; at?: number; color?: string; style?: React.CSSProperties }> = ({ children, at = 0, color = C.accentText, style }) => {
  const f = useCurrentFrame();
  return (
    <div
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 14,
        fontFamily: MONO,
        fontSize: 22,
        fontWeight: 600,
        letterSpacing: "0.18em",
        textTransform: "uppercase",
        color,
        opacity: interpolate(f, [at, at + 14], [0, 1], clamp),
        translate: `${interpolate(f, [at, at + 20], [-24, 0], { ...clamp, easing: EASE_OUT })}px 0px`,
        ...style,
      }}
    >
      <span style={{ width: interpolate(f, [at, at + 20], [0, 36], { ...clamp, easing: EASE_OUT }), height: 2, background: color, borderRadius: 2 }} />
      {children}
    </div>
  );
};

/* Supporting copy that fades up as one block. */
export const Body: React.FC<{ children: React.ReactNode; at?: number; size?: number; color?: string; style?: React.CSSProperties }> = ({ children, at = 0, size = 36, color = C.fg2, style }) => {
  const f = useCurrentFrame();
  return (
    <div
      style={{
        fontFamily: SANS,
        fontSize: size,
        fontWeight: 450,
        lineHeight: 1.4,
        letterSpacing: "-0.01em",
        color,
        opacity: interpolate(f, [at, at + 18], [0, 1], clamp),
        translate: `0px ${interpolate(f, [at, at + 24], [22, 0], { ...clamp, easing: EASE_OUT })}px`,
        textWrap: "pretty",
        ...style,
      }}
    >
      {children}
    </div>
  );
};

/* A rounded chip: "Read-only", "MCP", "4× speed". */
export const Chip: React.FC<{ children: React.ReactNode; at?: number; color?: string; size?: number; mono?: boolean; style?: React.CSSProperties }> = ({ children, at = 0, color = C.accentText, size = 22, mono, style }) => {
  const f = useCurrentFrame();
  return (
    <div
      style={{
        display: "inline-flex",
        alignItems: "center",
        gap: 10,
        padding: `${size * 0.42}px ${size * 0.85}px`,
        borderRadius: 999,
        fontFamily: mono ? MONO : SANS,
        fontSize: size,
        fontWeight: 600,
        color,
        background: `color-mix(in srgb, ${color} 13%, rgba(4,9,21,0.85))`,
        border: `1px solid color-mix(in srgb, ${color} 38%, transparent)`,
        boxShadow: `0 0 30px color-mix(in srgb, ${color} 18%, transparent)`,
        opacity: interpolate(f, [at, at + 12], [0, 1], clamp),
        scale: interpolate(f, [at, at + 18], [0.85, 1], { ...clamp, easing: EASE_OUT }),
        whiteSpace: "nowrap",
        ...style,
      }}
    >
      {children}
    </div>
  );
};
