import React from "react";
import { Video } from "@remotion/media";
import { AbsoluteFill, Img, interpolate, staticFile, useCurrentFrame } from "remotion";
import { Backdrop } from "../components/Backdrop";
import { Focus, Screen, SpeedBadge } from "../components/Screen";
import { Body, Chip, Eyebrow, Kinetic } from "../components/Type";
import { C, EASE_OUT, MONO, clamp } from "../theme";

const ui = (name: string) => <Img src={staticFile(`ui/${name}.png`)} style={{ width: 1440, height: 900, display: "block" }} />;

/* 4 · Mission control: the real start screen, with the live inventory, connectors and runbooks. */
export const MissionControl: React.FC = () => (
  <AbsoluteFill>
    <Backdrop glow={0.9} />
    <AbsoluteFill style={{ alignItems: "center", paddingTop: 70 }}>
      <Kinetic text="Your whole fleet. *One conversation.*" at={8} size={78} out={78} />
    </AbsoluteFill>
    <Screen
      width={1560}
      enter={0}
      tilt={[{ at: 0, rx: 24, ry: -10 }, { at: 70, rx: 0, ry: 0 }]}
      cam={[
        { at: 0, x: 720, y: 450, zoom: 0.68, cy: 640 },
        { at: 70, x: 720, y: 450, zoom: 0.72, cy: 600 },
        { at: 105, x: 570, y: 250, zoom: 1.85 },
        { at: 165, x: 640, y: 250, zoom: 1.85 },
        { at: 210, x: 990, y: 250, zoom: 1.85 },
        { at: 265, x: 860, y: 470, zoom: 1.3 },
        { at: 330, x: 860, y: 480, zoom: 1.36 },
      ]}
      overlay={
        <>
          <Focus x={284} y={210} w={274} h={70} at={112} out={160} label="6 hosts over SSH" side="bottom" />
          <Focus x={570} y={210} w={274} h={70} at={165} out={210} label="Trento · Multi-Linux Manager · Prometheus · Loki" side="bottom" color={C.green} />
          <Focus x={856} y={210} w={274} h={70} at={215} out={258} label="21 runbooks · 4,847 sections of SUSE docs" side="bottom" />
          <Focus x={628} y={494} w={332} h={146} at={278} label="One click: the whole HANA cluster" side="bottom" color={C.green} fontSize={14} />
        </>
      }
    >
      {ui("start")}
    </Screen>
  </AbsoluteFill>
);

/* 5 · Ask, then investigate: a real session, played at 3×. */
export const Investigate: React.FC = () => {
  const f = useCurrentFrame();
  return (
    <AbsoluteFill>
      <Backdrop glow={0.8} />
      <Screen
        width={1180}
        enter={0}
        tilt={[{ at: 0, rx: 0, ry: -16 }, { at: 40, rx: 0, ry: -7 }, { at: 420, rx: 0, ry: -4 }]}
        cam={[
          { at: 0, x: 760, y: 450, zoom: 1.0, cx: 1240 },
          { at: 420, x: 760, y: 430, zoom: 1.06, cx: 1250 },
        ]}
        overlay={<Focus x={284} y={803} w={1132} h={52} at={12} out={110} label="Plain English, no query language" side="top" fontSize={22} />}
      >
        <Video src={staticFile("rec/plan.mp4")} trimBefore={45} playbackRate={3} muted style={{ width: 1440, height: 900, display: "block" }} />
      </Screen>
      <div style={{ position: "absolute", left: 110, top: 290, width: 520 }}>
        <div style={{ position: "absolute", top: 0, opacity: interpolate(f, [140, 152], [1, 0], clamp) }}>
          <Eyebrow at={6}>01 · Ask</Eyebrow>
          <div style={{ height: 26 }} />
          <Kinetic text="Ask the way you'd ask a *colleague.*" at={14} size={74} align="left" maxWidth={520} />
          <div style={{ height: 30 }} />
          <Body at={50} size={30}>Hosts by name, by tag, or the whole fleet at once.</Body>
        </div>
        <div style={{ position: "absolute", top: 0, opacity: interpolate(f, [150, 160], [0, 1], clamp) }}>
          <Eyebrow at={152}>02 · Investigate</Eyebrow>
          <div style={{ height: 26 }} />
          <Kinetic text="It investigates. *Read-only.*" at={160} size={74} align="left" maxWidth={520} />
          <div style={{ height: 30 }} />
          <Body at={196} size={30}>It loads the runbook, checks the cluster on both nodes and shows every command it runs.</Body>
          <div style={{ display: "flex", flexDirection: "column", gap: 14, marginTop: 36, alignItems: "flex-start" }}>
            <Chip at={238} mono size={22}>skill_view · loads a runbook</Chip>
            <Chip at={256} mono size={22} color={C.green}>ssh_run · read-only checks</Chip>
            <Chip at={274} mono size={22}>mcp_* · Trento, Prometheus, Loki</Chip>
          </div>
        </div>
      </div>
      <SpeedBadge rate={3} at={20} x={110} y={960} />
    </AbsoluteFill>
  );
};

export { ui };
export const Mono: React.FC<{ children: React.ReactNode }> = ({ children }) => <span style={{ fontFamily: MONO }}>{children}</span>;
export const fadeUp = (f: number, at: number) => ({ opacity: interpolate(f, [at, at + 16], [0, 1], clamp), translate: `0px ${interpolate(f, [at, at + 22], [26, 0], { ...clamp, easing: EASE_OUT })}px` });
