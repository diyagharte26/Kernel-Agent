import { describe, expect, it } from "vitest";
import type { Message } from "./api";
import { formatValue, nearest, niceTicks, timeTicks, valueTicks } from "./chart";
import { itemsFrom, turnsOf } from "./format";

describe("chart scales", () => {
  it("picks round ticks that cover the data", () => {
    expect(niceTicks(0, 87)).toEqual([0, 50, 100]);
    expect(niceTicks(0.02, 0.19)).toEqual([0, 0.05, 0.1, 0.15, 0.2]);
    const flat = niceTicks(5, 5);
    expect(flat[0]).toBeLessThan(5);
    expect(flat[flat.length - 1]).toBeGreaterThan(5);
  });

  it("starts at zero unless the values sit far from it", () => {
    expect(valueTicks([3, 40, 22])[0]).toBe(0);
    expect(valueTicks([96.1, 97.4, 98.2])[0]).toBeGreaterThan(90);
  });

  it("puts time ticks on round clock times inside the range", () => {
    const from = 1_700_000_123, to = from + 3600;
    const ticks = timeTicks(from, to, 6);
    expect(ticks.length).toBeGreaterThan(1);
    expect(ticks.length).toBeLessThanOrEqual(7);
    ticks.forEach((t) => { expect(t).toBeGreaterThanOrEqual(from); expect(t).toBeLessThanOrEqual(to); expect(new Date(t * 1000).getSeconds()).toBe(0); });
  });

  it("writes values with their unit", () => {
    expect(formatValue(42.123, "%")).toBe("42.1%");
    expect(formatValue(0.0123)).toBe("0.012");
    expect(formatValue(3 * 1024 ** 3, "bytes")).toBe("3 GiB");
    expect(formatValue(1_250_000)).toBe("1.25M");
    expect(formatValue(1.5, "s")).toBe("1.5 s");
  });

  it("finds the sample closest to a time", () => {
    const points: [number, number][] = [[10, 1], [20, 2], [30, 3]];
    expect(nearest(points, 24)).toEqual([20, 2]);
    expect(nearest(points, 26)).toEqual([30, 3]);
    expect(nearest(points, -5)).toEqual([10, 1]);
    expect(nearest([], 5)).toBeUndefined();
  });
});

describe("a chart in the transcript", () => {
  const chart = { kind: "bar" as const, title: "up", unit: "", bars: [{ name: "a", value: 1 }, { name: "b", value: 2 }], total: 2 };
  const messages: Message[] = [
    { role: "user", content: "cpu?", mid: 1 },
    { role: "assistant", content: "", tool_calls: [{ id: "q", name: "prometheus__query", arguments: { query: "up" } }] },
    { role: "tool", content: "{}", tool_call_id: "q", name: "prometheus__query", meta: { chart } },
    { role: "assistant", content: "All up." },
  ];

  it("follows the tool call that produced it and leaves the answer where it was", () => {
    const items = itemsFrom(messages);
    expect(items.map((item) => item.kind)).toEqual(["user", "tool", "chart", "assistant"]);
    expect(items[2].kind === "chart" && items[2].chart).toEqual(chart);
    expect(turnsOf(items).map((turn) => turn.answer)).toEqual([false, false, false, true]);
  });

  it("is not made from a result that carries something else under that name", () => {
    const odd = messages.map((m) => (m.role === "tool" ? { ...m, meta: { chart: { kind: "pie" } } as never } : m));
    expect(itemsFrom(odd).map((item) => item.kind)).toEqual(["user", "tool", "assistant"]);
  });
});
