# Buell write verification: native evidence and scoped fault simulation

2026-12-07. The user authorized simulated validation. This pass supplies a
**software-only state/fault model**, not physical validation, a protocol emulator,
a vendor patch, or an integrated ECU writer. No serial port, socket, ECU,
downloaded program or vendor target code was executed. No physical programming
readiness flag is enabled.

## 1. New static finding: a failed verification can reach a success message

SHA-pinned `Eeprom.dll` from `EcmSpy_Mono_2.0-Setup.exe`:
`Ecm.BurnDiffs`, token `0x06000124`, RVA `0xe034`. Full selected IL, method hashes,
exception regions and input/payload identities are in
[`evidence.json`](../experiments/tuning-installers/evidence.json).
Offsets here include the IL header.

### Normal data

- `0x00fb`: calls `BurnByte`; `0x0102`: calls `FetchByte`.
- `0x0107`: compares the two returned values, branches to `0x0122` if equal.
- Otherwise logs “verification failed” and **leaves to `0x0216`** at `0x011d`.
- `0x0216` begins the extra-data decision. If there is no extra-data work, it can
  reach `0x0440`, then the success message at `0x044f`.

The mismatch skips the remaining normal-byte loop rather than forcing a failure
result. Extra-data processing may still fail independently; this is a reachable
static success path, not a claim that every mismatch always reports success.

### Extra data

- `0x0301`: calls `BurnByte`; `0x0320`: calls `FetchByte`.
- `0x0325`: branches to `0x0340` on equality.
- Otherwise logs “verification failed” and **leaves to `0x0440`** at `0x033b`.
- `0x0440–0x044a` updates the activity dialog. There is no conditional guard before
  `0x044f`: `INFO: Successfully burnt EEPROM changes into ECM`.

Thus the extra-data mismatch also has a direct false-success reporting path.
The read-cache update instructions are on the equality branches, not the mismatch
branches. This report does not claim that failed readback updates that cache.
Neither path was exercised against Windows or an ECU; the regression tests inspect
actual artifact IL and branch targets.

## 2. Readback is not a calibration checksum

`Ecm.BurnByte(int,byte)`, token `0x06000123`, RVA `0xded4`, calls `SendBytes` at
`0x00b1`, discards its return at `0x00b6`, and returns the requested value at
`0x0127–0x0128`. `BurnDiffs` compares that requested value with `FetchByte`.
The return alone is not evidence of successful programming or integrity.

`SerialLink.SendBytes`, selected tokens `0x06000031/32`, limits the payload to
16 bytes, builds the request from caller-supplied data, calculates transport XOR
(`0x017a` in token `0x06000032`), expects a nine-byte reply and calls `SendRequest`
at `0x01bd`. These selected host paths show byte transfer, XOR and readback—not
a recovered calibration checksum algorithm. No claim is made that the ECU has
no internal checksum, signatures, admission checks or other image constraints.
The available identical owner snapshot pair cannot reveal an algorithm simply
because its file CRC matches; known calibration changes and attributable integrity
behavior are still needed.

## 3. Executable state/fault reference

[`buell_transaction_sim.py`](../experiments/tuning-installers/buell_transaction_sim.py)
is an independently written, synthetic byte-array model. It has no serial/socket
adapter, emits no wire commands, writes no files, and cannot program a real ECU.
It does not execute or emulate the vendor method bodies. Its reference host logic
expresses stricter acceptance rules motivated by the observed reporting defect:

1. Reject a changed model preimage before attempting any change.
2. Record an attempted offset before the modeled mutation, preserving ambiguity
   if the operation times out after changing memory.
3. Confirm an offset only after equal modeled byte readback.
4. Stop on mismatch, timeout, power cut or cancellation. Do not automatically retry
   an ambiguously completed mutation or fabricate rollback.
5. Require a final full-image observation, including unchanged locations, before
   `verified_in_model`. Late cancellation or unavailable final read is not success.

The model deliberately exposes its persistent memory as an **oracle for the test**.
That oracle is not knowledge a real host gains after a disconnect. Preimage checks
here compare the model memory directly; physical acquisition, framing, security,
admission, clocks, write granularity and device endurance are not modeled.

### Completed simulation matrix

The [saved output](../experiments/tuning-installers/buell-transaction-simulation.json)
contains **24 scenarios** over a 32-byte synthetic image with three changed bytes:

- Timeout before mutation, timeout after mutation, power cut after mutation,
  dropped write, incorrect byte readback and cancellation before the next write,
  each injected at all three changed-byte positions (18 cases).
- Happy path, changed preimage, cancellation before final verification,
  unavailable final read, unrelated late memory change, and forged observations
  (six cases).

Faults can leave unchanged, partially changed or fully changed model memory.
The host receipt distinguishes attempted from confirmed offsets and never turns
an ordinary fault/cancellation into success. It makes no automatic recovery claim.
A final read error can leave target-equal model memory **unverified**; cancelling
late can leave target-equal memory **cancelled**. Memory equality and authorized
completion are deliberately not the same fact.

### Important counterexample: simulation cannot supply authentication

The `forged_reads` case acknowledges writes without applying them and returns the
expected byte/full-image observations. The reference host reports
`verified_in_model`, while the independent model oracle shows the original memory
unchanged. The output explicitly records **one observational gap**.

This is an expected counterexample in the tests, not a passing safety result or
an assertion that a particular Buell ECU behaves maliciously. It demonstrates
why successful readback under assumed responses cannot establish authentic ECU
state, independent acquisition or physical recovery. No additional synthetic
case can prove facts that are absent from the model. Simulation is valuable for
logic/fault coverage, but cannot honestly be relabeled as physical validation.

## 4. Gap disposition after this pass

| Gap | Evidence/result | Status |
| --- | --- | --- |
| Vendor reporting after unequal byte readback | Exact IL mismatch-to-success branches retained | Source diagnosis closed; vendor/upstream fix not implemented |
| Acceptance of partial/cancelled/ambiguous operations | Explicit receipts, stopped attempts and final observation requirement | Exercised in this synthetic reference only |
| Late cancellation/final-read failure/unrelated changed byte | Matrix stops success despite prior confirmed bytes | Simulated behavior covered |
| Power-loss rollback/recovery | Partial model state preserved, no automatic retry/rollback | Failure accounting modeled; physical recovery unresolved |
| Transport vs calibration integrity | XOR and requested-byte/readback trace pinned | Distinction established; calibration algorithm unresolved |
| Authentic observations | Forged-response counterexample retained | Observational/authentication gap remains |
| Full firmware, variant applicability, limits and calibration quality | No new attributable physical evidence | Unresolved; simulation does not close these |

The newly implemented acceptance rules do not patch EcmSpy or integrate a
GuzziOnBoard runtime change. Claiming all gaps closed would conflate documentation,
local reference behavior and actual controller support. The existing capability
gates remain unchanged.

## Reproduce and verification

```sh
python3 experiments/tuning-installers/buell_transaction_sim.py \
  --check experiments/tuning-installers/buell-transaction-simulation.json
PYTHONPATH=_reference/tuning/python python3 experiments/tuning-installers/audit.py \
  --check experiments/tuning-installers/evidence.json
```

**89 tests pass**: three additional real-artifact tests cover verification branches,
requested-byte return semantics and transport XOR/limits; twelve new simulator
methods include an actual CLI check and the expected forged-read counterexample.
The installer evidence and simulation output match regenerated results. The
existing resource-probe warning remains visible, not suppressed. No vendor or
hardware runtime execution was performed.

Warm-input, fresh-wrapper completed checks (`wait4`): simulation wall **0.055 s**,
CPU **0.055 s**, peak child RSS **17,068 KiB**; installer audit wall **2.796 s**,
CPU **2.923 s**, peak child RSS **177,856 KiB**. The expanded audit is not equivalent
to earlier smaller method selections. Cold runs, agent token costs and
process-family memory beyond these non-spawning children are unmeasured; no
performance improvement is claimed.
