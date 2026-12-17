"""Clean-room offline codec and editor for TunerStudio ``.msq`` tune files.

Covers standard TunerStudio MSQ XML files (``<msq xmlns="http://www.msefi.com/:msq">``
or unnamespaced ``<msq>``) used by **MicroSquirt** (widely deployed on custom
and converted motorcycles), **MegaSquirt** (MS1/MS2/MS3), **Speeduino**, and
**rusEFI** (complementing the live ``rusefi-read`` / ``rusefi-tune`` modules).

Supports optional user-supplied TunerStudio ``.ini`` calibration definitions
to verify firmware ``signature`` parity, resolve ``#if`` unit variants (e.g.
``C`` vs ``F``), and enforce ``[Constants]`` ``[lo, hi]`` bounds and enum
labels. Unedited constants, formatting, comments, ``<pcVariable>`` entries,
``<settings>``, ``<userComments>``, XML declarations, and original byte
encoding (UTF-8 or ISO-8859-1) remain byte-for-byte identical via
span-preserving edits.

**No firmware, ``.ini`` definitions, or tune files are bundled.**

Offline only (``flash_ready = false``, ``hardware_tested = false``).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as _xml_escape
from xml.sax.saxutils import unescape as _xml_unescape

from .aracer_amx import AracerAmxError, _parse_xml_spans, _XmlElem
from .vesc_xml import apply_xml_span_edits, decode_xml_bytes, encode_xml_text

UPSTREAM_SOURCE = (
    "TunerStudio MSQ XML format verified against "
    "rusefi/rusefi@57e686f0e732d246455c7c465178100580d9feec "
    "(GPL-3.0 + rusEFI#1-#3 off-road/non-aviation terms, .msq format check only) and "
    "noisymime/speeduino@e4a5c4b40f7a9ad12e35f8fba6adf3320c6370d6 "
    "(GPL-2.0, INI syntax cross-check only); no firmware, code, INI, or tunes bundled"
)

MAX_FILE_BYTES = 16 * 1024 * 1024
MAX_INI_BYTES = 8 * 1024 * 1024
MAX_CELLS = 500_000
MSQ_NAMESPACE = "http://www.msefi.com/:msq"

# Engine-geometry, crank/cam trigger, hardware-pinout, scripting, checksum, and
# emissions-defeat constants locked read-only during offline editing.
_READONLY_EXACT: frozenset[str] = frozenset({
    "signature",
    "npages",
    "fileformat",
    "firmwareinfo",
    "luascript",
    "enginetype",
    "ncylinders",
    "no_cylinders",
    "cylinderscount",
    "ninjectors",
    "nsquirts",
    "stroke",
    "fourstroke",
    "divider",
    "alternate",
    "oddfire",
    "oddfire2",
    "oddfire3",
    "oddfire4",
    "spk_mode",
    "spk_mode2",
    "spk_mode3",
    "ignmode",
    "ignalgorithm",
    "injlayout",
    "pinlayout",
    "canid",
    "mycan_id",
    "can_enable",
    "canbroadcast",
    "serialbaud",
    "tunerstudiobaudrate",
    "immobilizer",
})
_READONLY_RE = re.compile(
    r"(?:^trigger|^primarytrigger|^secondarytrigger|^firingorder|^tooth"
    r"|^unused\d|^pad\d|^reserved|^password|^immo|^ts_can|^is_enabled_spi"
    r"|pin$|pins$|pinmode$|checksum$|crc$|baud$|baudrate$"
    r"|^(?:o2|ego|lambda|cat|evap|egr).*(?:disable|delete|bypass))",
    re.IGNORECASE,
)

_REV_LIMIT_PAIRS: tuple[tuple[str, str], ...] = (
    ("softRevLim", "hardRevLim"),
    ("rpmSoftLimit", "rpmHardLimit"),
    ("revLimSoft", "revLimHard"),
    ("RevLimRpm1", "RevLimRpm2"),
)

_INI_SHAPE_RE = re.compile(r"^\[\s*(\d+)(?:\s*[xX]\s*(\d+))?\s*\]$")
_INI_BITS_RE = re.compile(r"^\[\s*(\d+)\s*:\s*(\d+)\s*\]$")


class TunerStudioMsqError(ValueError):
    """Raised when a TunerStudio ``.msq``, ``.ini``, or edit is invalid."""


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def is_readonly_constant(name: str) -> bool:
    """Return True if *name* is locked read-only during offline editing."""
    low = name.lower()
    return low in _READONLY_EXACT or bool(_READONLY_RE.search(low))


# ---------------------------------------------------------------------------
# Clean-room TunerStudio .ini [Constants] parser
# ---------------------------------------------------------------------------

def _strip_ini_comment(line: str) -> str:
    in_quote = False
    for i, ch in enumerate(line):
        if ch == '"' and (i == 0 or line[i - 1] != "\\"):
            in_quote = not in_quote
        elif ch == ";" and not in_quote:
            return line[:i]
    return line


def _split_ini_csv(text: str) -> list[str]:
    parts: list[str] = []
    cur: list[str] = []
    in_quote = False
    depth = 0
    for i, ch in enumerate(text):
        if ch == '"' and (i == 0 or text[i - 1] != "\\"):
            in_quote = not in_quote
            cur.append(ch)
        elif not in_quote and ch == "[":
            depth += 1
            cur.append(ch)
        elif not in_quote and ch == "]":
            depth = max(0, depth - 1)
            cur.append(ch)
        elif not in_quote and depth == 0 and ch == ",":
            parts.append("".join(cur).strip())
            cur = []
        else:
            cur.append(ch)
    tail = "".join(cur).strip()
    if tail:
        parts.append(tail)
    return parts


def _unquote(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        return s[1:-1]
    return s


def _parse_float_opt(s: str) -> float | None:
    try:
        v = float(s.strip())
    except ValueError:
        return None
    return v if math.isfinite(v) else None


def parse_tunerstudio_ini(raw: bytes) -> dict[str, Any]:
    """Parse ``signature``, ``nPages``, ``pageSize``, and ``[Constants]`` from an ``.ini``."""
    if not raw or len(raw) > MAX_INI_BYTES:
        raise TunerStudioMsqError("INI file is empty or exceeds size limit")
    if b"\x00" in raw:
        raise TunerStudioMsqError("INI file contains NUL bytes")
    text = raw.decode("iso-8859-1")
    section = ""
    signature: str | None = None
    n_pages: int | None = None
    page_sizes: list[int] = []
    endianness: str | None = None
    current_page = 0
    constants: dict[str, list[dict[str, Any]]] = {}

    for raw_line in text.splitlines():
        line = _strip_ini_comment(raw_line).strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("[") and line.endswith("]"):
            section = line[1:-1].strip().lower()
            continue
        if "=" not in line:
            continue
        key, rhs = (p.strip() for p in line.split("=", 1))
        if section in ("megatune", "tunerstudio") and key == "signature" and signature is None:
            signature = _unquote(rhs)
            continue
        if section != "constants":
            continue
        if key == "nPages":
            try:
                n_pages = int(rhs)
            except ValueError:
                pass
            continue
        if key == "endianness":
            endianness = rhs.lower()
            continue
        if key == "pageSize":
            page_sizes = [int(x) for x in _split_ini_csv(rhs) if re.fullmatch(r"\d+", x)]
            continue
        if key == "page":
            try:
                # TunerStudio INI pages are 1-based; MSQ <page number="0"> is 0-based.
                current_page = max(0, int(rhs) - 1)
            except ValueError:
                pass
            continue

        cols = _split_ini_csv(rhs)
        if len(cols) < 4:
            continue
        kind = cols[0].lower()
        dtype = cols[1].upper()
        if kind == "scalar" and len(cols) >= 9:
            entry: dict[str, Any] = {
                "page": current_page,
                "kind": "scalar",
                "dtype": dtype,
                "unit": _unquote(cols[3]),
                "scale": _parse_float_opt(cols[4]),
                "translate": _parse_float_opt(cols[5]),
                "min": _parse_float_opt(cols[6]),
                "max": _parse_float_opt(cols[7]),
                "digits": int(cols[8]) if re.fullmatch(r"\d+", cols[8]) else None,
            }
            constants.setdefault(key, []).append(entry)
        elif kind == "array" and len(cols) >= 10:
            sm = _INI_SHAPE_RE.match(cols[3])
            if not sm:
                continue
            d1 = int(sm.group(1))
            d2 = int(sm.group(2)) if sm.group(2) else 1
            entry = {
                "page": current_page,
                "kind": "array",
                "dtype": dtype,
                "shape": [d1, d2],
                "unit": _unquote(cols[4]),
                "scale": _parse_float_opt(cols[5]),
                "translate": _parse_float_opt(cols[6]),
                "min": _parse_float_opt(cols[7]),
                "max": _parse_float_opt(cols[8]),
                "digits": int(cols[9]) if re.fullmatch(r"\d+", cols[9]) else None,
            }
            constants.setdefault(key, []).append(entry)
        elif kind == "bits" and len(cols) >= 5 and _INI_BITS_RE.match(cols[3]):
            opts = [c for c in cols[4:] if c]
            has_macro = any(o.startswith("$") for o in opts)
            labels = [_unquote(o) for o in opts] if not has_macro else []
            constants.setdefault(key, []).append({
                "page": current_page,
                "kind": "bits",
                "dtype": dtype,
                "options": labels,
                "has_macro": has_macro,
            })
        elif kind == "string" and len(cols) >= 4:
            constants.setdefault(key, []).append({
                "page": current_page,
                "kind": "string",
                "dtype": dtype,
                "max_len": int(cols[3]) if re.fullmatch(r"\d+", cols[3]) else None,
            })

    return {
        "signature": signature,
        "n_pages": n_pages,
        "page_sizes": page_sizes,
        "endianness": endianness,
        "constants": constants,
        "constant_count": len(constants),
    }


def _resolve_ini_def(
    ini: dict[str, Any] | None,
    name: str,
    unit: str | None,
    page: int | None,
) -> dict[str, Any] | None:
    if not ini:
        return None
    cands = ini["constants"].get(name)
    if not cands:
        return None
    if len(cands) == 1:
        return cands[0]
    if unit is not None:
        u_low = unit.strip().lower()
        for c in cands:
            if (c.get("unit") or "").strip().lower() == u_low:
                return c
    if page is not None:
        for c in cands:
            if c.get("page") == page:
                return c
    return cands[0]


# ---------------------------------------------------------------------------
# MSQ parsing, inspection, diffing, and editing
# ---------------------------------------------------------------------------

def _parse_int_attr(attrs: dict[str, str], key: str) -> int | None:
    v = attrs.get(key)
    if v is None:
        return None
    if not re.fullmatch(r"\d+", v.strip()):
        raise TunerStudioMsqError(f"attribute {key}={v!r} must be a non-negative integer")
    return int(v.strip())


def _detect_row_indent(raw_inner: str) -> tuple[str, str, str]:
    """Return ``(leading_nl_indent, row_sep_indent, trailing_nl_indent)``."""
    lines = raw_inner.splitlines()
    row_indent = "         "
    for ln in lines:
        if ln.strip():
            row_indent = ln[: len(ln) - len(ln.lstrip(" \t"))] or "         "
            break
    if "\n" in raw_inner:
        tail = raw_inner.rsplit("\n", 1)[-1]
        trail_indent = tail if not tail.strip() else "    "
        return f"\n{row_indent}", f"\n{row_indent}", f"\n{trail_indent}"
    return "", " ", ""


def _fmt_num(val: float, digits: int | None) -> str:
    if digits is not None and digits >= 0:
        s = f"{val:.{digits}f}"
        return s.replace("-0", "0", 1) if float(s) == 0.0 and s.startswith("-") else s
    if val == int(val) and abs(val) < 1e12:
        return str(int(val))
    return f"{val:.6g}"


def _format_grid(
    values: list[float],
    rows: int,
    cols: int,
    digits: int | None,
    orig_inner: str,
) -> str:
    lead, sep, trail = _detect_row_indent(orig_inner)
    nonempty = [ln for ln in orig_inner.splitlines() if ln.strip()]
    row_suffix = " " if (nonempty and all(ln.endswith(" ") for ln in nonempty)) else ""
    row_strs: list[str] = []
    for r in range(rows):
        chunk = values[r * cols : (r + 1) * cols]
        row_strs.append(" ".join(_fmt_num(v, digits) for v in chunk) + row_suffix)
    return f"{lead}{sep.join(row_strs)}{trail}"


def _parse_constant(elem: _XmlElem, src: str, page_num: int) -> dict[str, Any]:
    attrs = elem.attrs
    name = attrs.get("name", "")
    if not name:
        raise TunerStudioMsqError(f"<constant> on page {page_num} missing name attribute")
    rows_attr = _parse_int_attr(attrs, "rows")
    cols_attr = _parse_int_attr(attrs, "cols")
    digits_attr = _parse_int_attr(attrs, "digits")
    units = attrs.get("units")
    raw_inner = elem.inner_text(src)
    inner = _xml_unescape(raw_inner)
    stripped = inner.strip()

    if rows_attr is not None or cols_attr is not None:
        rows = rows_attr if rows_attr is not None else 1
        cols = cols_attr if cols_attr is not None else 1
        expected = rows * cols
        if expected <= 0 or expected > MAX_CELLS:
            raise TunerStudioMsqError(f"{name}: invalid shape {rows}x{cols}")
        tokens = stripped.split() if stripped else []
        if len(tokens) != expected:
            raise TunerStudioMsqError(
                f"{name}: declared shape {rows}x{cols} ({expected} cells) but found {len(tokens)}"
            )
        vals: list[float] = []
        for tok in tokens:
            fv = _parse_float_opt(tok)
            if fv is None:
                raise TunerStudioMsqError(f"{name}: non-numeric cell token {tok!r}")
            vals.append(fv)
        kind = "matrix" if (rows > 1 and cols > 1) else "vector"
        return {
            "name": name,
            "page": page_num,
            "kind": kind,
            "rows": rows,
            "cols": cols,
            "digits": digits_attr,
            "units": units,
            "quoted": False,
            "value": vals,
            "raw_inner": raw_inner,
            "elem": elem,
            "editable": not is_readonly_constant(name),
        }

    if len(stripped) >= 2 and stripped[0] == '"' and stripped[-1] == '"':
        return {
            "name": name,
            "page": page_num,
            "kind": "string",
            "rows": None,
            "cols": None,
            "digits": digits_attr,
            "units": units,
            "quoted": True,
            "value": stripped[1:-1],
            "raw_inner": raw_inner,
            "elem": elem,
            "editable": not is_readonly_constant(name),
        }
    if stripped == "":
        return {
            "name": name,
            "page": page_num,
            "kind": "string",
            "rows": None,
            "cols": None,
            "digits": digits_attr,
            "units": units,
            "quoted": False,
            "value": "",
            "raw_inner": raw_inner,
            "elem": elem,
            "editable": not is_readonly_constant(name),
        }
    fv = _parse_float_opt(stripped)
    if fv is not None:
        return {
            "name": name,
            "page": page_num,
            "kind": "scalar",
            "rows": None,
            "cols": None,
            "digits": digits_attr,
            "units": units,
            "quoted": False,
            "value": fv,
            "raw_inner": raw_inner,
            "elem": elem,
            "editable": not is_readonly_constant(name),
        }
    return {
        "name": name,
        "page": page_num,
        "kind": "string",
        "rows": None,
        "cols": None,
        "digits": digits_attr,
        "units": units,
        "quoted": False,
        "value": stripped,
        "raw_inner": raw_inner,
        "elem": elem,
        "editable": not is_readonly_constant(name),
    }


def _is_bin_axis(name: str, kind: str) -> bool:
    return kind == "vector" and name.lower().endswith("bins")


def _parse_msq_doc(raw: bytes) -> dict[str, Any]:
    try:
        text, encoding, bom = decode_xml_bytes(raw, max_bytes=MAX_FILE_BYTES, label="TunerStudio MSQ")
        root = _parse_xml_spans(text)
    except (AracerAmxError, ValueError) as exc:
        raise TunerStudioMsqError(f"invalid TunerStudio MSQ XML: {exc}") from exc
    if root.name != "msq":
        raise TunerStudioMsqError(f"expected <msq> root element, got <{root.name}>")
    xmlns = root.attrs.get("xmlns")
    warnings: list[str] = []
    errors: list[str] = []
    if xmlns is not None and xmlns != MSQ_NAMESPACE:
        warnings.append(f"unexpected <msq> xmlns {xmlns!r} (expected {MSQ_NAMESPACE!r})")

    bib_elem = root.child("bibliography")
    bibliography = dict(bib_elem.attrs) if bib_elem is not None else {}
    ver_elem = root.child("versionInfo")
    version_info = dict(ver_elem.attrs) if ver_elem is not None else {}
    declared_npages: int | None = None
    if "nPages" in version_info:
        try:
            declared_npages = int(version_info["nPages"])
        except ValueError:
            errors.append(f"versionInfo nPages={version_info['nPages']!r} is not an integer")

    pages: dict[int, dict[str, Any]] = {}
    constants: dict[tuple[int, str], dict[str, Any]] = {}
    by_name: dict[str, list[int]] = {}
    pc_variables: dict[str, str] = {}
    has_tune_crc = False

    for ch in root.children:
        if ch.name != "page":
            continue
        if "number" not in ch.attrs:
            for item in ch.children:
                if item.name == "pcVariable":
                    pname = item.attrs.get("name", "")
                    if pname:
                        pc_variables[pname] = _xml_unescape(item.inner_text(text)).strip()
                        if "crc" in pname.lower():
                            has_tune_crc = True
            continue
        try:
            pnum = _parse_int_attr(ch.attrs, "number")
            psize = _parse_int_attr(ch.attrs, "size")
        except TunerStudioMsqError as exc:
            errors.append(str(exc))
            continue
        assert pnum is not None
        if pnum in pages:
            errors.append(f"duplicate <page number={pnum!r}>")
            continue
        p_count = 0
        for item in ch.children:
            if item.name == "constant":
                try:
                    c = _parse_constant(item, text, pnum)
                except TunerStudioMsqError as exc:
                    errors.append(str(exc))
                    continue
                key = (pnum, c["name"])
                if key in constants:
                    errors.append(f"duplicate constant {c['name']!r} on page {pnum}")
                    continue
                constants[key] = c
                by_name.setdefault(c["name"], []).append(pnum)
                p_count += 1
            elif item.name == "pcVariable":
                pname = item.attrs.get("name", "")
                if pname:
                    pc_variables[pname] = _xml_unescape(item.inner_text(text)).strip()
        pages[pnum] = {"number": pnum, "size": psize, "constant_count": p_count}

    if declared_npages is not None and pages and len(pages) != declared_npages:
        warnings.append(
            f"versionInfo declares nPages={declared_npages}, found {len(pages)} numbered page(s)"
        )
    if not pages and not pc_variables:
        errors.append("MSQ document contains no <page> constants or pcVariables")
    if has_tune_crc:
        warnings.append(
            "MSQ contains a tuneCrc pcVariable; TunerStudio recalculates controller page CRC on load/burn "
            "(left untouched offline)"
        )

    settings_elem = root.child("settings")
    comments_elem = root.child("userComments")
    return {
        "raw": raw,
        "text": text,
        "encoding": encoding,
        "bom": bom,
        "sha256": _sha(raw),
        "xmlns": xmlns,
        "bibliography": bibliography,
        "version_info": version_info,
        "declared_npages": declared_npages,
        "pages": pages,
        "constants": constants,
        "by_name": by_name,
        "pc_variables": pc_variables,
        "settings_count": len(settings_elem.children) if settings_elem is not None else 0,
        "user_comments_count": len(comments_elem.children) if comments_elem is not None else 0,
        "errors": errors,
        "warnings": warnings,
    }


def _check_cross_field(doc: dict[str, Any], values_override: dict[tuple[int, str], Any] | None = None) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []

    def _get_scalar(name: str) -> float | None:
        ps = doc["by_name"].get(name)
        if not ps or len(ps) != 1:
            return None
        key = (ps[0], name)
        v = values_override[key] if (values_override and key in values_override) else doc["constants"][key]["value"]
        return float(v) if isinstance(v, (int, float)) else None

    for soft_name, hard_name in _REV_LIMIT_PAIRS:
        sv = _get_scalar(soft_name)
        hv = _get_scalar(hard_name)
        if sv is not None and hv is not None and sv > hv:
            errors.append(f"{soft_name} ({sv:g}) exceeds {hard_name} ({hv:g})")

    for key, c in doc["constants"].items():
        if not _is_bin_axis(c["name"], c["kind"]):
            continue
        arr = values_override[key] if (values_override and key in values_override) else c["value"]
        if any(arr[i] > arr[i + 1] for i in range(len(arr) - 1)):
            msg = f"axis {c['name']} is not monotonically non-decreasing"
            if values_override is not None and key in values_override:
                errors.append(msg)
            else:
                warnings.append(msg)
    return errors, warnings


def _detect_family(signature: str | None) -> str:
    if not signature:
        return "unknown"
    low = signature.lower()
    if "rusefi" in low:
        return "rusEFI"
    if "speeduino" in low:
        return "Speeduino"
    if "ms2extra" in low or "msii" in low or "microsquirt" in low or re.search(r"(?<![a-z0-9])ms2", low):
        return "MegaSquirt-2 / MicroSquirt"
    if re.search(r"(?<![a-z0-9])ms3", low):
        return "MegaSquirt-3"
    if "msns" in low or "megasquirt" in low:
        return "MegaSquirt-1"
    return "TunerStudio-compatible"


def verify_msq(raw: bytes, *, ini_data: bytes | None = None) -> dict[str, Any]:
    """Verify structure, array shapes, cross-field checks, and optional INI parity."""
    ini = parse_tunerstudio_ini(ini_data) if ini_data is not None else None
    doc = _parse_msq_doc(raw)
    errors = list(doc["errors"])
    warnings = list(doc["warnings"])
    cf_err, cf_warn = _check_cross_field(doc)
    errors.extend(cf_err)
    warnings.extend(cf_warn)

    msq_sig = doc["version_info"].get("signature")
    ini_sig = ini["signature"] if ini else None
    sig_match: bool | None = None
    if ini is not None and msq_sig is not None and ini_sig is not None:
        sig_match = msq_sig == ini_sig
        if not sig_match:
            errors.append(f"signature mismatch: MSQ={msq_sig!r}, INI={ini_sig!r}")
    if ini is not None and ini["n_pages"] is not None and doc["declared_npages"] is not None:
        if ini["n_pages"] != doc["declared_npages"]:
            warnings.append(
                f"nPages differs: MSQ={doc['declared_npages']}, INI={ini['n_pages']}"
            )

    return {
        "ok": len(errors) == 0,
        "format": "tunerstudio-msq",
        "family": _detect_family(msq_sig),
        "signature": msq_sig,
        "file_format": doc["version_info"].get("fileFormat"),
        "firmware_info": doc["version_info"].get("firmwareInfo"),
        "encoding": doc["encoding"],
        "size_bytes": len(raw),
        "sha256": doc["sha256"],
        "page_count": len(doc["pages"]),
        "declared_npages": doc["declared_npages"],
        "constant_count": len(doc["constants"]),
        "editable_count": sum(1 for c in doc["constants"].values() if c["editable"]),
        "readonly_count": sum(1 for c in doc["constants"].values() if not c["editable"]),
        "pc_variable_count": len(doc["pc_variables"]),
        "ini_loaded": ini is not None,
        "ini_signature": ini_sig,
        "ini_signature_match": sig_match,
        "ini_constant_count": ini["constant_count"] if ini is not None else 0,
        "errors": errors,
        "warnings": warnings,
        "hardware_tested": False,
        "flash_ready": False,
        "upstream_source": UPSTREAM_SOURCE,
    }


def _summarize_constant(c: dict[str, Any], include_values: bool) -> dict[str, Any]:
    out: dict[str, Any] = {
        "name": c["name"],
        "page": c["page"],
        "kind": c["kind"],
        "editable": c["editable"],
    }
    if c["units"] is not None:
        out["units"] = c["units"]
    if c["digits"] is not None:
        out["digits"] = c["digits"]
    if c["kind"] in ("vector", "matrix"):
        out["rows"] = c["rows"]
        out["cols"] = c["cols"]
        vals: list[float] = c["value"]
        out["min"] = min(vals)
        out["max"] = max(vals)
        if include_values:
            out["values"] = [
                vals[r * c["cols"] : (r + 1) * c["cols"]] for r in range(c["rows"])
            ] if c["kind"] == "matrix" else list(vals)
    else:
        out["value"] = c["value"]
    return out


def inspect_msq(
    raw: bytes,
    source_path: str | None = None,
    *,
    constant_name: str | None = None,
    page: int | None = None,
    kind: str | None = None,
    editable_only: bool = False,
    ini_data: bytes | None = None,
) -> dict[str, Any]:
    """Read-only inspection of a TunerStudio ``.msq`` file."""
    doc = _parse_msq_doc(raw)
    ver = verify_msq(raw, ini_data=ini_data)
    items: list[dict[str, Any]] = []
    for (_, name), c in sorted(doc["constants"].items(), key=lambda kv: (kv[0][0], kv[0][1].lower())):
        if constant_name is not None and name != constant_name:
            continue
        if page is not None and c["page"] != page:
            continue
        if kind is not None and c["kind"] != kind:
            continue
        if editable_only and not c["editable"]:
            continue
        items.append(_summarize_constant(c, include_values=(constant_name is not None)))
    if constant_name is not None and not items:
        raise TunerStudioMsqError(f"constant {constant_name!r} not found")
    return {
        "path": source_path,
        "identity": {
            "family": ver["family"],
            "signature": ver["signature"],
            "firmware_info": ver["firmware_info"],
            "file_format": ver["file_format"],
            "encoding": doc["encoding"],
        },
        "bibliography": doc["bibliography"],
        "verification": ver,
        "pages": [doc["pages"][k] for k in sorted(doc["pages"])],
        "pc_variable_count": len(doc["pc_variables"]),
        "settings_count": doc["settings_count"],
        "user_comments_count": doc["user_comments_count"],
        "constants": items,
    }


def diff_msq(raw_a: bytes, raw_b: bytes) -> dict[str, Any]:
    """Compare two TunerStudio ``.msq`` files by ``(page, constant name)``."""
    doc_a = _parse_msq_doc(raw_a)
    doc_b = _parse_msq_doc(raw_b)
    all_keys = sorted(set(doc_a["constants"]) | set(doc_b["constants"]))
    changes: list[dict[str, Any]] = []
    only_a: list[str] = []
    only_b: list[str] = []
    for key in all_keys:
        label = f"p{key[0]}:{key[1]}"
        if key not in doc_b["constants"]:
            only_a.append(label)
        elif key not in doc_a["constants"]:
            only_b.append(label)
        else:
            ca = doc_a["constants"][key]
            cb = doc_b["constants"][key]
            if ca["value"] != cb["value"]:
                if ca["kind"] in ("vector", "matrix") and cb["kind"] == ca["kind"]:
                    diff_cells = sum(1 for x, y in zip(ca["value"], cb["value"]) if x != y)
                    changes.append({
                        "page": key[0],
                        "name": key[1],
                        "kind": ca["kind"],
                        "editable": ca["editable"],
                        "changed_cells": diff_cells,
                        "total_cells": len(ca["value"]),
                    })
                else:
                    changes.append({
                        "page": key[0],
                        "name": key[1],
                        "kind": ca["kind"],
                        "editable": ca["editable"],
                        "before": ca["value"],
                        "after": cb["value"],
                    })
    return {
        "sha256_a": doc_a["sha256"],
        "sha256_b": doc_b["sha256"],
        "signature_a": doc_a["version_info"].get("signature"),
        "signature_b": doc_b["version_info"].get("signature"),
        "identical_bytes": raw_a == raw_b,
        "change_count": len(changes),
        "changes": changes,
        "only_in_a": only_a,
        "only_in_b": only_b,
    }


def _check_ini_numeric_bounds(name: str, val: float, idef: dict[str, Any] | None) -> None:
    if not idef:
        return
    lo = idef.get("min")
    hi = idef.get("max")
    if lo is not None and val < float(lo):
        raise TunerStudioMsqError(f"{name}={val} is below INI minimum {lo}")
    if hi is not None and val > float(hi):
        raise TunerStudioMsqError(f"{name}={val} exceeds INI maximum {hi}")


def apply_msq_edits(
    raw: bytes,
    edits: list[dict[str, Any]],
    *,
    ini_data: bytes | None = None,
    expected_source_sha256: str | None = None,
) -> tuple[dict[str, Any], bytes]:
    """Validate and apply bounded span-preserving edits to a TunerStudio ``.msq``."""
    if not isinstance(edits, list):
        raise TunerStudioMsqError("edits must be a JSON list of edit objects")
    ini = parse_tunerstudio_ini(ini_data) if ini_data is not None else None
    doc = _parse_msq_doc(raw)
    if doc["errors"]:
        raise TunerStudioMsqError(f"refusing structurally invalid MSQ: {doc['errors'][0]}")
    if expected_source_sha256 is not None:
        exp = expected_source_sha256.strip().lower()
        if doc["sha256"] != exp:
            raise TunerStudioMsqError(f"source SHA-256 mismatch: expected {exp}, got {doc['sha256']}")

    msq_sig = doc["version_info"].get("signature")
    if ini is not None and ini["signature"] is not None and msq_sig is not None:
        if ini["signature"] != msq_sig:
            raise TunerStudioMsqError(
                f"INI signature mismatch: MSQ={msq_sig!r}, INI={ini['signature']!r}"
            )

    allowed_edit_keys = {"name", "page", "value", "row", "col", "index", "cells", "values"}
    updated_values: dict[tuple[int, str], Any] = {}
    applied: list[dict[str, Any]] = []

    for idx, item in enumerate(edits):
        if not isinstance(item, dict):
            raise TunerStudioMsqError(f"edit[{idx}] must be an object")
        extra = set(item) - allowed_edit_keys
        if extra:
            raise TunerStudioMsqError(f"edit[{idx}] has unknown fields: {sorted(extra)}")
        name = item.get("name")
        if not isinstance(name, str) or not name:
            raise TunerStudioMsqError(f"edit[{idx}].name must be a non-empty string")
        pages_for_name = doc["by_name"].get(name)
        if not pages_for_name:
            raise TunerStudioMsqError(f"constant {name!r} not found in MSQ")
        if "page" in item and item["page"] is not None:
            pnum = item["page"]
            if isinstance(pnum, bool) or not isinstance(pnum, int) or pnum not in pages_for_name:
                raise TunerStudioMsqError(f"constant {name!r} not found on page {pnum!r}")
        elif len(pages_for_name) == 1:
            pnum = pages_for_name[0]
        else:
            raise TunerStudioMsqError(
                f"constant {name!r} appears on multiple pages {pages_for_name}; specify 'page'"
            )
        key = (pnum, name)
        c = doc["constants"][key]
        if not c["editable"]:
            raise TunerStudioMsqError(f"constant {name!r} is read-only for safety")
        idef = _resolve_ini_def(ini, name, c["units"], pnum)

        if c["kind"] in ("vector", "matrix"):
            rows: int = c["rows"]
            cols: int = c["cols"]
            arr = list(updated_values[key] if key in updated_values else c["value"])
            changed_cells = 0
            if "values" in item:
                if any(k in item for k in ("value", "row", "col", "index", "cells")):
                    raise TunerStudioMsqError(f"edit[{idx}] ({name}): 'values' cannot be combined with cell keys")
                raw_vals = item["values"]
                if c["kind"] == "matrix":
                    if not isinstance(raw_vals, list) or len(raw_vals) != rows:
                        raise TunerStudioMsqError(f"{name}: expected {rows} rows")
                    flat: list[float] = []
                    for r, rv in enumerate(raw_vals):
                        if not isinstance(rv, list) or len(rv) != cols:
                            raise TunerStudioMsqError(f"{name}: row {r} expected {cols} cols")
                        for cv in rv:
                            if isinstance(cv, bool) or not isinstance(cv, (int, float)) or not math.isfinite(float(cv)):
                                raise TunerStudioMsqError(f"{name}: non-finite numeric cell")
                            fv = float(cv)
                            _check_ini_numeric_bounds(name, fv, idef)
                            flat.append(fv)
                else:
                    if not isinstance(raw_vals, list) or len(raw_vals) != rows * cols:
                        raise TunerStudioMsqError(f"{name}: expected {rows * cols} values")
                    flat = []
                    for cv in raw_vals:
                        if isinstance(cv, bool) or not isinstance(cv, (int, float)) or not math.isfinite(float(cv)):
                            raise TunerStudioMsqError(f"{name}: non-finite numeric entry")
                        fv = float(cv)
                        _check_ini_numeric_bounds(name, fv, idef)
                        flat.append(fv)
                changed_cells = sum(1 for a, b in zip(arr, flat) if a != b)
                arr = flat
            elif "cells" in item:
                if any(k in item for k in ("value", "row", "col", "index")):
                    raise TunerStudioMsqError(f"edit[{idx}] ({name}): 'cells' cannot be combined with single-cell keys")
                cells = item["cells"]
                if not isinstance(cells, list) or not cells:
                    raise TunerStudioMsqError(f"{name}: 'cells' must be a non-empty list")
                for ci in cells:
                    if not isinstance(ci, list) or len(ci) != 3:
                        raise TunerStudioMsqError(f"{name}: each cell must be [row, col, value]")
                    r, col, cv = ci
                    if isinstance(r, bool) or isinstance(col, bool) or not isinstance(r, int) or not isinstance(col, int):
                        raise TunerStudioMsqError(f"{name}: row/col must be integers")
                    if not (0 <= r < rows and 0 <= col < cols):
                        raise TunerStudioMsqError(f"{name}: ({r}, {col}) out of bounds {rows}x{cols}")
                    if isinstance(cv, bool) or not isinstance(cv, (int, float)) or not math.isfinite(float(cv)):
                        raise TunerStudioMsqError(f"{name}: non-finite cell value")
                    fv = float(cv)
                    _check_ini_numeric_bounds(name, fv, idef)
                    pos = r * cols + col
                    if arr[pos] != fv:
                        changed_cells += 1
                    arr[pos] = fv
            else:
                if "value" not in item:
                    raise TunerStudioMsqError(f"edit[{idx}] ({name}) missing 'value', 'cells', or 'values'")
                cv = item["value"]
                if isinstance(cv, bool) or not isinstance(cv, (int, float)) or not math.isfinite(float(cv)):
                    raise TunerStudioMsqError(f"{name}: non-finite value")
                fv = float(cv)
                _check_ini_numeric_bounds(name, fv, idef)
                if "index" in item and c["kind"] == "vector":
                    pos = item["index"]
                    if isinstance(pos, bool) or not isinstance(pos, int) or not (0 <= pos < rows * cols):
                        raise TunerStudioMsqError(f"{name}: index {pos!r} out of range 0..{rows * cols - 1}")
                else:
                    row_v = item.get("row")
                    col_v = item.get("col")
                    if (
                        isinstance(row_v, bool)
                        or isinstance(col_v, bool)
                        or not isinstance(row_v, int)
                        or not isinstance(col_v, int)
                    ):
                        raise TunerStudioMsqError(f"{name}: integer 'row' and 'col' are required")
                    if not (0 <= row_v < rows and 0 <= col_v < cols):
                        raise TunerStudioMsqError(f"{name}: ({row_v}, {col_v}) out of bounds {rows}x{cols}")
                    pos = row_v * cols + col_v
                if arr[pos] != fv:
                    changed_cells += 1
                arr[pos] = fv
            updated_values[key] = arr
            applied.append({"page": pnum, "name": name, "kind": c["kind"], "changed_cells": changed_cells})
        elif c["kind"] == "scalar":
            if any(k in item for k in ("row", "col", "index", "cells", "values")):
                raise TunerStudioMsqError(f"edit[{idx}] ({name}): scalar edit does not accept array keys")
            if "value" not in item:
                raise TunerStudioMsqError(f"edit[{idx}] ({name}) missing 'value'")
            cv = item["value"]
            if isinstance(cv, bool) or not isinstance(cv, (int, float)) or not math.isfinite(float(cv)):
                raise TunerStudioMsqError(f"{name}: expects finite numeric value")
            fv = float(cv)
            _check_ini_numeric_bounds(name, fv, idef)
            before = updated_values[key] if key in updated_values else c["value"]
            updated_values[key] = fv
            applied.append({"page": pnum, "name": name, "kind": "scalar", "before": before, "after": fv, "changed": fv != before})
        else:
            if any(k in item for k in ("row", "col", "index", "cells", "values")):
                raise TunerStudioMsqError(f"edit[{idx}] ({name}): string/enum edit does not accept array keys")
            if "value" not in item or not isinstance(item["value"], str):
                raise TunerStudioMsqError(f"{name}: expects a string value")
            sv = item["value"]
            if '"' in sv:
                raise TunerStudioMsqError(f"{name}: double quotes are not permitted inside string constant")
            if idef and idef["kind"] == "bits" and not idef.get("has_macro") and idef.get("options"):
                if sv not in idef["options"] or sv.upper() == "INVALID":
                    raise TunerStudioMsqError(f"{name}={sv!r} is not a valid INI option")
            if idef and idef["kind"] == "string" and idef.get("max_len") is not None:
                if len(sv.encode("latin-1", errors="replace")) > int(idef["max_len"]):
                    raise TunerStudioMsqError(f"{name} exceeds INI max length {idef['max_len']}")
            before = updated_values[key] if key in updated_values else c["value"]
            updated_values[key] = sv
            applied.append({"page": pnum, "name": name, "kind": "string", "before": before, "after": sv, "changed": sv != before})

    cf_err, cf_warn = _check_cross_field(doc, updated_values)
    if cf_err:
        raise TunerStudioMsqError("edited MSQ violates invariant: " + "; ".join(cf_err))

    replacements: list[tuple[_XmlElem, str]] = []
    for key, new_val in updated_values.items():
        c = doc["constants"][key]
        if new_val == c["value"]:
            continue
        idef = _resolve_ini_def(ini, c["name"], c["units"], key[0])
        digits = c["digits"] if c["digits"] is not None else (idef.get("digits") if idef else None)
        if c["kind"] in ("vector", "matrix"):
            formatted = _format_grid(new_val, c["rows"], c["cols"], digits, c["raw_inner"])
        elif c["kind"] == "scalar":
            formatted = _fmt_num(float(new_val), digits)
        else:
            escaped = _xml_escape(str(new_val))
            formatted = f'"{escaped}"' if c["quoted"] else escaped
        replacements.append((c["elem"], formatted))

    out_bytes = (
        encode_xml_text(apply_xml_span_edits(doc["text"], replacements), doc["encoding"], doc["bom"])
        if replacements
        else raw
    )
    if replacements:
        _parse_msq_doc(out_bytes)

    meta = {
        "format": "tunerstudio-msq",
        "identity": {
            "family": _detect_family(msq_sig),
            "signature": msq_sig,
            "file_format": doc["version_info"].get("fileFormat"),
        },
        "source_sha256": doc["sha256"],
        "output_sha256": _sha(out_bytes),
        "source_size_bytes": len(raw),
        "output_size_bytes": len(out_bytes),
        "payload_identical_to_source": out_bytes == raw,
        "edit_count": len(applied),
        "changed_constant_count": len(replacements),
        "edits": applied,
        "ini_loaded": ini is not None,
        "warnings": list(dict.fromkeys(doc["warnings"] + cf_warn)),
        "writes_file": False,
        "hardware_tested": False,
        "flash_ready": False,
        "upstream_source": UPSTREAM_SOURCE,
    }
    return meta, out_bytes


def format_inspect_text(report: dict[str, Any]) -> str:
    """Render a compact human-readable summary of :func:`inspect_msq`."""
    ver = report["verification"]
    lines = [
        f"TunerStudio MSQ: {ver['family']} ({ver['size_bytes']} B, "
        f"{ver['page_count']} pages, {ver['constant_count']} constants, "
        f"{ver['editable_count']} editable, ok={ver['ok']})",
        f"Signature: {ver['signature']}",
        f"SHA-256:   {ver['sha256']}",
    ]
    for w in ver.get("warnings", []):
        lines.append(f"WARN:      {w}")
    for e in ver.get("errors", []):
        lines.append(f"ERROR:     {e}")
    return "\n".join(lines)


def load_edits_arg(raw_arg: str) -> list[dict[str, Any]]:
    """Parse ``--edits`` CLI argument (JSON file path or inline JSON list)."""
    p = Path(raw_arg)
    text = p.read_text(encoding="utf-8") if p.is_file() else raw_arg
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise TunerStudioMsqError(f"invalid --edits JSON: {exc}") from exc
    if not isinstance(data, list):
        raise TunerStudioMsqError("--edits must decode to a JSON list")
    return data
