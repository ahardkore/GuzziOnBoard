# External motorcycle and calibration research

Reviewed 2026-10-28. These sources are useful references, not evidence that a
Moto Guzzi ECU supports a particular service, memory layout or checksum. Code,
calibration data, images and firmware can have different rights; a public file
is not automatically licensed for redistribution. Links are research leads,
not endorsements or safety approvals.

Standing License policy: a source is treated as open for use and modification whether or not a license is stated; if an author later advises that a source is not open, the affected material can be modified or removed at that point.

| Source and inspected revision | What is useful here | Limitations / disposition |
|---|---|---|
| [motorcycle-service-db](https://github.com/ramblenride/motorcycle-service-db), `3d21b582720e18c9f80e254bfdaf3875cf443990` | CC BY-SA service data and a JSON service-template shape. The independently written worksheet can review user-selected templates and calculate from documented service anchors. | Five unchanged templates for Honda, KTM, Royal Enfield and Suzuki are bundled with CC BY-SA attribution. Yamaha was excluded due to a conflicting model label and description. Verify model, year, market, initial and severe-use rules in the applicable manual. See `web/service-templates/README.md`. |
| [OpenRaceTelemetry](https://github.com/brendisurfs/OpenRaceTelemetry), `3daf1322dee956f77bdd838978c5d5b962572dec` | GPL-3.0 motorcycle telemetry project and a direction for possible GPS/IMU workflows. GuzziOnBoard already provides an independently implemented read-only live timeline. | Upstream firmware and desktop UI are incomplete, with hardware functions marked TODO. No firmware, telemetry hardware driver, sensor math, or code imported or claimed to be working with GuzziOnBoard. |
| [manual-rag-assistant](https://github.com/SRodriguezSpina/manual-rag-assistant), `972b8c7c2db28aea6018d367489caf14c07f6cc9` | MIT-licensed, source-attributed manual-excerpt search workflow informed the independent local text search and service arithmetic. | Upstream uses a Kotlin MCP server, local embedding models, and separate copyrighted PDFs; none are bundled or ported. Our tool only searches user-supplied text literally, without AI, PDF extraction, or page validation. |
| [motorcycle-canbus-info](https://github.com/talss89/motorcycle-canbus-info), `b65a4a8d58bbf60c6d9bf5823d1df5a0f4d4cccc` | MIT-licensed, incomplete sniffing notes for the 2017–2021 Triumph Tiger 1200 Gen 3, including switch and TPMS observations. The general research workflow informed the independent raw-byte summary in CAN discovery. | Triumph observations are not Guzzi protocol evidence; parts are explicitly uncertain and the pressure-change status descriptions conflict. No IDs, signal definitions, commands or code were imported. |
| [DucatiPanigaleCanBus](https://github.com/renatobo/DucatiPanigaleCanBus), `03e7127c69ee3398c03076352ac93bbd3f795ce2` | MIT-licensed source for selected Mitsubishi Ducati CAN broadcasts. Adapted as an **opt-in offline** decoder, retaining raw frames; upstream credits and MIT notice are in `LICENSES/DucatiPanigaleCanBus-MIT.txt`. | Upstream names specific Ducati models. No automatic vehicle detection, live capture, transmission or Guzzi compatibility. The adaptation reports below-zero temperatures as signed integers rather than allowing unsigned wrap. Test vectors are synthetic; interpretation is not independently bike-validated. |
| [moto-service-tool](https://github.com/slava-fm/moto-service-tool), `ac39e456fdc9e93c1a0c64c426c8b6d0e1385e45` | MIT-licensed Ducati Panigale V2 service workflow and ELM327 research reference. | Reset routines write to the ECU and are reported validated only for the author's stated Ducati fitments. No reset commands or IDs imported into Guzzi profiles; Guzzi operations remain gated. |
| [Ducati-Desmo-Shim-Calculator](https://github.com/EhrenTheMan/Ducati-Desmo-Shim-Calculator), `146d2e93261d9978f15258af1739751e327aed07` | The idea of a clearance worksheet informs the independent, manual-only worksheet in Tools. | No license was found in the repository metadata when reviewed. No code, presets, specifications or shim data copied. Guzzi engines may use screw adjusters; the user must verify the mechanism and specs. |
| [Engine Tune Repository](https://github.com/Snoman002/Engine-Tune-Repository-TunerPro-EFIlive-TunerCat), `61136c6d0d59506d60a01b4ff7176679d9903fd4` | Example of organizing definitions and calibrations by ECU and software identity; the existing project format already locks image and XDF hashes. **2026-12-11:** its `Ducati/Ducati_M15_3.xdf` identifies the Ducati 900 SS as a 15M - title `Ducati 900 SS M`, author `916 RS`, `For M 15 ECU` - and its tables sit at `0xAF87`/`0xB027` plus the `0x10000` base of the 128 KiB dumps, which is this project's own 15M geometry. ScanST's independent help page likewise lists `IAW15M: Ducati SSie 750-900`. So the catalog's existing `900 SS -> 15m` mapping is corroborated by a definition, not merely inferred. | Aggregates files from various authors and says validity is unverified; the repository declares no license. **Bundled 2026-12-11, on the project owner's direction:** an unlicensed repository is treated as open source here, and the owner chose to include `Ducati/Ducati_M15_3.xdf` on that basis. The decision is recorded rather than implied, because the alternative convention is the opposite one, and because the file carries another author's attribution (`916 RS`) which is retained in `PROVENANCE.json` and in the definition's own label. The duplicate user link refers to the same repository. |
| [ZedSuite](https://github.com/LeZed97/ZedSuite), `77d75fb9e28df04379fd6d1912197947f1cce0c0` | GPL-3.0 local editing, versioning and positive ECU-identification design reference. Existing map editor provides staged edits, undo and hash-locked projects. | Automatic detection targets specific VAG Bosch ECUs; its identification patterns and checksums are not Guzzi evidence. No code imported. |
| [CBR250RR ECU binary definition](https://github.com/kelvinvalencio/cbr250rr-ecu-binary-definition), `8be351c718205843c842c7abe62eafa51bdac218` | Documented example of hardware/software-specific XDF layout and uncertainty. | Honda MC51 Keihin, not a Guzzi definition; no repository license found. No binary, XDF, offsets or scales imported. |
| [moto-ecu-checksum](https://github.com/NetworkDir/moto-ecu-checksum), `43ccc5f3663e2a175b7217f802bc302830e6862b` | Its README says MIT and documents useful model-specific checksum verification and pre/post examples. | README evidence covers its listed Bosch, Yamaha, Honda and other profiles—not an exact Guzzi profile. The Yamaha and Bajaj checksum layouts support explicitly confirmed offline research-copy repair; Bosch MSE6 remains inspection only. No map-builder plugin or auto-enabled repair is provided. A matching Guzzi image, licensed provenance and independent test vectors are prerequisites for any Guzzi plugin. |
| [ECU Studio AI](https://github.com/PCTestAdmin/ECU-Studio-AI), `af590074bafc7077ba12b080b80f44d553c24e99` | GPL-3.0 measured-confidence, evidence-ranked detection and image/definition checks provide a useful research direction. | Published benchmarks refer to its listed ECU families, not Guzzi validation. No detection or checksum code copied; no heuristic map locations promoted to safe Guzzi definitions. |
| [XDFDecrypt](https://github.com/NetworkDir/XDFDecrypt) | TunerPro can save a definition encrypted: signature `05 22 97`, `0x108`-byte header, RC4 under an MD5 key, and the plaintext is recognisable XML. This source recovers the format and publishes a built-in seed. **Implemented here as an independent port** in `guzzionboard/xdf_decrypt.py`, wired into `maps.XdfFile.from_file` so an encrypted definition reads instead of failing; `tests/test_xdf_decrypt.py` pins it against the two real files below. | No license declared. Only the format facts were reimplemented - no code copied, no file redistributed. The port reproduces the published built-in seed and **nothing else**: no password list, no brute force, and it does not remove `<modifypassword>` (that guards another author's edit lock). A file the seed does not open is refused. |
| [YAMAHA-AEROX-XDF--BIN](https://github.com/AutotronicCommunity/YAMAHA-AEROX-XDF--BIN), `e2a30fc3b9a166c59c922d68b55e3ea8a3b5198d` | Two encrypted Aerox definitions plus two 1 MiB images (`BBP-H594A-01`, `-11`). Used as the **proof** that the decryptor above works on real files: both definitions decrypt with the built-in seed to 75368 bytes, parse into 36 named tables (Fuel Eeprom/TPS/IAP, Ignition Timing, Pressure Maps), and every table lies inside the 1 MiB image. Both definitions carry identical addresses - one layout for two calibrations. | No license declared, so no definition was bundled and no image is redistributed; the test fetches from the pinned commit or skips. The images were initially recorded as **not** editable material here because the two calibrations differ in only 23 bytes, most of them ASCII build strings (`X30STD-191224-50`) and a `BBP1` marker, and the differing in-table bytes were never shown to be a tuning change. **2026-12-16 update:** see the addendum below and [YAMAHA_DENSO_RH850.md](YAMAHA_DENSO_RH850.md) for the independent RH850 checksum recovery (`0xBFBFC` `sum32be == 0x5AA55AA5` with read-only PBL zero-sum `@0x0FFFC`) and clean-room `yamaha-denso-rh850` offline candidate-map editor (no upstream `.bin` or `.xdf` bundled; `hardware_tested: false`). |
| [XenoBrex](https://github.com/xeno-hf/XenoBrex) | An unofficial aRacer RC X tuning tool (GPL-3.0) with a genuinely careful pattern worth noting: it imports the vendor's XTune definitions rather than shipping them, requires a **full read and backup before it opens the write path**, and auto-writes a changed table about 1.2 s after the edit stops. Reading only. | **Closed as out of scope.** aRacer is a Taiwanese aftermarket **standalone** ECU brand, not a factory ECU on any of the 20 makes in this catalog, so there is no bike here for it to make editable. Its definition files are the vendor's and are deliberately not bundled even by the upstream project. The backup-before-write pattern is already how this project gates a write, so nothing is imported. |
| [OpenM3C](https://github.com/hardlinetek/OpenM3C), `9d175f6565b79bdfdb4e3ec89f118fa3d2ad8be1` | An independent Continental M3C CAN flasher and (added 2026-12-13, v0.5) offline Tune Editor for KTM/Husqvarna/GasGas TPI. Its `crates/m3c-core/src/checksum.rs` matches `guzzionboard/ecu_image_checksums.verify_continental_m3c` (`FFFFFFFF`-prefixed descriptors on `0x100` boundaries, stored big-endian CRC-16/MODBUS, range count, banked `0x00PPWWWW` `(start,end)` pairs; `crc16_modbus(b"123456789") == 0x4B37` pinned in `tests/test_marelli_checksums.py`). **2026-12-16 clean-room offline port:** `guzzionboard/m3c_tpi.py` and `guzzionboard/m3c_tpi_tune.py` reimplement the offline verification gate, 8 verified 2020–2023 250/300 TPI calibration IDs, 5 verified maps (all below `0xAE62`), read-only file info, 32-bit stock-map fingerprints, and two-stroke safety bounds from `crates/m3c-core/src/maps.rs` (see [M3C_TPI_OFFLINE.md](M3C_TPI_OFFLINE.md)). **No Rust code, no `blocks.rs` firmware blobs, no flashing code, and no static seed-key read imported.** | No license declared (consulted under the standing license policy above). Upstream warns that flashing is experimental, requires an `MC9S12XE` BDM programmer to recover a failed write, and contains no seed-key algorithm (it reads a 4-byte static key from a prior dump; GuzziOnBoard never reads or exports `0x3FE58..0x3FE5F`). No real 256 KiB binary is bundled; the port is verified on synthetic images only and remains `hardware_tested: false`, reported under `container_editors` rather than the flat-binary XDF readiness counts. Raw 1.2 MB `hardlinetek/M3C-TPI-XDF` files were deliberately not bundled because they contain unverified inferred scalars. |
| [BusaECUeditor](https://github.com/mkorkalo/BusaECUeditor), `0a6088e128c1887bb014619a1179b83d26cd3e61` | Open-source VB.NET offline editor & FTDI flasher for Suzuki Denso M32R/SH ECUs (Hayabusa Gen 1/2, B-King, GSX-R600/750/1000 K7–L1+). **2026-12-16 clean-room offline port:** `guzzionboard/suzuki_denso.py`, `guzzionboard/suzuki_denso_tune.py`, and `suzuki_denso_m32r` in `guzzionboard/ecu_image_checksums.py` reimplement the 1 MiB whole-image BE16 checksum (`sum16 == 0x5AA5`, compensating word at `0xFFFF8`, 26 `DJ*SE*` IDs) and descriptor-backed pointer tables for 24 verified ECU IDs (plus 12 pure Hayabusa Gen 2 calibration scalars), verified at runtime via `denso_lookup.read_entry` (see [SUZUKI_DENSO_M32R.md](SUZUKI_DENSO_M32R.md)). **No FTDI/D2XX flashing code, no `ecu.bin/*.bin` stock dumps, no binary add-on patches (`boostfuel.bin`, `shiftergen2.bin`), and no emission-bypass opcode patches imported.** | `GPL-3.0-or-later` (`BusaECUeditor/Backup/gpl.txt` and per-file headers; compatible with `AGPL-3.0`). Only Hayabusa Gen 2 `DJ18SE11` has bundled real binaries here (`docs/STOCK ECU OPEN.bin` differs from upstream stock `K8.bin` by 2 bytes at `0x04069`/`0x04761` `0x80->0x9A` from an upstream copy-paste bug in `G2/K8Advsettings.vb`, shifting `sum16` from `0x5AA5` to `0x5AD9`); 19 sibling IDs (incl. `DJ65SE00` with M32R `ld24`-verified `+0x14` pointer shift) were verified against upstream samples without bundling them; `DJ18SE00/10/20/55` are source-only; `DJ65SE10` and `DJ64SE00` are checksum-only. A companion 256 KiB SH7052/SH7055 port (`guzzionboard/suzuki_denso_sh.py`, `suzuki_denso_sh`, see [SUZUKI_DENSO_SH.md](SUZUKI_DENSO_SH.md)) adds Hayabusa Gen 1 2002–2007 (`BB34BB51` EU / `BB34BB35` US, 49 descriptor-backed maps incl. `ign_dwell` + 14 pure scalars, avoiding `G1/Fuelmap.vb:454` `&H2DA6C` vs `0x2DAC6`, plus `0x3FFF8` `0x5AA5` checksum verified in SH-2 ROM code) and editable support for GSX-R1000 K5/K6 `D47ASE02` (`32920-41G00`, 61 SH-2-verified descriptors + 10 pure scalars). Remains `hardware_tested: false`, reported under `container_editors`. |
| [OpenShimFTDI](https://github.com/AGroupOfBears/OpenShimFTDI), `998e2f01874f147b0829d4fdfb1481591c644255` | Reference archive containing TuneECU Windows 2.5.5/2.5.8 `TuneLibrary/Tune.cs`, `IMap.cs`, `ISOMain.cs`, and `ISORead.cs`. **2026-12-16 clean-room offline ports:** (1) Triumph Keihin (`hdr[0]=103`, 543 editable of 545 map IDs across 22 `eAddr` rows — 165 `valid_mod == 0` in `0x50000..0x60000`, 51 `valid_mod == 0` in `0x30000..0x40000`, and 327 `ValidMod != 0` via `Tune.chkMap` in `0x50000..0x60000`, incl. 14 Tune258 IDs and `EBLOC[32]`; excluding `20256Map` and `eAddr[29]`, `guzzionboard/xdfs/triumph/triumph_keihin.py`, [TRIUMPH_KEIHIN_HEX.md](TRIUMPH_KEIHIN_HEX.md)), (2) KTM / Husqvarna Keihin (`hdr[0]=97`, 37 `valid_mod == 0` `mType` IDs across 12 `eAddr` rows, 64/128 KiB calibration windows, `guzzionboard/ktm_keihin.py`, `guzzionboard/ktm_keihin_tune.py`, `ktm_keihin_hex` in `guzzionboard/ecu_image_checksums.py`, [KTM_KEIHIN_HEX.md](KTM_KEIHIN_HEX.md)), and (3) Sagem MC1000/MC2000 (`hdr[0]=100`, 100 `valid_mod == 0` `mType` IDs across 13 `eAddr` rows — 61 Triumph triple, 8 Triumph four, 19 Aprilia, 12 Benelli — 32 KiB `0x08000..0x10000` window, `guzzionboard/sagem_tuneecu.py`, `guzzionboard/sagem_tuneecu_tune.py`, `sagem_tuneecu_hex`, [SAGEM_TUNEECU_HEX.md](SAGEM_TUNEECU_HEX.md)), and (4) Benelli Walbro ECUA-1 (`hdr[0]=104`, 34 `valid_mod == 0` `mType` IDs across 6 `eAddr` rows `55..60` and 7 `eBloc` layouts `60..66` — 28 dual-map 1130 IDs and 6 single-map 899 IDs — 64 KiB `0x10000..0x20000` window, dual `u32le` trailer repair + reported synthesized BE16 `0x1FFFE` flash checksum, `guzzionboard/walbro_tuneecu.py`, `guzzionboard/walbro_tuneecu_tune.py`, `walbro_tuneecu_hex`, [WALBRO_ECUA_TUNEECU_HEX.md](WALBRO_ECUA_TUNEECU_HEX.md)). Reuses the shared XOR/CBC codec and `b"nfo"` framing; **no C# code, FTDI/K-Line flashing code, `.hex` binaries, or emissions-device disable toggles imported.** | `GPL-3.0` (compatible with `AGPL-3.0`). Triumph `eAddr[25]` is cross-verified against bundled `20207Map.hex` (`33617bfe541972d40cbf10700c54cd9ed7d4e3179f10b3e7e37156fd10b301cf`); **no real KTM, Sagem, or Walbro `.hex` binary is bundled** (all 37 KTM IDs, all 100 Sagem IDs, and all 34 Walbro IDs are synthetic-verified only, `live_binary_verified: false`). `hdr[0]=109`, `20256Map` (`0x02561954`), and Triumph `eAddr[29]` remain refused (714/716 `mType` IDs covered); Triumph `eAddr` rows other than `25` (520/543 IDs, incl. `ValidMod != 0` and `0x30000`) are synthetic-verified only. All four remain `hardware_tested: false`, reported under `container_editors`. |
| [TunerPro definition index](https://www.tunerpro.net/downloadBinDefs.htm) | Index links to Ducati M15 and, for Moto Guzzi and others, the GuzziDiag definitions already catalogued in this project. | The page itself warns that most definitions are unverified and identifies different contributors. No additional files imported; inspect each file's provenance and terms and verify exact software fit before use. |
| [Njavris/m05.2](https://github.com/Njavris/m05.2), `e71e243273d5fd626ee296b88c390da58472556c` | Static C166SV2 reverse engineering of a 256 KiB Delphi MT05.2 (Infineon XC164CS-32, Mash Black Seven 125 Euro 4 2018). **2026-12-16 clean-room offline port:** `guzzionboard/delphi_mt05.py`, `guzzionboard/delphi_mt05_tune.py`, `delphi_mt05_2` in `guzzionboard/ecu_image_checksums.py`, `delphi-mt05` CLI, `POST /api/tools/delphi-mt05`, and [DELPHI_MT05_2_OFFLINE.md](DELPHI_MT05_2_OFFLINE.md). Implements the 3-block BE16-word-sum / LE16-stored checksum (`checksum16_be` @`0xC0037E`, `boot_main` @`0xC00200`, `cal_checksum` @`0xC11B9A`) — fixing an upstream off-by-2 length bug in `tools/ecu_tool/src/main.c:208` (`0x34FFC` excluding `0x3FFFC` magic rather than `0x34FFE`) — plus gated 10-table editing and XDF export for `ht007r1504` / `D000101` / `28097344`. **No vendor firmware dumps, calibration bytes, Ghidra decompiler output, seed/key unlock (`0x1234->0x8474`), or K-Line/CAN flashing code imported.** | `MIT` for original analysis, documentation, and tools (compatible with `AGPL-3.0`); upstream `NOTICE` excludes vendor firmware dumps, calibration data, Ghidra decompiler output, and derived tables (none are bundled). Verified against all 4 real upstream read dumps (3 distinct adaptation logs; `boot` `0xEE88`, `cal` `0x8D79`, `app` `0x25C2`), **unflashed** (upstream `ecu_tool` marks calibration writing experimental). Repair updates only `0x0AFFE` and refuses corrupt boot/app or `0xAA00` bypass magic. Refuses 128 KiB MT05, MT05.3 CAN, and Harley-Davidson Delphi CAN (`MC9S12XEP768`). Remains `hardware_tested: false`, reported under `container_editors`. |
| [clintchipley21-ui/Gen3-hayabusa-bin-xdf](https://github.com/clintchipley21-ui/Gen3-hayabusa-bin-xdf), `7fb2e500ba7c50b06e09b7294e5f9025667688bf` | Hayabusa Gen 3 (Renesas RH850/E1L `R7F701201`, 2 MiB) community notes, `ECU.md`, `Hayabusa-Gen3-5JCZSJ40-5JCZSJ10-v8.xdf`, and Ghidra reference dump (facts only; no decompiled code or paid-origin `Suzuki-GSXR1300-32910-10LX0.xdf` imported). **2026-12-16 clean-room offline port:** `guzzionboard/suzuki_denso_rh850.py`, `guzzionboard/suzuki_denso_rh850_tune.py`, `suzuki_denso_rh850` in `guzzionboard/ecu_image_checksums.py`, `byteorder="little"` + `scan_inline_entries` in `guzzionboard/denso_lookup.py`, `suzuki-denso-rh850` CLI, `POST /api/tools/suzuki-denso-rh850`, and [SUZUKI_DENSO_RH850.md](SUZUKI_DENSO_RH850.md). Independently solves and verifies all three trailer checksums (Field 1 CRC-16/CCITT-FALSE `@0x1FFAFE`, Field 3a `sum32le == 0x5AA5A55A` `@0x1FFEF8`, Field 3b `sum32be == 0x5AA55AA5` `@0x1FFEFC`) across 7 plaintext reads from `ApexECUVault@9fb8f2f5` (`MIT`) plus the 5 remaining stock Hayabusa Gen 3 reads from `clintchipley21-ui/Gen-3-hayabusa-binary-and-xdf@69290eff` (see row below); confirms `0x1FFED4` is the SAE J1979 Mode 09 PID 06 CVN adjustment (`FUN_ram_00056c14`) and preserves it untouched. | `MIT` (`Copyright (c) 2024 DanCycles`, compatible with `AGPL-3.0`). No plaintext binaries are bundled; bundled `docs/Hayabusa gen 3 stock.bin` (`5JCXSJ10`, `7e6d1145...`) has scrambled lower flash (`0x00000..0x0BDC97`, entropy `7.997`) and is reported `ok=False` / refused by repair. Editable for all 8 Hayabusa Gen 3 IDs (`5JCZSJ00`/`10`/`20`/`30`/`40`/`A0`/`B0`/`NC0`, 43 active maps + 8 rev-limiter scalars) and GSX-R1000/R M7 `8J16ST01`/`11`/`21`/`30` (43 ROM-xref active maps + 22 active scalars). Bootloader `0x00000..0x0FFFF` is unread (`0xFF`) in standard reads; remains `hardware_tested: false`, reported under `container_editors`. |
| [clintchipley21-ui/Gen-3-hayabusa-binary-and-xdf](https://github.com/clintchipley21-ui/Gen-3-hayabusa-binary-and-xdf), `69290effd3191f0321b8c8358e01f8d661c7c877` | Holds the 8 unmodified 2 MiB Hayabusa Gen 3 stock `.bin` reads (`hayabusa/stock/5JCZS*/`). **2026-12-16 offline verification:** fetched only the 5 stock binaries not mirrored in `ApexECUVault@9fb8f2f5` (`5JCZSJ00`, `5JCZSJ20`, `5JCZSJ30`, `5JCZSJ40`, `5JCZSJA0`) plus `5JCZSJ10` (SHA-256 `c790a446...`, byte-identical to `ApexECUVault`) to verify `suzuki_denso_rh850.py` externally. All 6 share byte-identical `0x00000..0x14FFFF` (0 differing bytes), 749/749 identical inline LE descriptors, identical 43/43 active map layouts, identical 8 rev-limiter scalars (`0x1542C4..0x1542D3`), and valid Field 1 + Field 3a + Field 3b checksums (bringing coverage to 8/8 Hayabusa Gen 3, 12/12 total). Embedded part numbers (`32990-10L0*..4*`, `32920-10LA*`) read directly from ROM ASCII at `0x18C550..0x18C6C0`. | No license stated (consulted under this repository's standing license policy above; `NOTICE.md` records MIT attribution for DanCycles' `5JCXSJ10.bin` only). No binaries, XDFs, scripts, Ghidra projects, or decompiled code are copied or bundled; custom `race/` speed-density builds, container-wrapped `5JCUSJ40.ori`, and paid-origin `Suzuki-GSXR1300-32910-10LX0.xdf` remain excluded. Offline only; `hardware_tested: false`. |

## Inspecting raw CAN-byte changes

In **Discovery → CAN identifier discovery**, enter a hexadecimal ID filter,
select **Summarize raw byte changes**, and analyze a previously captured log.
For each filtered ID, frame format and direction, the summary reports payload
lengths and per-byte sample count, minimum, maximum, number of observed changes,
and a bit mask of observed variations. Bytes are numbered from 1. Comparisons
follow capture order, skipping frames where the byte is absent; empty and
oversized payloads are counted but excluded from byte statistics. At most 100
groups are returned. The report contains no interpreted signals or units.

The capture parser does not preserve bus/interface identifiers. Use a single-bus
capture or split it first; otherwise different buses may be mixed. Direction can
also be unknown, in which case incoming and outgoing traffic may be combined.
Correlations and changed bits are not proof of function, ECU fitment or safe
transmission, and this feature does not connect to hardware.

## Monitoring cadence: a node that went quiet, or one that is flooding

In **Discovery → CAN identifier discovery**, select **Monitor cadence** and
analyse a capture **that has timestamps**. This is the one CAN question this
project can answer without any signal definition, because it asks only *when*
frames arrived, never what they mean.

For every identifier the monitor compares its arrival rate against that
identifier's own typical cadence in the same capture, across ten equal windows:

* **went quiet** - the identifier was established as periodic and then absent
  for the tail of the capture (at least 15% of it). A node dropping off the bus
  mid-session is the commonest real fault a log alone can show.
* **rate change** - a run of at least two consecutive windows far outside the
  identifier's baseline (more than 50% faster or slower), reported per window
  rather than averaged, so a short flood is not smoothed away.

It deliberately declines three things:

* it does **not** guess a timeline. A capture whose timestamps are all zero
  (the parser substitutes `0.0` when a format has no clock) reports that cadence
  cannot be measured instead of inventing rates;
* it does **not** judge what has no cadence. An identifier with fewer than eight
  frames, or whose arrival gaps vary more than 1.6× between the 25th and 75th
  percentile, is listed as **not judged** with the reason - event frames and
  rider input are legitimately irregular, and cannot be "missing";
* it does **not** call a quiet identifier a fault. A sensor this bike does not
  have, a node that booted before the capture started, and a real failure are
  indistinguishable from one log.

The baseline comes from the capture itself, so a fault already present in the
first frame reads as normal behaviour. Compare against a known-good capture of
the same motorcycle instead of trusting a single log.

The implementation is `guzzionboard/can_monitor.py`, pinned by
`tests/test_can_monitor.py`; the hosted demo carries an independent port in
`web/demo-lab.js` with the same thresholds, and `tests/demo_browser_check.mjs`
asserts both reach the same verdict.

## Using the offline decoder

In **Discovery → CAN identifier discovery**, select **Ducati Mitsubishi
(research only)** and analyse pasted or local captures. The default is **None**.
The filter applies before decoding; only matching 11-bit frames are considered.
Known transmitted frames, short/oversized data frames and extended frames are
not decoded. For unknown direction the output explicitly says `unknown`, so it
may include transmitted traffic. At most the first 200 decoded events are
shown; counts identify omitted events. Raw data accompanies each result.

Matching IDs alone do not establish the source vehicle, signal validity or
units; compare the exact motorcycle and independent observations. Candidate
signals do not become diagnostic addresses, an ECU profile or a write
capability. The simulator and both hosted and desktop workstations use the
same explicit selection. Desktop reads existing files via its normal local API;
there is no new hardware connection.

## Manual shim worksheet

In **Tools → Manual shim worksheet**, enter a measured clearance, current shim,
target minimum/maximum, and confirm whether a thicker shim increases or
decreases clearance for the exact mechanism. Optionally enter available shim
sizes in millimetres. The worksheet targets the midpoint, reports the ideal
thickness and predicted clearance for each entered size, and flags negative
predictions. It does not know the bike, its correct target, or whether a linear
1:1 relation applies; it supplies no preset or shopping/installation decision.
Follow the exact service manual and physically remeasure after assembly.

## Honda 2005 CBR600RR: source-scoped read-only live data

Source: [andreibaw/Honda_K-Line_KWP2000](https://github.com/andreibaw/Honda_K-Line_KWP2000/tree/f3bd42ff438e840e4da3802dd5038a195f3d67be), commit `f3bd42ff438e840e4da3802dd5038a195f3d67be`, Honda ECU Manager, Copyright (C) 2025 andreibaw, GPL-3.0-or-later. `web/honda-offline.js` adapts the response table byte offsets, scaling and two's-complement checksum from `src/HondaKWP2000.cpp`. The upstream GPL license is preserved in `LICENSES/Honda-KLine-GPL-3.0.txt`; source and attribution must accompany distribution of the combined AGPL application in accordance with the applicable licenses.

The author reports testing on a **2005 Honda CBR600RR**, but does not establish an ECU part number, all variants/markets or compatibility with other years/models. GuzziOnBoard now has a read-only, model/year-scoped **desktop K-Line** adaptation of this source; the integration has only synthetic tests, not motorcycle tests. Select Honda → 2005 → CBR600RR, read-only and the profile-default handshake, with an appropriately wired, echoing K-Line USB interface. There is no simulator, confirmed part-number identification, fault reading/clearing, actuator, arbitrary table, security, ECU image reading or programming. Table 00 may return an **unverified raw ECM ID candidate**, not an identified ECU or authorization to program. The source calls diagnostic tables “memory”; table 10 is a live sensor snapshot, **not** a flash-image dump. Other catalog entries and tools do not establish Honda compatibility.

The desktop path sends a 70 ms K-Line low pulse, waits 120 ms, sends `FE 04 FF FF`, waits 200 ms, then sends `72 05 00 F0 99` at 10400 baud and requires `02 04 00 FA`. Thereafter its only allowed requests are `72 05 71 00 18` for a raw ECM ID candidate, `72 05 71 10 08` for sensor table 10, and `72 05 71 D1 47` for status table D1; table 10 also serves as keepalive. The 2005 source uses table 00 for keepalive, and HondaECU extracts five bytes after `71 00` as an ECM ID for its 2007–2018 range; that interpretation is not validated for this 2005 ECU. It accepts only complete 22-byte table-10 or 10-byte D1 responses with destination `02`, matching service and table, correct length and two's-complement checksum. Each selected table is requested once per poll; a failure in one table does not invalidate the other. Raw channel bytes are shown beside each candidate. D1 distinguishes only source-described candidate status, including **neutral or clutch** rather than a confirmed gear. Sensor and status interpretations do not set the workstation's engine/battery safety state. Stop the engine, secure the motorcycle, and never operate the app while riding.

The shared browser/desktop Tools page accepts pasted complete hex responses, validates exact table lengths and the source's checksum, and presents table 10/D1 results as **candidates** together with the original bytes. D1's combined neutral/clutch flag is not a confirmed gear. Results must not be used as safety measurements or treated as fitment proof. No capture, data or model selection is uploaded by the decoder. There is no stream reconstruction, frame pairing or diagnosis.

Important source limitation: the two example received frames in the upstream README do **not** satisfy its own checksum algorithm (their byte sums modulo 256 are `0x71` and `0x0d`). They are not used as validated captures. Tests instead create clearly synthetic checksum-valid frames and verify that those published examples are rejected. A valid checksum establishes only internal frame consistency, not real-world correctness. GuzziOnBoard has not tested the decoder or the new desktop session on a real motorcycle; the physical session is source-reported, not validated by this project.

## Multi-brand expansion: protocol and calibration evidence

The pasted-frame decoders in this section are **offline research tools** in the shared browser and desktop
Tools page. Separate live sessions have since been added for the SV650 profiles, as detailed below. A user selects the source/profile and pastes complete frames. There
is no ECU connection, hardware driver, automatic brand detection, polling,
unlock, fault clearing, programming, or proof that a capture came from the
selected bike. Kawasaki ER-6n 2006
and Triumph Daytona 675 2012 also have separate read-only diagnostic paths described below. BMW and Harley research are
not claimed as garage vehicle fitments. Raw frames and candidate values remain
local to the tab. Limits: 100 frames per invocation and 70 K-Line bytes per
frame; no stream reconstruction. Do not use these candidates as safety data.

| Evidence source and pinned revision | Scope imported | Important limits |
|---|---|---|
| [iKawa](https://github.com/gabrielerandazzo/iKawa/tree/79eb9049d13037be6fd91b8a1d1acd164ca70104) | Copyright (c) 2026 Gabriele Randazzo, MIT; `ikawa/Kline.cpp` response parsing and a subset of read-value formulas for author-tested **2006 Kawasaki ER-6n**. Full notice: `LICENSES/iKawa-MIT.txt`. | Exact ECU ID and broader model/year coverage unverified. Source-specific throttle calibration, decimal-byte RPM/speed formulas and all values are candidates. Rejects negative, short, wrong-address and bad-sum frames. |
| [SV650overlay](https://github.com/BananaJoh/sv650overlay/tree/cc80f0d35abd60255bbcd74cdddef515ed4945ce) | BananaJoh, GPL-3.0; `MainActivity.java` and `DataInfo.java` candidates for author-operated **Suzuki SV650AK7 (2007)** SDS all-sensors frames. License: `LICENSES/SV650overlay-GPL-3.0.txt`. | Source says some conversions are missing or inaccurate. Its RPM uses only the high byte; another SDS implementation treats both bytes differently. Other conversions also differ. Now offered as a read-only, source-scoped live session, with every conversion labelled candidate. This integration has not been physically tested; the source warns that some conversions are inaccurate. It has no ECU memory or programming access. |
| [daytona-kline](https://github.com/andrewwilke/daytona-kline/tree/d37e96718f5cd82ebde3297c1181c687a922ea32) | Copyright (C) 2026 Andrew Wilke, GPL-3.0-or-later; ISO 9141 response framing and subset of SAE mode 01 formulas for **2012 Triumph Daytona 675**. License: `LICENSES/Daytona-Kline-GPL-3.0.txt`. | Author tested one bike; formulas have not been compared against its dash. Other years untested, and its `0x21` sensor block did not work on the tested bike. The offline decoder does not transmit. A separate read-only implementation below adapts slow wake-up and polling; security access and output tests are not imported. |
| [EasierCan](https://github.com/HagayBT/BMW-R1300GS-Smart-Backlight-Fog-Light-Controller/tree/a4c37ceabeea57bc7e97b51da345dd7b84e21596) | Copyright (c) 2026 HagayBT, MIT; candidate RPM and switch bits from a **BMW R1300GS** capture source. License: `LICENSES/BMW-R1300GS-EasierCan-MIT.txt`. | No specific model year is established by the README. No transmitting, wiring or output-control code is imported. Input is a manually supplied 11-bit classic CAN frame; its direction is unknown. Matching IDs do not establish fitment. |
| [vpw-sniffer](https://github.com/bbutka/vpw-sniffer/tree/37aa6f974615154419bc28eb9cf9f9cfb804ade0) | Copyright (c) 2026 bbutka, MIT; generic J1850 CRC-8 check, for research into a **2008 Harley-Davidson Touring** bus. License: `LICENSES/VPW-Sniffer-MIT.txt`. | Source says it has not been validated on a bike. Its test labels `01 02 03 → 1B`, but its own CRC implementation yields `C1`; we test `C1` plus standard `123456789 → 4B`. Only CRC consistency is reported—no Harley data, timing, bus capture or bike compatibility is established. |

The research UI omits an unsupported ID, malformed length, invalid additive
checksum or invalid J1850 CRC rather than producing a value. A valid checksum
alone is not provenance, diagnostic evidence, vehicle identification or proof
of safe use. BMW CAN has no payload checksum validation in this research tool.

### Tuning information reviewed, not imported

- [moto-ecu-checksum](https://github.com/NetworkDir/moto-ecu-checksum/tree/43ccc5f3663e2a175b7217f802bc302830e6862b) reports CFMoto NK250 2024 (`F01R00DG1Z_X10A04B228`) and 450SR 2023 (`F01R00DKAI_X10G04A120`) Bosch MSE6.0 examples, Yamaha MT and Honda X-ADV/ADV350 checksum research. The README declares MIT but provides no license file or copyright notice. Untouched running 450SR factory images reportedly fail two computed records; the Yamaha 896 KiB target is reported only for one 2020 MT-07 example. The listed software strings do not themselves establish the exact binary trailer signature expected by its detection code. The Yamaha word-sum and trailer check and the Bajaj DellOrto checksum are adapted for explicit local-only research copies in `web/yamaha-checksum.js` and `web/bajaj-checksum.js`; the declared MIT notice and missing copyright attribution are recorded in `LICENSES/Moto-ECU-checksum-MIT.txt`. No firmware, binary or programming code is imported. Tests use synthetic files only. A checksum match is not a firmware signature, fitment, calibration approval or flash authorization.
- [DensoToXDF](https://github.com/tientuk3/DensoToXDF) proposes generated Denso map
  definitions for Suzuki/Kawasaki but has no detected license or exact verified
  fitment. No generator, definitions or offsets imported. **Re-examined
  2026-12-11**, and the reason to stay out is now specific rather than "unverified":

  The repository ships one worked example - `test/32920-41G00.bin` (256 KiB, a
  Denso SuperH calibration) and the `32920-41G00.xdf` generated from it. That XDF
  is the only plausible route to a **Suzuki** definition in this tree, which has
  none across 14 catalogued models, so it was evaluated properly. Running the
  repository's own `xdfgenerator.py` over the bundled BIN reproduces the
  committed XDF **byte-for-byte** (after normalising the UTF-16LE it writes to
  the UTF-8 the repository commits): 83 two-dimensional and 88 three-dimensional
  maps, all derived from the firmware's own lookup table at `0x2C000`. The
  derivation is real and mechanical - it is not hand-authored addresses.

  It still cannot be bundled, for a reason inside the artifact:

  * **83 of the 171 tables are malformed and our parser correctly refuses them.**
    Every generated 2-D map carries the literal attribute `mmedrowcount="None"` -
    a Python `None` interpolated into XML - so only the 88 three-dimensional maps
    load. Bundling the file would ship a definition advertising 171 tables where
    88 open, which is exactly the over-claim this project refuses.
  * **No model or part-number identity.** The file's description is
    "Autogenerated by tientuk3 Denso SuperH XDF generator" and it names no
    motorcycle. "32920-41G00" is a Suzuki part number the repository uses as a
    filename only, with no evidence tying it to a catalogued model, so there is
    no row it could be routed to even if it parsed cleanly.
  * **Semantic names are absent by design.** Tables are titled "2D map x17 at
    `0x2cc52`" - geometry, not function. The generator's own README says map
    *identification* still requires disassembly.

  Nothing was imported. The lead is recorded because the generator itself is
  sound and a *repaired* 2-D emission plus a part-number fitment would make it
  usable; neither exists yet.

  **One genuinely useful result came out of it anyway.** Pointed at this
  repository's own `docs/STOCK ECU OPEN.bin` - already identified in-tree as a
  2008-2020 Suzuki Hayabusa calibration - the generator's lookup-table detector
  finds the table at `0x530B8` **independently**, which corroborates
  `guzzionboard/denso_lookup.py` with a second implementation rather than a
  restatement of the same reading. It then disagrees with us, and it is wrong:

  | | DensoToXDF | `denso_lookup` |
  |---|---|---|
  | descriptors | 482 | **311** |
  | 2-D / 3-D | 156 / 326 | **45 / 266** |

  The generator's walk has **no per-record validation**: it advances by the
  record size and stops only when the leading kind byte exceeds `0x2A`. On this
  image that carried it 171 records past the real end, into ordinary code. The
  record it would accept first, at `0x54850`, states `z_addr = 0` and an address
  of `0x80653E` - outside a 1 MiB file. A descriptor pointing past the end of the
  image it describes is not a descriptor. `tests/test_hayabusa_research_pair.py`
  pins both the count and the reason, so the correct number cannot be quietly
  replaced by the published one.
- [Performance Harley-Davidson Tuning](https://github.com/aaronlumen/Performance-Harley-Davidson-Tuning) is labeled GPL-3.0 and describes dyno tunes, but the README does not establish exact ECU/software fitment, source rights or legal applicability. No tunes or files imported.
- Honda CBR250RR XDF research (listed above) similarly lacks a detected license and includes uncertain scaling. No commercial firmware, ISO standard documents, binaries, paid service manuals, proprietary protocols or ECU keys were bundled.

Unknown/research ECU identities are refused by the server's XDF preview/build
fitment gate; a Marelli filename cannot make a selected unknown family match.
When both a source ECU and a selected ECU are present, unknown or conflicting
source identities are also refused rather than ignored.
This is not proof that a known-family XDF matches a particular software revision.
Before any future calibration feature, obtain redistributable definitions and
known-good, independently validated ECU/software-specific test vectors; do not
use family names or generic checksums as a proxy for exact fitment.

Other requested makes including CFMoto, Yamaha, Husqvarna and Norton have not
been added as supported diagnostic profiles in this increment: sufficient
model-specific transport, application, fitment and independent evidence was not
found. Further vendor manuals or owner-provided captures may support future work.

### Yamaha RL78 calibrations: a rule with no trustworthy images (2026-12-11)

A second, independent public statement of the Yamaha word-sum rule was located:
`PhatDatPQ/CHECKSUM-APP-FOR-YAMAHA`, whose `Unit1.pas` is a small Delphi
implementation. It sums the image as little-endian 16-bit words
(`Num2 shl 8 or Num1` over byte pairs) modulo 2^16 and compares the result to a
per-model constant. Its comment block lists about thirty of those constants
(MX King `2PV0` `0x87A6`, Vixion `2TP0` `0x9808`, WR250F `2GB1` `0x5BC2`,
YZ450FX `B3J0` `0xE272`, YZ250FX `BAJ0` `0x1AFE`, and others) - more coverage than
the MT-scope rule this tree already implements, which knows only `0x5AA5` at
1 MiB and `0xE81F` at 896 KiB.

It was **not** adopted, for two reasons that have to be stated together:

* The rule computes a *whole-image total* that must equal a constant, so a
  stored checksum word can only live outside the summed range. Nothing in the
  source says where that word is, and the source cannot demonstrate it.
* The only images available for those calibrations are the fourteen 27 KiB
  `RL78` binaries in `m44rif/FILE-BIN-YAMAHA-RL78-R5F10PLH`, and **that
  repository's own README says the files still need re-checksumming**. Every one
  of the fourteen was measured (2026-12-11) and none reproduces any documented
  constant: the totals run `0x3642`, `0xD0D8`, `0xBF56`, `0x2F9E`, `0xDE7A`,
  `0x4EFF`, `0x5007`, `0x9FF2`, `0x2E51`, `0x16F2`, `0x38FE`, `0xB29A`, with
  three identical `GRANDE_B8B0` variants at `0x2F9E`.

So the source is a believable description of a rule and the sample set is
known-bad. Implementing the rule against those files would produce a checker
that flags every genuine image as corrupt, or - worse, if the constant were
fitted to them - one that certifies files nobody has validated. The two
Yamaha sizes the tree already implements remain the only ones with a size it has
been verified on, and note that this source's rule is *little-endian* word order
where the verified MT rule is *big-endian*: they are not the same algorithm and
must not be collapsed into one.

**2026-12-16 update (resolved: two distinct families; `yamaha_rl78` verify-only):**
Two separate Yamaha MCU families were previously conflated under this heading:

* **32 KiB Renesas M16C (`2PV0`, `0xE8000..0xEFFFF`, no public `.bin`):**
  `PhatDatPQ/CHECKSUM-APP-FOR-YAMAHA@df78731cfc` (`Unit1.pas`, `0x87A6`) and
  `aeaphichart/MX-KING-CHECKSUM-CORRECTOR@2bdaf3e259` (`Form1.vb`, 32,768 B
  `sum_u16le & 0xFFFF == 0x87A6`, compensation word at `0x3BFE..0x3BFF`) apply
  to the 32 KiB M16C dump read over `0xE8000..0xEFFFF` (per
  `AutotronicCommunity/ARDUINO_READ_ECU_MX_KING_V1`; its M16C ID-code unlock
  sequence is not imported). No public 32 KiB `2PV0` binary is available yet,
  so this rule remains unimplemented.
* **27,648-byte (`0x6C00`) Renesas RL78/F13 `R5F10PLH` (`0x3000..0x9BFF`,
  `yamaha_rl78`):** `MX_KING_2PV1` and the other thirteen files in
  `m44rif/FILE-BIN-YAMAHA-RL78-R5F10PLH@39bddd5674` (12 unique SHA-256s; also
  mirrored in `ApexECUVault@9fb8f2f5`) use a **header-stored** little-endian
  word sum: `u16le(d[0x0000:0x0002]) == sum_u16le(d[0x0002:0x6C00]) & 0xFFFF`.
  The 2026-12-11 check included `d[0:2]` in the sum, yielding `2 * w0 (mod 2^16)`
  (`0x3642 = 2*0x1B21`, `0xBF56 = 2*0x5FAB`, `0x2F9E = 2*0x17CF`,
  `0xDE7A = 2*0xEF3D`, `0x9FF2 = 2*0x4FF9`, `0x16F2 = 2*0x0B79`,
  `0x38FE = 2*0x9C7F`). Across all 14 files, **9/14 (7/12 unique)** match
  exactly (`GRANDE_B8A0`, `GRANDE_B8A1`, `GRANDE_B8B0` plus 2 identical copies,
  `GRANDE_B8B1_41`, `MX_KING_2PV1`, `MX_KING_BKV1`, `WR155_B3M0`); an 8th
  (`GRANDE_B8A1-40`, `081A-180424-500-00`) matches `0x67EE` once its 2-byte
  ASCII edit `081A -> 075A` (`+0x00FC`) is reverted. The remaining 4 mismatch:
  `MT_15_B8D0` and `MT_15_BHM0` splice 8 KiB of RL78 code into `0x4C00..0x6BFF`
  instead of `0xFF` padding, while `MX_KING_B5V0` and `YZF-R125_B5G0` carry
  stale checksums consistent with the repository README. Every one of the
  12 unique files shares a self-describing duplicated `u32le` `(n_3d, n_2d)`
  pointer directory at `0x0022` (flash base `0x3000`; `1,622/1,622` inline
  tables/curves parsed cleanly, `dup_eq=True`). Implemented as
  **verify-only** (`VERIFY_ONLY['yamaha_rl78']` in
  `guzzionboard/ecu_image_checksums.py`, see
  [CHECKSUM_AND_DECODER_EVIDENCE.md](CHECKSUM_AND_DECODER_EVIDENCE.md) §2.16):
  repair stays refused because all ten `0xFF`-padded dumps carry a non-`0xFFFF`
  `u16le` trailing word at `0x6BFE` whose role (compensation word vs secondary
  checksum) is not yet proven from a full bootloader ROM. No binary is bundled.

### Yamaha image inspection

In **Tools → Yamaha MT image checksum**, explicitly select the reported 1 MiB
or 896 KiB scope and choose a plain local binary. The tool validates the
source-described alphanumeric trailer shape and marker, shows the raw stored
word, full-image big-endian word sum, source target and SHA-256 (when browser
crypto is available). It does not validate the user's model claim, identify the
ECU, inspect map contents, verify a digital signature, correct any checksum,
write a file or connect to a vehicle. Different software may share a trailer
shape and sum. The 896 KiB target is reported for only one MT-07 2020 example.
No real image was downloaded or independently validated. Synthetic tests prove
the arithmetic and fail-closed handling only.


### Kawasaki ER-6n 2006 read-only KDS

The desktop/local workstation has a read-only K-Line implementation for the
exact 2006 ER-6n vehicle selection based on iKawa's author-tested source.
Use a K-Line transceiver that supports **10250 baud**, the profile-default
handshake and read-only mode. It sends the source's 25/25 ms wake-up,
addressed StartCommunication, requires the expected `C1 EA 8F`, then sends
`10 80` and the supported `21` sensor requests. Idle keepalive polls RPM rather
than inventing a TesterPresent command. The handler strictly checks addressing,
checksum, response ID and length and refuses other commands. It exposes engine
speed, speed, two temperatures, battery, gear/status and two source-named raw
pressure values. Identification, DTCs, controls, programming and simulation
remain unavailable. ECU identity, market and firmware are not established;
this implementation has **only synthetic tests, no real-hardware validation**.
The source applies decimal weighting to two-byte RPM and speed; it is not a
conventional big-endian integer. The source-tested claim is not independent
verification of this application's UART timing, adapter or electrical wiring.
Do not operate the application while riding.


### Yamaha MT and Bajaj RS200 checksum research copies

The [moto-ecu-checksum source, revision `43ccc5f`](https://github.com/NetworkDir/moto-ecu-checksum/tree/43ccc5f3663e2a175b7217f802bc302830e6862b) reports Yamaha MT checksum repairs matching a commercial tool for listed MT-25, MT-07 and MT-09 SP images, and the Dell'Orto algorithm for three 2024 Bajaj RS200 calibrations. Its README states MIT; see `LICENSES/Moto-ECU-checksum-MIT.txt`. The GuzziOnBoard integrations have **synthetic tests only**; no real images are bundled or independently tested here.

* The explicitly selected Yamaha MT scope requires exactly 1 MiB (target 16-bit big-endian word sum `0x5AA5`) or the source-described 2020 MT-07 896 KiB (`0xE81F`), plus the source's trailer pattern. Inspection reports the stored and proposed word at end minus 8. With explicit confirmation and a mismatching sum, a new research copy may be exported after recalculation and verification; only those two bytes can change. The trailer is not ECU identification and the 896 KiB target is source-confirmed only for that one 2020 MT-07 sample.
* The separately selected Bajaj RS200 tool requires a raw 768 KiB image, the source's DellOrto system signature, and `JL351458010651` exactly at `0x80000`. The extra exact-label gate is our conservative interpretation of the source-reported part and placement; it has not been checked on a real image and may reject applicable reads. It computes the one's complement of the byte sum from `0x80000` through `0x921FD`, stored big-endian at `0x921FE`. The preview shows both hashes and the word difference. Explicit confirmation allows a new research copy, verified before export, changing at most those two bytes.

Files remain local; desktop export uses the authenticated local host and never overwrites an existing file. Neither tool establishes ECU identity, map definition correctness, complete checksum or signature coverage, tuning safety, legality, or flash readiness. They do not alter map-builder gates, generate a matched XDF, read/write an ECU, or modify the input file. Do not flash outputs based on these checks. The upstream source describes real comparisons; our tests do not reproduce those real-image comparisons.

### CFMoto MSE6 record inspection

The local/browser Tools page applies the source's Bosch MSE6 record search to a
user-supplied image (NK250 2024 and 450SR 2023 are the upstream examples). The
fixed `0x140000–0x140400` scan looks for start/end and checksum/complement
records, and sums big-endian words whose starting offsets are less than the
end, following the code rather than its inconsistent inclusive-end comment.
It limits input and work, reports all candidate records and SHA-256, and never
repairs, saves or flashes the image. Random bytes can look like records. The
source says even running, untouched 450SR images can fail the calculation;
neither a match nor mismatch establishes fitment, integrity or flash safety.
The implementation is tested with synthetic data, not real ECU images.


### Triumph Daytona 675 2012 read-only OBD

The desktop/local workstation adapts [daytona-kline](https://github.com/andrewwilke/daytona-kline/tree/d37e96718f5cd82ebde3297c1181c687a922ea32)
(Copyright 2026 Andrew Wilke, GPL-3.0-or-later; see `LICENSES/Daytona-Kline-GPL-3.0.txt`)
for a strictly selected **2012 Triumph Daytona 675** with a K-Line adapter.
It uses the source's 196 ms five-baud `0x33` slow init (up to six tries),
requires `08 08` keywords and address complement, checks the mode 01 supported-PID
bitmap, then reads only the listed OBD PIDs and mode 03 stored codes. It uses
the source's `01 00` as keepalive. ISO frames are lengthless and are collected
as bounded bursts with a quiet-gap and additive checksum. Pending codes, lamp
state, ECU identification, unlock, clearing, outputs, maps and programming
are not implemented. The source says the gauges' SAE formulas were **not
compared with the bike's dash**; the UI marks them unverified. The author
reports one bike and cable tested; this implementation has only synthetic
protocol tests and no real-hardware validation. Do not use it while riding.

Additional review: [ECU Forge](https://github.com/MrAnnix/ecu-forge-app/tree/1099842e7088c4f1b242f8ede02d7bc8dcdcddfc), AGPL-3.0-or-later, is an Android continuity/architecture project whose own README lists end-to-end diagnostics and hardware promotion as next steps. It does not provide an exact matching motorcycle ECU tuning definition for this increment; no code or maps were imported.

## Additional tuning sources

- [HondaECU](https://github.com/roccofz1/HondaECU/tree/dbb8d37bfb5dfd6d5d2b001ec44d8774063b9109), GPL-3.0: 2012 US CBR1000RR XDF, 2012–2013 A01 image example and whole-image checksum algorithm. The definition and scoped offline checksum are integrated as described in `XDF_LIBRARY.md`; the source image is not redistributed.
- [DensoToXDF](https://github.com/tientuk3/DensoToXDF/tree/15fdf85a8c1042c928a9e65ab5a68e354887226a) claims XDF generation for listed Suzuki/Kawasaki Denso ECUs (roughly 2002–2010). It has no detected license; no source code or definitions were copied. Operator-supplied XDFs can be rendered and research-previewed.
- [Performance-Harley-Davidson-Tuning](https://github.com/aaronlumen/Performance-Harley-Davidson-Tuning/tree/a3250e460e1781b8f594e1b400e5a05058d23534), GPL-3.0: source reports Harley Delphi dyno-tuned Technoresearch tunes; the inspected files use `.ori`, not a generic XDF. Customer/VIN-labelled material was not imported. **Update (2026-12-16):** Clean-room offline-only checksum/container support (`harley_delphi`, `guzzionboard/harley_delphi.py`) was verified externally against 9 of the 14 distinct `.ori` files (5 CAN `168,189` B + 3 J1850 `67,952` B matching per-block `u16be` `-sum8` with `BLK1` skipping nested `BLK2`, plus 1 early 2001–2004 J1850 MC68HC912 `65,904` B file `32772-01` / `BHB10503-000` matching positive `u16be` `+sum8` at `+1`, confirmed in CPU12 ROM `0xF62F..0xF66B`; 25/25 blocks total); no customer files, VINs, or binaries were imported. See [HARLEY_DELPHI_OFFLINE.md](HARLEY_DELPHI_OFFLINE.md).

- [HarleyECUTool](https://github.com/rob9206/lawflo/tree/6255518dc9118d960efa42d6d9dc975926bbd579/ZOOSH_ECU-main/HarleyECUTool) describes a Delphi calibration/tune memory mapping and CAN read/write workflow. A repository example's extracted region matches the documented offset. The mapping is available in the offline workspace and a separate experimental source-scoped live Tools read/write path is now available; it is not part of the ordinary programming workflow. The source's license text also says personal/educational only, so no code or firmware was copied. See `HARLEY_TUNING.md`.

- [HarleyDroid EVO](https://github.com/QuickosssLabs/HarleyDroidEVO/tree/668b63efc05977eb65cb8e84e597ae2205355d4c), GPL-3.0-or-later, copyright 2010–2012 Stelian Pop and 2026 Quickosss: J1850 diagnostics and explicitly best-effort model/year-dependent HDLAN telemetry. Adapted for offline frame/capture analysis and a restricted read-only J1850 ELM327 serial session, synthetic tests only; source and implementation discrepancies and license are recorded in `HARLEY_TUNING.md`.

## Kawasaki Ninja 7 Hybrid read-only CAN diagnostics

[Matt Githens' Kawasaki CAN research](https://github.com/mgithens1/kawasaki-can-hack/tree/26820ddf88d682c7071b0825252c7fa0b82c709a), MIT (notice `LICENSES/Kawasaki-CAN-Hack-MIT.txt`), reports live observations of a Ninja 7 Hybrid, described as 2024+. GuzziOnBoard now exposes a **source-scoped read-only** profile in the desktop/local workstation: choose Kawasaki → year → Ninja 7 Hybrid, CAN SocketCAN channel, read-only mode. It uses the source's 500 kbit/s, request `0x764`, response `0x746`, zero-padded ISO-TP and KWP service payloads, not K-Line headers. The source does not establish applicability to every market/year/software. Verify the motorcycle and adapter independently; this implementation has **synthetic tests only**, not physical validation. Stop the engine, secure the motorcycle, and do not operate the app while riding.

The implemented allowlist is `10 80` session start, `1A 80` raw identification, `18 01` fault read, `3E` keepalive, and a fixed list of source-described `21` live PIDs. The source confirms a zero-DTC response; our strict interpretation of nonzero records follows its candidate parser and is not confirmed with a real nonzero capture. Raw identity is displayed as an ASCII candidate, not treated as a verified hardware or software identifier. Invalid, negative, wrong-ID and truncated responses are not promoted into readings. Gear, alternate speed and DTC status interpretation are explicitly uncertain. Different CAN IDs, service mode, simulator, security access, fault clears, routines, memory reads/writes and flashing remain blocked. Neither this profile nor its observed ECU IDs validates an XDF, checksum, security key, ECU image or calibration.

For tuning, [DensoToXDF](https://github.com/tientuk3/DensoToXDF/tree/15fdf85a8c1042c928a9e65ab5a68e354887226a) describes SuperH/M32R research across numerous 2002–2010 Kawasaki/Suzuki ECUs, not the Ninja 7 Hybrid. [M32R bootloader research](https://github.com/tientuk3/m32r-bootloader-protocol/tree/3bffab1ac370773de12bc144566d9559f012b128) describes bench read/write for at least Suzuki M32R ECUs and boot-pin/unlock requirements; it does **not** establish a Kawasaki fitment, compatible security code, checksum, recovery or this application's protocol. Neither repository has a detected license, so code, example firmware and definitions were not bundled. The Ninja 7 source reports its security algorithm unresolved and download unsupported, so it cannot substantiate a full tuning/flash unlock. User-supplied maps can be examined only through existing research-preview gates. Further unlock requires an exact ECU/firmware match, licensed definition and checksums, a documented memory protocol and safe recovery, and integration validation.

### Opt-in generic OBD-II over 11-bit CAN

The desktop workstation includes **Generic OBD-II 11-bit CAN (read-only,
ECU-only)** as an explicitly chosen profile for an ECU that actually supports
standard OBD-II/ISO 15765-4. This is not a model fitment claim, including for
the 2026 Ninja 650. It uses one selected 11-bit physical request/response pair
(`7E0`–`7E7` / corresponding `7E8`–`7EF`), zero padding and 500 kbit/s via a
compatible python-can adapter, **not** an ELM327 serial dongle. Configure the
adapter and correctly wired motorcycle connector for the vehicle; physical
CAN rate and connector wiring cannot be inferred from a plug. The default pair
is only a standard starting point, not evidence of a particular ECU's address.
No automatic address or bitrate scan is performed. On SocketCAN, configure the
interface's bitrate separately before connecting.

The connection requires a valid mode `01 00` supported-PID response. Only the
supported subset of a short standard mode 01 PID list and mode 03 stored
emission-related faults are requested. Only the selected responding ECU is
represented; an empty mode 03 answer does not establish that other modules,
pending faults or manufacturer-specific faults are clear. A timeout or
invalid response is an error, not a clean bill of health. This opt-in profile
can optionally query Mode 09 PID 00 and, only when advertised by its bitmap, read a 17-character VIN (PID 02) and/or up to four 16-byte calibration identifiers (PID 04) from that selected ECU. Unsupported fields are not requested. This vehicle-information response is not ECU identity or proof of vehicle fitment, and does not set the identified safety gate. VIN and raw responses can appear in session logs; treat logs as sensitive. Mode 09 is not supported by all ECUs; an unsupported or malformed response is an error. Standard command/decoder reference: [python-OBD at a378bdd8](https://github.com/brendan-w/python-OBD/tree/a378bdd81d58c67d08050e4244173a9a7dbda73d). This integration is not copied from that source and has only synthetic tests. It has no confirmed ECU identity, ECU image read, memory access, security, fault clear,
actuator control or writing. It cannot bypass a manufacturer's protocol or
security. GuzziOnBoard has only synthetic and virtual-CAN tests, no motorcycle
validation for this implementation.

Standard SAE mode 01 PID scaling is reused from our 2012 Daytona profile,
adapted from [daytona-kline](https://github.com/andrewwilke/daytona-kline/tree/d37e96718f5cd82ebde3297c1181c687a922ea32), copyright 2026 Andrew Wilke, GPL-3.0-or-later; see `LICENSES/Daytona-Kline-GPL-3.0.txt`. [RyoheiHashimoto/obd2](https://github.com/RyoheiHashimoto/obd2) describes standard OBD CAN physical addressing and supported-PID discovery; it is a protocol reference, not a bike-fitment source and no code was copied from it.

## 2012 Versys 650 and 2011 GSX-R600 K-Line

[Aster94's Keyword-Protocol-2000, revision 94c4ff06](https://github.com/aster94/Keyword-Protocol-2000/tree/94c4ff0675cc24d7b21c98da0fca2d14b892d5f3), reports successful tests of **2012 Kawasaki Versys 650** and **2011 Suzuki GSX-R600**. Its `ISO.h`, `KWP2000.cpp` and `KWP2000.h` contain Aster94's MIT notices; the repository also contains a GPL-3.0 license. Both notices are included in `LICENSES/Keyword-Protocol-2000-source-MIT.txt` and `LICENSES/Keyword-Protocol-2000-GPL-3.0.txt`. This desktop adaptation has synthetic protocol tests only; no motorcycle, market, ECU part number, software revision, or calibration has been validated by GuzziOnBoard. Do not extend the selections to other model years, models or the 2026 Ninja 650. Stop the engine and secure the motorcycle before connecting; never operate the workstation while riding.

Select the exact make/model/year, an appropriate isolated K-Line-to-USB adapter and bike-specific diagnostic harness, read-only mode, and the profile-default handshake. Both profiles use 10400 baud, 1-second idle, 25/25 ms fast init, source address F1, ECU address 11 (Versys) or 12 (GSX-R), and require an addressed `C1 EA 8F` wake response. They use source-described, explicitly length-prefixed KWP frames with checksum/address/response validation. Other key bytes are rejected rather than inventing negotiated formats; a real ECU using different keys will not connect. The Versys starts `10 80`, reads the fixed `21 04/05/06/07/09/0B/0C` list, and polls `21 0B` for keepalive. The GSX-R queries `21 08` once per live-data poll and expects the emulator's full 50-byte sensor-data block; `3E 01` is its source keepalive. Only these exchanges are permitted, not DTC, clear, security, memory, write or programming services. No ECU identification or simulator is claimed.

These numbers are **candidate source conversions**, not independent calibrations. The source's C++ stores several results in integer types; the workstation shows fractional arithmetic in some cases rather than reproducing every truncation or unsigned wrap. For Versys speed and throttle it displays the first source byte (up to two response bytes accepted), and for GSX-R battery it deliberately displays the raw byte: the source labels its `byte*100/126` output as voltage but its units are unclear. The GSX-R displayed fields all carry the actual local ID `08`; raw samples contain the individual source-offset bytes, not the full snapshot. The separate 2007 SV650AK7 source uses different conversions and explicitly warns that some are inaccurate; see its scoped live profile below. Missing, truncated, unexpected, wrong-address or invalid-checksum data is rejected. Uncertain values do not drive the workstation's engine/battery safety state.

### Honda flash-reader research, not an enabled feature

[WiseNoodle/honda-moto-ecu-suite at 85431bd8](https://github.com/WiseNoodle/honda-moto-ecu-suite/tree/85431bd831b2c50a640fac35dccf36c09df20c07), GPL-3.0, describes a Honda K-Line tool for 2007–2018; its README explicitly marks **EEPROM read/write and flash writing broken**. Its flash-read code has an ignition cycle, two security messages, then `82 82 00` reads in decreasing block sizes until a read fails. Its checksum table is not an exact, verified per-ECU read geometry or an assurance that failure means an image is complete. Its protocol has informed the separate, explicitly confirmed MGZ research reader below. Its generic open-ended read is not enabled: precise ECU identity, bounds and response semantics are not established for the other supported models. An ECU checksum listing, security exchange or partial file is not proof of a complete memory dump, and this source does not establish Kawasaki support.


## Honda CB500F DashBle: ECU-only read-only K-Line

[DashBle at 9c65818d](https://github.com/atoid/DashBle/tree/9c65818d13dde39b8d8203736b43109eb84a9651) and [Dash at 532d0f4f](https://github.com/atoid/Dash/tree/532d0f4fef1b2e11a15f1c6663fb5351757f87b8), copyright 2018 atoid, MIT (`LICENSES/DashBle-MIT.txt`), describe a CB500F and include complete checksum-valid table 11 and D1 examples. **The source does not identify the bike's year, market, ECU part or software.** The desktop offers an explicit **ECU-only** `Honda CB500F DashBle` profile, not an automatic model/year association or a claim that all CB500Fs or any particular MGZ-A03 use this protocol. The underlying integration has synthetic tests and tests against the source's published bytes only; GuzziOnBoard has not tested it on hardware. Select the profile via the ECU override, physical K-Line adapter and read-only mode. Stop the engine, secure the motorcycle and never use the app while riding.

The source's 10400-baud wake uses 70 ms low, 130 ms high, `FE 04 FF FF`, 50 ms delay and `72 05 00 F0 99`; the workstation requires the corroborated Honda `02 04 00 FA` init response. It restricts requests to `72 05 71 11 07`, `72 05 71 D1 47`, and `72 05 71 00 18` for a candidate raw ECM ID. The latter interpretation comes from a separate HondaECU source and is not confirmed for the DashBle bike. Table 11 is exactly 25 bytes and D1 exactly 11 bytes, unlike the 2005 CBR600RR's table layouts. Response address, table, length and checksum are checked. Each selected table is requested once per poll; sensor and status failures are isolated. The TPS byte and D1 engine byte are displayed **raw**; the source notes several D1 engine-byte values, so these are not binary engine-state determinations. Gear/clutch text is a candidate, not confirmed gear position. Unknown bytes and guessed AFR/consumption are not decoded. These values cannot satisfy safety-state checks. The five-byte table-00 value is a raw candidate, not a confirmed part number or programming identity. No fault memory, arbitrary request, ECU flash writing or simulator is provided. A separate experimental read attempt is available only for four exact source-reported live MGZ candidates, as described below.


### Experimental MGZ ECU-image read attempt

The `Honda CB500F DashBle` ECU-only profile has a **separately confirmed, read-only research attempt** for exactly four source-reported ECM IDs: `01 01 25 05 01` (38770-MGZ-A03), `01 01 25 0B 01` (C02), `01 01 25 0B 02` (C03), and `01 01 25 01 01` (D02). HondaECU associates these parts with CB500F / CBR500R 2013–2016. Its table records ID offset `0x17FC7` and checksum location `0x3FFF8` for each; the four source example images are each 256 KiB, contain the respective ID at that offset and have an 8-bit whole-image sum of zero. No example image is bundled. The existing offline A03 builder remains locked to its own original-image and XDF hashes; the additional IDs do not unlock it. These source claims do not prove a particular attached bike is one of these ECUs or that this read sequence works on them. The session re-queries table 00 and **requires the five-byte match before any security or memory request**. It then sends the fixed two-message security exchange from [WiseNoodle/honda-moto-ecu-suite at 85431bd8](https://github.com/WiseNoodle/honda-moto-ecu-suite/tree/85431bd831b2c50a640fac35dccf36c09df20c07), GPL-3.0 (`LICENSES/Honda-Moto-ECU-Suite-GPL-3.0.txt`), and fixed sequential `82 82 00` block reads using the response/address framing documented by [PhatDatPQ/eculib at 7921cc46](https://github.com/PhatDatPQ/eculib/tree/7921cc46551fd26d487ec778e8822ace4777899e), MIT (`LICENSES/eculib-PhatDatPQ-MIT.txt`). We include both licenses; no ECU firmware was bundled.

This project has **not tested the security exchange, transport, timing or read against a real ECU**. The source tool explicitly reports its EEPROM read/write and flash writing broken; its flash-read loop does not by itself prove completeness. An incorrect/unsupported security sequence could be rejected or cause a lockout; **there are no automatic retries**, and the attempt stops on the first mismatch, bad checksum, truncated block, or error. It sends no erase, write, EEPROM, actuator or arbitrary-address command. The read is available only in physical K-Line read-only mode after a separate acknowledgement in the Firmware view. Keep engine stopped, ignition and adapter powered, use stable battery/bench power, and disable computer sleep. Progress is source-based, not a duration guarantee.

The program reads only the fixed 0–`0x3FFFF` range in eight-byte blocks, matching the source's initial block size, checks each framed reply, then requires the image ID at `0x17FC7` to match the live candidate and the whole-image sum to be zero. Failure produces no output file. Success writes a uniquely named **research file**, including the observed ID and source part candidate in metadata, with `verified_backup: false`. Read replies do not echo the requested address in this implementation; sequential request/response association is assumed, not independently verified. A checksum and matching bytes are not proof of completeness, provenance, fitment or flash safety. The implementation deliberately cannot create a verified backup or base map for this profile, and ECU writing remains blocked. This is not support for other MGZ IDs, other Hondas, or the 2026 Ninja 650.


### Separate Honda source-ID image-read attempt

The three VFR MGE candidates and their 128-byte request policy come from a different [HondaECU fork](HONDA_VFR_RESEARCH.md), not the WiseNoodle list described below.

The desktop also offers an explicit **ECU-only** override, `Honda PGM-FI
(ECU-only experimental image read)`. This is separate from the bike-specific
Garage diagnostic profiles and does not reuse their live sensor decoders. It
requires physical 10400-baud K-Line, read-only mode, the profile-default wake,
and a separately confirmed read. It requests only table 00 for a candidate ID
before the security exchange; unsupported IDs stop before security. The 60
source-table or source-example-inferred ID candidates and corresponding image ID offsets are below. The MFL,
MGP, MKF, KPP, K0F, KYK and three MGE offsets are inferred from example images. Eleven additional associations are inferred from named examples and one table-ID MKF association uses a family offset despite a conflict; see [the candidate details](HONDA_VFR_RESEARCH.md#additional-source-example-candidates). Two additional entries, MGE-D02 and MFJ-D42, are source-table ID and offset associations with source-described model sizes but no examples independently checked; the remaining table offsets were also checked against examples.

| Source-reported part candidates | Five-byte ECM IDs | Image ID offset |
|---|---|---|
| MGZ-A03 / C02 / C03 / D02 | `0101250501`, `0101250B01`, `0101250B02`, `0101250101` | `0x17FC7` |
| MEL-D21 / F21 / A21 / A22 / L22 | `01002B0101`, `01002B0301`, `01002B0401`, `01002B0402`, `01002B0502` | `0x23381` |
| MFL-622 / 644 / 671 / 741 / 761 / A21 / D21 | `01005E0301`, `01005E0103`, `01005E0401`, `0100B00301`, `0100B00102`, `0100B70401`, `0100B70101` | `0x2880A` (inferred) |
| MFL-691 / 861 / 871 / F21 / L21 (example-only; table conflicts) | `0100B00401`, `0100B00501`, `0100B00801`, `0100B70301`, `0100B70501` | `0x2880A` (inferred) |
| MFL-773 (commented out in upstream ID table) | `01005E0503` | `0x2880A` (inferred) |
| MGP-D01 / F01 / A01 / L01 | `0100F30101`, `0100F30301`, `0100F30401`, `0100F30501` | `0x29089` (inferred) |
| MGP-D62 / F63 / A92 | `0101830101`, `0101830302`, `0101830401` | `0x26215` (inferred) |
| MKF-D43 | `0102490101` | `0x7C745` (inferred; 1 MiB example) |
| MKF-L13 example / table (conflicting IDs) | `0102480501` / `0102490501` | `0x7C745` (example-inferred / family-inferred; 1 MiB) |
| MGE-D02 | `0100AA0102` | `0x7FF5C` (source table, no independently checked sample; 1 MiB source model size) |
| MFJ-D42 | `01007C0102` | `0x25439` (source table, no independently checked sample; 256 KiB source family size) |
| MGE-773 / 701 / D41 | `0100AA0501`, `0100AA0601`, `4801011901` | `0x36B57` / `0x36B7F` / `0x3A563` (inferred from AlexKovalevich fork examples) |
| MNF-F01 / D01 (table); MFN-F01 / D01 (example filenames) | `01006A0301`, `01006A0101` | `0x21C92` |
| MJE-T15 / T52 (example-only) | `01014E0D03`, `01019C0D02` | `0x15F72` (inferred) |
| MJE-G52 / D41 / G12 | `01019C1201`, `01019C0101`, `01014E1201` | `0x15F72` |
| MGM-D11 | `0100E00101` | `0x2290F` |
| MFJ-A02 (example-only) | `0100330401` | `0x280B5` (inferred) |
| MFJ-D04 / F03 | `0100330103`, `0100330302` | `0x280B5` |
| MJW-DR1 (example-only) | `0102F20111` | `0x18BB7` (inferred) |
| MJW-AQ1 | `0102F20511` | `0x18BB7` |
| KYJ-922 | `0100B80502` | `0xC3EE` (56 KiB example) |
| KPP-602 (example-only) | `0101110F01` | `0xC3CC` (inferred; 56 KiB example) |
| KPP-N02 / T03 | `0100FA1001`, `0100C50D02` | `0xC3CC` (inferred; 56 KiB examples) |
| K26-911 / 931 | `0101350501`, `0101350101` | `0x97CD` in 48 KiB examples |
| K26-B13 / C31 | `0102130501`, `0102570501` | `0x23B8`, `0x260C` in 64 KiB examples |
| K0F-A01 | `0102CA0501` | `0x3233` (inferred; 96 KiB example) |
| KYK-D12 | `0102DE0501` | `0x3319` (inferred; 64 KiB example) |

[HondaECU's ECM ID table](https://github.com/WiseNoodle/honda-moto-ecu-suite/blob/85431bd831b2c50a640fac35dccf36c09df20c07/src/ecmids.py) and source-named example images associate these IDs with CB500F/CBR500R, CBR1000RR, CB650F/CBR650F, CBR600F, CBR600RR, CBR250R, CBR150R/CS150R, MSX125, CB1000R, Z125 and CRF110 variants. The ID table calls the CB1000R parts MNF-D01/F01, while the matching example filenames call them MFN-D01/F01; both labels are retained in read metadata. For the original 43 WiseNoodle-derived candidates we inspected the source examples: 33 listed samples are 256 KiB, three are 56 KiB, two are 48 KiB, three are 64 KiB, one is 96 KiB and one is 1 MiB; each has the matching ID at the table-listed or example-inferred file offset above and a zero whole-file byte sum. Except for the MSX IDs, this experimental reader starts at `0x0000` and stops at the example-file length; for the 56 KiB examples that means `0x0000`–`0xDFFF`. For K26-911/931 it uses `0x4000`–`0xFFFF`, and for K26-B13/C31 it uses `0x8000`–`0x17FFF`: these starts are an inference from the source ID table's `offset` fields, not a source-confirmed read map. The source read UI defaults to zero, but permits other start addresses and does not establish the origin of these example files. Both starts and sample-length bounds are assumptions, not proof of the ECU's physical memory layout or a complete image. Output metadata records these assumptions. The MKF-D43, both MKF-L13 candidates, and table-only MGE-D02 1 MiB attempts each use 131,072 sequential eight-byte requests, may take a long time, and session logs can contain raw image bytes; provide stable power and protect the logs. The MFL-773 association is commented out in the upstream ID table, though its named example matches; output metadata flags its upstream status. The source table also has commented alternative part associations for some MFL IDs; the separately named example images for MFL-631, -691, -702, -861, -871 and -F21 do not match those commented associations at the observed offset. The listed part is therefore only a candidate, not a unique part identification; check the physical label. We do **not** redistribute the examples. The source's checksum and ID observations inform the bounded read but do not establish actual memory completeness or compatibility of this separate implementation. For the WiseNoodle-derived candidates it uses the same two-message security sequence and eight-byte block requests described above; replies do not echo requested addresses. A failed or truncated read does not produce a research file. A successful file records its observed ID and *source part candidate*, not a verified part identification, and cannot become a verified backup/base map. No read evidence is promoted or automatically shared. No ECU write or recovery is implemented.

**Synthetic tests only:** GuzziOnBoard has not tested this session or these IDs on physical hardware. The source tool explicitly reports ECU flash writing and EEPROM read/write broken. Its generic flash-read loop does not independently prove that this bounded read captures a complete image, and its security exchange could be rejected or cause a lockout. Keep the engine stopped and power stable, confirm wiring and the actual ECU label, and do not assume the listed years or a BikeStudio fitment are proof that the connected ECU supports this operation.

## BRT Juken 5 aftermarket ECU map research

[cfbird/juken5 at 8585b947](https://github.com/cfbird/juken5/tree/8585b94715e5db01eb37bdd81c7b0a0a91c1d739), copyright 2026 Charles Bird, MIT (`LICENSES/Juken5-MIT.txt`), reverse-engineers an aftermarket Juken 5 PC application. It explicitly reports **no testing against real hardware**, unconfirmed sensor field order/scaling, guessed bulk map encoding and unconfirmed cell orientation. The desktop/hosted Tools panel accepts only a user-supplied exactly 10,248-byte candidate raw core block and interprets the source's five consecutive 1,281-cell arrays: signed little-endian 16-bit FuelBase, unsigned 16-bit InjTmg and IgnTmg, and 8-bit FuelCor1 and FuelCorTB1. It reports ranges and can export one table as a **linear-index, raw-value CSV**. No data leaves the browser, and the original is not changed. Size, byte order and plausible values do not identify a controller or establish encoding, orientation, units, calibration safety or completeness. This is not an ECU connection, an ECU flash image, an edit/build tool or a flash-ready tune. Bulk protocol, live data and ECU programming are not implemented here.

### Further source leads: CCM / Husqvarna and Mikuni

[gobftald/CCM450-diag at 43104d2c](https://github.com/gobftald/CCM450-diag/tree/43104d2cfca93368b3eac2f396e65754e1493728) reports the author's own CCM 450 Adventure Keihin KMSK16 investigation and reports the Husqvarna 449/511 community subsequently confirmed the same ECU, software and access code. The repository describes a diagnostic gateway as a planned milestone and includes job notes; no repository-level license was found. We have not incorporated its code, job tables or keys, and have not established the precise wake, tested read-only requests, or ECU image geometry needed for a GuzziOnBoard session. Those motorcycle connections therefore remain unimplemented; this is a lead for future investigation, not a negative claim about the author's results.

[f6hic/iBeatRedux at 01f4bade](https://github.com/f6hic/iBeatRedux/tree/01f4bade90f394d8a2c6474d8c8ff13a5cb0e5a0) describes work around Mikuni iBeat but contains decompiled and original application files with no repository-level reuse license identified. No code or binary assets from it have been incorporated, and no motorcycle connection is claimed from it. The separate [Suzuki-SDL-Viewer at fcba84e1](https://github.com/lostconsequently/Suzuki-SDL-Viewer/tree/fcba84e18f0ae674967dd7f9488866f4d313d890) reports testing its SDL protocol on a 1997 Suzuki Swift car; that does not establish motorcycle fitment.

## Yamaha MT-03 660 (2010) dashboard-stream observation

The local Linux workstation's **Discovery → Yamaha MT-03 660 (2010)** panel
listens for two seconds at 16064 baud on an explicitly selected FTDI `/dev/ttyUSB*`
port. It follows [smiddelkoop/yamaha-kline-ubuntu at 0f7fef82](https://github.com/smiddelkoop/yamaha-kline-ubuntu/tree/0f7fef82d1987923198b53ffa001d09ed1ceae4e),
copyright 2026 Sven Middelkoop, MIT (`LICENSES/Yamaha-KLine-Ubuntu-MIT.txt`).
The source credits terrafirma2021's Yamaha K-Line Tool and Sniffer, reports
real-log validation and MT-03 660 2010 testing, and describes other pre-2015
Euro 3 bikes as possible applications. This integration is intentionally scoped
to the explicitly selected, source-tested MT-03; it has **synthetic tests only**.
It requires the bike's instrument panel to already be polling the ECU and the
operator to verify the FTDI KKL interface, diagnostic connector and wiring.
Selecting the tool does not identify a bike or establish compatibility with
another Yamaha. Opening a serial adapter can change modem/electrical control
lines; verify its K-Line interface before connecting.

The app uses a bounded sliding checksum synchronizer for source-described five-
or six-byte frames, excludes a couple of source-described noise patterns, and
shows the last candidate in the current window with its raw bytes. It reports
RPM as a candidate, speed and temperature bytes raw, `0xFF` temperature as a
source-reported unavailable candidate, and the status byte raw. No fault-code
meaning or temperature scaling is asserted. A matching additive checksum does
not prove alignment or that a frame is telemetry: immobilizer and other traffic
can accidentally match. An empty window clears the result. The app sends no
request bytes, wake-up, ECU command or immobilizer operation; it cannot read a
memory image, clear faults or tune the ECU. This is not a safety instrument.

### More standard OBD channels across compatible motorcycles

The opt-in generic OBD CAN profile also offers engine runtime (PID `1F`), fuel
level (`2F`), barometric pressure (`33`), control-module voltage (`42`), oil
temperature (`5C`) and fuel rate (`5E`), using standard OBD response lengths and
scaling. These channels are disabled by default and will only be queried if the
selected ECU advertises them. Additional support bitmaps (`20`, then `40`)
are queried lazily and only when the previous bitmap advertises continuation;
a malformed bitmap does not authorize a subsequent value request. Neither
support bits nor standard formulas prove a particular motorcycle's fitment or
that its sensors are accurate. [python-OBD at a378bdd8](https://github.com/brendan-w/python-OBD/tree/a378bdd81d58c67d08050e4244173a9a7dbda73d)
is a standard command reference. A separate [KTM-OBD project at cc0e7a23](https://github.com/ktmrc3902022/KTM-OBD/tree/cc0e7a23802f4796361a0138fd4d96f642580f27)
targets the 2022 RC 390 using an OBDLink Bluetooth adapter, but does not
establish that this project's SocketCAN integration or any specific PID works
on that motorcycle; no code was copied and no model-specific connection was
enabled from it.

## Honda PGM-FI K-Line: source-listed diagnostic attempts

[MCU Innovations](https://mcuinnovations.com/news/protocol-honda_keihin_kline_pgmfi/)
lists Honda models and years under its **Honda Keihin KLINE PGMFI** protocol.
The catalog includes 61 distinct Honda model labels, including extensions from a newer MCU Innovations list and a separate FI Honda diagnostic vendor, as **unknown-confidence,
read-only attempts**, not as confirmed compatibility. The source's commercial
protocol list is evidence of its own coverage; it does not establish that this
workstation's diagnostic tables or initialization work on every listed ECU,
market or variant. It does not authorize any memory or tuning operations.
Previously supported Honda profiles are unchanged.

The diagnostic table request format and fixed table list follow
[WiseNoodle/honda-moto-ecu-suite](https://github.com/WiseNoodle/honda-moto-ecu-suite/tree/85431bd831b2c50a640fac35dccf36c09df20c07)
(GPL-3.0, `LICENSES/Honda-Moto-ECU-Suite-GPL-3.0.txt`). It probes these tables
because different ECUs answer different sets. Select a cataloged Honda model
and year, read-only physical K-Line, and the profile-default initialization.
After an exact initialization response, the Live page can request the fixed
`10`, `11`, `17`, `20`, `21`, `60`, `61`, `67`, `70`, `71`, `D0`, and `D1`
diagnostic tables **individually**. Only table 10 is selected by default; no
automatic scan of every table occurs. A missing, invalid or unselected table
is not represented as a successful zero. The unaltered table payload is shown.
Optional engine-speed and temperature candidates for tables 10, 11 and 17 are based
on other source layouts; the temperature may be coolant or oil depending on
ECU. They are not used for safety gating. Table `00` is queried for an
unverified five-byte ECM ID candidate and session keepalive, not a confirmed
part number. Wire frames are length-, table-, and checksum-checked. There are
no arbitrary table requests, clearing, reset, programming, ECU image reads,
or simulator for this profile. A diagnostic table is not an ECU flash dump.

**No bike has been physically tested by GuzziOnBoard for this profile.** The
These model labels are source-listed targets for a live attempt, not individually verified
motorcycles. Individual response and sensor compatibility may differ.
Secure the motorcycle, use the correct diagnostic connector and transceiver, and
never operate the app while riding.

## Suzuki GSX-R1000 2004 raw SDS snapshot

[uronour/suzuki-Kawasaki-ecu-tool](https://github.com/uronour/suzuki-Kawasaki-ecu-tool/tree/4f92cc2adab254595b08c21e2c90b4c57d2e9cc6)
reports live SDS tests on a 2004 GSX-R1000. Its README reserves all rights; no
source code or captured data from that repository is copied here. The
independently implemented attempt uses a 10400-baud physical K-Line,
addressed fast initialization to ECU `12`, and only the source-described
`21 08` snapshot. No DTC, security, memory, clear or stop commands are sent.
The source's documentation and implementation disagree on offset bases and
response-length checks; therefore only raw snapshot bytes are displayed and
no sensor values are claimed. It reports `23` memory read does not work outside
boot/flash mode; this integration does not attempt it. The new implementation
is synthetic-tested only and the exact ECU and market remain unverified.

## Ducati Mitsubishi broadcast observation

The desktop **Discovery → Motorcycle CAN live broadcast observation** panel
now includes the existing MIT-licensed
[DucatiPanigaleCanBus](https://github.com/renatobo/DucatiPanigaleCanBus/tree/03e7127c69ee3398c03076352ac93bbd3f795ce2)
decoder for a bounded live receive-only SocketCAN window. Upstream names the
Panigale 899/959/1199/1199S/1199R/1299/1299S/R/Superleggera, Multistrada 1200
(2010–14), Diavel, Diavel Strada and Diavel DS as target examples. This is not
proof of exact fitment or a bike count validated by this project. Configure
the interface and 500 kbit/s bitrate in the OS first and explicitly confirm
wiring and limitations. It filters the three source IDs, excludes transmit,
extended, remote, error, and CAN-FD frames, and displays only fresh window
values with raw bytes. The app sends no CAN frames, although a normal adapter
can still ACK traffic unless separately configured listen-only. No ECU
identification, requests, fault operations, memory or flashing are provided.
The integration is synthetic-tested only. The hosted demo cannot access
hardware.


### Suzuki SV650 SDS live sessions

* [SV650overlay](https://github.com/BananaJoh/sv650overlay/tree/cc80f0d35abd60255bbcd74cdddef515ed4945ce) reports an operating **2007 SV650AK7**, and provides the wake and sensor conversions used here (GPL-3.0; `LICENSES/SV650overlay-GPL-3.0.txt`). We use a six-second idle, 25/25 ms fast wake, `81 12 F1 81 05`, and the fixed `21 08` read. RPM, TPS, temperatures, battery and the gear/status byte are **candidates**, not verified measurements or safety inputs; the source itself cautions that some conversions are inaccurate. RPM uses only the high byte.
* [synfinatic/sv650sds](https://github.com/synfinatic/sv650sds/tree/bacf803a9056241ef270acf0e7e31467961aeba5) describes communication with **2003–2005 SV650** and supplies a raw `21 08` capture from ECU 32920-17G2. Source is GPL-3.0 (`LICENSES/SV650SDS-GPL-3.0.txt`). The separate session returns only raw bytes and never uses the AK7 conversions. The documented model-year range is not a hardware test of every bike.
* [aollin/racechrono-ble-diy-device](https://github.com/aollin/racechrono-ble-diy-device/tree/2b6bd28c6e0ad95c559d23033fd45df8cc8d4808) — RaceChrono BLE DIY transport API (service 0x1FF8, CAN char 0x0001 raw frames, filter char 0x0002, GPS chars 0x0003/0x0004) with reference firmware; **no bike-specific CAN IDs or captures** (KTM test bike mentioned, nothing decoded). Treated as open per the standing license policy; transport facts cited only. Not used for any decoder.
* [NetworkDir/moto-ecu-checksum](https://github.com/NetworkDir/moto-ecu-checksum/tree/43ccc5f3663e2a175b7217f802bc302830e6862b) — ECU image checksum verify/repair tooling (Bosch MSE6/8/MG1, Yamaha MT, Honda Keihin, Dell'Orto, QH250, Italjet/Suzuki). No license stated, treated as open per project policy. Verify and author-confirmed repair algorithms reimplemented (`guzzionboard/ecu_image_checksums.py`); repair is opt-in per the write-class policy (usable when the author indicates success — here byte-identical vs. commercial tools / flashed-and-running); the app itself performs no ECU writes.
* [pacdavid1/buell-xb12x-logger](https://github.com/pacdavid1/buell-xb12x-logger/tree/45a762442fb3018500f9dcc789725d4383de4332) — **MIT** (`LICENSES/Buell-XB12X-Logger-MIT.txt`) — documents the Buell XB12X IDS **DDFI-2** serial protocol end-to-end: PDU envelope `01 SRC DST LEN FF 02 payload 03 XOR-CS` at 9600 8N1 (tester 0x00 / ECM 0x42), commands GET 0x52 (EEPROM read, max 16 B/chunk), VERSION 0x56, RT_DATA 0x43, ACK 0x06; BUEIB 6-page/1206-byte EEPROM map; the full DDFI-2 real-time field table in `ecu_defs/rtdata.xml` (75 fields with offset/scale/translate). Used read-only: offline decoder `guzzionboard/buell_ddfi2_serial.py` (PDU parse, GET/RT decode, passive `decode_capture`) plus a multi-brand panel option. The upstream **CMD_SET 0x57 EEPROM write is NOT implemented** — write stays out of scope.
* [AutotronicCommunity/Honda_Keihin_KLine_Protocol](https://github.com/AutotronicCommunity/Honda_Keihin_KLine_Protocol) documents the Honda Keihin K-Line diagnostic procedure (10400 8N1, wake `FE 04 72 8C`, init `72 05 00 F0 99`, `72 NN QQ ZZ CS` requests with two's-complement checksum) and ships a captured K25 request/response transcript (`REQUEST - RESPONSE ECU HONDA K25 901.txt`). Treated as open per the standing license policy (modifiable/removable later if the author advises otherwise); protocol facts and captured frames cited, decoder independently reimplemented. Read-only research; the clear-DTC query 0x60 is a write and is not implemented.
* [AutotronicCommunity/Protokol-Live-Data-PGM-FI-Honda-Bike](https://github.com/AutotronicCommunity/Protokol-Live-Data-PGM-FI-Honda-Bike) (poster PNG) gives per-table live-data formulas (tables 10/11/13/17/20/21/D1 and aliases), used as candidate-grade field maps in `guzzionboard/honda_keihin_kline.py` and the multi-brand offline panel. [Protokol-Diagnostik-PGMFI-Honda-Bike](https://github.com/AutotronicCommunity/Protokol-Diagnostik-PGMFI-Honda-Bike) (poster PNG) gives the 73/74 DTC layouts and PC817 K-Line interface schematics. Treated as open per the standing license policy; cited only.
* [AutotronicCommunity/dtc_honda](https://github.com/AutotronicCommunity/dtc_honda) and [dtc-yamaha](https://github.com/AutotronicCommunity/dtc-yamaha) are manufacturer DTC ↔ OBD2 P-code dictionaries; transcribed with citation into `guzzionboard/catalog/dtc_manufacturer.json`. Treated as open per the standing license policy.
* [AutotronicCommunity/DATABASE_KONEKSI_YAMAHA](https://github.com/AutotronicCommunity/DATABASE_KONEKSI_YAMAHA) maps 101 Yamaha part codes to models/years and connection type (K-Line vs CANBUS). Cited on the Yamaha/Suzuki/Kawasaki research profiles; treated as open per the standing license policy.
* [AutotronicCommunity/ScantoolHonda](https://github.com/AutotronicCommunity/ScantoolHonda) and [scantoolHondaEsp32](https://github.com/AutotronicCommunity/scantoolHondaEsp32) implement the same Keihin K-Line table-17 reads on ESP32; field offsets cross-checked against the poster. Treated as open per the standing license policy; cited only. Flash/unlock tools under this account (YamahaFlasher, ShindengenFlasher, SIMPLE-REMAP, CopyPaste24C02, hex2id_keihin_keyless, ARDUINO_READ_ECU_MX_KING_V1) remain citation-only: no author-verified success evidence (Round 17), and any future use would be experimental-flagged under the 2026-11-04 scope update. Odometer/flash-count/license-crack repos (ODOMETER-FILE-GENERATOR, APP-EDIT-FLASH-COUNT, License-Tuner-Pro-RT, licenseRFPv3) stay excluded outright.

Both profiles accept only addressed, checksum-valid 57-byte all-sensors responses; are read-only and restricted to the selected source model/year; and expose neither DTC, ECU identification, memory, control, nor flashing. GuzziOnBoard adaptations have synthetic tests and **no physical validation**. A K-Line adapter, appropriate connector and correct wiring are required.


### Expanded Honda, Suzuki and Harley source-listed attempts

The [current MCU Innovations Honda Keihin PGM-FI list](https://mcuinnovations.com/vehicles/protocols/honda_keihin_kline_pgmfi/) adds model years and HRC/CRF/150cc variants. An independent [FI Honda diagnostic product list](https://www.obd2tool.com/goods-5014-OBD+Tool+For+Fuel+Injected+Honda+Motorcycles+Support+Multi-languages.html) lists additional Goldwing, NC700, Shadow Aero (fuel-injected only), VFR1200FD and other models. These product lists describe other tools, not proven compatibility of this session. Unsupported table responses remain errors; candidate IDs do not enable programming. [AiM’s HDS decoder list](https://www.aimtechnologies.com/support/stockecu/HondaCBR-RR_600_2003-2005+CBR-RR1000_2004-2015_100_eng.pdf) explicitly excludes HRC ECUs older than its listed 2013 CBR600RR D11 and 2014 CBR1000RR coverage, whereas MCU lists some earlier HRC variants; those vendor scopes differ and neither proves this integration works.

[AiM's Suzuki SDS fitment list](https://support.aimshop.com/downloads/stockEcu/bike/suzuki/Suzuki_SDS_Protocol_102_eng.pdf) lists GSX-R600/750 (2006–2016), GSX-R1000 (2005–2016), and GSX-R1300 Hayabusa (2008–2016). A separate raw-snapshot profile attempts the `21 08` request evidenced by the earlier Suzuki sources. AiM does not establish that exact frame format or length on every listed bike; unexpected responses fail rather than being decoded. Existing narrower 2011 GSX-R600 and 2004 GSX-R1000 profiles remain unchanged. No identity, faults, memory, or tuning is offered by this new profile.

[Dynojet's Delphi CAN product fitment list](https://www.dynojet.com/harley-davidson-power-vision-delphi-can-black-1/) supplies 80 named Harley models across 2011–2022, including the 2014–2020 range described by the separate lawflo Delphi research. They now offer the existing limited identity/raw-DID CAN attempt in Garage. Dynojet does not establish that GuzziOnBoard's DIDs, addresses, or default session work on each ECU. Tester-present may fail and subsequent requests may require authentication; this Garage profile does not perform memory reading or flashing. A separate experimental source-scoped Tools path does, with an authorized capture and the limitations in `HARLEY_TUNING.md`. ECU-only override remains available.

Every expanded profile has synthetic tests and no GuzziOnBoard hardware validation. Commercial fitment lists and a successful synthetic response are not evidence of a successful connection on a physical bike.


### Additional Kawasaki KDS and Harley J1850 source-listed models

A [Kawasaki diagnostic product application list](https://orebrobildiagnos.se/en/product/obd-scan-tool-for-kawasaki-motorcycles/) names 37 road/off-road model labels. Their Garage selections attempt the 10400-baud 2012 Versys KDS framing with a fixed `10 80` session start and optional `21 04/05/06/07/09/0B/0C` reads. The vendor list does not establish that those exact messages or lengths work on the listed ECUs. This session returns raw bytes only, rejects wrong checksums, addresses, services and lengths, and does not infer sensor or safety values. Some listed models can use different interfaces or carbureted variants; verify the exact bike and harness. It offers no DTCs, ECU image, writes or simulator. The 2006 ER-6n and 2012 Versys 650 existing source-scoped profiles remain unchanged.

[Dynojet's Delphi J1850 fitment list](https://www.dynojet.com/harley-davidson-power-vision-delphi-j1850-black-1/) names 121 model labels in several Harley families for its product. The existing HarleyDroid J1850 research path now permits source-listed vehicle selections as well as the ECU-only override. It can attempt read-only live broadcasts, identification fragments and fault queries, but missing responses are not clean results and data layouts may vary. The Dynojet list is evidence about its product, not proof this integration supports each ECU; select fuel-injected Delphi versions only. Both integrations here have synthetic tests and no physical GuzziOnBoard testing. Neither of these Garage diagnostic sessions reads ECU memory or supports programming; the separate experimental Delphi CAN Tools path is described in `HARLEY_TUNING.md`.


### Additional Honda ECU list and Dynojet Delphi CAN years

[HondaECU-1 at b59ae98](https://github.com/aeaphichart/HondaECU-1/tree/b59ae98baf092def23d7c34d5ef5f43bd6aba952) lists Honda model/year and Keihin ECU examples in its checksum table and describes K-Line access. Sixteen additional model labels can select the existing PGM-FI read-only attempt. MSX125 and CRF250R preserve the exact listed years rather than filling gaps. Source-listed checksum locations are available only for research-copy review, and are not used to enable memory writes; the source does not establish our diagnostic tables for every ECU. [Dynojet lists the CRF110F for its Power Vision](https://www.dynojet.com/power-vision-3-for-2019-2020-honda-crf110f-pv3-16-07/) for 2019–2024, while HondaECU-1 explicitly lists a 2019 K-Line ECU; later years may differ. All of these GuzziOnBoard attempts have synthetic tests only and no physical validation.

Dynojet’s Delphi CAN product list includes 2011–2013 Softail/Dyna fitments and the 2021–2022 Iron 883 and Forty-Eight, plus the 2021 Iron 1200. The exact product-listed years now route to the existing fixed DID research session. The separate DID source describes approximately 2014–2020, so it is particularly important to regard earlier/later ECU behavior and raw DIDs as unverified. No new memory or tuning access is enabled.

### BRT Juken 5 write-encoding lead (2026-10-31)

[cfbird/juken5 `8585b947`](https://github.com/cfbird/juken5/tree/8585b94715e5db01eb37bdd81c7b0a0a91c1d739) is an MIT-licensed unofficial client for the aftermarket BRT Juken 5, not an OEM fitment list. Its author explicitly says it has **not been hardware-tested**, its map bulk encoding is a guess, and field order/scaling are unknown. Inspection of `juken5/client.py` shows `read_maps` assumes hex-per-record and the guarded `save_fuel_base` and `save_ignition` wrappers accept opaque caller-supplied strings rather than producing payloads from edited cells. The existence of save opcodes does not establish how to encode a tune or restore a read. No Juken write is integrated on this evidence. Resolving the encoding and safely identifying compatible controllers are leads for future work; no Juken vendor executable, firmware or map is bundled.

## Source re-audit — 2026-11-04

Every GitHub repo previously checked was re-audited via the GitHub API on 2026-11-04: license, default branch, latest commit vs. the pinned commit used in this project. Pins remain the audited snapshots; `== pin` means the repo has not moved since we pinned it. No license changes were detected on any live repo. Non-GitHub sources (ducati.ms forum, Mana 850 manual, guzzitek, griso.org, ASW-NEXT manuals, ApriliaForum, r1-forum, allureluoli negative-example repo now deleted) cannot be re-audited via API — their citations stand as of the original audit date.

| Repo | License | Branch | Latest commit | Status |
|---|---|---|---|---|
| AutotronicCommunity/DATABASE_KONEKSI_YAMAHA | NONE | main | 504fa8a7ac45 (2026-01-04) | ok |
| AutotronicCommunity/Honda_Keihin_KLine_Protocol | NONE | main | 9d55bbe597f9 (2021-12-27) | ok |
| AutotronicCommunity/Protokol-Diagnostik-PGMFI-Honda-Bike | NONE | main | c5988212954d (2026-05-19) | ok |
| AutotronicCommunity/Protokol-Live-Data-PGM-FI-Honda-Bike | NONE | main | 9535a9e36074 (2026-05-19) | ok |
| AutotronicCommunity/ScantoolHonda | NONE | main | 2f77c6c2088c (2025-06-02) | ok |
| AutotronicCommunity/dtc-yamaha | NONE | main | 19d23704545e (2025-07-28) | ok |
| AutotronicCommunity/dtc_honda | NONE | main | 1e736f27b4f6 (2025-07-28) | ok |
| AutotronicCommunity/scantoolHondaEsp32 | NONE | main | 6d3a8e06af9a (2025-06-09) | ok |
| BananaJoh/sv650overlay | GPL-3.0 | master | cc80f0d35abd (2022-09-29) | ok |
| EhrenTheMan/Ducati-Desmo-Shim-Calculator | NONE | main | 146d2e93261d (2026-09-04) | ok |
| HagayBT/BMW-R1300GS-Smart-Backlight-Fog-Light-Controller | MIT | main | a4c37ceabeea (2026-05-23) | ok |
| LeZed97/ZedSuite | GPL-3.0 | master | 77d75fb9e28d (2026-10-08) | ok |
| MrAnnix/ecu-forge-app | AGPL-3.0 | main | 1099842e7088 (2026-03-19) | ok |
| NetworkDir/moto-ecu-checksum | NONE | main | 43ccc5f3663e (2026-10-24) | == pin, no drift |
| PCTestAdmin/ECU-Studio-AI | GPL-3.0 | main | 0cec5e866fc2 (2026-11-01) | ok |
| PhatDatPQ/eculib | MIT | main | 7921cc46551f (2021-05-02) | ok |
| QuickosssLabs/HarleyDroidEVO | GPL-3.0 | main | 668b63efc059 (2026-09-27) | ok |
| RyoheiHashimoto/obd2 | MIT | main | eca0df8db665 (2026-09-12) | ok |
| SRodriguezSpina/manual-rag-assistant | MIT | main | 972b8c7c2db2 (2026-10-07) | ok |
| Snoman002/Engine-Tune-Repository-TunerPro-EFIlive-TunerCat | NONE | master | 61136c6d0d59 (2022-01-24) | ok |
| WiseNoodle/honda-moto-ecu-suite | GPL-3.0 | master | 85431bd831b2 (2026-09-17) | ok |
| aaronlumen/Performance-Harley-Davidson-Tuning | GPL-3.0 | main | a3250e460e17 (2024-12-28) | ok |
| aeaphichart/HondaECU-1 | GPL-3.0 | master | b59ae98baf09 (2019-08-17) | ok |
| andreibaw/Honda_K-Line_KWP2000 | GPL-3.0 | main | f3bd42ff438e (2025-12-13) | ok |
| andrewwilke/daytona-kline | GPL-3.0 | main | d37e96718f5c (2026-10-08) | ok |
| aollin/racechrono-ble-diy-device | NONE | master | 2b6bd28c6e0a (2026-08-21) | == pin, no drift |
| aster94/Keyword-Protocol-2000 | GPL-3.0 | master | 94c4ff0675cc (2026-09-12) | ok |
| atoid/Dash | MIT | master | 532d0f4fef1b (2018-06-02) | ok |
| atoid/DashBle | MIT | master | 9c65818d13dd (2018-05-27) | ok |
| bbutka/vpw-sniffer | MIT | main | 37aa6f974615 (2026-04-20) | ok |
| brendan-w/python-OBD | GPL-2.0 | master | a378bdd81d58 (2025-04-07) | ok |
| brendisurfs/OpenRaceTelemetry | GPL-3.0 | main | 3daf1322dee9 (2026-10-23) | ok |
| cfbird/juken5 | MIT | main | 8585b94715e5 (2026-09-21) | ok |
| f6hic/iBeatRedux | NONE | main | 01f4bade90f3 (2021-01-03) | ok |
| gabrielerandazzo/iKawa | MIT | main | 79eb9049d130 (2026-07-28) | ok |
| gobftald/CCM450-diag | NONE | main | 43104d2cfca9 (2026-08-06) | ok |
| kelvinvalencio/cbr250rr-ecu-binary-definition | NONE | main | 8be351c71820 (2023-02-12) | ok |
| ktmrc3902022/KTM-OBD | NONE | main | cc0e7a23802f (2026-10-22) | ok |
| lostconsequently/Suzuki-SDL-Viewer | MIT | main | fcba84e18f0a (2026-10-29) | ok |
| mgithens1/kawasaki-can-hack | MIT | main | 26820ddf88d6 (2026-06-14) | ok |
| pacdavid1/buell-xb12x-logger | MIT | main | 45a762442fb3 (2026-09-20) | == pin, no drift |
| ramblenride/motorcycle-service-db | CC-BY-SA-4.0 | main | 3d21b582720e (2025-07-16) | ok |
| renatobo/DucatiPanigaleCanBus | MIT | main | 03e7127c69ee (2025-02-10) | ok |
| rob9206/lawflo | NONE | main | 6255518dc911 (2026-02-26) | ok |
| roccofz1/HondaECU | GPL-3.0 | master | dbb8d37bfb5d (2018-08-28) | ok |
| slava-fm/moto-service-tool | MIT | main | ac39e456fdc9 (2026-06-07) | ok |
| smiddelkoop/yamaha-kline-ubuntu | NOASSERTION | main | 0f7fef82d198 (2026-08-15) | ok |
| synfinatic/sv650sds | GPL-3.0 | master | bacf803a9056 (2017-04-15) | == pin, no drift |
| talss89/motorcycle-canbus-info | MIT | main | b65a4a8d58bb (2023-09-05) | ok |
| tientuk3/DensoToXDF | NONE | main | 15fdf85a8c10 (2025-04-17) | ok |
| tientuk3/m32r-bootloader-protocol | NONE | main | 3bffab1ac370 (2025-09-24) | ok |
| uronour/suzuki-Kawasaki-ecu-tool | NONE | master | 4f92cc2adab2 (2026-09-28) | ok |
| JackHat1/MT07 | RENAMED -> JackHat1/MT07_CAN_Project | MIT | master | (2025-09-10) | renamed; content matches pin |
| danieltroger/cool-eva | AGPL-3.0 | main | 154a8b66e8a6 (2026-12-12) | refreshed from 849ad29fe11a (+19 passive IDs + 154 DTCs) |
| RyanHope/HondaECU | GONE (not found; roccofz1/HondaECU GPL-3.0 is the pinned one) | — | — | — | gone; pin remains the audited snapshot |
| digitwolf/w230 | MIT | main | c4e11d7dc54b (2026-09-23) | ok |
| RIAEvangelist/zero-motorcycle-canbus | MIT | main | 2d9cac6d87b9 (2022-01-23) | ok |
| DeziderMesko/motocan | NOASSERTION | main | acdb1464e327 (2026-10-23) | == pin, no drift |
| drowland341/pwc-scan | RENAMED -> drowland341/pwc-scan-desktop | MIT | main | (2026-10-26) | renamed; ok |
| terrafirma2021/Yamaha-DataLogger | NONE | main | d06a80aef95b (2024-07-27) | == pin, no drift |
| billyjack2/CAN-DBC-Collection | NONE | main | 6e2f88fd6cd9 (2026-07-28) | == pin, no drift |

Notes: `ducati.ms` and `allureluoli` resolve to no GitHub repo (forum / deleted) — recorded as non-GitHub or removed sources. `RyanHope/HondaECU` is gone; the equivalent pinned repo `roccofz1/HondaECU` (GPL-3.0) is unaffected. License policy unchanged: stated or not, sources are treated as open per project policy; write-class algorithms only with author-indicated success (Round 16).

## Experimental-flag policy (2026-11-04)

Write-class sources are added only when the upstream author indicates success with verifiable evidence (byte-identical vs. a commercial tool / flashed-and-running). Re-audit of all previously refused write-class repos (Round 17, CAPTURE_SEARCH_2026-11-03.md): none qualify — 0 added. Qualifying entries get an `[experimental]` tag and citation-only treatment; the app itself still performs no ECU writes.

**Scope update (2026-11-04, owner direction):** this project is research / off-road / track-bike oriented. Flashing and unlock (UDS 0x27 seed/key for legitimate tuning of vehicles you own or are authorized to race) are IN SCOPE when legitimate and, where possible, author-confirmed. Immobilizer-related material may be cited with an explicit **legal-use-only** disclaimer (e.g. immo-off for track/race ECU conversions); no immobilizer-defeat payload is vendored or implemented. Odometer rollback, flash-count editing and license cracks remain excluded outright — those are fraud/cracking, not tuning.

## Round 18 additions (2026-11-04, updated rules)

- [kz6fittycent/XBTune](https://github.com/kz6fittycent/XBTune/tree/f474b9401bc4) — GPL-3.0; Buell DDFI-2/3 diagnostics + tuning, "Tested on a 2005 XB9SX" → [verified] reference; see LICENSES/XBTune-GPL3.txt. Read-only in this project.
- [lab-vex/OBDuke](https://github.com/lab-vex/OBDuke/tree/cf51c6325fd5) — no license (open per policy); KTM 390 Duke gen1 CAN diagnostics, shipped releases → [verified].
- [singular0/trecu](https://github.com/singular0/trecu/tree/2969212aa462) — GPL-3.0; Triumph K-Line ISO 9141-2 OBD-II, 415-code DTC dictionary, live data; confirmed on a real Triumph → [verified].
- [lefaton/DDA_to_XML](https://github.com/lefaton/DDA_to_XML/tree/e90dc42f77cd) — NOASSERTION; Ducati DDA telemetry file parser, tested on a real bike → [verified].
- [sunsided/suzuki-sds-obdii-gateway](https://github.com/sunsided/suzuki-sds-obdii-gateway/tree/20644c2e21ca) — no license (open); SDS/KWP2000 codec → OBD-II/CAN, host-tested → [verified].
- [oJudgeStore/SmartGauge_for_Honda](https://github.com/oJudgeStore/SmartGauge_for_Honda/tree/2ce31f06ec53) — NOASSERTION; Honda PGM-FI K-Line live data + DTC → [verified].
- [TanakonKetsakron/Motorcycle-ECU-Diagnostic-Monitoring-System](https://github.com/TanakonKetsakron/Motorcycle-ECU-Diagnostic-Monitoring-System/tree/dfad01639f2e) — no license (open); Honda/Yamaha K-Line monitoring, no documented success → [experimental].
- [ludwig-v/psa-seedkey-algorithm](https://github.com/ludwig-v/psa-seedkey-algorithm/tree/5aef5117ac38) — GPL-3.0; UDS 0x27 seed/key extraction method (PSA cars) → [experimental] research reference; no unlock capability implemented.
- [poozam/HondaKLineFlasherV1](https://github.com/poozam/HondaKLineFlasherV1/tree/3ec24c436234) — MIT; Honda K-Line flasher without documented success → [experimental] citation only, write path not adopted.

## Round 21 additions — experimental citations (2026-11-04)

Per owner direction, sources that look legitimate but lack documented success
are added as `[experimental]` citations only — no capability implemented, no
payload vendored. Keyless/immobilizer entries carry a **legal-use-only**
disclaimer (research / off-road / track bikes you own or are authorized to
race). Odometer / flash-count / license-crack repos remain excluded outright.

- [AutotronicCommunity/YamahaFlasher](https://github.com/AutotronicCommunity/YamahaFlasher) — [experimental] Yamaha ECU flash tool, no license (open per policy), no documented success evidence.
- [AutotronicCommunity/YAMAHA-FLASH-TOOL-V6-DEMO-VERSION](https://github.com/AutotronicCommunity/YAMAHA-FLASH-TOOL-V6-DEMO-VERSION) — [experimental] demo flasher (MX King 2PV0 / Exciter 2015-18 only), no license, no success evidence.
- [AutotronicCommunity/YAHAMA-FLASH-VIA-KLINE---BACKDOOR](https://github.com/AutotronicCommunity/YAHAMA-FLASH-VIA-KLINE---BACKDOOR) — [experimental] K-Line flash path, no license, no success evidence.
- [AutotronicCommunity/ShindengenFlasher](https://github.com/AutotronicCommunity/ShindengenFlasher) — [experimental] Shindengen ECU flasher, no license (open per policy), no documented success evidence (remains citation-only; **2026-12-16 update:** independent offline checksum recovery `honda_shindengen` and `honda-shindengen` editor for 6 `ApexECUVault@9fb8f2f5` `30400-*` dumps added in [HONDA_SHINDENGEN.md](HONDA_SHINDENGEN.md) with no transport/flashing and no code copied).
- [AutotronicCommunity/SoftwareHondaFlasher](https://github.com/AutotronicCommunity/SoftwareHondaFlasher) — [experimental] Honda flasher, no license, no success evidence.
- [AutotronicCommunity/SIMPLE-REMAP-K1ZG_N21_IN01_PCX-160](https://github.com/AutotronicCommunity/SIMPLE-REMAP-K1ZG_N21_IN01_PCX-160) and [AutotronicCommunity/SIMPLE-REMAP-MX-KING-2PV0](https://github.com/AutotronicCommunity/SIMPLE-REMAP-MX-KING-2PV0) — [experimental] remap tools, no license, no success evidence.
- [AutotronicCommunity/SoftwareHondaECU](https://github.com/AutotronicCommunity/SoftwareHondaECU) — [experimental] commercial MCU flash installers, no license.
- [AutotronicCommunity/CopyPaste24C02](https://github.com/AutotronicCommunity/CopyPaste24C02) — [experimental] EEPROM 24C02 copy tool (SCU Yamaha/Suzuki), no license.
- [AutotronicCommunity/hex2id_keihin_keyless](https://github.com/AutotronicCommunity/hex2id_keihin_keyless) and [AutotronicCommunity/ID_TAG_PROGRAM_DEMO](https://github.com/AutotronicCommunity/ID_TAG_PROGRAM_DEMO) — [experimental] **legal-use-only disclaimer** (keyless/immobilizer ID programming; research/off-road/track vehicles you own or are authorized to race only), no license, no success evidence; cited, not implemented.
- [AutotronicCommunity/ARDUINO_READ_ECU_MX_KING_V1](https://github.com/AutotronicCommunity/ARDUINO_READ_ECU_MX_KING_V1) — [experimental] MX King read via unlock-ID sequence, no license.
- [poozam/HondaKLineFlasherV1](https://github.com/poozam/HondaKLineFlasherV1/tree/3ec24c436234) — [experimental] MIT-licensed Honda K-Line flasher, no documented success.
- [tientuk3/m32r-bootloader-protocol](https://github.com/tientuk3/m32r-bootloader-protocol/tree/3bffab1ac370) — [experimental] Denso M32R bootloader flash read/write protocol docs, no license, no success evidence.
- [AshanDilakshana/NS200-ESP32-Keyless-Immobilizer-Strobe](https://github.com/AshanDilakshana/NS200-ESP32-Keyless-Immobilizer-Strobe) — [experimental] **legal-use-only disclaimer** (keyless immobilizer; research/off-road/track only), no license; cited, not implemented.
- Still excluded outright (fraud/cracking, not tuning): AutotronicCommunity ODOMETER-FILE-GENERATOR, APP-EDIT-FLASH-COUNT, License-Tuner-Pro-RT, licenseRFPv3.

## Round 23 additions — ECU-part-number search (2026-11-04)

Owner note applied: repos may name only the ECU (e.g. "IAW 5AM", "MT05"), not the motorcycle brand — searches now run by ECU part number. New findings:

- https://github.com/Vasiy/onboard-logger/tree/7caf4e59ae2e (MIT) — on-board K-Line logger for a motorcycle Magneti Marelli IAW 5AM HW610 (Moto Guzzi); docs/PROTOCOL.md is a live-capture-verified KWP2000/ISO 14230 reference: 10400 8N1, addressed+short frames, fast init (25 ms BREAK) and 5-baud 0x33 slow init, TGT 0x10/SRC 0xF1, sum checksum. Corroborates the IAW 5AM profile.
- https://github.com/Vasiy/ecu-map-viewer/tree/f454356b84c2 (no license = open per policy) — read-only IAW 5AM firmware (.bin/.xdf) map viewer for Ducati/Moto Morini calibrations.
- https://github.com/ajfemia/ECUDelphiMT05/tree/525603936e89 (no license = open) — [experimental] Delphi MT05 ECU CAN reader (small Chinese motorbikes), Arduino.
- https://github.com/Gabboxl/Ducati_HYM939_MY17 (no license = open) — [experimental] IAW 7SM.D0 HW210 ECU testing on a Ducati Hypermotard 939 MY17; may corroborate the 7SM profile.
- https://github.com/WadieBenabdouh/MT05-Terminal (no license = open) — [experimental] Delphi MT05 motorcycle CAN terminal app.
- https://github.com/mookiedog/ApriliaGen1ECU (NOASSERTION) — [experimental] Aprilia Gen1 ECU schematics collection.

## Round 24 additions — ECU-family sweep (2026-11-04), see docs/ECU_PROTOCOL_SWEEP_2026-11-04.md

- [denandz/5am_util](https://github.com/denandz/5am_util/tree/73ba179513bf) (BSD-3-Clause; migrated to codeberg.org/DoI/5am_util) — IAW5AM KWP2000/UDS firmware reader/writer (Ducati 848/1098/1198), self-described proof-of-concept → [experimental].
- [josapratama/SmartFI-Diag-Universal](https://github.com/josapratama/SmartFI-Diag-Universal/tree/3d365022ab91) (MIT) — ESP32 universal SmartFI KWP2000 fast-init scanner (Honda PGM-FI + Yamaha) → [verified-class tool] reference.
- [phduc775-png/Honda-Winner-150-2016---K-Line-ECU-Telemetry-Protocol](https://github.com/phduc775-png/Honda-Winner-150-2016---K-Line-ECU-Telemetry-Protocol/tree/a7f56c11b4ae) (no license = open) — Keihin K-Line fast-init + live-table RE doc, Honda Winner 150 → [experimental].
- [MarioLange1983/FanticAnalyzer](https://github.com/MarioLange1983/FanticAnalyzer) (no license = open) — UDS-over-BLE for Fantic e-shock module → [experimental].
- [mattb97267-ai/iaw5am](https://github.com/mattb97267-ai/iaw5am/tree/889529331ea6) (no license = open) — "ducati immo off bin" payload: **legal-use-only citation, not vendored or implemented**.

## Round 25 additions — deep web search (2026-11-04)

- [Njavris/m05.2](https://github.com/Njavris/m05.2) (MIT) — Delphi MT05.2 flash RE: K-Line KWP2000 addr 0x11/0xF1, CAN 0x7E0/0x7E4, documented fixed seed/key 0x1234→0x8474. Cited; no unlock implemented.
- [HUD ECU Hacker docs](https://netcult.ch/elmue/HUD%20ECU%20Hacker/) — MT05/MT05.2 ISO14230 K-Line 10400 fast init, key bytes EF 8F, 6-pin plug; MT05.3 CAN ISO15765 0x7E0/0x7E8. Freeware docs, cited.
- Arduino forum KDS3 CAN table (2026-08) — Kawasaki CAN IDs 0x100 RPM / 0x110 speed / 0x120 temp / 0x121 gear / 0x130 TPMS / 0x700-0x7FF diagnostic. Forum citation.
- [danielbolsson/yamaha-data-logger](https://github.com/danielbolsson/yamaha-data-logger) — Yamaha outboard YDS K-Line incl. baud-switch unlock. [experimental]
- [emanuelemerlo/marelli-iaw-ecu-studio](https://github.com/emanuelemerlo/marelli-iaw-ecu-studio) — pre-2001 IAW = FIAT protocol (1200-baud init, 7680-baud single-byte requests), 2001+ = KWP2000 OBD-II. Cross-family note.
- diagcode.com bike release list — per-ECU service matrix (MIUG4/11MP/MIUG3/59M). Commercial tool docs, cited.
- Eztys/SimpleKDS, Eztys/KDS, ahradnansky/GearIndicator, Ircama/ELM327-emulator (mt05 PID set) — KDS/SDS Arduino libraries, cited.

- [blalor/ktm-can](https://github.com/blalor/ktm-can/tree/299b4e080168986ab535b81b81e2a9196f0c8c66) (2021, no license stated — open per policy) — 2020 KTM 690 Enduro R CAN broadcast IDs 0x120/0x129/0x12A/0x12B/0x290/0x450/0x540 with full byte maps (RPM BE16, gear nibbles, clutch, wheel speeds, tilt/lean signed12, brake, traction button, kickstand, coolant /10). Base credit Dan Plastina SuperDuke 1290 ADVrider. Reimplemented in `guzzionboard/ktm_690_can.py` (Round 27), candidate-grade.
- [ChickenPoptart/KTMComputer](https://github.com/ChickenPoptart/KTMComputer) — 2020 690 Enduro R ESP32 dash/logging; confirms/extends blalor byte maps with ride-log captures.
- BMW Motorrad ECUs: BMSK pre-2014 Bosch ME9 (KWP2000/serial, FLASH_0252); BMSX/DME/BMSMP 2014-17 S1000RR TriCore; BMS-O = Bosch ME17.2.4.2 TC1791/TC1793 on R1250/S1000RR MY18-19 (Dimsport plugins 1254/0136/0188); R1250 OBD-II ISO 15765; car-style diag CAN 0x6nn — note-only this round.
- Harley-Davidson newer CAN (rusefi forum "Harley Requirements"; sofresh007/earnaz repos): 0x500 BCM state, 0x502, 0x540-0x548 (0x543 APP + crc8_j1850 checksum), 0x570 state, 0x541/0x542 — PIDs not published; possible future Harley CAN broadcast decoder.
- [talss89/motorcycle-canbus-info](https://github.com/talss89/motorcycle-canbus-info) (MIT, `LICENSES/MotorcycleCanbusInfo-MIT.txt`) — 2017-2021 Triumph Tiger 1200 Gen 3 CAN sniffing notes: 0x500 brake light, 0x567 handlebar buttons (2-bit crumbs 1=inactive/2=pressed), 0x600 TPMS (byte1 tyre F/R, byte2 psi*5, byte3 temp+50, byte4 pressure/battery status nibbles, bytes6-7 counter, byte8 fault nibbles), 0x210 ABS brake pressure (bytes unresolved). Reimplemented in `guzzionboard/triumph_can.py` (Round 28), candidate-grade.
- triumph675.net forum "ECU to DASH CAN bus Message IDs" (2018) + triumphrat.net 2019 Street Triple 2013 dash-eliminator thread — 2013-era Triumph ECU→dash IDs: 0x518 RPM/4, 0x519 TPS-ish, 0x540 gear bits 6..4 + neutral light B1 + CEL B2, 0x550 coolant bars bits 2..0 + warning B3, 0x570 coolant temp (256*b3+b2)/10. Forum citations, candidate-grade, same decoder.
- [rscullin/beambreak](https://github.com/rscullin/beambreak/tree/master/CAN%20Bus) (no license stated — open per policy) — Zero SR/SR-F battery & ESC CAN at 250 kbit/s with 29-bit IDs; `SR_Battery.dbc` + notes give 0x0B57ED00 battery version, 0x0B57ED01 serial, 0x0B57ED0F ESC version/serial, 0x0B57ED10 lowest/highest cell V and pack V (LE, x0.001), 0x0B57ED14 SoC %, 0x0B57ED1F ESC power control (0 run / 2 off / 7 idle off), 0x0B57EDC0 button count + BLE pair. Passive decode reimplemented in `guzzionboard/zero_sr_battery_can.py` (Round 28); the upstream battery/ESC **emulator (TX) is not implemented** — read-only only.
- [slava-fm/moto-service-tool](https://github.com/slava-fm/moto-service-tool/tree/ac39e456fdc9e93c1a0c64c426c8b6d0e1385e45) (MIT, `LICENSES/MotoServiceTool-MIT.txt`) — Ducati Panigale V2 service tool; `reset-scripts/annual-service-reset.txt` is a dash annual-service-reset sequence "confirmed working 2026-06-05" on the stated fitment: KWP2000-over-CAN, TX 0x7E3 / RX 0x7EB, ATCAF0 manual framing, payloads `021001 / 021A91 / 021A93 / 04310900 / 023309 / 04320900 / 023E00 / 021A91 / 021A93`. Adopted as [experimental] token-gated frame builders in `guzzionboard/ducati_service_reset.py` (2026-11-04); frame bytes only, no transport. Dash service reminder, not ECU flash.
- [gobftald/CCM450-diag](https://github.com/gobftald/CCM450-diag/tree/43104d2cfca93368b3eac2f396e65754e1493728) — Keihin KMSK16 (CCM 450 Adventure; Husqvarna 449/511 community-confirmed same ECU): K-Line 10,400 baud KWP2000 framing (FMT 0x80|len, 8-bit sum), services 0x11/0x14/0x18/0x22/0x27/0x31/0x32/0x3E/0x81, 20-entry data-id table with formulas, CheckCodingChecksum routines 0x0102/0x0104, EDIABAS job table. Read/capture side reimplemented in `guzzionboard/kmsk16_kline.py` (2026-11-04), candidate-grade; brute-forced supplier access code NOT shipped; programming side undocumented -> no write path.

## Yamaha is not one checksum: the Aerox case (2026-12-09)

`yamaha_mt` (a big-endian 16-bit word sum with a `0x5AA5` target at 1 MiB and
`0xE81F` at 896 KiB) is verified upstream on five MT-family images and is
implemented here. The Aerox calibration is **also 1 MiB**, and the rule does not
fit it: both `BBP-H594A-01` and `-11` end in `0xFF` fill with no eight-character
software ID at `end-16`, so `verify_yamaha_mt` refuses them outright rather than
returning a verdict.

That is why no Aerox definition is bundled. Opening 36 maps off a definition is a
statement about a definition; it is not a statement that an edited image will
still check out, and the one algorithm this build has for Yamaha declines to say
anything at all about these files. The registry now carries the distinction
(`guzzionboard/catalog/in_image_checksum.json`, `covers_sizes` / `uncovered`)
instead of letting a shared byte count imply coverage.

A candidate checksum word at `0xBFBFC` was examined and **rejected**: it holds
`0x90A3` and `0x1C41` in the two images while their whole-image word sums are
`0xFCAE` and `0xFCAF`, and no whole/prefix/suffix/split geometry reaches zero on
either image. The Aerox in-image checksum therefore remains underived, and is
recorded as such.

**2026-12-16 update (solved under separate algorithm `yamaha_denso_rh850`):**
`0xBFBFC` *is* the checksum, stored as a **32-bit big-endian** word (`0x90A34F23`
in `-01`, `0x1C413EFC` in `-11`) targeting **`0x5AA55AA5`** (the same constant
used by Field 3b of `suzuki_denso_rh850`), not a 16-bit word targeting zero.
The earlier check inspected only the upper 16 bits against zero. Guided by the
self-describing `u32le` header at `0xBF088`
(`[0x10000, 0xBEFFC, 0xBEFFF, 0xBFEFF, 0xBFBFC, 0xBFDFF]`),
`sum32be([0x10000, 0xBFE00)) == 0x5AA55AA5` on both dumps, while the primary
bootloader (`PBL_RH_TMC_010B_S`, `[0x00000, 0x10000)`) satisfies
`sum32be([0x00000, 0x10000)) == 0x00000000` (`@0x0FFFC = 0x3B62D811`). Direct
RH850 disassembly confirms `0x52BE0` (called from `0x5D276`) sums
`[0x00000..0x000BFDFF]` via `bsw` and compares against `0x5AA55AA5`, and PBL
`0x0531E`/`0x0530A` checks the boot stamps at `0xBF9F8`, `0xBF9FC`, and
`0xBFE00` plus entry pointer `0xBFDE0`. The "Yamaha is not one checksum"
conclusion still holds: `yamaha_mt` refuses Aerox and stays scoped to MT; Aerox
is handled independently in `guzzionboard/yamaha_denso_rh850.py`
(`yamaha_denso_rh850`, `yamaha_denso_rh850_offline`; see
[YAMAHA_DENSO_RH850.md](YAMAHA_DENSO_RH850.md)). No binary is bundled.

**2026-12-16 update (CFMoto 450MT / Ibex 450 CAN broadcast decoder & MSE6 catalog):**
Added [`embeduin/450mt_dbc`](https://github.com/embeduin/450mt_dbc/tree/09a43897960914b507a4c73f7f13677df6acec6c)
(`main`, 2026-11-12, no license declared — treated as open under the standing
policy above; facts reimplemented and cited, `450mt.dbc` not vendored) and its
companion write-up `https://habr.com/ru/articles/1092146/` (2026-11-12): single
2026MY CFMoto 450MT (Ibex 450), under-seat 16-pin OBD-II connector (pin 6
CAN-H, pin 14 CAN-L), 500 kbit/s, 14 `BO_` 11-bit DLC-8 frames (12 decoded
carrying 50 signals including 6 rolling counters and 6 raw checksum bytes, plus
2 undecoded `0x2F3`/`0x402`; the article's fuse-pull table also notes undecoded
`0x321`, omitted from `450mt.dbc`). Implemented in
`guzzionboard/cfmoto_450mt_can.py` (`cfmoto_450mt_can` offline CAN log decoder,
hosted demo mirror in `web/demo-lab.js`, and receive-only SocketCAN option in
`guzzionboard/harley_hdlan_listen.py`) along with read-only UDS physical IDs
(`ECU 0x7E0/0x7E8`, `ABS 0x7E1/0x7E9`, `CLU 0x714/0x794`) and 13 CLU / 29 ABS
candidate DTC labels. Passive decode only: no transmit/replay, no `0x27`
SecurityAccess seed-key/DLL, and no `0x2E` write commands. Also registered
`cfmoto_450mt_can_research` and `cfmoto_bosch_mse6_offline` (backed by
`NetworkDir/moto-ecu-checksum@0849357fbdee`, MIT in README), 3 primary-source
`CFMoto` rows in `catalog/vehicles.json`, and 3 MSE6.0 lookup rows in
`web/ecu-lookup.js` (see [CFMOTO.md](CFMOTO.md)).

**2026-12-16 update (missing-bike expansion & offline decoders):**
Closed the 0-row make/decoder backlog and added four new strictly passive,
read-only offline decoders (`canlog.OFFLINE_DECODERS` 8 -> 14, `catalog/ecus`
92 -> 100, `catalog/vehicles.json` 816/24 -> 826/28, `dtc_manufacturer.json`
95 -> 513; `hardware_tested=false`, `flash_open=0`). Pinned sources:
`danieltroger/cool-eva@154a8b66e8a6` (AGPL-3.0; `energica_bms_can` + 154 DTCs),
`Prinsessen/indian-thunderstroke-canbus@f28cbfba61ff` (MIT; `indian_springfield_can`
canonical dict + PGN 65215 SPN 907 rear slip + 264 DTCs),
`RIAEvangelist/zero-motorcycle-canbus@2d9cac6d87b9` (MIT; `zero_can` wired),
`janimm/RealDash-extras@cedfdf491b53` (Unlicense) + `4G-Gregg/BMW-GS-CAN-Sniffer@6d402668f95d`
(MIT) + `zooo00/esp32-CAN@8d6eb6da0b47` (MIT, bus notes; `bmw_r1200gs_k25_can`),
`sruon/ktm-1390-can@c5cdfefc929d` (MIT; `ktm_1390_can`, MSB-0 bit order &
`0x129` clutch ID verified against raw dumps),
`bratukh/yamaha-cp3-can@57a36db5119b` (MIT code / CC BY 4.0 data; `yamaha_cp3_can`,
18 IDs / 48 signals, DBC not vendored), and
`patagonaa/surron-light-bee@9f66a79d0a35` (CC0-1.0; `surron_light_bee_rs485`,
offline 9600 8N1 RS485 parser, OEM PDFs excluded). Rejected
`Tekgnome-svg/CFMoto-675` (`CC-BY-NC-ND-4.0`). Full receipt:
[2026-12-16 missing-bikes research](audits/2026-12-16-missing-bikes-research.md).

**2026-12-16 offline tuning expansion (Honda Keihin M16C/H8C & aRacer RC X):**
- `sirisakboy/file@185ce1830d3e48999bb71e2596a7a4661d9fef65` (no license declared;
  consulted under the standing policy above; no binaries, XDFs, or upstream code
  bundled). Verified 8 additional clean (`sum8 == 0`) 64 KiB M16C/R8C stock dumps
  (3 new SW-IDs `K58M101` `38770-K58M-TC1-TH`/`K58-TC2`, `K73K101` `38770-K73-T61`,
  `K76L102` `38770-K76-T62`, plus 4 new part numbers on existing SW-IDs
  `38770-KYZ-T41`, `KZV-A61`, `K26-B02`, `K58-T81`) in `honda_keihin_m16c.py`,
  and 1 new 56 KiB H8/300H SW-ID `KWWA101` (`38770-KWW-601`, `h8c_32k_in_56k`
  with resident read-only 3 KiB flash loader `[0xD400, 0xE000)` enabled by
  `@0x07FD == 0xFF`) in `honda_keihin_h8c.py` and `ecu_image_checksums.py`.
  All non-zero-sum candidate dumps (`K2EA103`, `X58M101`, `s1MA101`, `K15M101`,
  stale copies) were refused.
- `xeno-hf/XenoBrex@f843864702b39ea4dd553e210f6fa0714fb2a98f` (`GPL-3.0`;
  [LICENSES/XenoBrex-GPL-3.0.txt](../LICENSES/XenoBrex-GPL-3.0.txt)). Clean-room
  stdlib-only offline aRacer RC X-series tune editor (`aracer-amx`,
  `POST /api/tools/aracer-amx`, [ARACER_AMX_OFFLINE.md](ARACER_AMX_OFFLINE.md));
  no encryption keys, `ControlFile` definitions, firmware, or tunes bundled.

**2026-12-16 offline tuning expansion (aftermarket EV FOC controllers: FarDriver `.heb` & VOTOL EM `.ini`):**
- `Utah-E-Moto-Guide/trailtune@12b88a515ff2b24f32a37a0bf6fe0922cb831869` (`MIT`;
  [LICENSES/trailtune-MIT.txt](../LICENSES/trailtune-MIT.txt)) and
  `jackhumbert/fardriver-controllers@7cbc0c95054a9f53e062d32b3621862e5f172a22`
  (`MIT`; [LICENSES/fardriver-controllers-MIT.txt](../LICENSES/fardriver-controllers-MIT.txt)),
  cross-checked against `madsaks/fardriver@703ea1c80f60930dd981b138eb4e39ccadc87f6e`
  (no license declared; evidence ledger cross-check only, no code copied).
  Clean-room stdlib-only offline FarDriver 696-byte compact `.heb` editor
  (`fardriver-heb`, `POST /api/tools/fardriver-heb`,
  [FARDRIVER_HEB_OFFLINE.md](FARDRIVER_HEB_OFFLINE.md)). Verified offline against
  `trailtune`'s three `HA80` `.heb` captures (`before`→`after` byte-exact on
  `throttle_accel_step` `64→65`, byte `0x5E` `0x40→0x41`), CRC-16/MODBUS-`0x7F3C`
  and 8-byte command vectors, and serial/binding redaction; no captures or
  owner serials bundled. Word `0xB9` (controller-recomputed digest on `Save`)
  is left untouched and flagged.
- `Musabbarel/votol-studio@7169fee2d1542068c7bc9a5909a70533eb6cc560` (`GPL-3.0`;
  [LICENSES/VotolStudio-GPL-3.0.txt](../LICENSES/VotolStudio-GPL-3.0.txt)),
  cross-checked against `bananu7/votol` (no license declared; telemetry capture
  cross-check only, no code copied). Clean-room stdlib-only offline VOTOL /
  SiAECOSYS EM-series 119-line `.ini` editor (`votol-ini`,
  `POST /api/tools/votol-ini`, [VOTOL_EM_INI_OFFLINE.md](VOTOL_EM_INI_OFFLINE.md))
  with offline 24-byte `EM_V60` XOR-frame helpers. Verified offline against
  `config/ornek_em100_72v.ini` (119/119 byte-exact round-trip) and a captured
  `bananu7/votol` `0xC0 0x14` telemetry frame (XOR `0xFB`); no `.ini` captures
  bundled.
- **Rejected / deferred candidates (not implemented):**
  - `jad3675/IAW-16M-Diag@6ff938e7` (`MIT`): `docs/chip.js` `0xFFAE` checksum
    (`sum === word(0xFFAE)` over `0x8000..0xFFFF` adjusting `0xFFB0`) is tested
    only synthetically, unverified against a real IAW 16M `.bin`, and differs
    from the Ducati 996 one's-complement assembly note (`$7E6F` / `$FFFF-$7E6F`).
  - `cfbird/juken5@8585b947` (`MIT`): BRT Juken 5 client explicitly untested,
    with unknown scaling and guessed bulk map encoding.
  - `kaivyy/ApexECUVault` `38770-KYJ-971.bin` (`57344 B`, SHA-256
    `84d1e37dde473b919964813fa60a798006514f4df7174a1191e9a70993e9c3e3`): matches
    existing `KYJA203` / `38770-KYJ-922` and fails `app [0x1000, 0xE000) sum8`
    (`0xF2`).
  - `kaivyy/ApexECUVault` `38770-NL3-750.bin` (`262144 B`, `EK5K104`): refused
    (bypass bit 7 set at `0x21004 = 0x81`, `sum8 = 0xEC`).
  - `mookiedog/umod4@f3de208f` (`MIT`): Aprilia Gen 1 Denso `RP58` RP2350 EPROM
    emulator (Murmur3 `0x4CF503CB` over `0x4003..0x7FFF`, 64 KiB BSON slots); no
    calibration table editor layout.

### 2026-12-17 — VESC XML, TunerStudio `.msq`, and Bazzaz Z-Fi `.zfm1` offline editors

- `vedderb/vesc_tool@070b1dbb48cd8ba26acae3cbf0bb217c8129bc3c` (`GPL-3.0`;
  [LICENSES/VescTool-GPL-3.0.txt](../LICENSES/VescTool-GPL-3.0.txt)), verified
  offline against the official 6.06 `parameters_mcconf.xml` (209 params) and
  `parameters_appconf.xml` (119 params) plus 8 real exported XML files from
  `DT1000101/flyboi-vesc-configs` (none bundled). Clean-room stdlib-only
  offline `<MCConfiguration>` / `<APPConfiguration>` editor (`vesc-xml`,
  `POST /api/tools/vesc-xml`, [VESC_XML_OFFLINE.md](VESC_XML_OFFLINE.md)) with
  span-preserving edits, optional schema & factory baseline clamping,
  `vescinterface.cpp` cross-field safety checks, derived e-moto metrics, and
  offline CRC-16/XMODEM (`0x31C3` check value) packet framing helpers.
- `rusefi/rusefi@57e686f0e732d246455c7c465178100580d9feec` (`GPL-3.0` +
  `rusEFI#1-#3` off-road/non-aviation terms, `.msq` format check only) and
  `noisymime/speeduino@e4a5c4b40f7a9ad12e35f8fba6adf3320c6370d6` (`GPL-2.0`,
  `.ini` syntax cross-check only; no firmware, code, `.ini`, or tunes bundled).
  Clean-room stdlib-only offline TunerStudio `.msq` XML editor
  (`tunerstudio-msq`, `POST /api/tools/tunerstudio-msq`,
  [TUNERSTUDIO_MSQ_OFFLINE.md](TUNERSTUDIO_MSQ_OFFLINE.md)) covering
  MicroSquirt, MegaSquirt, Speeduino, and rusEFI. Verified offline against
  `rusefi/rusefi` `26october.msq` (246 KiB, `ISO-8859-1`, 5 pages, 2,034
  constants; 0-byte-delta single-cell edit) and `speeduino/reference/speeduino.ini`
  (821 constants, 15 pages).
- `HarpPDX/zfismooth@d7964759e9d222a178585f0d699fcd9ce43be596` (`MIT`;
  [LICENSES/zfismooth-MIT.txt](../LICENSES/zfismooth-MIT.txt)). Clean-room
  stdlib-only offline Bazzaz Z-Fi 516-byte `.zfm1` fuel map editor (`bazzaz-zfm`,
  `POST /api/tools/bazzaz-zfm`, [BAZZAZ_ZFM_OFFLINE.md](BAZZAZ_ZFM_OFFLINE.md)).
  Verified offline against both real 516-byte `.zfm1` maps in the upstream repo
  (differing in 280 grid cells + 14 label bytes with identical 15-byte header,
  36 zero row separators, and 6-byte trailer flags, confirming no in-file
  checksum; neither file bundled).
- **Also checked / rejected (not implemented):**
  - `sodove/kelly-connect-oss`: non-commercial license restriction (forbids
    selling the software; incompatible with `AGPL-3.0-only`).
  - `sirisakboy/2027` `38700-K16-B01` (48 KiB, SHA-256 `8dab65b12834...`) and
    `38770-K03-T61` (48 KiB, SHA-256 `9c5f630ff628...`): byte-identical to
    already-supported `38770-K16-H01` (`KWWM404`) and `38770-KZV-T03`
    (`KWWM30D`) in `honda_keihin_m16c.py`.
  - `kaivyy/ApexECUVault` `38770-EKCJ-J000.bin` (256 KiB): non-zero `sum8`
    (`0x04`, refused). `38770-K2E-T02` (`0xC2`), `38770-K26-901` (`0x10`),
    `38770-K2J-T01` (`0x28`), and `CBR150R_FACELIFT_2019` (`0xE8`) remain
    refused for non-zero `sum8`.
  - `PhatDatPQ/CHECKSUM-APP-FOR-YAMAHA` (unlicensed Delphi `Unit1.pas`): lists
    Yamaha `uint16`-LE checksum target constants (`2PV0 = 0x87A6`, `BG70 = 0xBF5B`,
    `2TP0 = 0x9808`, `1SM = 0xE679`, etc.), but its loop indexes `MYBIN[m*2]`
    for `m=0..sizeBIN` (relying on zero-filled bytes past EOF) and was not
    backed by full 64/128 KiB Yamaha stock ROMs in the workspace or corpus.

### Offline CANopen `.dcf`, ECUMaster XML, and MaxxECU `.MaxxECU-save` (2026-12-17, pass 2)

- `CANopen CiA 306 .dcf` / `Daxbot/node-canopen-eds@696832e0b4c24b4d1a2b9be946b91d779b8c5665`
  (`MIT`; [LICENSES/node-canopen-eds-MIT.txt](../LICENSES/node-canopen-eds-MIT.txt),
  reference only, no code copied). Clean-room stdlib-only offline editor
  (`canopen-dcf`, `POST /api/tools/canopen-dcf`,
  [CANOPEN_DCF_OFFLINE.md](CANOPEN_DCF_OFFLINE.md)) for Sevcon Gen4 (Zero
  Motorcycles S/SR/DS/DSR/FX/FXS/FXE Gen 1–2, Brammo/Victory Empulse, Tacita,
  Electric Motion, MotoStudent), Curtis CANopen, and standard CiA 306 `.dcf`
  files. Verified offline (no files bundled) against 6 real Sevcon Gen4 `.dcf`
  files (`EnekoJL/DCF_app@dcebbb059cc2143d718a186a11132f6ca56993f7`, no license,
  format verification only, plus `AC24ls.dcf` gist `1e164f0f9ad1a61448a96deb7bd0682c`)
  and 2 generic CiA 306 files (`sensor.dcf`, `ElmoSimplIQ.dcf`): 8/8 `ok=True`,
  byte-identical no-op, two's-complement signed hex round-trip (`2870sub3`), and
  35-change diff confirming no in-file checksum (`0x5620` `CONFIG_CHECKSUM` is a
  read-only controller snapshot).
- `ECUMaster EMU / EMU Black XML` / `sbarisic/E78_14T@592aa9898e11b7a916560672ba517afb941df18f`
  (`Unlicense`; [LICENSES/E78_14T-Unlicense.txt](../LICENSES/E78_14T-Unlicense.txt),
  no tunes bundled). Clean-room stdlib-only offline editor + `.emubt` exporter
  (`emublack-xml`, `POST /api/tools/emublack-xml`,
  [EMUBLACK_XML_OFFLINE.md](EMUBLACK_XML_OFFLINE.md)) for plaintext `.emub`
  (v2), `.xml.emub3` (v3 XML export), and `.emubt` files; refuses encrypted
  binary `.emub3` ZIP archives (`*.crypted`). Verified offline (no code or tunes
  bundled) against 5 real v2 `.emub` files plus 4 v3 `.xml.emub3` files, 1
  `.emubt` export (`export-emubt` reproduced it byte-for-byte), and 1 encrypted
  binary `.emub3` ZIP from `4AM365/emu-black-tuning-notes@c775f362aaa7bba6e7ff13760c7c451995a8264f`
  (unlicensed; format verification only, no code copied). Observed negative
  sign-magnitude hex tokens inside `storage="ubyte"` / `"u12"` tables
  (`TPSScaleTbl`, `dwellRPMCorr`, `overrunFuel`, `crankingCorrTbl`) in real
  exports; `variablesChecksum`/`tablesChecksum` on v3 XML stay read-only and
  are reported as `unverified_external`.
- `MaxxECU MTune .MaxxECU-save` / `ClassicMiniDIY/UltraLog@3682be8a296b1a9e2d565765d43bd82c25918ffc`
  (`AGPL-3.0`; no code or tunes bundled). Clean-room stdlib-only offline editor
  (`maxxecu-save`, `POST /api/tools/maxxecu-save`,
  [MAXXECU_SAVE_OFFLINE.md](MAXXECU_SAVE_OFFLINE.md)) preserving MTune's
  `encoding="utf-16"` XML declaration over UTF-8 bodies, numeric
  `<ECUSettingsItem>` scalars/vectors, and single-page `<DynamicTable>` tables
  (4D multi-page tables kept read-only). Verified offline against
  `MaxxECUBaseMini_excerpt.MaxxECU-save` (MTune 1.149 MINI excerpt, 95 settings
  and 11 tables with closing tag appended; truncated raw excerpt rejected).
- **Also checked / rejected (not implemented):**
  - `kaivyy/ApexECUVault` `01_MOTORCYCLES/{KAWASAKI,YAMAHA,SUZUKI,DUCATI,EUROPEAN_KTM}`
    small ~1.8–11.8 KB XDFs tagged `[Master Tuning Definition - Antigravity 2026]`
    (e.g. `KAWASAKI_21175-0920_...ZX636R.xdf`, `YAMAHA_2DP-H591A-00_...NMAX.xdf`):
    synthetic/AI-generated placeholder templates with placeholder offsets
    (`0x42000`/`0x43000`/`0x44000`, 800–8000 RPM on a ZX-6R) — never import or
    trust as real definitions.
  - `ApexECUVault` `DUCATI_900SS_MARELLI_M153`, `BUELL_BUEIA_ECU`, and 1 MiB
    Suzuki `DJ*SE*` / `32990-48L*` dumps: already covered by bundled
    `Ducati_M15_3.xdf`, `BUEIA_V5_ecmspy.xdf`, `suzuki_denso.py`, and
    `suzuki_denso_rh850.py`.
  - **ASI BAC / Phaserunner (deferred):** `rberger/asi_bod` (`MIT`),
    `rberger/phaserunner`, and `ccityninja/ebike-firmware-research` (`MIT`)
    provide object-dictionary metadata and protocol notes, but no real saved
    BacDoor tune XML exports were located for end-to-end verification.
  - Unlicensed / no-spec leads skipped for code: `slothorpe/SabvotonCommandLineInterface`,
    `soiasauce-create/MQCOM-software`, `tientuk3/DensoToXDF`,
    `LeoLTM/kls-companion`, `AutotronicCommunity/YAMAHA-AEROX-XDF--BIN`,
    `pisarenko-net/pcv-streamer`, `gulinodesign-maker/SEVCON_MANGER` (demo stub),
    `techie66/libIgnitech` (serial read-only, no `.ign` spec), and binary
    Power Commander `.pvm`/`.djm`/`.pvt` (no open format spec).

### 2026-12-17 — Moto Guzzi completeness audit

- Full per-family status ledger, closed gaps, and remaining hardware/capture
  blockers are recorded in [Moto Guzzi completeness audit](MOTO_GUZZI_COMPLETENESS.md).
- Audited and recorded/rejected external leads (`hardware_tested=false`,
  `flash_open=0`):
  - `jad3675/IAW-16M-Diag@6ff938e7580a` (`MIT`): cross-confirmed `0x0F` / `0x13`
    raw registers, `0x10..0x12` / `0x14..0x16` + `0x2B..0x30` candidate fault
    bits, and the `234 counts = 760 mmHg` barometric note in `16m.json`; its
    synthetic `0xFFAE`/`0xFFB0` checksum remains deferred pending a real stock
    Moto Guzzi 16M EPROM dump.
  - `jeckyllX/iawscan@309b9a02190c` (`BSD-3-Clause`): cited in `p8.json` as an
    automotive `IAW-04K.P8` Python port (not Moto Guzzi P8 evidence).
  - `matfroh/hypermotard_821_logger@7a4441ddf562` (`Apache-2.0`): cited in
    `7sm.json` as Ducati CAN `7E0`/`7E8` KWP `0x21` telemetry (distinct from
    Moto Guzzi K-Line 7SM; not promoted).
  - `billyjack2/CAN-DBC-Collection@6e2f88fd6cd9` (no license): no Moto Guzzi
    folder; `APRILIA/RSV4_EU5/can1.dbc` and `RS660_Trofeo/can1.dbc` are
    corrupt AiM exports (`DLC=9` on 4 messages, overlapping `@1+` bit fields on
    6 messages) — rejected.
  - `victorrgfxx-afk/piaggio-miu@0cbe256926c7`: `SIM_PROFILE` is explicitly
    invented demo data — rejected.
  - Moto Guzzi CARC 5AM factory service station manuals (Breva 1100, Griso 8V
    p. 48, Stelvio 1200 4V p. 55, Norge 1200): 38 verified dashboard/ECU codes
    added to `catalog/dtc_manufacturer.json` (`513 -> 551`; unprinted
    `ECU 12/13/31` omitted).

- **2026-12-17 Kawasaki completeness pass** (see [Kawasaki completeness audit](KAWASAKI_COMPLETENESS.md)):
  - `forum.arduino.cc/t/1455097` (post #3 `ec2021`, reposting `zggtr.org/index.php?topic=20461.0` for 2010+ Concours 14 / 1400GTR, corroborated on a 2011 Concours 14 by `maxkazoo`): fixed `kawasaki_kds3_can.py` + `web/demo-lab.js` parity (`0x221` unlabeled, `0x225` K-ACT `1=low`/`2=high`, `0x010` wheel speed raw, `0x695`/`0x696` TPMS off-by-one byte order, `0x018` `brake_released`, `0x230` raw).
  - `mgithens1/kawasaki-can-hack@26820ddf88d6` (`MIT`, `LICENSES/Kawasaki-CAN-Hack-MIT.txt`): added offline passive broadcast decoder `guzzionboard/kawasaki_ninja7_can.py` (`kawasaki_ninja7_can` in `canlog.OFFLINE_DECODERS`, `web/index.html`, and `web/demo-lab.js`).
  - `HerrRiebmann/KDS2Bluetooth@bb8be32a6ed5` (`GPL-3.0`, `TKawa.ino`): cited in `ecu_families/kawasaki.json` for KDS `0x21` PIDs, `0x13 0x01`/`0x02` DTC reads, and `0x12 <n> 0x01 0x54` freeze frames; live session deferred pending hardware capture.
  - `kaivyy/ApexECUVault@9fb8f2f5` (`MIT`, 15 Kawasaki `.xdf`s, 0 `.bin`s): confirmed AI-generated placeholders (`Antigravity 2026`, `sig扩大="0"`, round offsets, ZX-6R 8000 RPM axis); rejected.
  - `billyjack2/CAN-DBC-Collection@6e2f88fd6cd9` (no license, `KAWASAKI/*.dbc`): corrupt AiM exports (overlapping `@1+` LE offsets, `DLC=9`, empty `KX` `0x688`); rejected.
  - Kawasaki factory service manual DFI & ABS/KIBS tables (Z650 ABS `99924-1516-01`, Versys 650, Z1000SX, 2009 ZX-10R, 2003 ZX-6R, Versys-X 300, early dual-CKP Vulcan V-twin): 54 verified service codes added to `catalog/dtc_manufacturer.json` (`551 -> 605`: 35 `KAWASAKI-DFI:*`, 19 `KAWASAKI-ABS:*`).
- **2026-12-18 offline tuning-gap pass:**
  - `RomRaider/RomRaider@275f5ef0e15236b062f9c0732350aedbb00746f4` (`GPL-2.0`, `master`; `RomAttributeParser.java`, `DOMRomUnmarshaller.java`, `TableScaleUnmarshaller.java`): consulted for specification facts only (clean-room stdlib-only `guzzionboard/romraider_xml.py`, no code copied) — specifically `<rom base="...">` inheritance, `memmodel` endian override for `float` storage, and axis/table attributes (`swapxy`, `flipx`, `flipy`, static axes). Verified in memory against `RomRaider/SubaruDefs@9b2992eba8133fe5338b89aa77b22c1bb14d6507` (no license stated, `Stable`, `ecu_defs.xml`, 334 ROMs; not bundled).
  - `m44rif/FILE-BIN-YAMAHA-RL78-R5F10PLH@39bddd56747cc9ff3f7b77702733b56b9ef1f051` (no license stated, `main`, 14 `.bin` / 12 unique 27,648 B slices; not bundled): re-verified all 491 3D + 1,143 2D = 1,634 inline blocks (`2,125/2,125` monotonic signed `i16le` axes; unambiguous `u16le` or `0xFF`-padded `u8` Z cells) and added strictly read-only `guzzionboard/yamaha_rl78.py` / `yamaha_rl78_tune.py` (`POST /api/tools/yamaha-rl78`, `yamaha-rl78` CLI). `yamaha_rl78` remains `VERIFY_ONLY` (no edit/repair).
  - RomRaider forum uninspected Kawasaki leads: `https://www.romraider.com/forum/topic960.html` (& `t=960&start=15`, `RidgeRacer`, 2006–2007 — 2000–2003 ZX-12R 16-bit Denso `D151851-4410` / `68HC916`, 96 KiB, uninspected `.zip`s `zzr-t006.zip` & `zzr_defs_001..007.zip`, no license) and `https://www.romraider.com/forum/viewtopic.php?f=8&t=9153` (`T.Paul`, 2012 — 2009–2012 ZX-6R US `21175-0221.bin.zip`, uninspected, no license). Used alongside `kawasakiworld.com` / `bikeland.org` to split `denso_68hc916_zx12r` in `ecu_families/kawasaki.json`. Note: `bikeland.info` (plain text only, intentionally unlinked) is a hijacked domain redirecting to scam ads — do not visit.
  - `Connor-Moyle/open-source-link-g5` (`MIT`): noted that Link `.pclx`/`.pcl5` files wrap `<LinkStorage>` XML in whole-file XXTEA; skipped to avoid bundling proprietary vendor keys.
  - `Jengacat/subaru-dit-defs@5dbf2e1e796444ad0f11ecd888f8e12dac0b208f` (`GPL-3.0`, `main`; `definitions/ecuflash/Imperial/FA20DIT_AV9D100E_EcuFlash.xml`, `FA20DIT_BASE_EcuFlash.xml`; not bundled): consulted strictly to verify multi-file EcuFlash XML `<include>` resolution (targets `<xmlid>`, not exact sibling filename), `address` / `elements` aliases, and `<checksummodule>`. Verified in memory (`AV9D100E` -> `['FA20DIT_BASE', 'AV9D100E']`, `1,091` converted = `817` tables + `274` constants, `1,133` unaddressed/bloblist skipped; parses cleanly via `maps.XdfFile.from_string`).
  - `matiss/motronic-checksum` (`MIT`) and `techie66/libIgnitech@168484b10702` (`GPL-2.0`): checked and skipped (`motronic-checksum` covers BMW car DMEs `0 261 200/203 xxx`, not motorcycles; `libIgnitech` implements live serial `ignitech.{cpp,h}` with no offline `.ign` file format).
  - Clean-room stdlib converters added from published format specifications (no third-party code or definitions bundled): `guzzionboard/hex_image.py` (Intel HEX 32-bit specification & Motorola S-Record `S0–S3/S5–S9`), `guzzionboard/asam_a2l.py` (ASAM MCD-2 MC / ASAP2 syntax), `guzzionboard/denso_draft_tune.py` (wrapping existing `denso_lookup`, `denso_draft`, & `changed_sites`), `guzzionboard/winols_csv.py` (WinOLS semicolon map-list CSV ↔ TunerPro 1.60 XDF, cross-checked against `nyetlabs/xdfkit@4ec935562bb8e6454cab88bf2892eb6ed60c92db`, `LGPL-3.0`, `master`, `olscsv/olscsv.go`; verified in memory against `testdata/olscsv/sample.csv` and real Bosch `.a2l` fixtures `022906032CE-6733.A2L` [5,997 chars], `4B0906018CM-0008.A2L` [5,065], `4B0906018DH-0002.A2L` [4,055], `8N0906018BB-0002.A2L` [5,071] — which surfaced optional `RECORD_LAYOUT` trailing tokens, DAMOS++ EOL-truncated quotes, and `maps.py` rejecting scientific-notation equations; no code or fixtures copied), `guzzionboard/xdf_tools.py` (wrapping existing `xdf_audit`, `xdf_decrypt`, `tunerpro.verify_sum10`, plus structural XDF diff and byte-exact table relocation), and `guzzionboard/bin_patch.py` (`gob-json` SHA-256-pinned reversible patch, IPS, IPS32).
  - `NetworkDir/moto-ecu-checksum@0849357fbdee09779a8b1a910ee3cc29e03325e3` (`main`, README states MIT, no `LICENSE` file; re-checked 2026-12-18): 8 closed PRs (latest #8 Continental M3C), 9 algorithm files on `main` — all 9 already present in `ecu_image_checksums.VERIFIERS` (now wired directly into `#checksumWorkbench` via `POST /api/tools/ecu-checksum` along with the remaining 13 repairable families and `yamaha_rl78`).




