# Suzuki Denso M32R 1 MiB — offline checksum, editing, and XDF export

GuzziOnBoard includes a clean-room, **offline-only** verifier, checksum repairer,
descriptor-backed map editor, and TunerPro 1.60 `.xdf` exporter for 1 MiB
(`0x100000`) Renesas M32R Suzuki Denso P-Flash `.bin` dumps (`suzuki_denso_m32r`).

* **No ECU flashing or FTDI/D2XX transport.** `flash_ready` and `hardware_tested`
  are both `false`. No physical Suzuki ECU has been written by this project.
* **No redistributed firmware binaries or binary code patches.** Upstream
  `BusaECUeditor` stock dumps and binary add-ons (`boostfuel.bin`,
  `shiftergen2.bin`, etc.) are not bundled.
* **No emission-bypass or sensor-disable opcode patches.** Only descriptor-declared
  calibration maps, pure Hayabusa Gen 2 calibration scalars, and the 2-byte
  `0xFFFF8` checksum word are ever modified.

## Provenance

Derived clean-room from [mkorkalo/BusaECUeditor](https://github.com/mkorkalo/BusaECUeditor/tree/0a6088e128c1887bb014619a1179b83d26cd3e61)
commit `0a6088e128c1887bb014619a1179b83d26cd3e61` (`GPL-3.0-or-later`; compatible
with this repository's `AGPL-3.0`). Map pointers, scaling formulas, and the
`0xFFFF8` checksum target were cross-checked directly against real 1 MiB dumps:

* **Bundled in this repository (`DJ18SE11`):**
  * `docs/STOCK ECU OPEN.bin` (`1,048,576` bytes, SHA-256
    `c79db2a9adb50ccee224559d087fca3645bf62c59ef838524ecb69937fd1cf67`). Differs
    from upstream stock `K8.bin` (SHA-256
    `11d3e9d0e5a900c3903287a3580b54ade57d27f21e783c156e642c2ef6721189`) in exactly
    2 bytes: `0x04069` and `0x04761` (`0x80 -> 0x9A`, `+0x34` total), caused by
    an upstream copy-paste bug in `G2/K8Advsettings.vb` (lines 341–346 and
    1303–1308) writing `&H4068+1` and `&H4760+1` three times with `0x80, 0x00, 0x9A`
    instead of `+1, +2, +3`. Consequently `STOCK ECU OPEN.bin` has stored
    `@0xFFFF8 = 0x710D` with whole-image sum `0x5AD9` (`0x5AA5 + 0x34`, i.e.
    `ok = false` until repaired or those two bytes are restored to `0x80`).
  * `docs/Boost map ON Legacy.bin` (`1,048,576` bytes, SHA-256
    `b7344fd9f235fd9d55cb70b1dd3cc5ca04e8c99360e28aecbed23eae7a9898c0`).
    Same `DJ18SE11` identity, 1,843 bytes changed from `STOCK ECU OPEN.bin`
    (including the `0x55800..0x55F70` patch region and `0x72558 = 0x00`);
    `@0xFFFF8 = 0x710D`, sum `0x004B`.
* **Upstream binary-checked (not bundled):** 19 sibling IDs across B-King and
  GSX-R600/750/1000 K7–L1+ verified against the pinned commit's sample binaries
  (every declared descriptor resolves cleanly, 0 overlapping data ranges, 0
  non-monotonic axes; 17 unique IDs total including `DJ18SE11` and `DJ65SE00`
  sum directly to `0x5AA5`).
* **Upstream source-only:** `DJ18SE00`, `DJ18SE10`, `DJ18SE20`, `DJ18SE55`
  share the Hayabusa Gen 2 pointer bases in `Common/main.vb` and are guarded by
  the same full runtime descriptor and axis validator.

## Checksum (`suzuki_denso_m32r`)

Registered in `guzzionboard/ecu_image_checksums.py` (`VERIFIERS` / `REPAIRERS`):

* Size must equal `0x100000` (1 MiB) with a non-uniform header (`raw[:0x100]`).
* `0xFFFF0..0xFFFF7`: 8-byte ASCII ECU ID in the 26-ID known `DJ*SE*` set.
* `0xFFFFA..0xFFFFF`: six `0xFF` bytes (`FF FF FF FF FF FF`).
* `0xFFFF8..0xFFFF9`: `u16be` compensating word such that
  `sum(unpack(">524288H", img)) & 0xFFFF == 0x5AA5`.

Images without valid `DJ*SE*` identity bytes (including 1 MiB Honda Keihin dumps,
256 KiB Gen 1 Hayabusa `BB34BB*` (handled separately in
[SUZUKI_DENSO_SH.md](SUZUKI_DENSO_SH.md) via `suzuki-denso-sh`), and 2 MiB Gen 3 Hayabusa `32920-10L*`) are
ignored (`None` from `verify_suzuki_denso_m32r`).

## Supported ECU IDs

| Family | ECU IDs | Part hint | Map slots (unique) | Evidence |
| --- | --- | --- | --- | --- |
| GSX1300R Hayabusa Gen 2 | `DJ18SE11` | `32920-15H1*` | 282 (270) | `bundled-binary` |
| GSX1300R Hayabusa Gen 2 | `DJ18SE00`, `10`, `20`, `55` | `32920-15H00/10/20` | 282 (runtime) | `upstream-source-only` |
| GSX1300BK B-King | `DJ47SE01`, `10`, `20` | `32920-23H0/1/2*` | 258 (258) | `upstream-binary-checked` |
| GSX-R1000 K7 | `DJ0DSE04`, `11` | `32920-21H0/1*` | 282 (270) | `upstream-binary-checked` |
| GSX-R1000 K7–K8 | `DJ0HSE51`, `70`, `50`, `01` | `32920-21H5/7/6*` | 282 (270) | `upstream-binary-checked` |
| GSX-R1000 K9–L1 | `DJB5SE01`, `10` | `32920-47H0/1*` | 282 (270) | `upstream-binary-checked` |
| GSX-R750 K8–L0 | `DJ64SE01` | `32920-38H0*` | 282 (270) | `upstream-binary-checked` |
| GSX-R750 K9–L0 | `DJ65SE00` | `32920-38H00` | 282 (270) | `upstream-binary-checked` |
| GSX-R750 L1+ | `DJF4SE00`, `10` | `32920-15J0/1*` | 258 (258) | `upstream-binary-checked` |
| GSX-R600 K8–L0 | `DJ55SE00`, `10` | `32920-37H0/1*` | 258 (258) | `upstream-binary-checked` |
| GSX-R600 L1+ | `DJE4SE01`, `10` | `32920-14J0/1*` | 282 (270) | `upstream-binary-checked` |

`DJ65SE00` (`G750K9.bin`, SHA-256
`8e1ee258719b69ade1afd4ae770625a17e7b39ab039fc222d505b5300f8b801e`,
`@0xFFFF8=0xAF8A`, `sum16=0x5AA5`) shifts all five `DJ64SE01` pointer bases by
`+0x14` (`stp_first=0x5A178`, `ign_first=0x5A808`, `inj_bal_first=0x5AC50`,
`fuel_first=0x5AC68`, `stp_fuel_first=0x5ADE8`), confirmed directly by M32R
`ld24` instructions (`0x17738`, `0x389C4`, `0x3DDCC`, `0x48588`, `0x42014`).
Upstream `BusaECUeditor` `Common/main.vb:3820` updated `fuel_first` to
`&H5AC68` but left `ign_first` at stale `&H5A7F4` (and `stp`/`inj_bal` = `0`).

All eight GSX-R600/750 profiles recover their 42-slot `6×25` `stp_open` and
`stp_fuel` pointer tables via M32R `ld24` cross-references matching `DJB5SE01`
(`0x5A164`/`0x5ADD4` on `DJ55SE*` & `DJ64SE01`, `0x5A178`/`0x5ADE8` on
`DJ65SE00`, `0x5F284`/`0x603EC` on `DJE4SE*` & `DJF4SE*`; upstream left `0`).

`DJ65SE10` and `DJ64SE00` remain **checksum-only** (neither has an upstream
sample binary).

Upstream sample dumps for `DJ47SE10` (`sum16=0x5AB1`), `DJ0HSE50` (`0xB7D5`),
and `DJ0HSE01` (`0x2027`) carried stale/zeroed `0xFFFF8` words; editing any image
with a stale checksum requires explicit opt-in (`--allow-checksum-repair` /
`allow_checksum_repair: true`).

## Map naming & scalings

Every pointer slot is resolved through `guzzionboard.denso_lookup.read_entry` and
checked for 3-D descriptor type, expected cell width, non-overlapping spans, and
monotonic axes (IAP x-axis strictly non-increasing; TPS/RPM non-decreasing):

* `fuel_{iap,tps}_{gear,neut}_c{1..4}_ms{0..1}_{a,b,c}` — `u16be`, `raw / 24` (`pw/24`).
* `ign_g{0..N-1}_c{1..4}_ms{0..1}_{a,b,c}` — `u8`, `raw * 0.4 - 12.5` (`deg`).
* `stp_open_g{0..6}_ms{0..1}_{a,b,c}` — `u8`, `raw * 100 / 255` (`%`).
* `stp_fuel_g{0..6}_ms{0..1}_{a,b,c}` — `u8`, `raw * 100 / 128` (`%`).
* `inj_bal_ms{0..1}_{a,b,c}` — `u16be`, `raw * 100 / 32768` (`%`).

Axes: RPM `raw / 2.56`, IAP `raw / 450`, TPS `min(100, (raw - 0x3700) / (0xFFFF - 0x3700) * 125)`.
Shared slots (e.g. paired neutral ignition cylinders 1/4 and 2/3 on Hayabusa Gen 2) report
`shared_aliases`, and overlapping/conflicting edits to the same byte offset are
refused.

## Pure calibration scalars

* **Hayabusa Gen 2 (`DJ18SE*`, 12 scalars):** `fuel_rpm_cut_0..3`,
  `ign_rpm_cut_0..1` (`15_000_000 / raw`), `abc_mode_selectable`,
  `warmup_thermostat`, `fuel_gear_limiter`, `fuel_gear_softcut`,
  `fuel_cut_mode`, and `injector_scale`.
* **B-King & GSX-R600/750/1000 (19 IDs, 13 scalars each):**
  `fuel_rpm_cut_0..5` (mode 1 soft/hard + mode 2 hard-only),
  `fuel_rpm_cut_neutral_off`, `fuel_rpm_cut_neutral_on` (mode 3),
  `ign_rpm_cut_0..1` (`15_000_000 / raw`, confirmed by unique M32R `seth+or3`
  `0xE4E1C000 = 15_000_000 << 8`), `fuel_cut_mode` (1 byte only `0x80`/`0xFF`,
  preserving adjacent `0x12`), `fuel_gear_limiter`, and `fuel_gear_softcut`
  (M32R `ld24` `+0x88` past `fuel_gear_limiter`). Verified disjoint from every
  `denso_lookup` descriptor and with M32R `ld24` xrefs across all 21 upstream
  dumps (including `DJE4SE*`/`DJF4SE*` L1+ at `0x78EA2`/`0x7434C`/`0x790C5`,
  where upstream `Common/main.vb` left `0` and stale `&H74374`).

| Group | `fuel_rpm_cut_0` | `ign_rpm_cut_0` | `fuel_cut_mode` | `fuel_gear_limiter` / `_softcut` |
| --- | --- | --- | --- | --- |
| B-King (`DJ47SE01/10/20`) | `0x74A7A` | `0x74358` | `0x74BC6` | `0x74BC9` / `0x74BCA` |
| GSX-R1000 K7 (`DJ0DSE04/11`) | `0x61356` | `0x60B14` | `0x6149E` | `0x614A1` / `0x614A2` |
| GSX-R1000 K7–K8 (`DJ0HSE01/50/51/70`) | `0x61372` | `0x60B2C` | `0x614BE` | `0x614C1` / `0x614C2` |
| GSX-R1000 K9–L1 (`DJB5SE01/10`) | `0x74DDE` | `0x74344` | `0x74F38` | `0x74F3B` / `0x74F3C` |
| GSX-R600/750 K8–L0 (`DJ55SE*`, `DJ64SE01`, `DJ65SE00`) | `0x74A92` | `0x74374` | `0x74BE4` | `0x74BE7` / `0x74BE8` |
| GSX-R600/750 L1+ (`DJE4SE*`, `DJF4SE*`) | `0x78EA2` | `0x7434C` | `0x790C5` | `0x790C8` / `0x790C9` |

All edited RPM limiters enforce inverse-RPM hysteresis ordering (larger raw =
lower RPM): `cut_0 > cut_1 >= cut_2 > cut_3`, `ign_0 > ign_1`, plus
`cut_4 > cut_5` and `neutral_off > neutral_on` on sibling IDs. Global limiter
enables (`cut + 2 = 0xFF`), limp-mode/secondary fuel thresholds (`fuel + 16..`),
clutch ignition thresholds (`ign + 4..`), emission toggles (`O2`, `PAIR`,
`EVAP`, `EXC`), `0x220C4` ABC opcode patch, and GSX-R fan bytes remain excluded.

## CLI & HTTP API

```bash
python -m guzzionboard suzuki-denso inspect "docs/STOCK ECU OPEN.bin" --text
python -m guzzionboard suzuki-denso verify "docs/STOCK ECU OPEN.bin"
python -m guzzionboard suzuki-denso export-xdf "docs/STOCK ECU OPEN.bin" --out /tmp/k8.xdf
python -m guzzionboard suzuki-denso build /path/to/stock.bin \
  --edits '[{"kind":"scale","map":"fuel_tps_gear_c1_ms0_a","pct":2.0}]' \
  --out /path/to/out.bin --manifest /path/to/out.json
```

Local server route: `POST /api/tools/suzuki-denso` with `action` in
`inspect`, `verify`, `preview`, `build`, or `export-xdf`. `build` requires
`confirm="BUILD RESEARCH SUZUKI DENSO BIN"`, `expected_source_sha256`, and
`expected_output_sha256`, writing an exclusive copy + JSON manifest under
`data_root()/research/suzuki-denso/`. The hosted browser demo returns HTTP `501`
(`demo_local_only`).
