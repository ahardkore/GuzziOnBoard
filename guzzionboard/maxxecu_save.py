"""Clean-room, stdlib-only offline codec for MaxxECU MTune ``.MaxxECU-save`` files.

Supports plaintext XML calibration files (``<MaxxECUSettingsFile>``) saved by
MaxxECU MTune (MINI, STREET, SPORT, RACE, PRO — used on custom/turbo motorcycle
builds such as Hayabusa, ZX-14R, S1000RR, R1, GSX-R, Ducati, KTM, and MotoStudent).

Design & safety invariants:
* **UTF-16 declaration / UTF-8 body preservation**: MTune frequently writes
  ``<?xml version="1.0" encoding="utf-16"?>`` at the top of a UTF-8 no-BOM
  file. This module detects actual byte encoding from BOM/NUL patterns, records
  ``declared_encoding_mismatch``, and re-encodes using the exact original byte
  encoding and BOM so MTune loads the edited file unchanged.
* **Span-preserving XML editing**: reuses :func:`aracer_amx._parse_xml_spans`
  (rejecting ``DOCTYPE`` / ``ENTITY``) and replaces only the inner text span of
  edited ``<ECUSettingsItem>``, ``<DynamicTableData>``, or
  ``<DynamicTableAxis>`` elements. Untouched elements, unknown tags, comments,
  ``<Fileinfo>``, CRLF/LF endings, and the XML declaration stay byte-identical.
* **Encrypted & archive refusal**: AES-encrypted ``.maxxecu-encrypted-save``
  files and ``.MaxxECU-Zip-log`` ZIP archives are refused explicitly.
* **Read-only guards**: ``<Fileinfo>`` (including ``ECUSerial``), non-numeric
  settings, duplicate names, identity/security/checksum settings (VIN, serial,
  password, lock, license, checksum, CRC, immobilizer), and 4D multi-page
  ``<DynamicTable>`` entries (more than one ``<DynamicTableData>`` or
  ``Z`` ``AxisCellCount > 1``) remain read-only.
* **No checksum observed**: plaintext ``.MaxxECU-save`` files carry no observed
  in-file checksum; always inspect generated copies in MTune via
  **File -> Compare File** before writing to an ECU.
* **Offline only**: never opens a USB/CAN transport (``hardware_tested = False``).

References (no code or tunes bundled):
* Official MaxxECU MTune file formats documentation (``maxxecu.com/webhelp``).
* ``ClassicMiniDIY/UltraLog`` (AGPL-3.0, commit ``3682be8a296b1a9e2d565765d43bd82c25918ffc``)
  — ``MaxxECUBaseMini_excerpt.MaxxECU-save`` (MTune 1.149 MINI excerpt; verified
  offline with closing ``</MaxxECUSettingsFile>`` tag appended, plus synthetic
  full-file tests).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .aracer_amx import AracerAmxError, _parse_xml_spans

FORMAT_ID = "maxxecu-mtune-save"
MAX_SAVE_BYTES = 8 * 1024 * 1024

_DECL_ENC_RE = re.compile(r"""<\?xml[^>]*encoding\s*=\s*["']([^"']+)["']""", re.IGNORECASE)
_NUM_RE = re.compile(r"^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?$")
_INT_RE = re.compile(r"^[+-]?\d+$")
_RO_SETTING_TOKENS = (
    "vin",
    "serial",
    "password",
    "lock",
    "license",
    "checksum",
    "crc",
    "encrypt",
    "immobil",
    "security",
)


class MaxxEcuSaveError(ValueError):
    """Raised when a ``.MaxxECU-save`` file or edit request is invalid."""


@dataclass
class MaxxSetting:
    name: str
    kind: str  # "scalar" | "vector" | "text"
    raw_text: str
    tokens: list[str]
    values: list[float] | None
    span: tuple[int, int]
    editable: bool
    readonly_reason: str | None = None

    def to_summary(self, *, include_values: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {
            "name": self.name,
            "kind": self.kind,
            "length": len(self.tokens),
            "editable": self.editable,
        }
        if self.kind == "scalar" and self.values is not None:
            out["value"] = int(self.values[0]) if _INT_RE.fullmatch(self.tokens[0]) else self.values[0]
        elif self.kind == "text":
            out["value"] = self.raw_text
        elif include_values and self.values is not None:
            out["values"] = [
                int(v) if _INT_RE.fullmatch(t) else v for t, v in zip(self.tokens, self.values)
            ]
        if self.readonly_reason is not None:
            out["readonly_reason"] = self.readonly_reason
        return out


@dataclass
class MaxxAxis:
    axis: str  # "X" | "Y" | "Z"
    cell_count: int
    data_source: str | None
    step_mode: str | None
    tokens: list[str]
    values: list[float] | None
    span: tuple[int, int]
    editable: bool
    readonly_reason: str | None = None


@dataclass
class MaxxTable:
    name: str
    x_size: int
    y_size: int
    page_count: int
    axes: dict[str, MaxxAxis] = field(default_factory=dict)
    tokens: list[list[str]] = field(default_factory=list)
    values: list[list[float]] = field(default_factory=list)
    row_sep: str = "\n"
    data_span: tuple[int, int] | None = None
    editable: bool = False
    readonly_reason: str | None = None

    def to_summary(self, *, include_values: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {
            "name": self.name,
            "x_size": self.x_size,
            "y_size": self.y_size,
            "page_count": self.page_count,
            "editable": self.editable,
            "axes": {
                k: {
                    "cell_count": ax.cell_count,
                    "data_source": ax.data_source,
                    "step_mode": ax.step_mode,
                    "editable": ax.editable,
                    **({"values": [int(v) if _INT_RE.fullmatch(t) else v for t, v in zip(ax.tokens, ax.values)]} if include_values and ax.values is not None else {}),
                }
                for k, ax in sorted(self.axes.items())
            },
        }
        if self.readonly_reason is not None:
            out["readonly_reason"] = self.readonly_reason
        if include_values and self.values:
            out["rows"] = [
                [int(v) if _INT_RE.fullmatch(t) else v for t, v in zip(rt, rv)]
                for rt, rv in zip(self.tokens, self.values)
            ]
        return out


@dataclass
class ParsedMaxxEcu:
    raw: bytes
    sha256: str
    actual_encoding: str
    bom: bytes
    declared_encoding: str | None
    declared_encoding_mismatch: bool
    src: str
    file_info: dict[str, str]
    settings: list[MaxxSetting]
    settings_by_name: dict[str, MaxxSetting]
    tables: list[MaxxTable]
    tables_by_name: dict[str, MaxxTable]
    errors: list[str]
    warnings: list[str]


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _detect_and_decode(data: bytes) -> tuple[str, str, bytes]:
    if data.startswith(b"\xff\xfe"):
        return data[2:].decode("utf-16-le"), "utf-16-le", b"\xff\xfe"
    if data.startswith(b"\xfe\xff"):
        return data[2:].decode("utf-16-be"), "utf-16-be", b"\xfe\xff"
    if data.startswith(b"\xef\xbb\xbf"):
        return data[3:].decode("utf-8"), "utf-8", b"\xef\xbb\xbf"
    if data.startswith(b"<\x00?\x00") or data.startswith(b"<\x00M\x00"):
        return data.decode("utf-16-le"), "utf-16-le", b""
    if data.startswith(b"\x00<\x00?") or data.startswith(b"\x00<\x00M"):
        return data.decode("utf-16-be"), "utf-16-be", b""
    if b"\x00" in data:
        raise MaxxEcuSaveError(
            "binary/encrypted file with NUL bytes; only plaintext .MaxxECU-save XML is supported "
            "(encrypted .maxxecu-encrypted-save is not)"
        )
    try:
        return data.decode("utf-8"), "utf-8", b""
    except UnicodeDecodeError as exc:
        raise MaxxEcuSaveError(
            "unreadable or encrypted file; only plaintext .MaxxECU-save XML is supported"
        ) from exc


def _format_num(value: int | float, orig_token: str) -> str:
    if isinstance(value, int) and not isinstance(value, bool):
        return str(value)
    fval = float(value)
    if _INT_RE.fullmatch(orig_token) and fval.is_integer():
        return str(int(fval))
    if fval == 0.0:
        return "0"
    if fval.is_integer() and abs(fval) < 1e12:
        return str(int(fval))
    text = f"{fval:.6f}".rstrip("0").rstrip(".")
    return "0" if text in ("", "-0") else text


def _parse_num_list(text: str) -> tuple[list[str], list[float] | None]:
    stripped = text.strip()
    if not stripped:
        return [], None
    toks = [t.strip() for t in stripped.split(",")]
    vals: list[float] = []
    for t in toks:
        if not _NUM_RE.fullmatch(t):
            return toks, None
        fv = float(t)
        if not math.isfinite(fv):
            return toks, None
        vals.append(fv)
    return toks, vals


def _monotonic_dir(vals: list[float]) -> int:
    if len(vals) < 2:
        return 0
    if all(b > a for a, b in zip(vals, vals[1:])):
        return 1
    if all(b < a for a, b in zip(vals, vals[1:])):
        return -1
    return 0


def parse_maxxecu_save(raw: bytes) -> ParsedMaxxEcu:
    """Parse a plaintext MaxxECU ``.MaxxECU-save`` XML file."""
    if not isinstance(raw, (bytes, bytearray)):
        raise MaxxEcuSaveError("input must be bytes")
    data = bytes(raw)
    if not data:
        raise MaxxEcuSaveError("MaxxECU save file is empty")
    if len(data) > MAX_SAVE_BYTES:
        raise MaxxEcuSaveError(f"MaxxECU save file exceeds {MAX_SAVE_BYTES} byte limit")
    if data[:4] in (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"):
        raise MaxxEcuSaveError(
            "ZIP archive detected (likely .MaxxECU-Zip-log); extract the .MaxxECU-save XML file first"
        )

    try:
        src, actual_enc, bom = _detect_and_decode(data)
    except UnicodeDecodeError as exc:
        raise MaxxEcuSaveError(f"unable to decode XML bytes: {exc}") from exc

    m_decl = _DECL_ENC_RE.search(src[:256])
    declared_enc = m_decl.group(1) if m_decl else None
    mismatch = bool(declared_enc and declared_enc.lower().startswith("utf-16") and actual_enc == "utf-8")

    try:
        root = _parse_xml_spans(src)
    except AracerAmxError as exc:
        raise MaxxEcuSaveError(str(exc)) from exc

    if root.name != "MaxxECUSettingsFile":
        raise MaxxEcuSaveError(f"expected root <MaxxECUSettingsFile>, got <{root.name}>")

    errors: list[str] = []
    warnings: list[str] = []
    if mismatch:
        warnings.append(
            f"XML declares encoding={declared_enc!r} but payload bytes are UTF-8 (standard MTune quirk); "
            "both are preserved verbatim on write"
        )

    file_info: dict[str, str] = {}
    fi = root.child("Fileinfo")
    if fi is not None:
        for ch in fi.children:
            file_info[ch.name] = ch.inner_text(src).strip()

    settings: list[MaxxSetting] = []
    settings_by_name: dict[str, MaxxSetting] = {}
    dup_settings: set[str] = set()
    tables: list[MaxxTable] = []
    tables_by_name: dict[str, MaxxTable] = {}
    dup_tables: set[str] = set()

    for ch in root.children:
        if ch.name == "ECUSettingsItem" and "name" in ch.attrs:
            name = ch.attrs["name"]
            raw_text = ch.inner_text(src)
            toks, vals = _parse_num_list(raw_text)
            if vals is None:
                kind = "text"
                editable = False
                reason: str | None = "non-numeric setting is read-only"
            else:
                kind = "scalar" if len(vals) == 1 else "vector"
                nl = name.lower()
                hit = next((t for t in _RO_SETTING_TOKENS if t in nl), None)
                if hit is not None:
                    editable = False
                    reason = f"protected setting matching {hit!r}"
                else:
                    editable = True
                    reason = None
            ms = MaxxSetting(name, kind, raw_text, toks, vals, (ch.inner_start, ch.inner_end), editable, reason)
            settings.append(ms)
            if name in settings_by_name:
                dup_settings.add(name)
            else:
                settings_by_name[name] = ms

        elif ch.name == "DynamicTable" and "name" in ch.attrs:
            name = ch.attrs["name"]
            axes: dict[str, MaxxAxis] = {}
            data_nodes = []
            for sub in ch.children:
                if sub.name == "DynamicTableAxis" and "name" in sub.attrs:
                    ax_name = sub.attrs["name"]
                    cnt_s = sub.attrs.get("AxisCellCount", "0")
                    cnt = int(cnt_s, 10) if _INT_RE.fullmatch(cnt_s) else 0
                    atoks, avals = _parse_num_list(sub.inner_text(src))
                    ax_ok = cnt > 0 and avals is not None and len(avals) == cnt
                    ax_reason = None if ax_ok else f"axis {ax_name} expected {cnt} numeric cells"
                    axes[ax_name] = MaxxAxis(
                        axis=ax_name,
                        cell_count=cnt,
                        data_source=sub.attrs.get("AxisDataSource"),
                        step_mode=sub.attrs.get("StepMode"),
                        tokens=atoks,
                        values=avals,
                        span=(sub.inner_start, sub.inner_end),
                        editable=ax_ok,
                        readonly_reason=ax_reason,
                    )
                elif sub.name == "DynamicTableData":
                    data_nodes.append(sub)

            z_ax = axes.get("Z")
            z_count = z_ax.cell_count if z_ax is not None else 1
            x_size = 0
            y_size = 0
            t_tokens: list[list[str]] = []
            t_vals: list[list[float]] = []
            row_sep = "\n"
            d_span: tuple[int, int] | None = None
            editable = False
            reason = None

            if not data_nodes:
                reason = "missing DynamicTableData element"
                errors.append(f"table {name!r}: {reason}")
            elif len(data_nodes) > 1 or z_count > 1:
                dn0 = data_nodes[0]
                x_size = int(dn0.attrs.get("XSize", "0")) if _INT_RE.fullmatch(dn0.attrs.get("XSize", "")) else 0
                y_size = int(dn0.attrs.get("YSize", "0")) if _INT_RE.fullmatch(dn0.attrs.get("YSize", "")) else 0
                reason = f"4D multi-page DynamicTable ({len(data_nodes)} pages, Z={z_count}) is read-only"
            else:
                dn = data_nodes[0]
                xs, ys = dn.attrs.get("XSize", ""), dn.attrs.get("YSize", "")
                if not (_INT_RE.fullmatch(xs) and _INT_RE.fullmatch(ys)):
                    reason = f"invalid XSize/YSize ({xs!r}x{ys!r})"
                    errors.append(f"table {name!r}: {reason}")
                else:
                    x_size, y_size = int(xs, 10), int(ys, 10)
                    body = dn.inner_text(src)
                    row_sep = "\r\n" if "\r\n" in body else "\n"
                    raw_rows = [ln for ln in body.replace("\r\n", "\n").split("\n") if ln.strip() != ""]
                    if x_size <= 0 or y_size <= 0 or len(raw_rows) != y_size:
                        reason = f"expected {y_size} rows, got {len(raw_rows)}"
                        errors.append(f"table {name!r}: {reason}")
                    else:
                        bad_row = False
                        for r_i, r_txt in enumerate(raw_rows):
                            rt, rv = _parse_num_list(r_txt)
                            if rv is None or len(rv) != x_size:
                                reason = f"row {r_i} expected {x_size} numeric values"
                                errors.append(f"table {name!r}: {reason}")
                                bad_row = True
                                break
                            t_tokens.append(rt)
                            t_vals.append(rv)
                        if not bad_row:
                            d_span = (dn.inner_start, dn.inner_end)
                            editable = True

            mt = MaxxTable(
                name=name,
                x_size=x_size,
                y_size=y_size,
                page_count=len(data_nodes),
                axes=axes,
                tokens=t_tokens,
                values=t_vals,
                row_sep=row_sep,
                data_span=d_span,
                editable=editable,
                readonly_reason=reason,
            )
            tables.append(mt)
            if name in tables_by_name:
                dup_tables.add(name)
            else:
                tables_by_name[name] = mt

    for dup_name in sorted(dup_settings):
        warnings.append(f"duplicate ECUSettingsItem {dup_name!r}; kept read-only to avoid ambiguous edit")
        for s in settings:
            if s.name == dup_name:
                s.editable = False
                s.readonly_reason = "duplicate setting name"
    for dup_name in sorted(dup_tables):
        warnings.append(f"duplicate DynamicTable {dup_name!r}; kept read-only to avoid ambiguous edit")
        for t in tables:
            if t.name == dup_name:
                t.editable = False
                t.readonly_reason = "duplicate table name"

    warnings.append(
        "no in-file checksum observed in plaintext .MaxxECU-save; inspect edited copies in MTune "
        "via File -> Compare File before writing to an ECU"
    )

    return ParsedMaxxEcu(
        raw=data,
        sha256=_sha256(data),
        actual_encoding=actual_enc,
        bom=bom,
        declared_encoding=declared_enc,
        declared_encoding_mismatch=mismatch,
        src=src,
        file_info=file_info,
        settings=settings,
        settings_by_name=settings_by_name,
        tables=tables,
        tables_by_name=tables_by_name,
        errors=errors,
        warnings=warnings,
    )


def inspect_maxxecu_save(
    raw: bytes,
    path_label: str = "<memory>",
    *,
    name: str | None = None,
    kind: str | None = None,
    search: str | None = None,
) -> dict[str, Any]:
    """Read-only inspection of a ``.MaxxECU-save`` file."""
    doc = parse_maxxecu_save(raw)
    sel_s = list(doc.settings)
    sel_t = list(doc.tables)
    include_vals = False

    if name is not None:
        include_vals = True
        sel_s = [s for s in doc.settings if s.name == name]
        sel_t = [t for t in doc.tables if t.name == name]
        if not sel_s and not sel_t:
            raise MaxxEcuSaveError(f"item {name!r} not found")
    else:
        if kind == "setting":
            sel_t = []
        elif kind == "table":
            sel_s = []
        if search is not None:
            needle = search.strip().lower()
            sel_s = [s for s in sel_s if needle in s.name.lower()]
            sel_t = [t for t in sel_t if needle in t.name.lower()]

    return {
        "format": FORMAT_ID,
        "path": path_label,
        "size_bytes": len(doc.raw),
        "sha256": doc.sha256,
        "actual_encoding": doc.actual_encoding,
        "declared_encoding": doc.declared_encoding,
        "declared_encoding_mismatch": doc.declared_encoding_mismatch,
        "checksum_mode": "none_observed",
        "hardware_tested": False,
        "file_info": dict(doc.file_info),
        "counts": {
            "settings": len(doc.settings),
            "settings_editable": sum(1 for s in doc.settings if s.editable),
            "tables": len(doc.tables),
            "tables_editable": sum(1 for t in doc.tables if t.editable),
        },
        "ok": not doc.errors,
        "errors": list(doc.errors),
        "warnings": list(doc.warnings),
        "settings": [s.to_summary(include_values=include_vals) for s in sel_s],
        "tables": [t.to_summary(include_values=include_vals) for t in sel_t],
    }


def verify_maxxecu_save(raw: bytes) -> dict[str, Any]:
    """Verify XML structure, encoding, and ``DynamicTable`` dimensions."""
    doc = parse_maxxecu_save(raw)
    return {
        "format": FORMAT_ID,
        "size_bytes": len(doc.raw),
        "sha256": doc.sha256,
        "actual_encoding": doc.actual_encoding,
        "declared_encoding": doc.declared_encoding,
        "declared_encoding_mismatch": doc.declared_encoding_mismatch,
        "checksum_mode": "none_observed",
        "hardware_tested": False,
        "ecu_hw_type": doc.file_info.get("EcuHWType"),
        "software_version": doc.file_info.get("Softwareversion"),
        "settings": len(doc.settings),
        "tables": len(doc.tables),
        "ok": not doc.errors,
        "errors": list(doc.errors),
        "warnings": list(doc.warnings),
    }


def diff_maxxecu_save(raw_a: bytes, raw_b: bytes) -> dict[str, Any]:
    """Compare settings and dynamic tables across two ``.MaxxECU-save`` files."""
    a = parse_maxxecu_save(raw_a)
    b = parse_maxxecu_save(raw_b)
    s_changes = []
    for n in sorted(set(a.settings_by_name) & set(b.settings_by_name)):
        sa, sb = a.settings_by_name[n], b.settings_by_name[n]
        if sa.raw_text != sb.raw_text:
            s_changes.append({"name": n, "kind": sa.kind, "before": sa.raw_text, "after": sb.raw_text})
    t_changes = []
    for n in sorted(set(a.tables_by_name) & set(b.tables_by_name)):
        ta, tb = a.tables_by_name[n], b.tables_by_name[n]
        if ta.tokens != tb.tokens or (ta.x_size, ta.y_size) != (tb.x_size, tb.y_size):
            changed = 0
            if (ta.x_size, ta.y_size) == (tb.x_size, tb.y_size) and ta.values and tb.values:
                for ra, rb in zip(ta.values, tb.values):
                    changed += sum(1 for xa, xb in zip(ra, rb) if xa != xb)
            t_changes.append({
                "name": n,
                "shape_a": [ta.y_size, ta.x_size],
                "shape_b": [tb.y_size, tb.x_size],
                "changed_cells": changed,
            })
    return {
        "format": FORMAT_ID,
        "identical_bytes": a.sha256 == b.sha256,
        "sha256_a": a.sha256,
        "sha256_b": b.sha256,
        "settings_only_in_a": sorted(set(a.settings_by_name) - set(b.settings_by_name)),
        "settings_only_in_b": sorted(set(b.settings_by_name) - set(a.settings_by_name)),
        "tables_only_in_a": sorted(set(a.tables_by_name) - set(b.tables_by_name)),
        "tables_only_in_b": sorted(set(b.tables_by_name) - set(a.tables_by_name)),
        "setting_changes_count": len(s_changes),
        "table_changes_count": len(t_changes),
        "setting_changes": s_changes,
        "table_changes": t_changes,
    }


def _check_finite(v: Any, label: str) -> float:
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise MaxxEcuSaveError(f"{label} must be a finite number")
    return float(v)


def _apply_1d_edit(
    tokens: list[str],
    values: list[float],
    edit: dict[str, Any],
    label: str,
) -> tuple[list[str], list[float]]:
    has_cells = "cells" in edit
    has_vals = "values" in edit
    if has_cells == has_vals:
        raise MaxxEcuSaveError(f"{label} requires exactly one of 'cells' or 'values'")
    nt = list(tokens)
    nv = list(values)
    if has_cells:
        cells = edit["cells"]
        if not isinstance(cells, list) or not cells:
            raise MaxxEcuSaveError(f"{label} 'cells' must be a non-empty list")
        seen: set[int] = set()
        for ci, c in enumerate(cells):
            if not isinstance(c, dict) or "index" not in c or "value" not in c:
                raise MaxxEcuSaveError(f"{label}.cells[{ci}] requires 'index' and 'value'")
            pos = c["index"]
            if isinstance(pos, bool) or not isinstance(pos, int) or not (0 <= pos < len(nv)):
                raise MaxxEcuSaveError(f"{label}.cells[{ci}] index out of range")
            if pos in seen:
                raise MaxxEcuSaveError(f"{label} duplicate index {pos}")
            seen.add(pos)
            fv = _check_finite(c["value"], f"{label}.cells[{ci}].value")
            if fv != nv[pos]:
                nv[pos] = fv
                nt[pos] = _format_num(c["value"], nt[pos])
    else:
        vals = edit["values"]
        if not isinstance(vals, list) or len(vals) != len(nv):
            raise MaxxEcuSaveError(f"{label} 'values' must have length {len(nv)}")
        for pos, x in enumerate(vals):
            fv = _check_finite(x, f"{label}.values[{pos}]")
            if fv != nv[pos]:
                nv[pos] = fv
                nt[pos] = _format_num(x, nt[pos])
    return nt, nv


def apply_maxxecu_save_edits(
    raw: bytes,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
) -> tuple[dict[str, Any], bytes]:
    """Apply bounded, span-preserving edits to settings, dynamic tables, and axes."""
    doc = parse_maxxecu_save(raw)
    if expected_source_sha256 is not None:
        exp = expected_source_sha256.strip().lower()
        if doc.sha256 != exp:
            raise MaxxEcuSaveError(f"source SHA-256 mismatch: expected {exp}, got {doc.sha256}")
    if doc.errors:
        raise MaxxEcuSaveError(f"refusing to edit file with parse errors: {doc.errors[0]}")
    if not isinstance(edits, list):
        raise MaxxEcuSaveError("edits must be a JSON list")

    replacements: list[tuple[int, int, str]] = []
    seen_targets: set[tuple[str, ...]] = set()
    changes: list[dict[str, Any]] = []

    for idx, edit in enumerate(edits):
        if not isinstance(edit, dict):
            raise MaxxEcuSaveError(f"edit[{idx}] must be an object")
        kind = edit.get("kind")
        name = edit.get("name")
        if kind not in ("setting", "table", "axis") or not isinstance(name, str) or not name:
            raise MaxxEcuSaveError(f"edit[{idx}] requires kind ('setting'|'table'|'axis') and non-empty name")

        if kind == "setting":
            if ("setting", name) in seen_targets:
                raise MaxxEcuSaveError(f"duplicate edit for setting {name!r}")
            seen_targets.add(("setting", name))
            if name not in doc.settings_by_name:
                raise MaxxEcuSaveError(f"setting {name!r} not found")
            st = doc.settings_by_name[name]
            if not st.editable or st.values is None:
                raise MaxxEcuSaveError(f"setting {name!r} is read-only: {st.readonly_reason}")
            if st.kind == "scalar":
                if set(edit) != {"kind", "name", "value"}:
                    raise MaxxEcuSaveError(f"edit[{idx}] scalar setting requires exactly kind, name, value")
                fv = _check_finite(edit["value"], f"edit[{idx}].value")
                if fv != st.values[0]:
                    new_text = _format_num(edit["value"], st.tokens[0])
                    replacements.append((st.span[0], st.span[1], new_text))
                    changes.append({"kind": "setting", "name": name, "before": st.raw_text, "after": new_text})
            else:
                extra = set(edit) - {"kind", "name", "cells", "values"}
                if extra:
                    raise MaxxEcuSaveError(f"edit[{idx}] unknown vector setting fields: {sorted(extra)}")
                nt, nv = _apply_1d_edit(st.tokens, st.values, edit, f"edit[{idx}]")
                if nt != st.tokens:
                    new_text = ",".join(nt)
                    replacements.append((st.span[0], st.span[1], new_text))
                    changes.append({
                        "kind": "setting",
                        "name": name,
                        "changed_cells": sum(1 for a, b in zip(st.values, nv) if a != b),
                    })

        elif kind == "axis":
            ax_key = edit.get("axis")
            if ax_key not in ("X", "Y", "Z"):
                raise MaxxEcuSaveError(f"edit[{idx}] axis must be 'X', 'Y', or 'Z'")
            if ("axis", name, ax_key) in seen_targets:
                raise MaxxEcuSaveError(f"duplicate edit for axis {name!r}.{ax_key}")
            seen_targets.add(("axis", name, ax_key))
            if name not in doc.tables_by_name:
                raise MaxxEcuSaveError(f"table {name!r} not found")
            tbl = doc.tables_by_name[name]
            if tbl.readonly_reason == "duplicate table name":
                raise MaxxEcuSaveError(f"table {name!r} is read-only: duplicate table name")
            if ax_key not in tbl.axes:
                raise MaxxEcuSaveError(f"table {name!r} has no {ax_key} axis")
            ax = tbl.axes[ax_key]
            if not ax.editable or ax.values is None:
                raise MaxxEcuSaveError(f"axis {name!r}.{ax_key} is read-only: {ax.readonly_reason}")
            extra = set(edit) - {"kind", "name", "axis", "cells", "values"}
            if extra:
                raise MaxxEcuSaveError(f"edit[{idx}] unknown axis edit fields: {sorted(extra)}")
            nt, nv = _apply_1d_edit(ax.tokens, ax.values, edit, f"edit[{idx}]")
            orig_dir = _monotonic_dir(ax.values)
            if orig_dir != 0 and _monotonic_dir(nv) != orig_dir:
                raise MaxxEcuSaveError(f"axis {name!r}.{ax_key}: edit breaks strict monotonicity")
            if nt != ax.tokens:
                replacements.append((ax.span[0], ax.span[1], ",".join(nt)))
                changes.append({
                    "kind": "axis",
                    "name": name,
                    "axis": ax_key,
                    "changed_cells": sum(1 for a, b in zip(ax.values, nv) if a != b),
                })

        else:  # table
            if ("table", name) in seen_targets:
                raise MaxxEcuSaveError(f"duplicate edit for table {name!r}")
            seen_targets.add(("table", name))
            if name not in doc.tables_by_name:
                raise MaxxEcuSaveError(f"table {name!r} not found")
            tbl = doc.tables_by_name[name]
            if not tbl.editable or tbl.data_span is None:
                raise MaxxEcuSaveError(f"table {name!r} is read-only: {tbl.readonly_reason}")
            extra = set(edit) - {"kind", "name", "cells", "values"}
            if extra:
                raise MaxxEcuSaveError(f"edit[{idx}] unknown table edit fields: {sorted(extra)}")
            has_cells = "cells" in edit
            has_vals = "values" in edit
            if has_cells == has_vals:
                raise MaxxEcuSaveError(f"edit[{idx}] requires exactly one of 'cells' or 'values'")
            nt_rows = [list(r) for r in tbl.tokens]
            nv_rows = [list(r) for r in tbl.values]
            if has_cells:
                cells = edit["cells"]
                if not isinstance(cells, list) or not cells:
                    raise MaxxEcuSaveError(f"edit[{idx}] 'cells' must be a non-empty list")
                seen_rc: set[tuple[int, int]] = set()
                for ci, c in enumerate(cells):
                    if not isinstance(c, dict) or "row" not in c or "col" not in c or "value" not in c:
                        raise MaxxEcuSaveError(f"edit[{idx}].cells[{ci}] requires 'row', 'col', 'value'")
                    r, col = c["row"], c["col"]
                    if isinstance(r, bool) or isinstance(col, bool) or not isinstance(r, int) or not isinstance(col, int):
                        raise MaxxEcuSaveError(f"edit[{idx}].cells[{ci}] row/col must be integers")
                    if not (0 <= r < tbl.y_size and 0 <= col < tbl.x_size):
                        raise MaxxEcuSaveError(f"edit[{idx}].cells[{ci}] ({r},{col}) outside {tbl.y_size}x{tbl.x_size}")
                    if (r, col) in seen_rc:
                        raise MaxxEcuSaveError(f"edit[{idx}] duplicate cell ({r},{col})")
                    seen_rc.add((r, col))
                    fv = _check_finite(c["value"], f"edit[{idx}].cells[{ci}].value")
                    if fv != nv_rows[r][col]:
                        nv_rows[r][col] = fv
                        nt_rows[r][col] = _format_num(c["value"], nt_rows[r][col])
            else:
                vals = edit["values"]
                if not isinstance(vals, list):
                    raise MaxxEcuSaveError(f"edit[{idx}] 'values' must be a list")
                if vals and isinstance(vals[0], list):
                    if len(vals) != tbl.y_size or any(not isinstance(row, list) or len(row) != tbl.x_size for row in vals):
                        raise MaxxEcuSaveError(f"edit[{idx}] 2D values must have shape {tbl.y_size}x{tbl.x_size}")
                    grid = vals
                else:
                    if len(vals) != tbl.y_size * tbl.x_size:
                        raise MaxxEcuSaveError(f"edit[{idx}] flat values must have length {tbl.y_size * tbl.x_size}")
                    grid = [vals[r * tbl.x_size : (r + 1) * tbl.x_size] for r in range(tbl.y_size)]
                for r in range(tbl.y_size):
                    for col in range(tbl.x_size):
                        fv = _check_finite(grid[r][col], f"edit[{idx}].values[{r}][{col}]")
                        if fv != nv_rows[r][col]:
                            nv_rows[r][col] = fv
                            nt_rows[r][col] = _format_num(grid[r][col], nt_rows[r][col])
            if nt_rows != tbl.tokens:
                new_text = tbl.row_sep.join(",".join(row) for row in nt_rows)
                replacements.append((tbl.data_span[0], tbl.data_span[1], new_text))
                changed = sum(
                    1
                    for r in range(tbl.y_size)
                    for col in range(tbl.x_size)
                    if tbl.values[r][col] != nv_rows[r][col]
                )
                changes.append({"kind": "table", "name": name, "shape": [tbl.y_size, tbl.x_size], "changed_cells": changed})

    out_src = doc.src
    for start, end, rep in sorted(replacements, key=lambda r: r[0], reverse=True):
        out_src = out_src[:start] + rep + out_src[end:]
    out_bytes = doc.bom + out_src.encode(doc.actual_encoding)
    out_sha = _sha256(out_bytes)

    meta: dict[str, Any] = {
        "format": FORMAT_ID,
        "ecu_hw_type": doc.file_info.get("EcuHWType"),
        "software_version": doc.file_info.get("Softwareversion"),
        "actual_encoding": doc.actual_encoding,
        "declared_encoding": doc.declared_encoding,
        "declared_encoding_mismatch": doc.declared_encoding_mismatch,
        "checksum_mode": "none_observed",
        "hardware_tested": False,
        "source_size_bytes": len(doc.raw),
        "output_size_bytes": len(out_bytes),
        "size_delta_bytes": len(out_bytes) - len(doc.raw),
        "source_sha256": doc.sha256,
        "output_sha256": out_sha,
        "payload_identical_to_source": out_sha == doc.sha256,
        "edits_requested": len(edits),
        "edits_applied": len(changes),
        "changes": changes,
        "warnings": list(doc.warnings),
    }
    return meta, out_bytes


def format_inspect_text(info: dict[str, Any]) -> str:
    fi = info["file_info"]
    c = info["counts"]
    lines = [
        f"MaxxECU save ({fi.get('EcuHWType') or '?'}, SW {fi.get('Softwareversion') or '?'}) — {info['size_bytes']} B",
        f"SHA-256:  {info['sha256']}",
        f"Encoding: actual={info['actual_encoding']}, declared={info['declared_encoding']}",
        f"Items:    {c['settings']} settings ({c['settings_editable']} editable), "
        f"{c['tables']} dynamic tables ({c['tables_editable']} editable)",
        f"Checksum: {info['checksum_mode']} (hardware_tested={info['hardware_tested']})",
    ]
    for s in info["settings"][:20]:
        flag = "rw" if s["editable"] else "ro"
        lines.append(f"  [set {flag}] {s['name']} ({s['kind']}, len={s['length']})")
    for t in info["tables"][:20]:
        flag = "rw" if t["editable"] else "ro"
        lines.append(f"  [tbl {flag}] {t['name']} ({t['x_size']}x{t['y_size']}, pages={t['page_count']})")
    for w in info["warnings"]:
        lines.append(f"WARNING:  {w}")
    return "\n".join(lines)


def load_edits_arg(raw_arg: str) -> list[dict[str, Any]]:
    p = Path(raw_arg)
    text = p.read_text(encoding="utf-8") if p.is_file() else raw_arg
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise MaxxEcuSaveError(f"invalid --edits JSON: {exc}") from exc
    if not isinstance(data, list):
        raise MaxxEcuSaveError("--edits must decode to a JSON list")
    return data
