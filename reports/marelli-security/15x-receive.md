# 15x receive routine and real block-helper integration

[V] Hash-guarded original code with synthetic transport/echo/queue/delay hooks.
Artifact **IAW15xWriter_V0.27.exe**, SHA256
`69efcb0fd137931e660fd378a3c568a2cf668b14a9af6521c274ed13f521c022`.
Source/archive identity and PE maps: `expanded-provenance.json`. Exact code:
`IAW15xWriter_V0.27-receive-excerpts.txt`.

## Original receive routine 4022d3..402454

`verify_15x_receive.py` now executes this full original routine, including
its original unsigned byte-load helper4230c0 (not stubbed). It does not
replace the return value to match the prior scheduler expectations.

[V] Return starts **-1 at4022dc**. Positive queued count at4022f6..4022f8
reads exactly one byte through408722 into caller buffer+index (**4022fa..
40230c**), incrementally overwriting that buffer before validation. Read
API result is not checked. Byte zero supplies lengthL after the first read
(**40232b..40233d**). The completion test uses index==L **before** increment
(**402311..40231b**), so normal completion consumes **L+1 total bytes**,
including the leading length byte. Trailing bytes remain queued.

Queued count<=0 instead calls Sleep(1) and decrements the supplied budget at
**402343..402352**. Nonempty reads do **not** decrement or refresh that budget.
It is a count of empty-queue waits, not a wall-clock/inactivity deadline.
Checks at **402356..402373** stop on budget==0 or completion. No explicit
output-capacity argument exists; one-byte length bounds normal frame span
to256 bytes, but caller buffer capacity is not established by that fact.

On completion, the existing additive BE16 checksum is checked against bytes
L-1/L (**402385..402403**); mismatch sets **-2 at402405**. On checksum success,
response byte+1 equal **0a or0b** also sets **-2 at40242b /40243f**. Otherwise
completion result remains1. The parser has no requested-command parameter;
callers must enforce their own expected response byte. This is the original
routine's contract, not an assertion that arbitrary bytes are accepted by an
ECU. Vocabulary/checksum are reused, not independently rederived here.

## Original block helper now calls the original parser

[V] Nine additional cases enter **404156**, execute its original frame
construction, checksum, send-count test, echo polling/draining, call to
**4022d3 at404296**, and response classification, through actual **4042d1
ret10**. Only runtime copy4230f0, prologue423eb0, transport4086af,
queue4086e8, read408722 and Sleep4121ee are stubbed. The parser itself and
original byte getter execute, not stubbed parser results.

A constructed four-byte source slice at offset4000 produces exact frame
`0b 72 00 00 40 00 10 20 30 40 01 52` into the send stub. The stub returns a
matching byte count, supplies a separate complete echo, then exposes the
synthetic response. **No real transmission occurs.**

After parser result1, helper checks response byte+1 exactly **09**
(**40429f..4042bb**); any other positive-parser response becomes-2.
A short send skips echo/receive and retains initialized return-1
(**404259..40425d ->4042c3**).

## Twenty scenarios

Eleven direct parser cases:

| Synthetic input | Parser result |
|---|---:|
| `03 09 00 09` | 1 |
| checksum-valid byte0a | -2 |
| checksum-valid byte0b | -2 |
| checksum-valid byte42 | 1 |
| Bad checksum | -2 |
| Empty input / budget3 | -1, three Sleep1 calls |
| Truncated input / budget3 | -1, partial output retained |
| Good09 frame plus aa | 1, aa left queued |
| Length0 with one input byte | -1 after budget exhausts |
| Length1 (`01 00`) | -2 |
| Length2 (`02 00 00`) | 1 |

The malformed short-length cases are observations, not valid protocol frames.
There is no minimum-length guard in the displayed routine; the tests map a
large scratch buffer so these are not a memory-safety/production-capacity proof.

Nine integrated block-helper cases repeat the first eight direct cases and
add short send. The valid42 case now returns-2 because the helper expects09;
valid09 remains1. Corrupt/0a/0b become-2; timeout/truncation become-1. Short
send remains-1 without consuming a response. Tests assert packet bytes,
queue remainder, return, actual final stack, partial output and counted sleeps.
The actual queue-helper implementations and nonempty echo-wait failure path
are not validated by the full-echo stub.

## Consequence for previously recovered retries

[C/V] `15x-program-control.md` showed the caller counting -1/-2/-3 as retryable
and advancing for other stubbed values. This new same-artifact integration
establishes concrete paths to **-1** (short send/receive timeout) and **-2**
(checksum/negative marker/wrong positive response). No assignment of-3 occurs
in this original receive routine or displayed block-helper path. The caller's
-3 branch remains a genuine tested branch, **not evidence that these helpers
normally generate-3**. Likewise caller result0/99 tests establish branch
behavior, not demonstrated returns from this helper.

Reproduce: `python verify_15x_receive.py /path/to/GuzziOnBoard`.
Results: `15x-receive-results.json` (20 cases).

Still open: whole enclosing writer graph with these routines integrated,
pre-handshake file/connection and per-variant predicates, API error behavior,
nonempty echo polling/draining failure cases, physical geometry and EEPROM
excluded-tail rationale. Independent confirmation remains deferred. No flasher,
PE startup, actual serial/OS call or device programming executes.
