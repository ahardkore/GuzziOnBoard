# The 7SM prepare stage, and the encoding we already own

[V] `verify_7sm_upload_path.py` → `7sm-upload-path-results.json`. Static decode
of `IAW7SMWriter V0.08` plus emulation of the real routines over the stock
Tuono image. No ECU, adapter, capture, serial port or transmission is involved.

Every earlier 7SM note in this tree describes a piece: the gate, the label, the
checksum, the `31 C5` frame. This is the stage that joins them, because the one
routine at **`0x4055c2`** does all of it, in an order that matters.

## 1. What "prepare the file" actually is

`0x4055c2` is called once from `0x401f47` and returns 1 on success (`0x405a87`).
Its file I/O is exactly four calls, in this order:

| address | call | what it is |
|---|---|---|
| `0x405612` | `0x417300` | open `object+4` (the file name) |
| `0x405646` | `0x417430` | ask the size |
| `0x40567f` | `0x417480` | read into `object+0x4f` |
| `0x405aa5` | `0x416f30` | close |

Nothing else in `0x416xxx`/`0x417xxx` is called: no seek, no write, no rename.
**The writer never writes the prepared file back to disk.** It stamps the
checksum and encodes the region in memory and then transmits — so a checksum
"repair" is something this tool does to a buffer, not to your file.

The write-mode flag `object+0x73` is written three times: cleared at `0x40562a`,
set to 1 at `0x405659` — only after the bytes read match the size at
`0x405666..0x4056a6` — and cleared again at `0x405706` if the plain-image gate
fails.

## 2. The order, and why the order is the point

```
0x4056c6  twenty-entry gate          (7SM-image-admission.md)
0x405715  hardware label             (primary: 11 chars at "IAW7SMHW")
0x405886  checksum
0x4059a9  byte sum over 0x6000..0xAFFFF   -> object+0x63
0x4059ed  range 0x6000..0xAFFFF           -> object+0x5b / object+0x5f
0x405a1e  encode 0x403d93(image+0x6000, 0xAA000)
```

**A zero checksum field is left alone.** `0x408040` is `mov eax,[eax]; ret`, and
`je 0x4059a9` at `0x40589e` skips the whole checksum block when the dword at
`0x8FF9A` is zero. A file with no checksum is not given one.

**The byte sum runs after the checksum is stamped, and covers it.** The
checksum words at `0x8FF9A` sit inside `0x6000..0xAFFFF`, so the two values are
not independent: change the checksum and the byte sum changes with it. Running
the real code on the stock image gives

| value | address | stock image |
|---|---|---|
| word sum − 1, stored | `0x8FF9A` | `0x8B00` |
| its complement | `0x8FF9C` | `0x74FF` |
| byte sum over the region, held | `object+0x63` | `0x5BFE` |
| word sum, held | `object+0x65` | `0x8B00` |
| range | `object+0x5b` / `0x5f` | `0x6000` / `0xAFFFF` |

Control on the same image with the checksum dword zeroed: both words stay
`0x0000` (the block is skipped) and the byte sum drops to `0x5A00` — exactly the
`0x1FE` those four bytes contributed.

## 3. Where the range and the sum go

Two builders read the fields the prepare stage fills:

```
0x404ba1 / 0x404ba8   push object+0x5f / object+0x5b   -> 0x31 C4 erase
0x404f5d / 0x404f64   push object+0x5f / object+0x5b   -> 0x31 C5
0x404f6b              movzx eax, word [object+0x63]    -> the third argument
```

The `31 C5` builder (`0x407058`) writes the frame into the global at `0x42f8d0`:

```
+0c  31
+0d  c5
+0e  start, three bytes big-endian     (0x6000  -> 00 60 00)
+11  end, three bytes big-endian       (0xAFFFF -> 0f ff ff)
+14  byte sum, two bytes big-endian    (0x5BFE  -> 5b fe)
```

payload length `0x0a` at `0x4070fb`, so on the stock image the frame is

```
31 c5 00 60 00 0f ff ff 5b fe
```

`7SM-session-order.md` §1 lists this call as "erase status poll". That is a
description of when it runs, not of what it carries: three of its eight payload
bytes are the byte sum of the region about to be programmed. Whether the ECU
treats `31 C5` as a routine id is not established here.

## 4. The encoding: already in the product

`0x403d93` walks the region and applies, for each byte, the constant, rotate and
invert selected by `offset & 7`:

| `offset & 7` | operation |
|---|---|
| 0 | `ror8(x + 0x88, 1) ^ 0xFF` |
| 1 | `ror8(x + 0xC7, 1)` |
| 2 | `ror8(x + 0x26, 3) ^ 0xFF` |
| 3 | `ror8(x + 0xA5, 5) ^ 0xFF` |
| 4 | `ror8(x + 0x6C, 2)` |
| 5 | `ror8(x + 0xEB, 6)` |
| 6 | `ror8(x + 0x0A, 6) ^ 0xFF` |
| 7 | `ror8(0x66 - x, 4)` |

That is `iaw5am_encode_byte`, which this repository has shipped since the 5AM
work, with no knowledge of this binary. Emulating `0x403d93` over the stock
image's `0x6000..0xAFFFF` and comparing against
`guzzionboard.firmware.iaw5am_encode` on the same bytes gives **696,320 of
696,320 bytes equal** (`0xAA000`, SHA256 of the encoded region
`c679648b…d567d6b4`).

So the index is `offset & 7` across the whole region, not per 16-byte block, and
7SM needs no new transform — only its own region:

```python
iaw7sm_program_sum(image)   # 0x5BFE on the stock read, the 31 C5 third field
iaw7sm_upload_region(image) # iaw5am_encode(image[0x6000:0xB0000])
```

Both are now in `guzzionboard/firmware.py` and pinned by tests on the stock
image as well as on synthetic data.

## 5. What this completes, and what it does not

With this, the file half of 7SM is closed end to end: an image can be admitted
or refused with the writer's own rule, labelled with the writer's own label,
checksummed with the writer's own arithmetic, summed and encoded exactly as the
writer encodes it, and the frame that carries the sum can be rebuilt offline.

Not claimed: that any ECU accepts the frame or the encoding; that `31 C5` is a
routine id rather than a log label; that other 7SM hardware families program
`0x6000..0xAFFFF`; and anything about the image's provenance.
