# Harley Delphi J1850 research draft

**Status: research-only, not enabled in REA's product or package.**

The request to unlock the full Harley tuning family was narrowed to a first
research target of older Harley Delphi J1850/MT05-era systems. No exact ECU
part number, model year, market, calibration image, map definition, J1850
capture, checksum specification, authorization material, or recovery procedure
has been supplied. Those omissions are material: “Harley Delphi” is a family
of different hardware/software combinations, not one safely interchangeable
format.

## What is currently implemented

`scripts/inspect_harley_delphi.py` is a bounded static inspector for a local
image. It:

- hashes the input and reports its size;
- searches the first 4096 bytes for a `Delphi` marker;
- reports two bounded header windows at offsets `0x3E` and `0x52` as
  candidate metadata observations without exposing their contents by default;
- reports source-derived candidate coordinate windows when the bytes are
  present, truncated, or absent:
  - file offset `0x00000`, length `0x28000`, candidate read address
    `0x7D8000`;
  - file offset `0x1C000`, length `0x4000`, candidate read address
    `0x7F4000`;
- reports bounded SHA-256 and entropy observations for those windows;
- preserves uncertainty in JSON output.

The coordinates are derived from public research previously reviewed for this
project. They are **not** an XDF, map definition, file-layout specification,
checksum rule, fitment statement, or write protocol. A short or different image
is not padded or forced into that geometry.

The inspector never executes the input, contacts an ECU, opens a serial/J1850
transport, calculates or repairs a checksum, edits bytes, generates an output
image, or writes a device. `--show-candidate-text` is an explicit opt-in and
may reveal sensitive identifiers; the default report only emits bounded
statistics and digests.

`scripts/analyze_harley_j1850.py` is a separate bounded, passive text-log
analyzer. It accepts J-prefixed frames, colon-delimited frames such as TSM32
RTT logs, and unadorned hexadecimal lines; verifies the public J1850 CRC-8;
reports destinations, sources, known telemetry/DTC/identity patterns, and
passively classifies public diagnostic request/response shapes; and keeps
human-readable logger annotations separate from raw-frame evidence. A
recognized DTC-clear request is marked as mutating and excluded, never
replayed. Identity response bytes are hashed by default. Parsed frame records
and raw identity values require explicit bounded opt-ins. It also accepts legacy
HarleyDroid CSV logs, including gzip-compressed `.log.gz` files, and hashes VIN,
ECM part-number, and calibration-ID fields by default. Gzip expansion is
bounded separately from the compressed input budget. These CSV fields remain
logger claims, not independently verified ECU identity. The analyzer does not
open a serial/J1850 transport, transmit a frame, derive a key, repair a
checksum, or mutate an ECU.

`scripts/build_harley_evidence_manifest.py` combines those two bounded
observers into a privacy-conscious local manifest. It records artifact size and
SHA-256, stores image/capture observations without raw frame retention, omits
local paths by default, and marks every target/map/checksum/device gate as
`unknown`. `--include-paths` is an explicit private-evidence opt-in, and
existing output manifests are never overwritten. The manifest builder only
reads the supplied files and creates a report; it does not promote an artifact
to a target profile.

Example:

```sh
python3 scripts/inspect_harley_delphi.py --json /absolute/path/to/image.ori
python3 scripts/analyze_harley_j1850.py --json /absolute/path/to/passive.log
python3 scripts/build_harley_evidence_manifest.py \\
  --image /private/path/image.ori \\
  --capture /private/path/passive.log \\
  --output /private/path/harley-evidence.json
python3 scripts/test_harley_delphi.py
python3 scripts/test_harley_j1850.py
python3 scripts/test_harley_evidence_manifest.py
```

These scripts are intentionally not listed as official CLI/MCP capabilities
or in package exports. They are exploratory artifacts for collecting evidence
needed for a future scope decision.

## Source-pinned public research reviewed on 2026-12-08

A source ledger with pinned commits and the full evidence disposition is in
[`docs/audits/2026-12-08-harley-delphi-public-research.md`](../audits/2026-12-08-harley-delphi-public-research.md).
The short conclusion is important for scope:

- [`rob9206/lawflo` at `6255518`](https://github.com/rob9206/lawflo/tree/6255518dc9118d960efa42d6d9dc975926bbd579/ZOOSH_ECU-main/HarleyECUTool)
  and the research that cites it describe a candidate **CAN/ISO-TP Delphi**
  layout: 160 KiB at `0x7D8000`, with a 16 KiB slice at file offset `0x1C000`
  (read address `0x7F4000`) and a source-reported write address `0x4000`.
  A byte comparison is reproducible within one published sample, but its dump
  metadata has blank/zero identity and checksum fields, derived artifacts are
  not independent ECU samples, and the source's subprojects disagree on some
  wiring details. This is not evidence for the first target of older Harley
  Delphi J1850/MT05 hardware.
- [`ahardkore/GuzziOnBoard` at `53f02da`](https://github.com/ahardkore/GuzziOnBoard/tree/53f02da79801ae377bae0306193c42f1c98aca2b)
  labels the associated CAN memory path experimental and synthetic-tested and
  leaves fitment, checksum/signature, hardware, and recovery validation open.
  Its separate `harley_j1850.py` adapter is read-only, CRC-checking,
  identity/snapshot/DTC research with synthetic fixtures only; it does not turn
  either path into a validated REA capability.
- [`rusefi/rusefi_documentation` at `1d93592`](https://github.com/rusefi/rusefi_documentation/tree/1d9359247f3366672606c86c5a3fab1684845e8b)
  records Delphi case labels/assembly numbers and board markings for
  `MC9S12XEP768` and `TC265`, but explicitly does not establish vehicle
  application, harness terminals, bus, or calibration fitment. It is useful for
  rejecting ambiguous hardware matches, not for importing a profile.
- [`HarleyDroid EVO` at `668b63e`](https://github.com/QuickosssLabs/HarleyDroidEVO/tree/668b63efc05977eb65cb8e84e597ae2205355d4c),
  [`HarleyDroid` at `0268f3c`](https://github.com/stelian42/HarleyDroid/tree/0268f3cbfe4432b6f5b1e911181aea6c1181d5b9),
  and [`vpw-sniffer` at `37aa6f9`](https://github.com/bbutka/vpw-sniffer/tree/37aa6f974615154419bc28eb9cf9f9cfb804ade0)
  are useful J1850/VPW diagnostic, passive telemetry, capture, and CRC-test
  references only. The older parser exposes ECM part-number, calibration-ID,
  software-level, and VIN response fragments, but not a calibration image or
  write path. Its older diagnostic schedule uses identity requests `3C01`–`3C04`,
  `3C0B`, `3C0F`–`3C11` and DTC query `1952FF00`, with expected identity
  responses `0C F1 10 7C <selector>` and DTC responses `6C F1 <target> 59`.
  The same class contains a DTC-clear `14` action; that mutating diagnostic
  path is excluded. [`j1850decoder` at `4108e2d`](https://github.com/matsekberg/j1850decoder/tree/4108e2de727a8463fb3bced0efde663b5f76297d)
  adds an interpreted Sportster sample. Its [issue 2](https://github.com/matsekberg/j1850decoder/issues/2)
  is the one partial target lead found in the additional search: a user
  identifies a 2006 FatBoy/Softail and reports useful J1850 sampling after
  connecting a common ground. It includes no ECU part number, calibration ID,
  raw capture, image, or fitment record, so it does not clear the target gate.
  [`J1850-VPW-Arduino-Transceiver-Library` at `ec00377`](https://github.com/matafonoff/J1850-VPW-Arduino-Transceiver-Library/tree/ec00377b874c8fb61dcf5c9c8629b2f667127bbc)
  is a generic transport library with a Harley troubleshooting thread.
- [`TSM32` at `9b74a79`](https://github.com/KilotonneEquivalent/TSM32/tree/9b74a792d17b58d7cf981afbdf384155b6c1eea2)
  is a 2004 Sportster-oriented TSM replacement with detailed J1850 VPW timing,
  CRC, frame destinations, KWP DTC `0x59`, read-only monitoring, and logs. It
  is strong older-bus/diagnostic evidence but not an ECM calibration tool.
  [`DIGTACHO` at `cfbd3e2`](https://github.com/momex/DIGTACHO/tree/cfbd3e229d68d0c57437181a14c3baa9ea1d0047)
  adds a Sportster-through-2014 embedded tachometer implementation, while
  [`HarleyJ1850GPS` at `eb9bd3d`](https://github.com/tz1/HarleyJ1850GPS/tree/eb9bd3d880e7764d0e75d4cb7d946dcca6e82103)
  adds timestamped J1850/GPS logging and wiring notes. Both are telemetry or
  capture references only.
- [`harley_alternativas_argentina` at `6c66f0c`](https://github.com/alvarogonzalezferrer/harley_alternativas_argentina/tree/6c66f0cf05d00d329162f63ba769edc0132f5dd7)
  provides a user-authored fitment/wiring note distinguishing 2007–2013
  four-pin Delphi/J1850 Sportsters from later six-pin/CAN cases, while
  explicitly saying its command list was found by trial and error. [`ESP32-HD`
  at `fa38946`](https://github.com/zulea1/ESP32-HD/tree/fa38946d4cf7e4a6a2e471bdaf7b62848c9186ec)
  is modern Harley CAN/UDS diagnostic code whose README defers J1850 and ECM
  map read/write. These sources do not provide a Harley calibration map,
  checksum provider, flash authorization, or recovery procedure.
- [`Performance-Harley-Davidson-Tuning` at `a3250e4`](https://github.com/aaronlumen/Performance-Harley-Davidson-Tuning/tree/a3250e460e1781b8f594e1b400e5a05058d23534)
  contains Centurion `.ori` tune containers but no reusable XDF, map schema,
  transport, or checksum specification. [`Harley-Davidson-TC265` at `f4aa1e3`](https://github.com/jakka351/Harley-Davidson-TC265/tree/f4aa1e3197da9d21e95b90cf7dc762c694410356)
  concerns a different, later ECU and is incomplete. [`Njavris/m05.2` at `e71e243`](https://github.com/Njavris/m05.2/tree/e71e243273d5fd626ee296b88c390da58472556c)
  is a non-Harley Mash MT05.2 analysis; its target-specific security and
  checksums must not be ported by label. [`ECUDelphiMT05` at `5256039`](https://github.com/ajfemia/ECUDelphiMT05/tree/525603936e897f12d6a53e8d64427758d8bce1bc)
  is another non-Harley Chinese-motorcycle CAN/Arduino project and reinforces
  that the `MT05` label alone is insufficient identity. The reviewed
  commercial pages provide capability claims, not reusable algorithms or
  recovery evidence.
- [`HUD ECU Hacker`](https://netcult.ch/elmue/HUD%20ECU%20Hacker/) explicitly
  warns that generic Delphi MT05/MT05.2 support does not imply Harley MT05
  support. The historical HOSSTune lead was not inspectable because its
  referenced repository returned 404.

**Research result:** no reviewed source establishes the exact older Harley
Delphi J1850/MT05 image, map definition, checksum/signature behavior,
authorized transport, or recovery procedure required by this proposal. The
source claims therefore do not advance the current evidence status from “none
yet.” No external binary, firmware, customer artifact, authentication payload,
or write code was copied into REA.

**Handoff status:** the public-search phase is complete at this evidence
boundary. REA can perform static image inspection, passive J1850 log analysis,
identity/DTC-shape review, and evidence-manifest preparation. It cannot yet
select a universal calibration profile, edit/export a target-specific map, read
or back up an ECU, or write/flash/recover one. Moving beyond this boundary
requires the exact target tuple and lawfully owned image/capture described by
the intake template below.

## Evidence gaps before offline tuning

The structured intake template in
[`docs/proposals/harley-delphi-target-intake.md`](harley-delphi-target-intake.md)
records target identity, image provenance, passive-capture provenance, map gates,
and live-capability blockers without storing VINs, credentials, or customer
artifacts in Git.

A real offline map editor/exporter requires all of the following for one exact
ECU/software family, not for a generic “Harley” label:

1. A lawfully obtained, self-owned image with stable provenance and exact ECU
   identity, software/calibration number, hardware revision, market, and image
   geometry.
2. A trusted map definition (XDF or equivalent) whose offsets, dimensions,
   endianness, scaling, axes, limits, and reserved bytes are independently
   checked against that exact image family.
3. A reproducible checksum/signature specification, including which bytes are
   covered, stored checksum locations, byte order, seed/polynomial or other
   parameters, and negative/positive fixtures. A matching CRC is not by itself
   proof of OEM acceptance.
4. Tests using multiple known-good and intentionally modified images, with
   unchanged bytes outside selected maps and explicit refusal on unknown
   identity or incomplete geometry.
5. A reviewable export that preserves original bytes, records every changed
   range, includes before/after digests, and never silently edits an image when
   its definition or checksum state is unknown.

None of those inputs is currently present in this branch. The prior static
installer work found no Harley XDF or calibration asset in the Rexxer, EcmSpy,
or TunerPro installers: Rexxer exposed a proprietary PWG architecture and
generic checksum method names, EcmSpy contained Buell DDFI datasets, and
TunerPro contained a generic GM `$6E` XDF plus generic VPW/OBD/editor and
hardware-plugin support. None establishes a Harley Delphi J1850 map or
checksum implementation.

## Additional gates before hardware read or write

Live capability is a separate proposal and remains blocked. Before even a
read-only device workflow, the project would need an exact target identity,
self-owned physical test hardware, a captured and reviewable J1850 exchange,
transport timing/addressing, complete read geometry, timeout/retry behavior,
and a verified backup/readback process. A device command that appears to read
or download data is not enough to establish that it is safe across the family.

Before any write/flash operation, the maintainer decision must explicitly cover
execution and mutation authority, exact target selection, authorization,
preconditions, power-loss/recovery behavior, immutable backup requirements,
checksum/signature handling, cancellation/cleanup, and real-hardware
verification. The current branch has no such decision or evidence, so it must
not expose or enable write/flash commands. A disclaimer or an “authorized use
only” label would not resolve those gaps.

## Non-goals of this draft

- no universal Harley family profile;
- no J1850 flasher or diagnostic transport;
- no ECU identification or security-access/key derivation;
- no commercial protection or authorization bypass;
- no checksum provider inferred from Rexxer method names;
- no XDF or calibration maps copied from unverified public collections;
- no write, flash, recovery, or live-memory mutation.
