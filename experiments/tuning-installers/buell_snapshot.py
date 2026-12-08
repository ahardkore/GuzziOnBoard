"""Offline Buell snapshot acceptance reference; no serial, ECU or file writer.

Caller-supplied captures are claims, not authenticated observations. This validates
complete source-layout EEPROM bytes, never full firmware or programming safety.
"""
import argparse
from dataclasses import dataclass
import hashlib
import json
from pathlib import Path
import re

MAX_CAPTURE_BYTES = 1024 * 1024


class SnapshotError(ValueError):
    def __init__(self, code, detail):
        super().__init__(detail)
        self.code = code


def require(condition, code, detail):
    if not condition:
        raise SnapshotError(code, detail)


def fields(value, expected):
    require(isinstance(value, dict) and set(value) == set(expected),
            'invalid_shape', f'Expected exactly these fields: {", ".join(expected)}')


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'duplicate_json_key', f'Duplicate JSON key: {key}')
        result[key] = value
    return result


def parse_json_bytes(data, invalid_code='invalid_json'):
    """Shared strict parser for already-bounded UTF-8 input; preserve duplicate tags."""
    def nonfinite(value):
        raise ValueError('Nonfinite JSON number')
    try:
        return json.loads(data.decode('utf-8'), object_pairs_hook=unique_object, parse_constant=nonfinite)
    except SnapshotError:
        raise
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise SnapshotError(invalid_code, 'Input must contain valid UTF-8 JSON') from exc


def load_capture(path):
    with path.open('rb') as stream:
        data = stream.read(MAX_CAPTURE_BYTES + 1)
    require(len(data) <= MAX_CAPTURE_BYTES, 'capture_too_large', 'Capture exceeds 1 MiB limit')
    return parse_json_bytes(data)


@dataclass(frozen=True)
class Snapshot:
    version: str
    capture_ids: tuple
    data: bytes
    regions: tuple
    layout_input_sha256: str

    def summary(self):
        return {'status': 'offline-consistency-only', 'version': self.version,
                'capture_ids': list(self.capture_ids), 'length': len(self.data),
                'sha256': hashlib.sha256(self.data).hexdigest(),
                'regions': [{'page': p, 'file_offset': o, 'length': n}
                            for p, o, n in self.regions],
                'layout_input_sha256': self.layout_input_sha256,
                'identity_authenticated': False, 'full_firmware_proven': False,
                'programming_authorized': False}


@dataclass(frozen=True)
class SnapshotLayout:
    regions: tuple
    length: int
    input_sha256: str


def capture_identifier(value):
    require(isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,128}', value)
            is not None, 'invalid_capture_id', 'Each pass needs a bounded explicit capture ID')
    return value


def snapshot_layout(expected_version, inventory):
    """Single owner of selected snapshot serialization order and extent."""
    require(isinstance(expected_version, str)
            and re.fullmatch(r'[A-Z0-9]{5}[A-Za-z0-9 ./_-]{0,59}', expected_version)
            is not None, 'invalid_version', 'Expected an explicit full version string')
    selectors = [row for row in inventory['selectors'] if row['raw']['name'] == expected_version[:5]]
    require(len(selectors) == 1, 'unknown_layout', 'No unique source layout for version prefix')
    selector = selectors[0]
    require(not selector['issues'], 'inconsistent_layout', 'Source layout has inconsistent declared totals')
    databases = [row for row in inventory['databases'] if row['path'] == selector['database_path']]
    require(len(databases) == 1, 'inconsistent_layout', 'Missing or ambiguous source database')
    definition = databases[0]
    sizes = {row['page']: row['size'] for row in definition['pages']}
    # Inventory comes from buell_layout.audit, which owns structural XML validation.
    order = sorted(number for number in sizes if number != 0) + ([0] if 0 in sizes else [])
    regions = []
    offset = 0
    for number in order:
        regions.append((number, offset, sizes[number]))
        offset += sizes[number]
    require(offset == selector['extended_size'], 'image_length_mismatch', 'Unexpected assembled extent')
    return SnapshotLayout(tuple(regions), offset, inventory['input']['sha256'])


def validate(document, expected_version, inventory):
    """Fresh immutable result only; any failure returns no previous/partial snapshot."""
    plan = snapshot_layout(expected_version, inventory)
    fields(document, ('schema_version', 'passes'))
    require(type(document['schema_version']) is int and document['schema_version'] == 1,
            'unsupported_schema', 'Only capture schema 1 is supported')
    passes = document['passes']
    require(isinstance(passes, list) and len(passes) == 2,
            'repeat_required', 'Exactly two separately identified complete passes are required')
    layout = {page: size for page, _, size in plan.regions}
    ids = []
    images = []
    for capture in passes:
        fields(capture, ('capture_id', 'version', 'state', 'pages'))
        identity = capture_identifier(capture['capture_id'])
        require(identity not in ids, 'reused_capture_id', 'Repeated pass must have a distinct capture ID')
        ids.append(identity)
        require(capture['version'] == expected_version, 'identity_mismatch', 'Full version does not match')
        require(capture['state'] == 'complete', 'incomplete_capture', 'Cancelled/failed/partial passes cannot publish')
        pages = capture['pages']
        require(isinstance(pages, list) and len(pages) == len(layout),
                'page_set_mismatch', 'Capture must contain exactly the declared pages')
        decoded = {}
        for page in pages:
            fields(page, ('page', 'data_hex'))
            number = page['page']
            require(type(number) is int and number in layout, 'unknown_page', 'Undeclared page')
            require(number not in decoded, 'duplicate_page', 'Duplicate page record')
            text = page['data_hex']
            require(isinstance(text, str) and len(text) == layout[number] * 2,
                    'page_length_mismatch', 'Page data must match the exact declared length')
            require(re.fullmatch(r'[0-9A-Fa-f]+', text) is not None,
                    'invalid_hex', 'Page data must contain only hexadecimal byte pairs')
            decoded[number] = bytes.fromhex(text)
        require(set(decoded) == set(layout), 'page_set_mismatch', 'Missing page')
        # Use the shared plan; archive inspection must not invent another order.
        data = b''.join(decoded[number] for number, _, _ in plan.regions)
        require(len(data) == plan.length, 'image_length_mismatch', 'Unexpected assembled extent')
        images.append(data)
    require(images[0] == images[1], 'repeat_mismatch', 'Repeated EEPROM captures disagree')
    return Snapshot(expected_version, tuple(ids), images[0], plan.regions, plan.input_sha256)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('capture', type=Path)
    parser.add_argument('--expected-version', required=True)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[2],
                        help='Local installer root, used to derive source layout directly')
    args = parser.parse_args()
    # Only the CLI extracts installer resources; pure capture consumers stay stdlib-only.
    from buell_layout import audit
    try:
        result = validate(load_capture(args.capture), args.expected_version, audit(args.root))
    except SnapshotError as exc:
        print(json.dumps({'status': 'rejected', 'code': exc.code, 'detail': str(exc)}))
        raise SystemExit(1)
    print(json.dumps(result.summary(), indent=2))


if __name__ == '__main__':
    main()
