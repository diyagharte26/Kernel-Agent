import React from "react";
import { Img, staticFile } from "remotion";
import { C, SANS } from "../theme";

/* The product's own mark and wordmark: "Kernel" in the text colour, "Agent" in phosphor green, as the app draws it. */
export const Wordmark: React.FC<{ size?: number; gap?: number; mode?: "dark" | "light"; style?: React.CSSProperties }> = ({ size = 120, gap, mode = "dark", style }) => (
  <div style={{ display: "flex", alignItems: "center", gap: gap ?? size * 0.28, ...style }}>
    <Img src={staticFile("brand/logo.png")} style={{ width: size * 1.05, height: size * 1.05 }} />
    <span style={{ fontFamily: SANS, fontWeight: 800, fontSize: size, letterSpacing: "-0.03em", lineHeight: 1 }}>
      <span style={{ color: mode === "light" ? "#0b1a12" : C.fg }}>Kernel</span>
      <span style={{ color: mode === "light" ? "#0f9a55" : C.accentText }}>Agent</span>
    </span>
  </div>
);
