# 2026-12-16 Missing-Bikes Research Sweep & Offline Decoder Expansion

**Status:** Dated research snapshot + implementation receipt (2026-12-16).
**Safety envelope:** `hardware_tested=false`, `flash_open=0`, strictly passive /
read-only offline decoders only, zero transmit/control/unlock/RSA-forging paths,
zero bundled binaries, XDFs, DBCs, patches, or OEM PDFs, zero customer VINs/PII.

## 1. Baseline & Backlog Audit (at commit `3238297` / `origin/main` `b8c8c2c`)

- **Catalog baseline:** 816 vehicles across 24 makes, 92 ECU profiles (14 with
  0 mapped vehicles), 8 wired `canlog.OFFLINE_DECODERS`, 12 unwired
  `decode_capture` modules, 95 entries in `catalog/dtc_manufacturer.json`.
- **0-row makes with existing repo code/verifiers:** `Energica`
  (`energica_bms_can.py`), `Indian` (`indian_springfield_can.py`), `Zero
  Motorcycles` (`zero_can.py`, `zero_sr_battery_can.py`), plus `Bajaj` /
  `Italjet` / `RKS` (checksum-only in `moto-ecu-checksum`, no protocol repo
  with verified offsets yet).
- **Absent specific models with existing repo decoders:** `Triumph Tiger 1200`
  (`triumph_can.py` / `triumph_can_research.json`), `Yamaha YZF-R9`
  (`yamaha_r9_can.py`).
- **Absent notable models/makes:** BMW R 1200 GS (K25/K255), Aprilia RS/Tuono/
  Tuareg 660, KTM 1390/1290/890/390, Yamaha Ténéré 700 / Tracer 9 / R3, Royal
  Enfield Himalayan 411/450 & 350s, and Sur-Ron Light Bee.

## 2. Implemented Changes (Steps 1–4)

### 2.1 Pinned Upstream Sources Integrated

| Make / Model | Repository & Pinned Commit | License | Notice File | Integration |
| --- | --- | --- | --- | --- |
| Energica Eva Ribelle (2021) | `danieltroger/cool-eva` @ `154a8b66e8a6` (2026-12-12, +84 commits from `849ad29fe11a`) | AGPL-3.0 | Root `LICENSE` | Refreshed `guzzionboard/energica_bms_can.py` (+19 passive IDs: `0x020`, `0x022`, `0x025`, `0x02C`, `0x0A0`, `0x101`, `0x104`, `0x109`, `0x10A`, `0x10B`, `0x125`, `0x127`, `0x206`, `0x207`, `0x300`, `0x305`, `0x306`, `0x412`, `0x501`), wired into `OFFLINE_DECODERS`, added 154 `ENERGICA:<comp>-<sym>` DTCs, added `energica_eva_can_research.json` + 1 vehicle row. |
| Indian Springfield (2017, TS 111) | `Prinsessen/indian-thunderstroke-canbus` @ `f28cbfba61ff` (2026-12-11, +7 commits from `15799596e463`) | MIT | `LICENSES/Indian-Thunderstroke-CAN-MIT.txt` | Updated `guzzionboard/indian_springfield_can.py` to canonical `OFFLINE_DECODERS` dict (`PROFILE = 'indian_springfield_j1939'`), added PGN 65215 byte 4 (SPN 907 rear wheel slip), wired into `OFFLINE_DECODERS`, added 264 `INDIAN-TS111:SPN<spn>-FMI<fmi>` DTCs, added `indian_springfield_j1939_research.json` + 1 vehicle row. |
| Zero Motorcycles (11-bit CAN) | `RIAEvangelist/zero-motorcycle-canbus` @ `2d9cac6d87b9` (2022-01-23) | MIT | Cited (existing) | Wired `guzzionboard/zero_can.py` (`PROFILE = 'zero_broadcast'`, 31 IDs) into `OFFLINE_DECODERS`, added `zero_can_research.json` + 1 vehicle row (`S / DS / FX (11-bit CAN)`). |
| Zero Motorcycles (29-bit battery CAN) | `rscullin/beambreak` (`SR_Battery.dbc`, existing) | Unstated (open per policy) | Cited (existing) | Added 1 vehicle row (`SR / SR-F (29-bit battery CAN)`) pointing to existing `zero_sr_battery_can_research.json`. Upstream TX emulator remains omitted. |
| Triumph Tiger 1200 (Gen 3) | `talss89/motorcycle-canbus-info` @ `b65a4a8d` (existing) | MIT | `LICENSES/MotorcycleCanbusInfo-MIT.txt` | Added 1 vehicle row (`Tiger 1200 (Gen 3)`, 2017–2021) pointing to existing `triumph_can_research.json`. |
| Yamaha YZF-R9 (2026) | `DeziderMesko/motocan` @ `acdb1464e327` (existing) | NOASSERTION (open per policy) | Cited (existing) | Added `yamaha_r9_can_research.json` + 1 vehicle row (`YZF-R9`, 2026) for existing `yamaha_r9_can.py`. |
| BMW R 1200 GS (K25) | `janimm/RealDash-extras` @ `cedfdf491b53` (2026-05-11) + `4G-Gregg/BMW-GS-CAN-Sniffer` @ `6d402668f95d` (2016-01-29) + `zooo00/esp32-CAN` @ `8d6eb6da0b47` (2026-09-30, bus notes) | Unlicense / MIT / MIT | `LICENSES/RealDash-Extras-Unlicense.txt`, `LICENSES/BMW-GS-CAN-Sniffer-MIT.txt` | Added `guzzionboard/bmw_r1200gs_k25_can.py` (8 IDs: `0x10C`, `0x130`, `0x294`, `0x2A8`, `0x2BC`, `0x2D0`, `0x32F`, `0x3FF`), wired into `OFFLINE_DECODERS`, added `bmw_r1200gs_k25_can_research.json` + 1 vehicle row. |
| KTM 1390 Super Duke R EVO | `sruon/ktm-1390-can` @ `c5cdfefc929d` (2025-02-04) | MIT | `LICENSES/KTM-1390-CAN-MIT.txt` | Added `guzzionboard/ktm_1390_can.py` (8 IDs: `0x120`, `0x129`, `0x12A`, `0x140`, `0x290`, `0x4EA`, `0x550`, `0x5D1`), wired into `OFFLINE_DECODERS`, added `ktm_1390_can_research.json` + 1 vehicle row. |
| Yamaha Tracer 9 / CP3 (2021–2024) | `bratukh/yamaha-cp3-can` @ `57a36db5119b` (2026-11-24) | MIT (code) / CC BY 4.0 (data/DBC) | `LICENSES/Yamaha-CP3-CAN-MIT-CCBY4.txt` | Added `guzzionboard/yamaha_cp3_can.py` (all 18 IDs / 48 Motorola `@0+` signals + derived wheel slip; DBC not vendored), wired into `OFFLINE_DECODERS`, added `yamaha_cp3_can_research.json` + 1 vehicle row. |
| Sur-Ron Light Bee (Greenway LP008) | `patagonaa/surron-light-bee` @ `9f66a79d0a35` (2025-06-30) | CC0-1.0 | `LICENSES/Surron-Light-Bee-CC0-1.0.txt` | Added `guzzionboard/surron_light_bee_rs485.py` (offline 9600 8N1 RS485 parser, following `buell_ddfi2_serial.py`), added `surron_light_bee_rs485_research.json` (`transport: "none"`) + 1 vehicle row. OEM PDFs in upstream `docs/` excluded. |

Attribution (CC BY 4.0 data): yamaha-cp3-can contributors,
<https://github.com/bratukh/yamaha-cp3-can>, CC BY 4.0. Layouts were
reimplemented cleanly as passive candidate decoders without vendoring the DBC;
hypothesis signals retain `_hypothesis` suffixes.

### 2.2 Resulting Totals & Web/Demo Wiring

- `catalog/vehicles.json`: **816 → 826** vehicles across **24 → 28** makes
  (+`Energica`, `Indian`, `Sur-Ron`, `Zero Motorcycles`).
- `catalog/ecus/*.json`: **92 → 100** profiles (`flash_open: 0`,
  `unrouted_makes: []`, `orphan_definitions: []`).
- `canlog.OFFLINE_DECODERS`: **8 → 14** wired decoders, matching
  `web/index.html` `#canlogDecoder`, `web/app.js` profile labels, and browser
  mirrors in `web/demo-lab.js`. `web/demo-data.json` rebuilt via
  `scripts/build_demo_data.py`.
- `catalog/dtc_manufacturer.json`: **95 → 513** entries (+154 `ENERGICA:*`,
  +264 `INDIAN-TS111:*`).
- No new `data-tool-cat=` panels added (`web/index.html` tool count remains 50).

### 2.3 Upstream Discrepancies Verified & Resolved During Implementation

- **KTM 1390 (`sruon/ktm-1390-can@c5cdfefc929d`):**
  1. Upstream README `B[k]` notation is MSB-0 (`1 << (7 - k)`), verified across
     `killswitch_toggle.log`, `buttons_merged.log`, `front_brake_pressure.log`,
     `rear_brake_pressure.log`, `startup_killswitch_off.log`,
     `turn_hazards.log`, `high_beam.log`, and `suspension.log`.
  2. Upstream README labels the gear/clutch frame `0x128`, whereas
     `dumps/clutch.log` holds `0x128` payload constant and toggles `0x129`
     `D[0]` between `0x00` and `0x08` (matching `ktm_690_can.py`).
  3. In `slip_adj_7_to_9_to_7.log`, `0x12A` `D[3]` steps `0x1C` (`7 << 2`) to
     `0x24` (`9 << 2`), decoded as `(D[3] >> 2) & 0x0F` with raw byte retained.
- **BMW R 1200 GS K25:** `RealDash-extras` places LE24 odometer km in `0x3FF`
  bytes 5–7 while `BMW-GS-CAN-Sniffer` attributes odometer to `0x3F8` and
  ambient light/clock to `0x3FF`. Both facts are documented in the decoder;
  `0x3FF` odometer is labeled candidate-only.
- **Energica Eva Ribelle (`cool-eva@154a8b66e8a6`):** `0x200` `b0`/`b3` carry
  VCU-seen pack temperatures (shifted non-linearly above 28 °C on custom BMS
  configs); `0x206` `b7` is omitted as a config-dependent duplicate; `0x501`
  `b6-7` (`P_TEMP`) is omitted because the vendor scaling gives ~390 °C;
  `0x10B` omits saturated (`0` or `>= 65000`) consumption pairs; DTCs use the
  composite `(component, symptom)` key because `U0182` maps to two components;
  `MIL` preserves `yes`/`no`/`unspecified` (`null` is not treated as `false`).
  Read-only OBD-II Modes `03`/`07`/`0A` hit VCU response `0x7EF` (metadata only;
  no transmit or Mode `04` clear).
- **Indian Springfield (`indian-thunderstroke-canbus@f28cbfba61ff`):** PGN
  65215 (SA 11) byte 4 is SPN 907 rear-minus-front wheel slip
  `(b4 - 125) / 16` km/h for `b4 <= 250` (`251–255` = `None`). `PGN_SOURCE`
  remains the 5 original PGN/SA pairs synced with `web/brand-tools.js`.

## 3. Deferred & Rejected Candidates

- **Deferred (hypothesis-grade / WIP / unverified / no license):**
  - `OperonTeam/yamaha-tenere700-2025-can-dbc` @ `bb113aa5218d` (MIT, 2025+
    Ténéré 700 CCU): mostly `Hyp_*` / `Match_*` hypothesis signals — wait for
    confirmed captures.
  - `rd400/Aprilia-CANbus` @ `3d705b031c11` (no license, 2023 RS 660, 24 `BO_` /
    54 `SG_`): AI-assisted WIP on one bike, unverified.
  - `shotnine/energiCAN` @ `d6dcc25655c4` (GPL-3.0): derives byte layouts from
    `cool-eva`; upstream primary `cool-eva` was used directly instead (TX
    charge/mode commands excluded).
  - `cepr/energica_21700_battery` @ `5ebfb8a2ec50` (Apache-2.0): hardware
    reference only (2018 Ego replacement pack).
  - `kconger/org.thcongers.mcluster` @ `8b8e3b0aaff5` (GPL-2.0): BMW Motorrad
    Android cluster (uninspected).
  - `SumedhSankhe/interceptor650-mfd` @ `28834d080cc5` (Apache-2.0) /
    `Pramod-kale/RE650-DigitalCluster` @ `9fd40625f271` (MIT): standard OBD-II
    (Royal Enfield 650s already mapped to `generic_obd_can_11bit`; watch
    issue #130 for read-only UDS `0x22`).
  - `zero-motorcycle-community/zero-log-parser` @ `ff84d03a60bf` (no license):
    offline `.bin` MBB/BMS log parser (separate future candidate).
  - `EduRestrepo/KTM-Bus` @ `0951c6d68ca5`, `jayasuryashaju/adv390-dash` @
    `787e3a345374`, `TySweeden/Aprilia_2017_2019_CanBus_Controls`,
    `shmick/triumph-canbus-gearinfo`, `jie20251029-oss/rs485-tool` (no license /
    narrow / uninspected).
  - `billyjack2/CAN-DBC-Collection` @ `6e2f88fd6cd9` (no license, already
    pinned; never vendor): remaining unexploited moto subdirs include MV Agusta
    F3, BRP Can-Am/Ski-Doo, Polaris, Aprilia RS660/RSV4, BMW S1000RR, Ducati
    V4/1299, Honda CBR, Kawasaki ZX/KX, KTM 1190/390, Triumph, Yamaha R1/R6/R3.
- **Rejected / Do Not Import:**
  - `Tekgnome-svg/CFMoto-675`: **`CC-BY-NC-ND-4.0`** (violates project license
    policy in `docs/EXTERNAL_MOTORCYCLE_RESEARCH.md`).
  - `HectorMtz22/pulsar-scanner` @ `a658d088b9e2` (no license, Bajaj Pulsar
    N160): `PidCatalog.cpp` marks LID `0x01` payload as `PLANTILLA`
    (uncalibrated template).
  - `patagonaa/surron-light-bee/docs/*.pdf`: OEM PDFs — do not bundle.
  - `AutotronicCommunity/ARDUINO_READ_ECU_MX_KING_V1` (unlock key),
    `Laufbursche42/mvagusta-unlock` (unlock tool), `samkhazi/Motor-Cycle-Tuning`
    (404), `Mimi21051980/Mon-Spyder` (static HTML only), `OBDb` org (car-only).
