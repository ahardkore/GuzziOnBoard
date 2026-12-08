# Honda A01: write-routine and reply-boundary audit

Date: 2026-12-07. Continuation of the [A01 offline closure work](TUNING_HONDA_A01_CLOSURE.md).
Target remains the exact repository A01 image, not every Honda ECU.

## What ran

The actual selected AST bodies from
[HondaECU dbb8d37](https://github.com/roccofz1/HondaECU/blob/dbb8d37bfb5dfd6d5d2b001ec44d8774063b9109/HondaECU.py):
`checksum8bitHonda`, `checksum8bit`, `format_message`, `do_write_flash`, and
`HondaECU.send_command`. The method is executed as an unbound function with its
body and arguments unchanged. Inputs are verified before extraction; the loader
also checks the source digest before compiling. No source imports, application
entry point, FTDI initialization, serial code, real clock, file writer, erase or
finalization routine ran. A synthetic exception class supplies the original
`MaxRetriesException` name.

The scripted link replaces **`send`**, below the actual `send_command` parser.
It returns invented raw reply bytes or timeouts. The initial five-byte fixture
is **not an observed or confirmed positive ECU acknowledgment**. The fake clock
advances deterministically and `sleep` does nothing. Results establish source
behavior under these fixtures, not timing, electrical behavior, firmware writes,
real ECU retry semantics or physical recovery.

Source SHA-256:
`f3cc7d2d70cb7bb0d6b77f4d0ea576fd5d177f21c293f7d550cb00ca51838ddc`.
Image SHA-256:
`c0fb37e60fbf38a8479166a5ef9ca0fdcc8b4f7c37de97f9dadaab1db0da0764`.
Byte counts, commits and Git blob identities are in the existing
[multi-family input manifest](../experiments/tuning-installers/multifamily-inputs.json).

## Executed observations

| Scripted case | Actual selected source behavior |
|---|---|
| 256 KiB A01 input, nominal invented reply | 2,048 block commands and 1,024 keepalives; normal `None` return |
| Same-length, zero-sum reply with type `99`, payload `DE AD` | All 2,048 blocks still issued; normal return |
| Bad reply checksum | Ten attempts on the first block, then `MaxRetriesException` |
| Timeouts on third block | Three block commands, one keepalive and 13 raw attempts before exception |
| Fresh invocation after interruption | Starts at block zero and issues all 2,048 blocks again; no retained progress |
| 129-byte input | Two blocks with 128-byte and one-byte data; normal return without terminal next-address zero |
| Empty input | Normal return, zero commands |
| Offset equal to block count | Normal return, zero commands |
| Offset one | Skips first 128 bytes, starts address unit 8; 2,047 block commands |
| Negative offset | `struct.error` before a block command; not an explicit admission check |
| Parser receives checksum-valid six-byte reply declaring five | Accepted at the stubbed `send` boundary; returned payload size disagrees with reported size |
| Parser receives empty byte string | `IndexError`, not the retry exception |

A normal `None` return is the source function's return behavior, **not an explicit
success status**. Zero commands cannot establish programming success.

### Complete block-expression check

All 2,048 outgoing block payloads are compared with an independently constructed
expression using the historical image. This is full block-byte comparison for
this one image, not a claim of full ECU protocol conformance.

- Each normal block contains 128 image bytes.
- Current address is big-endian `block_index * 8`: units of 16 bytes, not a byte
  offset. The final current address is `0x3FF8` (byte address `0x3FF80`).
- Next address is the following block's unit address, except the final block's
  zero terminal pointer.
- Both source checksum expressions are checked independently for each block.
- Source keepalive cadence is every second block.

The floating division `len(image)/128` does not enforce alignment. With a 129-byte
input the loop issues two blocks, but integer `i+1` never equals `129/128`, so the
short final block never receives the source's terminal pointer. The original
CLI supplies checksum validation, not proof of a required image extent; this
routine itself has no image/hash/extent admission gate. The separate pinned
GuzziOnBoard offline planner does have an exact-image admission rule and is not
modified or weakened by this audit.

### Response semantics gap

The original parser checks the additive checksum but does not compare the reply
type with the request type. The writer checks `ord(info[1]) == 5`, which is the
**declared frame length**, not a semantic success status. A five-byte zero-sum
reply with an unrelated type and arbitrary payload therefore passes the
selected writer/parser path. Keepalive reply content is ignored by the writer.

The length-mismatch and empty-byte-string cases test the **stubbed `send`
boundary**. The actual lower-level `send` reads according to the declared length
and normally uses `None` for timeout; those cases are not demonstrations that
the unchanged real transport returns those malformed buffers. Wrong response
type/status, however, is not established as filtered by that lower-level read.

### Interruption is not proven recovery

The selected writer has no persisted checkpoint or reconciliation read. A
caller-provided offset skips blocks without checking their existing ECU bytes.
The top-level CLI calls the writer with `offset=0`; its write path calls erase
before the writer and finalization afterward. The fresh-restart fixture invokes
**only the writer again**, not that full erase/write/finalization sequence.
Neither fixture establishes a safe restart strategy. A timeout may mean the ECU
accepted a block but its reply was lost; this scripted link cannot determine
that outcome or whether repeated writes are idempotent.

Static inspection of the top-level path and `do_post_write` found no full-image
readback comparison. Finalization commands are not evidence of byte-for-byte
verification. These routines were not executed, and their ECU semantics remain
unknown. No known recovery contract is inferred from a method named `recover`.

## Locally closed gap: strict offline frame-envelope review

[`honda_frame_review.py`](../experiments/tuning-installers/honda_frame_review.py)
adds a pure read-only frame reviewer. It requires immutable complete bytes and
an explicit nonempty expected response type, then rejects:

- too-short or over-255-byte frames;
- declared-length versus complete-buffer disagreement;
- unexpected response type;
- nonzero additive checksum.

It exposes payload bytes as hex and explicitly returns
`positive_acknowledgment_established=False`, including for the nominal fixture.
It does **not** guess status bytes, accept a negative response as positive,
communicate with an ECU or replace/patch the upstream writer. A valid envelope
is still not a verified block acknowledgment. Tests also cover multi-byte type
headers and malformed caller inputs.

This closes a local offline envelope-validation gap. It does **not** close the
upstream writer's semantics or make that writer fit for use. The observed issues
are preserved as source-behavior regressions rather than silently patched in a
copy and then reported as upstream success.

## Reproduce and regression results

```sh
.venv/tuning-installers/bin/python experiments/tuning-installers/honda_writer_audit.py --fetch
# Omit --fetch to prohibit network restoration.
.venv/tuning-installers/bin/python experiments/tuning-installers/honda_writer_audit.py
.venv/tuning-installers/bin/python -m unittest discover -s experiments/tuning-installers -q
```

- [Audit implementation](../experiments/tuning-installers/honda_writer_audit.py)
- [Saved reproducible report](../experiments/tuning-installers/honda-writer-evidence.json)
- [15 new regression tests](../experiments/tuning-installers/test_honda_writer_audit.py)
- **265 tests passed in 22.926 seconds**; existing `dnfile` warning remains.

No map or tune is emitted. No dependency additions or application integration.
The saved results identify the fixtures as invented and preserve false
programming/readback/recovery claims explicitly.

## Next evidence needed for family programming closure

1. Attributable A01 traffic establishing exact positive and negative block reply
   semantics, with request/reply pairing and ECU identity—not just frame length.
2. A variant-specific extent/address contract, including terminal behavior,
   erase boundaries and finalization semantics.
3. Lost-reply/interruption observations to distinguish rejected writes from
   accepted-but-unacknowledged writes, plus restart/recovery prerequisites.
4. An independently observed readback or ECU verification contract.

Capture-backed simulation can test these when the captures exist. Invented
successful acknowledgments cannot stand in for those observations. Honda A01's
file-level workflow has advanced; physical programming/recovery remains blocked.

### Capture-search continuation

The [contract search and capture audit](TUNING_HONDA_CONTRACT_SEARCH.md) pins nine
repositories and 26 blobs, audits 2,142 source-attributed CB500F diagnostic frames
with the strict reviewer, and separates simulator golden vectors and identical
forks from independent programming evidence. Full suite: 274 passing tests.
No A01 write/recovery capture was established by the selected artifacts.

### Original-library recovery and target firmware observations

The [A01 programming RE continuation](TUNING_A01_PROGRAMMING_RE.md) now resolves
the original eculib 1.0.9 dependency at the exact gitlink commit, joins the
source-table A01 ID with its occurrence inside the pinned firmware and records
source-backed M32R entry-branch observations. Actual selected erase/init/post
methods reproduce ignored missing replies and an unbounded poll loop. These
findings narrow implementation ancestry and failure behavior; they do not
establish a captured A01 programming transaction or physical recovery contract.
