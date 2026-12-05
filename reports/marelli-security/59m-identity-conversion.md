# 59M/5AM writer ECU identity conversion (static recovery)

[V] Static instruction evidence only. No PE startup, Windows/serial API or
device operation executes. Artifact **IAW5xWriter_V0.24.exe**, SHA256
`77207c5ad99454791718897b5554c4ba2db32bb40227d8854b41ce2725d1df16`.
Instruction evidence: `IAW5xWriter_V0.24-identity-conversion-excerpts.txt`.

## The model-name literals and their only code references

Wide (UTF-16LE) string literals in the image:

| Literal | Address | Only code references |
|---|---|---|
| `IAW59M` | 0x4298fe | compare block at **0x40396f..0x40399b** |
| `IAW5AM` | 0x4292ea | compare block at **0x40399d..0x4039c9** |
| `IAW5SM` | 0x4294ee | compare block at **0x4039cb..0x4039f7** |

A full-image scan finds the literals referenced nowhere else — the combo box
is populated by PureBasic runtime code that reads these addresses as ordinary
data; no other code compares against them.

## The identity string under comparison

In the outer callback (entry 0x40335a) the object's four identity bytes at
object+0x41..0x44 are hex-converted to a wide string via original
**0x424e80** (self-contained 64-bit hex formatter: 0x4072b0 shift helper,
output allocated through the TLS runtime at 0x4265d0, TLS pointer
ds:0x42b86c, runtime import ds:0x42bef8 — that runtime is not executed or
emulated here). Pieces are assembled via
**0x4253a0** (substring/right-copy), separators pushed from wide format
literals at 0x429072 and 0x42906e, joined via **0x426270/426370/426340**
(runtime wide-string append/counter helpers, same TLS). The completed wide
string is at `[esp]` when the compare chain starts at **0x403974**. This is
the same family of builders that produces the 'Omologation: ' line
(0x429022) at **0x403442** (object+0x73) and the 'Tester: ' line
(0x4290e0) at **0x4033e2**.

## The compare chain and the file-type gate

Each block does, in order:

1. `mov ecx,[esp]`; `call 0x407040` (runtime string-length helper, TLS —
   not executed here), `add ecx,eax` chaining to the end of the string;
2. `call 0x407070` (**fully self-contained** wide-string equality:
   verified no calls, default object 0x429af0 when either pointer is0,
   returns1 and clears ZF on equality (via `test eax,eax` before `ret`));
3. on **not equal** (ZF=1) the `je` skips the block to the next literal;
4. on **equal** the block reads object+0x6b (the file-size-derived type from
   file preparation) and **clears `[esp+0x2c]` unless it matches** the
   required value — `IAW59M` → type1, `IAW5AM` → type2, `IAW5SM` → type3.

The chain's blocks then fall through to **0x4039f7**.

## The IAW5SM branch is unreachable in this artifact

A full-image scan of every store to `+0x6b]` addressing (all encodings:
`c7 45 6b NN 00 00 00`, `66 c7 ...`, `c6 ...`) finds exactly five stores —
0x4059ce (0), 0x405a10 (1), 0x405a6e (2, dialog-ineligible), 0x405b05 (2,
dialog admit), 0x405bae (0) — all inside file preparation.
**No store of 3 exists anywhere in the image.** Therefore:

- the `IAW5SM` identity branch (requires object+6b==3) can never be satisfied;
- the SM model name, though present in the string table, cannot pass the
  identity gate of this build, regardless of file size;
- the type field can only ever express "not selected / 59M-size / 5AM-size";
  there is no SM-size admitted type in this writer.

## The wrong-ECU-type UI path is governed by a different slot

At **0x4039fc** the branch reads **[esp+0x28]** — a prior helper-result
slot set at **0x40352d** and **0x403547** (results of the pre-erase
polling loops built on 0x402e7d and 0x4051c6, 300-unit Sleep wrapper
**0x414235** and millisecond-clock wrapper **0x414256**) — **not** the
compare chain's `[esp+0x2c]`:

- `[esp+0x28]!=0` (helpers succeeded): `je 0x403b09` — the wrong-type log is
  skipped and the session helper **0x4044eb** is called.
- `[esp+0x28]==0` (helpers failed): the code at **0x403a14** logs
  'File is for an other ECU type!' (wide string at0x42930a, object+0x73/0x77
  info line) and stores **4** at object+0x7b; when object+0x7f==**7** it
  builds a diagnostic frame `82 f1 01 00 f1 ..` at **0x403a9d..0x403af4** and
  calls parser **0x404c25** directly, then jumps to the common tail
  **0x404060**; otherwise it stores0 at object+0x7b and rejoins at 0x403b09.

## Compare-outcome flag has no established successor influence

Between the compare chain's clear-stores at **0x403993**, **0x4039c1** and
**0x4039ef** and the next occurrence of `[esp+0x2c]` (the write at
**0x403d24** of the download/block scheduler results, with a twin at
**0x403d41**) there is no occurrence of `[esp+0x2c]` in the instruction
stream of this function. The first post-overwrite reads of `[esp+0x2c]` are
the logging flushes at **0x403f68**, **0x404060** (push for 0x426470
free) and **0x40411b** — i.e., the free pointer for the UI line, not the
compare gate outcome. A depth-absolute slot analysis across every intervening
branch is not claimed; what is established is: **the branch at 0x403a0e, the
wrong-type log and the common tail do not consume the compare chain's
`[esp+0x2c]` store before it is overwritten by scheduler results.** The
compare chain's clear-stores behave as dead stores along all traced edges
from the compare to those later points. A formal frame-depth audit of every
edge is future work, not claimed.

## What this report does NOT establish

- The TLS runtime contract of 0x407040, 0x4265d0 or 0x426670; those helpers
  are characterized only by their disassembled prologues.
- The precise provenance and meaning of object+0x41..0x44 (the ECU-reported
  bytes they hold) and of the `0x82 f1 ..` diagnostic frame; no accepted
  communication is implied.
- Any physical ECU model, baud rate, sector map, stock-read confirmation or
  flash applicability.
- That the equality `identity == 'IAWxxxx'` can ever hold at runtime: no
  reachable input to the string builder is shown here to produce those
  literals; the compare is consistent with a vestigial cross-build check.

## Related 15x label finding

The IAW15xWriter_V0.27.exe (SHA256
`69efcb0fd137931e660fd378a3c568a2cf668b14a9af6521c274ed13f521c022`)
contains **no** `15P` literal and no model-compare chain. It derives a
variant **label** ('15M' at0x42735a / '15RC' at0x42775e) from the **file
scan**: the first byte≠0xff in1000..3fff (aligned 0xff80) is stored at
object+0xc and logs '15RC' via **0x405eb0** at **0x403817..0x403833**;
no hit logs '15M' at **0x403854..0x40386b** (object+0xc=0x4000).
0x405eb0 is a PureBasic gadget-list handler (global list at ds:0x42cad8,
per-entry stride0x24, type==2 entries freed via import ds:0x42a038 and
0x41f28b) — a UI bookkeeping call, **not** a protocol encoder; its runtime is
not executed. The label does not alter any command byte, address or checksum;
the scan result only parameterizes object+0xc, which feeds the checksum
lower-bound loop (already recovered). No `15P` evidence exists in this
artifact.
