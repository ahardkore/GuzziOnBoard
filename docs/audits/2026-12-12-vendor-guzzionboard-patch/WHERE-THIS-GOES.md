# Where these patches go

Target repository: **`ahardkore/GuzziOnBoard`** (push from this sandbox is 403;
this REA branch is the durable copy).

## Series

| Directory | Base               | Patches | Result                                                                                                                 |
| --------- | ------------------ | ------- | ---------------------------------------------------------------------------------------------------------------------- |
| `./` (v2) | `e37a4bd`          | 6       | 2575 P / 7 S, `tunable_offline` 12                                                                                     |
| `./v3/`   | `2e0ca56` (v2 tip) | 2       | 2575 P / 7 S, **`tunable_offline` 13** (+Suzuki)                                                                       |
| `./v4/`   | `ca5e8d7` (v3 tip) | 1       | 2577 P / 7 S, `tunable_offline` 13 unchanged — checksum hunt, **negative**                                             |
| `./v5/`   | `5e21e5c` (v4 tip) | 1       | 2584 P / 7 S, `tunable_offline` 13 unchanged — 14CUX checksum recovered, no motorcycle family moved                    |
| `./v6/`   | `e8c4490` (v5 tip) | 2       | 2594 P / 7 S, `tunable_offline` 13 unchanged — bounded search + every `Targets/` archive opened; no new algorithm      |
| `./v7/`   | `363d7ee` (v6 tip) | 1       | 2602 P / 7 S, `tunable_offline` 13 unchanged — real BUE2D EEPROM validates the definition; every other target rejected |

Apply in order: v2's six, then v3's two, then v4's one, then v5's one.

## v3 in one paragraph

v2 was rejected for leaving the tunable list unchanged. v3 moves it: Suzuki
goes from zero definitions to **301 tables** built from the ECU's own descriptor
table (311 descriptors at `0x530B8` in the committed `docs/STOCK ECU OPEN.bin`),
which takes `tunable_offline` from **12 to 13** and unblocks all **14** Suzuki
models. It also fixes a real defect: the suite read the operator's real
`~/.guzzionboard`, so an authored definition somebody had made for themselves
changed the counts the suite pins — 12 tests failed in this sandbox for exactly
that reason. An autouse fixture now isolates the data root; the full suite
passes **with the decoy file still present**.

What v3 deliberately does **not** claim: the Suzuki definition is
`authored-not-reviewed` and stays in the per-user directory (filing it in the
bundled library would misrepresent its status _and_ still not make Suzuki
tunable); Suzuki still has no checksum (measured — zero trailer-sum candidates
in both committed images); and MBC1, the 2-make/12-model prize gated on a
checksum alone, is untouched because no MBC1 binary exists in the corpus to
measure one against.

## Verify

```bash
git checkout -q 2e0ca56 && git am -3 v3/*.patch
python3 -m pytest tests -q          # 2575 passed, 7 skipped
git rev-parse HEAD^{tree}           # daf5ff894251066c424a47f32bd389b12c21ea0b
```
