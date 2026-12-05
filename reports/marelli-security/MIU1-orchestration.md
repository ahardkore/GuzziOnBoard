# MIU candidate writer: post-timing prerequisite and cleanup gates

[V] = original artifact/static inspection and isolated synthetic caller
execution this session. Not independently confirmed ECU behavior, and not a
complete replayable programming recipe. [C] narrows an earlier open static gap.

Artifact: **IAWMIUWriter_V0.01.exe**, SHA256
`c7e37a07bc447b00be993a8471272e6b23bf62b47bd9e7c1be263696bbe4fe36`.
Archive identity, mirror commit and complete PE map: expanded-provenance.json.
Exact code: `IAWMIUWriter_V0.01-orchestration-excerpts.txt`.
MIU1 applicability is still the candidate-utility scope described in
`MIU1-writer-memory.md`, not an independently matched firmware claim.

## Bounded orchestration slice

[C/V] From caller **404ea0**, immediately after timing helper **403bae**, the
following calls are gated on nonzero helper results. Each failure branches
through logging to the common local cleanup at **4050b3**, without entering
later protocol helpers in this slice.

| Helper identity/scope | Caller VA | Zero-result target | Delay before call in this slice |
|---|---|---|---|
| Security orchestration 40340c | 404ea4 | 4050a8 | None here; earlier timing excluded |
| Field wrapper 402ce6, prefix 3b 98 | 404ed1 | 40509b | 200 ms |
| Field wrapper 405c37, prefix 3b 99 | 404efe | 40508e | 100 ms |
| Range wrapper 403915, builder 31 02 | 404f64 | 405081 | 100 ms |
| Transfer-loop wrapper 4055b6, mode 1 only | 404fdb | 405074 via local result test | 100 ms before mode test |
| Final range wrapper 4052f7, builder 31 01 | 405049 | 405067 | 300 ms |

The tested field arguments come from object **+63** and **+67** respectively;
their string/runtime conversion and payload contents are **not** tested here.
Only their builder prefixes are statically identified at **402d71/402d77**
and **405ca4/405caa**. Do not reinterpret these as a recovered ECU data schema.
Range wrappers take the handle and object. Transfer/exit/data-loop behavior is
separately documented/tested in MIU1-writer-memory.md, not executed here.
Delay helper **41499a** is already resolved to Sleep (milliseconds).

At **40505d** the caller sets local stack+**38** to 1 only after the last
range wrapper returns nonzero. This is a **success local at the tested
boundary**, not a claim about the complete enclosing function's final return.

## Mode conditional and result-local lifetime

[V] Object **+6b** is pushed and compared to 1 at **404fc2..404fd1**. Only
mode 1 calls the transfer-loop wrapper. Its return is stored to base stack+28
(via `[esp+2c]` while the mode temporary is pushed) at **404fe0**.

For other modes the call and assignment are skipped, but the existing local
at stack+**28** is still tested at **404fe5**. The verifier initializes this
local explicitly: mode 0 with local 0 skips transfer and branches to cleanup;
mode 2 with local 1 skips transfer **but reaches the final range wrapper**.
This demonstrates dependence on the pre-existing local under the synthetic
entry assumptions. It does **not** establish that a live session reaches mode
2 with local 1, or prove a real stale-state defect. Whole-function initialization
and all possible mode assignments remain to be traced.

The 100-ms delay before the mode test happens even when the transfer is skipped.
UI/logging calls do not validate a protocol operation's success.

## Common cleanup does not clear the success local

[V] At **4050b3** the caller requests Sleep(100), then calls helper **406495**
at **4050c1**, on both the tested success and failure paths. Static inspection
identifies this helper as a **one-byte 20 request** (store **4064a7**, transmit
**4064cc**); it calls receive helper **4067b4** with service 20, timeout 1000,
and returns 1 only for helper count zero (**4064f7..4064fd**).
Its internal transport/parser is not executed in this continuation.

The caller checks that cleanup return at **4050c6..4050c8** only to conditionally
log at **4050d0**. A zero cleanup result does **not** clear the previously set
success local before boundary **40515e**. The expanded tests now observe success/error UI literal selection through
40515e; later UI-disable/session/handle cleanup and final return remain outside
this tested slice. See MIU1-mode-state.md for the selected literals.

## Ten offline gate scenarios

Run `python verify_miu_orchestration.py /path/to/GuzziOnBoard`.
`miu-orchestration-results.json` records **10 cases**:

- all six helper results positive;
- each of the six protocol gates independently returning zero;
- mode zero / result-local zero;
- mode two / result-local preloaded one;
- cleanup returning zero after otherwise successful gates.

The original caller instructions execute from **404ea0** to **40515e**.
Tests assert helper arguments, exact reached helper order, pruned downstream
calls on failures, delay arguments/order, common cleanup invocation, boundary
success-local value and balanced stack. Protocol helpers, Sleep, log and UI
are all explicit stubs; transmit **40282c** and parser **4067b4** are forbidden.
No security arithmetic, range command, transfer loop, erase/program initiator,
PE startup, Windows API or actual transport executes in these tests. Results
are invented helper outcomes, not capture bytes or ECU approval.

## Remaining work

This closes the post-timing caller's local gate/order question, not the whole
session. Initial connection/identification, timing-helper semantics, actual
field conversion/content, wrapper status/retry behavior, remaining mode/local
state provenance on all paths, cleanup beyond 40515e and final return need further
static tracing. Independent matched firmware/security/session acceptance,
physical geometry and requested existing programming capture remain absent.
No MBC1 programming sequence is inferred from this MIU utility.


### Subsequent state qualification

[MIU1-mode-state.md](MIU1-mode-state.md) proves prologue initialization and an
earlier conditional IAWMIU/mode filter. The preloaded mode-two case above is
not a live uninitialized-state finding and is filtered by the earlier guard
for equal IAWMIU input with unchanged state. The ten gate cases now also assert
success/error UI literal selection through 40515e, still not a whole-function
return or accepted programming result.


### Subsequent local-tail verification

[MIU1-file-and-tail.md](MIU1-file-and-tail.md) supersedes the earlier test-stop
boundary: the ten post-timing caller cases now run through final return, select
a later Info/message UI assignment and return EAX zero regardless of success
local. Initial connection/identification is still outside those cases. The
report also adds six original local-file-routine tests with synthetic I/O,
without turning synthetic buffers into accepted stock-image evidence.
