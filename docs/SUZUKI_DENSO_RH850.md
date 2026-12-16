# Suzuki Denso RH850 (`R7F701201`, 2 MiB) — Offline Editor

Offline, stdlib-only verifier, three-field checksum repairer, descriptor-backed
calibration editor, and TunerPro 1.60 `.xdf` exporter for 2 MiB (`0x200000`)
Suzuki Denso RH850 (`R7F701201`) P-Flash `.bin` reads.

* **Status:** offline only (`flash_ready: false`, `hardware_tested: false`).
  Reported under `container_editors` (`id: "suzuki-denso-rh850"`).
* **Modules:** `guzzionboard/suzuki_denso_rh850.py`,
  `guzzionboard/suzuki_denso_rh850_tune.py`, reusing little-endian inline
  descriptor helpers in `guzzionboard/denso_lookup.py`.
* **Checksum family:** `suzuki_denso_rh850` in
  `guzzionboard/ecu_image_checksums.py`.
* **CLI:** `python -m guzzionboard suzuki-denso-rh850 {inspect,verify,build,export-xdf}`.
* **HTTP API:** `POST /api/tools/suzuki-denso-rh850` (local workstation only;
  returns `501 demo_local_only` in the hosted demo). Confirmation phrase for
  `build`: `"BUILD RESEARCH SUZUKI DENSO RH850 BIN"`.

## Supported ECU IDs & Verified Digests

No plaintext 2 MiB firmware binaries are bundled in this repository. Every
plaintext digest below was verified offline against external reads from
[`kaivyy/ApexECUVault`](https://github.com/kaivyy/ApexECUVault/tree/9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b)
(`MIT`, commit `9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b`):

| ECU ID (`0x1FFCD0`) | Header (`0x1FFAE4`) | Part / Model | Mode | F1 (`0x1FFAFE`) | F3a `w0` (`0x1FFEF8`) | F3b `w1` (`0x1FFEFC`) | CVN (`0x1FFED4`) | SHA-256 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `5JCZSJ10` | `ECM-010L0-0` | `32990-10L1*` Hayabusa Gen 3 | **Editable** (43 maps + 8 scalars) | `0x7DA2` | `0x76F5438E` | `0x679A23E8` | `0xB159` | `c790a44631ea78ee17e5dbcb35a4b8a1ae1a91fd0de5772634c5e2a14bb32e54` |
| `5JCZSJB0` | `32920-10LB*` | `32920-10LB*` Hayabusa Gen 3 | **Editable** (43 maps + 8 scalars) | `0xF16A` | `0x064345E5` | `0x0AE81D67` | `0xB9B9` | `00d074c48e81d8aed46f0a0a85a19a065d11faeecb41d33703b3a5d3161cef1f` |
| `5JCZSNC0` | `32920-10LC*` | `32920-10LC*` Hayabusa Gen 3 | **Editable** (43 maps + 8 scalars) | `0x767D` | `0x88042A37` | `0x809B22E5` | `0x846C` | `1d2fa485bc5a80d36922eac7be2e83bf80b906f1bb7339c8853fe231edca37d2` |
| `8J16ST01` | `ECM-010L0-0` | `32990-48L00` GSX-R1000/R M7 | Checksum-only + 791 descriptors | `0xFCE7` | `0xD7958C71` | `0x296E5D4D` | `0x3336` | `309a2b35d42d472a452379390c30378c150ab2be9d88a133e1340be2f1160e6c` |
| `8J16ST11` | `ECM-010L0-0` | `32990-48L10` GSX-R1000/R M7 (US) | Checksum-only + 791 descriptors | `0xAEE0` | `0xDFE1C7A0` | `0x286F5E4C` | `0xF407` | `02f55bc25d2be7ae8e27f8389908d4170a3adcd653cb3d0b958141a44de80ff8` |
| `8J16ST21` | `ECM-010L0-0` | `32990-48L20` GSX-R1000/R M7 (EU) | Checksum-only + 791 descriptors | `0x4FFA` | `0x6FBAF981` | `0x97785CBD` | `0x09B4` | `6477865db35b18de7574695a83f53bd17e66729b967d219d3fa2038edb19f5fe` |
| `8J16ST30` | `ECM-010L0-0` | `32990-48L30` GSX-R1000/R M7 | Checksum-only + 791 descriptors | `0x5370` | `0x3ED7C5EB` | `0x98795FBA` | `0x3CCC` | `e14f8103670f06a8d577fb2009ac7fa1241bdab7618806f30a58df5fe3dd0982` |
| `5JCXSJ10` | `ECM-010L0-0` | Bundled `docs/Hayabusa gen 3 stock.bin` | **Refused** (scrambled lower flash) | `0x8E90` (fail) | `0x8FDC5C3C` (fail) | `0xBD7DED6F` (fail) | `0x75A2` | `7e6d11454c11692bfcd2fc478329d5702445684dc24d7c5a23c8d542a32e9944` |

> **Why `docs/Hayabusa gen 3 stock.bin` (`5JCXSJ10`) fails:** bytes
> `0x00000..0x0BDC97` are scrambled/encrypted (Shannon entropy `7.997` vs
> `6.784` on plaintext reads, and `0x00000..0x0FFFF` is non-`0xFF`), while
> `0x150000+` is plaintext (748 inline LE descriptors). `inspect` diagnoses this
> explicitly (`code_region_plaintext=false`), `verify` returns `ok=false`, and
> `repair` / `build` / `export-xdf` refuse to touch it.

## Trailer Layout & Checksum Algorithm

Every 2 MiB image shares a fixed 32-byte structural trailer (dual `5A A5 A5 5A`
markers at `0x1FFBFC` and `0x1FFE00`, explicit range descriptors at `0x1FFAF4`
and `0x1FFEF0`, and `u32le(1)` at `0x1FFF00`). Repair runs strictly in order
**Field 1 → Field 3a → Field 3b** and touches only the 10 bytes at
`0x1FFAFE..0x1FFAFF` and `0x1FFEF8..0x1FFEFF`:

1. **Field 1 (`0x1FFAF4`, 12 B):** `[0x10000:u32le][0x1FFAFB:u32le][0x0000:u16][crc16:u16be]`.
   `crc16` is `CRC-16/CCITT-FALSE` (poly `0x1021`, init `0xFFFF`, non-reflected,
   xorout `0x0000`) over `buf[0x10000:0x1FFAFC]`, stored big-endian at `0x1FFAFE`.
2. **Field 3a (`0x1FFEF8`, `u32le`):** descriptor `[0x10000:u32le][0x1FFEF7:u32le]`
   at `0x1FFEF0` (referenced via pointer at `0x142510` in both Hayabusa Gen 3 and
   GSX-R1000 M7). `sum32le(buf[0x10000:0x1FFEFC]) & 0xFFFFFFFF == 0x5AA5A55A`.
   Confirmed directly in RH850 ROM routine `FUN_ram_000279b4` (sets fault `0x102`).
3. **Field 3b (`0x1FFEFC`, `u32be`):** `sum32be(buf[0x10000:0x1FFF00]) & 0xFFFFFFFF == 0x5AA55AA5`,
   computed *after* stamping Field 1 and Field 3a.

### OBD-II CVN Constant (`0x1FFED4`) — Preserved Untouched

`0x1FFED4` (`u16le`) is read by `FUN_ram_00056c14` alongside a `CRC-16/XMODEM`
(`0x1021` lookup table at `0x150064` on Hayabusa Gen 3, `0x1501CE` on GSX-R1000 M7)
covering `0x00000..0x1FFED3` (including the unread bootloader `0x00000..0x0FFFF`)
to compute and cache the 32-bit SAE J1979 Mode 09 PID 06 Calibration Verification
Number (CVN). It does not raise a fault or checksum error, and GuzziOnBoard
**never modifies or spoofs it** (`cvn_untouched: true`).

## Curated Hayabusa Gen 3 Maps & Scalars

Unlike big-endian SuperH/M32R Denso ECUs (which pack descriptors in one array),
RH850 interleaves the same 16-byte 2-D (`<BBxxIIxxxx`) and 20-byte 3-D
(`<BBBxIIIxxxx`) descriptors inline within `0x150000..0x1FF000`. All 43 active
maps and 8 scalars below are verified byte-identical in layout across
`5JCZSJ10`, `5JCZSJB0`, and `5JCZSNC0` with zero overlapping Z spans, and every
descriptor is re-validated at runtime (kind, shape, zero padding, pointer
bounds/alignment, and axis monotonicity):

* **IAP Fuel (8 maps, `0x2A`, `30×50` `u16le`):** `fuel_iap_cyl1..4` (base
  `0x155A40`, stride `6 × 0x58`) and `fuel_iap_neutral_cyl1..4` (`0x156280`,
  stride `0x58`). X axis descending (raw), Y axis RPM (`X/2.56`).
* **TPS Fuel (8 maps, `0x2A`, `26×50` `u16le`):** `fuel_tps_cyl1..4` (base
  `0x1563D8`, stride `6 × 0x50`) and `fuel_tps_neutral_cyl1..4` (`0x156B58`,
  stride `0x50`).
* **Ignition Advance (4 maps, `0x29`, `23×39` `u8` Z):** `ign_adv_cyl1..4`
  (`0x1831E8`, stride `0x1C`). Display scaling `(X - 64) * 90/256 + 7` deg BTDC.
* **Ignition Dwell (2 maps, `0x2A`, `9×20` `u16le`):** `ign_dwell_1` (`0x183044`),
  `ign_dwell_2` (`0x183060`). X axis voltage (`X/51.2` V), Y axis RPM.
* **ETV Target (21 maps, `0x2A`, `23×39` `u16le`):** `etv_pwr{1..3}_{n,g1..g6}`
  (`0x18F344`, stride `0x1C`). Compact XDF exports PWR 1 (29 tables total);
  `--all-maps` exports all 43 tables. Fuel, dwell, and ETV Z cells remain in
  exact raw `u16le` counts because unverified upstream equations (such as
  `X/364.08` on ETV reaching `122.4` deg at raw `44564`) are not adopted as
  authoritative units.
* **Rev-Limiter Scalars (8 × `u16le`, `X/2.56` RPM, `0x1542C4..0x1542D3`):**
  in-gear fuel (`rev_limit_fuel_off/on`, stock `11100/11200`), neutral fuel
  (`rev_limit_neutral_fuel_off/on`, `10700/10800`), alternate neutral fuel
  (`rev_limit_neutral_alt_fuel_off/on`, `10700/10800`), and ignition backstop
  (`rev_limit_ign_off/on`, `11900/12000`). Bounded to `4000..13500` RPM with
  strict `OFF < ON` hysteresis on all four pairs.

## CLI Examples

```bash
python -m guzzionboard suzuki-denso-rh850 inspect /path/to/5JCZSJ10.bin --text
python -m guzzionboard suzuki-denso-rh850 verify /path/to/5JCZSJ10.bin
python -m guzzionboard suzuki-denso-rh850 build /path/to/5JCZSJ10.bin \
  --edits '[{"kind":"scale","map":"fuel_iap_cyl1","pct":2.0},{"kind":"scalar","name":"rev_limit_fuel_off","rpm":11300},{"kind":"scalar","name":"rev_limit_fuel_on","rpm":11400}]' \
  --out /tmp/out.bin --manifest /tmp/out.json
python -m guzzionboard suzuki-denso-rh850 export-xdf /path/to/5JCZSJ10.bin --out /tmp/gen3.xdf --all-maps
```

## Provenance, Exclusions & Limits

* Derived clean-room using
  [`clintchipley21-ui/Gen3-hayabusa-bin-xdf`](https://github.com/clintchipley21-ui/Gen3-hayabusa-bin-xdf/tree/7fb2e500ba7c50b06e09b7294e5f9025667688bf)
  commit `7fb2e500ba7c50b06e09b7294e5f9025667688bf` (`MIT`, `Copyright (c) 2024
  DanCycles`; facts only — no decompiled code or firmware imported, and
  paid-origin `Suzuki-GSXR1300-32910-10LX0.xdf` excluded). Unlicensed
  `clintchipley21-ui/Gen-3-hayabusa-binary-and-xdf` is not used.
* **Bootloader unread:** standard 2 MiB OBD/bench reads leave `0x00000..0x0FFFF`
  as `0xFF`, so this module cannot rule out an additional bootloader-only check
  beyond Field 1 and Field 3.
* **GSX-R1000/R M7 (`8J16ST*`):** checksum-only + 791 unlabeled inline LE
  descriptors. See `guzzionboard/recovered-xdfs/suzuki_gsxr1000_32990-48L00_v0.1.xdf`
  for unreviewed auto-ported labels (not enabled for editing here).
* **Excluded:** DTC masks, O2/PAIR/EVAP switches, top-speed limiters, the 40
  stock-duplicate inactive blend/spare fuel slots, all bytes `< 0x150000`,
  unchecked RH850 IDs (e.g. `5JCZSJ40` without a verified stock 2 MiB dump,
  GSX-S1000, DR-Z4S), and any ECU flashing or transport.
