# Honda Keihin CBR600RR PC37 / PC40 (256 KiB M32R, offline only)

`honda-keihin-cbr600rr` is a clean-room offline verifier, inspector, bounded
calibration editor, and TunerPro 1.60 XDF exporter for **9 verified stock**
Honda CBR600RR 256 KiB (`0x40000`) big-endian Renesas M32R firmware images
spanning five firmware layouts (`38770-MEE-*` PC37 2003–2006,
`38770-MFJ-*` / `38770-MJC-*` PC40 2007–2017, and `38770-N1A-D11` PC40 HRC
2013–2017).

* **Offline only:** `flash_ready = false`, `hardware_tested = false`. Never
  opens any K-Line, CAN, or serial transport. Coexists with the unchanged
  read-only live K-Line profile `honda_cbr600rr_2005`.
* **No binaries bundled:** verified externally against 4 PC40 dumps from
  `AlexKovalevich/HondaECU@db0a6cb8` (GPL-3.0) and all 8 dumps from
  `kaivyy/ApexECUVault@9fb8f2f5` (MIT; note that repo stores them under
  `CBR1000RR_FIREBLADE/`). All 4 overlapping PC40 dumps are byte-identical and
  match `guzzionboard/catalog/honda_keihin_corpus.json`.
* **No XDF defects inherited:** GuzziOnBoard ships zero bundled CBR600RR XDFs;
  every address, axis width, pointer table, clamp, and threshold below was
  verified directly against M32R machine code.

## Verified calibrations (9 IDs across 5 layouts)

Images are keyed strictly by `(sw_id, ecm_id)`.

| Part | Layout | SW-ID (offset) | ECMID (offset) | Years | Market | Entries | Checksum (`honda_keihin`) | Boot sum (read-only) | Stock SHA-256 (prefix) |
|---|---|---|---|---|---|---:|---|---|---|
| `38770-MEE-612` | `mee_0304` | `MEEA60C ` (`0x3FFC2`) | `0100020202` (`0x21E2D`) | 2003–2004 | `02` (E/UK) | 64 | `tail-end-32-ff` `@0x3FFE0` | unified, `[0,0x4000)=0x5E` | `eaec2bdfe59a` |
| `38770-MEE-622` | `mee_0304` | `MEEA60C ` (`0x3FFC2`) | `0100020302` (`0x21E2D`) | 2003–2004 | `03` (FR) | 64 | `tail-end-32-ff` `@0x3FFE0` | unified, `[0,0x4000)=0x5E` | `bfa12157c7cc` |
| `38770-MEE-F02` | `mee_0506` | `MEEG10B ` (`0x3FFDE`) | `01001B0301` (`0x23DC1`) | 2005–2006 | `03` (FR) | 68 | `tail-end-4-ff` `@0x3FFFC` | unified, `[0,0x4000)=0xD4` | `3f3fc3e93639` |
| `38770-MFJ-A02` | `mfj` | `MFJA40A ` (`0x3FFDE`) | `0100330401` (`0x280B5`) | 2007–2012 | `04` (US/A) | 62 | `tail-end-8-aaaa` `@0x3FFF8` | indep `[0,0x4000)=0x00` | `fed5b032b970` |
| `38770-MFJ-D04` | `mfj` | `MFJA40A ` (`0x3FFDE`) | `0100330103` (`0x280B5`) | 2007–2012 | `01` (EU/ED) | 62 | `tail-end-8-aaaa` `@0x3FFF8` | indep `[0,0x4000)=0x00` | `a3e31da29608` |
| `38770-MFJ-F03` | `mfj` | `MFJA40A ` (`0x3FFDE`) | `0100330302` (`0x280B5`) | 2007–2012 | `03` (FR) | 62 | `tail-end-8-aaaa` `@0x3FFF8` | indep `[0,0x4000)=0x00` | `1754cb5f2663` |
| `38770-MJC-A01` | `mjc` | `MJCA101 ` (`0x3FFDE`) | `0101420401` (`0x290D6`) | 2013–2017 | `04` (US/A) | 43 | `tail-end-8-ff` `@0x3FFF8` | indep `[0,0x6000)=0x00` | `869042be4cf3` |
| `38770-MJC-D01` | `mjc` | `MJCA101 ` (`0x3FFDE`) | `0101420101` (`0x290D6`) | 2013–2017 | `01` (EU/ED) | 43 | `tail-end-8-ff` `@0x3FFF8` | indep `[0,0x6000)=0x00` | `614e8be9b6b8` |
| `38770-N1A-D11` | `n1a` | `MJCA304 ` (`0x3FFDE`) | `0101420171` (`0x2AE76`) | 2013–2017 | `01` (HRC) | 37 | `tail-end-8-ff` `@0x3FFF8` | indep `[0,0x6000)=0x00` | `9bd16b6ec215` |

Unlisted part numbers (including table-only `38770-MFJ-D42`, `38770-MEE-A02`,
etc.) are refused until an uncorrupted readout is verified.

## Firmware layout & checksum findings

All four layouts are verified against exact M32R `ld24` xrefs, key code words,
ROM pointer tables, `MIKRTH` + ECMID + suffix (`00 20*6`), pre-SW bytes,
post-SW `0xFF` padding, ignition bank thresholds, strictly increasing axes, and
checksum-bypass bit 7 == 0 before delegating single-byte repair to
`guzzionboard.ecu_image_checksums.repair_honda_keihin`.

* **`mee_0304` (`MEE-612/622`, `MEEA60C `):**
  * Reset word `0xFF000044`; unified `8 x 0x8000` byte sum over `[0, 0x40000)`
    at `0x01580` (fault `0xC300` -> `0x805ECE`; runtime scrubber `0xC400`).
    Checksum-bypass bit 7 sits at **`0x21004`** (not `0x3FF44`, stock `0x71`).
    Stock `[0, 0x4000)` sum is `0x5E` (SHA-256 `f7cce86b...`) and is enforced
    read-only. Code bytes `[0, 0x21000)` are identical between `612` and `622`.
  * `35x25` axes (`RPM` `900..15500`, `TPS` `0..1023`, `MAP` `0..255`). Single
    TPS fuel bank; `u16be` injector staging clamped `0..256` (`@0x0EFA0`); 2
    ignition gear banks (`bank_hi` `G3–G6`, `bank_lo` `G1–G2`, threshold `3`
    `@0x2CC26`/`0x392A2`); 4 per-cylinder 1D RPM fallbacks.
  * Direct ignition-cut RPM hysteresis pair `(15900, 16000)` at
    `0x225A2`/`0x23F7A` (`@0x10370`/`0x10384` -> `r12+0xC689`), rather than an
    additive offset. Top-speed control splits into an **arm/resume** table
    `0x21F98` (`slot 6/7` = `14800` RPM `@0x21FA4`/`0x21FA6`) and a **cut**
    table `0x21F78` (`slot 6/7` = `18000` on `MEE-612 MS0`, `15100` on
    `MEE-612 MS1` and `MEE-622`), gated by `speed_limit_enable` `4400`
    (`275.0 km/h`).
  * `MEE-612 MS1` and `MEE-622 MS1` are byte-identical.
* **`mee_0506` (`MEE-F02`, `MEEG10B `):**
  * Reset word `0xFF000044`; shares a **byte-identical 16 KiB bootloader**
    (`SHA-256 76dd42ac...`, sum `0xD4`) with 2004–2005 CBR1000RR SC57
    (`mel_0405`). Unified `8 x 0x8000` sum at `0x01654`, bypass bit 7 at
    `0x3FF44` (stock `0x71`), checksum byte at `0x3FFFC` (`tail-end-4-ff`,
    stock `0xFF`).
  * `35x25` axes (`RPM` `900..15000`, `TPS` `0..1023`, `MAP` `0..255`). **Two**
    switched TPS fuel banks per map set (`bank1` when `r12+0xC3C3 != 0`, linked
    with GPIO `0x800703` bit 4 at `0x1AD64`; `bank0` when `0`). `u16be` staging
    clamped `0..256` (`@0x10BA4`, stock max `167` `MS0` / `179` `MS1`). 2
    ignition gear banks (`bank_hi` `G4–G6`, `bank_lo` `G1–G3`, threshold `4`
    `@0x375AE`/`0x3FD2A`); 4 per-cylinder 1D RPM fallbacks; additive
    `rev_limit_ign_offset = 500` RPM (`@0x24866`/`0x259F6`); direct slot-6/7
    top-speed RPM cuts (`15100` RPM `@0x240D6`/`0x240D8`, gate `4400`).
  * `MS1` is a distinct secondary map set (6,123 diffs vs `MS0`).
* **`mfj` (`MFJ-A02/D04/F03`, `MFJA40A `):**
  * Reset word `0xFF000044`; independent `[0, 0x4000)` bootloader sum `== 0` at
    `0x01198` (unconditional halt `0xC300` -> `0x807F96`, no bypass; SHA-256
    `c3882892...`) and `10 x 0x6000` app sum over `[0x4000, 0x40000)` at
    `0x011DC` (bypass bit 7 at `0x3FF44`, stock `0x71`). Code `[0, 0x267FA)` is
    identical across all three IDs.
  * `38x25` axes (`RPM` `1000..15300`, `TPS` `0..799`, `MAP` `0..255`). Single
    TPS fuel bank; `u8` injector staging (`0..255`); 3 ignition gear/TPS banks
    per cylinder with thresholds `(5, 3, 110)` at `0x36C51..0x36C53` (`bank_hi`:
    `gear >= 5` or `u8 TPS > 110`; `bank_mid`: `G3–G4`; `bank_lo`: `G1–G2`);
    shared 1D RPM fallback; `rev_limit_ign_offset = 500` RPM; main rev pair
    `(15300, 15500)`; `speed_limit_enable = 4304` (`269.0 km/h`, `A02`) or
    `4400` (`275.0 km/h`, `D04`/`F03`); direct slot-6/7 cuts `15100` RPM.
  * `MFJ-A02` and `MFJ-D04` have byte-identical `MS0` and `MS1`; `MFJ-F03 MS1`
    is a byte-identical cross-copy of `MFJ-D04 MS0` (3,099 diffs vs `MS0`).
* **`mjc` (`MJC-A01/D01`, `MJCA101 `):**
  * Reset word `0xFF000048`; `pre_sw = 0000` at `0x3FFDC`; independent
    `[0, 0x6000)` bootloader sum `== 0` at `0x011B8` (unconditional halt
    `0xC300`, no bypass; SHA-256 `4cd82da0...`) and `4 x 0xE800` app sum over
    `[0x6000, 0x40000)` at `0x011FC` (bypass bit 7 at `0x3FF44`, stock `0x31`).
    Code `[0, 0x278A8)` is identical across both IDs.
  * **`MS1` is unselected in stock firmware:** the GPIO `0x800700` bit 4 check
    at `0x07E4C` (and `0x07F64`) writes `0` to `r12+0xC33F` on **both**
    branches (`0x07E58: ldi r0, #0`). Stock `MS1` holds an un-localized factory
    slot (`RPM` `800..18000`, `TPS` `0..819`, `rev_limit_main_ms1 = 16000/16032`,
    `rev_limit_ign_offset_ms1 = 2000`), byte-identical between `A01` and `D01`.
  * Shared `38x25` `u16be` ignition maps at `0x31D3E` (plus `ign_neutral`
    `0x3764E` and 1D `ign_fallback` `0x37DBA`), clamped `0..1024` (`@0x1213C`),
    with thresholds `(5, 3, 110)` at `0x38211..0x38213`.
  * Shared subroutine `@0x25D54` (called from `0x1488C`) runs the auxiliary rev
    hysteresis pair `rev_limit_aux_cut` (`(15300, 15500)` `@0x28806`),
    `speed_limit_enable` (`4304` `A01` / `4400` `D01` `@0x28814`), and slot-6/7
    top-speed cuts (`15100` `@0x28822`/`0x28824` -> `r12+0xC76B` `@0x0F5F8`).
* **`n1a` (`38770-N1A-D11`, `MJCA304 `, PC40 HRC race ECU):**
  * Same `0xFF000048` reset word, independent `[0, 0x6000)` bootloader sum `== 0`
    (pad `@0x5FF8 = 0x1D`), `tail-end-8-ff` `@0x3FFF8 = 0x88`, and bypass bit 7
    `@0x3FF44` (stock `0x21`). `MIKRTH` sits at `0x2AE4A`, ECMID `0101420171` at
    `0x2AE76` (blob `f2a5543a` in `ApexECUVault@9fb8f2f5`).
  * 37 entries (33 XDF tables + 4 constants): `MS0`+`MS1` `38x25` fuel and `u8`
    staging, shared `u16be` ignition maps clamped `0..1024` with thresholds
    `(4, 2, 255)` at `0x37AA5..0x37AA7`, shared 1D `ign_fallback @0x3764E`,
    `rev_limit_main_ms0 = 15900/16000` (`+100` ign offset),
    `rev_limit_main_ms1 = 16000/16032` (`+2000` ign offset), and two shared
    guards `15850` (`0x2AF44`/`0x2AF46`). No `ign_neutral` or top-speed limiter.

On `mee_0304`, `mee_0506`, and `mfj`, GPIO `0x800700` bit 4 low selects `MS1`
(`@0x05BA4`, `@0x05D2C`, `@0x05E54`).

## Bounded edit limits & exclusions

* Fuel / injector balance: `scale` `±15%`, `cell` `±max(15%, 20 raw)`; `u16be`
  staging clamped `0..256` (`mee_0304`/`mee_0506`), `u8` staging `0..255`
  (`mfj`/`mjc`).
* Ignition / 1D fallback: `u8` `0..255` (`offset`/`cell` `±12`); `u16be`
  (`mjc`) `0..1024` (`offset`/`cell` `±48`).
* Rev limit pairs (`rev_limit`): `6000..17500` RPM (`±1500` step, min hyst
  `50` RPM) for `MS0`/shared; `6000..18500` RPM (`±3000` step, min hyst `16`
  RPM) for `MS1` (accommodating stock `MJC MS1` `16000/16032`).
* `rev_limit_ign_offset`: `100..4000` RPM (`±1000` step; `±2000` on `MS1`).
* `rev_limit_guard1..3`: `6000..17500` RPM (`±1500` step).
* `top_speed_rpm_*`: `6000..19000` RPM (`±3000` step, accommodating `MEE-612`
  stock `18000` RPM) or `0xFFFF` (disabled).
* `speed_limit_enable`: `1600..6400` (`100..400 km/h`, `±2048` step) or
  `0xFFFF` (disabled).
* **Excluded (never exposed or modified):** bootloaders, pointer tables,
  tail/SW-ID/checksum, `MIKRTH`/ECMID, bypass flag (`0x21004`/`0x3FF44`),
  ignition bank thresholds, `mee_0304` `p12..p14`/`p29`, `mee_0506` unused
  `0xFF` pairs `p28..p31` and `p16..p18`/`p37..p39`, `mfj`/`mjc` HESD damper
  maps `p00..p02` and `mfj` `p32`, `0xBEBE` fuel-cut skip bitmasks, and
  emissions/exhaust-valve/immobilizer (`0x3FF41`) flags.

## CLI & HTTP API

```bash
python -m guzzionboard honda-keihin-cbr600rr verify /abs/path/38770-MFJ-A02.bin
python -m guzzionboard honda-keihin-cbr600rr inspect /abs/path/38770-MFJ-A02.bin --text
python -m guzzionboard honda-keihin-cbr600rr build /abs/path/38770-MFJ-A02.bin \
  --edits '[{"kind":"rev_limit","map":"rev_limit_main_ms0","resume_rpm":15500,"cut_rpm":15700}]' \
  --out /abs/path/out.bin --manifest /abs/path/out.json
python -m guzzionboard honda-keihin-cbr600rr export-xdf /abs/path/38770-MFJ-A02.bin \
  --out /abs/path/mfj_a02.xdf
```

`POST /api/tools/honda-keihin-cbr600rr` accepts `action` in `inspect`,
`verify`, `preview`, `build`, or `export-xdf` (local-only; `501` in hosted
demo). `build` requires `confirm = "BUILD RESEARCH HONDA KEIHIN CBR600RR BIN"`,
`expected_source_sha256`, and `expected_output_sha256`, writing an exclusive
`0600` `.bin` and `.json` manifest under `data_root()/research/honda-keihin-cbr600rr/`.
