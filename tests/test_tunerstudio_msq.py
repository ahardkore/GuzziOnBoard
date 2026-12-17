"""Synthetic tests for offline TunerStudio .msq verification, editing, CLI, and HTTP."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from guzzionboard import resources
from guzzionboard import tunerstudio_msq as tm
from guzzionboard import tunerstudio_msq_tune as tmt
from guzzionboard.__main__ import main as cli_main
from guzzionboard.server import Api

_SAMPLE_MSQ = (
    '<?xml version="1.0" encoding="ISO-8859-1"?>\n'
    '<msq xmlns="http://www.msefi.com/:msq">\n'
    '    <bibliography author="Test" tuneComment="Base" writeDate="2026-01-01"/>\n'
    '    <versionInfo fileFormat="5.0" firmwareInfo="speeduino-test" nPages="2" signature="speeduino 202504-dev"/>\n'
    '    <page>\n'
    '        <pcVariable name="tuneCrcPcVariable">12345.0</pcVariable>\n'
    '    </page>\n'
    '    <page number="0" size="128">\n'
    '        <constant name="reqFuel" units="ms" digits="1">8.4</constant>\n'
    '        <constant name="softRevLim" units="RPM" digits="0">9500</constant>\n'
    '        <constant name="hardRevLim" units="RPM" digits="0">10000</constant>\n'
    '        <constant name="aeMode">"TPS"</constant>\n'
    '        <constant name="aeColdTaperMin" units="C" digits="0">60</constant>\n'
    '        <constant name="note"/>\n'
    '        <constant name="engineType">"4-cyl"</constant>\n'
    '        <constant name="tachoPin">"1"</constant>\n'
    '        <constant name="triggerTeeth">36</constant>\n'
    '        <constant name="luaScript">print(1)</constant>\n'
    '        <constant name="o2SensorDisable">"Off"</constant>\n'
    '        <constant name="sharedConst" digits="0">1</constant>\n'
    '        <constant name="rpmBins" rows="4" cols="1" units="RPM" digits="0">\n'
    '         1000 \n'
    '         2000 \n'
    '         4000 \n'
    '         6000 \n'
    '        </constant>\n'
    '    </page>\n'
    '    <page number="1" size="16">\n'
    '        <constant name="sharedConst" digits="0">2</constant>\n'
    '        <constant name="veTable" rows="2" cols="2" units="%" digits="1">\n'
    '         45.0 50.0 \n'
    '         55.5 60.0 \n'
    '        </constant>\n'
    '    </page>\n'
    '    <settings><setting name="CELSIUS" value="true"/></settings>\n'
    '    <userComments><userComment name="reqFuel" value="ok"/></userComments>\n'
    '</msq>\n'
).encode("iso-8859-1")

_SAMPLE_INI = b"""[MegaTune]
   signature = "speeduino 202504-dev"

[Constants]
   endianness = little
   nPages = 2
   pageSize = 128, 16
page = 1
   reqFuel = scalar, U08, 0, "ms", 0.1, 0, 0.5, 25.5, 1 ; inline comment
#if CELSIUS
   aeColdTaperMin = scalar, S08, 2, "C", 1.0, -40, -40, 120, 0
#else
   aeColdTaperMin = scalar, S08, 2, "F", 1.8, -22, -40, 248, 0
#endif
   aeMode = bits, U08, 3, [0:1], "TPS", "MAP", "INVALID", "INVALID"
   pinLayout = bits, U08, 4, [0:7], $pinLayouts
   note = string, ASCII, 8, 10
page = 2
   veTable = array, U08, 0, [2x2], "%", 1.0, 0, 0, 200, 1
"""


def test_ini_parser_and_verify():
    ini = tm.parse_tunerstudio_ini(_SAMPLE_INI)
    assert ini["signature"] == "speeduino 202504-dev"
    assert ini["n_pages"] == 2 and ini["page_sizes"] == [128, 16] and ini["endianness"] == "little"
    assert len(ini["constants"]["aeColdTaperMin"]) == 2
    assert ini["constants"]["pinLayout"][0]["has_macro"]
    assert ini["constants"]["veTable"][0]["page"] == 1

    with pytest.raises(tm.TunerStudioMsqError):
        tm.parse_tunerstudio_ini(b"")
    with pytest.raises(tm.TunerStudioMsqError):
        tm.parse_tunerstudio_ini(b"a\x00b")

    v = tm.verify_msq(_SAMPLE_MSQ, ini_data=_SAMPLE_INI)
    assert v["ok"] and v["family"] == "Speeduino" and v["encoding"] == "iso-8859-1"
    assert v["ini_loaded"] and v["ini_signature_match"] is True
    assert v["page_count"] == 2 and v["constant_count"] == 15
    assert any("tuneCrc" in w for w in v["warnings"])

    # Family detection variants
    for sig, fam in (
        ("rusEFI master.2026", "rusEFI"),
        ("MS3 Format 0568", "MegaSquirt-3"),
        ("MS2Extra comms342", "MegaSquirt-2 / MicroSquirt"),
        ("MSNS-extra 029y4", "MegaSquirt-1"),
        ("CustomECU 1.0", "TunerStudio-compatible"),
    ):
        raw = _SAMPLE_MSQ.replace(b"speeduino 202504-dev", sig.encode("ascii"))
        assert tm.verify_msq(raw)["family"] == fam

    # Signature mismatch with INI
    bad_ini = _SAMPLE_INI.replace(b"202504-dev", b"999999").replace(b"nPages = 2", b"nPages = 3")
    vm = tm.verify_msq(_SAMPLE_MSQ, ini_data=bad_ini)
    assert not vm["ok"] and vm["ini_signature_match"] is False
    assert any("nPages differs" in w for w in vm["warnings"])


def test_inspect_and_structural_errors():
    ins = tm.inspect_msq(_SAMPLE_MSQ, "/x.msq", page=1, kind="matrix", editable_only=True)
    assert len(ins["constants"]) == 1 and "values" not in ins["constants"][0]
    ins_c = tm.inspect_msq(_SAMPLE_MSQ, constant_name="veTable")
    assert ins_c["constants"][0]["values"] == [[45.0, 50.0], [55.5, 60.0]]
    assert "TunerStudio MSQ:" in tm.format_inspect_text(ins_c)

    with pytest.raises(tm.TunerStudioMsqError):
        tm.inspect_msq(_SAMPLE_MSQ, constant_name="doesNotExist")

    for bad in (
        b"<!DOCTYPE x><msq/>",
        b"<notmsq/>",
    ):
        with pytest.raises(tm.TunerStudioMsqError):
            tm.verify_msq(bad)

    bad_struct = (
        b'<msq xmlns="http://other"><versionInfo nPages="abc"/>'
        b'<page number="0"><constant name="a" rows="2" cols="2">1 2 3</constant>'
        b'<constant name="b">1</constant><constant name="b">2</constant>'
        b'<constant name="c" rows="1">nan</constant></page>'
        b'<page number="0"/></msq>'
    )
    vs = tm.verify_msq(bad_struct)
    assert not vs["ok"] and len(vs["errors"]) >= 4 and vs["warnings"]
    assert "ERROR:" in tm.format_inspect_text(tm.inspect_msq(bad_struct))
    assert not tm.verify_msq(b"<msq/>")["ok"]


def test_edits_span_preservation_and_invariants():
    # No-op is byte-identical
    m0, out0 = tm.apply_msq_edits(_SAMPLE_MSQ, [{"name": "reqFuel", "value": 8.4}], ini_data=_SAMPLE_INI)
    assert out0 == _SAMPLE_MSQ and m0["payload_identical_to_source"]

    # Single-cell edit preserves ISO-8859-1 and exact row trailing space (0-byte delta)
    m_cell, out_cell = tm.apply_msq_edits(
        _SAMPLE_MSQ, [{"name": "veTable", "row": 0, "col": 1, "value": 51.0}], ini_data=_SAMPLE_INI
    )
    assert len(out_cell) == len(_SAMPLE_MSQ)
    assert b"45.0 51.0 " in out_cell
    assert m_cell["changed_constant_count"] == 1

    # Batch cells, full matrix, vector index, scalar, enum, self-closing string, disambiguated page
    edits = [
        {"name": "reqFuel", "value": 9.0},
        {"name": "aeMode", "value": "MAP"},
        {"name": "aeColdTaperMin", "value": 70},
        {"name": "note", "value": "bike"},
        {"name": "sharedConst", "page": 1, "value": 7},
        {"name": "rpmBins", "index": 3, "value": 7000},
        {"name": "veTable", "cells": [[0, 0, 46.0], [1, 1, 61.5]]},
    ]
    m1, out1 = tm.apply_msq_edits(_SAMPLE_MSQ, edits, ini_data=_SAMPLE_INI)
    assert m1["changed_constant_count"] == 7
    assert b'<constant name="note">bike</constant>' in out1 and b'"MAP"' in out1
    diff = tm.diff_msq(_SAMPLE_MSQ, out1)
    assert diff["change_count"] == 7 and not diff["identical_bytes"]

    # Full matrix & vector values replacement
    m2, out2 = tm.apply_msq_edits(
        _SAMPLE_MSQ,
        [
            {"name": "veTable", "values": [[40, 41], [42, 43]]},
            {"name": "rpmBins", "values": [800, 1600, 3200, 6400]},
        ],
        ini_data=_SAMPLE_INI,
    )
    assert m2["changed_constant_count"] == 2
    assert tm.inspect_msq(out2, constant_name="veTable")["constants"][0]["values"] == [[40.0, 41.0], [42.0, 43.0]]

    # Read-only, bounds, shape, ambiguity, and invariant rejections
    for bad_edits in (
        [{"name": "engineType", "value": "2-cyl"}],
        [{"name": "tachoPin", "value": "2"}],
        [{"name": "triggerTeeth", "value": 24}],
        [{"name": "luaScript", "value": "bad()"}],
        [{"name": "o2SensorDisable", "value": "On"}],
        [{"name": "reqFuel", "value": 99.0}],  # > INI max 25.5
        [{"name": "reqFuel", "value": 0.1}],  # < INI min 0.5
        [{"name": "aeColdTaperMin", "value": 150}],  # > Celsius max 120 (not Fahrenheit 248!)
        [{"name": "aeMode", "value": "INVALID"}],
        [{"name": "aeMode", "value": "BOGUS"}],
        [{"name": "note", "value": "too_long_string"}],
        [{"name": "note", "value": 'has"quote'}],
        [{"name": "sharedConst", "value": 5}],  # ambiguous page
        [{"name": "sharedConst", "page": 9, "value": 5}],
        [{"name": "missing", "value": 1}],
        [{"name": "softRevLim", "value": 10500}],  # > hardRevLim 10000
        [{"name": "rpmBins", "index": 2, "value": 1500}],  # non-monotonic
        [{"name": "veTable", "row": 5, "col": 0, "value": 10}],
        [{"name": "veTable", "values": [[1, 2]]}],
        [{"name": "veTable", "values": [[1], [2]]}],
        [{"name": "veTable", "cells": []}],
        [{"name": "veTable", "cells": [[0, 0]]}],
        [{"name": "veTable", "value": 1, "values": [[1, 1], [1, 1]]}],
        [{"name": "rpmBins", "index": 9, "value": 1}],
        [{"name": "rpmBins", "values": [1, 2]}],
        [{"name": "reqFuel", "row": 0, "value": 1}],
        [{"name": "reqFuel", "value": "nan"}],
        [{"name": "reqFuel", "value": 1, "extra": 2}],
    ):
        with pytest.raises(tm.TunerStudioMsqError):
            tm.apply_msq_edits(_SAMPLE_MSQ, bad_edits, ini_data=_SAMPLE_INI)

    # Signature mismatch refused on edit
    with pytest.raises(tm.TunerStudioMsqError):
        tm.apply_msq_edits(_SAMPLE_MSQ, [], ini_data=_SAMPLE_INI.replace(b"202504-dev", b"other"))
    with pytest.raises(tm.TunerStudioMsqError):
        tm.apply_msq_edits(_SAMPLE_MSQ, [], expected_source_sha256="0" * 64)


def test_cli_and_http_workflow(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    src = tmp_path / "tune.msq"
    ini = tmp_path / "fw.ini"
    src.write_bytes(_SAMPLE_MSQ)
    ini.write_bytes(_SAMPLE_INI)
    edits = [{"name": "reqFuel", "value": 8.6}]
    ef = tmp_path / "edits.json"
    ef.write_text(json.dumps(edits), encoding="utf-8")

    assert cli_main(["tunerstudio-msq", "verify", str(src), "--ini", str(ini)]) == 0
    assert cli_main(["tunerstudio-msq", "inspect", str(src), "--text", "--ini", str(ini)]) == 0
    assert cli_main(["tunerstudio-msq", "inspect", str(src), "--constant", "veTable"]) == 0
    assert cli_main(["tunerstudio-msq", "build", str(src), "--edits", str(ef)]) == 0
    out = tmp_path / "out.msq"
    man = tmp_path / "out.json"
    assert cli_main([
        "tunerstudio-msq", "build", str(src), "--edits", json.dumps(edits),
        "--ini", str(ini), "--out", str(out), "--manifest", str(man),
    ]) == 0
    assert out.is_file() and man.is_file()
    assert cli_main(["tunerstudio-msq", "build", str(src), "--edits", json.dumps(edits), "--out", str(src)]) == 2
    assert cli_main(["tunerstudio-msq", "build", str(src), "--edits", "badjson"]) == 2
    assert cli_main(["tunerstudio-msq", "diff", str(src), str(out)]) == 0
    assert cli_main(["tunerstudio-msq", "verify", str(src), "--ini", str(tmp_path / "missing.ini")]) == 2

    api = Api.__new__(Api)
    assert api.post_tools_tunerstudio_msq([])[0] == 400  # type: ignore[arg-type]
    assert api.post_tools_tunerstudio_msq({"action": "nope"})[0] == 400
    assert api.post_tools_tunerstudio_msq({"action": "verify", "path": str(src), "bogus": 1})[0] == 400
    assert api.post_tools_tunerstudio_msq({"action": "inspect", "path": str(src), "kind": "scalar"})[0] == 200
    assert api.post_tools_tunerstudio_msq({"action": "verify", "path": str(src), "ini_path": str(ini)})[0] == 200
    assert api.post_tools_tunerstudio_msq({"action": "diff", "path_a": str(src), "path_b": str(out)})[0] == 200
    st, prev = api.post_tools_tunerstudio_msq({"action": "preview", "path": str(src), "edits": edits})
    assert st == 200
    assert api.post_tools_tunerstudio_msq({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": prev["source_sha256"],
        "expected_output_sha256": "f" * 64,
        "confirm": tmt.CONFIRM_BUILD,
    })[0] == 400
    st_ok, built = api.post_tools_tunerstudio_msq({
        "action": "build", "path": str(src), "edits": edits,
        "expected_source_sha256": prev["source_sha256"],
        "expected_output_sha256": prev["output_sha256"],
        "confirm": tmt.CONFIRM_BUILD,
        "ini_path": str(ini),
    })
    assert st_ok == 200
    exp_file = Path(built["output_path"])
    assert exp_file.is_file() and (exp_file.stat().st_mode & 0o777) == 0o600
    assert hashlib.sha256(exp_file.read_bytes()).hexdigest() == prev["output_sha256"]
