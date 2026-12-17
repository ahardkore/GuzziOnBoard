# aRacer RC X-Series Offline Tune Editor (`.amx` / `.asx`)

Clean-room, zero-dependency offline verifier, inspector, differ, and bounded
span-preserving editor for aRacer RC X-series XML and encrypted tune files:

- **CLI:** `python -m guzzionboard aracer-amx {inspect|verify|diff|build}`
- **HTTP API (local only):** `POST /api/tools/aracer-amx` (`501 demo_local_only` in the hosted demo)
- **Status:** `flash_ready = false`, `hardware_tested = false` (offline file tool only; no USB/BLE transport).
- **Upstream provenance:** Clean-room port of container/schema/conversion semantics from
  `xeno-hf/XenoBrex@f843864702b39ea4dd553e210f6fa0714fb2a98f` (`GPL-3.0`,
  [LICENSES/XenoBrex-GPL-3.0.txt](../LICENSES/XenoBrex-GPL-3.0.txt)).
- **Nothing proprietary bundled:** No encryption keys, `ControlFile_*.xml`
  definitions, `ScaleData.xml`, firmware, or factory tunes are shipped.

## 1. Supported `MAP_Type` platforms

| Platform | `MAP_Type` | Target family | Encrypted container note |
| --- | --- | --- | --- |
| `S3` | `AMX`, `ASX` | aRacer RC Mini X / Super X | Standard PBKDF2 + AES-128-CBC |
| `X2` | `AMX2`, `ASX2` | aRacer RC Mini X2 / Super X2 | Standard PBKDF2 + AES-128-CBC |
| `CYL4` | `A4X` | aRacer RC Super X 4-Cylinder | Standard PBKDF2 + AES-128-CBC |
| `RZR` | `AZR` | aRacer RZR | Standard PBKDF2 + AES-128-CBC |
| `SXS` | `SXS` | aRacer SXS | Standard PBKDF2 + AES-128-CBC |
| `MGU_SYM` | `AMG` | aRacer SYM MGU | Standard PBKDF2 + AES-128-CBC |
| `UMA_M9` | `AM6` | UMA Racing M9 | Distinct container key; plaintext XML only |

`Table_ID` is parsed as underscore-separated decimal fields; `parts[2] & 0x7F`
gives `model_id` and `parts[2] & 0x80` sets `is_300kpa`.

## 2. Container encryption & key handling

Encrypted containers store `Base64(AES-128-CBC-PKCS7(utf8_xml))`, where the
32-byte derived key comes from `PBKDF2-HMAC-SHA1(key1, key2, 1000, 32)`
(`aes_key = dk[:16]`, `iv = dk[16:]`). Optional UTF-8 BOM and Base64 whitespace
are stripped on decrypt; PKCS#7 padding is checked in constant time; output is
written in the same container mode as the input (single-line Base64 when
encrypted).

- **CLI:** Supply keys via environment variables (`ARACER_KEY1` / `ARACER_KEY2`,
  configurable with `--key1-env` / `--key2-env`) or `--key-file` (a local JSON
  object `{"key1": "...", "key2": "..."}`). Raw keys are intentionally not
  accepted as positional CLI flags so they do not appear in process listings.
- **HTTP:** Pass optional `key1` and `key2` strings in the JSON request body on
  the local workstation server.
- **No persistence or echo:** Supplied keys are never written to responses,
  manifests, logs, or error messages.

## 3. Optional `ControlFile` and `ScaleData` definitions

Passing `--control-file` / `--scale-data` (plaintext or encrypted with the same
user-supplied keys) enables physical-unit display and validation:

- Both full (`<Tab name absid><Tinf><Ver><Model>`) and compact X2/SXS
  (`<Tab n id><D><V>`) schemas are supported.
- Scaling matches single-precision (`float32`) `gain` and `offset` arithmetic:
  `raw_to_physical_exact = (raw - float32(offset)) / float32(gain)`, clamped to
  `[min, max]` and rounded half-away-from-zero; `physical_to_raw` clamps then
  uses half-to-even rounding capped to `255` / `65535` / `4294967295`.
- Dynamic axes (`Dyna-<absid>-<name>`) truncate before the first decrease.
- `SYMGU` attachment tables (`Attachment/SYMGU` C1 offset `0`,
  `AccessoryInfo/SYMGU` C2+ offset `+2560`) are indexed and preserved.

## 4. Safety guards & edit bounds

- **XML safety:** Refuses `<!DOCTYPE`, `<!ENTITY`, `<?xml-stylesheet`, CDATA,
  nesting above 32 levels, files above the local reader limit (8 MiB), and tunes
  exceeding `4,000,000` total cells.
- **Surgical preservation:** Only edited `<Table>` inner spans (and optional
  `--last-save-time`) are rewritten; untouched tables, line endings (`CRLF`/`LF`),
  trailing commas, `IO_Config`, `CAMSHAFT`, and `SYMGU` remain verbatim.
- **Edit kinds:** `scale` (`pct` within `±25%`), `offset` (`delta` physical or
  `delta_raw` within `±10000`), and `cell` (`row`, `col`, `value` or `raw`).
- **Refused targets:** `EEPROM` tables are read-only; `scale`/`offset` are
  refused on `Option`/bitfield and 1-cell `0..1` toggle switches; O2 /
  closed-loop / EVAP / PAIR disable switches are refused; raw/physical edits
  outside `ControlFile` `[min, max]` are refused.
- **Write protection:** CLI refuses in-place overwrites; HTTP `build` writes an
  atomic `0600` file + JSON manifest under `GUZZIONBOARD_DATA_DIR/research/aracer-amx/`
  and requires `expected_source_sha256`, `expected_output_sha256`, and
  `confirm = "BUILD RESEARCH ARACER AMX FILE"`.
