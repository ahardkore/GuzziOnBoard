# Harley-Davidson Delphi CAN/J1850 & Centurion `.ori` (offline)

`guzzionboard/harley_delphi.py` and `guzzionboard/harley_delphi_tune.py` provide
an **offline-only** checksum verifier/repairer, TechnoResearch Centurion `.ori`
container decoder/repacker, raw calibration extractor, and bounded `BLK2` table
editor with TunerPro 1.60 `.xdf` export.

- **Status:** `flash_ready=false`, `hardware_tested=false`. No CAN, J1850, or
  serial transport is opened.
- **Privacy / provenance:** Verified against 8 external public Centurion `.ori`
  files from
  [aaronlumen/Performance-Harley-Davidson-Tuning@a3250e4](https://github.com/aaronlumen/Performance-Harley-Davidson-Tuning/tree/a3250e460e1781b8f594e1b400e5a05058d23534)
  (`GPL-3.0`, mirrored in `kaivyy/ApexECUVault@9fb8f2f5`). **No customer files,
  VINs, registration files, or firmware binaries are bundled.** The Centurion
  header VIN slot (`[0x66, 0x98)`), timestamps, raw header slots, `config_low`,
  and `config_mid` are never decoded, returned in JSON/text output, or logged.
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
| `raw-can-cal` | `163,840` (`0x28000`) | Raw CAN calibration, device `0x7D8000..0x7FFFFF` (matches `harley_memory.REGIONS["calibration"]`). |
| `raw-can-tune` | `16,384` (`0x4000`) | Standalone raw CAN `BLK2`, device `0x7F4000..0x7F7FFF` (matches `harley_memory.REGIONS["tune"]`). |
| `raw-j1850-cal` | `65,536` (`0x10000`) | Raw J1850 calibration, device `0xF0000..0xFFFFF`. |
| `raw-j1850-tune` | 2 KiB-aligned (`0x800..0x7800`) | Standalone raw J1850 `BLK2` starting at `0xF8000` (e.g. `0x1800` or `0x2000`). |

### Explicitly refused / excluded inputs

- Non-`Delphi` encrypted/newer `.ori` containers (e.g. `187,495`, `191,646`,
  `196,863` B).
- Partial/truncated CAN Centurion `.ori` dumps (e.g. `90,318`, `110,892` B).
- Early `65,904`-byte J1850 `.ori` files (`32772-01` / `BHB10503-000`, `0x10000`
  decoded payload with no `0x800` `config_low` prefix and a different layout at
  `0x7C00`).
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

## 3. External verification corpus (24/24 blocks, none bundled)

Customer filenames and VINs are omitted; samples are identified by SHA-256 and
internal `BLK2` calibration ID only.

| Format | `cal_version` | `BLK2` ID | `BLK1` | `BLK2` | `BLK0`/`BLK6` | File SHA-256 (prefix) | Editable |
|---|---:|---|---|---|---|---|---|
| `centurion-can-ori` | `617` (`0x0269`) | `41000184F` | `0x261A` | `0xF3A0` | `0xD5EF` | `f00d34452d964d85` | Yes |
| `centurion-can-ori` | `617` (`0x0269`) | `FP3:15T1031900` | `0x261A` | `0xF064` | `0xD5EF` | `3b9d94562e6d5092` | Yes |
| `centurion-can-ori` | `617` (`0x0269`) | `41000210C` | `0x261A` | `0xF2A9` | `0xD5EF` | `1f7fd10f9b9e88c1` | Yes |
| `centurion-can-ori` | `621` (`0x026D`) | `621SGH203-01` | `0xD17C` | `0xA044` | `0xD5EF` | `cf5ad92f81be9b65` | Yes |
| `centurion-can-ori` | `621` (`0x026D`) | `621SGH203-01` | `0xD17C` | `0xA044` | `0xD5EF` | `f58b3702755050c3` | Yes |
| `centurion-j1850-ori` | `141` | `34232-06` | `0x863C` (`@0x4000`) | `0x5B25` (`0x1800` B) | `0xF3C1` | `c048708c145e4576` | Checksum-only |
| `centurion-j1850-ori` | `127` | `127NG002-000` | `0x6A47` (`@0x4000`) | `0xB328` (`0x1800` B) | `0xF3C1` | `13bafd1702342cfc` | Checksum-only |
| `centurion-j1850-ori` | `9` | `34427-10C` | `0x0981` (`@0x0000`) | `0xA037` (`0x2000` B) | `0xF017` | `6f64ddd39d10da8e` | Checksum-only |

Between `41000184F` (stock), `41000210C` (Stage I, 72 B differing inside
`BLK2`), and `FP3:15T1031900` (1,024 B differing inside `BLK2`), `BLK1` outside
`BLK2` and `BLK0` are byte-identical (`0x261A` / `0xD5EF`), confirming `BLK1`
skips `BLK2`. The two `621SGH203-01` files carry identical `0x28000`
calibrations (`cal_sha256=ad7f092a2fa433d5...`) and differ only in header
timestamp and opaque `config_low` bytes.

## 4. Bounded editable maps (CAN `cal_version` 617 & 621 only)

Offsets are relative to `BLK2` start (`0x1C000` inside `raw-can-cal`, `0x0`
inside `raw-can-tune`). All multi-byte values are big-endian (`u16be`). Runtime
axis monotonicity and range guards are checked before allowing edits; any other
CAN `cal_version` and all J1850 files are checksum-only.

| Map | Shape / Type | Display unit & equation | `617` data (X / Y) | `621` data (X / Y) | Notes |
|---|---|---|---|---|---|
| `main_lambda` | `17×17` `u8` | `raw` (`X`) | `+0x080C` (`+0x07C8` / `+0x07EA`) | `+0x081C` (`+0x07D8` / `+0x07FA`) | MAP Q8 kPa × RPM; lower = richer (stock cruise ~210–223, WOT ~152). Exact lambda offset/slope unassumed. |
| `ve_front_tps` | `27×17` `u8` | `%` (`X * 0.5`) | `+0x0C97` (`+0x0C3F` / `+0x0C61`) | `+0x0CA7` (`+0x0C4F` / `+0x0C71`) | TPS Q8 % × RPM; 0–127.5% (0.5%/LSB). Edits take raw `u8` counts. |
| `ve_rear_tps` | `27×17` `u8` | `%` (`X * 0.5`) | `+0x0E62` (`+0x0C3F` / `+0x0C61`) | `+0x0E72` (`+0x0C4F` / `+0x0C71`) | TPS Q8 % × RPM; 0–127.5% (0.5%/LSB). |
| `spark_front` | `21×17` `u8` | `raw` (`X`) | `+0x1FD7` (`+0x1F8B` / `+0x1FAD`) | `+0x1FE8` (`+0x1F9C` / `+0x1FBE`) | MAP Q8 kPa × RPM; 0.25 deg/LSB observed from FP3 4-count steps; zero-degree offset kept unassumed. |
| `spark_rear` | `21×17` `u8` | `raw` (`X`) | `+0x213C` (`+0x1F8B` / `+0x1FAD`) | `+0x214D` (`+0x1F9C` / `+0x1FBE`) | Same axes/units as `spark_front`. |
| `rpm_limit_table` | `1×9` `u16be` | `RPM` (`X`) | `+0x2B40` (`+0x2B2E` raw) | `+0x2B53` (`+0x2B41` raw) | `5900` stock `617`, `6500` `41000210C`, `6400` `621SGH203-01`. Companion ramp table (`+0x2B64`/`+0x2B77`) untouched. |
| `rpm_limit_secondary` | `1×1` `u16be` | `RPM` (`X`) | `+0x2B91` | `+0x2BA4` | `5100` stock `617`, `5400` FP3, `5700` `41000210C` & `621`. Adjacent hysteresis words (`200`, `100`) untouched. |

### Edit guardrails

- `cell`: `±15%` (min `±4`) for `ve`/`lambda`, `±16` raw for `spark`, `±600 RPM`
  within `[3000, 7500]` for `rpm_limit`.
- `scale`: `ve`/`lambda` only, `±15%`.
- `offset`: `spark` only, `±16` raw (`±4.0°` at 0.25°/LSB).
- `set_all` (`rpm_limit_table`) / `set_scalar` (`rpm_limit_secondary`):
  `±600 RPM` within `[3000, 7500]`.
- Overlapping edits are rejected. Editing a Centurion `.ori` preserves its
  `0x170` header, `0x102` zero prefix, `config_low`, `config_mid`, and `0x00`
  page separators byte-for-byte verbatim.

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
