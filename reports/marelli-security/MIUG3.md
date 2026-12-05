# MIU G3: caller correction and memory windows

**This corrects the security-path interpretation in FOLLOWUP.md.** Earlier
three-binary arithmetic agreement remains valid as arithmetic evidence only.
[V] below means checked against authorized vendor binaries and/or isolated
synthetic emulation, not accepted ECU access. [C] marks corrected scope.

## Provenance

Archive/member hashes, manifest matches, source commit and PE section maps
are in `expanded-provenance.json`. The three new `*-memory-caller-excerpts.txt`
files retain exact instructions for the VAs below. No original executable is
redistributed. Only the owner-authorized repository mirror was used.


| PE | SHA256 |
|---|---|
| IAWMIUG3EEPROMTool_V0.02.exe | `1978d2ad23a5ae9ea086876cff0a5f1d277852113c24c9ba3c248715035efa5c` |
| IAWMIUG3Reader_V0.05.exe | `bd2d9096544ab14b19ad14d4b740c4153eca9c00598446704f71c400a952f69a` |
| IAWMIUG3Writer_V0.06.exe | `4774de85239504d021a0a9f934e6b04c9f679833f1798b1aa09f721dec2e3248` |

## Security: distinguish the located reader/EEPROM path from writer

[C] Reader **0x40245d** and EEPROM tool **0x40265f** contain the same mixing
arithmetic previously transcribed from writer **0x403218**. However, the located
reader and EEPROM security orchestrations do **not** call those entries:

| Tool | Located key call | Target | Function |
|---|---:|---:|---|
| Reader 0.05 | 0x403f0f | 0x4028a0 | unsigned division/remainder with suffix 37 54 |
| EEPROM 0.02 | 0x404098 | 0x402961 | same |
| Writer 0.06 | 0x40349a (wrapper 0x403471) | 0x403218 | earlier MIUG3 mixing function |

No direct callers of the reader/EEPROM mixing entries were located in their
disassemblies. This does not prove they are unreachable by every mechanism.
It does mean that their mere presence cannot corroborate the algorithm used
by the located reader/EEPROM security path.

[V] For four received unsigned bytes b0..b3, the reader/EEPROM called function is:

```
key[0] = ((((b3 << 8) | b2) // 0xb1) & 0xff)
key[1] = ((((b0 << 8) | b1) % 0xc8) & 0xff)
key[2:4] = 37 54 (hex)
```

Both word inputs are unsigned16 before signed32 IDIV. This equals the previously
recovered MBC1 reader function, so `mbc1_reader_key_from_seed` is reused as an
arithmetic implementation, **not as proof of ECU-family equivalence**.
`verify_five_x_key.py` now includes these two entries: 1,003 synthetic seeds
each; six entries total / **6,018 comparisons**. Hashes and results are in
`five-x-key-results.json`. No arithmetic helpers are replaced for these entries.

Reader requests subfunction **09** at **0x403da0..0x403daa**, then submits **0a**
at **0x404071..0x40407b** through its key wrapper 0x4020b8. EEPROM likewise
uses **09** at **0x403f29..0x403f33**, **0a** at **0x4041fa..0x404204**.
The writer's previously traced **01/02** path and mixing arithmetic remain
separate. Do not label these as a single family-wide security level.

[V] Writer delay helper **0x414527** ultimately jumps through **0x42bfbc =
KERNEL32.Sleep**, after optional `timeBeginPeriod(1)` through **0x42c294**.
This resolves the earlier unit caveat: the **100** before writer submission
(0x406043) and **1500** failure delay (0x40606e) are milliseconds. No OS API ran.

Independent confirmation remains missing for every path: obtain an authorized
accepted challenge/key/positive-response capture with ECU identity and security
subfunction, or an independently sourced ECU implementation. Identical vendor
code is not independent evidence.

## Flash reader: explicit address window and a misleading return

[V] Routine **0x4026b6** requests setup selector **0x23** through 0x403cb6
(call **0x4026dc**), producing **35 23**. It starts requests at **0xc00000**
(**0x4026e9**) with count **0xf0** (**0x4026c5**) and helper **0x402310**
(call **0x402709**). The helper builds:

```
36 23 address_be24 count_u8
```

Fields are stored at **0x402323..0x40236f**. Receive result is compared with
count+5 at **0x4023c1..0x4023cd**; that is not a full response-parser specification.
Caller copies from **0x423b25**, response base 0x423b20 + 5, into successive
image offsets (**0x402712..0x40272e**).

[V] End cap **0xc80000** and remaining-byte adjustment are at
**0x402769..0x402785**. Therefore the request-visible window is
**[0xc00000,0xc80000)**, with file offsets **[0,0x80000)**. Complete traversal:
**2,185 blocks**, normally 240 bytes; final address **0xc7ff80**, count **128**.
This upgrades the old allocation-only observation, but does not identify
physical flash sectors, erase sizes, or aliasing.

[V/C] The function unconditionally stores return value **1** at **0x4027df**.
This overrides failure handling: setup failure jumps there directly; three
consecutive failed block calls exit to it as well. **A true return from this
utility routine does not establish that a complete image was read.** This is
host control-flow behavior, not a finding that an ECU accepted any request.

`verify_miug3_read_loop.py` runs the complete isolated routine with synthetic
setup/block responses, memory-copy/UI/prologue stubs, and no transport/OS:

| Synthetic scenario | Block attempts | Copied bytes | Return |
|---|---:|---:|---:|
| Complete success | 2,185 | 524,288 | 1 |
| Setup failure | 0 | 0 | 1 |
| Three failed blocks | 3 | 0 | 1 |
| Two failed blocks, then success | 2,187 | 524,288 | 1 |

Complete runs compare every destination offset, count and final byte. Failure
runs demonstrate why file allocation or a success return cannot independently
validate coverage. The tests do not validate the real receive helper.

## Writer: narrower requested window and block builder

[V] Routine **0x403028** passes address **0xc20000**, mode **03**, length
**0x60000** at **0x40307d..0x403090** to builder **0x402f19**. Payload:

```
34 c2 00 00 03 06 00 00
```

Requested range **[0xc20000,0xc80000)** is a subset of the reader window.
Do not treat a 0x80000-byte file as proof the writer requests all of it.

Block builder **0x40282a** emits **36 data[n]**, copying from image base + offset
via runtime copy helper **0x425a40** (call **0x402855**); no address/counter is
added in this builder. A synthetic four-byte test emits `36 00 01 02 03`.
Caller sends an initial **8-byte** block (**0x4030c3..0x4030d7**), then advances
its source offset by eight and uses local capacity **0x7f**, decrementing it to
**0x7e = 126 data bytes**, with a final remaining-byte cap
(**0x4030ed..0x40313e**). These are static fragments of the utility path, not a
complete or verified programming sequence. Image preparation, erase/status
semantics, and prerequisite branches remain incomplete. No flasher is supplied.

## EEPROM tool: logical 4-KiB region

[V] Read routine **0x402d2e** requests **35 22** (call **0x402d4c**), iterates
logical offsets **0..0xfff** (**0x402d59..0x402d6c**) in **32-byte** steps
(**0x402e24**), and calls helper **0x402512** at **0x402d8b**:

```
36 22 offset_be24 count_u8
```

Last request is `36 22 00 0f e0 20`; copy source is response base + 5
(**0x402daa..0x402db1**). This specifies **128 logical chunks / 0x1000 bytes**,
not physical EEPROM organization or erase geometry. This loop is statically
traced; it was not given the full-loop emulation applied to the flash reader.

[V] Write-side setup builder **0x402a22** emits **34 24**, called from
**0x40243f**. Block helper **0x402be3**, called **0x402482**, constructs:

```
36 24 offset_be24 count_u8 data[count]
```

Data copy call **0x402c5a**; transmit call **0x402c84**. Its caller uses 32-byte
chunks over 0..0xfff (**0x402456**, **0x40246a**, **0x4024f9**). These write-side
claims are static plus isolated builder tests **stopped before transmit**;
not a capture or successful EEPROM programming claim.

## Tests, coverage, and unknowns

```
python verify_five_x_key.py /path/to/GuzziOnBoard
python verify_miug3_memory_builders.py /path/to/GuzziOnBoard
python verify_miug3_read_loop.py /path/to/GuzziOnBoard
```

The memory-builder script checks **nine cases**, stops before transmit helpers
0x401bfe / 0x402370 / 0x401d17, and explicitly stubs only runtime prologues and
byte-copy helpers where needed. It includes first/last flash reads, download,
flash block, EEPROM setup and read/write blocks. JSON outputs disclose hashes,
hooks and synthetic payloads. No entrypoint, device, receive path or OS API runs
in those builder checks.

| Item | Current evidence | Still needed |
|---|---|---|
| Security | Writer mixing path; distinct reader/EEPROM 09/0a division path | Independent accepted pairs with matched identity/level |
| Session/timing | Located security calls, writer delay units resolved; outer session/prerequisite/status graph now traced ([MIUG3-orchestration.md](MIUG3-orchestration.md)) | Accepted capture; ECU-side semantics of the traced graph |
| Flash window | Reader c00000..c7ffff; writer c20000..c7ffff | Physical sector map / independent accepted reads |
| EEPROM window | 0x1000 logical bytes, 32-byte chunks | Physical organization and independent capture |
| Block sequence | Builders tested; outer orchestration (erase `31 02`, upload `34 c2...`, checksum `31 01`, teardown `20`/`82`) now statically traced | Complete verified erase/program/status flow with an accepted capture |
| Checksum | [R] prior result unchanged; not rederived here | Independent stock-read validation |

No family meets the independent-evidence definition of done. No XDF definition
was used. No write capability was enabled.
