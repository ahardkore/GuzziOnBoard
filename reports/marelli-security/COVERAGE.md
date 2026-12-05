# Current all-family coverage and completion blockers

This is the **current index and consolidated coverage table**. It supersedes
older coverage tables in REPORT.md/FOLLOWUP.md, not the underlying instruction
evidence. Chronological reports deliberately retain their original findings;
explicit later corrections take precedence.

**Current user target: artifact-derived completion with independent confirmation
deferred. See [ARTIFACT-COMPLETION.md](ARTIFACT-COMPLETION.md) for that ledger.**

**Overall: INCOMPLETE. No requested family meets the independent-confirmation
definition of done.** Finishing synthetic tests or packaging this research is
not protocol completion. Some static traces also remain unfinished. The source
inventory is not evidence that all embedded code has been exhausted.

[V] = checked against authorized artifacts/static code and/or isolated synthetic
emulation. [R] = previously supplied/reconstructed result, not newly independently
confirmed. [C] = corrected prior interpretation. No tag means hardware approval.
No ECU, PE startup, actual serial/OS API or production flasher was executed.

## Source boundary

Authorized mirror commit: **e251b7e5fe9dbe42559461044705a224be1bfdb2**.
`expanded-provenance.json` records **14 analyzed/inventoried PE members** with
archive and member SHA256, manifest matches, image base and every section's VA,
virtual size, raw offset and raw size. Not every inventoried routine is traced.
All exact per-claim VAs remain in the linked family reports and disassembly
excerpts. The research ZIP redistributes no original vendor executable.

[V] `source-evidence-audit.json` hashes and checks all **118 manifest-listed
files / 4,348,064 archive/file bytes**, reads ZIP members to check CRCs, and
records member hashes. It finds **117 ZIPs and one standalone EXE**, including
94 XDF members. No filenames or ZIP-member extensions match the explicitly
listed firmware/capture candidates (.bin/.rom/.hex/.s19/.srec/.pcap/.pcapng/
.log/.csv/.trc). This is an **extension-based search within the manifest only**,
not proof that other extensions, embedded data or the rest of the repository
contain no useful facts. It does not establish independent provenance.

No MIU G4/11MP-specific memory-tool filename was found in this listed tools
inventory. Generic diagnostic binaries exist; that does not prove presence or
absence of memory services. Their full code has not been audited here. Quoted XDF file-region definitions are linked in the follow-up below; no
editor-file extent or table address is promoted to a physical memory region.

## Consolidated coverage table

“Logical” means a utility's requested window, not a physical chip/sector map.
All independent acceptance/checksum confirmation cells remain open.

| Family / priority | Seed→key | Session / blocks | Memory evidence | Checksum | Definition of done |
|---|---|---|---|---|---|
| 7SM / P1 | [V] two 32-bit rotate/XOR variants; first reader-corroborated; model/selector mapping open | [V] timing/security suffix; prelude, block ack, status loops, parser and transfer-exit gate; UI→worker→scheduler chain and erase-tail UI origin traced; complete graph open | [V] flash read [0,b0000), download [6000,b0000), logical EEPROM 1000 bytes; physical sectors open | [R] requested split/minus-one stock-read confirmation missing; [V] host preparation/transform observations | **Not done** |
| 15M/15RC/15P / P1 | Conventional seed/key unobserved; do not invent a 27 exchange | [V] 80/55 handshake, setup, 71/72 builders and boundary logic; per-variant/full error graph open | [V] probe-dependent logical read lower bound 1000/4000 through ffff; EEPROM read 512 bytes vs 447 write-builder payload bytes; write-path orchestration and dialog literals traced, 446-vs-447 wording open; admission/correction dialog literals decoded; physical/per-variant maps open | [V] decoded-buffer dynamic sum/correction; independent validation open | **Not done** |
| MIU G3 / P2 | [C/V] writer mixing differs from called reader/EEPROM division key | [V] security-level calls, memory builders/read-loop behavior; outer session/erase/status graph now statically traced ([MIUG3-orchestration.md](MIUG3-orchestration.md)) | [V] read [c00000,c80000), writer [c20000,c80000), logical EEPROM 1000 bytes; physical sectors open | [R] prior result retained; stock validation open | **Not done** |
| 59M / P2 | [V] model-selected utility path uses five_x arithmetic; independent pair open | [V] session fragment, type-1 read loop, retry boundary and writer builders; complete write graph open | [V] logical flash read [0,40000), writer [4000,40000); physical map open | [R] prior 5x result, not independently reconfirmed | **Not done** |
| MIU G4 / P3 geometry only | Out of requested scope | Out of requested scope | **Unrecovered**; identified authorized memory-service tool/definition/capture needed | Out of scope | **Not done** |
| 11MP / P3 geometry only | Out of requested scope | Out of requested scope | **Unrecovered**; identified authorized memory-service tool/definition/capture needed | Out of scope | **Not done** |
| MIU1 / P3 | [V] MIU Reader and Writer arithmetic differ; applicability not independently mapped | [V] candidate utility range/download/data/exit builders and local host loop; verified complete programming sequence/capture **missing** | [V] utility requests [20000,50000), but schedules source [1fff8,50000); physical map/applicability open | [V] local +5d WORD provenance traced, not independently checksum-confirmed | **Not done** |
| MBC1 / P3 | [C/V] located reader calls division key, not dormant mixing routine | Reader 09/0a builders traced; requested programming sequence/capture **missing**; no MBC1 writer in listed tools | Not established by reader-security finding | Not established here | **Not done** |

P7/P8/16M remain explicitly out of scope. Existing IAW5AM work is the supplied
confirmation standard, not re-derived or given new confidence by these tests.

## 7SM evidence and remaining obligations

Artifact set: Writer 0.08, Reader 0.03, EEPROMTool 0.01; SHA256/section maps in
expanded-provenance.json. Pure functions: `key_from_seed(seed, variant)` in
seed_key.py, four big-endian bytes in/out, unsigned32 wrap, variant 1 seven
rounds and variant 2 thirteen rounds; all constants/rotations and exact VAs in
[REPORT.md](REPORT.md#7sm). Writer entries **402caf / 403190**, reader variant
1 **403b56**. Agreement is not independent ECU confirmation.

Host evidence index:

- [FOLLOWUP.md](FOLLOWUP.md#7sm--addressing-and-transfer-sequence): requested
  flash/EEPROM windows, negotiated sizing and memory builders.
- FOLLOWUP.md, “7SM transform and MBC1 caller correction”:
  transform **403d93**, caller **405a1e**; `transfer_transform.py` and 270-buffer
  synthetic checks. Transfer data is not assumed to be raw stock-image data.
- [7SM-orchestration.md](7SM-orchestration.md): fixed eight-byte prelude via
  **404820**, erase optional tail via **404dc4**; ASCII scope only.
- [7SM-ui-origin.md](7SM-ui-origin.md): window/control map, main command
  dispatcher, case 5 creates the worker thread (entry **405acc**) reaching
  program scheduler **406aa6** at **406771**; erase tail is runtime UI state
  (component `0xb`, `Only 6 characters`), not image data.
- [7SM-status-loops.md](7SM-status-loops.md): completion loops **4023e1 /
  402aba**, wrong-selector failure, -2/21 resend, signed elapsed >60000.
- [7SM-receive-parser.md](7SM-receive-parser.md): **403770**, incremental
  output, negative latch overrides checksum/timeout, inactivity deadline.
- [7SM-status-integration.md](7SM-status-integration.md): synthetic
  caller/parser stale-byte behavior; no claim of real-world occurrence.
- [7SM-block-ack.md](7SM-block-ack.md): **4029e1**; negative 7f/36/78 fails;
  repeat receive requires positive count and output byte+1 78.
- [7SM-transfer-exit.md](7SM-transfer-exit.md): **406a27** emits 37; zero-data
  positive acknowledgement only; local post-chunk failure gate **406cb3**.

Static work still required: complete identification/session/erase/program/
cleanup graph; exact firmware-to-selector predicates; optional erase-field
origin and non-ASCII runtime behavior; physical sector organization. Independent
work still required: accepted seed/key/positive-response evidence for **each**
selector with ECU identity, accepted memory exchange evidence and an authorized
unmodified stock read to test the requested two-range split/minus-one rule.
No helper test closes those obligations.

## 15M / 15RC / 15P evidence and remaining obligations

Artifacts: Writer 0.27, Reader 0.68, EEPROMTool 0.04; hashes/maps in expanded
provenance. [REPORT.md](REPORT.md#15m--15rc--15p-15x-writer) documents checksum
**4037d4..403999**: discovered start is aligned twice (ff80 then ff00); decoded
buffer BE16 sum includes target bffc and correction bffe, through word fffe;
new correction = old correction + target - sum modulo 65536. Decode/start
scope and limitations are in REPORT.md/FOLLOWUP.md, not an arbitrary-file rule.

[15x-memory.md](15x-memory.md) documents singleton 71 helper **402787**, read
probes/main loop, EEPROM read/write-builder extent mismatch, and the
write-path orchestration (`0x402610` → `0x40c116` work item with first
argument `0x1be`; gate `0x401c31`; success/failure dialog literals) including
the unresolved 446-vs-447 wording. [15x-file-preparation.md](15x-file-preparation.md)
now also decodes the three admission failure dialogs (`Wrong file size.`,
`Was not able to read complete file.`, `...cold jump vector.`), the single
`Checksum corrected` log site (**0x40391a**, skipped on the equal-sum path),
and the `Checksum: ` logging epilogue. There is no
pure seed/key function to claim for this family. Absence of a located
conventional SecurityAccess path is not proof no unlock exists.

Static work remains: full handshake/probe/error/programming graph, per-variant
applicability, and explanation of EEPROM excluded tail. Independent evidence:
identity-tagged raw session, physical map/definition, and an unmodified stock
image with representation and expected checksum behavior for each applicable
variant. A single tool-family label does not complete three ECU variants.

## MIU G3 evidence and remaining obligations

Artifacts: Reader 0.05, Writer 0.06, EEPROMTool 0.02; hashes/maps and exact VA
index in [MIUG3.md](MIUG3.md). Pure writer `miug3_key_from_seed`: BE16 halves,
signed16/wrapped intermediates, IDIV truncation toward zero, constants
1759/1215 and helper constants fully specified in FOLLOWUP.md/seed_key.py.
Located writer key **403218**, wrapper **403471**. Called reader **4028a0**
and EEPROM **402961** use `mbc1_reader_key_from_seed`: unsigned16 division b1,
remainder c8, suffix 37 54. Writer 01/02 and reader/EEPROM 09/0a paths must not
be conflated. Reader/EEPROM mixing-routine presence is not called-path proof.

Static work remains: preparation semantics, physical geometry
and caller-side confirmation evidence; the writer outer session/erase/status graph is now statically traced in [MIUG3-orchestration.md](MIUG3-orchestration.md) (artifact-level, no transport executed); all failure paths within it are mapped, but helper polarity is call-site-branch-scoped only. The reader's unconditional success on tested setup/
read failures is documented, not normalized away. Independent accepted pairs
are needed separately for writer and reader/EEPROM levels, plus accepted
memory exchange and checksum stock-read evidence. Prior checksum [R] is not
rederived merely to fill an evidence cell.

## 59M evidence and remaining obligations

Artifacts: 5x Reader 0.28, Writer 0.24; model-string/type-1 mapping, hashes,
exact VAs and memory windows in [59M.md](59M.md). Reader key **4030b8**, writer
**404b2f**, implemented as `five_x_key_from_seed`: unsigned16 composed words,
divisor a1, remainder c8, low-byte quotient and suffix 69 27. Reader caller
**402ef0** precedes family dispatch. Do not transplant neighboring type-2/5AM
setup into type-1/59M. Four read-loop scenarios exercise failure limits, not
an ECU simulator or a validated programming flow.

Static work remains: full model-selected writer session/status/error graph and
physical map. Independent evidence must tie a 59M identity/security level to
an accepted pair and memory-access capture. Utility arithmetic agreement with
5AM does not transfer 5AM's independent confirmation status to 59M.

## MIU1 / MBC1 evidence and remaining obligations

Artifacts: MIU Reader/Writer 0.01 and MBC1 Reader 0.01; hashes/maps in expanded
provenance. FOLLOWUP.md's “shared security arithmetic” and subsequent MBC1
caller correction provide exact VAs and constants:

- MIU Reader **4027d9**, caller **403865**: `five_x_key_from_seed`.
- MIU Writer **4061ce**, caller **4035d8**: `miug3_key_from_seed`.
- MBC1 located reader key **404560**, caller **4027c9**:
  `mbc1_reader_key_from_seed` (divisor b1/remainder c8/suffix 37 54).
- MBC1 **4021f0** mixing arithmetic is a presence finding, not located security
  path applicability. MBC1 seed/key builders **4048ba / 401af8** stop before
  transmit in isolated tests; security subfunctions 09/0a, caller Sleep(100).

These are arithmetic/reader-path findings, **not the requested verified MIU1/
MBC1 programming sequence or capture**. Static MIU writer whole-session tracing is
unfinished. [MIU1-writer-memory.md](MIU1-writer-memory.md) now adds seven
builder checks and six local host-loop cases. Candidate utility requests
download length 30000 but schedules 30008 source bytes, fixes chunk size to
128 despite the returned value, and performs transfer exit even after a block
failure. [MIU1-file-preparation.md](MIU1-file-preparation.md) now identifies a fixed
eight-byte prefix written before encoding, explains the local +5d WORD
provenance/mutation order, and matches the existing 7SM encoding transcription
against original MIU code (14 new cases). The encoded prefix equals the eight
7SM prelude bytes. Full input representation/validation, ECU-side purpose of
the prefix, accepted length discrepancy and matched MIU1 firmware applicability
remain open. MBC1 programming requires an authorized applicable writer or
independent firmware implementation/capture; a reader cannot establish a
writer's sequence. No physical geometry or checksum confirmation is inferred
from these keys or tool names.

[MIU1-orchestration.md](MIU1-orchestration.md) adds ten original-caller gate
cases from 404ea0 to 4050d5. It establishes the post-timing security/field/
range/transfer/final-range ordering and common cleanup under synthetic helper
results. It also exposes a mode-dependent pre-existing local and success-local
retention on cleanup failure. Initial state, live reachability and final return
are not thereby established; complete session/capture requirements remain open.

[MIU1-mode-state.md](MIU1-mode-state.md) adds six bounded initialization/guard
cases and extends the ten orchestration cases through UI selection at 40515e.
Locals are zero-initialized then reused; an earlier equal-IAWMIU/mode-not-one
filter clears the reused result. The isolated preloaded mode-two case is not
a demonstrated live bug. Cleanup failure can still select the success UI under
the disclosed synthetic gate outcomes. Complete reachability remains open.

[MIU1-file-and-tail.md](MIU1-file-and-tail.md) adds six whole-local-file-routine
cases with synthetic file APIs and extends the ten post-timing caller tests to
actual return. Short read returns failure without clearing mode 1. The final
caller tail overwrites transient success/error UI with Info and returns EAX=0
regardless of its success local in all ten modeled paths. This is not the
entire outer connection/session path, and artifacts are not claimed exhausted.

## MIU G4 / 11MP evidence and remaining obligations

Geometry only was requested. No exact memory-service call/range or physical
map has been recovered here; there is no family-specific analyzed PE to assign
a fictional SHA256/section map. The available diagnostic-tool inventory is
not memory capability evidence. A separately authorized tool/firmware defining
memory service paths, a quoted applicable XDF **geometry definition** (not
calibration table extents), or an accepted read capture with identity is needed.
Generic diagnostic-code inspection remains a possible static lead, not a
completed negative result or guarantee of finding geometry.

## Reproduction and confirmation boundary

Use the pinned requirements and run:

```
python run_verification.py /path/to/GuzziOnBoard
```

The runner executes all **45 existing verifiers** plus PE-inventory and
vendor-source audits, requiring byte-exact saved JSON agreement. It refuses an
unregistered verify_*.py file, subprocess error, timeout or changed result.
`verification-summary.json` records output SHA256s and exact-match status.
No test success is reclassified as independent ECU acceptance.

[CONFIRMATION-REQUIREMENTS.md](CONFIRMATION-REQUIREMENTS.md) gives the evidence
requirements for closing the external blockers. Further local analysis may
narrow static gaps, but cannot manufacture the missing independent source.


### Definition-only region follow-up

[MIU-XDF-regions.md](MIU-XDF-regions.md) quotes the three inspected XDF headers: MIU1 defines a 0x50000-byte binary-file region; the two MBC1 definitions each specify 0x80000. These are editor-file extents, not independently confirmed physical ECU geometry or accepted programming evidence. Hashes are in [miu-xdf-regions.json](miu-xdf-regions.json).


### MIU pre-security helper continuation

[MIU1-setup.md](MIU1-setup.md) adds 24 original-code synthetic cases for the earlier session gate and timing helper. Both ignore send result and accept only parser result exactly one; the caller ignores timing result. The report also identifies a branch bypassing the earlier identity guard, without claiming full-path or ECU acceptance.


### MIU identification gate continuation

[MIU1-identity.md](MIU1-identity.md) adds twelve bounded original-helper cases: only parser length 62 copies a 61-byte record and returns one. Other modeled lengths preserve the destination and take the caller branch bypassing the identity guard. This is not a complete converted-identity test, accepted ECU response or independent family confirmation.


### Artifact completion scope and cross-family scheduler continuation

Independent confirmation is now explicitly deferred by user scope, not supplied
by tests. [ARTIFACT-COMPLETION.md](ARTIFACT-COMPLETION.md) tracks unfinished
analysis separately from unavailable source detail. [PROGRAM-SCHEDULERS.md](PROGRAM-SCHEDULERS.md)
adds 26 original-code local scheduler cases across 7SM, 59M and MIU G3;
[7SM-selector.md](7SM-selector.md) adds 17 query/dispatch cases and identifies
the selector's query-success/fallback origin, not firmware applicability.
Full outer-session graphs remain open; these are not flashers or accepted ECU
transactions. The 59M negotiated-one case is an explicitly bounded no-progress
test, not a completed return or a real ECU observation.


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
