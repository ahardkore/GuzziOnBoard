# Installer reverse-engineering report — REA root EXEs

> **Reconstruction note.** Two workspace resets destroyed the original
> working papers for this report. What follows is a condensed
> reconstruction: every fact below was re-verified against the four
> installers (SHA-256 prefixes confirmed unchanged) or re-derived from
> artefacts still in the tree — the vendored TunerPro plug-in pack, the
> extracted EcmSpy payload, and the GuzziOnBoard gap-fill code and tests
> that consume these findings. Where an earlier note was wrong, the
> correction is called out inline. Evidence labels per `AGENTS.md`:
> **[V]** verified this session, **[R]** reconstructed from prior verified
> work, **[C]** corrected.

## 1. Installer survey

| File | SHA-256 (prefix) | Format | Size |
| --- | --- | --- | --- |
| `SetupTunerProFree_v6_0_540.exe` | `de1d9a49873d25ec…` **[V]** | Inno Setup | 20,168,831 B **[V]** |
| `SetupTunerProRT_v6_0_540.exe` | `741b0a1c3a47e041…` **[V]** | Inno Setup | 21,681,380 B **[V]** |
| `SetupRexxer-EVO-User.exe` | `0b1b33d5d8c760a1…` **[V]** (full: `…d8c760a10e29d6d45a6bf93d17cef62915e179ca5c5feb178bdd9c0e`) | Inno Setup **5.4.2** ("Rexxer EVO User 1.0") **[V]** | — |
| `EcmSpy_Mono_2.0-Setup.exe` | `3c44f9435bcdbf5e…` **[V]** (full: `…5bcdbf5e4e69326c0a063fb64328db09fc9a793858154b57769f66b7`) | Inno Setup **5.5.6** ("EcmSpy for Mono 2.0") **[V]** | — |

All four were extracted with innoextract (mplabsorg fork, `34f65747`,
built in this workspace). Prior block-level analysis **[R]**: TunerPro
Free and RT share 29 payload files, of which 25 are byte-identical and 4
differ; RT adds 17 files; the Inno layout verified with
`exact_end=True`, 182/182 blocks. Extraction is deterministic: the
payload file lists and per-file bytes reproduce from these exact EXEs.

## 2. EcmSpy payload — now consumed by GuzziOnBoard **[V]**

`app/files.xml`, `app/rtdata.xml` and 14 dataset XMLs were extracted and
are bundled in GuzziOnBoard as `guzzionboard/catalog/ecmspy_buell.json`
(byte-reproducible via `scripts/extract_ecmspy_catalog.py`, installer
SHA-256 pinned). Contents: 19 ECM registry rows (name → `dbfile` alias,
DDFI family, `size`/`xsize`), 297 live-frame rows + 68 fault-bit rows +
544 bit names for DDFI/DDFI-2/DDFI-3, and 5,030 `eeoffsets` parameter
rows (Value 3,434 · Bits 441 · Table 525 · Axis 205 · Map 189 · Array 232
· String 4; 139 negative offsets; 747 `- not found -` placeholders; 32
rows whose `elements` does not divide `size`).

Key resolved facts **[V]**:

- Frame payload index = frame offset − 7 (bytes 0–6 are
  SOH/SRC/DST/LEN/EOH/…); key params: 11 Engine Speed (RPM ×1), 25
  Throttle (×0.1), 28 Battery (×0.01), 30/32 Temps (×0.1, ADX translate
  −40), 34 O2 (×0.004887585), 56–63 flag bytes.
- DTC bits: `bits` rows = (family, name, offset, byte, bit1..8 text,
  dtc1..8); **bit1 = LSB** (XBTune/EcmDroid convention, corroborated by
  EcmDroid `TestECM` and XBTune's `ecmdroid.toml`). Current faults at
  frame 67–70 (DDFI-2 also 101; DDFI-3 67–74 + 101–102), Stored at
  75–78 (DDFI-2/3 also 103); `dtc "0"` = flag bit without a code.
- `eeoffsets` offsets are flat-image (normal pages ascending, page zero
  last); negative offsets count from the end of the full image —
  pinned by test: every positive row fits its ECM's normal `size`, zero
  violations over all 5,030 rows.

Deliverable: `guzzionboard/buell_ecmspy.py` (frame + EEPROM decoders),
wired into `buell_ddfi.run()` (runtime `ecmspy` block), `buell_epr`
(`describe()['eeprom']`), and the web panel (bounded digest +
`renderRuntime`).

## 3. TunerPro v6.0.540 (Free + RT)

- **Checksum plug-in ABI** (vendored `MTX-TPPlugins_Pack_u1J2.zip`, 11
  DLLs) **[V]**: cdecl; four exports `MMCSCalculateChecksum`,
  `MMCSGetChecksumInfo`, `MMCSGetChecksumPluginInfo`,
  `MMCSGetLastErrorMessage`; internal name `TPChecksumPlugin.dll`. All
  eleven parse through `tunerpro.inspect_pe_exports` and
  `inspect_checksum_abi`: distinct sequential GUIDs
  `9B6FA911-DA49-1953-B6C0-1C7D3A9CF001…011`, ME7 = `…CF002`,
  "VAG Bosch ME7", version `0.9.5`.
- ABI constants in `.text` **[V]**: `HRESULT_FROM_WIN32` values
  `0x80070666` (size mismatch), `0x80070057` (null), `0x80070585` (bad
  mode), `0x8007000D` (probe fail), `0x8007007A` (insufficient buffer);
  struct sizes **708 (0x2C4)** and **588 (0x24C)** sit inside a
  `cmp r/m32, imm32` before the failing `mov` — uniform across the pack.
- Calculator index = XDF `calculationmethod` **[V]**: `MMCSGetChecksumPluginInfo`
  reports how many calculators a plug-in offers (`+0x18`; 3 in the stock
  `TPChecksumPlugin.dll`), and `MMCSCalculateChecksum` takes that index at
  struct+4. An earlier revision of this report listed the index as
  "detect-only / calculate / calculate+confirm / debug"; **that enumeration does
  not exist** — a keyword sweep of `TunerPro.exe`, `XDFEditor.dll` and all eleven
  MTX plug-ins finds no such strings, and the debug-log columns below are
  column headers, not modes. Retracted. Debug log
  `c:\checksum.log`, header
  `| ## |           DESCRIPTION            | S ADDR | E ADDR | C ADDR |  FOUND   |   CALC.  |`,
  row templates incl. `Find CRC32 Seed Table Offset` and
  `32bit sum … %6X + %6X` (ME7 ships 15 rows).
- Honda XDF example pinning the enum: `pluginmoduleid`
  `49524f4e-504f-4e59-524b-000000000000`, `datastart 0x0`,
  `dataend 0x3FFFF`, `storesizebits 0x8`, `storeaddress 0x3FFF8`,
  `method 0x0` **[R]**.
- `SUM1.0` — **now read from the stock plug-in itself** (see §3a): word sum
  over the whole declared range with **no stored-field exclusion**, byte order
  from a caller flag bit. `calculate_sum10` takes `little_endian`/`mode`,
  `verify_sum10` compares against the stored field. Which XDF construct feeds
  the byte-order bit is still unknown: `<XDFCHECKSUM>` has no endianness
  attribute.
- **XDFTABLE `flags`** **[R]**: writer VA `0x589890` (`this+0x234`,
  `%X`), reader VA `0x590d79`/`0x590e2f` (raw int); no bit test in
  `0x588000–0x591000` → round-tripped no-op. Library census: `0x0` ×3040,
  `0x30` ×1349, `0x10` ×7, absent ×52; `<XDFFLAG>` is a separate titled
  bit-toggle (90/128 files).

## 3a. Reading the 6.0.540 installers without running them **[V]**

Both setups are Inno Setup 7.0.0.3 (`SetupID 'Inno Setup Setup Data
(7.0.0.3)'`), one release past what innoextract 1.10 understands, so the format
was read directly from the compiler's own structures (issrc tag `is-7_0_2`).
Tool: `scripts/extract_inno7_installer.py` (stdlib only: `zlib`, `lzma`,
`hashlib`). It walks `SetupID` → encryption header → the two LZMA blocks →
`TSetupFileLocationEntry` table → `zlb`+zlib chunks, applies the per-64 KiB
`TransformCallInstructions` inverse, and verifies each file against the
installer's own `SHA256Sum`.

| Installer | SHA-256 | Files | Verified |
| --- | --- | --- | --- |
| `SetupTunerProRT_v6_0_540.exe` | `741b0a1c3a47e0417bfbb70f1e41c3b6daa47423767962c88a67d1a7e358fd62` | 46 | 46/46 |
| `SetupTunerProFree_v6_0_540.exe` | `de1d9a49873d25ec171092578bafc6d790e584c604afb132f786987b1b980fa5` | 29 | 29/29 |

RT ships 46 files, Free 29; the 29 shared names are byte-identical for 25 and
differ for four (`TPChecksumPlugin.dll`, `TunerPro.exe`, `TunerProHelp.chm`,
`XDFEditor.dll`). The 17 RT-only files are the RT extras (`ScannerProModule.dll`,
`MoatesOnboardLogger.dll`, …). No installer payload is committed: the per-file
names, sizes and SHA-256 values live in
`_reference/tunerpro-6.0.540-payload.json` and are pinned by
`tests/test_inno7_extract.py`.

Findings taken from the payloads (VAs are inside each file, base named):

- **`TPChecksumPlugin.dll`** (26,624 B, base `0x10000000`, payload SHA-256
  `d70a469280c29413259d634fb1bdb90e9e3167a3c6730fd0312f02e3fa5f03de`): exports
  `MMCSGetChecksumPluginInfo 0x10001010`, `MMCSGetChecksumInfo 0x10001140`,
  `MMCSCalculateChecksum 0x100013a0`, `MMCSGetLastErrorMessage 0x10001560`,
  `MMMH 0x10001580`. GUID `910A3CF2-FCBB-4CC0-B3F6-1F0D724E7607`, "TunerPro
  Default Checksum Plug-in", description "This plug-in provides the standard set
  of checksum calculators for TunerPro."; modes `SUM1.0` (`0x10005324`),
  `TWOSCOMP1.0` (`0x100053b0`), `ONESCOMP1.0` (`0x10005440`).
- **SUM1.0 arithmetic** (`0x10001660` accumulate, `0x10001800` store):
  ``(size_bits + 7) >> 3`` bytes read per step, cursor advances by
  ``size_bits >> 3``; a trailing element that would pass the range limit adds
  zero (`0x10001790`–`0x1000179f`); 32-bit accumulator; **the stored field is
  summed like any other byte**; byte order from flag bit 1 (`test bl, 2`
  `0x100017b3`, store side `0x1000188f`/`0x100018a3`); store only at 8/16/32 bits
  (`0x1000188a`–`0x100018c7`, otherwise `S_OK` and no write); modes 1/2 apply
  `not` (`0x100014a6`) / `not`+`inc` (`0x100014dc`–`0x100014e1`).
- **`MMCSGetChecksumInfo`** (`0x10001140`): checks `struct[0] == 0x24C`, fills
  name at `+4` (≤0x32), description at `+0x36` (≤0x200), type id at `+0x236`
  (≤0xF), zero at `+0x248`.
- **`TunerPro.exe` host side**: writes the size into the caller's buffer before
  each call — `0x38` before the `+0x4D8` function (`0x50629b`) and `0x2C4`
  before the `+0x4D0` function (`0x5062c1`); the `0x24C` pre-check lives inside
  `MMCSGetChecksumInfo` itself (`0x10001140`), not in a host thunk. It resolves
  the five plug-in exports by name (`0x5d73c4`…`0x5d7430`) and skips a plug-in
  whose returned 0x2C4 descriptor differs from the requested one
  (`0x5068c1`–`0x5068d2`);
  `TPCreatePlugin`/`TPReleasePlugin` are resolved through `[0x5cc238]` at
  `0x4e3c76`/`0x4e3c7e` and `TPCreatePlugin` is called with no arguments
  (`0x4e3cac`), result at `+0x214`.
- **`<XDFCHECKSUM>` schema as parsed**: `XDFCHECKSUM`, zero GUID, `filename`,
  `pluginmoduleid`, `REGION`, `dataend`, `datastart`, `storesizebits`,
  `datasizebits`, zero GUID, `calculationmethod`, `storeaddress`, then
  `910A3CF2-FCBB-4CC0-B3F6-1F0D724E7607` (default module id) — all contiguous at
  `0x5e5760`. No endianness attribute exists in the element.

**Not claimed:** that any of this reproduces a real ECU's acceptance — no ECU,
no session, no image written. The byte-level SUM1.0 rule is claimed only for the
plug-in binary named above, identified by SHA-256; a different plug-in build may
differ, which is why the identity is part of the finding.

## 4. Rexxer EVO (PWG III) — corrected inventory **[V][C]**

`SetupRexxer-EVO-User.exe` (Inno 5.4.2) extracts 32 entries:
`Rexxer EVO User.exe` (289 KiB), `Updater.exe`, nine DLLs, resource
assemblies, `ProgramData/Language` files. .NET 4, USB-HID via
`HidLibrary.dll`, Ribbon UI, `ZCompression`, `pwg3service` web reference
in `PWGService.dll`; PDB paths name `D:\Source\PWGIII\…`.

- **`PWGChecksum.dll` (11.5 KiB) carries 84 `get_<ecu>` algorithm
  getters** (Bosch/Siemens/Marelli/Continental/Denso/Delco/Delphi/
  Melco/Eldor/Visteon/MEMS/Trionic/KTM/Triumph/…) plus CRC/section error
  constants. Full family table: `docs/REXXER_PWG_RESEARCH.md` in
  GuzziOnBoard.
- **Correction [C]:** earlier notes listed a shipped
  `PWGECUInterface.dll` holding that inventory. It does **not exist in
  this installer** (listing, payload strings and setup strings all
  negative); the inventory is `PWGChecksum.dll`'s. `PWGChecksum.dll`
  *references* `Cktrl.dll`, which is not shipped — unobtainable from
  this package, as noted before.
- Vehicle/label strings (b22–27 in the earlier block classification)
  live in the language/resource files — UI text, not a database **[R]**.

## 5. Integration mapping (what consumed this RE)

| Finding | Where it landed |
| --- | --- |
| EcmSpy frame + EEPROM tables | `guzzionboard/catalog/ecmspy_buell.json`, `buell_ecmspy.py`, `buell_epr.describe`, `buell_ddfi.run`, `web/buell-ddfi.js` |
| DTC bit order (bit1 = LSB), fault offsets | same, `set_bits` decoding; corroborated by XBTune/EcmDroid |
| TunerPro MMCS ABI + modes + constants | `guzzionboard/tunerpro.py` (`inspect_pe_exports`, `inspect_checksum_abi`, `calculate_sum10`), `tests/test_tunerpro_plugins.py` |
| XDFTABLE flags = no-op | `docs/TUNERPRO_GAPS.md` §6 |
| Rexxer family inventory | `docs/REXXER_PWG_RESEARCH.md` (cross-reference only; nothing integrated) |
| Installer hashes/geometry | this report; pins in `scripts/extract_ecmspy_catalog.py` |

## 6. Toolchain rebuilt after the resets

Recipe (works from a clean machine with `gh`/`git` and pip):

1. `pip install cmake ninja` (CMake **3.31.x** — innoextract's
   `find_package(Boost)` needs the FindBoost module removed in CMake 4).
2. xz v5.4.1 → copy `src/liblzma/api/*` to `/tmp/lzma-include`;
   symlink `/tmp/lzma-lib/liblzma.so` → system `liblzma.so.5`.
3. zlib (madler) → `/tmp/zlib`; bzip2 (`github.com/libarchive/bzip2`,
   cmake-only) → `/tmp/bzip2` (its `bz_version.h` is generated at
   configure time — copy it back into the source root for non-cmake
   consumers such as boost).
4. boost 1.86: shallow submodule init with **`--depth 1` (space, not
   `--depth1`)** + retries; `bootstrap.sh
   --with-libraries=iostreams,filesystem,date_time,system,program_options`;
   `b2 … -sZLIB_SOURCE=… -sBZIP2_SOURCE=…` (the `-s` form is what the
   build actually reads — bare environment variables are not imported as
   b2 variables).
5. innoextract (mplabsorg fork `34f65747`):
   `-DBOOST_ROOT=/tmp/boost -DBoost_NO_SYSTEM_PATHS=ON
   -DCMAKE_CXX_STANDARD_LIBRARIES="-L/tmp/zlib/lib -L/tmp/bzip2/lib -lz -lbz2"
   -DLZMA_INCLUDE_DIR=/tmp/lzma-include -DLZMA_LIBRARY=/tmp/lzma-lib/liblzma.so`;
   run with `LD_PRELOAD=/tmp/bzip2/lib/libbz2.so
   LD_LIBRARY_PATH=/tmp/boost/lib:/tmp/bzip2/lib:/tmp/zlib/lib`.
6. Extract EcmSpy (`innoextract EcmSpy_Mono_2.0-Setup.exe`) →
   `python3 scripts/extract_ecmspy_catalog.py --setup … --app …`
   (inside GuzziOnBoard) regenerates the catalog byte-for-byte.

Tests: GuzziOnBoard full suite **2071 passed / 7 skipped**, ruff clean,
`node --check` clean **[V]**.
