"""Synthetic candidate characterization; not physical ECU validation."""
from __future__ import annotations

import copy
import random

import pytest

from guzzionboard.map_analysis import analyze_fuel_log

TABLE = {
    "id": "fixture", "title": "synthetic", "x": [0, 100], "y": [0, 100],
    "values": [[10, 10], [10, 10]], "raw_values": [[10, 10], [10, 10]],
}


def rows(observation=15, epoch=0):
    return [
        {"t": epoch + i / 10, "x": 0, "y": 0, "afr": 15 if i == observation else None}
        for i in range(31)
    ]


def run(data, **kw):
    options = {"settle_time_ms": 500, "min_samples": 1, "min_cell_duration_ms": 0}
    options.update(kw)
    return analyze_fuel_log(TABLE, data, x_channel="x", y_channel="y",
                            measured_afr_channel="afr", target_afr_constant=14.7,
                            time_channel="t", **options)


def check(data, accepted, **kw):
    result = run(data, **kw)
    assert result["rows_used"] == int(accepted)
    assert len(result["proposals"]) == int(accepted)
    assert result["review_only"] is True
    return result


def test_stable_and_interior_excursions():
    data = rows()
    check(data, True)
    for point in (10, 12, 18, 20):
        changed = copy.deepcopy(data)
        changed[point]["x"] = 100
        check(changed, False)
    outside = copy.deepcopy(data)
    outside[12]["y"] = 200
    check(outside, False)


def test_missing_afr_is_state_anchor_and_invalid_state_is_barrier():
    data = rows()
    assert check(data, True)["time_alignment"]["state_only_rows"] == 30
    data[12]["x"] = None
    check(data, False)


def test_gap_inside_window_and_duplicate_conflict():
    data = rows()
    check([r for i, r in enumerate(data) if i not in (12, 13)], False)
    # An identical duplicate keeps deterministic state; conflicting or invalid
    # duplicates are ambiguous barriers, regardless of original ordering.
    check(data + [copy.deepcopy(data[12])], True)
    altered = {**data[12], "x": 100}
    check(data + [altered], False)
    check([altered] + data, False)
    check(data + [{**data[12], "x": None}], False)


def test_unknown_timestamp_cannot_be_located():
    data = rows() + [{"t": None, "x": 0, "y": 0, "afr": None}]
    check(data, False)


def test_order_units_delay_and_rate_limit():
    data = rows(observation=17)
    data[12]["x"] = 100
    check(data, False, wideband_delay_ms=200, max_x_rate_per_s=1)
    stable = rows(observation=17)
    result = check(list(reversed(stable)), True, wideband_delay_ms=200)
    assert result["time_alignment"]["timeline_reordered"]
    ms = [{**r, "t": round(r["t"] * 1000)} for r in stable]
    check(ms, True, wideband_delay_ms=200, timestamp_unit="milliseconds")


@pytest.mark.parametrize("axis", ["x", "y"])
@pytest.mark.parametrize("final", [0, 40])
def test_rate_limit_uses_both_one_sided_slopes_at_a_state_timestamp(axis, final):
    # Reversal and unequal one-sided slopes can be hidden by averaging the
    # neighbouring state points. Both remain within the same map cell.
    data = [{"t": i, "x": 0, "y": 0, "afr": 15 if i == 1 else None}
            for i in range(3)]
    data[1][axis] = 40
    data[2][axis] = final
    limit = {f"max_{axis}_rate_per_s": 25}
    rejected = run(data, settle_time_ms=0, max_time_gap_ms=1000, **limit)
    assert rejected["skipped"]["transient"] == 1
    assert rejected["rows_used"] == 0 and not rejected["proposals"]
    limit[f"max_{axis}_rate_per_s"] = 40
    accepted = run(data, settle_time_ms=0, max_time_gap_ms=1000, **limit)
    assert accepted["rows_used"] == 1 and len(accepted["proposals"]) == 1


@pytest.mark.parametrize("bad_time", [0.05, 0.15])
@pytest.mark.parametrize("axis", ["x", "y"])
def test_rate_at_exact_sample_cannot_cross_invalid_state(bad_time, axis):
    data = [{"t": 0, "x": 0, "y": 0, "afr": None},
            {"t": 0.1, "x": 0, "y": 0, "afr": 15},
            {"t": 0.2, "x": 0, "y": 0, "afr": None},
            {"t": bad_time, "x": None, "y": 0, "afr": None}]
    options = {"settle_time_ms": 0, f"max_{axis}_rate_per_s": 5}
    rejected = run(data, **options)
    assert rejected["skipped"]["alignment_gap"] == 1
    assert rejected["rows_used"] == 0 and not rejected["proposals"]
    # With no rate filter the exact state is sufficient for a zero window.
    assert run(data, settle_time_ms=0)["rows_used"] == 1


def test_repeated_same_cell_reversals_do_not_gain_nonzero_dwell():
    data = [{"t": i / 10, "x": 40 if i % 2 else 0, "y": 0, "afr": 15}
            for i in range(31)]
    rejected = run(data, settle_time_ms=200, min_cell_duration_ms=1000,
                   min_samples=3, max_x_rate_per_s=5)
    assert rejected["rows_used"] == 0 and not rejected["proposals"]
    assert rejected["skipped"]["transient"] == 31


def test_epoch_times_do_not_alias_distant_neighbour():
    data = rows(epoch=1_700_000_000)
    # An interior excursion is still detected with epoch-scale timestamps.
    data[11]["x"] = 100
    check(data, False)
    check(rows(epoch=1_700_000_000), True)


def test_zero_settle_does_not_claim_continuous_window():
    data = rows()
    data[12]["x"] = 100
    check(data, True, settle_time_ms=0)


@pytest.mark.parametrize("seed", range(20))
def test_random_dense_windows_against_simple_node_oracle(seed):
    rng = random.Random(seed)
    data = rows()
    for i in range(31):
        if i != 15:
            data[i]["x"] = rng.choice([0, 0, 100])
            data[i]["y"] = rng.choice([0, 0, 100])
    expected = all(data[i]["x"] == data[i]["y"] == 0 for i in range(10, 21))
    check(data, expected)


def test_epoch_fractional_alignment_does_not_round_to_future_sample():
    data = rows(observation=12, epoch=1_700_000_000)
    for point in data[11:]:
        point["x"] = 100
    result = run(data, wideband_delay_ms=160, settle_time_ms=0)
    assert result["rows_used"] == 1
    assert result["cells"][0]["col"] == 0  # Interpolated at t=1.04, not t=1.1.
