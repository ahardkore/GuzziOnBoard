"""Captured diagnostics stay distinct from simulated programming evidence."""
import json
import unittest

from honda_contract_search import CACHE, HERE, check, inspect_capture


class HondaContractSearchTests(unittest.TestCase):
    def test_all_pinned_artifacts_and_saved_observations(self):
        manifest = json.loads((HERE / 'honda-contract-inputs.json').read_text())
        result = check(manifest)
        self.assertEqual(result, json.loads((HERE / 'honda-contract-evidence.json').read_text()))
        self.assertEqual(result['verified_artifacts'], 26)
        self.assertEqual(len(result['pinned_repositories']), 9)
        self.assertEqual([c['observations']['valid_type02_envelopes'] for c in result['captures']], [760, 1382])
        self.assertEqual(sum(c['observations']['valid_type02_envelopes'] for c in result['captures']), 2142)
        self.assertTrue(all(not c['observations']['rejected_records'] for c in result['captures']))
        self.assertTrue(all(c['observations']['type7e_or_0e_candidates'] == 0 for c in result['captures']))
        for key in ('downloaded_code_executed', 'serial_or_ecu_access', 'a01_programming_contract_closed',
                    'a01_recovery_contract_closed', 'absence_means_global_nonexistence'):
            self.assertFalse(result[key])

    def test_fork_blob_identity_not_independent_evidence(self):
        result = json.loads((HERE / 'honda-contract-evidence.json').read_text())
        groups = result['identical_blob_groups']
        self.assertEqual(len(groups), 1)
        self.assertEqual({e['repository'] for e in groups[0]},
                         {'Adeen117/HondaECU', 'aeaphichart/HondaECU-1', 'Cyclegadget/HONDAECU_2.1'})

    def test_opaque_timestamps_and_observed_table(self):
        r = inspect_capture('04:31:53.0164 020B71D18300000000002E\n')
        self.assertEqual(r['table71_ids'], {'d1': 1})
        self.assertEqual(r['first_timestamp_text'], '04:31:53.0164')
        self.assertFalse(r['timestamp_units_interpreted'])
        self.assertFalse(r['a01_programming_evidence'])
        self.assertFalse(r['complete_request_response_pairs_established'])

    def test_corrupt_checksum_record_preserved(self):
        r = inspect_capture('04:31:53.0164 020B71D18300000000002F\n')
        self.assertEqual(r['valid_type02_envelopes'], 0)
        self.assertEqual(r['rejected_records'], [{'line': 1, 'reason': 'frame checksum mismatch'}])

    def test_malformed_records_not_silently_skipped(self):
        r = inspect_capture('nonsense\n04:31:53.0164 0\n\n')
        self.assertEqual(len(r['rejected_records']), 2)
        self.assertEqual(r['blank_lines'], 1)
        self.assertEqual(r['timestamped_records'], 0)

    def test_write_type_candidate_not_diagnostic_or_programming_proof(self):
        r = inspect_capture('04:31:53.0164 0E050600E7\n')
        self.assertEqual(r['type7e_or_0e_candidates'], 1)
        self.assertEqual(r['valid_type02_envelopes'], 0)
        self.assertEqual(len(r['rejected_records']), 1)
        self.assertFalse(r['a01_programming_evidence'])

    def test_backstep_reported_without_midnight_guess(self):
        r = inspect_capture('23:59:59.0999 020400FA\n00:00:00.0000 020400FA\n')
        self.assertEqual(r['lexical_timestamp_backsteps'], 1)
        self.assertFalse(r['timestamp_units_interpreted'])

    def test_no_records_is_not_positive_evidence(self):
        r = inspect_capture('')
        self.assertEqual(r['valid_type02_envelopes'], 0)
        self.assertIsNone(r['first_timestamp_text'])
        self.assertFalse(r['a01_programming_evidence'])

    def test_duplicate_or_mixed_commit_manifest_rejected(self):
        entry = json.loads((HERE / 'honda-contract-inputs.json').read_text())[0]
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            check([entry, entry])
        other = {**entry, 'commit': '0'*40, 'path': 'other'}
        with self.assertRaisesRegex(ValueError, 'multiple commits'):
            check([entry, other])


if __name__ == '__main__':
    unittest.main()
