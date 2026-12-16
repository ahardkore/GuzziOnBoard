# From a Denso dump to a definition, and what a pair of images proves

`guzzionboard/denso_lookup.py` reads a Denso SuperH/M32R calibration's own map
descriptor table. `guzzionboard/denso_draft.py` turns that table into an editable
draft. `scripts/tune_bench.py draft` and `… pair` are the two commands.

This is the only path in the project where a table boundary comes from the ECU
itself rather than from a vendor file or a guess, so it is worth stating exactly
how far the evidence goes.

## Why the descriptor table is different

A XDF from the internet is a list of addresses somebody typed. A descriptor table
is written by the firmware build, and the ECU's own code walks it at run time.
311 descriptors in a 1 MiB image are 311 statements of the form "an axis of this
length at this address, indexing this much data at that address" - and the bytes
to check every one of them against are in the same file.

That still does not name anything. **A descriptor carries a shape, an address and
widths. It does not carry a title.**

## Draft

```
python3 scripts/tune_bench.py draft --image dump.bin \
    --profile <catalog profile id> \
    --family   "<ECU family for the header>" \
    --provenance "<where the image came from>" \
    --source      "<what the lookup-table offset rests on>" \
    [--position 0x530B8] [--max-tables N] [--out draft.xdf]
```

The draft:

- emits every descriptor whose axes are ordered (an unordered axis is the
  strongest cheap sign of a misaligned descriptor, so those are skipped and
  counted, never silently included);
- stores the **real** axis breakpoints read out of the image, so the table's axis
  in TunerPro is the ECU's axis, not a placeholder ladder;
- scales raw integers only (`equation: X`). A scaling that is not evidenced is
  the same lie as an address that is not evidenced;
- titles each table `3D map x23y21 at 0x8C1A2 (descriptor 0x530CC)` and states in
  every item that the function is unidentified;
- carries confidence `authored-not-reviewed`, and `to_xdf()` **refuses** to render
  any other confidence - the module will not emit a file that calls itself
  verified;
- writes nothing into the bundled library. Install it deliberately with
  `tune_bench define`/`author` if you want it in `~/.guzzionboard/authored-xdfs`.

Rendering a draft against the image it came from reproduces the image's own bytes
cell for cell (`tests/test_denso_draft.py` pins this on a synthetic dump; the
Hayabusa pair pins the same reader on the real files).

## Pair

```
python3 scripts/tune_bench.py pair --stock stock.bin --edited edited.bin
```

Two images of the same ECU, compared against the descriptor table they share.
Every changed byte is classified as inside a declared table or outside it, and
the verdict says which:

| verdict | meaning |
| --- | --- |
| `identical` | nothing differs |
| `calibration-edit` | every changed byte is in a table the descriptors declare |
| `outside-every-declared-table` | no changed byte is in calibration |
| `mixed-calibration-and-other` | both, reported as two separate counts |

The third row is the finding worth having: a vendor "stage" file is often a code
patch. An XDF from this calibration would show it as identical to stock, so
editing a table in that XDF **does not reproduce the file** - and a tuner who
believed otherwise would be editing the wrong layer entirely.

## The worked example already in this repository

`docs/STOCK ECU OPEN.bin` and `docs/Boost map ON Legacy.bin` were unnamed research
uploads. They are now identified from their own bytes
(`tests/test_hayabusa_research_pair.py`):

- both carry 311 descriptors at `0x530B8`, 266 of them 3-D (all 311 with
  ordered axes using the 2-bit kind-byte width fields `[5:4]=y, [3:2]=x,
  [1:0]=z`, where `01` = 8-bit and `10` = 16-bit), describing 204 269
  cells and 319 885 bytes of data reaching `0xDCE00`;
- both carry `32920-15H1*` / `32920-15H0` at `0x7D0F6`, and public parts listings
  place those numbers on the **2008-2020 Suzuki GSX1300R Hayabusa**;
- they differ in 1 843 bytes, in 25 ranges, and **none** of those bytes is inside
  any declared table: five 2-byte opcode words change and a 1 904-byte erased
  block at `0x55800` is filled with code.

So the "boost" file is a code patch, not a calibration edit. What those opcodes
do - a limiter, a torque ceiling, a checksum bypass - is **not established here**,
and no table in the file has been given a name.

## What this still does not give you

- **No table names.** The descriptor has no title field. Until a disassembly or a
  named source identifies a table, "fuel" remains a guess with a confident font.
- **No checksum.** Nothing in this path certifies an edited image, for Suzuki or
  for Kawasaki.
- **No read or write path.** An image arrives as a file. `suzuki_hayabusa_gen2_research`
  is catalogued with transport `none` and no capability for exactly that reason.
- **No Kawasaki image.** Everything here is proven on Suzuki-addressed Denso
  images. The Kawasaki Denso era (`denso_superh_2000s`, 22 models) uses the same
  reader, and the first real Kawasaki dump is what turns that family from
  "readable layout" into "readable calibration". It is still the missing piece.
