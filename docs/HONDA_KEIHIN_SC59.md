# Honda Keihin CBR1000RR SC59 (`MFL` / `MGP`, 256 KiB M32R)

Clean-room offline verifier, inspector, bounded calibration editor, and
TunerPro 1.60 XDF exporter for Honda CBR1000RR Fireblade SC59 256 KiB
big-endian Renesas M32R `.bin` dumps (`38770-MFL-*` 2008–2011 and
`38770-MGP-*` 2012–2016).

* **Offline only:** `hardware_tested = False`, `flash_ready = False`. Never
  opens a K-Line, CAN, or serial transport and contains no seed/key or flashing
  routines.
* **No firmware bundled:** All 23 calibration specifications were derived by
  clean-room M32R disassembly against 15 stock dumps from
  [AlexKovalevich/HondaECU@db0a6cb8](https://github.com/AlexKovalevich/HondaECU/tree/db0a6cb8e516aac2406a231380c93e258c722b7c)
  (GPL-3.0) and 8 valid stock dumps from
  [kaivyy/ApexECUVault@9fb8f2f5](https://github.com/kaivyy/ApexECUVault/tree/9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b)
  (MIT).
* **Coexists with legacy `honda_cbr1000rr_2012_us`:** The existing hash-locked
  `guzzionboard/honda_tuning.py`, `honda_cbr1000rr_2012_us.json`, and
  `guzzionboard/xdfs/honda/CBR1000RR_2012_US.xdf` are left unchanged for
  backward compatibility.

---

## Supported calibrations (23 verified, 1 refused)

Images are identified by `(sw_id @ 0x3FFDE, ecm_id @ rev.ecm_id_offset)`. The
8-byte SW-ID is ASCII **space-padded** on the right (not NUL-terminated). The
5-byte ECMID sits at `MIKRTH + 0x2C`, followed by `00 20 20 20 20 20 20`.

| Layout | Years | Boot | Checksum layout | Entries | Part number | SW-ID | ECMID | Market | Source |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `mfl_r1` | 2008–2011 | `0x4000` | `tail-end-8-aaaa` | 60 (`MS0`+`MS1`) | `38770-MFL-622` | `MFLA408` | `01005E0301` | Market 03 (FR, 12,300 RPM) | HondaECU |
| `mfl_r1` | 2008–2011 | `0x4000` | `tail-end-8-aaaa` | 60 (`MS0`+`MS1`) | `38770-MFL-644` | `MFLA408` | `01005E0103` | Market 01 (EU/ED) | HondaECU |
| `mfl_r1` | 2008–2011 | `0x4000` | `tail-end-8-aaaa` | 60 (`MS0`+`MS1`) | `38770-MFL-671` | `MFLA408` | `01005E0401` | Market 04 (US/A) | HondaECU |
| `mfl_r1` | 2008–2011 | `0x4000` | `tail-end-8-aaaa` | 60 (`MS0`+`MS1`) | `38770-MFL-773` | `MFLA408` | `01005E0503` | Market 05 (CA/L) | HondaECU |
| `mfl_r1` | 2008–2011 | `0x4000` | `tail-end-8-aaaa` | 60 (`MS0`+`MS1`) | `38770-MFL-691` | `MFLF101` | `0100B00401` | Market 04 (US/A) | ApexECUVault |
| `mfl_r1` | 2008–2011 | `0x4000` | `tail-end-8-aaaa` | 60 (`MS0`+`MS1`) | `38770-MFL-741` | `MFLF101` | `0100B00301` | Market 03 (FR, 12,300 RPM) | HondaECU |
| `mfl_r1` | 2008–2011 | `0x4000` | `tail-end-8-aaaa` | 60 (`MS0`+`MS1`) | `38770-MFL-761` | `MFLF101` | `0100B00102` | Market 01 (EU/ED) | HondaECU |
| `mfl_r1` | 2008–2011 | `0x4000` | `tail-end-8-aaaa` | 60 (`MS0`+`MS1`) | `38770-MFL-861` | `MFLF101` | `0100B00501` | Market 05 (CA/L) | ApexECUVault |
| `mfl_r1` | 2008–2011 | `0x4000` | `tail-end-8-aaaa` | 60 (`MS0`+`MS1`) | `38770-MFL-871` | `MFLF101` | `0100B00801` | Market 08 | ApexECUVault |
| `mfl_r1` | 2008–2011 | `0x4000` | `tail-end-8-aaaa` | 60 (`MS0`+`MS1`) | `38770-MFL-A21` | `MFLG101` | `0100B70401` | US (Market 04) | HondaECU |
| `mfl_r1` | 2008–2011 | `0x4000` | `tail-end-8-aaaa` | 60 (`MS0`+`MS1`) | `38770-MFL-D21` | `MFLG101` | `0100B70101` | EU/ED (Market 01) | HondaECU |
| `mfl_r1` | 2008–2011 | `0x4000` | `tail-end-8-aaaa` | 60 (`MS0`+`MS1`) | `38770-MFL-F21` | `MFLG101` | `0100B70301` | FR (Market 03, 12,300 RPM) | HondaECU |
| `mfl_r1` | 2008–2011 | `0x4000` | `tail-end-8-aaaa` | 60 (`MS0`+`MS1`) | `38770-MFL-L21` | `MFLG101` | `0100B70501` | CA (Market 05) | ApexECUVault |
| `mfl_r2` | 2008–2011 | `0x4000` | `tail-end-8-aaaa` | 60 (`MS0`+`MS1`) | `38770-MFL-702` | `MFLA40C` | `01005E0601` | JP (Market 06) | ApexECUVault |
| `mfl_r2` | 2008–2011 | `0x4000` | `tail-end-8-aaaa` | 60 (`MS0`+`MS1`) | `38770-MFL-J21` | `MFLG102` | `0100B70601` | JP (Market 06) | ApexECUVault |
| `mfl_r2` | 2008–2011 | `0x4000` | `tail-end-8-aaaa` | 60 (`MS0`+`MS1`) | `38770-MFL-J41` | `MFLF102` | `0100B00601` | JP (Market 06) | ApexECUVault |
| `mgp_r1` | 2012–2013 | `0x6000` | `tail-end-8-ff` | 41 (`MS0`+`MS1`/shared) | `38770-MGP-A01` | `MGPA107` | `0100F30401` | US (Market 04) | HondaECU |
| `mgp_r1` | 2012–2013 | `0x6000` | `tail-end-8-ff` | 41 (`MS0`+`MS1`/shared) | `38770-MGP-D01` | `MGPA107` | `0100F30101` | EU/ED (Market 01) | HondaECU |
| `mgp_r1` | 2012–2013 | `0x6000` | `tail-end-8-ff` | 41 (`MS0`+`MS1`/shared) | `38770-MGP-F01` | `MGPA107` | `0100F30301` | FR (Market 03, 12,300 RPM) | HondaECU |
| `mgp_r1` | 2012–2013 | `0x6000` | `tail-end-8-ff` | 41 (`MS0`+`MS1`/shared) | `38770-MGP-L01` | `MGPA107` | `0100F30501` | CA (Market 05) | ApexECUVault |
| `mgp_r2` | 2014–2016 | `0x6000` | `tail-end-8-ff` | 30 (single bank) | `38770-MGP-A92` | `MGPG102` | `0101830401` | US (Market 04) | HondaECU |
| `mgp_r2` | 2014–2016 | `0x6000` | `tail-end-8-ff` | 30 (single bank) | `38770-MGP-D62` | `MGPG102` | `0101830101` | EU/ED (Market 01) | HondaECU |
| `mgp_r2` | 2014–2016 | `0x6000` | `tail-end-8-ff` | 30 (single bank) | `38770-MGP-F63` | `MGPG102` | `0101830302` | FR (Market 03, 12,300 RPM) | HondaECU |

*(Note: `38770-MFL-702`, `J21`, and `J41` are not yet listed in
`HONDA_RESEARCH_LAYOUTS` in `guzzionboard/protocol/honda_cbr600rr.py`, which
holds the other 20 SC59 ECMIDs.)*

### Refused dump: `38770-MFL-631`

`ApexECUVault` `38770-MFL-631.bin` (`MFLA408 `, ECMID `01005E0801`, SHA-256
`97c57d08bd126fbe880e730e2d0a70768c1fc619aed857af46e0404612f9a20e`, checksum byte
`0x3E`) fails application verification (`sum & 0xFF == 0xF0`). Diffing against
`38770-MFL-622` shows a duplicated 8-byte K-Line read packet
(`b0b10002 4b01f000`) at `0x1C6C0` and `0x1C6C8` that shifts subsequent bytes
(98 diffs in code space). `honda-keihin-sc59` explicitly refuses ECMID
`01005E0801`.

---

## Checksum & boot contract (M32R disassembly)

All four revisions place reset vector word `0xFF000048` (`bra.l 0x120`) at
`0x00000`, `0xFF * 8` at `0x3FFF0`, the single-byte checksum at `0x3FFF8`, and
the checksum-bypass flag byte at `0x3FF44` (bit 7 `0x80` clear on every stock
dump: `0x71` export / `0x31` JP).

| Family | Bootloader (no bypass) | App startup check | Runtime scrubber | Tail `@0x3FFF9` |
| --- | --- | --- | --- | --- |
| `MFL` (`r1`/`r2`) | `[0x00000, 0x04000)` `@0x1198` -> fault `0xC300` to `0x807F96` | `[0x04000, 0x40000)` (`10 × 0x6000`) `@0x11DC` | `[0, 0x40000)` (`0x200` B/call) `@0x1258` -> `0xC400` | `FFFFFFAAAAAAAA` (`tail-end-8-aaaa`) |
| `MGP` (`r1`/`r2`) | `[0x00000, 0x06000)` `@0x11B8` -> fault `0xC300` to `0x807F96` | `[0x06000, 0x40000)` (`4 × 0xE800`) `@0x11FC` | `[0, 0x40000)` (`0x200` B/call) `@0x1278` -> `0xC400` | `FFFFFFFFFFFFFF` (`tail-end-8-ff`) |

* All 16 valid `MFL` dumps share a byte-identical 16 KiB bootloader
  (SHA-256 `0719ce04c40e01189b712a83bd3d49a6b08d76fbd2edc601ece1222ab44ddc05`).
* `MGP` uses a **24 KiB** bootloader (not 16 KiB) carrying a 5-byte family
  prefix at `0x5FF0` (`0100F30000` for `mgp_r1`, `0101830000` for `mgp_r2`).
* The bootloader sum is verified independently before editing; if non-zero,
  verification and repair are refused. If bit 7 of `0x3FF44` is set, the image
  is refused. Single-byte repair at `0x3FFF8` delegates to
  `ecu_image_checksums.repair_honda_keihin`.

---

## Map-set switching (`MS0` / `MS1`)

* On `mfl_r1`, `mfl_r2` (`r12+0xC38A`, `@0x05EC0`), and `mgp_r1` (`r12+0xC2E7`,
  `@0x07E78`), the ECU samples **GPIO `0x800700` bit 4 active-low** with a
  3-sample debounce shift register (ungrounded/high = `0` -> `MS0`;
  grounded/low = `1` -> `MS1`).
* **All 16 verified stock `MFL` dumps** store byte-identical `MS0` and `MS1`
  tables across the 66-entry pointer table at `0x3CAD8` (`MS1 = MS0 + 0x856C`)
  and limiter pointer tables. Both `ms0` and `ms1` are exposed so edits can
  keep them matched or populate a dedicated switchable map.
* **All 4 verified stock `mgp_r1` dumps** share a byte-identical `MS1` slot
  (800–18,000 RPM axis, stock `16,000 / 16,032` RPM main rev limit, `+2,000` RPM
  ignition-cut offset) across the 30-entry pointer table at `0x3EAD4`. Ignition
  is **shared** (no `MS1` ignition maps).
* **`mgp_r2`** (`2014–2016`) removes `MS1` entirely and addresses every table
  directly via M32R `ld24`, upgrading the 25-point MAP axis from `u8` to
  `u16be`.

---

## Ignition gear-bank selection

All four revisions arrange the 12 primary ignition tables as **4 cylinders × 3
gear banks** in `(bank_hi, bank_mid, bank_lo)` order (read-only thresholds):

```text
if override_cond or gear >= thr_hi:  use bank_hi   # slot 0 of cylinder
elif gear < thr_lo:                  use bank_lo   # slot 2 of cylinder
else:                                use bank_mid  # slot 1 of cylinder
```

* `mfl_r1` (`@0x33171`, mirrored `@0x3B6DD`): `[4, 3, 63]` (`hi` = G4–G6,
  `mid` = G3, `lo` = G1–G2).
* `mfl_r2` (`@0x33171`, mirrored `@0x3B6DD`): `[4, 2, 255]` (`hi` = G4–G6,
  `mid` = G2–G3, `lo` = G1).
* `mgp_r1` (`@0x38211`): `[5, 3, 63]` (`hi` = G5–G6, `mid` = G3–G4,
  `lo` = G1–G2).
* `mgp_r2` (`@0x3822C`, plus `u16be` TPS override `@0x37E38 = 252`):
  `[3, 2]` on `A92`, `[4, 3]` on `D62`/`F63`.

`MFL` ignition tables are `u8` (`0..255`). `MGP` ignition tables are `u16be`
clamped to `0..1024` (`0x0400` at `0x11F2C`).

---

## Discrepancies in unchanged `CBR1000RR_2012_US.xdf`

Clean-room M32R disassembly of `38770-MGP-A01` identified five structural
defects in the unchanged bundled community XDF (all corrected in the clean-room
`honda-keihin-sc59 export-xdf` output):

1. **Ignition maps mislabeled:** The 12 `u16be` tables at `0x31D3E..0x36EE2`
   are labeled `MS0/MS1 Gear1..6`; they are actually **4 cylinders × 3 gear
   banks** `(bank_hi, bank_mid, bank_lo)` with no `MS1` copy.
2. **MAP fuel X-axis swapped:** `0x2E1DE..0x2F822` (and `MS1`
   `0x3A6A2..0x3BCE6`) point `x` at `0x2E160` (`u16be` TPS) instead of
   `0x37E42` (`u8` MAP; `0x3E202` for `MS1`).
3. **Injector staging X-axis swapped:** `0x37E5B` / `0x3E21B` point `x` at the
   `u8` MAP axis instead of the `u16be` TPS axis (`0x2E160` / `0x3A624`).
4. **HESD steering damper transposed:** `0x2E032` is defined as `10 × 15`,
   whereas `@0x0C430` passes `r5 = 10` columns with the 15-point speed axis
   (`0x2E000`, `1/16 km/h`) as rows and 10-point axis (`0x2E01E`) as columns
   (`15 × 10`). *(HESD is excluded from editing below.)*
5. **Omitted limiter companions:** Only `0x29130` (`MS0` main rev pair) and
   `0x29154..0x29158` (3 RPM guards) are defined; `MS1` rev pair (`0x29EB8`),
   `MS0`/`MS1` ignition-cut RPM offsets (`0x29874` / `0x2A0CE`), and the full
   3-scalar speed-limiter state machine (`0x27780/82/84`) plus neutral rev pair
   (`0x27786/88`) are omitted.

---

## Bounded edit rules

* `scale` (`pct` in `±15%`): `fuel_map`, `fuel_tps`, `injector_balance`.
* `offset` (`delta_raw`): `±12` on `MFL` `u8` ignition (`0..255`), `±48` on
  `MGP` `u16be` ignition (`0..1024`).
* `cell` (`row`, `col`, `raw`): `±15%` (min `±20`) on fuel/staging; `±12` (`u8`)
  or `±48` (`u16be`) on ignition.
* `rev_limit` (`resume_rpm`, `cut_rpm`):
  * Main (`ms0` / `mfl` `ms1`): `6000..15500` RPM, `cut - resume >= 50`, step
    `±1500` RPM.
  * `mgp_r1` `rev_limit_main_ms1`: `6000..17000` RPM, `cut - resume >= 16`
    (stock `16000/16032`), step `±3000` RPM.
  * Neutral (`rev_limit_neutral*`): `5000..15500` RPM (`cut >= resume`, step
    `±1500` RPM), or `(65535, 65535)` disabled sentinel (used by stock FR
    dumps).
* `speed_limit` (`release_raw`, `enter_raw`, `high_raw`, units `km/h × 16`):
  `1600..6400` (`100.0..400.0 km/h`), `release <= enter <= high`, step
  `±2048` (`±128.0 km/h`), or `(65535, 65535, 65535)` disabled sentinel (stock
  FR dumps).
* `scalar` (`raw`): `rev_limit_ign_offset*` (`100..4000`, step `±1000` RPM);
  `rev_limit_guard{1..3}*` (`6000..15500`, step `±1500` RPM).

### Explicit exclusions

Bootloader, `0x5FF0` boot prefix, `MIKRTH`/ECMID, `0x3FF44` bypass flag,
`0x3FFDC..0x3FFFF` tail/SW-ID/checksum, ignition bank-selector thresholds (and
`MGP-rev2` `0x37E38` TPS override), HESD steering-damper maps, the
`0x33174`/`0x37E06` 5-column correction tables, the auxiliary RPM pair
(`0x284EA` / `0x288BA` / `0x28666` / `0x257CE`) whose downstream per-cylinder
flag is unverified, `MGP-rev2` blank placeholder tables (`0x38230`/`0x38730`),
ECT idle-RPM pair curves, and any emissions (PAIR/O2), exhaust-valve, or
immobilizer flags.

---

## CLI and HTTP usage

```bash
python -m guzzionboard honda-keihin-sc59 verify /abs/path/38770-MGP-A01.bin
python -m guzzionboard honda-keihin-sc59 inspect /abs/path/38770-MGP-A01.bin --text
python -m guzzionboard honda-keihin-sc59 export-xdf /abs/path/38770-MGP-A01.bin --out /tmp/a01.xdf
python -m guzzionboard honda-keihin-sc59 build /abs/path/38770-MGP-A01.bin \
  --edits '[{"kind":"scale","map":"fuel_tps_cyl1_ms0","pct":2.0}]' \
  --out /tmp/a01_out.bin --manifest /tmp/a01_out.json
```

Local HTTP endpoint `POST /api/tools/honda-keihin-sc59` accepts `action` in
`inspect`, `verify`, `preview`, `build`, or `export-xdf`. `build` requires
`confirm: "BUILD RESEARCH HONDA KEIHIN SC59 BIN"`, `expected_source_sha256`,
and `expected_output_sha256`, writing an exclusive `0600` `.bin` and `.json`
manifest under `data_root()/research/honda-keihin-sc59/`.
