# MaxxECU MTune `.MaxxECU-save` Offline Editor

Clean-room, stdlib-only offline verifier, inspector, differ, and span-preserving
editor for plaintext MaxxECU MTune `.MaxxECU-save` XML calibration files
(MINI, STREET, SPORT, RACE, PRO — used on custom/turbo motorcycle builds such as
Hayabusa, ZX-14R, S1000RR, R1, GSX-R, Ducati, KTM, and MotoStudent).

* **Supported files**: plaintext `<MaxxECUSettingsFile>` XML (`.MaxxECU-save`).
* **Unsupported files**: AES-encrypted `.maxxecu-encrypted-save` files and
  `.MaxxECU-Zip-log` ZIP archives are refused explicitly (extract the
  `.MaxxECU-save` member from a `.MaxxECU-Zip-log` archive first).
* **Status**: offline file-only (`hardware_tested = false`, no USB/CAN
  transport is opened).
* **Modules**: `guzzionboard/maxxecu_save.py`, `guzzionboard/maxxecu_save_tune.py`.
* **CLI**: `python -m guzzionboard maxxecu-save {inspect,verify,diff,build}`.
* **HTTP**: `POST /api/tools/maxxecu-save` (`inspect`, `verify`, `diff`,
  `preview`, `build`; hosted demo returns `501 demo_local_only`).

## Format & Safety Rules

* **UTF-16 declaration / UTF-8 body preservation**: MTune commonly writes
  `<?xml version="1.0" encoding="utf-16"?>` at the start of a UTF-8 no-BOM file.
  The parser inspects actual BOM/NUL byte patterns, records
  `declared_encoding_mismatch: true`, and re-encodes with the exact original
  byte encoding and BOM so MTune reads the edited file cleanly. True UTF-16
  LE/BE files (with or without BOM) are also supported and preserved.
* **Span-preserving XML edits**: rejects `DOCTYPE` / `ENTITY` and replaces only
  the inner text span of edited `<ECUSettingsItem>`, `<DynamicTableData>`, or
  `<DynamicTableAxis>` elements. `<Fileinfo>`, unknown elements, comments,
  CRLF/LF row endings, and untouched tokens stay byte-identical.
* **Read-only guards**: `<Fileinfo>` (including `ECUSerial`), non-numeric
  settings, duplicate names, settings matching `vin`, `serial`, `password`,
  `lock`, `license`, `checksum`, `crc`, `encrypt`, `immobil`, or `security`,
  and 4D multi-page `<DynamicTable>` entries (more than one `<DynamicTableData>`
  or `Z` `AxisCellCount > 1`) stay read-only.
* **Axis monotonicity**: editing a `<DynamicTableAxis>` that was strictly
  ascending or descending rejects any edit that breaks strict monotonicity.
* **No checksum observed**: plaintext `.MaxxECU-save` carries no observed
  in-file checksum (`checksum_mode="none_observed"`). Always review edited files
  in MTune via **File → Compare File** before writing to an ECU.

## CLI Examples

```bash
python -m guzzionboard maxxecu-save inspect /abs/path/tune.MaxxECU-save --kind table --text
python -m guzzionboard maxxecu-save inspect /abs/path/tune.MaxxECU-save --name "VE Table 1 data"
python -m guzzionboard maxxecu-save verify /abs/path/tune.MaxxECU-save
python -m guzzionboard maxxecu-save diff /abs/path/a.MaxxECU-save /abs/path/b.MaxxECU-save

python -m guzzionboard maxxecu-save build /abs/path/tune.MaxxECU-save \
  --edits '[{"kind":"setting","name":"Fan Ctrl Temp","value":88},{"kind":"table","name":"Fuel Crank Table data","cells":[{"row":0,"col":2,"value":260}]},{"kind":"axis","name":"Fuel Crank Table data","axis":"X","cells":[{"index":0,"value":-25}]}]' \
  --out /abs/path/tune-edited.MaxxECU-save
```

HTTP `build` requires `confirm="BUILD RESEARCH MAXXECU SAVE FILE"`,
`expected_source_sha256`, and `expected_output_sha256`, writing an exclusive
`0600` `.MaxxECU-save` copy plus JSON manifest under
`data_root()/research/maxxecu-save/`.

## Provenance & Verification

* MaxxECU MTune file formats documentation (`maxxecu.com/webhelp/mtune-file_formats.html`).
* `ClassicMiniDIY/UltraLog` (AGPL-3.0, commit `3682be8a296b1a9e2d565765d43bd82c25918ffc`;
  no code or tunes bundled) — `MaxxECUBaseMini_excerpt.MaxxECU-save` (MTune
  1.149 MINI excerpt: 95 settings, 11 `DynamicTable`s including 17×18 VE and
  13×14 Lambda; verified offline with closing `</MaxxECUSettingsFile>` tag
  appended; truncated raw excerpt is cleanly rejected).
* Note: full end-to-end verification on a complete un-truncated real
  `.MaxxECU-save` (and multi-page 4D `DynamicTable`s) has not yet been run; 4D
  tables remain read-only for that reason.
