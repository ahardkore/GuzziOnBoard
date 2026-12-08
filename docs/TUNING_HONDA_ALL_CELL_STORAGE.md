# Honda A01: all-declared-cell storage audit

Date: 2026-12-07. Target remains **Honda CBR1000RR 2012 US XDF / repository
38770-MGP-A01 image**. This extends the [endpoint workflow audit](TUNING_HONDA_A01_CLOSURE.md),
not the ECU programming implementation.

## Gap closed

The preceding audit exercised numeric endpoints, a flag and five patches.
It did not exercise the raw storage of every declared table cell. This
continuation closes that **bounded all-cell storage gap** using the actual
pinned reader/writer, an independent narrow XML layout oracle, synthetic
in-memory mutations and exact-byte restoration.

| Coverage | Executed result |
|---|---:|
| Joined table owners | 39 |
| Data arrays / embedded-axis owner arrays | 39 / 66 |
| Total arrays exercised | **105** |
| Table data elements | **29,762** |
| Axis elements, counted by owner | **2,003** |
| Total scalar mutations and raw restorations | **31,765 each** |
| Unique physical data cells / axis cells | 29,762 / 226 |
| Unique physical cells / occupied bytes | 29,988 / 58,026 |
| Static axes without image storage | 12 |
| Expected boundary rejections | **840** |
| Historical source bytes | Unchanged |

Shared axes are not counted as independent physical storage. The 2,003 axis
owner-elements map to 226 unique address/width cells. Those include **50 8-bit
cells and 176 16-bit cells**: axis storage is 402 bytes, not 452 bytes. Data
storage is 57,624 bytes (1,900 8-bit cells and 27,862 16-bit cells). Independent
inspection found no data/axis byte overlap for this definition. None of these
counts includes undeclared firmware bytes, flags or patch payloads as table
cells; flags and patches remain covered by the prior endpoint workflow audit.

## What actually ran

[`honda_storage_audit.py`](../experiments/tuning-installers/honda_storage_audit.py)
reuses the verified private-package loader from `honda_closure.py`. The pinned
GuzziOnBoard `Embedded.positions`, `Embedded.read`, `Embedded.write_one` and
Honda checksum implementation execute. No transport, source application
initializer, flash command or image-export function runs.

For every declared data/embedded-axis owner array:

1. Read layout declarations independently from the exact pinned XML.
2. Join the XML table to the upstream parser by **original ID plus data
   address**, also checking title and complete owner census. Duplicate original
   IDs cannot silently select a different table.
3. Compare every upstream scalar position against independent contiguous
   big-endian geometry and every raw value against `int.from_bytes` on the
   historical image.
4. Start with a fresh copy of the historical image for that array. Flip raw
   bit zero in **every scalar**, invoking the actual `write_one` for each cell.
5. Check every returned offset/before/after receipt and compare the complete
   resulting image against independently constructed expected bytes. Read back
   the whole mutated array through the actual reader.
6. Invoke the actual Honda checksum routine on that whole-array candidate;
   compare its output with an independent additive-inverse expression and
   ensure the only permitted extra byte is checksum slot `0x3FFF8`.
7. Create the existing hash-bound exact-byte undo receipt and prove restoration
   of the full original image, including its original checksum byte.
8. Separately write every original raw scalar back through `write_one` and
   require the complete pre-checksum working image to equal the historical image.

There are **105 independent array candidates**, not 31,765 independently
planned single-cell tunes. Within each array candidate every scalar is written
and restored; each owner-array test starts again from the original image.
Shared axes are deliberately re-exercised under each owner. Candidate hashes
and results are saved, but raw map contents and candidate images are not emitted.

These XOR mutations are test vectors, **not calibration recommendations**.
Whole-array changes may produce meaningless or dangerous engine behavior if
programmed. This experiment never sends or exports them.

## Independent oracle scope

The reference layout reader exists only as a narrow test oracle. It does not
call upstream `Embedded.positions` to construct expected positions and does
not reuse the upstream raw-value reader or writer for expected bytes.

It admits only the observed A01 unsigned 8-/16-bit, big-endian, contiguous
layouts and scalar-stride horizontal vectors. It rejects unfamiliar attributes,
strides, dimensions, base/default settings and out-of-image extents. Axes
without an image address remain static, not editable data at offset zero.
This intentionally is **not another general XDF parser** or new product code.

The audit itself also requires the exact original image/XDF hashes:

- Image: `c0fb37e60fbf38a8479166a5ef9ca0fdcc8b4f7c37de97f9dadaab1db0da0764`
- XDF: `c942ffc16e498985dba5592388e7cf6f2d23e2adde94fde825b52d1287141415`

The existing [ten-input manifest](../experiments/tuning-installers/honda-closure-inputs.json)
pins the two HondaECU files and reviewed GuzziOnBoard modules/catalog. No new
source claim or broader Honda admission rule is introduced. Source references:
[HondaECU dbb8d37](https://github.com/roccofz1/HondaECU/tree/dbb8d37bfb5dfd6d5d2b001ec44d8774063b9109)
and [GuzziOnBoard 250a7e7](https://github.com/ahardkore/GuzziOnBoard/tree/250a7e7ae45c628d358191cd272e2bfa76615edc).

## Fail-closed boundary results

All eight checks reject for each of the 105 arrays, totaling **840**:

- Negative scalar index and index past the last cell.
- Negative raw value and overflow of the declared scalar width.
- Boolean and fractional raw values.
- Truncated backing image for read and for the last scalar write.

Rejected write attempts must leave their input buffer unchanged. The audit
asserts this directly, not merely that an exception occurred. Expected
`XdfError` exceptions count as rejections; unrelated exceptions fail the audit.

Separate regression cases cover changed source/XDF admission, duplicate XML
owners, altered endian defaults, an upstream/reference geometry disagreement,
unknown type flags, unsupported strides, oversized dimensions, negative/out-of-
bounds addresses, static axes and XML declarations not needed by this target.

## Tests and reproducibility

- [Saved all-cell evidence](../experiments/tuning-installers/honda-storage-evidence.json).
- [12 new regression tests](../experiments/tuning-installers/test_honda_storage_audit.py).
- **53 Honda-focused tests passed in 16.282 seconds**, including the prior
  closure/undo, writer, and contract-search suites.
- Python compilation and `git diff --check` passed.

The ignored reference caches and virtual environment were absent at the start
of this continuation. The needed Honda inputs were restored through their
existing size/SHA-1/SHA-256-checked fetch paths, and tests ran using system
Python 3 with no new dependencies. The broader 274-test experiment run reported
in the preceding continuation is historical; it was **not** rerun here, and
this report does not add 12 to that number and call it a verified full-suite run.

```sh
# Restore only the missing pinned offline A01 inputs and emit a JSON report.
python3 experiments/tuning-installers/honda_storage_audit.py --fetch

# Existing cache only; no output image is written.
python3 experiments/tuning-installers/honda_storage_audit.py

# Before running all Honda-focused tests in a fresh cache, restore their inputs.
python3 experiments/tuning-installers/honda_writer_audit.py --fetch
python3 experiments/tuning-installers/honda_contract_search.py --fetch
python3 -m unittest discover -s experiments/tuning-installers -p 'test_honda*.py' -q
```

## Exact closure boundary

**Closed:** all declared raw data/embedded-axis cell geometry, raw decoding,
synthetic scalar storage, raw readback/restoration, whole-array checksum/undo
and tested byte-boundary rejections for this exact historical input pair.

**Not closed:** exhaustive engineering-value inverse/quantization behavior for
every cell, every possible scalar value, all single-cell or multi-item tuning
plans, calibration semantics, hardware identity, tune publication/failure
transactions, A01 programming acknowledgments, ECU readback or recovery.

The five previously discovered lossy engineering-value reverse edits remain
valid findings; raw restoration here does not make rounded engineering values
byte-exact. The [writer audit](TUNING_HONDA_WRITER_AUDIT.md) and
[contract/capture search](TUNING_HONDA_CONTRACT_SEARCH.md) retain their open A01
programming gates. No physical or full-family readiness is implied by storage
coverage or a passing checksum.

### Engineering-value follow-up

The [every-original-cell engineering audit](TUNING_HONDA_ENGINEERING_CELLS.md)
now also exercises 31,765 original-cell engineering probes in 105 independent
array batches. This goes beyond raw XOR storage. It does not exhaust every
possible request value: it quantifies 1,316 lossy display-value reversals and
identifies zero-to-unspecified precision handling as an unresolved definition
blocker affecting 981 original percentage-table cells. All 66 Honda-focused
tests pass; no ECU or tune-export capability is added.
