# CANopen CiA 306 `.dcf` Offline Editor (Sevcon Gen4 / Zero / Curtis)

Clean-room, stdlib-only offline verifier, inspector, differ, and byte-span editor
for CANopen CiA 306 Device Configuration Files (`.dcf`).

* **Covered platforms**: Sevcon / BorgWarner Gen4 inverters (Zero Motorcycles
  S/SR/DS/DSR/FX/FXS/FXE Gen 1–2, Brammo / Victory Empulse, Tacita, Electric
  Motion, MotoStudent electric race bikes), Curtis CANopen controllers, and
  generic CiA 306 CANopen devices.
* **Status**: offline file-only (`hardware_tested = false`, no CAN or serial
  transport is opened; load edited files with Sevcon DVT or your CANopen tool).
* **Modules**: `guzzionboard/canopen_dcf.py`, `guzzionboard/canopen_dcf_tune.py`.
* **CLI**: `python -m guzzionboard canopen-dcf {inspect,verify,diff,build}`.
* **HTTP**: `POST /api/tools/canopen-dcf` (`inspect`, `verify`, `diff`, `preview`, `build`;
  hosted demo returns `501 demo_local_only`).

## Format & Safety Rules

* **Byte-span preservation**: only the value bytes on edited `ParameterValue=`
  lines change. CRLF/LF endings, UTF-8 / Latin-1 encoding (including smart
  punctuation inside `;SEVCONFIELD DESCRIPTION`), comments, untouched objects,
  hex prefix/case, and zero-pad width remain verbatim. No-op edits are
  byte-identical.
* **Two's-complement signed hex**: signed CiA 306 types (`INTEGER8/16/32/64`)
  with `0x...` `ParameterValue`s are decoded and re-encoded in two's complement
  (for example `0xfda8` = `-600` for `2870sub3`).
* **`;SEVCONFIELD` metadata**: reads top-level (pre-`SPLIT`) `OBJECT_VERSION`,
  `ACCESS_LEVEL`, `SCALING`, `UNITS`, `DESCRIPTION`, `OBJECT`, `CATEGORY`,
  `NUMBER_FORMAT`, `WRITE_IN_PREOPERATIONAL_ONLY`, and integer enum labels.
* **Read-only guards**: refuses edits to objects that are `ro`/`const`/`wo`,
  non-`VAR`, carry `ObjFlags` bit `0x1` (refuse write), use `$NODEID`
  expressions, are non-integer, are `sub0` `"Number of entries"` counts, lie in
  `0x1000..0x1018` or `0x1F80..0x1FFF`, or match `password`, `checksum`, `crc`,
  `nvm_format`, `serial number`, `login`, `access level`, `firmware`, or
  `bootloader` (including `0x5000`, `0x5501`, `0x5502`, `0x5620`).
* **Bounds**: validates against both the CiA 306 `DataType` range and declared
  `LowLimit` / `HighLimit`. Out-of-range edits are rejected; nothing is silently
  clamped.
* **No in-file checksum**: verified across real Sevcon Gen4 DVT exports where
  35 parameter edits altered only `ParameterValue=` lines. `0x5620`
  (`CONFIG_CHECKSUM`) and `0x4617sub4` (`Checksum of Data`) are read-only
  controller snapshots recomputed by the inverter on live download.

## CLI Examples

```bash
python -m guzzionboard canopen-dcf inspect /abs/path/bike.dcf --editable-only --search torque --text
python -m guzzionboard canopen-dcf inspect /abs/path/bike.dcf --id 6076
python -m guzzionboard canopen-dcf verify /abs/path/bike.dcf
python -m guzzionboard canopen-dcf diff /abs/path/race1.dcf /abs/path/race2.dcf

# Preview (no file written) — scaled or raw integer; accepts 6076, 0x6076, 2870sub3, or 2870:3
python -m guzzionboard canopen-dcf build /abs/path/bike.dcf \
  --edits '[{"id":"6076","value":150.0},{"id":"2870:3","raw":-500}]'

# Write a new copy (refuses in-place overwrite)
python -m guzzionboard canopen-dcf build /abs/path/bike.dcf \
  --edits '[{"id":"6076","value":150.0}]' \
  --out /abs/path/bike-edited.dcf \
  --manifest /abs/path/bike-edited.json
```

HTTP `build` requires `confirm="BUILD RESEARCH CANOPEN DCF FILE"`,
`expected_source_sha256`, and `expected_output_sha256`, writing an exclusive
`0600` `.dcf` copy plus JSON manifest under `data_root()/research/canopen-dcf/`.

## Provenance & Verification

* Standard: CiA 306-1 EDS/DCF specification.
* Reference: `Daxbot/node-canopen-eds` (MIT, commit `696832e0b4c24b4d1a2b9be946b91d779b8c5665`;
  see `LICENSES/node-canopen-eds-MIT.txt`; no code copied).
* Offline smoke-verified (no `.dcf` files bundled) against 6 real Sevcon Gen4
  `.dcf` files (5 × ~705 KB MotoStudent Gen4 Size 6 from `EnekoJL/DCF_app`,
  commit `dcebbb059cc2143d718a186a11132f6ca56993f7`, plus 465 KB `AC24ls.dcf`)
  and 2 generic CiA 306 `.dcf` files (`sensor.dcf`, `ElmoSimplIQ.dcf`): 8/8
  passed `verify`, byte-identical no-op, 35-change real diff, and byte-identical
  round-trip edit (7 changed bytes on `6076` + signed `2870sub3`).
