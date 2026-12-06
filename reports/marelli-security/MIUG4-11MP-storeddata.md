# MIU G4 and 11MP: what the stored-data reader actually does

[V] `verify_miug4_storeddata_path.py` → `miug4-storeddata-path-results.json`.
Static only, `GuzziCanDiag_V0.02.exe` (SHA256 pinned in the verifier). Nothing
is sent to an ECU and no file is opened.

> **Correction (second revision).** The first revision of this document
> attributed the `_11MP_StoredData.bin` reader to `0x46cf9c`, and reported the
> G4 count request as `31 03 02 24` with the count at `+0x1f`. Both were wrong.
> The filename belongs to `0x46d09a`; G4's count request is `31 01 02 24` and
> its count is at `+0x1e`. The errors and why they were plausible are recorded
> at the end, because they are easy to re-derive.

## Why this matters

`COVERAGE.md` lists MIU G4 and 11MP as **P3, geometry only**, memory column
"**Unrecovered**". The single artifact-side lead was that GuzziCanDiag contains
the literals `_MIUG4_StoredData.bin` and `_11MP_StoredData.bin`.

The result is not "still unknown". It is that **no builder anywhere in this
program can put an address on the wire**, so there is no window in it to
recover. The geometry obligation therefore does not transfer to "read the
binary harder"; it transfers to an authorized capture or a memory-service
definition.

## The readers

| | MIU G4 | 11MP count step | 11MP record loop |
|---|---|---|---|
| function | `0x4825aa` (`ret 4` @ `0x4827e3`) | `0x46cf9c` (`ret 4` @ `0x46d097`) | `0x46d09a` (`ret 4` @ `0x46d2aa`) |
| entry | dispatcher case 7 `0x47b263` | dispatcher case 9 `0x47b29b` | **callback**, `[ebp+0x18]` set at `0x485845`, invoked `call [ecx+0x18]` @ `0x4092d9` |
| request | `31 01 02 24` (4 B) | `22 10 37` (3 B) | — |
| count | response byte `+0x1e` | BE16(`+0x1d`<<8 \| `+0x1e`), rejects ≤−1 and `0xffff`, kept at object `+0x10` | response byte `+0x1d` |
| per index | `31 03 02 24 <index>` (5 B) | — | `33 24 <index>` (3 B) |
| index byte | `0x482706` (`+0x10`) | — | `0x46d1df` (`+0xe`) |
| payload | `[+0x20 .. +0x20+len-3)` | — | `[+0x1c+2 .. +0x1c+2+len-2)` |
| skip | byte `+0x1f` == `0xaa` → record dropped | — | — |
| file literal | `0x4558fa` → `0x482689` | none | `0x455946` → `0x46d16e` |

The count step and the record loop read the count from **different offsets of
the same response** — a word in one, a byte in the other. That is odd enough to
be worth stating plainly: it is what the code does, and it is not silently
reconciled here.

## The census that carries the weight

The claim "no address window" does not rest on inspecting two functions. Across
`.text` and `.code`, 245 basic blocks end in the submit primitive `0x47d42f`
having first done `lea ebp, [0x467e90]`. For every one of them:

- every store into the frame is a **single byte**;
- the deepest offset touched by any builder is **`+0x10`**;
- four builders take that byte from a register (`al`) rather than an immediate
  — all four are one-byte subfunction/index fields (`0x46d1c6`, `0x479cc6`,
  `0x4826e1`, `0x486397`);
- the frame base is loaded into **`ebp` and nothing else** (545 of 545 loads);
- the frame base is **never pushed as a call argument** (0 occurrences).

A KWP memory read (`23`, `34`) needs a 4-byte address in the frame. There is no
16- or 32-bit store into a frame anywhere, and no memcpy of a frame. So the
shape an address-bearing service requires does not occur in this binary.

**Those numbers are now reproduced by a verifier** (`verify_miug4_frame_census.py`,
66th) rather than trusted from this paragraph: 245 builder blocks, 545 frame-base
loads all into `ebp`, 0 pushes of the frame base, 684 stores into frame offsets
and every one of them a single byte, deepest offset `+0x10`, and exactly four
register-sourced bytes at the four block origins named above. Two things had to be
got right, and both were wrong on the first attempt -- which is the reason this is
worth writing down:

1. The builders live in a **separate `.code` section at `0x46a000`**, not in
   `.text`. A sweep of `.text` alone finds no `lea ebp,[0x467e90]` at all and
   looks like a refutation. Two sections must be scanned.
2. A block must run from its **own** first `lea` to its own submit. `ebp` is
   re-loaded 545 times across 245 blocks, so scanning back from a store finds a
   reload and attributes the store to `0x479cdd` instead of `0x479cc6`. The
   addresses in the list above are block starts, which is the right definition
   and the one the verifier uses.

What is **not** excluded: a frame byte could in principle encode an address a few
bits at a time. What the census rules out is the ordinary 4-byte store, which is
what every KWP read in these tools uses.

## Two things a linear sweep gets wrong

Both are recorded because the wrong versions are plausible.

1. **Running the 11MP sweep past `0x46d097` invents a request.** The next
   function begins at `0x46d09a` and builds its own `31 24` two-byte frame. A
   sweep that ignores the `ret 4` boundary folds that in and reports the 11MP
   path as sending `31 24`, which it does not. `31 24` is exactly the shape of
   a KWP service/subfunction pair, so the mistake looks right.
2. **The function holding a filename may only be the count step.** `0x46cf9c`
   computes the count and formats a display string; it never touches the file.
   The write lives 500 bytes later in a *separate* function that is reached as a
   callback, not by a `call` — so a call-graph walk from the dispatcher never
   reaches it, and reading only the dispatcher's target produces a
   confident, wrong attribution of the filename.

## The `imul 0xc8` that is not a stride

`0x46d01d..0x46d039` computes `count * 0xc8` then divides by `0xa`, storing the
quotient at object `+0x2c`. `0xc8` is **200 decimal**, the divisor is the float
`10.0` at `0x456694`, and the result is consumed by the float formatter at
`0x46d051..0x46d061` (`fild`, `fdiv`, `fstp`) then a timestamped
`_%yyyy%mm%dd_%hh%ii%ss` string. A census of `imul` constants reads this as
200-byte record geometry; the surrounding code does not support that. No width
or stride is claimed anywhere in this document.

`0x40c100` is **`CreateFileW`** with `GENERIC_READ|GENERIC_WRITE`,
`CREATE_ALWAYS` — the stored-data paths **overwrite** their target file — with a
`GENERIC_WRITE`-only + `OPEN_EXISTING` retry if the first open fails. (An
earlier revision said `CreateFileA`; the import table says `W`, which is what
makes the UTF-16 filename literal coherent. It also said the retry was
read-only, which was a sign-bit slip: `0x40000000` is `GENERIC_WRITE`.)
It returns a pointer to a 0x18-byte **stream object**, not a raw handle.

`0x4212a0` is a **buffered write helper**: it dispatches on the count into
1-, 2-, 3-byte and bulk paths, decrements the remaining-buffer counter at
object`+0xc` by the count, flushes through `WriteFile` when a request does not
fit, and repositions with `SetFilePointer(handle, -buffered, NULL,
FILE_CURRENT)` at `0x4212da`. (This function was mislabelled three times —
"buffered writer", then "seek/truncate", then doubted entirely — all from
reading fragments of it.)

`0x40c200` is **`(key, buffer, length)` returning the number of bytes
written**. It null-checks the second argument as the buffer, passes the third to
`WriteFile` as `nBytes`, and hands the first to the container resolver
`0x4116c7`. That resolver accepts a key in two modes: a small integer indexes an
array (`[container+0x0c][key]`, bounded by `container+0x08`); anything outside
that range is treated as a pointer and kept only if its first field is non-null.
The resolver runs under `Enter/LeaveCriticalSection` on the global `0x468e3c`.
The seek path is taken when `object+4 != 0`, a plain `WriteFile` otherwise.

Both readers pass **the pointer returned by `0x40c100`** — the stream they
opened — as that key. It is a pointer, not an index, which is why the
pointer mode above matters.

This contract has been recorded wrong **twice**, in opposite directions, and the
cause is worth keeping: `[esp+0xc]` appears at both the frame-index push and
the write-key push, but the two sites sit at different stack depths, so the same
text names two different variables. Reading either site textually yields a
plausible answer; only resolving both against one anchored depth model gives the
right one. `verify_storeddata_call_contract.py` does that, and validates the
model first by requiring each loop body to net exactly zero stack change between
its top and its back edge.

**What is not claimed:** whether the seek or the `WriteFile` path is taken at
run time, since that depends on the opened stream's state; and what the
container at `0x468e3c` is in application terms.

## What is established and what is not

**Established:** both read procedures; every frame byte and length; the index
base and direction; where each count comes from; where records are appended;
the callback wiring on the 11MP record loop; and — from the whole-binary
census — that no *single store* writes a multi-byte address into a frame.

That last one is narrower than an earlier revision of this paragraph claimed, and
the correction matters. It read "that no request from this program carries an
address", which the store census does not establish: an address can be, and in
`IAW15xEEPROMTool` demonstrably is, assembled across several one-byte stores.
quote: what the census rules out is the shortcut, not the outcome. Whether a
given frame carries an address has to be read off that frame; `15x-memory.md`
does exactly that for the 15x tool, and the frames it records do carry one.

**Not established:** the meaning of any record field; any physical ECU
address, sector or window; whether the index space is the whole stored state;
applicability to a given V7/V9 model. Physical geometry still requires an
authorized read capture or an applicable memory-service definition.
