# Honda continuation: contract search and attributable capture replay

Research date: 2026-12-07. Continues the
[A01 writer audit](TUNING_HONDA_WRITER_AUDIT.md).

## Outcome

Four additional GitHub repository queries led to **nine pinned repositories and
26 verified artifacts**. Two historical ECUemu logs provide **2,142 complete
source-attributed CB500F diagnostic responses**. All pass the strict offline
frame reviewer added in the preceding continuation.

This closes a specific evidence gap: that reviewer is now exercised against
attributable historical traffic as well as invented adversarial frames.
It does **not** establish A01 write acknowledgments. The logs contain only
`02` diagnostic response types, not `7E` requests or `0E` response candidates.
The CB500F attribution does not identify a CBR1000RR A01 ECU.

**274 isolated experiment tests pass**, including nine new contract-search
regressions (full suite: 24.141 seconds; existing `dnfile` warning remains).
No newly downloaded program was executed; no hardware, flasher, emulator or
network service was started.

## Reproducible research record

- [Queries, limits/results, repository pins and lookup error](../experiments/tuning-installers/honda-contract-discovery.json).
- [26 artifact identities](../experiments/tuning-installers/honda-contract-inputs.json):
  repository, commit, path, size, Git blob SHA-1 and SHA-256.
- [Verified capture observations and identical-blob groups](../experiments/tuning-installers/honda-contract-evidence.json).
- [Read-only checker](../experiments/tuning-installers/honda_contract_search.py).
- [Regression tests](../experiments/tuning-installers/test_honda_contract_search.py).

The searches were `HondaECU write log in:readme`, `Honda Keihin flash protocol
in:readme`, `HondaECU recovery in:readme`, and `CBR1000RR Kline in:readme`.
Each requested up to 15 repository results; this is bounded discovery, not an
exhaustive Internet search. Recursive trees were checked for truncation and
selected blobs verified. Unselected files and linked external forum content
were not treated as reviewed evidence. `RyanHope/HondaECU` metadata/tree/issues
lookups returned HTTP 404; the cause is unknown, not assumed to be deletion.

## Attributable historical capture results

[ECUemu at 9d61d606](https://github.com/atoid/ECUemu/tree/9d61d60600cd6c0cd634738586db91b9b41dfae4)
labels its logs as real data from a running **CB500F**. That is an upstream
attribution, not independent physical validation by this project; year and ECU
part number are unspecified.

| Committed log | Records | Type `02` envelopes passing length/type/checksum | Table `71/11` | Table `71/D1` |
|---|---:|---:|---:|---:|
| `logs/ECU-2018-04-18T04-31-52.txt` | 760 | 760 | 380 | 380 |
| `logs/ECU-2018-04-23T18-34-50.txt` | 1,382 | 1,382 | 691 | 691 |
| Total | **2,142** | **2,142** | **1,071** | **1,071** |

No blank, malformed or rejected records occur in these two selected logs.
Every record is consumed; malformed records would retain their line number and
reason rather than being skipped or resynchronized. The four-digit timestamp
suffix is preserved **as text**, not assumed to represent a physical interval.
No timing or baud-rate reproduction claim is made. Both logs have zero lexical
timestamp backsteps; midnight/backstep behavior is separately tested without
guessing elapsed time.

The checker explicitly supplies response type `02` to the envelope reviewer;
it does not accept a frame merely by trusting its own first byte. Table counts
are identifiers in `71` payloads, not independently calibrated RPM, temperature
or fault semantics. The files contain responses rather than complete paired
request/response exchanges. Structural frame validity still does not mean a
positive programming acknowledgment.

## Source comparison: why this does not close A01 programming yet

### Simulator golden vectors are not physical write captures

[TunerPro-HondaECU at faecb891](https://github.com/AlexDev-TH/TunerPro-HondaECU/tree/faecb891fd1f009b11fc0ce752cc173b5e41f096)
provides C++ writer source, `tools/gen_golden.py`, `tests/golden.inc` and
`tests/sim_ecu.h`. The README reports developer hardware success, but also
explicitly distinguishes simulator tests from real bike behavior.

The generator extracts command frames from HondaECU Python code. In
`tests/sim_ecu.h`, `handle_block` checks 64/128-byte blocks, updates simulator
memory, and returns `reply1(0x7E, {0x06, 0x00})`. This is valuable implementation
and test evidence; it is **not an attributable captured A01 acknowledgment**.
Neither the simulator nor the generator was run here.

The C++ writer differs from the older selected Python writer: it supports a
64-byte fallback on first-block timeout, examines a seven-byte reply's returned
address, and uses different keepalive behavior. Its length arithmetic truncates
input to a whole number of blocks. Those differences are source observations,
not tested hardware contracts. Passing simulator tests cannot choose which
behavior a specific A01 ECU requires.

### Grom/Monkey work has a different target and explicit inferred transitions

[gromecu at 33c8fb26](https://github.com/traeak/gromecu/tree/33c8fb26114a834ed0f874e40f66be79465b69a5)
credits HondaECU/eculib and links ECUemu captures. Its targets are Grom/Monkey
variants, not CBR1000RR A01. The README explicitly says motorcycle testing has
not occurred and describes simulator self-consistency limitations and inferred
erase/state transitions where newer eculib source was unavailable.

Following its capture citation led to the actual CB500F logs above. **Those logs
do not independently validate its flash-block, erase, lost-ACK or recovery
behavior.** This audit does not generalize the project's broad verified-frame
language into captured proof for every operation. Its Zig code and simulator
were inspected only; no build or emulator execution occurred here.

### Fork counts are not independent corroboration

The pinned `src/threads/kline.py` blobs in:

- [Adeen117/HondaECU at b59ae98b](https://github.com/Adeen117/HondaECU/tree/b59ae98baf092def23d7c34d5ef5f43bd6aba952),
- [aeaphichart/HondaECU-1 at b59ae98b](https://github.com/aeaphichart/HondaECU-1/tree/b59ae98baf092def23d7c34d5ef5f43bd6aba952), and
- [Cyclegadget/HONDAECU_2.1 at fccb3106](https://github.com/Cyclegadget/HONDAECU_2.1/tree/fccb310639daa48e9d0731d098087c7a92f9726e)

are **byte-identical** by SHA-256. The report groups them as one source artifact,
not three independent observations. The worker's handling of five/seven-byte
replies and first-block fallback is implementation ancestry, not capture proof.

[AlexKovalevich/HondaECU at db0a6cb8](https://github.com/AlexKovalevich/HondaECU/tree/db0a6cb8e516aac2406a231380c93e258c722b7c)
and [WiseNoodle's suite at 85431bd8](https://github.com/WiseNoodle/honda-moto-ecu-suite/tree/85431bd831b2c50a640fac35dccf36c09df20c07)
add related source leads, including M32R work. Existing baseline Honda research
already cites AlexKovalevich and aeaphichart; pinning/reviewing them here is not
new support or proof of independent protocol discovery. No selected artifact
provided a paired A01 write/interruption/readback capture.

### CBR250R work cannot substitute for A01 identity

[CBR250r-remap at 6bd7f48c](https://github.com/neilson66/CBR250r-remap/tree/6bd7f48c491fb72f5c41c61bf1dda5388412ce8a)
identifies a 2012 CBR250R/MC41 project and explicitly separates read-only backup
work from later remapping/recovery. Its selected README, ROM and remap source
are leads, not proof of A01 compatibility. Ride-log filenames in its tree are
not treated as programming captures, and those logs were not downloaded in this
pass. Model names, 56 KiB image layout and read-only safeguards are not an A01
write contract.

## Remaining closure gates, now narrowed

1. **A01 positive/negative block replies:** exact paired traffic and ECU identity,
   not a simulator response or a five-byte length check.
2. **Erase/finalize/readback:** attributable exchanges establishing completion
   semantics and independent verification of the full intended image.
3. **Lost reply and interruption:** evidence distinguishing accepted data from
   rejected data and documenting recovery prerequisites; no assumption that
   retrying a block or restarting erase is harmless.
4. **Variant binding:** no promotion from CB500F/CBR250R/Grom capture coverage to
   CBR1000RR programming support.

The older writer's defects and the strict envelope review remain reproducible.
The captured diagnostic evidence now exercises that reviewer on real historical
input. This is genuine incremental closure, **not full-family programming or
recovery readiness**, and no absence here proves global nonexistence of evidence.

## Reproduce / restore

```sh
.venv/tuning-installers/bin/python experiments/tuning-installers/honda_contract_search.py --fetch
# Cache-only audit:
.venv/tuning-installers/bin/python experiments/tuning-installers/honda_contract_search.py
.venv/tuning-installers/bin/python -m unittest discover -s experiments/tuning-installers -q
```

`--fetch` restores only absent pinned blobs using `gh`; corrupt cache entries
fail rather than being overwritten. Existing restore logic is reused, with
size and both digest checks before content is accepted. The CLI emits report
JSON, not source code, raw maps, a tune, an ECU command stream or a readiness
approval. Downloaded sources remain in ignored reference storage.
