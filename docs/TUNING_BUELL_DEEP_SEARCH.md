# Buell: deeper source search and EcmSpy IL reverse engineering

## Result and scope

**182 Buell tests pass, with zero failures/errors/skips.** This continuation
performs new reverse engineering and implements a strict historical text importer;
it does not declare the entire Buell family operationally complete.

New executed work:

- Extracted **19 selected methods / 5,642 IL instructions** from the hash-bound
  EcmSpy Mono installer, including identity selection, map setters, full/differential
  EEPROM writers, and serial framing. The selected methods are statically indexed;
  only `Map.SearchIndex` is interpreted here.
- Interpreted the **879-instruction** `Map.SearchIndex` method using an explicit,
  bounded, reviewed IL subset. **2,880 synthetic strict-axis cases** agree with an
  independently expressed interval/weight formula, across every initial index.
- Verified/imported **21 of 22 historical text dumps**. They contain **seven
  declared full-version labels**, not seven authenticated devices. Decoded all
  **84 selected primary maps** and executed **2,286 tuner lookup probes** over
  their decoded axes, all returning finite weights.
- Implemented/checked normal and extended text-dump handling against **all 19
  source layouts** with synthetic bytes, preserving the page-zero distinction.
- Found three byte-identical historical `BUEIA_V5.xdf` copies; every copy is
  malformed XML and remains rejected. They do not supply a checksum algorithm.

These are research/offline-software results. No serial adapter, .NET assembly
loader, installer execution, native tuner startup, ECU firmware execution,
physical controller, or live programming operation was involved.

## Search coverage and retained evidence

The outbound environment permits GitHub, not arbitrary tuning forums/manual
hosts. Search used GitHub repository metadata and REST **code search**; the local
`gh search code` subcommand is absent, but `gh api search/code` works. Thus earlier
statements treating code search as unavailable are superseded for this pass.
Queries, returned counts, result caps and one rate-limit error are retained in
`buell-deep-inputs.json`. Counts are not represented as exhaustive search.

Thirteen repository pins/tree investigations are recorded. Initial bulk
acquisition verified 694 candidate blobs (12,679,651 bytes); this includes
irrelevant checked-in dependency documentation from a documentation-site lead.
**It is not a claim that 694 relevant Buell sources were reviewed.** The retained
checker verifies **48 selected blobs from nine repositories** by byte count,
SHA256 and Git blob SHA1. Source/raw calibration caches stay ignored.

Important new leads:

| Source | Pin / finding |
| --- | --- |
| `fvct5/buell-fuel-maps` | `03e6f0c0b59d7064585534249085e2ba05c15ea3`: historical text EEPROM collection and one binary/text pair |
| `sostisoft/ecu-definitions` | `d5899b85e7b97e15b46990d574c44e9dbb525885`: historical BUEIA XDF, not firmware |
| `Snoman002/Engine-Tune-Repository-TunerPro-EFIlive-TunerCat` | `61136c6d0d59506d60a01b4ff7176679d9903fd4`: BUEIA XDF/ADX, not firmware; full tree had 646 entries and was not truncated |
| `kaivyy/ApexECUVault` | `9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b`: copied BUEIA XDF and generic dossier claims |
| `stoat/ecmspy-mono` | `1a949a5fba694a239b49de2ede5c6ccb9315449d`: container wrapper, not additional ECU firmware |
| `ahardkore/GuzziOnBoard` | `250a7e7ae45c628d358191cd272e2bfa76615edc`: existing experimental writer/importer documentation; not independent hardware validation |

Existing EcmDroid/XBTune/XB12X pins were rechecked, not counted as newly discovered
independent implementations. The first attempted broad `git ls-tree -rl` on a
partial vault clone began materializing unrelated blobs; it was stopped and
replaced with path-only tree listing and selected blob retrieval. No such
unrelated assets are vendored.

## Reverse-engineered tuner lookup, not ECU interpolation

Installer SHA256:
`3c44f9435bcdbf5e4e69326c0a063fb64328db09fc9a793858154b57769f66b7`.

`Eeprom.dll!Map.SearchIndex`, token `0x06000096`, RVA `0x4ed8`, body SHA256:
`0df75a78af78c81fe8a6e34e9deedefabc87b740715e9ac21f43f43058eb3176`.
The interpreter checks both this identity and a normalized instruction digest
before execution. It has a shared instruction budget and explicit recursive
frames; unmodeled opcodes/calls reject. The only modeled external calls discard
known logging arguments. Array bounds are CLR-style, not Python negative
indexing. Null/empty/singleton and constant-axis failure paths are retained.

Recovered observations include:

| Input axis / query | Returned index / weight |
| --- | --- |
| `[0, 10, 20]`, query `0` | `1 / 1.0` |
| `[0, 0, 10, 20]`, query `0` | `2 / 1.0` (ascending low-boundary loop advances to first distinct value) |
| `[0, 0, 10, 20]`, query `5` | `2 / 0.5` |
| `[20, 10, 0, 0]`, query `0` | `3 / 1.0` (descending right boundary retains final knot) |
| `[0, 0, 0]`, query `0` | array-bound failure, not an invented constant-axis rule |

Indices are the method's raw zero-based return values. They are **not** asserted
to be ECU active bins, safe cell selections, or an ECU interpolation oracle.
The source chooses direction by endpoint comparison and reuses a mutable index;
those details are preserved rather than replaced with a generic bisect function.
A null axis logs and then dereferences it; the model reports its corresponding
Python exception, not a claim of native CLR exception-class parity.

Conversions/stores use binary32; intermediate floating arithmetic uses Python
binary64, matching a permitted CLR internal-precision choice but not constituting
native-runtime numerical parity. No CPU firmware arithmetic/rounding claim follows.
`SearchIndexes` calls this method for X and Y; `GetCellValue` is a separate
click-cell accessor, not evidence that the MCU uses this lookup implementation.

## Identity and integrity: what the tuner actually establishes

`Eeprom.dll!Ecm.FetchEcmType` (`0x0600012a`, RVA `0xf300`) explicitly constructs
its catalog name from reply positions **7 through 11**, and its long name from
positions **7 through 14**. The loop bounds are visible at IL `0x00fb` (12) and
`0x013e` (15). `ReadDatabase()` calls its string overload using the serial link's
catalog name; `CheckForDatabase` selects `files.xml` rows using `name='{0}'` and
reads `dbfile`. This recovers an actual five-character selector plus an eight-
character reported long name—not authenticated hardware identity or proof every
suffix has identical semantics. The exact source alias table remains authoritative
for source-layout selection; equal file length is never substituted for it.

Recovered selected write/setter call summaries are retained in
`buell-deep-evidence.json`, with full instructions in `buell-tuner-functions.json`:

- `SetTableValue` and `SetValue` manipulate selected EEPROM storage and dirty/save
  state. Their selected paths do not invoke a separate named calibration-checksum
  correction operation.
- `BurnDiffs` calls `BurnByte` and `FetchByte`; full `BurnEeprom` copies source
  EEPROM bytes into transport buffers and calls `SendBytes`. It also contains a
  distinct negative-offset/page-zero variable policy. Full and differential
  writers must not be collapsed into one verification claim.
- `SerialLibrary.SendBytes` constructs the SET framing and delegates to
  `SendRequest`; the link XOR remains a framing check, not an EEPROM checksum.

This is positive evidence of the **examined host-side workflow**. It does not
prove that no internal EEPROM integrity mechanism exists, that the controller
never maintains redundant state, or that unrelated firmware regions are writable.
The remaining question is **whether/where the particular controller requires or
maintains calibration integrity**, not a license to invent a generic correction.

The newly located XDF text describes an "EEPROM Test Number of Errors" and
"failed EEPROM checksum tests". A named diagnostic threshold is not the test
algorithm, its protected range, stored checksum location, or required host repair.
Similarly the vault dossier's generic "Hardware CRC32 / RSA 1024 / 2048" claim
has no corresponding algorithm/ranges/key/firmware proof in its selected assets.
It is classified **unsupported**, not adopted as Buell architecture evidence.

## Historical corpus and strict import

Accepted declared labels:
`BUECB050`, `BUECB060`, `BUEGB231`, `BUEIB310`, `BUEKA210`, `BUEOD0CB`, `BUEYD0L4`.
All 21 accepted dumps contain complete **normal** source-described pages and no
page zero. Their agreement with source geometry and successful primary-map
decoding is now executed evidence for those artifacts; physical origin, suffix-
specific applicability and calibration quality remain unverified.

The 1,072-byte `X1/2000 X1.epr` is byte-identical to the assembled pages from
`X1/2000 X1.txt`, whose header declares `BUEKA210 01-21-00`. This checks format
parity, not the filename's motorcycle/year claim.

`2009/2009 XB12 Custom.txt` starts with raw hex, has no page markers, and places
a version label at the end. The strict importer rejects `dump_header`; it does
not guess an ECU from the trailing label or silently reconstruct missing geometry.

`buell_text_import.parse_dump` requires bounded ASCII, a version/date declaration,
explicit nonduplicate known page markers, two-digit hex tokens, exact per-page
sizes and every required normal page. Page zero is optional only as a complete
declared page. Serialization uses the shared `SnapshotLayout` order, putting
page zero last. The date is retained as a label (including historical `00-00-00`),
not interpreted as a valid calendar date. It returns historical bytes, never a
fresh-acquisition `Snapshot`, a file export, or write permission.

The source collection itself warns that files may be corrupt and advises against
whole-EEPROM cross-flashing. Source labels "stock", "race", model years and
filenames are not promoted into independently validated fitments.

## Copied malformed XDF lead

The three `BUEIA_V5.xdf` files share all **118,801 bytes**, SHA256
`97c6d98a8df60ed24ed53213be45fa51a9d9a1d3d5d19f9a456efe47b92f5e08`.
Strict XML parsing fails at **line 1790, column 22**: a `max` element is closed
with `</min>`. The raw header also says `deftitle BUE1D` while its description and
filename say BUEIA. No automatic repair or title-based admission was performed.
The dossier's "verified" wording does not override executed parser rejection.
These copied files cannot independently settle the earlier narrow-XDF B3R3D
element-count declaration conflict or prove exact-version applicability.

## Completion ledger: no relabeling of unknowns

| Question | Current disposition |
| --- | --- |
| Nineteen source-layout geometries | Executed offline coverage, including new synthetic text import for all 19 |
| Seven full-version labels in historical dumps | Known declarations with executed byte/geometry/map checks; physical applicability remains unverified |
| Tuner map lookup and repeated knots | Recovered selected EcmSpy IL and executed model; not ECU lookup semantics |
| Examined host write/checksum workflow | Recovered static setter/write/framing paths; no separate correction in examined paths |
| Actual ECU interpolation / integrity algorithm | **Unknown**; no attributable executable ECU firmware or equivalent independent oracle recovered |
| Validated provider / calibration safety | **Not complete**; offline research gate does not grant that status |
| Electrical transport / persistent writes / power-loss recovery | Physical outcome **unknown**, not inferred to fail |

The search is bounded, not a claim that the Internet has no firmware or manual.
Useful next evidence would be an attributable executable DDFI firmware image,
specific controller technical documentation, or a target-specific independent
lookup/integrity oracle. A tuner executable can establish its own host behavior;
it cannot establish an algorithm that runs only in unavailable ECU firmware.
There is no basis to remove these gaps merely to print "complete".

## Reproduce

Restore the manifest-pinned blobs into the documented ignored caches, the 13
GuzziOnBoard research XDFs at their pinned snapshot path, and pinned requirements.
The installer is already a repository input. Then, from the repository root:

```sh
.cache/buell-venv/bin/python experiments/tuning-installers/buell_deep_check.py \
  --check experiments/tuning-installers/buell-deep-evidence.json
.cache/buell-venv/bin/python experiments/tuning-installers/buell_offline_gate.py
```

The gate indexes the new `*-functions.json` evidence as well as inputs/reports
and refuses output over it. Final execution: **182 planned/run, zero failures,
errors, skips, expected failures or unexpected successes**. A first run exposed
a tuple/list JSON-comparison defect in the new report producer; it was fixed in
the producer, not hidden by weakening a test. Full multi-family/Node validation
was not run and is not claimed green.
