"""Synthetic tests for offline ECUMaster EMU / EMU Black XML codec, workflow, CLI, and HTTP."""
from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest

from guzzionboard import __main__ as cli_main
from guzzionboard import emublack_xml as emu
from guzzionboard import emublack_xml_tune as emut
from guzzionboard import resources
from guzzionboard.server import Api

SYNTH_EMUB_V2 = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<project version="2.166">\n'
    "  <variables>\n"
    '    <symbol name="rpmLimit" value="8000" storage="word" type="value" />\n'
    '    <symbol name="trim" value="-5" storage="sbyte" type="value" />\n'
    '    <symbol name="note" value="hi" storage="char" type="value" />\n'
    '    <symbol name="iatCal" value="0" storage="eTmpSensorCal" type="struct" />\n'
    "  </variables>\n"
    "  <tables>\n"
    '    <symbol name="cltBins" storage="sword" width="4" height="1" data="-1E -A 0 1E " />\n'
    '    <symbol name="veTable" storage="u12" width="2" height="2" data="15C 161 172 17E " />\n'
    '    <symbol name="tpsScale" storage="ubyte" width="3" height="1" data="0 -15 -64 " />\n'
    '    <symbol name="posUbyte" storage="ubyte" width="2" height="1" data="0 A " />\n'
    "  </tables>\n"
    "  <userNames><name id=\"0\" value=\"Aux\"/></userNames>\n"
    "</project>\n"
).encode("utf-8")

SYNTH_EMUB_V3 = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<project version="3.059">\n'
    "  <variables>\n"
    '    <symbol name="variablesChecksum" value="1234" storage="word" type="value"/>\n'
    '    <symbol name="tablesChecksum" value="5678" storage="word" type="value"/>\n'
    '    <symbol name="rpmLimit" value="7000" storage="word" type="value"/>\n'
    "  </variables>\n"
    "  <tables>\n"
    '    <symbol name="veTable" storage="u12" width="2" height="1" data="100 200 "/>\n'
    "  </tables>\n"
    "  <userFunctions><fn id=\"1\"/></userFunctions>\n"
    "</project>\n"
).encode("utf-8")

SYNTH_EMUBT = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<project version="1.0">\n'
    "  <tables>\n"
    '    <symbol name="veTable" storage="u12" width="2" height="1" data="100 200 "/>\n'
    "  </tables>\n"
    "</project>\n"
).encode("utf-8")


def _make_zip(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for k, v in members.items():
            zf.writestr(k, v)
    return buf.getvalue()


def test_parse_inspect_verify_and_refusals() -> None:
    info2 = emu.inspect_emublack_xml(SYNTH_EMUB_V2)
    assert info2["file_kind"] == "emub_v2"
    assert info2["checksum_mode"] == "none_in_file"
    assert info2["counts"]["variables"] == 4
    assert info2["counts"]["variables_editable"] == 2
    assert info2["counts"]["tables"] == 4
    assert info2["counts"]["user_names"] == 1
    assert "ECUMaster XML" in emu.format_inspect_text(info2)

    sym = emu.inspect_emublack_xml(SYNTH_EMUB_V2, symbol="veTable")
    assert sym["tables"][0]["rows"] == [[0x15C, 0x161], [0x172, 0x17E]]
    assert len(emu.inspect_emublack_xml(SYNTH_EMUB_V2, kind="variable", search="rpm")["variables"]) == 1

    info3 = emu.inspect_emublack_xml(SYNTH_EMUB_V3)
    assert info3["file_kind"] == "emub3_xml"
    assert info3["checksum_mode"] == "unverified_external"
    assert info3["checksums"] == {"variablesChecksum": 1234, "tablesChecksum": 5678}
    assert info3["counts"]["user_functions"] == 1

    assert emu.verify_emublack_xml(SYNTH_EMUBT)["file_kind"] == "emubt"

    # Encrypted binary .emub3 ZIP refused
    with pytest.raises(emu.EmuBlackXmlError, match="encrypted binary"):
        emu.parse_emublack_xml(_make_zip({"projectemublackv3.crypted": b"\x00\x01"}))
    with pytest.raises(emu.EmuBlackXmlError, match="ZIP archive"):
        emu.parse_emublack_xml(_make_zip({"other.txt": b"hi"}))
    for bad in (
        b"",
        b"\x00xml",
        b"PK\x03\x04broken",
        b"<?xml version='1.0'?><other/>",
        b'<project version="2.0"/>',
        b'<!DOCTYPE x><project version="2.0"><tables/></project>',
    ):
        with pytest.raises(emu.EmuBlackXmlError):
            emu.parse_emublack_xml(bad)


def test_edits_signed_hex_export_emubt_and_guards() -> None:
    meta, noop = emu.apply_emublack_xml_edits(SYNTH_EMUB_V2, [])
    assert noop == SYNTH_EMUB_V2 and meta["payload_identical_to_source"] is True

    meta, ed = emu.apply_emublack_xml_edits(
        SYNTH_EMUB_V2,
        [
            {"kind": "variable", "name": "rpmLimit", "value": 7200},
            {"kind": "table", "name": "cltBins", "cells": [{"index": 0, "value": -13}]},
            {"kind": "table", "name": "veTable", "cells": [{"row": 1, "col": 0, "display": 35.0, "scale": 0.1}]},
            {"kind": "table", "name": "tpsScale", "cells": [{"index": 1, "value": -10}]},
            {"kind": "table", "name": "posUbyte", "allow_signed": True, "values": [-5, 10]},
        ],
    )
    assert b'value="7200"' in ed
    assert b'data="-D -A 0 1E "' in ed
    assert b'data="15C 161 15E 17E "' in ed
    assert b'data="0 -A -64 "' in ed
    assert b'data="-5 A "' in ed

    diff = emu.diff_emublack_xml(SYNTH_EMUB_V2, ed)
    assert diff["variable_changes_count"] == 1
    assert diff["table_changes_count"] == 4

    # 2D values edit
    _, ed2 = emu.apply_emublack_xml_edits(SYNTH_EMUB_V2, [{"kind": "table", "name": "veTable", "values": [[1, 2], [3, 4]]}])
    assert b'data="1 2 3 4 "' in ed2

    # export-emubt byte-identical on SYNTH_EMUBT
    em_meta, em_bytes = emu.build_emubt_bytes(SYNTH_EMUBT, ["veTable"])
    assert em_bytes == SYNTH_EMUBT
    assert em_meta["file_kind"] == "emubt"

    # export-emubt with edit from v3
    _, em_ed = emu.build_emubt_bytes(SYNTH_EMUB_V3, ["veTable"], edits=[{"kind": "table", "name": "veTable", "cells": [{"index": 0, "value": 0x150}]}])
    assert b'data="150 200 "' in em_ed
    assert em_ed.startswith(b'<?xml version="1.0" encoding="UTF-8"?>')

    # Read-only & bounds guards
    for bad_edits in (
        [{"kind": "variable", "name": "note", "value": 1}],
        [{"kind": "variable", "name": "iatCal", "value": 1}],
        [{"kind": "variable", "name": "rpmLimit", "value": 70000}],
        [{"kind": "variable", "name": "rpmLimit", "value": True}],
        [{"kind": "table", "name": "posUbyte", "cells": [{"index": 0, "value": -1}]}],
        [{"kind": "table", "name": "veTable", "cells": [{"row": 9, "col": 0, "value": 1}]}],
        [{"kind": "table", "name": "veTable", "cells": [{"index": 0, "display": 10.0}]}],
        [{"kind": "table", "name": "veTable", "values": [1, 2, 3]}],
        [{"kind": "table", "name": "veTable", "values": [[1, 2, 3]]}],
        [{"kind": "table", "name": "veTable", "cells": [{"index": 0, "value": 1}, {"index": 0, "value": 2}]}],
        [{"kind": "variable", "name": "rpmLimit", "value": 1}, {"kind": "variable", "name": "rpmLimit", "value": 2}],
    ):
        with pytest.raises(emu.EmuBlackXmlError):
            emu.apply_emublack_xml_edits(SYNTH_EMUB_V2, bad_edits)  # type: ignore[arg-type]

    with pytest.raises(emu.EmuBlackXmlError):
        emu.apply_emublack_xml_edits(SYNTH_EMUB_V3, [{"kind": "variable", "name": "variablesChecksum", "value": 0}])

    # Bad table length / token / duplicate
    broken = (
        b'<project version="2.0"><variables>'
        b'<symbol name="a" value="1" storage="word" type="value"/>'
        b'<symbol name="a" value="2" storage="word" type="value"/>'
        b'</variables><tables>'
        b'<symbol name="t" storage="ubyte" width="2" height="1" data="1 "/>'
        b'<symbol name="t2" storage="ubyte" width="1" height="1" data="ZZ "/>'
        b"</tables></project>"
    )
    assert emu.verify_emublack_xml(broken)["ok"] is False


def test_tune_cli_and_http(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(resources, "data_root", lambda: tmp_path / "data")
    src = tmp_path / "tune.emub"
    src.write_bytes(SYNTH_EMUB_V2)
    out = tmp_path / "tune_out.emub"
    man = tmp_path / "tune_out.json"
    emubt_out = tmp_path / "ve.emubt"
    edits = json.dumps([{"kind": "variable", "name": "rpmLimit", "value": 7200}])

    assert cli_main.main(["emublack-xml", "verify", str(src)]) == 0
    assert cli_main.main(["emublack-xml", "inspect", str(src), "--text"]) == 0
    assert cli_main.main(["emublack-xml", "build", str(src), "--edits", edits]) == 0
    assert cli_main.main(["emublack-xml", "build", str(src), "--edits", edits, "--out", str(out), "--manifest", str(man)]) == 0
    assert cli_main.main(["emublack-xml", "diff", str(src), str(out)]) == 0
    assert cli_main.main(["emublack-xml", "export-emubt", str(src), "--table", "veTable", "--out", str(emubt_out)]) == 0
    assert emubt_out.is_file()
    assert cli_main.main(["emublack-xml", "build", str(src), "--edits", edits, "--out", str(src)]) == 2
    assert cli_main.main(["emublack-xml", "build", str(src), "--edits", "{}"]) == 2
    capsys.readouterr()

    api = Api.__new__(Api)
    st, prev = api.post_tools_emublack_xml({"action": "preview", "path": str(src), "edits": [{"kind": "variable", "name": "rpmLimit", "value": 7200}]})
    assert st == 200
    assert api.post_tools_emublack_xml({"action": "inspect", "path": str(src)})[0] == 200
    assert api.post_tools_emublack_xml({"action": "verify", "path": str(src)})[0] == 200
    assert api.post_tools_emublack_xml({"action": "diff", "path_a": str(src), "path_b": str(out)})[0] == 200
    assert api.post_tools_emublack_xml({"action": "bogus"})[0] == 400
    assert api.post_tools_emublack_xml({"action": "verify", "path": str(src), "bad": 1})[0] == 400
    st, built = api.post_tools_emublack_xml({
        "action": "build",
        "path": str(src),
        "edits": [{"kind": "variable", "name": "rpmLimit", "value": 7200}],
        "expected_source_sha256": prev["source_sha256"],
        "expected_output_sha256": prev["output_sha256"],
        "confirm": emut.CONFIRM_BUILD,
    })
    assert st == 200 and Path(built["output_path"]).is_file()
    st, exp = api.post_tools_emublack_xml({
        "action": "export-emubt",
        "path": str(src),
        "tables": ["veTable"],
        "confirm": emut.CONFIRM_EMUBT,
    })
    assert st == 200 and Path(exp["output_path"]).suffix == ".emubt"

    # Extra codec & tune edge branches
    with pytest.raises(emu.EmuBlackXmlError):
        emu.parse_emublack_xml(b'<project version="2.0"><variables><symbol name="a" value="1"/></variables>')
    with pytest.raises(emu.EmuBlackXmlError):
        emu.inspect_emublack_xml(SYNTH_EMUB_V2, symbol="missing")
    with pytest.raises(emu.EmuBlackXmlError):
        emu.apply_emublack_xml_edits(SYNTH_EMUB_V2, [], expected_source_sha256="0" * 64)
    with pytest.raises(emu.EmuBlackXmlError):
        emu.apply_emublack_xml_edits(SYNTH_EMUB_V2, "bad")  # type: ignore[arg-type]
    with pytest.raises(emu.EmuBlackXmlError):
        emu.apply_emublack_xml_edits(b'<project version="2.0"><tables><symbol name="t" storage="ubyte" width="x" height="1" data="1"/><symbol name="t0" storage="ubyte" width="0" height="1" data=""/><symbol name="tm" storage="ubyte" width="1" height="1"/><symbol name="tu" storage="weird" width="1" height="1" data="1"/></tables><variables><symbol name="vu" value="1" storage="weird" type="value"/><symbol name="vm" storage="word" type="value"/><symbol name="vb" value="nope" storage="word" type="value"/></variables></project>', [])
    for bad in (
        ["nope"],
        [{"kind": "bad", "name": "x"}],
        [{"kind": "variable", "name": "rpmLimit", "value": 1, "x": 2}],
        [{"kind": "variable", "name": "missing", "value": 1}],
        [{"kind": "table", "name": "veTable", "x": 1}],
        [{"kind": "table", "name": "missing", "values": [1]}],
        [{"kind": "table", "name": "veTable", "allow_signed": "yes", "values": [1, 2, 3, 4]}],
        [{"kind": "table", "name": "veTable"}],
        [{"kind": "table", "name": "veTable", "cells": []}],
        [{"kind": "table", "name": "veTable", "cells": ["bad"]}],
        [{"kind": "table", "name": "veTable", "cells": [{"index": 99, "value": 1}]}],
        [{"kind": "table", "name": "veTable", "cells": [{"row": True, "col": 0, "value": 1}]}],
        [{"kind": "table", "name": "veTable", "cells": [{"value": 1}]}],
        [{"kind": "table", "name": "veTable", "cells": [{"index": 0}]}],
        [{"kind": "table", "name": "veTable", "cells": [{"index": 0, "value": 1.5}]}],
        [{"kind": "table", "name": "veTable", "cells": [{"index": 0, "display": True, "scale": 1.0}]}],
        [{"kind": "table", "name": "veTable", "values": "bad"}],
        [{"kind": "table", "name": "veTable", "values": [1, True, 3, 4]}],
        [{"kind": "table", "name": "veTable", "values": [99999, 2, 3, 4]}],
    ):
        with pytest.raises(emu.EmuBlackXmlError):
            emu.apply_emublack_xml_edits(SYNTH_EMUB_V2, bad)  # type: ignore[arg-type]
    with pytest.raises(emu.EmuBlackXmlError):
        emu.build_emubt_bytes(SYNTH_EMUB_V2, [])
    with pytest.raises(emu.EmuBlackXmlError):
        emu.build_emubt_bytes(SYNTH_EMUB_V2, ["missing"])
    with pytest.raises(ValueError):
        emut.inspect_emublack_file(str(src), symbol=123)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        emut.inspect_emublack_file(str(src), kind="bogus")
    with pytest.raises(ValueError):
        emut.preview_emublack_build(str(src), [], expected_source_sha256=123)  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        emut.export_emublack_build(str(src), [{"kind": "variable", "name": "rpmLimit", "value": 8000}], expected_source_sha256=prev["source_sha256"], expected_output_sha256=prev["source_sha256"], confirm="NO")
    with pytest.raises(ValueError):
        emut.export_emublack_build(str(src), [], expected_source_sha256=prev["source_sha256"], expected_output_sha256=prev["source_sha256"], confirm=emut.CONFIRM_BUILD)
    with pytest.raises(ValueError):
        emut.export_emublack_build(str(src), [{"kind": "variable", "name": "rpmLimit", "value": 8000}], expected_source_sha256="", expected_output_sha256="x", confirm=emut.CONFIRM_BUILD)
    with pytest.raises(ValueError):
        emut.export_emublack_build(str(src), [{"kind": "variable", "name": "rpmLimit", "value": 8000}], expected_source_sha256=prev["source_sha256"], expected_output_sha256="", confirm=emut.CONFIRM_BUILD)
    with pytest.raises(ValueError):
        emut.export_emublack_build(str(src), [{"kind": "variable", "name": "rpmLimit", "value": 8000}], expected_source_sha256=prev["source_sha256"], expected_output_sha256=prev["source_sha256"], confirm=emut.CONFIRM_BUILD)
    with pytest.raises(ValueError):
        emut.export_emublack_build(str(src), [{"kind": "variable", "name": "rpmLimit", "value": 7200}], expected_source_sha256=prev["source_sha256"], expected_output_sha256="0" * 64, confirm=emut.CONFIRM_BUILD)
    with pytest.raises(ValueError):
        emut.write_emublack_file(str(src), str(tmp_path / "x.emub"), [], manifest_path=str(src))
    with pytest.raises(ValueError):
        emut.export_emubt_file(str(src), ["veTable"], output_path=str(src))
    with pytest.raises(ValueError):
        emut.export_emubt_file(str(src), ["veTable"], confirm="NO")

