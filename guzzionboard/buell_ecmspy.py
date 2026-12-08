"""Decode EcmSpy's Buell databases — live frame rows and EEPROM parameters.

The data comes from ``guzzionboard/catalog/ecmspy_buell.json``, extracted
from the EcmSpy Mono installer by ``scripts/extract_ecmspy_catalog.py``; the
provenance and SHA-256 pin live there and in ``docs/BUELL_DDFI_RESEARCH.md``.

Two independent decoders, both offline and both read-only:

* ``decode_payload`` — one live runtime frame (``C`` request) against the
  ``rtdata.xml`` offset table for the ECM's DDFI family: parameter values
  with their scale/translate, fault bytes with their bit texts, and every
  row that does not fit inside the frame *listed as missing* rather than
  guessed or truncated.
* ``decode_eeprom`` — a flat EEPROM image against the dataset's
  ``eeoffsets`` table: single values, map cells from explicit dimensions/stride, array cells (or raw hex when
  array boundaries cannot be derived), stored-error flag
  bytes with DTC texts, and strings. Offsets are in the flat image EcmSpy
  itself writes: normal pages ascending, page zero last. A negative offset
  counts from the end of the *full* image — the EcmDroid/XBTune lineage
  defines it that way — so it is only resolved when page zero is present;
  otherwise the row reports ``page_zero_missing`` instead of reading a
  different variable out of the tail of the last normal page.

Validation status (project owner's policy, 2026-12-04): the tables and bit
conventions decoded here are EcmSpy's own field-used data, consumed the same
way by EcmDroid and XBTune, so data verified in the source applications is
considered validated. Both decoders report that basis in ``validation``.
The status covers the tables and the decode against them — not the serial
transport integration (still synthetic-tested) and not fitment, checksum
or flash authorization.

This module imports nothing from the rest of the package (standard library
only) so ``buell_ddfi`` and ``buell_epr`` can share it without a cycle.
EcmSpy's own ``- not found -`` placeholder rows are dropped everywhere.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

CATALOG_PATH = (
    Path(__file__).resolve().parent
    / "catalog"
    / "ecmspy_buell.json"
)

#: EcmSpy writes this placeholder for parameters it could not map.
JUNK_PARAM = "- not found -"

#: Validation basis reported by both decodes. The rows are EcmSpy's own
#: database content, field-used by EcmSpy and by the EcmDroid/XBTune lineage
#: that reads the same tables and conventions (bit1 = LSB is corroborated by
#: EcmDroid's ``TestECM`` and XBTune's ``ecmdroid.toml``). Per the project
#: owner's policy (2026-12-04), that cross-application field use counts as
#: validation; ``tests/test_buell_ecmspy.py`` pins the decode to the tables.
VALIDATION = (
    "validated by source-application field use (EcmSpy, EcmDroid, XBTune); "
    "GuzziOnBoard decode pinned to the extracted tables by tests"
)

#: Frame layout: bytes 0..6 are SOH/SRC/DST/LEN/EOH/..., payload starts at 7
#: (confirmed by rtdata's header rows living at offsets 0..6).
_FRAME_HEADER_BYTES = 7

_DATA: dict[str, Any] | None = None


def load_catalog() -> dict[str, Any]:
    """The parsed catalog, loaded once and cached for the process."""
    global _DATA
    if _DATA is None:
        with CATALOG_PATH.open(encoding="utf-8") as handle:
            _DATA = json.load(handle)
    return _DATA


def _key(version: str) -> str:
    """The five-character ECM name out of a version string or ECM ID."""
    name = str(version).strip().upper()[:5]
    if len(name) != 5:
        raise ValueError(f"Not an ECM version or ID: {version!r}")
    return name


def ecm_row(version: str) -> dict[str, Any]:
    """The ``files.xml`` registry row for this ECM (name or version string)."""
    name = _key(version)
    for row in load_catalog()["ecms"]:
        if row.get("name") == name:
            return row
    raise ValueError(f"No EcmSpy ECM registry entry for {name}.")


def family_of(version: str) -> str:
    """The DDFI family ('DDFI', 'DDFI-2', 'DDFI-3') this ECM talks."""
    return str(ecm_row(version)["ddfi"])


def _dataset(version: str) -> dict[str, Any]:
    """The dataset table for this ECM, through the dbfile alias when needed.

    ``files.xml`` lets several ECM names share one dataset (BUEJA reads
    BUEKA's table, B3R1D reads BUE1D's); a dataset file that exists under
    the ECM's own name wins over the alias, so B2RIB decodes with B2RIB's
    own rows rather than the BUEIB table its registry row points at.
    """
    name = _key(version)
    datasets = load_catalog()["datasets"]
    if name in datasets:
        return datasets[name]
    return datasets[str(ecm_row(name)["dbfile"])]


def _fault_rows(family: str) -> dict[str, dict[str, Any]]:
    """rtdata ``bits`` rows for one family, keyed by row name."""
    bits = load_catalog()["rtdata"]["bits"]
    return {
        row["name"]: row
        for row in bits
        if row.get("ddfi") == family
    }


def _set_bits(row: dict[str, Any] | None) -> list[dict[str, Any]]:
    """The set-bit entries (bit, text, dtc) for a ``bits`` row's raw byte."""
    if row is None:
        return []
    out = []
    for bit in range(1, 9):
        text = row.get(f"bit{bit}")
        if not text:
            continue
        item: dict[str, Any] = {"bit": bit, "text": text}
        dtc = row.get(f"dtc{bit}")
        if dtc:
            item["dtc"] = dtc
        out.append(item)
    return out


def _raw(data: bytes, start: int, size: int) -> int:
    return int.from_bytes(data[start : start + size], "little")


def _scaled(raw: int, scale: float, translate: float) -> float:
    value = raw * (scale if scale else 1.0) + translate
    # EcmSpy's scales are decimal; keep the readable form.
    return round(value, 6)


def _num(row: dict[str, Any], field: str, default: float = 0.0) -> float:
    try:
        return float(row.get(field) or default)
    except (TypeError, ValueError):
        return default


# --------------------------------------------------------------------------
# Live frame
# --------------------------------------------------------------------------

def decode_payload(version: str, data: bytes) -> dict[str, Any]:
    """Decode one runtime payload against the ECM family's frame table.

    Rows whose bytes lie past the end of ``data`` are collected under
    ``missing`` with the offset they would have needed; nothing is padded,
    truncated or invented. Header rows (frame offsets 0..6) are not payload
    parameters and are skipped.
    """
    if not isinstance(data, (bytes, bytearray)):
        raise ValueError("Runtime payload must be bytes.")
    data = bytes(data)
    ecm = ecm_row(version)
    family = str(ecm["ddfi"])
    faults = _fault_rows(family)

    params: list[dict[str, Any]] = []
    missing: list[dict[str, Any]] = []
    for row in load_catalog()["rtdata"]["rtoffsets"]:
        if row.get("ddfi") != family:
            continue
        offset = int(row.get("offset") or 0)
        if offset < _FRAME_HEADER_BYTES:
            continue                    # SOH/SRC/DST/LEN/EOH header fields
        size = int(row.get("size") or 1)
        start = offset - _FRAME_HEADER_BYTES
        entry: dict[str, Any] = {
            "name": row.get("name") or "",
            "offset": offset,
            "start": start,
            "size": size,
            "type": row.get("type") or "",
        }
        if start + size > len(data):
            missing.append(entry)
            continue
        raw = _raw(data, start, size)
        entry["raw"] = raw
        scale = _num(row, "scale", 1.0)
        translate = _num(row, "translate", 0.0)
        units = row.get("units") or ""
        if units:
            entry["units"] = units
        kind = (row.get("type") or "").lower()
        if kind in ("bitfield", "bits"):
            fault = faults.get(str(row.get("name") or ""))
            entry["set_bits"] = [
                item for item in _set_bits(fault)
                if raw & (1 << (item["bit"] - 1))
            ]
        else:
            entry["value"] = _scaled(raw, scale, translate)
        params.append(entry)

    def fault_list(prefix: str) -> list[dict[str, Any]]:
        out = []
        for name, fault in sorted(faults.items()):
            if not name.startswith(prefix):
                continue
            byte_index = int(name.rsplit(" ", 1)[-1])
            offset = int(fault.get("offset") or 0)
            if offset < _FRAME_HEADER_BYTES or offset - _FRAME_HEADER_BYTES >= len(data):
                continue
            raw = data[offset - _FRAME_HEADER_BYTES]
            out.append({
                "name": name,
                "byte": byte_index,
                "raw": raw,
                "set_bits": [
                    item for item in _set_bits(fault)
                    if raw & (1 << (item["bit"] - 1))
                ],
            })
        return out

    return {
        "ecm": ecm.get("name") or "",
        "family": family,
        "length": len(data),
        "validation": VALIDATION,
        "params": params,
        "missing": missing,
        "current": fault_list("Current Errors Byte"),
        "stored": fault_list("Stored Errors Byte"),
        "flags": fault_list("Flags Byte"),
    }


# --------------------------------------------------------------------------
# EEPROM image
# --------------------------------------------------------------------------

def decode_eeprom(
    version: str,
    image: bytes,
    page_zero: bool | None = None,
) -> dict[str, Any]:
    """Decode a flat EEPROM image against the dataset's ``eeoffsets`` table.

    ``page_zero`` says whether ``image`` ends with page zero. ``None``
    infers it from the catalog: an image as long as the ECM's ``xsize``
    carries page zero where the layout has one. Negative offsets then
    resolve as ``len(image) + offset`` (end-relative, the full image
    layout); without page zero they report ``unavailable:
    page_zero_missing``. Positive offsets are direct indices and report
    ``unavailable: out_of_bounds`` past the image — every positive row in
    the catalog fits inside its ECM's normal ``size``, which
    ``tests/test_buell_ecmspy.py`` pins.
    """
    if not isinstance(image, (bytes, bytearray)):
        raise ValueError("EEPROM image must be bytes.")
    image = bytes(image)
    ecm = ecm_row(version)
    family = str(ecm["ddfi"])
    normal_size = int(ecm.get("size") or 0)
    full_size = int(ecm.get("xsize") or normal_size)
    if page_zero is None:
        page_zero = full_size > normal_size and len(image) == full_size

    faults = _fault_rows(family)
    # EcmSpy spells the EEPROM flag rows "Stored Error Byte N" while the
    # frame table calls the same bits "Stored Errors Byte N"; map one to
    # the other so the DTC texts are shared instead of duplicated.
    faults_by_param: dict[str, dict[str, Any]] = {}
    for name, row in faults.items():
        faults_by_param[name] = row
        if name.startswith("Stored Errors Byte "):
            faults_by_param[
                name.replace("Stored Errors Byte ", "Stored Error Byte ")
            ] = row

    params: list[dict[str, Any]] = []
    dropped_junk = 0
    for row in _dataset(version)["eeoffsets"]:
        name = row.get("name") or ""
        if name == JUNK_PARAM:
            dropped_junk += 1
            continue
        kind = row.get("type") or ""
        size = int(row.get("size") or 0)
        elements = int(row.get("elements") or 1)
        offset = int(row.get("offset") or 0)
        entry: dict[str, Any] = {
            "name": name,
            "type": kind,
            "offset": offset,
            "size": size,
            "elements": elements,
        }
        if offset < 0:
            if not page_zero:
                entry["unavailable"] = "page_zero_missing"
                params.append(entry)
                continue
            start = len(image) + offset
        else:
            start = offset
        if start < 0 or start + size > len(image):
            entry["unavailable"] = "out_of_bounds"
            params.append(entry)
            continue
        entry["start"] = start
        raw_bytes = image[start : start + size]

        if kind == "String":
            entry["text"] = raw_bytes.decode("latin1").rstrip("\x00")
        elif kind == "Bits":
            raw = raw_bytes[0] if size else 0
            entry["raw"] = raw
            fault = faults_by_param.get(name)
            set_bits: list[dict[str, Any]] = []
            if fault is not None and size == 1:
                for item in _set_bits(fault):
                    if raw & (1 << (item["bit"] - 1)):
                        set_bits.append(item)
            entry["set_bits"] = set_bits
        elif kind == "Map":
            # Map dimensions/stride own cell boundaries, not the generic
            # 'elements' field (BUE3D declares 1 for an entire 180/320-cell map).
            # Preserve that declaration separately; never decode the whole map
            # as a scalar or mistake row padding for cells.
            rows = int(row.get("rows") or 0)
            cols = int(row.get("cols") or 0)
            width = int(row.get("elemsize") or 0)
            skip = int(row.get("skip") or 0)
            entry["raw_hex"] = raw_bytes.hex().upper()
            if (rows <= 0 or cols <= 0 or width not in (1, 2, 4)
                    or skip < 0 or rows * (cols + skip) * width != size):
                entry["unavailable"] = "map_storage_declaration_conflict"
            else:
                stride = (cols + skip) * width
                scale = _num(row, "scale", 1.0)
                translate = _num(row, "translate", 0.0)
                entry.update(rows=rows, cols=cols, element_bytes=width,
                             row_stride_bytes=stride,
                             declared_elements=elements,
                             computed_cells=rows * cols,
                             element_count_agrees=elements == rows * cols)
                entry["values"] = [
                    _scaled(_raw(raw_bytes, r * stride + c * width, width), scale, translate)
                    for r in range(rows) for c in range(cols)
                ]
                entry["units"] = row.get("units") or ""
        elif elements > 1 and size % elements == 0:
            stride = size // elements
            scale = _num(row, "scale", 1.0)
            translate = _num(row, "translate", 0.0)
            entry["values"] = [
                _scaled(_raw(raw_bytes, i * stride, stride), scale, translate)
                for i in range(elements)
            ]
            entry["raw_hex"] = raw_bytes.hex().upper()
        elif elements > 1:
            # The declared element count does not divide the size (B2RIB
            # maps declare 156 elements over e.g. 168 bytes). Cell
            # boundaries cannot be derived, so the bytes are reported raw.
            entry["raw_hex"] = raw_bytes.hex().upper()
        else:
            raw = _raw(raw_bytes, 0, size)
            entry["raw"] = raw
            scale = _num(row, "scale", 1.0)
            translate = _num(row, "translate", 0.0)
            entry["value"] = _scaled(raw, scale, translate)
            units = row.get("units") or ""
            if units:
                entry["units"] = units

        if row.get("remarks"):
            entry["remarks"] = row["remarks"]
        params.append(entry)

    return {
        "ecm": ecm.get("name") or "",
        "family": family,
        "page_zero": bool(page_zero),
        "normal_size": normal_size,
        "full_size": full_size,
        "image_size": len(image),
        "validation": VALIDATION,
        "params": params,
        "dropped_junk": dropped_junk,
    }
