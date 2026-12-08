# A01 copied-RAM initializer execution

> [Search and prefix follow-up](TUNING_A01_SEARCH_AND_PREFIX_RE.md): pinned GNU stack semantics now support
> `52CC` through the copied initializer on one machine with explicit MMIO;
> 100 targeted tests pass. Peripheral side effects and physical recovery remain open.

> [Consolidated completion status](TUNING_A01_COMPLETION_STATUS.md): complete boot reply register traces,
> 96 targeted tests, and explicit remaining software/hardware closure requirements.

## Result

Follow-up to [startup-tail RE](TUNING_A01_STARTUP_RE.md): the restricted offline
interpreter now executes the initializer at **RAM `0x806D48`**, using the actual
bytes copied by the reviewed startup-tail instructions. It reaches the relocated
worker-loop boundary **`0x806EC4`**. The worker loop itself is not executed.

Four paired cases compare logical-ROM and copied-RAM execution, using inherited
mode `0/1` and explicit initial RAM fill `00/A5`. Each pair produces the same
SHA256 over the full modeled RAM window `0x804000..0x809FFF`. All seven calls in
each initializer run occur at their relocated addresses. Instruction-word counts
are identical within each pair: **3,142** with inherited mode zero and **3,145**
with mode one.

This closes the previously unexecuted **relocated initializer** sub-gap. It does
not close complete reset, privileged/peripheral startup, interrupt timing, UART
delivery or electrical recovery. The complete 3,098-exchange tuner-session replay
remains a separate experiment with its documented supplied initialization state.
There is no new live-target or production programming capability.

## Address and instruction ownership

Pinned image SHA256:
`c0fb37e60fbf38a8479166a5ef9ca0fdcc8b4f7c37de97f9dadaab1db0da0764`.
The existing hash-bound `a01-startup-functions.json` is reused without change.

The prior replay executes the copy from ROM `0x1940` to RAM `0x804004`, giving
delta **`0x8026C4`**. The shared interpreter's new `install_relocated()` method:

- requires each row and each PC-relative target to lie inside the explicitly
  supplied copied source extent;
- checks each installed instruction's four RAM bytes against its reviewed row;
- rebases PC-relative branches and calls, including calls to explicit scripted
  leaf services;
- leaves register-indirect transfers and absolute data addresses unchanged;
- rejects overlap with installed code and installs atomically;
- rechecks byte identity at every executed relocated instruction fetch, rejecting
  mutation after installation rather than executing stale decoded semantics.

Decoded instruction semantics remain owned by `a01_m32r_replay.py`. This is not a
second emulator and does not claim to dynamically decode arbitrary RAM code.
Only the selected reviewed rows are installed. An unreviewed worker-loop entry
still fails closed.

For example:

- ROM `0x4684` (`push lr -> bl 0x4698`) executes at RAM `0x806D48` and calls RAM
  `0x806D5C`.
- The initializer's EEPROM read leaf at ROM `0x4120` is called at RAM `0x8067E4`.
  That address has an explicit alias to the same scripted zero-word EEPROM
  service. Without that supplied alias, execution fails outside reviewed code;
  it does not fall back to a ROM service.
- ROM `0x47EC` contains absolute data address `0x3FF30`. Its RAM alias continues
  to read **ROM `0x3FF30`**, not an incorrectly rebased data address.

The experiment uses the preexisting explicit interpreter stack (`0x900000`),
not the stack control-register setup omitted at `0x52CC..0x5488`. At the worker
loop boundary the initializer's caller-return frame remains on that stack, as
expected for a branch into an indefinite service loop rather than a return.
Stack behavior here is not proof of real hardware PSW/SPU/SPI behavior.

## State and failure observations

The RAM execution reproduces the preceding logical initializer results:
`+6=BD`, `+8=1`, `+350=1`, `+66E=1`, and timer **`+714=66`**. An explicitly set
handoff flag `+6FC=1` is preserved. Inherited mode at `+1C8` determines whether
`+1E9` and `+346` are set to one. Full-RAM equality also covers buffer setup and
copied constants rather than only a shortlist of expected bytes.

Seven new regression tests cover:

1. Saved evidence and all four paired runs.
2. Relative control-flow rebasing, unchanged absolute data address and actual
   RAM trace addresses.
3. Copied-byte mutation before installation, with no partial code installation.
4. Copied-byte mutation after installation, rejected at fetch.
5. Missing relocated EEPROM leaf hook, rejected rather than silently bypassed.
6. Wrong image and uninstalled worker-loop execution.
7. Out-of-copy relative target, rejected atomically.

These are explicit-model observations, not attributable traffic captures.
EEPROM reads BD/BE/BF return scripted zero; successful startup-tail peripheral
gate samples and inherited RAM are supplied. The omitted prefix and peripherals
are not replaced with a claim of hardware success.

## Artifacts and reproduction

Under `experiments/tuning-installers/`:

- `a01_relocated_replay.py`: copied-RAM initializer comparison and audit.
- `a01-relocated-evidence.json`: four paired runs, endpoints, call addresses,
  instruction counts, state samples and RAM digests; SHA256
  `985848e46395f30bfc8fe968ccee2aee393e17c824c5300b0c3a3eab3fef8c40`.
- `test_a01_relocated_replay.py`: seven new regressions.

**90 targeted tests passed** in 82.007 s wall, 81.922 s child user CPU,
0.072 s child system CPU, peak child RSS 51,416 KiB. The preceding 83-test run
was 79.666 s / 50,840 KiB. Coverage differs; these figures are not a speedup claim.
Cold build, agent-token cost and physical timing remain unmeasured. Bytecode
compilation and `git diff --check` also passed.

From the experiments directory:

```sh
python3 a01_relocated_replay.py > /tmp/a01-relocated-evidence.json
cmp a01-relocated-evidence.json /tmp/a01-relocated-evidence.json
python3 -m unittest test_a01_relocated_replay test_a01_startup_replay \
  test_a01_session_replay test_a01_programming_model test_a01_block_front \
  test_a01_target_replay test_a01_programming_re test_honda_writer_audit \
  test_honda_contract_search -q
```

Next unresolved boundaries are the privileged/peripheral startup prefix, actual
stack selection, worker/interrupt scheduling and end-to-end UART transmission.
No electrical interruption/recovery guarantee is inferred.
