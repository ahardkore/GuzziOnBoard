"""Source provenance and explicit hypothetical replay, never physical ECU tests."""
import json
from pathlib import Path
import unittest

from buell_repo_check import ChunkState, check, chunk_ranges, consistency_model, selected_method_checks
from buell_snapshot import snapshot_layout
from test_buell_snapshot import INVENTORY

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


class BuellRepoCheckTests(unittest.TestCase):
    def test_actual_pinned_sources_and_replay_match_saved_evidence(self):
        result = check(json.loads((HERE / 'buell-repo-inputs.json').read_text()),
                       ROOT / '_reference/tuning/buell-gap-search/downloads',
                       json.loads((HERE / 'buell-capture-search.json').read_text()),
                       ROOT / '_reference/tuning/buell-search/downloads', INVENTORY)
        self.assertEqual(result, json.loads((HERE / 'buell-repo-evidence.json').read_text()))
        self.assertEqual(result['verified_source_artifacts'], 26)
        self.assertEqual(result['consistency_model']['chunks'], 80)
        boundary = result['selected_method_checks']
        self.assertEqual(boundary['short_reply_zero_filled_bytes'], 1)
        self.assertEqual(boundary['short_reply_returned_full_length'], 1206)
        self.assertEqual(boundary['oversized_write_chunk_lengths'], [17])
        self.assertTrue(boundary['outside_safe_zone_verified_true_without_full_image_equality'])
        self.assertFalse(boundary['serial_or_ecu_access'])
        self.assertFalse(result['recovery_established'])
        self.assertFalse(result['consistency_model']['upstream_runtime_reproduced'])

    def test_unreviewed_selected_code_rejects_before_compilation(self):
        from unittest.mock import patch
        with patch('builtins.compile') as compile_source:
            with self.assertRaisesRegex(ValueError, 'Unreviewed'):
                selected_method_checks(b'raise RuntimeError()', None)
            compile_source.assert_not_called()

    def test_equal_pair_confirms_but_not_authenticates(self):
        state = ChunkState()
        self.assertEqual(state.observe(b'A'), 'pending')
        self.assertEqual(state.observe(b'A'), 'confirmed')
        self.assertTrue(state.confirmed)
        with self.assertRaises(ValueError):
            state.observe(b'B')

    def test_transient_change_requires_consecutive_equality(self):
        state = ChunkState()
        self.assertEqual([state.observe(x) for x in (b'A', b'B', b'A', b'A')],
                         ['pending', 'pending', 'pending', 'confirmed'])
        self.assertEqual(state.reads, 4)

    def test_six_different_observations_unstable_but_sixth_equal_confirms(self):
        state = ChunkState()
        result = [state.observe(bytes([i])) for i in range(6)]
        self.assertEqual(result[-1], 'unstable')
        self.assertFalse(state.confirmed)
        state = ChunkState()
        for i in range(5):
            state.observe(bytes([i]))
        self.assertEqual(state.observe(b'\x04'), 'confirmed')

    def test_all_layouts_have_exact_nonoverlapping_chunk_coverage(self):
        for selector in INVENTORY['selectors']:
            plan = snapshot_layout(selector['raw']['name'] + ' REPLAY', INVENTORY)
            ranges = chunk_ranges(plan)
            offsets = [i for start, size in ranges for i in range(start, start + size)]
            self.assertEqual(sorted(offsets), list(range(plan.length)))
            for page, offset, length in plan.regions:
                selected = [(o, n) for o, n in ranges if offset <= o < offset + length]
                self.assertTrue(all(n <= (1 if page == 0 else 16) for _, n in selected))
                self.assertEqual(sum(n for _, n in selected), length)

    def test_hypothetical_mixed_generation_model_all_selectors(self):
        for selector in INVENTORY['selectors']:
            plan = snapshot_layout(selector['raw']['name'] + ' REPLAY', INVENTORY)
            result = consistency_model(bytes(plan.length), plan)
            self.assertTrue(result['all_chunks_confirmed'])
            self.assertTrue(result['hybrid_differs_from_generation_a'])
            self.assertTrue(result['hybrid_differs_from_generation_b'])
            self.assertTrue(result['fresh_full_pass_against_b_would_differ'])
            self.assertFalse(result['actual_second_capture'])

    def test_bad_extent_and_mutable_or_empty_chunks_reject(self):
        plan = snapshot_layout('BUEIB REPLAY', INVENTORY)
        for image in (b'', bytes(plan.length - 1), bytes(plan.length + 1), bytearray(plan.length)):
            with self.assertRaises(ValueError):
                consistency_model(image, plan)
        for chunk in (b'', bytearray(b'A')):
            with self.assertRaises(ValueError):
                ChunkState().observe(chunk)


if __name__ == '__main__':
    unittest.main()
