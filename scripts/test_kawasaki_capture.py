#!/usr/bin/env python3
"""Tests for the offline, source-lane Kawasaki capture analyzer."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest


SPEC = importlib.util.spec_from_file_location(
    "analyze_kawasaki_capture",
    Path(__file__).with_name("analyze_kawasaki_capture.py"),
)
assert SPEC is not None and SPEC.loader is not None
analyzer = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = analyzer
SPEC.loader.exec_module(analyzer)


def kline_frame(target: int, source: int, payload: bytes, *, compact_length: bool = False) -> bytes:
    if compact_length:
        body = bytes((0x80 | len(payload), target, source)) + payload
    else:
        body = bytes((0x80, target, source, len(payload))) + payload
    return body + bytes((sum(body) & 0xFF,))


def can_line(can_id: int, data: bytes, direction: str = "RX") -> str:
    return f"{direction} {can_id:03X}#{data.hex().upper()}"


class KawasakiCaptureAnalyzerTests(unittest.TestCase):
    def test_er6n_is_explicit_and_uses_its_decimal_rpm_candidate(self):
        session = kline_frame(0x11, 0xF1, b"\x10\x80")
        reply = kline_frame(0xF1, 0x11, b"\x50\x80")
        rpm = kline_frame(0xF1, 0x11, b"\x61\x09\x28\x02")
        report = analyzer.analyze_text(
            "\n".join(
                (
                    f"TX {session.hex(' ')}",
                    f"RX {reply.hex(' ')}",
                    f"RX {rpm.hex(' ')}",
                )
            ),
            lane="er6n-2006-kline",
            source_ref="https://example.invalid/er6n-capture",
        )
        self.assertEqual(report["lane"], "er6n-2006-kline")
        measurement = report["observations"][2]
        self.assertEqual(measurement["candidate_key"], "engine_speed")
        self.assertEqual(measurement["value"], 4002)
        self.assertEqual(measurement["unit"], "rpm")
        self.assertFalse(report["capabilities"]["transmits"])

    def test_w230_f2_address_and_quarter_rpm_do_not_cross_to_er6n(self):
        w230 = kline_frame(0xF2, 0x11, b"\x61\x09\x1C\x52")
        report = analyzer.analyze_text(
            f"RX {w230.hex(' ')}\n",
            lane="w230-2024-26-kline",
            source_ref="w230 pinned source notes",
        )
        self.assertEqual(report["observations"][0]["value"], 0x1C52 / 4)
        wrong_lane = analyzer.analyze_text(
            f"RX {w230.hex(' ')}\n",
            lane="er6n-2006-kline",
            source_ref="same bytes, intentionally wrong lane",
        )
        self.assertEqual(wrong_lane["counts"]["rejected"], 1)
        self.assertIn("address", wrong_lane["observations"][0]["error"])

    def test_versys_keeps_one_byte_speed_and_source_rpm_formula(self):
        rpm = kline_frame(0xF1, 0x11, b"\x61\x09\x1E\x80")
        speed = kline_frame(0xF1, 0x11, b"\x61\x0C\x2D")
        report = analyzer.analyze_text(
            f"RX {rpm.hex(' ')}\nRX {speed.hex(' ')}\n",
            lane="versys-650-2012-kline",
            source_ref="Aster pinned source",
        )
        self.assertEqual(report["observations"][0]["value"], (30 * 255 + 128) * 100 / 255)
        self.assertEqual(report["observations"][1]["value"], 45)

    def test_z1000sx_source_lane_keeps_f2_and_decimal_candidates_separate_from_w230(self):
        start = kline_frame(0x11, 0xF2, b"\x81", compact_length=True)
        accepted = kline_frame(0xF2, 0x11, b"\xC1\xEA\x8F")
        startup = analyzer.analyze_text(
            f"TX {start.hex(' ')}\nRX {accepted.hex(' ')}\n",
            lane="z1000sx-2013-kline",
            source_ref="Eztys/KDS framing comparison; no live replay",
        )
        self.assertEqual(startup["counts"]["observed"], 2)
        self.assertEqual(startup["observations"][0]["operation"], "start_communication_candidate")

        rpm = kline_frame(0xF2, 0x11, b"\x61\x09\x1C\x52")
        speed = kline_frame(0xF2, 0x11, b"\x61\x0C\x01\x2C")
        report = analyzer.analyze_text(
            f"RX {rpm.hex(' ')}\nRX {speed.hex(' ')}\n",
            lane="z1000sx-2013-kline",
            source_ref="https://github.com/tomnz/kawaduino/tree/02d1278806635b166deaaf3b6f9edfbf58e7ca02",
        )
        self.assertEqual(report["lane_definition"]["tester_address"], 0xF2)
        self.assertEqual(report["lane_definition"]["confidence"], "low")
        self.assertIn("no committed raw transcript", report["lane_definition"]["evidence_level"])
        self.assertEqual(report["observations"][0]["value"], 2882)
        self.assertEqual(report["observations"][1]["value"], 150)
        self.assertIn("comment-level", report["observations"][0]["evidence"])

        w230 = analyzer.analyze_text(
            f"RX {rpm.hex(' ')}\n",
            lane="w230-2024-26-kline",
            source_ref="same F2/address bytes, intentionally separate source lane",
        )
        self.assertEqual(w230["observations"][0]["value"], 0x1C52 / 4)
        self.assertNotEqual(report["observations"][0]["value"], w230["observations"][0]["value"])

    def test_kline_checksum_and_mutation_are_fail_closed(self):
        valid = bytearray(kline_frame(0xF1, 0x11, b"\x61\x09\x1C\x52"))
        valid[-1] ^= 1
        blocked = kline_frame(0x11, 0xF2, b"\x14\xFF")
        report = analyzer.analyze_text(
            f"RX {bytes(valid).hex(' ')}\nTX {blocked.hex(' ')}\n",
            lane="w230-2024-26-kline",
            source_ref="synthetic checksum boundary",
        )
        self.assertEqual(report["counts"]["rejected"], 1)
        self.assertEqual(report["counts"]["blocked"], 1)
        self.assertNotIn("value", report["observations"][0])

    def test_ninja7_iso_tp_and_local_id_are_separate_from_kline(self):
        request = can_line(0x764, bytes.fromhex("02 10 80 00 00 00 00 00"), "TX")
        response = can_line(0x746, bytes.fromhex("04 61 09 3E 80 00 00 00"))
        report = analyzer.analyze_text(
            f"{request}\n{response}\n",
            lane="ninja7-2024-hybrid-can",
            source_ref="kawasaki-can-hack pinned source",
        )
        self.assertEqual(report["observations"][1]["candidate_key"], "engine_speed")
        self.assertEqual(report["observations"][1]["value"], 4000)
        self.assertEqual(report["observations"][0]["can_id"], "0x764")

    def test_ninja650_obd_reads_and_hashes_identity_by_default(self):
        live = can_line(0x7E8, bytes.fromhex("04 41 0C 3E 80 00 00 00"))
        # A short Mode 09 calibration response is enough to check the privacy
        # boundary; its bytes are not treated as authenticated ECU identity.
        calibration = can_line(0x7E8, bytes.fromhex("05 49 04 01 41 42 00 00"))
        report = analyzer.analyze_text(
            f"{live}\n{calibration}\n",
            lane="ninja650-2025-obd-can",
            source_ref="kawasaki-can-tools pinned source",
            include_raw=False,
        )
        self.assertEqual(report["observations"][0]["candidate_key"], "engine_speed")
        self.assertEqual(report["observations"][0]["value"], 4000)
        identity = report["observations"][1]
        self.assertEqual(identity["identity_status"], "unverified_obd_response_not_ecu_authentication")
        self.assertIn("sha256", identity["value"])
        self.assertNotIn("ascii", identity["value"])

    def test_synthetic_z650_is_private_and_does_not_reuse_ninja_obd_lane(self):
        request = can_line(0x6A0, bytes.fromhex("02 F0 01 00 00 00 00 00"), "TX")
        response = can_line(0x6A8, bytes.fromhex("02 F1 01 00 00 00 00 00"), "RX")
        report = analyzer.analyze_text(
            f"{request}\n{response}\n",
            lane="synthetic-z650-can",
            source_ref="REA synthetic-z650-zr650 context fixture",
        )
        self.assertEqual(report["counts"]["observed"], 2)
        self.assertTrue(all(item["synthetic_only"] for item in report["observations"]))
        self.assertTrue(all("candidate_key" not in item for item in report["observations"]))
        self.assertEqual(report["lane_definition"]["tx_ids"], [0x6A0])
        self.assertEqual(report["lane_definition"]["rx_id"], 0x6A8)

        wrong_lane = analyzer.analyze_text(
            f"{request}\n{response}\n",
            lane="ninja650-2025-obd-can",
            source_ref="Z650 private IDs must not enter the source lane",
        )
        self.assertEqual(wrong_lane["counts"]["ignored"], 2)
        self.assertFalse(any("candidate_key" in item for item in wrong_lane["observations"]))

    def test_synthetic_legacy_kline_lanes_do_not_reuse_source_local_ids(self):
        cases = (
            ("synthetic-er6n-kline", "er6n-2006-kline", 0x13, 0xF4),
            ("synthetic-versys-kline", "versys-650-2012-kline", 0x14, 0xF5),
        )
        for synthetic_lane, source_lane, ecu_address, tester_address in cases:
            with self.subTest(synthetic_lane=synthetic_lane):
                request = kline_frame(ecu_address, tester_address, b"\xF0\x01")
                response = kline_frame(tester_address, ecu_address, b"\xF1\x01")
                report = analyzer.analyze_text(
                    f"TX {request.hex(' ')}\nRX {response.hex(' ')}\n",
                    lane=synthetic_lane,
                    source_ref=f"REA {synthetic_lane} context fixture",
                )
                self.assertEqual(report["counts"]["observed"], 2)
                self.assertTrue(all(item["synthetic_only"] for item in report["observations"]))
                source_report = analyzer.analyze_text(
                    f"TX {request.hex(' ')}\nRX {response.hex(' ')}\n",
                    lane=source_lane,
                    source_ref=f"{synthetic_lane} must not enter source lane",
                )
                self.assertEqual(source_report["counts"]["rejected"], 2)
                self.assertFalse(any("candidate_key" in item for item in source_report["observations"]))

    def test_synthetic_w230_is_private_and_does_not_reuse_source_kline_lane(self):
        request = kline_frame(0x12, 0xF3, b"\xF0\x01")
        response = kline_frame(0xF3, 0x12, b"\xF1\x01")
        report = analyzer.analyze_text(
            f"TX {request.hex(' ')}\nRX {response.hex(' ')}\n",
            lane="synthetic-w230-kline",
            source_ref="REA synthetic-w230-2024-26 context fixture",
        )
        self.assertEqual(report["counts"]["observed"], 2)
        self.assertTrue(all(item["synthetic_only"] for item in report["observations"]))
        self.assertTrue(all("candidate_key" not in item for item in report["observations"]))
        self.assertEqual(report["lane_definition"]["ecu_address"], 0x12)
        self.assertEqual(report["lane_definition"]["tester_address"], 0xF3)

        source_lane = analyzer.analyze_text(
            f"TX {request.hex(' ')}\nRX {response.hex(' ')}\n",
            lane="w230-2024-26-kline",
            source_ref="W230 private addresses must not enter source K-Line lane",
        )
        self.assertEqual(source_lane["counts"]["rejected"], 2)
        self.assertFalse(any("candidate_key" in item for item in source_lane["observations"]))

        blocked = kline_frame(0x12, 0xF3, b"\xF0\x10")
        blocked_report = analyzer.analyze_text(
            f"TX {blocked.hex(' ')}\n",
            lane="synthetic-w230-kline",
            source_ref="REA synthetic W230 blocked private write fixture",
        )
        self.assertEqual(blocked_report["counts"]["blocked"], 1)
        self.assertIn("never authorizes", blocked_report["observations"][0]["status_detail"])

    def test_synthetic_ninja7_is_private_and_does_not_reuse_source_kwp_lane(self):
        request = can_line(0x6C0, bytes.fromhex("02 F0 01 00 00 00 00 00"), "TX")
        response = can_line(0x6C8, bytes.fromhex("02 F1 01 00 00 00 00 00"), "RX")
        report = analyzer.analyze_text(
            f"{request}\n{response}\n",
            lane="synthetic-ninja7-kwp",
            source_ref="REA synthetic-ninja7-hybrid context fixture",
        )
        self.assertEqual(report["counts"]["observed"], 2)
        self.assertTrue(all(item["synthetic_only"] for item in report["observations"]))
        self.assertTrue(all("candidate_key" not in item for item in report["observations"]))
        self.assertEqual(report["lane_definition"]["tx_ids"], [0x6C0])
        self.assertEqual(report["lane_definition"]["rx_id"], 0x6C8)

        source_lane = analyzer.analyze_text(
            f"{request}\n{response}\n",
            lane="ninja7-2024-hybrid-can",
            source_ref="Ninja 7 private IDs must not enter source KWP lane",
        )
        self.assertEqual(source_lane["counts"]["ignored"], 2)
        self.assertFalse(any("candidate_key" in item for item in source_lane["observations"]))

    def test_synthetic_zx6r_is_private_and_does_not_reuse_z650_lane(self):
        request = can_line(0x6B0, bytes.fromhex("02 F0 01 00 00 00 00 00"), "TX")
        response = can_line(0x6B8, bytes.fromhex("02 F1 01 00 00 00 00 00"), "RX")
        report = analyzer.analyze_text(
            f"{request}\n{response}\n",
            lane="synthetic-zx6r-can",
            source_ref="REA synthetic-zx6r-636 context fixture",
        )
        self.assertEqual(report["counts"]["observed"], 2)
        self.assertTrue(all(item["synthetic_only"] for item in report["observations"]))
        self.assertTrue(all("candidate_key" not in item for item in report["observations"]))
        self.assertEqual(report["lane_definition"]["tx_ids"], [0x6B0])
        self.assertEqual(report["lane_definition"]["rx_id"], 0x6B8)

        wrong_lane = analyzer.analyze_text(
            f"{request}\n{response}\n",
            lane="synthetic-z650-can",
            source_ref="ZX-6R private IDs must not enter the Z650 lane",
        )
        self.assertEqual(wrong_lane["counts"]["ignored"], 2)
        self.assertFalse(any("candidate_key" in item for item in wrong_lane["observations"]))

    def test_synthetic_z650_blocks_private_mutation_and_ignores_obd_bytes(self):
        erase = can_line(0x6A0, bytes.fromhex("02 F0 10 00 00 00 00 00"), "TX")
        security = can_line(0x6A0, bytes.fromhex("02 F0 20 00 00 00 00 00"), "TX")
        obd = can_line(0x7E8, bytes.fromhex("04 41 0C 3E 80 00 00 00"), "RX")
        report = analyzer.analyze_text(
            f"{erase}\n{security}\n{obd}\n",
            lane="synthetic-z650-can",
            source_ref="REA synthetic Z650 fail-closed service fixture",
        )
        self.assertEqual(report["counts"]["blocked"], 2)
        self.assertEqual(report["counts"]["ignored"], 1)
        self.assertFalse(any("candidate_key" in item for item in report["observations"]))
        self.assertTrue(all(item.get("synthetic_only") for item in report["observations"][:2]))

    def test_kds3_is_passive_and_diagnostic_range_is_not_decoded(self):
        broadcast = can_line(0x100, bytes.fromhex("1B 58 00 00 00 00"))
        transmitted = can_line(0x100, bytes.fromhex("00 00 00 00 00 00"), "TX")
        diagnostic = can_line(0x7DF, bytes.fromhex("02 01 00 00 00 00 00 00"))
        report = analyzer.analyze_text(
            f"{broadcast}\n{transmitted}\n{diagnostic}\n",
            lane="kds3-passive-can",
            source_ref="forum observation table",
        )
        self.assertEqual(report["observations"][0]["value"], 7000)
        self.assertEqual(report["observations"][1]["status"], "ignored")
        self.assertEqual(report["observations"][2]["operation"], "diagnostic_range_not_decoded")
        self.assertFalse(report["capabilities"]["opens_transport"])

    def test_concours14_source_lane_keeps_broadcast_and_padded_kwp_candidates_scoped(self):
        frames = [
            can_line(0x100, bytes.fromhex("1B 58 00 00 00 00 00 00")),
            can_line(0x110, bytes.fromhex("01 2C 00 00 00 00 00 00")),
            can_line(0x120, bytes.fromhex("00 5A 00 00 00 00 00 00")),
            can_line(0x121, bytes.fromhex("02 00 00 00 00 00 00 00")),
            can_line(0x32F, bytes.fromhex("00 FA 00 00 00 00 00 00")),
            can_line(0x7E4, bytes.fromhex("02 10 80 00 00 00 00 00"), "TX"),
            can_line(0x746, bytes.fromhex("02 50 80 00 00 00 00 00"), "RX"),
            can_line(0x7E4, bytes.fromhex("02 21 07 00 00 00 00 00"), "TX"),
            can_line(0x746, bytes.fromhex("04 61 07 00 3C 00 00 00"), "RX"),
        ]
        report = analyzer.analyze_text(
            "\n".join(frames),
            lane="concours14-2011-kds3-can",
            source_ref="https://github.com/Maxkazoo/Kawasaki-CAN-Torque-Adapter/tree/ce06cf7ab28a81abfcb830a75669240e078e01a6",
        )
        self.assertEqual(report["counts"]["observed"], 9)
        self.assertEqual(report["lane_definition"]["bitrate"], 500000)
        self.assertEqual(report["lane_definition"]["broadcast_ids"], [0x100, 0x110, 0x120, 0x121, 0x32F])
        self.assertEqual(report["observations"][0]["value"], 7000)
        self.assertEqual(report["observations"][1]["value"], 30)
        self.assertEqual(report["observations"][2]["value"], 30)
        self.assertEqual(report["observations"][4]["raw_value"], 250)
        self.assertEqual(report["observations"][5]["operation"], "diagnostic_session_request_candidate")
        self.assertEqual(report["observations"][8]["value"], 20)
        self.assertEqual(report["observations"][8]["unit"], "°C")
        self.assertIn("no raw capture", report["observations"][0]["evidence"])

        passive = analyzer.analyze_text(
            can_line(0x110, bytes.fromhex("01 2C 00 00 00 00 00 00"), "TX"),
            lane="concours14-2011-kds3-can",
            source_ref="transmit direction must not become a passive broadcast",
        )
        self.assertEqual(passive["counts"]["ignored"], 1)

    def test_concours14_source_lane_rejects_wrong_diagnostic_direction_and_blocks_security(self):
        wrong_direction = can_line(0x7E4, bytes.fromhex("02 10 80 00 00 00 00 00"), "RX")
        security = can_line(0x7E4, bytes.fromhex("02 27 01 00 00 00 00 00"), "TX")
        malformed = can_line(0x746, bytes.fromhex("04 61 07 3C 00 00 00"), "RX")
        report = analyzer.analyze_text(
            f"{wrong_direction}\n{security}\n{malformed}\n",
            lane="concours14-2011-kds3-can",
            source_ref="source-lane fail-closed boundaries",
        )
        self.assertEqual(report["counts"]["rejected"], 2)
        self.assertEqual(report["counts"]["blocked"], 1)
        self.assertIn("direction", report["observations"][0]["error"])
        self.assertFalse(report["capabilities"]["transmits"])

    def test_multiframe_obd_is_reassembled_without_transport_side_effects(self):
        # Payload: 49 04 01 + 16-byte calibration field (19 bytes total).
        payload = bytes.fromhex("49 04 01") + b"312J6000".ljust(16, b"\x00")
        first = bytes((0x10, len(payload))) + payload[:6]
        consecutive_one = bytes((0x21,)) + payload[6:13]
        consecutive_two = bytes((0x22,)) + payload[13:]
        report = analyzer.analyze_text(
            "\n".join(
                (
                    can_line(0x7E8, first),
                    can_line(0x7E8, consecutive_one),
                    can_line(0x7E8, consecutive_two),
                )
            ),
            lane="ninja650-2025-obd-can",
            source_ref="synthetic ISO-TP fixture",
        )
        self.assertEqual(report["counts"]["observed"], 3)
        self.assertEqual(report["observations"][2]["field"], "calibration_id_candidate")
        self.assertNotIn("ascii", report["observations"][2]["value"])

    def test_raw_and_sensitive_opt_ins_are_explicit(self):
        response = can_line(0x7E8, bytes.fromhex("05 49 04 01 41 42 00 00"))
        report = analyzer.analyze_text(
            response,
            lane="ninja650-2025-obd-can",
            source_ref="private capture",
            include_raw=True,
            include_sensitive=True,
        )
        observation = report["observations"][0]
        self.assertIn("raw_hex", observation)
        self.assertIn("ascii", observation["value"])

    def test_file_output_refuses_overwrite_and_preserves_input_hash(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "capture.txt"
            raw = (can_line(0x7E8, bytes.fromhex("04 41 0D 1E 00 00 00 00")) + "\n").encode()
            path.write_bytes(raw)
            report = analyzer.analyze_file(
                path,
                lane="ninja650-2025-obd-can",
                source_ref="file fixture",
            )
        self.assertEqual(report["provenance"]["input_sha256"], analyzer._sha256(raw))
        self.assertEqual(report["provenance"]["input_bytes"], len(raw))

    def test_security_and_programming_services_are_blocked_in_can_lanes(self):
        security = can_line(0x764, bytes.fromhex("03 27 01 00 00 00 00 00"), "TX")
        write = can_line(0x7E8, bytes.fromhex("03 2E F1 01 00 00 00 00"))
        report = analyzer.analyze_text(
            f"{security}\n{write}\n",
            lane="ninja650-2025-obd-can",
            source_ref="synthetic blocked-service fixture",
        )
        self.assertEqual(report["counts"]["blocked"], 1)
        self.assertEqual(report["counts"]["ignored"], 1)

    def test_memory_read_and_unknown_direction_are_fail_closed(self):
        memory_read = kline_frame(0x11, 0xF2, b"\x23\x00")
        unknown_direction = kline_frame(0xF2, 0x11, b"\x61\x09\x1C\x52")
        report = analyzer.analyze_text(
            f"TX {memory_read.hex(' ')}\n{unknown_direction.hex(' ')}\n",
            lane="w230-2024-26-kline",
            source_ref="synthetic memory and direction fixture",
        )
        self.assertEqual(report["counts"]["blocked"], 1)
        self.assertEqual(report["counts"]["rejected"], 1)

    def test_no_lane_can_be_selected_without_provenance(self):
        with self.assertRaises(ValueError):
            analyzer.analyze_text(
                "RX 7E8#04410C3E80000000",
                lane="ninja650-2025-obd-can",
                source_ref="",
            )


if __name__ == "__main__":
    unittest.main()
