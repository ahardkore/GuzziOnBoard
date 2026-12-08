# A01 solution search and startup-prefix execution

> [Unified Honda follow-up](TUNING_A01_UNIFIED_REPLAY.md): one machine now runs application entry,
> startup, relocated workers, firmware timer handling and full boot UART replies.
> All 160 Honda/A01 tests pass; physical/device-model boundaries remain explicit.

## Outcome

A fresh public-source search supplied a concrete missing piece: M32R PSW and
SPI/SPU stack-bank semantics in GNU's simulator. Those rules now support executing
**0x52CC through the startup copies and into the copied initializer, on one
machine**, stopping at the relocated worker loop `0x806EC4`.

**100 targeted tests pass.** This is additional offline execution coverage, not
proof of successful hardware initialization or completion of the entire task.
Peripheral side effects, asynchronous timing and a unified reset-to-wire run
remain unresolved. The search did not supply attributable A01 programming or
interruption captures in the inspected results.

## Search provenance, 2026-12-07

Used GitHub repository search for `m32r emulator`, `honda ecu flasher`,
`M32176 manual`, `"38770-MGP-A01"`, `honda ecu capture`, and
`honda keihin protocol`. The exact-A01 and capture repository queries returned
zero repositories. That is a limited repository-metadata search, **not** proof
that public captures do not exist. No authenticated code-search coverage or
exhaustive proprietary-tool analysis is claimed.

Pinned inspected blobs and digests are retained in
`experiments/tuning-installers/a01-closure-search-manifest.json`.

### Useful: GNU M32R control semantics

[GNU simulator source, RTEMS mirror](https://github.com/RTEMS/sourceware-mirror-binutils-gdb/blob/a78af05bc140b84fd2a84bf5c5430f475a7eebf3/sim/m32r/m32r.c),
commit `a78af05bc140b84fd2a84bf5c5430f475a7eebf3`,
SHA256 `2f87894b869f3496cfbe2bd3318ee304d33cb9fa024c40eeff9fc3df7c79b327`.

`m32rbf_h_cr_get_handler` / `m32rbf_h_cr_set_handler` show:

- PSW bit `0x80` selects user stack (SPU); clear selects interrupt stack (SPI).
- Writing the active stack control register writes architectural r15.
- Writing the inactive stack register stores that bank without changing r15.
- Changing PSW stack mode saves the old active r15 and restores the other bank.
- Condition bit and visible PSW bits are handled separately.

These are public simulator semantics, not a substitute for an exact-device
peripheral manual. The model implements only PSW/SPI/SPU and the previously
supported CBR read; it does not claim all control registers or interrupt entry.
Control state must be explicitly supplied. Existing experiments without it still
reject PSW/SPI/SPU access rather than assuming a machine mode.

### Honda candidates: not a captured A01 solution

- [KOOD2003 Honda flasher](https://github.com/KOOD2003/honda-flasher/blob/8bc4c9f5c989ca15246d482c632371ba505173f4/honda_webusb_flasher.html):
  inspected protocol signatures and `KLine.send`. It sends a command, accumulates
  echoed bytes plus a length-delimited response and checks the response checksum.
  Source comments claim a tested port, but those comments are not independent
  runtime evidence. No attributable A01 program/recovery capture was in the
  inspected HTML/empty README. The script was **not executed**.
- [Android HondaEcuProtocol](https://github.com/onbeebee2225-dev/Honda-ecu-flasher/blob/b05b6d5e7d1ece6c3c0508b4e7ac199c1e1a2a9e/app/src/main/java/com/example/hondaecuflasher/HondaEcuProtocol.kt):
  the class explicitly labels itself read-only and says write/flash is not enabled
  pending validation. Its preliminary initialization timing is not A01 proof.
- [Ford M32R emulator](https://github.com/Bazs07/ff35-ipma-re/blob/c99abbc3f74b240759320c030b8e79c56483981c/emulator/m32r_emu/src/cpu.rs):
  source inspected as an emulator candidate; it targets another ECU/MCU context.
  It was not run or used as an A01 hardware oracle.
- `KaracaPK/Honda-Ecu-Flasher`: tree inspection exposed `ecuData.dat`; no code or
  capture analysis of that data was performed.

A different flasher UI or shared checksum routine is not a solution to the
remaining physical startup and recovery questions.

## New continuous prefix/initializer experiment

`a01_prefix_replay.py` creates one explicitly initialized machine and executes:

1. `0x52CC`: PSW set to zero.
2. SPU set to `0x809C00`, SPI set to **`0x80A000`**.
3. The reviewed prefix's exact MMIO writes.
4. All three actual startup copy loops.
5. The conditional peripheral gate.
6. When the gate passes, the byte-bound initializer at RAM `0x806D48`, stopping
   at RAM `0x806EC4` before running the worker loop.

MMIO is a deliberately **explicit register-file model**: exact peripheral
constant addresses from the reviewed prefix have write sinks; writes are retained
for subsequent reads and recorded with widths. Unspecified access is not globally
permitted. Initial values are explicit zero except the two supplied gate samples.
No timer, GPIO, UART, write-one-to-clear or other device side effects are inferred.

Both initial PSW modes (`00` and `80`) reach the same configured stack state when
samples permit entry. At RAM entry, r15 is `0x80A000`; at the worker-loop boundary,
r15 is **`0x809FFC`**, with the initializer caller frame still active. SPU remains
`0x809C00`. This removes the earlier experiment's synthetic `0x900000` stack from
**this** prefix/initializer replay; older reports accurately describe their own
separate experiments.

The handoff flag `+6FC=1` is still explicitly supplied from the separately tested
application-entry path, and inherited RAM starts zero. Timer `+714` is produced
as `66`, not forced expired. EEPROM BD/BE/BF are scripted zero reads. Two gate
failure cases stop at `0x5514`, without fabricating successful entry.

This is **not yet** reset-to-wire continuity: application entry is not executed on
this same machine, the worker loop is not run here, and harness run boundaries
supply a sentinel link register. Real peripheral semantics and interrupt scheduling
are not established merely by retaining a register's last written value.

## Artifacts and checks

Under `experiments/tuning-installers/`:

- `a01_prefix_replay.py`, `test_a01_prefix_replay.py`.
- `a01-prefix-functions.json`, SHA256
  `a8b6d89ddba52590d6449b08e5ec5c6da950885f7809cc92c300c104739f3599`.
- `a01-prefix-evidence.json`, SHA256
  `7ff33201c8fdb1acb5a86324e77df080138413d10ade668aeb761a8be981dfd4`.
- `a01-closure-search-manifest.json`: public-source commits, URLs and SHA256s.

The four new tests cover saved continuous-run evidence, successful/failed gates,
stack-bank switching and active/inactive writes, PSW visible-bit masking, fail-closed
missing/invalid control state and image/fixture identity.

**100 targeted tests passed**, 83.002 s wall, 82.923 s child user CPU,
0.068 s child system CPU, peak child RSS 57,392 KiB. Prior 96-test run:
83.641 s / 59,488 KiB. Coverage differs; no performance improvement is inferred.
Cold build, agent-token cost and physical timing remain unmeasured. Bytecode
compilation and `git diff --check` also passed.

From `experiments/tuning-installers`:

```sh
python3 a01_prefix_replay.py > /tmp/a01-prefix-evidence.json
cmp a01-prefix-evidence.json /tmp/a01-prefix-evidence.json
python3 -m unittest test_a01_prefix_replay test_a01_transport_replay \
  test_a01_relocated_replay test_a01_startup_replay test_a01_session_replay \
  test_a01_programming_model test_a01_block_front test_a01_target_replay \
  test_a01_programming_re test_honda_writer_audit test_honda_contract_search -q
```

## Completion decision

The search resolved an implementation gap in stack semantics and enabled a
larger continuous execution segment. It **did not complete physical programming
or recovery validation**, nor the remaining interrupt/peripheral and unified
reset-to-wire software model. Those limitations cannot responsibly be replaced
with a claim of completion just because unrelated public tools exist.
