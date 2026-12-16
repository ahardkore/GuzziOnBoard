# Honda Keihin VFR800F RC79 (`38770-MJM-D14`)

Clean-room offline verifier, inspector, bounded calibration editor, and TunerPro
1.60 XDF exporter for the verified 512 KiB (`0x80000`) big-endian **Freescale/ST
MPC560x/SPC560x PowerPC VLE** stock readout `38770-MJM-D14` (`MJMA307`,
Honda VFR800F RC79 EU/ED, 2014–2020):

- **Profile ID:** `honda_vfr800f_mjm_offline` (`guzzionboard/catalog/ecus/honda_vfr800f_mjm_offline.json`)
- **CLI:** `python -m guzzionboard honda-keihin-mjm {inspect|verify|build|export-xdf}`
- **HTTP API (local only):** `POST /api/tools/honda-keihin-mjm`
- **Status:** `flash_ready = false`, `hardware_tested = false` (offline only).
- **No proprietary binaries bundled:** Verified externally against
  `sylwek1234/Honda-Diagnostic-Tool@84e4d348` (GPL-3.0-or-later, blob
  `a543bf4d`).

## 1. Verified stock calibration

Images are keyed strictly by `(SW-ID, ECMID)` (`MJMA307\x00 @0x4DE28`,
`01017A0103 @0x14863`) and checked against 36 disjoint MPC560x VLE word
anchors, 3 ROM pointer tables, the 40-byte `MIKRTH`/ECMID app header
`@0x1485C..0x14883`, erased boot tail `0x07EE8..0x07FFF`, pre-SW bytes
`@0x4DE10`, post-SW `0xFF` padding from `0x4DE30`, ignition bank thresholds
`@0x3DDCC`, ignition ceiling header `@0x496B8` and exit ramp steps `@0x496E0`,
strictly increasing axes with trailing `0x0000` pads, trailing `0x0000` pads on
all 48 map/1D tables, the 18-byte footer `@0x7FFD0`, and `tail-end-8-ff`.

| Part number | SW-ID (`0x4DE28`) | ECMID (`0x14863`) | Chassis / years | SHA-256 |
| --- | --- | --- | --- | --- |
| `38770-MJM-D14` | `MJMA307\x00` | `01017A0103` | RC79 / 2014–2020 (EU/ED) | `539f3af6c7424c05284c93e3d25babca67f3697b5894164a8863fca41f09db6c` |

## 2. Checksum verification (MPC560x VLE)

- **Boot checksum (`@0x01DCE`, called `@0x01B6A`):** Sums `[0x00000, 0x08000)`
  (`0x800 x 16` B) mod 256 == `0` (boot pad `@0x07EE7 = 0x88`, bypass
  `@0x07EE6 == 0x00`, fault `0xC300 -> @0x01F02`).
- **Startup app checksum (`@0x34B78`, called `@0x08384`):** Sums
  `[0x08000, 0x80000)` (`15 x 0x800 x 16` B) mod 256 == `0` (app bypass bit 7
  `@0x14860 == 0`, stock `0x55`, fault `0xC300`).
- **Periodic scrubber (`@0x34C30`):** Walks `0x200` B/tick to `0x80000` (bypass
  RAM `*(s8*)0x400005FF`, fault `0xC300`).
- **Repair:** Single checksum byte at `0x7FFF8` (`tail-end-8-ff`) via
  `guzzionboard.ecu_image_checksums.repair_honda_keihin`.

## 3. Verified calibration addresses (50 `u16be` entries)

| Item | Shape | Address | Ptr / ref | Notes |
| --- | --- | --- | --- | --- |
| `tps_25`, `map_25`, `rpm_35` (RO) | `25`/`25`/`35` `u16be` | `0x35130`, `0x35164`, `0x35198` | `+0x0000` pads | Strictly increasing axes |
| `fuel_map_2v_cyl1..4` | `35x25 u16be` | `0x351E0` (+`0x6D8`) | `0x350F0` | 2-valve (`0x40000031 == 0`) |
| `fuel_map_4v_cyl1..4` | `35x25 u16be` | `0x36D40` (+`0x6D8`) | `0x35100` | 4-valve VTEC (`0x40000031 != 0`) |
| `fuel_tps_2v_cyl1..4` | `35x25 u16be` | `0x388A0` (+`0x6D8`) | `0x35110` | 2-valve alpha-N |
| `fuel_tps_4v_cyl1..4` | `35x25 u16be` | `0x3A400` (+`0x6D8`) | `0x35120` | 4-valve VTEC alpha-N |
| `ign_fallback` | `35x1 u16be` | `0x3DE34` | `0x3DE34` | `0x40000491 != 0` or neutral |
| `ign_neutral` | `35x25 u16be` | `0x3DE7C` | `0x3DE7C` | Neutral / fallback ignition |
| `ign_bank0..2_{2v,4v}_cyl1..4` | `35x25 u16be` | `0x3E554` (+`0x6D8`) | `0x3DDD4` | 24 maps; clamp `<= 1024 @0x34124`; bank1/2 thr `7` unselected on 6-speed |
| `ign_ceiling_gear1..6` | `35x1 u16be` | `0x49704` (+`0x48`) | `0x496C8` | Per-gear 1D ceiling curves |
| `rev_limit_main` | `1x2 u16be` | `0x3CB6C` | `0x1D332`/`0x1D336` | `12100/12300` RPM |
| `rev_limit_ign_offset` | `1x1 u16be` | `0x498B6` | `0x220BC` | `+800` RPM (`-> 12900/13100`) |

## 4. Edit bounds & exclusions

- Fuel: `scale` `±15%`, `cell` `±max(15%, 20 raw)`, `0..65535`.
- Ignition / fallback / ceiling: `offset` / `cell` `±48` raw, `0..1024`.
- `rev_limit_main`: `6000..13500` RPM, `cut - resume >= 50`, step `±1200` RPM.
- `rev_limit_ign_offset`: `100..2000` RPM, step `±800` RPM.
- Excluded: bootloader `[0, 0x8000)`, code, pointer tables, axes, trailing pads,
  `MIKRTH`/ECMID header, bypass flags, `ign_thresh`/`ign_ceil_hdr`/`ign_ceil_steps`,
  false-positive RPM pair `0x3CAC0` (`11000/11500`), VTEC switchover/O2 tables,
  footer, and emissions/immobilizer flags.

`POST /api/tools/honda-keihin-mjm` is local-only (`501 demo_local_only` in the
hosted demo) and requires `confirm = "BUILD RESEARCH HONDA KEIHIN MJM BIN"`.
