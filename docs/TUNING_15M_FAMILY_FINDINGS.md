# Marelli IAW 15M: installer-backed family investigation

**Continuation:** the [Marelli offline pass](TUNING_MARELLI_OFFLINE_CONTINUATION.md)
separately exercises the existing GuzziDiag-derived 15x checksum implementation.
The missing Rexxer native body below is not absence of every 15x implementation.

Date: 2026-12-07. **Installer research pass complete; family support remains
blocked.** This report does not claim that the family tuning workflow is
completed. Static evidence cannot satisfy the physical validation requirements
in the [pinned family inventory](https://github.com/ahardkore/GuzziOnBoard/blob/250a7e7ae45c628d358191cd272e2bfa76615edc/docs/TUNING_GAPS_BY_FAMILY.md).
No installer, downloaded component, Windows assembly or ECU operation was run.
No service was contacted. GuzziOnBoard runtime and capability gates were not changed.

## Provenance and scope

Inputs are the repository-root `SetupRexxer-EVO-User.exe` and its 28 installed
payloads, statically extracted with archive checksum verification. Full input,
payload, selected method-body and instruction evidence is retained in
[`evidence.json`](../experiments/tuning-installers/evidence.json), now schema 3.

| Payload | Bytes | SHA-256 |
| --- | ---: | --- |
| `PWGChecksum.dll` | 11,776 | `061ddf8e0f8df1f863e3daccdbecbc0bccae9d1cf00f1c5a9ce2375da8e00723` |
| `PWGResources.dll` | 154,624 | `d52b8debda38edf7d168522192b14d2e8104accf91499da0a21ffdbcded6c536` |

Offsets below are dncil method-body offsets (including header), not file offsets.
The selected call chain is a wrapper contract, not proof of a reachable UI choice
for every installed product/license, an ECU response, or native ABI correctness.

## Questions closed by the new trace

### 1. Which selector reaches the named 15M routine?

`CKS.CalcolaChecksum`, token `0x06000058`, RVA `0x2098`, switches directly on
argument 1, `Formula`, at body offset `0x000d`. Zero-based selector **3** targets
`0x019a`. That block passes `Mod`, `Length`, and `RequestModify` to
`get_marelli_iaw15M` at `0x019f`; the wrapper's `Ori` argument is not passed by
this block. The wrapper declaration is:

`int CalcolaChecksum(int Formula, byte[] Mod, byte[] Ori, int Length, bool RequestModify)`

Its metadata signature is `200508081d051d050802`. The imported method's signature
is `0003081d050802`: `int (byte[], int, bool)`, declared stdcall, entrypoint
`get_marelli_iaw15M`, module `Cktrl.dll`, RVA zero. These are **managed metadata
facts**, not evidence of native buffer ownership, safe lengths, mutation behavior,
checksum ranges or ECU applicability. The native implementation is not present
as an installed payload in this extraction. Unhandled switch selectors reach
`ldc.i4.m1` at `0x06a9`; this is not a substitute checksum implementation.

### 2. Is there an intended acquisition path for the missing DLL?

Yes. `StaticGlobals.DownloadDLLs`, token `0x06000096`, RVA `0x8a40` in
`PWGResources.dll`, supplies package string `PWG3dll` at `0x0023`, calls
`MakeSignature` and `MakeDownloadList`, then explicitly tests entry names against
`PWGChecksum.dll` (`0x008d`) and `Cktrl.dll` (`0x00a0`). Those names take the
startup-directory destination branch at `0x00c7`; other names use the supplied
path plus `GetFileName`. Missing/different local files can reach `DownloadFile`
(`0x0120`) and `WriteAllBytes` (`0x0151`). Existing-file comparison reads the
entry's `MD5` field. This does not establish current service availability,
authenticity, entitlement, package contents, or post-download validation elsewhere.

This provides a concrete explanation for how the product *can obtain* the named
dependency without shipping it as an installed payload. It does not prove it was
actually downloaded on any machine, nor exhaust embedded/nested resources.
An authorized, attributable offline copy of that package is the next required
input; a DLL from an unrelated version is not interchangeable evidence.

### 3. How does the caller publish a corrected buffer?

`PWGDBDiff.ChecksumCorrection`, token `0x06000020`, RVA `0x417c`:

- At `0x0012–0x0021`, requests `StartupPath + "\\DLL\\"` through `SetDLLPath`.
- At `0x0026–0x0034`, copies supplied original and modified lists to arrays.
- At `0x003b–0x0043`, passes the selector, modified copy, original copy,
  **original array length**, and caller's modification flag to `CalcolaChecksum`.
- At `0x0048–0x0054`, returns the status and replaces the caller's modified list
  with the modified array only when status is **greater than zero**.

The native 15M call receives the original array's length with the modified array.
There is no length-equality check in this selected method. This is a boundary
that a replacement implementation must validate; without native code/caller
preconditions it is not a reproduced out-of-bounds defect. Likewise, positive
status is only the wrapper's publication rule, not proof of a valid checksum.

`CKS.SetDLLPath`, token `0x06000057`, RVA `0x2068`, calls imported
`SetDLLPath_DS` at `0x000d`, discards its integer result and catches an exception,
reads/discards its message, then returns. Thus a normal managed return does not
prove the path was accepted. Do not interpret this as a silent checksum success:
`CalcolaChecksum` itself has no selected exception handler. The downloaded DLL's
startup-directory placement and the requested `\\DLL\\` path are both observed;
without the native method they cannot establish a loader/path bug or the meaning
of that path parameter.

## Family-specific definition review

The pinned GuzziOnBoard corpus has six `15M_`-prefixed definitions (two Ducati,
four Moto Guzzi), individually hashed in
[`xdf-id-evidence.json`](../experiments/tuning-installers/xdf-id-evidence.json):

- `ducati/15M_Ducati_750SS_V2.28.xdf`
- `ducati/15M_Ducati_M900_V1.0.xdf`
- `moto_guzzi/15M_428_00_GuzziDiag_V2.28.xdf`
- `moto_guzzi/15M_61600.381.00_Cali_V2.52.xdf`
- `moto_guzzi/15M_EEPROM_V1.01.xdf`
- `moto_guzzi/15M_GuzziDiag_V2.32.xdf`

Their selector populations contain 140 type-3 axes, all with nonempty link IDs;
76 also retain own-address attributes. The EEPROM definition has no embedinfo
selector. These counts do not establish an ambiguity or displayed failure, nor
make an EEPROM definition a full firmware definition. Earlier shared-XDF work
on selector precedence remains relevant; family names and matching file sizes
must not be used as image identity.

## Disposition against every shared family requirement

| Requirement | Result from these inputs | Still required before closure |
| --- | --- | --- |
| Exact ECU/variant and image identity | Named 15M import only; no attributable ECU/image pair | Exact HW/SW/calibration identity and primary fitment evidence |
| Full geometry and repeatable backup | Caller-provided length, not physical geometry | Complete original, memory regions, verified read/error behavior |
| Definition semantics | Six definition leads and selector populations retained | Exact image matching, scaling/axes/limits and fixture validation |
| Checksum/authentication | Selector, argument contract and dependency-acquisition boundary recovered | Authorized matching native dependency plus independent image/checksum fixtures; admission/authentication evidence |
| Programming/recovery/readback | No complete family-specific workflow established by the selected trace | Full session, interruption recovery, voltage/state constraints, bench validation |
| Calibration validation | No measured calibration evidence in this pass | Qualified wideband/dyno, mechanical and legal validation |

**No row is fully satisfied.** The next family cannot honestly be declared
operationally complete using these installer inputs alone. Keep the baseline
`15m` profile's physical session, read and write gates disabled. Existing upstream
15x handshake/decoded-buffer checksum research must not be confused with this
unavailable Rexxer calibration checksum routine.

## Validation and reproduction

Use the commands in the [experiment README](../experiments/tuning-installers/README.md).
All **29 tests pass**, including new real-artifact regressions for selector 3,
metadata contracts, download method anchors, path handling and publication gate.
Both inventories compare equal to fresh output. Python compilation and whitespace
checks pass. These tests run the Python analyzer, not the vendor target code.

Completed checks on warm inputs/cache: installer audit wall **2.597 s**, CPU
**2.676 s**, peak child RSS **167,868 KiB**; census wall **0.513 s**, CPU
**0.513 s**, peak child RSS **26,124 KiB**. Measured with a fresh wrapper and
`wait4` per command. No equivalent-work baseline, cold run, process-family peak
beyond these non-spawning children, or token-cost measurement; no speedup claimed.

## Follow-up: embedded-dependency search and stopping condition

The missing dependency was also sought beyond installed filenames. A separate
[resource census](../experiments/tuning-installers/resource-evidence.json),
produced by `resource_probe.py`, now accounts for **all 39 xtinno-emitted entries**
(28 installed payloads plus 11 auxiliary/metadata entries). Every entry has a
size, SHA-256 and raw bounded DOS/PE-header candidate scan. For PE files the
probe additionally records and bounds-checks every embedded CLR manifest
resource span, with names, sizes, digests and raw candidate offsets:

- **93 embedded CLR resources**, zero external manifest resource references.
- No bounded raw PE-header candidates in those 93 resource spans.
- Only `embedded/uninstaller.exe` has nonzero-offset PE-header candidates in
  the raw emitted entries: offsets 655116, 661260 and 665356. They are header
  candidates, not identified checksum implementations or fully validated images.
- No new 15M implementation was recovered. The named import and service-download
  trace remain the positive dependency evidence.

This is **not an exhaustive absence proof**: the probe does not recursively
unpack compressed/encrypted/serialized content, identify arbitrary machine code,
or reverse engineer the auxiliary uninstaller. It does not deserialize .NET
objects. dnfile emits `invalid compressed int: leading byte: 0xe3` while parsing
this corpus; this warning is retained rather than suppressed. Resource directory
bounds/length checks and the inventory comparison pass, but the warning prevents
any claim of flawless general metadata decoding.

All **32 tests pass**, including real-corpus accounting and truncated/unbounded
header fixtures. The new resource inventory matches fresh output; Python
compilation passes. Tests still do not execute vendor or ECU code.

**Stopping condition:** there is no evidenced calibration checksum body here to
implement. Further wrapper analysis cannot substitute for it. To continue toward
actual resolution, supply an authorized offline `Cktrl.dll` from a matching
Rexxer package (preferably its matching package manifest/version and related DLLs),
plus attributable original/modified image fixtures with known checksum results.
Do not provide account credentials. Native recovery would still leave exact
variant, geometry, authentication and bench/recovery validation requirements open.
Until those inputs exist, this family is explicitly **blocked**, not resolved.

Resource inventory check measurement (fresh wrapper, warm inputs/cache): wall
1.774 s, CPU 1.900 s, peak child RSS 105,184 KiB (`wait4`). No equivalent-work
baseline or cold run; process-family memory beyond the non-spawning child and
agent token costs are unmeasured. No performance improvement is claimed.
