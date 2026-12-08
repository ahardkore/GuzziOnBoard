"""Gate policy tests use synthetic count/path inputs, not fake execution evidence."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from honda_offline_gate import HERE, disposition, evidence_paths, test_modules


class OfflineGateTests(unittest.TestCase):
    def counts(self, **changes):
        counts = dict(planned=1, run=1, failures=0, errors=0, skipped=0,
                      expected_failures=0, unexpected_successes=0)
        counts.update(changes)
        return counts

    def test_only_complete_nonempty_success_passes(self):
        self.assertEqual(disposition(**self.counts()), 'passed_within_declared_model')
        for changes in ({'planned': 0, 'run': 0}, {'planned': 2}, {'run': 0},
                        {'failures': 1}, {'errors': 1}):
            self.assertEqual(disposition(**self.counts(**changes)), 'not_passed')

    def test_skips_and_expected_failures_do_not_hide_gaps(self):
        for key in ('skipped', 'expected_failures', 'unexpected_successes'):
            self.assertEqual(disposition(**self.counts(**{key: 1})), 'not_passed')

    def test_unknown_or_negative_counts_reject(self):
        for value in (None, True, -1, 1.5):
            with self.assertRaises(ValueError):
                disposition(**self.counts(run=value))

    def test_module_selection_is_honda_specific(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ('test_a01_one.py', 'test_honda_two.py', 'test_buell_three.py', 'honda_fake.py'):
                (root/name).write_text('')
            self.assertEqual(test_modules(root), ['test_a01_one', 'test_honda_two'])
        self.assertIn('test_a01_host_transport', test_modules())
        self.assertIn('test_honda_offline_gate', test_modules())

    def test_artifact_index_excludes_gate_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in ('a01-host-checked-evidence.json', 'honda-closure-inputs.json',
                         'honda-offline-gate-result.json', 'other-evidence.json'):
                (root/name).write_text('{}')
            self.assertEqual([p.name for p in evidence_paths(root)],
                             ['a01-host-checked-evidence.json', 'honda-closure-inputs.json'])

    def test_cli_rejects_overwriting_research_inputs_before_running(self):
        code = HERE/'honda_offline_gate.py'
        for output in (code, HERE/'a01-unified-evidence.json'):
            original = output.read_bytes()
            result = subprocess.run([sys.executable, str(code), '--output', str(output)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 2)
            self.assertIn('must not overwrite', result.stderr)
            self.assertEqual(output.read_bytes(), original)


if __name__ == '__main__':
    unittest.main()
