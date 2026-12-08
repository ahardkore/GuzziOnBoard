# Honda A01: every-original-cell engineering probe audit

Date: 2026-12-07. Target: **Honda CBR1000RR 2012 US / pinned repository A01
image and XDF**. This follows the [all-cell raw-storage audit](TUNING_HONDA_ALL_CELL_STORAGE.md).
No ECU access, tune export, application integration or physical validation.

## Outcome

The actual pinned XDF editor and checksum planner successfully process **one
nontrivial engineering request for each of 31,765 original owner-elements**:
29,762 table data cells and 2,003 embedded-axis elements, batched into 105
independent owner-array candidates. Every resulting encoding matches an
independent finite-domain nearest-value oracle under the **upstream parsed
precision policy**.

This closes the endpoint-only engineering-probe coverage gap for these original
cells and this request policy. It is not exhaustive coverage of all possible
engineering values or all possible tuning plans.

Two important limits are now quantified rather than hidden:

- Re-entering the original displayed engineering values leaves **1,316 data
  cells** byte-different from the original, across **14 tables**. The existing
  exact-byte receipt restores every complete candidate exactly.
- The pinned parser converts declared precision **zero** to **unspecified** for
  **25 tables**. Two percentage tables contain **981 original cells** whose
  values differ between those policies. The report retains this as a definition
  handling blocker; the passing encoding comparisons do **not** approve the
  engineering preview or establish fidelity to every XML display declaration.

## Delivered artifacts

- [Audit and independent finite-domain oracle](../experiments/tuning-installers/honda_engineering_audit.py).
- [Saved reproducible evidence](../experiments/tuning-installers/honda-engineering-evidence.json).
- [13 new regression tests](../experiments/tuning-installers/test_honda_engineering_audit.py).
- Existing [pinned input manifest](../experiments/tuning-installers/honda-closure-inputs.json),
  [exact-byte undo](../experiments/tuning-installers/honda_undo.py), and narrow
  XML storage oracle are reused; no new dependencies or binary payloads.

**66 Honda-focused tests passed in 54.930 seconds.** Python compilation and
`git diff --check` passed. This includes the preceding closure, storage, writer
and contract-search regressions. It is a targeted run, not a new verified count
for the full isolated experiment suite.

## Method: actual editor, independent engineering expectations

The same verified private-package loader executes the reviewed offline Python
modules from [GuzziOnBoard 250a7e7](https://github.com/ahardkore/GuzziOnBoard/tree/250a7e7ae45c628d358191cd272e2bfa76615edc).
Inputs remain the exact files in
[HondaECU dbb8d37](https://github.com/roccofz1/HondaECU/tree/dbb8d37bfb5dfd6d5d2b001ec44d8774063b9109):

- Image SHA-256: `c0fb37e60fbf38a8479166a5ef9ca0fdcc8b4f7c37de97f9dadaab1db0da0764`.
- XDF SHA-256: `c942ffc16e498985dba5592388e7cf6f2d23e2adde94fde825b52d1287141415`.

The audit rechecks both admission identities and the reread XML hash. It joins
all XML table owners by original ID and data address, requires title agreement,
checks each equation against the XML declaration, and requires a complete owner
join. Address-qualified IDs remain necessary for duplicated original IDs.

For each original scalar:

1. Decode the original unsigned big-endian raw value using the independent
   XML storage positions.
2. Choose the next **distinct displayed engineering value** in the finite
   domain, or the previous distinct value at the upper endpoint. This avoids
   manufacturing no-op requests inside quantization plateaus.
3. Independently determine the nearest representable raw encoding. Ranking is
   engineering error first, distance from the original raw value second, and
   lower raw value as a deterministic final tie-breaker.
4. Submit that explicit engineering request and expected original raw value to
   the actual `prepare_tune`, with the actual pinned Honda checksum provider.

Each array is one batch within the editor's 4,096-change limit. Each starts from
the original historical image, never the previous candidate. Original source
bytes remain unchanged. No numerical probe is a tuning recommendation.

### Oracle independence and finite-domain coverage

The oracle does **not** call upstream `eval_math` or `inverse_math`, does not
reuse the upstream expression evaluator, and does not use `eval()`. It contains
explicit implementations of only the observed equations:

- `X`
- `(X*0.08829398)-14.91206232`
- `(X/255)*100`
- `X >> 4`
- `X/7.99`
- `(250*X/799)+10`
- `X/16`

It enumerates every unsigned raw value for each relevant 8-/16-bit equation and
precision combination, checks that the resulting domain is finite and
nondecreasing, and locates nearest values and plateau boundaries with binary
search. Plateau selection clamps the original raw value into the full equal-
value interval rather than assuming a one-to-one inverse.

Small-domain regressions compare this search with a brute-force scan across all
256 raw values for multiple original values and requested engineering values.
Other tests cover the upper endpoint, constant domains, nonfinite requests,
unknown equations and unsupported scalar widths.

The oracle's domain enumeration is exhaustive **for its expected-value search**.
That does not mean the actual editor was called for every possible raw or
engineering value: it was called for one chosen request at each original scalar.
It uses the upstream object's parsed precision for the encoding comparison;
XML precision fidelity is audited separately below. These are deliberately two
different claims.

## Complete candidate and manifest checks

For all 105 array candidates:

- All requested cells appear in the applied-change manifest in request order.
- Applied item IDs, offsets and original bytes agree with independently joined
  owners and original image bytes.
- Every encoded raw value and reported engineering value agrees with the
  independent finite-domain oracle under the parsed precision policy.
- Independently constructed whole-image bytes, including the checksum byte,
  exactly match the actual planner output.
- No changed byte lies outside the array's physical scalar spans plus the
  checksum byte. Whole-image additive residue is zero.
- The hash-bound exact-byte undo receipt restores the entire original image.

Saved evidence reports **zero raw-encoding mismatches** and **zero cases with a
strictly better independent error/distance rank**. Candidate output hashes are
saved; candidate images, raw maps and individual requested tune values are not.

## Quantization result: 1,316 lossy displayed-value reversals

After each candidate, the actual editor is asked to re-enter all original
engineering values for that array. The original checksum byte is restored
before this probe so the result isolates data/axis inversion, not a checksum
side effect.

Thirteen ignition tables using one-decimal-place affine scaling contain
**1,313** nonidentical reverse-edited cells in total. The three cells in
`0x8B4` (`X >> 4`) add **3**, giving **1,316**. No embedded-axis element has a
byte-different reversal under this particular request policy.

These are actual executed reversals, not a conclusion drawn solely from seeing
a rounded equation. A quantization plateau has multiple raw representations;
returning to the old displayed value need not choose the original raw member.
For example, the independently tested bit-shift plateau behavior chooses the
member nearest the edited raw value, not necessarily the member originally
stored in the image.

The earlier five endpoint findings remain valid. This new count uses a broader
cell census and a documented next-distinct-display request policy; it is not a
claim that only 1,316 cells could ever exhibit lossy reversal under every edit.

**The remedy already implemented is exact-byte receipt undo**, not inverse
rounding. Every candidate in this audit passes that undo. No live ECU rollback
or recovery behavior is inferred from file restoration.

## New definition-handling blocker: zero is not absence

In the pinned `maps.py`, `_parse_table` uses an `... or None` conversion for
`decimalpl`. Consequently, XML `<decimalpl>0</decimalpl>` becomes `None`.
`XdfTable.values` also tests precision by truthiness when deciding whether to
round. The inverse routine, by contrast, distinguishes `None` from numeric zero.

The audit compares the exact XML token with the parsed table value and records
all **25 zero-to-None normalizations**. Most affected tables use integer-valued
scales, so original displayed values happen to be identical under both policies.
The two percentage tables are different:

| Table ID | Original cells differing under declared zero-decimal rounding |
|---|---:|
| `0x6AEC` | 247 |
| `0x18F0` | 734 |
| Total | **981** |

These counts compare independent equation values with zero-decimal rounding on
the historical raw cells. They are not independently measured engine values or
a TunerPro GUI comparison. They establish an interpretation discrepancy worth
blocking, not physical proof of how another editor renders every field.

The source is **not silently patched**, and the XDF is not rewritten while
retaining its old identity. Saved fields keep:

- `definition_precision_preserved = false`
- `engineering_preview_approved = false`
- `declared_zero_precision_not_preserved` in the preview blockers
- `display_value_reversal_not_byte_exact` in the preview blockers

A future upstream remedy must preserve numeric zero at the parsing boundary,
use explicit `is not None` checks in consumers, and regression-test render,
encoding and plan reproducibility under the corrected semantics. Updating only
the displayed report would leave the producing representation inconsistent.
Such a correction changes the interpretation of a pinned definition and needs
separate reviewed evidence; this turn does not call it completed.

## Multi-item and shared-owner regressions

In addition to the full array batches, tests exercise:

- Two distinct table owners editing the same shared-axis physical bytes:
  rejected for overlapping byte writes, with original bytes unchanged.
- One axis edit observed through another owner of that axis: both see the same
  encoded physical raw value. Shared storage is not independent calibration.
- Two independent table edits in opposite orders: identical output image,
  distinct ordered plan hashes, and preserved request order in each manifest.
- A stale expected raw value in a multi-table change list: rejected with the
  original image unchanged.

These tests do not cover every overlapping multi-item combination, hostile
input, disk-publication transaction or read/write concurrency scenario.

## Reproduce

```sh
# Missing pinned blobs can be restored; this never exports a tune.
python3 experiments/tuning-installers/honda_engineering_audit.py --fetch

# Existing cache only; JSON report to stdout.
python3 experiments/tuning-installers/honda_engineering_audit.py

# On a fresh cache, restore the earlier Honda suites' inputs first.
python3 experiments/tuning-installers/honda_writer_audit.py --fetch
python3 experiments/tuning-installers/honda_contract_search.py --fetch
python3 -m unittest discover -s experiments/tuning-installers -p 'test_honda*.py' -q
```

## Current closure boundary

**Now checked:** a nontrivial engineering edit at every original data and
embedded-axis owner-element; independent nearest encoding; complete array
candidate bytes/checksum/receipt undo; all-original-value reversal results;
selected shared-axis and multi-table interactions.

**Still open:** faithful zero-precision interpretation, all possible requested
values and independent single-cell plans, calibration meaning and safety,
persistent image publication/failure handling, hardware identity, A01 block
acknowledgments, ECU verification and interruption/recovery contracts.

This is substantial file-level coverage, not a full-family support claim. The
[programming audit](TUNING_HONDA_WRITER_AUDIT.md) and
[capture research](TUNING_HONDA_CONTRACT_SEARCH.md) remain the authority for why
programming/recovery is blocked; diagnostic captures from another Honda target
cannot close those A01 gates.

### Zero-precision remedy now tested

The [zero-precision candidate fix](TUNING_HONDA_PRECISION_FIX.md) now preserves
declared zero in both parsers and the table renderer, with a separately hashed
candidate and upstream-applicable patch. All 981 original render discrepancies
are resolved, all 31,765 corrected engineering probes match the independent
oracle, and all storage/undo checks pass. Historical results above remain
unchanged. Display-value reversal remains lossy by design; exact receipts still
restore every candidate. Current targeted suite: 76 Honda tests passed.
