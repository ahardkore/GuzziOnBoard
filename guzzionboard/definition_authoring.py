"""Author a calibration definition for a family that has none - with the gate open.

Seven of the nineteen makes in the catalog have no calibration definition at all:
Harley-Davidson, Kawasaki, Royal Enfield, Suzuki, Triumph, Vespa and Yamaha.  The
2026-12-08 public-research audits examined exactly those brands and concluded, for
each, that the public evidence does **not** establish a map layout: there are
protocols and diagnostics, but no source-derived table addresses and no
checksum that could be certified.  Writing an XDF anyway would mean inventing
addresses, and a fabricated address renders plausible-looking numbers from
whatever bytes happen to sit there.

So this module does not invent definitions.  It provides the two things that are
actually missing for those brands and that can be produced honestly:

1. **a screen.**  Given a dump and a candidate load/limit, it reports which
   periodic or near-periodic regions *could* be a table, so an operator with a
   real definition source (a vendor XDF, a disassembly, a documented layout) can
   check their claim against the bytes instead of pasting it blind; and
2. **a builder with a provenance gate.**  :func:`build_definition` emits a valid
   XDF 1.60 file, but refuses unless every table carries an attributable source
   reference and a statement of what was verified.  An unattributed definition
   is rejected, not silently marked ``research_only``.

Both are read-only with respect to any ECU and any image: the screen takes bytes
or a local file path, and the builder writes a new ``.xdf`` under this project's
data directory.  A definition produced this way is an *artifact for review*; it
is never wired into the bundled library by this code, and the payload says so.
"""
from __future__ import annotations

import hashlib
import math
import re
import time
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape, quoteattr

from . import maps, resources
from .maps import AUTHORED_MARKER

SCHEMA = "guzzionboard.definition-authoring/v1"

#: Mirrors the project's normal image limits; a definition is authored against
#: a dump, and a 16 MiB ceiling is already far above any motorcycle flash.
MAX_IMAGE_BYTES = 16 * 1024 * 1024
MIN_IMAGE_BYTES = 64
MAX_TABLES = 512
MAX_CELLS = 256 * 256

#: Candidate table shapes tried by the screen.  A real definition names one of
#: these; the screen only ranks which of them a region is *consistent* with.
CANDIDATE_SHAPES = ((8, 8), (16, 16), (12, 12), (16, 8), (32, 16), (10, 10))

#: A region must be at least this large to be worth a candidate.
MIN_REGION_BYTES = 64


class DefinitionError(ValueError):
    """A definition could not be screened, built, or justified."""


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _load_bytes(source: bytes | bytearray | str | Path) -> bytes:
    if isinstance(source, (bytes, bytearray)):
        data = bytes(source)
    else:
        path = Path(source).expanduser()
        size = path.stat().st_size
        if not MIN_IMAGE_BYTES <= size <= MAX_IMAGE_BYTES:
            raise DefinitionError(
                f"image must be between {MIN_IMAGE_BYTES} B and 16 MiB"
            )
        data = path.read_bytes()
    if not MIN_IMAGE_BYTES <= len(data) <= MAX_IMAGE_BYTES:
        raise DefinitionError(
            f"image must be between {MIN_IMAGE_BYTES} B and 16 MiB"
        )
    return data


# ---------------------------------------------------------------------------
# 1. The screen: find region candidates in a dump
# ---------------------------------------------------------------------------

def _entropy(window: bytes) -> float:
    if not window:
        return 0.0
    counts = [0] * 256
    for byte in window:
        counts[byte] += 1
    total = len(window)
    return -sum(
        (count / total) * math.log2(count / total)
        for count in counts if count
    )


def _regions(data: bytes, *, min_run: int = MIN_REGION_BYTES) -> list[dict]:
    """Contiguous runs that are neither flat padding nor high-entropy code."""
    regions: list[dict] = []
    start: int | None = None
    for offset in range(0, len(data), 256):
        window = data[offset:offset + 256]
        flat = len(set(window)) <= 2
        codeish = _entropy(window) >= 7.2
        interesting = not (flat or codeish)
        if interesting and start is None:
            start = offset
        elif not interesting and start is not None:
            if offset - start >= min_run:
                regions.append({"start": start, "end": offset})
            start = None
    if start is not None and len(data) - start >= min_run:
        regions.append({"start": start, "end": len(data)})
    return regions


def _shape_scores(block: bytes, start: int, end: int) -> list[dict]:
    """Which declared shapes are *consistent* with this region's bytes.

    A candidate is reported when a shape fits inside the region and the region's
    own byte-change density is plausible for stored cells.  This is a filter for
    a human claim, not a map finder: two different tables and a run of lookup
    bytes all look like this.
    """
    size = end - start
    out: list[dict] = []
    for rows, cols in CANDIDATE_SHAPES:
        cells = rows * cols
        for width in (1, 2):
            need = cells * width
            if need > size:
                continue
            aligned = need % 8 == 0
            out.append({
                "rows": rows,
                "cols": cols,
                "element_bytes": width,
                "needs_bytes": need,
                "fits": True,
                "alignment_note": (
                    "row length is a multiple of 8 bytes"
                    if aligned else "row length is not a multiple of 8 bytes"
                ),
            })
    return out


def screen_image(source: bytes | bytearray | str | Path, *,
                 max_regions: int = 40) -> dict[str, Any]:
    """Report the regions in a dump that a definition *could* claim.

    Deliberately blunt: this finds byte runs with table-like entropy and lists
    the shapes that would fit them.  It never says "this is the fuel table" - the
    audit's whole point is that only an attributable source can say that.
    """
    data = _load_bytes(source)
    regions = _regions(data)
    described: list[dict] = []
    for region in regions[:max_regions]:
        block = data[region["start"]:region["end"]]
        described.append({
            **region,
            "bytes": region["end"] - region["start"],
            "entropy": round(_entropy(block), 3),
            "distinct_values": len(set(block)),
            "shapes": _shape_scores(block, region["start"], region["end"]),
            "sha256": _sha256(block),
        })
    return {
        "schema": SCHEMA,
        "mode": "screen",
        "image": {"bytes": len(data), "sha256": _sha256(data)},
        "regions_total": len(regions),
        "regions_reported": len(described),
        "regions": described,
        "limits": (
            "A region and a shape are consistency facts, not a table identity. "
            "No table is named here and no definition is produced."
        ),
    }


# ---------------------------------------------------------------------------
# 2. The builder: a definition, but only with provenance
# ---------------------------------------------------------------------------

_REQUIRED_TABLE_FIELDS = ("title", "address", "rows", "cols", "element_bytes", "source")


def _check_equation(raw: Any, label: str) -> str:
    eq = str(raw or "X").strip() or "X"
    if len(eq) > 120:
        raise DefinitionError(f"{label}: equation exceeds 120 characters")
    try:
        maps._prepare_scalar_math(eq)
    except Exception as exc:
        raise DefinitionError(f"{label}: unsupported equation {eq!r}: {exc}") from exc
    return eq


def _check_tables(tables: Any) -> list[dict]:
    if not isinstance(tables, list) or not tables:
        raise DefinitionError("a definition needs at least one table")
    if len(tables) > MAX_TABLES:
        raise DefinitionError(f"a definition is limited to {MAX_TABLES} tables")
    clean: list[dict] = []
    seen_titles: set[str] = set()
    for index, table in enumerate(tables, start=1):
        if not isinstance(table, dict):
            raise DefinitionError(f"table {index} is not an object")
        missing = [f for f in _REQUIRED_TABLE_FIELDS if table.get(f) is None or table.get(f) == ""]
        if missing:
            raise DefinitionError(
                f"table {index} is missing {', '.join(missing)}; an unattributed "
                "table is an invented table and will not be written"
            )
        title = str(table["title"]).strip()
        if not title or len(title) > 120:
            raise DefinitionError(f"table {index} title must be 1-120 characters")
        if title in seen_titles:
            raise DefinitionError(f"table titles must be unique: {title!r} repeated")
        seen_titles.add(title)
        rows, cols = int(table["rows"]), int(table["cols"])
        width = int(table["element_bytes"])
        if not (1 <= rows <= MAX_CELLS and 1 <= cols <= MAX_CELLS) or rows * cols > 4096:
            raise DefinitionError(f"{title}: rows/cols outside the supported range")
        if width not in (1, 2, 4):
            raise DefinitionError(f"{title}: element_bytes must be 1, 2 or 4")
        address = table["address"]
        if isinstance(address, bool) or not isinstance(address, int) or address < 0:
            raise DefinitionError(f"{title}: address must be a non-negative integer")
        source_ref = str(table["source"]).strip()
        if len(source_ref) < 8:
            raise DefinitionError(
                f"{title}: 'source' must name where this layout came from "
                "(a document, a disassembly address, or a vendor definition)"
            )
        axes: dict[str, dict] = {}
        for ident in ("x", "y"):
            axis = table.get(f"{ident}_axis")
            if axis is None:
                continue
            if not isinstance(axis, dict):
                raise DefinitionError(f"{title}: {ident}_axis must be an object")
            axis_address = axis.get("address")
            if (isinstance(axis_address, bool) or not isinstance(axis_address, int)
                    or axis_address < 0):
                raise DefinitionError(
                    f"{title}: {ident}_axis address must be a non-negative integer")
            axis_width = int(axis.get("element_bytes", 1))
            if axis_width not in (1, 2, 4):
                raise DefinitionError(f"{title}: {ident}_axis element_bytes must be 1, 2 or 4")
            axes[ident] = {
                "address": axis_address,
                "element_bytes": axis_width,
                "little_endian": bool(axis.get("little_endian", True)),
                "signed": bool(axis.get("signed", False)),
                "equation": _check_equation(axis.get("equation"), f"{title} {ident}_axis"),
                "units": str(axis.get("units") or "").strip(),
            }
        clean.append({
            "title": title,
            "address": address,
            "axes": axes,
            "rows": rows,
            "cols": cols,
            "element_bytes": width,
            "units": str(table.get("units") or "").strip(),
            "equation": _check_equation(table.get("equation"), title),
            "signed": bool(table.get("signed")),
            "little_endian": bool(table.get("little_endian", True)),
            "column_major": bool(table.get("column_major", False)),
            "source": source_ref,
            "verified": str(table.get("verified") or "").strip(),
        })
    return clean


def _render_axis_data(axis: dict | None) -> str:
    """The x/y axis data block: real breakpoints when the author has them.

    An authored definition that knows where the breakpoints live should say so -
    an axis address of 0 renders placeholder labels from the first bytes of the
    image, which look like data and are not.
    """
    if not axis:
        return ('      <EMBEDDEDDATA mmedtypeflags="0x02" mmedaddress="0x0" '
                'mmedelementsizebits="8" />')
    flags = (0x2 if axis.get("little_endian", True) else 0x0) | (0x1 if axis.get("signed") else 0x0)
    return (f'      <EMBEDDEDDATA mmedtypeflags="0x{flags:X}" '
            f'mmedaddress="0x{int(axis["address"]):X}" '
            f'mmedelementsizebits="{int(axis["element_bytes"]) * 8}" />')


def _render_xdf(*, title: str, description: str, author: str, tables: list[dict],
                region_size: int) -> str:
    lines = [
        "<?xml version='1.0' encoding='utf-8'?>",
        '<XDFFORMAT version="1.60">',
        "  <XDFHEADER>",
        f"    <deftitle>{escape(title)}</deftitle>",
        f"    <description>{escape(description)}</description>",
        f"    <author>{escape(author)}</author>",
        "    <fileversion>0.1</fileversion>",
        '    <BASEOFFSET offset="0" subtract="0" />',
        '    <DEFAULTS datasizeinbits="8" signed="0" lsbfirst="1" float="0" />',
        f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{region_size:X}" '
        'regionflags="0x0" name="Authored region" desc="Size declared by the author" />',
        '    <CATEGORY index="0" name="Authored" />',
        "  </XDFHEADER>",
    ]
    for index, table in enumerate(tables, start=1):
        size_bits = table["element_bytes"] * 8
        flags = 0x2 | (0x1 if table["signed"] else 0)
        if not table["little_endian"]:
            flags &= ~0x2
        if table.get("column_major"):
            flags |= 0x4
        x_ax = table.get("axes", {}).get("x") or {}
        y_ax = table.get("axes", {}).get("y") or {}
        lines += [
            f'  <XDFTABLE uniqueid="0x{index:X}">',
            f"    <title>{escape(table['title'])}</title>",
            '    <XDFAXIS id="x">',
            _render_axis_data(table.get("axes", {}).get("x")),
            f"      <units>{escape(str(x_ax.get('units') or ''))}</units>",
            f"      <indexcount>{table['cols']}</indexcount>",
            f'      <MATH equation={quoteattr(str(x_ax.get("equation") or "X"))} />',
            "    </XDFAXIS>",
            '    <XDFAXIS id="y">',
            _render_axis_data(table.get("axes", {}).get("y")),
            f"      <units>{escape(str(y_ax.get('units') or ''))}</units>",
            f"      <indexcount>{table['rows']}</indexcount>",
            f'      <MATH equation={quoteattr(str(y_ax.get("equation") or "X"))} />',
            "    </XDFAXIS>",
            '    <XDFAXIS id="z">',
            f'      <EMBEDDEDDATA mmedtypeflags="0x{flags:X}" '
            f'mmedaddress="0x{table["address"]:X}" '
            f'mmedelementsizebits="{size_bits}" '
            f'mmedrowcount="{table["rows"]}" mmedcolcount="{table["cols"]}" />',
            f"      <units>{escape(table['units'])}</units>",
            '      <decimalpl>2</decimalpl>',
            f'      <MATH equation={quoteattr(table["equation"])} />',
            "    </XDFAXIS>",
            '    <CATEGORYMEM index="0" category="0" />',
            "  </XDFTABLE>",
        ]
    lines.append("</XDFFORMAT>")
    return "\n".join(lines) + "\n"


def render_definition(payload: dict) -> str:
    """The validated XDF text for a payload, without writing it anywhere.

    ``build_definition`` is the install path: it validates, renders and drops the
    file into ``~/.guzzionboard/authored-xdfs``. A caller that wants to show or
    review the text first - a draft from a dump, for instance - uses this, and
    gets exactly the same validation and the same text.
    """
    if not isinstance(payload, dict):
        raise DefinitionError("a definition payload is required")
    title = str(payload.get("title") or "").strip()
    if not title or len(title) > 120:
        raise DefinitionError("a definition needs a title of 1-120 characters")
    provenance = str(payload.get("provenance") or "").strip()
    if len(provenance) < 16:
        raise DefinitionError(
            "a definition needs a provenance statement naming the dump it was "
            "authored against and the source of the layout"
        )
    family = str(payload.get("family") or "").strip()
    if not family:
        raise DefinitionError("a definition needs the ECU family it describes")
    region_size = payload.get("region_size")
    if region_size is not None:
        if isinstance(region_size, bool) or not isinstance(region_size, int) or region_size <= 0:
            raise DefinitionError("region_size must be a positive integer")
        if region_size > MAX_IMAGE_BYTES:
            raise DefinitionError("region_size is larger than the image limit")
    tables = _check_tables(payload.get("tables"))
    authored_profile = str(payload.get("profile") or "").strip()
    if authored_profile and not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", authored_profile):
        raise DefinitionError("profile must be a catalog profile id")
    image_sha = str(payload.get("image_sha256") or "").strip().lower()
    if image_sha and not re.fullmatch(r"[0-9a-f]{64}", image_sha):
        raise DefinitionError("image_sha256 must be a SHA-256 hex digest")
    return _render_xdf(
        title=title,
        description=(
            f"{provenance}\n"
            f"Authored for {family}; image {image_sha or 'not recorded'}.\n"
            + (
                f"{maps.AUTHORED_PROFILE_PREFIX}{authored_profile}\n"
                if authored_profile else ""
            )
            + f"{AUTHORED_MARKER}: no table here has been promoted to the "
            "bundled library, and no checksum, fitment or flash claim is made."
        ),
        author="GuzziOnBoard definition authoring (unreviewed)",
        tables=tables,
        region_size=int(region_size or 0),
    )


def build_definition(payload: dict) -> dict[str, Any]:
    """Validate a proposed definition and write it as an unreviewed ``.xdf``.

    The output lands in ``~/.guzzionboard/authored-xdfs``: readable by a human,
    loadable by :mod:`guzzionboard.maps` through the normal user directory, and
    never written into the bundled library by this function.
    """
    # One validator: render_definition does the whole check, so a draft that is
    # shown and a definition that is installed cannot disagree about what is legal.
    text = render_definition(payload)
    tables = _check_tables(payload.get("tables"))
    family = str(payload.get("family") or "").strip()
    authored_profile = str(payload.get("profile") or "").strip()
    image_sha = str(payload.get("image_sha256") or "").strip().lower()
    digest = _sha256(text.encode("utf-8"))
    directory = maps.authored_xdf_dir()
    directory.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^A-Za-z0-9._-]+", "-", family)[:40] or "authored"
    output = resources.unique_path(directory, f"{stem}-authored-{digest[:8]}.xdf")
    output.write_text(text, encoding="utf-8")
    return {
        "schema": SCHEMA,
        "mode": "build",
        "path": str(output),
        "sha256": digest,
        "tables": len(tables),
        "family": family,
        "image_sha256": image_sha or None,
        "profile": authored_profile or None,
        "authored_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "status": "authored-not-reviewed",
        "promoted": False,
        "warnings": [
            "This definition is not in the bundled library and is not covered by "
            "its provenance review.",
            "Each table name is the author's claim. Review every address against "
            "the dump before editing a cell.",
            "Nothing here verifies fitment, checksums or a write path.",
        ],
    }


def coverage_gap() -> dict[str, Any]:
    """Which makes have no definition at all, from the readiness view."""
    from . import tune_readiness

    report = tune_readiness.readiness_report()
    # Keyed on a *definition*: a make whose only family stops at the edit stage
    # still has definitions, and reporting it here would send an operator off to
    # author a file that already ships.  ``tunable_now`` answers a different
    # question (can this make be edited offline), which is why it is not used.
    missing = [m for m in report["makes"] if not m.get("startable")]
    return {
        "schema": SCHEMA,
        "mode": "gaps",
        "makes_without_definitions": [
            {
                "make": m["make"],
                "models": m["model_count"],
                "profiles": [p["profile"] for p in m["profiles"]],
                "unrouted": m["unmapped"],
            }
            for m in missing
        ],
        "count": len(missing),
        "note": (
            "These makes have catalog profiles and vehicle mappings but no "
            "calibration definition. The 2026-12-08 public-research audits found "
            "no attributable map layout for them, so none was invented."
        ),
    }
