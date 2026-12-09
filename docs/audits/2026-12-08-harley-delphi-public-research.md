# Harley Delphi public-research audit

**Review date:** 2026-12-08
**Scope:** public repositories and product pages relevant to the first target of
older Harley Delphi J1850/MT05-era ECUs and the eventual goal of offline tuning,
read/backup, and write/flash.
**Disposition:** research evidence only; no external binary, customer artifact,
firmware, map definition, checksum implementation, transport implementation, or
write path was copied into REA.

## Executive conclusion

The public material improves the list of hypotheses and experiments, but does
not clear any product capability gate. The strongest recurring candidate is a
**CAN/ISO-TP Delphi arrangement described for approximately 2014–2020**, not an
identified older Harley J1850/MT05 target. The repeated candidate geometry is a
160 KiB calibration read at `0x7D8000` with a 16 KiB slice at file offset
`0x1C000` (read address `0x7F4000`) and a source-reported write address of
`0x4000`. That geometry is useful for bounded static inspection only.

No reviewed source supplies the complete, independently validated tuple needed
for safe support:

```
exact ECU part and software identity
+ self-owned image and matching map definition
+ checksum/signature specification and positive/negative fixtures
+ target-specific authorized transport capture
+ backup/readback and power-loss recovery procedure
```

Therefore REA remains research-only. In particular, the public claims do not
establish Harley fitment, checksum safety, authorization, recovery, or flash
safety.

The follow-up REA static pass is recorded in
[`2026-12-08-rea-harley-reference-analysis.md`](2026-12-08-rea-harley-reference-analysis.md).
It pins the source-import manifests and selected file hashes, records the
managed PE/member inspections, and keeps the native search/trace provider gap
explicit. The follow-up did not execute any source, installer, updater,
transport, ECU, or hardware.

## Source ledger

The references below are pinned to the commit or URL reviewed. A source's own
claim is recorded as a claim; it is not promoted to REA evidence merely because
it is public or executable.

| Source                                                                                                                                                                                                                                                                                                                                                                                                                                                 | What was observed                                                                                                                                                                                                                                                                                                                | REA disposition                                                                                                |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| [`ahardkore/GuzziOnBoard` at `53f02da`](https://github.com/ahardkore/GuzziOnBoard/tree/53f02da79801ae377bae0306193c42f1c98aca2b) [`docs/HARLEY_TUNING.md`](https://github.com/ahardkore/GuzziOnBoard/blob/53f02da79801ae377bae0306193c42f1c98aca2b/docs/HARLEY_TUNING.md) and [`guzzionboard/protocol/harley_j1850.py`](https://github.com/ahardkore/GuzziOnBoard/blob/53f02da79801ae377bae0306193c42f1c98aca2b/guzzionboard/protocol/harley_j1850.py) | Repeats the candidate 160 KiB/16 KiB layout, calls the associated CAN memory path experimental and synthetic-tested, and provides a separate read-only J1850 identity/snapshot/DTC adapter with CRC checks. The adapter states that it has no memory, security, actuator, or fault-clear operation and is synthetic-tested only. | Research lead only. No code or payload imported; its diagnostic adapter does not establish calibration access. |

| [`rob9206/lawflo` at `6255518`](https://github.com/rob9206/lawflo/tree/6255518dc9118d960efa42d6d9dc975926bbd579/ZOOSH_ECU-main/HarleyECUTool) [`HarleyECUDump`](https://github.com/rob9206/lawflo/tree/6255518dc9118d960efa42d6d9dc975926bbd579/ZOOSH_ECU-main/HarleyECUDump) | Publishes a Delphi CAN/ISO-TP/UDS tool, candidate memory coordinates, capture-derived authentication, and sample dump/tune artifacts. | Unvalidated third-party claims; not a Harley J1850/MT05 proof and not a safe programming specification. |
| [`rusefi/rusefi_documentation` at `1d93592`](https://github.com/rusefi/rusefi_documentation/tree/1d9359247f3366672606c86c5a3fab1684845e8b) [`OEM-Docs/Harley/Harley-Davidson-OEM-ECM-photo-markings.md`](https://github.com/rusefi/rusefi_documentation/blob/1d9359247f3366672606c86c5a3fab1684845e8b/OEM-Docs/Harley/Harley-Davidson-OEM-ECM-photo-markings.md) | Photographed/transcribed Delphi case labels show H/W `41000706` with shipped assembly `41000677` and H/W `41000509` with shipped assembly `41000599`; board photos identify one Freescale `MC9S12XEP768` and one Infineon `TC265`. The document explicitly says the photos do not establish vehicle application or harness-terminal functions. | Hardware-marking and target-intake evidence only; no J1850/CAN session, image, map, checksum, or fitment proof. |
| [`QuickosssLabs/HarleyDroidEVO` at `668b63e`](https://github.com/QuickosssLabs/HarleyDroidEVO/tree/668b63efc05977eb65cb8e84e597ae2205355d4c) and [`stelian42/HarleyDroid` at `0268f3c`](https://github.com/stelian42/HarleyDroid/tree/0268f3cbfe4432b6f5b1e911181aea6c1181d5b9) | J1850/VPW capture and diagnostic requests, including model/year caveats; the parser exposes ECM part-number, calibration-ID, software-level, and VIN response fragments. The original diagnostic schedule uses identity commands `3C01`–`3C04`, `3C0B`, `3C0F`–`3C11` and DTC query `1952FF00`; it also contains an explicit DTC-clear `14` action. EVO documents passive CAN/HDLAN telemetry and does not claim active CAN programming. | Diagnostic/capture and identity evidence only; the DTC-clear action is mutation and excluded. No calibration image read/write support inferred. |
| [`KilotonneEquivalent/TSM32` at `9b74a79`](https://github.com/KilotonneEquivalent/TSM32/tree/9b74a792d17b58d7cf981afbdf384155b6c1eea2) | A 2004 Sportster-oriented TSM replacement documents J1850 VPW timing, 3-byte headers, CRC, signal destinations, KWP DTC service `0x59`, and a read-only DTC monitor; project logs include CRC-checked bus frames. | Strong older-bus/diagnostic reference, but it is a TSM emulator and has no ECM calibration image, map definition, checksum, memory-transfer, or flash-recovery workflow. |
| [`momex/DIGTACHO` at `cfbd3e2`](https://github.com/momex/DIGTACHO/tree/cfbd3e229d68d0c57437181a14c3baa9ea1d0047) | PIC18F2553 Sportster 883/1200 tachometer source for J1850 VPW through 2014, with frame semantics for RPM, speed, gear, temperature, and CRC/VPW timing code. | Older telemetry/physical-layer reference only; no ECU calibration or programming evidence. |
| [`tz1/HarleyJ1850GPS` at `eb9bd3d`](https://github.com/tz1/HarleyJ1850GPS/tree/eb9bd3d880e7764d0e75d4cb7d946dcca6e82103) | ATtiny4313 logger merges timestamped Harley J1850 frames with GPS/PPS data and documents the J1850 input wiring; its own README says the J1850 path had not yet been tested in the shown excerpt. | Capture/telemetry lead only; no ECM identity, calibration, diagnostic write, or recovery evidence. |
| [`alvarogonzalezferrer/harley_alternativas_argentina` at `6c66f0c`](https://github.com/alvarogonzalezferrer/harley_alternativas_argentina/tree/6c66f0cf05d00d329162f63ba769edc0132f5dd7) | A user-authored Spanish scanner note distinguishes 2007–2013 four-pin Delphi/J1850 Sportsters from 2014–2020 six-pin systems and warns that some 2011+ models use CAN/HDLAN; it says the J1850 commands were found by trial and error, not official HD documentation. | Useful fitment/wiring lead with no independent calibration evidence; preserve as unverified. |
| [`matsekberg/j1850decoder` at `4108e2d`](https://github.com/matsekberg/j1850decoder/tree/4108e2de727a8463fb3bced0efde663b5f76297d) and [issue 2](https://github.com/matsekberg/j1850decoder/issues/2) | Arduino VPW decoder README includes an interpreted Harley Sportster capture; the issue body identifies a user's target as a 2006 FatBoy and the follow-up says useful sampling began after a common ground was connected. | This is the one partial target lead found in the additional search: source-reported 2006 FatBoy/Softail plus J1850 reception, but no VIN, ECU label/part number, calibration ID, raw capture, image, or independent fitment record. It remains insufficient for an exact target tuple. |
| [`matafonoff/J1850-VPW-Arduino-Transceiver-Library` at `ec00377`](https://github.com/matafonoff/J1850-VPW-Arduino-Transceiver-Library/tree/ec00377b874c8fb61dcf5c9c8629b2f667127bbc) and [issue 16](https://github.com/matafonoff/J1850-VPW-Arduino-Transceiver-Library/issues/16) | Generic VPW transceiver documentation says its tested vehicle was a Chrysler; a Harley issue discusses bus reception and Arduino wiring but not ECU semantics. | Transport experimentation only; no Harley-specific diagnostic or calibration proof. |
| [`bbutka/vpw-sniffer` at `37aa6f9`](https://github.com/bbutka/vpw-sniffer/tree/37aa6f974615154419bc28eb9cf9f9cfb804ade0) | Receive-only ESP32-S3/6N137 VPW sniffer scaffold with J1850 framing and CRC tests. | Useful synthetic/capture harness lead; no ECU programming or map evidence. |
| [`zulea1/ESP32-HD` at `fa38946`](https://github.com/zulea1/ESP32-HD/tree/fa38946d4cf7e4a6a2e471bdaf7b62848c9186ec) and [release `v12_build_13`](https://github.com/zulea1/ESP32-HD/releases/tag/v12_build_13) | Modern Harley 500-kbit/s HS-CAN/UDS tester with module IDs, VIN/calibration-ID reads, M8 live-input layout tables, actuator/configuration writes, and ECM/BCM security routines. The README explicitly says J1850 and ECM map read/write are future work. The open issue for a 2017 Street Glide Special M8 107 has zero comments. Static source review found no calibration image/map editor, checksum/signature handler, or UDS calibration transfer workflow; its safe boot recovers the ESP32 firmware only. | Modern CAN/UDS diagnostic and security-routine evidence only. The repository does not establish the exact 2017 Street Glide Special ECM tuple, image provenance, map definitions, calibration backup/readback, authorized calibration write path, or ECU recovery, and it does not bridge to older Harley J1850/MT05 support. Receipt: `/tmp/rea-esp32-hd-harley-receipt.json`. |
| [`inklit/livewire-s2-can-db` at `b2245fe`](https://github.com/inklit/livewire-s2-can-db/tree/b2245fe956b79fa9fbf558c03962d2b67bd4c4b7) | Exact-model **2024 LiveWire S2 Del Mar** secondary-CAN DBC plus a source-recorded UDS `0x22` DID catalog across nine modules. It records passive broadcast decoding, CRC-8/SAE-J1850 E2E checks, security-seed observations, and bare service/NRC probes; no `0x34`–`0x37` transfer record or calibration image is present. | Exact-model modern CAN/UDS diagnostic and telemetry lead only. The DBC CRC protects observed bus frames, not a calibration image; UDS/DID and service observations do not establish map, authorized transfer, readback, or recovery support. |
| [`stsepelin/zeppl` at `54b8957`](https://github.com/stsepelin/zeppl/tree/54b8957e29c4855d7e1e17ddc99d5424e65c60ee) | A separate exact-model 2009 Harley-Davidson VRSCF Muscle project implements and documents J1850 VPW receive/decode, instrument-module keep-alive replay, and read/clear DTC exchanges. Its docs record 312 clean keep-alive sends on a live bike with the stock cluster attached, while stock-cluster removal remains open. No ECM calibration image, map definition, checksum/signature handling, or calibration read/write path is present. | Useful older Harley J1850/diagnostic and physical-layer reference, not an ECM tuning capability. It narrows the false-positive boundary: exact model plus validated J1850 traffic still does not clear image/map/checksum/authorization/recovery gates. |
| [`ajfemia/ECUDelphiMT05` at `5256039`](https://github.com/ajfemia/ECUDelphiMT05/tree/525603936e897f12d6a53e8d64427758d8bce1bc) | A Delphi MT05 project for small Chinese motorcycles uses CAN/Arduino and model-based tooling; no Harley identity is established. | Negative/adjacent evidence: the `MT05` label alone is not sufficient target identity. No Harley logic imported. |
| [`aaronlumen/Performance-Harley-Davidson-Tuning` at `a3250e4`](https://github.com/aaronlumen/Performance-Harley-Davidson-Tuning/tree/a3250e460e1781b8f594e1b400e5a05058d23534) | A 69-file dyno-tune collection with 28 `.ori` containers and 12 `.cfg` records; bounded inspection found 14 exact `.ori` duplicate pairs, cleartext Delphi/header-like metadata in 22 containers, and Harley/TechnoResearch/Centurion markers in every `.cfg`. No XDF, map schema, transport, or reusable checksum specification was found. | Static container-format and artifact-provenance lead only. Customer artifacts, sensitive values, and tune bytes were not copied. |
| [`kaivyy/ApexECUVault` at `9fb8f2f`](https://github.com/kaivyy/ApexECUVault/tree/9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b/01_MOTORCYCLES/HARLEY_DAVIDSON_INDIAN/DELPHI_DYNO_TUNES) | A later public dossier with 14 `.ori` artifacts and a README asserting broad Delphi/flash/checksum coverage. The pinned target directory has no map definition, capture, checksum implementation, or recovery procedure. | Static artifact-provenance lead only. README-to-byte MD5 agreement does not establish target fitment or acquisition provenance; customer-associated names and values were not reproduced. |
| [`kaivyy/kiviTuner` at `74c4f6a`](https://github.com/kaivyy/kiviTuner/tree/74c4f6a3f2b78d6239f09c81da10bbcf0bee45b5) | Cross-platform calibration/checksum/flashing software whose external-corpus tests include one Harley/Delphi label and one Harley/Centurion label. The source registry has no Harley checksum or J1850/MT05 profile; the referenced corpus is not in the repository. | Adjacent generic tooling only. The gated tests report aggregate corpus results and do not require the Harley case to be detected, verified, or repaired; no live-hardware proof is claimed. |
| [`jakka351/Harley-Davidson-TC265` at `f4aa1e3`](https://github.com/jakka351/Harley-Davidson-TC265/tree/f4aa1e3197da9d21e95b90cf7dc762c694410356) | Short notes about a TC265 controller, security, secondary bootloader, memory read, and `0x34`/`0x36` programming services. | Different ECU generation and incomplete specification; do not generalize to older J1850/MT05. |
| [`Njavris/m05.2` at `e71e243`](https://github.com/Njavris/m05.2/tree/e71e243273d5fd626ee296b88c390da58472556c) | Reverse engineering of a **Mash Black Seven** Delphi MT05.2/XC164 target, including KWP2000/CAN, target-specific security, memory services, and checksummed blocks. | Adjacent non-Harley research only. It demonstrates why an MT05 label is insufficient; no checksum, security, or map logic is portable by assumption. |
| [`earnaz/Harley-Davidson-CAN-Bus` at `835a1bc`](https://github.com/earnaz/Harley-Davidson-CAN-Bus/tree/835a1bccb1cdee0369e120f4a134fbb0bde3564d) | Model-specific Harley CAN sniffer/telemetry observations. | CAN observation only; no blanket fitment or calibration support. |
| [`HUD ECU Hacker`](https://netcult.ch/elmue/HUD%20ECU%20Hacker/) | Explicitly warns that generic Delphi MT05/MT05.2 support does not imply support for Harley MT05 hardware, firmware, or wiring. | Negative evidence against cross-family inference. |
| [`BitBox Harley Delphi catalog`](https://www.bitsoftware.com/bitbox/catalog/13), [`OldSkullTuning Delphi XDF list`](https://oldskulltuning.com/tunerpro-maps-for-all-harley-davidson-with-ecu-delphi/), and [`TC265 listing`](https://oldskulltuning.com/harley-davidson-my2021-ecu-delphi-tc265-remap-with-tunerpro/) | Commercial pages advertise distinct ECU coverage, maps, read/write, or checksum handling. | Capability marketing is not a reusable algorithm, definition, authorization, or recovery proof. |
| [`1130cc HOSSTune discussion`](https://www.1130cc.com/threads/any-open-source-delphi-software-yet.141387/) | Historical lead to an open-source Harley programming project; the referenced original repository returned 404 during review. | Lead not independently inspectable; no code or claims promoted. |

The local installer findings remain in
[`docs/audits/2026-12-08-motorcycle-installer-inventory.md`](2026-12-08-motorcycle-installer-inventory.md): Rexxer exposes a proprietary PWG architecture and generic checksum method names,
EcmSpy exposes Buell DDFI datasets, and TunerPro's verified Free/RT payloads
contain a generic GM `$6E` XDF plus generic VPW/OBD/editor and hardware-plugin
support. None contains a validated Harley Delphi J1850/MT05 definition.

## Partial target lead from the additional search

The additional GitHub search produced one useful but incomplete target lead:
`matsekberg/j1850decoder` issue 2 identifies the operator's motorcycle as a
**2006 FatBoy** and says that a useful J1850 sample became available after a
common ground was connected. The pinned repository commit
[`4108e2d`](https://github.com/matsekberg/j1850decoder/tree/4108e2de727a8463fb3bced0efde663b5f76297d)
contains an interpreted Sportster sample, while the target/year statement and
successful reception are in the separate
[issue](https://github.com/matsekberg/j1850decoder/issues/2). This supports the
following source-reported partial tuple only:

| Field                                   | Value                                          | Evidence status                                        |
| --------------------------------------- | ---------------------------------------------- | ------------------------------------------------------ |
| Motorcycle                              | 2006 Harley-Davidson FatBoy / Softail          | source-reported in issue; not independently verified   |
| Bus                                     | J1850/VPW                                      | source-reported issue context; no raw capture attached |
| Reception                               | Useful sampling after common-ground connection | source-reported; no preserved frame file               |
| ECU manufacturer/part number            | unknown                                        | absent                                                 |
| Software/calibration ID                 | unknown                                        | absent                                                 |
| VIN or private identity reference       | unknown                                        | absent and should not be copied from a public issue    |
| Image/dump                              | unknown                                        | absent                                                 |
| Matching map/checksum/recovery evidence | unknown                                        | absent                                                 |

This is the closest public result to one older target, not a cleared intake. It
cannot select a Delphi profile, establish that the ECU was Delphi, or clear any
map, read, write, authorization, checksum, or recovery gate. A real handoff
still requires the exact ECU label/software tuple and a lawfully owned private
image or capture.

The repository now also contains the bounded
[`scripts/analyze_harley_j1850.py`](../../scripts/analyze_harley_j1850.py) passive
text-log analyzer. It verifies J1850 CRC-8 values, separates raw-frame
observations from pre-decoded logger annotations, passively classifies public
diagnostic request/response shapes, hashes identity response segments by
default, and does not open a transport or transmit any command. It also
accepts legacy HarleyDroid CSV logs and bounded gzip-compressed `.log.gz`
inputs, hashing CSV VIN, ECM part-number, and calibration-ID fields by default.
A recognized DTC-clear request is marked mutating and excluded rather than
replayed. This supports capture triage only; it does not establish calibration
meaning or programming capability. The companion
[`scripts/build_harley_evidence_manifest.py`](../../scripts/build_harley_evidence_manifest.py)
creates a local, privacy-conscious manifest from image and capture paths: it
preserves hashes and bounded observations, omits paths by default, refuses to
overwrite an existing output, and keeps all target/map/checksum/device gates
unknown. It is report generation only and does not make a target or capability
claim. As a bounded smoke check against the pinned TSM32 checkout, the analyzer
observed the following source-log facts:

- `docs/j1850_bench.log` (SHA-256
  `691edfcd5be89b0df1e6e05ab1900563205de9523b86e0da145c16f7724c2b48`,
  162,853 bytes) yielded 60 raw frame candidates, all CRC-valid, plus
  pre-decoded logger annotations including one displayed `P1010` DTC.
- `docs/j1850_live_capture.log` (SHA-256
  `d0c09ba9014d3e44068368e93e11e734441c06fe829ff88d3c0c026a0eb1189c`,
  84,714 bytes) yielded 145 raw frame candidates: 142 CRC-valid and 3
  CRC-invalid, plus separate pre-decoded RPM, MIL, SIL, speed, and DTC-reply
  annotations. One CRC-valid `0x54` clear-DTC response shape was observed;
  no clear request was issued by this analysis.

These are parser results over public log files; the human-readable values remain
logger claims unless the corresponding raw bytes are present. The smoke check
is not independent hardware validation and did not issue any command.

## Detailed findings

### 1. The recurring 160 KiB/16 KiB geometry is a hypothesis, not a family format

The lawflo source documents the following arrangement:

- calibration read: `0x7D8000`, length `0x28000` (163,840 bytes);
- writable tune claim: address `0x4000`, length `0x4000` (16,384 bytes);
- claimed correspondence: calibration file offset `0x1C000`, read address
  `0x7F4000`.

The public checkout contains a 163,840-byte `calibration_7D8000.bin` and
16,384-byte derived tune files. A local comparison of the published sample
confirmed that the 16 KiB derived file equals the calibration slice at
`0x1C000:0x20000`. That is a reproducible relationship **inside one public
sample**, not proof that the sample belongs to a known Harley ECU or that the
same mapping applies to another model, software revision, or J1850/MT05 unit.

The same checkout has multiple calibration/tune artifacts that are byte-identical
or derived from one another. Its `dump_info.txt` leaves part number, serial
number, calibration ID, and checksum at blank/zero values. The two tool
subprojects also provide conflicting wiring descriptions. These observations
reduce, rather than increase, independent validation of the claimed geometry.

The follow-up REA static audit found one stronger internal relationship: a
bounded ISO-TP reassembly of the checked-in `capture_example.txt` paired 652
`0x35` requests with 652 echoed `0x75` responses, including 640 reads from
`0x7D8000` through `0x7FFF00` at 256-byte intervals. The first 256 data bytes
of every response exactly reconstruct the published 163,840-byte calibration
file with SHA-256 `d5145f410e59dcbee4ebad2201084daab81b140d4b0e9b31c378f2cae4a49089`.
This establishes internal capture-to-file consistency, not independent vehicle
or ECU provenance: the capture remains repository-provided and the dump
metadata remains blank/zero. The same capture contains source-labeled candidate
identity fields: Part Number `41000057`, Calibration ID `0x026D`, and a
four-byte field labeled Checksum `0x23E1FABC`; its raw serial and ECU-info
fields are intentionally not reproduced. These are candidate values from one
capture, not independently verified target metadata. The full receipt and
limits are recorded in
[`2026-12-08-rea-harley-reference-analysis.md`](2026-12-08-rea-harley-reference-analysis.md).

### 2. Lawflo source history does not independently establish acquisition provenance

A pinned-history review adds a provenance limitation to the Lawflo material. At
`6255518dc9118d960efa42d6d9dc975926bbd579`, the public
`ZOOSH_ECU-main/HarleyECUDump` subtree has 44 files and only one path-history
entry. All 44 were added together by single-parent commit
`72a3000d3a586dbe5c73c25e99ae4f7edb56a339`; its parent has no such path. The
commit attributes author and committer to `doodle-rob` and carries a
`Co-authored-by: Cursor` trailer. The selected README, memory-map, dump, and
write/flash files likewise have only that one public history entry.

The README says the tool was “Reverse-engineered from PowerVision CAN traffic
analysis,” but the pinned history supplies no linked vehicle record, ECU label,
raw-capture hash, or independent acquisition record. The three checked-in
`dump_info.txt` files leave Part Number and Serial Number blank and report
`Calibration ID: 0x0000` and `Checksum: 0x00000000`. This does not invalidate the
source's claims or prove that private history does not exist; it means the
pinned public checkout cannot independently attribute its sample bytes or
capture to an exact ECU/software tuple. The machine-readable receipt is
`/tmp/rea-lawflo-provenance-receipt.json`, and the detailed discussion is in
the REA follow-up audit.

### 3. Protocol and authentication claims are not a checksum or safety result

The lawflo material describes 500 kbit/s CAN, physical IDs such as `0x7E0` and
`0x7E8`, ISO-TP/UDS services, a seed/key step, and a capture-derived
authentication transfer. Those details are useful for designing a future
passive or synthetic test harness, but the public sample does not establish:

- whether the source-labeled candidate part/calibration fields are
  independently tied to the captured image and a physical ECU;
- whether the authentication payload is bound to a VIN, device, or session;
- whether the sequence is read-only or changes ECU programming state;
- which bytes are calibration data versus metadata, trailers, or signatures;
- whether the `F1F2` field is an integrity value and what checksum/signature is
  required after an edit; or
- how to recover from a power, transport, authorization, or reset failure.

A file SHA-256, a readback match, an acknowledged transfer, or a plausible
UDS response is not an OEM calibration-integrity proof.

The source checkout itself preserves this uncertainty. `ecu_write.py` is marked
`INCOMPLETE` and leaves checksum and commit/finalize behavior as TODOs; other
write variants either define a transfer-exit path or explicitly skip `0x37` and
reset after the final `0x36`. Their “safe” and “ultimate” local SHA-256 checks
are file hashes, not the ECU's source-labeled `F1F2` field or a target
signature. A bounded static reassembly of both saved write logs found complete
ISO-TP structure, the same 16 KiB transfer stream, positive `0x74`/`0x76`
responses, and no `0x37`/`0x77`, but that still does not prove a physical write,
post-reset state, readback, or recovery. The implementation-level inventory and
receipt are in the REA follow-up audit.

### 4. J1850/VPW sources support capture research, not tuning

HarleyDroid and HarleyDroid EVO provide useful public context for SAE J1850/VPW
frames, CRC handling, and diagnostic command discovery. Their older parser
sequence exposes ECM part-number, calibration-ID, software-level, and VIN
response fragments, but not a calibration image or write path. `j1850decoder`
adds an interpreted Sportster sample and an issue report from a 2006 Softail/FatBoy
operator who resolved reception by connecting a common ground. The generic
Arduino VPW transceiver library has a Harley troubleshooting thread but
identifies Chrysler as its tested vehicle. These reports are useful leads for
physical-layer setup and model variance, not repeatable ECU evidence.

The original HarleyDroid diagnostic class provides a more concrete older
J1850 diagnostic surface, but not calibration access. It schedules requests to
ECM target `0x10` from tester `0xF1` with `3C01`, `3C02`, `3C03`, `3C04`,
`3C0B`, `3C0F`, `3C10`, and `3C11`; it expects `0C F1 10 7C <selector>`
identity responses for part-number, calibration-ID, software-level, and VIN
segments. It separately queries targets `0x10`, `0x40`, and `0x60` with
`1952FF00` and recognizes `6C F1 <target> 59` DTC responses. The same class
contains a user-triggered `14` DTC-clear request with `54` response patterns;
that is a mutating diagnostic action and is not implemented or enabled here.
These commands establish diagnostic identity/DTC history only. They do not
expose a calibration image, map definition, checksum, security-access method,
or recovery workflow.

The pinned GuzziOnBoard `harley_j1850.py` implementation independently
repackages this diagnostic surface as a read-only research adapter. Its source
checks complete J1850 frame CRCs and bounded response lengths, reads identity
fragments, passively decodes RPM/speed/temperature snapshots, and queries DTC
responses. Its module-level disclaimer explicitly excludes ECU writes, memory
access, security access, actuators, and fault clearing, and reports synthetic
fixtures rather than motorcycle validation. This corroborates the diagnostic
boundary without supplying a calibration image or map.

The 2004 Sportster-oriented `TSM32` replacement is stronger older-system
transport evidence: it documents VPW symbol timing, CRC, frame destinations,
KWP DTC service `0x59`, and a read-only TSM/ECM monitor, with CRC-checked logs.
It is still a TSM/TSSM replacement rather than an ECM calibration tool. The
Sportster tachometer and the GPS/J1850 logger add independent embedded
receive/telemetry implementations, but neither reads or writes calibration.
The Spanish scanner note is useful for fitment and connector-year hypotheses
only, and expressly describes its command list as trial-and-error rather than
official Harley documentation.

`vpw-sniffer` provides a receive-only embedded capture scaffold and synthetic
CRC tests. None of these sources supplies an exact Harley Delphi calibration
layout, map definition, checksum provider, flash authorization, or recovery
procedure. A J1850 diagnostic frame parser must not be promoted to a
calibration flasher.

### 5. “Delphi,” “MT05,” and “Centurion” are not sufficient identity

The non-Harley Mash MT05.2 reverse-engineering project is particularly useful
as a boundary: it has its own XC164 image, KWP/CAN behavior, checksum blocks, and
security behavior. The small-Chinese-motorcycle `ECUDelphiMT05` project reaches
the same conclusion from a different CAN/Arduino implementation: the `MT05`
label does not identify a Harley target. The HUD ECU Hacker warning
independently reinforces that a generic Delphi MT05/MT05.2 implementation cannot
be assumed to operate on Harley MT05. The TC265 notes are a separate later
controller family. The current `ESP32-HD` project is modern Harley CAN/UDS
transport and explicitly defers J1850 and ECM map read/write. The Centurion
`.ori` collection is a container/tune artifact lead, not an XDF or transport
specification. The pinned rusefi photo-marking document adds useful hardware
intake fields—two Delphi case-label/assembly pairs and board markings for an
`MC9S12XEP768` versus a `TC265`—but expressly does not establish which
motorcycle, harness, bus, or calibration belongs to either board. Those markings
should reject ambiguous matches, not infer fitment.

The first target remains **older Harley Delphi J1850/MT05-era hardware**. None
of these adjacent sources supplies the missing exact-image evidence for that
target.

### 6. Centurion artifact collections are provenance leads, not target profiles

The pinned
[`aaronlumen/Performance-Harley-Davidson-Tuning`](https://github.com/aaronlumen/Performance-Harley-Davidson-Tuning/tree/a3250e460e1781b8f594e1b400e5a05058d23534)
repository contains 69 files: 28 `.ori` containers, 12 `.cfg` files, 21 text
records, and 5 `.bin` records. Its README describes a dyno-tune collection
made with TechnoResearch/American Speed & Machine. Two identical
`CenturionInfo.txt` records state only the generic product claim
`Centurion--Super-Pro-U (Motorbike-1995-2019)`.

The fresh REA import records 110 graph entries and 4,066,006 known bytes at
root SHA-256 `e0edb19fd653737a7ba71cb4bd33f47fef1ad7304f4b0d3b4b3795b93fbc1332`,
with manifest `hsm_472513d866a9302dc2e733d2414e37608c4957aff2a2fddfd2820a53b55602ed`.
A bounded byte-only aggregate found 14 unique `.ori` hashes among the 28
containers, with every observed hash duplicated once; the 12 `.cfg` files also
reduce to six exact duplicate pairs. In 22 of 28 `.ori` prefixes, the first
256 bytes contain a cleartext `Delphi` marker plus date/time and
identifier-shaped header metadata; 16 contain an additional
hardware/assembly-shaped string. All 12 `.cfg` files contain the product/vendor
markers `TechnoResearch`, `Delphi`, `Harley-Davidson`, and `Centurion`. These
observations establish artifact metadata and duplication, not field meaning,
fitment, or independent ECU reads. The privacy-conscious aggregate is
`/tmp/rea-harley-centurion-static-summary.json` (SHA-256
`49882974a59906907e91b9a19572ccea0baf01185522f6530ce41d9fbf8a43b9`).

The first commit added the artifact collection, and a same-day follow-up added
or changed customer-associated records. Some public paths contain
customer/VIN-like identifiers and BCM/radio records with sensitive values; no
such values or paths are reproduced here. REA rejected a representative `.ori`
as `target_unavailable` / `unsupported_target` (`file_format_rejected`), so no
CPU, load address, or binary semantics were inferred. The repository contains
no matching raw ECU capture, XDF/map schema, checksum specification, or
recovery procedure in the pinned tree. File names, `.ori`/`.cfg` extensions,
header markers, and proprietary-looking bytes are not treated as proof that an
artifact came from the named motorcycle or that it is compatible with an older
Harley J1850/MT05 target. The source-import receipt is
`/tmp/rea-harley-tuning-reference-full.json` (SHA-256
`51c9f6110e7fe0a61bc443d1d3b87e60f4cac09b71dbc6bbc77d7e8484d77007`); the
representative rejection receipt is
`/tmp/rea-harley-centurion-sample-inspect.json` (SHA-256
`02babc7fa06f7832684626cb7d13cf29a7982fb914216c9b3c93fef3c76f2a4a`).

This source strengthens the list of artifacts requiring lawful owner-provided
provenance, but does not advance target support or enable image editing,
checksum repair, ECU read/backup, or write/flash capability.

### 7. ApexECUVault is a cleaned artifact collection, not a target profile

A path-level GitHub search candidate was pinned and reviewed at
[`kaivyy/ApexECUVault@9fb8f2f`](https://github.com/kaivyy/ApexECUVault/tree/9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b/01_MOTORCYCLES/HARLEY_DAVIDSON_INDIAN/DELPHI_DYNO_TUNES).
The reviewed target directory contains 15 files: 14 `.ori` artifacts and one
README, totaling 1,887,919 bytes of `.ori` data with 14 unique SHA-256 values.
The README table lists 14 MD5 values, and a static recomputation matched that
set exactly. That establishes only that the README's checksums agree with the
current checkout; it does not establish how any artifact was acquired, which
ECU produced it, or whether the bytes are editable or flashable.

The path history is important. The initial artifact commit added 33 records
(28 `.ori` and 5 `.bin`) but only 17 unique Git blobs, including 16 exact paired
duplicate groups. A later cleanup commit normalized names and removed prior
duplicates and non-ORI records, leaving the current 14 `.ori` files. The README
was added in a separate follow-up commit and then revised across four dossier
updates. Repeated repository copies are therefore not independent ECU samples,
and the history supplies no per-artifact acquisition chain or controlled
before/after record.

The dossier claims 2000–2024 coverage, ASAM/WinOLS/TunerPro/RomRaider
definition standards, and hardware CRC32/RSA 1024/2048-bit signature coverage.
The pinned target directory contains no XDF, A2L, DAMOS, KP, OLS, XML, capture,
checksum implementation, signature specification, or recovery procedure. The
repository-wide generic motorcycle checksum code is for other named ECU
families and is not Harley evidence. Customer/VIN-like names and values were
not reproduced or used. The redacted machine-readable receipt is
`/tmp/rea-apexecuvault-harley-receipt.json`.

This candidate adds a second public Centurion/Delphi artifact lead, but it does
not clear the exact older Harley J1850/MT05 target gate or enable offline
editing, checksum repair, ECU read/backup, write/flash, or recovery.

### 8. ESP32-HD is a modern diagnostic/service candidate, not ECM map support

A pinned static review covered [`zulea1/ESP32-HD@fa38946`](https://github.com/zulea1/ESP32-HD/tree/fa38946d4cf7e4a6a2e471bdaf7b62848c9186ec), release `v12_build_13`, with 93 tracked files and archive SHA-256 `75b0a55d90da315aba2e135de4a2cfc12769ffadf68ea6d2fbd1fa58d9771d45`. The repository's README describes a 500-kbit/s HS-CAN/UDS Harley diagnostic tester and explicitly states that J1850 VPW and ECM map read/write are future work. Issue [#1](https://github.com/zulea1/ESP32-HD/issues/1) asks about a 2017 Street Glide Special with an M8 107 but has no maintainer response.

The source does contain more than generic labels, but the capability boundary remains important:

- `src/core/config.h` defines M8-family DID `0x0200` live-telemetry layouts and calibration-ID prefix classification, including a table described as Milwaukee-Eight 2017+. `src/diagnostics/ecu_info_data.h` and `vin_data.h` provide identity/DID and VIN-decode tables. These are telemetry/identification definitions, not calibration-image maps or an exact 2017 Street Glide Special ECM record.
- `src/modules/ecm/ecm_special.cpp` reads and writes bounded configuration DID `F1E8` and keeps at most a 56-byte original block in session RAM for a special-function restore. It also has idle-speed, actuator, AFV, pairing, speedometer, VIN, and service operations. That is configuration/service mutation, not a full calibration dump or map backup.
- The ECM security code implements UDS `0x27` seed/key lookup and uses identity reads to select one of two tables. Security access can authorize a particular service; it does not prove authorization for calibration transfer or provide an image-integrity algorithm.
- A source-wide static audit found no calibration-image corpus, XDF/A2L/other map definition, parameter-to-image offsets, checksum/signature implementation, or UDS `0x34`/`0x35`/`0x36`/`0x37` calibration transfer path. The generic UDS endpoint sends bounded diagnostic requests and receives ISO-TP replies, but its presence is not a completed tuning workflow.
- `partitions_4mb.csv`, `src/core/ota_helper.h`, `src/core/safe_boot.cpp`, and `flash_full.py` describe safe boot, OTA, and full-flash handling for the ESP32 application. They do not back up, restore, or recover a vehicle ECM image.

The disposition is therefore **modern CAN/UDS diagnostic and service candidate only**. It does not establish exact target fitment, calibration-image/definition provenance, checksum/signature behavior, authorized ECM read/backup/write, post-write readback, or ECU recovery, and it does not bridge to the older J1850/MT05 target. The machine-readable static-review receipt is `/tmp/rea-esp32-hd-harley-receipt.json`.

### 9. Zeppl is an exact-model J1850 cluster/diagnostic lead, not ECM tuning support

A separate pinned review covered [`stsepelin/zeppl@54b8957`](https://github.com/stsepelin/zeppl/tree/54b8957e29c4855d7e1e17ddc99d5424e65c60ee). Its declared target is exactly a **2009 Harley-Davidson VRSCF Muscle** with J1850 VPW; its source registry contains a `VRSCF_2009` profile. The checked-in reference and ride documents describe measured signal decoding, instrument-module keep-alive replay, and DTC read/clear code. A stage-4 bench log records 312 clean keep-alive sends with the stock cluster attached; stock-cluster removal and TSSM/U1255 behavior remain open.

The companion calibration document concerns speed-divisor and fuel-economy telemetry values saved in cluster NVS. It is not ECM calibration. No ECM image or dump, map/parameter definition, checksum/signature behavior, calibration backup/restore, authorized calibration transfer, or recovery procedure was found. Zeppl therefore strengthens the exact-model/J1850 diagnostic evidence boundary without clearing any ECM tuning gate.

### 10. kiviTuner test labels are not Harley support

A separate pinned review covered
[`kaivyy/kiviTuner@74c4f6a`](https://github.com/kaivyy/kiviTuner/tree/74c4f6a3f2b78d6239f09c81da10bbcf0bee45b5),
release `v0.1.13`. Static search found three dedicated external-corpus test
files containing two Harley labels: `Harley_Delphi_164K.ori` and
`Harley_Centurion.ori`. The repository's checksum registry contains named
Honda Keihin, Yamaha, and other motorcycle/automotive engines, but no Harley
checksum algorithm, J1850/VPW profile, MT05 profile, or Harley transport/recovery
module. The only other Harley mentions are a generic vehicle-catalogue make entry
and a V-twin engine-physics comment.

The referenced bytes are not in kiviTuner. The corpus helper resolves
`ECU_MASTER_DB` strictly; when it is absent, each reviewed corpus test prints
`NOT_RUN_EXTERNAL_CORPUS` and returns without executing the cases. If a corpus
is mounted, the checksum tests run generic auto-detection and in-memory
mutation/repair over a mixed set, but their assertions are aggregate: the
20-case suite requires presence, no accumulated failures, and at least one
roundtrip; the 52-case suite requires at least 50 present, 44 detected, and 42
roundtrips. Neither requires the Harley case to be detected, stock-verified, or
repairable. The scanner test gives the Harley case no XDF definition (`xdf_rel:
None`) and only requires the mixed suite's case count and overall XDF count.

The README and safety audit explicitly state that all 12 Seed-Key engines remain
`verified_for_live_hardware: false`, with live writes fail-closed. That is a
useful global safety boundary, not evidence of Harley support. The redacted
machine-readable receipt is `/tmp/rea-kivituner-harley-receipt.json`.

This review therefore classifies kiviTuner as adjacent generic tooling and a
corpus-reference lead only. It does not advance the exact older Harley
J1850/MT05 target gate, map/edit support, checksum/signature semantics,
read/backup, write/flash, or recovery.

### 11. Harley-Davidson-TC265 is a bootloader/programming lead without a target tuple

A newly pinned review covered [`jakka351/Harley-Davidson-TC265@f4aa1e3`](https://github.com/jakka351/Harley-Davidson-TC265/tree/f4aa1e3197da9d21e95b90cf7dc762c694410356). Its four-file tip contains a 630-byte README, two empty README placeholders, and a 2,672-byte `Secondary Bootloader/sbootloader.bin` (SHA-256 `2e553e83488cce25742b5535b50681c10a048ea07c434bee0eb9ddead3346dff`). The README claims a static seed/key combination per ECU, `0x23` `readMemoryByAddress` after unlocking and uploading/activating a secondary bootloader, and `0x34` RequestDownload plus `0x36` TransferData for writing.

The repository supplies no model/year, ECU label, hardware/software part tuple, request/response capture, memory geometry, bootloader load address or format, calibration image, map definition, checksum/signature, post-write readback, power-loss behavior, or recovery procedure. The binary is retained only as an opaque byte identity; no CPU, load address, or semantics were inferred, and it was not executed or uploaded. Its same-day eight-commit history changes empty headings into unverified claims while `Logs/README.md` remains empty. This is a useful Harley-labeled TC265 flash concept lead, but it does not clear any exact-target calibration gate or support flashing.

### 12. Harley-Davidson-CAN-Bus is a passive 2017 Sportster observation scaffold

A newly pinned review covered [`earnaz/Harley-Davidson-CAN-Bus@835a1bc`](https://github.com/earnaz/Harley-Davidson-CAN-Bus/tree/835a1bccb1cdee0369e120f4a134fbb0bde3564d). Its README names an XL1200X Sportster Forty Eight 2017 and reports observed CAN IDs, including `0x7E0`/`0x7E8` labeled ECU and `0x7E2`/`0x7EA` labeled BCM. The 13-file tree contains Arduino/MCP2515/SJA1000 CAN driver code, a sniffer sketch, and a RealDash placeholder; the decoded table covers dashboard, switch, status, ABS, and BCM observations.

No diagnostic request/response implementation, UDS service sequence, calibration image, map definition, checksum/signature, security access, write/flash/recovery path, or validated request/response capture is present in the pinned tree. The repository is therefore a model/year plus passive CAN/ECU-ID lead, not calibration support. Its MIT metadata is a licensing fact, not technical evidence.

### 13. LiveWire S2 Del Mar is an exact-model CAN/UDS diagnostic lead, not calibration support

The modern-family follow-up reviewed
[`inklit/livewire-s2-can-db@b2245fe`](https://github.com/inklit/livewire-s2-can-db/tree/b2245fe956b79fa9fbf558c03962d2b67bd4c4b7).
Its README identifies a **2024 LiveWire S2 Del Mar** and a passive tap on the
secondary CAN bus. The pinned tree contains a 60-message/111-signal DBC and a
source-generated UDS DID catalog for nine mapped diagnostic modules. The source
states 500 kbit/s classical CAN with 11-bit IDs and describes the primary-bus
motor, inverter, battery, ABS, and charger data as reachable through the BCM
gateway rather than broadcast on the secondary bus.

This is materially stronger modern-family diagnostic evidence than a generic CAN
sniffer, but its boundary is explicit:

- The DBC records source-reported broadcast signals and E2E protection on many
  frames: alive counter plus CRC-8/SAE-J1850 over the observed payload. That is
  bus-frame integrity for telemetry. It is not evidence of a calibration-image
  checksum or signature algorithm.
- The UDS catalog contains 60 DID entries classified by the source as 39
  confirmed, 14 candidate, and 7 refuted. It describes `0x22`
  ReadDataByIdentifier reads through the gateway, including battery, vehicle
  supervisory, ABS, charger, and telematics observations. A VSC DID is called
  an active ride-mode calibration triplet, but the repository supplies no
  image offsets, editable map definition, or calibration-file provenance for
  that data.
- The catalog's `service_support` section records a source-side, non-actuating
  bare-SID/NRC probe: 128-bit `0x27` seeds were observed, and some `0x2E`
  WriteDataByIdentifier and `0x31` RoutineControl surfaces returned format or
  security responses. In particular, the source records `0x2E` as security-
  denied on VSC/RESS/OBC and warns that valid identifiers, keys, and safe
  routine semantics were not established. No request was transmitted by this
  review, and no write or actuation is inferred.
- A static search of the pinned JSON/catalog found no `0x34`, `0x35`, `0x36`,
  or `0x37` calibration-transfer record, no calibration image, no
  parameter-to-image map, no target checksum/signature specification, no
  authorized backup/readback evidence, and no power-loss recovery procedure.
  The source also redacts owner identifiers and telemetry-sensitive values;
  none were reproduced here.

REA imported seven graph entries (five files, 258,549 known bytes) at root
SHA-256 `3b266605b1ae1ef85f89ee2ecc343fca21fcde9944352fe70321870069c00470`
and manifest `hsm_7e59879fa1e2430b44f286781d5a780af63817fcb2f77a763bc0715a12317f12`.
The full receipt is `/tmp/rea-livewire-s2-can-reference-full.json` (SHA-256
`3d882493cd12d108e8eb9607ded3279e635d5e1391f3ebd8858e55702980084d`); the
DBC and UDS catalog file hashes are respectively
`a69e39ae7b94c3f5b6c26a1a753ad6b840bcd33d66a9bd6c2eada44980e6664c` and
`af461ed87e7b727aac20f631aee9bac7ce07fbd73ecf14b79492f7da1d6cddb6`.
The disposition is **exact-model modern CAN/UDS diagnostic and passive-telemetry
lead only**. It does not advance Harley calibration editing, read/backup,
write/flash, or recovery capability.

## Candidate gate matrix

The refresh candidates are evaluated against the same gates rather than being
ranked by protocol richness or repository labels. `Partial` means an internal
relationship exists but is not independent target evidence; `Unknown` is not a
pass.

| Candidate            | Exact motorcycle/model/year and ECU identity                                                                                                                                                                                                | Calibration-image provenance                                                                                                                                                              | Map/definition and parameter-to-image evidence                                                                | Checksum/signature behavior                                                                                                                  | Authorized calibration read/backup/write and readback                                                                                                                                            | Power-loss/recovery                                                                                                                             | Disposition                                                |
| -------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------- |
| Lawflo `6255518`     | **Unknown.** Source claims approximately 2014–2020; capture fields include source-labeled part/calibration values, but no independently attributable motorcycle, ECU label, or software tuple; dated `dump_info.txt` fields are blank/zero. | **Partial.** A 163,840-byte image reconstructs from captured address-indexed reads, but the three public copies are byte-identical and there is no self-owned or independent image chain. | **Absent.** No fitting XDF/A2L/map definition or validated parameter offsets were found.                      | **Unknown.** The `F1F2` field and local SHA-256 values are not an algorithm; no positive/negative fixtures or signature coverage were found. | **Unknown/blocked.** Captured `0x27`/`0x34`/`0x36` exchanges and source write variants do not prove lawful authorization, completed backup, post-write readback, or maintainer-approved support. | **Absent.** No verified power-loss procedure or recovery path; source “safe/auto-recovery” claims remain unvalidated and internally incomplete. | **Research artifact only; no supported calibration path.** |
| ESP32-HD `fa38946`   | **Unknown.** Generic `0x7E0` and M8-family identity/DID tables do not establish the issue's 2017 Street Glide Special/M8 107 ECU tuple.                                                                                                     | **Absent.** No calibration image corpus or owned-image provenance.                                                                                                                        | **Absent.** Telemetry/configuration fields are not map definitions or parameter-to-image offsets.             | **Absent.** No Harley calibration checksum/signature implementation or fixtures.                                                             | **Absent/blocked.** Service security and bounded configuration writes are not calibration backup/write/readback.                                                                                 | **Absent for ECM.** OTA/safe-boot recovery applies to the ESP32 tester, not a vehicle ECU.                                                      | **Diagnostic/service candidate only.**                     |
| Zeppl `54b8957`      | **Partial pass.** Exact declared target is a 2009 Harley-Davidson VRSCF Muscle with a `VRSCF_2009` J1850 profile, but no ECM hardware/software part tuple is established.                                                                   | **Absent.** No ECM image or dump.                                                                                                                                                         | **Absent.** Speed/fuel telemetry calibration is cluster NVS, not an ECM map or parameter-to-image definition. | **Absent.** No ECM checksum/signature behavior or fixtures.                                                                                  | **Absent/blocked.** J1850 DTC read/clear and IM replay do not establish ECM calibration backup/write/readback.                                                                                   | **Absent for ECM.** Cluster/IM replay validation does not provide ECU flash recovery.                                                           | **Exact-model cluster/diagnostic lead only.**              |
| TC265 `f4aa1e3`      | **Unknown.** Repository names a TC265 ECU but gives no motorcycle/model/year, ECU label, or hardware/software tuple.                                                                                                                        | **Absent.** No calibration image or acquisition provenance.                                                                                                                               | **Absent.** No map/definition or parameter-to-image relationship.                                             | **Absent.** No checksum/signature implementation or fixtures.                                                                                | **Claim only/blocked.** README names `0x23`, `0x34`, and `0x36`, but has no capture, authorization, backup/readback, or validated workflow.                                                      | **Absent.** No power-loss or recovery procedure.                                                                                                | **Bootloader/programming lead only; no support.**          |
| Harley CAN `835a1bc` | **Partial.** README names an XL1200X Sportster Forty Eight 2017 and labels `0x7E0`/`0x7E8` as ECU, but no ECU part/software tuple is established.                                                                                           | **Absent.** Passive sniffer tree has no image.                                                                                                                                            | **Absent.** No map/definition or parameter offsets.                                                           | **Absent.** No checksum/signature behavior or fixtures.                                                                                      | **Absent/blocked.** No UDS request/response implementation, security, or calibration transfer.                                                                                                   | **Absent.** No flash or ECU recovery path.                                                                                                      | **Passive CAN observation lead only.**                     |

The historical ApexECUVault, Performance-Harley-Davidson-Tuning, and kiviTuner
reviews remain artifact/corpus leads rather than additional supported
candidates: their Harley labels and `.ori` files do not supply an independently
matched target tuple, map definition, integrity fixtures, authorized transport,
readback, or recovery. Generic MT05, Buell/EBR, Moto Guzzi, and Rexxer evidence
is likewise not promoted by analogy.

## Capability disposition

| Capability                    | Current status                                                                                                                                                                                                 | Evidence needed to advance                                                                                                                                                                                                              |
| ----------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Static inspection             | **Allowed, implemented** by `scripts/inspect_harley_delphi.py`, the passive `scripts/analyze_harley_j1850.py` log analyzer, and the passive `scripts/analyze_harley_uds_capture.py` ISO-TP structural analyzer | Continue to report hypotheses as hypotheses; do not infer fitment from size, marker, header text, frame CRC, service number, or logger annotations.                                                                                     |
| Exact offline map/edit/export | **Blocked**                                                                                                                                                                                                    | Self-owned image with exact ECU/software identity, matching map definition, controlled map validation, checksum/signature specification, and immutable change manifest.                                                                 |
| Read/backup                   | **Blocked**                                                                                                                                                                                                    | Exact target, authorized hardware, passive/active capture, complete read geometry, timeout/retry behavior, backup integrity, and recovery plan. A read sequence that enters programming/authentication state is not automatically safe. |
| Write/flash                   | **Blocked and absent**                                                                                                                                                                                         | All offline gates plus explicit authorization, verified checksum/signature, stable power, cancellation semantics, recovery path, target-specific hardware test, and independently reviewed maintainer scope.                            |

No external source clears the first-target evidence status from “none yet.”

## Resolution and handoff status

The public-research phase is resolved to an explicit evidence boundary. This refresh adds four bounded negative dispositions: `ESP32-HD` is a modern CAN/UDS diagnostic/service candidate whose M8 telemetry/configuration features are not calibration-image support; `Zeppl` is an exact-model VRSCF J1850 cluster/diagnostic project without ECM image/map handling; `TC265` is an incomplete bootloader/programming claim without a target tuple or recovery evidence; and `Harley-Davidson-CAN-Bus` is a passive 2017 Sportster CAN observation scaffold without UDS or calibration support. None changes the older Harley Delphi/J1850/MT05 target status.

| Refresh candidate                        | Exact identity observed                                                                                                                                    | Implemented evidence                                                                                                       | Missing gates                                                                                                                                       | Disposition                                                                      |
| ---------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------- |
| `zulea1/ESP32-HD@fa38946`                | Generic HD ECM request ID `0x7E0`; M8-family DID `0x0200` layouts and calibration-ID prefix rules; no verified 2017 Street Glide Special/M8 107 ECU record | CAN/UDS identification, live telemetry, actuator/service/configuration writes, session-only F1E8 restore, seed/key tables  | Image/map provenance, parameter-to-image map, checksum/signature, calibration `0x34`/`0x35`/`0x36`/`0x37`, authorized backup/write, ECU recovery    | **Diagnostic/service candidate only; no ECM map-read/write support established** |
| `stsepelin/zeppl@54b8957`                | 2009 VRSCF Muscle; registered `VRSCF_2009` J1850 VPW profile                                                                                               | Measured cluster signals, IM keep-alive replay, DTC operations, stock-cluster-attached log evidence                        | ECM image/map, checksum/signature, calibration backup/write, authorization, recovery; remaining cluster-removal/TSSM questions                      | **Cluster/diagnostic lead only; no ECM tuning support**                          |
| `jakka351/Harley-Davidson-TC265@f4aa1e3` | No motorcycle/model/year, ECU label, or hardware/software tuple in the repository; TC265 label only                                                        | README claim of static seed/key, `0x23` read, secondary bootloader, `0x34`/`0x36` write services; opaque 2,672-byte binary | Image/map provenance, memory geometry, bootloader format/load address, checksum/signature, captures, authorization, readback, power-loss/recovery   | **Bootloader/programming lead only; no supported path**                          |
| `earnaz/Harley-Davidson-CAN-Bus@835a1bc` | XL1200X Sportster Forty Eight 2017 claimed by README; `0x7E0`/`0x7E8` labeled ECU, but no part/software tuple                                              | Passive CAN sniffer and dashboard/status observations                                                                      | UDS sequence, security, image/map provenance, checksum/signature, authorized calibration transfer, readback, recovery                               | **Passive CAN observation lead only**                                            |
| `inklit/livewire-s2-can-db@b2245fe`      | 2024 LiveWire S2 Del Mar; secondary-bus DBC and nine-module UDS DID catalog; combustion M8/Delphi equivalence not established                              | Passive CAN signals, E2E/CRC observations, read-only `0x22` DID catalog, non-actuating service/NRC observations            | Calibration image/map provenance, image checksum/signature, valid security/key authorization, `0x34`–`0x37` transfer, readback, power-loss recovery | **Exact-model EV diagnostic/passive-decoding lead only**                         |

The machine-readable static-review receipt is `/tmp/rea-esp32-hd-harley-receipt.json`; the native historical-source receipts for the refresh additions are `/tmp/rea-tc265-reference-{summary,full}.json`, `/tmp/rea-harley-can-bus-reference-{summary,full}.json`, and `/tmp/rea-livewire-s2-can-reference-{summary,full}.json`.

The public-research phase is resolved to an explicit evidence boundary:

| Question                                                                     | Resolution                                                                                                                                        |
| ---------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------- |
| Can older Harley J1850/VPW transport and CRC behavior be studied offline?    | **Yes, partially.** Public code and logs support bounded passive frame analysis, with model and wiring variance preserved.                        |
| Can older Harley identity and DTC exchanges be documented?                   | **Yes, diagnostically.** HarleyDroid/TSM32 and the read-only GuzziOnBoard adapter provide identity/DTC shapes, but not calibration access.        |
| Are photographed Delphi hardware markings enough to select a target profile? | **No.** They provide candidate labels and MCU markings but no vehicle, harness, bus, or calibration fitment.                                      |
| Is one exact older Harley target tuple available?                            | **No.** The additional search found one partial 2006 FatBoy/Softail J1850 lead, but no ECU label, software/calibration ID, image, or raw capture. |
| Is an exact older Harley ECM image matched to a map definition available?    | **No public evidence found.**                                                                                                                     |
| Is a Harley-specific calibration checksum/signature method available?        | **No public evidence found.**                                                                                                                     |
| Is an authorized calibration read/write and recovery workflow available?     | **No complete, independently validated workflow found.**                                                                                          |
| What does REA enable now?                                                    | **Static image inspection, passive log analysis, evidence manifests, and synthetic tests only.**                                                  |

This closes the current public-search pass without claiming that private,
deleted, unindexed, or commercial material does not exist. The next state
transition requires a completed
[`harley-delphi-target-intake.md`](../proposals/harley-delphi-target-intake.md)
for one exact, lawfully owned target, including a private-preserved image or
capture and stable hashes. Until then, calibration editing, read/backup, and
write/flash remain blocked.

## Evidence collection plan

The next useful inputs are target-specific and should be collected without
mutating an ECU. The structured checklist is in
[`docs/proposals/harley-delphi-target-intake.md`](../proposals/harley-delphi-target-intake.md).

1. Record the ECU label, hardware number, software/calibration number, model
   year, market, motorcycle VIN privately, connector/wiring, and whether the
   unit is the older J1850/MT05 target.
2. Obtain a lawfully owned image and preserve the original bytes, acquisition
   method, timestamp, hash, address geometry, and tool/device identity.
3. Obtain at least one independent image or controlled before/after pair from
   the same exact target family. Treat derived files and repeated copies as one
   sample until provenance proves otherwise.
4. Obtain a definition from the image owner or a source with explicit fitment;
   validate offsets, dimensions, endianness, scaling, axes, reserved bytes, and
   limits against multiple images before enabling any edit/export path.
5. Determine checksum/signature coverage with controlled synthetic deltas and
   known-good/known-bad fixtures. Do not repair a checksum merely because a
   common CRC or sum produces a plausible value.
6. Capture J1850 traffic passively first, then document any authorized read
   sequence, timeout behavior, backup/readback, power requirements, and a
   recovery procedure on sacrificial hardware. Do not use a public capture or
   opaque key as a universal credential.
7. Make an explicit maintainer decision about whether the repository will ever
   support read/backup and write/flash, and keep those decisions separate from
   static research and offline editing.

Synthetic fixtures may model frame parsing, candidate-region reporting, and
failure/ambiguity handling. They must not be presented as physical validation
or used to enable ECU mutation.

## Search coverage and stopping rule

The 2026-12-08 repository/code/commit search pass included exact and combined
queries for `Harley MT05`, `Harley Delphi MT05`, `Harley J1850 ECU`, `Harley
J1850 flasher`, `Harley ECU XDF`, `Harley TunerPro`, `Harley MT05 checksum`,
`Harley Delphi calibration`, `Team Harley ECU`, `Sportster J1850 ECM`, and
`Harley ECU J1850`. The expanded pass found the TSM replacement, tachometer, GPS logger, fitment
note, read-only J1850 adapter, photographed Delphi hardware markings, modern
CAN/UDS tester, exact-model VRSCF J1850 cluster project, TC265 programming-note
repository, passive 2017 Sportster CAN scaffold, and non-Harley MT05 project
pinned above. `ESP32-HD`, `Zeppl`, `TC265`, and `Harley-Davidson-CAN-Bus` were
then checked out at pinned commits, imported with REA's native historical
reference-source workflow, and searched locally for calibration-transfer
services, image/map artifacts, integrity logic, identity records,
DTC/telemetry scope, and recovery boundaries. The importer receipts remain
historical inventories rather than target evidence: ESP32-HD retained 111
entries/93 files, Zeppl retained 6,609 entries/5,849 files, TC265 retained 6
entries/4 files, and the passive CAN tree retained 16 entries/13 files, with
normal `.git` and generated/log exclusions recorded separately. No additional
repository or commit supplied an exact older Harley J1850/MT05 image plus map,
checksum, and recovery evidence. Issue search produced the decoder and
transport discussions listed above, rather than a calibration implementation.

This is a search result, not proof that private, deleted, unindexed, or
commercial material does not exist. The stopping rule is to avoid promoting
near matches and false positives into a universal profile until a source
provides target identity and independently testable evidence.

## Reproducibility and non-import policy

The review used shallow, pinned public checkouts in scratch directories and
standard text/byte comparisons. The scratch directories are not REA
artifacts. Public binaries, firmware images, customer-associated `.ori` files,
registration files, authentication payloads, and external source code remain
outside the repository. REA records only source links, bounded observations,
uncertainty, and tests for the research-only inspector, passive analyzer, and
privacy-conscious evidence manifest.
