# PowerTRONIC V4 `.cdat` inspection

GuzziOnBoard can inspect local calibration files offline. This ports the format
contract from the archived `tests/Patchrs/01a27122-910f-739e-a5d0-68b862fb8b68.patch`
(removed from the working tree after integration; preserved in prior git history)
from REA to Python; it does not install REA's CLI, MCP server or Evidence system.

```sh
python -m guzzionboard inspect-ecu-tune /absolute/path/map.cdat --json
python -m guzzionboard inspect-ecu-tune /absolute/path/map.cdat --component-id 10001 --json
```

The local workstation also accepts `POST /api/tools/ecu-tune` with
`{"path":"/absolute/path/map.cdat","component_id":"10001"}`. Selection is
optional. The existing API authentication and origin policy still apply. The hosted static demo cannot use this path-based API; its local file editor
uses the browser file picker instead.

Output includes artifact path, byte count and SHA-256, codec metadata, version,
component overviews (raw numeric bounds, width and count), limitations and,
when requested, one selected component with exact zero-padded cells. The digest
identifies the inspected bytes; it is not authentication or a persistent audit log.
CLI errors return status 2 on stderr; API input/read errors return HTTP 400.

## Format and validation

Bytes are XORed with the repeating ASCII key `yA7e@3r{.K1p9` (13 bytes), then
strictly decoded as UTF-8 JSON. The document has exactly `deviceConfigVersion`
(non-empty string) and `maps` (non-empty component array). Each component has:

- `componentType`: `table`, `indexTable`, or `mixedData`;
- `componentId`: unique five-ASCII-digit string;
- `midPoint`: unsigned decimal string;
- `formulaeConversion`: `X/10,XXXX.X`, `No Change`, `X*10`, `X*5`, `X/10`, or `X/1000`;
- `tableStart`: non-empty array of 1–12 ASCII digit strings, uniform width within
  a component. No fixed table dimensions or component counts are assumed.

Unknown fields, duplicate JSON keys/IDs, invalid UTF-8/JSON, mixed cell widths
and missing component selections fail closed. Files must be absolute local
regular files, at most 8 MiB; final-component symlinks are rejected and metadata
is checked across opening/reading to detect replacement or modification. Parent
directory symlinks are not prohibited. This is not an adversarial filesystem
snapshot guarantee.

`guzzionboard.ecu_tune` exports `decode_cdat_text`, `encode_cdat_bytes`,
`parse_cdat`, `validate_document`, and `inspect_ecu_tune`. The encoder is a pure
in-memory helper, not a save/edit/flash workflow. Decode/encode preserves UTF-8
text bytes (including whitespace and BOM); parsing JSON is a separate step.

## Patch review and limits

The original patch targets REA's TypeScript service/contract/MCP architecture,
which is absent here, so direct application would leave unusable integrations.
This port fixes three contract gaps: duplicate component IDs were accepted,
`cell_width` only inspected the first cell, and duplicate JSON keys were silently
accepted by parsing. Additional negative tests exercise malformed input,
Unicode digits, file limits, symlinks and replacement detection.

The original documentation incorrectly says any byte edit produces valid syntax:
XOR has no integrity check, but editing may corrupt UTF-8, JSON or the schema.
It also mixes display-scaling descriptions for `X/10,XXXX.X`. This implementation
reports raw values and conversion strings without interpreting them. Table
shapes, component meanings, bike identity and safe physical settings cannot be
inferred from this schema alone.

The patch claims validation against 21 vendor files. Those files and REA's stable
reader are not included here, so those claims are **not independently verified**.
All tests in this port are synthetic, not vendor compatibility or hardware tests.
PowerTRONIC X440 maps must not be confused with stock Harley Delphi ECU images.
No authenticity, checksum correctness, fitment, backup, ECU writes or flashing
capability is established or enabled by this tool.

## Complete local editing loop

Tools → Harley aftermarket .cdat · local tune editor (also in the Tools menu and
Help directory) opens a selected file entirely in the browser, including the
static hosted demo. No file bytes are uploaded. This is separate from the
path-based local inspection API described above.

Choose any component to edit table, axis or scalar cells. Values remain raw
zero-padded ASCII decimals; edits must preserve the imported cell width. The
column selector changes presentation only: it does not assert actual table
shape, axes, units or fuel/ignition meaning. Review and validate lists every
changed component/cell with imported and edited values. Any further edit clears
review confirmation. Restore imported values discards staged changes.

After review, confirm research-only scope and export a `-research-copy.cdat`.
The source file is never written. An unchanged export preserves the original
JSON text bytes; edited exports serialize the validated document anew. Browser
exports use a local download; desktop exports use the existing collision-safe
binary export facility (1 MiB desktop limit). Downloads are not automatically
uploaded to an ECU. The UI warns before leaving with staged edits.

Harley scope is **aftermarket .cdat tunes vendor-labelled X440/X440X**, not
Sportster, Touring, Softail, Pan America or any stock Harley Delphi ECU.
Files carry no year or fitment identifiers. Filename suffixes such as WithoutQS
are provenance labels, not a decoded quickshifter-state guarantee. Burning
remains exclusively in the vendor's R-Tune V4 USB procedure, outside this app.
