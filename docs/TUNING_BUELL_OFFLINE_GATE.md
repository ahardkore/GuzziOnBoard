# Buell DDFI strict offline gate

## Executed result

The current checkout discovers **188 tests in 19 Buell modules**: all pass, with
zero failures, errors, expected failures or unexpected successes. One test is an
explicit **declared deferral**: it reads the vendor assemblies (`Eeprom.dll`,
`SerialLibrary.dll`) inside `EcmSpy_Mono_2.0-Setup.exe`, which is not
redistributable, so it skips with that reason and the gate reports it under
`deferred` instead of counting it as a pass. Its subject — the 879-instruction
`Map.SearchIndex` IL — is still exercised, from the pinned
`buell-tuner-functions.json` evidence. The first
restored baseline was 159 tests in 14 modules; the initial gate/framing continuation added twelve tests. The
[deep-search continuation](TUNING_BUELL_DEEP_SEARCH.md) adds eleven more tests,
with 21 historical text imports, 84 decoded maps, 2,286 real-axis host lookup
probes and 2,880 synthetic formula comparisons.
Earlier chronological reports of 176 passing tests are historical counts, not the
current discovery count. No tests were removed in this continuation.

Run from the repository root, after installing the pinned requirements and
restoring the pinned local reference caches:

```sh
python3 -m venv .cache/buell-venv
.cache/buell-venv/bin/python -m pip install -r experiments/tuning-installers/requirements.txt
.cache/buell-venv/bin/python experiments/tuning-installers/buell_offline_gate.py
```

Optional `--output PATH` writes a local JSON report. Missing dependencies/reference
files remain errors, not skips: the only tolerated skip is one whose text starts
`proprietary installer not present`, which the report lists under `deferred` and
removes from the skip count. The gate requires nonempty discovery, exact
planned/run count equality, and zero other non-success outcomes; a green run with
deferrals is reported as `passed_with_declared_deferral`. It indexes Buell
source/test and evidence hashes (including selected IL `*-functions.json`), reports CPU/wall time and peak RSS, and refuses
output over indexed evidence or Python source. The retained
`buell-offline-gate-result.json` contains the execution result; its UTC timestamp
comes from the sandbox clock. This is not a whole-repository/Node test result.

### Proprietary installer stand-in

`EcmSpy_Mono_2.0-Setup.exe` has no public host, so the layout, definition,
database, map, compatibility, text-import and snapshot checks run against
`fixtures/synthetic-ecmspy-payload/` (see `synthetic_payload.py`). That payload is
rebuilt from declarations this archive already pins — the 19 selector rows, the 13
database page geometries and the four primary map/axis rows of each database — and
is labelled `synthetic-payload` in every result. It is not vendor bytes: each
result also records the installer SHA-256 that was **not** verified
(`vendor_installer_recorded.verified: false`). Evidence comparisons mask only the
payload's own sizes/hashes, so every declaration, page extent, row field, map axis
and conflict in the saved evidence is still asserted. `python3 synthetic_payload.py
--check` fails if the committed fixture drifts from those declarations.

Inputs restored for this execution: all 85 manifest entries across
`buell-capture-search.json`, `buell-repo-inputs.json`, `buell-db-inputs.json`, plus
13 XDFs from GuzziOnBoard commit
`250a7e7ae45c628d358191cd272e2bfa76615edc`. Manifest blobs were verified by size,
SHA256 and Git blob SHA1; XDF restoration checked Git blob identities. Input
caches remain ignored, not redistributed in this change. The existing installer
and pinned Python requirements are also necessary. This command does not download
inputs automatically.

## New selected-source frame execution

`buell_wire_check.py` hash-checks the reviewed XB12X `ecu/connection.py` before
AST-selecting only `build_pdu` and `read_eeprom_page`. No module imports, serial
initialization, filesystem/device operations, or top-level application code from
that downloaded module execute. A synthetic in-memory object supplies replies.

The actual selected pinned reader accepts all five malformed cases exercised:
bad XOR, bad EOT, wrong destination, wrong source, and short ACK payload. It rejects
a NACK. These are executed host-method observations, not hypothetical conclusions
from a text search and not observed ECU failures. Saved results are in
`buell-wire-evidence.json`.

An independent **offline candidate parser** rejects those malformed replies and
accepts the valid one. Tests cover every length 0..16 and every single-bit mutation
of a 16-byte reply (200 mutations). It is not wired into a live provider or the
upstream application. A balanced two-byte mutation still passes XOR, deliberately
retained as an authentication counterexample. A same-length stale ACK has no
request page/offset/transaction identifier in this format; structural validation
cannot resolve that ambiguity. No automatic retry/write policy is introduced.

## Completion boundary

The offline gate is implemented and passes. Buell as a validated tuning/provider
implementation is **not complete**. Important remaining gaps are not all physical:

| Contract | Current knowledge / verification |
| --- | --- |
| Selected layout, map decoding, archive consistency/publication, historical replay | Executed offline tests pass; scope remains selected inputs/maps |
| Reader malformed-frame acceptance | Executed pinned host method with synthetic replies |
| Checked reply framing | Executed candidate policy, not integrated device transport |
| Calibration integrity/checksum rule | Unknown; CRC32 file fingerprints, truncated MD5 lineage and link XOR are not evidence of a calibration rule |
| Exact full-version definition applicability | Seven historical version declarations now have executed geometry/map checks; physical applicability is not established |
| ECU interpolation/repeated-knot behavior | Unknown; selected tuner IL lookup is now recovered and modeled, but it is not MCU firmware |
| Physical write durability/interruption recovery | Unknown; models do not determine the device outcome |

Unknown is not a demonstrated failure. Conversely, passing offline checks is not
proof of those unknown contracts. Resolving the software-semantic gaps requires
an attributable firmware implementation, specification, or equivalent independent
oracle; adding invented checksum/interpolation rules would not complete them.
See `TUNING_BUELL_REPOSITORY_GAPS.md` for already-investigated upstream contracts.
No programming authorization or new application capability is emitted.
