import { describe, expect, it } from "vitest";
import { KEYS, PALETTES, contrast, type Key } from "./theme";

/* Every theme must stay readable: these are the pairs the interface actually puts together. */
const PAIRS: [Key, Key, number][] = [
  ["fg", "page", 7], ["fg", "surface", 7], ["fg", "side", 7],
  ["fg2", "page", 4.5], ["fg2", "surface", 4.5], ["fg2", "raised", 4.5],
  ["muted", "page", 4.5], ["muted", "surface", 4.5], ["muted", "side", 4.5], ["muted", "raised", 4],
  ["accent-fg", "accent", 4.5],
  ["accent-text", "page", 4.5], ["accent-text", "surface", 4.5],
  ["ok", "page", 4.5], ["ok", "surface", 4.5],
  ["warn", "page", 4.5], ["warn", "surface", 4.5],
  ["danger", "page", 4.5], ["danger", "surface", 4.5],
  ["fg", "code", 7],
];

describe("themes", () => {
  for (const [id, palette] of Object.entries(PALETTES)) {
    for (const shade of ["dark", "light"] as const) {
      it(`${id} ${shade} names every colour and meets contrast`, () => {
        const colours = palette[shade];
        expect(Object.keys(colours)).toEqual([...KEYS]);
        for (const value of Object.values(colours)) expect(value).toMatch(/^#[0-9a-f]{6}$/);
        const failures = PAIRS.filter(([fg, bg, min]) => contrast(colours[fg], colours[bg]) < min)
          .map(([fg, bg, min]) => `${fg} on ${bg} = ${contrast(colours[fg], colours[bg]).toFixed(2)} (needs ${min})`);
        expect(failures).toEqual([]);
      });
    }
  }
});
