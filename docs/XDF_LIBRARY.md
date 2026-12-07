# The bundled XDF library

`guzzionboard/xdfs/` contains TunerPro XDF definitions from multiple sources.
The GuzziDiag collection is published at <https://www.von-der-salierburg.de/download/GuzziDiag/> (the
GuzziDiag/IAWDiag archive — the same community reference the rest of this
project's protocol work is grounded in, see `docs/PRIOR_ART.md`).

## Why these files are vendored instead of fetched on demand

The archive is a small, non-commercial fan site with no API and no bulk
download, so getting every family's XDF into the hands of a new user used to
mean: find the right row for your exact ECU/bike on that page, download a
zip, unzip it, and copy the `.xdf` into `~/.guzzionboard/xdfs/`. That is the
*only* step most users needed GuzziDiag's own tools for — the actual
map-reading parser is this project's `guzzionboard/maps.py`. Shipping the
definitions removes that step entirely: pick a family in **Firmware → Maps &
tables** and the real, named tables are already there.

## Provenance and licensing

- The GuzziDiag archive files are **third-party, community-authored files** — not written by this
  project. Primary authorship (where recorded in the XDF itself) is
  `beard` and the wider GuzziDiag/IAWDiag/wildguzzi.com community; see each
  file's own `<author>` field.
- The GuzziDiag origin site carries no explicit redistribution license; it publishes
  the files for free, non-commercial use with a blanket "use at your own
  risk, no liability" notice. We mirror that posture here: none of
  those GuzziDiag files are covered by the application's software license, no
  warranty is made about accuracy, and the files are kept only for
  diagnostic/tuning reference exactly as GuzziDiag users have used them for
  years.
- `guzzionboard/xdfs/PROVENANCE.json` records, per vendored file, the exact
  upstream URL it came from, a SHA-256 of the vendored bytes, and how/when it
  was retrieved. If you are the author of one of these files and want it
  removed, credited differently, or replaced with a newer version, please
  open an issue — this project has no interest in misattributing anyone's
  reverse-engineering work.
- If a file is ever found to be inaccurate, the fix is to replace it with a
  newer version from the origin site (via `scripts/import_xdfs.py`, below),
  not to hand-edit the vendored copy silently.

## What is bundled today

**All 128 cataloged definitions** are vendored — 4430 tables, 2156
constants and 518 flags in total, every one parse-checked by
`guzzionboard.maps.XdfFile`. 94 come from the GuzziDiag archive; all 13 Buell
(XBTune) and 12 of the 21 Honda PGM-FI definitions are marked `research_only`
in `catalog.json`. The other Honda definitions are not thereby validated for
ordinary builds; the two supported offline builders are constrained to exact
source-image/XDF combinations described below:

| Brand | Files | | Brand | Files |
|---|---|---|---|---|
| Ducati | 29 | | Morini | 4 |
| Moto Guzzi | 24 | | GasGas | 3 |
| Honda (research) | 21 | | Gilera | 2 |
| Aprilia | 18 | | BMW / Husqvarna / Malaguti / Scomadi | 1 each |
| Buell (research) | 13 | | | |
| Piaggio | 10 | | | |

Run `python3 scripts/import_xdfs.py --status` at any time to re-confirm the
count; if the catalog ever gains an entry that is not vendored yet, it
prints the missing file and its upstream URL.

The original GuzziDiag zips these were extracted from are mirrored, unmodified, in
`vendor/guzzidiag/xdf/`, with sizes, SHA-256s and upstream URLs recorded in
`vendor/guzzidiag/MANIFEST.json` (see `vendor/guzzidiag/README.md`). That
mirror is the provenance record; `guzzionboard/xdfs/` is what the app loads.

## Layout

```
guzzionboard/xdfs/
  catalog.json        every file known to exist on the origin site: brand,
                       ECU family, model label, upstream URL and the path
                       it lands at once vendored
  PROVENANCE.json      per-vendored-file source URL, hash and import date
  moto_guzzi/ aprilia/ ducati/ bmw/ gasgas/ gilera/ honda/ husqvarna/
  malaguti/ morini/ piaggio/ scomadi/
                       the actual .xdf files, one brand folder each,
                       named exactly as the origin site's zip (minus .zip)
```

`guzzionboard/maps.load_bundled_xdfs()` reads every `.xdf` under this tree
recursively; `guzzionboard/maps.available_xdfs()` is what the app actually
uses — it merges the bundled set with anything a user has dropped into
`~/.guzzionboard/xdfs/`, and a user file wins over a bundled file of the
same **filename** (so you can override or update one without touching the
repo).

## Choosing the right one: fitment

XDF titles are whatever their author typed. Several unrelated files call
themselves `15M Marelli`, and some have no title at all, so titles are no
basis for choosing — or for identifying — a definition. `catalog.json` is:
it records the brand, the ECU family and every motorcycle the origin site
publishes each file for.

`maps.fitment(path)` returns those facts for a file (`filename`, `family`,
`label`, `fits`, `brand_label`), `describe()` includes them, and
`maps.group_xdfs()` arranges the library the way the chooser shows it: one
group per brand, one sub-group per ECU family. `/api/maps` returns the
grouping plus the ECU currently selected, so the UI can put the definitions
that match the bike on the bench in their own group and mark everything else
as *not this ECU* — a definition from another family is not "slightly wrong",
it reads a different calibration layout at the same addresses.

Definitions are selected **by filename**. An ambiguous title is refused
rather than resolved by luck.

## Linked legends: where axis labels actually come from

A table in these files usually stores its breakpoints in the dump, on the
axis itself (`EMBEDDEDDATA` with an address), and those are what the editor
shows and writes. But many axes have no data of their own; they carry an
`<embedinfo type="3" linkobjid="0x7FDD" />` instead, which means *"my labels
are that other item's values"*. The target is always a **legend** table — a
name like `4C E 68 Legend EngineTemp` whose own `z` data is the list of
breakpoints — so this is the difference between a row header that reads
`13` and one that reads `82` (°C):

```
<XDFTABLE uniqueid="0x7FDD">            <!-- the legend, data at 0x4CE68 -->
  <title>4C E 68 Legend EngineTemp</title>
  <XDFAXIS id="z"><EMBEDDEDDATA mmedaddress="0x4CE68" mmedelementsizebits="16" … />
    <MATH equation="X-40">…</MATH></XDFAXIS>
</XDFTABLE>

<XDFTABLE uniqueid="0x2F84">            <!-- the user of that legend -->
  <title>49 4 A0 Ignition Engine Temp correction Idle_1</title>
  <XDFAXIS id="y"><units>&#176;C</units><indexcount>16</indexcount>
    <embedinfo type="3" linkobjid="0x7FDD" />   <!-- labels from the legend -->
  </XDFAXIS>
```

`XdfFile.render()` reads the linked legend through **the legend's own**
address, element size and `MATH` equation — that is what makes the labels
engineering values rather than indexes — and reports the provenance on the
axis as `axes.y.legend` (`id`, `title`, `count`, `applied`, `reason`).
Rules it follows, because these are third-party files:

- An axis that **does** have its own address keeps its own values. Those are
  the bytes the map reads and edits, and the link is not applied — but the
  ignored legend is reported rather than dropped: `legend.applied` is `0` and
  `legend.reason` names the axis' address, plus the legend's address when the
  two differ. 180 bundled axes are in this position: 106 link a legend whose
  data is the axis' own bytes, and 74 (`15M_*`, `16M_*`, `15RC_*`,
  `MBC1_Nuda_900`, `16M_Duc748_916S`) link one that sits elsewhere, which the
  audit reports as an `axis-legend` warning. See `docs/TUNERPRO_GAPS.md` for why
  this differs from RomRaider's importer.
- A legend **longer** than the axis labels the entries the axis has (the
  common case: a 20-value TPS legend on a 10-row table).
- A legend **shorter** than the axis labels only the entries it defines; the
  rest keep their plain indexes and `legend.reason` says so. Nothing is
  padded or read past the end of the legend's declared data — an RSV4
  definition that links a nine-value legend to 24-row tables is reported that
  way rather than given fifteen invented °C values.
- A dangling `linkobjid` is not a parse error: the axis keeps its own labels
  and the unresolved link is reported when the axis is rendered.

In the workstation editor the column/row headers keep a tooltip naming the
legend they came from, and a legend that could not label the whole axis puts
a line above the table saying so.

## Address offsets: two forms, both applied

An XDF address is a *device* address. Where a dump starts somewhere else — the
16M, P7 and P8 dumps are region reads of a device whose code space is larger
than the chip — the file declares the shift in its header, and the reader has
to apply it before indexing bytes. TunerPro writes that declaration in two
different ways, and the bundled library contains both:

| Form | Example | Reading |
|---|---|---|
| v5 attributes | `<BASEOFFSET offset="0x400000" subtract="1" />` | `address - offset` when `subtract` is set, `address + offset` otherwise |
| older text | `<baseoffset>-32768</baseoffset>` | `address + value`; the value is signed |

Which form a file uses is decided by the format it declares, not by its author:
every one of the 44 `version="1.50"` definitions uses the text form and every
one of the 84 `1.60`/`1.70`/`1.80` definitions uses the attributes, with no
exception in either direction. `validate_definition()` reports the pairing it
found (`format-version`), and warns when a file declares a format this app has
no evidence for — a newer TunerPro may add fields, and saying so is better than
parsing it as if nothing had changed.

The text form carries no `subtract` attribute, and its sign is what says which
way it goes. Three files depend on it and each one is self-consistent only when
the value is *added*:

| File | Declared | Region it declares | Highest address used | Where that lands |
|---|---|---|---|---|
| `16M_GuzziDiag_32k_V1.23.xdf` | `-32768` | `0x8000` | `0xF8FF` | `0x78FF` |
| `P8_GuzziDiag_32k_V1.30.xdf` | `-32768` | `0x8000` | `0xF8D8` | `0x78D8` |
| `P7_GuzziDiag_16k_V1.26.xdf` | `-49152` | `0x4000` | `0xFD6B` | `0x3D6B` |

The other 41 files that use the text form declare `0`, so the declaration makes
no difference to them; the Ducati `16M_Duc748_916S_64k_V1.1.xdf` declares `3`
and its description calls itself an "offset" mapping, so the value is applied
as written.

Dropping the declaration is not a load error: the addresses simply fall outside
the region the same file declares, `validate_definition()` reports a fatal
`region-bounds` finding for every table, and rendering falls back to guessing a
base from the image size. That guess can land on the right shift by accident —
which is worse than failing, because the values then look correct while the
reported base is wrong and a differently sized dump silently reads other bytes.

`maps.XdfFile.file_offset()` is the only place the shift is applied, and
`render()`, `diff()`, `apply_changes()` and the patch inspector all go through
it. `web/demo-lab.js` carries the browser port of the same reader and is kept
identical; `tests/test_demo_mode.py` compares both against the three files above.

Two things this does **not** resolve, both recorded rather than guessed:

- What the `3` in the Ducati 16M file is meant to correct — the direction is
  applied as the format's other text-form files require, but no second source
  confirms the intent.
- Twelve other vendored definitions declare a region smaller than the addresses
  they use, in two shapes: a handful of single entries with an address far past
  the region (`0x7951B6` in `MIUG3_Aprilia_SX125_464EA105_V1.00.xdf`,
  `0xC7B606` in `MBC1_BMW_C600_V1.01.xdf`, `0x49D0DD` in four Ducati 5AM files,
  `0x481360` in two Morini 5AM files), and the three 59M Ducati files, whose
  `size="0x40000"` region is smaller than the 0x50000 device image their
  addresses assume. Those are upstream authoring defects. The validator still
  reports them, and they are not rewritten here.

## Filling in the rest of the catalog

Only the files that have actually been fetched and parse-checked are
committed here (check `catalog.json` against the `*/` folders, or run
`python3 scripts/import_xdfs.py --status`, to see what's missing). To add
more:

1. Download whichever zips you want from
   <https://www.von-der-salierburg.de/download/GuzziDiag/> (TunerPro XDF
   section) into `vendor/guzzidiag/xdf/` — filenames must stay exactly as
   the site names them, the importer matches on that. (Any other folder
   works too, but keeping the mirror complete is preferred.)
2. Run:
   ```bash
   python3 scripts/import_xdfs.py --source vendor/guzzidiag/xdf
   python3 scripts/vendor_manifest.py      # refresh the mirror manifest
   ```
3. The script unzips each one, parses it with the project's own
   `guzzionboard.maps.XdfFile` (so anything that doesn't actually parse as a
   TunerPro XDF is rejected rather than silently vendored), places it at the
   right `guzzionboard/xdfs/<brand>/<name>.xdf`, and records the source URL
   and hash in `PROVENANCE.json`.
4. Review the diff — you're vetting both the parse result and that the file
   really is third-party content you're comfortable committing — and send a
   pull request.

A zip whose filename isn't in `catalog.json` still gets imported (into
`guzzionboard/xdfs/unsorted/`) with a warning, so one-off/new files from the
community aren't silently dropped; update `catalog.json` for it in the same
PR.

## What a definition declares about its own checksum

An `<XDFCHECKSUM>` names a checksum; only a `<REGION>` inside it says *where*
that checksum lives. The parser now carries both, and the definition audit
reports the location when the file states one.

- One bundled definition carries a full `REGION`:
  `honda/CBR1000RR_2012_US.xdf`. It declares `pluginmoduleid`
  `49524f4e-504f-4e59-524b-000000000000` (whose first ten bytes are the ASCII
  text `IRONPONYRK` — a TunerPro plug-in module id, not an address),
  `datastart 0x0`, `dataend 0x3FFFF`, `storeaddress 0x3FFF8`,
  `storesizebits 0x8`, `calculationmethod 0x0`.
- The other eight adapted Honda definitions (`*_gob.xdf`) declare the title
  `Honda MEL checksum` (or their family equivalent) and **no** region. Their
  store offset comes from the adapted HondaECU code, not from the definition.
- `storesizebits 0x8` is recorded as written. Reading it as eight bits
  contradicts the code that writes one byte, and reading it as eight hex
  digits is a guess; the field is carried, not interpreted.

The audit states the location and adds that *a matching name does not prove a
provider writes there*. For `CBR1000RR_2012_US.xdf` the definition's
`storeaddress`/`dataend` and the adapted provider's `CHECKSUM_OFFSET`/
`IMAGE_SIZE` agree, and a test pins that agreement so the two cannot drift
apart silently.

## Items a definition declares without an address

Twenty-two items in the bundled library carry an `<EMBEDDEDDATA>` element with
**no** `mmedaddress` attribute: thirteen `TPS lookup table in Volt` tables (and
their `0000` variants) across the 15M/15RC/16M/P7/P8 definition families, four
other tables (`Header` and `Header Len` in `38770-MKE-DataSettings`,
`New Table 1` in `5AM_EEPROM_V1.01`, `4F D 72 Engine Temp Table` in
`5AM_GuzziDiag_Two_Lambda_V1.40`), two constants (`New Scalar` in
`7SM_RSV4_13A9XXxx_V0.15`, `49 B A0 Scalar` in
`5AM_GuzziDiag_One_Lambda_V1.41`) and three flags (two `4C 3 06
Injector_select_Flag`, one `48 1 A1 Read error ECU device 22 Flag`).

They are authoring stubs: TunerPro stores an item's location in
`mmedaddress`, and these never got one. The app does **not** read a missing
address as `0x0` — that would put a table on top of the calibration header —
so the item is dropped from the map list, and the audit now says so:

> this table is missing from the map list and cannot be edited: z
> `<EMBEDDEDDATA>` declares no address (the mmedaddress attribute is missing).
> The rest of the definition is unaffected

The parser now distinguishes an absent element from an element without an
address, because the repairs differ; it also distinguishes an absent z axis.
Nothing else in those files is affected, and one bad item never hides the
readable ones.

The twenty-third unreadable item is unrelated and is left alone on purpose:
`Spark Trim Engine Temperatur B5D7` in `15M_GuzziDiag_V2.32.xdf` carries a
**spreadsheet formula** in its `MATH` field —
`if(X<-0.5;(y-257)/514;if(x<1;x;(x)/514))` with `<VAR>` entries `X`, `y` and
`x`. Three observations and no interpretation: the arguments are separated by
semicolons (a European-locale spreadsheet convention), it declares a variable
`y` that a cell cannot supply, and `x`/`X` are the same name to a
case-insensitive reader. What the author meant is unknown, so the table stays
unsupported and the reason now names both problems instead of stopping at
"unsupported equation".

Two other census results, recorded so nobody re-derives them:

- **Table geometry is self-consistent in all 128 files**: every `z`
  `mmedrowcount`/`mmedcolcount` matches the `y`/`x` `indexcount`s (4,431
  tables), so no file needs a "trust the axis or trust the data" decision.
- **`<datatype>` disagrees with `mmedelementsizebits` in 732 items** and is
  *not* a bit width: the values are small enums (`1`, `13`, `54`, `66`, `73`)
  while the size bits are 8/16/32. The parser keeps using
  `mmedelementsizebits`/`mmedtypeflags` for storage and ignores `datatype`,
  which is the field TunerPro uses to pick an editor widget. Treating
  `datatype="13"` as a 13-bit element would break those items.

## Item identity: declared ids are not guaranteed unique

An XDF `uniqueid` is a label the author chose. `honda/CBR1000RR_2012_US.xdf`
gives eight different Cyl tables the id `0x3268` (four injector-balance and
four MAP-vs-RPM blocks), which until now made all eight uneditable: rendering
emitted that id eight times, and a change naming it was answered with `no
table with id or title '0x3268'`, while naming the title was answered with
`'Cyl2' names 4 tables` — with the same ambiguous id offered as the way out.

A duplicated id now carries the item's own address (`0x3268@0x3AE0E`), which
is the fact that distinguishes those tables; a unique id is passed through
untouched, so nothing else in the library changed shape. The bare ambiguous
id still resolves to nothing, but the error names every addressable id, and
the definition audit reports the shared id as a **warning** (it is an
authoring defect, not an editing blocker).

Two related observations, recorded rather than acted on:

- Five Piaggio `MIUG3` definitions give one table (`Max RPM`) the id `0x0`.
  That collides with nothing inside its own file, so it is left alone; an id
  of zero is a placeholder, not an address.
- `<embedinfo linkobjid>` names its legend by the *declared* id. If a future
  definition gave the legend's id to two tables, link resolution would pick
  one of them; none of the 128 bundled definitions does this.

## Data-layout correction and research preview

Explicit item `mmedtypeflags` now control signedness, little/big endian and
column-major ordering; an absent attribute inherits the XDF header defaults.
The previous parser could interpret explicit flags incorrectly, including in
BMW, Husqvarna, Ducati and Aprilia definitions. **Do not rely on values,
exports or builds produced with the earlier parser**: return to the original
backup, rerender, re-create edits and check the byte diff and checksum. Map
project schema 3 records the layout revision; older schema 1 and 2 projects
must be recreated and reviewed rather than silently reinterpreted. This change
does not verify definition fitment or calibration correctness. See
`docs/PRIOR_ART.md` for references and unsupported encodings.

The desktop/local app can render a user-provided XDF placed in the user XDF
directory and preview staged edits even when that XDF/ECU family is not in the
catalog. The hosted demonstration uses synthetic images and bundled definitions
only. **Preview edits for research** checks the source and XDF SHA-256 and raw
cell locks, quantizes values in memory and shows the resulting diff; it writes
no image, does not repair any checksum, and does not validate ECU, software,
vehicle fitment or a tuning recommendation. The regular build and programming
gates are unchanged. A research preview is not a build authorization.

## Honda CBR1000RR 2012 US: offline image build

`honda/CBR1000RR_2012_US.xdf` is unmodified from [Ryan Hope and HondaECU
contributors' repository](https://github.com/roccofz1/HondaECU/tree/dbb8d37bfb5dfd6d5d2b001ec44d8774063b9109)
(commit `dbb8d37bfb5dfd6d5d2b001ec44d8774063b9109`); XDF SHA-256
`c942ffc16e498985dba5592388e7cf6f2d23e2adde94fde825b52d1287141415`.
The upstream repository has a GPL-3.0 license, reproduced in
`LICENSES/HondaECU-GPL-3.0.txt`. The checksum provider adapts its
`checksum8bitHonda`/`validate_checksum` logic: additive inverse of every byte
except the checksum byte, stored at `0x3FFF8` over a 256 KiB image.

Upstream names the XDF **CBR1000RR 2012 US** and groups the example image
`38770-MGP-A01.bin` under **2012–2013 CBR1000RR**. We associate that image
and definition on this shared model/year context; upstream does not explicitly
pair the two files. Offline, the source example renders 38 supported tables
and its full-image byte sum is zero. `Top Speed Limit` has an unsupported
`X >> 4` equation and is not editable. One synthetic edit to the upstream
example changed the selected data byte and checksum byte as expected; this
is not a hardware test or validation of every definition or tune.

To use the new workstation/desktop path: select **Honda → 2012 →
CBR1000RR (US)**, click **Select for offline maps**, render your own full original 256 KiB image with this XDF, select
**Honda CBR1000RR 2012 US / A01 checksum**, stage edits and follow the normal
preview/evidence/acknowledgement/build workflow. The original must have SHA-256
`c0fb37e60fbf38a8479166a5ef9ca0fdcc8b4f7c37de97f9dadaab1db0da0764`
and the definition must have the pinned hash above; other calibrations and
previously modified images can still be examined with research preview, not
built by this profile. No OEM firmware is shipped here. The checksum provider
requires an explicit selection, verifies its output and only changes one byte.
The source image/XDF association and an image hash do not establish physical
ECU identity; independently confirm your hardware and configuration. No Honda
read, write, flashing, live session, or hardware-test claim is enabled. The
static hosted demo can render/research-preview definitions but cannot execute
the workstation checksum provider or create an ECU-ready output.

## Honda CB500F / CBR500R MGZ-A03: scoped offline build

[HondaECU-1, commit `b59ae98baf092def23d7c34d5ef5f43bd6aba952`](https://github.com/aeaphichart/HondaECU-1/tree/b59ae98baf092def23d7c34d5ef5f43bd6aba952)
provides the MGZ definition and lists `38770-MGZ-A03` for CB500F/CBR500R
2013–2016 with checksum byte `0x3FFF8`. The repo is GPL-3.0; see
`LICENSES/HondaECU-GPL-3.0.txt`. No original ECU image is distributed here.
The source image inspected has SHA-256
`4b402f033a03fa3898d3bd016ae73209884e32706a98ca646f78b29b526d3259`.
A hash match does not prove the image or its owner has a compatible ECU.

The source XDF's `DEFAULTS lsbfirst="1"` combined with absent per-item byte
order produces RPM-axis values 8195, 59395, … from the source A03 image.
Interpreting those data as big-endian instead yields 800, 1000, 1100, …,
and plausible-looking TPS axes and table values. This is an observed mismatch,
not proof that every table is correct. We preserve the original as
`38770-MGZ.xdf` (research-only), and separately ship
`CB500_MGZ_A03_gob.xdf`, changing the inherited byte-order default to big-endian,
adding a title and declaring a GuzziOnBoard checksum-provider requirement.
Explicit item-level flags are untouched. The adapted XDF is **not** a universal
MGZ definition; compatibility beyond the exact sample has not been established.
The added declaration is not a TunerPro checksum plug-in.

Select Honda CB500F or CBR500R 2013–2016, load the *exact* original A03 image,
select the adapted XDF and the explicitly selected **Honda CB500 / CBR500
MGZ-A03 checksum** provider, then preview and build a new offline file with
the existing evidence and acknowledgement gates. The provider takes the
8-bit additive inverse of all other image bytes, writes only `0x3FFF8` and
verifies the whole-image sum is zero. It refuses any different source or XDF
hash, image size, address base, checksum title or edit overlapping the stored
checksum. The real source-image offline test changed one cell's low byte at
`0x287B5` from `D7` to `D8` and the checksum from `7E` to `7D`; no other bytes
changed, and the resulting sum was zero. This is an encoding/checksum test,
not evidence that the altered calibration is safe or flash-ready.

Nine original HondaECU-1 XDFs, including MEL, MGZ, MJW, KYK, MKE, K26 and K0F,
are also bundled unmodified as **research only**. Folder names and labels are
source claims, not universal software compatibility. Some source region sizes
are inconsistent with image sizes; K26-C31 has two unsupported column-major
strided items and MKE DataSettings has two unsupported header items. XDF flags
and patches are now listed as unsupported and are never applied. No
checksum is declared in these originals; absence is not proof that a checksum is
unneeded. Rendering and research preview are allowed, image builds are blocked.
