"""Synthetic transaction-state coverage, explicitly not physical ECU validation."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

from buell_transaction_sim import MemoryModel, matrix, run_case, transact


class TransactionSimulationTests(unittest.TestCase):
    def test_happy_path_requires_full_observation(self):
        case = run_case('none')
        self.assertEqual(case['host_status'], 'verified_in_model')
        self.assertEqual(case['confirmed_offsets'], [2, 7, 13])
        self.assertTrue(case['model_oracle_target_equal'])

    def test_changed_preimage_rejects_before_any_attempt(self):
        case = run_case('preimage_changed')
        self.assertEqual(case['host_status'], 'rejected')
        self.assertEqual(case['attempted_offsets'], [])

    def test_timeout_after_mutation_is_not_retried_or_called_success(self):
        for at in range(3):
            case = run_case('timeout_after_write', at)
            self.assertEqual(case['host_status'], 'unverified')
            self.assertEqual(len(case['attempted_offsets']), at + 1)
            self.assertEqual(len(case['confirmed_offsets']), at)

    def test_timeout_before_first_write_keeps_original(self):
        case = run_case('timeout_before_write')
        self.assertTrue(case['model_oracle_original_equal'])
        self.assertEqual(case['host_status'], 'unverified')

    def test_power_cut_does_not_fabricate_rollback_or_recovery(self):
        case = run_case('power_cut_after_write', 1)
        self.assertFalse(case['model_oracle_original_equal'])
        self.assertFalse(case['model_oracle_target_equal'])
        self.assertEqual(case['host_status'], 'unverified')
        self.assertEqual(case['attempted_offsets'], [2, 7])

    def test_positive_write_ack_is_not_readback_proof(self):
        for fault in ('drop_write', 'wrong_readback'):
            case = run_case(fault)
            self.assertEqual(case['host_status'], 'unverified')
            self.assertEqual(case['confirmed_offsets'], [])

    def test_cancellation_before_next_write_stops_attempts(self):
        for at in range(3):
            case = run_case('cancel_before_write', at)
            self.assertEqual(case['host_status'], 'cancelled')
            self.assertEqual(len(case['attempted_offsets']), at)

    def test_late_cancellation_is_not_success_even_if_memory_matches(self):
        case = run_case('cancel_before_final_check')
        self.assertEqual(case['host_status'], 'cancelled')
        self.assertTrue(case['model_oracle_target_equal'])

    def test_final_read_failure_and_unrelated_change_block_success(self):
        for fault in ('final_read_error', 'late_external_change'):
            case = run_case(fault)
            self.assertEqual(case['host_status'], 'unverified')
            self.assertEqual(case['confirmed_offsets'], [2, 7, 13])

    def test_forged_observations_expose_remaining_authority_gap(self):
        case = run_case('forged_reads')
        self.assertEqual(case['host_status'], 'verified_in_model')
        self.assertTrue(case['model_oracle_original_equal'])
        self.assertTrue(case['observational_gap'])
        # This is an expected counterexample, not an assertion of safety.

    def test_inputs_stay_immutable_and_malformed_extents_fail(self):
        before, after = b'abc', b'axc'
        model = MemoryModel(before, after)
        transact(model, before, after)
        self.assertEqual(before, b'abc')
        for fault, at in (('unknown', 0), ('none', True), ('none', -1)):
            with self.assertRaises(ValueError):
                MemoryModel(before, after, fault, at)
        for target in (b'', b'ab', bytearray(b'abc')):
            with self.assertRaises(ValueError):
                transact(model, before, target)

    def test_matrix_and_actual_cli_match_saved_report(self):
        here = Path(__file__).resolve().parent
        expected = json.loads((here / 'buell-transaction-simulation.json').read_text())
        self.assertEqual(matrix(), expected)
        self.assertEqual(expected['case_count'], 24)
        self.assertEqual(expected['observational_gaps'], 1)
        self.assertFalse(expected['hardware_validation_claimed'])
        result = subprocess.run([sys.executable, str(here / 'buell_transaction_sim.py'),
                                 '--check', str(here / 'buell-transaction-simulation.json')],
                                capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == '__main__':
    unittest.main()
