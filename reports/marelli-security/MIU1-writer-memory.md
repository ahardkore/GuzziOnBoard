# MIU utility writer: memory builders and host chunk-loop boundary

[V] = inspected authorized binary and/or isolated synthetic original-code
execution this session. [C] = narrows a previously open static gap. No ECU
acceptance, complete programming sequence or physical-sector map is claimed.

Artifact: **IAWMIUWriter_V0.01.exe**, SHA256
`c7e37a07bc447b00be993a8471272e6b23bf62b47bd9e7c1be263696bbe4fe36`.
Archive/member identity, owner mirror commit and full PE section map:
`expanded-provenance.json`. Exact evidence:
`IAWMIUWriter_V0.01-memory-excerpts.txt`.

This is the supplied **MIU utility candidate for the MIU1 task**, not an
independently matched ECU/firmware identity. It must not be substituted for
MIU G3 or MBC1 evidence solely because some services/arithmetic look alike.
The previously recovered MIU Writer key at **4061ce**, caller **4035d8**,
remains `miug3_key_from_seed` in seed_key.py; MIU Reader uses a different key.
No new independent security confirmation is supplied here.

## Range requests and caller dataflow

[V] Object initialization stores:

| Field | Value | VA |
|---|---|---|
| +55 | 20000 | 4059f7 |
| +59 | 4ffff | 405a02 |
| +4d | 1fff8 | 405a0d |

Fields +55/+59 are passed to range builder **403c88** by wrapper **403915**
(call **403931**), yielding:

```
31 02 start_be24 end_be24
```

Stores **403c9a..403d13**, payload length **8**, transmit call **403d37**.
The suffix accepts receive-helper **4067b4** result exactly **1**
(**403d62..403d69**) without checking the returned byte's value in this wrapper.
This suffix is static evidence only, not parser/ECU validation.

Wrapper **4052f7** passes +55/+59 and a WORD at +5d to builder **406389**,
call **40531c**, yielding:

```
31 01 start_be24 end_be24 word_be16
```

Stores **40639b..406429**, payload length **10**, transmit **40644d**.
The received helper count must equal 1 (**406478..40647f**). The WORD's
meaning/preparation is **not established here**; do not promote it to a new
checksum algorithm or invent a value. The wrapper has a second call site at
40535c; its full retry/control path is not emulated in this continuation.
These are observed range-command shapes, not a safe erase/program recipe.

## Download and data-loop source offsets

[V] Host-loop function **4055b6** calls download builder **406b7a** at
**405620**, with start **20000**, separate mode byte **33**, length **30000**:

```
34 02 00 00 33 03 00 00
```

Builder fields are start_be24, mode_u8, length_be24
(**406b8c..406c10**), length 8, transmit **406c34**. Receive-helper result must
be exactly 1; its first output byte becomes the builder's returned value
(**406c5f..406c77**). Thus this request describes logical **[20000,50000)**,
not physical memory organization or proof of addressability on an ECU.

[V/C] Host loop requires a positive builder result (**405625..40562f**).
It initially computes result-1 (**40563f..405644**) but **immediately overwrites
chunk size with 80 hex / 128 decimal** (**405648**). Do not describe this loop
as honoring the negotiated value: synthetic results **1 and 255 both produce
the same 128-byte chunks**.

The loop's **source offset** starts at object +4d, initialized to **1fff8**,
not the request's start 20000 (**405650..405658**). The source buffer pointer
comes from object +49. Remaining source bytes are clipped against **50000**
(**40565c..40567a**), then passed to data helper **405e81** at **405696**.
This is an eight-byte discrepancy between the download address and initial
host source offset; no claim is made that those extra bytes are metadata,
a prelude, an ECU address alias or even accepted by the ECU.

The data helper copies from **buffer+offset**, prefixes **36**, and sends
**count+1** bytes (**405e93..405ed2**). No address or sequence counter is
inserted in this observed payload. With the initialized source range, the
host schedule is:

- first source slice **[1fff8,20078)**, 128 bytes;
- total **1537** calls: 1536 of 128 bytes, then **8** bytes at **4fff8**;
- total source bytes **30008 hex / 196616 decimal**, not requested length 30000.

These are **host offsets/counts**, not a physical flash extent. The source
buffer's earlier file preprocessing and the eight-byte discrepancy remain
unresolved. Do not equate these slices to raw stock-image addresses.

## Failure and transfer-exit handling

[V] On data-helper nonzero return the loop advances its source offset
(**40569b..4056a7**). On zero it sets a local failure flag (**4056e7**), and
exits rather than retrying that block. Termination checks offset >= **4ffff**
or failure (**4056ef..40570f**). The supplied initialized schedule reaches
50000; arbitrary alternative start/stride termination behavior was not tested.

After exiting the loop, whether by completion or block failure, the function
sets global **42d6a8=1**, requests **Sleep(50)** once, then calls transfer-exit
helper **405537** (**405715..40572d**). No per-block Sleep call exists in this
complete host-loop function. Delay helper **41499a** initializes timer
resolution and jumps via **42c0a0 = KERNEL32.Sleep**; **42c394** resolves to
timeBeginPeriod. No Windows API runs in these tests.

The exit helper builds one-byte **37** (**40554a**, send **40556f**), receives
service 37 via **4067b4**, and returns success only for helper result **0**
(**40559a..4055a7**). This suffix is statically inspected, not independently
parser-tested for this binary. The outer loop returns 1 only if both the
failure flag stays zero and exit succeeds (**405732..405748**). Nonpositive
download result returns 0 without block or exit calls.

## Offline tests: 13 cases

Run `python verify_miu_writer_memory.py /path/to/GuzziOnBoard`.
`miu-writer-memory-results.json` records:

- **Seven isolated builders**, all stopped before transmit **40282c**: download,
  nontrivial byte-order download, both range commands, exit, first and last
  data slices. Prologue **426d90** and byte-copy **425fc0** are explicit stubs.
- **Six original host-loop cases** from **4055b6** to function return: positive
  setup values 1/255, zero/negative setup rejection, first-block failure,
  final-exit failure. Setup, block, exit, UI, sleep and prologue helpers are
  stubbed. Assertions cover **every** requested source offset/length (not just
  the summary), final return, single exit call after a block failure and
  stack cleanup. Protocol transmit/parser entries are forbidden in loop cases.

The tests do not chain any erase/program initiator to transport. All data and
helper results are synthetic. No serial operation, PE startup, Windows API,
actual memory write to an ECU or complete programming flow executes.

## Coverage delta and remaining work

[C] MIU1's candidate utility is no longer represented only by arithmetic: its
range/download/data/exit builders and a complete local host chunk loop now
have scoped offline evidence. This does **not** satisfy the requested verified
programming sequence/capture.

Still open: exact MIU1 firmware applicability, whole session and prerequisite/
range-command order, receive-helper validation, file preprocessing and the
30008-versus-30000 discrepancy, physical map, +5d WORD meaning, all caller
status/error paths, independently accepted key/session and programming capture.
MBC1 findings are unchanged; this utility must not establish an MBC1 writer.
No XDF geometry definition or new checksum derivation was used.


### Subsequent preparation/encoding analysis

[MIU1-file-preparation.md](MIU1-file-preparation.md) supersedes only the local
unknowns about prefix origin, encoding and +5d WORD provenance above. The
program writes c2/07/16/33/6f/eb/b0/1d into the eight extra source bytes and
encodes the whole slice with arithmetic matching the existing 7SM transform.
The WORD is a byte sum of input offsets 20000..4fffe before the ffff overwrite
at 4ffe0. These are host-buffer findings, not independent checksum/firmware
confirmation; file validation and ECU-side prefix semantics remain open.
