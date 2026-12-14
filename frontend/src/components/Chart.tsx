import { useEffect, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import type { ChartSpec } from "../lib/api";
import { SERIES_COLOURS, formatValue, nearest, timeLabel, timeTicks, valueTicks } from "../lib/chart";
import { Segmented, cx } from "./ui";

type Line = Extract<ChartSpec, { kind: "line" }>;
type Bar = Extract<ChartSpec, { kind: "bar" }>;

const colour = (index: number) => `var(--series-${(index % SERIES_COLOURS) + 1})`;
const HEIGHT = 220, PAD = { top: 10, right: 14, bottom: 24, left: 52 };

function useWidth() {
  const ref = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    setWidth(el.clientWidth);
    const watch = new ResizeObserver(() => setWidth(el.clientWidth));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  return [ref, width] as const;
}

/* Values over time, one line per series. The pointer (or the arrow keys) picks a time; the readout names every
   series at that time, so nobody has to land on a two pixel line. */
function LinePlot({ chart }: { chart: Line }) {
  const [ref, width] = useWidth();
  const [at, setAt] = useState<number | null>(null);       // index into `times` of the time being read
  const [lit, setLit] = useState<number | null>(null);     // the series pointed at in the legend
  const { times, ticks, from, to } = useMemo(() => {
    const all = chart.lines.flatMap((line) => line.points);
    const times = [...new Set(all.map((p) => p[0]))].sort((a, b) => a - b);
    return { times, ticks: valueTicks(all.map((p) => p[1])), from: times[0], to: times[times.length - 1] };
  }, [chart]);
  const lo = ticks[0], hi = ticks[ticks.length - 1], span = to - from || 1;
  const inner = Math.max(width - PAD.left - PAD.right, 10), bottom = HEIGHT - PAD.bottom;
  const x = (t: number) => PAD.left + ((t - from) / span) * inner;
  const y = (v: number) => bottom - ((v - lo) / (hi - lo || 1)) * (bottom - PAD.top);
  const time = at === null ? null : times[at];
  const readout = time === null ? [] : chart.lines.map((line, i) => ({ name: line.name, point: nearest(line.points, time), i }))
    .filter((row) => row.point).sort((a, b) => b.point![1] - a.point![1]);

  const onMove = (e: PointerEvent<SVGRectElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const t = from + ((e.clientX - box.left) / box.width) * span;
    let best = 0;
    for (let i = 1; i < times.length; i++) if (Math.abs(times[i] - t) < Math.abs(times[best] - t)) best = i;
    setAt(best);
  };
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    setAt((now) => Math.min(times.length - 1, Math.max(0, (now ?? times.length - 1) + (e.key === "ArrowLeft" ? -1 : 1))));
  };

  return (
    <>
      {chart.lines.length > 1 && (
        <ul className="mb-2 flex flex-wrap gap-x-4 gap-y-1" aria-label="Series">
          {chart.lines.map((line, i) => (
            <li key={line.name} onPointerEnter={() => setLit(i)} onPointerLeave={() => setLit(null)}
              className={cx("flex min-w-0 items-center gap-1.5 text-xs text-fg2 transition-opacity duration-150 ease-out", lit !== null && lit !== i && "opacity-40")}>
              <span aria-hidden className="h-0.5 w-3 shrink-0 rounded-full" style={{ background: colour(i) }} />
              <span className="truncate">{line.name}</span>
            </li>
          ))}
        </ul>
      )}
      <div ref={ref} tabIndex={0} role="img" onKeyDown={onKey} onFocus={() => setAt((now) => now ?? times.length - 1)} onBlur={() => setAt(null)}
        aria-label={`Line chart of ${chart.lines.length} series from ${timeLabel(from, span, true)} to ${timeLabel(to, span, true)}. Use the left and right arrow keys to read the values.`}
        className="relative rounded-md outline-none focus-visible:shadow-[0_0_0_1px_var(--accent-text)]">
        {width > 0 && (
          <svg width={width} height={HEIGHT} className="block">
            {ticks.map((tick) => (
              <g key={tick}>
                <line x1={PAD.left} x2={width - PAD.right} y1={y(tick)} y2={y(tick)} stroke="var(--line)" strokeWidth={1} />
                <text x={PAD.left - 8} y={y(tick)} dy="0.32em" textAnchor="end" fontSize={11} fill="var(--muted)" style={{ fontVariantNumeric: "tabular-nums" }}>{formatValue(tick, chart.unit)}</text>
              </g>
            ))}
            {timeTicks(from, to, width < 520 ? 4 : 6).map((tick) => (
              <text key={tick} x={x(tick)} y={HEIGHT - 6} textAnchor="middle" fontSize={11} fill="var(--muted)" style={{ fontVariantNumeric: "tabular-nums" }}>{timeLabel(tick, span)}</text>
            ))}
            {time !== null && <line x1={x(time)} x2={x(time)} y1={PAD.top} y2={bottom} stroke="var(--line-strong)" strokeWidth={1} />}
            {chart.lines.map((line, i) => (
              <path key={line.name} fill="none" stroke={colour(i)} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round"
                opacity={lit !== null && lit !== i ? 0.2 : 1} d={line.points.map((p, n) => `${n ? "L" : "M"}${x(p[0]).toFixed(1)} ${y(p[1]).toFixed(1)}`).join("")} />
            ))}
            {readout.map((row) => <circle key={row.name} cx={x(row.point![0])} cy={y(row.point![1])} r={4} fill={colour(row.i)} stroke="var(--surface)" strokeWidth={2} />)}
            <rect x={PAD.left} y={0} width={inner} height={bottom} fill="transparent" onPointerMove={onMove} onPointerLeave={() => setAt(null)} />
          </svg>
        )}
        {time !== null && (
          <div role="status" className="popover pointer-events-none absolute top-2 z-10 w-max max-w-[min(280px,80%)] rounded-lg px-2.5 py-2 text-xs"
            style={x(time) > width * 0.58 ? { right: width - x(time) + 12 } : { left: x(time) + 12 }}>
            <p className="mb-1 text-muted tabular-nums">{timeLabel(time, span, true)}</p>
            {readout.map((row) => (
              <p key={row.name} className="flex items-center gap-2 leading-5">
                <span aria-hidden className="h-0.5 w-3 shrink-0 rounded-full" style={{ background: colour(row.i) }} />
                <span className="shrink-0 font-medium tabular-nums">{formatValue(row.point![1], chart.unit)}</span>
                <span className="truncate text-fg2">{row.name}</span>
              </p>
            ))}
          </div>
        )}
      </div>
    </>
  );
}

/* One value per name: a bar each, longest first, the value written at its tip. */
function BarPlot({ chart }: { chart: Bar }) {
  const most = Math.max(...chart.bars.map((bar) => bar.value), 0) || 1;
  const top = chart.unit === "%" && most <= 100 ? 100 : most;      // a share is drawn against the whole, not against the largest
  return (
    <ul className="grid gap-1.5">
      {chart.bars.map((bar) => (
        <li key={bar.name} title={`${bar.name}: ${formatValue(bar.value, chart.unit)}`}
          className="group/bar grid grid-cols-[minmax(0,32%)_minmax(0,1fr)] items-center gap-3 text-xs">
          <span className="truncate text-right text-fg2 transition-colors duration-150 ease-out group-hover/bar:text-fg">{bar.name}</span>
          <span className="flex h-5 items-center">
            <span aria-hidden className="h-3.5 shrink-0 rounded-r-[4px] transition-[filter] duration-150 ease-out group-hover/bar:brightness-125"
              style={{ width: `calc((100% - 5.5rem) * ${Math.max(bar.value, 0) / top})`, minWidth: 2, background: colour(0) }} />
            <span className="ml-2 shrink-0 tabular-nums">{formatValue(bar.value, chart.unit)}</span>
          </span>
        </li>
      ))}
    </ul>
  );
}

function Table({ chart }: { chart: ChartSpec }) {
  const cell = "px-2 py-1 text-right tabular-nums", head = "px-2 py-1 text-right font-medium text-fg2";
  return (
    <div className="max-h-64 overflow-auto rounded-md border border-line">
      <table className="w-full border-collapse text-xs">
        <thead className="sticky top-0 bg-page">
          {chart.kind === "line"
            ? <tr><th className="w-[38%] px-2 py-1 text-left font-medium text-fg2">Series</th>{["Last", "Min", "Average", "Max", "Max at"].map((h) => <th key={h} className={head}>{h}</th>)}</tr>
            : <tr><th className="px-2 py-1 text-left font-medium text-fg2">Name</th><th className={head}>Value</th></tr>}
        </thead>
        <tbody>
          {chart.kind === "line" ? chart.rows.map((row) => (
            <tr key={row.name} className="border-t border-line">
              <td className="max-w-0 truncate px-2 py-1" title={row.name}>{row.name}</td>
              {[row.last, row.min, row.avg, row.max].map((v, i) => <td key={i} className={cell}>{formatValue(v, chart.unit)}</td>)}
              <td className={cx(cell, "whitespace-nowrap text-fg2")}>{row.peak ? timeLabel(row.peak, (chart.end ?? 0) - (chart.start ?? 0)) : ""}</td>
            </tr>
          )) : (chart.rows ?? chart.bars).map((bar) => (
            <tr key={bar.name} className="border-t border-line"><td className="px-2 py-1">{bar.name}</td><td className={cell}>{formatValue(bar.value, chart.unit)}</td></tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/* A chart in the chat. `query` marks a title that is the metrics query itself, which is set in mono. */
export function Chart({ chart, query = false }: { chart: ChartSpec; query?: boolean }) {
  const [view, setView] = useState<"chart" | "table">("chart");
  const shown = chart.kind === "line" ? chart.lines.length : chart.bars.length;
  const note = chart.total <= shown ? ""
    : chart.kind === "line" ? `The ${shown} series with the highest average of ${chart.total} are drawn. The table lists ${chart.rows.length >= chart.total ? "all of them" : `the first ${chart.rows.length}`}.`
    : `The ${shown} highest of ${chart.total} are shown.${(chart.rows?.length ?? 0) > shown ? ` The table lists ${chart.rows!.length >= chart.total ? "all of them" : `the first ${chart.rows!.length}`}.` : ""}`;
  return (
    <figure className="pane rounded-2xl border border-line bg-surface p-4">
      <figcaption className="mb-3 flex items-center gap-3">
        <span className="min-w-0 flex-1">
          {chart.label && <span className="block truncate text-sm font-medium">{chart.label}{chart.unit === "%" ? ", percent" : ""}</span>}
          <span title={chart.title} className={cx("block truncate text-fg2", query ? "font-mono text-xs" : "text-sm font-medium text-fg")}>
            {chart.title || (chart.kind === "line" ? "Values over time" : "Comparison")}
          </span>
        </span>
        <Segmented label="Show as" value={view} onChange={setView} options={[{ value: "chart", label: "Chart" }, { value: "table", label: "Table" }]} />
      </figcaption>
      {view === "table" ? <Table chart={chart} /> : chart.kind === "line" ? <LinePlot chart={chart} /> : <BarPlot chart={chart} />}
      {note && <p className="mt-2.5 text-xs text-muted">{note}</p>}
    </figure>
  );
}
