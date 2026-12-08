# A01 tuner-source / target-byte-session RE

> [Consolidated completion status](TUNING_A01_COMPLETION_STATUS.md): complete boot reply register traces,
> 96 targeted tests, and explicit remaining software/hardware closure requirements.

> [Startup follow-up](TUNING_A01_STARTUP_RE.md): exact relocation copies, conditional RAM-entry gate,
> logical initializer replay, inherited-state and timer assumptions. Not full reset.

## Result and scope

The pinned tuner source now runs against the target's **byte receiver,
checksum/length handling, application entry checks, command dispatcher and reply
builder**, instead of invented parsed replies or direct handler calls.

**3,098 modeled exchanges** complete: wake, normal programming-entry methods,
erase, 2,048 block requests, **all 1,024 writer keepalives**, aggregate verification
and finalization. The resulting image equals the exact A01 stock image and the
actual target-built final response is `0E 05 0D 0F D1`.

A consequential correction to the previous block-focused model is established:
**normal-mode keepalive 08 can clear the programming boot markers before
aggregate verification.** Marker retention from the block-only experiment must
not be generalized to the actual client's complete packet stream.

This is still an offline, explicit-hardware model. No full ECU reset, boot-entry
initialization, electrical UART delivery or power-loss recovery is established.
No live flashing capability is integrated into REA.

## Attributable programs and code

Target: `38770-MGP-A01`, 262144 bytes, SHA256
`c0fb37e60fbf38a8479166a5ef9ca0fdcc8b4f7c37de97f9dadaab1db0da0764`.

Tuner: [roccofz1/HondaECU at dbb8d37bfb5dfd6d5d2b001ec44d8774063b9109](https://github.com/roccofz1/HondaECU/tree/dbb8d37bfb5dfd6d5d2b001ec44d8774063b9109),
`HondaECU.py`, source SHA256
`f3cc7d2d70cb7bb0d6b77f4d0ea576fd5d177f21c293f7d550cb00ca51838ddc`.

The hash is checked **before** AST selection/execution. Selected original code:
formatter, checksums, `send_command`, `do_init_write`, `do_erase`,
`do_write_flash`, `do_post_write`. The `FE/72` byte command is selected from
`init()`; the complete driver-initializing `init()` method is **not** executed.
Driver imports, serial constructors and the application's main block are not run.

This directly reverse-engineers and exercises the available tuner program's
source. No additional proprietary tuner executable was needed to establish these
paths; no unavailable executable or capture is claimed to have been analyzed.

New files in `experiments/tuning-installers/`:

- `a01-session-functions.json`: 20 supplemental ranges, 821 instruction rows;
  SHA256 `eeaf759281fce34153a3d0c19423f01bea606953678e141575ee54a711c00f85`.
- `a01_session_replay.py`: application/boot byte streams and explicit model inputs.
- `a01_tuner_bridge.py`: original formatter/parser and tuner methods connected to
  target instructions; request budget 5000.
- `a01-session-evidence.json`: saved nonbulk exchanges, command counts, image
  digests, marker observation and assumptions; SHA256
  `7cbee3266d2fb00538c41b00647f91a949ddb76873b013639b8c752ad4de543c`.
- `test_a01_session_replay.py`: 13 new integration/negative regressions.

The same `a01_m32r_replay.py` owns instruction semantics for previous and new
experiments. Added reviewed arithmetic/condition operations, an explicit RAM
window for application state below r12, and a narrowly mapped UART-write sink.
MMIO writes remain unsupported unless the exact address has a supplied hook.
The existing 25-range target fixture and stateful evidence remain unchanged.

## Byte-level entry path

Application receive routine `0x1B050` stores the final request byte separately;
`0x1B310` adds it to the preceding bytes and only dispatches a zero checksum.
The application maximum frame constant at ROM `0x2903C` is **19**. Selected
application state initially zero is an explicit model input, not a whole-reset
claim. Inter-frame idle is supplied explicitly.

The bridge no longer supplies diagnostic-ready=true. It executes the source's
wake byte command:

```
FE 04 72 8C -> 0E 04 72 7C
```

Target `0x1B4E4..1B52C` sets diagnostic-ready RAM offset `-13744` from zero.
Tests demonstrate that a programming literal sent before this wake is rejected.

The application dispatcher at `0x1B480` uses a subtract/unsigned-condition test
for request type `7D`; this explains why searching only for `ldi ...,125` missed
it. A01 ROM `0x290BF` is `FF`, enabling that path. The original source then sends:

```
7D 06 01 01 02 79       -> 0D 07 01 00 00 00 EB
7D 06 01 01 03 78       -> 0D 09 01 00 00 00 00 00 E9
7D 08 01 02 50 47 4D 94 -> 0D 05 02 00 EC
7D 08 01 03 2D 46 49 BB -> 0D 05 03 00 EB
```

The first two are state queries. At `0x1BD98`, subtype 1 and selector 2 must carry
`PGM`; success sets RAM offset `-13787`. Selector 3 must carry `-FI` **after**
that flag. Wrong literal bytes do not latch success. Correct `-FI` without `PGM`
returns status `1F` (`0D 05 03 1F CC`). Correct ordered literals set offset
`-13810`.

The reviewed tail at `0x1B02C` promotes that flag to two application handoff
flags; `0x6580..659C` checks both, sets boot RAM `+0x6FC` and reaches `0x52CC`.
Thus that programming-mode flag is now produced by target instructions rather
than merely being seeded in the session bridge.

**Still not executed:** the complete initialization starting at `0x52CC`.
The bridge supplies its previously derived constants/buffer initialization and
expired timers explicitly before continuing. Reaching that address alone does
not prove the physical bootloader starts successfully.

## Boot receiver, challenge and target-built replies

`0x1B7C` receives bytes individually and stores the final byte at RAM `+0x1D9`.
`0x4930` adds the preceding request bytes to it, applies subtype/session gates,
calls `0x4AB4`, and builds the response through `0x4E5C`. This replaces the
bridge's former hand-selected handler entry for normal exchanges.

The application and boot response headers are not guessed from request type:
target instructions produce `0D` and `0E` respectively. Lengths and response
checksums are generated by those instructions and consumed by the **original
source parser**.

With explicit timer sample `1234` and this image's zero challenge parameters:

```
7E 05 01 02 7A                -> 0E 07 02 00 12 34 A3
7E 07 01 03 00 00 77          -> 0E 05 03 00 EA
7E 0B 01 0B 00 00 00 FF FF FF 6F -> 0E 05 0B 00 E2
7E 07 01 0E 01 90 DB          -> 0E 04 0E E0
7E 06 01 01 01 79             -> 0E 06 01 00 00 EB
7E 06 01 04 FF 78             -> 0E 05 04 00 E9
```

The metadata-parameter response intentionally has length **4** and no status
byte; the target sets its response-length scratch to 3. It is not appropriate
to impose a universal five-byte ACK contract on every command.

Challenge timer samples `0`, `1`, `1234`, `FFFF` are tested. Zero substitutes
`1234`. A wrong nonzero challenge response latches `F1`, and subsequent parameter
setup sees the error latch rather than silently succeeding.

## Continuous source-program result

The selected source methods generate 3,098 exchanges:

- one wake and four application initialization requests;
- 2,048 block writes and 1,024 keepalives;
- the remaining 21 boot setup/poll/post-write requests.

The bridge's flash starts as the pinned stock image; the target's erase worker,
sector lookup, block/staging workers, page primitive, checksum worker and final
persistent worker execute as in the previous stateful model. Controller and
EEPROM leaf services remain scripted, with explicit ready/success results.
After every boot response the bridge schedules **three worker passes**. That
is an explicit policy, not a measured delay or UART timing model.

The output SHA256 equals the pinned stock image SHA256. Target-built final
status is `0F`; the source parser accepts the reply. This demonstrates a
source/target software contract under the stated assumptions, not successful
physical flashing.

## Correction: keepalive creates a pre-verification marker interval

The original writer sends command `08` after every pair of blocks, including the
last pair. The previous block-focused experiment intentionally selected only
`06` packets, so it did not exercise this behavior.

After page completion, `0x2288` sees RAM `+0x217 != 0`. In normal transform mode
(`+0x346 == 0`) it sets action `+0x1E4`; `0x23F0` writes persistent words `02`
and `42` back to `0096`. The bridge records:

```
last keepalive: 7E 05 01 08 74 -> 0E 05 08 00 E5
markers after writer, before command 09: 0096 / 0096
```

This means the `0069/0069` forced-programming boot selector is **not continuously
retained through aggregate verification in this client's normal write stream**.
The older 928 page-boundary checks remain valid for their block-only packet mix,
not as a claim about every point in the full client flow.

A separate failure test supplies completed-write state and a damaged candidate
image. Until the checksum worker runs, markers remain `0096`. The failed
checksum then sets action `+0x200`; the persistent worker restores **0069/0069**.
Verification/finalization return failure/not-complete, and the boot selector again
reaches `0x52CC`. Thus the model establishes an **interval**, not permanent loss
of marker-based recovery. It does not establish the electrical consequence of
an interruption within that interval or prove that an ECU becomes unrecoverable.

## Tests, cost and remaining work

**76 targeted tests passed**, including the 13 new session tests. They cover:
source/target saved-evidence equality; actual wake; ordered literals and each
literal byte corrupted; bad checksum/truncation; application subtype/length
rejection; boot mode/subtype/checksum gates; challenge cases; all supplemental
instruction bytes versus the exact image; keepalive marker change and
checksum-failure restoration. Unsupported source changes fail before execution.

Measured final warm run: 79.880 s wall, 79.795 s child user CPU, 0.060 s child
system CPU, 48,236 KiB peak child RSS. Mapping only the eight ROM constants used
by these reviewed application paths reduced peak RSS from 252,520 KiB in the
preceding 76-test passing run; both runs replay the same saved evidence. Wall
time was 78.467 s before the memory reduction, so no speedup is claimed. Cold
build, physical timing and agent-token cost were not measured. These are targeted
research regressions, not a repository-wide test run.

Reproduce from `experiments/tuning-installers`:

```sh
python3 a01_tuner_bridge.py > /tmp/a01-session-evidence.json
cmp a01-session-evidence.json /tmp/a01-session-evidence.json
python3 -m unittest test_a01_session_replay test_a01_programming_model \
  test_a01_block_front test_a01_target_replay test_a01_programming_re \
  test_honda_writer_audit test_honda_contract_search -q
```

Still open: complete reset and `0x52CC` initialization; real interrupt/timer
progression; UART delivery, echo, electrical entry and voltage behavior; torn
persistent/controller writes; attributable interrupted A01 captures. The UART
sink currently records the first transmit-register write, while the full reply
buffer is provided to the source parser. It is not a complete transmit-ISR model.

The source/target entry and framing gap is materially narrowed, but no remaining
hardware-dependent condition is converted into an unconditional readiness claim.
