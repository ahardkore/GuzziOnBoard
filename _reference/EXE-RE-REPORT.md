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
- Calculator modes (string order = XDF `calculationmethod` 0..3):
  detect-only / calculate / calculate+confirm / debug. Debug log
  `c:\checksum.log`, header
  `| ## |           DESCRIPTION            | S ADDR | E ADDR | C ADDR |  FOUND   |   CALC.  |`,
  row templates incl. `Find CRC32 Seed Table Offset` and
  `32bit sum … %6X + %6X` (ME7 ships 15 rows).
- Honda XDF example pinning the enum: `pluginmoduleid`
  `49524f4e-504f-4e59-524b-000000000000`, `datastart 0x0`,
  `dataend 0x3FFFF`, `storesizebits 0x8`, `storeaddress 0x3FFF8`,
  `method 0x0` **[R]**.
- `SUM1.0` (`calculate_sum10`): accumulate step only — stored-field
  exclusion and byte order remain unconfirmed; the earlier signature
  that accepted and ignored `store_addr`/`little_endian` was removed.
- **XDFTABLE `flags`** **[R]**: writer VA `0x589890` (`this+0x234`,
  `%X`), reader VA `0x590d79`/`0x590e2f` (raw int); no bit test in
  `0x588000–0x591000` → round-tripped no-op. Library census: `0x0` ×3040,
  `0x30` ×1349, `0x10` ×7, absent ×52; `<XDFFLAG>` is a separate titled
  bit-toggle (90/128 files).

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
