# Honda Keihin CBR1000RR Fireblade SC77 (`38770-MKF*`, 1 MiB SH7058) — Offline Tool

Offline-only (`flash_ready = false`, `hardware_tested = false`), clean-room
verifier, inspector, bounded calibration editor, and TunerPro 1.60 XDF exporter
for 1 MiB (`0x100000`) big-endian Renesas SH7058 / SH-2 flash readouts of the
Honda CBR1000RR Fireblade (SC77, 2017–2019).

* **CLI:** `python -m guzzionboard honda-keihin-mkf {inspect,verify,build,export-xdf}`
* **HTTP API:** `POST /api/tools/honda-keihin-mkf` (`inspect`, `verify`, `preview`, `build`, `export-xdf`)
* **Catalog profile:** `honda_cbr1000rr_mkf_offline` (protocol `offline-tuning-only`)
* **Modules:** `guzzionboard/honda_keihin_mkf.py`, `guzzionboard/honda_keihin_mkf_tune.py`
* **Checksum family:** reuses `ecu_image_checksums.{verify_honda_keihin,repair_honda_keihin}` (`tail-end-8-aaaa` `@0xFFFF8`)

No proprietary `.bin` dumps or public XDF files are bundled or used (the ~16.7 KiB
`HONDA_38770-MKF*.xdf` files in public mirrors are generic `0x84` templates).
Every address, axis, pointer table, and scalar was verified directly from SH-2
`mov.l` disassembly. No K-Line/CAN read or flash path is implemented.

## Supported calibrations (keyed by `(sw_id, ecm_id)`)

External stock dumps pinned against the MIT mirror
`kaivyy/ApexECUVault@9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b`
(`01_MOTORCYCLES/HONDA/CBR_SPORT/CBR1000RR_FIREBLADE/38770-MKF-*.bin`):

| Part number | SW ID (`@0xFFF5C`) | ECMID (`bypass + 0x0E`) | Market / Year | `MIKRTH` | Bypass byte | `0xFFFF8` | Entries | Stock SHA-256 |
| --- | --- | --- | --- | --- | --- | --- | ---: | --- |
| `38770-MKF-D43` | `MKFA20A\0` | `0102490101` (`@0x7C745`) | EU (ED) 2017–2019 | `0x70EC0` | `0x7C737` (`0x7D`) | `0x62` | 143 | `abf8ae5762561da47370b4c33f85f0aa9b9c2d986f9afff7c603e8774b87a72c` |
| `38770-MKF-L13` | `MKFA20A\0` | `0102480501` (`@0x7C745`)* | US (AC) 2017–2019 | `0x70EC0` | `0x7C737` (`0x7D`) | `0x7E` | 143 | `f9b0708f2580f202b9fe91fb79ea751c478b5cacb092a8e2cc20df126d6c168c` |
| `38770-MKFA-D72` | `MKFA209\0` | `0102850111` (`@0x7C749`)† | EU (ED) 2017–2018 | `0x70EC4` | `0x7C73B` (`0x7D`) | `0xE9` | 143 | `6a30cf53047eb20c5f31579a7724086dcc546614fdae595173a9630c4186a865` |
| `38770-MKF-TK2` | `MKFG104 ` | `0103380D01` (`@0x83AB9`) | TH 2019 | `0x754D8` | `0x83AAB` (`0x7D`) | `0x15` | 149 | `4545811c348e63b95f6c85f112a7d467f9d0ef71e071ba05195475289334c0e5` |

* \* **`38770-MKF-L13` ECMID conflict:** matches `HONDA_SOURCE_CONFLICTS` in
  `guzzionboard/protocol/honda_cbr600rr.py` — the corpus-named `38770-MKF-L13.bin`
  carries ECMID `0102480501` (listed as `38770-MKF-L02` in external ID tables)
  rather than `0102490501`. Its code and pointer tables `[0x00000, 0x5BD28)` are
  byte-identical to `38770-MKF-D43`. Unverified ECMIDs (including `0102490501`
  and other `MKFG104` siblings) are refused cleanly until a dump is checked.
* † **`38770-MKFA-D72`:** SHA-256 matches `guzzionboard/catalog/honda_keihin_corpus.json`
  verbatim (mirrored as `38770-MKF-D72.bin` in ApexECUVault). Data offsets are a
  uniform `+4` vs `MKFA20A`.
* **`38770-MKF-TK2`:** restricted-rev/torque build (`12,900/13,000 RPM` main rev
  limiters, `rpm_38` ending at `13,500`, `tbw_rpm_18` ending at `11,000`, and a
  7-entry per-gear ignition-ceiling fallback pointer table at `0x5C5E8`).

## Checksum and integrity gates (SH-2 verified)

1. **Exact size & vectors:** `1,048,576` bytes (`0x100000`), vectors
   `[0x00001000, 0xFFFF1000, 0x00008C34, 0xFFFF1000]` (identical on all 4 builds).
2. **Envelope & identity:** `MIKRTH` marker, 12-byte tail header
   `000000000000010000bd00ff` at `0xFFF50`, 8-byte SW ID at `0xFFF5C` (verified
   via `mov.l` xref), 7-byte suffix `ffffffaaaaaaaa` at `0xFFFF9`, and 5-byte
   ECMID at `bypass + 0x0E` followed by `0020202020`.
3. **Independent bootloader sum (read-only):** the bootloader loop at
   `0x0127C..0x013B8` (byte-identical across all 4 images) sums `[0x00000, 0x08000)`
   mod 256 and executes `mov #0, r0; tst #0xff, r0` (no bypass bit) before
   calling `0x13F4(0xC301)` and spinning if non-zero. Repair and editing are
   refused if `boot_sum != 0`, even with `allow_checksum_repair=true`.
4. **Application sum & bypass bit:** `0x08E14..0x08F64` sums `[0x08000, 0x100000)`
   mod 256 and skips fault `0xC300` only if bit 7 (`0x80`) of the calibration
   flag byte (referenced at `0x08F38`, literal `0x08F54`) is set. This tool
   requires bit 7 == 0 and never exposes or edits that byte.
5. **Machine-code cross-references & non-overlap:** every axis (all 9 strictly
   monotonic, including the 25-byte **`u8`** `map_25` axis), ROM pointer table
   (all 30 contiguous slots of each Power-mode table), direct map/scalar,
   `P/EB` bounds byte (`[1, 5]` / `[1, 3]`), and ignition-bank threshold byte is
   verified against its SH-2 `mov.l @(disp*4, PC), rN` instruction literal at
   load time.

## Verified table groups and units

All map cells are unsigned big-endian `u16be` in raw firmware counts except RPM
axes and rev limiters (`1 RPM/LSB`). The `map_25` axis is 25 unsigned bytes
(`u8`, `mmedelementsizebits="8"` in exported XDF).

* **Primary fuel (8):** `fuel_map_cyl{1..4}` (`38×25`, `map_25` × `rpm_38`) and
  `fuel_tps_cyl{1..4}` (`38×25`, `tps_25` × `rpm_38`).
* **Main ignition & fallbacks (15):** `ign_bank{1..3}_cyl{1..4}` (`12 × 38×25`),
  `ign_alt_1`, `ign_alt_2` (`2 × 38×25`), and `ign_fallback_1d` (`38×1`), all
  clamped `0..1023` (verified at `0x14E46`). Read-only gear-threshold bytes are
  reported in `inspect`: `[255,255,2,0]` on `D43`/`L13` (banks 1–2 active),
  `[63,4,2,0]` on `D72` (all 3 banks active), and `[63,255,255,0]` on `TK2`
  (bank 1 active).
* **Per-gear 1D ignition limits (7):** `ign_gear_limit_{n,g1..g6}` (`38×1`,
  `rpm_38`, clamped `0..1023`).
* **Per-gear 3D ignition advance ceilings (8 on D43/L13/D72; 14 on TK2):**
  `ign_ceil_{n,g1..g6}` (`38×25`, `ic_tps_25` × `ic_rpm_38`, min-clamped against
  active ignition, clamped `0..1023`), plus `ign_ceil_fallback` (single map on
  `D43`/`L13`/`D72`) or `ign_ceil_fallback_{n,g1..g6}` (7-entry pointer table on
  `TK2`).
* **TBW rider torque demand (92):** `tbw_torque_p{1..5}_eb{1..3}_g{1..6}`
  (`90 × 18×29`, `tbw_aps_29` × `tbw_rpm_18`), `tbw_torque_neutral`, and
  `tbw_torque_fallback` (raw `u16be`, ~`raw / 128` Nm scale; capped at `16384`).
* **Per-gear torque-demand ceilings (7):** `torque_limit_{n,g1..g6}` (`38×25`,
  `tl_x_25` × `tl_rpm_38`, directly min-clamped against rider torque demand).
* **Rev limiters (6):** `rev_limit_1a/1b/1c` (3 `cmp/hi` guard scalars, stock
  `13800 RPM`), `rev_limit_fuel` and `rev_limit_cyl` `(resume, cut)` hysteresis
  pairs (stock `13700/13800 RPM` on `D43`/`L13`/`D72`, `12900/13000 RPM` on
  `TK2`), and `rev_limit_ign_offset` (added to `rev_limit_fuel` for crank-RPM
  ignition cut, stock `+500 RPM`).

## Explicit exclusions

* Unreachable `eb4..eb5` TBW slots (indices `18..29` of each 30-entry Power-mode
  pointer table; `EB` selector is bounded `[1, 3]` at `0x7DE75/0x7DE74` on
  `D43`/`L13`, `+4` on `D72`, `0x8548A/0x85489` on `TK2`).
* Checksum-bypass flag byte, ECMID bytes, bootloader flash, ignition-bank gear
  threshold bytes (read-only), and `P/EB` bounds bytes.
* Emissions (PAIR/O2), immobilizer, or sensor-defeat switches, plus unverified
  top-speed limiter and cooling-fan thresholds.

## Bounded edits & confirmation

Supported edit objects (`--edits` JSON list or `body.edits`):

* `{"kind": "cell", "map": "...", "row": r, "col": c, "raw": v}`
* `{"kind": "scale", "map": "...", "pct": p}` (`fuel`, `tbw_torque`, `torque_limit`; `±25%`)
* `{"kind": "offset", "map": "...", "delta_raw": d}` (`ign`, `ign_gear_limit`, `ign_ceil`; `±96`, clamped `0..1023`)
* `{"kind": "rev_limit", "map": "...", "resume_rpm": r, "cut_rpm": c}` (`6000..15500`, `±1500` step, `cut - resume >= 50`)
* `{"kind": "scalar", "map": "...", "raw": v}` (`rev_limit_1a/1b/1c` `6000..15500` `±1500`; `rev_limit_ign_offset` `0..1500` `±500`)

HTTP `build` requires `confirm: "BUILD RESEARCH HONDA KEIHIN MKF BIN"`,
`expected_source_sha256`, and `expected_output_sha256`, and writes an exclusive
`0600` `.bin` + JSON manifest under `data_root()/research/honda-keihin-mkf/`.
