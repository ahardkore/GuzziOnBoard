# Honda Keihin CB500F / CB500X / CBR500R (`38770-MGZ-*` / `38770-MJW-*`)

Clean-room offline verifier, inspector, bounded calibration editor, and TunerPro
1.60 XDF exporter for **9 verified** 256 KiB big-endian Freescale/ST
**MPC560x/SPC560x PowerPC VLE** stock readouts across three firmware layouts:

- **Profile ID:** `honda_cb500_offline` (`guzzionboard/catalog/ecus/honda_cb500_offline.json`)
- **CLI:** `python -m guzzionboard honda-keihin-cb500 {inspect|verify|build|export-xdf}`
- **HTTP API (local only):** `POST /api/tools/honda-keihin-cb500`
- **Status:** `flash_ready = false`, `hardware_tested = false` (offline file
  tool only; no K-Line, CAN, serial transport, or seed/key exchange). See
  [PHYSICAL_WRITE_POLICY.md](PHYSICAL_WRITE_POLICY.md).
- **Coexistence:** Leaves existing `honda_cb500_mgz_a03`, `honda_cb500_mjw`, and
  `honda_pgmfi_research` rows in `vehicles.json` and the bundled XDFs
  (`38770-MGZ.xdf`, `38770-MJW.xdf`, `CB500_MGZ_A03_gob.xdf`,
  `CB500_MJW_gob.xdf`) untouched.
- **No proprietary binaries bundled:** Users supply their own raw 256 KiB `.bin`
  readout. Reference hashes come from
  `AlexKovalevich/HondaECU@db0a6cb8e516aac2406a231380c93e258c722b7c` (GPL-3.0;
  7 overlapping bins, byte-identical to ApexECUVault) and
  `kaivyy/ApexECUVault@9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b` (MIT; all 9
  bins).

---

## 1. Verified stock calibrations

Images are keyed strictly by `(sw_id_8bytes, ecm_id_5bytes)` on 256 KiB dumps
after checking the MPC560x RCHW/entry header, 24 PowerPC VLE instruction/header
anchor words, 3 ROM pointer tables, ignition bank thresholds, ignition ceiling
exit offsets, monotonic axes, `0x0000` trailing alignment pads, `MIKRTH` marker,
ECMID suffix (`0x00` + 6 spaces), 8 zero bytes before the SW ID, erased `0xFF`
tail gap, 18-byte `0x3FFD0` footer, and `tail-end-8-ff` envelope.

| Part number | Layout | SW ID (offset) | ECMID (offset) | Model (years) | Market / notes | Stock CS | SHA-256 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `38770-MGZ-A03` | `mgz` | `MGZA401` (`0x32D80`) | `0101250501` (`0x17FC7`) | CBR500R / CB500F (2013–2016) | Market `05` (US; fuel max 8487) | `0x7E` | `4b402f033a03fa3898d3bd016ae73209884e32706a98ca646f78b29b526d3259` |
| `38770-MGZ-C02` | `mgz` | `MGZA401` (`0x32D80`) | `0101250B01` (`0x17FC7`) | CBR500R / CB500F (2013–2016) | Market `0B` (CA; fuel max 8487) | `0x99` | `1ad466c36c86bdeaecfe27a1208e530eaff21fe526c82df3452803f0919540f6` |
| `38770-MGZ-C03` | `mgz` | `MGZA401` (`0x32D80`) | `0101250B02` (`0x17FC7`) | CBR500R / CB500F (2013–2016) | Market `0B` (CA, rev 02; fuel max 8487) | `0xAB` | `3fa40772d5134eff4269e65e3de6707707eaaa49b00d0efa2a91ecc8e1266f7d` |
| `38770-MGZ-D02` | `mgz` | `MGZA401` (`0x32D80`) | `0101250101` (`0x17FC7`) | CBR500R / CB500F (2013–2016) | Market `01` (EU; fuel max 8093; G2–G3 ign ceilings differ) | `0x00` | `07543d911df4c73722d546828db992315287d7bc535a31f334a780bdd27d73ea` |
| `38770-MJW-D51` | `mjw_r1` | `MJWA20B` (`0x3F6E0`) | `0101F20101` (`0x18B97`) | CB500F / CBR500R (2016–2017) | Market `01` (EU; fuel max 8093) | `0x38` | `a0263a9d2e9e125cce4945c027edb2210658a10ba68d680fb4a0e41252560e53` |
| `38770-MJW-D91` | `mjw_r1` | `MJWA20B` (`0x3F6E0`) | `0101DE0101` (`0x18B97`) | CB500X (2016–2017) | Market `01` (EU; fuel max 8093) | `0xD2` | `14a40c3bdf5a2e2bf3b9033665266ae32fc49ac56124685541019981d673049b` |
| `38770-MJW-T11` | `mjw_r1` | `MJWA20B` (`0x3F6E0`) | `0101DD0D01` (`0x18B97`) | CBR500R (2016–2017) | Market `0D` (TH; fuel max 8487; G2–G3 ign ceilings differ; Apex-only) | `0xE0` | `1cb277eb0a3dbae7cc907de92480f31c1e7cea4c1210dc68c2a449cf7c9a3a5d` |
| `38770-MJW-AQ1` | `mjw_r2` | `MJWA301` (`0x3FA70`) | `0102F20511` (`0x18BB7`) | CBR500R / CB500F / CB500X (2017–2018) | Market `05` (US; `tps_25` `2..822`; fuel max 8493) | `0xAF` | `03528147cc0454667b007824e1da464f3d1ef65cf212d07abc8650109bd36dd8` |
| `38770-MJW-DR1` | `mjw_r2` | `MJWA301` (`0x3FA70`) | `0102F20111` (`0x18BB7`) | CBR500R / CB500F / CB500X (2017–2018) | Market `01` (EU; `tps_25` `2..822`; fuel max 8493; Apex-only) | `0xCD` | `d10daaa3ff2baeb9d5fc4ef899d098f4a9b7c3d8e0a8dbc57e2c710859c412cd` |

All four `mgz` bins share a byte-identical 32 KiB bootloader (`351cabb3b021c5f2...`),
and all five `mjw_r1` + `mjw_r2` bins share a byte-identical 32 KiB bootloader
(`b3656b0603caaa99...`).

---

## 2. Checksum verification & flash layout (MPC560x VLE)

All nine images start with RCHW `0x005A005A` and entry `0x00001558`, and carry
the shared 18-byte footer `57c3f880e4f720eaf140defd0d08e8f303e8` at `0x3FFD0`,
22 `0xFF` bytes (`0x3FFE2..0x3FFF8`), the single checksum byte at `0x3FFF8`
(`tail-end-8-ff`), and 7 `0xFF` bytes (`0x3FFF9..0x40000`).

| Layout | Boot sum `[0, 0x8000)` | Boot bypass (`!= 0`) | Boot pad | Startup app sum `[0x8000, 0x40000)` (called `@0x08380`) | App bypass (`& 0x80`) | Periodic wrap `0x40000` (fault `0xC300`) | Boot fault |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `mgz` | `@0x01DA4` | `0x07E42` (`0x00`) | `0x07E43` (`0xF1`) | `@0x17A98` (`7 x 0x8000`) | `0x17FC3` (`0x31`) | `@0x27BF8` (`@0x27C20`) | `0x01ED8` |
| `mjw_r1` | `@0x01DA6` | `0x07EB2` (`0x00`) | `0x07EB3` (`0xFA`) | `@0x186DE` (`7 x 0x8000`) | `0x18B93` (`0x31`) | `@0x312C2` (`@0x312F8`) | `0x01EDA` |
| `mjw_r2` | `@0x01DA6` | `0x07EB2` (`0x00`) | `0x07EB3` (`0xFA`) | `@0x186FE` (`7 x 0x8000`) | `0x18BB3` (`0x31`) | `@0x31640` (`@0x31676`) | `0x01EDA` |

`apply_edits` never modifies `[0x00000, 0x08000)` and refuses any image whose
boot sum is non-zero, boot bypass byte is non-zero, or app bypass bit 7 is set.
Single-byte repair at `0x3FFF8` delegates to
`guzzionboard.ecu_image_checksums.repair_honda_keihin`.

---

## 3. Verified calibration addresses (21 entries per layout)

All maps are `u16be`. 2D tables (`35x25`, `0x6D6` B) are padded by `0x0000` to
stride `0x6D8`; 1D tables (`35x1`, `0x46` B) are padded by `0x0000` to stride
`0x48`. The fuel lookup loop explicitly checks `se_cmpi r31, 2; se_blt`
(`@0x1B1E4`/`@0x1B22E` on `mgz`), so only cylinders 1–2 are active; dead
cylinder 3/4 slots (`fuel[2,3,6,7]` and `ign[2,3,6,7,10,11]`) are never edited.

| Item | Shape | `mgz` (`MGZA401`) | `mjw_r1` (`MJWA20B`) | `mjw_r2` (`MJWA301`) |
| --- | --- | --- | --- | --- |
| `fuel_ptr` (8 ptrs, RO) | `8 x u32` | `0x286E4` | `0x32734` | `0x32AB8` |
| `tps_25` axis (RO) | `25 x u16` | `0x28704` (`0..743`) | `0x32754` (`0..743`) | `0x32AD8` (`2..822`) |
| `map_25` axis (RO) | `25 x u16` | `0x28738` (`118..594`) | `0x32788` (`118..594`) | `0x32B0C` (`118..594`) |
| `rpm_35` axis (RO) | `35 x u16` | `0x2876C` (`800..9300`) | `0x327BC` (`800..9300`) | `0x32B40` (`800..9300`) |
| `fuel_map_cyl1..2` (slots 0..1) | `35x25` | `0x287B4`, `0x28E8C` | `0x32804`, `0x32EDC` | `0x32B88`, `0x33260` |
| `fuel_tps_cyl1..2` (slots 4..5) | `35x25` | `0x2A314`, `0x2A9EC` | `0x34364`, `0x34A3C` | `0x346E8`, `0x34DC0` |
| `rev_limit_neutral` (`gear == 0`) | `1x2` | `0x2BF7A` (`8000/8500`) | `0x35FD2` (`8000/8500`) | `0x36362` (`8000/8500`) |
| `rev_limit_main` (in-gear) | `1x2` | `0x2BFA2` (`8900/9100`) | `0x35FFA` (`8900/9100`) | `0x3638A` (`8900/9100`) |
| `ign_thr` (RO) | `2 x u8` | `0x2C2E0` (`[4, 1]`) | `0x36528` (`[1, 1]`) | `0x368B8` (`[1, 1]`) |
| `ign_ptr` (12 ptrs, RO) | `12 x u32` | `0x2C2E4` | `0x3652C` | `0x368BC` |
| `ign_fallback` (`gear == 0`) | `35x1` | `0x2C314` | `0x3655C` | `0x368EC` |
| `ign_neutral` (`gear == 7` / flag) | `35x25` | `0x2C35C` | `0x365A4` | `0x36934` |
| `ign_cyl1..2_bank_lo` (slots 0..1) | `35x25` | `0x2CA34`, `0x2D10C` | `0x36C7C`, `0x37354` | `0x3700C`, `0x376E4` |
| `ign_cyl1..2_bank_mid` (slots 4..5) | `35x25` | `0x2E594`, `0x2EC6C` | `0x387DC`, `0x38EB4` | `0x38B6C`, `0x39244` |
| `ign_cyl1..2_bank_hi` (slots 8..9) | `35x25` | `0x300F4`, `0x307CC` | `0x3A33C`, `0x3AA14` | `0x3A6CC`, `0x3ADA4` |
| `ign_ceiling_ptr` (6 ptrs, RO) | `6 x u32` | `0x31C68` | `0x3BEB0` | `0x3C240` |
| `ign_ceiling_gear1..6` | `35x1` | `0x31CA4` (+`0x48`) | `0x3BEEC` (+`0x48`) | `0x3C27C` (+`0x48`) |
| `rev_limit_ign_offset` | `1x1` | `0x31F5C` (`500`) | `0x3C154` (`500`) | `0x3C4E4` (`500`) |

All 2D ignition lookups clamp interpolated output to `<= 1024` (`0x17984` /
`0x185CA` / `0x185EA`); stock CB500 maps peak at `996..998`.

---

## 4. Audit of bundled community XDFs (left untouched)

Six defects were found in `guzzionboard/xdfs/honda/38770-{MGZ,MJW}.xdf` and
`CB500_{MGZ_A03,MJW}_gob.xdf`:

1. **Wrong endianness in `38770-MGZ.xdf`:** sets `lsbfirst="1"` (MPC560x is
   big-endian; fixed to `lsbfirst="0"` in `CB500_MGZ_A03_gob.xdf`).
2. **Transposed `(bank, cylinder)` ignition labels:** all four XDFs label slots
   `0, 1, 4, 5, 8, 9` as `G3 Cyl 1 / G2 Cyl 1 / G1 Cyl 1 / G3 Cyl 2 / G2 Cyl 2 /
   G1 Cyl 2`. The firmware (`@0x1E83E..0x1E8CA` on `mgz`) computes
   `ign_ptr + bank*0x10 + cyl*4` where `bank 0 = lo` (`[0, 1]`), `bank 1 = mid`
   (`[4, 5]`), `bank 2 = hi` (`[8, 9]`), and stock maps confirm
   `[0, 4, 8]` (cyl 1) and `[1, 5, 9]` (cyl 2) are equal across all 9 bins.
3. **Exposed read-only `ECMID`:** all four XDFs expose `ECMID` (`0x17FC7` /
   `0x18BB7`) as an editable table.
4. **Checksum bypass overlap in `MJW` XDFs:** `38770-MJW.xdf` and
   `CB500_MJW_gob.xdf` expose a 7-byte `!!Mystery!!` table at
   `0x18BB0..0x18BB6`, directly overlapping the `MJWA301` application checksum
   bypass byte at `0x18BB3` (`e_lbz r12, -0x744d(r12)`).
5. **Single-revision `MJW` coverage:** `38770-MJW.xdf` / `CB500_MJW_gob.xdf`
   match `MJWA301` (`AQ1`/`DR1`) only, not `MJWA20B` (`D51`/`D91`/`T11`, shifted
   by `-0x384` fuel / `-0x390` ignition / `-0x20` ECMID).
6. **Missing verified tables & unverified extras:** omit `ign_fallback`,
   `ign_ceiling_gear1..6`, and `rev_limit_ign_offset` (`+500` RPM), while
   `38770-MJW.xdf` includes unverified `Idle Trim`, `Limiter Trim`, `Limiter U1..U6`
   (including `0x363AC..0x363B3`, an auxiliary RPM window paired with `1700/1900`),
   and `Unk1A..1C` tables. Also, the 16,712-byte ApexECUVault
   `HONDA_38770-{MGZ,MJW}-*.xdf` files under `CBR1000RR_FIREBLADE/` are not
   used or bundled.

---

## 5. Edit bounds & exclusions

- **Fuel (`fuel_map_cyl1..2`, `fuel_tps_cyl1..2`):** `scale` `+-15%`, `cell`
  `+-15%` (min `+-20` raw), `0..65535`.
- **Ignition (`ign_*`, `ign_fallback`, `ign_ceiling_gear1..6`):** `offset` /
  `cell` `+-48` raw, `0..1024`.
- **Rev limiters (`rev_limit_main`, `rev_limit_neutral`):** `rev_limit` pair
  `[resume_rpm, cut_rpm]`, main `5000..11500` RPM, neutral `3000..11500` RPM,
  `cut - resume >= 50`, max step `+-1500` RPM.
- **Ignition-cut offset (`rev_limit_ign_offset`):** `scalar`, `100..2000` RPM,
  max step `+-1000` RPM.
- **Exclusions:** bootloader `[0, 0x8000)`, code/INTC vectors, pointer tables,
  axes, `0x0000` trailing pads, dead cylinder 3/4 slots, SW ID / `0x3FFD0`
  footer / checksum byte, `MIKRTH`, ECMID, boot/app bypass bytes, ignition bank
  thresholds, auxiliary RPM window pair (`0x2BFC8` `8700/8900`, `0x36020`
  `8700/8900`, `0x363B0` `8400/8600`), disabled VSS limiter (`0x2C10E` /
  `0x362EE` / `0x3667E`), and emissions/immobilizer flags.

---

## 6. CLI & HTTP API examples

```bash
python -m guzzionboard honda-keihin-cb500 verify /path/to/38770-MGZ-A03.bin
python -m guzzionboard honda-keihin-cb500 inspect /path/to/38770-MJW-AQ1.bin --text
python -m guzzionboard honda-keihin-cb500 build /path/to/38770-MJW-D51.bin \
  --edits '[{"kind":"rev_limit","map":"rev_limit_main","resume_rpm":9100,"cut_rpm":9300}]' \
  --out /tmp/cb500_mod.bin --manifest /tmp/cb500_mod.json
python -m guzzionboard honda-keihin-cb500 export-xdf /path/to/38770-MGZ-A03.bin \
  --out /tmp/cb500_mgz.xdf
```

`POST /api/tools/honda-keihin-cb500` (`inspect`, `verify`, `preview`, `build`,
`export-xdf`) is local-only (`501 demo_local_only` in the hosted demo). `build`
requires `confirm = "BUILD RESEARCH HONDA KEIHIN CB500 BIN"`,
`expected_source_sha256`, and `expected_output_sha256`, writing exclusive `0600`
`.bin` + `.json` files under `data_root()/research/honda-keihin-cb500/`.
