# 7SM: which tool contains which seed→key arithmetic

[V] `verify_7sm_key_paths.py` → `7sm-key-paths-results.json`. Static only;
every hash is checked against `expanded-provenance.json` before anything is
read, and no seed is invented.

## The question

The published 7SM note (`REPORT.md`, `seed_key.py`) describes **two** 32-bit
rotate/XOR algorithms selected by `0x42f80c`, and the reader was cited as
corroborating **variant 1** only. It was not stated why. This closes that.

## What the artifacts contain

| tool | `rol`/`ror` in code | 4-word 16-bit state blocks | `0x402caf` (v1) | `0x403190` (v2) | `0x403b56` (16-bit) |
|---|---|---|---|---|---|
| `IAW7SMWriter_V0.08` | **6** | 2 | **call target** | **call target** | inside 32-bit function (not an entry) |
| `IAW7SMReader_V0.03` | **0** | 1 | not a call target | not a call target | **call target** |
| `IAW7SMEEPROMTool_V0.01` | **0** | 0 | not a call target | not a call target | not a call target |

The EEPROMTool's zero rotation count is real, but it is not a zero-arithmetic
tool: its derivation is `idiv`-based at **`0x403d8f`** (see the last section).
A `rol`/`ror`/`imul` census cannot see it.

`0x403b56` in the writer is simply inside the variant-1 body, so the address
coincidence in earlier notes is not a shared routine.

Reader: the only call to `0x403b56` is at **`0x403916`**, and it is handed
`&key`/`&seed` **stack locals**, not the writer's four DWORD byte slots. The
routine works on a private 4-word area (`0x421c20..0x421c26`), which is why it
reads as "16-bit" — it is a word-oriented mixing routine, not the 32-bit
rotate/XOR pair.

## Consequence — a real asymmetry, stated plainly

* The **writer contains both** selector-1 and selector-2 arithmetic
  (`0x402caf`, `0x403190`), matching the two selector values it can reach.
* The **reader contains only one** arithmetic routine (`0x403b56`) plus four
  `0x27` builders (`0x401c7b` subfunction 2, `0x40364b` subfunction 1). It has
  no rotate/XOR pair at all.

So the reader cannot corroborate variant 2, and — more usefully — it shows the
two utilities are **not the same key implementation**. Earlier phrasing that
treated "reader variant 1 = `0x403b56`" as corroboration of `0x402caf` should be
read as *a different algorithm*, not the same one at a different address.

## What this does not say

* Which variant a given ECU expects is still selected at runtime by `0x42f80c`
  (`21 b0` answered → 1, `1A 80` fallback → 2); nothing here changes that.
* EEPROMTool has no rotate/XOR and no 16-bit state block, so its key path is
  not one of the three named routines. Its `0x27` builders exist
  (`0x402ed1` at subfunction `0x27/xx` with caller `0x403802`, `0x403f2c`
  with caller `0x403531`) and both push a 4-byte value for the key tail.
  **Corrected:** the routine that computes those four bytes is at
  **`0x403d8f`**, called once (from `0x403696`). It uses `idiv`, not `rol`,
  which is why the earlier rotate/`imul` census missed it. It reads a 16-byte
  record and writes four dwords:

      d0 = ((([rec+0xc]<<8)|[rec+8]) & 0xffff) // 0xb2   & 0xff
      d1 = ((([rec+0x0]<<8)|[rec+4]) & 0xffff) %  0xc8   & 0xff
      d2 = 0x75
      d3 = 0x31

  `verify_7sm_eeprom_key_math.py` asserts the exact instruction sequence and
  checks 131 synthetic records against a re-implementation. It does not write
  the record, has no seed input, and the `27 02` exchange **copies its own
  four tail bytes out of the response buffer** (`0x403fb8..0x404015`), so the
  `0x75 0x31` pair must not be read as the wire tail. That is a genuine
  finding, not a third copy of `0x402caf`/`0x403190`; whether the ECU accepts
  it remains unconfirmed.
* No seed→key value is produced, compared or stored anywhere in this verifier.
