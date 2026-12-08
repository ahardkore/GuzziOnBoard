# Buell definition database cross-check and axis-count disposition

**Current correction:** database counts and comparisons below are unchanged.
The display-blocker disposition in section 5 is superseded by the
[axis-resolution findings](TUNING_BUELL_AXIS_RESOLUTION.md): repeated monotonic
bins allow lossless display reversal without trimming or authorizing interpolation.

2026-12-07. Read-only comparison of the pinned EcmDroid SQLite asset with the
installer XML. This continues the [map-consumer findings](TUNING_BUELL_MAP_FINDINGS.md).
No ECU, vendor executable, downloaded script, SQL script or extension was run.
SQLite parses an in-memory copy using fixed analysis queries; no database/image
file is written.

## 1. Restored inputs and new provenance

The ignored reference cache was absent at the start of this pass. All 58 existing
catalog artifacts were restored through GitHub's Git Blob API and their sizes
and SHA-256 hashes checked. The existing offline audit additionally checks Git
blob hashes. The pinned GuzziOnBoard source snapshot was restored and the prior
saved evidence outputs revalidated. The six pinned direct Python dependencies
were installed in the ignored `.venv/tuning-installers` environment; foreign
source code was not executed.

New input: `ecmdroid/ecmdroid` commit
`2f17d29f5b08f67fb357ee8f2ec21e7ae930343e`,
`app/src/main/assets/ecmdroid.db.gz`, Git blob
`c160548b23e5a4b2fdfd9204acfca681d1265671`.
The [supplementary manifest](../experiments/tuning-installers/buell-db-inputs.json)
pins repository, commit, path, size, SHA-256 and Git blob identity without
modifying the historical 58-artifact capture catalog. The compressed asset is
262,074 bytes; its SQLite contents are 904,192 bytes. Neither binary is vendored.

This database is **another declaration source, not independent physical evidence**.
The already pinned `README.db` describes conversion from EcmSpy database exports.
Agreement can therefore reflect common ancestry rather than independent discovery.
The repository revision pins available bytes, not their authoring date or a
controller's actual calibration version.

## 2. Exact comparison coverage

[`buell_database_check.py`](../experiments/tuning-installers/buell_database_check.py)
reuses the existing hash-verifying artifact reader and installer extraction/XML/
geometry owners. The four primary map names come from the existing definition
comparator. It resolves an exact EEPROM selector to one database category and
resolves each map/axis uniquely within that category. It does not join unrelated
records merely because their numerical IDs or storage lengths happen to match.

For each of 19 installer selectors it compares four maps and their x/y axes:
**228 row comparisons**, including repeated references to shared axes. Compared
facts: offset, size, element count/width, rows, columns, skip, scale, translation,
type and source-local unique ID. Both source values and per-field comparisons
remain in the [saved database evidence](../experiments/tuning-installers/buell-database-evidence.json).

| Result | Count/disposition |
| --- | --- |
| Exact selectors examined | 19 |
| Map/axis row comparisons | 228 |
| Normal/extended geometry differences | 0 |
| Rows with semantic declaration differences | 8, all `elements` under BUE3D/B3R3D |
| Rows with only source-local identity differences | 12, all under B2RIB |
| Other compared-field differences | 0 |

The output deliberately distinguishes **semantic declaration differences** from
**source-local identity-only differences**. A different ID is not by itself a
storage mismatch, foreign image, or invalid definition. The CLI's successful
`--check` means saved evidence matches current analysis, not that all declarations
are equal or a controller is ready to program.

## 3. BUE3D/B3R3D counts: database supports rows × columns

Both selectors refer to installer `BUE3D.xml`. For each selector the four primary
maps differ as follows:

| Map | Installer `elements` | EcmDroid DB `elements` | Rows × columns |
| --- | ---: | ---: | ---: |
| Spark front | 1 | 180 | 10 × 18 |
| Spark rear | 1 | 180 | 10 × 18 |
| Fuel front | 1 | 320 | 16 × 20 |
| Fuel rear | 1 | 320 | 16 × 20 |

That is eight selector-level differing rows but four underlying map declarations,
not eight independent defects. All other compared fields agree, including byte
size, offsets, stride and affine conversion. The database count agrees with both
the research XDF and the primary vendor consumer's rows-times-columns computation
traced in the previous pass. This strengthens the interpretation that the
installer count is stale/inconsistent metadata; it does not establish author
intent or fix every consumer. Both values remain preserved; no vendor/upstream
resource was changed.

## 4. B2RIB identifiers must not be treated as global semantic IDs

Twelve B2RIB comparisons differ only in `uniqueid`, including repeated axis
references. For example:

| Selected object | Installer BUEIB.xml ID | B2RIB-category database ID |
| --- | ---: | ---: |
| Timing/Spark front | 577 | 9815 |
| Timing/Spark RPM axis | 204 | 9812 |
| Timing/Spark load axis | 197 | 9811 |

Every compared storage, shape, count, type and affine field agrees for these rows.
The analyzer preserves both identities rather than copying one over the other,
using bare IDs across categories, or falsely labeling the rows incompatible solely
on that basis. Applicability still requires explicit selection; this is not a
claim that equal fields authenticate a physical controller.

## 5. BUE2D zero bins: no justified active-count reduction

The BUE2D database declarations retain **14 spark RPM-axis elements** and
**20 fuel RPM-axis elements**, exactly as in the installer and research XDF.
Selected primary-map/axis rows agree in every compared field. The `eeoffsets`
column list is retained in evidence; it has no separate `active_elements` field.
That observation is limited to this schema and these selected declarations,
not an absence proof for active-bin metadata elsewhere in host code or firmware.

Consequently, this new source does **not** justify reducing the cached fixture to
10/17 RPM bins simply because four/three decoded entries are zero. Zero trimming
would be a guess, not recovered active-bin semantics. The previous four BUE2D map
observations remain `unavailable_ambiguous_axis_order`; neither the saved map
output nor its strict normalization policy was changed. This closes the question
of whether the selected pinned database supplies a different count. Actual
inactive-bin meaning/full-version applicability remain unresolved.

## 6. Read-only boundaries and simulated fault checks

- Compressed input is capped at 1 MiB and decompression at 4 MiB plus one detection
  byte, both local resource policies. No unbounded `gzip.decompress` is used in
  the analyzer.
- The in-memory SQLite connection has `trusted_schema=OFF`, `query_only=ON`,
  actual-table ownership checks and `quick_check`. Views cannot substitute for
  the two selected table owners. No target-provided SQL is submitted; no
  extensions, triggers or foreign runtime are intentionally executed.
- Connections close in `finally`, including analysis failures. The tool never
  publishes a partial result as a complete comparison.
- Missing/duplicate selectors, maps or axes fail instead of shrinking coverage.
  Value drift remains a visible difference rather than being normalized away.

This is still a research parser for known pinned inputs, not complete hostile
SQLite containment. Decompression caps do not prove bounded SQL CPU/memory or
block all parser vulnerabilities. Synthetic faults mutate only disposable
in-memory database copies; they never modify the pinned file or an ECU image.
They cover malformed/oversized input, missing/non-table owners, ambiguous selector
resolution, missing axes, numeric drift, write denial and connection closure.

## Reproduce

Restore the single new manifest entry exactly as described for catalog entries
in the [experiment README](../experiments/tuning-installers/README.md): fetch its
Git blob through GitHub, base64-decode bytes into the ignored cache, then let
`read_artifact` check size, SHA-256 and Git blob identity. Do not execute it or
import its SQL as an installation step.

```sh
.venv/tuning-installers/bin/python experiments/tuning-installers/buell_database_check.py \
  --cache _reference/tuning/buell-search/downloads \
  --check experiments/tuning-installers/buell-database-evidence.json
.venv/tuning-installers/bin/python -m unittest discover -s experiments/tuning-installers -q
```

**135 tests pass**, including ten new real-database and in-memory fault tests and
the actual CLI. All ten saved evidence checks match, including the restored
historical inputs. Python compilation, local report links and whitespace checks
pass. The known dnfile warning remains visible. No physical or vendor-runtime
validation was performed; all programming gates remain unchanged.

Warm-input fresh-wrapper completed database check (`wait4`): wall **0.600 s**,
CPU **0.598 s**, peak child RSS **62,924 KiB**. Dependency installation and network
cache restoration are not included. No equivalent-work baseline or cold run;
agent token costs and memory beyond the non-spawning child are unmeasured. No
performance improvement is claimed.
