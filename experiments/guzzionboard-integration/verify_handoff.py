"""Read-only hash verification for the integration patch and target file set."""
import argparse
import hashlib
import json
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent


def verify(target, *, after=False, bundle=HERE):
    manifest = json.loads((bundle/'manifest.json').read_text())
    patch = bundle/'guzzionboard-buell-integration.patch'
    if hashlib.sha256(patch.read_bytes()).hexdigest() != manifest['patch_sha256']:
        raise ValueError('Patch SHA256 mismatch')
    errors = []
    for row in manifest['files']:
        path = target/row['path']
        expected = row['after_sha256'] if after else row['before_sha256']
        if expected is None:
            if path.exists():
                errors.append(row['path']+': expected absent')
        elif not path.is_file() or hashlib.sha256(path.read_bytes()).hexdigest() != expected:
            errors.append(row['path']+': file SHA256 mismatch')
    if errors:
        raise ValueError('\n'.join(errors))
    # Never mistake the containing REA checkout for the target archive's Git identity.
    top = subprocess.run(['git', '-C', str(target), 'rev-parse', '--show-toplevel'], capture_output=True, text=True)
    commit = None
    if top.returncode == 0 and Path(top.stdout.strip()).resolve() == target.resolve():
        commit = subprocess.check_output(['git', '-C', str(target), 'rev-parse', 'HEAD'], text=True).strip()
        if not after and commit != manifest['target_base_commit']:
            raise ValueError('Target Git base does not match the pinned baseline')
    return {'status': 'verified', 'state': 'after' if after else 'before',
            'files_verified': len(manifest['files']), 'target_git_commit': commit,
            'base_commit_expected': manifest['target_base_commit'],
            'archive_note': None if commit else 'File hashes verified; archive has no independent Git revision identity.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--target', type=Path, required=True)
    parser.add_argument('--after', action='store_true')
    args = parser.parse_args()
    print(json.dumps(verify(args.target, after=args.after), indent=2))


if __name__ == '__main__':
    main()
