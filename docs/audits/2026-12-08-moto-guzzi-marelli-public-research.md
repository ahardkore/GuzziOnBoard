# Moto Guzzi / Magneti Marelli public-research audit

**Review date:** 2026-12-08
**Scope:** the next motorcycle family after the Harley and Buell passes, with a
focused reconciliation of the source-backed Moto Guzzi/Piaggio Marelli **MIU G4
and 11MP** transport/application evidence and related Marelli 5AM/5x, 7SM,
15x, and MIUG3 evidence.
**Boundary:** static, passive, and synthetic analysis only. No vendor program,
source application, serial adapter, CAN interface, ECU, motorcycle, image
write, calibration mutation, flash, or recovery operation was executed.

**Disposition:** the public evidence is sufficient to describe a candidate
adapter command sequence and the byte-level service builders found in
`GuzziCanDiag V0.02`. It is **not** sufficient to select one physical
transport interpretation, establish ECU admission, identify an exact vehicle or
controller, recover MIU G4/11MP memory geometry, validate an image or map,
prove authorization, or enable read/write/recovery capability. All live
capabilities remain blocked.

## Executive conclusion

Moto Guzzi is not one universal Marelli target. The checked evidence contains
multiple unrelated controller generations and applications:

- **MIU G4** and **11MP** are the modern CAN-era entries. The only inspected
  public tool artifact that directly names both is `GuzziCanDiag V0.02`.
- **5AM/59M/5SM/5DM**, **7SM**, **15M/15RC/15P**, and **MIU G3** have more
  developed static or source-reported host-side evidence, but each remains
  family-, variant-, image-, or source-scoped. None can be used to fill an
  11MP/MIU G4 geometry or authorization gap by analogy.
- The existing GuzziOnBoard catalog narrative interpreted `ATSP 6` as
  ISO 9141-2. A pinned `python-OBD` source table maps ELM selector 6 to
  ISO 15765-4, 11-bit, 500 kbit/s, while selector 3 maps to ISO 9141-2. A
  separate pinned STN implementation uses `STP 33` for ISO 15765/CAN 500 kbit/s
  in a GM context. The proper reconciliation is therefore **documentation
  contradiction / actual ECU transport unverified**, not a choice of ISO 9141
  or ISO-TP.
- Static disassembly still provides useful application evidence: source-built
  requests include KWP-like session, tester-present, local-identifier, DTC,
  routine, and input/output-control bytes; MIU G4 and 11MP stored-data paths
  enumerate indexed records. These are source-tool behaviors, not proof that a
  target ECU accepts them, and the stored-data paths are not firmware-memory
  readers.
- No 11MP/MIU G4 stock image, complete read capture, exact memory address
  window, family checksum/signature, security exchange, authorization result,
  readback result, or recovery demonstration was found in this bounded pass.

**Result:** retain the family as research-only. Do not add a CAN default,
transport capability, image/map definition, checksum repair, memory reader,
writer, or recovery workflow for MIU G4/11MP.

## Source boundary and receipts

The primary local reference for the Marelli continuation is the pinned
[ahardkore/GuzziOnBoard commit `53f02da79801ae377bae0306193c42f1c98aca2b`](https://github.com/ahardkore/GuzziOnBoard/tree/53f02da79801ae377bae0306193c42f1c98aca2b).
It was cloned into a scratch directory and imported with REA's historical
reference-source importer. The importer receipt is outside Git at
`/tmp/rea-guzzionboard-reference-full.json` and records:

| Receipt field          | Value                                                                  |
| ---------------------- | ---------------------------------------------------------------------- |
| Git HEAD               | `53f02da79801ae377bae0306193c42f1c98aca2b`                             |
| Imported root SHA-256  | `4a36ba1a28235745b7f9cbfde4782d3227a4916eb1c6e81080155d41ddc0262c`     |
| Historical manifest ID | `hsm_9114ec6b4fbc591093ece2c5df429a55f005b941827a80e01993d87315e3934e` |
| Manifest state         | partial historical inventory; 1,433 entries, 1,375 files               |
| Full receipt SHA-256   | `a06791c97c92a56aba83fe7902e229e2e8cf35c7d4ea8353db581f8dca00f7ff`     |

The GuzziOnBoard tree records an internal GuzziDiag mirror/source-analysis
commit `e251b7e5fe9dbe42559461044705a224be1bfdb2`. The relevant mirrored
artifact and derived-report hashes are:

| Artifact                                                      | SHA-256                                                            | Evidence role                                 |
| ------------------------------------------------------------- | ------------------------------------------------------------------ | --------------------------------------------- |
| `vendor/guzzidiag/tools/GuzziCanDiag_V0.02.zip`               | `cef9d25bda0b9fec9e0000fb134600af43e0f7f52b54f0a1522327187e33c68d` | Byte-mirrored archive, 556,544-byte PE member |
| `GuzziCanDiag_V0.02.exe` member                               | `7b207cbcf7a436db7e0d40c63d1418c72d3ee6b49971a3cc47116cd60f2c1515` | Static PE analyzed by the pinned reports      |
| `docs/GUZZIDIAG_BINARY_ANALYSIS.md`                           | `d1943bddd32dd6af679d97e592e0052b215019227194302763c485e99ddbb72b` | Static interpretation and limitations         |
| `reports/marelli-security/MIUG4-11MP-storeddata.md`           | `a0d11eb92083260294486654490e015b0678b81d38f3b5f6aa56afcad7a90927` | Corrected stored-data path analysis           |
| `reports/marelli-security/miug4-storeddata-path-results.json` | `4c93553e82f96ca1bddde6f78438634ca5ed7ac1bc4d9939f3c8e3bf67123807` | Machine-readable static result                |
| `reports/marelli-security/miug4-frame-census-results.json`    | `5a44720cb8aadc45416405bb2315dfb1b9acfc4106f3e2ea82358978a8deffe2` | Frame-builder census result                   |
| `reports/marelli-security/source-evidence-audit.json`         | `756640e255c8d8dffbf72e799b95954ebb293877321b5e33a525a3d17599ea1d` | Manifest/archive inventory boundary           |

The archive contains one member named `GuzziCanDiag_V0.02.exe`, 556,544 bytes.
No member was launched.

The catalog-wide follow-up is recorded in
[`2026-12-08-guzzionboard-catalog-gap-closure.md`](2026-12-08-guzzionboard-catalog-gap-closure.md)
and its hash-bound JSON receipt. It audits all 60 ECU profiles, 637 vehicle
mappings, 19 makes, and 128 bundled XDF files without importing or executing
GuzziOnBoard. The subsequent AST-only source ledger and source/catalog
reconciliation are recorded in
[`2026-12-08-guzzionboard-source-catalog-reconciliation.md`](2026-12-08-guzzionboard-source-catalog-reconciliation.md),
with per-file hashes and explicit proof that source write/read surfaces were
not promoted into capabilities. The negative-gate candidates do not promote
simulator, identity, memory, write, or recovery support.

Related source heads were checked out at exact commits and imported as
historical references where applicable:

| Source                                                                                                                                                              | Pinned commit                              | Relevant evidence                                                                                          | REA receipt / source hash                                                                                                                                                                                          |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------ | ---------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| [Vasiy/onboard-logger](https://github.com/Vasiy/onboard-logger/tree/7caf4e59ae2ef83b94fa50fa11de1cdde89c8494)                                                       | `7caf4e59ae2ef83b94fa50fa11de1cdde89c8494` | Source-derived 5AM K-Line reader/writer, explicit synthesized regions, image codec and tests               | `/tmp/rea-moto-5am-logger-reference-full.json`; root `fac170df32d048288c58af147dc453276417fc5ea94e20aced571b78e9e5d89f`; `app/kline/flasher.py` `3ece71fe665e03c8e62f96abeb9b1344e5cb30e739b2d11f104427df55c5557a` |
| [denandz/5am_util](https://github.com/denandz/5am_util/tree/73ba179513bf750004e9e06e6262d94d6c300260)                                                               | `73ba179513bf750004e9e06e6262d94d6c300260` | Original public 5AM proof-of-concept, transcript, geometry and transform source                            | `/tmp/rea-5am-util-reference-full.json`; root `aee3ab38cea06640317df4cd52b5f98429e0a0db18c2df05e3fed239983516f9`; `main.c` `a8c4f36a2ee2193b817a0124e85d20be5d2845559cd12ff5c9d65710b35c812f`                      |
| [matfroh/hypermotard_821_logger](https://github.com/matfroh/hypermotard_821_logger/tree/5625deb1e88bed8f0ffbed67fd825f92c2b5603e)                                   | `5625deb1e88bed8f0ffbed67fd825f92c2b5603e` | Source-reported Ducati 7SM telemetry and raw diagnostic CSV; not an 11MP/MIU G4 target                     | `/tmp/rea-7sm-logger-reference-full.json`; root `d1507da395399c4fe052f01694abd081c52d146fe1f1bc4b0bafd71a5721b67c`; guide `f639539ff1afeabc4bea7ed7c3bb14317685faa7c91064fb6cdcb05d299c6a76`                       |
| [brendan-w/python-OBD](https://github.com/brendan-w/python-OBD/blob/a378bdd81d58c67d08050e4244173a9a7dbda73d/obd/elm327.py)                                         | `a378bdd81d58c67d08050e4244173a9a7dbda73d` | Explicit ELM selector table used only to identify the metadata contradiction                               | `obd/elm327.py` SHA-256 `3345448e90124a5bcd6b062e48db7fc7f37d5671c87f1585e36d5e0504911d5e`                                                                                                                         |
| [PcmHammer/PcmHammer](https://github.com/PcmHammer/PcmHammer/blob/742cdceaa4f68cd5b8bcd6da3f0bc1d045d63550/Apps/PcmLibrary/Devices/ScanToolDeviceImplementation.cs) | `742cdceaa4f68cd5b8bcd6da3f0bc1d045d63550` | Independent-looking STN implementation that documents `STP 33` as ISO 15765/CAN 500 kbit/s in a GM context | `ScanToolDeviceImplementation.cs` SHA-256 `77567e81c3240978fe2875902022a8298f5809d91b6476047fb1fc8141783b11`                                                                                                       |

These sources were read for bounded evidence. They do not establish the
identity or behavior of a user ECU, and source comments/README statements are
not promoted to physical validation.

## Methods and controls

- Shallow, exact-commit GitHub checkouts were used in `/tmp`; no public
  firmware, customer image, credential, seed/key, or raw vehicle capture was
  copied into this repository.
- REA's reference importer recorded source identity and file hashes. It did not
  execute the imported upstream applications.
- The GuzziOnBoard static comparator was run against the pinned
  `python-OBD` file. It parses the protocol dictionary as bounded AST data and
  compares exact hashes; it does not import or execute `python-OBD`.
  Reproduction result: `ELM protocol metadata review matches`.
- Static PE disassembly, source inspection, byte/hash checks, and existing
  synthetic verifiers in the pinned GuzziOnBoard research tree were treated as
  host-artifact evidence only. No serial port, CAN socket, adapter, ECU, or
  vehicle was opened.
- Any source-reported frame, source-reported identity, file-size rule, checksum,
  or tool success remains labeled as source-reported or derived. It is not an
  ECU acceptance result.

## 1. 11MP/MIU G4 transport reconciliation

### 1.1 What `GuzziCanDiag` statically builds

The GuzziOnBoard disassembly report attributes the following adapter command
sequence to the initialization block at `0x478c0a`–`0x478d57`:

| Order | Command     | What the static artifact establishes                     |
| ----: | ----------- | -------------------------------------------------------- |
|     1 | `ATZ`       | The tool emits a reset command string                    |
|     2 | `ATE 0`     | The tool emits echo-off                                  |
|     3 | `ATSP 6`    | The tool requests ELM protocol selector 6                |
|     4 | `ATSH 7A0`  | The tool requests transmit-header value `0x7A0`          |
|     5 | `ATCRA 7A8` | The tool requests a receive-address filter value `0x7A8` |

The same static pass reports adapter-dialect branches: `STP 33` for an STN-like
adapter path and `ATP2 33` for a Vgate path. The binary contains serial-rate
constants including 115200 and 38400; the analyzed builder does not establish
that either constant is the motorcycle CAN bus bitrate. The command strings are
therefore **source-derived adapter configuration**, not a captured wire
exchange.

The profile files in the pinned GuzziOnBoard tree record `0x7A0`/`0x7A8` as
candidate request/response identifiers and `ATSP 6` as the selected command.
That is useful provenance for the source tool, but an `ATSH`/`ATCRA` string does
not independently authenticate the physical bus, ECU, arbitration IDs, filter
mode, padding, or adapter firmware.

### 1.2 The selector contradiction

The two interpretations cannot both be used as settled facts:

| Evidence                                   | Selector/command interpretation                                                  | Evidence class                                        | What it does **not** prove                                                                 |
| ------------------------------------------ | -------------------------------------------------------------------------------- | ----------------------------------------------------- | ------------------------------------------------------------------------------------------ |
| `GuzziCanDiag V0.02` report and catalog    | `ATSP 6` described as ISO 9141-2; `STP 33`/`ATP2 33` treated as adapter dialects | Static interpretation of one PE and catalog prose     | Actual adapter firmware, CAN bitrate, framing, or ECU acceptance                           |
| Pinned `python-OBD` `_SUPPORTED_PROTOCOLS` | selector `3` = `ISO_9141_2`; selector `6` = `ISO_15765_4_11bit_500k`             | Source-level protocol metadata, exact file hash above | That the Guzzi adapter is a standard ELM implementation or that the ECU uses this selector |
| Pinned PcmHammer STN branch                | `STP 33` is documented for ISO 15765, 11-bit, 500 kbit/s                         | Third-party implementation/comment in a GM tool       | Moto Guzzi fitment, GuzziCanDiag version/clone behavior, or physical transport             |

The bounded conclusion is **`ATSP 6`/`STP 33` metadata contradiction**. Selector
numbering alone cannot establish that MIU G4 or 11MP uses K-Line, ISO 9141,
ISO-TP, or 500 kbit/s CAN in the target installation. The PcmHammer source is
corroboration that one STN implementation uses `STP 33` for CAN; it is not a
Guzzi capture or primary STN specification.

This is a correction to the strength of the earlier narrative, not a claim
that either interpretation is physically false. A future evidence package must
include an attributable adapter dialect/firmware identity and passive raw
traffic or a primary protocol specification before a transport profile can be
selected.

### 1.3 Application-layer bytes are not transport proof

The binary builds KWP-like service bytes and the catalog labels the application
as KWP2000. The static service surface includes:

| Builder bytes / family       | Static interpretation retained for research                                                                       | Boundary                                                           |
| ---------------------------- | ----------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------ |
| `10 03`, `3E 00`             | extended diagnostic session, tester-present candidates                                                            | No positive response or session transcript                         |
| `22 10 <local-id>`           | read-by-local-identifier shape; local identifiers include `0x30`–`0xA1` and an identification candidate at `0x7E` | Identifier meanings, lengths, scalings, and ECU acceptance unknown |
| `2E`                         | write-local-identifier shape                                                                                      | No authorized write result; no calibration write capability        |
| `31 ...`                     | routine-control candidates                                                                                        | No accepted routine response or safety semantics                   |
| `30 ...`, `2F ...`           | input/output-control candidates                                                                                   | No actuator acceptance or physical validation                      |
| `14 ...`, `18 ...`, `19 ...` | DTC clear/read candidates                                                                                         | No live ECU response; not promoted to diagnostics capability       |

A service number found in a PE is evidence that the host tool constructs that
byte pattern. It is not evidence that the selected ECU uses the same
application protocol, that a request was sent, or that a response was accepted.
In particular, the byte `0x37` in the 11MP request `22 10 37` is a local
identifier in that request; it must not be confused with a KWP transfer-exit
service.

## 2. MIU G4 and 11MP stored-data paths versus firmware memory

The strongest new artifact-side result is negative evidence about geometry.
The stored-data paths enumerate records; they do not disclose a flash address
window or a complete firmware image layout.

### 2.1 MIU G4 path

The pinned report identifies function `0x4825aa` (return at `0x4827e3`) and
its dispatcher case at `0x47b263`. The path:

1. builds `31 01 02 24` to obtain a count;
2. reads the count from response byte `+0x1e`;
3. skips a record when response byte `+0x1f` is `0xaa`;
4. enumerates `31 03 02 24 <index>`, with a one-byte index;
5. appends variable-length response data to `_MIUG4_StoredData.bin`.

The report records index range `1..count`, append index `index-1`, and the
payload interval derived from response length. This is an **index-ordered
stored-data stream**, not a `0x23` address/length read and not a firmware
backup. Record field meanings and the extent of the index space are unknown.

### 2.2 11MP path

The count step is function `0x46cf9c` (return at `0x46d097`, dispatcher case 9
at `0x47b29b`) and builds `22 10 37`. It reads a big-endian count word from
response bytes `+0x1d`/`+0x1e`, rejects sentinel values, and retains the count
at object `+0x10`.

The record writer is a separate callback function at `0x46d09a` (return at
`0x46d2aa`), registered at `0x485845` and invoked indirectly at `0x4092d9`. It
builds `33 24 <index>`, writes `_11MP_StoredData.bin`, and derives payload and
record length from the response. The count function does not own the file
write. This separation corrects the earlier plausible but wrong attribution of
the filename to `0x46cf9c`.

The count word and record loop use different response offsets. That oddity is
preserved rather than normalized into a guessed record format. The `imul 0xc8`
near `0x46d021` is a display/timestamp calculation divided by 10.0, not a
proven 200-byte record stride.

### 2.3 Frame census and its proper scope

The GuzziOnBoard verifier records 245 builder blocks for the stored-data/tool
frame surface. Within that census, frame stores are byte-sized, the deepest
touched frame offset is `+0x10`, the frame base is loaded into `ebp`, and the
frame base is not pushed as a call argument. The result rules out the ordinary
single wide-store form of a four-byte address in these builders.

It does **not** justify the stronger universal statement that no possible
request in every tool could carry an address: an address can be assembled one
byte at a time, and other family tools contain different request construction
patterns. The current result is therefore:

- no MIU G4/11MP physical address window was recovered from these stored-data
  functions;
- no complete memory-service sequence or image geometry was established;
- no 11MP/MIU G4 memory read or write is enabled.

The GuzziOnBoard profile state remains conservative: `image_size` is null,
`read_supported` is false, and `write_supported` is false for both families.
The MIU G4 technical manual cited by that profile reports a flash interval and
M95640 EEPROM in written material, but that is source-reported adjacent
information, not an accepted bus memory definition or target-specific map. It
is not adopted as application geometry here.

## 3. Related Marelli evidence and non-transfer rules

### 3.1 5AM/59M/5SM/5DM

The GuzziDiag `IAW5xWriter V0.24` analysis and the pinned `5am_util` sources
agree on a host-side 5AM/5x upload family:

- a 5AM image is treated as 327,680 bytes (`0x50000`);
- the source-derived checksum is a 16-bit sum over the plain image beginning at
  `0x4000` and spanning `0x4BFFE` bytes;
- the upload preparation stamps an 8-byte header and applies an 8-position
  rotate/add/invert transform;
- the source `5am_util` writer sends KWP-like session, security, erase,
  download, transfer, exit, and program-routine steps.

The upstream `onboard-logger` reader is especially important as a negative
provenance result. It requests 16 of 20 blocks and fills four 16-KiB blocks
with synthetic `0xFF` bytes:

|      Resulting file | Wire-requested bytes | Synthetic bytes | Synthetic interval  |
| ------------------: | -------------------: | --------------: | ------------------- |
| 327,680 (`0x50000`) |              262,144 |          65,536 | `[0x8000, 0x18000)` |

Therefore a repeated source-derived file can agree in the omitted interval
without observing those controller bytes. It is not a complete independently
read backup. The source lineage and host arithmetic are useful for a 5AM/5x
research question, but do not establish Moto Guzzi fitment, 11MP/MIU G4
transport, image admission, authorization, or recovery.

The `denandz/5am_util` README reports Ducati 848, Multistrada, and SC1000 test
contexts and explicitly describes its utility as a proof-of-concept needing
better response checking and recovery. Those source claims are not converted
into universal Marelli support.

### 3.2 7SM

The pinned Hypermotard source contains a source-labeled Ducati 7SM guide/logger
and 16,554 source-log exchanges. The GuzziOnBoard tree also contains
Moto Guzzi-labeled 7SM XDFs and one source-labeled 7SM stock image
(`hw310-6404DB51-2016Tuono-stock.bin`, 720,896 bytes, SHA-256
`680517fbe4aef526e938bb3e0c2671416d7a673d14f352beceec9f851425fe4a`). These
are useful family-specific artifacts for a separate 7SM pass only.

A 7SM diagnostic capture, XDF, or checksum rule does not prove MIU G4/11MP
fitment. The source logger has no 11MP/MIU G4 identity, flash image read, memory
geometry, authorization, or recovery proof.

### 3.3 15x and MIUG3

The GuzziOnBoard static work recovers host-side checksum/write arithmetic for
15M/15RC/15P and MIUG3, including synthetic emulations. The 15x result is
explicitly based on isolated emulation with synthetic images and no stock 15x
read; the MIUG3 and 5x results concern transmitted sums or writer paths, not a
universal stored-image signature. These results remain useful as bounded
family research, but none can be copied into MIU G4/11MP.

### 3.4 Definitions and map provenance

The pinned GuzziOnBoard tree contains Moto Guzzi XDFs for 15M/15RC/16M, 5AM,
7SM, and MIUG3. It contains no 11MP or MIU G4 XDF in the inspected
`guzzionboard/xdfs/moto_guzzi/` inventory, and both modern profiles have empty
parameter/actuator/routine arrays. A filename, model label, shared Marelli
name, or neighboring XDF is not an exact ECU/software/vehicle tuple. No map
may be enabled for offline editing until the target definition, extents,
scaling, limits, reserved areas, and integrity coverage are independently
matched.

## 4. Evidence gates

| Gate                                | Current result         | Why it remains blocked                                                                                                                                            |
| ----------------------------------- | ---------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Exact vehicle and ECU identity      | **Unknown / blocked**  | `MIUG4`, `11MP`, model/year notes, `ATSH 7A0`, and local identifiers are source/artifact labels, not a private-preserved vehicle + ECU HW/SW/calibration tuple    |
| Image provenance and completeness   | **Unknown / blocked**  | No attributable 11MP/MIU G4 stock image or complete identity-tagged read was found; stored-data files are indexed records, not firmware                           |
| Map/definition fitment              | **Unknown / blocked**  | No 11MP/MIU G4 XDF/map was found; neighboring Marelli definitions do not establish exact fitment or scalings                                                      |
| Integrity/checksum/signature        | **Unknown / blocked**  | No 11MP/MIU G4 image field, checksum algorithm, signature coverage, or positive/negative accepted-image fixtures; host frame checks do not validate a calibration |
| Transport and application admission | **Unknown / blocked**  | `ATSP 6`/`STP 33` interpretation is contradictory and no raw target capture or positive response exists                                                           |
| Authorization/security              | **Unknown / blocked**  | No exact-family security exchange, key provider, authorization credential, or admission result; no bypass is attempted                                            |
| Read/backup                         | **Blocked**            | No independently verified complete read, double-read comparison, or readback of an image; 5AM partial-read evidence reinforces the requirement                    |
| Write/flash                         | **Blocked and absent** | No exact target, image, geometry, authorized writer, accepted session, or physical validation                                                                     |
| Readback comparison                 | **Blocked**            | No physical post-write readback exists; stored-data enumeration is not image readback                                                                             |
| Power-loss/recovery                 | **Unknown / blocked**  | No controlled interruption, sacrificial ECU test, recovery path, or recovery capture                                                                              |
| Physical validation                 | **Not performed**      | No ECU, adapter, CAN/K-Line bus, motorcycle, or live session was used                                                                                             |

## Capability disposition

| Operation                                          | Disposition after this pass                                                                      |
| -------------------------------------------------- | ------------------------------------------------------------------------------------------------ |
| Static inspection of public artifacts              | Allowed, bounded, and source-attributed                                                          |
| Passive analysis of an existing authorized capture | Allowed as analysis only; raw capture provenance and privacy gates still apply                   |
| Synthetic frame/application rehearsal              | Allowed only to test parsers, contradictions, and failure handling; never physical validation    |
| MIU G4/11MP transport default                      | Not selected; no product default or live connector path                                          |
| Live diagnostics                                   | Not enabled for these families; the static service surface is not a validated session            |
| Firmware/image inspection                          | No 11MP/MIU G4 image capability; neighboring Marelli inspection remains source-scoped            |
| Offline map editing/export                         | Blocked for 11MP/MIU G4; no exact definition/provenance gate cleared                             |
| ECU read/backup                                    | Blocked                                                                                          |
| ECU write/flash                                    | Blocked and absent                                                                               |
| Checksum/signature repair                          | Not provided for MIU G4/11MP; related family arithmetic remains report-only and non-transferable |
| Recovery                                           | Unsupported; no recovery capability or procedure established                                     |

## Required next evidence for a future exact target

A new pass should not start with a generic Moto Guzzi model name or Marelli
family label. For one lawfully owned, exact target, preserve the original
artifacts privately and record only stable, non-sensitive references in Git:

1. ECU label and connector photographs, manufacturer/part number, hardware and
   software/calibration identifiers, model/year/market, and the exact vehicle
   tuple; retain full VIN privately and do not commit it.
2. Adapter model, firmware/clone identity, serial settings, command dialect,
   CAN bitrate/addressing or K-Line settings, wiring/common ground, and a
   passive raw capture before interpreting application bytes.
3. A raw identity response tied to the target, with no claim that a human-readable
   string alone authenticates the ECU.
4. An unmodified image or dump with acquisition method, tool version, byte
   length, address geometry, SHA-256, and completeness status; preserve the
   original and keep synthetic/padded regions explicitly separate.
5. A matching definition with exact offsets, dimensions, endianness, scales,
   axes, limits, reserved/signature/checksum areas, and at least one independent
   image or controlled before/after pair.
6. Controller-specific integrity and admission evidence, including positive and
   negative fixtures. A frame checksum, host sum, file CRC, or checksum routine
   from 5AM/7SM/15x/MIUG3 is not enough.
7. An authorized read/readback sequence with two agreeing complete reads, stable
   power/timing requirements, cancellation/timeout behavior, and a separate
   authorization decision. Do not infer a key or reuse a neighboring-family
   security routine.
8. A sacrificial-hardware interruption and recovery demonstration, including
   power-loss state, recovery entry conditions, restored identity, and verified
   post-recovery readback.

Until these gates are independently supported, keep read/backup, calibration
mutation, write/flash, checksum repair, and recovery disabled.

## Search boundary and stopping rule

The GuzziOnBoard continuation records selected GitHub-indexed searches, seven
pinned Marelli-related repository heads, 20 selected blobs, the source-reported
7SM log corpus, and the GuzziDiag mirror inventory. The mirror inventory
contains 118 manifest-listed files and 117 ZIP archives plus one standalone
executable; extension scanning found no `.bin`, `.rom`, `.hex`, `.s19`, `.srec`,
`.pcap`, `.pcapng`, `.log`, `.csv`, or `.trc` candidate in that manifest. This
is an extension-limited inventory, not proof that embedded or differently named
images/captures do not exist.

The search also found no attributable 11MP/MIU G4 memory image or recovery
sequence. Search results are indexed and bounded; private, deleted, commercial,
non-GitHub, unindexed, and differently named material may exist. The stopping
rule is to avoid promoting a nearby Marelli family, a tool label, an ELM selector,
a stored-data file, or a source comment into universal Moto Guzzi support.

## Reproducibility references

The detailed derivations remain in the pinned GuzziOnBoard tree:

- [`docs/GUZZIDIAG_BINARY_ANALYSIS.md`](https://github.com/ahardkore/GuzziOnBoard/blob/53f02da79801ae377bae0306193c42f1c98aca2b/docs/GUZZIDIAG_BINARY_ANALYSIS.md)
  §5 and §9.
- [`reports/marelli-security/MIUG4-11MP-storeddata.md`](https://github.com/ahardkore/GuzziOnBoard/blob/53f02da79801ae377bae0306193c42f1c98aca2b/reports/marelli-security/MIUG4-11MP-storeddata.md)
  and its JSON result/verifiers.
- [`guzzionboard/catalog/ecus/miug4.json`](https://github.com/ahardkore/GuzziOnBoard/blob/53f02da79801ae377bae0306193c42f1c98aca2b/guzzionboard/catalog/ecus/miug4.json)
  and [`11mp.json`](https://github.com/ahardkore/GuzziOnBoard/blob/53f02da79801ae377bae0306193c42f1c98aca2b/guzzionboard/catalog/ecus/11mp.json),
  retained as conservative profiles with physical support disabled.
- [`experiments/tuning-installers/elm_protocol_review.py`](https://github.com/ahardkore/GuzziOnBoard/blob/53f02da79801ae377bae0306193c42f1c98aca2b/experiments/tuning-installers/elm_protocol_review.py)
  and [`elm-protocol-review.json`](https://github.com/ahardkore/GuzziOnBoard/blob/53f02da79801ae377bae0306193c42f1c98aca2b/experiments/tuning-installers/elm-protocol-review.json),
  which preserve the contradiction without changing either source.
- [`docs/TUNING_MARELLI_REPOSITORY_SEARCH.md`](https://github.com/ahardkore/GuzziOnBoard/blob/53f02da79801ae377bae0306193c42f1c98aca2b/docs/TUNING_MARELLI_REPOSITORY_SEARCH.md)
  for the related source heads, 5AM omitted-region accounting, 7SM log limits,
  and search boundary.

No new REA runtime capability was added by this audit. It records an evidence
boundary and a next-family research disposition only.
