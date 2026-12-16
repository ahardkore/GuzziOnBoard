# Honda Keihin CBR1000RR Fireblade SC57 (`38770-MEL-*`, 256 KiB M32R)

> **Offline research tool only** (`flash_ready = false`, `hardware_tested = false`).
> No K-Line, CAN, or serial transport is implemented, and no proprietary firmware
> binaries (`.bin`) or community `.xdf` files are copied or bundled into this path.
> Always keep a verified backup of the original ECU readout before writing any file
> with external hardware.

## Overview

`honda-keihin-sc57` provides clean-room, M32R-disassembly-verified verification,
read-only inspection, bounded calibration editing, single-byte checksum repair
(delegated to `honda_keihin`), and TunerPro 1.60 `.xdf` export for **9 verified
256 KiB big-endian Renesas M32R stock calibrations** of the Honda CBR1000RR
Fireblade SC57 (2004–2007), completing GuzziOnBoard's CBR1000RR offline trilogy
alongside [SC59 (`MFL`/`MGP`)](HONDA_KEIHIN_SC59.md) and
[SC77 (`MKF`)](HONDA_KEIHIN_MKF.md).

It is implemented in:

- `guzzionboard/honda_keihin_sc57.py` — core verifier, inspector, bounded editor, and XDF exporter
- `guzzionboard/honda_keihin_sc57_tune.py` — symlink-safe reader and atomic `0600` output wrappers
- `guzzionboard/catalog/ecus/honda_cbr1000rr_sc57_offline.json` — catalog profile (coexists with untouched legacy `honda_cbr1000rr_mel`)
- CLI: `python -m guzzionboard honda-keihin-sc57 {inspect,verify,build,export-xdf}`
- Local HTTP API: `POST /api/tools/honda-keihin-sc57` (returns `501 demo_local_only` in the hosted demo)

## Verified calibrations (9 stock IDs)

External reference sources (no binaries bundled):

- **HondaECU** (`AlexKovalevich/HondaECU@db0a6cb8`, GPL-3.0) — 3 clean 2006–2007 bins (`A22`, `D21`, `F21`) plus 1 corrupted `A21` (refused).
- **ApexECUVault** (`kaivyy/ApexECUVault@9fb8f2f5`, MIT) — 5 clean 2004–2005 bins plus all 4 clean 2006–2007 bins (byte-identical to HondaECU on `A22`/`D21`/`F21`) plus the same corrupted `A21` (refused).

| Part number | Layout | SW ID (`@0x3FFDE`) | ECMID | Years | Market / note | Ign thr `MS0` / `MS1` | Source | Reference SHA-256 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `38770-MEL-613` | `mel_0405` | `MELA50P` | `01000F0202` | 2004–2005 | Market 02 (E/UK); `MS1 == 643 MS0` | `4` / `4` | ApexECUVault (MIT) | `67305fa9ea9c671acea73a0c48ee0d4484d71147df2ac2fbc34df29b8d0b2579` |
| `38770-MEL-643` | `mel_0405` | `MELA50P` | `01000F0102` | 2004–2005 | Market 01 (EU/ED); `MS1 == MS0` | `4` / `4` | ApexECUVault (MIT) | `e7e97cb4b7104a9f868d597d57c560e77ae53e61f51eb44fe4c079aacb8f5f20` |
| `38770-MEL-672` | `mel_0405` | `MELA50P` | `01000F0401` | 2004–2005 | Market 04 (US/A, 12,350 RPM); `MS1 == MS0` | `4` / `4` | ApexECUVault (MIT) | `053ddfec6564c3a91892eff8a2428d76abf11cefdb764eecb70a120b4717c28d` |
| `38770-MEL-772` | `mel_0405` | `MELA50P` | `01000F0501` | 2004–2005 | Market 05 (CA/L, 12,350 RPM); `MS1 == 672 MS0` | `4` / `4` | ApexECUVault (MIT) | `ec9ccfb1971c0f3bc374d1179d2585288a06c292c9c0bc3c9fb9cf22fb4d7478` |
| `38770-MEL-D01` | `mel_0405` | `MELF101` | `01001A0101` | 2004–2005 | Market 01 (EU/ED); `MS1 == MS0` | `4` / `4` | ApexECUVault (MIT) | `98a8b5911edd4126335d9c5e3b7d54b1a724987d4bb478e6edda0d886cf07bc0` |
| `38770-MEL-A22` | `mel_0607` | `MELG305` | `01002B0402` | 2006–2007 | Market 04 (US/A); `MS1 == MS0` | `(2,4)` / `(2,4)` | HondaECU (GPL-3.0) | `d1edd38e143fccb6b48076c1b4570774b44cd2d732eefaf0e2a3de0675cb0b7b` |
| `38770-MEL-D21` | `mel_0607` | `MELG305` | `01002B0101` | 2006–2007 | Market 01 (EU/ED); `MS1 == MS0` | `(3,5)` / `(3,5)` | HondaECU (GPL-3.0) | `78d71007c90e66e38293afba3cae4ce07464d5b3e7baea152bb881a9e5cd3611` |
| `38770-MEL-F21` | `mel_0607` | `MELG305` | `01002B0301` | 2006–2007 | Market 03 (FR, 12,150 RPM `MS0`, top-speed `0xFFFF`); `MS1 == D21 MS0` | `(3,5)` / `(3,5)` | HondaECU (GPL-3.0) | `304d2bd9631c4da27af028b49bcc51a648a9b44a5a53cce850a6d101114e8c1f` |
| `38770-MEL-L22` | `mel_0607` | `MELG305` | `01002B0502` | 2006–2007 | Market 05 (CA/L); `MS1 == A22 MS0` | `(2,5)` / `(2,4)` | ApexECUVault (MIT) | `060310a2243a27886ca921795969591f99ebd6edb17308a0a7f7644cae8bbafa` |

All 5 `mel_0405` bins are byte-identical across `[0x00000, 0x23137)`. All 4 clean `mel_0607` bins are byte-identical across `[0x00000, 0x22F00)`.

### Refused dump: corrupted `38770-MEL-A21.bin` (`01002B0401`)

The sole published external `38770-MEL-A21.bin` dump (SHA-256
`e2e19d2538703c2a5a4686eccfa40375c2a17219f8a99baf8be8e39557a494f5`, byte-identical
in both `HondaECU` and `ApexECUVault`) differs from `38770-MEL-A22.bin` in 17 bytes
total: 9 genuine `A21 -> A22` calibration updates plus **8 spurious `+0x80` (bit-7)
corruptions** in executable code and constant tables:

- **Bootloader `[0x00000, 0x04000)` (2 bytes, `+0x100` mod 256 = `0`):**
  - `0x03451`: `0x81` vs clean `0x01` (`addi r2, #-127` instead of `addi r2, #1`)
  - `0x03455`: `0xC2` vs clean `0x42` (`and3` instead of `cmpi r2, #256`)
- **Application `[0x04000, 0x22F00)` (6 bytes, `+0x300` mod 256 = `0`):**
  - `0x082FC` / `0x082FE`: `0xD04280AB` (invalid opcode `0xD`) vs clean `0x504200AB` (`sll r0, #2 -> add r0, r11`)
  - `0x172A8`: `0xFC` vs clean `0x7C` (`bc.l -0x3ECD58` instead of `bc 0x17264`)
  - `0x1BF00`: `0xFE` vs clean `0x7E` (`bl.l -0x1068100` instead of `bl 0x1BDF4`)
  - `0x22720` / `0x22722`: `0x86008C12` vs clean `0x06000C12` (between `0x05170B11` and `0x07010D13`)

Because both counts are even, **both the bootloader and application modulo-256
checksums pass by coincidence** despite broken instructions. **Do not flash
`e2e19d25...` to an ECU.** `honda-keihin-sc57` refuses ECMID `01002B0401` and
additionally checks all 6 clean 32-bit words on every `mel_0607` image. (The
legacy `guzzionboard/honda_keihin_offline.py` hash table is left untouched so
existing pinned tests do not break.)

## Envelope, checksums, and `MS0`/`MS1` switching

- **Common envelope:** 256 KiB (`0x40000`) big-endian Renesas M32R flash; reset
  word `0xFF000044` (`bra.l 0x110`) at `0x00000`; `pre_sw` at `0x3FFDC` equal to
  `ecm_id[3:5]`; 8-byte space-padded SW ID at `0x3FFDE`; `0xFF` padding from
  `0x3FFE6` up to the checksum byte; `0x3FF44` bit 7 (`0x80`) checksum bypass flag
  (must be `0`; never exposed).
- **`mel_0405` (`tail-end-4-ff`, checksum `@0x3FFFC`, suffix `FFFFFF`):**
  - Startup `@0x01654` sums the entire image as `8 × 0x8000 = [0, 0x40000)` with
    **no** separate bootloader-only checksum (fault `0xC300` to `0x807F96`, bypass
    `0x3FF44 & 0x80`). Runtime scrubber `@0x016D0` sweeps `[0, 0x40000)` in `0x200`
    steps (fault `0xC400`).
  - All 5 stock bins share an identical `[0, 0x4000)` summing to `0xD4` mod 256
    (`app` sums to `0x2C`). `honda-keihin-sc57` keeps `[0, 0x4000)` strictly
    read-only and refuses repair if `sum([0, 0x4000)) & 0xFF != 0xD4`.
- **`mel_0607` (`tail-end-8-aaaa`, checksum `@0x3FFF8`, suffix `FFFFFFAAAAAAAA`):**
  - Bootloader `[0, 0x4000)` is summed independently `@0x016C0` (`sum & 0xFF == 0`,
    unconditional halt `0xC300`, no bypass). Application `[0x4000, 0x40000)` is
    summed `@0x01704` (`10 × 0x6000`) and swept by the scrubber `@0x01780` (`0x200`
    steps, fault `0xC400`, bypass `0x3FF44 & 0x80`).
- **`MS0`/`MS1` switch & pointer table:** Both layouts store a 68-pointer (34
  `(MS0, MS1)` pair) table at `0x3FE30..0x3FF40` (`MS1 - MS0 = 0x866C` on
  `mel_0405`, `0x7908` on `mel_0607` except pair 32). The runtime selector
  (`r12+0xC4FF` on `mel_0405` `@0x05E78`, `r12+0xC421` on `mel_0607` `@0x05D28`)
  reads GPIO `0x800700` bit 4 active-low (`high = 0` `MS0`, `low = 1` `MS1`).

## Editable maps and bounds

All 2D maps are `35` RPM rows (`500..12500`, `u16be`) × `25` load columns (TPS
`0..1023` `u16be` or MAP `0..255` `u8`), with strictly increasing axes verified on
both `MS0` and `MS1`. Values are stored in raw ECU counts except RPM (`rpm`) and
`speed_limit_enable` (`1/16 km/h`).

### `mel_0405` — 70 entries (`35 × MS0` + `35 × MS1`)

- `fuel_map_cyl{1..4}_{ms0,ms1}` (`35×25 u16be`, MAP × RPM) — `0x2F1D0+`
- `fuel_tps_bank1_cyl{1..4}_{ms0,ms1}` (`35×25 u16be`, TPS × RPM, active when `r12+0xC3D1 != 0`, linked with GPIO `0x800703` bit 4 `@0x1A968`) — `0x30D28+`
- `fuel_tps_bank0_cyl{1..4}_{ms0,ms1}` (`35×25 u16be`, TPS × RPM, active when `r12+0xC3D1 == 0`) — `0x32880+`
- `injector_balance_{ms0,ms1}` (`35×25 u16be`, TPS × RPM, clamped `0..256` `@0x10BF0`) — `0x343D8`
- `ign_cyl{1..4}_bank_{hi,lo}_{ms0,ms1}` (`35×25 u8`, TPS × RPM; `hi` = `gear >= 4` G4–G6, `lo` = `gear < 4` G1–G3) — `0x34AC7+`
- `ign_neutral_{ms0,ms1}` (`35×25 u8`, TPS × RPM) — `0x3661F`
- `ign_fallback_cyl{1..4}_{ms0,ms1}` (`35×1 u8`, RPM) — `0x37736+`
- `rev_limit_main_{ms0,ms1}` (`1×2 u16be`, `(resume, cut)` RPM `@0x0F6B0`) — `0x237B2` / `0x2493A`
- `rev_limit_ign_offset_{ms0,ms1}` (`u16be` RPM, added to main pair for ign cut `@0x12AD4`, stock `2000`) — `0x23F46` / `0x250CE`
- `rev_limit_guard{1..3}_{ms0,ms1}` (`u16be` RPM) — `0x238F8..0x238FC` / `0x24A80..0x24A84`
- `speed_limit_enable_{ms0,ms1}` (`u16be`, `1/16 km/h`, `@0x0F748`, stock `4592` = 287.0 or `4528` = 283.0 km/h; `0xFFFF` disables) — `0x237B6` / `0x2493E`
- `top_speed_rpm_start_{ms0,ms1}` / `top_speed_rpm_floor_{ms0,ms1}` / `top_speed_rpm_vss_fault_{ms0,ms1}` (`u16be` RPM, stock `11850`/`11650`/`11650`; `0xFFFF` disables) — `0x237E4`/`0x237E6`/`0x237D0` (`+0x1188` `MS1`)

### `mel_0607` — 62 entries (`31 × MS0` + `31 × MS1`)

- `fuel_map_cyl{1..4}_{ms0,ms1}` (`35×25 u16be`, MAP × RPM) — `0x30C98+`
- `fuel_tps_cyl{1..4}_{ms0,ms1}` (`35×25 u16be`, TPS × RPM) — `0x327F0+`
- `injector_balance_{ms0,ms1}` (`35×25 u16be`, TPS × RPM, clamped `0..256` `@0x10AA4`) — `0x34348`
- `ign_cyl{1..4}_bank_{hi,mid,lo}_{ms0,ms1}` (`35×25 u8`, TPS × RPM; per-ID thresholds above) — `0x34A37+`
- `ign_neutral_{ms0,ms1}` (`35×25 u8`, TPS × RPM) — `0x3733B`
- `ign_fallback_{ms0,ms1}` (`35×1 u8`, RPM) — `0x38452`
- `rev_limit_main_{ms0,ms1}` (`1×2 u16be`, `(resume, cut)` RPM `@0x0F82C`) — `0x23678` / `0x24904`
- `rev_limit_ign_offset_{ms0,ms1}` (`u16be` RPM, added to main pair for ign cut `@0x1280C`, stock `1500`) — `0x23F38` / `0x251C4`
- `rev_limit_guard{1..3}_{ms0,ms1}` (`u16be` RPM) — `0x2378A..0x2378E` / `0x24A16..0x24A1A`
- `speed_limit_enable_{ms0,ms1}` (`u16be`, `1/16 km/h`, `@0x0F8C4`, stock `4592` = 287.0 km/h, `0xFFFF` on `F21 MS0`) — `0x2367C` / `0x24908`
- `top_speed_rpm_cut_{ms0,ms1}` / `top_speed_rpm_vss_fault_{ms0,ms1}` (`u16be` RPM, `@0x0F9A8[6..7]`, stock `12200`, `0xFFFF` on `F21 MS0`) — `0x23694`/`0x23696` (`+0x128C` `MS1`)

### Edit limits

| Edit `kind` | Applies to | Bounds |
| --- | --- | --- |
| `cell` | fuel, staging, ignition | Fuel/staging: `±15%` (min `±20` counts); staging clamped `0..256`. Ignition: `±12` raw (`0..255`). |
| `scale` | fuel, staging | `pct` in `[-15, +15]`; half-away rounding; staging clamped `0..256`. |
| `offset` | ignition (`2D` / `1D`) | `delta_raw` in `[-12, +12]`, clamped `0..255`. |
| `rev_limit` | `rev_limit_main_*` | `6000..15500` RPM, `cut - resume >= 50`, step `±1500`. |
| `scalar` | `rev_limit_ign_offset_*`, `rev_limit_guard*`, `top_speed_rpm_*`, `speed_limit_enable_*` | Ign offset: `100..4000` (step `±1000`). Guards / top-speed RPM: `6000..15500` (step `±1500`). Speed gate: `1600..6400` (`100..400 km/h`, step `±2048`). `0xFFFF` disables/re-enables top-speed RPM and speed gate. |

## Six defects documented in legacy `38770-MEL.xdf` / `CBR1000RR_MEL_gob.xdf`

Both bundled community XDFs (and `honda_cbr1000rr_mel.json` / `honda_keihin_offline.py`)
are preserved unchanged for backwards compatibility with pinned tests. The clean-room
`honda-keihin-sc57` exporter avoids these six defects:

1. **Corrupted `38770-MEL-A21.bin` (`e2e19d25...`) pinned in legacy `honda_keihin_offline.py`** — see above (8 spurious `+0x80` flips passing both checksums by coincidence).
2. **Swapped MAP fuel X-axis:** all 8 `Fuel :: MAP` tables link `x` to `0x2ACA`/`0x2ACB` (`0x30C20`/`0x38528`, `u16be` TPS) instead of `0x34A1E`/`0x3C326` (`u8` MAP).
3. **Swapped and mislabeled ignition X-axis:** all 26 `Ignition` tables link `x` to `0x3DD4`/`0x3DD5` (`0x34A1E`/`0x3C326`, mislabeled `Ignition Breakpoints`, actually `u8` MAP) instead of TPS (`0x30C20`/`0x38528`, read at `@0x12B44`).
4. **Hardcoded ignition gear-bank labels:** `Gear 1-2` / `Gear 3-4` / `Gear 5-6` holds only for `D21`/`F21` (`thr=(3,5)`), not `A22` (`(2,4)`) or `L22` (`MS0=(2,5)`, `MS1=(2,4)`).
5. **Duplicate title, omitted maps, and mislabeled `Idle` curves:** `Secondary Injector Balance` is duplicated for `MS0` and `MS1`; `rev_limit_ign_offset`, top-speed gate/RPM cuts, and `ign_fallback` are omitted; and the RPM-indexed pair curves at `0x236CA`/`0x236EC` (read via `0x0C590` with `r5 = RPM` at `@0x100B0`, TPS-scale output `4..1020`) are mislabeled as `Idle :: Neutral/Clutch-in` / `Idle :: Gear 1-6`.
6. **Exposes `XDFFLAG` `Immobilizer` (`0x3FF41`, mask `0x40`)** and lacks any `2004–2005` (`mel_0405`) coverage. *(Note: `HESD` is correctly oriented `10 cols × 15 rows` per `@0x0BB7C`, though excluded from editing here.)*

## Exclusions

Bootloader `[0, 0x4000)`, pointer tables, `MIKRTH`/ECMID, `0x3FF44` bypass flag,
ignition bank-selector thresholds, unused `0xFF`-filled pairs 25..28, `mel_0607`
`35×5` correction pair 32/33 (clamped `<= 128`), HESD steering damper, 16-bit
per-gear fuel-cut skip bitmasks, `0x236CA`/`0x236EC` RPM-vs-TPS pair curves, and
emissions (PAIR/O2), exhaust-valve, or immobilizer (`0x3FF41`) flags.

## CLI & API examples

```bash
python -m guzzionboard honda-keihin-sc57 verify /path/to/38770-MEL-A22.bin
python -m guzzionboard honda-keihin-sc57 inspect /path/to/38770-MEL-A22.bin --text
python -m guzzionboard honda-keihin-sc57 export-xdf /path/to/38770-MEL-A22.bin --out /tmp/sc57_a22.xdf
python -m guzzionboard honda-keihin-sc57 build /path/to/38770-MEL-643.bin \
  --edits '[{"kind":"rev_limit","map":"rev_limit_main_ms0","resume_rpm":12250,"cut_rpm":12350}]' \
  --out /tmp/sc57_643_mod.bin --manifest /tmp/sc57_643_mod.json
```

For `POST /api/tools/honda-keihin-sc57`, set `"action"` to `inspect`, `verify`,
`preview`, `build`, or `export-xdf`. `build` writes an atomic `0600` `.bin` +
`.json` manifest under `data_root()/research/honda-keihin-sc57/` and requires
`confirm="BUILD RESEARCH HONDA KEIHIN SC57 BIN"`, `expected_source_sha256`, and
`expected_output_sha256`.
