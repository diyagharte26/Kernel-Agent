import { describe as group, expect, it } from "vitest";
import { cronOf, describe, moment, repeatOf, REPEAT, wallClock, zones } from "./when";

group("repeats", () => {
  it("round-trips what the form can express", () => {
    for (const cron of ["5 * * * *", "30 6 * * *", "0 7 * * 1-5", "15 22 * * 1,4", "0 3 1 * *"]) {
      const repeat = repeatOf(cron);
      expect(repeat.every).not.toBe("custom");
      expect(cronOf(repeat)).toBe(cron);
    }
  });
  it("keeps any other expression as it is", () => {
    for (const cron of ["*/30 8-18 * * *", "0 0 1 1 *", "0 4 * * MON", "0 4 1 * 1"]) {
      expect(repeatOf(cron).every).toBe("custom");
      expect(cronOf(repeatOf(cron))).toBe(cron);
    }
  });
  it("says it in words", () => {
    expect(describe("0 7 * * 1-5")).toBe("Monday to Friday at 07:00");
    expect(describe("15 22 * * 1,4")).toBe("Every Monday and Thursday at 22:15");
    expect(describe("*/30 8-18 * * *")).toBe("*/30 8-18 * * *");
  });
  it("sorts the days", () => expect(cronOf({ ...REPEAT, every: "week", days: [5, 1] })).toBe("0 7 * * 1,5"));
});

group("time zones", () => {
  it("turns a wall clock into a moment", () => {
    expect(moment("2026-12-24", "18:30", "UTC")).toBe(Date.UTC(2026, 11, 24, 18, 30) / 1000);
    expect(moment("2026-12-24", "18:30", "Asia/Kolkata")).toBe(Date.UTC(2026, 11, 24, 13, 0) / 1000);
    expect(moment("2026-07-01", "09:00", "Europe/Berlin")).toBe(Date.UTC(2026, 6, 1, 7, 0) / 1000);
  });
  it("is right around a change of the clocks", () => {
    for (const [date, time] of [["2026-03-29", "01:30"], ["2026-03-29", "03:30"], ["2026-10-25", "04:00"]] as const) {
      expect(wallClock(moment(date, time, "Europe/Berlin"), "Europe/Berlin")).toEqual({ date, time });
    }
  });
  it("offers UTC and the stored zone", () => expect(zones("Asia/Kolkata")).toEqual(expect.arrayContaining(["UTC", "Asia/Kolkata"])));
});
