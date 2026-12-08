"""Read-only Rexxer resource/auxiliary-entry census, not a recursive unpacker.

Scans raw bytes for bounded DOS+PE headers; does not deserialize .NET objects,
execute code, download dependencies, or claim coverage of compressed/encrypted data.
"""
import argparse
import hashlib
import json
from pathlib import Path
import struct

import dnfile
from refinery.units.formats.archive.xtinno import xtinno

INPUT = 'SetupRexxer-EVO-User.exe'


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pe_headers(data):
    """Return bounded signature candidates, not a claim of loadable PE images."""
    hits = []
    offset = data.find(b'MZ')
    while offset >= 0:
        if offset + 64 <= len(data):
            relative = struct.unpack_from('<I', data, offset + 60)[0]
            header = offset + relative
            # DOS header must precede a complete fixed COFF header.
            if relative >= 64 and header + 24 <= len(data) and data[header:header + 4] == b'PE\0\0':
                hits.append(offset)
        offset = data.find(b'MZ', offset + 1)
    return hits


def clr_resources(data):
    """Inspect manifest resource spans without interpreting serialized values."""
    pe = dnfile.dnPE(data=data)
    try:
        resources = []
        if not pe.net:
            return None
        table = pe.net.mdtables.ManifestResource
        if not table:
            return resources
        base = pe.net.struct.ResourcesRva
        size = pe.net.struct.ResourcesSize
        for row in table:
            if row.Implementation is not None and row.Implementation.row_index:
                resources.append({'name': str(row.Name), 'storage': 'external',
                                  'implementation_table': row.Implementation.table.name,
                                  'implementation_row': row.Implementation.row_index})
                continue
            offset = row.Offset
            if offset + 4 > size:
                raise ValueError('CLR resource length outside resource directory')
            length_bytes = pe.get_data(base + offset, 4)
            if len(length_bytes) != 4:
                raise ValueError('Truncated CLR resource length')
            length, = struct.unpack('<I', length_bytes)
            if offset + 4 + length > size:
                raise ValueError('CLR resource outside resource directory')
            blob = pe.get_data(base + offset + 4, length)
            if len(blob) != length:
                raise ValueError('Truncated CLR resource')
            resources.append({'name': str(row.Name), 'storage': 'embedded',
                              'size': length, 'sha256': sha(blob),
                              'raw_pe_header_offsets': pe_headers(blob)})
        return resources
    finally:
        pe.close()


def probe(root):
    source = (root / INPUT).read_bytes()
    entries = []
    seen = set()
    for entry in xtinno().unpack(bytearray(source)):
        if entry.path in seen:
            raise ValueError(f'Duplicate entry: {entry.path}')
        seen.add(entry.path)
        data = bytes(entry.get_data())
        headers = pe_headers(data)
        record = {'path': entry.path, 'size': len(data), 'sha256': sha(data),
                  'raw_pe_header_offsets': headers}
        if 0 in headers:
            record['clr_resources'] = clr_resources(data)
        entries.append(record)
    if not entries:
        raise ValueError('Empty archive census')
    entries.sort(key=lambda e: e['path'])
    return {'schema_version': 1, 'mode': 'static-only',
            'scope': 'all xtinno-emitted raw entries and PE CLR manifest resource spans; no recursive decoding',
            'input': {'path': INPUT, 'size': len(source), 'sha256': sha(source)},
            'summary': {'entries': len(entries),
                        'installed_payloads': sum(e['path'].startswith('data/') for e in entries),
                        'embedded_clr_resources': sum(r['storage'] == 'embedded' for e in entries
                                                      for r in e.get('clr_resources') or []),
                        'external_clr_resources': sum(r['storage'] == 'external' for e in entries
                                                      for r in e.get('clr_resources') or [])},
            'entries': entries}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--check', type=Path)
    args = parser.parse_args()
    result = probe(args.root)
    if args.check:
        if result != json.loads(args.check.read_text()):
            parser.exit(1, 'Resource census differs from saved evidence\n')
        print('Resource census matches saved evidence')
    else:
        print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
