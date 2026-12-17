"""Turn a calibrated Denso pair into a draft definition that names nothing.

A Denso calibration's descriptor table states the *shape* of every table and
where its axes and data live, but never what a table computes.  This module
closes the remaining mechanical work between that table and an editable XDF:
descriptors become real table nodes, the axes are real breakpoints read out of
the image, and the scalings are the raw integers.

It deliberately produces a **draft**:

* every table title is the shape and the address (``3D 23x21 at 0x8C1A2 -
  descriptor 0x530CC``), never "fuel" or "ignition".  A descriptor cannot supply
  a name, and a guess with a confident title is what turns a shape at an offset
  into a fabricated calibration;
* every item states that it is uncommitted and unverified, the payload carries
  an ``evidence`` block recording the image's digests and descriptor count, and
  :meth:`DraftDefinition.to_xdf` refuses to emit a file unless the payload's
  confidence is one of the honest ones;
* when two images are supplied (a stock file and an edited one) the pair check
  runs first, because the most useful thing two images of the same ECU can say
  is whether the edit touched a table anyone can see in the descriptor table - or
  something else entirely.

Why a pair matters: a descriptor table is written by the build, and a vendor
"stage" file is frequently made by patching *code* rather than calibration.  The
table a person then edits in an XDF is untouched by that patch, so an editor
showing "stock" values is right and the motorcycle is still faster.  That is a
real and reportable fact about two files, established without knowing a single
table's name.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Iterable

from . import denso_lookup

SCHEMA = "guzzionboard.denso-draft/v1"

#: The only confidence labels this module will accept for a draft.  Anything
#: stronger would be a claim about fitment or meaning that a descriptor cannot
#: support.
DRAFT_CONFIDENCE = ("authored-not-reviewed", "structurally-plausible")

#: A draft is never written into the bundled library, and never presented as a
#: finished definition.  These strings go into the payload and the XDF itself.
DRAFT_TITLE = "Denso draft {profile} {digest} - table shapes only"
DRAFT_NOTE = (
    "Draft from a Denso descriptor table: this is a shape, an address and the "
    "image's own breakpoints. The descriptor does not name the function, so "
    "nothing here says this table is fuel, ignition or a limiter."
)


@dataclass(frozen=True)
class PairReport:
    """What two images of the same ECU say about an edit."""

    stock_digest: str
    edited_digest: str
    differing_bytes: int
    differing_ranges: int
    inside_tables: int
    outside_tables: int
    tables_changed: int
    tables_total: int
    erased_block_used: bool
    verdict: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "stock_sha256": self.stock_digest,
            "edited_sha256": self.edited_digest,
            "differing_bytes": self.differing_bytes,
            "differing_ranges": self.differing_ranges,
            "bytes_inside_declared_tables": self.inside_tables,
            "bytes_outside_declared_tables": self.outside_tables,
            "tables_changed": self.tables_changed,
            "tables_total": self.tables_total,
            "erased_block_used": self.erased_block_used,
            "verdict": self.verdict,
        }


def _digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _table_spans(entries: Iterable[denso_lookup.MapEntry],
                 length: int) -> list[tuple[int, int, int]]:
    """``(start, end, descriptor_offset)`` for every byte a table owns."""
    spans = []
    for entry in entries:
        for start, size in (
            (entry.z_address, entry.z_bytes),
            (entry.x_address, entry.cols * entry.x_bits // 8),
            ((entry.y_address, entry.rows * entry.y_bits // 8)
             if entry.y_address is not None and entry.y_bits is not None
             else (0, 0)),
        ):
            if size and 0 <= start and start + size <= length:
                spans.append((start, start + size, entry.offset))
    return spans


def _ranges(offsets: list[int], gap: int = 8) -> int:
    if not offsets:
        return 0
    count = 1
    for previous, current in zip(offsets, offsets[1:]):
        if current - previous > gap:
            count += 1
    return count


def compare_images(stock: bytes, edited: bytes,
                   *, position: int | None = None) -> PairReport:
    """Compare two images of one ECU against the descriptor table they share.

    The image size has to match: two differently sized files are two different
    calibrations, and comparing them byte by byte would report nonsense.
    """
    if len(stock) != len(edited):
        raise denso_lookup.DensoLayoutError(
            "the two images are different sizes, so they are different "
            "calibrations rather than a stock file and an edited one")
    offset = denso_lookup.find_lookup_table(stock, position=position)
    entries = list(denso_lookup.iter_entries(stock, position=offset))
    if not entries:
        raise denso_lookup.DensoLayoutError(
            "the stock image holds no descriptors, so there is nothing to "
            "compare an edit against")
    spans = _table_spans(entries, len(stock))
    owner: list[int | None] = [None] * len(stock)
    for start, end, descriptor in spans:
        for index in range(start, end):
            owner[index] = descriptor
    differing = [i for i in range(len(stock)) if stock[i] != edited[i]]
    inside = [i for i in differing if owner[i] is not None]
    outside = [i for i in differing if owner[i] is None]
    changed = sorted({desc for i in inside if (desc := owner[i]) is not None})
    erased = False
    if differing:
        first, last = differing[0], differing[-1]
        erased = all(stock[i] == 0xFF for i in range(first, last + 1) if stock[i] == stock[first]) \
            and stock[first] == 0xFF
    if not differing:
        verdict = "identical"
    elif inside and not outside:
        verdict = "calibration-edit"
    elif outside and not inside:
        verdict = "outside-every-declared-table"
    else:
        verdict = "mixed-calibration-and-other"
    return PairReport(
        stock_digest=_digest(stock),
        edited_digest=_digest(edited),
        differing_bytes=len(differing),
        differing_ranges=_ranges(differing),
        inside_tables=len(inside),
        outside_tables=len(outside),
        tables_changed=len(changed),
        tables_total=len(entries),
        erased_block_used=erased,
        verdict=verdict,
    )


@dataclass(frozen=True)
class DraftDefinition:
    """A descriptor-derived definition payload, ready for the authoring gate."""

    payload: dict[str, Any]

    @property
    def tables(self) -> list[dict[str, Any]]:
        return self.payload["tables"]

    def describe(self) -> str:
        p = self.payload
        return (f"{p['profile']}: {len(p['tables'])} tables from "
                f"{p['evidence']['descriptors']} descriptors, "
                f"{p['evidence']['unordered_axes']} with an unordered axis, "
                f"confidence {p['confidence']}")

    def to_xdf(self) -> str:
        """The XDF text, or refuse if the payload claims more than it can."""
        from . import definition_authoring

        confidence = self.payload.get("confidence")
        if confidence not in DRAFT_CONFIDENCE:
            raise ValueError(
                f"a draft cannot carry confidence {confidence!r}; the labels this "
                f"module will emit are {DRAFT_CONFIDENCE}")
        return definition_authoring.render_definition(self.payload)


def draft_from_image(data: bytes, *, profile: str, family: str,
                     provenance: str, title: str | None = None,
                     source: str = "", position: int | None = None,
                     max_tables: int | None = None) -> DraftDefinition:
    """Build the draft payload for one Denso calibration.

    ``title`` is the XDF's own title and has to be short; left alone it says the
    profile, the image digest and that nothing in the file is named. The longer
    explanation of what a draft is lives in the payload's evidence block and in
    every table's ``verified`` string.
    """
    digest = _digest(data)
    title = title or DRAFT_TITLE.format(profile=profile, digest=digest[:8])
    raw = denso_lookup.to_definition_payload(
        data, family=family, title=title, provenance=provenance,
        profile=profile, image_sha256=_digest(data), source=source,
        position=position)
    tables = raw["payload"].get("tables", [])
    if not tables:
        raise denso_lookup.DensoLayoutError(
            "the descriptor table produced no tables; nothing to draft")
    if max_tables is not None:
        raw["payload"]["tables"] = tables[:max_tables]
    offset = denso_lookup.find_lookup_table(data, position=position)
    entries = list(denso_lookup.iter_entries(data, position=offset))
    unordered = sum(1 for e in entries
                    if not denso_lookup.check_axes(data, e)["ordered"])
    payload = raw["payload"]
    payload["confidence"] = "authored-not-reviewed"
    payload["evidence"] = {
        "method": "denso-descriptor-table",
        "lookup_table_offset": offset,
        "descriptors": len(entries),
        "tables_emitted": len(raw["payload"]["tables"]),
        "unordered_axes": unordered,
        "image_bytes": len(data),
        "image_sha256": _digest(data),
        "note": DRAFT_NOTE,
    }
    payload["unverified"] = [
        "No table name: a descriptor states a shape and an address only.",
        "No checksum: nothing in this path knows how to certify an edited image.",
        "No fitment: the image identifies its own part number at best, not the bike.",
        "Axis labels are the descriptor's own breakpoints, read as unsigned integers.",
    ]
    return DraftDefinition(payload=payload)
