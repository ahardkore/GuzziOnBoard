# 59M/type-1 pre-program erase/status gate

[V] Thirteen original dispatcher/helper/parser experiments, synthetic serial
bytes and clocks only. No erase, write, program or other ECU operation is sent
to hardware. This is a read-only host-code analysis, not a flasher or proof of
physical erasure. Independent ECU confirmation stays deferred.

Artifact **IAW5xWriter_V0.24.exe**, SHA256
`77207c5ad99454791718897b5554c4ba2db32bb40227d8854b41ce2725d1df16`.
Source/member/section identity: `expanded-provenance.json`. Original instruction
evidence: `IAW5xWriter_V0.24-erase-status-excerpts.txt`.

## Correct type-1 route

[V/static] Outer writer calls **4026cb at403ca8**, rejects a zero result at
**403caf ->403e2c**, then later dispatches type1 to the already recovered
image scheduler40253f at403d1f. The gate itself first calls **406702 at4026e7**
with handle and object+55/+59 DWORDs. Only a nonzero helper result proceeds.
It dispatches object+6b **1 ->4042f6 at402705**, **2 ->40624b at40271e**;
other values leave the local result0. This report tests only the type1 path.
The harness explicitly forbids entry to40624b, avoiding accidental transfer of
the neighboring5AM/type2 raw-status behavior to59M.

The full outer connection/security graph is not executed by these tests. The
outer call ordering is exact static instruction evidence; it does not prove
all prerequisite input fields or connection states are valid on a real ECU.

## Preparation helper406702 and original receive parser

[V] Original406702 constructs `31 02 field1_be24 field2_be24` from the supplied
DWORDs at **406714..40678d**, then calls lower TX4054b6 at **4067b1** with
`(handle,2,42d56c,8,f1,0,3)`. Only low24 bits of each field are serialized.
The test object uses4000 and3ffff, yielding `31 02 00 40 00 03 ff ff`.
These are **constructed field values**; this continuation does not establish
their real-file origin or rename field2 as a length/end address without that
provenance. This is not a physical erase-sector map.

Original404c25 parser executes via **4067d7**, with output42d6ac,
requested service31, expected targetf1 and timeout1000. **4067dc..4067e3**
requires parser result **exactly1** and sets helper result1;0,2,-2,-3 cases
produce helper0. The single returned data byte's content is not classified in
this helper. This reuses the parser already recovered in
[59m-receive-parser.md](59m-receive-parser.md), not a new protocol/checksum
derivation. TX return0 is ignored here when independently supplied complete
synthetic response bytes still yield parser1. No real API fidelity is implied.

## Type-1 status helper4042f6

[V] Unlike the preparation parser, this helper recognizes a raw byte pattern,
not a complete checksum-validated response frame.

1. **40430f..404328** initializes UI progress with60000. Clock414256 at
   **40432d** supplies the initial low-DWORD time; threshold starts1000 at
   **404336**. No status request is issued before the elapsed local reaches
   that first threshold.
2. **40433e..404352** checks elapsed>=threshold and increments the threshold
   by1000. It calls original **404bcd at40435a**. That helper builds **33 02**
   at **404be2..404be8**, calls TX4054b6 at404c0d and returns its TX result
   directly, without invoking the receive parser.
3. A zero returned TX result skips the100 Sleep and byte read at
   **40435f..404361**. Nonzero TX triggers recorded **Sleep100 at404368**,
   then queue query404371; at most **one byte** is read at404388 on each
   such poll. The returned read count is not checked before buffer use.
4. **40438d..4043b5** recognizes **previous byte73, current byte02**.
   Previous byte persists across polls, so the pair can be read in separate
   one-byte reads after separate status requests. After every read, current
   byte becomes previous at4043bd..4043c3. No checksum, frame addresses,
   total length or relation to a particular request is checked here.
5. If the pair has not been seen, **4043db..404408** updates signed elapsed
   low DWORD and times out only when elapsed **>60000**, not at equality.
   UI progress updates when elapsed>last_update+100 at40440a..404444;
   **Sleep1 at40444d** occurs on nonterminal iterations. Clock arithmetic
   retains only low-DWORD elapsed; rollover/high-clock edge behavior is not
   independently verified by the small monotonic test clock.
6. After pair detection or timeout, UI progress is reset at40448c. Timeout
   returns0. Pair detection clears the success local at **404498**, then
   waits for **one additional queued byte** at4044a0..4044d9. Empty queue
   calls Sleep1 and loops **without a clock/deadline check**.
7. Once any byte is available, it reads one at4044bb, **does not check its
   content or read count**, sets result1 at4044c0 and returns through
   **4044e8 ret4**. This is not validation of a checksum/trailer value.

[V] The actual dispatcher returns that helper result at40270a..402734 ret8.
Global42d4b4 is unchanged by this tested type1 gate (a sentinel is asserted).
Do not import the neighboring type2 helper's global changes or initial-status
request ordering into this path.

## Thirteen modeled cases

`verify_59m_erase_gate.py` starts at original4026cb. Original406702,404c25,
4042f6 and404bcd execute; hooks observe original helper returns and prohibit
type2 entry. Runtime426410, UI416516, lower TX4054b6, serial queue/read,
clock414256 and Sleep414235 are the only stubs. Original byte setter executes.
The clock advances1000 per call (not elapsed real milliseconds); no actual
sleep or OS/device API runs.

| Case | Original result / observation |
|---|---|
| Preparation parser1; raw73025a | Gate1; pair read across two polls, final5a discarded |
| Same with trailingff | Gate1; trailer value not classified |
| No status bytes | Gate0;60 polls, elapsed60000 continues and61000 times out |
| Raw73035a | Gate0; all bytes read, no7302 pair, same timeout boundary |
| Lone73 | Gate0 after timeout |
| Raw7302 but no additional byte | Deliberately stop on16th trailing queue query; no function return |
| Raw reads supply bytes but return count0 | Gate1; raw read counts ignored under this adversarial combination |
| Preparation positive with zero data bytes | Parser0 -> gate0; no status entry |
| Preparation positive with two data bytes | Parser2 -> gate0; no status entry |
| Preparation negative7f/78 | Parser-2 -> gate0; no status entry |
| Preparation corrupt positive checksum | Parser-3 -> gate0; no status entry |
| Preparation TX returns0 with valid synthetic response bytes | Gate1; preparation TX result not a gate |
| Every status TX returns0 | Gate0;60 polls, no status reads/Sleep100; timeout boundary exact |

Completed runs assert actual returns and correct stack cleanup. The no-trailer
case asserts original execution remains inside the additional-byte wait for16
queue checks with15 intervening Sleep1 calls; **not** an actual infinite-loop
proof, observed ECU hang or completed failure return. The missing trailing byte
is a distinct unbounded local wait after the nominal60000 status timeout.
External cancellation/driver effects are not modeled.

All admitted successful/bounded cases poll at constructed elapsed1000/2000;
timeouts assert the last elapsed comparisons are60000 then61000 and exactly60
status requests. Tests also assert prep parser codes, exact request payloads,
raw consumed bytes, original dispatcher/helper returns, UI initialization/reset,
unchanged global and absence of a type2 call. Invalid early-prep cases do not
enter status or touch its UI. The adversarial count0 tests provide full bytes
independently; they test return checking, not real zero-byte-read content.

## Reproduction / completion boundary

```
python verify_59m_erase_gate.py /path/to/GuzziOnBoard
```

Saved evidence: `59m-erase-gate-results.json`. This resolves the **local type1
pre-program preparation/status gate** for these modeled cases, including exact
poll/deadline and missing-trailer behavior. It does not demonstrate a completed
physical erase, establish sector boundaries or finish the outer session graph.
Remaining59M work: connection/session/security prerequisites, file-field origin
and representation, original lower TX framing/driver behavior, final status/
cleanup and physical geometry. Independent ECU confirmation remains deferred;
no production programming provider or device-access interface is added.
