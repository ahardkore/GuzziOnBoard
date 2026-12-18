"""Clean-room stdlib-only RomRaider ECU XML inspector, ROM matcher, and
TunerPro 1.60 ``.xdf`` converter.

Supports standard RomRaider ``<roms><rom base="..."><romid>...<table ...>
<scaling ...>`` definition files (including multi-level ``base`` inheritance,
``1D``/``2D``/``3D`` tables, dynamic and static ``X Axis`` / ``Y Axis`` child
tables, ``swapxy``, ``units``/``toexpr``/``format``, and ``internalidaddress`` +
``internalidstring`` matching against a local ROM binary).

Format behavior cross-checked against ``RomRaider/RomRaider@275f5ef0e152``
(``RomAttributeParser.java`` and ``TableScaleUnmarshaller.java``, GPL-2.0 —
specification facts only, clean-room Python implementation, no code or
definition files bundled):

* ``parseEndian`` defaults to little-endian when omitted; ``big`` selects
  big-endian.
* ``float`` storage follows ``memmodel`` endianness when present (legacy
  32-bit big-endian ROM definitions frequently tag float tables
  ``endian="little"`` while storing big-endian IEEE-754 floats); when
  ``memmodel`` carries no explicit ``endian`` attribute, the table's endian is
  kept and noted. Emitted with TunerPro's ``0x10000`` float flag (accepted by
  :mod:`guzzionboard.maps`).
* Unsupported storage types (``bloblist``, ``bit``, ``uint24``, ``Switch`` /
  ``BitwiseSwitch`` without scalar address, missing ``storageaddress``, or
  ``flipx``/``flipy`` tables whose axis orientation cannot be preserved in a
  plain TunerPro 1.60 embedded block) are **not** guessed: they are listed in
  ``inspect`` and reported transparently in ``skipped_tables`` on XDF export.
* ``<!DOCTYPE`` and ``<!ENTITY`` declarations are rejected before XML parsing.
* Expressions in ``toexpr`` are rewritten strictly by renaming the standalone
  variable ``x`` to ``X`` (preserving ``0x...`` hex literals and identifiers)
  without executing ``eval()``.
"""
from __future__ import annotations

import hashlib
import os
import re
import secrets
import stat
import time
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

from . import resources
from .ecu_tune import _identity, _read_stable
from .triumph_keihin_tune import _require_abs_path, _safe_tag, _write_exclusive, _write_output

MAX_XML_BYTES = 16 * 1024 * 1024  # 16 MiB (e.g. full multi-ROM ecu_defs.xml)
RESEARCH_SUBDIR = "romraider-xml"
_DTD_RE = re.compile(rb"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
_HEX_VAR_RE = re.compile(r"0[xX][0-9a-fA-F]+|(?<![A-Za-z0-9_])x(?![A-Za-z0-9_])")
_SIZE_SUFFIX_RE = re.compile(r"^\s*(\d+)\s*(kb|kib|mb|mib|b)?\s*$", re.IGNORECASE)
_INT_TYPES: dict[str, tuple[int, bool]] = {
    "uint8": (8, False),
    "int8": (8, True),
    "uint16": (16, False),
    "int16": (16, True),
    "uint32": (32, False),
    "int32": (32, True),
}
_BIG_ENDIAN_MEMMODELS = (
    "SH70", "SH72", "M32R", "MPC", "SPC", "68HC", "68K", "H8",
)
_LITTLE_ENDIAN_MEMMODELS = ("RL78", "RH850", "M16C", "R8C", "V850", "TC17", "TRICORE")


class RomRaiderXmlError(ValueError):
    """Raised when a RomRaider XML definition or conversion request is invalid."""


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower()


def _parse_int(text: str | None) -> int | None:
    if text is None:
        return None
    s = text.strip()
    if not s:
        return None
    try:
        return int(s, 16)
    except ValueError:
        return None


def _parse_filesize(text: str | None) -> int | None:
    if not text:
        return None
    m = _SIZE_SUFFIX_RE.match(text)
    if not m:
        return None
    num = int(m.group(1))
    unit = (m.group(2) or "b").lower()
    if unit in ("kb", "kib"):
        return num * 1024
    if unit in ("mb", "mib"):
        return num * 1024 * 1024
    return num


def _parse_bool(text: str | None, default: bool = False) -> bool:
    if text is None:
        return default
    s = text.strip().lower()
    if s in ("true", "1", "yes"):
        return True
    if s in ("false", "0", "no"):
        return False
    return default


def _parse_decimals(fmt: str | None) -> int:
    if not fmt:
        return 2
    s = fmt.strip()
    if "." not in s:
        return 0
    frac = s.split(".", 1)[1]
    digits = sum(1 for ch in frac if ch in "0#")
    return min(6, max(0, digits))


def to_xdf_equation(expr: str | None) -> str:
    """Convert a RomRaider ``toexpr`` (variable ``x``) into a TunerPro equation."""
    if not expr or not expr.strip():
        return "X"
    return _HEX_VAR_RE.sub(lambda m: m.group(0) if m.group(0).startswith(("0x", "0X")) else "X", expr.strip())


def _infer_memmodel_endian(memmodel: str, explicit: str | None) -> str | None:
    if explicit:
        low = explicit.strip().lower()
        if low in ("big", "little"):
            return low
    upper = memmodel.upper()
    if any(tok in upper for tok in _BIG_ENDIAN_MEMMODELS):
        return "big"
    if any(tok in upper for tok in _LITTLE_ENDIAN_MEMMODELS):
        return "little"
    return None


@dataclass(frozen=True)
class RomId:
    xmlid: str
    internalidaddress: int | None
    internalidstring: str
    internalidhex: str
    ecuid: str
    year: str
    market: str
    make: str
    model: str
    submodel: str
    transmission: str
    memmodel: str
    memmodel_endian: str | None
    flashmethod: str
    filesize: int | None
    checksum: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "xmlid": self.xmlid,
            "internalidaddress": f"0x{self.internalidaddress:X}" if self.internalidaddress is not None else None,
            "internalidstring": self.internalidstring or None,
            "internalidhex": self.internalidhex or None,
            "ecuid": self.ecuid or None,
            "year": self.year or None,
            "market": self.market or None,
            "make": self.make or None,
            "model": self.model or None,
            "submodel": self.submodel or None,
            "transmission": self.transmission or None,
            "memmodel": self.memmodel or None,
            "memmodel_endian": self.memmodel_endian,
            "flashmethod": self.flashmethod or None,
            "filesize": self.filesize,
            "checksum": self.checksum or None,
        }


def _merge_scaling(base: dict[str, Any] | None, elem: ET.Element) -> dict[str, Any]:
    out = dict(base) if base is not None else {}
    for key in ("name", "units", "toexpr", "frexpr", "format", "min", "max", "inc", "storagetype", "endian"):
        val = elem.get(key)
        if val is not None:
            out[key] = val.strip()
    return out


def _merge_table(
    base: dict[str, Any] | None,
    elem: ET.Element,
    scalings: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    out: dict[str, Any] = dict(base) if base is not None else {}
    children: dict[str, dict[str, Any]] = {
        k: dict(v) for k, v in (base.get("axes") or {}).items()
    } if base is not None else {}
    static_data: list[str] = list(base.get("static_data") or []) if base is not None else []
    bits_list: list[tuple[str, str]] = list(base.get("bits") or []) if base is not None else []
    scale_base_name = elem.get("scaling")
    if scale_base_name and scale_base_name in scalings:
        merged_scale = dict(out.get("scaling") or {})
        merged_scale.update(scalings[scale_base_name])
        out["scaling"] = merged_scale

    for attr in (
        "name", "category", "type", "level", "storageaddress", "address", "storagetype",
        "endian", "sizex", "sizey", "elements", "swapxy", "flipx", "flipy", "logparam",
    ):
        val = elem.get(attr)
        if val is not None:
            out[attr] = val.strip()
    if "address" in out and not out.get("storageaddress"):
        out["storageaddress"] = out["address"]
    elif elem.get("address") is not None:
        out["storageaddress"] = elem.get("address", "").strip()
    if elem.get("elements") is not None:
        el_cnt = elem.get("elements", "").strip()
        et = (out.get("type") or "").strip().lower()
        if "x axis" in et:
            out["sizex"] = el_cnt
        elif "y axis" in et:
            out["sizey"] = el_cnt
        else:
            out["elements"] = el_cnt

    new_static: list[str] = []
    new_bits: list[tuple[str, str]] = []
    for child in elem:
        ctag = _local_tag(child.tag)
        if ctag == "description" and child.text:
            out["description"] = " ".join(child.text.split())
        elif ctag == "scaling":
            sc_name = child.get("name") or child.get("category") or "default"
            sc = _merge_scaling(scalings.get(sc_name) or out.get("scaling"), child)
            # Prefer default/metric/first scaling when multiple units exist.
            if "scaling" not in out or sc_name.lower() in ("default", "metric"):
                out["scaling"] = sc
        elif ctag == "table":
            cname = (child.get("name") or "").strip()
            ctype = (child.get("type") or "").strip()
            key = cname or ctype
            prev = children.get(key)
            if prev is None and ctype:
                # Fall back to matching existing axis by type (e.g. "X Axis" -> "X Axis").
                prev = next((v for v in children.values() if v.get("type", "").lower() == ctype.lower()), None)
                if prev is not None and prev.get("name"):
                    key = str(prev["name"])
            if key:
                children[key] = _merge_table(prev, child, scalings)
        elif ctag == "data":
            if child.get("name") is None and child.text is not None and child.text.strip():
                new_static.append(child.text.strip())
        elif ctag == "bit":
            pos_attr = (child.get("position") or "").strip()
            bname_attr = (child.get("name") or child.text or "").strip()
            if pos_attr:
                new_bits.append((pos_attr, bname_attr))
    if new_static:
        static_data = new_static
    if new_bits:
        bits_list = new_bits
    out["axes"] = children
    out["static_data"] = static_data
    out["bits"] = bits_list
    return out


def _read_bounded_xml(path: Path) -> bytes:
    """Symlink-safe bounded read up to ``MAX_XML_BYTES`` (16 MiB)."""
    before = path.lstat()
    if not stat.S_ISREG(before.st_mode):
        raise RomRaiderXmlError("Definition must be a regular file, not a symlink or device")
    fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    with os.fdopen(fd, "rb") as stream:
        opened = os.fstat(stream.fileno())
        if not stat.S_ISREG(opened.st_mode) or _identity(before) != _identity(opened):
            raise RomRaiderXmlError("Definition changed while opening")
        if opened.st_size > MAX_XML_BYTES:
            raise RomRaiderXmlError(f"Definition exceeds {MAX_XML_BYTES // (1024 * 1024)} MiB limit")
        data = stream.read(MAX_XML_BYTES + 1)
        if len(data) > MAX_XML_BYTES:
            raise RomRaiderXmlError(f"Definition exceeds {MAX_XML_BYTES // (1024 * 1024)} MiB limit")
        if (
            _identity(opened) != _identity(os.fstat(stream.fileno()))
            or _identity(opened) != _identity(path.lstat())
            or len(data) != opened.st_size
        ):
            raise RomRaiderXmlError("Definition changed while reading")
    return data


def _parse_romid(rom_elem: ET.Element) -> RomId:
    fields: dict[str, str] = {}
    mem_endian_attr: str | None = None
    checksum_type = ""
    for child in rom_elem:
        tag = _local_tag(child.tag)
        if tag == "romid":
            for sub in child:
                stag = _local_tag(sub.tag)
                if sub.text:
                    fields[stag] = sub.text.strip()
                if stag == "memmodel" and sub.get("endian"):
                    mem_endian_attr = sub.get("endian")
        elif tag == "checksum":
            checksum_type = (child.get("type") or "").strip()
    if not checksum_type and fields.get("checksummodule"):
        checksum_type = fields["checksummodule"]
    xmlid = fields.get("xmlid") or (rom_elem.get("name") or "").strip()
    memmodel = fields.get("memmodel", "")
    return RomId(
        xmlid=xmlid,
        internalidaddress=_parse_int(fields.get("internalidaddress")),
        internalidstring=fields.get("internalidstring", ""),
        internalidhex=fields.get("internalidhex", ""),
        ecuid=fields.get("ecuid", ""),
        year=fields.get("year", ""),
        market=fields.get("market", ""),
        make=fields.get("make", ""),
        model=fields.get("model", ""),
        submodel=fields.get("submodel", ""),
        transmission=fields.get("transmission", ""),
        memmodel=memmodel,
        memmodel_endian=_infer_memmodel_endian(memmodel, mem_endian_attr),
        flashmethod=fields.get("flashmethod", ""),
        filesize=_parse_filesize(fields.get("filesize")),
        checksum=checksum_type,
    )


@dataclass(frozen=True)
class ParsedRomDefs:
    sha256: str
    bytes: int
    roms: dict[str, tuple[RomId, str | None, ET.Element]]
    scalings: dict[str, dict[str, Any]]
    order: tuple[str, ...]


def parse_romraider_xml(raw: bytes | bytearray | memoryview) -> ParsedRomDefs:
    """Parse a RomRaider ``<roms>`` XML document without resolving inheritance yet."""
    data = bytes(raw)
    if not data:
        raise RomRaiderXmlError("Empty RomRaider XML file")
    if len(data) > MAX_XML_BYTES:
        raise RomRaiderXmlError(f"Definition exceeds {MAX_XML_BYTES // (1024 * 1024)} MiB limit")
    if _DTD_RE.search(data[:65536]):
        raise RomRaiderXmlError("DTD/ENTITY declarations are not allowed in RomRaider XML")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as exc:
        raise RomRaiderXmlError(f"Malformed XML: {exc}") from exc

    rtag = _local_tag(root.tag)
    if rtag == "roms":
        rom_elems = [c for c in root if _local_tag(c.tag) == "rom"]
        top_scalings = {
            (c.get("name") or "").strip(): _merge_scaling(None, c)
            for c in root
            if _local_tag(c.tag) == "scaling" and (c.get("name") or "").strip()
        }
    elif rtag == "rom":
        rom_elems = [root]
        top_scalings = {}
    else:
        raise RomRaiderXmlError(f"Expected <roms> or <rom> root element, got <{root.tag}>")
    if not rom_elems:
        raise RomRaiderXmlError("RomRaider XML contains no <rom> entries")

    roms: dict[str, tuple[RomId, str | None, ET.Element]] = {}
    order: list[str] = []
    for elem in rom_elems:
        rid = _parse_romid(elem)
        if not rid.xmlid:
            continue
        base_attr = (elem.get("base") or "").strip() or None
        if base_attr is None:
            # EcuFlash XML uses <include>BASE_XMLID</include> inside <rom>.
            for ch in elem:
                if _local_tag(ch.tag) == "include" and ch.text and ch.text.strip():
                    base_attr = ch.text.strip()
                    break
        if base_attr and base_attr.lower() == "none":
            base_attr = None
        if rid.xmlid not in roms:
            order.append(rid.xmlid)
        roms[rid.xmlid] = (rid, base_attr, elem)
    if not roms:
        raise RomRaiderXmlError("No <rom> element carries an <xmlid>")
    return ParsedRomDefs(
        sha256=hashlib.sha256(data).hexdigest(),
        bytes=len(data),
        roms=roms,
        scalings=top_scalings,
        order=tuple(order),
    )


def resolve_rom(defs: ParsedRomDefs, xmlid: str) -> tuple[RomId, list[dict[str, Any]], list[str]]:
    """Resolve one ``<rom>`` entry across its ``base="..."`` inheritance chain."""
    if xmlid not in defs.roms:
        raise RomRaiderXmlError(f"Unknown ROM xmlid {xmlid!r}")
    chain: list[tuple[RomId, ET.Element]] = []
    visited: set[str] = set()
    cur: str | None = xmlid
    while cur is not None:
        if cur in visited:
            raise RomRaiderXmlError(f"Cyclic <rom base=...> inheritance involving {cur!r}")
        if cur not in defs.roms:
            raise RomRaiderXmlError(f"ROM {xmlid!r} references missing base {cur!r}")
        visited.add(cur)
        rid, base_id, elem = defs.roms[cur]
        chain.append((rid, elem))
        cur = base_id
    chain.reverse()

    scalings = dict(defs.scalings)
    tables: dict[str, dict[str, Any]] = {}
    table_order: list[str] = []
    memmodel = ""
    mem_endian: str | None = None
    filesize: int | None = None
    for rid, elem in chain:
        if rid.memmodel:
            memmodel = rid.memmodel
        if rid.memmodel_endian:
            mem_endian = rid.memmodel_endian
        if rid.filesize is not None:
            filesize = rid.filesize
        for child in elem:
            ctag = _local_tag(child.tag)
            if ctag == "scaling" and (child.get("name") or "").strip():
                sname = (child.get("name") or "").strip()
                scalings[sname] = _merge_scaling(scalings.get(sname), child)
        for child in elem:
            if _local_tag(child.tag) == "table":
                tname = (child.get("name") or "").strip()
                if not tname:
                    continue
                if tname not in tables:
                    table_order.append(tname)
                tables[tname] = _merge_table(tables.get(tname), child, scalings)

    leaf = defs.roms[xmlid][0]
    effective_id = RomId(
        xmlid=leaf.xmlid,
        internalidaddress=leaf.internalidaddress,
        internalidstring=leaf.internalidstring,
        internalidhex=leaf.internalidhex,
        ecuid=leaf.ecuid,
        year=leaf.year,
        market=leaf.market,
        make=leaf.make,
        model=leaf.model,
        submodel=leaf.submodel,
        transmission=leaf.transmission,
        memmodel=memmodel,
        memmodel_endian=mem_endian,
        flashmethod=leaf.flashmethod,
        filesize=filesize,
        checksum=leaf.checksum,
    )
    return effective_id, [tables[name] for name in table_order], [r.xmlid for r, _ in chain]


def _encode_type(
    storage: str | None,
    endian: str | None,
    mem_endian: str | None,
) -> tuple[int, str] | None:
    """Return ``(size_bits, mmedtypeflags_hex)`` or ``None`` if unsupported."""
    st = (storage or "").strip().lower()
    if st in _INT_TYPES:
        bits, signed = _INT_TYPES[st]
        is_big = (endian or "little").strip().lower() == "big"
        flags = (0x01 if signed else 0x00) | (0x02 if (bits > 8 and not is_big) else 0x00)
        return bits, f"0x{flags:02X}"
    if st == "float":
        # Match RomAttributeParser.byteToFloat: big-endian memmodel overrides legacy endian="little".
        eff = mem_endian or (endian or "little").strip().lower()
        flags = 0x10000 if eff == "big" else 0x10002
        return 32, f"0x{flags:X}"
    return None


def _pick_axis(axes: dict[str, dict[str, Any]], kind_prefix: str) -> dict[str, Any] | None:
    target = f"{kind_prefix} axis"
    static_target = f"static {kind_prefix} axis"
    for ax in axes.values():
        t = (ax.get("type") or "").strip().lower()
        if t in (target, static_target):
            return ax
    return None


def _render_axis_xdf(
    axis_id: str,
    count: int,
    axis: dict[str, Any] | None,
    mem_endian: str | None,
) -> tuple[str, str | None]:
    if axis is None:
        labels = [f'      <LABEL index="{i}" value="{i}" />' for i in range(count)]
        return "\n".join((
            f'    <XDFAXIS id="{axis_id}" uniqueid="0x0">',
            f"      <indexcount>{count}</indexcount>",
            *labels,
            "      <units>index</units>",
            "      <decimalpl>0</decimalpl>",
            "      <outputtype>1</outputtype>",
            '      <MATH equation="X"><VAR id="X" /></MATH>',
            "    </XDFAXIS>",
        )), None

    atype = (axis.get("type") or "").strip().lower()
    sc = axis.get("scaling") or {}
    units = sc.get("units") or axis.get("name") or "raw"
    dec = _parse_decimals(sc.get("format"))
    if atype.startswith("static") or (axis.get("static_data") and not axis.get("storageaddress")):
        vals = list(axis.get("static_data") or [])
        if len(vals) != count:
            return "", f"{axis_id.upper()} static axis has {len(vals)} labels vs size {count}"
        labels = [
            f'      <LABEL index="{i}" value="{_xml_escape(v, {chr(34): "&quot;"})}" />'
            for i, v in enumerate(vals)
        ]
        return "\n".join((
            f'    <XDFAXIS id="{axis_id}" uniqueid="0x0">',
            f"      <indexcount>{count}</indexcount>",
            *labels,
            f"      <units>{_xml_escape(units)}</units>",
            f"      <decimalpl>{dec}</decimalpl>",
            "      <outputtype>1</outputtype>",
            '      <MATH equation="X"><VAR id="X" /></MATH>',
            "    </XDFAXIS>",
        )), None

    if _parse_bool(axis.get("flipx")) or _parse_bool(axis.get("flipy")):
        return "", f"{axis_id.upper()} axis sets flipx/flipy (unsupported)"
    addr = _parse_int(axis.get("storageaddress"))
    if addr is None:
        return "", f"{axis_id.upper()} axis missing storageaddress"
    enc = _encode_type(axis.get("storagetype") or sc.get("storagetype"), axis.get("endian") or sc.get("endian"), mem_endian)
    if enc is None:
        return "", f"{axis_id.upper()} axis has unsupported storagetype {axis.get('storagetype') or sc.get('storagetype')!r}"
    bits, flags = enc
    eq = to_xdf_equation(sc.get("toexpr"))
    return "\n".join((
        f'    <XDFAXIS id="{axis_id}" uniqueid="0x0">',
        f'      <EMBEDDEDDATA mmedtypeflags="{flags}" mmedaddress="0x{addr:X}" '
        f'mmedelementsizebits="{bits}" mmedcolcount="{count}" '
        'mmedmajorstridebits="0" mmedminorstridebits="0" />',
        f"      <indexcount>{count}</indexcount>",
        f"      <units>{_xml_escape(units)}</units>",
        f"      <decimalpl>{dec}</decimalpl>",
        "      <outputtype>1</outputtype>",
        f'      <MATH equation="{_xml_escape(eq, {chr(34): "&quot;"})}"><VAR id="X" /></MATH>',
        "    </XDFAXIS>",
    )), None


def convert_rom_to_xdf(
    defs: ParsedRomDefs,
    xmlid: str,
    *,
    title: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """Convert one resolved RomRaider ``<rom>`` into a TunerPro 1.60 ``.xdf``."""
    rid, tables, chain = resolve_rom(defs, xmlid)
    hdr_title = title or " ".join(p for p in (rid.make, rid.model, rid.year, rid.xmlid) if p) or rid.xmlid
    desc = (
        f"Converted offline from RomRaider ECU XML ({rid.xmlid}, inheritance: "
        f"{' -> '.join(chain)}, XML SHA-256 {defs.sha256[:16]}, "
        f"memmodel={rid.memmodel or 'unspecified'}, checksum={rid.checksum or 'unspecified'}). "
        "Review table orientation, scaling, and ECU checksum separately before editing any binary."
    )
    cats: list[str] = []
    cat_idx: dict[str, int] = {}
    body_lines: list[str] = []
    converted = 0
    converted_flags = 0
    skipped: list[dict[str, str]] = []
    uid = 0x2000

    for tbl in tables:
        name = str(tbl.get("name") or "(unnamed)")
        ttype = (tbl.get("type") or "1D").strip().lower()
        if ttype not in ("1d", "2d", "3d", "bitwiseswitch"):
            skipped.append({"name": name, "type": ttype, "reason": f"unsupported table type {tbl.get('type')!r}"})
            continue
        if _parse_bool(tbl.get("flipx")) or _parse_bool(tbl.get("flipy")):
            skipped.append({"name": name, "type": ttype, "reason": "flipx/flipy axis inversion unsupported"})
            continue
        addr = _parse_int(tbl.get("storageaddress"))
        if addr is None:
            skipped.append({"name": name, "type": ttype, "reason": "missing storageaddress"})
            continue
        sc = tbl.get("scaling") or {}
        storage = tbl.get("storagetype") or sc.get("storagetype")
        endian = tbl.get("endian") or sc.get("endian")
        enc = _encode_type(storage, endian, rid.memmodel_endian)
        if enc is None:
            skipped.append({"name": name, "type": ttype, "reason": f"unsupported storagetype {storage!r}"})
            continue
        bits, flags = enc
        units = sc.get("units") or "raw"
        dec = _parse_decimals(sc.get("format"))
        eq = to_xdf_equation(sc.get("toexpr"))
        cat_name = str(tbl.get("category") or "General")
        if cat_name not in cat_idx:
            cat_idx[cat_name] = len(cats)
            cats.append(cat_name)
        cat_ref = cat_idx[cat_name] + 1
        uid += 1
        note = str(tbl.get("description") or "")

        if ttype == "bitwiseswitch":
            is_float_f = (int(flags, 16) & 0x10000) != 0
            raw_bits = list(tbl.get("bits") or [])
            if is_float_f or bits not in (8, 16, 32) or not raw_bits:
                skipped.append({"name": name, "type": ttype, "reason": "BitwiseSwitch requires 8/16/32-bit integer storage and at least one <bit> entry"})
                continue
            uflags = f"0x{(int(flags, 16) & ~0x01):02X}"
            seen_pos: set[int] = set()
            emitted_here = 0
            for pos_s, bname in raw_bits:
                bpos = _parse_int(pos_s)
                if bpos is None or not (0 <= bpos < bits) or bpos in seen_pos:
                    skipped.append({"name": f"{name} [bit {pos_s}]", "type": ttype, "reason": f"invalid or duplicate bit position {pos_s!r} for {bits}-bit storage"})
                    continue
                seen_pos.add(bpos)
                if emitted_here > 0:
                    uid += 1
                ftitle = f"{name}: {bname}" if (bname and bname != name) else f"{name} [bit {bpos}]"
                body_lines.extend((
                    f'  <XDFFLAG uniqueid="0x{uid:X}">',
                    f"    <title>{_xml_escape(ftitle)}</title>",
                    *(f"    <description>{_xml_escape(note)}</description>" for _ in (0,) if note),
                    f'    <CATEGORYMEM index="0" category="0x{cat_ref:X}" />',
                    f'    <EMBEDDEDDATA mmedtypeflags="{uflags}" mmedaddress="0x{addr:X}" '
                    f'mmedelementsizebits="{bits}" />',
                    f"    <mask>0x{(1 << bpos):X}</mask>",
                    "  </XDFFLAG>",
                ))
                emitted_here += 1
                converted += 1
                converted_flags += 1
            continue

        if ttype == "1d":
            body_lines.extend((
                f'  <XDFCONSTANT uniqueid="0x{uid:X}">',
                f"    <title>{_xml_escape(name)}</title>",
                *(f"    <description>{_xml_escape(note)}</description>" for _ in (0,) if note),
                f'    <CATEGORYMEM index="0" category="0x{cat_ref:X}" />',
                f'    <EMBEDDEDDATA mmedtypeflags="{flags}" mmedaddress="0x{addr:X}" '
                f'mmedelementsizebits="{bits}" mmedmajorstridebits="0" mmedminorstridebits="0" />',
                f"    <units>{_xml_escape(units)}</units>",
                f"    <decimalpl>{dec}</decimalpl>",
                "    <outputtype>1</outputtype>",
                f'    <MATH equation="{_xml_escape(eq, {chr(34): "&quot;"})}"><VAR id="X" /></MATH>',
                "  </XDFCONSTANT>",
            ))
            converted += 1
            continue

        axes = tbl.get("axes") or {}
        if ttype == "2d":
            ax = _pick_axis(axes, "y") or _pick_axis(axes, "x")
            raw_size = (
                tbl.get("sizey")
                or tbl.get("sizex")
                or tbl.get("elements")
                or (ax.get("sizey") or ax.get("sizex") or ax.get("elements") if ax else None)
            )
            try:
                count = int(str(raw_size), 10)
            except (TypeError, ValueError):
                count = 0
            if count < 1 or count > 4096:
                skipped.append({"name": name, "type": ttype, "reason": f"invalid 2D size {raw_size!r}"})
                continue
            y_xml, y_err = _render_axis_xdf("y", count, ax, rid.memmodel_endian)
            if y_err:
                skipped.append({"name": name, "type": ttype, "reason": y_err})
                continue
            x_xml, _ = _render_axis_xdf("x", 1, None, rid.memmodel_endian)
            rows, cols = count, 1
            z_flags = flags
        else:
            ax_x = _pick_axis(axes, "x")
            ax_y = _pick_axis(axes, "y")
            try:
                cols = int(str(tbl.get("sizex") or (ax_x.get("sizex") or ax_x.get("elements") if ax_x else None)), 10)
                rows = int(str(tbl.get("sizey") or (ax_y.get("sizey") or ax_y.get("elements") if ax_y else None)), 10)
            except (TypeError, ValueError):
                cols = rows = 0
            if cols < 1 or rows < 1 or cols > 1024 or rows > 1024:
                skipped.append({"name": name, "type": ttype, "reason": f"invalid 3D size {cols}x{rows}"})
                continue
            swapxy = _parse_bool(tbl.get("swapxy"))
            x_xml, x_err = _render_axis_xdf("x", cols, ax_x, rid.memmodel_endian)
            if x_err:
                skipped.append({"name": name, "type": ttype, "reason": x_err})
                continue
            y_xml, y_err = _render_axis_xdf("y", rows, ax_y, rid.memmodel_endian)
            if y_err:
                skipped.append({"name": name, "type": ttype, "reason": y_err})
                continue
            # swapxy stores table cells column-major (mmedtypeflags bit 0x04).
            z_flags = f"0x{(int(flags, 16) | 0x04):X}" if swapxy else flags

        body_lines.extend((
            f'  <XDFTABLE uniqueid="0x{uid:X}" flags="0x0">',
            f"    <title>{_xml_escape(name)}</title>",
            *(f"    <description>{_xml_escape(note)}</description>" for _ in (0,) if note),
            f'    <CATEGORYMEM index="0" category="0x{cat_ref:X}" />',
            x_xml,
            y_xml,
            '    <XDFAXIS id="z">',
            f'      <EMBEDDEDDATA mmedtypeflags="{z_flags}" mmedaddress="0x{addr:X}" '
            f'mmedelementsizebits="{bits}" mmedrowcount="{rows}" mmedcolcount="{cols}" '
            'mmedmajorstridebits="0" mmedminorstridebits="0" />',
            f"      <units>{_xml_escape(units)}</units>",
            f"      <decimalpl>{dec}</decimalpl>",
            "      <outputtype>1</outputtype>",
            f'      <MATH equation="{_xml_escape(eq, {chr(34): "&quot;"})}"><VAR id="X" /></MATH>',
            "    </XDFAXIS>",
            "  </XDFTABLE>",
        ))
        converted += 1

    region_size = rid.filesize or 0x100000
    is_big = rid.memmodel_endian == "big"
    header = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<XDFFORMAT version="1.60">',
        "  <XDFHEADER>",
        "    <flags>0x1</flags>",
        "    <fileversion>1.0</fileversion>",
        f"    <deftitle>{_xml_escape(hdr_title)}</deftitle>",
        f"    <description>{_xml_escape(desc)}</description>",
        "    <author>GuzziOnBoard (RomRaider XML conversion)</author>",
        '    <BASEOFFSET offset="0" subtract="0" />',
        f'    <DEFAULTS datasizeinbits="8" sigdigits="2" outputtype="1" '
        f'signed="0" lsbfirst="{0 if is_big else 1}" float="0" />',
        f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{region_size:X}" '
        f'regioncolor="0x0" regionflags="0x0" name="ROM" desc="{_xml_escape(rid.xmlid)}" />',
        *(
            f'    <CATEGORY index="0x{i:X}" name="{_xml_escape(cname, {chr(34): "&quot;"})}" />'
            for i, cname in enumerate(cats)
        ),
        "  </XDFHEADER>",
    ]
    xml_out = "\n".join((*header, *body_lines, "</XDFFORMAT>")) + "\n"
    meta = {
        "xmlid": rid.xmlid,
        "rom": rid.as_dict(),
        "inheritance": chain,
        "total_tables": len(tables),
        "converted_tables": converted,
        "converted_flags": converted_flags,
        "skipped_count": len(skipped),
        "skipped_tables": skipped[:200],
        "categories": len(cats),
    }
    return xml_out, meta


def identify_image(defs: ParsedRomDefs, image: bytes | bytearray | memoryview) -> list[dict[str, Any]]:
    """Return every ``<rom>`` whose ``internalidaddress`` matches ``image``."""
    data = bytes(image)
    matches: list[dict[str, Any]] = []
    for xmlid in defs.order:
        rid, base_id, _ = defs.roms[xmlid]
        addr = rid.internalidaddress
        if addr is None or addr < 0:
            continue
        needle: bytes | None = None
        if rid.internalidstring:
            needle = rid.internalidstring.encode("latin-1", errors="ignore")
        elif rid.internalidhex:
            cleaned = re.sub(r"[^0-9a-fA-F]", "", rid.internalidhex)
            if cleaned and len(cleaned) % 2 == 0:
                needle = bytes.fromhex(cleaned)
        if not needle or addr + len(needle) > len(data):
            continue
        if data[addr : addr + len(needle)] == needle:
            matches.append({
                "xmlid": xmlid,
                "base": base_id,
                "address": f"0x{addr:X}",
                "matched_hex": needle.hex(),
                "filesize_matches": rid.filesize is None or rid.filesize == len(data),
                "rom": rid.as_dict(),
            })
    return matches


def _load_defs_with_includes(path: Path, *, max_files: int = 32) -> ParsedRomDefs:
    """Parse ``path`` and lazily resolve missing EcuFlash ``<include>`` bases
    strictly from sibling regular ``.xml`` files in ``path.parent``."""
    base_defs = parse_romraider_xml(_read_bounded_xml(path))
    roms = dict(base_defs.roms)
    scalings = dict(base_defs.scalings)
    order = list(base_defs.order)
    parent = path.parent.resolve()
    loaded_files: set[Path] = {path.resolve()}
    scanned_dir = False
    sibling_index: dict[str, Path] = {}

    def _missing_bases() -> list[str]:
        return [
            b for (_, b, _) in roms.values()
            if b is not None and b not in roms
        ]

    def _safe_sibling(candidate: Path) -> Path | None:
        try:
            st = candidate.lstat()
            if not stat.S_ISREG(st.st_mode):
                return None
            resolved = candidate.resolve()
            if resolved.parent != parent:
                return None
            return resolved
        except OSError:
            return None

    while len(loaded_files) < max_files:
        missing = _missing_bases()
        if not missing:
            break
        progress = False
        for need in missing:
            if "/" in need or "\\" in need or ".." in need:
                continue
            cand = _safe_sibling(parent / f"{need}.xml")
            if cand is None and not scanned_dir:
                scanned_dir = True
                for entry in sorted(parent.iterdir()):
                    if entry.suffix.lower() != ".xml":
                        continue
                    res = _safe_sibling(entry)
                    if res is None or res in loaded_files:
                        continue
                    try:
                        sub = parse_romraider_xml(_read_bounded_xml(res))
                    except (RomRaiderXmlError, OSError):
                        continue
                    for xid in sub.order:
                        sibling_index.setdefault(xid, res)
                    if len(sibling_index) >= 256:
                        break
            if cand is None:
                cand = sibling_index.get(need)
            if cand is None or cand in loaded_files:
                continue
            loaded_files.add(cand)
            sub = parse_romraider_xml(_read_bounded_xml(cand))
            for k, v in sub.scalings.items():
                scalings.setdefault(k, v)
            for xid in sub.order:
                if xid not in roms:
                    roms[xid] = sub.roms[xid]
                    order.append(xid)
            progress = True
            if len(loaded_files) >= max_files:
                break
        if not progress:
            break
    return ParsedRomDefs(
        sha256=base_defs.sha256,
        bytes=base_defs.bytes,
        roms=roms,
        scalings=scalings,
        order=tuple(order),
    )


def inspect_romraider_file(
    path: str,
    *,
    xmlid: str | None = None,
    search: str | None = None,
    limit: int = 200,
) -> dict[str, Any]:
    """Inspect a local RomRaider or EcuFlash XML file; optionally resolve one ``xmlid``."""
    abs_path = _require_abs_path(path)
    if xmlid is not None and not isinstance(xmlid, str):
        raise RomRaiderXmlError("xmlid must be a string or null")
    if search is not None and not isinstance(search, str):
        raise RomRaiderXmlError("search must be a string or null")
    if isinstance(limit, bool) or not isinstance(limit, int) or not (1 <= limit <= 2000):
        raise RomRaiderXmlError("limit must be an integer between 1 and 2000")
    defs = _load_defs_with_includes(Path(abs_path)) if xmlid else parse_romraider_xml(_read_bounded_xml(Path(abs_path)))
    if xmlid:
        rid, tables, chain = resolve_rom(defs, xmlid)
        return {
            "writes_file": False,
            "read_only": True,
            "path": abs_path,
            "sha256": defs.sha256,
            "bytes": defs.bytes,
            "rom_count": len(defs.roms),
            "rom": rid.as_dict(),
            "inheritance": chain,
            "table_count": len(tables),
            "tables": [
                {
                    "name": t.get("name"),
                    "category": t.get("category"),
                    "type": t.get("type") or "1D",
                    "storageaddress": t.get("storageaddress"),
                    "storagetype": t.get("storagetype") or (t.get("scaling") or {}).get("storagetype"),
                    "endian": t.get("endian") or (t.get("scaling") or {}).get("endian"),
                    "sizex": t.get("sizex"),
                    "sizey": t.get("sizey"),
                    "units": (t.get("scaling") or {}).get("units"),
                    "toexpr": (t.get("scaling") or {}).get("toexpr"),
                }
                for t in tables[:limit]
            ],
            "truncated": len(tables) > limit,
        }
    q = (search or "").strip().lower()
    rows = []
    for key in defs.order:
        rid, base_id, _ = defs.roms[key]
        if q:
            hay = " ".join(p for p in (rid.xmlid, rid.make, rid.model, rid.year, rid.ecuid, rid.memmodel) if p).lower()
            if q not in hay:
                continue
        rows.append({
            "xmlid": rid.xmlid,
            "base": base_id,
            "make": rid.make or None,
            "model": rid.model or None,
            "year": rid.year or None,
            "memmodel": rid.memmodel or None,
            "filesize": rid.filesize,
            "internalidaddress": f"0x{rid.internalidaddress:X}" if rid.internalidaddress is not None else None,
            "internalidstring": rid.internalidstring or None,
            "has_internal_id": bool(rid.internalidaddress is not None and (rid.internalidstring or rid.internalidhex)),
        })
    return {
        "writes_file": False,
        "read_only": True,
        "path": abs_path,
        "sha256": defs.sha256,
        "bytes": defs.bytes,
        "rom_count": len(defs.roms),
        "matched_rom_count": len(rows),
        "roms": rows[:limit],
        "truncated": len(rows) > limit,
    }


def identify_romraider_image(path: str, image_path: str) -> dict[str, Any]:
    """Match a local ROM binary against a local RomRaider XML definition file."""
    abs_xml = _require_abs_path(path)
    abs_img = _require_abs_path(image_path, "image_path")
    defs = parse_romraider_xml(_read_bounded_xml(Path(abs_xml)))
    img = _read_stable(Path(abs_img))
    matches = identify_image(defs, img)
    return {
        "writes_file": False,
        "path": abs_xml,
        "xml_sha256": defs.sha256,
        "image_path": abs_img,
        "image_sha256": hashlib.sha256(img).hexdigest(),
        "image_bytes": len(img),
        "rom_count": len(defs.roms),
        "matches": matches,
    }


def export_romraider_xdf(
    path: str,
    xmlid: str | None = None,
    *,
    output_path: str | None = None,
    title: str | None = None,
    install_to_user_xdfs: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Convert one ROM from a local RomRaider/EcuFlash XML into a TunerPro 1.60 ``.xdf``."""
    abs_path = _require_abs_path(path)
    if xmlid is not None and not isinstance(xmlid, str):
        raise RomRaiderXmlError("xmlid must be a string or null")
    if title is not None and not isinstance(title, str):
        raise RomRaiderXmlError("title must be a string or null")
    if not isinstance(install_to_user_xdfs, bool):
        raise RomRaiderXmlError("install_to_user_xdfs must be a boolean")
    primary = parse_romraider_xml(_read_bounded_xml(Path(abs_path)))
    defs = _load_defs_with_includes(Path(abs_path))
    target_id = xmlid
    if not target_id:
        if len(primary.roms) == 1:
            target_id = primary.order[0]
        else:
            raise RomRaiderXmlError(
                f"Definition contains {len(primary.roms)} ROMs; pass xmlid (or run identify with a ROM image)."
            )
    xml_text, meta = convert_rom_to_xdf(defs, target_id, title=title)
    xml_bytes = xml_text.encode("utf-8")

    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    if output_path is not None:
        abs_out = _require_abs_path(output_path, "output_path")
        dst = Path(abs_out)
        dst.parent.mkdir(parents=True, exist_ok=True)
        _write_output(dst, xml_bytes, force=force)
    elif install_to_user_xdfs:
        xdf_dir = resources.data_root() / "xdfs"
        xdf_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        dst = xdf_dir / f"romraider-{_safe_tag(target_id)}-{stamp}-{secrets.token_hex(4)}.xdf"
        _write_exclusive(dst, xml_bytes)
    else:
        out_dir = resources.data_root() / "research" / RESEARCH_SUBDIR
        out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        dst = out_dir / f"romraider-{_safe_tag(target_id)}-{stamp}-{secrets.token_hex(4)}.xdf"
        _write_exclusive(dst, xml_bytes)

    return {
        "writes_file": True,
        "installed_to_user_xdfs": bool(install_to_user_xdfs and output_path is None),
        "source_path": abs_path,
        "source_sha256": defs.sha256,
        "xdf_path": str(dst),
        "xdf_sha256": hashlib.sha256(xml_bytes).hexdigest(),
        "xdf_bytes": len(xml_bytes),
        "flash_ready": False,
        "hardware_tested": False,
        **meta,
    }


def _rr_storage_type(emb: Any) -> str | None:
    if emb.is_float:
        return "float" if emb.size_bits == 32 else None
    key = (emb.size_bits, bool(emb.signed))
    return {
        (8, False): "uint8",
        (8, True): "int8",
        (16, False): "uint16",
        (16, True): "int16",
        (32, False): "uint32",
        (32, True): "int32",
    }.get(key)


def _rr_format_str(decimalpl: int | None) -> str:
    d = 2 if decimalpl is None else max(0, min(6, int(decimalpl)))
    return "0" if d == 0 else "0." + ("0" * d)


def _rr_linear_exprs(factor: float, offset: float) -> tuple[str, str | None]:
    from .asam_a2l import _fmt_num

    if factor == 1.0 and offset == 0.0:
        return "x", "x"
    if factor == 0.0:
        return _fmt_num(offset), None
    if offset == 0.0:
        to_e = f"x*{_fmt_num(factor)}"
        fr_e = f"x/{_fmt_num(factor)}"
    elif factor == 1.0:
        to_e = f"x+{_fmt_num(offset)}" if offset > 0 else f"x-{_fmt_num(-offset)}"
        fr_e = f"x-{_fmt_num(offset)}" if offset > 0 else f"x+{_fmt_num(-offset)}"
    else:
        s_to = "+" if offset > 0 else "-"
        s_fr = "-" if offset > 0 else "+"
        to_e = f"x*{_fmt_num(factor)}{s_to}{_fmt_num(abs(offset))}"
        fr_e = f"(x{s_fr}{_fmt_num(abs(offset))})/{_fmt_num(factor)}"
    return to_e, fr_e


def _xml_attr(val: str) -> str:
    return _xml_escape(val, {'"': "&quot;"})


def convert_xdf_to_romraider_xml(
    xdf: Any,
    *,
    xmlid: str | None = None,
    make: str | None = None,
    model: str | None = None,
    memmodel: str | None = None,
    filesize: str | None = None,
    internalidaddress: str | None = None,
    internalidstring: str | None = None,
) -> tuple[str, dict[str, Any]]:
    """Export a parsed :class:`maps.XdfFile` to clean-room RomRaider ``<roms>`` XML."""
    from .winols_csv import _extract_linear_coeffs

    rom_xmlid = (xmlid or _safe_tag(xdf.title or "XDF_EXPORT") or "XDF_EXPORT").strip()
    if memmodel is not None and not isinstance(memmodel, str):
        raise RomRaiderXmlError("memmodel must be a string or null")
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        "<roms>",
        "  <rom>",
        "    <romid>",
        f"      <xmlid>{_xml_escape(rom_xmlid)}</xmlid>",
    ]
    if internalidaddress:
        lines.append(f"      <internalidaddress>{_xml_escape(str(internalidaddress).strip())}</internalidaddress>")
    if internalidstring:
        lines.append(f"      <internalidstring>{_xml_escape(str(internalidstring).strip())}</internalidstring>")
    if make:
        lines.append(f"      <make>{_xml_escape(str(make).strip())}</make>")
    if model:
        lines.append(f"      <model>{_xml_escape(str(model).strip())}</model>")
    if memmodel:
        lines.append(f"      <memmodel>{_xml_escape(memmodel.strip())}</memmodel>")
    if filesize:
        lines.append(f"      <filesize>{_xml_escape(str(filesize).strip())}</filesize>")
    elif getattr(xdf, "region_size", None):
        lines.append(f"      <filesize>{int(xdf.region_size)}B</filesize>")
    lines.append("    </romid>")

    skipped: list[dict[str, str]] = []
    exported_tables = 0
    exported_constants = 0
    seen_names: dict[str, int] = {}

    def _unique_name(base: str) -> str:
        raw_name = (base or "Unnamed").strip() or "Unnamed"
        key = raw_name.casefold()
        cnt = seen_names.get(key, 0)
        seen_names[key] = cnt + 1
        return raw_name if cnt == 0 else f"{raw_name} ({cnt + 1})"

    def _scaling_tag(units: str, factor: float, offset: float, dec: int | None) -> str:
        to_e, fr_e = _rr_linear_exprs(factor, offset)
        fr_attr = f' frexpr="{_xml_attr(fr_e)}"' if fr_e is not None else ""
        return (
            f'<scaling units="{_xml_attr(units or "raw")}" '
            f'toexpr="{_xml_attr(to_e)}"{fr_attr} format="{_rr_format_str(dec)}" />'
        )

    def _axis_lines(ax: Any, axis_letter: str, count: int) -> tuple[list[str] | None, str | None]:
        size_attr = "sizex" if axis_letter == "X" else "sizey"
        ax_name = f"{axis_letter} Axis"
        if ax is not None and ax.embedded is not None:
            ae = ax.embedded
            st = _rr_storage_type(ae)
            if st is None:
                return None, f"{axis_letter} axis uses unsupported width {ae.size_bits}"
            coeffs = _extract_linear_coeffs(ax.math)
            if coeffs is None:
                return None, f"{axis_letter} axis equation {ax.math!r} is not linear"
            end_str = "little" if (xdf.little_endian if ae.little_endian is None else ae.little_endian) else "big"
            return [
                f'      <table name="{ax_name}" type="{ax_name}" storageaddress="0x{ae.address:X}" '
                f'storagetype="{st}" endian="{end_str}" {size_attr}="{count}">',
                f"        {_scaling_tag(ax.units or '', coeffs[0], coeffs[1], 2)}",
                "      </table>",
            ], None
        labels = [
            str(ax.labels[k]) if (ax is not None and ax.labels and k < len(ax.labels)) else str(k)
            for k in range(count)
        ]
        out = [f'      <table name="{ax_name}" type="Static {ax_name}" {size_attr}="{count}">']
        for lbl in labels:
            out.append(f"        <data>{_xml_escape(lbl)}</data>")
        out.append("      </table>")
        return out, None

    for const in xdf.constants:
        e = const.embedded
        if e is None:
            skipped.append({"kind": "constant", "name": const.title, "reason": "missing EMBEDDEDDATA"})
            continue
        st = _rr_storage_type(e)
        if st is None:
            skipped.append({"kind": "constant", "name": const.title, "reason": f"unsupported width {e.size_bits}"})
            continue
        coeffs = _extract_linear_coeffs(const.math)
        if coeffs is None:
            skipped.append({"kind": "constant", "name": const.title, "reason": f"non-linear equation {const.math!r}"})
            continue
        end_str = "little" if (xdf.little_endian if e.little_endian is None else e.little_endian) else "big"
        cat = _xml_attr(const.category or "General")
        name = _unique_name(const.title)
        lines.append(
            f'    <table name="{_xml_attr(name)}" category="{cat}" type="1D" '
            f'storageaddress="0x{e.address:X}" storagetype="{st}" endian="{end_str}">'
        )
        if const.description:
            lines.append(f"      <description>{_xml_escape(const.description)}</description>")
        lines.append(f"      {_scaling_tag(const.units or '', coeffs[0], coeffs[1], const.decimalpl)}")
        lines.append("    </table>")
        exported_constants += 1

    for tbl in xdf.tables:
        e = tbl.embedded
        if e is None:
            skipped.append({"kind": "table", "name": tbl.title, "reason": "missing EMBEDDEDDATA"})
            continue
        st = _rr_storage_type(e)
        if st is None:
            skipped.append({"kind": "table", "name": tbl.title, "reason": f"unsupported width {e.size_bits}"})
            continue
        if not e.is_contiguous():
            skipped.append({"kind": "table", "name": tbl.title, "reason": "non-contiguous element stride"})
            continue
        coeffs = _extract_linear_coeffs(tbl.math)
        if coeffs is None:
            skipped.append({"kind": "table", "name": tbl.title, "reason": f"non-linear equation {tbl.math!r}"})
            continue
        rows_n = max(1, e.rows or (tbl.y.count if tbl.y else 1))
        cols_n = max(1, e.cols or (tbl.x.count if tbl.x else 1))
        end_str = "little" if (xdf.little_endian if e.little_endian is None else e.little_endian) else "big"
        cat = _xml_attr(tbl.category or "General")
        name = _unique_name(tbl.title)

        if rows_n == 1 and cols_n == 1:
            ttype = "1D"
            size_attrs = ""
            ax_blocks: list[str] = []
        elif rows_n > 1 and cols_n > 1:
            ttype = "3D"
            swap_attr = ' swapxy="true"' if e.column_major else ""
            size_attrs = f'{swap_attr} sizex="{cols_n}" sizey="{rows_n}"'
            xb, xe = _axis_lines(tbl.x, "X", cols_n)
            if xe or xb is None:
                skipped.append({"kind": "table", "name": tbl.title, "reason": xe or "X axis error"})
                continue
            yb, ye = _axis_lines(tbl.y, "Y", rows_n)
            if ye or yb is None:
                skipped.append({"kind": "table", "name": tbl.title, "reason": ye or "Y axis error"})
                continue
            ax_blocks = xb + yb
        else:
            ttype = "2D"
            if rows_n > 1:
                size_attrs = f' sizey="{rows_n}"'
                yb, ye = _axis_lines(tbl.y, "Y", rows_n)
                if ye or yb is None:
                    skipped.append({"kind": "table", "name": tbl.title, "reason": ye or "Y axis error"})
                    continue
                ax_blocks = yb
            else:
                size_attrs = f' sizey="{cols_n}"'
                xb, xe = _axis_lines(tbl.x, "Y", cols_n)
                if xe or xb is None:
                    skipped.append({"kind": "table", "name": tbl.title, "reason": xe or "X axis error"})
                    continue
                ax_blocks = xb

        lines.append(
            f'    <table name="{_xml_attr(name)}" category="{cat}" type="{ttype}" '
            f'storageaddress="0x{e.address:X}" storagetype="{st}" endian="{end_str}"{size_attrs}>'
        )
        if tbl.description:
            lines.append(f"      <description>{_xml_escape(tbl.description)}</description>")
        lines.append(f"      {_scaling_tag(tbl.units or '', coeffs[0], coeffs[1], tbl.decimalpl)}")
        lines.extend(ax_blocks)
        lines.append("    </table>")
        exported_tables += 1

    for flag in xdf.flags:
        skipped.append({"kind": "flag", "name": flag.title, "reason": "bitmask XDFFLAG not exported"})

    lines.extend(("  </rom>", "</roms>", ""))
    xml_text = "\n".join(lines)
    return xml_text, {
        "xmlid": rom_xmlid,
        "xdf_title": xdf.title,
        "exported_tables": exported_tables,
        "exported_constants": exported_constants,
        "exported_items": exported_tables + exported_constants,
        "skipped_count": len(skipped),
        "skipped_items": skipped[:100],
    }


def export_xdf_to_romraider_xml(
    path: str,
    *,
    xmlid: str | None = None,
    make: str | None = None,
    model: str | None = None,
    memmodel: str | None = None,
    filesize: str | None = None,
    internalidaddress: str | None = None,
    internalidstring: str | None = None,
    output_path: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Export a local TunerPro ``.xdf`` (plain or encrypted) to RomRaider XML."""
    from . import maps, xdf_decrypt

    abs_path = _require_abs_path(path)
    raw = _read_bounded_xml(Path(abs_path))
    try:
        plain = xdf_decrypt.decrypt(raw).data if xdf_decrypt.is_encrypted(raw) else raw
        try:
            xdf_text = plain.decode("utf-8-sig")
        except UnicodeDecodeError:
            xdf_text = plain.decode("latin-1")
        xdf = maps.XdfFile.from_string(xdf_text)
    except Exception as exc:
        raise RomRaiderXmlError(f"Cannot parse XDF {abs_path}: {exc}") from exc

    xml_text, meta = convert_xdf_to_romraider_xml(
        xdf,
        xmlid=xmlid,
        make=make,
        model=model,
        memmodel=memmodel,
        filesize=filesize,
        internalidaddress=internalidaddress,
        internalidstring=internalidstring,
    )
    if meta["exported_items"] == 0:
        raise RomRaiderXmlError(
            f"No exportable tables or constants in XDF (skipped {meta['skipped_count']}); no XML written."
        )
    xml_bytes = xml_text.encode("utf-8")
    # Self-verify generated RomRaider XML parses cleanly back through our reader.
    try:
        re_parsed = parse_romraider_xml(xml_bytes)
        resolve_rom(re_parsed, meta["xmlid"])
    except Exception as exc:
        raise RomRaiderXmlError(f"Generated RomRaider XML failed self-check: {exc}") from exc

    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    if output_path is not None:
        dst = Path(_require_abs_path(output_path, "output_path"))
        dst.parent.mkdir(parents=True, exist_ok=True)
        _write_output(dst, xml_bytes, force=force)
    else:
        out_dir = resources.data_root() / "research" / RESEARCH_SUBDIR
        out_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        dst = out_dir / f"xdf-{_safe_tag(meta['xmlid'])}-{stamp}-{secrets.token_hex(4)}.xml"
        _write_exclusive(dst, xml_bytes)

    return {
        "writes_file": True,
        "source_path": abs_path,
        "source_sha256": hashlib.sha256(raw).hexdigest(),
        "xml_path": str(dst),
        "xml_sha256": hashlib.sha256(xml_bytes).hexdigest(),
        "xml_bytes": len(xml_bytes),
        "flash_ready": False,
        "hardware_tested": False,
        **meta,
    }
