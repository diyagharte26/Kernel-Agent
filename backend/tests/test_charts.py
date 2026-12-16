"""Charts in the chat: metric samples are picked out of a tool result and travel with it to the UI."""
import json

import pytest

from kernelagent import charts
from kernelagent.tools import Turn
from conftest import OWNER


def matrix(count: int, points: int = 13, start: int = 1_700_000_000) -> str:
    result = [{"metric": {"__name__": "cpu", "job": "node", "instance": f"host{n}:9100"},
               "values": [[start + 60 * p, str(n * 10 + p % 3)] for p in range(points)]} for n in range(count)]
    return json.dumps({"resultType": "matrix", "result": result})


def test_a_range_of_samples_becomes_a_line_chart_with_short_series_names():
    chart = charts.from_result(matrix(3), "100 - avg by (instance) (rate(node_cpu_seconds_total{mode='idle'}[5m])) * 100")
    assert chart["kind"] == "line" and chart["unit"] == "%" and chart["total"] == 3
    # Only the label that tells the series apart names them, highest average first.
    assert [line["name"] for line in chart["lines"]] == ["host2", "host1", "host0"]
    assert chart["lines"][0]["points"][0] == [1_700_000_000, 20.0]
    assert chart["rows"][0] == {"name": "host2", "last": 20.0, "min": 20.0, "avg": chart["rows"][0]["avg"], "max": 22.0,
                                "peak": 1_700_000_000 + 120}
    assert (chart["start"], chart["end"]) == (1_700_000_000, 1_700_000_000 + 720)


def test_the_model_reads_one_exact_line_per_series_and_not_the_first_few_samples():
    text = matrix(30, points=400)
    told = charts.for_model(charts.from_result(text, "cpu * 100"), text, limit=12_000)
    assert len(text) > 12_000 > len(told) and told.endswith(charts.NOTE)
    lines = told.splitlines()
    assert lines[0].startswith("Samples over time for 30 series, 2023-11-14 22:13 to 2023-11-15 04:52 UTC, in percent.")
    assert lines[2] == "host29 | 290 | 290 | 291 | 292 | 11-14 22:15"      # the highest series, with when it peaked
    assert sum("host" in line for line in lines) == 30                           # every series, not the ones that fit
    # More series than can be listed: the model is told that some are missing.
    many = matrix(70)
    assert "and 10 series with a lower average that are not listed" in charts.for_model(charts.from_result(many), many, 12_000)


def test_one_value_per_series_is_passed_on_whole_or_as_a_sorted_list():
    vector = json.dumps({"resultType": "vector", "result": [
        {"metric": {"instance": f"h{n}", "padding": "x" * 200}, "value": [1_700_000_000, str(n)]} for n in range(40)]})
    chart = charts.from_result(vector, "node_load1")
    assert charts.for_model(chart, vector, limit=100_000) == vector + charts.NOTE
    told = charts.for_model(chart, vector, limit=2_000)
    lines = told.splitlines()
    assert lines[:2] == ["40 values, highest first:", "h39 | 39"] and lines[40] == "h0 | 0"       # all of them, not only the bars drawn
    assert len(chart["bars"]) == charts.MAX_BARS and len(chart["rows"]) == 40


def test_a_chart_is_headed_by_what_it_measures_and_knows_its_unit():
    cases = {
        '100 - avg by (instance) (rate(node_cpu_seconds_total{mode="idle"}[5m])) * 100': ("CPU", "%"),
        "max by (instance) ((1 - node_memory_MemAvailable_bytes / node_memory_MemTotal_bytes) * 100)": ("Memory", "%"),
        'max by (instance) ((1 - node_filesystem_avail_bytes{fstype!~"tmpfs|overlay"} / node_filesystem_size_bytes) * 100)': ("Disk", "%"),
        'node_filesystem_free_bytes{mountpoint="/"}': ("Disk", "bytes"),          # the slash is a mount point, not a division
        'node_memory_MemTotal_bytes{job="cpu-nodes"}': ("Memory", "bytes"),       # a word in a label value is not the measure
        "node_memory_SwapFree_bytes": ("Swap", "bytes"),
        "node_load1": ("Load", ""),
        "node_memory_MemAvailable_bytes / node_filesystem_size_bytes": ("", ""),  # two things at once: no heading
        "up": ("", ""),
    }
    for query, expected in cases.items():
        chart = charts.from_result(matrix(2), query)
        assert (chart["label"], chart["unit"]) == expected, query


def test_a_port_is_kept_in_the_name_when_it_tells_series_apart():
    result = [{"metric": {"instance": name}, "values": [[1, "1"], [2, "2"]]} for name in ("db:9100", "db:9200", "web:9100")]
    chart = charts.from_result(json.dumps({"resultType": "matrix", "result": result}))
    assert sorted(line["name"] for line in chart["lines"]) == ["db:9100", "db:9200", "web:9100"]


def test_a_large_result_is_cut_to_what_can_be_read():
    chart = charts.from_result(matrix(70, points=500))
    assert len(chart["lines"]) == charts.MAX_LINES and chart["total"] == 70 and len(chart["rows"]) == charts.MAX_ROWS
    points = chart["lines"][0]["points"]
    assert len(points) <= charts.MAX_POINTS + 1
    assert points[0][0] == 1_700_000_000 and points[-1][0] == 1_700_000_000 + 60 * 499      # both ends are kept
    assert len(json.dumps(chart)) < 40_000


def test_one_sample_per_series_becomes_bars_and_dull_results_are_not_drawn():
    vector = lambda values: json.dumps({"status": "success", "data": {"resultType": "vector", "result": [
        {"metric": {"instance": f"h{n}"}, "value": [1_700_000_000, str(v)]} for n, v in enumerate(values)]}})
    chart = charts.from_result(vector([3, 9, 5]), "node_filesystem_avail_bytes")
    assert chart["kind"] == "bar" and chart["unit"] == "bytes"
    assert chart["bars"] == [{"name": "h1", "value": 9.0}, {"name": "h2", "value": 5.0}, {"name": "h0", "value": 3.0}]
    assert charts.from_result(vector([1, 1, 1])) is None          # `up` on a healthy fleet shows nothing
    assert charts.from_result(vector([42])) is None               # one number is a figure, not a chart
    assert len(charts.from_result(vector(range(40)))["bars"]) == charts.MAX_BARS


def test_anything_else_is_left_alone():
    for text in ("", "load average: 0.1", "{not json", '{"resultType": "matrix"}', '["resultType"]',
                 json.dumps({"resultType": "matrix", "result": [{"metric": {}, "values": [[1, "NaN"], [2, "+Inf"]]}]}),
                 json.dumps({"resultType": "streams", "result": [{"stream": {}, "values": [["1", "a log line"]]}]})):
        assert charts.from_result(text) is None


async def test_a_metrics_result_carries_its_chart_and_tells_the_model_so(engine, monkeypatch):
    replies = {"prometheus__query_range": matrix(3), "prometheus__list_metrics": '["up", "node_load1"]'}

    async def call(name, args):
        return replies[name]

    monkeypatch.setattr(engine.mcp, "has", lambda name: name in replies)
    monkeypatch.setattr(engine.mcp, "call", call)
    text, meta = await engine.toolbox.call("prometheus__query_range", {"query": "node_load1"}, Turn(OWNER, "s1"))
    assert meta["chart"]["kind"] == "line" and meta["chart"]["title"] == "node_load1"
    assert text.endswith(charts.NOTE) and text.startswith("Samples over time for 3 series")
    text, meta = await engine.toolbox.call("prometheus__list_metrics", {}, Turn(OWNER, "s1"))
    assert meta == {} and charts.NOTE not in text


def test_which_targets_answer_is_left_as_a_list():
    result = json.dumps({"resultType": "vector", "result": [{"metric": {"__name__": "up", "instance": f"h{i}:9100"}, "value": [1, str(i - 1)]} for i in (1, 2, 3)]})
    assert charts.from_result(result, "up == 0") is None
    assert charts.from_result(result, 'up{job="node"}') is None
    assert charts.from_result(result, "node_load1") is not None
    # Which services run where, and which OS a host has, are lists as well.
    assert charts.from_result(result, 'count by (name) (node_systemd_unit_state{state="active"} == 1)') is None
    assert charts.from_result(result, "count by (instance, pretty_name) (node_os_info)") is None
    # What is not drawn says how many series it has, so that a total is never counted by the model.
    assert charts.series_count(result).startswith("[This result has 3 series, one per row.")
    assert charts.series_count("plain text") == "" and charts.series_count('{"items": []}') == ""


def test_a_boot_time_is_given_to_the_model_as_an_age_and_not_drawn():
    result = json.dumps({"resultType": "vector", "result": [
        {"metric": {"instance": "app1:9100"}, "value": [1_800_000_000, "1799568000"]}]})
    query = 'node_boot_time_seconds{instance="app1:9100"}'
    assert charts.from_result(result, query) is None
    note = charts.ages(result, query)
    assert "not durations" in note and "app1" in note and "5.0 days" in note
    uptime = json.dumps({"resultType": "vector", "result": [{"metric": {"instance": "app1:9100"}, "value": [1_800_000_000, "432000"]}]})
    assert charts.ages(uptime, "time() - node_boot_time_seconds") == ""


@pytest.mark.parametrize("query", [
    "100 - (avg by (instance) (rate(node_boot_time_seconds[5m])) * 100)",
    'irate(node_boot_time_seconds{instance=~"app.{1,2}"}[5m])',
    "increase(process_start_time_seconds[1h])",
    "node_boot_time_seconds / 86400",
    'avg by (instance) (node_boot_time_seconds{instance="app1:9100"}) / 3600',
    "100 - (node_boot_time_seconds * 100) / (time() * 100)",
    "max(node_boot_time_seconds) by (instance) / 86400",
    "topk(5, node_boot_time_seconds) / 3600",
    "time() - node_boot_time_seconds / 86400",
    "time() / node_boot_time_seconds",
])
def test_a_query_that_says_nothing_about_uptime_is_not_run(query):
    why = charts.timestamp_misuse(query)
    assert why.startswith("Not run:") and "time() - " in why


@pytest.mark.parametrize("query", [
    "node_boot_time_seconds",
    "time() - node_boot_time_seconds",
    "(time() - node_boot_time_seconds) / 86400",
    "(node_time_seconds - node_boot_time_seconds) / 86400",
    "changes(node_boot_time_seconds[7d])",
    "time() - max by (instance) (node_boot_time_seconds)",
    "node_boot_time_seconds > time() - 3600",
    "node_boot_time_seconds * on (instance) group_left (release) node_uname_info",
    "rate(node_cpu_seconds_total[5m])",
    "rate(node_disk_io_time_seconds_total[5m]) / 2",
    'rate({job="systemd"} |= "node_boot_time_seconds" [5m])',
])
def test_an_ordinary_query_is_run(query):
    assert charts.timestamp_misuse(query) == ""
