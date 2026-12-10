# GuzziOnBoard static source and catalog reconciliation

**Review date:** 2026-12-08
**Pinned source checkout:** `ahardkore/GuzziOnBoard` at
`53f02da79801ae377bae0306193c42f1c98aca2b`
**Scope:** source-level protocol, transport, capability, catalog, and
safety-boundary evidence across all catalog profiles and mapped makes.

This is an offline, AST-only source reconnaissance and catalog reconciliation.
The target checkout was not imported or executed. No serial/CAN/ELM/J2534
transport was opened; no ECU, motorcycle, image, checksum, security exchange,
write, recovery path, or physical validation was exercised. The target
worktree was clean at the pinned commit and remained unmodified.

## Durable artifacts

| Artifact                                                                                                                     | Purpose                                                                                                                             |
| ---------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------- |
| [`2026-12-08-guzzionboard-static-source-ledger.json`](./2026-12-08-guzzionboard-static-source-ledger.json)                   | Per-Python-file SHA-256, AST definitions, literal service/frame candidates, read/write call sites, transport calls, and guard text. |
| [`2026-12-08-guzzionboard-source-catalog-reconciliation.json`](./2026-12-08-guzzionboard-source-catalog-reconciliation.json) | Machine-readable join of the source ledger and catalog-gap report with fail-closed gate dispositions.                               |
| [`2026-12-08-guzzionboard-catalog-gap-audit.json`](./2026-12-08-guzzionboard-catalog-gap-audit.json)                         | Catalog-wide structural audit and unresolved-gap counts.                                                                            |
| [`scripts/reverse_engineer_guzzionboard_sources.py`](../../scripts/reverse_engineer_guzzionboard_sources.py)                 | Reusable AST-only source ledger producer.                                                                                           |
| [`scripts/reconcile_guzzionboard_source_catalog.py`](../../scripts/reconcile_guzzionboard_source_catalog.py)                 | Reusable source/catalog reconciliation producer.                                                                                    |
| [`scripts/test_reverse_engineer_guzzionboard_sources.py`](../../scripts/test_reverse_engineer_guzzionboard_sources.py)       | Regression tests proving static parsing, no target execution, malformed-source reporting, and output safety.                        |
| [`scripts/test_reconcile_guzzionboard_source_catalog.py`](../../scripts/test_reconcile_guzzionboard_source_catalog.py)       | Regression tests proving source surfaces do not become capability admissions and commit mismatches fail closed.                     |

SHA-256 receipts for the committed reports are:

| File                                                         | SHA-256                                                            |
| ------------------------------------------------------------ | ------------------------------------------------------------------ |
| `2026-12-08-guzzionboard-static-source-ledger.json`          | `e2bfc317c7e685dabba71ed80e9cd447288ab2e113724554494f07958c233aad` |
| `2026-12-08-guzzionboard-source-catalog-reconciliation.json` | `68c6e9141933c924435fa5d07d908b6b00514c2288f86ce2e3b17807574dfb47` |
| `2026-12-08-guzzionboard-catalog-gap-audit.json`             | `c4acf26cee70c43524461dede9befd046b343567ae039a43bb22aafc590d74e6` |

The source and catalog reports both bind to this source checkout and the same
tracked-tree SHA-256:

`cf64982a11c2357e27aaaa88c4cb4e6b22641fbead107c18c54dbeb7667c5358`

## Method and static ledger result

The source tool walks only `guzzionboard/**/*.py`, decodes UTF-8, parses with
Python `ast`, and records source bytes before parsing. It never calls
`importlib`, executes a target function, resolves target imports, opens a
transport, or evaluates a target expression. A fully literal `bytes` sequence
is recorded only when every byte is statically present; dynamic payloads are
not reconstructed as partial frames.

| Static source observation                  | Count |
| ------------------------------------------ | ----: |
| Python files                               |   114 |
| Parseable files                            |   114 |
| AST parse errors                           |     0 |
| Modules with read/request call sites       |    40 |
| Modules with write/mutation call sites     |    32 |
| Modules with service/frame candidates      |    69 |
| Modules containing boundary/guard text     |    70 |
| Protocol modules, excluding `__init__.py`  |    16 |
| Transport modules, excluding `__init__.py` |     6 |

The write count includes host-side names such as `write`, `send`,
`clear_dtcs`, `start_routine`, and `io_control`. It also includes file/UI and
transport code; it is not a count of accepted ECU writes. Literal candidates
include constants and `bytes.fromhex`/fully literal `bytes([...])` expressions;
they are not captures or positive responses.

### Protocol and transport lane index

The following index is a source-navigation aid. The `frames` and `services`
columns are candidate counts from the AST ledger, not validated protocol
coverage. `guards` counts source strings containing terms such as read-only,
synthetic, blocked, unverified, or not tested.

| Source module                                | Classes | Functions | Read names              | Write names | Services | Frames | Guards |
| -------------------------------------------- | ------: | --------: | ----------------------- | ----------- | -------: | -----: | -----: |
| `guzzionboard/protocol/aster_kline.py`       |       8 |        21 | `read_frame`, `request` | `write`     |        5 |     17 |      4 |
| `guzzionboard/protocol/generic_kwp.py`       |       1 |         1 | `request`               | —           |        1 |      0 |      3 |
| `guzzionboard/protocol/harley_delphi_can.py` |       2 |         5 | `read_frame`, `request` | `write`     |        0 |      6 |      1 |
| `guzzionboard/protocol/harley_j1850.py`      |       1 |        11 | —                       | —           |        1 |      3 |      2 |
| `guzzionboard/protocol/honda_cbr600rr.py`    |       3 |        11 | `request`               | `write`     |        6 |     97 |      4 |
| `guzzionboard/protocol/honda_pgmfi.py`       |       2 |         4 | `request`               | `write`     |        1 |      2 |      1 |
| `guzzionboard/protocol/iso9141.py`           |       1 |        11 | `read_frame`, `request` | `write`     |        3 |      4 |      4 |
| `guzzionboard/protocol/isotp.py`             |       4 |         7 | —                       | —           |        3 |      0 |      0 |
| `guzzionboard/protocol/kawasaki_er6n.py`     |       1 |         3 | `read_frame`, `request` | `write`     |        1 |      3 |      2 |
| `guzzionboard/protocol/kawasaki_ninja7.py`   |       1 |         4 | `read_frame`, `request` | `write`     |        1 |     11 |      2 |
| `guzzionboard/protocol/kmsk16.py`            |       4 |        10 | —                       | —           |        8 |      0 |      4 |
| `guzzionboard/protocol/kwp2000.py`           |      10 |        40 | `read_frame`, `request` | `write`     |       33 |      0 |      2 |
| `guzzionboard/protocol/legacy_iaw.py`        |       1 |         4 | —                       | `write`     |        1 |      0 |      2 |
| `guzzionboard/protocol/obd_can.py`           |       1 |         7 | `read_frame`, `request` | `write`     |        1 |      7 |      3 |
| `guzzionboard/protocol/triumph_daytona.py`   |       1 |         6 | `request`               | `write`     |        1 |      3 |      2 |
| `guzzionboard/protocol/uds.py`               |       1 |        11 | `read_frame`, `request` | `write`     |        1 |      6 |      8 |
| `guzzionboard/transports/base.py`            |       5 |        10 | `read_frame`            | —           |        1 |      0 |      0 |
| `guzzionboard/transports/can.py`             |       2 |        10 | `recv`                  | `send`      |        0 |      0 |      0 |
| `guzzionboard/transports/cansim.py`          |       3 |        13 | `recv`                  | `send`      |        0 |      0 |      0 |
| `guzzionboard/transports/elm_j1850.py`       |       2 |        12 | `read`                  | `write`     |        0 |      3 |      1 |
| `guzzionboard/transports/kline.py`           |       2 |        19 | `read`, `read_frame`    | `write`     |        6 |      4 |      1 |
| `guzzionboard/transports/simulator.py`       |       5 |        61 | —                       | —           |       13 |     13 |      3 |

The target also has root-level family, decoder, UI, file, and research modules;
the complete 114-file ledger retains those records even though the compact
index above focuses on protocol and transport layers.

## Reconciliation with the catalog audit

The catalog audit remains the authority for catalog structure and explicit
metadata gates. It covers 60 profiles, 637 vehicle mappings, 19 makes, and 128
bundled XDF files, with zero structural errors. It records 28 profiles with a
catalog `physical_supported: true`, three with `memory.read_supported: true`,
and **zero** with `memory.write_supported: true`.

The source and catalog surfaces reconcile as follows:

| Joined observation                                                                    | Safe disposition                                                                                                                                     |
| ------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------- |
| 32 source modules contain a write/mutation call site; 0 profiles admit memory writes. | Keep writes blocked. A host-side `write`, `send`, routine, DTC-clear, or actuator call is not ECU authorization, acceptance, or recovery evidence.   |
| 40 source modules contain read/request call sites; 3 profiles admit a memory read.    | Do not equate request/read code with a complete memory image. Retain geometry, identity, completeness, independent verification, and physical gates. |
| 69 modules contain service/frame candidates.                                          | Keep candidates source-attributed only. No service ID, address, local identifier, or frame is promoted to fitment or ECU acceptance.                 |
| 70 modules contain safety-boundary text.                                              | Preserve guard text as evidence. It does not prove that every caller or downstream path is read-only.                                                |
| 23 catalog negative-gate candidates are proposed.                                     | Keep them as proposals only: 13 omitted simulator fields and 10 omitted identity fields. No catalog values were added.                               |

The machine-readable reconciliation records these dispositions and stores
module hashes. It fails closed if the source and catalog reports identify
different Git commits.

### All mapped makes remain in scope

The table below is the catalog-wide coverage baseline. XDF presence is a
bundled-asset count, not a fitment result. Physical and memory-read columns are
catalog flags, not live validation or complete-backup proof.

| Make            | Profiles | Vehicle mappings | XDF files | Physical flags | Memory-read flags |
| --------------- | -------: | ---------------: | --------: | -------------: | ----------------: |
| Aprilia         |        5 |               21 |        18 |              3 |                 1 |
| BMW Motorrad    |        2 |               10 |         1 |              1 |                 0 |
| Ducati          |        5 |               52 |        29 |              2 |                 1 |
| GasGas          |        1 |                3 |         3 |              0 |                 0 |
| Gilera          |        3 |                5 |         2 |              1 |                 1 |
| Harley-Davidson |        2 |              207 |         0 |              2 |                 0 |
| Honda           |       11 |              129 |        21 |              2 |                 0 |
| Husqvarna       |        1 |                1 |         1 |              0 |                 0 |
| Kawasaki        |        7 |               55 |         0 |              4 |                 0 |
| Malaguti        |        1 |                1 |         1 |              0 |                 0 |
| Moto Guzzi      |       10 |               84 |        24 |              3 |                 1 |
| Moto Morini     |        2 |                6 |         4 |              1 |                 1 |
| Piaggio         |        3 |               10 |        10 |              0 |                 0 |
| Royal Enfield   |        1 |                3 |         0 |              1 |                 0 |
| Scomadi         |        1 |                1 |         1 |              0 |                 0 |
| Suzuki          |        7 |               20 |         0 |              7 |                 0 |
| Triumph         |        2 |                2 |         0 |              2 |                 0 |
| Vespa           |        2 |                6 |        10 |              0 |                 0 |
| Yamaha          |        2 |               21 |         0 |              0 |                 0 |

The catalog gap counts remain explicit research queues rather than
capabilities:

- `memory_read_not_admitted`: 57 profiles;
- `authenticated_identity_not_admitted`: 39;
- `no_enabled_diagnostic_capability`: 26;
- `live_capability_without_physical_support`: 6;
- `memory_read_without_declared_capability`: 2;
- `no_bundled_xdf_for_mapped_brand`: 20;
- `no_vehicle_mapping`: 14;
- `missing_explicit_simulator_gate`: 13;
- `missing_explicit_identity_gate`: 10;
- `complete_read_not_independently_verified`: 3; and
- `memory_geometry_incomplete`: 2.

## Family-level evidence interpretation

The AST index is useful for locating source-backed work, but it is not a
family-coverage claim. The following boundaries are retained while closing
all-brand gaps:

- **Marelli / Moto Guzzi / Aprilia / Ducati / Piaggio / Moto Morini / Gilera:**
  the ledger exposes generic KWP, legacy IAW, 5AM builder, 59M, and other
  source surfaces. Neighboring Marelli families are not interchangeable. The
  catalog continues to block 11MP/MIU G4 geometry and physical access, and a
  source write builder does not promote a 5AM or 59M writer.
- **Kawasaki:** `kawasaki_er6n.py`, `kawasaki_ninja7.py`, and the multi-session
  `aster_kline.py` provide source-scoped read/request candidates; the KDS3 and
  W230 modules are decoder/research lanes. No static candidate is promoted to
  an ECU family, memory reader, or write path.
- **Honda:** the CBR600RR and PGM-FI modules contain the densest literal-frame
  surfaces in the index, while several related Honda modules are source,
  snapshot, or synthetic lanes. Literal volume does not establish ECU identity,
  completeness, checksum, or admission.
- **Harley-Davidson and Buell:** Delphi/J1850, DDFI, archive, and memory
  surfaces include host-side reads/writes and boundary text. The catalog's
  zero write admissions and family-specific evidence gates remain unchanged.
- **Suzuki, Triumph, Yamaha, BMW Motorrad, KTM, Energica, Indian, Zero, and
  remaining makes:** broadcast decoders, K-Line sessions, generic transports,
  and research functions remain distinct evidence classes. A shared transport
  or service shape cannot fill a missing model identity, fitment, memory
  geometry, checksum, security, or recovery gate.

This is the useful coverage this pass can safely add: a reproducible index of
where source evidence exists and a machine-checkable proof that it has not been
promoted past the catalog's gates. It does not justify positive catalog edits
without a family-specific, attributable validation package.

A focused follow-up compares every catalog `session.protocol` against static
literal references and session constructors in `diagnostics.py`. Its eight
review candidates, including the six nonphysical profiles whose `live`
capability may mean passive monitoring rather than an ECU session, are recorded
in [`2026-12-08-guzzionboard-protocol-dispatch-audit.md`](./2026-12-08-guzzionboard-protocol-dispatch-audit.md)
and its machine-readable report.

## Reproduction and validation

From the REA repository, with the pinned checkout available locally:

```text
python3 scripts/reverse_engineer_guzzionboard_sources.py \
  /path/to/GuzziOnBoard \
  --output /tmp/guzzionboard-static-source-ledger.json
python3 scripts/audit_guzzionboard_catalog.py \
  /path/to/GuzziOnBoard \
  --output /tmp/guzzionboard-catalog-gap-audit.json
python3 scripts/reconcile_guzzionboard_source_catalog.py \
  /tmp/guzzionboard-static-source-ledger.json \
  /tmp/guzzionboard-catalog-gap-audit.json \
  --output /tmp/guzzionboard-source-catalog-reconciliation.json
python3 scripts/audit_guzzionboard_protocol_dispatch.py \
  /path/to/GuzziOnBoard \
  --output /tmp/guzzionboard-protocol-dispatch-audit.json
```

The producers refuse to overwrite existing reports. The source ledger also
refuses an output path inside the inspected checkout. Regression checks run in
this pass:

```text
python3 -m py_compile \
  scripts/reverse_engineer_guzzionboard_sources.py \
  scripts/reconcile_guzzionboard_source_catalog.py \
  scripts/audit_guzzionboard_protocol_dispatch.py \
  scripts/test_reverse_engineer_guzzionboard_sources.py \
  scripts/test_reconcile_guzzionboard_source_catalog.py \
  scripts/test_audit_guzzionboard_protocol_dispatch.py
python3 -m unittest \
  scripts.test_reverse_engineer_guzzionboard_sources \
  scripts.test_reconcile_guzzionboard_source_catalog \
  scripts.test_audit_guzzionboard_protocol_dispatch -v
git diff --check
```

These checks validate the analysis tools and synthetic fixtures only. They do
not validate an ECU, adapter, vehicle, live transport, source-tool behavior,
checksum, security algorithm, flash, write, or recovery procedure.
