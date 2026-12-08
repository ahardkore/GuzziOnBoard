# TunerPro ID registration and duplicate-reference research

Fourth static-analysis pass, 2026-12-07. Companion to
[the installer findings](TUNING_INSTALLER_FINDINGS.md), using the same two
SHA-pinned `XDFEditor.dll` payloads. No target code was executed. Native
addresses below are VAs at image base `0x10000000`, valid only for those builds.

## Questions answered by the installer code

### Registration, lookup and duplicate IDs

1. At `0x100a200f`–`0x100a203e`, the reader recognizes the closing `XDFTABLE`
   tag and calls registration routine `0x10099350`. The `XDFFUNCTION` path at
   `0x100a0dd9`–`0x100a0e08` calls the same routine. The flag passed by these
   paths is set when the object's declared ID at `+4` is zero.
2. Registration at `0x10099350` tests that flag. If nonzero it calls the ID
   allocator at `0x1008f180` and replaces object `+4`; otherwise it retains the
   supplied ID. Allocation uniqueness/wraparound behavior is not established
   by this pass. No automatic renumbering of **explicit nonzero duplicates**
   occurs in the traced registration routine.
3. It appends the object to the owner vector at `+0x26a0`, updates the separate
   used-ID structure at `+0x26d0`, then looks up a writable map value in owner
   `+0x26f0` using `0x10011080`. At `0x100993f1`, it unconditionally writes the
   new object pointer through that returned slot.
4. Map-slot routine `0x10011080` hashes the key and calls `0x10004350`. If a
   node already exists, the branch at `0x100110f1` goes directly to
   `0x100111ad`, returning existing node `+0x0c`. Otherwise it allocates and
   inserts a node. Thus repeated registration under the same retained ID
   replaces the map's value: **last registration wins on this path**. The vector
   still contains both entries. This is not proof of which entry any UI lists,
   edits, or serializes first, nor of every legacy/import path's registration order.
5. Bucket finder `0x10004350` masks the hash to select a bucket, but compares
   the **full 32-bit key** against node `+8` at `0x1000437f` and `0x1000438b`.
   It follows node links on mismatch. A shared bucket alone is not a match.
   The hash is an indexing mechanism, not identity or authentication.

Together with the previous pass, the native chain is now traced through both
registration and resolution. A nonzero duplicate is not made unambiguous by
being a valid integer, and matching its hash does not independently establish
its identity. The evidence is pinned as instruction windows in
[`evidence.json`](../experiments/tuning-installers/evidence.json).

### Reset is observable, but universal reload safety is not proved

`0x10092ab0`–`0x10092b1f` walks the owner vector, dispatches each non-null
object's destructor, nulls its vector slot, resets the vector end, clears the
used-ID structure, and tail-calls `0x10011000` on the ID map. That map-clear
routine has two branches: one delegates to `0x10011e10` (not traced here), and
the other frees map nodes, restores sentinel links and resets its size.

This closes the question of whether an explicit object/index reset path exists.
It does **not** prove that every failed load, reload, cancellation or UI edit
calls it, that external references have been retired beforehand, or that the
skipped-pointer assignment found in the previous pass is reachable with stale
data. Those are separate lifecycle questions requiring caller-chain evidence.

## Comparison with GuzziOnBoard's pinned source

Source compared:
[`guzzionboard/maps.py`](https://github.com/ahardkore/GuzziOnBoard/blob/250a7e7ae45c628d358191cd272e2bfa76615edc/guzzionboard/maps.py).
This comparison is source-only; GuzziOnBoard code/tests were not executed or
changed by this pass.

- `_assign_item_ids` gives duplicate declared IDs distinguishable **editing
  identities**, using address/index suffixes. That fixes selection of individual
  items, but does not make a serialized `linkobjid` reference unambiguous.
- Final `resolve_links` constructs its axis target index with `setdefault`,
  choosing the **first** table with a normalized ID. `_table_by_norm_id` also
  returns the first matching table. This differs from the native registration
  map's last-wins rule for explicit nonzero duplicate IDs.
- In contrast, THAT-reference validation's `current_ids` and the intermediate
  cycle-check `by_id` are dictionary comprehensions, choosing the **last** table.
  Validation and later lookup can therefore refer to different objects when
  declared IDs collide. This is a source-derived consistency issue, not a
  reproduced wrong calibration, crash, or unsafe flash.
- Its duplicate-ID audit warns within each item kind. The native object map is
  populated across object kinds, so reference ambiguity should also be reviewed
  across kinds rather than assumed impossible from separate editing lists.

**Recommended producing-boundary repair for GuzziOnBoard:** resolve declared
reference IDs once into an index that preserves all candidates, separately from
stable editing IDs. Route axis linking, THAT validation, cycle checks and value
lookup through that owner. Reject an ambiguous reference with candidate IDs and
a meaningful reason, or expose a deliberately specified compatibility policy;
do not silently validate one object and evaluate another. Do not globally
reject unrelated duplicate items that remain independently addressable and are
not referenced. This recommendation is **not implemented in GuzziOnBoard** on
this REA-only branch, and changing to last-wins alone would not settle safety.

## Actual bundled-definition impact census

The pinned GuzziOnBoard commit's `guzzionboard/xdfs/` tree was downloaded from
GitHub's commit archive and inspected statically. The complete per-file SHA-256
inventory and result are in
[`xdf-id-evidence.json`](../experiments/tuning-installers/xdf-id-evidence.json).
The census uses the pinned source's `_normalise_id` policy, preserves raw ID
strings, and examines **top-level declared IDs plus nested axis `embedinfo`
references**, including cross-kind collisions. It does not execute either parser.

| Measure | Result |
| --- | ---: |
| XDF files examined | 128 |
| Files with duplicate normalized declared IDs | 1 |
| Duplicate ID groups | 1 |
| Axis references targeting duplicate declared IDs | 0 |

The one group is `honda/CBR1000RR_2012_US.xdf`, ID `0x3268`, with eight
`XDFTABLE` declarations titled `Cyl1` through `Cyl4` twice. This corroborates the
source comment explaining editing-ID suffixes. **No bundled axis-reference
failure from duplicate IDs was found by this census.** The consistency issue
above remains relevant to ambiguous user-supplied or future definitions, not
an established fault in these 128 files.

Limitations: the census does not parse equation references such as THAT, validate
geometry, reproduce native zero-ID allocation, emulate the native parser's
integer conversion, assess table semantics, or authorize image editing or
programming. Decimal and malformed strings remain distinguishable under the
stated source normalization; they are not silently treated as native numeric IDs.

## Fifth pass: selector type 1 is not a direct legend link

This pass traces the source-selection and formula-dispatch sub-question, not
the entire arithmetic engine or its numerical equivalence to another evaluator.
The same DLL identity constraints and static-only limits apply.

### Native dispatch and failure paths

The numeric accessor at `0x1009d510` first requires the unsigned requested
index to be below axis count `+0x240`. Its out-of-range branch records status
3, HRESULT `0x80004005`, and detail `0x6272`, returning the initialized zero
result. That is an error result, not evidence of a genuine zero breakpoint.

The type tests at `0x1009d55e`–`0x1009d579` behave as follows:

| Stored type | Traced selection |
| --- | --- |
| 0 | Call the axis' own-data helper at `0x1009caa0`. |
| 2 | Load resolved pointer `+0x5f0`, require object tag 8, then call `0x1008de30`. |
| 3 | Load resolved pointer `+0x5f0`, require object tag 7, then call `0x1008ddc0`. |
| 1 | Fall through to formula evaluation, **not** either linked-pointer branch. |
| Other values | Also fall through in this accessor; this is not evidence that arbitrary selector values are supported. |

For the type-1 path, the accessor supplies the descriptor at axis `+0x260`,
current index and caller context, and calls `0x1008b0e0` with `ecx` pointing to
the formula object at axis `+0x280`. The axis constructor initializes that
formula through `0x1008bf20` using the string `X` (string VA `0x100c5474`).
The evaluator walks compiled variable records, obtains variable values, and
calls `0x10033d10` for the resulting expression. For variable-source case zero,
`0x1008b2e8`–`0x1008b300` calls `0x10094fa0`, whose data-read path calls
`0x10031ad0` with the descriptor/context. Other variable-source cases can
perform independent object lookups. Consequently:

- An `embedinfo type="1" linkobjid="..."` does **not** make the type-1 numeric
  accessor read that linked object directly just because the attribute exists.
- This is not a claim that formulae can never reference another object through
  their variables, nor proof of every math operator, conversion or byte-order
  rule in the downstream read/evaluation helpers.
- Treating every `embedinfo` as a usable linked legend is not supported by the
  native dispatch. The formula result and its error context are separate facts.

The evaluator has a per-index bit guard at formula-object `+0x360`/`+0x364`.
A failed guard check routes to `0x1008b37a`, recording status 3, HRESULT
`0x80004005` and detail `0x61c2`. The common finalization path clears the bit
at `0x1008b3bb`. An ownerless-context path instead returns zero through
`0x1008b36d`–`0x1008b377`, bypassing that common finalization. Whether that
path is reachable in a real caller and whether its guard state is reset
elsewhere remain lifecycle questions; this pass does not claim a reproduced
sticky-guard defect or universal cleanup correctness.

### Selector corpus: presence is not linkage

The extended, schema-version-2 census rechecked all 128 pinned XDFs. It records
raw selector type, attribute presence/nonemptiness, and own-address attribute
presence separately. Counts are **declarations**, not decoded/usable axes:

| Type | `embedinfo` axes | Nonempty `linkobjid` | Without `linkobjid` attribute | Own address attribute | Both link and own address attributes |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 | 292 | 8 | 284 | 291 | 8 |
| 3 | 2,926 | 2,855 | 71 | 172 | 172 |
| Total | 3,218 | 2,863 | 355 | 463 | 180 |

All present link attributes in this particular corpus are nonempty. The tool
still distinguishes an empty attribute from an omitted one and preserves
missing, empty and unknown selector types, as separate fixture tests verify.

**Correction to the upstream research narrative:** 3,218 is the population of
`embedinfo` selectors, **not** 3,218 object links or alternative data sources.
Only 2,863 carry nonempty IDs. Eight type-1 axes with IDs are in
`moto_guzzi/P8_GuzziDiag_32k_V1.30.xdf`; the older notes report four under their parser-based audit, which this
structural census does not reproduce. Those counts should not be silently
substituted for one another. Of the 292 type-1 axes, 291
also declare their own address; that supports further formula/data comparison,
not a claim that any resulting label is physically calibrated or correct.

### GuzziOnBoard representation issue and scope of a repair

At the pinned `maps.py` baseline, `Axis.parse` retains `linkobjid` but drops
`embedinfo/@type`. `resolve_links` therefore associates a table target whenever
an ID is present, without retaining whether native numeric selection would
use it. `axis_labels` normally preserves the axis' own embedded values, so the
eight P8 type-1-plus-ID cases do **not** establish wrong displayed labels by
this fact alone. Their link provenance and hypothetical fallback semantics
nevertheless conflate distinct source modes. For the 355 selectors without
an ID, a link-only representation loses the selector entirely.

The producing-boundary repair is to preserve selector type, omission and raw
attributes on the axis model before resolving references. Type-specific
interpretation should then have one owner, shared by rendering, provenance,
validation and edits. Do not simply switch all selectors to link-first; do not
copy the native accessor's unknown-value fall-through as supported behavior.
This recommendation is **now implemented in GuzziOnBoard**: ``Axis`` keeps the
``<embedinfo>`` declaration verbatim (``selector_type`` is ``None`` when the
attribute is omitted, ``""`` when empty, otherwise as written; ``link_declared``
records whether ``linkobjid`` appeared at all; ``selector_attributes`` keeps the
raw pairs), and ``Axis.selector_mode`` is the single owner that reads it:
``native`` (``type="1"``), ``link`` (``type="3"`` with an id),
``link_without_id``, ``empty``, ``unknown`` or ``undeclared``.
``XdfFile.selector_provenance()`` exposes the declaration per table axis. The
rendered payload's legend keys are unchanged, so a definition that carries both
native data and a legend still keeps its own breakpoints. Tests in
``tests/test_axis_selector_modes.py`` pin the six modes and the bundled P8
corpus: 92 axes, 12 ``type="1"`` (eight of them also naming a legend), two
``type="3"`` links and 78 with no selector at all. The local census keeps its
corrected distinctions.

**Closed sub-question:** which numeric source-selection branch handles type 1,
and how many corpus declarations actually have link IDs. **Still open:** full
expression/read-helper semantics, error propagation through all callers, exact
GUI usage, missing-address behavior, and numerical/hardware validation.


## Reproduction and validation

See the experiment's [README](../experiments/tuning-installers/README.md) for
commands. The latest pass ran 25 tests: 17 installer/evidence regression tests and eight
census fixture tests. The fixture tests cover normalization with raw identity
preserved, cross-kind duplicates, nested-versus-top-level identity, XML entity
rejection, malformed/unsupported/oversized XML, empty census rejection, and file
provenance, selector/link separation and preservation of unknown selectors. Native anchors cover duplicate slot reuse, full-key comparisons,
registration call sites, the reset path, formula dispatch and guard paths. These are static regressions, not
runtime emulation. Both saved evidence inventories were regenerated and checked.

**Remaining:** native ID allocator limits/wraparound, every import/load/reload
path's ordering, external reference lifetime, full formula/read-helper semantics and the complete
UI consumer chain. Firmware identities, calibration integrity, physical ECU
fitment, power-loss recovery and controlled bench validation remain outside the
claims of this installer-only work.

### Current task cost observation

A completed fourth-pass installer evidence check took 2.607 s wall / 2.733 s
child CPU. The complete 128-file census check took 0.492 s wall / 0.492 s child
CPU. These used `perf_counter` and child CPU deltas from `getrusage` in an already
used workspace, so they are warm-workspace observations, not controlled cold
runs or repeated-sample estimates. The installer check now retains more evidence
than the third pass; no equivalent-work improvement is claimed. Peak
process-family memory and agent/client token usage were not measured for this
pass. The historical third-pass child RSS measurement must not be reused as a
measurement of the expanded fourth-pass workflow.

### Fifth-pass cost observation

After adding the formula windows and selector census, completed checks measured:

| Task | Run | Wall | Child CPU | Peak child RSS |
| --- | --- | ---: | ---: | ---: |
| Installer evidence check | first measured | 2.607 s | 2.733 s | 164,928 KiB |
| Installer evidence check | repeat | 2.478 s | 2.602 s | 164,076 KiB |
| 128-file selector census check | first measured | 0.454 s | 0.453 s | 25,824 KiB |
| 128-file selector census check | repeat | 0.484 s | 0.483 s | 25,792 KiB |

Each measurement used a fresh Python wrapper around one completed child command,
`perf_counter` and `RUSAGE_CHILDREN`. Inputs had already been read: these are not
controlled cold-cache runs. Peak child RSS is not an aggregate process-family
memory sample. Agent/client tokens and installation costs remain unmeasured.
The retained evidence grew in scope; no equivalent-work speedup is claimed.

## Sixth pass: raw storage reached by formula variables

Static evidence from the same SHA-pinned Free/RT `XDFEditor.dll` payloads
(see the inventory for complete hashes), not execution or numeric parity tests:

- `0x10031ad0–0x10031b75` calls the raw reader, tests descriptor flag
  `0x10000` at `0x10031af4`, then loads the returned bits with `movss` and
  converts float32 to double with `cvtps2pd` at `0x10031b08`. This is positive
  evidence for a float32 path, superseding any inference of absence from the
  upstream Q4 *scoped negative instruction sweep*. It does not establish
  float64 support, all callers' defaults, or finite-value validation.
- The integer path shifts right by descriptor `+0x0c` (start bit) before
  masking to width `+8`; flag bit 0 selects signed interpretation, with
  sign extension for widths 1–31. Unsigned conversion adds the indexed
  double constant at `0x100c8030`: `[0.0, 4294967296.0]`.
- `0x10031bc0–0x10031c71` initializes its result to zero and rejects null
  input, zero input length/width, invalid row/column, byte counts above four,
  and its end-address bounds check. These exits share a zero result, not an
  error-context status. Do **not** copy this ambiguity into application error
  handling. Overflow safety of address arithmetic is not proved.
- The byte count is `(width + startbit + 7) >> 3`. Caller flag bit 0 overrides
  the descriptor address; caller bit 2 bypasses the offset helper
  `0x100319a0–0x10031a84`. Byte swapping is called at `0x10031c5f` when
  descriptor bit 1 is clear, count exceeds one, and caller bit 1 is clear.
  The retained offset window contains stride/reversal logic, but no complete
  independent geometry reconstruction is claimed. Descriptor defaults are
  retained at `0x10031c80–0x10031cb8`.

At GuzziOnBoard baseline `250a7e7ae45c628d358191cd272e2bfa76615edc`,
`Embedded.parse` in `guzzionboard/maps.py` supports a float flag and accepts
32/64-bit float widths, but does not model `mmedstartbit`; integer widths are
restricted to 8/16/32. Thus nonzero start-bit definitions need explicit rejection
or a tested implementation, not silent interpretation as byte-aligned data.
Do not narrow float64 support based solely on this 32-bit native helper. Keep
GuzziOnBoard's bounds/nonfinite rejection rather than emulating native zero
returns. These are source-boundary recommendations, **not upstream patches**.

### Scope of impact and reproducibility

Census schema **3** now records exact raw attribute histograms per file and in
aggregate, keeping omission, empty text, and literal zero distinct. On the
same 128-file pinned corpus there are **16,023** `EMBEDDEDDATA` descriptors:

| Attribute | Raw values and counts |
| --- | --- |
| `mmedstartbit` | omitted 16,023 |
| `mmedelementsizebits` | `8`: 5,231; `16`: 10,736; `32`: 56 |
| `mmedtypeflags` | omitted: 6,300; `0x01`: 134; `0x02`: 6,700; `0x03`: 2,802; `0x04`: 58; `0x06`: 29 |

No descriptor declares a float flag or start bit in this corpus. The new
native evidence therefore closes a research uncertainty and exposes a parser
coverage boundary; it does **not** demonstrate an existing bundled-map failure.
The experiment adds four native windows, a decoded bias table, and two tests
(native instruction anchors and synthetic attribute/aggregation preservation).
All **27 tests pass**; neither Windows code nor ECU communication was executed.
Full formula semantics, general storage parity, write semantics, and hardware
validation remain open.
