# Auditing a definition nobody vouched for

`guzzionboard/xdf_audit.py` — `python3 scripts/tune_bench.py audit --xdf FILE [--image DUMP]`

The bundled 128 definitions have a recorded upstream URL and a pinned hash. Files
authored in this app carry a provenance statement and an `authored-not-reviewed`
marker. A definition downloaded from somewhere else has neither, and the question
that has to be answerable about it is:

> Does this describe a real image, or does it only look like it does?

## Why the question is not rhetorical

A definition is a list of addresses and scalings. Nothing in the file has to
correspond to anything. Point a 16-bit fuel table at a uniform `0x5A` fill and
this project's own renderer returns **23.13 ms for every cell** — a number inside
a fuel table's plausible range, produced from a byte that means nothing.

The renderer is behaving correctly. It was handed an address and it read it. The
defect is upstream, in a definition nobody checked. `XdfFile.render()` cannot and
should not refuse that; an audit can.

## What it checks

**Without an image:**

| Check | What it catches |
| --- | --- |
| `unparseable` | the file is not loadable XDF at all |
| `unknown-elements` | tags this reader does not implement — invented elements, or vendor extensions that will silently show nothing |
| `inconsistent-dimensions` | an axis and its own data disagree about their size |
| `odd-cell-width` | cells that are not 8, 16 or 32 bits |
| `implausible-extent` | the highest address named needs an image outside 64 KiB–4 MiB |
| `byte-order` (note) | a little-endian header where a Denso SuperH/M32R calibration of that era is big-endian |

**With an image:**

| Check | What it catches |
| --- | --- |
| `image-too-small` | the definition names an address the image does not have |
| `render-errors` | items that cannot be read at the address they claim |
| `flat-tables` | a whole map that renders as one repeated value |
| `landmark-implausible` | a rev limiter outside 2 000–20 000 RPM |

The landmark test is deliberately narrow. A rev limiter is the one item in a
calibration whose *value* can be checked without already knowing the layout: a hard
cut near the redline is a limiter, and `0` or `65535` is an empty flash word. It
buys one anchor — never a review.

## Vocabulary

`verdict()` returns `refused`, `structurally-plausible-with-warnings` or
`structurally-plausible`. It never returns "verified", and a test pins that. A
definition that passes every check is still only structurally plausible: nothing
here can say a table is fuel, because that needs a named source.

## A worked example: a public vault's Kawasaki definitions

`kaivyy/ApexECUVault` (MIT, 2026) publishes fifteen Kawasaki `.xdf` files across
ZX-25R, Ninja 250, ZX-6R/ZX-10R and KLX230. They were examined, not imported.
Two families of problems:

**They are structurally invalid XDF.** The `GENERATIONAL_*` files use
`<EMBEDDED>`, `<datasizeinbits>` as an axis child, and `<categorymem>` lowercased
— none of which exist in the format — and one carries a corrupted attribute name
(`sig扩大=`) that makes the file not well-formed XML at all. Their axes are
`<EMBEDDED ... count="20" address="0x30000"/>`: the "axis breakpoints" are a
pointer to data in a file nobody has, with no labels.

**The ones that do parse are indefensible anyway.** `KAWASAKI_21175-0920_...xdf`
loads cleanly — 4 tables, 2 constants — and then:

- declares `lsbfirst="1"` (little-endian) where every Denso SuperH calibration of
  that era is big-endian;
- puts every table at round-page addresses (`0x42000`, `0x42200`, `0x43000`,
  `0x44000`) with `mmedmajorstridebits="256"` on a 32-byte row — the address
  arithmetic only makes sense if the row stride doubles the element size, which
  it does not;
- declares 257-byte axis blocks where a 16-bit × 16-entry axis is 32 bytes;
- points the hard rev limiter at `0x45000`, a byte offset, not a 16-bit word
  address (`0x45000 × 2` would be `0x8A000`);
- is titled a ZX-6R 636 definition while its description claims
  "[Mitsubishi/Denso ECU]" and "2000–2024" — every generation of the model.

And the vault contains **no `.bin` files at all** — zero, across the whole
Kawasaki tree — so none of it can be checked against an image, which its README
nonetheless describes as "100% bebas dari berkas dummy".

Run through the audit against a uniform fill of the size its own addresses
require, the definition is refused:

```console
$ python3 scripts/tune_bench.py audit \
    --xdf KAWASAKI_21175-0920_....xdf --image fill.bin
KAWASAKI_21175-0920_....xdf: refused
  4 tables, 2 constants, 0 flags; 9632 bytes, format 1.60, little-endian
  rendered 4 tables against 524288 bytes
  [note] byte-order: ...
  [fatal] flat-tables: ...
      - Main Fuel Map Cylinder 1 (TPS vs RPM 16x16): 256 cells all equal 23.13
      - Main Ignition Advance Map (TPS vs RPM 16x16): 256 cells all equal 35.0
  [fatal] landmark-implausible: ...
      - Fuel Rev Limiter (Hard Cut): 23130.0
```

That last number is the whole argument in one line: a "hard cut rev limiter" at
23 130 RPM. Nothing refused it, because nothing had looked.

## What this does not give you

- **No Kawasaki definition.** Auditing someone else's file cannot produce a
  correct one. The Denso dump path (`docs/KAWASAKI_ECU_FAMILIES.md`) can, because
  it reads addresses out of the ECU's own descriptor table.
- **No checksum.** Unchanged: nothing in this project, and nothing in a public
  source it has examined, implements a Kawasaki calibration checksum.
- **No fitment claim.** A definition that passes every check describes
  *something* consistently. Whether that something is your motorcycle is a
  separate question this test cannot answer.
