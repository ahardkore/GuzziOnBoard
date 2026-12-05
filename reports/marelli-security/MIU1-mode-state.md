# MIU caller state: initialized locals, identity/mode filter and UI result

[V] = artifact/static and bounded original-code synthetic tests this session.
[C] = qualification of the earlier deliberately preloaded-local experiment.
No live reachability, accepted ECU operation or complete final-return claim.

Artifact: **IAWMIUWriter_V0.01.exe**, SHA256
`c7e37a07bc447b00be993a8471272e6b23bf62b47bd9e7c1be263696bbe4fe36`.
Archive identity/commit and complete PE section map: expanded-provenance.json.
Exact instruction evidence: `IAWMIUWriter_V0.01-mode-state-excerpts.txt`.

## The result local is initialized, then reused

[C/V] The enclosing function starts at **4042fb**. Its prologue loop allocates
and **zeroes sixteen DWORD locals / 64 bytes** at **4042fd..40430d** before
runtime prologue call **40430f**. New bounded execution from 4042fb to 404314,
with the memory prefilled a5, confirms all 64 local bytes are zero. Runtime
prologue is stubbed; execution stops before clock/connection work.

The result local later referenced at base stack+28 is therefore **not initially
uninitialized memory**. It is reused by earlier calls, including stores at
**404521** (result of 40379d called at 40451c), **40475c** (result of 402544
called at 404757), and **40483c** (result of 40379d called at 404837).
These helpers' meanings/results and all paths to the post-timing slice are not
executed here. The earlier mode-two/preloaded-one experiment remains a valid
local branch test, **not proof of a live uninitialized-result bug**.

## Earlier literal/mode filtering constrains entry

[V] Before that slice, **404c82..404cae** compares a constructed temporary
UTF16 string against literal **IAWMIU** at **4299c6**, via original comparator
**407070**. This comparator returns 1 and clears ZF for equality, 0 and sets
ZF for inequality (**407099..4070a7**). Therefore `je 404cae` at **404c98**
skips the mode check when the strings **differ**.

When the strings match, **404c9a..404ca4** requires object+6b equal **1** to
preserve the earlier result. Otherwise **404ca6** clears the underlying
base stack+28 local. The instruction uses `[esp+2c]` because the temporary
string pointer still occupies one pushed DWORD; helper **4070b0** at 404cae
consumes that DWORD before `[esp+28]` is checked at **404cb3**.

| Synthetic temporary | Mode | Prior local | Local after guard | Branch |
|---|---|---|---|---|
| IAWMIU | 1 | 1 | 1 | 404dc5, next stage |
| IAWMIU | 2 | 1 | 0 | 404ccb, rejection UI |
| IAWMIU | 0 | 1 | 0 | 404ccb |
| OTHER | 2 | 1 | 1 | 404dc5 |
| OTHER | 2 | 0 | 0 | 404ccb |

These five tests execute the original UTF16 comparator and guard, substituting
only temporary-string base lookup **407040** and cleanup **4070b0**. They
inject an equal/different temporary, not a real ECU identity. The string's
construction/conversion immediately before 404c82 is not emulated. The table
does not prove a live non-IAWMIU ECU reaches transfer or final verification.

[C] Thus the earlier post-timing mode-two/local-one case is **filtered out for
the tested equal-IAWMIU input** if this earlier gate is traversed with unchanged
state. For differing strings the local can survive this guard. Full-path
reachability, subsequent state changes and accepted firmware mapping remain
open; neither blanket “mode two always passes” nor “all other modes always
reject” is justified.

## Cleanup failure reaches success UI selection in the tested slice

[V] The existing `verify_miu_orchestration.py` ten cases now continue through
original caller UI branching to **40515e**, rather than stopping at 4050d5.
The success local at stack+38 is checked at **405111**. On nonzero it selects
literal pointers for object+73 / +77:

- **429bce**: `Success` (assignment call **405124**).
- **42928a**: `Programming was successful!` (call **405135**).

On zero, **405148 / 405159** select:

- **429bde**: `Error`.
- **4294c2**: `Something went wrong. Try it again.`

The literal text is decoded from the hash-guarded PE, not inferred from branch
names. UI string assignment itself is stubbed and observed; no window is
created. The cleanup-zero-after-success test reaches the **Success** literals
because its failure does not clear local+38. This verifies the caller's local
classification behavior, not actual successful ECU programming. The test
still stops before final UI-disable/remaining cleanup and does not return from
the whole enclosing function.

## Reproduction / remaining boundary

```
python verify_miu_mode_guard.py /path/to/GuzziOnBoard
python verify_miu_orchestration.py /path/to/GuzziOnBoard
```

`miu-mode-guard-results.json` records **six new bounded cases** (one prologue,
five guards). `miu-orchestration-results.json` retains **ten cases**, expanded
to assert selected UI-literal VAs and the new stop boundary. All protocol
helpers remain stubbed; transmit/parser entries are forbidden. No PE startup,
serial API, OS API, complete session, erase or program operation runs.

Still open: all earlier identification/conversion/connection paths; exact
source/lifetime of every reused result on those paths; intervening state
changes; full final cleanup/return; real firmware applicability and accepted
session evidence. This is an artifact-backed correction of local state scope,
not independent confirmation or a production capability change.


### Subsequent local-tail verification

[MIU1-file-and-tail.md](MIU1-file-and-tail.md) supersedes the earlier test-stop
boundary: the ten post-timing caller cases now run through final return, select
a later Info/message UI assignment and return EAX zero regardless of success
local. Initial connection/identification is still outside those cases. The
report also adds six original local-file-routine tests with synthetic I/O,
without turning synthetic buffers into accepted stock-image evidence.


[C] Further static caller inspection finds **404921 -> 404dc5**, bypassing
the identity/mode guard when helper 402eba returns zero. The guard table is
therefore conditional on traversing that guard, not a universal prerequisite.
See [MIU1-setup.md](MIU1-setup.md); accepted live reachability remains open.
