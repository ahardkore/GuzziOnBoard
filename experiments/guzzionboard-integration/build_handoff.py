"""Generate the explicit source-to-source GuzziOnBoard handoff; no target execution."""
import argparse
import difflib
import hashlib
import json
from pathlib import Path

BASE = '250a7e7ae45c628d358191cd272e2bfa76615edc'
FILES = ['.gitignore', 'MANIFEST.in', 'ruff.toml', 'README.md', 'CHANGELOG.md',
         'guzzionboard/buell_ecmspy.py', 'guzzionboard/buell_epr.py', 'guzzionboard/maps.py',
         'web/demo-lab.js', 'tests/test_buell_rea_integration.py', 'tests/test_rea_buell_restore.py',
         'docs/README.md', 'docs/REA_BUELL_INTEGRATION.md', 'docs/TUNING_INSTALLER_FINDINGS.md',
         'LICENSES/REA-MIT.txt']


def sha(data):
    return hashlib.sha256(data).hexdigest() if data is not None else None


def build(baseline, updated, output):
    paths = set(FILES)
    paths.update(str(p.relative_to(updated)) for p in (updated/'docs').glob('*BUELL*.md'))
    paths.update(str(p.relative_to(updated)) for p in (updated/'experiments/tuning-installers').rglob('*')
                 if p.is_file() and '__pycache__' not in p.parts and p.suffix in ('.py', '.json', '.md', '.txt'))
    chunks, entries = [], []
    for name in sorted(paths):
        before = (baseline/name).read_bytes() if (baseline/name).exists() else None
        after = (updated/name).read_bytes()
        if before == after:
            continue
        # This handoff intentionally contains text source/evidence only.
        old_text = before.decode('utf-8') if before is not None else ''
        new_text = after.decode('utf-8')
        chunks.extend(difflib.unified_diff(old_text.splitlines(True), new_text.splitlines(True),
                                          fromfile='a/'+name if before is not None else '/dev/null',
                                          tofile='b/'+name))
        entries.append({'path': name, 'before_sha256': sha(before), 'after_sha256': sha(after),
                        'after_bytes': len(after)})
    output.mkdir(parents=True, exist_ok=True)
    patch = ''.join(chunks).encode('utf-8')
    (output/'guzzionboard-buell-integration.patch').write_bytes(patch)
    report = {'schema_version': 1, 'target_repository': 'ahardkore/GuzziOnBoard', 'target_base_commit': BASE,
              'patch_sha256': sha(patch), 'patch_bytes': len(patch), 'files': entries,
              'raw_vendor_binaries_included': False, 'raw_owner_calibrations_included': False,
              'hardware_readiness_claimed': False}
    (output/'manifest.json').write_text(json.dumps(report, indent=2)+'\n')
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--baseline', type=Path, required=True)
    parser.add_argument('--updated', type=Path, required=True)
    parser.add_argument('--output', type=Path, default=Path(__file__).resolve().parent)
    args = parser.parse_args()
    result = build(args.baseline, args.updated, args.output)
    print(f"Created {len(result['files'])}-file patch ({result['patch_bytes']} bytes)")


if __name__ == '__main__':
    main()
