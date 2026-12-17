# ECUMaster EMU / EMU Black XML Offline Editor

Clean-room, stdlib-only offline verifier, inspector, differ, span-preserving
editor, and `.emubt` exporter for plaintext ECUMaster EMU Classic and EMU Black
XML tune files (used on custom/turbo motorcycle builds and MotoStudent engines).

* **Supported files**: `.emub` (v2 XML project), `.xml.emub3` (v3 XML export),
  and `.emubt` (single/multi-table import/export, `version="1.0"`).
* **Unsupported files**: native binary `.emub3` project files (`PK\x03\x04` ZIP
  archives containing `*.crypted` blobs) are refused explicitly. Export XML
  (`.xml.emub3`) or individual tables (`.emubt`) from EMU Black v3 instead.
* **Status**: offline file-only (`hardware_tested = false`, no USB/CAN/serial
  transport is opened).
* **Modules**: `guzzionboard/emublack_xml.py`, `guzzionboard/emublack_xml_tune.py`.
* **CLI**: `python -m guzzionboard emublack-xml {inspect,verify,diff,build,export-emubt}`.
* **HTTP**: `POST /api/tools/emublack-xml` (`inspect`, `verify`, `diff`, `preview`,
  `build`, `export-emubt`; hosted demo returns `501 demo_local_only`).

## Format & Safety Rules

* **Span-preserving XML edits**: rejects `DOCTYPE` / `ENTITY` and replaces only
  the exact `value="..."` or `data="..."` attribute slice on edited `<symbol>`
  elements. The double-quoted XML declaration (`<?xml version="1.0" encoding="UTF-8"?>`),
  attribute order, ` />` spacing, trailing space in `data="... "`, CRLF/LF,
  `<userNames>`, and `<userFunctions>` stay byte-identical.
* **Sign-magnitude uppercase hex**: table `data` uses space-separated uppercase
  hex without `0x` and leading `-` for negative values (e.g. `-1E` = `-30`,
  `15C` = `348`).
* **Negative values in `ubyte` / `u12` tables**: real EMU Black v2/v3 exports
  contain negative sign-magnitude hex tokens inside certain tables labeled
  `storage="ubyte"` or `"u12"` (such as `TPSScaleTbl`, `dwellRPMCorr`,
  `overrunFuel`, and `crankingCorrTbl`). When a table already contains negative
  cells (`signed_observed=true`) or an edit sets `"allow_signed": true`, signed
  bounds apply (`-128..127` / `-2048..2047`); otherwise unsigned bounds apply.
  No silent clamping is performed.
* **Raw integers**: EMU Black XML does not store firmware scaling factors, so
  values are reported and edited as raw integers. Table cell edits may
  optionally pass `"display"` together with an explicit caller-supplied `"scale"`
  (rounded to `round(display / scale)`).
* **Read-only guards**: `variablesChecksum`, `tablesChecksum`, `type="struct"`,
  `storage="char"`, and unknown storage types are kept read-only.
* **Checksum status**: `.emub` (v2) and `.emubt` carry no in-file checksum
  (`checksum_mode="none_in_file"`). `.xml.emub3` (v3) carries
  `variablesChecksum` and `tablesChecksum` whose 16-bit algorithm is unverified
  (`checksum_mode="unverified_external"`): edits leave both untouched and warn
  that EMU Black v3 recalculates them on import. For EMU Black v3, prefer
  `export-emubt` to import modified tables individually.

## CLI Examples

```bash
python -m guzzionboard emublack-xml inspect /abs/path/tune.emub --search rpm --text
python -m guzzionboard emublack-xml inspect /abs/path/tune.emub --symbol veTable
python -m guzzionboard emublack-xml verify /abs/path/tune.emub
python -m guzzionboard emublack-xml diff /abs/path/a.emub /abs/path/b.emub

# Preview variable and table-cell edits
python -m guzzionboard emublack-xml build /abs/path/tune.emub \
  --edits '[{"kind":"variable","name":"rpmLimit","value":7200},{"kind":"table","name":"cltBins8","cells":[{"row":0,"col":0,"value":-20}]}]'

# Export one or more edited tables as a double-quoted .emubt import file
python -m guzzionboard emublack-xml export-emubt /abs/path/tune.xml.emub3 \
  --table veTable \
  --edits '[{"kind":"table","name":"veTable","cells":[{"row":0,"col":0,"display":35.0,"scale":0.1}]}]' \
  --out /abs/path/veTable-edited.emubt
```

HTTP `build` requires `confirm="BUILD RESEARCH EMUBLACK XML FILE"`,
`expected_source_sha256`, and `expected_output_sha256`. HTTP `export-emubt`
requires `confirm="EXPORT RESEARCH EMUBLACK EMUBT FILE"`.

## Provenance & Verification

* `sbarisic/E78_14T` (Unlicense, commit `592aa9898e11b7a916560672ba517afb941df18f`;
  see `LICENSES/E78_14T-Unlicense.txt`; no tunes bundled) — 5 real v2 `.emub`
  files (`v2.166`, `v2.175`).
* `4AM365/emu-black-tuning-notes` (commit `c775f362aaa7bba6e7ff13760c7c451995a8264f`;
  format verification only, no code or tunes copied/bundled) — 4 real v3
  `.xml.emub3` files (`v3.059`), 1 `.emubt` export (`export-emubt` reproduced it
  byte-for-byte), and 1 encrypted binary `.emub3` ZIP archive (refused cleanly).
