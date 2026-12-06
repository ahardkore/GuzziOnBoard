# Marelli protocol completion — P1 partial research result

**Current coverage:** [COVERAGE.md](COVERAGE.md) supersedes historical coverage
tables and indexes all later corrections. This document retains chronological
evidence; do not treat an older “open” or arithmetic-presence statement as the
current applicability decision. No family is independently confirmed complete.

## Scope, evidence and decision

**No family is complete. No capability or write path has been enabled.** This is an offline research deliverable, not a flasher or a production patch. Only owner-designated mirrored binaries were inspected. No PE entrypoint, Windows runtime, adapter, ECU, erase or programming session was executed. Isolated arithmetic was interpreted with Unicorn against synthetic RAM buffers; the 15x experiment skips one UI logging call and stops before subsequent application code.

[V] means inspected or tested against the artefact this session; it does **not** mean ECU-confirmed. [R] means supplied prior knowledge, not independently re-established here. [C] denotes a corrected interpretation. Synthetic examples are explicitly **not captured seed/key pairs**. Different executables in this suite may share implementation lineage; agreement is cross-binary corroboration, not independent real-world confirmation.

Source checkout and full SHA-256/section provenance for all six extracted P1 PEs are in **[provenance.json](provenance.json)**. ZIP hashes were checked against the mirrored MANIFEST. Each section entry records absolute VA, virtual size, raw offset and raw size. This inventory was recorded before isolated emulation. Exact disassembly excerpts accompany this report. Hashes and addresses apply only to those versions.

This pass prioritised the seed/key arithmetic and the opaque 15x checksum. Readers/EEPROM tools were inventoried, but complete memory and transfer analysis remains unfinished. Lower priorities were not analysed this pass; their absence below is a coverage limit, not evidence that they lack a protocol.

## 7SM

Artefacts: IAW7SMWriter_V0.08.exe and IAW7SMReader_V0.03.exe; EEPROM tool V0.01 inventoried only. SHA-256 and complete section maps: provenance.json. Evidence: [V] static reconstruction and isolated emulation; ECU acceptance **UNCONFIRMED**.

### SecurityAccess seed→key

[V] Writer request wrapper at `0x404cc0`: stamps `27` at `0x404cdb`, subfunction from caller at `0x404ce8`, transmits two payload bytes at `0x404d0c`. Caller supplies subfunction `01` at `0x405003–0x40500d`. The wrapper requires the receive helper to return 5 at `0x404d3f`; copies four bytes from global receive buffer `0x42fa1d–0x42fa20` into four DWORD byte slots at `0x404d4c–0x404da9`. Thus the application treats these as four seed bytes, not a host-endian DWORD.

[V] Send-key wrapper `0x403673`: stamps `27` at `0x40368d`, subfunction at `0x40369a`, then four outgoing key bytes at `0x4036ae/0x4036c2/0x4036d6/0x4036ea`. Length is six at `0x4036fc`, transmission at `0x40370e`. Caller supplies `02` at `0x405300–0x40530a`. Success handling checks receive-helper length 2 and second returned byte `34` at `0x40373b–0x403756`; this unusual condition is recorded literally, not normalised to an assumed standard response. Full raw response framing/meaning still needs a capture and receive-helper audit.

[V] There are **two** arithmetic branches, dispatched by global selector `0x42f80c` at `0x405168–0x40519d`:

- selector 1: `0x402caf`;
- selector 2: `0x403190`, not corroborated in a second tool here.

[C] The reader's routine `0x403b56` was earlier described as "also found in
reader". It is **not** the same arithmetic: the reader has no `rol`/`ror` at all,
calls `0x403b56` once (`0x403916`, with `&key`/`&seed` stack locals) and mixes on
a private 4-word state at `0x421c20..0x421c26`, while both writer routines are
32-bit rotate/XOR. A byte-pattern check of the three named entries across the
three tools is in [7SM-key-paths.md](7SM-key-paths.md); only the writer contains
`0x403190` as code.

Selector assignments occur at writer `0x406007`, `0x4060a1` (1), and `0x4065bd` (2). [V] The predicate is now traced: `0x42f80c` starts at 1 before the probe result is tested (`0x406011`), stays 1 when the `21 b0` firmware-text query answers, and becomes 2 on the `1A 80` identity fallback. **1 = normal startup, 2 = identity fallback.** Do not map these numbers to specific motorcycle models or firmware IDs: no artifact literal names a model, and no accepted ECU session exists per selector. Ordered session log, identity widths and request order: [7SM-session-order.md](7SM-session-order.md).

[V] Pure offline implementation: **[seed_key.py](seed_key.py)**. Interpret input/output as four **big-endian wire-order bytes**, all arithmetic modulo 2^32. `ROL`/`ROR` operate on unsigned 32-bit values.

```text
variant 1:
  x = BE32(seed)
  repeat 7 times:
    x = ROL32(x + 0x0EC253A8, 2)
    x = ROL32(x XOR 0x32269235, 1)
    if x AND 1:
      x = ROR32(x, 1) XOR 0x08A3E405
    x = x XOR 0x0A456B28
  return BE32_bytes(x)

variant 2:
  x = BE32(seed)
  repeat 13 times:
    x = ROR32(x + 0x3A70B52F, 14)
    x = ROL32(x XOR 0x93257468, 11) XOR 0x84C1C072
  return BE32_bytes(x)
```

[V] Variant 1 evidence: word assembly `0x402ccc–0x402ce8`; addition/carry `0x402d23–0x402d79`; rotate-left-two `0x402d7f–0x402eb9`; XOR `0x402ebf–0x402ee3`; rotate-left-one `0x402ee9–0x402fbd`; conditional rotate/XOR `0x402fc3–0x4030c9`; final XOR `0x4030cf–0x4030f3`; loop `0x402d0c–0x402d1d` and `0x4030f9–0x403119`. Important: the initial counter 7 skips the body once; counters 6 through 0 perform **seven**, not eight, rounds. Output stores `0x40313d–0x403182` restore big-endian byte ordering.

[V] Variant 2 evidence: word assembly `0x4031ac–0x4031c8`; addition/carry `0x4031f1–0x403247`; rotate-right-14 `0x40324d–0x403316`; XOR `0x40331c–0x403340`; rotate-left-11 `0x403346–0x40340f`; final XOR `0x403415–0x403439`; 13-round bound `0x40343f–0x403466`; output `0x40348a–0x4034cf`.

[V] Validation: **[emulation-results.json](emulation-results.json)** records 1,003 synthetic inputs per routine, 3,009 matches total across writer variants 1 and 2 and the reader's separate
16-bit routine. It checks function return reached the sentinel, with an instruction limit. It executes only the isolated arithmetic functions, with no API hooks or serial access. This establishes transcription fidelity for the tested inputs, **not actual ECU acceptance**.

Confirmed against: first branch corroborated in a second binary (reader), but likely shared source. **UNCONFIRMED independently** — needs an owner-authorised raw session showing received seed, transmitted key, positive acceptance and firmware identity for each selector, or an independent implementation/published pair with trustworthy provenance. Variant 2 additionally needs second-tool corroboration and selector-to-identity mapping.

### Session sequence + timing

[V] Partial ordered suffix in writer: timing adjustment call `0x4066b3–0x4066d0`; `Sleep(500)` at `0x406726–0x40672b`; SecurityAccess orchestrator call at `0x406734`. The timing builder at `0x404be6` writes `83 03` followed by its five caller parameters. The reversed stack arguments at this call yield **`83 03 02 14 04 14 00`**. Exact code: byte stores `0x404bf8–0x404c54` and call arguments `0x4066b3–0x4066cc`.

[V] Inside security: request `27 01` → receive seed → selected arithmetic → `Sleep(100)` (`0x4052f1–0x4052f6`) → send `27 02 key[4]`. Failed attempts sleep 1500 ms (`0x405324–0x405329`), with local counter initialised to 10 (`0x404ff6`). Receive-helper timeout arguments are 1000 (`0x404d11`, `0x403713`), but precise timeout semantics require auditing the receive helper. Sleep helper `0x41566d` jumps at `0x415688` through IAT `0x42e21c`, resolved as KERNEL32 Sleep; initial call through `0x42e504` is WINMM timeBeginPeriod.

**Not a complete session recipe:** initialisation, identification-dependent branching, transition failures and all timing constraints have not been exhaustively reconstructed or capture-confirmed. Do not replay these fragments.

### Memory geometry

UNOBSERVED as a confirmed physical region map. [V] Reader allocates an image buffer of `0xb0000` bytes at `0x402318–0x402322`. This is an image-buffer size, **not proof of contiguous ECU flash coverage or an address base**. EEPROM tool geometry remains untraced; no EEPROM address/size is asserted.

### Erase / program / transfer block sequence

[R] Service vocabulary and starting VAs are supplied in the task. Full block size/order, addressing, response validation, retries and per-block checksum: **UNOBSERVED this pass**. Exact request builders and their caller loops in writer/reader/EEPROM tool remain the next static-analysis targets; a raw accepted transfer session is needed for independent confirmation. No write routine was executed.

### Checksum

[R] Previously reported two-range sum, minus one and complement pair were not re-derived. **Stock-read confirmation remains OPEN**. Needs a provenance-tagged unmodified 7SM stock read with exact size/firmware identity; no such file was supplied or obtained this pass. A key test does not validate the image checksum.

### What remains unobserved

- Model/firmware mapping for both selectors and independent ECU acceptance.
- Full session graph and transport response parsing (including observed `34` check).
- Physical flash/EEPROM region boundaries, aliasing and protected areas.
- Complete erase/program/block flow and recovery behaviour.
- Independent stock-image check of checksum split and minus one.

## 15M / 15RC / 15P (15x writer)

Artefacts: IAW15xWriter_V0.27.exe; reader V0.68 and EEPROM tool V0.04 inventoried but not traced. SHA-256/section maps: provenance.json. Evidence: [V] writer checksum inspection and isolated synthetic-buffer emulation. This does not prove equal applicability to every 15x model.

### SecurityAccess seed→key

**UNOBSERVED.** No seed/key algorithm is claimed. A grep for an immediate `27` service stamp did not locate one, but that is not evidence of absence. Need to trace the actual reader/writer initialisation and response dataflow rather than assume 7SM's subfunctions apply to 15x. A target-specific accepted programming capture or independent source would corroborate any result.

### Session sequence + timing

UNOBSERVED. Reader/writer entry workflows and adapter timing remain untraced; need static callgraph reconstruction plus an accepted target-specific capture.

### Memory geometry

[V] Writer image-length gate is `0x10000` at `0x40371f`; this is a file format constraint, **not yet a physical flash map**. Checksum scan below is an image-offset range, not readMemoryByAddress geometry. Physical flash/EEPROM bases, sizes and protected areas remain unobserved. Reader and EEPROM tool analysis would unblock the static part.

### Erase / program / transfer block sequence

UNOBSERVED; no 7SM service sequence is imputed to this family. Need the 15x writer's actual frame builders and block loops, corroborated by an accepted capture.

### Checksum: range + correction arithmetic

[V] Reconstructed the writer's **dynamic range and correction**, beyond field layout. At `0x4037d4–0x403837`, scan image offsets `0x1000..0x3fff` for the first byte not equal to `ff`. If found, record `first_non_ff & 0xff80` at `0x403804–0x403814`; if none found, use `0x4000` at `0x403848`. The checksum loop then rounds this value **down again to a 256-byte boundary**, via `& 0xff00` at `0x4038af–0x4038b8`.

[V] Target checksum = big-endian word at image offsets `0xbffc..0xbffd`, assembled at `0x403869–0x403896`. Sum big-endian 16-bit words **including target and correction fields** from `lower = start & 0xff00` through word at `0xfffe` inclusive, reducing modulo 65536 after each addition. Loop initialises at `0xfffe` (`0x4038a1`), descends by two (`0x4038fc`), and stops below `lower` (`0x4038ab–0x4038bc`). Word assembly/addition at `0x4038be–0x4038f7`.

[V] If current sum differs from target (`0x403903–0x40390e`), read old big-endian correction from `0xbffe..0xbfff` (`0x40391f–0x40394c`) and calculate:

```text
new_correction = (old_correction + target - current_sum) & 0xffff
```

Arithmetic `0x403950–0x403961`; writes high byte at `0xbffe` (`0x403965–0x40397b`) and low byte at `0xbfff` (`0x403980–0x403999`). Matching sum branches over correction. `0x4230c0` is a byte-read helper, `0x4230e0` a byte-write helper; inspected directly, not guessed from call sites.

[V] **[verify_15x_checksum.py](verify_15x_checksum.py)** interprets machine instructions from `0x40389a` to `0x40399e`, including real byte-read/write helpers, on 24 synthetic 64-KiB buffers with start values `1000`, `1280`, `3f80`, `4000`. Only logging at `0x40391a` is skipped with explicit stack balancing. All corrected words match the formula, only the correction bytes change, and the resulting range sum equals target. Results: **[15x-checksum-results.json](15x-checksum-results.json)**.

Limits: this experiment injects start/target values and therefore tests the checksum loop/correction, **not the preceding file decode or start-discovery branch**. The writer contains a conditional file transformation before this region; the formula describes the buffer **after** that preprocessing. Do not apply it blindly to arbitrary encoded input files.

Confirmation: **UNCONFIRMED independently**. Need a second checksum implementation or unmodified stock read (with model, file encoding and expected acceptance), ideally a controlled offline comparison against the original tool's file preparation. Synthetic emulation of the same binary is not a second artefact.

### What remains unobserved

- Independent validation of checksum algorithm and correct image representation.
- Family/model applicability and dynamic start discovery beyond static tracing.
- Seed/key, complete session/timing, physical geometry, block flow and recovery.

## MIU G3

Artefacts analysed this pass: none. Evidence [R]: checksum reported recovered in task; no new confirmation here.

### SecurityAccess seed→key
UNOBSERVED; trace writer V0.06 / reader V0.05 seed receive→key send, then independently confirm with accepted seed/key pair.
### Session sequence + timing
UNOBSERVED; trace full workflow and capture it independently.
### Memory geometry
UNOBSERVED; reader V0.05 and EEPROM tool V0.02 are available leads, not findings.
### Erase / program / transfer block sequence
UNOBSERVED; writer loop and accepted raw session needed.
### Checksum
[R] Already recovered per task; not reverified or independently confirmed this pass.
### What remains unobserved
All requested protocol-completion items; no new capability claim.

## 59M

Artefacts analysed this pass: none; 5x reader/writer are leads, not proof of 59M applicability. Evidence: no new [V] protocol finding.
### SecurityAccess seed→key
UNOBSERVED; do not inherit 5AM's key algorithm without actual 59M evidence.
### Session sequence + timing
UNOBSERVED; need target-specific workflow and accepted capture.
### Memory geometry
UNOBSERVED; trace model-selected reader/writer region parameters and corroborate.
### Erase / program / transfer block sequence
UNOBSERVED; compatibility with another product does not evidence bytes or order.
### Checksum
[R] 5x sums supplied by task; not reverified here.
### What remains unobserved
Public memory access and security definition remain open. A 59M-specific capture/independent implementation would unblock confirmation.

## MIU G4 / 11MP

Artefacts analysed this pass: none. Existing transport/application claims are [R], not reverified.
### SecurityAccess seed→key
Not investigated; outside this family's requested memory-only scope.
### Session sequence + timing
Not investigated; no transport re-derivation performed.
### Memory geometry
UNOBSERVED. Need a different authorised tool/firmware artefact with actual memory-service paths or a raw memory-access capture; the supplied diagnostic-tool description does not establish any region addresses or sizes.
### Erase / program / transfer block sequence
Not investigated; no write claim.
### Checksum
Not investigated.
### What remains unobserved
All memory addresses/sizes and memory-service use. No diagnostic identifier is reinterpreted as a memory region.

## MIU1 / MBC1

Artefacts analysed this pass: none. Evidence: no new [V] finding.
### SecurityAccess seed→key
UNOBSERVED.
### Session sequence + timing
UNOBSERVED.
### Memory geometry
UNOBSERVED.
### Erase / program / transfer block sequence
UNOBSERVED; need verified programming capture and static tracing of supplied MIU tools. Only an MBC1 reader is listed: its presence cannot establish an MBC1 write sequence.
### Checksum
UNOBSERVED this pass.
### What remains unobserved
All requested completion items; remedy is authorised tool tracing plus independent accepted captures.

## Coverage table

“Recovered” below means artefact-backed reconstruction, not permission to enable capability. No new finding meets independent capture-level confirmation.

| Family | Seed/key | Session/timing | Physical geometry | Block sequence | Checksum |
|---|---|---|---|---|---|
| 7SM | Two writer branches transcribed/emulated; branch 1 reader-corroborated; independent confirmation open | Partial timing/security suffix only | Open (image buffer size only) | Open | [R] recovered; stock read needed |
| 15M/15RC/15P | Open | Open | Open (image format constraint only) | Open | Dynamic range/correction reconstructed; 24 synthetic emulations; independent confirmation open |
| MIU G3 | Open | Open | Open | Open | [R] recovered, not checked here |
| 59M | Open | Open | Open | Open | [R] 5x result, not checked here |
| MIU G4 / 11MP | Outside this pass's scope | Existing [R], not checked | **Open: requested target** | Outside scope | Not checked |
| MIU1 / MBC1 | Open | Open | Open | Open | Open |

P7/P8/16M: deliberately not analysed (out of scope). 5AM model: supplied prior work, not re-derived or given a new verification label.

## Reproduction and deliverables

Dependencies for research scripts: `pefile`, `unicorn` (not needed by the pure seed_key module). Use an isolated venv. With this directory on disk and the owner mirror checkout at `$GOB`:

```sh
python verify_seed_key.py "$GOB"
python verify_15x_checksum.py "$GOB"
python inventory.py "$GOB" "$(git -C "$GOB" rev-parse HEAD)"
```

No scripts provide a serial/CAN connection, flasher, erase command runner or production capability toggle. No GuzziOnBoard files or confidence flags were modified. No external forums/vendor endpoints were accessed, and no independent stock image or capture was found or claimed. Completion requires the unobserved static analysis as well as the explicitly named independent evidence; this report is a **partial P1 deliverable**, not all-family completion.
