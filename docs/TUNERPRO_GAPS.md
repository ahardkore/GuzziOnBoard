# Where GuzziOnBoard stands against TunerPro's XDF format

TunerPro RT itself is closed-source Windows software, so the format was read
the way the rest of this repository reads things: from **shipped artefacts**
(the 128 definitions in `guzzionboard/xdfs/`, which TunerPro wrote) and from
**independent implementations** that consume the same files. Anything below
that cannot be settled by those two kinds of evidence is marked as unknown
rather than guessed.

## Oracles used

| Source | What it is | Revision |
| --- | --- | --- |
| [RomRaider](https://github.com/RomRaider/RomRaider) `src/main/java/com/romraider/xml/ConversionLayer/XDFConversionLayer.java` | Imports TunerPro XDF files into RomRaider's own definition model — a mature, maintained consumer | `9ee89f863c653105c673c694216128b8a426c352` |
| [jtownson/xdfbinext](https://github.com/jtownson/xdfbinext) `XdfParser.scala`, `XdfSchema.scala`, `XDFBinAdapter.scala` | Scala reader used to diff BMW B58 bins against XDFs | `a8147bc5810b166999735ff540d40c9adb9cd9af` |
| [TracqiTechnology/MxT](https://github.com/TracqiTechnology/MxT) `src/main/kotlin/data/parser/xdf/XdfParser.kt` | Kotlin reader with an explicit bit-decoder for the type flags | `2d08e25e2c562769d11010afdb4ac5613e567a01` |
| [ctabuyo/romHEX14-community](https://github.com/ctabuyo/romHEX14-community) `src/io/XdfIo.cpp` | C++/Qt reader *and* writer, with the type-flag bits written out in a comment | `389fa1a1a40c071dfe06de996b655ff4d6bef2cb` |
| `guzzionboard/xdfs/**` | 128 definitions written by TunerPro, plus `catalog.json` | this repository |

Two sources disagreed on one point and the third settled it (see
*mmedtypeflags* below); a single oracle would have produced a wrong fix.

## Repos surveyed, and what each is worth

The formats are read through other people's readers, so the choice of reader
*is* the method. This is the whole list, with the verdict on each — including
the ones that turned out not to be worth mining, so the next round does not
re-derive them.

| Repo / artefact | What it contains | Verdict |
| --- | --- | --- |
| [RomRaider](https://github.com/RomRaider/RomRaider) | `xml/ConversionLayer/XDFConversionLayer.java` (TunerPro XDF import), own definition format (`definitions/ecu_defs.dtd`), `maps/RomChecksum.java` + `maps/checksum/{ChecksumFactory,CalculateSTD,CalculateALT2}.java`, `maps/{Table,DataCell,Scale}.java` | **Mined** for the format surface (rounds 4-5). The checksum model is the next candidate: it declares checksum *type*, storage address, range and byte order — the same shape as `XDFCHECKSUM/REGION`, so it is the reference to read before any new checksum provider is added. Read this round for §8: `DataCell` clamps to the *storage type* (`Byte.MIN_VALUE`…`2^maskbits - 1`, `Float.MAX_VALUE`), not to the definition's `min`/`max`, and `Table` only measures the observed `minBin`/`maxBin` over its cells - so it is not evidence for bounds either way. |
| [jtownson/xdfbinext](https://github.com/jtownson/xdfbinext) | `XdfParser`/`XdfSchema`/`XDFBinAdapter` (round 4), plus `XdfTableRelocator`, `XDFMapApply` (copy a table between bins), `Interpolated1D/2D`, `InverseLookup2D`, `ReportExtractor` | **Mined** for parsing. `Interpolated2D` is the live idea: `analyze-log` snaps a log sample to a cell, and interpolating a 2D map at the logged RPM/TPS would be a real improvement — a future round, with the interpolation rule stated rather than assumed. `XDFMapApply` does not fit the staged-edit workflow (it copies raw bytes between images without source locks). |
| [ctabuyo/romHEX14-community](https://github.com/ctabuyo/romHEX14-community) | `src/io/XdfIo.cpp`, a fourth XDF reader *and* writer | **Mined** this round: it states the type-flag bits outright and agrees with us on `0x02` and `0x10000` (§3, §4). Its writer shows which attributes it emits (`datasizeinbits`, `outputtype`, `regionflags`, `mmedtypeflags`), which independently confirms those fields are load-bearing. |
| [TracqiTechnology/MxT](https://github.com/TracqiTechnology/MxT) | `data/parser/xdf/XdfParser.kt` with an explicit bit decoder | **Mined**. Its `0x08` float bit is contradicted by two other readers and appears in no bundled file; recorded, not adopted. |
| [bri3d/a2l2xdf](https://github.com/bri3d/a2l2xdf) | Writes TunerPro XDFs from A2L files | **Not applicable today**: it matters only if GuzziOnBoard ever *emits* definitions. Re-read it then. |
| [rusefi](https://github.com/rusefi/rusefi), [Speeduino](https://github.com/noisymime/speeduino), TunerStudio `.ini` | A different definition family (TunerStudio), not XDF | **Out of scope** unless log formats become the subject; our log path is CSV. |
| `xdf-modules/libxdf`, `mck1117/libxdf` | **Not** TunerPro XDF — these are the biosignal *Extensible Data Format* | **Dead end**, recorded so the name is not searched again. |
| GuzziDiag | Closed-source Windows tool that wrote most of these definitions; no repository | Unavailable; its output is the artefact set we already measure. |
| [roccofz1/HondaECU](https://github.com/roccofz1/HondaECU) | Adapted for one family in `honda_tuning.py`; carries more Keihin families | **Only** worth another look when another Honda family gets a pinned example image — the providers are SHA-pinned by design. |

## Gaps found, and what happened to each

### 1. `<DEFAULTS datasizeinbits>` was ignored — fixed

All three oracles read the file-level element width and use it when an item's
own `<EMBEDDEDDATA>` omits `mmedelementsizebits`:

- RomRaider: `sizeBits = bitCount;` with `bitCount` from `DEFAULTS/@datasizeinbits`
  (`XDFConversionLayer.java` lines 271, 499-506).
- xdfbinext: `dataSizeInBits = decode(defaults \@ "datasizeinbits")`
  (`XdfParser.scala:233`).
- MxT: `defaultSizeBits = child.getAttributeValue("datasizeinbits")?.toIntOrNull() ?: 8`
  (`XdfParser.kt:279`).

GuzziOnBoard defaulted a missing attribute to **8 bits**. Every bundled
definition writes `mmedelementsizebits` explicitly (5,231 × 8, 10,736 × 16,
56 × 32, none missing), so nothing in the library was misread — but a
user-supplied definition that relied on the default would have had every
addressable item read at half (or a quarter) of its width, and a *write*
through it would have left the other bytes untouched. `XdfFile.default_size_bits`
now carries the declared width into `Embedded.parse`, `Axis.parse`, constants,
flags and the browser port.

### 2. An axis with both its own data and a linked legend reported neither — fixed

176 axes carry `<embedinfo type="3" linkobjid>` **and** their own
`EMBEDDEDDATA` address; 4 more (`P8_GuzziDiag_32k_V1.30`) use `type="1"`. Of
those 180:

- **106** link a legend whose own data sits at *the same address* as the
  axis — the two declarations are the same bytes, and the question is moot.
- **74** link a legend whose data sits elsewhere — the two declarations
  disagree, e.g. `15M_GuzziDiag_V2.32`'s `Accel enrichment map B3C7` axis
  keeps TPS breakpoints at `0xAF87` while linking legend `0x25E5`
  ("Throttle map points fuel AFA7"), whose data is at `0xAFA7`.

**Observation:** RomRaider gives the *legend* priority (`XDFConversionLayer`
copies the linked table's data over the axis and then skips the axis'
`EMBEDDEDDATA`); GuzziOnBoard gives the *axis* priority. **Inference (ours,
stated as such):** the axis' own bytes are what the map stores, edits and
writes, so they are the truer label for a table you are about to change; the
bundled titles support it, since the linked legends here are named for a
*different* map ("Throttle map points **fuel** AFA7" linked from an ignition
map). **Change:** the axis still wins, but the ignored legend is no longer
dropped from the payload — `axes.<x|y>.legend` now carries `applied: 0` and a
reason naming both addresses — and the definition audit reports the 74
conflicts as `axis-legend` warnings. Where the addresses are identical
nothing is reported.

### 3. The declared `<XDFFORMAT version>` was never read — fixed

The library spans four formats (`1.50` ×44, `1.60` ×70, `1.70` ×13, `1.80` ×1)
and the parser ignored the attribute entirely. Measuring it against the
address-shift declaration turned up a clean boundary: **every** `1.50` file
writes the shift in the older text form (`<baseoffset>-32768</baseoffset>`) and
**every** `1.60`/`1.70`/`1.80` file writes the attribute form
(`<BASEOFFSET offset subtract/>`) — 44 and 84, no exceptions. Round 1's "two
dialects" is therefore a format-generation boundary, not an accident, and the
audit now reports which pairing it read. A definition declaring a format outside
`1.50`-`1.80` (or none at all) is still parsed, with a warning that fields a
newer format adds are being ignored.

### 4. `mmedtypeflags` bit `0x02` — no defect, but this is why it is recorded

6,700 items declare `0x02` and 2,802 declare `0x03`, so the byte order of
roughly nine thousand items rests on the meaning of that bit. Reading
RomRaider's converter at face value looks like "bit set ⇒ **big**-endian":

```java
if ((flags & 0x02) > 0) { lsbFirstLocal = false; } else { lsbFirstLocal = true; }
targetTable.setAttribute("endian", lsbFirstLocal ? "big" : "little");   // net: bit ⇒ little
```

The variable is a double negative: bit set ⇒ `lsbFirst=false` ⇒ `endian="little"`.
The other oracles say it directly: MxT decodes
`lsbFirst = (typeFlags and 0x02) != 0` (`XdfParser.kt:338`), xdfbinext names
the constant `lsbFlag = 0x02` and wraps the buffer in `ByteOrder.LITTLE_ENDIAN`
when it is set (`XdfSchema.scala:14`, `XDFBinAdapter.scala:294-295`), and
romHEX14 states the whole bitfield in a comment — *"0x01 signed, 0x02 LSB first
(little-endian), 0x10000 IEEE float"* — and then uses it that way
(`XdfIo.cpp:151-160, 296-299`). Four readers, one reading, no change. **No change**; the false alarm is recorded because the
next reader will hit the same ambiguous line.

### 5. The float bit — latent, refused loudly

- xdfbinext: `floatingPointFlag = 0x10000`, `floatingPointLsbFlag = 0x10003`.
- romHEX14: `kTypeFloat = 0x10000`.
- MxT: `isFloat = (typeFlags and 0x08) != 0` — the outlier, and no bundled file
  uses either bit.

GuzziOnBoard accepts `0x10000` and **rejects** any flag bit outside
`0x10007`, so an item flagged with MxT's `0x08` is dropped with
"unsupported embedded data flags 0x8" rather than misread. No bundled item
declares either bit (0 items with `0x10000`, 0 with `0x08`). Left as is: two
oracles disagreeing is not a mandate to guess, and the failure mode is
explicit.

### 6. `<XDFTABLE flags>` — unknown, deliberately uninterpreted

The attribute is present on 3,040 tables as `0x0`, on 1,349 as `0x30`, on 7
as `0x10`, and absent from 52. RomRaider uses it as a *fallback* for
`mmedtypeflags` when an axis omits them. Bits 4 and 5 do not overlap the
type-flag bits 0-2, so that fallback would be a no-op for every value in this
library — but what the bits themselves mean is not established by any source
here. GuzziOnBoard ignores the attribute; 279 tables have non-zero flags and
no `mmedtypeflags`, and none of them changes value under either reading.

Two more readings from the vendored TunerPro 6.0.540 executables: the XDF
writer stores `flags` at `this+0x234` and writes it at VA `0x589890`, and the
reader loads it at VA `0x590d79` and `0x590e2f` — but neither path performs a
bit test on it anywhere between load and store, so a round trip through
TerminatorPro leaves the value untouched. That is why ignoring the attribute
cannot corrupt a file here: even TunerPro itself does not act on it. This
round-trip no-op is read from TunerPro's own executables, so per the owner's
validation policy (2026-12-04, see §11) it is considered validated. The
*meaning* of the bits remains unknown, as above — that was never recovered
and the policy does not invent it.

### 7. Display metadata: `outputtype`, `unittype`, `sigdigits`, `datatype` — ignored on purpose

- `outputtype` (`1`/`2`/`4`, also in `DEFAULTS`) selects TunerPro's editor
  display (decimal/hex); `sigdigits` sets significant digits; `unittype` is a
  unit enum; `datatype` is an editor-widget enum, **not** a bit width (732
  items disagree with `mmedelementsizebits`: the values are `1, 13, 54, 66,
  73` against 8/16/32-bit elements).
- xdfbinext and MxT read them into their models and use them for display;
  RomRaider derives a format string from `decimalpl`.

None of these changes a stored value, so GuzziOnBoard ignores them and keeps
`decimalpl` for round-tripping numbers. The consequence is cosmetic: an
`outputtype="4"` item shows decimal here where TunerPro shows hex.

### 8. `min`/`max` — declared bounds, not enforced

4,496 `min` and 4,396 `max` elements exist; xdfbinext carries them into its
model, RomRaider ignores them, and GuzziOnBoard ignores them. TunerPro uses
them to bound its editor widget. We do not clamp staged values to them: a
definition's declared range is a hint from a third party, several are wrong,
and silently clamping a value the operator typed would be its own hazard. If
this changes, it should be a warning on the staged change, not a rewrite.

RomRaider turned out not to be the tie-breaker this looked like.
`DataCell.minAllowedBin` and `maxAllowedBin` are storage limits -
`Byte.MIN_VALUE` to `Math.pow(2, lengthOfMask(bitMask)) - 1`, and
`Float.MAX_VALUE` for float cells - computed from the element's own storage,
not from the definition's declared range; `Table` only accumulates the
observed `minBin`/`maxBin`/`minCompare`/`maxCompare` across the cells it read.
So the most developed XDF editor in this list does not treat `min`/`max` as
edit limits either, and §8 stays a question about TunerPro's own editor rather
than something an oracle can settle. That is a non-answer, and it is recorded
as one.

### 9. `REGION` and `startaddress` — latent

Every `<REGION>` in the library declares `startaddress="0x0"` with
`type="0xFFFFFFFF"`, so the field is never exercised. GuzziOnBoard reads
`size` and ignores `startaddress`; a user definition that used a non-zero
start would be placed at the wrong file offsets. Recorded, not fixed: there is
no example to validate a fix against.

### 10. What we do that these oracles do not

For completeness, the inverse gap: RomRaider's XDF importer has no notion of
`<XDFCHECKSUM>` regions (round 2), `<XDFPATCH>` sets, the region-bounds audit
or duplicate-id disambiguation (rounds 1-2), and neither it nor xdfbinext
writes calibration data back with source locks and quantization. Those are
GuzziOnBoard's own contributions, not format features we are missing.

### 11. Plug-in DLL inspection and `.adx` reading — new, and deliberately partial

`guzzionboard/tunerpro.py` reads two things TunerPro owns, as data, without
loading or executing either:

**Validation status (owner's policy, 2026-12-04).** The inspection findings
below — the MMCS ABI contract, the eleven-plugin census, the identity block,
calculator modes, HRESULTs and struct sizes — were read directly out of
TunerPro's own shipped plug-in DLLs, the artifacts TunerPro itself loads and
field-uses, cross-checked with `objdump`/`strings` and pinned by
`tests/test_tunerpro_plugins.py`. Per the project owner's policy that data
verified in the source application counts as validated, these findings are
considered validated (`tunerpro.VALIDATION` records the basis). "Partial" in
this section's title refers to the checksum *computation* gap that stays open
below, not to the inspection findings being unverified.

- **The checksum plug-in ABI.** `inspect_pe_exports` parses a PE32 export
  directory and reports the names. All eleven DLLs in the vendored
  `MTX-TPPlugins_Pack_u1J2.zip` present the same four exports —
  `MMCSCalculateChecksum`, `MMCSGetChecksumInfo`, `MMCSGetChecksumPluginInfo`
  and `MMCSGetLastErrorMessage` — under the internal name `TPChecksumPlugin.dll`.
  That was cross-checked against `objdump -p` (four export-address-table
  entries) and `strings` (the same four names), and
  `tests/test_tunerpro_plugins.py` pins it against the pack when the pack is
  present and against a synthetic PE when it is not. Only PE32 is parsed: a
  PE32+ image is refused by name, because reading the PE32 data-directory offset
  out of a 64-bit image yields a plausible-looking wrong answer rather than an
  error.

  `inspect_checksum_abi` goes further and answers what a host would learn from
  `MMCSGetChecksumPluginInfo` and the debug half of `MMCSGetChecksumInfo` —
  read straight from the bytes, never by loading the DLL: the identity block
  (internal name `TPChecksumPlugin.dll`, GUID, version, company, name,
  description in struct order), the four calculator-mode titles with their
  descriptions, the `checksum.log` path and the
  `| ## | DESCRIPTION | S ADDR | … |` row format with all 15 ME7 table rows,
  the WIN32-facility HRESULTs the ABI returns (`0x80070666` and friends) and
  the two struct sizes `MMCSCalculateChecksum` pre-checks (708 and 588 in the
  vendored pack — the `cmp` whose immediate feeds the failing `mov` carries
  the size, so no disassembler is involved). All eleven packed plug-ins are
  pinned for the same four mode titles, the same HRESULT set and the same
  sizes; a synthetic PE carrying the four exports but no identity block
  reports `None`/empty for every fact it does not carry, because a plausible
  guess would be worse than an absent answer. The ABI itself stays
  unimplemented — inspection only. A Honda XDF pin ties the same contract to
  a real tune file: `pluginmoduleid 49524f4e-504f-4e59-524b-000000000000`,
  data start 0 / end 0x3FFFF, store size 8 bits, store address 0x3FFF8,
  `calculationmethod 0`.
- **`.adx` acquisition definitions.** `parse_adx_summary` returns the format
  version, the `ADXHEADER` fields and the `ADXCSENDCOMMAND` list. `.adx` is
  *acquisition*, not calibration; it is not `.xdf` and nothing here treats it as
  one.

What this does **not** do is close the checksum gap. The RomRaider row above
still names the model to read first — checksum type, storage address, range and
byte order — and `calculate_sum10` implements only the accumulate step: a byte
range summed and masked to a width. It takes no storage address and no byte
order, because whether the stored field is excluded from its own sum is the
detail that decides whether a computed value matches anything, and nothing
in-tree confirms TunerPro's answer. `ecu_image_checksums` does confirm it for
IAW 7SM, from the writer's own disassembly, and `tests/test_marelli_checksums.py`
pins it; the equivalent reference for `SUM1.0` has not been read. An earlier
revision of this function accepted `store_addr` and `little_endian`, validated
both and then ignored both, which read as a complete checksum and behaved as a
partial one.

`has_tp_factory_abi` looks for `TPCreatePlugin` / `TPReleasePlugin`. No plug-in
in the vendored pack exports that pair, so it is an assertion without an in-tree
example; the test pins that fact rather than leaving it implied. The Tools → General
TunerPro inspector and `/api/tools/tunerpro` expose the PE32 and ADX inspectors
as data-only workflows; they are not checksum providers and do not load DLLs.

## Unknowns, stated

- What TunerPro itself does with an item that declares no `mmedaddress`
  (round 3 refuses to invent `0x0`).
- What `<XDFTABLE flags="0x30">` means.
- Which float bit TunerPro writes (0x08 per MxT, 0x10000 per the other two; no
  example in the library).
- Whether TunerPro prefers the axis' own breakpoints or the linked legend on
  a dual-source axis (§2). We chose the axis and now say so in the payload;
  this is the one place where a deliberate divergence from an oracle exists.
- What TunerPro's `SUM1.0` calculator does with its own stored field: whether
  that field is excluded from the sum, and with what byte order.
  `guzzionboard/tunerpro.py` implements only the accumulate step and says so
  (§11).
- What a `1.90`-or-newer definition adds. The audit says the fields are
  ignored; nothing here can say which fields those are.
