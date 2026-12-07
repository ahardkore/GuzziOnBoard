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

**Update — the GuzziCanDiag lead has been followed** (`verify_miug4_storeddata_path.py`,
[MIUG4-11MP-storeddata.md](MIUG4-11MP-storeddata.md)). Both families have a
stored-data reader in `GuzziCanDiag_V0.02.exe`, and neither one asks the ECU
for an address: G4 issues `31 01 02 24` then `31 03 02 24 <index>`, and 11MP
issues `22 10 37` then `33 24 <index>`, appending an index-ordered record
stream to `_MIUG4_StoredData.bin` / `_11MP_StoredData.bin`.
A memory window therefore cannot be recovered from these binaries — there is
none to recover — and the geometry obligation now rests entirely on an
applicable memory-service definition or a read capture.

## Consolidated coverage table

“Logical” means a utility's requested window, not a physical chip/sector map.
All independent acceptance/checksum confirmation cells remain open.

**How to read the memory column** ([request-surface.md](request-surface.md)):
the windows above come from the family tools, which place a 4-byte address in a
frame by **shift-splitting an argument one byte at a time** (`0x402310` in
IAWMIUG3Reader: `sar ebx,0x10`→`+0xe`, `sar ebx,8`→`+0xf`, `and ebx,0xff`→
`+0x10`, selector `+0xd`, count `+0x11`), so no wide store is involved. That
mechanism is asserted by `verify_miug3_address_frame.py` and executed by
`verify_miug3_read_loop.py`, which emulates the `0xc00000..0xc80000` sweep in
`0xf0` chunks. The three big diagnostic tools
(GuzziCanDiag, GuzziDiag, IAWDiag) have **no** such mechanism: across all
1,311 blocks that build a frame and submit it, not one stores more than a
single byte into the frame. So a window found by grepping a constant in one of
those three is not evidence of a memory read — `0xc00000` in GuzziDiag at
`0x448e5e` is an x87 control-word mask, and `0x20000`/`0x40000`/`0xc00000`
appear in every tool including the EEPROM tools that never read memory.


| Family / priority | Seed→key | Session / blocks | Memory evidence | Checksum | Definition of done |
|---|---|---|---|---|---|
| 7SM / P1 | [V] two 32-bit rotate/XOR variants; first reader-corroborated; EEPROMTool's own `idiv`-based derivation at `0x403d8f` transcribed (not seed→key, not the writer's variants); selector origin now traced (1 = normal startup, 2 = identity fallback), model mapping open | [V] timing/security suffix; prelude, block ack, status loops, parser and transfer-exit gate; UI→worker→scheduler chain and erase-tail UI origin traced; **complete session/write-phase graph assembled (7SM-session-graph.md)** | [V] flash read [0,b0000), download [6000,b0000), logical EEPROM 1000 bytes; physical sectors open | [R] requested split/minus-one stock-read confirmation missing; [V] host preparation/transform observations | **Not done** |
| 15M/15RC/15P / P1 | Conventional seed/key unobserved; do not invent a 27 exchange; [V] length-prefixed `71/72/30` builders located | [V] 80/55 handshake, setup, 71/72 builders and boundary logic; per-variant/full error graph open | [V] probe-dependent logical read lower bound 1000/4000 through ffff; EEPROM read 512 bytes vs 447 write-builder payload bytes; write-path orchestration and dialog literals traced; 446/447 reconciled as one last-minus-first expression (`0xfbe-0xe00=0x1be`), vendor intent open; admission/correction dialog literals decoded; physical/per-variant maps open | [V] decoded-buffer dynamic sum/correction; independent validation open | **Not done** |
| MIU G3 / P2 | [C/V] writer mixing differs from called reader/EEPROM division key | [V] security-level calls, memory builders/read-loop behavior; outer session/erase/status graph now statically traced ([MIUG3-orchestration.md](MIUG3-orchestration.md)) | [V] read [c00000,c80000), writer [c20000,c80000), logical EEPROM 1000 bytes; physical sectors open | [R] prior result retained; stock validation open | **Not done** |
| 59M / P2 | [V] model-selected utility path uses five_x arithmetic; independent pair open | [V] session fragment, type-1 read loop, retry boundary and writer builders; complete write graph open | [V] logical flash read [0,40000), writer [4000,40000); physical map open | [R] prior 5x result, not independently reconfirmed | **Not done** |
| MIU G4 / P3 geometry only | Out of requested scope | Out of requested scope | **No address window exists in the artifact**; [V] GuzziCanDiag 0x4825aa enumerates records via `31 01 02 24` then `31 03 02 24 <index>` into `_MIUG4_StoredData.bin`, and a whole-binary census of all 245 frame builders finds no address-carrying request ([MIUG4-11MP-storeddata.md](MIUG4-11MP-storeddata.md)); physical geometry still needs an ECU/capture | Out of scope | **Not done** |
| 11MP / P3 geometry only | Out of requested scope | Out of requested scope | **No address window exists in the artifact**; [V] GuzziCanDiag splits it: 0x46cf9c does the `22 10 37` count, and the record loop `33 24 <index>` into `_11MP_StoredData.bin` is 0x46d09a, reached as a callback and not by any `call` ([MIUG4-11MP-storeddata.md](MIUG4-11MP-storeddata.md)); physical geometry still needs an ECU/capture | Out of scope | **Not done** |
| MIU1 / P3 | [V] MIU Reader and Writer arithmetic differ; applicability not independently mapped | [V] candidate utility range/download/data/exit builders and local host loop; verified complete programming sequence/capture **missing** | [V] utility requests [20000,50000), but schedules source [1fff8,50000); physical map/applicability open | [V] local +5d WORD provenance traced, not independently checksum-confirmed | **Not done** |
| MBC1 / P3 | [C/V] located reader calls division key, not dormant mixing routine | Reader 09/0a builders traced; requested programming sequence/capture **missing**; no MBC1 writer in listed tools | Not established by reader-security finding | Not established here | **Not done** |

P7/P8/16M remain explicitly out of scope. Existing IAW5AM work is the supplied
confirmation standard, not re-derived or given new confidence by these tests.

## 7SM evidence and remaining obligations

Artifact set: Writer 0.08, Reader 0.03, EEPROMTool 0.01; SHA256/section maps in
expanded-provenance.json. Pure functions: `key_from_seed(seed, variant)` in
seed_key.py, four big-endian bytes in/out, unsigned32 wrap, variant 1 seven
rounds and variant 2 thirteen rounds; all constants/rotations and exact VAs in
[REPORT.md](REPORT.md#7sm). Writer entries **402caf / 403190**; the reader's
**403b56** is a *separate* 16-bit routine (no rotations anywhere in that binary),
not a second copy of variant 1 — see [7SM-key-paths.md](7SM-key-paths.md).
Agreement is not independent ECU confirmation, and there is no second-tool
corroboration of either 32-bit variant.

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
- [7SM-key-paths.md](7SM-key-paths.md): Writer 0.08 is the only one of the
  three tools with `rol`/`ror` code (6 uses) and the only one where both
  `0x402caf` and `0x403190` are call targets; Reader 0.03 has zero rotations and
  reaches only `0x403b56` (called at `0x403916` with `&key`/`&seed` locals, a
  private 4-word state at `0x421c20..0x421c26`); EEPROMTool 0.01 has neither.
  The reader therefore does **not** corroborate variant 1 — it is a different
  algorithm.
- [7SM-session-order.md](7SM-session-order.md): the ordered UI log stream
  (`0x4053e4` call sites from `0x405c84` to `0x406d4a`), identity field widths
  (11/11/10/6/9/6) and the `0x404853` display dispatch, plus the selector
  **1 = normal startup / 2 = identity fallback** reading with the full request
  order (`27 01`→`27 02`→`81`→`21 b0`→`1A 80`→`10 85`→`83`→`20 01`→`82 01`→
  `34`→`36`→`37`).
- [7SM-session-graph.md](7SM-session-graph.md): the integrated graph — thread
  session function `0x405aca..0x406a24`, single scheduler call `0x406771`
  gated on `object+0x73 == 1`, write-phase gates and chunk-flag abort, both
  wrappers as the polls' only call sites, and the early/late error-class
  parting; 47 pinned edges in verify_7sm_session_graph.py.

Selector semantics from the artifact are now explicit: `0x42f80c` starts at 1
(`0x406007`), stays 1 when the `21 b0` firmware-text query answers, and becomes
2 on the `1A 80` identity fallback (`0x4065bd`); the value also selects the key
arithmetic. **No model or firmware family is named by either value.**

Static work still required: exact firmware-to-selector predicate (why a given
ECU answers `21 b0` or not); optional erase-field origin and non-ASCII runtime
behavior; physical sector organization. Independent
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
[15x-checksum-bounds.md](15x-checksum-bounds.md) now decodes the missing pieces
under assertion: the `FA 00` marker gate (`0x40377a`), the `&0xff80` stored
bound followed by the `&0xff00` sum mask (`0x403808`, `0x4038b2`, fallback
`0x4000` @ `0x403848`), the writer's own `15M`/`15RC` log literals
(`0x42735a`/`0x42775e`) and that `0xbffc` is only compared while `0xbffe` is
the field rewritten when the two disagree. Fifteen synthetic images reproduce
the arithmetic in isolation.

[15x-memory.md](15x-memory.md) documents singleton 71 helper **402787**, read
probes/main loop, EEPROM read/write-builder extent mismatch, and the
write-path orchestration (`0x402610` → `0x40c116` 5-argument stdcall
event whose last argument `0x1be` lands in event field `+0x18`; gate
`0x401c31`; success/failure dialog literals) including
the 446/447 reconciliation (`0xfbe-0xe00=0x1be=446`; the loop still touches 447
bytes, and vendor intent for that off-by-one stays open).
[15x-file-preparation.md](15x-file-preparation.md)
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

The generic-diagnostic-code lead in the paragraph above has now been inspected
([MIUG4-11MP-storeddata.md](MIUG4-11MP-storeddata.md)). It produced the read
procedure and the frame bytes for both families, and it produced a firm
negative on the thing geometry needs: **no address is ever requested** -- and
that census now has its own verifier (66th, `verify_miug4_frame_census.py`),
which reproduces all of its numbers including the section-selection trap that
makes a `.text`-only sweep look like a refutation. G4
enumerates `31 03 02 24 <index>` (1-based, count from response byte +0x1f, the
fifth byte not transmitted by the 4-byte form), 11MP enumerates
`33 24 <index>` (count from the `22 10 37` response word at +0x1d/+0x1e,
records from +0x1c+2). Record length comes from the response length, so widths
need not be uniform. **The third argument of the write helper (0x40c200) does
not place the record at a byte offset**: the helper is
`(key, buffer, length) -> bytes written`, and both readers pass the pointer
returned by the open helper (0x40c100) as the key. `0x4116c7` resolves such a
key in two modes, indexing an array when it is a small integer and treating it
as a pointer otherwise, so a stream object is a legal key. Record placement is
therefore the stream's business, not an offset computed here; do not read
`index-1` as established. This cost two wrong revisions before the stack depth
at the two `[esp+0xc]` sites was resolved against one anchored model, and
`verify_storeddata_call_contract.py` now pins it. The `imul 0xc8` at
0x46d021 is a display constant divided by ten, **not** a 200-byte stride.

The strong form of the negative comes from a whole-binary census rather than
from these functions: of all 245 blocks that build a frame and submit it, every
frame byte is a single-byte store, the deepest offset touched is +0x10, the
frame base is only ever loaded into `ebp`, and it is never passed as a call
argument. A KWP read service needs a 4-byte address in the frame, and no such
store exists anywhere in this program.

That census used to cover only the three big tools, and said so. It now covers
the family tools too (`verify_family_request_surface.py`): **15 of 20 PEs** have
a positive no-address-write result. In the 12 family tools that build a request
in a global, every frame byte is again a single-byte store, at offsets
`0xc`-`0x15`, and the address that does go on the wire is laid down one byte per
store by `sar 0x10` / `sar 8` / `and 0xff` -- **three bytes, not four**, which
is the concrete difference from the big tools. Two traps made this harder than
it looks and are recorded in the verifier: `ebp` is a scratch register in these
builds, so `[ebp+0]` is a local and not frame offset zero; and `0x402a01` widens
received bytes into caller variables, which is a parse rather than a request.

The remaining **five PEs are not covered** and are not claimed: the three 15x
tools, AdapterTest and GearSpeed build no request frame in a global. They do
touch one (`IAW15xWriter` `0x42b4e4`, `IAW15xReader` `0x41fbb0`,
`IAW15xEEPROMTool` `0x4207b8`) but as scratch state written with sub-register
`pop` and 32-bit `mov`.

What those five *do* do is now pinned as far as static reading goes
(`verify_no_frame_tools_transport.py`): all five import and call `WriteFile`, so
requests leave through the same serial path; and the frames that were read are
built bytewise into a heap buffer reached through a pointer, into a stack local,
or handed straight to an inline send. Three of those constructions are recorded
concretely. Their request frames live at a **different address in every tool**,
which is why the global-frame census could not see them.

`verify_no_frame_tools_requests.py` (61st verifier) then did the per-tool pass,
and the answer differs by tool, which is the reason a single construction could
not be generalised. `IAW15xReader` has one `(handle, buffer, length)` wrapper at
`0x404271` and three request sites, and `IAW15xWriter` the same convention at
`0x4086af` with seven. Their frames are byte-built: literal prefixes such as
`03 30 00 30`, `04 72 04 00 76`, `03 00 00 00` and `03 05 00 05`, a one-byte
`0x80`, 8-byte frames with a checksum tail split by `sar 8` / `and 0xff`, and
one variable-length payload. `IAW15xEEPROMTool` is different again: four of its
frames are **static constants in `.rdata`** (`0x41d28e` = `03 34 51 88`,
`0x41d296` = `04 00 06 00 0a`, `0x41d2b1` = `04 01 03 00 08`, `0x41d2bc` =
`04 10 00 00 14`) handed to the wrapper at `0x40565a`. `AdapterTest` sends
through `0x402e0d` from a frame a formatting helper builds just before the call.

**`GearSpeed` is not an ECU tool at all** and should never have been in this
count. It imports no serial API -- no `SetupComm`, `SetCommState`,
`SetCommTimeouts`, `ClearCommError` or `EscapeCommFunction` -- loads no library
dynamically, and its `CreateFileW`/`WriteFile` calls serve a `.ini` file and a
log. It is a PureBasic gear-ratio calculator. Its apparent 8-argument "send
wrapper" `0x4069ee` is a `sprintf` that formats into `0x420094` and prints the
result; the 8-argument call shape was a coincidence.

Three frame-shaped things in the EEPROM tool are **not** requests, and each cost
a revision: three KWP-looking constants (`05 0d 02 06 00 1a`, `03 09 00 0c`,
`05 0d 03 06 00 1b`) go to `memcmp` at `0x418cb0`, not to a send; `0x41d288`
(`55 b0 80 80 80 85`) is likewise compared; and `0x41d2c1` (`42 4d 3e 1c`) is
pushed into an `snprintf`-style log wrapper at `0x41528d`. Reading the caller of
each buffer rather than its shape is what separates them.

`verify_send_path_store_census.py` (62nd verifier) then runs the byte-store test
over those send paths. **23 request sites across the four serial tools, and at
no site is a value wider than one byte written into the buffer transmitted.**
Literal frames are laid out `mov byte [ebp+n],imm`; four of the EEPROM tool's
frames are `.rdata` constants assembled at compile time, so no store happens at
request time at all; and its two dynamic sites write through a helper at
`0x418d30` that is `mov [eax],cl; ret 8`. `AdapterTest` is the exception worth
naming: its buffer is built by **string formatting** (`strcpy`/`strcat`), not
integer stores -- and `0x4093ce`, which an earlier revision of this text called a
frame builder, is a `jmp` thunk to the `strcat` import.

**That result does not mean what an earlier revision of this paragraph said it
meant.** The mistake was to treat "no wide store" as "no address" and then say
the address-split test had not been run here. It had -- the split is everywhere,
and in one of these tools it is carrying an address:

```
read  slice 0x402b5c..0x402c5b :  06 30 <address_be16> 10 <sum_be16>
write slice 0x40216c..0x40232a :  [count+6] 36 01 <address_be16> <data> <sum_be16>
```

First read request is `06 30 0e 00 10 00 54`, last is `06 30 0f f0 10 01 45`; the
sums check out (`0x54`, `0x145`). `IAW15xEEPROMTool` therefore **does** put a
16-bit address on the wire, one byte per store, which is precisely why the store
width is one. `15x-memory.md` had already said so -- this verifier should have
read it before asserting the opposite.

So the honest numbers, kept separate:

* **No-wide-store: 19 of 20 PEs** (12 family + 3 big + 4 here); `GearSpeed` is
  negative for the different reason that it imports no serial API (it does
  import `WriteFile`, which serves a `.ini` file and the log).
* **No-address: wrong, and now settled the other way.** The Reader and the Writer
  both send `07 71 <start_be16> <end_be16> <sum_be16>` -- an eight-byte range
  request carrying a 16-bit address start and end. Builders `0x4027d2` and
  `0x403b49`, sends `0x402876` and `0x403c38`. So **two more address-bearing
  frames**, and both sit at sites this census had already counted and
  mislabelled: quote: `0x402876` as "8-byte frame, checksum tail", `0x403c38` as
  "byte checksum into `[ebp+6]`/`[ebp+7]`".

`AdapterTest` is not an open question at all. It has one send path --
`0x402e89` -> `0x402e0d` -> `WriteFile` -- and what it transmits is the literal
string **`"This is a test!"`**, after which it waits for an
`ff ff ff ff ff ff ff ff` echo. It is a driver and wiring check, which
`docs/CAPABILITY_PARITY.md` already called it ("USB-KKL adapter wiring/driver
check, guided clamp hookup"). So the question of an address never arises for it
for a more basic reason than the others: it carries no request. That also explains why its buffer
looked "string-formatted" in the store census -- it *is* a string, converted to
wide characters by `MultiByteToWideChar` before the write, and a census that
measures integer store width has nothing to measure.

So of the four serial tools, three send address-bearing frames and the fourth
sends a fixed test string. None of them is a request-signalling tool without an
address, which is what the earlier coverage arithmetic had assumed.

The worked example checks: `403b49(0xfa00, 0xffff)` gives `07 71 fa 00 ff ff 03
70`, eight bytes, sum `0x370` over the first six. `15x-session-helpers.md` and
`15x-helper-io.md` had both recorded this frame and this call, so the third
source to have said so before a census contradicted it.

Withdrawing the inference is worth more than the coverage point it would have
bought: a no-wide-store census is a statement about **store width**, and these
tools are the worked counter-example to reading it as anything stronger.

What the earlier text got right, and what still stands: nothing here is "no
request frame". The frames exist, they are just not in a global.

### The guard against repeating this

`verify_documented_frames.py` (63rd verifier) exists because the same mistake was
made twice, and both times the right answer was already written down somewhere
else in the tree. It does two things.

First, it collects the address-bearing frames the narrative documents record and
checks each one's arithmetic from its own bytes: the 15x read and write frames
(`06 30 <address_be16> 10 <sum_be16>`, `[count+6] 36 01 <address_be16> <data>
<sum_be16>`), and the 24-bit `36 21` / `36 35` / `36 23` frames from three other
family documents. So the recorded frames cannot silently drift either.

Second, it sweeps every verifier and narrative document for the phrasings that
went wrong -- quote: "no frame can carry an address", "cannot carry an address",
"can carry a 4-byte address", "nothing ever writes 4 bytes into a frame" -- and
fails
if one appears without being marked as a correction. A correction may quote the
offending phrase provided it marks the line `quote:`, so the record can show what
was wrong instead of quietly deleting it.

Clearing that sweep meant fixing five real instances, three of which were never
looked at before: the family verifier's docstring said "byte stores cannot carry
an address" and "the shift-split is how an address gets on the wire" in one
breath; its own `conclusion` string did the same; `MIUG4-11MP-storeddata.md`
listed quote: "no request from this program carries an address" under **Established**;
and a paragraph in the byte-store census generalised store width into address
carriage. The remaining two hits are `not_claimed` disclaimers, which are the
correct form and are exempted.

The lesson written into the verifier: a claim about *store width* and a claim
about *what is on the wire* are different claims, and only the first is settled
by counting bytes.

### The same test, applied to the original claim

`verify_shift_split_address.py` (64th verifier) exists because the guard above
only catches *words*, and the largest question in this programme was never
phrased in the offending words. `request-surface.md` said the three big tools do
not shift an address into a frame -- the mechanism the family tools use. Running
that as a test rather than taking it from prose produced a different answer:
**GuzziDiag has 2 such sites and IAWDiag 3**, five in total, all writing one
computed byte at `+0xf` of a 4-byte `30 15 <sel> <byte>` frame. Only
`GuzziCanDiag` has none.

What survives is narrower and is the claim the MIU G4/11MP reasoning actually
needs, and it is a count rather than a characterisation: **the big-tool splits
contribute 8 bits each**, one byte masked with `and ebx,0xff` into `+0xf` of a
4-byte frame, against **24 bits** for `IAWMIUG3Reader`'s `0x402310` (three stores
at `+0xe`/`+0xf`/`+0x10` from one argument). Eight bits cannot express an
address; twenty-four can. Asserted per site, including the frame length and the
store offset, so the claim cannot drift back into prose.

The test has a positive control (it must find the documented `0x402310` split,
at offsets `+0xe`/`+0xf`/`+0x10`) and a negative control (it must not count the
`imul`/`idiv` near-miss at `GuzziCanDiag` `0x42e8f6`), so it cannot pass by
being unable to see anything.

Why the housekeeping matters here: counting `sar` would never have settled this.
The three tools contain 271/245/261 of them, almost all fixed-point scaling, and
the five real sites only appear once the test also demands a `lea ebp,[imm]`
frame base in the same straight run of code. A test that counts instead of
following is the same failure as a census that counts stores instead of reading
frames.What the earlier text got wrong was the implication that "no global frame"
meant "no request frame": the frames exist, they are just not in a global.

The denominator deserves a line of its own, because it is easy to misread and it
was mis-stated once in this very section -- and it is now the 65th verifier
(`verify_tool_population.py`) rather than a paragraph, since every fraction
below depends on it. That verifier walks the archive set and asserts the
partition, so a tool joining or leaving the population turns a true fraction
into a false one loudly instead of silently. The archive set holds 23 archives and
21 executables. The population of **20 = 12 family tools + 5 no-frame tools + 3
big tools**. The single executable deliberately outside it is
**`RPMSensorEmu_V0.17`**, a bench signal generator that opens no serial port
either -- it drives a phonic wheel, not an ECU. The two remaining archives carry
no executable: `CDM-v2.12.36.20-WHQL-Certified` is the FTDI driver set and
`ZT2CSVToLogWorksDIF` is a log converter. `GearSpeed` stays inside the 20
because it is a queued tool; what changed is that its row now records *why* it
cannot carry a request, instead of leaving it looking merely uncensused. So the
denominator is a specific set, and dropping `GearSpeed` from it would break that
arithmetic rather than correct it.

The last open observation from this program is now closed too. The
`push 0xc80002` at `0x46f9fc` was carried for several sessions as a possible
request that bypasses the frame builders. It is **UI text**: the value goes
through a string-build chain into `0x40fda0`, a number-to-text formatter, and
the object it is rendered into comes from a lookup with a constant key (`1`)
over a fixed `0x34`-byte allocation. The value occurs exactly once in the whole
image -- at that push -- with no byte-wise build and no wide store anywhere, so
it cannot be a frame byte. Its resemblance to `0xc80000 + 2` is recorded as a
resemblance only: the one other constant of that shape (`0xc00000`, pushed at
`0x40c4e8`) is argument 4 of `RegisterClassW`, i.e. `CS_BYTEALIGNCLIENT`, and has
nothing to do with the ECU. `verify_ui_progress_constant.py` pins both facts,
the second through the import table.

What remains open is unchanged in kind: physical/per-index geometry, record
field meanings and model applicability. Those need an authorized read capture
or a memory-service definition; more static reading of these binaries cannot
produce them.

## Reproduction and confirmation boundary

Use the pinned requirements and run:

```
python run_verification.py /path/to/GuzziOnBoard
```

The runner executes all **70 existing verifiers** plus PE-inventory and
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
