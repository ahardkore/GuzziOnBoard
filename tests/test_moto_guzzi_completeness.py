"""Regression tests for the 2026-12-17 Moto Guzzi completeness pass."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

from guzzionboard import catalog as catalog_mod
from guzzionboard import (
    ecu_image_checksums,
    procedures,
    tools,
)
from guzzionboard.diagnostics import DiagnosticsService
from guzzionboard.transports.kline import KLineTransport

ROOT = Path(__file__).resolve().parent.parent


def test_marelli_7sm_docstring_does_not_claim_v100():
    doc = ecu_image_checksums.__doc__ or ""
    line = next(
        ln for ln in doc.splitlines() if "marelli_7sm:" in ln
    )
    assert "V100" not in line
    assert "California 1400" in line
    assert "V100 Mandello uses 11MP" in doc


def test_moto_guzzi_carc_manufacturer_dtcs_loaded_and_verified():
    mfr = json.loads(
        (ROOT / "guzzionboard/catalog/dtc_manufacturer.json").read_text(encoding="utf-8")
    )["codes"]
    ecu_keys = sorted(k for k in mfr if k.startswith("MOTOGUZZI-CARC:ECU-"))
    dsb_keys = sorted(k for k in mfr if k.startswith("MOTOGUZZI-CARC:DSB-"))
    assert len(ecu_keys) == 30
    assert len(dsb_keys) == 8
    # Unprinted manual gaps must remain omitted.
    for omitted in ("MOTOGUZZI-CARC:ECU-12", "MOTOGUZZI-CARC:ECU-13", "MOTOGUZZI-CARC:ECU-31"):
        assert omitted not in mfr
    # Spot-check factory Service Station Manual meanings (not generic OBD offsets).
    assert "Throttle valve" in mfr["MOTOGUZZI-CARC:ECU-10"] and "Vcc" in mfr["MOTOGUZZI-CARC:ECU-10"]
    assert "Low battery" in mfr["MOTOGUZZI-CARC:ECU-20"]
    assert "Ignition coil 2" in mfr["MOTOGUZZI-CARC:ECU-25"] and "Gnd" in mfr["MOTOGUZZI-CARC:ECU-25"]
    assert "High battery" in mfr["MOTOGUZZI-CARC:ECU-50"]
    assert "Stepper motor" in mfr["MOTOGUZZI-CARC:ECU-60"] and "C.A." in mfr["MOTOGUZZI-CARC:ECU-60"]
    assert "Oil pressure" in mfr["MOTOGUZZI-CARC:DSB-08"]

    catalog_mod.load_catalog.cache_clear()
    cat = catalog_mod.load_catalog()
    for ecu_id in ("5am", "7sm"):
        descs = cat.ecu(ecu_id).dtc_descriptions
        assert descs["MOTOGUZZI-CARC:ECU-25"] == mfr["MOTOGUZZI-CARC:ECU-25"]
        assert descs["MOTOGUZZI-CARC:DSB-01"] == mfr["MOTOGUZZI-CARC:DSB-01"]


def test_sae_dtc_expansion_covers_marelli_and_rbw_codes():
    sae = json.loads(
        (ROOT / "guzzionboard/catalog/dtc_sae.json").read_text(encoding="utf-8")
    )["codes"]
    assert len(sae) >= 165
    for code in ("P0611", "P1607", "P0638", "P0641", "P2100", "P2135", "P2138", "U0073", "U0121", "U0140"):
        assert code in sae and sae[code]
    assert "MIU G3" in sae["P0611"] and "buffer" in sae["P0611"].lower()
    assert "safety" in sae["P1607"].lower()


def test_16m_new_raw_parameters_and_candidate_fault_decoding():
    cat = catalog_mod.load_catalog()
    ecu = cat.ecu("16m")
    params = {p.key: p for p in ecu.parameters}
    assert params["tps_trim_raw"].local_id == 0x0F
    assert params["tps_trim_raw"].unit == "count"
    assert params["status_flags_raw"].local_id == 0x13

    class _FakeLegacySession:
        def __init__(self, values: dict[int, int]):
            self.values = values

        def query(self, req: int) -> int:
            return self.values.get(req, 0)

    # Active sensor fault: TPS (0x10 b0) with sign 0x2B b0 = 1 -> short to ground.
    # Stored output fault: Coil 1 (0x15 b1) with sign 0x2F b1 = 0 -> short to ground or open.
    # Active function fault: bit 0 (0x12 b0) with sign 0x2D b0 = 1 -> max rich.
    # Stray sign bits in 0x2E without matching 0x14 error bit must produce no candidate fault.
    fake_regs = {
        0x10: 0b0000_0001,
        0x2B: 0b0000_0001,
        0x15: 0b0000_0010,
        0x2F: 0b0000_0000,
        0x12: 0b0000_0101,
        0x2D: 0b0000_0101,
        0x2E: 0xFF,
    }
    svc = object.__new__(DiagnosticsService)
    svc.profile = ecu
    out = svc._read_legacy_fault_registers(_FakeLegacySession(fake_regs))

    assert out["format"] == "legacy-fault-bitfields"
    raw_codes = {d["code"]: d for d in out["dtcs"]}
    assert raw_codes["REG-10-BIT-0"]["kind"] == "legacy-raw-bit"
    assert raw_codes["REG-15-BIT-1"]["kind"] == "legacy-raw-bit"
    assert raw_codes["REG-2E-BIT-7"]["kind"] == "legacy-raw-bit"

    by_code = {c["code"]: c for c in out["candidate_faults"]}
    assert set(by_code) == {"REG-10-BIT-0", "REG-15-BIT-1", "REG-12-BIT-0", "REG-12-BIT-2"}
    assert by_code["REG-10-BIT-0"]["state"] == "current"
    assert "ground" in by_code["REG-10-BIT-0"]["detail"]
    assert by_code["REG-10-BIT-0"]["sign_register"] == "0x2B"
    assert by_code["REG-15-BIT-1"]["state"] == "stored"
    assert "coil 1" in by_code["REG-15-BIT-1"]["name"].lower()
    assert by_code["REG-15-BIT-1"]["sign_register"] == "0x2F"
    assert by_code["REG-12-BIT-0"]["detail"] == "max rich"
    assert by_code["REG-12-BIT-2"]["detail"] == "flags 0x05"
    assert all(c["confidence"] == "candidate" for c in out["candidate_faults"])
    assert "Not verified on a Moto Guzzi 16M capture" in out["candidate_note"]


def test_legacy_iaw_16m_init_reports_keyon_checksum_mismatch_without_failing():
    class _FakePort:
        def __init__(self):
            self.baudrate = 1200
            self.break_condition = False

        def reset_input_buffer(self):
            pass

    class _FakeConn:
        def __init__(self, wake: bytes):
            self.port = _FakePort()
            self._buf = bytearray(wake)
            self.written: list[bytes] = []

        def read_bytes(self, n: int, timeout: float = 0.0) -> bytes:
            chunk = bytes(self._buf[:n])
            del self._buf[:n]
            return chunk

        def write(self, data: bytes) -> None:
            self.written.append(data)

    transport = object.__new__(KLineTransport)
    with patch("guzzionboard.transports.kline.time.sleep"):
        good = transport._legacy_iaw_16m_init(
            _FakeConn(bytes.fromhex("55 B0 80 80 80 85")), wakeup_timeout=1.0, comm_baud=7680
        )
        assert good.ok is True
        assert "warning" not in good.detail

        bad = transport._legacy_iaw_16m_init(
            _FakeConn(bytes.fromhex("55 B0 80 80 80 86")), wakeup_timeout=1.0, comm_baud=7680
        )
        assert bad.ok is True
        assert "warning" in bad.detail and "0x86" in bad.detail and "0x85" in bad.detail


def test_compact_block_1042_gearing_presets():
    for name in ("Moto Guzzi — Stelvio (1042)", "Moto Guzzi — V100 Mandello"):
        preset = tools.GEARING_PRESETS[name]
        assert preset["max_rpm"] == 9500
        assert preset["gears"] == pytest.approx([2.6429, 1.9412, 1.5500, 1.2727, 1.0833, 0.9600])
    # Sanity check against OEM primary (48/31) * final (38/12) with 190/55-17 (~2.01 m).
    overall_6th = (48 / 31) * (24 / 25) * (38 / 12)
    speed_9500_kmh = (9500 / overall_6th) * 2.01 * 60 / 1000
    assert 235 < speed_9500_kmh < 250


def test_tps_rest_check_availability_and_verdicts():
    cat = catalog_mod.load_catalog()
    proc = procedures.PROCEDURES_BY_KEY["tps_rest_check"]
    assert proc.missing_for(cat.ecu("5am")) == []
    assert "channel throttle" in proc.missing_for(cat.ecu("16m"))

    evaluate = proc.steps[-1].evaluate
    assert evaluate is not None

    ctx_empty = procedures.Context()
    assert evaluate(ctx_empty)["level"] == "info"

    ctx_rail = procedures.Context(observations={"rest": {"throttle": {"mean": 0.0, "min": 0.0, "max": 0.0}}})
    assert evaluate(ctx_rail)["level"] == "bad"

    ctx_jitter = procedures.Context(observations={"rest": {"throttle": {"mean": 4.7, "min": 4.2, "max": 5.1}}})
    assert evaluate(ctx_jitter)["level"] == "warn"

    ctx_off = procedures.Context(
        observations={"rest": {"throttle": {"mean": 5.4, "min": 5.4, "max": 5.4}}},
        inputs={"target_deg": 4.7},
    )
    assert evaluate(ctx_off)["level"] == "warn"

    ctx_ok = procedures.Context(
        observations={"rest": {"throttle": {"mean": 4.7, "min": 4.7, "max": 4.7}}},
        inputs={"target_deg": 4.7},
    )
    assert evaluate(ctx_ok)["level"] == "ok"

    ctx_no_target = procedures.Context(
        observations={"rest": {"throttle": {"mean": 4.7, "min": 4.7, "max": 4.7}}},
        inputs={"target_deg": 0},
    )
    assert evaluate(ctx_no_target)["level"] == "ok"


def test_new_moto_guzzi_vehicle_rows_and_safety_gates_unchanged():
    cat = catalog_mod.load_catalog()
    expected = [
        ("California Bassa", 1999, "15m"),
        ("California EV", 2004, "15rc"),
        ("California Stone Metal", 2002, "15rc"),
        ("California 90 Anniversario", 2012, "15rc"),
        ("Stelvio 1200 8V", 2014, "5am"),
        ("V9 Bobber Sport", 2019, "miug3"),
    ]
    for model, year, ecu_id in expected:
        matches = cat.find(model, year, "Moto Guzzi")
        assert any(v.ecu == ecu_id for v in matches), (model, year, ecu_id, matches)

    # Physical support & write gates must remain untouched.
    mg_ecus = ("p7", "p8", "16m", "15m", "15rc", "5am", "7sm", "miug3", "miug4", "11mp")
    phys = {eid for eid in mg_ecus if cat.ecu(eid).session.get("physical_supported")}
    assert phys == {"5am", "16m", "7sm"}
    for eid in mg_ecus:
        assert cat.ecu(eid).memory["write_supported"] is False
