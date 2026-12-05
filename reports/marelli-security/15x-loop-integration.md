# 15x scheduler → original block helper → original parser integration

[V] Offline original-code integration, not a capture or ECU acceptance.
Artifact: **IAW15xWriter_V0.27.exe**, SHA256
`69efcb0fd137931e660fd378a3c568a2cf668b14a9af6521c274ed13f521c022`.
Source/archive identity and full PE maps: `expanded-provenance.json`.
Exact original instructions are already preserved in
`IAW15xWriter_V0.27-program-control-excerpts.txt` and
`IAW15xWriter_V0.27-receive-excerpts.txt`; no new code interpretation relies on
unrecorded disassembly.

## Integration boundary

`verify_15x_loop_integration.py` starts the original scheduler at **402a13**,
executes the actual **404156** block helper called at **402a62**, and executes
its actual receive/parser **4022d3** called at **404296**. Original byte getter
**4230c0** also executes. It observes helper return at **402a67**, rather than
stubbing the helper's Boolean/error result.

Only transport/send/queued-byte/read, delay, runtime copy/prologue and UI/log
callees are stubbed; all addresses are listed in JSON/script. Synthetic echo
and response are separate queues. The send stub validates the **entire
constructed packet** for every attempt against immutable synthetic source
bytes and the existing frame/checksum transcription. It never transmits.

The local frame supplies a synthetic start4000 (or bf03/bf00/bf80 for boundary
cases), source buffer and object pointers. Success stops at **402bcf**, before
the final checksum stage. Five failures stop at **402ee7**, before terminal
classification/cleanup. Neither is a whole-function return or whole-session
execution. The prior independent slice tests remain useful, but are no longer
the only evidence connecting parser outcomes to the scheduler.

## Eight cases with real helper/parser outcomes

| Synthetic stream scenario | Attempts | Observed helper results | Scheduler outcome |
|---|---:|---|---|
| Full image-loop success, start4000 | 256 | all1 | Advances8000 hex bytes, reaches402bcf |
| Unaligned startbf03 | 2 | 1,1 | First125 bytes, then128; reaches402bcf |
| Five checksum-valid0a replies | 5 | all-2 | Same bf80 offset, counter5, reaches402ee7 |
| Five corrupt checksums | 5 | all-2 | Same offset, counter5, terminal |
| Five checksum-valid wrong42 replies | 5 | all-2 | Parser completes positively, block helper rejects wrong response, terminal |
| Five empty responses | 5 | all-1 | Same offset, counter5, terminal |
| Five short send counts | 5 | all-1 | No echo/response consumed, same offset, terminal |
| Four0a then good09 on each of two pages | 10 | -2x4,1,-2x4,1 | Success clears shared counter; both pages advance |

All numeric offsets/lengths in prose are hex unless explicitly byte counts.
The unaligned case covers253 source bytes frombf03 throughbfff inclusive.
The full modeled loop covers source4000..bfff, not the entire physical ECU.

[V] Five timeout attempts cause **500 Sleep(1)** calls inside the parser
(100 empty waits per helper invocation), plus **four Sleep(100)** calls in
the caller's -1 backoff path. Five short sends cause no parser sleeps and the
same four caller backoffs. No actual sleeping/OS API occurs. Fifth counted
failure branches to terminal handling before another caller backoff.

Each test asserts every offset/count, original helper return, retry/reset
behavior, source-buffer immutability, echo/response exhaustion, final error
counter, stop VA and restored local stack. Full success compares all256
constructed packets, not merely their count. Result JSON summarizes the
large all-success sequence but the script asserts each packet independently.

## What this closes, and what remains

[C/V] The original scheduler's rollback/common-increment logic now demonstrably
retries **the same source bytes** for actual helper-generated -1/-2 results.
Wrong positive response, checksum/negative-marker rejection and timeout/short
send feed the previously documented shared consecutive-failure counter.
The -3 branch and caller0/99 behavior remain isolated branch tests, not results
produced by this integrated helper/parser path.

Still not integrated here: actual queue/send/read API implementations,
missing/partial echo behavior, source validation/connection, initial handshake,
admission, countdown, outer-pass repeats and final range/cleanup. Those
bounded traces are documented elsewhere; their presence is not a claim that
one complete session has executed. Per-variant applicability and physical
geometry remain unresolved; confirmation remains deferred by user scope.
No vendor entrypoint, real serial/OS call, ECU command or flasher executes.

Reproduce:

```
python verify_15x_loop_integration.py /path/to/GuzziOnBoard
```

Saved evidence: `15x-loop-integration-results.json` (eight cases).
