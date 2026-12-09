# GuzziOnBoard catalog-to-diagnostics dispatch audit

**Review date:** 2026-12-08
**Pinned source checkout:** `ahardkore/GuzziOnBoard` at
`53f02da79801ae377bae0306193c42f1c98aca2b`
**Scope:** static comparison of catalog `session.protocol` values and
capabilities against literal protocol references and session constructors in
`guzzionboard/diagnostics.py`.

This audit parses source with Python `ast` and reads catalog JSON. It does not
import or execute GuzziOnBoard, open a serial/CAN/ELM/J2534 transport, contact
an ECU, modify the target checkout, or promote a catalog value. A literal
reference is a source-navigation fact, not proof that a branch is reachable,
that a protocol is correct, or that a vehicle/ECU accepts it.

## Receipts and result

The target checkout was clean at the pinned commit. Its tracked-tree SHA-256
is `cf64982a11c2357e27aaaa88c4cb4e6b22641fbead107c18c54dbeb7667c5358`.
The inspected `diagnostics.py` is 68,190 bytes with SHA-256
`a045b7d496b9311e6359f6dc15e5413ebd68fdf28ceaf4b5681610170aa5299b`.

| Static observation                                          | Count |
| ----------------------------------------------------------- | ----: |
| Catalog profiles                                            |    60 |
| Profiles with an explicit `session.protocol`                |    51 |
| Profiles with an exact protocol literal in `diagnostics.py` |    27 |
| Catalog `physical_supported: true` profiles                 |    28 |
| Physical profiles with omitted `session.protocol`           |     2 |
| Protocol imports from `guzzionboard.protocol`               |    16 |
| Session-constructor call sites                              |    11 |
| Review candidates                                           |     8 |

The machine-readable result is
[`2026-12-08-guzzionboard-protocol-dispatch-audit.json`](./2026-12-08-guzzionboard-protocol-dispatch-audit.json).
Its committed SHA-256 is
`ee3a152314540e9b6e66cb4ea3062dbf1bf572a18aced22d7c7a607deccc6699`.

## What the source supports

All 28 profiles advertising physical support have either an exact protocol
literal reference or an explicitly identifiable implicit/default path. No
physical profile was found with an explicit protocol value that is completely
absent from the diagnostics source. This is useful negative evidence against a
simple catalog-to-dispatch omission, but it is not live validation.

The explicit source-literal groups include:

- `legacy-iaw` for the 16M and P8 profiles;
- generic KWP, OBD ISO 9141, OBD CAN, UDS CAN, Harley Delphi, and Harley J1850
  lanes;
- the Honda CBR600RR, CB500F DashBle, CTX700, and PGM-FI lanes;
- Kawasaki ER-6n, KDS, Ninja 7, and Versys lanes;
- Suzuki GSX-R, SV650, and SDS lanes; and
- the shared Triumph Daytona lane for the Bonneville and Daytona profiles.

These references show that the catalog values have source-level dispatch
anchors. They do not establish ECU identity, exact fitment, positive response,
complete reads, checksum behavior, security authorization, programming, or
recovery.

The 5AM and 7SM profiles are the two physical profiles without an explicit
`session.protocol`. Their source path falls through the generic/default
KWP-session construction rather than a named protocol literal. This should
remain an explicit maintainer review item; the audit does not synthesize a
protocol value or change either profile.

## Review candidates

The eight candidates are review queues only. No catalog values were changed.

| Code                                                     | Profile(s)                                                                                                                                                          | Static observation                                                                             | Safe disposition                                                                                                                                                       |
| -------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `physical_profile_implicit_protocol`                     | `5am`, `7sm`                                                                                                                                                        | Physical support is true while `session.protocol` is omitted.                                  | Preserve the existing default path; require an explicit evidence review before normalizing metadata.                                                                   |
| `nonphysical_live_capability_without_dispatch_reference` | `delphi_mt05_kline_research`, `kawasaki_kds3_can_research`, `kmsk16_kline_research`, `ktm_690_can_research`, `triumph_can_research`, `zero_sr_battery_can_research` | `capabilities` contains `live`, but the exact protocol string is absent from `diagnostics.py`. | Clarify whether `live` means passive capture/decoder monitoring or an ECU session. Do not promote physical support or add a session dispatch branch from this absence. |

The six nonphysical candidates have source-level family/decoder modules, but
that is not the same surface as `DiagnosticsService` dispatch. Examples
include the KDS3 broadcast decoder, KMSK16 research decoder, KTM and Triumph
broadcast lanes, and Zero battery/ESC broadcast lane. A safe future catalog
improvement would be an explicitly named capture-monitor capability or note,
if maintainers choose that terminology; it must not silently become physical
`live` support.

Profiles using `offline-tuning-only`, `reference-only`, `research-only`, a
missing protocol with no live capability, or the shared 11MP/MIU G4
`kwp2000-over-elm-protocol-6` metadata are not treated as dispatch defects by
this audit. They remain research, reference, or blocked catalog lanes under
the existing safety boundaries.

## Coverage and evidence boundaries

This pass closes a source-navigation gap, not an ECU-support gap. It records
where a catalog protocol name appears in the application source and where the
application has no exact literal reference. It does not evaluate dynamic
configuration, reachability, default branches, transport initialization
success, response validation, or downstream capability gates.

The existing catalog audit still governs the broader state:

- 60 profiles, 637 vehicle mappings, 19 makes, and 128 XDF files;
- zero structural catalog errors;
- zero profiles advertising `memory.write_supported: true`;
- 57 profiles without an admitted memory read;
- 39 profiles without admitted authenticated identity;
- 6 profiles with `live` named while physical support is false;
- 2 profiles admitting memory reads without a `memory_read` capability declaration; and
- 23 negative-gate candidates that remain proposals only.

No protocol, capability, catalog, identity, memory geometry, checksum,
security, write, or recovery support is promoted by this report.

## Reproduction

From the REA repository, with the pinned checkout available locally:

```text
python3 scripts/audit_guzzionboard_protocol_dispatch.py \
  /path/to/GuzziOnBoard \
  --output /tmp/guzzionboard-protocol-dispatch-audit.json
python3 -m unittest scripts.test_audit_guzzionboard_protocol_dispatch -v
```

The producer uses only AST parsing and JSON reads, refuses to overwrite an
existing report, and refuses an output path inside the inspected checkout.
The target checkout remained clean and pinned after the run.
