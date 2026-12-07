# Marelli offline reverse-engineering evidence bundle

**Start with [COVERAGE.md](COVERAGE.md): current all-family findings, corrections,
static gaps and independent-confirmation blockers. No family is declared done.**

This is read-only research on owner-authorized artifacts, not a flasher or a
production capability patch. Synthetic emulation executes isolated functions,
not PE startup, Windows APIs or actual ECU transport. Some write-side **buffer
builders** are inspected/tested with transport stopped or stubbed; no erase,
write or program operation is sent to hardware. No captured seed/key pairs,
accepted sessions or stock reads were fabricated.

## Current reports

| Scope | Evidence report |
|---|---|
| All families / final coverage index | [COVERAGE.md](COVERAGE.md) |
| Missing independent evidence | [CONFIRMATION-REQUIREMENTS.md](CONFIRMATION-REQUIREMENTS.md) |
| Initial 7SM keys / 15x checksum | [REPORT.md](REPORT.md), historical; use current coverage/corrections |
| Additional memory builders / shared security / transfer transform | [FOLLOWUP.md](FOLLOWUP.md), chronological |
| 15x flash/EEPROM read paths and extent mismatch | [15x-memory.md](15x-memory.md) |
| 15x EEPROM enqueue contract and the 446/447 reconciliation | [15x-memory.md](15x-memory.md), `verify_15x_eeprom_message_contract.py` |
| 7SM EEPROMTool key derivation (`idiv`, not rotations) | [7SM-key-paths.md](7SM-key-paths.md), `verify_7sm_eeprom_key_math.py` |
| MIU G4 / 11MP stored-data readers (index, not address) | [MIUG4-11MP-storeddata.md](MIUG4-11MP-storeddata.md), `verify_miug4_storeddata_path.py` |
| Cross-tool request surface (what can carry an address) | [request-surface.md](request-surface.md), `verify_tool_request_surface.py` |
| MIUG3 address-in-frame mechanism (shift-split) | [request-surface.md](request-surface.md), `verify_miug3_address_frame.py` |
| Stored-data I/O API labels (import-table pinned) | `verify_storeddata_io_labels.py` |
| Stored-data write-call contract `(key, buffer, length)` | `verify_storeddata_call_contract.py` |
| `0xc80002` is UI text, not a request (with the Win32 constant nearby) | `verify_ui_progress_constant.py` |
| No-address census across the family tools (12 PEs) | `verify_family_request_surface.py` |
| Byte-store census over the send paths of the remaining four (no wide store, **not** no address) | `verify_send_path_store_census.py` |
| Guard: documented frames re-checked, and no over-broad address claim left standing | `verify_documented_frames.py` |
| The five no-global-frame tools still send via `WriteFile` | `verify_no_frame_tools_transport.py` |
| How each of those tools builds its request frames | `verify_no_frame_tools_requests.py` |
| MIU G3 called-key correction and memory windows | [MIUG3.md](MIUG3.md) |
| MIU G3 outer session / erase / status graph | [MIUG3-orchestration.md](MIUG3-orchestration.md) |
| MIU file-validation routine and post-timing final return | [MIU1-file-and-tail.md](MIU1-file-and-tail.md) |
| MIU initialized/reused locals, earlier mode filter, UI classification | [MIU1-mode-state.md](MIU1-mode-state.md) |
| MIU candidate post-timing caller gates / cleanup | [MIU1-orchestration.md](MIU1-orchestration.md) |
| MIU candidate file preparation / prefix and shared encoding | [MIU1-file-preparation.md](MIU1-file-preparation.md) |
| MIU1 candidate utility memory builders / source-offset discrepancy | [MIU1-writer-memory.md](MIU1-writer-memory.md) |
| 59M explicit type-1 memory paths | [59M.md](59M.md) |
| 7SM prelude / ASCII-scoped optional erase tail | [7SM-orchestration.md](7SM-orchestration.md) |
| 7SM UI→scheduler chain and optional erase-tail origin | [7SM-ui-origin.md](7SM-ui-origin.md) |
| 7SM status completion / timeout | [7SM-status-loops.md](7SM-status-loops.md) |
| 7SM parser checksum/negative-latch caveats | [7SM-receive-parser.md](7SM-receive-parser.md) |
| 7SM original status + parser composition | [7SM-status-integration.md](7SM-status-integration.md) |
| 7SM block-ack pending-branch correction | [7SM-block-ack.md](7SM-block-ack.md) |
| 7SM transfer-exit helper / local caller failure gate | [7SM-transfer-exit.md](7SM-transfer-exit.md) |

Important corrections: MIU G3 reader/EEPROM called keys differ from the writer's
mixing routine; MBC1 reader calls 404560, not the dormant mixing entry 4021f0;
MIU Reader/Writer arithmetic differs. A 7SM -2 parser return does not certify a
checksum-valid complete negative response; the data-block helper does not wait
again for a negative 7f/36/78 response. See linked reports for exact scope/VAs.

## Reproduce all saved evidence

From this directory, create/use an isolated Python environment:

```sh
python -m venv /path/to/venv
/path/to/venv/bin/pip install -r requirements.txt
/path/to/venv/bin/python run_verification.py /path/to/GuzziOnBoard
```

The suite uses the running Python interpreter and checks stdout **byte-for-byte**
against saved JSON. It fails on an unregistered verify_*.py file, nonzero exit,
timeout or changed evidence; it does not overwrite evidence. All individual
verifiers remain directly runnable with the mirror checkout as their argument.

The suite covers **74 verifiers plus two inventory/audit checks**:

- Arithmetic: verify_seed_key, verify_miug3_key, verify_five_x_key,
  verify_shared_security (pure transcriptions in seed_key.py).
- Checksum/transform: verify_15x_checksum, verify_transfer_transform
  (pure transfer transcription in transfer_transform.py).
- Builders/caller loops: verify_memory_builders,
  verify_mbc1_security_builders, verify_59m_read_loop,
  verify_miug3_memory_builders, verify_miug3_read_loop,
  verify_15x_read_builders, verify_miu_writer_memory,
  verify_miu_file_preparation, verify_miu_orchestration, verify_miu_mode_guard,
  verify_miu_file_gate.
- 7SM completion: verify_7sm_prelude_erase, verify_7sm_status_loops,
  verify_7sm_receive_parser, verify_7sm_status_integration,
  verify_7sm_block_ack, verify_7sm_transfer_exit,
  verify_7sm_session_graph.
- Provenance: inventory.py and audit_source_evidence.py.

`verification-summary.json` records latest exact-match checks/output SHA256s.
Passing is transcription/control-flow evidence under each disclosed stub/model,
**not independent ECU acceptance**. Do not aggregate overlapping cases into a
claim of independent sample size or family completion.

## Provenance and evidence boundary

- `provenance.json`: initial six-PE inventory.
- `expanded-provenance.json`: 14 PE archive/member hashes, owner-mirror commit,
  manifest matches and complete section maps, including untraced leads.
- `source-evidence-audit.json`: hashes/CRC-readable members for all 118
  manifest-listed vendor files; bounded extension-based evidence search.
- `*-excerpts.txt`: exact disassembly for report claims; no executable copies.
- `*-results.json`: deterministic synthetic evidence, not captures.

The source audit finds no listed firmware/capture-extension candidates. This
is not a content-level proof of absence or proof all static analysis is done.
Independent accepted captures/firmware evidence and stock reads remain missing;
see the confirmation checklist. No XDF geometry definition is used in current
findings. P7/P8/16M remain out of scope; existing IAW5AM work is not rederived.

Suite-runner failure handling has five standard-library unit tests (exact
agreement, unregistered verifier, changed output, failed subprocess, timeout):
`python -m unittest discover -s . -p 'test_verification_runner.py' -v`.
These test the runner, not ECU behavior, and are separate from the 74 verifiers.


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

### MIU G3 outer-session continuation

[MIUG3-orchestration.md](MIUG3-orchestration.md) traces the frameless outer
orchestrator (**0x4043d0..0x40526b**, registered as an enqueued callback at
**0x401875**) end to end: 10400-baud open, five-attempt fast-init retry,
`10 81`, `21 80` identify gate, the bootloader gate (wide-string compare via
`0x407060`; a mixed 309/310 generation is refused with no confirmation;
matching generations fall through), 38400 re-baud, `83 03 32 01 dc 01 00` timing
parameters, the documented SecurityAccess exchange, `3b 99`/`3b 98` date and
tester-code writes, `31 02` erase, scheduler **0x403028** upload, `31 01`
checksum and `20`/`82` teardown. Exact frames, VAs and the object field map
are in the report; instructions are retained in
`IAWMIUG3Writer_V0.06-orchestration-excerpts.txt`. Static-only; ECU-side
semantics and independent captures remain open.
