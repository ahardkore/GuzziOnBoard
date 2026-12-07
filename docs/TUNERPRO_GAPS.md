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
  the struct sizes the ABI pre-checks (708 and 588 in the vendored pack — the
  `cmp` whose immediate feeds the failing `mov` carries the size, so no
  disassembler is involved; §12 assigns each size to its entry point and adds
  the 56-byte calculate struct). All eleven packed plug-ins are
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

The checksum gap this section used to leave open is now closed by a different
route — see §12. `has_tp_factory_abi` is no longer an assertion without an
example either: §12 reads the host side of that factory out of `TunerPro.exe`
itself. The Tools → General TunerPro inspector and `/api/tools/tunerpro` expose
the PE32 and ADX inspectors as data-only workflows; they are still not checksum
providers and still do not load DLLs.

## 12. The checksum gap, closed from the stock plug-in and its host

The gap in §11 was "what does `SUM1.0` actually compute". It was answerable
because `SetupTunerProRT_v6_0_540.exe` and `SetupTunerProFree_v6_0_540.exe` ship
the plug-in that implements it, and because those installers are Inno Setup
7.0.0.3, which `scripts/extract_inno7_installer.py` can unpack without running
them (both payload trees verified file-by-file against the installers' own
SHA-256 table: 46/46 and 29/29; the per-file hashes are in
`_reference/tunerpro-6.0.540-payload.json`).

### The four exports and the three struct sizes

`TPChecksumPlugin.dll` (26,624 bytes, payload SHA-256 `d70a4692…fa5f03de`,
image base `0x10000000`) exports `MMCSGetChecksumPluginInfo` `0x10001010`,
`MMCSGetChecksumInfo` `0x10001140`, `MMCSCalculateChecksum` `0x100013a0`,
`MMCSGetLastErrorMessage` `0x10001560` and `MMMH` `0x10001580`. The host
writes a different struct size into the caller's buffer before each call —
`0x38` at `0x50629b` for the calculate function (`+0x4D8`), `0x2C4` at
`0x5062c1` for the plugin-info function (`+0x4D0`). A plug-in whose `*[0]` is
not its own size answers `0x80070666`.

### `MMCSCalculateChecksum`: what SUM1.0 does

The 0x38-byte struct, by the offsets the DLL reads:

| Offset | Field |
| --- | --- |
| `+0x00` | struct size, must be `0x38` |
| `+0x04` | checksum index: 0 = `SUM1.0`, 1 = `TWOSCOMP1.0`, 2 = `ONESCOMP1.0` |
| `+0x08` | bin pointer, `+0x0C` bin size |
| `+0x10` / `+0x14` | data start / data end |
| `+0x1C` / `+0x20` / `+0x24` | store address / store size in bits / store flags |
| `+0x28` / `+0x2C` | calculation size in bits / calculation flags |

- **The stored field is not excluded from its own sum.** The accumulate loop at
  `0x10001660` walks the whole declared range and never clears the bytes at
  `store_address`. This is the question §11 refused to guess at, and the answer
  is the less convenient one: for a definition whose store address falls inside
  its data range, the stored value cannot reproduce itself unless the rest of
  the range is congruent to zero. `verify_sum10` reports that situation rather
  than hiding it.
- **It is a word sum, not a byte sum.** `(size_bits + 7) >> 3` bytes are read per
  step — 0x0102, not 0x01 + 0x02 — and the cursor advances by
  `size_bits >> 3`, so a trailing element with no room contributes zero
  (`0x10001790`–`0x1000179f`). The total wraps in 32 bits.
- **Byte order is a caller flag, not a property of the file.** `test bl, 2` at
  `0x100017b3` decides whether the read bytes are byte-swapped before being
  added; the store side tests the same bit of a different field at `0x1000188f`
  and `0x100018a3`. Bit set means native (little-endian) order.
- **Modes 1 and 2 are the same sum transformed, and the dispatcher says which
  is which.** `0x10001434` walks `eax` down from the index at struct+4: index 1
  goes to `0x100014bb` (`not eax` at `0x100014dc`, `inc eax` at `0x100014e0`) —
  that is **two's** complement, `~sum + 1`; index 2 goes to `0x1000148b`
  (`not dword ptr [ebp-4]` at `0x100014a6`) — **one's** complement, `~sum`.
  Index 0 falls through to the plain sum at `0x100014f1`. The transform order in
  `calculate_sum10` had these two swapped until this round; it is now the DLL's
  order and the test names both VAs.
- **Only 8/16/32-bit fields are stored.** `cmp edi, 0x20` / `jne` at
  `0x1000188a`–`0x100018c7` returns `S_OK` **without writing anything** for any
  other width, which is why `verify_sum10` answers `ok=None` there instead of a
  silent pass.

`guzzionboard/tunerpro.py` now implements all of it: `calculate_sum10` takes the
byte order and the mode, and `verify_sum10` compares the result against the
stored field and says whether that field was inside the range.

### What the host side adds

`TunerPro.exe` resolves the plug-in by name, not by loading the DLL's own
registration. The loader at `0x506740` calls the `LoadLibrary` thunk
`[0x5cc234]`, stores the handle at `+0x208`, then resolves five exports through
`[0x5cc238]` and keeps each in its own slot:

| slot | export | name VA |
| --- | --- | --- |
| `+0x4D0` | `MMCSGetChecksumPluginInfo` | `0x5d73d8` |
| `+0x4D4` | `MMCSGetChecksumInfo` | `0x5d73c4` |
| `+0x4D8` | `MMCSCalculateChecksum` | `0x5d740c` |
| `+0x4DC` | `MMCSGetLastErrorMessage` | `0x5d73f4` |
| `+0x4E0` | `MMMH` | `0x5d7430` |

The fifth slot is not decorative: the host thunk at `0x506970` reads `+0x4E0`,
skips silently when the pointer is null, and otherwise calls
`MMMH(0x1388, host_services, 0)` (`push 0` / `push [esp+0xc]` / `push 0x1388` /
`call eax`, then `ret 0xc`). On the plug-in side `0x10001580` compares its first
argument against `0x1388`, stores the pointer at `0x10007450`, and — when it is
non-null — calls the pointer's first function with a `0x1C`-byte descriptor.
`MMCSCalculateChecksum` then tests that global at `0x10001420` and returns
`0x80004001` (E_NOTIMPL) while it is still zero. So **the handshake is a
precondition for every checksum**, and the "wrong struct size" answer
(`0x80070666`) is a different failure from the "not initialised" one.

It then requires all four `MMCS*` pointers to be present (`0x5067ea`–`0x50680d`)
and asks each candidate for its `0x2C4` plug-in descriptor (`+0x4D0`). The
comparison at `0x5068b4`–`0x5068d2` is narrower than an earlier note claimed: it
sets `esi = 0xC` and compares dwords while `esi` stays non-negative, which is
**four** dwords starting at both buffers' `+8`. Since `+8` is where
`MMCSGetChecksumPluginInfo` writes its 16-byte GUID (see below), the match is a
**GUID comparison**, not a 12-dword one — a definition is bound to a plug-in by
`pluginmoduleid`, which is why an unknown id cannot fall back to the wrong
calculator.

The stock plug-in's `MMCSGetChecksumPluginInfo` (`0x10001010`) fills, after
checking `[0] == 0x2C4`: `+4 = 1` (interface version), `+8` = the 16-byte GUID
via `UuidFromStringA("910A3CF2-FCBB-4CC0-B3F6-1F0D724E7607")`, `+0x18 = 3` (its
calculator count), and then the identity strings (`1.0.0`, author, product and
description).

It also settles the `TPCreatePlugin`/`TPReleasePlugin` factory: both names are
resolved with the `GetProcAddress` thunk at `[0x5cc238]` in `TunerPro.exe`
(`0x4e3c76`/`0x4e3c7e`), `TPCreatePlugin` is called with no arguments, and its
object is kept at host context `+0x214` with the release pointer at `+0x210` —
the same shape `inspect_pe_exports` recognises as `has_tp_factory_abi`.

### The `<XDFCHECKSUM>` schema, as the host parses it

The strings the reader compares against sit contiguously at `0x5e5760`:
`XDFCHECKSUM`, a zero GUID, `filename`, `pluginmoduleid`, `REGION`, `dataend`,
`datastart`, `storesizebits`, `datasizebits`, another zero GUID,
`calculationmethod`, `storeaddress`, and then the stock plug-in's GUID
`910A3CF2-FCBB-4CC0-B3F6-1F0D724E7607` as the default module id. Two consequences
worth stating plainly:

- The default checksum module for a definition that names none is the stock
  plug-in, which is exactly the DLL read above.
- There is **no endianness attribute** in the element. The byte order the
  calculator receives therefore comes from a flag the host supplies, and which
  XDF construct feeds that flag is not established here. A definition cannot
  state its own byte order in words, which is why `verify_sum10` makes the
  caller pass it explicitly instead of inferring it from a file.

## Unknowns, stated

- What TunerPro itself does with an item that declares no `mmedaddress`
  (round 3 refuses to invent `0x0`).
- What `<XDFTABLE flags="0x30">` means.
- ~~Which float bit TunerPro reads as the float marker.~~ Closed as "neither":
  `0x10000` is never tested in either binary and the `0x08` tests are
  compiler-library code, so 6.0.540 implements neither convention (§13).
- Whether TunerPro prefers the axis' own breakpoints or the linked legend on
  a dual-source axis (§2). We chose the axis and now say so in the payload;
  this is the one place where a deliberate divergence from an oracle exists.
- Which XDF construct supplies the checksum calculator's byte-order flag. The
  arithmetic is settled (§12) and the flag's meaning is settled, but the
  `<XDFCHECKSUM>` element carries no endianness attribute, so where the host
  gets the bit is still unknown. `verify_sum10` therefore requires the caller to
  state it.
- How the host fills the calculation flags word (`+0x2C`) beyond the byte-order
  bit: whether any other bit is defined is not established.
- ~~What a `1.90`-or-newer definition adds.~~ Closed as "nothing above 1.80":
  every version branch in the engine is a legacy fixup and the ceiling is a
  hard refusal above 1.9 (§13).

## 13. The XDF engine is in `XDFEditor.dll`, and it has a version ceiling

§12 was read out of the checksum plug-in and the host. This section is about the
definition format itself, and it starts with a correction: **the XDF reader is
not in `TunerPro.exe`.** `XDFEditor.dll` (937,984 bytes, base `0x10000000`,
`.text` `0x10001000`–`0x100b04fd`) carries every element name (`XDFFORMAT`
`0x100c4cf8`, `EMBEDDEDDATA` `0x100c52dc`, `embedinfo` `0x100c5514`,
`XDFCHECKSUM` `0x100c56a0`, `XDFTABLE` `0x100c581c`) and the whole C++ object
model as RTTI: `MMXDFBaseObject`, `MMXDFScalar`, `MMXDFHeader`, `MMXDFPatch`,
`MMXDFFlag`, `MMXDFFunction`, `MMXDFChecksum`, `MMXDFTable`. `TunerPro.exe` has
solitary *writer* references to the same names (one push each at `0x5b59e0`
onward), which is what earlier rounds were sampling.

The reader is name-driven after all, but by **wide** copies: the narrow name
strings in either binary are writer-only (one push each), while `XDFEditor.dll`
also carries UTF-16 versions of the same names — `mmedaddress` `0x100c5a8c`,
`mmedtypeflags` `0x100c5a10`, `EMBEDDEDDATA` four times, `XDFCHECKSUM` three,
`XDFTABLE` three, `calculationmethod` `0x100c604c`, `storeaddress` `0x100c6030`,
`embedinfo` `0x100c667c` — each referenced once, from the parse path. An earlier
round recorded "no literal-name reader anywhere" on the strength of a
narrow-string scan; that was wrong, and the correction is the reason this
section exists.

The plumbing: `0x100a4d40` looks an attribute up by scanning the map at
document+0x954..0x958 with the wide `strcmp` at `[0x100b1594]`; `0x100a4c80`
tests for presence; `0x10030000` parses the text as hex or decimal;
`[0x100b1464]` is `atof`.

### The item reader, and the missing-address answer (Q5)

`0x100a4460(node, item+0x260)` reads `<EMBEDDEDDATA>`:

| attribute | stored at | if absent |
| --- | --- | --- |
| `mmedtypeflags` | +0x00 | getter fails, store skipped (`0x100a449b`) |
| `mmedaddress` | +0x04 | getter fails, store skipped (`0x100a44c0`) |
| `mmedelementsizebits` | +0x08 | getter fails, store skipped |

There is **no error path** for an absent address: no HRESULT, no message, no
default written at parse time. The field keeps whatever the item's constructor
left, and the writer omits the attribute again when the value is zero. So
TunerPro neither refuses such an item nor distinguishes "absent" from "zero" —
absence and zero are the same state both ways. GuzzionBoard's refusal to invent
`0x0` is therefore stricter than TunerPro, and the writer evidence says the
strictness is aimed at the right thing: an address of zero is not something the
tool ever writes, so a definition that lacks one is genuinely ambiguous.

### The checksum reader (Q2)

`0x100a2dc2` onward stores, on the checksum object:

| attribute | offset | note |
| --- | --- | --- |
| `storesizebits` | +0x45C | via `0x10030000` |
| `storeaddress` | +0x454 | via `0x10030000` |
| `calculationmethod` | +0x460 | via `0x10030000`, **no range check** |
| `REGION` | +0x234 (16-byte GUID) | `UuidFromStringW` `[0x100b11ec]` |
| `pluginmoduleid` | +0x244 (0x104 wide chars) | wide copy |

`calculationmethod` is parsed as an integer and stored verbatim; nothing in the
reader rejects 3 or 99. The value only meets a bound when the plug-in receives
it as the calculator index and answers `0x80070585` for anything above its own
list (three entries in the stock `TPChecksumPlugin.dll`, §12). The writer
formats the very same +0x460 back out, which is a useful cross-check: the two
binaries agree on the object layout rather than each keeping its own.

### The axis link (Q6)

`embedinfo` (`0x100a1833`) reads its `type` and one more integer and stores them
at **+0x5EC** and **+0x5F4** on the table object, choosing the slot by which
axis carries it (`movsx` of the item's `'x'`/`'y'` tag at `[esi+0x1c]`,
`0x100a18a4`–`0x100a18d9`). Parsing therefore keeps an axis' own
`<EMBEDDEDDATA>` and its legend link **side by side**; nothing is overwritten at
load time. Which of the two the display or the maths prefers is decided further
down the pipeline, so the documented divergence (GuzziOnBoard prefers the axis)
remains a stated divergence rather than a confirmed match — but this does
establish that the file format itself does not rank them.

### Q7 — the version ceiling — closed

`0x100a4800` is the header loader:

1. the root tag must equal `XDFFORMAT` (`0x100c5918`, wide; compared at
   `0x100a482d` through `[0x100b1594]`);
2. `version` (`0x100c5984`, wide) is read into a buffer by the attribute getter
   `0x100a4d40` and converted to a float by `[0x100b1464]` (`atof`);
3. the float is stored at **document+0x38** (`0x100a488a`);
4. `comiss xmm0, [0x100c7db8]` at `0x100a4883`, where the constant is **1.9f**;
   `jbe 0x100a48b8` accepts, setting **document+0x34 = 1** (`0x100a48b8`);
5. anything greater takes the error path: `push "XDF was created with newer
   version of the software."` (`0x100c5994`), `push 0x80004005`, and a call
   through the object's vtable `+0x24` (`0x100a4895`–`0x100a489f`).

So a definition at `1.90` loads and one above it does not load at all — the
engine refuses, it does not warn and continue. `guzzionboard/tunerpro.py` now
exposes the rule as `xdf_version_supported()` (`<=`, because the branch is
`jbe`), with `XDF_FORMAT_VERSION_LIMIT` and `XDF_VERSION_GATE`.

The other side of Q7 — *which fields does a newer definition add* — resolves to
"none that the reader branches on". Every version comparison in the image is a
**legacy** fixup for older files: 1.5 at `0x10049e61` and `0x1006b438`, 1.6 at
`0x100a368a`, and 1.2 at `0x100a0d0e`, `0x100a0fa9`, `0x100a1fa6`, `0x100a2bae`
(the 1.2 sites normalise type-flag bits for files older than the bit's
introduction — see Q4 below). There is no branch that adds a field above 1.80,
which is consistent with the audit's "warn and ignore" being harmless: this
engine has nothing above 1.80 to ignore, and it stops accepting at 1.9.

### Q4 — the float bit — closed as far as it can be

The writer at `0x57d990` (`TunerPro.exe`; mirrored at `0x10094e60` in the DLL)
emits `EMBEDDEDDATA`:

| attribute | source | format | omitted when |
| --- | --- | --- | --- |
| `mmedtypeflags` | +0x00 | `0x%.2X` | zero |
| `mmedaddress` | +0x04 | `0x%.2X` | zero |
| `mmedelementsizebits` | +0x08 | int | never |
| `mmedstartbit` | +0x0C | int | zero |
| `mmedrowcount` | +0x10 | int | zero |
| `mmedcolcount` | +0x14 | int | one |
| `mmedmajorstridebits` | +0x18 | int | never |
| `mmedminorstridebits` | +0x1C | int | never |

`mmedtypeflags` is `[edi]` — the object's stored dword — formatted and written;
when it is zero the attribute is not written at all (`test eax,eax; je`
at `0x57d9cc`). There is **no mask constant** anywhere on that path, so the
writer cannot introduce `0x08` or `0x10000` into a file: a definition gets back
exactly the bits it declared. That settles the question as asked (the reader's
*interpretation* of the bits is a different question, and the library cannot
answer it either, because not one bundled item declares either candidate bit).

The legacy fixups are the only place the engine touches type-flag bits itself,
and they only do it for files older than 1.2: `0x100a1fb0`–`0x100a1fdb`
reconstructs bits 0x02, 0x01 and 0x04 from a related field (the `index`
attribute) for those files, and `0x100a0d1a` does the same for a scalar. Bits
0x01 and 0x02 therefore have a defined role in the engine's own bookkeeping;
nothing in the image attaches a meaning to 0x08 or 0x10000.

### Q5 — an item with no `mmedaddress` — writer side closed, reader side open

The same writer table answers half of it: TunerPro never writes
`mmedaddress="0x00"`. A zero address is written as an **absent attribute**
(`0x57d9f6`–`0x57da23`), so absence and zero are the same state as far as the
file is concerned, and the library's items that carry no address are exactly
that state. What the *reader* does when it meets such an item still cannot be
stated: the load path does not name the attribute anywhere (see the negative
above), so this needs the table/hash dispatch found first. GuzzionBoard keeps
refusing to invent `0x0`, and the writer evidence says that is the right shape
of refusal — an absent address is meaningful, not a formality.

### Q2 and Q3 and Q6 — where they now stand

- **Q2.** `<XDFCHECKSUM>` is serialised at `0x5b59e0` in the order `flags`,
  `REGION` (a child), `filename`, `pluginmoduleid`, `dataend`, `datastart`,
  `storesizebits`, `datasizebits`, `calculationmethod`, `storeaddress`; `flags`
  is `0x%X` of a stored dword and is likewise omitted when zero. The element is
  the *definition* side of the plug-in contract in §12: `calculationmethod` is
  the calculator index the host passes at struct+4, which is why the stock
  plug-in rejects anything above 2 with `0x80070585` and why the library's one
  declaration uses `0`. The reader does **not** range-check it: `0x100a2e0e`
  stores whatever integer the attribute holds at +0x460, and the bound is
  enforced only by the plug-in when it receives the index.
- **Q3.** Unchanged in substance, but the anchor set moved: the `XDFTABLE` parse
  push is `0x1009eb19` in the DLL, and the whole-image sweep for `[reg+0x234]`
  traffic returns 143 hits spread across unrelated classes, so an offset-based
  sweep cannot settle it. A consumer, if one exists, has to be found from the
  table object's own methods (`MMXDFTable` RTTI at `0x100d3874`).
- **Q6 — the linked-legend population is much larger than the audit's warning
  count suggests.** Structural census of the 128 bundled definitions (13344
  `<XDFAXIS>` elements, counted from the files rather than from the parser):
  **3218 carry an `<embedinfo>` link** — 2926 of `type="3"` and 292 of
  `type="1"` — 5014 mention an `mmedaddress` somewhere in the block, and **no
  axis nests an `<XDFTABLE>`**. The audit's "180 axes / 106 same-bytes / 74
  elsewhere" split in `docs/XDF_LIBRARY.md` is a *different, narrower*
  computation: it counts only axes the parser can resolve to a usable legend
  (own address present, link's `linkobjid` found, data length usable). Both
  numbers are right; they answer different questions.

  What that means for the divergence: the format offers a second source for
  3218 axes, and TunerPro keeps that link *beside* the axis' own
  `<EMBEDDEDDATA>` rather than replacing it (round 11: table+0x5EC type,
  +0x5F4 value, keyed by the axis tag). Which source the UI displays is still
  unproven — the link's read-side consumer has not been located — so Q6 stays
  **partial**. The parser's choice (prefer the axis' own bytes, report the
  ignored legend) is unchanged, and if TunerPro does prefer the link then the
  divergence is wider than the 74-warning figure implies; that is now stated
  instead of implied.
- **Q2 — closed, with a retraction.** The value set is not a fixed enum: a
  plug-in advertises how many calculators it has (`MMCSGetChecksumPluginInfo`
  `+0x18`, three in the stock DLL) and `calculationmethod` is the index into
  that list, passed to `MMCSCalculateChecksum` at struct+4. The reader stores it
  verbatim (`0x100a2e0e`), the plug-in rejects an out-of-range index with
  `0x80070585`, and the library declares `0x0` only. An earlier revision of
  these notes described the index as "detect-only / calculate /
  calculate+confirm / debug"; **that list was invented**. A keyword sweep of
  `TunerPro.exe`, `XDFEditor.dll` and all eleven MTX plug-ins finds no such
  strings — the matches were substrings of `ability` and `tHead` — and the
  `FOUND`/`CALC.` columns of the debug log are column headers, not modes.
  Retracted in `_reference/EXE-RE-REPORT.md` §3 and in the prompt doc.
- **Q4 — closed, and the answer is "the engine has no float bit".** The writer
  emits `mmedtypeflags` verbatim (§13), so it invents nothing. On the read side,
  a sweep of both binaries for immediate tests of the two candidate bits finds
  `0x10000` **nowhere at all**, and the 56 `0x08` sites are the same
  compiler-library code at the same offsets in both images (they sit in
  `test ecx,ecx` chains, i.e. stream/codecvt internals), not item logic. Nothing
  ties either bit to a float conversion, a formatting choice or an error path.
  So `0x08` and `0x10000` are conventions of other tools (MxT, xdfbinext,
  romHEX14), not of 6.0.540; GuzzionBoard keeps refusing `0x08` loudly rather
  than inventing support for a bit the engine ignores.
- **Q3 — closed as a scoped negative.** The `flags` attribute of an item is read
  at fourteen sites in `XDFEditor.dll` (the table branch at `0x100a0bfa`, which
  parses it with `0x10030000` and keeps it in a local) and is transported to the
  object and back out by the writer. A full `.text` sweep of the DLL for
  `test al,0x10` / `test al,0x30` / `and reg,0x10|0x30` / `test reg,0x10|0x30` /
  `bt reg,4|5` finds no such test anywhere, and the corresponding sweep of
  `TunerPro.exe` finds only two `test al,0x10` sites in the XDF region — a
  file-attribute directory bit (`[0x5cc220]` returning −1, `0x5735b2`) and a
  caller-supplied draw-mode word (`[ebp+0x20]`, `0x58d05b`) — neither of which is
  the item's flags. So neither binary interprets bits 4 or 5 during load, save
  or that draw path.

  Scope, stated plainly: this is an instruction-pattern sweep, not a data-flow
  proof. A consumer that tests those bits without an immediate mask — a lookup
  table, a shift, or a comparison against 0x30 as a whole value — would not have
  been caught. What the sweep does support is the current behaviour: the census
  values (`0x0` ×3040, `0x30` ×1349, `0x10` ×7) are round-tripped uninterpreted
  by everything found so far, and the parser's "ignore and say so" is the right
  default rather than a stopgap.

- **Q6.** `embedinfo` is parsed at `0x1009bb66` (DLL) and stored on the table at
  +0x5EC/+0x5F4 per axis, beside the axis' own `<EMBEDDEDDATA>` rather than
  replacing it. The preference between the two is a later, UI-side decision that
  this path does not make. GuzzionBoard's divergence (prefer the axis) stays a
  stated divergence, not a confirmed match.
