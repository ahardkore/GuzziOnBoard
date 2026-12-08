"""Offline observations and adversarial non-authority checks."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from multifamily_check import (DEFAULT_CACHE, HERE, check, confined, honda_image,
                               honda_log, suzuki_phases, verified)


class MultiFamilyTests(unittest.TestCase):
    def test_pinned_evidence(self):
        manifest = json.loads((HERE / 'multifamily-inputs.json').read_text())
        result = check(manifest, DEFAULT_CACHE)
        self.assertEqual(result, json.loads((HERE / 'multifamily-evidence.json').read_text()))
        self.assertEqual(result['verified_artifacts'], 41)
        self.assertEqual(len(result['observations']), 13)
        for key in ('upstream_code_executed', 'serial_or_can_access',
                    'programming_established', 'recovery_established', 'all_family_gaps_closed'):
            self.assertIs(result[key], False)

    def test_no_writes_to_honda_input(self):
        data = bytearray(0x40000)
        before = bytes(data)
        result = honda_image(data)
        self.assertEqual(data, before)
        self.assertEqual(result['synthetic_single_byte_mutation_sum8'], 1)

    def test_checksum_collision_is_not_identity(self):
        a = bytes(0x40000)
        b = bytearray(a)
        b[4], b[5] = 1, 255
        self.assertEqual(honda_image(a)['whole_image_sum8'], honda_image(b)['whole_image_sum8'])
        self.assertNotEqual(a, b)

    def test_wrong_image_extent(self):
        for size in (0, 0x3ffff, 0x40001):
            with self.assertRaises(ValueError):
                honda_image(bytes(size))

    def test_zero_filler_never_establishes_suzuki_framing(self):
        result = suzuki_phases(bytes(80))
        self.assertEqual(result['phases'][0]['all_zero_blocks'], 10)
        self.assertEqual(result['phases'][0]['nonzero_sum8_zero_blocks'], 0)
        self.assertIsNone(result['selected_phase'])
        self.assertFalse(result['framing_established'])

    def test_all_rotations_can_pass(self):
        result = suzuki_phases(bytes.fromhex('ff dd 00 fc 40 00 00 e8') * 10)
        for phase in result['phases']:
            self.assertEqual(phase['sum8_zero_blocks'], phase['complete_blocks'])
        self.assertFalse(result['framing_established'])

    def test_partial_capture_and_bad_sum_preserved(self):
        result = suzuki_phases(b'\1' + bytes(9))['phases'][0]
        self.assertEqual(result['complete_blocks'], 1)
        self.assertEqual(result['sum8_zero_blocks'], 0)
        self.assertEqual(result['trailing_bytes'], 2)
        self.assertEqual(suzuki_phases(b'')['phases'][7]['complete_blocks'], 0)

    def test_honda_full_frame_and_payload_are_separate(self):
        result = honda_log('INIT OK: 02 04 00 FA\nrpm=1450 | raw 05 AA 19 00 FF FF 89 46 2F 73 91 02 83 9E 7C 00 00 00 00\n')
        self.assertEqual(result['explicit_full_frames'], 1)
        self.assertEqual(result['table17_logged_payloads'], 1)
        self.assertEqual(result['payload_rpm_disagreements'], 0)
        self.assertFalse(result['payload_checksum_checked'])

    def test_honda_corruption_reported(self):
        result = honda_log('Table 17 -> 02 05 00 FA\nrpm=10 | raw 00 01\n')
        self.assertEqual(result['full_frame_length_failures'], 1)
        self.assertEqual(result['full_frame_checksum_failures'], 1)
        self.assertEqual(result['payload_length_failures'], 1)
        self.assertEqual(result['payload_rpm_disagreements'], 1)

    def test_honda_no_capture_not_success(self):
        result = honda_log('INIT FAIL, code=0\nEcho mismatch: sent FE\n')
        self.assertEqual(result['explicit_full_frames'], 0)
        self.assertEqual(result['init_failure_lines'], 1)
        self.assertEqual(result['echo_mismatch_lines'], 1)

    def test_unsafe_paths_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / 'cache'
            root.mkdir()
            for name in ('../x', '/etc/passwd', 'C:x', 'a\\b'):
                with self.assertRaises(ValueError):
                    confined(root, name)
            (root / 'link').symlink_to(Path(tmp))
            with self.assertRaises(ValueError):
                confined(root, 'link/outside')

    def test_tampered_blob_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root / 'owner/repo/file'
            path.parent.mkdir(parents=True)
            path.write_bytes(b'abc')
            entry = {'repository': 'owner/repo', 'commit': 'a'*40, 'path': 'file', 'size': 3,
                     'sha256': hashlib.sha256(b'abc').hexdigest(),
                     'git_blob_sha1': hashlib.sha1(b'blob 3\0abc').hexdigest()}
            self.assertEqual(verified(entry, root), b'abc')
            path.write_bytes(b'abd')
            with self.assertRaises(ValueError):
                verified(entry, root)
            entry['repository'] = '../repo'
            with self.assertRaises(ValueError):
                verified(entry, root)

    def test_duplicate_manifest_rejected(self):
        entry = json.loads((HERE / 'multifamily-inputs.json').read_text())[0]
        with self.assertRaisesRegex(ValueError, 'duplicate artifact'):
            check([entry, entry], DEFAULT_CACHE)


if __name__ == '__main__':
    unittest.main()
