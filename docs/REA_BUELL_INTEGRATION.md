# REA Buell integration handoff

Target baseline: `ahardkore/GuzziOnBoard` commit
`250a7e7ae45c628d358191cd272e2bfa76615edc`.
Research source: `ahardkore/REA` commit `18f4c5e` (the patch manifest gives exact
source/evidence file hashes). This is an integration of offline-tested fixes
and research tools, not a declaration of hardware programming readiness.

## Application changes

- `buell_ecmspy.decode_eeprom`: Map storage uses explicit rows, columns, element
  width and row stride, preserving padding. B3R3D/BUE3D's `elements=1` declaration
  no longer turns the entire map into an enormous scalar and raises OverflowError.
  Output retains `declared_elements`, `computed_cells` and `element_count_agrees`;
  invalid storage is listed as unavailable, with raw bytes retained. These are
  **element-count** discrepancies, not element-width conflicts. All 19 source
  layouts are exercised by synthetic application-level tests.
- `buell_epr.load_read`: an explicit ECM selector that disagrees with a text
  header is rejected before import saving. Explicit binary selection is described
  as caller selection, not incorrectly reported as length-only inference.
- The previously supplied Honda zero-decimal fix is completed across shared
  `maps.py` and its browser counterpart `demo-lab.js`: explicit `decimalpl=0`
  remains distinct from omission for tables, constants and linked-axis labels.
  Synthetic Python/Node parity and existing bundled-definition parity are tested.

Existing decoder validation provenance is retained. No live writer/transport
is enabled or given stronger authorization. No safety gates, confirmations,
readback requirements, firmware gates or research-only XDF flags are removed.
The new map metadata is additive to the existing JSON API and uses its existing
`values` representation; the current UI consumes it without a new endpoint.

## What is included

All application/browser changes, regression tests, packaging declarations,
license attribution, research docs, 38 dependency-closure Python modules and
Buell JSON evidence are supplied in the patch. The archive lives in
`experiments/tuning-installers`; it is excluded from runtime lint reformatting
because its source bytes are hash-indexed, and has its own strict gate.
The runtime wheel includes the application fixes and browser bundle. The source
distribution additionally includes the optional research archive. No extra runtime
Python dependency is introduced.

## Reproduce from a clean source checkout

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev,hardware]'
.venv/bin/python -m pytest -q
```

Node is required for shared Python/browser parity checks. Physical adapters are
not required. The `hardware` extra installs pyserial/python-can so the existing
missing-device test checks its intended error rather than missing dependencies.
Existing optional-provider/platform skips must be reported, not counted as
physical validation. Browser end-to-end/Playwright tests are a separate gate;
Node VM parser parity does not replace them.

Optional full research reproduction:

```sh
.venv/bin/python -m pip install -r experiments/tuning-installers/requirements.txt
# Default is verify-only: no network, and missing inputs produce nonzero exit.
.venv/bin/python experiments/tuning-installers/restore_buell_inputs.py
# Explicitly fetch exact GitHub blob IDs through an already authenticated gh.
# Review owner fixture/privacy notices first; keep all restored inputs ignored.
.venv/bin/python experiments/tuning-installers/restore_buell_inputs.py \
  --fetch --allow-owner-fixtures
.venv/bin/python experiments/tuning-installers/buell_offline_gate.py
```

The restorer supplies every required installer/reference/XDF input, checks byte
count, SHA256 and Git blob SHA1, rejects unsafe/duplicate destinations, and never
executes downloads or overwrites mismatching existing files. Owner-labeled
calibration fixtures require the separate explicit flag. Authentication is
handled by `gh`; never put credentials into this patch or the manifest.
`_reference/`, `.cache/` and the restored installer are ignored. Do not distribute
raw owner calibration fixtures with releases. These are historical inputs, not
fresh ECU acquisitions.

The research gate requires nonempty full discovery and zero skips/errors/failures.
It reports 182 planned/run tests in the original archive; the application test
suite is a separate count. Missing inputs must be restored, not turned into skips.
See [deep source report](TUNING_BUELL_DEEP_SEARCH.md) and
[offline gate](TUNING_BUELL_OFFLINE_GATE.md).

## Packaging check

```sh
.venv/bin/python -m pip install build wheel
.venv/bin/python -m build
# Install the resulting wheel in a separate environment, then:
python -m guzzionboard --selftest
```

Do not merge by blindly applying a patch to a different revision. Use the supplied
`git apply --check` and before/after SHA256 manifest against the named baseline,
then rerun the application, Node parity, research and packaging gates.
A human owner must review the final diff and declare readiness.

## Unchanged scientific/physical boundaries

The examined tuner lookup/write/framing paths are recovered. Executable ECU
firmware was not recovered. Actual MCU interpolation/integrity behavior and
physical interruption recovery remain unknown; version labels are not unique
physical identity. This patch does not claim safe tune values, signed images,
checksum repair, flash readiness or completed physical validation.
