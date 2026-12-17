# Kawasaki ECU families — what "support" means, per family

Kawasaki is the hardest brand in this catalog to answer honestly, for one
structural reason: **every Kawasaki ECU part number starts `21175-`, whatever
silicon is inside it.** A part number therefore does not identify an ECU family,
and a model name only weakly predicts one.

On top of that, this catalog routes 49 of its 56 Kawasaki model rows to a single
diagnostic profile (`kawasaki_kds_research`), because that is what the KDS
protocol can address - not because those 49 motorcycles share an ECU, a
calibration format or a checksum.

The machine-readable census lives in
`guzzionboard/catalog/ecu_families/kawasaki.json`, is served by
`tune_readiness.make_readiness("Kawasaki")["ecu_families"]`, and is pinned by
`tests/test_kawasaki_ecu_families.py`.

## The families

| Family | Hardware | Status in this build | Models named |
| --- | --- | --- | --- |
| `denso_superh_2000s` | Denso SuperH / M32R | **dump readable, definitions authorable** — no checksum, no read/write | 22 |
| `denso_rh850_can` | Denso RH850 / KDS3 CAN | diagnostics only (CAN broadcast decode) | 6 |
| `mitsubishi_mh8xxx` | Mitsubishi Electric MH8xxx | nothing but catalog research | 5 |
| `keihin_kline_small` | Keihin K-Line | nothing but a vendor listing | 2 |
| `kds_kline_diagnostic_only` | mixed | read-only KDS diagnostics | 13 |
| `unresolved` | not established | nothing — and deliberately not guessed | 7 |

Plus two recorded **disputes**: `ZX-14` / `ZZR1400` / `ZX-14R Ninja` /
`Concours 14 / 1400GTR` (Denso vs. Mitsubishi Electric — all four sit in
`unresolved` rather than being assigned by preference), and `ZX-10R Ninja`
(2004–2005 board-dissection primary source reports Mitsubishi SH7052-based
hardware while a secondary listing says Denso — placed in `mitsubishi_mh8xxx`
with the disagreement recorded explicitly in `disputed`). Note also that eight
named models (`Ninja 500`, `Z500`, `H2`, `H2R`, `H2 SX`, `Z H2`, `KLX230`,
`KLX300`) appear in this census from commercial silicon listings without a
`vehicles.json` diagnostic row; see
[Kawasaki completeness audit](KAWASAKI_COMPLETENESS.md).

## The one family that can be taken from a dump to a definition

Denso SuperH/M32R controllers from roughly 2000–2015 store a **map lookup
table**: a list of descriptors, each stating one precalculated function's axis
lengths, axis addresses, data address and element widths. The ECU's own code
walks it at run time, which makes it the one place in such an image where table
boundaries are *stated* rather than guessed.

`guzzionboard/denso_lookup.py` reads that table. The layout is a published
reverse-engineering result, corroborated against the public
[`tientuk3/DensoToXDF`](https://github.com/tientuk3/DensoToXDF) generator (which
states it covers "Suzuki/Kawasaki etc." Denso ECUs of that era); nothing here was
read out of a Kawasaki ECU by this project, and no third-party file is vendored
or transcribed.

What it gives you:

```console
$ python3 scripts/tune_bench.py denso --image dump.bin
lookup table at 0x2C000: 145 descriptors (67 3D, 78 2D)
  0x2CC52  2D map x17 at 0x2CC52    8b  x 32768..0
  0x2CCB4  2D map x40 at 0x2CCB4    8b  x 2048..30720
...
```

and then, with a family and a provenance statement:

```console
$ python3 scripts/tune_bench.py define --image dump.bin --family 21175-xxxx \
    --title "2007 Z1000 stock" --provenance "Read from a 2007 Z1000 with tool X" \
    --source "map lookup table at 0x2C000" --profile kawasaki_z1000 --yes
```

The result is an **authored-not-reviewed** XDF in
`~/.guzzionboard/authored-xdfs`, which the guided workflow accepts and the
readiness report shows as `authored-only`. Every table in it:

- is titled by **shape and address** (`3D map x23y36 at 0x2D4E2`), never by
  function — a descriptor does not say "fuel";
- carries the descriptor offset *and* the axis addresses it came from as its
  `source`;
- carries real axis breakpoints (read back from the image), not placeholder
  labels from offset 0.

Descriptors whose breakpoints are not ordered are **refused by default**
(verified on a synthetic dump in `tests/test_denso_lookup.py`). An unordered
axis is the cheapest evidence that a descriptor is aligned to the wrong place,
and an editable table at the wrong offset is exactly the failure this reader
exists to prevent. (On the real `32920-41G00` reference dump, all 145
descriptors are ordered once the kind byte's 2-bit width fields
`[5:4]=y, [3:2]=x, [1:0]=z` are decoded without swapping x and y; an earlier
version misreported 30 valid 8-bit-axis descriptors as unordered.)

## What the repository's own research already established

The 2026-12-08 audit (`docs/audits/2026-12-08-kawasaki-public-research.md`) has
been in the tree since before this census and separates eight
source/model/transport lanes. Reconciling the census against it changed four
entries, and the reconciliation is the reason to trust the rest:

| Source the audit records | What it actually establishes |
| --- | --- |
| `uronour/suzuki-Kawasaki-ecu-tool`, all rights reserved | A working **KDS K-Line implementation for the 2004 ZX-10R**: ECU `0x11`, 10400 baud, fast init, `10 80` session, `21 09` / `21 0C` reads. Diagnostics on one exact model — and the same model the vendor ID (Mitsubishi SH7052) comes from. |
| the same tool's KWP2000 reference | `23` ReadMemoryByAddress is implemented for its Suzuki target and **does not work on the Kawasaki ECU outside boot/flash mode**. The tool does not attempt it. No Kawasaki `0x23` frame, positive response or address range is evidenced anywhere. |
| `tientuk3/m32r-bootloader-protocol` | Bench read/write for at least Suzuki M32R ECUs, with boot-pin/unlock requirements. No Kawasaki fitment, security code, checksum or recovery; not implemented here. |
| `flexhack/kawasaki-can-tools`, `Ninja650Tune` | Read-only OBD/identification over CAN; recovered **Dynojet PVM** files and a map parser, which is piggyback evidence, not an OEM image or checksum. Its `ecu_safe_dump.py` is a read-only mode 01/09 + DID sweeper that explicitly excludes firmware and flashing. |
| `MTX-TPPlugins_Pack_u1J2.zip` in the repo root | Eleven TunerPro checksum DLLs — all Bosch VAG/BMW/EDC15 and Siemens MSS. Extracted and searched: **zero** Denso, Mitsubishi or Kawasaki strings. This is why no Kawasaki checksum could be imported from a file the repo already had. |
| `NetworkDir/moto-ecu-checksum`, the one author-confirmed repair source | Eight parameter sets — Bosch MSE6.0/MSE8.0/MG1, Yamaha MT, Honda Keihin, Dell'Orto, QH250, Italjet/Suzuki. **No Denso or Kawasaki algorithm.** |

Four corrections that came out of that reconciliation: the 2004 ZX-10R is
covered by two independent sources rather than one; Ninja 250/300/400 place
under KDS diagnostics with a *calibration lead* recorded separately, rather than
being filed as "Keihin" on a vendor catalogue entry; the Denso era now records
the bootloader research it deliberately does not implement; and the RH850/KDS3
era records that four modern CAN lanes must not be merged.

## What is still missing, per family

| Gap | Consequence |
| --- | --- |
| No Kawasaki-specific checksum implementation | a tune built from an authored definition is honestly `checksum: unavailable` |
| No Kawasaki read or write path | an image must come from an external flashing tool; nothing here reads or writes an ECU |
| No RH850 or Mitsubishi calibration layout | those families cannot get past the `definition` stage at all |
| No named table identities | an authored table is a shape at an offset until a named source (disassembly, vendor XDF, documented layout) says what it computes |
| Vendor part-number lists are not calibration evidence | they say which part a tool is sold for, not what is inside a given motorcycle |
| The only public Kawasaki XDFs found are fabricated | `kaivyy/ApexECUVault` ships fifteen Kawasaki `.xdf` files and **no `.bin` anywhere**; the parseable one is little-endian, sits at round-page addresses and renders one repeated value. Refused by `scripts/tune_bench.py audit`, which is the check any future lead must pass first - see [Auditing a definition](XDF_AUDIT.md) |

## Why the honest answer is not "everything is supported"

A fabricated XDF renders plausible numbers from whatever bytes happen to sit at
an invented address. It would make this project's coverage table look complete
and would put an operator in front of a "fuel table" that is actually a
timestamp. Every refusal above is the alternative to that, and
`tests/test_denso_lookup.py` pins the refusals as hard as the successes — the
published generator it was corroborated against emits a 146th map pointing at
`0xffff8e12`, past the end of a 256 KiB image, and this reader stops there.
