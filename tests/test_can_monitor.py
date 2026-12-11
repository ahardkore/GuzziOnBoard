"""Cadence monitoring: the only CAN question this project can answer without a
signal definition.

The subject is a claim about a *log*, so most of this suite is about the ways
such a tool goes wrong: crying wolf on healthy jitter, inventing a timeline out
of timestamps that do not exist, or judging event-driven frames by a cadence
rule they never followed.  Each of those is a test, because each of them is how
a "fault detector" becomes noise a reader learns to ignore.
"""
from __future__ import annotations

import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from guzzionboard import can_monitor
from guzzionboard.canlog import CanFrame, analyze_capture_text


def frame(t: float, can_id: int, filler: int = 0) -> CanFrame:
    return CanFrame(t, can_id, False, bytes([filler]) * 8)


def steady(can_id: int, *, hz: float, seconds: float, filler: int = 0,
           jitter: float = 0.0, start: float = 0.0) -> list[CanFrame]:
    rng = random.Random(1234)
    step = 1.0 / hz
    count = int(seconds * hz)
    return [frame(start + i * step + (rng.uniform(-jitter, jitter) if jitter else 0.0),
                  can_id, filler) for i in range(count)]


def kinds(report: dict) -> list[tuple[str, str]]:
    return [(f["kind"], f["id"]) for f in report["findings"]]


# -- the two observations it exists to make ---------------------------------

def test_a_node_that_goes_silent_is_reported_by_name():
    """The commonest real fault a log with a clock can prove."""
    frames = steady(0x100, hz=100, seconds=10)
    frames += steady(0x300, hz=20, seconds=6)          # stops at 6 s of 10

    report = can_monitor.monitor(frames)
    assert ("disappearance", "0x300") in kinds(report)
    found = next(f for f in report["findings"] if f["id"] == "0x300")
    assert found["evidence"]["silent_windows"] == 4
    assert "last 40%" in found["detail"]
    # The identifier that kept talking is not implicated.
    assert all(f["id"] != "0x100" for f in report["findings"])


def test_a_node_that_starts_flooding_is_reported_as_a_sustained_change():
    """A 10 ms heartbeat becoming 2.5 ms is a state change, not jitter."""
    frames = steady(0x200, hz=100, seconds=5)
    frames += steady(0x200, hz=400, seconds=5, start=5.0)

    report = can_monitor.monitor(frames)
    assert ("rate-change", "0x200") in kinds(report)
    found = next(f for f in report["findings"] if f["id"] == "0x200")
    assert found["evidence"]["windows_agreeing"] >= can_monitor.MIN_SUSTAINED_WINDOWS
    # The baseline is the identifier's own typical cadence, so the two states
    # are described in the right direction.
    assert found["evidence"]["baseline_hz"] == 400
    assert found["evidence"]["ratio"] < 1


def test_a_node_that_slows_down_is_reported_too():
    frames = steady(0x180, hz=50, seconds=5)
    frames += steady(0x180, hz=10, seconds=5, start=5.0)
    found = next(f for f in can_monitor.monitor(frames)["findings"]
                 if f["id"] == "0x180")
    assert found["kind"] == "rate-change"
    assert found["evidence"]["window_hz"] < found["evidence"]["baseline_hz"]


# -- and the ways a naive version cries wolf ---------------------------------

def test_healthy_traffic_produces_no_findings():
    """Real heartbeats jitter. A monitor that flags that is unusable."""
    frames = steady(0x100, hz=100, seconds=10, jitter=0.0005)
    frames += steady(0x200, hz=20, seconds=10, jitter=0.0005, filler=1)
    frames += steady(0x300, hz=10, seconds=10, jitter=0.0005, filler=2)
    report = can_monitor.monitor(frames)
    assert report["findings"] == []
    assert report["evaluated"] == 3


def test_event_driven_frames_are_declared_unevaluated_not_healthy():
    """A rider-input frame has no cadence, so silence is not a fault.

    The honest answer is "this cannot be judged", which is different from
    "this is fine" - and different again from reporting it as missing.
    """
    frames = steady(0x100, hz=100, seconds=10)
    rng = random.Random(99)
    frames += [frame(rng.uniform(0, 10), 0x400, 4) for _ in range(200)]

    report = can_monitor.monitor(frames)
    assert report["findings"] == []
    by_id = {row["id"]: row for row in report["ids"]}
    assert by_id["0x100"]["evaluated"] is True
    assert by_id["0x400"]["evaluated"] is False
    assert "aperiodic" in by_id["0x400"]["reason"]


def test_a_rare_identifier_is_not_called_missing():
    """Twelve frames across ten seconds have no cadence to disturb."""
    frames = steady(0x100, hz=100, seconds=10)
    frames += [frame(i * 0.8, 0x500, 5) for i in range(12)]

    report = can_monitor.monitor(frames)
    assert report["findings"] == []
    by_id = {row["id"]: row for row in report["ids"]}
    assert by_id["0x500"]["evaluated"] is False
    assert "cadence" in by_id["0x500"]["reason"]


def test_scattered_gaps_are_not_a_disappearance():
    """Uneven traffic that keeps returning is not a node that went quiet."""
    frames = steady(0x100, hz=100, seconds=10)
    # A second id that is present in the first and last thirds but silent in the
    # middle: a gap, not a disappearance.
    frames += steady(0x200, hz=20, seconds=3, filler=1)
    frames += steady(0x200, hz=20, seconds=3, filler=1, start=7.0)

    report = can_monitor.monitor(frames)
    assert ("disappearance", "0x200") not in kinds(report)


# -- refusing to invent a timeline ------------------------------------------

def test_a_capture_without_a_clock_says_so_instead_of_guessing():
    """Every parser substitutes 0.0 for a missing stamp; rates would be fiction."""
    frames = [CanFrame(0.0, 0x100, False, b"\x00" * 8) for _ in range(200)]
    report = can_monitor.monitor(frames)
    assert report["findings"] == []
    assert "no usable timestamps" in report["unavailable"]
    assert report["evaluated"] == 0


def test_an_empty_capture_is_reported_rather_than_crashing():
    report = can_monitor.monitor([])
    assert report["findings"] == []
    assert "no classic" in report["unavailable"]


# -- the report explains itself ---------------------------------------------

def test_the_report_states_its_own_limits():
    report = can_monitor.monitor(steady(0x100, hz=100, seconds=10))
    joined = " ".join(report["limits"])
    assert "not about a motorcycle" in joined
    assert "known-good capture" in joined
    # Nothing in the schema may suggest decoding or identification.
    assert "decode" in joined


def test_the_schema_is_stable_and_declared():
    report = can_monitor.monitor(steady(0x100, hz=100, seconds=10))
    assert report["schema"] == can_monitor.SCHEMA


# -- through the capture tool -----------------------------------------------

def test_the_capture_tool_returns_the_monitor_only_when_asked():
    lines = "\n".join(
        f"({i * 0.01:.6f}) can0 100#{'00' * 8}" for i in range(300))
    plain = analyze_capture_text(lines)
    assert "monitor" not in plain

    asked = analyze_capture_text(lines, monitor_cadence=True)
    assert asked["monitor"]["schema"] == can_monitor.SCHEMA
    assert asked["frames"] == 300


def test_a_non_boolean_cadence_setting_is_refused():
    import pytest

    from guzzionboard.canlog import CanLogError

    with pytest.raises(CanLogError, match="cadence monitoring"):
        analyze_capture_text("(0.0) can0 100#00", monitor_cadence="yes")
