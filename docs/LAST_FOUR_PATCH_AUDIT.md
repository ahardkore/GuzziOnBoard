# Audit: last four uploaded patches

This audit identifies the four most recent **uploaded patch files** in main's
history as of commit `9fa3d2d`. All four integrated `.patch` files have since
been removed from the working tree (their SHA-256 digests and commits remain
recorded below and in prior git history). This is not a claim that
all research observations are implemented as live ECU workflows.

| Upload (oldest first) | Contents and integration | Status |
| --- | --- | --- |
| `e09a0de`, `tests/01a238eb-adbd-7e8d-bed9-5bb8805f7148.patch` (SHA-256 `6b4c88fb7e24b8f9ee38e96cf62aeb12fd0120ec83f80d5f15a5b03c104e506d`) | Wrapper delivers TunerPro PE32 exports, ADX summary and SUM byte accumulator. Commit `2420fa2` integrated and hardened these functions; the wrapper was removed there. The Tools inspector and `POST /api/tools/tunerpro` now expose PE32/ADX inspection. | Complete for bounded metadata/ADX inspection, not DLL execution or checksum verdict. SUM1.0 stored-field/byte-order semantics are unrecovered. |
| `668c689`, `tests/01a23d53-53bd-7943-994f-03b997672b7c.patch` (SHA-256 `374ef0138392f2393e23d9f01f15d328c9b04436600ddeacade424399323d492`) | Installer RE report. EcmSpy tables and TunerPro metadata are integrated as below. Rexxer getter names are now searchable as reported reference data. | Report retained byte-exact. The Rexxer report's prose says 84 names but its table lists 108 distinct names; the source DLL is unavailable here, so the discrepancy is not silently resolved. Getter names alone do not implement checksums. |
| `74dacc0`, `tests/01a23d53-53bd-7943-994f-03b997672b7c 2.patch` (SHA-256 `2a301bb046f8a041a84eb4a8f78fb4be0041396b15471b5f217aeaa3f5901357`) | Cumulative installer report plus a two-commit `ecmspy-gapfill.patch`: EcmSpy catalog/decoder, runtime and import integration, TunerPro ABI inspection, tests and docs. Landed as `cdb6865` and `882b1c6`, with validation wording in `ac2e970` and `eb1b879`. | Buell runtime/import are wired to the source-derived catalog. The UI now exposes the full returned rows/cells as well as its bounded summary. Existing experimental writes retain their own safeguards; import and decode do not authorize a write. |
| `7dc2621`, `tests/01a23d53-53bd-7943-994f-03b997672b7c 3.patch` (SHA-256 `5fbe73c9125bd07cb9aac1cdd4d78ef87666a2de97c9a17f243544d13079a7bb`) | Cumulative EcmSpy material plus Marelli research reports, isolated transcriptions, verification scripts/results, excerpts and provenance. The later outer patch's `reports/marelli-security/` files match the checkout (`git apply --reverse --check` for that subtree). Its nested research patch is an earlier snapshot; seven report files differ from the later outer patch. | All 203 text evidence files are searchable in the workstation; selected arithmetic, request inspectors and decoded 15x checksum inspection are active offline. This does **not** mean each recovered session/transfer graph is implemented or complete on hardware. |

The Marelli upload mentions `marelli-security-research.zip` only as a binary
placeholder; the original ZIP bytes cannot be reconstructed from that patch.
The later outer patch contains the unpacked research files, which are retained
and verified; this is not a claim to have recovered the original ZIP bytes.

## Workflow authorization and remaining blockers

The owner authorizes workflows when complete. This does not turn missing
protocols into complete ones. The Marelli research verified specific host-side
instructions, builders, algorithms, parsers and control-flow paths against
original binaries and synthetic isolated tests. This is substantive evidence;
it is distinct from proving a complete implemented workflow for a particular
ECU. Current `reports/marelli-security/COVERAGE.md` supersedes chronological
reports and separates static gaps from deferred independent confirmation.

- **7SM:** selector-to-firmware mapping and full session/cleanup graph remain
  open; the research has not been implemented as a complete memory workflow.
- **15M/15RC/15P:** per-variant applicability, physical geometry and parts of
  the error/programming behavior remain open. The EEPROM 446/447 discrepancy
  is now reconciled as one last-minus-first expression (`0xfbe-0xe00=0x1be`):
  the loop emits 447 inclusive bytes, so what remains is vendor intent for
  that off-by-one and the excluded `0xfbf..0xfff` tail, not an unexplained gap.
- **MIU G3:** outer writer graph is statically traced, but preparation semantics,
  variant applicability, physical geometry and a complete GuzziOnBoard device
  implementation remain open.
- **59M:** the type-1 host path is recovered in substantial detail, but the
  complete outer writer/session graph and physical geometry are unresolved.
- **MIU1:** model applicability, the eight-byte source-offset discrepancy and
  whole-session behavior remain open. **MBC1:** no applicable writer established.
- **MIU G4/11MP:** memory geometry is unrecovered.

Consequently no new Marelli ECU write/read path is enabled by this audit. The
catalog's block reasons now describe the recovered evidence and remaining gaps,
without changing confidence, capabilities, memory geometry or control gates.
The existing 5AM and previously available experimental Buell workflows are not
newly authorized or broadened here.

## Reproducibility and test boundaries

`tests/test_tunerpro_integration.py` exercises actual vendored PE32 plug-ins,
ADX, malformed files, the guarded HTTP endpoint, and browser UI; no DLL is
loaded. `tests/test_marelli_research_panel.py` checks browser transcriptions
against source evidence, recovered synthetic request fixtures, full evidence
bundle parity and UI behavior. `reports/marelli-security/run_verification.py`
checks all 74 verifiers and two inventory audits byte-for-byte. None of these
asserts real ECU acceptance. `scripts/build_rexxer_reference.py` and
`scripts/build_marelli_evidence.py` regenerate their text-only UI assets from
in-tree evidence. Raw ECU connections are never required to satisfy this audit.
