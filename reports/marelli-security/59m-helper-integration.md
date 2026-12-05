# 59M/type-1 scheduler with original download, block and exit helpers

[V] Twelve hash-guarded original-code integration cases; **transmit and receive
remain explicit stubs**. This removes three helper-result stubs from the prior
local scheduler experiment, not the lower framing/response-parser boundary.
No device I/O, PE startup, file API, Windows API or ECU operation executes.

Artifact **IAW5xWriter_V0.24.exe**, SHA256
`77207c5ad99454791718897b5554c4ba2db32bb40227d8854b41ce2725d1df16`.
Source/member/section provenance: `expanded-provenance.json`. Type-1 family
mapping is retained from [59M.md](59M.md), not inferred from file size.
Original evidence: `IAW5xWriter_V0.24-helper-integration-excerpts.txt`.

## Expanded execution boundary

`verify_59m_helper_integration.py` begins at **40253f**, the original type-1
scheduler, and returns through **4026c8 ret8**. It executes original helpers
**4031cb** (download), **402737** (image block) and **4032da** (exit).
Helper entry/return hooks observe arguments/results but do not replace them.
Original scheduler admission, capacity arithmetic, truncation, block-failure
latch, unconditional post-block exit and final return execute together.

Remaining stubs are exactly: runtime prologue426410, UI progress416516,
byte-copy4254e0, lower transmit4054b6 and lower receive404c25. Copy is explicit
with exact source/destination/count assertions. It is not claimed as original
runtime execution. Transmit validates every original-built payload against the
constructed immutable source, but emits nothing. Receive supplies explicit
synthetic result codes and one capacity byte only. It is **not a parsed frame**,
a capture, a real response, or evidence of a successful security session.

## Original helper contracts recovered in context

### Download4031cb

- **4031dd..403261** builds service34, BE24 address, mode byte and BE24 length
  into global42d56c. Scheduler-supplied arguments produce
  `34 00 40 00 03 03 c0 00` (address4000, mode3, length3c000).
- **403285** calls lower TX with arguments
  `(handle,2,42d56c,8,f1,0,3)`; the synthetic TX return is ignored by this
  helper before its receive call.
- **4032ab** calls lower RX `(handle,42d6ac,34,f1,1000)`.
- **4032b0..4032c8** extracts the **single unsigned byte at42d6ac** only when
  RX result is exactly1. Other modeled results0,-1,2 leave the helper result0.
  This is not a negotiated16-bit or arbitrary signed capacity on this path.
- Scheduler sees the original returned byte at **4025bf**. Zero bypasses
  blocks/exit. For129 the scheduler's data capacity is128 (N-1), as previously
  established. The earlier bounded N=1/zero-progress scheduler case remains
  applicable; this new suite does not claim to resolve it.

### Image block402737

- **402749** sets service36; **40274d..402760** copies exactly the requested
  data count from source+offset to42d56d. The original helper itself constructs
  no explicit source address or block counter in this payload.
- **402765..402788** calls lower TX
  `(handle,2,42d56c,data_count+1,f1,1,0)` with service plus source bytes.
  This says nothing about framing/addressing added inside the stubbed lower TX.
- **4027ae** calls RX `(handle,42d6ac,36,f1,1000)`.
- Only **RX result exactly0** becomes helper result1 at
  **4027b3..4027b9**. Positive1 and negative-1 both produce helper0. Do not
  transplant the download helper's RX-success convention to this helper.
- Scheduler observes the original result at **402614**; either tested failure
  stops after the first block without retry, then still calls original exit.

### Exit4032da

- **4032ed** sets service37; **403313** calls lower TX
  `(handle,2,42d56c,1,f1,1,3)`.
- **403339** calls RX `(handle,42d6ac,37,f1,1000)`.
- Exactly0 becomes helper1 at **40333e..403344**. Positive1 and negative-1
  both yield0 and scheduler failure at **40269f**.
- Original scheduler sets42d4b4=1 before exit after block success or failure.
  The test asserts that global, not an ECU state transition.

These differing RX result conventions belong to the callers of404c25; the
meaning and validation of real response frames inside404c25 remains untested
here. The shared1000 argument is an exact caller argument, not a demonstrated
real wall-clock timeout or evidence that pending responses are bounded.

## Twelve scenarios

| Scenario | Original scheduler result / key observations |
|---|---|
| Normal source3c000, RX capacity129 | 1;1920 data blocks x128, then exit |
| Source257 bytes | 1; data counts128,128,1; exit |
| Download RX0 | 0; no blocks or exit |
| Download RX-1 | 0; no blocks or exit |
| Download RX2 | 0; capacity byte supplied but ignored; no blocks/exit |
| Download RX1 with capacity byte0 | 0; no blocks/exit |
| First block RX1 | 0; one block attempted; exit still called |
| First block RX-1 | 0; one block attempted; exit still called |
| Exit RX1 | 0 after all3 small-source blocks |
| Exit RX-1 | 0 after all3 small-source blocks |
| All TX results0, otherwise successful synthetic RX | 1; three blocks and exit; original helpers do not gate on those TX results |
| Zero source length, positive capacity | 1; one service-only36 payload (zero data), then exit |

Full traversal validates all1920 original block payloads against source bytes;
checks exact copy pointers/counts and first/last source offsets; asserts source
immutability; and records a SHA256 over the complete ordered payload stream.
All completed cases check actual function return, stack cleanup, every helper
return, service order, source preservation and exit-global state. Source257
and zero-length objects are constructed edge tests, **not** validated firmware
files or proof that the outer file path can produce these values.

The TX0 case supplies successful RX independently as an adversarial test of
return checking; it does not claim the real lower TX can fail yet produce a
valid received response. This distinction matches the earlier15x I/O tests.

## Reproduction and remaining work

```
python verify_59m_helper_integration.py /path/to/GuzziOnBoard
```

Saved results: `59m-helper-integration-results.json`. Earlier local-only cases
remain in `59m-program-loop-results.json`; see
[PROGRAM-SCHEDULERS.md](PROGRAM-SCHEDULERS.md).

[V] This closes original scheduler-to-download/block/exit helper composition
for the twelve modeled cases. Outer connection/session/security/erase/status,
input-file representation and family predicates outside the retained type-1
mapping, original lower framing/parser integration and physical sector map
remain open. Independent ECU confirmation is separately deferred. No production
provider or operational programming interface has been added.


## Subsequent receive-boundary resolution

The previously stubbed404c25 boundary is now executed in
[59m-receive-parser.md](59m-receive-parser.md), with26 direct cases and13
scheduler/helper/parser cases. That follow-up supersedes the untested-parser
limitation for those scenarios only; lower transmit/serial and outer session
questions remain separate. This original helper-only verifier is retained as
an isolation test, not falsely relabeled as byte-stream integration.
