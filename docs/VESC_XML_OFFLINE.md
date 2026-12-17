# VESC Tool XML Offline Editor (`vesc-xml`)

Clean-room, Python-stdlib-only offline verifier, inspector, differ, and span-preserving editor for **VESC Tool** `<MCConfiguration>` and `<APPConfiguration>` XML exports (used across VESC-based electric motorcycles and e-motos including Sur-Ron, Talaria, Onyx, E-Ride, and custom builds running VESC 6 / 75-300 / 100-250 / Ubox / Trampa / 3Shul / MakerX / Flipsky firmware).

- **Status:** Offline only (`flash_ready = false`, `hardware_tested = false`). Never opens USB, CAN, UART, or BLE transports.
- **CLI:** `python -m guzzionboard vesc-xml {inspect|verify|diff|build}`
- **HTTP API (local only):** `POST /api/tools/vesc-xml` (`501 demo_local_only` in the hosted demo)
- **Upstream reference:** `vedderb/vesc_tool@070b1dbb48cd8ba26acae3cbf0bb217c8129bc3c` (`GPL-3.0`, [LICENSES/VescTool-GPL-3.0.txt](../LICENSES/VescTool-GPL-3.0.txt)). No firmware, parameter schemas, or vehicle XML configs are bundled.

## Format & Safety Model

1. **Span-preserving XML rewrites:** Only the inner text of modified child elements is replaced. Untouched parameters, ordering, comments, XML declaration, and byte encoding (`utf-8`, `iso-8859-1`, `ascii`, `cp1252`, optional UTF-8 BOM) remain byte-for-byte identical. `<!DOCTYPE`, `<!ENTITY`, `<?xml-stylesheet`, NUL bytes, duplicate tags, and nested elements are refused.
2. **Optional schema & factory baseline:**
   - `--schema /path/to/parameters_mcconf.xml` (or `parameters_appconf.xml` from your VESC Tool installation) enforces exact parameter types (`double`, `int`, `string`, `enum`, `bool`, `bitfield`), min/max bounds, enum index ranges, and decimal precision.
   - `--factory /path/to/stock.xml` clamps edited current, power, ERPM, duty, voltage, and temperature ceiling/floor limits so edits cannot exceed the baseline.
3. **Read-only parameters (safety locked):**
   - `MCConfiguration`: `ConfigVersion`, `motor_type`, `sensor_mode`, `comm_mode`, `pwm_mode`, `l_slow_abs_current` (upstream warns enabling weakens fast overcurrent protection), `si_motor_poles`, motor resistance/inductance/flux/observer/PI/hall/encoder/offset/HFI/DRV8301/direction/temperature-sensor calibration fields, and `bms.type`/`bms.fwd_can_mode`.
   - `APPConfiguration`: `ConfigVersion`, `controller_id`, `app_to_use`, CAN/UAVCAN/IMU/UART setup, `kill_sw_mode`, `shutdown_mode`, `safe_start` (and per-app `*.safe_start`), and ADC/PPM hardware endpoint calibration fields.
4. **Cross-field invariants (mirroring `vescinterface.cpp`):**
   - Hard errors on sign inversions, `max(l_current_max, |l_current_min|) > l_abs_current_max`, `foc_fw_current_max > l_current_max`, inverted voltage cutoffs (`l_min_vin < l_max_vin`, `l_battery_cut_end <= l_battery_cut_start < l_max_vin`, `l_battery_regen_cut_start <= l_battery_regen_cut_end`), inverted or extreme temperature limits (`l_temp_fet_end <= 100 C`, `l_temp_motor_end <= 140 C`), `l_max_duty > 0.98`, `l_min_duty >= l_max_duty`, `timeout_msec <= 0`, and `timeout_brake_current < 0`.
   - Warnings when `l_abs_current_max < 1.3x` peak phase current, `l_slow_abs_current != 0`, `foc_overmod_factor >= 1.16`, or temp end limits exceed `85 C` (FET) / `120 C` (motor).
5. **No in-file checksum:** VESC Tool XML exports carry no checksum; `guzzionboard.vesc_xml` also provides offline wire-framing helpers (`vesc_crc16`, `encode_vesc_packet`, `decode_vesc_packet`) implementing CRC-16/XMODEM (`0x1021`, init `0x0000`) and `0x02`/`0x03`/`0x04` length prefixes matching `packet.cpp`.

## CLI Examples

```bash
python -m guzzionboard vesc-xml inspect /path/to/mcconf.xml --group limits_current --text
python -m guzzionboard vesc-xml verify /path/to/mcconf.xml --schema /path/to/parameters_mcconf.xml
python -m guzzionboard vesc-xml diff /path/to/stock.xml /path/to/tuned.xml
python -m guzzionboard vesc-xml build /path/to/mcconf.xml \
  --factory /path/to/mcconf.xml \
  --edits '[{"name":"l_current_max","value":160}]' \
  --out /path/to/mcconf-derated.xml
```

## HTTP Export Contract

`POST /api/tools/vesc-xml` accepts `action` in `inspect`, `verify`, `diff`, `preview`, `build`. Confirmed `build` requires `confirm="BUILD RESEARCH VESC XML FILE"`, `expected_source_sha256`, and `expected_output_sha256`, writing an exclusive mode `0600` `.xml` file plus JSON manifest under `data_root()/research/vesc-xml/`.
