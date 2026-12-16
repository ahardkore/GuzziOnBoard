# Honda Keihin VFR1200F SC63 (`MGE`, 1 MiB SH7058) — Offline Editor

> **Offline only (`hardware_tested=false`, `flash_ready=false`).** No firmware
> images are bundled in this repository. Never opens a K-Line, CAN, or serial
> transport, never implements ECU read/erase/write or seed/key, and never edits
> the bootloader `[0x00000, 0x08000)`, upper erased half `[0x80000, 0x100000)`,
> ECMID, checksum-bypass bit, ECGV exhaust-valve, or emissions/immobilizer
> flags. See [physical write policy](PHYSICAL_WRITE_POLICY.md) and
> [Honda VFR1200F research audit](HONDA_VFR_RESEARCH.md).

## Supported calibrations

All three 1 MiB half-populated (`half-tail-end-8-aaaa`) VFR1200F SC63 stock
dumps from
[AlexKovalevich/HondaECU@db0a6cb8](https://github.com/AlexKovalevich/HondaECU/tree/db0a6cb8e516aac2406a231380c93e258c722b7c)
(GPL-3.0; SHA-256 pinned in `guzzionboard/catalog/honda_keihin_corpus.json`) are
supported via `honda-keihin-mge` / `POST /api/tools/honda-keihin-mge` (51
SH-2-verified entries / 36,798 editable bytes each):

| Part number | SW ID (`0x7FF5C`) | ECMID (`bypass+4`) | Region / Years | Checksum (`0x7FFF8`) | Stock rev limit (RPM) | Stock speed limit (`raw / 128`) | Stock SHA-256 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `38770-MGE-701` | `MGEA30J\0` | `0100AA0601` `@0x36B7F` | JP 2010–2011 | `0x95` | `9400/9500` (guards `9500`) | `23424` (`183.0 km/h`), hyst `22784/22912` (`178.0/179.0`) | `71703c16a73b3297edaee02ebc8c7440736d059c72d85246f87ea9caf1ec7dd1` |
| `38770-MGE-773` | `MGEA30H\0` | `0100AA0501` `@0x36B57` | NA/EU 2010–2011 | `0xFF` | `10600/10700` (guards `10700`) | `32384` (`253.0 km/h`), hyst `31680/31744` (`247.5/248.0`) | `a584b2eb07a59adfafe2de1e132bb8aeae2cf52a48c938f92fcb4d8547eeccf9` |
| `38770-MGE-D41` | `MGHF503\0` | `4801011901` `@0x3A563` | DE/EU 2013–2016 | `0xAF` | `10600/10700` (guards `10700`) | `32384` (`253.0 km/h`), hyst `31680/31744` (`247.5/248.0`) | `f01c2e102094a6ffe3b79e6660aeac89eb2ff8ebd3219f911173e22fe7f6de80` |

Both published modified `38770-MGE-773` dumps in the same GPL-3.0 corpus also
pass `verify_image` (`matches_reference_sha256=false`, `ok=true`):
`674c19906f9da5a63385f82507788b5f1505a8b15cb7d2fde2ce74c67e254e46` (`@0x7FFF8 = 0x06`)
and
`a4c26bf0b5cbe07d4df968eb78e7166ff4d220122b40f89ef390249ccf71c529` (`@0x7FFF8 = 0xB0`).

Combined with [K64](HONDA_KEIHIN_K64.md) and [MKF](HONDA_KEIHIN_MKF.md), all
clean 1 MiB SH7058 Honda Keihin binaries in `honda_keihin_corpus.json` have
SH-2-verified offline editors.

## Envelope and SH-2 checksum contract

* **Half-populated 1 MiB flash:** Active bytes sit in `[0x00000, 0x80000)`; the
  upper 512 KiB `[0x80000, 0x100000)` must be all `0xFF`.
* **Tail & markers:** `0x7FF50` carries `00000000000001BD00FFFFFF`, `0x7FF5C`
  carries the 8-byte NUL-padded SW ID, `0x7FFF8` holds the single compensating
  byte, and `0x7FFF9` carries `FFFFFFAAAAAAAA`. `MIKRTH` sits at `0x36AC4`
  (`701`), `0x36A9C` (`773`), or `0x3A4A8` (`D41`).
* **Independent bootloader sum (read-only):** `sum(bytes[0x00000:0x08000]) & 0xFF == 0`
  (`0x11F4` with pad `0x412C=0xDD` and halt `0x136C` on `701`/`773`; `0x127C`
  with pad `0x5244=0x07` and halt `0x13F4` on `D41`). Both use hardcoded
  `mov #0, r0` (no bypass bit) and halt with `0xC301`. Any non-zero boot sum
  refuses both inspection-edit and checksum repair.
* **Application sum:** `sum(bytes[0x08000:0x100000]) & 0xFF == 0` (`0x8C9C` on
  `701`/`773`, `0x8D6C` on `D41`), faulting to `0xC300` unless bit 7 (`0x80`) of
  `bypass_offset` (`0x36B7B` / `0x36B53` / `0x3A55F`; stock `0x1D` / `0x3D` /
  `0x1D`) is set. Images with bit 7 set are refused.
* **Structural verification:** Before editing or exporting XDF, `verify_image`
  checks the 4 reset vectors (`0x1000`, `0xFFFF1000`, `0x8AE0`/`0x8BB0`,
  `0xFFFF1000`), `0x46A5` header magic at `bypass+2`, 5-byte ECMID + 5-byte
  suffix, boot/app loop bounds and fault literals, 26 SH-2 `mov.l @(disp,PC),Rn`
  xrefs, 4 ROM pointer tables (`ign_b1`, `ign_b2`, `ign_b3`, `ign_ceil`), the
  3 read-only ignition bank-selector thresholds (`[1, 3, 2]` on `701`/`773`;
  `[255, 3, 2]` on `D41`), 5 strictly increasing axes (including `u8` `map_25`
  plus its zero pad byte at `+25`), all 8 strictly descending positive RPM
  columns and trailing `u16be 0x0000` sentinels of `etv_rpm_limit_*`, and the
  `honda_keihin` verifier's `half-tail-end-8-aaaa` layout.

## Findings vs. the bundled community XDFs

The repository preserves the three GPL-3.0 community XDFs unchanged in
`guzzionboard/xdfs/honda/HONDA_VFR1200F_MGE_{701,773,D41}.xdf` for provenance.
Direct SH-2 disassembly uncovered five discrepancies that `honda-keihin-mge`
corrects in its clean-room editor and exported XDF:

1. **`MGE-701` `deftitle` mismatch (resolved):** `HONDA_VFR1200F_MGE_701.xdf`
   carries a stale copy-pasted `<deftitle>` (`38770-MGE-773`), but its table
   addresses (`0x2DA30` fuel, `0x32168` rev limit, `0x36B7F` ECMID, `0x37384`
   TBW, `0x39490` speed) **do** belong to `38770-MGE-701` (`MGEA30J`).
2. **Swapped MAP / TPS X-axes (and `u8` MAP width):** In the `773` lookup code,
   `0x2DA20` (`fuel_map_cyl1..4`) reads `0x2D9BA` (25 `u8` MAP via `0x1FDE8`),
   while `0x2F7D0` (`fuel_tps_cyl1..4`) and all 13 ignition maps read `0x2D988`
   (25 `u16be` TPS via `0x1FCEC`). The community XDFs point those axes the other
   way around.
3. **Ignition bank labels & missing fallback:** At `0x105CC` (`773`), thresholds
   `[1, 3, 2]` (`[255, 3, 2]` on `D41`) route `gear < 2` to bank 1, `gear == 2`
   to bank 2, and `gear >= 3` (or temp byte `> 1` on `701`/`773`) to bank 3 —
   not `G1-2` / `G3-4` / `G5-6`. The 1D fault/fallback curve (`ign_fallback`,
   `38x1 u8`) is also exposed here.
4. **Transposed `Unknown type #1` (`ign_ceil`):** Defined as a single `38x7`
   table in the community XDFs; firmware `0x114FC` indexes a 7-pointer table of
   separate `38x1 u8` per-gear ignition-advance ceiling curves (`min(ign, curve)`
   at `0x115CE`), keyed by `gear 0..6`.
5. **TBW slot roles & omitted limiter companions:** In `0x2A5F0` (`773`), the
   first TBW table (`tbw_base + 0`) is the fault/fallback map (`gear == 99`,
   `> 6`, or fault flag) and slot 7 (`tbw_base + 7*0x414`) is neutral/clutch-in
   (G1–G6 occupy slots 1–6). The community XDFs also omit the companion rev
   limiter guards (`rev_limit_guard_1`/`2`), secondary ignition-cut offset
   (`rev_limit_ign_offset`, stock `+2000` RPM), and speed-limiter enable/disable
   hysteresis pair (`speed_limit_enable`).

## Calibration map layout (51 entries)

| Group | Count | Shape / Type | X / Y axes | Allowed edit kinds & bounds |
| --- | ---: | --- | --- | --- |
| `fuel_map_cyl1..4` | 4 | `38x25 u16be` | `map_25` (`u8`) / `rpm_38` | `cell` / `scale` (`±15%`, min `±20`), `0..65535` |
| `fuel_tps_cyl1..4` | 4 | `38x25 u16be` | `tps_25` / `rpm_38` | `cell` / `scale` (`±15%`, min `±20`), `0..65535` |
| `ign_bank{1..3}_cyl{1..4}`, `ign_neutral` | 13 | `38x25 u8` | `tps_25` / `rpm_38` | `cell` / `offset` (`±12` raw), `0..255` |
| `ign_fallback` | 1 | `38x1 u8` | `—` / `rpm_38` | `cell` / `offset` (`±12` raw), `0..255` |
| `ign_ceil_{neutral,g1..g6}` | 7 | `38x1 u8` | `—` / `rpm_38` | `cell` / `offset` (`±12` raw), `0..255` |
| `tbw_{g1..g6,neutral,fallback}` | 8 | `18x29 u16be` | `tbw_aps_29` / `tbw_rpm_18` | `cell` / `scale` (`±15%`, min `±20`), `0..16384` |
| `etv_rpm_limit_{neutral,g1..g6,fallback}` | 8 | `18x2 u16be` | indexed (`rpm`, `limit_raw`) | `cell` (col 0: `1..14000`, `±2000`, strictly descending; col 1: `0..16384`, `±15%`) |
| `rev_limit_fuel` | 1 | `1x2 u16be` | indexed (`resume`, `cut`) | `rev_limit` (`6000..12500`, `±1500`, hyst `>= 50`) |
| `rev_limit_guard_{1,2}` | 2 | `1x1 u16be` | scalar | `scalar` (`6000..12500`, `±1500`) |
| `rev_limit_ign_offset` | 1 | `1x1 u16be` | scalar | `scalar` (`100..4000`, `±1000`) |
| `speed_limit_target` | 1 | `1x1 u16be` | scalar | `scalar` (`12800..40960`, `±10240`; `raw / 128 = km/h`) |
| `speed_limit_enable` | 1 | `1x2 u16be` | indexed (`disable_raw`, `enable_raw`) | `speed_limit` (`12800..40960`, `±10240`, hyst `>= 64`) |

Each `etv_rpm_limit_*` table is terminated at byte offset `+72` by a `u16be`
`0x0000` sentinel read by the SH-2 lookup loop (`0x1FEFE` on `773`); the
sentinel sits outside the 72-byte editable slice and is verified unchanged.

## Exclusions

* Bootloader `[0x00000, 0x08000)`, upper erased half `[0x80000, 0x100000)`,
  tail header, SW ID, ECMID, checksum-bypass byte, and ignition bank thresholds.
* Unverified `Unknown #2` (`4 x 20x8 u16be`, `0x36572` on `701` / `0x3654A` on `773` / `0x39F56` on `D41`, single reader at `0x14A92` on `773`), whose output
  role is not yet proven.
* Exhaust control valve (`ECGV`) hysteresis tables (`0x36B34` on `773`).
* Any emissions (PAIR/O2), immobilizer, or binary/opcode patches.

## CLI and local HTTP API

```sh
python -m guzzionboard honda-keihin-mge verify /abs/path/38770-MGE-773.bin
python -m guzzionboard honda-keihin-mge inspect /abs/path/38770-MGE-773.bin --text
python -m guzzionboard honda-keihin-mge build /abs/path/38770-MGE-773.bin \
  --edits '[{"kind":"speed_limit","map":"speed_limit_enable","disable_raw":31680,"enable_raw":31808}]' \
  --out /abs/path/out.bin --manifest /abs/path/out.json
python -m guzzionboard honda-keihin-mge export-xdf /abs/path/38770-MGE-773.bin --out /abs/path/mge773.xdf
```

Local HTTP endpoint: `POST /api/tools/honda-keihin-mge` with `action` in
`inspect`, `verify`, `preview`, `build`, `export-xdf`. The `build` action
requires `confirm="BUILD RESEARCH HONDA KEIHIN MGE BIN"`,
`expected_source_sha256`, and `expected_output_sha256`, writing an exclusive
`0600` `.bin` copy and JSON manifest under `data_root()/research/honda-keihin-mge/`.
