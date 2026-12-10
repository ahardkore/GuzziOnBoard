# Buell DDFI/EBR public-research audit

**Review date:** 2026-12-08
**Scope:** the next motorcycle brand after the Harley pass: Buell DDFI,
DDFI-2, DDFI-3, and the related factory-race/EBR ECM identifiers. The review
is static and read-only. No source program, vendor binary, serial adapter,
ECM, vehicle, calibration write, or recovery operation was executed.

**Disposition:** stronger public evidence than the Harley pass, but still
**synthetic-offline/research-only**. The evidence supports protocol and EEPROM
map study, one source-reported 2005 XB9SX/BUEIB hardware target, and a
source-implemented EEPROM read/write/readback workflow. It does not establish a
universal Buell profile, a controller calibration checksum/signature, OEM or
other authorized programming admission, full-firmware coverage, or power-loss
recovery.

## Addendum, 2026-12-09: the EEPROM has no in-image checksum

This audit left one question open that turned out to be answerable from the two
owner-labelled images it already cites, plus a same-family second image.

**Question.** Does a Buell DDFI EEPROM store a calibration checksum that has to be
recomputed after an edit?

**Answer: no.** Three independent lines agree.

1. *The scan.* Every span of at least 0x40 bytes in `BUEIB.eeprom` (1 206 B) and
   `BUE2D.eeprom` (3 796 B) was tested for a stored byte sum or 16-bit word sum,
   big- or little-endian, in **both** conventions - the sum of the span before
   the field, and the sum of the whole span with the field included - equal to or
   complementing a value stored at that span's own tail. Geometries were then
   re-keyed relative to each file's end and kept only if both images shared them.
   A same-size random-bytes control was run: **340 shared geometries for the real
   pair against 587 for random data**, i.e. the real files share *fewer*
   coincidences than noise. A whole-image CRC-32 is not present at any tail
   position either.
2. *The code.* XBTune's `burn.rs` verifies a burn by re-reading each page and
   comparing; there is no checksum step. Its page/chunk model (`eeprom.rs`) has no
   checksum field. The one checksum it does implement is the frame XOR in
   `pdu.rs`, over the serial frame, and its own notes say that XOR "misses some
   errors" - which is why it double-reads.
3. *The image.* The ecmdroid page tables put page 0 last for BUEIB: 4 bytes at the
   very end, and they are `00 00 00 00` in the OEM image. The only slot a
   checksum could occupy is empty.

**What this does and does not license.** It makes Buell the one family here whose
checksum stage reads `not-applicable` instead of `unavailable`, and it moves the
13 Buell definitions from orphan to a real profile (`buell_ddfi_eeprom`) with two
inferred vehicle rows. It does **not** open the write path: no transport is
implemented, no ECM was read or written to produce this, and a burn that cannot
be checksum-verified is a burn whose only verification is a readback — which is
also what the upstream tool does. `catalog/in_image_checksum.json` records the
verdict with its limits; `guzzionboard/in_image_checksum.py` reruns both halves
of the scan, and `tests/test_in_image_checksum.py` pins the Buell numbers.

## Executive conclusion

Buell is a distinct family and must not inherit Harley J1850/CAN assumptions.
The public DDFI protocol is a serial framed exchange with stock ECM address
`0x42` at 9600 baud and a factory-race address `0x55` at 19200 baud. The public
sources expose version, runtime, DTC, active-test, EEPROM GET, and EEPROM SET
shapes. They also provide source-derived EEPROM layouts and XDF-style map
metadata for 19 ECM ID prefixes.

The strongest target evidence is XBTune's source-described first hardware target:
a **2005 Buell XB9SX with ECM ID BUEIB**. Its repository contains two
source-described owner-labeled 1,210-byte BUEIB images, one read by XBTune and
one saved through EcmDroid from the same ECM on the same day. The files are
byte-identical, but that is one owner's pair, not independent target
corroboration. XBTune states that BUEIB is the only real hardware target written
so far; the other IDs and factory-race paths are simulator-tested or untested.

The family therefore clears neither the exact-target gate for every selector nor
the integrity, authorization, and recovery gates. A valid host frame XOR, a
file CRC-32, an EEPROM layout, an ACK, or a successful source test is not a
controller calibration checksum, signature, authorization proof, or recovery
procedure.

## Sources and bounded receipts

The following pinned public trees were inspected without executing their source.
The REA import is a historical inventory: it hashes files and records source
identity; it does not prove runtime behavior or physical fitment.

| Source                                                                                                              | Pinned commit                              | What it contributes                                                                                                                                                                        | REA receipt                                                                                                                                                                                                                     |
| ------------------------------------------------------------------------------------------------------------------- | ------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [`kz6fittycent/XBTune`](https://github.com/kz6fittycent/XBTune/tree/dee79084c93b2a310df9e82d44df42a93983c5a9)       | `dee79084c93b2a310df9e82d44df42a93983c5a9` | Open Rust implementation, Buell catalog, source-derived definitions, owner-labeled BUEIB fixtures, simulated and source-reported EEPROM read/write workflow                                | `/tmp/rea-buell-xbtune-reference-full.json`; root `38260f55d8a4b2e33ae33573b8e27012df6feea0169f399a19352ec3ecdec12b`; manifest `hsm_cc8ce73ef1e20b6ada208acf63e159235aac93aa9a1808ed43bf30e56fb8af6a`                           |
| [`ecmdroid/ecmdroid`](https://github.com/ecmdroid/ecmdroid/tree/2f17d29f5b08f67fb357ee8f2ec21e7ae930343e)           | `2f17d29f5b08f67fb357ee8f2ec21e7ae930343e` | Upstream GPL source for framing, version/runtime/GET/SET/function commands, EEPROM geometry, database, and test fixtures                                                                   | `/tmp/rea-ecmdroid-reference-full.json`; root `c67dd08a339e369611a8b0633df9fa343eac75313ff6606eb038a8c2406195db`; manifest `hsm_d39f83dd43fb969e217c0ea3cf5997f81fc0089b1a136ab1067e43615d3ce904`                               |
| [`gkostolny/ecmdroid-ios`](https://github.com/gkostolny/ecmdroid-ios/tree/8bdf53090f417be5c74b0761438a0f497f99cea0) | `8bdf53090f417be5c74b0761438a0f497f99cea0` | Independent-looking iOS port with the same Buell protocol, EEPROM editor/backup, DTC, and active-test surfaces; treated as corroborating implementation, not independent physical evidence | `/tmp/rea-buell-ecmdroid-ios-reference-full.json`; root `d4125e06445d26feef74021dd389641ad9f2b7bc2319e9d5bfd86b410d319399`; manifest `hsm_927deba9af7166e0a48cae72c0042b0fc889637da2c77cf2214aa6ce13ec137b`                     |
| [`nijine/buell-logger`](https://github.com/nijine/buell-logger/tree/fe3597dbe35bff73555f75a210cd3a7fb4d00376)       | `fe3597dbe35bff73555f75a210cd3a7fb4d00376` | DDFI-1 runtime polling/logger: 9600 baud, `0x43` request, 99-byte reply, BUEKA header and scalar decoding                                                                                  | `/tmp/rea-buell-logger-reference-full.json`; root `12a1d96656ad55fdb2f3ddbc8166773fd20f53a755da34b3f842e2b0d612320f`; manifest `hsm_f088096d4e065431db2a5cee0148e1b8a7dbb354f0655e67cb053e4cbd9ddcdc`                           |
| [`ahardkore/GuzziOnBoard`](https://github.com/ahardkore/GuzziOnBoard/tree/53f02da79801ae377bae0306193c42f1c98aca2b) | `53f02da79801ae377bae0306193c42f1c98aca2b` | Existing Buell source/docs audit, XDF research, capture-search ledger, and offline-gate conclusions                                                                                        | Existing REA receipt in `2026-12-08-rea-harley-reference-analysis.md`: root `4a36ba1a28235745b7f9cbfde4782d3227a4916eb1c6e81080155d41ddc0262c`; manifest `hsm_9114ec6b4fbc591093ece2c5df429a55f005b941827a80e01993d87315e3934e` |

Selected source-member hashes include XBTune `README.md`
`94021594dfad1e422aa8e83f7bbef4e0cbb8f1d9f7684f2459482ead136d3554`,
`crates/xbtune-core/src/read.rs`
`bd4c566d2ea1d57600fbdabf70aa82cf814541bce80b4d6889e33d9ddb62d4eb`,
`crates/xbtune-core/src/burn.rs`
`b91a17264309aca5f81c19f0ebe53678ece6876aa172ffbff7c2b509bca63d00`, and
`crates/xbtune-proto/src/pdu.rs`
`44091f365238ac3c49d34c3a412ce3b077d01c5b707678a35c7f7378d9aeed07`.
The source-described owner BUEIB pair has SHA-256
`9893eedaf637109c9ff6d69d7f6d266c8ab39ae1208f7a0147ffcd0d4359bd0f` and
length 1,210 bytes. The pair is not copied into REA.

## Family identity and transport

### Exact family labels are not exact bike identity

The public catalog lists these source-level families and selectors:

- DDFI tube-frame selectors `BUEGC`, `BUEIA`, `BUEJA`, and `BUEKA`, broadly
  labelled tube-frame 1999–2002.
- DDFI-2 XB selectors `BUECB`, `BUEGB`, `BUEIB`, and `BUEIC`, broadly covering
  XB model years 2003–2007; `BUEIC` is described as a Japan variant.
- DDFI-3 selectors `BUEOD`, `BUEWD`, `BUEYD`, `BUEZD`, `BUE1D`, `BUE2D`, and
  `BUE3D`, broadly covering 2008+ XB/1125 labels.
- Factory-race selectors `B2RIB`, `B3R1D`, `B3R2D`, and `B3R3D`, with EBR/race
  labels in the catalog.

XBTune explicitly warns that ECMs can be swapped between bikes and treats its
model table as a UI hint. The 2008+ IDs overlap XB and 1125 descriptions, and
no one-to-one model/year mapping was established for every selector. The EBR
race identifiers are therefore retained as related selector labels, not proof
that the EBR 1190 platform uses this DDFI family. A separate public
`EBR-1190-Engine-Simulation` repository was not promoted to Buell DDFI evidence;
an engine simulator label does not establish ECU identity or calibration
compatibility.

### Framing and request categories

The upstream EcmDroid and the ports describe a binary frame with SOH/EOH/SOT,
source and destination addresses, length, payload, EOT, and an XOR checksum over
sender through EOT. The public request categories are distinct:

| Category            | Source-reported operation                                                                                                              | Evidence boundary                                                                                              |
| ------------------- | -------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------- |
| Identity            | `0x56` version request; returned ASCII version such as a BUE* prefix plus full version text                                            | Version text selects a local definition; it is not authenticated hardware, software, or calibration provenance |
| Runtime diagnostics | `0x43` runtime frame; the DDFI-1 logger records a 99-byte response and XBTune/EcmDroid decode live channels                            | Diagnostic/live-data evidence, not an EEPROM image or calibration map                                          |
| EEPROM read         | `0x52` GET, up to 16 bytes on ordinary pages; page zero is read one byte at a time                                                     | Source-defined EEPROM acquisition shape; not full firmware and not proof of atomic/fresh acquisition           |
| EEPROM write        | `0x57` SET in page chunks; page zero is restricted to selected variables in the reviewed implementations                               | Calibration/configuration mutation surface; no OEM authorization or integrity algorithm established            |
| DTC/active tests    | Stored/current DTC decoding and `0x57` control-page function codes, including clear-code and actuator/test functions                   | Mutating diagnostic/actuator category; no operation was transmitted by this review                             |
| Security            | Catalog fields include security-related labels, but the reviewed transport has no demonstrated seed/key or signed-calibration exchange | No security authorization evidence promoted                                                                    |

Stock/P&A and factory-race addressing are separate: the source documents
`0x42`/9600 baud for stock and `0x55`/19200 baud for factory race. A wrong
choice can look like silence. A case engraving/label or selector prefix does
not independently prove that a particular motorcycle or ECU should use that
address.

## Calibration-image provenance

The strongest public image evidence is source-reported, not independent:

- XBTune's owner-fixture README identifies a 2005 XB9SX and BUEIB. It says one
  1,210-byte image came from XBTune's verified read and the equal image came
  from EcmDroid on the same ECM and day.
- XBTune records the pair as byte-identical with CRC-32 `3b54974e`; the imported
  file hash above proves only the bytes in the public checkout.
- EcmDroid's own test resources include BUEIB and BUE2D EEPROM fixtures, but
  their test-resource status does not establish that they were acquired from
  an identified ECU. XBTune's provenance table calls them ED test resources.
- The public capture-search material describes the BUEIB pair as a useful
  same-bike lead and explicitly says it does not independently prove ECU
  identity, full firmware, calibration safety, or recovery. The source also
  calls the owner calibration private; this report does not reproduce it.

The image extent is EEPROM-shaped and selector-specific. It is not evidence of
complete processor firmware, flash-bank coverage, bootloader state, or a
universal file format for every DDFI/DDFI-2/DDFI-3/EBR selector.

## Map and definition evidence

The source-derived map work is unusually detailed, but remains an offline
consistency result:

- XBTune ships 13 research XDFs covering four primary fuel/spark maps and axes
  across the listed selectors. The GuzziOnBoard audit compares 52 primary maps
  and 156 declarations against installer XML: offsets, dimensions, storage
  extents, widths, equations, and row strides agree for the examined records.
- The corresponding EcmDroid database cross-check covers 19 selectors and 228
  map/axis rows. It finds no normal/extended geometry differences. B3R3D/BUE3D
  retains an `elements=1` versus rows-times-columns conflict; the audit records
  it rather than silently repairing it.
- Padded rows are preserved as storage, not turned into extra editable cells.
  BUEIB/BUECB and related declarations are source-level shapes; axes, units,
  limits, interpolation semantics, and exact full-version applicability remain
  unvalidated against independent ECU images.
- XBTune's own source warns that the five-character ID prefix and equal image
  length cannot authenticate an ECU or definition. 1125 overlap is explicitly
  out of scope rather than guessed away.

This clears a bounded **definition-consistency** sub-gate for selected public
inputs. It does not clear an exact target/map applicability gate for arbitrary
Buell or EBR hardware.

## Integrity, checksum, and security behavior

The inspected sources establish several different integrity facts that must not
be conflated:

1. The serial frame XOR detects some frame errors. It is transport integrity,
   not a calibration checksum.
2. XBTune's `.xbt` CRC-32 protects its local file container. It is not shown to
   be stored or checked by the ECM.
3. EcmDroid database labels include checksum/error fields such as `CHKSM`,
   EEPROM-checksum failure text, and flash-memory-checksum diagnostic wording.
   These labels do not specify coverage, polynomial, seed, ranges, ordering,
   signature keys, or a repair operation.
4. The reviewed XBTune/EcmDroid sources contain no controller-specific
   calibration checksum/signature implementation or accepted-image fixtures.
   No seed/key exchange or signed calibration admission sequence was established.

The checksum/signature gate is therefore **unknown/blocked**. A matching frame
XOR, file CRC, or source image hash must not be used to authorize a calibration
export or write.

## Authorized transfer and readback

There is real host-side EEPROM transfer code in the public sources, but its
scope is narrower than a validated calibration programmer:

- EcmDroid implements version, page GET, page SET, ACK, page geometry, runtime
  reads, DTC handling, and active tests. The iOS port repeats the same surface
  and adds automatic backups and ID/size checks before staged restore.
- XBTune adds a fresh verified read, backup, link-health and engine-stopped
  checks, changed-chunk planning, version-prefix checks, selected-variable
  restrictions, post-write page readback, and error reporting. Its source says
  only BUEIB has been written on real hardware; all other selector/race paths
  remain simulator-only or untested.
- These are source-implemented protections and source-reported use, not an OEM
  authorization contract. The write permit is a host safety control, not proof
  of ECU security authorization. The readback is a host observation and does
  not establish an internal controller checksum, persistent-state authenticity,
  or full-image equivalence.
- The write surface is EEPROM/configuration-sized. No full firmware download,
  flash erase/program sequence, signed image admission, or bootloader recovery
  path was found.
- The separate EcmSpy installer inventory contains proprietary `FetchEeprom`,
  `BurnEeprom`, `BurnDiffs`, and related methods, but its vendor payload is not
  redistributed. Existing static review records a possible verification-to-
  success reporting defect in `BurnDiffs`; it was not executed or patched.

Disposition: **source-level EEPROM transfer/readback evidence, with one
source-reported BUEIB hardware target; authorized calibration programming not
established**.

## Power-loss and recovery

No source supplies a target-specific power-loss recovery contract. Backups,
archives, resumed reads, temporary-file publication, or a saved original do not
prove that an interrupted EEPROM SET is atomic or reversible.

The reviewed XBTune path writes changed chunks and then reads back touched pages;
an interruption can occur between SETs or before readback. Its local simulation
and the GuzziOnBoard offline tests intentionally preserve uncertain/partial
outcomes and do not claim controller recovery. EcmDroid's automatic backup is a
host-side file, not an ECU rollback mechanism. No controlled power interruption,
ECM recovery, sacrificial-unit procedure, or independent post-failure capture
was found.

The recovery gate is **unknown/blocked**.

## Six-gate matrix

| Gate                                     | Observed public evidence                                                                                                           | Status                      | What is still missing                                                                                                       |
| ---------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- | --------------------------- | --------------------------------------------------------------------------------------------------------------------------- |
| Exact target identity                    | Source-described 2005 XB9SX/BUEIB owner target; 19 selectors and broad model hints; swapped-ECM and 1125 overlap warnings          | **Partial**                 | Independent ECU label/HW/SW/calibration tuple and one-to-one fitment for each supported selector                            |
| Calibration-image provenance             | Two equal 1,210-byte owner-labeled BUEIB images, one XBTune read and one EcmDroid save from the same ECM/day; public test fixtures | **Partial**                 | Independent attributable reads, complete acquisition logs, and proof of image extent/firmware coverage                      |
| Map/definition evidence                  | 13 research XDFs, 19 selector database cross-check, 52 maps/156 declarations, explicit conflict and padding handling               | **Partial/strong offline**  | Full-version physical applicability, axis/scale/limit validation, and independent map semantics                             |
| Checksum/signature behavior              | Frame XOR and local file CRC-32; diagnostic labels for checksum failures                                                           | **Unknown/blocked**         | Controller-specific coverage/algorithm/signature and positive/negative accepted-image fixtures                              |
| Authorized calibration transfer/readback | GET/SET EEPROM source code; XBTune differential writes/readback and one source-reported BUEIB hardware target                      | **Partial, not authorized** | Target-specific authorization, independent session capture, persistent-state verification, and complete error semantics     |
| Power-loss/recovery                      | Host backups, uncertain-outcome accounting, and software-only simulations                                                          | **Unknown/blocked**         | Controlled interruption behavior, recovery procedure, sacrificial hardware evidence, and independent readback after failure |

## Capability disposition

| Capability                           | Current status                                                                                                                                     |
| ------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------------- |
| Identity and DTC/runtime diagnostics | **Documentable at source level**, with model/selector caveats                                                                                      |
| Passive/log decoding                 | **Bounded source evidence** for serial runtime logs; no passive bus capture or universal decoder promoted                                          |
| EEPROM image inspection              | **Allowed offline for selected, source-derived layouts**, with provenance and extent warnings                                                      |
| Map display/byte-role comparison     | **Synthetic/offline research only**; no safe tune or physical applicability claim                                                                  |
| EEPROM read/backup                   | **Not enabled by this audit**; source implementations exist, but independent authorized acquisition and complete-image proof are missing           |
| EEPROM write/readback                | **Not enabled by this audit**; source-level implementation and one source-reported BUEIB hardware target do not clear authorization/recovery gates |
| Full firmware flash/recovery         | **Unsupported; no evidence found**                                                                                                                 |

## Stopping rule and next evidence

This Buell pass stops at the same evidence boundary rather than promoting the
stronger public material into a universal brand capability. The next transition
would require, for one lawfully owned exact target:

1. private-preserved ECU label, model/year, full version, calibration ID, and
   hardware/software tuple;
2. independently attributable complete reads with acquisition logs and stable
   hashes;
3. a matching definition validated against multiple images and controlled
   known changes;
4. controller-specific checksum/signature/admission fixtures;
5. an authorized bench read/write/readback capture with interruption semantics;
6. a recovery procedure demonstrated on sacrificial hardware.

No such new target evidence was created in this review. Buell/EBR therefore
remains **research-only and not calibration-programming support**.
