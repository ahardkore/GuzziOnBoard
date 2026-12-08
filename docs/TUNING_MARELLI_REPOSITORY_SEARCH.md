# Repository search: new Marelli evidence and remaining gaps

Date: 2026-12-07. Seven selected repository heads pinned; 20 selected blobs
verified by exact size, Git blob SHA-1 and SHA-256. Downloaded code was read,
not executed. No ECU connection, physical validation or image export.

[Search/tree/blob manifest](../experiments/tuning-installers/marelli-repo-inputs.json)
retains queries, counts, selected paths, complete commit IDs and hashes.
[Recomputed evidence](../experiments/tuning-installers/marelli-repo-evidence.json)
retains diagnostic-log consistency results, not raw calibration/ride data.

## Useful findings

### 1. 5AM: a full-sized dump includes bytes not read from the controller

Pinned sources:

- [Vasiy/onboard-logger](https://github.com/Vasiy/onboard-logger/tree/7caf4e59ae2ef83b94fa50fa11de1cdde89c8494)
  — `app/kline/flasher.py`, `fw_codec.py`, associated tests, protocol notes,
  firmware-layout/identity catalog metadata, and a timing patch.
- [denandz/5am_util](https://github.com/denandz/5am_util/tree/73ba179513bf750004e9e06e6262d94d6c300260)
  — README and `main.c`.

The logger explicitly identifies `5am_util` as its sequence/codec source.
These are not independent algorithm discoveries or two independent ECU captures.
The original README includes a source-reported verbose read transcript and warns
that response-code checking and recovery need work. It also says development
moved to Codeberg; that host was not inspected in this environment.

The C reader loops over 20 blocks, synthesizing FF for blocks 2–5. The Python
reader preserves that rule with `READ_SKIP = range(2, 6)`, `READ_BLOCK = 0x4000`,
and `READ_BLOCKS = 20`. Thus, by file offset:

| Coverage | Bytes |
|---|---:|
| Resulting file | 327,680 (0x50000) |
| Wire-requested blocks | 262,144 (16 × 0x4000) |
| Synthesized FF | 65,536 (4 × 0x4000) |
| Synthetic file interval | [0x8000, 0x18000) |

These are **source-derived coverage facts**, not measured physical geometry or
proof the omitted memory must be FF. A repeated file can agree perfectly in
those regions without either read having observed a controller byte. Do not call
such a file a complete independently read firmware backup. Exact length, matching
hashes and same-source codec tests cannot close that gap.

The Python checksum slice `[0x4000:0x4FFFE]` agrees with the already modeled
5x program-frame sum end 0x4FFFD. This is cross-source consistency with explicitly
shared lineage, not stock-image checksum confirmation.

The newer writer retains a `confirmed` boolean and may return `confirmed=False`
after programming timeout/pending-without-final-positive. Its scripted tests
exercise this distinction. It does not perform independent post-write readback
inside `write`. Its comments recommend readback; that recommendation is not
implemented proof of recovery. No caller-wide success-reporting defect is
asserted without tracing those callers. No downloaded writer or test was run.

**Gap disposition:** stronger provenance and explicit omitted-region accounting;
not full firmware completeness, interruption recovery or authorization to write.

### 2. Source-reported 7SM/Hypermotard capture: 16,554 diagnostic exchanges

Pinned [matfroh/hypermotard_821_logger](https://github.com/matfroh/hypermotard_821_logger/tree/5625deb1e88bed8f0ffbed67fd825f92c2b5603e)
contains a source-labeled Hypermotard 821 guide, Python logger and raw CSV.

The guide calls the controller Marelli 7SM; this is a **source claim**, not
independently authenticated controller identity. The selected logger configures
`ATSP6`, `ATCAF0`, `ATSH7E0`, and `ATCRA7E8`. Those IDs are not transferred to
11MP/MIUG4; they are a different reported target and context.

The read-only local checker parses the pinned CSV and requires exact headers,
complete rows, finite timestamps, the recorded request/reply shapes, declared
single-frame lengths, positive service 0x61 for request 0x21, and matching
identifier echoes. Results:

- **16,554 records**, all 16,554 identifier echoes match.
- **13 identifiers**, retained as raw BE16 ranges without assigning scaling.
- First timestamp **0.302 s**, last **1091.419 s**; zero backward steps.
- Recorded request `02 21 ID`; reply `04 61 ID A B` plus adapter-text suffix.

The CSV does not contain CAN arbitration IDs, adapter initialization transcript,
ECU hardware/software identity or full bus frames. The checker consequently
cannot verify the logger's routing configuration, transport checksums, freshness,
true physical sampling cadence or scaling. Source guide assertions of channel
verification are not promoted into independent validation. No ride location or
raw row arrays are copied into the report. The corpus was not used to recommend
fuel, spark or AFR changes.

**Gap disposition:** concrete source-reported diagnostic examples and reproducible
format/echo checking; no memory/session recovery or firmware acquisition evidence.

### 3. STN protocol 33: a second implementation supports the CAN interpretation

[PcmHammer](https://github.com/PcmHammer/PcmHammer/blob/742cdceaa4f68cd5b8bcd6da3f0bc1d045d63550/Apps/PcmLibrary/Devices/ScanToolDeviceImplementation.cs)
selects `STP 33` in its `BusProtocol.Can500k` branch, describes it as ISO 15765,
11-bit, 500 kbit/s, and then sends `AT CAF1` for firmware-managed ISO-TP.
This is concrete third-party **implementation evidence**, in a GM context, not
a primary STN specification or a capture of GuzziCanDiag.

Together with the previously pinned python-OBD selector table, it supplies a
second reason not to accept the existing claim that protocol 6/33 establishes
ISO 9141-2. It does not prove the behavior of a particular STN firmware/clone,
GuzziCanDiag's full formatting sequence or Vgate's `ATP2 33`. The latter query
returned only six same-repository GuzziOnBoard metadata hits, not independent
corroboration. Actual 11MP/MIUG4 application semantics remain unknown.

**Gap disposition:** STN command interpretation is better corroborated; actual
controller transport and application need attributable traces/specifications.

## Leads screened but not promoted

| Repository | Disposition |
|---|---|
| [NetworkDir/moto-ecu-checksum](https://github.com/NetworkDir/moto-ecu-checksum/tree/0849357fbdee09779a8b1a910ee3cc29e03325e3) | Current head is exactly the existing upstream pin. No newly recovered Marelli body or independent stock fixture from its inspected tree/README. |
| [XMCesari/guzzidiag-nix](https://github.com/XMCesari/guzzidiag-nix/tree/064c3b0e932df6560f16666d837fbae305e6b726) | Packaging/distribution lead. README lists tools, not new ECU source algorithms or captures. No package was installed. |
| [emanuelemerlo/marelli-iaw-ecu-studio](https://github.com/emanuelemerlo/marelli-iaw-ecu-studio/tree/07f91b0105c9746a58d9fecabc3866008887efee) | README targets 1990s FIAT/Lancia/Alfa car ECUs and says early development, not tested on a real car. Similar Marelli/P8 labels do not establish motorcycle compatibility. |
| GuzziOnBoard search hits | Same research lineage; not independent authentication or controller evidence. |
| Generic remapping/emissions-oriented advertisements in repository search | No attributable exact-family implementation/capture established; not downloaded as executable tools. |

## Search coverage and limits

Selected queries include repository searches for `GuzziDiag`, `GuzziCanDiag`,
`MIUG4`, `IAW15x`, `IAW reader`, `Marelli ECU`, `Marelli checksum`, `11MP ECU`,
and `moto ecu checksum`; code searches for `STP 33`, `STP33`, `ATP2 33`,
`_11MP_StoredData.bin`, and `get_marelli_iaw15M`.

Queries are indexed and capped at 20–30 inspected metadata hits. `STP33` was
especially noisy (7,328 results, first 20 inspected); `STP 33` returned 358,
first 30 inspected. No arbitrary history, all-forks, release-asset or non-GitHub
coverage is claimed. No new matching Rexxer native implementation, attributable
stock 15x image, or 11MP/MIUG4 memory/recovery sequence was established. Zero
search results mean zero results for that query, not absence of such evidence.

## Reproduce

All fetched blobs remain under ignored `_reference/tuning/repo-gap-search/downloads`.
The retained manifest supports restoration with `gh api repos/{repository}/git/blobs/{git_blob_sha1}`;
decode its base64 content to the selected cache-relative path, then let the shared
artifact verifier check size/SHA-256/Git blob identity. No fetched paths or code
need to be executed. Restoration must preserve the manifest pins, not current HEAD.

```sh
.venv/tuning-installers/bin/python experiments/tuning-installers/marelli_repo_check.py \
  --cache _reference/tuning/repo-gap-search/downloads \
  --check experiments/tuning-installers/marelli-repo-evidence.json

.venv/tuning-installers/bin/python -m unittest discover \
  -s experiments/tuning-installers -q
```

The report's raw-log parser is scoped to this recorded adapter-text format, not
a general CAN/ISO-TP implementation or authenticated capture admission. Malformed
lengths, negative/nonfinite timestamps, mismatched echoes, malformed CSV and empty
or oversized input reject; time reversals remain visible rather than reordered.
All **195 tests pass**, including seven new checks of these rules and the actual
pinned input. The 20-blob/log evidence CLI comparison, Python compilation, local
report links and `git diff --check` pass. The existing dnfile compressed-integer
warning remains visible. No equivalent-work performance or token
baseline was measured; no efficiency claim is made.
