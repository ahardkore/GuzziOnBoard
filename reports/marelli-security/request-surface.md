# Cross-tool request surface: what these tools can and cannot put on the wire

[V] `verify_tool_request_surface.py` → `tool-request-surface-results.json`.
Static only; reads the three shipped binaries out of `vendor/guzzidiag/tools/`.

This exists because `COVERAGE.md` needs the converse of "what does family X
send": **which tools can express a memory request at all, and by what
mechanics.** Doing that by eye across 20 binaries invites two specific errors,
and both were actually made earlier in this work. They are recorded here as
tests.

## The census

| tool | submit primitives | blocks that build a frame and submit | wide (>1 byte) frame stores |
|---|---|---|---|
| GuzziCanDiag V0.02 | 2 | 245 | **0** |
| GuzziDiag V0.61 | 11 | 354 | **0** |
| IAWDiag V0.52 | 14 | 712 | **0** |

A *submit primitive* here is identified structurally, not by address: a function
that, immediately after loading the frame buffer into `ebp`, writes a length at
`frame+0` and the `-1` sentinel at `frame+4`, then pumps the transport. That is
what `0x47d42f` does in GuzziCanDiag, and the same shape recurs 11 and 14 times
in the two bigger tools (they carry more protocols, so more primitives).

Across all 1,311 submitting blocks, **not one** stores more than a single byte
into the frame. Every frame byte is laid down individually at `+0xc..+0x10`.

## Why store width is the right thing to test

A KWP read (`23`) or upload (`34`) needs a 4-byte address *inside* the frame.
There are only two ways to get one there: a wide store into the frame, or a
helper that writes a parameterised body into it. The three tools above have
neither. That is a stronger statement than "byte `0x23` never appears", because
it does not depend on catching every encoding of a service byte.

## Error this test was written to prevent, #1: the `22 10 xx` sweep

GuzziCanDiag contains `22 10 34`, `22 10 35` and `22 10 36`. Read as KWP, that is
a request-record upload, an erase and a transfer — a memory *write* surface. It
is not. The whole `22 10 0x30..0xa1` range is a parameter sweep: **112 distinct
values**, contiguous, each built by the same 12-instruction prologue with only
the third byte changing. `0x34`, `0x35` and `0x36` are numbers in that sweep.
The verifier asserts both the contiguous span and that the three bytes sit
inside it.

A histogram of `frame[+0x0c]` alone is what made this look like a memory
surface: 197 of GuzziCanDiag's builders start with `0x22`, so the subfunction at
`+0x0e` — the byte that actually carries the sweep index — is invisible in that
view.

## Error this test was written to prevent, #2: grep-as-attribution

`0xc00000` appears in GuzziDiag at `0x448e5e`, and `0xc80000` is the MIUG3 read
window, so this looks like the MIUG3 memory read. It is an **x87 control-word**
computation:

```
448e5e  mov eax, 0xc00000
448e63  test ebx, 0xeffffffc
448e69  jne  448e6d
448e6b  or   ebx, eax          ; set the precision-control bits
...
448e9a  mov  [esp + 0x10], 0x80
```

`0xc00000` here is the control-word masking for the x87 precision field. And
`0x20000` / `0x40000` / `0xc00000` turn up in *every* tool in the set, including
`IAW7SMEEPROMTool` and `IAWMIUG3EEPROMTool`, which never read memory. A
constant-presence sweep cannot attribute a window to a family; only the builder
that consumes it can.

## Scope, stated rather than implied

This says nothing about the family tools, and the reason is a concrete
mechanism, not a shrug. `IAWMIUG3Reader`'s block builder `0x402310` takes the
address as **one 32-bit argument** and splits it into four frame bytes with
shifts:

```
402333  mov ebx, [esp + 0x1c]   ; the address argument
402337  sar ebx, 0x10           ; -> frame+0xe
402345  and ebx, 0xffff
40234b  sar ebx, 8              ; -> frame+0xf
402355  and ebx, 0xff           ; -> frame+0x10
```

with `frame+0xd` the selector and `frame+0x11` the count (240 in the read
loop), sent as a 6-byte frame. The caller supplies the window:

```
4026e9  mov [esp + 8], 0xc00000
4026ff  mov eax, 0x23
402705  push [esp + 0x34]       ; handle
402709  call 0x402310
```

and steps it to `0xc80000` in units of 240 (`0x4026f0`..`0x402785`). That is
how a 4-byte window gets into a frame without any wide store: it is *shifted
in* byte by byte from a register.

**Correction, and the paragraph above stated it wrongly.** It said none of the
three tools in this report do this. `verify_shift_split_address.py` (64th
verifier) tests exactly that and finds **GuzziDiag has 2 such sites and IAWDiag
3** — only `GuzziCanDiag` has none. All five are the same shape:

```
0x423b15  lea  ebp, [0x474384]      ; frame base
0x423b1d  mov  byte [ebp + 0xe], 7  ; selector
0x423b21  mov  ebx, [esp + 0xc]     ; the parameter
0x423b25  and  ebx, 0xff
0x423b35  mov  byte [ebp + 0xf], al
0x423b38  push 4                    ; 4-byte frame
```

so the mechanism is **not** family-only. What *is* true, and is what the MIU
G4/11MP result depends on, is narrower and now counted: **every big-tool split
contributes 8 bits**, one byte masked with `and ebx, 0xff` and stored at `+0xf`
of a 4-byte frame. `IAWMIUG3Reader` contributes **24** (three stores at
`+0xe`/`+0xf`/`+0x10` from one argument, masks `0xffff` then `0xff`). Eight bits
cannot express an address; twenty-four can and do. So the distinction is not
"mechanism versus no mechanism" but *how many bits reach the wire*, and it is
asserted per site in `verify_shift_split_address.py` rather than summarised.

The reason the earlier text could be wrong for so long is worth recording: the
`sar` counting that looks like it settles the question does not. These three
tools contain 271/245/261 `sar` instructions, almost all fixed-point scaling and
digit extraction, and the five real sites are invisible unless the test also
requires a `lea ebp,[imm]` frame base inside the same straight run of code.

The mechanism is already executed, not just read: `verify_miug3_read_loop.py`
emulates `0x4026b6` under Unicorn with stubs for `0x403cb6` and `0x402310` and
asserts `0xc00000 <= addr < 0xc80000`, `0 < count <= 240`, and full coverage of
the 0x80000 window in 240-byte steps. The family reports own those windows;
this verifier does not reproduce them.

**Correction to an earlier draft of this document.** It described `0x40458e` as
a "parameter-driven body builder" that expands a parameter with length
prefixes. That is wrong. `0x40458e` is a *receive-side* parser: it accumulates
a 64-bit checksum in a `dec edx / jne` loop and then switches on a field index
`0..5`, comparing bytes against `0x10`, `0x7f`, `0x40` and `0xff` to decide
field widths. It is called with `[frame+0x14c]` — the RX buffer — not the TX
frame at `+0xc`. The address mechanism is the shift-split in `0x402310`
described above.

Not claimed: that any window constant found by grep is a memory map; that
`0xc00000` in GuzziDiag is a memory address; that these three tools have no
memory capability for any family.
