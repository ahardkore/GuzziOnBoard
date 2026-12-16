"""Synthetic-only tests; none of these byte strings is a hardware capture."""

import unittest

from guzzionboard.nlk_offline_research import (
    advance_write_scheduler_candidate,
    build_af_grid1_v90_page_candidate,
    build_af_grid1_v92_page_candidate,
    build_af_grid_v92_page_candidate,
    build_ect_inj_page_candidate,
    build_simple_command_candidate,
    build_write_envelope_candidate,
    decode_a1_candidate,
    decode_a1_motor_fields_candidate,
    decode_ect_inj_fragment_candidate,
    decode_map_motor_fragment_candidate,
    decode_online_brand_label_candidate,
    ect_inj_integer_to_raw_candidate,
    encode_raw_u16_be_candidate,
    format_to1hex_fragment_candidate,
    format_to2hex_fragment_candidate,
    inspect_candidate_checks,
    match_write_suffix_candidate,
    oil_tab_integer_to_raw_candidate,
    serialize_ect_raw_rows_candidate,
    serialize_idle_option_two_row_v92_candidate,
    trace_bulk_writer_dispatch_candidate,
    trace_host_no_data_timeout_candidate,
    trace_host_tx_timer_candidate,
    trace_single_grid_writer_caller_candidate,
    trace_write_response_dispatch_candidate,
)


class CandidateChecksTest(unittest.TestCase):
    def test_nine_byte_synthetic(self):
        r = inspect_candidate_checks(bytes.fromhex("10 01 02 03 04 05 06 25 ef"))
        self.assertEqual(
            (r.length, r.first_last_complement, r.penultimate_sum), (9, True, True)
        )

    def test_53_byte_synthetic(self):
        r = inspect_candidate_checks(bytes([0xA2] + [0] * 50 + [0xA2, 0x5D]))
        self.assertEqual(
            (r.length, r.first_last_complement, r.penultimate_sum), (53, True, True)
        )

    def test_bad_checksum_and_complement_are_distinct(self):
        bad_sum = inspect_candidate_checks(bytes.fromhex("10 01 02 03 04 05 06 24 ef"))
        bad_end = inspect_candidate_checks(bytes.fromhex("10 01 02 03 04 05 06 25 ee"))
        self.assertEqual(
            (bad_sum.first_last_complement, bad_sum.penultimate_sum), (True, False)
        )
        self.assertEqual(
            (bad_end.first_last_complement, bad_end.penultimate_sum), (False, True)
        )

    def test_sum_wraps_at_256(self):
        r = inspect_candidate_checks(bytes.fromhex("ff ff 00 00 00 00 00 fe 00"))
        self.assertTrue(r.first_last_complement)
        self.assertTrue(r.penultimate_sum)

    def test_unsupported_lengths_rejected(self):
        for n in (0, 7, 8, 10, 52, 54, 1024):
            with self.subTest(n=n), self.assertRaises(ValueError):
                inspect_candidate_checks(bytes(n))

    def test_mutable_and_non_byte_inputs_rejected(self):
        for data in (bytearray(9), memoryview(bytes(9)), "00" * 9, [0] * 9):
            with self.subTest(type=type(data)), self.assertRaises(TypeError):
                inspect_candidate_checks(data)

    def test_passing_checks_does_not_mean_valid_protocol_message(self):
        r = inspect_candidate_checks(bytes.fromhex("10 01 02 03 04 05 06 25 ef"))
        self.assertFalse(hasattr(r, "valid"))
        self.assertFalse(hasattr(r, "supported"))
        self.assertFalse(hasattr(r, "authorized"))


def synthetic_a1(rpm: int = 0x1234, flags: int = 0) -> bytes:
    frame = bytearray(53)
    frame[0] = 0xA1
    frame[6:8] = rpm.to_bytes(2, "big")
    frame[49] = 0x42
    frame[50] = flags
    frame[51] = sum(frame[:51]) & 0xFF
    frame[52] = 0x5E
    return bytes(frame)


class A1CandidateTest(unittest.TestCase):
    def test_extracts_big_endian_raw_fields(self):
        r = decode_a1_candidate(synthetic_a1())
        self.assertEqual(
            (r.host_rpm_raw, r.host_ecu_id_raw, r.flags_raw), (0x1234, 0x42, 0)
        )
        self.assertEqual(decode_a1_candidate(synthetic_a1(0x3412)).host_rpm_raw, 0x3412)

    def test_other_flags_do_not_select_unmodeled_recording_branch(self):
        self.assertEqual(decode_a1_candidate(synthetic_a1(flags=0x10)).flags_raw, 0x10)

    def test_recording_branch_rejected(self):
        with self.assertRaises(ValueError):
            decode_a1_candidate(synthetic_a1(flags=0x04))

    def test_bad_checks_and_type_rejected(self):
        f = synthetic_a1()
        for broken in (
            f[:-2] + bytes([f[-2] ^ 1, f[-1]]),
            f[:-1] + b"\x5f",
            bytes([0xA2]) + f[1:],
        ):
            with self.subTest(frame=broken.hex()), self.assertRaises(ValueError):
                decode_a1_candidate(broken)
        with self.assertRaises(ValueError):
            decode_a1_candidate(bytes.fromhex("10 01 02 03 04 05 06 25 ef"))
        with self.assertRaises(TypeError):
            decode_a1_candidate(bytearray(f))


class A1MotorFieldsCandidateTest(unittest.TestCase):
    def test_selected_cil_samples(self):
        for values in ((0, 0, 0, 0), (1, 2, 127, 255), (255, 128, 255, 17)):
            with self.subTest(values=values):
                frame = bytearray(synthetic_a1())
                frame[38:42] = bytes(values)
                frame[51] = sum(frame[:51]) & 255
                result = decode_a1_motor_fields_candidate(bytes(frame))
                self.assertEqual(
                    (
                        result.host_motor_sum,
                        result.host_motor_tab,
                        result.host_motor_auto,
                        result.host_motor_map,
                    ),
                    (2 * values[0], 2 * values[1], values[2] - 128, values[3]),
                )

    def test_checks_and_recording_branch_are_enforced(self):
        with self.assertRaises(ValueError):
            decode_a1_motor_fields_candidate(synthetic_a1(flags=4))
        bad = bytearray(synthetic_a1())
        bad[38] ^= 1
        with self.assertRaises(ValueError):
            decode_a1_motor_fields_candidate(bytes(bad))
        with self.assertRaises(TypeError):
            decode_a1_motor_fields_candidate(bad)


class SimpleCommandTest(unittest.TestCase):
    def test_synthetic_vectors(self):
        vectors = {
            0x48: "48 48 6f 90 05",
            0x5A: "5a 5a 4b b4 05",
            0x77: "77 77 11 ee 05",
            0x8B: "8b 8b e9 16 05",
            0xAB: "ab ab a9 56 05",
        }
        for command, expected in vectors.items():
            with self.subTest(command=command):
                self.assertEqual(
                    build_simple_command_candidate(command), bytes.fromhex(expected)
                )

    def test_unsupported_commands_fail_closed(self):
        for command in (-1, 0, 0x69, 0x9A, 0xDC, 256):
            with self.subTest(command=command), self.assertRaises(ValueError):
                build_simple_command_candidate(command)
        for command in (True, 1.0, "72", None):
            with self.subTest(command=command), self.assertRaises(TypeError):
                build_simple_command_candidate(command)


class WriteEnvelopeTest(unittest.TestCase):
    def test_stubbed_grid_trace_vectors(self):
        self.assertEqual(
            build_write_envelope_candidate(0x10, bytes([1, 2, 3, 4])),
            bytes.fromhex("cd 10 01 02 03 04 18 e7 09"),
        )
        self.assertEqual(
            build_write_envelope_candidate(0x70, bytes([7])),
            bytes.fromhex("cd 70 07 bb 44 06"),
        )

    def test_bounded_length_and_sum_wrap(self):
        frame = build_write_envelope_candidate(0x10, bytes([255] * 250))
        self.assertEqual(len(frame), 255)
        self.assertEqual(frame[-1], 255)
        self.assertEqual(frame[-2], sum(frame[:-3]) & 255)
        self.assertEqual(frame[-3] + frame[-2], 255)
        for n in (0, 251):
            with self.subTest(n=n), self.assertRaises(ValueError):
                build_write_envelope_candidate(0x10, bytes(n))

    def test_page_and_payload_fail_closed(self):
        for page in (-1, 0, 0x11, 0x69, 0x71, 256):
            with self.subTest(page=page), self.assertRaises(ValueError):
                build_write_envelope_candidate(page, b"\x01")
        for page in (True, 16.0, "16"):
            with self.subTest(page=page), self.assertRaises(TypeError):
                build_write_envelope_candidate(page, b"\x01")
        with self.assertRaises(TypeError):
            build_write_envelope_candidate(0x10, bytearray([1]))


class GridOrderingTest(unittest.TestCase):
    def test_synthetic_grid_trace_and_envelope(self):
        payload = serialize_ect_raw_rows_candidate(((1, 2), (3, 4), (5, 6)))
        self.assertEqual(payload, bytes([5, 6, 3, 4, 1, 2]))
        frame = build_write_envelope_candidate(0x70, payload)
        self.assertEqual(frame[:2], bytes.fromhex("cd 70"))
        self.assertEqual(frame[2:-3], payload)
        self.assertEqual(frame[-2], sum(frame[:-3]) & 255)
        self.assertEqual(frame[-1], len(frame))

    def test_uneven_empty_bad_type_and_oversized_rejected(self):
        for rows in (
            (),
            ((),),
            ((1,), (2, 3)),
            ([1],),
            ((True,),),
            ((256,),),
            ((-1,),),
            ((1.0,),),
            (tuple(range(251)),),
        ):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                serialize_ect_raw_rows_candidate(rows)

    def test_af_grid1_v90_synthetic_trace(self):
        self.assertEqual(
            build_af_grid1_v90_page_candidate(((1, 2),), ((True, True),)),
            bytes.fromhex("cd 51 0a 14 c3 3c 07"),
        )
        self.assertEqual(
            build_af_grid1_v90_page_candidate(
                ((1, 2), (3, 4)), ((True, False), (False, True))
            ),
            bytes.fromhex("cd 51 00 28 0a 00 af 50 09"),
        )

    def test_af_grid1_v92_cil_traced_integer_domain(self):
        for value in range(26):
            for is_reference in (False, True):
                for page in (0x52, 0x53):
                    with self.subTest(
                        value=value, is_reference=is_reference, page=page
                    ):
                        encoded = (
                            value * 10
                            if is_reference
                            else (value * 10 + 128 if value <= 12 else value * 10 - 128)
                        )
                        checksum = (0xCD + page + encoded) & 255
                        self.assertEqual(
                            build_af_grid1_v92_page_candidate(
                                ((value,),), ((is_reference,),), page
                            ),
                            bytes((0xCD, page, encoded, 255 - checksum, checksum, 6)),
                        )
        self.assertEqual(
            build_af_grid1_v92_page_candidate(
                ((0, 12), (13, 25)), ((False, True), (False, True)), 0x52
            ),
            bytes.fromhex("cd 52 02 fa 80 78 ec 13 09"),
        )

    def test_af_v92_grid_selection_and_color_samples(self):
        for grid in range(1, 5):
            for subpage in (0, 1):
                for value in (0, 12, 13, 25):
                    for reference in (True, False):
                        with self.subTest(
                            grid=grid, subpage=subpage, value=value, reference=reference
                        ):
                            page = 0x50 + 2 * grid + subpage
                            encoded = (
                                value * 10
                                if reference
                                else (
                                    value * 10 + 128
                                    if value <= 12
                                    else value * 10 - 128
                                )
                            )
                            checksum = (0xCD + page + encoded) & 255
                            self.assertEqual(
                                build_af_grid_v92_page_candidate(
                                    ((value,),), ((reference,),), grid, subpage
                                ),
                                bytes(
                                    (0xCD, page, encoded, 255 - checksum, checksum, 6)
                                ),
                            )
        self.assertEqual(
            build_af_grid_v92_page_candidate(
                ((0, 12), (13, 25)), ((False, True), (False, True)), 1, 0
            ),
            bytes.fromhex("cd 52 02 fa 80 78 ec 13 09"),
        )

    def test_af_v92_grid_validation(self):
        for grid, subpage in ((0, 0), (5, 0), (1, -1), (1, 2)):
            with (
                self.subTest(grid=grid, subpage=subpage),
                self.assertRaises(ValueError),
            ):
                build_af_grid_v92_page_candidate(((1,),), ((True,),), grid, subpage)
        for grid, subpage in ((True, 0), (1, False), (1.0, 0), (1, "0")):
            with self.subTest(grid=grid, subpage=subpage), self.assertRaises(TypeError):
                build_af_grid_v92_page_candidate(((1,),), ((True,),), grid, subpage)
        self.assertEqual(
            build_af_grid_v92_page_candidate(((12,),), ((False,),), 1, 0),
            build_af_grid1_v92_page_candidate(((12,),), ((False,),), 0x52),
        )

    def test_af_v92_rejects_untraced_pages_and_shapes(self):
        for page in (0x51, 0x54, -1, 256):
            with self.subTest(page=page), self.assertRaises(ValueError):
                build_af_grid1_v92_page_candidate(((1,),), ((True,),), page)
        for page in (True, 82.0, "82"):
            with self.subTest(page=page), self.assertRaises(TypeError):
                build_af_grid1_v92_page_candidate(((1,),), ((True,),), page)
        with self.assertRaises(ValueError):
            build_af_grid1_v92_page_candidate(((1,),), ((True, False),), 0x52)
        with self.assertRaises(ValueError):
            build_af_grid1_v92_page_candidate(((26,),), ((False,),), 0x53)

    def test_af_rejects_mismatched_mask_and_unsupported_values(self):
        for rows, colors in [
            (((1, 2),), ()),
            (((1, 2),), ((True,),)),
            (((26,),), ((True,),)),
            (((-1,),), ((False,),)),
            (((1.0,),), ((True,),)),
            (((True,),), ((True,),)),
            ((), ()),
            (((1,),), ([True],)),
        ]:
            with (
                self.subTest(rows=rows, colors=colors),
                self.assertRaises((ValueError, TypeError)),
            ):
                build_af_grid1_v90_page_candidate(rows, colors)
        with self.assertRaises(TypeError):
            build_af_grid1_v90_page_candidate(((1,),), ((1,),))

    def test_ect_inj_exact_subset_and_grid(self):
        for value in range(0, 176, 25):
            with self.subTest(value=value):
                self.assertEqual(
                    ect_inj_integer_to_raw_candidate(value), value // 25 * 32
                )
        rows = ((25, 50), (75, 100), (125, 150))
        encoded_rows = tuple(
            tuple(ect_inj_integer_to_raw_candidate(v) for v in row) for row in rows
        )
        payload = serialize_ect_raw_rows_candidate(encoded_rows)
        self.assertEqual(payload, bytes.fromhex("a0 c0 60 80 20 40"))
        packet = build_write_envelope_candidate(0x70, payload)
        self.assertEqual(packet, bytes.fromhex("cd 70 a0 c0 60 80 20 40 22 dd 0b"))
        self.assertEqual(packet[-2], sum(packet[:-3]) & 255)
        self.assertEqual(packet[-1], len(packet))

    def test_ect_inj_composed_page_matches_cil_trace(self):
        rows = ((25, 50), (75, 100), (125, 150))
        self.assertEqual(
            build_ect_inj_page_candidate(rows),
            bytes.fromhex("cd 70 a0 c0 60 80 20 40 22 dd 0b"),
        )
        self.assertEqual(rows, ((25, 50), (75, 100), (125, 150)))

    def test_ect_inj_composed_page_rejects_bad_inputs(self):
        for rows in (
            (),
            ((25,), (50, 75)),
            ((25, 26),),
            ((True,),),
            ((200,),),
            (tuple([25] * 251),),
        ):
            with self.subTest(rows=rows), self.assertRaises((TypeError, ValueError)):
                build_ect_inj_page_candidate(rows)

    def test_ect_inj_rejects_nontraced_values(self):
        for value in (-25, 1, 26, 199, 200):
            with self.subTest(value=value), self.assertRaises(ValueError):
                ect_inj_integer_to_raw_candidate(value)
        for value in (True, 25.0, "25"):
            with self.subTest(value=value), self.assertRaises(TypeError):
                ect_inj_integer_to_raw_candidate(value)

    def test_oil_tab_integer_subset(self):
        for value, expected in ((0, 0), (1, 500), (8, 4000), (16, 8000)):
            with self.subTest(value=value):
                self.assertEqual(oil_tab_integer_to_raw_candidate(value), expected)
        self.assertEqual(
            encode_raw_u16_be_candidate((oil_tab_integer_to_raw_candidate(1),)),
            bytes.fromhex("01 f4"),
        )

    def test_oil_tab_intentionally_rejects_clamped_and_fractional_values(self):
        for value in (-1, 17):
            with self.subTest(value=value), self.assertRaises(ValueError):
                oil_tab_integer_to_raw_candidate(value)
        for value in (True, 1.0, "1"):
            with self.subTest(value=value), self.assertRaises(TypeError):
                oil_tab_integer_to_raw_candidate(value)

    def test_u16_cil_trace_values(self):
        self.assertEqual(
            encode_raw_u16_be_candidate((0, 1, 255, 256, 0x1234, 65535)),
            bytes.fromhex("00 00 00 01 00 ff 01 00 12 34 ff ff"),
        )

    def test_u16_input_bounds(self):
        for values in ((), (True,), (-1,), (65536,), (1.0,), (0,) * 126, [1, 2]):
            with self.subTest(values=values), self.assertRaises(ValueError):
                encode_raw_u16_be_candidate(values)
        self.assertEqual(len(encode_raw_u16_be_candidate((65535,) * 125)), 250)


class ByteFormatterCandidateTest(unittest.TestCase):
    def test_to1hex_bounded_format_and_accumulator(self):
        for value, accumulator, expected_text, expected_sum in (
            (0, 0, " 00", 0),
            (10, 250, " 0A", 4),
            (123, 42, " 7B", 165),
            (255, 1, " FF", 0),
        ):
            with self.subTest(value=value, accumulator=accumulator):
                self.assertEqual(
                    format_to1hex_fragment_candidate(value, accumulator),
                    (expected_text, expected_sum),
                )

    def test_to2hex_bounded_format_and_accumulator(self):
        for value, accumulator, expected_text, expected_sum in (
            (0, 0, " 00 00", 0),
            (0x0100, 255, " 01 00", 0),
            (0x00FF, 250, " 00 FF", 249),
            (0x1234, 250, " 12 34", 64),
            (0xFFFF, 1, " FF FF", 255),
        ):
            with self.subTest(value=value, accumulator=accumulator):
                self.assertEqual(
                    format_to2hex_fragment_candidate(value, accumulator),
                    (expected_text, expected_sum),
                )

    def test_to1hex_rejects_unmodeled_values(self):
        for value, accumulator in ((-1, 0), (256, 0), (1, -1), (1, 256)):
            with self.subTest(value=value, accumulator=accumulator), self.assertRaises(
                ValueError
            ):
                format_to1hex_fragment_candidate(value, accumulator)
        for value, accumulator in ((True, 0), (0, True), (1.0, 0), (0, "0")):
            with self.subTest(value=value, accumulator=accumulator), self.assertRaises(
                TypeError
            ):
                format_to1hex_fragment_candidate(value, accumulator)

    def test_to2hex_rejects_unmodeled_values(self):
        for value, accumulator in (
            (-1, 0),
            (65536, 0),
            (1, -1),
            (1, 256),
        ):
            with self.subTest(value=value, accumulator=accumulator), self.assertRaises(
                ValueError
            ):
                format_to2hex_fragment_candidate(value, accumulator)
        for value, accumulator in ((True, 0), (0, True), (1.0, 0), (0, "0")):
            with self.subTest(value=value, accumulator=accumulator), self.assertRaises(
                TypeError
            ):
                format_to2hex_fragment_candidate(value, accumulator)


class IdleOptionCandidateTest(unittest.TestCase):
    def test_traced_positions_and_percent_samples(self):
        self.assertEqual(
            serialize_idle_option_two_row_v92_candidate((1, 2, 3, 4, 5, 25)),
            bytes.fromhex("00 01 00 02 00 03 00 04 00 05 00 20"),
        )
        for percent, raw in ((0, 0), (25, 32), (50, 64), (75, 96), (100, 128)):
            with self.subTest(percent=percent):
                self.assertEqual(
                    serialize_idle_option_two_row_v92_candidate(
                        (0, 0, 0, 0, 0, percent)
                    ),
                    bytes(10) + raw.to_bytes(2, "big"),
                )
        for index in range(5):
            for value in (0, 1, 255, 256, 65535):
                values = [0] * 6
                values[index] = value
                expected = bytearray(12)
                expected[index * 2 : index * 2 + 2] = value.to_bytes(2, "big")
                self.assertEqual(
                    serialize_idle_option_two_row_v92_candidate(tuple(values)),
                    bytes(expected),
                )

    def test_rejects_untraced_shapes_and_values(self):
        for values in (
            [0] * 6,
            (),
            (0,) * 5,
            (0,) * 7,
            (6, 0, 0, 0, 0, 0),
            (0, 0, 0, 0, 0, 6),
        ):
            with self.subTest(values=values), self.assertRaises(ValueError):
                serialize_idle_option_two_row_v92_candidate(values)
        for values in ((True, 0, 0, 0, 0, 0), (0, 0, 0, 0, 0, 25.0)):
            with self.subTest(values=values), self.assertRaises(TypeError):
                serialize_idle_option_two_row_v92_candidate(values)


class OnlineBrandLabelCandidateTest(unittest.TestCase):
    def test_all_256_synthetic_byte_values(self):
        labels = ("HONDA", "YAMAHA", "Suzuki", "Benelli", "PIAGGIO")
        for raw in range(256):
            with self.subTest(raw=raw):
                result = decode_online_brand_label_candidate(raw)
                nibble = raw & 15
                self.assertEqual((result.raw_byte, result.low_nibble), (raw, nibble))
                self.assertEqual(
                    result.display_label, labels[nibble] if nibble < 5 else "Other"
                )

    def test_invalid_input_rejected(self):
        for value in (-1, 256):
            with self.subTest(value=value), self.assertRaises(ValueError):
                decode_online_brand_label_candidate(value)
        for value in (True, 0.0, "0", b"\x00"):
            with self.subTest(value=value), self.assertRaises(TypeError):
                decode_online_brand_label_candidate(value)


class EctInjReadFragmentCandidateTest(unittest.TestCase):
    def test_exhaustive_byte_domain_and_write_candidate_round_trip(self):
        for raw in range(256):
            with self.subTest(raw=raw):
                if raw <= 224 and raw % 32 == 0:
                    self.assertEqual(
                        decode_ect_inj_fragment_candidate(bytes([raw]), 1, 1),
                        ((raw // 32 * 25,),),
                    )
                else:
                    with self.assertRaises(ValueError):
                        decode_ect_inj_fragment_candidate(bytes([raw]), 1, 1)

        rows = ((25, 50), (75, 100), (125, 150))
        frame = build_ect_inj_page_candidate(rows)
        self.assertEqual(frame.hex(" "), "cd 70 a0 c0 60 80 20 40 22 dd 0b")
        self.assertEqual(decode_ect_inj_fragment_candidate(frame[2:-3], 3, 2), rows)

    def test_rejects_untraced_shapes_lengths_and_types(self):
        for fragment, rows, columns in (
            (bytes(4), 2, 2),
            (bytes(4), 3, 2),
            (bytes(1), 2, 2),
            (bytearray(1), 1, 1),
        ):
            with self.subTest(rows=rows, columns=columns, fragment=fragment):
                with self.assertRaises((TypeError, ValueError)):
                    decode_ect_inj_fragment_candidate(fragment, rows, columns)
        with self.assertRaises(TypeError):
            decode_ect_inj_fragment_candidate(bytes(1), True, 1)


class MapMotorFragmentCandidateTest(unittest.TestCase):
    def test_traced_traversal_and_byte_domain(self):
        self.assertEqual(
            decode_map_motor_fragment_candidate(bytes([1, 2, 3, 4, 5, 6]), 3, 2),
            ((5, 6), (3, 4), (1, 2)),
        )
        for value in range(256):
            with self.subTest(value=value):
                self.assertEqual(
                    decode_map_motor_fragment_candidate(bytes([value]), 1, 1),
                    ((value,),),
                )

    def test_invalid_type_shape_and_length(self):
        for rows, cols in ((0, 0), (2, 2), (1, 2), (3, 3)):
            with self.subTest(rows=rows, cols=cols), self.assertRaises(ValueError):
                decode_map_motor_fragment_candidate(bytes(6), rows, cols)
        for rows, cols in ((True, 1), (1, 1.0)):
            with self.subTest(rows=rows, cols=cols), self.assertRaises(TypeError):
                decode_map_motor_fragment_candidate(bytes(1), rows, cols)
        with self.assertRaises(ValueError):
            decode_map_motor_fragment_candidate(bytes(7), 3, 2)
        with self.assertRaises(TypeError):
            decode_map_motor_fragment_candidate(bytearray(1), 1, 1)


class HostWriteDispatchCandidateTest(unittest.TestCase):
    def test_bulk_page_matrix_for_synthetic_versions(self):
        expected = {
            (0, 9.0): 17,
            (0, 9.099): 17,
            (0, 9.1): 18,
            (0, 9.2): 18,
            (1, 9.0): 18,
            (1, 9.099): 18,
            (1, 9.1): 20,
            (1, 9.2): 20,
            (2, 9.0): 17,
            (2, 9.099): 17,
            (2, 9.1): 18,
            (2, 9.2): 18,
            (3, 9.0): 17,
            (3, 9.099): 17,
            (3, 9.1): 18,
            (3, 9.2): 18,
        }
        for (mode, version), page in expected.items():
            with self.subTest(mode=mode, version=version):
                result = trace_bulk_writer_dispatch_candidate(
                    mode,
                    version,
                    3,
                    com_ready=True,
                    data_valid=True,
                    password_allowed=True,
                )
                self.assertEqual(result.ecu_mode, mode)
                self.assertIs(result.pro_dgv_enter_flag, False)
                self.assertEqual(result.page_argument, page)
                self.assertIsNone(result.confirmation_resource_id)
                self.assertFalse(result.no_uart_refusal)
                self.assertIsNone(result.blocked_by)

    def test_bulk_modes_four_through_fifteen_take_host_refusal(self):
        for mode in range(4, 16):
            with self.subTest(mode=mode):
                result = trace_bulk_writer_dispatch_candidate(
                    mode,
                    9.2,
                    3,
                    com_ready=True,
                    data_valid=True,
                    password_allowed=True,
                )
                self.assertIsNone(result.page_argument)
                self.assertTrue(result.no_uart_refusal)
                self.assertEqual(result.blocked_by, "host-mode-refusal")

    def test_bulk_preflights_short_circuit_before_confirmation(self):
        cases = (
            (False, True, True, "communications-preflight"),
            (True, False, True, "calibration-data-preflight"),
            (True, True, False, "host-password-preflight"),
        )
        for com_ready, data_valid, password_allowed, reason in cases:
            with self.subTest(reason=reason):
                result = trace_bulk_writer_dispatch_candidate(
                    1,
                    9.2,
                    2,
                    com_ready=com_ready,
                    data_valid=data_valid,
                    password_allowed=password_allowed,
                    confirmation_accepted=True,
                )
                self.assertIsNone(result.page_argument)
                self.assertIsNone(result.confirmation_resource_id)
                self.assertFalse(result.no_uart_refusal)
                self.assertEqual(result.blocked_by, reason)

        first_failure = trace_bulk_writer_dispatch_candidate(
            1,
            9.2,
            2,
            com_ready=False,
            data_valid=False,
            password_allowed=False,
            confirmation_accepted=True,
        )
        self.assertEqual(first_failure.blocked_by, "communications-preflight")
        self.assertIsNone(first_failure.confirmation_resource_id)

        no_prompt_result_needed = trace_bulk_writer_dispatch_candidate(
            1,
            9.2,
            2,
            com_ready=False,
            data_valid=True,
            password_allowed=True,
        )
        self.assertEqual(no_prompt_result_needed.blocked_by, "communications-preflight")
        self.assertIsNone(no_prompt_result_needed.confirmation_resource_id)

    def test_bulk_confirmation_is_a_host_prompt_not_write_consent(self):
        rejected = trace_bulk_writer_dispatch_candidate(
            2,
            9.2,
            2,
            com_ready=True,
            data_valid=True,
            password_allowed=True,
            confirmation_accepted=False,
        )
        self.assertEqual(rejected.confirmation_resource_id, 108)
        self.assertEqual(rejected.blocked_by, "host-confirmation")
        self.assertIsNone(rejected.page_argument)

        accepted = trace_bulk_writer_dispatch_candidate(
            2,
            9.2,
            2,
            com_ready=True,
            data_valid=True,
            password_allowed=True,
            confirmation_accepted=True,
        )
        self.assertEqual(accepted.confirmation_resource_id, 108)
        self.assertEqual(accepted.page_argument, 18)
        self.assertIsNone(accepted.blocked_by)

        accepted_then_refused = trace_bulk_writer_dispatch_candidate(
            4,
            9.2,
            2,
            com_ready=True,
            data_valid=True,
            password_allowed=True,
            confirmation_accepted=True,
        )
        self.assertEqual(accepted_then_refused.confirmation_resource_id, 108)
        self.assertTrue(accepted_then_refused.no_uart_refusal)
        self.assertEqual(accepted_then_refused.blocked_by, "host-mode-refusal")

    def test_single_grid_caller_gate_records_only_synthetic_page(self):
        for mode in range(16):
            with self.subTest(mode=mode):
                page = 0xA0 + mode
                result = trace_single_grid_writer_caller_candidate(mode, page)
                if mode < 4:
                    self.assertIs(result.pro_dgv_enter_flag, True)
                    self.assertEqual(result.page_argument, page)
                    self.assertFalse(result.no_uart_refusal)
                    self.assertIsNone(result.blocked_by)
                else:
                    self.assertIsNone(result.page_argument)
                    self.assertTrue(result.no_uart_refusal)
                    self.assertEqual(result.blocked_by, "host-mode-refusal")

    def test_mode_page_and_confirmation_inputs_are_bounded(self):
        for mode in (-1, 16):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                trace_single_grid_writer_caller_candidate(mode, 0x52)
        for mode in (True, 1.0, "1"):
            with self.subTest(mode=mode), self.assertRaises(TypeError):
                trace_single_grid_writer_caller_candidate(mode, 0x52)
        for page in (-1, 256):
            with self.subTest(page=page), self.assertRaises(ValueError):
                trace_single_grid_writer_caller_candidate(1, page)
        for page in (True, 82.0, "82"):
            with self.subTest(page=page), self.assertRaises(TypeError):
                trace_single_grid_writer_caller_candidate(1, page)

        for version in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(version=version), self.assertRaises(ValueError):
                trace_bulk_writer_dispatch_candidate(
                    1,
                    version,
                    3,
                    com_ready=True,
                    data_valid=True,
                    password_allowed=True,
                )
        for version in (True, "9.2", None):
            with self.subTest(version=version), self.assertRaises(TypeError):
                trace_bulk_writer_dispatch_candidate(
                    1,
                    version,
                    3,
                    com_ready=True,
                    data_valid=True,
                    password_allowed=True,
                )
        with self.assertRaises(ValueError):
            trace_bulk_writer_dispatch_candidate(
                1,
                9.2,
                3,
                com_ready=True,
                data_valid=True,
                password_allowed=True,
                confirmation_accepted=True,
            )
        with self.assertRaises(TypeError):
            trace_bulk_writer_dispatch_candidate(
                1,
                9.2,
                2,
                com_ready=True,
                data_valid=True,
                password_allowed=True,
            )
        for response in (1, "yes", None):
            with self.subTest(response=response), self.assertRaises(TypeError):
                trace_bulk_writer_dispatch_candidate(
                    1,
                    9.2,
                    2,
                    com_ready=True,
                    data_valid=True,
                    password_allowed=True,
                    confirmation_accepted=response,
                )
        for flag in (1, "true", None):
            with self.subTest(flag=flag), self.assertRaises(TypeError):
                trace_bulk_writer_dispatch_candidate(
                    1,
                    9.2,
                    3,
                    com_ready=flag,
                    data_valid=True,
                    password_allowed=True,
                )


class HostWriteSuffixCandidateTest(unittest.TestCase):
    def test_only_the_final_cd_page_pair_is_observed(self):
        cases = (
            (b"", False),
            (b"\xcd", False),
            (b"\xcd\x52", True),
            (b"\x00\xcd\x52", True),
            (b"\x00\x00\x00\xcd\x52", True),
            (b"\xbc\x52", False),
            (b"\xcd\x53", False),
        )
        for candidate, expected in cases:
            with self.subTest(candidate=candidate.hex()):
                result = match_write_suffix_candidate(candidate, 0x52)
                self.assertEqual(result.candidate_length, len(candidate))
                self.assertEqual(result.expected_page, 0x52)
                self.assertIs(result.host_suffix_matches, expected)
                if len(candidate) < 2:
                    self.assertIsNone(result.marker)
                    self.assertIsNone(result.page)

    def test_matching_tail_does_not_validate_prefix_or_checksum(self):
        result = match_write_suffix_candidate(
            bytes.fromhex("ff 00 01 02 03 cd 52"), 0x52
        )
        self.assertTrue(result.host_suffix_matches)
        self.assertEqual((result.marker, result.page), (0xCD, 0x52))
        self.assertFalse(hasattr(result, "valid_frame"))
        self.assertFalse(hasattr(result, "write_succeeded"))
        self.assertFalse(hasattr(result, "persisted"))

    def test_suffix_candidate_rejects_mutable_and_invalid_page_inputs(self):
        with self.assertRaises(TypeError):
            match_write_suffix_candidate(bytearray(b"\xcd\x52"), 0x52)
        for page in (True, 82.0, "82"):
            with self.subTest(page=page), self.assertRaises(TypeError):
                match_write_suffix_candidate(b"\xcd\x52", page)
        for page in (-1, 256):
            with self.subTest(page=page), self.assertRaises(ValueError):
                match_write_suffix_candidate(b"\xcd\x52", page)


class HostWriteSchedulerStepCandidateTest(unittest.TestCase):
    def test_selected_page_transition_vectors(self):
        vectors = (
            (0x10, 9.0, 0, 1, 1, 0x11, False),
            (0x10, 9.0, 1, 2, 2, 0x22, False),
            (0x14, 9.0, 0, 2, 1, 0x21, False),
            (0x15, 9.2, 1, 2, 4, 0x24, False),
            (0x20, 9.2, 1, 3, 4, 0x34, False),
            (0x20, 9.2, 0, 2, 2, 0x22, False),
            (0x70, 9.0, 0, 8, 0, 0x80, False),
            (0xA0, 9.2, 1, 11, 0, None, True),
            (0xAA, 9.2, 0, 11, 0, None, True),
        )
        for page, version, mode, group, subpage, next_page, sets_bok in vectors:
            with self.subTest(page=page, version=version, mode=mode):
                result = advance_write_scheduler_candidate(page, version, mode)
                self.assertEqual(
                    (
                        result.current_page,
                        result.version,
                        result.ecu_mode,
                        result.group,
                        result.subpage,
                        result.next_page_argument,
                        result.host_sets_bok,
                    ),
                    (page, version, mode, group, subpage, next_page, sets_bok),
                )

    def test_recorded_cil_sweep_domain_and_output_invariants(self):
        for version in (9.0, 9.2):
            for mode in (0, 1):
                for page in range(0x10, 0xAB):
                    with self.subTest(page=page, version=version, mode=mode):
                        result = advance_write_scheduler_candidate(page, version, mode)
                        self.assertEqual(result.current_page, page)
                        self.assertEqual(result.version, version)
                        self.assertEqual(result.ecu_mode, mode)
                        self.assertIs(result.host_sets_bok, result.group > 10)
                        if result.host_sets_bok:
                            self.assertIsNone(result.next_page_argument)
                        else:
                            self.assertEqual(
                                result.next_page_argument,
                                result.group * 16 + result.subpage,
                            )
                            self.assertLessEqual(result.next_page_argument, 0xAA)

    def test_scheduler_rejects_inputs_outside_the_traced_domain(self):
        for page in (0x0F, 0xAB):
            with self.subTest(page=page), self.assertRaises(ValueError):
                advance_write_scheduler_candidate(page, 9.2, 0)
        for page in (True, 16.0, "16"):
            with self.subTest(page=page), self.assertRaises(TypeError):
                advance_write_scheduler_candidate(page, 9.2, 0)
        for version in (9.1, 9.099, float("nan"), float("inf")):
            with self.subTest(version=version), self.assertRaises(ValueError):
                advance_write_scheduler_candidate(0x10, version, 0)
        for version in (True, "9.2", None):
            with self.subTest(version=version), self.assertRaises(TypeError):
                advance_write_scheduler_candidate(0x10, version, 0)
        for mode in (-1, 2):
            with self.subTest(mode=mode), self.assertRaises(ValueError):
                advance_write_scheduler_candidate(0x10, 9.2, mode)
        for mode in (True, 0.0, "0"):
            with self.subTest(mode=mode), self.assertRaises(TypeError):
                advance_write_scheduler_candidate(0x10, 9.2, mode)


class HostWriteResponseDispatchCandidateTest(unittest.TestCase):
    def test_cd_branch_records_selected_page_call(self):
        result = trace_write_response_dispatch_candidate(
            0xCD, 0x10, bytes.fromhex("00 cd 10")
        )
        self.assertTrue(result.suffix_check.host_suffix_matches)
        self.assertIs(result.pro_dgv_enter_flag, True)
        self.assertEqual(result.page_argument, 0x11)
        self.assertFalse(result.host_sets_bok)

    def test_cd_branch_host_flag_is_not_a_write_result(self):
        for page in (0x11, 0x52):
            with self.subTest(page=page):
                result = trace_write_response_dispatch_candidate(
                    0xCD, page, bytes((0xCD, page))
                )
                self.assertTrue(result.suffix_check.host_suffix_matches)
                self.assertIsNone(result.pro_dgv_enter_flag)
                self.assertIsNone(result.page_argument)
                self.assertTrue(result.host_sets_bok)

        mismatch = trace_write_response_dispatch_candidate(
            0xCD, 0x10, bytes.fromhex("bc 10")
        )
        self.assertFalse(mismatch.suffix_check.host_suffix_matches)
        self.assertFalse(mismatch.host_sets_bok)
        self.assertIsNone(mismatch.page_argument)

    def test_bc_branch_records_next_page_or_host_completion_flag(self):
        next_page = trace_write_response_dispatch_candidate(
            0xBC,
            0x10,
            bytes.fromhex("cd 10"),
            my_ecu_version=9.2,
            ecu_mode=0,
        )
        self.assertTrue(next_page.suffix_check.host_suffix_matches)
        self.assertIs(next_page.pro_dgv_enter_flag, False)
        self.assertEqual(next_page.page_argument, 0x11)
        self.assertFalse(next_page.host_sets_bok)

        host_done = trace_write_response_dispatch_candidate(
            0xBC,
            0xA0,
            bytes.fromhex("cd a0"),
            my_ecu_version=9.2,
            ecu_mode=1,
        )
        self.assertIsNone(host_done.pro_dgv_enter_flag)
        self.assertIsNone(host_done.page_argument)
        self.assertTrue(host_done.host_sets_bok)

    def test_bc_requires_scheduler_inputs_only_for_matching_suffix(self):
        mismatch = trace_write_response_dispatch_candidate(
            0xBC, 0x10, bytes.fromhex("cd 11")
        )
        self.assertFalse(mismatch.suffix_check.host_suffix_matches)
        self.assertIsNone(mismatch.page_argument)
        self.assertFalse(mismatch.host_sets_bok)

        with self.assertRaises(TypeError):
            trace_write_response_dispatch_candidate(0xBC, 0x10, bytes.fromhex("cd 10"))
        with self.assertRaises(ValueError):
            trace_write_response_dispatch_candidate(
                0xBC,
                0x10,
                bytes.fromhex("cd 10"),
                my_ecu_version=9.1,
                ecu_mode=0,
            )

    def test_unmodeled_state_and_unused_cd_inputs_are_rejected(self):
        with self.assertRaises(ValueError):
            trace_write_response_dispatch_candidate(0x69, 0x10, b"\xcd\x10")
        with self.assertRaises(TypeError):
            trace_write_response_dispatch_candidate(True, 0x10, b"\xcd\x10")
        with self.assertRaises(ValueError):
            trace_write_response_dispatch_candidate(
                0xCD, 0x10, b"\xcd\x10", my_ecu_version=9.2
            )


class HostTxTimerCandidateTest(unittest.TestCase):
    def test_ready_timer_records_switch_then_discards_send_result(self):
        for send_result in (False, True):
            with self.subTest(send_result=send_result):
                result = trace_host_tx_timer_candidate(
                    True,
                    True,
                    0x01,
                    0xCD,
                    com_tx_result_stub=send_result,
                )
                self.assertTrue(result.send_call_recorded)
                self.assertIs(result.com_tx_result_stub, send_result)
                self.assertTrue(result.com_tx_result_discarded)
                self.assertEqual(result.current_state_after, 0xCD)
                self.assertFalse(result.switch_mode_after)
                self.assertFalse(result.b_ready_tx_after)

    def test_ready_without_switch_keeps_state_but_clears_ready(self):
        result = trace_host_tx_timer_candidate(
            True, False, 0xBC, 0xCD, com_tx_result_stub=False
        )
        self.assertTrue(result.send_call_recorded)
        self.assertTrue(result.com_tx_result_discarded)
        self.assertEqual(result.current_state_after, 0xBC)
        self.assertFalse(result.switch_mode_after)
        self.assertFalse(result.b_ready_tx_after)

    def test_idle_timer_does_not_call_sender_or_change_switch(self):
        result = trace_host_tx_timer_candidate(False, True, 0xBC, 0xCD)
        self.assertFalse(result.send_call_recorded)
        self.assertIsNone(result.com_tx_result_stub)
        self.assertFalse(result.com_tx_result_discarded)
        self.assertEqual(result.current_state_after, 0xBC)
        self.assertTrue(result.switch_mode_after)
        self.assertFalse(result.b_ready_tx_after)

    def test_timer_candidate_rejects_invalid_flags_states_and_stub_results(self):
        for ready, switch in ((1, True), (True, 0), (None, False)):
            with self.subTest(ready=ready, switch=switch), self.assertRaises(TypeError):
                trace_host_tx_timer_candidate(ready, switch, 0, 1)
        for state in (-1, 256):
            with self.subTest(state=state), self.assertRaises(ValueError):
                trace_host_tx_timer_candidate(False, False, state, 1)
        for state in (True, 0.0, "0"):
            with self.subTest(state=state), self.assertRaises(TypeError):
                trace_host_tx_timer_candidate(False, False, state, 1)
        with self.assertRaises(TypeError):
            trace_host_tx_timer_candidate(True, False, 0, 1)
        with self.assertRaises(TypeError):
            trace_host_tx_timer_candidate(True, False, 0, 1, com_tx_result_stub=1)
        with self.assertRaises(ValueError):
            trace_host_tx_timer_candidate(False, False, 0, 1, com_tx_result_stub=False)


class HostNoDataTimeoutCandidateTest(unittest.TestCase):
    def test_timeout_uses_incremented_counter_and_strict_threshold(self):
        not_due = trace_host_no_data_timeout_candidate(0x69, 249, 250, n_no_rt_before=0)
        self.assertEqual(not_due.t_no_rx_after_increment, 250)
        self.assertEqual(not_due.t_no_rx_after, 250)
        self.assertFalse(not_due.timeout_due)
        self.assertEqual(not_due.n_no_rt_after, 0)
        self.assertEqual(not_due.action, "wait")
        self.assertIsNone(not_due.command_candidate)

        due = trace_host_no_data_timeout_candidate(0x69, 250, 250, n_no_rt_before=0)
        self.assertEqual(due.t_no_rx_after_increment, 251)
        self.assertEqual(due.t_no_rx_after, 0)
        self.assertTrue(due.timeout_due)
        self.assertEqual(due.n_no_rt_after, 1)
        self.assertEqual(due.action, "request-command-0x69")
        self.assertEqual(due.command_candidate, 0x69)

    def test_state_69_takes_online_path_at_n_no_rt_two_or_greater(self):
        for previous_count in (1, 2, 17):
            with self.subTest(previous_count=previous_count):
                result = trace_host_no_data_timeout_candidate(
                    0x69, 8, 8, n_no_rt_before=previous_count
                )
                self.assertEqual(result.n_no_rt_after, previous_count + 1)
                self.assertEqual(result.action, "pro-into-online-path")
                self.assertIsNone(result.command_candidate)
                self.assertEqual(result.t_no_rx_after, 0)

    def test_online_states_and_other_states_record_only_selected_branch(self):
        for state in (0, 1, 0x5A):
            with self.subTest(state=state):
                result = trace_host_no_data_timeout_candidate(state, 4, 4)
                self.assertEqual(result.action, "pro-into-online-path")
                self.assertIsNone(result.n_no_rt_after)
                self.assertIsNone(result.command_candidate)
                self.assertEqual(result.t_no_rx_after, 0)

        other = trace_host_no_data_timeout_candidate(0xBC, 4, 4)
        self.assertEqual(other.action, "no-retry-in-this-method")
        self.assertIsNone(other.n_no_rt_after)
        self.assertIsNone(other.command_candidate)
        self.assertEqual(other.t_no_rx_after, 0)

    def test_counter_and_threshold_types_bounds_and_overflow_are_rejected(self):
        for state in (True, -1, 256):
            with self.subTest(state=state):
                error = TypeError if type(state) is bool else ValueError
                with self.assertRaises(error):
                    trace_host_no_data_timeout_candidate(state, 0, 1)

        for counter in (True, 1.0, "1"):
            with self.subTest(counter=counter), self.assertRaises(TypeError):
                trace_host_no_data_timeout_candidate(counter, 0, 1)
            with self.subTest(counter=counter), self.assertRaises(TypeError):
                trace_host_no_data_timeout_candidate(0, counter, 1)
        for counter in (-1, 2**31 - 1):
            with self.subTest(counter=counter), self.assertRaises(ValueError):
                trace_host_no_data_timeout_candidate(0, counter, 1)

        for threshold in (True, "1"):
            with self.subTest(threshold=threshold), self.assertRaises(TypeError):
                trace_host_no_data_timeout_candidate(0, 0, threshold)
        for threshold in (0, -1, float("inf"), float("nan"), 10**400):
            with self.subTest(threshold=threshold), self.assertRaises(ValueError):
                trace_host_no_data_timeout_candidate(0, 0, threshold)

    def test_n_no_rt_is_required_only_for_state_69_and_checked_for_overflow(self):
        with self.assertRaises(TypeError):
            trace_host_no_data_timeout_candidate(0x69, 0, 1)
        for count in (True, 1.0, "1"):
            with self.subTest(count=count), self.assertRaises(TypeError):
                trace_host_no_data_timeout_candidate(0x69, 0, 1, n_no_rt_before=count)
        for count in (-1, 2**31 - 1):
            with self.subTest(count=count), self.assertRaises(ValueError):
                trace_host_no_data_timeout_candidate(0x69, 0, 1, n_no_rt_before=count)
        with self.assertRaises(ValueError):
            trace_host_no_data_timeout_candidate(0, 0, 1, n_no_rt_before=0)


if __name__ == "__main__":
    unittest.main()
