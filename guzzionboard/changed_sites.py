"""Every byte two images disagree about, listed as a site rather than a blurb.

``denso_draft.compare_images`` answers *whether* an edit is calibration or not.
This module answers *where*, one site at a time, because "1843 bytes differ" is
not something a person can take to a disassembler.  A site is a run of changed
bytes grouped by what the surrounding file says about it:

* ``calibration`` - inside a table the descriptor table declares;
* ``erased-in-stock`` - inside a block the stock image leaves at ``0xFF``, which
  is space the build did not use and something has now filled;
* ``program`` - outside both, i.e. code, pointers, tables or data this project
  cannot attribute.  The label says *where* it is, never what it does.

Deliberately absent: any guess at architecture.  An earlier version of this
project's own notes called these bytes "SH-2 opcodes" because the ECU family is
a SuperH part; disassembling them shows they are not.  Nothing here names an
instruction set, a function or a purpose, and the report says so.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from . import denso_lookup

SCHEMA = "guzzionboard.changed-sites/v1"

#: Changed bytes closer than this belong to one site.
DEFAULT_GAP = 4

#: How many bytes of context to keep on each side, for a disassembler or a hex
#: viewer.  Context is copied out of the file; it is not interpreted.
CONTEXT = 8

NOTE = (
    "Each site is a location and the bytes on either side of it. This report "
    "does not identify an instruction set, a function or a purpose: a change "
    "outside every declared table is in code or data this project cannot "
    "attribute, and saying more than that would be a guess."
)


@dataclass(frozen=True)
class Site:
    """One run of changed bytes, plus context to read them in.

    The run and the context are kept apart on purpose: contexts overlap when two
    sites sit close together, so counting changed bytes out of the context window
    would count the same byte twice. ``changed`` counts the run only.
    """

    offset: int
    run_before: bytes
    run_after: bytes
    context_before: bytes = b""
    context_after: bytes = b""

    @property
    def length(self) -> int:
        return max(len(self.run_before), len(self.run_after))

    @property
    def changed(self) -> int:
        return sum(1 for a, b in zip(self.run_before, self.run_after) if a != b)

    @property
    def before(self) -> bytes:
        return self.context_before + self.run_before + self.context_after

    @property
    def after(self) -> bytes:
        return self.context_before + self.run_after + self.context_after

    def as_dict(self) -> dict[str, Any]:
        return {
            "offset": self.offset,
            "offset_hex": f"0x{self.offset:X}",
            "length": self.length,
            "changed_bytes": self.changed,
            "run_before_hex": self.run_before.hex(" "),
            "run_after_hex": self.run_after.hex(" "),
            "context_before_hex": self.context_before.hex(" "),
            "context_after_hex": self.context_after.hex(" "),
        }


def _group(offsets: list[int], gap: int) -> list[tuple[int, int]]:
    if not offsets:
        return []
    runs = []
    start = previous = offsets[0]
    for offset in offsets[1:]:
        if offset - previous > gap:
            runs.append((start, previous))
            start = offset
        previous = offset
    runs.append((start, previous))
    return runs


def _owners(stock: bytes, position: int | None) -> tuple[list[int | None], int]:
    """Which descriptor owns each byte, or ``None`` where nothing is declared."""
    offset = denso_lookup.find_lookup_table(stock, position=position)
    entries = list(denso_lookup.iter_entries(stock, position=offset))
    owner: list[int | None] = [None] * len(stock)
    for entry in entries:
        spans = [(entry.z_address, entry.z_bytes)]
        spans.append((entry.x_address, entry.cols * entry.x_bits // 8))
        if entry.y_address is not None and entry.y_bits is not None:
            spans.append((entry.y_address, entry.rows * entry.y_bits // 8))
        for start, size in spans:
            if not size:
                continue
            for index in range(max(0, start), min(len(stock), start + size)):
                owner[index] = entry.offset
    return owner, offset


def _classify(offset: int, stock: bytes, owner: list[int | None]) -> tuple[str, int | None]:
    if owner[offset] is not None:
        return "calibration", owner[offset]
    if stock[offset] == 0xFF:
        return "erased-in-stock", None
    return "program", None


def find_sites(stock: bytes, edited: bytes, *, position: int | None = None,
               gap: int = DEFAULT_GAP) -> list[Site]:
    """Every run of changed bytes, with no interpretation attached."""
    if len(stock) != len(edited):
        raise denso_lookup.DensoLayoutError(
            "the two images are different sizes, so they are different "
            "calibrations rather than a stock file and an edited one")
    offsets = [index for index in range(len(stock)) if stock[index] != edited[index]]
    sites = []
    for start, end in _group(offsets, gap):
        low = max(0, start - CONTEXT)
        high = min(len(stock), end + 1 + CONTEXT)
        sites.append(Site(
            offset=start,
            run_before=stock[start:end + 1],
            run_after=edited[start:end + 1],
            context_before=stock[low:start],
            context_after=stock[end + 1:high],
        ))
    return sites


def describe_sites(stock: bytes, edited: bytes, *, position: int | None = None,
                   gap: int = DEFAULT_GAP) -> dict[str, Any]:
    """The sites, classified, with the counts a reviewer needs."""
    owner, table_offset = _owners(stock, position)
    sites = find_sites(stock, edited, position=position, gap=gap)
    rows = []
    counts = {"calibration": 0, "erased-in-stock": 0, "program": 0}
    changed = {"calibration": 0, "erased-in-stock": 0, "program": 0}
    for site in sites:
        kind, descriptor = _classify(site.offset, stock, owner)
        counts[kind] += 1
        changed[kind] += site.changed
        rows.append({
            **site.as_dict(),
            "kind": kind,
            "descriptor_offset": descriptor,
            "descriptor_hex": f"0x{descriptor:X}" if descriptor is not None else None,
        })
    return {
        "schema": SCHEMA,
        "stock_bytes": len(stock),
        "edited_bytes": len(edited),
        "lookup_table_offset": table_offset,
        "sites": rows,
        "site_counts": counts,
        "changed_byte_counts": changed,
        "total_changed_bytes": sum(changed.values()),
        "note": NOTE,
    }


def summary(payload: dict[str, Any]) -> str:
    """One line per kind, for the bench's non-JSON output."""
    lines = []
    for kind in ("calibration", "erased-in-stock", "program"):
        lines.append(
            f"  {payload['site_counts'][kind]:>3} site(s), "
            f"{payload['changed_byte_counts'][kind]:>5} byte(s) {kind}"
        )
    return "\n".join(lines)
