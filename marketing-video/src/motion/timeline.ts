/* Order and length of the motion film. Kept free of React so scripts can read it too. */
export type Next = "whip" | "flash" | "cut";
export const MOTION_FPS = 30;
export const LEN: Record<Next, number> = { whip: 10, flash: 16, cut: 0 };

export const TIMELINE: { id: string; frames: number; next?: Next }[] = [
  { id: "M1Problem", frames: 150, next: "whip" },
  { id: "M2Logo", frames: 120, next: "whip" },
  { id: "M3Ticker", frames: 80, next: "whip" },
  { id: "M4Button", frames: 70, next: "whip" },
  { id: "M5Browser", frames: 150, next: "whip" },
  { id: "M6Checks", frames: 150, next: "whip" },
  { id: "M7Plan", frames: 170, next: "whip" },
  { id: "M8Later", frames: 70, next: "flash" },
  { id: "M9Turn", frames: 110, next: "whip" },
  { id: "M10Read", frames: 120, next: "whip" },
  { id: "M11Decide", frames: 140, next: "whip" },
  { id: "M12Run", frames: 140, next: "whip" },
  { id: "M13Refuse", frames: 110, next: "whip" },
  { id: "M14Flashes", frames: 228, next: "whip" },
  { id: "M15Control", frames: 150, next: "whip" },
  { id: "M16End", frames: 120 },
];

export const MOTION_FRAMES = TIMELINE.reduce((n, s) => n + s.frames - (s.next ? LEN[s.next] : 0), 0);

/* Frame at which each scene starts in the film; a transition overlaps the two scenes it joins. */
export const SCENE_START: Record<string, number> = {};
{
  let at = 0;
  for (const s of TIMELINE) {
    SCENE_START[s.id] = at;
    at += s.frames - (s.next ? LEN[s.next] : 0);
  }
}
