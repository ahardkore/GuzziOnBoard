# Buell offline tuning compatibility

## Delivered

An executable, read-only compatibility assessor now joins the existing image,
layout, definition and map owners into one workflow:

- [buell_compatibility.py](../experiments/tuning-installers/buell_compatibility.py)
- [Four pinned-image assessments](../experiments/tuning-installers/buell-compatibility-evidence.json)
- [Regression and CLI tests](../experiments/tuning-installers/test_buell_compatibility.py)

This is isolated research tooling, not an integrated REA tuning provider, an
upstream application patch, a tune recommendation or permission to program.
Physical validation is excluded. No serial/network transport, image exporter,
checksum repair, ECU writes or vendor execution is included.

## What compatibility means here

The caller explicitly selects an image, expected version string, research XDF,
XDF selector, and normal/extended extent. The CLI extracts the current local
installer declarations through the existing checksum-verified extraction owner.
It never selects identity from a filename or treats equal lengths as fitment.
The expected version remains a **caller assertion**, not an observed/authenticated
ECU identity. Unsupported/missing/malformed inputs reject without a fallback.

The assessment separates:

| Fact | Interpretation |
|---|---|
| Exact normal/extended extent | Complete bytes for the selected file extent, not independent acquisition |
| XDF/source declaration agreement | Storage/shape/stride/affine consistency, not physical map semantics |
| Lossless display available | Axes and cells can be displayed under the existing reversal policy |
| Distinct axis knots | Structural interpolation precondition only, not interpolation authorization |
| Complete EEPROM extent | Declared page-zero bytes present, not full processor firmware |
| Build/programming authorization | Always false while external requirements remain unresolved |

Definition aliases require the same installer database, not matching sizes. This
permits the explicit BUE2D → B3R2D research alias using the existing owner.
The assessor reuses the narrow XDF parser and declaration comparator; no generic
math evaluator or second definition registry was introduced.

`buell_map_check.observe_parsed` now owns decoding of already-parsed facts.
Existing `observe(image, xdf_bytes, normal_size)` delegates to it. The assessor
can compare and decode a single parse, without independently reinterpreting XDF
syntax or maintaining duplicate axis/stride logic. Report dictionaries do not
alias the caller's installer metadata.

## Optional candidate-edit comparison

`--candidate` accepts another image of exactly the same extent and reports:

- Total changed bytes and candidate digest.
- Changed cells per selected primary map.
- Changed axis bytes and row-padding bytes per map.
- Changed bytes outside all selected map storage roles.

Cell offsets come from the existing decoded map owner; axis/storage facts come
from the parsed definition. Shared/overlapping roles count independently.
There is no hard-coded family-wide “safe range.” The comparison preserves
padding as a distinct role rather than interpreting it as editable cells.
It emits no original/new cell arrays and writes no modified image.
Schema 2 also decodes the candidate separately using the same parsed definition
and reports its own structural display result; see the distinction below.

The diff remains a **byte-role diff**. A separate `candidate_review` now checks
candidate axis ordering and display normalization, including duplicated knots.
It does not verify calibration semantics, engine behavior, integrity or safe
limits. `candidate_semantics_verified` and `edit_approved` remain false, even for
a zero-difference candidate. A definition conflict leaves candidate differences
unclassified and candidate display blocked rather than guessing roles.

### Schema 2: keep original and candidate outcomes separate

The top-level `assessment_target` is explicitly `original_image`. Top-level
`status`, `maps`, `lossless_display_available` and `distinct_axis_knots` describe
that original only. The optional `candidate_review` contains its own candidate
digest, map summaries, display availability, distinct-knot precondition and
review flags. It is null when no candidate was supplied—not equivalent to an
unchanged candidate, which is still assessed.

Examples of outcomes covered by the actual CLI and unit tests:

| Original | Candidate | Outcome |
|---|---|---|
| Displayable | Mixed-order axis | Original remains available; candidate display blocked |
| Mixed-order axis | Displayable, repeated knots | Original blocked; candidate display available, non-distinct-knot warning |
| Displayable | Unchanged | Independent candidate result; zero changed bytes, no approval |
| Declaration conflict | Any same-extent candidate | Candidate classification unavailable and display blocked |

Review flags distinguish `candidate_mixed_axis_order`,
`candidate_non_distinct_axis_knots`, `axis_bytes_changed`, `row_padding_changed`
and `outside_selected_maps_changed`. Flags are review facts, not tune advice.
All candidate edit/build/programming authorization fields stay false.

Both images use the same `decode_maps` error/ownership boundary and existing
map decoder, plus the same summary producer; XDF is still parsed once. Original
and candidate reports do not share mutable map-summary/digest dictionaries.
The map join now requires a complete, ordered, unambiguous title match: empty,
partial, reordered, extra or duplicate owners reject instead of truncating zip.
An explicitly unavailable classification (None) is not an empty successful join.

## Results on pinned historical images

| Input | Bytes | Primary-map display | Important qualification |
|---|---:|---|---|
| EcmDroid BUEIB.eeprom | 1,206 | Available | Four declared page-zero bytes missing; not an extended snapshot |
| EcmDroid BUE2D.eeprom | 3,796 | Available | Duplicate RPM knots retained; distinct-knot precondition false |
| XBTune owner BUEIB_xbtune.xpr | 1,210 | Available | Historical source claim, not fresh/independent acquisition |
| XBTune owner BUEIB_20261014-162837.xpr | 1,210 | Available | Equal owner bytes do not authenticate identity |

The schema-2 saved assessments also include explicitly synthetic one-map-byte
candidates applied to each historical input. Those candidates remain displayable
but unapproved; none are presented as accepted ECU images.

All four assessments retain the missing integrity, exact applicability, firmware,
recovery and calibration-quality blockers. The two owner files remain historical,
equal artifacts; no raw owner calibration bytes are added to the repository.
`BUEIB REPLAY` / `BUE2D REPLAY` are explicit test labels, not captured identifiers.

Synthetic coverage includes all **13 research definitions**. B3R3D retains four
`elements` conflicts and blocks preview in this conservative declaration-agreement
workflow. This does not retract the prior static finding that a selected vendor
consumer recomputes rows × columns. It simply does not silently repair the source
declaration or treat that consumer trace as universal applicability authority.
A genuinely mixed axis blocks lossless display; raw map summaries and the reason
remain visible. Weakly monotonic repeated knots still permit lossless display.

## Run

From the repository root with the existing analysis dependencies/reference inputs:

```sh
.venv/tuning-installers/bin/python experiments/tuning-installers/buell_compatibility.py \
  _reference/tuning/buell-search/downloads/ecmdroid/ecmdroid/app/src/androidTest/resources/BUE2D.eeprom \
  _reference/tuning/gob-snapshot/GuzziOnBoard-250a7e7ae45c628d358191cd272e2bfa76615edc/guzzionboard/xdfs/buell/B3R2D_source_research.xdf \
  --expected-version 'BUE2D REPLAY' --xdf-selector B3R2D --extent extended
```

For a local candidate, append `--candidate /path/to/candidate.bin`. For a normal
BUEIB image, explicitly choose `--extent normal`; it is not silently padded.

JSON goes to stdout. Exit 1 plus `status: rejected` identifies expected input/I/O
rejections. Exit 0 means a compatibility **assessment was produced**; inspect
`status`, conflicts, blockers and authorization fields. It never means an image
was approved for building or programming. No authority-override flags exist.
Resource caps and complete-read behavior come from the existing owners.
This is for known local research files, not a hostile upload service or sandbox.

## Checks

All **220 tests pass**, including **17 compatibility tests** (five additional
methods in this candidate-review increment):

- Actual four pinned image/XDF/source assessments match saved evidence.
- All 13 research definitions, including blocked B3R3D conflicts.
- Explicit alias restrictions, wrong extent/version, unsupported/malformed XML.
- Mixed axes versus duplicate knots; normal-only preview versus complete extent.
- Candidate cell/axis/padding/outside-byte roles, unchanged versus absent candidates,
  exact extent rejection, separate original/candidate display outcomes and mutable
  result isolation; no edit/build/programming authority.
- Partial/reordered/extra/duplicate map-owner joins reject; definition conflicts
  explicitly remain unclassified rather than becoming incomplete successful joins.
- Actual CLI normal/extended and candidate paths, failure exit codes, unchanged
  caller files and absence of generated images.
- Result mutation does not affect later results or caller inventory.

The complete suite includes existing source, archive, readback, repository and
simulated-transport checks. Known dnfile warning remains visible. Python
compilation, saved evidence comparison, local links and `git diff --check` pass.
Candidate review adds one required map decode per candidate, reusing the single
XDF parse; original-only calls do not decode an absent candidate. No equivalent-
work performance/token baseline or efficiency improvement is claimed.

Missing ignored inputs and dependencies were restored for these checks: 105
manifest entries verified for size/SHA-256/Git blob identity, plus the pinned
GuzziOnBoard source tree and ELM reference. No capability gate was changed.

## Still not implemented

A tuning build, controller checksum repair and physical programming remain blocked
by absent exact applicability, integrity and recovery contracts. A candidate
byte-role diff is not a safe tune or a completed calibration review. See the
[repository gap findings](TUNING_BUELL_REPOSITORY_GAPS.md) for the concrete
external implementation hazards that this assessment does not silently patch.
