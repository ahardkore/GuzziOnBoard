# GuzziOnBoard patch v4 — the checksum hunt

One patch on `ca5e8d7` (v3 tip). This round went after the six families blocked
at the **checksum** stage. It did not recover an algorithm, and says so.

## Honest result

| family      | makes              | models | def ships      | checksum          |
| ----------- | ------------------ | ------ | -------------- | ----------------- |
| `mbc1`      | BMW, Husqvarna     | 12     | yes, 34 tables | **still missing** |
| `16m`       | Moto Guzzi, Ducati | ~4     | yes            | still missing     |
| `p8` / `p7` | Moto Guzzi         | 2      | yes            | still missing     |
| `11mp`      | —                  | 0      | no             | still missing     |

`tunable_offline` stays **13**. No coverage claim is made for this patch.

## What it did deliver

**A checksum that certified blank files.** `honda_keihin` reports "the byte at
end-8 makes the byte sum zero mod 256" — which an all-`0xFF` buffer satisfies
trivially. Only the three sizes in `HONDA_IDENTITY_SIZES` were guarded, so a
48/64/128 KiB erasure was still certified `ok: True`. Fixed at every size;
pinned in `tests/test_honda_research_checksum.py`.

**Four closed negatives**, so the next attempt does not redo them:

- `scripts/crc16_sweep.py` — 15 CRC-16 variants × refin/refout × init 0/FFFF,
  raw and xor-FFFF, every tail field × 8 starts, all three committed images:
  **zero**. Streamed, so 315 field positions cost one pass.
- byte/word sums and CRC-32 halves at tail and prefix positions: zero.
- MBC1: no binary exists to measure against; the only shipped MBC1 tool
  (`IAWMBC1Reader_V0.01`) is a reader whose `.text` has no verification pass —
  disassembled to confirm. Its `0x4054d3` is unrelated code, so no layout
  alignment with the MIU G3 writer.
- A real 128 KiB Ducati 900 SS binary was found and **rejected**: its XDF
  declares a `0x10000` region against a `0x20000` file, and its `fa 00` jump
  vector sits at `0x1FFFE`, not `0xFFFE`.

## What would actually close these

1. A **writer** binary per family (MBC1 has none in the GuzziDiag set; 16M/P8/P7
   are EPROM-programmer paths with no serial tool at all).
2. **Two real images of one ECU**, which is how the Buell `absent` verdict was
   reached and what the exhaustive geometry search needs. That search is
   currently quadratic — it did not finish in 28 min on 1 MiB or 128 KiB — so it
   needs two images _and_ an index before it is practical.

## Applying

```bash
git checkout -q ca5e8d7
git am -3 0001-*.patch
python3 -m pytest tests -q     # 2577 passed, 7 skipped, ~6.5 min
```
