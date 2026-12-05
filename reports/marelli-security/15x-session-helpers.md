# 15x callback with original setup, range, status, command and finish helpers

[V] Original-code integration with synthetic response **bytes**, not stubbed
query results. No independent ECU confirmation. Artifact
**IAW15xWriter_V0.27.exe**, SHA256
`69efcb0fd137931e660fd378a3c568a2cf668b14a9af6521c274ed13f521c022`.
Archive/source identity and PE maps: `expanded-provenance.json`.
Exact additional instruction evidence:
`IAW15xWriter_V0.27-session-helpers-excerpts.txt`; earlier callback, receive,
program-control, handshake and completion excerpts remain applicable.

## Which previous boundaries have been removed

[C/V] `verify_15x_session_helpers.py` begins at enclosing callback **402457**
and runs through actual **4031a9 ret4** (or the disclosed bounded repeat).
Unlike `verify_15x_callback.py`, it **does not stub** setup40344a, range403b49,
status4020b0, command401fde or finish4042d4. Those original helpers build their
requests, consume synthetic echoes, call original receive routine4022d3,
classify response bytes and return to the original caller. Original image
scheduler/block helper404156 and byte getter4230c0 also execute.

The code hooks helper entries and their actual return sites solely to observe
and assert arguments/results; it does **not** replace their return registers
or skip their instructions. All non-block helper request/response bytes and
original returned values are recorded in the result JSON. Every block packet
is independently checked against the constructed immutable source.

Remaining stubs: connection/cleanup, synthetic clock, Sleep, serial send/
queue/read, runtime prologue/copy/scratch allocation/free, strings/numeric
formatting and UI. These are explicit in script/JSON. Scratch allocator4156d8
supplies one mapped512-byte buffer for these non-nested helper invocations;
free41582b models its release boundary, not a real allocator. String formatting
is placeholder-only (including four-argument422e00 for status-mismatch UI).
No real OS/transport API, stock-file validation, PE startup or device operation
executes. Nothing here is an operational flasher.

## Original helper contracts now exercised in the callback

| Helper | Entry / original caller return site | Request in send stub | Synthetic response / observed helper result |
|---|---|---|---|
| Setup | 40344a /4027e8 | `03 00 00 00` | Valid0d ->1; valid42 ->-3 |
| Range sum | 403b49 /402806 or402c1a | `07 71 start_be16 end_be16 sum_be16` | Valid8e plus BE16 word -> that word |
| Status word | 4020b0 /402827 | `03 30 00 30` | Validcf0120 ->120 hex; cf0121 ->121 |
| Command gate | 401fde /402844 | `04 72 04 00 76` | Valid09 ->1; valid42 ->-2 |
| Finish | 4042d4 /402cd8 | `03 05 00 05` | Valid09 ->1; empty response/parser timeout-1 also ->1 |

Responses use the previously recovered frame format and BE16 checksum; this
work connects existing vocabulary rather than rederiving a checksum. Original
range packet fields/checksum and response extraction run, not Python-returned
sum values. The synthetic source's local expected WORDs are explicit test
inputs, **not stock-image checksum evidence**.

Important exact branches:

- Setup parser1 with byte+1!=0d becomes **-3 at4034fb**, after
  **4034e1..4034f9**. This is a real-setup-helper -3 path, not a newly found
  -3 return from the image block helper. Earlier statements about the latter
  remain unchanged; the callback treats setup-3 as admission failure.
- Status parser1 plus marker cf yields BE16 bytes+2/+3 at
  **402152..402175**, compared by caller against120 hex at40282f.
- Command parser1 plus marker other than09 becomes-2 at
  **402076..40208f**. Its caller repeats without incrementing outer counter,
  as the prior bounded stub-result test found.
- Finish explicitly maps parser-1 to1 at **404372..404377**. The integrated
  no-response case now exercises that real branch, before caller402cd8
  ignores the result and goes on to its success marker. No actual ECU finish
  response or accepted programming outcome is established by this behavior.

## Ten cases

1. Normal response bytes: one pass,256 original image packets, original final
   range result1234, finish, cleanup, actual callback return0.
2. Final range bytes give1235 then1234: two complete image passes/512 packets.
3. Three final1235 words: three image passes/768 packets, failure/cleanup,
   actual return0, no finish.
4. Five valid0a block replies: five original-helper/parser -2 results at the
   same first offset; no final range check; cleanup and return0.
5. Connection returns0: no handshake/helper packets, actual return0.
6. Repeated valid42 command responses: original command helper returns-2
   three times; deliberately stop at the fourth command entry, counter0,
   no image blocks/countdown/final sum/cleanup. This is a bounded liveness
   observation, **not** a completed return or observed ECU hang.
7. Normal data/final sum, then **no finish response**: original receive
   routine exhausts its200 empty waits, finish maps-1 to1, caller completes
   its original success path and returns0.
8. Setup reply42 instead of0d: original helper returns-3, callback rejects
   before range/status/programming and returns0 after common cleanup.
9. Admission range word5679 instead of expected5678: original helper returns
   that mismatching word; callback rejects before status/command/programming.
10. Status responsecf0121 instead ofcf0120: original helper returns121;
    callback rejects before command/programming, traversing original
    status-mismatch UI with formatting stubbed, then returns0.

The success/mismatch cases assert exact1/2/3 passes and101 Sleep100 calls per
pass (no actual sleeping). All connected cases handshake once; initial50/15
calls are recorded. All cases assert original helper return values, callback
stack/return or explicit bounded-stop stack, source immutability and complete
synthetic echo/response consumption. The original per-call empty-wait parser
behavior is retained, not replaced with a clock timeout.

## Reproduction and remaining completion work

```
python verify_15x_session_helpers.py /path/to/GuzziOnBoard
```

Saved evidence: `15x-session-helpers-results.json` (ten cases).
This supersedes the earlier stubbed-helper integration boundary **for these
modeled scenarios**, not every error combination. Whole callback source
representation/admission remains constructed, and per-15M/15RC/15P firmware
applicability is not inferred from one tool label. Actual connection/serial
API error behavior, partial/missing echo, file validation/representation,
physical erase geometry and EEPROM excluded-tail rationale remain unresolved.
Independent confirmation stays deferred; tests are not a substitute for it.
