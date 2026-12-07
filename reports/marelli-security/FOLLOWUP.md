# Protocol gap search — additional recovered material

**Current coverage:** [COVERAGE.md](COVERAGE.md) supersedes historical coverage
tables and indexes all later corrections. This document retains chronological
evidence; do not treat an older “open” or arithmetic-presence statement as the
current applicability decision. No family is independently confirmed complete.

**Latest MIU G3 correction:** [MIUG3.md](MIUG3.md) supersedes the earlier
three-tool security-path interpretation: reader/EEPROM use different called
routines from the writer. It also documents the flash reader's unconditional
success return on tested failure paths.

This extends [REPORT.md](REPORT.md); where the earlier report says “unobserved”, the findings below supersede that status only for the specific items listed. **No family is complete, and no write capability was enabled.**

All [V] claims below were checked against the named binary this pass. This means artefact-verified, not ECU-verified. [R] refers to the preceding report; [C] corrects an overly broad interpretation. Full archive/member SHA-256 and PE section maps, with mirror commit, are in [expanded-provenance.json](expanded-provenance.json). The expanded inventory includes untraced leads as well as analysed files; inventory is not protocol coverage. Archive hashes match the owner mirror MANIFEST. Additional hashes were recorded during this pass, not before every exploratory disassembly.

**Latest correction:** see “7SM transform and MBC1 caller correction” below.
MBC1 0x4021f0 is an arithmetic match only; the located security caller uses
0x404560, a different function.

## Results at a glance

- **7SM:** recovered request-visible flash addressing, upload/download builders, negotiated transfer sizing, EEPROM read/write selectors and 4-KiB/32-byte workflow, and additional erase/program dataflow.
- **MIU G3:** recovered and transcribed a seed/key algorithm; matches isolated emulation of **writer, reader and EEPROM tool** on 1,003 synthetic inputs each.
- **15x:** recovered a different programming exchange: `80`/`55` initial handshake, `72` block builder, `71` range request, 128-byte boundary rule and per-frame checksum. This is not evidence of a conventional `27 01/02` exchange.
- All these remain **independently unconfirmed**. Shared-source binaries are corroboration, not independent accepted ECU captures.

## 7SM — addressing and transfer sequence

Artefacts: IAW7SMWriter_V0.08.exe, IAW7SMReader_V0.03.exe, IAW7SMEEPROMTool_V0.01.exe. See expanded-provenance.json for individual SHA-256 and section maps; `*-followup-excerpts.txt` files preserve the code.

### SecurityAccess seed→key

[R] Two writer branches were recovered in the preceding report, first branch also corroborated in the reader. No new captured pair or selector-to-firmware mapping this pass. Independent acceptance remains open.

### Request-visible memory geometry

[V] The flash writer calls the download builder with start **`0x006000`**, format/mode byte **`01`**, length **`0x0aa000`**, at `0x406abf–0x406ad2`. Builder `0x404551–0x40465d` emits:

```text
34 00 60 00 01 0A A0 00
   address  F  length
```

`address` and `length` are three bytes, big-endian; `F` is the separate mode/format parameter (its precise ECU-side semantics remain unknown). This requests a window ending at **`0x0affff` inclusive**. It is not merely an image allocation constant: these values flow into the request payload.

[V] Independent dataflow inside the same writer assigns object `+0x5b = 0x6000`, `+0x5f = 0xaffff` at `0x4059e9–0x4059f8`. The caller passes these fields to erase and program builders (`0x404b9a–0x404baf`, `0x404f5d–0x404f74`). This corroborates the requested window internally but is **not independent artefact confirmation**.

[V] Reader `0x402f40` requests an upload with address 0, length `0xb0000`, trailing helper flag 0 (`0x402f8b–0x402f9e`). Builder `0x402175` emits:

```text
35 00 00 00 00 0B 00 00
```

Address and length are big-endian 24-bit fields with an intervening literal zero (`0x402188–0x402201`). Reader and writer therefore do **not** request the same extent: reader asks for `[0, 0xb0000)`, writer for `[0x6000, 0xb0000)`. This is not proof that every byte in the reader window is implemented/readable, or that it is a contiguous physical chip region.

[C] “Memory geometry recovered” must mean **protocol-requested windows** here. Chip/sector layout, aliases, protected/boot regions and EEPROM's absolute physical base are still unobserved. No XDF geometry was used or inferred.

### Negotiated transfer sizes and block requests

[V] Writer download builder expects receive-helper result length 1, then returns the first returned byte as its block-size result (`0x404638–0x40464e`). Caller saves it at local `+0x14`, rejects nonpositive results (`0x406ad7–0x406ae1`) and uses it as a transfer length. **There is no justified fixed numerical flash block size in this finding**: an actual response is needed.

[V] Writer loop starts at the object's `+0x5b` address (`0x406be0–0x406be8`), clips the last chunk against `0xb0000` (`0x406bf5–0x406c13`), and calls block builder `0x4029e1` at `0x406c2a`. That builder emits **`36 || data[n]`**, payload length `n+1` (`0x4029f5–0x402a34`). It does not insert an address, a sequence counter or an additional application block checksum in this observed builder. The bytes come from `image_buffer + current_offset` (`0x402a03–0x402a0c`).

**Important:** this image buffer has been transformed before transfer. `0x405a1e` calls transform `0x403d93` over `[0x6000, 0xb0000)`, after checksum preparation. Its operations have not been fully transcribed here. **Do not equate `data[n]` with raw stock-image bytes.** The builder test uses synthetic data only.

[V] After each successful transfer, the caller advances the offset (`0x406c33–0x406c3b`); the loop includes `Sleep(50)` (`0x406c83–0x406c88`) and tests against `0xaffff` (`0x406c8d–0x406cad`). A response-pending branch checks byte `78` and re-enters receive handling (`0x402a80–0x402aa9`); this is not a complete timeout/retry policy reconstruction.

[V] Reader's upload response supplies its returned block size through `0x402175`. At `0x402fc9–0x402fd3`, it calls reader block builder `0x4041bb` with selector `35`, address/offset, requested count and flag 0. Builder emits:

```text
36 35 address_be24 count_u8
```

Stores at `0x4041ce–0x40421a`; it checks receive-helper length against requested count at `0x40426d–0x404278`. Caller copies returned data and advances by count (`0x402fdc–0x403011`), clips at `0xb0000` (`0x403033–0x40304f`) and aborts after three consecutive failures (`0x40301f–0x403031`). Full conversion of returned encoded data to a saved image remains untraced.

### Erase / program ordering and checksum field

[V] Observed writer orchestration at `0x406aa6`:

1. Request download above (`0x406ad2`), then `Sleep(50)` (`0x406ae7–0x406aec`).
2. Erase wrapper call `0x406b35` → `0x404b8c` → `0x404dc4` (`31 C4`).
3. Additional helper `0x404820` at `0x406bd3` — **not resolved here**, so the sequence is explicitly incomplete.
4. `36` chunk loop.
5. `37` builder `0x406a27` called at `0x406cc1`.
6. If transfer succeeded, `Sleep(100)` (`0x406d29–0x406d2e`) and program wrapper `0x404f4f` at `0x406d3b`.

[V] Erase builder prefixes **`31 C4 start_be24 end_be24`** (`0x404de4–0x404e5d`). It then handles an optional caller string; length starts at 8 (`0x404e60`) and subsequent code must be audited before asserting a complete erase payload. The optional string source is object `+0x6b` through `0x404b9a`.

[V] Program builder `0x407058` emits **`31 C5 start_be24 end_be24 checksum_be16`** (`0x40706a–0x4070f8`); ten-byte payload transmitted at `0x40711c`. The wrapper supplies checksum word at object `+0x63` (`0x404f6b`), followed by start/end. This word is a **byte sum over image offsets `0x6000..0xaffff`, modulo 65536**, accumulated at `0x4059a9–0x4059e7` before buffer transformation. It is separate from the two-range word checksum embedded in the calibration image. The accumulator is explicitly zeroed at `0x405847`. This checksum-preparation branch is gated by object `+0x73 == 1` (`0x40585b–0x405866`); other mode values are not covered by this finding.

[V] Program builder checks positive receive length and first returned byte `C5` (`0x407148–0x407164`); then wrapper conditionally calls `0x402aba` (selector object `+0x73 == 1`, `0x404f7d–0x404f92`). That helper sends through `0x403615` with `C5` (`0x402b24–0x402b38`) and polls service `33` (`0x402b58–0x402b79`). Erase wrapper similarly conditionally calls `0x4023e1` (`0x404bb8–0x404bcd`). Those full status/polling protocols and failure handling still need completion.

### EEPROM geometry and selectors

[V] EEPROM tool read workflow `0x401f61` starts **`35 22`** (`0x401f71–0x401f80` → `0x4042ff`). It loops logical offsets **`0x000..0xfff`**, 32 bytes per request (`0x401f8d–0x401fbf`). Builder `0x4044b1` emits:

```text
36 22 offset_be24 20
```

The data copy uses receive buffer `+0x151` (five bytes after its `+0x14c` response base) at `0x401fc8–0x401fe5`. This header skip must be preserved when analysing responses; the receive helper does not simply return a naked EEPROM block at its base.

[V] Write-side workflow `0x4033d8` starts **`34 24`** (`0x4033e4–0x4033ee` → `0x404410`). It loops offsets `0..0xfff` with 32-byte chunks (`0x403402–0x403438`, increment `0x4034b6`) and builder `0x4041b4` emits:

```text
36 24 offset_be24 20 data[32]
```

Builder stores header `0x4041c7–0x404213`, copies data `0x404216–0x40422b`, payload length `n+6` at `0x40423f–0x404247`. Caller retries the same offset on failure and exits after three consecutive failures (`0x403490–0x4034bb`). No operation was sent or executed.

This establishes **a 4096-byte logical EEPROM workflow**, separate read (`22`) and write (`24`) selectors and **128 chunks of 32 bytes**. It does **not** establish an absolute physical EEPROM base, chip type, atomicity or safe interruption behaviour. These require a second independently sourced definition or accepted read capture.

### Offline builder verification

[V] [verify_memory_builders.py](verify_memory_builders.py) executes only header/buffer construction and **stops before transmit helper entry**. Runtime prologue is stubbed; generic copy helper is explicitly replaced by source→destination byte copy for the two writer builders that need it. Checks match synthetic payloads for download, upload, EEPROM setup/read, program request and data block. [memory-builder-results.json](memory-builder-results.json) records PE hashes, entry/stop VAs and observed payloads. These are not ECU captures or a device simulator.

### Still open

Session and status-polling graph **assembled and verified** in [7SM-session-graph.md](7SM-session-graph.md) (ECU-side semantics still open); optional erase string **origin now narrowed to runtime UI state** (see [7SM-ui-origin.md](7SM-ui-origin.md)); ECU-side meaning and component semantics open; all image transformations; negotiated sizes on actual firmware; physical sector layout; independent checksum and seed/key acceptance. No family-level “done” claim.

## MIU G3 — recovered seed→key

Artefacts: IAWMIUG3Writer_V0.06.exe, IAWMIUG3Reader_V0.05.exe, IAWMIUG3EEPROMTool_V0.02.exe. Individual SHA-256 and section maps: expanded-provenance.json.

### Framing and call chain

[V] Writer seed request wrapper `0x403b3a` stamps `27` and caller-supplied subfunction (`0x403b55–0x403b62`), expects five returned bytes (`0x403bd5`) and extracts four seed bytes (`0x403be2–0x403c3f`). Caller uses `01` immediately before request at `0x405d8b`. Orchestrator calls wrapper `0x403471` at `0x405ef0`, which calls arithmetic `0x403218` at `0x40349a`. It then supplies subfunction `02` to send-key wrapper `0x402955` at `0x406052–0x40605c`. Send-key is six bytes, `27 02 key[4]` (`0x402970–0x4029cd`, length at `0x4029fa`).

[V] Source/tester-address parameter is selected in the request wrappers: `F1` for seed subfunction 1 (`0x403b65–0x403b7a`) and key subfunction 2 (`0x4029d0–0x4029e5`), otherwise `01`. The complete transport builder is not re-derived here.

### Pure function and exact arithmetic

[V] Implemented as `miug3_key_from_seed` in [seed_key.py](seed_key.py). Four bytes in/out, big-endian wire order. Unlike the 7SM rotate/XOR branches, this is signed 16-bit quotient/remainder arithmetic with explicit truncation and wrapped intermediate sums.

```text
s16(v) = signed interpretation of low 16 bits
truncdiv(a,b) = integer division toward zero (NOT Python floor division)

A(v):
  v = s16(v)
  q = truncdiv(v,178)
  r = v - q*178
  t = (170*r - 63*q) modulo 65536
  if s16(t) < 0: t = (t + 30323) modulo 65536
  return t

B(v):
  v = s16(v)
  q = truncdiv(v,177)
  r = v - q*177
  t = (171*r - 2*q) modulo 65536
  if s16(t) < 0: t = (t + 30269) modulo 65536
  return t

mix(v,c) = (B((A(c) + B(v)) modulo 65536) + A(v)) modulo 65536
key = BE16(mix(BE16(seed[0:2]), 0x1759)) ||
      BE16(mix(BE16(seed[2:4]), 0x1215))
```

[V] Writer arithmetic evidence:

- Input halfword assembly: `0x403238–0x403254`.
- Constants `1759`, `1215`: `0x4032c6`, `0x40334d`.
- Composition/mixing helper: `0x405a6d–0x405b75`; saves/restores intermediate words via generic list push/pop, not cryptographic external calls.
- A helper: `0x405b76–0x405d28`; signed `IDIV` at `0x405bca`, divisor `B2`, multiplier `AA`, subtraction coefficient 63, negative correction `7673` at `0x405d04`.
- B helper: `0x403ea4–0x4040b0`; signed `IDIV` at `0x403ef8`, divisor `B1`, multiplier `AB`, subtraction coefficient 2, negative correction `763D` at `0x40408c`.
- Final output-byte stores: `0x40341e–0x403463`.

[V] Corroborating arithmetic entry points: reader **`0x40245d`**, EEPROM tool **`0x40265f`**. [verify_miug3_key.py](verify_miug3_key.py) checks all three against the transcription, **1,003 inputs per binary / 3,009 matches total**, including signed-halfword cases. It emulates the arithmetic instructions and replaces only the generic runtime prologue and word-list push/pop (with an explicitly balanced Python stack). Hook addresses and synthetic examples are in [miug3-key-results.json](miug3-key-results.json). It does not run PE startup, serial APIs, or an ECU session.

**Confirmation:** cross-binary corroborated, but no independent accepted ECU pair. Needs raw seed→key→positive-acceptance capture with firmware identity, or independently sourced implementation/pairs. Three tools may share the same source, so this does not meet the strict independent-confirmation rule.

### Session/timing, geometry, blocks, checksum

[V] Security suffix includes a delay argument 100 (`0x406043–0x406048`) before key submission and 1500 on failure (`0x40606e–0x406073`). Millisecond interpretation requires resolving this binary's delay helper; do not infer it just from the 7SM helper. [R] MIU G3 checksum was previously recovered; not independently stock-image-validated here. Full session, physical memory layout and erase/program flow remain open. Reader's `0x80000` image allocation at `0x402b0d` is **not asserted as physical geometry**.

## 15x — programming exchange is not established as 7SM-style KWP

Artefact: IAW15xWriter_V0.27.exe. SHA-256 and section map: expanded-provenance.json. [R] Checksum recovery and 24 synthetic-loop emulations are in REPORT.md.

### SecurityAccess

**UNOBSERVED**: no seed→key claim. [C] Do not assume the missing feature must be `27 01/02`: the actual observed programming path below has its own handshake and block encoding. Absence of a conventional service stamp is still not proof that no unlock exists elsewhere. A complete path audit and accepted capture are needed.

### Observed handshake and session fragments

[V] Before programming, writer sends a single `80` at `0x402684–0x402696`, reads bytes and tests for `55` (`0x4026d1–0x4026de`, `0x402742–0x40274d`). It then calls a four-byte request builder (`0x4027e3` → `0x40344a`) which constructs **`03 00 00 00`** at `0x403481–0x40348d`.

[V] Next observed range request: caller passes `FA00`, `FFFF` to builder `0x403b49` at `0x4027f3–0x402801`. Builder constructs:

```text
07 71 start_be16 end_be16 checksum_be16
```

Header stores `0x403b94–0x403bcf`; checksum sums byte indices 1..5 (`0x403bd2–0x403c0a`), high/low stored at indices 6/7 (`0x403c0c–0x403c28`). This is a request-visible 16-bit range, not an independently verified physical map. A later request covers dynamic start through `BFFF` (`0x402c05–0x402c15`). Its return is compared to object checksum `+0x10` (`0x402cbf–0x402ccd`), supporting a range-check operation; the full response parser remains untraced.

### Transfer block builder and checksum

[V] Builder **`0x404156`** constructs this frame for count `n`, offset `a`:

```text
[n+7] 72 00 00 a_hi a_lo data[n] sum_hi sum_lo
```

Total bytes `n+8`; first byte excludes itself. Count/length at `0x40416b–0x40417a`; command `72` and zero bytes at `0x40417d–0x404185`; 16-bit offset at `0x404189–0x4041a1`; data copied from buffer+offset at `0x4041a4–0x4041b5`. The checksum is a **16-bit additive byte sum of indices 1 through n+5 inclusive**, excluding length and checksum itself (`0x4041ba–0x4041fe`), stored big-endian (`0x404200–0x404239`). Transmit call at `0x404252`; this helper was never executed in our tests.

[V] Caller chooses count **`0x80 - (offset & 0x7f)`** (`0x402a3c–0x402a4b`), so chunks stop at **128-byte boundaries**. It starts from object `+0x0c` (`0x402a13–0x402a1b`) and advances until `0xc000` (`0x402bb3–0x402bc9`). This implies an observed image-offset window `[dynamic_start, 0xc000)`, not all of the 64-KiB input file. Negative helper results `-2`, `-3`, `-1` have retry/error paths; retries are not fully specified by this fragment.

[V] Builder emulation in verify_memory_builders.py uses four synthetic bytes at offset `1280` and observes **`0b720000128000010203010a`**, then stops before serial transmission. Runtime prologue and pure copy helper are stubbed explicitly. This verifies header/checksum transcription for that synthetic case, not successful programming or checksum acceptance by hardware.

### Memory geometry / erase/program sequence / unknowns

The dynamic checksum start and 64-KiB input file constraints are [R] in REPORT.md. Newly observed request ranges and write-loop end are above. **Physical flash/EEPROM map, erase semantics, all path prerequisites and family-specific differences remain open.** Do not label command `72` as equivalent to KWP service `36`, or command `71` as a particular standard service, without additional evidence. No complete seed/key function was recovered for 15x.

## Coverage after this pass

| Family | Seed/key | Session | Protocol geometry | Block sequence | Checksum |
|---|---|---|---|---|---|
| 7SM | [R] two transcriptions; first reader-corroborated; no independent accepted pair | Partial | [V] flash download/upload windows; 4-KiB logical EEPROM; physical map open | [V] negotiated flash chunks, EEPROM 32-byte blocks, partial erase/program orchestration; encoding/status gaps | [R] embedded checksum; [V] program byte-sum dataflow; stock read still missing |
| 15M/15RC/15P | Open; do not assume 7SM security model | [V] initial handshake/fragments only | [V] request-visible ranges/dynamic write window; physical map open | [V] `72` builder, 128-byte-boundary sizing; full erase/response flow open | [R] dynamic sum/correction + 24 synthetic checks; [V] block-frame sum |
| MIU G3 | **[V] transcribed + 3 binaries emulated**; independent acceptance open | Security suffix only | Open | Open | [R] previous result, no stock read check |
| 59M | Open; 5x tools extracted/inventoried only | Open | Open | Open | [R] previous result |
| MIU G4 / 11MP | Not investigated | Prior claims not re-derived | **Open** | Not investigated | Not investigated |
| MIU1 / MBC1 | Open; tools extracted/inventoried only | Open | Open | Open | Open |

P7/P8/16M deliberately excluded. No independent ECU capture, published pair or stock read was obtained. None of the above promotes a write capability.

## Reproduction

From this directory with `pefile` and `unicorn` installed using requirements.txt:

```sh
python verify_miug3_key.py /path/to/GuzziOnBoard
python verify_memory_builders.py /path/to/GuzziOnBoard
```

The tests enforce inventoried PE hashes before using fixed addresses. See REPORT.md for earlier 7SM arithmetic and 15x checksum tests. Deliverables remain offline research, not a production GuzziOnBoard patch or flasher.

## Further continuation: shared security arithmetic

[V] Isolated arithmetic was tested against five more hash-guarded PEs. SHA256s
and section maps remain in `expanded-provenance.json`; exact instruction
excerpts are the five new `*-security-excerpts.txt` files. `[V]` here means
binary reconstruction/synthetic emulation, **not accepted ECU security access**.

| Tool | Key entry VA | Pure function | Synthetic matches |
|---|---:|---|---:|
| 5x Writer 0.24 | 0x404b2f | `five_x_key_from_seed` | 1,003 |
| 5x Reader 0.28 | 0x4030b8 | same | 1,003 |
| MIU Reader 0.01 | 0x4027d9 | same | 1,003 |
| MIU Writer 0.01 | 0x4061ce | `miug3_key_from_seed` | 1,003 |
| MBC1 Reader 0.01 (no located security caller; see correction below) | 0x4021f0 | same arithmetic only | 1,003 |

For four unsigned input bytes b0..b3 in received order, the first function is:

```
key[0] = ((((b3 << 8) | b2) // 0xa1) & 0xff)
key[1] = ((((b0 << 8) | b1) % 0xc8) & 0xff)
key[2:4] = 69 27 (hex)
```

The assembly truncates each composed word to unsigned16 before signed32
IDIV, so both dividends are nonnegative. The quotient is explicitly reduced
to eight bits. This equals the existing mirrored `guzzionboard/security.py`
5AM function algebraically; no runtime provider or capability was changed.
Caller VAs are Writer 0x402223, Reader 0x402ef0, MIU Reader 0x403865.
The 5x Writer's security path is called at 0x403be8 before its later transfer
branch, and its model recognition references UTF16 `IAW59M` (0x4298fe) at
0x40396f. This strengthens the shared-family utility evidence, but does not
supply an independently observed 59M accepted challenge/response.

[C] Do **not** label every MIU tool as having the MIUG3 key. MIU Reader 0.01
and MIU Writer 0.01 implement different functions. Tool label alone cannot
resolve ECU variant/session applicability. Obtain matched ECU identity,
security subfunction, seed, key, and positive response for each path.

MIU Writer uses the previously documented MIUG3 composition (mix 0x402723,
key caller 0x4035d8). MBC1's apparent preprocessing at 0x40223f onward saves
and restores words using the generic list stack; its complete key entry matches
the same pure function for all tested seeds. These are bounded empirical
matches, not exhaustive equivalence proofs. Generic list/prologue hooks and
hashes are disclosed in `shared-security-results.json`; no arithmetic routine
was replaced. No OS entrypoint or transport path was executed.

Reproduction (same pinned requirements):

```
python verify_five_x_key.py /path/to/GuzziOnBoard
python verify_shared_security.py /path/to/GuzziOnBoard
```

Outputs are `five-x-key-results.json` (3,009 comparisons) and
`shared-security-results.json` (2,006 comparisons). All examples are synthetic.
Second-tool agreement is shared vendor-code evidence, not independent ECU
confirmation. Still required: authorized accepted captures or independent ECU
firmware implementation with matched family/security level. MIU1/MBC1
programming sequence, physical geometry, acceptance timing/status, 7SM transfer
transform and stock-read checksum confirmation remain incomplete; no write
capability is promoted. Prior coverage table otherwise remains unchanged.

## 7SM transform and MBC1 caller correction

### 7SM: recovered pre-transfer byte transform

[V] Writer 0.08, SHA256 `e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249`,
entry **0x403d93**, rotate **0x405568**. Exact excerpts, including byte helpers
and caller, are in `IAW7SMWriter_V0.08-transform-excerpts.txt`; PE section map
is unchanged in `expanded-provenance.json`.

For each input byte x, use index p relative to the invocation modulo eight.
Compute t modulo 256, then ROR8(t,r), then complement the result where marked:

| p | t | r | Complement |
|---:|---|---:|---|
| 0 | x + 0x88 | 1 | yes |
| 1 | x + 0xc7 | 1 | no |
| 2 | x + 0x26 | 3 | yes |
| 3 | x + 0xa5 | 5 | yes |
| 4 | x + 0x6c | 2 | no |
| 5 | x + 0xeb | 6 | no |
| 6 | x + 0x0a | 6 | yes |
| 7 | 0x66 - x | 4 | no |

`transfer_transform.py` is the pure transcription. The caller at **0x405a1e**
passes image base + 0x6000 and length 0xaa000: this is a single in-place
transformation of inclusive 0x6000..0xaffff, **not** reinitialization per transfer
chunk. It occurs after the additive transfer sum loop **0x4059a9..0x4059e9**.
Thus the stored transfer sum is over the bytes before this encoding, while
the subsequently transmitted data uses transformed bytes. This does not
resolve the separate embedded image-checksum stock-read confirmation.

`verify_transfer_transform.py` executes the original read helper **0x4270f0**,
write helper **0x4270e0**, and rotate helper unchanged; only runtime prologue
0x427f80 is bypassed. It checks all **2,048 byte/position pairs**, 13 boundary
lengths including zero, and a full synthetic 0xaa000-byte region: **270 buffer
cases** total, with return-stack and surrounding sentinel checks. Results are
in `transfer-transform-results.json`. This closes transcription/emulation of
this writer routine, not independent confirmation of ECU decoding. Needed:
authorized matched stock image/capture or independent ECU-side decoder.

### MBC1: correction from caller tracing

[C] The earlier MBC1 0x4021f0 result demonstrates MIUG3-like arithmetic present
in the binary, **not that the located security exchange uses that algorithm**.
No direct caller of that entry was found in the disassembly. The actual call
at **0x4027c9** targets **0x404560**, which uses different constants:

```
key[0] = ((((b3 << 8) | b2) // 0xb1) & 0xff)
key[1] = ((((b0 << 8) | b1) % 0xc8) & 0xff)
key[2:4] = 37 54 (hex)
```

Both composed inputs are unsigned16; the subsequent signed32 IDIV therefore
has nonnegative operands. Pure `mbc1_reader_key_from_seed` in `seed_key.py`
matched this unmodified routine on **1,003 synthetic seeds**. The expanded
`verify_five_x_key.py` now covers four routines / **4,012 comparisons**;
`shared-security-results.json` retains the separate, valid arithmetic-only
0x4021f0 result without assigning it security-path applicability.

[V] Caller 0x402602 requests subfunction **0x09** at **0x402664** via wrapper
0x4048ba; after key computation and a **100-ms** Sleep call at **0x402921**,
it sends subfunction **0x0a** at **0x402935** via wrapper 0x401af8. The sleep
helper is 0x40b4d7. Static excerpt shows a failure delay of 1,500 ms and a
counter initialized to ten; full error/status behavior remains unconfirmed.

The two payload builders were emulated up to, but **not into**, transmit
helper **0x4040a6**: request `27 09` and synthetic key submission
`27 0a 12 34 37 54`. See `verify_mbc1_security_builders.py`, its results JSON,
and `IAWMBC1Reader_V0.01-caller-excerpts.txt`. Neither receive nor transport
was executed. This is a reader security path, **not a verified programming
sequence**. MBC1 artifact SHA256 is
`df7ca34e5012562a036eae636440318eff3d236bf4e7d37a632aa017f79545da`.
Independent accepted seed/key/positive-response capture with ECU identification
is still required. The prior MIU Reader/Writer distinction remains unchanged.

### Coverage delta (supersedes corresponding older rows only)

| Family | Security | Transfer/sequence | Independent confirmation |
|---|---|---|---|
| 7SM | Two earlier binary branches retained | Writer transform now transcribed and emulated; session/status gaps remain | Missing; stock-read checksum confirmation still missing |
| MBC1 | Located reader path uses 0x404560, not the MIUG3-like 0x4021f0 | Reader `27 09/0a` payloads and caller delay traced; programming sequence still open | Missing |
| MIU1 | Reader and writer arithmetic differ as previously documented | Verified programming sequence still open | Missing |

No family reaches the independent-evidence definition of done. No transport
implementation, device access, flasher or capability change was added.


## 59M memory-access continuation

See [59M.md](59M.md) for the latest per-family report, exact VAs and SHA256s.
This supersedes the older 59M “inventoried only” row: type-1 model mapping,
`10 0c 0c 09` payload, logical 0..0x3ffff read window, `36 21 BE24(addr) 20`
requests, response copy offset, three-consecutive-failure loop behavior, and
writer download window 0x4000..0x3ffff are now traced. Seven added builder
checks and four synthetic read-loop scenarios pass. Independent ECU acceptance,
physical flash/EEPROM sectors and complete programming sequence remain open.
No raw stock image, XDF geometry definition or device access was used.


## MIU G3 memory/caller continuation

[MIUG3.md](MIUG3.md) is the latest per-family report. Reader/EEPROM mixing
routine matches remain arithmetic-presence findings, not the located 09/0a
security path, which calls the division/remainder function with suffix 37 54.
Two more called entries passed 2,006 synthetic comparisons. Writer 01/02 mixing
path remains as traced. Flash read c00000..c7ffff and download c20000..c7ffff
windows, logical 4-KiB EEPROM / 32-byte chunks, nine builder checks and four
flash-read-loop scenarios are now documented. The reader returns 1 even for
setup failure / three block failures in those synthetic tests; do not treat
its return as coverage evidence. Physical geometry and independent acceptance
remain open. Earlier coverage rows are superseded for these specific items.


## 15x reader / EEPROM memory continuation

See [15x-memory.md](15x-memory.md) for the latest 15x evidence. Reader singleton
`71` calls, wider range-result comparison, probe-dependent lower bound 0x1000
or 0x4000, and EEPROM logical read addresses 0xe00..0xfff are traced. The EEPROM
write-building loop has a distinct extent 0xe00..0xfbe, with a 15-byte final
block; the reason for excluding the tail is unresolved. Sixty-six isolated
builder/slice cases pass, all stopped before transmit. This supersedes only
the earlier allocation-only / untraced geometry status. Physical geometry,
per-variant applicability, security unlock, accepted captures and complete
programming sequencing remain open. The prior embedded checksum result is
unchanged; no stock read or independent ECU acceptance was obtained.


## 7SM orchestration continuation

[7SM-orchestration.md](7SM-orchestration.md) supersedes the earlier unresolved
0x404820 identity and optional-tail construction gaps. The helper builds
`36 da 67 78 39 f6 5b 15 94` from artifact-initialized data before the image
chunk loop. Nonempty erase tails use at most six UTF16 code units converted
through host ANSI encoding without a terminator; ASCII cases are tested, not
non-ASCII/codepage behavior. Status-query builders emit `33 c4` / `33 c5`.
Nine isolated cases pass with disclosed runtime/string/API stubs, stopping
before transmit. Full status/session/error semantics, physical sectors and
independent ECU acceptance remain open. This is not a flashing procedure.
[7SM-ui-origin.md](7SM-ui-origin.md) traces the tail's origin to runtime UI
state: component `0xb` (`WLoad1`, caption `Only 6 characters`) fills the
object field at `0x4017e4..0x40181b`; the field is not image data.
Component semantics (input vs static, default value) and ECU-side meaning
remain open; ASCII encoding is verified, non-ASCII host-codepage behavior is not.


## 7SM local status-loop closure

[7SM-status-loops.md](7SM-status-loops.md) supersedes the earlier unresolved
local polling policy in 7SM-orchestration.md. Original erase/program completion
loops return 1 on helper result 1/2 with matching c4/c5 output byte; a wrong
selector terminates with 0. Helper -2 with second output byte 21 resets state
for a new status query; other nonpositive results keep receiving until success
or signed elapsed >60000. Twenty synthetic cases verify both functions with
all transport/clock/sleep/UI calls stubbed, including 60000/60001 boundaries.
This does not close parser, caller/session, ECU acceptance or geometry gaps.


## 7SM receive-parser return contract

[7SM-receive-parser.md](7SM-receive-parser.md) narrows the earlier parser gap:
19 original-code synthetic cases cover positive counts, -3 checksum mismatch,
-99 inactivity timeout and the -2 negative-marker override. The override also
applies after bad/missing checksum or an unmatched echoed service. Output is
written before validation and not cleared on entry. Therefore -2 must not be
promoted to a verified complete ECU negative response; caller stale-buffer
behavior and integration remain open. All serial/clock/logging/runtime calls
are stubbed; no ECU traffic was captured or transmitted.


## 7SM integrated polling/parser continuation

[7SM-status-integration.md](7SM-status-integration.md) closes the previously
unexecuted stale-buffer composition question under an explicit synthetic
model. Original loops and parser execute together: marker-only 03/7f returns
-2 and resends when shared output byte+1 was preloaded as 21, but not 22.
Bad/missing checksum and mismatched echoed-service negatives also resend
with output byte+1 21. Sixteen cases pass; later valid responses are supplied
by the test schedule. Real buffer provenance, actual ECU responses, timing
and full caller/session behavior remain unconfirmed. No transmit runs.


## 7SM data-block response-pending correction

[7SM-block-ack.md](7SM-block-ack.md) qualifies the earlier 78-byte pending-branch
statement: helper 4029e1 fails immediately on negative parser results, including
-2 for a checksum-valid synthetic 7f/36/78 frame. Only a positive count with
shared output byte+1 78 repeats receive; it does not resend and does not check
count>=2, so a stale byte can affect a one-byte positive result. Zero output
count is success. Nine integrated wrapper/parser cases pass with all transport
and OS calls stubbed. Actual ECU acceptance and complete caller ordering remain
open; these fragments are not an executable flashing sequence.


## 7SM post-chunk helper / transfer-exit gate

[7SM-transfer-exit.md](7SM-transfer-exit.md) identifies 406a27 as the one-byte
37 request wrapper; only parser result zero makes it return success. Eighteen
synthetic cases execute wrapper/parser plus the isolated caller gate at
406cb3. The caller invokes it even with the prior chunk-failure flag set, but
a successful acknowledgement does not clear that flag: both the helper result
and prior flag gate continuation. Tests stop before success/failure target
code and never execute the transfer loop or any real transport. Complete
session ordering, firmware applicability and independent acceptance remain open.


## MIU1 candidate utility: local memory workflow

[MIU1-writer-memory.md](MIU1-writer-memory.md) adds a complete local host-loop
trace and seven pre-transmit builder tests from MIU Writer 0.01. Setup requests
[20000,50000) but source slices begin at 1fff8 and total 30008 bytes. Chunk
size is forced to 128, not honored from the positive setup result. Six loop
cases verify all 1537 source slices on success, setup rejection, first-block
failure and exit failure. Exit is called even after a failed block; failures
remain failures. This does not prove a complete accepted MIU1 programming
sequence or explain the extra eight bytes. MBC1 is not assigned this workflow.


## MIU candidate prefix/preparation provenance

[MIU1-file-preparation.md](MIU1-file-preparation.md) narrows the remaining
local source-layout gap: fixed bytes c20716336febb01d are inserted before the
image region, then encoded to da677839f65b1594 with the existing 7SM arithmetic.
The +5d WORD is computed before later buffer changes; see exact ranges/order
in the report, not a new accepted-checksum claim. Three synthetic preparation
slices and eleven encoding cases pass, including all 2048 byte/position pairs.
File-validation branches are bypassed, not claimed tested. Firmware/ECU-side
meaning and the complete accepted programming sequence remain unresolved.


## MIU candidate post-timing orchestration

[MIU1-orchestration.md](MIU1-orchestration.md) records ten isolated original-
caller scenarios with every protocol helper stubbed. Failures prune subsequent
helpers and converge on 20-request cleanup. Mode 1 gates transfer; other modes
test the existing transfer-result local without a new assignment in this slice.
Cleanup failure does not clear the success local before 4050d5. These boundary
findings are not whole-function return or live ECU/firmware acceptance claims.


## MIU mode/state qualification

[MIU1-mode-state.md](MIU1-mode-state.md) adds six bounded tests: original caller
prologue clears 64 local bytes, and original UTF16 comparison/guard constrains
mode!=1 when its temporary matches IAWMIU. The reused result is initialized,
not an uninitialized-memory finding. Ten orchestration cases now continue to
40515e and assert success/error literal selection, including success UI after
cleanup-zero. Full-path reachability and final function result remain open.


## MIU local file gate and final callback tail

[MIU1-file-and-tail.md](MIU1-file-and-tail.md) adds six file-validation/preparation
routine cases with synthetic file APIs; original markers, sum and encoding run
on the admitted modeled path. Ten existing post-timing caller tests now reach
ret 4, verify the later Info overwrite and unconditional zero EAX. This is not
whole-session entry-to-return validation, accepted stock firmware or a Boolean
programming result. Remaining static leads are listed explicitly, not exhausted.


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

### MIU G3 outer-session / erase / status graph (static)

[MIUG3-orchestration.md](MIUG3-orchestration.md) supersedes the previously
open "full writer erase/program/status graph" static gap for Writer 0.06.
The frameless outer orchestrator at **0x4043d0..0x40526b** (registered as an
enqueued callback at **0x401875**, never called directly) opens the K-line at
**10400** (`0x28a0`), performs the 5-attempt fast-init retry, requests
**`10 81`**, gates on the **`21 80`** identify read, and stops the session
unconditionally when the file/ECU bootloader generation straddles the
**0x135/0x136 (309/310)** boundary. A matching-generation mismatch of the
wide-string compare (`0x407060`) shows the "Are you sure…" confirmation
(selector `+0x83 == 7` still rejects); the 309/310 mixed-generation case
("File is for an other ECU bootloader!") has no confirmation path and aborts.
The chain then re-opens at **38400** (`0x9600`), sets timing parameters
(**`83 03 32 01 dc 01 00`** via **0x405993**), runs the documented SecurityAccess
exchange (`27 01` seed / `27 02` key wrappers **0x403b3a**/**0x402955**),
writes the programming date and tester code (**`3b 99`**/**`3b 98`**),
erases (**`31 02`** + two BE24 object fields), uploads through the tested
scheduler **0x403028**, and closes with the **`31 01`** checksum
(two 24-bit fields + 16-bit field) and the common teardown
(**`20`**/**`82`** frames), with Success/Error dialog selection on the
success flag. This is an artifact-level static trace: no transport, OS,
clock or UI API ran; helper return polarity was read only through call-site
branches; ECU-side semantics, physical geometry, preparation semantics and
independent accepted captures remain open.
