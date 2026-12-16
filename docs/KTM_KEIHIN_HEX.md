# KTM Keihin TuneECU `.hex` — offline checksums, editing, and XDF export

GuzziOnBoard includes a clean-room, **offline-only** verifier, checksum repairer,
calibration table/scalar editor, and TunerPro 1.60 `.xdf` exporter for KTM and
Husqvarna Keihin TuneECU 2.5.x `.hex` containers (`hdr[0] = 97` / `0x61`,
checksum family `ktm_keihin_hex`).

* **No ECU flashing or K-Line/FTDI transport.** `flash_ready` and
  `hardware_tested` are both `false`. No physical KTM or Husqvarna ECU has been
  written by this project.
* **No real KTM `.hex` binary is bundled.** `live_binary_verified` is `false`.
  The shared TuneECU XOR/CBC codec, `b"nfo"` block-table parser, and BE16
  `MapChecksum` math are cross-verified on bundled Triumph `20207Map.hex`
  (SHA-256 `33617bfe541972d40cbf10700c54cd9ed7d4e3179f10b3e7e37156fd10b301cf`),
  while all 37 KTM `mType` IDs are derived from source and tested on synthetic
  round-trip fixtures only.
* **Pure calibration targets only.** Emissions and device switches
  (`eAddr[33..38]`: O2 sensor, SAI, purge valve, EPC, etc.) are intentionally
  not exposed for editing.

## Provenance

Transcribed clean-room from
[AGroupOfBears/OpenShimFTDI](https://github.com/AGroupOfBears/OpenShimFTDI/tree/998e2f01874f147b0829d4fdfb1481591c644255)
commit `998e2f01874f147b0829d4fdfb1481591c644255` (`GPL-3.0`, compatible with
this repository's `AGPL-3.0`):

* `reference/tuneecu-windows/2.5.8/TuneLibrary/Tune.cs` — `mType` (37 KTM rows,
  `80 <= typ <= 2048`), `eAddr` rows `40..50` and `52` (all `valid_mod == 0`),
  `eBloc` rows `42..53` and `55`, `tvMap_Define`, `mKTMmodel`, `kRevMax`,
  `tabMapK/L/M/D/H/G/E`.
* `reference/tuneecu-windows/2.5.8/TuneECU/ISOMain.cs` — `ReadFile`,
  `saveBinMenuItem_Click`, `MapSelected`, `ptrMap`.
* `reference/tuneecu-windows/2.5.8/TuneECU/ISORead.cs` — KTM `csMap` header
  assembly (`header[4:20]` 16-byte ASCII map ID, `header[22:24]` firmware sum).
* `Deps/TuneECU v2.5.5/.../IMap.cs` — `encodeHex`, `MakeMemoryMap`,
  `SetKeihinTable`, `MakeMemoryFlash`, `ApplyParams`, `MapChecksum`,
  `SetGridTable`, `SaveModMap`, `GetRpmMax`.

No C# source code, binary tunes, or K-Line flashing code are imported.

## Supported scope (37 `mType` IDs, all `valid_mod == 0`)

| `eAddr` | `typT` | `eBloc` | IDs | Role | Calibration window | Editable tables (`32×20`) | `rev_limit` slots |
|---:|---:|---|---:|---|---|---|---|
| 40–43 | 81–84 | 42–44 | 5 | FI | `0x30000..0x40000` (64 KiB) | `F1`, `F2`, `L1`, `L2`, `I1`, `I2`, `I1_LOF`, `I2_LOF`, `second_throttle` (`u16be / 2.56`) | 2 |
| 44 | 88 | 45 | 9 | FI | `0x30000..0x40000` (64 KiB) | Same as above (LC8 990 / 2008–2010 1190 RC8) | 2 |
| 45 | 92 | 46 | 2 | FI | `0x60000..0x80000` (128 KiB) | `F1`, `F2`, `L1`, `L2`, `I1`, `I2`, `second_throttle` (4× mirrored `u8 / 2.55`) | 4 |
| 46 | 112 | 47 | 1 | FI | `0x30000..0x40000` (64 KiB) | `F`, `L`, `I`, `I_LOF` (2007 LC4 690) | 2 |
| 47–48 | 120–122 | 48–49 | 8 | FI | `0x30000..0x40000` (64 KiB) | `F3_standard`, `F2_performance`, `F1_soft`, `L3`, `L2`, `L1`, `I3`, `I2`, `I1`, `I_LOF` (2008–2012 LC4 690) | 2 |
| 49 | 1025 | 50 | 1 | EP | `0x30000..0x40000` (64 KiB) | `EP_standard`, `EP_neutral` (`u16be / 8.55`, 2007 LC4 690 TBW) | — |
| 50 | 1026 | 51–53 | 8 | EP | `0x30000..0x40000` (64 KiB) | `EP_standard`, `EP_performance`, `EP_soft`, `EP_neutral` (`u16be / 8.55`, 2008–2012 LC4 690 TBW) | — |
| 52 | 140 | 55 | 3 | FI | `0x30000..0x40000` (64 KiB) | `F`, `L`, `I` (HV16 / `mapid 0x63*`) | 8 |

* On `eAddr[45]` (`typT=92`), `second_throttle` is stored as four contiguous
  640-byte `u8` copies starting at `0x60000 + 0x1E574` (`eAddr[30] = 0x31E574`,
  per `IMap.SaveModMap:2560`). If the four copies diverge in a source image,
  editing `second_throttle` is refused; otherwise all four are updated together.
* `rev_limit` shifts slot 0 and every subsequent slot whose value exceeds `4096`
  by `delta = new_raw - slot0` (`IMap.ApplyParams:1385–1397`), bounded to
  `3000..15000` RPM. An advisory `advisory_max_rpm` from `Tune.mKTMmodel` /
  `Tune.kRevMax` is reported when the calibration model string matches.

## Checksum rules

1. **Calibration footer (`cal_end - 2`, `u16be`):** `0x3FFFE` (64 KiB) or
   `0x7FFFE` (128 KiB), equal to the BE16 word sum over `cal_base..cal_end - 2`
   (`IMap.MapChecksum:1812–1820`, written at flash/bin-export time by
   `IMap.MakeMemoryFlash:805–806` and `ISOMain.saveBinMenuItem_Click:4735–4736`).
   Because `IMap.encodeHex` does not rewrite `memoMap[cal_end - 2]` when saving
   an edited `.hex` without flashing, TuneECU-edited files may arrive with a
   stale footer; pass `--allow-checksum-repair` (or `allow_checksum_repair: true`)
   to refresh it when the firmware checksum is valid.
2. **Header bytes `0..27` preserved verbatim:** `header[4:20]` holds the 16-byte
   ASCII KTM map identifier (e.g. `KM610EU050E001FI`), so `header[14:16]` is
   **never** overwritten (`IMap.encodeHex:296` only updates `header[14:16]` when
   `TypTable < 80`).
3. **Firmware cross-check (`cal_base - 2`, verified only):** `header[22:24]` is
   compared against `memo[cal_base - 2 : cal_base]` (`ISORead.cs:2615`) and the
   BE16 word sum from the lowest firmware block address (`0x6000`) to
   `cal_base - 2`. Firmware bytes are never modified; any mismatch causes repair
   and edit to refuse. (Because no real KTM `.hex` is bundled, `fw_start = 0x6000`
   and the informational `cal_marker`/`fw_marker` fields at `footer - 2` remain
   to be confirmed on a real OEM dump.)
4. **Dual `u32le` trailing byte sums:** Both `cal_end` split (`IMap.encodeHex`)
   and `cal_base` split are accepted; rebuild preserves the detected split mode
   and defaults to `cal_end` when repairing a mismatched trailer.

## CLI & HTTP API

```bash
python -m guzzionboard ktm-hex inspect /abs/path/map.hex --text
python -m guzzionboard ktm-hex verify /abs/path/map.hex
python -m guzzionboard ktm-hex build /abs/path/map.hex \
  --edits '[{"kind":"table","name":"F1","row":0,"col":0,"raw":512}]' \
  --out /abs/path/map-out.hex --manifest /abs/path/map-out.json
python -m guzzionboard ktm-hex export-xdf /abs/path/map.hex --out-dir /abs/path/xdf
```

HTTP endpoint: `POST /api/tools/ktm-hex` (`action`: `inspect`, `verify`,
`preview`, `build`, `export-xdf`). `build` requires
`confirm: "BUILD RESEARCH KTM KEIHIN HEX"`, `expected_source_sha256`, and
`expected_output_sha256`, writing an exclusive `0600` `.hex` copy plus JSON
manifest under `data_root()/research/ktm-keihin/`.

The checksum family `ktm_keihin_hex` is also wired into
`guzzionboard/ecu_image_checksums.py` (`POST /api/tools/ecu-checksum`), with
spans reported in decrypted-container space.

## Explicit non-claims

* Refuses Triumph Keihin (`hdr[0] = 103`, handled by `triumph-hex`), Sagem
  MC1000/MC2000 (`100`/`109`), and Walbro (`104`).
* Does not cover Bosch ME17.9.21 (790/890), Continental M3C (250/300 TPI — see
  [M3C_TPI_OFFLINE.md](M3C_TPI_OFFLINE.md)), 1290 / newer encrypted TuneECU
  containers, or KMSK16 live dumps.
* Refuses unknown `ident`s, mismatched `eBloc` tables, missing trailers, and
  non-zero embedded trim payloads (`>= 12,292` bytes).
* Does not edit `eAddr[29]` (F/L switch curve), `eAddr[5]` (temperature/idle),
  or `eAddr[33..38]` (device/emissions switches).
