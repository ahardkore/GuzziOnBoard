# Honda Keihin CB600F Hornet / CBR600F PC41 (`38770-MGM-D11`)

Clean-room offline verifier, inspector, bounded calibration editor, and TunerPro
1.60 XDF exporter for the verified 256 KiB big-endian **Renesas M32R** stock
readout `38770-MGM-D11` (`MGMF101`, CB600F Hornet / CBR600F PC41, 2011–2013,
non-ABS & ABS):

- **Profile ID:** `honda_cb600f_mgm_offline` (`guzzionboard/catalog/ecus/honda_cb600f_mgm_offline.json`)
- **CLI:** `python -m guzzionboard honda-keihin-mgm {inspect|verify|build|export-xdf}`
- **HTTP API (local only):** `POST /api/tools/honda-keihin-mgm`
- **Status:** `flash_ready = false`, `hardware_tested = false` (offline file
  tool only; no K-Line, CAN, serial transport, or seed/key exchange). See
  [PHYSICAL_WRITE_POLICY.md](PHYSICAL_WRITE_POLICY.md).
- **No proprietary binaries bundled:** Users supply their own raw 256 KiB `.bin`
  readout. The external file is byte-identical between
  `AlexKovalevich/HondaECU@db0a6cb8e516aac2406a231380c93e258c722b7c` (GPL-3.0;
  directory labeled `2014-2018`, while Honda OEM part `38770-MGM-D11` covers
  2011–2013 PC41) and
  `kaivyy/ApexECUVault@9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b` (MIT).

---

## 1. Verified stock calibration

Images are keyed strictly by `(sw_id_8bytes, ecm_id_5bytes)` on 256 KiB dumps
after checking the reset branch (`0xFF000044`), 46 M32R instruction anchor
words, 29 `(MS0, MS1)` ROM pointer pairs + 8-byte `0xFF` terminator (`@0x3FF38`),
cylinder-group table `[0,1,1,0]` (`@0x23414`), `MS0`/`MS1` ignition bank
thresholds `(3, 2)`, disabled soft-cut RPM slots 0–5 (`0xFFFF`), 6 monotonic
axes, `MIKRTH` marker (`@0x228E3`), ECMID suffix (`0x00` + 6 spaces), read-only
config/flag bytes (`0x3FF40..0x3FF45`), tail bitmask header (`0x3FFD0..0x3FFDB`),
`pre_sw` (`0x3FFDC..0x3FFDD`), 18-byte `0xFF` pad, and `tail-end-8-aaaa`
envelope.

| Part number | SW ID (`0x3FFDE`) | `pre_sw` (`0x3FFDC`) | ECMID (`0x2290F`) | Market / notes | Stock CS (`0x3FFF8`) | SHA-256 |
| --- | --- | --- | --- | --- | --- | --- |
| `38770-MGM-D11` | `MGMF101 ` | `0101` | `0100E00101` | Market `01` (EU/ED, non-ABS & ABS; `fuel_map` max `6191`) | `0x55` | `14f8aad06768fd14c268b0dc218e473ff996d828ff28b782934adf25dc1b63b0` |

---

## 2. Checksum verification & active `MS0` / `MS1` selector (M32R)

`38770-MGM-D11` shares a **byte-identical 16 KiB bootloader**
(`9d2099bc87b9035b...`) with CB1000R SC60 `38770-MFN-D01/F01`:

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
- **Active `MS0` / `MS1` switching:** Unlike `MFN`, `MGMF101` actively switches
  RAM byte `@(0xC32F, r12)` (`r12 = 0x808000`) between `0` (`MS0`) and `1`
  (`MS1`) based on GPIO port `0x800700` bit 4 (`sll r0, #27`, initialized at
  `0x0593C..0x05970`, 3-sample debounced via `@(0xC904, r12) & 7` at
  `0x05A80..0x05AE8`). In stock `38770-MGM-D11`, `MS0` and `MS1` are
  **byte-identical** (`0` diffs across the `0x56D8`-byte map block and scalar
  block `0x22A28..0x22A58` vs `+0x0CD4`). Both `ms0` and `ms1` are exposed so
  tuners can keep both sets consistent.

---

## 3. Verified calibration addresses (42 entries: 21 `ms0` + 21 `ms1`)

Map-block `MS1` delta is `+0x56D8`; scalar `MS1` delta is `+0x0CD4`.

| Item (suffix `_ms0` / `_ms1`) | Shape / type | `MS0` address | `MS1` address | Pointer pair | Notes |
| --- | --- | --- | --- | --- | --- |
| `tps_25` axis (RO) | `25 x u16be` | `0x350C0` | `0x3A798` | `0x3FE70` | `0..799` |
| `rpm_35` axis (RO) | `35 x u16be` | `0x350F2` | `0x3A7CA` | `0x3FE80` | `500..13500` RPM |
| `map_25` axis (RO) | `25 x u8` | `0x387E8` | `0x3DEC0` | `0x3FE78` | `0..255` |
| `fuel_map_cyl1..4` | `35x25 u16be` | `0x35138` (+`0x6D6`) | `0x3A810` | `0x3FE88..0x3FEA0` | Speed-density (MAP x RPM) |
| `fuel_tps_cyl1..4` | `35x25 u16be` | `0x36C90` (+`0x6D6`) | `0x3C368` | `0x3FEA8..0x3FEC0` | Alpha-N (TPS x RPM) |
| `ign_cyl14_bank_{hi,mid,lo}` | `35x25 u8` | `0x38801`, `0x38B6C`, `0x38ED7` | `0x3DED9`.. | `0x3FEC8..0x3FED8` | Outer cyl 1&4; stock `hi == mid == lo` |
| `ign_cyl23_bank_{hi,mid,lo}` | `35x25 u8` | `0x39242`, `0x395AD`, `0x39918` | `0x3E91A`.. | `0x3FEE0..0x3FEF0` | Inner cyl 2&3; stock `mid == lo` |
| `ign_neutral` | `35x25 u8` | `0x39C83` | `0x3F35B` | `0x3FEF8` | Helper `0x05B14 != 0` (`@0x0EBDC`) |
| `ign_fallback` | `35x1 u8` | `0x3A6C4` | `0x3FD9C` | `0x3FF10` | `gear == 0` or TPS fault (`@0x0EBA0`) |
| `ign_thr` (RO) | `2 x u8` | `0x3A6E7..0x3A6E8` | `0x3FDBF..0x3FDC0` | `0x3FF18`, `0x3FF20` | `[3, 2]` (`hi` G3–G6, `mid` G2, `lo` G1) |
| `rev_limit_main` | `1x2 u16be` | `0x22A28` | `0x236FC` | `0x24660`, `0x24668` | `13400/13500` RPM (`@0x0C560..0x0C59C`) |
| `rev_limit_ign_offset` | `1x1 u16be` | `0x230D2` | `0x23DA6` | `0x24ED0` | `+500` RPM (`-> 13900/14000` `@0x0E8C4`) |
| `speed_limit_enable` | `1x1 u16be` | `0x22A2C` | `0x23700` | `0x24670` | `3648` raw (`228.0` at `1/16 km/h`); `0xFFFF` disables |
| `top_speed_rpm_cut` | `1x1 u16be` | `0x22A44` | `0x23718` | `0x246A0`+`12` | `12400` RPM slot 6 (mask `0xFEFE`); `0xFFFF` disables |
| `top_speed_rpm_vss_fault` | `1x1 u16be` | `0x22A46` | `0x2371A` | `0x246A0`+`14` | `12400` RPM slot 7 (mask `0xFEFE`); `0xFFFF` disables |

---

## 4. Edit bounds & exclusions

- **Fuel (`fuel_map_cyl1..4_{ms}`, `fuel_tps_cyl1..4_{ms}`):** `scale` `+-15%`,
  `cell` `+-15%` (min `+-20` raw), `0..65535`.
- **Ignition (`ign_*_{ms}`, `ign_fallback_{ms}`):** `offset` / `cell` `+-16`
  raw, `0..255` (matching `@0x0967C` runtime clamp).
- **Main rev limiter (`rev_limit_main_{ms}`):** `rev_limit` pair
  `[resume_rpm, cut_rpm]`, `6000..15500` RPM, `cut - resume >= 50`, max step
  `+-1500` RPM.
- **Ignition-cut offset (`rev_limit_ign_offset_{ms}`):** `scalar`, `100..2500`
  RPM, max step `+-1000` RPM.
- **Top-speed gate (`speed_limit_enable_{ms}`):** `scalar`, `1600..6400` raw
  (`+-2048` step) or `65535` (`0xFFFF`) to disable slot-6 selection.
- **Top-speed / VSS-fault RPM cut (`top_speed_rpm_cut_{ms}`,
  `top_speed_rpm_vss_fault_{ms}`):** `scalar`, `6000..15500` RPM (`+-3000`
  step) or `65535` (`0xFFFF`) to disable.
- **Exclusions:** 16 KiB bootloader `[0, 0x4000)`, code, pointer pairs, axes,
  all-`0xFF` uncapped 2D ignition ceiling tables `0x39FEE`/`0x3A359` (pairs
  `0x3FF00`/`0x3FF08`, applied via `min` at `@0x0F70C`), 5-column auxiliary
  table `0x3A6E9` (pair `0x3FF30`), pair `0x3FF28` (`0x234AC`/`0x2417C`),
  disabled soft-cut slots 0–5 (`0xFFFF`, `0x22A38..0x22A42`), gear-ratio
  thresholds `0x22A2E..0x22A36`, skip bitmasks `0x22A48..0x22A56`, config/flag
  bytes `0x3FF40..0x3FF45` (immobilizer `0x3FF41 = 0x3B`, bypass
  `0x3FF44 = 0x31`), `MIKRTH`/ECMID, tail header/SW-ID/checksum, and
  emissions/exhaust-valve flags. Note: the 16,692-byte ApexECUVault
  `HONDA_38770-MGM-D11_Honda_Generic_ECM.xdf` file is not used or bundled.

---

## 5. CLI & HTTP API examples

```bash
python -m guzzionboard honda-keihin-mgm verify /path/to/38770-MGM-D11.bin
python -m guzzionboard honda-keihin-mgm inspect /path/to/38770-MGM-D11.bin --text
python -m guzzionboard honda-keihin-mgm build /path/to/38770-MGM-D11.bin \
  --edits '[{"kind":"rev_limit","map":"rev_limit_main_ms0","resume_rpm":13600,"cut_rpm":13700},{"kind":"rev_limit","map":"rev_limit_main_ms1","resume_rpm":13600,"cut_rpm":13700}]' \
  --out /tmp/mgm_mod.bin --manifest /tmp/mgm_mod.json
python -m guzzionboard honda-keihin-mgm export-xdf /path/to/38770-MGM-D11.bin \
  --out /tmp/mgm_d11.xdf
```

`POST /api/tools/honda-keihin-mgm` (`inspect`, `verify`, `preview`, `build`,
`export-xdf`) is local-only (`501 demo_local_only` in the hosted demo). `build`
requires `confirm = "BUILD RESEARCH HONDA KEIHIN MGM BIN"`,
`expected_source_sha256`, and `expected_output_sha256`, writing exclusive `0600`
`.bin` + `.json` files under `data_root()/research/honda-keihin-mgm/`.
