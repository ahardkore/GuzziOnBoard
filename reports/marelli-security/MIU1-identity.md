# MIU candidate: identification gate and fixed-length record copy

[V] Static/original-code synthetic evidence, not a real ECU response.
Artifact: `IAWMIUWriter_V0.01.exe`, SHA256
`c7e37a07bc447b00be993a8471272e6b23bf62b47bd9e7c1be263696bbe4fe36`.
Source identity/PE section map: `expanded-provenance.json`. Exact instructions:
`IAWMIUWriter_V0.01-identity-excerpts.txt`.

## Helper 402eba..402f60

[V] The caller at **404912..40491a** passes destination **object+8** and a
handle. The helper constructs **21 80** at **402ecd..402ed3**, sends via
**40282c at 402ef8**, then unconditionally calls parser **4067b4 at 402f1e**:
response buffer **42d8c0**, service **21**, target **f1**, timeout **1000**
(decimal). No send-result test, retry or delay occurs in this helper.

Unlike the setup helpers, this helper accepts parser result **exactly 3e hex
(62 decimal)**, tested at **402f2b..402f2e**. On that result alone:

- **402f30..402f48** calls wrapper **425fc0** to copy **3d hex / 61 decimal**
  bytes from **42d8c1** (response buffer+1) to the caller's destination;
- **402f4d** sets initialized result local to 1;
- **402f60 ret 8** returns Boolean 1, otherwise 0.

[V/static] The helper does **not** check the first response byte equals 80,
validate ASCII, validate an ECU family substring, or append a terminator.
These statements apply only to this helper, not the parser or later caller.
The copy wrapper calls imported MSVCRT `memcpy` via **4073a5 / IAT 42bf2c**
(**425fc0..425fdd**). It is a byte copy, not a string conversion.

## Why this matters to the earlier identity guard

[V/static] **40491f..404921** branches straight to **404dc5** when helper
402eba returns zero. Thus a parser length other than exactly 62 skips the
following identity display/guard code and enters the previously documented
session gate. It does **not**, by itself, authorize or prove a completed ECU
transaction: subsequent session, reopened-handle, security and range gates
still exist.

When the helper returns one, the caller sets object+45=1 at **40492b**, then
uses the copied record in UI/conversion calls. The earlier guard constructs
a six-character temporary from **object+13** at **404c64..404c78** (input flags
18 hex, count 6), then compares with literal `IAWMIU` at **404c82..404c98**.
Since object+13 is eleven bytes after the helper's destination object+8,
this locates the candidate identity source at **record byte offset 0b hex**.
Actual conversion semantics/codepage and full caller-path execution remain
open. The earlier comparator tests injected their temporary; this new work
must not be represented as a completed original conversion-to-guard test.

## Twelve bounded synthetic tests

`verify_miu_identity.py /path/to/GuzziOnBoard` executes **402eba** through its
real return, including original copy wrapper **425fc0**, with explicit hooks:

- **426d90** runtime prologue;
- **40282c** synthetic send, recording/checking payload and all arguments;
- **4067b4** synthetic parser, supplying arbitrary response memory and result;
- **4073a5** imported `memcpy`, modeled as a byte copy with cdecl cleanup.

The matrix is send result 0/1 x parser result -2/0/1/61/62/63 (decimal).
All twelve call send once and parser once. Only 62 copies 61 bytes and returns
one. All other cases preserve the destination sentinel despite populated
response memory. Surrounding destination guards remain intact; final stack
cleanup is asserted. The test record includes NUL and non-ASCII bytes to
ensure the modeled import is not accidentally treated as a text operation.

`miu-identity-results.json` records these cases. No serial, file, OS or ECU API
executes. A parser stub producing 62 does not establish that any real response
is accepted. Parser integration, record authenticity/format, full identity
conversion, firmware applicability and independent transaction confirmation
remain unresolved. No independent family-confirmation status changes.
