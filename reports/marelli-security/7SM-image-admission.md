# What makes a 7SM image writable, and where its hardware label comes from

[V] `verify_7sm_image_admission.py` → `7sm-image-admission-results.json`. Static
decode of `IAW7SMWriter V0.08` plus arithmetic over the stock image in the
working tree. No ECU, adapter, capture or serial port is involved, and nothing is
transmitted.

Two decisions happen in the writer before it will stamp a checksum: whether the
file is a plain 7SM image at all, and which hardware family it is. Both are read
out below, and both are then run against
`guzzionboard/xdfs/moto_guzzi/hw310-6404DB51-2016Tuono-stock.bin`.

## 1. The plain-image gate

`0x4056c6..0x405715`, reached with `object+0x73 == 1` (the write-mode flag). It
walks the image's jump table from index 1 to `0x14` inclusive — **twenty**
entries — under `0x4056c6  mov eax, 0x14 / cmp eax, [esp+8] / jl 0x405715`:

| step | address | operation |
|---|---|---|
| entry address | `0x4056d5`–`0x4056df` | `ebx = [object+0x4f]` (image base), `edi = index`, `shl edi,2`, `add ebx,edi` |
| read | `0x4056e2` → `0x4271a0` | `mov eax,[esp+4]; movzx eax, word [eax]; ret 4` — a **16-bit** load |
| compare | `0x4056e9` | `cmp ebx, 0x1fa` |
| pass | `0x40570f` | `inc [esp+8]`, loop |
| fail | `0x4056f1` | message `0x42b23e`, `Error` box `0x42bd02`, then `[object+0x73] = 0` at `0x405706` |

The failure text is *"This file is not a plain 7SM image! No valid jump table."*
Clearing the flag is what disables the write mode, so the gate is the single
place where the tool decides a file is a candidate at all.

Note what is **not** checked: entry 0 (offset 0), and the dword at each entry
only has to match in its **low 16 bits** — the high half is unconstrained.

### Against the stock image

| word at offset | value |
|---|---|
| `0x0` | `0x00FA` — not consulted |
| `0x4` … `0x50` | `0x01FA` — all twenty entries pass |

Control, on the real image: writing `0x1FB` over the word at `0x1C` (index 7)
makes the same twenty-word predicate fail, so "the gate passes" is not something
a constant-returning check could have produced.

This corrects `7SM-session-order.md` §4, which said the flagged path checks
"only word 1" and that the unflagged path "walks the table". Twenty entries are
checked, and the flag itself is tested later, at `0x405838`: with the flag at 0
the program jumps to `0x405a8e` and no entry is ever read.

## 2. The hardware label

`object+0x77` receives the hardware string. Two branches write it, and the stock
image takes the first.

**Primary** (`0x405715..0x405793`):

```
push 0x18 / push 0x8ffff / push 0x8ff60      ; window in the image
push [object+0x4f]                            ; image base
push 0x42b692                                 ; "IAW7SMHW"
call 0x404853                                 ; length-dispatched search
test result -> je 0x405793                    ; nothing found: use the fallback
...
push 0xb / push 0x18 / push <result>          ; copy 11 chars, capacity 0x18
call 0x426f80
...
lea eax, [ebp+0x77] / call 0x427e20           ; store the string
```

So the label is simply the eleven characters of the identification block that
begin with `IAW7SMHW`. In the stock image that block is at `0x8FFA2`:

| offset | bytes |
|---|---|
| `0x8FFA2` | `IAW7SMHW310` + spaces, `00` |

Eleven characters, and they are `IAW7SMHW310` — the HW310 the sticker says, and
the same eleven bytes `7SM-stock-checksum.md` records in the identification
block. The writer is not guessing the family from the file name; it reads the
family out of the file.

**Fallback** (`0x405793..0x405834`, only when the primary search fails): search
`0x5FE0..0x5FFF` for `Boot7SM` (`0x42b4d0`) and copy the **two characters eight
positions past the marker** (`mov ebx,[esp+0x2c]; add ebx, 8; push 2 / push 0x18;
call 0x426f80`), then compare them with `50` (`0x42b4fc`) and `64`
(`0x42b68c`), assigning `IAW7SMHW1xx` (`0x42b474`) or `IAW7SMHW3xx`
(`0x42bd72`). Both assignment strings are eleven characters, matching the
primary copy width.

The offset is not arbitrary: the marker is seven characters and one separator
follows it, so eight positions past `Boot7SM` is exactly where `64` sits in
`Boot7SM 64Mz`. The same character in the stock image is `6`, verified both as a
byte offset and as a character offset.

The polarity is decodable rather than guessed: `0x408080` ends in
`mov eax,1 / test eax,eax / ret` on the equal path and `xor eax,eax / test /
ret` on the unequal path, so the `je` after each call is taken when the strings
*differ* — "50" really does select `IAW7SMHW1xx`.

The stock image contains that fallback data — `MM Boot7SM 64Mz r02` at `0x5FE0`,
with `64` the only token there that matches either comparator — but it is not
consulted, because the primary search succeeds.

## 3. What this means for a 7SM session

* A file can be rejected locally, with the tool's own reason, before anything is
  offered to an ECU. `verify_7sm_image_admission.py` implements the same
  twenty-word predicate, so the app can say "not a plain 7SM image" with the
  same evidence the writer uses.
* The hardware family is an **image** property here, readable offline from
  `0x8FF60..0x8FFFF`. That is a third answer to "which hardware is this"
  alongside the `21 b0` reply and the sticker, and it is the one the writer
  itself trusts for its label.
* Neither of these is a checksum statement. They decide *whether* the checksum
  block runs and *what the file is called*, not what value is correct.

## What this does not say

* ~~whether `0x404853` returns a byte pointer or a character pointer.~~
  **Resolved:** it is a byte pointer (`ret 0x14`, cursor incremented with `inc`),
  so the fallback's `+8` is eight bytes — see
  [7SM-finder-and-bounds.md](7SM-finder-and-bounds.md);
* what a label other than `IAW7SMHW3xx` selects downstream, which would need a
  second image with a different label;
* that every 7SM image carries both blocks — one HW310 stock read is one family;
* anything about ECU acceptance, provenance, or redistribution rights.
