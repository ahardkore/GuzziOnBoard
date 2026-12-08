# A01 programming: deeper search, recovered library and static reverse engineering

> **Session follow-up:** [tuner-source / target-byte replay](TUNING_A01_TUNER_SESSION_RE.md) adds wake,
> ordered entry, 3,098 exchanges and a correction: normal writer keepalive can
> restore `0096/0096` **before** checksum verification. Earlier block-only marker
> retention does not establish retention across the complete client flow.

Date: 2026-12-07. Target: **Honda CBR1000RR / 38770-MGP-A01**, not an arbitrary
Honda or another `A01` part number.

## Current answer

**A01 programming is not honestly closed yet.** This pass recovered an important
missing source dependency, strengthened the binding to the exact firmware and
reproduced unsafe failure behavior in the original library. It did not recover
an A01 programming handler or an attributable A01 programming transaction.
A runnable generic writer or a simulator with invented positive replies would
not resolve those unknowns.

This is not a claim that programming is impossible: a commercial product lists
38770-MGP-A01 support and separately offers a non-guaranteed Honda recovery
service. That establishes a vendor claim, not an accessible wire contract or
proof that recovery always works. [1](https://www.woolichracing.com/products/honda/cbr1000rr/2013/2013-honda-cbr1000rr-ecu-flashing.aspx)

## Executed deliverables

- Six new repository queries, a separate `eculib in:name` query and seven code-
  search requests, including pagination through all 30 indexed exact-part hits.
- **23 selected artifacts verified** by size, Git blob SHA-1 and SHA-256.
- Original eculib 1.0.9 located at the exact commit referenced by an already
  reviewed repository's gitlink.
- Exact-image source-ID/firmware-marker observations and a narrow GNU-backed
  long-branch decoder, not a guessed complete disassembler.
- **11 actual selected-method replay scenarios**, explicitly using synthetic
  already-parsed replies, with a bounded harness exposing nontermination.
- **36 targeted tests passed**: 12 new RE tests, 15 writer regressions and nine
  capture-contract regressions. This is not a new all-experiment suite count.

Artifacts:

- [Discovery ledger](../experiments/tuning-installers/a01-programming-discovery.json)
- [23 pinned inputs](../experiments/tuning-installers/a01-programming-inputs.json)
- [Read-only static/replay audit](../experiments/tuning-installers/a01_programming_re.py)
- [Saved observations](../experiments/tuning-installers/a01-programming-evidence.json)
- [12 regression tests](../experiments/tuning-installers/test_a01_programming_re.py)

No full application, USB/serial driver, MCU emulator, vendor executable or ECU
programming command ran. No tune or outgoing hardware command file was emitted.
Only selected hash-checked offline method bodies execute in the replay harness.

## 1. The missing dependency is available

The pinned tree of
[WiseNoodle/honda-moto-ecu-suite at 85431bd8](https://github.com/WiseNoodle/honda-moto-ecu-suite/tree/85431bd831b2c50a640fac35dccf36c09df20c07)
contains an `eculib-source` **gitlink**, not a normal directory. Its target is:

`de0a28a85cd483f05dbba85585378ec4ab7210ff`.

The pinned parent tree has no `.gitmodules` entry to resolve the origin URL.
Searching repository names located
[Pongmi04/eculib at exactly that commit](https://github.com/Pongmi04/eculib/tree/de0a28a85cd483f05dbba85585378ec4ab7210ff).
Its `setup.py` declares version **1.0.9** and points to the historical
MCU-Innovations project. The matching commit, not a similar repository name,
is the basis of the recovered dependency relationship. This does not prove
Pongmi04 is its original author or independently confirm hardware support.

Two additional versions were pinned for comparison:

- [we711111/eculib at ae898795](https://github.com/we711111/eculib/tree/ae8987957ddf906642eea53821bd183577157bb4)
- [PhatDatPQ/eculib at 7921cc46](https://github.com/PhatDatPQ/eculib/tree/7921cc46551fd26d487ec778e8822ace4777899e)

The latter contains visibly problematic decompiler-style control flow in
`send_command`. The clean 1.0.9 source is therefore valuable for understanding
ancestry, but differences between versions are not resolved by assuming either
one exactly describes A01 firmware behavior.

### Recovered source-level contract

The clean source specifies write/recovery initialization sequences, erase
commands, a polling command and post-write commands. Its parser checks response
types using low-nibble mapping for a one-byte request type; this is stronger
than the older standalone writer's parser audited previously.

For erase polling, `do_erase_wait` looks at parsed response payload byte 1 and
exits on zero. It does not provide a bounded poll count. For finalization,
`do_post_write` sends subcommands 09/0A/0C/0D and returns true only when the final
parsed payload byte 1 is `0x0F`.

These are **what the source expects**. They are not newly captured positive
responses from an A01 ECU. In particular, a library boolean is not a full-image
readback comparison, and the finalization status does not independently prove
that every intended byte was stored.

## 2. Exact A01 firmware binding strengthened

The pinned
[TunerPro-HondaECU ID table at faecb891](https://github.com/AlexDev-TH/TunerPro-HondaECU/blob/faecb891fd1f009b11fc0ce752cc173b5e41f096/src/ecmids.inc)
maps `38770-MGP-A01` to five-byte ECM ID **`01 00 F3 04 01`** and checksum
offset decimal 262136 (`0x3FFF8`). Its other unprovided fields remain `-1`;
this audit does not turn them into a proven read/write start address.

In the already pinned 256 KiB stock image:

| Observation | Exact result |
|---|---|
| SHA-256 | `c0fb37e60fbf38a8479166a5ef9ca0fdcc8b4f7c37de97f9dadaab1db0da0764` |
| Source-declared ECM-ID byte pattern | One occurrence at **`0x29089`** |
| ASCII firmware marker | `MGPA107`, one occurrence at **`0x3FFDE`** |
| Whole-image additive residue | Zero modulo 256 |
| First instruction-sized word | `FF000048` |

This is a source-table-to-file-content join, not a live hardware identity
query. A matching byte pattern does not by itself establish that the code at
that address serves an identification reply, or that every ECU with the same
reported ID has identical firmware.

Literal strings from older client initialization (`HelloHo`, `wAreYou`, `PGM`,
`-FI`) were not found as contiguous strings in this image. That absence is not
proof the commands are unsupported: values can be compared as immediates,
split constants, transformed data, or reside outside the supplied image. No
security or programming semantics are inferred from a string-search miss.

## 3. Narrow static firmware reverse engineering

Rather than reuse a heuristic CPU label as proof, this pass pins GNU binutils
M32R encoding and displacement semantics from
[36d26e12](https://github.com/RTEMS/sourceware-mirror-binutils-gdb/tree/36d26e1210fd37d328188a7732b113dce0ba73d3):
`cpu/m32r.cpu`, `opcodes/m32r-opc.c`, and `opcodes/m32r-desc.c`.

The source defines long `BRA` and `BL` encodings with high bytes `FF` and `FE`,
and a signed 24-bit displacement multiplied by four and added to the current
PC. The independent restricted decoder implements **only these reviewed forms**.
It rejects other opcodes and unaligned PCs; tests include negative displacement
and range/type failures.

Conditioned on a big-endian M32R interpretation, the first word at image offset
zero decodes as **`bra.l 0x120`**. Other aligned patterns in the first 256 bytes
also point inside the image, including offsets `0x10 -> 0x6054`,
`0x20 -> 0x6068`, and `0x30 -> 0x607C`.

This gives reproducible entry/vector-like branch observations. It is **not** a
recovered programming dispatcher, a complete control-flow graph, proof of the
exact MCU part, emulation of its flash controller, or proof that a branch-like
pattern encountered in data is executable. The report leaves programming-
dispatch recovery and bootloader emulation false.

The installed GNU `objdump` supports x86 targets, not M32R. No unsupported
architecture disassembly was reported as a completed analysis. The restricted
source-backed decoder is intentionally narrower than a full disassembler.

## 4. Actual original methods reproduce unsafe failure handling

The audit verifies source bytes, extracts only `do_init_write`,
`do_init_recover`, `do_erase`, `do_erase_wait`, and `do_post_write` from the clean
library AST, and executes their unchanged method bodies with in-memory stubs.
No module imports or driver setup from the downloaded code execute. Delays are
recorded or suppressed; no physical timing is reproduced.

| Synthetic parsed-reply scenario | Actual selected-method behavior |
|---|---|
| Every write-initialization reply missing | Issues all five calls, returns `None` |
| Every recovery-initialization reply missing | Issues all five calls, returns `None` |
| Every erase reply missing | Issues all six calls, returns `None` |
| Poll returns status zero | Sends poll and follow-up status request, returns `None` |
| Poll returns persistent status 1 | Continues until the harness stops it after eight calls |
| Poll returns persistent `0xFA` | Same unbounded source loop; no error interpretation in this method |
| Poll reply always missing | Same unbounded source loop |
| Post-write final synthetic status `0x0F` | Returns true after four calls |
| Post-write final synthetic status zero / `0xFA` | Returns false |
| Post-write final reply missing | Returns `None` |

The missing-poll branch assigns `cont = -1`; negative one remains truthy in
Python, so it does not terminate the loop. The bounded exception belongs to
the **harness**, not an upstream timeout feature. This is an actual replayed
source defect, not a prediction that every ECU or interface will hang.

Likewise, the fixture's payload bytes and status values are invented. The
parser, raw frames and hardware are outside this particular replay boundary.
In the absence of a reply, there is no evidence that an erase/write did not
happen; retrying blindly can repeat an operation whose result is unknown.

A later source revision adds a pre-finalization status check and changes
initialization/erase sequencing. A static comparison is useful, but version
differences and a simulator derived from those expectations cannot decide
which sequence or retry policy is correct for this particular A01 ECU.

## 5. Repository and Internet leads rejected as false closure

The discovery ledger records exact queries, limits, totals and selected paths.
All 30 indexed exact-part code hits were paged. The selected results were
predominantly definition/ID tables, existing baseline code and catalogs—not
A01 write traces. The four `MGP-A01` plus `capture` hits were existing baseline
references, not new captured programming sessions. Zero indexed `MGPA107` and
exact-part `.log` hits do not prove no private or unindexed data exists.

Other leads were kept separate:

- `bouletmarc/HondaReflashTool` describes Honda/Acura **CAN/J2534** reflashing
  and automobile update files, not the A01 motorcycle K-line contract.
- WiseNoodle's `m32r.py` helper is diagnostics, not a programming backend. Its
  class name is not proof of flash-controller reverse engineering.
- `brstic/honda-diag` supplied diagnostic/model-source research, not an A01
  block acknowledgment or interruption capture in the selected files.
- `ECU-ArchID` is an architecture/signature lead, not proof of a programming
  protocol. Its labels were not substituted for actual firmware analysis.
- `AMQC-WRT-Diagnosis` was inspected as a source lead, not promoted into A01
  firmware support or executed against hardware.
- A web-indexed `motorboy-obd2` description admits invented read/write
  conventions; its repository lookup returned HTTP 404 in this pass. The
  search excerpt is not a verified source artifact or a programming contract.

No installers, private databases or guessed pinouts were used. No missing
contract was filled with commands from a different ECU family.

## What is still required to close A01 programming

These are concrete missing observations, **not a requirement to perform physical
validation in this task**. Existing attributable captures, or sufficiently
complete target-firmware reverse engineering/emulation, can provide evidence.

1. **Target session binding:** determine how this firmware emits and validates
   identification/session state, not just where the source-declared ID pattern
   appears in a file.
2. **Programming handler:** recover or observe erase bounds, block acceptance,
   returned addresses/status, terminal pointer handling and finalization for
   this A01 firmware. Library expectations are now available but not verified
   against that handler.
3. **Interruption semantics:** distinguish a rejected block from an accepted
   block whose acknowledgment was lost; establish whether retransmission or
   restart/erase is permitted. The recovered poll-loop defect must not be
   inherited into a purported safe implementation.
4. **Independent verification:** establish an ECU readback/verification contract
   for the complete intended image. A checksum-valid local candidate and a
   synthetic `0x0F` are not that contract.
5. **Bounded software state machine:** once the above semantics are known,
   implement explicit uncertain/failure states, bounded retries/polling,
   exact target/admission checks and capture-backed interruption regressions.

The existing source writer already provides block construction, and earlier
work tests all 2,048 A01 block payloads. Reimplementing that known part again
would not close the outstanding handler/acknowledgment/recovery questions.
No live programming capability is enabled by this patch.

## Reproduce

```sh
# Restore absent selected source/reference artifacts plus the exact A01 image.
python3 experiments/tuning-installers/a01_programming_re.py --fetch

# Cache-only report:
python3 experiments/tuning-installers/a01_programming_re.py
python3 -m unittest discover -s experiments/tuning-installers -p 'test_a01_programming_re.py' -q
python3 -m unittest discover -s experiments/tuning-installers -p 'test_honda_writer_audit.py' -q
python3 -m unittest discover -s experiments/tuning-installers -p 'test_honda_contract_search.py' -q
```

The earlier writer/contract suites need their own documented `--fetch` restore
steps on a completely fresh cache. This turn ran all three test groups with the
verified cache, plus Python compilation and `git diff --check`.

**Bottom line:** the missing original library and exact target binding advanced;
source failure behavior and a real firmware branch decode are now reproducible.
A01 programming/recovery itself remains **not closed**, rather than being
misrepresented as complete because an invented simulator accepts commands.

## Target-side continuation

The [target-side programming analysis](TUNING_A01_TARGET_PROGRAMMING.md) adds
pinned GNU M32R disassembly, bounded replay of five leaf handlers, and all 2,048
source-writer frames compared against the target checksum/address prefix.
Programming and recovery remain unclosed.

The [stateful continuation](TUNING_A01_STATEFUL_PROGRAMMING.md) now carries
target state through erase, all packets, page readback, checksum, persistent
finalization and conditional reprogramming with explicitly scripted services.
