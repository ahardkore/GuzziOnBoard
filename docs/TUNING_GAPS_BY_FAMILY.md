# Tuning research gaps by motorcycle and ECU family

Inventory updated: 2026-12-17. This is a source-tree research inventory, not a
claim of compatibility or an exhaustive inventory of motorcycles ever made.
It covers every one of the 100 catalog profiles, including generic, offline-only and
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
| `cfmoto_450mt_can_research` | CFMoto 450MT / Ibex 450 CAN (research) | CFMoto | no / unspecified | Passive 500 kbit/s broadcast decoder (`cfmoto_450mt_can`, 14 `450mt.dbc` IDs / 50 signals from one 2026MY test bike) plus read-only UDS addressing and 13 CLU / 29 ABS DTC labels; no transmit, no `0x27` seed-key, no `0x2E` write, no ECU memory access (`hardware_tested=false`). See [CFMOTO.md](CFMOTO.md). |
| `cfmoto_bosch_mse6_offline` | CFMoto-Bosch-MSE6.0 | CFMoto | no / unspecified | Offline Bosch MSE6.0 checksum research (`bosch_mse6` verify/opt-in repair on 1.5 MiB images; upstream-confirmed 2024 250NK `F01R00DG1Z_X10A04B228` and 2023 450SR `F01R00DKAI_X10G04A120` with factory-read `BAD` caveat on `0x140000..0x14FFFF`); no XDF definitions, no map editor, no binaries bundled, no flashing (`hardware_tested=false`). See [CFMOTO.md](CFMOTO.md). |
| `continental_m3c_tpi_offline` | Continental-M3C-TPI | GasGas, Husqvarna, KTM | no / unspecified | Offline gated editor (`m3c-tpi`, 8 verified 2020–2023 TPI IDs, 5 maps, `continental_m3c` CRC-16/MODBUS); no transport or flashing (`hardware_tested=false`). See [M3C_TPI_OFFLINE.md](M3C_TPI_OFFLINE.md). |
| `delphi_mt05_kline_research` | Delphi MT05/MT05.2 K-Line KWP2000 (research) | Mash | no / unspecified | Offline 3-block checksum + 10-table editor (`delphi-mt05`, `ht007r1504` / Mash Black Seven 125 Euro 4 2018); no physical memory access; seed/key fact cited only, not implemented. See [DELPHI_MT05_2_OFFLINE.md](DELPHI_MT05_2_OFFLINE.md). |
| `generic_kwp2000_kline` | Generic KWP2000 / ISO 14230 K-Line (opt-in) | ECU-only / no catalog mapping | no / unspecified | The generic KWP2000 profile exposes no memory read and no write path; readMemoryByAddress (0x23) is not in the read-only allowlist. |
| `generic_obd_can_11bit` | Generic OBD-II 11-bit CAN (opt-in) | Royal Enfield | no / unspecified | Standard OBD live PIDs and DTCs do not provide ECU memory or flashing. |
| `generic_obd_iso9141_kline` | Generic OBD-II ISO 9141-2 K-Line (opt-in) | ECU-only / no catalog mapping | no / unspecified | Standard OBD live PIDs and DTCs do not provide ECU memory or flashing. |
| `generic_uds_can_11bit` | Generic UDS / ISO 14229 11-bit CAN (opt-in) | ECU-only / no catalog mapping | no / unspecified | The generic UDS profile exposes no memory read and no write path; ReadMemoryByAddress (0x23) and the transfer services are not in the read-only allowlist. |
| `harley_delphi_can_uds` | Harley Delphi CAN identity (research) | Harley-Davidson | no / unspecified | Source memory access needs a vehicle-specific opaque download payload and identity/fitment are unresolved. |
| `harley_delphi_offline` | Harley-Davidson Delphi CAN/J1850 & Centurion .ori (offline tuning only) | ECU-only / no catalog mapping | no / unspecified | Offline per-block `u16be` checksum verifier/repairer (`harley_delphi`, 25/25 blocks across 9 external CAN/J1850/early-J1850 files), privacy-safe Centurion `.ori` decoder/repacker/raw extractor, and bounded `BLK2` editor + `.xdf` export (`harley-delphi`, CAN `cal_version` 617/621 [7 maps each], single-sample 2005+ J1850 `cal_version` 9/141 [7 maps] & 127 [5 maps, RPM-limit block excluded], and early 2001–2004 J1850 `cal_version` 105 [`32772-01` / `BHB10503-000`, 7 maps, CPU12 ROM confirmed]; other CAN/J1850 checksum-only); no transport or seed/key (`hardware_tested=false`). See [HARLEY_DELPHI_OFFLINE.md](HARLEY_DELPHI_OFFLINE.md). |
| `harley_j1850_harleydroid` | Harley-Davidson J1850 VPW (HarleyDroid) | Harley-Davidson | no / unspecified | HarleyDroid diagnostic queries do not implement ECU calibration reading or programming. |
| `honda_cb1000r_mfn_offline` | Honda Keihin CB1000R SC60 38770-MFN-D01/F01 (256 KiB M32R, offline tuning only) | Honda | no / unspecified | Clean-room offline verifier/editor (`honda-keihin-mfn`, 2 verified stock calibrations keyed by `(sw_id, ecm_id)`: `38770-MFN-D01` EU/ED full power `01006A0101` and `38770-MFN-F01` FR 78 kW `01006A0301`, `MFNA108 `, 25 active `MS0` entries each; unreachable `MS1` strictly read-only because selector `@(0xC2DA, r12)` is always written `0`; independent read-only `[0,0x4000)` boot zero-sum + `honda_keihin` `tail-end-8-aaaa` repair `@0x3FFF8`; coexists with untouched `honda_pgmfi_research` CB1000R row; excludes config flags `0x3FF40..0x3FF45`, 5-col aux table `0x346B5`, gear/VSS speed-cut block `0x20A14..0x20A48`, aux RPM window `10500/10600`, bypass/ECMID, and emissions/exhaust-valve/immo flags); no transport or seed/key (`hardware_tested=false`). See [HONDA_KEIHIN_MFN.md](HONDA_KEIHIN_MFN.md). |
| `honda_cb500_mgz_a03` | CB500-MGZ-A03 | Honda | no / unspecified | Offline image editing does not implement ECU programming. |
| `honda_cb500_mjw` | CB500-MJW | Honda | no / unspecified | Offline image editing does not implement ECU programming. |
| `honda_cb500_offline` | Honda Keihin CB500F/CB500X/CBR500R 38770-MGZ/MJW-* (256 KiB MPC560x, offline tuning only) | Honda | no / unspecified | Clean-room offline verifier/editor (`honda-keihin-cb500`, 9 verified stock calibrations keyed by `(sw_id, ecm_id)` across 3 MPC560x PowerPC VLE layouts, 21 active parallel-twin entries each, dead cyl 3/4 slots excluded: `mgz` 4 IDs `A03/C02/C03/D02` `MGZA401`, `mjw_r1` 3 IDs `D51/D91/T11` `MJWA20B`, `mjw_r2` 2 IDs `AQ1/DR1` `MJWA301`; independent read-only `[0,0x8000)` boot zero-sum + `honda_keihin` `tail-end-8-ff` repair `@0x3FFF8`; coexists with untouched `honda_cb500_mgz_a03`, `honda_cb500_mjw`, and `honda_pgmfi_research` rows while correcting 6 audited defects in bundled `38770-{MGZ,MJW}.xdf` / `CB500_{MGZ_A03,MJW}_gob.xdf`; excludes auxiliary RPM window `8700/8900` (`8400/8600`), disabled VSS limiter, unverified `Idle Trim`/`Limiter Trim`/`Unk1*` tables, bypass/ECMID, and emissions/immo flags); no transport or seed/key (`hardware_tested=false`). See [HONDA_KEIHIN_CB500.md](HONDA_KEIHIN_CB500.md). |
| `honda_cb500f_dashble` | Honda CB500F DashBle table 11 (year unspecified) | ECU-only / no catalog mapping | yes | No ECU flash writing is implemented for this profile. |
| `honda_cb600f_mgm_offline` | Honda Keihin CB600F Hornet / CBR600F PC41 38770-MGM-D11 (256 KiB M32R, offline tuning only) | Honda | no / unspecified | Clean-room offline verifier/editor (`honda-keihin-mgm`, 1 verified stock calibration keyed by `(sw_id, ecm_id)`: `38770-MGM-D11` EU/ED `0100E00101`, `MGMF101 `, 42 active entries = 21 `ms0` + 21 `ms1` because selector `@(0xC32F, r12)` is actively driven by GPIO `0x800700` bit 4 and both sets are byte-identical in stock; `cyl14`/`cyl23` wasted-spark 2D ign via `[0,1,1,0]`, thr `(3,2)`, clamped `0..255`; `rev_limit_main` `13400/13500`, `rev_limit_ign_offset` `+500`, `speed_limit_enable` `3648`, `top_speed_rpm_cut` `12400`, `top_speed_rpm_vss_fault` `12400` with `0xFFFF` disable; independent read-only `[0,0x4000)` boot zero-sum + `honda_keihin` `tail-end-8-aaaa` repair `@0x3FFF8`; coexists with untouched `honda_pgmfi_research` CB600F rows; excludes all-`0xFF` ign ceilings `0x39FEE`/`0x3A359`, 5-col aux table `0x3A6E9`, disabled soft-cut slots 0–5, gear ratios, skip bitmasks, config flags `0x3FF40..0x3FF45`, bypass/ECMID, and emissions/exhaust-valve/immo flags); no transport or seed/key (`hardware_tested=false`). See [HONDA_KEIHIN_MGM.md](HONDA_KEIHIN_MGM.md). |
| `honda_cb650_offline` | Honda Keihin CB650F/CBR650F & CB650R/CBR650R 38770-MJE/MKN-* (256/512 KiB MPC560x, offline tuning only) | Honda | no / unspecified | Clean-room offline verifier/editor (`honda-keihin-cb650`, 7 verified stock calibrations keyed by `(size, sw_id, ecm_id)` across 3 MPC560x PowerPC VLE layouts, 30 entries each: `mje_256` 5 IDs `D41/G12/G52/T15/T52` `MJEA204` 256 KiB `@0x3FFF8`, `mje_512` 1 ID `TB1` `MJEL107` 512 KiB `@0x7FFF8`, `mkn_512` 1 ID `T11` `MKNA20B` 512 KiB `@0x7FFF8` 13k RPM; independent read-only `[0,0x8000)` boot zero-sum + `honda_keihin` `tail-end-8-ff` repair; 2D ign runtime clamp `<= 1024` vs stock `1030`; coexists with 7 unchanged `honda_pgmfi_research` Honda 650 rows; warns on upstream 16,703-byte placeholder `MJE`/`MKN` XDFs pointing into the bootloader; excludes disabled VSS limiter `(65533,65534,65535)`, MAP-mode transient RPM cutoff, `MKN-T11` 14-table HSTC block `@0x4D88C`, bypass/ECMID, and emissions/immo flags); no transport or seed/key (`hardware_tested=false`). See [HONDA_KEIHIN_CB650.md](HONDA_KEIHIN_CB650.md). |
| `honda_cbf1000f_mgj_offline` | Honda Keihin CBF1000F / CBF1000FA SC64 38770-MGJ-D02 (256 KiB M32R, offline tuning only) | Honda | no / unspecified | Clean-room offline verifier/editor (`honda-keihin-mgj`, 1 verified stock calibration keyed by `(sw_id, ecm_id)`: `38770-MGJ-D02` EU/ED `0100B30101`, `MGJA206 `, 25 active entries, single direct-addressed `ld24` map set with no `MS1` and `0x2E200..0x2E2DF` / `0x346D3..0x3FF3F` erased `0xFF`; `MFN` `MS0`-aligned fuel/ign addresses, distinct `w0=0xFF000048` boot; `rev_limit_neutral` `8600/8800` `@0x1F1F2` gated by `0x3FF40 & 1`, `rev_limit_main` `10400/10500` `@0x20298`, `rev_limit_ign_offset` `+1000` `@0x2092E`; independent read-only `[0,0x4000)` boot zero-sum + `honda_keihin` `tail-end-8-aaaa` repair `@0x3FFF8`; coexists with untouched `honda_pgmfi_research` CBF1000 row; excludes config flags `0x3FF40..0x3FF45`, 30-byte all-`128` block `0x346B5..0x346D2`, gear 3–6 speed-cut state machine `0x1F1EC..0x1F216`, bypass/ECMID, and emissions/exhaust-valve/immo flags); no transport or seed/key (`hardware_tested=false`). See [HONDA_KEIHIN_MGJ.md](HONDA_KEIHIN_MGJ.md). |
| `honda_cbr1000rr_2012_us` | CBR1000RR-2012-US | Honda | no / unspecified | Offline image editing does not implement ECU programming. |
| `honda_cbr1000rr_mel` | CBR1000RR-MEL | Honda | no / unspecified | Offline image editing does not implement ECU programming. |
| `honda_cbr1000rr_mkf_offline` | Honda Keihin CBR1000RR SC77 38770-MKF* (1 MiB SH7058, offline tuning only) | Honda | no / unspecified | Clean-room offline verifier/editor (`honda-keihin-mkf`, 4 verified stock calibrations keyed by `(sw_id, ecm_id)`: `38770-MKF-D43` `MKFA20A`/`0102490101`, `38770-MKF-L13` `MKFA20A`/`0102480501` — see ECMID conflict note, `38770-MKFA-D72` `MKFA209`/`0102850111`, 143 entries each; `38770-MKF-TK2` `MKFG104`/`0103380D01`, 149 entries; independent read-only bootloader byte sum + `honda_keihin` repair `@0xFFFF8`; excludes `eb4..eb5` TBW slots, bypass/ECMID/emissions flags, and unverified speed/fan thresholds); no transport or seed/key (`hardware_tested=false`). See [HONDA_KEIHIN_MKF.md](HONDA_KEIHIN_MKF.md). |
| `honda_cbr1000rr_sc57_offline` | Honda Keihin CBR1000RR SC57 38770-MEL-* (256 KiB M32R, offline tuning only) | Honda | no / unspecified | Clean-room offline verifier/editor (`honda-keihin-sc57`, 9 verified stock calibrations keyed by `(sw_id, ecm_id)` across 2 M32R layouts: `mel_0405` 5 IDs `613/643/672/772/D01`, 70 entries `MS0`+`MS1`, unified full-image sum with stock `[0,0x4000)` `0xD4` read-only + `honda_keihin` repair `@0x3FFFC` `tail-end-4-ff`; `mel_0607` 4 clean IDs `A22/D21/F21/L22`, 62 entries `MS0`+`MS1`, independent read-only `[0,0x4000)` sum `0x00` + `honda_keihin` repair `@0x3FFF8` `tail-end-8-aaaa`; refuses corrupted `38770-MEL-A21` `01002B0401`; coexists with unchanged `honda_cbr1000rr_mel` / `honda_keihin_offline.py` while correcting 6 defects in `38770-MEL.xdf` / `CBR1000RR_MEL_gob.xdf`; excludes unused `0xFF` pairs 25..28, `mel_0607` `35x5` pair 32/33, HESD, skip bitmasks, bypass/ECMID, and emissions/exhaust-valve/immo flags); no transport or seed/key (`hardware_tested=false`). See [HONDA_KEIHIN_SC57.md](HONDA_KEIHIN_SC57.md). |
| `honda_cbr1000rr_sc59_offline` | Honda Keihin CBR1000RR SC59 38770-MFL/MGP-* (256 KiB M32R, offline tuning only) | Honda | no / unspecified | Clean-room offline verifier/editor (`honda-keihin-sc59`, 23 verified stock calibrations keyed by `(sw_id, ecm_id)` across 4 M32R layouts: `mfl_r1` 13 IDs and `mfl_r2` 3 JP IDs, 60 entries each `MS0`+`MS1`; `mgp_r1` 4 IDs, 41 entries; `mgp_r2` 3 IDs, 30 entries; independent read-only bootloader byte sum `[0,0x4000)`/`[0,0x6000)` + `honda_keihin` repair `@0x3FFF8`; refuses corrupted `38770-MFL-631`; coexists with unchanged `honda_cbr1000rr_2012_us` while correcting 5 defects in `CBR1000RR_2012_US.xdf`; excludes HESD, auxiliary RPM pair, bypass/ECMID, and emissions/exhaust-valve/immo flags); no transport or seed/key (`hardware_tested=false`). See [HONDA_KEIHIN_SC59.md](HONDA_KEIHIN_SC59.md). |
| `honda_cbr250rr_k64_offline` | Honda Keihin CBR250RR MC51 38770-K64-* (1 MiB SH7058, offline tuning only) | Honda | no / unspecified | Clean-room offline verifier/editor (`honda-keihin-k64`, 3 verified stock IDs: `38770-K64-N01` `K64A208` 52 entries, `N04` `K64A209` 52 entries, `ND1` `K64J108` 54 entries; independent read-only bootloader byte sum + `honda_keihin` repair; refuses `K64FR04` `R02` and bypass/emissions flags); no transport or seed/key (`hardware_tested=false`). See [HONDA_KEIHIN_K64.md](HONDA_KEIHIN_K64.md). |
| `honda_cbr600rr_2005` | 2005 Honda CBR600RR (source-reported) | Honda | no / unspecified | Honda ECU memory, image validation and programming are not implemented. |
| `honda_cbr600rr_offline` | Honda Keihin CBR600RR PC37/PC40/HRC 38770-MEE/MFJ/MJC/N1A-* (256 KiB M32R, offline tuning only) | Honda | no / unspecified | Clean-room offline verifier/editor (`honda-keihin-cbr600rr`, 9 verified stock calibrations keyed by `(sw_id, ecm_id)` across 5 M32R layouts: `mee_0304` 2 IDs `MEE-612/622`, 64 entries `MS0`+`MS1`, unified sum `[0,0x4000)=0x5E` read-only + `honda_keihin` repair `@0x3FFE0` `tail-end-32-ff`, bypass `@0x21004`; `mee_0506` 1 ID `MEE-F02`, 68 entries `MS0`+`MS1`, dual TPS banks, unified sum `[0,0x4000)=0xD4` read-only + `honda_keihin` repair `@0x3FFFC` `tail-end-4-ff`; `mfj` 3 IDs `MFJ-A02/D04/F03`, 62 entries `MS0`+`MS1`, independent `[0,0x4000)=0x00` + repair `@0x3FFF8` `tail-end-8-aaaa`; `mjc` 2 IDs `MJC-A01/D01`, 43 entries incl. shared `u16be` ign clamped `0..1024`, independent `[0,0x6000)=0x00` + repair `@0x3FFF8` `tail-end-8-ff`, `MS1` unselected in stock firmware; `n1a` 1 ID `38770-N1A-D11` HRC, `MJCA304 `, ECMID `0101420171 @0x2AE76`, 37 entries / 33 tables + 4 consts, shared ign thr `(4,2,255)`, no `ign_neutral`/top-speed, independent `[0,0x6000)=0x00` + repair `@0x3FFF8` `tail-end-8-ff`; coexists with unchanged read-only live K-Line `honda_cbr600rr_2005`; excludes HESD, unused `0xFF` pairs, aux curves, skip bitmasks, bypass/ECMID, and emissions/exhaust-valve/immo flags); no transport or seed/key (`hardware_tested=false`). See [HONDA_KEIHIN_CBR600RR.md](HONDA_KEIHIN_CBR600RR.md). |
| `honda_crf110f_kyk` | CRF110F-KYK-D12 | Honda | no / unspecified | Offline image editing does not implement ECU programming. |
| `honda_crf450r_men_offline` | Honda Keihin CRF450R PE05 38770-MEN-E21 (256 KiB half-populated M32R, offline tuning only) | Honda | no / unspecified | Clean-room offline verifier/editor (`honda-keihin-men`, 1 verified stock calibration: `38770-MEN-E21` 2009 PE05, `MENL405 ` `@0x1FF74`, no `MIKRTH`/ECMID, 256 KiB half-populated with upper 128 KiB erased `0xFF`, 8 active `MS0` entries; unreachable vestigial `MS1` read-only because selector `0x8041F9` is only written `0`; enforces all 3 independent zero-sum regions — read-only boot `[0,0x4000)`, read-only code `[0x04000,0x0D000)`, and cal `[0x0D000,0x20000)` + `honda_keihin` `half-tail-end-6-aaaa` repair `@0x1FFFA`; bypass bit 7 `@0x042CC == 0`; refuses invalid-checksum `38770-EKCJ-J000`; coexists with untouched `honda_pgmfi_research` CRF450R 2009–2013 row; excludes bootloader, code region, config block `0x042C8..0x042D4`, axes/pointers, erased gaps, tail header, and upper 128 KiB); no transport or seed/key (`hardware_tested=false`). See [HONDA_KEIHIN_MEN.md](HONDA_KEIHIN_MEN.md). |
| `honda_ctx700_minidash` | Honda CTX700 K-Line (source-reported) | ECU-only / no catalog mapping | no / unspecified | Source covers live diagnostic tables, not flash memory or programming. |
| `honda_msx125_k26_911` | MSX125-K26-911 | Honda | no / unspecified | Offline image editing does not implement ECU programming. |
| `honda_msx125_k26_sf` | MSX125-K26-B13 / MSX125-K26-C31 | Honda | no / unspecified | Offline image editing does not implement ECU programming. |
| `honda_pgmfi_flash_research` | Honda PGM-FI source-ID flash research | ECU-only / no catalog mapping | yes | No ECU flash writing is implemented for this profile. |
| `honda_pgmfi_research` | Honda Keihin PGM-FI K-Line (research) | Honda | no / unspecified | No ECU memory read or write in this profile. |
| `honda_shindengen_offline` | Honda Shindengen ACG V850/RH850 30400-* (256/384 KiB, offline tuning only) | Honda | no / unspecified | Offline checksum verifier/repairer (`honda_shindengen`, `sum32le == 0`, read-only bootloader) and bounded editor (`honda-shindengen`, 6 verified `30400-*` IDs: BeAT `K1A-N01`/`N11`/`N12`, PCX 150 `K97G-N01`/`N31`, Vario 125 `K60R-B71`); no transport or seed/key (`hardware_tested=false`). See [HONDA_SHINDENGEN.md](HONDA_SHINDENGEN.md). |
| `honda_vfr1200f_mge_offline` | Honda Keihin VFR1200F SC63 38770-MGE-* (1 MiB SH7058, offline tuning only) | Honda | no / unspecified | Clean-room offline verifier/editor (`honda-keihin-mge`, 3 verified stock calibrations: `38770-MGE-701` `MGEA30J`/`0100AA0601`, `38770-MGE-773` `MGEA30H`/`0100AA0501`, `38770-MGE-D41` `MGHF503`/`4801011901`, 51 entries each; corrects 5 discrepancies in the bundled community XDFs incl. swapped MAP/TPS axes, transposed `38x7` ign ceiling, TBW slot roles, and stale `MGE-701` `deftitle`; independent read-only bootloader byte sum + upper 512 KiB `0xFF` + `honda_keihin` repair `@0x7FFF8`; excludes `Unknown #2`, ECGV, bypass/ECMID, and emissions/immo flags); no transport or seed/key (`hardware_tested=false`). See [HONDA_KEIHIN_MGE.md](HONDA_KEIHIN_MGE.md). |
| `honda_xadv750_mkh_offline` | Honda Keihin X-ADV 750 RC95 35 kW 38770-MKH-D42 (512 KiB MPC560x, offline tuning only) | Honda | no / unspecified | Clean-room offline verifier/editor (`honda-keihin-mkh`, 1 verified stock calibration: `38770-MKH-D42` 2018–2019 RC95 35 kW, `MKHF204\x00` `@0x776C4`, `pre_sw = 030303030301FFFF`, no `MIKRTH`/ECMID, upstream `38770-MKH-D22.bin` byte-identical; 21 active parallel-twin `u16be` entries: 4 fuel `35x25`, `ign_fallback` `35x1`, 2 `ign_aux` `35x25`, 6 `ign_bank_{lo,mid,hi}` `35x25` thr `(1,1)` clamped `<= 1024`, 6 `ign_ceiling_gear1..6` `35x1`, `rev_limit_main` `7300/7500`, `rev_limit_ign_offset` `+2000`; independent read-only `[0,0x8000)` boot zero-sum + `honda_keihin` `tail-end-8-ff` repair `@0x7FFF8`, boot bypass `@0x07C42 == 0`, app bypass bit 7 `@0x16954 == 0`; coexists with untouched `honda_pgmfi_research` X-ADV 750 2017–2020 row; excludes bootloader, axes/pointers, trailing `0x0000` pads, config flags `0x16950..0x16957`, ceiling timers/exit steps, disabled neutral/aux limiters `0x6FA20..0x6FA27`, aux RPM window `6200/6400` `@0x6F6D4`, unverified `0x75124` table, DCT tables, footer, and emissions/immo flags); no transport or seed/key (`hardware_tested=false`). See [HONDA_KEIHIN_MKH.md](HONDA_KEIHIN_MKH.md). |
| `honda_vfr800f_mjm_offline` | Honda Keihin VFR800F RC79 38770-MJM-D14 (512 KiB MPC560x, offline tuning only) | Honda | no / unspecified | Clean-room offline verifier/editor (`honda-keihin-mjm`, 1 verified calibration: `38770-MJM-D14`, `MJMA307\x00 @0x4DE28`, ECMID `01017A0103`, 50 V4 VTEC `u16be` entries on `35x25` axes; read-only 32 KiB boot + `honda_keihin` `tail-end-8-ff` `@0x7FFF8`; `hardware_tested=false`). See [HONDA_KEIHIN_MJM.md](HONDA_KEIHIN_MJM.md). |
| `honda_beat_pop_k61_offline` | Honda Keihin BeAT POP eSP 30400-K61-601 (256 KiB MPC560x, offline tuning only) | Honda | no / unspecified | Clean-room offline verifier/editor (`honda-keihin-k61`, 1 verified calibration: `30400-K61-601`, `K61A601  @0x3D16C`, 7 `u16be` entries on `29x25` axes; read-only 32 KiB boot + `honda_keihin` `tail-end-8-ff` `@0x3FFF8`; `hardware_tested=false`). See [HONDA_KEIHIN_K61.md](HONDA_KEIHIN_K61.md). |
| `honda_keihin_h8c_offline` | Honda Keihin Small-Bike H8/300H (56 KiB, 7 IDs, offline tuning only) | Honda | no / unspecified | Clean-room offline verifier/editor (`honda-keihin-h8c`, 7 verified 56 KiB H8/300H calibrations across 6 SW-IDs / 2 layouts: `KPP-602/N02/T03`, `KYJ-922`, `KYT-901`, `KYL-T01`, `KWW-601` with read-only 3 KiB flash loader `[0xD400,0xE000)`; `honda_keihin` legacy `m16c-cal-tail-0xdfef`/`0x7fef` repair; `hardware_tested=false`). See [HONDA_KEIHIN_H8C.md](HONDA_KEIHIN_H8C.md). |
| `honda_keihin_m16c_offline` | Honda Keihin Small-Bike M16C/R8C (48/64/96 KiB, 30 IDs, offline tuning only) | Honda | no / unspecified | Clean-room offline verifier/editor (`honda-keihin-m16c`, 30 verified 48/64/96 KiB M16C/R8C calibrations across 15 SW-IDs / 8 layouts; read-only 8 KiB boot + `honda_keihin` repair; coexists with untouched `honda_keihin_offline.py`; `hardware_tested=false`). See [HONDA_KEIHIN_M16C.md](HONDA_KEIHIN_M16C.md). |
| `honda_z125m_k0f` | Z125M-K0F-A01 | Honda | no / unspecified | Offline image editing does not implement ECU programming. |
| `kawasaki_er6n_2006` | 2006 Kawasaki ER-6n KDS (source-reported) | Kawasaki | no / unspecified | Research-only profile; programming and checksum verification are not implemented. |
| `kawasaki_kds3_can_research` | Kawasaki KDS3-era CAN broadcast (research) | Kawasaki | no / unspecified | Broadcast only (2010–2022 Concours 14 / 1400GTR); no ECU memory access. |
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
| `ktm_keihin_offline` | KTM-Keihin-TuneECU | Husqvarna, KTM | no / unspecified | Offline TuneECU 2.5.x `.hex` container editor (`ktm-hex`, `hdr[0]=97`, 37 `valid_mod=0` `mType` IDs); synthetic-verified only, no real KTM `.hex` bundled, no flashing (`hardware_tested=false`). See [KTM_KEIHIN_HEX.md](KTM_KEIHIN_HEX.md). |
| `mana_tcu` | Aprilia Mana CVT TCU | ECU-only / no catalog mapping | no / unspecified | ManaTCU V1.03 accesses this controller after a four-byte SecurityAccess exchange, but neither its key algorithm nor memory-transfer sequence is public in source form. |
| `mbc1` | Magneti Marelli MBC1 | BMW Motorrad, GasGas, Husqvarna | no / unspecified | Source-tool analysis recovered a reader security path and request builders; an applicable writer and complete programming workflow were not established. Physical memory access is not implemented. |
| `miu1` | Magneti Marelli MIU1 | Aprilia, Gilera, Piaggio, Vespa | no / unspecified | Source-tool analysis recovered candidate key paths, logical download builders and a host transfer loop. **2026-12-09:** `IAWMIUWriter V0.01` also yielded the calibration checksum (`0x20000`–`0x4FFFD` byte sum, report-only), so a MIU1 edit can now be checked the way the official writer checks it. Physical geometry and applicability remain unresolved. |
| `miug3` | Marelli MIU G3 | Aprilia, Malaguti, Moto Guzzi, Piaggio, Scomadi, Vespa | no / unspecified | Source-tool analysis verified distinct writer and reader key paths, logical memory windows and the writer session graph. |
| `miug4` | Marelli MIU G4 | Moto Guzzi | no / unspecified | Source-tool transport details are recovered but not physically validated; memory geometry and a write path are not established. |
| `p7` | Magneti Marelli P7 | Moto Guzzi | no / unspecified | IAW P7 maps reside on a socketed UV/flash EPROM; use an external EPROM programmer and preserve the original chip. |
| `p8` | Magneti Marelli P8 | Ducati, Moto Guzzi | no / unspecified | No validated in-circuit memory-access sequence is available for the Moto Guzzi P8. Maps normally live in a socketed EPROM; use an EPROM programmer and preserve the original chip. |
| `sagem_mc_offline` | Sagem-MC1000-MC2000 | Benelli, Triumph | no / unspecified | Offline TuneECU 2.5.x `.hex` container editor (`sagem-hex`, `hdr[0]=100`, 100 `valid_mod=0` `mType` IDs across Triumph/Aprilia/Benelli); synthetic-verified only, no real `.hex` bundled, no flashing (`hardware_tested=false`). See [SAGEM_TUNEECU_HEX.md](SAGEM_TUNEECU_HEX.md). |
| `suzuki_denso_m32r_offline` | Suzuki-Denso-M32R | Suzuki | no / unspecified | Offline descriptor-backed editor (`suzuki-denso`, 1 MiB, 24 editable + 2 checksum-only `DJ*SE*` IDs, `0xFFFF8` `0x5AA5` checksum); no flashing (`hardware_tested=false`). See [SUZUKI_DENSO_M32R.md](SUZUKI_DENSO_M32R.md). |
| `suzuki_denso_rh850_offline` | Suzuki-Denso-RH850 | Suzuki | no / unspecified | Offline descriptor-backed editor (`suzuki-denso-rh850`, 2 MiB `R7F701201`, all 8 Hayabusa Gen 3 `5JCZSJ00`/`10`/`20`/`30`/`40`/`A0`/`B0`/`NC0` editable + 4 GSX-R1000/R M7 `8J16ST*` editable for 43 ROM-xref maps + 22 active rev limiters (incl. two 4-stage progressive ladders), F1 CRC-16 + F3 sum32le/be, `0x1FFED4` CVN untouched, scrambled reads refused); bootloader unread, no flashing (`hardware_tested=false`). See [SUZUKI_DENSO_RH850.md](SUZUKI_DENSO_RH850.md). |
| `suzuki_denso_sh_offline` | Suzuki-Denso-SH | Suzuki | no / unspecified | Offline descriptor-backed editor (`suzuki-denso-sh`, 256 KiB SH7052/SH7055, Hayabusa Gen 1 2002–2007 `BB34BB51`/`BB34BB35` 49 maps + 14 scalars and GSX-R1000 K5/K6 `D47ASE02` 61 maps + 10 scalars, `0x3FFF8` `0x5AA5` checksum); no binaries bundled, no flashing (`hardware_tested=false`). See [SUZUKI_DENSO_SH.md](SUZUKI_DENSO_SH.md). |
| `suzuki_dl650_2017_research` | Suzuki V-Strom DL650XAL7 2017 (SDS research) | Suzuki | no / unspecified | No memory or programming operations. |
| `suzuki_gsxr1000_2004` | Suzuki GSX-R1000 2004 (source-reported SDS) | Suzuki | no / unspecified | No memory or programming operations. |
| `suzuki_hayabusa_gen2_research` | Suzuki Denso SuperH (GSX1300R 2008-2020 research pair) | Suzuki | no / unspecified | No transport and no programming: the two in-repo images were compared offline, and the edit between them is outside every declared calibration table. |
| `suzuki_gsxr600_2011` | Suzuki GSX-R600 2011 (source-reported SDS) | Suzuki | no / unspecified | No source-specific ECU memory access, checksums or programming implemented. |
| `suzuki_sds_generic_research` | Suzuki SDS K-Line (ECU-only research) | Suzuki | no / unspecified | No memory or programming operations. |
| `suzuki_sds_gsxr_research` | Suzuki GSX-R / Hayabusa SDS (research) | Suzuki | no / unspecified | No memory or programming operations. |
| `suzuki_sv650_2003` | Suzuki SV650 2003–2005 (source-reported SDS) | Suzuki | no / unspecified | No memory or programming operations. |
| `suzuki_sv650ak7_2007` | 2007 Suzuki SV650AK7 SDS (source-reported) | Suzuki | no / unspecified | Research-only profile; programming and checksum verification are not implemented. |
| `triumph_bonneville_865_2009` | 2009 Triumph Bonneville 865 EFI (source-reported) | Triumph | no / unspecified | Research-only profile; programming and checksum verification are not implemented. |
| `triumph_can_research` | Triumph CAN broadcast (research) | Triumph | no / unspecified | Broadcast only; no ECU memory access. |
| `triumph_daytona_675_2012` | 2012 Triumph Daytona 675 Keihin (source-reported) | Triumph | no / unspecified | Research-only profile; programming and checksum verification are not implemented. |
| `triumph_keihin_offline` | Triumph-Keihin-TuneECU | Triumph | no / unspecified | Offline TuneECU 2.5.x `.hex` container editor (`triumph-hex`, `hdr[0]=103`, 543/545 `mType` IDs across 22 `eAddr` rows); `eAddr[25]` verified on bundled `20207Map.hex`, other rows synthetic-verified only, no flashing (`hardware_tested=false`). See [TRIUMPH_KEIHIN_HEX.md](TRIUMPH_KEIHIN_HEX.md). |
| `walbro_ecua1_offline` | Walbro-ECUA-1 | Benelli | no / unspecified | Offline TuneECU 2.5.x `.hex` container editor (`walbro-hex`, `hdr[0]=104`, 34 `valid_mod=0` `mType` IDs: 28 dual-map 1130 + 6 single-map 899); synthetic-verified only, no real `.hex` bundled, no flashing (`hardware_tested=false`). See [WALBRO_ECUA_TUNEECU_HEX.md](WALBRO_ECUA_TUNEECU_HEX.md). |
| `yamaha_denso_rh850_offline` | Yamaha-Denso-RH850 | Yamaha | no / unspecified | Offline master-table editor (`yamaha-denso-rh850`, 1 MiB padded / 768 KiB active, Aerox 155 VVA Connected `BBP-H594A-01` `3X30Y051` / `BBP-H594A-11` `3X30Y061`, `0xA7800` master table with 77 3D + 159 2D = 236 tables + `p_dup` `@0xA7BDC` + `0x082778` flag table; 10 editable 3D maps + 2 firmware-verified fuel-cut rev-limiter scalars `@0xA70C4`/`0xA70C6`, `0xBFBFC` `sum32be == 0x5AA55AA5` with read-only PBL zero-sum `@0x0FFFC`, distinct from `yamaha_mt`); no binaries bundled, no flashing (`hardware_tested=false`). See [YAMAHA_DENSO_RH850.md](YAMAHA_DENSO_RH850.md). |
| `yamaha_kline_research` | Yamaha K-Line research (MT / YZF / XSR / Tracer) | Yamaha | no / unspecified | Offline checksum research on listed MT images does not establish a memory-access sequence, complete backup geometry or any programming authorization; this build refuses the operation. |
| `bmw_r1200gs_k25_can_research` | BMW R 1200 GS K25 CAN (research) | BMW Motorrad | no / unspecified | Passive 500 kbit/s 11-bit broadcast decoder (`bmw_r1200gs_k25_can`, 8 IDs); no TX or ECU memory access (`hardware_tested=false`). |
| `energica_eva_can_research` | Energica Eva Ribelle CAN (research) | Energica | no / unspecified | Passive 500 kbit/s 11-bit broadcast decoder (`energica_bms_can`, `cool-eva@154a8b66e8a6`) + 154 `ENERGICA:*` DTC labels; no TX, Mode 04 clear, or ECU memory access (`hardware_tested=false`). |
| `indian_springfield_j1939_research` | Indian Springfield J1939 CAN (research) | Indian | no / unspecified | Passive/receive-only 250 kbit/s 29-bit J1939 decoder (`indian_springfield_can`, 5 PGN/SA pairs + SPN 907 slip) + 264 `INDIAN-TS111:*` DTC labels; no TX or ECU memory access (`hardware_tested=false`). |
| `ktm_1390_can_research` | KTM 1390 Super Duke R EVO CAN (research) | KTM | no / unspecified | Passive 11-bit broadcast decoder (`ktm_1390_can`, 8 IDs, `sruon/ktm-1390-can@c5cdfefc929d`); no TX, checksum check, or ECU memory access (`hardware_tested=false`). |
| `surron_light_bee_rs485_research` | Sur-Ron Light Bee Greenway LP008 RS485 (research) | Sur-Ron | no / unspecified | Offline 9600 8N1 RS485 hex-log parser (`surron_light_bee_rs485`, `patagonaa/surron-light-bee@9f66a79d0a35`); no serial driver, TX, or memory access (`hardware_tested=false`). |
| `yamaha_cp3_can_research` | Yamaha Tracer 9 / CP3 CAN (research) | Yamaha | no / unspecified | Passive 500 kbit/s 11-bit broadcast decoder (`yamaha_cp3_can`, 18 IDs / 48 signals, `bratukh/yamaha-cp3-can@57a36db5119b`); no TX or ECU memory access (`hardware_tested=false`). |
| `yamaha_r9_can_research` | Yamaha YZF-R9 2026 CAN (research) | Yamaha | no / unspecified | Passive/receive-only 11-bit broadcast decoder (`yamaha_r9_2026`, `DeziderMesko/motocan@acdb1464e327`); no TX or ECU memory access (`hardware_tested=false`). |
| `zero_can_research` | Zero Motorcycles 11-bit CAN (research) | Zero Motorcycles | no / unspecified | Passive 11-bit broadcast decoder (`zero_can`, 31 IDs, `RIAEvangelist/zero-motorcycle-canbus@2d9cac6d87b9`); no TX or ECU memory access (`hardware_tested=false`). |
| `zero_sr_battery_can_research` | Zero SR/SR-F battery & ESC CAN (research) | Zero Motorcycles | no / unspecified | Broadcast only; no ECU memory access. |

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

As of 2026-12-17: **28 makes, 89 make↔profile routes, 16 makes with a
startable session, 14 with offline editing, `flash_open: 0`.** The definition
column below counts only the bundled library (22 distinct profiles). Suzuki
and Yamaha are startable solely on unreviewed recovered definitions. Neither
file establishes checksum coverage for a specific image or make-wide fitment.
The Triumph Keihin TuneECU `.hex` tool provides separate offline container
inspection, checksum verification/repair, calibration editing, and 64 KiB XDF
export for 543 of 545 map IDs across 22 `eAddr` rows (`165` `valid_mod == 0` in
`0x50000..0x60000`, `51` `valid_mod == 0` in `0x30000..0x40000`, and `327`
`ValidMod != 0` via `Tune.chkMap` in `0x50000..0x60000`, including 2012 Daytona
675 `VIN 381275–564947`, `eAddr[27]`, `valid_mod == 3`; only `eAddr[25]` / 23
IDs are verified on bundled `20207Map.hex`, while 520 IDs are synthetic-verified
only; `20256Map` and `eAddr[29]` remain refused; `hardware_tested: false`, see
[TRIUMPH_KEIHIN_HEX.md](TRIUMPH_KEIHIN_HEX.md)); it is reported under
`container_editors` rather than folded into the flat-binary XDF workflow counts.
A second gated offline editor covers
Continental M3C 250/300 TPI (2020–2023 KTM/Husqvarna/GasGas, 8 verified
calibration IDs, 5 verified maps below `0xAE62`, reusing `continental_m3c`
CRC-16/MODBUS, `hardware_tested: false`, see [M3C_TPI_OFFLINE.md](M3C_TPI_OFFLINE.md)),
likewise listed under `container_editors` (`kind: "gated-flat-flash"`), and Suzuki
Denso M32R 1 MiB (Hayabusa Gen 2 / B-King / GSX-R600/750/1000 K7–L1+, 24 ECU IDs
plus 2 checksum-only, runtime `denso_lookup` descriptors, `suzuki_denso_m32r`
`0xFFFF8` `0x5AA5` checksum, `hardware_tested: false`, see
[SUZUKI_DENSO_M32R.md](SUZUKI_DENSO_M32R.md)), Suzuki Denso SH7052/SH7055 256 KiB
(Hayabusa Gen 1 2002–2007 `BB34BB51` EU / `BB34BB35` US, 49 runtime-validated
`denso_lookup` descriptors + 14 pure scalars, GSX-R1000 K5/K6 `D47ASE02` /
`32920-41G00` with 61 SH-2-verified descriptors (raw `u8` ignition) + 10 pure
scalars, `suzuki_denso_sh` `0x3FFF8` `0x5AA5` checksum,
`hardware_tested: false`, see [SUZUKI_DENSO_SH.md](SUZUKI_DENSO_SH.md)), Suzuki
Denso RH850 `R7F701201` 2 MiB (all 8 Hayabusa Gen 3 `5JCZSJ00`/`10`/`20`/`30`/`40`/`A0`/`B0`/`NC0`, 43 active
runtime-validated inline LE descriptors + 8 rev-limiter scalars; GSX-R1000/R M7
`8J16ST01`/`11`/`21`/`30`, 43 ROM-xref active inline LE descriptors + 22 active
rev-limiter scalars (two 4-stage progressive fuel-cut ladders + three single-pair limiters); Field 1 CRC-16
+ Field 3 `sum32le`/`sum32be` via `suzuki_denso_rh850`; `0x1FFED4` CVN untouched;
refuses scrambled `docs/Hayabusa gen 3 stock.bin` `5JCXSJ10`;
`hardware_tested: false`, see [SUZUKI_DENSO_RH850.md](SUZUKI_DENSO_RH850.md)), Yamaha
Denso RH850 1 MiB padded (Aerox 155 VVA Connected `BBP-H594A-01` `3X30Y051` /
`BBP-H594A-11` `3X30Y061`, `0xA7800` master table: 77 3D + 159 2D = 236 tables
with `p_dup` `@0xA7BDC` and `0x082778` flag table; 10 editable 3D maps + 2
rev-limit scalars `@0xA70C4`/`0xA70C6`, `0xBFBFC` `sum32be == 0x5AA55AA5` via
`yamaha_denso_rh850`, read-only
PBL zero-sum `@0x0FFFC`, distinct from `yamaha_mt`, `hardware_tested: false`,
see [YAMAHA_DENSO_RH850.md](YAMAHA_DENSO_RH850.md)), listed
under `container_editors` (`kind: "descriptor-backed-flash"`), and KTM Keihin TuneECU `.hex` (`hdr[0]=97`,
LC8 990/1190 RC8, LC4 690 FI & EP, HV16 `typT=140`, 37 `valid_mod == 0` `mType`
IDs across 12 `eAddr` rows, `ktm_keihin_hex` checksum, synthetic-verified only,
`hardware_tested: false`, see [KTM_KEIHIN_HEX.md](KTM_KEIHIN_HEX.md)), and
Sagem MC1000/MC2000 TuneECU `.hex` (`hdr[0]=100`, Triumph 885/955 triples,
TT600/Speed Four, Aprilia ETV/RST1000, Benelli Tornado Tre 900; 100 `valid_mod == 0`
`mType` IDs across 13 `eAddr` rows, `sagem_tuneecu_hex` `p6`-seeded checksum,
synthetic-verified only, `hardware_tested: false`, see
[SAGEM_TUNEECU_HEX.md](SAGEM_TUNEECU_HEX.md)), both listed under
`container_editors` (`kind: "container"`), and Delphi MT05.2 (256 KiB Infineon
XC164CS raw flash, `delphi_mt05_2` 3-block BE16-word-sum / LE16-stored checksum
with cal-only `0x0AFFE` repair, 1 mapped firmware `ht007r1504` / `D000101` — Mash
Black Seven 125 Euro 4 2018 — with 10 tables, verified on 4 upstream read dumps,
unflashed, `hardware_tested: false`, see
[DELPHI_MT05_2_OFFLINE.md](DELPHI_MT05_2_OFFLINE.md)), listed under
`container_editors` (`kind: "gated-flat-flash"`), and Benelli Walbro ECUA-1
(`hdr[0]=104`, 34 `valid_mod == 0` `mType` IDs across `eAddr[55..60]` and
`eBloc[60..66]`, 28 dual-map 1130 + 6 single-map 899, `walbro_tuneecu_hex`
dual `u32le` trailer repair + reported `0x1FFFE` flash sum, synthetic-verified
only, `hardware_tested: false`, see
[WALBRO_ECUA_TUNEECU_HEX.md](WALBRO_ECUA_TUNEECU_HEX.md)), completing 714/716
TuneLibrary 2.5.8 `mType` entries under `container_editors` (`kind: "container"`). BMW Motorrad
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
| Aprilia | 5 | 4 | 21 | **flash** — `5am`, `7sm`, `miug3`, `15p`<br>`definition` — `sagem_mc_offline` (handled via `container_editors` `sagem-tuneecu-hex`) |
| BMW Motorrad | 2 | 1 | 11 | `edit` — `mbc1`<br>`definition` — `bmw_r1200gs_k25_can_research` (passive CAN broadcast decode only) |
| Benelli | 2 | 0 | 8 | `definition` — `walbro_ecua1_offline`, `sagem_mc_offline` (handled via `container_editors` `walbro-tuneecu-hex` / `sagem-tuneecu-hex`) |
| Buell | 1 | 1 | 2 | **flash** — `buell_ddfi_eeprom`: the EEPROM has no in-image checksum, so nothing blocks an edit; only the write path is closed |
| CFMoto | 2 | 0 | 3 | `definition` — `cfmoto_bosch_mse6_offline` (`bosch_mse6` checksum wired, no bundled XDF), `cfmoto_450mt_can_research` (passive CAN broadcast decode only) |
| Ducati | 4 | 4 | 50 | **flash** — `5am`, `59m`, `15m`<br>`edit` — `16m` |
| Energica | 1 | 0 | 1 | `definition` — `energica_eva_can_research` (passive CAN broadcast decode + DTC labels only) |
| GasGas | 2 | 1 | 5 | **flash** — `15p`<br>`definition` — `continental_m3c_tpi_offline` (handled via `container_editors` `m3c-tpi-offline`) |
| Gilera | 3 | 2 | 5 | **flash** — `5am`, `15p`<br>`definition` — `miu1` (routed, no bundled definition) |
| Harley-Davidson | 3 | 0 | 170 | `definition` — `harley_delphi_can_uds`, `harley_j1850_harleydroid`, `harley_delphi_offline` (`harley_delphi` checksum wired; `harley-delphi` container editor covers CAN `cal_version` 617/621, single-sample 2005+ J1850 `cal_version` 9/127/141, and early 2001–2004 J1850 `cal_version` 105 + checksum-only other CAN/J1850 & Centurion `.ori`) |
| Honda | 27 | 9 | 214 | **flash** — all nine scoped Keihin profiles plus `honda_pgmfi_research`, whose 96-model family is certified by the modulo-256 tail rule (8 of those 96 are named by a research definition; the make's other 10 named models come from the scoped `honda_*` profiles)<br>`definition` — `honda_shindengen_offline` (6 `30400-*` Shindengen ACG rows handled via `container_editors` `honda-shindengen`), `honda_cbr250rr_k64_offline` (3 `38770-K64-*` CBR250RR MC51 rows handled via `container_editors` `honda-keihin-k64`), `honda_cbr1000rr_mkf_offline` (4 `38770-MKF*` CBR1000RR SC77 rows handled via `container_editors` `honda-keihin-mkf`), `honda_vfr1200f_mge_offline` (3 `38770-MGE-*` VFR1200F SC63 rows handled via `container_editors` `honda-keihin-mge`), `honda_cbr1000rr_sc59_offline` (23 `38770-MFL/MGP-*` CBR1000RR SC59 rows handled via `container_editors` `honda-keihin-sc59`), `honda_cbr1000rr_sc57_offline` (9 `38770-MEL-*` CBR1000RR SC57 rows handled via `container_editors` `honda-keihin-sc57`), `honda_cbr600rr_offline` (9 `38770-MEE/MFJ/MJC/N1A-*` CBR600RR PC37/PC40/HRC rows handled via `container_editors` `honda-keihin-cbr600rr`), `honda_cb650_offline` (7 `38770-MJE/MKN-*` CB650/CBR650 rows handled via `container_editors` `honda-keihin-cb650`), `honda_cb500_offline` (9 `38770-MGZ/MJW-*` CB500/CBR500 rows handled via `container_editors` `honda-keihin-cb500`), `honda_cb1000r_mfn_offline` (2 `38770-MFN-D01/F01` CB1000R SC60 rows handled via `container_editors` `honda-keihin-mfn`), `honda_cb600f_mgm_offline` (1 `38770-MGM-D11` CB600F Hornet / CBR600F PC41 row handled via `container_editors` `honda-keihin-mgm`), `honda_cbf1000f_mgj_offline` (1 `38770-MGJ-D02` CBF1000F / CBF1000FA SC64 row handled via `container_editors` `honda-keihin-mgj`), `honda_crf450r_men_offline` (1 `38770-MEN-E21` CRF450R PE05 row handled via `container_editors` `honda-keihin-men`), `honda_xadv750_mkh_offline` (1 `38770-MKH-D42` X-ADV 750 RC95 35 kW row handled via `container_editors` `honda-keihin-mkh`), `honda_vfr800f_mjm_offline` (1 `38770-MJM-D14` VFR800F RC79 row handled via `container_editors` `honda-keihin-mjm`), `honda_beat_pop_k61_offline` (1 `30400-K61-601` BeAT POP eSP row handled via `container_editors` `honda-keihin-k61`), `honda_keihin_h8c_offline` (7 `38770-KPP/KYJ/KYT/KYL/KWW-*` H8/300H rows handled via `container_editors` `honda-keihin-h8c`), `honda_keihin_m16c_offline` (30 M16C/R8C rows handled via `container_editors` `honda-keihin-m16c`) |
| Husqvarna | 3 | 1 | 6 | `edit` — `mbc1` (the bundled MBC1 definition names the Nuda 900, which the catalog did not list until 2026-12-11)<br>`definition` — `continental_m3c_tpi_offline`, `ktm_keihin_offline` (handled via `container_editors`) |
| Indian | 1 | 0 | 1 | `definition` — `indian_springfield_j1939_research` (passive J1939 broadcast decode + DTC labels only) |
| KTM | 4 | 0 | 13 | `definition` — `kmsk16_kline_research`, `continental_m3c_tpi_offline`, `ktm_keihin_offline`, `ktm_1390_can_research` (the two offline profiles are handled via `container_editors`; `ktm_1390_can_research` is passive CAN decode only) |
| Kawasaki | 9 | 0 | 47 | `definition` — `kawasaki_versys650_2012`, `kawasaki_er6n_2006`, `kawasaki_kds3_can_research`, `kawasaki_kds_generic_research`, `kawasaki_kds_research`, `kawasaki_ninja650_2023_2026`, `kawasaki_ninja7_hybrid`, `kawasaki_z650_2023_2026`, `kawasaki_zx6r_636_2024_2026` |
| Malaguti | 1 | 1 | 2 | **flash** — `miug3` (the bundled XTM 125 definition names a model the catalog did not list until 2026-12-11) |
| Mash | 1 | 0 | 1 | `definition` — `delphi_mt05_kline_research` (handled via `container_editors` `delphi-mt05-2`) |
| Moto Guzzi | 10 | 8 | 82 | **flash** — `5am`, `7sm`, `miug3`, `15rc`, `15m`<br>`edit` — `16m`, `p8`, `p7`<br>`definition` — `miug4`, `11mp` |
| Moto Morini | 1 | 1 | 6 | **flash** — `5am` |
| Piaggio | 3 | 3 | 10 | **flash** — `miug3`, `15p`, `miu1` (the MIU1 byte sum was recovered on 2026-12-09) |
| Royal Enfield | 1 | 0 | 3 | `definition` — `generic_obd_can_11bit` |
| Scomadi | 1 | 1 | 1 | **flash** — `miug3` (row moved off `miu1` on 2026-12-11: the MIU1 file the old note named is not in the mirror) |
| Sur-Ron | 1 | 0 | 1 | `definition` — `surron_light_bee_rs485_research` (offline RS485 hex-log parser only) |
| Suzuki | 11 | 0 | 20 | `checksum` — `suzuki_sds_gsxr_research` (GSX-R1000 32990-48L00 only)<br>`definition` — `suzuki_gsxr1000_2004`, `suzuki_sv650_2003`, `suzuki_sv650ak7_2007`, `suzuki_dl650_2017_research`, `suzuki_gsxr600_2011`, `suzuki_sds_generic_research`, `suzuki_hayabusa_gen2_research`, `suzuki_denso_sh_offline`, `suzuki_denso_m32r_offline`, `suzuki_denso_rh850_offline` (the three offline Denso profiles are handled via `container_editors`) |
| Triumph | 5 | 0 | 18 | `definition` — `triumph_bonneville_865_2009`, `triumph_can_research`, `triumph_daytona_675_2012`, `triumph_keihin_offline`, `sagem_mc_offline` (the two offline TuneECU profiles are handled via `container_editors`) |
| Vespa | 2 | 1 | 6 | **flash** — `miug3`<br>`definition` — `miu1` |
| Yamaha | 4 | 0 | 25 | **flash** — `yamaha_kline_research` (offline tables for Aerox 155 only)<br>`definition` — `yamaha_denso_rh850_offline` (handled via `container_editors` `yamaha-denso-rh850`), `yamaha_cp3_can_research`, `yamaha_r9_can_research` (passive CAN broadcast decode only) |
| Zero Motorcycles | 2 | 0 | 2 | `definition` — `zero_can_research`, `zero_sr_battery_can_research` (passive CAN broadcast decode only) |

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
