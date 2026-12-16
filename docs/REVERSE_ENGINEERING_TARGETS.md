# Reverse engineering: what is left, and what each target would unlock

Measured 2026-12-01 against the 128 bundled definitions, the nine checksum
families in `guzzionboard/ecu_image_checksums.py` and the code at `a8c36b5`,
then revised the same day after reviewing
[REA](https://github.com/morluto/rea) (see [REA, reviewed](#rea-reviewed)).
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
- **The write protocol is closed source, which is not the same thing as
  unanalysable.** GuzziDiag Writer owns it and this app still prepares a file
  rather than flashing. But three closed binaries - the reader, the Writer and
  TunerPro - are now reachable with [REA](#rea-reviewed), and one of them
  answers the question everything else waits on.
- **One thing is both achievable and valuable**: the calibration checksum for
  7SM (and then 5AM and MIU G3). The geometry is already sitting in our own
  definitions - nobody has used it. The algorithm needed one stock read; the
  owner has since added the one accepted image to the tree (`f9aec2a`,
  `guzzionboard/xdfs/moto_guzzi/hw310-6404DB51-2016Tuono-stock.bin`), the
  single exception to this repository's standing no-ECU-images rule
  (`.gitignore` bans `*.bin`).

The difference the checksum makes is precise. Today the app can stage edits,
quantise them, diff them, build a modified image and hash it. It cannot tell
you whether that image's checksum field is still correct, so it cannot refuse
one that is not. Every Guzzi family is in that position.

## REA, reviewed

[REA](https://github.com/morluto/rea) (MIT, `main` read 2026-12-01) is an agent
toolkit for exactly the kind of target this project kept hitting and then
declaring out of reach: "reverse engineer anything with agents, from app
behavior down to native binaries". It ships six skills. Five of them are about
maintaining REA itself, and one is the capability router. Read as advice for
*this* repository, that distribution matters:

| Skill | What it prescribes | Use for GuzziOnBoard | Verdict |
| --- | --- | --- | --- |
| `reverse-engineer-anything` | Route a target by kind - native PE/ELF, managed, Electron/JS, packaged, firmware, Android, browser - to a provider, and keep Evidence, coverage and unknowns attached | The only one that changes our options: it covers the closed binaries and the calibration images | **Adopt the routes, not the tooling** (see below) |
| `rea-tool-design` | Boundaries, input shape, Evidence semantics, refusal/recovery for *REA's own* MCP/CLI contracts | Nothing here is an MCP tool; but its rule - a refusal must carry its remediation, and a contract must state its prerequisite - is the rule our `TunerError`s already try to follow | **Read for the principle, not applicable as a workflow** |
| `rea-ci-tests-audit` | Establish an executed baseline, prove a test actually catches a regression by perturbing the code in an isolated copy, prune cost without losing the gate | Borrowable: our 1,900-test suite has never been mutation-checked, and several tests pin text rather than behaviour | **Applicable as an audit, later** |
| `rea-analysis-optimization` | Find the earliest unnecessary work, add a cache only when its removed work is named, measure a completed task before and after | Our `load_bundled_xdfs()` costs ~0.9 s and `validate_definition()` over the library ~7.5 s, both in tests | **Applicable, low value** |
| `rea-bug-fix` | Reproduce, fix at the owner, prove with the failing case first | Ordinary discipline; nothing REA-specific | **No action** |
| `rea-changelog-update` | Keep a changelog honest about what changed and why | Our `CHANGELOG.md` already follows Keep a Changelog with prose entries | **No action** |

The routing skill is the useful half. Its relevant lanes for this project are
native (a PE in front of a decompiler), artifact inspection (PE headers,
imports, Authenticode, overlay - no engine needed) and runtime observation
(debugger, Frida, process capture). Its own guidance is to skip REA when the
question is answerable from source, which is why it does not apply to
`guzzionboard/` - all of that is ours to read.

### What this changes

Before this review, the write protocol was recorded here as "closed, and out of
scope". Closed source is not the same as unanalysable, and the difference is
the whole of the new §0. Three closed binaries are now targets:

- **TunerPro RT** - settles `<XDFTABLE flags>`, the `<XDFCHECKSUM>`
  `calculationmethod` values and the plugin module ABI. Costs nothing to
  attempt, involves no motorcycle and no write path, and every definition in
  the library is affected by the answer.
- **GuzziDiag Writer** - whether it recomputes the calibration checksum, and
  the write sequence it uses.
- **GuzziDiag (reader)** - the framing we currently infer per family. **Done:
  per-family bring-up with addresses is in PROTOCOL_NOTES §4 and pinned to the
  binaries by `tests/test_protocol_notes_reader_evidence.py`.**

### What this does not change, and what I could not run

Nothing in REA was executed for this document. Checked, not assumed:

| Check | Result |
| --- | --- |
| `npx -y rea-agents@latest` | Refuses to start: it requires Node `>=22.23.4`, this sandbox has 22.22.3 |
| `java`, `ghidra`, `ida`, `jadx`, `binwalk`, `unblob`, `gdb`, `lldb` | None installed, so no native engine and no debugger route |
| GuzziDiag or TunerPro binaries in the repository | None; nothing in the tree is a PE |
| Reachable hosts | GitHub, npm and PyPI only - the vendors' own download pages are not reachable from here |

So the honest position is: **REA is a real door, and it is not in this room.**
The binary has to be on a machine that also has an engine, which means the
owner's machine, by that owner's decision. That is a consent and licence
question before it is a technical one - GuzziDiag is closed freeware and
TunerPro is closed, and neither ships terms that grant reverse-engineering
rights. This document records the option and its price; it does not decide it,
and nothing in this repository should ship a claim that depends on it until the
operative facts have been re-derived and written down here.

The part of REA we can use without any of that is its discipline: name the
evidence, name the coverage, and leave the unobserved labelled unobserved -
which is what the rest of this document already tries to do.

## What each asset can still produce

| Asset | Where | Can still yield | Verdict |
| --- | --- | --- | --- |
| XDF parser, validator, applier, differ | `guzzionboard/maps.py` (3,225 lines) | Format facts: none new. Coverage facts: yes, cheaply | **Exhausted** for format work; keep it as the measuring instrument |
| Bundled definition library | `guzzionboard/xdfs/` (130 files, 4,461 tables) | Address geometry of anything a definition names, including checksums | **Under-used.** See the 7SM finding below |
| Log-to-correction analysis | `guzzionboard/map_analysis.py` | Correction proposals from a ride log | Working; the input is a log, not a reverse-engineering artefact |
| Checksum verify/repair workbench | `guzzionboard/ecu_image_checksums.py`, 22 verify/repair families + 1 verify-only + 3 report-only | Recognition and repair for Bosch, Keihin, Dell'Orto, Continental, Yamaha, Italjet, Delphi MT05.2 256 KiB XC164CS (`delphi_mt05_2`, 3-block BE16-word-sum / LE16-stored, cal-only `0x0AFFE` repair, 1 mapped firmware `ht007r1504`/`D000101` with 10 tables, verified on 4 real upstream read dumps — unflashed, [DELPHI_MT05_2_OFFLINE.md](DELPHI_MT05_2_OFFLINE.md)), Triumph Keihin TuneECU `.hex` (543/545 map IDs across 22 `eAddr` rows, incl. `0x30000` and `ValidMod` `chkMap`; `eAddr[25]` bundled-verified, 520 IDs synthetic-verified, [TRIUMPH_KEIHIN_HEX.md](TRIUMPH_KEIHIN_HEX.md)), KTM Keihin TuneECU `.hex` (37 `valid_mod=0` `mType` IDs, `hdr[0]=97`, synthetic-verified only, [KTM_KEIHIN_HEX.md](KTM_KEIHIN_HEX.md)), Sagem MC1000/MC2000 TuneECU `.hex` (100 `valid_mod=0` `mType` IDs, `hdr[0]=100`, synthetic-verified only, [SAGEM_TUNEECU_HEX.md](SAGEM_TUNEECU_HEX.md)), Benelli Walbro ECUA-1 TuneECU `.hex` (34 `valid_mod=0` `mType` IDs, `hdr[0]=104`, dual `u32le` trailer repair + reported `0x1FFFE` flash sum, synthetic-verified only, [WALBRO_ECUA_TUNEECU_HEX.md](WALBRO_ECUA_TUNEECU_HEX.md)), Suzuki Denso M32R 1 MiB (`0xFFFF8` sum-to-`0x5AA5`, 26 `DJ*SE*` IDs — 24 editable + 2 checksum-only, [SUZUKI_DENSO_M32R.md](SUZUKI_DENSO_M32R.md)), Suzuki Denso SH7052/SH7055 256 KiB (`0x3FFF8` sum-to-`0x5AA5`, Hayabusa Gen 1 `BB34BB51`/`BB34BB35` + GSX-R1000 K5/K6 `D47ASE02` editable, [SUZUKI_DENSO_SH.md](SUZUKI_DENSO_SH.md)), Suzuki Denso RH850 `R7F701201` 2 MiB (Field 1 CRC-16/CCITT-FALSE `@0x1FFAFE` + Field 3 `sum32le`/`sum32be` `@0x1FFEF8..0x1FFEFF`, `0x1FFED4` CVN untouched, all 8 Hayabusa Gen 3 `5JCZSJ00`/`10`/`20`/`30`/`40`/`A0`/`B0`/`NC0` + 4 GSX-R1000/R M7 `8J16ST*` editable, [SUZUKI_DENSO_RH850.md](SUZUKI_DENSO_RH850.md)), Yamaha Denso RH850 1 MiB padded (Aerox 155 VVA Connected `BBP-H594A-01` `3X30Y051` / `BBP-H594A-11` `3X30Y061`, read-only PBL zero-sum `@0x0FFFC` + app/full `sum32be == 0x5AA55AA5` `@0xBFBFC`, boot stamps `0xBF9F8`/`0xBF9FC`/`0xBFE00`, distinct from `yamaha_mt`, [YAMAHA_DENSO_RH850.md](YAMAHA_DENSO_RH850.md)), and Honda Shindengen ACG V850/RH850 256/384 KiB (`30400-*`: BeAT `K1A-N01`/`N11`/`N12`, PCX 150 `K97G-N01`/`N31`, Vario 125 `K60R-B71`; `sum32le[0..len) == 0`, unique LE32 slot anchor, `0x10004 == 0x00` gate, read-only bootloader, distinct from `honda_keihin`, [HONDA_SHINDENGEN.md](HONDA_SHINDENGEN.md)), and Harley-Davidson Delphi CAN/J1850 & Centurion `.ori` (`harley_delphi`, per-block `u16be` byte sum — two's-complement at `+0` for CAN/2005+ J1850 and positive `+sum8` at `+1` for early 2001–2004 J1850 MC68HC912 confirmed in CPU12 ROM `0xF62F..0xF66B`, 25/25 blocks across 9 external files, outer `BLK1` skips nested `BLK2`, `BLK0`/`BLK6` and early J1850 code/vectors read-only, bounded editor for CAN `cal_version` 617/621 (7 maps each), single-sample 2005+ J1850 `cal_version` 9/141 (7 maps) & 127 (5 maps; RPM-limit block excluded), and early J1850 `cal_version` 105 (`32772-01` / `BHB10503-000`, 7 maps), other CAN/J1850 checksum-only, privacy-safe `.ori` unpack/repack/extract-raw, [HARLEY_DELPHI_OFFLINE.md](HARLEY_DELPHI_OFFLINE.md)) — plus `yamaha_rl78` verify-only (`27,648` B / `0x6C00` RL78/F13 `R5F10PLH` header `u16le` sum `@0x0000` with duplicated `(n_3d, n_2d)` directory `@0x0022`, repair refused pending `0x6BFE` bootloader proof, [CHECKSUM_AND_DECODER_EVIDENCE.md](CHECKSUM_AND_DECODER_EVIDENCE.md) §2.16) and, since §0, the Guzzi families the writers gave us: 7SM and 15M/15RC/15P verify + repair, 5x, MIU G3 and MIU1 report-only | **Working; covers the Guzzi families §0 recovered** |
| Checksum plugin contract | `guzzionboard/checksums.py`, [plugins](CHECKSUM_PLUGINS.md) | Any algorithm a user supplies, process-isolated and fingerprinted | **The current unlock path**, and it needs no code from us |
| Image identity | `guzzionboard/firmware.py` | Size, sums, magic, hardware strings, timestamps | Working; identifies, never validates |
| Protocol layer | `guzzionboard/protocol/` (18 modules, excl. `__init__.py`) | Frame behaviour already documented per family | Closed upstream; no further RE without hardware |
| Definition oracles | RomRaider, xdfbinext, MxT, romHEX14 | Format semantics | **Exhausted** ([survey](TUNERPRO_GAPS.md)) |

## Guzzi coverage, measured

| Measure | Value |
| --- | --- |
| Bundled definitions / tables, whole library | 130 / 4,461 |
| Moto Guzzi definitions / tables | 24 / 1,244 |
| Aprilia definitions / tables (same ECU families) | 18 / 961 |
| Unsupported items across the Guzzi definitions | 15 |
| Guzzi families with a definition | 15M, 15RC, 16M, P7, P8, 5AM, 7SM, MIU G3 |
| Definitions declaring an `<XDFCHECKSUM>` region | **9 of 130** - Honda Keihin definitions |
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

### 0. Does GuzziDiag Writer recompute the checksum? — **ANSWERED: yes**

Status 2026-12-02: **answered, per family, by static analysis of the writers
this repository already vendors.** The full derivation, with every code
address, is in [the binary analysis](GUZZIDIAG_BINARY_ANALYSIS.md); the codec
is in `guzzionboard/ecu_image_checksums.py` and its checks are
`tests/test_marelli_checksums.py`.

| Writer | Rule | Recomputed before flashing |
| --- | --- | --- |
| IAW 7SM | LE 16-bit word sum over `0x6000`–`0x7FFF` **and** `0x18000`–`0xAFFFF`, minus one, at `0x8FF9A`, with `0xFFFF - sum` at `0x8FF9C` | yes |
| IAW 5AM / 59M / 5SM / 5DM | byte sum `0x4000`–`0x3FFFD` (0x40000-byte device) or `0x4000`–`0x4FFFD` (5AM) | yes, sent in the program frame |
| MIU G3 | byte sum `0x20000`–`0x7FFFF` | yes, sent in the program frame |
| IAW 15M / 15RC / 15P | BE 16-bit word sum over `[bound, 0x10000)`, where `bound` is the first non-FF byte in `0x1000`–`0x3FFF` stored `& 0xFF80` and summed `& 0xFF00` (`0x4000` fallback), compared against `0xBFFC`, correction rewritten at `0xBFFE` — settled by emulation, superseding the old `0x0000`–`0xBFFD` candidate | yes, and it prints "Checksum corrected" |

So the answer is "both", and the split matters: the two-place families have a
*stored* field to verify, while the program-frame families have only a
transmitted value, which is why `verify_image()` reports those and declines to
give them an `ok` verdict. The original two-way question is preserved below
because it is what the ranking was built on.

This is now the first question, and it only became a question because
[REA](#rea-reviewed) makes closed binaries readable. It has two possible
answers and they lead to opposite conclusions:

- **Writer recomputes the value when it writes.** Then our checksum gap is a
  *validation* gap: an image built here still flashes, we simply cannot tell
  the operator whether it is internally consistent before it goes. The 7SM
  derivation below drops from "the unlock" to "a nicety".
- **Writer writes the file as it finds it.** Then a file built here without a
  correct checksum is not flashable, and the checksum work is the difference
  between "stages edits" and "produces a tune" - and the plugin contract is
  today's only route.

**Have (updated):** the binaries, in `vendor/guzzidiag/tools/` — the earlier
"nothing in the tree is a PE" measurement was about the tracked source tree and
missed the vendor mirror, which carries 23 zips and `ManaTCU_V1.03.exe`. Also
have: an engine (`objdump`), and the answer above.
**Missing:** the binaries *in the sandbox that wrote
[the earlier review](#rea-reviewed)*, which is why the first pass stopped at
"REA is a real door and it is not in this room".
**Verdict: closed. This was the cheapest decisive fact available and it is now
recorded, per family, with addresses.**

#### What else those binaries hold

| Binary | Question it would settle | Where in the docs it is currently recorded as unknown |
| --- | --- | --- |
| GuzziDiag (reader) | The exact request/response framing we *infer* per family, and whether any family needs a step our protocol layer lacks | **Settled (static)** — [Protocol notes](PROTOCOL_NOTES.md) §4 "Reader-side bring-up": per-family connect/init/session addresses for all five readers, the recovered session request sequences (7SM `21 b0`/`10 85 07`/`83`/`27`/reads, security subfunction pairs `27 01`/`02` vs `27 09`/`0a`) plus the missing-steps list, pinned by `tests/test_protocol_notes_reader_evidence.py` |
| GuzziDiag Writer | The write sequence, erase/verify order, and whether the checksum is recomputed (§0) | **Settled (static)** — write sequencing recovered with addresses (§0 above; `docs/GUZZIDIAG_BINARY_ANALYSIS.md` §6) and the full session/write-phase graph assembled in `reports/marelli-security/7SM-session-graph.md` (scheduler `0x406aa6`, single call `0x406771`, erase/program wrappers, both status polls, early/late error paths); [7SM workflow](7SM_WORKFLOW.md) status paragraph corrected. Remaining: ECU-side acceptance only |
| TunerPro RT | `<XDFTABLE flags>` meaning, `<XDFCHECKSUM>` `calculationmethod` values, and the plugin module ABI our checksum provider contract imitates | [TunerPro XDF gaps](TUNERPRO_GAPS.md) §6, [checksum plugins](CHECKSUM_PLUGINS.md) |

The third is the one that costs nothing to attempt and cannot go wrong: it
settles a format question the whole library depends on, with no motorcycle and
no write path involved.

### 1. The 7SM checksum algorithm - confirmed against one stock read

**Have (updated):** the algorithm. `IAW7SMWriter V0.08` @ `0x405834`–`0x4059a4`
stamps a little-endian 16-bit word sum over `0x6000`–`0x7FFF` plus
`0x18000`–`0xAFFFF` (the gap `0x8000`–`0x17FFF` is skipped), decrements it by
one, and writes `sum` / `0xFFFF - sum` at `0x8FF9A` / `0x8FF9C`. The writer
zeroes both words first, so they never contribute to their own sum.
`verify_marelli_7sm` and `repair_marelli_7sm` implement it.

**Confirmed against one stock read:**
`guzzionboard/xdfs/moto_guzzi/hw310-6404DB51-2016Tuono-stock.bin` — a public
reader dump of a 2016 Tuono V4, HW310 ECU, software `6404DB51` (IAW 7SM in
Paul Daytona's official-map table), linked from the ApriliaForum
GuzziDiag-for-RSV4 thread
([t-282399 p-11](https://www.apriliaforum.com/forums/archive/index.php/t-282399-p-11.html)),
Google Drive id `1q2G6YMjo4mtQ2Na5NMmwCa10V7BjI2AT`, added to this repository
in `f9aec2a`. Size is exactly `0xB0000` (720,896 bytes); SHA-256
`680517fbe4aef526e938bb3e0c2671416d7a673d14f352beceec9f851425fe4a`.
`verify_marelli_7sm` returns `ok` on it: stored `0x8B00` at `0x8FF9A`,
complement `0x74FF` at `0x8FF9C` (the two words add to `0xFFFF`), and the LE16
word sum over `[0x6000,0x7FFF) + [0x18000,0xAFFFF)` with the record words
zeroed is `0x8B01` = stored + 1. The image reproduces its own stored value
from its own bytes, and the `cmp`-immediate range boundaries were not
falsified.

**Missing:** a *second* image. One artefact cannot exclude a coincidental fit
among the candidate range and offset variants, and the second read is what
rules out the alternatives to the `-1` -
[one artefact never confirms](CHECKSUM_AND_DECODER_EVIDENCE.md). The
ECU-accepted-image half of the original question also still stands: nothing
here has been flashed.

**Unlocks:** verifying a built image before it goes to Writer and refusing a
stale checksum with a named reason now rest on a reproduced real image, not
only on disassembly. Repair stays gated on the second artefact - that is the
first time this app could produce a checksum-complete Guzzi image on its own.

**Cost:** any other stock read; verification against it is seconds.

**Verdict: confirmed on one stock read; second read outstanding.**

**Also confirmed 2026-12-07:** the two decisions the writer makes before it
stamps anything. The plain-image gate (`0x4056c6..0x405715`) requires the low 16
bits of the twenty jump-table dwords at offsets `4..0x50` to be `0x1FA`, and the
stock image satisfies all twenty. The hardware label (`object+0x77`) is the
eleven characters at the image's `IAW7SMHW` marker in `0x8FF60..0x8FFFF` —
`IAW7SMHW310` for this file — with a `Boot7SM`/`50`/`64` fallback for images
without one. So the app can reject a non-7SM file with the writer's own reason
and name the hardware family offline, without a live `21 b0`. Pinned by
`reports/marelli-security/verify_7sm_image_admission.py`
([report](../reports/marelli-security/7SM-image-admission.md)).

**And the file half is now closed end to end.** The prepare routine at `0x4055c2`
reads a file, gates it, labels it, stamps the checksum, sums the program region
`0x6000..0xAFFFF` byte-wise into `object+0x63`, records the range, and encodes
the region in place — and never writes the file back. That byte sum is the third
field of the `31 C5` frame (`31 c5 <start> <end> <sum>`, ten bytes), so the file
and the wire are joined. The encoding itself (`0x403d93`) is the 5AM transform:
emulating it over the stock image matches `iaw5am_encode` on all 696,320 bytes,
so `iaw7sm_program_sum()` and `iaw7sm_upload_region()` in
`guzzionboard/firmware.py` reproduce what the writer would send. Pinned by
`reports/marelli-security/verify_7sm_upload_path.py`
([report](../reports/marelli-security/7SM-upload-path.md)).

### 2. The same for 5AM and MIU G3 - needs two files and a search

**Have (updated):** both algorithms, from `IAW5xWriter V0.24` @
`0x405bd8`–`0x405daf` and `IAWMIUG3Writer V0.06` @ `0x4054d3`–`0x405665`. The
5AM byte sum is independently corroborated: `firmware.iaw5am_upload_checksum`
was derived from `denandz/5am_util` with no knowledge of the writer and agrees
with it byte for byte on random images.
**Missing:** a *stored* field. Neither family keeps its checksum in the image -
the writer sends it in the `31 01` program frame - so there is nothing on disk
to verify against, and `verify_image()` reports those families without an `ok`
verdict. Confirming them means capturing the program frame, not reading a file.
**Unlocks:** the same as above, for the largest families in the library
(5AM: 32 definitions; MIU G3: 18).
**Verdict: worth starting only after the 7SM case proves the method.**

### 3. Definitions for hardware we cannot name - needs a read to even start

Guzzi hardware after the 7SM/MIU era is not in the library; nothing in the
repository identifies it, and public documentation for it does not exist in the
form we could use. A read is needed before there is even a question to ask.
**Verdict: blocked. No code, no doc, no speculation.**

### 4. The write protocol internals - analysable, still not ours to ship

Even with §0 answered, the sequencing stays Writer's job: this app prepares a
file and the operator flashes it with the official tool. Reading the binary is
allowed to inform a *compatibility* claim ("Writer will accept this image"),
not to reimplement the flash. **Verdict: read it, do not rebuild it.**

## What no amount of reverse engineering will unlock

- **Keyed or signed images.** Without the key or the signer, a signature cannot
  be derived from examples. This is a wall, not a backlog item.
- **J2534, Ducati-exclusive tooling, and scraping other projects' services.**
  Excluded by scope, not by difficulty. REA does not change this: it analyses
  a binary you own, not somebody else's server.
- **"There must be a flag that unlocks it."** There is not one to check with a
  GuzziDiag + Lonelec cable, and a definition's flag is a calibration bit, not
  a permission.
- **Flashing from this app.** The app builds files. That is deliberate.

## If you want to spend an evening on it

0. Answer §0 first if you have the tools for it. If Writer recomputes the
   checksum, the rest of this list is comfort rather than necessity.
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
