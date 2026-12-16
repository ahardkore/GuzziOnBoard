# Honda Keihin BeAT POP eSP (`30400-K61-601`)

Clean-room offline verifier, inspector, bounded calibration editor, and TunerPro
1.60 XDF exporter for the verified 256 KiB (`0x40000`) big-endian **Freescale/ST
MPC560x/SPC560x PowerPC VLE** stock readout `30400-K61-601` (`K61A601`,
Honda BeAT POP eSP, 2017–2022):

- **Profile ID:** `honda_beat_pop_k61_offline` (`guzzionboard/catalog/ecus/honda_beat_pop_k61_offline.json`)
- **CLI:** `python -m guzzionboard honda-keihin-k61 {inspect|verify|build|export-xdf}`
- **HTTP API (local only):** `POST /api/tools/honda-keihin-k61`
- **Status:** `flash_ready = false`, `hardware_tested = false` (offline only).
- **No binaries bundled:** Verified externally against
  `kaivyy/ApexECUVault@9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b` (MIT, blob
  `77a16c4b`).

## 1. Verified stock calibration

| Part number | SW-ID (`0x3D16C`) | Model / years | SHA-256 |
| --- | --- | --- | --- |
| `30400-K61-601` | `K61A601 ` | Honda BeAT POP eSP (2017–2022) | `f4762ccf2423ec3ccc1addb093836d66d4de14fd584a1b9d8e1c0b9fbfdd11b7` |

## 2. Checksum verification (MPC560x VLE)

- **Boot checksum (`@0x01C88`, called `@0x01AE8`):** Sums `[0x00000, 0x08000)`
  (`0x200 x 64` B) mod 256 == `0` (boot bypass `@0x07FFE == 0`, pad
  `@0x07FFF = 0x70`, fault `0xC300 @0x01E2E -> @0x01F72`). Boot descriptor
  (`tasiro`) verified at `0x0EC4`.
- **Startup app checksum (`@0x38FAA`, called `@0x08288`):** Sums
  `[0x08000, 0x40000)` (`0xE00 x 64` B) mod 256 == `0` (app bypass bit 7
  `@0x3C89E == 0`, stock `0x04`, fault `0xC300 @0x39152`).
- **Periodic scrubber (`@0x38D0A`):** Walks `0x200` B/tick to `0x40000` (bypass
  RAM `*(s8*)0x40000560`, fault `0xC300 @0x38D66`).
- **Repair:** Single checksum byte at `0x3FFF8` (`tail-end-8-ff`) via
  `guzzionboard.ecu_image_checksums.repair_honda_keihin`.

## 3. Verified calibration addresses (7 `u16be` entries)

| Item | Shape | Address | Ref | Notes |
| --- | --- | --- | --- | --- |
| `tps_25`, `rpm_29` (RO) | `25`/`29` `u16be` | `0x3A1E8`, `0x3A21C` | `+0x0000` pads | Strictly increasing axes |
| `fuel_fallback` | `29x1 u16be` | `0x3A1AC` | `0x20298` | `3563..9179` (`+0x0000`) |
| `fuel_main` | `29x25 u16be` | `0x3A258` | `0x202C4` | `376..10240`, `*(s8*)0x4000000D == 0` |
| `fuel_alt` | `29x25 u16be` | `0x3A804` | `0x202FA` | `765..10240`, `*(s8*)0x4000000D != 0` |
| `ign_fallback` | `29x1 u16be` | `0x3B974` | `0x22B08` | `309..557`, clamp `<= 1024 @0x38166` |
| `ign_main` | `29x25 u16be` | `0x3B9B0` | `0x22B26` | `309..965`, clamp `<= 1024 @0x38166` |
| `rev_limit_main` | `1x2 u16be` | `0x3993C` | `0x1F66E`/`0x1F672` | `9400/9500` RPM |
| `rev_limit_ign_offset` | `1x1 u16be` | `0x3B6B4` | `0x2221E` | `+1500` RPM (`-> 10900/11000`) |

## 4. Edit bounds & exclusions

- Fuel: `scale` `±15%`, `cell` `±max(15%, 20 raw)`, `0..65535`.
- Ignition: `offset` / `cell` `±48` raw, `0..1024`.
- `rev_limit_main`: `5000..11500` RPM, `cut - resume >= 50`, step `±1500` RPM.
- `rev_limit_ign_offset`: `100..2500` RPM, step `±1000` RPM.
- Excluded: bootloader `[0, 0x8000)`, code, axes, trailing pads, app flags
  `0x3C898..0x3C89F`, erased gaps `[0x3D174, 0x3F7D0)` and `[0x3FE70, 0x3FFF8)`,
  false-positive RPM pairs `0x3AF06` (`9300/9400`), `0x39750`, and `0x398A4`,
  ACG/ISS tables, and emissions/immobilizer flags.

`POST /api/tools/honda-keihin-k61` is local-only (`501 demo_local_only` in the
hosted demo) and requires `confirm = "BUILD RESEARCH HONDA KEIHIN K61 BIN"`.
