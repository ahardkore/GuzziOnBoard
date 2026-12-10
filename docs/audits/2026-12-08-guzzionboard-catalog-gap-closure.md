# GuzziOnBoard catalog gap closure audit

**Review date:** 2026-12-08
**Source checkout:** `ahardkore/GuzziOnBoard`
**Pinned commit:** `53f02da79801ae377bae0306193c42f1c98aca2b`
**Scope:** every ECU profile, vehicle mapping, mapped make, and bundled XDF
asset in the pinned catalog.

This is an offline catalog-integrity and gap-closure pass. It does not import
or execute GuzziOnBoard code, open a serial/CAN adapter, contact an ECU, modify
the source checkout, or promote a catalog statement into physical support.
The machine-readable result is committed at
[`2026-12-08-guzzionboard-catalog-gap-audit.json`](./2026-12-08-guzzionboard-catalog-gap-audit.json).
The reusable auditor is
[`scripts/audit_guzzionboard_catalog.py`](../../scripts/audit_guzzionboard_catalog.py)
with standard-library tests in
[`scripts/test_audit_guzzionboard_catalog.py`](../../scripts/test_audit_guzzionboard_catalog.py).

## What was closed in REA

The auditor now provides a repeatable, provenance-bound view across the whole
pinned catalog rather than relying on a family-by-family manual count. It:

- validates profile filenames/IDs, required objects, explicit physical and
  memory write gates, source lists, transport values, and vehicle references;
- records the source commit, tracked-tree digest, and SHA-256 receipts for the
  catalog JSON and XDF inputs;
- reports all mapped brands and profile families without treating a model
  mapping as authenticated ECU identity;
- separates structural catalog errors from unresolved research gaps;
- emits candidate **negative** metadata gates for omitted simulator or identity
  fields, but does not apply them or infer positive support; and
- refuses to overwrite an existing report and never writes to the inspected
  checkout.

## Pinned coverage

| Scope item | Count |
| --- | ---: |
| ECU profiles | 60 |
| Vehicle mappings | 637 |
| Mapped makes | 19 |
| Bundled XDF files | 128 |
| Profiles advertising `memory.write_supported: true` | 0 |
| Structural catalog errors | 0 |

The auditor's tracked-tree digest for this checkout is
`cf64982a11c2357e27aaaa88c4cb4e6b22641fbead107c18c54dbeb7667c5358`.
The historical REA source receipt for the same pinned checkout remains the
separate root/import receipt recorded in the brand audits; this report adds
hashes for the exact catalog/XDF inputs it inspected.

## Brand coverage

The `physical flags` and `memory-read flags` columns below are catalog claims,
not live validation or complete-backup proof. `XDF files` is a bundled-asset
count, not a fitment or image-match result.

| Make | Profiles | Vehicle mappings | XDF files | Catalog physical flags | Catalog memory-read flags |
| --- | ---: | ---: | ---: | ---: | ---: |
| Aprilia | 5 | 21 | 18 | 3 | 1 |
| BMW Motorrad | 2 | 10 | 1 | 1 | 0 |
| Ducati | 5 | 52 | 29 | 2 | 1 |
| GasGas | 1 | 3 | 3 | 0 | 0 |
| Gilera | 3 | 5 | 2 | 1 | 1 |
| Harley-Davidson | 2 | 207 | 0 | 2 | 0 |
| Honda | 11 | 129 | 21 | 2 | 0 |
| Husqvarna | 1 | 1 | 1 | 0 | 0 |
| Kawasaki | 7 | 55 | 0 | 4 | 0 |
| Malaguti | 1 | 1 | 1 | 0 | 0 |
| Moto Guzzi | 10 | 84 | 24 | 3 | 1 |
| Moto Morini | 2 | 6 | 4 | 1 | 1 |
| Piaggio | 3 | 10 | 10 | 0 | 0 |
| Royal Enfield | 1 | 3 | 0 | 1 | 0 |
| Scomadi | 1 | 1 | 1 | 0 | 0 |
| Suzuki | 7 | 20 | 0 | 7 | 0 |
| Triumph | 2 | 2 | 0 | 2 | 0 |
| Vespa | 2 | 6 | 10 | 0 | 0 |
| Yamaha | 2 | 21 | 0 | 0 | 0 |

## Remaining gaps, measured across all profiles

These are explicit report codes, not new capabilities:

| Gap code | Profiles | Meaning |
| --- | ---: | --- |
| `memory_read_not_admitted` | 57 | The catalog does not expose an ECU memory read for the profile. |
| `no_bundled_xdf_for_mapped_brand` | 20 | No XDF was found under the mapped-brand directory convention; this is not proof that an XDF could fit. |
| `no_enabled_diagnostic_capability` | 26 | The profile has an empty capability list. |
| `live_capability_without_physical_support` | 6 | A profile names `live` while physical ECU support is false; clarify passive capture versus ECU-session semantics. |
| `memory_read_without_declared_capability` | 2 | The profile admits a memory read but omits the corresponding `memory_read` capability declaration. |
| `authenticated_identity_not_admitted` | 39 | Identity is explicitly unavailable; a model/family label remains insufficient. |
| `missing_explicit_identity_gate` | 10 | The profile omits `identification.available`; the auditor does not infer it. |
| `missing_explicit_simulator_gate` | 13 | The profile omits `session.simulator_supported`; the auditor does not infer support. |
| `no_vehicle_mapping` | 14 | The profile is ECU-only or research-only in the vehicle catalog. |
| `complete_read_not_independently_verified` | 3 | A profile advertises a memory read but lacks an explicit complete-read verification marker. |
| `memory_geometry_incomplete` | 2 | A profile advertises a memory read but lacks a complete image size or region object. |

The pinned catalog contains **23 safe negative-gate candidates**: 13 omitted
`session.simulator_supported` fields and 10 omitted
`identification.available` fields. The report proposes explicit `false` values
only as maintainer-reviewed metadata normalization. It does not apply the
changes, because absence is not evidence and this REA branch is not the
GuzziOnBoard checkout. No positive gate, memory geometry, checksum, security
algorithm, map definition, write path, or recovery path is synthesized.

## Reproduction

From a local, exact-commit GuzziOnBoard checkout:

```text
python3 scripts/audit_guzzionboard_catalog.py \\
  /path/to/GuzziOnBoard \\
  --output /tmp/guzzionboard-catalog-gap-audit.json
python3 -m unittest scripts.test_audit_guzzionboard_catalog -v
```

The auditor is deliberately source-tree-only. It does not use network access,
Python imports from the target checkout, external tools, or live transports.
A clean report means the catalog is internally coherent under these checks; it
does not mean any ECU family is physically validated, that a memory read is a
complete backup, or that an ECU write is authorized.
