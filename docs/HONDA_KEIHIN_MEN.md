# Honda Keihin CRF450R PE05 (`38770-MEN-E21`)

Clean-room offline verifier, inspector, bounded calibration editor, and TunerPro
1.60 XDF exporter for the verified 256 KiB half-populated (lower 128 KiB active,
upper 128 KiB erased `0xFF`) big-endian **Renesas M32R** stock readout
`38770-MEN-E21` (`MENL405`, CRF450R PE05, 2009):

- **Profile ID:** `honda_crf450r_men_offline` (`guzzionboard/catalog/ecus/honda_crf450r_men_offline.json`)
- **CLI:** `python -m guzzionboard honda-keihin-men {inspect|verify|build|export-xdf}`
- **HTTP API (local only):** `POST /api/tools/honda-keihin-men`
- **Status:** `flash_ready = false`, `hardware_tested = false` (offline file
  tool only; no K-Line, CAN, serial transport, or seed/key exchange). See
  [PHYSICAL_WRITE_POLICY.md](PHYSICAL_WRITE_POLICY.md).
- **No proprietary binaries bundled:** Users supply their own raw 256 KiB `.bin`
  readout. The external dump is byte-identical across
  `kaivyy/ApexECUVault@9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b` (MIT),
  `AlexKovalevich/HondaECU@db0a6cb8e516aac2406a231380c93e258c722b7c` (GPL-3.0),
  `aeaphichart/HondaECU-1@b59ae98baf092def23d7c34d5ef5f43bd6aba952` (GPL-3.0),
  and `guzzionboard/catalog/honda_keihin_corpus.json`. Upstream directories are
  labeled `CRF450R_MEN_2009-2012`, while Honda OEM part `38770-MEN-E21` is the
  2009 PE05 ECU (2011 uses `MEN-E52`; 2014 uses `MEN-A73`).

---

## 1. Verified stock calibration

Images are keyed strictly by the 8-byte SW ID `MENL405 ` at `0x1FF74` (copied to
RAM `0x808834` by `@0x13DF0`; no `MIKRTH` marker or 5-byte ECMID string is
present in flash) after checking the 256 KiB size, fully erased upper 128 KiB
`[0x20000, 0x40000)`, 26 M32R instruction anchor words, 12 `(MS0, MS1)` ROM
pointer pairs, 3 strictly increasing `MS0` axes, config/flag block
`0x042C8..0x042D4`, erased post-map gap `0x17948..0x1FF4F`, 36-byte tail header
`0x1FF50..0x1FF73`, 116-byte `0xFF` post-SW pad, pre-checksum marker
`0x1FFF0..0x1FFF9`, and `half-tail-end-6-aaaa` suffix (`FF AA AA AA AA` at
`0x1FFFB..0x1FFFF`).

| Part number | SW ID (`0x1FF74`) | Chassis / years | Stock CS (`0x1FFFA`) | SHA-256 |
| --- | --- | --- | --- | --- |
| `38770-MEN-E21` | `MENL405 ` | PE05 / 2009 (449 cc) | `0xDF` | `f100797699934904c48f3d86a5e7e67826be6ae7998729bc1797decae2030694` |

Other half-populated M32R dumps — including `38770-EKCJ-J000` (`EKCK102 `,
different boot, `0x1FFFA = 0x00`, lower 128 KiB sum `0x04`,
`[0x04000, 0x0D000)` sum `0xE8`, `[0x0D000, 0x20000)` sum `0x1C`) — are rejected
fail-closed.

---

## 2. Three-region split checksum & `MS0`-only layout (M32R)

- **Boot checksum (`@0x01240`, called `@0x008FC`):** Sums `[0x00000, 0x04000)`
  mod 256 == `0` (boot pad byte `0x03E20 = 0x5A`). **No bypass**; faults
  `0xC300` to `@0x01364`.
- **Code checksum (`@0x09324`, called `@0x04268`):** Sums `[0x04000, 0x0D000)`
  mod 256 == `0` (pad byte `0x0CFFF = 0xF9`). Checks bypass bit 7 at `0x042CC`
  (`and3 r2, r2, #0x0080`); faults `0xC300` to `@0x01364`. **Read-only:** repair
  is refused if this sum is non-zero because `0x1FFFA` only balances
  `[0x0D000, 0x20000)`.
- **Calibration/upper checksum (`@0x0946C`, called `@0x042E4`):** Sums
  `[0x0D000, 0x20000)` mod 256 == `0`. Checks bypass bit 7 at `0x042CC`; faults
  `0xC300` to `@0x01364`. Checksum byte sits at `0x1FFFA`
  (`half-tail-end-6-aaaa`).
- **Periodic checksum (`@0x1448C`):** Sweeps `0x200` bytes/tick from `0x00000`
  wrapping at `0x40000`. Checks bypass bit 7 at `0x042CC`; faults `0xC400` to
  `@0x14504`. Because `[0x20000, 0x40000)` is `0x20000` bytes of `0xFF`, its
  modulo-256 sum is `0`; the verifier requires that the entire upper half stays
  `0xFF`.
- **Repair:** Delegates to `guzzionboard.ecu_image_checksums.repair_honda_keihin`
  only after verifying layout, boot sum == `0`, code sum `[0x04000, 0x0D000)` ==
  `0`, upper-half all `0xFF`, and `0x042CC & 0x80 == 0`.
- **Unreachable `MS1`:** Every store to the map-set selector RAM byte `0x8041F9`
  writes `0` (`@0x059FC` and `@0x05A10`). `MS1` holds a vestigial unlocalized
  template (`fuel_map` max `6313`, main rev limit `16000/16032` RPM, ign-cut
  offset `2000` RPM, three identical ignition maps `96..176`) and is kept
  strictly read-only.

---

## 3. Verified calibration addresses (8 active `MS0` entries)

| Item | Shape / type | `MS0` address | `MS1` (RO) | Ptr pair | Notes |
| --- | --- | --- | --- | --- | --- |
| `tps_18` axis (RO) | `18 x u16be` | `0x14DDC` | `0x14E3A` | `0x14DB4` | `0..798` |
| `rpm_29` axis (RO) | `29 x u16be` | `0x14E00` | `0x14E5E` | `0x14DC4` | `1000..12000` RPM |
| `map_18` axis (RO) | `18 x u8` | `0x14E98` | `0x14EAA` | `0x14DBC` | `0..249` |
| `fuel_map` | `29x18 u16be` | `0x15CBC` | `0x164E4` | `0x14DCC` | Speed-density (`429..8898`), `0x804006 == 0` |
| `fuel_tps` | `29x18 u16be` | `0x160D0` | `0x168F8` | `0x14DD4` | Alpha-N (`665..8898`), `0x804006 != 0` |
| `ign_state3` | `29x18 u8` | `0x16D0C` | `0x1732A` | `0x15508` | `0x8041EE == 3` (`85..213`; `== state2` stock) |
| `ign_state2` | `29x18 u8` | `0x16F16` | `0x17534` | `0x15510` | `0x8041EE == 2` (`85..213`; `== state3` stock) |
| `ign_state1` | `29x18 u8` | `0x17120` | `0x1773E` | `0x15518` | `0x8041EE == 1`/else (`87..213`; 24 diffs vs `state3`) |
| `ign_fallback` | `29x1 u8` | `0x15528` | `0x15545` | `0x15520` | `0x8042F3 != 0` (`85..171`), lookup `@0x0A42C` |
| `rev_limit_main` | `1x2 u16be` | `0x154D8` | `0x154DC` | `0x154C8`/`0x154D0` | `11250/11450` RPM (`@0x0EC60..0x0EC98`) |
| `rev_limit_ign_offset` | `1x1 u16be` | `0x15884` | `0x15886` | `0x1587C` | `+500` RPM (`-> 11750/11950`, `@0x0FC0C..0x0FC58`) |

Ignition selector `0x8041EE` is computed at `0x057F8` and `0x058C0` from two
3-sample-debounced inputs (`0x8041E8` and `0x8041EB`, threshold `@0x00BC40`):
`1` when `0x8041E8 == 0`, `2` when `0x8041E8 != 0 && 0x8041EB == 0`, and `3`
otherwise. Output is clamped to `0..255` at `0x0A8C8`.

---

## 4. Edit bounds & exclusions

- **Fuel (`fuel_map`, `fuel_tps`):** `scale` `+-15%`, `cell` `+-15%` (min `+-20`
  raw), `0..65535`.
- **Ignition (`ign_state1..3`, `ign_fallback`):** `offset` / `cell` `+-16` raw,
  `0..255` (matching `@0x0A8C8` runtime clamp).
- **Rev limiter (`rev_limit_main`):** `rev_limit` pair `[resume_rpm, cut_rpm]`,
  `6000..13500` RPM, `cut - resume >= 50`, max step `+-1500` RPM.
- **Ignition-cut offset (`rev_limit_ign_offset`):** `scalar`, `100..2000` RPM,
  max step `+-1000` RPM.
- **Exclusions:** Bootloader `[0, 0x4000)`, independent-checksum code region
  `[0x04000, 0x0D000)`, config/flag block `0x042C8..0x042D4` (including bypass
  byte `0x042CC = 0x21`), upper code, all pointer-pair tables, all `MS0`/`MS1`
  axes, the unreachable `MS1` maps and limiters, erased gap
  `0x17948..0x1FF4F`, tail header `0x1FF50..0x1FF73`, SW ID, checksum byte, and
  erased upper 128 KiB `[0x20000, 0x40000)`.

---

## 5. CLI & HTTP API examples

```bash
python -m guzzionboard honda-keihin-men verify /path/to/38770-MEN-E21.bin
python -m guzzionboard honda-keihin-men inspect /path/to/38770-MEN-E21.bin --text
python -m guzzionboard honda-keihin-men build /path/to/38770-MEN-E21.bin \
  --edits '[{"kind":"rev_limit","map":"rev_limit_main","resume_rpm":11450,"cut_rpm":11650}]' \
  --out /tmp/men_mod.bin --manifest /tmp/men_mod.json
python -m guzzionboard honda-keihin-men export-xdf /path/to/38770-MEN-E21.bin \
  --out /tmp/men_e21.xdf
```

`POST /api/tools/honda-keihin-men` (`inspect`, `verify`, `preview`, `build`,
`export-xdf`) is local-only (`501 demo_local_only` in the hosted demo). `build`
requires `confirm = "BUILD RESEARCH HONDA KEIHIN MEN BIN"`,
`expected_source_sha256`, and `expected_output_sha256`, writing an exclusive
`0600` `.bin` plus `.json` manifest under `data_root()/research/honda-keihin-men/`.
