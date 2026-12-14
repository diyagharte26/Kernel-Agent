"""Chart data for the chat, taken from a metrics result as the tool returned it.

When an MCP tool answers in the Prometheus result format (a range of samples per series, or one sample per
series), the numbers are picked out here and travel with the tool result to the UI, which draws them. The model
never copies them, so the chart shows exactly what the monitoring system said.
"""
from __future__ import annotations

import json
import math
import re
import time

MAX_LINES = 8          # series drawn; more colours than this cannot be told apart
MAX_POINTS = 120       # per drawn series; enough for the width of a chat column
MAX_BARS = 20          # a fleet of hosts, one bar each
MAX_ROWS = 60          # series listed in the table view
NOTE = ("\n\n[The operator sees this result as a chart under this tool call. Do not repeat its numbers in a "
        "table: say what they show.]")
UNITS = {"%": "percent", "bytes": "bytes", "s": "seconds"}


def _number(value) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _round(value: float) -> float:
    return float(f"{value:.5g}")


def _names(metrics: list[dict]) -> list[str]:
    """A short name per series: the labels that tell the series apart, without the ones they all share."""
    keys = sorted({k for m in metrics for k in m if k != "__name__"})
    varying = [k for k in keys if len({m.get(k) for m in metrics}) > 1]
    if len({m.get("__name__") for m in metrics}) > 1:
        varying.insert(0, "__name__")
    names = []
    for m in metrics:
        parts = [str(m[k]) for k in varying if m.get(k) not in (None, "")]
        names.append((" · ".join(parts) or str(m.get("__name__") or m.get("instance") or m.get("job") or "value"))[:80])
    # "host:9100" on every series says nothing: a port that all of them share is left out.
    ports = {match.group() if (match := re.search(r":\d+$", name)) else "" for name in names}
    if len(names) > 1 and len(ports) == 1 and (port := ports.pop()):
        short = [name[:-len(port)] for name in names]
        if all(short) and len(set(short)) == len(set(names)):
            names = short
    return names


def _bare(query: str) -> str:
    """The query without its label matchers and strings, which hold slashes and words that are not the measure."""
    return re.sub(r"\{[^}]*\}|\"[^\"]*\"|'[^']*'", "", query).replace(" ", "").lower()


TOPICS = (("CPU", r"cpu"), ("Memory", r"memory|_mem_|memavailable|memtotal"), ("Disk", r"filesystem|_disk_|diskspace"),
          ("Load", r"node_load|loadavg"), ("Network", r"network|_net_"))


def _label(query: str) -> str:
    """What a query measures, when its metric names leave no doubt. It heads the chart; the query stays below it."""
    q = _bare(query)
    if "swap" in q:
        return "Swap"
    found = [name for name, pattern in TOPICS if re.search(pattern, q)]
    return found[0] if len(found) == 1 else ""


def _unit(query: str) -> str:
    q = _bare(query)
    if "*100" in q or "100*" in q or "percent" in q or "100-" in q:
        return "%"
    if "_bytes" in q and "/" not in q:
        return "bytes"
    if "_seconds" in q and "rate(" not in q and "/" not in q:
        return "s"
    return ""


def from_result(text: str, query: str = "") -> dict | None:
    """The chart for a tool result, or None when the result is not a set of metric samples worth drawing."""
    if not text or text[0] not in "{[" or '"resultType"' not in text[:4000]:
        return None
    try:
        data = json.loads(text)
    except ValueError:
        return None
    if isinstance(data, dict) and isinstance(data.get("data"), dict):
        data = data["data"]                                  # the raw Prometheus HTTP API wraps the result
    if not isinstance(data, dict) or not isinstance(data.get("result"), list):
        return None
    if data.get("resultType") == "vector" and re.match(r"up(\b|[=!<>])", _bare(query)):
        return None                                          # which targets answer is a list to read, not bars of 0 and 1
    if data.get("resultType") == "vector" and re.search(r"node_systemd_unit_state|_info\b", query):
        return None                                          # which services run, which OS: a list, not quantities
    rows = [r for r in data["result"] if isinstance(r, dict) and isinstance(r.get("metric", {}), dict)]
    if data.get("resultType") == "vector" and _moments(rows, query):
        return None                                          # points in time are not quantities to draw
    names = _names([r.get("metric") or {} for r in rows])
    base = {"title": " ".join(query.split())[:160], "unit": _unit(query), "label": _label(query)}

    if data.get("resultType") == "matrix":
        series = []
        for name, row in zip(names, rows):
            points = [(t, v) for t, v in ((_number(p[0]), _number(p[1])) for p in row.get("values") or []
                                          if isinstance(p, (list, tuple)) and len(p) == 2) if t is not None and v is not None]
            if len(points) >= 2:
                values = [v for _, v in points]
                peak = max(points, key=lambda p: p[1])
                series.append({"name": name, "points": points, "last": _round(values[-1]), "min": _round(min(values)),
                               "max": _round(peak[1]), "avg": _round(sum(values) / len(values)), "peak": int(peak[0])})
        if not series:
            return None
        series.sort(key=lambda s: s["avg"], reverse=True)
        lines = []
        for s in series[:MAX_LINES]:
            points, step = s["points"], max(1, math.ceil(len(s["points"]) / MAX_POINTS))
            kept = points[::step] if (len(points) - 1) % step == 0 else points[::step] + [points[-1]]
            lines.append({"name": s["name"], "points": [[int(t), _round(v)] for t, v in kept]})
        return {**base, "kind": "line", "lines": lines, "total": len(series),
                "start": int(min(s["points"][0][0] for s in series)), "end": int(max(s["points"][-1][0] for s in series)),
                "rows": [{k: s[k] for k in ("name", "last", "min", "avg", "max", "peak")} for s in series[:MAX_ROWS]]}

    if data.get("resultType") == "vector":
        bars = [{"name": name, "value": _round(value)} for name, row in zip(names, rows)
                if isinstance(row.get("value"), (list, tuple)) and len(row["value"]) == 2
                and (value := _number(row["value"][1])) is not None]
        # One number is a figure, not a chart, and a row of identical numbers (alerts, `up`) shows nothing.
        if len(bars) < 2 or len({b["value"] for b in bars}) < 2:
            return None
        bars.sort(key=lambda b: b["value"], reverse=True)
        return {**base, "kind": "bar", "bars": bars[:MAX_BARS], "rows": bars[:MAX_ROWS], "total": len(bars)}
    return None


def series_count(text: str) -> str:
    """For metric samples that are not drawn: how many series the result has, counted by the engine. A model that
    counts the rows of a long list itself gets the total wrong."""
    if not text or text[0] not in "{[" or '"resultType"' not in text[:4000]:
        return ""
    try:
        data = json.loads(text)
    except ValueError:
        return ""
    if isinstance(data, dict) and isinstance(data.get("data"), dict):
        data = data["data"]
    if not isinstance(data, dict) or not isinstance(data.get("result"), list):
        return ""
    count = len(data["result"])
    return (f"[This result has {count} series{'' if count == 1 else ', one per row'}. Use this number for a total; "
            "do not count the rows yourself.]\n")


_TIME_METRIC = re.compile(r"_time_seconds\b|_timestamp(_seconds)?\b|_time\b")


def _moments(rows: list[dict], query: str) -> list[tuple[dict, float]]:
    """(labels, age in seconds) per row when an instant result holds points in time (Unix timestamps), else []."""
    found = []
    for row in rows:
        value, labels = row.get("value"), row.get("metric") or {}
        if not isinstance(value, list) or len(value) != 2 or not _TIME_METRIC.search(f"{labels.get('__name__', '')} {query}"):
            return []
        sampled, at = _number(value[0]), _number(value[1])
        if sampled is None or at is None or not 1e9 < at < 1e11:      # an expression like time() - x gives a duration
            return []
        found.append((labels, sampled - at))
    return found


# A metric whose value is a moment (Prometheus naming), and the label matchers that may follow its name.
_MOMENT = r"\b(?:\w+_(?:(?:boot|start|created)_time(?:_seconds)?|timestamp(?:_seconds)?)|node_time_seconds)\b"
_MATCHERS = r'(?:\{(?:"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|[^{}"\'])*\})?'
_RATE_OF_MOMENT = re.compile(rf"\b(rate|irate|increase|deriv)\s*\(\s*({_MOMENT})\s*({_MATCHERS})\s*\[")
_STRINGS = re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'')


def _scaled(query: str) -> str:
    """The first moment that the query multiplies or divides, or "". Subtracting two moments gives a duration,
    which may be scaled; a moment itself may only be subtracted or compared."""
    bare = re.sub(r"\{[^{}]*\}", "", _STRINGS.sub('""', query))
    bare = re.sub(r"\b(?:by|without)\s*\([^()]*\)", " ", bare)
    for found in re.finditer(_MOMENT, bare):
        left, right = bare[:found.start()].rstrip(), bare[found.end():].lstrip()
        # Step out of the brackets that hold nothing but this metric: (x), max(x), topk(5, x).
        while right.startswith(")"):
            opened = re.search(r"(?:\b[a-z_]+\s*)?\(\s*(?:\d+\s*,)?$", left)
            if not opened:
                break
            left, right = left[:opened.start()].rstrip(), right[1:].lstrip()
        # "* on (...)" joins an info metric to the moment to add its labels, and leaves the value as it is.
        if re.match(r"[*/%^](?!\s*(?:on|ignoring)\b)", right) or left.endswith(("*", "/", "%", "^")):
            return found.group()
    return ""


def timestamp_misuse(query: str) -> str:
    """Why a metrics query gives a number that means nothing, or "" when it can be run. A boot or start time is a
    moment: its rate is 0 whatever the uptime, and multiplied or divided it still counts from 1970."""
    found = _RATE_OF_MOMENT.search(query)
    if found:
        function, metric, matchers = found.groups()
        return (f"Not run: {function}() of {metric} means nothing. Its value is a point in time (seconds since 1970) "
                "that stays the same until the next restart, so this says nothing about uptime. Query "
                f"`time() - {metric}{matchers}` for the seconds since then (the uptime, for a boot time), or "
                f"`changes({metric}{matchers}[7d])` for how often it changed.")
    metric = _scaled(query)
    if metric:
        written = re.search(rf"\b{re.escape(metric)}\b\s*({_MATCHERS})", query)
        selector = metric + (written.group(1) if written else "")
        return (f"Not run: {metric} is a point in time (seconds since 1970), so multiplying or dividing it gives a "
                f"number about the time since 1970, not a duration. Query `time() - {selector}` for the seconds "
                f"since then, or `(time() - {selector}) / 86400` for the days.")
    return ""

def ages(text: str, query: str = "") -> str:
    """For a result that holds timestamps, such as a boot time: the age of each, worked out by the engine. A model
    reports the timestamp itself as a duration, which turns five days of uptime into decades."""
    if not text or text[0] not in "{[" or '"resultType":"vector"' not in text[:4000].replace(" ", ""):
        return ""
    try:
        data = json.loads(text)
    except ValueError:
        return ""
    if isinstance(data, dict) and isinstance(data.get("data"), dict):
        data = data["data"]
    rows = [r for r in data.get("result") or [] if isinstance(r, dict)] if isinstance(data, dict) else []
    found = _moments(rows, query)
    if not found:
        return ""
    names = _names([labels for labels, _ in found])
    listed = "; ".join(f"{name}: {_age(seconds)}" for name, (_, seconds) in zip(names[:60], found[:60]))
    return (f"[Engine: these values are points in time (seconds since 1970), not durations. Time elapsed since each, "
            f"when sampled: {listed}. Report these, not the raw values.]\n")


def _age(seconds: float) -> str:
    sign, seconds = ("in " if seconds < 0 else ""), abs(seconds)
    for size, unit in ((86400, "days"), (3600, "hours"), (60, "minutes")):
        if seconds >= size:
            return f"{sign}{seconds / size:.1f} {unit}"
    return f"{sign}{seconds:.0f} seconds"


def for_model(chart: dict, text: str, limit: int) -> str:
    """What the model reads for a result that was drawn.

    Samples over time are long, and cut to the output limit they would show the model the first few series and
    leave it guessing about the rest. It gets every series in one exact line instead: last, lowest, average and
    highest value, and when the highest was. One value per series is short and is passed on as it came.
    """
    if chart["kind"] != "line":
        if len(text) <= limit:
            return text + NOTE
        lines = [f"{chart['total']} values, highest first" + (f", in {UNITS[chart['unit']]}" if chart["unit"] else "") + ":"]
        lines += [f"{bar['name']} | {bar['value']:g}" for bar in chart["rows"]]
        if chart["total"] > len(chart["rows"]):
            lines.append(f"... and {chart['total'] - len(chart['rows'])} lower values that are not listed. Narrow the query to read them.")
        return "\n".join(lines) + NOTE
    stamp = lambda ts, form="%Y-%m-%d %H:%M": time.strftime(form, time.gmtime(ts))
    same_day = stamp(chart["start"], "%Y-%m-%d") == stamp(chart["end"], "%Y-%m-%d")
    lines = [f"Samples over time for {chart['total']} series, {stamp(chart['start'])} to {stamp(chart['end'])} UTC"
             + (f", in {UNITS[chart['unit']]}" if chart["unit"] else "") + ". Each series in one line, highest average first:",
             "series | last | lowest | average | highest | time of highest (UTC)"]
    lines += [f"{r['name']} | {r['last']:g} | {r['min']:g} | {r['avg']:g} | {r['max']:g} | {stamp(r['peak'], '%H:%M' if same_day else '%m-%d %H:%M')}"
              for r in chart["rows"]]
    if chart["total"] > len(chart["rows"]):
        lines.append(f"... and {chart['total'] - len(chart['rows'])} series with a lower average that are not listed. Narrow the query to read them.")
    return "\n".join(lines) + NOTE
