# The 7SM label finder, the buffer, and a dialog that can never appear

[V] `verify_7sm_finder_and_bounds.py` → `7sm-finder-and-bounds-results.json`.
Static decode plus the stock image in the working tree; no ECU, adapter, serial
port or transmission.

Three loose ends from `7SM-image-admission.md` and `7SM-upload-path.md` are
decided here, and one of them is a dead message that the tool's own UI text has
been advertising.

## 1. `0x404853` returns a byte pointer — so the "+8" is eight bytes

The helper behind both hardware-label branches converts its needle and then
walks the image one **byte** at a time:

| address | what it does |
|---|---|
| `0x40485c`–`0x404863` | convert the needle (`0x408000`) |
| `0x40486c`–`0x4048ad` | mode dispatch: `0x18` → `0x4265a0`, `2` → `0x4265f0`, `0x19` → pointer as-is |
| `0x4048c4`–`0x4048cc` | cursor = `image + start`; bound = `image + end` |
| `0x4048f7` | bound -= needle length |
| `0x404909`–`0x40491c` | test the position with `0x427120`, which is `CompareMem`: a dword loop then a byte tail, 1 on equality |
| `0x404923` | on a match, store the cursor at `[esp+4]` |
| `0x40492d` | otherwise `inc ebx` and loop |
| `0x404934` / `0x404948` | return `[esp+4]`; `ret 0x14` |

So the return is a pointer into the image (or the zero pushed on entry), and the
fallback's `add ebx, 8` is eight **bytes** past the marker. In the stock image
that is exact arithmetic, not a coincidence: `Boot7SM` is seven bytes at
`0x5FEF`, one separator follows, and bytes 8–9 are `64`:

```
0x5FEF  B o o t 7 S M   6 4 M z   r 0 2
        +0      +7  +8 +9
```

The admission report listed this as unresolved; it is resolved. The needle is
converted by a *mode* argument, not by a length dispatch — the "length 0x18 /
2 / 0x19" reading in an earlier note was the mode selector.

## 2. `0xB0000` is an allocation, not a validation

`0x40112d push 0xb0000` → `0x401132 call 0x426e10` (`GetMem`) → the pointer is
stored into `object+0x4f` of the global at `0x42f82c`. If the allocation fails
the tool shows **"Was not able to allocate memory!"** (`0x42bacc`) in an `Error`
box.

The file itself is never measured against that size. Prepare reads with the
file's own size as the count and compares the byte count to the size
(`0x40568f`, `0x405699`). A file smaller than `0xB0000` therefore passes that
comparison — and the checksum block then touches `0x8FF9A` in whatever the rest
of the freshly allocated buffer contains. This is why our own helpers refuse
anything that is not exactly `0xB0000`
(`iaw7sm_upload_region` raises `FirmwareError`; `repair_marelli_7sm` raises
`ValueError`): the writer will not do it for us.

## 3. "This file is to small !!!" is dead code

The string at `0x42b5dc` ("to small", sic) sits in an `Info` box (`0x42b588`) at
`0x405a90`. The only reference to `0x405a90` in the entire code section is:

```
0x405659  mov dword ptr [ebp + 0x73], 1      ; write mode on
0x405660  mov ebp, dword ptr [esp + 0x30]
0x405664  mov ebx, dword ptr [ebp + 0x73]    ; == 1
0x405667  and ebx, ebx
0x405669  je  0x405a90                        ; never taken
```

There is no store to `object+0x73` between the write and the test, so the branch
cannot be taken in this build. What actually happens on a short read is the
silent path: `0x4056a6 je 0x405a8e` closes the file and returns with the result
declared 0 — no dialog. A user with a truncated file sees a failed prepare with
no explanation, and the explanatory string is present but unreachable.

## 4. The `0x34` arguments agree with the encoded region

```
0x406abf  push 0xaa000
0x406ac4  push 1
0x406ac9  push 0x6000
0x406ad2  call 0x404551        ; request download
```

So RequestDownload is `(object, start = 0x6000, flag = 1, length = 0xAA000)`,
and `0x6000 + 0xAA000 = 0xB0000` — the same 696,320 bytes
`iaw7sm_upload_region()` encodes. The `[0x6000, 0xB0000)` notation that
`7SM-session-order.md` used is the same span, but the writer passes a start and
a **length**, not a start and an end. The emitted bytes —
`34 00 60 00 01 0A A0 00` — are already recorded in
[FOLLOWUP.md](FOLLOWUP.md) §"Request-visible memory geometry"; this verifier
pins the arguments that produce them and adds nothing to that frame's meaning.

## What is not claimed

* what the constant `1` in the `0x34` frame means to the ECU;
* that a short file would be accepted by the ECU, as opposed to silently
  prepared by this tool;
* that the dead dialog was reachable in an older writer build;
* that other 7SM hardware families program `0x6000..0xAFFFF`.
