"""Synthetic boundary fixtures for the independently checked runtime-log format."""
from decimal import Decimal
from functools import reduce
from operator import xor
import struct
import unittest

from buell_runtime import log_summary, records, scalar
from buell_runtime_check import CHANNELS, compare_msl, image_extent


def frame(payload=b'\x01\x02'):
    raw = bytes((1, 0x42, 0, len(payload) + 2, 255, 2, 6)) + payload + b'\x03'
    return raw + bytes((reduce(xor, raw[1:], 0),))


def log(frames, ticks=None):
    ticks = list(range(len(frames))) if ticks is None else ticks
    return b'BUEIB' + b''.join(struct.pack('>i', t) + f for t, f in zip(ticks, frames))


class RuntimeTests(unittest.TestCase):
    def test_whole_reply_frame_validates(self):
        f = frame()
        result = log_summary(log([f]), 'BUEIB', len(f))
        self.assertEqual(result['clean_reply_frames'], 1)
        self.assertFalse(any(result['frame_error_counts'].values()))
        self.assertIn('without corresponding requests', result['scope'])

    def test_checksum_failure_retains_record_but_does_not_mark_clean(self):
        f = bytearray(frame())
        f[7] ^= 1
        result = log_summary(log([bytes(f)]), 'BUEIB', len(f))
        self.assertEqual(result['complete_records'], 1)
        self.assertEqual(result['clean_reply_frames'], 0)
        self.assertEqual(result['frame_error_counts']['xor'], 1)
        record = next(records(log([bytes(f)]), 'BUEIB', len(f)))
        with self.assertRaisesRegex(ValueError, 'validated'):
            scalar(record, {})

    def test_valid_xor_does_not_override_shape_status_or_address(self):
        for index, error in ((0, 'header_address'), (3, 'declared_length'),
                             (4, 'delimiters'), (6, 'status')):
            with self.subTest(index=index):
                f = bytearray(frame())
                f[index] ^= 1
                f[-1] = reduce(xor, f[1:-1], 0)
                result = log_summary(log([bytes(f)]), 'BUEIB', len(f))
                self.assertEqual(result['clean_reply_frames'], 0)
                self.assertEqual(result['frame_error_counts'][error], 1)
                self.assertEqual(result['frame_error_counts']['xor'], 0)

    def test_trailing_bytes_are_not_silently_accepted_as_complete_record(self):
        f = frame()
        result = log_summary(log([f]) + b'\0\0', 'BUEIB', len(f))
        self.assertEqual(result['complete_records'], 1)
        self.assertEqual(result['trailing_bytes'], 2)

    def test_timestamp_reversal_is_preserved_not_sorted_or_interpolated(self):
        f = frame()
        result = log_summary(log([f, f], [200, 165]), 'BUEIB', len(f))
        self.assertEqual(result['timestamps']['backwards_count'], 1)
        self.assertEqual(result['timestamps']['last'], 165)
        self.assertEqual(result['timestamps']['backwards_examples'][0]['record'], 2)

    def test_invalid_width_and_prefix_fail(self):
        for width in (0, True, 263):
            with self.assertRaises(ValueError):
                list(records(b'BUEIB', 'BUEIB', width))
        with self.assertRaises(ValueError):
            list(records(b'UNKWN', 'BUEIB', 107))

    def test_little_endian_scaled_scalar_uses_frame_offset(self):
        row = {'type': 'Scalar', 'offset': '7', 'size': '2', 'scale': '0.1', 'translate': '-40'}
        record = next(records(log([frame((495).to_bytes(2, 'little'))]), 'BUEIB', 11))
        self.assertEqual(scalar(record, row), Decimal('9.5'))
        for change in ({'offset': '6'}, {'offset': '9'}, {'type': 'String'}, {'scale': 'NaN'}):
            with self.assertRaises(ValueError):
                scalar(record, {**row, **change})

    def test_normal_only_image_retains_missing_extra_region(self):
        inventory = {'selectors': [{'raw': {'name': 'BUEIB'}, 'normal_size': 1206,
                                    'extended_size': 1210, 'issues': []}]}
        report = image_extent(bytes(1206), 'BUEIB', inventory)
        self.assertTrue(report['extra_region_missing'])
        self.assertEqual(report['present_extra_bytes'], 0)
        self.assertEqual(report['declared_extra_bytes'], 4)
        self.assertFalse(report['full_firmware_proven'])

    def test_only_exact_normal_or_extended_extents_are_accepted(self):
        inventory = {'selectors': [{'raw': {'name': 'BUE2D'}, 'normal_size': 3756,
                                    'extended_size': 3796, 'issues': []}]}
        self.assertFalse(image_extent(bytes(3796), 'BUE2D', inventory)['extra_region_missing'])
        for size in (3755, 3757, 3797):
            with self.assertRaises(ValueError):
                image_extent(bytes(size), 'BUE2D', inventory)

    def test_legacy_msl_time_and_rounding_remain_explicit_discrepancies(self):
        f = frame((495).to_bytes(2, 'little') + bytes(124))
        binary = b'BUE2D' + struct.pack('>i', 24) + f
        declarations = {name: {'type': 'Scalar', 'offset': '7', 'size': '2',
                               'scale': '0.1', 'translate': '-40', 'format': '0',
                               'uniqueid': str(index)} for index, name in enumerate(CHANNELS)}
        msl = ('"EcmDroid BUE2D"\nTime\t' + '\t'.join(CHANNELS)
               + '\n0.024\t' + '\t'.join(['10'] * len(CHANNELS)) + '\n').encode()
        result = compare_msl(binary, msl, declarations)
        self.assertEqual(result['msl_matching_ticks_per_second'], [1000])
        self.assertEqual(result['channels']['MAT']['mismatches'], 1)
        self.assertEqual(result['channels']['MAT']['nearest_integer_half_up_mismatches_if_format_0'], 0)

    def test_msl_is_not_aligned_to_corrupt_frames(self):
        f = bytearray(frame(bytes(126)))
        f[-1] ^= 1
        binary = b'BUE2D' + struct.pack('>i', 24) + bytes(f)
        msl = ('"BUE2D"\nTime\t' + '\t'.join(CHANNELS)
               + '\n0.024\t' + '\t'.join(['0'] * len(CHANNELS))).encode()
        with self.assertRaises(ValueError):
            compare_msl(binary, msl, {})


if __name__ == '__main__':
    unittest.main()
