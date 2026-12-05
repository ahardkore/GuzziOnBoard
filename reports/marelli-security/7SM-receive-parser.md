# 7SM receive-helper return contract and negative-response caveat

[V] = inspected and isolated original-code-tested this session. [C] = closes
or corrects an earlier unresolved interpretation. Neither means ECU acceptance.
No ECU was accessed; no flashing capability or production parser was added.

Artifact: `IAW7SMWriter_V0.08.exe`, SHA256
`e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249`.
Artifact/archive identity and PE map: `expanded-provenance.json`.
Exact VAs: `IAW7SMWriter_V0.08-receive-parser-excerpts.txt`.
This supplements `7SM-status-loops.md` by executing its formerly stubbed
receive helper **0x403770** with synthetic serial input.

## Contract relevant to status completion

[V] Parameters are `(handle, output_pointer, requested_service, target_byte,
timeout_ms)`; callee pops **20 bytes** at **0x403b24**. Return is a signed
32-bit value. The output is written incrementally, **not committed only after
validation**, and is not cleared here on entry.

| Return | Observed meaning in this helper |
|---|---|
| Nonnegative | Number of output data bytes after a checksum-matching frame |
| -3 | Positive-path checksum mismatch |
| -99 | Deadline expired without a completed result, absent negative latch |
| -2 | Negative marker latch set; overrides even checksum failure or timeout |

The last row is critical: **-2 does not certify a complete, checksum-valid,
service-matched negative response**. This is the binary's behavior, not a
recommended acceptance policy.

### Positive output versus negative output

[V] Service state at **0x4039c0..0x403a40** accepts response service equal to
`requested_service + 0x40` (full integer comparison, not an explicitly masked
8-bit addition). Requested-service byte **ff** selects a wildcard accepting
any response byte **greater than 40**. The accepted service is not copied to
output. State 5 (**0x403a43..0x403a84**) copies following data bytes and counts
them. Checksum state (**0x403a86..0x403ab0**) returns that count or **-3**.

[C] Byte **7f** in service state takes precedence over that positive-service
logic, sets a persistent negative flag (**0x403995**), and is itself omitted
from output. Following bytes are copied as data without matching the echoed
service to the requested service. At function exit, **0x403b08..0x403b16**
replaces any result with **-2** when that flag is set.

Consequences verified using invented test vectors:

| Synthetic stream | Request service | Return | Written output |
|---|---|---|---|
| `02 73 c4 39` | 33 | 1 | `c4` |
| `03 73 c4 12 4c` | 33 | 2 | `c4 12` |
| `03 7f 33 21 d6` | 33 | -2 | `33 21` |
| `03 7f 99 22 3d` | 33 | -2 | `99 22` |
| `02 73 c4 00` (bad checksum) | 33 | -3 | `c4` |
| `03 7f 33 21 00` (bad checksum) | 33 | -2 | `33 21` |
| `03 7f 33 21` (no checksum) | 33 | -2 | `33 21` |
| `03 7f` (marker only) | 33 | -2 | none |
| `02 73 c4` (no checksum) | 33 | -99 | `c4` |

These are **not captures or independently accepted ECU messages**.

[C] Combined with the separately tested polling loops, a fully parsed
negative frame is not required for their -2/second-output-byte-21 resend
branch. This helper can return -2 with only partially written output; the
caller examines the shared buffer without a returned length for that case.
Stale bytes may therefore matter. An end-to-end stale-buffer scenario has
not been executed; this is a control/data-flow risk, not a demonstrated ECU
failure or an assertion of exploitability.

## Framing/timeout scope of this continuation

This work does not rederive the already documented transport vocabulary;
framing variations are exercised only to constrain this parser's return
contract. State VAs:

- Header and short/addressed/explicit-length selection: **403871..4038dd**.
- Target check: **4038ed..40390d**. Source must equal **10**:
  **40391d..403951**. Explicit length: **403961..403970**.
- Output write: **403a4d..403a66**; no output-capacity parameter or capacity
  check appears in this helper. The largest tested explicit payload length,
  **ff**, produces **254** output bytes after the positive service byte.
  This test does not establish caller buffer sizes or prove an overflow.
- Byte checksum accumulator: **403837..403862**, checksum result:
  **403a90..403ab0**. Existing additive framing semantics are unchanged.
- Initial deadline: **4037a9..4037be**. Every successfully read byte refreshes
  it: **40381e..403833**. Deadline test: **403ac7..403af3**, strict current
  time > deadline. Thus the timeout is an **inactivity deadline**, not a
  fixed whole-frame limit. Continuous invalid bytes can extend it.

A target/source mismatch resets parsing state rather than necessarily
returning immediately. Remaining bytes can be reinterpreted as a new header:
the tested wrong-target stream `82 f0 10 73 c4 b9` returns -99 but writes
`c4 b9` after resynchronization. Output bytes alone are not proof of validity.
Other malformed-stream/recovery combinations remain untested.

## Test boundary and remaining gaps

`verify_7sm_receive_parser.py /path/to/GuzziOnBoard` records **19 cases** in
`7sm-receive-parser-results.json`. It executes the original parser to return,
asserts signed return, copied bytes, stack cleanup, and untouched suffix
sentinels. Cases include short/addressed/explicit headers, one/two/zero output
bytes, wildcard service, wrong service/addresses, bad/missing checksum,
negative-marker-only timeout, empty queue and explicit length ff.

Stubbed functions: runtime prologue **427f80**, availability **40b772**,
one-byte read **40b7ac**, clock **4155cc**, delay **41566d**, logging **405579**,
and byte-write runtime **4270e0**. Clock advances 100 ms per call; no real
serial operation, Windows API, PE startup or transmit helper executes. The
byte-write stub stores one low byte at its pointer; it does not validate the
original runtime implementation. This validates parser branching under the
stated model, not real serial timing or the lower-level I/O implementation.

Still open: integrated caller/parser/stale-buffer behavior; all malformed
headers and recovery paths; real timeout/clock edge cases; full session graph;
physical flash sectors; independent seed/key and firmware applicability;
checksum/stock-read confirmation. This remains a single vendor artifact,
not independent confirmation sufficient to declare the family complete.


### Subsequent integration test

[7SM-status-integration.md](7SM-status-integration.md) supersedes only the
statement above that the stale-buffer scenario has not been executed. Original
parser and polling loops now execute together in 16 synthetic cases, including
marker-only input with preloaded second output byte 21 versus 22. The predicted
resend distinction is demonstrated under that model. Real buffer provenance,
response scheduling, ECU acceptance and all untested combinations remain open.
