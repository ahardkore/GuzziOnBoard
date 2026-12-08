# Buell research XDF applicability: declaration comparison

2026-12-07. This pass compares the 13 pinned GuzziOnBoard Buell research XDFs
against the EcmSpy installer XML. It is static, read-only analysis, not a physical
map validation, a vendor patch or an editing/programming capability.

## Scope and provenance

GuzziOnBoard source snapshot:
`250a7e7ae45c628d358191cd272e2bfa76615edc`, `guzzionboard/xdfs/buell/*.xdf`.
The existing offline snapshot was reused; no upstream program was executed.
The [saved definition evidence](../experiments/tuning-installers/buell-definition-evidence.json)
pins each XDF's size/SHA-256, the installer identity, selected XML database hash,
parsed intervals/conversions and individual comparison results. Raw owner images
are neither required nor redistributed for this check.

The [analyzer](../experiments/tuning-installers/buell_definition_check.py) reuses
`buell_layout.installer_xml`, `inspect_files` and `dataset`: one owner extracts
installer resources and establishes selectors/page geometry. It uses the existing
XDF resource ceiling and hardened XML parser. It does not load a saved inventory
as a substitute for current input analysis.

This is deliberately a **narrow declaration profile**, not a general XDF engine:
zero base offset, unsigned little-endian defaults, byte/word elements, explicit
unlinked x/y/z storage, the four named primary maps, and equations `X`/`X*0.25`.
Unknown flags, linked selectors, extra storage attributes, unsupported equations,
missing/duplicate identities/axes and inconsistent dimensions are rejected rather
than assigned default semantics. No arbitrary equation is evaluated. The
little-endian/unsigned settings are checked as declarations, not independently
proved native interpretation. Unknown non-storage presentation metadata is not
interpreted. Other XDF families or schemas are outside scope.

## Results

| Examined coverage | Result |
| --- | --- |
| Research XDF files | 13 |
| Primary map tables | 52 (front/rear spark and fuel in each file) |
| Table/axis declarations compared | 156 |
| Region size vs selected installer extended size | All 13 equal |
| Addresses, element widths, storage extents and selected affine equations | All 156 agree with corresponding source declarations |
| Table rows, columns and row strides | All 52 agree |
| Source `elements` count vs XDF cell count | Four conflicts, all in B3R3D |
| Storage within normal EEPROM region | All 156 fit; none requires page-zero extra bytes |

The file-name selector is resolved against the actual installer selector table;
the selected database is retained, not inferred from equal image lengths. This
checks that source declarations agree under that selection. It does not prove a
five-character ID applies to every full ECU software/calibration variant.

### B3R3D conflict: cell counts versus `elements=1`

The selected `B3R3D.xml` has the following primary map declarations:

| Map | File offset | Rows × columns | Size in bytes | Declared `elements` |
| --- | ---: | ---: | ---: | ---: |
| Spark front | 2,048 | 10 × 18 | 180 | 1 |
| Spark rear | 2,228 | 10 × 18 | 180 | 1 |
| Fuel front | 2,408 | 16 × 20 | 320 | 1 |
| Fuel rear | 2,728 | 16 × 20 | 320 | 1 |

The research XDF agrees with offsets, dimensions, byte widths, sizes, strides
and affine conversion, but its cell counts are 180/320, not 1. The output retains
four failed `elements` comparisons. No field is silently rewritten, no single
source is promoted to truth, and no claim is made about how every vendor consumer
uses the conflicting field. A source typo is plausible, not established by this
comparison alone. Full-version matched captures/independent map semantics or a
consumer trace are still needed to adjudicate it. The affected definition must
not gain readiness solely because its address range fits.

### Row padding is part of storage, not an editable map cell

BUECB, BUEGB and BUEIB front/rear fuel maps have one padding byte per row in these
declarations. A contiguous `rows * columns` interpretation is therefore wrong.
For BUEIB front fuel, the offset is 870, shape 12 × 13, row stride 14 bytes.
The last cell's exclusive end is 1,037, while the declared storage exclusive end
is 1,038. The full storage is 168 bytes, but only 156 bytes are cells. Both ends
are preserved separately; the final padding byte is not silently made a cell.
The test specifically pins this distinction and compares source `skip=1` to the
XDF's 112-bit row stride. No actual map bytes were changed.

## What this closes—and what it does not

This pass closes a bounded **cross-source declaration consistency check** for
the 13 examined files and detects the four conflicting counts. It also makes
padded-row storage explicit. It does not establish physical axes, ordering,
limits, fuel units, measurement accuracy, endian correctness in a consumer,
checksum/signature algorithms, complete firmware, full-version applicability,
wideband/dyno validation or safe flashing. Equal declarations can share the same
original error and are not independent physical confirmation.

`--check` means the regenerated evidence matches the saved report, **not** that
all comparisons passed: the saved four conflicts are intentional evidence.
`programming_authorized` remains false. No runtime/provider integration or vendor
fix was made; the [completion ledger](TUNING_BUELL_COMPLETION_STATUS.md) remains
binding.

## Reproduce and validation

```sh
PYTHONPATH=_reference/tuning/python python3 experiments/tuning-installers/buell_definition_check.py \
  _reference/tuning/gob-snapshot/GuzziOnBoard-250a7e7ae45c628d358191cd272e2bfa76615edc/guzzionboard/xdfs/buell \
  --check experiments/tuning-installers/buell-definition-evidence.json
PYTHONPATH=_reference/tuning/python python3 -m unittest discover -s experiments/tuning-installers -q
```

**111 tests pass**, including ten new tests for real declarations, saved evidence,
B3R3D conflicts, padded strides, unknown profile semantics, invalid dimensions,
region overruns, duplicate/missing/linked axes, missing/ambiguous source names,
drift reporting and the actual check CLI. All eight saved evidence checks match.
Python compilation, whitespace and local report links pass. The known dnfile
warning remains visible. No physical or vendor runtime verification occurred.

Warm-input fresh-wrapper completed definition check (`wait4`): wall **0.627 s**,
CPU **0.624 s**, peak child RSS **58,828 KiB**. No equivalent-work baseline or cold
run; agent token costs and memory beyond the non-spawning child are unmeasured.
No performance improvement is claimed.

## Consumer follow-up

The [map-consumer continuation](TUNING_BUELL_MAP_FINDINGS.md) now resolves the
specific count choice in `Map.Populate3DByteMap(DataSet, byte[])`: it computes
rows × columns and does not consume the conflicting map-level `elements` field.
The declaration conflict remains in saved evidence; this conclusion applies to
that consumer, not every path. Real cached-image observations also retain four
BUE2D maps with ambiguous RPM-axis order instead of trimming bins to fit a claim.
