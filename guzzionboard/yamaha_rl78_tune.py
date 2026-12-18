"""Local **read-only** offline workflow helpers for Yamaha RL78/F13 slices.

Reuses the bounded symlink-safe reader from :mod:`guzzionboard.ecu_tune` and
atomic ``0600`` exclusive-write helpers from
:mod:`guzzionboard.triumph_keihin_tune`. Never opens any ECU transport and
intentionally provides **no** edit, checksum repair, or build function because
``yamaha_rl78`` is verify-only pending proof of the trailing ``0x6BFE`` word.
"""
from __future__ import annotations

import hashlib
import secrets
import time
from pathlib import Path
from typing import Any

from . import resources
from . import yamaha_rl78 as rl78
from .ecu_tune import _read_stable
from .triumph_keihin_tune import _require_abs_path, _safe_tag, _write_exclusive, _write_output

RESEARCH_SUBDIR = "yamaha-rl78"


def _research_dir() -> Path:
    out = resources.data_root() / "research" / RESEARCH_SUBDIR
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    return out


def verify_yamaha_rl78_file(path: str) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    rep = rl78.verify_slice(_read_stable(Path(abs_path)))
    rep["path"] = abs_path
    rep["writes_file"] = False
    return rep


def inspect_yamaha_rl78_file(path: str, table_name: str | None = None) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    if table_name is not None and not isinstance(table_name, str):
        raise ValueError("map must be a string or null")
    return rl78.inspect_slice(_read_stable(Path(abs_path)), abs_path, table_name=table_name)


def export_yamaha_rl78_xdf(
    path: str,
    *,
    output_path: str | None = None,
    title: str | None = None,
    install_to_user_xdfs: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Export a read-only-inspection TunerPro 1.60 ``.xdf`` for an RL78 slice."""
    abs_path = _require_abs_path(path)
    if title is not None and not isinstance(title, str):
        raise ValueError("title must be a string or null")
    if not isinstance(install_to_user_xdfs, bool):
        raise ValueError("install_to_user_xdfs must be a boolean")
    raw = _read_stable(Path(abs_path))
    parsed = rl78.parse_slice(raw)
    xml_text = rl78.export_xdf(raw, title=title)
    xml_bytes = xml_text.encode("utf-8")

    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    tag = _safe_tag(parsed.cal_id)
    if output_path is not None:
        abs_out = _require_abs_path(output_path, "output_path")
        dst = Path(abs_out)
        dst.parent.mkdir(parents=True, exist_ok=True)
        _write_output(dst, xml_bytes, force=force)
    elif install_to_user_xdfs:
        xdf_dir = resources.data_root() / "xdfs"
        xdf_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        dst = xdf_dir / f"yamaha-rl78-{tag}-{stamp}-{secrets.token_hex(4)}.xdf"
        _write_exclusive(dst, xml_bytes)
    else:
        dst = _research_dir() / f"yamaha-rl78-{tag}-{stamp}-{secrets.token_hex(4)}.xdf"
        _write_exclusive(dst, xml_bytes)

    return {
        "writes_file": True,
        "installed_to_user_xdfs": bool(install_to_user_xdfs and output_path is None),
        "read_only_export": True,
        "source_path": abs_path,
        "source_sha256": parsed.sha256,
        "cal_id": parsed.cal_id,
        "xdf_path": str(dst),
        "xdf_sha256": hashlib.sha256(xml_bytes).hexdigest(),
        "xdf_bytes": len(xml_bytes),
        "table_count_3d": parsed.n_3d,
        "table_count_2d": parsed.n_2d,
        "table_count_total": len(parsed.tables),
        "checksum_ok": bool(parsed.checksum["ok"]),
        "repairable": False,
        "flash_ready": False,
        "hardware_tested": False,
        "warnings": list(parsed.warnings),
    }
