# 7SM integrated status/parser: partial negative and stale-buffer behavior

[V] = original-code synthetic execution and static inspection this session.
[C] = closes an earlier explicitly unexecuted integration question. These
labels do not mean accepted ECU traffic, firmware confirmation or field failure.

Artifact: `IAW7SMWriter_V0.08.exe`, SHA256
`e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249`.
Artifact/archive identity and PE section map: `expanded-provenance.json`.
Exact instruction evidence is unchanged from
`IAW7SMWriter_V0.08-status-loop-excerpts.txt` and
`IAW7SMWriter_V0.08-receive-parser-excerpts.txt`.

## What is now integrated

Previous tests separately executed the polling functions and receive parser.
[V/C] `verify_7sm_status_integration.py` now executes **both together**, from
erase-status loop **0x4023e1** or program-status loop **0x402aba**, through the
original receive parser **0x403770**, to the outer function's return. The
parser is observed, not stubbed. Status-query transmit remains stubbed; no
erase/program operation or actual serial API runs.

Shared output starts at **0x42fa1c** (base 42f8d0 + 14c). Synthetic tests
explicitly initialize its first two bytes and record their values on each
parser return. This models possible buffer contents, not their probability
or provenance in an actual session.

## Results: eight cases per polling function

A synthetic valid matching positive frame is made available after the first
parser return: on the next query for resend cases, or at the next availability
check for receive-continuation cases. All **16 cases** return outer success
**1** after the later positive frame. The important distinction is **whether a
new query was issued**, not final success under this deliberately favorable
response schedule.

| First synthetic input | Initial buffer bytes | First parser return/output | Total query calls |
|---|---|---|---|
| Valid negative `03 7f 33 21 d6` | a5 a5 | -2 / 33 21 | 2 |
| Bad checksum `03 7f 33 21 00` | a5 a5 | -2 / 33 21 | 2 |
| Missing checksum `03 7f 33 21` | a5 a5 | -2 / 33 21 | 2 |
| Wrong echoed service `03 7f 99 21 3c` | a5 a5 | -2 / 99 21 | 2 |
| Marker only `03 7f` | a5 21 | -2 / a5 21 | 2 |
| One data byte `03 7f 33` | a5 21 | -2 / 33 21 | 2 |
| Marker only `03 7f` | a5 22 | -2 / a5 22 | 1 |
| Bad-checksum positive `02 73 selector 00` | a5 a5 | -3 / selector a5 | 1 |

All inputs are **invented test streams**, not captures. The later valid
positive frame uses c4 or c5 according to the outer function. The byte 21 in
the two truncated/stale cases is deliberately preloaded and **never received**
in that first stream.

[V/C] This demonstrates the previously unexecuted stale-buffer branch under
the disclosed model: a partial negative response can cause the outer loop
to resend based on a pre-existing second output byte. Changing that byte from
21 to 22 in the marker-only case prevents resend; the wrapper continues to
receive instead. It does not establish real ECU misbehavior or exploitability.

## Exact control/data flow

- Parser local negative latch set on 7f: **0x403995**; output writes only
  following data bytes: **0x403a4d..0x403a66**.
- Parser timeout/completion then negative override: **0x403abe..0x403b16**.
  The output buffer is not cleared on parser entry. No new source disassembly
  is required; the existing parser excerpt includes the complete function.
- Erase wrapper checks -2 and shared byte+1: **0x4024ed..0x40250d**, resets
  state at **0x40250f**. Program equivalents:
  **0x402bc6..0x402be6**, reset **0x402be8**.
- Erase query-state branch: **0x402440..0x40246c**; program:
  **0x402b19..0x402b45**. Resets produce another delay/query iteration.

Thus the separately observed negative-latch override and wrapper byte check
actually compose as predicted. A positive checksum failure -3 does not enter
the resend branch, even though its copied selector remains in output.

## Reproduction and limits

```
python verify_7sm_status_integration.py /path/to/GuzziOnBoard
```

`7sm-status-integration-results.json` records both parser returns, buffer
snapshots, query counts, synthetic streams and final outer return per case.
Assertions cover expected receive returns (-2 then 1, or -3 then 1), query
count, final success, consumed queues and outer stack cleanup.

All serial availability/read, clock, delay, logging, byte-write runtime,
prologue, UI and query-send calls are explicit stubs. The clock advances
100 ms per call and output storage uses a simple one-byte write stub. The
query-send stub returns zero (the real loops ignore this value) and supplies
a synthetic response queue; this is not evidence of successful transmission.
The parser and outer-loop instructions execute unmodified. No Windows APIs,
PE entry point, transmit helper, erase initiator or program initiator execute.

Still open: realistic caller-driven buffer provenance and response scheduling;
all malformed/recovery combinations; real lower-level I/O and timing; full
session/caller graph; physical sector geometry; independent accepted security
and checksum/stock-read evidence. This closes a narrow **host-code composition**
gap, not ECU acceptance or the family's definition of done.
