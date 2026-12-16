# Continental M3C (250/300 TPI, 2020–2023) Offline Editor

Gated, offline-only inspection, verification, bounded calibration editing, and
TunerPro 1.60 XDF export for 256 KiB (`0x40000`) MC9S12XET256 P-Flash `.bin`
dumps from 2020–2023 KTM, Husqvarna, and GasGas 250 and 300 TPI two-strokes.

* **Modules:** `guzzionboard/m3c_tpi.py`, `guzzionboard/m3c_tpi_tune.py`
* **Checksum family:** reuses `continental_m3c` (`guzzionboard/ecu_image_checksums.py`)
* **CLI:** `python -m guzzionboard m3c-tpi {inspect,verify,build,export-xdf}`
* **HTTP API:** `POST /api/tools/m3c-tpi` (local workstation only; `501 demo_local_only` in hosted demo)
* **Hardware status:** `flash_ready = false`, `hardware_tested = false` (no J2534/CAN flashing; no physical ECU has been flashed by this project).

## Four-layer edit gate

Every edit or XDF export is refused unchanged unless all four layers pass:

1. **Exact size and calibration ID:** `262,144` bytes (`0x40000`) with a 14-byte ASCII `BIN_CAL_ID` at `0x68F0..0x68FE` matching one of the 8 verified IDs below.
2. **Exact program CRC at `0x0004`:** `0x5196` for `Sw2020`, `0xD52F` for `Sw2021Plus`.
3. **CRC-16/MODBUS descriptors:** every `FFFFFFFF`-prefixed banked descriptor verifies via `verify_continental_m3c`, including the descriptor at `0x0004` (a warning is emitted if the count differs from the normal 4).
4. **Monotonic axes:** all 5 editable maps have non-decreasing RPM and load axes with a non-zero span.

| Calibration ID | Software | `APP_CRC` (`0x0004`) | Stock 5-map fingerprint | Factory fan / rev / cold oil |
| --- | --- | --- | --- | --- |
| `KM557EU2025001` | `Sw2020` | `0x5196` | `0x98F010E5` | 85/90/90 °C, 11000 RPM, off |
| `KM557EU2025002` | `Sw2020` | `0x5196` | `0x98F010E5` | 85/90/90 °C, 11000 RPM, off |
| `KM557EU2125101` | `Sw2021Plus` | `0xD52F` | `0x98F010E5` | 85/90/90 °C, 11000 RPM, off |
| `KM557EU2125102` | `Sw2021Plus` | `0xD52F` | `0x98F010E5` | 85/90/90 °C, 11000 RPM, <10 °C |
| `KM557EU2125103` | `Sw2021Plus` | `0xD52F` | `0x98F0F83F` | 85/90/90 °C, 11000 RPM, <10 °C |
| `KM557EU2125104` | `Sw2021Plus` | `0xD52F` | `0x98F0F83F` | 85/90/90 °C, 10500 RPM, <10 °C |
| `KM555EU2125101` | `Sw2021Plus` | `0xD52F` | `0xB3DEEC28` | 85/90/90 °C, 11000 RPM, off |
| `KM555EU2125103` | `Sw2021Plus` | `0xD52F` | `0xB3DE6A8B` | 85/90/90 °C, 11000 RPM, <10 °C |

`inspect` compares the 32-bit split CRC-16/MODBUS fingerprint (`0xFFFF` / `0x1D0F`) of the concatenated 5 maps (2,016 bytes) against `STOCK_MAP_FINGERPRINTS` (`stock_maps_match`) to help avoid stacking a tune onto an already-modified file. Read-only `file_info` also reports fan temperatures (`0xAE19..0xAE1B`), minimum rev limit (`0xAD83`, `0xAD87`, `0xAD9C`, `0xADAE`), cold-start oil (`0xADF1..0xADF3`), and the 4-slot inverted-pair engine-minutes counter (`0x3A04E`, `0x3A836`, `0x3B04E`, `0x3B836`).

## Five editable maps (all below `0xAE62`)

`Sw2020` and `Sw2021Plus` definitions are kept in separate registries (`MAPS_BY_SOFTWARE`). All five verified maps end at `0xA527`, below the `0xAE62` 1-byte shift between 2020 and 2021+ calibrations.

| Map | Offset | Shape | Type | Axes | Scaling |
| --- | --- | --- | --- | --- | --- |
| `fuel_1` | `0x8410` | `18 × 20` (RPM × TPS) | `u8` | RPM `0x6E25`, TPS `0x6F39` | `lambda = raw / 256 + 0.5`; `+p%` divides lambda by `1 + p/100` |
| `fuel_2` | `0x8578` | `18 × 20` (RPM × TPS) | `u8` | RPM `0x6E25`, TPS `0x6F39` | Same as `fuel_1` |
| `ignition_1` | `0x7AA5` | `30 × 20` (RPM × Air) | `u8` | RPM `0x6D85`, Air `0x6CED` | `deg = raw * 0.46875 - 30` |
| `ignition_2` | `0x7CFD` | `30 × 20` (RPM × Air) | `u8` | RPM `0x6D85`, Air `0x6CED` | Same as `ignition_1` |
| `oil` | `0xA4C8` | `6 × 8` (Air × RPM) | `u16be` | Air `0x6AD5`, RPM `0x6B19` (`×64`) | `cc/h` direct |

### Two-stroke adjustment limits

Out-of-range edits are rejected rather than silently clamped (`--limit-range standard` by default; `expert` is opt-in):

* **Fuel (%):** `-10` to `+30` (standard), `-14` to `+30` (expert).
* **Oil (%):** `-10` to `+140` (standard), `-28` to `+200` (expert).
* **Ignition (°):** `-26` retard; piecewise-linear RPM advance ceiling peaking at `+14°` (5500–7000 RPM) and tapering to `+3°` (≥9250 RPM) in standard mode, or `+21°` (6000–7000 RPM) tapering to `+3°` (≥9250 RPM) in expert mode.
* **Edit kinds:** `overlay` (5×6 `[load][rpm]` bilinear grid for fuel/ignition; 6×8 direct for oil), `detailed` (full map-sized `[load][rpm]` delta grid with adjacent-cell spike warnings at `>5%` fuel/oil and `>4°` ignition), and `cell` (native `[row][col]` raw byte/word edit, checked against the same delta limits).
* **Post-edit guard:** repairs `continental_m3c` CRC-16/MODBUS descriptors and refuses any change that alters the program CRC at `0x0004` or any byte outside the edited maps and 2-byte checksum fields.

## CLI examples

```bash
python -m guzzionboard m3c-tpi inspect /path/to/stock.bin --text
python -m guzzionboard m3c-tpi verify /path/to/stock.bin
python -m guzzionboard m3c-tpi build /path/to/stock.bin \
  --edits '[{"kind":"cell","map":"oil","row":2,"col":3,"raw":220}]' \
  --out /path/to/edited.bin --manifest /path/to/edited.json
python -m guzzionboard m3c-tpi export-xdf /path/to/stock.bin --out /path/to/m3c.xdf
```

HTTP `POST /api/tools/m3c-tpi` supports `action` values `inspect`, `verify`, `preview`, `build`, and `export-xdf`. `build` requires `confirm="BUILD RESEARCH M3C TPI BIN"`, `expected_source_sha256`, and `expected_output_sha256`, and writes an exclusive `0600` `.bin` and JSON manifest under `data_root()/research/m3c-tpi/`.

## Provenance and not claimed

* **Source:** clean-room reimplementation of map/axis offsets, scaling, calibration IDs, program CRCs, stock fingerprints, factory scalar values, and safety bounds from `hardlinetek/OpenM3C` commit `9d175f6565b79bdfdb4e3ec89f118fa3d2ad8be1` (`crates/m3c-core/src/{lib,maps,checksum}.rs`).
* **License note:** `hardlinetek/OpenM3C` declares no license and is consulted under this repository's standing license policy (see [EXTERNAL_MOTORCYCLE_RESEARCH.md](EXTERNAL_MOTORCYCLE_RESEARCH.md)). No Rust source code, firmware upload blobs (`blocks.rs`), or flashing routines are copied.
* **Not claimed / excluded:** no J2534/CAN flashing; the static per-ECU seed/key at `0x3FE58..0x3FE5F` is never read; no real 256 KiB binary is bundled (verified with synthetic images); 150 TPI, 2018–2019, and Ducati M3C dumps are refused; inferred scalars above `0xAE62`, airflow maps (`0x8A76`, `0x9000`), retard map (`0x9DD8`), cycle-skip maps, and boot pages (`0x38000..0x40000`) are never edited.
