"""Finite-domain oracle and full original-cell engineering probe regressions."""
import json
import unittest

from honda_closure import HERE, numeric_change, pinned_modules
from honda_engineering_audit import audit, domain, forward, nearest_raw, probe_request


class OracleTests(unittest.TestCase):
    def test_explicit_equations_and_unknown_rejection(self):
        self.assertEqual(forward('X', 20), 20)
        self.assertEqual(forward('X >> 4', 31), 1)
        self.assertEqual(forward('(X/255)*100', 255), 100)
        self.assertEqual(forward('X/16', 32), 2)
        self.assertAlmostEqual(forward('X/7.99', 799), 100)
        self.assertEqual(forward('(250*X/799)+10', 799), 260)
        self.assertAlmostEqual(forward('(X*0.08829398)-14.91206232', 340), 15.10789088)
        with self.assertRaises(ValueError):
            forward('X+unreviewed', 1)

    def test_nearest_matches_exhaustive_small_domain(self):
        for equation in ('X', '(X/255)*100', 'X >> 4'):
            values = domain(equation, 8, None)
            for prior in (0, 1, 15, 16, 127, 254, 255):
                for wanted in (values[0], values[-1], 0.5, 10, 32.1, 120):
                    expected = min(range(256), key=lambda raw: (abs(values[raw]-wanted), abs(raw-prior), raw))
                    self.assertEqual(nearest_raw(values, wanted, prior), expected)

    def test_plateau_prior_clamping_and_reverse_loss(self):
        values = domain('X >> 4', 16, None)
        wanted, raw = probe_request(values, 4720)
        self.assertEqual((wanted, raw), (296, 4736))
        self.assertEqual(nearest_raw(values, values[4720], raw), 4735)
        self.assertNotEqual(nearest_raw(values, values[4720], raw), 4720)

    def test_upper_endpoint_probe_goes_down(self):
        values = domain('X', 8, None)
        self.assertEqual(probe_request(values, 255), (254, 254))
        with self.assertRaises(ValueError):
            probe_request((1, 1), 0)

    def test_bad_oracle_requests_reject(self):
        for wanted, prior in ((float('nan'), 0), (float('inf'), 0), (0, -1), (0, 256)):
            with self.assertRaises(ValueError):
                nearest_raw(domain('X', 8, None), wanted, prior)
        with self.assertRaises(ValueError):
            domain('X', 32, None)


class FullEngineeringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with pinned_modules() as inputs:
            cls.report = audit(*inputs)

    def test_saved_full_execution(self):
        self.assertEqual(self.report, json.loads((HERE / 'honda-engineering-evidence.json').read_text()))

    def test_every_original_scalar_has_an_applied_engineering_probe(self):
        r = self.report
        self.assertEqual(r['arrays_exercised'], 105)
        self.assertEqual(r['owner_element_counts'], {'data': 29762, 'axis': 2003})
        self.assertTrue(all(a['all_requests_applied'] for a in r['arrays']))
        self.assertEqual(sum(a['elements'] for a in r['arrays']), 31765)

    def test_actual_encodings_match_independent_global_domain_oracle(self):
        self.assertEqual(self.report['global_oracle_raw_mismatches'], 0)
        self.assertEqual(self.report['global_oracle_strictly_better_rank'], 0)
        self.assertTrue(all(a['matches_global_reference_bytes'] for a in self.report['arrays']))
        self.assertTrue(all(a['checksum_valid'] and a['exact_receipt_undo'] for a in self.report['arrays']))

    def test_all_cell_reverse_precision_loss_is_not_hidden(self):
        self.assertEqual(self.report['reverse_original_display_nonidentical_elements'], 1316)
        affected = [a for a in self.report['arrays'] if a['reverse_original_display_nonidentical_elements']]
        self.assertEqual(len(affected), 14)
        self.assertTrue(all(a['role'] == 'data' for a in affected))
        self.assertTrue(self.report['all_candidates_exact_receipt_undo'])

    def test_zero_precision_normalization_is_not_approval(self):
        findings = self.report['precision_findings']
        self.assertEqual(len(findings), 25)
        self.assertTrue(all(f['declared_precision'] == 0 and f['upstream_precision'] is None for f in findings))
        self.assertFalse(self.report['definition_precision_preserved'])
        self.assertEqual(self.report['original_cells_affected_by_zero_precision_normalization'], 981)
        self.assertEqual({f['id']: f['original_cells_differing_under_declared_rounding'] for f in findings
                          if f['original_cells_differing_under_declared_rounding']},
                         {'0x6AEC': 247, '0x18F0': 734})
        self.assertEqual(set(self.report['preview_blockers']),
                         {'declared_zero_precision_not_preserved', 'display_value_reversal_not_byte_exact'})
        self.assertFalse(self.report['engineering_preview_approved'])

    def test_readiness_and_exhaustiveness_limits(self):
        for key in ('all_engineering_values_exercised', 'independent_single_cell_plans_exercised',
                    'tune_exported', 'calibration_semantics_verified', 'ecu_access',
                    'programming_established', 'recovery_established'):
            self.assertIs(self.report[key], False)

    def test_shared_axis_overlap_is_rejected_and_source_unchanged(self):
        with pinned_modules() as (pkg, xdf, image):
            first = xdf.tables[0]
            second = next(t for t in xdf.tables[1:] if t.x.embedded and
                          t.x.embedded.address == first.x.embedded.address)
            a = numeric_change(pkg, xdf, image, first, axis='x')
            b = numeric_change(pkg, xdf, image, second, axis='x')
            source = pkg.firmware.FirmwareImage(data=image)
            with self.assertRaisesRegex(pkg.maps.XdfError, 'overlapping byte writes'):
                xdf.apply_changes(source, [a, b], address_base=0)
            self.assertEqual(source.data, image)
            edited, applied = xdf.apply_changes(source, [a], address_base=0)
            other_raw = second.x.embedded.read(edited, second.x.embedded.address, little_endian=False)[0]
            self.assertEqual(other_raw, applied[0]['after_raw'])
            self.assertEqual(source.data, image)

    def test_independent_multi_table_order_and_stale_guards(self):
        with pinned_modules() as (pkg, xdf, image):
            changes = [numeric_change(pkg, xdf, image, t) for t in xdf.tables[:2]]
            source = pkg.firmware.FirmwareImage(data=image)
            args = dict(source_is_base_map=True, address_base=0, checksum_provider=pkg.honda_tuning.provider())
            out_a, plan_a = pkg.tuning.prepare_tune(source, xdf, changes, **args)
            out_b, plan_b = pkg.tuning.prepare_tune(source, xdf, list(reversed(changes)), **args)
            self.assertEqual(out_a, out_b)
            self.assertNotEqual(plan_a['plan_sha256'], plan_b['plan_sha256'])
            self.assertEqual([a['id'] for a in plan_a['changes']], [c['id'] for c in changes])
            stale = [{**changes[0], 'expected_raw': changes[0]['expected_raw']+1}, changes[1]]
            with self.assertRaisesRegex(pkg.tuning.TuningError, 'source changed'):
                pkg.tuning.prepare_tune(source, xdf, stale, **args)
            self.assertEqual(source.data, image)


if __name__ == '__main__':
    unittest.main()
