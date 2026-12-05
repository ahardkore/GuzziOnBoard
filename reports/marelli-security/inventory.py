"""Hash owner-mirrored archives and PE members; record every PE section."""
import hashlib
import json
from pathlib import Path
import sys
import zipfile
import pefile
root = Path(sys.argv[1])
manifest = json.loads((root/'vendor/guzzidiag/MANIFEST.json').read_text())
known = {r['filename']: r['sha256'] for r in manifest['files']}
rows = []
for path in sorted((root/'vendor/guzzidiag/tools').glob('*.zip')):
    if not any(s in path.name for s in ('7SM', '15x', '5x', 'MIUG3', 'MIUReader', 'MIUWriter', 'MBC1')):
        continue
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    assert sha == known[path.name]
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if not name.lower().endswith('.exe'):
                continue
            data = z.read(name)
            pe = pefile.PE(data=data)
            rows.append({'archive': path.name, 'archive_sha256': sha, 'manifest_matches': True,
                         'member': name, 'sha256': hashlib.sha256(data).hexdigest(),
                         'image_base': hex(pe.OPTIONAL_HEADER.ImageBase),
                         'sections': [{'name': s.Name.rstrip(b'\0').decode(),
                                       'va': hex(pe.OPTIONAL_HEADER.ImageBase+s.VirtualAddress),
                                       'virtual_size': hex(s.Misc_VirtualSize),
                                       'raw_offset': hex(s.PointerToRawData), 'raw_size': hex(s.SizeOfRawData)}
                                      for s in pe.sections]})
print(json.dumps({'source_commit': sys.argv[2], 'artifacts': rows}, indent=2))
