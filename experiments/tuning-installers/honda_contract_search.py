"""Pinned Honda contract-evidence audit; downloaded source is never executed.

Captures are source-attributed CB500F diagnostics, not A01 programming evidence.
Timestamps are preserved as opaque strings, never replayed as physical timing.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re

from honda_frame_review import review_frame
from multifamily_check import HERE, verified

CACHE = HERE.parents[1] / '_reference/tuning/honda-contract-search/downloads'
LINE = re.compile(r'(\d{2}:\d{2}:\d{2}\.\d{4}) ([0-9A-Fa-f]+)')


def inspect_capture(text):
    kinds = Counter()
    tables = Counter()
    rejected = []
    stamps = []
    valid = 0
    empty = 0
    type_candidates = 0
    for number, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            empty += 1
            continue
        match = LINE.fullmatch(line)
        if match is None or len(match[2]) % 2:
            rejected.append({'line': number, 'reason': 'not a complete timestamped hex record'})
            continue
        stamp, value = match.groups()
        raw = bytes.fromhex(value)
        if not raw:
            rejected.append({'line': number, 'reason': 'empty frame'})
            continue
        stamps.append(stamp)
        kinds[f'{raw[0]:02x}'] += 1
        if raw[0] in (0x7e, 0x0e):
            type_candidates += 1
        try:
            # Explicit expected type: these logs are attributed diagnostic replies.
            frame = review_frame(raw, b'\x02')
        except ValueError as exc:
            rejected.append({'line': number, 'reason': str(exc)})
            continue
        valid += 1
        payload = bytes.fromhex(frame['payload_hex'])
        if len(payload) >= 2 and payload[0] == 0x71:
            tables[f'{payload[1]:02x}'] += 1
    return {'lines': len(text.splitlines()), 'blank_lines': empty,
            'timestamped_records': len(stamps), 'valid_type02_envelopes': valid,
            'types_observed': dict(sorted(kinds.items())),
            'table71_ids': dict(sorted(tables.items())), 'rejected_records': rejected,
            'first_timestamp_text': stamps[0] if stamps else None,
            'last_timestamp_text': stamps[-1] if stamps else None,
            'lexical_timestamp_backsteps': sum(a > b for a, b in zip(stamps, stamps[1:])),
            'timestamp_units_interpreted': False,
            'type7e_or_0e_candidates': type_candidates,
            'complete_request_response_pairs_established': False,
            'a01_programming_evidence': False}


def check(manifest, cache=CACHE, fetch=False):
    seen = set()
    same_blob = defaultdict(list)
    captures = []
    repositories = {}
    for entry in manifest:
        key = (entry['repository'], entry['path'])
        if key in seen:
            raise ValueError('duplicate artifact')
        seen.add(key)
        prior = repositories.setdefault(entry['repository'], entry['commit'])
        if prior != entry['commit']:
            raise ValueError('repository spans multiple commits')
        data = verified(entry, cache, fetch)
        same_blob[entry['sha256']].append({'repository': entry['repository'], 'path': entry['path']})
        if entry['repository'] == 'atoid/ECUemu' and entry['path'].startswith('logs/'):
            captures.append({'repository': entry['repository'], 'commit': entry['commit'],
                             'path': entry['path'], 'sha256': entry['sha256'],
                             'source_attribution': 'ECUemu README: running CB500F, year/ECU part unspecified',
                             'observations': inspect_capture(data.decode('utf-8'))})
    return {'schema': 1, 'verified_artifacts': len(seen),
            'pinned_repositories': dict(sorted(repositories.items())),
            'identical_blob_groups': [v for _, v in sorted(same_blob.items()) if len(v) > 1],
            'captures': captures, 'downloaded_code_executed': False,
            'serial_or_ecu_access': False, 'a01_programming_contract_closed': False,
            'a01_recovery_contract_closed': False,
            'absence_means_global_nonexistence': False}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cache', type=Path, default=CACHE)
    parser.add_argument('--fetch', action='store_true')
    args = parser.parse_args()
    print(json.dumps(check(json.loads((HERE / 'honda-contract-inputs.json').read_text()),
                           args.cache, args.fetch), indent=2))
