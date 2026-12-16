import React from "react";
import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";
import { C } from "../theme";

/* The stage every scene stands on: deep navy, slow aurora in the brand blue and green, a receding grid and grain. */
export const Backdrop: React.FC<{ glow?: number; grid?: boolean; tint?: "blue" | "green" | "warn" }> = ({ glow = 1, grid = true, tint = "blue" }) => {
  const f = useCurrentFrame();
  const a = Math.sin(f / 90) * 120, b = Math.cos(f / 110) * 90;
  const second = tint === "green" ? "163,230,53" : tint === "warn" ? "251,191,36" : "163,230,53";
  const first = tint === "warn" ? "248,113,113" : "37,99,235";
  return (
    <AbsoluteFill style={{ backgroundColor: C.page, overflow: "hidden" }}>
      <AbsoluteFill
        style={{
          opacity: glow,
          background: [
            `radial-gradient(900px 620px at ${560 + a}px ${300 + b}px, rgba(${first},0.30), transparent 70%)`,
            `radial-gradient(780px 560px at ${1420 - a}px ${780 - b}px, rgba(${second},0.16), transparent 70%)`,
            `radial-gradient(1200px 700px at 960px 1180px, rgba(34,229,132,0.20), transparent 70%)`,
          ].join(","),
        }}
      />
      {grid && (
        <div
          style={{
            position: "absolute",
            left: -960,
            right: -960,
            top: 560,
            height: 1100,
            transformOrigin: "50% 0%",
            transform: "perspective(900px) rotateX(64deg)",
            backgroundImage:
              "linear-gradient(rgba(79,240,160,0.16) 1px, transparent 1px), linear-gradient(90deg, rgba(79,240,160,0.16) 1px, transparent 1px)",
            backgroundSize: "88px 88px",
            backgroundPosition: `0px ${(f * 0.9) % 88}px`,
            maskImage: "linear-gradient(to bottom, transparent 0%, black 30%, black 55%, transparent 100%)",
            WebkitMaskImage: "linear-gradient(to bottom, transparent 0%, black 30%, black 55%, transparent 100%)",
            opacity: interpolate(glow, [0, 1], [0.2, 0.55]),
          }}
        />
      )}
      <AbsoluteFill
        style={{
          opacity: 0.07,
          mixBlendMode: "overlay",
          backgroundImage:
            "url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='220' height='220'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='0.9' numOctaves='2' stitchTiles='stitch'/></filter><rect width='100%' height='100%' filter='url(%23n)'/></svg>\")",
        }}
      />
      <AbsoluteFill style={{ background: "radial-gradient(ellipse at center, transparent 55%, rgba(0,0,0,0.55) 100%)" }} />
    </AbsoluteFill>
  );
};
