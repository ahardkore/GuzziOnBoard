# CFMoto research coverage

Last updated: 2026-12-16. `hardware_tested = false`, `flash_open = 0`. No firmware
binaries, XDF calibration definitions, DBC files, or security-access keys are
bundled.

This repository currently implements **two narrow, evidence-backed CFMoto
surfaces** plus ECU-number lookup entries:

1. **Bosch MSE6.0 offline checksum verification & opt-in repair** (`cfmoto_bosch_mse6_offline`, algorithm `bosch_mse6`).
2. **CFMoto 450MT / Ibex 450 passive CAN broadcast decoder** (`cfmoto_450mt_can_research`, decoder key `cfmoto_450mt_can`), plus read-only UDS module-address and DTC-label metadata.

No CFMoto XDF map definitions, map editors, actuator tests, service-reset
commands, ECU memory reads, or flashing workflows are implemented.

---

## 1. Bosch MSE6.0 offline checksum (`bosch_mse6`)

* **Source:** [`NetworkDir/moto-ecu-checksum`](https://github.com/NetworkDir/moto-ecu-checksum/tree/0849357fbdee09779a8b1a910ee3cc29e03325e3) (`bosch_mse6_checksum.py` and `README.md`; README declares MIT, notice in `LICENSES/Moto-ECU-checksum-MIT.txt`).
* **Catalog profile:** `guzzionboard/catalog/ecus/cfmoto_bosch_mse6_offline.json` (1.5 MiB / `0x180000` images, offline only).
* **Algorithm:** Structural scan of `0x140000..0x140400` (`scan_start`/`scan_end` optional in Python for shifted headers) for 16-byte big-endian records `[start][end][checksum][~checksum]` (`end - start >= 0x1000`, `start < end < len(img)`), summing big-endian 16-bit words over `range(start, end, 2)` modulo `2**32`. Because `checksum` and `~checksum` are stored together, their two halfwords add a fixed `0x1FFFE` whenever a record spans itself.
* **Entry points:**
  * **Verify / opt-in repair (local file):** `POST /api/tools/ecu-checksum` (`family: "bosch_mse6"`, repair requires `confirm: "APPLY RESEARCH ECU CHECKSUM"`, `expected_source_sha256`, and `expected_output_sha256`) and `python -m guzzionboard ecu-checksum verify|repair --family bosch_mse6 <image.bin>`.
  * **Inspect-only browser panel:** `#cfmotoChecksum` (`web/cfmoto-checksum.js`), which runs the same heuristic scan locally on files from `0x140410` bytes to 8 MiB and never writes a file.
* **Upstream-confirmed calibrations (all others untested):**
  * **CFMoto 250NK (2024)** — HW `F01R00DG1Z`, SW `X10A04B228` (reference ECU).
  * **CFMoto 450SR (2023)** — HW `F01R00DKAI`, SW `X10G04A120` (repaired modified image MD5-matched a commercial tool and ran on the bike).
  * **CFMoto 450SR (2023, layout check only)** — HW `F01R00DKAI`, SW `X10G04A121` (same record layout verified on a bench read).
* **Important 450SR factory-image caveat:** Upstream explicitly notes that untouched running `X10G04A120` and `X10G04A121` factory reads report `BAD` on the two records whose ranges cover `0x140000..0x14FFFF` (the `0x150000..0x157FFF` record passes). On those calibrations, compare a modified file repaired here against a known tool rather than assuming an untouched factory image must pass all records.

### Other CFMoto ECU families (not verified on CFMoto binaries here)

Secondary commercial tool and definition listings report other ECUs across the
CFMoto lineup; **none of these have a CFMoto binary verified in this repository**
and none are added to `catalog/vehicles.json` as confirmed mappings:

* **Bosch MSE8.0 / E186** (e.g. reported on newer small-displacement models and some CForce variants): `bosch_mse8` exists in `ecu_image_checksums.py`, but upstream only confirmed it on an RKS RZ125S 2024 (`F01RB0D2G0_XD105A1A25`), not on a CFMoto image.
* **Bosch US6.0 / ME17.8.10 / ME17.U.6** (e.g. reported on various larger bikes and ATVs/SSVs such as 800MT / ZForce 1000): no CFMoto checksum verifier or profile here.
* **Delphi MT05 / MT05.2** (e.g. reported on older/larger ATVs): `delphi_mt05_kline_research` in this repo is verified only on Mash Black Seven 125 (`ht007r1504` / `D000101`), not CFMoto.
* **CForce 500 (2020):** `F01RB0D7BS` / `XC0105AED4` appears in `web/ecu-lookup.js` from a commercial listing only (unverified binary).

---

## 2. CFMoto 450MT / Ibex 450 passive CAN broadcast decoder (`cfmoto_450mt_can`)

* **Sources:**
  * [`embeduin/450mt_dbc`](https://github.com/embeduin/450mt_dbc/tree/09a43897960914b507a4c73f7f13677df6acec6c) (`450mt.dbc`, `README.md`, 2026-11-12; no license declared — treated as open per [external research policy](EXTERNAL_MOTORCYCLE_RESEARCH.md), facts reimplemented and cited, `450mt.dbc` not vendored).
  * Companion article: [habr.com/ru/articles/1092146/](https://habr.com/ru/articles/1092146/) (2026-11-12).
* **Module & profile:** `guzzionboard/cfmoto_450mt_can.py`, `guzzionboard/catalog/ecus/cfmoto_450mt_can_research.json`, browser demo mirror in `web/demo-lab.js`.
* **Observed bus:** Single 2026MY CFMoto 450MT (Ibex 450), under-seat 16-pin OBD-II connector, **pin 6 = CAN-H**, **pin 14 = CAN-L**, **500 kbit/s**, 11-bit standard IDs, 8-byte frames. Modules: `ECU`, `ABS`, `CLU` (cluster; optional T-Box absent on the test bike).
* **Entry points:**
  * **Offline capture analysis** (candump, SavvyCAN CSV, CRTD): CAN log analyser (`#canlogDecoder` → *CFMoto 450MT / Ibex 450 CAN*) or `POST /api/tools/canlog` with `decoder: "cfmoto_450mt_can"`. Works in both the local workstation and the hosted browser demo.
  * **Bounded receive-only SocketCAN observation** (Linux, interface bitrate & optional listen-only mode pre-configured in the OS): `#harleyLiveProfile` → *CFMoto 450MT / Ibex 450* or `POST /api/tools/harley-hdlan-listen` with `profile: "cfmoto_450mt_can"` and `confirm: true`. Sends zero CAN frames.

### Decoded 11-bit DLC-8 broadcast frames (`450mt.dbc`, 14 IDs)

| CAN ID | Sender | Cycle | Signals (all exposed as `*_candidate`, plus raw `counter`/`checksum_raw`) |
| --- | --- | ---: | --- |
| `0x110` | ECU | 10 ms | RPM (`×64`), engine temp (`×0.75 - 48` °C), fuel rate (`µL/s`, BE16), side-stand up, clutch lever pressed, neutral selected, counter, checksum |
| `0x111` | ECU | 10 ms | Throttle (`×0.5` %), battery voltage (`×0.1` V), counter, checksum |
| `0x120` | CLU | 20 ms | Current gear (`0..6`), counter, checksum |
| `0x123` | ECU | 20 ms | Driver torque request & applied torque request (`×0.5 - 2500` %, BE16), counter, checksum |
| `0x12B` | ABS | 10 ms | Front & rear wheel speed (`×0.05625` km/h, 12-bit BE), traction-control torque limit (`×0.5 - 2500` %, BE16), counter, checksum |
| `0x12F` | ABS | 20 ms | Front/rear ABS braking, ABS not checked, regular braking, TC disable ack, rear-ABS disable ack, counter, checksum |
| `0x151` | CLU | 50 ms | Total odometer (`×0.1` km, BE24), speedometer `generalSpeed` (km/h, dash-indicated) |
| `0x153` | CLU | 50 ms | Fuel level (%), trip 1 & trip 2 (`×0.1` km, 14-bit BE), high beam on |
| `0x154` | CLU | 50 ms | Distance until service (km, BE16) |
| `0x163` | CLU | 50 ms | Trip 1, trip 2 (min, BE16), and total ride time (min, BE24) |
| `0x251` | CLU | 100 ms | TC disable command & rear-ABS disable command flags (**passive decode only**) |
| `0x2F3` | CLU | 200 ms | Observed, undecoded |
| `0x30E` | CLU | 500 ms | Front/rear TPMS pressure (kPa, 10-bit BE), temperature (`-40` °C), warning flags *(emitted only when optional TPMS is enabled & paired)* |
| `0x402` | CLU | 1000 ms | Observed, undecoded |

*Note:* The companion article's fuse-pull table also notes `0x321` (CLU, 8 bytes,
500 ms, undecoded), which is omitted from `450mt.dbc` and therefore not decoded.
Checksum bytes are reported as raw integers (`checksum_raw`) rather than
verified because the article mentions SAE J1850 CRC-8 in prose without
publishing a complete byte-range/XOR-out rule or raw capture vectors.

### Read-only UDS addressing & DTC reference metadata

From the companion article (read-only metadata in `cfmoto_450mt_can.py`, **not**
a dedicated active diagnostic session — and strictly **no** `0x27`
SecurityAccess seed-key, DLL, or `0x2E` write support):

* **ECU:** `0x7E0` → `0x7E8` (source reports standard OBD-II/UDS access; try the opt-in read-only `generic_obd_can_11bit` or `generic_uds_can_11bit` profile if testing on a bike).
* **ABS:** `0x7E1` → `0x7E9` (source observed UDS `0x19 02 2F` returning `0x7F 19 78` ResponsePending before positive reply `59 02 2F ...`; 29 candidate 3-byte DTC labels stored in `ABS_DTC_DESCRIPTIONS`).
* **CLU (cluster):** `0x714` → `0x794` (source observed UDS `0x19 02 09` → `59 02 09 ...`; 13 candidate 3-byte DTC labels stored in `CLUSTER_DTC_DESCRIPTIONS`).

Use `cfmoto_450mt_can.decode_uds_dtc(dtc_bytes, module=...)` offline to decode a
3-byte ISO 15031-6 DTC + FTB against those tables. The same 42 labels are also
indexed in `guzzionboard/catalog/dtc_manufacturer.json` under the
`CFMOTO-450MT-CLU:` and `CFMOTO-450MT-ABS:` prefixes (reference lookup only).
The generic read-only `UdsSession` (`generic_uds_can_11bit`) now also handles
ISO 14229-1 NRC `0x78` (`ResponsePending`) boundedly without retransmitting and
preserves each DTC's third-byte `ftb` / `full_code` (`format: "uds-dtc-19-02"`).
