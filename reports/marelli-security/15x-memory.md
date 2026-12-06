# 15x reader / EEPROM memory-access continuation

[V] = artifact-checked and/or synthetic isolated emulation; not ECU acceptance.
[R] = earlier reconstruction, [C] = interpretation correction. These results
extend the prior 15x writer findings without rederiving the embedded checksum.
No device/transport access, PE entrypoint execution or capability changes.

## Provenance and scope

Authorized owner-mirror archives: `IAW15xReader_V0.68.zip`,
`IAW15xEEPROMTool_V0.04.zip`. Archive/member SHA256s, manifest matches, source
commit and full PE section maps are in `expanded-provenance.json`. Exact VAs
are retained in the two new `*-memory-excerpts.txt` files.

These are **utility paths**, not independent per-variant confirmation for
15M, 15RC and 15P. Tool-family naming does not establish identical physical maps
or ECU behavior on all three. No XDF geometry definition was used.


| PE | SHA256 |
|---|---|
| IAW15xEEPROMTool_V0.04.exe | `25c6049ec79846b9cb827b8402e8cd5def277bb412426dab1be5fe79ba01cede` |
| IAW15xReader_V0.68.exe | `c6b05550c072dabca30d78d64ace9746a4cfcd20bb9278e40531b20adc78c7be` |

## Flash reader: session fragment and logical address window

[V] Reader sends **80** from **0x402061..0x402074** and tests for **55** at
**0x402123..0x40212a**. After that, main calls **0x401cd3** at **0x402174**;
this builder emits **03 00 00 00** (stores **0x401d0a..0x401d16**). This
corroborates the earlier writer handshake vocabulary, not an ECU capture.

[V] Main issues an equal-address request for **0xaaaa** at **0x402184..0x402192**
and branches specially on result **0xa9** (**0x40219f..0x4021a5**); that branch
is not fully resolved. It next requests **0x1000..0x1fff**
(**0x4021ab..0x4021b9**). If that result is **0xf000**, it sets the subsequent
read-loop lower bound to **0x4000** (**0x4021ce**); otherwise **0x1000**
(**0x40220e**). These are probe-dependent utility limits, not a demonstrated
physical boot/application partition map.

[V] Main iterates addresses from that lower bound through **0xffff** inclusive
(**0x40229f..0x4022b3**, increment **0x402466**). Each request passes end = **-1**
to **0x402787** at **0x4022d6..0x4022e3**. The helper substitutes start for end
(**0x4027bc..0x4027ca**), so the wire request uses equal endpoints.

## The `71` helper serves both singleton reads and range results

[V/C] Helper **0x402787** builds:

```
07 71 start_be16 end_be16 additive_sum_be16
```

The last two bytes sum byte indices 1..5, excluding the length byte and sum
itself (**0x402810..0x402866**). That framing was already recovered in the
writer; this pass establishes its reader call context. Five synthetic range
cases verify equal endpoints, both boundaries, and nontrivial byte order.

After transmission (**0x402876**), echo handling and a response helper call
(**0x4028ba**), the code expects response byte 1 = **8e**
(**0x4028cc..0x4028db**) and returns the big-endian word in response bytes 2/3
(**0x4028dd..0x4028eb**). Wrong response command sets **-2**
(**0x4028f1**). This is a static suffix trace, **not** emulation/validation of
the receive/framing/error helper or hardware response semantics.

The main byte-read path stores the low returned byte in the image
(**0x402393..0x4023b3**; account for the pushed dispatch value when following
stack-relative operands). Later it requests lower-bound..ffff with the same
helper (**0x40247c..0x402489**) and compares the returned word to a host
16-bit byte sum over that range (**0x4024a4..0x4024e8**).

[C] Thus do not describe every `71` request as only a programming range check:
the located reader uses equal endpoints for byte acquisition and wider
endpoints for a sum comparison. This is separate from the embedded image
checksum/correction already reconstructed in REPORT.md.

The saved-image buffer size remains **0x10000**; bytes outside the located
read loop must not be called ECU-read data solely because they appear in a
64-KiB file. Independent accepted reads are required to establish real coverage.

## EEPROM: 512-byte logical window with 16-byte reads

[V] Read-side address local is initialized to **0x0e00** at **0x402b39**, compared
against final block address **0x0ff0** at **0x402b42..0x402b4c**, and advanced
by **16** at **0x402e52**. Packet-building slice **0x402b5c..0x402c5b** emits:

```
06 30 address_be16 10 sum_be16
```

Here sum includes all five preceding bytes, including length **06**.
First request: **06 30 0e 00 10 00 54**.
Last request: **06 30 0f f0 10 01 45**.
There are **32 requested blocks**, covering logical **0x0e00..0x0fff** / 512
bytes. Parser code subtracts **0x0e03** from address + response-byte counter
(**0x402d46..0x402d55**) and checks the derived destination index against
**0x200** (**0x402d59..0x402d63**). The full framing/counter parser is not
independently validated here; a static check for command **cf** is at
**0x402cf1..0x402cfd**.

All 32 read packet-building slices were emulated, executing the original
byte-store helpers, stopping at the transmit CALL instruction **0x402c5b**.
These are logical protocol addresses, not proof of physical EEPROM location,
organization, erase sectors or memory technology.

## EEPROM write-side builder: narrower extent, not a full-file write

[V] Write-side loop initializes address **0x0e00** at **0x402153**, bounds block
starts at **0x0fb0** (**0x40215c..0x402166**) and advances by 16
(**0x4023fd**). Normal payload count is **16** (loop terminal index 15 at
**0x402273**); the final block count is **15** (terminal index 14 at
**0x402269**). Slice **0x40216c..0x40232a** builds:

```
[count+6] 36 01 address_be16 data[count] sum_be16
```

Total bytes = count+7. The trailing sum includes the length/header/data,
confirmed by isolated execution. Data comes from file offset address-0xe00
(**0x40228f..0x4022ab**). The final payload covers **0xfb0..0xfbe**; the located
loop therefore covers **0xe00..0xfbe**, **447 bytes**, leaving **0xfbf..0xfff**
outside that loop. **The reason is unknown**: do not infer protection, user data
semantics, or permission to modify the tail. A 512-byte input file is not proof
that all 512 bytes are programmed by this path.

All **28** write-building slices were tested with synthetic file bytes,
including final count/length, source-buffer preservation and checksum. They
stop **before** transmit CALL **0x40232a**; no write orchestration, receive path,
or device operation executes. This is not a verified programming sequence.

## EEPROM write-path orchestration and the 446/447 wording

[V-static + isolated emulation] Write entry **0x402610**
(`IAW15xEEPROMTool_V0.04.exe`), reached only when `[ebp+8] != 0`:

1. Calls **0x40c116** at **0x402639**, pushing **0x1be, 1, 0, 0, 0x10001** in
   that source order at **0x402620..0x402634**. The call is 5-argument stdcall,
   so the push order is reversed on entry: **`[ebp+8] = 0x10001`,
   `[ebp+0xc] = 0`, `[ebp+0x10] = 0`, `[ebp+0x14] = 1`,
   `[ebp+0x18] = 0x1be`**. That helper allocates a **0x20-byte** event via
   `ds:0x41f544` (HeapAlloc) and copies the arguments into
   `+0x4 = 0x10001`, `+0xc = 0`, `+0x10 = 0`, `+0x14 = 1`, `+0x18 = 0x1be`
   (stores at `0x40c12f`..`0x40c147`). It then calls `ds:0x41f760` =
   **PostMessageA** with `0x421124` (the `PB_PostEventMessage` window) and
   `0x421128` (the `PostEventClass` window). This is the PureBasic event
   queue, not a thread start: the registered window procedure **0x40c066**
   reads the five event fields, calls the dispatcher **0x40c20a** with 1 as
   an extra flag, and `HeapFree`s the event. Every field, `0x1be` included,
   is therefore a `PostMessageA` message parameter; a first-argument or
   size/extent reading is invalid (the earlier `+0x4 = 0x1be` mapping in this
   file was transposed).
2. Inside the same branch it calls the admission gate **0x401c31** at
   **0x402642** — the same gate that requires the input file to be exactly
   **0x200** bytes (**0x401cd0..0x401cdb**, via `0x40b6ac`, the full-path /
   search helper; the `edi` result must also be `0`) and then reads
   **0x200** bytes (**0x401d06..0x401d1a** via `0x40bc70`).
3. Gate success sets two dialog string fields through **0x404008** (a
   string-set helper **0x41a720** over `ds:0x41f544` allocation):
   `object+0x10 = 0x41d096` `Info` and `object+0x14 = 0x41d140`
   `Writing EEPROM succesfull (only 446 bytes possible)` (single-byte
   cp1252 literals). Gate failure sets `object+0x10 = 0x41d221` `Error` and
   `object+0x14 = 0x41d227` `Writing EEPROM failed`.

**446 vs 447, resolved as one expression, intent still open.** The builder
emulation (28 slices in `verify_15x_read_builders.py`) emits 27 blocks of 16
bytes plus a final 15-byte block, i.e. **447 bytes** covering **0xe00..0xfbe**.
The last programmed byte is `0xfbe` and the first is `0xe00`, and
**`0xfbe - 0xe00 = 0x1be = 446`**. The dialog's 446 and the enqueued `0x1be`
are the *same quantity*: last address minus first address. That is a
difference of two addresses, not a count of programmed bytes, which is why it
sits one below the 447 bytes the loop actually touches. 446 is exact, 447 is
exact, and the gap is arithmetic rather than unknown. `0x1be` occurs exactly
once as an instruction immediate in the image (the push at `0x402620`) and is
never compared, subtracted, used as a copy length or added into an address, so
it cannot be a runtime limit. `verify_15x_eeprom_message_contract.py` pins the
whole chain: argument order, event-field stores, the `PostMessageA` ->
`PostEventClass` -> `0x40c066` -> `0x40c20a` delivery, the single immediate
occurrence, the 28 block starts, `0xfbe - 0xe00`, and the exactly-once dialog
literal. What stays open is *intent* — whether the vendor meant the extent or
the difference, whether the 15-byte final block is deliberate, and why
`0xfbf..0xfff` stays outside the loop. Do not "fix" either number. The sibling
EEPROMTools iterate
their full logical extent in 32-byte chunks on both read and write sides:
5AM gates `mov eax,0x7ff` at `0x4020be`/`0x402307` (`0x800` bytes),
7SM gate `cmp ebx,0x1000` at `0x4017a9`,
MIU G3 read gate `mov eax,0xfff` at `0x402d63` and write gate
`mov eax,0xfff` at `0x402456` (direction verified at the memcpy IAT: both
paths funnel into `0x41c3d0` → `0x40538f` → `ds:0x4229d0` = **memcpy**.
The read-side loop at `0x402d63` calls `0x402512`, then `memcpy`s 0x20
bytes from the frame/response buffer `0x423e88+0x151` **into the caller
buffer**; the write-side loop at `0x402456` calls `0x402be3`, which builds
a `36`-prefixed frame at `ds:0x423e88` and `memcpy`s 0x20 bytes **from the
caller file buffer into the frame payload `[ebp+0x12]`** before the send
call at `0x402c84`),
and contain neither the wording nor genuine `0xe00`/`0xfb0`/`0xff0` builder
immediates anywhere in the disassembly (the byte pairs `0e 00` / `fb 00`
occur in the image but not as the `0x0e00`/`0x0fb0`/`0x0ff0` immediates;
checked against `miug3eprom.asm` this pass); the 15x tool's narrower
write extent is unique among them.
(MIU G3 EEPROMTool 0.02 also carries `cmp ebx,0x1000` at `0x4017cd`, an
equality check on values returned by `0x40c4c3`; its precise predicate was not
resolved.) The extent mismatch
and the meaning of `0x1be` remain open items; the physical EEPROM tail
(`0xfbf..0xfff`) is unobserved and no instruction to modify it is implied.

Re-execution note: `verify_15x_read_builders.py` was re-executed against the
authorized archive; its stdout is byte-identical to the committed
`15x-read-builder-results.json` (**66 cases**, hashes asserted), including the
28 write slices with `count = 15` at `0xfb0`.

## Reproduction and coverage

```
python verify_15x_read_builders.py /path/to/GuzziOnBoard
```

`15x-read-builder-results.json`: **66 cases** = five `71` range-builder cases,
one setup builder, 32 EEPROM read slices and 28 EEPROM write slices. Hashes,
entry/stop VAs and synthetic payloads are disclosed. Reader runtime prologue
and scratch allocation are explicitly stubbed; EEPROM slices have explicit
local frames and no hooks. The tests stop before transport helpers.

| Mission item | Delta / remaining evidence |
|---|---|
| Seed/key | Still unobserved; do not assume conventional 27 01/02 or conclude no unlock exists |
| Session | Reader corroborates 80/55 and 03 00 00 00; full prerequisites/timing/status open |
| Flash geometry | Probe-dependent request loop 1000 or 4000 through ffff; physical map and variant applicability open |
| EEPROM geometry | 512 logical bytes at e00..fff, read in 16-byte requests; physical geometry open |
| Block sequence | Write-builder extent is narrower than read extent; complete verified programming sequence open |
| Checksum | Prior embedded checksum/correction unchanged; reader range-sum context added; no stock-read confirmation |

Required second evidence remains an authorized matched capture/stock image,
independent ECU-side implementation, or independently corroborated physical map.
Shared vendor paths and synthetic emulation do not meet the independent-evidence
definition of done. No production provider or write capability was changed.
