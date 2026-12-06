# 7SM: pre-transfer helper and optional erase tail

[V] = binary-checked / isolated synthetic emulation, not ECU acceptance.
[C] = correction to the earlier unresolved status. This is offline evidence,
not an executable programming sequence or authorization to access an ECU.

Artifact: **IAW7SMWriter_V0.08.exe**, SHA256
`e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249`.
Archive hash, authorized mirror commit/manifest match and PE section map remain
in `expanded-provenance.json`. New exact instructions are retained in
`IAW7SMWriter_V0.08-prelude-erase-excerpts.txt`.

## Previously unidentified helper 0x404820

[V/C] Main's call at **0x406bd3**, previously left unresolved, is a wrapper
around the existing data-block builder **0x4029e1**. It passes **eight bytes**
from fixed VA **0x42bde0**, offset **zero** (arguments **0x404829..0x40483d**).
That builder prefixes **36**, yielding, from the hash-guarded file image:

```
36 da 67 78 39 f6 5b 15 94
```

These are fixed data bytes from this artifact, not synthetic seed/key data or
a captured ECU exchange. Isolated execution from 0x404820 to the transmit
boundary confirms the payload. Main checks the wrapper's return before
entering the image-region chunk loop (**0x406bd8..0x406be8**). This closes the
previously missing **host builder identity**, not the ECU-side meaning of
these eight bytes or their applicability to another firmware/tool version.
No PE startup, receive helper or transport function was executed; runtime
mutation/firmware acceptance is not independently confirmed.

## Optional erase tail: empty versus nonempty string

[V] Erase wrapper supplies object+0x6b at **0x404b9a**, end at 0x404ba1 and
start at 0x404ba8 to builder **0x404dc4**. The known fixed prefix is:

```
31 c4 start_be24 end_be24
```

[V/C] Builder sets payload length **8** (**0x404e60**) and compares its string
to the **empty UTF16 string** at **0x42b024** using **0x408080**
(**0x404e68..0x404e76**). That helper returns **1 and clears ZF for equality**,
so `jne 0x404ed7` means **skip the tail for an empty string**. Null string
references are normalized to an empty literal by the compare helper. Do not
interpret this as a nonempty-string skip.

For a nonempty string, the builder takes **at most six UTF16 code units**
(helper **0x4266b0**, caller **0x404e88..0x404e91**), obtains the temporary
string, and copies an encoded byte representation directly to prefix+8
(**0x404ea0..0x404eba**). It adds the encoded-byte length to the payload length
(**0x404ebf..0x404ed3**) before transmit call **0x404efd**.

The conversion helper **0x426e30** receives mode **0x118**:
low bits **0x18** select `WideCharToMultiByte` codepage **0** (host ANSI codepage),
and flag **0x100** suppresses the trailing null (**0x426e85..0x426ef3**).
Length helper **0x426650** with mode **0x18** obtains conversion length and
subtracts the terminating null (**0x426685..0x4266a8**).

Therefore, for **ASCII inputs** the tail is the first at-most-six characters,
without a terminator or additional length byte. Examples from isolated tests:

| Input | Observed payload for start 6000 / end affff |
|---|---|
| Null / empty | `31c40060000affff` |
| `A` | `31c40060000affff41` |
| `ABC123` | `31c40060000affff414243313233` |
| `ABC123XYZ` | `31c40060000affff414243313233` |

**Limit:** non-ASCII conversion is host-codepage-dependent. Six UTF16 code
units need not produce six encoded bytes and may split surrogate pairs. No
claim is made about non-ASCII handling, normalization, ECU-side interpretation,
or whether a real ECU expects this optional field. The source field's full
origin/validation and accepted contents remain unresolved.

## Subsequent origin analysis

[7SM-ui-origin.md](7SM-ui-origin.md) now traces where the erase-tail string
comes from: dialog component **0xb** (`WLoad1`, caption `Only 6 characters`)
fills the object field at **0x4017e4..0x40181b** in the main form's
command dispatcher, and case 5 of that dispatcher creates the worker thread
(entry **0x405acc**) that reaches program scheduler **0x406aa6** at
**0x406771**. The tail is runtime UI state, not image data. Component
semantics (input vs static) and ECU-side meaning remain open.

## Status-query builders

[V] Helper **0x403615** constructs **33 selector**, storing bytes at
**0x40362a / 0x403637**. Its callers supply **c4** after erase
(**0x402455..0x40245f**) and **c5** after program (**0x402b2e..0x402b38**).
Isolated builder checks confirm **33 c4** and **33 c5**, stopping before
transmit **0x403fdd**. This resolves the transmitted query shape, not full
polling, response parsing, timeout handling or successful completion.

## Verification boundary and coverage delta

```
python verify_7sm_prelude_erase.py /path/to/GuzziOnBoard
```

`7sm-prelude-erase-results.json` records **nine cases**, hashes, entry/stop VAs
and conversion-stub calls. All cases stop **before** transmit helper 0x403fdd.
The fixed prelude uses an explicit byte-copy stub; status builders bypass only
the runtime prologue. Erase tests additionally replace string reference/temp
allocation and substring machinery. The original string comparison, header
construction, conversion-helper control flow and length arithmetic execute.
`WideCharToMultiByte` is replaced by explicitly **ASCII-only** semantics;
no Windows API runs. These tests are not independent validation of the runtime
substring/conversion helpers or a non-ASCII Windows environment. Their
implementation was inspected statically; assumptions are disclosed in JSON.

The earlier FOLLOWUP.md “unknown 0x404820” gap is now narrowed to semantic and
independent acceptance questions. The optional erase tail has an ASCII-scoped
transcription/test, not a universally fixed maximum six-byte field. Earlier
7SM transform work remains in transfer_transform.py and its 270-case verifier.

Still open: full session/status/error graph; optional-field origin and ECU
meaning; selector-to-firmware security mapping; physical sector geometry;
independently accepted seed/key and memory exchanges; checksum confirmation
against an authorized stock read. No ECU was accessed and no write capability,
flasher or production provider was added.


### Subsequent status-loop analysis

[7SM-status-loops.md](7SM-status-loops.md) now resolves the two local completion
loops, including wrong-selector terminal failure, -2/21 resend and the strict
>60000 elapsed check. It supersedes only the polling-policy unknown above;
parser/caller semantics and independent ECU acceptance remain unconfirmed.

### Subsequent session-graph analysis

[7SM-session-graph.md](7SM-session-graph.md) assembles this report's wrappers,
the status loops' pollers, and the session order's flow into one verified
control-flow graph: the single scheduler call `0x406771` gated on
`object+0x73 == 1`, every write-phase gate (including the chunk-flag
`0x1c(%esp)` abort-before-`uploaded!` at `0x406cce..0x406ce0`), and the two
error classes. It supersedes no measurement here; it pins the edges between
them.
