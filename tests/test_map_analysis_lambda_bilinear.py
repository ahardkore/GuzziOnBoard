"""Tests for opt-in lambda input and bilinear binning in map_analysis.py."""
from __future__ import annotations

import pytest

from guzzionboard.map_analysis import LogAnalysisError, analyze_fuel_log


def _table() -> dict:
    return {
        "id": "fuel_main",
        "title": "Main Fuel",
        "units": "ms",
        "x_units": "RPM",
        "y_units": "TPS",
        "x": [1000.0, 2000.0],
        "y": [10.0, 20.0],
        "values": [[10.0, 12.0], [14.0, 16.0]],
        "raw_values": [[100, 120], [140, 160]],
    }


def test_default_output_unchanged_and_lambda_conversion():
    tbl = _table()
    # AFR default: 15.0 / 13.5 => +11.1111% clamped to +10%
    rows_afr = [{"rpm": 1000, "tps": 10, "m": 14.7, "t": 14.7} for _ in range(3)]
    base = analyze_fuel_log(tbl, rows_afr, x_channel="rpm", y_channel="tps", measured_afr_channel="m", target_afr_channel="t")
    assert "afr_unit" not in base and "binning_mode" not in base
    assert base["cells"][0]["measured_afr"] == 14.7
    assert "effective_samples" not in base["cells"][0]

    # Lambda mode: 1.05 * 14.7 = 15.435 vs target constant 14.7 AFR => +5.0%
    rows_lam = [{"rpm": 1000, "tps": 10, "lam": 1.05} for _ in range(3)]
    lam = analyze_fuel_log(
        tbl, rows_lam, x_channel="rpm", y_channel="tps",
        measured_afr_channel="lam", target_afr_constant=14.7,
        afr_unit="lambda", stoich_afr=14.7,
    )
    assert lam["afr_unit"] == "lambda" and lam["stoich_afr"] == 14.7
    assert lam["cells"][0]["measured_afr"] == pytest.approx(15.435, abs=1e-4)
    assert lam["cells"][0]["error_percent"] == pytest.approx(5.0, abs=1e-3)
    assert lam["proposals"][0]["eligible"] is True

    # Out-of-range lambda rejected (e.g. accidental AFR 14.7 passed while afr_unit='lambda')
    bad_lam = analyze_fuel_log(
        tbl, [{"rpm": 1000, "tps": 10, "lam": 14.7}], x_channel="rpm", y_channel="tps",
        measured_afr_channel="lam", target_afr_constant=14.7, afr_unit="lambda",
    )
    assert bad_lam["skipped"]["afr_out_of_range"] == 1 and bad_lam["rows_used"] == 0

    with pytest.raises(LogAnalysisError):
        analyze_fuel_log(tbl, rows_lam, x_channel="rpm", y_channel="tps", measured_afr_channel="lam", target_afr_constant=14.7, afr_unit="kelvin")
    with pytest.raises(LogAnalysisError):
        analyze_fuel_log(tbl, rows_lam, x_channel="rpm", y_channel="tps", measured_afr_channel="lam", target_afr_constant=14.7, afr_unit="lambda", stoich_afr=25.0)


def test_bilinear_binning_and_time_channel_rejection():
    tbl = _table()
    # Exact center (1500, 15) -> 0.25 weight to each of 4 corners; 12 rows -> eff 3.0 per corner
    rows = [{"rpm": 1500, "tps": 15, "m": 15.0} for _ in range(12)]
    res = analyze_fuel_log(
        tbl, rows, x_channel="rpm", y_channel="tps",
        measured_afr_channel="m", target_afr_constant=14.7,
        min_samples=3, binning_mode="bilinear",
    )
    assert res["binning_mode"] == "bilinear"
    assert res["rows_used"] == 12
    assert len(res["cells"]) == 4
    for c in res["cells"]:
        assert c["samples"] == 12
        assert c["effective_samples"] == pytest.approx(3.0, abs=1e-4)
        assert c["eligible"] is True

    # Fewer rows -> eff < min_samples
    res2 = analyze_fuel_log(
        tbl, rows[:4], x_channel="rpm", y_channel="tps",
        measured_afr_channel="m", target_afr_constant=14.7,
        min_samples=3, binning_mode="bilinear",
    )
    assert all(c["effective_samples"] == pytest.approx(1.0) and not c["eligible"] for c in res2["cells"])

    # Reject bilinear + time_channel
    with pytest.raises(LogAnalysisError, match="row-synchronous"):
        analyze_fuel_log(
            tbl, [{"t": 0.0, "rpm": 1500, "tps": 15, "m": 15.0}],
            x_channel="rpm", y_channel="tps", measured_afr_channel="m",
            target_afr_constant=14.7, time_channel="t", binning_mode="bilinear",
        )


def test_tune_workflow_suggest_edits_forwards_lambda_bilinear_and_target_table(tmp_path):
    from guzzionboard import firmware, maps, tune_workflow

    xdf_xml = '''<?xml version="1.0" encoding="utf-8"?>
<XDFFORMAT version="1.60">
  <XDFHEADER><deftitle>WF Parity</deftitle>
    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x20" name="Flash" />
  </XDFHEADER>
  <XDFTABLE uniqueid="0x1"><title>Fuel</title>
    <XDFAXIS id="x"><indexcount>2</indexcount><LABEL index="0" value="1000" /><LABEL index="1" value="2000" /></XDFAXIS>
    <XDFAXIS id="y"><indexcount>2</indexcount><LABEL index="0" value="20" /><LABEL index="1" value="80" /></XDFAXIS>
    <XDFAXIS id="z"><EMBEDDEDDATA mmedaddress="0x0" mmedelementsizebits="16" mmedrowcount="2" mmedcolcount="2" />
      <MATH equation="X*1"><VAR id="X" /></MATH></XDFAXIS>
  </XDFTABLE>
  <XDFTABLE uniqueid="0x2"><title>Target AFR</title>
    <XDFAXIS id="x"><indexcount>2</indexcount><LABEL index="0" value="1000" /><LABEL index="1" value="2000" /></XDFAXIS>
    <XDFAXIS id="y"><indexcount>2</indexcount><LABEL index="0" value="20" /><LABEL index="1" value="80" /></XDFAXIS>
    <XDFAXIS id="z"><EMBEDDEDDATA mmedaddress="0x10" mmedelementsizebits="8" mmedrowcount="2" mmedcolcount="2" />
      <MATH equation="X*0.1"><VAR id="X" /></MATH></XDFAXIS>
  </XDFTABLE>
</XDFFORMAT>'''
    img_bytes = bytearray(0x20)
    for i in range(4):
        img_bytes[i * 2 : i * 2 + 2] = (1000).to_bytes(2, "big")
        img_bytes[0x10 + i] = 132  # 13.2 AFR target
    xp = tmp_path / "wf.xdf"
    ip = tmp_path / "wf.bin"
    xp.write_text(xdf_xml, "utf-8")
    ip.write_bytes(bytes(img_bytes))

    wf = tune_workflow.TuneWorkflow()
    sess = wf.start("Moto Guzzi", "5am")
    sess.xdf = maps.XdfFile.from_string(xdf_xml)
    sess.image = firmware.FirmwareImage.from_file(str(ip))
    sess.address_base = 0
    rows = [{"rpm": 1000, "map": 20, "lam": 1.0} for _ in range(5)]  # 14.7 AFR vs 13.2 target -> lean
    rep = wf.suggest_edits(
        sess, "Fuel", rows,
        x_channel="rpm", y_channel="map", measured_afr_channel="lam",
        target_afr_table="Target AFR",
        afr_unit="lambda", stoich_afr=14.7, binning_mode="bilinear",
        min_samples=3,
    )
    assert rep["afr_unit"] == "lambda" and rep["binning_mode"] == "bilinear"
    assert len(rep["candidates"]) >= 1
    assert rep["candidates"][0]["value"] > 1000
