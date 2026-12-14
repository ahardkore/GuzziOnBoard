# Repository code and tuning-research audit — 2026-12-14

## Executive answer

**The dial can move on software correctness and on an exact-target bench plan,
not on declaring bikes approved for engine-running live tuning.**

The checked-in approval registry approves **synthetic/offline use only** for
Buell, Honda/A01 and Marelli. It explicitly refuses write authorization.
No real-ECU/dyno validation records are bundled. These findings do not rule out
operator-held evidence outside the repository; none was supplied for this audit.
A vendor/source success report is useful evidence, not proof that GuzziOnBoard's
independent implementation has been physically validated.

The closest source-backed next target is **Buell BUEIB / upstream-reported
2005 XB9SX**, for **engine-stopped** EEPROM write/readback testing. Next is an
exact **IAW 5AM hardware/software tuple** on a recoverable bench. “Live data,”
“write capability,” “offline approval,” and “engine-running live tuning” are four
different things. The reviewed current XBTune code explicitly requires RPM zero
before writing. This audit does not add an engine-running write mode.

## Scope and method

- Inspected the working tree's catalog, synthetic approvals, physical-evidence
  registry, programming/safety code, separate Buell/rusEFI/Harley writers,
  offline frame builders, .cdat integration, documentation and test contracts.
- Ran the complete Python suite, focused browser integration tests, lint and
  independent protocol-vector regression tests. Full test results are recorded
  below; passing synthetic tests do not constitute hardware validation.
- Re-fetched specific public source files through GitHub at the immutable pins
  below. No vendor executable, ECU image, customer tune, adapter or bike was used.
- This is a risk-focused audit plus whole-suite regression testing, **not** a
  line-by-line proof of every module, a fresh review of every historical source,
  a penetration test or a physical commissioning report.

Catalog snapshot without overlays: **62 ECU profiles, 643 vehicle entries, zero
profiles with `memory.write_supported: true` on disk**. Three profiles declare
memory reads: `5am`, `honda_cb500f_dashble`, `honda_pgmfi_flash_research`; these
flags do not prove complete firmware backups. Separate Tools clients are not
represented by those catalog write flags. The implemented 5AM writer can also
be unlocked for a session by acknowledgement without changing its catalog JSON.

## Confirmed findings and dispositions

### A1 — High: incomplete flash readback certified as verified — fixed

`ProgrammingService._write_region_locked` accepted a readback containing
`synthetic_blocks: [2,3,4,5]`, compared only observed bytes, then logged
`write_complete` and returned `ok: true, verified: true`. This misrepresented
unread blocks as part of a verified write; an existing test expected it.

**Fix:** any synthetic/unread blocks raise `VerificationFailed`, preserve a
`verify_incomplete` checkpoint with the block list and provide non-automatic
recovery guidance. Successful complete-image comparison remains required.
The test now rejects the former false-success case. No new physical reads or
write permissions were introduced; the default physical partial readback will
not complete a verified programming workflow.

### A2 — High: memory write gate omitted stopped-engine requirement — fixed

`check_write` did not pass `requires_engine_off` to `SafetyGate.evaluate`.
Satisfying the other conditions could therefore admit a flash operation while
the stored engine state was running or unknown. This is not a live-tuning
feature; it is a missing precondition.

**Fix:** require observed stopped-engine state both at readiness evaluation and
at the existing pre-write re-evaluation. Tests refuse running/unknown states,
including an already-issued token, before erase. The hosted simulator mirrors
the condition; its round-trip test now actually stops the simulated engine.

**Remaining limitation:** the gate reads cached session state, not a new,
independent RPM sample immediately before every destructive frame. No freshness
or engine-restart interlock is established by this change.

### A3 — Medium: offline 5AM builders diverged from source/runtime — fixed

The independently maintained bytes-only module had the following defects:

- KWP checksum excluded the format/address header.
- Session request used `85` as a service instead of `10 85 03`.
- Timing request omitted the initial `03` parameter.
- RequestDownload duplicated address-like bytes and omitted source marker `33`.
- TransferData invented a length/counter prefix absent from the source and
  runtime path, reducing actual chunk payload from 254 to 252 bytes.
- Default writer/date records differed from the pinned source's empty writer
  data and packed date bytes.

**Fix:** align PDUs with the pinned source and existing runtime implementation,
check KWP length limits, test complete vectors against `encode_request` and
reassemble transfer chunks to prove no bytes are inserted or lost. Long-form
KWP headers are retained by the offline builder; short-form source messages
with the same PDU are semantically equivalent, not byte-identical headers.
These helpers still return bytes only and never open a transport.

### A4 — Medium: malformed classic-CAN UDS frame builders — fixed

`uds_frame` masked lengths and could return an impossible single-frame payload.
`uds_request_download` emitted two separate field-width bytes instead of the
single address/length-format byte (ALFID), and derived address width from size.

**Fix:** encode independent address/size widths in the ALFID nibbles, reject
nonpositive sizes, and reject payloads needing ISO-TP segmentation instead of
silently wrapping length. No segmentation or transport authority was added.

### A5 — Medium: known selector error remained in active research — fixed

The December 8 Marelli audit already noted the contradiction, but active MIU G4
and 11MP catalog notes and `GUZZIDIAG_BINARY_ANALYSIS.md` still asserted that
ELM selector 6 means ISO 9141 and excludes ISO-TP. It does not: the checked
python-OBD table maps **3 → ISO 9141-2, 6 → ISO 15765-4 11-bit CAN/500 kbit/s**.
The incorrect notes were also replicated in hosted demo data.

**Fix:** correct selector semantics in active catalog/guide/demo text; retain
explicit uncertainty about actual ECU traffic, adapter dialects and application
semantics. Add a regression that the correction enables no hardware capability.
The hashed/historical `docs/re/` evidence archive is not rewritten; its older
transport conclusion is superseded by this correction.

### A6 — Medium: safety/coverage documentation overstated guarantees — fixed

README/programming text described a universally blocked hardware write path,
while code allowed an acknowledged unverified 5AM writer. Help mixed source-derived
flash-read/security claims into “capture-verified” diagnostics and described
15-block readback as verification. The safety module also implied that all
Tools clients inherit its gate, which is not true.

**Fix:** explain default-disabled versus operator-unlocked behavior, external
backup attestation versus an application-verified acquisition, stopped-engine
programming versus live tuning, and separate experimental clients. Move the
5AM source-derived claims out of capture-verified Help content.

### A7 — Low: .cdat demo/documentation integration omissions — fixed

The inspection API was absent from the hosted-demo route contract, and the
new guide was absent from `docs/README.md`. The static demo cannot inspect a
server-local path; its editor can process a file selected in the browser.

**Fix:** explicit HTTP 501 local-path refusal pointing to the local file picker,
route tests, and documentation-index link. Files are not uploaded.

### A8 — Low: optional-dependency test assumed optional hardware installed — fixed

A nonexistent-device test expected “cannot open” even when pyserial was absent,
where the correct application error says the backend is unavailable. The test
now skips that device-open case without pyserial; the separate missing-backend
behavior test remains. The final full-suite environment includes pyserial and
python-can, so device-open behavior is exercised rather than skipped there.

## Research reassessment: where to advance

| Target / workflow | Current support and source evidence | Next justified step | Not justified |
| --- | --- | --- | --- |
| **Buell BUEIB / source-reported 2005 XB9SX** | Existing GOB source-defined map/axis SET path, fresh RPM checks per write chunk, before-write chunk checks and readback. Current XBTune README names BUEIB on that bike; other families are labelled simulator. Its writer requires stopped engine. | Highest-priority exact-target, recoverable bench validation: confirm full version/layout and adapter, independently compare originals, capture minimal owner-approved reversible map edit, read back full affected pages and restore; retain traffic and hashes. | Generalizing to every DDFI ID, running-engine writes, calling upstream success a GOB bench pass. |
| **IAW 5AM / exact hardware-software tuple** | Source sequence, encoder and runtime implementation exist; session acknowledgement can unlock writes. Offline builder defects and false verification fixed here. Normal physical read omits four blocks. | Validate the full-region read/restore route and completion/baud transitions on a recoverable bench first. Use a full independent backup and exact image/hardware match. Existing explicit all-block read attempt is research, not a proven recovery method. | Turning all CARC model labels into write approvals; accepting partial readback as full verification; claiming power-loss recovery. |
| **Aftermarket rusEFI / exact installed signature and INI** | Experimental page-zero RAM write/burn path, range readback and working-page CRC exist. Current upstream confirms a whole-page CRC can finish a pending burn. Signature identifies firmware, not a unique ECU. | Define exact controller/firmware/INI and fresh engine-state evidence; prove nonvolatile persistence after a controlled power cycle and restore. Prioritize INI interpretation and explicit page semantics before widening editing. | Treating working CRC as persistent flash proof, calling CRC side-effect-free, using it on stock Harley Delphi, enabling engine-running tune writes. |
| **Harley Delphi CAN / lawflo-derived path** | Experimental Tools client exists, with opaque authentication download that can alter ECU state. Single-read path deliberately skips a fresh full pre-write comparison. No new lawflo evidence fetched in this pass. | Exact owner-authorized ECU tuple, independently established image integrity, repeat acquisition and recoverability evidence before any expanded transfer work. | Inferring general Harley fitment, safe checksums, running-engine operation or recovery from a 16 KiB readback. |
| **X440/X440X-labelled PowerTRONIC V4 .cdat** | Complete local file loop; codec and schema do not encode fitment, map dimensions, units or safe settings. Corpus was not provided in this checkout. | Validate against authorized reference files and R-Tune reopening; add semantic table/axis labels only with matching configuration evidence. Continue local file editing. | Stock OEM Harley flashing or adding a guessed USB burn protocol. Burning remains in vendor R-Tune V4. |
| **Honda/A01 / other Marelli families** | Synthetic/offline approvals and research checksums; physical programming implementations/evidence are incomplete or absent. This audit did not freshly re-fetch every historical source. | Continue exact-image definition/checksum work and bounded read validation where implemented. MIU G4/11MP selector correction is research repair, not a new transport implementation. | Promoting the offline approval registry, a checksum result, a commercial coverage page or family name to live-write approval. |

## Re-fetched public evidence and reproducible pins

Only facts described above were taken from these files. They were read as data;
no upstream program or instructions were executed. SHA-256 is of decoded file
content returned by GitHub, not of a compiled artifact or hardware capture.

| Repository / immutable source | Inspected facts | File SHA-256 |
| --- | --- | --- |
| [denandz/5am_util, `main.c` at `73ba179513bf750004e9e06e6262d94d6c300260`](https://github.com/denandz/5am_util/blob/73ba179513bf750004e9e06e6262d94d6c300260/main.c) | `write_firmware`: session/timing, writer/date, download, 254-byte encoded chunks; main read loop skips blocks 2–5 | `a8c4f36a2ee2193b817a0124e85d20be5d2845559cd12ff5c9d65710b35c812f` |
| [kz6fittycent/XBTune, `README.md` at `dee79084c93b2a310df9e82d44df42a93983c5a9`](https://github.com/kz6fittycent/XBTune/blob/dee79084c93b2a310df9e82d44df42a93983c5a9/README.md) | Tested-model table reports BUEIB on 2005 XB9SX; other listed DDFI families remain simulator-labelled | `94021594dfad1e422aa8e83f7bbef4e0cbb8f1d9f7684f2459482ead136d3554` |
| [same XBTune revision, `crates/xbtune-core/src/burn.rs`](https://github.com/kz6fittycent/XBTune/blob/dee79084c93b2a310df9e82d44df42a93983c5a9/crates/xbtune-core/src/burn.rs) | Touched-page readback; `engine_stopped` obtains runtime RPM and refuses running engine | `b91a17264309aca5f81c19f0ebe53678ece6876aa172ffbff7c2b509bca63d00` |
| [rusefi/rusefi, `firmware/console/binary/tunerstudio.cpp` at `06e7e911f419fc03a543c098ef65f207d8334bcd`](https://github.com/rusefi/rusefi/blob/06e7e911f419fc03a543c098ef65f207d8334bcd/firmware/console/binary/tunerstudio.cpp) | Full settings-page CRC invokes `finishPendingBurn`; burn queues/validation do not prove persistent readback | `0e2e0a4ddfc873c5b61709212e0c9ccea131648ba5a0ccdd32b6e3b4675bc03d` |
| [brendan-w/python-OBD, `obd/elm327.py` at `a378bdd81d58c67d08050e4244173a9a7dbda73d`](https://github.com/brendan-w/python-OBD/blob/a378bdd81d58c67d08050e4244173a9a7dbda73d/obd/elm327.py) | `_SUPPORTED_PROTOCOLS`: selector 3 ISO 9141-2; selector 6 CAN/ISO 15765-4 11-bit/500k | `3345448e90124a5bcd6b062e48db7fc7f37d5671c87f1585e36d5e0504911d5e` |

To reproduce an individual source-file digest, use `gh api` with the full commit
in its `ref`, decode the returned base64 `content`, then SHA-256 the decoded
bytes. No `/tmp` receipt is required to identify the source reviewed here.

## Remaining evidence and design debt

1. **No in-repository live-tuning approval:** catalogue `live` means diagnostics,
   not calibration mutation. Keep permission, software readiness, fitment and
   physical validation separate in every status view.
2. **Freshness and physical interlocks:** generic engine/battery state is cached;
   rusEFI and Harley Tools rely on manual engine/power confirmation. A future
   exact-target live feature needs fresh telemetry, freshness timeouts, ownership
   of the transport and ECU-specific enforcement, not another checkbox.
3. **Backup is not recovery:** an intact file, external attestation, successful
   chunk ACK, working-page CRC or partial readback does not prove recoverability
   or persistent calibration. No automatic retry should hide uncertainty.
4. **Research receipt retention:** several older audit documents cite `/tmp/rea-*`
   artifacts not bundled here. Preserve non-sensitive digest-indexed receipts or
   reproducible extraction commands; prose claims alone are not reproducible
   evidence. This pass records direct immutable source paths and content hashes.
5. **Model identity:** no blanket capability promotion is supported by this
   audit. Any bench success must be pinned to ECU part/hardware/software, adapter,
   image/definition hashes and the exact operation tested.

## Validation

See final execution results recorded at completion below. Initial whole-suite
run before these fixes: **2,619 passed, 8 skipped, 3 failed** (demo-route omission,
missing guide index entry, optional-pyserial test assumption). A subsequent
whole-suite run exposed an existing simulator round-trip that attempted to
write with the engine running; it was corrected to stop the simulated engine
rather than weakening the new engine-off guard.

Commands:

```sh
.venv/bin/python -m pytest -n 4 --dist loadfile -q
.venv/bin/ruff check guzzionboard tests
.venv/bin/python scripts/build_demo_data.py --check
node tests/cdat-editor-harness.cjs
npx playwright test tests/browser/cdat-editor.spec.mjs tests/browser/tools-brand.spec.mjs
```

No physical validation, ECU read/write, dyno test or hardware recovery was
performed. No catalog hardware write flag or synthetic approval was promoted.

### Completed execution results

- Final complete Python suite: **2,642 passed, 1 skipped** in 179.87 seconds
  (`pytest -n 4 --dist loadfile -q`, with optional pyserial/python-can installed).
- Focused browser suite: **9 passed** — .cdat file import/edit/review/export/reopen
  and Tools/Help brand integration. The complete browser suite was not run.
- Whole Python source/test Ruff gate: **passed**.
- Generated demo/catalog freshness check: **passed**.
- JavaScript .cdat codec/edit/export harness: **passed**.
- `git diff --check`: **passed**.

All results are software/synthetic tests. They do not certify a calibration or
establish a physical ECU tuning approval.

## Follow-up: documented-source authorization

After this audit the operator clarified the authorization policy: a valid,
reviewed third-party source/vendor path may authorize hardware writing without
requiring a local GuzziOnBoard bench test. Implemented that policy separately
from physical-validation claims; see [source-backed tuning](../SOURCE_BACKED_TUNING.md).

- 5AM flash can be explicitly session-authorized against the pinned 5am_util
  wire contract, with per-region scope, contract-drift refusal and lock revocation.
- Engine-off, compatible image, backup/base-map, programming enable and token
  checks remain. Partial readback still fails verification rather than returning
  verified success. No engine-running mode or GuzziDiag binary equivalence claim.
- Existing Buell normal-page SET authority now exposes its source provenance
  and independently false GOB hardware-test status.
- Regenerated the hosted demo and Cloudflare catalog after catalog changes.

Follow-up validation on the resulting code:

- Full pytest: **2652 passed, 1 skipped**, 202.61 seconds.
- New source-authorization browser fixture: **1 passed** (8.9 seconds), covering
  the source-specific acknowledgement/request, status and relocking. The fixture
  simulates a physical capability response and performs no physical connection.
- Broader initial browser run: three passed; the new fixture initially had an
  incorrect simulator key-risk expectation (fixed), and the existing unlocked
  XDF flag-build test timed out finding `#mapAckCheck` after its review-mutation
  scenario. That broader browser suite is **not claimed passing**.
- Ruff, JS syntax, demo-data freshness, Cloudflare-catalog freshness and
  `git diff --check` passed. No physical ECU write or bench test was performed.

## Subsequent gap-inventory and readiness work

Updated the root README, family-gap inventory, prior-art write-path status and
Marelli/Buell/rusEFI research entry points to distinguish filled implementation
gaps from remaining completeness/physical-test gaps. Historical artifact/patch
receipts are retained rather than silently rewritten.

Closed a reporting gap in `tune_readiness`: the flash stage now exposes reviewed
source eligibility separately from its default catalog gate, and the summary
lists unique source-authorizable profiles. Eligibility comes from the same
contract registry as the runtime, not a second handwritten allowlist. A changed
contract removes eligibility. Workflow UI, hosted snapshot and readiness CLI
now explain the opt-in and incomplete-readback limitation; the static report
neither grants session permission nor changes `flash_open` to count eligibility.
The open-gate count is derived from stages rather than hard-coded zero.

Validation:

- Full pytest after the core reporting/docs changes: **2654 passed, 1 skipped**,
  257.46 seconds.
- Added CLI presentation afterwards; targeted source-eligibility/CLI checks:
  **3 passed, 127 deselected**.
- Source authorization plus unlocked XDF build/review browser regressions:
  **5 passed**, 3.5 minutes. The previously reported XDF timeout did not
  reproduce in isolation or this combined rerun; no product change was needed
  for that timeout, and its root cause is not claimed established.
- Ruff, JavaScript syntax, hosted-data freshness and diff whitespace checks
  passed. No physical ECU operation or new family authorization was performed.

## Further gap closure: fresh 5AM engine-state admission

The 5AM writer now makes the existing captured `21 30` RPM query after image
and encoding preflight, under the exclusive diagnostic lock, immediately before
its programming-session transition. Exactly two big-endian bytes and exactly
zero RPM are required. This closes the cached-engine-state admission gap for
this writer, including the previous dashboard heuristic's 1–200 RPM cranking
range. Unknown/malformed/failed reads clear stale stop evidence, invalidate
confirmations and refuse before the programming session, records or erase.
Successful observations are audit-logged and preserved in the starting
checkpoint and successful write result. No new family or engine-running write
path is enabled; reviewed-source authorization still does not require local
bench testing. This is a read-only preflight, not a new programming sequence.

Corrected the simulator's 5AM RPM representation to preserve the captured
channel's two-byte width even at zero; its prior value-dependent shortening was
incompatible with strict wire-length admission. Tests cover zero, nonzero
including cranking, malformed/absent data, transport failure, token invalidation,
no programming transition/erase on refusal, and observation provenance.

Validation: **2666 passed, 1 skipped** in the full Python suite (198.42s);
focused fresh-RPM checks **11 passed**; source-authority/UI browser fixture
**1 passed** (4.3s). Ruff, JS syntax, hosted-data freshness and diff whitespace
checks passed. No physical ECU was connected or written. Continuous RPM
monitoring, engine-start interlocks, complete physical readback and recovery
remain open and are not implied by a single fresh observation.

## Further gap closure: fresh 5AM power admission

The 5AM writer now refreshes the existing `21 3C` battery-voltage channel after
its RPM observation, under the same diagnostic lock and before programming
session entry. The unsigned byte/word value is scaled by 0.1 and compared to
the configured SafetyGate minimum. No new vendor voltage window is inferred.
Failed/malformed reads discard cached voltage evidence. Low or invalid power
refuses before writer records/erase and invalidates confirmation tokens.
The audit log, starting checkpoint and successful result record the live
observation and the minimum applied. The memory UI describes this final check.

Added tests for low/malformed/missing replies, timeout, stale good dashboard
state, exact minimum, byte/word representations, custom configured minimum,
exclusive-lock ordering, refusal before programming/erase, token invalidation
and successful observation provenance. This is not continuous monitoring or
proof of power stability throughout programming. Recovery and complete physical
readback remain open; no new ECU-family authority was added.

Validation: **2676 passed, 1 skipped** in the full Python suite (271.84s);
focused preflight checks **21 passed**; source-authorization/status browser
fixture **1 passed** (10.7s). Ruff, JS syntax, hosted-data freshness and diff
whitespace checks passed. No physical ECU was connected or written.

## Further gap closure: fresh 5AM identity admission

The writer now re-reads the existing `1A 80` identification block under its
exclusive diagnostic lock after local image preparation and before RPM/power
preflights or programming-session entry. The 55-byte reply's Drawing, Hardware,
Omologation and Software fields must match the captured session. The final
Tester field is mutable writer bookkeeping and is not compared. A matching
observation's stable-field hash and scope are audit-logged and included in the
starting checkpoint and successful result.

A changed, failed, missing or wrong-length response refuses before programming
or erase. It clears cached identity, engine/power and backup/base-map authority,
revokes both writer-grant types and invalidates tokens. Saved files are retained
but cannot silently stay authorized for a changed/unobserved ECU. Matching labels
do not prove unique physical-unit identity, and this does not solve backup
ownership for indistinguishable ECUs, recovery or complete physical readback.
The additional preflight is read-only and does not authorize any new family.

Validation: full Python suite **2685 passed, 1 skipped** (285.34s); focused
identity/provenance checks **10 passed**; UI/source-authority browser fixture
**1 passed** (11.5s); documentation inventory checks **12 passed**. Ruff, JS syntax,
hosted-data freshness and diff whitespace checks passed. No physical ECU was
connected or written.

## Completion-directed 5AM review and verification work

Re-fetched the pinned 5am_util main.c and onboard-logger flasher/codec. Exact
pins/digests and open evidence questions are in [5AM completion ledger](../5AM_COMPLETION.md).
Both inspected readers still substitute FF for selectors 2–5. The codec confirms
programming-region boundaries but supplies neither omitted-region semantics nor
an interrupted-write recovery procedure. A limited additional GitHub repository
search for `IAW5AM flasher`/`5am_util` found no additional implementation; this is
not claimed exhaustive research. No unknown bytes or recovery commands were
invented to make completion appear successful.

Closed two verification/attestation loopholes: experimental extra-block reads
cannot certify a write or become attested backups merely because their unread
block list is empty. Readback provenance/region/length and explicit acquisition
disclaimers are now considered independently of hash equality. Every acquired
post-write readback is retained with its sidecar before comparison; structured
checkpoint/result evidence contains artifact path/hash, target hash, byte
comparison, acquisition limits and explicitly unverified power-cycle persistence.
The UI distinguishes write readback from backup two-read comparisons.

Programming-sequence completion now has a separate checkpoint phase; read
acquisition failure becomes `verify_unavailable`, not assumed program failure
or success. Checkpoints publish with atomic replacement, new attempts discard
stale errors/verification data, and corrupt/invalid records produce explicit
unknown-recovery-state errors rather than silently disappearing.

Validation on the final implementation: **2699 passed, 1 skipped** in the full
Python suite (273.71s). Source-authority/verification-status browser fixture:
**1 passed** (11.9s). Documentation inventory checks: **12 passed**. Ruff,
JavaScript syntax, hosted-data freshness and whitespace checks passed. An early
new test incorrectly accessed a nonexistent simulator `.flash` attribute; it
was corrected to use an actual acquired synthetic read before the final suite.
No physical ECU was connected or written.

**Completion remains blocked by specific protocol/acquisition evidence, not by
an absolute local bench-test prerequisite.** Source-backed writing remains
available under its existing explicit authority. Complete address-associated
acquisition, a documented post-write restart/readback loop and an applicable
interrupted-write recovery procedure are not supplied by the inspected sources.
