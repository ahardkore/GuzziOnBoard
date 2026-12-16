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

## 3. Inline 3D maps and discrepancies vs the older recovered XDF

Calibration tables in `[0xA7000, 0xBB030)` are self-describing inline blocks:
`[u16le nx][nx × u16le x][u16le ny][ny × u16le y][z…]`. `scan_inline_3d_maps`
detects **70** such headers on both `BBP-H594A-01` and `-11` (69 four-byte
aligned; `0xB50CA` is 2-byte aligned) and reports all 70 read-only without
guessing widths for unlabeled tables.

Ten candidate 3D maps (identical across `-01` and `-11`) are validated at
runtime (counts, monotonic axes, non-overlapping spans) and exposed for bounded
editing (`±15%` / `±5` min for fuel/pressure `cell`/`scale`; `±5.0°` / `±50`
raw for signed ignition `cell`/`offset`):

| Name | Header | Data `z` | Shape | Type | X axis | Y axis | Stock range | Compact |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `fuel_correction_1` | `0xA92B0` | `0xA9326` | 31×26 | `u16le` | TPS 5.0–93.0% | RPM 3000–10800 | 5372–10400 | yes |
| `fuel_correction_2` | `0xA9A98` | `0xA9B0E` | 31×26 | `u16le` | TPS 5.0–93.0% | RPM 3000–9918 | 5400–10432 | yes |
| `pressure_1` | `0xAA5A4` | `0xAA5E4` | 15×15 | `u8` | TPS 0.6–85.4% | RPM 2000–10600 | 3–12 | no |
| `pressure_2` | `0xAA6C8` | `0xAA708` | 15×15 | `u8` | TPS 0.6–85.4% | RPM 2000–10600 | 3–18 | no |
| `fuel_iap_1` | `0xAA7EC` | `0xAA86A` | 31×30 | `u16le` | MAP 16–120 kPa | RPM 800–10000 | 139–1782 | yes |
| `fuel_tps_1` | `0xAAFB0` | `0xAB02E` | 31×30 | `u16le` | TPS 0.0–85.0% | RPM 800–10000 | 152–1700 | yes |
| `fuel_tps_2` | `0xAB774` | `0xAB7F2` | 31×30 | `u16le` | TPS 0.0–85.0% | RPM 1400–10000 | 230–1792 | yes |
| `fuel_iap_2` | `0xABF38` | `0xABFB6` | 31×30 | `u16le` | MAP 16–120 kPa | RPM 1400–10000 | 149–2126 | yes |
| `ignition_timing_1` | `0xAEA00` | `0xAEA76` | 31×26 | `i16le` | TPS 0.0–90.0% | RPM 1500–10012 | 0.0–62.0° BTDC | yes |
| `ignition_timing_2` | `0xAF0C4` | `0xAF13A` | 31×26 | `i16le` | TPS 0.0–90.0% | RPM 1500–10012 | −3.0–60.0° BTDC | yes |

Direct binary inspection identified three errors in the older recovered
community XDF (`guzzionboard/recovered-xdfs/yamaha_aerox155_bbp_h594a_v0.1.xdf`,
left untouched for existing test continuity):

1. `ignition_timing_2` contains **50 negative cells** down to `-30` (`-3.0°`);
   the older XDF omits the signed flag (`0x02` instead of `0x03`).
2. `Fuel :: TPS Mode 1` and `Fuel :: IAP Mode 1` had their `MAP`/`TPS` axis
   unit labels swapped relative to their actual `[0..850]` vs `[1600..12000]`
   breakpoints.
3. The two tables at `0xAE44C` and `0xAE570` are `15×15` (`nx=15`, `ny=15`),
   not `14×16`; the older XDF started `x` on the `nx` count word and `y` two
   bytes late. In addition, `Limiter 3` at `0xA8186` starts inside a 10-point
   1D curve (`n=10`, `x=0..800`, `z=10000, 10000, 15953, …`) rather than a
   standalone RPM limiter scalar.

All O2/lambda/AFR-index tables (`0xADD14`, `0xAE0B0`, `0xAE44C`, `0xAE570`) and
unverified scalar limiter entries are excluded from editing here.

## 4. Usage examples

```bash
python -m guzzionboard yamaha-denso-rh850 inspect /abs/path/BBP-H594A-01.bin --text
python -m guzzionboard yamaha-denso-rh850 verify /abs/path/BBP-H594A-01.bin
python -m guzzionboard yamaha-denso-rh850 build /abs/path/BBP-H594A-01.bin \
  --edits '[{"kind":"offset","map":"ignition_timing_2","delta_raw":-10}]'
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
