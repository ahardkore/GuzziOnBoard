# Honda Keihin H8C Small-Bike (`38770-KPP/KYJ/KYT/KYL/KWW-*`, 56 KiB H8/300H)

Clean-room offline verifier, inspector, bounded calibration editor, and TunerPro
1.60 XDF exporter for **7 verified external** 56 KiB (`0xE000`) big-endian
**Renesas H8/300H** ("Keihin H8C") stock readouts across 2 firmware layouts and
6 SW-IDs:

- **Profile ID:** `honda_keihin_h8c_offline` (`guzzionboard/catalog/ecus/honda_keihin_h8c_offline.json`)
- **CLI:** `python -m guzzionboard honda-keihin-h8c {inspect|verify|build|export-xdf}`
- **HTTP API (local only):** `POST /api/tools/honda-keihin-h8c`
- **Status:** `flash_ready = false`, `hardware_tested = false` (offline only).
- **MCU note:** `guzzionboard.ecu_image_checksums` retains the legacy layout
  names `m16c-cal-tail-0xdfef` and `m16c-cal-tail-0x7fef` for compatibility; the
  reset vector (`0x0082`) and instruction stream are big-endian Renesas H8/300H.
- **No binaries bundled:** Verified externally against
  `AlexKovalevich/HondaECU@db0a6cb8` (GPL-3.0),
  `kaivyy/ApexECUVault@9fb8f2f5` (MIT), and `sirisakboy/file@185ce183`
  (no license declared; consulted under the standing policy in
  [EXTERNAL_MOTORCYCLE_RESEARCH.md](EXTERNAL_MOTORCYCLE_RESEARCH.md); no files
  bundled). Upstream `ApexECUVault` stores `38770-KYL-T01` under a
  `SUPRA_X_125` filename, whereas OEM fitment is Honda Wave 125i (`AFS125`,
  2010–2011).

## 1. Verified calibrations (7 bins, 6 SW-IDs)

Images are keyed by SW-ID (`0xDFF0` or `0x7FF0`) and verified against exact
H8/300H `mov.w` / `mov.l` code anchors, tail magic `0000ffffffffaaaa`,
independent bootloader byte sum, boot bypass byte, and strictly increasing axes.
Exact SHA-256 matches report the OEM part number; `KPPS101` images whose
SHA-256 differs (e.g. edited output) report `KPPS101` alongside both matching
part numbers (`38770-KPP-602`, `38770-KPP-N02`).

| Part number | Layout | SW-ID | Model (years) | CS byte | Stock rev (RPM) | SHA-256 (prefix) |
| --- | --- | --- | --- | --- | --- | --- |
| `38770-KPP-602` | `h8c_56k` | `KPPS101 ` | CBR150R (2011–2013) | `0xF3 @0xDFEF` | `11300/11500` | `093ffd883721` |
| `38770-KPP-N02` | `h8c_56k` | `KPPS101 ` | CBR150R (2011–2013) | `0xFD @0xDFEF` | `11300/11500` | `6608c3ba2af7` |
| `38770-KPP-T03` | `h8c_56k` | `KPPP206 ` | CBR150R (2011–2014) | `0x03 @0xDFEF` | `11300/11500` | `b5629a26870f` |
| `38770-KYJ-922` | `h8c_56k` | `KYJA203 ` | CBR250R MC41 (2011–2013) | `0xEE @0xDFEF` | `10300/10500` | `dcf710d07cf9` |
| `38770-KYT-901` | `h8c_56k` | `KYTA101 ` | Scoopy i 110 (2011–2012) | `0x5B @0xDFEF` | `9550/9650` | `f1b5a06431ec` |
| `38770-KYL-T01` | `h8c_32k_in_56k` | `KYLG102 ` | Wave 125i AFS125 (2010–2011) | `0xB6 @0x7FEF` | `9600/9800` | `6fd4a88678f3` |
| `38770-KWW-601` | `h8c_32k_in_56k` | `KWWA101 ` | Wave 110i S3 (2009–2010) | `0xE3 @0x7FEF` | `9800/10000` | `4fdd8c34ccd9` |

## 2. Checksums & layout

- **`h8c_56k`:** Independent 4 KiB bootloader `[0x0000, 0x1000)` (`sum8 == 0`,
  checked by `bsr 0x01C4` from `0x015C`, bypass `@0x0FFE == 0x00`, pad
  `@0x0FFF = 0x51`, fault `0xC300 -> 0x0046`; byte-identical across all 5 bins).
  App checks `0xDFFE == 0xAAAA` and periodic `sum8([0x1000, 0xE000)) == 0`
  (pad `@0xDFEF`, fault `0xC300`).
  - Axes (RO): `rpm_29 @0xA004` (`u16be`, `X * 18000 / 65536` RPM),
    `tps_22 @0xA03E` (`u16be`), `map_22 @0xA06A` (`u8`).
  - Maps: `fuel_map @0xA080` (`29x22 u16be`), `fuel_tps @0xA57C` (`29x22 u16be`),
    `ign_main @0xAA78` (`29x22 u8`), `ign_alt @0xACF6` (`29x22 u8`, omitted on
    `KYTA101` pending direct xref), `rev_limit_main @0xB582` (`1x2 u16be` Q16 RPM,
    two callers per SW-ID). Unused `0xFF` slot `[0xAF74, 0xB1F2)` is enforced read-only.
- **`h8c_32k_in_56k` (`KYLG102`, `KWWA101`):** Independent 2 KiB bootloader
  `[0x0000, 0x0800)` (`sum8 == 0`, bypass `@0x07FE == 0x00`, pad `@0x07FF = 0x11`
  on `KYLG102` / `0x13` on `KWWA101`). Active 32 KiB app `[0x0800, 0x8000)`
  (`sum8 == 0`, pad `@0x7FEF`, `0x7FFE == 0xAAAA`). On `KYLG102` (`@0x07FD = 0x00`),
  upper 24 KiB `[0x8000, 0xE000)` is erased `0xFF` padding and enforced read-only.
  On `KWWA101` (`@0x07FD = 0xFF`), `[0x8000, 0xD400)` is erased `0xFF` padding and
  `[0xD400, 0xE000)` holds a resident read-only 3 KiB K-Line flash loader (entry
  `0x00DAD4`, trailing `sum8` pad `@0xDFFF = 0xDF`) independently checked by
  `jsr @0x01EC` at boot `0x016C..0x0180`; any tampering with `[0xD400, 0xE000)` is
  refused for repair and editing.
  - Axes (RO): `rpm_26 @0x6504`, `tps_18 @0x6538`, `map_18 @0x655C`.
  - Maps: `fuel_map @0x656E` (`26x18 u16be`), `fuel_tps @0x6916` (`26x18 u16be`),
    `ign_main @0x6CBE` (`26x18 u8`), `ign_alt @0x6E92` (`26x18 u8`),
    `rev_limit_main @0x7166` (`1x2 u16be` Q16 RPM, `0x34D0`/`0x3E16`,
    `0x34D0`/`0x3E14` on `KWWA101`).

## 3. Edit bounds & exclusions

- Fuel: `scale` `±15%`, `cell` `±max(15%, 20 raw)`, `0..65535`.
- Ignition: `offset` / `cell` `±12` raw (`0..255`).
- `rev_limit_main`: `5000..14500` RPM, `cut - resume >= 50`, max step `±1200` RPM.
- Excluded: bootloaders, boot bypass bytes, code, axes, unused `0xFF` slot
  `[0xAF74, 0xB1F2)`, `KYTA101` unreferenced `0xACF6`, erased `[0x8000, 0xE000)`,
  header/flag bytes, tail SW-ID/magic, and checksum byte.

`POST /api/tools/honda-keihin-h8c` is local-only (`501 demo_local_only` in the
hosted demo) and requires `confirm = "BUILD RESEARCH HONDA KEIHIN H8C BIN"`.
