"""Capture-audit parser/identity fixtures; no network or real ECU in the tests."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from buell_capture_audit import read_artifact
from buell_runtime import log_summary


class CaptureAuditTests(unittest.TestCase):
    def entry(self, data):
        return {'repository': 'owner/repo', 'path': 'capture.bin', 'size': len(data),
                'sha256': hashlib.sha256(data).hexdigest(),
                'git_blob_sha1': hashlib.sha1(b'blob ' + str(len(data)).encode() + b'\0' + data).hexdigest()}

    def test_both_git_and_sha256_identity_verified(self):
        data = b'public fixture'
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'owner/repo/capture.bin'
            path.parent.mkdir(parents=True)
            path.write_bytes(data)
            self.assertEqual(read_artifact(root, self.entry(data)), data)
            for key, value in (('sha256', '0' * 64), ('git_blob_sha1', '0' * 40), ('size', 0)):
                entry = {**self.entry(data), key: value}
                with self.assertRaises(ValueError):
                    read_artifact(root, entry)

    def test_changed_cache_is_not_silently_reused(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / 'owner/repo/capture.bin'
            path.parent.mkdir(parents=True)
            path.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError, 'digest/size'):
                read_artifact(root, self.entry(b'original'))

    def test_paths_cannot_escape_cache(self):
        with tempfile.TemporaryDirectory() as directory:
            for path in ('../../../escape', '/absolute'):
                with self.assertRaisesRegex(ValueError, 'Unsafe'):
                    read_artifact(Path(directory), {**self.entry(b''), 'path': path})

    def test_runtime_extent_is_not_a_wire_checksum_verdict(self):
        result = log_summary(b'BUEIB' + bytes(111 * 2), 'BUEIB', 107)
        self.assertEqual(result['complete_records'], 2)
        self.assertEqual(result['trailing_bytes'], 0)
        self.assertIn('without corresponding requests', result['scope'])
        self.assertEqual(result['clean_reply_frames'], 0)
        result = log_summary(b'BUEIB' + bytes(112), 'BUEIB', 107)
        self.assertEqual(result['trailing_bytes'], 1)
        with self.assertRaises(ValueError):
            log_summary(b'BUE2D', 'BUEIB', 107)

    def test_search_catalog_and_report_scope_are_explicit(self):
        root = Path(__file__).resolve().parent
        catalog = json.loads((root / 'buell-capture-search.json').read_text())
        report = json.loads((root / 'buell-capture-evidence.json').read_text())
        self.assertEqual(len(catalog['repositories']), 34)
        self.assertTrue(all(not repo['tree_truncated'] for repo in catalog['repositories']))
        self.assertEqual(len(catalog['artifacts']), 58)
        self.assertEqual(report['artifacts_verified'], 58)
        self.assertTrue(report['owner_pair']['equal'])
        self.assertEqual(report['owner_pair']['crc32'], '3b54974e')
        self.assertFalse(report['firmware_completeness_proven'])
        self.assertFalse(report['recovery_validated'])
        self.assertTrue(any(row['status'] == 'error' for row in catalog['searches']))


if __name__ == '__main__':
    unittest.main()
