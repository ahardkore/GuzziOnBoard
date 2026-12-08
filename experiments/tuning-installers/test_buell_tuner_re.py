"""Pinned tuner IL, not ECU firmware or native CLR runtime verification."""
import copy
import itertools
import json
from pathlib import Path
import unittest

from buell_tuner_re import extract, inventory, search_index
from vendor_artifacts import reason

HERE = Path(__file__).resolve().parent


class TunerReTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inventory = inventory()
        cls.method, = [r for r in cls.inventory['methods'] if r['name'] == 'SearchIndex']

    def test_inventory_declares_whether_the_vendor_assemblies_were_read(self):
        mode = self.inventory['payload_mode']
        self.assertIn(mode, ('vendor-installer', 'pinned-il-evidence'))
        self.assertEqual(mode == 'vendor-installer', not reason())
        if mode == 'pinned-il-evidence':
            self.assertEqual(self.inventory['deferral']['vendor'], 'EcmSpy_Mono_2.0-Setup.exe')

    @unittest.skipUnless(not reason(), reason() or 'vendor installers present')
    def test_all_pinned_il_matches_static_evidence(self):
        self.assertEqual(extract(), json.loads((HERE/'buell-tuner-functions.json').read_text()))
        self.assertEqual(len(self.method['instructions']), 879)

    def test_strict_axes_all_initial_indices_against_independent_formula(self):
        count = 0
        for width in range(2, 6):
            for ascending in itertools.combinations(range(6), width):
                for axis in (ascending, ascending[::-1]):
                    for value in range(-1, 7):
                        for initial in range(width):
                            result = search_index(self.method, value, axis, initial)
                            if axis[0] < axis[-1]:
                                index = (1 if value <= axis[0] else
                                         next((i for i in range(1, width) if value <= axis[i]), width-1))
                                weight = (1 if value <= axis[0] or value >= axis[-1] else
                                          (value-axis[index-1])/(axis[index]-axis[index-1]))
                            else:
                                index = (0 if value >= axis[0] else width-1 if value <= axis[-1] else
                                         next(i for i in range(width-1) if axis[i] >= value > axis[i+1]))
                                weight = (1 if value >= axis[0] or value <= axis[-1] else
                                          (value-axis[index+1])/(axis[index]-axis[index+1]))
                            self.assertEqual(result['index'], index)
                            self.assertAlmostEqual(result['weight'], weight, places=6)
                            count += 1
        self.assertEqual(count, 2880)

    def test_repeated_knots_boundary_behavior(self):
        low = search_index(self.method, 0, [0, 0, 10, 20])
        high = search_index(self.method, 0, [20, 10, 0, 0])
        self.assertEqual((low['index'], low['weight']), (2, 1.0))
        self.assertEqual((high['index'], high['weight']), (3, 1.0))
        middle = search_index(self.method, 5, [0, 0, 10, 20])
        self.assertEqual((middle['index'], middle['weight']), (2, .5))

    def test_constant_axis_retains_failure_instead_of_inventing_semantics(self):
        with self.assertRaises(IndexError):
            search_index(self.method, 0, [0, 0, 0])
        result = search_index(self.method, 1, [0, 0, 0])
        self.assertEqual((result['index'], result['weight']), (2, 1.0))

    def test_clr_bounds_not_python_negative_indexing(self):
        for axis in ([], [10]):
            with self.assertRaises(IndexError):
                search_index(self.method, 0, axis)
        with self.assertRaises(TypeError):
            search_index(self.method, 0, None)

    def test_budget_and_unknown_il_fail_closed(self):
        with self.assertRaisesRegex(RuntimeError, 'budget'):
            search_index(self.method, 5, [0, 10], budget=1)
        changed = copy.deepcopy(self.method)
        changed['instructions'][0]['op'] = 'untrusted'
        with self.assertRaisesRegex(ValueError, 'reviewed'):
            search_index(changed, 5, [0, 10])
        for value, axis in ((True, [0, 10]), (0, [False, 10]), (2**31, [0, 10])):
            with self.assertRaises(ValueError):
                search_index(self.method, value, axis)
