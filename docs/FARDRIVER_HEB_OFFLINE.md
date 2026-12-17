# FarDriver Compact `.heb` Offline Parameter Editor

Clean-room, zero-dependency offline verifier, inspector, differ, and bounded
editor for Nanjing FarDriver 696-byte compact `.heb` parameter backups exported
by the official `MotorNet6` / `GDriver` apps:

- **CLI:** `python -m guzzionboard fardriver-heb {inspect|verify|diff|build}`
- **HTTP API (local only):** `POST /api/tools/fardriver-heb` (`501 demo_local_only` in the hosted demo)
- **Status:** `flash_ready = false`, `hardware_tested = false` (offline file tool only; no BLE/serial transport).
- **Upstream provenance:** Clean-room implementation from:
  - `Utah-E-Moto-Guide/trailtune@12b88a515ff2b24f32a37a0bf6fe0922cb831869` (`MIT`,
    [LICENSES/trailtune-MIT.txt](../LICENSES/trailtune-MIT.txt)) — compact layout,
    245-field address map, safety tiers, CRC-16/MODBUS-`0x7F3C`, and real `HA80`
    hardware captures.
  - `jackhumbert/fardriver-controllers@7cbc0c95054a9f53e062d32b3621862e5f172a22` (`MIT`,
    [LICENSES/fardriver-controllers-MIT.txt](../LICENSES/fardriver-controllers-MIT.txt)) —
    independent `HEB.bt` and `FLASH_READ_ADDR[55]` cross-check.
  - `madsaks/fardriver@703ea1c80f60930dd981b138eb4e39ccadc87f6e` (cross-check
    only; no license declared, no code copied) — distinction between official
    compact `.heb` and incompatible third-party flat exports.
- **Nothing proprietary or personal bundled:** No firmware `.bin`/`.hex`, real
  `.heb` captures, owner serial numbers, or phone-binding records are shipped.

## 1. File format (696 bytes, compact layout)

Official `MotorNet6` / `GDriver` `.heb` backups are exactly **696 bytes**:

- **Main parameter table (312 bytes = 156 little-endian `uint16` words):** 26
  six-word blocks covering logical addresses `[0x00, 0x36)`, `[0x63, 0x6F)`, and
  `[0x7C, 0xD6)` (intentionally omitting `0x5D` and other live/telemetry slots).
- **Extended section (384 bytes = 192 `uint16` words):** CAN / extended data
  (frames 56–87), preserved byte-for-byte on edit and summarized in `inspect` /
  `diff`.
- **Parameter-only:** `.heb` is distinct from controller `.bin`/`.hex` firmware.
- **Incompatible flat exports:** Some third-party utilities (such as the
  `Worthless` app) write raw logical words `0..155` plus zeros at the same
  696-byte size. Firmware-tag and plausibility checks catch and refuse those
  layouts.

## 2. Checksums & word `0xB9`

- **No whole-file checksum:** FarDriver `.heb` carries no whole-file checksum.
- **Word `0xB9` (firmware-internal digest):** `0xB9` is a deterministic
  firmware-internal settings digest recomputed inside the controller on `Save`
  (command `0x0488` written to register `0xA0`). Its algorithm is not publicly
  established; GuzziOnBoard **leaves `0xB9` untouched** and explicitly reports
  `settings_digest_0xb9_recomputed: false` in `inspect` and `build` output.
- **Offline wire-frame helpers:** `guzzionboard.fardriver_heb` includes
  `crc16_fardriver` (CRC-16/MODBUS, `poly=0xA001`, `init=0x7F3C`, LE),
  `encode_command_frame` (`AA cmd ~cmd sub v1 v2 sum ~sum`), and
  `encode_write_word_frame` for inspecting RAM-only write frames generated for
  changed words (blocked for `0xA0`, `0xB9`, serial `0xA1..0xAA`, PIN/binding
  `0xAB..0xB1`). No BLE or serial port is opened.

## 3. Safety gates & PII redaction

- **Firmware gate:** Only `HA80` (hardware-verified upstream in `trailtune` on
  `WC72V150AB_17_1ZHA80`) is editable by default. Other firmware tags require
  `--allow-untested-firmware` / `"allow_untested_firmware": true` and must pass
  plausibility checks on base fields.
- **Edit tiers:** All 245 fields are decoded; **35** base fields (6 `comfort`,
  29 `caution`) are editable within fixed bounds without a baseline file.
  **27** additional factory-clamped fields (high-gear/boost line and phase
  currents, gear RPM limits, boost duration, speed limiter, and non-zero power
  curve points) require supplying `--factory` / `factory_path` and are clamped
  at or below the factory baseline (zero power-curve slots stay read-only).
- **Redaction:** Serial words (`0xA1..0xAA`), PIN check (`0xAB`), and phone
  binding store (`0xAC..0xB1`) are always redacted (`<redacted>`) in `inspect`,
  `diff`, and `format_report` output; only presence and truncated SHA-256
  prefixes are reported in `identity`.
- **Safe writes:** Never overwrites a source file in place. HTTP `build`
  requires hash-pinned `expected_source_sha256` and `expected_output_sha256`
  plus `confirm == "BUILD RESEARCH FARDRIVER HEB FILE"`, writing atomically
  with mode `0600` under `data_root()/research/fardriver-heb/` alongside a JSON
  manifest.
