import { describe, expect, it } from "vitest";
import { canList, listError, modelOptions, SUGGESTED } from "./models";

describe("provider model list", () => {
  it("asks an endpoint only when it can answer", () => {
    expect(canList("anthropic", "", false)).toBe(false);                       // api.anthropic.com needs the key
    expect(canList("anthropic", "", true)).toBe(true);
    expect(canList("openai", "https://api.openai.com/v1", false)).toBe(false);
    expect(canList("openai", "https://openrouter.ai/api/v1", false)).toBe(true);
    expect(canList("openai", "http://localhost:11434/v1", false)).toBe(true);  // Ollama has no key
    expect(canList("openai", "", true)).toBe(false);
    expect(canList("openai", "https://", true)).toBe(false);
    expect(canList("openai", "localhost:11434", true)).toBe(false);
  });

  it("offers suggestions first, the endpoint's list once there is one, and never drops the chosen model", () => {
    expect(modelOptions([], "anthropic", "claude-opus-5-5")).toEqual(SUGGESTED.anthropic);
    expect(modelOptions([], "openai", "")).toEqual([]);
    expect(modelOptions(["a", "b"], "anthropic", "a")).toEqual(["a", "b"]);
    expect(modelOptions(["a", "b"], "openai", "my-finetune")).toEqual(["my-finetune", "a", "b"]);
  });

  it("explains a failed listing in words", () => {
    expect(listError("HTTP 401 listing models: bad key")).toMatch(/refused the API key/);
    expect(listError("HTTP 404 listing models: nope")).toMatch(/type the model id/);
    expect(listError("x".repeat(400)).length).toBeLessThan(200);
  });
});
