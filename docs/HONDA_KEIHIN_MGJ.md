# Honda Keihin CBF1000F / CBF1000FA SC64 (`38770-MGJ-D02`)

Clean-room offline verifier, inspector, bounded calibration editor, and TunerPro
1.60 XDF exporter for the verified 256 KiB big-endian **Renesas M32R** stock
readout `38770-MGJ-D02` (`MGJA206`, CBF1000F / CBF1000FA SC64, 2010–2016):

- **Profile ID:** `honda_cbf1000f_mgj_offline` (`guzzionboard/catalog/ecus/honda_cbf1000f_mgj_offline.json`)
- **CLI:** `python -m guzzionboard honda-keihin-mgj {inspect|verify|build|export-xdf}`
- **HTTP API (local only):** `POST /api/tools/honda-keihin-mgj`
- **Status:** `flash_ready = false`, `hardware_tested = false` (offline file
  tool only; no K-Line, CAN, serial transport, or seed/key exchange). See
  [PHYSICAL_WRITE_POLICY.md](PHYSICAL_WRITE_POLICY.md).
- **No proprietary binaries bundled:** Users supply their own raw 256 KiB `.bin`
  readout. The external file is byte-identical between
  `kaivyy/ApexECUVault@9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b` (MIT) and
  `aeaphichart/HondaECU-1@b59ae98baf092def23d7c34d5ef5f43bd6aba952` (GPL-3.0;
  directory labeled `CB1000F_MGJ_2010-2012`, while Honda OEM part
  `38770-MGJ-D02` fits the 2010–2016 CBF1000F / CBF1000FA SC64).

---

## 1. Verified stock calibration

Images are keyed strictly by `(sw_id_8bytes, ecm_id_5bytes)` on 256 KiB dumps
after checking the reset branch (`0xFF000048`), 55 M32R instruction anchor
words, cylinder-group table `[0,1,1,0]` (`@0x20B9A`), ignition bank thresholds
`(5, 3)` (`@0x346B3..0x346B4`), 3 monotonic axes, erased `0xFF` gaps
(`0x2E200..0x2E2DF` and `0x346D3..0x3FF3F`), `MIKRTH` marker (`@0x20155`),
ECMID suffix (`0x00` + 6 spaces), read-only config/flag bytes
(`0x3FF40..0x3FF45`), tail bitmask header (`0x3FFD0..0x3FFDB`), `pre_sw`
(`0x3FFDC..0x3FFDD`), 18-byte `0xFF` pad, and `tail-end-8-aaaa` envelope.

| Part number | SW ID (`0x3FFDE`) | `pre_sw` (`0x3FFDC`) | ECMID (`0x20181`) | Market / notes | Stock CS (`0x3FFF8`) | SHA-256 |
| --- | --- | --- | --- | --- | --- | --- |
| `38770-MGJ-D02` | `MGJA206 ` | `0101` | `0100B30101` | Market `01` (EU/ED; `fuel_map` max `6921`) | `0x63` | `ac2fc04efc57d4aad4bf183121d44c13849cd3f8874adf69cc5ca9b9f4fe1099` |

---

## 2. Checksum verification & single-map-set layout (M32R)

- **Boot checksum (`@0x01188`, called `@0x0016C`):** Sums `[0x00000, 0x04000)`
  mod 256 == `0`. **No bypass**; faults `0xC300`.
- **Startup app checksum (`@0x011CC`, called `@0x0017C`):** Sums
  `[0x04000, 0x40000)` (`10 x 0x6000`) mod 256 == `0`. Checks bypass bit 7 at
  `0x3FF44` (`and3 r2, r2, #0x0080`); faults `0xC300`.
- **Periodic checksum (`@0x01248`):** Sweeps `0x200` bytes/tick from `0x00000`
  wrapping at `0x40000`. Checks bypass bit 7 at `0x3FF44`; faults `0xC400`.
- **Tail & repair:** Checksum byte sits at `0x3FFF8`, followed by
  `FF FF FF AA AA AA AA` (`tail-end-8-aaaa`). Repair delegates to
  `guzzionboard.ecu_image_checksums.repair_honda_keihin` after verifying layout,
  boot sum == `0`, and `0x3FF44 & 0x80 == 0`.
- **Direct addressing (no `MS1`):** Unlike `MFN` and `MGM`, `MGJA206` stores a
  single map set referenced via direct M32R `ld24` immediates (no pointer-pair
  table); `0x2E200..0x2E2DF` and `0x346D3..0x3FF3F` are erased `0xFF`. Fuel and
  ignition map addresses match `MFN` `MS0`, while the `w0 = 0xFF000048`
  bootloader (`0de39e9dfafd393e...`), application code, `MIKRTH`/ECMID, and
  rev-limiter addresses are distinct.

---

## 3. Verified calibration addresses (25 entries)

| Item | Shape / type | Address | Direct `ld24` ref | Notes |
| --- | --- | --- | --- | --- |
| `tps_25` axis (RO) | `25 x u16be` | `0x2E2E0` | `0x0B0B4` | `0..799` |
| `rpm_35` axis (RO) | `35 x u16be` | `0x2E312` | `0x0B090` | `800..11000` RPM |
| `map_25` axis (RO) | `25 x u8` | `0x31A08` | `0x0B0D8` | `0..249` |
| `fuel_map_cyl1..4` | `35x25 u16be` | `0x2E358` (+`0x6D6`) | `0x0B7B8..0x0B82C` | Speed-density (MAP x RPM) |
| `fuel_tps_cyl1..4` | `35x25 u16be` | `0x2FEB0` (+`0x6D6`) | `0x0B71C..0x0B77C` | Alpha-N (TPS x RPM) |
| `ign_cyl1_bank_{hi,mid,lo}` | `35x25 u8` | `0x31A21`, `0x31D8C`, `0x320F7` | `0x0E3D0`, `0x0E3C8`, `0x0E3C0` | `hi` G5–G6, `mid` G3–G4, `lo` G1–G2 |
| `ign_cyl2_bank_{hi,mid,lo}` | `35x25 u8` | `0x32462`, `0x327CD`, `0x32B38` | `0x0E3F8`, `0x0E3F0`, `0x0E3E8` | Stock `hi == mid`, `lo` differs |
| `ign_cyl3_bank_{hi,mid,lo}` | `35x25 u8` | `0x32EA3`, `0x3320E`, `0x33579` | `0x0E3F4`, `0x0E3E4`, `0x0E3EC` | Clamped `0..255` `@0x0A03C` |
| `ign_cyl4_bank_{hi,mid,lo}` | `35x25 u8` | `0x338E4`, `0x33C4F`, `0x33FBA` | `0x0E3CC`, `0x0E3C4`, `0x0E3BC` | Pre-sync takes pair `min` |
| `ign_neutral` | `35x25 u8` | `0x34325` | `0x0E4B4` | Helper `0x05B94 != 0` (`@0x0E4A0`) |
| `ign_fallback` | `35x1 u8` | `0x34690` | `0x0E464` | Neutral / TPS-fault 1D curve |
| `ign_thr` (RO) | `2 x u8` | `0x346B3..0x346B4` | `0x0E4EC`, `0x0E554` | `[5, 3]` |
| `rev_limit_neutral` | `1x2 u16be` | `0x1F1F2` | `0x0DE74`, `0x0DE90` | `8600/8800` RPM (`gear == 0` `@0x0DD4C`, gated by `0x3FF40 & 1`) |
| `rev_limit_main` | `1x2 u16be` | `0x20298` | `0x0C630`, `0x0C624` | `10400/10500` RPM (`@0x0C620`) |
| `rev_limit_ign_offset` | `1x1 u16be` | `0x2092E` | `0x0E23C` | `+1000` RPM (`-> 11400/11500` `@0x0E230`) |

---

## 4. Edit bounds & exclusions

- **Fuel (`fuel_map_cyl1..4`, `fuel_tps_cyl1..4`):** `scale` `+-15%`, `cell`
  `+-15%` (min `+-20` raw), `0..65535`.
- **Ignition (`ign_*`, `ign_fallback`):** `offset` / `cell` `+-16` raw,
  `0..255` (matching `@0x0A03C` runtime clamp).
- **Rev limiters (`rev_limit_main`, `rev_limit_neutral`):** `rev_limit` pair
  `[resume_rpm, cut_rpm]`, main `6000..13000` RPM, neutral `4000..13000` RPM,
  `cut - resume >= 50`, max step `+-1500` RPM.
- **Ignition-cut offset (`rev_limit_ign_offset`):** `scalar`, `100..2000` RPM,
  max step `+-1000` RPM.
- **Exclusions:** 16 KiB bootloader `[0, 0x4000)`, code, axes, erased `0xFF`
  gaps (`0x2E200..0x2E2DF`, `0x346D3..0x3FF3F`), tail bitmask header / `pre_sw`
  / SW ID / checksum, `MIKRTH`, ECMID, config/flag bytes `0x3FF40..0x3FF45`
  (option byte `0x3FF40 = 0xDB` whose bit 0 enables the `@0x0DD1C` limiter
  dispatcher, immobilizer `0x3FF41 = 0x2B`, bypass `0x3FF44 = 0x31`), ignition
  bank thresholds, 30-byte all-`128` auxiliary block `0x346B5..0x346D2`, gear
  3–6 speed-cut state machine `0x1F1EC..0x1F1F0` (`3632/3712/3776` raw) and
  duty-cycle bytes `0x1F1F6..0x1F216` (`@0x0DEBC..0x0E128`), and
  emissions/exhaust-valve flags.

---

## 5. CLI & HTTP API examples

```bash
python -m guzzionboard honda-keihin-mgj verify /path/to/38770-MGJ-D02.bin
python -m guzzionboard honda-keihin-mgj inspect /path/to/38770-MGJ-D02.bin --text
python -m guzzionboard honda-keihin-mgj build /path/to/38770-MGJ-D02.bin \
  --edits '[{"kind":"rev_limit","map":"rev_limit_main","resume_rpm":10600,"cut_rpm":10700}]' \
  --out /tmp/mgj_mod.bin --manifest /tmp/mgj_mod.json
python -m guzzionboard honda-keihin-mgj export-xdf /path/to/38770-MGJ-D02.bin \
  --out /tmp/mgj_d02.xdf
```

`POST /api/tools/honda-keihin-mgj` (`inspect`, `verify`, `preview`, `build`,
`export-xdf`) is local-only (`501 demo_local_only` in the hosted demo). `build`
requires `confirm = "BUILD RESEARCH HONDA KEIHIN MGJ BIN"`,
`expected_source_sha256`, and `expected_output_sha256`, writing exclusive `0600`
`.bin` + `.json` files under `data_root()/research/honda-keihin-mgj/`.
