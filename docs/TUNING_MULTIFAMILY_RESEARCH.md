# Honda, Suzuki, Kawasaki and Yamaha: bounded evidence expansion

Research date: 2026-12-07. **Partial coverage, not four fully supported tuning families.**
This continuation closes specific offline evidence/reproducibility gaps. It does not
claim exhaustive Internet discovery, introduce application support, or enable ECU writes.
Physical validation is excluded. Capture analysis is labeled separately from synthetic
mutation tests; neither reproduces electrical behavior or recovery timing.

## Delivered

- 17 executed GitHub repository queries; 11 repositories pinned to commits with
  non-truncated recursive trees. Search terms, result limits/counts and commits:
  [`multifamily-search.json`](../experiments/tuning-installers/multifamily-search.json).
- 41 selected source, documentation, image and capture blobs verified by byte count,
  Git blob SHA-1 and SHA-256. Exact paths and identities:
  [`multifamily-inputs.json`](../experiments/tuning-installers/multifamily-inputs.json).
  Firmware and third-party code stay in ignored reference storage, not this patch.
- A read-only local checker, 13 new tests and saved observations:
  [`multifamily_check.py`](../experiments/tuning-installers/multifamily_check.py),
  [`test_multifamily_check.py`](../experiments/tuning-installers/test_multifamily_check.py),
  [`multifamily-evidence.json`](../experiments/tuning-installers/multifamily-evidence.json).
- Full isolated experiment suite: **233 tests passed**, 12.069 seconds. Existing
  `dnfile` compressed-integer warning remains. No upstream program was executed;
  no serial/CAN connection, image output, installer or application integration.

## What actually changed

| Family / bounded target | Closed in this continuation | Still not established |
|---|---|---|
| Honda CBR historical 256 KiB images | Reproducible observations across ten attributed repository images, including nine additional images beyond the baseline's exact A01 admission context; single-byte synthetic corruption detected in every image | Nine new tuning definitions, checksum-slot correctness from sum alone, market/ECU identity, programming and recovery |
| Honda Air Blade 125, source-reported 2023 | Timestamped log audit: ten explicit complete responses pass declared length and zero-sum checks; 438 separate 19-byte logged payloads agree with the logger's big-endian RPM field | Independent RPM calibration, checksums for payload-only rows, full request/response capture, image/maps/write contract |
| Suzuki GSX-R1000 K1/K2 bench TECH stream | Two committed raw streams checked without silently choosing alignment; checksum/filler ambiguities exposed | Packet boundaries from checksum alone, full diagnostic semantics, map/image integrity, firmware access/recovery |
| Kawasaki 2025 Ninja 650 CAN / older Ninja piggyback archive | Source classification and provenance gaps closed: diagnostic information is not firmware; Dynojet PVM is not OEM ECU data | Capture-backed CAN replay, OEM image/checksum/definition, programming and recovery |
| Yamaha MT-03 K-line / RL78 freeware | Existing decoder source recognized as baseline evidence; freeware claims kept separate from inspectable source | Full original MT-03 capture, RL78 algorithm/source/image provenance, variant-specific XDF and programming/recovery |

### Honda: preserve the baseline's narrow admission rule

The pinned GuzziOnBoard baseline already contains `honda_tuning.py` and the
CBR1000RR 2012 US catalog. Its checksum provider requires the exact original A01
image SHA-256, exact XDF SHA-256, 256 KiB extent, zero address base and declared
checksum. Rediscovering HondaECU is **not** a new implementation.

The ten images in [HondaECU at dbb8d37](https://github.com/roccofz1/HondaECU/tree/dbb8d37bfb5dfd6d5d2b001ec44d8774063b9109)
cover repository-labeled CBR1000RR 2006–2016 and CBR600RR 2007–2008 variants.
All ten whole-image sums are zero modulo 256; flipping bit zero of byte zero
makes each residue 255. These are historical input observations and synthetic
mutations **in memory**, not programmed or emitted images. A sum is invariant
under compensating changes and byte permutations; it cannot prove identity or
the correct location of a checksum slot. No baseline admission guard is relaxed.
Only the known 2012 US XDF is present in that source tree.

[Honda Air Blade source at bc00b3a](https://github.com/quangvd917/ab125-kline/tree/bc00b3a92dff7290e1ee00f6542ac7ba5badbf5e)
provides `docs/sample-logs/kline_20261015_195751.txt`. The audit retains one echo
mismatch and one initialization failure rather than presenting only successes.
Ten explicit `INIT OK`/`Table ... ->` responses have zero length/checksum
failures. The 438 `rpm=... | raw ...` records are payloads, **not full frames**:
there is no checksum assertion for these records. Matching the logger's RPM
text only demonstrates internal agreement, not independent sensor calibration.
DTC implementation ancestry is credited upstream to HondaECU; these are not
independent confirmations of every protocol feature.

[Honda WebUSB source at 8bc4c9f](https://github.com/KOOD2003/honda-flasher/tree/8bc4c9f5c989ca15246d482c632371ba505173f4)
adds an ECM offset CSV and browser implementation. Its own page distinguishes
simulated ECU logic from an untested FTDI WebUSB connection. An offset database,
heuristic image detection or simulator claim is not proof of ECU fitment or
recoverability. No browser/flashing code was executed here.

### Suzuki: a passing checksum is not a packet boundary

[GSX-R1000 bench repository at d0d5b97](https://github.com/tendai98/GSXR1000-K1-K2-ECU-Experiment/tree/d0d5b9755f2bb5f2b840d5ba4c8035a8c181a0ad)
identifies the unit as Suzuki 32920-40F30 / Denso 112100-0820 and reports a
one-way 7812.5 baud, eight-byte TECH stream. This is not interchangeable with
later SDS/K-line access. The repository explicitly excludes fuel-map/firmware
read/write and reports the bench unit ultimately failed.

The committed `tech56_7812_20s.bin` has 452 bytes. At phase zero there are 56
complete blocks, 55 zero sums, **16 all-zero filler blocks**, and four trailing
bytes. At phase four all 56 blocks checksum. The checker exposes all eight
phases and selects **none**. It neither discards failed blocks nor calls zero
filler valid ECU telemetry.

The dealer capture has 480 bytes: phase zero gives 60 nonzero blocks with zero
sums. Shifted phases also pass on their available complete blocks because
repeated cyclic data preserves the sum. Thus even this cleaner stream does not
independently establish framing. Source-reported coolant resistor measurements
and decoding semantics remain attributed observations, not newly calibrated
facts in this checker. `crooked/SDSAVR` is separately pinned as protocol-source
research; it does not extend this K1/K2 unit into SDS support.

### Kawasaki: two different meanings of “tune” and “dump”

[CAN tools at e25f25e](https://github.com/flexhack/kawasaki-can-tools/tree/e25f25e0dd3f0eece87fa5c34576e9a3fcd897db)
contain mode 01/09 and identification-DID requests. The source explicitly
excludes firmware/security/download/flash. No committed raw diagnostic capture
was identified in the selected tree. The scripts were inspected, not imported
or run: even a nominally read-only ECU request is real hardware interaction.

[Ninja650Tune at f91898c](https://github.com/pingywon/Ninja650Tune/tree/f91898cde8cc6b0e743c8d4666dd0b2d0f40c112)
contains recovered Dynojet PVM files and a bounded 44×10 map parser. That is
piggyback-controller evidence, not an OEM ECU checksum, stock image or flash
protocol. Its provenance/audit documents do not independently establish AFR,
fitment or safe tuning. No PVM parser execution or map suitability claim here.

### Yamaha: don't count rediscovery or executable lists as closure

[MT-03 K-line at 0f7fef8](https://github.com/smiddelkoop/yamaha-kline-ubuntu/tree/0f7fef82d1987923198b53ffa001d09ed1ceae4e)
is already named by the baseline Yamaha research catalog at the same commit.
It documents optional-leading-01, five/six-byte additive-checksum frames. The
selected annotated excerpt is not the full capture needed to reproduce the
upstream 4630/4656 count. Temperature and status interpretation remain bounded
by that source's caveats. Existing baseline NetworkDir checksum and R9/MT07
broadcast/DBC references likewise are not new closure from this search.

[dr-tech-21 RL78 at 9e0a7d5](https://github.com/dr-tech-21/Yamaha-Ecu-Flash-Program-RL78/tree/9e0a7d5e938e911ef6fb060980d60f5a21848c70)
has executables, screenshots and a short README, not an auditable flasher source
implementation. [SultonNaswan RL78 at c703e8c](https://github.com/SultonNaswan/YAMAHA-RL78-FREEWARE/tree/c703e8c1368ab5dca60e254b099b23a9b0981bc0)
has a README and executable; its supported-variant list and pending XDF claims
are not verified coverage. Executables were neither downloaded nor executed.
The linked external BIN repository is a lead, not reviewed image evidence.

## Reproduce / restore

From the repository root:

```sh
# Fetch only missing, manifest-pinned GitHub blobs; verify before writing cache.
# Requires the already configured gh connection. Never overwrites a bad cache.
.venv/tuning-installers/bin/python experiments/tuning-installers/multifamily_check.py --fetch

# Existing cache only; JSON to stdout, no hardware interaction.
.venv/tuning-installers/bin/python experiments/tuning-installers/multifamily_check.py
.venv/tuning-installers/bin/python -m unittest discover -s experiments/tuning-installers -q
```

Checksum/frame failures remain observations in output, not permission to repair
or program. CLI success means a report was produced, **not** full-family support.
Missing/corrupt artifacts fail rather than silently substituting synthetic data.
Synthetic tests deliberately demonstrate checksum collisions, all-zero false
positives, ambiguous alignment and corruption. Raw logs/images remain unchanged.

## Remaining closure gates

1. **Honda additional CBR variants:** exact ECU/market joins plus independently
   applicable definitions; do not reuse the A01 XDF simply because size/checksum
   match. Air Blade requires complete paired traffic and an image/map contract.
2. **Suzuki:** authoritative frame boundaries and variant-specific semantics;
   firmware/map checksums and read/write contracts separate from TECH/SDS.
3. **Kawasaki:** attributable request/response captures for the specific CAN ECU;
   OEM images/definitions and a bounded programming/recovery contract. Piggyback
   maps cannot fill these OEM evidence gaps.
4. **Yamaha:** full source capture and identifiable RL78 image/algorithm/definition
   tuples, not GUI executables or supported-model claims.
5. For every family, an offline capture-backed programming state machine requires
   attributable erase/write/verify/failure traces and explicit unknown handling.
   Simulated traces may test assumptions but must not invent missing observations.

This is a bounded pass over discoverable repositories and their online technical
write-ups. Search coverage and artifact selection are explicit; absence here is
not proof that no other source exists. The remaining gates stay open rather than
being relabeled “fully covered.”

### Focused follow-up

[Honda CBR1000RR A01 offline closure](TUNING_HONDA_A01_CLOSURE.md) now adds a
39-table census, 216 synthetic edit/checksum/undo cases and 24 expected
rejections. It identifies five lossy engineering-value reverse edits and adds
exact-byte hash-bound undo. The full experiment suite is now 250 passing tests;
Honda programming/recovery and broader variant applicability remain open.
