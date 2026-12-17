# VOTOL EM-Series Offline `.ini` Parameter Editor

Clean-room, zero-dependency offline verifier, inspector, differ, and bounded
byte-preserving editor for VOTOL / SiAECOSYS EM-series (`EM-30S`, `EM-50`,
`EM-100`, `EM-150`, `EM-200`) 119-line `.ini` parameter backups exported by the
official `EM_V60` / `LD-EM-V3` desktop software:

- **CLI:** `python -m guzzionboard votol-ini {inspect|verify|diff|build}`
- **HTTP API (local only):** `POST /api/tools/votol-ini` (`501 demo_local_only` in the hosted demo)
- **Status:** `flash_ready = false`, `hardware_tested = false` (offline file tool only; no serial or CAN port opened).
- **Upstream provenance:** Clean-room implementation from:
  - `Musabbarel/votol-studio@7169fee2d1542068c7bc9a5909a70533eb6cc560`
    (`GPL-3.0`, [LICENSES/VotolStudio-GPL-3.0.txt](../LICENSES/VotolStudio-GPL-3.0.txt)) —
    7 × 17-byte page layout, `.ini` signed-`int8` text encoding, `EM_V60`
    float32 rounding formulas, 24-byte XOR framing, schema bounds, and fault
    bitmask (verified upstream byte-for-byte against `EM_V60`).
  - `bananu7/votol` (cross-check only; no license declared, no code copied) —
    independent telemetry frame cross-check against a real captured `0xC0 0x14`
    24-byte response frame.
- **Nothing proprietary bundled:** No official software, firmware, or upstream
  `.ini` captures are shipped.

## 1. File format (119 signed `int8` lines = 7 × 17 bytes)

- Plain-text ASCII/UTF-8 (optional BOM tolerated on read) containing **exactly
  119** non-empty lines, each a decimal integer in `[-128, 127]`, representing
  pages 1 through 7 concatenated (17 bytes per page, `\r\n` line endings on
  write).
- **No in-file checksum:** The `.ini` file itself has no checksum.
- **Byte-preserving edits:** Only the exact bytes/bits belonging to explicitly
  edited fields are mutated in the `7 × 17` raw buffers. Every untouched byte
  and reserved bit — including `vol_cal`, `cur_cal`, `sw_version`, `hw_version`,
  all 16 GPIO ports (pages 5–6), the CAN configuration byte (page 6 byte 16),
  and unedited voltage/throttle bytes — remains bit-for-bit identical.
- **EM_V60 quantization:** Voltage fields (`over_voltage`, `soft_under_voltage`,
  `under_voltage`, `under_voltage_variation`), throttle voltages (page 7 bytes
  0–3), and `moving_assist_ratio` follow the single-precision `float32` /
  fixed-point formulas from `EM_V60`. Edit previews report both `old_raw` /
  `new_raw` and decoded `old_value` / `new_value` so quantized readbacks are
  visible before saving.

## 2. Offline 24-byte `EM_V60` wire-frame helpers

`guzzionboard.votol_ini` provides offline framing helpers (no serial/CAN I/O):

- `frame_checksum` / `verify_frame`: 24-byte frames starting with `0xC9` (host)
  or `0xC0` (controller), length byte `0x14`, byte 22 equal to XOR of bytes
  `0..21`, and trailer `0x0D`.
- `encode_page_frame(page, payload)`: builds a 24-byte host-to-controller page
  write packet (`'P'`, page `1..7`, 17-byte payload); `build` / `preview`
  include encoded frames for every changed page.
- `decode_telemetry_frame(frame)`: decodes `YB`/`E1`/`E2` `0xC0 0x14` telemetry
  packets (voltage, current, 32-bit fault bitmask, RPM, controller/motor
  temperatures, gear, state). Byte 20 bits 2..7 are decoded with `EM_V60`'s
  active-low polarity alongside the raw `status_flags_byte` and a note that some
  community docs invert those bits on other controller variants.

## 3. Safety guards & edit bounds

- **77 named fields** (plus 16 decoded read-only GPIO ports and CAN config byte
  via `--ports` / `include_ports: true`): **55 editable** (`comfort`, `caution`,
  `high`) and **22 read-only**.
- **Read-only hardware/wiring/calibration fields:** `model_code`,
  `battery_voltage_idx`, `brand`, `vol_cal`, `cur_cal`, `sw_version`,
  `hw_version`, `secure_boot`, `switch_3speed`, `motor_type_v`,
  `hall_shift_angle`, `direction_rev`, `exchange_hall`, `exchange_phase`,
  `pole_pairs`, `speedometer_hall`, `double_voltage`, `double_voltage_high`,
  and expert motor parameters (`motor_r`, `motor_l`, `motor_psi`, `motor_sf`),
  plus all 16 GPIO ports and the CAN byte.
- **Cross-field invariants:** Enforces voltage ordering (`under <= soft_under < over`,
  `under + variation < over`), throttle ordering (`low_protect <= start < end <= high_protect`),
  monotonic gear speed and current ratios, `start_phase_current <= phase_current`,
  and monotonic motor temperature limits (`initial <= over <= max`).
- **Optional factory baseline (`--factory` / `factory_path`):** Checks
  `model_code` match and caps all five current limits (`max_bus_current`,
  `phase_current`, `start_phase_current`, `limit_phase_current`,
  `regenerative_current`) at the factory baseline.
- **Safe writes:** Never overwrites a source file in place. HTTP `build`
  requires hash-pinned `expected_source_sha256` and `expected_output_sha256`
  plus `confirm == "BUILD RESEARCH VOTOL INI FILE"`, writing atomically with
  mode `0600` under `data_root()/research/votol-ini/` alongside a JSON manifest.
