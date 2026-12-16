# Walbro ECUA-1 (Benelli) TuneECU `.hex` (Offline)

Offline, stdlib-only container verification, trailer checksum repair, bounded
calibration editing, and TunerPro 1.60 XDF export for Benelli Walbro ECUA-1
TuneECU 2.5.x `.hex` files (`hdr[0] = 104` / `0x68`).

* **Status:** offline only (`flash_ready: false`, `hardware_tested: false`,
  `live_binary_verified: false`). Reported under `container_editors`
  (`id: "walbro-tuneecu-hex"`).
* **Modules:** `guzzionboard/walbro_tuneecu.py`,
  `guzzionboard/walbro_tuneecu_tune.py`.
* **Checksum family:** `walbro_tuneecu_hex` in
  `guzzionboard/ecu_image_checksums.py`.
* **Upstream provenance:** clean-room transcription from
  `AGroupOfBears/OpenShimFTDI` commit
  `998e2f01874f147b0829d4fdfb1481591c644255` (`GPL-3.0`):
  `reference/tuneecu-windows/2.5.8/TuneLibrary/Tune.cs`,
  `reference/tuneecu-windows/2.5.8/TuneECU/ISOMain.cs`, and
  `Deps/TuneECU v2.5.5/.../IMap.cs`. No C# source, FTDI/K-Line flashing code,
  `.hex` binaries, or O2-sensor disable switches are imported.

Together with Triumph Keihin (`hdr[0]=103`, 543/545), KTM / Husqvarna Keihin
(`hdr[0]=97`, 37/37), and Sagem MC1000/MC2000 (`hdr[0]=100`, 100/100), this
covers **714 of 716** `mType` entries in TuneLibrary 2.5.8 (only Triumph
`20256Map` and `eAddr[29]` remain excluded).

## Scope (34 `mType` IDs)

All 34 Walbro entries (`Tune.mType[682..715]`) share `eAddr[0] = 0x20010`
(64 KiB calibration window `0x10000..0x20000`), `eAddr[39] = 0`
(`valid_mod == 0`), 32 RPM rows, and 16 TPS columns across 6 `eAddr` rows
(`55..60`) and 7 `eBloc` layouts (`60..66`).

| Group (`p7`) | `eAddr` | `eBloc` | `typT` | Mode | Count | `walbroID` codes |
| --- | --- | --- | --- | --- | --- | --- |
| `0x40` TnT 1130 / Tornado Tre 1130 (Euro 2) | `55..59` | `60..64` | `2049, 2050, 2051, 2053` | Dual-map (`Map 0` + `Map 1`) | 10 | `A10101`, `A10201`, `TNT01AL`, `TNT05AN`, `TNT02AR`, `TNT03AR`, `TNT01AS`, `TNT01AU`, `TNT01AUF`, `TNTUSA01` |
| `0x41` TnT 1130 / Tre-K 1130 (Euro 3) | `60` | `65, 66` | `2056, 2064` | Dual-map (`Map 0` + `Map 1`) | 16 | `TNT02` (×2), `TREK02` (×2), `TNT101`, `TNT103`, `TNT201`, `TNT202`, `TNT402`, `TNT601`, `TNT602`, `TREK102`, `TREK103`, `TREK105`, `TREK401`, `TREK404` |
| `0x42` TnT R160 1130 (Euro 3) | `60` | `65` | `2064` | Dual-map (`Map 0` + `Map 1`) | 2 | `TNTR102`, `TNTR402` |
| `0x43` TnT 899 / Tre-K 899 | `60` | `65` | `2058` | Single-map (`Map 0` only) | 6 | `TNT9101`, `TNT9402`, `TNT9403`, `TREK9101`, `TREK9102`, `TREK9401` |

`has_map1` follows `Tune.tvMap_Define`: `(typT & 0xA) != 10` (`False` only for
`typT = 2058`, the six 899 maps).

Note: earlier Benelli **Tornado Tre 900** (12 `mType` IDs) uses Sagem MC1000
(`hdr[0] = 100`) and is handled by [Sagem TuneECU .hex](SAGEM_TUNEECU_HEX.md).

## Container Format & Checksums (`walbro_tuneecu_hex`)

* **Obfuscation & framing:** reuses the shared TuneECU CBC-like XOR codec and
  `b"nfo"` block framing from `guzzionboard/xdfs/triumph/triumph_keihin.py`
  (cross-checked on bundled Triumph `20207Map.hex`). Header bytes `0:4` unpack
  as `0x18041368` (`hdr[0] = 104`); `ident` is `BE32(header[20:24])`.
* **Header preserved verbatim:** because `typT >= 80`, `IMap.encodeHex:297`
  does not overwrite `header[14:16]`. All 28 header bytes (including the
  16-byte ASCII map ID at `header[4:20]`) remain untouched on edit/repair.
* **Stored dual `u32le` trailer (verified & repaired):** 8 bytes immediately
  following the block payloads. `IMap.encodeHex:234, 278` splits at
  `cal_end = 0x20000` (all `eBloc[60..66]` blocks lie below `0x20000`, so
  `(sum_all_bytes, 0)`). Legacy `cal_base = 0x10000` split
  `(sum_fw_bytes, sum_cal_bytes)` is also accepted and preserved; repairing a
  corrupt trailer defaults to `cal_end`.
* **Synthesized flash calibration checksum (reported only, NOT stored in `.hex`):**
  every `eBloc[60..66]` layout ends at `0x1FE20` or `0x1F440` and omits
  `0x1FFFE`. In `BuildRestoreMap` / `MakeMemRestore` (`IMap.cs:709, 916–945`),
  TuneECU computes `MapChecksum(0x10000)` — the 16-bit big-endian word sum over
  `0x10000..0x1FFFE` (32,767 words, unmapped bytes `0xFF`) — and appends a
  synthesized 32-byte flash frame at `0x1FFE0` holding `30 × 0xFF` plus that
  BE16 word at `0x1FFFE`. GuzziOnBoard computes and reports `flash_cal_checksum`
  before and after edits, with `flash_cal_checksum_stored_in_hex: false`.
* **Refusals:** unknown `ident`, block table differing from `eBloc[row]`,
  missing/truncated 8-byte trailer, non-zero embedded trim suffixes
  (`>= 12,292` bytes), and any header type other than `104`.

## Tables & Scalars

All 2D tables are **32 RPM rows × 16 TPS columns**, stored **column-major**
(TPS column outer, RPM row inner) inside `0x10000..0x20000`. Multi-byte words
are **big-endian** (unlike Sagem, which is little-endian).

| Name | Map slot | Type | Scaling | Bounds |
| --- | --- | --- | --- | --- |
| `F0` | Map 0 | `u16` BE | `X` (raw counts) | `0..65535` (TuneECU display cap `4800`/`9000`/`11800`) |
| `I0` | Map 0 | `u8` | `X * 0.25 - 10` deg | `0..255` (TuneECU display `-8.0..60.0` deg) |
| `F1` | Map 1 (if `has_map1`) | `u16` BE | `X` (raw counts) | `0..65535` |
| `I1` | Map 1 (if `has_map1`) | `u8` | `X * 0.25 - 10` deg | `0..255` |
| `rev_limit_0` / `rev_limit_1` | Map 0 / Map 1 | `u16` BE (1 slot) | RPM | `4100..16000` (refuses current value `<= 4096`, per `IMap.cs:1388`) |
| `fan_temp_0` / `fan_temp_1` | Map 0 / Map 1 | `u8` + `u8` hysteresis (`+1`) | `round(raw / 1.6 - 30)` °C | `50..125` °C (delta-shifted pair) |
| `idle_rpm_0` / `idle_rpm_1` | Map 0 / Map 1 | `u16` BE (1 slot) | RPM | `500..4000` |

* **Axes:** `RPM` is 32 × `u16` BE at `0x10000 + (eAddr[10] & 0x1FFFF)`. `TPS`
  is 16 × `u8` at `0x10000 + eAddr[27]`, scaled to `0.1%` integer steps via
  `round(raw / (raw[15] / 1000.0))` (with zero-guard when `raw[15] == 0`).
* **Upstream Map 1 fan-off discrepancy fixed:** `IMap.cs:1427` omits `+ num`
  (`offMap`) when reading the `+1` fan-off hysteresis byte while updating Map
  1's thermo fan temperature, which mixes Map 0's hysteresis byte into Map 1
  if the two maps differ. `walbro_tuneecu.py` reads `memo[fan_addr + 1]` for
  the target map slot, preserving Map 1's own hysteresis.
* **Not exposed:** O2 sensor device switches (`eAddr[35..36]`) are omitted
  from editing.

## CLI & HTTP API

```bash
python -m guzzionboard walbro-hex inspect /abs/path/map.hex --text
python -m guzzionboard walbro-hex inspect /abs/path/map.hex --map F0
python -m guzzionboard walbro-hex verify /abs/path/map.hex
python -m guzzionboard walbro-hex build /abs/path/map.hex \
  --edits '[{"kind":"table","name":"F0","row":4,"col":2,"raw":1500}]'
python -m guzzionboard walbro-hex build /abs/path/map.hex \
  --edits edits.json --out /abs/path/out.hex --manifest /abs/path/out.json
python -m guzzionboard walbro-hex export-xdf /abs/path/map.hex --out-dir /abs/path/xdf/
```

HTTP endpoint: `POST /api/tools/walbro-hex` with `action` in
`inspect`, `verify`, `preview`, `build`, or `export-xdf`. `build` requires
`confirm="BUILD RESEARCH WALBRO HEX"`, `expected_source_sha256`, and
`expected_output_sha256`, writing an exclusive `0600` `.hex` copy plus JSON
manifest under `data_root()/research/walbro-tuneecu/`.

## Evidence Limits

* No real Benelli Walbro `.hex` binary is bundled or verified
  (`live_binary_verified: false`); all 34 `mType` IDs are tested on synthetic
  round-trip fixtures only.
* `export-xdf` emits the 64 KiB calibration window (`0x10000..0x20000`,
  `0xFF`-filled gaps) plus a TunerPro 1.60 `.xdf`; to emit a trailer-valid
  TuneECU `.hex` container, apply edits through `walbro-hex build`.
* No flashing transport or hardware test is included.
