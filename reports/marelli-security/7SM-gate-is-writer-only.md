# The 7SM admission gate is the writer's, and nobody else's

[V] `verify_7sm_gate_is_writer_only.py` →
`7sm-gate-is-writer-only-results.json`. Three archives read out of
`vendor/guzzidiag/tools/`; nothing executed, nothing transmitted.

`verify_7sm_image_admission.py` established *what* the writer checks before it
will write. This asks the complementary question, because the three 7SM tools in
the same vendor pack are peers and the answer decides who refuses a file.

## Result

| artifact | `cmp …, 0x1fa` | `IAW7SMHW` | `Boot7SM` | `plain 7SM` | `0xB0000` |
|---|---|---|---|---|---|
| `IAW7SMWriter_V0.08.exe` | 1 @ `0x4056e9` | 3 | 1 | 1 | 6 |
| `IAW7SMReader_V0.03.exe` | **0** | **0** | **0** | **0** | 6 |
| `IAW7SMEEPROMTool_V0.01.exe` | **0** | **0** | **0** | **0** | **0** |

The writer is the only one of the three that can refuse an image, and it is the
only one that carries the hardware-label literals. The reader and the EEPROM tool
contain none of the five strings in either encoding and no instruction that
mentions `0x1fa` anywhere in `.text`.

The EEPROM tool does not even work in image units: it has no `0xB0000` at all,
because EEPROM addresses are not image offsets.

## What the reader does check

Size, and only size:

```
0x40303b  cmp  ebx, 0xb0000      ; what came back
0x402f6d  push 0xb0000           ; what was asked for
0x402f90  push 0xb0000
```

So a 720,896-byte answer from the ECU is accepted as a dump without its contents
being examined. The first look inside those bytes happens at write time, in a
different program, possibly days later.

## Why that matters for this repository

Our own admission check mirrors the **writer**, because the writer is the only
tool that ever refuses anything. That means a file failing it has two very
different explanations, and they must not be collapsed:

* the read was bad — size wrong, transport error, truncated answer; or
* the read was fine and the image is genuinely not a plain 7SM image (no valid
  jump table), in which case the writer would refuse it regardless.

`verify_7sm_image_admission.py` answers the second question and the size check
answers the first, which is why the product reports them as separate facts rather
than one "not a 7SM image" verdict.

## One message, not two

An earlier note listed both `0x42b23e` and `0x42b264` as candidate message
addresses. They are the same string: `0x42b264 - 0x42b23e = 38` bytes, i.e.
nineteen UTF-16 characters — the length of `This file is not a ` — so
`plain 7SM` is simply inside it.

## Not claimed

* that a reader dump is ever wrong in practice;
* that the ECU validates anything the reader returns;
* that another reader or EEPROM-tool version gates where `0.03` and `0.01` do
  not.
