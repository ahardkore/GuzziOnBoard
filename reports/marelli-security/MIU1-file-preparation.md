# MIU candidate writer: eight-byte prefix and file-preparation dataflow

[V] = artifact/static and isolated synthetic original-code checked this session.
[C] = closes a prior local dataflow gap. Not independently accepted firmware,
stock-image checksum confirmation or a complete programming sequence.

Artifact: **IAWMIUWriter_V0.01.exe**, SHA256
`c7e37a07bc447b00be993a8471272e6b23bf62b47bd9e7c1be263696bbe4fe36`.
Archive/member identity, mirror commit and PE section map:
`expanded-provenance.json`. Exact instructions:
`IAWMIUWriter_V0.01-preparation-excerpts.txt`.

## The extra eight bytes are constructed before encoding

[C/V] `MIU1-writer-memory.md` established a download request of 30000 bytes
but a source-transfer schedule of 30008 bytes starting at image offset 1fff8.
The preceding preparation path now explains **where those eight bytes come
from**, without assigning them an ECU-side purpose:

1. Range fields become +55=20000, +59=4ffff and source-offset +4d=1fff8
   (**4059f3..405a0d**).
2. Object +51 receives the input-length local minus **1fff8**
   (**405a14..405a2e**). For the tested admitted-length branch of **50000**,
   this is **30008**.
3. The program overwrites image offsets **1fff8..1ffff** with a fixed prefix:
   **c2 07 16 33 6f eb b0 1d**, byte-store calls
   **405a44 / 405a5c / 405a74 / 405a8c / 405aa4 / 405abc / 405ad4 / 405aec**.
4. It calls encoding function **4022fa** on **image+1fff8**, length +51,
   at **405b07**, before the previously traced chunk loop uses that buffer.

The prefix encodes to **da 67 78 39 f6 5b 15 94**. This matches the eight
constant bytes used by the 7SM writer's separately tested fixed-prelude
wrapper **404820**. The relationship is an observed **host-code/data match**;
it does not prove that the two ECUs share physical layout, firmware, security
levels or ECU-side prelude semantics.

Unlike the observed 7SM wrapper's separately built block, this MIU caller
encodes one contiguous region including the prefix, and the local transfer
loop slices that region. These are host scheduling differences, not proof of
accepted programming behavior. The logical download length remains 30000;
**the ECU-side reason for the extra eight bytes remains unknown**.

## Encoding is the already-transcribed 7SM arithmetic

[V] Original MIU encoding entry **4022fa** matches the existing pure
`transfer_transform.encode_transfer_region`, so no duplicate encoder was
added. Relative byte index is modulo eight **from this invocation's start**.
It is not reset for each transfer block.

| Relative slot | Input adjustment, low eight bits | ROR8 | Complement result |
|---|---|---|---|
| 0 | +88 | 1 | yes |
| 1 | +c7 | 1 | no |
| 2 | +26 | 3 | yes |
| 3 | +a5 | 5 | yes |
| 4 | +6c | 2 | no |
| 5 | +eb | 6 | no |
| 6 | +0a | 6 | yes |
| 7 | 66 minus input | 4 | no |

All adjustments/constants are hex. Slot cases:
**402330..402362**, **402376..4023a4**, **4023b8..4023e7**,
**4023fb..40242d**, **402441..40246c**, **402480..4024ae**,
**4024bf..4024ee**, **4024ff..40252c**. Rotation helper **405526** uses
byte-register ROR; byte readers/writers **425fa0 / 425fb0** execute unmodified
in the new isolated encoding tests. This is transfer encoding, not a newly
claimed checksum or independent confirmation of the 7SM implementation.

## The +5d WORD's source, before later mutations

[C/V] The earlier report deliberately left +5d unexplained. Its source is now
traced locally: **405966** clears the WORD; **40599b..4059d9** adds input bytes
at offsets **20000 through 4fffe inclusive**, wrapping at 16 bits. This is a
byte sum, **not a BE16 word sum**, and excludes byte 4ffff. Later range builder
**406389** serializes this WORD big-endian, as already tested.

The program then stores WORD **ffff** at image offset **4ffe0** via
**4059db..4059ee**, so bytes **4ffe0/4ffe1** change **after** the WORD was
computed. The sum is not recomputed in this traced region before encoding.
Do not silently move that write before the sum, include byte 4ffff or label
this an independently confirmed checksum rule. This work resolves a parameter's
host-buffer provenance, not an existing checksum algorithm's acceptance.

## Entry assumptions and file validation are not emulated

[V/static] File-preparation routine **40575e** compares a length to **50000**
(**4057c3..4057f8**) and sets mode +6b=1 for that path (**4057fe**). Its
mode-1 validation reads bytes at **image+20000+4*i**, i=1..10, and requires
**da** (**4058f4..405951**), otherwise clears mode and branches away.
Other file-length/dialog paths and earlier loading/representation remain
outside this verifier. Arbitrary synthetic buffers below intentionally bypass
these checks; they are **not examples of valid input files**.

Tests start at **405962**, with mode +6b=1, input-length local=50000,
buffer pointer/object/stack explicitly initialized. They do not invoke file
open/read APIs, assert stock-image representation, or exercise the whole
preparation function's success/failure graph.

## Fourteen offline cases

Run `python verify_miu_file_preparation.py /path/to/GuzziOnBoard`.
`miu-file-preparation-results.json` records:

- **Three preparation slices**, with zero, ff and patterned synthetic 50000-byte
  buffers. Only the UI helper **407eb6** is stubbed. Tests stop **before**
  encoding entry **4022fa**, verify the original computed WORD, all four range/
  source/length fields, exact fixed-prefix and ffff mutations, and compare the
  **entire buffer** to ensure no other bytes changed.
- **Eleven independent encoding invocations**, including lengths 0,1,7,8,9,
  15,16,17,256,257,2048. The 2048-byte vector covers all **256 input values at
  all eight relative positions**. Only runtime prologue **426d90** is stubbed;
  original byte readers, byte writers and ROR execute. Output agrees with the
  existing transcription; return/stack cleanup and surrounding sentinels hold.

These tests intentionally separate preparation and encoding boundaries; they
do not run file loading, the whole image-transfer loop or an ECU parser.
No PE startup, Windows API, transport send, erase/program initiator or hardware
operation executes. Matching original code remains evidence from one vendor
source, not an independent accepted session.

## Coverage delta and remaining work

This supersedes the earlier statements that the extra bytes' host origin,
local preprocessing and +5d WORD provenance were entirely unexplained. Their
**ECU-side meaning/acceptance**, full input representation/validation graph,
MIU1 firmware applicability, complete session/status/cleanup graph, physical
geometry and requested verified programming capture remain open. It does not
supply MBC1 programming evidence. No XDF geometry or stock read was used.
