# Evidence needed to close the independent-confirmation blockers

This is an intake checklist for **existing, owner-authorized evidence**. It is
not an instruction to connect to an ECU, unlock it, read it, erase it or program
it. Do not perform write/erase operations to satisfy this checklist. Redact VIN,
owner details, account data and unrelated identifiers where appropriate while
preserving an internally consistent ECU/firmware identity.

## Every submitted artifact

- Source/owner authorization and whether redistribution is allowed.
- Original filename, byte size and SHA256 of the unmodified original.
- Tool/firmware version, ECU family and firmware/calibration identifier, as
  already recorded in the artifact. Unknown values remain unknown.
- Whether it is an original read/capture/firmware or transformed/exported data;
  record any transformation and keep original and derived hashes separate.
- Independent provenance: state whether it comes from the same vendor codebase
  as these utilities. Another copy/version of that code is corroboration, not
  automatically an independent confirmation source.

## Security confirmation

For each claimed family/security path, an existing accepted trace or independently
sourced ECU-side implementation must distinguish:

1. ECU/firmware identity and security subfunction/level.
2. Received seed bytes in wire order, without reformatting them as host-endian
   integers; corresponding transmitted key bytes.
3. The raw positive-acceptance response and enough surrounding existing trace
   to distinguish it from a timeout, stale buffer or negative response.
4. Original transport framing, timestamps/units, capture direction and parser
   assumptions, if it is a trace.

One synthetic pair is not confirmation. Isolated execution of the same vendor
binary is not a second source. Apply independently to both 7SM selectors and
the distinct MIU G3 writer versus reader/EEPROM paths. MIU Reader and Writer
arithmetic differ; do not infer applicability merely from the MIU label.

## Geometry confirmation

Provide a matched independent memory definition or existing accepted read trace
that identifies logical base, extent, addressing unit and applicable ECU. A
physical-sector claim additionally needs physical organization/sector boundaries,
not merely a requested range, output file size, allocation or calibration table
address. Keep flash, EEPROM, aliases, boot/protected regions and host image
representation separate.

If an authorized XDF is used, retain its hash and quote the exact applicable
**geometry-definition text/XML**, with file identity and location. Do not infer
geometry from the highest table address. No XDF geometry was used by the current
reports. MIU G4 and 11MP geometry remain specifically unrecovered, and the
reason is now artifact-derived rather than assumed: their only readers in
`GuzziCanDiag_V0.02.exe` (`0x4825aa`; count step `0x46cf9c`, record loop
`0x46d09a`) enumerate records by 1-based index and never request an address
([MIUG4-11MP-storeddata.md](MIUG4-11MP-storeddata.md)). A capture of either
path would yield an ordered record table, so it could confirm the read
procedure but **cannot by itself** yield a memory map. Geometry from these
families needs an explicit memory-service definition or a capture taken with a
tool that uses one.

## Checksum confirmation

- Existing unmodified stock image/read with identity, exact size, representation
  and original hash; do not distribute it without permission.
- An independent checksum definition/implementation or trustworthy expected
  checksum/acceptance evidence. Record ranges and inclusivity explicitly.
- For 7SM: test the requested two-range split, minus-one and complement-pair
  behavior separately from transfer transformation. The stock-read confirmation
  is still missing; host preprocessing is not a substitute.
- For 15x: distinguish encoded input from the decoded working buffer; verify
  dynamic start selection, target/correction locations and per-variant scope.
- MIU G3/59M prior checksum results remain [R] where not revalidated. Do not
  rederive unrelated checksums merely to label the family complete.

## Session/programming-sequence confirmation

Only use a lawfully existing authorized capture or independently sourced
implementation. It must identify ECU/firmware, tool version, request/response
order, original delays/timestamp units, negotiated block sizes, address/count
encoding, status/error branches and final accepted completion. A successful
response to one helper is not a complete sequence. Distinguish idle cleanup,
transfer exit, verification and actual programming completion.

MIU1/MBC1 specifically still lack the requested verified programming sequence/
capture. MBC1 reader security does not establish a writer. No such capture was
fabricated, obtained or replayed in this session.

## Acceptance decision

Keep two separate checklists per obligation:

- Static reconstruction complete, exact artifact hashes/VAs and assumptions
  documented, synthetic tests repeatable where applicable.
- Independent source actually corroborates the claimed component with matched
  identity/applicability; discrepancies investigated, not normalized away.

A family is done only when every in-scope obligation satisfies both applicable
checks. Leave missing items OPEN and name the required evidence. Packaging,
passing regressions, vendor-code agreement or an exhaustive-looking table does
not satisfy the second check.
