# 59M/5AM writer local file preparation and type selection

[V] Sixteen original-helper experiments; file/UI boundaries synthetic. No PE
startup, Windows/serial API, device operation or ECU programming executes.
Artifact **IAW5xWriter_V0.24.exe**, SHA256
`77207c5ad99454791718897b5554c4ba2db32bb40227d8854b41ce2725d1df16`.
Source/member/section provenance: `expanded-provenance.json`. Exact supporting
instructions: `IAW5xWriter_V0.24-file-preparation-excerpts.txt`.

## Original entry and file-size gates

[V] Entry **405970 ret4** takes one object pointer. It opens the file named by
object+4 via **415dd0** and reads its 64-bit size via **415e90** (low in EAX,
high in EDX). The high word is sign-extended (`cdq` in callers) and compared
as signed, so a negative high word skips both the type2 gate and the size
dialog (see below).

- Both words zero AND low==**0x40000** sets type1 (object+6b=1) — the
  **IAW59M-size** path.
- low==**0x50000** (327680) AND high==**0** sets type2 (object+6b=2) — the
  **IAW5AM-size** path.
- Anything else is rejected silently **without a dialog** when low<0x50000
  with high==0 or high<0 (object+6b stays0); it reaches the
  **"Your file is larger than expected (327680) !!!"** dialog at **405a7a**
  when high>0, or when high==0 and low>0x50000 with low!=0x50000. The dialog
  is answered by whatever the user clicks; the IDYES-equivalent return value6
  admits the file as **type2 with a forced 0x50000-byte read** (the admit code
  at405af1..405b09 overwrites [esp+0xc/0x10] with 0x50000/0 and sets
  object+6b=2); any other answer leaves type0.
- Type0 reaches epilogue **405fbd..405fd7**: logs 'This file is to small !!!'
  (wide string at0x42945c, caption 'Info' at0x429408) via original
  **0x40aa43** and returns0. In particular a 0x40001-byte file — *larger*
  than a 59M image — is silently reported as "too small" by this artifact;
  that is the original behavior, not an accident of the harness.

[V] **415ee0** then reads exactly [esp+0xc] bytes into the buffer at
object+49. Short (0x3ffff/0x4ffff) or negative (-1) signed read counts are
compared 64-bit against the expected size at405b3b..405b50; on mismatch the
routine returns0 with type already set and no field writes.

## Type1 (IAW59M-size) path

[V] The original computes the byte sum over source[0x4000..0x3ffff] at
405c1b..405c51 and stores it as a WORD at object+5d, logging '59M' (wide
string at0x429066) via **407eb6**. It writes the marker bytes
`23 33 fa ff 80 eb 26 a8` at source+0x3ff8..0x3fff and `ff ff ff ff` at
source+0x3ff8e..0x3ff91 via original byte setter **425510**, sets
object+4d=0x3ff8, object+55=0x4000, object+59=0x3ffff, and
object+51 = file_size - 0x3ff8 (**0x3c008** for a 0x40000-byte file).
Original encoder **4027cf** is then called with (source+0x3ff8, 0x3c008) and
executes unmodified, using original byte getter **425500**, byte setter
**425510** and rotate helper **405ff0**.

## Type2 (IAW5AM-size) path

[V] Type2 lives at405dcf..405f4f. It logs '5AM' (wide string at0x4296ae) via
407eb6, computes the byte sum over source[0x4000..0x4fffd] at405e01..405e35,
stores it as a WORD at object+5d, and sets the same field layout with
object+59=**0x4ffff** and object+51 = 0x50000 - 0x3ff8 = **0x4c008**. The
marker bytes are **`c2 07 16 33 6f eb b0 1d`** at source+0x3ff8..0x3fff —
different from the type1 marker — and there is **no ff-marker write at
0x3ff8e**. Original encoder **402afb** is called with (source+0x3ff8,
0x4c008) and executes unmodified.

[V] Before the marker/sum stages, the type2 branch additionally requires a
**21-word jump table** at source+0x00..0x50, stride4 (word indices 0..0x14;
the loop at405b6e..405bbb exits only when the index exceeds 0x14): every word
must equal **0x00fa**. Any mismatch logs
'This file is not a plain 5AM image!\nNo valid jump table.'
(wide string at0x42937c, caption 'Error' at0x429abe) via original
**0x40aa43** and clears object+6b to0, after which the epilogue returns0 with
no field writes. This is an original artifact requirement; the 20 words a
shallow reading of the loop suggests is off by one.

## Dialog ("Proceed anyway?") cases

[V] A file whose size is larger than 0x50000 (or high word nonzero) reaches
the size dialog. With the dialog answer emulated at the branch point after
the original call site (405aea, the instruction the original call returns to):
answer 6 admits the file as type2 (forced 0x50000 read) and answer anything
else leaves type0 and shows 'This file is to small !!!'. The 59M- and
5AM-accepted fixtures both pass through unmodified original admit code and
the same 21-word jump-table check. A dialog-admitted file without the jump
table is rejected with the 5AM image error exactly as a plain type2 file is.

## Verified cases (16)

Type1-size: pattern, all_zero, all_ff → result1, encoder4027cf, fields
(0x3ff8, 0x3c008, 0x4000, 0x3ffff, byte-sum WORD), marker/ff writes observed
pre-encoder.
Failures (result0, no field writes, no encoder call, handle closed):
open_failure (type untouched 0xdddddddd), wrong_size (0x40001-byte; silent
type0 + 'too small' message), high_size_word (high=1; dialog answered non-6),
short_read (type stays1), negative_read (type stays1).
Type2-size: type2_pattern (jump table present; result1, encoder402afb,
fields 0x3ff8/0x4c008/0x4000/0x4ffff, marker c2..b0..1d), type2_all_zero,
type2_all_ff, type2_marker_fail (word index20 mismatch), type2_short_read
(type stays2) → result0.
Dialog: wrong_size_dialog_yes (0x60000-byte file, dialog answer 6 → admitted
as type2, encoder402afb, fields as type2), wrong_size_dialog_yes_bad_marker
(admitted but no jump table → 0x42937c message, type0, result0),
wrong_size_dialog_no (dialog answered non-6 → type0, 'too small', result0).

## Explicit bypasses

The UI string-build/dialog preamble at **0x405a7a..0x405aea** is never
executed; instead the emulated dialog answer is written to EAX at the branch
point **0x405aea** (the branch after the original 0x40aa12 call site), so the
decision code itself (`cmp ebx,0x6; jne`) and the admit path (405af1..405b09)
are original. The checksum-format log span **0x405f51..0x405fb4** is skipped
with ESP preserved. All other callees (file open/size/read/close, allocator,
logging, byte get/set, both encoders, rotate) execute originally. Stubs are
only runtime **426410, 408028**, imported/runtime file APIs **415dd0, 415e90,
415ee0, 415a00, 407eb6, 40aa43, 426470** — never ECU or OS operations.

## What this does not establish

Marker bytes, jump table and field values are exact original writes for the
tested synthetic inputs only. They do not prove real-world file origins,
that 0x50000 is the only admissible size, or any physical flash geometry.
The IAW5SM model-name literal (0x4294ee) exists, but the file-preparation
type field (object+6b) is only ever written as 0, 1 or 2 in this artifact —
the SM identity branch requires type3, which no code path in the image can
select. Outer callback/connection closure and the identity-compare chain's
relation to the ECU-reported bytes remain open (see `59m-identity-conversion.md`).
Synthetic inputs are not ECU confirmation.

```
python verify_59m_file_preparation.py /path/to/GuzziOnBoard
```

Saved evidence: `59m-file-preparation-results.json` with per-case result,
read counts, closes, selected type, fields, encoder calls, dialog answers,
messages and output SHA256.
