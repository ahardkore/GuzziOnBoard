# 7SM Writer 0.08: session order, identity layout, and the 1-vs-2 selector

[V] Static reading of `IAW7SMWriter_V0.08.exe`, SHA256
`e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249`
(provenance: `expanded-provenance.json`). Executed claims are limited to the
isolated slices in `verify_7sm_selector_origin.py`; everything in this file is
disassembly or arithmetic over synthetic buffers. **No ECU, adapter or captured
traffic was involved.**

Verifiers / evidence files:

| topic | verifier | result |
|---|---|---|
| selector + gate emulation | `verify_7sm_selector_origin.py` | `7sm-selector-origin-results.json` |
| session order, identity layout | `verify_7sm_session_order.py` | `7sm-session-order-results.json` |
| per-tool frame census | `verify_tool_frames.py` | `tool-frames-results.json` |

## 1. Ordered session log (what the operator sees, in program order)

`0x4053e4` is the UI log helper. Each call site pushes one literal. In code
order the writer logs:

| site | literal | VA |
|---|---|---|
| `0x405c84` | `File: ` | `0x42bc50` |
| `0x406022` | `Init Ok` | `0x42b804` |
| `0x406161` | `Drawing: ` | `0x42bc5e` |
| `0x406198` | `Hardware: ` | `0x42ba04` |
| `0x40620c` | `Software: ` | `0x42b984` |
| `0x406280` | `Omologation: ` | `0x42b026` |
| `0x4062f4` | `Serial: ` | `0x42b14e` |
| `0x406368` | `Tester: ` | `0x42b160` |
| `0x4065b8` | empty label | `0x42b024` |
| `0x406620` | `Diagnostic started` | `0x42b7de` |
| `0x406684` | `Baudrate switched` | `0x42bb58` |
| `0x4066df` | `Timing parameters set` | `0x42bb2c` |
| `0x406743` | `Login Ok` | `0x42b0d0` |
| `0x4067b0` | `Diagnostic 2 stopped` | `0x42b412` |
| `0x4067ce` | `Communication stopped` | `0x42b9a2` |
| `0x406b48` | `erased!` | `0x42ba66` |
| `0x406ce8` | `uploaded!` | `0x42bc3c` |
| `0x406d4a` | `programmed!` | `0x42b19c` |

Callers outside the program worker (`0x4027ff` `SlowInit RxD: `, and three
`0` suffixes at `0x40443c`, `0x40515e`, `0x4052e7`) belong to the transport and
key helpers, not the session flow.

### Request order inside the flow (`0x4055c2..0x406aa6`)

Call sites of the request builders, in address order:

```
0x404baf -> 0x404dc4  0x31 c4   erase start        (erase tail, optional)
0x404f74 -> 0x407058  0x31 c5   erase status poll
0x40500d -> 0x404cc0  0x27 01   security seed
0x40530a -> 0x403673  0x27 02   security key
0x405f64 -> 0x404a29  0x81      adapter probe
0x406094 -> 0x406fae  0x21 b0   firmware text query
0x406594 -> 0x403b27  0x1A 80   fallback identity read
0x40660d -> 0x40717c  0x10 85   start diagnostic session (7 retries)
0x4066d0 -> 0x404be6  0x83      timing parameters
0x406743        Login Ok logged
0x4067a1 -> 0x403c1c  0x20 01   stop diagnostic session
0x4067c3 -> 0x405366  0x82 01   stop communication
0x406ad2 -> 0x404551  0x34      request download   start 0x6000, length 0xAA000
0x406c2a -> 0x4029e1  0x36      transfer data
0x406cc1 -> 0x406a27  0x37      transfer exit
```

The `31 C5` call at `0x404f74` is fed `object+0x5b`, `object+0x5f` and the word
at `object+0x63` (`0x404f5d`, `0x404f64`, `0x404f6b`), i.e. the program range and
the byte sum the prepare stage computed — `31 c5 00 60 00 0f ff ff 5b fe` for
the stock image. The label "erase status poll" above describes when it runs;
[7SM-upload-path.md](7SM-upload-path.md) decodes the frame itself.

The identity block (`0x4060ab..0x406347`) is composed **before** the session
opens: the writer reads six fields, prints `Drawing: ` … `Tester: `, and only
then starts the diagnostic session. The literal `File: ` at `0x42bc50` is logged
from `0x405c61`, i.e. before the probe, so "File:" precedes the probe outcome in
the log.

## 2. Identity field layout

Each of the six fields is built the same way:

```
push 0x18            ; destination capacity 24 bytes
push <len>           ; declared field length of this identity cell
lea  ebp, [esp+..]   ; destination
push eax             ; source cell text
call 0x426f80        ; bounded copy/convert
call 0x408062 / 0x4268b0 / 0x4053e4
```

| field | label | len pushed | block |
|---|---|---|---|
| Drawing | `0x42bc5e` | 11 | `0x406136` |
| Hardware | `0x42ba04` | 11 | `0x4060cb` |
| Software | `0x42b984` | 10 | `0x4061dd` |
| Omologation | `0x42b026` | 6 | `0x406251` |
| Serial | `0x42b14e` | 9 | `0x4062c5` |
| Tester | `0x42b160` | 6 | `0x406339` |

The "len" operand is the field width the writer copies out of its identity
cell; it is not the on-wire length of anything. Two cells in the artifact are
substituted at these sites, so the numbers are program constants, not image
data.

For display the block is handed to `0x404853` (5 stack words, `ret 0x14`), which
switches on the declared cell length:

```
mov ebx,0x18 ; cmp ebx,[esp] ; jne .. -> call 0x4265a0   (24-byte cell)
mov ebx,2    ; cmp ebx,[esp] ; jne .. -> call 0x4265f0   (2-byte cell)
mov ebx,0x19 ; cmp ebx,[esp] ; jne .. -> inline          (25-byte cell)
```

then scans (`0x426650`) and formats the row. This is a display path only; it
writes no request bytes and does not influence the selector.

## 3. The selector, restated with its consequences

`0x42f80c` has exactly three stores in the supplied image:

* `0x406007` = 1 — unconditional, before the probe result is tested at
  `0x406011`. Every startup therefore begins at selector 1.
* `0x4060a1` = 1 — the probe returned non-zero, i.e. the ECU answered `21 B0`.
* `0x4065bd` = 2 — the probe returned zero and the `1A 80` fallback did not
  match the expected identity cell (`0x408080` compare, modelled in the
  verifier).

Semantics therefore: **selector 1 = normal startup / firmware text available**,
**selector 2 = identity fallback**. `0x405168..0x4051a3` then dispatches the
seed→key arithmetic (1 → `0x402caf`, 2 → `0x403190`), so the fallback state also
picks the second key algorithm. Nothing in the artifact names a motorcycle
model for either value; do not promote "1/2" to a model claim.

## 4. Jump-table gate (re-verified here)

`0x4056c6..0x405715` is the "plain image" admission check. With
`obj+0x73 == 1` it reads the **twenty** words at image offsets `4*i`,
`i = 1..20`, through a 16-bit load (`0x4271a0` is `movzx eax, word [eax]`) and
requires every one to equal `0x1FA`; entry 0 and the high half of each dword are
not examined. A failing word logs
`This file is not a plain 7SM image!\nNo valid jump table.` (`0x42b23e`) in an
`Error` box (`0x42bd02`) and clears `obj+0x73` at `0x405706`, which is what
disables the write mode. Emulated cases in `7sm-selector-origin-results.json`:
clean table → no dialog; a wrong word at index 7 → one dialog and the flag
cleared. That behaviour is also implemented in `verify_7sm_selector_origin.py`.

Earlier wording here said the flagged path checks "only word 1" and that the
unflagged path "walks the table". Both were wrong. Twenty entries are checked,
and the flag is re-tested later, at `0x405838`: with the flag at 0 the program
jumps to `0x405a8e` and no entry of the table is read. The three emulated cases
all reach the loop because the slice begins at `0x4056c6`, past that dispatch.
The static decode and the run against the stock image are in
`verify_7sm_image_admission.py` ([report](7SM-image-admission.md)).

## 5. Limits

* The session order above is the program's logging order, not a captured
  transcript. Retries (`0x40717c` iterates up to 7 times) can repeat lines.
* Identity *cell* addresses/lengths are fixed constants in this build; the
  mapping from those cells to ECU response bytes is not established here.
* Selector→firmware-family, selector→model, and selector→real key algorithm
  agreement remain **unconfirmed** without an accepted ECU session per selector.

## 6. Subsequent session-graph analysis

[7SM-session-graph.md](7SM-session-graph.md) verifies this order as one
control flow: every step's call edge in the thread session function
(`0x405aca..0x406a24`), the `object+0x73` scheduler gate at
`0x406759..0x406771` (instruction order noted against the phrasing in
`7SM-ui-origin.md`), the scheduler's internal gates, and the two error
classes. The limits above still apply to every step it pins.
