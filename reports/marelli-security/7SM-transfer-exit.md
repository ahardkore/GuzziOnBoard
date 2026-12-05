# 7SM post-chunk helper identity and caller failure gate

[V] = artifact/static and isolated original-code verification this session.
[C] = closes a previously unidentified helper. Not independently accepted ECU
traffic, and not a production transfer/programming procedure.

Artifact: `IAW7SMWriter_V0.08.exe`, SHA256
`e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249`.
Archive identity and PE section map: `expanded-provenance.json`.
Exact code: `IAW7SMWriter_V0.08-transfer-exit-excerpts.txt`, supplemented by
`IAW7SMWriter_V0.08-receive-parser-excerpts.txt`.

## Previously unidentified helper 0x406a27

[V/C] The helper called after the chunk loop at **0x406cc1** builds a single
byte **37** at **0x406a3a**, then invokes transmit **0x403fdd** at
**0x406a5f**. The other arguments are handle, mode **2**, payload length **1**,
target **f1**, flag **0**, trailing delay argument **10**. This identifies it
as the host's transfer-exit-shaped request builder, not a proof of ECU-side
completion or programming semantics.

The transmit return value is not checked. The function calls the original
receive parser **0x403770** at **0x406a85**, with shared output **42fa1c**,
requested service **37**, target **f1**, timeout argument **1000**.

[V] It returns **1 only when the parser returns exactly zero**
(**0x406a8a..0x406a97**), otherwise 0. With the previously traced parser,
a checksum-valid positive service **77** carrying **no following data bytes**
returns zero and meets this host condition. Positive responses carrying one
or more output bytes fail this wrapper. Negative, checksum-failure and timeout
results fail immediately. There is **one receive call**, no pending retry
branch or resend in this helper.

## Caller gate after the chunk loop

[V] At **0x406cb3**, caller writes global **42f7e8 = 1**, then calls the
helper at **0x406cc1**. It checks helper failure at **0x406cc6..0x406cc8**,
branching to failure target **406d56** on zero. Only after a successful helper
return does it test its pre-existing chunk-failure local at stack+**1c**
(**0x406cce..0x406ce0**).

Therefore this caller reaches the 37 request even when that chunk-failure
local is already set, provided control reaches **406cb3**. A successful
37 acknowledgement does **not** erase the earlier chunk failure: it still
branches to **406d56**. The pass condition for reaching **406ce2** is both:

- transfer-exit helper returns nonzero;
- prior chunk-failure flag equals zero.

The exact global assignment is verified; the semantic role of **42f7e8** is
not established here. Neither 406ce2 nor 406d56 is claimed to be the whole
program's final result: these are **continuation/failure branch targets**.
Tests stop at those boundaries, before GUI/session/programming code beyond
the gate. They do not enter from or execute the preceding image-transfer loop.

## Eighteen offline cases

`verify_7sm_transfer_exit.py /path/to/GuzziOnBoard` executes six response
scenarios directly through the original wrapper+parser, then repeats each
from caller **406cb3** with synthetic prior chunk-failure flags **0 and 1**.
`7sm-transfer-exit-results.json` records **18 cases**.

| Synthetic receive scenario | Parser return | Wrapper result |
|---|---|---|
| `01 77 78` (valid zero-output positive) | 0 | 1 |
| Positive 77 + one output byte aa | 1 | 0 |
| Positive 77 + two output bytes aa 78 | 2 | 0 |
| Negative 7f 37 78, valid checksum | -2 | 0 |
| `01 77 00` (bad checksum) | -3 | 0 |
| Empty queue to inactivity timeout | -99 | 0 |

These streams are invented test vectors, **not captures**. The test verifies
one stubbed-send payload **37** and one original parser call in every case.
In the caller cases the same request is observed with either prior-failure
flag, and branch destination matches the two-condition gate above. Stack
cleanup and the global assignment are also asserted.

Transmit is replaced by a capture stub that returns **zero without sending**;
a synthetic zero-output positive can still make the wrapper return 1. This
confirms the unchecked send return, not successful transmission. Availability,
read, clock, sleep, receive logging, byte-store runtime and prologue are stubbed
as disclosed in JSON. Clock advances 100 ms per call; there are no real-time
or Windows API effects. Erase/program/data-block entry points are forbidden
in this verifier. No PE startup, ECU operation or flasher runs.

## Coverage delta and unknowns

This resolves the **406a27 identity and local post-chunk gate** left open in
`7SM-block-ack.md`. Together with earlier prelude, data-block, status and parser
work, it adds host-side completion evidence but does not independently confirm
ECU acceptance. Still open: complete session/caller cleanup ordering, real
buffer/state provenance, request/response timing on hardware, physical sector
layout, firmware/security-selector mapping, independent accepted seed/key
pairs and checksum/stock-read comparison. The family's definition of done
remains unmet; vendor code and its emulation are one source of evidence.
