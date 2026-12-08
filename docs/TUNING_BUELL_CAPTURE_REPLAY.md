# Capture-backed offline workflow

## Scope

Physical validation is excluded at the user's request. Existing historical ECU
capture bytes are used for software replay, not presented as new acquisitions.
This delivers an executable read/import → snapshot → temporary archive publication
→ archive readback workflow without an ECU connection. No application integration,
ECU write workflow, vendor binary patch, checksum repair or engine tune is implied.

Implementation: [buell_capture_replay.py](../experiments/tuning-installers/buell_capture_replay.py).
Saved metadata-only results: [buell-capture-replay.json](../experiments/tuning-installers/buell-capture-replay.json).

## Results

| Pinned historical artifact | Bytes | Offline outcome |
|---|---:|---|
| EcmDroid BUE2D.eeprom | 3,796 | Full workflow preserves bytes |
| XBTune owner BUEIB_xbtune.xpr | 1,210 | Full workflow preserves bytes |
| XBTune owner BUEIB_20261014-162837.xpr | 1,210 | Full workflow preserves bytes |
| EcmDroid BUEIB.eeprom | 1,206 | Rejected: expected extended extent 1,210 |

The two owner files are equal historical artifacts, not independent acquisition
proof. Inputs are verified against existing pinned size, SHA-256 and Git blob
identities before replay tests. Raw owner calibration bytes are not redistributed.
Neither a missing page-zero region nor a missing full version is fabricated.
`BUEIB REPLAY` and `BUE2D REPLAY` are explicit caller simulation labels, not
observed controller identifiers. Layout selection remains source-derived.

For each successful replay, page geometry and serialization come from the shared
snapshot owner. Two **simulated copied passes** enter the existing acceptance
contract. The workflow publishes only inside a temporary directory, requires a
synced successful receipt, decodes the resulting archive, and compares the entire
immutable snapshot. Temporary archives are removed on context exit; the input is
never opened for writing. The returned report contains hashes, not raw bytes.

Four injected faults per successful image reject with explicit tagged errors:
second-pass bit flip, short page, cancelled pass and version disagreement.
A deliberate counterexample changes both passes identically: it is accepted.
This is expected and demonstrates why consistency is not authentication or a
controller-specific calibration checksum. No success flag grants programming,
identity, independent acquisition, firmware completeness or physical recovery.

## Run

With the documented analysis dependencies and local ignored reference cache:

```sh
.venv/tuning-installers/bin/python experiments/tuning-installers/buell_capture_replay.py \
  _reference/tuning/buell-search/downloads/ecmdroid/ecmdroid/app/src/androidTest/resources/BUE2D.eeprom \
  --simulation-version 'BUE2D REPLAY'

.venv/tuning-installers/bin/python -m unittest discover \
  -s experiments/tuning-installers -q
```

The CLI extracts the installer layout using its existing owner. Tests also compare
against the retained audited layout inventory and saved replay results. No new
network fetch or target execution is part of replay. The CLI emits a JSON
rejection for expected input/I/O errors; unexpected contract failures remain
failures rather than a successful-looking report.

## Implementation checks and remaining scope

All **180 tests** pass, including four new replay tests, real pinned-input replay,
negative extent admission before publication and saved-result comparison. The
BUE2D replay CLI also completed using freshly extracted installer layout. Python
compilation and `git diff --check` pass. The existing dnfile compressed-integer
warning remains visible. No equivalent-work performance baseline or token-cost
measurement was taken; no efficiency improvement is claimed.

Skipping physical validation does not supply missing specifications. These remain
implementation blockers, not merely unrun validation steps:

- Controller-specific calibration integrity algorithms: no justified repair rule.
- Exact full-version applicability: no authenticated full-version/definition binding.
- Complete firmware acquisition: EEPROM captures do not supply missing firmware.
- Restore/programming/recovery: no established target-specific recovery contract;
  existing transaction fault simulation is not an implementable recovery procedure.
- Calibration quality: no validated engine model or measurements supporting tunes.
- Application/vendor fixes: no selected patch target or source-level integration
  decision; the offline reference does not silently modify vendor binaries.

Consequently this increment completes the capture-backed offline workflow, not
all conceivable ECU functionality. These unknowns cannot be removed by copying a
capture into a simulator. See the [completion ledger](TUNING_BUELL_COMPLETION_STATUS.md)
for the prior source findings and explicitly bounded implementations.
