"""Clean-room, stdlib-only offline codec for ECUMaster EMU / EMU Black XML files.

Supports plaintext XML project exports and single/multi-table files used by
ECUMaster EMU Classic and EMU Black standalone ECUs (``.emub`` v2,
``.xml.emub3`` v3 XML export, and ``.emubt`` single/multi-table import/export)
plus standalone ``export-emubt`` generation.

Design & safety invariants:
* **Encrypted binary ``.emub3`` refused explicitly**: EMU Black v3 native
  ``.emub3`` project files are ZIP archives (``PK\\x03\\x04``) containing
  encrypted ``.crypted`` members. This module refuses them with a clear message
  directing the user to export XML (``.xml.emub3``) or ``.emubt`` from EMU Black.
* **Span-preserving XML editing**: reuses :func:`aracer_amx._parse_xml_spans`
  (rejecting ``DOCTYPE`` / ``ENTITY``) and replaces only the exact attribute
  value slice of ``value="..."`` or ``data="..."`` on edited ``<symbol>`` tags.
  The double-quoted XML declaration (``<?xml version="1.0" encoding="UTF-8"?>``),
  attribute order, `` />`` spacing, trailing space in ``data="... "``, CRLF/LF,
  ``<userNames>``, and ``<userFunctions>`` stay byte-for-byte identical.
* **Sign-magnitude uppercase hex**: EMU Black table ``data`` uses space-separated
  uppercase hex without ``0x`` and sign-magnitude negation (e.g. ``-1E`` =
  ``-30``, ``0`` = ``0``, ``15C`` = ``348``).
* **Observed negative ``ubyte`` / ``u12`` tables**: real EMU Black v2/v3
  exports contain negative sign-magnitude hex tokens inside certain tables
  tagged ``storage="ubyte"`` or ``"u12"`` (e.g. ``TPSScaleTbl``,
  ``dwellRPMCorr``, ``overrunFuel``, ``crankingCorrTbl``). When an existing
  table contains negative cells (or ``allow_signed=True`` is explicitly set on
  an edit), signed bounds apply; otherwise unsigned bounds apply. No silent
  clamping is ever performed.
* **Raw integer honesty**: EMU Black XML does not embed firmware scaling
  factors, so values are inspected and edited as raw integers (an explicit
  caller-supplied ``scale`` may optionally be passed with ``display``).
* **v3 checksum honesty**: ``variablesChecksum`` and ``tablesChecksum`` are
  kept read-only. On ``.xml.emub3`` exports their 16-bit algorithm is
  unverified (``checksum_mode = "unverified_external"``): edits leave them
  untouched and warn that EMU Black v3 recalculates them on import (or prefer
  ``export-emubt`` single-table import). ``.emub`` (v2) and ``.emubt`` contain
  no checksum tags (``checksum_mode = "none_in_file"``).
* **Offline only**: never opens a USB/CAN/serial transport
  (``hardware_tested = False``).

References (verified offline; no code or tunes bundled):
* ``sbarisic/E78_14T`` (Unlicense, commit ``592aa9898e11b7a916560672ba517afb941df18f``;
  see ``LICENSES/E78_14T-Unlicense.txt``) — 5 real v2 ``.emub`` files.
* ``4AM365/emu-black-tuning-notes`` (commit ``c775f362aaa7bba6e7ff13760c7c451995a8264f``,
  format verification only; no code copied) — 4 real v3 ``.xml.emub3`` files,
  1 ``.emubt`` export, and 1 encrypted binary ``.emub3`` ZIP archive.
"""
from __future__ import annotations

import hashlib
import io
import json
import math
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as xml_escape

from .aracer_amx import AracerAmxError, _parse_xml_spans, _XmlElem

FORMAT_ID = "ecumaster-emublack-xml"
MAX_EMUB_BYTES = 8 * 1024 * 1024

#: storage -> (default_lo, default_hi, signed_lo, signed_hi)
STORAGE_BOUNDS: dict[str, tuple[int, int, int, int]] = {
    "ubyte": (0, 255, -128, 127),
    "sbyte": (-128, 127, -128, 127),
    "word": (0, 65535, -32768, 32767),
    "sword": (-32768, 32767, -32768, 32767),
    "u12": (0, 4095, -2048, 2047),
}
_ALWAYS_SIGNED = frozenset({"sbyte", "sword"})
_RO_VAR_NAMES = frozenset({"variableschecksum", "tableschecksum"})

_HEX_TOK_RE = re.compile(r"^-?[0-9A-Fa-f]+$")
_DEC_RE = re.compile(r"^[+-]?\d+$")
_ATTR_RE = re.compile(r"""([A-Za-z_:][\w:.-]*)\s*=\s*(?:"([^"]*)"|'([^']*)')""")


class EmuBlackXmlError(ValueError):
    """Raised when an ECUMaster XML file or edit request is invalid."""


@dataclass
class EmuVariable:
    name: str
    storage: str
    var_type: str
    raw_text: str
    value: int | None
    value_span: tuple[int, int] | None
    editable: bool
    readonly_reason: str | None = None

    def to_summary(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "name": self.name,
            "storage": self.storage,
            "type": self.var_type,
            "value": self.value if self.value is not None else self.raw_text,
            "editable": self.editable,
        }
        if self.readonly_reason is not None:
            out["readonly_reason"] = self.readonly_reason
        return out


@dataclass
class EmuTable:
    name: str
    storage: str
    width: int
    height: int
    values: list[int]
    data_span: tuple[int, int] | None
    trailing_space: bool
    signed_observed: bool
    editable: bool
    readonly_reason: str | None = None

    def to_summary(self, *, include_values: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {
            "name": self.name,
            "storage": self.storage,
            "width": self.width,
            "height": self.height,
            "cell_count": len(self.values),
            "signed_observed": self.signed_observed,
            "min": min(self.values) if self.values else None,
            "max": max(self.values) if self.values else None,
            "editable": self.editable,
        }
        if self.readonly_reason is not None:
            out["readonly_reason"] = self.readonly_reason
        if include_values:
            out["rows"] = [
                self.values[r * self.width : (r + 1) * self.width]
                for r in range(self.height)
            ]
        return out


@dataclass
class ParsedEmuXml:
    raw: bytes
    sha256: str
    has_bom: bool
    src: str
    version: str
    file_kind: str
    checksum_mode: str
    variables: list[EmuVariable]
    vars_by_name: dict[str, EmuVariable]
    tables: list[EmuTable]
    tables_by_name: dict[str, EmuTable]
    user_names_count: int
    user_functions_count: int
    errors: list[str]
    warnings: list[str]


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def parse_emu_hex(token: str) -> int:
    """Decode one EMU Black sign-magnitude hex token (e.g. ``'-1E'`` -> ``-30``)."""
    if not _HEX_TOK_RE.fullmatch(token):
        raise EmuBlackXmlError(f"invalid EMU hex token {token!r}")
    if token.startswith("-"):
        return -int(token[1:], 16)
    return int(token, 16)


def format_emu_hex(value: int) -> str:
    """Encode an integer as uppercase sign-magnitude hex without ``0x``."""
    return f"-{-value:X}" if value < 0 else f"{value:X}"


def _find_attr_value_span(src: str, elem: _XmlElem, attr_name: str) -> tuple[int, int] | None:
    open_end = elem.end if elem.inner_start == elem.inner_end and src[elem.end - 2 : elem.end] == "/>" else elem.inner_start
    tag_text = src[elem.start : open_end]
    # Skip opening '<tagname'
    i = 1
    while i < len(tag_text) and not tag_text[i].isspace() and tag_text[i] not in "/>":
        i += 1
    for m in _ATTR_RE.finditer(tag_text, i):
        if m.group(1) == attr_name:
            g_idx = 2 if m.group(2) is not None else 3
            return elem.start + m.start(g_idx), elem.start + m.end(g_idx)
    return None


def _table_bounds(tbl: EmuTable, *, allow_signed: bool = False) -> tuple[int, int]:
    d_lo, d_hi, s_lo, s_hi = STORAGE_BOUNDS[tbl.storage]
    if tbl.storage in _ALWAYS_SIGNED:
        return s_lo, s_hi
    if tbl.signed_observed or allow_signed:
        cur_max = max(tbl.values) if tbl.values else 0
        return s_lo, (s_hi if cur_max <= s_hi else d_hi)
    return d_lo, d_hi


def parse_emublack_xml(raw: bytes) -> ParsedEmuXml:
    """Parse a plaintext ECUMaster ``.emub``, ``.xml.emub3``, or ``.emubt`` file."""
    if not isinstance(raw, (bytes, bytearray)):
        raise EmuBlackXmlError("input must be bytes")
    data = bytes(raw)
    if not data:
        raise EmuBlackXmlError("ECUMaster file is empty")
    if len(data) > MAX_EMUB_BYTES:
        raise EmuBlackXmlError(f"ECUMaster file exceeds {MAX_EMUB_BYTES} byte limit")

    if data[:4] in (b"PK\x03\x04", b"PK\x05\x06", b"PK\x07\x08"):
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as zf:
                names = zf.namelist()
        except zipfile.BadZipFile as exc:
            raise EmuBlackXmlError("corrupt ZIP archive; expected plaintext ECUMaster XML") from exc
        if any(n.lower().endswith(".crypted") for n in names):
            raise EmuBlackXmlError(
                "encrypted binary .emub3 ZIP archive is not supported; "
                "export as XML (.xml.emub3) or a single table (.emubt) from EMU Black v3"
            )
        raise EmuBlackXmlError("ZIP archive is not a plaintext ECUMaster XML file")

    if b"\x00" in data:
        raise EmuBlackXmlError("file contains NUL bytes; expected plaintext UTF-8 ECUMaster XML")

    has_bom = data.startswith(b"\xef\xbb\xbf")
    payload = data[3:] if has_bom else data
    try:
        src = payload.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise EmuBlackXmlError(f"file is not valid UTF-8 XML: {exc}") from exc

    try:
        root = _parse_xml_spans(src)
    except AracerAmxError as exc:
        raise EmuBlackXmlError(str(exc)) from exc

    if root.name != "project" or "version" not in root.attrs:
        raise EmuBlackXmlError("expected root <project version=\"...\"> element")

    version = root.attrs["version"].strip()
    vars_elem = root.child("variables")
    tbls_elem = root.child("tables")
    if vars_elem is None and tbls_elem is None:
        raise EmuBlackXmlError("<project> must contain <variables> and/or <tables>")

    errors: list[str] = []
    warnings: list[str] = []
    variables: list[EmuVariable] = []
    vars_by_name: dict[str, EmuVariable] = {}
    tables: list[EmuTable] = []
    tables_by_name: dict[str, EmuTable] = {}

    if vars_elem is not None:
        for ch in vars_elem.children:
            if ch.name != "symbol" or "name" not in ch.attrs:
                continue
            name = ch.attrs["name"]
            if name in vars_by_name:
                errors.append(f"duplicate variable symbol {name!r}")
                continue
            storage = ch.attrs.get("storage", "")
            vtype = ch.attrs.get("type", "")
            raw_text = ch.attrs.get("value", "")
            span = _find_attr_value_span(src, ch, "value")
            val: int | None = None
            editable = False
            reason: str | None = None

            if name.lower() in _RO_VAR_NAMES or "checksum" in name.lower():
                reason = "checksum symbol is read-only"
                if _DEC_RE.fullmatch(raw_text):
                    val = int(raw_text, 10)
            elif vtype == "struct":
                reason = f"struct symbol (storage={storage}) is read-only"
            elif storage == "char":
                reason = "string (char) symbol is read-only"
            elif storage not in STORAGE_BOUNDS:
                reason = f"unsupported storage type {storage!r}"
            elif span is None:
                reason = "missing value attribute"
            elif not _DEC_RE.fullmatch(raw_text):
                reason = f"non-integer value {raw_text!r}"
                errors.append(f"variable {name!r}: non-integer value {raw_text!r}")
            else:
                val = int(raw_text, 10)
                editable = True

            ev = EmuVariable(name, storage, vtype, raw_text, val, span, editable, reason)
            variables.append(ev)
            vars_by_name[name] = ev

    if tbls_elem is not None:
        for ch in tbls_elem.children:
            if ch.name != "symbol" or "name" not in ch.attrs:
                continue
            name = ch.attrs["name"]
            if name in tables_by_name:
                errors.append(f"duplicate table symbol {name!r}")
                continue
            storage = ch.attrs.get("storage", "")
            w_s = ch.attrs.get("width", "")
            h_s = ch.attrs.get("height", "")
            raw_data = ch.attrs.get("data")
            span = _find_attr_value_span(src, ch, "data")
            values: list[int] = []
            width = 0
            height = 0
            trailing = bool(raw_data and raw_data.endswith(" "))
            editable = False
            reason = None

            if not (_DEC_RE.fullmatch(w_s) and _DEC_RE.fullmatch(h_s)):
                reason = f"invalid width/height ({w_s!r}x{h_s!r})"
                errors.append(f"table {name!r}: {reason}")
            else:
                width, height = int(w_s, 10), int(h_s, 10)
                if width <= 0 or height <= 0:
                    reason = f"non-positive dimensions ({width}x{height})"
                    errors.append(f"table {name!r}: {reason}")
                elif raw_data is None or span is None:
                    reason = "missing data attribute"
                    errors.append(f"table {name!r}: {reason}")
                elif storage not in STORAGE_BOUNDS:
                    reason = f"unsupported storage type {storage!r}"
                else:
                    toks = raw_data.split()
                    if len(toks) != width * height:
                        reason = f"expected {width * height} cells ({width}x{height}), got {len(toks)}"
                        errors.append(f"table {name!r}: {reason}")
                    else:
                        try:
                            values = [parse_emu_hex(t) for t in toks]
                            editable = True
                        except EmuBlackXmlError as exc:
                            reason = str(exc)
                            errors.append(f"table {name!r}: {reason}")

            et = EmuTable(
                name=name,
                storage=storage,
                width=width,
                height=height,
                values=values,
                data_span=span,
                trailing_space=trailing,
                signed_observed=any(v < 0 for v in values),
                editable=editable,
                readonly_reason=reason,
            )
            tables.append(et)
            tables_by_name[name] = et

    un = root.child("userNames")
    uf = root.child("userFunctions")
    has_v3_cks = "variablesChecksum" in vars_by_name or "tablesChecksum" in vars_by_name
    if vars_elem is None and tbls_elem is not None:
        file_kind = "emubt"
    elif version.startswith("3.") or has_v3_cks:
        file_kind = "emub3_xml"
    elif version.startswith("2."):
        file_kind = "emub_v2"
    else:
        file_kind = "emub_xml"

    if has_v3_cks:
        checksum_mode = "unverified_external"
        warnings.append(
            "variablesChecksum/tablesChecksum are present (EMU Black v3 XML); "
            "their 16-bit algorithm is unverified and left untouched on edit — "
            "EMU Black v3 recalculates them on import, or prefer export-emubt for single-table updates"
        )
    else:
        checksum_mode = "none_in_file"

    return ParsedEmuXml(
        raw=data,
        sha256=_sha256(data),
        has_bom=has_bom,
        src=src,
        version=version,
        file_kind=file_kind,
        checksum_mode=checksum_mode,
        variables=variables,
        vars_by_name=vars_by_name,
        tables=tables,
        tables_by_name=tables_by_name,
        user_names_count=len(un.children) if un is not None else 0,
        user_functions_count=len(uf.children) if uf is not None else 0,
        errors=errors,
        warnings=warnings,
    )


def inspect_emublack_xml(
    raw: bytes,
    path_label: str = "<memory>",
    *,
    symbol: str | None = None,
    kind: str | None = None,
    search: str | None = None,
) -> dict[str, Any]:
    """Read-only inspection of an ECUMaster XML file."""
    doc = parse_emublack_xml(raw)
    sel_vars = list(doc.variables)
    sel_tbls = list(doc.tables)
    include_vals = False

    if symbol is not None:
        include_vals = True
        sel_vars = [doc.vars_by_name[symbol]] if symbol in doc.vars_by_name else []
        sel_tbls = [doc.tables_by_name[symbol]] if symbol in doc.tables_by_name else []
        if not sel_vars and not sel_tbls:
            raise EmuBlackXmlError(f"symbol {symbol!r} not found")
    else:
        if kind == "variable":
            sel_tbls = []
        elif kind == "table":
            sel_vars = []
        if search is not None:
            needle = search.strip().lower()
            sel_vars = [v for v in sel_vars if needle in v.name.lower()]
            sel_tbls = [t for t in sel_tbls if needle in t.name.lower()]

    return {
        "format": FORMAT_ID,
        "path": path_label,
        "size_bytes": len(doc.raw),
        "sha256": doc.sha256,
        "version": doc.version,
        "file_kind": doc.file_kind,
        "checksum_mode": doc.checksum_mode,
        "hardware_tested": False,
        "scaling_note": "Values are raw integers; EMU Black XML does not embed firmware scaling factors.",
        "checksums": {
            k: doc.vars_by_name[k].value
            for k in ("variablesChecksum", "tablesChecksum")
            if k in doc.vars_by_name
        },
        "counts": {
            "variables": len(doc.variables),
            "variables_editable": sum(1 for v in doc.variables if v.editable),
            "tables": len(doc.tables),
            "tables_editable": sum(1 for t in doc.tables if t.editable),
            "user_names": doc.user_names_count,
            "user_functions": doc.user_functions_count,
        },
        "ok": not doc.errors,
        "errors": list(doc.errors),
        "warnings": list(doc.warnings),
        "variables": [v.to_summary() for v in sel_vars],
        "tables": [t.to_summary(include_values=include_vals) for t in sel_tbls],
    }


def verify_emublack_xml(raw: bytes) -> dict[str, Any]:
    """Verify ECUMaster XML structure, dimensions, and sign-magnitude hex tokens."""
    doc = parse_emublack_xml(raw)
    return {
        "format": FORMAT_ID,
        "size_bytes": len(doc.raw),
        "sha256": doc.sha256,
        "version": doc.version,
        "file_kind": doc.file_kind,
        "checksum_mode": doc.checksum_mode,
        "hardware_tested": False,
        "variables": len(doc.variables),
        "tables": len(doc.tables),
        "ok": not doc.errors,
        "errors": list(doc.errors),
        "warnings": list(doc.warnings),
    }


def diff_emublack_xml(raw_a: bytes, raw_b: bytes) -> dict[str, Any]:
    """Compare variables and tables across two ECUMaster XML files."""
    a = parse_emublack_xml(raw_a)
    b = parse_emublack_xml(raw_b)
    var_changes = []
    for n in sorted(set(a.vars_by_name) & set(b.vars_by_name)):
        va, vb = a.vars_by_name[n], b.vars_by_name[n]
        if va.raw_text != vb.raw_text:
            var_changes.append({"name": n, "storage": va.storage, "before": va.value if va.value is not None else va.raw_text, "after": vb.value if vb.value is not None else vb.raw_text})
    tbl_changes = []
    for n in sorted(set(a.tables_by_name) & set(b.tables_by_name)):
        ta, tb = a.tables_by_name[n], b.tables_by_name[n]
        if ta.values != tb.values or (ta.width, ta.height) != (tb.width, tb.height):
            diffs = []
            if (ta.width, ta.height) == (tb.width, tb.height):
                for i, (xa, xb) in enumerate(zip(ta.values, tb.values)):
                    if xa != xb:
                        diffs.append({"row": i // ta.width, "col": i % ta.width, "before": xa, "after": xb})
            tbl_changes.append({
                "name": n,
                "storage": ta.storage,
                "shape_a": [ta.height, ta.width],
                "shape_b": [tb.height, tb.width],
                "changed_cells": len(diffs),
                "cell_diffs_sample": diffs[:50],
            })
    return {
        "format": FORMAT_ID,
        "identical_bytes": a.sha256 == b.sha256,
        "sha256_a": a.sha256,
        "sha256_b": b.sha256,
        "version_a": a.version,
        "version_b": b.version,
        "variables_only_in_a": sorted(set(a.vars_by_name) - set(b.vars_by_name)),
        "variables_only_in_b": sorted(set(b.vars_by_name) - set(a.vars_by_name)),
        "tables_only_in_a": sorted(set(a.tables_by_name) - set(b.tables_by_name)),
        "tables_only_in_b": sorted(set(b.tables_by_name) - set(a.tables_by_name)),
        "variable_changes_count": len(var_changes),
        "table_changes_count": len(tbl_changes),
        "variable_changes": var_changes,
        "table_changes": tbl_changes,
    }


def _coerce_raw_cell(cell: dict[str, Any], label: str) -> int:
    has_v = "value" in cell and cell["value"] is not None
    has_d = "display" in cell and cell["display"] is not None
    if has_v == has_d:
        raise EmuBlackXmlError(f"{label} requires exactly one of 'value' or 'display'")
    if has_v:
        v = cell["value"]
        if isinstance(v, bool) or not isinstance(v, int):
            raise EmuBlackXmlError(f"{label} 'value' must be an integer")
        return v
    sc = cell.get("scale")
    d = cell["display"]
    if isinstance(sc, bool) or not isinstance(sc, (int, float)) or not math.isfinite(sc) or sc == 0:
        raise EmuBlackXmlError(f"{label} 'display' requires a non-zero finite 'scale'")
    if isinstance(d, bool) or not isinstance(d, (int, float)) or not math.isfinite(d):
        raise EmuBlackXmlError(f"{label} 'display' must be a finite number")
    return round(d / sc)


def apply_emublack_xml_edits(
    raw: bytes,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
) -> tuple[dict[str, Any], bytes]:
    """Apply bounded, span-preserving edits to variables and/or tables."""
    doc = parse_emublack_xml(raw)
    if expected_source_sha256 is not None:
        exp = expected_source_sha256.strip().lower()
        if doc.sha256 != exp:
            raise EmuBlackXmlError(f"source SHA-256 mismatch: expected {exp}, got {doc.sha256}")
    if doc.errors:
        raise EmuBlackXmlError(f"refusing to edit file with parse errors: {doc.errors[0]}")
    if not isinstance(edits, list):
        raise EmuBlackXmlError("edits must be a JSON list")

    replacements: list[tuple[int, int, str]] = []
    seen_targets: set[tuple[str, str]] = set()
    changes: list[dict[str, Any]] = []

    for idx, edit in enumerate(edits):
        if not isinstance(edit, dict):
            raise EmuBlackXmlError(f"edit[{idx}] must be an object")
        kind = edit.get("kind")
        name = edit.get("name")
        if kind not in ("variable", "table") or not isinstance(name, str) or not name:
            raise EmuBlackXmlError(f"edit[{idx}] requires kind ('variable'|'table') and non-empty name")
        key = (kind, name)
        if key in seen_targets:
            raise EmuBlackXmlError(f"duplicate edit for {kind} {name!r}")
        seen_targets.add(key)

        if kind == "variable":
            extra = set(edit) - {"kind", "name", "value"}
            if extra or "value" not in edit:
                raise EmuBlackXmlError(f"edit[{idx}] invalid variable edit fields")
            if name not in doc.vars_by_name:
                raise EmuBlackXmlError(f"variable {name!r} not found")
            var = doc.vars_by_name[name]
            if not var.editable or var.value_span is None:
                raise EmuBlackXmlError(f"variable {name!r} is read-only: {var.readonly_reason}")
            nv = edit["value"]
            if isinstance(nv, bool) or not isinstance(nv, int):
                raise EmuBlackXmlError(f"edit[{idx}] variable 'value' must be an integer")
            lo, hi, _, _ = STORAGE_BOUNDS[var.storage]
            if not (lo <= nv <= hi):
                raise EmuBlackXmlError(f"variable {name!r}: {nv} outside {var.storage} [{lo}, {hi}]")
            new_text = str(nv)
            if new_text != var.raw_text:
                replacements.append((var.value_span[0], var.value_span[1], new_text))
                changes.append({"kind": "variable", "name": name, "storage": var.storage, "before": var.value, "after": nv})
        else:
            extra = set(edit) - {"kind", "name", "cells", "values", "allow_signed"}
            if extra:
                raise EmuBlackXmlError(f"edit[{idx}] unknown table edit fields: {sorted(extra)}")
            if name not in doc.tables_by_name:
                raise EmuBlackXmlError(f"table {name!r} not found")
            tbl = doc.tables_by_name[name]
            if not tbl.editable or tbl.data_span is None:
                raise EmuBlackXmlError(f"table {name!r} is read-only: {tbl.readonly_reason}")
            allow_signed = edit.get("allow_signed", False)
            if not isinstance(allow_signed, bool):
                raise EmuBlackXmlError(f"edit[{idx}] allow_signed must be a boolean")
            lo, hi = _table_bounds(tbl, allow_signed=allow_signed)
            has_cells = "cells" in edit
            has_values = "values" in edit
            if has_cells == has_values:
                raise EmuBlackXmlError(f"edit[{idx}] requires exactly one of 'cells' or 'values'")

            new_vals = list(tbl.values)
            if has_cells:
                cells = edit["cells"]
                if not isinstance(cells, list) or not cells:
                    raise EmuBlackXmlError(f"edit[{idx}] 'cells' must be a non-empty list")
                seen_pos: set[int] = set()
                for ci, c in enumerate(cells):
                    if not isinstance(c, dict):
                        raise EmuBlackXmlError(f"edit[{idx}].cells[{ci}] must be an object")
                    if "index" in c:
                        pos = c["index"]
                        if isinstance(pos, bool) or not isinstance(pos, int) or not (0 <= pos < len(new_vals)):
                            raise EmuBlackXmlError(f"edit[{idx}].cells[{ci}] index out of range")
                    elif "row" in c and "col" in c:
                        r, col = c["row"], c["col"]
                        if isinstance(r, bool) or isinstance(col, bool) or not isinstance(r, int) or not isinstance(col, int):
                            raise EmuBlackXmlError(f"edit[{idx}].cells[{ci}] row/col must be integers")
                        if not (0 <= r < tbl.height and 0 <= col < tbl.width):
                            raise EmuBlackXmlError(f"edit[{idx}].cells[{ci}] ({r},{col}) outside {tbl.height}x{tbl.width}")
                        pos = r * tbl.width + col
                    else:
                        raise EmuBlackXmlError(f"edit[{idx}].cells[{ci}] requires 'index' or 'row'+'col'")
                    if pos in seen_pos:
                        raise EmuBlackXmlError(f"edit[{idx}] duplicate cell index {pos}")
                    seen_pos.add(pos)
                    nv = _coerce_raw_cell(c, f"edit[{idx}].cells[{ci}]")
                    if not (lo <= nv <= hi):
                        raise EmuBlackXmlError(f"table {name!r}[{pos}]: {nv} outside [{lo}, {hi}]")
                    new_vals[pos] = nv
            else:
                vals = edit["values"]
                if not isinstance(vals, list):
                    raise EmuBlackXmlError(f"edit[{idx}] 'values' must be a list")
                if vals and isinstance(vals[0], list):
                    if len(vals) != tbl.height or any(not isinstance(row, list) or len(row) != tbl.width for row in vals):
                        raise EmuBlackXmlError(f"edit[{idx}] 2D values must have shape {tbl.height}x{tbl.width}")
                    flat = [x for row in vals for x in row]
                else:
                    if len(vals) != len(new_vals):
                        raise EmuBlackXmlError(f"edit[{idx}] flat values must have length {len(new_vals)}")
                    flat = vals
                for pos, x in enumerate(flat):
                    if isinstance(x, bool) or not isinstance(x, int):
                        raise EmuBlackXmlError(f"edit[{idx}] values[{pos}] must be an integer")
                    if not (lo <= x <= hi):
                        raise EmuBlackXmlError(f"table {name!r}[{pos}]: {x} outside [{lo}, {hi}]")
                new_vals = list(flat)

            if new_vals != tbl.values:
                joined = " ".join(format_emu_hex(v) for v in new_vals)
                if tbl.trailing_space:
                    joined += " "
                replacements.append((tbl.data_span[0], tbl.data_span[1], joined))
                changed_cells = sum(1 for a, b in zip(tbl.values, new_vals) if a != b)
                changes.append({
                    "kind": "table",
                    "name": name,
                    "storage": tbl.storage,
                    "shape": [tbl.height, tbl.width],
                    "changed_cells": changed_cells,
                })

    out_src = doc.src
    for start, end, rep in sorted(replacements, key=lambda r: r[0], reverse=True):
        out_src = out_src[:start] + rep + out_src[end:]
    out_bytes = (b"\xef\xbb\xbf" if doc.has_bom else b"") + out_src.encode("utf-8")
    out_sha = _sha256(out_bytes)

    meta: dict[str, Any] = {
        "format": FORMAT_ID,
        "version": doc.version,
        "file_kind": doc.file_kind,
        "checksum_mode": doc.checksum_mode,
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


def build_emubt_bytes(
    raw: bytes,
    table_names: list[str],
    *,
    edits: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], bytes]:
    """Export one or more tables as a double-quoted ``.emubt`` XML file (``version="1.0"``)."""
    if not isinstance(table_names, list) or not table_names or any(not isinstance(n, str) or not n for n in table_names):
        raise EmuBlackXmlError("table_names must be a non-empty list of symbol names")
    work_raw = raw
    if edits:
        _, work_raw = apply_emublack_xml_edits(raw, edits)
    doc = parse_emublack_xml(work_raw)
    lines = ['<?xml version="1.0" encoding="UTF-8"?>', '<project version="1.0">', "  <tables>"]
    exported = []
    for name in table_names:
        if name not in doc.tables_by_name:
            raise EmuBlackXmlError(f"table {name!r} not found")
        tbl = doc.tables_by_name[name]
        if not tbl.editable:
            raise EmuBlackXmlError(f"table {name!r} cannot be exported: {tbl.readonly_reason}")
        data_str = " ".join(format_emu_hex(v) for v in tbl.values) + " "
        lines.append(
            f'    <symbol name="{xml_escape(tbl.name, {chr(34): "&quot;"})}" '
            f'storage="{tbl.storage}" width="{tbl.width}" height="{tbl.height}" data="{data_str}"/>'
        )
        exported.append({"name": tbl.name, "storage": tbl.storage, "width": tbl.width, "height": tbl.height})
    lines.extend(["  </tables>", "</project>", ""])
    out_bytes = "\n".join(lines).encode("utf-8")
    meta = {
        "format": FORMAT_ID,
        "file_kind": "emubt",
        "version": "1.0",
        "checksum_mode": "none_in_file",
        "hardware_tested": False,
        "source_sha256": _sha256(raw),
        "output_size_bytes": len(out_bytes),
        "output_sha256": _sha256(out_bytes),
        "tables": exported,
    }
    return meta, out_bytes


def format_inspect_text(info: dict[str, Any]) -> str:
    c = info["counts"]
    lines = [
        f"ECUMaster XML ({info['file_kind']}, version {info['version']}) — {info['size_bytes']} B",
        f"SHA-256:  {info['sha256']}",
        f"Symbols:  {c['variables']} variables ({c['variables_editable']} editable), "
        f"{c['tables']} tables ({c['tables_editable']} editable)",
        f"Checksum: {info['checksum_mode']} {info['checksums'] or ''} (hardware_tested={info['hardware_tested']})".strip(),
    ]
    for v in info["variables"][:20]:
        flag = "rw" if v["editable"] else "ro"
        lines.append(f"  [var {flag}] {v['name']} = {v['value']} ({v['storage']})")
    for t in info["tables"][:20]:
        flag = "rw" if t["editable"] else "ro"
        lines.append(f"  [tbl {flag}] {t['name']} ({t['storage']} {t['width']}x{t['height']}, {t['min']}..{t['max']})")
    for w in info["warnings"]:
        lines.append(f"WARNING:  {w}")
    return "\n".join(lines)


def load_edits_arg(raw_arg: str) -> list[dict[str, Any]]:
    p = Path(raw_arg)
    text = p.read_text(encoding="utf-8") if p.is_file() else raw_arg
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise EmuBlackXmlError(f"invalid --edits JSON: {exc}") from exc
    if not isinstance(data, list):
        raise EmuBlackXmlError("--edits must decode to a JSON list")
    return data
