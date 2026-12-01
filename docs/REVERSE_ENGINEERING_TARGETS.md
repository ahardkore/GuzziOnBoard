# Reverse engineering: what is left, and what each target would unlock

Measured 2026-12-01 against the 128 bundled definitions, the nine checksum
families in `guzzionboard/ecu_image_checksums.py` and the code at `b5de0f4`.
This document answers one question: **is there anything left to reverse
engineer that would actually make GuzziOnBoard a better tuning tool, and what
would each thing cost?**

It is deliberately not a wish list. Each target below says what we already
hold, what is missing, and whether the missing part can be obtained at all.

## The short answer

- **The XDF format surface is exhausted.** Rounds 4-6 read it against four
  independent consumers and against the library; what remains is the meaning of
  `<XDFTABLE flags>`, which the library never varies in a way that would expose
  it ([TunerPro XDF gaps](TUNERPRO_GAPS.md), §6).
- **The tools are exhausted.** The four oracles we surveyed gave what they had.
  None of them implements a Magneti Marelli calibration checksum, so no amount
  of reading them produces one.
- **The write protocol is closed, and stays closed.** GuzziDiag Writer owns it.
  This app prepares a file; it does not flash.
- **One thing is both achievable and valuable**: the calibration checksum for
  7SM (and then 5AM and MIU G3). The geometry is already sitting in our own
  definitions - nobody has used it. The algorithm needs one stock read, which
  the repository will never contain and the user always can.

The difference the checksum makes is precise. Today the app can stage edits,
quantise them, diff them, build a modified image and hash it. It cannot tell
you whether that image's checksum field is still correct, so it cannot refuse
one that is not. Every Guzzi family is in that position.

## What each asset can still produce

| Asset | Where | Can still yield | Verdict |
| --- | --- | --- | --- |
| XDF parser, validator, applier, differ | `guzzionboard/maps.py` (3,225 lines) | Format facts: none new. Coverage facts: yes, cheaply | **Exhausted** for format work; keep it as the measuring instrument |
| Bundled definition library | `guzzionboard/xdfs/` (128 files, 4,430 tables) | Address geometry of anything a definition names, including checksums | **Under-used.** See the 7SM finding below |
| Log-to-correction analysis | `guzzionboard/map_analysis.py` | Correction proposals from a ride log | Working; the input is a log, not a reverse-engineering artefact |
| Checksum verify/repair workbench | `guzzionboard/ecu_image_checksums.py`, 9 families | Recognition and repair for Bosch, Keihin, Dell'Orto, Continental, Yamaha, Italjet | **Working, and covers zero Guzzi families** |
| Checksum plugin contract | `guzzionboard/checksums.py`, [plugins](CHECKSUM_PLUGINS.md) | Any algorithm a user supplies, process-isolated and fingerprinted | **The current unlock path**, and it needs no code from us |
| Image identity | `guzzionboard/firmware.py` | Size, sums, magic, hardware strings, timestamps | Working; identifies, never validates |
| Protocol layer | `guzzionboard/protocol/` (17 modules) | Frame behaviour already documented per family | Closed upstream; no further RE without hardware |
| Definition oracles | RomRaider, xdfbinext, MxT, romHEX14 | Format semantics | **Exhausted** ([survey](TUNERPRO_GAPS.md)) |

## Guzzi coverage, measured

| Measure | Value |
| --- | --- |
| Bundled definitions / tables, whole library | 128 / 4,430 |
| Moto Guzzi definitions / tables | 24 / 1,244 |
| Aprilia definitions / tables (same ECU families) | 18 / 961 |
| Unsupported items across the Guzzi definitions | 15 |
| Guzzi families with a definition | 15M, 15RC, 16M, P7, P8, 5AM, 7SM, MIU G3 |
| Definitions declaring an `<XDFCHECKSUM>` region | **1 of 128** - a Honda CBR1000RR |
| Guzzi or Aprilia definitions declaring one | **0 of 42** |

That last row is the important one. The checksum route in this app is driven by
`<XDFCHECKSUM>` regions, and no Guzzi or Aprilia definition declares one. So
for these families the workbench is not merely unimplemented, it has no
geometry to act on.

## The 7SM finding

Five definitions in the whole Guzzi-plus-Aprilia set name a checksum at all.
Four of them are the ones below; the fifth is a 5AM EEPROM definition whose two
"checksum" constants are EEPROM integrity values, not calibration checksums.

| Definition | Item | Address | Size |
| --- | --- | --- | --- |
| `7SM_MotoGuzzi_V85TT_7621XXxx_V1.07.xdf` | Complete BIN checksum | `0x8FF9A` | 16 bit |
| ...same file | ...checksum complement | `0x8FF9C` | 16 bit |
| ...same file | Hardware checksum | `0x8FF9E` | 16 bit |
| ...same file | ...checksum complement | `0x8FFA0` | 16 bit |
| ...same file | Checksum (unknown device) | `0x8FFE2` | 16 bit |
| ...same file | ...checksum complement | `0x8FFE4` | 16 bit |
| `7SM_RSV4_1037AH01_V1.03.xdf` | Complete Map Checksum (a table) | `0x8FF9A` | 16 bit |

Two things make this worth more than the addresses:

1. **The complement rule is stated in the definition text**, three times:
   "addition of both must add up to FFFFh". That is the `cs ^ ~cs` invariant
   [the derivation method](CHECKSUM_AND_DECODER_EVIDENCE.md) looks for, handed
   to us for free, at three offsets.
2. **The address is corroborated across brands.** A Moto Guzzi definition and
   an Aprilia definition independently place the family's main checksum at
   `0x8FF9A`. Two authors, one answer.

What is still missing is the *covered range and the sum definition* - whether
`0x8FF9A` is a byte sum, a 16-bit word sum, big- or little-endian, over the
whole image or up to the record. That is four to eight candidate algorithms,
not an open-ended search, and the complement word at `0x8FF9C` makes each
candidate self-checking.

The build path now says this out loud. `XdfFile.checksum_declarations()` reads
the titles, pairs each complement by address (one element width later, nearest
preceding record), and the plan carries the result. When no provider is
selected, the warning names the records and says the built image's value was
not recomputed - instead of the old blanket "no XDF calibration checksum was
declared", which was true of the *regions* and wrong about the file. The
preview dialog shows the same list before the operator accepts a plan, so this
is the first Guzzi message in the app that points at a checksum address.

**The 5AM "checksum" is a false lead.** `5AM_GuzziDiag_One_Lambda_V1.41.xdf`
has a constant titled `47 F B0 Guess Map Checksum` at `0x47FB0`, 16-bit. Its
own description reads "compare value for word_D5E0, Only used if Flag_481A2 =
0". It is a value the ECU compares against a RAM word, not a checksum over the
image, and the author's own title calls it a guess. Do not spend a round on it.

## What is left, ranked by evidence needed

### 1. The 7SM checksum algorithm - needs one file the user already has

**Have:** three record offsets with their complements, one cross-brand
corroboration, and a self-check rule.
**Missing:** one stock 7SM read, and a second image accepted by the ECU to
confirm against - [one artefact never confirms](CHECKSUM_AND_DECODER_EVIDENCE.md).
**Unlocks:** verifying a built image before it goes to Writer; refusing a stale
checksum with a named reason instead of silence; and, after the second
artefact, repair - which is the first time this app could produce a
checksum-complete Guzzi image on its own.
**Cost:** hours, not weeks, once the file exists. Implement as a verifier
first, with `ALGORITHM_METADATA` stating what was confirmed and against what.
**Verdict: the only high-value target left. Do it when a read is on the table.**

### 2. The same for 5AM and MIU G3 - needs two files and a search

**Have:** nothing. No definition in either family names a checksum, and their
images have no known record geometry.
**Missing:** two images per family (stock, plus one the ECU accepts with known
edits), and a scan for the complement pair - the generalised form of the 7SM
work.
**Unlocks:** the same as above, for the largest families in the library
(5AM: 32 definitions; MIU G3: 18).
**Verdict: worth starting only after the 7SM case proves the method.**

### 3. Definitions for hardware we cannot name - needs a read to even start

Guzzi hardware after the 7SM/MIU era is not in the library; nothing in the
repository identifies it, and public documentation for it does not exist in the
form we could use. A read is needed before there is even a question to ask.
**Verdict: blocked. No code, no doc, no speculation.**

### 4. The write protocol internals - closed, and out of scope

GuzziDiag Writer is the write path by design. Its sequencing is not documented
and is not ours to reproduce. **Verdict: not a target.**

## What no amount of reverse engineering will unlock

- **Keyed or signed images.** Without the key or the signer, a signature cannot
  be derived from examples. This is a wall, not a backlog item.
- **J2534, Ducati-exclusive tooling, MCP servers.** Excluded by scope, not by
  difficulty.
- **"There must be a flag that unlocks it."** There is not one to check with a
  GuzziDiag + Lonelec cable, and a definition's flag is a calibration bit, not
  a permission.
- **Flashing from this app.** The app builds files. That is deliberate.

## If you want to spend an evening on it

1. Read the ECU with GuzziDiag and keep the file. That file stays on your disk;
   nothing here needs to be uploaded.
2. Read the 16-bit word at `0x8FF9A` and its complement at `0x8FF9C`. If they
   do not sum to `0xFFFF`, the read or the address hypothesis is wrong - stop
   there rather than fitting an algorithm to it.
3. Try, in order: byte sum, 16-bit word sum big-endian, 16-bit word sum
   little-endian, each over the image up to the record and over the image
   excluding the three records. Require the result to equal the stored value
   *and* the complement word.
4. A single match is a candidate, not an algorithm. Confirm it on a second
   image for the same software: the same rule must reproduce that file's
   stored value from that file's contents.
5. Only then is it worth writing `verify_*`/`repair_*` in
   `guzzionboard/ecu_image_checksums.py`, and only as a verifier until the
   second artefact is recorded in the module's caveat text.

The manual steps above are what a tool would automate. Building the tool before
a file exists would produce a feature nobody can run.

## Where this document is checked

`tests/test_rea_evidence.py` pins the measurements the argument rests on: the
library declares no Guzzi or Aprilia checksum region (exactly one region
exists, on a Honda), five definitions name a checksum at all, the 7SM V85 TT
definition declares its three records and three complements at the addresses
quoted here, and the 5AM "guess" is a compare value. `tests/test_maps.py`
pins the pairing and the audit text; `tests/test_tuning.py` pins the build
caveat. If any of them stops being true, the matching test fails and this
document needs revisiting.
