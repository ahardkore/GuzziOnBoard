# Biketune research patch: integration and evidence boundary

The imported audit documents are preserved as research leads, not independently verified
facts. The purported Android package, app, captures and vendor pages were not supplied to this
integration. Store claims, package identity, hashes, quoted strings and data-pack contents
are therefore attributed to the patch's author, not verified by this project. External data
was not imported. Research is not a compatibility list, tuning definition or flash procedure.

## Corrections

- ELM `ATFCSM0` selects **automatic CAN ISO-TP flow control**, not user-defined mode,
  and does not configure a K-line frame checksum. `ATFCSH` and `ATFCSD` are CAN flow-control
  settings. A list of literals is not a capture or an ordered connect sequence.
- KWP `1A` is Read ECU Identification, not StartDiagnosticSession (`10`). A mention of
  `StartCommunication` (`81`) does not establish the framing or timing of a real session.
- Identifiers and error messages referring to coding signatures do not reveal an algorithm,
  where it executes, its write order, or whether it is BMW Secure Coding 2.0. No signing,
  write, adapter capability or vehicle support was enabled on this evidence.
- The alleged Ducati `CRC8_SAE_J1850` strings are leads, not confirmation of vehicle,
  parameters, checksum position, covered bytes, or ECU acceptance. Encrypted assets and
  reported library unlocking behavior were not independently checked.

## What is integrated

Tools → General → **Frame checksum comparison** is a browser-local research calculator.
It compares a user-selected checksum byte against a user-selected inclusive byte range using
sum-8, XOR, or standard CRC-8/SAE-J1850 (poly 1D, init FF, xorout FF, no reflection;
check `123456789` → `4B`). It supports the reported D0–D6 and D1–D7 windows when supplied
as indices, but neither chooses those ranges nor identifies a protocol. It cannot read or
write an ECU or alter an image. A match can be coincidental and is never flash readiness.
Existing KWP frame checksums and image-checksum providers remain independent and unchanged.

The imported `scripts/biketune-checksums.mjs` and `scripts/biketune-checksum-hunt.mjs` are
local static research tools. The hunt scans ASCII leads, not behavior; encrypted, oversized,
unsupported or deeply nested content may be skipped. A real device capture and independent
known-good examples are necessary before any protocol or vehicle-specific claim. Never
redistribute third-party app bundles, proprietary data, or private vehicle captures.

## Tests

Run `node --test tests/unit/audits/*.test.mjs` for the imported tools and calculator,
and `python -m pytest tests/test_frame_checksum_research.py` for integration guards.
No physical ECU, adapter, genuine proprietary package or live coding session was tested.
