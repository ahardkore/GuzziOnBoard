# Harley-Davidson Delphi CAN/J1850 & Centurion `.ori` (offline)

`guzzionboard/harley_delphi.py` and `guzzionboard/harley_delphi_tune.py` provide
an **offline-only** checksum verifier/repairer, TechnoResearch Centurion `.ori`
container decoder/repacker, raw calibration extractor, and bounded `BLK2` table
editor with TunerPro 1.60 `.xdf` export.

- **Status:** `flash_ready=false`, `hardware_tested=false`. No CAN, J1850, or
  serial transport is opened.
- **Privacy / provenance:** Verified against 9 external public Centurion `.ori`
  files from
  [aaronlumen/Performance-Harley-Davidson-Tuning@a3250e4](https://github.com/aaronlumen/Performance-Harley-Davidson-Tuning/tree/a3250e460e1781b8f594e1b400e5a05058d23534)
  (`GPL-3.0`, mirrored in `kaivyy/ApexECUVault@9fb8f2f5`). **No customer files,
  VINs, registration files, or firmware binaries are bundled.** The Centurion
  header VIN slot (`[0x66, 0x98)`), timestamps, raw header slots, `config_low`
  (including the early J1850 EEPROM/RAM prefix `[0x0000, 0x7C00)` with its VIN
  slot at `[0x0928, 0x0939)`), and `config_mid` are never decoded, returned in
  JSON/text output, or logged, stay byte-identical on repack, and are stripped
  by `extract-raw`.
- **Generic XDF endpoints unchanged:** `/api/maps/*` continues to reject `.ori`
  and `Delphi`-header files via `_reject_centurion_container`. Use `extract-raw`
  first if you need a raw `.bin` calibration for external or XDF workflows.
- **Separate from Delphi MT05.2:** See
  [DELPHI_MT05_2_OFFLINE.md](DELPHI_MT05_2_OFFLINE.md) for the 256 KiB XC164CS
  MT05.2 family, and [HARLEY_TUNING.md](HARLEY_TUNING.md) for the existing
  workspace, Power Vision PVV editor, and live-read research notes.

## 1. Supported image formats

| Format ID | Size (bytes) | Layout |
|---|---|---|
| `centurion-can-ori` | `168,189` (`0x170 + 0x28F8D`) | Plaintext `0x170` header + XOR-`0x28` payload: `0x102` zero prefix + 652 × 256-byte pages interleaved with 651 `0x00` separators (8 `config_low` + 4 `config_mid` + 640 calibration pages = `0x28000` B). |
| `centurion-j1850-ori` | `67,952` (`0x170 + 0x10800`) | Plaintext `0x170` header + XOR-`0x28` payload: `0x800` `config_low` + `0x10000` calibration. |
| `centurion-j1850-early-ori` | `65,904` (`0x170 + 0x10000`) | Plaintext `0x170` header + XOR-`0x28` payload mapped to CPU12 `0x0400..0x103FF`: `0x7C00` opaque prefix (`0x0436` fill around EEPROM `[0x0900, 0x0C00)` incl. VIN slot `[0x0928, 0x0939)` and RAM/config `[0x0C00, 0x0D00)`) + `0x8000` 32 KiB MC68HC912 flash + `0x400` all-`0xFF` trailer. |
| `raw-can-cal` | `163,840` (`0x28000`) | Raw CAN calibration, device `0x7D8000..0x7FFFFF` (matches `harley_memory.REGIONS["calibration"]`). |
| `raw-can-tune` | `16,384` (`0x4000`) | Standalone raw CAN `BLK2`, device `0x7F4000..0x7F7FFF` (matches `harley_memory.REGIONS["tune"]`). |
| `raw-j1850-cal` | `65,536` (`0x10000`) | Raw J1850 calibration, device `0xF0000..0xFFFFF`. |
| `raw-j1850-tune` | 2 KiB-aligned (`0x800..0x7800`) | Standalone raw J1850 `BLK2` starting at `0xF8000` (e.g. `0x1800` or `0x2000`). |
| `raw-j1850-early` | `32,768` (`0x8000`) | Raw early 2001–2004 J1850 MC68HC912 flash bank `0x8000..0xFFFF` (header, EEPROM/VIN prefix, and `0xFF` trailer stripped; zero PII). |

### Explicitly refused / excluded inputs

- Non-`Delphi` encrypted/newer `.ori` containers (e.g. `187,495`, `191,646`,
  `196,863` B).
- Partial/truncated CAN Centurion `.ori` dumps (e.g. `90,318`, `110,892` B).
- Any `.ori` whose header does not begin with `Delphi\x00` or `Delphi `, whose
  `[0x9C, 0x170)` padding is not all `0xFF`, whose `<ff` format version at
  `0x24` is not `3.0`, or whose CAN prefix/page separators are non-zero.
- Any 2017+ Milwaukee-Eight (M8) or Revolution Max image (unexamined) and any
  file whose block headers, magic, or `0x55` tail sentinels do not match.

## 2. Checksum algorithm (`harley_delphi`)

Every calibration block begins with a big-endian 16-bit unsigned two's-complement
byte sum:

```text
stored_u16be = u16be(block[0:2])
computed     = (-sum(included_bytes)) & 0xFFFF
valid        = (stored_u16be == computed)
```

- **CAN (`0x7D8000..0x7FFFFF`):**
  - Header fields: `cs (u16be) +0`, `id (u16be) +2`, `start (u32be) +4`,
    `end (u32be) +8` (inclusive), 4-byte magic `+0x0C` (starts with `23 E1`,
    identical across all 3 blocks), `cal_version (u16be) +0x10`,
    `diag_id (u16be) +0x12` (`0x07E0`).
  - `BLK1` (`0x00000`, `0x7D8000..0x7FF7FF`, flags `01 02 03 04`, tail `0x55`):
    **excludes** the nested `BLK2` slice `[0x1C000, 0x20000)`.
  - `BLK2` (`0x1C000`, `0x7F4000..0x7F7FFF`, flags `01 01 01 01` or printable
    4-byte tag such as `FP3:`, tail `0x55`): calibration/tune block.
  - `BLK0` (`0x27800`, `0x7FF800..0x7FFFFF`): **read-only** end-of-flash
    vector/trailer block.
- **J1850 (`0xF0000..0xFFFFF`):**
  - Header fields: `cs (u16be) +0`, `id (u16be) +2`, 4-byte flags/magic `+4`,
    `cal_version (u8) +8`, `start (u32be) +10`, `end (u32be) +14` (inclusive).
  - `BLK1` (either `0x0000` `0xF0000..0xFF7FF`, or `0x4000` `0xF4000..0xFF7FF`
    with `[0x0000, 0x4000)` all `0xFF`; flags `01 02 03 04`, magic prefix
    `23 E1` at `+0x12`, tail `0x55`): **excludes** the nested `BLK2` range.
  - `BLK2` (`0x8000`, `0xF8000..0xF97FF` or `0xF9FFF`, flags `01 01 01 01`,
    12-byte ASCII part ID at `+0x12`, tail `0x55`).
  - `BLK6` (`0xF800`, `0xFF800..0xFFFFF`, matching 4-byte magic at `+4`):
    **read-only** end-of-flash vector/trailer block.
- **Early J1850 MC68HC912 (`0x8000..0xFFFF`, `32772-01`):**
  - Uses a **positive** (non-negated) big-endian 16-bit byte sum stored at
    offset `+1` (`0x7D71` inside a `65,904` B `.ori`):
    ```text
    stored_u16be = u16be(flash[1:3])
    computed     = sum(flash[3:0x8000]) & 0xFFFF
    valid        = (stored_u16be == computed)
    ```
  - Header fields: `id (u8) +0 == 0x02`, `cs (u16be) +1`, flags `01 02 03 04`
    `+3..+6`, `cal_version (u8) +7` (`0x69` = `105`), duplicated 12-byte ASCII
    `cal_id` at `+8..+0x13` and `+0x14..+0x1F`. Boot sentinel `0x55` at
    `0x77FF` (`CPU 0xF7FF`), matching 4-byte boot magic at `0x77FB..0x77FE` and
    `0x7801..0x7804` (`0x7800 == 0x01`), and reset vector at `0x7FFE` (`CPU
    0xFFFE`).
  - Independently confirmed in the ECU's own CPU12 background ROM routine at
    `CPU 0xF62F..0xF66B` (`ADDB 1,X-; ADCA #0` from `0xFFFF` down to `0x8003`,
    64 B/tick, `CPD $8001`; the adjacent loop at `0xF66C..0xF68B` sums RAM
    `$0383..$03A2` only). Generic `proposals()` diffs are restricted to
    calibration `[0x0020, 0x1600)`; firmware code, boot markers, and interrupt
    vectors `[0x1600, 0x8000)` stay read-only.

## 3. External verification corpus (25/25 blocks, none bundled)

Customer filenames and VINs are omitted; samples are identified by SHA-256 and
internal `BLK2` calibration ID only.

| Format | `cal_version` | `BLK2` ID | `BLK1` | `BLK2` | `BLK0`/`BLK6` | File SHA-256 (prefix) | Editable |
|---|---:|---|---|---|---|---|---|
| `centurion-can-ori` | `617` (`0x0269`) | `41000184F` | `0x261A` | `0xF3A0` | `0xD5EF` | `f00d34452d964d85` | Yes |
| `centurion-can-ori` | `617` (`0x0269`) | `FP3:15T1031900` | `0x261A` | `0xF064` | `0xD5EF` | `3b9d94562e6d5092` | Yes |
| `centurion-can-ori` | `617` (`0x0269`) | `41000210C` | `0x261A` | `0xF2A9` | `0xD5EF` | `1f7fd10f9b9e88c1` | Yes |
| `centurion-can-ori` | `621` (`0x026D`) | `621SGH203-01` | `0xD17C` | `0xA044` | `0xD5EF` | `cf5ad92f81be9b65` | Yes |
| `centurion-can-ori` | `621` (`0x026D`) | `621SGH203-01` | `0xD17C` | `0xA044` | `0xD5EF` | `f58b3702755050c3` | Yes |
| `centurion-j1850-ori` | `141` | `34232-06` | `0x863C` (`@0x4000`) | `0x5B25` (`0x1800` B) | `0xF3C1` | `c048708c145e4576` | Yes (7 maps, 1 sample) |
| `centurion-j1850-ori` | `127` | `127NG002-000` | `0x6A47` (`@0x4000`) | `0xB328` (`0x1800` B) | `0xF3C1` | `13bafd1702342cfc` | Yes (5 maps, 1 sample) |
| `centurion-j1850-ori` | `9` | `34427-10C` | `0x0981` (`@0x0000`) | `0xA037` (`0x2000` B) | `0xF017` | `6f64ddd39d10da8e` | Yes (7 maps, 1 sample) |
| `centurion-j1850-early-ori` | `105` (`0x69`) | `BHB10503-000` | — | `0x41FB` (`+sum8 @0x7D71`, `0x8000` B) | — | `5cdbdc37fd579436` | Yes (7 maps, 1 sample + CPU12 ROM) |

Between `41000184F` (stock), `41000210C` (Stage I, 72 B differing inside
`BLK2`), and `FP3:15T1031900` (1,024 B differing inside `BLK2`), `BLK1` outside
`BLK2` and `BLK0` are byte-identical (`0x261A` / `0xD5EF`), confirming `BLK1`
skips `BLK2`. The two `621SGH203-01` files carry identical `0x28000`
calibrations (`cal_sha256=ad7f092a2fa433d5...`) and differ only in header
timestamp and opaque `config_low` bytes.

## 4. Bounded editable maps

Offsets are relative to `BLK2` start (`0x1C000` inside `raw-can-cal`, `0x8000`
inside `raw-j1850-cal`, `0x0` inside standalone `raw-*-tune`). All multi-byte
values are big-endian (`u16be`). Runtime `BLK2`-size, `BLK1`/`BLK2` version
match, axis monotonicity/range, and (where present) anchor checks are enforced
before allowing edits; any unregistered CAN or J1850 `cal_version` stays
checksum-only.

### 4.1 CAN `cal_version` 617 & 621

| Map | Shape / Type | Display unit & equation | `617` data (X / Y) | `621` data (X / Y) | Notes |
|---|---|---|---|---|---|
| `main_lambda` | `17×17` `u8` | `raw` (`X`) | `+0x080C` (`+0x07C8` / `+0x07EA`) | `+0x081C` (`+0x07D8` / `+0x07FA`) | MAP Q8 kPa × RPM; lower = richer (stock cruise ~210–223, WOT ~152). Exact lambda offset/slope unassumed. |
| `ve_front_tps` | `27×17` `u8` | `%` (`X * 0.5`) | `+0x0C97` (`+0x0C3F` / `+0x0C61`) | `+0x0CA7` (`+0x0C4F` / `+0x0C71`) | TPS Q8 % × RPM; 0–127.5% (0.5%/LSB). Edits take raw `u8` counts. |
| `ve_rear_tps` | `27×17` `u8` | `%` (`X * 0.5`) | `+0x0E62` (`+0x0C3F` / `+0x0C61`) | `+0x0E72` (`+0x0C4F` / `+0x0C71`) | TPS Q8 % × RPM; 0–127.5% (0.5%/LSB). |
| `spark_front` | `21×17` `u8` | `raw` (`X`) | `+0x1FD7` (`+0x1F8B` / `+0x1FAD`) | `+0x1FE8` (`+0x1F9C` / `+0x1FBE`) | MAP Q8 kPa × RPM; 0.25 deg/LSB observed from FP3 4-count steps; zero-degree offset kept unassumed. |
| `spark_rear` | `21×17` `u8` | `raw` (`X`) | `+0x213C` (`+0x1F8B` / `+0x1FAD`) | `+0x214D` (`+0x1F9C` / `+0x1FBE`) | Same axes/units as `spark_front`. |
| `rpm_limit_table` | `1×9` `u16be` | `RPM` (`X`) | `+0x2B40` (`+0x2B2E` raw) | `+0x2B53` (`+0x2B41` raw) | `5900` stock `617`, `6500` `41000210C`, `6400` `621SGH203-01`. Companion ramp table (`+0x2B64`/`+0x2B77`) untouched. |
| `rpm_limit_secondary` | `1×1` `u16be` | `RPM` (`X`) | `+0x2B91` | `+0x2BA4` | `5100` stock `617`, `5400` FP3, `5700` `41000210C` & `621`. Adjacent hysteresis words (`200`, `100`) untouched. |

### 4.2 J1850 `cal_version` 9, 127 & 141 (single-sample verified)

Each J1850 profile was derived from **one** external public `.ori` file in §3
and corroborated by shared structural boundaries across the three J1850 files
and CAN `617` (the scalar block immediately after `ve_rear`, the `5×5`
knock-limit table immediately after `spark_rear`, the shared trailer bytes
immediately after the `17×17` fuel table, and the 27-byte bit-identical
rev-limit/flag struct between `cal_version` `9` `+0x0BAF..+0x0BC9` and CAN `617`
`+0x2B76..+0x2B90`). Unlike CAN (which stores Q8 `u16be` load axes), J1850 load
X-axes are `u8` and stay `raw` (`X`) without assuming exact sensor calibration:
- **MAP `u8`** (observed `0..243`): matches 1-bar Delphi breakpoints at roughly
  `10 + X / 2.7` kPa (`10..100` kPa).
- **TPS `u8`** (observed `0..220`): matches CAN Q8 TPS breakpoints at `X / 2.2`
  % (`0..100` %).

| `cal_version` (`BLK2` len) | Map | Shape / Type | Unit (`eq`) | Data (X / Y) | Notes |
|---|---|---|---:|---|---|
| `9` (`0x2000`, `34427-10C`) | `main_lambda` | `17×17` `u8` | `raw` (`X`) | `+0x0C92` (`+0x0C5F` / `+0x0C70`) | MAP `u8` × RPM (`750..6500`); lower = richer (`213..216` cruise, `140` WOT, matching CAN `617`/`621`). Companion `[210, 210, 210]` at `+0x0DB3` untouched. |
| `9` (`0x2000`) | `ve_front_map` / `ve_rear_map` | `27×17` `u8` | `%` (`X * 0.5`) | `+0x01DB` / `+0x03A6` (`+0x0194` / `+0x01A5`) | **MAP-indexed** VE (raw `0..243`) × RPM (`750..7500`); observed `142..182` / `147..193`. |
| `9` (`0x2000`) | `spark_front` / `spark_rear` | `21×17` `u8` | `raw` (`X`) | `+0x05C6` / `+0x072B` (`+0x058B` / `+0x059C`) | MAP `u8` × RPM (`750..8000`); observed `20..196` (`0.25°/LSB`, zero offset unassumed). |
| `9` (`0x2000`) | `rpm_limit_table` | `1×9` `u16be` | `RPM` (`X`) | `+0x0B79` (`+0x0B67` `u16be`) | Axis `0..256` step 32; observed `6400`. Companion ramp `+0x0B9D` (`3500..5100`) untouched. |
| `9` (`0x2000`) | `rpm_limit_secondary` | `1×1` `u16be` | `RPM` (`X`) | `+0x0BCA` | Observed `5700` (`+0x51` after `rpm_limit_table`, same as CAN `617`/`621`). Hysteresis `(200, 50)` at `+0x0BCC` checked (`10..1000`) and untouched. |
| `141` (`0x1800`, `34232-06`) | `main_afr` | `17×17` `u8` | `raw` (`X`) | `+0x0ADE` (`+0x0AAB` / `+0x0ABC`) | MAP `u8` × RPM (`750..6000`); lower = richer (`145` cruise, `125` WOT, consistent with `0.1 AFR/LSB`; slope/offset unassumed). |
| `141` (`0x1800`) | `ve_front_tps` / `ve_rear_tps` | `27×17` `u8` | `%` (`X * 0.5`) | `+0x01AE` / `+0x0379` (`+0x0167` / `+0x0178`) | **TPS-indexed** VE (raw `0..220`) × RPM (`500..6500`); observed `120..228` / `120..232`. |
| `141` (`0x1800`) | `spark_front` / `spark_rear` | `17×17` `u8` | `raw` (`X`) | `+0x05B2` / `+0x06D3` (`+0x057F` / `+0x0590`) | MAP `u8` × RPM (`750..6000`); observed `64..196` / `56..196`. |
| `141` (`0x1800`) | `rpm_limit_table` | `1×9` `u16be` | `RPM` (`X`) | `+0x0A21` (labels `0..8`) | Observed `6200`; no inline X axis. Anchored after 7-word strictly decreasing table at `+0x0A13`; 5 trailing zero words at `+0x0A33` untouched. |
| `141` (`0x1800`) | `rpm_limit_secondary` | `1×1` `u16be` | `RPM` (`X`) | `+0x0A41` | Observed `6200` after hysteresis `(200, 100)` at `+0x0A3D` (checked `10..1000`, untouched) and before `0x80C6`. |
| `127` (`0x1800`, `127NG002-000`) | `main_fuel_ratio` | `17×17` `u8` | `raw` (`X`) | `+0x0B10` (`+0x0ADD` / `+0x0AEE`) | MAP `u8` × RPM (`1200..11000`). **Inverted polarity vs `141`/`9`/CAN:** higher raw correlates with richer/high-load cells (`131..144` low/mid-RPM, `146..165` high-RPM, `187` on padded trailing `243` cols; consistent with `~128`-scaled equivalence ratio `~14.6*128/X`, formula unassumed). |
| `127` (`0x1800`) | `ve_front_tps` / `ve_rear_tps` | `31×17` `u8` | `%` (`X * 0.5`) | `+0x01AE` / `+0x03BD` (`+0x015F` / `+0x0170`) | **TPS-indexed** VE (raw `0..220`) × RPM (`1000..11000`); observed `104..255` / `106..255`. |
| `127` (`0x1800`) | `spark_front` / `spark_rear` | `17×17` `u8` | `raw` (`X`) | `+0x0639` / `+0x075A` (`+0x0606` / `+0x0617`) | MAP `u8` × RPM (`1000..11000`); observed `16..216` / `16..216`. |

On `cal_version` `127` (VRSC / V-Rod), the 8-word `u16be` rev-limit candidate at
`BLK2+0x0A78` (`9100, 8800, 12000, 12000, 9200, 8900, 12000, 12000`, immediately
before the `0x80C6` marker) is **excluded** (neither `rpm_limit_table` nor
`rpm_limit_secondary` is exposed, so `set_all`/`set_scalar` fail closed) until
a second `cal_version` `127` sample or firmware disassembly confirms cut/resume
pair semantics.

### 4.3 Early J1850 `cal_version` 105 (single-sample + CPU12 ROM verified)

Verified on `BHB10503-000` (2001–2004 Big Twin EFI Softail/Touring, ECM
`32772-01` per Harley-Davidson Service Bulletin M-1121A, `MC68HC912B32` 32 KiB
flash `0x8000..0xFFFF`, extracted 32 KiB SHA-256 `f460854079ef164c...`). Every
2D map is referenced by a CPU12 `LDY #desc; JSR $B54E` inline 8-byte descriptor
`(z_ptr, ny, y_ptr, nx, x_ptr)` (`file_off = cpu_addr - 0x8000`), and all five
descriptors plus the three preceding load-axis selector bytes (`+0x0172=0x00`,
`+0x0629=0x01`, `+0x0B16=0x01`), the 7-word strictly decreasing pre-rev-limit
anchor (`+0x0A9C`), 5 zero words (`+0x0AAA`), and `0x80C6` marker (`+0x0AC4`)
are checked at runtime before editing is permitted.

| Map | Shape / Type | Unit (`eq`) | Data (X / Y) | CPU12 descriptor / notes |
|---|---|---|---:|---|
| `main_fuel_ratio` | `17×17` `u8` | `raw` (`X`) | `+0x0B52` (`+0x0B1F` / `+0x0B30`) | `CPU 0x8B17` (`LDY@0xC568`); MAP `u8` × RPM (`750..7000`). Inverted polarity matching `cal_version` `127` (`130..143` active, `150..153` on duplicate trailing `243` cols `12..16`). |
| `ve_front_tps` / `ve_rear_tps` | `31×17` `u8` | `%` (`X * 0.5`) | `+0x01CA` / `+0x03E1` (`+0x017B` / `+0x018C`) | `CPU 0x8173` / `0x83D9` (`LDY@0xCC38`/`0xCC3E`, cylinder selected via `$A8 bit 3`). TPS `u8` × RPM (`750..7000`). Active `19×13` subgrid is `118..255` / `135..252`; rows `19..30` (repeated `7000` RPM) and cols `13..16` (repeated `220` TPS) are `0` and skipped by `CPU 0xB54E` (which walks backwards over duplicate clamped axis entries). |
| `spark_front` / `spark_rear` | `17×17` `u8` | `raw` (`X`) | `+0x0665` / `+0x078E` (`+0x0632` / `+0x0643`) | `CPU 0x862A` / `0x8786` (`LDY@0xE1E3`/`0xE1F1`); MAP `u8` × RPM (`750..7000`); `16..196` (`0.25°/LSB`, zero offset unassumed). |
| `rpm_limit_front` | `1×2` `u16be` | `RPM` (`X`) | `+0x0AB4` (`cut`, `resume`) | `CPU 0x8AB4` (`LDY@0xC1F4`, `$A8 bit 0` checked at `0xC0C4` on the `ve_front_tps` cylinder); observed `[6500, 6400]`. Adjacent high-mode words `[8000, 8000]` at `+0x0AB8` untouched. |
| `rpm_limit_rear` | `1×2` `u16be` | `RPM` (`X`) | `+0x0ABC` (`cut`, `resume`) | `CPU 0x8ABC` (`LDY@0xC203`, `$A9 bit 0` checked at `0xC0A2` on the `ve_rear_tps` cylinder); observed `[6700, 6600]`. Adjacent high-mode words `[8000, 8000]` at `+0x0AC0` untouched. |

Edit `rpm_limit_front` and `rpm_limit_rear` via `kind="cell"` (`set_all` and
`set_scalar` fail closed so distinct `cut` and `resume` values are never
flattened); `cut >= resume` is enforced both on verification and post-edit.

### Edit guardrails

- `cell`: `±15%` (min `±4`) for `ve`/`lambda` (incl. `main_afr` and
  `main_fuel_ratio`), `±16` raw for `spark`, `±600 RPM` within `[3000, 7500]`
  for `rpm_limit`.
- `scale`: `ve`/`lambda` only, `±15%` (scales raw `u8` counts; note `105` and
  `127` `main_fuel_ratio` increase raw count toward richer cells).
- `offset`: `spark` only, `±16` raw (`±4.0°` at 0.25°/LSB).
- `set_all` (`rpm_limit_table`) / `set_scalar` (`rpm_limit_secondary`):
  `±600 RPM` within `[3000, 7500]` (refused on `cal_version` `105` and `127`).
- Overlapping edits are rejected. Editing a Centurion `.ori` preserves its
  `0x170` header, `config_low` (`0x800` on 2005+ J1850/CAN; `0x7C00` incl.
  EEPROM/VIN on early J1850), and `config_mid` (`0x400` + `0x102` zero prefix +
  `0x00` page separators on CAN; `0x400` `0xFF` trailer on early J1850)
  byte-for-byte verbatim. `export-xdf` emits TunerPro 1.60 `.xdf` targeting the
  raw unpacked calibration (160 KiB CAN / 64 KiB J1850 / 32 KiB early J1850
  flash) or standalone `BLK2` tune (with 8-bit embedded X-axes for J1850 load
  tables).

## 5. CLI & API

```bash
python -m guzzionboard harley-delphi inspect /abs/path/file.ori --text
python -m guzzionboard harley-delphi verify /abs/path/file.ori
python -m guzzionboard harley-delphi extract-raw /abs/path/file.ori --out /abs/path/raw_cal.bin
python -m guzzionboard harley-delphi build /abs/path/file.ori --edits '[{"kind":"set_scalar","rpm":5400}]' --out /abs/path/edited.ori
python -m guzzionboard harley-delphi export-xdf /abs/path/raw_cal.bin --out /abs/path/cal.xdf
```

HTTP endpoint (local workstation only; returns `501` in the hosted demo):
`POST /api/tools/harley-delphi` with `action` in `inspect`, `verify`, `preview`,
`build` (requires `confirm="BUILD RESEARCH HARLEY DELPHI IMAGE"`,
`expected_source_sha256`, `expected_output_sha256`), `extract-raw` (requires
`confirm="EXTRACT RESEARCH HARLEY DELPHI RAW"`), or `export-xdf`. Outputs are
written atomically (`0600`, no overwrite) under
`data_root()/research/harley-delphi/`.
