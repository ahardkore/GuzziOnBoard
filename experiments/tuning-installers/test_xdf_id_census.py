"""Census semantics only; these fixtures do not execute TunerPro or GuzziOnBoard."""
import tempfile
import unittest
from pathlib import Path
from xml.etree.ElementTree import ParseError

from defusedxml.common import EntitiesForbidden

from xdf_id_census import MAX_XDF_BYTES, census, inspect_xdf, normalise_id


class XdfIdCensusTests(unittest.TestCase):
    def test_normalisation_preserves_non_hex_identity(self):
        self.assertEqual(normalise_id(' 0x000Ab '), '0xab')
        self.assertEqual(normalise_id('0x000'), '0x0')
        self.assertEqual(normalise_id('001'), '001')
        self.assertNotEqual(normalise_id('001'), normalise_id('1'))
        self.assertEqual(normalise_id('0xZZ'), '0xzz')

    def test_duplicate_cross_kind_ids_and_axis_references(self):
        result = inspect_xdf(b'''<XDFFORMAT><XDFTABLE uniqueid="0x01"><title>first</title>
          <XDFAXIS id="x"><embedinfo type="3" linkobjid="0x0001"/></XDFAXIS>
          </XDFTABLE><XDFCONSTANT uniqueid="0x1"><title>second</title></XDFCONSTANT>
          </XDFFORMAT>''')
        self.assertEqual(result['object_id_count'], 2)
        group, = result['duplicate_ids']
        self.assertEqual(group['normalised_id'], '0x1')
        self.assertEqual([d['raw_id'] for d in group['declarations']], ['0x01', '0x1'])
        self.assertEqual([d['kind'] for d in group['declarations']], ['XDFTABLE', 'XDFCONSTANT'])
        link, = result['ambiguous_axis_links']
        self.assertEqual(link['raw_id'], '0x0001')
        self.assertEqual(link['owner_ordinal'], 0)

    def test_nested_ids_are_not_top_level_declarations(self):
        result = inspect_xdf(b'''<XDFFORMAT><XDFTABLE uniqueid="0x1">
          <XDFAXIS id="x" uniqueid="0x1"/></XDFTABLE></XDFFORMAT>''')
        self.assertEqual(result['object_id_count'], 1)
        self.assertEqual(result['duplicate_ids'], [])

    def test_malformed_unsafe_and_unsupported_xml_fail(self):
        with self.assertRaises(ParseError):
            inspect_xdf(b'<XDFFORMAT>')
        with self.assertRaises(EntitiesForbidden):
            inspect_xdf(b'<!DOCTYPE a [<!ENTITY x "expanded">]><XDFFORMAT>&x;</XDFFORMAT>')
        with self.assertRaisesRegex(ValueError, 'root'):
            inspect_xdf(b'<unknown/>')
        with self.assertRaisesRegex(ValueError, 'root'):
            inspect_xdf(b'<XDFFORMAT xmlns="unsupported"/>')
        with self.assertRaisesRegex(ValueError, 'size limit'):
            inspect_xdf(b' ' * (MAX_XDF_BYTES + 1))

    def test_empty_input_directory_fails(self):
        with tempfile.TemporaryDirectory() as name:
            with self.assertRaisesRegex(ValueError, 'empty census'):
                census(Path(name))

    def test_file_provenance_and_aggregate_counts(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / 'test.xdf').write_bytes(b'<XDFFORMAT/>')
            result = census(root)
            self.assertEqual(result['totals']['files'], 1)
            record, = result['files']
            self.assertEqual(record['path'], 'test.xdf')
            self.assertRegex(record['sha256'], r'^[0-9a-f]{64}$')
            self.assertEqual(record['size'], len(b'<XDFFORMAT/>'))
            (root / 'b.xdf').write_bytes(b'''<XDFFORMAT><XDFTABLE>
              <XDFAXIS><embedinfo type="1" linkobjid="0x1"/></XDFAXIS>
              </XDFTABLE></XDFFORMAT>''')
            (root / 'c.xdf').write_bytes(b'''<XDFFORMAT><XDFTABLE>
              <XDFAXIS><embedinfo type="1"/><EMBEDDEDDATA mmedaddress="0"/></XDFAXIS>
              <XDFAXIS><embedinfo type="3" linkobjid="0x2"/></XDFAXIS>
              </XDFTABLE></XDFFORMAT>''')
            result = census(root)
            self.assertEqual(result['totals']['files'], 3)
            one, three = result['axis_selectors']
            self.assertEqual(one['axes'], 2)
            self.assertEqual(one['link_attribute_nonempty'], 1)
            self.assertEqual(one['own_address_attribute_present'], 1)
            self.assertEqual(three['axes'], 1)
            self.assertEqual(three['link_attribute_nonempty'], 1)

    def test_selectors_without_link_ids_are_counted_not_promoted_to_links(self):
        result = inspect_xdf(b'''<XDFFORMAT><XDFTABLE>
          <XDFAXIS id="x"><embedinfo type="1"/><EMBEDDEDDATA mmedaddress="0x0"/></XDFAXIS>
          <XDFAXIS id="y"><embedinfo type="3" linkobjid=""/></XDFAXIS>
          </XDFTABLE></XDFFORMAT>''')
        one, three = result['axis_selectors']
        self.assertEqual(one['type'], '1')
        self.assertEqual(one['axes'], 1)
        self.assertEqual(one['link_attribute_present'], 0)
        self.assertEqual(one['own_address_attribute_present'], 1)
        self.assertEqual(three['link_attribute_present'], 1)
        self.assertEqual(three['link_attribute_nonempty'], 0)
        self.assertEqual(result['axis_link_count'], 1)  # Attribute census, not usable target proof.

    def test_unknown_missing_and_empty_selector_types_remain_distinct(self):
        result = inspect_xdf(b'''<XDFFORMAT><XDFTABLE>
          <XDFAXIS><embedinfo/></XDFAXIS><XDFAXIS><embedinfo type=""/></XDFAXIS>
          <XDFAXIS><embedinfo type="99" linkobjid="0xA"/></XDFAXIS>
          </XDFTABLE></XDFFORMAT>''')
        self.assertEqual([r['type'] for r in result['axis_selectors']], [None, '', '99'])
        self.assertEqual(sum(r['axes'] for r in result['axis_selectors']), 3)

    def test_storage_attributes_preserve_missing_empty_and_zero(self):
        data = b'''<XDFFORMAT><XDFTABLE>
          <EMBEDDEDDATA/><EMBEDDEDDATA mmedstartbit=""/>
          <EMBEDDEDDATA mmedstartbit="0" mmedtypeflags="0x10000" mmedelementsizebits="32"/>
          <EMBEDDEDDATA mmedstartbit="3"/>
          </XDFTABLE></XDFFORMAT>'''
        result = inspect_xdf(data)
        self.assertEqual(result['storage_descriptor_count'], 4)
        self.assertEqual(result['storage_attributes']['mmedstartbit'],
                         [{'raw_value': v, 'count': 1} for v in (None, '', '0', '3')])
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            for file in ('a.xdf', 'b.xdf'):
                (root / file).write_bytes(data)
            aggregate = census(root)
            self.assertEqual(aggregate['storage_descriptor_count'], 8)
            self.assertEqual(aggregate['storage_attributes']['mmedstartbit'],
                             [{'raw_value': v, 'count': 2} for v in (None, '', '0', '3')])
