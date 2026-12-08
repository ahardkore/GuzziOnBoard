# Honda A01: bounded offline workflow closure

Target: **Honda CBR1000RR 2012 US XDF / repository 38770-MGP-A01 image**.
Date: 2026-12-07. This is the selected family slice, not all Honda/Keihin variants.

## Result

The exact-image offline workflow now has a reproducible definition census,
synthetic edit/checksum/undo audit and rejection matrix. A real gap was found:
**re-entering an original displayed engineering value is not guaranteed to undo
an edit byte-for-byte.** A separate, hash-bound exact-byte undo receipt closes
that gap in this offline experiment without changing upstream calibration math.

**250 tests pass** across the isolated experiment suite (24.874 seconds),
including 17 new Honda closure/undo tests. The existing `dnfile` warning remains.
No ECU traffic, application integration, emitted tune or physical validation.

## Pinned inputs and execution boundary

- [HondaECU dbb8d37](https://github.com/roccofz1/HondaECU/tree/dbb8d37bfb5dfd6d5d2b001ec44d8774063b9109):
  `definitions/xdf/CBR1000RR_2012_US.xdf` and
  `bins/stock/CBR1000RR/2012-2013/38770-MGP-A01.bin`.
- [GuzziOnBoard 250a7e7](https://github.com/ahardkore/GuzziOnBoard/tree/250a7e7ae45c628d358191cd272e2bfa76615edc):
  seven reviewed Python modules (`resources`, `storage`, `firmware`, `maps`,
  `checksums`, `honda_tuning`, `tuning`) and XDF catalog metadata.
- Source image SHA-256:
  `c0fb37e60fbf38a8479166a5ef9ca0fdcc8b4f7c37de97f9dadaab1db0da0764`.
- XDF SHA-256:
  `c942ffc16e498985dba5592388e7cf6f2d23e2adde94fde825b52d1287141415`.

Every input has byte count, Git blob SHA-1 and SHA-256 in
[`honda-closure-inputs.json`](../experiments/tuning-installers/honda-closure-inputs.json).
The `--fetch` path was exercised successfully against these pinned blobs.
Downloaded maps/images remain ignored. No firmware or third-party source is
redistributed in this patch.

Unlike the earlier static multi-family pass, this audit **does execute the
verified offline Python modules**. A private package with an empty import path
bypasses the application initializer; only the explicitly loaded modules run.
It does not import HondaECU's transport implementation, launch the application,
load arbitrary checksum plugins or call any serial/CAN service. This controlled
research loader is not an untrusted-code containment claim.

## Coverage census

| Item | Observation |
|---|---:|
| Tables | 39 |
| Declared data cells | 29,762 |
| Embedded axis owners | 66 |
| Flags | 1 |
| Multi-entry patches | 5 |
| Constants / unsupported elements | 0 / 0 |
| Render errors / structural fatal findings | 0 / 0 |
| Structural warnings | 481 |

The warnings are retained, not waived: 477 overlap findings, plus checksum,
duplicate-ID, fitment and format-version warnings. Findings with `ok` severity
are included separately in the report's per-check totals. Shared axis storage
contributes overlap findings; a warning count alone is not a tuning rejection
or acceptance decision. The duplicate `0x3268` table identifier has eight owners;
address-qualified IDs are required, and an ambiguous ID is tested to reject.
The XDF region size is `0x3FFFF`, while the actual image is `0x40000` bytes.
That declaration discrepancy is recorded rather than silently rewritten.

The synthetic matrix visits first and last data cells and both axis endpoints
for each table: 234 owner/endpoint cases. Of these, 24 are static axis endpoints
and correctly remain non-editable. The remaining 210 numeric cases plus the
flag and five patches produce **216 independent in-memory candidate cases**.
Each starts from the original pinned image, never the preceding candidate.
This is endpoint coverage, **not exhaustive mutation of all 29,762 cells**.

All 216 cases demonstrate:

1. The actual pinned XDF editor and `prepare_tune` encode the explicit edit.
2. Candidate image extent stays unchanged and changed bytes stay within the
   exact entry-owned spans plus checksum byte `0x3FFF8`.
3. An independent additive-inverse expression produces identical checksum
   output; whole-image residue is zero and repair is idempotent.
4. Repeating the plan produces identical candidate bytes and plan digest.
5. Source bytes stay unchanged.
6. A new exact-byte receipt restores the complete original image hash,
   including the original checksum byte.

Patch scope checks use **each entry's own offset**, not the first offset plus
concatenated lengths. The five XDF patches contain 4, 6, 10, 6 and 7 entries.
They are used only as transient format tests. Their labels include fault-code
suppression and fuel-cut behavior; this audit is **not a recommendation to
apply them**, evidence of legal road use or a test of their ECU behavior.

## Discovered loss of byte-exact reversibility

An initial one-raw-step probe was rejected as unchanged in five cases:

- Gear1/2/3 ignition tables `0x3A59`, `0x3A5A`, `0x3A5B`, last cell:
  affine scaling plus one-decimal-place engineering quantization.
- `0x8B4` speed-limit table, first and last cell: `X >> 4` scaling.

The audit explicitly records unchanged probe steps. It chooses the first
nontrivial representable step from a bounded sequence; the three ignition cases
use raw step 2, and the speed field uses step 16. These are test inputs, not
proposed tune settings. The five raw-step-one rejection regressions remain in
the matrix rather than being hidden by probe selection.

Applying the original displayed engineering value to these five edited images
leaves **one byte different from the original** in each case. For the other
211 cases that reverse-edit probe is byte-exact. Successful checksum repair
would not resolve this: a checksum can validate different calibration bytes.

### Closed gap: exact-byte offline undo

[`honda_undo.py`](../experiments/tuning-installers/honda_undo.py) creates an
in-memory receipt bound to the full source and full candidate SHA-256, image
extent and ordered non-overlapping exact before/after spans. Receipt creation
rejects no-op, extent-changing and out-of-scope candidates. Undo requires the
full candidate hash and every expected span to match, then verifies the full
restored source hash before returning immutable bytes.

This avoids inverse rounding entirely. Tests cover altered candidates outside
the spans, omitted spans, tampered original bytes, wrong expected bytes,
reordered spans, bad offsets/types/lengths and bounds. Receipts are transient;
the saved evidence contains hashes/results, not map values or a tune. Receipt
hashes are consistency checks, **not signatures, proof of fitment or approval**.
No disk writer, live rollback or ECU recovery is implemented.

## Admission and rejection matrix

All **24 expected rejections** occur:

- Missing checksum provider; wrong address base.
- Stale/missing expected raw value; duplicate cell write; out-of-range cell.
- Ambiguous duplicate table ID; unknown item; empty change list; NaN value.
- Five unchanged raw-step-one probes above.
- A modified source with a compensating byte change and the **same zero sum**.
- Provider context with wrong base, XDF hash, source hash or checksum declaration.
- Three invalid image extents and a direct checksum-byte edit.

The same-sum source test exercises actual `prepare_tune` source hashing: knowing
an additive checksum is not admission. Direct provider context tests assume an
honest caller; these hashes are not a security boundary against a caller that
fabricates context. The baseline's original-image guard stays intact: it is not
expanded to accept the other nine Honda images or arbitrary prior tuned outputs.

## Closure status and remaining gates

| Layer | Status |
|---|---|
| Exact historical file/XDF provenance | Pinned and checked |
| Full item census and rendering | Audited, warnings retained |
| Endpoint edit/quantization/checksum plan | 216 synthetic cases pass |
| Exact-byte offline undo | Implemented and checked for all 216 cases |
| Rejection/admission regressions | 24 expected rejections observed |
| All-cell mutation, hostile-XDF containment, save/failure transactions | Not established by this audit |
| Calibration meaning, fitment and engine safety | Not independently verified |
| Hardware identity and diagnostic session for this ECU | Not established here |
| ECU erase/write/verify/recovery | Open; no transport implementation or attributable failure traces tested |
| Entire Honda family | **Not closed** |

Physical testing remains outside the requested scope. Capture-backed programming
simulation could close specific software cases only after an attributable trace
with erase, block addressing, acknowledgements, verification and failures exists.
The Air Blade diagnostic log is a different target and cannot supply that missing
A01 programming evidence. Method names such as `recover` in HondaECU do not prove
recovery works, and invented simulator acknowledgements would not close that gap.

## Reproduce

```sh
# Restore absent pinned blobs, then run the controlled offline audit.
.venv/tuning-installers/bin/python experiments/tuning-installers/honda_closure.py --fetch
# Existing cache only; JSON report to stdout, no tune emitted.
.venv/tuning-installers/bin/python experiments/tuning-installers/honda_closure.py
.venv/tuning-installers/bin/python -m unittest discover -s experiments/tuning-installers -q
```

Implementation: [`honda_closure.py`](../experiments/tuning-installers/honda_closure.py).
Saved results: [`honda-closure-evidence.json`](../experiments/tuning-installers/honda-closure-evidence.json).
Regressions: [`test_honda_closure.py`](../experiments/tuning-installers/test_honda_closure.py).
CLI success means report production, not tuning or programming authorization.

### Writer-path continuation

The [selected-source writer audit](TUNING_HONDA_WRITER_AUDIT.md) now checks all
2,048 A01 block payloads against an independent expression and reproduces reply
semantics, alignment and restart gaps using explicitly invented raw replies.
A strict offline frame reviewer rejects malformed envelopes without guessing
positive acknowledgment semantics. Full suite: 265 tests. This does not change
the open programming/readback/recovery gates above.

### Attributable capture coverage

The [Honda contract search](TUNING_HONDA_CONTRACT_SEARCH.md) now adds 2,142
historical CB500F diagnostic responses passing the strict offline frame
reviewer. Nine pinned repositories and 26 verified artifacts preserve source
ancestry and simulator limitations. These are not A01 programming responses;
full suite now has 274 passing tests, with A01 write/recovery still blocked.

### All-cell raw storage continuation

[All-declared-cell storage audit](TUNING_HONDA_ALL_CELL_STORAGE.md) now exercises
all 29,762 data cells and 2,003 axis owner-elements across 105 arrays using
independent geometry/raw-byte expectations and the actual pinned scalar
reader/writer. All candidates pass raw restoration, checksum and exact undo;
840 boundary rejections are observed. This supersedes the raw-cell storage
coverage gap above, not the exhaustive engineering-inverse or ECU readiness
gaps. The current targeted Honda run is 53 passing tests; no new full-suite
count is claimed.

### Every-original-cell engineering continuation

[All-cell engineering probes](TUNING_HONDA_ENGINEERING_CELLS.md) now exercise one
nontrivial engineering request for each of 31,765 original owner-elements,
using the actual planner and an independent finite-domain oracle. All encodings
match under the upstream parsed precision policy; 1,316 original-value reverse
edits are not byte-exact, while exact receipts restore every array candidate.
XML zero precision becomes unspecified in 25 tables, affecting the projected
original display of 981 percentage-table cells. That unresolved producer-side
interpretation is retained as a blocker. Current targeted run: 66 Honda tests.

### Declared-zero precision gap closed in candidate

[Zero-precision fix and closure evidence](TUNING_HONDA_PRECISION_FIX.md) provides
a three-site parser/rendering patch with separate code identity. It preserves
zero versus absence, resolves all 981 original render discrepancies and passes
all-cell engineering/storage/undo regressions. The historical cache stays
unchanged; the corrected interpretation remains an experimental candidate,
not application integration or ECU programming/recovery support. Current
Honda-focused suite: 76 passing tests.

### Stateful programming/recovery model continuation

The [A01 stateful programming experiment](TUNING_A01_STATEFUL_PROGRAMMING.md)
now executes the target erase/block/page/verification/finalization paths across
all 2,048 writer frames, with 928 page cutpoints and conditional interrupted-image
reprogramming. The dedicated programming/contract regression selection has **63
passing tests**; this is not a rerun or replacement count for the historical full
suite above. Flash-controller/EEPROM services and post-entry RAM remain explicit
model assumptions. Live session entry, transport and electrical recovery are not
closed, and no flasher is integrated.
