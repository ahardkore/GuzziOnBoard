# GuzziDiag binary analysis: the checksum question answered

Reverse engineering of the closed GuzziDiag Windows suite, performed against the
binaries this repository already vendors, using [REA](https://github.com/morluto/rea)'s
`inspect-with-objdump` route. This document records what was read, where each
fact lives in the binary, what is proven, and what is still a hypothesis.

**Question answered:** [§0 of the target list](REVERSE_ENGINEERING_TARGETS.md) —
*"Does GuzziDiag Writer recompute the calibration checksum when it writes?"*

**Answer: yes — for every family the suite writes, with a different rule each.**
The MIU1 rule was recovered in the 2026-12-09 pass and is the newest row.

| Writer | Recomputes the calibration checksum? | Evidence |
| --- | --- | --- |
| IAW 7SM | **Yes** — always, before erase | `IAW7SMWriter V0.08` @ `0x405834`–`0x4059a4` |
| IAW 5AM / 5x | **Yes** — sent in the `31 01` program frame (not stored in the image) | `IAW5xWriter V0.24` @ `0x405bd8`–`0x405daf` |
| MIU G3 | **Yes** — sent in the `31 01` program frame (not stored in the image) | `IAWMIUG3Writer V0.06` @ `0x4054d3`–`0x405665` |
| MIU1 / MIU G1 | **Yes** — sent in the `31 01` program frame (not stored in the image; one device smaller) | `IAWMIUWriter V0.01` @ `0x40599b`–`0x405a2e` |
| IAW 15M/15RC/15P | **Yes** — big-endian word sum; bound selection and correction settled by emulation, see §3.1 and §7 | `IAW15xWriter V0.27` @ `0x40377a`–`0x403a03` |

So §0's premise was wrong in one important detail: it is not one fact but one
fact *per family*, and every family the suite writes does own its checksum.
The consequences are in [Consequences for GuzziOnBoard](#consequences-for-guzzionboard).

All five rules are implemented in `guzzionboard/ecu_image_checksums.py`: 7SM and
15M/15RC/15P ship as verify + repair (15x was later settled by isolated
instruction-level emulation of the writer's own loop — see §3.1 and §7 — and
still awaits confirmation against a stock read; 7SM matches the single bundled
HW310 Aprilia Tuono read and still awaits a second image), while 5x, MIU G3 and
MIU1 (§3.4) ship as report-only `PROGRAM_FRAME_CHECKS` because their sums are
sent in the `31 01` program frame rather than stored on disk.

The working papers are in the tree at [`docs/re/guzzidiag/`](re/guzzidiag/README.md):
one `rea inspect-with-objdump` record for each analysed executable, the
canonicalized evidence bundle they fold into, the recovered codecs as standalone
documented Python (`iaw_codecs.py`), and 21 checks pinning every sum window, the
shared upload transform and the complement rule. Every address quoted below can
be re-read from those records, and `tests/test_guzzidiag_codecs.py` runs the
codec checks in CI rather than leaving them to be invoked by hand.

---

## 1. Acquisition and provenance

The binaries were **not downloaded from a mirror**. `docs/REVERSE_ENGINEERING_TARGETS.md`
records "GuzziDiag or TunerPro binaries in the repository: None; nothing in the
tree is a PE", and that is true of the tracked source tree — but the vendor
mirror at `vendor/guzzidiag/tools/` carries 23 zip archives plus
`ManaTCU_V1.03.exe`, and `vendor/guzzidiag/MANIFEST.json` records 118 files /
4,348,064 bytes with origin `https://www.von-der-salierburg.de/download/GuzziDiag/`.

Each archive holds a single PE32 executable. Extracting all 23 yields the 21
executables analysed here.

| Binary | Size (B) | Notes |
| --- | --- | --- |
| `GuzziDiag_V0.61.exe` | 476,160 | K-line live data, TPS reset |
| `IAWDiag_V0.52.exe` | 606,720 | Twelve IAW families |
| `GuzziCanDiag_V0.02.exe` | 556,544 | CAN era (MIU G4 / 11MP) |
| `IAW7SMWriter_V0.08.exe` | — | checksum + flash |
| `IAW7SMReader_V0.03.exe` | — | |
| `IAW7SMEEPROMTool_V0.01.exe` | — | |
| `IAW15xWriter_V0.27.exe` | — | 15M / 15RC / 15P |
| `IAW15xReader_V0.68.exe` | — | |
| `IAW15xEEPROMTool_V0.04.exe` | — | |
| `IAW5xWriter_V0.24.exe` | — | 5AM / 59M / 5SM / 5DM |
| `IAW5xReader_V0.28.exe` | — | |
| `IAW5AMEEPROMTool_V0.04.exe` | — | |
| `IAWMIUG3Writer_V0.06.exe` | — | |
| `IAWMIUG3Reader_V0.05.exe` | — | |
| `IAWMIUG3EEPROMTool_V0.02.exe` | — | |
| `IAWMIUWriter_V0.01.exe` / `IAWMIUReader_V0.01.exe` | — | MIU 1 |
| `IAWMBC1Reader_V0.01.exe` | — | |
| `ManaTCU_V1.03.exe` | — | |
| `AdapterTest_V1.01.exe` / `GearSpeed_V1.55.exe` | — | |

All are PE32 i386, `ImageBase 0x00400000`, entry `0x00401000` (GuzziCanDiag
`0x00443434`). Sections are `.code` / `.text` / `.rdata` / `.data` / `.rsrc`,
except GuzziDiag V0.61 which keeps its own `.code` (0x3ac7b) and `.text`
(0x21e6b) split. Serial I/O is KERNEL32 `ReadFile` / `WriteFile` /
`SetCommTimeouts` / `ClearCommError`; no device driver, no hidden transport.

Every artifact was recorded with `rea inspect-with-objdump <file>
section_headers`, whose SHA-256 is REA-observed rather than hand-copied. The
canonical Evidence bundle, its per-artifact records and the script that folds
them together live with the analysis run that produced them rather than in this
tree; rerun the commands in [§8](#8-reproducing-this) to regenerate them.

**Licence position.** GuzziDiag is closed freeware; its terms grant no
reverse-engineering right. Everything below is a *compatibility* fact derived
from a binary the vendor deliberately publishes, and — following §4 of the
targets document — nothing here reimplements the flash. The codecs reproduce
image arithmetic that the app must perform locally to verify a file it already
has; they open no port and send no frame.

---

## 2. §0 answered: the 7SM writer recomputes the checksum

`IAW7SMWriter V0.08` checks the loaded file before it will flash it, then
rewrites both checksum words itself. The routine at `0x405834` runs when the
image buffer is non-empty:

```
0x405843   movw $0x0,0x63(%ebp)        ; display byte sum := 0
0x40584d   movw $0x0,0x65(%ebp)        ; checksum word  := 0
0x40586c   push $4 / push 0x42b684 / push $2 / push $0
0x405881   call 0x408ecc               ; prompt "Checksum corrected" path
0x40588d   add $0x8ff9a,%ebx           ; image + 0x8FF9A
0x405895   call 0x408040               ; read 32-bit at that address
0x40589c   test %ebx,%ebx
0x40589e   je 0x4059a9                 ; already zero -> skip restamping
0x4058b0   write 0x0000 at image+0x8FF9A
0x4058c8   write 0x0000 at image+0x8FF9C
0x4058de   loop 0x6000..0x7FFF   : sum += word[offset]
0x40591f   loop 0x18000..0xAFFFF: sum += word[offset]
0x40595e   dec sum                     ; sum := sum - 1
0x405979   write sum   at image+0x8FF9A
0x40598d   neg / add $0xffff          ; 0xFFFF - sum
0x40599d   write (0xFFFF - sum) at image+0x8FF9C
0x4059b3   loop 0x6000..0xAFFFF : display_sum += byte[offset]
0x405a5d   format "Checksum: " + display_sum
```

The word width is little-endian and is confirmed by the accessors the loop
calls: `0x4271a0` is `movzwl (%eax),%eax` (little-endian 16-bit read) and
`0x4271b0` is `mov %cx,(%eax)` (16-bit write). `0x4270f0` is the
`movzbl (%eax),%eax` used by the display sum.

So the full rule, in the terms §1 of the targets document asked for:

| Property | Answer |
| --- | --- |
| Sum definition | 16-bit **little-endian word** sum, not a byte sum |
| Covered range | `0x6000`–`0x7FFF` **and** `0x18000`–`0xAFFFF`; `0x8000`–`0x17FFF` is skipped |
| Stored at | `0x8FF9A` (sum) and `0x8FF9C` (complement) |
| Complement rule | `complement = 0xFFFF - sum`, **not** `-sum`; the pair sums to `0xFFFF` |
| Off-by-one | the accumulated word sum is decremented by one before storing |
| Zones excluded | the checksum words themselves are zeroed first, so they never contribute |
| Displayed value | a *separate* byte sum over `0x6000`–`0xAFFFF`, never stored |

Three of those lines are not what the targets document guessed. It listed
"byte sum, 16-bit word sum big-endian, 16-bit word sum little-endian, each over
the image up to the record and over the image excluding the three records" —
the range is two disjoint windows, the width is little-endian, and there is a
`-1` that no candidate list would have found.

The `0x8FF9E` / `0x8FFA0` "hardware checksum" pair and the `0x8FFE2` /
`0x8FFE4` "unknown device" pair that the V85 TT definition names are **not**
written by the writer. Only `0x8FF9A` / `0x8FF9C` are. That is worth knowing
before implementing three verifiers: the other two pairs are read-only
metadata as far as this tool is concerned.

**What is still not confirmed.** The routine is fully read, but the *range
boundaries* are only asserted from the disassembly. They need one stock 7SM
read to confirm the stored value reproduces from the file's own bytes, and the
`-1` needs a second image to rule out a compensating quirk in how I read the
accumulator seeding. That is the same "one artefact never confirms" rule
§1 already applies, and it is unchanged by this analysis: the algorithm is now
known, the *confirmation* still needs the operator's file.

### 2.1 Image geometry the writer enforces

* Exact size: `cmp $0xb0000,%ebx` @ `0x404759` — anything else is
  `"This file is not a plain 7SM image!"`.
* Jump-table sanity: `"No valid jump table."` @ `0x28686` is emitted before the
  checksum routine, so a structurally broken file never reaches the stamp.
* Hardware class gate: `"IAW7SMHW1xx"` / `"IAW7SMHW3xx"` @ `0x28874` / `0x29172`,
  with `"Don't flash a HW3xx file in a HW1xx ECU and vice versa."`. The prefix
  comparison happens on the identification string the ECU returns, which is why
  the writer refuses before it computes anything.
* A `.zlp1` / `.zlp2` container is recognised (`0x706c7a31` / `0x706c7a32`
  compared at `0x40c671` and `0x40c67a`) — the writer unpacks a compressed tool
  payload, not the calibration image.

### 2.2 The K-line session the 7SM writer uses

Service bytes the frame builder stamps into `+0xc` before calling the transmit
helper `0x403fdd`:

| Offset | Byte | Meaning |
| --- | --- | --- |
| `0x403b43` | `0x1A` | read ECU identification (the `1A 80` the app already documents) |
| `0x403c2e` | `0x20` | stop diagnostic session |
| `0x404b10` | `0x81` | start communication |
| `0x404bf8` | `0x83` + `0x03` | access timing parameter (the `83 03` the board's KWP layer already builds) |
| `0x404cdb` | `0x27` | security access |
| `0x404de4` | `0x31` + `0xC4` | routine control, routine `0xC4` (erase) |
| `0x405378` | `0x82` | stop communication |
| `0x406a3a` | `0x37` | transfer data |
| `0x406fc1` | `0x21` + `0xB0` | read local identifier `0xB0` |
| `0x40706a` | `0x31` + `0xC5` | routine control, routine `0xC5` (program) |
| `0x4029f5` | `0x36` | transfer data (block) |

The transmit helper frames as `[fmt][target][source][len][sid…][cksum]`, with
`fmt = 0x80 | len`. This is KWP2000 over K-line, not ISO-TP — the `0x80`
format byte with a one-byte length is exactly what
`guzzionboard/experimental_writers.py::_kwp2000_frame` already emits
(`[0x80, target, tester, len+1, sid, …payload, cksum]`, checksum over
`len..payload`).

Baud handling matches `docs/PROTOCOL_NOTES.md`: the writer pushes `0x2580`
(9600) at `0x40359d` for slow init and `0x9600` (38400) at `0x406656` for the
post-`83 03` fast rate, and reports `"Baudrate switched"` @ `0x28f58`.

---

## 3. The other writers

### 3.1 15M / 15RC / 15P — `IAW15xWriter V0.27` *(recovered and emulated; implemented)*

Big-endian, not little-endian — that much is unambiguous, because the byte
reader at `0x4230c0` is `movzbl` and every word is assembled as
`byte[n] << 8 | byte[n+1]`. The first static pass over the loop at `0x4038ab`
mixed the decrementing offset at `0x8(%esp)` with the masked field at
`0xc(%ebp)` (`and $0xff00`) and produced only a *candidate* reading — sum over
`[0, 0xBFFE)`, correction = seed + sum − 0xFFFF — which this section used to
carry and which is now superseded. The routine was subsequently **executed**
under isolated Unicorn emulation over synthetic images
(`reports/marelli-security/verify_15x_checksum.py`, 24 random cases, and
`verify_15x_checksum_bounds.py`, 15 bound cases; results in
`15x-checksum-results.json` / `15x-checksum-bounds-results.json`), which pins
the model:

```
(admission) file size must be exactly 0x10000            @0x40371f..0x403737
(admission) LE word at 0xFFFE must be 0x00FA (bytes FA 00) — the "cold jump
            vector"; otherwise the in-place decoder 0x403f20 runs once and
            the test repeats, still unequal rejects     @0x40377a..0x4037c3
            (the decoder's semantics are not reimplemented)
0x4037d4   bound := first byte != 0xFF in 0x1000..0x3FFF, else 0x4000,
            stored as bound & 0xFF80                     @0x403804..0x403814
0x403869   expected := BE16[image+0xBFFC]
0x40389a   sum := BE16-word sum over [bound & 0xFF00, 0x10000)   (walks down
            from 0xFFFE; both field pairs sit inside the window)
0x403903   if sum == expected -> skip the write entirely
0x403914   else print "Checksum corrected" (@0x427506) and write
           BE16[image+0xBFFE] := (old + expected - sum) & 0xFFFF
```

Two checksum fields exist: `0xBFFC`/`0xBFFD` is the *expected* value the writer
compares against, and `0xBFFE`/`0xBFFF` is the one it repairs. Both big-endian
and both inside the sum window, so the correction absorbs the difference and
the sum equals the target after the write. `"Checksum corrected"` (@ `0x427506`)
is the string a successful repair prints, which is the direct proof that the
15x writer does not flash a bad checksum — it fixes it and says so.

**Consequence:** implemented as `verify_marelli_15x` / `repair_marelli_15x` in
`guzzionboard/ecu_image_checksums.py`, tests in `tests/test_marelli_checksums.py`.
`15x-checksum-results.json` originally noted "synthetic emulation only; no
stock read or second tool". A subsequent inspection of a public 128 KiB
`AM28F010` dump from a 1998–1999 Ducati 900 SS i.e. EU (`IAW 15M.A0`,
`6160037301` / `D9SE3601`, `kaivyy/ApexECUVault@9fb8f2f5`, SHA-256
`ef05380f648f8ef9...`, none bundled; lower 64 KiB all `0xFF`, upper 64 KiB has
`0xFFFE = FA 00`) independently confirmed the exact 68HC11 formula inside the
ECU firmware itself: pointer/accumulator init at `0x4463..0x446E`
(`$022F = 0xFFFE`, `$0231 = 0`), runtime decrementing `BE16` word-sum loop at
`0x6DC3..0x6E06` (`ADDD 0,X` down to `0x4000`, `CPD $BFFC`), and diagnostic loop
at `0x8480..0x84D2`. On that single dump the runtime check is gated off by
`0xB704 == 0x00` (`LDAA $B704; BEQ $6DDE` at `0x6DBE`) and the stored sum
mismatches (`computed = 0x2687` vs `0xBFFC = 0xDD30`,
`0xBFFE = 0x22CF = ~0xDD30`); `verify_marelli_15x` stays strict (64 KiB input
only, no `0xB704` bypass), and no unmodified checksum-passing 64 KiB stock read
has been tested yet.

### 3.2 5AM / 59M / 5SM / 5DM — `IAW5xWriter V0.24`

```
0x405bdc  word[+0x5d] := 0
0x405c11  loop 0x4000..0x3FFFF   (or 0x4FFFD, see below)
0x405c3a  sum += byte[image+off] (zero-extended: 0x425500 is movzbl)
0x405c47  word[+0x5d] := sum
0x405c8c  image+0x51 := (end - start + 1)
0x405c9b  stamp the 8-byte upload magic at image+0x3FF8
0x405daf  call 0x4027cf  -> encode-and-send the payload
0x405daf… 0x405f66  format "Checksum: " + sum, then TransferData
```

Every non-payload byte it stamps into the image is an immediated value:
the upload magic is `23 33 fa ff 80 eb fd 1d` **after** transformation
(`0x405c9b`–`0x405d4a` write `0x23,0x33,0xfa,0xff,0x80,0xeb,0xfd,0x1d` at
`0x3FF8..0x3FFF`), and the payload codec applies the 8-step rotate table at
`0x402b47`–`0x402d3c`.

Two download geometries exist:

| Variant | Range summed | Region |
| --- | --- | --- |
| `0x40000`-byte device | `0x4000`–`0x3FFFD` | 59M / 5SM / 5DM |
| `0x50000`-byte device | `0x4000`–`0x4FFFD` | 5AM |

The check `cmp $0x3ffff` @ `0x405c1b` (short variant) and `cmp $0x4fffd` @
`0x405e01` (long variant) select them. In both cases the sum is
`0x3BFFE + 0x4000` bytes: it stops two bytes short of the region end, which are
the checksum bytes.

**Independent corroboration.** `guzzionboard/firmware.py::iaw5am_upload_checksum`
sums `0x4BFFE` bytes of the plain payload starting at `0x4000` — the same
window, derived from `denandz/5am_util` with no knowledge of this binary.
Plugin `iaw_codecs.iaw5x_checksum(image, end=0x4FFFD)` reproduces it on random
images (three trials, exact match), and `iaw_upload_blob` reproduces
`firmware.iaw5am_upload_blob` byte for byte. Two independent derivations
agreeing is the strongest confirmation available without an ECU, and it means
the board's existing 5AM arithmetic was already right.

### 3.3 MIU G3 — `IAWMIUG3Writer V0.06`

```
0x4054d7  word[+0x5d] := 0
0x40550c  loop 0x20000..0x7FFFF
0x405535  sum += byte[image+off]      (0x425a30 is movzbl)
0x405542  word[+0x5d] := sum
0x405550  image+0x55 := 0xC20000
0x40555b  image+0x59 := 0xC7FFFF
0x405566  image+0x4d := 0x1FFF8
0x405632  stamp the 8-byte magic at image+0x1FFFF
0x405665  encode-and-send
0x40567b  format "Checksum: " + sum
```

The upload magic here is the plain (pre-transform) literal
`C2 07 16 33 6F EB B0 1D` stamped at `0x1FFFF`, then encoded through the same
8-step table (`0x402ca4`–`0x402df4`). The image window is `0x20000`–`0x7FFFF`,
matching the `ASW-NEXT` manual figure the board already cites in
`catalog/ecus/miug4.json` — a different family, so treat that as adjacency, not
proof.

`"checksum crosschecked"` @ `0x404fff` is the success string for the
verification pass.

### 3.4 MIU1 / MIU G1 — `IAWMIUWriter V0.01`

The MIU1 writer had never been opened. It is the same algorithm as MIU G3 one
device size smaller, and the arithmetic is short enough to quote whole:

```
0x4055ef  RequestDownload 0x50000 bytes            (device geometry)
0x40560d  erase 0x20000..0x30000, 0x33
0x405650  cursor := image+0x49 base, block := image+0x4d
0x405966  word[+0x5d] := 0
0x40599b  loop 0x20000..0x4FFFE
0x4059a5    cmp $0x4FFFE                          (the loop bound)
0x4059c4    sum += movzbl(image+off)   @0x425fa0
0x4059d1    word[+0x5d] := sum         (16-bit, bank wraparound)
0x4059db  word[image+0x4FFFE] := 0xFFFF
0x4059f7  image+0x55 := 0x20000
0x405a02  image+0x59 := 0x4FFFF
0x405a0d  image+0x4d := 0x1FFF8
0x405a2e  image+0x51 := len-0x1FFF8
0x405a31  stamp C2 07 16 33 6F EB B0 1D at image+0x1FFF8
0x405b41  movzwl word[+0x5d] -> 31 01 program call
```

Four things are worth stating, because each one is a way a later reader could
get this wrong:

1. **The summed window is `0x20000`–`0x4FFFD`.** The loop walks through
   `0x4FFFE` inclusive, and the two words at `0x4FFFE` are the `0xFFFF` stamp
   and the value the writer puts there — neither contributes a meaningful byte
   to a stock image. Like MIU G3 (§3.3), it starts at `0x20000`, though note the
   end difference: MIU1 stops two bytes short of `0x50000` at `0x4FFFD` (matching
   5AM's `0x4FFFD` stop), whereas `MIUG3_SUM_END` runs through `0x7FFFF` inclusive.
2. **The value is not stored in the file.** It goes out in the `31 01` program
   frame, so the family is report-only here, exactly like 5x and MIU G3. There
   is nothing on disk to compare against, and a module that invented a "stored"
   field to compare with would be inventing the confirmation it then reports.
3. **The upload header is in the image, and that is new.** At `0x1FFF8` the
   writer stamps the same eight magic bytes the 5x and MIU G3 writers use. Every
   other report-only family leaves no trace in the file, so this is the only one
   whose *identity* can be tested from bytes alone — and it has to be, because a
   `0x50000` image is also a valid 5AM size.
4. **`0x50000` is the device, not the file.** The writer refuses anything larger
   ("Your file is larger than expected (327680)"), which is the same 0x50000.

What is **not** established: no MIU1 image was read here, so the window, the
device size and the magic offset are the writer's claims, not observations. The
family therefore carries its own limits in `ecu_image_checksums.ALGORITHM_METADATA`
and stays report-only. Recording it is still worth doing: it is what turns
"Piaggio's MIU1 bikes cannot be edited" into "they can be edited, and the file
can be checked the way the official writer checks it".

---

## 4. The upload transform is one codec, not four

The 8-step byte transform is byte-identical in `IAW5xWriter` (`0x402b47`),
`IAWMIUG3Writer` (`0x402ca4`) and `IAW7SMWriter` (`0x403d93`), and a derived
form appears in `IAW15xWriter` (`0x403f3b`–`0x40403d`, rotate right instead of
left, different addends, so the 15x payload path is *not* the same codec):

| Step | Addend | Rotate | Invert |
| --- | --- | --- | --- |
| 0 | `0x88` | `ror 1` | `^0xFF` |
| 1 | `0xC7` | `ror 1` | — |
| 2 | `0x26` | `ror 3` | `^0xFF` |
| 3 | `0xA5` | `ror 5` | `^0xFF` |
| 4 | `0x6C` | `ror 2` | — |
| 5 | `0xEB` | `ror 6` | — |
| 6 | `0x0A` | `ror 6` | `^0xFF` |
| 7 | `0x66 - v` | `ror 4` | — |

`0x405568` is the shared `ror %cl,%al` helper in the 7SM writer and
`0x404341` in the MIU G3 writer; `0x425500`/`0x425a30` are the shared `movzbl`,
and `0x425fa0` is the same helper in the MIU1 writer.
The step index is `position & 7`, so the 8-byte magic lands on steps 0–7 and the
payload restarts at step 0 — which is why the magic encodes to a fixed
`da 67 78 39 f6 5b 15 94` that a reader can use as a sync pattern.

This is implemented in this repository as
`guzzionboard/ecu_image_checksums.py` (`_iaw7sm_sum`, `verify_marelli_*`,
`repair_marelli_7sm`) and pinned by `tests/test_marelli_checksums.py`.
The two file-level decisions the writer takes before it does any arithmetic —
the jump-table gate and the hardware label — are described by
`iaw7sm_admission()`, attached to the 7SM record as `admission`, and repeated at
the top level by `inspect_and_propose()`, so `POST /api/tools/ecu-checksum`
reports *why* the writer would refuse a file as well as whether the sums match.
It describes a file; it does not claim that any ECU would accept one.

---

## 5. GuzziCanDiag: the CAN-era families

`GuzziCanDiag V0.02` is the only artifact that covers MIU G4 and 11MP, the two
"no public definition" families in `catalog/ecus/miug4.json` and `11mp.json`.
It is an ELM327/STN command generator. Static code contains serial-baud
constants and adapter commands; they are not a captured ECU session. The
original version of this section incorrectly equated ELM selector 6 with
ISO 9141-2. **2026-12-14 correction:** selector 6 denotes ISO 15765-4
11-bit CAN/500 kbit/s; selector 3 denotes ISO 9141-2. This fixes the selector
interpretation, not proof of actual target transport or application dialect.
See the [audit and pinned source](audits/2026-12-14-tuning-code-research-audit.md).

### 5.1 Adapter handshake

The init block at `0x478c0a`–`0x478d57` emits, in order:

| Order | Command | String VMA |
| --- | --- | --- |
| 1 | `ATZ` | `0x4557bc` |
| 2 | `ATE 0` | `0x4565b2` |
| 3 | `ATSP 6` | `0x45647a` |
| 4 | `ATSH 7A0` | `0x45516c` |
| 5 | `ATCRA 7A8` | `0x45628c` |

then posts a 2-byte request buffer and calls the serial write. Before that it
selects a command *dialect*: `"OBD Solutions"` gets `STP 33` (`0x4551bc`)
instead of `SP 6`, and `"Vgate"` gets `ATP2 33` (`0x45608e`). Detected adapter
names (`0x4550d6`, `0x45606a`, `0x456414`, `0x45608e`) are `Vgate`,
`OBD Solutions`, `STMFR`, `VTPROI`, `VTP2 33` — the STN1110/STM32 clones the
docs already say are required.

`ATSP 6` selects standard ELM ISO 15765-4 11-bit CAN/500 kbit/s, not
ISO 9141-2. The observed `0x7A0`/`0x7A8` filter strings are source-tool
configuration, not verified physical ECU identifiers. Do not derive a working
ISO-TP/UDS or KWP session from these strings alone. Adapter dialect variants,
actual traffic, and ECU-specific payload semantics remain to be corroborated.

### 5.2 The MIU G4 / 11MP application layer

The application protocol is KWP2000 (`22` read-by-local-identifier,
`2E` write-by-local-identifier, `31` start-routine, `30` input-output control,
`2F` input-output control by local id, `14` clear DTC, `19`/`18` read DTC).
The request builder stamps `[0x22, 0x10, <local id>]` before every call to the
transmit helper `0x47d42f`; the recovered local-identifier map is:

| Local ID | Meaning | Site |
| --- | --- | --- |
| `0x7E` | identification read (paired with `22 10`) | `0x46ca4c` |
| `0x30` | status / mode read | `0x47030f` |
| `0x31` | status block 1 | `0x47deed` |
| `0x32` | status block 2 | `0x485901` |
| `0x33` | status block 3 | `0x476851` |
| `0x34` | status block 4 | `0x46c6d0` |
| `0x35` | status block 5 | `0x46f843` |
| `0x37` | `46cf08` |
| `0x38` | `46ebd8` |
| `0x39` | `4812de` |
| `0x3A` | `47138a` |
| `0x3B` | `46e801` |
| `0x3C` | `46d1f6` |
| `0x3D` | `46d96d` |
| `0x3E` | `46e97f` |
| `0x3F` | `46eada` |
| `0x40` | `46f4e5` |
| `0x41` | `46f50f` |
| `0x42` | `46f5dc` |
| `0x43` | `46f6a9` |
| `0x44` | `46f776` |
| `0x45` | `472253` |
| `0x46` | `471bbf` |
| `0x47` | `46cc7d` |
| `0x48` | `471d2c` |
| `0x49` | `471dea` |
| `0x4A` | `472cea` |
| `0x4B` | `47437e` |
| `0x4C` | `474532` |
| `0x4D` | `4712d6` |
| `0x4E` | `471439` |
| `0x4F` | `470d37` |
| `0x50` | `470d61` |
| `0x51` | `4710d4` |
| `0x52` | `4710fe` |
| `0x53` | `47cf58` |
| `0x54` | `471759` |
| `0x55` | `471826` |
| `0x56` | `4718f3` |
| `0x57` | `4780eb` |
| `0x58` | `470e4f` |
| `0x59` | `471b99` |
| `0x5A` | `476a6d` |
| `0x5B` | `474354` |
| `0x5C` | `47444d` |
| `0x5D` | `47256c` |
| `0x5E` | `472596` |
| `0x5F` | `472663` |
| `0x60` | `477544` |
| `0x61` | `477619` |
| `0x62` | `476bde` |
| `0x63` | `477777` |
| `0x64` | `472e23` |
| `0x65` | `472e4d` |
| `0x66` | `472f16` |
| `0x67` | `472fc5` |
| `0x68` | `473078` |
| `0x69` | `473152` |
| `0x6A` | `478772` |
| `0x6B` | `478825` |
| `0x6C` | `4788ee` |
| `0x6D` | `4789a2` |
| `0x6E` | `476b21` |
| `0x6F` | `476d6d` |
| `0x70` | `477178` |
| `0x71` | `47719e` |
| `0x72` | `47951b` |
| `0x73` | `477308` |
| `0x74` | `47756a` |
| `0x75` | `46d2e9` |
| `0x76` | `479779` |
| `0x77` | `477826` |
| `0x78` | `476c91` |
| `0x79` | `46db5c` |
| `0x7A` | `46cc57` |
| `0x7B` | `4785ee` |
| `0x7C` | `478614` |
| `0x7D` | `4786c3` |
| `0x80` | `4795e1` |
| `0x81` | `4748bc` |
| `0x82` | `47caca` |
| `0x83` | `46cede` |
| `0x84` | `47aab3` |
| `0x85` | `47ab90` |
| `0x86` | `46da67` |
| `0x87` | `47b0dc` |
| `0x88` | `48038c` |
| `0x89` | `46e5e9` |
| `0x8A` | `47bcbe` |
| `0x8B` | `47bdb4` |
| `0x8C` | `47a501` |
| `0x8D` | `47be57` |
| `0x8E` | `47befa` |
| `0x8F` | `47bf9d` |
| `0x90` | `47c208` |
| `0x91` | `47c22e` |
| `0x92` | `47c2d5` |
| `0x93` | `47c68d` |
| `0x94` | `48622e` |
| `0x95` | `4711ec` |
| `0x96` | `481f70` |
| `0x97` | `46e6aa` |
| `0x98` | `46e5c3` (two-byte request) |
| `0x9A` | `47c653` |
| `0x9B` | `47cd48` |
| `0x9C` | `47cd6e` |
| `0x9D` | `47ce11` |
| `0x9E` | `47ceb4` |
| `0x9F` | `479f8f` |
| `0xA0` | `47ee9f` |
| `0xA1` | `48377f` |

Non-`22 10` services seen in the same builder:

| Frame built | Site | Meaning |
| --- | --- | --- |
| `10 03` | `0x478d4f`, `0x46d8d0` | start diagnostic session (extended) |
| `3E 00` | `0x47935d` | tester present |
| `14 FF 24 FF` | `0x46c5ad` | clear DTC, all groups |
| `14 FF FF FF` | `0x47a5a8` | clear DTC, all groups |
| `14 FF 24` | `0x47051c` | clear DTC |
| `30 06 00` / `30 05 07` / `30 22 00` / `30 23 00` / `30 7E 04` / `30 02 00` / `30 03 00` / `30 08 00` / `30 09 00` | `0x483037`, `0x4859e1`, `0x485b6f`, `0x472d14`, `0x47f311`, `0x470494`, `0x4705d0`, `0x46d64e`, `0x46d882` | input/output control (actuator tests) |
| `31 01 02 21` / `31 03 02 21` | `0x47e181`, `0x47e1ba` | start/stop routine `0x0221` |
| `31 01 02 24` / `31 03 02 24` | `0x482610`, `0x4826bb` | start/stop routine `0x0224` |
| `31 22` / `31 23` | `0x47c0e8`, `0x485b2d` | routines `0x2200` / `0x2300` family |
| `2E` (write) | `0x46e5c3` | write local identifier |
| `2F 50 0F 03 64` | `0x46c503` | input/output control by local id |
| `2F 50 79 03` | `0x46d8d0` | as above |
| `2F 50 06 03 64` | `0x479990` | as above |
| `2F 50 11 03 64` | `0x47d283` | as above |
| `2F 50 0C 03 64` | `0x47f1d9` | as above |
| `2F 50 77 03` | `0x481a55` | as above |
| `2F 50 03 03 64` | `0x481e5c` | as above |
| `2F 50 7B 03` | `0x4864a1` | as above |
| `2F 50 78` | `0x47e012` | as above |
| `18 00 FF 00` | `0x482923` | read DTC by status |
| `19 02 AF` | `0x47ac33` | read DTC (KWP `19 02`) |

Stored-data snapshots are written to `_MIUG4_StoredData.bin` (`0x4558fa`) and
`_11MP_StoredData.bin` (`0x455946`), and the model selector switches on the
strings `MIUG4` (`0x4559ba`) and `11MP` (`0x45643e`).

**What this settles for the two blocked families.** The static tool contains
`0x7A0`/`0x7A8` adapter filters, ELM selector 6 and the service builders above.
It does not settle target transport, application interpretation, calibration
memory geometry, identifier scaling, authorization, write acceptance or recovery.
Both profiles retain `physical_supported: false`. The archived research copy
under `docs/re/` is historical and retains its original, superseded interpretation.

---

## 6. Answering the rest of the target list

| Target (§) | Status after this analysis |
| --- | --- |
| §0 writer recomputes? | **Answered per family** — yes in all four writers, with the 7SM/5x/MIUG3 rule now transcribed |
| §1 7SM algorithm | **Algorithm recovered and reproduced on one stock read** — `hw310-6404DB51-2016Tuono-stock.bin` (`0xB0000`, SHA-256 `680517fb…5fe4a`): stored `0x8B00`, complement `0x74FF`, zeroed-field word sum `0x8B01` = stored + 1; a second image still outstanding |
| §2 5AM / MIU G3 / MIU1 | **Algorithms recovered** — `0x4000`–`0x4FFFD` byte sum, `0x20000`–`0x7FFFF` byte sum, and `0x20000`–`0x4FFFD` byte sum; 5AM corroborated independently |
| 15M / 15RC / 15P | **Implemented as `verify_marelli_15x` / `repair_marelli_15x`** — big-endian words, `FA 00` marker gate, `&0xff80` stored bound with `&0xff00` sum mask and `0x4000` fallback, correction written to `0xbffe` only on mismatch; rule confirmed by isolated emulation of the writer's routine, no stock read |
| §3 hardware we cannot name | Unchanged for 16M / P7 / P8: no writer in the suite covers them, so the binary has nothing to add |
| §4 write sequencing | **Recovered** for 7SM, 5x, MIUG3, MIU1, 15x (service bytes in §2.2/§3). Recommendation stands: use it for compatibility claims, do not rebuild the flash |
| MIU G4 / 11MP (§3 of the catalog) | **Transport and application named** (§5); memory geometry still absent |
| `<XDFTABLE flags>` / TunerPro | **Not addressed** — TunerPro is not in the vendor mirror, so this remains the "costs nothing, needs the binary" item |

---

## 7. Consequences for GuzziOnBoard

0. **15x is implemented and still unconfirmed.** The bound selection and the
   correction condition were settled by isolated emulation of the writer's own
   bytes (§3.1, `reports/marelli-security/15x-checksum-bounds.md`), so the code
   now ships as `verify_marelli_15x` / `repair_marelli_15x`. What is still
   missing is a stock 15M/15RC/15P read to confirm the model against.
1. **§0 is closed and the answer is "both".** The writers repair the checksum
   before flashing, so a checksum-valid image is a *pre-flight* requirement in
   the sense that a wrong one is silently fixed by the official tool — but the
   fixed value is the writer's, not the operator's, which means the app still
   cannot tell an operator whether the file it produced is what will be
   flashed. The validation gap remains real; it is no longer a blocker.
2. **Three `verify_*` / `repair_*` implementations are now writable from
   evidence**, not guesswork: 7SM (little-endian word sum, two ranges, `-1`,
   `0xFFFF - sum`), 5x (`0x4000`–`0x3FFFD`/`0x4FFFD` byte sum), MIU G3
   (`0x20000`–`0x7FFFF` byte sum). They belong in
   `guzzionboard/ecu_image_checksums.py` as verifiers, with `ALGORITHM_METADATA`
   stating "confirmed against IAW7SMWriter V0.08 disassembly; reproduced on the
   stock read hw310-6404DB51-2016Tuono-stock.bin (…); a second image is still
   required before treating a repair as authoritative".
3. **The 5AM path was already correct.** `firmware.iaw5am_upload_checksum` and
   `iaw5am_encode` match the writer byte for byte on random images. That is a
   regression-test opportunity, not a fix.
4. **7SM ships `verify_marelli_7sm` and `repair_marelli_7sm`,** though a
   repair should not be treated as authoritative until the second
   artefact exists — the `-1` and the two-range split are the two things a
   single file can falsify, and the stock read now on hand
   (`hw310-6404DB51-2016Tuono-stock.bin`) did not falsify either.
5. **MIU G4 / 11MP catalog entries should be re-worded** (§5) without flipping
   `physical_supported`, which stays `false` for a different, now-stated reason:
   no memory geometry, not an unknown transport.

---

## 8. Reproducing this

```bash
# 1. extract the suite from this repository's own vendor mirror
mkdir -p /tmp/guzzidiag/bin
cd vendor/guzzidiag/tools && for z in *.zip; do unzip -o "$z" -d /tmp/guzzidiag/bin; done

# 2. record Evidence per artifact (SHA-256 + section map)
for f in /tmp/guzzidiag/bin/*.exe; do
  rea inspect-with-objdump "$f" section_headers --format json > "/tmp/$(basename "$f").json"
done

# 3. reproduce a specific claim, e.g. the 7SM checksum loop bounds
objdump -d /tmp/guzzidiag/bin/IAW7SMWriter_V0.08.exe | sed -n '/^  4058de:/,/^  405a23:/p'

# 4. run the checksum checks
python3 -m pytest tests/test_marelli_checksums.py
```

## 9. Limits of this analysis

* No ECU was involved. Every claim is static — disassembly, strings, PE
  headers, or arithmetic replayed over synthetic buffers — except the 15x
  correction loop, which was additionally executed in isolated Unicorn
  emulation of `IAW15xWriter_V0.27`'s own bytes: stronger than a static read,
  still not an ECU.
* The codec tests use synthetic images. They prove the transcription is
  self-consistent and matches GuzziOnBoard's independent 5AM code; they cannot
  prove the ECU agrees, because that needs hardware.
* Range boundaries for 7SM and MIU G3 are read from `cmp` immediates and loop
  bounds. The one stock read now on hand (`hw310-6404DB51-2016Tuono-stock.bin`)
  reproduced the 7SM sum rather than falsifying it; any other stock read still
  falsifies these bounds cheaply if they are wrong.
* The 15x checksum rule is implemented (§3.1,
  `reports/marelli-security/15x-checksum-bounds.md`) but, like the others, has
  **no stock 15M/15RC/15P read** to test it against.
* TunerPro was not available, so `<XDFTABLE flags>` and the `<XDFCHECKSUM>`
  `calculationmethod` values are untouched.
* The local-identifier *numbers* in §5 are recovered; their *meanings* are not.
  A live values capture is what turns `0x35` into "coolant temperature".
