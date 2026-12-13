# What the vendor tools give GuzziOnBoard, and what they do not

A short companion to [Rexxer PWG III](REXXER_PWG_RESEARCH.md). That page records
what the Rexxer installer contains. This one records the accounting question:
after opening Rexxer, TunerPro and EcmSpy, **what actually changed in this
project** — stated as measurements, including the parts that are zero.

The rule applied throughout: a vendor naming a family is evidence that a
checksum exists somewhere in the trade. It is not a region, not an algorithm, not
a store address and not a test vector, and it must never move a readiness number.

## What was added

| Change | Where | What it is |
| --- | --- | --- |
| The measured Rexxer getter census | `docs/REXXER_PWG_RESEARCH.md`, `web/rexxer-reference.json` | 83 getters of 88 methods, replacing a table that shared no name with the shipped DLL |
| Vendor corroboration, reported but not counted | `catalog/vendor_checksum_corroboration.json`, `tune_readiness.vendor_checksum_corroboration()` | records that Rexxer names `iaw7SM` / `iaw5SM` / `iaw15M` |
| SAE J1979 Mode 01 scaling | `catalog/sae_j1979_decode.json`, `protocol/j1979.py` | 15 PIDs with the standard formula, so a generic OBD read returns °C and rpm instead of bytes |

## What was deliberately not added

**No checksum algorithm from Rexxer.** `PWGChecksum.dll` names 83 families
including `get_marelli_iaw7SM`, but every getter has `il_size = 0` — they are
`extern` P/Invoke properties — and the only native import, `Cktrl.dll`, is not in
the installer. The suite's sole region-length symbol is the flat token
`CKS_LENGHT`. There is nothing here to port, and claiming otherwise would put a
number into `checksum_regions.json` that no evidence supports.

**No seed/key from Rexxer.** The unlock exists, but as `getseed` / `auth` /
`unlock` SOAP operations against `http://www.alientech.to/`. The key is computed
for the vendor's customers by the vendor's server. That is a licence boundary.
It is recorded as an architectural fact in the research page and it is not a gap
in this project's technique.

**No Buell data from EcmSpy.** The 14 calibration databases GuzziOnBoard ships
(`catalog/ecmspy_buell.json`, 5,030 items) were already extracted from the same
installer, pinned to the same SHA-256, in an earlier pass. Re-extracting them
found nothing new, which is the correct outcome and worth writing down rather
than quietly re-deriving.

**No XDF checksum schema from TunerPro.** `tunerpro.py` already documents the
`<XDFCHECKSUM>` field offsets and the writer's attribute order from the 6.0.540
binaries, and already records that `SUM1.0` includes the store field in its sum.
The audit corroborated that independently — the free and RT editions ship a
byte-identical `TPChecksumPlugin.dll` — but did not add a finding.

## Why J1979 scaling was the one thing worth wiring

The generic OBD paths return the ECU's reply bytes and stop. That is the right
default for a read-only, bike-agnostic session, but it left a gap with no honest
occupant: a caller wanting a coolant temperature had to know the formula
privately, and `protocol/triumph_daytona.py`'s own docstring admits its gauge
formulas "were not compared with the bike's dash."

The scaling table closes that gap without asserting anything about a motorcycle.
It is the published SAE J1979 arithmetic, transcribed from the 105-channel
catalog inside TunerPro's `ELM327PlugIn.dll` and checked row-by-row against that
module's formula strings. A decoded value is therefore *correct arithmetic on
the bytes received* and nothing more:

* which PIDs exist is decided by the ECU's Mode 01 support bitmap, which the
  session already enforced and still does;
* whether a sensor reads true is out of scope and is stated as such in the
  `basis` field of every decoded value;
* a PID outside the table is refused rather than passed through raw.

`read_scaled` / `read_scaled_all` are additive. No existing call path changed
behaviour, which is why the full suite's pass count moved by exactly the number
of tests added.

## The measurement

| | before | after |
| --- | ---: | ---: |
| `tunable_offline` | 12 | **12** |
| `profiles` | 46 | **46** |
| `flash_open` | 0 | **0** |
| full suite | 2563 passed, 7 skipped | **2575 passed, 7 skipped** |

`tunable_offline` is unchanged because none of the three applications contains
Guzzi calibration data. Rexxer names the families; it does not describe their
regions. The 7SM geometry in `xdfs/checksum_regions.json` remains this project's
own derivation from a measured image, and the new corroboration entry says so by
carrying `computed_in_installer: false` next to the vendor name.
