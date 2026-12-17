"""Synthetic tests for offline MaxxECU .MaxxECU-save codec, workflow, CLI, and HTTP."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from guzzionboard import __main__ as cli_main
from guzzionboard import maxxecu_save as mx
from guzzionboard import maxxecu_save_tune as mxt
from guzzionboard import resources
from guzzionboard.server import Api

SYNTH_XML_STR = (
    '<?xml version="1.0" encoding="utf-16"?>\n'
    "<MaxxECUSettingsFile>\n"
    "  <Fileinfo>\n"
    "    <Softwareversion>1.149</Softwareversion>\n"
    "    <EcuHWType>MINI</EcuHWType>\n"
    "    <ECUSerial>SYNTH01</ECUSerial>\n"
    "  </Fileinfo>\n"
    '  <ECUSettingsItem name="Fan Ctrl Temp">86</ECUSettingsItem>\n'
    '  <ECUSettingsItem name="TPS Voltage Closed">0.6</ECUSettingsItem>\n'
    '  <ECUSettingsItem name="IAT Volt">4.5,3.0,1.5</ECUSettingsItem>\n'
    '  <ECUSettingsItem name="OBD VIN">12345</ECUSettingsItem>\n'
    '  <ECUSettingsItem name="Note Text">hello</ECUSettingsItem>\n'
    '  <ECUSettingsItem name="DupItem">1</ECUSettingsItem>\n'
    '  <ECUSettingsItem name="DupItem">2</ECUSettingsItem>\n'
    '  <DynamicTable name="VE Table 1 data" AxisPageMemAddr="0">\n'
    '    <DynamicTableAxis name="X" AxisCellCount="2" AxisDataSource="61" StepMode="False">1000,2000</DynamicTableAxis>\n'
    '    <DynamicTableAxis name="Y" AxisCellCount="2" AxisDataSource="1" StepMode="False">50,100</DynamicTableAxis>\n'
    '    <DynamicTableAxis name="Z" AxisCellCount="1" AxisDataSource="0" StepMode="False">0</DynamicTableAxis>\n'
    '    <DynamicTableData XSize="2" YSize="2" DynamicMemoryAddress="10">40,45.5\n50,55.25</DynamicTableData>\n'
    "  </DynamicTable>\n"
    '  <DynamicTable name="FourD">\n'
    '    <DynamicTableAxis name="X" AxisCellCount="1">0</DynamicTableAxis>\n'
    '    <DynamicTableAxis name="Y" AxisCellCount="1">0</DynamicTableAxis>\n'
    '    <DynamicTableAxis name="Z" AxisCellCount="2">0,100</DynamicTableAxis>\n'
    '    <DynamicTableData XSize="1" YSize="1">1</DynamicTableData>\n'
    '    <DynamicTableData XSize="1" YSize="1">2</DynamicTableData>\n'
    "  </DynamicTable>\n"
    "</MaxxECUSettingsFile>\n"
)
SYNTH_SAVE = SYNTH_XML_STR.encode("utf-8")


def test_parse_inspect_encodings_and_refusals() -> None:
    info = mx.inspect_maxxecu_save(SYNTH_SAVE)
    assert info["actual_encoding"] == "utf-8"
    assert info["declared_encoding"] == "utf-16"
    assert info["declared_encoding_mismatch"] is True
    assert info["file_info"]["EcuHWType"] == "MINI"
    assert info["counts"]["settings"] == 7
    assert info["counts"]["settings_editable"] == 3
    assert info["counts"]["tables"] == 2
    assert info["counts"]["tables_editable"] == 1
    assert info["ok"] is True
    assert "MaxxECU save" in mx.format_inspect_text(info)

    tbl = mx.inspect_maxxecu_save(SYNTH_SAVE, name="VE Table 1 data")["tables"][0]
    assert tbl["rows"] == [[40, 45.5], [50, 55.25]]
    assert tbl["axes"]["X"]["values"] == [1000, 2000]
    assert len(mx.inspect_maxxecu_save(SYNTH_SAVE, kind="setting", search="fan")["settings"]) == 1

    # True UTF-16 LE BOM preserved
    u16 = b"\xff\xfe" + SYNTH_XML_STR.encode("utf-16-le")
    v16 = mx.verify_maxxecu_save(u16)
    assert v16["actual_encoding"] == "utf-16-le"
    assert v16["declared_encoding_mismatch"] is False
    _, u16_ed = mx.apply_maxxecu_save_edits(u16, [{"kind": "setting", "name": "Fan Ctrl Temp", "value": 90}])
    assert u16_ed.startswith(b"\xff\xfe")
    assert mx.inspect_maxxecu_save(u16_ed, name="Fan Ctrl Temp")["settings"][0]["value"] == 90

    # Refusals: empty, ZIP, encrypted/NUL, wrong root, DOCTYPE
    for bad in (
        b"",
        b"PK\x03\x04zip",
        b"\x89PNG\r\n\x1a\n\x00\x00",
        b"\xff\x00\xfe\x01",
        b"<other/>",
        b"<!DOCTYPE x><MaxxECUSettingsFile/>",
    ):
        with pytest.raises(mx.MaxxEcuSaveError):
            mx.parse_maxxecu_save(bad)


def test_edits_monotonicity_and_guards() -> None:
    meta, noop = mx.apply_maxxecu_save_edits(SYNTH_SAVE, [])
    assert noop == SYNTH_SAVE and meta["payload_identical_to_source"] is True

    meta, ed = mx.apply_maxxecu_save_edits(
        SYNTH_SAVE,
        [
            {"kind": "setting", "name": "Fan Ctrl Temp", "value": 88},
            {"kind": "setting", "name": "TPS Voltage Closed", "value": 0.65},
            {"kind": "setting", "name": "IAT Volt", "cells": [{"index": 1, "value": 3.25}]},
            {"kind": "table", "name": "VE Table 1 data", "cells": [{"row": 0, "col": 1, "value": 46.2}]},
            {"kind": "axis", "name": "VE Table 1 data", "axis": "X", "cells": [{"index": 0, "value": 1200}]},
        ],
    )
    assert ed.startswith(b'<?xml version="1.0" encoding="utf-16"?>')
    assert b">88<" in ed
    assert b">0.65<" in ed
    assert b">4.5,3.25,1.5<" in ed
    assert b">40,46.2\n50,55.25<" in ed
    assert b">1200,2000<" in ed

    diff = mx.diff_maxxecu_save(SYNTH_SAVE, ed)
    assert diff["setting_changes_count"] == 3
    assert diff["table_changes_count"] == 1

    # Whole-table values (2D & flat)
    _, ed2 = mx.apply_maxxecu_save_edits(SYNTH_SAVE, [{"kind": "table", "name": "VE Table 1 data", "values": [[1, 2], [3, 4]]}])
    assert b">1,2\n3,4<" in ed2
    _, ed3 = mx.apply_maxxecu_save_edits(SYNTH_SAVE, [{"kind": "setting", "name": "IAT Volt", "values": [5, 4, 3]}])
    assert b">5,4,3<" in ed3

    # Guards
    for bad in (
        [{"kind": "setting", "name": "OBD VIN", "value": 1}],
        [{"kind": "setting", "name": "Note Text", "value": 1}],
        [{"kind": "setting", "name": "DupItem", "value": 1}],
        [{"kind": "setting", "name": "Fan Ctrl Temp", "value": True}],
        [{"kind": "setting", "name": "Fan Ctrl Temp", "value": float("inf")}],
        [{"kind": "setting", "name": "IAT Volt", "values": [1, 2]}],
        [{"kind": "table", "name": "FourD", "cells": [{"row": 0, "col": 0, "value": 9}]}],
        [{"kind": "table", "name": "VE Table 1 data", "cells": [{"row": 5, "col": 0, "value": 1}]}],
        [{"kind": "table", "name": "VE Table 1 data", "values": [1, 2, 3]}],
        [{"kind": "axis", "name": "VE Table 1 data", "axis": "X", "values": [2000, 1000]}],
        [{"kind": "axis", "name": "VE Table 1 data", "axis": "W", "values": [1]}],
        [{"kind": "setting", "name": "Fan Ctrl Temp", "value": 1}, {"kind": "setting", "name": "Fan Ctrl Temp", "value": 2}],
    ):
        with pytest.raises(mx.MaxxEcuSaveError):
            mx.apply_maxxecu_save_edits(SYNTH_SAVE, bad)  # type: ignore[arg-type]

    # Bad table dims
    bad_tbl = b'<MaxxECUSettingsFile><DynamicTable name="T"><DynamicTableData XSize="3" YSize="1">1,2</DynamicTableData></DynamicTable></MaxxECUSettingsFile>'
    assert mx.verify_maxxecu_save(bad_tbl)["ok"] is False


def test_tune_cli_and_http(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    src = tmp_path / "tune.MaxxECU-save"
    src.write_bytes(SYNTH_SAVE)
    out = tmp_path / "tune_out.MaxxECU-save"
    man = tmp_path / "tune_out.json"
    edits = json.dumps([{"kind": "setting", "name": "Fan Ctrl Temp", "value": 88}])

    assert cli_main.main(["maxxecu-save", "verify", str(src)]) == 0
    assert cli_main.main(["maxxecu-save", "inspect", str(src), "--text"]) == 0
    assert cli_main.main(["maxxecu-save", "build", str(src), "--edits", edits]) == 0
    assert cli_main.main(["maxxecu-save", "build", str(src), "--edits", edits, "--out", str(out), "--manifest", str(man)]) == 0
    assert cli_main.main(["maxxecu-save", "diff", str(src), str(out)]) == 0
    assert cli_main.main(["maxxecu-save", "build", str(src), "--edits", edits, "--out", str(src)]) == 2
    assert cli_main.main(["maxxecu-save", "build", str(src), "--edits", "bad"]) == 2
    capsys.readouterr()

    api = Api.__new__(Api)
    st, prev = api.post_tools_maxxecu_save({"action": "preview", "path": str(src), "edits": [{"kind": "setting", "name": "Fan Ctrl Temp", "value": 88}]})
    assert st == 200
    assert api.post_tools_maxxecu_save({"action": "inspect", "path": str(src)})[0] == 200
    assert api.post_tools_maxxecu_save({"action": "verify", "path": str(src)})[0] == 200
    assert api.post_tools_maxxecu_save({"action": "diff", "path_a": str(src), "path_b": str(out)})[0] == 200
    assert api.post_tools_maxxecu_save({"action": "bogus"})[0] == 400
    assert api.post_tools_maxxecu_save({"action": "verify", "path": str(src), "bad": 1})[0] == 400
    assert api.post_tools_maxxecu_save({"action": "build", "path": str(src), "edits": [{"kind": "setting", "name": "Fan Ctrl Temp", "value": 88}], "expected_source_sha256": prev["source_sha256"], "expected_output_sha256": prev["output_sha256"], "confirm": "NO"})[0] == 400
    st, built = api.post_tools_maxxecu_save({
        "action": "build",
        "path": str(src),
        "edits": [{"kind": "setting", "name": "Fan Ctrl Temp", "value": 88}],
        "expected_source_sha256": prev["source_sha256"],
        "expected_output_sha256": prev["output_sha256"],
        "confirm": mxt.CONFIRM_BUILD,
    })
    assert st == 200 and Path(built["output_path"]).is_file() and Path(built["manifest_path"]).is_file()

    # Extra codec, encoding & tune edge branches
    bom8 = b"\xef\xbb\xbf" + SYNTH_SAVE
    assert mx.verify_maxxecu_save(bom8)["actual_encoding"] == "utf-8"
    _, bom8_ed = mx.apply_maxxecu_save_edits(bom8, [{"kind": "setting", "name": "Fan Ctrl Temp", "value": -0.0}])
    assert bom8_ed.startswith(b"\xef\xbb\xbf") and b">0<" in bom8_ed
    u16be = b"\xfe\xff" + SYNTH_XML_STR.encode("utf-16-be")
    assert mx.verify_maxxecu_save(u16be)["actual_encoding"] == "utf-16-be"
    with pytest.raises(mx.MaxxEcuSaveError):
        mx.parse_maxxecu_save(b"<MaxxECUSettingsFile>")
    with pytest.raises(mx.MaxxEcuSaveError):
        mx.inspect_maxxecu_save(SYNTH_SAVE, name="missing")
    with pytest.raises(mx.MaxxEcuSaveError):
        mx.apply_maxxecu_save_edits(SYNTH_SAVE, [], expected_source_sha256="0" * 64)
    with pytest.raises(mx.MaxxEcuSaveError):
        mx.apply_maxxecu_save_edits(SYNTH_SAVE, "bad")  # type: ignore[arg-type]
    bad_shape = (
        b'<MaxxECUSettingsFile>'
        b'<ECUSettingsItem name="Empty"></ECUSettingsItem>'
        b'<DynamicTable name="Bad">'
        b'<DynamicTableAxis name="X" AxisCellCount="2">1,2,3</DynamicTableAxis>'
        b'<DynamicTableAxis name="Y" AxisCellCount="x">1</DynamicTableAxis>'
        b'<DynamicTableData XSize="x" YSize="1">1</DynamicTableData>'
        b'</DynamicTable>'
        b'<DynamicTable name="DupT"><DynamicTableData XSize="1" YSize="1">1</DynamicTableData></DynamicTable>'
        b'<DynamicTable name="DupT"><DynamicTableData XSize="1" YSize="1">2</DynamicTableData></DynamicTable>'
        b'</MaxxECUSettingsFile>'
    )
    assert mx.verify_maxxecu_save(bad_shape)["ok"] is False
    with pytest.raises(mx.MaxxEcuSaveError):
        mx.apply_maxxecu_save_edits(bad_shape, [])
    for bad in (
        ["nope"],
        [{"kind": "bad", "name": "x"}],
        [{"kind": "setting", "name": "missing", "value": 1}],
        [{"kind": "setting", "name": "Fan Ctrl Temp", "value": 1, "x": 2}],
        [{"kind": "setting", "name": "IAT Volt", "x": 1}],
        [{"kind": "setting", "name": "IAT Volt"}],
        [{"kind": "setting", "name": "IAT Volt", "cells": []}],
        [{"kind": "setting", "name": "IAT Volt", "cells": ["bad"]}],
        [{"kind": "setting", "name": "IAT Volt", "cells": [{"index": 9, "value": 1}]}],
        [{"kind": "setting", "name": "IAT Volt", "cells": [{"index": 0, "value": 1}, {"index": 0, "value": 2}]}],
        [{"kind": "setting", "name": "IAT Volt", "values": "bad"}],
        [{"kind": "axis", "name": "VE Table 1 data", "axis": "X", "values": [1, 2]}, {"kind": "axis", "name": "VE Table 1 data", "axis": "X", "values": [2, 3]}],
        [{"kind": "axis", "name": "missing", "axis": "X", "values": [1, 2]}],
        [{"kind": "axis", "name": "VE Table 1 data", "axis": "X", "x": 1, "values": [1, 2]}],
        [{"kind": "table", "name": "VE Table 1 data", "values": [1, 2, 3, 4]}, {"kind": "table", "name": "VE Table 1 data", "values": [1, 2, 3, 4]}],
        [{"kind": "table", "name": "missing", "values": [1]}],
        [{"kind": "table", "name": "VE Table 1 data", "x": 1}],
        [{"kind": "table", "name": "VE Table 1 data"}],
        [{"kind": "table", "name": "VE Table 1 data", "cells": []}],
        [{"kind": "table", "name": "VE Table 1 data", "cells": [{"row": 0}]}],
        [{"kind": "table", "name": "VE Table 1 data", "cells": [{"row": True, "col": 0, "value": 1}]}],
        [{"kind": "table", "name": "VE Table 1 data", "cells": [{"row": 0, "col": 0, "value": 1}, {"row": 0, "col": 0, "value": 2}]}],
        [{"kind": "table", "name": "VE Table 1 data", "values": "bad"}],
        [{"kind": "table", "name": "VE Table 1 data", "values": [[1, 2, 3]]}],
    ):
        with pytest.raises(mx.MaxxEcuSaveError):
            mx.apply_maxxecu_save_edits(SYNTH_SAVE, bad)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        mxt.inspect_maxxecu_file(str(src), name=123)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        mxt.inspect_maxxecu_file(str(src), kind="bogus")
    with pytest.raises(ValueError):
        mxt.preview_maxxecu_build(str(src), [], expected_source_sha256=123)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        mxt.export_maxxecu_build(str(src), [], expected_source_sha256=prev["source_sha256"], expected_output_sha256=prev["source_sha256"], confirm=mxt.CONFIRM_BUILD)
    with pytest.raises(ValueError):
        mxt.export_maxxecu_build(str(src), [{"kind": "setting", "name": "Fan Ctrl Temp", "value": 86}], expected_source_sha256="", expected_output_sha256="x", confirm=mxt.CONFIRM_BUILD)
    with pytest.raises(ValueError):
        mxt.export_maxxecu_build(str(src), [{"kind": "setting", "name": "Fan Ctrl Temp", "value": 86}], expected_source_sha256=prev["source_sha256"], expected_output_sha256="", confirm=mxt.CONFIRM_BUILD)
    with pytest.raises(ValueError):
        mxt.export_maxxecu_build(str(src), [{"kind": "setting", "name": "Fan Ctrl Temp", "value": 86}], expected_source_sha256=prev["source_sha256"], expected_output_sha256=prev["source_sha256"], confirm=mxt.CONFIRM_BUILD)
    with pytest.raises(ValueError):
        mxt.export_maxxecu_build(str(src), [{"kind": "setting", "name": "Fan Ctrl Temp", "value": 88}], expected_source_sha256=prev["source_sha256"], expected_output_sha256="0" * 64, confirm=mxt.CONFIRM_BUILD)
    with pytest.raises(ValueError):
        mxt.write_maxxecu_file(str(src), str(tmp_path / "x.MaxxECU-save"), [], manifest_path=str(src))

