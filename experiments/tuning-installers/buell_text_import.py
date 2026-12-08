"""Strict offline EcmSpy Reihe dump import; no output file or device writer.

Header version/date are historical declarations, not authenticated observations.
No inference from filenames, padding, checksum correction or partial salvage.
"""
from dataclasses import dataclass
import re

from buell_snapshot import snapshot_layout, SnapshotError


class DumpError(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class ImportedDump:
    declared_version: str
    declared_date: str
    data: bytes
    pages: tuple
    includes_page_zero: bool


def parse_dump(data, inventory):
    if not isinstance(data, bytes) or len(data) > 1024*1024:
        raise DumpError('dump_resource_or_type')
    try:
        lines = data.decode('ascii').splitlines()
    except UnicodeError as error:
        raise DumpError('dump_encoding') from error
    if not lines:
        raise DumpError('dump_header')
    match = re.fullmatch(r'\s*([A-Z0-9]{5}[A-Za-z0-9._/-]{0,59})\s+([0-9]{2}-[0-9]{2}-[0-9]{2})\s*', lines[0])
    if not match:
        raise DumpError('dump_header')
    version, date = match.groups()
    try:
        plan = snapshot_layout(version, inventory)
    except SnapshotError as error:
        raise DumpError(error.code) from error
    sizes = {page: size for page, _, size in plan.regions}
    pages = {}
    current = None
    for line in lines[1:]:
        text = line.strip()
        if not text:
            continue
        marker = re.fullmatch(r'Reihe:\s*([0-9]{1,3})', text)
        if marker:
            current = int(marker[1])
            if current not in sizes or current in pages:
                raise DumpError('dump_page_identity')
            pages[current] = bytearray()
            continue
        if current is None or not re.fullmatch(r'[0-9A-Fa-f]{2}(?:\s+[0-9A-Fa-f]{2}){0,15}', text):
            raise DumpError('dump_hex_line')
        pages[current].extend(bytes.fromhex(text))
        if len(pages[current]) > sizes[current]:
            raise DumpError('dump_page_extent')
    required = set(sizes)-{0}
    if set(pages) not in (required, set(sizes)):
        raise DumpError('dump_page_set')
    if any(len(pages[page]) != sizes[page] for page in pages):
        raise DumpError('dump_page_extent')
    order = tuple(page for page, _, _ in plan.regions if page in pages)
    return ImportedDump(version, date, b''.join(pages[p] for p in order),
                        tuple((p, len(pages[p])) for p in order), 0 in pages)
