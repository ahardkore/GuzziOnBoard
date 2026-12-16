# Honda Keihin CB650F / CBR650F & CB650R / CBR650R (`38770-MJE-*` / `38770-MKN-*`)

Clean-room offline verifier, inspector, bounded calibration editor, and TunerPro
1.60 XDF exporter for **7 verified** big-endian Freescale/ST **MPC560x/SPC560x
PowerPC VLE** stock readouts across three firmware layouts:

- **Profile ID:** `honda_cb650_offline` (`guzzionboard/catalog/ecus/honda_cb650_offline.json`)
- **CLI:** `python -m guzzionboard honda-keihin-cb650 {inspect|verify|build|export-xdf}`
- **HTTP API (local only):** `POST /api/tools/honda-keihin-cb650`
- **Status:** `flash_ready = false`, `hardware_tested = false` (offline file
  tool only; no K-Line, CAN, serial transport, or seed/key exchange). See
  [PHYSICAL_WRITE_POLICY.md](PHYSICAL_WRITE_POLICY.md).
- **No proprietary binaries bundled:** Users supply their own raw 256 KiB or
  512 KiB `.bin` readout. Upstream reference hashes come from
  `AlexKovalevich/HondaECU@db0a6cb8e516aac2406a231380c93e258c722b7c` (GPL-3.0;
  3 overlapping `MJE-256` bins, byte-identical to ApexECUVault) and
  `kaivyy/ApexECUVault@9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b` (MIT; all 7
  bins). Note that HondaECU places `38770-MJE-D41.bin` under a misnamed folder
  `bins/CB650F_MFN_2014-2018/`.

---

## 1. Verified stock calibrations

Images are keyed strictly by `(flash_size, sw_id_8bytes, ecm_id_5bytes)` after
checking the MPC560x RCHW/entry header, 22 PowerPC VLE instruction/header anchor
words, 3 ROM pointer tables, ignition bank thresholds, ignition ceiling exit
offsets, monotonic axes, `0x0000` trailing alignment pads, `MIKRTH` marker,
ECMID suffix (`0x00` + 6 spaces), 8 zero bytes before the SW ID, erased `0xFF`
tail gap, 18-byte `0xFFD0` footer, and `tail-end-8-ff` envelope.

| Part number | Layout | Size | SW ID (offset) | ECMID (offset) | Model (years) | Market / notes | Stock CS | SHA-256 |
| --- | --- | ---: | --- | --- | --- | --- | --- | --- |
| `38770-MJE-D41` | `mje_256` | 256 KiB | `MJEA204` (`0x37B98`) | `01019C0101` (`0x15F72`) | CB650F RC75 (2014–2016) | Market `01` (EU/ED, full power; fuel max 8641) | `0x3F` | `a7d07bb3c1a6b695c12174aaad33c436eada0cc8b91195af9736809dd04151e4` |
| `38770-MJE-G12` | `mje_256` | 256 KiB | `MJEA204` (`0x37B98`) | `01014E1201` (`0x15F72`) | CBR650F RC74 (2014–2016) | Market `12` (EU reduced-fuel 35 kW; fuel max 6797) | `0x44` | `1b732639027982bd90f28a1b1b43368ffbabc033328656ca468e0b9b7e4f2dc8` |
| `38770-MJE-G52` | `mje_256` | 256 KiB | `MJEA204` (`0x37B98`) | `01019C1201` (`0x15F72`) | CB650F RC75 (2014–2016) | Market `12` (EU reduced-fuel 35 kW; fuel max 6797) | `0xF8` | `93457c1dfd0a78aa14a04c009f5481adbc252e972edd9f86517851a24e563282` |
| `38770-MJE-T15` | `mje_256` | 256 KiB | `MJEA204` (`0x37B98`) | `01014E0D03` (`0x15F72`) | CBR650F RC74 (2014–2016) | Market `0D` (TH; fuel max 8966) | `0xF5` | `fc28d99beb02f8eb8b3501efa5be7d4cf44642fcdd0fff489991aeaace7c2f2a` |
| `38770-MJE-T52` | `mje_256` | 256 KiB | `MJEA204` (`0x37B98`) | `01019C0D02` (`0x15F72`) | CB650F RC75 (2014–2016) | Market `0D` (TH; fuel max 8966) | `0xFA` | `5112efa4cc964cbdb11b08e1a9fada0839588596e4d107c9aa1b8eb1d710b92a` |
| `38770-MJE-TB1` | `mje_512` | 512 KiB | `MJEL107` (`0x46F78`) | `01027D0D01` (`0x158C7`) | CBR650F / CB650F (2017–2018) | Market `0D` (TH; fuel max 8653) | `0xB0` | `f65dd46814ed182b09936a67df60301fcc0e2af360efc82eb7a795424fb7651b` |
| `38770-MKN-T11` | `mkn_512` | 512 KiB | `MKNA20B` (`0x59B8C`) | `01031A0D01` (`0x1596C`) | CBR650R / CB650R (2019–2020) | Market `0D` (TH; fuel max 9100, 13k RPM) | `0x83` | `39a0c29c6e4e87416b8dbce7e05c737a8de48adeb1fc7b8208e24fab01785be4` |

All five `mje_256` bins are byte-identical across `[0x00000, 0x15829)` and
`[0x36BFE, 0x3FFF8)` (same bootloader, code, axes, and pointer tables).

---

## 2. Checksum verification & flash layout (MPC560x VLE)

All seven images begin with the standard MPC560x RCHW `0x005A005A` and reset
entry vector `0x00001558`, and carry `MIKRTH` + `tasiro` markers plus the shared
18-byte tail footer `57c3f880e4f720eaf140defd0d08e8f303e8` at `end - 0x30`
(`0x3FFD0` / `0x7FFD0`), followed by 22 `0xFF` bytes, the single checksum byte
at `end - 8` (`0x3FFF8` / `0x7FFF8`, `tail-end-8-ff`), and 7 `0xFF` bytes.

Three unrolled 16-byte `e_lbzu`/`e_lbz` modulo-256 sum loops were verified
directly in VLE disassembly (all halt/fault with `0xC300` on mismatch):

| Layout | Boot sum `[0, 0x8000)` | Boot bypass (`!= 0`) | Boot pad | Startup app sum `[0x8000, size)` (called `@0x08384`) | App bypass (`& 0x80`) | Periodic sum (`0x200`/tick, wrap `size`) | Fault halt |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `mje_256` | `@0x01DCE` | `0x07E9E` (`0x00`) | `0x07E9F` (`0xCB`) | `@0x2C69A` (`7 x 0x8000`) | `0x15F70` (`0x59`) | `@0x2C752` (wrap `0x40000`) | `0x01F02` |
| `mje_512` | `@0x01E52` | `0x07F72` (`0x00`) | `0x07F73` (`0xAD`) | `@0x38AA6` (`15 x 0x8000`) | `0x158C4` (`0x79`) | `@0x38B5E` (wrap `0x80000`) | `0x01F86` |
| `mkn_512` | `@0x01E52` | `0x07F86` (`0x00`) | `0x07F87` (`0x9F`) | `@0x42142` (`15 x 0x8000`) | `0x15968` (`0x79`) | `@0x422A8` (wrap `0x80000`) | `0x01F86` |

- **Boot `.data` copy at `0x01B46`:** Copies 44 (`0x2C`) bytes from
  `end - 0x30` (`0x3FFD0` / `0x7FFD0`) into RAM `0x40005700..0x4000572B` before
  invoking the boot checksum. The Freescale CFlash driver init (`@0x03346` on
  `mje_256`) immediately initializes `0x40005700` with `0xC3F88000`, and
  `0x40005728` (where the `end - 8` checksum byte lands) has **zero** references
  in all three firmware builds.
- **`mje_512` / `mkn_512` periodic diag-sum & XOR:** The extra `u16` sum and
  `u8` XOR inside the periodic loop are gated on RAM diagnostic flags
  (`0x400011F1` / `0x400011DF` on `TB1`) and never trigger a fault.
- **Read-only bootloader & repair:** `apply_edits` never modifies
  `[0x00000, 0x08000)` and refuses any image whose boot sum is non-zero, whose
  boot bypass byte is non-zero, or whose app bypass bit 7 is set. Single-byte
  repair delegates to `guzzionboard.ecu_image_checksums.repair_honda_keihin`.

---

## 3. Verified calibration addresses (30 entries per layout)

Every 2D table is `35 x 25 u16be` (`1750` bytes + `0x0000` 4-byte alignment pad,
stride `0x6D8`). Every 1D table is `35 x 1 u16be` (`70` bytes + `0x0000` pad,
stride `0x048`). Every axis (`tps_25`, `map_25`, `rpm_35`) is `u16be` followed by
a `0x0000` pad. All trailing `0x0000` pads are checked read-only and never
written.

| Item | Shape / type | `mje_256` | `mje_512` | `mkn_512` |
| --- | --- | --- | --- | --- |
| `fuel_ptr` (8 ptrs, RO) | `8 x u32be` | `0x2D680` | `0x39E1C` | `0x43D70` |
| `tps_25` (RO axis) | `25 x u16be` | `0x2D6A0` (`0..768`) | `0x39E3C` (`0..768`) | `0x43D90` (`0..823`) |
| `map_25` (RO axis) | `25 x u16be` | `0x2D6D4` (`96..594`) | `0x39E70` (`96..594`) | `0x43DC4` (`96..594`) |
| `rpm_35` (RO axis) | `35 x u16be` | `0x2D708` (`800..12000`) | `0x39EA4` (`800..12000`) | `0x43DF8` (`800..13000`) |
| `fuel_map_cyl1..4` (4) | `35x25 u16be` | `0x2D750..0x2EBD8` | `0x39EEC..0x3B374` | `0x43E40..0x452C8` |
| `fuel_tps_cyl1..4` (4) | `35x25 u16be` | `0x2F2B0..0x30738` | `0x3BA4C..0x3CED4` | `0x459A0..0x46E28` |
| `ign_thr[0..1]` (RO) | `2 x u8` | `0x3105C` (`1, 1`) | `0x3DB50` (`3, 3`) | `0x47C6C` (`7, 7`) |
| `ign_ptr` (12 ptrs, RO) | `12 x u32be` | `0x31060` | `0x3DB54` | `0x47C70` |
| `ign_fallback` (1) | `35x1 u16be` | `0x31090` | `0x3DB84` | `0x47CA0` |
| `ign_neutral` (1) | `35x25 u16be` | `0x310D8` | `0x3DBCC` | `0x47CE8` |
| `ign_cyl1..4_bank_{lo,mid,hi}` (12) | `35x25 u16be` | `0x317B0..0x362F8` | `0x3E2A4..0x42DEC` | `0x483C0..0x4CF08` |
| `ign_ceiling_ptr` (6 ptrs, RO) | `6 x u32be` | `0x36A14` | `0x434D4` | `0x4D5F0` |
| `ign_ceiling_offsets` (RO) | `6 x u16be` | `0x36A2C` (`[4]*6`) | `0x434EC` (`[1024]*6`) | `0x4D608` (`[1024]*6`) |
| `ign_ceiling_gear1..6` (6) | `35x1 u16be` | `0x36A50..0x36BB8` | `0x43510..0x43678` | `0x4D62C..0x4D794` |
| `rev_limit_main` (1 pair) | `1x2 u16be` | `0x2CB2C` (`11900/12000`) | `0x39280` (`11900/12000`) | `0x42A24` (`12900/13000`) |
| `rev_limit_ign_offset` (1) | `1x1 u16be` | `0x30EC4` (`500`) | `0x3D850` (`500`) | `0x47964` (`500`) |

### Key runtime notes verified from disassembly

- **Fuel lookup:** Selects `fuel_map_cyl1..4` (slots `0..3`) when the fuel-mode
  flag (`0x4000025E` on `mje_256`) is `0`, and `fuel_tps_cyl1..4` (slots `4..7`)
  when non-zero. No upper clamp is applied to the interpolated 16-bit result.
- **Ignition bank selection:**
  - `gear == 0` or TPS fault -> `ign_fallback` (1D RPM curve).
  - Else if ADC-debounced switch flag (`0x400006F2` / `0x40000838` /
    `0x4000093C`, set when 10-bit ADC channel reads `< 393/1023`) is non-zero ->
    `ign_neutral`.
  - Else `gear >= thr[0]` -> `bank_hi` (slots `8..11`); `gear >= thr[1]` ->
    `bank_mid` (slots `4..7`); else `bank_lo` (slots `0..3`).
  - On `mje_256` (`thr=(1,1)`) and `mkn_512` (`thr=(7,7)`), all three banks are
    byte-identical in stock (cylinders 1–4 differ). On `mje_512` (`thr=(3,3)`),
    `bank_lo` (gears 1–2) differs from `bank_mid`/`bank_hi` (gears 3–6, equal).
- **2D ignition runtime clamp (`<= 1024`):** Every 2D ignition interpolation is
  passed through `min(val, 0x400)` (`@0x2BC46` / `@0x37F12` / `@0x415AE`). Stock
  `mje_256` (`D41/G12/G52/T52`) holds up to `1030` in 3 closed-throttle high-RPM
  cells per cylinder (`rows 32..34, col 1`; `T15` max is `1024`), and `mje_512`
  holds up to `1030` in 5 cells per cylinder (`rows 30..34, col 2`). The editor
  permits `0..1088` on 2D ignition maps so stock `1030` cells are never rejected
  or silently altered, while noting that values above `1024` are clamped at
  runtime.
- **Per-gear 1D ignition ceilings:** On `mje_256`, gears 2 and 3 have distinct
  retarded advance ceilings (dips to `284` in gear 2 and `190` in gear 3 on
  `D41`, vs gears 1/4/5/6 identical). On `mje_512` and `mkn_512`, all 6 curves
  are identical in stock.
- **Rev limiters:** `rev_limit_main` `[resume, cut]` feeds the hysteresis helper
  (`@0x2C29A` on `mje_256`) driving the master fuel-cut flag (`0x400000EC`). The
  ignition-cut limiter adds `rev_limit_ign_offset` (stock `500` RPM) to both
  `resume` and `cut` (`12400/12500` on `MJE`, `13400/13500` on `MKN`).

---

## 4. Bounded edit limits

| Kind | Allowed categories | Limits |
| --- | --- | --- |
| `cell` | `fuel_map`, `fuel_tps` | `0..65535`, step `<= max(15%, 20)` |
| `cell` | `ign` (2D) | `0..1088` (runtime clamped `<= 1024`), step `<= +-48` |
| `cell` | `ign_fallback`, `ign_ceiling` (1D) | `0..1024`, step `<= +-48` |
| `scale` | `fuel_map`, `fuel_tps` | `pct` in `[-15.0, +15.0]`, clamped `0..65535` |
| `offset` | `ign`, `ign_fallback`, `ign_ceiling` | `delta_raw` in `[-48, +48]`, clamped to `0..1088` (2D) or `0..1024` (1D) |
| `rev_limit` | `rev_limit_pair` | `6000..15000` RPM, `cut - resume >= 50`, step `<= +-1500` RPM |
| `scalar` | `rev_limit_offset` | `100..2000` RPM, step `<= +-1000` RPM |

Overlapping edits in one request are rejected. `apply_edits` verifies post-build
that only claimed calibration bytes and the single `end - 8` checksum byte
changed.

---

## 5. Explicit exclusions

- 32 KiB bootloader (`[0x00000, 0x08000)`), executable VLE code, and INTC
  vectors.
- All ROM pointer tables, axes, `ign_thr`, `ign_ceiling_offsets`, and trailing
  `0x0000` alignment pads.
- SW ID, 18-byte `0xFFD0` footer, checksum byte (updated only via
  `repair_honda_keihin`), `MIKRTH` / `tasiro` markers, ECMID, boot bypass byte,
  and app bypass byte.
- Factory-disabled 3-state VSS vehicle-speed limiter `(65533, 65534, 65535)`
  (`0x2CB30` / `0x39284` / `0x42A28`) and its per-gear cut-pattern bytes.
- MAP-mode transient fuel-trim RPM cutoff (`0x158B0` `11500/12000`, `0x15484`
  `11500/12000`, `0x15508` `12900/13000`; skipped in TPS mode).
- `MKN-T11` 14-table `38x25 u16be` HSTC traction-control block (`@0x4D88C`,
  `0x4E510..`, stride `0x76C`).
- All emissions, O2/closed-loop, PAIR, EVAP, and immobilizer flags, plus any
  opcode/binary patches.

---

## 6. Warning: upstream 16,703-byte `MJE` / `MKN` community XDFs

All 19 `16,703`-byte XDF files for `MJE` (11) and `MKN` (8) under
`ApexECUVault/01_MOTORCYCLES/HONDA/CBR_SPORT/CBR1000RR_FIREBLADE/` (tagged
`[Master Tuning Definition - Antigravity 2026]`) are **generic placeholder
templates**, not real CB650/CBR650 definitions:

- They declare `29x29` `8-bit` `lsbfirst="1"` tables (real tables are `35x25`
  `16-bit` big-endian) with `VTEC / VVT / Cams` and `Turbo & Boost` categories.
- They point directly into the **MPC560x bootloader `[0x00000, 0x08000)`**
  (`0x0DA8`, `0x10F1`, `0x143A`, and `0x17A0`–`0x17A6` with `X/3.64086` — where
  `0x17A0` is live PowerPC VLE boot startup code right after reset entry
  `0x1558`). Applying those XDFs corrupts the bootloader and triggers the boot
  checksum halt `0xC300`.

GuzziOnBoard bundles zero `MJE`/`MKN` XDFs; use `export-xdf` from a verified
readout to emit a clean-room TunerPro 1.60 XDF from the VLE-verified addresses
above.

---

## 7. Catalog coexistence & usage

The 7 `honda_cb650_offline` vehicle rows in `guzzionboard/catalog/vehicles.json`
coexist with the 7 unchanged `honda_pgmfi_research` Honda 650 rows.

```bash
python -m guzzionboard honda-keihin-cb650 verify /abs/path/to/38770-MJE-D41.bin
python -m guzzionboard honda-keihin-cb650 inspect /abs/path/to/38770-MJE-D41.bin --text
python -m guzzionboard honda-keihin-cb650 build /abs/path/to/38770-MJE-D41.bin \
  --edits '[{"kind":"scale","map":"fuel_tps_cyl1","pct":2.0},{"kind":"rev_limit","map":"rev_limit_main","resume_rpm":12200,"cut_rpm":12300}]' \
  --out /abs/path/to/out.bin --manifest /abs/path/to/out.json
python -m guzzionboard honda-keihin-cb650 export-xdf /abs/path/to/38770-MJE-D41.bin \
  --out /abs/path/to/38770-MJE-D41.xdf
```

HTTP `POST /api/tools/honda-keihin-cb650` supports `action` values `inspect`,
`verify`, `preview`, `build`, and `export-xdf`. `build` requires
`confirm: "BUILD RESEARCH HONDA KEIHIN CB650 BIN"`, `expected_source_sha256`,
and `expected_output_sha256`, writing an exclusive `0600` copy and JSON manifest
under `data_root()/research/honda-keihin-cb650/`. The hosted demo returns HTTP
`501` (`demo_local_only`).
