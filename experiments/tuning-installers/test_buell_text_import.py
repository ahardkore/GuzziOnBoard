"""Historical format and all-selector synthetic extent checks, not calibration tests."""
import json
from pathlib import Path
import unittest

from buell_deep_check import check
from buell_layout import audit
from buell_snapshot import snapshot_layout
from buell_text_import import parse_dump, DumpError
from synthetic_payload import assert_evidence

HERE = Path(__file__).resolve().parent


def dump(version, regions, page_zero=False):
    lines = [version+' 00-00-00']
    expected = bytearray()
    for page, _, size in regions:
        if page == 0 and not page_zero:
            continue
        data = bytes((page+i) % 256 for i in range(size))
        expected.extend(data)
        lines.append('Reihe: '+str(page))
        lines.extend(data[i:i+16].hex(' ') for i in range(0, size, 16))
    return ('\r\n'.join(lines)+'\r\n').encode('ascii'), bytes(expected)


class TextImportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inventory = audit(HERE.parents[1])

    def test_all_19_layouts_normal_and_extended_without_padding(self):
        self.assertEqual(len(self.inventory['selectors']), 19)
        for selected in self.inventory['selectors']:
            version = selected['raw']['name']+'TEST'
            plan = snapshot_layout(version, self.inventory)
            for include_zero in (False, True):
                text, expected = dump(version, plan.regions, include_zero)
                imported = parse_dump(text, self.inventory)
                self.assertEqual(imported.data, expected)
                self.assertEqual(imported.declared_version, version)
                self.assertEqual(imported.includes_page_zero,
                                 include_zero and any(p == 0 for p, _, _ in plan.regions))

    def test_bad_headers_and_non_ascii_fail(self):
        for data in (b'', b'01 02 03\n', b'BUEIB310\n', b'BUEIB310 1-1-1\n', b'\xff',
                     b'XXXXX000 00-00-00\n'):
            with self.assertRaises(DumpError):
                parse_dump(data, self.inventory)

    def test_pages_missing_duplicate_overlong_unknown_reject(self):
        plan = snapshot_layout('BUEIB310', self.inventory)
        data, _ = dump('BUEIB310', plan.regions)
        for changed in (data.replace(b'Reihe: 2', b'Reihe: 1'),
                        data.replace(b'Reihe: 2', b'Reihe: 99'),
                        data.replace(b'Reihe: 1', b'00\r\nReihe: 1'),
                        data.replace(b'Reihe: 2', b'00\r\nReihe: 2'),
                        data[:data.index(b'Reihe: 6')],
                        data.replace(b'Reihe: 1', b'Reihe: 1\r\n0a 0b 0g')):
            with self.assertRaises(DumpError):
                parse_dump(changed, self.inventory)

    def test_resource_type_and_line_width_reject(self):
        for data in (bytearray(), 'text', b'x'*(1024*1024+1),
                     b'BUEIB310 00-00-00\nReihe: 1\n'+b'00 '*17):
            with self.assertRaises(DumpError):
                parse_dump(data, self.inventory)

    def test_deep_evidence_matches_verified_blobs_and_executed_il(self):
        result = check()
        assert_evidence(self, result, json.loads((HERE/'buell-deep-evidence.json').read_text()))
        self.assertTrue(result['historical_x1_binary_text_pair']['text_image_equal'])
        self.assertEqual(result['historical_x1_binary_text_pair']['binary']['size'], 1072)
        self.assertEqual(result['verified_selected_artifacts'], 48)
        self.assertEqual(result['totals']['accepted_normal_dumps'], 21)
        self.assertEqual(result['totals']['rejected_dumps'], 1)
        self.assertEqual(result['totals']['decoded_maps'], 84)
        self.assertEqual(result['totals']['tuner_axis_probes'], 2286)
        self.assertEqual(len(result['totals']['declared_full_versions']), 7)
        for row in result['historical_xdf_comparisons']:
            self.assertEqual(row['status'], 'rejected_malformed_xml')
            self.assertEqual(row['error_position'], [1790, 22])
        self.assertEqual(len({r['sha256'] for r in result['historical_xdf_comparisons']}), 1)
        for row in result['imports']:
            self.assertFalse(row.get('programming_authorized', False))
            for axis in row.get('tuner_axis_probes', []):
                self.assertEqual(axis['outcomes'], {'returned_finite_weight': axis['probes']})
        self.assertFalse(result['ecu_firmware_recovered'])
