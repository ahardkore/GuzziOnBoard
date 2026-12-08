"""Offline synthetic snapshot contract tests, not physical read validation."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from buell_snapshot import MAX_CAPTURE_BYTES, SnapshotError, load_capture, validate

HERE = Path(__file__).resolve().parent
INVENTORY = json.loads((HERE / 'buell-layout-evidence.json').read_text())
VERSION = 'BUEGB TEST'


def synthetic_capture():
    selector, = [r for r in INVENTORY['selectors'] if r['raw']['name'] == 'BUEGB']
    database, = [r for r in INVENTORY['databases'] if r['path'] == selector['database_path']]
    pages = [{'page': row['page'], 'data_hex': bytes([row['page']]).hex() * row['size']}
             for row in database['pages']]
    return {'schema_version': 1, 'passes': [
        {'capture_id': identity, 'version': VERSION, 'state': 'complete', 'pages': copy.deepcopy(pages)}
        for identity in ('synthetic-first', 'synthetic-second')]}


class SnapshotTests(unittest.TestCase):
    def reject(self, document, code, expected=VERSION):
        with self.assertRaises(SnapshotError) as caught:
            validate(document, expected, INVENTORY)
        self.assertEqual(caught.exception.code, code)

    def test_exact_extent_and_page_zero_last_without_reversal(self):
        document = synthetic_capture()
        for capture in document['passes']:
            next(p for p in capture['pages'] if p['page'] == 0)['data_hex'] = '11223344'
            capture['pages'].reverse()  # Input order cannot dictate file geometry.
        result = validate(document, VERSION, INVENTORY)
        self.assertEqual(len(result.data), 1202)
        self.assertEqual(result.data[-4:], bytes.fromhex('11223344'))
        self.assertEqual(result.regions[-1], (0, 1198, 4))
        self.assertFalse(result.summary()['programming_authorized'])
        self.assertFalse(result.summary()['identity_authenticated'])
        self.assertEqual(result.data[:256], bytes([1]) * 256)

    def test_cancellation_failure_and_unknown_state_cannot_publish(self):
        for state in ('cancelled', 'failed', 'partial', '', None):
            document = synthetic_capture()
            document['passes'][1]['state'] = state
            self.reject(document, 'incomplete_capture')

    def test_version_mismatch_and_unknown_layout_fail(self):
        document = synthetic_capture()
        document['passes'][1]['version'] = 'BUEGB DIFFERENT'
        self.reject(document, 'identity_mismatch')
        self.reject(synthetic_capture(), 'unknown_layout', 'ZZZZZ TEST')
        self.reject(synthetic_capture(), 'invalid_version', True)

    def test_missing_and_unknown_pages_fail(self):
        document = synthetic_capture()
        document['passes'][0]['pages'].pop()
        self.reject(document, 'page_set_mismatch')
        document = synthetic_capture()
        document['passes'][0]['pages'][0]['page'] = 255
        self.reject(document, 'unknown_page')

    def test_duplicate_and_boolean_page_indices_fail(self):
        document = synthetic_capture()
        document['passes'][0]['pages'][1] = document['passes'][0]['pages'][0]
        self.reject(document, 'duplicate_page')
        document = synthetic_capture()
        document['passes'][0]['pages'][1]['page'] = True
        self.reject(document, 'unknown_page')

    def test_short_long_missing_extra_data_cannot_be_zero_filled(self):
        for data in ('', '00', '00' * 5, None):
            document = synthetic_capture()
            next(p for p in document['passes'][0]['pages'] if p['page'] == 0)['data_hex'] = data
            self.reject(document, 'page_length_mismatch')

    def test_nonhex_and_changed_repeat_fail(self):
        document = synthetic_capture()
        document['passes'][0]['pages'][0]['data_hex'] = 'gg' * 4
        self.reject(document, 'invalid_hex')
        document = synthetic_capture()
        document['passes'][1]['pages'][0]['data_hex'] = 'ff' * 4
        self.reject(document, 'repeat_mismatch')

    def test_repeated_ids_and_missing_second_pass_fail(self):
        document = synthetic_capture()
        document['passes'][1]['capture_id'] = document['passes'][0]['capture_id']
        self.reject(document, 'reused_capture_id')
        document = synthetic_capture()
        document['passes'].pop()
        self.reject(document, 'repeat_required')

    def test_no_shared_old_snapshot_can_leak_on_failure(self):
        document = synthetic_capture()
        previous = validate(document, VERSION, INVENTORY)
        document['passes'][0]['state'] = 'cancelled'
        self.reject(document, 'incomplete_capture')
        self.assertEqual(previous.capture_ids, ('synthetic-first', 'synthetic-second'))
        self.assertEqual(previous.data[-4:], bytes(4))
        # The rejected call has no result slot or shared previous-object fallback.
        self.assertEqual(previous.summary()['status'], 'offline-consistency-only')

    def test_exact_schema_avoids_silent_typo_acceptance(self):
        document = synthetic_capture()
        document['passes'][0]['stopped'] = True
        self.reject(document, 'invalid_shape')
        document = synthetic_capture()
        document['schema_version'] = True
        self.reject(document, 'unsupported_schema')

    def test_json_boundary_duplicate_keys_encoding_and_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'capture.json'
            for raw, code in ((b'{"passes":[],"passes":[]}', 'duplicate_json_key'),
                              (b'\xff', 'invalid_json'),
                              (b'{"x":NaN}', 'invalid_json'),
                              (b'{"x":'+b'1'*5000+b'}', 'invalid_json'),
                              (b' ' * (MAX_CAPTURE_BYTES + 1), 'capture_too_large')):
                path.write_bytes(raw)
                with self.assertRaises(SnapshotError) as caught:
                    load_capture(path)
                self.assertEqual(caught.exception.code, code)

    def test_saved_synthetic_fixture_and_report_are_reproducible(self):
        fixture = load_capture(HERE / 'fixtures/buell-capture.synthetic.json')
        self.assertEqual(fixture, synthetic_capture())
        expected = json.loads((HERE / 'buell-snapshot-example.json').read_text())
        self.assertEqual(validate(fixture, VERSION, INVENTORY).summary(), expected)

    def test_public_cli_success_and_cancelled_rejection_no_image_output(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'capture.json'
            document = synthetic_capture()
            for state, status, exit_code in (('complete', 'offline-consistency-only', 0),
                                             ('cancelled', 'rejected', 1)):
                document['passes'][1]['state'] = state
                path.write_text(json.dumps(document))
                completed = subprocess.run([sys.executable, str(HERE / 'buell_snapshot.py'), str(path),
                                            '--expected-version', VERSION], capture_output=True, text=True)
                self.assertEqual(completed.returncode, exit_code, completed.stderr)
                report = json.loads(completed.stdout)
                self.assertEqual(report['status'], status)
                self.assertNotIn('data_hex', report)
                if exit_code:
                    self.assertEqual(report['code'], 'incomplete_capture')
            self.assertEqual(list(Path(directory).iterdir()), [path])


if __name__ == '__main__':
    unittest.main()
