# 59M writer session, final check, bounded final poll and protocol-tail helpers

[V] Forty-one original-helper/parser experiments; synthetic byte queues only.
No PE startup, Windows/serial API, device operation or ECU programming executes.
Artifact **IAW5xWriter_V0.24.exe**, SHA256
`77207c5ad99454791718897b5554c4ba2db32bb40227d8854b41ce2725d1df16`.
Source/member/section provenance: `expanded-provenance.json`. Exact supporting
instructions: `IAW5xWriter_V0.24-session-tail-excerpts.txt`.

## Helpers now executed with original parser404c25

| Role / original entry | Original-built payload | Parser requested service / target / timeout | Acceptance |
|---|---|---|---|
| Session4044eb | `10 85 03` | 10 /f1 /1000 | Exactly1 copied data byte |
| Final range check404576 | `31 01 field1_be24 field2_be24 sum_be16` | 31 /f1 /5000 | Exactly1 copied data byte |
| One final poll404fac, called by wrapper406453 | `33 01` | 33 /f1 /1000 | Exactly1 copied data byte |
| Protocol-tail helper404841 | `20` | 20 /f1 /1000 | Exactly1 copied data byte |
| Protocol-tail helper404083 | `82` | 82 /f1 /1000 | Exactly1 copied data byte |

[V] All these helper success predicates compare the original parser's returned
count to1; **none checks the copied byte's value** in the listed helper body.
Tests supplying one data byte00 andff both return helper1. No-data positive
frames (parser0), two-data-byte positives (parser2), negative7f/78 (parser-2),
corrupt positive checksum (parser-3), and silence (parser-99) return helper0.
The already recovered parser/framing/checksum vocabulary is reused; these are
not independently observed response forms or confirmation of ECU acceptance.

Lower TX4054b6 receives `(handle,2,42d56c,payload_length,f1,flag,3)`; flag is1
for the range check and0 for the other four. Each modeled TX return0 is ignored
when an independently supplied valid response stream still produces count1.
This is a deliberate count/data combination to test branching, not a claim
about real API behavior after transmit failure.

## Original final range-check field order

[V] Caller **403da2..403dbd** pushes object+59, object+55,
zero-extended **WORD object+5d**, handle; actual helper argument order is
`(handle,sum,field1,field2)`.

Original **404588..404616** constructs service31/sub01, serializes the two
DWORDs' low24 bits in BE order, then serializes the sum asBE16. The constructed
test values4000/3ffff/1234 produce `31 01 00 40 00 03 ff ff 12 34`.
These are test fields, **not newly proven firmware-derived ranges**. Their
real-file origin and source-image checksum preparation remain separate work.
The existing59M byte-sum transcription is not rederived here. No physical
sector or erase block is inferred from the two address-like fields.

TX call **40463b** is followed by original parser call **404662**, with5000
rather than the1000 argument used by the other helpers. Result gate is
**404667..40466e**; actual return **404681 ret10 hex**. Session's corresponding
calls/gate/return are40452e/404554/404559..404560/404573 ret4.

## Final poll406453: fifty attempts, delay before every attempt

[V] **40645d** initializes retry counter50 decimal. Every iteration calls
**Sleep2000 at40646a**, then original404fac at406473. That helper constructs
33/01, executes lower TX at404fe9 and original parser404c25 at40500f, and
requires count1 at405014..40501b.

- Original wrapper success sets result1 at40647c and exits.
- A failed helper decrements the counter at406485..40648a. Counter0 or success
  exits; otherwise4064a9 loops back to406465.
- Actual return is **4064b6 ret4**.

Unlike the previously recovered security key-failure path, this local final
poll does **not** reset its counter after each failure. Complete runs show50
failed attempts return0, while49 failed no-data responses followed by a valid
one-data-byte response succeed exactly on attempt50. A successful first poll
still records its initial Sleep2000. Fifty recorded2000 delays do not establish
a real100-second total timeout: parser/driver work adds separate time and the
clock/Sleep are synthetic, not real elapsed measurements.

## Original outer ordering and result use (static)

[V/static] The outer routine uses these helpers in this order:

1. **403b0d ->4044eb** session, requiring nonzero at403b14. Later transport
   reconfiguration, security40205c, metadata helpers and pre-program gate are
   separate stages; this test does not flatten them into a validated session.
2. Type1 image scheduler40253f at403d1f; zero result gates to common tail at
   **403d46..403d4b ->403e2c**.
3. Sleep100 at403d9d then **404576 at403dbd**, requiring nonzero at403dc4.
4. Sleep100 at403e07 then **406453 at403e10**, requiring nonzero at403e17.
5. Only after both checks pass is local success flag set at **403e19**.
6. Common protocol tail **403e2c..403e70** calls Sleep100, helper404841 at
   403e3a, then Sleep100, helper404083 at403e5c. Their results control only
   optional log calls (403e41 and403e63); neither tested branch in this static
   slice clears the success flag previously set at403e19.
7. **403eac** later selects UI text from that local success flag. No claim is
   made here that a successful UI string confirms ECU acceptance or that these
   two protocol-tail helpers replace closing the actual OS connection.

Early failures that branch to403e2c still encounter these common protocol-tail
calls. This is exact static caller evidence, **not** a full enclosing-callback
emulation or complete connection/cleanup recovery. The tail helper results
alone must not be reported as the whole function's return or accepted flash.

## Forty-one cases and reproduction

`verify_59m_session_tail.py` executes each original helper from entry to actual
return. For the final poll it enters the actual wrapper406453, running both its
loop and original404fac/404c25 callees. Eight modes per helper =40 cases:
one-data-byte00, one-data-byteff, no data, two data bytes, negative7f/78,
bad checksum, silence, and TX0 plus valid supplied response bytes. The extra
41st case is final-poll success on attempt50.

Stubs are only runtime426410, lower TX4054b6, serial queue/read40a92d/40a967,
clock414256 and Sleep414235. Original byte setter executes. Parser-entry hooks
observe/assert arguments and do not replace results or output. All original
payloads, flag/mode/target, parser budgets, complete stream consumption,
function return and stack cleanup are asserted. Final-poll attempt counts and
Sleep2000 counts must match; parser Sleep1 calls are recorded separately.

```
python verify_59m_session_tail.py /path/to/GuzziOnBoard
```

Saved evidence: `59m-session-tail-results.json`, including first/last response
fixtures and ordered request/response stream SHA256s. Results reuse existing
protocol vocabulary and do not promote synthetic frames to captures.

Resolved: these local session/final-range/final-poll/protocol-tail helper
predicates and the final poll's bounded retry behavior. Still open: full outer
connection/session orchestration, metadata/identity field conversion, actual
file-field provenance/representation, lower transmit framing/driver behavior,
OS connection closure and physical geometry. Independent ECU confirmation
remains deferred. No production provider or operational write interface changed.
