# Ducati public-research audit

**Review date:** 2026-12-08
**Scope:** the next motorcycle brand after the bounded Moto Guzzi/Marelli pass.
This pass covers Ducati-specific public evidence in three separate layers:
Mitsubishi CAN broadcast telemetry, the Panigale V2 dashboard service-indicator
routine, and related Ducati Marelli 5AM/7SM evidence.

**Boundary:** static, passive, and synthetic analysis only. No upstream
application, Swift binary, Arduino firmware, serial adapter, CAN interface,
ECU, Ducati motorcycle, calibration image, service reset, map mutation, flash,
or recovery operation was executed.

**Disposition:** public sources support a narrowly described passive CAN
telemetry decoder and source-reported dashboard service-reset research. They do
not establish a universal Ducati profile, exact ECU/vehicle fitment, a
calibration-image workflow, checksum/signature admission, authorization for
programming, complete readback, or recovery. No Ducati write or flash
capability is added or enabled by this audit.

## Executive conclusion

Ducati evidence separates into distinct targets that must not be merged:

1. **Mitsubishi CAN broadcast telemetry.** The pinned
   `DucatiPanigaleCanBus` source says it was tested on a Panigale 899 and names
   Panigale, Multistrada, and Diavel applications. Its firmware calls
   `CAN.observe()`, starts CAN at 500 kbit/s, and consumes standard 11-bit IDs
   `0x18`, `0x80`, and `0x100`. It has no ECU identity exchange, diagnostic
   memory service, image read, or calibration write.
2. **Panigale V2/959 dashboard service reset.** The pinned
   `moto-service-tool` source describes a KWP/UDS-over-CAN ELM327 workflow for
   a dashboard ECU at `0x7E3`/`0x7EB`, with `ATSP6`, `ATCAF0`, manual ISO-TP
   length bytes, service-record reads, a routine triple, and post-routine
   record comparison. Its “validated” Panigale V2 claim is source-reported;
   this audit did not reproduce it. It is a maintenance routine, not ECU
   calibration programming.
3. **Ducati Marelli 5AM/7SM/59M.** Public XDFs, source-reported telemetry,
   and host-side writer/checksum research exist, but they describe different
   ECU families and generations. A Ducati filename, Marelli family name, or
   neighboring 5AM/7SM result does not identify a selected ECU or clear a
   programming gate.

The next exact evidence needed is a private-preserved Ducati vehicle/ECU tuple,
an attributable raw capture or image, and independently repeatable acceptance
and recovery evidence. Until then, keep calibration read/write, checksum
repair, and recovery blocked.

## Source boundary and receipts

The following exact public heads were checked out into scratch directories and
imported with REA's historical reference-source importer. The receipts remain
outside Git:

| Source                                                                                                                            | Pinned commit                              | Receipt/root                                                                                                                                                                                                    | Relevant files                                                                                                                                                                                                                                                                                        |
| --------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [renatobo/DucatiPanigaleCanBus](https://github.com/renatobo/DucatiPanigaleCanBus/tree/03e7127c69ee3398c03076352ac93bbd3f795ce2)   | `03e7127c69ee3398c03076352ac93bbd3f795ce2` | `/tmp/rea-ducati-panigale-can-reference-full.json`; root `8453d56d5e4dcd15e73fe333035897c89d94e05776f447cd530bd62a17bf9319`; receipt SHA-256 `639da2816e8e86594f31fdf3f01af3db4b6764ea55ae7ad9802f06b780c034a6` | `README.md` `3225bb1b62b6b9ff625e72c5465ed9c6f5e31586f6c10ee85e43a0bb63173d24`; `src/canbusble.cpp` `0b5fd85ea824295646c1586b07c61b75c13209fc26b13cb8483ebd6acdee10b1`                                                                                                                                |
| [slava-fm/moto-service-tool](https://github.com/slava-fm/moto-service-tool/tree/ac39e456fdc9e93c1a0c64c426c8b6d0e1385e45)         | `ac39e456fdc9e93c1a0c64c426c8b6d0e1385e45` | `/tmp/rea-ducati-service-reference-full.json`; root `1374531828385d41d1cbe0a1635ecde3c78eef48fd2dbd8bcab573b176f43b6e`; receipt SHA-256 `462ddafb391a7a0b2d4145c305fd8ee5402d32e69342a9eec45d21b3a6b178b1`      | `README.md` `b76cf5a6049943c7f4dab6509749c5bc83a76109accfa24f83caecb00297cf34`; `reset-scripts/annual-service-reset.txt` `49376f1c492cfa863b72fe0f78571739a448ff6166e329d2518bc89f6ca5e8e5`; `Sources/DucatiResetKit/Elm327.swift` `e2d29c413ac7b657d16f0fd590de4d07a0d28cba15604ae0413043dda93616a2` |
| [ahardkore/GuzziOnBoard](https://github.com/ahardkore/GuzziOnBoard/tree/53f02da79801ae377bae0306193c42f1c98aca2b)                 | `53f02da79801ae377bae0306193c42f1c98aca2b` | `/tmp/rea-guzzionboard-reference-full.json`; root `4a36ba1a28235745b7f9cbfde4782d3227a4916eb1c6e81080155d41ddc0262c`                                                                                            | Ducati decoder `guzzionboard/ducati_panigale_can.py` `34cba1ed01fd8b842f2503f4dd6677b7dfd46a7a66c13e98eaa16186a21bee16`; service-reset builders `guzzionboard/ducati_service_reset.py` `1542a88ddf30eb67dbc8eed692aaa929b2a05e30ae53a6334ae641cefefab920`                                             |
| [Vasiy/onboard-logger](https://github.com/Vasiy/onboard-logger/tree/7caf4e59ae2ef83b94fa50fa11de1cdde89c8494)                     | `7caf4e59ae2ef83b94fa50fa11de1cdde89c8494` | `/tmp/rea-moto-5am-logger-reference-full.json`; root `fac170df32d048288c58af147dc453276417fc5ea94e20aced571b78e9e5d89f`                                                                                         | Source-derived 5AM read/write path and omitted-region accounting                                                                                                                                                                                                                                      |
| [denandz/5am_util](https://github.com/denandz/5am_util/tree/73ba179513bf750004e9e06e6262d94d6c300260)                             | `73ba179513bf750004e9e06e6262d94d6c300260` | `/tmp/rea-5am-util-reference-full.json`; root `aee3ab38cea06640317df4cd52b5f98429e0a0db18c2df05e3fed239983516f9`                                                                                                | Ducati-tested-source claims, 5AM geometry and host writer sequence                                                                                                                                                                                                                                    |
| [matfroh/hypermotard_821_logger](https://github.com/matfroh/hypermotard_821_logger/tree/5625deb1e88bed8f0ffbed67fd825f92c2b5603e) | `5625deb1e88bed8f0ffbed67fd825f92c2b5603e` | `/tmp/rea-7sm-logger-reference-full.json`; root `d1507da395399c4fe052f01694abd081c52d146fe1f1bc4b0bafd71a5721b67c`                                                                                              | Source-reported Ducati 7SM telemetry corpus and guide                                                                                                                                                                                                                                                 |

No source binary, calibration image, customer capture, credential, or private
vehicle identifier was copied into REA. Upstream sources were read as evidence;
none was launched or connected to hardware.

## 1. Ducati Mitsubishi CAN broadcast telemetry

### 1.1 What the pinned source actually does

The upstream firmware is a CAN listener/logger with an ESP32 BLE output path.
Static source observations:

- `CAN.observe()` is called before `CAN.begin(500E3)`.
- The handler registers `CAN.onReceive(onReceive)` and only branches on IDs
  `0x80`, `0x18`, and `0x100`.
- The checked source contains no `CAN.beginPacket`, `CAN.write`, or
  `CAN.endPacket` call. Its BLE reboot characteristic reboots the logger; it
  is not an ECU command path.
- The README describes a Ducati DDA four-pin wiring arrangement: power,
  ground, CAN high, and CAN low. Connector similarity is not a vehicle or ECU
  identity proof.

The source README says testing was done on a Panigale 899 and names other
Panigale, Multistrada 1200, and Diavel models as similar Mitsubishi-ECU
applications. These are source fitment claims, not independent verification of
every named model or software revision.

### 1.2 Raw frame fields and output interpretation

| CAN ID  | Source bytes                                | Source-derived channel                                            | Status                                                  |
| ------- | ------------------------------------------- | ----------------------------------------------------------------- | ------------------------------------------------------- |
| `0x80`  | `b4 / 2`, `b5*256 + b6`                     | throttle/APS and engine speed                                     | source-derived; no ECU identity or checksum             |
| `0x18`  | `((b4 & 0x1f) << 4) + (b5 >> 4)`, `b4 / 32` | rear-wheel speed and raw gear value                               | source-derived; raw gear is not mapped to a gear number |
| `0x100` | `b3 - 40`, `b5 - 40`, `b4`                  | engine/coolant temperature, ambient/air temperature, battery byte | source-derived; downstream Lua divides battery by 10    |

The GuzziOnBoard offline decoder retains the original frame bytes and labels
these values as research leads. Its synthetic tests prove parser behavior only;
they do not validate a Ducati bus, frame direction, byte order, scaling, or
physical signal meaning. The source code has a compile-time simulator that
produces artificial values, so simulator output must not be mistaken for a
capture.

### 1.3 What this path does not establish

The listener does not identify an ECU part number, hardware/software tuple,
vehicle VIN, calibration ID, or model. It does not issue diagnostic requests,
perform ISO-TP, read DTCs, access memory, calculate a calibration checksum, or
write to an ECU. Matching `0x18`, `0x80`, or `0x100` on another Ducati is not
sufficient to select this decoder without exact source/vehicle evidence.

## 2. Panigale V2 dashboard service-reset evidence

### 2.1 Source-reported target and scope

The pinned `moto-service-tool` README describes a native Swift/macOS and CLI
ELM327 tool for Ducati Panigale V2 (2020–2024) and 959/Superquadro fitments. It
claims the service reset is validated on the author's stated Panigale V2
platform, while other model profiles are explicitly experimental. The README
also says the tool does not tune or flash ECU maps and does not include
immobilizer defeat.

The target is a **dashboard service-indicator routine**, not an engine firmware
read/write operation. The source's dashboard endpoint is `0x7E3` with response
`0x7EB`; its engine diagnostics use `0x7E0`/`0x7E8`. These endpoints and the
model claim are source-reported and not authenticated against an independent
Ducati ECU label or raw capture in this pass.

### 2.2 Static request sequence

The checked reset script and Swift builder contain this source-derived setup and
application sequence:

```text
ATZ
ATE0
ATL0
ATS1
ATSP6
ATCAF0
ATAT1
ATSH7E3
ATCRA7EB
021001       # diagnostic session candidate
021A91       # read service record candidate
021A93       # read service record candidate
04310900     # StartRoutine candidate: 0x0900
023309       # RequestRoutineResults candidate
04320900     # StopRoutine candidate: 0x0900
023E00       # TesterPresent candidate
021A91       # reread
021A93       # reread
```

`ATCAF0` leaves manual ISO-TP single-frame length bytes in the commands. The
Swift source checks for positive response shapes beginning with `0x71`, `0x73`,
and `0x72`, then compares the two service-record values before and after the
routine. This establishes the behavior of the **host implementation** and its
self-check; it does not establish a response from the ECU in this audit.

The source also exposes generic diagnostic operations such as `10`, `22`,
`2E`, `27`, `31`, `3E`, VIN `22 F190`, and Mode-03 DTC reads. Generic UDS/KWP
helpers and an optional security-key API do not establish that the selected
Ducati ECU accepts a given service, and no key algorithm or programming routine
is supplied by this pass.

### 2.3 Safety and provenance boundaries

The source application defaults to a dry-run/read-only path and requires an
explicit confirmation flag before sending the reset. That is an application
safety behavior, not ECU authorization. The source recommends learning unknown
reset bytes from a MelcoDiag capture because the reset bytes are undocumented.
No such raw capture is bundled in the pinned tree, and no reset was replayed.

A dashboard record change after a service routine is not calibration readback.
It does not prove engine-image integrity, map fitment, flash admission, or
recovery after interrupted programming.

## 3. Related Ducati Marelli evidence

### 3.1 IAW 5AM

The pinned `5am_util` README claims successful firmware downloads from Ducati
848, Multistrada, and SC1000 contexts. Its source describes a 327,680-byte
(`0x50000`) IAW5AM image, a host-side 16-bit sum over the image region, a
security exchange, erase/download/transfer/program steps, and an 8-position
upload transform.

The reader is not a complete independent backup: its C implementation writes
`0xff` into blocks 2 through 5 and reads blocks 0, 1, and 6 through 19. The
related onboard-logger source preserves the same omitted interval
`[0x8000, 0x18000)`, 65,536 synthetic bytes of a 327,680-byte output. The
source-derived protocol and checksum arithmetic are therefore not proof of a
complete Ducati image, exact fitment, ECU admission, or recovery.

The GuzziOnBoard tree contains numerous Ducati 5AM XDF filenames, including
848, 1098, 1198, Multistrada, Monster, Streetfighter, and SC1000 variants. A
definition filename is not an authenticated image/ECU/software tuple. No Ducati
image and no independent pair of exact-target reads was introduced by this
pass.

### 3.2 IAW 7SM

The pinned Hypermotard 821 source calls the target a Marelli 7SM and reports
`ATSP6`, `ATCAF0`, `ATSH7E0`, `ATCRA7E8`, and KWP service `0x21` telemetry. Its
repository includes source-reported CSV data with 16,554 diagnostic exchanges.
The source guide itself labels some channel interpretations as plausible or
unconfirmed and does not provide an ECU hardware/software tuple, flash image,
map provenance, or programming/recovery evidence.

This is useful as a Ducati 7SM diagnostic-source lead only. It must not be used
to infer a Ducati 5AM image layout, a universal 7SM map, or an 11MP/MIU G4
transport. The earlier source analysis recorded that the CSV lacks CAN
arbitration IDs, full adapter initialization, and authenticated ECU identity.

### 3.3 IAW 59M and older Marelli families

The GuzziOnBoard catalog retains Ducati 59M family names and a broadcast-CAN
lead, but the diagnostic LDI map remains forum prose rather than a pinned raw
capture. The profile therefore keeps physical access blocked. This audit adds
no 59M read/write or checksum claim.

## 4. Evidence gates

| Gate                                  | Current result                                        | Why it remains blocked                                                                                                                           |
| ------------------------------------- | ----------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| Exact Ducati vehicle and ECU identity | **Partial source claims / blocked**                   | Panigale model names, CAN IDs, dashboard headers, and Marelli family labels do not provide a private ECU HW/SW/calibration tuple                 |
| Transport fitment                     | **Source-scoped only**                                | The listener's 500 kbit/s CAN and the service tool's `ATSP6`/`ATCAF0` are different paths; neither is a universal Ducati transport               |
| Image provenance/completeness         | **Unknown / blocked**                                 | No exact-target Ducati image or complete independent read was supplied; 5AM source readers synthesize four blocks                                |
| Map/definition fitment                | **Unknown / blocked**                                 | Ducati XDF filenames are not matched to a target image, software version, hardware revision, or controlled changes                               |
| Integrity/checksum/signature          | **Unknown / blocked for Ducati target**               | 5AM host sums and related 7SM arithmetic are source/family-specific; no Ducati target acceptance fixtures or signature coverage were established |
| Dashboard service-routine admission   | **Source-reported, not independently confirmed here** | The Panigale V2 source claims validation, but this pass has no raw response transcript or physical reproduction                                  |
| Calibration authorization/security    | **Unknown / blocked**                                 | The service reset is not calibration programming; generic `0x27` helper code does not establish a Ducati key or authorization                    |
| Firmware read/backup                  | **Blocked**                                           | No complete exact-target read, double-read agreement, or image readback                                                                          |
| Calibration write/flash               | **Blocked and absent**                                | No exact image, geometry, admission sequence, recovery path, or physical validation                                                              |
| Service-reset readback                | **Source-reported only**                              | Dashboard records `0x91`/`0x93` are maintenance-state verification, not firmware readback                                                        |
| Power-loss/recovery                   | **Unknown / blocked**                                 | No interruption test, sacrificial ECU, recovery entry, or post-recovery read                                                                     |
| Physical validation                   | **Not performed**                                     | No adapter, bus, ECU, or Ducati motorcycle was used                                                                                              |

## Capability disposition

| Operation                                   | Disposition after this pass                                                                            |
| ------------------------------------------- | ------------------------------------------------------------------------------------------------------ |
| Offline parsing of supplied Ducati CAN text | Allowed only as source-scoped research analysis with raw bytes retained                                |
| Passive Mitsubishi CAN telemetry            | Source-backed decoder boundary only; no live Ducati capability added here                              |
| Panigale service reset                      | Not enabled by this REA audit; source-reported write routine remains outside the bounded passive scope |
| ECU identification                          | Not established by matching CAN IDs or model strings                                                   |
| Ducati image/map editing                    | Blocked pending exact identity, image, definition, and integrity evidence                              |
| ECU read/backup                             | Blocked                                                                                                |
| ECU write/flash                             | Blocked and absent                                                                                     |
| Checksum/signature repair                   | Not provided for Ducati targets                                                                        |
| Recovery                                    | Unsupported                                                                                            |

## Required next evidence for an exact Ducati target

For one lawfully owned target, preserve the original evidence privately and
record only stable non-sensitive references:

1. Exact Ducati model/year/market, ECU and dashboard labels, hardware/software
   identifiers, connector, VIN privately, and whether the target is Mitsubishi
   CAN, Marelli 5AM/7SM/59M, or another controller.
2. Adapter model/firmware, wiring and power state, CAN bitrate/addressing or
   ELM dialect, and a passive raw capture before interpreting any frame or
   routine.
3. For telemetry, enough raw frames to establish direction, cadence, DLC,
   counters/checksums if present, and controlled changes for each candidate
   signal. A recognized ID alone is not a signal proof.
4. For service reset, an attributable raw request/response transcript and
   independent before/after record hashes; keep it separate from calibration
   programming evidence.
5. For calibration work, an unmodified exact-target image with length,
   acquisition method, SHA-256, read geometry, two agreeing reads, matching
   definition, controlled deltas, and independently tested checksum/signature
   coverage.
6. An authorized programming/readback sequence, stable-power and cancellation
   behavior, and a recovery demonstration on sacrificial hardware.

No source claim, service-routine acknowledgement, frame checksum, XDF name, or
same-brand ECU label clears these gates by itself.

## Search boundary and stopping rule

This pass inspected two exact Ducati repository heads, the related pinned
Marelli sources already used by the Moto Guzzi audit, the Ducati-specific
GuzziOnBoard modules, and the existing source-research notes. It did not search
private/commercial tooling, query update services, collect a new capture, or
seek authorization bypasses. The stopping rule is to keep the Ducati
telemetry, dashboard maintenance, and ECU calibration paths separate until
exact-target evidence joins them.

## Reproduction references

- [DucatiPanigaleCanBus source](https://github.com/renatobo/DucatiPanigaleCanBus/tree/03e7127c69ee3398c03076352ac93bbd3f795ce2)
- [Moto Service Tool source](https://github.com/slava-fm/moto-service-tool/tree/ac39e456fdc9e93c1a0c64c426c8b6d0e1385e45)
- [GuzziOnBoard Ducati decoder](https://github.com/ahardkore/GuzziOnBoard/blob/53f02da79801ae377bae0306193c42f1c98aca2b/guzzionboard/ducati_panigale_can.py)
- [GuzziOnBoard Ducati service-reset builder](https://github.com/ahardkore/GuzziOnBoard/blob/53f02da79801ae377bae0306193c42f1c98aca2b/guzzionboard/ducati_service_reset.py)
- [5AM source pass](https://github.com/denandz/5am_util/tree/73ba179513bf750004e9e06e6262d94d6c300260)
- [Ducati 7SM source-reported logger](https://github.com/matfroh/hypermotard_821_logger/tree/5625deb1e88bed8f0ffbed67fd825f92c2b5603e)

No product capability or Ducati transport default was changed by this audit.
