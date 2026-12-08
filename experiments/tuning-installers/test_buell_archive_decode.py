"""Offline archive consistency/admission tests; never evidence of fresh ECU reads."""
import copy
from dataclasses import FrozenInstanceError
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from buell_archive import ArchivedSnapshot, decode, encode, publish
from buell_image_read import MAX_IMAGE_BYTES
from buell_snapshot import SnapshotError, snapshot_layout, validate
from test_buell_snapshot import INVENTORY, VERSION, synthetic_capture

ROOT = Path(__file__).resolve().parents[2]


class ArchiveDecodeTests(unittest.TestCase):
    def document(self):
        return json.loads(encode(synthetic_capture(), VERSION, INVENTORY))

    def reject(self, document, code, expected=VERSION, inventory=INVENTORY):
        data = json.dumps(document).encode() if not isinstance(document, bytes) else document
        with self.assertRaises(SnapshotError) as caught:
            decode(data, expected, inventory)
        self.assertEqual(caught.exception.code, code)

    def test_published_archive_round_trip_preserves_bytes_without_freshness(self):
        with tempfile.TemporaryDirectory() as directory:
            name = 'synthetic.snapshot.json'
            receipt = publish(synthetic_capture(), VERSION, INVENTORY, directory, name)
            self.assertEqual(receipt.status, 'published_and_directory_synced')
            path = Path(directory) / name
            archived = path.read_bytes()
            result = decode(archived, VERSION, INVENTORY)
            self.assertIsInstance(result, ArchivedSnapshot)
            original = validate(synthetic_capture(), VERSION, INVENTORY)
            self.assertEqual(result.recorded, original)
            self.assertEqual(result.summary()['status'], 'offline-archive-consistency-only')
            for flag in ('fresh_acquisition', 'repeat_acquisitions_verified', 'identity_authenticated',
                         'full_firmware_proven', 'programming_authorized'):
                self.assertIs(result.summary()[flag], False)
            self.assertEqual(path.read_bytes(), archived)
            self.assertEqual(list(Path(directory).iterdir()), [path])

    def test_json_encoding_and_duplicate_keys_fail(self):
        for data, code in ((b'\xff', 'archive_invalid_json'),
                           (b'{"snapshot":{},"snapshot":{}}', 'duplicate_json_key'),
                           (b'{"snapshot":{"version":"A","version":"B"}}', 'duplicate_json_key'),
                           (b'[] {}', 'archive_invalid_json'),
                           (b'{"x":NaN}', 'archive_invalid_json'),
                           (b'{"x":Infinity}', 'archive_invalid_json'),
                           (b'{"x":'+b'1'*5000+b'}', 'archive_invalid_json')):
            with self.subTest(data=data):
                self.reject(data, code)

    def test_exact_schema_kind_and_status(self):
        for field, value, code in (('schema_version', True, 'archive_schema'),
                                    ('schema_version', 2, 'archive_schema'),
                                    ('kind', 'ECU-backup-proof', 'archive_kind')):
            document = self.document()
            document[field] = value
            self.reject(document, code)
        document = self.document()
        document['snapshot']['status'] = 'fresh-capture'
        self.reject(document, 'archive_status')
        document = self.document()
        document['recovery_script'] = 'do not execute'
        self.reject(document, 'invalid_shape')
        document = self.document()
        document['snapshot']['surprise'] = True
        self.reject(document, 'invalid_shape')

    def test_authority_flags_are_rejected_not_silently_downgraded(self):
        for flag in ('identity_authenticated', 'full_firmware_proven', 'programming_authorized'):
            for value in (True, 0, None, 'false'):
                with self.subTest(flag=flag, value=value):
                    document = self.document()
                    document['snapshot'][flag] = value
                    self.reject(document, 'archive_authority_claim')

    def test_exact_version_not_just_five_character_prefix(self):
        self.reject(self.document(), 'identity_mismatch', expected='BUEGB DIFFERENT')
        self.reject(self.document(), 'unknown_layout', expected='ZZZZZ TEST')
        self.reject(self.document(), 'invalid_version', expected=True)

    def test_layout_source_digest_is_not_taken_from_archive_as_authority(self):
        document = self.document()
        document['snapshot']['layout_input_sha256'] = '0' * 64
        self.reject(document, 'archive_layout_mismatch')
        inventory = copy.deepcopy(INVENTORY)
        inventory['input']['sha256'] = 'f' * 64
        self.reject(self.document(), 'archive_layout_mismatch', inventory=inventory)

    def test_truncated_or_excess_hex_and_boolean_length_reject(self):
        for delta in (-2, 2):
            document = self.document()
            document['data_hex'] = document['data_hex'][:delta] if delta < 0 else document['data_hex'] + '00'
            self.reject(document, 'archive_length')
        document = self.document()
        document['snapshot']['length'] = True
        self.reject(document, 'archive_length')
        document = self.document()
        document['data_hex'] = 'zz' + document['data_hex'][2:]
        self.reject(document, 'archive_invalid_hex')

    def test_corrupt_data_with_old_digest_rejects(self):
        document = self.document()
        document['data_hex'] = 'ff' + document['data_hex'][2:]
        self.reject(document, 'archive_digest_mismatch')

    def test_rehashed_modified_archive_is_only_consistent_not_authenticated(self):
        # Expected authority counterexample: unkeyed hashes are not signatures.
        document = self.document()
        document['data_hex'] = 'ff' + document['data_hex'][2:]
        document['snapshot']['sha256'] = hashlib.sha256(bytes.fromhex(document['data_hex'])).hexdigest()
        result = decode(json.dumps(document).encode(), VERSION, INVENTORY)
        self.assertEqual(result.recorded.data[0], 255)
        self.assertFalse(result.summary()['identity_authenticated'])
        self.assertFalse(result.summary()['repeat_acquisitions_verified'])
        self.assertFalse(result.summary()['programming_authorized'])

    def test_region_count_order_offsets_and_types_are_exact(self):
        for change in ('order', 'offset', 'boolean', 'missing', 'unknown_field'):
            document = self.document()
            regions = document['snapshot']['regions']
            if change == 'order':
                regions.reverse()
            elif change == 'offset':
                regions[0]['file_offset'] += 1
            elif change == 'boolean':
                regions[0]['file_offset'] = False  # Equals zero, but is not a valid integer field.
            elif change == 'missing':
                regions.pop()
            else:
                regions[0]['trusted'] = True
            with self.subTest(change=change):
                self.reject(document, 'invalid_shape' if change == 'unknown_field' else 'archive_regions')

    def test_historical_ids_are_bounded_distinct_metadata_not_fresh_observations(self):
        for ids, code in ((['same', 'same'], 'reused_capture_id'), (['a'], 'archive_capture_ids'),
                           (['bad id', 'b'], 'invalid_capture_id'), ([True, 'b'], 'invalid_capture_id')):
            document = self.document()
            document['snapshot']['capture_ids'] = ids
            self.reject(document, code)
        document = self.document()
        document['snapshot']['capture_ids'] = ['relabeled-a', 'relabeled-b']
        result = decode(json.dumps(document).encode(), VERSION, INVENTORY)
        self.assertFalse(result.summary()['fresh_acquisition'])
        self.assertEqual(result.summary()['acquisition_provenance'], 'unverified_archive_metadata')

    def test_decoded_archive_cannot_be_substituted_for_two_capture_passes(self):
        result = decode(encode(synthetic_capture(), VERSION, INVENTORY), VERSION, INVENTORY)
        for value in (result, result.recorded):
            with self.assertRaises(SnapshotError):
                validate(value, VERSION, INVENTORY)
            with tempfile.TemporaryDirectory() as directory:
                receipt = publish(value, VERSION, INVENTORY, directory, 'not-fresh.snapshot.json')
                self.assertFalse(receipt.published)
                self.assertEqual(list(Path(directory).iterdir()), [])

    def test_failure_does_not_reuse_or_modify_prior_immutable_result(self):
        result = decode(encode(synthetic_capture(), VERSION, INVENTORY), VERSION, INVENTORY)
        before = result.recorded.data
        self.reject(b'not JSON', 'archive_invalid_json')
        self.assertEqual(result.recorded.data, before)
        with self.assertRaises(FrozenInstanceError):
            result.recorded.version = 'forged'
        with self.assertRaises(FrozenInstanceError):
            result.recorded = None

    def test_resource_type_and_recursion_bounds(self):
        original = encode(synthetic_capture(), VERSION, INVENTORY)
        padded = original + b' ' * (MAX_IMAGE_BYTES - len(original))
        self.assertEqual(decode(padded, VERSION, INVENTORY).recorded.data,
                         decode(original, VERSION, INVENTORY).recorded.data)
        self.reject(padded+b' ', 'archive_too_large')
        self.reject(b'[' * 2000 + b']' * 2000, 'archive_invalid_json')
        for value in (None, original.decode(), bytearray(original)):
            with self.assertRaises(SnapshotError) as caught:
                decode(value, VERSION, INVENTORY)
            self.assertEqual(caught.exception.code, 'archive_input_type')

    def test_all_source_selectors_use_shared_serialization_plan(self):
        for selector in INVENTORY['selectors']:
            version = selector['raw']['name'] + ' SYNTHETIC'
            plan = snapshot_layout(version, INVENTORY)
            pages = [{'page': p, 'data_hex': bytes([p]).hex()*n} for p, _, n in plan.regions]
            capture = {'schema_version': 1, 'passes': [
                {'capture_id': key, 'version': version, 'state': 'complete', 'pages': copy.deepcopy(pages)}
                for key in ('synthetic-a', 'synthetic-b')]}
            with self.subTest(version=version):
                result = decode(encode(capture, version, INVENTORY), version, INVENTORY)
                self.assertEqual(result.recorded.regions, plan.regions)
                self.assertEqual(len(result.recorded.data), selector['extended_size'])
                self.assertFalse(result.summary()['fresh_acquisition'])

    def test_pure_round_trip_has_no_optional_parser_dependency(self):
        code = """import json,sys
sys.path.insert(0,'experiments/tuning-installers')
from buell_archive import encode,decode
from buell_snapshot import validate
from test_buell_snapshot import synthetic_capture,VERSION,INVENTORY
raw=encode(synthetic_capture(),VERSION,INVENTORY)
assert decode(raw,VERSION,INVENTORY).recorded == validate(synthetic_capture(),VERSION,INVENTORY)
assert 'buell_layout' not in sys.modules
assert 'refinery' not in sys.modules
print('stdlib-only round trip')
"""
        run = subprocess.run([sys.executable, '-S', '-c', code], cwd=ROOT,
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn('stdlib-only', run.stdout)


if __name__ == '__main__':
    unittest.main()
