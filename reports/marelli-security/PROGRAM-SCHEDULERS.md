# 7SM / 59M / MIU G3 complete local scheduler recovery

[V] Hash-guarded original local routines executed from entry through return,
with **all protocol, UI, runtime and OS callees stubbed**. These are test-only
host schedulers, not flashers or accepted ECU transactions. No real file,
serial, OS, erase, program or security API executes. Every stub address and
case outcome is in the linked result JSON; source identity/PE maps remain in
`expanded-provenance.json`. Instruction evidence is in the three new
`*-program-loop-excerpts.txt` files. This closes local scheduler branches,
not full connection/session graphs or physical geometry.

## 7SM Writer 0.08 — 406aa6..406d62

SHA256 `e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249`.
`verify_7sm_program_loop.py` / `7sm-program-loop-results.json`: **11 cases**.

1. **406abf..406ad7** requests helper 404551 with start 6000, mode 1,
   length aa000 (all addresses/lengths hex unless stated). A signed result
   <=0 returns zero via **406ae1 -> 406d56**, without erase or exit.
2. Sleep(50 ms) **406aec**; erase/status wrapper **404b8c at 406b35**.
   Failure returns zero without prelude or transfer exit (**406b3c**).
3. On erase success, fixed-prelude wrapper **404820 at 406bd3** must return
   nonzero (**406bda**) or routine returns zero without transfer exit.
4. Source starts at object+5b (**406be0..406be8**). Loop uses negotiated
   result as capacity, truncates final block to b0000-offset at
   **406bf5..406c13**, and calls 4029e1(handle, object+4f, offset, count)
   at **406c2a**. Nonzero advances source; zero latches failure without retry
   (**406c7b**). Sleep(50) occurs after every attempted image block.
5. Termination checks offset >= **affff**, not b0000, at **406c8d..406cad**.
   With normal start 6000/capacity128 (decimal), 5,440 image blocks cover
   aa000 bytes and end at b0000. A synthetic one-byte capacity at afffe
   stops at affff after one byte, omitting the final byte; the two-byte
   case covers both. This is a boundary observation, not evidence that the
   actual negotiation can yield 1 or that a real image is truncated.
6. After a block failure or loop completion, **406cb3** sets global 42f7e8=1,
   calls transfer exit **406a27 at 406cc1** regardless of prior failure, then
   rejects failed exit or latched block failure (**406cc8..406ce0**).
7. Only then Sleep(100) **406d2e** and final wrapper **404f4f at 406d3b**.
   A nonzero final wrapper sets result1 (**406d4f**). Actual return is
   **406d62 ret 8**.

Cases: normal full traversal, non-divisible remainder, final two-byte window
with capacities1/2, setup0/-1, erase/prelude/first-block/exit/final-status failure.
No protocol helper is integrated here; earlier parser/block/status tests are
separate evidence, not one combined whole-session execution.

## 59M / type-1 5x Writer 0.24 — 40253f..4026c8

SHA256 `77207c5ad99454791718897b5554c4ba2db32bb40227d8854b41ce2725d1df16`.
`verify_59m_program_loop.py` / `59m-program-loop-results.json`: **8 cases**.
The type-1 mapping in `59M.md` is retained; adjacent type-2 behavior is not
imported into this routine.

- Source offset starts at object+4d, end-exclusive = start+object+51
  (**40254e..402568**). The synthetic normal object uses 4000/3c000.
- Download **4031cb at 4025ba** always receives address4000, mode3,
  length3c000, independently of the source object's length. Signed result
  <=0 bypasses both blocks and exit (**4025c9 -> 4026bc**).
- Positive result N initializes data count **N-1** (**4025cf..4025d4**).
  Remaining bytes <N replace the count (**4025e2..4025f8**).
  Helper **402737 at 40260f** receives handle, object+49, offset, data count.
- Block success advances source (**402618..402620**); failure latches local+14
  (**402660**), no retry or Sleep in this scheduler. Loop ends at offset>=end
  or failure (**402668..402686**).
- Global42d4b4=1 and exit **4032da at 40269a** occur even after a block failure.
  Failed exit also latches failure; result1 only if neither failed
  (**40269f..4026b5**). Final return **4026c8 ret8**.

Normal stub N=129 yields **1,920 x128-byte data blocks**, total3c000.
N=1 and nonempty source yields repeated **zero-length** attempts with an
unchanged offset. The test intentionally stops at the **third block-helper
entry** and asserts this bounded observation, not an actual function return
or an observed ECU hang. No loop timeout/positive-progress guard is present
in the displayed original scheduler. A zero-length synthetic source still
attempts a zero-byte block once before exit: the loop is post-tested.

Cases also cover remainder257, setup0/-1, first-block failure, exit failure.
These object mutations are test inputs, not established reachable valid files.

## MIU G3 Writer 0.06 — 403028..403215

SHA256 `4774de85239504d021a0a9f934e6b04c9f679833f1798b1aa09f721dec2e3248`.
`verify_miug3_program_loop.py` / `miug3-program-loop-results.json`: **7 cases**.

[MIUG3-orchestration.md](MIUG3-orchestration.md) traces the sole caller of
this scheduler: **0x404f8c**, inside the outer session orchestrator
**0x4043d0** (enqueued callback at **0x401875**).

- Download **402f19 at 403090** receives c20000/mode3/length60000.
  Signed result <=0 returns0, no exit (**40309f -> 403209**).
- Source start is object+4d (**4030b7..4030bf**); static preparation sets that
  field to **1fff8 at 405566**. This store is quoted separately, not the
  entire preparation routine executed by this verifier.
- First block is exactly eight source bytes via **40282a at 4030d7**. If it
  fails, failure is latched at **4031d1** and transfer exit still occurs.
- On prefix success, Sleep50 (**4030e8**), source+=8, then **4030f8** overwrites
  negotiated size with **7f hex /127 decimal**. Data capacity becomes **126**
  at **403100..403105** regardless of original positive result. Original
  setup values127 and1 give identical modeled complete block schedules.
- Data loop uses remaining=80000-offset, clamps if remaining<127, calls
  40282a at **40313e**, advances only on success, sleeps50 after successful
  data blocks; failure latches at **403198** with no retry.
- Loop tests offset>=7ffff or failure (**4031a0..4031c0**). An additional
  Sleep50 at **4031ca** precedes common exit **40526e at 4031e7**. Global
  42d50c=1 at **4031d9**; failure of exit sets the same latch. Result1 requires
  no prefix/data/exit failure (**4031fa..403202**); **403215 ret8**.

Modeled normal start1fff8 schedules **3,122 blocks**: prefix8, then
3,120 x126 + final96. Total **60008 source bytes**, not declared60000.
Final source data block begins **7ffa0**, length60 hex /96 decimal.
This closes the earlier partial host-loop trace; the prefix's actual
preparation/encoding, ECU meaning and accepted length discrepancy remain open.
Cases also test setup0/-1, prefix failure, first-data failure and exit failure.

## Reproduction and limits

```
python verify_7sm_program_loop.py /path/to/GuzziOnBoard
python verify_59m_program_loop.py /path/to/GuzziOnBoard
python verify_miug3_program_loop.py /path/to/GuzziOnBoard
```

Every case checks the reached calls, each scheduled offset/count, exact final
stack/result (except the explicitly bounded N=1 case), and relevant sleeps.
No source bytes are read by the stubbed block helpers: these tests establish
scheduling, not encoding, wire frames, send/parser behavior or ECU writes.
No physical-sector geometry is inferred. Full caller prerequisites remain
separate unfinished static tasks; independent confirmation is deferred by
scope, not silently supplied by these tests.
