"""Pinned blob and diagnostic-log consistency, not ECU or scaling validation."""
import copy
import json
from pathlib import Path
import unittest

from marelli_repo_check import MAX_LOG_BYTES, check, log_summary

HERE = Path(__file__).resolve().parent
CACHE = HERE.parents[1] / '_reference/tuning/repo-gap-search/downloads'
HEADER = b'Time_s,Cycle,Cmd,Reply\n'
ROW = b'0.302,0,022130,0461301234||>\n'


class MarelliRepoCheckTests(unittest.TestCase):
    def test_real_selected_blobs_and_log_match_saved_evidence(self):
        manifest = json.loads((HERE / 'marelli-repo-inputs.json').read_text())
        result = check(manifest, CACHE)
        self.assertEqual(result, json.loads((HERE / 'marelli-repo-evidence.json').read_text()))
        self.assertEqual(result['verified_artifacts'], 20)
        self.assertEqual(result['log']['records'], 16554)
        self.assertEqual(len(result['log']['channels']), 13)
        self.assertFalse(result['log']['ecu_identity_authenticated'])

    def test_raw_value_not_inferred_scaled_value(self):
        result = log_summary(HEADER + ROW)
        self.assertEqual(result['channels']['0x30'], {'records': 1, 'minimum_raw_be16': 0x1234,
                                                   'maximum_raw_be16': 0x1234})
        self.assertFalse(result['channel_scalings_verified'])
        self.assertFalse(result['bus_identifiers_present'])

    def test_reply_echo_and_declared_lengths_must_match(self):
        for altered in (ROW.replace(b'046130', b'046131'), ROW.replace(b'022130', b'032130'),
                        ROW.replace(b'046130', b'056130'), ROW.replace(b'1234', b'123456'),
                        ROW.replace(b'||>', b' NO DATA'), ROW.replace(b'046130', b'047F21')):
            with self.subTest(row=altered), self.assertRaises(ValueError):
                log_summary(HEADER + altered)

    def test_time_reversal_retained_not_hidden(self):
        result = log_summary(HEADER + ROW + ROW.replace(b'0.302', b'0.100'))
        self.assertEqual(result['backwards_timestamp_steps'], 1)

    def test_invalid_time_cycle_and_csv_shape_reject(self):
        for altered in (ROW.replace(b'0.302', b'NaN'), ROW.replace(b'0.302', b'Infinity'),
                        ROW.replace(b'0.302', b'-1'), ROW.replace(b',0,', b',x,'),
                        ROW.replace(b'\n', b',extra\n'), b'0.302,0,022130\n'):
            with self.subTest(row=altered), self.assertRaises(ValueError):
                log_summary(HEADER + altered)

    def test_bounded_complete_nonempty_input_required(self):
        for data in (HEADER, b'', b'x' * (MAX_LOG_BYTES + 1), bytearray(HEADER + ROW)):
            with self.assertRaises(ValueError):
                log_summary(data)

    def test_duplicate_manifest_and_missing_log_reject(self):
        manifest = json.loads((HERE / 'marelli-repo-inputs.json').read_text())
        candidate = copy.deepcopy(manifest)
        candidate['artifacts'].append(candidate['artifacts'][0])
        with self.assertRaisesRegex(ValueError, 'Duplicate'):
            check(candidate, CACHE)
        with self.assertRaisesRegex(ValueError, 'Missing'):
            check({'artifacts': []}, CACHE)


if __name__ == '__main__':
    unittest.main()
