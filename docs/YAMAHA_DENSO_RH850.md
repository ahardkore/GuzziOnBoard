# Yamaha Denso RH850 (`BBP-H594A`, 1 MiB padded) offline guide

Offline verifier, checksum repairer, inline-map inspector, bounded editor, and
TunerPro 1.60 XDF exporter for the **Yamaha Aerox 155 VVA Connected** Denso
RH850 ECU (`BBP-H594A-01` STD and `BBP-H594A-11` ABS).

* **Modules:** `guzzionboard/yamaha_denso_rh850.py`,
  `guzzionboard/yamaha_denso_rh850_tune.py`
* **Checksum family:** `yamaha_denso_rh850` in
  `guzzionboard/ecu_image_checksums.py` (**distinct** from `yamaha_mt`)
* **Catalog profile:** `yamaha_denso_rh850_offline`
  (`guzzionboard/catalog/ecus/yamaha_denso_rh850_offline.json`)
* **CLI:** `python -m guzzionboard yamaha-denso-rh850 {inspect|verify|build|export-xdf} ...`
* **API:** `POST /api/tools/yamaha-denso-rh850`
  (`confirm="BUILD RESEARCH YAMAHA DENSO RH850 BIN"`)
* **Safety flags:** `flash_ready=false`, `hardware_tested=false`. No CAN, UDS,
  K-Line, or serial transport is opened, and **no firmware binary is bundled**.

## 1. Supported calibrations and image layout

Only **1 MiB (`0x100000` = 1,048,576 bytes)** padded readouts consisting of
768 KiB active RH850 code flash (`0x00000..0xBFFFF`) followed by an all-`0xFF`
256 KiB tail (`0xC0000..0x100000`) are accepted. Trimmed 768 KiB (`0xC0000`)
readouts are refused until a real 768 KiB dump is inspected.

| Part number | Model | SW ID (`0xBF080`) | HW ID (`0xBFB10`) | Build string (`0xA7800`) | `@0xBFBFC` | Reference SHA-256 (external, not bundled) |
| --- | --- | --- | --- | --- | --- | --- |
| `BBP-H594A-01` | Aerox 155 VVA Connected STD (2020–2024) | `3X30Y051` | `BBP1` | `X30STD-191224-500I-00_20k` | `0x90A34F23` | `cac271d6b1c33c1f21ae28f4c420b814a0c3b0d99e1781fbe2e25dfbc949a57c` |
| `BBP-H594A-11` | Aerox 155 VVA Connected ABS (2021–2024) | `3X30Y061` | `BBP2` | `X30ABS-191224-500I-00_20k` | `0x1C413EFC` | `ea391447ed21cef8c3de511477b4cf868647056360047bf9e320eb4d7258604d` |

Both images are identical in code flash (`0x00000..0x7DD77`) and differ in
exactly **23 bytes** across calibration, identity, and checksum (`0x8046D`,
`0xA73DD`, `0xA7716`, `0xA77B4`, `0xA7803..0xA7805` `STD`→`ABS`,
`0xB618E..0xB6191`, `0xB619A..0xB619B`, `0xB61AC..0xB61AD`, `0xB61E8`,
`0xBF086` `5`→`6`, `0xBFB0F` `0x01`→`0x41`, `0xBFB13` `1`→`2`, and the 4-byte
checksum word `0xBFBFC..0xBFBFF`).

### Why `yamaha_mt` refused these images

`yamaha_mt` checks a whole-image **BE16** word sum against `0x5AA5` (1 MiB) or
`0xE81F` (896 KiB), gated on an 8-character `Y`-terminated software ID at
`end - 16` and a `64 02` trailer. `BBP-H594A-01` and `-11` end in 256 KiB of
`0xFF`, so `yamaha_mt` and `yamaha_denso_rh850` are strictly disjoint.

The earlier 2026-12-09 note in [EXTERNAL_MOTORCYCLE_RESEARCH.md](EXTERNAL_MOTORCYCLE_RESEARCH.md)
examined only the first 16 bits at `0xBFBFC` (`0x90A3` / `0x1C41`) against a
zero target. Reading the full **32-bit big-endian** word against Denso's RH850
target `0x5AA55AA5` (the same target used by Field 3b of `suzuki_denso_rh850`)
over the header-declared range `[0x00000, 0xBFE00)` solves both dumps exactly.

## 2. Checksum and boot-gate evidence (RH850 machine code)

Every active check in `BBP-H594A-01` and `-11` is corroborated both empirically
(two independent 32-bit hits plus the 23-byte diff balancing `0x74621027 +
0x8B9DEFD9 ≡ 0 mod 2³²`) and directly in the plaintext RH850 code:

1. **Primary bootloader (`[0x00000, 0x10000)`, read-only):**
   `PBL_RH_TMC_010B_S Ver1.40r2` (`0x00030`) with `DEN\x00` marker at `0x0FF80`
   (and CAN/UDS response ID `0x7E8` at `0x0F8F0`). The BE32 word at `0x0FFFC`
   (`0x3B62D811` in both dumps) balances the bootloader so
   `sum32be(buf[0x00000:0x10000]) == 0x00000000`.
2. **Self-describing header (`0xBF080..0xBF0A1`):**
   8-byte ASCII SW ID followed by six `u32le` words:
   `[0x00010000, 0x000BEFFC, 0x000BEFFF, 0x000BFEFF, 0x000BFBFC, 0x000BFDFF]`
   (`app_start`, `…`, `checksum_addr`, `sum_end_inclusive`) and ASCII `00`.
3. **Application and full-ROM BE32 sum (`[0x00000, 0xBFE00)`):**
   * Routine `0x52BE0` (called from `0x5D276`) sums `u32be` words from
     `0x00000000` through `0x000BFDFF` inclusive in a 4-word unrolled loop
     using `bsw` (`0x52BEE`, `0x52BF6`, `0x52BFE`, `0x52C06` — the **only four**
     `bsw` instructions in the entire firmware). `0x5D27A` compares `r10` to
     `0x5AA55AA5` and stores `setf z` (`1` = pass) at RAM `0xFEDFBAF9`.
   * Routine `0x45A8E` / `0x46532` runs an incremental 4-byte-per-tick pass over
     the same `[0x00000000, 0x000BFDFF]` range using byte-wise `u32be` helper
     `0x15310` (its sole caller).
   * Because the PBL sums to `0x00000000`, `sum32be([0x10000, 0xBFE00))` and
     `sum32be([0x00000, 0xBFE00))` both equal `0x5AA55AA5`.
4. **PBL boot-validity stamps (`0x0531E` / `0x0530A`):**
   * `u32le(0xBF9F8) == 0x5AA5A55A` and `u32le(0xBF9FC) == 0xA55A5AA5`
   * `u32le(0xBFE00) == 0x5AA5A55A`
   * `u32le(0xBFDE0)` (entry pointer, `0x00010000`) is word-aligned in
     `[0x10000, 0xC0000)` and points to a non-`0xFFFFFFFF` word
   * `u32le(0xBFF00) == 0x00000001` (checked at `0x08792` / `0x087D2` / `0x087F0`)
5. **No secondary CRC or signature observed:**
   No CRC-16 or CRC-32 lookup table was found in `0x00000..0xC0000`, every
   non-`0xFF` run in `0xBF000..0xC0000` is accounted for above, and no other
   checksum byte changed across the 23-byte `-01` vs `-11` delta.

**Repair safety invariant:** `repair_checksum` **only** writes the 4 bytes at
`0xBFBFC..0xBFBFF`. If `sum32be([0x00000, 0x10000)) != 0`, or if any HW ID,
header word, boot stamp, entry pointer, or the blank upper tail is invalid,
repair is refused so a corrupted bootloader cannot be silently masked.

## 3. Master calibration table, scalars, and discrepancies vs the older recovered XDF

### 3.1 Master pointer container (`0xA7800`) and type-flag table (`0x082778`)

Direct RH850 disassembly of both `BBP-H594A-01` and `-11` reveals the ECU's
authoritative calibration directory immediately after the 32-byte ASCII build
string at `0xA7800`:

| Offset | Field | Value (`-01` & `-11`) | Firmware consumer |
| --- | --- | --- | --- |
| `0xA7820` | `u16le n3d` | `77` | `0x3D4F2`, `0x52A08` (offset into `0x082778` for 2D flags) |
| `0xA7822` | `u16le n2d` | `159` | `0x3D4EE` |
| `0xA7824` | `u32le p_sc` | `0x000A7000` | Scalar block copied by `0x528AA` (called from `0x164A0`) to RAM `0xFEDE8000` (`[0xA7000..0xA7718)` `0x718` B + `[0xA7718..0xA77D8)` `0x0C0` B via `0x151B4`) |
| `0xA7828` | `u32le p_dup` | `0x000A7BDC` | Mirror of `p3d + p2d` (236 × `u32le`, ending at `0xA7F8C`) |
| `0xA782C` | `u32le p3d[77]` | `0xA92B0..0xB4E68` | 3D lookup `0x52A86` (at `0x52A9C`; wrapper `0x52BCC`) |
| `0xA7960` | `u32le p2d[159]` | `0xA7F8C..0xB55C4` | 2D lookup `0x529B8` (at `0x529C8`; wrapper `0x52A74`) |
| `0xA7BDC` | `u32le p_dup[236]` | exact copy of `p3d + p2d` | Checked by `0x3D4E6` (called from `0x3D55E`), writing fault flag RAM `0xFEDF939F` |
| `0x082778` | `u8 flags[236]` | `{0x00, 0x01, 0x10, 0x11}` | `0x082778 + idx` (3D, at `0x52B1E`), `0x082778 + n3d + idx` (2D, at `0x52A0C`) |

Every one of the **236** tables is 4-byte aligned, unique, non-overlapping in
`[0xA7F8C, 0xB6000)`, and uses **signed `i16le`** non-decreasing axis
breakpoints (`0x528E6` sign-extends inputs via `sxh` and reads breakpoints with
`sld.h`):

* **3D:** `[u16le nx][nx × i16le x][u16le ny][ny × i16le y][z…]` (`nx ∈ 5..30`, `ny ∈ 3..31`)
* **2D:** `[u16le nx][nx × i16le x][z…]` (`nx ∈ 3..24`)

The 236-byte flag table at `0x082778` yields **0 / 236** width mismatches
against next-pointer spacing across both dumps:

| Flag byte | Type | 3D count | 2D count | Runtime load in `0x529B8` / `0x52A86` |
| --- | --- | --- | --- | --- |
| `0x00` | `i16le` | 23 | 77 | `ld.h` / `sld.h` + `sxh` into signed linear interp `0x5298A` |
| `0x10` | `u16le` | 14 | 30 | Same `ld.h` / `sld.h` + `sxh` (0/44 stock tables exceed `32767`; editor caps edits at `32767`) |
| `0x01` | `i8` | 6 | 4 | Bit 4 clear (`shr 5` + `bnl` at `0x52A48` / `0x52B7A`) → `ld.b` / `sld.b` (signed) |
| `0x11` | `u8` | 34 | 48 | Bit 4 set (`shr 5` + `bl` at `0x52A48` / `0x52B7A`) → `ld.bu` / `sld.bu` (unsigned) |

`parse_master_table` replaces the legacy unsigned heuristic
`scan_inline_3d_maps` (retained for compatibility), which found 70 hits =
**67 real 3D tables + 3 false positives** inside 2D tables (`0xB50CA` at
`2D[17]+10`, `0xB53D8` at `2D[125]+8`, `0xB542C` at `2D[126]+8`) and missed
**10 real 3D tables** (`3D[5,6,17,18,28,42,45,46,47]` with negative `i16le`
axes, plus `3D[32]` at `0xAF788` with `ny=3`). `verify_image` and `apply_edits`
fail closed if `p_dup` disagrees with `p3d + p2d` or if `0x082778` contains an
unexpected flag byte.

### 3.2 Named 3D maps (10 editable)

Ten named 3D maps (identical across `-01` and `-11`) are validated against
`p3d[table_index]` and `0x082778[table_index]` and exposed for bounded editing
(`±15%` / `±5` min for fuel/pressure `cell`/`scale`; `±5.0°` / `±50` raw for
signed ignition `cell`/`offset`):

| Index | Name | Header | Data `z` | Shape | Flag / Type | X axis | Y axis | Stock range | Compact |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `3D[0]` | `fuel_correction_1` | `0xA92B0` | `0xA9326` | 31×26 | `0x00` `i16le` | TPS 5.0–93.0% | RPM 3000–10800 | 5372–10400 | yes |
| `3D[2]` | `fuel_correction_2` | `0xA9A98` | `0xA9B0E` | 31×26 | `0x00` `i16le` | TPS 5.0–93.0% | RPM 3000–9918 | 5400–10432 | yes |
| `3D[7]` | `pressure_1` | `0xAA5A4` | `0xAA5E4` | 15×15 | `0x01` `i8` | TPS 0.6–85.4% | RPM 2000–10600 | 3–12 | no |
| `3D[8]` | `pressure_2` | `0xAA6C8` | `0xAA708` | 15×15 | `0x01` `i8` | TPS 0.6–85.4% | RPM 2000–10600 | 3–18 | no |
| `3D[9]` | `fuel_iap_1` | `0xAA7EC` | `0xAA86A` | 31×30 | `0x10` `u16le` | MAP 16–120 kPa | RPM 800–10000 | 139–1782 | yes |
| `3D[10]` | `fuel_tps_1` | `0xAAFB0` | `0xAB02E` | 31×30 | `0x10` `u16le` | TPS 0.0–85.0% | RPM 800–10000 | 152–1700 | yes |
| `3D[11]` | `fuel_tps_2` | `0xAB774` | `0xAB7F2` | 31×30 | `0x10` `u16le` | TPS 0.0–85.0% | RPM 1400–10000 | 230–1792 | yes |
| `3D[12]` | `fuel_iap_2` | `0xABF38` | `0xABFB6` | 31×30 | `0x10` `u16le` | MAP 16–120 kPa | RPM 1400–10000 | 149–2126 | yes |
| `3D[30]` | `ignition_timing_1` | `0xAEA00` | `0xAEA76` | 31×26 | `0x00` `i16le` | TPS 0.0–90.0% | RPM 1500–10012 | 0.0–62.0° BTDC | yes |
| `3D[31]` | `ignition_timing_2` | `0xAF0C4` | `0xAF13A` | 31×26 | `0x00` `i16le` | TPS 0.0–90.0% | RPM 1500–10012 | −3.0–60.0° BTDC | yes |

### 3.3 Firmware-verified rev limiter and scalar block (`0xA7000..0xA77D8`)

Routine `0x311F4` computes the active RPM rev-limit threshold in RAM
`0xFEDF8F18` from the operating-mode word `0xFEDF95E4` (the same flag that
selects `fuel_tps_1` vs `fuel_tps_2` at `0x19C50`):

* When `0xFEDF95E4 == 1`, `0x312F4` reloads ramp timer `0xFEDF8F1A = 0xA70C8`
  (`500`) and `0x31220` loads `rev_limit_mode1` (`0xA70C6`, `9900` RPM).
* When `0xFEDF95E4 != 1`, `0x31314` decrements the timer toward `0` and
  `0x3124C..0x31268` interpolates down toward `rev_limit_mode0` (`0xA70C4`,
  `9000` RPM) using unsigned `zxh(mode1 - mode0)` at `0x31264`.
* When engine RPM (`0xFEDF8BD8`) reaches `limit_rpm`, `0x3129E` sets
  `stage = min(8, (RPM - limit_rpm) / 0xA70CA)` (`25` RPM/stage) and calls
  `0x311A6`, which indexes the 9-stage rotating 8-bit bitmask table `2D[45]`
  (`rev_limit_cut_pattern` at `0xA8640`: `0xFF, 0xFF, 0xFF, 0xFF, 0x7F, 0x11,
  0x01, 0x01, 0x00`) with rotating mask `0xFEDF8F1E` (`0x80 → 0x01`) and
  updates fuel-cut flag `0xFEDF8F1C` (read at `0x19078`, `0x1911A`, `0x34F3A`)
  and `rev_limit_active` `0xFEDF8F1D`. Stage 8 (`0x00`, 0/8 fire) hits at
  `+200` RPM (`9200` RPM in mode 0, `10100` RPM in mode 1).

| Scalar | Flash | RAM | Type | Stock | Editable | Notes |
| --- | --- | --- | --- | --- | --- | --- |
| `rev_limit_mode0` | `0xA70C4` | `0xFEDE80C4` | `u16le` | `9000` RPM | **yes** (`±1000`, `6000..12000`) | Base threshold (`0xFEDF95E4 != 1`); editor enforces `mode0 <= mode1` |
| `rev_limit_mode1` | `0xA70C6` | `0xFEDE80C6` | `u16le` | `9900` RPM | **yes** (`±1000`, `6000..12000`) | Mode-1 threshold (`0xFEDF95E4 == 1`); exported as `<XDFCONSTANT>` |
| `rev_limit_ramp_ticks` | `0xA70C8` | `0xFEDE80C8` | `u16le` | `500` | read-only | Mode-1 → mode-0 ramp timer reload (`0x31260`/`0x31306`) |
| `rev_limit_step_rpm` | `0xA70CA` | `0xFEDE80CA` | `u16le` | `25` | read-only | RPM/stage divisor into `2D[45]` (`0x312A2`) |
| `overrev_latch_rpm` | `0xA70CC` | `0xFEDE80CC` | `u16le` | `12000` RPM | read-only | Returned by `0x31320`, checked at `0x2F350`/`0x2F386` → `0xFEDF8E60` |
| `overrev_counter_reset_rpm` | `0xA7512` | `0xFEDE8512` | `u16le` | `9400` RPM | read-only | Hysteresis reset for `0xFEDF939A` / counter `0xFEDF9394` (`0x3D34A`) |
| `abs_present_flag` | `0xA77B4` | `0xFEDE87B4` | `u8` | `0` (`-01`) / `1` (`-11`) | read-only | ABS variant flag (`0x3A468..0x3B5F6`) |

### 3.4 Discrepancies vs the older recovered community XDF

Direct binary and RH850-code inspection identified eight discrepancies in
`guzzionboard/recovered-xdfs/yamaha_aerox155_bbp_h594a_v0.1.xdf` (left
untouched for existing test continuity):

1. `ignition_timing_2` contains **50 negative cells** down to `-30` (`-3.0°`);
   the older XDF omits the signed flag (`0x02` instead of `0x03`).
2. `pressure_1` (`3D[7]`) and `pressure_2` (`3D[8]`) are **signed `i8`** (flag
   `0x01`, loaded via `ld.b` at `0x52B7E`), not unsigned `u8` (and
   `fuel_correction_1`/`2` carry flag `0x00` `i16le`).
3. `Fuel :: TPS Mode 1` and `Fuel :: IAP Mode 1` had their `MAP`/`TPS` axis
   unit labels swapped relative to their actual `[0..850]` vs `[1600..12000]`
   breakpoints.
4. `Lamda :: 1` and `2` (`0xAE44C`, `0xAE570`) are `15×15` (`nx=15`, `ny=15`),
   not `14×16`; the older XDF started `x` on the `nx` count word and `y` two
   bytes late.
5. `Limiter 2` (`0xA70D6` = `9000`, `0xA70D8` = `9900`) is **not** a fuel-cut
   rev limiter: `0x1A2C4` uses those words to gate the two extra-rich over-rev
   enrichment maps `3D[21]` (`0xAD5DC`, `y=8950..9129`) and `3D[22]`
   (`0xAD978`, `y=9850..9929`).
6. `Limiter 3` (`0xA8186`) and `Limiter 4` (`0xA81B2`) are **not** standalone
   rev limiters: they point to `z[0..1]` (`10000, 10000`) of two 10-point 2D
   curves (`2D[4]` at `0xA8170` and `2D[7]` at `0xA819C`, `x=0..800`, called at
   `0x18AEC`/`0x18BF6` alongside baro curve `2D[9]`).
7. `SVL Limiter 1` (`0xA70E0` = `9900`) and `SVL Limiter 2` (`0xA71E8` = `9900`)
   are upper bounds of two RPM enable windows (`3000 < RPM < 9900` with
   `0xA70DE=3000` at `0x30B52..0x30B64`, and `2000 <= RPM <= 9900` with
   `0xA71E6=2000` at `0x34442..0x34454`).
8. `VVA Control` (`0xA87BA`) is `z[0..7]` (`6000..9000`) of `2D[57]`
   (`0xA87A8`), which `0x33478` looks up with barometric pressure
   `0xFEDF8D04` (`70..110 kPa`, same axis variable as `2D[9]`) and `0x33510`
   compares only when `RPM < 3100` (`0xA71D2`) and `TPS < 0.6%` (`0xA71D4`),
   not as a high-RPM VVA solenoid switch.

All O2/lambda/AFR-index tables (`0xADD14`, `0xAE0B0`, `0xAE44C`, `0xAE570`),
over-rev enrichment thresholds (`0xA70D6`/`0xA70D8`), and the mislabeled XDF
entries above are excluded from editing here.

## 4. Usage examples

```bash
python -m guzzionboard yamaha-denso-rh850 inspect /abs/path/BBP-H594A-01.bin --text
python -m guzzionboard yamaha-denso-rh850 verify /abs/path/BBP-H594A-01.bin
python -m guzzionboard yamaha-denso-rh850 build /abs/path/BBP-H594A-01.bin \
  --edits '[{"kind":"offset","map":"ignition_timing_2","delta_raw":-10},{"kind":"scalar","name":"rev_limit_mode1","rpm":10200}]'
python -m guzzionboard yamaha-denso-rh850 export-xdf /abs/path/BBP-H594A-01.bin \
  --out /abs/path/aerox155.xdf --all-maps
```

## 5. Provenance and limits

* **External dumps consulted (never bundled):**
  `kaivyy/ApexECUVault@9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b` (MIT mirror;
  byte-identical to
  `AutotronicCommunity/YAMAHA-AEROX-XDF--BIN@e2a30fc3b9a166c59c922d68b55e3ea8a3b5198d`,
  no license declared). All Python code in this repository is clean-room; no
  binary or unlicensed XDF content is copied.
* **Not claimed:** hardware-tested flashing (`hardware_tested=false`,
  `flash_ready=false`), support for trimmed 768 KiB dumps, support for other
  Yamaha `H594A` / `PBL_RH_TMC` ECUs (e.g., NMAX `B6H`, R15 `BBD`),
  bootloader repair, or verification of code-flash edits (`0x10000..0x7DD77`
  was identical between `-01` and `-11`).
