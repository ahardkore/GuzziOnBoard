# 5AM flash workflow: completion ledger

Updated 2026-12-14. **Source-authorized programming is implemented; the complete
physical read → edit → write → independently verify workflow is not complete.**
This is not a bench-test authorization restriction. A reviewed, complete vendor
or source path is sufficient evidence to implement/authorize that path without
requiring a GuzziOnBoard bench test. The open items below are missing protocol
or acquisition evidence, not a demand to repeat all vendor testing locally.

Scope is the 5AM flash-programming region `0x4000..0x4FFFF` (311,296 bytes),
not EEPROM, boot-block replacement, every 5x ECU or engine-running tuning.

## Implemented

- Pinned 5am_util wire-contract authorization for stopped-engine flash writes;
  source authority remains separate from physical-test status.
- Existing source-derived key algorithm and image encoding/checksum; bounded
  write-session, baud, records, erase, transfer and program sequence.
- Image/hardware checks, backup/base-map requirements, separate programming
  enable, one-use tokens and fresh stable identity/RPM/voltage preflights.
- Source-shaped partial reads, explicit extra-block experiments and offline
  XDF editing/building. An experiment is not upgraded to acquisition evidence.
- Verification refuses placeholders, experimental/research-only acquisition,
  wrong ECU/region and wrong-length results even if the byte hashes match.
- External backup attestation cannot turn a file explicitly marked experimental
  or not verified into a verified backup merely because `synthetic_blocks` is
  empty. Independently obtained full originals remain separately attestable.
- Actual readback artifacts are saved with unique filenames and sidecars before
  comparison. The checkpoint records path/hash, byte equality, target hash,
  completeness reasons and explicitly unverified power-cycle persistence.
- Programming-command completion is recorded separately from verification.
  Failed read acquisition becomes `verify_unavailable`, not an assertion that
  the program command failed or that the contents are verified.
- Checkpoints publish atomically; a new attempt does not inherit old error or
  verification fields. Corrupt checkpoint records produce explicit unknown-state
  errors instead of silently appearing to mean no interrupted write.

## Remaining completion blockers

| Blocker | Evidence reviewed / why it is unresolved | What would close it |
| --- | --- | --- |
| Complete flash-region acquisition | Both inspected readers skip selectors 2–5 and substitute 64 KiB of FF. The application does not know those bytes' physical contents or a documented exclusion from programming/verification. | An applicable documented complete reader, or attributable memory/bootloader documentation proving the omitted region's semantics and the correct verified-image contract. Do not infer contents from FF placeholders. |
| Selected-block/address association | The source transcript illustrates one response; it does not establish an echo/sequence contract across all windows. A later fake returns fixed metadata. | A documented selector/response mapping, or attributable independent traces/data establishing which returned bytes belong to each block/address. |
| Post-write link restart | Write mode is 38400 baud; read mode uses a separate startup/speed-switch path. Successful final programming is not evidence that the live link is ready for that startup sequence. | A documented applicable restart/reconnect path and its expected responses, integrated with the reader without guessing reset commands or retrying an uncertain write. |
| Independent completion and persistence | Matching working responses or an accepted checksum is not a post-restart physical readback. The inspected later flasher says final program confirmation is not established for every ECU. | A documented applicable completion/readback sequence with correct unknown-state handling. Power-cycle persistence must remain separately labelled unless actually established. |
| Interrupted-write recovery | Checkpoints identify uncertainty but do not implement a proven recovery entry procedure. Neither inspected source supplies a generally applicable recovery contract. | An applicable documented recovery method, hardware requirements, entry conditions and restore/verify sequence. No automatic erase/transfer retry may substitute for this. |

### Source receipts rechecked

1. [5am_util main.c at 73ba179513bf750004e9e06e6262d94d6c300260](https://github.com/denandz/5am_util/blob/73ba179513bf750004e9e06e6262d94d6c300260/main.c),
   SHA-256 `a8c4f36a2ee2193b817a0124e85d20be5d2845559cd12ff5c9d65710b35c812f`.
   `write_firmware()` supplies the implemented writer. Its reader loops selectors
   0–19 but writes FF for 2–5; the actual loop, not the nearby shorter comment,
   determines its upper bound. A full source file has 327,680 bytes including
   block zero; the programming region excludes that first 16 KiB.
2. [onboard-logger flasher.py at e301fc40000aad418125ded215a074c25135c327](https://github.com/Vasiy/onboard-logger/blob/e301fc40000aad418125ded215a074c25135c327/app/kline/flasher.py),
   SHA-256 `3ece71fe665e03c8e62f96abeb9b1344e5cb30e739b2d11f104427df55c5557a`.
   `READ_SKIP = range(2, 6)`; the read function fills those blocks with FF.
   The write function treats some final completion cases as unconfirmed.
3. [onboard-logger fw_codec.py at the same pin](https://github.com/Vasiy/onboard-logger/blob/e301fc40000aad418125ded215a074c25135c327/app/kline/fw_codec.py),
   SHA-256 `5aad16e4cd441f5ae0330fc5e59ba4fcd7234cb12efbe81cc8b64336ccaccbe7`.
   Confirms full-device size, protected first 16 KiB, encoded upload length and
   checksum span. It does not resolve skipped-region semantics or recovery.

No raw ECU images or upstream program code are bundled by this review.
See [source-backed authorization](SOURCE_BACKED_TUNING.md),
[programming](PROGRAMMING.md) and the [audit](audits/2026-12-14-tuning-code-research-audit.md).
