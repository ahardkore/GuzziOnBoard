# Documentation index

GuzziOnBoard's docs fall into four current guides plus the dated research
snapshots at the end. Start with the first group.

## 1. Start here

| Guide | Read it for |
| --- | --- |
| [README](../README.md) | What the project is, what it refuses to do, how to run it |
| [Architecture](ARCHITECTURE.md) | How the layers fit together, and where the trust boundaries are |
| [User workflows](USER_WORKFLOWS.md) | What a session actually looks like |
| [HTTP API](API.md) | Every route, its handler and the error contract |
| [Desktop application](DESKTOP.md) | The installed app: window, exports, self-test, logs |
| [Troubleshooting](TROUBLESHOOTING.md) | Symptom first: the page is blank, a 403, a missing session |

## 2. Safety and evidence

| Guide | Read it for |
| --- | --- |
| [5AM completion ledger](5AM_COMPLETION.md) | Implemented flash workflow, remaining source-evidence blockers and exact source receipts |
| [Moto Guzzi completeness audit](MOTO_GUZZI_COMPLETENESS.md) | Per-family status across all 10 Moto Guzzi ECUs, gaps closed, rejected external leads and remaining blockers |
| [Kawasaki completeness audit](KAWASAKI_COMPLETENESS.md) | Per-profile status across all 9 Kawasaki ECUs, gaps closed, rejected external leads and remaining blockers |
| [Source-backed tuning authorization](SOURCE_BACKED_TUNING.md) | Which reviewed source paths can authorize hardware writing without a local bench prerequisite |
| [Programming](PROGRAMMING.md) | What is enabled, what is blocked, and the acknowledgements in between |
| [Physical write policy](PHYSICAL_WRITE_POLICY.md) | Standing policy governing when physical ECU writes may be enabled or refused |
| [Physical validation](PHYSICAL_VALIDATION.md) | What counts as evidence, and what a validation record must contain |
| [Checksum & decoder evidence](CHECKSUM_AND_DECODER_EVIDENCE.md) | Sources and pins behind each decoder |
| [Biketune patch integration](BIKETUNE_PATCH_INTEGRATION.md) | Imported research limitations, corrections, and offline frame comparison |
| [When a checksum does not exist](IN_IMAGE_CHECKSUM_ABSENCE.md) | "Nothing certifies the result" covers two different facts about the hardware, and how one of them is established |
| [Prior art](PRIOR_ART.md) | What this project learned from, and what it did not copy |
| [DynoAI and uploads](DYNOAI_AND_UPLOADS.md) | Why research binaries are in the repository and never served |
| [ECU number research](ECU_NUMBER_RESEARCH.md) | Part, hardware and software identifiers, with attribution |

## 3. Protocols and hardware

| Guide | Read it for |
| --- | --- |
| [Protocol notes](PROTOCOL_NOTES.md) | The KWP2000 / K-Line / CAN behaviour per family |
| [Handshake protocols](HANDSHAKE_PROTOCOLS.md) | Slow-init and fast-init, and where each is used |
| [KMSK16 on K-Line](KMSK16_KLINE.md) · [Brand tools](BRAND_TOOLS.md) | Brand-specific decoders |
| [Intrepid hardware](INTREPID_HARDWARE.md) · [J2534 and projects](J2534_AND_PROJECTS.md) | Adapter support and its licensing |
| [7SM workflow](7SM_WORKFLOW.md) · [Harley tuning](HARLEY_TUNING.md) | The two most-developed families |
| [Catalog schema](CATALOG_SCHEMA.md) | The JSON a contributor edits to add a motorcycle |
| [Session files](SESSION_FILES.md) | The recording format, and what a torn file does |

## 4. Maps, tools and research

| Guide | Read it for |
| --- | --- |
| [XDF library](XDF_LIBRARY.md) · [TunerPro XDF gaps](TUNERPRO_GAPS.md) · [TunerPro RE agent prompt](TUNERPRO_RE_PROMPT.md) · [Checksum plugins](CHECKSUM_PLUGINS.md) | Calibration definitions, what the format surface we cover, the remaining TunerPro questions with an execution prompt, and the plugin contract |
| [PowerTRONIC .cdat editor](POWERTRONIC_CDAT.md) | Local aftermarket file editing, inspection CLI/API, X440/X440X scope and limitations |
| [aRacer RC X-series `.amx`/`.asx` editor](ARACER_AMX_OFFLINE.md) | Clean-room offline verifier, inspector, differ, and span-preserving editor (`aracer-amx`) for 7 aRacer RC X platforms (`AMX`/`ASX`/`AMX2`/`ASX2`/`A4X`/`AZR`/`SXS`/`AMG`/`AM6`), user-keyed AES-128-CBC (no keys bundled), optional `ControlFile`/`ScaleData` XML |
| [FarDriver compact `.heb` editor](FARDRIVER_HEB_OFFLINE.md) | Clean-room offline verifier, inspector, differ, and bounded editor (`fardriver-heb`) for Nanjing FarDriver 696-byte compact `.heb` backups (245 fields, `HA80` default gate, factory-clamped currents/speeds, serial/binding redaction, `0xB9` digest left untouched) |
| [VOTOL EM-series `.ini` editor](VOTOL_EM_INI_OFFLINE.md) | Clean-room offline verifier, inspector, differ, and byte-preserving editor (`votol-ini`) for VOTOL/SiAECOSYS EM-series 119-line `.ini` backups (7 × 17 bytes, 77 fields / 55 editable, 16 read-only GPIO ports, offline 24-byte `EM_V60` XOR-frame helpers) |
| [VESC Tool XML editor](VESC_XML_OFFLINE.md) | Clean-room offline verifier, inspector, differ, and span-preserving editor (`vesc-xml`) for VESC Tool `<MCConfiguration>` / `<APPConfiguration>` XML exports (optional `parameters_{mc,app}conf.xml` schema & factory clamp, `vescinterface.cpp` safety invariants, offline CRC-16/XMODEM framing helpers) |
| [TunerStudio `.msq` editor](TUNERSTUDIO_MSQ_OFFLINE.md) | Clean-room offline verifier, inspector, differ, and span-preserving editor (`tunerstudio-msq`) for MicroSquirt, MegaSquirt, Speeduino, and rusEFI `.msq` XML tune files (optional `.ini` signature/bounds check, UTF-8 & ISO-8859-1 preserving) |
| [Bazzaz Z-Fi `.zfm1` editor](BAZZAZ_ZFM_OFFLINE.md) | Clean-room offline verifier, inspector, differ, and bounded editor (`bazzaz-zfm`) for 516-byte Bazzaz Z-Fi `.zfm1` fuel maps (36 RPM × 12 TPS signed `int8` `%`, 27-byte ASCII label, outlier checks, no in-file checksum) |
| [CANopen CiA 306 `.dcf` editor](CANOPEN_DCF_OFFLINE.md) | Clean-room offline verifier, inspector, differ, and byte-span editor (`canopen-dcf`) for Sevcon Gen4 (Zero Gen 1–2, Brammo/Victory, MotoStudent), Curtis, and CiA 306 `.dcf` files (`;SEVCONFIELD` scaling/units/enums, two's-complement signed hex, no in-file checksum) |
| [ECUMaster EMU Black XML editor](EMUBLACK_XML_OFFLINE.md) | Clean-room offline verifier, inspector, differ, span-preserving editor, and `.emubt` exporter (`emublack-xml`) for plaintext `.emub` (v2), `.xml.emub3` (v3 XML export), and `.emubt` files (sign-magnitude hex, encrypted binary `.emub3` ZIP refused) |
| [MaxxECU `.MaxxECU-save` editor](MAXXECU_SAVE_OFFLINE.md) | Clean-room offline verifier, inspector, differ, and span-preserving editor (`maxxecu-save`) for plaintext MaxxECU MTune `.MaxxECU-save` XML files (UTF-16-decl/UTF-8-body preserving, scalars/vectors/1D-2D `DynamicTable`s, 4D kept read-only) |
| [Triumph Keihin TuneECU .hex](TRIUMPH_KEIHIN_HEX.md) | Offline container codec, `ValidMod` + 4-point checksum repair (543/545 IDs), table/scalar editing, XDF export, and limits |
| [Continental M3C TPI (250/300)](M3C_TPI_OFFLINE.md) | Gated offline 256 KiB `.bin` editor for 8 verified 2020–2023 TPI IDs (5 maps), CRC-16/MODBUS repair, XDF export, and limits |
| [Suzuki Denso M32R (1 MiB)](SUZUKI_DENSO_M32R.md) | Offline descriptor-backed editor for Hayabusa Gen 2 / B-King / GSX-R K7–L1+ (24 ECU IDs), `0x5AA5` checksum repair, XDF export, and limits |
| [Suzuki Denso SH (256 KiB)](SUZUKI_DENSO_SH.md) | Offline descriptor-backed editor for Hayabusa Gen 1 2002–2007 (`BB34BB51` EU / `BB34BB35` US, 49 maps + 14 scalars) and GSX-R1000 K5/K6 (`D47ASE02`, 61 maps + 10 scalars), `0x3FFF8` `0x5AA5` checksum repair, XDF export, and limits |
| [Suzuki Denso RH850 (2 MiB)](SUZUKI_DENSO_RH850.md) | Offline descriptor-backed editor for Hayabusa Gen 3 (all 8 IDs `5JCZSJ00`/`10`/`20`/`30`/`40`/`A0`/`B0`/`NC0`, 43 active maps + 8 rev limiters), Field 1 CRC-16 + Field 3 sum32le/be checksum repair (`8J16ST*` GSX-R1000/R M7 editable: 43 maps + 22 scalars, `0x1FFED4` CVN untouched), XDF export, and limits |
| [Yamaha Denso RH850 (1 MiB padded)](YAMAHA_DENSO_RH850.md) | Offline inline-header editor for Aerox 155 VVA Connected (`BBP-H594A-01` `3X30Y051` / `BBP-H594A-11` `3X30Y061`, 10 candidate maps + 70 read-only headers), `0xBFBFC` `sum32be == 0x5AA55AA5` repair (read-only PBL zero-sum), XDF export, and limits |
| [Honda Shindengen ACG (256/384 KiB)](HONDA_SHINDENGEN.md) | Offline checksum verifier/repairer (`sum32le == 0`, unique LE32 slot anchor, read-only bootloader) and bounded `mov imm32`-verified editor for 6 `30400-*` dumps (BeAT `K1A-N01`/`N11`/`N12`, PCX 150 `K97G-N01`/`N31`, Vario 125 `K60R-B71`), XDF export, and limits |
| [Honda Keihin CBR250RR K64 (1 MiB)](HONDA_KEIHIN_K64.md) | Clean-room offline verifier/editor (`honda-keihin-k64`) and TunerPro 1.60 XDF exporter for MC51 `38770-K64-N01` (`K64A208`, 52 entries), `N04` (`K64A209`, 52 entries), and `ND1` (`K64J108`, 54 entries); independent boot sum + `honda_keihin` repair; refuses `K64FR04` (`R02`) |
| [Honda Keihin CBR1000RR SC77 MKF (1 MiB)](HONDA_KEIHIN_MKF.md) | Clean-room offline verifier/editor (`honda-keihin-mkf`) and TunerPro 1.60 XDF exporter for SC77 `38770-MKF-D43` (`MKFA20A`), `L13` (`MKFA20A`), `MKFA-D72` (`MKFA209`, 143 entries each), and `TK2` (`MKFG104`, 149 entries); keyed by `(sw_id, ecm_id)`; independent boot sum + `honda_keihin` repair `@0xFFFF8` |
| [Honda Keihin VFR1200F SC63 MGE (1 MiB)](HONDA_KEIHIN_MGE.md) | Clean-room offline verifier/editor (`honda-keihin-mge`) and TunerPro 1.60 XDF exporter for SC63 `38770-MGE-701` (`MGEA30J`), `773` (`MGEA30H`), and `D41` (`MGHF503`, 51 entries each); corrects 5 discrepancies in the bundled community XDFs; independent boot sum + `honda_keihin` repair `@0x7FFF8` |
| [Honda Keihin CBR1000RR SC59 MFL/MGP (256 KiB)](HONDA_KEIHIN_SC59.md) | Clean-room offline verifier/editor (`honda-keihin-sc59`) and TunerPro 1.60 XDF exporter for 23 verified SC59 calibrations (`mfl_r1` 13 IDs, `mfl_r2` 3 JP IDs, 60 entries each; `mgp_r1` 4 IDs, 41 entries; `mgp_r2` 3 IDs, 30 entries); keyed by `(sw_id, ecm_id)`; refuses corrupted `38770-MFL-631`; corrects 5 defects in `CBR1000RR_2012_US.xdf`; independent boot sum (`0x4000`/`0x6000`) + `honda_keihin` repair `@0x3FFF8` |
| [Honda Keihin CBR1000RR SC57 MEL (256 KiB)](HONDA_KEIHIN_SC57.md) | Clean-room offline verifier/editor (`honda-keihin-sc57`) and TunerPro 1.60 XDF exporter for 9 verified SC57 calibrations (`mel_0405` 5 IDs, 70 entries `MS0`+`MS1`, `@0x3FFFC` `tail-end-4-ff`; `mel_0607` 4 clean IDs, 62 entries `MS0`+`MS1`, `@0x3FFF8` `tail-end-8-aaaa`); keyed by `(sw_id, ecm_id)`; refuses corrupted `38770-MEL-A21` (`e2e19d25...`); corrects 6 defects in `38770-MEL.xdf` / `CBR1000RR_MEL_gob.xdf`; read-only `[0,0x4000)` boot + `honda_keihin` repair |
| [Honda Keihin CBR600RR PC37/PC40/HRC (256 KiB)](HONDA_KEIHIN_CBR600RR.md) | Clean-room offline verifier/editor (`honda-keihin-cbr600rr`) and TunerPro 1.60 XDF exporter for 9 verified CBR600RR calibrations across 5 layouts (`mee_0304` 2 IDs, 64 entries, `@0x3FFE0` `tail-end-32-ff`, bypass `@0x21004`; `mee_0506` 1 ID, 68 entries, dual TPS banks, `@0x3FFFC` `tail-end-4-ff`; `mfj` 3 IDs, 62 entries, `@0x3FFF8` `tail-end-8-aaaa`; `mjc` 2 IDs, 43 entries, shared `u16be` ign, `@0x3FFF8` `tail-end-8-ff`; `n1a` 1 ID `38770-N1A-D11` HRC, 37 entries / 33 tables + 4 consts, `@0x3FFF8` `tail-end-8-ff`); keyed by `(sw_id, ecm_id)`; read-only boot + `honda_keihin` repair |
| [Honda Keihin CB650/CBR650 MJE/MKN (256/512 KiB)](HONDA_KEIHIN_CB650.md) | Clean-room offline verifier/editor (`honda-keihin-cb650`) and TunerPro 1.60 XDF exporter for 7 verified MPC560x PowerPC VLE calibrations (30 entries each: `mje_256` 5 IDs `MJEA204` `D41/G12/G52/T15/T52`, 256 KiB `@0x3FFF8`; `mje_512` 1 ID `MJEL107` `TB1`, 512 KiB `@0x7FFF8`; `mkn_512` 1 ID `MKNA20B` `T11`, 512 KiB `@0x7FFF8`, 13k RPM); keyed by `(size, sw_id, ecm_id)`; read-only 32 KiB boot + `honda_keihin` repair |
| [Honda Keihin CB500/CBR500 MGZ/MJW (256 KiB)](HONDA_KEIHIN_CB500.md) | Clean-room offline verifier/editor (`honda-keihin-cb500`) and TunerPro 1.60 XDF exporter for 9 verified MPC560x PowerPC VLE calibrations (21 active parallel-twin entries each, dead cyl 3/4 slots excluded: `mgz` 4 IDs `MGZA401` `A03/C02/C03/D02`; `mjw_r1` 3 IDs `MJWA20B` `D51/D91/T11`; `mjw_r2` 2 IDs `MJWA301` `AQ1/DR1`); corrects 6 audited defects in bundled `38770-{MGZ,MJW}.xdf` / `CB500_{MGZ_A03,MJW}_gob.xdf`; read-only 32 KiB boot + `honda_keihin` repair `@0x3FFF8` |
| [Honda Keihin CB1000R SC60 MFN (256 KiB)](HONDA_KEIHIN_MFN.md) | Clean-room offline verifier/editor (`honda-keihin-mfn`) and TunerPro 1.60 XDF exporter for 2 verified M32R calibrations (`38770-MFN-D01` EU full power & `38770-MFN-F01` FR 78 kW, `MFNA108`, 25 active `MS0` entries each; unreachable `MS1` read-only); read-only 16 KiB boot + `honda_keihin` `tail-end-8-aaaa` repair `@0x3FFF8` |
| [Honda Keihin CB600F/CBR600F PC41 MGM (256 KiB)](HONDA_KEIHIN_MGM.md) | Clean-room offline verifier/editor (`honda-keihin-mgm`) and TunerPro 1.60 XDF exporter for `38770-MGM-D11` (`MGMF101`, 2011–2013 PC41, 42 active entries: 21 `MS0` + 21 `MS1`, GPIO `0x800700` bit 4 active switching, `cyl14`/`cyl23` wasted-spark ign, top-speed/VSS-fault RPM cuts); read-only 16 KiB boot + `honda_keihin` `tail-end-8-aaaa` repair `@0x3FFF8` |
| [Honda Keihin CBF1000F SC64 MGJ (256 KiB)](HONDA_KEIHIN_MGJ.md) | Clean-room offline verifier/editor (`honda-keihin-mgj`) and TunerPro 1.60 XDF exporter for `38770-MGJ-D02` (`MGJA206`, 2010–2016 SC64, 25 active entries, single direct-addressed map set, no `MS1`, neutral/main rev limiters + ign-cut offset); read-only 16 KiB boot + `honda_keihin` `tail-end-8-aaaa` repair `@0x3FFF8` |
| [Honda Keihin CRF450R PE05 MEN (256 KiB)](HONDA_KEIHIN_MEN.md) | Clean-room offline verifier/editor (`honda-keihin-men`) and TunerPro 1.60 XDF exporter for `38770-MEN-E21` (`MENL405 `, 2009 PE05, 256 KiB half-populated M32R / upper 128 KiB `0xFF`, 8 active `MS0` entries; unreachable `MS1` read-only); 3-region split checksum (read-only `[0,0x4000)` boot & `[0x04000,0x0D000)` code + `honda_keihin` `half-tail-end-6-aaaa` repair `@0x1FFFA`); refuses `38770-EKCJ-J000` |
| [Honda Keihin X-ADV 750 RC95 MKH (512 KiB)](HONDA_KEIHIN_MKH.md) | Clean-room offline verifier/editor (`honda-keihin-mkh`) and TunerPro 1.60 XDF exporter for `38770-MKH-D42` (`MKHF204\x00`, 2018–2019 RC95 35 kW, 512 KiB MPC560x PowerPC VLE, 21 active parallel-twin `u16be` entries: 4 fuel, `ign_fallback`, 2 `ign_aux`, 6 `ign_bank_{lo,mid,hi}`, 6 `ign_ceiling_gear1..6`, `rev_limit_main`, `rev_limit_ign_offset`); read-only 32 KiB boot + `honda_keihin` `tail-end-8-ff` repair `@0x7FFF8` |
| [Honda Keihin VFR800F RC79 MJM (512 KiB)](HONDA_KEIHIN_MJM.md) | Clean-room offline verifier/editor (`honda-keihin-mjm`) and TunerPro 1.60 XDF exporter for `38770-MJM-D14` (`MJMA307\x00`, ECMID `01017A0103`, 2014–2016 RC79, 512 KiB MPC560x PowerPC VLE, 50 V4 VTEC `u16be` entries on `35x25` axes); read-only 32 KiB boot + `honda_keihin` `tail-end-8-ff` repair `@0x7FFF8` |
| [Honda Keihin BeAT POP eSP K61 (256 KiB)](HONDA_KEIHIN_K61.md) | Clean-room offline verifier/editor (`honda-keihin-k61`) and TunerPro 1.60 XDF exporter for `30400-K61-601` (`K61A601 `, 2017–2022, 256 KiB MPC560x PowerPC VLE, 7 `u16be` entries on `29x25` axes); read-only 32 KiB boot + `honda_keihin` `tail-end-8-ff` repair `@0x3FFF8` |
| [Honda Keihin Small-Bike H8/300H (56 KiB)](HONDA_KEIHIN_H8C.md) | Clean-room offline verifier/editor (`honda-keihin-h8c`) and TunerPro 1.60 XDF exporter for 7 verified 56 KiB Renesas H8/300H calibrations across 6 SW-IDs / 2 layouts (`KPP-602/N02/T03`, `KYJ-922`, `KYT-901`, `KYL-T01`, `KWW-601`); `honda_keihin` legacy `m16c-cal-tail-0xdfef`/`0x7fef` repair |
| [Honda Keihin Small-Bike M16C/R8C (48/64/96 KiB)](HONDA_KEIHIN_M16C.md) | Clean-room offline verifier/editor (`honda-keihin-m16c`) and TunerPro 1.60 XDF exporter for 30 verified 48/64/96 KiB Renesas M16C/R8C calibrations across 15 SW-IDs / 8 layouts (`KWWM30B/30D/404`, `K03S10A/203/301`, `K1MA101`, `K28J103`, `K45N101`, `K58M101`, `K73K101`, `K76L102`, `K0FA103`, `K26P102`, `K94A102`); read-only 8 KiB boot + `honda_keihin` repair |
| [Harley-Davidson Delphi CAN/J1850 & Centurion `.ori`](HARLEY_DELPHI_OFFLINE.md) | Offline per-block `u16be` checksum verifier/repairer (`harley_delphi`, 25/25 blocks across 9 external CAN/J1850/early-J1850 files), privacy-safe Centurion `.ori` decoder/repacker/raw extractor, bounded editor for CAN `cal_version` 617/621 and J1850 `9`/`105`/`127`/`141`, XDF export, and limits |
| [KTM Keihin TuneECU .hex](KTM_KEIHIN_HEX.md) | Offline container editor for LC8 990/1190 RC8, LC4 690 FI & EP, and HV16 (37 `mType` IDs), `cal_end - 2` + trailer checksum repair, XDF export, and limits |
| [Sagem MC1000/MC2000 TuneECU .hex](SAGEM_TUNEECU_HEX.md) | Offline container editor for Triumph triples/fours, Aprilia ETV/RST1000, and Benelli Tornado Tre 900 (100 `mType` IDs), `p6`-seeded `header[14:16]` + trailer checksum repair, XDF export, and limits |
| [Delphi MT05.2 (256 KiB XC164CS)](DELPHI_MT05_2_OFFLINE.md) | Offline 3-block checksum verifier/cal-only repairer for 256 KiB XC164CS `.bin` dumps, gated 10-table editor for `ht007r1504` / `D000101` (Mash Black Seven 125), XDF export, and limits |
| [CFMoto research coverage](CFMOTO.md) | Offline Bosch MSE6.0 checksum (`bosch_mse6`, 250NK/450SR caveat), 450MT / Ibex 450 passive 500 kbit/s CAN broadcast decoder (`cfmoto_450mt_can`), read-only UDS module IDs & CLU/ABS DTC labels, and unverified family notes |
| [Walbro ECUA-1 (Benelli) TuneECU .hex](WALBRO_ECUA_TUNEECU_HEX.md) | Offline container editor for Benelli TnT/Tornado/Tre-K/R160 1130 (dual-map) and 899 (single-map, 34 `mType` IDs total), dual `u32le` trailer repair + reported `0x1FFFE` flash sum, XDF export, and limits |
| [Tuning gaps by motorcycle and ECU family](TUNING_GAPS_BY_FAMILY.md) | Catalog-wide research inventory, shared blockers and evidence priorities |
| [Tuning per motorcycle](TUNING_PER_MOTORCYCLE.md) | What is editable per make today, which stage blocks a flash, the guided workflow, and the scriptable bench |
| [Denso dumps to definitions](DENSO_DUMP_TO_DEFINITION.md) | The descriptor table as the one place a Denso calibration names its own tables, what a draft from it can and cannot say, and what two images of one ECU prove |
| [Kawasaki ECU families](KAWASAKI_ECU_FAMILIES.md) | Why one part-number prefix is not one ECU: the six families, the Denso dump reader, and what each family can and cannot do |
| [Auditing a definition](XDF_AUDIT.md) | What a third-party definition can be checked against before anyone edits a calibration with it, and why "it parses" is not evidence |
| [Recommendation packages](RECOMMENDATION_PACKAGES.md) | The evidence format a map change must carry |
| [Protocol updates](PROTOCOL_UPDATES.md) · [Hosted read sharing](HOSTED_READ_SHARING.md) · [Cloudflare deployment](CLOUDFLARE_DEPLOYMENT.md) | The signed-update and opt-in sharing paths |
| [Offline toolkit](OFFLINE_TOOLKIT.md) · [Format tools](FORMAT_TOOLS.md) · [Bench calculators](BENCH_CALCULATORS.md) | Tools that never touch a motorcycle |
| [Help module](HELP_MODULE.md) | The in-app help content and how it is tested |
| [Front end](FRONTEND.md) | The page without a build step: markers, headers, token, caching |
| [Workshop reference tools](WORKSHOP_REFERENCE_TOOLS.md) | The external tools each utility was checked against |
| [External motorcycle research](EXTERNAL_MOTORCYCLE_RESEARCH.md) | The source review behind the cross-brand coverage |
| [Tool expansion research](TOOL_EXPANSION_RESEARCH.md) | Candidate tools, brand by brand |
| [Reverse engineering targets](REVERSE_ENGINEERING_TARGETS.md) | What is left to reverse engineer, what it would unlock, and what is a wall |
| [Four-patch integration audit](LAST_FOUR_PATCH_AUDIT.md) | What was integrated, workflow boundaries and remaining blockers |
| [Marelli research integration](MARELLI_RESEARCH_INTEGRATION.md) | Offline research tools, evidence scope and remaining limitations |
| [GuzziDiag binary analysis](GUZZIDIAG_BINARY_ANALYSIS.md) | The closed writers read: every family's checksum algorithm, per family, with addresses |
| [GuzziDiag V0.61 K-Line research](research/guzzidiag-v061/README.md) | Offline static-analysis notes, uncertainty boundaries and synthetic tests; no hardware driver |
| [NLK offline research](NLK_OFFLINE_RESEARCH.md) | Bounded offline static-CIL models for `ECU Pro 9.2.exe` (9.2.1.1), V9/V11 notes and limits; no transport or writer |
| [Honda VFR research](HONDA_VFR_RESEARCH.md) | Source-scoped reads and what remains unimplemented |
| [Buell DDFI research](BUELL_DDFI_RESEARCH.md) | The Delphi-derived Buell path |
| [Vendor tool gap analysis](REXXER_PWG_GAP.md) | What opening Rexxer, TunerPro and EcmSpy changed here, and the parts that measured zero |
| [Rexxer PWG III](REXXER_PWG_RESEARCH.md) | What the Rexxer installer ships: the measured 83-getter `PWGChecksum.dll` census (including the Marelli `iaw7SM`/`iaw5SM` entries), the remote Alientech seed/key, and the out-of-payload `Cktrl.dll` |
| [BikeStudio reference](BIKESTUDIO_REFERENCE.md) · [ECUbus Pro research](ECUBUS_PRO_RESEARCH.md) · [rusEFI and Power Vision](RUSEFI_AND_POWERVISION_RESEARCH.md) | Third-party tool references and their limits |
| [Atlas-inspired workspace](ATLAS_INSPIRED_WORKSPACE.md) | Where the workspace layout came from |

## Research snapshots (dated, do not treat as current)

[Audit, 2026-10-07](AUDIT-2026-10-07.md) · [Capture search, 2026-11-03](CAPTURE_SEARCH_2026-11-03.md) · [ECU protocol sweep, 2026-11-04](ECU_PROTOCOL_SWEEP_2026-11-04.md) · [Source re-audit](SOURCE_CODE_REAUDIT.md)

These record what was known on a date. Where a snapshot and the code disagree,
the code and its tests are current; the snapshot explains why a decision was
made, not what the app does today. Anything still load-bearing has been folded
into one of the guides above.

[Capability parity](CAPABILITY_PARITY.md) is a live table rather than a
snapshot: it is meant to be updated as capabilities move.

## REA research snapshots and integration

These are bounded research snapshots imported from the pinned REA evidence
archive in [experiments/tuning-installers](../experiments/tuning-installers/README.md);
the code and its tests are current, the snapshots are not. They record what was
known on a date, do not authorize physical programming, and do not promote
unknown MCU, integrity or recovery semantics.

The one part that is application behaviour rather than a snapshot is the
[REA Buell integration handoff](REA_BUELL_INTEGRATION.md): declared-dimension
map decoding for B3R3D/BUE3D, explicit-vs-header import identity checks, and the
shared Python/browser zero-decimal precision fix, each pinned by regressions.

### Buell / Delphi DDFI

- [Buell DDFI research](BUELL_DDFI_RESEARCH.md) — the Delphi-derived Buell path,
  the frame and EEPROM layout the decoders implement.
- [Capture repository search](BUELL_CAPTURE_REPOSITORY_SEARCH.md) — the public
  same-bike EEPROM pair, its hashes, and the limits of third-party captures.
- [Archive findings](TUNING_BUELL_ARCHIVE_FINDINGS.md) · [Archive readback](TUNING_BUELL_ARCHIVE_READBACK.md) — what the pinned installer's own archive path does.
- [Definition findings](TUNING_BUELL_DEFINITION_FINDINGS.md) · [Layout findings](TUNING_BUELL_LAYOUT_FINDINGS.md) — the `eeoffsets` declarations and what they actually own.
- [Map findings](TUNING_BUELL_MAP_FINDINGS.md) · [Axis resolution](TUNING_BUELL_AXIS_RESOLUTION.md) — map population, row padding and axis linkage.
- [Import findings](TUNING_BUELL_IMPORT_FINDINGS.md) · [Compatibility](TUNING_BUELL_COMPATIBILITY.md) — import identity and cross-tool compatibility.
- [Capture replay](TUNING_BUELL_CAPTURE_REPLAY.md) · [Runtime findings](TUNING_BUELL_RUNTIME_FINDINGS.md) — replaying captured reads without a device.
- [Simulation findings](TUNING_BUELL_SIMULATION_FINDINGS.md) · [Database findings](TUNING_BUELL_DATABASE_FINDINGS.md) — burn diffs, and the shipped database XMLs.
- [Deep search](TUNING_BUELL_DEEP_SEARCH.md) · [Repository gaps](TUNING_BUELL_REPOSITORY_GAPS.md) — what else was looked for, and what is still missing.
- [Offline gate](TUNING_BUELL_OFFLINE_GATE.md) · [Completion status](TUNING_BUELL_COMPLETION_STATUS.md) — the reproducible checks and the current disposition.
- [Synthetic-offline approval](TUNING_SYNTHETIC_APPROVAL.md) — Buell, Honda/A01 and Marelli are approved for offline use only, with the disclaimer and the write refusal beside them.

### Honda / Keihin A01

- [Completion ledger](TUNING_A01_COMPLETION_STATUS.md) · [Offline gate](TUNING_HONDA_OFFLINE_GATE.md) — the pass criteria and how to rerun them.
- [Tuner-session RE](TUNING_A01_TUNER_SESSION_RE.md) · [Target programming](TUNING_A01_TARGET_PROGRAMMING.md) — the writer/target byte streams recovered from the pinned tools.
- [Stateful programming](TUNING_A01_STATEFUL_PROGRAMMING.md) · [Unified replay](TUNING_A01_UNIFIED_REPLAY.md) — continuous block, erase, readback and finalization runs.
- [Programming RE](TUNING_A01_PROGRAMMING_RE.md) · [Startup RE](TUNING_A01_STARTUP_RE.md) — the recovered library, entry relocation and initialization.
- [Relocated init](TUNING_A01_RELOCATED_INIT_RE.md) · [Search and prefix](TUNING_A01_SEARCH_AND_PREFIX_RE.md) — copied-RAM execution and the privileged prefix that stays unproven.
- [Host transport RE](TUNING_A01_HOST_TRANSPORT_RE.md) — the host side of the session, with its drivers still outside the model.
- [Workflow closure](TUNING_HONDA_A01_CLOSURE.md) · [Writer audit](TUNING_HONDA_WRITER_AUDIT.md) — the bounded target image slice and its reply boundaries.
- [All-cell storage](TUNING_HONDA_ALL_CELL_STORAGE.md) · [Engineering cells](TUNING_HONDA_ENGINEERING_CELLS.md) — every declared cell against raw storage.
- [Contract search](TUNING_HONDA_CONTRACT_SEARCH.md) · [Zero-precision fix](TUNING_HONDA_PRECISION_FIX.md) — attributable capture replay, and the decimals blocker that is now closed in a tested candidate.

### Marelli

- [Installer findings](TUNING_INSTALLER_FINDINGS.md) — every pinned installer and extracted payload, with method hashes and native windows.
- [15M family findings](TUNING_15M_FAMILY_FINDINGS.md) — the IAW 15M investigation and the missing Rexxer native body.
- [Offline continuation](TUNING_MARELLI_OFFLINE_CONTINUATION.md) — bounded family passes over the existing 15x checksum code.
- [Repository search](TUNING_MARELLI_REPOSITORY_SEARCH.md) — seven pinned heads and twenty verified blobs of new evidence.

### Cross-family and host tooling

- [Multifamily research](TUNING_MULTIFAMILY_RESEARCH.md) — bounded Honda, Suzuki, Kawasaki and Yamaha evidence expansion; partial coverage, not four supported families.
- [ID resolution findings](TUNING_ID_RESOLUTION_FINDINGS.md) — TunerPro ID registration and duplicate references, from the pinned `XDFEditor.dll` builds.

## Static audits (dated 2026-12-08, read-only)

These are the recorded output of the offline auditors in `scripts/` that this
project now ships, not application behaviour. Each dated document has a
machine-readable report beside it, and each report names the commit and
tracked-tree digest it was produced from. A clean report means the catalog and
source are coherent under those checks; it never means an ECU, adapter or
vehicle was validated.

- [Catalog gap closure](audits/2026-12-08-guzzionboard-catalog-gap-closure.md) · [protocol dispatch](audits/2026-12-08-guzzionboard-protocol-dispatch-audit.md) — `scripts/audit_guzzionboard_catalog.py` and `scripts/audit_guzzionboard_protocol_dispatch.py`: catalog integrity, declared-vs-dispatch protocol references.
- [Source and catalog reconciliation](audits/2026-12-08-guzzionboard-source-catalog-reconciliation.md) — `scripts/reverse_engineer_guzzionboard_sources.py` and `scripts/reconcile_guzzionboard_source_catalog.py`: an AST-only source ledger reconciled against the catalog audit.
- [Motorcycle installer inventory](audits/2026-12-08-motorcycle-installer-inventory.md) — the Inno Setup 5 reader in `scripts/extract_inno5_installer.py`, alongside the existing Inno Setup 7 reader.

## Brand public-research audits (dated 2026-12-08, research-only)

Bounded, static reviews of what public sources support per brand, each with the
receipts, the offline analyzers that implement the mechanics, and an explicit
list of what is *not* established. Nothing here enables a physical read, write
or recovery path.

What this means for editing is summarised in
[tuning per motorcycle](TUNING_PER_MOTORCYCLE.md); the audits are the reason seven
makes still have no definition.

- [Harley Delphi](audits/2026-12-08-harley-delphi-public-research.md) · [REA Harley reference analysis](audits/2026-12-08-rea-harley-reference-analysis.md) — with `scripts/inspect_harley_delphi.py`, the passive `scripts/analyze_harley_j1850.py` log analyzer, `scripts/analyze_harley_uds_capture.py` and `scripts/build_harley_evidence_manifest.py`.
- [Kawasaki](audits/2026-12-08-kawasaki-public-research.md) — with the invented-fixture lab in `scripts/synthetic_kawasaki_lab.py` and the read-only `scripts/analyze_kawasaki_capture.py`.
- [Buell DDFI/EBR](audits/2026-12-08-buell-ddfi-public-research.md) · [Ducati](audits/2026-12-08-ducati-public-research.md) · [Yamaha](audits/2026-12-08-yamaha-public-research.md) · [Moto Guzzi / Magneti Marelli](audits/2026-12-08-moto-guzzi-marelli-public-research.md) — source review only; these add no new protocol lane.

## Proposals (open, not implemented)

- [Harley Delphi target-evidence intake](proposals/harley-delphi-target-intake.md) — the provenance form a Harley submission must carry before it is evaluated.
- [Harley Delphi J1850 research draft](proposals/harley-delphi-j1850-research.md) — the draft that the dated Harley audit above supersedes; kept as a proposal because it is not enabled in the product.

The `scripts/test_*.py` modules beside the auditors are their standard-library
regression suite; `python3 -m unittest discover -s scripts -p 'test_*.py'` runs
them, and CI runs the same command.

## Latest audit

- [2026-12-16 missing-bikes research sweep](audits/2026-12-16-missing-bikes-research.md): 0-row catalog/decoder backlog closure (`Energica`, `Indian`, `Zero Motorcycles`, `Sur-Ron`, `Tiger 1200`, `YZF-R9`), new offline decoders (`bmw_r1200gs_k25_can`, `ktm_1390_can`, `yamaha_cp3_can`, `surron_light_bee_rs485`), `cool-eva` / `indian-thunderstroke-canbus` refreshes, 418 DTC labels, and deferred/rejected leads.
- [2026-12-14 code and tuning-research audit](audits/2026-12-14-tuning-code-research-audit.md): confirmed defects, fixes, immutable source pins and exact-target advancement priorities.
