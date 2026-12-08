"""Verify selected GitHub blobs and summarize one source-reported diagnostic log.

No downloaded code execution, ECU access, memory image export or scaling claims.
The raw log lacks bus IDs, so source labels are not authenticated applicability.
"""
import argparse
from collections import Counter
import csv
from decimal import Decimal, InvalidOperation
import io
import json
from pathlib import Path
import re

from buell_capture_audit import read_artifact

RAW_REPOSITORY = 'matfroh/hypermotard_821_logger'
RAW_PATH = 'CSVs/hypermotard_fastlog_20261201_080710_raw.csv'
MAX_LOG_BYTES = 2 * 1024 * 1024


def log_summary(data):
    if not isinstance(data, bytes) or len(data) > MAX_LOG_BYTES:
        raise ValueError('Expected bounded complete log bytes')
    reader = csv.DictReader(io.StringIO(data.decode('utf-8-sig'), newline=''))
    if reader.fieldnames != ['Time_s', 'Cycle', 'Cmd', 'Reply']:
        raise ValueError('Unexpected raw-log header')
    channels = {}
    backwards = 0
    previous = first = last = None
    count = 0
    for row in reader:
        if set(row) != set(reader.fieldnames) or any(v is None for v in row.values()):
            raise ValueError('Malformed CSV row')
        try:
            timestamp = Decimal(row['Time_s'])
        except InvalidOperation as error:
            raise ValueError('Invalid timestamp') from error
        if not timestamp.is_finite() or timestamp < 0:
            raise ValueError('Invalid timestamp')
        if not re.fullmatch(r'[0-9]{1,12}', row['Cycle']):
            raise ValueError('Invalid cycle')
        if not re.fullmatch(r'0221[0-9A-F]{2}', row['Cmd']):
            raise ValueError('Unsupported request shape')
        if not re.fullmatch(r'0461[0-9A-F]{6}\|\|>', row['Reply']):
            raise ValueError('Unsupported reply shape')
        request = bytes.fromhex(row['Cmd'])
        reply = bytes.fromhex(row['Reply'][:-3])
        if request[2] != reply[2]:
            raise ValueError('Identifier echo mismatch')
        if previous is not None and timestamp < previous:
            backwards += 1
        if first is None:
            first = row['Time_s']
        last = row['Time_s']
        previous = timestamp
        identity = f'0x{request[2]:02X}'
        value = int.from_bytes(reply[3:], 'big')
        channel = channels.setdefault(identity, {'records': 0, 'minimum_raw_be16': value, 'maximum_raw_be16': value})
        channel['records'] += 1
        channel['minimum_raw_be16'] = min(value, channel['minimum_raw_be16'])
        channel['maximum_raw_be16'] = max(value, channel['maximum_raw_be16'])
        count += 1
    if not count:
        raise ValueError('Empty log')
    return {'records': count, 'first_time_s': first, 'last_time_s': last,
            'backwards_timestamp_steps': backwards, 'matching_identifier_echoes': count,
            'request_service': '0x21', 'positive_reply_service': '0x61',
            'request_payload_bytes': 2, 'reply_payload_bytes': 4,
            'channels': dict(sorted(channels.items())),
            'scope': 'declared single-frame lengths and echo consistency in adapter text',
            'bus_identifiers_present': False, 'ecu_identity_authenticated': False,
            'channel_scalings_verified': False, 'memory_or_recovery_evidence': False}


def check(manifest, cache):
    entries = manifest['artifacts']
    identities = set()
    raw = None
    for entry in entries:
        key = (entry['repository'], entry['path'])
        if key in identities:
            raise ValueError('Duplicate selected artifact')
        identities.add(key)
        data = read_artifact(cache, entry)
        if key == (RAW_REPOSITORY, RAW_PATH):
            raw = data
    if raw is None:
        raise ValueError('Missing selected raw-log artifact')
    return {'schema_version': 1, 'mode': 'pinned-repository-blob-and-log-consistency',
            'verified_artifacts': len(entries),
            'artifacts_by_repository': dict(sorted(Counter(e['repository'] for e in entries).items())),
            'log': log_summary(raw), 'downloaded_code_executed': False,
            'ecu_access_performed': False, 'programming_authorized': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', type=Path, default=Path(__file__).with_name('marelli-repo-inputs.json'))
    parser.add_argument('--cache', type=Path, required=True)
    parser.add_argument('--check', type=Path)
    args = parser.parse_args()
    result = check(json.loads(args.manifest.read_text()), args.cache)
    if args.check:
        if result != json.loads(args.check.read_text()):
            parser.exit(1, 'Repository evidence differs\n')
        print('Repository artifacts and raw diagnostic log match saved evidence')
    else:
        print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
