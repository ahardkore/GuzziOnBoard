"""All-cell storage coverage is not all-cell engineering or ECU validation."""
import copy
import json
import unittest
import xml.etree.ElementTree as ET

from honda_closure import HERE, pinned_modules
from honda_storage_audit import audit, reference_storage, reference_tables, scalar_array


class HondaStorageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with pinned_modules() as inputs:
            cls.report = audit(*inputs)

    def test_actual_all_cell_results_match_saved_report(self):
        self.assertEqual(self.report, json.loads((HERE / 'honda-storage-evidence.json').read_text()))

    def test_complete_owner_and_element_census(self):
        r = self.report
        self.assertEqual(r['table_owners'], 39)
        self.assertEqual(r['arrays_exercised'], 105)
        self.assertEqual(r['static_axes'], 12)
        self.assertEqual(r['owner_element_counts'], {'axis': 2003, 'data': 29762})
        self.assertEqual(sum(a['elements'] for a in r['arrays']), 31765)
        self.assertTrue(r['all_declared_raw_cells_exercised'])

    def test_shared_axis_ownership_not_counted_as_unique_storage(self):
        r = self.report
        self.assertEqual(r['unique_physical_cells_by_role'], {'axis': 226, 'data': 29762})
        self.assertEqual(r['unique_physical_cells'], 29988)
        # Axes include 50 unique 8-bit cells, not 226 exclusively 16-bit cells.
        self.assertEqual(r['unique_physical_bytes'], 58026)
        self.assertEqual(r['unique_physical_bytes_by_role'], {'data': 57624, 'axis': 402})
        self.assertEqual(r['data_axis_overlap_bytes'], 0)
        self.assertGreater(r['owner_element_counts']['axis'], r['unique_physical_cells_by_role']['axis'])
        self.assertEqual(len({(a['id'], a['role']) for a in r['arrays']}), 105)

    def test_every_array_has_actual_decode_write_restore_and_undo(self):
        for row in self.report['arrays']:
            for flag in ('independent_decode', 'every_raw_scalar_written', 'independent_write_bytes',
                         'raw_readback', 'raw_restoration_byte_exact', 'checksummed_candidate_undo_byte_exact'):
                self.assertTrue(row[flag], (row['id'], row['role'], flag))
            self.assertEqual(len(row['candidate_sha256']), 64)
        self.assertTrue(self.report['source_bytes_unchanged'])

    def test_all_840_boundaries_reject(self):
        self.assertEqual(self.report['expected_boundary_rejections'], 840)
        for row in self.report['arrays']:
            self.assertEqual(set(row['boundary_rejections']),
                             {'negative_index', 'past_last_index', 'negative_raw', 'overflow_raw',
                              'boolean_raw', 'fractional_raw', 'truncated_read', 'truncated_write'})

    def test_scope_limitations_remain_false(self):
        for field in ('engineering_inverse_exhaustive', 'all_single_cell_plans_exercised',
                      'calibration_meaning_verified', 'tune_exported', 'ecu_access',
                      'programming_established', 'recovery_established'):
            self.assertIs(self.report[field], False)

    def test_independent_reference_contiguous_geometry(self):
        node = ET.fromstring('<EMBEDDEDDATA mmedaddress="0x10" mmedelementsizebits="16" mmedrowcount="2" mmedcolcount="3"/>')
        spec = reference_storage(node, 64)
        self.assertEqual(spec.positions, (16, 18, 20, 22, 24, 26))
        self.assertEqual((spec.rows, spec.cols, spec.size), (2, 3, 2))

    def test_independent_reference_vector_geometry(self):
        node = ET.fromstring('<EMBEDDEDDATA mmedaddress="0x10" mmedelementsizebits="16" mmedcolcount="3" mmedmajorstridebits="16"/>')
        self.assertEqual(reference_storage(node, 32).positions, (16, 18, 20))
        self.assertIsNone(reference_storage(ET.fromstring('<EMBEDDEDDATA mmedelementsizebits="8" mmedmajorstridebits="-32"/>'), 32))

    def test_unknown_or_out_of_bounds_layout_rejects(self):
        cases = [dict(mmedtypeflags='2'), dict(mmedelementsizebits='32'), dict(mmedaddress='-1'),
                 dict(mmedcolcount='0'), dict(mmedrowcount='100000'), dict(mmedminorstridebits='3'),
                 dict(mmedmajorstridebits='32'), dict(mmedaddress='63')]
        for updates in cases:
            node = ET.Element('EMBEDDEDDATA', {'mmedaddress': '0x10', 'mmedelementsizebits': '16',
                                              'mmedcolcount': '3', **updates})
            with self.subTest(updates=updates), self.assertRaises(ValueError):
                reference_storage(node, 64)

    def test_changed_source_and_definition_do_not_gain_admission(self):
        with pinned_modules() as (pkg, xdf, image):
            changed = bytearray(image)
            changed[0] ^= 1
            with self.assertRaisesRegex(ValueError, 'only pinned'):
                audit(pkg, xdf, bytes(changed))
            xdf.file_sha256 = '0'*64
            with self.assertRaisesRegex(ValueError, 'only pinned'):
                audit(pkg, xdf, image)

    def test_duplicate_xml_owner_and_changed_defaults_reject(self):
        with pinned_modules() as (_, xdf, image):
            with open(xdf.path, 'rb') as stream:
                original = stream.read()
            root = ET.fromstring(original)
            root.append(copy.deepcopy(root.find('XDFTABLE')))
            with self.assertRaisesRegex(ValueError, 'ambiguous XML owner'):
                reference_tables(ET.tostring(root), len(image))
            root = ET.fromstring(original)
            root.find('XDFHEADER/DEFAULTS').set('lsbfirst', '1')
            with self.assertRaisesRegex(ValueError, 'defaults/base'):
                reference_tables(ET.tostring(root), len(image))
        with self.assertRaises(ValueError):
            reference_tables(b'<!DOCTYPE x><x/>', 64)

    def test_upstream_geometry_disagreement_is_not_accepted(self):
        with pinned_modules() as (pkg, xdf, image):
            table = xdf.tables[0]
            with open(xdf.path, 'rb') as stream:
                refs = reference_tables(stream.read(), len(image))
            spec = refs[(table.uniqueid, table.embedded.address)]['roles']['data']
            bad = copy.copy(table.embedded)
            bad.address += 2
            with self.assertRaisesRegex(ValueError, 'differs'):
                scalar_array(pkg, bad, spec, image)


if __name__ == '__main__':
    unittest.main()
