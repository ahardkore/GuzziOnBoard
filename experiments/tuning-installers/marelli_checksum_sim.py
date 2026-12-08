"""Synthetic checks of pinned, reviewed offline Python checksum routines.

Executes the hash-pinned GuzziOnBoard Python module, not vendor binaries. No
ECU transport, image export, integration, cryptographic admission or real reads.
"""
import argparse
import hashlib
import importlib.util
import json
from pathlib import Path

COMMIT = '250a7e7ae45c628d358191cd272e2bfa76615edc'
SOURCE_SHA256 = 'f8701cccf7b2c9b24de14aaa8ddb42e6c5fdb93d3a5c77602ac38a7223ae90e4'
MAX_SOURCE_BYTES = 128 * 1024


def load_source(path):
    with Path(path).open('rb') as stream:
        data = stream.read(MAX_SOURCE_BYTES + 1)
    if len(data) > MAX_SOURCE_BYTES or hashlib.sha256(data).hexdigest() != SOURCE_SHA256:
        raise ValueError('Unreviewed checksum source: digest mismatch')
    # Execute exactly the bytes checked above; do not reopen a mutable path.
    module = importlib.util.module_from_spec(importlib.util.spec_from_loader('pinned_checksums', loader=None))
    exec(compile(data, '<hash-pinned-guzzionboard-checksums>', 'exec'), module.__dict__)
    return module


def simulate(module):
    cases = []
    def check(family, name, condition):
        if not condition:
            raise ValueError(f'Simulation failed: {family}/{name}')
        cases.append({'family': family, 'scenario': name, 'result': 'model_expectation_met'})

    # 15x: image-derived bound, BE16 correction, no stored-image fabrication.
    for first in (None, 0x1000, 0x107F, 0x1080, 0x10FF, 0x1100, 0x3FFF):
        image = bytearray(b'\xff' * 0x10000)
        image[0xFFFE:] = b'\xfa\x00'
        if first is not None:
            image[first] = 0x12
        image[0xBFFC:0xBFFE] = b'\x12\x34'
        original = bytes(image)
        result = module.verify_marelli_15x(original)
        bound = 0x4000 if first is None else first & 0xFF80
        label = 'fallback' if first is None else f'{first:04x}'
        check('15x', label + '_bound', result['bound'] == bound and result['start'] == bound & 0xFF00)
        repaired = module.repair_marelli_15x(original)
        verified = module.verify_marelli_15x(repaired)
        # Independent reference expression over BE words; modulo only at the end.
        expected = sum(int.from_bytes(repaired[i:i + 2], 'big')
                       for i in range(bound & 0xFF00, 0x10000, 2)) & 0xFFFF
        check('15x', label + '_sum', verified['ok'] and expected == 0x1234)
        check('15x', label + '_mutation_scope', repaired[:0xBFFE] == original[:0xBFFE]
              and repaired[0xC000:] == original[0xC000:])
        check('15x', label + '_idempotent', module.repair_marelli_15x(repaired) == repaired)
        damaged = bytearray(repaired)
        damaged[0xC100] ^= 1
        check('15x', label + '_covered_fault', not module.verify_marelli_15x(damaged)['ok'])
    invalid_marker = bytearray(repaired)
    invalid_marker[-2:] = b'\x00\x00'
    check('15x', 'missing_marker_rejects_verification', module.verify_marelli_15x(invalid_marker) is None)
    # Existing repair is not an admission gate: deliberately retain that limit.
    invalid_repaired = module.repair_marelli_15x(invalid_marker)
    check('15x', 'repair_does_not_grant_admission', module.verify_marelli_15x(invalid_repaired) is None)
    for size in (0, 0xFFFF, 0x10001):
        check('15x', f'wrong_size_{size}', module.verify_marelli_15x(bytes(size)) is None)
        try:
            module.repair_marelli_15x(bytes(size))
        except ValueError:
            rejected = True
        else:
            rejected = False
        check('15x', f'repair_wrong_size_{size}', rejected)

    # 5x: frame sums, not stored checksums or an image repair capability.
    for size in (0x40000, 0x50000):
        end = size - 3
        for offset, included in ((0x3FFF, False), (0x4000, True), (end, True), (end + 1, False)):
            image = bytearray(size)
            image[offset] = 0xA5
            result = module.verify_marelli_5x(image)
            check('5x', f'{size:x}_{offset:x}_boundary', result['computed'] == (0xA5 if included else 0)
                  and result['verdict'] == 'report-only' and 'ok' not in result)
    check('5x', 'wrong_size', module.verify_marelli_5x(bytes(0x40001)) is None)

    # 7SM: checksum acceptance and writer file admission are separate decisions.
    image = bytearray(0xB0000)
    for index in range(1, 21):
        image[4 * index:4 * index + 2] = b'\xfa\x01'
    image[0x8FF60:0x8FF6B] = b'IAW7SMHW100'
    original = bytes(image)
    repaired = module.repair_marelli_7sm(original)
    result = module.verify_marelli_7sm(repaired)
    check('7sm', 'checksum_and_file_gate', result['ok'] and result['admission']['plain_image'])
    check('7sm', 'hardware_label_is_file_metadata', result['admission']['hardware_label'] == 'IAW7SMHW100')
    check('7sm', 'repair_scope', repaired[:0x8FF9A] == original[:0x8FF9A]
          and repaired[0x8FF9E:] == original[0x8FF9E:])
    check('7sm', 'idempotent', module.repair_marelli_7sm(repaired) == repaired)
    for offset, included in ((0x5FFF, False), (0x6000, True), (0x7FFF, True), (0x8000, False),
                             (0x17FFF, False), (0x18000, True), (0xAFFFF, True)):
        damaged = bytearray(repaired)
        damaged[offset] ^= 1
        check('7sm', f'{offset:x}_checksum_boundary', module.verify_marelli_7sm(damaged)['ok'] is not included)
    damaged = bytearray(repaired)
    damaged[0x8FF9C] ^= 1
    check('7sm', 'complement_fault', not module.verify_marelli_7sm(damaged)['ok'])
    for index in (1, 20):
        damaged = bytearray(repaired)
        damaged[index * 4] = 0
        result = module.verify_marelli_7sm(damaged)
        check('7sm', f'gate_{index}_distinct_from_sum', result['ok'] and not result['admission']['plain_image']
              and result['admission']['first_bad_index'] == index)
    check('7sm', 'wrong_size', module.verify_marelli_7sm(bytes(0xAFFFF)) is None)

    # MIUG3 is another program-frame value, never an invented stored field.
    for offset, included in ((0x1FFFF, False), (0x20000, True), (0x7FFFF, True)):
        image = bytearray(0x80000)
        image[offset] = 0xA5
        result = module.verify_marelli_miug3(image)
        check('miug3', f'{offset:x}_boundary', result['computed'] == (0xA5 if included else 0)
              and result['verdict'] == 'report-only' and 'ok' not in result)
    check('miug3', 'wrong_size', module.verify_marelli_miug3(bytes(0x7FFFF)) is None)
    return {'schema_version': 1, 'mode': 'synthetic-offline-python-model-checks',
            'source': {'repository': 'ahardkore/GuzziOnBoard', 'commit': COMMIT,
                       'path': 'guzzionboard/ecu_image_checksums.py', 'sha256': SOURCE_SHA256},
            'scenarios': cases, 'total': len(cases), 'real_capture_used': False,
            'vendor_binary_executed': False, 'ecu_identity_verified': False,
            'physical_validation_performed': False, 'programming_authorized': False,
            'independent_algorithm_confirmation': False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('--check', type=Path)
    args = parser.parse_args()
    result = simulate(load_source(args.source))
    if args.check:
        if result != json.loads(args.check.read_text()):
            parser.exit(1, 'Marelli simulation differs from saved evidence\n')
        print(f'Marelli synthetic evidence matches: {result["total"]} scenarios')
    else:
        print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
