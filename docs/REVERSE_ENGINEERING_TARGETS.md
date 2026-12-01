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
  definitions - nobody has used it. The algorithm needs one stock read, which
  the repository will never contain and the user always can.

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
- **GuzziDiag (reader)** - the framing we currently infer per family.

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

### Could it be installed here, or vendored into this repository?

No, and installing it would only move the first of three blockers. Measured:

| Blocker | What was tried | Result |
| --- | --- | --- |
| Runtime | `npx -y rea-agents@latest`; Node from `actions/node-versions` releases; Node wheels from PyPI; then the package installed by hand and run under the newest wheel | REA needs Node `^22.23.4 || ^24.22.1 || >=26.12.1`; the sandbox runs 22.22.3. Release assets come from `release-assets.githubusercontent.com`, unreachable here (the download dies on connect). PyPI's newest usable runtimes are **24.19.0** (`nodejs-wheel-binaries`) and **26.7.0rc0**; with 24.19.0 the package installs, and then `rea --version` and `rea --help` both print the refusal and exit. The gap is three minor versions |
| Engine | `which java ghidra ida jadx binwalk unblob gdb lldb` | Nothing. Ghidra and a JDK would arrive by the same release-asset path that is blocked |
| Target | search the tree for a PE, and for a reachable vendor download page | No binary, and neither vendor's site is reachable. This is the blocker no installation touches |

Vendoring the package would also be a poor trade on its own numbers:
`rea-agents@7.0.0` is **49.4 MB packed, 202 MB unpacked, 11,130 files**, before
its runtime dependencies (OpenPGP, GraphQL, Babel types, a `ws` server). This
repository is a Python and vanilla-JavaScript application whose whole review
story is that you can read everything in it; a fifth of a gigabyte of
third-party analysis tooling would swamp that, and it would still need a Node
this sandbox cannot install.

### Is there any other target in this repository?

Target classes REA could take, and where each stands here:

| Target class | In this repo? | Verdict |
| --- | --- | --- |
| Third-party native binary (GuzziDiag, TunerPro) | No, and the vendors' pages are unreachable | The target §0 needs, unavailable here |
| Our own shipped artifact | Yes, conceptually: `packaging/guzzionboard.spec` builds a PyInstaller desktop app (`packaging/build.py`, `packaging/installer/guzzionboard.iss`), which is exactly REA's PyInstaller lane - its CArchive is the application layer | **The one legitimate use.** It needs no third-party consent, only the artifact: which means the machine or CI job that builds it, not this sandbox |
| Packaged JavaScript / Electron / ASAR | No. `web/` is source, and REA's own routing advice is to skip REA for a source tree you can read | Not a target |
| Android, managed (.NET), WASM, browser | No | Not a target |
| Firmware or a container | No. The three megabytes of `.bin` in this repo are flat ECU dumps; REA's firmware lane is for volumes and containers, and `docs/DYNOAI_AND_UPLOADS.md` already refuses to infer anything from those files | Not a target |

So the only thing here REA is actually the right instrument for is the desktop
build, and that has to happen where PyInstaller runs.

What does work is the split REA is designed around: the analysis runs on the
operator's machine, where the binary and an engine exist, and it can emit a
portable Evidence bundle (`--evidence-bundle`). This repository can read and
record that bundle as a source - the same way it records every other pinned
source - without running or shipping the tool. If that path is taken, the
bundle's argument and the fact it proves belong in this document together, not
only in the commit that imported it.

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

### 0. Does GuzziDiag Writer recompute the checksum?

One decompile reorders everything below.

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

**Have:** the tool, on any machine that runs GuzziDiag; its PE headers and
imports readable without any engine.
**Missing:** the binary itself in this sandbox, a decompiler engine, and a
decision from the owner of the machine about reverse engineering a third-party
freeware binary.
**Unlocks:** it decides whether the two targets below are urgent or optional.
**Verdict: the cheapest decisive fact available, and the only one that changes
what we build next.**

#### What else those binaries hold

| Binary | Question it would settle | Where in the docs it is currently recorded as unknown |
| --- | --- | --- |
| GuzziDiag (reader) | The exact request/response framing we *infer* per family, and whether any family needs a step our protocol layer lacks | [Protocol notes](PROTOCOL_NOTES.md) |
| GuzziDiag Writer | The write sequence, erase/verify order, and whether the checksum is recomputed (§0) | [7SM workflow](7SM_WORKFLOW.md) |
| TunerPro RT | `<XDFTABLE flags>` meaning, `<XDFCHECKSUM>` `calculationmethod` values, and the plugin module ABI our checksum provider contract imitates | [TunerPro XDF gaps](TUNERPRO_GAPS.md) §6, [checksum plugins](CHECKSUM_PLUGINS.md) |

The third is the one that costs nothing to attempt and cannot go wrong: it
settles a format question the whole library depends on, with no motorcycle and
no write path involved.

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
