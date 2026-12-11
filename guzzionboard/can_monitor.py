"""Which identifiers are *supposed* to be there, and which stopped or flooded?

The capture analyzer next door answers "who is talking diagnostics on this bus".
This module answers a question that needs no protocol knowledge at all: on a bus
that is supposed to be periodic, does every identifier still appear at the
cadence it established, and did any of them go quiet or start shouting?

That question is worth asking because it is the only kind of CAN question this
project can answer *honestly* without a signal definition. Counting arrivals
needs no claim about what a payload means, so nothing here can be mistaken for a
decoder or for vehicle identification.

Two observations are produced, and both are deliberately conservative:

* **rate change** - an identifier whose observed cadence drifts far from the
  cadence it held for most of the capture. A steady 10 ms heartbeat that becomes
  100 ms is a node in trouble; one that arrives forty times faster is either a
  flood or a source of duplicate frames.
* **disappearance** - an identifier that stops being seen well before the
  capture ends, after having been established as periodic. A node that drops off
  the bus mid-session is the commonest real fault this can see, and it is also
  the one a log with a clock and no protocol knowledge can prove.

What it refuses to do:

* guess. An identifier seen fewer than ``MIN_FRAMES`` times has no cadence to
  disturb, and is reported as unevaluated rather than as healthy or missing.
* treat one burst as a fault. Only a *sustained* change across a whole window
  counts, and a threshold is set relative to the identifier's own baseline, so a
  slow bus and a fast one are judged by the same rule.
* call a missing identifier a fault. It is an observation about the log. A
  sensor that is genuinely not fitted, a log that starts after a node booted, and
  a real fault all look identical from one capture.
* use a clock it does not have. A capture whose timestamps are all zero cannot
  support any of this, and says so instead of inventing a timeline.
"""
from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from .canlog import CanFrame

SCHEMA = "guzzionboard.can-monitor/v1"

#: An identifier needs this many frames before it has a cadence worth judging.
#: Below it, a "gap" is just the low sample rate talking.
MIN_FRAMES = 8

#: The capture is cut into this many equal windows. The cadence an identifier is
#: compared against is its median across windows that contain it.
WINDOWS = 10

#: A window must contain at least this many frames of an identifier before its
#: rate in that window is trusted to represent the identifier.
MIN_WINDOW_FRAMES = 3

#: How far a window's rate may drift from the baseline before it is reported.
#: Chosen wide: this is a "something is clearly wrong" check, not a jitter meter.
RATE_TOLERANCE = 0.5          # slower or faster by more than half

#: A window with no frames at all, after the identifier was established, is a
#: disappearance - but only if the quiet lasts at least this share of the tail.
MIN_SILENCE_SHARE = 0.15

#: An identifier must be present in at least this many windows to have a
#: baseline at all.
MIN_WINDOWS_PRESENT = 3

#: The most of these a capture may contain without the windowing being suspect
#: (a truly aperiodic id - user input, event frames - is legitimately uneven).
APERIODIC_SPREAD = 3.0

#: The interquartile ratio of the gaps between arrivals, above which an
#: identifier is not periodic. A steady heartbeat scores near 1.0; event frames
#: arriving at random times score several times that, and must not be judged by
#: a cadence rule they never followed. This is measured on gaps rather than on
#: window counts because window counts make uniform-random traffic look regular.
APERIODIC_GAP_RATIO = 1.6

#: A rate change has to hold for this many consecutive windows before it is
#: called sustained. One window either side is noise; two in a row is a state
#: change, and this is what separates a flooding node from an uneven source.
MIN_SUSTAINED_WINDOWS = 2


@dataclass(frozen=True)
class Finding:
    """One observation about one identifier, with the numbers behind it."""

    kind: str                 # "rate-change" | "disappearance"
    can_id: int
    detail: str
    evidence: dict

    def as_dict(self) -> dict:
        return {
            "kind": self.kind,
            "id": f"0x{self.can_id:X}",
            "detail": self.detail,
            "evidence": self.evidence,
        }


@dataclass(frozen=True)
class IdSummary:
    can_id: int
    frames: int
    first_s: float
    last_s: float
    baseline_hz: float | None
    evaluated: bool
    reason: str = ""

    def as_dict(self) -> dict:
        return {
            "id": f"0x{self.can_id:X}",
            "frames": self.frames,
            "first_s": round(self.first_s, 6),
            "last_s": round(self.last_s, 6),
            "baseline_hz": (round(self.baseline_hz, 3)
                            if self.baseline_hz else None),
            "evaluated": self.evaluated,
            "reason": self.reason,
        }


def _median(values: Sequence[float]) -> float:
    ordered = sorted(values)
    n = len(ordered)
    if n % 2:
        return ordered[n // 2]
    return (ordered[n // 2 - 1] + ordered[n // 2]) / 2.0


def _longest_runs(direction: dict[int, int], windows: int) -> list[tuple[int, int, int]]:
    """Every maximal run of the same non-zero direction, as ``(start, length, sign)``."""
    runs: list[tuple[int, int, int]] = []
    index = 0
    while index < windows:
        sign = direction.get(index, 0)
        if not sign:
            index += 1
            continue
        start = index
        while index < windows and direction.get(index, 0) == sign:
            index += 1
        runs.append((start, index - start, sign))
    return runs


def _has_clock(frames: Sequence[CanFrame]) -> bool:
    """Whether the capture carries usable timestamps at all.

    A parser that cannot read a clock substitutes ``0.0``, so a log where every
    stamp is identical has no timeline and every rate below would be a fiction.
    """
    stamps = [frame.timestamp for frame in frames]
    return len(set(stamps)) > 1


def monitor(frames: Iterable[CanFrame]) -> dict:
    """Report cadence changes and disappearances across one capture.

    Returns a dict with the schema, the evaluated identifiers, the findings, and
    the reasons a reader should not over-read it.
    """
    frames = [frame for frame in frames if 1 <= len(frame.data) <= 8]
    if not frames:
        return _empty("the capture has no classic (1-8 byte) frames")
    if not _has_clock(frames):
        return _empty(
            "the capture has no usable timestamps: every frame carries the same "
            "clock, so cadence and disappearance cannot be measured - export with "
            "timestamps (candump -tz, SavvyCAN native CSV) and try again"
        )

    start = min(frame.timestamp for frame in frames)
    end = max(frame.timestamp for frame in frames)
    span = end - start
    if span <= 0:
        return _empty("the capture's timestamps do not span an interval")

    by_id: dict[int, list[CanFrame]] = {}
    for frame in frames:
        by_id.setdefault(frame.id, []).append(frame)

    window_s = span / WINDOWS
    summaries: list[IdSummary] = []
    findings: list[Finding] = []

    for can_id in sorted(by_id):
        group = sorted(by_id[can_id], key=lambda f: f.timestamp)
        first, last = group[0].timestamp, group[-1].timestamp
        if len(group) < MIN_FRAMES:
            summaries.append(IdSummary(
                can_id, len(group), first, last, None, False,
                f"only {len(group)} frame(s): fewer than the {MIN_FRAMES} needed "
                "to establish a cadence"))
            continue

        # Frame count per window, indexed by window number.
        counts = [0] * WINDOWS
        for frame in group:
            index = int((frame.timestamp - start) / window_s)
            counts[min(max(index, 0), WINDOWS - 1)] += 1

        present = [i for i, count in enumerate(counts) if count >= MIN_WINDOW_FRAMES]
        if len(present) < MIN_WINDOWS_PRESENT:
            summaries.append(IdSummary(
                can_id, len(group), first, last, None, False,
                f"arrives in {len(present)} window(s) with at least "
                f"{MIN_WINDOW_FRAMES} frames - too irregular or too rare to have "
                "a cadence"))
            continue

        # Rates are per second *within the window they were seen in*, so a
        # heartbeat and a burst are never averaged into a meaningless mean.
        rates = {i: counts[i] / window_s for i in present}
        # The baseline is the identifier's *typical* cadence: the median gap
        # between consecutive arrivals. Window counts are the wrong anchor when
        # half the capture is the anomaly - a flood would drag their mean up and
        # then be reported as "slower than baseline" for the healthy half.
        gaps = sorted(gap for gap in
                      (b.timestamp - a.timestamp for a, b in zip(group, group[1:]))
                      if gap > 0)
        typical_gap = _median(gaps) if gaps else 0.0
        median_rate = (1.0 / typical_gap) if typical_gap > 0 else 0.0

        # A cadence rule only applies to something that had a cadence.
        if gaps and typical_gap > 0:
            q25 = gaps[len(gaps) // 4]
            q75 = gaps[(3 * len(gaps)) // 4]
            gap_ratio = (q75 / q25) if q25 > 0 else float("inf")
            if gap_ratio > APERIODIC_GAP_RATIO:
                summaries.append(IdSummary(
                    can_id, len(group), first, last, median_rate, False,
                    f"arrival gaps vary {gap_ratio:.1f}x between the 25th and "
                    "75th percentile - event-driven or otherwise aperiodic, so a "
                    "cadence change cannot be told from its normal behaviour"))
                continue
        summaries.append(IdSummary(
            can_id, len(group), first, last, median_rate, True))

        if len(present) < WINDOWS:
            # The identifier is missing from some windows entirely. Whether that
            # is a fault depends on whether the quiet is a *tail* - a node that
            # went silent - or scattered gaps, which is just an uneven source.
            last_present = max(present)
            silent_tail = (WINDOWS - 1) - last_present
            tail_share = silent_tail / WINDOWS
            if silent_tail and tail_share >= MIN_SILENCE_SHARE:
                findings.append(Finding(
                    "disappearance", can_id,
                    f"established at about {median_rate:.2f} Hz, then absent for "
                    f"the last {tail_share:.0%} of the capture",
                    {
                        "baseline_hz": round(median_rate, 3),
                        "last_seen_s": round(last - start, 6),
                        "capture_s": round(span, 6),
                        "silent_windows": silent_tail,
                        "windows": WINDOWS,
                    }))
                continue

        # Classify every present window against the identifier's own baseline.
        # A sustained change is a *run* of agreeing windows; scattered outliers
        # are an uneven source, and the difference matters.
        direction = {}
        for i in present:
            ratio = rates[i] / median_rate if median_rate else 0.0
            if ratio > 1 + RATE_TOLERANCE:
                direction[i] = 1
            elif ratio < 1 - RATE_TOLERANCE:
                direction[i] = -1

        runs = _longest_runs(direction, WINDOWS)
        sustained = [(start_i, length, sign) for start_i, length, sign in runs
                     if length >= MIN_SUSTAINED_WINDOWS]

        if sustained:
            start_i, length, sign = max(sustained, key=lambda item: item[1])
            indices = [i for i in present
                       if start_i <= i < start_i + length and direction.get(i) == sign]
            value = _median([rates[i] for i in indices])
            word = "faster" if sign > 0 else "slower"
            # A drift can last most of the capture, in which case "baseline" is
            # a fair description of the *other* state and the honest thing to
            # say is that the identifier changed, not which half was right.
            held = "the rest of the capture" if length >= WINDOWS // 2 else "baseline"
            findings.append(Finding(
                "rate-change", can_id,
                f"{value:.2f} Hz for {length} consecutive windows "
                f"(from {start_i + 1} of {WINDOWS}), "
                f"{abs(value / median_rate - 1):.0%} {word} than the "
                f"{median_rate:.2f} Hz it held for {held}",
                {
                    "baseline_hz": round(median_rate, 3),
                    "window_hz": round(value, 3),
                    "first_window": start_i + 1,
                    "windows_agreeing": length,
                    "windows": WINDOWS,
                    "ratio": round(value / median_rate, 3),
                }))
            continue

        # No sustained change was found. If the spread is still wide, this
        # identifier simply is not periodic and cannot be judged at all.
        fastest, slowest = max(rates.values()), min(rates.values())
        spread = fastest / slowest if slowest else float("inf")
        if spread > APERIODIC_SPREAD or median_rate <= 0:
            summaries[-1] = IdSummary(
                can_id, len(group), first, last,
                median_rate, False,
                f"cadence varies by {spread:.1f}x between windows without any "
                "sustained shift - this identifier is not periodic, so a rate "
                "change cannot be told from its normal behaviour")

    return {
        "schema": SCHEMA,
        "frames": len(frames),
        "span_seconds": round(span, 3),
        "windows": WINDOWS,
        "min_frames": MIN_FRAMES,
        "ids": [summary.as_dict() for summary in summaries],
        "evaluated": sum(1 for s in summaries if s.evaluated),
        "findings": [finding.as_dict() for finding in findings],
        "limits": _LIMITS,
    }


def _empty(reason: str) -> dict:
    return {
        "schema": SCHEMA,
        "frames": 0,
        "span_seconds": None,
        "windows": WINDOWS,
        "min_frames": MIN_FRAMES,
        "ids": [],
        "evaluated": 0,
        "findings": [],
        "unavailable": reason,
        "limits": _LIMITS,
    }


_LIMITS = [
    "This is a statement about a log, not about a motorcycle: a silent "
    "identifier may be a sensor that is not fitted, a node that booted before "
    "the capture began, or a real failure - one capture cannot tell them apart.",
    "Cadence is compared with each identifier's own baseline inside the same "
    "capture, so a fault present from the first frame looks like normal "
    "behaviour. Compare against a known-good capture of the same bike instead.",
    "Only identifiers with a periodic presence are judged. Event-driven and "
    "user-input frames are reported as unevaluated rather than as faults.",
    "Nothing here decodes a payload, identifies a vehicle, or authorises "
    "transmission. A rate change says a counter moved, not what it means.",
]
