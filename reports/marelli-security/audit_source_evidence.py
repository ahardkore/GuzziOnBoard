"""Read-only inventory of the supplied vendor mirror; never extracts/runs code.
Usage: python audit_source_evidence.py /path/to/GuzziOnBoard
Extension/name inventory is not a content classification or an exhaustive RE audit.
"""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys
import zipfile

root = Path(sys.argv[1]).resolve()
base = root/'vendor/guzzidiag'
manifest_bytes = (base/'MANIFEST.json').read_bytes()
manifest = json.loads(manifest_bytes)
rows, file_types, member_types = [], Counter(), Counter()
candidate_extensions = {'.bin', '.rom', '.hex', '.s19', '.srec', '.pcap', '.pcapng', '.log', '.csv', '.trc'}
candidates = []
for item in sorted(manifest['files'], key=lambda x: x['path']):
    relative = Path(item['path'])
    assert not relative.is_absolute() and '..' not in relative.parts
    path = root/relative
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    assert digest == item['sha256'], str(relative)
    assert len(data) == item['bytes'], str(relative)
    file_types[path.suffix.lower()] += 1
    names = []
    if path.suffix.lower() == '.zip':
        with zipfile.ZipFile(path) as z:
            for entry in z.infolist():
                if entry.is_dir():
                    continue
                # Read to verify CRC; no extraction, execution or network access.
                member = z.read(entry)
                names.append({'name': entry.filename, 'bytes': len(member),
                              'sha256': hashlib.sha256(member).hexdigest()})
                extension = Path(entry.filename).suffix.lower()
                member_types[extension] += 1
                if extension in candidate_extensions:
                    candidates.append({'archive': str(relative), 'member': entry.filename,
                                       'extension': extension})
    if path.suffix.lower() in candidate_extensions:
        candidates.append({'file': str(relative), 'extension': path.suffix.lower()})
    rows.append({'path': str(relative), 'bytes': len(data), 'sha256': digest,
                 'manifest_matches': True, 'members': names})
assert len(rows) == manifest['file_count']
assert sum(r['bytes'] for r in rows) == manifest['total_bytes']
print(json.dumps({'scope': 'Only MANIFEST.json-listed vendor/guzzidiag files and ZIP members',
    'manifest_sha256': hashlib.sha256(manifest_bytes).hexdigest(),
    'manifest_file_count': len(rows), 'manifest_total_bytes': sum(r['bytes'] for r in rows),
    'file_extensions': dict(sorted(file_types.items())),
    'zip_member_extensions': dict(sorted(member_types.items())),
    'candidate_extensions': sorted(candidate_extensions),
    'extension_candidates': candidates,
    'limitation': 'No candidate by extension does not prove absence of embedded firmware, captures, or protocol facts. Names do not prove independent provenance. XDF definitions are not accepted ECU captures.',
    'files': rows}, indent=2))
