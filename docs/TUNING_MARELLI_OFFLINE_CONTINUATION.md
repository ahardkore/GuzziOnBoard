# Marelli continuation: bounded family passes

Date: 2026-12-07. Physical validation remains excluded by request. These are
software-only research passes, not family support or programming authorization.

## Progression and stopping rules

A pass moves on when its selected source-backed question is answered or lacks
an attributable implementation/input. This does **not** mean all possible public
sources or all routines in an installer are exhausted. Further evidence reopens
a pass. Missing specifications are not relabeled as merely unrun validation.

| Family/pass | Work completed here | Remaining implementation/evidence boundary |
|---|---|---|
| Buell DDFI | Prior capture-backed offline import/archive workflow | Exact identity, calibration integrity, full firmware and recovery contracts; no claim every static method has been adjudicated |
| 15M / 15P / 15RC (15x) | 43 synthetic checksum/admission/correction scenarios | No stock attributable capture here; no Rexxer native body; exact variant and session applicability remain open |
| 59M / 5AM (5x model) | 9 synthetic program-frame sum scenarios | Frame value is not a stored-image checksum or complete programming sequence |
| 7SM | 15 synthetic checksum/complement/file-gate scenarios | File gate and checksum success do not establish ECU admission or recovery |
| MIUG3 | 4 synthetic program-frame sum scenarios | No invented stored checksum, repair field or authenticated session |
| 11MP / MIUG4 | Static transport-metadata contradiction isolated | Actual adapter dialect/framing, application semantics, memory geometry and recovery remain unverified |

The original catalog also includes 11MP before 15M. The continuation first
followed the existing 15M installer investigation and its available checksum
source through related routines, then returned to that earlier unclosed entry.
No catalog capability gate or upstream file was changed. No claim that all
families have been exhausted is made.

## 1. Correct the 15M scope distinction

The earlier [15M report](TUNING_15M_FAMILY_FINDINGS.md) establishes that Rexxer's
named native checksum body is missing from the examined distribution. It does
**not** establish absence of every available 15x checksum implementation.

At the already pinned GuzziOnBoard commit
`250a7e7ae45c628d358191cd272e2bfa76615edc`,
`guzzionboard/ecu_image_checksums.py` includes a separate GuzziDiag-derived 15x
implementation plus 5x, 7SM and MIUG3 routines. Its SHA-256 is
`f8701cccf7b2c9b24de14aaa8ddb42e6c5fdb93d3a5c77602ac38a7223ae90e4`.
Its own provenance says writer disassembly and synthetic instruction emulation,
not confirmation against a stock read. This source is not the missing Rexxer DLL.

The new [simulation harness](../experiments/tuning-installers/marelli_checksum_sim.py)
executes only that hash-pinned, reviewed **Python research module**. Unlike the
prior static installer passes, this does execute Python source; it does not run
vendor binaries, import transport packages, open a port or export images. Source
bytes are bounded and checked before compilation, and the checked bytes are
executed directly, avoiding a check-then-reopen race. This is a provenance gate,
not a hostile-code sandbox. No duplicate production checksum implementation is
introduced. Synthetic buffers exist only in memory.

[Saved evidence](../experiments/tuning-installers/marelli-checksum-simulation.json)
contains **71 scenarios**, not 71 independently observed ECU behaviors:

- **15x, 43:** first-non-FF scan boundary/fallback, distinct stored and sum-bound
  alignment, BE16 sum/correction behavior, correction-word-only mutation,
  idempotence, covered faults, marker and extent rejection. Seven inputs cover
  fallback and first non-FF offsets 0x1000/107F/1080/10FF/1100/3FFF. A separate
  word-sum expression checks repaired synthetic images, but this is mathematical
  model agreement, not independent recovery of the underlying algorithm.
- **5x, 9:** both 0x40000 and 0x50000 extents, bytes immediately before/at both
  sum boundaries, plus wrong extent. Results remain report-only with no `ok`.
- **7SM, 15:** checksum and complement, checksum-word mutation scope,
  idempotence, both sum-range boundaries and excluded gaps, file metadata label,
  first/last jump-table gate failures and wrong extent.
- **MIUG3, 4:** excluded/included sum boundaries and wrong extent, again
  report-only without an invented stored checksum.

Two limits are deliberately preserved as successful *counterexample checks*:

1. `repair_marelli_15x` can calculate a correction on a marker-invalid image;
   subsequent verification still rejects it. Repair is not file admission.
2. A 7SM checksum may pass while its jump-table file gate fails. Consumers must
   retain both facts rather than elevate checksum success into admissibility.

These are observations of existing owner semantics, not newly reproduced ECU
faults or upstream bug fixes. No repair output is written to disk.

## 2. Next family: 11MP and shared MIUG4 metadata

The pinned profiles and `docs/GUZZIDIAG_BINARY_ANALYSIS.md` describe `ATSP 6` as
ISO 9141-2 and explicitly say it is not ISO 15765-4. That interpretation conflicts
with python-OBD's explicit ELM327 protocol table:

| ELM selector | python-OBD `_SUPPORTED_PROTOCOLS` symbol |
|---|---|
| 3 | `ISO_9141_2` |
| 6 | `ISO_15765_4_11bit_500k` |

Reference: [python-OBD elm327.py, pinned commit](https://github.com/brendan-w/python-OBD/blob/a378bdd81d58c67d08050e4244173a9a7dbda73d/obd/elm327.py),
SHA-256 `3345448e90124a5bcd6b062e48db7fc7f37d5671c87f1585e36d5e0504911d5e`.
This is source-level corroboration of standard ELM numbering, not a substitute
for a controller capture or vendor dialect specification. It invalidates the
reasoning that *selector 6 itself* establishes ISO 9141-2. It does not independently
verify the reported binary command trace, actual bus bitrate, KWP/UDS services,
framing configuration or behavior of `STP 33` / `ATP2 33`. Those dialect commands
are retained verbatim and not interpreted using the ELM table.

The [static comparator](../experiments/tuning-installers/elm_protocol_review.py)
parses the reference table as AST without executing python-OBD. It checks complete
input hashes and compares both unchanged pinned profiles. The
[metadata evidence](../experiments/tuning-installers/elm-protocol-review.json)
records the contradiction, unknown actual ECU transport, and false physical/read/
write gates. It does not silently correct a source snapshot or enable anything.
Memory geometry cannot be derived from diagnostic identifiers or an ELM selector.

## 3. Search boundary

GitHub indexed queries in this pass found no qualified stock 15x capture:
`IAW15M extension:bin` and repository query `IAW15M` each returned zero;
`15M extension:bin` returned 736 results (first 30 inspected, noisy content);
`15RC extension:bin` returned 13 noisy results;
`filename:15M extension:bin` returned 31 (first 30 metadata results were unrelated
model weights, USB/controller firmware and other data);
`filename:15RC extension:bin` returned zero. Repository query `guzzi maps`
returned one unrelated support-network map. No candidate binary was downloaded.
These searches are limited indexed leads, **not** proof of absence from GitHub,
other filenames, branches, archives or the web. No stock-capture validation is
claimed; synthetic results are kept separate.

## Reproduction and checks

From the repository root, using the existing restored pinned GuzziOnBoard tree:

```sh
.venv/tuning-installers/bin/python experiments/tuning-installers/marelli_checksum_sim.py \
  _reference/tuning/gob-snapshot/GuzziOnBoard-250a7e7ae45c628d358191cd272e2bfa76615edc/guzzionboard/ecu_image_checksums.py \
  --check experiments/tuning-installers/marelli-checksum-simulation.json

# Restore the small reference source as data, not an installed dependency:
gh api 'repos/brendan-w/python-OBD/contents/obd/elm327.py?ref=a378bdd81d58c67d08050e4244173a9a7dbda73d' \
  --jq .content | base64 -d > _reference/tuning/python-obd-elm327.pinned.py

python3 experiments/tuning-installers/elm_protocol_review.py \
  _reference/tuning/python-obd-elm327.pinned.py \
  _reference/tuning/gob-snapshot/GuzziOnBoard-250a7e7ae45c628d358191cd272e2bfa76615edc/guzzionboard/catalog/ecus \
  --check experiments/tuning-installers/elm-protocol-review.json

.venv/tuning-installers/bin/python -m unittest discover -s experiments/tuning-installers -q
```

All **188 tests** pass, including eight new harness/comparator tests. They cover
saved outputs, provenance rejection before execution, wrong sizes, duplicate or
unsupported AST declarations, and model-expectation failure propagation. The known
dnfile compressed-integer warning remains visible. Full checksum evidence and
metadata CLI comparisons, compilation and whitespace checks pass; no physical validation is part of these checks. No equivalent-work
performance baseline or token measurement exists; no speedup claim is made.

Next uncompleted scope: broader family-specific session/error/definition analysis,
including 11MP/MIUG4 dialect/source reconciliation. The checksum pass does not
exhaust those separate questions. Fresh attributable captures or specifications
can reopen any blocked row; external evidence is not replaced by simulation.

## Repository evidence continuation

The [targeted repository search](TUNING_MARELLI_REPOSITORY_SEARCH.md) pins seven repository heads
and 20 selected blobs. It adds 16,554 source-reported diagnostic exchanges,
explicit 5AM synthesized-region accounting and STP 33 implementation corroboration.
All 195 tests pass. Shared lineage, unknown ECU identity and missing memory/recovery
evidence remain explicit; no downloaded source or ECU operation was executed
in this search pass.
