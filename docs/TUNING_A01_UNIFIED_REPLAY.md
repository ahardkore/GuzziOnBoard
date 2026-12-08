# Honda A01 unified offline programming replay

> [Host transport follow-up](TUNING_A01_HOST_TRANSPORT_RE.md): the original raw serial method and a
> separate checked candidate both complete fragmented-read programming runs.
> All 168 Honda/A01 tests pass; actual USB/serial drivers remain outside the model.

## Current result

The separate entry, startup, relocated-code, worker and transmit experiments are
now composed into **one machine state**. The pinned tuner methods complete all
**3,098 exchanges**, and the resulting flash bytes equal the pinned stock A01
image SHA256:

`c0fb37e60fbf38a8479166a5ef9ca0fdcc8b4f7c37de97f9dadaab1db0da0764`.

**All 160 tests in the Honda/A01 experiment modules pass.** This includes the
storage, engineering-cell, precision, contract-search and writer audits, not
only the newest programming tests.

This closes the earlier *separate-machine/programming-state seeding* gap for the
modeled diagnostic-entry-to-programming flow. It does **not** justify an
unconditional claim that every nonphysical Honda gap is resolved. Full reset
application startup, device-accurate MMIO effects, interrupt-controller context
entry/priority, physical timing and host USB-driver behavior remain outside this
experiment. These are explicit model boundaries, not inferred target failures.

## Executed continuous state

`experiments/tuning-installers/a01_unified_replay.py` reuses the original tuner
bridge and the existing instruction-semantics owner. It does not duplicate the
source writer or introduce a live transport.

1. RAM initially contains `A5` bytes. **Target routine `0x10F4` actually executes**
   its RAM-pattern tests and clear, including the pointer store at `0x807F90`.
   The experiment no longer attributes host-filled zero RAM to a target reset.
   This is the reset RAM routine, not the entire reset-vector/application path.
2. Original tuner formatter/parser sends wake, state queries and ordered
   `PGM` / `-FI`. Existing application receiver/dispatcher instructions execute.
   Application replies still use the separately established buffer boundary;
   the complete boot UART path described below is not claimed for application TX.
3. Target handoff sets `+6FC` and calls `0x52CC`. Its LR is **`0x65A0`**.
4. Startup executes PSW/SPI/SPU setup, reviewed MMIO accesses and the three copy
   loops. The conditional gate is evaluated against explicit register samples.
5. Copied instruction bytes are checked, and the initializer executes at
   **`0x806D48`**. Its saved caller link is still `0x65A0`: no replacement sentinel
   is inserted at the handoff/startup/initializer boundary.
6. The real main-loop frame at `0x4800 + relocation_delta` is entered. Subsequent
   service slices execute **the actual sequence at `0x4804..0x481C` in RAM**,
   including UART configuration, instead of individually selected worker calls.
7. Timer handler **`0x4FEC`**, decrement services and PSW masking code execute at
   copied addresses. Timer `+714` starts at the firmware-produced **`66`** and
   expires after **2,040 supplied timer events**. It is never directly forced to
   zero. Zero counters saturate under the target decrement instructions.
8. Each boot request byte is supplied through the reviewed UART peripheral byte
   register and invokes handler **`0x19F4 + relocation_delta`**. The handler runs
   receiver, parser, reply wrapper, transmitter and action flags. Successful
   completion/echo events use that same handler, not direct calls to a packet
   handler or a host-side copy of the reply buffer.
9. The source parser receives the bytes actually written to register `0x800132`.
   The harness separately compares them with the target-built buffer as an
   invariant; it does not return the buffer in place of those writes.
10. Erase, write, keepalive, aggregate verification and finalization complete.
    Every programming-phase call is checked against accidental fallback to the
    original ROM analysis addresses.

The full run records **9,280 main-loop service slices**, **305,386 UART handler
invocations**, and **15,472 UART transmit-register writes**. Final status polling
returns `0E 05 01 0F DD`. The persistent markers before verification are still
`0096/0096`, preserving the earlier keepalive correction.

## Explicit environment contracts

The following are **not silently solved** by combining the experiments:

- MMIO remains a bounded register-file model at reviewed addresses. Successful
  gate values and error-free byte status are explicit external inputs. Device
  write-one-to-clear semantics and peripheral clocks are not established.
- Timer and UART events are externally scheduled. Firmware handles each event,
  but the interpreter does not implement asynchronous interrupt arbitration,
  priority, full exception context entry/return or a wall-clock frequency.
- Three main-loop service slices follow each boot request. This is a declared
  deterministic schedule, not a measured ECU execution rate.
- Flash-controller leaf results and word EEPROM behavior remain scripted.
- The application diagnostic-entry peripheral state is explicit. The full normal
  application initialization, engine-control tasks and host USB driver are not
  executed. No claim of *complete reset-to-physical-wire* emulation is made.
- No physical programming or recovery outcome is inferred.

These boundaries require an exact MCU/register specification, attributable timing
or captures, or hardware measurement to replace with device-faithful behavior.
A generic M32R instruction simulator establishes neither the exact MCU part nor
its peripherals. Prior public-source searches did not establish those inputs.

## Persistence interruption analysis

`a01_persistence_cuts.py` injects cuts **inside the target persistent worker's
actual write calls**. Each experiment stops the worker immediately, retains the
storage outcome and executes the actual reset marker selector on a fresh
selector machine with explicit zero error flags.

Sixteen cases cover transitions toward `0069` and `0096`, first/second word,
and masks `0000`, `FFFF`, `000F`, `00F0`. Masks are hypothetical supplied outcomes,
not an empirical EEPROM write model. They cover no write, completed write and
mixed-bit examples without assuming that a two-word update is atomic.

Observed selector behavior:

- Only `0069/0069` forces the programming-entry branch.
- A cut between writes can leave **`0069/0096`** or **`0096/0069`**. Neither forces
  that branch; non-`0096` markers set their respective error flags on the ordinary
  selector-return path.
- Injected mixed-bit words also follow their actual comparison/error-flag paths.
- A forced-entry case stops at `0x52CC` before ordinary-path flag writes; its
  initial error flags therefore remain zero.

This resolves what **the selector instructions do for these injected states**.
It does not prove that a real EEPROM can produce each mask or that another
recovery mechanism is absent. In particular, *does not force this branch* is
not synonymous with *physically unrecoverable*.

## Ownership changes and negative tests

- `SessionExperiment` owns default RAM construction, machine options and its
  entry operation; the unified subclass overrides those producing boundaries.
- `Bridge` accepts an explicit target factory and uses the target-owned entry
  operation. Existing source formatting/parsing, request budgets and historical
  evidence remain unchanged.
- Prefix register-file setup has a shared owner reused by the isolated and
  unified experiments. A dedicated UART sink retains exclusive ownership of
  transmit register `0x800132`.
- The common interpreter adds only reviewed `seth`, `or3`, `bgez`, `bltz` and
  explicit link-preserving run boundaries. Relocated byte validation remains
  active at instruction fetch.

Eight new tests cover full source/evidence equality, reset-RAM execution without
preloaded tables, genuine timer expiration/non-underflow, malformed and error
status traffic, actual UART-write return bytes, changed relocated-code rejection,
stalled TX/event budgets, all sixteen persistence-cut cases and fixture identity.

## Artifacts

Under `experiments/tuning-installers/`:

| File | SHA256 |
|---|---|
| `a01-unified-functions.json` | `316521b53cbd06a6469d3c37d2680ecd476f9d2be6dc4336e4c3f793c6c9f929` |
| `a01-unified-evidence.json` | `307575978df15bdda8d4d3ccb065c9bdd08f7ac3d5d2a4ae0fbb5d3b2dc2f326` |
| `a01-persistence-cut-evidence.json` | `8d8bb7019f94d9ff0c6cd1f38d0125073b34db9d594555b8d9b39dcb3f4630e9` |

Code: `a01_unified_replay.py`, `a01_persistence_cuts.py`,
`test_a01_unified_replay.py`. Existing source/image provenance and fixture
regeneration use the same pinned inputs and retained decoder as earlier reports.

## Validation and reproduction

- All **160 Honda/A01 tests passed**, 234.240 s wall, 233.910 s child user CPU,
  0.212 s child system CPU, peak child RSS **88,844 KiB**.
- The narrower 108-test programming run also passed: 142.746 s wall,
  142.648 s user CPU, 0.080 s system CPU, 55,412 KiB peak child RSS.
- Earlier 100-test run: 83.002 s wall / 57,392 KiB. Coverage now includes a full
  additional unified source replay and the broader Honda audits; this is not an
  equivalent-workload speed comparison and no performance gain is claimed.
- Full multi-family discovery was attempted: **286 tests, 19 errors, one failure,
  one skip** (236.458 s wall, 95,100 KiB peak child RSS). Reported errors/failure
  were outside Honda: missing Python dependencies and missing external Buell,
  Marelli, ELM and multifamily reference inputs. This is **not a whole-PR pass**.
  Missing inputs were not converted into passing skips.
- Latest changed Python modules compile; `git diff --check` passes for the
  incremental changes. Node discovery remains a previously reported separate
  missing-Vitest dependency gap, not covered by the Python result.
- Agent-token cost, cold build, real-time scheduling and physical operation cost
  remain unmeasured.

From the experiments directory:

```sh
python3 a01_unified_replay.py > /tmp/a01-unified-evidence.json
cmp a01-unified-evidence.json /tmp/a01-unified-evidence.json
python3 a01_persistence_cuts.py > /tmp/a01-persistence-cut-evidence.json
cmp a01-persistence-cut-evidence.json /tmp/a01-persistence-cut-evidence.json
python3 - <<'PY'
from pathlib import Path
import unittest
names = sorted(p.stem for p in Path('.').glob('test_*.py')
               if p.name.startswith(('test_a01_', 'test_honda_')))
result = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromNames(names))
raise SystemExit(not result.wasSuccessful())
PY
```

**Disposition:** the source-backed offline programming flow is now unified and
all Honda tests pass. Device-faithful timing/peripherals, full reset/application
startup and physical recovery remain explicitly outside the established result.
The physical outcome is **unknown**; an unconditional readiness claim would be
**unverified**. Neither term means the observed model behavior failed.
