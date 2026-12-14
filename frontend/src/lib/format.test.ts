import { describe, expect, it } from "vitest";
import type { Message } from "./api";
import { groupChats, itemsFrom, toolSummary, turnStats, turnsOf, workingLabel, workingWords } from "./format";

const call = (id: string, command: string) => ({ id, name: "ssh_run", arguments: { hosts: ["web1"], command } });

describe("transcript items", () => {
  it("writes a command as host $ command", () => {
    expect(toolSummary("ssh_run", { hosts: ["a", "b"], command: "uptime" })).toEqual({ host: "a, b", text: "uptime" });
  });

  it("pairs a result with the most recent call when a model reuses an id", () => {
    const messages: Message[] = [
      { role: "assistant", content: "", tool_calls: [call("call_0", "uptime")] },
      { role: "tool", content: "up 3 days", tool_call_id: "call_0", name: "ssh_run" },
      { role: "assistant", content: "", tool_calls: [call("call_0", "df -h")] },
      { role: "tool", content: "refused", tool_call_id: "call_0", name: "ssh_run", meta: { error: true, refused: true } },
    ];
    const tools = itemsFrom(messages).filter((item) => item.kind === "tool");
    expect(tools.map((t) => t.kind === "tool" && [t.output, t.label])).toEqual([["up 3 days", "done"], ["refused", "refused"]]);
  });

  it("adds the plan link after a proposal and marks a call without a result", () => {
    const messages: Message[] = [
      { role: "assistant", content: "", tool_calls: [{ id: "p", name: "propose_remediation", arguments: { title: "Fix" } }, call("lost", "uptime")] },
      { role: "tool", content: "proposed", tool_call_id: "p", name: "propose_remediation", meta: { approval_id: "abc" } },
    ];
    const items = itemsFrom(messages);
    expect(items.map((item) => item.kind)).toEqual(["tool", "plan", "tool"]);
    expect(items[2].kind === "tool" && items[2].label).toBe("no result");
  });

  it("keeps keys stable when later messages are appended", () => {
    const first = itemsFrom([{ role: "user", content: "hi" }]);
    const both = itemsFrom([{ role: "event", content: "learned" }], 1, first, true);
    expect(both.map((item) => item.key)).toEqual(["m0", "m1"]);
    expect(both[1].fresh).toBe(true);
  });

  it("knows which operator message a row belongs to and which row is the answer", () => {
    const items = itemsFrom([
      { role: "event", content: "engine notice" },
      { mid: 11, role: "user", content: "first" },
      { role: "assistant", content: "let me look", tool_calls: [call("a", "uptime")] },
      { role: "tool", content: "up", tool_call_id: "a", name: "ssh_run" },
      { role: "assistant", content: "all fine" },
      { mid: 15, role: "user", content: "second" },
      { role: "assistant", content: "still fine" },
      { role: "event", content: "learned" },
    ]);
    const turns = turnsOf(items);
    expect(items.map((item) => item.kind)).toEqual(["event", "user", "assistant", "tool", "assistant", "user", "assistant", "event"]);
    expect(turns.map((t) => t.mid)).toEqual([undefined, 11, 11, 11, 11, 15, 15, 15]);
    expect(turns.map((t) => t.answer)).toEqual([false, false, false, false, true, false, true, false]);
    expect(turns.map((t) => t.last)).toEqual([false, false, false, false, false, true, true, true]);
    expect(turns[4].question).toBe("first");
  });

  it("groups chats by the day they were last used", () => {
    const now = new Date(2026, 5, 15, 12).getTime(), at = (daysAgo: number) => ({ updated_at: (now - daysAgo * 86_400_000) / 1000 });
    const groups = groupChats([at(0), at(0.4), at(1), at(3), at(20), at(90)], now);
    expect(groups.map((g) => [g.label, g.chats.length])).toEqual([["Today", 2], ["Yesterday", 1], ["Previous 7 days", 1], ["Previous 30 days", 1], ["Older", 1]]);
  });

  it("summarises a turn", () => {
    expect(turnStats({ rounds: 3, tool_calls: 1, seconds: 4, input_tokens: 15000, output_tokens: 1200 })).toBe("1 tool call · 3 model rounds · 4 s · 16k tokens");
  });
});

describe("workingWords", () => {
  it("changes the words while the model thinks, and keeps a tool's own label", () => {
    expect(workingWords("Thinking")[0]).toBe("Thinking");
    expect(workingWords("Thinking").length).toBeGreaterThan(3);
    expect(workingWords("Reading the results")).toContain("Cross-checking");
    expect(workingWords(workingLabel("mcp_mlm_list_systems"))).toEqual(["Asking mlm"]);
    expect(workingWords("")).toEqual(["Thinking"]);
  });
});

describe("report_save", () => {
  it("puts a download card under the call and shows the title, not the text", () => {
    const messages = [
      { role: "assistant", content: "", tool_calls: [{ id: "r1", name: "report_save", arguments: { title: "RCA: disk full on db1", markdown: "# long text" } }] },
      { role: "tool", tool_call_id: "r1", name: "report_save", content: "Report abc is saved.", meta: { report: { id: "abc", title: "RCA: disk full on db1", hosts: ["db1"] } } },
    ] as unknown as Message[];
    const items = itemsFrom(messages);
    expect(items.map((item) => item.kind)).toEqual(["tool", "report"]);
    const card = items[1];
    expect(card.kind === "report" && card.report.id).toBe("abc");
    expect(toolSummary("report_save", { title: "RCA: disk full on db1", markdown: "# long text" }).text).toBe("RCA: disk full on db1");
    expect(workingLabel("report_save")).toBe("Writing the report");
  });
});
