# GuzziOnBoard patch v3 — the coverage round

Two patches on top of v2's base `2e0ca56`, answering the rejection of v2:
documentation and evidence do not count as movement. This round moves the
headline for a make the catalog had zero definitions for.

## What moved

|                            | before       | after                                  |
| -------------------------- | ------------ | -------------------------------------- |
| `tunable_offline`          | 12           | **13**                                 |
| Tunable makes              | —            | **+ Suzuki**                           |
| Suzuki models unblocked    | 0 / 14       | **14 / 14** routable, tables available |
| Tables openable for Suzuki | 0            | **301**                                |
| Suite                      | 2575 P / 7 S | **2575 P / 7 S** (+1 test, hermetic)   |

Reproduced end to end:

```
BEFORE: tunable_offline=12  Suzuki in list: False
$ python3 scripts/tune_bench.py define --image "docs/STOCK ECU OPEN.bin" \
    --profile suzuki_hayabusa_gen2_research --position 0x530B8 --yes
  "tables": 301,  "status": "authored-not-reviewed"
AFTER:  tunable_offline=13  Suzuki in list: True
```

The definition is built from the ECU's **own** descriptor table — 311
descriptors at `0x530B8` in the committed Hayabusa calibration, already pinned
by `tests/test_hayabusa_research_pair.py` — not from a vendor file or a guess.

## Patches

| #    | Subject                                                                          |
| ---- | -------------------------------------------------------------------------------- |
| 0001 | tests: isolate the data root, and measure Suzuki's missing checksum              |
| 0002 | docs: which stage an authored definition moves, and the Suzuki checksum negative |

Base `2e0ca56`; final tree `daf5ff894251066c424a47f32bd389b12c21ea0b`.

## What this round is _not_ claiming

- **The Suzuki definition does not ship.** It lands in the per-user data root
  and is labelled `authored-not-reviewed`; its tables are shapes at offsets,
  not named functions. Filing it in the bundled library would both misrepresent
  its review status and fail to make Suzuki tunable (see 0002).
- **Suzuki still has no checksum.** Measured, not assumed: zero trailer
  byte-sum / word-sum / negated-sum / CRC-32-half candidates in either
  committed image. Pinned as a test so it is not rediscovered.
- **MBC1 — the 2-make, 12-model prize — is untouched.** It is gated on a
  checksum alone, with 34-table definitions already shipped, but no MBC1 binary
  exists in the corpus to measure one against, and the sole shipped MBC1 tool is
  a reader with no checksum code. The same-size `marelli_miug3` byte sum is
  adjacency, not identity.

## A defect this round found and fixed

The test suite read the operator's real `~/.guzzionboard`. With a definition
somebody had authored for themselves sitting there — in this sandbox, the Suzuki
one — `readiness_report()` returned 13 against an in-test assertion of 12, and
12 tests failed. A checkout passed or failed depending on whose laptop it ran
on. An autouse fixture now points the data root at a temporary directory;
verified by re-running the full suite **with the decoy file still in place**:
2575 passed, 7 skipped.

## Applying

```bash
git checkout -q 2e0ca56       # v2 tip
git am -3 0001-*.patch 0002-*.patch
python3 -m pytest tests -q    # 2575 passed, 7 skipped, ~6 min
```
