"""Static A01 binding and source behavior are not physical programming proof."""
import hashlib
import json
import unittest

from a01_programming_re import CACHE, HERE, branch24, check, selected


class A01ProgrammingRETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.manifest = json.loads((HERE / 'a01-programming-inputs.json').read_text())
        cls.report = check(cls.manifest)

    def test_pinned_research_replays_match_saved_evidence(self):
        self.assertEqual(self.report, json.loads((HERE / 'a01-programming-evidence.json').read_text()))
        self.assertEqual(self.report['verified_artifacts'], 23)

    def test_gitlink_resolved_to_exact_same_commit(self):
        link = self.report['source_link']
        self.assertEqual(link['gitlink_commit'], link['resolved_commit'])
        self.assertEqual(link['gitlink_commit'], 'de0a28a85cd483f05dbba85585378ec4ab7210ff')

    def test_a01_source_id_occurs_in_exact_firmware(self):
        binding = self.report['source_table_a01_binding']
        self.assertEqual(binding['ecmid_hex'], '0100f30401')
        self.assertEqual(binding['firmware_occurrences'], [0x29089])
        self.assertFalse(binding['hardware_identity_proven'])
        self.assertEqual(self.report['firmware']['marker_offsets'], [0x3ffde])
        self.assertEqual(self.report['firmware']['marker'], 'MGPA107')

    def test_m32r_reset_branch_pattern(self):
        firmware = self.report['firmware']
        self.assertEqual(firmware['initial_word'], 'ff000048')
        first = firmware['first_256_byte_branch_patterns'][0]
        self.assertEqual((first['mnemonic'], first['pc'], first['target']), ('bra.l', 0, 0x120))
        self.assertTrue(first['target_inside_image'])
        self.assertFalse(firmware['programming_dispatch_recovered'])
        self.assertFalse(firmware['bootloader_execution_emulated'])

    def test_signed_branch_displacement(self):
        self.assertEqual(branch24(0xffffffff, 0x100)['target'], 0xfc)
        self.assertEqual(branch24(0xfe000002, 0x100), {'mnemonic': 'bl.l', 'pc': 0x100, 'target': 0x108})
        self.assertEqual(branch24(0xff800000, 0)['target'], -(1 << 25))

    def test_unreviewed_or_unaligned_instructions_reject(self):
        for word, pc in ((0, 0), (0xff000000, 2), (0xff000000, -4), (1 << 32, 0), (True, 0)):
            with self.assertRaises(ValueError):
                branch24(word, pc)

    def test_init_and_erase_ignore_missing_parsed_replies(self):
        results = self.report['actual_selected_method_replays']
        for name, count in [('do_init_write', 5), ('do_init_recover', 5), ('do_erase', 6)]:
            r = results[name + '_missing_replies']
            self.assertEqual(r['outcome'], 'returned')
            self.assertIsNone(r['return_value'])
            self.assertEqual(len(r['commands']), count)
            self.assertTrue(r['fixture_missing'])

    def test_successful_poll_runs_followup_but_returns_no_success_flag(self):
        r = self.report['actual_selected_method_replays']['erase_wait_status_0x0']
        self.assertEqual(r['outcome'], 'returned')
        self.assertIsNone(r['return_value'])
        self.assertEqual([c['payload_hex'] for c in r['commands']], ['0105', '010100'])

    def test_missing_busy_or_other_status_keeps_polling_until_harness_stops_it(self):
        results = self.report['actual_selected_method_replays']
        for name in ('erase_wait_missing', 'erase_wait_status_0x1', 'erase_wait_status_0xfa'):
            r = results[name]
            self.assertEqual(r['outcome'], 'harness_budget_exhausted')
            self.assertEqual(len(r['commands']), 8)
            self.assertTrue(all(c['payload_hex'] == '0105' for c in r['commands']))

    def test_source_postwrite_only_accepts_0f_final_fixture(self):
        results = self.report['actual_selected_method_replays']
        self.assertIs(results['post_write_status_0xf']['return_value'], True)
        self.assertIs(results['post_write_status_0x0']['return_value'], False)
        self.assertIs(results['post_write_status_0xfa']['return_value'], False)
        self.assertIsNone(results['post_write_missing']['return_value'])
        self.assertEqual([c['payload_hex'] for c in results['post_write_status_0xf']['commands']],
                         ['0109', '010a', '010c', '010d'])

    def test_unreviewed_code_not_compiled(self):
        with self.assertRaisesRegex(ValueError, 'unreviewed'):
            selected(b'raise RuntimeError("not executed")', '0'*64)

    def test_capture_and_readiness_unknowns_not_erased(self):
        r = self.report
        self.assertEqual(r['observed_reply_capture_count'], 0)
        for key in ('full_source_applications_executed', 'hardware_access',
                    'a01_programming_closed', 'a01_recovery_closed'):
            self.assertIs(r[key], False)


if __name__ == '__main__':
    unittest.main()
