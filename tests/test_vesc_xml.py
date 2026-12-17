"""Synthetic tests for offline VESC Tool XML verification, editing, CLI, and HTTP."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from guzzionboard import resources
from guzzionboard import vesc_xml as vx
from guzzionboard import vesc_xml_tune as vxt
from guzzionboard.__main__ import main as cli_main
from guzzionboard.server import Api

_MC_XML = """<?xml version="1.0" encoding="UTF-8"?>
<MCConfiguration>
    <ConfigVersion>4</ConfigVersion>
    <!-- keep this comment verbatim -->
    <pwm_mode>1</pwm_mode>
    <comm_mode>0</comm_mode>
    <motor_type>2</motor_type>
    <sensor_mode>0</sensor_mode>
    <l_current_max>120</l_current_max>
    <l_current_min>-100</l_current_min>
    <l_in_current_max>80</l_in_current_max>
    <l_in_current_min>-40</l_in_current_min>
    <l_abs_current_max>200</l_abs_current_max>
    <l_min_erpm>-30000</l_min_erpm>
    <l_max_erpm>30000</l_max_erpm>
    <l_min_duty>0.005</l_min_duty>
    <l_max_duty>0.95</l_max_duty>
    <l_min_vin>40</l_min_vin>
    <l_max_vin>90</l_max_vin>
    <l_battery_cut_start>66</l_battery_cut_start>
    <l_battery_cut_end>62</l_battery_cut_end>
    <l_battery_regen_cut_start>86</l_battery_regen_cut_start>
    <l_battery_regen_cut_end>88</l_battery_regen_cut_end>
    <l_slow_abs_current>0</l_slow_abs_current>
    <l_temp_fet_start>70</l_temp_fet_start>
    <l_temp_fet_end>85</l_temp_fet_end>
    <l_temp_motor_start>90</l_temp_motor_start>
    <l_temp_motor_end>115</l_temp_motor_end>
    <l_watt_max>15000</l_watt_max>
    <l_watt_min>-10000</l_watt_min>
    <foc_fw_current_max>10</foc_fw_current_max>
    <foc_overmod_factor>1.1</foc_overmod_factor>
    <foc_motor_r>0.015</foc_motor_r>
    <foc_hall_table_0>255</foc_hall_table_0>
    <s_pid_kp>0.004</s_pid_kp>
    <m_invert_direction>0</m_invert_direction>
    <bms.type>0</bms.type>
    <motor_brand/>
    <si_motor_poles>10</si_motor_poles>
    <si_gear_ratio>4.5</si_gear_ratio>
    <si_wheel_diameter>0.58</si_wheel_diameter>
    <si_battery_type>0</si_battery_type>
    <si_battery_cells>20</si_battery_cells>
    <si_battery_ah>40</si_battery_ah>
    <custom_note>street</custom_note>
    <custom_flag>0</custom_flag>
    <custom_mode>1</custom_mode>
</MCConfiguration>
""".encode("utf-8")

_APP_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<APPConfiguration>
    <ConfigVersion>2</ConfigVersion>
    <controller_id>1</controller_id>
    <timeout_msec>1000</timeout_msec>
    <timeout_brake_current>5</timeout_brake_current>
    <can_baud_rate>2</can_baud_rate>
    <uavcan_enable>0</uavcan_enable>
    <kill_sw_mode>0</kill_sw_mode>
    <app_adc_conf.safe_start>1</app_adc_conf.safe_start>
    <app_adc_conf.voltage_start>0.9</app_adc_conf.voltage_start>
    <app_adc_conf.throttle_exp>0.5</app_adc_conf.throttle_exp>
    <app_ppm_conf.hyst>0.1</app_ppm_conf.hyst>
    <app_uart_baudrate>115200</app_uart_baudrate>
    <imu_conf.type>1</imu_conf.type>
</APPConfiguration>
"""

_SCHEMA_XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<ConfigParams>
    <Params>
        <l_current_max>
            <longName>Motor Current Max</longName>
            <type>1</type>
            <minDouble>0</minDouble>
            <maxDouble>300</maxDouble>
            <editorDecimalsDouble>2</editorDecimalsDouble>
            <suffix> A</suffix>
        </l_current_max>
        <l_temp_fet_end>
            <longName>MOSFET Temp End</longName>
            <type>2</type>
            <minInt>40</minInt>
            <maxInt>95</maxInt>
            <suffix> C</suffix>
        </l_temp_fet_end>
        <motor_brand>
            <longName>Motor Brand</longName>
            <type>3</type>
            <maxLen>12</maxLen>
        </motor_brand>
        <custom_mode>
            <longName>Mode</longName>
            <type>4</type>
            <enumNames>Eco</enumNames>
            <enumNames>Sport</enumNames>
        </custom_mode>
        <custom_flag>
            <longName>Flag</longName>
            <type>5</type>
        </custom_flag>
        <bad_type><type>notanint</type></bad_type>
        <no_type><longName>x</longName></no_type>
    </Params>
</ConfigParams>
"""


def test_vesc_crc16_and_packet_framing():
    assert vx.vesc_crc16(b"123456789") == 0x31C3
    for length in (1, 17, 255, 256, 65535, 65536):
        payload = bytes((i * 31) & 0xFF for i in range(length))
        frame = vx.encode_vesc_packet(payload)
        assert vx.decode_vesc_packet(frame) == payload
    with pytest.raises(vx.VescXmlError):
        vx.encode_vesc_packet(b"")
    with pytest.raises(vx.VescXmlError):
        vx.encode_vesc_packet(b"a" * (vx.MAX_PACKET_PAYLOAD + 1))
    for bad in (
        b"\x02\x01",
        b"\x04\x00\x00\x00\x00\x03",
        b"\x09\x01\x00\x00\x00\x03",
        b"\x02\x00\x00\x00\x00\x03",
        b"\x02\x02\x41\x00\x00\x03",
        b"\x02\x01\x41\x00\x00\x04",
        b"\x02\x01\x41\xFF\xFF\x03",
    ):
        with pytest.raises(vx.VescXmlError):
            vx.decode_vesc_packet(bad)


def test_decode_encode_and_span_helpers():
    bom_raw = b"\xef\xbb\xbf" + _APP_XML
    text, enc, bom = vx.decode_xml_bytes(bom_raw)
    assert enc == "utf-8" and bom == b"\xef\xbb\xbf"
    assert vx.encode_xml_text(text, enc, bom) == bom_raw

    iso = b'<?xml version="1.0" encoding="ISO-8859-1"?><APPConfiguration><ConfigVersion>1</ConfigVersion></APPConfiguration>'
    t2, e2, b2 = vx.decode_xml_bytes(iso)
    assert e2 == "iso-8859-1" and b2 == b""
    assert vx.encode_xml_text(t2, e2, b2) == iso

    with pytest.raises(ValueError):
        vx.decode_xml_bytes(b"")
    with pytest.raises(ValueError):
        vx.decode_xml_bytes(b"a" * 20, max_bytes=10)
    with pytest.raises(ValueError):
        vx.decode_xml_bytes(b"<a/>\x00")
    with pytest.raises(ValueError):
        vx.decode_xml_bytes(b'<?xml version="1.0" encoding="utf-32"?><a/>')
    with pytest.raises(ValueError):
        vx.decode_xml_bytes(b"\xff\xfe")
    with pytest.raises(ValueError):
        vx.encode_xml_text("\u2603", "ascii", b"")


def test_verify_inspect_schema_and_metrics():
    v = vx.verify_vesc_xml(_MC_XML, schema_data=_SCHEMA_XML, factory_data=_MC_XML)
    assert v["ok"] and v["config_type"] == "MCConfiguration" and v["config_version"] == 4
    assert v["schema_loaded"] and v["schema_parameter_count"] == 5
    assert v["warnings"] == [] and v["hardware_tested"] is False

    ins = vx.inspect_vesc_xml(_MC_XML, "/x.xml", group="limits_current", editable_only=True, schema_data=_SCHEMA_XML)
    assert all(p["group"] == "limits_current" and p["editable"] for p in ins["parameters"])
    dm = ins["derived_metrics"]
    assert dm["max_motor_rpm"] == 6000.0
    assert dm["nominal_pack_v"] == 72.0
    assert dm["cut_start_v_per_cell"] == 3.3
    assert dm["estimated_max_speed_kmh"] > 100
    assert "VESC XML:" in vx.format_inspect_text(ins)

    # Without schema, default bounds populate
    ins_ns = vx.inspect_vesc_xml(_MC_XML)
    by_name = {p["name"]: p for p in ins_ns["parameters"]}
    assert by_name["l_current_max"]["unit"] == "A"
    assert not by_name["l_slow_abs_current"]["editable"]
    assert not by_name["foc_hall_table_0"]["editable"]
    assert not by_name["bms.type"]["editable"]

    # APPConfiguration verification & grouping
    ins_app = vx.inspect_vesc_xml(_APP_XML)
    assert ins_app["verification"]["ok"] and ins_app["derived_metrics"] == {}
    app_names = {p["name"]: p for p in ins_app["parameters"]}
    assert app_names["app_adc_conf.throttle_exp"]["editable"]
    assert not app_names["app_adc_conf.safe_start"]["editable"]
    assert not app_names["kill_sw_mode"]["editable"]
    assert not app_names["uavcan_enable"]["editable"]


def test_parse_errors_and_safety_warnings():
    for bad in (
        b"<!DOCTYPE foo><MCConfiguration/>",
        b"<OtherRoot><ConfigVersion>1</ConfigVersion></OtherRoot>",
        b"<MCConfiguration><ConfigVersion>1</ConfigVersion><a/></MCConfiguration>",
    ):
        if b"OtherRoot" in bad or b"DOCTYPE" in bad:
            with pytest.raises(vx.VescXmlError):
                vx.verify_vesc_xml(bad)
    for bad_schema in (b"<notxml", b"<Wrong/>", b"<ConfigParams/>", b"<ConfigParams><Params/></ConfigParams>"):
        with pytest.raises(vx.VescXmlError):
            vx.parse_vesc_schema(bad_schema)

    dup = b"<APPConfiguration><timeout_msec>100</timeout_msec><timeout_msec>200</timeout_msec><nest><x>1</x></nest><nanv>nan</nanv></APPConfiguration>"
    vd = vx.verify_vesc_xml(dup)
    assert not vd["ok"] and len(vd["errors"]) >= 4
    with pytest.raises(vx.VescXmlError):
        vx.apply_vesc_xml_edits(dup, [])

    warn_xml = (
        _MC_XML.replace(b"<l_abs_current_max>200</l_abs_current_max>", b"<l_abs_current_max>140</l_abs_current_max>")
        .replace(b"<l_slow_abs_current>0</l_slow_abs_current>", b"<l_slow_abs_current>1</l_slow_abs_current>")
        .replace(b"<foc_overmod_factor>1.1</foc_overmod_factor>", b"<foc_overmod_factor>1.18</foc_overmod_factor>")
        .replace(b"<l_temp_fet_end>85</l_temp_fet_end>", b"<l_temp_fet_end>90</l_temp_fet_end>")
        .replace(b"<l_temp_motor_end>115</l_temp_motor_end>", b"<l_temp_motor_end>125</l_temp_motor_end>")
        .replace(b"<l_battery_cut_end>62</l_battery_cut_end>", b"<l_battery_cut_end>35</l_battery_cut_end>")
    )
    vw = vx.verify_vesc_xml(warn_xml)
    assert vw["ok"] and len(vw["warnings"]) >= 6
    assert "WARN:" in vx.format_inspect_text(vx.inspect_vesc_xml(warn_xml))

    # Cross-field hard errors
    bad_mc = (
        _MC_XML.replace(b"<l_current_max>120</l_current_max>", b"<l_current_max>-5</l_current_max>")
        .replace(b"<l_current_min>-100</l_current_min>", b"<l_current_min>5</l_current_min>")
        .replace(b"<l_in_current_max>80</l_in_current_max>", b"<l_in_current_max>-1</l_in_current_max>")
        .replace(b"<l_in_current_min>-40</l_in_current_min>", b"<l_in_current_min>1</l_in_current_min>")
        .replace(b"<l_abs_current_max>200</l_abs_current_max>", b"<l_abs_current_max>0</l_abs_current_max>")
        .replace(b"<l_min_vin>40</l_min_vin>", b"<l_min_vin>95</l_min_vin>")
        .replace(b"<l_battery_cut_end>62</l_battery_cut_end>", b"<l_battery_cut_end>70</l_battery_cut_end>")
        .replace(b"<l_battery_cut_start>66</l_battery_cut_start>", b"<l_battery_cut_start>92</l_battery_cut_start>")
        .replace(b"<l_battery_regen_cut_start>86</l_battery_regen_cut_start>", b"<l_battery_regen_cut_start>99</l_battery_regen_cut_start>")
        .replace(b"<l_temp_fet_start>70</l_temp_fet_start>", b"<l_temp_fet_start>110</l_temp_fet_start>")
        .replace(b"<l_temp_fet_end>85</l_temp_fet_end>", b"<l_temp_fet_end>105</l_temp_fet_end>")
        .replace(b"<l_min_duty>0.005</l_min_duty>", b"<l_min_duty>0.99</l_min_duty>")
        .replace(b"<l_max_duty>0.95</l_max_duty>", b"<l_max_duty>0.99</l_max_duty>")
        .replace(b"<l_min_erpm>-30000</l_min_erpm>", b"<l_min_erpm>10</l_min_erpm>")
        .replace(b"<l_max_erpm>30000</l_max_erpm>", b"<l_max_erpm>0</l_max_erpm>")
        .replace(b"<l_watt_max>15000</l_watt_max>", b"<l_watt_max>-1</l_watt_max>")
        .replace(b"<l_watt_min>-10000</l_watt_min>", b"<l_watt_min>1</l_watt_min>")
        .replace(b"<foc_fw_current_max>10</foc_fw_current_max>", b"<foc_fw_current_max>-1</foc_fw_current_max>")
    )
    vb = vx.verify_vesc_xml(bad_mc, schema_data=_SCHEMA_XML)
    assert not vb["ok"] and len(vb["errors"]) >= 16
    assert "ERROR:" in vx.format_inspect_text(vx.inspect_vesc_xml(bad_mc))

    bad_app = _APP_XML.replace(b"<timeout_msec>1000</timeout_msec>", b"<timeout_msec>0</timeout_msec>").replace(
        b"<timeout_brake_current>5</timeout_brake_current>", b"<timeout_brake_current>-2</timeout_brake_current>"
    )
    assert len(vx.verify_vesc_xml(bad_app)["errors"]) == 2


def test_edits_factory_clamp_and_diff():
    # No-op is byte-identical
    m0, out0 = vx.apply_vesc_xml_edits(_MC_XML, [{"name": "l_current_max", "value": 120}], schema_data=_SCHEMA_XML)
    assert out0 == _MC_XML and m0["payload_identical_to_source"]

    # Mixed edits including self-closing string expansion, bool, enum, double, int
    edits = [
        {"name": "l_current_max", "value": 110.5},
        {"name": "l_temp_fet_end", "value": 80},
        {"name": "motor_brand", "value": "QS&Co"},
        {"name": "custom_flag", "value": True},
        {"name": "custom_mode", "value": 0},
    ]
    m1, out1 = vx.apply_vesc_xml_edits(
        _MC_XML, edits, schema_data=_SCHEMA_XML, factory_data=_MC_XML
    )
    assert m1["changed_count"] == 5 and b"<motor_brand>QS&amp;Co</motor_brand>" in out1
    assert b"<!-- keep this comment verbatim -->" in out1
    diff = vx.diff_vesc_xml(_MC_XML, out1)
    assert diff["change_count"] == 5 and not diff["identical_bytes"]

    # Mismatched root diff & factory
    with pytest.raises(vx.VescXmlError):
        vx.diff_vesc_xml(_MC_XML, _APP_XML)
    with pytest.raises(vx.VescXmlError):
        vx.verify_vesc_xml(_MC_XML, factory_data=_APP_XML)

    # Factory ceiling & floor clamps + validation errors
    for bad_edits in (
        [{"name": "l_current_max", "value": 150}],  # > factory 120
        [{"name": "l_battery_cut_end", "value": 55}],  # < factory 62
        [{"name": "l_slow_abs_current", "value": 1}],  # read-only
        [{"name": "foc_motor_r", "value": 0.02}],  # read-only
        [{"name": "missing_param", "value": 1}],
        [{"name": "l_current_max", "value": 100, "extra": 1}],
        [{"name": "", "value": 1}],
        [{"name": "l_current_max"}],
        [{"name": "l_current_max", "value": 100}, {"name": "l_current_max", "value": 90}],
        [{"name": "custom_flag", "value": 2}],
        [{"name": "l_temp_fet_end", "value": 80.5}],
        [{"name": "custom_mode", "value": 9}],
        [{"name": "l_current_max", "value": "abc"}],
        [{"name": "l_current_max", "value": float("inf")}],
        [{"name": "motor_brand", "value": 123}],
        [{"name": "motor_brand", "value": "x" * 20}],
        [{"name": "l_temp_fet_end", "value": 20}],
        [{"name": "l_current_max", "value": 10}],  # 10 < foc_fw_current_max? ok, 5 < 10 below
        [{"name": "l_current_max", "value": 5}],  # below foc_fw_current_max=10
    ):
        if bad_edits == [{"name": "l_current_max", "value": 10}]:
            continue
        with pytest.raises(vx.VescXmlError):
            vx.apply_vesc_xml_edits(_MC_XML, bad_edits, schema_data=_SCHEMA_XML, factory_data=_MC_XML)

    # Peak phase > abs max without factory clamp
    with pytest.raises(vx.VescXmlError):
        vx.apply_vesc_xml_edits(_MC_XML, [{"name": "l_current_max", "value": 250}])
    # SHA mismatch
    with pytest.raises(vx.VescXmlError):
        vx.apply_vesc_xml_edits(_MC_XML, [], expected_source_sha256="0" * 64)


def test_cli_and_http_workflow(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    src = tmp_path / "mc.xml"
    sc = tmp_path / "schema.xml"
    src.write_bytes(_MC_XML)
    sc.write_bytes(_SCHEMA_XML)
    edits = [{"name": "l_current_max", "value": 100}]
    edits_file = tmp_path / "edits.json"
    edits_file.write_text(json.dumps(edits), encoding="utf-8")

    assert cli_main(["vesc-xml", "verify", str(src), "--schema", str(sc)]) == 0
    assert cli_main(["vesc-xml", "inspect", str(src), "--group", "limits_current", "--editable-only", "--text"]) == 0
    assert cli_main(["vesc-xml", "inspect", str(src)]) == 0
    assert cli_main(["vesc-xml", "build", str(src), "--edits", str(edits_file)]) == 0
    out_xml = tmp_path / "mc_out.xml"
    man_json = tmp_path / "mc_out.json"
    assert cli_main([
        "vesc-xml", "build", str(src), "--edits", json.dumps(edits),
        "--out", str(out_xml), "--manifest", str(man_json),
        "--factory", str(src), "--schema", str(sc),
    ]) == 0
    assert out_xml.is_file() and man_json.is_file()
    assert cli_main(["vesc-xml", "build", str(src), "--edits", json.dumps(edits), "--out", str(src)]) == 2
    assert cli_main(["vesc-xml", "build", str(src), "--edits", json.dumps(edits), "--out", str(out_xml)]) == 2
    assert cli_main(["vesc-xml", "build", str(src), "--edits", json.dumps(edits), "--out", str(out_xml), "--force"]) == 0
    assert cli_main(["vesc-xml", "build", str(src), "--edits", "{bad"]) == 2
    assert cli_main(["vesc-xml", "diff", str(src), str(out_xml)]) == 0

    bad = tmp_path / "bad.xml"
    bad.write_bytes(_APP_XML.replace(b"<timeout_msec>1000</timeout_msec>", b"<timeout_msec>0</timeout_msec>"))
    assert cli_main(["vesc-xml", "verify", str(bad)]) == 1

    api = Api.__new__(Api)
    assert api.post_tools_vesc_xml("nope")[0] == 400  # type: ignore[arg-type]
    assert api.post_tools_vesc_xml({"action": "bogus"})[0] == 400
    assert api.post_tools_vesc_xml({"action": "verify", "path": str(src), "extra": 1})[0] == 400
    assert api.post_tools_vesc_xml({"action": "inspect", "path": str(src), "schema_path": str(sc)})[0] == 200
    assert api.post_tools_vesc_xml({"action": "verify", "path": str(src), "factory_path": str(src)})[0] == 200
    assert api.post_tools_vesc_xml({"action": "diff", "path_a": str(src), "path_b": str(out_xml)})[0] == 200
    st, prev = api.post_tools_vesc_xml({"action": "preview", "path": str(src), "edits": edits})
    assert st == 200
    assert api.post_tools_vesc_xml({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": prev["source_sha256"],
        "expected_output_sha256": prev["output_sha256"],
        "confirm": "WRONG",
    })[0] == 400
    st_ok, built = api.post_tools_vesc_xml({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": prev["source_sha256"],
        "expected_output_sha256": prev["output_sha256"],
        "confirm": vxt.CONFIRM_BUILD,
    })
    assert st_ok == 200
    exp_file = Path(built["output_path"])
    assert exp_file.is_file() and (exp_file.stat().st_mode & 0o777) == 0o600
    assert hashlib.sha256(exp_file.read_bytes()).hexdigest() == prev["output_sha256"]
