"""Verify, or explicitly fetch, every pinned public input of this archive.

One command restores the ``_reference/tuning`` caches that the A01/Honda,
Marelli, multifamily, ELM and Buell offline checks read. Every byte is checked
against its pinned size, SHA256 and Git blob identity before it is written, and
nothing restored here is imported, executed or opened as a device.

Proprietary vendor installers are deliberately out of scope. They are not
redistributable and are not on any public host, so the checks that need them
report the missing artifact instead of accepting a substitute; ``--json`` names
them, and ``--require-vendor`` turns their absence into a nonzero exit.
"""
import argparse
import base64
import json
from pathlib import Path
import shutil
import subprocess

from multifamily_check import DEFAULT_CACHE, HERE, verified

# (manifest, cache the matching analysis module reads)
MANIFESTS = (
    ('a01-programming-inputs.json', HERE.parents[1] / '_reference/tuning/a01-programming-search/downloads'),
    ('honda-closure-inputs.json', DEFAULT_CACHE),
    ('honda-contract-inputs.json', HERE.parents[1] / '_reference/tuning/honda-contract-search/downloads'),
    ('honda-precision-references.json', HERE.parents[1] / '_reference/tuning/honda-precision-search/downloads'),
    ('multifamily-inputs.json', DEFAULT_CACHE),
    ('marelli-repo-inputs.json', HERE.parents[1] / '_reference/tuning/repo-gap-search/downloads'),
    ('buell-db-inputs.json', HERE.parents[1] / '_reference/tuning/buell-search/downloads'),
    ('buell-deep-inputs.json', HERE.parents[1] / '_reference/tuning/buell-deep-search/downloads'),
    ('buell-repo-inputs.json', HERE.parents[1] / '_reference/tuning/buell-gap-search/downloads'),
)

GOB = 'guzzionboard-250a7e7ae45c628d358191cd272e2bfa76615edc'
SNAPSHOT = HERE.parents[1] / ('_reference/tuning/gob-snapshot/GuzziOnBoard-'
                              '250a7e7ae45c628d358191cd272e2bfa76615edc')

# Single pinned files that no manifest lists: the reviewed checksum source and
# two catalog profiles from the named GuzziOnBoard revision, plus the reviewed
# third-party ELM metadata. Hashes are the ones the analysis modules enforce.
EXTRAS = (
    ('ahardkore/GuzziOnBoard', '250a7e7ae45c628d358191cd272e2bfa76615edc',
     'guzzionboard/ecu_image_checksums.py', SNAPSHOT / 'guzzionboard/ecu_image_checksums.py',
     'f8701cccf7b2c9b24de14aaa8ddb42e6c5fdb93d3a5c77602ac38a7223ae90e4'),
    ('ahardkore/GuzziOnBoard', '250a7e7ae45c628d358191cd272e2bfa76615edc',
     'guzzionboard/catalog/ecus/11mp.json', SNAPSHOT / 'guzzionboard/catalog/ecus/11mp.json',
     'd616bd42d31cd12d57034f1d0b9686c99413195fc9e99307df289dd69b9fa9af'),
    ('ahardkore/GuzziOnBoard', '250a7e7ae45c628d358191cd272e2bfa76615edc',
     'guzzionboard/catalog/ecus/miug4.json', SNAPSHOT / 'guzzionboard/catalog/ecus/miug4.json',
     'e769a32180b4cb38f5e8a1c5399dab40937045fa8663bdf9f297d7b17cdf9636'),
    ('brendan-w/python-OBD', 'a378bdd81d58c67d08050e4244173a9a7dbda73d',
     'obd/elm327.py', HERE.parents[1] / '_reference/tuning/python-obd-elm327.pinned.py',
     '3345448e90124a5bcd6b062e48db7fc7f37d5671c87f1585e36d5e0504911d5e'),
)

# Checks that cannot run without a proprietary installer, for the report only.
VENDOR = {
    'EcmSpy_Mono_2.0-Setup.exe': 'tests/test_buell_{layout,definition_check,database_check,map_check,'
                                 'text_import,tuner_re,compatibility,snapshot}.py, test_audit',
    'SetupRexxer-EVO-User.exe': 'test_audit, test_resource_probe',
    'SetupTunerProFree_v6_0_540.exe': 'test_audit',
    'SetupTunerProRT_v6_0_540.exe': 'test_audit',
}


def artifacts(manifest):
    if isinstance(manifest, list):
        return manifest
    return manifest.get('artifacts') or []


def fetch_file(repository, revision, path, digest):
    result = subprocess.run(['gh', 'api', 'repos/' + repository + '/contents/' + path
                             + '?ref=' + revision],
                            check=True, capture_output=True, text=True, timeout=120)
    payload = json.loads(result.stdout)
    if payload.get('encoding') != 'base64':
        raise ValueError('unexpected GitHub encoding for ' + path)
    return base64.b64decode(''.join(payload['content'].split()), validate=True)


def restore(root, *, fetch=False):
    import hashlib
    report = {'schema_version': 1, 'mode': 'fetch' if fetch else 'verify-only',
              'root': str(root), 'caches': [], 'extras': [], 'vendor_installers': {}}
    counts = dict(verified=0, fetched=0, missing=0)
    for name, cache in MANIFESTS:
        entries = artifacts(json.loads((HERE / name).read_text()))
        before = dict(counts)
        for entry in entries:
            present = (cache / entry['repository'] / entry['path']).is_file()
            verified(entry, cache, fetch)
            counts['verified' if present else 'fetched'] += 1
        report['caches'].append({'manifest': name, 'cache': str(cache),
                                 'artifacts': len(entries),
                                 **{k: counts[k] - before[k] for k in counts}})
    # The Buell handoff manifest carries explicit destinations, including the
    # 13 pinned research XDFs, so it is restored through its own verifier.
    from restore_buell_inputs import restore as restore_buell
    entries = artifacts(json.loads((HERE / 'buell-handoff-inputs.json').read_text()))
    entries = [e for e in entries if e['repository'] != 'ahardkore/REA']
    result = restore_buell(root, entries, fetch=fetch)
    counts['verified'] += result['verified']
    counts['fetched'] += result['fetched']
    counts['missing'] += result['missing']
    report['caches'].append({'manifest': 'buell-handoff-inputs.json', 'cache': str(root / '_reference/tuning'),
                             'artifacts': len(entries), **result})
    for repository, revision, path, destination, digest in EXTRAS:
        present = destination.is_file()
        if present:
            data = destination.read_bytes()
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError('pinned input changed: ' + str(destination))
        elif fetch:
            data = fetch_file(repository, revision, path, digest)
            if hashlib.sha256(data).hexdigest() != digest:
                raise ValueError('pinned input mismatch: ' + path)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_bytes(data)
        else:
            counts['missing'] += 1
            report['extras'].append({'path': str(destination), 'state': 'missing'})
            continue
        counts['verified' if present else 'fetched'] += 1
        report['extras'].append({'path': str(destination), 'state': 'verified' if present else 'fetched'})
    for name, needed_by in VENDOR.items():
        path = root / name
        state = 'absent'
        if path.is_file():
            pins = {row['path']: row for row in json.loads((HERE / 'evidence.json').read_text())['installers']}
            import hashlib
            state = ('verified' if hashlib.sha256(path.read_bytes()).hexdigest()
                     == pins[name]['sha256'] else 'mismatched')
        report['vendor_installers'][name] = {'state': state, 'needed_by': needed_by}
    report['counts'] = counts
    report['vendor_artifacts_absent'] = sorted(n for n, row in report['vendor_installers'].items()
                                               if row['state'] != 'verified')
    report['status'] = 'missing_public_inputs' if counts['missing'] else 'public_inputs_restored'
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=HERE.parents[1],
                        help='GuzziOnBoard checkout the caches live under')
    parser.add_argument('--fetch', action='store_true',
                        help='download absent pinned blobs through an authenticated gh')
    parser.add_argument('--require-vendor', action='store_true',
                        help='exit nonzero when a proprietary installer is absent')
    args = parser.parse_args()
    report = restore(args.root.resolve(), fetch=args.fetch)
    print(json.dumps(report, indent=2))
    failed = report['status'] != 'public_inputs_restored'
    failed = failed or (args.require_vendor and report['vendor_artifacts_absent'])
    return 1 if failed else 0


if __name__ == '__main__':
    raise SystemExit(main())
