# Honda Keihin CB1000R SC60 (`38770-MFN-D01` / `38770-MFN-F01`)

Clean-room offline verifier, inspector, bounded calibration editor, and TunerPro
1.60 XDF exporter for **2 verified** 256 KiB big-endian **Renesas M32R** stock
readouts of the CB1000R SC60 (`MFNA108`, 2008–2016):

- **Profile ID:** `honda_cb1000r_mfn_offline` (`guzzionboard/catalog/ecus/honda_cb1000r_mfn_offline.json`)
- **CLI:** `python -m guzzionboard honda-keihin-mfn {inspect|verify|build|export-xdf}`
- **HTTP API (local only):** `POST /api/tools/honda-keihin-mfn`
- **Status:** `flash_ready = false`, `hardware_tested = false` (offline file
  tool only; no K-Line, CAN, serial transport, or seed/key exchange). See
  [PHYSICAL_WRITE_POLICY.md](PHYSICAL_WRITE_POLICY.md).
- **Coexistence:** Leaves the existing `honda_pgmfi_research` `CB1000R` row in
  `vehicles.json` untouched.
- **No proprietary binaries bundled:** Users supply their own raw 256 KiB `.bin`
  readout. Both files are byte-identical between
  `AlexKovalevich/HondaECU@db0a6cb8e516aac2406a231380c93e258c722b7c` (GPL-3.0)
  and `kaivyy/ApexECUVault@9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b` (MIT).

---

## 1. Verified stock calibrations

Images are keyed strictly by `(sw_id_8bytes, ecm_id_5bytes)` on 256 KiB dumps
after checking the reset branch (`0xFF000044`), 38 M32R instruction anchor
words, 32 `(MS0, MS1)` ROM pointer pairs, ignition bank thresholds, monotonic
axes, `MIKRTH` marker (`@0x21C66`), ECMID suffix (`0x00` + 6 spaces), read-only
config/flag bytes (`0x3FF40..0x3FF45`), tail bitmask header (`0x3FFD0..0x3FFDB`),
`pre_sw` market bytes (`0x3FFDC..0x3FFDD`), 18-byte `0xFF` pad, and
`tail-end-8-aaaa` envelope.

| Part number | SW ID (`0x3FFDE`) | `pre_sw` (`0x3FFDC`) | ECMID (`0x21C92`) | Market / notes | Stock CS (`0x3FFF8`) | SHA-256 |
| --- | --- | --- | --- | --- | --- | --- |
| `38770-MFN-D01` | `MFNA108 ` | `0101` | `01006A0101` | Market `01` (EU/ED, full power; `fuel_map` max `7879`) | `0x55` | `0b9e643529f05cfb1e9b4eca62f0d663696e05fa6ca064d669e0487d6fc8a2ee` |
| `38770-MFN-F01` | `MFNA108 ` | `0301` | `01006A0301` | Market `03` (FR 78 kW / 106 ch restricted; `fuel_map` max `6865`) | `0x85` | `2b083f55551aca668e55564af6ff2b40094fbcbd67eebefb106a8d0be36b1a6a` |

`D01` and `F01` differ in 3,962 bytes total (all inside `MS0` calibration,
ECMID, `pre_sw`, and checksum byte); their 16 KiB bootloader (`9d2099bc87b9035b...`),
code, pointer pairs, axes, and the entire `MS1` block are byte-identical.

---

## 2. Checksum verification & `MS0` / `MS1` selector (M32R)

- **Boot checksum (`@0x01188`, called `@0x0015C`):** Sums `[0x00000, 0x04000)`
  mod 256 == `0`. **No bypass**; faults `0xC300` -> `bra.l 0x009C0`.
- **Startup app checksum (`@0x011CC`, called `@0x0016C`):** Sums
  `[0x04000, 0x40000)` (`10 x 0x6000`) mod 256 == `0`. Checks bypass bit 7 at
  `0x3FF44` (`and3 r2, r2, #0x0080`); faults `0xC300` -> `bra.l 0x009C0`.
- **Periodic checksum (`@0x01248`):** Sweeps `0x200` bytes/tick from `0x00000`
  wrapping at `0x40000`. Checks bypass bit 7 at `0x3FF44`; faults `0xC400`.
- **Tail & repair:** Checksum byte sits at `0x3FFF8`, followed by
  `FF FF FF AA AA AA AA` (`tail-end-8-aaaa`). Repair delegates to
  `guzzionboard.ecu_image_checksums.repair_honda_keihin` after verifying layout,
  boot sum == `0`, and `0x3FF44 & 0x80 == 0`.
- **Why `MS1` is excluded:** Every `(MS0, MS1)` pointer pair in
  `0x3ABE8..0x3ACC0` separates `MS0` and `MS1` by `+0x6484`, indexed by RAM byte
  `@(0xC2DA, r12)` (`r12 = 0x808000`). All three writes to `@(0xC2DA, r12)` in
  the binary (`0x05958`, `0x05968`, `0x05AAC`) store `#0` (even the debounce
  check at `0x05AB4..0x05ACC` jumps back to `0x05AA0`). `MS1` holds a vestigial
  unlocalized factory template (`16000/16032` RPM main rev limit, `3300/3500`
  RPM neutral, `2000` RPM ign offset, identical `6313` fuel peaks across all 4
  cylinders) and is strictly read-only.

---

## 3. Verified `MS0` calibration addresses (25 entries)

| Item | Shape / type | `MS0` address | Pointer pair (`MS0`, `MS1`) | Notes |
| --- | --- | --- | --- | --- |
| `tps_25` axis (RO) | `25 x u16be` | `0x2E2E0` | `0x3ABE8` (`0x34764`) | `0..799` |
| `rpm_35` axis (RO) | `35 x u16be` | `0x2E312` | `0x3ABF8` (`0x34796`) | `800..10700` RPM |
| `map_25` axis (RO) | `25 x u8` | `0x31A08` | `0x3ABF0` (`0x37E8C`) | `0..249` |
| `fuel_map_cyl1..4` | `35x25 u16be` | `0x2E358` (+`0x6D6`) | `0x3AC00..0x3AC18` | Speed-density (MAP x RPM) |
| `fuel_tps_cyl1..4` | `35x25 u16be` | `0x2FEB0` (+`0x6D6`) | `0x3AC20..0x3AC38` | Alpha-N (TPS x RPM) |
| `ign_cyl1_bank_{hi,mid,lo}` | `35x25 u8` | `0x31A21`, `0x31D8C`, `0x320F7` | `0x3AC40`, `0x3AC48`, `0x3AC50` | `hi` G5–G6, `mid` G3–G4, `lo` G1–G2 |
| `ign_cyl2_bank_{hi,mid,lo}` | `35x25 u8` | `0x32462`, `0x327CD`, `0x32B38` | `0x3AC58`, `0x3AC60`, `0x3AC68` | Verified `@0x0ECD4..0x0EF64` |
| `ign_cyl3_bank_{hi,mid,lo}` | `35x25 u8` | `0x32EA3`, `0x3320E`, `0x33579` | `0x3AC70`, `0x3AC78`, `0x3AC80` | Verified `@0x0ED00..0x0EF64` |
| `ign_cyl4_bank_{hi,mid,lo}` | `35x25 u8` | `0x338E4`, `0x33C4F`, `0x33FBA` | `0x3AC88`, `0x3AC90`, `0x3AC98` | Verified `@0x0ECA0..0x0EF64` |
| `ign_neutral` | `35x25 u8` | `0x34325` | `0x3ACA0` | Helper `0x05AF8 != 0` (`@0x0EDD4`) |
| `ign_fallback` | `35x1 u8` | `0x34690` | `0x3ACA8` | `gear == 0` or TPS fault (`@0x0ED80`) |
| `ign_thr` (RO) | `2 x u8` | `0x346B3..0x346B4` | `0x3ACB0`, `0x3ACB8` | `[5, 3]` (MS1 `[4, 2]`) |
| `rev_limit_neutral` | `1x2 u16be` | `0x20A1A` | `0x20904`, `0x2090C` | `9400/9700` RPM (`gear == 0` `@0x0E32C`) |
| `rev_limit_main` | `1x2 u16be` | `0x21DA8` | `0x236D8`, `0x236E0` | `10600/10700` RPM (`@0x0C5EC..0x0C634`) |
| `rev_limit_ign_offset` | `1x1 u16be` | `0x2240C` | `0x23EE0` | `+1000` RPM (`-> 11600/11700` `@0x0EA30`) |

---

## 4. Edit bounds & exclusions

- **Fuel (`fuel_map_cyl1..4`, `fuel_tps_cyl1..4`):** `scale` `+-15%`, `cell`
  `+-15%` (min `+-20` raw), `0..65535`.
- **Ignition (`ign_*`, `ign_fallback`):** `offset` / `cell` `+-16` raw,
  `0..255` (matching `@0x09958` runtime clamp).
- **Rev limiters (`rev_limit_main`, `rev_limit_neutral`):** `rev_limit` pair
  `[resume_rpm, cut_rpm]`, main `6000..13000` RPM, neutral `4000..13000` RPM,
  `cut - resume >= 50`, max step `+-1500` RPM.
- **Ignition-cut offset (`rev_limit_ign_offset`):** `scalar`, `100..2000` RPM,
  max step `+-1000` RPM.
- **Exclusions:** 16 KiB bootloader `[0, 0x4000)`, code, pointer pairs, axes,
  unreachable `MS1` (`0x34764..0x3ABE8` and `MS1` scalars), tail bitmask header
  / `pre_sw` / SW ID / checksum, `MIKRTH`, ECMID, config/flag bytes
  `0x3FF40..0x3FF45` (immobilizer `0x3FF41`, bypass `0x3FF44`), ignition bank
  thresholds, 5-column auxiliary table `0x346B5` (pair `0x3ACC8`), gear/VSS
  speed-cut block `0x20A14..0x20A48` (`@0x0E4B8..0x0E5F0`), auxiliary RPM window
  `10500/10600` (`@0x2232A`), and emissions/exhaust-valve flags. Note: the
  16,692-byte ApexECUVault `HONDA_38770-MFN-{D01,F01}_Honda_Generic_ECM.xdf`
  files are not used or bundled.

---

## 5. CLI & HTTP API examples

```bash
python -m guzzionboard honda-keihin-mfn verify /path/to/38770-MFN-D01.bin
python -m guzzionboard honda-keihin-mfn inspect /path/to/38770-MFN-F01.bin --text
python -m guzzionboard honda-keihin-mfn build /path/to/38770-MFN-D01.bin \
  --edits '[{"kind":"rev_limit","map":"rev_limit_main","resume_rpm":10800,"cut_rpm":10900}]' \
  --out /tmp/mfn_mod.bin --manifest /tmp/mfn_mod.json
python -m guzzionboard honda-keihin-mfn export-xdf /path/to/38770-MFN-D01.bin \
  --out /tmp/mfn_d01.xdf
```

`POST /api/tools/honda-keihin-mfn` (`inspect`, `verify`, `preview`, `build`,
`export-xdf`) is local-only (`501 demo_local_only` in the hosted demo). `build`
requires `confirm = "BUILD RESEARCH HONDA KEIHIN MFN BIN"`,
`expected_source_sha256`, and `expected_output_sha256`, writing exclusive `0600`
`.bin` + `.json` files under `data_root()/research/honda-keihin-mfn/`.
