# Buell runtime captures: framing, scaling and image-extent validation

2026-12-07. Read-only offline analysis of public artifacts and the repository's
EcmSpy installer. No vendor executable, fetched repository code, HTML/JavaScript,
Android/iOS application, or ECU operation was run. New Python analyzers were
written locally. No upstream runtime, vendor binary or readiness gate was changed.

This pass replaces format assumptions with byte-level checks and exposes fixture
incompatibilities without masking them. It does not claim all Buell gaps closed.

## Provenance

- [Search catalog](../experiments/tuning-installers/buell-capture-search.json):
  repository/commit/path/size/Git blob/SHA-256 for all source artifacts.
- [Capture evidence schema 2](../experiments/tuning-installers/buell-capture-evidence.json):
  verified bytes, full-frame checks and timestamp anomalies.
- [New runtime/extent evidence](../experiments/tuning-installers/buell-runtime-evidence.json):
  six exact artifact inputs, installer hash, `rtdata.xml` hash and comparison output.
- EcmDroid source pin: `2f17d29f5b08f67fb357ee8f2ec21e7ae930343e`,
  [`Bin2MslConverter.java`](https://github.com/ecmdroid/ecmdroid/blob/2f17d29f5b08f67fb357ee8f2ec21e7ae930343e/app/src/main/java/org/ecmdroid/util/Bin2MslConverter.java).
  XBTune source pin: `dee79084c93b2a310df9e82d44df42a93983c5a9`,
  [`logformats.rs`](https://github.com/kz6fittycent/XBTune/blob/dee79084c93b2a310df9e82d44df42a93983c5a9/crates/xbtune-core/src/logformats.rs).
  These were read for format/consumer semantics, not imported or executed.
- Scalar declarations are extracted directly from the local EcmSpy installer's
  XML. The extraction is now owned once by `buell_layout.installer_xml`; layout
  and runtime analysis reuse it. The existing layout inventory remains unchanged.

## 1. Correction: binary logs contain complete reply frames

Earlier descriptions of these files as bare payload logs were incorrect. Each
file begins with a five-byte ECM prefix, followed by records containing a
big-endian signed 32-bit timestamp and **an entire ECU runtime reply frame**.
The response includes addresses, delimiters, status and XOR. The corresponding
host requests are not present, so this still is not a complete bidirectional
session transcript.

The offline frame owner (`buell_runtime.py`) now checks each record rather than
only dividing the file length:

- Header/address `01 42 00` for these selected stock-address artifacts.
- Encoded length + 7 equals the declared frame width (107 or 135 bytes here).
- `ff 02` header terminators and `03` end marker.
- ACK status `06` at frame offset 6.
- XOR of frame bytes 1 through the penultimate byte equals the last byte.

| Artifact | Whole records | Records passing every check | Trailing bytes |
| --- | ---: | ---: | ---: |
| EcmDroid `BUEIB_log.bin` | 13,982 | 13,982 | 0 |
| EcmDroid `BUE2D_log.bin` | 2,153 | 2,153 | 0 |
| ecmsim `logs/BUEIB.bin` | 2,769 | 2,769 | 0 |
| **Total selected files** | **18,904** | **18,904** | **0** |

The additional XBTune 2,000-record BUEIB prefix also passes, but is a derived
copy and is not counted as additional independent evidence. The simulator's
recorded files likewise do not establish an independent physical acquisition.
Valid reply framing/XOR is transport evidence, **not** calibration integrity,
authentication, request-address correlation, freshness or readback/recovery proof.
No claim extends these observed stock-address results to factory-race addressing.

Record parsing retains errors instead of silently resynchronizing or discarding
them. Scalar decoding accepts a validated `RuntimeRecord`, not an arbitrary byte
buffer. Unknown shapes/status, corrupted XOR and incomplete trailing records are
explicitly reported; corrupt records cannot feed the scalar comparison.

## 2. Timestamp and historical MSL inconsistencies

The pinned current Java converter calls `readInt` for each timestamp and divides
by **100** when formatting time. XBTune's current parser uses the same rule.
However, all **176** rows of the bundled `BUE2D_log.msl` align with the first 176
valid binary frames using **ticks / 1000**, not ticks / 100. Thus the bundled text
fixture is not a timing golden for the current converter. This corroborates the
older-converter warning in XBTune's provenance notes; it does not identify the
exact historical producer version.

The BUEIB binary log also contains one timestamp reversal, at **record 11,637**:
raw ticks **208,538 → 208,503**. Under the current 100-tick conversion this would
be a 0.35-second backwards step. Every frame around it still passes transport
checks. The cause is unknown: do not relabel this as proven stale ECU data,
clock adjustment or packet reordering. The analyzer preserves file order and
reports the anomaly rather than sorting, interpolating or silently repairing it.
Time/frequency/drivability calculations must account for discontinuities and the
actual producer's timebase.

## 3. Installer scalars compared with published MSL values

Eight DDFI-3 scalar exports were independently decoded from the full-frame bytes
using EcmSpy's `rtdata.xml`: unsigned little-endian size 1/2, declared scale and
translation, and full-frame offsets. Missing bytes are never padded. Header and
trailer bytes are excluded from scalar ranges. Exact decimal math keeps decode
facts separate from the source converter's display choices.

The current Java converter truncates to integer when the declared format is
`0`; otherwise it prints fractional values. Comparison below uses that current
rule and tolerance 0.001, across the 176 aligned binary/text records:

| Export | Full-frame offset | Mismatches against current integer-format rule | Observation |
| --- | ---: | ---: | --- |
| Load | 27 | 0 | Exact values |
| Load1 | 7 | 0 | Exact values |
| RPM | 11 | 0 | Exact values |
| Seconds | 9 | 0 | Exact values |
| TPD | 25 | 0 | Exact values |
| Batt. Voltg. | 28 | 0 | Exact values |
| CLT | 30 | 69 | Maximum difference 1 degree |
| MAT | 32 | 115 | Maximum difference 1 degree |

For CLT and MAT, nearest-integer **half-up** rounding instead of truncation
matches every text value (zero alternative-model mismatches). For example, a raw
MAT value scaling to 9.5 is displayed as 10 in the fixture. That observation is
reported as an alternative display model, **not** silently substituted into the
canonical decode or used to widen tolerance until tests pass. The text fixture's
precise historical generation path remains unproved. It is inappropriate to
change calibration scaling to match a rounded export.

This establishes limited cross-artifact consistency for six exact scalar channels
and characterizes the two temperature-display differences. It is not proof of all
runtime fields, real sensor accuracy, map semantics, bitfields, wideband behavior,
or physical calibration validation. The binary and text are derived fixtures,
not independent measurements of the same physical quantity.

At pinned GuzziOnBoard baseline `250a7e7ae45c628d358191cd272e2bfa76615edc`,
`buell_ecmspy.decode_payload` subtracts seven from full-frame XML offsets when
indexing the payload passed by `buell_ddfi`. That source-boundary distinction is
consistent with the full-frame offsets verified here; callers must not pass the
whole frame into a payload API or subtract seven twice. This is source inspection,
not execution of GuzziOnBoard's runtime or tests.

## 4. Real EEPROM extents: preserve missing page zero

The new offline extent check uses the same installer-derived layouts, without
manufacturing capture IDs/full versions or inserting bytes:

| Artifact | Observed bytes | Normal / extended declaration | Disposition |
| --- | ---: | --- | --- |
| EcmDroid `BUEIB.eeprom` | 1,206 | 1,206 / 1,210 | Normal-only; extra four-byte region explicitly missing |
| EcmDroid `BUE2D.eeprom` | 3,796 | 3,756 / 3,796 | Extended-size-compatible; 40 extra bytes present |
| XBTune owner dump | 1,210 | 1,206 / 1,210 | Extended-size-compatible; four extra bytes present |
| Owner EcmDroid save | 1,210 | 1,206 / 1,210 | Same extent and byte-identical to owner dump |

An accepted extent is not identity or acquisition authenticity. The BUEIB
normal-only fixture must not be upgraded to a complete snapshot with four zeroes.
Conversely, assuming all `.eeprom` files omit extra data would incorrectly strip
40 bytes from the BUE2D fixture. The suffix is not the source of truth.
Full firmware is still not established by these EEPROM byte counts.

## What is closed, and what remains open

Closed in the local evidence/reference layer:

- Binary-log reply-frame versus payload ambiguity, with observed transport checks.
- Shared XML extraction ownership, reused by layout/runtime comparisons.
- Normal-only versus extended EEPROM classification for the selected real fixtures.
- Six selected scalar channels' binary/text correspondence, plus explicit
  historical timebase and temperature-rounding discrepancies.
- Regression behavior for corrupt status/shape/XOR, out-of-range scalar reads,
  partial records, timestamp reversals and incomplete image extents.

Not closed: exact producer history for the legacy MSL; every decoder/map field;
independent acquisition/HW identity; full firmware; calibration checksum or
signatures; programming/recovery/readback; qualified measured calibration
validation. No ECU-writing sequence or readiness promotion is implemented.

## Reproduction and measured validation

```sh
PYTHONPATH=_reference/tuning/python python3 experiments/tuning-installers/buell_capture_audit.py \
  --cache _reference/tuning/buell-search/downloads \
  --check experiments/tuning-installers/buell-capture-evidence.json
PYTHONPATH=_reference/tuning/python python3 experiments/tuning-installers/buell_runtime_check.py \
  --cache _reference/tuning/buell-search/downloads \
  --check experiments/tuning-installers/buell-runtime-evidence.json
```

Raw third-party inputs are not vendored; the [search README](../experiments/tuning-installers/README.md#public-repository-capture-search)
explains reconstruction and the private-labeled owner calibration caution.

**74 tests pass**, including eleven new runtime/extent/MSL boundary fixtures.
The real cached-artifact and runtime/XML comparisons also match regenerated
evidence, separately from synthetic tests. Python compilation, local links and
whitespace checks pass. The existing dnfile resource warning remains visible.
No Rust/Java/Android/iOS or hardware execution was performed.

Warm-cache, fresh-wrapper completed checks (`wait4`): full artifact audit wall
**0.226 s**, CPU **0.225 s**, peak child RSS **72,036 KiB**; runtime/extent check
including installer XML extraction wall **0.530 s**, CPU **0.529 s**, peak child
RSS **58,764 KiB**. The older artifact audit performed less work (no complete
frame validation), so it is not an equivalent baseline. Cold runs, whole-agent
network/token costs and process-family memory beyond these non-spawning children
are unmeasured; no performance improvement is claimed.
