# Offline archive readback: consistency without invented acquisition authority

2026-12-07. The [local publisher](TUNING_BUELL_ARCHIVE_FINDINGS.md) now has a
strict read-only archive decoder in the same isolated module. This completes the
bounded synthetic archive round trip, not an ECU restore/programming workflow,
a vendor patch, authenticated capture recovery or application integration.

## 1. Decoder contract

`buell_archive.decode(complete_bytes, expected_version, inventory)` accepts only
complete byte buffers at most 65,536 bytes. It does not open paths, write files,
create captures, invoke transport code or execute archive content. The inventory
must come from the existing installer auditor and is not supplied by the archive.

It rejects:

- Invalid UTF-8/JSON, duplicate keys at any object level, nonfinite JSON numbers,
  parser numeric-limit failures and excessive nesting.
- Unknown/extra/missing fields, unsupported kind/schema/status and boolean schema
  values masquerading as integer 1.
- Any asserted identity, full-firmware or programming authority—including numeric
  zero substituted for literal `false`. Such claims are rejected, not silently
  overwritten to make the document look valid.
- Full-version disagreement, a different layout-source SHA-256, missing/reused/
  malformed historical capture IDs and an incorrect selected image extent.
- Different page order, offsets, region lengths or field types, including boolean
  offsets that compare equal to integers in Python.
- Truncated/excess/malformed hex data or an incorrect recorded content SHA-256.

All region/extent/order checks use the shared snapshot plan. No page is padded,
reordered from archive metadata, silently omitted or synthesized. No fallback
chooses a definition solely because its byte length matches.

The accepted value is a distinct immutable `ArchivedSnapshot` wrapper around
recorded bytes/metadata. Its summary reports:

```json
{
  "status": "offline-archive-consistency-only",
  "fresh_acquisition": false,
  "repeat_acquisitions_verified": false,
  "acquisition_provenance": "unverified_archive_metadata",
  "identity_authenticated": false,
  "full_firmware_proven": false,
  "programming_authorized": false
}
```

Historical IDs are labels in the saved record, not evidence that this decoder
observed two acquisition operations. The decoder never fabricates two capture
passes from one archived byte array. Its result, including the nested historical
snapshot, cannot be passed to the publisher as a replacement for the two-pass
capture document: that admission boundary rejects it. Deliberately forging an
entire new capture document remains possible for a caller and is not authenticated
by the offline capture reference either.

## 2. Shared owner/refactor

`buell_snapshot.snapshot_layout` now owns selected geometry, normal-pages-first /
page-zero-last serialization order, offsets and expected total for both capture
assembly and archive decoding. `capture_identifier` owns ID grammar and
`parse_json_bytes` owns strict UTF-8/JSON parsing and duplicate-key errors.
The old per-pass serialization construction and duplicated JSON parse boundary
were removed rather than patched independently downstream. Existing synthetic
snapshot output and all saved evidence outputs remain unchanged.

The parser also fixes an expected-failure hole shared by archive/capture input:
Python can raise plain `ValueError` for overlong integer literals rather than
`JSONDecodeError`. This is now returned as the appropriate tagged invalid-JSON
error, without losing the more specific duplicate-key tag. Nonfinite JSON
constants are refused explicitly.

Installer extraction is now imported only by the snapshot CLI that actually uses
it. Pure capture validation, archive publication and archive readback operate on
an already supplied inventory with only the Python standard library. This does
not weaken the CLI's source audit or turn the inventory file into authenticated
controller evidence.

## 3. Authentication counterexample retained

A test modifies archived bytes and recalculates their SHA-256. Provided that
shape/extent/metadata remain consistent, the decoder accepts the document as
**internally consistent historical bytes**, while all acquisition/authentication/
programming flags remain false. This is the expected limit of an unkeyed hash,
not a safety pass or a signature-bypass claim.

Likewise, relabeling the historical IDs cannot establish freshness. An archive
that explicitly claims physical/programming authority is rejected; an internally
consistent forged archive cannot be detected without independent trusted evidence.
No additional self-authored fault scenario would supply that absent authority.

## 4. Executed checks

**176 tests pass**, including **16 new decoder methods**. They cover actual
synthetic local publication-to-readback equality, duplicate/malformed JSON,
authority claims, exact version/source selection, exact region boundaries,
corruption, replay/relabeling, immutable prior results and resource limits.
The archive contents are not changed by inspection, and failed admission creates
no output. No real owner calibration was used in these new tests.

Synthetic round trips cover **all 19 source selectors**, using the shared plan
without declaring those generated page patterns to be real ECU images. A
`python -S` subprocess also proves that the pure round trip does not import
`buell_layout` or `refinery`.

The full 37-test archive publisher/decoder subset runs under `python3 -S` with
no optional parser packages. The broader suite still needs the pinned analysis
dependencies, root installers and external reference bytes. The ignored cache
was absent at turn start, so all 59 manifest artifact entries and the pinned
GuzziOnBoard source snapshot were restored before full checks. Artifact size,
SHA-256 and Git blob identities were verified. No downloaded code was executed.

All ten saved evidence outputs match regeneration. Python compilation, local
report links and whitespace checks pass. The known dnfile warning remains visible
in the complete suite. No new archive binary or raw owner data is vendored.

## Reproduce

For the stdlib-only synthetic local archive tests:

```sh
python3 -S -m unittest discover -s experiments/tuning-installers \
  -p 'test_buell_archive*.py' -q
```

For the complete source/artifact-dependent suite after restoring the README's
pinned inputs:

```sh
.venv/tuning-installers/bin/python -m unittest discover \
  -s experiments/tuning-installers -q
```

The application now has an archive round-trip: ``guzzionboard/buell_archive.py``
turns one imported read into a bounded local JSON archive and restores it,
verifying the image's SHA-256 and its page geometry against the bundled source
layout on the way back in. It is reachable three ways — library functions
(``encode``/``decode``/``publish``/``restore``), the CLI
``python -m guzzionboard.buell_archive publish|restore``, and the
``archive-publish``/``archive-restore`` actions of ``POST /api/tools/buell-ddfi``
(offline file actions: no port, no confirmation, no ECU). Every summary reports
``fresh_acquisition: false``, ``identity_authenticated: false`` and
``programming_authorized: false``: reopening an archive proves the bytes did not
change, not that they came from this ECM.

## Cost and remaining scope

Controlled fresh-wrapper comparison on warm filesystem inputs, same synthetic
1,202-byte capture encode/decode task and interpreter (`wait4`):

| Import boundary | Wall | CPU | Peak child RSS |
| --- | ---: | ---: | ---: |
| Explicit former eager installer-module import | 0.169 s | 0.168 s | 42,320 KiB |
| Current pure/lazy boundary | 0.058 s | 0.058 s | 18,896 KiB |

This is one controlled observation per case, not a historical end-to-end decoder
baseline (the old revision had no decoder), cold-run measurement or statistical
benchmark. It demonstrates avoidable import overhead for this pure task; it says
nothing about the cost of actual installer extraction. Dependency installation
and network restoration are excluded. Agent token costs and memory beyond each
non-spawning child are unmeasured.

Resolved here: complete offline archive round-trip consistency, strict saved
metadata admission and separation of historical bytes from new acquisitions.
Still unresolved: authenticated observations, calibration checksum/signature
algorithms, full-version physical applicability, firmware completeness, actual
power-loss recovery and validated calibration quality. Existing capability gates
remain closed. The archive round-trip is integrated into GuzziOnBoard; the
research reference module remains the frozen evidence owner.
