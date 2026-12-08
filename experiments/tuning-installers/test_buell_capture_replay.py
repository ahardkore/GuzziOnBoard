"""Historical capture replay checks, not electrical or recovery validation."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from buell_capture_audit import read_artifact
from buell_capture_replay import replay
from buell_image_read import ImageReadError
from buell_snapshot import SnapshotError, validate
from test_buell_snapshot import INVENTORY, VERSION, synthetic_capture

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


class CaptureReplayTests(unittest.TestCase):
    def test_synthetic_complete_workflow_and_authority_limits(self):
        image = validate(synthetic_capture(), VERSION, INVENTORY).data
        result = replay(image, VERSION, INVENTORY)
        self.assertEqual(result['length'], len(image))
        self.assertEqual(len(result['faults']), 4)
        self.assertTrue(result['consistent_forgery_accepted'])
        for flag in ('fresh_acquisition', 'repeat_acquisitions_verified',
                     'identity_authenticated', 'calibration_integrity_verified',
                     'full_firmware_proven', 'programming_authorized', 'physical_recovery_verified'):
            self.assertIs(result[flag], False)
        self.assertNotIn('data_hex', json.dumps(result))

    def test_invalid_extent_never_attempts_publication(self):
        image = validate(synthetic_capture(), VERSION, INVENTORY).data
        with patch('buell_capture_replay.publish') as publish:
            for altered, code in ((image[:-1], 'premature_eof'), (image + b'\0', 'excess_data')):
                with self.assertRaises(ImageReadError) as caught:
                    replay(altered, VERSION, INVENTORY)
                self.assertEqual(caught.exception.code, code)
            publish.assert_not_called()

    def test_unknown_layout_never_attempts_publication(self):
        with patch('buell_capture_replay.publish') as publish:
            with self.assertRaises(SnapshotError):
                replay(b'', 'ZZZZZ REPLAY', INVENTORY)
            publish.assert_not_called()

    def test_verified_historical_inputs(self):
        catalog = json.loads((HERE / 'buell-capture-search.json').read_text())
        selected = {
            ('ecmdroid/ecmdroid', 'app/src/androidTest/resources/BUE2D.eeprom'): 'BUE2D',
            ('ecmdroid/ecmdroid', 'app/src/androidTest/resources/BUEIB.eeprom'): 'BUEIB',
            ('kz6fittycent/XBTune', 'tests/fixtures/owner/BUEIB_xbtune.xpr'): 'BUEIB',
            ('kz6fittycent/XBTune', 'tests/fixtures/owner/BUEIB_20261014-162837.xpr'): 'BUEIB'}
        saved = json.loads((HERE / 'buell-capture-replay.json').read_text())
        expected = {(row['artifact']['repository'], row['artifact']['path']): row['result']
                    for row in saved['results']}
        self.assertEqual(set(expected), set(selected))
        count = 0
        for entry in catalog['artifacts']:
            key = (entry['repository'], entry['path'])
            if key not in selected:
                continue
            image = read_artifact(ROOT / '_reference/tuning/buell-search/downloads', entry)
            before = bytes(image)
            if entry['size'] == 1206:
                with self.assertRaises(ImageReadError) as caught:
                    replay(image, selected[key] + ' REPLAY', INVENTORY)
                self.assertEqual(caught.exception.code, 'premature_eof')
                result = {'status': 'rejected', 'code': caught.exception.code,
                          'observed_bytes': caught.exception.observed}
            else:
                result = replay(image, selected[key] + ' REPLAY', INVENTORY)
                self.assertEqual(result['sha256'], entry['sha256'])
                self.assertEqual(result['length'], entry['size'])
            self.assertEqual(result, expected[key])
            self.assertEqual(image, before)
            count += 1
        self.assertEqual(count, 4)


if __name__ == '__main__':
    unittest.main()
