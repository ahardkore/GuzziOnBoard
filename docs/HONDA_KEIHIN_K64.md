# Honda Keihin CBR250RR MC51 (`38770-K64-*`, 1 MiB SH7058) — Offline Tool

Offline-only (`flash_ready = false`, `hardware_tested = false`), clean-room
verifier, inspector, bounded calibration editor, and TunerPro 1.60 XDF exporter
for 1 MiB (`0x100000`) big-endian Renesas SH7058 / SH-2A flash readouts of the
Honda CBR250RR (MC51, 2017–2022).

* **CLI:** `python -m guzzionboard honda-keihin-k64 {inspect,verify,build,export-xdf}`
* **HTTP API:** `POST /api/tools/honda-keihin-k64` (`inspect`, `verify`, `preview`, `build`, `export-xdf`)
* **Catalog profile:** `honda_cbr250rr_k64_offline` (protocol `offline-tuning-only`)
* **Modules:** `guzzionboard/honda_keihin_k64.py`, `guzzionboard/honda_keihin_k64_tune.py`
* **Checksum family:** reuses `ecu_image_checksums.{verify_honda_keihin,repair_honda_keihin}`

No proprietary `.bin` dumps or upstream XDF XML files are bundled in this
repository. No K-Line/CAN read or flash path is implemented.

## Supported and refused software IDs

External stock dumps pinned against the MIT mirror
`kaivyy/ApexECUVault@9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b` (upstream lead
`kelvinvalencio/cbr250rr-ecu-binary-definition` declares no license; every
address below was verified directly in SH-2A machine code):

| Part number | SW ID | Offset | Market / Year | Layout | Checksum byte | Bypass byte | Editable entries | Stock SHA-256 |
| --- | --- | --- | --- | --- | --- | --- | ---: | --- |
| `38770-K64-N01` | `K64A208\0` | `0x7FF5C` | TH 2017–2019 (Gen 1) | `half-tail-end-8-aaaa` (`0x80000..` `0xFF`) | `0x7FFF8` (`0x7B`) | `0x4FEEB` | 52 | `16a672a9501b56d7ecc2f63e8116c9bd2ae59ebc2655f9b8fb0bfd60ebead3c4` |
| `38770-K64-N04` | `K64A209\0` | `0x7FF5C` | ID 2017–2019 (Gen 1) | `half-tail-end-8-aaaa` (`0x80000..` `0xFF`) | `0x7FFF8` (`0xC2`) | `0x500E7` | 52 | `09f473cea0d3da748de995869d412b6cf6ff81a1406838483303b3b9b9089be7` |
| `38770-K64-ND1` | `K64J108 ` | `0xFFF5C` | ID 2020–2022 SP QS (Gen 2) | `tail-end-8-aaaa` (full 1 MiB) | `0xFFFF8` (`0x6F`) | `0x6FC0B` | 54 | `8bed3923cc0327fbcff2bc14d6bcb759758b610cdc8375e3d58265151a197073` |
| `38770-K64-R02` | `K64FR04\0` | `0x7FF5C` | HRC (anomalous dump) | **REFUSED** (`0x7FFF9=0x40`, app sum `0xC9`) | — | — | 0 | `b3981d9613e73a3017e34cd4d5d88bf0149e158e052d05d39bf3424b1753f9f3` |

## Checksum and integrity gates (SH-2A verified)

1. **Exact size & vectors:** `1,048,576` bytes (`0x100000`), power-on `PC=0x00001000`,
   `SP=0xFFFF1000`, manual reset `SP=0xFFFF1000`, manual reset `PC=0x00008B88`
   (N01/N04) or `0x00008C74` (ND1).
2. **Envelope & markers:** `MIKRTH` marker (`0x4F710` / `0x4F90C` / `0x61590`),
   12-byte tail header `000000000000010000bd00ff` at `0x7FF50` or `0xFFF50`,
   suffix `ffffffaaaaaaaa` immediately after the compensating byte, and
   all-`0xFF` upper 512 KiB on N01/N04.
3. **Independent bootloader sum (read-only):** the bootloader at `0x0127C..0x013BC`
   (identical across all three images) sums `[0x00000, 0x08000)` and halts with
   `0xC301` if `sum & 0xFF != 0` (no bypass bit). `honda_keihin_k64` verifies this
   range separately and refuses both editing and repair if it is non-zero — even
   if `allow_checksum_repair=true` — because adjusting `0x7FFF8`/`0xFFFF8` would
   only mask the sum over `[0, 0x100000)`.
4. **Application sum & bypass bit:** the application verifier (`0x08D50..0x08EA0`
   on N01/N04; `0x08E3C..0x08F8C` on ND1) sums `[0x08000, 0x100000)` and skips the
   fault only if bit 7 (`0x80`) of the calibration flag byte is set. This tool
   requires bit 7 == 0 and never exposes or edits that byte.
5. **Machine-code cross-references:** at load time every axis, ROM pointer table,
   20-entry TBW descriptor table, 21-byte gear×mode key table, direct table, and
   scalar is checked against its SH-2 `mov.l @(disp*4, PC), rN` instruction literal
   and expected pointer-table slot.

## Verified table groups and units

All axes and maps are unsigned big-endian (`u16be`, or `u8` for `soi_table`).
Values remain in raw firmware counts except RPM axes and rev limiters (`1 RPM/LSB`).

* **Fuel (5):** `fuel_map_cyl1/2` (`35×25`, MAP×RPM), `fuel_tps_cyl1/2` (`35×25`,
  TPS×RPM), and `fuel_aux_tps` (`35×25`, TPS×RPM; all-zero in stock N01, populated
  in N04/ND1).
* **Ignition (10 on N01/N04; 10 on ND1):** 4 banks (`ign_bank{1..4}_cyl{1,2}`,
  `35×25`, TPS×RPM, clamped `0..1024`) plus `ign_alt_cyl{1,2}` direct-pointer maps
  on N01/N04; 5 pointer-table banks (`ign_bank{1..5}_cyl{1,2}`) on ND1. Banks 3–4
  are currently unreachable at the stock `7/7` gear-threshold bytes.
* **Per-gear ignition limits (6):** `ign_gear_limit_g{1..6}` (`35×1`, RPM).
* **Start of injection (1):** `soi_table` (`10×5`, `u8`, indexed by adjacent
  RPM/TPS hysteresis threshold pairs).
* **Throttle-by-wire (20):** 20 `35×29` (TBW×RPM, Q14 raw throttle target) maps
  keyed by the verified 12-byte descriptor table and 21-byte `gear*3+mode` key
  table (`tbw_neutral` key 0, `tbw_fallback` key 99, `tbw_g{1..6}_m{0..2}` where
  `m0` = Comfort, `m1` = Sport, `m2` = Sport+).
* **Rev limiters (8):** `rev_limit_1a/1b/1c` (3 separate scalars, stock 14000 RPM),
  `rev_limit_2/3/4/5` `(resume, cut)` hysteresis pairs (stock 13900/14000,
  13800/14000, 13800/14000, 14000/14200 RPM), and `rev_limit_5_aux` (stock 14000 RPM).
* **Speed limiters (2 on N01/N04; 4 on ND1):** `speed_limit_hyst` (stock
  `16320/16420`) and `speed_limit_ceiling` (stock `16930`) on N01/N04; two active
  sets `speed_limit_{1,2}_hyst` and `speed_limit_{1,2}_ceiling` on ND1 (dispatched
  by the 3-way selector at `0x466F0`; third branch writes `0xFFFF`/`0xFFFE`).

## Discrepancies fixed vs. public XDFs & explicit exclusions

* **TBW labels:** public N04 XDF labels shift `TBW01..05` gear/neutral assignments;
  this module derives names straight from the 21-byte key table and descriptor keys.
* **Dead 4-cylinder template slots:** `Fuel2`/`Fuel4` and `IgnX[2]/[3]` are never
  indexed (`mov #2, r13` cylinder count loop) and are excluded.
* **`ND1` `0x6F9F4` (`11900/12000`):** labeled `RL6` in the public ND1 XDF, but it
  has no `mov.l` rev-limiter xref — it is the top RPM hysteresis band immediately
  preceding `soi_table` (`0x6FA08`). Excluded.
* **`ND1` `rev_limit_5` (`0x54704/0x54706`):** recovered from SH-2 code (`0x10A72`
  / `0x10A74`); the public ND1 XDF listed only `rev_limit_5_aux` (`0x5471A`).
* **`0x5AC2C` (`Balance IAP v TPS`):** points to a 25-element linear axis feeding
  all-zero `38×25` tables; excluded.
* **Checksum width:** the compensating checksum at `0x7FFF8`/`0xFFFF8` is a single
  8-bit byte followed by `FF FF FF AA AA AA AA`, not a 16-bit word.
* **Safety/compliance exclusions:** all 6 public `XDFFLAG` switches (immobilizer,
  O2 sensor, O2 heater, AIS solenoid, front speed-sensor fault disable, decel fuel
  cut) and the checksum-bypass flag byte are permanently excluded.

## Bounded edits & confirmation

Supported edit objects (`--edits` JSON list or `body.edits`):

* `{"kind": "cell", "map": "...", "row": r, "col": c, "raw": v}`
* `{"kind": "scale", "map": "...", "pct": p}` (`fuel`, `fuel_aux`, `tbw`; `±25%`)
* `{"kind": "offset", "map": "...", "delta_raw": d}` (`ign`/`ign_gear_limit` `±96` clamped `0..1024`; `soi` `±6` clamped `0..255`)
* `{"kind": "rev_limit", "map": "...", "resume_rpm": r, "cut_rpm": c}` (`6000..16000`, `±1500` step, `cut - resume >= 50`)
* `{"kind": "speed_limit", "map": "...", "resume_raw": r, "cut_raw": c}` (`1000..65535`, `±8192` step, `cut - resume >= 10`)
* `{"kind": "scalar", "map": "...", "raw": v}` (single-value rev/speed scalars)

HTTP `build` requires `confirm: "BUILD RESEARCH HONDA KEIHIN K64 BIN"`,
`expected_source_sha256`, and `expected_output_sha256`, and writes an exclusive
`0600` `.bin` + JSON manifest under `data_root()/research/honda-keihin-k64/`.
