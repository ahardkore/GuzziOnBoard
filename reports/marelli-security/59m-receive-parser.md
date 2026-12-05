# 59M receive boundary resolved: original parser and scheduler composition

[V] This continuation resolves the previously stubbed **404c25 receive-helper
boundary** for the listed cases:26 direct parser experiments and13 original
scheduler/helper/parser integration experiments. Lower transmit/framing, serial
APIs and clock remain synthetic. It is **not** resolution of every remaining
59M session/erase/file/geometry question or independent confirmation.

Artifact **IAW5xWriter_V0.24.exe**, SHA256
`77207c5ad99454791718897b5554c4ba2db32bb40227d8854b41ce2725d1df16`.
Source/PE maps: `expanded-provenance.json`. Family/type-1 attribution remains
[59M.md](59M.md), not assignment by file size. Exact original instructions:
`IAW5xWriter_V0.24-receive-parser-excerpts.txt` plus the previously published
helper-integration excerpts. Existing framing/checksum vocabulary and test
fixtures are reused from prior parser work, not independently rederived here.

## Original receive routine404c25..404fab

Signature at its call boundary: `(handle, output, requested_service,
expected_target, timeout)`, five DWORD arguments, actual **404fa9 ret14 hex**.
The routine returns a signed DWORD; it initializes result **-99 at404c39**.
It reads **one byte at a time**, not a response structure returned by a stub.

| Behavior | Exact original VA range |
|---|---|
| Initial clock/deadline construction | 404c59..404c6e |
| Queue/read1 and read-count==1 check | 404c72..404c9b |
| Refresh deadline after every successful byte read | 404ca1..404cb6 |
| Accumulate wrapping byte checksum in states1..5 | 404cba..404ce5 |
| First-byte short/addressed/explicit-length selection | 404ce9..404d61 |
| Addressed target and source10 checks | 404d66..404dd5 |
| Explicit payload length byte | 404dda..404df3 |
| Negative7f latch, positive requested+40 or wildcardff check | 404dfc..404ec4 |
| Write output and decrement data count | 404ec6..404f07 |
| Compare checksum; set data count or-3 | 404f09..404f33 |
| Empty-queue Sleep1, result/deadline exit | 404f3a..404f87 |
| Negative latch overrides final result with-2 | 404f8d..404f9b |

[V] Positive return value is the **number of copied bytes after the response
service**, including zero. For example, short synthetic responses:

- `02 74 81 f7`, requested34 -> **1**, writes81; original download helper
  extracts that capacity byte because return is exactly1.
- `01 76 77`, requested36 -> **0**, no output; original block helper succeeds
  because return is exactly0.
- `01 77 78`, requested37 -> **0**, no output; original exit helper succeeds.
- `02 76 00 78`, requested36 -> **1**, writes00; this is a checksum-valid
  positive frame, but the original block helper rejects the nonzero data count.

These byte streams are constructed same-artifact test inputs, not captures or
operational instructions. The differing helper success conventions from
[59m-helper-integration.md](59m-helper-integration.md) are now reproduced with
**actual parser-returned counts**, not injected receive result codes.

## Validation order, errors and pending-response behavior

[V] Data is copied at404edf **before** checksum validation. A valid one-byte
response returns1 and writes its byte; corrupting its checksum returns-3 but
leaves that byte written. Truncating it after data but before checksum returns
-99 with data already written. Output is not rolled back and unused bytes
retain their sentinel value. The parser signature has no output-capacity
argument. An explicit-length255 fixture writes254 bytes into the deliberately
large test output; this is not a safe-buffer claim for all real callers.

[V] The negative7f marker sets a sticky flag at404e18 without checking the
requested service in the following negative payload. At final return that flag
forces **-2**, including tested bad-checksum and truncated negative inputs.
`03 7f 36 78 30` therefore returns-2 and writes3678. There is **no special
NRC78 wait/retry classifier** in this routine: it does not inspect the copied
second negative byte as a pending code.

A complete pending-like frame followed immediately by a valid positive36 frame
in the same synthetic queue is fully consumed but still returns-2 with the
negative output3678. The parser does not reset its frame state to accept that
following frame as a new successful response on this call. Through the actual
block helper and scheduler, this result becomes block failure, stops after the
first data block, calls original exit and returns scheduler0. No retry or
pending-loop success is invented from a7f/78 input.

[V] Wrong requested service and wrong addressed source fixtures return-99;
the wrong-target fixture returns-99 **but writes c4b9** before timing out. This
is an observed malformed-stream state-machine outcome, not a valid addressed
frame or a guarantee that rejected headers leave output unchanged. Requestff
acts as wildcard for positive response service>40 at404e8e..404ec3; it does not
mean wildcard negative handling has been independently confirmed on an ECU.

## Time and serial boundary

The actual called helpers40a92d (queued count) and40a967 (read) remain stubbed;
their original wrappers call serial/Windows runtime code and are not executed.
The test clock414256 advances100 units per call, and Sleep414235 records1
without sleeping. Successful reads refresh the deadline using the supplied
timeout at404ca1..404cb6. Empty-queue paths Sleep1 first, then return immediately
if a terminal result already exists or check the stored deadline otherwise.
Thus even completed frames have one recorded empty-queue Sleep1 in this model.
Empty/truncated positive streams reach-99, not a fabricated-1 timeout code.

Deadline storage retains only the low DWORD of clock+signed timeout; the empty
comparison sign-extends that stored DWORD before a64-bit compare. The tests use
small monotonic values, **not rollover proof or real wall-clock measurements**.
A perpetually nonempty queue bypasses the empty-queue deadline check; static
code alone must not be reported as an observed ECU hang. Continuous noise,
repeated unsuccessful serial reads, cancellation, rollover and driver behavior
are not claimed covered by these scenarios. The parser checks read result==1
before processing/refreshing; the successful-byte stub always returns1.

## Twenty-six direct cases

`verify_59m_receive_parser.py` calls original404c25 and reaches actual ret14
hex. It stubs queue/read/clock/Sleep and a one-byte output setter425510 with
explicit bounds and write recording. No runtime prologue is called by this
parser. A global code hook forbids entry to lower transmit4054b6.

Cases: two ordinary one-byte responses, two-output-byte response, no-data
response, addressed frame, explicit length, wildcard service, negative busy,
negative other service, positive/negative bad checksum, positive/negative
truncation, wrong service/target/source, negative marker only, explicit255
length, empty stream, actual download-capacity response, no-data block and exit
responses, negative pending, pending then positive, pending-marker truncation,
and extra-data block response. Every case asserts exact signed result, copied
bytes, full stream consumption, untouched output tail and stack cleanup.
Saved evidence: `59m-receive-parser-results.json`.

## Thirteen original scheduler/helper/parser cases

`verify_59m_parser_integration.py` starts at original40253f and reaches actual
4026c8 ret8. Original4031cb/402737/4032da helpers and404c25 parser all execute;
parser entry hooks supply only synthetic queued **wire bytes**, not returned
status or output fields. Original byte setter425510 executes here unchanged.
Remaining stubs: runtime426410, UI416516, byte-copy4254e0, lower transmit4054b6,
serial queue/read40a92d/40a967, clock414256 and Sleep414235.

| Scenario | Original integrated outcome |
|---|---|
| Full source3c000/capacity129 | Scheduler1,1920x128 data bytes, exit |
| Source257/capacity129 | Scheduler1, blocks128/128/1, exit |
| Download no-data positive response | Parser0 -> helper0 -> scheduler0; no block/exit |
| Download corrupt checksum | Parser-3 -> helper0 -> scheduler0; no block/exit |
| Download two-data-byte positive response | Parser2 -> helper0 -> scheduler0; capacity ignored |
| Download one byte with capacity0 | Parser1 -> helper0 -> scheduler0 |
| First block positive with one data byte | Parser1 -> helper0 -> scheduler0 after exit |
| First block negative7f/78 | Parser-2 -> helper0 -> scheduler0 after exit |
| First block7f/78 then valid positive | Same failure; full concatenated stream consumed; exit |
| Exit positive with one data byte | Parser1 -> exit0 -> scheduler0 |
| Exit silence | Parser-99 -> exit0 -> scheduler0 |
| TX stub returns0, successful frames still supplied | Scheduler1; demonstrates missing TX-result gate, not real API fidelity |
| Zero source length | One service-only block, then exit; scheduler1 |

Each parser return and resulting helper return is observed and asserted at the
original caller return site. All transmitted payloads, copy pointers/counts,
block offsets, packet-stream hashes, source immutability, exit-global state,
actual scheduler result and stack are checked. Complete frame bytes are
consumed by the original parser, not written directly into its response output.
Saved evidence: `59m-parser-integration-results.json`; first/last fixtures and
full ordered response/payload stream hashes are recorded. Small/zero source
objects remain constructed edge inputs, not admitted files.

## Reproduction / resolution boundary

```
python verify_59m_receive_parser.py /path/to/GuzziOnBoard
python verify_59m_parser_integration.py /path/to/GuzziOnBoard
```

**Resolved:** the previously untraced59M receive-parser return semantics and
its download/block/exit composition for these39 modeled experiments, including
pending-like input. **Still open:** original lower transmit framing/serial
behavior, outer connection/security/erase/status, firmware-file representation,
remaining family predicates and physical erase geometry. Independent ECU or
independent implementation confirmation stays separately deferred. Shared
vendor parser behavior is not independent corroboration of the7SM protocol.
