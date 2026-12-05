# 15x original enclosing callback integration, connection to return

[V] Hash-guarded original-code integration with synthetic object, API and
query inputs. Artifact **IAW15xWriter_V0.27.exe**, SHA256
`69efcb0fd137931e660fd378a3c568a2cf668b14a9af6521c274ed13f521c022`.
Archive/source identity and PE section maps: `expanded-provenance.json`.
Instruction evidence: earlier program-control, handshake, receive and
completion excerpts, plus `IAW15xWriter_V0.27-callback-excerpts.txt` for entry
and the command-failure path.

## Entry-to-return boundary now tested

[C/V] `verify_15x_callback.py` starts at actual enclosing callback entry
**402457**, not an injected local frame in the middle of the routine. The
original prologue allocates/zeroes its locals. A synthetic caller supplies
only a return address and object pointer; object fields identify a constructed
64-KiB byte-pattern source, start4000 and two expected sum WORDs. This is not
a stock image or valid-file admission proof.

The original callback, handshake, countdown, image scheduler, block helper,
receive parser and final checksum-repeat/cleanup logic execute together.
**404156,4022d3 and4230c0 are not stubbed**. The test observes each original
block-helper return at402a67. It checks every complete outgoing packet against
its source slice and the already recovered frame/checksum transcription.
Packets go only to an in-memory send stub; no serial operation occurs.

Still stubbed (all addresses recorded in JSON/script): connection/cleanup,
clock, transport queue/read/send, Sleep, runtime allocation/copy/string/UI,
setup40344a, admission/final range query403b49, status-word query4020b0,
command gate401fde and finish4042d4. These query helpers are not replaced by
real ECU evidence. File preparation and other PE callbacks/entrypoint never
execute. This is a complete enclosing-callback control-flow test under those
boundaries, **not an entirely original end-to-end protocol implementation**.

## Connected normal path

1. Original entry **402457..40246c** zero-initializes locals. Connection
   **40875b at4024aa** is given nine stack arguments; the test checks first
   argumentffffffff and baud-position immediate **4b00 hex /19200 decimal**.
   This is the modeled caller's argument, not testing the actual API config.
   Return0 branches **4024b8 ->403198**, skipping handle cleanup.
2. Successful synthetic connection traverses original UI setup and handshake
   **402663..40274d**. Send stub receives80 and supplies echo80 then55; the
   actual handshake consumes them. Actual Sleep helper is stubbed, recording50.
3. After a recorded15-unit/ms Sleep at **4027da**, original admission order is
   setup40344a, rangefa00..ffff compared with object+12, status query required
   to return120 hex, command gate401fde. Those helper results are synthetic.
4. Command success reaches the original countdown **40290b..402948**:
   values100 down through0 cause **101 calls of Sleep100 per pass**. No real
   waiting occurs in tests.
5. Image loop **402a13..402bcf** schedules **256 x128-byte** blocks from source
   4000 throughbfff, exercising original block construction, echo draining,
   parser and09 enforcement on each attempt. The source buffer is unchanged.
6. Original final range check queries4000..bfff and compares with object+10.
   On a modeled mismatch, original backward edge **402ee1 ->40283b** repeats
   command gate, countdown and all256 blocks; it does not redo connection,
   handshake or the earlier admission setup/sum/status gates.
7. Matching final sum invokes finish helper and sets outer counter4;
   three mismatches exhaust the counter at3. Both terminal paths execute
   common UI/handle cleanup and original **4031a9 ret4**, returningEAX0.
   Synthetic caller stack is restored exactly to entrySP+8.

## Six integrated cases

| Case | Image block attempts | Command calls | Final range queries | Outcome |
|---|---:|---:|---:|---|
| First final sum matches | 256 | 1 | 1 | Finish, cleanup, return0 |
| Mismatch then match | 512 | 2 | 2 | Full repeat, finish, cleanup, return0 |
| Three final mismatches | 768 | 3 | 3 | Full passes, no finish, cleanup, return0 |
| Five original-parser0a block failures | 5 | 1 | 0 | Same first offset retried; cleanup, return0 |
| Connection returns0 | 0 | 0 | 0 | No handshake/handle cleanup; return0 |
| Command gate repeatedly returns0 | 0 | 3 completed | 0 | Explicit bounded stop at fourth command entry |

All connected cases handshake exactly once. Each completed image pass
contributes101 Sleep100 calls. The five-negative block case still traverses
one countdown, but never final range query. All source buffers remain
byte-identical, all synthetic echo/response queues are exhausted and final
returns/stacks are asserted for the five completed cases.

## Command-gate failure does not consume the outer-pass counter

[C/V] Original failure path **402849 ->402e0c..402eda** performs UI/logging,
then tests the outer counter at **402eda..402ee1**, without incrementing it.
The counter increment at **402d1b..402d20** belongs to **final sum mismatch**,
not the failed command gate. The original zeroed counter therefore remains0
when the command stub continually returns0, and the backward edge repeatedly
re-enters40283b.

The sixth case deliberately stops at **fourth401fde entry**, after three
failed command results were processed by original caller code. It asserts
counter0, three completed command calls, no image blocks, no countdown,
no final sums/cleanup and unchanged source. EIP is inside the command helper,
with its return address/argument still on stack. This is **not a completed
callback return**, an exhaustive liveness proof or an observed real-device
hang. The helper's real behavior might return a different result; it remains
stubbed in this test. No caller-side Sleep is reached between these failed
command repetitions (only the earlier50/15 calls are recorded).

## Reproduction and remaining artifact gaps

```
python verify_15x_callback.py /path/to/GuzziOnBoard
```

Saved evidence: `15x-callback-results.json`. This closes the previously open
connection-to-return callback **control-flow integration** for the listed
paths, not all helper semantics or failure combinations. Existing narrower
verifiers retain their exact boundary tests.

Still unresolved: real connection/queue/API failure semantics, partial/missing
echo handling, original setup/admission/status/command/finish helper integration,
file validation/representation and per-15M/15RC/15P predicates, physical
flash/erase geometry and EEPROM excluded-tail rationale. Independent hardware
confirmation remains deferred, not claimed. No flasher, vendor PE startup,
real OS/serial API or device erase/write/program operation executes.
