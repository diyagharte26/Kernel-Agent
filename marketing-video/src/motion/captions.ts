import type { Caption } from "@remotion/captions";
import lines from "./captions.json";

/* The subtitle track. captions.json is written by audio/make_voice.py together with the narration, so every line
   comes on with its first spoken word. Change the wording there (the MOTION list), not here. */
export const MOTION_CAPTIONS: Caption[] = lines;
