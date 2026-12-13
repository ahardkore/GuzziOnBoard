# GuzziOnBoard patch v7

One commit on top of v6 (`363d7ee`). Apply with:

```
git am -3 0001-*.patch
```

Verified by a fresh tree: `git archive 363d7ee | tar -x`, `git am -3`, then
`HEAD^{tree}` compared against the source — both `4f663e70…`.

Full suite: **2,602 passed, 7 skipped in 411.06 s** (v6 was 2,594; +8 are the new
tests, no regressions).

## What "pull everything usable in" turned out to mean

`Targets/` was re-audited file by file for something that could become
functionality rather than documentation. The result is narrow, and it is worth
being precise about why:

| target                         | verdict                                                         |
| ------------------------------ | --------------------------------------------------------------- |
| `14CUX_CHECKSUM.ZIP`           | already shipped in v5                                           |
| `hw310-…-2016Tuono-stock.bin`  | byte-identical to the vendored copy (`680517fb…`)               |
| `TuneECU.apk`                  | closed earlier — runtime-download client, no checksum routine   |
| VCM Suite, MTune/MaxxECU       | reassembled and opened in v6 — truncated and obfuscated         |
| `ECUwb_webinstaller.exe`       | native installer shell; zero checksum/XDF strings               |
| MaxxECU `.MaxxECUsave`         | aftermarket standalone hardware, 185 files, all tuner presets   |
| MTune's 5,128 files            | 0 XDFs, 0 OEM images — nothing addressable to a catalogued make |
| `2003_xb9_stock.txt`           | still 1,138 data bytes of a 1,210-byte page                     |
| **`BUE2D_…xpr`**               | **usable — shipped here**                                       |
| `docs/*.bin` (already in tree) | already pinned by `test_hayabusa_research_pair.py`              |

So one asset qualified. The rest are closed for reasons recorded in
`docs/NEW_TARGETS_2026-12-12.md`, and re-opening them would be the fifth time.

## The usable one: a real BUE2D EEPROM

`B3R2D_source_research.xdf` declares a `0x0..0xED4` region — 3,796 bytes — but no
image that size existed in the tree, so every test around it proved only that the
file _parses_. `BUE2D_M31EC332_xb12_0809_stock.xpr` is a genuine BUE2D EEPROM from
`Targets/Indv files/`, and it fits on three grounds that were derived separately:

- the ECMspy `BUE2D.xml` page table — `40 + 14×256 + 172` — sums to **3,796**,
  exactly the file length;
- `buell_ddfi.IMAGE_LAYOUTS["BUE2D"]`, which is what the EEPROM SET chunking runs
  on, is **identical page for page**;
- page 0 carries the calibration identifier `M31EC332` at `0x24`.

Rendered through the definition, all four tables come out with `errors == []`:

| table             | address | shape | decoded range      |
| ----------------- | ------- | ----- | ------------------ |
| `Tab_Spark_Front` | `0x800` | 10×14 | 0–50° via `X*0.25` |
| `Tab_Spark_Rear`  | `0x88C` | 10×14 | 0–50°              |
| `Tab_Fuel_Front`  | `0x918` | 16×20 | 0–234              |
| `Tab_Fuel_Rear`   | `0xA58` | 16×20 | 0–240              |

The axes decode to values a bike can have: RPM `7100, 6500, 5500, 4500, …`
(spark) and `8000, 7000, 6000, …` (fuel), load running to `255`. Front and rear
agree at idle and diverge where the cylinders differ — a wrong stride or a
duplicated address would not produce that, so the test asserts it.

`tests/test_buell_bue2d_image.py` (8 tests) pins the digest, the region size, the
page layout, the absence of a declared checksum, and every rendered range.

## Coverage

**`tunable_offline` is 13 before and after, and `readiness_report()` reports 13.**
This is deliberately a validation, not a new capability:

- Buell was already `tunable_offline` — it had 14 definitions and an editable
  image model;
- Buell's `checksum` stage is already `not-applicable` (the hardware stores no
  in-image checksum), and this image is consistent with that — an exhaustive
  byte/LE16/BE16 sum search over all 153 page boundaries plus the full CRC-16
  catalogue found nothing;
- the profile's blocker was and remains `flash: blocked — no transport`.

What moved is confidence, not coverage: the definition and the image format can
no longer drift apart without a test failing. If you were expecting the count to
go up, that expectation was wrong for this material and it is better to say so
than to inflate a number.
