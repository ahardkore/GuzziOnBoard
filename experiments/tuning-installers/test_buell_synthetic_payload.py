"""The synthetic payload is labelled, reproducible and never mistaken for vendor bytes."""
import subprocess
import sys
import unittest
from pathlib import Path

import synthetic_payload as payload
from buell_layout import installer_xml, inspect_files

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


class SyntheticPayloadTests(unittest.TestCase):
    def test_committed_fixture_reproduces_its_pinned_declarations(self):
        self.assertTrue(payload.available())
        completed = subprocess.run([sys.executable, str(HERE / 'synthetic_payload.py'), '--check'],
                                   capture_output=True, text=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)

    def test_payload_is_labelled_and_records_the_unverified_installer(self):
        identity, files = payload.payload()
        self.assertEqual(identity['payload_mode'], 'synthetic-payload')
        recorded = identity['vendor_installer_recorded']
        self.assertEqual(recorded['path'], 'EcmSpy_Mono_2.0-Setup.exe')
        self.assertFalse(recorded['verified'])
        self.assertEqual(len(files), 14)
        self.assertEqual(files['files.xml'], (payload.FIXTURE / 'files.xml').read_bytes())
        self.assertEqual(sorted(files), ['BUE1D.xml', 'BUE2D.xml', 'BUE3D.xml', 'BUECB.xml',
                                         'BUEGB.xml', 'BUEGC.xml', 'BUEIA.xml', 'BUEIB.xml',
                                         'BUEKA.xml', 'BUEOD.xml', 'BUEWD.xml', 'BUEYD.xml',
                                         'BUEZD.xml', 'files.xml'])

    def test_masking_drops_only_payload_identity(self):
        result = {'installer': {'path': 'fixtures/synthetic-ecmspy-payload', 'size': 1, 'sha256': 'a'},
                  'files_xml': {'path': 'data/{app}/files.xml', 'size': 1, 'sha256': 'b'},
                  'databases': [{'path': 'data/{app}/BUEIA.xml', 'size': 9, 'sha256': 'c',
                                 'pages': [{'page': 1, 'size': 256}]}],
                  'files': [{'path': 'BUE.B.xdf', 'size': 5, 'sha256': 'd'}]}
        masked = payload.mask(result)
        self.assertNotIn('installer', masked)
        self.assertNotIn('files_xml', masked)
        self.assertEqual(masked['databases'],
                         [{'path': 'data/{app}/BUEIA.xml', 'pages': [{'page': 1, 'size': 256}]}])
        self.assertEqual(masked['files'], [{'path': 'BUE.B.xdf', 'size': 5, 'sha256': 'd'}])

    def test_readers_use_the_installed_payload_or_the_labelled_stand_in(self):
        identity, files = installer_xml(ROOT)
        self.assertIn(identity.get('payload_mode', 'vendor-installer'),
                      ('vendor-installer', 'synthetic-payload'))
        inventory = inspect_files(files)
        self.assertEqual(len(inventory['selectors']), 19)
        self.assertEqual(len(inventory['databases']), 13)

    def test_runtime_claims_stay_false_for_a_synthetic_payload(self):
        identity, _ = payload.payload()
        stamp = identity['vendor_installer_recorded']
        self.assertEqual(stamp['size'], 1035933)
        self.assertEqual(stamp['sha256'],
                         '3c44f9435bcdbf5e4e69326c0a063fb64328db09fc9a793858154b57769f66b7')
        self.assertIs(stamp['verified'], False)


if __name__ == '__main__':
    unittest.main()
