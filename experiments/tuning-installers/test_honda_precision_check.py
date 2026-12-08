"""Candidate revision closes zero/absence distinction without rewriting history."""
import difflib
import hashlib
import json
from pathlib import Path
import unittest

from honda_closure import DEFAULT_CACHE, HERE, pinned_modules
from honda_precision_check import check
from honda_precision_fix import (CANDIDATE_SHA256, ORIGINAL_SHA256, REVISION,
                                 candidate_bytes)


def fixture(precision):
    token = '' if precision is None else f'<decimalpl>{precision}</decimalpl>'
    return f'''<XDFFORMAT version="1.60"><XDFHEADER><deftitle>Precision fixture</deftitle>
    <DEFAULTS datasizeinbits="8" signed="0" lsbfirst="0" float="0"/></XDFHEADER>
    <XDFTABLE uniqueid="0x1"><title>Table</title>
    <XDFAXIS id="x"><indexcount>1</indexcount></XDFAXIS>
    <XDFAXIS id="y"><indexcount>1</indexcount></XDFAXIS>
    <XDFAXIS id="z"><EMBEDDEDDATA mmedaddress="0" mmedelementsizebits="8"/>
    {token}<MATH equation="X/3"/></XDFAXIS></XDFTABLE>
    <XDFCONSTANT uniqueid="0x2"><title>Constant</title>
    <EMBEDDEDDATA mmedaddress="1" mmedelementsizebits="8"/>
    {token}<MATH equation="X/3"/></XDFCONSTANT></XDFFORMAT>'''


class PrecisionCandidateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = check()

    def test_recomputed_candidate_evidence(self):
        self.assertEqual(self.report, json.loads((HERE / 'honda-precision-evidence.json').read_text()))

    def test_gap_closed_and_cache_unchanged(self):
        self.assertTrue(self.report['declared_zero_precision_gap_closed_in_candidate'])
        self.assertTrue(self.report['historical_cache_unchanged'])
        self.assertEqual(self.report['historical_maps_sha256'], ORIGINAL_SHA256)
        self.assertEqual(self.report['candidate_maps_sha256'], CANDIDATE_SHA256)
        self.assertNotEqual(ORIGINAL_SHA256, CANDIDATE_SHA256)
        self.assertFalse(self.report['upstream_repository_modified'])
        self.assertFalse(self.report['application_integrated'])

    def test_exact_981_render_changes_and_declared_values(self):
        rows = self.report['render_comparison']
        self.assertEqual(len(rows), 39)
        self.assertTrue(all(r['declared_precision_preserved'] for r in rows))
        self.assertEqual(sum(r['historical_declared_render_mismatches'] for r in rows), 981)
        self.assertEqual(sum(r['corrected_declared_render_mismatches'] for r in rows), 0)
        self.assertEqual({r['id']: r['rendered_cells_changed'] for r in rows if r['rendered_cells_changed']},
                         {'0x6AEC': 247, '0x18F0': 734})

    def test_candidate_all_cell_engineering_and_storage(self):
        e = self.report['engineering']
        self.assertEqual(e['owner_element_counts'], {'data': 29762, 'axis': 2003})
        self.assertEqual(e['arrays_exercised'], 105)
        self.assertEqual(e['global_oracle_raw_mismatches'], 0)
        self.assertEqual(e['precision_findings'], [])
        self.assertTrue(e['definition_precision_preserved'])
        self.assertTrue(e['all_candidates_exact_receipt_undo'])
        self.assertEqual(e['reverse_original_display_nonidentical_elements'], 2627)
        self.assertEqual(e['preview_blockers'], ['display_value_reversal_not_byte_exact'])
        s = self.report['storage_summary']
        self.assertTrue(s['all_declared_raw_cells_exercised'])
        self.assertEqual(s['expected_boundary_rejections'], 840)

    def test_historical_regression_still_reproduces_zero_loss(self):
        with pinned_modules() as (pkg, _, _):
            xdf = pkg.maps.XdfFile.from_string(fixture('0'))
            self.assertIsNone(xdf.tables[0].decimalpl)
            self.assertIsNone(xdf.constants[0].decimalpl)
            self.assertEqual(xdf.tables[0].values(b'\2\2', 0, little_endian=False), [[2/3]])

    def test_zero_missing_empty_and_positive_precision_remain_distinct(self):
        with pinned_modules(maps_revision=REVISION) as (pkg, _, _):
            for token, expected in [('0', 0), (None, None), ('', None), ('1', 1), ('2', 2)]:
                xdf = pkg.maps.XdfFile.from_string(fixture(token))
                self.assertEqual(xdf.tables[0].decimalpl, expected)
                self.assertEqual(xdf.constants[0].decimalpl, expected)
                wanted = 2/3 if expected is None else round(2/3, expected)
                self.assertEqual(xdf.tables[0].values(b'\2\2', 0, little_endian=False), [[wanted]])
                self.assertEqual(xdf.constants[0].value(b'\2\2', 1, little_endian=False), wanted)
                self.assertEqual(xdf.constants[0].as_dict(b'\2\2', 1, little_endian=False)['value'], wanted)

    def test_zero_precision_actual_edit_matches_render(self):
        with pinned_modules(maps_revision=REVISION) as (pkg, _, _):
            xdf = pkg.maps.XdfFile.from_string(fixture('0'))
            for kind, ident, offset in [('table', '0x1', 0), ('constant', '0x2', 1)]:
                change = {'kind': kind, 'id': ident, 'expected_raw': 2, 'value': 2}
                if kind == 'table':
                    change.update(row=0, col=0)
                edited, applied = xdf.apply_changes(b'\2\2', [change], address_base=0)
                self.assertEqual(edited[offset], 5)
                self.assertEqual(applied[0]['after'], 2)
                self.assertEqual(xdf.render(edited, address_base=0)['errors'], [])

    def test_unreviewed_source_or_revision_rejects(self):
        with self.assertRaisesRegex(ValueError, 'exact reviewed'):
            candidate_bytes(b'print("must not run")')
        with self.assertRaisesRegex(ValueError, 'unreviewed map-module revision'):
            with pinned_modules(maps_revision='arbitrary'):
                self.fail('unreviewed revision executed')

    def test_patch_is_exact_candidate_diff(self):
        path = DEFAULT_CACHE / 'ahardkore/GuzziOnBoard/guzzionboard/maps.py'
        original = path.read_bytes()
        candidate = candidate_bytes(original)
        diff = ''.join(difflib.unified_diff(original.decode().splitlines(True),
                                          candidate.decode().splitlines(True),
                                          fromfile='a/guzzionboard/maps.py', tofile='b/guzzionboard/maps.py'))
        self.assertEqual(diff, (HERE / 'honda-zero-precision.patch').read_text())
        self.assertEqual(hashlib.sha256(path.read_bytes()).hexdigest(), ORIGINAL_SHA256)
        self.assertEqual(hashlib.sha256(candidate).hexdigest(), CANDIDATE_SHA256)

    def test_no_vendor_or_ecu_readiness_claim(self):
        for flag in ('vendor_gui_parity_established', 'tune_exported', 'programming_established',
                     'recovery_established'):
            self.assertIs(self.report[flag], False)
        self.assertFalse(self.report['engineering']['engineering_preview_approved'])


if __name__ == '__main__':
    unittest.main()
