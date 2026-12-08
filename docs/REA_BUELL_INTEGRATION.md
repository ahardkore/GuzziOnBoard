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
# Default is verify-only: no network, and missing inputs produce a nonzero exit.
.venv/bin/python experiments/tuning-installers/restore_research_inputs.py
# Explicitly fetch the exact pinned GitHub blobs through an authenticated gh.
.venv/bin/python experiments/tuning-installers/restore_research_inputs.py --fetch
.venv/bin/python experiments/tuning-installers/buell_offline_gate.py
.venv/bin/python experiments/tuning-installers/honda_offline_gate.py
```

`restore_research_inputs.py` is the single restore command for the whole archive:
the A01/Honda, Marelli, multifamily, ELM and Buell caches, plus the 13 pinned
research XDFs and the reviewed checksum/ELM sources, 349 blobs in total. It checks
byte count, SHA256 and Git blob SHA1 for every one, rejects unsafe or duplicate
destinations, never executes a download, and never overwrites mismatching bytes.
It reports its counts as JSON and exits nonzero only when a *public* input is
missing. The individual analysis modules keep their own `--fetch` flags and
`restore_buell_inputs.py` still restores the Buell set alone.

Four proprietary vendor installers (`EcmSpy_Mono_2.0-Setup.exe`,
`SetupRexxer-EVO-User.exe`, `SetupTunerProFree_v6_0_540.exe`,
`SetupTunerProRT_v6_0_540.exe`) are intentionally not part of any restore recipe:
they are not redistributable and are not published on any host a clean checkout
can reach. The script names them under `vendor_artifacts_absent`, verifies their
pinned SHA-256 when a copy is present, and `--require-vendor` makes their absence
fatal.

A checkout without `EcmSpy_Mono_2.0-Setup.exe` still runs the layout, definition,
database, map, compatibility, text-import, tuner-IL and snapshot checks: they fall
back to `experiments/tuning-installers/fixtures/synthetic-ecmspy-payload/`, a
labelled stand-in rebuilt from the declarations this archive pins (19 selectors, 13
database page geometries, the four primary map/axis rows per database). Results
carry `payload_mode: synthetic-payload` and record the installer SHA-256 that was
not verified. Only the checks that read the vendor assemblies themselves defer, and
they say so: 34 installer-evidence tests, 1 resource probe and 1 IL-extraction
comparison skip with `proprietary installer not present`. The Buell gate reports
those under `deferred` and passes as `passed_with_declared_deferral` (188/188 run,
one deferral). The 879-instruction `Map.SearchIndex` interpretation itself still
runs, against the pinned IL evidence.

Owner-labeled calibration fixtures remain behind `--allow-owner-fixtures` in
`restore_buell_inputs.py`. Authentication is handled by `gh`; never put
credentials into this patch or the manifests. `_reference/`, `.cache/` and any
restored installer are ignored. Do not distribute raw owner calibration fixtures
with releases. These are historical inputs, not fresh ECU acquisitions.

The research gate requires nonempty full discovery, exact planned/run equality and
zero failures/errors. It reports 188 planned/run tests in 19 Buell modules; the
application test suite is a separate count. Missing public inputs must be restored,
not turned into skips, and the only tolerated skip names a proprietary installer.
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
