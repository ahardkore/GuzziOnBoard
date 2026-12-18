# Kawasaki Completeness Audit & Target Ledger

**Status as of 2026-12-17:** **Not complete.** Kawasaki spans **56** catalog
rows (**47** unique models, 2000–2026+, plus **8** census-only models tracked
without a diagnostic row) across **9** ECU profiles (all tracked in
`tune_readiness`), with `flash_open = 0`, `tunable_now = false`,
`hardware_tested = false`, **0** bundled XDF definitions, and **0** verified
Kawasaki checksum algorithms (`kawasaki_all`: `unimplemented`,
`images_checked = 0`).

Unlike Moto Guzzi, **every legacy/modern ICE Kawasaki ECU part number shares
the `21175-` prefix regardless of silicon vendor** (Denso SuperH/M32R/RH850,
Mitsubishi Electric MH8xxx, or Keihin), while the 2024+ Ninja 7 Hybrid
reports `49245-` / `26105-` controller part numbers. Read
[Kawasaki ECU families](KAWASAKI_ECU_FAMILIES.md) for the full silicon census
and `guzzionboard/catalog/ecu_families/kawasaki.json` for its machine-readable
form.

## 1. Per-profile matrix (9 Kawasaki ECU profiles)

| Profile | Rows | Transport | Confidence | `physical_supported` | Capabilities | Active params | Offline / notes | Primary blocker(s) |
| --- | ---: | --- | --- | :---: | --- | ---: | --- | --- |
| `kawasaki_er6n_2006` | 1 | K-Line KDS 10250 | `unknown` | **Yes** (synthetic-tested) | `["live"]` | 11 | `iKawa` (MIT, `79eb9049`); `charging_system` procedure | No hardware test, ID, DTC read/clear, actuators, XDF, or checksum. |
| `kawasaki_versys650_2012` | 1 | K-Line KDS 10400 | `unknown` | **Yes** (synthetic-tested) | `["live"]` | 7 | `aster94/Keyword-Protocol-2000` (`94c4ff06`, MIT/GPL-3.0). **PID swap note:** upstream `ISO.h:81-82` assigns `0x05=IAT`, `0x07=IAP` (opposite to `iKawa`, `KDS2Bluetooth`, `kawasaki-can-hack`). | Verify `0x05`/`0x07` on hardware; no ID, DTC, XDF, or checksum. |
| `kawasaki_kds_research` | 49 | K-Line KDS 10400 | `unknown` | **Yes** (synthetic-tested) | `["live"]` | 7 raw (`raw_04`–`raw_0c`) | Covers 41 vendor-listed models (2000–2020) across mixed Denso/Mitsubishi/Keihin silicon; now tracked in `tune_readiness` (9/9). | Raw unscaled bytes only; requires model-specific hardware captures for scaling, ID, and DTCs. |
| `kawasaki_kds_generic_research` | 0 | K-Line KDS/SDS 10400 | `unknown` | **Yes** (opt-in ECU-only) | `["live"]` | 7 raw | Opt-in raw diagnostic probe; cites `kawasaki_w230.py` (`digitwolf/w230`, MIT, `0x09` RPM / `0x0C` speed). | Not model-specific; synthetic-tested only; no verified sensor scaling or DTCs. |
| `kawasaki_ninja7_hybrid` | 1 | CAN 500k `0x764`/`0x746` | `unknown` | **Yes** (synthetic-tested) | `["identify", "live", "dtc_read"]` | 9 | `mgithens1/kawasaki-can-hack` (MIT, `26820ddf`); `charging_system`; companion offline passive decoder `kawasaki_ninja7_can` (12 broadcast IDs). | Nonzero `0x18 0x01` DTC layout unconfirmed (0 DTCs on source bike); 6-byte SecurityAccess `0x27 0x07`/`0x06` unknown (1 attempt/key cycle); no memory read/write. |
| `kawasaki_kds3_can_research` | 1 | CAN 500k (passive) | `unknown` | No | `["live"]` (offline) | 0 | `Concours 14 / 1400GTR` (2010–2022). Offline passive decoder `kawasaki_kds3_can` (`zggtr.org` topic 20461.0 via `forum.arduino.cc/t/1455097`). | No active KDS3 request/response capture (`0x700`–`0x7FF`); do not merge with Ninja 7 Hybrid or 2023+ RH850 CAN lanes. |
| `kawasaki_ninja650_2023_2026` | 1 | CAN (research-only) | `unknown` | No | `[]` | 0 | Opt-in `generic_obd_can_11bit` cross-referenced for standard Euro 5/5+ OBD-II PIDs/Mode 03. | No proprietary CAN capture, calibration dump, XDF, or checksum. |
| `kawasaki_z650_2023_2026` | 1 | CAN (research-only) | `unknown` | No | `[]` | 0 | Opt-in `generic_obd_can_11bit` cross-referenced; vendor title says 2023–2025 vs feature list 2023–2026. | No proprietary CAN capture, calibration dump, XDF, or checksum. |
| `kawasaki_zx6r_636_2024_2026` | 1 | CAN (research-only) | `unknown` | No | `[]` | 0 | Opt-in `generic_obd_can_11bit` cross-referenced. | No proprietary CAN capture, calibration dump, XDF, or checksum. |

### Census-only models (no `vehicles.json` diagnostic row)

Eight models appear in `guzzionboard/catalog/ecu_families/kawasaki.json` from
commercial silicon/XDF listings without a `vehicles.json` row, and are
deliberately **not** assigned to `kawasaki_kds_research` until a diagnostic
profile is evidenced: `Ninja 500`, `Z500` (`denso_rh850_can`); `H2`, `H2R`,
`H2 SX`, `Z H2` (`mitsubishi_mh8xxx`); `KLX230`, `KLX300` (`keihin_kline_small`).

## 2. Gaps closed in the 2026-12-17 pass

1. **`guzzionboard/kawasaki_kds3_can.py` + `web/demo-lab.js` (`decodeKds3CanCapture`) source-parity fixes** (against `forum.arduino.cc/t/1455097` post #3, `zggtr.org` topic 20461.0):
   - Stopped mapping unlabeled `0x221` to `steering_unlocked` (now `unlabeled_status_raw`; `0x223` remains `steering_unlocked`).
   - Fixed `0x225` K-ACT mode from `bool(data[0])` (which falsely marked `1` = Low Combined as `kact_high_combined`) to `kact_mode_raw` / `kact_low_combined` (`1`) / `kact_high_combined` (`2`).
   - Fixed `0x010` (`Front/Rear Wheel Speed`) falling into `button_state_raw` (now `wheel_speed_raw`; `0x050`/`0x058`/`0x060` explicitly tag `button: 'ktrc'|'kact'|'mode_eco'`).
   - Fixed off-by-one byte indexing on `0x695`/`0x696` TPMS frames: `data[7] == 0x00` reads `data[4]` (0.2 PSI), `data[5]` (counter), `data[6]` (repeat 0.2 PSI); `0x695` with `data[7] == 0xFF` reads `data[0..3]` sensor ID and `data[5]` (0.2 PSI).
   - Added `brake_released` (`data[0] == 8`) on `0x018` and raw `0x230` (`ktrc_error_raw`), and corrected `kawasaki_kds3_can_research.json` scope from generic `"2018+ Euro5 CAN"` to `"2010–2022 Concours 14 / 1400GTR"`.
2. **Added offline passive Ninja 7 Hybrid CAN decoder (`guzzionboard/kawasaki_ninja7_can.py`)** + `web/demo-lab.js` (`decodeNinja7CanCapture`) + `canlog.OFFLINE_DECODERS` (`kawasaki_ninja7_can`, 14 → 15) + `web/index.html` `#canlogDecoder`:
   - Reimplemented read-only from `mgithens1/kawasaki-can-hack@26820ddf88d6` (MIT, `LICENSES/Kawasaki-CAN-Hack-MIT.txt`): `0x050`, `0x054`, `0x121`, `0x222`, `0x271`–`0x273` (ASCII ECU ID), `0x280`, `0x282` (`byte[1] / 8.0` V), `0x284`, `0x720` (IAT1/IAT2 + T3–T6), and `0x728`.
3. **Closed `tune_readiness.py` omission:** Added `kawasaki_kds_research` (49 rows / 41 models) to `EXTRA_PROFILES["Kawasaki"]` (8 → 9 of 9 profiles).
4. **Catalog completeness (`vehicles.json` + ECU JSONs + `ecu_families/kawasaki.json`):**
   - Populated all **52** previously blank Kawasaki `displacement` fields (including honest dual-span labels `"953/1043"` on `Z1000` 2003–2015 and `"599/636"` on `ZX-6R Ninja` 2003–2015).
   - Added `Concours 14 / 1400GTR` (2010–2022, 1352 cc) mapped to `kawasaki_kds3_can_research` (`physical_supported: false`) and placed it in `ecu_families/kawasaki.json` `unresolved` (6 → 7) under the existing `ZX-14`/`ZZR1400` dispute.
   - Documented the upstream `aster94` `ISO.h:81-82` `0x05`/`0x07` swap in `kawasaki_versys650_2012.json` without silently altering wire bytes.
   - Cross-referenced opt-in read-only `generic_obd_can_11bit` in `kawasaki_{ninja650_2023_2026,z650_2023_2026,zx6r_636_2024_2026}.json`.
   - Fixed the factual contradiction in `docs/KAWASAKI_ECU_FAMILIES.md` (which previously claimed `ZX-10R Ninja` sat in `unresolved`, whereas `kawasaki.json` places it in `mitsubishi_mh8xxx` with the dispute recorded separately).
5. **Added 54 Kawasaki manufacturer reference service codes (`dtc_manufacturer.json`, 551 → 605):**
   - **35** `KAWASAKI-DFI:*` codes (`11`–`95`, `3A`) from Kawasaki factory service manual tables (Z650 ABS `99924-1516-01`, Versys 650, Z1000SX, 2009 ZX-10R, 2003 ZX-6R, Versys-X 300, early dual-CKP Vulcan V-twin), preserving explicit generation splits on codes `24`, `25`, and `94` plus printed OBD-II DTC pairings.
   - **19** `KAWASAKI-ABS:*` codes (`13`–`89`, incl. KIBS `b13`–`b89`).
6. **Added 8 OEM-spec Kawasaki gearing presets (`tools.py`, `GEARING_PRESETS`, 60 → 68):** Ninja 400 / Z400, Ninja 650 / Z650 / Versys 650, Z900, Ninja ZX-4RR, Ninja ZX-6R (636), Ninja ZX-10R / ZX-10RR (2021+), Ninja H2 / H2R, and KLR650 (2022+, 5-speed), each derived directly from Kawasaki OEM gearbox tooth counts.
7. **CLI capture-analyzer, browser decoder, and live-DTC parity:**
   - Updated `scripts/analyze_kawasaki_capture.py` (`kds3-passive-can`) to fix the same `0x695`/`0x696` off-by-one TPMS byte indexing (`data[4]`/`data[5]`/`data[6]` when `data[7] == 0x00`, plus `0x695` `data[7] == 0xFF` unknown sensor ID hashed unless `--include-raw`), add `0x018` `brake_released` and `0x230` `ktrc_error_raw`, round `0x130` PSI, distinguish `0x010` wheel speed, `0x050`/`0x058`/`0x060` buttons, and `0x220`–`0x227` statuses, and scope the lane to 2010+ Concours 14 / 1400GTR. Added upstream `0x05`/`0x07` swap notes to the `versys-650-2012-kline` lane.
   - Cross-documented the `0x120` coolant formula split between `forum.arduino.cc/t/1455097` post #1 (`raw - 40 °C`, retained in `kawasaki_kds3_can.py`) and `Maxkazoo/Kawasaki-CAN-Torque-Adapter@ce06cf7ab28a` (`Data1 - 60 °C`, plus `0x110` `BE16 / 10 km/h` and `0x32F` raw fuel flow, already scoped in the `concours14-2011-kds3-can` analyzer lane).
   - Expanded `web/multibrand-offline.js` (`researchKawasaki`) and `web/brand-tools.js` from 7 to all 11 ER-6n local IDs implemented in `guzzionboard/protocol/kawasaki_er6n.py` (adding `0x02` starter switch, `0x05` intake air pressure, `0x08` atmospheric pressure, and `0x44` elapsed counter) while preserving all existing frames and updating `tests/test_brand_tools_panels.py`.
   - Enriched `KawasakiNinja7Session` `read_dtcs()` in `guzzionboard/diagnostics.py` with matching catalog SAE/manufacturer descriptions while appending `(candidate layout; nonzero records not confirmed)` and keeping `status: "uninterpreted"` and `warning_indicator: None`.
   - Added standalone `ninja7-2024-passive-can` lane in `scripts/analyze_kawasaki_capture.py` mirroring all 12 MIT `kawasaki-can-hack` broadcast IDs while digesting `0x271`–`0x273` ECU ID parts by default unless `--include-sensitive` is passed.
   - Updated `web/help-content.js` (`#kawasakiKds` 11-ID summary, Kawasaki profile lists, and 4 `GOB_HELP.ecuNotes` entries), `README.md` (`15` offline CAN decoders incl. `kawasaki_ninja7_can`, `40` CLI subcommands, `Kawasaki` `47/9`, `Moto Guzzi` `82/10`), and `docs/TUNING_GAPS_BY_FAMILY.md` (`100` catalog profiles, `89` make↔profile routes, updated `Kawasaki` / `Moto Guzzi` rows).

## 3. External leads audited & rejected / deferred

| Lead | License | Outcome | Reason |
| --- | --- | --- | --- |
| `kaivyy/ApexECUVault@9fb8f2f5` (`01_MOTORCYCLES/KAWASAKI/*.xdf`, 15 files) | MIT | **Rejected** | AI-generated placeholder templates (`Antigravity 2026`, `sig扩大="0"`, invalid `<EMBEDDED>`/`embedinfo _type="1"`, round offsets `0x18000`/`0x20000`/`0x42000`, ZX-6R RPM axis capped at 8000). **0** `.bin` files; **0** Kawasaki checksum engine in `00_TOOLS_AND_CHECKSUM_ENGINES/`. |
| `billyjack2/CAN-DBC-Collection@6e2f88fd6cd9` (`KAWASAKI/*.dbc`) | None | **Rejected** | No license (AiM protocol exports) and severe AiM-to-DBC export corruption (`@1+` LE offset bug causing overlapping signals and `DLC=9` on `KIT_RACING`, `ZX10R_2016`, `ZX4RR_2023`, `ZX6R_2013`; `KX_can1v3` `0x688` has 0 signals). |
| GitHub code/repo sweep (8 code + 16 repo searches, 2026-12-17) | — | **No `.bin` / checksum** | Zero real Kawasaki `21175-*` `.bin` firmware dumps and zero public Kawasaki checksum engines found. |
| `HerrRiebmann/KDS2Bluetooth@bb8be32a6ed5` (`TKawa.ino`) | GPL-3.0 | **Deferred (cited)** | Independently confirms KDS `0x21` PIDs (`0x04`–`0x0C`, `0x44`, `0x56`, `0x5B`, `0x5F`, `0x66`), `0x13 0x01`/`0x02` DTC reads, `0x14 0x01` clear, and `0x12 <n> 0x01 0x54` freeze-frame reads. Recorded in `ecu_families/kawasaki.json`; live integration deferred pending hardware capture and explicit DTC byte-decoding verification. |
| `Maxkazoo/Kawasaki-CAN-Torque-Adapter@ce06cf7ab28a` | None (no root `LICENSE`; README says GPL-3.0) | **Cite-only** | 2011 Concours 14 / GTR1400, 500 kbit/s CAN, TX `0x7E4` / RX `0x746`. `DataConversion.cpp` uses `0x120` `Data1 - 60 °C` (diverging from forum post #1 `raw - 40 °C`), `0x110` `BE16 / 10 km/h`, and `0x32F` raw fuel flow; no committed raw capture. Handled separately in `scripts/analyze_kawasaki_capture.py` (`concours14-2011-kds3-can`). |
| `uronour/suzuki-Kawasaki-ecu-tool@4f92cc2adab2` | None | **Cite-only** | All rights reserved; confirms 2004 ZX-10R KDS K-Line (`0x11`, 10400, `10 80`, `21 04/06/09/0B/0C`) and that `0x23` ReadMemoryByAddress fails outside boot/flash mode. |
| `digitwolf/w230@c4e11d7d` (`guzzionboard/kawasaki_w230.py`) | MIT | **Candidate only** | Standalone 2-register candidate table (`0x09` RPM `*0.25`, `0x0C` speed `*1.0`); kept unpromoted until validated on hardware. |
| `drowland341/pwc-scan-desktop` | MIT | **Deferred** | Kawasaki PWC (Jet Ski) KDS scanner; not a motorcycle fitment source. |
| RomRaider forum `topic960.html` & `t=960&start=15` (2006–2007, `RidgeRacer`) | None stated | **External lead (uninspected)** | Live `.zip` attachments (`zzr-t006.zip` `id=1130`, `zzr_defs_001/002/004_with_maps/007.zip` `id=1154, 2786, 2958, 3327`) describing 2000–2003 ZX-12R 16-bit Denso `D151851-4410` / Motorola `68HC916` (96 KiB, cal at `0x10000`, `ZZR-T006` at `0x17F10`; `21175-1065EU/-1069US/-1079US/-1089US`). Binary `.zip`s not downloaded or inspected; no checksum/map verified here. Used to split `denso_68hc916_zx12r` from `denso_superh_2000s` (2004–2005 `21175-0038` SH7052) in `ecu_families/kawasaki.json`. Users holding a local RomRaider XML may convert it offline with `python -m guzzionboard romraider-xml`. |
| RomRaider forum `viewtopic.php?f=8&t=9153` (2012, `T.Paul`) | None stated | **External lead (uninspected)** | Live uninspected `21175-0221.bin.zip` (`id=18841`, ~1 MiB zipped — unusually uncompressible; no definition or license) for 2009–2012 ZX-6R US. Related thread `t=14821` has no attachment; `t=10969` `zx6_001.xml` is dead. |
| `bikeland.info` (do not visit; plain text only, not linked) | — | **Avoid (hijacked domain)** | Redirects to scam/ad pages; use `bikeland.org` or `kawasakiworld.com` instead when cross-checking ZX-12R part numbers. |

## 4. Remaining blockers

1. **Real Kawasaki stock `.bin` dumps (≥ 2 per family)** — required to scan and verify in-image checksum algorithms (moving `kawasaki_all` off `unimplemented`) and to validate `denso_lookup.py` on an actual Kawasaki Denso image (currently only pinned against a Suzuki `32920-41G00` dump).
2. **Real, non-fabricated XDF / table definitions** — zero public Kawasaki XDFs exist outside commercial vendors; `denso_draft.py` can draft shape-and-address tables from a user-supplied Denso dump, but RH850, Mitsubishi MH8xxx, and Keihin lack public descriptor layouts.
3. **Hardware K-Line & CAN captures** — confirm `kawasaki_versys650_2012` `0x05`/`0x07` ordering, scale `kawasaki_kds_research` per model, validate `0x13 0x01`/`0x02` KDS DTC framing, capture Ninja 7 Hybrid running-engine / nonzero-DTC frames, and capture 2023+ Euro 5 CAN diagnostic lanes (`0x7DF`/`0x7E0`/`0x7E8` vs proprietary IDs).
4. **Bootloader / SecurityAccess & recovery** — Kawasaki `0x23` is blocked outside boot/flash mode, Ninja 7 Hybrid uses 6-byte random seeds (`0x27 0x07`/`0x06`, 1 attempt/key cycle), and no read/write or recovery path is evidenced.
