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

No plaintext 2 MiB firmware binaries are bundled in this repository. The first
seven plaintext digests (`5JCZSJ10`, `5JCZSJB0`, `5JCZSNC0`, and `8J16ST*`)
were verified offline against external reads from
[`kaivyy/ApexECUVault`](https://github.com/kaivyy/ApexECUVault/tree/9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b)
(`MIT`, commit `9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b`). The five remaining
stock Hayabusa Gen 3 reads (`5JCZSJ00`, `5JCZSJ20`, `5JCZSJ30`, `5JCZSJ40`,
`5JCZSJA0`) were verified offline against the unmodified 2 MiB `.bin` files in
[`clintchipley21-ui/Gen-3-hayabusa-binary-and-xdf`](https://github.com/clintchipley21-ui/Gen-3-hayabusa-binary-and-xdf/tree/69290effd3191f0321b8c8358e01f8d661c7c877)
(commit `69290effd3191f0321b8c8358e01f8d661c7c877`, no license stated —
consulted under the standing license policy in
[EXTERNAL_MOTORCYCLE_RESEARCH.md](EXTERNAL_MOTORCYCLE_RESEARCH.md); `5JCZSJ10`
in that repository is byte-identical `c790a446...` to `ApexECUVault`):

| ECU ID (`0x1FFCD0`) | Header (`0x1FFAE4`) | Part / Model | Mode | F1 (`0x1FFAFE`) | F3a `w0` (`0x1FFEF8`) | F3b `w1` (`0x1FFEFC`) | CVN (`0x1FFED4`) | SHA-256 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `5JCZSJ00` | `ECM-010L0-0` | `32990-10L0*` Hayabusa Gen 3 | **Editable** (43 maps + 8 scalars) | `0x7A9F` | `0xA7C81FCD` | `0x6B9C22D8` | `0xFC39` | `68f9a893797f8dceb00d600529872a5ff5470f18b63db4067e6e360082a1a4f7` |
| `5JCZSJ10` | `ECM-010L0-0` | `32990-10L1*` Hayabusa Gen 3 | **Editable** (43 maps + 8 scalars) | `0x7DA2` | `0x76F5438E` | `0x679A23E8` | `0xB159` | `c790a44631ea78ee17e5dbcb35a4b8a1ae1a91fd0de5772634c5e2a14bb32e54` |
| `5JCZSJ20` | `ECM-010L0-0` | `32990-10L2*` Hayabusa Gen 3 | **Editable** (43 maps + 8 scalars) | `0x6239` | `0x9B5FF6B9` | `0x6C9C23D6` | `0x4BCE` | `9d10bf24949bdee43e860a688ccab1110680e0d6f95f45839b848ec4d46510a1` |
| `5JCZSJ30` | `ECM-010L0-0` | `32990-10L3*` Hayabusa Gen 3 | **Editable** (43 maps + 8 scalars) | `0x94B8` | `0x605C06EC` | `0x679B23E8` | `0xE87B` | `a3a81f3e443d9456abefa927ef0862066282b97ed1a13ca4dd9379d9243079bf` |
| `5JCZSJ40` | `ECM-010L0-0` | `32990-10L4*` Hayabusa Gen 3 | **Editable** (43 maps + 8 scalars) | `0x8752` | `0x8338BA54` | `0x6C9B23D6` | `0x8333` | `676daf1c0048e9d0622b4ab2466f3e98e22e29623185d1c602698700f63c0c8d` |
| `5JCZSJA0` | `32920-10LA*` | `32920-10LA*` Hayabusa Gen 3 | **Editable** (43 maps + 8 scalars) | `0xD24A` | `0xCD1261AB` | `0x6C9C23D6` | `0xB5C8` | `a112eb07d29ae270a7e0759fb225bb44e987ce3a97e3378b50db2cdc21a31b56` |
| `5JCZSJB0` | `32920-10LB*` | `32920-10LB*` Hayabusa Gen 3 | **Editable** (43 maps + 8 scalars) | `0xF16A` | `0x064345E5` | `0x0AE81D67` | `0xB9B9` | `00d074c48e81d8aed46f0a0a85a19a065d11faeecb41d33703b3a5d3161cef1f` |
| `5JCZSNC0` | `32920-10LC*` | `32920-10LC*` Hayabusa Gen 3 | **Editable** (43 maps + 8 scalars) | `0x767D` | `0x88042A37` | `0x809B22E5` | `0x846C` | `1d2fa485bc5a80d36922eac7be2e83bf80b906f1bb7339c8853fe231edca37d2` |
| `8J16ST01` | `ECM-010L0-0` | `32990-48L00` GSX-R1000/R M7 | **Editable** (43 maps + 22 scalars) | `0xFCE7` | `0xD7958C71` | `0x296E5D4D` | `0x3336` | `309a2b35d42d472a452379390c30378c150ab2be9d88a133e1340be2f1160e6c` |
| `8J16ST11` | `ECM-010L0-0` | `32990-48L10` GSX-R1000/R M7 (US) | **Editable** (43 maps + 22 scalars) | `0xAEE0` | `0xDFE1C7A0` | `0x286F5E4C` | `0xF407` | `02f55bc25d2be7ae8e27f8389908d4170a3adcd653cb3d0b958141a44de80ff8` |
| `8J16ST21` | `ECM-010L0-0` | `32990-48L20` GSX-R1000/R M7 (EU) | **Editable** (43 maps + 22 scalars) | `0x4FFA` | `0x6FBAF981` | `0x97785CBD` | `0x09B4` | `6477865db35b18de7574695a83f53bd17e66729b967d219d3fa2038edb19f5fe` |
| `8J16ST30` | `ECM-010L0-0` | `32990-48L30` GSX-R1000/R M7 | **Editable** (43 maps + 22 scalars) | `0x5370` | `0x3ED7C5EB` | `0x98795FBA` | `0x3CCC` | `e14f8103670f06a8d577fb2009ac7fa1241bdab7618806f30a58df5fe3dd0982` |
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
maps and 8 scalars below are verified byte-identical in layout across all eight
`5JCZSJ00`, `5JCZSJ10`, `5JCZSJ20`, `5JCZSJ30`, `5JCZSJ40`, `5JCZSJA0`,
`5JCZSJB0`, and `5JCZSNC0` reads (with identical `0x00000..0x14FFFF` code,
749/749 identical inline LE descriptors, and zero overlapping Z spans), and
every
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

## Curated GSX-R1000/R M7 Maps & Scalars (`8J16ST01/11/21/30`)

All four external 2 MiB dumps (`32990-48L00`, `48L10-US`, `48L20-EU`, `48L30`)
have **zero** differing bytes in the code region `0x10000..0x150000` and
**791/791** identical inline LE descriptors in `0x150000..0x1FF000`. The 43
active maps and 22 active rev-limiter scalars below were located and verified
directly via RH850 machine-code cross-references against `5JCZSJ10` (not by
copying unreviewed auto-ported labels or paid-origin definitions), and all 43
Z spans are non-overlapping and re-validated at runtime:

* **IAP Fuel (8 maps, `0x2A`, `30×50` `u16le`):** `fuel_iap_cyl1..4`
  (`0x157084`, stride `0x58`; pointer table `0x1560E4` loaded at `0x4CAE2`) and
  `fuel_iap_neutral_cyl1..4` (`0x1571E4`, stride `0x58`; pointer table
  `0x1560F4` loaded at `0x4CB20`). X axis descending (`33024..7863` raw), Y axis
  RPM (`800..16000`).
* **TPS Fuel (8 maps, `0x2A`, `26×50` `u16le`):** `fuel_tps_cyl1..4`
  (`0x15733C`, stride `0x50`; pointer table `0x156104` loaded at `0x4CB84`) and
  `fuel_tps_neutral_cyl1..4` (`0x15747C`, stride `0x50`; pointer table
  `0x156114` loaded at `0x4CBC2`).
* **Ignition Advance (4 maps, `0x29`, `23×39` `u8` Z):** `ign_adv_cyl1..4`
  (`0x167BE8`, stride `0x1C`; pointer table `0x1674F8`, loaded at `0x5978A`
  with identical RH850 instructions to Gen 3 `0x526A8`). Same `(X - 64) * 90/256 + 7`
  deg BTDC scaling (stock ~`10.5°` idle, ~`36–37°` WOT).
* **Ignition Dwell (2 maps, `0x2A`, `9×20` `u16le`):** `ign_dwell_1` (`0x167A44`),
  `ign_dwell_2` (`0x167A60`; loaded at `0x5659E`, identical RH850 instructions
  to Gen 3 `0x4F3D0`). X axis `6.5..16.5 V` (`X/51.2`), Y axis RPM.
* **ETV Target (21 maps, `0x2A`, `23×39` `u16le`):** `etv_pwr{1..3}_{n,g1..g6}`
  (`0x174738`, stride `0x1C`; indexed via the same 42-entry `7×6` pointer-table
  permutation at `0x192BA8`, loaded at `0x8BE3E`, identical to Gen 3 `0x7C4E0`).
  Modes 1–3 are active (descending mean opening: PWR 1 > PWR 2 > PWR 3) and
  carry the regional US (`48L00`) vs EU (`48L20`) calibration differences across
  `g1..g6`; mode 4–6 slots (`idx 21..41`) are all zero and excluded.
* **Rev-Limiter Scalars (22 × `u16le`, `X/2.56` RPM, `0x154C14..0x154C33` and
  `0x154C38..0x154C43`):** byte-identical across all four `48L*` dumps and
  disjoint from all 791 inline descriptors, verified directly by RH850
  disassembly of `0x2BEFA..0x2C3EC` and `0x2C7AC..0x2C82C` vs Gen 3 `5JCZSJ10`
  (bounded to `4000..16500` RPM):
  * **Mode & gate logic:** `0x2BF72` checks the gear-position sensor ADC
    (`-0x5C60[r4]`) against 6 `[lo, hi]` gear-voltage windows at
    `0x1743B2..0x1743C9` (with `0x174487 == 0x80` and fault getter
    `0x85DBE == 0`). When in a valid gear (1–6), `0x2C048` reads
    `ROM[0x154DC9]`: `0x80` on M7 selects **mode 1** (4-stage progressive cut),
    whereas `0x00` at Gen 3 `0x154447` selects **mode 2** (single-pair hard
    cut). When outside the 6 gear windows or GPS-faulted for `>= ROM[0x154DCA]`
    (`75`) ticks (and at init `@0x2BF60`), mode switches to **mode 3**
    (single-pair hard cut). `0x2C350` sets the warm/cold flag (`bit 4` of
    `0xFEBF5E96`) using coolant-temp hysteresis `ROM[0x154DCB/CC]` (`64/85` =
    `0.0/13.1 °C` at `raw/1.6 - 40`), post-crank delay from the 13-point 1-D
    descriptor `0x150B68` (`0x151570`/`0x15158C`), and fault getter
    `0x36C34 == 0`.
  * **In-gear warm 4-stage progressive fuel cut (`rev_limit_prog_s{1..4}_{off,on}`,
    `0x154C14..0x154C23`, mode 1, `bit 4 == 1`, `0x2C088`):** four `(OFF, ON)`
    hysteresis pairs driving `0xFEBF5E8C ∈ {0, 1, 2, 3, 4}` (stock:
    `s1` `14393.4/14393.8`, `s2` `14394.1/14394.5`, `s3` `14394.9/14423.0`,
    `s4` `14451.2/14507.0` RPM; raw `36847/36848`, `36849/36850`,
    `36851/36923`, `36995/37138`). In the fuel-cut arbiter `0x2C7AC`, stage `0`
    is no cut, stages `1..3` assert partial progressive cut (consumed by
    `0x53024`), and stage `4` asserts full fuel cut.
  * **In-gear cold/warmup 4-stage progressive fuel cut
    (`rev_limit_prog_cold_s{1..4}_{off,on}`, `0x154C24..0x154C33`, mode 1,
    `bit 4 == 0`, `0x2C12A`):** same 4-stage hysteresis ladder (stock:
    `s1` `9899.6/9900.0`, `s2` `9900.4/9900.8`, `s3` `9901.2/9927.0`,
    `s4` `9946.9/10000.0` RPM; raw `25343/25344`, `25345/25346`,
    `25347/25413`, `25464/25600`).
  * Both 4-stage ladders enforce `s1_off < s1_on <= s2_off < s2_on <= s3_off < s3_on <= s4_off < s4_on`
    so every stage retains strict `OFF < ON` hysteresis without crossing an
    adjacent stage.
  * **Neutral/fallback warm single-pair fuel cut** (`rev_limit_neutral_fuel_off/on`,
    `0x154C38/0x154C3A`, mode 3, `bit 4 == 1`, `@0x2C216`, stock
    `14205.1/14244.9` RPM, raw `36365/36467`).
  * **Neutral/fallback cold/warmup single-pair fuel cut**
    (`rev_limit_neutral_alt_fuel_off/on`, `0x154C3C/0x154C3E`, mode 3,
    `bit 4 == 0`, `@0x2C250`, stock `9946.9/10000.0` RPM, raw `25464/25600`).
  * **Ignition-cut backstop** (`rev_limit_ign_off/on`, `0x154C40/0x154C42`,
    always evaluated `@0x2C284`, stock `14648.0/14705.9` RPM, raw
    `37499/37647`).
  * **Withheld:** unlike Gen 3 (where `0x1542A4..0x1542C3` hold disabled
    `0xFFEE..0xFFFF` sentinels), M7 sets the mode-2 single in-gear slot
    `0x154C34/0x154C36` to disabled sentinels `0xFE00/0xFF00` (`25400/25500`
    RPM); it stays withheld alongside the mode/debounce/ECT-gate bytes
    (`0x154DC9..0x154DCC`), warm-up delay table (`0x150B68`), and 6 GPS windows
    (`0x1743B2..0x1743C9`).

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
  paid-origin `Suzuki-GSXR1300-32910-10LX0.xdf` excluded). The five stock
  Hayabusa Gen 3 `.bin` reads not mirrored in `ApexECUVault` (`5JCZSJ00`,
  `5JCZSJ20`, `5JCZSJ30`, `5JCZSJ40`, `5JCZSJA0`) were verified offline against
  [`clintchipley21-ui/Gen-3-hayabusa-binary-and-xdf`](https://github.com/clintchipley21-ui/Gen-3-hayabusa-binary-and-xdf/tree/69290effd3191f0321b8c8358e01f8d661c7c877)
  commit `69290effd3191f0321b8c8358e01f8d661c7c877` (no license stated;
  consulted under the standing license policy in
  [EXTERNAL_MOTORCYCLE_RESEARCH.md](EXTERNAL_MOTORCYCLE_RESEARCH.md) — no
  upstream code, decompilation, XDFs, or custom `race/` builds are used or
  bundled).
* **Bootloader unread:** standard 2 MiB OBD/bench reads leave `0x00000..0x0FFFF`
  as `0xFF`, so this module cannot rule out an additional bootloader-only check
  beyond Field 1 and Field 3.
* **GSX-R1000/R M7 (`8J16ST*`) remaining items:** only the 43 ROM-xref maps and
  22 active rev-limiter scalars (two 4-stage progressive ladders plus three
  single-pair limiters) are enabled for editing. The disabled
  `0x154C34/0x154C36` sentinel (`25400/25500` RPM), the mode/debounce/ECT-gate
  bytes (`0x154DC9..0x154DCC`), the warm-up delay table (`0x150B68`), the 6 GPS
  windows (`0x1743B2..0x1743C9`), the 21 all-zero ETV mode 4–6 slots, and the
  remaining 748 unlabeled descriptors are excluded (see
  `guzzionboard/recovered-xdfs/suzuki_gsxr1000_32990-48L00_v0.1.xdf` only for
  unreviewed auto-ported labels, not used by this module).
* **Excluded:** DTC masks, O2/PAIR/EVAP switches, top-speed limiters, the 40
  stock-duplicate inactive blend/spare fuel slots, all bytes `< 0x150000`,
  unchecked RH850 IDs (e.g. GSX-S1000, DR-Z4S), container-wrapped reads (e.g.
  `5JCUSJ40.ori`), custom `race/` speed-density builds, and any ECU flashing or
  transport.
