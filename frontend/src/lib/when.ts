/* Dates, repeats and time zones of scheduled tasks. The engine stores a repeat as a five-part cron expression and
   checks it; here it is built from, and shown as, something a person would say. */

export type Every = "hour" | "day" | "workday" | "week" | "month" | "custom";
export interface Repeat { every: Every; time: string; days: number[]; date: number; minute: number; cron: string }

export const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
export const REPEAT: Repeat = { every: "workday", time: "07:00", days: [1], date: 1, minute: 0, cron: "" };

const two = (n: number) => String(n).padStart(2, "0");

export function cronOf(r: Repeat): string {
  const [hour, minute] = r.time.split(":").map(Number);
  if (r.every === "custom") return r.cron.trim().replace(/\s+/g, " ");
  if (r.every === "hour") return `${r.minute} * * * *`;
  if (r.every === "day") return `${minute} ${hour} * * *`;
  if (r.every === "workday") return `${minute} ${hour} * * 1-5`;
  if (r.every === "month") return `${minute} ${hour} ${r.date} * *`;
  return `${minute} ${hour} * * ${[...r.days].sort((a, b) => a - b).join(",")}`;
}

export function repeatOf(cron: string): Repeat {
  const base: Repeat = { ...REPEAT, cron };
  const [m, h, dom, mon, dow, ...rest] = cron.trim().split(/\s+/);
  const number = (text: string | undefined, max: number) => (text && /^\d{1,2}$/.test(text) && Number(text) <= max ? Number(text) : null);
  const minute = number(m, 59), hour = number(h, 23);
  if (rest.length || minute === null || mon !== "*") return { ...base, every: "custom" };
  if (h === "*" && dom === "*" && dow === "*") return { ...base, every: "hour", minute };
  if (hour === null) return { ...base, every: "custom" };
  const time = `${two(hour)}:${two(minute)}`;
  if (dom === "*" && dow === "*") return { ...base, every: "day", time };
  if (dom === "*" && dow === "1-5") return { ...base, every: "workday", time };
  if (dom === "*" && /^[0-6](,[0-6])*$/.test(dow)) return { ...base, every: "week", time, days: dow.split(",").map(Number) };
  const date = number(dom, 31);
  if (date && dow === "*") return { ...base, every: "month", time, date };
  return { ...base, every: "custom" };
}

export function describe(cron: string): string {
  const r = repeatOf(cron);
  if (r.every === "hour") return `Every hour at ${two(r.minute)} past`;
  if (r.every === "day") return `Every day at ${r.time}`;
  if (r.every === "workday") return `Monday to Friday at ${r.time}`;
  if (r.every === "week") return `Every ${r.days.map((d) => DAYS[d]).join(", ").replace(/, ([^,]*)$/, " and $1")} at ${r.time}`;
  if (r.every === "month") return `Monthly on day ${r.date} at ${r.time}`;
  return cron;
}

export const ownZone = (): string => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC"; } catch { return "UTC"; } };

/* The zones the browser knows, with UTC and `also` (a stored choice) always among them. */
export function zones(also = ""): string[] {
  const list = (Intl as unknown as { supportedValuesOf?: (key: string) => string[] }).supportedValuesOf?.("timeZone") ?? [];
  return [...new Set(["UTC", ownZone(), also, ...list].filter(Boolean))].sort((a, b) => a.localeCompare(b));
}

/* Wall-clock date and time of a moment in a zone, as the date and time fields write them. */
export function wallClock(epoch: number, zone: string): { date: string; time: string } {
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-CA", { timeZone: zone, hourCycle: "h23", year: "numeric", month: "2-digit",
    day: "2-digit", hour: "2-digit", minute: "2-digit" }).formatToParts(new Date(epoch * 1000)).map((p) => [p.type, p.value]));
  return { date: `${parts.year}-${parts.month}-${parts.day}`, time: `${parts.hour}:${parts.minute}` };
}

/* The moment a wall clock in `zone` shows this date and time, in seconds since the epoch. The offset is looked up
   twice, because the first guess can fall on the other side of a change to or from daylight saving time. */
export function moment(date: string, time: string, zone: string): number {
  const wanted = Date.parse(`${date}T${time}:00Z`) / 1000;
  const offset = (at: number) => { const c = wallClock(at, zone); return Date.parse(`${c.date}T${c.time}:00Z`) / 1000 - Math.floor(at / 60) * 60; };
  const guess = wanted - offset(wanted);
  return wanted - offset(guess);
}

export function showTime(epoch: number, zone: string): string {
  return new Intl.DateTimeFormat(undefined, { timeZone: zone, weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23" })
    .format(new Date(epoch * 1000));
}
