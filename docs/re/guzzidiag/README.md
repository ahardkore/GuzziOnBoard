# GuzziDiag reverse engineering: deliverables

Static analysis of the closed GuzziDiag Windows suite that ships in
`vendor/guzzidiag/tools/` of [GuzziOnBoard](https://github.com/ahardkore/GuzziOnBoard),
plus the resulting patches.

## Start here

| File                                                                                                 | What it is                                                                                                                                                    |
| ---------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| [`GUZZIDIAG_BINARY_ANALYSIS.md`](GUZZIDIAG_BINARY_ANALYSIS.md)                                       | The analysis report. Every claim carries a code address. Answers GuzziOnBoard's §0 question and recovers the checksum algorithm for all four writer families. |
| [`iaw_codecs.py`](iaw_codecs.py)                                                                     | The recovered codecs (upload transform, four checksum families) as standalone, documented Python.                                                             |
| [`test_iaw_codecs.py`](test_iaw_codecs.py)                                                           | 21 checks pinning every window (7SM, 5x, MIU G3, MIU1, 15x), the transform table and the complement rule.                                                                                  |
| [`test_iaw_codecs_runner.py`](test_iaw_codecs_runner.py)                                             | Runs those checks without pytest (`python3 test_iaw_codecs_runner.py`).                                                                                       |
| `patch/0001-guzzionboard-marelli-checksums.patch` (removed from tree; preserved in prior git history) | The GuzziOnBoard patch set as a single `git am`-able patch (already integrated).                                                                              |
| [`guzzidiag-evidence-bundle.canonical.json`](guzzidiag-evidence-bundle.canonical.json)               | REA Evidence for all 21 analyzed executables, canonicalized by `rea evidence-export`.                                                                         |
| [`evidence/`](evidence)                                                                              | One `rea inspect-with-objdump` record per executable.                                                                                                         |
| [`build_bundle.mjs`](build_bundle.mjs)                                                               | Folds those records into the bundle above.                                                                                                                    |

## The answer

`IAW7SMWriter V0.08` **does** recompute the calibration checksum, and so do the
5x, MIU G3 and 15x writers — each with a different rule:

| Family                | Rule                                                             | Where the value goes               |
| --------------------- | ---------------------------------------------------------------- | ---------------------------------- |
| 7SM                   | LE16 word sum `0x6000`–`0x7FFF` + `0x18000`–`0xAFFFF`, minus one | `0x8FF9A`, complement at `0x8FF9C` |
| 5AM / 59M / 5SM / 5DM | byte sum `0x4000`–`0x3FFFD` (or `0x4FFFD`)                       | `31 01` program frame              |
| MIU G3                | byte sum `0x20000`–`0x7FFFF`                                     | `31 01` program frame              |
| 15M / 15RC / 15P      | BE16 word sum `0x0000`–`0xBFFD`, minus `0xFFFF`                  | `0xBFFE`, "Checksum corrected"     |

## Reproducing

```bash
# claim 1: the 7SM checksum loop bounds
objdump -d /tmp/guzzidiag/bin/IAW7SMWriter_V0.08.exe | sed -n '/^  4058de:/,/^  405a23:/p'

# claim 2: the codec tests (no pytest needed)
python3 docs/re/guzzidiag/test_iaw_codecs_runner.py

# claim 3: REA agrees the bundle is well formed
rea evidence-export docs/re/guzzidiag/guzzidiag-evidence-bundle.json \
    docs/re/guzzidiag/guzzidiag-evidence-bundle.canonical.json --overwrite
```

The binaries come out of GuzziOnBoard's own vendor mirror:

```bash
cd vendor/guzzidiag/tools && mkdir -p /tmp/guzzidiag/bin
for z in *.zip; do unzip -o "$z" -d /tmp/guzzidiag/bin; done
```
