"""Pinned declaration comparisons and narrow-profile malformed input coverage."""
import json
from pathlib import Path
import subprocess
import sys
import unittest

from buell_definition_check import audit, parse_xdf, compare_definition
from buell_layout import installer_xml
from synthetic_payload import assert_evidence
from xdf_id_census import ElementTree

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
XDFS = ROOT / '_reference/tuning/gob-snapshot/GuzziOnBoard-250a7e7ae45c628d358191cd272e2bfa76615edc/guzzionboard/xdfs/buell'


class DefinitionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = audit(ROOT, XDFS)
        cls.example = (XDFS / 'BUEIB_source_research.xdf').read_bytes()
        _, cls.xml = installer_xml(ROOT)

    def mutate(self, change):
        root = ElementTree.fromstring(self.example)
        change(root)
        return ElementTree.tostring(root)

    def test_saved_evidence_and_coverage(self):
        assert_evidence(self, self.result,
                        json.loads((HERE / 'buell-definition-evidence.json').read_text()))
        self.assertEqual(self.result['totals'], {'files': 13, 'tables': 52, 'axes': 156, 'failed_checks': 4})
        self.assertFalse(self.result['programming_authorized'])
        self.assertTrue(all(r['extent_equal'] for r in self.result['files']))

    def test_source_element_conflict_is_not_normalized_away(self):
        failures = [(r['selector'], c) for r in self.result['files'] for c in r['comparisons']
                    if not all(c['checks'].values())]
        self.assertEqual(len(failures), 4)
        for selector, row in failures:
            self.assertEqual(selector, 'B3R3D')
            self.assertEqual(row['axis'], 'z')
            self.assertEqual(row['source']['elements'], 1)
            self.assertEqual([k for k, v in row['checks'].items() if not v], ['elements'])

    def test_padded_stride_distinguishes_cell_end_and_storage_end(self):
        parsed = parse_xdf(self.example)
        fuel = next(t for t in parsed['tables'] if t['title'] == 'Tab_Fuel_Front')['axes']['z']
        self.assertEqual((fuel['rows'], fuel['cols'], fuel['row_stride_bytes']), (12, 13, 14))
        self.assertEqual((fuel['last_cell_end'], fuel['storage_end']), (1037, 1038))
        result = compare_definition(parsed, self.xml['BUEIB.xml'], 1206)
        self.assertTrue(all(v for c in result for v in c['checks'].values()))

    def test_rejects_unknown_math_flags_and_offsets(self):
        mutations = [lambda r: r.find('.//MATH').set('equation', 'arbitrary(X)'),
                     lambda r: r.find('.//EMBEDDEDDATA').set('mmedtypeflags', '0'),
                     lambda r: r.find('.//BASEOFFSET').set('offset', '1'),
                     lambda r: r.find('.//DEFAULTS').set('lsbfirst', '0'),
                     lambda r: r.find('.//EMBEDDEDDATA').set('mmedstartbit', '1')]
        for change in mutations:
            with self.subTest(change=change), self.assertRaises(ValueError):
                parse_xdf(self.mutate(change))

    def test_rejects_overrun_and_overlapping_row_stride(self):
        def change_stride(root):
            root.find('.//XDFAXIS[@id="z"]/EMBEDDEDDATA').set('mmedmajorstridebits', '8')
        for change in (change_stride, lambda r: r.find('.//REGION').set('size', '1')):
            with self.subTest(change=change), self.assertRaises(ValueError):
                parse_xdf(self.mutate(change))

    def test_rejects_duplicate_missing_and_linked_axes(self):
        def duplicate(root):
            root.find('.//XDFAXIS[@id="y"]').set('id', 'x')
        def missing(root):
            table = root.find('XDFTABLE')
            table.remove(table.find('XDFAXIS'))
        def linked(root):
            root.find('.//XDFAXIS').append(ElementTree.fromstring(
                '<embedinfo type="3" linkobjid="1"/>'))
        for change in (duplicate, missing, linked):
            with self.subTest(change=change), self.assertRaises(ValueError):
                parse_xdf(self.mutate(change))

    def test_rejects_table_identity_and_shape_conflicts(self):
        def duplicate_id(root):
            root.findall('XDFTABLE')[1].set('uniqueid', '0x1')
        def dimension(root):
            root.find('.//indexcount').text = '11'
        def missing(root):
            root.remove(root.find('XDFTABLE'))
        for change in (duplicate_id, dimension, missing):
            with self.subTest(change=change), self.assertRaises(ValueError):
                parse_xdf(self.mutate(change))

    def test_missing_and_ambiguous_source_names_reject(self):
        for xml in (self.xml['BUEIB.xml'].replace(b'Timing Table Front', b'Missing Map'),
                    self.xml['BUEIB.xml'].replace(b'Timing Table Rear', b'Timing Table Front')):
            with self.subTest(xml_hash=hash(xml)), self.assertRaises(ValueError):
                compare_definition(parse_xdf(self.example), xml, 1206)

    def test_source_drift_is_reported_not_repaired(self):
        parsed = parse_xdf(self.example)
        parsed['tables'][0]['axes']['z']['address'] += 1
        compared = compare_definition(parsed, self.xml['BUEIB.xml'], 1206)
        row = next(c for c in compared if c['table'] == 'Tab_Spark_Front' and c['axis'] == 'z')
        self.assertFalse(row['checks']['address'])
        self.assertEqual(row['source']['offset'], 670)

    def test_cli_check(self):
        run = subprocess.run([sys.executable, str(HERE / 'buell_definition_check.py'), str(XDFS),
                              '--check', str(HERE / 'buell-definition-evidence.json')],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn('matches', run.stdout)


if __name__ == '__main__':
    unittest.main()
