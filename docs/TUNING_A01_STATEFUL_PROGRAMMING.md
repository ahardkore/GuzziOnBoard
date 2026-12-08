# A01: stateful programming and conditional recovery replay

> **Session follow-up:** [tuner-source / target-byte replay](TUNING_A01_TUNER_SESSION_RE.md) adds wake,
> ordered entry, 3,098 exchanges and a correction: normal writer keepalive can
> restore `0096/0096` **before** checksum verification. Earlier block-only marker
> retention does not establish retention across the complete client flow.

## What gap this closes

The prior pass stopped at the checksum/address prefix and supplied independent
RAM for each packet. **That limitation is removed.** This experiment executes
pinned target instructions across erase setup, all 2,048 source-writer frames,
decryption, queueing, 928 page writes, per-page comparison, aggregate checksum
verification, persistent-marker finalization and boot-marker selection.

This closes those **offline state-transition/model gaps**, not live programming
or electrical recovery. Flash-controller and EEPROM leaf services are explicitly
scripted. Session/authentication RAM is supplied; reaching programming entry is
not equivalent to having reproduced its complete initialization or transport.
No ECU, serial interface, production flasher or tune export was used.

Exact target: `38770-MGP-A01`, 256 KiB, SHA256
`c0fb37e60fbf38a8479166a5ef9ca0fdcc8b4f7c37de97f9dadaab1db0da0764`.
No claim applies to another revision or Honda family.

## Evidence chain and implementation

Sources and GNU decoder provenance remain in
[the target-side disassembly report](TUNING_A01_TARGET_PROGRAMMING.md).
`a01_disassembly.py` now extracts **25 ranges / 1,360 instruction rows**; some
ranges overlap. Every row includes the exact firmware bytes. The local image
binding test checks them all, including newly added erase/finalization paths.

Files under `experiments/tuning-installers/`:

| File | Purpose |
|---|---|
| `a01_m32r_replay.py` | Single instruction-semantics owner for prefix, leaf and stateful experiments |
| `a01_programming_model.py` | Explicit RAM, scripted flash/EEPROM services and reviewed routine entry points |
| `a01_stateful_audit.py` | Reproducible whole-sequence experiment and evidence emitter |
| `a01-stateful-evidence.json` | Saved modeled sequence, assumptions, hashes, counts and readiness exclusions |
| `test_a01_programming_model.py` | Stateful flow, fault, interruption and conditional reprogramming regressions |

The old prefix and leaf entry points now delegate to the same interpreter;
the duplicate prefix/leaf opcode implementations were removed. It supports the
reviewed sequential instruction pairs, branches, signed/unsigned comparisons,
32-bit arithmetic, big-endian memory, stack saves/restores, calls and returns.
Useful parallel pairs remain unsupported. It is not a complete M32R emulator.
Missing memory, unsupported operations, outside-code execution, writes outside
the modeled RAM/stack, unbalanced returned stacks and instruction-budget
exhaustion fail rather than becoming simulated hardware success.

Current artifact SHA256 digests:

- Instructions: `7fdacdaaf290f8f4deee757b2f61693a30d4fa64679b537d98697fc1a1b10137`
- Excerpts: `f674472f5a935565244462f0675fbf4736dca117794ed5d448a55221672a19d1`
- Stateful evidence: `526f86e5340a8aea9087ebd4dd5762f64511292a7d1dc176e2587fe4407ca0d5`

## Explicitly modeled services — not observed hardware

The interpreter executes through the page primitive at ROM-normalized `0x3D28`,
including its 128-halfword loop and 256-byte readback comparison. Only these
lower flash-controller services are substituted:

| ROM-normalized address | Scripted service |
|---:|---|
| 3E6C | Controller-ready result |
| 3EC8 | Halfword programming; explicit NOR assumption, only clear bits |
| 3F04 | Controller poll result |
| 3E80 | 256-byte page read |
| 3F40 | Atomic sector erase using recovered endpoint table |

Separate EEPROM/bus hooks are `0x160C` / `0x4120` read word, `0x4320` write
word, and `0x3FB0` / `0x449C` / `0x4518` bus lifecycle calls. Word writes are
immediate and atomic in this model. Busy polls do not receive invented interrupt
ticks: a never-ready script exhausts the execution budget. That is a harness
failure, **not** proof of a real ECU timeout.

Initial RAM explicitly assumes a programming session has already been entered
and authenticated. Zero keys give an identity payload transform. Nonzero keys
and both transform branches are tested separately over all 256 possible byte
values. The main flash initially equals the exact stock image; unlike the prior
experiment, its upper region is erased by the actual erase-worker control flow
with the scripted controller service, rather than merely initialized to FF.

## Recovered relocation and sector layout

The earlier unknown RAM table is now attributable:

- At `0x548C..54A4`, `0x38C0` bytes starting at ROM `0x1940` are copied to
  RAM starting at `0x804004`. The store is preincrementing.
- ROM `0x5204..52CB` maps to RAM `0x808100..8081C7` via `0x54A8..54C0`.
- The branch at `0x5510` to `0x806D48` agrees with relocating `0x4684` by
  `0x8026C4`. Runtime flash routines execute from RAM; replay addresses are
  deliberately normalized to their original ROM offsets.
- GNU's pinned `cpu/m32r.cpu`, instruction `st-plus`, explicitly increments the
  destination by four before the store. This prevents a four-byte table skew.

ROM `0x528C..52AF` supplies the nine sector-end halfword addresses at RAM
`0x808188`: `1FFE, 2FFE, 3FFE, 5FFE, 7FFE, FFFE, 1FFFE, 2FFFE, 3FFFE`.
The actual lookup/erase routines select these byte extents in A01 mode 1:

```
[0x06000, 0x08000)
[0x08000, 0x10000)
[0x10000, 0x20000)
[0x20000, 0x30000)
[0x30000, 0x40000)
```

The model confirms that the erase/write path leaves `[0,0x6000)` unchanged.
That is not a physical flash-lock or brownout guarantee. Metadata index RAM `+6`
is **BD**, established at `0x4734..4738`, not zero; using zero would incorrectly
make erase metadata updates overwrite one of the programming markers.

## Stateful result

One continuous modeled sequence executes **22,592,752 instruction words** through
finalization. It produces:

- 2,048 actual pinned-source writer frames;
- 2,047 block statuses `02`, then one terminal `00`;
- 928 pages / 118,784 halfword program operations;
- 2,784 page reads: erase blank-check, program readback and aggregate checksum;
- exact output-image SHA256 equal to the source-image SHA256;
- checksum polling sequence `12 → 00 → 01 → 00` for poll-before-start,
  start ACK, pending poll and completed poll;
- finalization command ACK `00`; final status `12` before its worker runs,
  **0F only after** the actual final worker executes with scripted EEPROM success.

All **928 completed-page cutpoints** check the image-matching written prefix,
still-FF future suffix and unchanged in-progress markers. This is now carried
state, not independent per-frame expected-pointer fixtures.

## Persistent markers and boot selection

The erase worker writes EEPROM word indices `02` and `42` to **0069**, reads
both back and only then invokes erase. Scripted failure to change them from
`0096` prevents erase and yields `FA`. The simulated TX-completion path must
promote the scheduling flag first; receiving erase ACK alone does not erase.

At reset, routine `0x184` reads the same two persistent words through `0x160C`.
When **both are 0069**, it reaches `0x52CC`, the programming-entry path, before
the later application checksum at `0x11FC`. All 16 combinations drawn from
`0069`, `0096`, `0000`, `FFFF` are tested: only `0069/0069` selects that path.
Reaching `0x52CC` does not establish successful communication after entry.

After checksum success, command `0C` sets an action flag. The reviewed
TX-completion instructions at `0x1B18` promote it to the final worker. Worker
`0x23F0` performs persistent cleanup and changes the markers to **0096/0096**;
then command `0D` returns `0F` in the successful modeled sequence. With both
marker writes ignored and remaining `0069`, final status is `0D`, not `0F`.
The final-worker condition is not an independent whole-image comparison.

## Interruption and recovery experiments

- Cuts before the first modeled erase and after each of the five sector erases
  leave `0069/0069`. A fresh boot-selector execution reaches `0x52CC`; the lower
  ROM region is unchanged. These are six modeled sector-boundary cuts, not
  arbitrary-time electrical interruptions.
- Every page boundary retains the same markers. A representative incomplete
  image, including a partially changed next page, is then re-erased and fully
  rewritten from fresh supplied post-entry RAM. The modeled image again equals
  the exact stock image, checksum passes and final status becomes `0F`.
- This demonstrates **conditional modeled recovery by reprogramming**, not
  byte-resume. The in-flight expected pointer lives in RAM and is lost when RAM
  is reinitialized.

Not modeled: torn EEPROM words, interrupted controller pulses, unstable supply,
corruption of lower ROM, UART electrical behavior, complete entry initialization,
and interrupt/timer concurrency. Marker selection plus a successful scripted
reflash cannot establish recoverability on an actual interrupted ECU.

## Negative evidence and fault checks

Tests cover a full queue returning `03` plus the expected-pointer response;
program failure, controller error, read failure and first/last-byte readback
corruption latching `FB`; both transforms with nonzero keys; failed persistent
finalization; and never-ready controller budget exhaustion.

A single-byte image corruption fails aggregate verification. A compensating
second-byte change passes it while SHA256 differs. This directly demonstrates
that the target checksum is weaker than host-image equality; successful status
must not be presented as cryptographic integrity.

## Reproduction and validation

```sh
cd experiments/tuning-installers
python3 a01_stateful_audit.py > /tmp/a01-stateful-evidence.json
cmp a01-stateful-evidence.json /tmp/a01-stateful-evidence.json
python3 -m unittest test_a01_programming_model test_a01_block_front \
  test_a01_target_replay test_a01_programming_re test_honda_writer_audit \
  test_honda_contract_search -v
```

The saved evidence is compared structurally to a newly executed audit in the
regression suite. The producer emits JSON-native lists for sector extents;
Python tuples no longer cause a saved/replayed representation mismatch.

Final combined run: **63 passed**, 51.128 s wall, 51.055 s child user CPU,
0.056 s child system CPU, 41,984 KiB peak child RSS. The additional table-binding
regression is included. An earlier 62-test passing run took 49.111 s. Loading the large immutable instruction fixture once
per exhaustive leaf-test class reduced an earlier equivalent 62-test run from
90.305 s; that earlier run had one tuple-versus-JSON-list assertion failure and
is not recorded as passing. These are warm local runs, not cold-build benchmarks;
agent-token and cold-build costs were not measured. Repository-wide tests were
not run for this research-only change.

## Closure boundary

| Obligation | Current status |
|---|---|
| Source frames versus actual checksum/address logic | Closed offline for pinned inputs |
| Stateful transform/staging/queue completion | Closed in explicit model |
| Erase range/blank-check, page comparison, aggregate verification | Closed in explicit model |
| Finalization and persistent-marker boot selection | Closed in explicit model |
| Interrupted-image reprogramming | Representative conditional model passes |
| End-to-end reset/session-entry/transport | Not closed |
| Physical programming / brownout / electrical recovery | Not established |

No mutation capability was integrated into REA. The assumptions and unresolved
boundaries remain visible in machine-readable evidence rather than being
replaced by an unconditional programming or recovery claim.
