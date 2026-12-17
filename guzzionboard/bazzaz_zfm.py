"""Clean-room offline codec and editor for Bazzaz Z-Fi ``.zfm1`` fuel maps.

Covers the fixed 516-byte Bazzaz Z-Fi / Z-Fi TC / Z-Fi QS ``.zfm1`` fuel trim
map format used across Japanese and European sportbikes and nakeds (Honda
CBR600RR/CBR1000RR, Yamaha YZF-R1/R6, Suzuki GSX-R600/750/1000/Hayabusa/SV650,
Kawasaki ZX-6R/ZX-10R/ZX-14R/Z1000, Ducati, Triumph, BMW, Aprilia, KTM).

Researched from ``HarpPDX/zfismooth`` (``MIT``, commit
``d7964759e9d222a178585f0d699fcd9ce43be596``, ``map.py`` and ``check.py``) and cross-checked offline
against both real 516-byte ``.zfm1`` samples in that repository (none bundled):

* ``0x000..0x00E`` (15 B): opaque header (preserved verbatim; observed
  ``E4 00 00 ... 00`` in both real samples).
* ``0x00F..0x1E2`` (468 B = 36 × 13 B): 36 RPM rows (``500..18000`` RPM, step
  ``500``), each containing 12 signed ``int8`` fuel trim ``%`` cells for TPS
  ``(0, 5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100)`` followed by 1 separator
  byte (``0x00`` in both real samples; preserved verbatim).
* ``0x1E3..0x1E8`` (6 B): opaque trailer flags (preserved verbatim; observed
  ``02 01 01 00 00 01`` in both real samples).
* ``0x1E9..0x203`` (27 B): space-padded printable ASCII map label.

**No in-file checksum:** both independent real ``.zfm1`` samples differ in 294
grid/label bytes while ``header[0:15]``, all 36 row separators, and
``trailer_flags[483:489]`` remain byte-for-byte identical.

Offline only (``flash_ready = false``, ``hardware_tested = false``).
"""
from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path
from typing import Any

UPSTREAM_SOURCE = (
    "HarpPDX/zfismooth@d7964759e9d222a178585f0d699fcd9ce43be596 "
    "(MIT; map.py/check.py; no .zfm1 files bundled)"
)

FILE_SIZE = 516
HEADER_SIZE = 15
EXPECTED_MAGIC_BYTE = 0xE4
RPM_AXIS: tuple[int, ...] = tuple(range(500, 18500, 500))
TPS_AXIS: tuple[int, ...] = (0, 5, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100)
N_ROWS = len(RPM_AXIS)  # 36
N_COLS = len(TPS_AXIS)  # 12
ROW_STRIDE = N_COLS + 1  # 13
GRID_OFFSET = HEADER_SIZE
GRID_SIZE = N_ROWS * ROW_STRIDE  # 468
TRAILER_FLAGS_OFFSET = GRID_OFFSET + GRID_SIZE  # 483
TRAILER_FLAGS_SIZE = 6
EXPECTED_TRAILER_FLAGS = b"\x02\x01\x01\x00\x00\x01"
LABEL_OFFSET = TRAILER_FLAGS_OFFSET + TRAILER_FLAGS_SIZE  # 489
LABEL_SIZE = 27
TRIM_MIN = -100
TRIM_MAX = 100
WARN_TRIM_ABS = 30
WARN_DELTA_ABS = 20
DEFAULT_OUTLIER_THRESHOLD = 10

_RPM_TO_ROW = {rpm: i for i, rpm in enumerate(RPM_AXIS)}
_TPS_TO_COL = {tps: i for i, tps in enumerate(TPS_AXIS)}


class BazzazZfmError(ValueError):
    """Raised when a Bazzaz ``.zfm1`` file or edit is invalid."""


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _parse_zfm(raw: bytes) -> dict[str, Any]:
    if not isinstance(raw, (bytes, bytearray)):
        raise BazzazZfmError("Z-Fi map input must be bytes")
    buf = bytes(raw)
    if len(buf) != FILE_SIZE:
        raise BazzazZfmError(f"expected {FILE_SIZE}-byte .zfm1 file, got {len(buf)} bytes")
    header = buf[:HEADER_SIZE]
    grid: list[list[int]] = []
    separators: list[int] = []
    for r in range(N_ROWS):
        base = GRID_OFFSET + r * ROW_STRIDE
        row = list(struct.unpack_from(f"<{N_COLS}b", buf, base))
        grid.append(row)
        separators.append(buf[base + N_COLS])
    trailer_flags = buf[TRAILER_FLAGS_OFFSET : TRAILER_FLAGS_OFFSET + TRAILER_FLAGS_SIZE]
    label_raw = buf[LABEL_OFFSET : LABEL_OFFSET + LABEL_SIZE]
    label_ascii_ok = all(0x20 <= b <= 0x7E for b in label_raw)
    label = label_raw.decode("ascii", errors="replace").rstrip(" ")
    return {
        "raw": buf,
        "sha256": _sha(buf),
        "header": header,
        "grid": grid,
        "separators": separators,
        "trailer_flags": trailer_flags,
        "label_raw": label_raw,
        "label_ascii_ok": label_ascii_ok,
        "label": label,
    }


def _pack_zfm(
    header: bytes,
    grid: list[list[int]],
    separators: list[int],
    trailer_flags: bytes,
    label_raw: bytes,
) -> bytes:
    out = bytearray(FILE_SIZE)
    out[:HEADER_SIZE] = header
    for r in range(N_ROWS):
        base = GRID_OFFSET + r * ROW_STRIDE
        struct.pack_into(f"<{N_COLS}b", out, base, *grid[r])
        out[base + N_COLS] = separators[r]
    out[TRAILER_FLAGS_OFFSET : TRAILER_FLAGS_OFFSET + TRAILER_FLAGS_SIZE] = trailer_flags
    out[LABEL_OFFSET : LABEL_OFFSET + LABEL_SIZE] = label_raw
    return bytes(out)


def find_outliers(
    grid: list[list[int]],
    *,
    threshold: int = DEFAULT_OUTLIER_THRESHOLD,
) -> list[dict[str, Any]]:
    """Flag cells whose fuel trim differs from adjacent-neighbor mean by > *threshold*."""
    outliers: list[dict[str, Any]] = []
    for r in range(N_ROWS):
        for c in range(N_COLS):
            nbrs = [
                grid[r + dr][c + dc]
                for dr in (-1, 0, 1)
                for dc in (-1, 0, 1)
                if (dr != 0 or dc != 0) and 0 <= r + dr < N_ROWS and 0 <= c + dc < N_COLS
            ]
            avg = sum(nbrs) / len(nbrs)
            val = grid[r][c]
            if abs(val - avg) > threshold:
                outliers.append({
                    "row": r,
                    "col": c,
                    "rpm": RPM_AXIS[r],
                    "tps": TPS_AXIS[c],
                    "value": val,
                    "neighbor_avg": round(avg, 2),
                })
    return outliers


def verify_zfm(raw: bytes, *, outlier_threshold: int = DEFAULT_OUTLIER_THRESHOLD) -> dict[str, Any]:
    """Verify fixed 516-byte layout, separator bytes, ASCII label, and value range."""
    doc = _parse_zfm(raw)
    errors: list[str] = []
    warnings: list[str] = []
    nonzero_seps = [
        (r, doc["separators"][r]) for r in range(N_ROWS) if doc["separators"][r] != 0
    ]
    if nonzero_seps:
        errors.append(f"non-zero row separator bytes at {len(nonzero_seps)} row(s): {nonzero_seps[:5]}")
    if not doc["label_ascii_ok"]:
        errors.append("27-byte label trailer contains non-printable-ASCII bytes")
    if doc["header"][0] != EXPECTED_MAGIC_BYTE:
        warnings.append(
            f"header[0]=0x{doc['header'][0]:02X} differs from observed 0x{EXPECTED_MAGIC_BYTE:02X} "
            "(preserved verbatim; only 2 upstream samples checked)"
        )
    if doc["trailer_flags"] != EXPECTED_TRAILER_FLAGS:
        warnings.append(
            f"trailer flags {doc['trailer_flags'].hex()} differ from observed "
            f"{EXPECTED_TRAILER_FLAGS.hex()} (preserved verbatim)"
        )
    flat = [v for row in doc["grid"] for v in row]
    out_of_range = [v for v in flat if v < TRIM_MIN or v > TRIM_MAX]
    if out_of_range:
        errors.append(f"{len(out_of_range)} cell(s) outside {TRIM_MIN}..{TRIM_MAX}%")
    if any(abs(v) > WARN_TRIM_ABS for v in flat):
        warnings.append(f"grid contains trims exceeding +/-{WARN_TRIM_ABS}%")
    outliers = find_outliers(doc["grid"], threshold=outlier_threshold)
    return {
        "ok": len(errors) == 0,
        "format": "bazzaz-zfm1",
        "size_bytes": FILE_SIZE,
        "sha256": doc["sha256"],
        "header_hex": doc["header"].hex(),
        "trailer_flags_hex": doc["trailer_flags"].hex(),
        "label": doc["label"],
        "rows": N_ROWS,
        "cols": N_COLS,
        "min_trim_pct": min(flat),
        "max_trim_pct": max(flat),
        "nonzero_cell_count": sum(1 for v in flat if v != 0),
        "outlier_threshold": outlier_threshold,
        "outlier_count": len(outliers),
        "checksum": {
            "present": False,
            "note": (
                "No in-file checksum (two independent real .zfm1 samples differ in 294 "
                "grid/label bytes with identical header, separators, and trailer flags)"
            ),
        },
        "errors": errors,
        "warnings": warnings,
        "hardware_tested": False,
        "flash_ready": False,
        "upstream_source": UPSTREAM_SOURCE,
    }


def inspect_zfm(
    raw: bytes,
    source_path: str | None = None,
    *,
    include_grid: bool = True,
    outlier_threshold: int = DEFAULT_OUTLIER_THRESHOLD,
) -> dict[str, Any]:
    """Read-only inspection of a Bazzaz Z-Fi ``.zfm1`` fuel map."""
    doc = _parse_zfm(raw)
    ver = verify_zfm(raw, outlier_threshold=outlier_threshold)
    out: dict[str, Any] = {
        "path": source_path,
        "identity": {
            "format": "bazzaz-zfm1",
            "label": doc["label"],
            "header_byte0": f"0x{doc['header'][0]:02X}",
        },
        "verification": ver,
        "rpm_axis": list(RPM_AXIS),
        "tps_axis": list(TPS_AXIS),
        "outliers": find_outliers(doc["grid"], threshold=outlier_threshold),
    }
    if include_grid:
        out["grid"] = [list(r) for r in doc["grid"]]
    return out


def diff_zfm(raw_a: bytes, raw_b: bytes) -> dict[str, Any]:
    """Compare two 516-byte Bazzaz Z-Fi ``.zfm1`` fuel maps."""
    a = _parse_zfm(raw_a)
    b = _parse_zfm(raw_b)
    changes: list[dict[str, Any]] = []
    for r in range(N_ROWS):
        for c in range(N_COLS):
            va, vb = a["grid"][r][c], b["grid"][r][c]
            if va != vb:
                changes.append({
                    "row": r,
                    "col": c,
                    "rpm": RPM_AXIS[r],
                    "tps": TPS_AXIS[c],
                    "before": va,
                    "after": vb,
                    "delta": vb - va,
                })
    return {
        "sha256_a": a["sha256"],
        "sha256_b": b["sha256"],
        "identical_bytes": a["raw"] == b["raw"],
        "header_equal": a["header"] == b["header"],
        "trailer_flags_equal": a["trailer_flags"] == b["trailer_flags"],
        "label_a": a["label"],
        "label_b": b["label"],
        "label_equal": a["label_raw"] == b["label_raw"],
        "cell_change_count": len(changes),
        "changes": changes,
    }


def _resolve_coord(item: dict[str, Any]) -> tuple[int, int]:
    has_rc = "row" in item or "col" in item
    has_rt = "rpm" in item or "tps" in item
    if has_rc and has_rt:
        raise BazzazZfmError("specify either (row, col) or (rpm, tps), not both")
    if has_rt:
        rpm, tps = item.get("rpm"), item.get("tps")
        if isinstance(rpm, bool) or isinstance(tps, bool) or rpm not in _RPM_TO_ROW or tps not in _TPS_TO_COL:
            raise BazzazZfmError(f"invalid (rpm, tps)=({rpm!r}, {tps!r})")
        return _RPM_TO_ROW[rpm], _TPS_TO_COL[tps]
    r, c = item.get("row"), item.get("col")
    if isinstance(r, bool) or isinstance(c, bool) or not isinstance(r, int) or not isinstance(c, int):
        raise BazzazZfmError("integer (row, col) or valid (rpm, tps) required")
    if not (0 <= r < N_ROWS and 0 <= c < N_COLS):
        raise BazzazZfmError(f"(row, col)=({r}, {c}) out of bounds {N_ROWS}x{N_COLS}")
    return r, c


def _check_trim(val: Any, ctx: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise BazzazZfmError(f"{ctx}: fuel trim must be an integer percentage")
    if not (TRIM_MIN <= val <= TRIM_MAX):
        raise BazzazZfmError(f"{ctx}: fuel trim {val}% outside {TRIM_MIN}..{TRIM_MAX}%")
    return val


def apply_zfm_edits(
    raw: bytes,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
) -> tuple[dict[str, Any], bytes]:
    """Validate and apply bounded edits to a Bazzaz ``.zfm1`` fuel map."""
    if not isinstance(edits, list):
        raise BazzazZfmError("edits must be a JSON list")
    doc = _parse_zfm(raw)
    ver = verify_zfm(raw)
    if ver["errors"]:
        raise BazzazZfmError(f"refusing invalid .zfm1 source: {ver['errors'][0]}")
    if expected_source_sha256 is not None:
        exp = expected_source_sha256.strip().lower()
        if doc["sha256"] != exp:
            raise BazzazZfmError(f"source SHA-256 mismatch: expected {exp}, got {doc['sha256']}")

    grid = [list(r) for r in doc["grid"]]
    label_raw = doc["label_raw"]
    warnings: list[str] = list(ver["warnings"])
    allowed_keys = {"row", "col", "rpm", "tps", "value", "cells", "grid", "label"}

    for idx, item in enumerate(edits):
        if not isinstance(item, dict):
            raise BazzazZfmError(f"edit[{idx}] must be an object")
        extra = set(item) - allowed_keys
        if extra:
            raise BazzazZfmError(f"edit[{idx}] has unknown fields: {sorted(extra)}")
        modes = sum(
            bool(x)
            for x in (
                "label" in item,
                "grid" in item,
                "cells" in item,
                any(k in item for k in ("row", "col", "rpm", "tps", "value")),
            )
        )
        if modes != 1:
            raise BazzazZfmError(f"edit[{idx}] must specify exactly one of: label, grid, cells, or single cell")
        if "label" in item:
            lbl = item["label"]
            if not isinstance(lbl, str):
                raise BazzazZfmError(f"edit[{idx}].label must be a string")
            if len(lbl) > LABEL_SIZE:
                raise BazzazZfmError(f"edit[{idx}].label length {len(lbl)} exceeds {LABEL_SIZE}")
            if not all(0x20 <= ord(ch) <= 0x7E for ch in lbl):
                raise BazzazZfmError(f"edit[{idx}].label must contain printable ASCII only")
            label_raw = lbl.encode("ascii").ljust(LABEL_SIZE, b" ")
        elif "grid" in item:
            g = item["grid"]
            if not isinstance(g, list) or len(g) != N_ROWS:
                raise BazzazZfmError(f"edit[{idx}].grid must have {N_ROWS} rows")
            new_grid: list[list[int]] = []
            for r, row in enumerate(g):
                if not isinstance(row, list) or len(row) != N_COLS:
                    raise BazzazZfmError(f"edit[{idx}].grid row {r} must have {N_COLS} columns")
                new_grid.append([_check_trim(v, f"grid[{r}][{c}]") for c, v in enumerate(row)])
            grid = new_grid
        elif "cells" in item:
            cells = item["cells"]
            if not isinstance(cells, list) or not cells:
                raise BazzazZfmError(f"edit[{idx}].cells must be a non-empty list")
            for ci in cells:
                if not isinstance(ci, dict) or "value" not in ci:
                    raise BazzazZfmError(f"edit[{idx}].cells entries must be objects with 'value'")
                if set(ci) - {"row", "col", "rpm", "tps", "value"}:
                    raise BazzazZfmError(f"edit[{idx}].cells entry has unknown keys")
                r, c = _resolve_coord(ci)
                grid[r][c] = _check_trim(ci["value"], f"({RPM_AXIS[r]} RPM, {TPS_AXIS[c]}% TPS)")
        else:
            if "value" not in item:
                raise BazzazZfmError(f"edit[{idx}] missing 'value'")
            r, c = _resolve_coord(item)
            grid[r][c] = _check_trim(item["value"], f"({RPM_AXIS[r]} RPM, {TPS_AXIS[c]}% TPS)")

    cell_changes: list[dict[str, Any]] = []
    for r in range(N_ROWS):
        for c in range(N_COLS):
            before, after = doc["grid"][r][c], grid[r][c]
            if before != after:
                cell_changes.append({
                    "row": r,
                    "col": c,
                    "rpm": RPM_AXIS[r],
                    "tps": TPS_AXIS[c],
                    "before": before,
                    "after": after,
                    "delta": after - before,
                })
                if abs(after - before) > WARN_DELTA_ABS:
                    warnings.append(
                        f"large trim jump at {RPM_AXIS[r]} RPM / {TPS_AXIS[c]}% TPS: "
                        f"{before:+d}% -> {after:+d}%"
                    )
                if abs(after) > WARN_TRIM_ABS:
                    warnings.append(
                        f"trim at {RPM_AXIS[r]} RPM / {TPS_AXIS[c]}% TPS ({after:+d}%) "
                        f"exceeds +/-{WARN_TRIM_ABS}%"
                    )

    out_bytes = _pack_zfm(doc["header"], grid, doc["separators"], doc["trailer_flags"], label_raw)
    new_label = label_raw.decode("ascii").rstrip(" ")
    meta = {
        "format": "bazzaz-zfm1",
        "identity": {"format": "bazzaz-zfm1", "label": new_label},
        "source_sha256": doc["sha256"],
        "output_sha256": _sha(out_bytes),
        "source_size_bytes": FILE_SIZE,
        "output_size_bytes": FILE_SIZE,
        "payload_identical_to_source": out_bytes == doc["raw"],
        "label_before": doc["label"],
        "label_after": new_label,
        "label_changed": label_raw != doc["label_raw"],
        "cell_change_count": len(cell_changes),
        "changes": cell_changes,
        "outlier_count": len(find_outliers(grid)),
        "warnings": list(dict.fromkeys(warnings)),
        "writes_file": False,
        "hardware_tested": False,
        "flash_ready": False,
        "upstream_source": UPSTREAM_SOURCE,
    }
    return meta, out_bytes


def format_inspect_text(report: dict[str, Any]) -> str:
    """Render a compact human-readable summary of :func:`inspect_zfm`."""
    ver = report["verification"]
    lines = [
        f"Bazzaz Z-Fi .zfm1: {ver['label']!r} ({ver['size_bytes']} B, "
        f"{ver['rows']}x{ver['cols']}, trim {ver['min_trim_pct']:+d}..{ver['max_trim_pct']:+d}%, "
        f"ok={ver['ok']})",
        f"SHA-256: {ver['sha256']}",
        f"Header:  {ver['header_hex']}  Trailer: {ver['trailer_flags_hex']}  "
        f"Outliers(>{ver['outlier_threshold']}): {ver['outlier_count']}",
    ]
    for w in ver.get("warnings", []):
        lines.append(f"WARN:    {w}")
    for e in ver.get("errors", []):
        lines.append(f"ERROR:   {e}")
    return "\n".join(lines)


def load_edits_arg(raw_arg: str) -> list[dict[str, Any]]:
    """Parse ``--edits`` CLI argument (JSON file path or inline JSON list)."""
    p = Path(raw_arg)
    text = p.read_text(encoding="utf-8") if p.is_file() else raw_arg
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise BazzazZfmError(f"invalid --edits JSON: {exc}") from exc
    if not isinstance(data, list):
        raise BazzazZfmError("--edits must decode to a JSON list")
    return data
