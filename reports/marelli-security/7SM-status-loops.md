# 7SM status completion: host polling control flow

[V] = verified statically and by isolated original-code execution this session.
[C] = correction/closure of a prior unresolved interpretation. Neither label
means independent ECU confirmation. This is not a programming procedure.

Artifact: `IAW7SMWriter_V0.08.exe`, SHA256
`e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249`.
Authorized archive identity and PE section map: `expanded-provenance.json`.
Exact instruction evidence: `IAW7SMWriter_V0.08-status-loop-excerpts.txt`.

## Two parallel polling functions

[V] Erase completion **0x4023e1** and program completion **0x402aba** have the
same state/return policy; selectors are respectively **c4** and **c5**.
These functions only query completion. Their tests do not enter any erase or
program initiator. This closes the local polling-policy gap left in
`7SM-orchestration.md`, not the complete caller/session/error graph.

| Action | Erase VA | Program VA |
|---|---|---|
| Initial clock sample | 4023fb | 402ad4 |
| State zero: delay argument 100, then call status builder | 40244b..40245f | 402b24..402b38 |
| Set state to 1, without checking builder return | 402464 | 402b3d |
| State one: receive helper call | 40247f..4024a0 | 402b58..402b79 |
| Helper results 1/2: check first output byte | 4024ad..4024d7 | 402b86..402bb0 |
| Matching selector: success = 1 | 4024d9 | 402bb2 |
| Wrong selector: terminate without success | 4024e3 | 402bbc |
| Helper -2 and output byte 1 == 21: state = 0 | 4024ed..40250f | 402bc6..402be8 |
| Elapsed-time check | 40252d..40255a | 402c06..402c33 |
| Loop/return | 4025a4..4025f1 | 402c7d..402cac |

[V] Receive-helper arguments are output buffer **0x42fa1c**, service **33**,
target **f1**, timeout argument **1000**. A helper result of **1 or 2** is
accepted if the **first output byte equals the selector**. These are
post-parser helper outputs, **not full wire responses**. Matching responses
set success before the timeout check; the function returns 1. There is no
additional length check in these two wrappers.

[C] A nonmatching selector is **terminal failure**, not a request to reset
and resend. At 4024e3 / 402bbc the stack has both state and receive-result
temporaries pushed, so `[esp+1c]` aliases the underlying **termination flag**
at local+14. Do not confuse it with the state variable at local+1c.

[V] A helper result **-2** with output byte 1 **21** resets the **state**
(local+1c via `[esp+24]` at 40250f / 402be8). Unless the outer deadline has
expired, a subsequent iteration delays 100 and resends the status query.
Other negative results and zero do **not** terminate immediately or resend;
they leave state 1 and call receive again until success or the outer deadline.
The 21 case is described by tested bytes, not promoted to an ECU semantic
interpretation of a complete negative-response frame.

## Deadline and delays

[V] Both functions record the clock before initial UI calls. Clock helper
**0x4155cc** uses performance-counter APIs and millisecond scaling, falling
back to a tick-count API (imports identified in the hash-guarded PE). The loops
compute a low-32-bit elapsed difference and compare it **signed**, terminating
when **elapsed > 60000**, not `>=`. This is a host-side nominal 60-second
check, not a hard wall-clock guarantee: it is checked between blocking helpers
and is skipped after a matching success result. Clock wrap and very long
uptime edge cases were not validated.

Delay helper **0x41566d** initializes timer resolution then jumps through the
Sleep import. State-zero query iterations request **100 ms**; nonterminal
iterations request **1 ms** after the elapsed/UI check. UI updates use a
strict elapsed > previous-update+100 comparison. Erase resets the UI at exit
(**4025c5..4025de**); the program wrapper has no corresponding final UI call.
No UI or real-time behavior is validated by synthetic tests.

## Offline evidence and remaining boundary

`verify_7sm_status_loops.py` executes both original functions to their return,
with 10 cases each, recording **20 synthetic cases** in
`7sm-status-loop-results.json`. Cases cover results 1/2, wrong selector,
-2/21 resend, -2/22 continuation, zero/-1 continuation, timeout, and exact
60000 versus 60001 deadline boundaries. Stack cleanup and the number of
receive/query calls are asserted. A wrong-selector test supplies a later
positive response that must **not** be consumed.

The status builder/send, receive helper, clock, delay, runtime prologue and UI
are stubbed explicitly. Clock values are deterministic, not elapsed execution
time; input bytes are invented test vectors, not captures. Forbidden low-level
transport entries are guarded. Tests never execute Windows APIs, the PE entry
point or an ECU transport, nor do they independently validate parser behavior.

Run: `python verify_7sm_status_loops.py /path/to/GuzziOnBoard`.

Still needed: independently authorized ECU/firmware evidence for actual status
responses and timing; full receive-helper validation; caller handling of these
returns; complete session ordering; physical sector geometry; checksum stock-read
comparison; independently confirmed security mapping. A vendor host binary and
its emulation remain **one evidence source**, not definition-of-done confirmation.


### Subsequent parser qualification

[7SM-receive-parser.md](7SM-receive-parser.md) now tests the formerly stubbed
receive helper separately. Its -2 return is a negative-marker latch override,
not proof of checksum-valid completion or echoed-service match; output may be
partial/stale. The local polling results above remain valid for the supplied
helper outputs, but do not establish integrated frame acceptance. Full parser/
caller integration and independent ECU confirmation are still outstanding.

### Subsequent session-graph analysis

[7SM-session-graph.md](7SM-session-graph.md) places both pollers in the
integrated graph: each wrapper is its poll's only call site (`0x404bcd`,
`0x404f92`), each re-checks `object+0x73 == 1` before polling, and the
scheduler consumes the wrapper returns at `0x406b3c` (erase) and `0x406d42`
(program). The polling policy above is unchanged.
