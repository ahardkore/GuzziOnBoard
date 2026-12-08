# BUE2D display-order blocker resolved without guessing active bins

2026-12-07. This corrects a conservative but brittle classification introduced in
the earlier [map findings](TUNING_BUELL_MAP_FINDINGS.md) and retained in the
[database follow-up](TUNING_BUELL_DATABASE_FINDINGS.md). Those reports describe the
schema-1 result. The current map evidence is **schema 2**.

## Root cause: display reversal and interpolation were conflated

The offline map reference classified every axis that was not strictly monotonic
as `non_strict_or_mixed`. It then refused normalization for that entire class.
This conflated two different facts:

1. A monotonic axis with repeated knots can be reversed losslessly along with
   its cells and original file offsets. No active-bin interpretation is needed.
2. Repeated knots do not satisfy a strictly ordered interpolation-grid
   precondition. An interpolation/active-bin policy still needs authority.

The selected cached BUE2D RPM axes are **nonincreasing**, not genuinely mixed-order.
The four spark zeros and three fuel zeros are repeats at the tail of otherwise
nonincreasing axes. Thus the old refusal did not establish an actual display
ambiguity. Searching indefinitely for active-bin counts was unnecessary to solve
that narrower display problem. The pinned database's unchanged 14/20 counts remain
valid observations; they still do not authorize trimming.

## Structural fix at the producing boundary

[`buell_map_check.py`](../experiments/tuning-installers/buell_map_check.py) now
classifies axes as singleton, constant, strictly increasing/decreasing,
nondecreasing/nonincreasing with repeats, or genuinely mixed-order. The old
combined value and old `ambiguous_axis_maps` total have been removed rather than
retained as ambiguous compatibility aliases.

Display normalization:

- X becomes nondecreasing; Y becomes nonincreasing.
- A directional axis is reversed only when needed; constant/singleton axes retain
  their original index order.
- Cells and original byte offsets undergo the same complete row/column reversal.
- Repeated bins are retained. No sorting, deletion, averaging, deduplication,
  interpolation, inferred active count or image mutation occurs.
- Genuinely mixed-order axes still reject normalization and retain raw facts.

The summary separately reports `strict_axis_interpolation_precondition` and
always-false `interpolation_authorized`. Even a strict axis satisfies only a
geometric precondition, not proof of physical applicability, a particular
interpolation algorithm or permission to tune. Available normalized results are
explicitly scoped `lossless_display_only`.

## Verified real-input result

The [regenerated map evidence](../experiments/tuning-installers/buell-map-evidence.json)
still covers four hash-verified input artifacts and 16 maps:

| Result | Schema 2 |
| --- | ---: |
| Maps with a lossless reference display normalization | 16 |
| Maps containing repeated axis coordinates | 4, all selected BUE2D maps |
| Genuinely mixed-order maps | 0 |
| BUE2D spark columns retained | 14 |
| BUE2D fuel columns retained | 20 |
| Interpolation or programming authorization | False |

The previously strict BUEIB cases retain the same reversal policy. The BUE2D
cases now reverse the complete nonincreasing X axis, including all zero entries,
and reverse the increasing Y axis with their corresponding data. This is a
permutation of observed cells/coordinates, not a reconstruction of unavailable
measurements or an assertion that every bin is physically active.

Tests independently check every normalized cell in all 16 maps against its
original cached-image byte address and selected quarter-degree/raw conversion.
The offset set and cell count remain unchanged. Raw owner map/axis arrays are
still omitted from the CLI/report; only summary facts and sequence digests are
persisted. The artifacts remain source-attributed rather than independently
witnessed physical acquisitions.

## Simulation and regression scope

Four net new test methods bring the full suite to **139 passing tests**. Updated
existing tests distinguish repeats from genuinely mixed order instead of pinning
the old conflation. Coverage includes:

- Repeated X and Y axes: reversal moves every cell/offset together without trimming.
- All 120 nonempty X sequences of lengths one through four over values 0, 1, 2,
  combined with a repeated Y axis: mixed-order cases reject; monotonic cases
  preserve a bijection over original addresses and normalize idempotently.
- Constant and singleton axes retain identity; empty axes reject.
- Genuinely mixed X or Y axes reject; display availability does not enable
  interpolation, image integrity, authentic identity or programming flags.
- All 16 actual artifact map observations preserve byte-address associations.

These are synthetic logic checks plus offline-byte comparisons, not execution of
EcmSpy, a controller emulator or physical validation. The vendor methods and
upstream application remain unpatched.

## Gap disposition

**Resolved:** the reference's BUE2D lossless display normalization blocker and
its conflation of repeated knots with mixed order. All four previously refused
maps now have a reversible display representation without inventing data.

**Still unresolved:** physical active-bin semantics, exact full-version map
applicability, calibration checksum/signature algorithms, complete firmware,
vendor-runtime defects and physical recovery/calibration quality. These are not
prerequisites for a lossless offline permutation, but they remain prerequisites
where applicable for editing/programming readiness. Simulating a controller
cannot recover an undocumented algorithm or authenticate an absent acquisition.
No new evidence supports closing those gates, so they remain closed rather than
being hidden behind a display success.

## Reproduce and cost

```sh
.venv/tuning-installers/bin/python experiments/tuning-installers/buell_map_check.py \
  _reference/tuning/gob-snapshot/GuzziOnBoard-250a7e7ae45c628d358191cd272e2bfa76615edc/guzzionboard/xdfs/buell \
  --cache _reference/tuning/buell-search/downloads \
  --check experiments/tuning-installers/buell-map-evidence.json
.venv/tuning-installers/bin/python -m unittest discover -s experiments/tuning-installers -q
```

All ten saved evidence checks match regeneration; Python compilation, local
report links and whitespace checks pass. The known dnfile warning remains
visible. No new external input was needed for the fix. An exploratory static
trace of `Map.SearchIndex` did not recover an active-bin count; it is not being
presented as full runtime or interpolation verification.

Warm-input fresh-wrapper completed map check: wall **0.510 s**, CPU **0.509 s**,
peak child RSS **59,076 KiB** (`wait4`). The previous schema-1 workflow performed
less output normalization, so it is not an equivalent-work speed baseline.
Cold runs, token costs and memory beyond the non-spawning child are unmeasured;
no performance improvement is claimed.
