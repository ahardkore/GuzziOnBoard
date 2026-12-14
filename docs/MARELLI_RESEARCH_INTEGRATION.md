# Marelli research in the workstation

> **Runtime status update, 2026-12-14:** reviewed source paths can authorize their
> exact hardware operation without a local GuzziOnBoard bench test. The 5AM
> flash contract has a new explicit session grant; existing Buell normal-page
> map/axis SET now reports source provenance. This does not promote other
> Marelli families, full Buell firmware, or engine-running writes. See
> [current authorization and remaining limits](SOURCE_BACKED_TUNING.md) and
> [updated tuning gaps](TUNING_GAPS_BY_FAMILY.md). Evidence below retains its
> original research scope/date.

The Tools → General → Marelli offline protocol research panel integrates selected
results from `reports/marelli-security/COVERAGE.md`. Its analysis runs in the browser, including in the packaged workstation. The
local, text-only evidence bundle is loaded on demand; the research scripts and
their optional emulation dependencies are not executed at runtime.

* The evidence explorer searches the complete text evidence bundle: research
  reports, provenance, original-instruction excerpts, saved verifier results and
  scripts. Files are displayed as inert text with their SHA-256. `COVERAGE.md`
  is the current index; chronological reports may contain older claims which
  later reports correct. Regenerate `web/marelli-evidence.json` with
  `python scripts/build_marelli_evidence.py` after changing the evidence. Tests
  require byte-for-byte agreement with the source files.
* The 7SM / MIU G3 / 59M / MIU1 payload inspector decodes selected original-tool
  download, upload and read/EEPROM application payloads. It reports requested
  addresses and sizes, not physical sector maps, framing or ECU acceptance.
  Source-tool selection is explicit; no identity is inferred.
* The 15x frame inspector checks original-tool `71` and `72` request layouts and
  the EEPROM `30` and `36 01` layouts, including their different length and
  additive-checksum rules. It inspects bytes only, without transport.
* The seed/key calculator implements the two 7SM writer variants, MIU G3 writer,
  5x/selected 59M/MIU reader, and MBC1/MIU G3 reader paths. These are separate
  source paths, not automatic ECU identification. The 7SM selector is not mapped
  to a model or firmware. See `seed_key.py` and the family research reports.
* The 15x inspector accepts only an explicitly acknowledged, already decoded,
  64 KiB buffer with the writer's final `FA 00` marker. It implements the
  writer's scan, alignments, BE word sum and target comparison. It does not run
  the writer's conditional decoder or apply the checksum correction, and marker
  presence cannot prove the buffer is decoded or applicable. See
  `15x-file-preparation.md` and `REPORT.md` for the evidence and limitations.
* The coverage summary distinguishes recovered host behavior from unresolved
  physical geometry, applicability, complete workflows and independent
  confirmation. `COVERAGE.md` is the detailed evidence index and supersedes
  historical coverage tables in the research reports.

The research verified specific host-side instructions, arithmetic, builders,
parsers and control-flow paths against the inspected original binaries through
static analysis and isolated execution with synthetic inputs and disclosed stubs.
This is substantive source-artifact verification, not an independently accepted
ECU session or stock image. A result
is not authorization to flash; no research result changes catalog confidence,
capabilities, programming gates, or ECU communications. No family is claimed
complete. No input is uploaded or exported by this panel.

`tests/test_marelli_research_panel.py` cross-checks browser arithmetic against
the research transcription using synthetic seeds, checks frame/payload parsing
against saved original-builder results, exercises scan boundaries, verifies the
evidence bundle and checks UI interaction and stale-result handling. This checks integration and
transcription; it does not constitute independent ECU or stock-image validation.
