# Buell/DDFI completion status and unsupported-read findings

**Latest disposition:** [deep source search and tuner reverse engineering](TUNING_BUELL_DEEP_SEARCH.md)
now accompany the [strict offline gate](TUNING_BUELL_OFFLINE_GATE.md):
**188 tests in 19 modules**, zero failures/errors, and one declared deferral for
the vendor assemblies the proprietary installer contains. The layout, definition,
database, map, compatibility, text-import and snapshot checks run without that
installer on a labelled synthetic payload rebuilt from pinned declarations.
See [the gate document](TUNING_BUELL_OFFLINE_GATE.md#proprietary-installer-stand-in).
The family's approval status, disclaimer included, is
[synthetic-offline only](TUNING_SYNTHETIC_APPROVAL.md).
Nineteen selected EcmSpy methods (5,642 IL instructions) are indexed; the
879-instruction host lookup is interpreted in a bounded model. 2,880 synthetic
formula comparisons and 2,286 probes over historical decoded axes pass.
Twenty-one historical text dumps with seven declared full-version labels decode
84 primary maps; one malformed dump and three identical malformed historical
XDF copies are rejected rather than repaired or padded. Text import is also
synthetic-tested against all 19 source layouts, normal and extended.

The restored baseline was 159 tests; prior 171/176/203 counts describe earlier
scopes, not current discovery. No tests were removed by these continuations.
The pinned reader malformed-frame findings and independent offline parser remain.
[Archive round-trip](TUNING_BUELL_ARCHIVE_READBACK.md) is integrated:
`guzzionboard/buell_archive.py` publishes and restores a local JSON archive
through the library, a CLI and two offline API actions, verifying the image
digest and page geometry and refusing every claim of a fresh acquisition.

This recovers actual tuner-side identity selection, setters, write framing and
lookup behavior. It does **not** recover executable ECU firmware: actual ECU
interpolation and calibration-integrity rules remain **unknown**. Seven historical
version declarations now have byte/geometry/map evidence, but physical applicability
is **not established**. Physical programming/recovery outcomes remain **unknown**,
not demonstrated failures. The entire validated tuning/provider family is not yet
complete, and no programming authorization is emitted.

**Integration handoff:** an [apply-tested 94-file GuzziOnBoard patch](../experiments/guzzionboard-integration/README.md)
now includes actual target decoder/import fixes, the completed shared Python/browser
zero-decimal correction, all Buell research dependencies/fixtures and a verified
147-input restoration recipe. Freshly applied target: 135 focused tests and the
188-test research gate pass (one declared vendor deferral). Full target suite: 2,187 pass, one existing missing
web-asset skip. Wheel/sdist build and 32 installed-wheel self-tests pass. This is
software handoff readiness pending human review, not physical programming readiness.

Earlier continuation sections below are chronological evidence records.

2026-12-07. **Repository-search update:** [public capture artifacts have now been
located and verified offline](BUELL_CAPTURE_REPOSITORY_SEARCH.md), including a
source-reported cross-tool BUEIB owner snapshot pair. Earlier blanket statements
that captures are unavailable are superseded. Source attribution and byte equality
do not independently establish physical identity, firmware completeness or recovery.

2026-12-07. **Not fully resolved.** This is a static installer investigation,
not a validated tuning implementation or a patched EcmSpy distribution. No
vendor code or ECU communication was executed. No GuzziOnBoard capability was
enabled or source changed. Further work needs external evidence, not promotion
of source-derived results to hardware claims.

See [layout and backup findings](TUNING_BUELL_LAYOUT_FINDINGS.md) and
[earlier transport/publication findings](TUNING_INSTALLER_FINDINGS.md#5-buell-eeprom-read-order-retries-and-publication-boundary).
The [machine-readable inventory](../experiments/tuning-installers/evidence.json)
pins all installers/payloads and selected method bodies, exception regions and IL.
New selections include Eeprom identity/unsupported-read methods, the serial
identity request, and the executable's unsupported-reader UI wrapper.
Offsets below are method-body offsets including header, not file offsets.

## 1. Identity is a version string and local catalog lookup, not authentication

`SerialLink.FetchEcmType`, token `0x0600002a`, RVA `0x2928`, initializes a
nine-byte request from field `0x04000024`, RVA `0x4b94`. The inventory now retains
that initializer's bytes and hash: `01 00 42 02 ff 02 56 03 e8`. The builder
replaces source/destination and recomputes XOR; the initializer is not a universal
wire request. It sets expected response length 26 at `0x0082` and calls the shared
`SendRequest` at `0x0092`. The `0x56` payload is the version query, not proof of
memory access or physical identity.

`Ecm.FetchEcmType`, token `0x0600012a`, RVA `0xf300`, calls that method and:

- Builds the short name from response indices **7..11**, exactly five characters
  (`0x00cb–0x00fd`).
- Builds the long name from indices **7..14**, exactly eight characters
  (`0x010e–0x0140`).
- Publishes those names and resolves DDFI type and category through local catalog
  queries using the short name (`0x0151–0x01d3`).

Those are binary-to-catalog selection facts, not manufacturer/model/market/HW
identification, calibration identity, or authenticated provenance. Distinct images
can share a five-character layout prefix. The inspected routine must not be used
as authority to collapse full version identity to that prefix.

At pinned GuzziOnBoard baseline `250a7e7ae45c628d358191cd272e2bfa76615edc`,
`buell_ddfi.run` checks printable version text and compares the full returned
version to the caller's expected version before a non-identify operation. Its
image layout selection then uses the five-character prefix. Preserve the full
comparison and its limitation: a matching self-reported string is not hardware
or calibration authentication.

## 2. Unsupported reading uses a selected template, not discovered full geometry

`Ecm.FetchUnsupportedEeprom`, token `0x0600012c`, RVA `0xfff8`, receives a selector
as argument 1. It selects `files.xml` by that name and reads `size` and `xsize`
(`0x0052–0x00a1`), allocating normal and extra arrays from those template values
(`0x00c8–0x00db`). It scans normal pages 1..255, starts with 16-byte blocks, and
uses response status `0x15` after a caught exception to reduce the block to one
byte or terminate a page/the scan (`0x01d9–0x02c5`).

This is not an independently established memory map. An invalid request can mean
an unsupported operation or transient/session problem, not necessarily an absent
memory region. The method reads the mutable shared response buffer in its catch;
this trace does not establish that it is a fresh, correlated reply in every
exception case. Its discovered page counters are not used to resize the allocated
arrays at publication: the constructor at `0x06b0–0x06c3` uses array lengths.
The computed size at `0x0617–0x069c` is logged, not compared with the template
before publication. If fewer bytes are accepted and the method otherwise reaches
publication, the fixed buffer can contain unfilled zero bytes. No claim is made
that this happened on an ECU.

The executable's wrapper calls it using `get_LinkedName`, confirming a selected
linked-name input, not automatic discovery of an unknown ECU's geometry.

## 3. Static bounds defect in unsupported page-zero acquisition

Let `L = xsize - size`, positive on entry to the extra-data branch.

| Operation | IL evidence |
| --- | --- |
| Allocate extra buffer of length L | `0x00d1–0x00db`: load locals 5 and 4, subtract, `newarr Byte`, store local D |
| Initialize extra offset to L | `0x0451–0x0456`: same subtraction, store local A |
| First successful copy | `0x05b6–0x05c8`: load array D, index A, response byte 7, `stelem.i1` |
| Decrement offset | Only later at `0x05d2–0x05d6` |

There is no intervening assignment to local A before that first store. Therefore,
**if the first extra-data request succeeds and reaches the copy**, the store uses
index L in an array of length L. That is out of bounds under managed array
semantics. If the request is rejected, other catch paths can end the scan instead;
this is not a claim that every invocation throws. There was no target execution
or hardware reproduction. The normal supported-reader path uses different
negative-relative-offset logic and is not implicated by this specific defect.

Do not fix this by blindly changing an index: the unsupported path's wire-offset
and template assumptions also need validation. It must not become a general
backup implementation based on this trace.

## 4. Cancellation can fall through to saving a previous EEPROM object

`EepromEditor.FetchUnsupportedEeprom`, token `0x06000140`, RVA `0x2056c` in
`ecmspy_mono.exe`, calls `Start`, obtains `get_LinkedName`, and calls the void
`Ecm.FetchUnsupportedEeprom` at `0x0045`. A normal return leaves to `0x0096`,
which immediately calls `get_FileName` and `WriteFile` (`0x0098–0x009d`). There is
no cancellation or freshness gate between them. A thrown exception instead
leaves the wrapper through its failure path.

In the underlying method, observed cancellation returns at `0x014a` and `0x0445`
set `_stopped` but bypass construction/assignment of the new `_eeprom` at
`0x06c3`. The preceding EEPROM object is not cleared by those branches. Thus,
**if an earlier EEPROM object remains**, the wrapper can save that earlier object
after a cancelled read. If none remains, the later write may fail; the trace does
not establish an unconditional success message. GUI scheduling and concrete
runtime reachability were not exercised.

This is separate from the supported read's publication guard and from the
minute-resolution backup filename collision reported earlier. Required ownership
rule: read completion, cancellation, partial data and freshness need distinct
results; only a newly completed, validated snapshot may be passed to persistence.
A void return and shared old object are not sufficient proof of success.

## 5. Full-family resolution ledger

All six requirements inherited from the pinned family inventory remain binding:

| Requirement | What is established here | Remaining blocker |
| --- | --- | --- |
| Exact ECU/image identity | Five/eight-character EcmSpy selection and full-version comparison in pinned GOB source | Attributable ECU HW/SW/calibration IDs and independently matched image pairs |
| Complete original/geometry | 19 selectors/13 internally consistent EEPROM layouts; read ordering and unsupported-path hazards | Full firmware versus EEPROM coverage, repeatable physical originals, delayed-reply/session behavior |
| Definition semantics | Selector populations, page layout/export ordering and shared XDF evidence | Exact image/XDF fixtures, map/axis/scaling/limit verification for each variant |
| Integrity/admission | Transport XOR and selected rejection handling | Calibration checksum/signature/authentication and applicable image boundaries; transport XOR is not this proof |
| Programming/recovery/readback | Source-only read, publication, persistence/cancellation findings | Corrected consumer integration, complete session/error/recovery behavior, independent readback and controlled bench evidence |
| Calibration validation | No measured calibration evidence | Qualified wideband/dyno, mechanical/drivability and applicable-law validation |

**A family is not resolved merely because these hazards are documented or its
analyzer tests pass.** No vendor binary was patched. No upstream runtime fix or
hardware conformance is claimed. Existing experimental EEPROM writes remain
separate from firmware flashing and must not inherit a readiness claim.

### Inputs needed to continue toward actual closure

1. Authorized original image captures, exact full version/HW/SW/ECU identifiers,
   read logs and the matching XDFs, with hashes and provenance. Do not send account
   credentials or assume the image is complete because its length matches a row.
2. A controlled validation environment and attributable evidence of repeated
   complete reads, error/cancellation behavior, independent readback and recovery.
3. Independently checkable integrity fixtures and qualified calibration evidence.

Without these, the honest result is **blocked**, not fully resolved. The installer
cannot supply observations of an ECU/bench that were never performed.

## Validation

All **45 tests pass**, including four new real-artifact regressions for the
identity template/slices, extra-buffer allocation/index def-use, template-sized
publication, and the UI cancellation/save control flow. Tests inspect IL and
metadata; they do not execute vendor code or emulate hardware. The saved
installer evidence matches fresh output; the three other inventories remain
unchanged and checked. Python compilation, local report links and whitespace
checks pass. The known resource-probe dnfile warning remains visible.

Fresh-wrapper installer inventory comparison on warm inputs/cache: wall 2.749 s,
CPU 2.873 s, peak child RSS 169,648 KiB (`wait4`). No equivalent-work baseline,
cold run or token measurement; process-family memory beyond this non-spawning
child is unmeasured. No performance improvement is claimed.

## Offline reference implementation: executable acceptance contract

The investigation now includes
[`buell_snapshot.py`](../experiments/tuning-installers/buell_snapshot.py), an
isolated **offline reference**, not an integrated reader, vendor patch or
programming provider. It derives layouts directly from the local installer using
the existing XML owner (`buell_layout.audit`); no second table of guessed sizes
is maintained. Its public CLI reads a bounded JSON capture document, writes only
a JSON report to stdout, and never opens a serial port or writes an image/backup.

Implemented acceptance rules:

- Exactly two explicitly complete passes with distinct capture IDs, both matching
  the caller's full expected version. Unknown layouts have no guessed fallback.
- Exactly one record for every declared page; no missing/extra/duplicate pages,
  short/long/null data, boolean page numbers, invalid hex, or silent zero filling.
- Full-page bytes are already in ascending **wire-address** order. The reference
  assembles normal pages by numeric page index, then page-zero extra bytes, with
  explicit file offsets. It does not reverse page-zero bytes or start indexing
  an extra buffer at its length.
- Both complete assembled images must agree byte-for-byte. Input record ordering
  cannot change serialization. SHA-256 is reported for the resulting bytes; it
  is **not** an ECU calibration checksum.
- A rejected call raises a tagged `SnapshotError`; the CLI emits a rejection code
  and exits 1. There is no shared previous-result slot or partial result to pass
  on as fresh success. Successful results are immutable bytes/tuples.
- Strict field sets and duplicate-JSON-key rejection avoid silently accepting a
  misspelled cancellation field or overwritten identity. Input is bounded to
  1 MiB as a local resource policy, not an ECU-format limit.

The implementation addresses these acceptance mistakes **only in the reference**.
It does not repair the corresponding EcmSpy paths or GuzziOnBoard runtime. There
is deliberately no file publisher: exclusive backup creation, truncation of
intentional exports, filesystem verification/durability and recovery remain
separate work, not silently claimed as solved.

### Reproduce without hardware

From the repository root with the analysis dependencies configured:

```sh
PYTHONPATH=_reference/tuning/python python3 experiments/tuning-installers/buell_snapshot.py \
  experiments/tuning-installers/fixtures/buell-capture.synthetic.json \
  --expected-version 'BUEGB TEST'
```

The bundled fixture is **synthetic**, not an ECU image. Its reproducible
[example report](../experiments/tuning-installers/buell-snapshot-example.json)
reports 1,202 bytes, page zero at file offset 1,198, and explicitly false
`identity_authenticated`, `full_firmware_proven`, and `programming_authorized`.
No binary is created. Capture IDs and `state` fields are caller claims: relabeling
an old capture cannot be detected, nor does a pair of equal files prove two
independent reads, freshness, authentic identity, absence of changing memory, or
safe programming. A real acquisition producer would need to own those facts.

Coverage now totals **58 tests**. Thirteen new tests exercise successful geometry,
cancellation/failure, full-version mismatch, unknown/missing/duplicate pages,
exact extra-data bounds, repeat disagreement/reused IDs, immutable prior results,
strict JSON/schema boundaries and the actual CLI with success/failure exit codes.
The CLI tests verify that no image output appears. The saved synthetic fixture
and report are compared to regenerated values. No physical runtime verification
is implied; the six-requirement ledger above remains open.

A fresh-wrapper completed CLI run on warm inputs/cache measured wall **0.542 s**,
CPU **0.541 s**, peak child RSS **58,476 KiB** (`wait4`). There is no equivalent-work
baseline, cold measurement or token-cost measurement; no performance improvement
is claimed and process-family memory beyond the non-spawning child is unmeasured.

## Real-capture validation continuation

The [runtime/extent findings](TUNING_BUELL_RUNTIME_FINDINGS.md) now validate the
published bytes rather than only cataloging them. The log-format classification
is corrected to complete addressed ECU reply frames (requests absent); 18,904
records across three files pass all selected framing/status/XOR checks. One
BUEIB timestamp reversal is retained. Six selected DDFI-3 scalar channels match
176 text rows exactly; legacy timebase and two temperature-rounding differences
are reported, not suppressed. EEPROM extra-region presence is now checked on
the real source fixtures without synthesizing missing bytes or identity.

Capture evidence schema 2 and new runtime evidence pin these results. Shared
installer XML extraction has one owner; scalar decoding requires a validated
record. All 74 tests pass, and the actual artifact/XML comparisons match their
saved evidence. These close limited offline format/decoder/extent questions;
the physical identity, integrity, firmware and recovery requirements above remain.

## User-authorized simulated-validation continuation

The [transaction simulation findings](TUNING_BUELL_SIMULATION_FINDINGS.md) add
24 software-only fault scenarios and pinned EcmSpy write/readback control flow.
The native `BurnDiffs` mismatch paths can reach its success message; this source
reporting defect must not be copied. The stricter local reference rejects ordinary
readback faults, cancellation and ambiguous completion without retry/rollback
fiction. A forged-observation case deliberately exposes a remaining authority
gap, rather than allowing a simulated pass to imply authentic persistent state.
All 89 tests pass. This satisfies the described model-level fault checks, not
physical behavior, a vendor/upstream patch, calibration-integrity recovery or
complete family support. Those distinctions remain explicit in the gap ledger.

## Offline image-admission continuation

The [import findings](TUNING_BUELL_IMPORT_FINDINGS.md) pin a further producing-boundary
hazard: binary import discards the actual stream-read count; text import narrows
an Int16 hex token to a byte without a range guard. A bounded read-only offline
reference now accumulates partial stream reads and rejects truncation/excess or
late read failure. The real 1,210-byte owner fixture passes that caller-selected
extent; the 1,206-byte fixture is rejected for that extent without padding.
All 101 tests pass. This closes the stated reference completeness checks, not
vendor fixes, calibration-integrity discovery or authenticated ECU admission.

## Research definition applicability continuation

The [definition findings](TUNING_BUELL_DEFINITION_FINDINGS.md) compare all 13 pinned
Buell research XDFs against current installer resources: 52 primary maps and 156
axis/table storage declarations. Address/width/storage/affine and table dimension/
stride comparisons agree; four B3R3D `elements=1` declarations conflict with the
180/320-cell maps. The saved evidence preserves these failures. Padded fuel rows
are explicit, not flattened into contiguous cells. All 111 tests pass, including
malformed/unsupported-profile rejection and the actual comparison CLI. This is
cross-source consistency with an identified ambiguity, not independent physical
semantics, a vendor correction or editing/programming readiness.

## Map-consumer and cached-image continuation

The [map findings](TUNING_BUELL_MAP_FINDINGS.md) resolve the B3R3D count conflict's
effect for `Map.Populate3DByteMap(DataSet, byte[])`: it recomputes map cells from
rows × columns, copies columns bytes and advances columns + skip. Axis word
assembly is unsigned little-endian; display reversal follows endpoints. The
separate MapFile overload instead indexes the X endpoint with rows − 1, a static
dimension mismatch with model-only counterexamples. No vendor code was executed.

Four verified cached images yield 16 map observations. Twelve maps have strict
axes and a reference-normalized result; four BUE2D maps contain non-strict/mixed
RPM axes and retain no guessed normalization. Source-database equality, not
length alone, authorizes the BUE2D/B3R2D definition alias. Tests total 125. These
close specific source/observation questions, not inactive-bin semantics,
full-version applicability, safe editability or physical calibration validation.

## Pinned EcmDroid database continuation

The [database findings](TUNING_BUELL_DATABASE_FINDINGS.md) add 228 map/axis row
comparisons across all 19 selectors. The database counts support 180/320 cells
for BUE3D/B3R3D, unlike installer `elements=1`; offsets/shapes/strides agree.
Twelve B2RIB identity-only comparisons retain different source-local IDs rather
than equating them with storage incompatibility. BUE2D declarations retain the
same 14/20 RPM-bin counts, supplying no authority to trim zero entries. The four
ambiguous real-map normalizations therefore remain unavailable. All 135 tests
pass; all ten evidence checks match after restoring missing ignored caches.
This is source-lineage corroboration, not independent physical confirmation or
a recovered inactive-bin rule, checksum algorithm, vendor patch or readiness claim.

## Capture-backed offline workflow

The [capture replay continuation](TUNING_BUELL_CAPTURE_REPLAY.md) adds an executable offline
import/snapshot/temporary-publication/readback workflow with pinned historical
bytes and injected faults. Three complete artifacts round-trip; the 1,206-byte
BUEIB fixture rejects without padding. All 180 tests pass. Generated passes are
simulated copies, not independent acquisitions; physical validation is excluded.
Missing integrity, applicability and recovery specifications remain explicit
implementation blockers, not silently waived validation.

## Repository-backed Buell gap continuation

The [source-boundary continuation](TUNING_BUELL_REPOSITORY_GAPS.md) verifies 26 selected blobs
from five pinned repositories. Two reviewed, hash-pinned XB12X Python methods
run only against in-memory stubs: short-reply zero filling, a 17-byte chunk
overshoot and safe-range verification promoted to full-image session state are
reproduced. A separate source-derived model illustrates mixed-generation reads
with unchanged reported version; it is not an upstream Rust runtime reproduction.
Full-version session guards and differing page-zero policies are retained.
All 203 tests pass. No source application/module, serial port, vendor binary or
ECU operation was executed; no upstream patch or physical recovery is claimed.

## Executable offline compatibility continuation

The [compatibility workflow](TUNING_BUELL_COMPATIBILITY.md) combines explicit image extent,
source/XDF storage comparisons and lossless map display into a read-only CLI.
An optional same-extent candidate diff distinguishes cells, axes, row padding
and changes outside selected maps. It neither exports an image nor approves edits.
Four pinned real-image assessments and all 13 research definitions are covered;
B3R3D declaration conflicts remain blocked. All 215 tests pass, including 12 new
compatibility tests. Build/programming authority remains false, and no application
integration, upstream patch or physical validation was added.

## Candidate structural review (compatibility schema 2)

The [offline compatibility workflow](TUNING_BUELL_COMPATIBILITY.md) now reports original and
candidate display results separately, including candidate mixed/duplicate axes,
padding and out-of-map review flags. Complete owner joins replace truncating
comparisons. Four historical-image/synthetic-candidate assessments are retained;
220 tests pass, including 17 compatibility tests. A candidate result is structural
only: no edit, tuning-build or programming authority is granted.
