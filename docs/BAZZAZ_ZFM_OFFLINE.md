# Bazzaz Z-Fi `.zfm1` Offline Editor (`bazzaz-zfm`)

Clean-room, Python-stdlib-only offline verifier, inspector, differ, and bounded editor for **Bazzaz Z-Fi / Z-Fi TC / Z-Fi QS** 516-byte `.zfm1` fuel trim maps (used on Honda, Yamaha, Suzuki, Kawasaki, Ducati, Triumph, BMW, Aprilia, and KTM motorcycles equipped with Bazzaz Z-Fi modules).

- **Status:** Offline only (`flash_ready = false`, `hardware_tested = false`). Never opens a USB transport.
- **CLI:** `python -m guzzionboard bazzaz-zfm {inspect|verify|diff|build}`
- **HTTP API (local only):** `POST /api/tools/bazzaz-zfm` (`501 demo_local_only` in the hosted demo)
- **Upstream reference:** `HarpPDX/zfismooth@d7964759e9d222a178585f0d699fcd9ce43be596` (`MIT`, [LICENSES/zfismooth-MIT.txt](../LICENSES/zfismooth-MIT.txt)). No `.zfm1` map files are bundled.

## Binary Layout (516 Bytes)

| Offset | Size | Description | Editability |
| --- | --- | --- | --- |
| `0x000..0x00E` | 15 B | Opaque header (observed `E4 00 ... 00` in both real samples) | Read-only (preserved verbatim) |
| `0x00F..0x1E2` | 468 B | 36 RPM rows (`500..18000` step `500`) × (`12` signed `int8` fuel trim `%` for TPS `0, 5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100` + `1` separator byte `0x00`) | Cells editable (`-100..+100%`); separators read-only |
| `0x1E3..0x1E8` | 6 B | Opaque trailer flags (observed `02 01 01 00 00 01` in both real samples) | Read-only (preserved verbatim) |
| `0x1E9..0x203` | 27 B | Space-padded printable ASCII map label (`0x20..0x7E`) | Editable (<= 27 ASCII chars) |

**No in-file checksum:** Confirmed against both independent real 516-byte `.zfm1` files in `HarpPDX/zfismooth`, which differ in 294 bytes (280 fuel cells + 14 label bytes) while `header[0:15]`, all 36 row separator bytes, and `trailer_flags[483:489]` are byte-for-byte identical.

## Validation & Safety

- Rejects any file whose size is not exactly 516 bytes, any non-zero row separator byte, any non-printable-ASCII byte in the 27-byte label, or any trim outside `-100..+100%`.
- Warns (without altering bytes) if `header[0] != 0xE4`, `trailer_flags != 02 01 01 00 00 01`, any trim exceeds `±30%`, or any edit jumps by more than `20%`.
- Reports cells whose trim deviates from the mean of their adjacent (8-neighbor) cells by more than `--outlier-threshold` (default `10%`, matching `check.py`).

## CLI Examples

```bash
python -m guzzionboard bazzaz-zfm inspect /path/to/map.zfm1 --text
python -m guzzionboard bazzaz-zfm verify /path/to/map.zfm1 --outlier-threshold 12
python -m guzzionboard bazzaz-zfm diff /path/to/a.zfm1 /path/to/b.zfm1
python -m guzzionboard bazzaz-zfm build /path/to/map.zfm1 \
  --edits '[{"rpm":6000,"tps":40,"value":3},{"label":"Pump 93 Street"}]' \
  --out /path/to/map-edited.zfm1
```

## HTTP Export Contract

`POST /api/tools/bazzaz-zfm` accepts `action` in `inspect`, `verify`, `diff`, `preview`, `build`. Confirmed `build` requires `confirm="BUILD RESEARCH BAZZAZ ZFM FILE"`, `expected_source_sha256`, and `expected_output_sha256`, writing an exclusive mode `0600` `.zfm1` file plus JSON manifest under `data_root()/research/bazzaz-zfm/`.
