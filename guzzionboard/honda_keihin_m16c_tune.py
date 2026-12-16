"""Local offline workflow helpers for Honda Keihin M16C/R8C (48/64/96 KiB) ``.bin`` files."""
from __future__ import annotations

import json
import os
import secrets
import time
from pathlib import Path
from typing import Any

from . import honda_keihin_m16c as m16c
from . import resources
from .ecu_tune import _read_stable
from .triumph_keihin_tune import _require_abs_path, _safe_tag, _write_exclusive, _write_output

CONFIRM_BUILD = "BUILD RESEARCH HONDA KEIHIN M16C BIN"
RESEARCH_SUBDIR = "honda-keihin-m16c"


def _research_dir() -> Path:
    out = resources.data_root() / "research" / RESEARCH_SUBDIR
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    return out


def inspect_honda_keihin_m16c(path: str, map_name: str | None = None) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    if map_name is not None and not isinstance(map_name, str):
        raise ValueError("map_name must be a string or null")
    return m16c.inspect_image(_read_stable(Path(abs_path)), abs_path, map_name=map_name)


def verify_honda_keihin_m16c(path: str) -> dict[str, Any]:
    abs_path = _require_abs_path(path)
    rep = m16c.verify_image(_read_stable(Path(abs_path)))
    return {
        "writes_file": False,
        "path": abs_path,
        "verification": rep.as_dict(),
        "flash_ready": False,
        "hardware_tested": False,
        "upstream_source": m16c.UPSTREAM_SOURCE,
    }


def preview_honda_keihin_m16c_build(
    path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    allow_checksum_repair: bool = False,
) -> tuple[dict[str, Any], bytes]:
    abs_path = _require_abs_path(path)
    res = m16c.apply_edits(
        _read_stable(Path(abs_path)),
        edits,
        expected_source_sha256=expected_source_sha256,
        allow_checksum_repair=allow_checksum_repair,
    )
    payload = res.metadata_dict()
    payload["writes_file"] = False
    payload["source_path"] = abs_path
    payload["confirm_phrase_required"] = CONFIRM_BUILD
    return payload, res.output_bytes


def write_honda_keihin_m16c_file(
    source_path: str,
    out_path: str,
    edits: list[dict[str, Any]],
    *,
    manifest_path: str | None = None,
    expected_source_sha256: str | None = None,
    allow_checksum_repair: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    abs_src = _require_abs_path(source_path)
    abs_out = _require_abs_path(out_path)
    if os.path.realpath(abs_src) == os.path.realpath(abs_out):
        raise ValueError("output path must differ from source path")
    payload, out_bytes = preview_honda_keihin_m16c_build(
        abs_src, edits,
        expected_source_sha256=expected_source_sha256,
        allow_checksum_repair=allow_checksum_repair,
    )
    _write_output(Path(abs_out), out_bytes, force=force)
    payload["writes_file"] = True
    payload["output_path"] = abs_out
    if manifest_path is not None:
        abs_man = _require_abs_path(manifest_path)
        if os.path.realpath(abs_man) in (os.path.realpath(abs_src), os.path.realpath(abs_out)):
            raise ValueError("manifest path must differ from source and output paths")
        _write_output(
            Path(abs_man),
            (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8"),
            force=force,
        )
        payload["manifest_path"] = abs_man
    return payload


def export_honda_keihin_m16c_build(
    path: str,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str,
    expected_output_sha256: str,
    confirm: str,
    allow_checksum_repair: bool = False,
    tag: str | None = None,
) -> dict[str, Any]:
    if confirm != CONFIRM_BUILD:
        raise ValueError(f"confirm must equal {CONFIRM_BUILD!r}")
    payload, out_bytes = preview_honda_keihin_m16c_build(
        path, edits,
        expected_source_sha256=expected_source_sha256,
        allow_checksum_repair=allow_checksum_repair,
    )
    if payload["output_sha256"] != expected_output_sha256.lower():
        raise ValueError(
            f"output SHA-256 mismatch: expected {expected_output_sha256}, "
            f"got {payload['output_sha256']}"
        )
    rdir = _research_dir()
    stem = (
        f"honda-keihin-m16c-{_safe_tag(tag or payload['ecu_id'])}-"
        f"{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}-{secrets.token_hex(4)}"
    )
    out_file = rdir / f"{stem}.bin"
    man_file = rdir / f"{stem}.json"
    _write_exclusive(out_file, out_bytes)
    payload["writes_file"] = True
    payload["output_path"] = str(out_file)
    payload["manifest_path"] = str(man_file)
    _write_exclusive(
        man_file, (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )
    return payload


def export_honda_keihin_m16c_xdf(
    path: str, *, output_path: str | None = None, title: str | None = None, force: bool = False
) -> dict[str, Any]:
    abs_src = _require_abs_path(path)
    raw = _read_stable(Path(abs_src))
    rep = m16c.verify_image(raw)
    xml = m16c.export_xdf(raw, title=title)
    xml_bytes = xml.encode("utf-8")
    if output_path is not None:
        abs_out = _require_abs_path(output_path)
        if os.path.realpath(abs_out) == os.path.realpath(abs_src):
            raise ValueError("XDF output path must differ from source path")
        _write_output(Path(abs_out), xml_bytes, force=force)
        dest = abs_out
    else:
        rdir = _research_dir()
        stem = f"honda-keihin-m16c-{_safe_tag(rep.ecu_id or 'm16c')}-{secrets.token_hex(4)}"
        dest_p = rdir / f"{stem}.xdf"
        _write_exclusive(dest_p, xml_bytes)
        dest = str(dest_p)
    return {
        "writes_file": True,
        "source_path": abs_src,
        "xdf_path": dest,
        "ecu_id": rep.ecu_id,
        "sw_id": rep.sw_id,
        "bytes": len(xml_bytes),
        "flash_ready": False,
        "hardware_tested": False,
    }
