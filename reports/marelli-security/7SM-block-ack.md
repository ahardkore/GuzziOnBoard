# 7SM data-block acknowledgement: pending-branch correction

[V] = artifact-verified/static and isolated synthetic execution this session.
[C] = corrects a prior overly broad interpretation. Neither implies independent
ECU acceptance. No actual transfer, erase or program operation was executed.

Artifact: `IAW7SMWriter_V0.08.exe`, SHA256
`e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249`.
Archive identity and PE section map: `expanded-provenance.json`.
Evidence: `IAW7SMWriter_V0.08-block-ack-excerpts.txt` plus the existing full
receive-parser excerpt. Synthetic results: `7sm-block-ack-results.json`.

## Return policy of helper 0x4029e1

The request builder itself was already verified: **36 || data[n]**, copying
from source+offset at **4029f9..402a0c**. This continuation adds its **receive
and return policy**, not new transport vocabulary or write capability.

[V] Helper calls transmit **403fdd** once at **402a34**. It ignores the
transmit return and calls the original parser **403770** at **402a5a** with
requested service **36**, target **f1**, timeout **1000**, shared output
**42fa1c**. Its return handling is:

| Parser result | Wrapper action | Exact VAs |
|---|---|---|
| 0 | Set wrapper success=1 and return 1 | 402a63..402a72 |
| Any negative result | Return 0 immediately | 402a74..402a7c |
| Positive result, shared output byte+1 != 78 | Return 0 | 402a80..402a96, 402aa3 |
| Positive result, shared output byte+1 == 78 | Increment local counter and receive again | 402a98..402aa9 |

[C] The earlier description of a “response-pending branch checks 78” must
not be read as support for a conventional negative pending frame. The original
parser returns **-2** on a negative 7f marker, and this wrapper exits **before**
checking byte 78 for negative results. It does **not** wait again on the
synthetic well-checksummed negative stream `03 7f 36 78 30`.

The reachable repeat-receive branch instead requires a **positive parser
count** and output byte+1 equal to 78. There is no check that the returned
count is at least two. A one-byte positive output can therefore use a stale
second byte, just as the status wrappers can use stale data in their own
different branch. This is demonstrated offline below; actual buffer history
and ECU behavior remain unconfirmed.

[V] The counter at local+4 is initialized zero and incremented on this branch,
but never compared or used as a retry cap in the complete helper
**4029e1..402ab9**. There is no enclosing clock deadline here. Each repeated
parser call has its own inactivity deadline. The helper **does not resend**
the 36 request on this branch. This is not evidence that any real ECU sends
positive responses with these contents.

## Original-wrapper + original-parser tests

`verify_7sm_block_ack.py /path/to/GuzziOnBoard` executes both functions,
substituting serial/OS/runtime primitives and the transmit boundary only.
Nine cases pass:

| Synthetic response schedule | Parser returns | Wrapper return |
|---|---|---|
| Positive service 76, zero output bytes | 0 | 1 |
| Negative `7f 36 78`, correct checksum | -2 | 0 |
| Negative `7f 36 78`, wrong checksum | -2 | 0 |
| Positive service 76, wrong checksum | -3 | 0 |
| Empty queue until inactivity timeout | -99 | 0 |
| Positive one-byte output aa, second buffer byte initially a5 | 1 | 0 |
| Positive one-byte output aa, second buffer byte initially 78; later zero-output ack | 1, 0 | 1 |
| Positive two-byte output aa 78; later zero-output ack | 2, 0 | 1 |
| Three positive two-byte outputs aa 78; later zero-output ack | 2, 2, 2, 0 | 1 |

Inputs are **invented synthetic vectors, not captures**. Each case captures
exactly one stubbed-send payload **36 30 40 50**, derived from synthetic source
`10 20 30 40 50 60`, offset 2, length 3. The stub returns **zero without
sending**, yet the wrapper can succeed based on the later parser result,
confirming that this helper does not use the transmit return value. Tests also
assert parser return sequence, query count, final result and stack cleanup.

Stubbed VAs are disclosed in JSON: runtime prologue **427f80**, byte-copy
**4270c0**, byte-store **4270e0**, transmit **403fdd**, availability **40b772**,
one-byte read **40b7ac**, clock **4155cc**, sleep **41566d**, logging **405579**.
Clock increments 100ms per call; synthetic queues are supplied separately on
each receive-parser entry. These schedules are not a claim about real serial
response timing. No Windows API, PE startup or transport implementation runs.

## Caller and fixed-prelude applicability

[V] The same helper is used by the fixed eight-byte prelude wrapper
**404820** (see `7SM-orchestration.md`) and flash chunk loop, call
**406c2a**. This receive policy applies to both **when reached in this
artifact**; only the synthetic three-byte source slice is executed here.

The chunk caller advances offset only after nonzero helper return
(**406c2f..406c3b**), otherwise sets its failure flag (**406c7b**). It requests
Sleep(50) either way (**406c83..406c88**). The caller later runs helper
**406a27** before testing the chunk-failure flag (**406cb3..406ce0**); this
continuation does not identify or execute that helper. Do not turn these
fragments into a production transfer sequence.

## Remaining gaps

This closes the specific local pending-branch ambiguity left in FOLLOWUP.md.
It does not establish ECU response semantics, actual stale-buffer contents,
real successful transfers, complete session/caller cleanup ordering, physical
sector geometry, independently accepted seed/key mapping or checksum stock-read
confirmation. The binary and its emulation are still **one evidence source**.


### Subsequent post-chunk analysis

[7SM-transfer-exit.md](7SM-transfer-exit.md) resolves the previously unidentified
406a27: it is the one-byte 37 request wrapper. Its original parser and the
local post-chunk caller gate now have 18 synthetic cases. This supersedes only
the helper-identity/local-gate gap; full caller/session completion and ECU
acceptance are not established.
