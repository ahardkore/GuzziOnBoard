# GuzziOnBoard patch — the 7SM checksum region, plus what the vendor tools yielded

**Status: six patches, verified end to end on a fresh clone.** This directory
supersedes `../guzzionboard-patch/`, which held only the first two.

Ten earlier patches from an earlier session were destroyed by a sandbox reset
and are not recoverable here: K-Line/ISO 9141-2 opt-in, the IAW 7SM chain
verification, the MTune installer audit, XDF bounds enforcement, channel
plausibility, thermistor transfer curves, and the installer-contents audit. No
branch on `ahardkore/GuzziOnBoard` contains them. That loss is unchanged by this
work and is not papered over.

## The patch series

| #    | Patch                                                  | What it does                                                                                                     |
| ---- | ------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------- |
| 0001 | `7SM-declare-a-measured-checksum-region-without-touch` | The authored overlay that makes a 7SM tune buildable, plus the program-frame report route                        |
| 0002 | `evidence-the-7SM-definition-now-carries-geometry-so-` | The two evidence tripwires the overlay legitimately invalidates                                                  |
| 0003 | `rexxer-replace-the-withdrawn-family-table-with-the-m` | Replaces a 108-name family table that shared **no name** with the shipped DLL with the measured 83-getter census |
| 0004 | `readiness-report-vendor-checksum-corroboration-witho` | Records that Rexxer names `iaw7SM`/`iaw5SM`/`iaw15M` as evidence, outside every count                            |
| 0005 | `demo-regenerate-stale-exports-after-the-corroboratio` | Regenerates the pinned demo export after 0004                                                                    |
| 0006 | `obd-decode-Mode-01-replies-with-the-standard-SAE-J19` | SAE J1979 Mode 01 scaling so a generic OBD read returns °C and rpm instead of bytes                              |

## What 0003 fixes, and why it mattered

`web/rexxer-reference.json` shipped 108 ECU-family names to the workspace UI, and
`docs/REXXER_PWG_RESEARCH.md` called the 84-vs-108 count discrepancy "unresolved"
because "the source DLL is unavailable here". The DLL was in the installer the
whole time. Read out of it:

|                                         |  count |
| --------------------------------------- | -----: |
| getters declared in `PWGChecksum.dll`   | **83** |
| names the old table claimed             |    109 |
| claimed names that exist in the DLL     |  **0** |
| real getters missing from the old table | **83** |

Not one name overlapped. The old vocabulary (`get_marelli_4aa`,
`get_bosch_motronic_5.2`, `get_siemens_simos_3.1`) does not occur anywhere in the
payload; the real one has no dots (`get_marelli_iaw7SM`, `get_bosch_edc15_vag`,
`get_siemens_ms41`). Whatever that table was, it was not this installer's export
list, and it was being served as though it were.

The census is pinned by DLL size (11,782 B) and SHA-256 in both the doc and the
JSON, and 0003's test re-derives the index from the doc on every run.

## The finding that matters for GuzziOnBoard

`PWGChecksum.dll` really does contain `get_marelli_iaw7SM` and
`get_marelli_iaw5SM` — the exact two families this project computes program-frame
checksums for. That corroborates the family split, and it was invisible before
because the old table listed neither.

It buys **no arithmetic**, and 0004 states that in the data rather than in prose:

- all 83 getters have `il_size = 0` — they are `extern` P/Invoke properties;
- the only native import is `Cktrl.dll`, which the installer does not ship;
- the suite's only region-length symbol is the flat token `CKS_LENGHT`.

So `catalog/vendor_checksum_corroboration.json` carries
`computed_in_installer: false` next to every vendor name, and
`readiness_report()` puts the whole thing in a top-level
`checksum_corroboration` key — outside `summary` — so it cannot be misread as a
count of working checksums. The 7SM geometry in `xdfs/checksum_regions.json`
remains this project's own derivation from a measured image.

The seed/key layer is likewise real and remote: `getseed` / `auth` / `unlock` are
SOAP operations against `http://www.alientech.to/`. The vendor computes the key
for its customers. That is a licence boundary, recorded as an architectural fact,
not a gap in technique.

## Why 0006 exists

The generic OBD paths returned raw reply bytes. That is defensible for a
read-only, bike-agnostic session, but `protocol/triumph_daytona.py`'s own
docstring admits its gauge formulas "were not compared with the bike's dash", so
callers had nowhere honest to get a scaled value.

0006 adds 15 PIDs with the published SAE J1979 scaling, transcribed from the
105-channel catalog inside TunerPro RT 6.0.540's `ELM327PlugIn.dll`. Every row was
re-derived from the module's own formula string before being trusted, which
caught two errors of mine: Timing Advance is unsigned with `-64` in the formula
(not a signed field), and PID `0x14` is an O2 sensor with two sub-fields rather
than a plain fuel trim.

The assertion stays small on purpose. A decoded value is correct arithmetic on
the bytes the ECU sent: which PIDs exist is still decided by the ECU's Mode 01
bitmap, whether a sensor reads true is out of scope and stated in every value's
`basis`, and a PID outside the table is refused rather than passed through raw.

## What was checked and found already done

EcmSpy's 14 calibration databases (5,030 items) were already extracted from the
same installer and pinned to the same SHA-256 in
`catalog/ecmspy_buell.json`. Re-extracting found nothing new.
`tunerpro.py` already documents the `<XDFCHECKSUM>` field offsets and the
`SUM1.0` stored-field behaviour. The audit corroborated both independently — the
free and RT editions ship a byte-identical `TPChecksumPlugin.dll` — and added no
finding, which is recorded rather than quietly re-derived.

## Apply

The commands below describe the original verification target only. **Do not run them
against an already-updated checkout**: the series is preserved here as provenance, and
its six top-level patches have now been applied to the current working tree. The v3–v7
subdirectories are later research snapshots, not additional patches in that six-patch
series.

Original reproduction target:

```bash
git clone https://github.com/ahardkore/GuzziOnBoard.git
cd GuzziOnBoard
git checkout e37a4bd
git -c user.email=you@example.com -c user.name=you am -3 /path/to/000*.patch
```

## Verified

| Check                                                  | Original report                     | Current checkout                         |
| ------------------------------------------------------ | ----------------------------------- | ---------------------------------------- |
| Apply of the six top-level patches                    | **6/6 applied** on `e37a4bd`        | **6/6 applied** with `git apply`         |
| Full Python test suite                                | **2575 passed, 7 skipped** (372 s)  | **2577 passed, 7 skipped** (328 s)       |
| Biketune audit Node tests                             | Not reported                        | **6 passed**                              |
| PyInstaller desktop artifact build                    | Not reported                        | Blocked: system `libpython3.11.so.1.0` is absent |
| Original source-tree comparison                       | **identical** (`fb104cad…`)         | Not applicable to this integration       |
| XDF library                                           | 130 definitions                     | unchanged                                |
| `tunable_offline` / `profiles` / `flash_open`         | **12 / 46 / 0** — unchanged         | unchanged                                |

## Known limits, stated plainly

- **The 7SM checksum is verified on the file; nothing is verified over the
  wire.** 0001 makes a build _self-checking_, not _flashable_.
- **5AM, MIU1 and MIU G3 checksums are sent in the programming frame**, not stored
  in the image. The app computes and displays the value, but
  `verifiable_offline` is `False` because only the ECU can accept or reject it.
- **The 7SM region was measured on one image**, `hw310-6404DB51-2016Tuono-stock.bin`,
  720,896 bytes, sha256 `680517fbe4aef526e938bb3e0c2671416d7a673d14f352beceec9f851425fe4a`.
  That digest is confirmed independently in the shipped source
  (`guzzionboard/ecu_image_checksums.py` ~line 966) and in
  `docs/GUZZIDIAG_BINARY_ANALYSIS.md`. The image was not available for this
  rebuild, so the arithmetic was re-verified against the constants and the
  verifier, not against the bytes.
- **`tunable_offline` does not go up.** None of Rexxer, TunerPro or EcmSpy
  contains Guzzi calibration data. Rexxer names the families; it does not describe
  their regions.
- **The Rexxer census is metadata, not behaviour.** No `get_<ecu>` was executed,
  and whether any computes a correct checksum for its ECU is still open — that
  question lives in `docs/CHECKSUM_PLUGINS.md`.
