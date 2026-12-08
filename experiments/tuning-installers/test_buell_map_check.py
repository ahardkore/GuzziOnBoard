"""Source-scoped map observations and synthetic byte-address/orientation tests."""
import copy
import json
import itertools
from pathlib import Path
import subprocess
import sys
import unittest

from buell_map_check import MapObservation, check, definition_database, observe, ordering
from buell_capture_audit import read_artifact
from synthetic_payload import assert_evidence
from xdf_id_census import ElementTree

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
XDFS = ROOT / '_reference/tuning/gob-snapshot/GuzziOnBoard-250a7e7ae45c628d358191cd272e2bfa76615edc/guzzionboard/xdfs/buell'
CACHE = ROOT / '_reference/tuning/buell-search/downloads'


class MapObservationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.example = (XDFS / 'BUEIB_source_research.xdf').read_bytes()
        cls.result = check(ROOT, CACHE, XDFS, json.loads((HERE / 'buell-capture-search.json').read_text()))

    def synthetic(self):
        root = ElementTree.fromstring(self.example)
        root.find('.//REGION').set('size', '32')
        for table in root.findall('XDFTABLE'):
            for axis in table.findall('XDFAXIS'):
                desc = axis.find('EMBEDDEDDATA')
                key = axis.get('id')
                desc.set('mmedaddress', {'x': '0', 'y': '8', 'z': '16'}[key])
                if key in ('x', 'y'):
                    axis.find('indexcount').text = {'x': '3', 'y': '2'}[key]
                else:
                    for name, value in {'mmedrowcount': '2', 'mmedcolcount': '3',
                                        'mmedmajorstridebits': '32'}.items():
                        desc.set(name, value)
        image = bytearray(32)
        image[:6] = b'\x2c\x01\xc8\x00\x64\x00'  # 300, 200, 100 LE
        image[8:10] = bytes((10, 20))
        image[16:24] = bytes((1, 2, 3, 255, 4, 5, 6, 254))
        return bytes(image), ElementTree.tostring(root)

    def test_source_evidence_and_extent_facts(self):
        assert_evidence(self, self.result,
                        json.loads((HERE / 'buell-map-evidence.json').read_text()))
        self.assertEqual(self.result['totals'], {'images': 4, 'maps': 16, 'mixed_order_maps': 0, 'duplicate_axis_maps': 4})
        images = self.result['images']
        self.assertTrue(images[0]['selected_extent']['extra_region_missing'])
        self.assertFalse(images[2]['selected_extent']['extra_region_missing'])
        self.assertEqual(images[2]['maps'], images[3]['maps'])
        self.assertFalse(self.result['programming_authorized'])

    def test_real_bue2d_repeated_tail_is_retained_for_display_only(self):
        image = self.result['images'][1]
        for table in image['maps']:
            self.assertEqual(table['axes']['x']['ordering'], 'nonincreasing')
            self.assertGreater(table['axes']['x']['zero_count'], 0)
            self.assertEqual(table['normalization']['status'], 'available_under_reference_policy')
            self.assertFalse(table['strict_axis_interpolation_precondition'])
            self.assertFalse(table['interpolation_authorized'])
            self.assertEqual(table['columns'], 14 if 'Spark' in table['title'] else 20)

    def test_synthetic_unsigned_little_endian_and_padding(self):
        image, xdf = self.synthetic()
        spark, _, fuel, _ = observe(image, xdf, 32)
        self.assertEqual(spark.x, (300, 200, 100))
        self.assertEqual(spark.y, (10, 20))
        self.assertEqual(spark.cells, ((0.25, 0.5, 0.75), (1.0, 1.25, 1.5)))
        self.assertEqual(fuel.cells, ((1, 2, 3), (4, 5, 6)))
        self.assertEqual(fuel.padding, bytes((255, 254)))
        self.assertEqual(fuel.offsets, ((16, 17, 18), (20, 21, 22)))

    def test_normalization_moves_cells_and_addresses_together(self):
        image, xdf = self.synthetic()
        fuel = observe(image, xdf, 32)[2]
        x, y, cells, offsets = fuel.normalized()
        self.assertEqual((x, y), ((100, 200, 300), (20, 10)))
        self.assertEqual(cells, ((6, 5, 4), (3, 2, 1)))
        self.assertEqual(offsets, ((22, 21, 20), (18, 17, 16)))
        for row, addresses in zip(cells, offsets):
            for cell, address in zip(row, addresses):
                self.assertEqual(cell, image[address])
        self.assertEqual(fuel.cells[0], (1, 2, 3))

    def test_padding_mutation_does_not_change_cells(self):
        image, xdf = self.synthetic()
        changed = bytearray(image)
        changed[19] = 99
        before = observe(image, xdf, 32)[2]
        after = observe(bytes(changed), xdf, 32)[2]
        self.assertEqual(before.cells, after.cells)
        self.assertNotEqual(before.padding, after.padding)
        self.assertEqual(image[19], 255)

    def test_mixed_axes_keep_raw_observations_only(self):
        image, xdf = self.synthetic()
        changed = bytearray(image)
        values = (300, 100, 200)
        changed[:6] = b''.join(v.to_bytes(2, 'little') for v in values)
        fuel = observe(bytes(changed), xdf, 32)[2]
        self.assertEqual(fuel.x, values)
        with self.assertRaisesRegex(ValueError, 'mixed'):
            fuel.normalized()
        self.assertEqual(fuel.summary()['normalization']['status'], 'unavailable_mixed_axis_order')

    def test_repeated_knots_reverse_without_deleting_cells(self):
        image, xdf = self.synthetic()
        changed = bytearray(image)
        changed[:6] = b''.join(v.to_bytes(2, 'little') for v in (300, 300, 100))
        fuel = observe(bytes(changed), xdf, 32)[2]
        x, y, cells, offsets = fuel.normalized()
        self.assertEqual(x, (100, 300, 300))
        self.assertEqual(y, (20, 10))
        self.assertEqual(cells, ((6, 5, 4), (3, 2, 1)))
        self.assertEqual(offsets, ((22, 21, 20), (18, 17, 16)))
        self.assertFalse(fuel.summary()['strict_axis_interpolation_precondition'])
        self.assertFalse(fuel.summary()['interpolation_authorized'])

    def test_exhaustive_small_display_permutations_are_lossless_and_idempotent(self):
        for width in range(1, 5):
            for x in itertools.product(range(3), repeat=width):
                y = (2, 2, 1)
                offsets = tuple(tuple(r*width+c for c in range(width)) for r in range(3))
                model = MapObservation('synthetic', x, y, offsets, b'', offsets)
                with self.subTest(x=x):
                    if ordering(x) == 'mixed_order':
                        with self.assertRaises(ValueError):
                            model.normalized()
                        continue
                    nx, ny, cells, addresses = model.normalized()
                    self.assertEqual(sorted(a for row in addresses for a in row), list(range(3*width)))
                    self.assertEqual(cells, addresses)
                    self.assertEqual(sorted(nx), sorted(x))
                    self.assertTrue(all(a <= b for a, b in zip(nx, nx[1:])))
                    self.assertTrue(all(a >= b for a, b in zip(ny, ny[1:])))
                    normalized = MapObservation('synthetic', nx, ny, cells, b'', addresses)
                    self.assertEqual(normalized.normalized(), (nx, ny, cells, addresses))

    def test_ordering_and_no_reversal_case(self):
        self.assertEqual(ordering((1,)), 'singleton')
        self.assertEqual(ordering((2, 2)), 'constant')
        self.assertEqual(ordering((1, 1, 2)), 'nondecreasing')
        self.assertEqual(ordering((2, 1, 1)), 'nonincreasing')
        with self.assertRaises(ValueError):
            ordering(())
        model = MapObservation('synthetic', (10, 20), (2, 1), ((1, 2), (3, 4)), b'', ((0, 1), (2, 3)))
        self.assertEqual(model.normalized(), (model.x, model.y, model.cells, model.offsets))

    def test_extent_errors_and_unknown_storage_are_not_inferred(self):
        image, xdf = self.synthetic()
        for data, normal in ((image[:-1], 32), (image+b'x', 32), (image, 20), (image, True)):
            with self.subTest(normal=normal, length=len(data)), self.assertRaises(ValueError):
                observe(data, xdf, normal)
        with self.assertRaises(ValueError):
            observe(image, xdf.replace(b'mmedtypeflags="0x02"', b'mmedtypeflags="0x00"'), 32)

    def test_mapfile_endpoint_index_counterexamples_are_model_only(self):
        # Static .94 uses rows-1 to index an array allocated with columns entries.
        descending_x = (300, 200, 100)
        rows = 1
        self.assertFalse(descending_x[0] > descending_x[rows-1])
        self.assertTrue(descending_x[0] > descending_x[-1])
        rows = 4
        with self.assertRaises(IndexError):
            _ = descending_x[rows-1]

    def test_alias_selection_requires_source_database_not_equal_sizes(self):
        inventory = {'selectors': [
            {'raw': {'name': 'A', 'dbfile': 'same'}, 'database_path': 'same.xml', 'issues': []},
            {'raw': {'name': 'B', 'dbfile': 'same'}, 'database_path': 'same.xml', 'issues': []}]}
        self.assertEqual(definition_database(inventory, 'A', 'B'), 'same.xml')
        changed = copy.deepcopy(inventory)
        changed['selectors'][1]['database_path'] = 'other.xml'
        with self.assertRaises(ValueError):
            definition_database(changed, 'A', 'B')
        for name in ('missing',):
            with self.assertRaises(ValueError):
                definition_database(inventory, 'A', name)
        changed = copy.deepcopy(inventory)
        changed['selectors'].append(changed['selectors'][0])
        with self.assertRaises(ValueError):
            definition_database(changed, 'A', 'B')

    def test_all_real_normalized_cells_retain_original_byte_addresses(self):
        catalog = json.loads((HERE / 'buell-capture-search.json').read_text())
        observed = 0
        for image in self.result['images']:
            entry, = [e for e in catalog['artifacts']
                      if e['repository'] == image['artifact']['repository']
                      and e['path'] == image['artifact']['path']]
            data = read_artifact(CACHE, entry)
            xdf = (XDFS / image['xdf']['path']).read_bytes()
            maps = observe(data, xdf, image['selected_extent']['normal_bytes'])
            for model in maps:
                x, y, cells, offsets = model.normalized()
                self.assertEqual(len(x), len(model.x))
                self.assertEqual(len(y), len(model.y))
                raw_addresses = sorted(a for row in model.offsets for a in row)
                self.assertEqual(sorted(a for row in offsets for a in row), raw_addresses)
                self.assertEqual(len(raw_addresses), len(set(raw_addresses)))
                factor = 0.25 if 'Spark' in model.title else 1
                for row, addresses in zip(cells, offsets):
                    for value, address in zip(row, addresses):
                        self.assertEqual(value, data[address] * factor)
                observed += 1
        self.assertEqual(observed, 16)

    def test_repeated_y_reversal_and_mixed_y_rejection(self):
        cells = ((1, 2), (3, 4), (5, 6))
        offsets = ((0, 1), (2, 3), (4, 5))
        model = MapObservation('synthetic', (1, 2), (1, 1, 2), cells, b'', offsets)
        _, y, values, addresses = model.normalized()
        self.assertEqual(y, (2, 1, 1))
        self.assertEqual(values, tuple(reversed(cells)))
        self.assertEqual(addresses, tuple(reversed(offsets)))
        mixed = MapObservation('synthetic', (1, 2), (1, 3, 2), cells, b'', offsets)
        with self.assertRaisesRegex(ValueError, 'mixed'):
            mixed.normalized()

    def test_actual_cli_and_raw_array_omission(self):
        run = subprocess.run([sys.executable, str(HERE / 'buell_map_check.py'), str(XDFS),
                              '--cache', str(CACHE), '--check', str(HERE / 'buell-map-evidence.json')],
                             capture_output=True, text=True)
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertIn('match', run.stdout)
        for image in self.result['images']:
            for table in image['maps']:
                self.assertNotIn('cells', table)
                self.assertNotIn('offsets', table)
                for axis in table['axes'].values():
                    self.assertNotIn('values', axis)


if __name__ == '__main__':
    unittest.main()
