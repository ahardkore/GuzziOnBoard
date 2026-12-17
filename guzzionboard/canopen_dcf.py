"""Clean-room, stdlib-only offline codec for CANopen CiA 306 ``.dcf`` files.

Supports Device Configuration Files (``.dcf``) produced by Sevcon / BorgWarner
Gen4 DVT (used on Zero Motorcycles S/SR/DS/DSR/FX/FXS/FXE Gen 1–2, Brammo /
Victory Empulse, Tacita, Electric Motion, and MotoStudent electric bikes),
Curtis CANopen controllers, and standard CiA 306 CANopen devices.

Design & safety invariants:
* **Byte-span preserving**: replaces only the value slice on edited
  ``ParameterValue=`` lines, preserving CRLF/LF endings, UTF-8 / Latin-1
  comments, ``;SEVCONFIELD`` metadata, untouched objects, hex prefix/case, and
  zero-pad width. A no-op edit yields the exact input SHA-256.
* **Signed two's-complement hex**: CiA 306 signed integer ``DataType`` entries
  (2 = INT8, 3 = INT16, 4 = INT32, 21 = INT64) stored with ``0x`` hex in Sevcon
  ``.dcf`` files use two's complement (e.g. ``0xfda8`` = ``-600`` for INT16).
  Values are decoded to signed integers, validated against ``LowLimit`` /
  ``HighLimit`` and the ``DataType`` range, and re-encoded in matching style.
* **No silent clamping**: out-of-range edits are rejected.
* **Read-only guards**: ``ro``/``const``/``wo`` access types, non-VAR object
  types, ``ObjFlags`` write-refuse bit (``0x1``), ``$NODEID`` expressions,
  non-integer types, array/record ``sub0`` entry counts, mandatory CiA 301
  identity/bootloader ranges (``0x1000..0x1018``, ``0x1F80..0x1FFF``), and
  password/security/checksum/ROM/NVM/serial objects stay read-only.
* **No in-file checksum**: verified across real Sevcon Gen4 DVT exports where
  parameter-only changes alter solely ``ParameterValue=`` lines. On-controller
  read-only checksums (e.g. ``0x5620`` ``CONFIG_CHECKSUM``) are recomputed by
  the controller when a DCF is downloaded via DVT/CANopen.
* **Offline only**: never opens a CAN or serial interface
  (``hardware_tested = False``).

References:
* CiA 306-1 (Electronic data sheet & device configuration file specification).
* ``Daxbot/node-canopen-eds`` (MIT, commit ``696832e0b4c24b4d1a2b9be946b91d779b8c5665``,
  reference only; see ``LICENSES/node-canopen-eds-MIT.txt``).
* Verified offline (no files bundled, no code copied) against 6 real Sevcon
  Gen4 ``.dcf`` files (MotoStudent Gen4 Size 6 and ``AC24ls.dcf``) plus generic
  CiA 306 ``.dcf`` samples (``sensor.dcf``, ``ElmoSimplIQ.dcf``).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

FORMAT_ID = "canopen-cia306-dcf"
MAX_DCF_BYTES = 8 * 1024 * 1024

#: CiA 301/306 data type code -> (name, min_int, max_int, bits, signed).
CIA306_DATA_TYPES: dict[int, tuple[str, int | None, int | None, int, bool]] = {
    1: ("BOOLEAN", 0, 1, 1, False),
    2: ("INTEGER8", -128, 127, 8, True),
    3: ("INTEGER16", -32768, 32767, 16, True),
    4: ("INTEGER32", -(1 << 31), (1 << 31) - 1, 32, True),
    5: ("UNSIGNED8", 0, 255, 8, False),
    6: ("UNSIGNED16", 0, 65535, 16, False),
    7: ("UNSIGNED32", 0, (1 << 32) - 1, 32, False),
    8: ("REAL32", None, None, 32, True),
    9: ("VISIBLE_STRING", None, None, 0, False),
    10: ("OCTET_STRING", None, None, 0, False),
    11: ("UNICODE_STRING", None, None, 0, False),
    12: ("TIME_OF_DAY", None, None, 48, False),
    13: ("TIME_DIFFERENCE", None, None, 48, False),
    15: ("DOMAIN", None, None, 0, False),
    17: ("REAL64", None, None, 64, True),
    21: ("INTEGER64", -(1 << 63), (1 << 63) - 1, 64, True),
    27: ("UNSIGNED64", 0, (1 << 64) - 1, 64, False),
}

OBJECT_TYPE_NAMES: dict[int, str] = {
    0: "NULL",
    2: "DOMAIN",
    5: "DEFTYPE",
    6: "DEFSTRUCT",
    7: "VAR",
    8: "ARRAY",
    9: "RECORD",
}

_WRITABLE_ACCESS = frozenset({"rw", "rww", "rwr"})
_RO_NAME_TOKENS = (
    "password",
    "checksum",
    "crc",
    "nvm_format",
    "serial number",
    "serial_number",
    "login",
    "access level",
    "access_level",
    "firmware",
    "bootloader",
    "password_key",
)
_RO_INDICES = frozenset({0x5000, 0x5501, 0x5502, 0x5620})

_SECTION_RE = re.compile(r"^\[([^\]]+)\]$")
_OBJ_ID_RE = re.compile(r"^([0-9A-Fa-f]{4})(?:sub([0-9A-Fa-f]{1,2}))?$")
_HEX_RE = re.compile(r"^(0[xX])([0-9A-Fa-f]+)$")
_DEC_RE = re.compile(r"^[+-]?\d+$")
_SEVCON_TOP_KEYS = frozenset({
    "OBJECT_VERSION",
    "ACCESS_LEVEL",
    "SCALING",
    "UNITS",
    "DESCRIPTION",
    "OBJECT",
    "CATEGORY",
    "NUMBER_FORMAT",
    "WRITE_IN_PREOPERATIONAL_ONLY",
})


class CanopenDcfError(ValueError):
    """Raised when a CANopen ``.dcf`` file or edit request is invalid."""


@dataclass(frozen=True)
class _NumStyle:
    is_hex: bool
    prefix: str = "0x"
    upper: bool = False
    width: int = 0


@dataclass
class DcfObject:
    obj_id: str
    section: str
    index: int
    subindex: int | None
    line_no: int
    fields: dict[str, str]
    pv_span: tuple[int, int] | None
    pv_raw_text: str | None
    pv_count: int
    parameter_name: str
    object_type: int
    data_type: int | None
    access_type: str | None
    obj_flags: int
    raw_value: int | float | None
    style: _NumStyle | None
    is_nodeid_expr: bool
    default_value: int | None
    low_limit: int | None
    high_limit: int | None
    sevcon: dict[str, str] = field(default_factory=dict)
    enums: dict[int, str] = field(default_factory=dict)
    scaling: float | None = None
    editable: bool = False
    readonly_reason: str | None = None
    warnings: list[str] = field(default_factory=list)

    @property
    def scaled_value(self) -> float | None:
        if self.raw_value is None or self.scaling is None:
            return None
        val = self.raw_value * self.scaling
        return round(val, 10) if math.isfinite(val) else None

    def to_summary(self, *, include_description: bool = False) -> dict[str, Any]:
        dt_info = CIA306_DATA_TYPES.get(self.data_type) if self.data_type is not None else None
        out: dict[str, Any] = {
            "id": self.obj_id,
            "section": self.section,
            "index": f"0x{self.index:04X}",
            "subindex": self.subindex,
            "name": self.parameter_name,
            "object_type": OBJECT_TYPE_NAMES.get(self.object_type, str(self.object_type)),
            "data_type": dt_info[0] if dt_info else (str(self.data_type) if self.data_type is not None else None),
            "access_type": self.access_type,
            "raw_text": self.pv_raw_text,
            "raw": self.raw_value,
            "scaled": self.scaled_value,
            "scaling": self.scaling,
            "units": self.sevcon.get("UNITS"),
            "category": self.sevcon.get("CATEGORY"),
            "access_level": int(self.sevcon["ACCESS_LEVEL"]) if self.sevcon.get("ACCESS_LEVEL", "").isdigit() else None,
            "low_limit": self.low_limit,
            "high_limit": self.high_limit,
            "default_value": self.default_value,
            "editable": self.editable,
        }
        if isinstance(self.raw_value, int) and self.raw_value in self.enums:
            out["enum_label"] = self.enums[self.raw_value]
        if self.readonly_reason is not None:
            out["readonly_reason"] = self.readonly_reason
        if self.warnings:
            out["warnings"] = list(self.warnings)
        if include_description:
            if "DESCRIPTION" in self.sevcon:
                out["description"] = self.sevcon["DESCRIPTION"]
            if self.enums:
                out["enums"] = {str(k): v for k, v in sorted(self.enums.items())}
            if "OBJECT" in self.sevcon:
                out["vendor_symbol"] = self.sevcon["OBJECT"]
        return out


@dataclass
class ParsedDcf:
    raw: bytes
    sha256: str
    encoding: str
    line_ending: str
    family: str
    file_info: dict[str, str]
    device_info: dict[str, str]
    commissioning: dict[str, str]
    objects: list[DcfObject]
    by_id: dict[str, DcfObject]
    sevconfield_count: int
    errors: list[str]
    warnings: list[str]


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _decode_bytes(data: bytes) -> tuple[str, str]:
    try:
        return data.decode("utf-8"), "utf-8"
    except UnicodeDecodeError:
        return data.decode("latin-1"), "latin-1"


def normalize_object_id(raw_id: str) -> str:
    """Normalize ``6076``, ``0x6076``, ``4611subA``, ``4611:10``, or ``4611:0xA``."""
    if not isinstance(raw_id, str) or not raw_id.strip():
        raise CanopenDcfError("object id must be a non-empty string")
    s = raw_id.strip()
    if ":" in s:
        parts = s.split(":")
        if len(parts) != 2:
            raise CanopenDcfError(f"invalid object id {raw_id!r}")
        try:
            idx = int(parts[0].strip(), 16)
            sub_s = parts[1].strip()
            sub = int(sub_s, 0)
        except ValueError as exc:
            raise CanopenDcfError(f"invalid object id {raw_id!r}") from exc
        if not (0 <= idx <= 0xFFFF and 0 <= sub <= 0xFF):
            raise CanopenDcfError(f"object id out of range: {raw_id!r}")
        return f"{idx:04X}sub{sub:X}"
    if s.lower().startswith("0x") and "sub" not in s.lower():
        s = s[2:]
    m = _OBJ_ID_RE.fullmatch(s)
    if not m:
        raise CanopenDcfError(f"invalid CANopen object id {raw_id!r}")
    idx = int(m.group(1), 16)
    if m.group(2) is None:
        return f"{idx:04X}"
    return f"{idx:04X}sub{int(m.group(2), 16):X}"


def _parse_int_field(text: str | None) -> int | None:
    if text is None:
        return None
    s = text.strip()
    if not s:
        return None
    try:
        return int(s, 0)
    except ValueError:
        return None


def _parse_param_int(
    text: str, data_type: int
) -> tuple[int | None, _NumStyle | None, str | None]:
    _, lo, hi, bits, signed = CIA306_DATA_TYPES[data_type]
    s = text.strip()
    mh = _HEX_RE.fullmatch(s)
    if mh:
        prefix, digits = mh.group(1), mh.group(2)
        upper = any("A" <= ch <= "F" for ch in digits)
        uval = int(digits, 16)
        if signed:
            limit = 1 << bits
            if uval >= limit:
                return None, None, f"hex value {s!r} exceeds {bits}-bit width"
            val = uval - limit if uval >= (1 << (bits - 1)) else uval
        else:
            val = uval
        style = _NumStyle(is_hex=True, prefix=prefix, upper=upper, width=len(digits))
        if lo is not None and hi is not None and not (lo <= val <= hi):
            return val, style, f"value {val} outside {CIA306_DATA_TYPES[data_type][0]} range [{lo}, {hi}]"
        return val, style, None
    if _DEC_RE.fullmatch(s):
        val = int(s, 10)
        style = _NumStyle(is_hex=False)
        if lo is not None and hi is not None and not (lo <= val <= hi):
            return val, style, f"value {val} outside {CIA306_DATA_TYPES[data_type][0]} range [{lo}, {hi}]"
        return val, style, None
    return None, None, f"non-integer ParameterValue {s!r} for {CIA306_DATA_TYPES[data_type][0]}"


def _format_param_int(val: int, data_type: int, style: _NumStyle) -> str:
    _, _, _, bits, signed = CIA306_DATA_TYPES[data_type]
    if not style.is_hex:
        return str(val)
    if signed and val < 0:
        uval = (1 << bits) + val
    else:
        uval = val
    digits = f"{uval:X}" if style.upper else f"{uval:x}"
    min_w = style.width if style.width > 0 else max(1, (bits + 3) // 4)
    if len(digits) < min_w:
        digits = digits.zfill(min_w)
    return f"{style.prefix}{digits}"


def _classify_editability(obj: DcfObject) -> None:
    if obj.pv_count == 0 or obj.pv_span is None or obj.pv_raw_text is None:
        obj.readonly_reason = "no ParameterValue line"
        return
    if obj.pv_count > 1:
        obj.readonly_reason = "duplicate ParameterValue lines in section"
        return
    if obj.is_nodeid_expr:
        obj.readonly_reason = "$NODEID expression is read-only"
        return
    if obj.object_type != 7:
        obj.readonly_reason = f"ObjectType {obj.object_type} is not VAR (7)"
        return
    if not obj.access_type or obj.access_type.lower() not in _WRITABLE_ACCESS:
        obj.readonly_reason = f"AccessType={obj.access_type or 'missing'} is not writable"
        return
    if obj.obj_flags & 0x1:
        obj.readonly_reason = f"ObjFlags=0x{obj.obj_flags:X} sets write-refuse bit"
        return
    dt_info = CIA306_DATA_TYPES.get(obj.data_type) if obj.data_type is not None else None
    if dt_info is None or dt_info[1] is None or dt_info[2] is None:
        obj.readonly_reason = f"DataType {dt_info[0] if dt_info else obj.data_type} is not an editable integer type"
        return
    if not isinstance(obj.raw_value, int) or obj.style is None:
        obj.readonly_reason = "ParameterValue could not be parsed as an integer"
        return
    if obj.subindex == 0 and obj.parameter_name.strip().lower().startswith("number of entries"):
        obj.readonly_reason = "sub-index 0 entry count is read-only"
        return
    if 0x1000 <= obj.index <= 0x1018 or 0x1F80 <= obj.index <= 0x1FFF:
        obj.readonly_reason = f"mandatory CiA 301 system/identity object 0x{obj.index:04X}"
        return
    if obj.index in _RO_INDICES:
        obj.readonly_reason = f"security/checksum object 0x{obj.index:04X}"
        return
    haystack = f"{obj.parameter_name} {obj.sevcon.get('OBJECT', '')}".lower()
    for tok in _RO_NAME_TOKENS:
        if tok in haystack:
            obj.readonly_reason = f"protected object matching {tok!r}"
            return
    if obj.low_limit is not None and obj.high_limit is not None and obj.low_limit > obj.high_limit:
        obj.readonly_reason = f"inverted limits LowLimit={obj.low_limit} > HighLimit={obj.high_limit}"
        return

    obj.editable = True
    if 0x1019 <= obj.index <= 0x1FFF:
        obj.warnings.append("CANopen communication/PDO profile object (0x1019–0x1FFF)")
    if obj.sevcon.get("WRITE_IN_PREOPERATIONAL_ONLY", "").strip() in ("1", "true", "TRUE", "True"):
        obj.warnings.append("controller requires NMT pre-operational state to write")
    al = obj.sevcon.get("ACCESS_LEVEL", "").strip()
    if al.isdigit() and int(al) >= 4:
        obj.warnings.append(f"Sevcon access level {al} required on live download")


def parse_dcf(raw: bytes) -> ParsedDcf:
    """Parse a raw CANopen CiA 306 ``.dcf`` byte buffer."""
    if not isinstance(raw, (bytes, bytearray)):
        raise CanopenDcfError("DCF input must be bytes")
    data = bytes(raw)
    if not data:
        raise CanopenDcfError("DCF file is empty")
    if len(data) > MAX_DCF_BYTES:
        raise CanopenDcfError(f"DCF file exceeds {MAX_DCF_BYTES} byte limit")
    if b"\x00" in data:
        raise CanopenDcfError("DCF file contains NUL bytes (binary file, not CiA 306 text)")

    _, encoding = _decode_bytes(data)
    crlf_count = data.count(b"\r\n")
    lf_count = data.count(b"\n")
    line_ending = "crlf" if crlf_count and crlf_count == lf_count else ("mixed" if crlf_count else "lf")

    errors: list[str] = []
    warnings: list[str] = []
    sections: dict[str, dict[str, str]] = {}
    objects: list[DcfObject] = []
    by_id: dict[str, DcfObject] = {}
    seen_sections: set[str] = set()
    sevconfield_count = 0

    cur_name: str | None = None
    cur_line = 0
    cur_fields: dict[str, str] = {}
    cur_pv_span: tuple[int, int] | None = None
    cur_pv_text: str | None = None
    cur_pv_count = 0
    cur_sevcon: dict[str, str] = {}
    cur_enums: dict[int, str] = {}
    cur_in_split = False

    def flush_section() -> None:
        if cur_name is None:
            return
        m = _OBJ_ID_RE.fullmatch(cur_name)
        if not m:
            sections[cur_name] = dict(cur_fields)
            return
        idx = int(m.group(1), 16)
        sub = int(m.group(2), 16) if m.group(2) is not None else None
        oid = f"{idx:04X}" if sub is None else f"{idx:04X}sub{sub:X}"
        if oid in by_id:
            errors.append(f"duplicate object section [{cur_name}] (canonical {oid}) at line {cur_line}")
            return
        ot_parsed = _parse_int_field(cur_fields.get("ObjectType"))
        object_type = 7 if ot_parsed is None else ot_parsed
        data_type = _parse_int_field(cur_fields.get("DataType"))
        obj_flags = _parse_int_field(cur_fields.get("ObjFlags")) or 0
        raw_val: int | float | None = None
        style: _NumStyle | None = None
        is_nodeid = False

        if cur_pv_text is not None:
            pv_s = cur_pv_text.strip()
            if pv_s.upper().startswith("$NODEID"):
                is_nodeid = True
            elif data_type in CIA306_DATA_TYPES and CIA306_DATA_TYPES[data_type][1] is not None:
                parsed_v, parsed_st, err_msg = _parse_param_int(pv_s, data_type)
                raw_val = parsed_v
                style = parsed_st
                if err_msg:
                    errors.append(f"[{cur_name}] {err_msg}")
            elif data_type in (8, 17):
                try:
                    fv = float(pv_s)
                    raw_val = fv if math.isfinite(fv) else None
                except ValueError:
                    raw_val = None

        scaling: float | None = None
        if "SCALING" in cur_sevcon:
            try:
                sc = float(cur_sevcon["SCALING"])
                if math.isfinite(sc) and sc != 0.0:
                    scaling = sc
            except ValueError:
                pass

        obj = DcfObject(
            obj_id=oid,
            section=cur_name,
            index=idx,
            subindex=sub,
            line_no=cur_line,
            fields=dict(cur_fields),
            pv_span=cur_pv_span,
            pv_raw_text=cur_pv_text,
            pv_count=cur_pv_count,
            parameter_name=cur_fields.get("ParameterName", ""),
            object_type=object_type,
            data_type=data_type,
            access_type=cur_fields.get("AccessType"),
            obj_flags=obj_flags,
            raw_value=raw_val,
            style=style,
            is_nodeid_expr=is_nodeid,
            default_value=_parse_int_field(cur_fields.get("DefaultValue")),
            low_limit=_parse_int_field(cur_fields.get("LowLimit")),
            high_limit=_parse_int_field(cur_fields.get("HighLimit")),
            sevcon=dict(cur_sevcon),
            enums=dict(cur_enums),
            scaling=scaling,
        )
        _classify_editability(obj)
        objects.append(obj)
        by_id[oid] = obj

    offset = 0
    for line_no, raw_line in enumerate(data.splitlines(keepends=True), 1):
        line_len = len(raw_line)
        body = raw_line.rstrip(b"\r\n")
        if line_no == 1 and body.startswith(b"\xef\xbb\xbf"):
            body_text = body[3:].decode(encoding)
        else:
            body_text = body.decode(encoding)
        stripped = body_text.strip()
        if not stripped:
            offset += line_len
            continue
        if stripped.startswith(";"):
            if cur_name is not None and stripped.startswith(";SEVCONFIELD "):
                sevconfield_count += 1
                rest = stripped[len(";SEVCONFIELD "):]
                if "=" in rest:
                    sk, sv = rest.split("=", 1)
                    sk = sk.strip()
                    sv = sv.strip()
                    if sk == "SPLIT":
                        cur_in_split = True
                    elif not cur_in_split:
                        if sk in _SEVCON_TOP_KEYS and sk not in cur_sevcon:
                            cur_sevcon[sk] = sv
                        elif _DEC_RE.fullmatch(sk):
                            cur_enums[int(sk, 10)] = sv
            offset += line_len
            continue
        msec = _SECTION_RE.fullmatch(stripped)
        if msec:
            flush_section()
            cur_name = msec.group(1).strip()
            cur_line = line_no
            cur_fields = {}
            cur_pv_span = None
            cur_pv_text = None
            cur_pv_count = 0
            cur_sevcon = {}
            cur_enums = {}
            cur_in_split = False
            key_ci = cur_name.lower()
            if key_ci in seen_sections and not _OBJ_ID_RE.fullmatch(cur_name):
                errors.append(f"duplicate section [{cur_name}] at line {line_no}")
            seen_sections.add(key_ci)
            offset += line_len
            continue
        if cur_name is not None and "=" in body_text:
            eq_pos = body.find(b"=")
            k_text = body[:eq_pos].decode(encoding).strip()
            v_bytes = body[eq_pos + 1 :]
            lead_ws = len(v_bytes) - len(v_bytes.lstrip(b" \t"))
            trail_ws = len(v_bytes) - len(v_bytes.rstrip(b" \t"))
            v_start = offset + eq_pos + 1 + lead_ws
            v_end = offset + eq_pos + 1 + len(v_bytes) - trail_ws
            v_text = v_bytes[lead_ws : len(v_bytes) - trail_ws].decode(encoding)
            cur_fields[k_text] = v_text
            if k_text == "ParameterValue":
                cur_pv_count += 1
                if cur_pv_count == 1:
                    cur_pv_span = (v_start, v_end)
                    cur_pv_text = v_text
                else:
                    errors.append(f"[{cur_name}] duplicate ParameterValue at line {line_no}")
        offset += line_len

    flush_section()

    file_info = sections.get("FileInfo", {})
    device_info = sections.get("DeviceInfo", {})
    commissioning = sections.get("DeviceComissioning", sections.get("DeviceCommissioning", {}))
    if "FileInfo" not in sections or "DeviceInfo" not in sections:
        raise CanopenDcfError("missing mandatory CiA 306 [FileInfo] or [DeviceInfo] section")
    if not objects:
        raise CanopenDcfError("DCF contains no CANopen object sections ([XXXX] or [XXXXsubYY])")

    vendor = device_info.get("VendorName", "")
    vendor_num = _parse_int_field(device_info.get("VendorNumber"))
    if vendor_num == 0x1E or sevconfield_count > 0 or "sevcon" in vendor.lower() or "borgwarner" in vendor.lower():
        family = "sevcon-gen4"
    elif "curtis" in vendor.lower():
        family = "curtis-canopen"
    else:
        family = "canopen-cia306"

    if line_ending == "mixed":
        warnings.append("file mixes CRLF and LF line endings; untouched bytes are preserved")
    if family == "sevcon-gen4" and "5620" in by_id:
        warnings.append(
            "Sevcon 0x5620 (CONFIG_CHECKSUM) is a read-only controller snapshot; "
            "it is not updated offline and is recomputed by the inverter on live download"
        )

    return ParsedDcf(
        raw=data,
        sha256=_sha256(data),
        encoding=encoding,
        line_ending=line_ending,
        family=family,
        file_info=file_info,
        device_info=device_info,
        commissioning=commissioning,
        objects=objects,
        by_id=by_id,
        sevconfield_count=sevconfield_count,
        errors=errors,
        warnings=warnings,
    )


def inspect_dcf(
    raw: bytes,
    path_label: str = "<memory>",
    *,
    object_id: str | None = None,
    category: str | None = None,
    search: str | None = None,
    editable_only: bool = False,
) -> dict[str, Any]:
    """Return read-only inspection metadata and filtered object entries."""
    doc = parse_dcf(raw)
    editable_count = sum(1 for o in doc.objects if o.editable)
    pv_count = sum(1 for o in doc.objects if o.pv_raw_text is not None)
    categories = sorted({o.sevcon["CATEGORY"] for o in doc.objects if "CATEGORY" in o.sevcon})

    selected: list[DcfObject]
    if object_id is not None:
        norm = normalize_object_id(object_id)
        if norm not in doc.by_id:
            raise CanopenDcfError(f"object {object_id!r} ({norm}) not found in DCF")
        selected = [doc.by_id[norm]]
    else:
        selected = list(doc.objects)
        if editable_only:
            selected = [o for o in selected if o.editable]
        if category is not None:
            cat_l = category.strip().lower()
            selected = [o for o in selected if o.sevcon.get("CATEGORY", "").lower() == cat_l]
        if search is not None:
            needle = search.strip().lower()
            selected = [
                o
                for o in selected
                if needle in o.obj_id.lower()
                or needle in o.parameter_name.lower()
                or needle in o.sevcon.get("OBJECT", "").lower()
            ]

    return {
        "format": FORMAT_ID,
        "path": path_label,
        "size_bytes": len(doc.raw),
        "sha256": doc.sha256,
        "encoding": doc.encoding,
        "line_ending": doc.line_ending,
        "family": doc.family,
        "checksum_mode": "none_in_file",
        "hardware_tested": False,
        "file_info": {
            "file_version": doc.file_info.get("FileVersion"),
            "file_revision": doc.file_info.get("FileRevision"),
            "eds_version": doc.file_info.get("EDSVersion"),
            "description": doc.file_info.get("Description"),
            "created_by": doc.file_info.get("CreatedBy"),
            "modification_date": doc.file_info.get("ModificationDate"),
        },
        "device_info": {
            "vendor_name": doc.device_info.get("VendorName"),
            "vendor_number": doc.device_info.get("VendorNumber"),
            "product_name": doc.device_info.get("ProductName"),
            "product_number": doc.device_info.get("ProductNumber"),
            "revision_number": doc.device_info.get("RevisionNumber"),
        },
        "commissioning": {
            "node_id": doc.commissioning.get("NodeID"),
            "baudrate": doc.commissioning.get("Baudrate"),
        },
        "counts": {
            "objects": len(doc.objects),
            "with_parameter_value": pv_count,
            "editable": editable_count,
            "readonly": len(doc.objects) - editable_count,
            "sevconfield_lines": doc.sevconfield_count,
            "returned": len(selected),
        },
        "categories": categories,
        "ok": not doc.errors,
        "errors": list(doc.errors),
        "warnings": list(doc.warnings),
        "objects": [o.to_summary(include_description=object_id is not None) for o in selected],
    }


def verify_dcf(raw: bytes) -> dict[str, Any]:
    """Verify CiA 306 structure, limits, and ``ParameterValue`` encodings."""
    doc = parse_dcf(raw)
    out_of_limits: list[dict[str, Any]] = []
    for o in doc.objects:
        if isinstance(o.raw_value, int):
            if o.low_limit is not None and o.raw_value < o.low_limit:
                out_of_limits.append({"id": o.obj_id, "name": o.parameter_name, "raw": o.raw_value, "low_limit": o.low_limit})
            if o.high_limit is not None and o.raw_value > o.high_limit:
                out_of_limits.append({"id": o.obj_id, "name": o.parameter_name, "raw": o.raw_value, "high_limit": o.high_limit})
    return {
        "format": FORMAT_ID,
        "size_bytes": len(doc.raw),
        "sha256": doc.sha256,
        "family": doc.family,
        "checksum_mode": "none_in_file",
        "hardware_tested": False,
        "objects": len(doc.objects),
        "editable": sum(1 for o in doc.objects if o.editable),
        "out_of_limit_count": len(out_of_limits),
        "out_of_limit_sample": out_of_limits[:25],
        "ok": not doc.errors,
        "errors": list(doc.errors),
        "warnings": list(doc.warnings),
    }


def diff_dcf(raw_a: bytes, raw_b: bytes) -> dict[str, Any]:
    """Compare ``ParameterValue`` entries across two CANopen ``.dcf`` files."""
    a = parse_dcf(raw_a)
    b = parse_dcf(raw_b)
    only_a = sorted(set(a.by_id) - set(b.by_id))
    only_b = sorted(set(b.by_id) - set(a.by_id))
    changes: list[dict[str, Any]] = []
    for oid in sorted(set(a.by_id) & set(b.by_id)):
        oa, ob = a.by_id[oid], b.by_id[oid]
        if oa.pv_raw_text != ob.pv_raw_text:
            changes.append({
                "id": oid,
                "name": oa.parameter_name or ob.parameter_name,
                "access_type": oa.access_type,
                "units": oa.sevcon.get("UNITS"),
                "before_text": oa.pv_raw_text,
                "after_text": ob.pv_raw_text,
                "before_raw": oa.raw_value,
                "after_raw": ob.raw_value,
                "before_scaled": oa.scaled_value,
                "after_scaled": ob.scaled_value,
            })
    return {
        "format": FORMAT_ID,
        "identical_bytes": a.sha256 == b.sha256,
        "sha256_a": a.sha256,
        "sha256_b": b.sha256,
        "family_a": a.family,
        "family_b": b.family,
        "only_in_a": only_a,
        "only_in_b": only_b,
        "changed_count": len(changes),
        "changes": changes,
    }


def apply_dcf_edits(
    raw: bytes,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
) -> tuple[dict[str, Any], bytes]:
    """Apply bounded, span-preserving ``ParameterValue`` edits without mutating ``raw``."""
    doc = parse_dcf(raw)
    if expected_source_sha256 is not None:
        exp = expected_source_sha256.strip().lower()
        if doc.sha256 != exp:
            raise CanopenDcfError(f"source SHA-256 mismatch: expected {exp}, got {doc.sha256}")
    if doc.errors:
        raise CanopenDcfError(f"refusing to edit DCF with parse errors: {doc.errors[0]}")
    if not isinstance(edits, list):
        raise CanopenDcfError("edits must be a JSON list")

    replacements: list[tuple[int, int, bytes]] = []
    seen_ids: set[str] = set()
    applied: list[dict[str, Any]] = []
    edit_warnings = list(doc.warnings)

    for idx, edit in enumerate(edits):
        if not isinstance(edit, dict):
            raise CanopenDcfError(f"edit[{idx}] must be an object")
        extra = set(edit) - {"id", "raw", "value"}
        if extra:
            raise CanopenDcfError(f"edit[{idx}] has unknown fields: {sorted(extra)}")
        if "id" not in edit:
            raise CanopenDcfError(f"edit[{idx}] requires 'id'")
        has_raw = "raw" in edit and edit["raw"] is not None
        has_val = "value" in edit and edit["value"] is not None
        if has_raw == has_val:
            raise CanopenDcfError(f"edit[{idx}] requires exactly one of 'raw' or 'value'")

        oid = normalize_object_id(edit["id"])
        if oid in seen_ids:
            raise CanopenDcfError(f"duplicate edit for object {oid}")
        seen_ids.add(oid)
        if oid not in doc.by_id:
            raise CanopenDcfError(f"object {edit['id']!r} ({oid}) not found")
        obj = doc.by_id[oid]
        if not obj.editable or obj.pv_span is None or obj.style is None or obj.data_type is None:
            raise CanopenDcfError(f"object {oid} ({obj.parameter_name}) is read-only: {obj.readonly_reason}")

        if has_raw:
            rv = edit["raw"]
            if isinstance(rv, bool) or not isinstance(rv, int):
                raise CanopenDcfError(f"edit[{idx}] 'raw' must be an integer (not bool/float)")
            new_raw = rv
        else:
            if obj.scaling is None:
                raise CanopenDcfError(f"object {oid} has no SCALING metadata; supply 'raw' integer instead")
            pv = edit["value"]
            if isinstance(pv, bool) or not isinstance(pv, (int, float)) or not math.isfinite(pv):
                raise CanopenDcfError(f"edit[{idx}] 'value' must be a finite number")
            new_raw = round(pv / obj.scaling)

        dt_name, dt_lo, dt_hi, _, _ = CIA306_DATA_TYPES[obj.data_type]
        assert dt_lo is not None and dt_hi is not None
        if not (dt_lo <= new_raw <= dt_hi):
            raise CanopenDcfError(f"object {oid}: raw {new_raw} outside {dt_name} range [{dt_lo}, {dt_hi}]")
        if obj.low_limit is not None and new_raw < obj.low_limit:
            raise CanopenDcfError(f"object {oid}: raw {new_raw} below LowLimit {obj.low_limit}")
        if obj.high_limit is not None and new_raw > obj.high_limit:
            raise CanopenDcfError(f"object {oid}: raw {new_raw} above HighLimit {obj.high_limit}")

        new_text = _format_param_int(new_raw, obj.data_type, obj.style)
        if new_text == obj.pv_raw_text:
            continue
        start, end = obj.pv_span
        replacements.append((start, end, new_text.encode("ascii")))
        for w in obj.warnings:
            edit_warnings.append(f"{oid}: {w}")
        applied.append({
            "id": oid,
            "name": obj.parameter_name,
            "before_text": obj.pv_raw_text,
            "after_text": new_text,
            "before_raw": obj.raw_value,
            "after_raw": new_raw,
            "before_scaled": obj.scaled_value,
            "after_scaled": round(new_raw * obj.scaling, 10) if obj.scaling is not None else None,
            "units": obj.sevcon.get("UNITS"),
        })

    out = bytearray(doc.raw)
    for start, end, rep in sorted(replacements, key=lambda r: r[0], reverse=True):
        out[start:end] = rep
    out_bytes = bytes(out)
    out_sha = _sha256(out_bytes)

    meta: dict[str, Any] = {
        "format": FORMAT_ID,
        "family": doc.family,
        "checksum_mode": "none_in_file",
        "hardware_tested": False,
        "source_size_bytes": len(doc.raw),
        "output_size_bytes": len(out_bytes),
        "size_delta_bytes": len(out_bytes) - len(doc.raw),
        "source_sha256": doc.sha256,
        "output_sha256": out_sha,
        "payload_identical_to_source": out_sha == doc.sha256,
        "edits_requested": len(edits),
        "edits_applied": len(applied),
        "changes": applied,
        "warnings": edit_warnings,
    }
    return meta, out_bytes


def format_inspect_text(info: dict[str, Any]) -> str:
    di = info["device_info"]
    c = info["counts"]
    lines = [
        f"CANopen DCF ({info['family']}) — {info['size_bytes']} B, {info['encoding']}, {info['line_ending'].upper()}",
        f"SHA-256:  {info['sha256']}",
        f"Device:   {di.get('vendor_name') or '?'} / {di.get('product_name') or '?'} (rev {di.get('revision_number') or '?'})",
        f"Objects:  {c['objects']} total ({c['with_parameter_value']} with value, {c['editable']} editable, {c['readonly']} read-only)",
        f"Checksum: {info['checksum_mode']} (hardware_tested={info['hardware_tested']})",
    ]
    for o in info["objects"][:40]:
        flag = "rw" if o["editable"] else "ro"
        sc = f" ({o['scaled']} {o['units'] or ''})".rstrip() if o["scaled"] is not None else ""
        lines.append(f"  [{flag}] {o['id']:<10} {o['raw_text'] or '':<14} {o['name']}{sc}")
    if len(info["objects"]) > 40:
        lines.append(f"  ... ({len(info['objects']) - 40} more objects; filter with --id / --category / --search)")
    for w in info["warnings"]:
        lines.append(f"WARNING:  {w}")
    return "\n".join(lines)


def load_edits_arg(raw_arg: str) -> list[dict[str, Any]]:
    p = Path(raw_arg)
    text = p.read_text(encoding="utf-8") if p.is_file() else raw_arg
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise CanopenDcfError(f"invalid --edits JSON: {exc}") from exc
    if not isinstance(data, list):
        raise CanopenDcfError("--edits must decode to a JSON list")
    return data
