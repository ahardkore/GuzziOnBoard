"""Pinned offline A01 coverage and lossless-undo regressions."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

from honda_closure import (HERE, allowed_offsets, audit, changed_offsets,
                           numeric_change, pinned_modules)
from honda_undo import make_receipt, undo


class HondaClosureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with pinned_modules() as inputs:
            cls.report = audit(*inputs)

    def test_saved_evidence_matches_execution(self):
        self.assertEqual(self.report, json.loads((HERE / 'honda-closure-evidence.json').read_text()))

    def test_complete_bounded_census_not_full_family_claim(self):
        r = self.report
        self.assertEqual(r['definition']['tables'], 39)
        self.assertEqual(r['definition']['flags'], 1)
        self.assertEqual(r['definition']['patches'], 5)
        self.assertEqual(r['definition']['unsupported'], 0)
        self.assertEqual(r['case_results'], {'static_axis_not_editable': 24, 'synthetic_in_memory_pass': 216})
        self.assertTrue(r['offline_audit_cases_complete'])
        self.assertFalse(r['all_cells_exercised'])
        self.assertFalse(r['family_fully_closed'])

    def test_exact_undo_for_every_synthetic_case(self):
        passed = [r for r in self.report['synthetic_cases'] if r['result'] == 'synthetic_in_memory_pass']
        self.assertEqual(len(passed), 216)
        self.assertTrue(all(r['byte_exact_receipt_undo'] for r in passed))

    def test_lossy_reverse_engineering_values_are_not_hidden(self):
        lossy = [r for r in self.report['synthetic_cases'] if r.get('prechecksum_reverse_edit', {}).get('byte_exact') is False]
        self.assertEqual(len(lossy), 5)
        self.assertEqual({r['id'] for r in lossy}, {'0x3A59', '0x3A5A', '0x3A5B', '0x8B4'})
        self.assertTrue(all(r['byte_exact_receipt_undo'] for r in lossy))
        self.assertTrue(all(r['probe_selection']['unchanged_probe_steps'] for r in lossy))

    def test_all_expected_rejections(self):
        self.assertEqual(len(self.report['rejections']), 24)
        self.assertTrue(self.report['all_expected_rejections_observed'])
        self.assertTrue(all(r['rejected'] for r in self.report['rejections']))

    def test_warnings_not_discarded(self):
        validation = self.report['structural_validation']
        self.assertEqual(validation['fatal'], 0)
        self.assertEqual(validation['warnings'], 481)
        self.assertEqual(validation['render_errors'], [])
        self.assertEqual(validation['findings_by_check']['overlap'], 477)
        self.assertEqual(self.report['definition']['region_size'], 0x3ffff)
        self.assertEqual(self.report['definition']['actual_image_size'], 0x40000)

    def test_no_execution_or_readiness_overclaim(self):
        for key in ('tune_exported', 'hardware_identity_verified', 'programming_established',
                    'recovery_established', 'application_integration', 'calibration_semantics_verified'):
            self.assertIs(self.report[key], False)

    def test_private_package_cleanup(self):
        before = set(sys.modules)
        with pinned_modules() as (pkg, _, _):
            name = pkg.__name__
            self.assertIn(name + '.maps', sys.modules)
        self.assertFalse(any(k == name or k.startswith(name + '.') for k in sys.modules))
        self.assertEqual({k for k in sys.modules if k.startswith('_honda_audit_')},
                         {k for k in before if k.startswith('_honda_audit_')})

    def test_tampered_code_rejects_before_execution(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'ahardkore/GuzziOnBoard/guzzionboard/resources.py'
            p.parent.mkdir(parents=True)
            p.write_text('raise RuntimeError("must never run")')
            with self.assertRaisesRegex(ValueError, 'artifact identity mismatch'):
                with pinned_modules(Path(tmp)):
                    self.fail('unverified code executed')

    def test_patch_scopes_are_entry_owned_not_concatenated(self):
        entries = [{'image_offset': '0x10', 'after_hex': '0102'},
                   {'image_offset': '0x30', 'after_hex': '03'}]
        self.assertEqual(allowed_offsets([{'entries': entries}]), {16, 17, 48})
        with self.assertRaises(ValueError):
            changed_offsets(b'a', b'ab')


class HondaUndoTests(unittest.TestCase):
    def setUp(self):
        self.source = b'abcdefghij'
        self.candidate = b'aBCdefgHIj'
        self.receipt = make_receipt(self.source, self.candidate, {1, 2, 7, 8})

    def test_exact_restore_without_mutation(self):
        before = copy.deepcopy(self.receipt)
        self.assertEqual(undo(self.candidate, self.receipt), self.source)
        self.assertEqual(self.receipt, before)
        self.assertEqual(len(self.receipt['spans']), 2)

    def test_extent_noop_and_scope_reject(self):
        for candidate, scope in ((b'a', set()), (self.source, set()), (self.candidate, {1})):
            with self.assertRaises(ValueError):
                make_receipt(self.source, candidate, scope)

    def test_changed_candidate_even_outside_spans_rejects(self):
        changed = b'Z' + self.candidate[1:]
        with self.assertRaises(ValueError):
            undo(changed, self.receipt)

    def test_omitted_span_rejects(self):
        receipt = copy.deepcopy(self.receipt)
        receipt['spans'].pop()
        with self.assertRaisesRegex(ValueError, 'source digest'):
            undo(self.candidate, receipt)

    def test_bad_order_overlap_bounds_and_types(self):
        variants = []
        swapped = copy.deepcopy(self.receipt)
        swapped['spans'].reverse()
        variants.append(swapped)
        for offset in (-1, True, 100, '1'):
            receipt = copy.deepcopy(self.receipt)
            receipt['spans'][0]['offset'] = offset
            variants.append(receipt)
        for field, value in [('before_hex', 'aa'), ('after_hex', 'zz'), ('before_hex', '')]:
            receipt = copy.deepcopy(self.receipt)
            receipt['spans'][0][field] = value
            variants.append(receipt)
        for receipt in variants:
            with self.subTest(receipt=receipt), self.assertRaises(ValueError):
                undo(self.candidate, receipt)

    def test_tampered_old_bytes_rejects_source_digest(self):
        receipt = copy.deepcopy(self.receipt)
        receipt['spans'][0]['before_hex'] = '0000'
        with self.assertRaisesRegex(ValueError, 'source digest'):
            undo(self.candidate, receipt)

    def test_optimistic_span_guard(self):
        receipt = copy.deepcopy(self.receipt)
        receipt['spans'][0]['after_hex'] = '0000'
        with self.assertRaisesRegex(ValueError, 'span candidate'):
            undo(self.candidate, receipt)


if __name__ == '__main__':
    unittest.main()
