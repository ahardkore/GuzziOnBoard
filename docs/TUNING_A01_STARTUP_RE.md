# A01 programming-entry relocation and initialization follow-up

> [Copied-RAM execution follow-up](TUNING_A01_RELOCATED_INIT_RE.md) now executes the byte-bound
> initializer at `0x806D48` and checks full-RAM parity against logical-ROM replay.
> The privileged startup prefix and hardware behavior remain unproven.

## Bounded result

Continues [tuner-session RE](TUNING_A01_TUNER_SESSION_RE.md). The offline replay
now executes the **startup tail at 0x548C**, reproduces three exact ROM-to-RAM
copies, evaluates the peripheral entry gate and separately executes the original
**logical-ROM initializer 0x4684..0x47FC**, stopping at the worker loop `0x4800`.

This does **not** execute complete reset, privileged/peripheral setup at
`0x52CC..0x5488`, or relocated instructions in RAM. The previous complete tuner
session experiment is unchanged; it still uses explicitly supplied initialization
and expired timers. These new results are supplementary, not a silent promotion
of that experiment into full-reset proof.

## Reproduced copies

Pinned A01 image SHA256:
`c0fb37e60fbf38a8479166a5ef9ca0fdcc8b4f7c37de97f9dadaab1db0da0764`.
The same retained decoder and byte/image validation described in the preceding
reports produce the new startup fixture.

| ROM source | RAM destination | Bytes | Instructions |
|---|---|---:|---|
| `0x1940` | `0x804004` | `0x38C0` | `0x548C..0x54A4` |
| `0x5204` | `0x808100` | `0xC8` | `0x54A8..0x54C0` |
| `0x5200` | `0x804000` | `4` | `0x54C4..0x54DC` |

All destination bytes equal the corresponding pinned image slice. Tests seed
surrounding RAM with `A5` and check boundaries; no implicit RAM zero-fill is
attributed to these loops. In particular, `st r0,@+r4` **preincrements** the
destination. The code copy starts at `0x804004`, not `0x804000`.

The relocation delta is `0x8026C4`, so branch destination **0x806D48 aliases
ROM 0x4684**, whose first word is `push lr -> bl 0x4698`. This is byte-checked
against the copied RAM. The replay does not execute that RAM alias or assert
that all position-dependent references are valid after relocation.

## Entry is conditional

After copying, `0x54E0..0x54EC` toggles bit `0x10` at peripheral address
`0x800706`. The experiment supplies the read sample and records the exact byte
write, without interpreting it as a functioning watchdog.

The instructions at `0x54F0..0x5510` reach RAM `0x806D48` only when:

- `(read8(0x8007E0) & 1) != 0`, **and**
- `(read8(0x800708) & 0xC0) == 0`.

Otherwise they reach `0x5514`, where privileged PSW manipulation and a self-loop
follow. The replay stops **before** that privileged instruction. Seven explicit
sample combinations cover both outcomes, including ignored bits (`7E0=2` and
`708=3F`). No actual peripheral status or eventual gate success is claimed.

The preceding `0x52CC..0x5488` sets PSW/stack control registers and many peripheral
registers. It is statically inspected, not executed by this experiment. There is
no new assumption that arbitrary supplied gate values represent real hardware.

## Logical initializer observations

Separate from relocated execution, `initialize()` runs byte-bound instructions
at their ROM analysis addresses:

1. `0x4684` calls `0x4698`: reads EEPROM BD/BE/BF through the existing explicitly
   scripted word service, derives mode from relocated constant RAM `+0x1B0`,
   sets challenge parameters and application state.
2. `0x47EC` sets RAM `+0x350` from ROM `0x3FF30 & 1` (one in this image).
3. `0x4778` initializes buffers, state bytes and timers.
4. Stops before executing `0x4800`, the indefinite service loop.

With explicit zero inherited RAM and EEPROM, mode `+0x34F` becomes one and the
three challenge words are **cleared by target instructions** at `0x46F4..0x4700`.
This corrects the provenance of the earlier supplied challenge parameters: that
bridge copied six zero bytes from ROM `0x3FF50`, producing the same values for
this pinned image, but the observed normal path derives them by clearing them.
The alternative ROM-copy branch exists at `0x4708..0x4728`; no general equivalence
for other images is implied.

Other target-produced values include `+6=BD`, `+8=1`, `+66E=1`, `+718=37`.
The handoff flag `+6FC` is **preserved**, not fabricated or cleared by these
copies/initializers. This supports continuity of the earlier application-produced
flag, without proving the omitted startup prefix.

Inherited state matters: if `+0x1C8` is nonzero, the initializer sets both
`+0x1E9` and `+0x346` to one. If zero, those stores are skipped rather than
explicitly clearing the two flags. The A5-filled-RAM regression demonstrates that
this initializer is **not a substitute for reset or known inherited state**.

### Timer assumption now explicit at the producing boundary

At `0x4780..0x4784`, RAM `+0x714` is loaded with **0x66**, not zero. The session
bridge subsequently writes zero there as an explicit expired-timer input.
Likewise initialization loads `+0x71C=2` and `+0x724=0A`; the session model's
idle scheduling is not instruction-count-to-wall-time emulation. This experiment
does not establish interrupt progression, real waiting or UART readiness.

## Artifacts and verification

Under `experiments/tuning-installers/`:

- `a01_startup_replay.py`: bounded startup-tail and logical initializer owner.
- `a01-startup-functions.json`: three supplemental ranges, hash
  `efb73564c768b4758605014410a4cb969e534ff564d9a7b75a88287a47971d19`.
- `a01-startup-evidence.json`: seven gate/copy cases and two inherited-mode
  initializer observations, hash
  `a81643d3f9cad5416869810036d254d210c7f6657aa9ad0aed703dc64005b4d9`.
- `test_a01_startup_replay.py`: seven new tests.

The shared restricted interpreter gained only the reviewed word load-postincrement,
word store-preincrement and sequential NOP operations. Wrong-direction update modes
and aliased update registers fail closed. Existing instruction ownership is reused;
no second M32R interpreter or production integration was introduced.

**83 targeted tests passed** (previous 76 plus seven startup tests): 79.666 s wall,
79.580 s child user CPU, 0.068 s child system CPU, peak child RSS 50,840 KiB.
Previous comparable 76-test run was 79.880 s / 48,236 KiB; different coverage means
these figures do not establish a performance improvement. After enriching saved
evidence with the initializer observations, all seven startup tests passed again
in 0.297 s. Cold build, agent-token cost and physical timing are unmeasured.

Reproduce from the experiments directory:

```sh
python3 a01_startup_replay.py > /tmp/a01-startup-evidence.json
cmp a01-startup-evidence.json /tmp/a01-startup-evidence.json
python3 -m unittest test_a01_startup_replay test_a01_session_replay \
  test_a01_programming_model test_a01_block_front test_a01_target_replay \
  test_a01_programming_re test_honda_writer_audit test_honda_contract_search -q
```

Remaining work: model or observe the omitted privileged/peripheral startup,
validate execution at relocated addresses rather than logical ROM addresses,
trace timer/interrupt and complete UART transmit progression, and obtain
attributable physical captures. No electrical recovery guarantee follows from
these offline results.
