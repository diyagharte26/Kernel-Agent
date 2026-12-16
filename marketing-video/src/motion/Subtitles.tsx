import React from "react";
import type { Caption } from "@remotion/captions";
import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from "remotion";
import { SANS, clamp } from "../theme";

/* Burned-in subtitles: one line in a dark plate at the bottom, readable over the dark and the light scenes. */
export const Captions: React.FC<{ captions: Caption[] }> = ({ captions }) => {
  const frame = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = (frame / fps) * 1000;
  const cap = captions.find((c) => t >= c.startMs && t < c.endMs);
  if (!cap) return null;
  const from = (cap.startMs / 1000) * fps, to = (cap.endMs / 1000) * fps;
  const show = interpolate(frame, [from, from + 5, to - 5, to], [0, 1, 1, 0], clamp);
  return (
    <AbsoluteFill style={{ justifyContent: "flex-end", alignItems: "center", paddingBottom: 30 }}>
      <div style={{ opacity: show, translate: `0 ${(1 - show) * 8}px`, whiteSpace: "nowrap", padding: "11px 26px 13px", borderRadius: 14, background: "rgba(5,8,6,0.84)", border: "1px solid rgba(255,255,255,0.14)",
        boxShadow: "0 10px 30px rgba(5,8,6,0.28)", color: "#f2faf5", fontFamily: SANS, fontWeight: 520, fontSize: 34, lineHeight: 1.25, letterSpacing: "-0.005em" }}>
        {cap.text}
      </div>
    </AbsoluteFill>
  );
};
