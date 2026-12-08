"""Actual selected source replay, not captured or physical ECU validation."""
import json
import unittest

from honda_writer_audit import (HERE, audit, fixture_frame, inputs, load_selected,
                                parser_probe, replay)
from honda_frame_review import review_frame


class HondaWriterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source, cls.image = inputs()
        cls.report = audit(cls.source, cls.image)

    def test_saved_evidence(self):
        self.assertEqual(self.report, json.loads((HERE / 'honda-writer-evidence.json').read_text()))

    def test_all_2048_blocks_match_independent_expression(self):
        self.assertTrue(self.report['all_block_bytes_match_independent_expression'])
        normal = self.report['normal_script']
        self.assertEqual(normal['block_commands'], 2048)
        self.assertEqual(normal['keepalive_commands'], 1024)
        self.assertEqual(normal['payload_sizes'], [128])
        self.assertEqual(normal['last_address_units16'], 0x3ff8)
        self.assertTrue(normal['terminal_next_address_zero'])

    def test_wrong_type_and_status_pass_original_writer(self):
        bad = self.report['wrong_type_and_status_same_length']
        self.assertEqual(bad['outcome'], 'returned_none')
        self.assertEqual(bad['block_commands'], 2048)
        self.assertEqual(self.report['parser_wrong_type']['returned_type_hex'], '99')

    def test_invalid_checksum_retries_and_stops(self):
        bad = self.report['bad_reply_checksum']
        self.assertEqual(bad['outcome'], 'MaxRetriesException')
        self.assertEqual(bad['raw_reply_attempts'], 10)
        self.assertEqual(bad['block_commands'], 1)

    def test_interruption_not_resume_or_recovery(self):
        stopped = self.report['timeout_on_third_block']
        self.assertEqual(stopped['outcome'], 'MaxRetriesException')
        self.assertEqual(stopped['block_commands'], 3)
        self.assertEqual(stopped['raw_reply_attempts'], 13)
        self.assertEqual(self.report['fresh_restart_after_timeout']['first_address_units16'], 0)
        self.assertEqual(self.report['fresh_restart_after_timeout']['block_commands'], 2048)

    def test_partial_tail_does_not_get_terminal_marker(self):
        case = self.report['nonaligned_129_bytes']
        self.assertEqual(case['outcome'], 'returned_none')
        self.assertEqual(case['payload_sizes'], [1, 128])
        self.assertFalse(case['terminal_next_address_zero'])

    def test_zero_work_can_return_normally(self):
        for name in ('empty_image', 'offset_at_end'):
            self.assertEqual(self.report[name]['outcome'], 'returned_none')
            self.assertEqual(self.report[name]['block_commands'], 0)

    def test_offset_is_unverified_block_skip(self):
        case = self.report['offset_one']
        self.assertEqual(case['block_commands'], 2047)
        self.assertEqual(case['first_address_units16'], 8)
        self.assertEqual(self.report['negative_offset']['outcome'], 'error')

    def test_parser_boundary_length_mismatch_and_empty(self):
        mismatch = self.report['parser_length_mismatch']
        self.assertEqual(mismatch['outcome'], 'accepted')
        self.assertNotEqual(mismatch['payload_bytes'], mismatch['reported_payload_length'])
        self.assertEqual(self.report['parser_empty_raw_reply']['outcome'], 'IndexError')

    def test_unreviewed_source_never_executes(self):
        with self.assertRaisesRegex(ValueError, 'unreviewed'):
            load_selected(self.source + b'\nraise RuntimeError("not run")')

    def test_no_readiness_claims(self):
        for field in ('full_source_program_executed', 'serial_or_ecu_access',
                      'physical_timing_reproduced', 'programming_established',
                      'readback_verification_established', 'recovery_established'):
            self.assertFalse(self.report[field])


class HondaFrameReviewTests(unittest.TestCase):
    def test_valid_envelope_not_ack(self):
        result = review_frame(fixture_frame(), b'\x7e')
        self.assertTrue(result['envelope_valid'])
        self.assertFalse(result['positive_acknowledgment_established'])

    def test_bad_extent_length_type_checksum_reject(self):
        frames = [b'', b'\x7e', fixture_frame((0x7e, 5, 1, 0, 0)),
                  fixture_frame((0x99, 5, 0xde, 0xad)), fixture_frame()[:-1] + b'\0',
                  bytes(256)]
        for frame in frames:
            with self.subTest(frame=frame), self.assertRaises(ValueError):
                review_frame(frame, b'\x7e')

    def test_explicit_immutable_inputs(self):
        for raw, expected in [(bytearray(fixture_frame()), b'\x7e'),
                              (fixture_frame(), b''), (fixture_frame(), None)]:
            with self.assertRaises(ValueError):
                review_frame(raw, expected)

    def test_multiple_byte_type(self):
        body = bytes([0x82, 0x82, 0, 6, 1])
        frame = body + bytes([-sum(body) & 255])
        result = review_frame(frame, b'\x82\x82\0')
        self.assertEqual(result['payload_hex'], '01')
        self.assertFalse(result['positive_acknowledgment_established'])


if __name__ == '__main__':
    unittest.main()
