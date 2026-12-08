# Honda offline validation gate

## Result

The Honda/A01 offline gate is implemented and passing:

**175 tests planned and run; zero failures, errors, skips, expected failures or
unexpected successes.** Status: `passed_within_declared_model`.

This is a defined software-validation result, not an assertion that all Honda
models, every device behavior, or physical programming/recovery are resolved.
The gate explicitly records its unexecuted/unknown external boundaries.
The family's approval status, disclaimer included, is
[synthetic-offline only](TUNING_SYNTHETIC_APPROVAL.md).

## One command

From the repository root:

```sh
python3 experiments/tuning-installers/honda_offline_gate.py \
  --output experiments/tuning-installers/honda-offline-gate-result.json
```

Without `--output`, JSON goes to stdout. Test progress and diagnostics go to
stderr. With `--output`, the caller explicitly authorizes writing that local
report; overwriting research Python source or indexed input evidence is rejected
before tests run. This command never opens an ECU, USB or serial device.

The script selects every `test_a01_*.py` and `test_honda_*.py` module adjacent to
it. It runs the actual suites, indexes retained input/evidence and code digests,
and reports counts and failures. Gate-generated result files are not recursively
included as input evidence.

Exit zero requires a nonempty complete run with **all outcome counters clear**.
A unittest `OK (skipped=1)` is deliberately insufficient. Missing external inputs
are not converted to passing skips, and a partial or empty suite cannot pass.
Use the documented pinned reference inputs; they are not bundled or fetched by
the gate. This is not a repository-wide Node or multi-family gate.

## Hidden working-directory dependence removed

The first root-directory execution ran 175 tests with no failures/errors but
skipped `test_fixture_bound_to_local_image_when_available`. Its relative path
looked outside the repository when launched from the root, even though the
pinned image was present. The strict gate correctly returned exit one.

The producing input lookup now uses the existing `honda_writer_audit.inputs()`
owner. It is hash-bound and independent of the current working directory. The
image-binding test is no longer optional inside this offline suite; unavailable
inputs fail instead of yielding an apparent pass. This also removes a duplicated
path/identity interpretation rather than adding a cwd workaround to the gate.

The initial nonpassing result is retained separately as
`honda-offline-gate-initial-result.json`. The final result is
`honda-offline-gate-result.json`. The initial result does not indicate a missing
image or target failure; it records a test-path coverage defect that was fixed.
Earlier passing runs launched from the experiments directory are not invalidated
by the root-directory path bug.

## Host command-correlation gap addressed

The checked transport in `a01_host_transport.py` now validates reply command
identity as well as echo, type, length and checksum:

- Reviewed `FE` wake is exactly `FE 04 72 8C` and expects reply command `72`.
- Reviewed `7D`/`7E` programming requests require subtype `01` and a command byte;
  the response command must match that byte.
- Unsupported wake payloads, missing command/subtype and Boolean header-width
  inputs fail before the pipe is written.

A new executed adversarial case supplies a valid-checksum command-03 response to
a command-02 request. The unchanged pinned source accepts it; the checked
candidate rejects it at the byte-stream owner. Legitimate four-byte metadata
replies and the complete 3,098-exchange candidate programming run still pass.

This is response-command correlation, **not a transaction-ID mechanism**. The
protocol has no new sequence identifier, and this check cannot distinguish a
stale reply carrying the same command. No transport guarantee beyond the
implemented checks is inferred.

The original source remains unchanged as historical evidence. The checked
transport is an isolated offline candidate, not a live REA provider or upstream
patch installed into the downloaded application.

## Current coverage

The gate includes:

- Honda definition identity, storage, engineering-cell and precision audits;
- original tuner formatting/parsing, writing and retry behavior;
- byte-bound target command handling and flash/persistence worker models;
- one-state application entry, programming startup, relocation, timer-handler,
  worker and boot-UART execution;
- original raw host reads and a separately checked transport over fragmented
  byte streams, including empty reads and timeouts;
- sixteen injected persistence-cut outcomes and actual marker-selector behavior;
- gate policy and input/output ownership tests.

Detailed executed evidence is linked from
[TUNING_A01_COMPLETION_STATUS.md](TUNING_A01_COMPLETION_STATUS.md).

## Measurements and remaining boundaries

Final gate run: **347.716 s** measured validation time, **347.552 s self CPU**,
**0.082 s child CPU**, Linux self peak RSS **89,936 KiB**, child peak RSS
**80,668 KiB**. Peak values are reported separately; their sum is not claimed as
simultaneous process-family memory. Suite loading/import time precedes the
measured validation interval. The unittest runner itself reported 347.714 s.

Previous 168-test run: 346.199 s wall, peak child RSS 87,636 KiB, measured from an
outer process. Coverage and measurement boundaries differ; no speed or memory
improvement is claimed. Token cost, cold build and hardware timing are unmeasured.
Fourteen fast host/gate policy tests also passed independently in 0.332 s; the
changed target fixture tests passed from the root (seven tests, 1.698 s).
Compilation of changed Python modules and incremental `git diff --check` passed.

The machine-readable result preserves these boundaries:

| Boundary | Status |
|---|---|
| Real libftdi / OS USB driver | Not executed |
| Full normal reset/application startup | Not executed |
| Device-accurate MMIO and asynchronous IRQ arbitration | Not established |
| Physical recovery outcome | Unknown |

The known software contracts have a repeatable passing gate. Those external/model
boundaries remain real limitations; a passing gate must not be relabeled as
complete device emulation or unconditional ECU readiness.
