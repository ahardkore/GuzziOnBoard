# 7SM Writer 0.08: utility selector origin, not firmware mapping

[V] Static/original-code synthetic verification of SHA256
`e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249`.
PE maps/source identity: `expanded-provenance.json`. Exact instruction evidence:
`IAW7SMWriter_V0.08-selector-excerpts.txt`.

## Selector origin in this caller

[C/V static] Global **42f80c** is set to 1 at **406007** before the initial
connection-result test. A later query **406fae called at 406094** determines
which subsequent branch executes:

- Nonzero query result: **40609b** falls through; selector is set to **1 at
  4060a1**. The caller then performs substantial display/identity work.
- Zero query result: **40609b -> 406582**. This fallback calls another query
  helper **403b27 at 406594** with selector80, processes its temporary string,
  and unconditionally sets **42f80c=2 at 4065bd**, irrespective of the fallback
  helper's result. Both flows converge at **4065c7**.

This is a utility **query-result fallback**, not an exact firmware identity
predicate. These three are all direct stores to this global found in the
supplied full Intel disassembly. Indirect writes/complete caller execution
are not ruled out by that search. Do not label algorithm2 as a particular
firmware family based on the branch alone.

## Query 406fae..407055

[V] Query builds **21 b0** at **406fc1..406fc7**, sends at **406fec** via
403fdd (transport2, targetf1, mode10 decimal), then unconditionally calls
parser403770 at **407012**, requesting service21, targetf1, timeout1000ms.
It ignores send result. Signed parser result **>=43 hex /67 decimal**
(**40701f..407022**) copies exactly **67 bytes from response+1**, through
copy helper4270c0 at **40703d**, and returns1. Lesser tested counts return0.
There is no local check of the echoed b0 or firmware text in this helper.

The exact count boundary must not be normalized to a guessed record length:
copy67 from base+1 touches through base+67. The parser's returned positive
count and actual fresh-output extent require integration to establish whether
the last copied byte is freshly received at count67. The synthetic test
supplies all source bytes and does **not** assert they came from a valid frame.

## Key dispatch 405168..4051a3

[V] Selector1 calls **402caf at 405182**; selector2 calls **403190 at 40519d**.
Any other tested selector (0,3,ffffffff) calls neither key entry in this slice.
These are the already transcribed two pure algorithms; their arithmetic is
not rederived. The original dispatch slice is executed with key-entry stubs
that assert both pointer arguments and callee stack cleanup.

`verify_7sm_selector.py` / `7sm-selector-results.json` adds **17 cases**:
12 original-query cases (send0/1 x parser -2/0/1/66/67/68 decimal), and five
original key-dispatch cases. The query stubs runtime427f80, send403fdd,
parser403770 and copy4270c0; dispatch stubs the two key entries. Guarded
destination bytes, copied count, result and final stack are asserted. No
transport, original parser, fallback-string conversion or complete enclosing
caller runs. Existing parser tests remain separate, not end-to-end proof.

[C] This narrows the previously open selector-mapping problem: the vendor
caller's source is now identified, but its relationship to actual firmware
identities/response support remains unconfirmed and not fully statically
resolved. Second independent accepted evidence is deliberately deferred,
not replaced by these same-artifact tests.

## Reading of the two values

[V] `0x42f80c` is written unconditionally to 1 at `0x406007` before the probe
result is tested (`0x406011`), so every startup begins at **1 = normal startup**.
It stays 1 when the `21 b0` firmware-text query answers (`0x4060a1`), and becomes
**2 = identity fallback** at `0x4065bd` when the query returns zero and the
`1A 80` identity comparison (`0x408080`) does not match the expected cell. The
two values also select the seed→key arithmetic at `0x405168..0x4051a3`.

Neither the artifact nor this research names a motorcycle model or firmware
family for either value. See [7SM-session-order.md](7SM-session-order.md) for
the full ordered request/log flow around these sites.

## Late correction

[V] The 0x1FA jump-table gate lives at `0x4054db..0x405715` and is *not*
conditional only on `obj+0x73 == 1`: with the flag at 0 the same words are
checked on a different stride, and a wrong word raises the
`This file is not a plain 7SM image!` dialog in both flag states. Exact cases:
`7sm-selector-origin-results.json` (`jump_table_cases`).
