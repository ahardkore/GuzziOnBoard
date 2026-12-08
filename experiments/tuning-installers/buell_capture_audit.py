"""Verify cached public-repository artifacts and report limited offline relationships.

No network calls, target execution, ECU access, image mutation, or binary vendoring.
The catalog records source claims; hash verification does not authenticate an ECU.
"""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import zlib

from buell_runtime import log_summary


def read_artifact(cache, entry):
    relative = PurePosixPath(entry['repository']) / PurePosixPath(entry['path'])
    if relative.is_absolute() or '..' in relative.parts:
        raise ValueError('Unsafe artifact path')
    file = (cache / str(relative)).resolve()
    if not file.is_relative_to(cache.resolve()):
        raise ValueError('Artifact escapes cache')
    with file.open('rb') as stream:
        data = stream.read(entry['size'] + 1)
    if len(data) != entry['size'] or hashlib.sha256(data).hexdigest() != entry['sha256']:
        raise ValueError(f'Artifact digest/size mismatch: {relative}')
    blob = hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()
    if blob != entry['git_blob_sha1']:
        raise ValueError(f'Git blob identity mismatch: {relative}')
    return data


def analyse(catalog, cache):
    artifacts = catalog['artifacts']
    data = {}
    groups = {}
    for entry in artifacts:
        key = entry['repository'] + '/' + entry['path']
        if key in data:
            raise ValueError('Duplicate catalog artifact')
        content = read_artifact(cache, entry)
        data[key] = content
        groups.setdefault(entry['sha256'], []).append(key)
    def get(repo, path):
        return data[repo + '/' + path]
    owner = 'kz6fittycent/XBTune'
    a = get(owner, 'tests/fixtures/owner/BUEIB_xbtune.xpr')
    b = get(owner, 'tests/fixtures/owner/BUEIB_20261014-162837.xpr')
    source = get('ecmdroid/ecmdroid', 'app/src/androidTest/resources/BUEIB_log.bin')
    trimmed = get(owner, 'tests/fixtures/ecmdroid/BUEIB_log_2000.bin')
    results = {'schema_version': 2, 'mode': 'offline-artifact-verification',
               'artifacts_verified': len(artifacts),
               'owner_pair': {'equal': a == b, 'size': len(a),
                              'sha256': hashlib.sha256(a).hexdigest(),
                              'crc32': f'{zlib.crc32(a):08x}',
                              'provenance': 'source-reported same-ECM captures, not independently witnessed',
                              'redistribution': 'owner README labels calibration private; raw bytes not vendored'},
               'runtime_logs': [], 'owner_csv_logs': [],
               'trimmed_bueib_log_is_source_prefix': trimmed == source[:len(trimmed)],
               'trimmed_bueib_extent': log_summary(trimmed, 'BUEIB', 107),
               'identical_artifact_groups': [{'sha256': digest, 'artifacts': sorted(names)}
                                             for digest, names in sorted(groups.items()) if len(names) > 1],
               'firmware_completeness_proven': False, 'recovery_validated': False}
    for repo, path, prefix, width in (
        ('ecmdroid/ecmdroid', 'app/src/androidTest/resources/BUEIB_log.bin', 'BUEIB', 107),
        ('ecmdroid/ecmdroid', 'app/src/androidTest/resources/BUE2D_log.bin', 'BUE2D', 135),
        ('ecmdroid/ecmsim', 'src/main/resources/logs/BUEIB.bin', 'BUEIB', 107)):
        results['runtime_logs'].append({'repository': repo, 'path': path,
                                       **log_summary(get(repo, path), prefix, width)})
    for entry in artifacts:
        if entry['repository'] == owner and entry['path'].endswith('.csv'):
            text = data[owner + '/' + entry['path']].decode('utf-8-sig')
            reader = csv.reader(line for line in io.StringIO(text) if not line.startswith('#'))
            header = next(reader)
            records = 0
            malformed = 0
            for row in reader:
                if not row:
                    continue
                records += 1
                malformed += len(row) != len(header)
            results['owner_csv_logs'].append({'path': entry['path'], 'columns': len(header),
                                              'records': records, 'wrong_width_rows': malformed})
    viewer_repo = 'pacdavid1/buell-xb12x-logger'
    template = get(viewer_repo, 'tools/xpr_viewer_template.html').decode('utf-8')
    viewer = get(viewer_repo, 'tools/xpr_viewer.html').decode('utf-8')
    marker = '__ECU_DEFS_DATA__'
    prefix = template.split(marker)[0]
    if not viewer.startswith(prefix):
        raise ValueError('Bundled viewer differs from expected template prefix')
    payload, end = json.JSONDecoder().raw_decode(viewer, len(prefix))
    encoded = viewer[len(prefix):end]
    if template.replace(marker, encoded) != viewer or set(payload) != {'ecmList', 'xml'}:
        raise ValueError('Bundled viewer differs from pure definition-data substitution')
    results['bundled_viewer'] = {'repository': viewer_repo,
                                  'exact_template_plus_definition_json': True,
                                  'selector_records': len(payload['ecmList']),
                                  'xml_definition_files': len(payload['xml'])}
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--catalog', type=Path,
                        default=Path(__file__).with_name('buell-capture-search.json'))
    parser.add_argument('--cache', type=Path, required=True, help='Local downloads root; contains owner/repo/path')
    parser.add_argument('--check', type=Path)
    args = parser.parse_args()
    result = analyse(json.loads(args.catalog.read_text()), args.cache)
    if args.check:
        if result != json.loads(args.check.read_text()):
            parser.exit(1, 'Buell capture evidence differs from saved inventory\n')
        print('Buell capture evidence matches saved inventory')
    else:
        print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
