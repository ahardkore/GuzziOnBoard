# 15x final range check, repeat policy and callback return

[V] Original caller instructions with explicitly stubbed callees, not an
accepted ECU exchange. The hash-guarded artifact is **IAW15xWriter_V0.27.exe**;
SHA256 is asserted/recorded in `verify_15x_completion.py` and
`15x-completion-results.json`; archive/source identity and complete PE maps
remain in `expanded-provenance.json`. Exact instructions and stub ABI evidence:
`IAW15xWriter_V0.27-completion-excerpts.txt`.

## Original final-stage slice now reaches retry or actual function return

`verify_15x_completion.py` executes **402bcf** through the original final range
query, comparison, repeat decision, completion UI and cleanup. It stops at
**40283b** if the caller elects a repeat; otherwise it reaches the return
sentinel through the actual **4031a9 ret4**. It does not execute the preceding
programming loop or earlier handshake in the same emulator run.

The explicit synthetic saved-register/return frame has object at baseSP+48,
handle at baseSP+04, prior outer counter at +1c; object+0c=4000 and
object+10 WORD=1234 (hex). The final query helper403b49 is stubbed, so its
returned sum/failure is constructed, not captured or freshly calculated from
real ECU memory.

1. **402c05..402c15** queries sum over start=object+0c through **bfff**, via
   **403b49**. Return is saved at local+0c. Test checks exact handle/range.
2. Display/logging **402c1e..402cba** is traversed using explicit temporary,
   string, number-formatting and UI stubs. At **402cbf..402ccd**, the full
   returned DWORD is compared against zero-extended **object+10 WORD**.
3. On equality, helper **4042d4 at 402cd3** runs, but its result is **not
   checked**. Local+1c is set to **4 at 402d0e**, then common decision follows.
   Stubbing the finish helper to -1 still takes exactly this success path.
4. On inequality (including negative query result), counter increments at
   **402d1b..402d20**. If new counter>=3, **402d2b -> 402e07** without a
   retry message. Otherwise sign of query result selects either nonnegative
   `(C)` or negative `(T)` message path (**402d31..402e02**). The meaning of
   the letters is not inferred beyond the artifact strings.
5. Common decision **402eda..402ee1** jumps to **40283b** when counter<3.
   **This repeats from the command/ack gate before the countdown and image
   loop, not merely from the final checksum query.** The preceding admission
   setup/range/status gates at4027df are not repeated by this backward edge.
6. Otherwise **402ee7..402f8c** chooses success text only when counter==4,
   failure text otherwise. Direct hash-guarded UTF16 literals are
   **427ab0** `Programming Ok! (done and verified)` and **4272b6**
   `Sorry! Something went wrong.`. These are vendor UI labels, not this
   report independently verifying programming.
7. Both paths converge at **40314d**, which subsequently assigns title
   **4273c2** `Info` and message **42714a** `Switch off ignition.` via
   **403159 /40316a**. That is artifact text, not an instruction to operate
   hardware. Earlier success/error text is not the final UI assignment.
8. Handle cleanup **40864e at 403193** executes, then **403198 clears EAX**.
   String free **423f10 at 40319e** preserves EAX (original helper pushes EAX
   at423f13, pops it423f2f). Final **4031a9 ret4** returns **zero**, irrespective
   of success/failure UI under all modeled completed paths. A Boolean callback
   return is not the protocol-success indicator.

## Seven cases and asserted boundaries

| Synthetic range result | Prior counter | New counter | Finish helper | Outcome |
|---|---:|---:|---|---|
| Matching1234 | 0 | 4 | return1 | Success UI, later Info, cleanup, EAX0 |
| Matching1234 | 0 | 4 | return-1 | Same caller outcome; helper result ignored |
| Mismatch1235 | 0 | 1 | skipped | Repeat at40283b |
| Mismatch1235 | 1 | 2 | skipped | Repeat at40283b |
| Mismatch1235 | 2 | 3 | skipped | Failure UI, later Info, cleanup, EAX0 |
| Negative-1 | 0 | 1 | skipped | Repeat at40283b, negative-message path |
| Negative-1 | 2 | 3 | skipped | Failure UI, later Info, cleanup, EAX0 |

Each case checks query arguments, counter, reached finish/cleanup calls, stack
and stop VA; completed cases check zero EAX and final direct UI literal
assignments. The handle-cleanup stub returns55 hex deliberately, ensuring
original caller clears it rather than the test supplying zero. Saved frame
cleanup yields baseSP+4c; repeat preserves baseSP.

Stub boundaries are all listed in JSON/script: original range/finish helpers,
UI, temporary/string formatting and handle/free runtime helpers. Numeric
formatter **422b40** consumes **three** arguments, matching **422b6d ret0c**;
this matters to keeping the outer counter and object pointer aligned.
Text concatenation/allocation and actual cleanup APIs are not modeled.

Reproduce:

```
python verify_15x_completion.py /path/to/GuzziOnBoard
```

## Static context and unresolved work

Finish helper4042d4 builds **03 05 00 05** at **404309..404315**, checks send
count4 at **40432d**, waits for four queued echo bytes and drains them, then
calls parser4022d3 with timeout200 decimal. At **404372..404377**, parser -1
is mapped to1; this is static context, not a newly tested accepted finish
exchange. Its ignored result in the caller must not be silently normalized
into a mandatory acknowledged finish.

Together with `15x-program-control.md`, this closes the prior final-range /
outer-repeat / normal common-cleanup trace for the shown writer path. It is
**not yet whole-function execution from entry**: initial handshake, earlier
failure paths, command-gate-failure repeat behavior, per-variant applicability,
source validation and nonempty receive draining remain separate analysis.
Physical erase geometry and EEPROM excluded-tail rationale remain unavailable
from this result. Independent confirmation remains deferred, not fabricated.
