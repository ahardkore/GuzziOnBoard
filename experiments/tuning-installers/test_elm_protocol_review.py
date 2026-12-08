"""Static metadata checks; no adapter, vehicle or third-party code execution."""
import json
from pathlib import Path
import tempfile
import unittest

from elm_protocol_review import protocol_names, read_pinned, review

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PROFILES = ROOT / '_reference/tuning/gob-snapshot/GuzziOnBoard-250a7e7ae45c628d358191cd272e2bfa76615edc/guzzionboard/catalog/ecus'


class ElmProtocolReviewTests(unittest.TestCase):
    def test_real_pinned_metadata_matches_saved_report(self):
        result = review(ROOT / '_reference/tuning/python-obd-elm327.pinned.py', PROFILES)
        self.assertEqual(result, json.loads((HERE / 'elm-protocol-review.json').read_text()))
        self.assertEqual(len(result['profiles']), 2)
        for profile in result['profiles']:
            self.assertEqual(profile['actual_ecu_transport'], 'unverified')
            for gate in ('physical_supported', 'read_supported', 'write_supported'):
                self.assertIs(profile[gate], False)

    def test_ast_does_not_execute_source(self):
        data = b'raise RuntimeError("do not execute")\nclass ELM327:\n _SUPPORTED_PROTOCOLS = {"3": ISO_9141_2, "6": ISO_15765_4_11bit_500k}\n'
        self.assertEqual(protocol_names(data)['3'], 'ISO_9141_2')

    def test_ambiguous_unsupported_declarations_reject(self):
        for declaration in ('{"6": A, "6": B}', 'dict(x=A)', '{"6": f()}', '{**x}'):
            with self.assertRaises(ValueError):
                protocol_names(('class ELM327:\n _SUPPORTED_PROTOCOLS = ' + declaration).encode())
        with self.assertRaises(ValueError):
            protocol_names(b'class ELM327: pass')

    def test_unpinned_or_oversized_input_rejects(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'source'
            for data in (b'unknown', b'x' * (128 * 1024 + 1)):
                path.write_bytes(data)
                with self.assertRaises(ValueError):
                    read_pinned(path, '0' * 64)


if __name__ == '__main__':
    unittest.main()
