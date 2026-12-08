# Buell/DDFI: EEPROM layout and backup persistence findings

Static research, 2026-12-07. These findings close layout-consistency and selected
backup-call-chain questions, not full firmware access or physical tuning support.
No installer, vendor assembly, filesystem write routine from the target, or ECU
operation was executed. GuzziOnBoard source and capability gates are unchanged.

## Evidence

- `EcmSpy_Mono_2.0-Setup.exe`, installed `Eeprom.dll`, `files.xml`, and referenced
  database XMLs: exact hashes in the [installer inventory](../experiments/tuning-installers/evidence.json).
- [Layout inventory](../experiments/tuning-installers/buell-layout-evidence.json):
  hashes for input/XMLs, exact raw selectors and declarations, derived sums and
  per-selector comparison results. Generated directly from installer bytes.
- Comparison: `guzzionboard/buell_ddfi.py` at GuzziOnBoard commit
  `250a7e7ae45c628d358191cd272e2bfa76615edc`, `IMAGE_LAYOUTS` only. Source SHA-256
  `ab89f41c2b8dc4d603246645e3d350aa2e6b6a0b27b780425fdf76f107e6f7d0`.
  The analyzer uses AST literal evaluation, not Python execution/import.
- [Earlier response/read-loop findings](TUNING_INSTALLER_FINDINGS.md#5-buell-eeprom-read-order-retries-and-publication-boundary)
  still apply, including retry hazards and cancellation/publication limits.

Method offsets below include the IL header; they are not file offsets.

## 1. Layout producer and aliases are now independently checked

`Ecm.ReadDatabase(string)`, token `0x060000fd`, reads the EEPROM declaration's
`pages` into `_numPages` at `0x0586–0x059a`. It allocates `_pageSizes` with
`_numPages + 1` elements at `0x067d–0x068b`, initializes index zero to zero,
and loads each page/size row by explicit numeric page index at
`0x0703–0x0735`. XML row order does not define page order.

`Ecm.FetchEeprom` reads `size` and `xsize` from the selected `files.xml` row,
allocates a normal buffer of `size`, and an extra buffer of `xsize - size` when
positive (`0x00c6–0x0137`). Its normal-page loop and page-zero treatment were
traced previously. The new consistency check verifies that declared sizes agree
with the actual page declarations rather than assuming the two XML sources agree.

**Observed:** 19 selectors reference 13 distinct database XMLs. Every selector
has `size == sum(pages 1..N)` and `xsize == size + page_zero_size`. Every normal
page from 1 through N is present exactly once, with size at most 256 bytes. All
19 ordered `(page, size)` sequences equal the pinned GuzziOnBoard literal, with
page zero first when present. There are no baseline-only or missing selectors.
This is corroboration of existing source-scoped layouts, not new vehicle fitment.

| Selector(s) | Database | Normal bytes (`size`) | Extended bytes (`xsize`) | Page-zero bytes |
| --- | --- | ---: | ---: | ---: |
| BUEIA | BUEIA | 1056 | 1056 | 0 |
| BUEKA, BUEJA | BUEKA | 1072 | 1072 | 0 |
| BUEGC | BUEGC | 1100 | 1100 | 0 |
| BUECB | BUECB | 1138 | 1138 | 0 |
| BUEGB | BUEGB | 1198 | 1202 | 4 |
| BUEIC, BUEIB, B2RIB | BUEIB | 1206 | 1210 | 4 |
| BUEOD | BUEOD | 2788 | 2820 | 32 |
| BUEWD | BUEWD | 3116 | 3156 | 40 |
| BUEYD | BUEYD | 3232 | 3272 | 40 |
| BUEZD | BUEZD | 3372 | 3412 | 40 |
| BUE1D, B3R1D | BUE1D | 3404 | 3444 | 40 |
| BUE2D, B3R2D | BUE2D | 3756 | 3796 | 40 |
| BUE3D, B3R3D | BUE3D | 3884 | 3924 | 40 |

Selectors and database names are deliberately separate. For example, BUEJA uses
BUEKA and B2RIB uses BUEIB in this installer; similar strings are not authority
to infer other aliases. Neither the sums nor the largest extent demonstrate full
firmware, independently identify an ECU, or prove that all locations are served.

## 2. Binary export is normal data followed by page-zero extra data

`EepromFile..ctor(string, eeprom)`, token `0x06000013`, allocates `_dataBuffer`
using `get_XSize` (`0x00a3–0x00b4`), copies `get_Data` for `get_Size` bytes at
buffer index zero (`0x00f6–0x0114`), and, when `XSize > Size` and `XData` is
nonnull, copies `XData` to buffer index `Size` for `XSize - Size` bytes
(`0x0119–0x0178`). Thus the serialized page-zero extra region follows normal
pages even though the GuzziOnBoard acquisition layout lists page zero first.
Compare page-address semantics as well as serialized order, not just totals.

The constructor also shows a conditional hazard for general callers: when
`XSize > Size` but `XData` is null, it skips that copy, leaving zero-filled extra
bytes. This does not prove that the successful `FetchEeprom` path supplies null
extra data; no such runtime failure was reproduced. A replacement exporter
should require all declared regions and distinguish missing data from real zeroes.

## 3. Backup filenames can collide; writes are not exclusive or truncating

The full selected backup/write chain is now retained in the installer evidence:

| Method | Token | Relevant evidence |
| --- | --- | --- |
| `Ecm.BackupFetchedEeprom` | `0x06000102` | `fetched_` + ECM name + timestamp `yyyyMMdd-HHmm` + `.xpr`; `WriteFile` call at `0x008e` |
| `Ecm.WriteFile` | `0x06000103` | Constructs `EepromFile`, calls `Open` at `0x002f`, then `Write` at `0x00a0` |
| `EepromFile.Open(string)` | `0x06000021` | Constants 4, 3, 0 at `0x0020–0x0022`, then `System.IO.File.Open` at `0x0023` |
| `EepromFile.Write` | `0x06000025` | Checks local data and calls `WriteBinary` |
| `EepromFile.WriteBinary` | `0x06000026` | Writes full `_dataBuffer` at `0x008c`, then closes at `0x00f8` |

The `File.Open` member reference is `0x0a000006`, declared on `System.IO.File`;
the enum arguments mean `OpenOrCreate`, `ReadWrite`, and `FileShare.None`.

**Static diagnosis:** two sequential successful backups with the same backup
path, ECM name, and formatted minute select the same filename. `OpenOrCreate`
does not reserve a new unique name and writes from the beginning of an existing
file. The second backup can overwrite the first; `FileShare.None` prevents a
simultaneous shared open, not later overwrites. Filename uniqueness is not proved
by the success message. No runtime collision was induced.

**Conditional tail risk:** the inspected open/write chain has no truncation or
`SetLength`. If the destination already contains more bytes than the newly
written buffer, a stale tail can remain under standard `File.Open` semantics.
This is not a claim that consecutive backups of a fixed selector normally have
different sizes. It also matters to general `WriteFile` callers targeting an
existing larger file.

`BackupFetchedEeprom` reports false for a null EEPROM or caught `WriteFile`
exception, otherwise reports success. The preceding `FetchEeprom` call site
warns on false after publishing the in-memory object; it does not roll back.
Normal stream closure is present, but atomic replacement, disk durability,
independent file verification and readback are not established by this trace.

**Recommended replacement contract, not an upstream patch:** preserve a complete
validated snapshot; use exclusive unique-name creation for immutable originals;
keep explicit image-region identity/length and a digest; verify the written file
before declaring backup success. An intentional mutable export needs explicit
truncation or atomic replacement, not backup-name reuse. Never weaken checksum,
response-shape or cancellation handling to imitate the source tool.

## 4. Validation and remaining family blockers

The experiment now has **41 passing tests**. New coverage includes real-installer
selector/geometry accounting, explicit alias retention, size mismatch reporting,
missing/duplicate/out-of-range pages, unsafe selectors, XML entity rejection,
nonexecuting AST comparison, ordered-layout mismatch, and managed-artifact IL
anchors for geometry loading and backup writes. This is analyzer verification,
not EcmSpy, GuzziOnBoard runtime or ECU execution. The resource census still emits
the previously documented dnfile compressed-integer warning; it is not suppressed.

Both updated installer/layout inventories match regenerated output. Python
compilation, local report links and whitespace checks pass. Reproduction is in
the [experiment README](../experiments/tuning-installers/README.md).

Warm-input completed checks, each measured with a fresh wrapper and `wait4`:
installer audit wall 2.619 s, CPU 2.744 s, peak child RSS 168,264 KiB;
layout audit with baseline comparison wall 0.493 s, CPU 0.493 s, peak child RSS
58,392 KiB. No cold run, equivalent-work baseline or token measurement was taken;
process-family memory beyond these non-spawning children is unmeasured. No
performance improvement is claimed.

These close source-layout consistency, serializer region ordering and selected
backup persistence questions. Full firmware geometry, primary ECU/variant
identity, image integrity/authentication, stale/delayed-response behavior,
interruption recovery, hardware validation and measured calibration validation
remain open. Buell/DDFI is **not marked operationally complete**.

## Identity/unsupported-reader continuation

The [Buell completion status](TUNING_BUELL_COMPLETION_STATUS.md) adds identity
request/slice evidence and the unsupported reader's template-bound behavior.
It identifies a conditional first-copy page-zero bounds defect and a cancellation
path that can fall through to saving a previous EEPROM object in the UI wrapper.
Those findings are not vendor patches or ECU reproductions. Coverage now totals
45 tests. The full-family ledger explicitly records external evidence required
before any claim of operational resolution.
