# Sagem MC1000 / MC2000 TuneECU `.hex` (Offline Research Editor)

Offline-only codec, checksum verifier/repairer, bounded calibration editor, and
TunerPro 1.60 XDF exporter for **Sagem MC1000 / MC2000** TuneECU 2.5.x `.hex`
containers (header type `100` / `0x64`), implemented in
`guzzionboard/sagem_tuneecu.py` and `guzzionboard/sagem_tuneecu_tune.py`.

> **Evidence status:** `flash_ready = false`, `hardware_tested = false`,
> `live_binary_verified = false`. No real Sagem `.hex` file is bundled in this
> repository. Only the shared TuneECU XOR/CBC obfuscation and `b"nfo"` framing
> are cross-verified on bundled Triumph `20207Map.hex` (SHA-256
> `33617bfe541972d40cbf10700c54cd9ed7d4e3179f10b3e7e37156fd10b301cf`). All 100
> Sagem `mType` IDs are verified on synthetic round-trip fixtures derived from
> upstream source.

## Provenance

Clean-room transcription from
[`AGroupOfBears/OpenShimFTDI`](https://github.com/AGroupOfBears/OpenShimFTDI)
commit `998e2f01874f147b0829d4fdfb1481591c644255` (`GPL-3.0`, compatible with
this repository's `AGPL-3.0`):

- `reference/tuneecu-windows/2.5.8/TuneLibrary/Tune.cs` (`mType`, `eAddr`, `eBloc`, `sagemID`)
- `reference/tuneecu-windows/2.5.8/TuneECU/ISOMain.cs` & `ISORead.cs` (make/cylinder grouping, `map_number` formatting)
- `Deps/TuneECU v2.5.5/.../IMap.cs` (`identifyMap`, `encodeHex`, `MapChecksum`, `SetSagemTable`, `SetGridTable`, `ApplyParams`, `SaveModMap`)

No C# code, FTDI/K-Line flashing code, `.hex` binaries, or Sagem seed/key logic
are imported. `guzzionboard/xdfs/triumph/triumph_keihin.py` is reused unmodified
for `decrypt`, `encrypt`, and dual `u32le` trailer sums.

## Scope & Supported Layouts (100 `mType` IDs, `valid_mod == 0`)

All 100 IDs share `hdr[0] == 100` (`0x64`), `eAddr[0] == 0x10008`, `valid_mod == 0`,
and a **32 KiB** calibration window at `0x08000..0x10000`. Unlike Keihin maps,
Sagem 2D tables are stored **column-major** (`col` outer, `row` inner) and
multi-byte values are **little-endian**.

| `eAddr` | `eBloc` | `typT` | IDs | Group / Family | `fREV` | Fuel |
| ---: | ---: | ---: | ---: | --- | ---: | --- |
| 0 | 0 | 1 | 12 | Triumph triples (T509/T595) | 16 | `F` (`X/10`) |
| 1 | 1 | 2 | 12 | Triumph triples (Sprint ST / 955i) | 24 | `F` (`(X-20000)/10`) |
| 2 | 2 | 3 | 2 | Triumph fours (TT600 early) | 24 | `F` (`(X-20000)/10`) |
| 3 | 3 | 4 | 2 | Triumph fours (TT600 late) | 24 | `F` (`(X-20000)/10`) |
| 4 | 4 | 5 | 19 | Triumph triples (955i) | 24 | `F` (`(X-20000)/10`) |
| 5 | 5 | 6 | 18 | Triumph triples (955i O2) | 24 | `F` (`(X-20000)/10`) |
| 6 | 6 | 7 | 4 | Triumph fours (Speed Four) | 24 | `F` (`(X-20000)/10`) |
| 7 | 7 | 8 | 2 | Aprilia V-twins (ETV/RST1000) | 24 | `F1`, `F2` (`(X-20000)/10`) |
| 8 | 7 | 9 | 2 | Aprilia V-twins (ETV/RST1000) | 24 | `F1`, `F2` (`(X-20000)/10`) |
| 9 | 8 | 10 | 1 | Aprilia V-twins (ETV/RST1000) | 24 | `F1`, `F2` (`(X-20000)/10`) |
| 10 | 9 / 10 | 11 | 10 | Aprilia V-twins (ETV/RST1000; 3 on `eBloc[9]`, 7 on `eBloc[10]`) | 24 | `F1`, `F2` (`(X-20000)/10`) |
| 11 | 8 | 12 | 4 | Aprilia V-twins (ETV/RST1000) | 24 | `F1`, `F2` (`(X-20000)/10`) |
| 12 | 12 | 14 | 12 | Benelli triples (Tornado Tre 900) | 24 | `F` (`(X-20000)/10`) |

Totals: **61 Triumph triples, 8 Triumph fours, 19 Aprilia V-twins, 12 Benelli
triples = 100 IDs** (zero overlap with Triumph Keihin or KTM Keihin IDs).

> **Catalog note:** `guzzionboard/catalog/vehicles.json` currently lists Aprilia
> `ETV Caponord 1000` (2001–2007) and `RST Futura 1000` (2001–2004) with
> `"ecu": "16m", "confidence": "inferred"`. That file is left untouched pending
> real-hardware confirmation; this module handles their TuneECU Sagem `.hex`
> container independently under `container_editors`.

## Checksums (`sagem_tuneecu_hex`)

Each `mType` entry provides a 32-bit seed `p6` copied little-endian into
`header[24:28]` (`IMap.identifyMap:175`), where `seed_cal = p6 & 0xFFFF` and
`seed_low = (p6 >> 16) & 0xFFFF`:

1. **Seed word (`header[24:28]`):** must equal `p6` (LE32).
2. **Low-firmware sum (`0x6000..0x7FFF`):** 16-bit byte sum of blocks `< 0x08000`
   is cross-checked against `(seed_low - seed_cal) & 0xFFFF` (reconciling
   `IMap.encodeHex:294` with `IMap.MapChecksum:1810`).
3. **Header calibration complement (`header[14:16]`, BE16):**
   `(seed_cal - sum(bytes in 0x08000..0x0FFFF)) & 0xFFFF`.
4. **Dual `u32le` trailer (8 bytes after block payloads):** accepts either
   `cal_end` split (`< 0x10000` / `>= 0x10000`, `IMap.encodeHex:278–289`) or
   `cal_base` split (`< 0x08000` / `>= 0x08000`), preserving the detected mode on
   rebuild (default `cal_end`).

Repair rewrites **only** `header[14:16]` (2 bytes) and the 8-byte trailer
(10 plaintext bytes total) in decrypted-container space. All other header bytes
(including date bytes `header[8:11]` and `header[16:19]`) are preserved
verbatim.

## Editable Surfaces & Exclusions

- **Tables:** `F` (or `F1` + `F2` on Aprilia), `I`, and whichever of `I_limit`,
  `I_min`, `I_idle`, `I_idle_n`, `AF1`, `AF2`, `idle`, `warmup` are non-zero in
  `eAddr[row]`.
  - Ignition scaling (`u8`): `(X - 32) * 0.9375` deg for Triumph/Benelli triples
    (`typT in {1, 2, 5, 6, 14}`); `(X - 48) * 0.625` deg for Triumph fours and
    Aprilia V-twins (`typT in {3, 4, 7, 8, 9, 10, 11, 12}`).
  - Axes: `RPM` (`u16le`, `X/4` when `typT == 1`, `X` otherwise) and `iRPM`
    (`u16le`, `X/4`) are embedded in the calibration block; `TPS` (`sThrottle`),
    `Load` (`sLoad`), and `Temp` (`sTemp`, `-10..130 °C`) are fixed label axes.
- **Scalars:**
  - `rev_limit` (`eAddr[1]`, `i16le`, `3000..16000` RPM): shifts all 4 slots by
    the requested delta (stride 4 bytes for `typT < 3`, stride 2 bytes for
    `typT >= 3`).
  - `fan_temp` (`eAddr[6]`, `u8`, `50..125 °C`): shifts `r[6]` and `r[6] - 1`
    (plus `r[6] + 1` on `typT >= 8`) by the requested Celsius delta
    (`(raw - 55) * 0.7` for `typT == 1`, `(raw - 50) * 0.8` for `typT >= 2`).
- **Explicitly excluded:** O2-sensor / SAI device switches (`eAddr[33..34]`),
  speedometer/idle trim scalars (`eAddr[3]`, `eAddr[7]`), non-zero embedded trim
  suffixes (`>= 12,292` bytes), `hdr[0]=109`, Walbro (`104`), KTM (`97`), and
  Triumph Keihin (`103`).

## CLI & API

```bash
# Inspect / verify
python -m guzzionboard sagem-hex inspect /abs/path/map.hex --text
python -m guzzionboard sagem-hex verify /abs/path/map.hex

# Preview (omit --out) or write a checksum-updated copy + JSON manifest
python -m guzzionboard sagem-hex build /abs/path/map.hex \
  --edits '[{"kind":"table","name":"F","row":0,"col":0,"raw":20100},{"kind":"scalar","name":"fan_temp","raw":98}]' \
  --out /abs/path/map-edited.hex --manifest /abs/path/map-edited.json

# Export 32 KiB calibration .bin (0x08000..0x10000) and TunerPro 1.60 .xdf
python -m guzzionboard sagem-hex export-xdf /abs/path/map.hex --out-dir /abs/path/out
```

HTTP endpoint: `POST /api/tools/sagem-hex` with `action` in
`inspect | verify | preview | build | export-xdf`. The `build` action requires
`confirm: "BUILD RESEARCH SAGEM HEX"`, `expected_source_sha256`, and
`expected_output_sha256`, writing an exclusive `0600` copy and manifest under
`data_root()/research/sagem-tuneecu/`.
