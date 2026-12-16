import React from "react";
import { Audio } from "@remotion/media";
import { TransitionSeries, linearTiming } from "@remotion/transitions";
import { AbsoluteFill, interpolate, staticFile, useVideoConfig } from "remotion";
import { zoomBlur } from "./components/transitions";
import { Hook, Reveal, Scatter } from "./scenes/Opening";
import { EndCard, Value } from "./scenes/Closing";
import { Architecture, Metrics } from "./scenes/Platform";
import { Investigate, MissionControl } from "./scenes/Product";
import { Enterprise, Learning, Rca } from "./scenes/Proof";
import { Approve, Guardrails } from "./scenes/Safety";

/* The film, scene by scene. `frames` is each scene's own length; neighbours overlap by TRANSITION frames. */
export const SCENES: { id: string; component: React.FC; frames: number }[] = [
  { id: "Hook", component: Hook, frames: 210 },
  { id: "Scatter", component: Scatter, frames: 225 },
  { id: "Reveal", component: Reveal, frames: 180 },
  { id: "MissionControl", component: MissionControl, frames: 340 },
  { id: "Investigate", component: Investigate, frames: 420 },
  { id: "Architecture", component: Architecture, frames: 330 },
  { id: "Metrics", component: Metrics, frames: 250 },
  { id: "Guardrails", component: Guardrails, frames: 420 },
  { id: "Approve", component: Approve, frames: 480 },
  { id: "Rca", component: Rca, frames: 330 },
  { id: "Learning", component: Learning, frames: 330 },
  { id: "Enterprise", component: Enterprise, frames: 330 },
  { id: "Value", component: Value, frames: 220 },
  { id: "EndCard", component: EndCard, frames: 270 },
];

const TRANSITION = 18;
const CUT_AFTER = new Set(["Scatter"]);   // the flash at its end is the transition

export const FILM_FRAMES = SCENES.reduce((n, s) => n + s.frames, 0) - (SCENES.length - 1 - CUT_AFTER.size) * TRANSITION;

/* `music` is a file in public/. The default is the soundtrack made by audio/make_audio.py; pass another file name
   to use a different track, or "" for silence. */
export const Film: React.FC<{ music?: string }> = ({ music }) => {
  const { durationInFrames, fps } = useVideoConfig();
  return (
    <AbsoluteFill style={{ backgroundColor: "#0a0d0b" }}>
      <TransitionSeries>
        {SCENES.flatMap((s, i) => {
          const seq = (
            <TransitionSeries.Sequence key={s.id} name={s.id} durationInFrames={s.frames}>
              <s.component />
            </TransitionSeries.Sequence>
          );
          if (i === SCENES.length - 1 || CUT_AFTER.has(s.id)) return [seq];
          return [seq, <TransitionSeries.Transition key={`${s.id}-t`} presentation={zoomBlur()} timing={linearTiming({ durationInFrames: TRANSITION })} />];
        })}
      </TransitionSeries>
      {music ? (
        <Audio
          src={staticFile(music)}
          volume={(f) => interpolate(f, [0, 6, durationInFrames - 3 * fps, durationInFrames], [0, 1, 1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })}
        />
      ) : null}
    </AbsoluteFill>
  );
};
