# TunerStudio `.msq` Offline Editor (`tunerstudio-msq`)

Clean-room, Python-stdlib-only offline verifier, inspector, differ, and span-preserving editor for standard **TunerStudio `.msq` XML** tune files (`<msq xmlns="http://www.msefi.com/:msq">` or unnamespaced `<msq>`) used by **MicroSquirt**, **MegaSquirt** (MS1/MS2/MS3), **Speeduino**, and **rusEFI**.

- **Status:** Offline only (`flash_ready = false`, `hardware_tested = false`). Never opens serial or CAN transports.
- **CLI:** `python -m guzzionboard tunerstudio-msq {inspect|verify|diff|build}`
- **HTTP API (local only):** `POST /api/tools/tunerstudio-msq` (`501 demo_local_only` in the hosted demo)
- **Format verification:** Verified offline against `rusefi/rusefi@57e686f0e732d246455c7c465178100580d9feec` (`GPL-3.0` + `rusEFI#1-#3` off-road/non-aviation terms, `.msq` format check only) `.msq` files (including 246 KiB `ISO-8859-1` multi-page tunes) and `noisymime/speeduino@e4a5c4b40f7a9ad12e35f8fba6adf3320c6370d6` (`GPL-2.0`, `.ini` syntax cross-check only). No firmware, code, `.ini` files, or tunes are bundled.

## Format & Safety Model

1. **Encoding & span-preserving edits:** Supports `utf-8` (with optional BOM), `iso-8859-1`, `ascii`, and `cp1252` as declared in the XML prolog, re-encoding in the original byte encoding. Only modified `<constant>` element bodies are rewritten; untouched constants, `<pcVariable>` entries (including `tuneCrcPcVariable`, which TunerStudio recalculates on load/burn), `<settings>`, `<userComments>`, `<bibliography>`, and `<versionInfo>` stay byte-for-byte identical. `<!DOCTYPE`, `<!ENTITY`, `<?xml-stylesheet`, and NUL bytes are refused.
2. **Optional `.ini` parity:** Supply `--ini /path/to/firmware.ini` (or `ini_path` in HTTP) to verify `versionInfo.signature` matches the `.ini` `signature` (mismatches are refused on `build`), resolve unit variants (`C` vs `F`), and enforce `[Constants]` `[min, max]` bounds, `bits` enum labels (refusing `"INVALID"`), and `string` max lengths.
3. **Edit forms:**
   - Scalar or quoted string/enum: `{"name": "reqFuel", "value": 8.4}` (optional `"page": 0` when duplicated across pages).
   - 1D vector / 2D matrix: single cell `{"name": "veTable", "row": 2, "col": 5, "value": 72.5}` (or `"index": 3` for vectors), batch `{"name": "veTable", "cells": [[0, 0, 50.1], [0, 1, 51.0]]}`, or full `"values"` list/matrix. Row indentation, trailing row whitespace, and `digits` precision are preserved.
4. **Read-only constants (safety locked):** Engine geometry (`nCylinders`, `no_cylinders`, `cylindersCount`, `nInjectors`, `nSquirts`, `stroke`, `fourStroke`, `engineType`, `divider`, `alternate`, `oddFire*`, `firingOrder*`), trigger/ignition-mode setup (`trigger*`, `tooth*`, `spk_mode*`, `ignMode`, `injLayout`), hardware pin assignments (`pinLayout`, `*Pin`, `*Pins`, `*PinMode`), `luaScript`, CAN/serial/baud/password/immobilizer/checksum/CRC constants, and emissions-defeat toggles.
5. **Cross-field checks:** Refuses `softRevLim > hardRevLim` (and `rpmSoftLimit`/`rpmHardLimit`, `revLimSoft`/`revLimHard`, `RevLimRpm1`/`RevLimRpm2`) and refuses editing a `*Bins` axis into a non-monotonic sequence (pre-existing non-monotonic axes are reported as warnings on `verify`).

## CLI Examples

```bash
python -m guzzionboard tunerstudio-msq inspect /path/to/CurrentTune.msq --text
python -m guzzionboard tunerstudio-msq inspect /path/to/CurrentTune.msq --constant veTable
python -m guzzionboard tunerstudio-msq verify /path/to/CurrentTune.msq --ini /path/to/speeduino.ini
python -m guzzionboard tunerstudio-msq diff /path/to/before.msq /path/to/after.msq
python -m guzzionboard tunerstudio-msq build /path/to/CurrentTune.msq \
  --ini /path/to/speeduino.ini \
  --edits '[{"name":"veTable","row":0,"col":0,"value":50.1}]' \
  --out /path/to/edited.msq
```

## HTTP Export Contract

`POST /api/tools/tunerstudio-msq` accepts `action` in `inspect`, `verify`, `diff`, `preview`, `build`. Confirmed `build` requires `confirm="BUILD RESEARCH TUNERSTUDIO MSQ FILE"`, `expected_source_sha256`, and `expected_output_sha256`, writing an exclusive mode `0600` `.msq` file plus JSON manifest under `data_root()/research/tunerstudio-msq/`.
