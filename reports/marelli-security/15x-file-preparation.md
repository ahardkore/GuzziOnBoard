# 15x local file gate and callback-field provenance

[V] Original local file routine from entry to return, synthetic file APIs only.
Artifact **IAW15xWriter_V0.27.exe**, SHA256
`69efcb0fd137931e660fd378a3c568a2cf668b14a9af6521c274ed13f521c022`.
Archive/source identity and PE section maps: `expanded-provenance.json`.
Original instruction evidence: `IAW15xWriter_V0.27-file-preparation-excerpts.txt`.
Independent confirmation remains deferred. These constructed buffers are not
stock images, authenticity checks or per-variant firmware evidence.

## Whole local routine 4036b3..403b35

[C/V] `verify_15x_file_preparation.py` now executes the original file admission,
conditional decode, start discovery, existing checksum correction and callback
field calculation together. Previous checksum-loop tests began inside this
routine; this test starts at its actual entry. Runtime/UI and file operations
are explicitly stubbed, not OS/filesystem calls from the PE.

1. **4036e2..4036f3** calls open413f80 with object+08 filename reference.
   Zero result returns0 via **4036fc ->403b28** without close.
2. File size from414040 at **403706** must be the full64-bit value
   **00000000:00010000**, exactly65536 bytes (**40371f..403737**).
   Both wrong low DWORD10001 and nonzero high DWORD are rejected before read.
3. **40373d..40374d** reads exactly10000 hex bytes into object+04 buffer.
   Signed read count is extended to64 bits and compared with expected size
   (**403752..403774**). A65535-byte read rejects before decode/correction.
4. **40377a..403795** reads the last16-bit word **little-endian atfffe**.
   It requires **00fa hex**, corresponding to file bytes **fa00**. If not,
   **4037a3** invokes the original in-place decoder403f20 over the full file,
   then **4037a8..4037c3** repeats that marker test. Still unequal rejects.
   The new bad-marker case runs the **actual full decoder**, not an invented
   decoder result, then rejects. Accepted encoded inputs are additionally tested as described below.
5. On admitted marker, **4037cd** clears object+0c. Scan **4037d4..403837**
   finds first byte !=ff within1000..3fff inclusive, storing offset&ff80 at
   **403804..403814**. If none, **403848** stores4000. These are source-file
   offsets, not physical erase units or independently mapped ECU variants.
6. Existing BE16 sum/correction routine executes **403869..403999**, using
   targetbffc/bffd and correctionbffe/bfff and a sum lower bound further
   aligned withff00. The existing transcription is reused as the expected
   output; no checksum algorithm is rederived. The test checks full modified
   buffer equality, including unchanged bytes outside the correction.
7. **403a2a..403a72** clears and calculates **object+10 WORD** as the byte sum
   over corrected buffer **[object+0c,c000)** modulo65536.
8. **403a78..403abc** calculates **object+12 WORD** as the byte sum over
   **[fa00,10000)** modulo65536. These are **byte sums**, unlike the embedded
   image's BE16-word correction loop. Both fields reflect the buffer after
   the original correction stage. Do not substitute one checksum for another.
9. **403abe** sets return1; all successful opens reach close413bb0 at
   **403b23**, including tested read/size/marker failures. Actual
   **403b35 ret4** returns the local result with correct stack cleanup.

## Admission failure dialogs and correction logging

[V-static] Decoded UTF-16LE dialog literals bound to the three reject sites
(callers use log helper **0x40351e** then push **0x427af8** `Error` to
**0x4089a0**, a string-vector append shape; exact API unverified):

| Branch | Literal | VA |
|---|---|---|
| **0x403737** (full 64-bit size gate fails) | `Wrong file size.` | **0x4276d2** |
| **0x403774** (signed read-count compare fails) | `Was not able to read complete file.` | **0x427706** |
| **0x4037c3** (marker still absent after possible decode) | `This file is not a valid binary image! No valid cold jump vector.` | **0x427174** (single line) / **0x4279d2** (with `\n`) |

All three converge at **0x403b1f** (close handle) → **0x403b28** (return 0).
These are the exact UI texts for the previously documented rejections; no
behavioral change is implied.

`Checksum corrected` (**0x427506**) is logged at most once per admission, at
**0x403914..0x40391a**, only on the sum != target path; the equal-sum case
takes **0x40390e -> 0x40399e**, skipping both the log call and the correction
write. This matches the previously tested already-corrected case, which shows
no correction-log call.

After the correction stage (or its skip), the epilogue at
**0x40399e..0x403a26** prints `Checksum: ` (**0x4274f0**) plus the corrected
sum WORD via format helper **0x422d80** (printf-shaped; exact API unverified)
and calls reposition/finalize helpers **0x405052** and **0x405eb0**. This
logging epilogue was not previously decoded.

Dynamic confirmation of the correction-loop bounds (synthetic image, unicorn
emulator): loop-top **0x4038ab** observed with `[esp+8]` =
`0xfffe, 0xfffc, ...`, descending by 2; exit branch **0x403903** taken when
the index falls below the lower bound; at the `& 0xff00` alignment site
**0x4038b8**, `ebx` = dynamic start, `ebp` = object, `[ebp+4]` = buffer. This
corroborates the static range math documented in REPORT.md; it is not a
second artefact.

## Callback link now has a known source

[V/static + synthetic fields] Earlier callback tests constructed expected
WORDs. This routine establishes their provenance in the supplied writer:

| Prepared field | Original preparation | Callback use |
|---|---|---|
| object+04 buffer | Read at40374d, possible decode/correction | Source bytes to block helper404156 at402a62 |
| object+0c start | Scan/alignment4037d4..403848 | Image scheduler402a13 and final range402c05..402c15 |
| object+10 WORD | Corrected-buffer byte sum403a2a..403a72 | Final remote-range comparison402cbf..402ccd |
| object+12 WORD | Buffer tail byte sum403a78..403abc | Admission fa00..ffff comparison40280a..402818 |

The file routine and callback are still separate emulator runs. Their common
object layout is exact instruction evidence, not a live transaction or proof
that every prepared source/variant is accepted. The program-source region can
start below4000 when the scan finds data; it must not be hardcoded to4000 on
this file path solely because one synthetic callback test used that start.

## Twenty synthetic cases

| Case | File routine result | Key assertions |
|---|---:|---|
| Raw marker, no data1000..3fff | 1 | start4000; correction and both byte-sum fields exact |
| First non-ff byte1283 | 1 | source start1280; checksum sum lower bound1200; exact buffer/fields |
| Already checksum-corrected buffer | 1 | No correction-log call; exact source preserved |
| Open returns0 | 0 | No read/close; sentinel fields preserved |
| Size10001 | 0 | No read; close once; sentinel fields preserved |
| Low size10000, high DWORD1 | 0 | Full64-bit size gate rejects; no read; close once |
| Read returnsffff | 0 | Partial buffer retained, unread final sentinel preserved; close once |
| Bad marker before/after original decode | 0 | Decoder runs once; no correction/field calculation; close once |

All accepted buffers have the constructed raw markerfa00. The test uses the
previous checksum transcription as an oracle, not independent stock evidence.
The rejected decoder case verifies the post-decode marker and unchanged object
fields, not equivalence to an independently sourced decoder algorithm.

[V] Rejected cases start object+0c/+10/+12 with sentinels and show those fields
are **not cleared by these tested early rejections**. Consumers must respect
the zero result; this is not proof that the real UI ignores it or executes with
stale fields. The source buffer itself can be partially read or decoded before
failure; it is not rolled back by this routine.

## Reproduction / unresolved scope

```
python verify_15x_file_preparation.py /path/to/GuzziOnBoard
```

Saved results: `15x-file-preparation-results.json` (twenty cases). Stubs include
open/size/read/close, runtime prologue, string/number formatting and UI/log
helpers; byte/word getters/setters, decoder and correction/field loops execute.
No PE startup, real file API, serial API or ECU operation runs.

This closes local file gate and field provenance for the listed cases. Still
open: authentic encoded-file corroboration, actual file selector/connection API behavior,
per-15M/15RC/15P identity/representation predicates, physical flash/erase map,
partial/missing echo behavior and EEPROM excluded-tail rationale. No family is
promoted to confirmed or artifact-exhausted on the basis of these eight cases.


## Accepted encoded-fixture continuation

[V, not independent codec confirmation] Three additional cases now reach a
successful full-routine return through the original decoder: encoded_start4000,
encoded_start1280, and encoded_already_corrected. The resulting full buffer,
start and both WORD fields must equal the corresponding raw-file expectations.
The first two traverse correction; the last does not. All invoke the original
full65536-byte decoder exactly once, read65536 bytes and close once.

Fixture construction deliberately uses the same original artifact: execute
403f20 on eight-byte uniform buffers for every input byte0..255, assert correct
return/stack and that each position maps bijectively, then invert those eight
tables to manufacture encoded versions of the synthetic raw fixtures. This
exercises2048 byte-position pairs but is **not** an independently implemented
codec, a stock encoded file, or evidence of authenticity. Each manufactured
file fails the initial raw marker check and must pass it after original decode.
Full-routine output equality tests composition with start discovery, correction
and field calculation, not independent encoding provenance. The original
source-file hash and exhaustive fixture construction are guarded in the script.

This closes the previously untested **accepted encoded path** within the
synthetic local-file model. Authentic-file corroboration, variant applicability
and the other API/geometry questions above remain unresolved. No original
checksum or transport vocabulary was rederived and no ECU operation ran.


## Boundary and failed-read continuation

[V] Nine additional original-entry-to-return cases bring the local-file suite
to **twenty cases**. All retain the existing hash guard and synthetic file API
boundary. No decoder or checksum algorithm is rederived.

| Constructed input / API result | Original observed outcome |
|---|---|
| First non-ff at1000 | Accept; source start1000 |
| First non-ff at107f | Accept; source start1000 |
| First non-ff at1080 | Accept; source start1080 |
| First non-ff at3fff | Accept; source start3f80 |
| Additional non-ff only at0fff, scan region allff | Accept; source start4000 |
| Non-ff at4000, scan region allff | Accept; source start4000 |
| Size zero | Reject before read, close once |
| Read returns zero with valid65536-byte size | Reject; source sentinel unchanged, close once |
| Read returns-1 with valid65536-byte size | Reject; source sentinel unchanged, close once |

For each accepted case the full buffer equals the existing correction oracle;
the start and both callback byte-sum fields are asserted from that corrected
buffer. This distinguishes the128-byte source alignment (107f->1000,
1080->1080) from the256-byte lower bound used by the BE16-word checksum
(1080->1000). The scan includes both1000 and3fff and ignores0fff/4000 for its
first-non-ff selection. No physical sector size is implied by either alignment.

The signed read-result extension at403754..40375c sends-1 to a64-bit all-ones
comparison, which fails against size65536 at40375d..403774. These failed API
cases perform no decode or checksum/field update, preserve sentinel start/sums,
and reach the actual ret4 with result0 and correct stack. They do not establish
behavior of the real file runtime under OS error or UI reuse of stale fields.
