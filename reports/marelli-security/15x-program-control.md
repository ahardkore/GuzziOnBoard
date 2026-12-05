# 15x Writer 0.27: programming admission and retry loop

[V] Hash-guarded original-code synthetic slices. No ECU/OS/serial operations
execute; the actual program helper is stubbed. Artifact SHA256 is recorded
and asserted in `verify_15x_program_loop.py` and `15x-program-loop-results.json`;
source/archive identity and PE section maps are in `expanded-provenance.json`.
Exact instruction excerpts: `IAW15xWriter_V0.27-program-control-excerpts.txt`.
This is a host control-flow recovery, not a flasher or an accepted protocol.

## Admission after initial handshake: 4027df..40284f

[V] Six synthetic cases execute this original caller slice, checking each
helper's arguments and stopping at the next stage or the original error
branch. The gates, in order, are:

1. **40344a called at 4027e3** must return exactly1, or **4027ed -> 403100**.
2. **403b49 at 402801** is passed handle, startfa00, endffff. Its returned
   range sum must equal **object+12 WORD**, or **402818 -> 4030b1**. This is
   not the same as assuming a valid whole-file checksum.
3. **4020b0 at 402822** must return **120 hex**, or **402835 -> 402f91**.
   Static helper evidence **4020e9..4020f5** shows request bytes
   `03 30 00 30`; on parser return1 and byte+1=cf, **402163..402171** returns
   response bytes+2/+3 as BE16. The semantic name/version of this word is
   not established here; the verifier calls it a status word.
4. **401fde at 40283f** must return exactly1 (not merely positive), or
   **402849 -> 402e0c**. Static helper **402013..402023** constructs
   `04 72 04 00 76`; after receive, parser result1 with response byte+1 !=09
   becomes -2 (**402076..40208f**).

The test cases cover all-pass, first gate0, unequal remote sum, unequal status
word, final gate0 and final gate2. They do not execute these helper internals,
the earlier handshake, countdown or later programming loop as one transaction.
The gates are artifact predicates, not independently verified firmware IDs or
per-15M/15RC/15P applicability rules.

## Page-boundary scheduler: 402a13..402bcf / failure to 402ee7

[V] Nine bounded original-caller cases cover this slice with explicit local
frames, synthetic object fields and program-helper results. Initial source
start is object+0c (**402a13..402a1b**). Source buffer is object+04.

- Each attempt uses **count = 80 hex - (offset & 7f hex)** at
  **402a3c..402a4b**: fill to the next 128-byte boundary, not necessarily
  128 bytes for an unaligned starting offset.
- **404156 at 402a62** receives handle, buffer, offset, count. The tests
  assert every scheduled offset/count and do not call the real helper.
- Results **-2 or -3** at **402a6b..402a81**, or **-1** at
  **402afb..402b03**, roll back the source offset by count while a pushed
  result occupies the stack (**402a83..402a8b / 402b09..402b11**).
- The common increment **402bb3..402bbb** subsequently restores that offset,
  so the next attempt is at the **same** source location. Do not misread
  the rollback as a request to program an earlier page.
- All three negative codes increment the **same** error counter. Its fifth
  consecutive counted failure selects terminal UI/error and jumps to
  **402ee7** at **402af1** or **402b77**. Mixed -1/-2/-3 also accumulate.
- For -1 only, before the fifth failure, Sleep100 at **402b81**, then query
  the receive queue **4086e8 at 402b8a**, draining one byte at a time through
  **408722 at 402ba1** until empty. Tests model an already empty queue; the
  nonempty drain loop is statically located, not exercised here.
- Any result **other than -1/-2/-3** clears the counter at **402baa** and
  advances. Tests explicitly check result0 and99 as well as1; the caller
  does **not** require an exact positive success code at this point.
- Loop ends only when advanced offset equals **c000 at 402bc3..402bc9**.
  This is an equality check, not >=. Normal admitted starts below c000 and
  the boundary sizing align the final advance; malformed start domains are
  not exhaustively tested or validated by this harness.

Cases: normal start4000 (256 x128 =8000 hex bytes), unaligned4003 (first125),
zero/other-positive results advancing, five each of -1/-2/-3, mixed failures,
and four failures then success on each of two pages (counter resets).
The cases assert stop VA, restored stack, final counter, attempts and sleep
counts. They stop before the final range-checksum/status phase, not at the
whole enclosing function's return. No 15x protocol-completion claim follows.

## Additional static block-helper context, not newly integrated tests

**404156** builds a frame with length byte count+7, service72, bytes00/00,
BE16 source offset, then count source bytes (**40416b..4041b5**).
It appends the existing additive BE16 checksum and transmits at **404252**.
Send count must equal frame length (**404259..40425d**) before polling for
that many queued echo bytes (**40425f..404270**), draining the echo and
calling receive/parser4022d3 with timeout100 (**404284..404296**).
This summary references the existing vocabulary; it is not a new independent
checksum or transport derivation. Echo waiting here has no local deadline in
the shown loop; the called queue helper's blocking/error semantics are not
established by these scheduler tests.

After reaching c000, **402c05..402c15** requests range sum via403b49 with
startobject+0c/endbfff. Its subsequent comparison, completion/error UI,
cleanup, initial handshake details and applicable input selection remain
separate unfinished static paths. Physical flash/erase geometry and the
EEPROM excluded-tail rationale are not inferred from this image loop.

Reproduce: `python verify_15x_program_loop.py /path/to/GuzziOnBoard`.
Total **15 cases** (nine loop, six admission). All callee boundaries and
synthetic inputs are explicit in the script. Independent confirmation is
deferred under the current scope; unfinished static work is not relabeled
as a confirmation-only gap.


### Subsequent completion-stage tracing

[15x-completion.md](15x-completion.md) now traces and tests the final range
query/comparison, outer repeat decision and common cleanup through actual
function return. The earlier statement that these paths still need tracing
is superseded for that bounded final-stage slice; full entry-to-return and
initial-handshake paths remain open.
