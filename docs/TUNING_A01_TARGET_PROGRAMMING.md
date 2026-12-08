# A01 target-side programming reverse engineering

> **Stateful continuation:** [A01 stateful programming and conditional recovery](TUNING_A01_STATEFUL_PROGRAMMING.md)
> supersedes the initial replay limits and pending model work below. Full block,
> erase, page-readback, checksum and finalization routines now execute in a
> continuous explicit-hardware model. Live entry/transport and electrical recovery
> remain unclosed. Initial-pass test counts below are historical.

## Initial-pass status and evidence boundary

**Programming/recovery are not closed.** This pass adds actual target-firmware
control-flow evidence, rather than another client-authored protocol simulator.
Five leaf handlers and the block checksum/address prefix have bounded, read-only
instruction replay. Decryption/staging, the asynchronous scheduler, erase,
flash-controller operations and persistence remain static analysis, not replayed
hardware. No ECU, transport or tune export was used.

Target: Honda CBR1000RR 2012–2013 US `38770-MGP-A01`, 262144 bytes,
SHA256 `c0fb37e60fbf38a8479166a5ef9ca0fdcc8b4f7c37de97f9dadaab1db0da0764`.
Offsets below are binary offsets with load base zero. RAM offsets use
`r12 = 0x808000`, established at startup `0x130`. Applicability to other firmware
revisions or bikes is not asserted.

Companion: [previous client/library research](TUNING_A01_PROGRAMMING_RE.md).

## Reproducible decoder and retained artifacts

GNU binutils M32R decoder source pinned to
[36d26e1210fd37d328188a7732b113dce0ba73d3](https://github.com/RTEMS/sourceware-mirror-binutils-gdb/tree/36d26e1210fd37d328188a7732b113dce0ba73d3).
Downloaded archive SHA256:
`fd7ab57975a1fd4abf5e0e88552b7a826e590eaa8ae77e00b0a8d6c3d1feb0a7`.
Local version string: `GNU objdump (GNU Binutils) 2.47.50.20261207`.
Build/disassembly recipe (in an expendable research directory):

```sh
curl -fL https://codeload.github.com/RTEMS/sourceware-mirror-binutils-gdb/tar.gz/36d26e1210fd37d328188a7732b113dce0ba73d3 -o source.tar.gz
echo 'fd7ab57975a1fd4abf5e0e88552b7a826e590eaa8ae77e00b0a8d6c3d1feb0a7  source.tar.gz' | sha256sum -c -
tar -xzf source.tar.gz
mkdir obj
cd obj
../sourceware-mirror-binutils-gdb-36d26e1210fd37d328188a7732b113dce0ba73d3/configure \
  --target=m32r-elf --disable-gdb --disable-gdbserver --disable-gas \
  --disable-ld --disable-gprof --disable-gprofng --disable-gold --disable-nls \
  --disable-werror --disable-sim --without-debuginfod --disable-libctf --disable-shared
make -j4 all-bfd all-opcodes MAKEINFO=true
make -C binutils -j4 objdump MAKEINFO=true
```

The actual build first attempted `make -j4 all-binutils MAKEINFO=true`, which
built dependencies but failed on unrelated missing bison/flex-generated parsers.
`make -C binutils -j4 objdump MAKEINFO=true` then succeeded. The dependency-only
recipe above avoids those unrelated parser targets; that exact clean rebuild has
not been rerun. No packages were installed.

From the repository root:

```sh
python3 experiments/tuning-installers/a01_disassembly.py /path/to/objdump /path/to/38770-MGP-A01.bin
cd experiments/tuning-installers
python3 -m unittest test_a01_target_replay test_a01_block_front test_a01_programming_re \
  test_honda_writer_audit test_honda_contract_search -v
```

Retained in `experiments/tuning-installers/`:

- `a01_disassembly.py`: hash-check image, invoke decoder without a shell, extract
  complete selected instruction ranges, verify decoded bytes against image.
- `a01-target-functions.json`: 25 selected ranges, including five replayable
  leaf handlers; SHA256
  `7fdacdaaf290f8f4deee757b2f61693a30d4fa64679b537d98697fc1a1b10137`.
- `a01-target-excerpts.disasm`: 2616 lines of focused instruction evidence;
  SHA256 `f674472f5a935565244462f0675fbf4736dca117794ed5d448a55221672a19d1`.
- `a01_target_replay.py`, `test_a01_target_replay.py`: research-only execution of
  selected decoded leaf instructions against explicit caller-supplied RAM.

Running the extractor twice produced identical fixture/excerpt digests. GNU
`objdump -D` also decodes data as instructions: these excerpts are not blanket
proof that every included address is reachable. Claims below are tied to
specific calls/branches. Raw source archives/build trees need not be committed.

## Dispatcher, lengths and buffers

`0x4930` processes request bytes/checksum; request begins at RAM `+0x670`:
byte 0 type, byte 1 length, byte 2 subtype, byte 3 command. Response buffer starts
at `+0x65B`, status at `+0x65E`; response-length scratch is `+0x204`.
The `0x7E` type path at `0x49DC` reaches dispatcher `0x4AB4`, with subtype gates.
This establishes handler mapping, not a complete electrical/session-entry recipe.

| Subcommand | Handler | Meaning established by this pass |
|---|---:|---|
| 02 | 26E4 | Challenge generation, five-byte request |
| 03 | 2300 | Challenge response, seven-byte request |
| 04 | 32CC | Start erase/setup, length 6 and parameter FF |
| 05 | 3670 | Erase/status poll, length 5 |
| 06 | 289C → 2990 | Write gate/block validation, length 139 |
| 09 | 2FB4 | Schedule aggregate checksum verification, length 5 |
| 0A | 31D0 | Verification poll, length 5 |
| 0B | 2EFC | Three-byte transform parameters with complements |
| 0C | 20C0 | Schedule finalization after verification, length 5 |
| 0D | 222C | Final status and subsequent action flag, length 5 |

## Challenge and transform parameters

`0x26E4` reads a timer-like MMIO source through `0x19E8`, truncates to 16 bits,
and substitutes `0x1234` if zero. It calculates an expected response using three
RAM halfwords at offsets 0, 2 and 4: add first parameter, truncate to 16 bits,
multiply by second parameter, truncate to 16 bits, optionally unsigned-remainder
by nonzero third parameter. It returns the challenge big-endian.

`0x46EC..4728` either zeros these parameters or loads them from ROM
`0x3FF50..3FF55`. All six bytes in this exact image are zero. `0x2300` compares
the request's big-endian response with RAM `+0x1EC`; a mismatch latches error
`F1`; a match sets `+0x1E9` and returns zero. This is not evidence of bypassing
session-entry gates, nor authority to operate a live ECU.

`0x2F3C..2F78` checks three parameter bytes at request offsets 4–6 against the
bitwise complements at offsets 7–9. Success stores them at RAM
`+0x1FD..1FF`, sets `+0x1FC` and returns zero; mismatch returns 3.
The block transform at `0x2AA4..2B20` produces 128 bytes:

- mode `+0x346 == 0`: `((cipher XOR key1FF) + key1FE - key1FD) mod 256`;
- mode nonzero: `(((key1FE + key1FF) mod 256) XOR cipher) - key1FD`, modulo 256.

## Write frame acceptance, address sequencing and staging

`0x289C` requires length `0x8B`. State gates reject with statuses including
`FF`, `F0`, `0F`, `0D`, `FA`, `FB`, `0C`. Only the permissive path calls `0x2990`.

Within that block handler:

1. Sum the 132 bytes at request offsets 4–135; add the big-endian halfword
   at offsets 136–137. Require zero modulo 65536.
2. Current pointer is BE16 at offsets 4–5; next is BE16 at offsets 134–135;
   payload occupies offsets 6–133.
3. Terminal next pointer zero requires current == expected pointer at RAM
   `+0x210`. The terminal branch bypasses the nonterminal alignment checks;
   do not generalize the latter to every packet.
4. Nonterminal next must be at least `(current + 8) mod 65536`; current and next
   must be multiples of 8; next must be less than `0x4001`.
5. Once state `+0x22A` is nonzero, current must equal expected. Initial packets
   have additional threshold/skip handling; this is **not** a universally strict
   linear-sequence claim for all initial states.
6. Transform into RAM `+0x351`. Assemble 128-byte halves in a 256-byte staging
   area `+0x451`; copies use `+0x4D1` for its second half and `+0x551` for the
   queued page. Flags `+0x225`/`+0x227` track queued work.
7. Normal nonterminal acceptance returns **2**, terminal acceptance **0** and
   sets `+0x22B`. Rejection returns **3**, includes the expected pointer as two
   response bytes at `+0x65F..660`, and uses response-length scratch 6.

Status 2 can therefore mean **accepted/staged, not persisted**. The previous
writer's weak ACK check does not enforce this target contract or consume the
resynchronization pointer. A status-3 response is not permission to blindly retry.

The helper `0x2D18` copies exactly the nonzero count passed in r6. Its old-count
loop test can look off-by-one: initial test decrements before the first copy;
the zero-count test exits without another copy. No count-plus-one finding is
asserted.

### Actual writer frames versus target prefix

`a01_block_front.py` executes decoded instructions from `0x2990` up to
(but not including) decryption, skip continuation or rejection response building.
It implements only this prefix's reviewed instruction subset, with 32-bit
arithmetic, signed/unsigned comparisons, explicit sparse RAM, abstract saved
register pushes and sequential instruction pairs. Unknown instructions, missing
RAM and outside branches fail; no external/hardware call is implemented.

All **2,048 actual pinned-source writer frames** reach the decrypt boundary when
provided `started=1` and a matching expected pointer for each frame. These are
independent supplied states, **not a simulated full 2,048-frame ECU session**.
Tests also exercise 134 single-byte inner-body/checksum corruptions (all reject),
address failures, the terminal alignment exception, the initial skip below
`0x6000`, and mode-zero start. The prefix does not validate the outer checksum
or write-gate prerequisites; reaching its decrypt boundary is not flash success.

## Asynchronous work and flash primitive

The loop at `0x4800` calls `0x34C0`, `0x2D3C`, `0x2E94`, `0x3158`, `0x23F0`
and other work repeatedly. Thus command handling and completion are separate.

`0x2D3C` checks queued flags, converts protocol pointers to byte addresses by
shifting left four bits, and calls `0x3D28` for a 256-byte page. Nonzero return
sets failure `+0x22C` and status `FB`. Completion handling uses `0x2E94`.

`0x3D28` programs 128 halfwords through `0x3EC8`, polls `0x3F04`, then calls
`0x3E80` and compares 256 readback bytes against the staged source. A mismatch
returns failure. The hardware path checks MMIO `0x8007E2`, polls status
`0x8007E1`, and uses command patterns including `0x4040`. **This is static
readback-comparison evidence, not a measured readback success.**

Erase worker `0x34C0` calls `0x3B80`/`0x3BC4`; the latter issues erase commands
through `0x3F40` (`0x2020`, `0xD0D0`) and subsequently reads pages and checks
that each byte is `FF`. Sector endpoints are obtained through RAM tables;
this pass has not established their complete reset-time initialization.

ROM `0x3FF30` is `01`. Its bit 0 is copied to RAM `+0x350` at `0x47EC`.
When this RAM flag is nonzero, setup initializes the expected protocol pointer
to `0x600` and aggregate verification starts at byte address `0x6000`, instead
of zero. This identifies a mode-dependent range, not independently proven
power-loss protection for the lower region.

## Poll, verification and finalization semantics

Five leaf handlers are replayed from the checked-in decoded instructions.
RAM inputs are hypothetical explicit values; reachability of every combination
from real hardware is not assumed.

`05` at `0x3670`:

- `+0x219 == 0`: **12** (hex);
- else `+0x1CD != 0`: **01**;
- else `+0x21F == 0`: **FA**;
- else **00**.

`09` schedules checksum work only after completion (`+0x217`) and without write
failure (`+0x22C`). Worker `0x3158` calls `0x3CD0` over the selected start through
`0x40000`. The latter sums bytes in 256-byte read chunks and returns the low
8 bits. Read failure returns `FF`. A zero sum passes; nonzero sets `+0x22D`.
Worker sets done `+0x222` and clears pending `+0x228`.

`0A` at `0x31D0`: done plus failed → **0D**; done without failure → **00**;
not done plus pending → **01**; neither done nor pending → **12**.

`0C` at `0x20C0` requires session gates, verification done and no checksum
failure, then sets action `+0x1D6`. The TX-completion path `0x1B18` converts
that into worker flag `+0x1D1`; `0x23F0` performs subsequent operations.
At `0x258C`, the successful branch sets `+0x1EA` and status `0F`; another branch
sets `+0x21A` and `0D`. These worker branches depend on external helper results.

`0D` at `0x222C`: `+0x21A != 0` → **0D**; else `+0x1EA == 0` → **12**;
else **0F** and set action `+0x1D5`. TX completion subsequently sets `+0x1D2`.
Thus `0F` is gated completion status; it is not itself a host-image comparison.

The exact stock image has sum zero both over the whole image and `[0x6000,
0x40000)`. Modulo-256 sum permits offsetting multi-byte corruption. It cannot
prove equality to the intended image. Per-page readback is a separate check.

## Tests and remaining closure obligations

New suites: **12 tests** (7 leaf-handler tests plus 5 block-prefix tests). Includes 65,536 final-flag pairs; 768 single-gate poll
byte cases; 2,187 ternary verification-start gate combinations; 1,536 verify-poll
cases; 243 commit-start combinations; all 255 invalid lengths for each of five
handlers; missing RAM, unsupported instruction/external call, outside branch,
and budget exhaustion rejection. Every retained instruction's raw bytes are
compared to the optional exact local image. Absence of that image explicitly
skips that provenance test, not the replay tests.

Interpreter scope intentionally excludes the flash primitives, dual useful
instruction scheduling, interrupts, timing, transport framing, session entry,
and power-loss behavior. It does not fill missing memory with zero or invent
hardware successes. These are target-derived simulations, **not captures**.

Still open before declaring programming/recovery closed:

- End-to-end session-entry/identity and response framing, including gating and
  communication-loss behavior.
- Instruction-level decryption, staging and queue/completion replay. The actual
  writer-frame comparison now covers the checksum/address prefix, not the full
  block handler or asynchronous flash work.
- Reset-time flash sector/RAM table initialization and helper semantics.
- Power-loss/reset reachability after each erase/write boundary, persistent
  markers and boot/restore paths; no trustworthy interrupted A01 capture exists.
- Evidence of a recoverable interrupted image, not merely completion of a normal
  source-client flow or simulated leaf calls.

No integrated flashing capability is added. Diagnostics, file-edit integrity,
programming completion and recovery remain separate claims.

Latest combined run: **48 tests passed** across target leaf/prefix, prior A01 RE,
writer audit and contract search (19.298 seconds). This is targeted regression
coverage, not a rerun of the repository-wide test suite.
