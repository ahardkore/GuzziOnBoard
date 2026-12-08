# Static tuning-installer evidence

**Current Honda status:** [offline gate and completion ledger](../../docs/TUNING_A01_COMPLETION_STATUS.md).
The gate passes **175 tests with no skips**, including original and checked host
transports, unified target programming and injected persistence cuts. This is not
physical ECU readiness or complete device emulation.

```sh
python3 experiments/tuning-installers/honda_offline_gate.py
```

The gate defaults to JSON on stdout; explicit `--output PATH` authorizes writing
that local report. It does not open a device and refuses to overwrite indexed
input evidence or Python source. See [gate policy](../../docs/TUNING_HONDA_OFFLINE_GATE.md).

Research companion to [the findings](../../docs/TUNING_INSTALLER_FINDINGS.md).

**Explicit local-write exception:** `buell_archive.py` is the POSIX archive
reference (no CLI) behind the application's implementation,
`guzzionboard/buell_archive.py`, which adds `encode`/`decode`/`publish`/`restore`,
a CLI and offline API actions with the same bounds. An explicit function call
writes a validated snapshot JSON archive into a caller-selected existing directory. Its tests use
only synthetic captures and temporary directories. It does not write an ECU or
export a raw programming binary. See the [archive boundaries](../../docs/TUNING_BUELL_ARCHIVE_FINDINGS.md)
before using it. Other analyzer read-only claims below remain scoped to those
analyzers; they are not a claim that this archive module performs no local writes.

This is an isolated experiment, not a new REA runtime dependency or integrated
provider. It reads the five existing repository-root installers, decompresses
Inno payloads in memory, parses PE/CLR structures, and disassembles narrowly
selected native axis-accessor windows. It never executes target
code, imports target assemblies, contacts the observed downloader URL, or
writes extracted files. Filenames from archives remain JSON data, not output
paths. Full selected managed-method disassembly is opt-in; the small native windows
are always included so their branch evidence is available inline.

## Reproduce

Run from the REA root with Python 3.11 (the version used for this pass):

```sh
python3 -m venv .venv/tuning-installers
.venv/tuning-installers/bin/python -m pip install -r experiments/tuning-installers/requirements.txt
.venv/tuning-installers/bin/python -m unittest discover -s experiments/tuning-installers -v
.venv/tuning-installers/bin/python experiments/tuning-installers/audit.py --check experiments/tuning-installers/evidence.json
```

Generate a candidate inventory or inspect all selected IL instructions without
overwriting the checked evidence:

```sh
mkdir -p _reference/tuning
.venv/tuning-installers/bin/python experiments/tuning-installers/audit.py > _reference/tuning/candidate.json
.venv/tuning-installers/bin/python experiments/tuning-installers/audit.py --disassemble > _reference/tuning/selected-il.json
```

Compare and review before replacing `evidence.json`. `--root PATH` selects a
local input directory; it does not download missing files. Missing files,
parse failures, and failed payload checksums are errors, not empty inventories.
`--check` compares the entire parsed JSON document and exits nonzero for changed
inputs or evidence. Do not combine `--check` with `--disassemble` against the
compact inventory: its instruction coverage intentionally differs.

The six direct Python dependencies are pinned in `requirements.txt`;
transitive dependencies are not a fully locked environment. The committed
manifest and checks detect output changes. Payload hashes pin the analyzed
bytes, not publisher identity, license, suitability, or completeness of a tuning
workflow. Native `.text` hashes cover raw section contents, not runtime behavior.
The managed ledger intentionally selects only qualified type/method pairs in
`METHODS` and checks their multiplicities, including overloads. Missing or
ambiguous required method/payload owners are errors. This is not a claim that
every assembly method was analyzed. Schema version 2 includes whole selected
method-body SHA-256, header/code sizes and exception regions; these cover
branches omitted from the compact call/string ledger. Exception regions use
IL-code-relative coordinates; instruction offsets include the method header.

`native_axis.py` decodes instruction-aligned windows in the pinned x86
`XDFEditor.dll`, recording window digests, instructions, a dispatch table and
reader/writer attribute strings, and RTTI/vtable ownership. The resolver windows
cover stored-ID lookup, null/missing-owner branches, parent axis dispatch,
registration/reset, formula selection and selected evaluator guard/error paths.
It rejects incomplete instruction coverage and refuses version-specific labels
unless the complete DLL SHA-256 matches an analyzed Free/RT payload. Matching
x86 machine and image base alone is not treated as version identity.
These windows establish specific branches, not universal UI behavior or
whole-image absence of alternative consumers.

## Safety and bounds

Use these scripts on the known local research inputs only. Third-party PE and
archive parsers run in this Python process. Decompression is in memory, one
payload at a time (with parser-internal archive caching); no claim of adversarial
archive containment, CPU/memory limits, or cancellation support is made. This
experiment must not be exposed as an untrusted upload handler. Keep binaries,
virtual environments, and full disassembly under ignored locations; do not
commit them or proprietary application captures.

## Optional pinned GuzziOnBoard XDF corpus census

`xdf_id_census.py` reads local XDF files only; it does not download, execute or
modify GuzziOnBoard. It inventories top-level declared IDs and nested axis links,
normalizing references according to the documented baseline while preserving
raw strings. Census schema version 2 also groups raw selector types and counts
link-attribute presence/nonemptiness and own-address attribute presence. An
`embedinfo` element without a link ID remains a selector, not a fabricated link.
Missing, empty and unknown types stay distinct; these counts do not assert
native selector semantics, readable data, or valid target resolution. It is not an XDF renderer, equation evaluator, or flash validator.
XML entities are refused, files have the compared reader's 8 MiB ceiling, and
malformed/unsupported XML or an empty input tree fails rather than silently
reducing coverage. This is still an isolated local research tool, not an upload
service or a claim of full hostile-input resource containment.

The checked census used `guzzionboard/xdfs/` from commit
`250a7e7ae45c628d358191cd272e2bfa76615edc` of
[ahardkore/GuzziOnBoard](https://github.com/ahardkore/GuzziOnBoard/tree/250a7e7ae45c628d358191cd272e2bfa76615edc/guzzionboard/xdfs).
Obtain that exact snapshot into an ignored local directory, then run (substitute
your actual snapshot directory):

```sh
.venv/tuning-installers/bin/python experiments/tuning-installers/xdf_id_census.py \
  _reference/tuning/gob-snapshot/GuzziOnBoard-250a7e7ae45c628d358191cd272e2bfa76615edc/guzzionboard/xdfs \
  --check experiments/tuning-installers/xdf-id-evidence.json
```

The script makes no revision claim just from a directory name: the saved census
pins every file by relative path, size and hash. Keep foreign source snapshots
and binaries out of Git. The original census fixture tests did not require the snapshot. The later
definition/map tests in the complete suite do require this exact source snapshot
and the pinned capture cache described below. Fixture-test success alone does
not establish corpus coverage. See the
[ID-resolution report](../../docs/TUNING_ID_RESOLUTION_FINDINGS.md) for findings
and the distinction between native registration order and current bundled impact.

Sixth pass: the native inventory also retains raw conversion, bounded storage
reader, offset, and descriptor-default windows plus the unsigned-double bias
table. The XDF census is now schema 3 and adds exact raw storage-attribute
histograms without conflating omitted/empty/zero values. Tests total 27; native
anchors are static evidence, not execution or full numerical-parity tests. See
the sixth-pass detailed findings for corpus impact and remaining limits.

Seventh pass: [IAW 15M family disposition](../../docs/TUNING_15M_FAMILY_FINDINGS.md).
Installer evidence schema 3 includes selected managed signatures/parameter names,
P/Invoke signatures/declared stdcall flags, and complete instructions for the
selected Rexxer checksum/resource methods. `PWGResources.dll` is now a required
coverage owner. The two added tests trace selector 3 and dependency-download/
publication anchors (29 total). No service download or target execution occurs.

### Rexxer embedded-resource follow-up

```sh
.venv/tuning-installers/bin/python experiments/tuning-installers/resource_probe.py --check experiments/tuning-installers/resource-evidence.json
```

This independent schema-1 census accounts for all 39 emitted archive entries and
93 embedded CLR resource spans, including auxiliary entries omitted from the
installed-payload inventory. It hashes raw bytes and scans bounded DOS/PE header
candidates without object deserialization, recursive decompression, or target
execution. It is not an absence proof for arbitrary encoded native code. dnfile's
compressed-integer warning on this corpus remains visible; see the family report.
The experiment now has 32 passing tests. This follow-up did not recover Cktrl.dll.

### Buell/DDFI layout and backup follow-up

The [Buell report](../../docs/TUNING_BUELL_LAYOUT_FINDINGS.md) traces the XML
producer and export/backup chain. `buell_layout.py` reads XML directly from the
installer, preserves raw selectors separately from referenced databases, checks
normal/extended sums, and optionally compares the exact ordered page tuples to a
Python literal without importing or executing that source.

To reproduce the saved comparison (the baseline is a read-only external input):

```sh
mkdir -p _reference/tuning
gh api 'repos/ahardkore/GuzziOnBoard/contents/guzzionboard/buell_ddfi.py?ref=250a7e7ae45c628d358191cd272e2bfa76615edc' --jq .content | base64 -d > _reference/tuning/buell_ddfi.py
.venv/tuning-installers/bin/python experiments/tuning-installers/buell_layout.py --baseline _reference/tuning/buell_ddfi.py --check experiments/tuning-installers/buell-layout-evidence.json
```

Without `--baseline`, the tool reports only the installer geometry (and will not
match the saved inventory that includes comparison results). Structural input
errors fail; inconsistent declared totals remain explicit `issues` records.
Do not interpret successful parsing or an equal inventory as ECU backup validity.
Coverage totals 41 tests. Existing method/PInvoke evidence schema remains 3,
with additional selected Eeprom methods and their full instruction bodies.

### Buell identity and unsupported-reader continuation

The [completion ledger](../../docs/TUNING_BUELL_COMPLETION_STATUS.md) distinguishes
closed static questions from required physical/image evidence. The installer audit
now requires `ecmspy_mono.exe` and preserves its selected unsupported-reader UI
wrapper, the underlying Eeprom methods and serial identity method in full IL.
The serial method's nine-byte field initializer is separately hashed with its
field token/RVA, before runtime address and XOR substitution. Four additional
real-artifact tests bring the total to 45; they inspect code and do not execute
vendor binaries. Extra-data bounds and stale-object-on-cancel findings remain
source diagnoses, not patches or proof of hardware behavior.

### Offline Buell snapshot acceptance reference

```sh
.venv/tuning-installers/bin/python experiments/tuning-installers/buell_snapshot.py \
  experiments/tuning-installers/fixtures/buell-capture.synthetic.json \
  --expected-version 'BUEGB TEST'
```

This derives layouts from the local EcmSpy installer (`--root` can select the
installer directory), validates two explicitly complete full-page passes, and
prints only a digest/region report. It does **not** write a binary or communicate
with an ECU. Capture schema 1 contains `passes`, each with `capture_id`, full
`version`, `state: "complete"`, and `pages` records (`page`, `data_hex`). The
[fixture](fixtures/buell-capture.synthetic.json) is synthetic; the
[expected report](buell-snapshot-example.json) is test-checked. JSON errors and
acceptance failures exit nonzero. No unknown-layout fallback or zero filling is
allowed. Failed/cancelled passes cannot return a previous snapshot.

See the [completion ledger](../../docs/TUNING_BUELL_COMPLETION_STATUS.md#offline-reference-implementation-executable-acceptance-contract)
for limitations: caller claims cannot prove independent acquisition or freshness,
and this prototype fixes neither vendor code nor an upstream runtime. Coverage
now totals 58 tests, including actual offline CLI success/rejection checks.

### Public-repository capture search

The [capture search report](../../docs/BUELL_CAPTURE_REPOSITORY_SEARCH.md) and
[`buell-capture-search.json`](buell-capture-search.json) record 34 pinned trees,
35 query outcomes and 58 fetched source/fixture artifacts. The raw third-party
bytes are deliberately **not vendored**. In particular, the public XBTune owner
README labels its calibration private; review reuse/privacy/license restrictions
before copying or redistributing it. SHA-256 is not an ECU integrity algorithm.

With the authorized local research cache from this search:

```sh
python3 experiments/tuning-installers/buell_capture_audit.py \
  --cache _reference/tuning/buell-search/downloads \
  --check experiments/tuning-installers/buell-capture-evidence.json
```

To reconstruct a cache, retrieve each catalog artifact through GitHub's Git Blob
API, `gh api repos/{repository}/git/blobs/{git_blob_sha1}`, base64-decode `content`,
and save at `{cache}/{repository}/{path}`. Fetch metadata/bytes only; do not run
repository scripts, open the downloaded HTML as an application, or execute any
binary. The offline audit verifies Git blob identity, size and SHA-256 before
performing its comparisons. Keep this cache under ignored `_reference/`.
Missing or changed cached artifacts fail rather than being silently skipped.

`buell_capture_audit.py` makes no network calls and runs no target code. It checks
owner-pair equality/CRC, mirrored and prefix-derived fixtures, record extents and
CSV widths, and the standalone viewer's definition-data substitution. Equal
captures and aligned logs do not prove independence, authenticity, full firmware
or recovery. See the search catalog's error/limit records before making absence
claims. Tests now total 63; downloaded-artifact checks are separately reproducible.

### Buell real-capture runtime and extent validation

The [runtime findings](../../docs/TUNING_BUELL_RUNTIME_FINDINGS.md) correct the
initial payload-only log description: these logs contain complete ECU reply
frames, but no corresponding host requests. Capture evidence is now **schema 2**,
with frame width/check results and timestamp anomalies rather than payload-only
extent counters. `buell_runtime.py` owns record/frame interpretation; scalar
consumers accept a validated record, not an arbitrary byte buffer.

```sh
.venv/tuning-installers/bin/python experiments/tuning-installers/buell_runtime_check.py \
  --cache _reference/tuning/buell-search/downloads \
  --check experiments/tuning-installers/buell-runtime-evidence.json
```

This hash-verifies six cached artifacts and extracts installer XML using the same
owner as the layout auditor. It reports normal-only/extended EEPROM regions,
compares eight DDFI-3 scalar exports to 176 historical MSL rows, and preserves
observed timing/rounding mismatches. It neither pads missing extra data nor
changes scaling to force legacy text agreement. The existing layout inventory
is unchanged by extraction-owner reuse. Coverage now totals 74 tests; actual
cached-data checks are separate from synthetic tests. No upstream runtime or
physical ECU validation is claimed.

### Buell transaction-state fault simulation

```sh
.venv/tuning-installers/bin/python experiments/tuning-installers/buell_transaction_sim.py \
  --check experiments/tuning-installers/buell-transaction-simulation.json
```

This is a **software-only state model**, not a physical ECU emulator or transport
provider. It writes only a JSON report to stdout: 24 synthetic scenarios, explicit
attempted/confirmed offsets and one forged-observation counterexample. It exposes
no serial/socket adapter or ECU-writing command and performs no automatic retries
or recovery. See the [findings](../../docs/TUNING_BUELL_SIMULATION_FINDINGS.md) for
assumptions, remaining gaps and new pinned EcmSpy mismatch-to-success branches.
The installer audit additionally retains `BurnDiffs`, both `BurnByte` and
`SendBytes` overloads, and `FetchByte`; it never executes them. Tests now total 89.
Simulation results do not establish real-controller identity, timing, power-loss
recovery, image integrity or calibration safety.

### Offline image read completeness

`buell_image_read.py IMAGE --expected-size N` opens only a caller-selected local
file read-only and reports its exact selected extent and SHA-256 to stdout.
It accumulates short reads, rejects missing/excess bytes and never fills gaps
with zeros. The expected size is caller supplied, capped at 65,536 by local
resource policy, not an ECU geometry or integrity assertion. No image writer or
physical adapter exists. See the [import findings](../../docs/TUNING_BUELL_IMPORT_FINDINGS.md)
for the pinned vendor discarded-read-count and text narrowing hazards, CLI
examples and limitations. The suite now has 101 tests; installer evidence also
retains `Ecm.ReadFile`, `EepromFile.ReadBinary` and `ReadText`.

### Research XDF storage/affine declaration comparison

```sh
PYTHONPATH=_reference/tuning/python python3 experiments/tuning-installers/buell_definition_check.py \
  _reference/tuning/gob-snapshot/GuzziOnBoard-250a7e7ae45c628d358191cd272e2bfa76615edc/guzzionboard/xdfs/buell \
  --check experiments/tuning-installers/buell-definition-evidence.json
```

The narrow-profile comparator reuses the installer XML owner, examining 13 XDFs,
52 tables and 156 axes. Four B3R3D source `elements` conflicts are retained, not
repaired. `--check` proves evidence reproducibility, not zero conflicts. Storage
and last-cell ends are separate to preserve padded fuel rows. This is not a
general XDF interpreter, physical map validation or editing authorization. See
[definition findings](../../docs/TUNING_BUELL_DEFINITION_FINDINGS.md). Tests total 111.

### Source-scoped map observations

```sh
PYTHONPATH=_reference/tuning/python python3 experiments/tuning-installers/buell_map_check.py \
  _reference/tuning/gob-snapshot/GuzziOnBoard-250a7e7ae45c628d358191cd272e2bfa76615edc/guzzionboard/xdfs/buell \
  --cache _reference/tuning/buell-search/downloads \
  --check experiments/tuning-installers/buell-map-evidence.json
```

Four hash-verified cached artifacts yield 16 map observations. In current schema
2, all 16 have lossless display normalization: four BUE2D maps have repeated
monotonic RPM knots, not mixed order. Normalization moves all cells and original
file offsets together without trimming repeats. Interpolation remains unauthorized. Padding
is not a cell. The report omits raw owner map/axis arrays. Aliases must select the
same installer database, not merely equal lengths. The [consumer/map findings](../../docs/TUNING_BUELL_MAP_FINDINGS.md)
also trace the primary map's rows-times-columns count and a separate MapFile
X-endpoint dimension mismatch. No writer or programming authority is introduced.
Tests now total 125; all nine saved evidence outputs are reproducible.

### EcmDroid database declaration cross-check

`buell-db-inputs.json` is a supplementary one-artifact manifest for the pinned
`ecmdroid.db.gz`, using the same artifact-entry fields and cache layout as the
58-artifact capture catalog. Reconstruct it using the Git Blob API procedure
above; do not modify the historical catalog or execute/install the database.
The complete test suite now needs both manifests' cached bytes plus the pinned
GuzziOnBoard source snapshot and the local root installers. Ignored reference
caches may need reconstruction in a fresh workspace.

```sh
.venv/tuning-installers/bin/python experiments/tuning-installers/buell_database_check.py \
  --cache _reference/tuning/buell-search/downloads \
  --check experiments/tuning-installers/buell-database-evidence.json
```

The analyzer bounds gzip expansion and queries an in-memory, query-only SQLite
copy using fixed SQL. It compares 228 primary-map/axis rows across 19 selectors.
Eight count differences (BUE3D/B3R3D aliases) remain separate from twelve B2RIB
source-local-ID-only differences. The database agrees with rows × columns for
the former; BUE2D axis counts remain 14/20, not evidence for trimming zero bins.
See the [database findings](../../docs/TUNING_BUELL_DATABASE_FINDINGS.md).
Tests total 135; ten saved evidence outputs match. This is not independent
physical confirmation, a hostile-database containment service or programming
admission. No image or database file is written by the analyzer.


### BUE2D display-order resolution (current map schema 2)

The old combined repeated/mixed-axis classification was removed at its producing
boundary. Weakly monotonic axes can be reversed losslessly for display while
retaining all bins/cells/offsets; genuinely mixed-order axes still reject. The
report separately records the strict-axis interpolation precondition and leaves
interpolation/programming authorization false. See the
[resolution and regression evidence](../../docs/TUNING_BUELL_AXIS_RESOLUTION.md).
All 16 examined real maps now normalize for display without guessing active
counts. All 139 tests pass, including 120 small synthetic axis sequences and
byte-address checks for every normalized real map cell. All ten saved outputs
match regeneration. This closes the reference display issue, not physical tuning
readiness or unknown checksum/active-bin semantics.


### Local snapshot archive reference (current tests: 160)

`buell_archive.publish` reuses snapshot admission and complete-read owners. It
writes a bounded JSON envelope only when explicitly called with an existing local
directory and `.snapshot.json` basename. Exclusive hard-link publication never
replaces a destination; pending-name ownership, published-content comparison,
file/directory sync acknowledgement, cancellation and cleanup remain separate.
Ambiguous mutation errors are not treated as proof that nothing was published.
No CLI/provider integration or automatic cleanup retry/rollback is included.

```sh
.venv/tuning-installers/bin/python -m unittest discover \
  -s experiments/tuning-installers -p test_buell_archive.py -v
```

The 21 new tests use synthetic archives on the local filesystem plus injected
faults, not physical power failure. POSIX/cooperative-directory assumptions and
remaining recovery/close-error limitations are documented in the
[archive findings](../../docs/TUNING_BUELL_ARCHIVE_FINDINGS.md). All 160 tests pass;
ten existing evidence outputs remain unchanged and reproducible.


### Strict read-only archive decoder (current tests: 176)

`buell_archive.decode(complete_bytes, expected_version, inventory)` checks schema,
full version, source-layout digest, exact regions/extent, hex bytes and SHA-256.
It rejects authority claims and returns a distinct historical archive result,
never two fabricated acquisition passes. A valid unkeyed hash does not prove
identity or freshness. See the [round-trip findings](../../docs/TUNING_BUELL_ARCHIVE_READBACK.md).

Snapshot assembly and decoding share `snapshot_layout`, ID grammar and strict
JSON parsing. Pure consumers no longer eagerly import installer-analysis code;
the snapshot CLI still derives its inventory through the original owner. The
following 37 archive tests need only stdlib Python and saved synthetic inputs:

```sh
python3 -S -m unittest discover -s experiments/tuning-installers \
  -p 'test_buell_archive*.py' -q
```

All 176 full-suite tests pass with pinned dependencies/reference inputs restored.
The ten saved evidence checks remain unchanged. Readback is not a recovery retry,
physical restore workflow, authentication mechanism or programming admission.

## Capture-backed offline workflow

The [capture replay continuation](../../docs/TUNING_BUELL_CAPTURE_REPLAY.md) adds an executable offline
import/snapshot/temporary-publication/readback workflow with pinned historical
bytes and injected faults. Three complete artifacts round-trip; the 1,206-byte
BUEIB fixture rejects without padding. All 180 tests pass. Generated passes are
simulated copies, not independent acquisitions; physical validation is excluded.
Missing integrity, applicability and recovery specifications remain explicit
implementation blockers, not silently waived validation.

## Marelli family continuation

The [offline continuation](../../docs/TUNING_MARELLI_OFFLINE_CONTINUATION.md) adds 71 synthetic model scenarios
across existing 15x, 5x, 7SM and MIUG3 checksum routines, plus a pinned AST-based
ELM metadata comparison for 11MP/MIUG4. All 188 tests pass. Rexxer dependency
absence is not generalized to other checksum sources; protocol-6 description
contradictions are retained without enabling or claiming actual ECU transport.
Only reviewed hash-pinned Python research checksum code executes; vendor and ECU
code do not. No source family is declared universally exhausted or operational.

## Repository evidence continuation

The [targeted repository search](../../docs/TUNING_MARELLI_REPOSITORY_SEARCH.md) pins seven repository heads
and 20 selected blobs. It adds 16,554 source-reported diagnostic exchanges,
explicit 5AM synthesized-region accounting and STP 33 implementation corroboration.
All 195 tests pass. Shared lineage, unknown ECU identity and missing memory/recovery
evidence remain explicit; no downloaded source or ECU operation was executed
in this search pass.

## Repository-backed Buell gap continuation

The [source-boundary continuation](../../docs/TUNING_BUELL_REPOSITORY_GAPS.md) verifies 26 selected blobs
from five pinned repositories. Two reviewed, hash-pinned XB12X Python methods
run only against in-memory stubs: short-reply zero filling, a 17-byte chunk
overshoot and safe-range verification promoted to full-image session state are
reproduced. A separate source-derived model illustrates mixed-generation reads
with unchanged reported version; it is not an upstream Rust runtime reproduction.
Full-version session guards and differing page-zero policies are retained.
All 203 tests pass. No source application/module, serial port, vendor binary or
ECU operation was executed; no upstream patch or physical recovery is claimed.

## Executable offline compatibility continuation

The [compatibility workflow](../../docs/TUNING_BUELL_COMPATIBILITY.md) combines explicit image extent,
source/XDF storage comparisons and lossless map display into a read-only CLI.
An optional same-extent candidate diff distinguishes cells, axes, row padding
and changes outside selected maps. It neither exports an image nor approves edits.
Four pinned real-image assessments and all 13 research definitions are covered;
B3R3D declaration conflicts remain blocked. All 215 tests pass, including 12 new
compatibility tests. Build/programming authority remains false, and no application
integration, upstream patch or physical validation was added.

## Candidate structural review (compatibility schema 2)

The [offline compatibility workflow](../../docs/TUNING_BUELL_COMPATIBILITY.md) now reports original and
candidate display results separately, including candidate mixed/duplicate axes,
padding and out-of-map review flags. Complete owner joins replace truncating
comparisons. Four historical-image/synthetic-candidate assessments are retained;
220 tests pass, including 17 compatibility tests. A candidate result is structural
only: no edit, tuning-build or programming authority is granted.

### Multi-family pinned research continuation

[Honda/Suzuki/Kawasaki/Yamaha research](../../docs/TUNING_MULTIFAMILY_RESEARCH.md)
adds 17 recorded repository queries, 11 pinned trees, 41 verified blobs, ten
historical Honda-image observations and Honda/Suzuki capture checks. Reproduce
with `python multifamily_check.py` (or `--fetch` for absent pinned inputs).
No upstream transport execution or application integration; remaining tuning,
programming and recovery gaps are explicit. The isolated suite now has 233 tests.

### Focused Honda A01 offline closure

[Honda A01 closure audit](../../docs/TUNING_HONDA_A01_CLOSURE.md) exercises the
actual pinned XDF editor, tuning planner and checksum provider on the historical
A01 image. All 39 tables render; 216 endpoint/flag/patch synthetic cases pass,
with 24 expected rejections. Five lossy reverse-engineering-value cases are
preserved, and hash-bound exact-byte undo restores all 216 original inputs.
Run `python honda_closure.py --fetch` to restore the ten pinned inputs and audit,
or omit `--fetch` for cached-only operation. No tune export or ECU transport.
Full isolated suite: 250 passing tests. Full-family programming/recovery remains
open, separate from this bounded offline workflow.

### Honda A01 selected-source writer audit

[Honda writer/reply audit](../../docs/TUNING_HONDA_WRITER_AUDIT.md) executes five
selected pinned AST functions with a scripted raw-reply link, not a real ECU.
All 2,048 normal block payloads match an independent expression; adversarial
cases preserve wrong-type replies, short final blocks, empty/skipped input and
interruption gaps. `honda_frame_review.py` provides strict offline envelope
validation, never a positive programming-ACK claim. Reproduce with
`python honda_writer_audit.py` (optional `--fetch` restores absent pinned blobs).
Full isolated suite: 265 passing tests; no upstream transport execution.

### Honda contract evidence and historical capture replay

[Honda contract search](../../docs/TUNING_HONDA_CONTRACT_SEARCH.md) records four
further queries, nine pinned repositories and 26 verified artifacts. The strict
offline frame reviewer accepts all 2,142 attributable historical CB500F responses;
these are diagnostics, not A01 write acknowledgments. Identical fork workers and
source-derived simulator golden vectors are explicitly separated from independent
physical observations. Run `python honda_contract_search.py` (optional `--fetch`
restores absent pinned blobs). Full isolated suite: 274 passing tests.

### Honda A01 all-declared-cell raw storage

[All-cell storage audit](../../docs/TUNING_HONDA_ALL_CELL_STORAGE.md) closes the
raw-cell coverage gap: 29,762 data cells, 2,003 axis owner-elements (226 unique
axis cells), 105 arrays and 840 expected boundary rejections. Independent
narrow XML geometry and byte expressions are compared with the actual pinned
scalar reader/writer. Checksum and exact undo succeed for every array candidate.
Run `python3 honda_storage_audit.py --fetch` (or cache-only without `--fetch`).
The current targeted `test_honda*.py` run passes 53 tests. No tune export,
exhaustive engineering-inverse claim or programming/recovery support.

### Honda A01 every-original-cell engineering probes

[Engineering-cell audit](../../docs/TUNING_HONDA_ENGINEERING_CELLS.md) exercises
31,765 nontrivial requests through the actual planner, batched into 105 arrays.
A separately implemented finite-domain oracle matches every encoding under the
upstream parsed precision policy. All candidates undo exactly with receipts;
re-entering original displayed values leaves 1,316 cells byte-different.
Declared zero precision is lost in 25 parsed tables, affecting the projected
original display of 981 percentage-table cells; this remains an explicit blocker.
Run `python3 honda_engineering_audit.py` (optional `--fetch`). Current targeted
Honda suite: 66 passing tests; no all-request-values, calibration or ECU-readiness
claim, and no tune export.

### Honda zero-precision candidate fix

[Precision-fix closure](../../docs/TUNING_HONDA_PRECISION_FIX.md) supplies
`honda-zero-precision.patch` and the closed `zero-precision-v1` loader revision.
Table/constant parsers preserve numeric zero, and table rendering handles zero
explicitly. All 981 original render discrepancies close; all 31,765 engineering
probes, storage and exact-byte undo checks pass for the separately hashed
candidate. The original cache is unchanged. Run
`python3 honda_precision_check.py --fetch` to restore absent pinned inputs and
reference blobs, or omit `--fetch` for a cached-only audit. Current targeted
suite: 76 Honda tests passed. No tune export, upstream deployment or ECU-readiness
claim; displayed-value reverse edits remain non-byte-exact and require receipts.

### Targeted A01 programming reverse engineering

[A01 programming RE](../../docs/TUNING_A01_PROGRAMMING_RE.md) recovers the exact
`eculib-source` gitlink as available eculib 1.0.9, pins 23 artifacts, binds the
source-table ECM ID `0100F30401` to firmware offset `0x29089`, and checks a narrow
GNU-backed M32R long-branch decoder against the image entry pattern. Eleven
actual selected-method replays expose ignored missing initialization/erase
replies and unbounded poll behavior. Run `python3 a01_programming_re.py --fetch`
(or cache-only without `--fetch`). Twelve new RE tests and 24 existing
writer/contract tests pass. This does not enable or close A01 programming or
recovery: no attributable programming replies or recovered handler are claimed.

### A01 target-side continuation

See [target programming analysis](../../docs/TUNING_A01_TARGET_PROGRAMMING.md).
`a01_disassembly.py` reproduces hash-bound instruction fixtures;
`a01_target_replay.py` and `a01_block_front.py` replay reviewed handler subsets
without transport or hardware services. Research tools, not a flasher or recovery
capability.

### A01 continuous stateful model

[A01 stateful programming and conditional recovery](../../docs/TUNING_A01_STATEFUL_PROGRAMMING.md)
replaces the independent-frame limitation with actual target block/erase/page/
verification/finalization instruction replay. `a01_stateful_audit.py` regenerates
`a01-stateful-evidence.json`. Flash and EEPROM services remain explicitly
scripted; complete entry/transport and electrical recovery are not established.
No live flashing capability is exposed.

## Buell strict offline gate and wire probes

Run `python3 experiments/tuning-installers/buell_offline_gate.py` from the repository
root with pinned requirements/reference inputs restored. The current result is
188 tests, no non-success outcomes apart from one declared vendor deferral. Missing public inputs are errors. See
[scope, reproduction, and remaining semantic unknowns](../../docs/TUNING_BUELL_OFFLINE_GATE.md).
`buell_wire_check.py` executes only two hash-bound selected upstream AST functions
against synthetic replies and tests an independent checked reply parser; it is
not a serial provider or programming authorization.

### Deep Buell source/IL continuation

See [new evidence and exact limits](../../docs/TUNING_BUELL_DEEP_SEARCH.md).
`buell_tuner_re.py` statically extracts 19 selected EcmSpy methods and interprets
only the hash-bound `Map.SearchIndex` IL subset with explicit budgets.
`buell_text_import.py` strictly imports historical `Reihe:` dumps; it neither
pads incomplete pages nor turns declarations into live-read authority.
`buell_deep_check.py --check experiments/tuning-installers/buell-deep-evidence.json`
verifies the 48 selected manifest blobs, 21 accepted dumps / 84 maps, 2,286
tuner-axis probes and three copied malformed XDF rejections. The gate also runs
2,880 synthetic interval/weight comparisons. These do not establish ECU firmware
semantics, calibration quality or physical programming readiness.

## Apply-tested GuzziOnBoard integration delivery

The complete [94-file target patch and instructions](../guzzionboard-integration/README.md)
include application fixes, Python/browser precision parity, every Buell research
module/fixture/manifest, dependency restoration, licensing and packaging. Tested
against GuzziOnBoard `250a7e7ae45c628d358191cd272e2bfa76615edc`: 2,187 application
tests pass with one existing missing-web-asset skip, 135 applied-tree focused tests
pass, the 188-test research gate passes, and installed-wheel self-test passes all
32 checks. This does not claim Playwright or physical ECU verification.
