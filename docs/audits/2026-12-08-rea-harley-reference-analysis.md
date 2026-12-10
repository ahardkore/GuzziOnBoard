# REA Harley reference analysis

**Review date:** 2026-12-08
**Scope:** reproducible, offline REA inspection of pinned public source trees and
locally extracted installer assemblies relevant to Harley J1850/VPW diagnostics,
Harley Delphi CAN/UDS research, and adjacent motorcycle ECU tooling.
**Disposition:** historical-reference and static-analysis evidence only. No
source program, installer, updater, transport, ECU, hardware, or network was
executed.

This report supplements
[`2026-12-08-harley-delphi-public-research.md`](2026-12-08-harley-delphi-public-research.md)
and the installer audit
[`2026-12-08-motorcycle-installer-inventory.md`](2026-12-08-motorcycle-installer-inventory.md).
It records the REA receipts and boundaries so that source labels, calibration
bytes, generic protocol/checksum names, neighboring-platform code, and validated
Harley target support are not conflated.

## Method and limits

REA was run from this checkout after rebuilding the compiled runtime. Source
checkouts were fetched at the commits shown below into `/tmp` and were not
copied into this repository. The ESP32-HD, Zeppl, TC265, and passive CAN trees
were additionally inspected by ordinary local read-only searches for
source-specific semantics; none of these trees is a managed/PE artifact. No
source program, installer, updater, transport, firmware, hardware, or ECU was
executed. For each REA-imported
source tree the following read-only operation was used:

```sh
node scripts/rea.mjs import-reference-source SOURCE_ROOT \
  --detail full --format json > /tmp/rea-source-full.json
```

The source import is a historical reference inventory. Its `authority` is
`historical-reference`; it hashes files and records relationships, but it does
not execute source, prove runtime behavior, or make a vehicle-fitment claim.
The inventories are `partial` where REA's normal ignore policy excluded binary,
log, VCS, virtual-environment, or project-reference paths. An excluded path is
not an absence claim.

For selected PE files the following static operations were used:

```sh
node scripts/rea.mjs inspect-artifact FILE --format json
node scripts/rea.mjs inspect-managed-artifact FILE --format json
node scripts/rea.mjs inspect-managed-members FILE --format json
node scripts/rea.mjs inspect-managed-members FILE --type EXACT.TYPE --format json
```

These operations read PE/CLI metadata and file-backed CIL; they do not load a
CLR, resolve or execute target code, contact a service, or write the target.
The native `search` and `trace` probes were also attempted against selected PE
files. They stopped at provider selection because no native analysis provider is
configured in this Linux workspace; that is an environment limitation, not a
negative result about the files.

## REA source-import receipts

The REA importer version reported in each receipt was `rea-agents 6.8.0`.
`root_sha256` is REA's digest of the imported source graph root. `entries` and
`files` are the inventory counts, not counts of Harley definitions.

| Reference tree                                                                                                                                                    | Pinned commit                              | REA manifest ID                                                        | Root SHA-256                                                       | Inventory | Files | Known bytes |
| ----------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------ | ---------------------------------------------------------------------- | ------------------------------------------------------------------ | --------: | ----: | ----------: |
| [`ahardkore/GuzziOnBoard`](https://github.com/ahardkore/GuzziOnBoard/tree/53f02da79801ae377bae0306193c42f1c98aca2b)                                               | `53f02da79801ae377bae0306193c42f1c98aca2b` | `hsm_9114ec6b4fbc591093ece2c5df429a55f005b941827a80e01993d87315e3934e` | `4a36ba1a28235745b7f9cbfde4782d3227a4916eb1c6e81080155d41ddc0262c` |     1,433 | 1,375 | 101,960,540 |
| [`rob9206/lawflo`](https://github.com/rob9206/lawflo/tree/6255518dc9118d960efa42d6d9dc975926bbd579)                                                               | `6255518dc9118d960efa42d6d9dc975926bbd579` | `hsm_4af7e59ebe43c85ce520d6a2e07de1798ff639095522eec1089fec632dde6301` | `517e605df3c156243051346d0131edb1c7eb3e917a2b28825e69c19a7df13e6d` |     1,964 | 1,695 |  51,045,204 |
| [`aaronlumen/Performance-Harley-Davidson-Tuning`](https://github.com/aaronlumen/Performance-Harley-Davidson-Tuning/tree/a3250e460e1781b8f594e1b400e5a05058d23534) | `a3250e460e1781b8f594e1b400e5a05058d23534` | `hsm_472513d866a9302dc2e733d2414e37608c4957aff2a2fddfd2820a53b55602ed` | `e0edb19fd653737a7ba71cb4bd33f47fef1ad7304f4b0d3b4b3795b93fbc1332` |       110 |    69 |   4,066,006 |
| [`zulea1/ESP32-HD`](https://github.com/zulea1/ESP32-HD/tree/fa38946d4cf7e4a6a2e471bdaf7b62848c9186ec)                                                             | `fa38946d4cf7e4a6a2e471bdaf7b62848c9186ec` | `hsm_6bd1496f19c7a52550ba39110c06c4c96b5d19640abfb32a196a8c201397db32` | `87c598bc726b9a74991f8a9d1a773adbaebf9c9d3c5d042fddeef8f03ef60215` |       111 |    93 |   6,705,947 |
| [`stsepelin/zeppl`](https://github.com/stsepelin/zeppl/tree/54b8957e29c4855d7e1e17ddc99d5424e65c60ee)                                                             | `54b8957e29c4855d7e1e17ddc99d5424e65c60ee` | `hsm_24e0bcc4f048753fa0ffeee627abffe1fc93dc2028f2344b3eb835937d8e6c79` | `a6615372fc88b4b543057d7239713b7e3800c7430a1bb8e05b3ba67c86e3bd00` |     6,609 | 5,849 | 287,844,749 |
| [`QuickosssLabs/HarleyDroidEVO`](https://github.com/QuickosssLabs/HarleyDroidEVO/tree/668b63efc05977eb65cb8e84e597ae2205355d4c)                                   | `668b63efc05977eb65cb8e84e597ae2205355d4c` | `hsm_80166e3f4587971eb8f200d490004dc542b475278ec0d8242b47f14bc1190643` | `c92cc274077ea3df71e4742b78acbceaab54f5e7aa49a9630dbe52f536b9d5f3` |       250 |   213 |   4,217,582 |
| [`jakka351/Harley-Davidson-TC265`](https://github.com/jakka351/Harley-Davidson-TC265/tree/f4aa1e3197da9d21e95b90cf7dc762c694410356)                               | `f4aa1e3197da9d21e95b90cf7dc762c694410356` | `hsm_f6b4d996c7a3119c00cf57803ea563c46486cefdb95958f1ef6c9b3edae34ac0` | `a9358a928d01e0c4e5dc394c05b7688d93b5c837c4b9e40258625cba8dcde3c8` |         6 |     4 |       3,332 |
| [`earnaz/Harley-Davidson-CAN-Bus`](https://github.com/earnaz/Harley-Davidson-CAN-Bus/tree/835a1bccb1cdee0369e120f4a134fbb0bde3564d)                               | `835a1bccb1cdee0369e120f4a134fbb0bde3564d` | `hsm_9706c62b29db942b9e558f6c72883a10109207304b3de4e7a8e7fd3cff299b1c` | `b287c7b190ae734e139d0576d1ad18faf8ae2c43119bd7f8b12e6405f1b9a43c` |        16 |    13 |      45,449 |
| [`stelian42/HarleyDroid`](https://github.com/stelian42/HarleyDroid/tree/0268f3cbfe4432b6f5b1e911181aea6c1181d5b9)                                                 | `0268f3cbfe4432b6f5b1e911181aea6c1181d5b9` | `hsm_fd9fd4253a18f836e4a35fa703256e17fb5587ecfd4595924300842d69f5b662` | `13d896114ffbb8f218676f0c046e01a9f81734b866421edbfe99acc1e925e2a5` |       143 |   121 |     992,413 |
| [`KilotonneEquivalent/TSM32`](https://github.com/KilotonneEquivalent/TSM32/tree/9b74a792d17b58d7cf981afbdf384155b6c1eea2)                                         | `9b74a792d17b58d7cf981afbdf384155b6c1eea2` | `hsm_d7c1d17c5181ae2d26bb78075db8e67c489c420411e6620fd058be5c4daed9ed` | `0e48071ae4649c29b9f2dde33a5ce9db627b21c41cb4e08479c8e70d6353d46d` |     1,196 | 1,032 |  74,893,807 |
| [`matsekberg/j1850decoder`](https://github.com/matsekberg/j1850decoder/tree/4108e2de727a8463fb3bced0efde663b5f76297d)                                             | `4108e2de727a8463fb3bced0efde663b5f76297d` | `hsm_755815f5ce149a6d95c86074900dca85f8bbcb26b7405d5c91372a4cdc213b79` | `3fd560218ef25ee9f0cda68e907ece0156333f8aeb6f5abf89510c66f15f695e` |         2 |     2 |       7,979 |

All eleven imports reported `inventory_state: partial`. Relevant exclusions
include GuzziOnBoard's `.bin` calibration examples, TSM32's `.log` captures,
Lawflo's virtual-environment and `node_modules` trees, Zeppl's 31 checked-in
`.log` capture files, and each checkout's `.git` directory. The TC265,
passive-CAN, and Performance-Harley trees had no additional source files
excluded beyond `.git`; the TSM32 and Zeppl log files were not treated as REA
source-inventory evidence in this report. The separate passive-log results in
the public-research audit remain bounded parser observations.

REA retained exact file identities for selected source members. Examples:

| Tree member                                                   | REA file SHA-256                                                   |    Size | What the member can establish                                            |
| ------------------------------------------------------------- | ------------------------------------------------------------------ | ------: | ------------------------------------------------------------------------ |
| GuzziOnBoard `docs/HARLEY_TUNING.md`                          | `9c241524f1eae29b80652e7df95eccb4c74c6040fb980da90181f201e679126f` |  28,231 | A source document's own fitment and safety boundaries                    |
| GuzziOnBoard `guzzionboard/protocol/harley_j1850.py`          | `39c47ca9f9f88618d193bd55b76de01ccea98b4fb757a9c754c52c4193b79503` |   5,747 | A source-level read-only J1850 adapter surface                           |
| Lawflo `ZOOSH_ECU-main/HarleyECUDump/README.md`               | `212a16d6ff884b51a8758d7728d352daddb742c3028a5e893b066d2578a71859` |   3,622 | A third-party tool's documented claims                                   |
| Lawflo `ZOOSH_ECU-main/HarleyECUDump/MEMORY_MAP.md`           | `b3ba8705caf7ebf0c7ea4b8a683fd8bf259cfba2017d9c14c060e7e56adbe972` |     638 | A claimed address relationship, not a validated family format            |
| Lawflo `.../calibration_7D8000.bin`                           | `d5145f410e59dcbee4ebad2201084daab81b140d4b0e9b31c378f2cae4a49089` | 163,840 | A public sample byte identity and size only                              |
| HarleyDroid `src/org/harleydroid/HarleyDroidDiagnostics.java` | `ca54a78662f4fa617edc4620f10ed76a27553885c3a17bd8c16ee615bf4bbdfd` |   7,647 | Source-level J1850 diagnostic schedules, including a mutating clear path |
| HarleyDroid EVO `app/src/main/java/org/harleydroid/J1850.kt`  | `75bd05881f0a1936afb176a969edb03aefc492744667ac3cb5c78650337ef48b` |   6,471 | Source-level parser/identity/DTC shapes                                  |
| TSM32 `Core/Inc/j1850.h`                                      | `85f8d8339e91945ab0ff04bd40be413f8b39f3828ecce448fe6d03e64f7afc59` |   5,679 | J1850/VPW interface declarations and CRC-related boundary                |
| TSM32 `docs/J1850_bus.md`                                     | `5faf66f78271fe37d0d7b7119f73dcf67b9454ece976175d083434a520512de6` |  12,984 | TSM replacement protocol/diagnostic documentation                        |
| j1850decoder `j1850decoder.ino`                               | `f65d1ccb51b1286c4cdd03c376f1f1d49f2b712dd6ada627771b879c927a0ff`  |   4,951 | An embedded receive/decoder implementation                               |
| TC265 `README.md`                                             | `4a18410dd1a67dcc930550fa299860d2ecde22b2030fee2716c5a44e3b3dfbdd` |     630 | A short, unverified TC265 transport/programming claim                    |
| TC265 `Secondary Bootloader/sbootloader.bin`                  | `2e553e83488cce25742b5535b50681c10a048ea07c434bee0eb9ddead3346dff` |   2,672 | An opaque public byte artifact; no CPU or load address inferred          |
| Harley CAN `README.md`                                        | `fe20f376ff5ce59ab3c64c7ff009664a4ca3b425074d74c516952099f1936485` |   2,630 | A model/year and passive CAN observation claim                           |
| LiveWire S2 `MODULES.md`                                      | `c6d74bc3185091716d4c1a62e8fa51f1fea0de196c4120991c7d18e542a9a7af` |   3,075 | Exact-model secondary-bus/UDS module boundary                            |
| LiveWire S2 `dbc/livewire_s2_delmar_secondary.dbc`            | `a69e39ae7b94c3f5b6c26a1a753ad6b840bcd33d66a9bd6c2eada44980e6664c` | 204,955 | Passive CAN signal/CRC observations and UDS cross-references             |
| LiveWire S2 `uds/uds_catalog.json`                            | `af461ed87e7b727aac20f631aee9bac7ce07fbd73ecf14b79492f7da1d6cddb6` |  44,830 | Read-oriented DID/service evidence and explicit limitations              |

## Source observations kept separate from support claims

### Modern CAN/UDS boundary: ESP32-HD and LiveWire S2

The modern combustion-Harley lead remains [`zulea1/ESP32-HD@fa38946`](https://github.com/zulea1/ESP32-HD/tree/fa38946d4cf7e4a6a2e471bdaf7b62848c9186ec): its M8-family telemetry and identity tables, configuration/actuator routines, and UDS security surface are useful diagnostic evidence, while its own README leaves ECM map read/write as future work. The static source review found no calibration image corpus, parameter-to-image map, checksum/signature handler, `0x34`–`0x37` transfer path, post-write readback, or ECU recovery. Its ESP32 safe-boot/OTA paths recover the tester application, not a Harley ECU.

The adjacent exact-model EV source [`inklit/livewire-s2-can-db@b2245fe`](https://github.com/inklit/livewire-s2-can-db/tree/b2245fe956b79fa9fbf558c03962d2b67bd4c4b7) documents a 2024 LiveWire S2 Del Mar secondary CAN bus and a nine-module UDS DID catalog. It separates secondary-bus broadcast members from primary-bus systems reached through the BCM gateway. The source reports 60 messages/111 signals, 500 kbit/s/11-bit CAN, observed alive-counter and CRC-8/SAE-J1850 E2E behavior, and read-oriented `0x22` DID coverage. Those are passive decoding and diagnostic categories, not calibration support.

The S2 catalog contains 60 DID entries (39 confirmed, 14 candidate, and 7 refuted) and records non-actuating bare-SID/NRC probes for services including `0x27`, `0x2E`, `0x2F`, and `0x31`. A 128-bit seed observation, a format/NRC response, a service stub, or a mode-specific “calibration” data record does not establish authorization, parameter-to-image offsets, calibration integrity, or safe actuation. The catalog contains no `0x34`–`0x37` transfer sequence, image, map definition, target checksum/signature specification, verified readback, or power-loss recovery procedure. Its EV platform and gateway topology must not be generalized to combustion M8/Delphi targets.

The S2 checkout was imported only as a historical reference. The native receipt is `/tmp/rea-livewire-s2-can-reference-full.json`; its root SHA-256 is `3b266605b1ae1ef85f89ee2ecc343fca21fcde9944352fe70321870069c00470` and its pinned Git head is `b2245fe956b79fa9fbf558c03962d2b67bd4c4b7`. The repository was not imported into REA application code and no vehicle-facing operation was performed.

### GuzziOnBoard: candidate CAN memory geometry and separate read-only J1850

The pinned `docs/HARLEY_TUNING.md` describes a source-reported 160 KiB read at
`0x7D8000`, a 16 KiB slice at file offset `0x1C000`/read address `0x7F4000`,
and a source-reported write address `0x4000` (lines 7–18). The same document
calls the CAN path experimental and synthetic-tested, says no checksum or
signature is repaired, and says it has no physical-hardware validation (lines
38–50 and 88–91). Those statements are claims and limitations of that source;
they do not select an older J1850/MT05 target.

The companion `harley_j1850.py` begins with an explicit read-only, synthetic-
fixture boundary (lines 1–7). Its static source contains CRC validation,
identity assembly, and DTC parsing, but no memory, security, actuator, write,
or fault-clear operation. This is useful diagnostic-shape evidence only.

### Lawflo: public CAN/UDS claims and a public sample artifact

The pinned Lawflo source documents a Delphi CAN arrangement for approximately
2014–2020: CAN/ISO-TP/UDS, physical IDs, security/authentication steps, a
160 KiB calibration region, and a 16 KiB write claim. The relevant source
members are the README (lines 3–14, 48–72, 97–125), `harley_ecu_dump.py`,
and `ecu_flash.py`. Static reading of `ecu_flash.py` shows that the repository
contains a write implementation and an explicit overwrite warning; no function
was called.

The public sample `calibration_7D8000.bin` is exactly 163,840 bytes in the REA
inventory. `inspect-artifact` was deliberately run against it and returned
`target_unavailable / unsupported_target` with `constraint: file_format_rejected`:
REA did not infer a CPU, load address, or binary format. The source graph hash
and file hash therefore establish only provenance, bytes, and size. They do not
establish calibration semantics, a target tuple, checksum behavior, or safe
write/recovery behavior.

### Lawflo candidate dumps and CAN captures: protocol evidence without target provenance

The Lawflo checkout contains three dated `ecu_dump_*` directories. REA's full
source-import receipt classified and hashed their contents, but did not assign
a CPU, load address, or calibration format. All three 163,840-byte
`calibration_7D8000.bin` files are byte-identical with SHA-256
`d5145f410e59dcbee4ebad2201084daab81b140d4b0e9b31c378f2cae4a49089`. This is
an observation about the checked-out files, not proof that they are one valid
ECU read or a synthetic fixture. The accompanying `config_low_000800.bin`
files differ between dumps while the `config_mid_740000.bin` files share
SHA-256 `46870904f3bc715aaf079745561bf03a6d979f27de7b6235632794aa43b09ac4`.

More importantly, each dated `dump_info.txt` explicitly leaves `Part Number`,
`Serial Number`, `Calibration ID`, and `Checksum` blank or zero. Their distinct
REA file hashes are:

| Dump directory             | `dump_info.txt` SHA-256                                            | Metadata result                                                   |
| -------------------------- | ------------------------------------------------------------------ | ----------------------------------------------------------------- |
| `ecu_dump_20251226_205857` | `4894a5122a1a384cb2359e8b51af6547b99c52888b9d2bf605df84b862016b1e` | part/serial blank; calibration ID `0x0000`; checksum `0x00000000` |
| `ecu_dump_20251226_214616` | `12731a8b5697ed308f688f6491a7ee99cf02e1a541788fe6673a02f81067ba17` | part/serial blank; calibration ID `0x0000`; checksum `0x00000000` |
| `ecu_dump_20251226_215835` | `27cba67ae8eaea0dda6e6237e3729a1494f0cb2a617b9436b250cdc1f7b4da83` | part/serial blank; calibration ID `0x0000`; checksum `0x00000000` |

REA `inspect-artifact` rejected all three calibration files and all three
`dump_info.txt` files with `target_unavailable`, reason `unsupported binary
format`, and constraint `file_format_rejected`. That rejection is an analysis
boundary, not evidence that the bytes or text are empty or invalid.

The three imported capture files provide a separate, bounded protocol
observation. `capture_20251226_210415.txt` is 2,161,394 bytes with SHA-256
`3e33fc95bc3b6c7e8210b9ee33c61a904236a1ff883c203d22ad6d1d51a759f1` and
52,719 lines; `capture_20251226_220402.txt` is 1,829,805 bytes with SHA-256
`85d244349a2591819e861b08e6470178dbf1cb369d1d08cba80053169ca35130` and
57,358 lines. A bounded text scan found 24 CAN IDs in each and no `0x7E0` or
`0x7E8` rows. They are therefore not treated as UDS identity/programming
captures here.

`capture_example.txt` is 7,719,368 bytes with SHA-256
`69603b45041a8874453cd7801717f0fb8bc77d408f51a40a304841f6915a5dcf` and
143,930 data rows across 33 CAN IDs. It contains direct `0x7E0`/`0x7E8`
traffic and source-provided labels for `TesterPresent`, diagnostic-session
changes, `ReadDID`, `SecAccess`, `ReqDownload`, `ReqUpload`, `Transfer`, ECU
reset, communication control, and `ClearDTC`. The bounded byte scan observed
89 tester-to-ECU `0x22` DID requests, 7 `0x27` security-access requests with
7 positive `0x67` responses, 3 `0x34` request-download records with 3 positive
`0x74` responses, 634 positive `0x76` transfer responses, and a later
`0x11` reset plus `0x14` clear-DTC sequence with both positive and negative
responses. The capture queries F1xx DID ranges and includes multi-frame
identity-like replies, but the repository supplies no independent association
between those replies, the blank `dump_info.txt` records, and a specific ECU
part/software tuple. Raw identity payloads are intentionally not reproduced.

This capture is direct evidence that the checked-in sample contains a
CAN/ISO-TP/UDS-like transaction sequence, including security and mutating
services. It is not evidence of authorization, safe replay, checksum/signature
behavior, recovery, or Harley fitment for an unrepresented target. No capture
or flash script was executed, and no frame was transmitted.

A further bounded ISO-TP reassembly tested the internal provenance relation
rather than treating the image and capture as unrelated files. The parser paired
all 652 `0x35` tester requests in `capture_example.txt` with 652 echoed `0x75`
ECU responses. It found 640 requests for addresses `0x7D8000` through
`0x7FFF00`, in `0x100` increments. For every pair, the response echoed the
request address/format; the first 256 data bytes matched the corresponding
256-byte window in `calibration_7D8000.bin`. Concatenating those 640 windows
reconstructed 163,840 bytes with SHA-256
`d5145f410e59dcbee4ebad2201084daab81b140d4b0e9b31c378f2cae4a49089`, exactly
matching the candidate file. Each response also carried two additional bytes
outside the compared 256-byte window; those bytes remain unclassified and no
checksum meaning is inferred.

This is the strongest provenance relationship found in the public checkout: the
candidate image is internally consistent with a capture's address-indexed read
responses. It still does not independently identify the vehicle or ECU that
produced the capture. The blank/zero `dump_info.txt` metadata, absent external
capture provenance, and missing integrity/recovery definition keep the target
support gate closed.

The repository analyzer was also run in an explicit diagnostic-ID scope
(`0x7DF`, `0x7E0`, and `0x7E8`) over `capture_example.txt`. It parsed all
143,930 data rows but limited ISO-TP assertions to 53,020 diagnostic frames,
leaving 90,910 heterogeneous-bus frames outside that assertion. The selected
scope reassembled 4,084 complete messages with zero parse or ISO-TP structural
errors. It independently reports the three `0x34` requests: two
address-`0x00000000`/length-`0x07D6` transfers and a third
address-`0x00004000`/length-`0x027800` transfer. The latter's 632 `0x36`
messages contain 161,792 data bytes and hash to
`6e04aa7713275ae782d928b6a276450a301848f644fc615c3b14ea75f3355257`, matching
the bounded comparison above. This is a structural/log consistency result; it
does not identify the purpose of the third transfer or prove an ECU state
change.

### Candidate identity fields and recorded write sequence

The pinned Lawflo source file
`ZOOSH_ECU-main/HarleyECUDump/harley_ecu_dump.py` has SHA-256
`2263ebf2ddc1d1d21520c491b977897c756777ce21e986564db344f4a933bec9` and maps
DIDs `F1EA`, `F1ED`, `F1F5`, `F1F2`, and `F1EF` to source labels Part Number,
Serial Number, Calibration ID, Checksum, and ECU Info. The capture repeats the
following values four times within its identity sequences:

| DID    | Source label   | Capture observation                                                               | Retained identity evidence                                                                            |
| ------ | -------------- | --------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------- |
| `F1EA` | Part Number    | 8 printable ASCII bytes followed by four zero bytes; printable value `41000057`   | full 12-byte payload SHA-256 `2f30e7afdf73b66e2dd7b383f8cab3dca9022eaab6444ec7c439c11bf82cc270`       |
| `F1ED` | Serial Number  | 12-byte printable field                                                           | raw field omitted; payload SHA-256 `516e5a0c90f0bf13586113be6c45f8ddf31ca823827358f8e6981f664ee66eef` |
| `F1F5` | Calibration ID | `0x026D`                                                                          | two-byte payload SHA-256 `4c772fe4f5be8aab7ab3b025320fbcca99eba89164bfc438c419f0c3bb3c827f`           |
| `F1F2` | Checksum field | `0x23E1FABC`                                                                      | four-byte payload SHA-256 `68cb238179ad10608419cd19ac7287b8ae5836e75549e1f3ea9601517465aa33`          |
| `F1EF` | ECU Info       | 17 printable bytes; not assumed to be a VIN without an independent DID definition | raw field omitted; payload SHA-256 `25cde93774faa1d5eacec98f8de9666ada7238a03b7fed1b01cc858977cbbe49` |

This is a source-capture candidate tuple, not an independently attributable
vehicle record. In particular, the three checked-in `dump_info.txt` files do
not contain these values: they retain blank/zero part, serial, calibration-ID,
and checksum fields. The capture therefore improves the candidate identity
record while leaving the external provenance conflict unresolved.

The two checked-in write captures add direct, static write-sequence evidence:

| Capture                             | SHA-256                                                            |    Size | Static sequence result                                    |
| ----------------------------------- | ------------------------------------------------------------------ | ------: | --------------------------------------------------------- |
| `write_capture_20251226_210601.txt` | `82099528a27f0d30c6a0f2d13b8105a5b79e99d0247c85bdb6c8751c311288f9` | 201,359 | two authentication transfers plus a 16 KiB write sequence |
| `write_capture_20251226_211627.txt` | `ef5f8419943556b167978c011f0a6c4b15d1b2de7437f85ed8b1bdeb27a24031` | 199,730 | same transfer-data hash and sequence shape                |

Each capture contains two 2,006-byte authentication-transfer payloads and a
third `RequestDownload` whose reassembled request is address `0x4000`, length
`0x4000`, followed by 64 `TransferData` blocks of 256 bytes. The 16 KiB
transfer payload hashes to
`5bb28718e0d917e3a6f6021cf6dd57369ce0a704e11c22d886db1947d83a4d1e`, exactly
matching the imported `extracted_write_20251226_213539.bin` artifact
(SHA-256 `5bb28718e0d917e3a6f6021cf6dd57369ce0a704e11c22d886db1947d83a4d1e`).
It is not the checked-in `current_tune.bin`/calibration slice, whose shared
SHA-256 is `71cbc80e44629857c345cc488af3d6661641742e77bdaae3b147af334bb64388`;
the two 16 KiB files differ in 747 byte positions. Positive `0x74`/`0x76`
responses and an ECU-reset record are present, while no `0x37` transfer-exit
record appears in either capture. These are observations about two repository
logs, not a universal write recipe or proof that a physical write completed.
No write or capture script was executed.

### Lawflo write implementations: mutually inconsistent and not safety evidence

A static inventory of the pinned Lawflo checkout finds several write-oriented
Python variants. Their names, warnings, and local hashes are recorded here so
that a source implementation is not mistaken for a validated programming
specification:

| Source member                         | SHA-256                                                            | Static observation                                                                                                                                                                                                                                              |
| ------------------------------------- | ------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `HarleyECUDump/ecu_write.py`          | `083914b306a0ac1cd866497190be66e668dedc8429cacd539a769a7b16c24de2` | Module header says `INCOMPLETE`; it explicitly leaves exact write address format, checksum calculation, and commit/finalize sequence unresolved. It defines `0x37`/`0x77` transfer-exit handling and contains `TODO: Verify checksum before writing`.           |
| `HarleyECUDump/ecu_flash.py`          | `179bf4e6d39d010df1345d7dd3325da802b354b49b8ef051833211c90970abad` | Uses the capture-derived `0x4000`/16 KiB/256-byte assumptions, then comments that PowerVision goes directly from the final `0x36` to ECU reset; its high-level `flash_data` path does not call the defined transfer-exit method and then clears DTCs.           |
| `HarleyECUDump/ecu_flash_safe.py`     | `2c8f31a30164bf9f525f08a934ea60f2ea4e33dc438f550a9ef86d1d7b314c0c` | Calls a local SHA-256 digest a “checksum,” performs a source-level readback comparison, and exposes `restore_backup` by calling the same write flow. It does not define a Harley ECU integrity algorithm or a power-loss recovery procedure.                    |
| `HarleyECUDump/ecu_flash_ultimate.py` | `7afbebf9b9dfb86710bd8685c2b1fb8575a3d9a800e6773418a62c59686b60d0` | Advertises “full checksum validation” and “auto-recovery,” but its `calculate_checksum` is SHA-256 for local files; its failure path logs where to restore a backup rather than performing a recovery operation. Its write path also has no transfer-exit call. |
| `HarleyECUDump/safe_write_test.py`    | `e1b94d8a40e3a5d8735c8eb708df6e09d381456a633231195356e5f699fd7302` | Describes a same-data read/write/read test as “safe,” but contains live PCAN send/write logic. It was not run.                                                                                                                                                  |
| `HarleyECUDump/test_write_verify.py`  | `adc0dae2999dd3d010923faa73359e057bee4ecfcbdf3c75665f26bf04a5651b` | A read-only analysis helper whose printed options include a live same-data write/readback experiment; it was not run.                                                                                                                                           |

These source variants disagree about whether `0x37` is required, use local file
hashes rather than a target checksum/signature specification, and offer no
independent positive/negative integrity fixtures. The repository's own status
markers and TODOs are contrary evidence to a completed, safe flasher. Static
source inspection cannot establish that any of these modules was used to
produce the checked-in captures, and no module was imported or executed.

The new bounded analyzer
[`scripts/analyze_harley_uds_capture.py`](../../scripts/analyze_harley_uds_capture.py)
was run only against the two saved write logs. It validates captured PCI
lengths, consecutive-frame sequences, and complete message reassembly without
emitting transfer bytes. Both logs had zero parse errors and zero ISO-TP
structural errors for all logged CAN IDs. Each had three valid `0x34` requests
(two address `0x00000000`, length `0x07D6` authentication transfers, then
address `0x00004000`, length `0x4000`), two 2,006-byte `0x36` authentication
messages, and 64 contiguous 256-byte `0x36` messages with sequence numbers 1
through 64. The logs contain 66 positive `0x76` responses and three positive
`0x74` responses. Neither log contains a tester `0x37` or
ECU `0x77` service. The two 16 KiB transfer streams are byte-identical and
retain the previously recorded SHA-256
`5bb28718e0d917e3a6f6021cf6dd57369ce0a704e11c22d886db1947d83a4d1e`.

This is stronger structural evidence about the repository logs, but still not
proof of physical write completion, post-reset ECU state, readback, or recovery.
The logs contain mutating services (`0x34`, `0x36`, `0x11`, and `0x14`), and
positive UDS responses only show what was recorded. Their external provenance,
vehicle/ECU fitment, integrity semantics, authorization, stable-power
requirements, and recovery behavior remain unverified.

### Current Lawflo read-only receipt continuation

The pinned Lawflo checkout was re-imported with the native REA reference-source
importer at HEAD `6255518dc9118d960efa42d6d9dc975926bbd579`. The summary retained
manifest `hsm_4af7e59ebe43c85ce520d6a2e07de1798ff639095522eec1089fec632dde6301`,
root SHA-256 `517e605df3c156243051346d0131edb1c7eb3e917a2b28825e69c19a7df13e6d`,
1,964 entries, 1,695 files, 51,045,204 known bytes, 513 source relationships,
and `inventory_state: partial`. Its current summary graph digest was
`567ebe4e12e44173b1155945593b7f992291b8929a25d70f94a49e8b051d4591`; the
summary receipt was `/tmp/rea-lawflo-reference-summary-current.json` (SHA-256
`0e26ae6bbc0f3c275eb96d99ac6bb0bbec5afcb7ed3823098a52f7b88e54187c`).

The bounded Delphi image inspector was rerun over all three dated
`calibration_7D8000.bin` files. It observed one shared whole-image digest
`d5145f410e59dcbee4ebad2201084daab81b140d4b0e9b31c378f2cae4a49089` and one
shared 16 KiB candidate-slice digest
`71cbc80e44629857c345cc488af3d6661641742e77bdaae3b147af334bb64388`;
repeated files are therefore byte-identical, not independent target reads. The
current inspector JSON receipt was `/tmp/rea-lawflo-rea-all-images.json` (SHA-256
`c2df25b8c4643ae1900f12c168dd8b29c13f4946ae624200e30572b2554114cb`). The
separate `extracted_write_20251226_213539.bin` remains a 16,384-byte truncated
candidate with SHA-256
`5bb28718e0d917e3a6f6021cf6dd57369ce0a704e11c22d886db1947d83a4d1e`.

The current UDS analyzer receipt was `/tmp/rea-lawflo-rea-write-analysis.json`
(SHA-256 `3cfa93e0ad2f67f9b93cb74f0cd354489a0987bb3116067c2fbe26ce4650f02e`)
for the two write logs. It observed, without replaying or emitting frames, three
structurally valid `0x34` requests per log, two 2,006-byte transfers at address
zero and one 16,384-byte transfer at address `0x4000`; the latter was 64
contiguous 256-byte blocks and had the shared 16 KiB digest above. The analyzer
reported zero parse errors and zero ISO-TP structural errors for each complete
write log. A diagnostic-ID-scoped rerun over `capture_example.txt` retained
53,020 of 143,930 frames, reported 4,084 complete messages with zero structural
errors in that scope, and preserved the three download records; its receipt was
`/tmp/rea-lawflo-rea-capture-ecm-scope.json` (SHA-256
`294f5452a0bf26d90749a30232f36d6c5dd8819ac3f063dd04559ab6edd955a5`).

The evidence-manifest builder was also run over the two candidate images and
three CAN/UDS text captures. It retained five artifact records but left the
exact-target, image independence, map, checksum/signature, authorization,
backup, readback, stable-power, cancellation, and recovery gates `unknown`.
Its J1850-oriented capture subrecords are not substituted for the CAN/UDS
result above; the manifest receipt was `/tmp/rea-lawflo-rea-evidence-manifest.json`
(SHA-256 `20c6c1c855b7dc54f43d902d093f8fbbb9c093c8b5a49e8b37ad4af5fec96738`).

### HarleyDroid and HarleyDroid EVO: older diagnostic shapes, not tuning

The original HarleyDroid README says its J1850 commands were found by trial and
error without official Harley documentation (lines 30–34). Its diagnostics
class statically schedules ECM information requests `3C01`–`3C11`, DTC queries
`1952FF00`, and expected identity/DTC response prefixes (lines 194–288). It
also contains a user-triggered DTC-clear sequence using service `14` and
responses `54` (lines 170–183). That clear sequence is a mutation boundary and
was not run or reimplemented.

HarleyDroid EVO's README separately describes J1850 as the active diagnostic
path and CAN/HDLAN as passive telemetry only (lines 131–138 and 306–323).
Its Kotlin parser assembles ECM part-number, calibration-ID, software-level,
and VIN fragments and parses DTC replies (the REA-identified file lines
160–227). No calibration image, map definition, checksum provider, or flashing
workflow follows from these diagnostic observations.

### TSM32 and j1850decoder: physical-layer and telemetry context

TSM32's pinned source documents 3-byte-header J1850/VPW framing, CRC checking,
telemetry destinations, and a read-only DTC monitor. Its application is a
TSM/TSSM replacement and includes no ECM calibration image, map, checksum, or
flash-recovery workflow. REA excluded the repository's `.log` files under the
normal ignore policy, so those logs are not used as source-inventory proof here.

`j1850decoder` contains an Arduino pulse decoder and an interpreted Harley
Sportster sample in its README. That is a receive/decoder and telemetry lead,
not target-specific calibration evidence. The separate issue-reported 2006
FatBoy lead remains the incomplete source-reported tuple recorded in the public
research audit; it supplies no ECU part number, software/calibration ID, image,
or matching definition.

## Static PE/CLI inspection receipts

### Rexxer payloads

The legacy Inno Setup extraction was performed by the repository's parser into
scratch space; the extractor reported 28/28 stored chunks SHA-1 verified. REA
then imported that scratch tree as historical reference:

- manifest ID `hsm_45f90c1de36c37b030864783d52fab4ea83bc0b126c01bbeed12bd28e1c3ef91`;
- root SHA-256 `a87b598145ab2a839e935ad5ed02e9489464994f6e98587fd778a8df2153d057`;
- 29 files, 3,515,092 known bytes.

`inspect-managed-artifact` on `011-PWGService.dll` returned evidence
`ev_d3eb68987e67c5f4f6e3911e9280c61880fbf90462ccd1c7386db089abd4cc85`:
managed x86 CIL, .NET Framework 4.0, complete metadata, 79 type definitions
and 525 method definitions. Focused member inspection of
`PWGSERVICE.CPWGService` returned evidence
`ev_04888e6c201b75c828cdc45c9a81e53813b70eb37b16043f0a0d52313f933415` and a
complete selected scope. Its observed member names include
`GetSignatureSeed`, `GetUnlockKey`, `GetEraseKey`, `DownloadFile`,
`DownloadOriFile`, `GetFileSegment`, `GetOriFileSegment`, `DownloadCFG`,
`GenerateCFG`, `UploadTemplateName`, and upload/statistics methods. The
service-reference type also contains names for `getseed`, `auth`, `unlock`,
`erase_pwg`, `getcfg`, and `getorifile` operations.

These names are capability/architecture observations for a proprietary PWG
service layer. They do not establish an ECU protocol, Harley fitment, an
authorization right, or a safe recovery process. No member was invoked.

`inspect-managed-artifact` on `009-PWGChecksum.dll` returned evidence
`ev_3c103f45f9f07a14f0940b7c5abde38f33b90cca4c88897c643813614fe4cb7`:
managed x86 CIL, .NET Framework 4.0, complete metadata, two type definitions,
and 88 method definitions. Focused inspection of `PWGCHECKSUM.CKS` returned
evidence `ev_1ce0533cca6f6425b3abde8b1176b3aa933678cdcb3942360bfa4e25c2951420`
with all 88 methods in the selected type. The method-name inventory includes
Marelli, Ducati, KTM, Triumph, automotive Delphi DCM Ford/VAG, Bosch, Denso,
Continental, and other families; it contains no Harley, Buell, or Moto Guzzi
method name. The assembly has 84 `ImplMap` rows, so the observed managed
methods also expose native checksum-library boundaries. REA did not load the
native provider, test an image, or infer an algorithm from a method name.

### EcmSpy payloads

The EcmSpy extraction reported 79/79 stored chunks SHA-1 verified. REA imported
the scratch payload tree as historical reference:

- manifest ID `hsm_02003638dd9c14bfc611b320296f43d671d1b4732478a297aa2be7ec667dfef6`;
- root SHA-256 `ac841ad97392928c139ee697ea38bd9c0b59ba586124cc093b2ceb99f0e210d6`;
- 80 files, 6,116,501 known bytes.

REA hashed `064-files.xml` as
`d54fe882ce3d1dcd81f06ed4b100f5ea615b7aad184dc2b633951c091856097a` (7,351
bytes). Its explicit `ddfi` and `remark` rows identify Buell Street/ProSeries,
Buell Factory Race, EBR Race, and DDFI/DDFI-2/DDFI-3 families. REA also hashed
selected XML datasets, including `066-B2RIB.xml`
(`682ccd3a3de45ebe63e0be8fbfd1544ce638ff176a55a1a5fdeff107a3cd5903`) and
`079-BUEZD.xml`
(`37debf133bcf4520b737569cd7846725f4167aba6ec3be0256c4f1c3fd7e6549`). The
XML structures include EEPROM pages, bit definitions, offsets, scaling, units,
axes, and map fields, but their labels are Buell/EBR, not Harley Delphi.

`inspect-managed-artifact` on `005-Eeprom.dll` returned evidence
`ev_4879842f39556ab07f919fdde2a5c0443bdf14ca66f9dbd632decb7c21414419`:
managed AnyCPU CIL, complete metadata, eight type definitions and 340 method
definitions. Focused inspection of `EepromLibrary.Ecm` returned evidence
`ev_721e9d2404dd38d435a995c37bf75213d5efff61c75d21c7a3c4b19a12402536` with
complete selected member coverage. Observed methods include
`ReadFile`, `WriteFile`, `BackupFetchedEeprom`, `BurnByte`, `BurnDiffs`,
`BurnEeprom`, `BurnUnsupportedEeprom`, `FetchEeprom`, `FetchRuntimeData`,
`GetMapTable`, `SetTableValue`, and serial-link properties. REA reports the
selected user-string coverage as partial and includes strings such as
`Checksum error`, `BurnEeprom`, `FetchEeprom`, and database-version errors.
This is a real static EEPROM/map workflow boundary for the bundled EcmSpy
library, but the exact XML datasets and the source's own names keep it in the
Buell/EBR family. It is not a Harley target definition or a portable Harley
write protocol.

A follow-up focused inspection of EcmSpy's `011-SerialLibrary.dll` adds a
separate transport boundary without changing that disposition. REA identified
SHA-256 `0423dc24ee42dd6c23df4d88c8eb1e3b9c81d4e1975737b6e847f3664dc9ae5a`
and returned managed evidence `ev_9336ee609520a58f6de7ad0a102b14452c1765090fd1a33d73014dbe2fe15f21`
for a complete AnyCPU CIL assembly. Focused inspection of
`SerialLibrary.SerialLink` returned evidence
`ev_f2c775196261070083e6ccaee9e33bc1e3e8aa97d5b678b6f00cf803ead17b2e` with
complete coverage. Static member names include `Open`, `Close`,
`FetchEcmType`, `FetchRuntimeData`, `FetchOperationalStatus`, `FetchBytes`,
`SendBytes`, `SendRequest`, `ClearDtc`, `RunActiveTest`, `set_DdfiType`, and
ECM/device/protocol properties. Its static strings include FTDI/serial-port,
checksum-error, request/response, and EEPROM transfer diagnostics. This
establishes an active serial/EEPROM diagnostic surface for the EcmSpy product;
the bundled `DDFI`/Buell/EBR dataset provenance still prevents transfer to a
Harley Delphi target, and no method was invoked.

### Additional Rexxer command/database metadata

The focused Rexxer inspection was extended to the command and resource
assemblies. `008-PWGCommand.dll` has SHA-256
`5daac867e02bf233a7b1b89bf945edbb30a151c033b4ac154414be90117a74b0` and
managed evidence `ev_a26835be23c08907e7622f552d4b1f3e155dc90bfe58fbd6732edeaf49e00bb6`.
Focused `PWGCOMMAND.PWGCommand` evidence
`ev_b361b2c2aaf3ddfef6dc8eda52258465fbbc62bfc097a4e89502ca82e8a3dc55`
contains complete metadata for 113 methods, including `Connect`,
`IdentifyDevice`, `Change_Session`, `DownloadFile`, `UploadFile`,
`DownloadSection`, `UploadSection`, `Get_Unlock_Seed`, `Unlock_Device`,
`Erase_PWG_GetSeed`, `Erase_PWG_SendKey`, `File_CRC32`,
`Generate_Signature`, and low-level USB command/file operations. The names
confirm a proprietary device-command and authorization boundary; they do not
identify a Harley ECU, a Harley transport, or a safe recovery sequence.

`010-PWGResources.dll` has SHA-256
`d52b8debda38edf7d168522192b14d2e8104accf91499da0a21ffdbcded6c536` and
managed evidence `ev_c86c4ec563a6fe688bc7f68edb8d55a9ea84276063ecc2e01053ba38aa818e49`.
Its complete metadata includes generic vehicle-list structures and load/save
methods. Focused `PWGDBDEFS.PWGDBDiff` evidence
`ev_4d9f10a9edb037dc4f191bbcee4213cc632386fdf31f843a093449c6934d7e7c`
shows `OriToBuffer`, `BufferToOri`, `OriginalMD5`, compression/decompression,
`ChecksumCorrection`, and `ChecksumFormula`; focused
`PWGVEHICLELIST.PWGVehicleList` evidence
`ev_854995cf407562d2f9cee185725f0fe8af011ca414ef7cb73803e0ca65269e8c`
shows generic vehicle-list load/save operations. These are product data-format
and integrity hooks, not a Harley checksum fixture or a target definition.

The main `003-Rexxer_EVO_User.exe` payload has SHA-256
`5513c50aaf33ab1197ef12db14c8ea3f867a89aabec7ae9b708466d35ab1851a` and
managed evidence `ev_b4bdf082dc1f6c8f612eb34807db5660f1d44e8c9c0004babc267af750372850`.
Its focused inventory evidence is
`ev_adb0c615af6eed7d946acba1c68d267c3c81b6038fdf8ee06c4386704582ad0c`.
The user-interface metadata contains generic vehicle categories and
`SupportedVehicles`/update/database-facing names but no Harley, Buell, Moto
Guzzi, Delphi, or J1850 user-string label. This is an absence-of-observation
within admitted managed strings only; it does not rule out external or
protected vehicle data.

### Neighboring PE artifacts from GuzziOnBoard

`inspect-artifact` on `vendor/ECUwb_webinstaller.exe` returned evidence
`ev_123ad19030d189d6b65cb3c27515251f0b1e5bec517ea3e79e449f19bdab510e`; REA
classified it as one PE root with no child container entries. Its SHA-256 is
`013aa57cd4f1ead95e5914c766d87ee0fc0ce8b3c69495e0cb90b13721eed1a6` and its
size is 8,094,056 bytes. `inspect-managed-artifact` returned
`ev_2e907ae79f328ec9a9cecdcbbc484a1125b037a014e64953931d3f019a12dc39`: PE32
x86 with six sections, no CLI data directory, and classification
`not-managed`. `inspect-managed-members` returned
`ev_0957a151992cabe172b9a8d869c4a80d5be222371570574bd80696e2dd8d90c6` with no
admitted managed metadata or members. No support claim is drawn from this
installer.

`vendor/guzzidiag/tools/ManaTCU_V1.03.exe` was inspected separately as a
neighboring Moto Guzzi artifact. REA recorded SHA-256
`4a6be01aab739bdbacde3dfa19b69f73a97f664ddbcd7d93e7f7af578b6ae245`, size
163,328 bytes, PE32 x86 with five sections, no CLI directory, and no managed
members. Its inspect-managed receipts are
`ev_edbf2eebb70b370ecde5dd591f74c39e345f8ad535e7f71c34bdcf883dae26a9` and
`ev_ea54f435c7a7ea027aa470ed06e54bfe8171b81080096482b7988b774a2cd562`.
This is explicitly kept separate from Harley target evidence.

## Continuation receipts: installer boundary and source provenance

### Root PE/overlay boundary

A follow-up gap pass used a standalone Python standard-library probe against the
four installer files already present in this checkout. The probe read DOS/PE
headers, section tables, data-directory flags, import names, bounded version
resource strings, Inno Setup markers, and overlay hashes. It did not load an
installer, invoke an extractor, run a child payload, or use a native analysis
provider. The complete JSON receipt was written to scratch as
`/tmp/rea-static-pe-inspection.json` by `/tmp/rea-static-pe-inspection.py`.

| Root file                        | SHA-256                                                            |       Size | Inno marker | CLR directory | Embedded certificate table | Overlay size | Overlay SHA-256                                                    |
| -------------------------------- | ------------------------------------------------------------------ | ---------: | ----------- | ------------- | -------------------------- | -----------: | ------------------------------------------------------------------ |
| `SetupRexxer-EVO-User.exe`       | `0b1b33d5d8c760a10e29d6d45a6bf93d17cef62915e179ca5c5feb178bdd9c0e` |  2,556,112 | `5.4.2`     | absent        | absent                     |    2,501,840 | `db6298071f2181949817cdef2b6b39606eb2c381092176d369a6b43d31682965` |
| `EcmSpy_Mono_2.0-Setup.exe`      | `3c44f9435bcdbf5e4e69326c0a063fb64328db09fc9a793858154b57769f66b7` |  1,035,933 | `5.5.6`     | absent        | absent                     |      979,101 | `a494730357b4905697f011eaf7581c796880f23ec420f1c783863c54ab1f89f0` |
| `SetupTunerProRT_v6_0_540.exe`   | `741b0a1c3a47e0417bfbb70f1e41c3b6daa47423767962c88a67d1a7e358fd62` | 21,681,380 | `7.0.0.3`   | absent        | absent                     |   20,839,140 | `377f8375e23676fa99cd074ed31f4b08c24909cffa20763d7a8e3c09b6ed16d7` |
| `SetupTunerProFree_v6_0_540.exe` | `de1d9a49873d25ec171092578bafc6d790e584c604afb132f786987b1b980fa5` | 20,168,831 | `7.0.0.3`   | absent        | absent                     |   19,326,591 | `dd2d5bda6238de7eb9a880b17729c35cb784db64c2b47a5e577a2515b04be295` |

All four roots are PE32 x86 (`Machine 0x014C`, optional-header magic
`0x010B`) with Inno Setup loader-style imports. The root version strings identify
Rexxer EVO User Setup, EcmSpy for Mono Setup 2.0.31, and TunerPro RT/Free v6;
they identify the shipped setup roots, not an ECU target. Raw `MZ`, compression,
and other signature-like bytes occur in the overlays at offsets that were not
accepted as child-file boundaries. They are therefore retained only as raw
observations. In particular, the root's absent CLR directory does not classify
an embedded child payload as native or managed, and the absent embedded
certificate table is not a claim about publisher identity or external signing.
The earlier scratch extraction and managed-payload receipts remain separate
historical-reference observations; this root probe does not silently promote
compressed overlay bytes into payload semantics.

### Lawflo Harley subtree history and missing acquisition provenance

A pinned-history review was performed without importing, calling, or executing
Lawflo source. At reviewed commit
`6255518dc9118d960efa42d6d9dc975926bbd579`,
`git log --all -- ZOOSH_ECU-main/HarleyECUDump` returns one entry. All 44 files
under that path were added in the single-parent commit
`72a3000d3a586dbe5c73c25e99ae4f7edb56a339`; its parent
`d1ba3709dc19edbd0c717e241a35faef80fa93fd` has no such path. The introducing
commit attributes both author and committer to
`doodle-rob <35181129+rob9206@users.noreply.github.com>` (author timestamp
`2026-02-22T21:37:56-05:00`, commit timestamp
`2026-02-22T21:39:34-05:00`) and contains the message
`Merge worktree changes: UI overhaul, new components, backend updates` with a
`Co-authored-by: Cursor <cursoragent@cursor.com>` trailer.

The same one-entry history holds for the selected `README.md`,
`MEMORY_MAP.md`, `harley_ecu_dump.py`, `ecu_write.py`, `ecu_flash.py`,
`ecu_flash_safe.py`, and `ecu_flash_ultimate.py` files. This is repository
attribution, not independent acquisition provenance. The README's own phrase
“Reverse-engineered from PowerVision CAN traffic analysis” has no linked
vehicle record, ECU label, raw-capture hash, or external validation in this
history. The memory-map document supplies the candidate addresses but no
vehicle/software tuple or acquisition record. Each of the three checked-in
`dump_info.txt` files reports blank Part Number and Serial Number, `Calibration
ID: 0x0000`, and `Checksum: 0x00000000`; the adjacent `.bin` files therefore
cannot be independently tied to a target tuple from the repository metadata.

The machine-readable history receipt is `/tmp/rea-lawflo-provenance-receipt.json`.
It retains the one-entry path histories, the 44/0 current/parent file counts,
and the limits above. A squashed, deleted, private, or externally retained
history may contain additional provenance; this result does not claim that it
does not. It does establish that the pinned public checkout itself supplies no
independent per-file or acquisition chain for the Harley subtree.

These receipts narrow rather than advance the support boundary: the Lawflo
capture/image relationship remains an internally consistent public claim, while
its exact ECU/software fitment, acquisition identity, authorization, integrity
behavior, and recovery implications remain unresolved.

### Performance-Harley-Davidson-Tuning artifact receipt

A separate pinned review of
[`aaronlumen/Performance-Harley-Davidson-Tuning`](https://github.com/aaronlumen/Performance-Harley-Davidson-Tuning/tree/a3250e460e1781b8f594e1b400e5a05058d23534)
was kept distinct from Lawflo and from the installer payloads. At commit
`a3250e460e1781b8f594e1b400e5a05058d23534` (tree
`8c68ee97c59bfe6d54d07c9817be7ee61372fb4b`), the tree has 69 files: 28 `.ori`,
12 `.cfg`, 21 text records, 5 `.bin`, one README, one license, and one
attributes file. The `.ori` files span eight sizes from 65,904 through 196,863
bytes and 14 unique SHA-256 values; each of those 14 hashes occurs in an exact
pair. The `.cfg` files are all 20,816 bytes with six unique SHA-256 values,
again one pair per hash. These byte counts and hashes identify repository
artifacts only; they do not make the files raw calibration images.

The native REA reference-source import independently records 110 graph entries
(69 files, 41 directories), 4,066,006 known bytes, root SHA-256
`e0edb19fd653737a7ba71cb4bd33f47fef1ad7304f4b0d3b4b3795b93fbc1332`, and
manifest `hsm_472513d866a9302dc2e733d2414e37608c4957aff2a2fddfd2820a53b55602ed`.
The full receipt is `/tmp/rea-harley-tuning-reference-full.json` (SHA-256
`51c9f6110e7fe0a61bc443d1d3b87e60f4cac09b71dbc6bbc77d7e8484d77007`); the
import is `partial` only because `.git` is excluded.

The artifact history is shallow and explicit: the initial commit
`96a87b5b7d760f3a0f3a27f503829c978775beaa` added the first 25 files, the
same-day commit `ff03441b7c17b17a12b7fb1eb67bdb4be59f9355` added or changed 44
customer-associated records, and the reviewed 2024 commit changed only the
README. The README describes a dyno-tune collection made with
TechnoResearch/American Speed & Machine. Two identical `CenturionInfo.txt`
records state the generic product claim
`Centurion--Super-Pro-U (Motorbike-1995-2019)`, not an exact ECU/software
identity, map definition, or acquisition record.

A bounded prefix scan found a cleartext `Delphi` marker at file start in 22 of
28 `.ori` containers, with date/time-like and identifier-shaped header metadata
in the same count; 16 also contain a hardware/assembly-shaped string. All 12
`.cfg` files contain the literal markers `TechnoResearch`, `Delphi`,
`Harley-Davidson`, and `Centurion`. These are format/container observations,
not a decoded field schema or fitment mapping. A representative `.ori` was
also rejected by REA's artifact provider as `target_unavailable` /
`unsupported_target` (`file_format_rejected`), so no CPU, load address, or
binary semantics were inferred.

Some public paths contain customer/VIN-like identifiers and BCM/radio records
with sensitive values. Those values, paths, and raw customer metadata were not
copied or reproduced. They were not used as ECU evidence. No XDF, map schema,
raw ECU capture, checksum specification, or recovery procedure was found in
the pinned tree. The `.ori`/`.cfg` extensions, filenames, customer records,
header markers, and proprietary-looking bytes remain separate from validated
Harley target support. The privacy-conscious aggregate receipt is
`/tmp/rea-harley-centurion-static-summary.json` (SHA-256
`49882974a59906907e91b9a19572ccea0baf01185522f6530ce41d9fbf8a43b9`); the
representative rejection receipt is
`/tmp/rea-harley-centurion-sample-inspect.json` (SHA-256
`02babc7fa06f7832684626cb7d13cf29a7982fb914216c9b3c93fef3c76f2a4a`).

This source is therefore a stronger artifact-provenance lead than a generic
filename search, but it still does not clear the target gate: repository
attribution does not prove that any container was read from the named
motorcycle, that the identifiers are correct, or that the bytes are compatible
with a map, checksum, authorization, or recovery workflow.

### ApexECUVault Harley/Delphi dossier review

A path-level GitHub search candidate was pinned at
[`kaivyy/ApexECUVault@9fb8f2f`](https://github.com/kaivyy/ApexECUVault/tree/9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b/01_MOTORCYCLES/HARLEY_DAVIDSON_INDIAN/DELPHI_DYNO_TUNES).
At reviewed tree `ac5384a1a46b28a5c1eb3bb0f9f55457aa64d0b4`, the target directory
contains 15 files: 14 `.ori` artifacts and one README. The `.ori` files total
1,887,919 bytes, span eight sizes from 65,904 through 196,863 bytes, and have
14 unique SHA-256 values. The README table lists 14 MD5 values; a static
recomputation matched the set exactly. This is a checkout-integrity observation
only, not acquisition, target-fitment, or flash-readiness evidence.

The initial target-path commit `fc10715ff343778d691cc357f687fc55ee473c1d`
added 33 records (28 `.ori` and 5 `.bin`) but only 17 unique Git blobs,
including 16 exact paired duplicate groups. The later target-path commit
`0258d02c7eb0fe3acee470bd2dbe3cbe5b807a1c` normalized names and removed prior
duplicates and non-ORI records. The README was added in a separate commit and
then revised four times. This history is repository history, not independent
ECU acquisition provenance; repeated copies are not independent samples.

The dossier asserts 2000–2024 coverage, ASAM/WinOLS/TunerPro/RomRaider
standards, and hardware CRC32/RSA 1024/2048-bit signature coverage. The pinned
target directory contains no XDF, A2L, DAMOS, KP, OLS, XML, capture, checksum
implementation, signature specification, or recovery procedure. Generic
motorcycle checksum code elsewhere in the repository names other ECU families
and was not treated as Harley evidence. Customer/VIN-like names and values were
not reproduced or used. The redacted machine-readable receipt is
`/tmp/rea-apexecuvault-harley-receipt.json`.

This candidate adds a second public Centurion/Delphi artifact lead but does not
advance exact older Harley J1850/MT05 support, offline editing, checksum repair,
ECU read/backup, write/flash, or recovery.

### ESP32-HD static source review

A pinned detached checkout of [`zulea1/ESP32-HD@fa38946`](https://github.com/zulea1/ESP32-HD/tree/fa38946d4cf7e4a6a2e471bdaf7b62848c9186ec) was reviewed at release `v12_build_13`. The checkout has 93 tracked files; a commit archive made for this review is 6,799,360 bytes with SHA-256 `75b0a55d90da315aba2e135de4a2cfc12769ffadf68ea6d2fbd1fa58d9771d45`. Selected source-file hashes and bounded observations are retained in `/tmp/rea-esp32-hd-harley-receipt.json` (receipt SHA-256 `7119f6e3f9ad2365d705e1316d82c56d408873db7dbfa942f3bc82571855772c`).

The native REA reference-source importer independently inventoried the pinned
checkout as `HistoricalSourceGraph` root SHA-256
`87c598bc726b9a74991f8a9d1a773adbaebf9c9d3c5d042fddeef8f03ef60215`, manifest
`hsm_6bd1496f19c7a52550ba39110c06c4c96b5d19640abfb32a196a8c201397db32`, 111
entries (93 files, 18 directories), and 6,705,947 known bytes. The VCS HEAD
was observed as `fa38946d4cf7e4a6a2e471bdaf7b62848c9186ec`; only `.git` was
excluded and the inventory remained `partial`. The full importer receipt was
`/tmp/rea-esp32-hd-reference-full.json` (SHA-256
`ca197fc1ee03dbe97f9cfc16e746457860e16010d60c313f1cbb54f3d2916d70`); it is
not copied into REA.

The README describes a 500-kbit/s HS-CAN/UDS Harley diagnostic tester and explicitly says J1850 VPW and ECM map read/write are future work. Issue #1 asks about calibration dump/backup/restore and map read/write for a 2017 Street Glide Special M8 107, but has no comments or maintainer confirmation. Repository history at the pinned commit consists of two commits, so there is no deeper public implementation history to promote.

Static source inspection found the following implemented surfaces:

- `src/core/config.h` defines M8-family DID `0x0200` live-input layouts, parameter offsets/scalings, and calibration-ID prefix rules. The comments describe this as a Milwaukee-Eight 2017+ telemetry table, with generic family selection rather than a verified Street Glide Special/M8 107 ECU tuple.
- `src/diagnostics/ecu_info_data.h` and `src/diagnostics/vin_data.h` define identity/DID and VIN-decode tables. A VIN row can report a Touring/Milwaukee-Eight 107 family, but a VIN decode or calibration ID is not a calibration-image identity, and no checked-in vehicle/ECM record ties the issue's motorcycle to the tool.
- `src/modules/ecm/ecm_special.cpp` reads DID `F1E8`, writes back a bounded block via `2E F1 E8`, and retains at most `ECMS_CFG_MAX = 56` bytes in session RAM before a special-function change. The code can restore that session-local configuration block and includes idle-speed, actuator, AFV, pairing, speedometer, VIN, and service routines. This is a narrow configuration/service path, not full calibration backup or map editing.
- The ECM security path sends `27 01`, reads `F1EA/F1F4/F1EC` identity values, selects one of two seed/key tables, and sends `27 02`. This demonstrates service security-access code, not calibration authorization or a checksum/signature scheme.
- A source-wide static search found no image corpus, XDF/A2L/other map definition, parameter-to-image relationship, checksum/signature implementation, or UDS `0x34` RequestDownload, `0x35` RequestUpload, `0x36` TransferData, or `0x37` RequestTransferExit calibration workflow. The generic `rawTransaction` supports bounded ISO-TP requests/replies and `/api/uds` allows custom service requests, but a generic diagnostic endpoint is not an implemented tuning path.
- `partitions_4mb.csv`, `src/core/ota_helper.h`, `src/core/safe_boot.cpp`, and `flash_full.py` implement or document recovery/update of the ESP32 application partition. They do not preserve or recover a Harley ECM calibration image.

The source therefore supplies modern diagnostic/service evidence only. It does not establish exact target fitment, calibration-image or definition provenance, checksum/signature behavior, an authorized ECM read/backup/write path, post-write verification, or ECU recovery. It cannot be used as evidence of older Harley J1850/MT05 support.

### Zeppl exact-model J1850 review

The adjacent [`stsepelin/zeppl@54b8957`](https://github.com/stsepelin/zeppl/tree/54b8957e29c4855d7e1e17ddc99d5424e65c60ee) source tree declares one exact target profile: `VRSCF_2009`, a 2009 Harley-Davidson VRSCF Muscle using J1850 VPW. Its source and documentation describe measured bus-signal decoding, instrument-module keep-alive replay, DTC read/clear routines, and stock-cluster-attached validation. The stage-4 bench log reports 312 clean keep-alive sends; the project still marks stock-cluster removal and TSSM/U1255 behavior as open checks.

The native REA reference-source importer inventoried the pinned checkout as
`HistoricalSourceGraph` root SHA-256
`a6615372fc88b4b543057d7239713b7e3800c7430a1bb8e05b3ba67c86e3bd00`, manifest
`hsm_24e0bcc4f048753fa0ffeee627abffe1fc93dc2028f2344b3eb835937d8e6c79`,
6,609 entries (5,849 files, 760 directories), and 287,844,749 known bytes. The
VCS HEAD was observed as `54b8957e29c4855d7e1e17ddc99d5424e65c60ee`; 31
checked-in `.log` captures plus `.git` were excluded by the importer and the
inventory remained `partial`. The full importer receipt was
`/tmp/rea-zeppl-reference-full.json` (SHA-256
`ca5ffe50304a6de48b32839e7d8c99de12cebc392ff897a06855e2f5fe35703d`); it is
not copied into REA.

The source-level profile registry contains only the exact `VRSCF_2009` profile,
and `profile_vrscf_2009.c` records provenance for the measured RPM, speed,
temperature, turn, check-engine, immobiliser, and IM keep-alive observations.
The DTC service sends read requests to ECM/TSM/other module IDs and has a
separate `0x14` clear routine; those are diagnostics and mutation boundaries,
not ECM calibration transfer. The companion `CALIBRATION.md` and
`SpeedCalibrator`/`FuelEconomy` code cover speed-divisor and fuel-economy
telemetry calibration persisted to cluster NVS, not an ECM image or map.
A source-wide bounded search found no ECM image corpus, map/definition,
parameter-to-image coordinates, checksum/signature implementation, or
calibration `0x34`/`0x35`/`0x36`/`0x37` workflow.

No ECM calibration image/dump, map/parameter definition, checksum/signature
behavior, calibration backup/restore, authorized transfer, or recovery path was
found. Zeppl is consequently an exact-model J1850 cluster/diagnostic lead, not
Harley ECM tuning support.

### kiviTuner adjacent-tooling review

A separate pinned review covered
[`kaivyy/kiviTuner@74c4f6a`](https://github.com/kaivyy/kiviTuner/tree/74c4f6a3f2b78d6239f09c81da10bbcf0bee45b5),
release `v0.1.13`, at tree
`5743cdcf748f05e45318a1521f15b3574848dbe8`. Three dedicated external-corpus
test files contain two Harley labels: `Harley_Delphi_164K.ori` and
`Harley_Centurion.ori`. The checksum registry has no Harley-specific algorithm,
J1850/VPW profile, MT05 profile, or Harley transport/recovery code. A generic
Harley make catalogue row and a V-twin physics comment are not ECU evidence.

The referenced corpus is not part of the kiviTuner tree. Its helper resolves
`ECU_MASTER_DB` strictly; absent that directory, the reviewed tests print
`NOT_RUN_EXTERNAL_CORPUS` and return without running a case. With a mounted
corpus, the 20-case checksum suite and 52-case cross-era suite apply generic
auto-detection and in-memory mutation/repair, but assert only aggregate
thresholds. They do not require either Harley case to be detected,
stock-verified, or repaired. The scanner test assigns no XDF definition to the
Harley case and only enforces mixed-suite case/XDF totals. No kiviTuner test
result for the Harley bytes was available or produced here.

The README and security audit state that all 12 Seed-Key engines remain
`verified_for_live_hardware: false` and live writes fail closed. This is a
relevant safety boundary, not Harley support evidence. The redacted
machine-readable receipt is `/tmp/rea-kivituner-harley-receipt.json`.

This source is therefore adjacent generic tooling and a corpus-reference lead
only. It does not advance exact older Harley J1850/MT05 support, offline
editing, checksum/signature semantics, ECU read/backup, write/flash, or recovery.

### TC265 note repository: transport/bootloader claims without a validated target gate

A newly pinned review covered [`jakka351/Harley-Davidson-TC265@f4aa1e3`](https://github.com/jakka351/Harley-Davidson-TC265/tree/f4aa1e3197da9d21e95b90cf7dc762c694410356), the repository's only published branch tip on 2024-12-18. It contains four tracked files: a 630-byte README, two empty README placeholders, and a 2,672-byte `Secondary Bootloader/sbootloader.bin` with SHA-256 `2e553e83488cce25742b5535b50681c10a048ea07c434bee0eb9ddead3346dff`. The README says seed/key appears static with one combination per ECU, describes `0x23` readMemoryByAddress after unlock plus secondary-bootloader upload/activation, and describes `0x34` RequestDownload plus `0x36` TransferData for writes.

The repository supplies no Harley model/year, ECU label, hardware/software part tuple, capture, request/response log, memory geometry, bootloader load address or format, image, map definition, checksum/signature, post-write readback, power-loss behavior, or recovery procedure. The binary was retained as an opaque byte artifact; no CPU, load address, or semantics were inferred, and it was not executed or uploaded. The eight-commit history consists of same-day note and binary additions; the README's wording changes from empty headings to unverified claims and the `Logs/README.md` remains empty. The project is therefore a useful lead that a Harley-labeled TC265 flash concept was publicly described, but it does not clear any exact-target calibration gate or support flashing.

### Harley-Davidson-CAN-Bus: passive 2017 Sportster CAN capture scaffold

A newly pinned review covered [`earnaz/Harley-Davidson-CAN-Bus@835a1bc`](https://github.com/earnaz/Harley-Davidson-CAN-Bus/tree/835a1bccb1cdee0369e120f4a134fbb0bde3564d). Its README names an XL1200X Sportster Forty Eight 2017 and reports observed CAN IDs, including `0x7E0`/`0x7E8` labeled ECU and `0x7E2`/`0x7EA` labeled BCM. The 13-file tree contains Arduino/MCP2515/SJA1000 CAN driver code, a sniffer sketch, and a RealDash placeholder; the decoded table describes dashboard/switch/status observations such as lights, throttle, jiffy stand, PIN code, battery, ABS, and BCM.

No diagnostic request/response implementation, UDS service sequence, calibration image, map definition, checksum/signature, security access, write/flash/recovery path, or validated request/response capture is present in the pinned tree. The repo is therefore a model/year plus passive CAN/ECU-ID lead, not calibration support. Its body declares MIT in the repository metadata, but licensing does not add technical evidence.

## Native search/trace boundary

The following current REA static probes were attempted without executing the PE
files or source trees:

```sh
node scripts/rea.mjs search SetupRexxer-EVO-User.exe \
  --pattern=Harley --format json
node scripts/rea.mjs trace SetupRexxer-EVO-User.exe \
  --query=Harley --format json
node scripts/rea.mjs search EcmSpy_Mono_2.0-Setup.exe \
  --pattern=EEPROM --format json
node scripts/rea.mjs trace EcmSpy_Mono_2.0-Setup.exe \
  --query=EEPROM --format json
```

All four returned `provider_unavailable` before analysis. REA reported Ghidra as
not configured and Java missing, Hopper as missing, IDA as not configured, and
Kuna as not configured and not yet admitting PE targets. Therefore this pass
does **not** claim that native strings or procedures are absent from those PEs.
The `rea doctor` result separately reported the runtime healthy but the
analysis environment unhealthy because no native engine was configured.

REA's artifact graph provider did inspect the repository-root setup files without
execution. `SetupRexxer-EVO-User.exe` is a verified 2,556,112-byte PE with
SHA-256 `0b1b33d5d8c760a10e29d6d45a6bf93d17cef62915e179ca5c5feb178bdd9c0e`
and no child container entries; `EcmSpy_Mono_2.0-Setup.exe` is a verified
1,035,933-byte PE with SHA-256
`3c44f9435bcdbf5e4e69326c0a063fb64328db09fc9a793858154b57769f66b7` and also
has no child entries. Managed inspection classified both setup wrappers as
native x86 PE with no CLI data directory, so managed metadata/member inspection
was unavailable for the wrapper itself. `extract-artifact` correctly rejected
both PE wrappers because no PE extraction reader is provided. These results are
not a substitute for the earlier historical receipts from separately extracted
payloads.

The Lawflo `calibration_7D8000.bin` was likewise intentionally not assigned a
CPU, entry point, or format by REA: `inspect-artifact` returned
`target_unavailable`, reason `unsupported binary format`, and constraint
`file_format_rejected`. The raw sample therefore stayed with the bounded
Delphi-image inspector rather than a guessed native analysis profile.

## Evidence classification and disposition

| Observation class                   | What this pass found                                                                                          | What it does **not** establish                                                                                                                                                                                                                                                                                                            |
| ----------------------------------- | ------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Calibration/image bytes             | A public 163,840-byte Lawflo sample and source-reported 16 KiB slice relationship                             | That the bytes belong to a known older J1850/MT05 ECU, contain valid tables, or are flash-ready                                                                                                                                                                                                                                           |
| Generic protocol strings            | J1850/VPW diagnostic shapes; Lawflo's claimed CAN/ISO-TP/UDS surface; Rexxer service names                    | A universal transport, authorization, security method, or recovery sequence                                                                                                                                                                                                                                                               |
| Generic checksum strings            | Rexxer's named multi-brand/native checksum boundaries                                                         | A Harley checksum/signature algorithm or safe repair rule                                                                                                                                                                                                                                                                                 |
| Repository labels and source claims | `Harley`, `Delphi`, `Buell`, `DDFI`, `DDFI-2`, `DDFI-3`, and neighboring-platform labels in their own sources | Cross-family fitment; labels are not target tuples                                                                                                                                                                                                                                                                                        |
| Neighboring-platform evidence       | Buell/EBR EcmSpy maps, Moto Guzzi PE artifacts, generic automotive Rexxer checksum families                   | Harley support by analogy                                                                                                                                                                                                                                                                                                                 |
| Validated Harley target support     | None                                                                                                          | No exact older Harley Delphi/J1850/MT05 ECU part/software tuple with matching definition, checksum/signature fixture, authorized transport, or recovery procedure was found. The refresh's `ESP32-HD`, `Zeppl`, TC265, and passive CAN candidates remain bounded diagnostic/service, cluster, programming-lead, or observation leads only |

## Result

REA now has reproducible static receipts for the selected public research trees,
Rexxer managed assemblies, EcmSpy managed/map assemblies, neighboring PE
artifacts, and the pinned ESP32-HD, Zeppl, TC265, and passive CAN source reviews.
The receipts strengthen the evidence boundary and add repository-capture
protocol/security observations, but they do not advance the older Harley Delphi
J1850/MT05 target gate. The exact-model Zeppl, TC265, and passive-CAN reviews
likewise add bounded diagnostic/programming-lead context without ECM image
support:

- a source-capture candidate tuple is present, but no independently
  attributable target tuple or matching map definition is established;
- the candidate image and captured read/write payloads are internally matched,
  but no self-owned image is matched to an independently validated map
  definition;
- the capture's security exchange is not an authorization proof for a user or
  target, the `F1F2` field is not a checksum algorithm, and no Harley-specific
  checksum/signature behavior is established;
- no authorized target-specific read/backup workflow is established; and
- no safe write/flash or recovery procedure is established.

The next useful input remains one exact, lawfully owned target intake with a
private-preserved ECU label/software tuple, image or capture provenance, and
independent fitment evidence. Until then, calibration editing/export for a
Harley target and all live ECU read/write operations remain blocked.
