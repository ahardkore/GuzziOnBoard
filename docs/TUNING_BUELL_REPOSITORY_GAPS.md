# Buell: repository-backed gap investigation

> **Runtime status update, 2026-12-14:** reviewed source paths can authorize their
> exact hardware operation without a local GuzziOnBoard bench test. The 5AM
> flash contract has a new explicit session grant; existing Buell normal-page
> map/axis SET now reports source provenance. This does not promote other
> Marelli families, full Buell firmware, or engine-running writes. See
> [current authorization and remaining limits](SOURCE_BACKED_TUNING.md) and
> [updated tuning gaps](TUNING_GAPS_BY_FAMILY.md). Evidence below retains its
> original research scope/date.

Date: 2026-12-07. **Source questions narrowed; operational completeness not claimed.**
No downloaded module/application, ECU transport or vendor runtime was executed.
Two hash-pinned, reviewed Python methods were executed only with in-memory stubs.
Physical validation remains excluded. One explicitly hypothetical read-consistency model
uses previously pinned capture bytes as its starting state, not as new ECU reads.

## Evidence acquired

Five pinned default-branch trees, **26 selected source/documentation blobs**:

| Repository | Commit | Selected question |
|---|---|---|
| [XBTune](https://github.com/kz6fittycent/XBTune/tree/dee79084c93b2a310df9e82d44df42a93983c5a9) | `dee79084c93b2a310df9e82d44df42a93983c5a9` | Repeated reads, reconnect identity, preimage checks, write/readback semantics |
| [EcmDroid Android](https://github.com/ecmdroid/ecmdroid/tree/2f17d29f5b08f67fb357ee8f2ec21e7ae930343e) | `2f17d29f5b08f67fb357ee8f2ec21e7ae930343e` | Source of chunking/page-zero behavior and prefix identity check |
| [EcmDroid iOS](https://github.com/gkostolny/ecmdroid-ios/tree/8bdf53090f417be5c74b0761438a0f497f99cea0) | `8bdf53090f417be5c74b0761438a0f497f99cea0` | Backup/restore admission and write completion |
| [XB12X logger](https://github.com/pacdavid1/buell-xb12x-logger/tree/45a762442fb3018500f9dcc789725d4383de4332) | `45a762442fb3018500f9dcc789725d4383de4332` | Meaning of tune checksum, backup provenance and IPC timeout |
| [mini-buell-ecm-spy](https://github.com/pierre-muth/mini-buell-ecm-spy/tree/01df71895ce5938f9e7afe8f6eb88696d937c8ea) | `01df71895ce5938f9e7afe8f6eb88696d937c8ea` | Older runtime request/XOR source corroboration |

Most heads were already in the earlier 34-repository path inventory. The new
work is the selected control-flow investigation, not discovery of five previously
unknown projects. Ported protocol/definitions remain shared-lineage evidence.

[Input manifest](../experiments/tuning-installers/buell-repo-inputs.json) retains
search outcomes, full commits, selected paths, byte sizes, Git blob IDs and
SHA-256. The shared artifact owner verifies every blob before the new
[checker/model](../experiments/tuning-installers/buell_repo_check.py) uses it.
Raw capture bytes remain ignored and are not redistributed.

## Source questions now answered

### 1. What does “checksum” actually mean in these sources?

- XBTune `docs/FILE_FORMATS.md` defines `.xbt` CRC-32 as a **file-byte fingerprint**.
  Its provenance table separately describes XOR framing. Neither establishes a
  controller calibration-integrity rule or cryptographic authentication.
- XB12X logger `web/burn_ledger.py::tune_checksum` uses the first six uppercase
  hex digits of MD5 over `blob[327:]` for map/session lineage. This is a **24-bit
  truncated fingerprint**, not an ECU calibration checksum. Bytes before offset
  327 intentionally do not affect it. Its convergence metric is a map-delta
  heuristic, not measured engine/dyno validation.
- The older 4DGL source declares runtime request
  `01 00 42 02 FF 02 43 03 FD` and XORs received offsets 1–105, comparing offset
  106. That supports the known 107-byte runtime-frame convention, not full
  EEPROM/firmware integrity. No exact controller applicability is inferred from
  a display program. It is source code, not a recorded request/response capture.

**Disposition:** these named checksum leads are classified rather than mistaken
for missing calibration-integrity implementations. No new calibration algorithm
or signed/admitted image fixture was recovered.

### 2. Does XBTune only compare five-character prefixes?

No. That description would miss the session owner:

- `burn.rs::check_identity` uses the image-ID prefix and catalog family scope.
- `session.rs` additionally stops a reconnect when `prev.version != version`.
- The burn path reads the version again and compares it with the prepared
  session's **full version** before proceeding. Preparation constructs a new
  verified read and requires a backup destination/save before setting prepared
  state. Thus ordinary resumable reads and pre-burn preparation are not the
  same resource lifetime.

These are real source safeguards. However, a matching reported full version is
not a unique physical controller identity or proof of exact calibration/definition
applicability. It also does not prove calibration state stayed unchanged.

Android `BurnTask` checks `version.startsWith(id)` in its selected path. iOS
`stageRestore` checks byte count and `ecmId`, retains the current page-zero bytes,
and stages normal pages for later explicit burning; its recorded backup version
is not compared in that selected restore method. These differences are retained,
not flattened into a universal “all tools check exact identity” claim.

**Disposition:** actual source-side admission rules recovered. No authenticated
identity or per-full-version physical applicability established.

### 3. Which operations actually verify a write?

XBTune's `execute` writes the planned chunks, then reads back **every touched
page**. A mismatching chunk can be retried up to three additional times. It
returns distinct write, readback and mismatch errors; after a write error it
attempts to report which touched pages differ, preserving unknown coverage if
readback fails. `still_matches` checks touched-page preimages before the burn.
This is stronger than interpreting an ACK as durable correct storage, but it is
not an independent final read of every untouched page, power-loss recovery or
proof a second device did not supply observations. Matching one retry is not a
guarantee that memory is stable across time.

Android `ECM.writeEEPromPage` sends SETs then marks the page saved; its selected
method does not perform readback. The iOS writer likewise sends SETs and marks
pages saved. Its top-level writer excludes page zero; Android selectively writes
named page-zero variables. Copying either policy universally would be incorrect.
No claim about unexamined caller/UI paths is made.

**Disposition:** source-derived write-completion/readback contracts recovered.
They are not newly implemented REA ECU providers or interruption-recovery proofs.

### 4. Is the XB12X “backup before burn” a fresh ECU acquisition?

In the examined web handler, it is a copy of the current **session file** to a
backup filename. The handler then sends a proposed image through local IPC and
waits up to 30 seconds for a matching request ID. A timeout removes its request
file if possible and reports an error. That alone cannot prove the worker did
not already consume the request or mutate an ECU. No automatic retry or rollback
is justified by this handler. The worker in `ecu/logger_process.py` consumes and unlinks the request before
calling `write_full_eeprom`, then writes a result. Once consumed, deleting the
request at the web timeout cannot cancel that already-running operation. A true
`verified` field causes the worker to save the entire proposed blob as the new
session image. Its meaning therefore matters across this producer/consumer boundary.

**Disposition:** local historical backup and ambiguous completion are separated
from fresh acquisition and verified non-mutation. The existing isolated REA
archive retains its own stronger local publication receipts; no application
integration was added here.

## Selected-method reproductions: three concrete boundary problems

The pinned XB12X `ecu/connection.py` was inspected, then exactly two functions
(`read_full_eeprom`, `_write_full_eeprom_impl`) were extracted as AST definitions
and run with a synthetic page table and in-memory transport/logger stubs. The
whole module is **not imported**; imports, serial setup and worker startup never
run. Complete SHA-256 is checked before parsing/compiling. The namespace exposes
only selected basic builtins and the page-table stub. This is a deliberate test
of known reviewed code, not an arbitrary-code sandbox. A changed hash rejects
before compilation. These tests reproduce owner-method behavior, not physical
controller behavior.

### A. Short page data silently leaves zero-filled bytes

`read_full_eeprom` checks `data is None`, but not `len(data) == chunk`. It copies
only returned bytes and advances by the requested count. With a single 15-byte
reply to a 16-byte request, the selected method returns a nominally complete
**1,206-byte** image with **one unobserved zero byte**. `read_eeprom_page` slices
by the frame's declared length without comparing the returned data length to
the original request, so an ACK payload shorter than requested is a relevant
boundary case, not a behavior the caller is entitled to exclude.

Corrective requirement: validate exact returned extent at the page-read owner
and fail before advancing/copying partial data. Do not fill missing observations.
The existing isolated REA snapshot contract already rejects short pages; it does
not patch this external application.

### B. The write chunk loop can generate 17 bytes despite a 16-byte limit

The extension condition tests the **current** span before appending the next
difference. Five synthetic differing offsets **670, 674, 678, 682, 686**, within
one declared page, produce a **17-byte** write in the actual selected method.
The stub accepts it to expose what the method sends; no claim is made that an
ECU accepts it. Corrective requirement: check the prospective inclusive span
`next_abs - abs_off + 1 <= 16` before adding the next difference. Preserve the
same-page rule and do not infer that any limit is safe for an unverified target.

### C. `verified=True` does not mean the whole proposed image matches

With only a proposed change outside default offsets 670–1205, the method returns
`verified=True` and performs zero writes. The stub's complete memory differs from
the proposed image. This is consistent with a **safe-range-only** result but
incompatible with the worker consumer treating it as whole-image equality and
saving the entire proposal. With changes inside and outside the range, final
comparison likewise checks only that range.

The structural fix belongs at that ownership boundary: return explicit compared/
written regions and the effective observed image, or reject out-of-scope changes;
do not let a generic boolean silently become full-image identity. The web/worker
IPC receipt also needs to distinguish timeout/unknown outcome from confirmed
non-mutation before any retry. No upstream patch, worker execution or ECU write
was performed here.

## Hypothetical capture-backed consistency experiment

`read.rs::EepromRead` confirms each chunk when two consecutive observations agree;
it keeps confirmed chunks and resumes after a link failure. It is not a guarantee
that all returned bytes describe a single instant. The selected model follows:

1. Read every chunk from state A once, in numeric page order.
2. Read the first chunk again; it is confirmed.
3. Assume a link interruption, with **the same reported full version** afterward
   but a different calibration/memory state B.
4. Remaining chunks see B twice and become confirmed. The first chunk remains A.

The initial bytes are the already pinned 1,210-byte owner-reported BUEIB image.
State B is **synthetic**: toggle one bit at the beginning of each model chunk.
No claim that those edits are valid calibrations or physically observed is made.
Shared `SnapshotLayout` owns geometry; the source-derived acquisition plan uses
16-byte normal chunks and one-byte page-zero chunks, sorted by page number.
Page-zero acquisition first does not change its file serialization at the end.

[Saved result](../experiments/tuning-installers/buell-repo-evidence.json):
**80 chunks all confirmed**, yet the assembled hybrid equals neither A nor B.
A fresh full pass against B would disagree. The same model property is checked
with synthetic buffers for all 19 source selectors. This is a counterexample to
“per-chunk agreement implies an atomic full snapshot,” **not** reproduction of
an upstream runtime bug, bypass of a different-version reconnect check, or proof
of actual hardware behavior. Dynamic memory can legitimately change; applications
must state whether they promise per-chunk consistency, repeated full-pass equality,
or something stronger. Even equal full passes do not authenticate a controller.

The existing strict offline snapshot reference already requires two complete
images to agree rather than silently assembling such a resume history as two
complete passes. That rule was not weakened. The new model does not synthesize
a fresh-acquisition document or publish hypothetical calibration data.

## Remaining gaps and next concrete leads

| Gap | What the repositories now supply | What remains |
|---|---|---|
| Calibration integrity | Fingerprint/framing algorithms identified accurately | Actual controller algorithm/ranges or independently attributable accepted-image fixtures |
| Exact applicability | Full-version session checks plus explicit weaker restore rules | Authenticated identity/variant binding and definition semantics |
| Complete backup | Chunk/page geometry, repeated-read semantics, resume counterexample | Full firmware regions, atomicity/freshness guarantees and acquisition authority |
| Programming/readback | Touched-page verification and precise error distinctions | Full interruption/power-loss/recovery contract and independent persistent-state evidence |
| Calibration quality | Map-delta lineage heuristics only | Validated engine model or measured data; no safe tune inferred |

Further source work can inspect XBTune retry policy and image metadata authority,
and test candidate upstream fixes for the three XB12X boundary findings. Those are open leads, so **this pass does not declare Buell
universally exhausted**. It also does not ask the user to perform physical tests.

## Reproduce and limits

```sh
.venv/tuning-installers/bin/python experiments/tuning-installers/buell_repo_check.py \
  --cache _reference/tuning/buell-gap-search/downloads \
  --capture-cache _reference/tuning/buell-search/downloads \
  --check experiments/tuning-installers/buell-repo-evidence.json

.venv/tuning-installers/bin/python -m unittest discover \
  -s experiments/tuning-installers -q
```

Restore missing blobs using their manifest-pinned Git blob IDs through `gh api`,
not mutable branch heads. Inputs remain ignored, and the checker performs exact
size/SHA-256/Git blob verification. It does not download inputs, execute vendor binaries or start a source application;
it executes only the two reviewed Python methods described above. Model source anchors document selected assumptions, not a Rust parser or formal
proof of control-flow equivalence.

Search queries/counts/caps are retained. Broad `Buell recovery` and `Buell Burn`
code queries were extremely noisy and not exhausted; first 30 metadata hits only.
No historical refs, arbitrary release assets, private services or external forums
were exhaustively searched. Current repository pins match prior inventories,
which is recorded rather than counted as independent corroboration.

All **203 tests pass**, including eight new real-input/model tests, all-selector
chunk coverage, rejection of bad extents and transient/unstable observation
sequences. The known dnfile warning remains visible. Final evidence comparison,
compilation, links and whitespace checks pass. No equivalent-work
performance or token baseline was measured; no efficiency improvement is claimed.
