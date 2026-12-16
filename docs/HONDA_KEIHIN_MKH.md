# Honda Keihin X-ADV 750 RC95 (`38770-MKH-D42`)

Clean-room offline verifier, inspector, bounded calibration editor, and TunerPro
1.60 XDF exporter for the verified 512 KiB big-endian **Freescale/ST
MPC560x/SPC560x PowerPC VLE** stock readout `38770-MKH-D42` (`MKHF204`,
X-ADV 750 RC95 35 kW / 48 HP A2 DCT, 2018–2019):

- **Profile ID:** `honda_xadv750_mkh_offline` (`guzzionboard/catalog/ecus/honda_xadv750_mkh_offline.json`)
- **CLI:** `python -m guzzionboard honda-keihin-mkh {inspect|verify|build|export-xdf}`
- **HTTP API (local only):** `POST /api/tools/honda-keihin-mkh`
- **Status:** `flash_ready = false`, `hardware_tested = false` (offline file
  tool only; no K-Line, CAN, serial transport, or seed/key exchange). See
  [PHYSICAL_WRITE_POLICY.md](PHYSICAL_WRITE_POLICY.md).
- **No proprietary binaries bundled:** Users supply their own raw 512 KiB `.bin`
  readout. The external file is byte-identical across
  `kaivyy/ApexECUVault@9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b` (MIT),
  `AlexKovalevich/HondaECU@db0a6cb8e516aac2406a231380c93e258c722b7c` (GPL-3.0),
  `aeaphichart/HondaECU-1@b59ae98baf092def23d7c34d5ef5f43bd6aba952` (GPL-3.0),
  and `guzzionboard/catalog/honda_keihin_corpus.json`. The upstream copy named
  `38770-MKH-D22.bin` in `ApexECUVault` and `aeaphichart/HondaECU-1` is
  byte-identical to `38770-MKH-D42.bin`. Upstream directories are labeled
  `ADV750_MKH_2017-2018`, while `38770-MKH-D42` is the 2018–2019 35 kW (7500 RPM
  redline) ADV750K calibration.

---

## 1. Verified stock calibration

Images are keyed strictly by the 8-byte SW ID `MKHF204\x00` at `0x776C4` (no
`MIKRTH` marker or 5-byte ECMID string is stored in flash; `pre_sw` at `0x776BC`
is `030303030301FFFF`) after checking the 512 KiB size, erased boot tail
`0x07C44..0x07FFF`, 35 disjoint MPC560x VLE word anchors, 3 ROM pointer tables,
3 strictly increasing axes and their trailing `0x0000` alignment pads, trailing
`0x0000` pads on all 19 map/1D tables, app config/flag bytes
`0x16950..0x16957`, ignition bank thresholds `0x706A8..0x706AB`, ceiling timers
`0x73FA4..0x73FAB`, ceiling exit steps `0x73FC4..0x73FCF`, pre-SW zero padding
and post-SW `0xFF` padding, the 18-byte `CB500`/`CB650`-identical footer
`57c3f880e4f720eaf140defd0d08e8f303e8` at `0x7FFD0`, 22-byte `0xFF` pad, and
`tail-end-8-ff` suffix.

| Part number | SW ID (`0x776C4`) | `pre_sw` (`0x776BC`) | Chassis / years | Stock CS (`0x7FFF8`) | SHA-256 |
| --- | --- | --- | --- | --- | --- |
| `38770-MKH-D42` | `MKHF204\x00` | `030303030301FFFF` | RC95 / 2018–2019 (35 kW) | `0xB1` | `1af2d059369fc30d94f5d75956473480e063052028b137d55dba294817e2ac28` |

---

## 2. Checksum verification (MPC560x VLE)

- **Boot checksum (`@0x017BC`):** Sums `[0x00000, 0x08000)` (`0x800 x 16` B)
  mod 256 == `0` (boot pad byte `0x07C43 = 0xF2`). Checks boot bypass byte at
  `0x07C42` (`!= 0` bypasses; stock `0x00`); faults `0xC300` to `@0x018F0`.
- **Startup app checksum (`@0x15F78`, called `@0x0838A`):** Sums
  `[0x08000, 0x80000)` (`15 x 0x800 x 16 = 0x78000` B) mod 256 == `0`. Checks
  app bypass bit 7 at `0x16954` (`e_andi. r0, r12, 0x80`; stock `0x31`; also
  tested at `@0x63A0E`); faults `0xC300` to `@0x018F0`.
- **Reflash verify (`@0x0502E`):** Bootloader runs RAM checksum stub
  `0x4000287C` across the full `[0x00000, 0x80000)` image.
- **Tail & repair:** Checksum byte sits at `0x7FFF8` (`tail-end-8-ff`). Repair
  delegates to `guzzionboard.ecu_image_checksums.repair_honda_keihin` after
  verifying layout, boot sum == `0`, `0x07C42 == 0`, and `0x16954 & 0x80 == 0`.

---

## 3. Verified calibration addresses (21 active `u16be` entries)

| Item | Shape | Address | Ptr / ref | Notes |
| --- | --- | --- | --- | --- |
| `tps_25` axis (RO) | `25 x u16be` | `0x6D240` | `0x446A4` | `0..795` (`+0x0000` `@0x6D272`) |
| `map_25` axis (RO) | `25 x u16be` | `0x6D274` | `0x446DC` | `96..594` (`+0x0000` `@0x6D2A6`) |
| `rpm_35` axis (RO) | `35 x u16be` | `0x6D2A8` | `0x4467E` | `600..7500` RPM (`+0x0000` `@0x6D2EE`) |
| `fuel_map_cyl1..2` | `35x25 u16be` | `0x6D2F0`, `0x6D9C8` | `0x6D230`, `0x6D234` | `339..9600` / `338..10090` (stride `0x6D8`) |
| `fuel_tps_cyl1..2` | `35x25 u16be` | `0x6E0A0`, `0x6E778` | `0x6D238`, `0x6D23C` | `385..9600` / `383..10090` (stride `0x6D8`) |
| `ign_fallback` | `35x1 u16be` | `0x706AC` | `0x4BCE8` | `116..441` (`0x400005D9 != 0` or `gear == 0`) |
| `ign_aux_cyl1..2` | `35x25 u16be` | `0x706F4`, `0x70DCC` | `0x70688`, `0x7068C` | `gear == 7` or `*(s8*)0x40000070 != 0`; 64 diffs/cyl |
| `ign_bank_lo_cyl1..2` | `35x25 u16be` | `0x714A4`, `0x71B7C` | `0x70690`, `0x70694` | `gear < 1`; stock `== mid == hi` per cyl |
| `ign_bank_mid_cyl1..2` | `35x25 u16be` | `0x72254`, `0x7292C` | `0x70698`, `0x7069C` | `1 <= gear < 1`; stock `== lo == hi` per cyl |
| `ign_bank_hi_cyl1..2` | `35x25 u16be` | `0x73004`, `0x736DC` | `0x706A0`, `0x706A4` | `gear >= 1`; `116..751` / `116..759`, clamp `<= 1024` |
| `ign_thr` (RO) | `2 x u8` | `0x706A8..0x706A9` | `0x4BD5E`, `0x4BDA6` | `[1, 1]` (`+0x0000` pad) |
| `ign_ceiling_gear1..6` | `35x1 u16be` | `0x73FE8` (+`0x48`) | `0x73FAC` | All 6 equal `ign_fallback` (`116..441`) |
| `rev_limit_main` | `1x2 u16be` | `0x6FA1C` | `0x475C4`, `0x475C8` | `7300/7500` RPM (hysteresis `@0x15EFC`) |
| `rev_limit_ign_offset` | `1x1 u16be` | `0x7419A` | `0x4D43E`, `0x4D450` | `+2000` RPM (`-> 9300/9500`, `@0x4D426`) |

---

## 4. Edit bounds & exclusions

- **Fuel (`fuel_map_cyl1..2`, `fuel_tps_cyl1..2`):** `scale` `+-15%`, `cell`
  `+-15%` (min `+-20` raw), `0..65535`.
- **Ignition (`ign_*`, `ign_fallback`, `ign_ceiling_gear1..6`):** `offset` /
  `cell` `+-48` raw, `0..1024` (matching `@0x15E64` runtime clamp `0x400`).
- **Rev limiter (`rev_limit_main`):** `rev_limit` pair `[resume_rpm, cut_rpm]`,
  `4000..9000` RPM, `cut - resume >= 50`, max step `+-1000` RPM.
- **Ignition-cut offset (`rev_limit_ign_offset`):** `scalar`, `100..2500` RPM,
  max step `+-1000` RPM (stock is `2000` RPM).
- **Exclusions:** 32 KiB bootloader `[0, 0x8000)`, code/INTC vectors, ROM
  pointer tables, axes, trailing `0x0000` pads, app config/flag bytes
  `0x16950..0x16957` (including app bypass `0x16954 = 0x31`), boot bypass
  `0x07C42`, ignition bank thresholds `0x706A8..0x706A9`, ceiling timer bytes
  `0x73FA4..0x73FA9` (`[255]*6`) and exit ramp steps `0x73FC4..0x73FCF`
  (`[1024]*6`), disabled neutral/aux limiters `0x6FA20..0x6FA27`
  (`65534/65535/65535/65534`), auxiliary RPM window `6200/6400` `@0x6F6D4`,
  unverified `35x25` table `0x75124` (`610..16748`, `@0x588C2`), DCT/shift
  tables, `0x7FF00..0x7FFC7` pointer block, SW ID / footer / checksum byte, and
  all emissions/immobilizer flags.

---

## 5. CLI & HTTP API examples

```bash
python -m guzzionboard honda-keihin-mkh verify /path/to/38770-MKH-D42.bin
python -m guzzionboard honda-keihin-mkh inspect /path/to/38770-MKH-D42.bin --text
python -m guzzionboard honda-keihin-mkh build /path/to/38770-MKH-D42.bin \
  --edits '[{"kind":"rev_limit","map":"rev_limit_main","resume_rpm":7500,"cut_rpm":7700}]' \
  --out /tmp/mkh_mod.bin --manifest /tmp/mkh_mod.json
python -m guzzionboard honda-keihin-mkh export-xdf /path/to/38770-MKH-D42.bin \
  --out /tmp/mkh_d42.xdf
```

`POST /api/tools/honda-keihin-mkh` (`inspect`, `verify`, `preview`, `build`,
`export-xdf`) is local-only (`501 demo_local_only` in the hosted demo). `build`
requires `confirm = "BUILD RESEARCH HONDA KEIHIN MKH BIN"`,
`expected_source_sha256`, and `expected_output_sha256`, writing an exclusive
`0600` `.bin` plus `.json` manifest under `data_root()/research/honda-keihin-mkh/`.
