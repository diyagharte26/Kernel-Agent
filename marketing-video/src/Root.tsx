import React from "react";
import { Composition, Folder } from "remotion";
import { Film, FILM_FRAMES, SCENES } from "./Film";
import { MOTION_FRAMES, MOTION_SCENES, MotionFilm } from "./motion/MotionFilm";
import { FPS, H, W } from "./theme";

export const RemotionRoot: React.FC = () => (
  <>
    {/* The motion film, in the style of the reference: about one minute. */}
    <Composition id="KernelAgentMotion" component={MotionFilm} durationInFrames={MOTION_FRAMES} fps={FPS} width={W} height={H} defaultProps={{ music: "audio/kernelagent-motion.wav", captions: true }} />
    <Folder name="Motion-Scenes">
      {MOTION_SCENES.map((s) => (
        <Composition key={s.id} id={s.id} component={s.component} durationInFrames={s.frames} fps={FPS} width={W} height={H} />
      ))}
    </Folder>
    {/* The first cut: a longer product walkthrough. */}
    <Composition id="KernelAgentFilm" component={Film} durationInFrames={FILM_FRAMES} fps={FPS} width={W} height={H} defaultProps={{ music: "audio/kernelagent-film.wav" }} />
    <Folder name="Scenes">
      {SCENES.map((s) => (
        <Composition key={s.id} id={s.id} component={s.component} durationInFrames={s.frames} fps={FPS} width={W} height={H} />
      ))}
    </Folder>
  </>
);
