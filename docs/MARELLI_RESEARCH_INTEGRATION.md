# Marelli research in the workstation

The Tools → General → Marelli offline protocol research panel integrates selected
results from `reports/marelli-security/COVERAGE.md`. It runs entirely in the
browser, including in the packaged workstation. It does not require the research
scripts or their optional emulation dependencies at runtime.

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

The research was checked against the inspected source binaries and synthetic
emulation, not an independently accepted ECU session or stock image. A result
is not authorization to flash; no research result changes catalog confidence,
capabilities, programming gates, or ECU communications. No family is claimed
complete. No input is uploaded or exported by this panel.

`tests/test_marelli_research_panel.py` cross-checks the browser arithmetic against
the research transcription using synthetic seeds, exercises scan boundaries and
checks the UI interaction and stale-result handling. This checks integration and
transcription; it does not constitute independent ECU or stock-image validation.
