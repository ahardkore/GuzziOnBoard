"""No ECU claims: regression coverage of the reviewed-source simulation harness."""
import collections
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from marelli_checksum_sim import MAX_SOURCE_BYTES, load_source, simulate

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SOURCE = ROOT / '_reference/tuning/gob-snapshot/GuzziOnBoard-250a7e7ae45c628d358191cd272e2bfa76615edc/guzzionboard/ecu_image_checksums.py'


class MarelliChecksumSimulationTests(unittest.TestCase):
    def test_pinned_source_model_matches_complete_saved_evidence(self):
        result = simulate(load_source(SOURCE))
        self.assertEqual(result, json.loads((HERE / 'marelli-checksum-simulation.json').read_text()))
        self.assertEqual(result['total'], 71)
        counts = collections.Counter(row['family'] for row in result['scenarios'])
        self.assertEqual(counts, {'15x': 43, '5x': 9, '7sm': 15, 'miug3': 4})
        self.assertEqual(len({(r['family'], r['scenario']) for r in result['scenarios']}), 71)
        for flag in ('real_capture_used', 'vendor_binary_executed', 'ecu_identity_verified',
                     'physical_validation_performed', 'programming_authorized',
                     'independent_algorithm_confirmation'):
            self.assertIs(result[flag], False)

    def test_unreviewed_source_never_executes(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'unreviewed.py'
            for data in (b'raise RuntimeError("must not execute")', b'0' * (MAX_SOURCE_BYTES + 1),
                         SOURCE.read_bytes() + b'\n'):
                source.write_bytes(data)
                with patch('builtins.exec') as execute:
                    with self.assertRaisesRegex(ValueError, 'digest mismatch'):
                        load_source(source)
                    execute.assert_not_called()

    def test_loaded_module_uses_verified_bytes_not_path_loader(self):
        module = load_source(SOURCE)
        self.assertEqual(module.__name__, 'pinned_checksums')
        self.assertEqual(module.IAW15X_IMAGE_SIZE, 65536)
        self.assertIsNone(module.verify_marelli_15x(b''))

    def test_failed_expectation_cannot_produce_success_report(self):
        module = load_source(SOURCE)
        with patch.object(module, 'verify_marelli_15x', return_value={'bound': -1, 'start': -1}):
            with self.assertRaisesRegex(ValueError, 'Simulation failed: 15x/fallback_bound'):
                simulate(module)


if __name__ == '__main__':
    unittest.main()
