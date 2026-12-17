# Moto Guzzi Completeness Audit & Target Ledger

**Status as of 2026-12-17:** **Not complete.** Moto Guzzi spans **101** catalog
rows (**82** unique models, 1990–2026) across **10** Magneti Marelli ECU
families, with `flash_open = 0` and `hardware_tested = false` across every
profile. Only **3** families are `physical_supported: true` (`5am`, `16m`, and
identify-only `7sm`), **5** are `editable_offline` (`5am`, `7sm`, `miug3`,
`15rc`, `15m`), **3** lack a verified offline checksum (`16m`, `p8`, `p7`), and
**2** Euro 5/5+ CAN families lack both physical wire captures and TunerPro
definitions (`miug4`, `11mp`).

This document records the exact per-family state, the evidence-backed gaps
closed in the 2026-12-17 completeness pass, the external leads audited and
explicitly deferred/rejected, and the exact remaining hardware, capture, and
artifact blockers.

## 1. Per-family matrix (10 Moto Guzzi ECUs)

| ECU | Rows | Transport | Confidence | `physical_supported` | Capabilities | Params / Act / Routines | XDFs (bundled) | Offline edit & checksum | Primary blocker(s) |
| --- | ---: | --- | --- | :---: | --- | --- | ---: | --- | --- |
| `5am` | 18 | K-Line KWP2000 10400 fast | `verified-capture` | **Yes** | 10 (incl. live, DTC, actuators, routines, read) | 79 (39 active, 40 dead) / 17 / 2 (`tps_reset`, `self_adaptation_reset`) | 3 (`0x50000` ×2, `0x800` EEPROM) | `offline` (`marelli_5x`, program-frame) | See [5AM completion ledger](5AM_COMPLETION.md); `flash_open = 0` (`source_authorizable_profiles = ["5am"]`). EEPROM live read/write not wired (`eeprom.size = 0`). |
| `7sm` | 7 | K-Line KWP2000 10400 fast | `inferred` | **Yes** | `["identify"]` | 0 / 0 / 0 | 4 (`0xB0000`) | `offline` (`marelli_7sm`, verified on 1 Aprilia Tuono bin) | Needs Moto Guzzi K-Line session capture for PIDs, DTCs, handle/throttle learning, and memory-selector mapping. Ducati CAN 7SM (`matfroh/hypermotard_821_logger`) is a different bus/address. |
| `16m` | 3 | K-Line legacy 1200 → 7680 | `documented` | **Yes** | `["dtc_read", "identify", "live"]` | 11 / 0 / 0 (incl. `tps_trim_raw` `0x0F`, `status_flags_raw` `0x13`) | 3 (`0x8000`, `0x10000` ×2) | `unavailable` (no verified checksum) | Needs a real stock Moto Guzzi 16M EPROM dump to verify the candidate `0xFFAE`/`0xFFB0` checksum, plus a Moto Guzzi 16M capture to confirm `0x06` baro scaling, `0x22` status, and `fault_bit_candidates`. |
| `miug3` | 17 | K-Line KWP2000 10400 | `inferred` | No | `[]` | 18 / 0 / 1 (`throttle_learning`, RELI `0x21`) | 5 (`0x80000`) | `offline` (`marelli_miug3`, program-frame) | Needs a physical Moto Guzzi MIU G3 K-Line capture to confirm wire framing, `21 xx` PIDs, DTC read, `RELI 0x24` buffer transfer, and `IOLI 0x7E` auto-adaptive reset. |
| `15rc` | 21 | K-Line | `inferred` | No | `[]` | 0 / 0 / 0 | 3 | `offline` (`marelli_15x`, 64 KiB + `FA 00` `@0xFFFE`) | Needs a physical Moto Guzzi 15RC K-Line capture (init, ID, PIDs, DTCs). |
| `15m` | 14 | K-Line | `inferred` | No | `[]` | 0 / 0 / 0 | 4 (incl. EEPROM) | `offline` (`marelli_15x`, 64 KiB + `FA 00` `@0xFFFE`) | Needs a physical Moto Guzzi 15M K-Line capture (init, ID, PIDs, DTCs). |
| `p8` | 4 | K-Line legacy direct 7680 | `inferred` | No | `[]` | 0 / 0 / 0 | 1 (`0x8000`) | `unavailable` (no verified checksum) | Only automotive `IAW-04K.P8` (`iaw04k.cs` / `jeckyllX/iawscan`) is open; needs a Moto Guzzi P8 capture and stock EPROM dump. |
| `p7` | 3 | `offline-tuning-only` | `unknown` | No | `[]` | 0 / 0 / 0 | 1 (`0x4000`, `base_offset -0xC000`) | `unavailable` (no verified checksum) | No open diagnostic wire protocol or stock EPROM dump to verify checksum. |
| `miug4` | 5 | CAN (`0x7A0`/`0x7A8` proprietary) | `unknown` | No | `[]` | 0 / 0 / 0 | 0 (`definition:missing`) | `missing` | No physical CAN capture of proprietary `0x7A0`/`0x7A8` exchange; no `GuzziCanDiag` flash reader (245 frame builders inspected, 0 address-carrying); no public XDF. Owners may try opt-in read-only `generic_obd_can_11bit` for standard Euro 5 OBD-II PIDs/Mode 03 DTCs. |
| `11mp` | 9 | CAN (`0x7A0`/`0x7A8` proprietary) | `unknown` | No | `[]` | 0 / 0 / 0 | 0 (`definition:missing`) | `missing` | Same as `miug4`. Owners may try opt-in read-only `generic_obd_can_11bit` for standard Euro 5+ OBD-II PIDs/Mode 03 DTCs. |

All **24** bundled Moto Guzzi XDFs under `guzzionboard/xdfs/moto_guzzi/` match
the latest `von-der-salierburg.de/download/GuzziDiag/` releases inspected on
2026-06-07 and declare **0** `<XDFCHECKSUM>` elements (`tune_workflow.finalize`
supplies checksum handling for the 5 families with implemented verifiers). Only
4 Moto Guzzi models are currently named directly by an XDF title
(`Daytona RS`, `MGX-21`, `V7 III (MIU G3)`, `V85 TT`), plus 1 via applicability
(`Quota 1100 ES`); the remaining definitions are shared by ECU hardware/family.

## 2. Gaps closed in the 2026-12-17 pass

1. **Checksum docstring correction (`guzzionboard/ecu_image_checksums.py`):**
   Removed the erroneous `V100` attribution from `marelli_7sm` (now lists
   `California 1400 / V85 TT Euro 4`; the V100 Mandello uses `11mp`).
2. **Manufacturer & SAE DTC coverage:**
   - Added **38** verified Moto Guzzi CARC 5AM dashboard/ECU codes
     (`MOTOGUZZI-CARC:ECU-00..ECU-62` — 30 confirmed codes from the Breva 1100,
     Griso 8V, Norge 1200, and Stelvio 1200 factory service station manuals,
     omitting the unprinted `ECU 12`/`13`/`31` slots — plus
     `MOTOGUZZI-CARC:DSB-01..DSB-08`) to `guzzionboard/catalog/dtc_manufacturer.json`
     (`513 → 551`).
   - Expanded `guzzionboard/catalog/dtc_sae.json` (`70 → 169`, preserving all
     70 existing keys) with standard SAE J2012 powertrain and network codes
     relevant to Moto Guzzi 5AM/7SM/MIU G3/MIU G4/11MP (dual-lambda heaters,
     fuel trims, oil temperature/pressure, ride-by-wire `P0220–P0223`,
     `P2100–P2138`, `P0638`, 5 V references `P0641–P0653`, CAN
     `U0073`/`U0121`/`U0140`, plus Marelli/Piaggio service-manual notes on
     `P0611` and `P1607`).
3. **IAW 16M legacy diagnostics & key-on checksum check:**
   - Added cross-confirmed raw read-only parameters `tps_trim_raw` (`0x0F`) and
     `status_flags_raw` (`0x13`) to `guzzionboard/catalog/ecus/16m.json`,
     updated the `IAW-16M-Diag` pin to `@6ff938e7580a`, and documented the
     `0x06` barometric limp-value note (`234 counts = 760 mmHg` vs retained
     `3.0 mmHg/count`) and `0x22` 16F-vs-1.6M spare-register nuance.
   - Added `session.fault_bit_candidates` in `16m.json` (cross-confirmed
     against vendored `vendor/ies2/IES_2/ECU/iaw16f.cs` lines 121–143 and
     `IAW-16M-Diag@6ff938e7580a`) and surfaced separate `candidate_faults` +
     `candidate_note` in `LegacyIAWSession` fault reads
     (`guzzionboard/diagnostics.py`) without altering the existing raw
     `REG-XX-BIT-Y` / `legacy-raw-bit` contract.
   - Updated `_legacy_iaw_16m_init` (`guzzionboard/transports/kline.py`) to
     check `wake[5] == sum(wake[:5]) & 0xFF` and append a non-fatal warning to
     `InitResult.detail` on mismatch without rejecting the wake-up.
4. **Profile provenance & Euro 5 OBD-II cross-references:**
   - Cited `jeckyllX/iawscan@309b9a02190c` in `p8.json`,
     `matfroh/hypermotard_821_logger@7a4441ddf562` (Ducati CAN scope note) in
     `7sm.json`, and `ECU_MIU-G3_Training.pdf` (`P0611`, `RELI 0x21`/`0x24`,
     `IOLI 0x7E`) in `miug3.json`, plus cross-references in `15m.json` and
     `15rc.json`.
   - Documented the opt-in read-only `generic_obd_can_11bit` profile in
     `miug4.json` and `11mp.json` for standard Euro 5/5+ emission-related
     OBD-II live PIDs and Mode 03 DTCs over a 6-pin Euro 5 adapter (no
     model-specific fitment claim; proprietary `0x7A0`/`0x7A8` stays blocked).
5. **Compact Block 1042 cc gearing presets (`guzzionboard/tools.py`):**
   - Added `Moto Guzzi — Stelvio (1042)` and `Moto Guzzi — V100 Mandello`
     (`58 → 60` presets) from OEM manual tooth counts (`37/14`, `33/17`,
     `31/20`, `28/22`, `26/24`, `24/25`; primary `48/31 = 1.5484`, final
     `38/12 = 3.1667`, `max_rpm = 9500`). Automatically consumed by
     `/api/tools/gearing`, `web/demo-data.json`, and `#gearPreset`.
6. **Guided read-only TPS check (`guzzionboard/procedures.py`, `web/demo-lab.js`):**
   - Added `tps_rest_check` (*Closed-throttle TPS check*), engine off,
     observing `throttle` rail limits and spread against an optional
     service-manual target angle (explicitly warning against touching sealed
     stop screws or running electronic resets on non-linear PF3C/PF09/PF10
     sensors).
7. **Targeted catalog gap-fill (`guzzionboard/catalog/vehicles.json`):**
   - Added 6 verified Moto Guzzi rows (`95 → 101`, total `835 → 841`):
     `California Bassa` (1999–2000, `15m`), `California EV` (2002–2005, `15rc`),
     `California Stone Metal` (2002–2003, `15rc`), `California 90 Anniversario`
     (2011–2012, `15rc`), `Stelvio 1200 8V` (2012–2016, `5am`), and
     `V9 Bobber Sport` (2019–2020, `miug3`).

## 3. Audited external leads intentionally deferred or rejected

- **`jad3675/IAW-16M-Diag@6ff938e7580a` (`0xFFAE`/`0xFFB0` checksum):**
  Deferred (consistent with [External motorcycle research](EXTERNAL_MOTORCYCLE_RESEARCH.md)).
  Tested only synthetically in the upstream repo; no stock Moto Guzzi 16M
  EPROM `.bin` is bundled to verify the sum range or Ducati 996 HC11 note
  (`$7E6F` / `$FFFF - $7E6F`) against.
- **`5AM_EEPROM_V1.01.xdf` `0x55AA` pair-complement:** The XDF records LE16
  pair sums (`0xA6 + 0xA8 = 0x55AA`, `0xAA + 0xAE = 0x55AA` mod `0x10000`) for
  TPS correction and CO-Trim only (not the whole `0x800`-byte EEPROM or
  immobilizer block). Not promoted to `VERIFY_ONLY` without a real 5AM EEPROM
  dump and independent confirmation; `maps.py` evaluates XDF math equations
  directly when the definition is opened.
- **`billyjack2/CAN-DBC-Collection@6e2f88fd6cd9` (`APRILIA/RSV4_EU5/can1.dbc` &
  `RS660_Trofeo/can1.dbc`):** No Moto Guzzi folder exists, and the Piaggio-group
  Aprilia AiM exports are structurally corrupt (`RSV4_EU5/can1.dbc`: 4 of 30
  messages declare `DLC=9` on `0x106`, `0x262`, `0x7F2`, `0x7F6`; 6 messages
  have overlapping `@1+` bit definitions on `0x100`, `0x262`, `0x601`, `0x7F1`,
  `0x7F3`, `0x7F4`). Rejected — do not transcribe.
- **`matfroh/hypermotard_821_logger@7a4441ddf562` (Apache-2.0):** Documents 27
  KWP2000 `0x21` PIDs on a **Ducati** Hypermotard 821 7SM over CAN `7E0`/`7E8`.
  Not promoted to Moto Guzzi K-Line 7SM (`physical_supported` stays
  identify-only).
- **`victorrgfxx-afk/piaggio-miu@0cbe256926c7`:** Explicitly states its
  `SIM_PROFILE` (`MIU-SIM`) is invented demo data; no real MIU `21 xx` LIDs.
- **`GuzziCanDiag_V0.02.exe` & `_StoredData.bin`:** 0 address-carrying frame
  builders across 245 inspected; `_MIUG4_StoredData.bin` and
  `_11MP_StoredData.bin` are index-ordered streams, not flash readers.

## 4. What is still needed to finish Moto Guzzi

1. **Physical K-Line captures** (with timestamps, raw request/response hex,
   and adapter details) from Moto Guzzi bikes running `7sm`, `miug3`, `15rc`,
   `15m`, `16m` (to verify `0x06`, `0x22`, and `fault_bit_candidates`), and
   `p8`.
2. **Physical CAN captures** of proprietary `0x7A0`/`0x7A8` sessions (plus
   confirmation of `generic_obd_can_11bit` Mode 01/03 responses) on `miug4`
   (V7 850 / V9 Euro 5) and `11mp` (V85 Euro 5/5+, V100 Mandello, Stelvio 1042,
   V7 850 2025+).
3. **Stock, unmodified binary dumps** (provided by owners for local
   verification — never committed to this repository) for `16m`, `p8`, `p7`,
   `5am` EEPROM (`0x800` B), and a Moto Guzzi `7sm` image (complementing the
   single verified Aprilia Tuono `7sm` image) to promote offline checksum
   verifiers.
4. **Public, permissively licensed XDF definitions** (or documented calibration
   layouts) for `miug4` and `11mp`.
5. **Bench/on-bike validation** per
   [Physical validation](PHYSICAL_VALIDATION.md) and
   [5AM completion ledger](5AM_COMPLETION.md) before lifting any write gate.
