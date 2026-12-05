"""Standard-library tests for suite failure handling; no vendor code is used."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import run_verification as runner


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        (self.root/'verify_demo.py').write_text('')
        (self.root/'demo.json').write_bytes(b'{}\n')
        (self.root/'expanded-provenance.json').write_text(json.dumps({'source_commit': 'test-fixture'}))
        (self.root/'source-evidence-audit.json').write_bytes(b'{}\n')
        for target, value in [('HERE', self.root), ('PAIRS', [('verify_demo', 'demo')])]:
            p = patch.object(runner, target, value)
            p.start()
            self.addCleanup(p.stop)
        p = patch.object(runner.sys, 'argv', ['run_verification.py', str(self.root)])
        p.start()
        self.addCleanup(p.stop)

    def successful_child(self, args, **kwargs):
        name = Path(args[1]).stem
        output = ((self.root/'expanded-provenance.json').read_bytes()
                  if name == 'inventory' else b'{}\n')
        return subprocess.CompletedProcess(args, 0, stdout=output, stderr=b'')

    def test_success_checks_all_outputs(self):
        out = io.StringIO()
        with patch.object(runner.subprocess, 'run', side_effect=self.successful_child), contextlib.redirect_stdout(out):
            runner.main()
        result = json.loads(out.getvalue())
        self.assertTrue(result['all_exact_matches'])
        self.assertEqual(len(result['checks']), 3)

    def test_unregistered_verifier_fails_before_subprocess(self):
        (self.root/'verify_extra.py').write_text('')
        with patch.object(runner.subprocess, 'run') as child:
            with self.assertRaises(AssertionError):
                runner.main()
            child.assert_not_called()

    def test_changed_output_fails_without_rewriting_evidence(self):
        with patch.object(runner.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, b'{"changed":true}\n', b'')):
            with self.assertRaises(AssertionError):
                runner.main()
        self.assertEqual((self.root/'demo.json').read_bytes(), b'{}\n')

    def test_nonzero_exit_fails(self):
        with patch.object(runner.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1, b'', b'fixture error')):
            with self.assertRaises(RuntimeError):
                runner.main()

    def test_timeout_fails(self):
        with patch.object(runner.subprocess, 'run', side_effect=subprocess.TimeoutExpired('fixture', 180)):
            with self.assertRaises(subprocess.TimeoutExpired):
                runner.main()


if __name__ == '__main__':
    unittest.main()
