# Honda Keihin M16C/R8C Small-Bike (48 / 64 / 96 KiB, offline only)

Clean-room offline verifier, inspector, bounded calibration editor, and TunerPro
1.60 XDF exporter for **30 verified external** little-endian **Renesas
M16C/R8C** stock readouts across **15 SW-IDs** and **3 flash sizes**:

- **Profile ID:** `honda_keihin_m16c_offline` (`guzzionboard/catalog/ecus/honda_keihin_m16c_offline.json`)
- **CLI:** `python -m guzzionboard honda-keihin-m16c {inspect|verify|build|export-xdf}`
- **HTTP API (local only):** `POST /api/tools/honda-keihin-m16c`
- **Status:** `flash_ready = false`, `hardware_tested = false` (offline only).
- **Coexistence:** Leaves the legacy SHA-256-pinned `honda_keihin_offline`
  profiles (`honda_msx125_k26_911`, `honda_msx125_k26_sf`, `honda_crf110f_kyk`,
  `honda_z125m_k0f`) untouched. No proprietary binaries bundled.

## 1. Checksum & bootloader verification

All three flash sizes carry an **independent read-only 8 KiB bootloader** at
CPU `0x0E000..0x0FFFF` checked by `a2 00 e0 aa 00 00 75 c2 00 20` (`sum8 == 0`,
fault `0xC300`/`0xC302`), with boot bypass byte at CPU `0xFFD6` (`== 0x00`):

- **48 KiB (`49152` B, CPU base `+0x4000`):** boot `[0xA000, 0xC000)`, bypass
  `@0xBFD6`, SW-ID `@0x7601..0x7609`, app checksum `@0x7600` (`m16c-cal-header-0x7600`).
- **64 KiB (`65536` B, CPU base `+0x8000`):** boot `[0x6000, 0x8000)`, bypass
  `@0x7FD6`, SW-ID `@0x0001..0x0009`, app checksum `@0x0000` (`m16c-cal-header-0x0000`).
- **96 KiB (`98304` B, CPU base `+0x8000`):** boot `[0x6000, 0x8000)`, bypass
  `@0x7FD6`, SW-ID `@0x0001..0x0009`, app checksum `@0x0000` (`m16c-cal-header-0x0000`).

## 2. Verified calibrations (30 bins, 15 SW-IDs)

| Size | SW-ID | Grid | RPM unit | MAP | Part numbers (30 bins) |
| --- | --- | --- | --- | --- | --- |
| 48K | `KWWM30B` | `29x25` | Q16 | No | `38770-KVB-S53` (Click/Vario 110) |
| 48K | `KWWM30D` | `29x25` | Q16 | No | `38770-KZV-T03` (Super Cub 110), `38770-KYZ-T03` (Supra X 125), `38770-KWW-643` (Wave 110i) |
| 48K | `KWWM404` | `29x25` | Q16 | No | `38770-K26-911/931` (MSX125/Grom), `38770-K16-901/H01` (Scoopy i), `38770-KZL-C03` (Spacy/BeAT FI) |
| 64K | `K03S10A` | `29x25` | Q16 | No | `38770-K16-B61` (Scoopy i), `38770-K03-H01` (Wave 110i), `38770-K20-T01` (Zoomer-X), `38770-KYZ-T41` (Wave 125i), `38770-KZV-A61` (Super Cub 110) |
| 64K | `K03S203` | `29x25` | Q16 | No | `38770-K26-B13` (Grom SF), `38770-K73-T32` (Wave 125i / Supra X 125), `38770-K26-B02` (Grom SF) |
| 64K | `K03S301` | `29x25` | Q16 | No | `38770-K26-C31` (Grom SF), `38770-K58-T81` (Wave 110i) (+`ign_tps_fail`) |
| 64K | `K1MA101` | `29x29` | Q16 | No | `38770-K1M-T01` (Super Cub 110 TH; non-strict TPS tail `743x4`) |
| 64K | `K28J103` | `29x29` | Direct | Yes | `38770-KYK-D12` (CRF110F; 5 ign maps) |
| 64K | `K45N101` | `29x29` | Direct | Yes | `38770-K45-TA1` (CBR150R K45; 5 ign maps) |
| 64K | `K58M101` | `29x29` | Q16 | No | `38770-K58M-TC1-TH`, `38770-K58-TC2` (Wave 110i LED; +`ign_tps_fail`) |
| 64K | `K73K101` | `29x29` | Q16 | No | `38770-K73-T61` (Wave 125i LED; +`ign_tps_fail`) |
| 64K | `K76L102` | `29x25` | Q16 | No | `38770-K76-T62` (Super Cub 110i / Dream; +`ign_tps_fail`) |
| 96K | `K0FA103` | `29x29` | Q16 | No | `38770-K0F-A01/T01` (Monkey 125; +`fuel_tps_fail`) |
| 96K | `K26P102` | `29x25` | Q16 | No | `38770-K26-G01` (Grom JC92; +`fuel_tps_fail`) |
| 96K | `K94A102` | `29x29` | Direct | Yes | `38770-K94-T02` (CB150R ExMotion; 5 ign + `fuel_tps_fail`) |

The 8 additional 64 KiB bins (`KYZ-T41`, `KZV-A61`, `K26-B02`, `K58-T81`,
`K58M-TC1-TH`, `K58-TC2`, `K73-T61`, `K76-T62`) were verified externally
against `sirisakboy/file@185ce183` (no license declared; consulted under the
standing policy in [EXTERNAL_MOTORCYCLE_RESEARCH.md](EXTERNAL_MOTORCYCLE_RESEARCH.md);
none bundled). Candidate dumps with non-zero `sum8` (including `K2EA103`
`38770-K2E-T02`, `X58M101` `38770-K2J-T01`, `s1MA101` `38770-K2J-T01-003`,
`K15M101`, and stale copies of `K76-T62`, `KYZ-T41`, `K58-T81`, `K26-901`, and
`K45N101` 2019) are refused until a clean unmodified `sum8 == 0` readout is
available.

## 3. Anchors, inline rev limiters & exclusions

- Every axis and 2D map is verified against its exact 8-byte M16C/R8C 20-bit
  pointer load `eb 4f <lo16> eb 5f 00 00`.
- Inline rev limiters sit in code as `75 c1 <v0> 7e bf <bit16> (6c|68) 05 75 c1 <v1>`
  (non-contiguous, separated by 6 opcode bytes). `rev_limit_ign` stores
  `(cut, resume)` with `0x6C`; `rev_limit_fuel` stores `(resume, cut)` with
  `0x68`. `KWWM404` also carries `rev_limit_fuel_aux` (`0x54E5`/`0x54EF`),
  which is active on `38770-K26-911` (`9050/9250` RPM) and disabled
  (`65534/65535`, refused for editing) on `K26-931`/`K16`/`KZL`. XDF export
  emits separate `XDFCONSTANT`s so `7e bf` is never overwritten.
- Excluded: 8 KiB bootloaders, boot bypass bytes, code outside the verified
  inline rev-limiter immediates, axes, header/feature-flag bytes (`+0x0B..+0x0F`,
  e.g. O2 feedback / LTFT / tip-over), `KYK-D12` auxiliary data-table rev pair
  `@0x1E93` (kept in `CRF110F_KYK_D12_gob.xdf`), and checksum byte.
- Bounds: fuel `scale` `±15%` / `cell` `±max(15%, 20 raw)` (`0..65535`); ign
  `offset` / `cell` `±12` raw (`0..255`); rev limit `5000..14000` RPM,
  hysteresis `>= 50` RPM, step `±1500` RPM.

`POST /api/tools/honda-keihin-m16c` is local-only (`501 demo_local_only` in the
hosted demo) and requires `confirm = "BUILD RESEARCH HONDA KEIHIN M16C BIN"`.
