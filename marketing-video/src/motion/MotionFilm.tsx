import React from "react";
import { Audio } from "@remotion/media";
import { TransitionSeries, linearTiming } from "@remotion/transitions";
import { AbsoluteFill, interpolate, staticFile, useVideoConfig } from "remotion";
import { flash, whip } from "./kit";
import { Captions } from "./Subtitles";
import { MOTION_CAPTIONS } from "./captions";
import * as S from "./scenes";
import { LEN, MOTION_FRAMES, TIMELINE } from "./timeline";

/* The motion film: fast, typed, built from cut-out pieces of the real UI; dark for the problem, light for the answer.
   Order and lengths are in timeline.ts, the subtitle lines in captions.ts. */
export const MOTION_SCENES = TIMELINE.map((t) => ({ ...t, component: (S as Record<string, React.FC>)[t.id] }));
export { MOTION_FRAMES };

export const MotionFilm: React.FC<{ music?: string; captions?: boolean }> = ({ music, captions = true }) => {
  const { durationInFrames, fps } = useVideoConfig();
  return (
    <AbsoluteFill style={{ backgroundColor: "#050806" }}>
      <TransitionSeries>
        {MOTION_SCENES.flatMap((s) => {
          const seq = (
            <TransitionSeries.Sequence key={s.id} name={s.id} durationInFrames={s.frames}>
              <s.component />
            </TransitionSeries.Sequence>
          );
          if (!s.next || s.next === "cut") return [seq];
          return [seq, <TransitionSeries.Transition key={`${s.id}-t`} presentation={s.next === "flash" ? flash() : whip()} timing={linearTiming({ durationInFrames: LEN[s.next] })} />];
        })}
      </TransitionSeries>
      {captions ? <Captions captions={MOTION_CAPTIONS} /> : null}
      {music ? (
        <Audio src={staticFile(music)} volume={(f) => interpolate(f, [0, 6, durationInFrames - 2 * fps, durationInFrames], [0, 1, 1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })} />
      ) : null}
    </AbsoluteFill>
  );
};
