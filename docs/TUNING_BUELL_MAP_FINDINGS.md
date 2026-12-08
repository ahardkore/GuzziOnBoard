# Buell map consumer trace and real-fixture observations

**Current correction:** the schema-1 repeated/mixed-axis classification in
sections 4–5 is superseded by the [axis-resolution findings](TUNING_BUELL_AXIS_RESOLUTION.md).
All 16 selected maps now support lossless display normalization, with repeated
BUE2D bins retained. Interpolation/active-bin authority remains unresolved.

2026-12-07. Continued the definition investigation through the pinned EcmSpy
consumers and four hash-verified cached image artifacts. No vendor code, installer,
ECU transport or physical controller was executed. A separate offline reference
interprets bytes and synthetic fixtures; it does not mutate images or expose a
programming adapter.

## 1. B3R3D `elements=1`: effect resolved for one primary consumer

The [prior comparison](TUNING_BUELL_DEFINITION_FINDINGS.md) found four primary
B3R3D map declarations with `elements=1`, despite dimensions/storage describing
180/320 cells. This pass traces `Map.Populate3DByteMap(DataSet, byte[])`, token
`0x06000092`, RVA `0x3bd0`, in the SHA-pinned installer `Eeprom.dll`.

The method **recomputes the map cell count**, rather than reading the map-level
`elements` field:

| IL offset | Observation |
| --- | --- |
| `0x0550–0x0564` | Reads map `cols` into `_columns` |
| `0x056e–0x0582` | Reads map `rows` into `_rows` |
| `0x0589–0x0595` | Multiplies `_rows * _columns`, stores `_elements` |
| `0x059f–0x05b3` | Reads map `skip` into `_skip` |
| `0x0754–0x075a` | Copies `_columns` bytes from the current image row |
| `0x07ef–0x07fe` | Advances the image position by `_columns + _skip` |
| `0x0803–0x080a` | Loops using `_rows` |

It does read `elements` for the **axis** declarations earlier; those are separate
records, not the contradictory map-level field. Thus the four contradictory map
counts do not by themselves shrink this consumer to a one-cell map. This closes
the specific consumer-choice question for token `0x06000092`. It does not repair
the source declaration, prove every other consumer ignores it, establish runtime
GUI reachability for a given variant, or validate a calibration.

Both `Populate3DByteMap` overloads, their full IL, method-body hashes and exception
regions are now retained in
[evidence.json](../experiments/tuning-installers/evidence.json). Artifact regression
tests pin the count computation, padding advance and axis logic.

## 2. Byte/word axis decoding and display orientation

The primary method uses unsigned `ldelem.u1` loads. For two-byte X-axis elements,
it combines the first byte with the next byte multiplied by 256
(`0x03bb–0x03e2`): unsigned little-endian assembly. This is a concrete examined
consumer, not a deduction from an XDF flag alone.

Its orientation choices use endpoint comparisons:

- If first X > last X, reverse X and set `_reverseX`; reverse each copied row's
  cells correspondingly (`0x0472–0x048f`, `0x075f–0x079d`).
- If first Y < last Y, reverse Y and set `_reverseY`; place each raw row at the
  reversed row index (`0x0250–0x026d`, `0x0669–0x06af`).

These yield display X ascending/Y descending for strictly monotonic inputs.
They are **not a check of every adjacent pair**; endpoint comparison alone cannot
establish strict monotonicity, usable interpolation or active-bin semantics.
The reference below deliberately declines normalization when order is ambiguous.
No assertion is made that vendor endpoint logic itself rejects those cases.

## 3. Separate MapFile overload uses the wrong dimension for the X endpoint

`Map.Populate3DByteMap(MapFile, bool)`, token `0x06000094`, RVA `0x48a4`, allocates
`_xAxis` with `_columns` entries at `0x00f2–0x00fc`. But the X endpoint comparison
loads `_xAxis[_rows - 1]` at `0x0259–0x0266`, rather than the last column.

This is a static dimension/index mismatch in a **different input path** from the
DataSet/image decoder above. Model-only counterexamples in the tests:

- One row, three descending X bins: compares the first X to itself and does not
  detect descending order, although comparison with the last column would.
- Four rows, three X bins: rows minus one is outside the X array bounds.

These tests are index/logic simulations, not execution of the vendor overload.
The exact token and field access are artifact-tested. Caller/UI reachability,
actual exceptions and downstream save behavior have not been runtime-reproduced;
no vendor patch or blanket failure claim is made.

## 4. Read-only observations on cached images

[`buell_map_check.py`](../experiments/tuning-installers/buell_map_check.py) reuses:

- `read_artifact` for SHA-256, size and Git blob verification;
- the installer XML/geometry owner and existing image-extent checker;
- the narrow XDF profile parser and declaration comparator from the previous pass.

Explicit image/XDF selection must refer to the **same source database**. In
particular BUE2D and B3R2D both select `BUE2D.xml`; equal image length alone is
not accepted as alias authority. Selected XML and XDF hashes, artifact repository/
commit/path/digest, missing-extra-region facts and any declaration conflicts are
retained in the [saved observations](../experiments/tuning-installers/buell-map-evidence.json).
There are no declaration conflicts for these selected inputs; B3R3D is not among
the available real images examined here.

The reference decodes unsigned byte/word axes, selected affine equations, row
strides and map cells without treating padding as data. Results are immutable
in-memory tuples. Its explicit display policy is X ascending/Y descending only
for strictly monotonic axes (or singleton axes). Cells and their original file
offsets move together. It never sorts axes independently of cells, removes zero
bins, interpolates, edits or writes an image.

### Completed coverage

| Cached artifact | Maps | X axes under selected definition | Y axes | Reference normalization |
| --- | ---: | --- | --- | --- |
| EcmDroid BUEIB.eeprom, 1,206 bytes | 4 | Strictly decreasing | Strictly increasing | Available |
| EcmDroid BUE2D.eeprom, 3,796 bytes | 4 | Non-strict or mixed | Strictly increasing | Unavailable |
| XBTune owner BUEIB_xbtune.xpr, 1,210 bytes | 4 | Strictly decreasing | Strictly increasing | Available |
| XBTune owner BUEIB_20261014-162837.xpr, 1,210 bytes | 4 | Strictly decreasing | Strictly increasing | Available |

The 1,206-byte fixture's absent extra region remains absent; none of these maps
needs it. Each selected BUEIB front/rear fuel map has 12 padding bytes (one per
row). The identical owner image pair produces identical map summaries, as expected;
that is not two independently witnessed acquisitions or a new independent source.

For the selected BUE2D definition, spark RPM axes have 14 entries including four
zeros (three equal adjacent pairs); fuel RPM axes have 20 entries including three
zeros (two equal adjacent pairs). These are observed decoded bytes under a
source-selected interpretation. They could involve inactive bins, variant-specific
counts or a definition/fixture mismatch; this pass does not decide which. In
particular, it neither calls the image corrupt nor silently trims zero bins to
make it pass. **Four of the 16 map observations therefore retain raw-order facts
but have no normalized result.** This is an evidence finding, not a test failure.

Saved output includes counts, ranges, ordering diagnostics and deterministic
hashes of decoded sequences/padding. It omits raw map/axis arrays and file-offset
matrices, avoiding republication of raw owner calibration content. Sequence
hashes use compact ASCII JSON encoding; padding hashes use the actual padding
bytes. Neither is an ECU integrity checksum.

## 5. Simulation coverage and remaining gaps

Synthetic byte-address tests exercise little-endian word axes, quarter-degree
spark conversion, padded fuel rows, both orientation reversals, no-reversal
behavior, duplicate/mixed axes, extent errors and unsupported storage flags.
Every normalized synthetic cell is checked against its retained original image
offset. Changing a padding sentinel changes padding evidence but not decoded
cells. MapFile indexing counterexamples remain explicitly model-only.

Closed at the stated evidence level:

1. Which count the primary DataSet byte-map consumer uses: rows times columns.
2. Whether that consumer accounts for row padding: columns plus skip.
3. Its unsigned little-endian word-axis assembly and endpoint reversal rules.
4. Reproducible selected-image map observations and a refusal to guess through
   the four ambiguous BUE2D map orientations.

Still open: full-version map applicability, inactive-bin semantics, physical
limits/units validation, all other consumer paths, vendor corrections, controller
integrity algorithms, recovery and qualified calibration testing. Observation
under a research definition does not authenticate identity or establish editability.
The output keeps `identity_authenticated`, `calibration_integrity_verified` and
`programming_authorized` false; existing capability gates remain unchanged.

## Reproduce and validation

```sh
PYTHONPATH=_reference/tuning/python python3 experiments/tuning-installers/buell_map_check.py \
  _reference/tuning/gob-snapshot/GuzziOnBoard-250a7e7ae45c628d358191cd272e2bfa76615edc/guzzionboard/xdfs/buell \
  --cache _reference/tuning/buell-search/downloads \
  --check experiments/tuning-installers/buell-map-evidence.json
PYTHONPATH=_reference/tuning/python python3 -m unittest discover -s experiments/tuning-installers -q
```

**125 tests pass**: three additional artifact regressions and eleven new map
observation/reference tests, including actual CLI checking and alias authority.
All nine saved evidence outputs match regeneration; compilation, local report
links and whitespace checks pass. The known dnfile warning remains visible.
The native/vendor-runtime and physical scope remain unverified.

Warm-input fresh-wrapper map check (`wait4`): wall **0.560 s**, CPU **0.559 s**,
peak child RSS **59,012 KiB**. No equivalent-work baseline or cold run; token
costs and memory beyond the non-spawning child are unmeasured. No performance
improvement is claimed.

## Database follow-up

The [pinned SQLite comparison](TUNING_BUELL_DATABASE_FINDINGS.md) now confirms
that BUE2D's database declarations also use 14/20 RPM bins. No active-count
reduction was recovered; the four ambiguous map observations remain unchanged.
The database also supplies 180/320 map counts for BUE3D/B3R3D, corroborating the
primary decoder's computation rather than the conflicting XML count of 1. These
are related declaration lineages, not independent physical validation.
