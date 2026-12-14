import { describe, expect, it } from "vitest";
import { setupProgress } from "./format";

describe("the first screen", () => {
  it("says how far the setup has come and what is missing", () => {
    expect(setupProgress(false, false)).toMatchObject({ done: 0, title: "Two steps to get started" });
    expect(setupProgress(true, false)).toMatchObject({ done: 1, title: "Almost ready! One step remaining" });
    expect(setupProgress(true, false).lead).toContain("add at least one host");
    expect(setupProgress(false, true).lead).toContain("connect a model");
    expect(setupProgress(true, true)).toMatchObject({ done: 2, title: "What should we look at?" });
  });
});
