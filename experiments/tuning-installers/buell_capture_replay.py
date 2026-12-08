"""Replay historical EEPROM bytes through offline contracts, never an ECU transport.

The version argument is a simulation label supplied by the caller, not extracted
or authenticated identity. Two generated passes are copies, not acquisitions.
Only temporary archives are written; reports never contain raw calibration bytes.
"""
import argparse
import copy
import hashlib
import io
import json
from pathlib import Path
import tempfile

from buell_archive import decode, publish
from buell_image_read import read_exact_image
from buell_snapshot import SnapshotError, snapshot_layout, validate


def replay(image, expected_version, inventory):
    """Exercise real offline boundaries using caller-selected historical bytes."""
    plan = snapshot_layout(expected_version, inventory)
    data = read_exact_image(io.BytesIO(image), plan.length)
    pages = [{'page': page, 'data_hex': data[offset:offset + size].hex()}
             for page, offset, size in plan.regions]
    document = {'schema_version': 1, 'passes': [
        {'capture_id': identity, 'version': expected_version, 'state': 'complete',
         'pages': copy.deepcopy(pages)}
        for identity in ('simulated-replay-first', 'simulated-replay-second')]}
    snapshot = validate(document, expected_version, inventory)
    if snapshot.data != data:
        raise RuntimeError('Replay serialization changed historical bytes')
    with tempfile.TemporaryDirectory(prefix='buell-replay-') as directory:
        receipt = publish(document, expected_version, inventory, directory, 'replay.snapshot.json')
        if receipt.status != 'published_and_directory_synced':
            raise RuntimeError('Temporary publication did not complete: ' + receipt.status)
        archived = decode((Path(directory) / 'replay.snapshot.json').read_bytes(), expected_version, inventory)
        if archived.recorded != snapshot:
            raise RuntimeError('Archive round trip changed snapshot')
    outcomes = []
    def reject(name, candidate, code):
        try:
            validate(candidate, expected_version, inventory)
        except SnapshotError as error:
            if error.code != code:
                raise RuntimeError('Unexpected rejection for ' + name) from error
        else:
            raise RuntimeError('Fault accepted: ' + name)
        outcomes.append({'scenario': name, 'rejection': code})
    candidate = copy.deepcopy(document)
    text = candidate['passes'][1]['pages'][0]['data_hex']
    candidate['passes'][1]['pages'][0]['data_hex'] = f'{int(text[:2], 16) ^ 1:02x}' + text[2:]
    reject('second_pass_bit_flip', candidate, 'repeat_mismatch')
    candidate = copy.deepcopy(document)
    candidate['passes'][1]['pages'][0]['data_hex'] = text[:-2]
    reject('short_page', candidate, 'page_length_mismatch')
    candidate = copy.deepcopy(document)
    candidate['passes'][1]['state'] = 'cancelled'
    reject('cancelled_pass', candidate, 'incomplete_capture')
    candidate = copy.deepcopy(document)
    candidate['passes'][1]['version'] = expected_version + ' other'
    reject('version_disagreement', candidate, 'identity_mismatch')
    # Deliberately demonstrate the model's limit: consistent forgery is accepted.
    forged = copy.deepcopy(document)
    for capture in forged['passes']:
        capture['pages'][0]['data_hex'] = f'{int(text[:2], 16) ^ 1:02x}' + text[2:]
    forged_snapshot = validate(forged, expected_version, inventory)
    if forged_snapshot.data == data:
        raise RuntimeError('Forgery counterexample did not change bytes')
    return {'schema_version': 1, 'mode': 'historical-capture-software-replay',
            'version_label': expected_version, 'version_authority': 'caller_simulation_label',
            'length': len(data), 'sha256': hashlib.sha256(data).hexdigest(),
            'layout_input_sha256': plan.input_sha256,
            'round_trip': 'exact_read_snapshot_temporary_publication_archive_decode_equal',
            'faults': outcomes, 'consistent_forgery_accepted': True,
            'fresh_acquisition': False, 'repeat_acquisitions_verified': False,
            'identity_authenticated': False, 'calibration_integrity_verified': False,
            'full_firmware_proven': False, 'programming_authorized': False,
            'physical_recovery_verified': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image', type=Path)
    parser.add_argument('--simulation-version', required=True)
    parser.add_argument('--root', type=Path, default=Path(__file__).resolve().parents[2])
    args = parser.parse_args()
    from buell_layout import audit
    from buell_image_read import ImageReadError
    try:
        inventory = audit(args.root)
        plan = snapshot_layout(args.simulation_version, inventory)
        with args.image.open('rb') as stream:
            image = read_exact_image(stream, plan.length)
        result = replay(image, args.simulation_version, inventory)
    except (OSError, SnapshotError, ImageReadError) as error:
        print(json.dumps({'status': 'rejected', 'code': getattr(error, 'code', 'local_io_error')}))
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
