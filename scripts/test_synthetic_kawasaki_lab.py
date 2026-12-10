#!/usr/bin/env python3
"""Standard-library tests for the explicitly synthetic Kawasaki-shaped lab."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest



def load_module(name: str, filename: str):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


lab = load_module("synthetic_kawasaki_lab", "synthetic_kawasaki_lab.py")
analyzer = load_module("synthetic_capture_analyzer", "analyze_kawasaki_capture.py")


class SyntheticKawasakiLabTests(unittest.TestCase):
    def setUp(self):
        self.stock = lab.SyntheticImage.stock()
        self.plan = lab.build_plan([
            {"map": "lab_fuel_like_table", "row": 1, "col": 2, "expected_raw": 112, "value": 119},
            {"map": "lab_ignition_like_table", "row": 2, "col": 1, "expected_raw": -7, "value": -5},
            {"map": "lab_limiter", "row": 0, "col": 0, "expected_raw": 11000, "value": 11200},
        ], self.stock)
        self.tuned = self.plan["image"]

    def test_definition_is_a_profile_without_vehicle_fitment(self):
        definition = lab.definition()
        self.assertTrue(definition["synthetic_only"])
        self.assertEqual(definition["profile"]["id"], "synthetic-kds-lab")
        self.assertEqual(definition["profile"]["vehicle_mapping"], [])
        self.assertFalse(definition["profile"]["session"]["physical_supported"])
        self.assertTrue(definition["profile"]["session"]["simulator_supported"])
        self.assertFalse(definition["provenance"]["oem_calibration_evidence"])
        self.assertFalse(definition["capabilities"]["physical_ecu_write"])
        self.assertTrue(definition["capabilities"]["simulator_write"])
        self.assertTrue(any("invented" in warning for warning in definition["warnings"]))
        family = lab.definition("ninja650-ex650")
        self.assertEqual(family["research_context"]["source_lane"], "ninja650-2025-obd-can")
        self.assertFalse(family["research_context"]["real_fitment"])
        self.assertTrue(family["capabilities"]["simulator_dcan_programming"])
        self.assertTrue(family["capabilities"]["simulator_boot_mode"])
        z650 = lab.definition("z650-zr650")
        self.assertEqual(z650["profile"]["id"], "synthetic-z650-can-lab")
        self.assertEqual(z650["capture_lane"], "synthetic-z650-can")
        self.assertEqual(z650["profile"]["vehicle_mapping"], [])
        self.assertFalse(z650["profile"]["session"]["physical_supported"])
        self.assertTrue(z650["profile"]["session"]["simulator_supported"])
        self.assertFalse(z650["research_context"]["real_fitment"])
        self.assertFalse(z650["research_context"]["oem_calibration_evidence"])
        self.assertTrue(any("does not inherit Ninja 650 evidence" in warning for warning in z650["warnings"]))
        zx6r = lab.definition("zx6r-636")
        self.assertEqual(zx6r["profile"]["id"], "synthetic-zx6r-can-lab")
        self.assertEqual(zx6r["capture_lane"], "synthetic-zx6r-can")
        self.assertEqual(zx6r["profile"]["vehicle_mapping"], [])
        self.assertFalse(zx6r["profile"]["session"]["physical_supported"])
        self.assertTrue(zx6r["profile"]["session"]["simulator_supported"])
        self.assertFalse(zx6r["research_context"]["real_fitment"])
        self.assertFalse(zx6r["research_context"]["oem_calibration_evidence"])
        self.assertTrue(any("does not inherit EX650-family evidence" in warning for warning in zx6r["warnings"]))
        ninja7 = lab.definition("ninja7-hybrid")
        self.assertEqual(ninja7["profile"]["id"], "synthetic-ninja7-kwp-lab")
        self.assertEqual(ninja7["capture_lane"], "synthetic-ninja7-kwp")
        self.assertEqual(ninja7["profile"]["vehicle_mapping"], [])
        self.assertFalse(ninja7["profile"]["session"]["physical_supported"])
        self.assertTrue(ninja7["profile"]["session"]["simulator_supported"])
        self.assertFalse(ninja7["research_context"]["real_fitment"])
        self.assertFalse(ninja7["research_context"]["oem_calibration_evidence"])
        self.assertTrue(any("not KWP evidence" in warning for warning in ninja7["warnings"]))
        w230 = lab.definition("w230-2024-26")
        self.assertEqual(w230["profile"]["id"], "synthetic-w230-kline-lab")
        self.assertEqual(w230["capture_lane"], "synthetic-w230-kline")
        self.assertEqual(w230["profile"]["vehicle_mapping"], [])
        self.assertFalse(w230["profile"]["session"]["physical_supported"])
        self.assertTrue(w230["profile"]["session"]["simulator_supported"])
        self.assertFalse(w230["research_context"]["real_fitment"])
        self.assertFalse(w230["research_context"]["oem_calibration_evidence"])
        self.assertTrue(any("not W230 K-Line evidence" in warning for warning in w230["warnings"]))
        er6n = lab.definition("er6n-2006")
        self.assertEqual(er6n["profile"]["id"], "synthetic-er6n-kline-lab")
        self.assertEqual(er6n["capture_lane"], "synthetic-er6n-kline")
        self.assertEqual(er6n["profile"]["vehicle_mapping"], [])
        self.assertFalse(er6n["profile"]["session"]["physical_supported"])
        self.assertTrue(er6n["profile"]["session"]["simulator_supported"])
        self.assertFalse(er6n["research_context"]["real_fitment"])
        self.assertFalse(er6n["research_context"]["oem_calibration_evidence"])
        self.assertTrue(any("not ER-6n K-Line evidence" in warning for warning in er6n["warnings"]))
        versys = lab.definition("versys-650-2012")
        self.assertEqual(versys["profile"]["id"], "synthetic-versys-kline-lab")
        self.assertEqual(versys["capture_lane"], "synthetic-versys-kline")
        self.assertEqual(versys["profile"]["vehicle_mapping"], [])
        self.assertFalse(versys["profile"]["session"]["physical_supported"])
        self.assertTrue(versys["profile"]["session"]["simulator_supported"])
        self.assertFalse(versys["research_context"]["real_fitment"])
        self.assertFalse(versys["research_context"]["oem_calibration_evidence"])
        self.assertTrue(any("not Versys K-Line evidence" in warning for warning in versys["warnings"]))
        with self.assertRaises(ValueError):
            lab.definition("not-a-real-family")

        z1000sx = lab.definition("z1000sx-2013")
        self.assertEqual(z1000sx["profile"]["id"], "synthetic-z1000sx-kline-lab")
        self.assertEqual(z1000sx["capture_lane"], "synthetic-z1000sx-kline")
        self.assertEqual(z1000sx["profile"]["vehicle_mapping"], [])
        self.assertEqual(z1000sx["protocol"]["invented_kline_addresses"], {"ecu": "0x15", "tester": "0xF6"})
        self.assertFalse(z1000sx["research_context"]["real_fitment"])
        self.assertFalse(z1000sx["research_context"]["oem_calibration_evidence"])
        self.assertTrue(any("not Z1000SX K-Line evidence" in warning for warning in z1000sx["warnings"]))
        self.assertEqual(z1000sx["research_context"]["source_commit"], "02d1278806635b166deaaf3b6f9edfbf58e7ca02")
        self.assertTrue(all(lab._is_sha256_text(value) for value in z1000sx["research_context"]["source_hashes"].values()))

        concours = lab.definition("concours14-2011")
        self.assertEqual(concours["profile"]["id"], "synthetic-concours14-can-lab")
        self.assertEqual(concours["capture_lane"], "synthetic-concours14-can")
        self.assertEqual(concours["profile"]["vehicle_mapping"], [])
        self.assertEqual(concours["protocol"]["invented_arbitration_ids"], {"tx": "0x6D0", "rx": "0x6D8"})
        self.assertFalse(concours["research_context"]["real_fitment"])
        self.assertFalse(concours["research_context"]["oem_calibration_evidence"])
        self.assertTrue(any("not Concours/KDS3 evidence" in warning for warning in concours["warnings"]))
        self.assertEqual(concours["research_context"]["source_commit"], "ce06cf7ab28a81abfcb830a75669240e078e01a6")
        self.assertTrue(all(lab._is_sha256_text(value) for value in concours["research_context"]["source_hashes"].values()))

    def test_stock_and_definition_are_deterministic_and_validate(self):
        self.assertEqual(self.stock, lab.SyntheticImage.stock())
        validation = lab.validate_image(self.stock.data)
        self.assertTrue(validation["ok"], validation["errors"])
        self.assertEqual(validation["size"], lab.IMAGE_SIZE)
        self.assertEqual(validation["checksum"], lab._u16(self.stock.data, lab.CHECKSUM_OFFSET))
        rendered = self.stock.render()
        self.assertTrue(rendered["synthetic_only"])
        self.assertEqual(rendered["maps"]["lab_fuel_like_table"]["raw_values"][1][2], 112)
        self.assertEqual(rendered["maps"]["lab_ignition_like_table"]["raw_values"][2][1], -7)
        self.assertEqual(rendered["maps"]["lab_limiter"]["raw_values"][0][0], 11000)

    def test_edit_requires_source_lock_and_rewrites_invented_checksum(self):
        tuned, changes = self.stock.edit(self.plan["requested_changes"])
        self.assertEqual(tuned.data, self.tuned.data)
        self.assertEqual(len(changes), 3)
        self.assertNotEqual(tuned.sha256, self.stock.sha256)
        self.assertTrue(lab.validate_image(tuned.data)["ok"])
        stale = dict(self.plan["changes"][0])
        stale["expected_raw"] = 999
        with self.assertRaisesRegex(ValueError, "stale"):
            self.stock.edit([stale])

    def test_invalid_image_is_rejected_before_simulator_admission(self):
        broken = bytearray(self.tuned.data)
        broken[lab.TABLE_A_OFFSET] ^= 1
        report = lab.validate_image(broken)
        self.assertFalse(report["ok"])
        self.assertIn("sum16", " ".join(report["errors"]))
        with self.assertRaises(ValueError):
            lab.SyntheticImage.from_bytes(broken)

    def test_only_in_memory_transport_is_accepted(self):
        emulator = lab.SyntheticKdsLab()
        with self.assertRaises(lab.PhysicalTransportRejected):
            emulator.connect("serial")
        with self.assertRaises(lab.PhysicalTransportRejected):
            emulator.connect("can")
        emulator.connect()
        self.assertEqual(emulator.state, "default")
        self.assertTrue(emulator.connected)

    def test_reads_are_bounded_and_do_not_require_write_authorization(self):
        emulator = lab.SyntheticKdsLab(self.stock)
        emulator.connect()
        self.assertEqual(emulator.read_memory(0, 8), self.stock.data[:8])
        self.assertEqual(emulator.read_calibration(), self.stock.data)
        with self.assertRaisesRegex(ValueError, "64"):
            emulator.read_memory(0, lab.MAX_READ_BYTES + 1)
        with self.assertRaises(ValueError):
            emulator.read_memory(lab.IMAGE_SIZE - 1, 2)

    def test_invented_security_exchange_rejects_wrong_key_and_unlocks_right_key(self):
        emulator = lab.SyntheticKdsLab(self.stock)
        emulator.connect()
        seed = emulator.request_seed()
        self.assertEqual(len(seed), 4)
        with self.assertRaises(lab.SyntheticSecurityError):
            emulator.unlock(seed, b"wrong")
        with self.assertRaises(lab.SyntheticSecurityError):
            emulator.unlock(b"\x00\x00\x00\x00", lab.synthetic_security_key(seed))
        result = emulator.unlock(seed, lab.synthetic_security_key(seed))
        self.assertTrue(result["unlocked"])
        self.assertEqual(emulator.state, "unlocked")

    def test_full_simulator_program_readback_and_no_device_write(self):
        emulator = lab.SyntheticKdsLab(self.stock)
        emulator.connect()
        result = emulator.program_image(self.tuned)
        self.assertEqual(result["status"], "committed")
        self.assertTrue(result["readback"]["matches"])
        self.assertFalse(result["device_write"])
        self.assertFalse(result["readback"]["device_write"])
        self.assertEqual(emulator.image, self.tuned)
        self.assertEqual(emulator.state, "default")
        self.assertEqual(emulator.read_calibration(), self.tuned.data)

    def test_interruption_keeps_committed_image_and_recovery_discards_staging(self):
        emulator = lab.SyntheticKdsLab(self.stock)
        emulator.connect()
        result = emulator.program_image(self.tuned, interrupt_after_chunks=1)
        self.assertEqual(result["status"], "interrupted")
        self.assertEqual(emulator.state, "interrupted")
        self.assertEqual(emulator.image, self.stock)
        recovered = emulator.recover()
        self.assertEqual(recovered["status"], "recovered")
        self.assertEqual(emulator.state, "default")
        self.assertEqual(emulator.image, self.stock)
        self.assertEqual(emulator.read_calibration(), self.stock.data)

    def test_negative_state_and_range_cases_are_fail_closed(self):
        emulator = lab.SyntheticKdsLab(self.stock)
        emulator.connect()
        with self.assertRaises(lab.SyntheticSecurityError):
            emulator.begin_programming()
        with self.assertRaises(RuntimeError):
            emulator.write_chunk(lab.TABLE_A_OFFSET, b"\x00")
        seed = emulator.request_seed()
        emulator.unlock(seed, lab.synthetic_security_key(seed))
        emulator.begin_programming()
        with self.assertRaises(ValueError):
            emulator.write_chunk(0, b"\x00")
        with self.assertRaises(ValueError):
            emulator.write_chunk(lab.TABLE_A_OFFSET, b"\x00" * (lab.MAX_WRITE_BYTES + 1))
        emulator.interrupt_programming()
        emulator.recover()
        self.assertEqual(emulator.state, "default")
        with self.assertRaises(RuntimeError):
            emulator.recover()

    def test_generated_capture_is_explicitly_synthetic_and_analyzable_offline(self):
        emulator = lab.SyntheticKdsLab(self.stock)
        emulator.connect()
        capture = emulator.capture(plan_sha256=self.plan["plan_sha256"])
        report = analyzer.analyze_text(
            capture,
            lane="synthetic-kds-lab",
            source_ref="REA synthetic-kawasaki-lab/v1 test fixture",
        )
        self.assertEqual(report["counts"]["observed"], 6)
        self.assertEqual(report["counts"]["rejected"], 0)
        self.assertTrue(all(item["synthetic_only"] for item in report["observations"]))
        self.assertFalse(report["capabilities"]["transmits"])
        self.assertFalse(report["capabilities"]["ecu_write"])
        self.assertIn("not Kawasaki evidence", report["observations"][0]["status_detail"])

        malformed = capture.splitlines()[0] + " 00\n"
        malformed_report = analyzer.analyze_text(
            malformed,
            lane="synthetic-kds-lab",
            source_ref="REA synthetic malformed frame fixture",
        )
        self.assertEqual(malformed_report["counts"]["rejected"], 1)

        blocked = analyzer.analyze_text(
            lab._frame("tx", b"\xF0\x10"),
            lane="synthetic-kds-lab",
            source_ref="REA synthetic blocked-service fixture",
        )
        self.assertEqual(blocked["counts"]["blocked"], 1)
        self.assertIn("never authorizes", blocked["observations"][0]["status_detail"])

    def test_synthetic_dump_dcan_and_boot_mode_are_in_memory_only(self):
        dcan = lab.SyntheticNinja650ObdLab(self.stock)
        dcan.connect()
        self.assertEqual(dcan.read_synthetic_full_firmware_dump(), self.stock.data)
        programmed = dcan.program_synthetic_dcan(self.tuned)
        self.assertEqual(programmed["status"], "committed")
        self.assertEqual(programmed["protocol"], "invented-dcan-programming")
        self.assertFalse(programmed["physical_transport"])
        self.assertEqual(dcan.image, self.tuned)

        boot = lab.SyntheticNinja650ObdLab(self.stock)
        boot.connect()
        entered = boot.enter_synthetic_boot_mode()
        self.assertEqual(entered["status"], "bootloader-entered")
        self.assertEqual(boot.boot_mode_read(0, 8), self.stock.data[:8])
        with self.assertRaises(RuntimeError):
            boot.disconnect()
        boot_result = boot.program_synthetic_boot_mode(self.tuned)
        self.assertEqual(boot_result["status"], "committed")
        self.assertEqual(boot_result["protocol"], "invented-boot-mode")
        self.assertFalse(boot_result["physical_transport"])
        self.assertEqual(boot.image, self.tuned)

    def test_ninja650_context_uses_private_can_frames_and_synthetic_lane(self):
        emulator = lab.SyntheticNinja650ObdLab(self.stock)
        emulator.connect()
        capture = emulator.capture(plan_sha256=self.plan["plan_sha256"])
        report = analyzer.analyze_text(
            capture,
            lane="synthetic-ninja650-obd",
            source_ref="REA synthetic-ninja650-ex650 context fixture",
        )
        self.assertEqual(report["lane"], "synthetic-ninja650-obd")
        self.assertGreater(report["counts"]["observed"], 6)
        self.assertEqual(report["counts"]["blocked"], 0)
        self.assertTrue(all(item.get("synthetic_only") for item in report["observations"]))
        self.assertTrue(all("OBD" not in item.get("operation", "") for item in report["observations"]))

        real_lane = analyzer.analyze_text(
            capture,
            lane="ninja650-2025-obd-can",
            source_ref="REA synthetic frame must not promote to source lane",
        )
        self.assertGreaterEqual(real_lane["counts"]["rejected"], 6)
        self.assertFalse(any("candidate_key" in item for item in real_lane["observations"]))

    def test_z650_context_uses_a_separate_private_can_lane(self):
        emulator = lab.SyntheticZ650CanLab(self.stock)
        with self.assertRaises(lab.PhysicalTransportRejected):
            emulator.connect("can")
        emulator.connect()
        self.assertEqual(emulator.read_synthetic_full_firmware_dump(), self.stock.data)
        dcan = lab.SyntheticZ650CanLab(self.stock)
        dcan.connect()
        dcan_result = dcan.program_synthetic_dcan(self.tuned)
        self.assertEqual(dcan_result["status"], "committed")
        self.assertEqual(dcan_result["protocol"], "invented-dcan-programming")
        self.assertFalse(dcan_result["physical_transport"])
        self.assertFalse(dcan_result["device_write"])
        boot = lab.SyntheticZ650CanLab(self.stock)
        boot.connect()
        self.assertEqual(boot.enter_synthetic_boot_mode()["status"], "bootloader-entered")
        boot_result = boot.program_synthetic_boot_mode(self.tuned)
        self.assertEqual(boot_result["protocol"], "invented-boot-mode")
        self.assertFalse(boot_result["physical_transport"])
        self.assertFalse(boot_result["device_write"])
        capture = emulator.capture(plan_sha256=self.plan["plan_sha256"])
        report = analyzer.analyze_text(
            capture,
            lane="synthetic-z650-can",
            source_ref="REA synthetic-z650-zr650 context fixture",
        )
        self.assertEqual(report["lane"], "synthetic-z650-can")
        self.assertGreater(report["counts"]["observed"], 6)
        self.assertEqual(report["counts"]["blocked"], 0)
        self.assertTrue(all(item.get("synthetic_only") for item in report["observations"]))
        self.assertTrue(all("OBD" not in item.get("operation", "") for item in report["observations"]))
        self.assertEqual(report["lane_definition"]["tx_ids"], [0x6A0])
        self.assertEqual(report["lane_definition"]["rx_id"], 0x6A8)

        ninja_lane = analyzer.analyze_text(
            capture,
            lane="synthetic-ninja650-obd",
            source_ref="REA Z650 fixture must not cross-promote to Ninja lane",
        )
        self.assertEqual(ninja_lane["counts"]["ignored"], ninja_lane["counts"]["parsed_records"])
        self.assertFalse(any(item.get("synthetic_only") for item in ninja_lane["observations"]))

    def test_zx6r_context_uses_a_distinct_private_can_lane(self):
        emulator = lab.SyntheticZx6rCanLab(self.stock)
        with self.assertRaises(lab.PhysicalTransportRejected):
            emulator.connect("serial")
        emulator.connect()
        self.assertEqual(emulator.read_synthetic_full_firmware_dump(), self.stock.data)
        programmed = emulator.program_synthetic_dcan(self.tuned)
        self.assertEqual(programmed["protocol"], "invented-dcan-programming")
        self.assertFalse(programmed["physical_transport"])
        self.assertFalse(programmed["device_write"])
        capture = emulator.capture(plan_sha256=self.plan["plan_sha256"])
        report = analyzer.analyze_text(
            capture,
            lane="synthetic-zx6r-can",
            source_ref="REA synthetic-zx6r-636 context fixture",
        )
        self.assertEqual(report["lane"], "synthetic-zx6r-can")
        self.assertGreater(report["counts"]["observed"], 6)
        self.assertEqual(report["counts"]["blocked"], 0)
        self.assertTrue(all(item.get("synthetic_only") for item in report["observations"]))
        self.assertTrue(all("OBD" not in item.get("operation", "") for item in report["observations"]))
        self.assertEqual(report["lane_definition"]["tx_ids"], [0x6B0])
        self.assertEqual(report["lane_definition"]["rx_id"], 0x6B8)

        z650_lane = analyzer.analyze_text(
            capture,
            lane="synthetic-z650-can",
            source_ref="REA ZX-6R fixture must not cross-promote to Z650 lane",
        )
        self.assertEqual(z650_lane["counts"]["ignored"], z650_lane["counts"]["parsed_records"])
        self.assertFalse(any(item.get("synthetic_only") for item in z650_lane["observations"]))

    def test_z1000sx_and_concours_contexts_stay_private_from_source_lanes(self):
        cases = (
            (
                lab.SyntheticZ1000sxKlineLab,
                "synthetic-z1000sx-kline",
                "z1000sx-2013-kline",
                6,
                0x15,
                0xF6,
            ),
            (
                lab.SyntheticConcours14CanLab,
                "synthetic-concours14-can",
                "concours14-2011-kds3-can",
                17,
                0x6D0,
                0x6D8,
            ),
        )
        for lab_class, synthetic_lane, source_lane, frame_count, first_id, second_id in cases:
            with self.subTest(synthetic_lane=synthetic_lane):
                emulator = lab_class(self.stock)
                with self.assertRaises(lab.PhysicalTransportRejected):
                    emulator.connect("serial" if "kline" in synthetic_lane else "can")
                emulator.connect()
                self.assertEqual(emulator.read_synthetic_full_firmware_dump(), self.stock.data)
                programmed = emulator.program_image(self.tuned)
                self.assertEqual(programmed["status"], "committed")
                self.assertFalse(programmed["device_write"])
                capture = emulator.capture(plan_sha256=self.plan["plan_sha256"])

                report = analyzer.analyze_text(
                    capture,
                    lane=synthetic_lane,
                    source_ref=f"REA {synthetic_lane} context fixture",
                )
                self.assertEqual(report["counts"]["observed"], frame_count)
                self.assertEqual(report["counts"]["blocked"], 0)
                self.assertTrue(all(item.get("synthetic_only") for item in report["observations"]))
                if "kline" in synthetic_lane:
                    self.assertEqual(report["lane_definition"]["ecu_address"], first_id)
                    self.assertEqual(report["lane_definition"]["tester_address"], second_id)
                else:
                    self.assertEqual(report["lane_definition"]["tx_ids"], [first_id])
                    self.assertEqual(report["lane_definition"]["rx_id"], second_id)

                source_report = analyzer.analyze_text(
                    capture,
                    lane=source_lane,
                    source_ref=f"{synthetic_lane} must not enter source lane",
                )
                if "kline" in synthetic_lane:
                    self.assertEqual(source_report["counts"]["rejected"], frame_count)
                else:
                    self.assertEqual(source_report["counts"]["ignored"], frame_count)
                self.assertFalse(any(item.get("candidate_key") for item in source_report["observations"]))

    def test_ninja7_context_stays_private_from_the_source_kwp_lane(self):
        emulator = lab.SyntheticNinja7KwpLab(self.stock)
        with self.assertRaises(lab.PhysicalTransportRejected):
            emulator.connect("can")
        emulator.connect()
        self.assertEqual(emulator.read_synthetic_full_firmware_dump(), self.stock.data)
        programmed = emulator.program_synthetic_dcan(self.tuned)
        self.assertEqual(programmed["protocol"], "invented-dcan-programming")
        self.assertFalse(programmed["physical_transport"])
        self.assertFalse(programmed["device_write"])
        capture = emulator.capture(plan_sha256=self.plan["plan_sha256"])
        report = analyzer.analyze_text(
            capture,
            lane="synthetic-ninja7-kwp",
            source_ref="REA synthetic-ninja7-hybrid context fixture",
        )
        self.assertEqual(report["lane"], "synthetic-ninja7-kwp")
        self.assertGreater(report["counts"]["observed"], 6)
        self.assertEqual(report["counts"]["blocked"], 0)
        self.assertTrue(all(item.get("synthetic_only") for item in report["observations"]))
        self.assertTrue(all("KWP" not in item.get("operation", "") for item in report["observations"]))
        self.assertEqual(report["lane_definition"]["tx_ids"], [0x6C0])
        self.assertEqual(report["lane_definition"]["rx_id"], 0x6C8)

        source_lane = analyzer.analyze_text(
            capture,
            lane="ninja7-2024-hybrid-can",
            source_ref="REA private Ninja 7 fixture must not enter source KWP lane",
        )
        self.assertEqual(source_lane["counts"]["ignored"], source_lane["counts"]["parsed_records"])
        self.assertFalse(any(item.get("candidate_key") for item in source_lane["observations"]))

    def test_w230_context_stays_private_from_the_source_kline_lane(self):
        emulator = lab.SyntheticW230KlineLab(self.stock)
        with self.assertRaises(lab.PhysicalTransportRejected):
            emulator.connect("serial")
        emulator.connect()
        self.assertEqual(emulator.read_synthetic_full_firmware_dump(), self.stock.data)
        programmed = emulator.program_image(self.tuned)
        self.assertEqual(programmed["status"], "committed")
        self.assertFalse(programmed["device_write"])
        capture = emulator.capture(plan_sha256=self.plan["plan_sha256"])
        report = analyzer.analyze_text(
            capture,
            lane="synthetic-w230-kline",
            source_ref="REA synthetic-w230-2024-26 context fixture",
        )
        self.assertEqual(report["lane"], "synthetic-w230-kline")
        self.assertEqual(report["counts"]["observed"], 6)
        self.assertEqual(report["counts"]["blocked"], 0)
        self.assertTrue(all(item.get("synthetic_only") for item in report["observations"]))
        self.assertTrue(all("W230" not in item.get("operation", "") for item in report["observations"]))
        self.assertEqual(report["lane_definition"]["ecu_address"], 0x12)
        self.assertEqual(report["lane_definition"]["tester_address"], 0xF3)

        source_lane = analyzer.analyze_text(
            capture,
            lane="w230-2024-26-kline",
            source_ref="REA private W230 fixture must not enter source K-Line lane",
        )
        self.assertEqual(source_lane["counts"]["rejected"], 6)
        self.assertFalse(any("candidate_key" in item for item in source_lane["observations"]))

    def test_er6n_and_versys_contexts_stay_separate_from_source_kline_lanes(self):
        cases = (
            (lab.SyntheticEr6nKlineLab, "synthetic-er6n-kline", "er6n-2006-kline", 0x13, 0xF4),
            (lab.SyntheticVersysKlineLab, "synthetic-versys-kline", "versys-650-2012-kline", 0x14, 0xF5),
        )
        for lab_class, synthetic_lane, source_lane, ecu_address, tester_address in cases:
            with self.subTest(synthetic_lane=synthetic_lane):
                emulator = lab_class(self.stock)
                with self.assertRaises(lab.PhysicalTransportRejected):
                    emulator.connect("serial")
                emulator.connect()
                self.assertEqual(emulator.read_synthetic_full_firmware_dump(), self.stock.data)
                programmed = emulator.program_image(self.tuned)
                self.assertEqual(programmed["status"], "committed")
                self.assertFalse(programmed["device_write"])
                capture = emulator.capture(plan_sha256=self.plan["plan_sha256"])
                report = analyzer.analyze_text(
                    capture,
                    lane=synthetic_lane,
                    source_ref=f"REA {synthetic_lane} context fixture",
                )
                self.assertEqual(report["counts"]["observed"], 6)
                self.assertEqual(report["counts"]["blocked"], 0)
                self.assertTrue(all(item.get("synthetic_only") for item in report["observations"]))
                self.assertEqual(report["lane_definition"]["ecu_address"], ecu_address)
                self.assertEqual(report["lane_definition"]["tester_address"], tester_address)
                source_report = analyzer.analyze_text(
                    capture,
                    lane=source_lane,
                    source_ref=f"{synthetic_lane} must not enter source lane",
                )
                self.assertEqual(source_report["counts"]["rejected"], 6)
                self.assertFalse(any("candidate_key" in item for item in source_report["observations"]))

    def test_z650_cli_fixture_preserves_context_and_bundle_admission(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "fixture"
            result = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).with_name("synthetic_kawasaki_lab.py")),
                    "--output-dir",
                    str(root),
                    "--family-context",
                    "z650-zr650",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            generated = json.loads(result.stdout)
            self.assertTrue(generated["synthetic_only"])
            self.assertEqual(generated["capture_lane"], "synthetic-z650-can")
            self.assertEqual(generated["definition"]["profile"]["id"], "synthetic-z650-can-lab")
            self.assertFalse(generated["definition"]["research_context"]["real_fitment"])
            self.assertEqual(generated["definition"]["profile"]["vehicle_mapping"], [])
            admitted = lab.validate_bundle(root)
            self.assertTrue(admitted["ok"], admitted["errors"])

    def test_zx6r_cli_fixture_preserves_context_and_bundle_admission(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "fixture"
            result = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).with_name("synthetic_kawasaki_lab.py")),
                    "--output-dir",
                    str(root),
                    "--family-context",
                    "zx6r-636",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            generated = json.loads(result.stdout)
            self.assertTrue(generated["synthetic_only"])
            self.assertEqual(generated["capture_lane"], "synthetic-zx6r-can")
            self.assertEqual(generated["definition"]["profile"]["id"], "synthetic-zx6r-can-lab")
            self.assertFalse(generated["definition"]["research_context"]["real_fitment"])
            self.assertEqual(generated["definition"]["profile"]["vehicle_mapping"], [])
            admitted = lab.validate_bundle(root)
            self.assertTrue(admitted["ok"], admitted["errors"])

    def test_ninja7_cli_fixture_preserves_context_and_bundle_admission(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "fixture"
            result = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).with_name("synthetic_kawasaki_lab.py")),
                    "--output-dir",
                    str(root),
                    "--family-context",
                    "ninja7-hybrid",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            generated = json.loads(result.stdout)
            self.assertTrue(generated["synthetic_only"])
            self.assertEqual(generated["capture_lane"], "synthetic-ninja7-kwp")
            self.assertEqual(generated["definition"]["profile"]["id"], "synthetic-ninja7-kwp-lab")
            self.assertFalse(generated["definition"]["research_context"]["real_fitment"])
            self.assertEqual(generated["definition"]["profile"]["vehicle_mapping"], [])
            admitted = lab.validate_bundle(root)
            self.assertTrue(admitted["ok"], admitted["errors"])

    def test_w230_cli_fixture_preserves_context_and_bundle_admission(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "fixture"
            result = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).with_name("synthetic_kawasaki_lab.py")),
                    "--output-dir",
                    str(root),
                    "--family-context",
                    "w230-2024-26",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            generated = json.loads(result.stdout)
            self.assertTrue(generated["synthetic_only"])
            self.assertEqual(generated["capture_lane"], "synthetic-w230-kline")
            self.assertEqual(generated["definition"]["profile"]["id"], "synthetic-w230-kline-lab")
            self.assertFalse(generated["definition"]["research_context"]["real_fitment"])
            self.assertEqual(generated["definition"]["profile"]["vehicle_mapping"], [])
            admitted = lab.validate_bundle(root)
            self.assertTrue(admitted["ok"], admitted["errors"])

    def test_er6n_and_versys_cli_fixtures_preserve_context_and_bundle_admission(self):
        cases = (
            ("er6n-2006", "synthetic-er6n-kline-lab", "synthetic-er6n-kline"),
            ("versys-650-2012", "synthetic-versys-kline-lab", "synthetic-versys-kline"),
        )
        for context, profile_id, capture_lane in cases:
            with self.subTest(context=context), tempfile.TemporaryDirectory() as directory:
                root = Path(directory) / "fixture"
                result = subprocess.run(
                    [
                        sys.executable,
                        str(Path(__file__).with_name("synthetic_kawasaki_lab.py")),
                        "--output-dir",
                        str(root),
                        "--family-context",
                        context,
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                generated = json.loads(result.stdout)
                self.assertTrue(generated["synthetic_only"])
                self.assertEqual(generated["capture_lane"], capture_lane)
                self.assertEqual(generated["definition"]["profile"]["id"], profile_id)
                self.assertFalse(generated["definition"]["research_context"]["real_fitment"])
                self.assertEqual(generated["definition"]["profile"]["vehicle_mapping"], [])
                admitted = lab.validate_bundle(root)
                self.assertTrue(admitted["ok"], admitted["errors"])

    def test_z1000sx_and_concours_cli_fixtures_preserve_context_and_admission(self):
        cases = (
            ("z1000sx-2013", "synthetic-z1000sx-kline-lab", "synthetic-z1000sx-kline"),
            ("concours14-2011", "synthetic-concours14-can-lab", "synthetic-concours14-can"),
        )
        for context, profile_id, capture_lane in cases:
            with self.subTest(context=context), tempfile.TemporaryDirectory() as directory:
                root = Path(directory) / "fixture"
                result = subprocess.run(
                    [
                        sys.executable,
                        str(Path(__file__).with_name("synthetic_kawasaki_lab.py")),
                        "--output-dir",
                        str(root),
                        "--family-context",
                        context,
                    ],
                    check=True,
                    capture_output=True,
                    text=True,
                )
                generated = json.loads(result.stdout)
                self.assertTrue(generated["synthetic_only"])
                self.assertEqual(generated["capture_lane"], capture_lane)
                self.assertEqual(generated["definition"]["profile"]["id"], profile_id)
                self.assertFalse(generated["definition"]["research_context"]["real_fitment"])
                self.assertFalse(generated["definition"]["research_context"]["oem_calibration_evidence"])
                self.assertEqual(generated["definition"]["profile"]["vehicle_mapping"], [])
                self.assertFalse(generated["device_write"])
                admitted = lab.validate_bundle(root)
                self.assertTrue(admitted["ok"], admitted["errors"])

    def test_source_receipt_mutation_is_rejected_after_artifact_hash_update(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "fixture"
            subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).with_name("synthetic_kawasaki_lab.py")),
                    "--output-dir",
                    str(root),
                    "--family-context",
                    "z1000sx-2013",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            definition_path = root / "definition.json"
            manifest_path = root / "manifest.json"
            definition = json.loads(definition_path.read_text(encoding="utf-8"))
            definition["research_context"]["source_hashes"]["README.md"] = "0" * 64
            definition_path.write_text(json.dumps(definition, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest["artifacts"]["definition.json"] = lab._sha256(definition_path.read_bytes())
            manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")

            rejected = lab.validate_bundle(root)
            self.assertFalse(rejected["ok"])
            self.assertTrue(any("research receipt" in error for error in rejected["errors"]))

    def test_z650_bundle_rejects_physical_capability_and_protocol_promotion(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "fixture"
            subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).with_name("synthetic_kawasaki_lab.py")),
                    "--output-dir",
                    str(root),
                    "--family-context",
                    "z650-zr650",
                ],
                check=True,
                capture_output=True,
                text=True,
            )

            definition_path = root / "definition.json"
            manifest_path = root / "manifest.json"

            def rewrite_definition(mutator):
                definition = json.loads(definition_path.read_text(encoding="utf-8"))
                mutator(definition)
                definition_path.write_text(
                    json.dumps(definition, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8",
                )
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                manifest["artifacts"]["definition.json"] = lab._sha256(definition_path.read_bytes())
                manifest_path.write_text(
                    json.dumps(manifest, indent=2, sort_keys=True) + "\n",
                    encoding="utf-8",
                )
                return lab.validate_bundle(root)

            rejected_capability = rewrite_definition(
                lambda definition: definition["capabilities"].update({"physical_ecu_write": True})
            )
            self.assertFalse(rejected_capability["ok"])
            self.assertTrue(any("physical capability" in error for error in rejected_capability["errors"]))

            def promote_protocol(definition):
                definition["capabilities"]["physical_ecu_write"] = False
                definition["protocol"]["invented_arbitration_ids"] = {
                    "tx": "0x7E0",
                    "rx": "0x7E8",
                }

            rejected_protocol = rewrite_definition(promote_protocol)
            self.assertFalse(rejected_protocol["ok"])
            self.assertTrue(any("private CAN protocol" in error for error in rejected_protocol["errors"]))

    def test_cli_fixture_outputs_are_new_files_and_carry_warnings(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "fixture"
            result = subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).with_name("synthetic_kawasaki_lab.py")),
                    "--output-dir",
                    str(root),
                    "--family-context",
                    "ninja650-ex650",
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            generated = json.loads(result.stdout)
            self.assertTrue(generated["synthetic_only"])
            self.assertEqual(generated["capture_lane"], "synthetic-ninja650-obd")
            self.assertEqual(generated["definition"]["profile"]["id"], "synthetic-ninja650-obd-lab")
            self.assertFalse(generated["definition"]["research_context"]["real_fitment"])
            self.assertTrue((root / "stock.bin").is_file())
            self.assertTrue((root / "tuned.bin").is_file())
            self.assertTrue((root / "definition.json").is_file())
            self.assertTrue((root / "manifest.json").is_file())
            self.assertTrue("invented" in (root / "definition.json").read_text())
            admitted = lab.validate_bundle(root)
            self.assertTrue(admitted["ok"], admitted["errors"])

            verify = subprocess.run(
                [sys.executable, str(Path(__file__).with_name("synthetic_kawasaki_lab.py")), "--verify-dir", str(root)],
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertTrue(json.loads(verify.stdout)["ok"])

            tuned = root / "tuned.bin"
            tuned.write_bytes(tuned.read_bytes()[:-1])
            rejected = lab.validate_bundle(root)
            self.assertFalse(rejected["ok"])
            self.assertTrue(any("tuned.bin" in error for error in rejected["errors"]))


if __name__ == "__main__":
    unittest.main()
