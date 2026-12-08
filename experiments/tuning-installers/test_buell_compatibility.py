"""Offline compatibility checks; preview availability never authorizes tuning."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from buell_capture_audit import read_artifact
from buell_compatibility import CompatibilityError, assess, candidate_diff, map_pairs
from buell_definition_check import parse_xdf
from buell_map_check import observe_parsed
from buell_layout import inspect_files, installer_xml
from buell_snapshot import snapshot_layout
from synthetic_payload import assert_evidence
from xdf_id_census import ElementTree

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
XDFS = ROOT / '_reference/tuning/gob-snapshot/GuzziOnBoard-250a7e7ae45c628d358191cd272e2bfa76615edc/guzzionboard/xdfs/buell'
CACHE = ROOT / '_reference/tuning/buell-search/downloads'


def real_cases(inventory, xmls):
    catalog = json.loads((HERE / 'buell-capture-search.json').read_text())
    cases = []
    for repo, path, selector, xdf_selector in (
        ('ecmdroid/ecmdroid', 'app/src/androidTest/resources/BUEIB.eeprom', 'BUEIB', 'BUEIB'),
        ('ecmdroid/ecmdroid', 'app/src/androidTest/resources/BUE2D.eeprom', 'BUE2D', 'B3R2D'),
        ('kz6fittycent/XBTune', 'tests/fixtures/owner/BUEIB_xbtune.xpr', 'BUEIB', 'BUEIB'),
        ('kz6fittycent/XBTune', 'tests/fixtures/owner/BUEIB_20261014-162837.xpr', 'BUEIB', 'BUEIB')):
        entry, = [e for e in catalog['artifacts'] if e['repository'] == repo and e['path'] == path]
        image = read_artifact(CACHE, entry)
        xdf = (XDFS / (xdf_selector + '_source_research.xdf')).read_bytes()
        candidate = bytearray(image)
        candidate[parse_xdf(xdf)['tables'][0]['axes']['z']['address']] ^= 1
        cases.append({'candidate_origin': 'synthetic_single_map_byte_change_on_historical_image',
                      'artifact': {k: entry[k] for k in ('repository', 'commit', 'path', 'size', 'sha256')},
                      'assessment': assess(image, selector + ' REPLAY', xdf, xdf_selector, inventory, xmls, bytes(candidate))})
    return {'schema_version': 2, 'scope': 'historical_bytes_caller_simulation_version_labels', 'cases': cases}


class BuellCompatibilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        source, cls.xmls = installer_xml(ROOT)
        cls.inventory = {'input': source, **inspect_files(cls.xmls)}
        cls.xdf = (XDFS / 'BUEIB_source_research.xdf').read_bytes()
        cls.image = bytes(snapshot_layout('BUEIB REPLAY', cls.inventory).length)

    def assess(self, image=None, xdf=None, candidate=None, version='BUEIB REPLAY', xdf_selector='BUEIB'):
        return assess(self.image if image is None else image, version,
                      self.xdf if xdf is None else xdf, xdf_selector, self.inventory, self.xmls, candidate)

    def test_real_pinned_images_match_saved_assessments(self):
        result = real_cases(self.inventory, self.xmls)
        assert_evidence(self, result,
                        json.loads((HERE / 'buell-compatibility-evidence.json').read_text()))
        assessments = [c['assessment'] for c in result['cases']]
        self.assertTrue(all(r['lossless_display_available'] for r in assessments))
        self.assertFalse(assessments[0]['complete_eeprom_extent'])
        self.assertTrue(assessments[2]['complete_eeprom_extent'])
        self.assertFalse(assessments[1]['distinct_axis_knots'])
        self.assertTrue(assessments[2]['distinct_axis_knots'])
        for result in assessments:
            self.assertEqual(result['candidate_diff']['changed_bytes'], 1)
            self.assertEqual(result['candidate_review']['status'], 'offline_candidate_display_available')
            self.assertFalse(result['candidate_review']['candidate_semantics_verified'])

    def test_no_authority_from_matching_extent_or_declarations(self):
        result = self.assess()
        self.assertTrue(result['definition_declarations_agree'])
        self.assertTrue(result['complete_eeprom_extent'])
        self.assertEqual(result['version_authority'], 'caller_assertion_not_observed')
        for flag in ('identity_authenticated', 'calibration_integrity_verified', 'full_firmware_proven',
                     'interpolation_authorized', 'tuning_build_authorized', 'programming_authorized',
                     'repeat_acquisitions_verified'):
            self.assertIs(result[flag], False)
        self.assertNotIn('data_hex', json.dumps(result))

    def test_normal_only_image_preview_does_not_become_full_snapshot(self):
        normal, = [r['normal_size'] for r in self.inventory['selectors'] if r['raw']['name'] == 'BUEIB']
        result = self.assess(image=self.image[:normal])
        self.assertEqual(result['status'], 'offline_preview_available')
        self.assertFalse(result['complete_eeprom_extent'])
        self.assertIn('page_zero_region_missing', result['blockers'])

    def test_unknown_version_extent_mutability_and_selector_reject(self):
        for kwargs, code in (({'version': 'ZZZZZ REPLAY'}, 'unknown_layout'),
                             ({'version': True}, 'invalid_version'),
                             ({'image': self.image[:-1]}, 'image_extent'),
                             ({'image': self.image + b'0'}, 'image_extent'),
                             ({'image': bytearray(self.image)}, 'image_extent'),
                             ({'xdf_selector': 'B3R3D'}, 'definition_selector'),
                             ({'xdf_selector': True}, 'definition_selector')):
            with self.subTest(kwargs=kwargs), self.assertRaises(CompatibilityError) as caught:
                self.assess(**kwargs)
            self.assertEqual(caught.exception.code, code)

    def test_b3r3d_count_conflict_retained_and_preview_blocked(self):
        plan = snapshot_layout('B3R3D REPLAY', self.inventory)
        result = self.assess(image=bytes(plan.length), version='B3R3D REPLAY', xdf_selector='B3R3D',
                             xdf=(XDFS / 'B3R3D_source_research.xdf').read_bytes())
        self.assertFalse(result['definition_declarations_agree'])
        self.assertEqual(result['status'], 'offline_preview_blocked')
        self.assertIn('definition_declaration_conflict', result['blockers'])
        self.assertEqual(len(result['definition_conflicts']), 4)
        self.assertTrue(all(r['failed_checks'] == ['elements'] for r in result['definition_conflicts']))
        self.assertEqual(result['maps'], [])

    def test_all_thirteen_research_definitions_keep_authority_blocked(self):
        paths = sorted(XDFS.glob('*_source_research.xdf'))
        self.assertEqual(len(paths), 13)
        for path in paths:
            selector = path.name.removesuffix('_source_research.xdf')
            plan = snapshot_layout(selector + ' REPLAY', self.inventory)
            with self.subTest(selector=selector):
                result = self.assess(image=bytes(plan.length), version=selector + ' REPLAY',
                                     xdf_selector=selector, xdf=path.read_bytes(), candidate=bytes(plan.length))
                self.assertFalse(result['programming_authorized'])
                self.assertFalse(result['tuning_build_authorized'])
                self.assertEqual(result['candidate_diff']['changed_bytes'], 0)
                if selector == 'B3R3D':
                    self.assertEqual(result['candidate_diff']['status'], 'unclassified_definition_conflict')
                    self.assertEqual(result['candidate_review']['status'], 'offline_candidate_display_blocked')
                else:
                    self.assertTrue(result['definition_declarations_agree'])

    def test_wrong_definition_bytes_and_unsupported_profile_never_fall_back(self):
        for xdf in (b'<bad>', b'<!DOCTYPE a [<!ENTITY e "x">]><XDFFORMAT>&e;</XDFFORMAT>', bytearray(self.xdf)):
            with self.assertRaises(CompatibilityError):
                self.assess(xdf=xdf)
        root = ElementTree.fromstring(self.xdf)
        root.find('.//REGION').set('size', '65535')
        with self.assertRaises(CompatibilityError) as caught:
            self.assess(xdf=ElementTree.tostring(root))
        self.assertEqual(caught.exception.code, 'definition_extent')
        root = ElementTree.fromstring(self.xdf)
        root.find('.//XDFAXIS/EMBEDDEDDATA').set('mmedaddress', '1')
        result = self.assess(xdf=ElementTree.tostring(root))
        self.assertFalse(result['lossless_display_available'])
        self.assertFalse(result['definition_declarations_agree'])

    def test_mixed_axis_blocks_normalization_but_retains_raw_observations(self):
        root = ElementTree.fromstring(self.xdf)
        desc = root.find('.//XDFAXIS[@id="x"]/EMBEDDEDDATA')
        at = int(desc.get('mmedaddress'), 0)
        width = int(desc.get('mmedelementsizebits')) // 8
        image = bytearray(self.image)
        for index, value in enumerate((1, 3, 2)):
            image[at + index * width:at + (index + 1) * width] = value.to_bytes(width, 'little')
        result = self.assess(image=bytes(image))
        self.assertEqual(result['status'], 'offline_preview_blocked')
        self.assertIn('mixed_axis_order', result['blockers'])
        self.assertEqual(len(result['maps']), 4)
        self.assertTrue(result['definition_declarations_agree'])

    def test_cli_normal_extended_and_rejection_without_image_outputs(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'caller-selected.bin'
            args = [sys.executable, str(HERE / 'buell_compatibility.py'), str(path),
                    str(XDFS / 'BUEIB_source_research.xdf'), '--expected-version', 'BUEIB REPLAY',
                    '--xdf-selector', 'BUEIB', '--root', str(ROOT)]
            for data, extent, expected in ((self.image, 'extended', 0), (self.image[:-4], 'normal', 0),
                                            (self.image[:-4], 'extended', 1)):
                path.write_bytes(data)
                result = subprocess.run(args + ['--extent', extent, '--candidate', str(path)], capture_output=True, text=True)
                self.assertEqual(result.returncode, expected, result.stderr)
                report = json.loads(result.stdout)
                if expected:
                    self.assertEqual(report['code'], 'premature_eof')
                else:
                    self.assertEqual(report['status'], 'offline_preview_available')
                    self.assertFalse(report['tuning_build_authorized'])
                    self.assertEqual(report['candidate_diff']['changed_bytes'], 0)
                self.assertEqual(path.read_bytes(), data)
                self.assertEqual(list(Path(directory).iterdir()), [path])

            path.write_bytes(self.image)
            candidate = Path(directory) / 'candidate.bin'
            candidate.write_bytes(self.mixed_candidate())
            result = subprocess.run(args + ['--extent', 'extended', '--candidate', str(candidate)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report['status'], 'offline_preview_available')
            self.assertEqual(report['candidate_review']['status'], 'offline_candidate_display_blocked')
            self.assertEqual(path.read_bytes(), self.image)
            self.assertEqual(candidate.read_bytes(), self.mixed_candidate())
            self.assertEqual(set(Path(directory).iterdir()), {path, candidate})

    def test_candidate_diff_classifies_cells_axes_padding_and_outside(self):
        from buell_definition_check import parse_xdf
        parsed = parse_xdf(self.xdf)
        table = next(t for t in parsed['tables'] if 'Fuel' in t['title'])
        z = table['axes']['z']
        cell = z['address']
        padding = cell + z['cols'] * z['element_bytes']
        self.assertLess(padding, cell + z['row_stride_bytes'])
        axis = table['axes']['x']['address']
        changed = bytearray(self.image)
        for offset in (cell, padding, axis, 0):
            changed[offset] ^= 1
        result = self.assess(candidate=bytes(changed))
        diff = result['candidate_diff']
        self.assertEqual(diff['changed_bytes'], 4)
        self.assertGreaterEqual(diff['outside_selected_maps_bytes'], 1)
        row = next(m for m in diff['maps'] if m['table'] == table['title'])
        self.assertEqual(row['changed_cells'], 1)
        self.assertGreaterEqual(row['changed_axis_bytes'], 1)
        self.assertEqual(row['changed_padding_bytes'], 1)
        self.assertFalse(diff['edit_approved'])
        self.assertFalse(diff['candidate_semantics_verified'])
        self.assertFalse(result['tuning_build_authorized'])

    def test_candidate_exact_extent_and_immutable_bytes_required(self):
        for candidate in (self.image[:-1], self.image + b'0', bytearray(self.image)):
            with self.assertRaises(CompatibilityError) as caught:
                self.assess(candidate=candidate)
            self.assertEqual(caught.exception.code, 'candidate_extent')
        result = self.assess(candidate=self.image)
        self.assertEqual(result['candidate_diff']['changed_bytes'], 0)
        self.assertFalse(result['candidate_diff']['edit_approved'])

    def mixed_candidate(self):
        axis = parse_xdf(self.xdf)['tables'][0]['axes']['x']
        changed = bytearray(self.image)
        width, at = axis['element_bytes'], axis['address']
        for i, value in enumerate((1, 3, 2)):
            changed[at + i * width:at + (i + 1) * width] = value.to_bytes(width, 'little')
        return bytes(changed)

    def test_candidate_mixed_axis_cannot_inherit_original_display_success(self):
        result = self.assess(candidate=self.mixed_candidate())
        self.assertEqual(result['schema_version'], 2)
        self.assertEqual(result['assessment_target'], 'original_image')
        self.assertEqual(result['status'], 'offline_preview_available')
        review = result['candidate_review']
        self.assertEqual(review['status'], 'offline_candidate_display_blocked')
        self.assertFalse(review['lossless_display_available'])
        self.assertIn('candidate_mixed_axis_order', review['review_flags'])
        self.assertIn('axis_bytes_changed', review['review_flags'])
        self.assertFalse(review['edit_approved'])
        self.assertFalse(review['candidate_semantics_verified'])

    def test_candidate_can_be_displayable_when_original_is_not(self):
        result = self.assess(image=self.mixed_candidate(), candidate=self.image)
        self.assertEqual(result['status'], 'offline_preview_blocked')
        review = result['candidate_review']
        self.assertEqual(review['status'], 'offline_candidate_display_available')
        self.assertFalse(review['distinct_axis_knots'])
        self.assertIn('candidate_non_distinct_axis_knots', review['review_flags'])
        self.assertFalse(result['tuning_build_authorized'])
        self.assertFalse(review['tuning_build_authorized'])

    def test_candidate_unchanged_and_absent_are_distinct(self):
        self.assertIsNone(self.assess()['candidate_review'])
        result = self.assess(candidate=self.image)
        review = result['candidate_review']
        self.assertEqual(review['maps'], result['maps'])
        self.assertEqual(review['candidate'], result['image'])
        self.assertEqual(result['candidate_diff']['changed_bytes'], 0)
        self.assertFalse(review['edit_approved'])
        review['maps'].clear()
        review['candidate']['sha256'] = 'mutated'
        self.assertEqual(len(result['maps']), 4)
        self.assertNotEqual(result['candidate_diff']['candidate']['sha256'], 'mutated')

    def test_candidate_role_review_retains_padding_and_outside_changes(self):
        table = next(t for t in parse_xdf(self.xdf)['tables'] if 'Fuel' in t['title'])
        z = table['axes']['z']
        changed = bytearray(self.image)
        changed[z['address'] + z['cols'] * z['element_bytes']] ^= 1
        changed[0] ^= 1
        review = self.assess(candidate=bytes(changed))['candidate_review']
        self.assertEqual(review['status'], 'offline_candidate_display_available')
        self.assertIn('row_padding_changed', review['review_flags'])
        self.assertIn('outside_selected_maps_changed', review['review_flags'])
        self.assertFalse(review['candidate_semantics_verified'])

    def test_partial_or_reordered_map_owner_join_rejects(self):
        parsed = parse_xdf(self.xdf)
        observations = observe_parsed(self.image, parsed, 1206)
        for altered in ((), observations[:-1], tuple(reversed(observations)), observations + observations[:1]):
            with self.assertRaises(CompatibilityError) as caught:
                candidate_diff(self.image, self.image, parsed, altered)
            self.assertEqual(caught.exception.code, 'map_owner_mismatch')
        duplicated = copy.deepcopy(parsed)
        duplicated['tables'][1]['title'] = duplicated['tables'][0]['title']
        with self.assertRaises(CompatibilityError):
            list(map_pairs(duplicated, observations))

    def test_result_mutation_does_not_change_later_assessment_or_inventory(self):
        inventory = copy.deepcopy(self.inventory)
        result = self.assess()
        result['maps'].clear()
        result['blockers'].clear()
        result['installer']['sha256'] = 'forged'
        self.assertEqual(len(self.assess()['maps']), 4)
        self.assertEqual(self.inventory, inventory)


if __name__ == '__main__':
    unittest.main()
