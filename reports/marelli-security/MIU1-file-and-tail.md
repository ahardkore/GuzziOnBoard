# MIU candidate: complete local file gate and post-timing caller tail

[V] = hash-guarded static/original-code synthetic verification. [C] = extends
previously bounded tests. Not independent firmware or ECU acceptance. No PE
startup, file API, serial operation or hardware programming runs.

Artifact: **IAWMIUWriter_V0.01.exe**, SHA256
`c7e37a07bc447b00be993a8471272e6b23bf62b47bd9e7c1be263696bbe4fe36`.
Archive/member identity, source commit and PE section map remain in
expanded-provenance.json. New exact instructions:
`IAWMIUWriter_V0.01-file-and-tail-excerpts.txt`; preparation details also remain
in `IAWMIUWriter_V0.01-preparation-excerpts.txt`.

## File routine 40575e now runs from entry to return

[C/V] `verify_miu_file_gate.py` executes the original routine **40575e..405bab**
with explicit synthetic open/size/read/close and UI/string-runtime stubs.
Unlike the preceding preparation-slice tests, it does not bypass the routine's
file-length, byte-count or ten-marker decisions. The original sum, buffer
mutations and encoder **4022fa** execute together on the successful modeled
path. Full output buffer equality is checked against the existing pure
encoding transcription and previously documented preparation mutations.

This is **one local file routine**, not the whole writer, and its inputs are
constructed test buffers, not valid stock images or firmware authenticity
proof. String conversion/formatting is stubbed; no dialog or filesystem API
inside the PE executes.

| Synthetic case | Routine result | Mode +6b after return | Read / close |
|---|---|---|---|
| 50000-byte modeled file, all ten da markers | 1 | 1 | full / once |
| First marker at 20004 differs | 0 | 0 | full / once |
| Last marker at 20028 differs | 0 | 0 | full / once |
| Reported size 50000, read returns 4ffff | 0 | 1 | short / once |
| Open returns zero | 0 | unchanged (test starts zero) | none / none |
| Reported size 40000, modeled dialog declines | 0 | 0 | none / once |

All sizes/offsets are hex. These are six synthetic scenarios, not an exhaustive
file-validation audit. Alternative size acceptance/dialog behavior, unusual
lengths, API errors and all signature failures are not exhaustively tested.

Important VAs:

- Open result zero branches to return: **4057a9..4057b2**.
- Clear mode after successful open: **4057bc**.
- Length=50000 selects mode 1: **4057c3..405805**.
- Other-size dialog and modeled decline path: **40580a..4058a5**.
- Read count versus expected length: **4058ab..4058e2**.
- Ten marker checks, i=1..10 at image+20000+4*i: **4058f4..405951**.
- Signature failure clears mode: **405944**.
- Short-read branch goes to **405b77** without clearing mode, so return value
  and mode field must not be conflated.
- On admitted path, original preparation and encoding: **405962..405b07**.
- File-close path: **405b8a..405b8e**; result load/return:
  **405b93..405ba9**.

The verifier records stub addresses and asserts final return, mode, close
count, reached reads and whole-buffer content. A partial read preserves the
unread suffix sentinel. Invalid marker and size paths do not mutate the
loaded buffer beyond the synthetic read. The numeric-format stub consumes
three arguments, matching original **425b0c ret 0c**; this ABI matters to
preserving the file-handle local and stack. The original routine's file API
implementations themselves are not validated.

## The enclosing caller's final return is not its success flag

[C/V] `verify_miu_orchestration.py` retains its ten post-timing gate cases,
but now executes from **404ea0** through final cleanup to the enclosing
function's actual **ret 4 at 4052f4**, using a synthetic saved-register/return
frame. All protocol helpers remain stubbed, including the transfer loop.

On the normal post-timing success or failure paths already tested:

1. The local+38 flag selects transient `Success`/`Error` text at
   **405111..405159**, as previously verified.
2. After UI-disable calls, control reaches **4051cd**; a new message is built
   from literal **429b9c** (`Switch off ignition for` plus newlines) and
   **4296ee** (`at least 10 seconds.` plus newlines). These are artifact text,
   **not instructions to the reader to operate hardware**.
3. Object+73 is then assigned literal **42941a**, `Info`, at **40520e**;
   object+77 receives the composed message via **40522d**. Thus earlier
   success/error UI selection is **not the last UI assignment on these paths**.
4. Handle cleanup helper **40a64e** is called at **40525e**. Its semantics and
   return are stubbed, not API-tested.
5. **405263..40526a** tests local+38 but both outcomes reach **4052d2**.
   **4052d2 unconditionally clears EAX**. String cleanup preserves EAX
   (original free-helper evidence **426e0e..426e11**), and function returns
   **zero** in every tested post-timing case, even when local+38 equals one.

Do not promote the callback return into a programming-success Boolean. This
is a caller/UI/cleanup contract in a vendor executable, not a validated ECU
transaction result or an asserted software defect.

## Test boundaries and what was not resolved

Reproduction:

```
python verify_miu_file_gate.py /path/to/GuzziOnBoard
python verify_miu_orchestration.py /path/to/GuzziOnBoard
```

`miu-file-gate-results.json` contains six new cases. The orchestration results
retain ten cases with final EAX/stack assertions and direct UI-literal VA
assignments, including the later Info overwrite. Concatenated strings use
placeholder assignments; their exact runtime allocation/text composition is
**not** emulated. Static source literals establish the message fragments.

The outer test starts after timing, not at full function entry. It uses
explicit string/temporary/UI/free/handle-cleanup hooks in addition to all
protocol helper stubs; stack and saved-frame cleanup are asserted. It does
not run connection, identification, field conversion, initial timing,
security, range commands, transfer or actual device cleanup.

Still resolvable from further static tracing: initial connection/identity
branches and full-path mode reachability, actual field-wrapper conversion,
status/retry policies and integrated parser paths for this MIU binary. The
local file gate and callback tail are no longer entirely untested, but the
**supplied artifacts are not claimed exhausted**. Physical geometry,
independent accepted firmware/security/session evidence and the requested
verified programming capture remain open. MBC1 is unchanged.
