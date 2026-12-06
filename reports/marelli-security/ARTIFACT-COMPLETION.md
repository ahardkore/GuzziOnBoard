# Completion target with independent confirmation deferred

User scope update: **push all to completion minus confirmation**. This defers
independent ECU/stock-read/transaction confirmation, not correctness, exact
provenance, read-only limits or honest unknowns. Existing pure arithmetic and
checksum results are reused rather than rederived. No ECU programming tool
or operational instructions are produced.

## Acceptance categories

- **Recovered:** exact artifact-derived behavior, widths/endianness/ranges and
  relevant branch/error semantics documented with VAs and hash identity.
- **Analysis remaining:** supplied code has an identified untraced path. Do
  not label it blocked merely because independent evidence is deferred.
- **Source-limited:** the supplied artifacts have not established the requested
  capability or physical detail. State the missing applicable artifact; no
  reconstruction is invented to fill the cell.
- **Confirmation deferred:** separate from the above. Synthetic same-artifact
  tests never promote applicability or ECU acceptance.

## Current work ledger

| Target | Recovered foundation | Artifact work still required / source limitation |
|---|---|---|
| 7SM | Two pure key algorithms, transport/parser/status/block/exit, memory windows, preparation transform; complete local scheduler and selector-query/dispatch now tested; UI→worker→scheduler chain and optional erase-tail origin (runtime UI state of component `0xb`, `Only 6 characters`) traced | Full outer connection/session/cleanup, ECU-side meaning and component semantics of the ≤6-byte erase tail, selector-to-firmware identity relation, query-to-firmware identity relation; physical sectors not established. Requested checksum stock-read confirmation deferred, not newly performed. |
| 15M/15RC/15P | Checksum transcription, handshake/setup/probes, memory and EEPROM builders | Local callback/session-helper/parser integration and file-field provenance are now linked below; EEPROM write-path orchestration and admission/correction dialog literals are now traced; 446/447 reconciled from the artifact (`0xfbe-0xe00=0x1be=446`, one last-minus-first expression; loop emits 447 inclusive bytes) and the enqueue's 5-argument stdcall map corrected (`0x1be` is the last argument, event field `+0x18`, a `PostMessageA` parameter and not a size limit), with vendor intent and the excluded tail still open; read-builder suite re-executed (byte-identical output); remaining API/error cases and per-variant predicates and excluded EEPROM tail explanation remain; no conventional key exchange located, not proof of absence. Physical geometry source-limited. |
| MIU G3 | Distinct writer and reader/EEPROM keys, read windows, EEPROM builders; full local writer scheduler now tested; outer session/erase/status graph statically traced end to end ([MIUG3-orchestration.md](MIUG3-orchestration.md): 10400 open, fast-init retry, `10 81`, `21 80` gate, 309/310 bootloader gate, 38400 re-baud, `83 03 32 01 dc 01 00`, SecurityAccess, `3b 99`/`3b 98`, `31 02`, `0x403028` upload, `31 01` checksum, `20`/`82` teardown, mapped failure/abort paths) | Preparation semantics, original parser integration where relevant, ECU-side meaning of the traced graph; physical sectors source-limited. Confirmation deferred. |
| 59M | Model-selected type1 path, key, reader loop and builders; full local writer scheduler and original download/block/exit helper and receive-parser composition now tested | Local type1 pre-program preparation/raw-status gate now tested; local security controller/helpers/arithmetic/parser now tested with explicit UI bypasses; local session/final-range/final-poll/protocol-tail helpers now tested; local file preparation/type selection (both admitted sizes, jump-table gate, dialog admission) and static identity-conversion recovery now tested; full outer callback/connection closure remains; physical sectors source-limited. |
| MIU1 candidate | Key candidates, complete local file preparation/encoder, identity/setup helpers, local program scheduler, post-timing caller through UI/final return | Earlier connection graph, actual field/identity conversion, original parser/status integration and matched firmware applicability; physical map not established. |
| MBC1 | Located reader key path, security builders, editor binary-file extent | No applicable writer established in supplied listed tools. A reader cannot yield a complete programming sequence. Requires an authorized applicable writer/ECU implementation; accepted capture confirmation deferred. |
| MIU G4 / 11MP | No physical geometry recovered; the stored-data readers are now decoded | GuzziCanDiag's `_MIUG4_StoredData.bin` (0x4825aa) and `_11MP_StoredData.bin` (record loop 0x46d09a, a registered callback; count step 0x46cf9c) paths are index→record enumerations, not address reads, and a whole-binary census of all 245 frame builders finds no request carrying an address — so there is no memory window to recover from this binary. That is a property of the artifact, not a gap in the pass. Physical map still needs an applicable memory-service definition/capture. |

## Execution order

1. Close remaining original local scheduler/error branches for priority
   writers without exposing device access. First continuation covers 7SM,
   59M and MIU G3 (`PROGRAM-SCHEDULERS.md`).
2. Resolve full outer caller/session/erase/status paths and family/selector
   predicates using direct instruction evidence, with explicit limits for
   runtime codepage behavior and unavailable artifacts.
3. Finish 15x writer graph and per-variant/source-region conditions; separate
   checksum correction from EEPROM serialization exclusions. *Checksum bound
   selection and the correction condition are done
   ([15x-checksum-bounds.md](15x-checksum-bounds.md)); what remains is the
   write-path graph and a stock read.*
4. Close MIU identity/field conversion and parser integration; don't mistake
   callback return/UI selection for accepted programming.
5. Inspect remaining authorized generic diagnostic leads for G4/11MP memory
   geometry. If none exists, report a bounded source limitation rather than
   “complete geometry.” MBC1 writer absence remains a separate source gap.
6. Reconcile all-family coverage into recovered / analysis remaining /
   source-limited / confirmation-deferred columns, rerun the registered suite,
   and deliver refreshed patch/ZIP.

This is a work ledger, **not a claim these steps are finished**. The current
continuation materially closes scheduler and selector gaps, but there is
still analysis remaining beyond independent confirmation. Physical details
not encoded in the available host tools cannot be manufactured by more tests.


### 15x admission and image-loop continuation

[15x-program-control.md](15x-program-control.md) adds fifteen original-caller
slice cases covering four admission gates and page-boundary scheduling/retries.
The loop retries -1/-2/-3 at the same source offset, accumulates mixed failures
up to five and treats other modeled results as advancing. This is not the
whole write graph: initial handshake, final range comparison and cleanup still
need tracing. No ECU operation, variant mapping or confirmation is implied.


### 15x final range / repeat / return continuation

[15x-completion.md](15x-completion.md) adds seven original final-stage cases.
The final query is compared with object+10 WORD; mismatches repeat from the
command gate before the countdown/image loop while the outer counter is below
three. Equality sets counter4 and invokes a finish helper whose return is
ignored. Both terminal outcomes later select Info text and return EAX0 after
common cleanup. These are synthetic host paths, not accepted ECU operations.
Initial-handshake and other earlier error paths remain unfinished static work.


### 15x initial-handshake continuation

[15x-handshake.md](15x-handshake.md) adds eight original byte-handshake cases,
including deadline equality/resend and explicitly bounded continuous-noise/echo
paths. Send return is ignored; expected55 admits, other bytes are consumed
without a clock check until the queue is empty. Timing import identities are
hash-checked, not executed. Pre-handshake file/connection setup, actual API
behavior and whole-function integration remain separate unfinished work.


### 15x original receive/block integration

[15x-receive.md](15x-receive.md) adds twenty direct-parser and integrated
original-block-helper cases. It establishes concrete -1/-2 paths, byte-count
completion, empty-queue budget behavior, partial output, negative markers and
expected09 enforcement. The caller's -3 retry branch does not prove these
helpers generate-3. This remains synthetic host testing; whole outer-session
integration and earlier input/connection predicates remain unfinished.


### 15x original scheduler/helper/parser integration

[15x-loop-integration.md](15x-loop-integration.md) adds eight integrated cases,
including all256 normal image-loop packets, unaligned boundaries and actual
helper/parser-generated -1/-2 retries. Transport/echo/response are synthetic;
no block-helper return is stubbed. Counter reset, source preservation, exact
packets and timeout/backoff counts are asserted. Outer-session integration,
physical geometry and per-variant applicability remain separate gaps.


### 15x enclosing-callback integration

[15x-callback.md](15x-callback.md) adds six connection-to-return/bounded
original-callback cases with synthetic API/query inputs, original handshake,
countdown, scheduler, block helper, parser and final-repeat logic. It checks
256/512/768 packets across one/two/three image passes. Repeated command-gate
failure does not increment the outer-pass counter; that case is deliberately
bounded after three failed results, not claimed to return. This closes the
listed outer callback control-flow integration, not stubbed helper semantics,
file/per-variant validation, physical geometry or independent confirmation.


### 15x original session-helper integration

[15x-session-helpers.md](15x-session-helpers.md) adds ten whole-callback cases
that remove the setup/range/status/command/finish result stubs. Those original
helpers now build requests and consume synthetic response bytes through the
original parser. A no-response finish case reaches the real timeout-to-success
mapping; wrong setup marker produces-3 and admission rejection. OS/transport,
runtime/UI and source-object inputs remain synthetic, not independent ECU
confirmation, file validation or physical geometry evidence.


### 15x local file gate and callback-field provenance

[15x-file-preparation.md](15x-file-preparation.md) adds eight whole-local-file
routine cases with synthetic file APIs and original decoder/correction/field
loops. Admission requires exact64-bit size65536, full read and markerfa00
before/after conditional decode. It derives callback start and both expected
byte-sum WORDs from the prepared buffer. Accepted encoded files, per-variant
applicability and physical geometry remain open; no stock image or ECU API ran.


### 15x accepted encoded-file path

The file-preparation verifier now has **eleven** cases, including three accepted
encoded synthetic fixtures. Original decoder-derived inverse tables construct
the fixtures (2048 byte-position pairs); original full-file decoding, admission,
start discovery, correction and both callback-field sums must compose exactly.
This closes synthetic accepted-path coverage, **not** independent codec or
stock-file corroboration. See [15x-file-preparation.md](15x-file-preparation.md).


### 15x scan/read boundary closure

The [file-preparation verifier](15x-file-preparation.md) now has **twenty cases**:
scan first/last byte,128-byte alignment edges, bytes outside the scan, zero size
and zero/-1 read results. Original full-routine execution confirms1000..3fff
inclusive scan limits and preserves the distinction between128-byte source
alignment and256-byte checksum alignment. Read failures reject without field
updates and close the synthetic opened handle. These are host-file semantics,
not physical ECU sectors or independently observed OS/transport behavior.


### 15x session-helper I/O boundaries

[15x-helper-io.md](15x-helper-io.md) adds thirty original-helper cases:
normal/zero-send-count/zero-read-count/response-timeout/no-echo/short-echo for
setup, range, status, command and finish. Ten bounded16-poll echo waits never
reach parser timeout or Sleep. Finish rejects send count0 with-1, whereas its
parser response-timeout maps-1 to1; the other four helpers ignore the modeled
send count0 when full synthetic bytes are nevertheless supplied. Read count0
with bytes supplied is similarly unchecked. These adversarial count/data
combinations isolate host-code branches, not actual driver behavior or ECU
acceptance; response interleaving and physical/family applicability remain open.


### 59M original download/block/exit integration

[59m-helper-integration.md](59m-helper-integration.md) adds twelve cases executing
the type-1 scheduler plus original download/block/exit helpers. Lower TX/RX
remain synthetic. Download requires RX exactly1 and extracts an unsigned byte;
block/exit require RX exactly0. Full traversal validates1920 original data
payloads, source immutability and exit after block failure. TX result0 does not
gate these helpers under independently supplied successful synthetic RX. This
closes the listed composition cases, not outer session/security/erase/status,
lower parser/framing, input-file provenance or physical geometry.


### 59M receive-parser boundary resolved

[59m-receive-parser.md](59m-receive-parser.md) adds26 direct original-parser and
13 original scheduler/helper/parser cases. Actual byte streams now generate
the counts used by download (exact1), block/exit (exact0). Corrupt positive
checksum returns-3 after output writes; timeout/truncation can return-99;
negative7f latches-2 even for tested bad/truncated frames. A7f/78 response is
not specially retried: pending-like then positive input still fails the first
block through the original scheduler, then exits. This resolves the previously
stubbed receive boundary for the listed cases. TX/serial/clock remain synthetic;
outer connection/security/erase/status, file representation and physical map
remain open. Independent confirmation is deferred, not inferred from tests.


### 59M type-1 pre-program erase/status gate

[59m-erase-status.md](59m-erase-status.md) adds13 original dispatcher,
preparation/parser and raw-status cases. Type1 routes to4042f6, not the
neighboring type2 helper40624b. The original gate polls33/02 on1000-unit
thresholds, recognizes raw previous73/current02, then requires one additional
byte without checking its value or a deadline. Tests establish signed elapsed
>60000 timeout (equality continues),16-poll bounded missing-trailer wait, exact1
preparation-parser admission and ignored raw-read counts under synthetic
bytes-supplied/count0 conditions. This closes the local gate scenarios, not
physical erasure, erase sectors, full outer session or real serial semantics.


### 59M/5x original security flow and asymmetric retries

[59m-security-flow.md](59m-security-flow.md) adds eleven original-controller,
seed/key-helper/arithmetic/parser cases with explicit UI-only log-span bypasses.
Recovered key arithmetic is reused, not rederived. Ten seed failures terminate,
but each key failure resets the counter to10 before decrementing: eleven key
rejections followed by success complete on exchange12; persistent failures are
bounded at seed entry13 with counter9 and no claimed return. Seed accepts
parser count5 without checking output selector; key accepts count2 and byte+1=34
without checking output byte0. Exact100/1500 delays, serialization, returns and
array cleanup are asserted. Actual outer session/connection/cleanup, file-field
origin, driver behavior and physical geometry remain open; no ECU operation ran.


### 59M session/final-check/protocol-tail helper closure

[59m-session-tail.md](59m-session-tail.md) adds41 original-helper/parser cases
for session, final range check, final-poll wrapper and20/82 protocol-tail helpers.
All require parser count1 without classifying its single output byte. Original
final poll delays2000 before each attempt, stops after50 failures and can
succeed on attempt50; it has no security-style failure-counter reset. Static
outer evidence places final range/poll before the success flag and shows later
20/82 results only gate logging in the displayed common tail, not clearing that
flag. Full outer callback/OS connection closure and file-field provenance remain
open; synthetic byte streams are not ECU confirmation or physical geometry.


### 59M/5AM local file preparation, type selection and identity conversion

[59m-file-preparation.md](59m-file-preparation.md) grows to16 original-helper cases
for entry405970 covering both admitted sizes: type1 (0x40000-byte, encoder4027cf,
object+51=0x3c008, range0x4000..0x3ffff, marker `23 33 fa ff 80 eb 26 a8` plus ff
writes at0x3ff8e) and type2 (0x50000-byte, encoder402afb, object+51=0x4c008, range
0x4000..0x4ffff, marker `c2 07 16 33 6f eb b0 1d`, no ff writes), plus the type2
**21-word** 0x00fa jump-table gate at source+0x00..0x50 stride4 (the loop exits only
when the index exceeds0x14) and the 'Your file is larger than expected (327680) !!!'
dialog with the answer emulated at the branch point: 6 admits as type2 with a forced
0x50000 read, anything else leaves type0. Silent type0 rejection ('This file is to
small !!!') covers all sizes below0x50000 (including the just-over-0x40000 band) and
negative high words. [59m-identity-conversion.md](59m-identity-conversion.md) records
the static recovery of the IAW59M/IAW5AM/IAW5SM compare chain (type gate: 59M→1,
5AM→2, **SM→3 unreachable — no store of3 exists anywhere in the image**), the
wrong-ECU-type UI path (governed by [esp+0x28], not the compare flag), and the
compare flag's dead-store neighborhood. Synthetic inputs are not ECU confirmation;
outer callback/connection closure and physical geometry remain open.

### MIU G3 outer session / erase / status graph

[MIUG3-orchestration.md](MIUG3-orchestration.md) statically traces
Writer 0.06's frameless outer orchestrator (**0x4043d0..0x40526b**, enqueued
callback registered at **0x401875**) end to end with exact VAs and literals:
10400-baud open (`0x28a0`) with five-attempt fast-init retry, `10 81`
request, `21 80` identify gate (nonzero → object+45 flag and hardware/
software display), the bootloader gate — wide-string compare via `0x407060`
(equal → "Are you sure…" confirmation, selector `+0x83 == 7` still rejects)
and the 309/310 (`0x135`/`0x136`) mixed-generation mandatory abort ("File is
for an other ECU bootloader!") — 38400 re-baud (`0x9600`), timing parameters
(`83 03 32 01 dc 01 00` via `0x405993`), the documented SecurityAccess exchange
(`27 01`/`27 02`, wrappers `0x403b3a`/`0x402955`, unchanged), `3b 99`/`3b 98`
programming-date/tester-code writes, `31 02` erase with two BE24 object
fields, the tested `0x403028` scheduler upload gate (object `+0x6b`), the
`31 01` checksum (two BE24 + one BE16), and teardown via `20`/`82` with
Success/Error dialog selection. All in-function failure paths are mapped to
the common finish (`0x405012`) or the abort tail (`0x405242`). No transport,
OS, clock or UI API ran; helper polarity is call-site-branch-scoped only;
ECU-side meaning and physical geometry remain open, as do independent
accepted captures.
