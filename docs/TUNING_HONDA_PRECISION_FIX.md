# Honda A01: zero-precision blocker closed in a tested candidate

Date: 2026-12-07. This resolves the specific producer/consumer inconsistency
identified in the [every-original-cell engineering audit](TUNING_HONDA_ENGINEERING_CELLS.md).
It is a separately identified, tested offline candidate—not a silent rewrite
of historical evidence, an upstream deployment, or a full-family readiness claim.

## What was needed, and what was found

The immediate missing contract was whether a declared numeric precision of
zero should remain distinguishable from an omitted precision. The pinned XDF
explicitly declares zero, while the pinned parser changed it to `None`.

Three bounded repository queries found two independent XDF-processing sources;
four selected files were pinned and verified by size, Git blob SHA-1 and SHA-256.
[Searches and exact artifact identities](../experiments/tuning-installers/honda-precision-references.json)
are saved and rechecked by the precision audit.

- [xdftuneparser-rs at 3b0e76a9](https://github.com/willemml/xdftuneparser-rs/tree/3b0e76a966a4d7e55f26a4bbda8470d6a3836d41)
  describes `DecimalPl` as the number of decimal places displayed in the UI,
  represents a value as `u32`, and stores optional precision as `Option<u32>`.
  That representation preserves the difference between a present zero and
  absence. Its comments distinguish display formatting from output behavior.
- [xdf_parser at e6e770ba](https://github.com/whalenlg/xdf_parser/tree/e6e770baf1fa51eb8c9a6bfa1d6e9c0ac76deb2a)
  reads `decimalpl` as XML text and preserves it when writing the field back;
  the code also contains an explicit zero default. It does not establish a
  Honda-specific encoder or authoritative TunerPro rounding algorithm.
- Internally, the pinned GuzziOnBoard constant renderer and inverse routines
  already use `is not None` to distinguish zero from absence. The table parser,
  constant parser and table renderer were inconsistent with those consumers.

These sources are corroborating implementation evidence, **not an official
TunerPro specification or an observed vendor-GUI parity test**. They support
preserving the declaration. They do not prove the exact rounding-tie or
engineering-to-raw selection behavior of another application, nor any ECU
programming semantics. Downloaded reference code was inspected, never executed.

## Implemented remedy

The separately versioned `zero-precision-v1` candidate fixes three sites:

1. Table parsing retains integer `0` instead of applying `or None`.
2. Constant parsing makes the same correction, preventing the duplicate producer
   defect from remaining in the sibling item type.
3. Table rendering uses `precision is not None` instead of truthiness.

Existing empty/missing-token handling is retained. Nonzero precision and
unrounded values when precision is omitted remain distinct. The existing
inverse routine already treats zero explicitly, so no second inverse algorithm
or downstream display-only workaround is introduced.

### Deliverables

- Three-site upstream-applicable patch (`experiments/tuning-installers/honda-zero-precision.patch`, removed from working tree; preserved in prior git history).
- [Exact-byte candidate constructor](../experiments/tuning-installers/honda_precision_fix.py).
- [End-to-end comparison/audit](../experiments/tuning-installers/honda_precision_check.py).
- [Saved candidate evidence](../experiments/tuning-installers/honda-precision-evidence.json).
- [10 new regression tests](../experiments/tuning-installers/test_honda_precision_check.py).

The existing private loader has a **closed revision selector**: `historical`
(default) or `zero-precision-v1`. It does not accept an arbitrary source callback.
Both the historical input digest and the resulting candidate digest are checked
before candidate execution. The patch is applied only to a verified byte string
in the experimental loader; the ignored reference cache is not modified.

| Interpretation | Map-module SHA-256 |
|---|---|
| Historical GuzziOnBoard module | `0fd9675396222119338ad48c6e1d88620b4d24d1900ca15501f45e3aba9ae0a0` |
| Tested zero-precision candidate | `6381c00115d4729a00cd5b960a8d86551241d1676e1a36123800f799123afc76` |

The original XDF and A01 image retain their exact identities from the
[ten-input manifest](../experiments/tuning-installers/honda-closure-inputs.json).
The outer report records the candidate code identity explicitly; it must travel
with the nested audit output. An XDF hash alone cannot distinguish two parser
interpretations. The candidate was not integrated into REA. Its application-side half is in
GuzziOnBoard: ``guzzionboard/maps.py`` keeps a declared ``<decimalpl>0</decimalpl>``
distinct from an omitted one (``_int`` only runs when the element's text is
nonempty), and the constant and table renderers, editors and the browser bundle
use ``is not None``. What was not carried upstream is the REA branch's own copy of
the parser, not this repository's fix.

## Executed closure evidence

| Check | Result |
|---|---|
| Table owner/render comparison | All 39 owners joined |
| Declared table precision retained | All retained; no candidate precision findings |
| Historical original-cell render mismatches | 981 |
| Candidate original-cell render mismatches | **0** |
| Rendered cells changed between revisions | Exactly 981, only the two identified percentage tables |
| Original-cell engineering requests | 31,765 across 105 array candidates |
| Independent finite-domain encoding mismatches | **0** |
| Candidate checksum and exact-byte receipt undo | Pass for all 105 candidates |
| All-declared-cell raw-storage regression | Pass, including 840 expected boundary rejections |
| Historical cache modified | **No** |
| Patch applicability | Clean `git apply --check` and exact resulting candidate hash in a temporary directory |

The two changed original render projections remain:

- `0x6AEC`: 247 cells.
- `0x18F0`: 734 cells.

Expected render values are calculated independently from the pinned XML
precision token, equation and original raw bytes—not copied from the corrected
renderer. The candidate's engineering oracle now includes explicit zero
precision in its finite-domain calculations. All 29,762 data and 2,003 axis
owner-element requests pass that oracle under the corrected parsed precision.
The raw-storage audit also reruns against the candidate to detect unrelated
storage regressions.

The output field
`declared_zero_precision_gap_closed_in_candidate` is **true**. It is derived
from the executed precision/render, engineering, exact-undo, storage and
unchanged-cache results, not merely from the presence of the patch.

## Regression boundary: zero, absence and constants

Synthetic fixtures use fractional `X/3` values to make rounding differences
observable, rather than testing only integer-scaled Honda fuel tables.
Tests verify:

- Declared zero is retained for both a table and a constant.
- Omitted and empty precision remain `None`.
- Positive precisions one and two remain unchanged.
- Table rendering, constant `value`, and constant dictionary rendering honor
  the same parsed precision.
- Actual table and constant engineering edits with zero precision render
  consistently afterward.
- The historical loader still reproduces zero-to-None behavior, preserving the
  old findings rather than overwriting them.
- Unreviewed source or revision requests reject before candidate execution.
- The saved patch is exactly the diff from historical bytes to candidate bytes.
- No vendor-GUI, tune-export, programming or recovery approval appears.

The constant fix is regression-tested even though this exact A01 XDF has no
constants. That closes the duplicated parser defect at its other producing
boundary without pretending constants exist in this family definition.

## What deliberately does not change

Correctly honoring zero precision introduces the expected quantization plateaus
in the percentage tables. Under the documented next-distinct-display probe
policy, displayed-value reverse edits now leave **2,627** owner-elements
byte-different, compared with 1,316 under the historical interpretation.
That increase is **not hidden** and is not a storage failure: multiple raw
values can display as the same rounded engineering value.

Every candidate still restores byte-for-byte using the existing hash-bound
receipt. Re-entering an old displayed number must not replace exact-byte undo.
The report retains `display_value_reversal_not_byte_exact` and keeps
`engineering_preview_approved = false`; this research does not authorize a tune.

No image is exported. No source hash or XDF admission guard is relaxed. No
numerical value is offered as an engine recommendation. No live write,
readback, failed-write recovery or ECU response semantics are invented.

## Tests run

**76 Honda-focused tests passed in 94.292 seconds**, including the historical
and corrected all-cell engineering audits and raw-storage/undo, writer,
contract-search, and precision-candidate regressions. Python compilation and
`git diff --check` passed.

The patch was also applied in a temporary directory containing only the
historical map-module file; the resulting SHA-256 matched the candidate hash.
The original cache remained unchanged. This is a targeted suite, not a fresh
full-isolated-suite count.

```sh
# Restore absent pinned module/image/XDF and corroborating reference blobs.
python3 experiments/tuning-installers/honda_precision_check.py --fetch

# Cache-only candidate audit; JSON report, never a tune.
python3 experiments/tuning-installers/honda_precision_check.py

# Earlier writer/contract inputs are also needed on a fresh cache.
python3 experiments/tuning-installers/honda_writer_audit.py --fetch
python3 experiments/tuning-installers/honda_contract_search.py --fetch
python3 -m unittest discover -s experiments/tuning-installers -p 'test_honda*.py' -q
```

## Closure status

**The zero-precision declaration-preservation gap is closed in the tested,
separately identified candidate, and an upstream-applicable patch is delivered.**
Deployment/integration and vendor-GUI parity are not claimed. The historical
module remains defective and reproducible by design.

Honda A01 programming/recovery still requires attributable block acknowledgments,
erase/finalize/verification semantics and interruption evidence identified in
the [writer audit](TUNING_HONDA_WRITER_AUDIT.md) and
[contract search](TUNING_HONDA_CONTRACT_SEARCH.md). The evidence found here is
about XDF interpretation; it cannot substitute for those missing ECU contracts
or close the entire Honda family.
