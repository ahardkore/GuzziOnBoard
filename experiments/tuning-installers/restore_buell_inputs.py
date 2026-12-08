"""Check, or explicitly fetch, pinned research inputs. Never executes downloads."""
import argparse
import base64
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess


def destination(root, entry):
    relative = PurePosixPath(entry['destination'])
    if (relative.is_absolute() or '..' in relative.parts
            or not (str(relative).startswith('_reference/tuning/')
                    or str(relative) == 'EcmSpy_Mono_2.0-Setup.exe')):
        raise ValueError('Unsafe destination')
    path = root / str(relative)
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError('Destination escapes root')
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', entry['repository']):
        raise ValueError('Invalid repository')
    if not re.fullmatch(r'[0-9a-f]{40}', entry['git_blob_sha1']):
        raise ValueError('Invalid blob identity')
    if type(entry['size']) is not int or not 0 <= entry['size'] <= 20*1024*1024:
        raise ValueError('Invalid size')
    return path


def verify(data, entry):
    if len(data) != entry['size'] or hashlib.sha256(data).hexdigest() != entry['sha256']:
        raise ValueError('Size or SHA256 mismatch')
    if hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest() != entry['git_blob_sha1']:
        raise ValueError('Git blob mismatch')


def restore(root, entries, *, fetch=False, allow_owner=False):
    # Validate the entire destination set before any I/O or network request.
    paths = [destination(root, entry) for entry in entries]
    if len(set(p.resolve() for p in paths)) != len(paths):
        raise ValueError('Duplicate destination')
    counts = dict(verified=0, fetched=0, missing=0, owner_consent_required=0)
    for path, entry in zip(paths, entries):
        if path.exists():
            with path.open('rb') as stream:
                verify(stream.read(entry['size']+1), entry)
            counts['verified'] += 1
            continue
        if not fetch:
            counts['missing'] += 1
            continue
        if entry.get('owner_fixture') and not allow_owner:
            counts['owner_consent_required'] += 1
            continue
        result = subprocess.run(['gh', 'api', f"repos/{entry['repository']}/git/blobs/{entry['git_blob_sha1']}"],
                                check=True, capture_output=True, text=True, timeout=60)
        payload = json.loads(result.stdout)
        if payload.get('encoding') != 'base64':
            raise ValueError('Unexpected GitHub blob encoding')
        data = base64.b64decode(''.join(payload['content'].split()), validate=True)
        verify(data, entry)
        # Recheck containment immediately before exclusive publication.
        if destination(root, entry) != path:
            raise ValueError('Destination changed')
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as stream:
            stream.write(data)
        counts['fetched'] += 1
    return counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument('--manifest', type=Path, default=Path(__file__).with_name('buell-handoff-inputs.json'))
    parser.add_argument('--fetch', action='store_true', help='explicitly download missing GitHub blobs using gh')
    parser.add_argument('--allow-owner-fixtures', action='store_true', help='also fetch owner-labeled calibration fixtures; keep private and ignored')
    args = parser.parse_args()
    report = restore(args.root, json.loads(args.manifest.read_text())['artifacts'],
                     fetch=args.fetch, allow_owner=args.allow_owner_fixtures)
    print(json.dumps(report, indent=2))
    return 1 if report['missing'] or report['owner_consent_required'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
