"""Synthetic tests for the single-visit candidate; no ECU interactions."""
import copy

import pytest

from guzzionboard.map_analysis import analyze_fuel_log

TABLE = {
    "id": "fixture", "title": "synthetic", "x": [0, 100], "y": [0, 100],
    "values": [[10, 10], [10, 10]], "raw_values": [[10, 10], [10, 10]],
}


def analyze(rows, **kwargs):
    defaults = {"settle_time_ms": 0, "min_samples": 3, "min_cell_duration_ms": 1000}
    defaults.update(kwargs)
    return analyze_fuel_log(TABLE, rows, x_channel="x", y_channel="y",
                            measured_afr_channel="afr", target_afr_constant=14.7,
                            time_channel="t", **defaults)


def rows(n=31):
    return [{"t": i / 10, "x": 0, "y": 0, "afr": 15} for i in range(n)]


def test_separated_visits_cannot_qualify_by_first_to_last_span():
    data = rows(102)
    for i in range(2, 100):
        data[i]["x"] = 100
    result = analyze(data)
    cell = next(c for c in result["cells"] if c["col"] == 0)
    assert (cell["samples"], cell["total_accepted_samples"], cell["visit_count"]) == (2, 4, 2)
    assert cell["time_span_s"] == 0.1
    assert not cell["eligible"]
    assert not any(p["col"] == 0 for p in result["proposals"])


def test_one_long_visit_is_eligible_and_other_visits_not_used_in_statistics():
    data = rows(40)
    for i in range(12, 22):
        data[i]["x"] = 100
    for i in range(22, 40):
        data[i]["afr"] = 16
    result = analyze(data)
    cell = next(c for c in result["cells"] if c["col"] == 0)
    assert cell["eligible"] and cell["visit_count"] == 2
    assert (cell["samples"], cell["total_accepted_samples"], cell["excluded_other_visit_samples"]) == (18, 30, 12)
    assert cell["time_span_s"] == 1.7
    assert cell["measured_afr"] == 16
    assert result["rows_used_in_selected_visits"] < result["rows_used"]


def test_selection_longest_even_if_unstable_shorter_is_stable():
    data = rows(35)
    for i in range(12, 16):
        data[i]["x"] = 100
    for i in range(16, 35):
        data[i]["afr"] = 12 if i % 2 else 16
    cell = next(c for c in analyze(data)["cells"] if c["col"] == 0)
    assert cell["samples"] == 19 and not cell["eligible"]
    assert "too variable" in cell["eligibility"]


def test_rejected_afr_splits_same_cell_and_preserves_state_only_anchors():
    data = rows(31)
    data[15]["afr"] = 31  # Out of the valid range, not missing.
    cell = analyze(data)["cells"][0]
    assert cell["visit_count"] == 2 and cell["samples"] == 15
    data = rows(31)
    for i in range(1, 30):
        data[i]["afr"] = None
    cell = analyze(data, min_samples=2)["cells"][0]
    assert cell["samples"] == 2 and cell["time_span_s"] == 3.0 and cell["eligible"]


def test_state_outside_axis_and_invalid_state_split():
    for invalid in (None, 200):
        data = rows(31)
        data[15]["x"] = invalid
        cell = analyze(data)["cells"][0]
        assert cell["visit_count"] == 2
        assert cell["time_span_s"] == 1.4


def test_gap_splits_even_when_observations_same_cell():
    data = [r for i, r in enumerate(rows(31)) if i not in (14, 15, 16)]
    cell = analyze(data)["cells"][0]
    assert cell["visit_count"] == 2
    # The baseline alignment also rejects exact samples adjacent to a gap.
    assert cell["time_span_s"] == 1.2


def test_duplicate_measurements_are_rejected_and_split_visit():
    data = rows(31)
    data.append(copy.deepcopy(data[15]))
    result = analyze(data)
    assert result["skipped"]["duplicate_observation"] == 2
    cell = result["cells"][0]
    assert cell["visit_count"] == 2 and cell["samples"] == 15


def test_missing_timestamp_rejects_even_zero_settle():
    data = rows(31) + [{"t": None, "x": 0, "y": 0, "afr": None}]
    result = analyze(data)
    assert not result["proposals"] and result["rows_used"] == 0


def test_tie_selects_more_samples_then_earliest():
    data = rows(31)
    for i in (10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20):
        data[i]["x"] = 100
    for i in range(21, 31):
        data[i]["afr"] = 16
    cell = next(c for c in analyze(data, min_cell_duration_ms=0)["cells"] if c["col"] == 0)
    assert cell["samples"] == 10 and cell["measured_afr"] == 15


def test_delay_units_reverse_order_do_not_combine_visits():
    data = rows(31)
    for i in range(10, 21):
        data[i]["x"] = 100
    data = [{**r, "t": round(r["t"] * 1000)} for r in data]
    result = analyze(list(reversed(data)), timestamp_unit="milliseconds", wideband_delay_ms=100)
    cell = next(c for c in result["cells"] if c["col"] == 0)
    assert cell["visit_count"] == 2 and not cell["duration_eligible"]
    assert result["time_alignment"]["timeline_reordered"]


def test_no_timestamp_mode_remains_row_synchronous():
    data = rows(3)
    report = analyze_fuel_log(TABLE, data, x_channel="x", y_channel="y",
                              measured_afr_channel="afr", target_afr_constant=14.7)
    assert report["proposals"] and report["cells"][0]["time_span_s"] is None
    assert not report["time_alignment"]["enabled"]
    assert "not evaluated" in report["warnings"][3]


@pytest.mark.parametrize("seed", range(20))
def test_random_integer_time_visits_against_simple_run_oracle(seed):
    import random

    randomizer = random.Random(seed)
    data = [{"t": i, "x": randomizer.choice([0, 100]), "y": 0, "afr": 15}
            for i in range(80)]
    report = analyze(data, max_time_gap_ms=1000, min_cell_duration_ms=0, min_samples=1)
    for cell in report["cells"]:
        target = 100 * cell["col"]
        runs = []
        current = 0
        for row in data:
            if row["x"] == target:
                current += 1
            elif current:
                runs.append(current)
                current = 0
        if current:
            runs.append(current)
        assert cell["visit_count"] == len(runs)
        assert cell["samples"] == max(runs)
        assert cell["time_span_s"] == max(runs) - 1
        assert cell["total_accepted_samples"] == sum(runs)


def test_api_reports_disconnected_visits_without_eligible_proposal(tmp_path, monkeypatch):
    from test_maps import DEVICE_SIZE, build_xdf

    from guzzionboard.maps import XdfFile
    from guzzionboard.server import Api
    from guzzionboard.workstation import Workstation

    xdf = XdfFile.from_string(build_xdf())
    path = tmp_path / "synthetic.bin"
    path.write_bytes(bytes(DEVICE_SIZE))
    api = Api(Workstation(session_dir=tmp_path / "sessions"))
    monkeypatch.setattr(api, "_load_xdf", lambda ref: xdf)
    rows = [{"t": i / 10, "x": 0, "y": 0 if i in (0, 1, 100, 101) else 1, "afr": 15}
            for i in range(102)]
    status, report = api.post_maps_analyze_log({
        "path": str(path), "xdf": "fixture", "table": "Speedo correction",
        "x_channel": "x", "y_channel": "y", "measured_afr_channel": "afr",
        "target_afr_constant": 14.7, "time_channel": "t", "settle_time_ms": 0,
        "min_cell_duration_ms": 1000, "min_samples": 3, "rows": rows,
    })
    assert status == 200 and report["review_only"]
    cell = next(c for c in report["cells"] if (c["row"], c["col"]) == (0, 0))
    assert (cell["visit_count"], cell["samples"], cell["total_accepted_samples"]) == (2, 2, 4)
    assert not cell["eligible"]
    assert not any((p["row"], p["col"]) == (0, 0) for p in report["proposals"])


def test_close_target_axis_interpolates_distinct_breakpoints():
    data = [{"x": 0.50000000005, "y": 0, "afr": 15} for _ in range(3)]
    target = {"x": [0.5, 0.5000000001], "y": [0], "values": [[14, 15]]}
    result = analyze_fuel_log(
        TABLE, data, x_channel="x", y_channel="y", measured_afr_channel="afr",
        target_afr_table=target,
    )
    assert result["cells"][0]["target_afr"] == pytest.approx(14.5, abs=1e-4)
    assert result["proposals"]


def test_stability_guard_rejects_boundary_and_accepts_clearly_below():
    table = TABLE
    at_limit = [{"x": 0, "y": 0, "afr": value} for value in (14.2, 15.2)] * 2
    result = analyze_fuel_log(
        table, at_limit, x_channel="x", y_channel="y", measured_afr_channel="afr",
        target_afr_constant=14.7, max_afr_stddev=0.5,
    )
    assert not result["proposals"]
    assert "within 1e-9" in result["cells"][0]["eligibility"]
    result = analyze_fuel_log(
        table, at_limit, x_channel="x", y_channel="y", measured_afr_channel="afr",
        target_afr_constant=14.7, max_afr_stddev=0.500001,
    )
    assert len(result["proposals"]) == 1
