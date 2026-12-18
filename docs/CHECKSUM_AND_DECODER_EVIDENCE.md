# Checksums and decoders: what the evidence actually says

Research pass, 2026-11-03. This document exists to answer one question honestly:
**for each checksum we might implement and each decoder we might add, what is
written down, where, and how strong is it?**

It is not a feature list. Every entry below states the source, the commit that
was read, the licence, whether the algorithm is *confirmed* against a known-good
file or a second tool, and what would be left unverified. Where nothing public
exists, that is recorded as a gap rather than filled with a guess.

The rule that governs all of it, unchanged from the rest of the program: **a
checksum that matches is evidence that a file is internally consistent, not
evidence that the file is safe to flash.** A decoder that produces a plausible
number has told you the arithmetic, not the truth about the motorcycle.

## How this was gathered

| Source read | Pin | Licence |
| --- | --- | --- |
| `NetworkDir/moto-ecu-checksum` | `43ccc5f3663e` (2026-10-24) | README declares MIT, **no LICENSE file** — facts reimplemented, code not copied |
| `gobftald/CCM450-diag` | `43104d2cfca9` (2026-08-06) | **no licence file** (GitHub reports none); KMSK16 job tables and KWP framing, used as facts, reimplemented — see [KMSK16 on K-Line](KMSK16_KLINE.md) |
| `fpoussin/MotoLink` | `7879a8567dd4` | GPL-3.0 |
| This repository | `HEAD` | AGPL-3.0-only |

Nothing here is copied code. Where a source is GPL-3.0 and this project is
AGPL-3.0-only, the *facts* (an offset, a polynomial, a sum) are reused and the
implementation is written here; that is the same treatment the project already
applies to `KDS2Bluetooth` and `daytona-kline`.

## 1. What is already implemented in this repository

Worth stating first, because three different things are all called "checksum"
and confusing them is the usual bug.

| Kind | Where | What it is |
| --- | --- | --- |
| **Frame checksum** | `guzzionboard/protocol/kwp2000.py` `checksum()` | 8-bit sum of the frame, `sum(data) & 0xFF`. KWP2000 / ISO 14230. |
| **Frame CRC** | `guzzionboard/protocol/harley_j1850.py` `_crc()` | J1850 VPW CRC-8, poly `0x1D`, init `0xFF`, final XOR `0xFF`. |
| **Upload encoding** | `guzzionboard/firmware.py` | IAW 5AM transfer blob: 8-byte magic `C2 07 16 33 6F EB B0 1D`, then per-byte add/rotate/invert with an 8-byte period, transcribed from `5am_util` `encrypt_blob()` and known-answer tested. |
| **Whole-image coherence test** | `guzzionboard/protocol/honda_cbr600rr.py` | Honda research read: the image's 8-bit sum is zero, which is a *candidate* test observed in source examples, not a guaranteed checksum. |
| **Research checksum offsets** | `honda_cbr600rr.py` `HONDA_RESEARCH_CHECKSUM_OFFSETS` | Offsets only where a pinned fork's table lists a non-zero location (`0x3FFF8`, `0x7FFF8`, `0xFFFF8`). Absent locations are **not** guessed. |
| **Generic sums** | `guzzionboard/firmware.py` | `sum16`, `sum32`, `word_sum16` (big/little) for recording an image's identity. |
| **7SM admission description** | `ecu_image_checksums.iaw7sm_admission()` | The writer's own two file decisions: the twenty-entry jump-table gate (`LE16 at 4*i == 0x1FA`, `i = 1..20`) and the eleven-character hardware label from the `IAW7SMHW` marker, with the `Boot7SM` banner as a stated fallback. A description of the file, never a claim that an ECU accepts it. |
| **Calibration checksum providers** | `guzzionboard/checksums.py` | Explicitly selected providers are fingerprinted into the tuning plan; local plugins are process-isolated. Nine hash-scoped Honda Keihin built-in providers (A01, MGZ-A03, MEL, MJW, KYK-D12, K26-911/B13/C31, K0F-A01) are also available for exact source-image/XDF combinations; readiness reports the one that claims a definition's declared checksum name. See [checksum plugins](CHECKSUM_PLUGINS.md). |

So the gap the [tool expansion](TOOL_EXPANSION_RESEARCH.md) describes is real:
the program can verify a few *specific* things, but it cannot answer "what
checksum does this unknown image use, and where".

## 2. Checksum evidence, family by family

All of the parameters below are from `NetworkDir/moto-ecu-checksum`, whose README
also states the confirmation method for each one. "Confirmed" there means one of
two things, and the README is explicit about which: the factory image verifies
`OK`, or a repaired modified image is **byte-identical (MD5) to a commercial
flash tool's output** for the same file.

### 2.1 Bosch MSE6.0 — CFMoto and others (1.5 MB / `0x180000`)

**Confirmed:** CFMoto NK250 2024 (`F01R00DG1Z_X10A04B228`) — the development
reference; CFMoto 450SR 2023 (`F01R00DKAI_X10G04A120`) — repaired output MD5-
identical to a commercial tool's, flashed and running. Same layout checked on
`X10G04A121`.

The checksum is a **16-byte big-endian record stored inside the region it
protects**:

```
[start:u32][end:u32][checksum:u32][~checksum:u32]
checksum = sum of 16-bit big-endian words over [start, end] inclusive, truncated to 32 bits
```

No seed, no CRC, no polynomial. On the reference ECU there are three records
(`0x140030` covering `0x140000`–`0x157FFB`, `0x140144` covering the first half,
`0x140154` the second).

Two details make this implementable without hardcoded offsets, and both are
worth stealing:

1. **The records are structurally discoverable.** Because a checksum sits next
   to its own one's complement, `cs_hi + ~cs_hi = 0xFFFF` and the same for the
   low half, so each record always contributes exactly `0x1FFFE` to its own
   region sum. The sum is invariant under checksum writes — repair is a single
   pass with no fixed-point iteration — and `find_records()` can locate records
   by scanning the header for quadruples where `cs ^ ~cs == 0xFFFFFFFF`.
2. **Factory images are not always "valid".** Both 450SR factory reads fail the
   two records whose regions include `0x140000`–`0x14FFFF`, and the bike runs on
   them. That is the single most important fact in this whole document for
   anyone building a verifier: *"the factory file fails"* does not mean your
   implementation is wrong, and *"my file passes"* does not mean the ECU will
   accept it.

### 2.2 Bosch MSE8.0 / E186 (256 KiB calibration block)

**Confirmed:** RKS RZ125S 2024 (`F01RB0D2G0_XD105A1A25`) — repaired output
MD5-identical to a commercial tool's.

```
block: 0x40000 bytes, located by footer signature 12 34 56 78 12 34 10 08 at block + 0x3FFE0
checksum = CRC-32 (zlib) of block[0 .. 0x3FFF8) XOR 0xA18AFC77, stored big-endian at block + 0x3FFF8
```

### 2.3 Bosch MG1 / MG1CA094 (Bajaj, KTM, TVS)

**Confirmed on 11 images:** Bajaj Pulsar NS200 2018-22 (`BAK08IN1606005`,
factory + 4 modified), Bajaj NS125 and RS200 (3 calibrations, two layouts), KTM
Duke 390 2017 (3 images including one patched by a flash tool). All blocks
verify; three repaired images are MD5-identical to a commercial tool.

```
block starts with DEADBEEF on a 256 KiB boundary (code at 0x40000 and 0xC0000, calibration at 0x80000)
block ends with a 0x15C-byte 12345678 fill followed by a big-endian CRC
CRC = reflected CRC-32, poly 0xEDB88320, init 0xACC08E37, xorout 0xFFFFFFFF
    == zlib.crc32(block, 0x533F71C8) over [block start .. end of fill]
calibration block length varies: CRC at 0x87F18, 0x87238, 0x88938, 0x8AF38 or 0xBFFF8
```

Two repair modes exist because flash tools use both: rewrite the CRC (`update`,
default), or keep the original CRC and adjust the 4-byte word immediately before
the block's first `FA*8` signature marker (`keep`, e.g. `block + 0x79FC` on the
`0x7F18`-byte NS200 calibration block) using GF(2) CRC-32 compensation. The
second mode is only possible when that word is free — it holds data on the Duke
390. `verify_bosch_mg1` reports `keep_slot` and `keep_eligible` (requiring
`FA*8` at `>= block + 8` so the `DEADBEEF` header cannot be overlapped, and a
zeroed 4-byte slot or block length `0x7F18`); `repair_bosch_mg1(..., mode='keep')`,
`inspect_and_propose(..., algorithm='bosch_mg1', repair_mode='keep')`,
`POST /api/tools/ecu-checksum` (`repair_mode: "keep"`, `family: "bosch_mg1"`),
and `python -m guzzionboard ecu-checksum {inspect,verify,repair}`
(`--family bosch_mg1 --repair-mode keep`)
implement this clean-room as an explicit opt-in and refuse ineligible mismatched
blocks (synthetic-verified only here; no MG1 binary is bundled;
`hardware_tested=false`).

**Critical limit:** MG1 calibrations also carry a signature block that this
algorithm does not touch. "The ECU only accepts a modified file if your flash
tool has patched it." Fixing CRCs is not fixing the signature.

### 2.4 Yamaha MT series

**Confirmed:** MT-25 2019 (`BS81_128C8000`), MT-07 2014-16 (`MT07A04E`),
MT-07 2020 (`B342_120C4580`), MT-07 2021 (`BAT1_12464001`), MT-09 SP 2019
(`MT09045A`).

```
sum of all big-endian 16-bit words of the image, checksum included, == 0x5AA5 (1 MiB images)
                                                                     == 0xE81F (896 KiB MT-07 2020 only)
checksum word at end - 8, right after an 8-character software ID
```

The 896 KiB target is confirmed on one image. Anything else would be a guess.

**What this project implemented, and what it did not.** `verify_yamaha_mt` and
`repair_yamaha_mt` in `guzzionboard/ecu_image_checksums.py` port the arithmetic:
the stored word is `target - sum(every other word)`, not `target`, so a valid
image almost never shows `0x5AA5` at the slot and the verifier reports `computed`
alongside `stored` for exactly that reason. Both sizes are gated on the ID,
the trailing `'Y'` and the `64 02` trailer; any other size is refused rather than
checksummed. `tests/test_yamaha_mt_checksum.py` covers both sizes, the
stored-versus-target distinction, edit → break → repair, and the refusal.

The evidence is upstream's, not ours: the repository ships **no images**, and
`guzzionboard/catalog/in_image_checksum.json` records `images_checked: 0` for
this family for that reason. A match here says the arithmetic is right; it does
not say the file belongs in that motorcycle.

### 2.5 Honda (Keihin) — X-ADV 750, ADV350

**Confirmed:** X-ADV 750 2019 (`MKHF204`), ADV350 2024 (`KN62804B`, two factory
images).

```
one byte at end - 8 (surrounded by 0xFF) makes a byte sum 0 modulo 256:
  X-ADV 750  512 KiB: whole image
  ADV350     768 KiB: 0x10000 to end (KN6xxxxx ID at end - 0x80)
```

This is the same shape as the candidate test already in `honda_cbr600rr.py`,
which is a useful cross-check: two independent sources describe the same family
as a zero-sum modulo 256.


### 2.5b Honda Keihin — the modulo-256 byte as a family rule

**Confirmed arithmetic, layout-resolved slot:** 50 of 52 entries in the pinned
corpus (`guzzionboard/catalog/honda_keihin_corpus.json`) — and **85 of 90**
public GPL-3.0 binaries across `aeaphichart/HondaECU-1`
(`b59ae98baf092def23d7c34d5ef5f43bd6aba952`, 85 files) plus `AlexKovalevich/HondaECU`
(`db0a6cb8e516aac2406a231380c93e258c722b7c`, 3 stock + 2 modified VFR1200F
`38770-MGE-773` files) — satisfy `sum(image[start:end]) mod 256 == 0`. None of
these images are redistributed here.

```
one byte makes the byte sum 0 modulo 256:
  scope: whole image, except ADV350 768 KiB (0x10000..end; requires KN6 at end-0x80)
  slot:  resolved from structural layout (_honda_checksum_layout), NOT always end-8
```

An earlier revision of this module assumed every Honda Keihin image stored the
checksum byte at `end - 8`. Because a whole-image zero sum holds at *every*
index in an unmodified stock file, checking `sum == 0` hid wrong offsets: only
**38 of 52** corpus files (and **59 of 90** across the wider GPL-3.0 set) keep
the checksum byte at `end - 8`. Cross-checked against `roccofz1/HondaECU`
(`dbb8d37bfb5dfd6d5d2b001ec44d8774063b9109`, GPL-3.0) `README.md`,
`aeaphichart/HondaECU-1`, and `AlexKovalevich/HondaECU` (including the two
stock-vs-modified `38770-MGE-773` diffs, where `0x7FFF8` changes `0xFF -> 0x06`
and `0xFF -> 0xB0` while `0xFFFF8` stays `0xFF`), `verify_honda_keihin` and
`repair_honda_keihin` now resolve the slot structurally:

| Layout | Size | Slot | 52-corpus (sum=0) | 90-file set (sum=0) | Examples / status |
|---|---:|---:|---:|---:|---|
| `tail-end-8-aaaa` | 256 KiB / 1 MiB | `end - 8` | 20 (20) | 33 (32) | 2006+ MEL, MFL, MFN, MFJ, MGJ, MGM, MKF (`MFL-631` sums to 240) |
| `tail-end-8-ff` | 256 / 512 / 768 KiB | `end - 8` | 18 (18) | 26 (26) | MGP, MJC, MGZ, MJE, MJW, MKH, MKN; ADV350 `KN6` (768 KiB); vault-only markerless MPC560x Beat Pop `30400-K61-601` (`0x3FFF8=0x87`, sum 0) |
| `half-tail-end-8-aaaa` | 1 MiB (upper 512 KiB `0xFF`) | `0x7FFF8` | 7 (7) | 7 (7) | K64-N01/N04, MGE-701/773/D41 + 2 modified `MGE-773` (clean `K64-R02` with `FF*3` padding also matches) |
| `tail-end-4-ff` | 256 KiB (`0x3FFDE` ID, no `AAAA`) | `0x3FFFC` | 0 (0) | 6 (6) | 2004–2005 CBR1000RR `MEL-613/643/672/772/D01` + 2005–2006 CBR600RR `MEE-F02` (`MEEG10B `, `cs=0xFF`, sum 0) |
| `tail-end-32-ff` | 256 KiB (`0x3FFC2` ID + `0xFF` tail) | `0x3FFE0` | 0 (0) | 3 (2) | `MEE-612/622` (sum 0); `NL3-750` (sum 236) |
| `m16c-cal-header-0x7600` | 48 KiB (`0x75F8..` `0xFF`, `0x7601` ID) | `0x7600` | 1 (1) | 2 (2) | `K26-911/931` (`KWWM404 `, inferred from factory pair; see below) |
| `m16c-cal-header-0x0000` | 64 KiB / 96 KiB (`0x0001` ID) | `0x0000` | 2 (2) | 4 (4) | 64 KiB `K26-B13/C31`, `KYK-D12`; 96 KiB `K0F-A01` (+4 in vault: `K0F-T01`, `K26-G01`, `K94-T02`, bad `K2E-T02` sum 194) |
| `m16c-cal-tail-0xdfef` | 56 KiB (`0xDFE0` 32 B tail, `FF*4 + AA*2`) | `0xDFEF` | 2 (1) | 6 (5) | `KPP-602/N02/T03`, `KYJ-922`, `KYT-901` (sum 0); `KYJ-971` (sum 242, `ok=False`) |
| `m16c-cal-tail-0x7fef` | 56 KiB (upper 24 KiB `0xFF`, or `0x07FD==0xFF` + zero-sum 3 KiB loader `[0xD400,0xE000)`, `0x7FE0` tail) | `0x7FEF` | 0 (0) | 0 (0) | External: Wave 125i `KYL-T01` (`KYLG102 `, `cs=0xB6`, sum 0; `0x6000 % 256 == 0`) & Wave 110i S3 `KWW-601` (`KWWA101 `, `cs=0xE3`, sum 0; loader pad `@0xDFFF=0xDF`, checked by boot `0x016C..0x0180`) |
| `half-tail-end-6-aaaa` | 256 KiB (upper 128 KiB `0xFF`, `0x1FF70` ID + `0x1FFF0` tail) | `0x1FFFA` | 1 (1) | 2 (1) | `MEN-E21` (`MENL405 `, sum 0), `EKCJ-J000` (`EKCK102 `, sum 4, `ok=False`); upper 128 KiB `0xFF` excludes Bosch MSE8 |
| *Excluded / refused* | 1 MiB (upper 512 KiB `0xFF`, `0x7FFF9=0x40`) | anomaly | 1 (0) | 1 (0) | `38770-K64-R02` (`b3981d96...`, sum 201; fails active SH-2A app sum and violates `FF*3` padding before `AAAAAAAA`; see below) |

Across the 90-file set, `verify_honda_keihin` matches **89/90** images (**85**
`ok=True`, **4** `ok=False`: `MFL-631`, `NL3-750`, `KYJ-971`, and `EKCJ-J000`)
and refuses **1/90** (the anomalous `38770-K64-R02` dump, returning `None` and
leaving bytes untouched). Across all **117** Honda binaries in
`kaivyy/ApexECUVault@9fb8f2f5` (**111** Keihin + **6** Shindengen), **110/111**
match `honda_keihin` (**100** `ok=True`, **10** `ok=False`) and **6/6** match
`honda_shindengen` (**116/117** total), leaving only `38770-K64-R02` refused.

**Notable evidence limits and exceptions:**

* `38770-K26-911` / `38770-K26-931` (48 KiB): `0xBFF8` sits inside the M16C/R8C
  fixed interrupt vector table (`00 e2 00 ff`, reset vector `0x00E24D` at
  `0xBFFC`), `0x0000` (`aeaphichart` table) is the start of the 64-entry vector
  table (`00 e2 00 00`), and `0x9FFF` (`AlexKovalevich` table) is inside erased
  `0xFF` fill. Across the `K26-911` vs `K26-931` factory pair (131 differing
  bytes, `0x548D..0x97D0`), `0x7600` changes `0x54 -> 0x09` (delta `181 mod 256`
  balancing `75 mod 256` across the other 130 bytes) immediately before
  `KWWM404 \x00\x00` and 16 bytes before `RPM Breakpoints` (`0x7610`), matching
  the `0x0000` calibration header of `K26-B13/C31`/`KYK-D12`/`K0F-A01`. Both
  `ecu_image_checksums` and `honda_keihin_offline` use `0x7600`; `0x7600` is
  still **not** verified by flashing or booting a live ECU.
* `38770-MEE-F02` (256 KiB M32R, 2005–2006 CBR600RR, `MEEG10B ` at `0x3FFDE`):
  shares a byte-for-byte identical 16 KiB bootloader (`0x0000..0x4000`, SHA-256
  `76dd42ac14a7fbe1f3877d9629b1acb2c1f325d692e42af31f58f6c931f5889b`) with all
  five 2004–2005 CBR1000RR `MEL-613/643/672/772/D01` dumps (distinct from
  `MEE-612`, `MGP-A01/D01`, `MJC-A01`, and `MEL-A21`). Reset (`0x015C`) calls
  the startup byte-sum routine at `0x1654` (`8 × 0x8000` bytes over
  `0x00000..0x40000`, `and3 #0xFF == 0`, bypass bit `*(u8*)0x3FF44 & 0x80` =
  `0x71` clear, fault code `0xC300`), and `0x16D0` runs the incremental
  `0x200`-byte sweep to `0x40000`. Its all-`0xFF` tail (`0x3FFE6..0x40000`) is
  a stock `0xFF` compensating byte at `0x3FFFC` (`tail-end-4-ff`, gated on
  `MEEG` alongside `MEL`; unknown prefixes with an all-`0xFF` tail remain
  refused).
* `30400-K61-601` (256 KiB Keihin MPC560x/SPC560x PowerPC VLE, Honda BeAT POP
  eSP, `K61A601 ` at `0x3D16C`): lacks `MIKRTH` and `38770-`, so it is gated on
  75 fixed bytes — the MPC560x RCHW `00 5A 00 5A` at `0x0000`, the 56-byte
  6-sector CFlash descriptor table + `tasiro\x00\x00` in `0x0000..0x8000`
  (carried verbatim at `0x0EC4` in `K61-601` and at `0x3490`/`0x3504`/`0x37AC`
  in `MIKRTH`-bearing siblings `38770-MGZ-A03`, `MJW-AQ1`, and `MJE-D41`), and
  `FF*8 + cs + FF*7` at `0x3FFF0..0x40000` (`0x3FFF8 = 0x87`, matching those
  siblings' `tail-end-8-ff` slot). Direct VLE disassembly confirms two separate
  unrolled 16-word `e_lwzu` mod-256 byte sums, both passing at `0x00` and
  faulting to `0x1F72` with `0xC300` on failure: boot `0x1C88` (called from
  `0x1AE8`, `0x200 × 64 B` = `0x0000..0x8000`, bypass byte `*(u8*)0x7FFE = 0x00`,
  boot pad `0x7FFF = 0x70`) and app `0x38FAA` (called from `0x8288` after
  `0x1AFC -> 0x826C`, `0x0E00 × 64 B` = `0x8000..0x40000`, bypass bit
  `*(u8*)0x3C89E & 0x80` = `0x04` clear). Because the boot block is summed
  independently, edits must stay in `0x8000..0x3FFF8`.
* `38770-K64-R02` (1 MiB SH-2A, CBR250RR MC51 HRC, `K64FR04\x00` at `0x7FF5C`,
  `sha256=b3981d96...`): disassembly confirms the exact same two SH-2A checksum
  routines as `38770-K64-N01` — boot `0x127C` sums `0x0000..0x8000` (passes at
  `0x00`, boot pad `0x5284 = 0x35`, fault `0xC301`), and app `0x8D68` (called
  unconditionally at `0x8C6C` from `0x8C00` after reset `0x1000`, byte-for-byte
  identical to `K64-N01` `0x8D50`) sums `0x8000..0x100000` with bypass bit
  `*(u8*)0x5401B & 0x80` = `0x51` clear (active, same `0x51` as `K64-N04` and
  `K64-ND1`), jumping to `0x13F4(0xC300)` + infinite halt `af fe` on mismatch.
  A clean `K64-R02` read with `FF*3` at `0x7FFF9..0x7FFFB` therefore matches
  `half-tail-end-8-aaaa` (`0x7FFF8`). This public dump (`b3981d96...`) fails
  its own app checksum (`sum8 = 0xC9` = 201) and carries an unexplained
  `0x7FFF9 = 0x40` (`C0 40 FF FF AA AA AA AA`), so it stays refused and left
  untouched rather than silently patching over an unverified byte.
* `38770-KYJ-971` (sum 242; typo-referenced as `KPY-971` in an earlier draft)
  and `38770-KPP-602` (sum 0) are the two 56 KiB (`0xE000`) entries in the
  52-image corpus (alongside `KPP-N02/T03`, `KYJ-922`, and `KYT-901` in the
  90-file set, plus half-populated `KYL-T01` at `0x7FEF` in `ApexECUVault`).
  Both `m16c-cal-tail-0xdfef` (`0xDFEF`) and `m16c-cal-tail-0x7fef` (`0x7FEF`,
  upper 24 KiB all `0xFF`) are gated on the exact 32-byte block
  `FF*15 + cs + <7-char ID> + ' \x00\x00' + FF*4 + AA*2`; `KYJ-971` matches the
  layout and is reported `ok=False` (`byte_sum_mod256=242`).
* **Identity & blank-image gating:** 256 KiB (Bosch MSE8), 512 KiB (MIU G3),
  1 MiB (Denso Hayabusa), and 128 KiB require `MIKRTH` or a `38770[-_]` marker,
  with two strictly marker-gated 256 KiB exceptions: (a) half-populated
  `half-tail-end-6-aaaa` (all-`0xFF` upper 128 KiB — disjoint from Bosch MSE8's
  `0x3FFE0` footer — plus `00 01 FF FF + <7-char ID> + ' ' + FF*4` at `0x1FF70`
  and `00 + FF*9 + cs + FF + AA*4` at `0x1FFF0`), and (b) Keihin MPC560x PowerPC
  VLE `tail-end-8-ff` (`30400-K61-601`, requiring RCHW `00 5A 00 5A` at `0x0000`,
  the 56-byte CFlash descriptor table + `tasiro\x00\x00` inside `0x0000..0x8000`,
  and `FF*8 + cs + FF*7` at `0x3FFF0..0x40000`);
  768 KiB requires `KN6` at `end - 0x80`; 48/64/96 KiB require the Keihin
  header (`0x7601` for 48 KiB, `0x0001` for 64/96 KiB); 56 KiB requires the
  32-byte tail block at `0xDFE0` or `0x7FE0`; single-byte blank images (`0x00`
  or `0xFF`) and unmatched tails return `None`.

The rule is implemented as `honda_keihin` in `ecu_image_checksums` and is what
makes `honda_pgmfi_research` - 109 catalogued models whose twelve bundled
definitions declare no checksum of their own - editable offline. It certifies a
local file only; it is not a signature, an ECU's acceptance, or a flash
authorisation.

### 2.6 Dell'Orto ECM — Bajaj RS200 2024

**Confirmed:** `JL351458010651`, three calibrations.

```
calibration block at 0x80000 (starts with "JL"), 0xC0000 image
checksum = one's complement of the byte sum of 0x80000..0x921FD
stored big-endian 16-bit at 0x921FE
```

The project already has Dell'Orto *research* in `docs/`; this is the first
checksum statement for that family with a stated confirmation.

### 2.7 QH250

**Confirmed:** `E2400-05`.

```
32 KiB data block at 0x0000 (starts AA AA, ends 55 54 AA 45), 0x140000 image
big-endian 16-bit word sum of 0x0000..0x7FEF, checksum included, == 0
checksum at 0x7FEE
```

### 2.8 Italjet / Suzuki-type

**Confirmed:** Italjet Dragstar 200 2023 (`5710BL01` / `33950-03K00`).

```
marker AA 55 CC 33 + part-number string, then checksum and its complement
16-bit little-endian checksum = byte sum of 0x20000..end (value and complement
add to 0x1FE, so they do not disturb the sum), 0x80000 image
```

### 2.9 What this evidence does **not** cover

- **Royal Enfield Hunter 350** (`CAAJ1990`): explicitly unsupported. The 32 KiB
  calibration carries a 219-byte header that "changes completely on every edit
  and contains no plain hash" — a keyed signature or encryption. That cannot be
  derived from examples, and the honest answer is that it stays unimplemented.
  The 650 twins' OBD-II path (already in the OBD explorer) is unrelated to this.
- **Cryptographically signed images** (RSA/ECDSA) and **keyed MACs**: out of
  scope on every ECU, for everyone, without the key.
- **MG1 signature block**: the CRCs are documented; the signature is not.
- **Marelli IAW 7SM, MIU G3, 15M/15P calibration checksums**: no public
  parameter set was found in this pass, and none of the four oracles implements
  one. Measured later (2026-12-01): of the 24 Moto Guzzi and 18 Aprilia
  definitions, **five name a checksum at all**, and only the 7SM definitions
  give usable geometry - three 16-bit records at `0x8FF9A`, `0x8FF9E` and
  `0x8FFE2`, each with its ones-complement at +2, and the rule stated in the
  definition text ("addition of both must add up to FFFFh"). A Moto Guzzi and
  an Aprilia definition place the first record at the same address. The covered
  range and the sum definition are still unknown, so no algorithm is claimed.
  See [reverse engineering targets](REVERSE_ENGINEERING_TARGETS.md).
- **Superseded for 5x, MIU G3 and MIU1, 2026-12-09:** the public-oracle search
  found nothing, but the closed GuzziDiag *writers* did. Disassembly yielded
  `0x4000`–`0x4FFFD` (5x), `0x20000`–`0x7FFFF` (MIU G3) and `0x20000`–`0x4FFFD`
  (MIU1) byte sums, each carried in the `31 01` program frame rather than stored
  in the image — so all three are report-only, and none can be mistaken for a
  verified field. MIU1 is the newest of the three (§3.4 of the
  [GuzziDiag analysis](GUZZIDIAG_BINARY_ANALYSIS.md)).

### 2.10 Upstream parity audit and repair-guard hardening (2026-12-16)

Comparing `guzzionboard/ecu_image_checksums.py` line-by-line against
`NetworkDir/moto-ecu-checksum@0849357fbdee09779a8b1a910ee3cc29e03325e3` (MIT,
`LICENSES/Moto-ECU-checksum-MIT.txt`) and sweeping real binaries caught and
fixed the following defects (pinned in `tests/test_ecu_checksum_parity.py`,
`tests/test_yamaha_mt_checksum.py`, and `tests/test_marelli_checksums.py`;
`flash_ready=False`, `hardware_tested=False`):

- **`bosch_mse8`:** `verify_bosch_mse8` previously skipped only all-zero footers
  and omitted the 8-byte signature `12 34 56 78 12 34 10 08` at `block + 0x3FFE0`
  (already documented in §2.2). As a result it returned `ok: false` — and
  `inspect_and_propose` / `repair_bosch_mse8` offered a 4-byte overwrite at
  `0x3FFF8` — on **41 of 77** real motorcycle binaries checked (37 of 73 from
  `kaivyy/ApexECUVault@9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b` plus all 4
  bundled repo `.bin` files), and stopped at block `0x00000` when a real
  calibration block sat behind populated earlier flash. It now locates the block
  by scanning for `BOSCH_MSE8_FOOTER_SIG`.
- **`bosch_mg1`:** `verify_bosch_mg1` previously searched only inside a single
  256 KiB slice, did not verify the exact `0x15C`-byte `12 34 56 78` fill
  length, and did not exclude an adjacent `12 34 10 08` MSE8 footer. It now
  matches `bosch_mg1_checksum.py` / `bosch-mg1.js` `find_blocks`, including
  multi-block `DEADBEEF` segments (e.g. 512 KiB code blocks).
- **`bosch_mse6`:** `verify_bosch_mse6` now scans on 4-byte alignment (not 2)
  and sums `range(start, end, 2)` (matching upstream Python/JS so an even `end`
  never reads a byte past `end`).
- **`dellorto` and `qh250`:** `verify_dellorto` now matches the `0xC0000` image
  size, `JL` prefix at `0x80000`, and searches the entire image for the banner
  (instead of only `0x80000..0x921FE`); `verify_qh250` now requires the
  `0x140000` image size (and §2.7 above corrects `checksum excluded` to
  `checksum included`). Both `repair_dellorto` and `repair_qh250` now return
  unrecognised or short images unchanged instead of raising `IndexError` or
  writing `0x921FE` / `0x7FEE` blindly.
- **`yamaha_mt` and `marelli_15x` repair guards:** `repair_yamaha_mt` now
  re-checks the 8-character ID, `'Y'` marker at `end - 12`, and `64 02` trailer
  before rewriting `end - 8`; `repair_marelli_15x` now re-checks the `FA 00`
  cold jump vector at `0xFFFE` before rewriting `0xBFFE` (both raise
  `ValueError` on mismatch, matching their size checks).
- **`_checksum_spans`:** removed the unreachable duplicate `continental_m3c`
  branch with width `4` (the active branch above returns width `2`).

**Cross-family sweep on unseen public binaries (not redistributed):** across 73
unseen motorcycle `.bin` files from `kaivyy/ApexECUVault` (`MIT`,
`9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b`: 1 Ducati 128 KiB, 14 Yamaha, 25
Suzuki, 33 extra Honda) plus the 4 bundled repo `.bin` files (`STOCK ECU OPEN.bin`,
`Boost map ON Legacy.bin`, `Hayabusa gen 3 stock.bin`, and
`hw310-6404DB51-2016Tuono-stock.bin`), the fixed verifiers produced **zero**
false-positive hits, proposals, or mutations for `bosch_mse6`, `bosch_mse8`,
`bosch_mg1`, `dellorto`, `qh250`, `yamaha_mt`, and `marelli_15x`. The 33 unseen
Honda binaries also corroborated §2.5b: 21 matched (8/8 48 KiB matched
`m16c-cal-header-0x7600`, 7 `ok`; 10/10 64 KiB matched `m16c-cal-header-0x0000`,
6 `ok`; 2 × 256 KiB matched `tail-end-8-ff`, 2 `ok`; 1 × 1 MiB `K64-ND1` matched
`tail-end-8-aaaa`, 1 `ok`; 12 other 56/96/256/384 KiB files safely refused), and
all 22 × 1 MiB Suzuki M32R dumps matched `suzuki_denso_m32r` (17 `ok`, 5
modified/zeroed checksums).

### 2.11 Suzuki Denso SH7052/SH7055 256 KiB (`suzuki_denso_sh`)

`guzzionboard/suzuki_denso_sh.py` and `verify_suzuki_denso_sh` /
`repair_suzuki_denso_sh` implement the whole-image BE16 word sum `== 0x5AA5`
(mod `0x10000`, compensating word at `0x3FFF8`, 8-byte ASCII ECU ID at
`0x3FFF0..0x3FFF7`, six `0xFF` bytes at `0x3FFFA..0x3FFFF`) for 256 KiB
(`0x40000`) Suzuki Denso SuperH dumps. Upstream `BusaECUeditor@0a6088e1` omits
Gen 1 checksum updates when writing raw 262,144-byte files for Renesas FDT; the
`0x5AA5` check was verified directly in the SH-2 ROM machine code
(`0x66EE..0x674E` in `BB34BB51`/`BB34BB35` summing `[0x00000, 0x28000)` +
`[0x28000, 0x40000)`, and `0x63E0..0x6440` in `D47ASE02` summing
`[0x00000, 0x2C000)` + `[0x2C000, 0x40000)`) and across all three real factory
dumps (`G1BusaEUdefault.bin` `BB34BB51` `@0x3FFF8=0x1543`,
`G1BusaUSdefault.bin` `BB34BB35` `@0x3FFF8=0x2256`, and `32920-41G00.bin`
`D47ASE02` `@0x3FFF8=0x271A`; none bundled in this repository). See
[SUZUKI_DENSO_SH.md](SUZUKI_DENSO_SH.md) for full digests and descriptor
validation details.

### 2.12 Suzuki Denso RH850 (`R7F701201`) 2 MiB (`suzuki_denso_rh850`)

`guzzionboard/suzuki_denso_rh850.py` and `verify_suzuki_denso_rh850` /
`repair_suzuki_denso_rh850` implement the three-field trailer checksum over
`0x10000..0x1FFEFF` for 2 MiB (`0x200000`) Suzuki Denso RH850 (`R7F701201`)
P-Flash reads (repaired strictly in order **Field 1 → Field 3a → Field 3b**):

- **Field 1 (`0x1FFAFE`, BE16):** `CRC-16/CCITT-FALSE` (`0x1021`, init `0xFFFF`,
  non-reflected, xorout `0x0000`) over `buf[0x10000:0x1FFAFC]`.
- **Field 3a (`0x1FFEF8`, LE32):** `sum32le(buf[0x10000:0x1FFEFC]) == 0x5AA5A55A`
  (descriptor `[0x10000, 0x1FFEF7]` at `0x1FFEF0`, pointed to from `0x142510`;
  confirmed directly in RH850 ROM routine `FUN_ram_000279b4`, fault `0x102`).
- **Field 3b (`0x1FFEFC`, BE32):** `sum32be(buf[0x10000:0x1FFF00]) == 0x5AA55AA5`
  (computed after stamping Field 1 and Field 3a).

All three fields verify 12/12 on plaintext external dumps (`5JCZSJ00`,
`5JCZSJ10`, `5JCZSJ20`, `5JCZSJ30`, `5JCZSJ40`, `5JCZSJA0`, `5JCZSJB0`,
`5JCZSNC0`, `8J16ST01`, `8J16ST11`, `8J16ST21`, `8J16ST30`; none bundled). The
16-bit constant at `0x1FFED4` is confirmed as the SAE J1979 Mode 09 PID 06 CVN
adjustment (`FUN_ram_00056c14`, `CRC-16/XMODEM` from `0x00000` using the table
at `0x150064` / `0x1501CE`) and is **preserved untouched** (never spoofed).
The repo-bundled `docs/Hayabusa gen 3 stock.bin` (`5JCXSJ10`, SHA-256
`7e6d1145...`) has scrambled lower flash (`0x00000..0x0BDC97`, entropy `7.997`)
and is reported `ok=False` with `code_region_plaintext=False` and refused by
repair. Bootloader `0x00000..0x0FFFF` is erased `0xFF` in standard reads;
`hardware_tested=false`. See [SUZUKI_DENSO_RH850.md](SUZUKI_DENSO_RH850.md).

### 2.13 Yamaha Denso RH850 (`BBP-H594A`) 1 MiB padded (`yamaha_denso_rh850`)

`guzzionboard/yamaha_denso_rh850.py` and `verify_yamaha_denso_rh850` /
`repair_yamaha_denso_rh850` implement the big-endian 32-bit word-sum checksum
(distinct from `yamaha_mt`'s BE16 rule) for 1 MiB (`0x100000`) padded code-flash
readouts of the Yamaha Aerox 155 VVA Connected (`BBP-H594A-01` STD `3X30Y051` /
`BBP1` and `BBP-H594A-11` ABS `3X30Y061` / `BBP2`; 768 KiB active flash
`0x00000..0xBFFFF` plus 256 KiB blank `0xFF` tail, `PBL_RH_TMC_010B_S`):

- **PBL (`0x00000..0x0FFFF`, BE32 `@0x0FFFC`, read-only):**
  `sum32be(buf[0x00000:0x10000]) == 0x00000000` (`0x3B62D811` in both dumps).
- **App / full active ROM (`0x00000..0xBFDFF`, BE32 `@0xBFBFC`):**
  `sum32be(buf[0x00000:0xBFE00]) == 0x5AA55AA5` (`0x90A34F23` in `-01`,
  `0x1C413EFC` in `-11`; because the PBL sums to zero, `[0x10000, 0xBFE00)` also
  sums to `0x5AA55AA5`). Confirmed directly in RH850 routine `0x52BE0` (called
  from `0x5D276`, using the firmware's only four `bsw` instructions) and
  incremental `0x45A8E`/`0x46532` (via byte-wise `u32be` helper `0x15310`).
- **Boot-validity stamps (PBL `0x0531E`/`0x0530A`, read-only):**
  `u32le(0xBF9F8) == 0x5AA5A55A`, `u32le(0xBF9FC) == 0xA55A5AA5`,
  `u32le(0xBFE00) == 0x5AA5A55A`, `u32le(0xBFF00) == 0x00000001`, and
  word-aligned entry pointer `u32le(0xBFDE0) == 0x00010000`.

Only the 4 bytes at `0xBFBFC` are repaired; any non-zero PBL sum, altered boot
stamp/header, non-blank tail, or trimmed 768 KiB file is refused. Neither real
binary is bundled; `hardware_tested=false`. See
[YAMAHA_DENSO_RH850.md](YAMAHA_DENSO_RH850.md).

### 2.14 Honda Shindengen ACG V850/RH850 (`30400-*`, `honda_shindengen`)

`guzzionboard/honda_shindengen.py` and `verify_honda_shindengen` /
`repair_honda_shindengen` implement the whole-image little-endian 32-bit
word-sum checksum (distinct from `honda_keihin`) for 256 KiB Renesas RH850
(`SH850T01R100_PV103`: BeAT 110 eSP `30400-K1A-N01`/`N11`/`N12`) and 384 KiB
Renesas V850 (`SV850T06C121RV101`: PCX 150 `30400-K97G-N01`/`N31`, Vario 125 eSP
`30400-K60R-B71`) stock dumps (6/6 verified from `ApexECUVault@9fb8f2f5`, none
bundled):

- **Envelope:** size in `{0x40000, 0x60000}`, `jr32` reset vector (`0x02E0`) at
  `0x00000`, `u32le(0x10000) == 0xA5A5A5A5`, `u32le(len - 4) == 0x5A5A5A5A`, and
  `SH850`/`SV850` stamp or `91 91 0D 00` banner marker in `[0x0400, 0x2000)`.
- **Bypass flag (`0x10004`):** must be `0x00`. Non-zero values bypass firmware
  verification and are refused (`ok=false`).
- **Whole-image zero-sum:** `sum32le(buf[0:len(buf)]) == 0x00000000`, confirmed
  directly in 16-word-unrolled bootloader and app loops (`K1A` boot
  `0x0140A..0x014B6` / app `0x140B0..0x14132`; `PCX-N01` boot `0x04DB8..0x04EA8`
  / app `0x180CC..0x1813C`). The 4-byte compensating `u32le` slot moves per
  variant (`K1A` `0x3BF1C`, `PCX-N01` `0x1C33C`, `PCX-N31` `0x1C354`, `Vario-B71`
  `0x1BF70`) and is located via its unique trailer record anchor ending in
  `0F <ver> EE 00`. Between `K1A-N11` and `K1A-N12` (209 differing bytes), the
  outside-slot delta (`0x6EBE5918`) and `0x3BF1C` delta (`0x9141A6E8`) sum to
  `0` mod `2^32`.
- **OBD-II CVN:** `PCX-N01` `0x36C3C` (`sum16 +/- xor16`) builds a live OBD-II
  Mode `09` PID `06` response (`0x49 0x06 0x01` + 4 B at caller `0x34B08`), not
  a stored checksum gate.

Bootloader `[0x00000, 0x10000)` is read-only and opaque bootloader/key constants
are never exposed; `hardware_tested=false`. See
[HONDA_SHINDENGEN.md](HONDA_SHINDENGEN.md).

### 2.15 Harley-Davidson Delphi CAN/J1850 & Centurion `.ori` (`harley_delphi`)

`guzzionboard/harley_delphi.py` and `verify_harley_delphi` /
`repair_harley_delphi` implement the per-block big-endian 16-bit byte-sum
checksum across raw Delphi CAN/J1850 dumps and TechnoResearch Centurion `.ori`
containers (25/25 blocks verified across 9 external public `.ori` files from
`aaronlumen/Performance-Harley-Davidson-Tuning@a3250e4`, `GPL-3.0`, mirrored in
`ApexECUVault@9fb8f2f5`; no customer files, VINs, or binaries bundled):

- **Rule:** every block stores `u16be` at `+0` satisfying
  `(stored + sum(bytes[2:])) & 0xFFFF == 0`. Outer `BLK1` excludes the nested
  `BLK2` inclusive address range.
- **CAN (`168,189` B `.ori`, `0x28000` raw cal `0x7D8000..0x7FFFFF`, `0x4000`
  raw `BLK2` tune):** `.ori` holds a plaintext `0x170` header (`Delphi\x00` or
  `Delphi `, `<ff` version `3.0` at `0x24`, `0xFF` padding `[0x9C, 0x170)`) plus
  an XOR-`0x28` payload of `0x102` zero bytes and 652 256-byte pages interleaved
  with 651 `0x00` separators (8 `config_low`, 4 `config_mid`, 640 calibration).
  Verified 15/15 blocks (`BLK1`/`BLK2`/`BLK0`) on 5 files (`cal_version` 617:
  `41000184F`, `41000210C`, `FP3:15T1031900`, all sharing `BLK1=0x261A` /
  `BLK0=0xD5EF` with `BLK2` `0xF3A0`/`0xF2A9`/`0xF064`; 2× `cal_version` 621
  `621SGH203-01`: `0xD17C`/`0xA044`/`0xD5EF`).
- **J1850 (`67,952` B `.ori`, `0x10000` raw cal `0xF0000..0xFFFFF`, 2 KiB-aligned
  raw `BLK2`):** `.ori` holds a `0x170` header plus XOR-`0x28` of `0x800`
  `config_low` and `0x10000` calibration. Verified 9/9 blocks
  (`BLK1`/`BLK2`/`BLK6`) on 3 files (`34232-06` and `127NG002-000` with
  `BLK1@0x4000` `0xF4000..0xFF7FF` and `0x1800` `BLK2`; `34427-10C` with
  `BLK1@0x0000` `0xF0000..0xFF7FF` and `0x2000` `BLK2`).
- **Early J1850 (`65,904` B `.ori`, `0x8000` raw MC68HC912 flash `0x8000..0xFFFF`,
  ECM `32772-01`):** `.ori` holds a `0x170` header plus XOR-`0x28` of `0x7C00`
  opaque prefix (`0x0436` fill around EEPROM `[0x0900, 0x0C00)` incl. VIN slot
  `[0x0928, 0x0939)` and RAM/config `[0x0C00, 0x0D00)`), `0x8000` 32 KiB flash,
  and `0x400` all-`0xFF` trailer. Unlike CAN/2005+ J1850, `BLK2` uses a
  **positive** `u16be` byte sum at `+1`: `u16be(flash[1:3]) == sum(flash[3:]) & 0xFFFF`.
  Verified 1/1 (`BHB10503-000`, `cal_version=105`, SHA-256 `5cdbdc37...`,
  `@0x7D71 = 0x41FB`) and independently confirmed in CPU12 ROM `0xF62F..0xF66B`
  (`ADDB 1,X-; ADCA #0` from `0xFFFF` down to `0x8003`, `CPD $8001`). Generic
  repair proposals stay within calibration `[0x0020, 0x1600)`.
- **Exclusions & safety:** `BLK0` (CAN) and `BLK6` (J1850) end-of-flash vector
  blocks (and early J1850 code/boot-markers/vectors `[0x1600, 0x8000)`) are
  strictly read-only. Partial CAN `.ori` dumps (`90,318`, `110,892` B),
  non-`Delphi` encrypted `.ori` files (`187,495`, `191,646`, `196,863` B), and
  unexamined 2017+ M8 layouts are refused. Centurion header/VIN/config bytes
  (incl. early J1850 EEPROM `[0x0928, 0x0939)`) are never read, stay verbatim on
  repack, and are stripped on `extract-raw`. `hardware_tested=false`. See
  [HARLEY_DELPHI_OFFLINE.md](HARLEY_DELPHI_OFFLINE.md).

### 2.16 Yamaha RL78/F13 `R5F10PLH` 27,648-byte calibration (`yamaha_rl78`, verify-only)

`verify_yamaha_rl78` (`VERIFY_ONLY['yamaha_rl78']` in
`guzzionboard/ecu_image_checksums.py`, pinned against 14 public files / 12
unique SHA-256s in `m44rif/FILE-BIN-YAMAHA-RL78-R5F10PLH@39bddd5674`, also
mirrored in `ApexECUVault@9fb8f2f5`; none bundled) checks the 27,648-byte
(`0x6C00`, flash `0x3000..0x9BFF`) calibration slice:

- **Header & layout:** `0x0000..0x0001` stores `u16le` `w0`; `0x0002..0x0021`
  is a 32-byte NUL-padded printable ASCII calibration ID; `0x0022..0x0025` is
  `(u16le n_3d, u16le n_2d)`; `0x0026..` holds `n_3d + n_2d` strictly monotonic
  even `u32le` flash pointers (`file_off = ptr - 0x3000`), followed by
  `(u32le scalar_ptr, u32le dup_ptr)` where `dup_ptr == 0x3026 + 4*(n_3d+n_2d) + 8`
  and a byte-identical second copy of the pointer table. All 12/12 unique files
  satisfy this directory (`36/101` Grande, `43/93` WR155/MT-15/R125, `34/84`
  `MX_KING_2PV1`, `49/95` `MX_KING_BKV1`/`B5V0`; `491/491` 3D maps + `1,143/1,143`
  2D curves = **`1,634/1,634`** inline `(nx, i16le x[], [ny, i16le y[],] z[])`
  blocks parse with exact byte lengths (`4×137 + 5×136 + 1×118 + 2×144 = 1,634`;
  an earlier `1,622` tally omitted the final curve before `scalar_ptr` on each of
  the 12 files). Every axis (`2,125/2,125`) is monotonic as signed `i16le`
  (matching `yamaha_denso_rh850`); Z cells resolve unambiguously to `u16le`
  (`rem == 2×cells`) or `u8` with `0xFF` even padding (`rem == (cells+1)&~1`).
  Clean-room read-only inspection and TunerPro 1.60 `.xdf` export are provided
  by `guzzionboard/yamaha_rl78.py`, `guzzionboard/yamaha_rl78_tune.py`,
  `POST /api/tools/yamaha-rl78`, and `python -m guzzionboard yamaha-rl78`
  (emitting raw unsigned Z counts with index-based titles only — no invented
  names, signedness, or scaling, and verified by rendering all 1,634 tables
  through `maps.XdfFile.from_string().render()`).
- **Rule:** `u16le(data[0x0000:0x0002]) == sum_u16le(data[0x0002:0x6C00]) & 0xFFFF`.
  Distinct from `yamaha_mt` (BE16), `yamaha_denso_rh850` (1 MiB Aerox), and
  32 KiB Yamaha M16C `2PV0` (`sum_u16le == 0x87A6`, compensation word `@0x3BFE`,
  source-only with no public `.bin`).
- **Results (12 unique):** 7 exact passes (`GRANDE_B8A0` `840a18ab...` `0x1B21`,
  `GRANDE_B8A1` `9879f9fd...` `0x5FAB`, `GRANDE_B8B0` `8d1371d5...` `0x17CF`
  plus identical `_31`/`_THAI`, `GRANDE_B8B1_41` `047a25b4...` `0xEF3D`,
  `MX_KING_2PV1` `6da4b3ca...` `0x4FF9`, `MX_KING_BKV1` `32e0f6ce...` `0x0B79`,
  `WR155_B3M0` `e4ff426a...` `0x9C7F`), 1 near-pass (`GRANDE_B8A1-40`
  `b577d1d7...` `0x67EE` vs `0x68EA`, matches `0x67EE` on reverting ASCII
  `081A -> 075A`), 2 spliced-tail mismatches (`MT_15_B8D0` `ab5eaee5...`,
  `MT_15_BHM0` `28862abf...`, RL78 code in `0x4C00..0x6BFF`, `trailer_padded=False`),
  and 2 stale-checksum mismatches (`MX_KING_B5V0` `36d17280...`, `YZF-R125_B5G0`
  `54b53601...`).
- **Why verify-only:** all 10 `0xFF`-padded dumps carry a non-`0xFFFF` `u16le`
  word at `0x6BFE..0x6BFF` included in the sum (`0xA976`, `0xE63B`, `0x1FEC`,
  `0xFE2B`, `0x47E8`, `0x38FF`, `0x26EC`, `0x26C7`, `0xD0CE`, `0xE701`). Without
  a full 192 KiB `R5F10PLH` bootloader ROM we cannot prove whether `0x6BFE` is a
  pure compensation word (keep `0x0000` fixed) or an independent secondary
  checksum (an exhaustive sweep of all 32,768 odd CRC-16 polynomials — MSB and
  LSB, 4 output orientations, ending at `0x6BFE` — against the
  `GRANDE_B8A0/A1/B0/B1` XOR pairs yielded 0 hits for normal starts `0x0000`,
  `0x0002`, `0x0022`, and `scalar_offset = 0x3956`, plus 16-bit byte-swapped
  start `0x0002`). `yamaha_rl78` therefore stays omitted from
  `REPAIRERS`/`proposals()` and refused on `repair=true`.
  `hardware_tested=false`.

## 3. How to derive a checksum you have no documentation for

The MSE6.0 write-up is the best template available and it generalises:

1. **Find the region from the image, not from a table.** Look for stored values
   that sit next to their own complement (`cs ^ ~cs == 0xFFFFFFFF`) or next to a
   plausible `[start][end]` pair. That invariant is what makes the checksum
   insensitive to its own value and therefore repairable in one pass.
2. **Try the cheap families first, in this order:** 8/16/32-bit byte sum, 16-bit
   word sum (both endiannesses), one's complement of each, then XOR, then the
   CRC catalogues (CRC-16/CCITT-FALSE, XMODEM, ARC, CRC-32/zlib, with the
   `init`/`xorout` variants). Every one of the eight families above is a sum or a
   CRC-32 with a documented init and xorout; nothing in this family tree is
   exotic.
3. **Confirm with a second artefact, never with one file.** Either the factory
   image verifies, or a file repaired by your code is byte-identical to one
   repaired by a known tool. The MSE6.0 450SR case shows why a factory image
   alone is insufficient.
4. **Expect the length to vary.** MG1 calibration blocks end at five different
   offsets depending on the calibration; a hardcoded offset is a bug waiting for
   the next model year.

## 4. Decoder evidence

### 4.1 Keihin KMSK16 (KTM, Husqvarna 449/511, CCM 450 Adventure)

Source: `gobftald/CCM450-diag` @ `43104d2` — a reverse-engineered, working
diagnostic stack for a bike with no factory tool, plus an EDIABAS-style job
description (`docs/KMSK16_jobs.txt`) recovered alongside it.

What is written down:

- **Transport:** K-Line through an L9637D, **10,400 baud**, KWP2000 framing.
- **Frame format** (`studies/cyd/src/protocol/kwp2000.rs`): format byte
  `0x80 + len + 1`, target, source, service id, parameters, then an **8-bit sum
  checksum** of everything before it — exactly the `checksum()` this project
  already uses in `kwp2000.py`. A response is rejected unless the sum matches.
- **Service ids used:** `0x11` ECU reset, `0x14` clear DTCs, `0x18` read DTCs by
  status, `0x22` read data by common id, `0x27` security access, `0x31`/`0x32`
  start/stop routine, `0x3E` tester present, `0x81` start communication.
- **Data ids**, with the author's own names and formulas — this is the decoder
  table, and it is unusually complete: `0x0100` engine rpm as a 2-byte
  high/low value (NE), `0x0102` short-term fuel trim, `0x0107` calculated load
  `CLV = (PM1M / 10103 mbar) × 100 %`, `0x0110` injector on-time, `0x0120`
  ignition timing, `0x0130` dwell, `0x0140`–`0x0149` lambda heater references,
  `0x0170` second-throttle position
  `(STHAD − STHADL) / (STHADH − STHADL) × 100 %`, `0x0171`–`0x0174` second-throttle
  target/ADLL/ADHH/step, `0x0185` purge duty, `0x0500`–`0x0510` high-rev counters.
- **Routines:** `0x0102` "CheckCodingChecksum — Program" and `0x0104`
  "CheckCodingChecksum — Data". That is the ECU's *own* view of its checksums,
  reachable over K-Line: a read-only way to ask whether a calibration is
  internally consistent without touching it.
- **Access:** the security-access code was obtained by brute force and is a
  separate, supplier-specific secret. Reading data needs it on some paths; this
  project would not ship it, and would not need it for the read-only decoders.

**What that means for us:** the decoder side of KMSK16 is well-evidenced (frame
format, service set, a 20-entry data-id table with formulas). The *programming*
side is not, and the read path may need security access. A KMSK16 panel is a
realistic Batch-5 candidate **as a K-Line capture decoder only**, using the same
"paste a frame, get a candidate" shape as the Kawasaki and Triumph panels.

**Shipped** as `#ktmKmsk16` and `#husqvarnaKmsk16`, with the full table worked up
from the job description itself: 51 identifiers, four places where that source
contradicts itself, and no derived number where it does. The detail lives in
[KMSK16 on K-Line](KMSK16_KLINE.md); two corrections to the summary above:

- `0x0140`–`0x0149` are **not** "lambda heater references". `0x0140` is the
  throttle flap angle reference (THREF); only `0x0142`, `0x0143` and `0x0149` are
  lambda adaptions.
- the table is 51 entries, not 20, and the over-rev counters run `0x0502`–`0x0509`
  and then jump to `0x0510` — a computed range would have invented six
  identifiers that do not exist.

### 4.2 Decoders already shipped, and the evidence behind them

| Decoder | Evidence | Status |
| --- | --- | --- |
| Kawasaki KDS (ER-6n) | `iKawa` (MIT), pinned in `LICENSES/` | shipped, [brand tools](BRAND_TOOLS.md) |
| Suzuki SDS (SV650AK7) | `SV650overlay` (GPL-3.0) | shipped; source uses one byte for rpm |
| Triumph ISO 9141 | `daytona-kline` (GPL-3.0-or-later) | shipped; one author, one bike |
| BMW 11-bit CAN | `EasierCan` (MIT) | shipped; direction not recorded in source |
| Ducati Panigale CAN | `DucatiPanigaleCanBus` (MIT) | shipped |
| Indian J1939 | `indian-thunderstroke-canbus` (MIT) | shipped; PGN + source address keyed |
| Honda PGM-FI / CBR600RR | pinned forks + `HONDA_RESEARCH_*` tables | shipped, research-only |
| KTM / Husqvarna KMSK16 | `gobftald/CCM450-diag` @ `43104d2` (no licence; facts reimplemented) | shipped, capture-only, [KMSK16 on K-Line](KMSK16_KLINE.md) |
| Harley J1850 / Delphi CAN | `HarleyDroid`, `vpw-sniffer` | shipped |

### 4.3 Gaps, with what is missing for each

| Decoder | What exists | What is missing |
| --- | --- | --- |
| Zero / Energica EV | Zero SR/S DBC defines `SoC_Percentage` on `0x253` with remaining-charge time; the repo has **no licence** | Re-derive from a user-supplied DBC (the DBC importer already reads one) rather than bundling theirs |
| CFMoto MSE6/MSE8 | Record structure and CRC parameters (above) | Which live-data identifiers the ECU answers; the checksum work is the solid half |
| KTM/Husqvarna KMSK16 | Frame format, service set, data-id table (4.1) | Programming sequence, and whether security access is required for `0x22` on every model year |
| Royal Enfield 650 | OBD-II PID reading list (already in the OBD explorer) | The Hunter 350 keyed checksum: no public derivation, treat as blocked |
| IAW 7SM | Record addresses `0x8FF9A`/`0x8FF9C`, `0x8FF9E`/`0x8FFA0`, `0x8FFE2`/`0x8FFE4`, each 16-bit, complement rule stated in the definition | The covered range, the sum definition, and one stock image to test both against |
| MIU G3 | Nothing: no definition names a checksum, and the library declares no `<XDFCHECKSUM>` region for it | Geometry, algorithm, and two images per family |
| MIU1 | Nothing in any definition, and nothing in the public oracles | Recovered from `IAWMIUWriter V0.01` instead: `0x20000`–`0x4FFFD` byte sum in the program frame, recognised by its `0x50000` size **and** the writer's upload magic at `0x1FFF8`. What is still missing is one MIU1 image to confirm both against |
| Energica | Frames referenced in third-party DBCs | Licence and confirmation |

## 5. What we would build from this, and in what order

1. **Checksum workbench — verification first** (`#1` in the research list). The
   eight confirmed families above are sums and CRC-32s with stated init/xorout,
   and MSE6.0 shows how to find records without hardcoding offsets. A read-only
   "verify, don't repair" version is honest and useful: load an image, get *which
   family recognises it* and *which records disagree*. Repair stays behind the
   existing backup-attestation flow, and the panel says what MSE6.0 taught us —
   a factory file can fail.
2. **KMSK16 capture decoder** — *shipped, see
   [KMSK16 on K-Line](KMSK16_KLINE.md)*. A brand panel in the Batch-3 shape:
   K-Line frames in, named data ids out, with the "candidate" language the other
   brand panels use, plus an explicit stated/inferred split and the source's own
   contradictions kept visible.
3. **Structure finder** for unknown images (the MSE6 record-scan idea
   generalised: complement pairs, `[start][end]` pairs, repeated rows).

Everything else stays where it is until someone finds evidence: a keyed
checksum that cannot be derived is not a feature waiting for an implementation,
it is a wall.

## 6. Sources, with what each one is trusted for

| Source | Pin | Licence | Trusted for |
| --- | --- | --- | --- |
| `NetworkDir/moto-ecu-checksum` | `43ccc5f3663e` | MIT declared in README, no LICENSE file | The eight checksum parameter sets, their confirmation status, and the MSE6 record-discovery reasoning |
| `gobftald/CCM450-diag` | `43104d2cfca9` | see repo LICENSE | KMSK16 KWP framing, 10,400 baud, service ids, data-id table, routine ids, the EDIABAS job text |
| `fpoussin/MotoLink` | `7879a8567dd4` | GPL-3.0 | The MotoLink tune-file XML structure now parsed by the tune diff |
| This repository | `HEAD` | AGPL-3.0-only | Frame checksums, IAW upload encoding, Honda research offsets, the plugin policy |

Two cautions about these sources, stated plainly:

- `moto-ecu-checksum` has **no licence file**. Its README says MIT; until that
  is confirmed by the author, treat everything taken from it as *facts to
  reimplement with attribution*, not code to copy. That is what this document
  records.
- Every confirmation in it is either "the factory image verifies" or "matches a
  commercial tool byte for byte". Both are strong, and neither proves the ECU
  will accept a modified file — the 450SR case is the counter-example.

## 7. Tests and where this document is checked

Nothing here ships code, so there is nothing to unit-test; what *is* checked is
that the claims this document makes about the repository stay true:

- `tests/test_help_module.py` — every panel mentioned here exists and has a help
  entry.
- `tests/test_brand_tools_panels.py` — the Indian PGN/source-address table and
  the Ducati identifier list still match their Python modules.
- `tests/test_bench_calculators.py` — the constants the calculators document are
  the constants the code uses.

When a family from §2 is implemented, it gets a known-answer test built from a
synthetic image constructed to satisfy that family, plus — where a real factory
image can be obtained lawfully — a verification-only test against it.

### KMSK16 capture decoder — shipped 2026-11-04

`guzzionboard/kmsk16_kline.py` (PROFILE `kmsk16_kline_research`): passive
KWP2000 K-Line capture decoder reusing `klinelog` framing; decodes 0x62 data
responses against the DID table from the CCM450-diag job file and 0x58 DTC
responses; write-class SIDs classified only (supplier access code not
shipped, programming sequence undocumented). Web multi-brand option
`kmsk16_kline` with browser assertions. Catalog profile
`kmsk16_kline_research` (confidence `unknown`).
