"""Offline log overlays and bounded, review-only fuel correction proposals.

This module deliberately does not write calibration images.  It bins measured and
TARGET air/fuel ratio samples against an already-rendered XDF table and reports a
proposal that still has to pass the normal evidence, preview, fitment, and
liability gates in :mod:`guzzionboard.tuning`.
"""

from __future__ import annotations

import math
import statistics
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from typing import Any


class LogAnalysisError(ValueError):
    """Raised when a log cannot support a defensible correction proposal."""


def _number(value: Any, label: str) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise LogAnalysisError(f"{label} must be numeric") from exc
    if not math.isfinite(number):
        raise LogAnalysisError(f"{label} must be finite")
    return number


def _numeric_axis(table: dict, name: str) -> list[float]:
    try:
        values = [_number(value, f"{name}-axis value") for value in table[name]]
    except KeyError as exc:
        raise LogAnalysisError(f"table has no {name} axis") from exc
    if not values:
        raise LogAnalysisError(f"table has an empty {name} axis")
    if len(set(values)) != len(values):
        raise LogAnalysisError(f"table {name} axis contains duplicate values")
    return values


def _nearest(values: list[float], sample: float) -> int | None:
    low, high = min(values), max(values)
    if sample < low or sample > high:
        return None
    return min(range(len(values)), key=lambda index: abs(values[index] - sample))


def _interp_1d(axis: list[float], sample: float) -> tuple[int, int, float] | None:
    """Return ``(lo_idx, hi_idx, t)`` along a monotonic or arbitrary numeric axis."""
    low, high = min(axis), max(axis)
    if sample < low or sample > high:
        return None
    pairs = sorted((val, idx) for idx, val in enumerate(axis))
    pos = bisect_left([p[0] for p in pairs], sample)
    if pos == 0:
        return pairs[0][1], pairs[0][1], 0.0
    if pos >= len(pairs):
        return pairs[-1][1], pairs[-1][1], 0.0
    v0, i0 = pairs[pos - 1]
    v1, i1 = pairs[pos]
    # Duplicate axes are rejected above; distinct breakpoints must remain
    # distinct even when they are close on a large or fine-grained scale.
    if v0 == v1:
        return i0, i0, 0.0
    return i0, i1, (sample - v0) / (v1 - v0)


def analyze_fuel_log(
    table: dict,
    rows: list[dict],
    *,
    x_channel: str,
    y_channel: str,
    measured_afr_channel: str,
    target_afr_channel: str = "",
    target_afr_constant: float | None = None,
    target_afr_table: dict | None = None,
    min_samples: int = 3,
    max_correction_percent: float = 10.0,
    max_afr_stddev: float = 0.5,
    time_channel: str = "",
    timestamp_unit: str = "seconds",
    wideband_delay_ms: float = 0.0,
    settle_time_ms: float = 500.0,
    max_time_gap_ms: float = 250.0,
    min_cell_duration_ms: float = 1000.0,
    max_x_rate_per_s: float | None = None,
    max_y_rate_per_s: float | None = None,
    afr_unit: str = "afr",
    stoich_afr: float = 14.7,
    binning_mode: str = "nearest",
) -> dict:
    """Bin an offline log and return bounded fuel correction proposals.

    The conventional fuel-duration relationship is used: ``measured / target``.
    A lean sample (measured AFR above target) therefore proposes more fuel.  No
    claim is made that the selected map is a fuel-duration map; that semantic
    review remains the operator's responsibility.
    """

    if not isinstance(rows, list) or not rows:
        raise LogAnalysisError("at least one log row is required")
    if len(rows) > 200_000:
        raise LogAnalysisError("log analysis is limited to 200000 rows")
    required = {
        "x_channel": x_channel,
        "y_channel": y_channel,
        "measured_afr_channel": measured_afr_channel,
    }
    for label, value in required.items():
        if not isinstance(value, str) or not value.strip():
            raise LogAnalysisError(f"{label} is required")

    target_channel_str = str(target_afr_channel or "").strip()
    has_const_target = target_afr_constant not in (None, "")
    has_table_target = target_afr_table is not None
    target_sources = int(bool(target_channel_str)) + int(has_const_target) + int(has_table_target)
    if target_sources == 0:
        raise LogAnalysisError(
            "target_afr_channel is required (or supply target_afr_constant or target_afr_table)"
        )
    if target_sources > 1:
        raise LogAnalysisError(
            "provide only one of target_afr_channel, target_afr_constant, or target_afr_table"
        )

    const_target_value: float | None = None
    target_table_x: list[float] = []
    target_table_y: list[float] = []
    target_table_grid: list[list[float]] = []
    if target_channel_str:
        target_mode = "channel"
        if measured_afr_channel == target_channel_str:
            raise LogAnalysisError("measured and target AFR must use different columns")
    elif has_const_target:
        target_mode = "constant"
        if isinstance(target_afr_constant, bool):
            raise LogAnalysisError("target_afr_constant must be numeric")
        const_target_value = _number(target_afr_constant, "target_afr_constant")
        if not 9.0 <= const_target_value <= 22.0:
            raise LogAnalysisError("target_afr_constant must be from 9.0 to 22.0 AFR")
    else:
        target_mode = "table"
        if not isinstance(target_afr_table, dict):
            raise LogAnalysisError("target_afr_table must be a rendered table object")
        target_table_x = _numeric_axis(target_afr_table, "x")
        target_table_y = _numeric_axis(target_afr_table, "y")
        raw_grid = target_afr_table.get("values")
        if not isinstance(raw_grid, list) or len(raw_grid) != len(target_table_y):
            raise LogAnalysisError("target_afr_table values do not match its y axis")
        for r_vals in raw_grid:
            if not isinstance(r_vals, list) or len(r_vals) != len(target_table_x):
                raise LogAnalysisError("target_afr_table values do not match its x axis")
            target_table_grid.append([_number(v, "target_afr_table cell") for v in r_vals])

    def lookup_table_target(xv: float, yv: float) -> float | None:
        ix = _interp_1d(target_table_x, xv)
        iy = _interp_1d(target_table_y, yv)
        if ix is None or iy is None:
            return None
        c0, c1, tx = ix
        r0, r1, ty = iy
        top = target_table_grid[r0][c0] * (1.0 - tx) + target_table_grid[r0][c1] * tx
        bot = target_table_grid[r1][c0] * (1.0 - tx) + target_table_grid[r1][c1] * tx
        return top * (1.0 - ty) + bot * ty
    if not isinstance(min_samples, int) or not 1 <= min_samples <= 1000:
        raise LogAnalysisError("min_samples must be an integer from 1 to 1000")
    limit = _number(max_correction_percent, "max_correction_percent")
    if not 0 < limit <= 15:
        raise LogAnalysisError("max_correction_percent must be greater than 0 and at most 15")
    deviation_limit = _number(max_afr_stddev, "max_afr_stddev")
    if not 0.05 <= deviation_limit <= 3:
        raise LogAnalysisError("max_afr_stddev must be from 0.05 to 3 AFR")
    time_channel = str(time_channel or "").strip()
    timestamp_unit = str(timestamp_unit or "").strip().lower()
    if timestamp_unit not in ("seconds", "milliseconds"):
        raise LogAnalysisError("timestamp_unit must be seconds or milliseconds")
    delay_s = _number(wideband_delay_ms, "wideband_delay_ms") / 1000.0
    settle_s = _number(settle_time_ms, "settle_time_ms") / 1000.0
    gap_s = _number(max_time_gap_ms, "max_time_gap_ms") / 1000.0
    duration_s = _number(min_cell_duration_ms, "min_cell_duration_ms") / 1000.0
    if not 0 <= delay_s <= 5:
        raise LogAnalysisError("wideband_delay_ms must be from 0 to 5000")
    if not 0 <= settle_s <= 5:
        raise LogAnalysisError("settle_time_ms must be from 0 to 5000")
    if not 0.001 <= gap_s <= 5:
        raise LogAnalysisError("max_time_gap_ms must be from 1 to 5000")
    if not 0 <= duration_s <= 60:
        raise LogAnalysisError("min_cell_duration_ms must be from 0 to 60000")
    x_rate_limit = None if max_x_rate_per_s in (None, "") else _number(
        max_x_rate_per_s, "max_x_rate_per_s"
    )
    y_rate_limit = None if max_y_rate_per_s in (None, "") else _number(
        max_y_rate_per_s, "max_y_rate_per_s"
    )
    if x_rate_limit is not None and x_rate_limit <= 0:
        raise LogAnalysisError("max_x_rate_per_s must be greater than 0")
    if y_rate_limit is not None and y_rate_limit <= 0:
        raise LogAnalysisError("max_y_rate_per_s must be greater than 0")
    if not time_channel and (delay_s or x_rate_limit is not None or y_rate_limit is not None):
        raise LogAnalysisError(
            "time_channel is required for delay compensation or rate filtering"
        )
    afr_unit_norm = str(afr_unit or "afr").strip().lower()
    if afr_unit_norm not in ("afr", "lambda"):
        raise LogAnalysisError("afr_unit must be 'afr' or 'lambda'")
    if isinstance(stoich_afr, bool):
        raise LogAnalysisError("stoich_afr must be numeric")
    stoich_val = _number(stoich_afr, "stoich_afr")
    if not 6.0 <= stoich_val <= 20.0:
        raise LogAnalysisError("stoich_afr must be between 6.0 and 20.0")
    binning_norm = str(binning_mode or "nearest").strip().lower()
    if binning_norm not in ("nearest", "bilinear"):
        raise LogAnalysisError("binning_mode must be 'nearest' or 'bilinear'")
    if binning_norm == "bilinear" and time_channel:
        raise LogAnalysisError(
            "binning_mode='bilinear' requires row-synchronous mode (no time_channel); "
            "use 'nearest' for single-visit dwell alignment"
        )

    x_values = _numeric_axis(table, "x")
    y_values = _numeric_axis(table, "y")
    buckets: dict[
        tuple[int, int], list[tuple[float, float, float, float, float | None, float]]
    ] = defaultdict(list)
    accepted_row_count = 0
    skipped = {
        "invalid": 0,
        "invalid_timestamp": 0,
        "alignment_gap": 0,
        "transient": 0,
        "outside_axes": 0,
        "afr_out_of_range": 0,
        "duplicate_observation": 0,
    }
    parsed: list[dict[str, float | None]] = []
    timeline_rows: list[dict[str, float]] = []
    time_scale = 0.001 if timestamp_unit == "milliseconds" else 1.0
    original_times: list[float] = []
    state_only_rows = 0
    invalid_state_times: list[float] = []
    unknown_state_time = False
    for source in rows:
        if not isinstance(source, dict):
            unknown_state_time = True
            skipped["invalid"] += 1
            continue
        if time_channel:
            try:
                at = _number(source.get(time_channel), time_channel) * time_scale
            except LogAnalysisError:
                unknown_state_time = True
                skipped["invalid_timestamp"] += 1
                continue
            try:
                xv = _number(source.get(x_channel), x_channel)
                yv = _number(source.get(y_channel), y_channel)
                tv: float = (
                    _number(source.get(target_channel_str), target_channel_str)
                    if target_mode == "channel"
                    else (const_target_value if target_mode == "constant" and const_target_value is not None else 0.0)
                )
                state_row: dict[str, float] = {
                    "x": xv,
                    "y": yv,
                    "target": tv,
                    "time": at,
                }
            except LogAnalysisError:
                invalid_state_times.append(at)
                skipped["invalid"] += 1
                continue
            # State rows remain useful interpolation anchors even when that
            # logger tick has no valid wideband observation.
            timeline_rows.append(state_row)
            original_times.append(at)
            try:
                measured = _number(
                    source.get(measured_afr_channel), measured_afr_channel
                )
            except LogAnalysisError:
                skipped["invalid"] += 1
                state_only_rows += 1
                continue
            parsed.append({**state_row, "measured": measured})
        else:
            try:
                xv = _number(source.get(x_channel), x_channel)
                yv = _number(source.get(y_channel), y_channel)
                measured = _number(
                    source.get(measured_afr_channel), measured_afr_channel
                )
                if target_mode == "channel":
                    tv = _number(source.get(target_channel_str), target_channel_str)
                elif target_mode == "constant":
                    assert const_target_value is not None
                    tv = const_target_value
                else:
                    tv = 0.0
                parsed.append({
                    "x": xv,
                    "y": yv,
                    "measured": measured,
                    "target": tv,
                    "time": None,
                })
            except LogAnalysisError:
                skipped["invalid"] += 1

    timeline_reordered = False
    duplicate_timestamps = 0
    timeline: list[dict[str, float]] = []
    times: list[float] = []
    if time_channel:
        # Loggers can emit more than one state sample at the same clock tick.
        # Conflicting state points form a barrier; duplicate measured
        # observations are rejected below rather than inflating sample counts.
        by_time: dict[float, dict[str, float]] = {}
        for sample in timeline_rows:
            at = sample["time"]
            if at in by_time and any(
                sample[key] != by_time[at][key] for key in ("x", "y", "target")
            ):
                invalid_state_times.append(at)
            by_time[at] = sample
        times = sorted(by_time)
        timeline = [by_time[at] for at in times]
        duplicate_timestamps = len(timeline_rows) - len(timeline)
        if len(timeline) < 2:
            raise LogAnalysisError(
                "time-aware analysis needs at least two valid, distinct timestamps"
            )
        timeline_reordered = (
            original_times != sorted(original_times)
            or duplicate_timestamps > 0
        )

    def timeline_value(at: float) -> dict[str, float] | None:
        """Linearly align state channels and expose local axis rates."""
        position = bisect_left(times, at)
        if position < len(times) and math.isclose(
            times[position], at, rel_tol=0.0, abs_tol=1e-12
        ):
            exact = timeline[position]
            # A central difference can cancel equal and opposite movements at
            # a reversal. Conservatively use the larger magnitude of the
            # adjacent segment slopes for each axis at an exact timestamp.
            neighbours = []
            if position:
                neighbours.append((timeline[position - 1], exact))
            if position + 1 < len(timeline):
                neighbours.append((exact, timeline[position + 1]))
            rates: dict[str, list[float]] = {"x": [], "y": []}
            for before, after in neighbours:
                delta = after["time"] - before["time"]
                if delta <= 0 or delta > gap_s:
                    return None
                for axis in rates:
                    rates[axis].append(abs((after[axis] - before[axis]) / delta))
            return {
                "x": exact["x"],
                "y": exact["y"],
                "target": exact["target"],
                "x_rate": max(rates["x"]),
                "y_rate": max(rates["y"]),
            }
        if position == 0 or position == len(times):
            return None
        before, after = timeline[position - 1], timeline[position]
        delta = after["time"] - before["time"]
        if delta <= 0 or delta > gap_s:
            return None
        fraction = (at - before["time"]) / delta
        return {
            key: before[key] + (after[key] - before[key]) * fraction
            for key in ("x", "y", "target")
        } | {
            "x_rate": (after["x"] - before["x"]) / delta,
            "y_rate": (after["y"] - before["y"]) / delta,
        }

    # Prefix summaries let each window query run in logarithmic time even for
    # a long/high-rate log. A segment is accepted only under linear
    # interpolation between valid timestamps, not as proof of actual motion.
    locations = [(_nearest(y_values, point["y"]), _nearest(x_values, point["x"]))
                 for point in timeline]
    changes = [0]
    gaps = [0]
    for index in range(1, len(timeline)):
        changes.append(changes[-1] + (locations[index] != locations[index - 1]))
        gaps.append(gaps[-1] + (times[index] - times[index - 1] > gap_s))
    invalid_state_times.sort()

    def settled_window(start: float, end: float, row: int, col: int) -> bool:
        # A record with no usable timestamp cannot be placed outside the
        # window, so no window in that log can be asserted settled.
        if unknown_state_time or not times or start < times[0] or end > times[-1]:
            return False
        before, after = timeline_value(start), timeline_value(end)
        if before is None or after is None:
            return False
        wanted = (row, col)
        for value in (before, after):
            if (_nearest(y_values, value["y"]), _nearest(x_values, value["x"])) != wanted:
                return False
        first, after_last = bisect_left(times, start), bisect_right(times, end)
        if first < after_last:
            last = after_last - 1
            if locations[first] != wanted or changes[last] != changes[first]:
                return False
        # Check every bracketing segment intersecting the window, including
        # partial boundary segments. Bad state inside a bracketing segment
        # makes interpolation unsupported even if it lies just outside it.
        left = max(0, bisect_right(times, start) - 1)
        right = min(len(times) - 1, bisect_left(times, end))
        if gaps[right] != gaps[left]:
            return False
        bad_index = bisect_left(invalid_state_times, times[left])
        return bad_index == len(invalid_state_times) or invalid_state_times[bad_index] > times[right]

    def exact_rate_segments_have_barrier(at: float) -> bool:
        """Do not estimate one-sided rates across known invalid state rows."""
        position = bisect_left(times, at)
        if position == len(times) or not math.isclose(
            times[position], at, rel_tol=0.0, abs_tol=1e-12
        ):
            return False  # settled_window checks fractional alignment brackets
        left = max(0, position - 1)
        right = min(len(times) - 1, position + 1)
        bad_index = bisect_left(invalid_state_times, times[left])
        return bad_index < len(invalid_state_times) and invalid_state_times[bad_index] <= times[right]

    observation_counts = Counter(sample["time"] for sample in parsed) if time_channel else {}
    rejected_times: list[float] = []
    for parsed_sample in parsed:
        measured_opt = parsed_sample["measured"]
        assert measured_opt is not None
        measured = measured_opt
        aligned_time = parsed_sample["time"]
        state: dict[str, float | None] = parsed_sample
        x_rate = y_rate = 0.0
        if time_channel:
            sample_time = parsed_sample["time"]
            assert sample_time is not None
            aligned_time = sample_time - delay_s
            if observation_counts[sample_time] > 1:
                rejected_times.append(aligned_time)
                skipped["duplicate_observation"] += 1
                continue
            aligned = timeline_value(aligned_time)
            if aligned is None or (
                (x_rate_limit is not None or y_rate_limit is not None)
                and exact_rate_segments_have_barrier(aligned_time)
            ):
                rejected_times.append(aligned_time)
                skipped["alignment_gap"] += 1
                continue
            state = dict(aligned)
            x_rate, y_rate = aligned["x_rate"], aligned["y_rate"]
        x_opt, y_opt, target_opt = state["x"], state["y"], state["target"]
        assert x_opt is not None and y_opt is not None and target_opt is not None
        x_sample, y_sample, target = x_opt, y_opt, target_opt
        if target_mode == "constant":
            assert const_target_value is not None
            target = const_target_value
        elif target_mode == "table":
            looked_up = lookup_table_target(x_sample, y_sample)
            if looked_up is None:
                if aligned_time is not None:
                    rejected_times.append(aligned_time)
                skipped["outside_axes"] += 1
                continue
            target = looked_up
        if afr_unit_norm == "lambda":
            if not 0.4 <= measured <= 2.5:
                if aligned_time is not None:
                    rejected_times.append(aligned_time)
                skipped["afr_out_of_range"] += 1
                continue
            measured = measured * stoich_val
            if target_mode == "channel":
                if not 0.4 <= target <= 2.5:
                    if aligned_time is not None:
                        rejected_times.append(aligned_time)
                    skipped["afr_out_of_range"] += 1
                    continue
                target = target * stoich_val
        if not (6 <= measured <= 30 and 6 <= target <= 30):
            if aligned_time is not None:
                rejected_times.append(aligned_time)
            skipped["afr_out_of_range"] += 1
            continue
        if binning_norm == "bilinear":
            ix = _interp_1d(x_values, x_sample)
            iy = _interp_1d(y_values, y_sample)
            if ix is None or iy is None:
                skipped["outside_axes"] += 1
                continue
            c0, c1, tx = ix
            r0, r1, ty = iy
            corners: dict[tuple[int, int], float] = {}
            for rr, wy in ((r0, 1.0 - ty), (r1, ty)):
                for cc, wx in ((c0, 1.0 - tx), (c1, tx)):
                    w = wx * wy
                    if w > 0.0:
                        corners[(rr, cc)] = corners.get((rr, cc), 0.0) + w
            accepted_row_count += 1
            for (rr, cc), w in corners.items():
                buckets[(rr, cc)].append((measured, target, x_sample, y_sample, aligned_time, w))
            continue
        col = _nearest(x_values, x_sample)
        row = _nearest(y_values, y_sample)
        if col is None or row is None:
            if aligned_time is not None:
                rejected_times.append(aligned_time)
            skipped["outside_axes"] += 1
            continue
        transient = (
            (x_rate_limit is not None and abs(x_rate) > x_rate_limit)
            or (y_rate_limit is not None and abs(y_rate) > y_rate_limit)
        )
        if aligned_time is not None:
            transient = transient or not settled_window(
                aligned_time - settle_s, aligned_time + settle_s, row, col
            )
        if transient:
            if aligned_time is not None:
                rejected_times.append(aligned_time)
            skipped["transient"] += 1
            continue
        accepted_row_count += 1
        buckets[(row, col)].append(
            (measured, target, x_sample, y_sample, aligned_time, 1.0)
        )

    rejected_times.sort()
    cells = []
    proposals = []
    for (row, col), all_samples in sorted(buckets.items()):
        samples = all_samples
        segments: list[list[tuple[float, float, float, float, float | None, float]]] = [samples]
        if time_channel:
            def _sample_time(item: tuple[float, float, float, float, float | None, float]) -> float:
                assert item[4] is not None
                return item[4]

            ordered = sorted(all_samples, key=_sample_time)
            segments = [[ordered[0]]]
            for entry in ordered[1:]:
                previous = segments[-1][-1]
                start, end = _sample_time(previous), _sample_time(entry)
                rejected_index = bisect_left(rejected_times, start)
                has_rejection = (rejected_index < len(rejected_times)
                                 and rejected_times[rejected_index] <= end)
                if has_rejection or not settled_window(start, end, row, col):
                    segments.append([])
                segments[-1].append(entry)
            # Choose longest single visit, then most samples, then earliest.
            # Never combine disconnected visits to compute eligibility or AFR.
            samples = max(segments, key=lambda segment: (
                _sample_time(segment[-1]) - _sample_time(segment[0]),
                len(segment),
                -_sample_time(segment[0]),
            ))
        measured_values = [sample[0] for sample in samples]
        target_values = [sample[1] for sample in samples]
        weights = [sample[5] for sample in samples]
        weight_sum = sum(weights)
        if binning_norm == "bilinear":
            measured = sum(v * w for v, w in zip(measured_values, weights)) / weight_sum
            target = sum(v * w for v, w in zip(target_values, weights)) / weight_sum
            measured_stddev = math.sqrt(
                max(0.0, sum(w * (v - measured) ** 2 for v, w in zip(measured_values, weights)) / weight_sum)
            )
            target_stddev = math.sqrt(
                max(0.0, sum(w * (v - target) ** 2 for v, w in zip(target_values, weights)) / weight_sum)
            )
            enough = weight_sum + 1e-12 >= min_samples
        else:
            measured = statistics.fmean(measured_values)
            target = statistics.fmean(target_values)
            measured_stddev = statistics.pstdev(measured_values)
            target_stddev = statistics.pstdev(target_values)
            enough = len(samples) >= min_samples
        unbounded = (measured / target - 1.0) * 100.0
        correction = max(-limit, min(limit, unbounded))
        # A narrow conservative guard band prevents last-bit platform
        # differences from authorizing a proposal right at the threshold.
        stability_margin = 1e-9
        stable = (measured_stddev < deviation_limit - stability_margin
                  and target_stddev < deviation_limit - stability_margin)
        sample_times = [sample[4] for sample in samples if sample[4] is not None]
        time_span_s = (
            max(sample_times) - min(sample_times)
            if len(sample_times) > 1 else 0.0
        )
        duration_met = not time_channel or time_span_s + 1e-12 >= duration_s
        eligible = enough and stable and duration_met
        reasons = []
        if not enough:
            reasons.append(f"needs at least {min_samples} samples")
        if not duration_met:
            reasons.append(
                f"needs at least {round(duration_s * 1000)} ms of aligned dwell"
            )
        if measured_stddev >= deviation_limit - stability_margin:
            reasons.append(
                "measured AFR is too variable" if measured_stddev > deviation_limit + stability_margin
                else "measured AFR stability is within 1e-9 of the limit"
            )
        if target_stddev >= deviation_limit - stability_margin:
            reasons.append(
                "target AFR is too variable" if target_stddev > deviation_limit + stability_margin
                else "target AFR stability is within 1e-9 of the limit"
            )
        cell = {
            "row": row,
            "col": col,
            "x": table["x"][col],
            "y": table["y"][row],
            "samples": len(samples),
            "total_accepted_samples": len(all_samples),
            "visit_count": len(segments),
            "excluded_other_visit_samples": len(all_samples) - len(samples),
            "time_span_s": round(time_span_s, 4) if time_channel else None,
            "duration_eligible": duration_met,
            "measured_afr": round(measured, 4),
            "target_afr": round(target, 4),
            "measured_afr_stddev": round(measured_stddev, 4),
            "target_afr_stddev": round(target_stddev, 4),
            "error_percent": round(unbounded, 4),
            "correction_percent": round(correction, 4),
            "clamped": correction != unbounded,
            "eligible": eligible,
            "eligibility": "eligible" if eligible else "; ".join(reasons),
        }
        if binning_norm == "bilinear":
            cell["effective_samples"] = round(weight_sum, 4)
        cells.append(cell)
        if eligible:
            before = _number(table["values"][row][col], "table value")
            proposals.append({
                **cell,
                "kind": "table",
                "id": table["id"],
                "title": table["title"],
                "units": table.get("units", ""),
                "expected_raw": table["raw_values"][row][col],
                "before": before,
                "proposed_value": before * (1.0 + correction / 100.0),
            })

    result: dict[str, Any] = {
        "table": {
            "id": table["id"],
            "title": table["title"],
            "units": table.get("units", ""),
            "x_units": table.get("x_units", ""),
            "y_units": table.get("y_units", ""),
        },
        "analysis_contract": "single-visit-v1",
        "rows_received": len(rows),
        "rows_used": accepted_row_count if binning_norm == "bilinear" else sum(len(samples) for samples in buckets.values()),
        "rows_used_in_selected_visits": accepted_row_count if binning_norm == "bilinear" else sum(cell["samples"] for cell in cells),
        "skipped": skipped,
        "target_afr_mode": target_mode,
        "target_afr_constant": const_target_value,
        "target_afr_table": (
            {"id": target_afr_table.get("id", ""), "title": target_afr_table.get("title", "")}
            if target_mode == "table" and isinstance(target_afr_table, dict) else None
        ),
        "min_samples": min_samples,
        "max_correction_percent": limit,
        "max_afr_stddev": deviation_limit,
        "time_alignment": {
            "enabled": bool(time_channel),
            "time_channel": time_channel,
            "timestamp_unit": timestamp_unit,
            "wideband_delay_ms": delay_s * 1000.0,
            "settle_time_ms": settle_s * 1000.0,
            "max_time_gap_ms": gap_s * 1000.0,
            "min_cell_duration_ms": duration_s * 1000.0 if time_channel else None,
            "max_x_rate_per_s": x_rate_limit,
            "max_y_rate_per_s": y_rate_limit,
            "timeline_points": len(timeline),
            "duplicate_timestamps": duplicate_timestamps,
            "state_only_rows": state_only_rows,
            "timeline_reordered": timeline_reordered,
            "method": (
                "measured AFR at t; linearly interpolated x/y/target at "
                "t minus wideband delay"
                if time_channel else "row-synchronous; no timestamp alignment"
            ),
        },
        "cells": cells,
        "proposals": proposals,
        "formula": "fuel change percent = clamp((mean measured AFR / mean target AFR - 1) * 100)",
        "review_only": True,
        "warnings": [
            "No image was changed. These are review-only mathematical proposals.",
            "Confirm that the selected table controls fuel quantity in the logged operating state.",
            "Cells within 1e-9 of, or above, the AFR standard deviation limit are not eligible.",
            (
                "Timestamp alignment compensates the configured wideband delay, "
                "rejects unsettled/rate-limited samples under linear interpolation; "
                "duration and AFR statistics use the longest single same-cell visit "
                "under linear interpolation; rows outside it are excluded. "
                "This cannot prove behavior between samples."
                if time_channel else
                "No timestamp channel was selected, so sensor delay and transient "
                "alignment were not evaluated."
            ),
            "Closed-loop correction, bad sensors, exhaust leaks, and incorrect delay settings can invalidate AFR corrections.",
            "A proposal still requires configuration-specific evidence, exact preview review, and liability acknowledgement before a separate build.",
        ],
    }
    if afr_unit_norm == "lambda":
        result["afr_unit"] = "lambda"
        result["stoich_afr"] = stoich_val
        result["warnings"].append(
            f"Log channel values were read as lambda (0.4-2.5) and multiplied by stoich_afr={stoich_val} into AFR; "
            "constant and XDF target tables remain in AFR."
        )
    if binning_norm == "bilinear":
        result["binning_mode"] = "bilinear"
        result["warnings"].append(
            "Bilinear cell weighting distributes each row across up to 4 enclosing table corners (weights sum to 1.0); "
            "min_samples is compared against effective_samples (sum of weights)."
        )
    return result
