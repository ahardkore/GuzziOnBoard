"""Audit a third-party XDF before anyone edits a calibration with it.

The tuning surface this project ships only ever loads definitions it can justify:
the 128 bundled files have a recorded upstream URL and a pinned hash, and files
authored here carry a provenance statement and an ``authored-not-reviewed``
marker.  A definition downloaded from somewhere else has neither, and until now
there was no way to ask the one question that matters about it - *does this
describe a real image, or does it only look like it does?*

That question is not rhetorical.  A definition is a list of addresses and
scalings; nothing in the file has to correspond to anything.  Point a 16-bit fuel
table at a uniform 0x5A fill and this project's own renderer returns 23.13 ms for
every cell - a number inside a fuel table's plausible range, produced from a byte
that means nothing.  The renderer is behaving correctly: it was handed an address
and it read it.  The defect is upstream, in a definition nobody checked.

:func:`audit_xdf` states the checks a definition can be held to *without* an
image, and :func:`audit_against_image` adds the ones that need one:

* **structure** - does the file use the XDF elements this reader implements, or
  elements nobody implements (a "definition" with invented tags parses as an
  empty or partial file, and an editor that silently ignores them shows nothing);
* **coherence** - are the item's own declared dimensions consistent (a 16x16
  table whose axis declares 16 and whose data declares 256 cells is fine; one
  that declares 20 cells for 260 addresses is not);
* **addresses** - do the named addresses fit inside the image size the file's own
  higher addresses imply, and does a *plausible* image render the tables at all;
* **landmarks** - what does a real image say.  A rev limiter is the cheapest
  oracle in a motorcycle calibration: a 16-bit value at a hard-cut address should
  land near the engine's redline, and 0 or 65535 is a refusal, not a limiter.

A definition that passes every one of these is still only *structurally*
plausible.  Nothing here can say a table is fuel; that needs a named source, which
is why the report never uses the word "verified" for an unprovenanced file.
"""
from __future__ import annotations

import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import maps
from .maps import XdfError

SCHEMA = "guzzionboard.xdf-audit/v1"

#: Elements this reader implements.  Anything else in a file is either a
#: vendor extension or an invention, and either way it is a table the operator
#: will not be able to edit through this project.
KNOWN_ELEMENTS = frozenset({
    "XDFFORMAT", "XDFHEADER", "flags", "description", "deftitle", "author",
    "fileversion", "BASEOFFSET", "DEFAULTS", "REGION", "CATEGORY",
    "XDFTABLE", "XDFAXIS", "XDFCONSTANT", "XDFFLAG", "XDFPATCH",
    "XDFPATCHENTRY", "XDFCHECKSUM", "EMBEDDEDDATA", "LABEL", "MATH", "VAR",
    "CATEGORYMEM", "title", "units", "decimalpl", "decimalplaces", "min", "max",
    "outputtype", "indexcount", "embedinfo", "datatype", "unittype", "DALINK",
    "datasizeinbits", "mmedtypeflags",
})

#: A hard rev limiter should sit in this band, in RPM.  Below is an idle or a
#: stub, above is a value that was never RPM (0xFFFF is the classic empty flash).
REV_LIMITER_RANGE = (2_000, 20_000)

#: Element sizes a real Denso/Mitsubishi calibration uses; 3-byte tables do not
#: exist in XDF and usually mean an address was mistaken for a width.
SANE_ELEMENT_BITS = frozenset({8, 16, 32})

#: An image this generator should be plausible against: motorcycle flashes run
#: from 64 KiB to 4 MiB.
IMAGE_SIZE_RANGE = (64 * 1024, 4 * 1024 * 1024)


@dataclass
class Finding:
    """One thing the audit can state about a definition, with its evidence."""

    level: str            # "fatal" | "warning" | "note"
    code: str
    detail: str
    items: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {"level": self.level, "code": self.code, "detail": self.detail,
                "items": self.items}


def _fatal(code: str, detail: str, items: list[str] | None = None) -> Finding:
    return Finding("fatal", code, detail, items or [])


def _warn(code: str, detail: str, items: list[str] | None = None) -> Finding:
    return Finding("warning", code, detail, items or [])


def _note(code: str, detail: str, items: list[str] | None = None) -> Finding:
    return Finding("note", code, detail, items or [])


def _unknown_elements(text: str) -> dict[str, int]:
    """Tags the file uses that this reader does not implement, with counts."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return {}
    counts: dict[str, int] = {}
    for node in root.iter():
        tag = str(node.tag)
        if tag in KNOWN_ELEMENTS:
            continue
        counts[tag] = counts.get(tag, 0) + 1
    return counts


def audit_xdf(path: str | Path) -> dict[str, Any]:
    """Everything that can be said about a definition without an image."""
    path = Path(path)
    raw = maps.read_xdf_bytes(path)
    # Decode exactly the way the reader does. Guessing an encoding here made the
    # audit report "unparseable" on a file the reader loads happily, which is the
    # one failure mode an audit must not have.
    text = raw.decode("ISO-8859-1")

    findings: list[Finding] = []
    parsed: maps.XdfFile | None = None
    try:
        parsed = maps.XdfFile.from_string(text)
    except (XdfError, ET.ParseError) as exc:
        findings.append(_fatal(
            "unparseable",
            f"this reader cannot load the file at all: {exc}",
        ))

    unknown = _unknown_elements(text)
    if unknown:
        listed = [f"<{tag}> x{count}" for tag, count in sorted(unknown.items())]
        findings.append(_fatal(
            "unknown-elements",
            "the file uses elements this reader does not implement - a real "
            "TunerPro definition uses EMBEDDEDDATA, MATH, XDFAXIS and the rest of "
            "the format, so these are either vendor extensions this project "
            "ignores or tags that do not exist in XDF",
            listed,
        ))

    header_endian = "unknown"
    if parsed is not None:
        header_endian = "little" if parsed.little_endian else "big"
        findings.extend(_coherence_findings(parsed, header_endian))
        # XdfFile deliberately adopts an axis's count when an item's own
        # dimensions contradict it - right for rendering, and it erases the
        # contradiction from the parsed model. Read the raw nodes instead.
        findings.extend(_raw_dimension_findings(text))

    if not parsed or not (parsed.tables or parsed.constants or parsed.flags):
        findings.append(_fatal(
            "no-items",
            "the file yields no table, constant or flag; there is nothing to edit "
            "and no address to check",
        ))

    top = 0
    items = (list(parsed.tables) + list(parsed.constants) + list(parsed.flags)) \
        if parsed else []
    for item in items:
        embedded = getattr(item, "embedded", None)
        if embedded is not None:
            top = max(top, embedded.address)
    minimum = None
    if top:
        minimum = 1 << (top.bit_length()) if top & (top - 1) else top
        if not IMAGE_SIZE_RANGE[0] <= minimum <= IMAGE_SIZE_RANGE[1]:
            findings.append(_warn(
                "implausible-extent",
                f"the highest address named is 0x{top:X}, which needs an image of at "
                f"least {minimum} bytes - outside the {IMAGE_SIZE_RANGE[0]}-"
                f"{IMAGE_SIZE_RANGE[1]} an ECU flash of this era occupies",
            ))

    return {
        "schema": SCHEMA,
        "mode": "structure",
        "path": str(path),
        "bytes": len(raw),
        "parsed": parsed is not None,
        "format_version": parsed.format_version if parsed else "",
        "byte_order": header_endian,
        "counts": {
            "tables": len(parsed.tables) if parsed else 0,
            "constants": len(parsed.constants) if parsed else 0,
            "flags": len(parsed.flags) if parsed else 0,
        },
        "highest_address": top,
        "minimum_image_bytes": minimum,
        "findings": [finding.as_dict() for finding in findings],
        "fatal": sum(1 for f in findings if f.level == "fatal"),
        "warnings": sum(1 for f in findings if f.level == "warning"),
    }


def _raw_dimension_findings(text: str) -> list[Finding]:
    """Axis/data disagreement, read from the XML before the reader reconciles it."""
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return []
    inconsistent: list[str] = []
    for table in root.iter("XDFTABLE"):
        title = (table.findtext("title") or "(untitled)").strip()
        z = next((node for node in table.findall("XDFAXIS")
                  if node.get("id") == "z"), None)
        if z is None:
            continue
        embedded = z.find("EMBEDDEDDATA")
        if embedded is None:
            continue
        declared = {axis: embedded.get(f"mmed{axis}count")
                    for axis in ("row", "col")}
        for axis_id, key in (("x", "col"), ("y", "row")):
            axis = next((node for node in table.findall("XDFAXIS")
                         if node.get("id") == axis_id), None)
            if axis is None:
                continue
            count = (axis.findtext("indexcount") or "").strip()
            declared_val = declared[key]
            if not count or declared_val is None:
                continue
            if count != declared_val.strip():
                inconsistent.append(
                    f"{title}: the {axis_id} axis declares {count} breakpoints but "
                    f"the data declares {declared_val} {key}s")
    if not inconsistent:
        return []
    return [_warn(
        "inconsistent-dimensions",
        "the item's axes and its own data disagree about their size. This reader "
        "follows the axis, so it renders - and an editor following the data would "
        "index different cells from the same file",
        inconsistent,
    )]


def _coherence_findings(parsed: maps.XdfFile, header_endian: str) -> list[Finding]:
    findings: list[Finding] = []
    inconsistent: list[str] = []
    odd_widths: list[str] = []
    for table in parsed.tables:
        embedded = table.embedded
        if embedded is None:
            continue
        if embedded.size_bits not in SANE_ELEMENT_BITS:
            odd_widths.append(f"{table.title}: {embedded.size_bits}-bit cells")
        declared = embedded.rows * embedded.cols
        if declared and declared > maps.MAX_XDF_CELLS:
            inconsistent.append(
                f"{table.title}: {declared} cells exceeds the reader's limit")
    if inconsistent:
        findings.append(_warn(
            "inconsistent-dimensions",
            "the item's axes and its data disagree about their own size; an editor "
            "repeating one of these numbers would index the wrong cell",
            inconsistent,
        ))
    if odd_widths:
        findings.append(_warn(
            "odd-cell-width",
            "these items declare a cell width outside 8/16/32 bits",
            odd_widths,
        ))
    findings.append(_note(
        "byte-order",
        f"the header declares {header_endian}-endian data; a Denso SuperH/M32R "
        "calibration of Kawasaki's era is big-endian, so a little-endian header is "
        "evidence the file was written for different hardware",
    ))
    return findings


def audit_against_image(path: str | Path, image: str | Path, *,
                        address_base: int = 0,
                        rev_limiter_titles: tuple[str, ...] = ("rev",)) -> dict[str, Any]:
    """Adds the checks that need an image: does it render, and does it land?

    The landmark test is deliberately narrow.  A rev limiter is the one item in a
    calibration whose *value* can be checked without knowing the layout: a hard
    cut near the redline is a limiter, and 0 / 65535 is an empty word.  No other
    claim is made - a table that renders is a table that renders.
    """
    from .firmware import FirmwareImage

    report = audit_xdf(path)
    data = Path(image).read_bytes()
    report = {**report, "mode": "structure+image", "image": str(image),
              "image_bytes": len(data)}
    findings = report["findings"]

    if report["highest_address"] >= len(data):
        findings.append(_fatal(
            "image-too-small",
            f"the definition names 0x{report['highest_address']:X} but the image is "
            f"{len(data)} bytes, so those items cannot be read at all",
        ).as_dict())
    if not IMAGE_SIZE_RANGE[0] <= len(data) <= IMAGE_SIZE_RANGE[1]:
        findings.append(_warn(
            "implausible-image",
            f"{len(data)} bytes is outside the {IMAGE_SIZE_RANGE[0]}-"
            f"{IMAGE_SIZE_RANGE[1]} range a motorcycle flash of this era occupies",
        ).as_dict())

    try:
        parsed = maps.XdfFile.from_file(path)
        rendered = parsed.render(FirmwareImage.from_file(image),
                                 address_base=address_base)
    except (XdfError, OSError) as exc:
        findings.append(_fatal(
            "render-failed", f"the definition could not be rendered: {exc}").as_dict())
        report["rendered"] = 0
        report["findings"] = findings
        return report

    report["rendered"] = len(rendered["tables"])
    report["render_errors"] = len(rendered["errors"])
    if rendered["errors"]:
        findings.append(_fatal(
            "render-errors",
            "these items could not be read from the image at the address they name",
            [error["reason"] for error in rendered["errors"][:8]],
        ).as_dict())

    flat: list[str] = []
    for table in rendered["tables"]:
        cells = [cell for row in table["values"] for cell in row]
        distinct = len({round(cell, 6) for cell in cells})
        if len(cells) > 4 and distinct == 1:
            flat.append(f"{table['title']}: {len(cells)} cells all equal {cells[0]}")
    if flat:
        findings.append(_fatal(
            "flat-tables",
            "these tables render as one repeated value across the whole map. A real "
            "fuel or ignition map varies with load and speed; a flat map is what a "
            "wrong address looks like",
            flat,
        ).as_dict())

    landmarks = _landmark_values(parsed, rendered, rev_limiter_titles)
    report["landmarks"] = landmarks
    bad = [item for item in landmarks if not item["plausible"]]
    if bad:
        findings.append(_fatal(
            "landmark-implausible",
            "a rev limiter is the one item whose value can be checked without "
            "knowing the layout: a hard cut near the redline is a limiter, and 0 or "
            "65535 is an empty word. These landed outside "
            f"{REV_LIMITER_RANGE[0]}-{REV_LIMITER_RANGE[1]} RPM",
            [f"{item['title']}: {item['value']}" for item in bad],
        ).as_dict())
    elif landmarks:
        findings.append(_note(
            "landmark-plausible",
            "the rev limiter landed inside a plausible RPM band - one anchor, not a "
            "review of the definition",
        ).as_dict())

    report["findings"] = findings
    report["fatal"] = sum(1 for f in findings if f["level"] == "fatal")
    report["warnings"] = sum(1 for f in findings if f["level"] == "warning")
    return report


def _landmark_values(parsed: maps.XdfFile, rendered: dict,
                     titles: tuple[str, ...]) -> list[dict[str, Any]]:
    by_title = {row["title"]: row for row in rendered["constants"]}
    out: list[dict[str, Any]] = []
    for constant in parsed.constants:
        lowered = constant.title.lower()
        if not any(token in lowered for token in titles):
            continue
        row = by_title.get(constant.title)
        if row is None:
            continue
        value = row.get("value")
        if not isinstance(value, (int, float)):
            continue
        plausible = REV_LIMITER_RANGE[0] <= value <= REV_LIMITER_RANGE[1]
        out.append({"title": constant.title, "value": value,
                    "plausible": plausible})
    return out


def verdict(report: dict[str, Any]) -> str:
    """One word for the whole report, in the vocabulary the rest of the app uses."""
    if report.get("fatal"):
        return "refused"
    if report.get("warnings"):
        return "structurally-plausible-with-warnings"
    return "structurally-plausible"
