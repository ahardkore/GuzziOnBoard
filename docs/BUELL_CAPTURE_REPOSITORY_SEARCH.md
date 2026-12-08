# Buell capture repository search — 2026-12-07

## Result: useful captures exist

**The earlier suggestion that repository captures were unavailable was too broad.**
This search located a public, source-reported same-bike EEPROM pair plus runtime
logs and historical EEPROM fixtures. The strongest lead is XBTune's owner data
for a **2005 XB9SX / BUEIB**. It is suitable for further offline comparison;
it is not independent proof of ECU hardware identity, full firmware, calibration
safety, a correct programming session, or interruption recovery.

No target code, downloaded HTML/JavaScript, vendor binary, or ECU operation was
executed. Raw third-party captures remain in ignored `_reference/` storage,
not in the patch. The owner README calls its calibration **private** despite the
files being publicly retrievable; no redistribution permission is inferred.

## Search coverage and limitations

- **35 recorded search queries:** 19 repository searches (including README search),
  11 REST code-search attempts, and five successful issue searches. One code
  query was rate-limited and is recorded as an error, not a negative result.
- **34 pinned default-branch trees** enumerated without GitHub tree truncation,
  including **19 fork trees**. These are path inventories, not a claim that every
  source line in every repository was manually reviewed.
- Fork/release metadata examined for EcmDroid, ecmsim, XBTune, the community fuel
  maps and the XB12X logger. Listed releases were application packages, not
  separately identified capture bundles; release binaries were not executed or
  exhaustively unpacked.
- **58 selected blobs downloaded**; size, Git blob SHA-1 and SHA-256 verified.
  Capture comparisons and counts are reproducible by the offline audit below.
- Searches capped at 100 hits. Broad ECU-prefix queries match unrelated encoded
  data and often exceed that cap. Repository metadata search alone misses files,
  so code search, complete candidate trees, fork comparison and provenance docs
  were also used.
- This is not an exhaustive search of all Git refs/history, arbitrary archives,
  issue comments/attachments, external forums, or the entire internet. Network
  access here is limited to the approved GitHub/package hosts. No complete
  timestamped tester/ECU wire transcript or btsnoop capture was located in the
  inspected candidates; that is a scoped search result, not proof of absence.
- Legacy `gh search code` was unavailable; REST search was used. An initial issue
  query also needed the API's explicit `is:issue` qualifier. Those failures were
  not treated as zero-result searches.

The [search catalog](../experiments/tuning-installers/buell-capture-search.json)
contains all 34 repository commit pins, query outcomes/limits, selected path
history, and every fetched artifact's URL, Git blob ID, size and SHA-256. The
[verification output](../experiments/tuning-installers/buell-capture-evidence.json)
records equality, duplicate groups and runtime-log extents.

## 1. Best lead: XBTune owner EEPROM pair and riding logs

Repository pin: [`kz6fittycent/XBTune` at `dee79084c93b2a310df9e82d44df42a93983c5a9`](https://github.com/kz6fittycent/XBTune/tree/dee79084c93b2a310df9e82d44df42a93983c5a9).

The [owner fixture README](https://github.com/kz6fittycent/XBTune/blob/dee79084c93b2a310df9e82d44df42a93983c5a9/tests/fixtures/owner/README.md)
reports these captures from the first test bike, a 2005 XB9SX/BUEIB:

| Artifact under `tests/fixtures/owner/` | Size | Source description / observed result |
| --- | ---: | --- |
| `BUEIB_20261014-162837.xpr` | 1,210 B | EcmDroid Fetch → Save, same ECM/day as XBTune dump |
| `BUEIB_xbtune.xpr` | 1,210 B | XBTune dump described as a verified read |
| `BUEIB_20261014-231006.csv` | 508,472 B | Source-reported running-engine log; 1,043 data rows, 72 columns |
| `BUEIB_20261015-200748.csv` | 353,641 B | Source-reported warm ride/poor link; 691 data rows, 72 columns |
| `idle.csv` | 110,253 B | Source-reported running-engine idle log; 221 data rows, 72 columns |
| `ecmdroid_values.toml` | 1,578 B | Source-reported values read from EcmDroid's Setup screens |

Direct artifact links:
[ECMDroid save](https://github.com/kz6fittycent/XBTune/blob/dee79084c93b2a310df9e82d44df42a93983c5a9/tests/fixtures/owner/BUEIB_20261014-162837.xpr),
[XBTune dump](https://github.com/kz6fittycent/XBTune/blob/dee79084c93b2a310df9e82d44df42a93983c5a9/tests/fixtures/owner/BUEIB_xbtune.xpr),
[owner golden tests](https://github.com/kz6fittycent/XBTune/blob/dee79084c93b2a310df9e82d44df42a93983c5a9/crates/xbtune-core/tests/owner_golden.rs).

**Independently checked in this workspace:** the two downloaded images are
byte-identical, both 1,210 bytes, CRC-32 **`3b54974e`**, SHA-256
**`9893eedaf637109c9ff6d69d7f6d266c8ab39ae1208f7a0147ffcd0d4359bd0f`**.
The CRC matches the value in `owner_golden.rs`. The selected path history returns
commit `83953c61bac6…`, dated 2026-10-14, subject “Owner golden data: bike dump and
EcmDroid save of the same BUEIB.” Git history dates and README assertions remain
source claims, not independent witnessing of the acquisition.

The size matches the EcmSpy BUEIB **extended EEPROM** layout (1,206 normal + 4
extra bytes). It does not establish full processor firmware. Distinct filenames
and tool names do not by themselves prove independent acquisitions; the project
explicitly reports their origins, while this investigation verifies only the
published bytes. The CRC is a file fingerprint, **not** a recovered ECU calibration
checksum. The CSV audit checks record widths, not the physical truth or scaling
of sensor values. No raw calibration bytes or location/device identifiers are
reproduced in this report.

**What this unblocks:** source-attributed cross-tool snapshot equality, extended
layout/export fixtures, decoder regression candidates, and comparison to the
reported Setup/map expectations. Resolve the README's privacy/reuse status before
redistributing the calibration. Do not manufacture a full expected version or
hardware identity to feed the earlier synthetic snapshot schema.

## 2. EcmDroid: historical EEPROM and runtime fixtures

Repository pin: [`ecmdroid/ecmdroid` at `2f17d29f5b08f67fb357ee8f2ec21e7ae930343e`](https://github.com/ecmdroid/ecmdroid/tree/2f17d29f5b08f67fb357ee8f2ec21e7ae930343e).

[Fixture directory](https://github.com/ecmdroid/ecmdroid/tree/2f17d29f5b08f67fb357ee8f2ec21e7ae930343e/app/src/androidTest/resources)
and [EEPROM tests](https://github.com/ecmdroid/ecmdroid/blob/2f17d29f5b08f67fb357ee8f2ec21e7ae930343e/app/src/androidTest/java/org/ecmdroid/TestEEPROM.java):

| File | Bytes | Observed scope |
| --- | ---: | --- |
| `BUEIB.eeprom` | 1,206 | Normal EEPROM extent; four-byte extra page-zero region is absent |
| `BUE2D.eeprom` | 3,796 | Extended-size-compatible extent, including 40 bytes beyond the 3,756-byte normal layout |
| `BUEIB_log.bin` | 1,552,007 | `BUEIB` prefix + 13,982 complete records of four-byte timestamp and 107-byte reply frame |
| `BUE2D_log.bin` | 299,272 | `BUE2D` prefix + 2,153 complete records of four-byte timestamp and 135-byte reply frame |
| `BUE2D_log.msl` | 80,106 | Text converter fixture; not an independent wire capture |
| `BUEIB.bin`, `RT_BUEIB.bin`, `RT_BUEIB242.bin` | 107 each | All three are byte-identical runtime samples, despite different names |

Both binary logs have zero trailing bytes under the runtime-record format used
by the inspected converter. Follow-up disassembly/source comparison and byte validation confirm these are
**complete addressed ECU reply frames**, including delimiters, ACK status and
transport XOR; the corresponding host requests are absent. The
[runtime validation report](TUNING_BUELL_RUNTIME_FINDINGS.md) now checks those
properties rather than only record alignment. Neither result proves freshness,
request correlation or physical identity. Earlier payload-only descriptions
were incorrect and are superseded.

**Provenance correction:** XBTune's `docs/PROVENANCE.md` describes its copied
`BUE2D.eeprom` as 3,756 bytes without page zero. The actual downloaded EcmDroid
and XBTune copies are both **3,796 bytes** and byte-identical (SHA-256
`fed76f75179a2a5c46e411506a73f1834a9dda1dab31621fff07c4bab5f5a4bd`).
Treat the bytes as observed and that prose as stale/inconsistent. An extended
length alone does not authenticate the last 40 bytes' acquisition.

## 3. ecmsim and XBTune copies are not independent captures

[`ecmdroid/ecmsim` at `949444bd63e946882d14d3a9f59b43e5c3b6779e`](https://github.com/ecmdroid/ecmsim/tree/949444bd63e946882d14d3a9f59b43e5c3b6779e)
ships `src/main/resources/logs/BUEIB.bin` (307,364 bytes, 2,769 aligned runtime
records) and `BUE2D.bin` (299,272 bytes). Its README calls for prerecorded logs;
these files drive a simulator. Its BUE2D log is exactly EcmDroid's BUE2D log.

XBTune's `tests/fixtures/ecmdroid/` reuses the same BUE2D binary/text logs. Its
222,005-byte `BUEIB_log_2000.bin` is exactly the prefix of EcmDroid's BUEIB log:
five-byte ID plus 2,000 timestamp/reply-frame records. It is not a second ride.
The copied EEPROM and 107-byte runtime fixtures likewise have duplicate hashes.
The verification inventory records all six identical-artifact groups found in
the selected set, rather than treating mirrored fixtures as corroboration.

[`icclab/ecmdroid` at `431bd19ddc98d7f13cf9586653f2155ffad9ef9b`](https://github.com/icclab/ecmdroid/tree/431bd19ddc98d7f13cf9586653f2155ffad9ef9b)
also has simulator images `BUEIB.xpr` (1,210 B) and `BUE2D.xpr` (3,796 B).
These have different hashes from the selected EcmDroid fixtures; simulator use
and distinct bytes do not establish independent real-world acquisition.
None of the 19 additional fork trees exposed a new candidate blob under the
inspected capture/log/fixture paths and extensions compared with the base trees.
That fork result does not cover every possible hidden format or history.

## 4. Community EEPROM collection: useful but weak provenance

[`fvct5/buell-fuel-maps` at `03e6f0c0b59d7064585534249085e2ba05c15ea3`](https://github.com/fvct5/buell-fuel-maps/tree/03e6f0c0b59d7064585534249085e2ba05c15ea3)
has **22 text files and one `.epr`** in year/model folders. Selected 2008/2009/X1
text files and the X1 binary were fetched. Headers such as the 2008 stock file's
`BUEOD0CB 06-04-07` and page-marked hex data provide leads, not verified fitment.
`X1/2000 X1.epr` is 1,072 bytes; size must not be used to assign a family/variant.

The [README](https://github.com/fvct5/buell-fuel-maps/blob/03e6f0c0b59d7064585534249085e2ba05c15ea3/README.md)
explicitly says files were gathered from riders, may be corrupt/nonworking, and
warns against burning a whole EEPROM. Record these as unverified community
calibrations, not known-good originals or safe maps. No broad licensing or
redistribution grant is inferred from public availability.

## 5. Other leads inspected

| Repository / scope | Disposition |
| --- | --- |
| `pacdavid1/buell-xb12x-logger`, `45a762442fb3018500f9dcc789725d4383de4332` | Documents real rides, but `sessions/`, CSVs and logs are deliberately ignored as personal data. No standalone capture file identified in this tree. The 7.3 MB standalone viewer was also fetched: static parsing confirms it is exactly the template plus JSON with 19 selectors and 14 XML definitions, not a bundled ride/EEPROM snapshot. No HTML/JS executed. |
| `gkostolny/ecmdroid-ios`, `8bdf53090f417be5c74b0761438a0f497f99cea0` | Port, definitions and integration-test tooling; inspected tree exposes no new raw capture candidate. |
| `nijine/buell-logger`, `fe3597dbe35bff73555f75a210cd3a7fb4d00376` | DDFI logger code, no capture file identified. |
| `nijine/buell-temp-controller`, `7f1c4a0e67bc3efd01e5967e621ed2bfa7274239` | Temperature-controller code, no capture candidate identified in the small tree. |
| `jortgon72/Buell-Telemetry`, `e41a2c124dc385da340d962831b61702411b2e94` | Small Android project, not a published capture collection. |
| `strykeroz/SmartyKAT`, `a4cf245d8d5ec611e16ddf5618b51c979d0708e0` | Arduino/Buell display tooling; no raw capture candidate identified. |
| `stoat/ecmspy-mono`, `1a949a5fba694a239b49de2ede5c6ccb9315449d` | Containerization/tooling lead, not a capture source in the inspected tree. |
| `feb027/ECUSniff`, `3496e8070d9ae3e27be2166c0bcff782999322ff` | General acquisition/tool research; keyword match did not establish a Buell capture artifact. |
| `mbaynes90/buelldocs`, `mbaynes90/buellchat` | Name collisions/unrelated application trees; not evidence for Buell ECU captures. |

The pinned GuzziOnBoard research already cites XBTune's physical-test claims.
This pass verifies retrievable artifacts and byte relationships; it does not
claim first discovery of those projects or independent physical reproduction.

## Effect on the Buell blockers

**Now available:** a source-reported cross-tool BUEIB snapshot pair, running/ride
logs, runtime decoder fixtures and normal/extended EEPROM extent examples.
“No repository captures available” is no longer a valid blanket blocker.

**Still not established:** exact ECU part/HW/calibration identity for the user's
bike, full firmware coverage, calibration-integrity/authentication algorithms,
full timestamped transport conversations, interruption recovery, independent
bench readback and qualified calibration validation. No readiness gate is changed.
The next useful offline task is to validate decoder and snapshot handling against
these pinned artifacts, preserving the incomplete BUEIB normal-only fixture and
not fabricating missing page-zero bytes or full-version/acquisition metadata.

## Reproduction and verification

See the [README](../experiments/tuning-installers/README.md#public-repository-capture-search).
The offline audit checks the 58 cached artifacts against both Git blob identity
and SHA-256, verifies the owner pair/CRC, duplicate groups and trimmed-log prefix,
counts runtime/CSV records, and confirms the large viewer's definition-only
substitution without executing it. Source claims stay explicitly separate from
those checks. No Rust/Android/iOS suites or vendor/hardware execution was performed.

The complete local Python suite now has **63 passing tests**, including five
new fixtures for artifact identity, changed caches, path escape rejection,
runtime record alignment and explicit catalog/report limits. The actual downloaded
artifact verification is a separate completed audit, not synthetic unit evidence.

Performance of the completed offline artifact check (fresh wrapper, warm cache):
wall **0.160 s**, CPU **0.158 s**, peak child RSS **70,044 KiB** via `wait4`.
Network-search/download elapsed time, CPU/process-family memory and agent token
costs were not measured as a whole; no cold or equivalent-work baseline exists.
No performance improvement is claimed.

## Repository-backed Buell gap continuation

The [source-boundary continuation](TUNING_BUELL_REPOSITORY_GAPS.md) verifies 26 selected blobs
from five pinned repositories. Two reviewed, hash-pinned XB12X Python methods
run only against in-memory stubs: short-reply zero filling, a 17-byte chunk
overshoot and safe-range verification promoted to full-image session state are
reproduced. A separate source-derived model illustrates mixed-generation reads
with unchanged reported version; it is not an upstream Rust runtime reproduction.
Full-version session guards and differing page-zero policies are retained.
All 203 tests pass. No source application/module, serial port, vendor binary or
ECU operation was executed; no upstream patch or physical recovery is claimed.
