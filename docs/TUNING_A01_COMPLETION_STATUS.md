# Honda A01 completion ledger

## Current disposition

**The defined Honda/A01 offline validation gate passes: 175 tests, no failures,
errors or skips.** Run it with:

```sh
python3 experiments/tuning-installers/honda_offline_gate.py \
  --output experiments/tuning-installers/honda-offline-gate-result.json
```

See [gate policy, fixes and measurements](TUNING_HONDA_OFFLINE_GATE.md).
The result is **verified within the declared model**, not complete device
emulation, live programming integration or a physical recovery guarantee.
The complete physical programming/recovery task is not established by this gate.

## Evidence terminology

- **Verified within the offline model:** the stated replay/test was executed and
  its result reproduced under recorded inputs and assumptions.
- **Unverified claim:** required validation for a particular claim has not been
  performed. This does not determine whether the claim is true.
- **Unknown behavior:** available evidence does not determine the actual outcome,
  for example the physical ECU's response to an interrupted persistent write.
- **Not executed / implemented:** a specific software coverage boundary, neither
  a passing test nor evidence of target failure.

An unknown outcome and an unverified claim are not interchangeable. Missing
proof is not a demonstration of failure.

## Current coverage ledger

| Boundary | Executed result | Limit |
|---|---|---|
| Honda identity, storage, engineering and precision | Complete Honda audit modules included in the gate | Pinned artifacts/candidate, not all Honda vehicles |
| Source formatting/parsing/writer | 3,098 original-source exchanges | Selected AST methods, no downloaded app imports/main |
| Raw host transport | Full original raw-read run with fragmented/empty reads | In-memory pipe, not libftdi or OS USB |
| Checked host candidate | Full second run plus negative echo, framing, checksum and command-correlation cases | Offline proposal; no sequence IDs or live integration |
| Application wake/entry | Target FE72 and ordered PGM/-FI handling produces handoff | Diagnostic application contract, not complete engine-control startup |
| RAM preparation | Actual reset RAM test/clear routine executes | Not entire reset vector and normal application initialization |
| Programming startup | One machine executes PSW/SPI/SPU setup, reviewed MMIO, copies and conditional gate | Register-file MMIO and supplied successful peripheral samples |
| Copied initializer and workers | Execute at copied RAM addresses, no programming-phase ROM fallback | Scripted controller/EEPROM leaves and declared service schedule |
| Timer and boot UART handlers | Real instructions handle supplied ticks and byte/echo events | No asynchronous interrupt arbitration or wall-clock/baud model |
| Programming output | Erase/write/verify/finalization yields exact pinned stock image | Hardware service outcomes are modeled |
| Persistent markers | Keepalive interval, checksum-failure restoration and sixteen injected write-cut cases | Injected masks are not measured EEPROM behavior |
| Gate completeness | All 175 planned tests run, zero skips/errors/failures | Honda-only; not a whole-PR/multi-family/Node result |

## Consequential findings

1. **Normal writer keepalive can restore `0096/0096` before aggregate verification.**
   Earlier block-only marker retention does not extend to the full client stream.
   Failed aggregate verification can subsequently restore `0069/0069`.
2. **Two-word updates are not atomic in the model.** A cut between target write
   calls can leave `0069/0096` or its reverse. Only `0069/0069` forces the reviewed
   programming branch. This does not prove physical unrecoverability or absence
   of another recovery mechanism.
3. **The original host source is permissive.** It ignores echo content, can accept
   a checksum-valid zero-length/two-byte response with negative payload length,
   and accepts an unrelated command's valid-checksum response. The isolated
   checked candidate rejects these cases while retaining full valid replay.
4. **Unittest success alone hid a skipped identity check.** The strict gate caught
   a cwd-relative reference-path defect. The test now uses the canonical pinned
   input loader and fails if its required artifact is unavailable.

## Remaining boundaries—not silently closed

- **Complete normal reset/application startup:** not executed. The unified run
  executes reset RAM preparation, then the diagnostic application contract.
- **Exact device peripherals:** MCU-specific register side effects, clocks and
  controller behavior are not established by generic M32R instruction semantics.
- **Asynchronous exception handling:** handler bodies execute, but interrupt
  priority/context arbitration and wall-clock timing are not modeled.
- **Real host driver:** libftdi, OS USB and actual serial-line behavior are not
  executed. The original source byte-read method is now covered separately.
- **Physical persistence/recovery:** the real set of possible torn-write outcomes
  and electrical consequences remains unknown.

Some of these require further specifications or software analysis rather than a
physical connection alone. No completion claim is made for those excluded
boundaries. No live ECU mutation capability is integrated into REA.

## Evidence and reproduction map

- [Stateful workers](TUNING_A01_STATEFUL_PROGRAMMING.md)
- [Original source/session bridge](TUNING_A01_TUNER_SESSION_RE.md)
- [Startup copies and gates](TUNING_A01_STARTUP_RE.md)
- [Copied initializer](TUNING_A01_RELOCATED_INIT_RE.md)
- [Public-source search and PSW/stack setup](TUNING_A01_SEARCH_AND_PREFIX_RE.md)
- [Unified programming state and persistence cuts](TUNING_A01_UNIFIED_REPLAY.md)
- [Original raw host method and checked candidate](TUNING_A01_HOST_TRANSPORT_RE.md)
- [Latest strict offline gate](TUNING_HONDA_OFFLINE_GATE.md)

Machine-readable current result:
`experiments/tuning-installers/honda-offline-gate-result.json`.
The initial nonpassing/skipped result is retained separately rather than erased.
Older report counts describe historical executed runs; this ledger is the current
status owner.

The previous full multi-family discovery had 19 errors, one failure and one skip
from missing non-Honda dependencies/reference inputs; the Node discovery attempt
failed on absent local Vitest. Neither is reported resolved by the Honda gate.
