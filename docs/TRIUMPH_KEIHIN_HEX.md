# Triumph Keihin TuneECU `.hex` (Offline Tooling)

**Status:** offline only. No K-Line, FTDI, or CAN transport is opened, and no
physical ECU has accepted a modified file (`flash_ready: false`,
`hardware_tested: false`, `gob_hardware_tested: false`).

## Scope & Admission

GuzziOnBoard supports offline inspection, checksum verification and repair
(including secondary `ValidMod` checksums via `Tune.chkMap`), raw-integer
calibration editing, and 64 KiB TunerPro 1.60 XDF export for Triumph Keihin
TuneECU 2.5.x `.hex` containers (`hdr[0] == 103`).

Of the **545** Triumph Keihin map identifiers (`16 <= typT < 80`) across 23
`eAddr` rows in `OpenShimFTDI@998e2f01` `2.5.8/TuneLibrary/Tune.cs` (531 in
2.5.5 plus 14 added in 2.5.8 across `eAddr[21, 30, 33]`):

| Group | `eAddr` rows | `typT` | `valid_mod` | Window | Map IDs | Status |
| --- | --- | --- | --- | --- | --- | --- |
| Uniform 3-cyl (`20207Map.hex` row) | `25` | `40` | `0` | `0x50000..0x60000` | 23 | **Editable offline** (verified on bundled `20207Map.hex`) |
| Uniform 3-cyl (other `vm=0` rows) | `17, 19, 23, 26, 28` | `17, 20, 19, 32, 41, 48` | `0` | `0x50000..0x60000` | 142 | **Editable offline** (synthetic-verified; scalars opt-in) |
| Earlier `0x30000` 3-cyl / 4-cyl | `16, 35, 36, 37, 38` | `16, 70, 71, 64, 65` | `0` | `0x30000..0x40000` | 51 | **Editable offline** (synthetic-verified; scalars opt-in) |
| Secondary `ValidMod` indirect-pointer | `18, 24, 27, 32, 39` (excl. `20256Map`) | `18, 33, 42, 72, 73, 66` | `1, 3, 4, 5` | `0x50000..0x60000` | 128 | **Editable offline** (synthetic-verified; `CHKMAP` indirect pointers; scalars opt-in) |
| Secondary `ValidMod` range-sum | `20, 21, 22, 30, 33, 34` | `22, 24, 28, 29, 74, 75, 78` | `8–12` | `0x50000..0x60000` | 199 | **Editable offline** (synthetic-verified; `CHKMAP` range sums; scalars opt-in) |
| Excluded `20256Map` (`0x02561954`) | `39` | `66` | `4` | `0x50000..0x60000` | 1 | Refused |
| Race-kit rotated 8-bank ignition | `29` | `62` | `0` | `0x50000..0x60000` | 1 | Refused |

**Total:** **543** editable offline (`23` bundled-binary verified on `eAddr[25]`,
`520` source-derived / synthetic-verified only across the other 21 rows), **2**
refused (`20256Map` and `eAddr[29]`).

### Daytona 675 VIN Brackets

- `VIN <= 294377` (e.g. `20203`, `20399`, `20417`) — `eAddr[25]`, `typT=40`, `valid_mod=0` (admitted).
- `VIN 294378–323544` (e.g. `20207`, `20403`) — `eAddr[25]`, `typT=40`, `valid_mod=0` (admitted; **`20207Map.hex` is bundled**).
- `VIN 323545–381274` (e.g. `20152`) — `eAddr[26]`, `typT=41`, `valid_mod=0` (admitted; synthetic-verified; scalars opt-in).
- `VIN 381275–564947` (incl. 2012, e.g. `20280`, `20311`, `20595`) — `eAddr[27]`, `typT=42`, `valid_mod=3` (admitted; synthetic-verified via `CHKMAP[2]` indirect `ValidMod`; scalars opt-in).

Other containers — KTM Keihin (`hdr[0]=97`, see `KTM_KEIHIN_HEX.md`), Triumph
Sagem (`100`, see `SAGEM_TUNEECU_HEX.md`; `109` / `31168Map` refused), Walbro
(`104`), `20256Map` (`ident 0x02561954`, `typT=66`, `valid_mod=4`), `eAddr[29]`
(`0x0005EC9D`, `typT=62`), files whose embedded block table disagrees with
`EBLOC`, files with colliding/out-of-bounds/uncovered `ValidMod` pointers, and
files carrying a non-zero trailing trim payload (`>= 12,292` bytes) — are
refused for checksum repair and editing.

## Container Format & Checksums

- **Obfuscation (not self-inverse):** `key = u32le(raw[0:4]) | 0x80808080`,
  `prev = 0`. Decrypt: `p = c ^ prev ^ key[(i - 4) & 3]; prev = c`.
  Encrypt: `c = p ^ prev ^ key[(i - 4) & 3]; prev = c`.
- **Layout:** 28-byte header (`[14:16]` BE16 calibration sum, `[20:24]` BE32
  `ident`, `[22:24]` BE16 firmware sum, `[27]` `wheel_ref`), `u16le`
  description length, ASCII description, `b"nfo"`, `u8` block count, `count`
  little-endian `(u32 addr, u32 len)` pairs, contiguous block payload, 8-byte
  trailer `(u32le sum_a, u32le sum_b)`, and optional trailing suffix (8 zero
  bytes on `20207Map.hex`). Gaps are filled with `0xFF`.
- **Fixed alignment bug:** The earlier standalone reader started reading
  payload at `count * 8 + 30` instead of `30 + desc_len + 4 + count * 8` (a
  +61-byte shift on `20207Map.hex`) and zero-filled gaps. All offsets now
  resolve to true ECU addresses (e.g. `TPS` at `0x55528`, `RPM` at `0x55550`,
  `F1` at `0x55590`).
- **Five-point verification (four-point when `valid_mod == 0`):**
  1. **Secondary `ValidMod` checksum** (when `valid_mod != 0`, per `IMap.ValidMod`
     and `Tune.chkMap[valid_mod - 1]`): classes `1, 3, 4, 5` sum two
     zero-terminated lists of 6 BE16 word offsets and store `(hi, lo)` bytes at
     `cal_base + row[0] + memo[cal_base + row[1] + 2*g]` / `+ 2*g + 1`
     (validated to be distinct, covered, and disjoint from pointers and summed
     words); classes `8..12` (`row[0] == 0x8000`) sum BE16 words across three
     `[start, end)` ranges (including `0xFF`-filled gaps) and store `(hi, lo)`
     at `cal_base + row[9]` / `row[10]`. Always updated **before** the
     calibration BE16 sum, matching `IMap.MapChecksum`.
  2. Calibration BE16 word sum over `[cal_base, cal_end - 2)` vs `cal_end - 2`
     (`0x3FFFE` or `0x5FFFE`, plus `0xAAAA` marker at `cal_end - 4`).
  3. Header calibration word at `header[14:16]` vs the same sum.
  4. Firmware BE16 word sum over `[fw_start, cal_base - 2)` vs `cal_base - 2`
     (`0x2FFFE` or `0x4FFFE`, plus `0xAAAA` marker at `cal_base - 4`) and
     `header[22:24]`. Firmware is **never** silently repaired; a corrupt
     firmware checksum causes repair/edit refusal.
  5. Dual `u32le` trailer byte sums: either `cal_base` split (`< cal_base` vs
     `>= cal_base`, matching bundled `20207Map.hex`: `0x016CD88F` /
     `0x00289C69`) or `cal_end` split (`< cal_end` vs `>= cal_end`, matching
     TuneECU 2.5.5 `encodeHex`). The active split is detected and preserved.
- **Registry integration:** Registered as `triumph_keihin_hex` in
  `guzzionboard.ecu_image_checksums` (`VERIFIERS`, `REPAIRERS`, and
  `ALGORITHM_METADATA`). Because the CBC-like XOR cipher propagates a single
  early byte change to EOF, `proposals()` and `inspect_and_propose()` compare
  and report spans in `decrypted-container` coordinate space.

## Tables & Scalars (All 22 Admitted `eAddr` Rows)

Per-row calibration-relative offsets (`MAP`, `TPS`, `RPM`, `iRPM`, `F*`, `L*`,
`I1..I4`, `AFR`) follow `Tune.eAddr` from `OpenShimFTDI@998e2f01`:

- **Standard 3-cyl (`eAddr` 17, 18, 19, 23, 24, 25, 26, 27, 28, 39; `0x50000`):**
  axes `MAP 0x5500`, `TPS 0x5528`, `RPM 0x5550`, `iRPM 0x8790`; `F1..F3`
  `0x5590/0x5A90/0x5F90`; `L1..L3` `0x6990/0x6E90/0x7390`; `I1..I4`
  `0x87D0/0x8CD0/0x91D0/0x96D0`; `AFR 0xAFD0` (11 tables).
- **Standard 2-cyl (`eAddr` 32; `0x50000`):** same axes, `F1..F2`, `L1..L2`,
  `I1..I4`, `AFR 0xAFD0` (9 tables; no `speedo_adjust`).
- **Shifted 3-cyl (`eAddr` 20, 21, 22, 30; `0x50000`):** `iRPM 0x8C90`,
  `I1..I4 0x8CD0/0x91D0/0x96D0/0x9BD0`, `AFR 0xB4D0` (11 tables).
- **Shifted 2-cyl (`eAddr` 33, 34; `0x50000`):** same shifted ignition/AFR,
  `F1..F2`, `L1..L2` (9 tables).
- **Early `0x30000` 3-cyl (`eAddr` 16, Speed Triple 1050 `<=281465`):** axes
  `MAP 0x8004`, `TPS 0x802C`, `RPM 0x8054`, `iRPM 0xAD94`; `F1..F3`
  `0x8094/0x8594/0x8A94`; `L1..L3` `0x9494/0x9994/0x9E94`; `I1..I4`
  `0xB2D4/0xB7D4/0xBCD4/0xADD4`; `AFR 0xC1D4` (11 tables).
- **Early `0x30000` 4-cyl (`eAddr` 35, 36, Daytona 600/650):** axes with
  `iRPM 0xA894`; `F1..F4` (`+0x8F94`); `L1..L4` (`+0xA394`); `I1..I4`
  `0xADD4/0xB2D4/0xB7D4/0xA8D4`; `AFR 0xBCD4` (13 tables).
- **Early `0x30000` 3-cyl (`eAddr` 37, 38, Rocket III / Classic):** same as
  `eAddr[35]` with `F1..F3` and `L1..L3` (11 tables).

Ignition tables are labelled `I (1st)`, `I (2nd)`, `I (3-6th)`, `I (N)` on
`eAddr` 23–28 (`typT` 32, 33, 40, 41, 42, 48) and `I1`, `I2`, `I3`, `I (N)` on
all other admitted rows. `F*`/`L*` are unscaled `u16be` (preserving legacy
`eAddr[15..18]` / `eAddr[11..14]` naming; note TuneECU's `ISOMain` maps
`eAddr[11..14]` to TPS and `eAddr[15..18]` to MAP), `I*` are signed `i16be`
(`raw / 10.0` °BTDC), and `AFR` is `u16be` (`raw / 100.0` AFR).

- **Scalars (`u16be`):** `rev_limit` (RPM), `thermo_fan` (`raw / 10.0` °C),
  `speedo_adjust` (ratio against `RWHEEL[header[27]]`; `0` is rejected; absent
  on `eAddr[32]`). On `eAddr[25]` (`20207Map.hex`): `0x5061C` (`13325` RPM),
  `0x5226E` (`1030` = `103.0` °C), `0x533A2` (`3724` = `0.0%` vs `RWHEEL[7]`).
  Non-`eAddr[25]` scalar edits require `allow_source_derived_scalars=true`.
  Scalar edits modify only the primary `u16be` cell (trailing TuneECU
  `ApplyParams` companion words are left untouched).
- **Untouched bytes:** Firmware, axes, `F-L` switch, idle speed, second
  throttle, device flags, and `0x535B4` (`1` on `20207Map.hex`) are preserved
  verbatim (unlike TuneECU's load path, which zeroes `0x535B4`).

## CLI Usage

```bash
# Inspect summary (or add --table F1 for the 32x20 grid, or --text)
python -m guzzionboard triumph-hex inspect guzzionboard/xdfs/triumph/20207Map.hex --text

# Verify all four checksums (exit 0 valid, 1 invalid/unsupported, 2 error)
python -m guzzionboard triumph-hex verify guzzionboard/xdfs/triumph/20207Map.hex

# Preview an edit without writing
python -m guzzionboard triumph-hex build guzzionboard/xdfs/triumph/20207Map.hex \
  --edits '[{"kind":"table","name":"F1","row":0,"col":0,"raw":330},{"kind":"scalar","name":"rev_limit","raw":13500}]'

# Write a checksum-updated offline copy plus JSON manifest (never overwrites source)
python -m guzzionboard triumph-hex build guzzionboard/xdfs/triumph/20207Map.hex \
  --edits '[{"kind":"scalar","name":"rev_limit","raw":13500}]' \
  --expected-source-sha256 33617bfe541972d40cbf10700c54cd9ed7d4e3179f10b3e7e37156fd10b301cf \
  --out /tmp/20207-edited.hex --manifest /tmp/20207-edited.json

# Export a 64 KiB calibration .bin (0x50000..0x60000) and matching TunerPro 1.60 .xdf
python -m guzzionboard triumph-hex export-xdf guzzionboard/xdfs/triumph/20207Map.hex \
  --output-dir /tmp/20207-xdf
```

## Local HTTP API

`POST /api/tools/triumph-hex` (loopback only; local regular files `<= 8 MiB`,
absolute `path`, symlink-safe):

- `action: "inspect"` — `path`, optional `table`.
- `action: "verify"` — `path`.
- `action: "preview"` — `path`, `edits`, optional `expected_source_sha256`,
  optional `allow_source_derived_scalars`. Returns `output_sha256`, `changes`,
  and before/after checksums with `writes_file: false`.
- `action: "build"` — `path`, non-empty `edits`, `expected_source_sha256`,
  `expected_output_sha256`, `confirm: "BUILD RESEARCH TRIUMPH HEX"`, optional
  `allow_source_derived_scalars`. Writes an atomic `0600` `.hex` copy and JSON
  manifest under `data_root()/research/triumph-hex/`.
- `action: "export-xdf"` — `path`, optional `title`. Writes `.xdf` and `.bin`
  under `data_root()/research/triumph-hex/`.

## Readiness Reporting

In `guzzionboard.tune_readiness.readiness_report()` and `scripts/tune_bench.py
readiness`, this tool is listed under `container_editors` rather than folded
into flat-binary XDF `tunable_offline` counts.

## Provenance & License

- Format specification, block tables, `eAddr` / `mType` metadata, and `rWheel`
  constants are derived clean-room from
  [`AGroupOfBears/OpenShimFTDI`](https://github.com/AGroupOfBears/OpenShimFTDI/tree/998e2f01874f147b0829d4fdfb1481591c644255)
  commit `998e2f01874f147b0829d4fdfb1481591c644255` (`GPL-3.0`, compatible with
  this repository's `AGPL-3.0`).
- Bundled regression binary: `guzzionboard/xdfs/triumph/20207Map.hex`
  (254,923 bytes, SHA-256
  `33617bfe541972d40cbf10700c54cd9ed7d4e3179f10b3e7e37156fd10b301cf`).
