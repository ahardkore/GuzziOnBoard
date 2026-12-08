"""Read-only, pinned-input family research. No transport or upstream execution.

Checksum observations are not identity, framing, calibration or write authority.
Run from repository root; the cache can be restored with --fetch.
"""
import argparse
import base64
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess

HERE = Path(__file__).resolve().parent
DEFAULT_CACHE = HERE.parents[1] / '_reference/tuning/multifamily-search/downloads'


def confined(root, name):
    part = PurePosixPath(name)
    if not part.parts or part.is_absolute() or any(p in ('..', '.') for p in part.parts) or '\\' in name or ':' in name:
        raise ValueError('unsafe artifact path')
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError('artifact escapes cache')
    return path


def verified(entry, root, fetch=False):
    if not re.fullmatch(r'[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+', entry['repository']):
        raise ValueError('invalid repository')
    if not re.fullmatch(r'[0-9a-f]{40}', entry['commit']) or not re.fullmatch(r'[0-9a-f]{40}', entry['git_blob_sha1']):
        raise ValueError('invalid pinned identity')
    path = confined(root, entry['repository'] + '/' + entry['path'])
    if not path.exists() and fetch:
        response = json.loads(subprocess.check_output([
            'gh', 'api', 'repos/' + entry['repository'] + '/git/blobs/' + entry['git_blob_sha1']
        ], text=True))
        data = base64.b64decode(response['content'], validate=False)
    else:
        data = path.read_bytes()
    if (len(data) != entry['size'] or hashlib.sha256(data).hexdigest() != entry['sha256']
            or hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest() != entry['git_blob_sha1']):
        raise ValueError('artifact identity mismatch: ' + entry['path'])
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return data


def honda_image(data):
    if len(data) != 0x40000:
        raise ValueError('only observed 256 KiB corpus supported')
    changed = bytearray(data)
    changed[0] ^= 1
    return {'size': len(data), 'whole_image_sum8': sum(data) & 255,
            'checksum_slot_observation': data[0x3fff8],
            'synthetic_single_byte_mutation_sum8': sum(changed) & 255,
            'definition_applicability': 'not established by checksum',
            'checksum_slot_correctness': 'not established by whole-image sum'}


def suzuki_phases(data):
    """Expose ALL phases; neither select a best phase nor silently resynchronize.

    All-zero filler and cyclic shifts can checksum. Even 100% is not framing proof.
    """
    phases = []
    for phase in range(8):
        frames = [data[i:i+8] for i in range(phase, len(data)-7, 8)]
        phases.append({'phase': phase, 'complete_blocks': len(frames),
                       'sum8_zero_blocks': sum(sum(f) & 255 == 0 for f in frames),
                       'all_zero_blocks': sum(not any(f) for f in frames),
                       'nonzero_sum8_zero_blocks': sum(any(f) and sum(f) & 255 == 0 for f in frames),
                       'leading_bytes_not_examined': min(phase, len(data)),
                       'trailing_bytes': max(0, len(data)-phase) % 8})
    return {'bytes': len(data), 'phases': phases, 'selected_phase': None,
            'framing_established': False, 'physical_timing_reproduced': False}


FULL_FRAME = re.compile(r'(?:INIT OK:|Table [0-9A-Fa-f]{2} ->)\s*((?:[0-9A-Fa-f]{2}(?:\s+|$))+)')
PAYLOAD = re.compile(r'rpm=(\d+).*?\| raw\s*((?:[0-9A-Fa-f]{2}(?:\s+|$))+)')


def honda_log(text):
    full = []
    payloads = []
    for line in text.splitlines():
        match = FULL_FRAME.search(line)
        if match:
            data = bytes.fromhex(match[1])
            full.append({'length_matches': len(data) >= 2 and data[1] == len(data),
                         'checksum_matches': sum(data) & 255 == 0})
        match = PAYLOAD.search(line)
        if match:
            data = bytes.fromhex(match[2])
            payloads.append({'length_matches': len(data) == 19,
                             'rpm_matches_logged': len(data) >= 2 and int.from_bytes(data[:2], 'big') == int(match[1])})
    return {'explicit_full_frames': len(full),
            'full_frame_length_failures': sum(not f['length_matches'] for f in full),
            'full_frame_checksum_failures': sum(not f['checksum_matches'] for f in full),
            'table17_logged_payloads': len(payloads),
            'payload_length_failures': sum(not p['length_matches'] for p in payloads),
            'payload_rpm_disagreements': sum(not p['rpm_matches_logged'] for p in payloads),
            'echo_mismatch_lines': text.count('Echo mismatch:'),
            'init_failure_lines': text.count('INIT FAIL'),
            'payload_checksum_checked': False,
            'rpm_semantics_independently_calibrated': False}


def check(manifest, root, fetch=False):
    observations = []
    identities = set()
    for entry in manifest:
        key = (entry['repository'], entry['path'])
        if key in identities:
            raise ValueError('duplicate artifact')
        identities.add(key)
        data = verified(entry, root, fetch)
        observation = None
        if entry['repository'] == 'roccofz1/HondaECU' and entry['path'].startswith('bins/stock/'):
            observation = honda_image(data)
        elif entry['repository'] == 'tendai98/GSXR1000-K1-K2-ECU-Experiment' and entry['path'].endswith('.bin'):
            observation = suzuki_phases(data)
        elif entry['path'].endswith('kline_20261015_195751.txt'):
            observation = honda_log(data.decode('utf-8'))
        if observation is not None:
            observations.append({'repository': entry['repository'], 'path': entry['path'],
                                 'sha256': entry['sha256'], 'observation': observation})
    return {'schema': 1, 'verified_artifacts': len(identities), 'observations': observations,
            'upstream_code_executed': False, 'serial_or_can_access': False,
            'programming_established': False, 'recovery_established': False,
            'all_family_gaps_closed': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=DEFAULT_CACHE)
    parser.add_argument('--fetch', action='store_true', help='restore absent pinned blobs via gh; never execute them')
    args = parser.parse_args()
    print(json.dumps(check(json.loads((HERE / 'multifamily-inputs.json').read_text()), args.cache, args.fetch), indent=2))
