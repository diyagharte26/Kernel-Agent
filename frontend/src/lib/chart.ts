/* Numbers for charts in the chat: scales, tick marks and labels. */
export const SERIES_COLOURS = 8;       // --series-1 … --series-8 in index.css, in their fixed order

/* Round tick values that cover lo…hi in about `count` steps. */
export function niceTicks(lo: number, hi: number, count = 4): number[] {
  if (!(hi > lo)) { const pad = Math.abs(lo) * 0.1 || 1; lo -= pad; hi += pad; }
  const raw = (hi - lo) / count, power = 10 ** Math.floor(Math.log10(raw)), unit = raw / power;
  const step = (unit >= 5 ? 10 : unit >= 2 ? 5 : unit >= 1 ? 2 : 1) * power;
  const ticks: number[] = [];
  for (let n = Math.floor(lo / step); n * step <= hi + step * 0.999; n++) ticks.push(Number((n * step).toPrecision(12)));
  return ticks;
}

/* The value range of a line chart. Zero is included when the data sits near it, so small values look small. */
export function valueTicks(values: number[], count = 4): number[] {
  let lo = Math.min(...values), hi = Math.max(...values);
  if (lo >= 0 && lo <= hi * 0.6) lo = 0;
  return niceTicks(lo, hi, count);
}

const plain = (value: number) => {
  const size = Math.abs(value);
  return new Intl.NumberFormat("en", { maximumFractionDigits: size >= 100 ? 0 : size >= 10 ? 1 : size >= 1 ? 2 : 3 }).format(value);
};

export function formatValue(value: number, unit = ""): string {
  if (unit === "bytes") {
    const names = ["B", "KiB", "MiB", "GiB", "TiB", "PiB"];
    let n = Math.abs(value), i = 0;
    while (n >= 1024 && i < names.length - 1) { n /= 1024; i++; }
    return `${value < 0 ? "-" : ""}${plain(n)} ${names[i]}`;
  }
  const size = Math.abs(value);
  const text = size >= 1e9 ? `${plain(value / 1e9)}B` : size >= 1e6 ? `${plain(value / 1e6)}M` : size >= 1e4 ? `${plain(value / 1e3)}K` : plain(value);
  return unit === "%" ? `${text}%` : unit ? `${text} ${unit}` : text;
}

const STEPS = [60, 300, 600, 900, 1800, 3600, 7200, 10800, 21600, 43200, 86400, 172800, 604800];

/* Tick times (unix seconds) on round local clock times, at most `max` of them. */
export function timeTicks(from: number, to: number, max = 6): number[] {
  const step = STEPS.find((s) => (to - from) / s <= max) ?? STEPS[STEPS.length - 1];
  const shift = -new Date(from * 1000).getTimezoneOffset() * 60;
  const ticks: number[] = [];
  for (let t = Math.ceil((from + shift) / step) * step - shift; t <= to; t += step) ticks.push(t);
  return ticks;
}

export function timeLabel(ts: number, span: number, full = false): string {
  const date = new Date(ts * 1000);
  const time = date.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const day = date.toLocaleDateString([], { month: "short", day: "numeric" });
  if (full) return `${day}, ${time}`;
  return span > 36 * 3600 ? day : time;
}

/* The point of a series closest in time to `t`. Points are in time order. */
export function nearest(points: [number, number][], t: number): [number, number] | undefined {
  let lo = 0, hi = points.length - 1;
  if (hi < 0) return undefined;
  while (hi - lo > 1) {
    const mid = (lo + hi) >> 1;
    if (points[mid][0] <= t) lo = mid; else hi = mid;
  }
  return Math.abs(points[lo][0] - t) <= Math.abs(points[hi][0] - t) ? points[lo] : points[hi];
}
