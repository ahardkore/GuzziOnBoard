# Tuning research gaps by motorcycle and ECU family

Inventory updated: 2026-12-14. This is a source-tree research inventory, not a
claim of compatibility or an exhaustive inventory of motorcycles ever made.
It covers every one of the 62 catalog profiles, including generic and
ECU-only profiles, plus the bundled XDF families and separate research tools.
A model/year mapping is a lead, not ECU identification. Check the exact entry
in `guzzionboard/catalog/vehicles.json` and the profile JSON before drawing any
fitment conclusion; unmapped profiles must not be inferred to fit a vehicle.
See [catalog schema](CATALOG_SCHEMA.md), [XDF library](XDF_LIBRARY.md),
[programming](PROGRAMMING.md) and [physical validation](PHYSICAL_VALIDATION.md).


## Gaps closed since the original inventory

These are implementation changes, not new physical-validation claims:

| Area | Closed / available now | Still open |
| --- | --- | --- |
| 5AM authorization | Reviewed 5am_util flash path can be explicitly session-authorized without a local bench prerequisite; grants are ECU/region/contract-bound and revocable | Default readback omits four blocks; complete verification, reconnect/persistence and recovery remain unproven |
| 5AM protocol correctness | Source-matched session/timing/download/chunk defaults; KWP header-inclusive checksum and bounded builders | No claim of exact equivalence to every GuzziDiag binary or other Marelli family |
| Write outcome integrity | Incomplete readback reports verification failure; engine-running/unknown state refuses programming, including stale-token reuse | 5AM now makes an additional fresh exact-zero RPM query before programming; continuous monitoring and other generic-family refresh policies remain absent |
| 5AM final engine preflight | Fresh captured RPM diagnostic under the session lock before the programming transition; nonzero/malformed/missing reply refuses before erase, clears stale stop evidence and invalidates confirmations | Point-in-time only; no engine-start interlock or continuous programming-session RPM monitor |
| 5AM final identity preflight | Fresh `1A 80` stable fields compared before RPM/power and programming; changed/malformed/failed identity revokes stale identity, backup and writer authorization | Identical labels cannot distinguish two physical ECUs; operator must establish backup ownership |
| 5AM final power preflight | Fresh captured battery-voltage channel checked against the configured minimum after RPM and before the programming transition; failed/malformed/low readings refuse before erase and invalidate confirmations | No continuous power monitoring, new upper-voltage policy, charger guarantee or recovery behavior |
| 5AM verification/recovery evidence | Research-only/experimental reads cannot certify writes or be laundered through backup attestation; retained readback files and crash-safe checkpoints distinguish command completion, unavailable readback and incomplete acquisition | Complete address-associated acquisition, post-write link restart and a documented interrupted-write recovery sequence remain source-evidence blockers; see [completion ledger](5AM_COMPLETION.md) |
| Readiness inventory | API/workflow summary separates source-authorizable profiles from default-open flash gates; contract drift fails closed | Inventory eligibility is not connected-session permission |
| Buell map/axis SET | Existing bounded source-derived writer reports explicit authorization provenance, exact version/mode and independent hardware-test status | Full firmware/page-zero writes, recovery and GOB physical validation not supplied |
| Harley aftermarket PowerTRONIC V4 | Local `.cdat` editing/export for the documented corpus; vendor R-Tune V4 remains the burning path | No serial/CAN/OEM write support or universal Harley fitment implied |
| MIU G4 / 11MP transport research | Active catalog selector corrected to CAN 11-bit 500 kbit/s (ELM selector 6) | Geometry, applicable complete sessions and physical memory implementation remain absent |

See [source-backed tuning](SOURCE_BACKED_TUNING.md) and the
[dated audit and follow-up](audits/2026-12-14-tuning-code-research-audit.md).
Historical research receipts describe evidence at their original date; they do
not supersede the current runtime registry or claim more ECU coverage.

## Evidence needed for a tuning workflow

Every row inherits these open requirements, even when the profile can read
or an XDF exists. These are research priorities, **not permission to write**:

1. Establish exact manufacturer, model, year/market, ECU part number, hardware,
   software and calibration identity from attributable primary evidence; resolve
   conflicting fitments. A shared size, ID or model name is insufficient.
2. Establish full memory geometry and an independently repeatable, complete
   original/backup, distinguishing a snapshot, a partial page or unserved region
   from full firmware. Verify error handling and no stale/delayed responses.
3. Match each definition to that exact image: base address, byte order, axes,
   scaling, table semantics and limits. Characterize unsupported XDF features
   ([TunerPro gaps](TUNERPRO_GAPS.md)); inspect all changes. Research-only XDFs
   do not become authorized builds merely because they render.
4. Independently establish calibration checksum **and**, where applicable,
   signatures/authentication, bootloader admission and image boundaries. A
   checksum match or a local research copy does not prove fitment or flash safety.
5. For physical programming, match the exact documented write/session sequence
   and its voltage and engine-state requirements. A reviewed third-party path can
   authorize the matching operation **without a local GuzziOnBoard bench test**.
   Report recovery, power-loss behavior and complete readback as separate gaps;
   source authority does not imply those have been demonstrated. Offline tests
   do not become physical test results.
6. Validate proposed calibration changes against measured wideband/dyno data,
   mechanical limits, drivability and applicable law with qualified supervision.
   No supplied map or algorithm constitutes a safe tune recommendation.

Standard physical flashing is gated, but separately confirmed experimental
Tools can write Buell DDFI EEPROM, a narrowly scoped Harley Delphi tune, and
rusEFI working settings/burn. These are distinct operations, **not validated
firmware flashing**; see the special cases below. Never infer that a capability
flag below authorizes a write. No new capability is enabled by this document.

## Catalog profile inventory

The motorcycle makes are exact names from vehicle mappings, not a compatibility
claim; “ECU-only” means no vehicle mapping in this catalog. “Read” is the raw
`memory.read_supported` flag only, not proof of a full or verified backup.
The final column records a profile-specific gap or qualification from the catalog;
all six shared requirements above still apply. Search the profile ID in
`guzzionboard/catalog/ecus/` for detailed sources, scopes and current gates.

| Profile ID | ECU/profile | Catalog motorcycle makes | Memory read flag | Profile-specific remaining gap / scope |
| --- | --- | --- | --- | --- |
| `11mp` | Marelli 11MP | Moto Guzzi | no / unspecified | Source-tool transport details are recovered but not physically validated; memory geometry and a write path are not established. |
| `15m` | IAW 15M | Ducati, Moto Guzzi | no / unspecified | Source-tool analysis recovered the 15x handshake, request builders and decoded-buffer checksum. Per-variant applicability, physical geometry and full error/programming behavior remain open; physical memory access is not implemented. |
| `15p` | Magneti Marelli IAW 15P | Aprilia, Gilera, Malaguti, Moto Morini, Piaggio | no / unspecified | Source-tool analysis recovered the 15x handshake, request builders and decoded-buffer checksum. Per-variant applicability, physical geometry and full error/programming behavior remain open; physical memory access is not implemented. |
| `15rc` | IAW 15RC | Moto Guzzi | no / unspecified | Source-tool analysis recovered the 15x handshake, request builders and decoded-buffer checksum. Per-variant applicability, physical geometry and full error/programming behavior remain open; physical memory access is not implemented. |
| `16m` | IAW 16M | Aprilia, Ducati, Moto Guzzi | no / unspecified | No validated in-circuit memory-access sequence is available for the Moto Guzzi 16M. Maps normally live in a socketed EPROM; use an EPROM programmer and preserve the original chip. |
| `59m` | Magneti Marelli IAW 59M | Ducati | no / unspecified | Source-tool analysis recovered the model-selected 5x key path, logical read/download windows and transfer builders. |
| `5am` | IAW 5AM | Aprilia, Ducati, Gilera, Moto Guzzi, Moto Morini | yes | Implemented: source-backed session authorization for the pinned 5am_util flash contract, independent of local bench status. Still open: complete physical readback, reconnect/persistence and recovery/power-loss behavior. Engine stopped only. |
| `7sm` | IAW 7SM | Aprilia, Moto Guzzi | no / unspecified | Source-tool analysis recovered two key variants, logical read/download windows and substantial transfer/status behavior. The complete session and firmware-to-selector mapping remain open; physical memory access is not implemented. |
| `bikestudio_reference_only` | BikeStudio vehicle/ECU part reference (not an ECU family) | Honda, Yamaha | no / unspecified | No ECU memory protocol or programming implementation comes from part fitment data. |
| `bmw_can_research` | BMW Motorrad CAN research (broadcast frames only) | BMW Motorrad | no / unspecified | No BMW memory-access sequence, geometry or security definition was recovered; this build refuses the operation. |
| `delphi_mt05_kline_research` | Delphi MT05/MT05.2 K-Line KWP2000 (research) | ECU-only / no catalog mapping | no / unspecified | No memory access; seed/key fact cited only, not implemented. |
| `generic_kwp2000_kline` | Generic KWP2000 / ISO 14230 K-Line (opt-in) | ECU-only / no catalog mapping | no / unspecified | The generic KWP2000 profile exposes no memory read and no write path; readMemoryByAddress (0x23) is not in the read-only allowlist. |
| `generic_obd_can_11bit` | Generic OBD-II 11-bit CAN (opt-in) | Royal Enfield | no / unspecified | Standard OBD live PIDs and DTCs do not provide ECU memory or flashing. |
| `generic_obd_iso9141_kline` | Generic OBD-II ISO 9141-2 K-Line (opt-in) | ECU-only / no catalog mapping | no / unspecified | Standard OBD live PIDs and DTCs do not provide ECU memory or flashing. |
| `generic_uds_can_11bit` | Generic UDS / ISO 14229 11-bit CAN (opt-in) | ECU-only / no catalog mapping | no / unspecified | The generic UDS profile exposes no memory read and no write path; ReadMemoryByAddress (0x23) and the transfer services are not in the read-only allowlist. |
| `harley_delphi_can_uds` | Harley Delphi CAN identity (research) | Harley-Davidson | no / unspecified | Source memory access needs a vehicle-specific opaque download payload and identity/fitment are unresolved. |
| `harley_j1850_harleydroid` | Harley-Davidson J1850 VPW (HarleyDroid) | Harley-Davidson | no / unspecified | HarleyDroid diagnostic queries do not implement ECU calibration reading or programming. |
| `honda_cb500_mgz_a03` | CB500-MGZ-A03 | Honda | no / unspecified | Offline image editing does not implement ECU programming. |
| `honda_cb500_mjw` | CB500-MJW | Honda | no / unspecified | Offline image editing does not implement ECU programming. |
| `honda_cb500f_dashble` | Honda CB500F DashBle table 11 (year unspecified) | ECU-only / no catalog mapping | yes | No ECU flash writing is implemented for this profile. |
| `honda_cbr1000rr_2012_us` | CBR1000RR-2012-US | Honda | no / unspecified | Offline image editing does not implement ECU programming. |
| `honda_cbr1000rr_mel` | CBR1000RR-MEL | Honda | no / unspecified | Offline image editing does not implement ECU programming. |
| `honda_cbr600rr_2005` | 2005 Honda CBR600RR (source-reported) | Honda | no / unspecified | Honda ECU memory, image validation and programming are not implemented. |
| `honda_crf110f_kyk` | CRF110F-KYK-D12 | Honda | no / unspecified | Offline image editing does not implement ECU programming. |
| `honda_ctx700_minidash` | Honda CTX700 K-Line (source-reported) | ECU-only / no catalog mapping | no / unspecified | Source covers live diagnostic tables, not flash memory or programming. |
| `honda_msx125_k26_911` | MSX125-K26-911 | Honda | no / unspecified | Offline image editing does not implement ECU programming. |
| `honda_msx125_k26_sf` | MSX125-K26-B13 / MSX125-K26-C31 | Honda | no / unspecified | Offline image editing does not implement ECU programming. |
| `honda_pgmfi_flash_research` | Honda PGM-FI source-ID flash research | ECU-only / no catalog mapping | yes | No ECU flash writing is implemented for this profile. |
| `honda_pgmfi_research` | Honda Keihin PGM-FI K-Line (research) | Honda | no / unspecified | No ECU memory read or write in this profile. |
| `honda_z125m_k0f` | Z125M-K0F-A01 | Honda | no / unspecified | Offline image editing does not implement ECU programming. |
| `kawasaki_er6n_2006` | 2006 Kawasaki ER-6n KDS (source-reported) | Kawasaki | no / unspecified | Research-only profile; programming and checksum verification are not implemented. |
| `kawasaki_kds3_can_research` | Kawasaki KDS3-era CAN broadcast (research) | ECU-only / no catalog mapping | no / unspecified | Broadcast only; no ECU memory access. |
| `kawasaki_kds_generic_research` | Kawasaki KDS K-Line (ECU-only research) | ECU-only / no catalog mapping | no / unspecified | No source-specific ECU memory access, checksums or programming implemented. |
| `kawasaki_kds_research` | Kawasaki KDS K-Line (research) | Kawasaki | no / unspecified | No source-specific ECU memory access, checksums or programming implemented. |
| `kawasaki_ninja650_2023_2026` | Kawasaki Ninja 650 / EX650 research (2023–2026) | Kawasaki | no / unspecified | No applicable memory protocol, validated definition, checksum or recovery path is integrated. |
| `kawasaki_ninja7_hybrid` | Kawasaki Ninja 7 Hybrid KWP-on-CAN (source-reported) | Kawasaki | no / unspecified | No source-established ECU programming, checksum, recovery or security access. |
| `buell_ddfi_eeprom` | Buell DDFI EEPROM (BUEIB / DDFI-2 research) | Buell | no / unspecified | No transport and no programming by this profile. The EEPROM is editable offline and carries no in-image checksum, so an edit needs nothing recomputed. |
| `kawasaki_versys650_2012` | Kawasaki Versys 650 2012 (source-reported KDS) | Kawasaki | no / unspecified | No source-specific ECU memory access, checksums or programming implemented. |
| `kawasaki_z650_2023_2026` | Kawasaki Z650 research (2023–2026) | Kawasaki | no / unspecified | No applicable memory protocol, validated definition, checksum or recovery path is integrated. |
| `kawasaki_zx6r_636_2024_2026` | Kawasaki Ninja ZX-6R (636) research (2024–2026) | Kawasaki | no / unspecified | No applicable memory protocol, validated definition, checksum or recovery path is integrated. |
| `kmsk16_kline_research` | Keihin KMSK16 K-Line (research) | ECU-only / no catalog mapping | no / unspecified | Programming sequence not documented; security access is a supplier-specific secret not shipped. |
| `ktm_690_can_research` | KTM 690 LC4 CAN broadcast (research) | ECU-only / no catalog mapping | no / unspecified | Broadcast only; no ECU memory access. |
| `mana_tcu` | Aprilia Mana CVT TCU | ECU-only / no catalog mapping | no / unspecified | ManaTCU V1.03 accesses this controller after a four-byte SecurityAccess exchange, but neither its key algorithm nor memory-transfer sequence is public in source form. |
| `mbc1` | Magneti Marelli MBC1 | BMW Motorrad, GasGas, Husqvarna | no / unspecified | Source-tool analysis recovered a reader security path and request builders; an applicable writer and complete programming workflow were not established. Physical memory access is not implemented. |
| `miu1` | Magneti Marelli MIU1 | Aprilia, Gilera, Piaggio, Vespa | no / unspecified | Source-tool analysis recovered candidate key paths, logical download builders and a host transfer loop. **2026-12-09:** `IAWMIUWriter V0.01` also yielded the calibration checksum (`0x20000`–`0x4FFFD` byte sum, report-only), so a MIU1 edit can now be checked the way the official writer checks it. Physical geometry and applicability remain unresolved. |
| `miug3` | Marelli MIU G3 | Aprilia, Malaguti, Moto Guzzi, Piaggio, Scomadi, Vespa | no / unspecified | Source-tool analysis verified distinct writer and reader key paths, logical memory windows and the writer session graph. |
| `miug4` | Marelli MIU G4 | Moto Guzzi | no / unspecified | Source-tool transport details are recovered but not physically validated; memory geometry and a write path are not established. |
| `p7` | Magneti Marelli P7 | Moto Guzzi | no / unspecified | IAW P7 maps reside on a socketed UV/flash EPROM; use an external EPROM programmer and preserve the original chip. |
| `p8` | Magneti Marelli P8 | Ducati, Moto Guzzi | no / unspecified | No validated in-circuit memory-access sequence is available for the Moto Guzzi P8. Maps normally live in a socketed EPROM; use an EPROM programmer and preserve the original chip. |
| `suzuki_dl650_2017_research` | Suzuki V-Strom DL650XAL7 2017 (SDS research) | Suzuki | no / unspecified | No memory or programming operations. |
| `suzuki_gsxr1000_2004` | Suzuki GSX-R1000 2004 (source-reported SDS) | Suzuki | no / unspecified | No memory or programming operations. |
| `suzuki_hayabusa_gen2_research` | Suzuki Denso SuperH (GSX1300R 2008-2020 research pair) | Suzuki | no / unspecified | No transport and no programming: the two in-repo images were compared offline, and the edit between them is outside every declared calibration table. |
| `suzuki_gsxr600_2011` | Suzuki GSX-R600 2011 (source-reported SDS) | Suzuki | no / unspecified | No source-specific ECU memory access, checksums or programming implemented. |
| `suzuki_sds_generic_research` | Suzuki SDS K-Line (ECU-only research) | Suzuki | no / unspecified | No memory or programming operations. |
| `suzuki_sds_gsxr_research` | Suzuki GSX-R / Hayabusa SDS (research) | Suzuki | no / unspecified | No memory or programming operations. |
| `suzuki_sv650_2003` | Suzuki SV650 2003–2005 (source-reported SDS) | Suzuki | no / unspecified | No memory or programming operations. |
| `suzuki_sv650ak7_2007` | 2007 Suzuki SV650AK7 SDS (source-reported) | Suzuki | no / unspecified | Research-only profile; programming and checksum verification are not implemented. |
| `triumph_bonneville_865_2009` | 2009 Triumph Bonneville 865 EFI (source-reported) | Triumph | no / unspecified | Research-only profile; programming and checksum verification are not implemented. |
| `triumph_can_research` | Triumph CAN broadcast (research) | ECU-only / no catalog mapping | no / unspecified | Broadcast only; no ECU memory access. |
| `triumph_daytona_675_2012` | 2012 Triumph Daytona 675 Keihin (source-reported) | Triumph | no / unspecified | Research-only profile; programming and checksum verification are not implemented. |
| `yamaha_kline_research` | Yamaha K-Line research (MT / YZF / XSR / Tracer) | Yamaha | no / unspecified | Offline checksum research on listed MT images does not establish a memory-access sequence, complete backup geometry or any programming authorization; this build refuses the operation. |
| `zero_sr_battery_can_research` | Zero SR/SR-F battery & ESC CAN (research) | ECU-only / no catalog mapping | no / unspecified | Broadcast only; no ECU memory access. |

## Bundled definition inventory (additional fitment leads)

The following is a count of XDF **catalog labels**, not verified image coverage.
Some labels do not map one-to-one to ECU profiles, and a definition can list
additional makes in its `used_by` entries. Consult each `catalog.json` entry
and its provenance rather than joining on a similar-looking name. All 13 Buell and 12 of 21 Honda definitions are marked research-only. The twelve
Honda research definitions are the ones behind `honda_pgmfi_research`; they now
build as well as preview, because the family's own checksum rule was established
on public factory images (below) rather than inferred from a definition that
declares nothing.

**Coverage is not the same as editability.** The readiness report now states both
numbers: of the catalogued models under a make, how many are *routed to an
editable family* and how many are *named by a definition*. Across the twelve
editable makes that is **277 routed, 54 named**. The Guzzi 5AM profile is the
clearest case - 50 models are routed to it, and its three bundled definitions
name none of them by model.

A fourth, weaker tier is reported separately: **4 models are covered by
applicability only**. A definition's `<description>` sometimes states what the
file *fits* - the 5AM that reads "For 5am Ducati monster S2r, with one Lambda",
or the Morini file's "Moto Morini Corsaro 1200". Those tables will open against
such a bike, but the file is a family layout, not that calibration, so they are
counted apart from the 53 and never added to them. Reading descriptions is also
where a rule had to be *rejected*: allowing a statement to omit a displacement -
the archive writes "Norge GT 8V" for the catalog's "Norge 1200 GT 8V" - credited
`Monster 1000 S` to a Monster S4 file and `ST4 S` to an ST3 S one, so an
applicability statement now has to name the model exactly.

Two rules make the "named" count honest rather than generous. Matching is
whole-atom, so `CB500X` is never credited to a file written for `CB500F`; and it
runs *coverage-first* - every atom of the model's name must appear inside one
definition's label - because the archive names a series where the catalog lists
trims (a definition labelled `V7 III` covers `V7 III Stone`). Where the archive
spells a model differently (`MTS1000` for `Multistrada 1000 DS`, `S2-800R` for
`Monster S2R 800`, `SC1000` for the SportClassic range) the mapping is an
explicit `MODEL_ALIASES` entry naming the bundled file that exercises it, and a
test fails if any alias matches nothing. A make-less query scans every make
catalogued on a shared family, so the Ducati rows on the 15M are visible from
the Guzzi side. Those bikes can be opened only once a definition
exists for their calibration, which is a different gap from a missing checksum
and is reported as such. Nine narrowly scoped Honda checksum builders remain available
for exact source-image/XDF combinations, without permitting physical flashing. Definitions do not supply originals, validate
checksums, or authorize writes. Exact identity, semantic verification and the shared requirements remain
open for each named definition family.

| XDF catalog brand | ECU / definition family | Definitions |
| --- | --- | ---: |
| aprilia | 15P | 1 |
| aprilia | 5AM | 3 |
| aprilia | 7SM | 10 |
| aprilia | MIUG3 | 4 |
| bmw | MBC1 | 1 |
| buell | B3R1D | 1 |
| buell | B3R2D | 1 |
| buell | B3R3D | 1 |
| buell | BUECB | 1 |
| buell | BUEGB | 1 |
| buell | BUEGC | 1 |
| buell | BUEIA | 2 |
| buell | BUEIB | 1 |
| buell | BUEJA | 1 |
| buell | BUEOD | 1 |
| buell | BUEWD | 1 |
| buell | BUEYD | 1 |
| buell | BUEZD | 1 |
| ducati | 15M | 3 |
| ducati | 16M | 1 |
| ducati | 59M | 5 |
| ducati | 5AM | 21 |
| gasgas | 15P | 3 |
| gilera | 15P | 1 |
| gilera | 5AM | 1 |
| honda | CB500-MGZ-A03 | 1 |
| honda | CB500-MJW | 1 |
| honda | CBR1000RR-2012-US | 1 |
| honda | CBR1000RR-MEL | 1 |
| honda | CRF110F-KYK-D12 | 1 |
| honda | HONDA-RESEARCH | 9 |
| honda | Honda Keihin VFR MGE-701 | 1 |
| honda | Honda Keihin VFR MGE-773 | 1 |
| honda | Honda Keihin VFR MGE-D41 | 1 |
| honda | MSX125-K26-911 | 1 |
| honda | MSX125-K26-B13 | 1 |
| honda | MSX125-K26-C31 | 1 |
| honda | Z125M-K0F-A01 | 1 |
| husqvarna | MBC1 | 1 |
| malaguti | MIUG3 | 1 |
| morini | 5AM | 4 |
| moto_guzzi | 15M | 4 |
| moto_guzzi | 15RC | 3 |
| moto_guzzi | 16M | 3 |
| moto_guzzi | 5AM | 3 |
| moto_guzzi | 7SM | 4 |
| moto_guzzi | MIUG3 | 5 |
| moto_guzzi | P7 | 1 |
| moto_guzzi | P8 | 1 |
| piaggio | 15P | 2 |
| piaggio | MIU1 | 1 |
| piaggio | MIUG3 | 7 |
| scomadi | MIUG3 | 1 |

## Separate research paths not represented by catalog family IDs

- **Buell / DDFI**: 13 research definitions cover source-derived layouts for
  19 ECM ID prefixes. Full firmware, independent fitment, checksum/signatures,
  hardware validation and recovery remain open. The experimental EEPROM SET
  path is limited to fuel/spark maps and axes; it prechecks affected chunks,
  not a second full image. See [Buell research](BUELL_DDFI_RESEARCH.md).
- **Harley-Davidson / Delphi CAN**: one source-scoped calibration/tune read and
  16 KiB tune-write attempt exist separately from generic profile flags. Original
  is not fully re-read immediately before write; authentication may itself alter
  ECU state, and checksum, recovery, universal fitment and hardware validation
  remain open. J1850 diagnostics do not imply tuning. See [Harley tuning](HARLEY_TUNING.md).
- **rusEFI aftermarket** (any motorcycle with the actual matching controller,
  not factory Harley Delphi): page read, externally edited same-size copy and
  confirmed RAM write/burn are source-scoped. INI table decoding, RPM check,
  persistent-flash proof, complete backup, recovery and hardware validation
  remain open. See [rusEFI research](RUSEFI_AND_POWERVISION_RESEARCH.md).
- **Honda Keihin**: nine narrow checksum builders (A01, MGZ-A03, MEL, MJW,
  KYK-D12, K26-911/B13/C31, K0F-A01) require exact source-image/XDF pairs; MGZ
  byte order is inferred. Research reads and VFR candidates do not prove
  identity, full backup or safe flashing. See
  [Honda VFR research](HONDA_VFR_RESEARCH.md) and [XDF library](XDF_LIBRARY.md).
- **Yamaha MT / Bajaj RS200 / CFMoto Bosch**: offline source-scoped checksum
  research does not identify a live ECU or prove a tuned image safe. The Yamaha
  MT checksum evidence does not cover the recovered Aerox definition. Reproduce
  against independently sourced authorized images and exact variants before
  making any broader claim. See [offline toolkit](OFFLINE_TOOLKIT.md) and
  [checksum evidence](CHECKSUM_AND_DECODER_EVIDENCE.md).
- **BRT Juken, Dynojet/Power Vision and other proprietary controllers**:
  offline format or layout research is not an integrated stock-ECU tuning
  workflow. Exact firmware/format, map meaning, checksum, access, write and
  recovery evidence remain open. See [tool expansion](TOOL_EXPANSION_RESEARCH.md)
  and [rusEFI / Power Vision](RUSEFI_AND_POWERVISION_RESEARCH.md).
- **BMW, Ducati, Energica, Indian, Kawasaki, KTM, Suzuki, Triumph, Yamaha and
  Zero passive capture decoders**: observed broadcasts or diagnostic values
  are not calibration memory or tuning definitions. Source scope, exact
  variants and physical validation remain open; consult [brand tools](BRAND_TOOLS.md)
  and [external research](EXTERNAL_MOTORCYCLE_RESEARCH.md). Other motorcycles,
  including those absent from the catalog, remain unknown rather than supported.

## Offline closure status for the four researched families

2026-12-08. The offline gaps that were still open — not the physical ones — are
closed for Buell, Honda/A01 and Marelli; what remains for them is bench and
bench-only work, which this project does not claim.

The three families carry an explicit **synthetic-offline approval** with its
disclaimer: see [synthetic approval](TUNING_SYNTHETIC_APPROVAL.md). It covers
offline paths only; ECU write authorization stays refused for every profile it
names.

| Family | Closed offline | Still open, and why it is not offline work |
| --- | --- | --- |
| Buell DDFI | The research archive ([strict gate](TUNING_BUELL_OFFLINE_GATE.md)) now runs on a labelled synthetic payload instead of the proprietary installer: 188/188 tests, one declared deferral for the vendor assemblies. The read archive round-trip is in the application: `guzzionboard/buell_archive.py` plus two offline API actions. | Physical applicability of a version label, complete-read authentication, recovery after interruption and calibration integrity need an authorized ECU/bench. |
| Honda / A01 | Zero-precision declarations stay distinct from omitted ones in the application parser and browser bundle ([precision fix](TUNING_HONDA_PRECISION_FIX.md)); Honda offline checksum providers and the 175/175 [Honda gate](TUNING_HONDA_OFFLINE_GATE.md) stay green. | The checked host candidate has no live transport, sequence IDs or bench-confirmed admission; programming and recovery are untested. |
| Marelli | 15x/5x/7SM/MIUG3/MIUG4 checksum models and the [23-scenario simulator](TUNING_MARELLI_OFFLINE_CONTINUATION.md) are integrated; the XDF selector declarations that the 11MP/59M/7SM definitions depend on are now preserved verbatim on the axis model (`Axis.selector_mode`, `XdfFile.selector_provenance()`). | Physical memory access, per-variant geometry and the complete session are not implemented; no bench-confirmed key unlock or recovery path exists. |
| All four | XDF admission, map decoding, checksums and offline import run on pinned evidence with hashes. | Wideband/dyno validation, write authorization and physical recovery remain outside every offline result by construction. |

## Where each brand stands in the tuning workflow

2026-12-09. `GET /api/tune/readiness` (or `scripts/tune_bench.py readiness`) is
now the machine-readable form of this document's first table. It joins the
catalog, the bundled XDFs, the checksum repairers and the map-build gate, then
reports five stages per ECU profile — `definition`, `image`, `edit`, `checksum`,
`flash` — and names the first one that blocks. Read it before claiming any bike
is tunable; it is the single place the join is maintained and it is tested
against the demo snapshot, so a change in either direction shows up as a test.

As of 2026-12-13: **21 makes, 65 make↔profile routes, 16 makes with a
startable session, 14 with offline editing, `flash_open: 0`.** The definition
column below counts only the bundled library (22 distinct profiles). Suzuki
and Yamaha are startable solely on unreviewed recovered definitions. Neither
file establishes checksum coverage for a specific image or make-wide fitment.
The standalone Triumph Keihin reader is not an editable XDF. BMW Motorrad
and Husqvarna ship only MBC1, which lacks a checksum path.

`Vespa` moved
from `definition` to **flash** on 2026-12-09: four MIU G3 files name the Vespa
GTS300 in their own text, so they are now attributed to it as well as to
Piaggio, and Vespa's MIU1 half gains an edit stage from the recovered MIU1
checksum (§3.4 of the GuzziDiag analysis).

**Honda went from 4 routes to 9 on 2026-12-09, and no capability was added to
make that true.** Five profiles - `honda_cb500_mjw`, `honda_crf110f_kyk`,
`honda_msx125_k26_911`, `honda_msx125_k26_sf`, `honda_z125m_k0f` - already
shipped a bundled definition whose declared checksum a hash-scoped provider
already claimed; the tests already asserted each one reaches `edit: offline`
with only `flash` blocking. What was missing was the route: no make pointed at
them, so the catalogued CBR500R/CB500F/CB500X 2017-18, CRF110F, Grom 2013-15,
Grom SF and Monkey 125 could not be opened at all. That is a join bug, not an
evidence gap, and it is the kind that a coverage report cannot see while it
counts families instead of routes. Those are
reported as `edit` blocked rather than as editable, and the bench names the
family so "author a definition" and "this family has no checksum path" stay
distinguishable. The per-make counts below sum higher than 16 because a family is
shared: 5AM alone answers for Guzzi, Aprilia, Ducati, Gilera and Moto Morini.

| Make | Profiles | With a bundled definition | Models | Where the workflow stops |
| --- | ---: | ---: | ---: | --- |
| Aprilia | 4 | 4 | 21 | **flash** — `5am`, `7sm`, `miug3`, `15p` |
| BMW Motorrad | 1 | 1 | 10 | `edit` — `mbc1` |
| Buell | 1 | 1 | 2 | **flash** — `buell_ddfi_eeprom`: the EEPROM has no in-image checksum, so nothing blocks an edit; only the write path is closed |
| Ducati | 4 | 4 | 50 | **flash** — `5am`, `59m`, `15m`<br>`edit` — `16m` |
| GasGas | 1 | 1 | 3 | **flash** — `15p` |
| Gilera | 3 | 2 | 5 | **flash** — `5am`, `15p`<br>`definition` — `miu1` (routed, no bundled definition) |
| Honda | 9 | 9 | 96 | **flash** — all nine scoped Keihin profiles plus `honda_pgmfi_research`, whose 96-model family is certified by the modulo-256 tail rule (8 of those 96 are named by a research definition; the make's other 10 named models come from the scoped `honda_*` profiles) |
| Husqvarna | 1 | 1 | 2 | `edit` — `mbc1` (the bundled MBC1 definition names the Nuda 900, which the catalog did not list until 2026-12-11) |
| Malaguti | 1 | 1 | 2 | **flash** — `miug3` (the bundled XTM 125 definition names a model the catalog did not list until 2026-12-11) |
| Moto Guzzi | 9 | 8 | 76 | **flash** — `5am`, `7sm`, `miug3`, `15rc`, `15m`<br>`edit` — `16m`, `p8`, `p7`<br>`definition` — `11mp` |
| Moto Morini | 1 | 1 | 6 | **flash** — `5am` |
| Piaggio | 3 | 3 | 10 | **flash** — `miug3`, `15p`, `miu1` (the MIU1 byte sum was recovered on 2026-12-09) |
| Scomadi | 1 | 1 | 1 | **flash** — `miug3` (row moved off `miu1` on 2026-12-11: the MIU1 file the old note named is not in the mirror) |
| Harley-Davidson | 2 | 0 | 170 | `definition` — `harley_delphi_can_uds`, `harley_j1850_harleydroid` |
| Kawasaki | 8 | 0 | 46 | `definition` — `kawasaki_versys650_2012`, `kawasaki_er6n_2006`, `kawasaki_kds3_can_research`, `kawasaki_kds_generic_research`, `kawasaki_ninja650_2023_2026`, `kawasaki_ninja7_hybrid`, `kawasaki_z650_2023_2026`, `kawasaki_zx6r_636_2024_2026` |
| KTM | 1 | 0 | 0 | `definition` — `kmsk16_kline_research`. This row did not appear in the readiness report until 2026-12-13: the report built its make list from the catalog, and KTM has no catalogued vehicles, so a mapped profile with a real blocker was invisible while the summary still counted a fixed 20 makes. |
| Royal Enfield | 1 | 0 | 3 | `definition` — `generic_obd_can_11bit` |
| Suzuki | 8 | 0 | 14 | `checksum` — `suzuki_sds_gsxr_research` (GSX-R1000 32990-48L00 only)<br>`definition` — `suzuki_gsxr1000_2004`, `suzuki_sv650_2003`, `suzuki_sv650ak7_2007`, `suzuki_dl650_2017_research`, `suzuki_gsxr600_2011`, `suzuki_sds_generic_research`, `suzuki_hayabusa_gen2_research` |
| Triumph | 3 | 0 | 2 | `definition` — `triumph_bonneville_865_2009`, `triumph_can_research`, `triumph_daytona_675_2012` |
| Vespa | 2 | 1 | 6 | **flash** — `miug3`<br>`edit` — `miu1` |
| Yamaha | 1 | 0 | 21 | **flash** — `yamaha_kline_research` (offline tables for Aerox 155 only) |

No route anywhere passes `flash`: the stage is reported so the gap is named,
and the default catalog gate is `blocked` for every route. The 5AM source-authorizable session path is reported separately; default-blocked does not mean no implemented writer. `tune_bench.py readiness`
prints the same table from the same function, so this document cannot drift
from the code without a test noticing.

Notes that keep the table honest:

- **Buell stopped being an orphan because its evidence improved.** Its 13
  research definitions used to have no catalog vehicle behind them and were
  counted under `orphan_definitions()`. The 2026-12 Buell pass established two
  things the earlier audit could not - the EEPROM page model, and that the
  hardware stores **no in-image calibration checksum** - so the files are joined
  to `buell_ddfi_eeprom` and the orphan list is empty. The mechanism is now
  computed from the join rather than a hardcoded list, and a test pops the
  mapping to prove it still reports a family that loses its profile.
- **A missing checksum is not always a gap in this project.** `absent` (the
  hardware stores none - established over two independent images) and
  `unimplemented` (a field exists, the algorithm does not) are recorded
  separately in `catalog/in_image_checksum.json` and reported as
  `not-applicable` versus `unavailable`. Buell is the one family in the first
  group. Being wrong about that distinction is a safety problem in both
  directions, so `absent` requires two images and a stated boundary.
- **A definition is not a tune.** A definition means an image can be named and
  rendered; the `edit` stage additionally needs a checksum path, which is why
  MBC1, 16M, P8, P7 and MIU1 stop there even though they have definitions.
  Nothing about either stage permits a flash.
- **A checksum is resolved per definition, not per family.** `FAMILY_CHECKSUMS`
  only describes the Marelli algorithms implemented in
  `ecu_image_checksums.py`. The nine Honda Keihin definitions declare their
  checksum by name instead, and nine hash-scoped providers claim those names, so
  the readiness stage reports `available` with `route: provider` and the provider
  id for those profiles. The stage reads the definitions' own declarations first
  and falls back to the family table, so a provider cannot be claimed for a file
  that does not name it - and a declaration no provider claims is still a gap.
- **Checksum repair has three routes, and only one writes.** When a shipped
  provider claims a declared checksum, the ordinary build gate takes that
  provider and the provider fills the slot. When the definition declares nothing
  but the family stores the value in the image, the built file is *verified*, and
  `apply_checksum_repair` (bench `--apply-checksum-repair`,
  `POST /api/tune/finalize`) writes the repaired bytes as a separate recorded
  output. When the value travels in the programming frame there is nothing on
  disk to verify (`report-only`). Selecting a provider for an undeclared
  checksum remains the refused "unscoped plugin write".
- **Authoring a definition is a reviewed act.** `POST /api/tune/definitions/screen`
  lists the regions an image could yield, and `/definitions/build` writes a
  review-pending XDF to `authored-xdfs/` with `status: authored-not-reviewed`
  and per-table provenance. The library and the tune panel read that directory,
  so the file is reachable without a copy step, and every listing carries the
  `authored-not-reviewed` status rather than looking like a bundled definition.
  A file that records the profile it was authored for (`AUTHORED FOR PROFILE:`)
  also turns that profile's `definition` stage from `missing` into
  `authored-only`, which is what makes the report's own advice actionable - the
  stage stays distinct from `available` and the checksum stage still blocks.
  Nothing authored this way is bundled, counted in
  the 128 cataloged definitions, or treated as an endorsement.
- **The 7SM reference image is not a base map.** The bundled example dump is
  byte-identical in shape to a base map but has no ECU ID, so the workflow
  requires `accept_non_base_source` rather than assuming it.

## Keeping this inventory honest

Profile IDs and XDF label counts are pinned by `tests/test_tuning_gap_inventory.py`;
update this document when catalog coverage changes, then review the actual
sources and operation gates rather than mechanically promoting capabilities.
Existing dated research reports are historical snapshots; code and tests determine
what is currently exposed, and neither replaces a physical validation record.
