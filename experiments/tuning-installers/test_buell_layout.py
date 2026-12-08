"""Geometry consistency fixtures, not ECU/firmware completeness tests."""
from pathlib import Path
import unittest

from defusedxml.common import DefusedXmlException

from buell_layout import audit, compare_literal, dataset, geometry, inspect_files


XML = b'''<dataSet xmlns="BUEIA"><eeprom><pages>1</pages></eeprom>
<pages><page>1</page><size>16</size></pages>
<pages><page>0</page><size>4</size></pages></dataSet>'''
FILES = b'''<dataSet xmlns="files"><ecm><name>ALIAS</name><dbfile>BUEIA</dbfile>
<size>16</size><xsize>20</xsize></ecm></dataSet>'''


class LayoutTests(unittest.TestCase):
    def test_normal_and_zero_page_are_separate(self):
        result = geometry(XML)
        self.assertEqual(result['normal_size'], 16)
        self.assertEqual(result['page_zero_size'], 4)
        self.assertEqual(result['pages'], [{'page': 0, 'size': 4}, {'page': 1, 'size': 16}])

    def test_alias_and_mismatched_totals_preserve_evidence(self):
        result = inspect_files({'files.xml': FILES.replace(b'<size>16', b'<size>15'), 'BUEIA.xml': XML})
        row, = result['selectors']
        self.assertEqual(row['raw']['name'], 'ALIAS')
        self.assertEqual(row['raw']['size'], '15')
        self.assertEqual(row['issues'], ['size differs from sum of normal pages'])

    def test_missing_duplicate_or_invalid_page_fails(self):
        for data in (XML.replace(b'<page>1', b'<page>0'),
                     XML.replace(b'<pages>1', b'<pages>2'),
                     XML.replace(b'<size>16', b'<size>257'),
                     XML.replace(b'<size>16', b'<size>-1')):
            with self.subTest(data=data), self.assertRaises(ValueError):
                geometry(data)

    def test_selector_paths_duplicates_and_missing_fields_fail(self):
        for data in (FILES.replace(b'<dbfile>BUEIA', b'<dbfile>../BUEIA'),
                     FILES.replace(b'<size>16</size>', b''),
                     FILES.replace(b'</dataSet>', FILES[FILES.index(b'<ecm>'):FILES.index(b'</dataSet>')] + b'</dataSet>')):
            with self.subTest(data=data), self.assertRaises(ValueError):
                inspect_files({'files.xml': data, 'BUEIA.xml': XML})

    def test_xml_boundary_and_entity_rejection(self):
        with self.assertRaises(DefusedXmlException):
            dataset(b'<!DOCTYPE a [<!ENTITY x "expanded">]><dataSet xmlns="x">&x;</dataSet>')
        with self.assertRaises(ValueError):
            dataset(b'<dataSet/>')
        with self.assertRaises(ValueError):
            inspect_files({'files.xml': b'<dataSet xmlns="files"/>'})

    def test_baseline_is_literal_not_executed_and_order_matters(self):
        result = inspect_files({'files.xml': FILES, 'BUEIA.xml': XML})
        comparison = compare_literal(result, b'raise RuntimeError("must not execute")\nIMAGE_LAYOUTS = {"ALIAS": ((0,4),(1,16))}')
        self.assertEqual(comparison['comparison'][0]['status'], 'equal')
        comparison = compare_literal(result, b'IMAGE_LAYOUTS = {"ALIAS": ((1,16),(0,4)), "OTHER": ()}')
        self.assertEqual(comparison['comparison'][0]['status'], 'different')
        self.assertEqual(comparison['baseline_only_selectors'], ['OTHER'])
        self.assertEqual(compare_literal(result, b'IMAGE_LAYOUTS = {}')['comparison'][0]['status'], 'missing')
        with self.assertRaises(ValueError):
            compare_literal(result, b'IMAGE_LAYOUTS = dict()')

    def test_actual_installer_geometry_is_consistent(self):
        result = audit(Path(__file__).resolve().parents[2])
        self.assertEqual(len(result['selectors']), 19)
        self.assertEqual(len(result['databases']), 13)
        self.assertTrue(all(not row['issues'] for row in result['selectors']))
        rows = {row['raw']['name']: row for row in result['selectors']}
        self.assertEqual(rows['BUEJA']['raw']['dbfile'], 'BUEKA')
        self.assertEqual(rows['B2RIB']['raw']['dbfile'], 'BUEIB')


if __name__ == '__main__':
    unittest.main()
