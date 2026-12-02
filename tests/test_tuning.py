"""Evidence-backed map editing and reproducible tuning builds."""
from __future__ import annotations

import json
from functools import partial
from pathlib import Path

import pytest

from guzzionboard.firmware import FirmwareImage
from guzzionboard.maps import XdfError, XdfFile, inverse_math
from guzzionboard.tuning import (
    TUNING_ACKNOWLEDGEMENT,
    TuningError,
    build_tune,
    preview_tune,
)

XDF_TEXT = """<?xml version="1.0"?>
<XDFFORMAT version="1.60">
  <XDFHEADER>
    <deftitle>5AM evidence build fixture</deftitle>
    <fileversion>1.0</fileversion>
    <DEFAULTS signed="0" lsbfirst="0" />
    <REGION size="0x100" />
    <CATEGORY index="0" name="Fuel" />
  </XDFHEADER>
  <XDFTABLE uniqueid="fuel-main">
    <title>Main fuel</title><description>fixture table</description>
    <CATEGORYMEM category="0" />
    <XDFAXIS id="x"><indexcount>2</indexcount>
      <LABEL index="0" value="1000"/><LABEL index="1" value="2000"/>
      <MATH equation="X"><VAR id="X"/></MATH></XDFAXIS>
    <XDFAXIS id="y"><indexcount>2</indexcount>
      <LABEL index="0" value="low"/><LABEL index="1" value="high"/>
      <MATH equation="X"><VAR id="X"/></MATH></XDFAXIS>
    <XDFAXIS id="z"><EMBEDDEDDATA mmedaddress="0x20"
      mmedelementsizebits="8" mmedrowcount="2" mmedcolcount="2"/>
      <units>ms</units><decimalpl>1</decimalpl>
      <MATH equation="X/10"><VAR id="X"/></MATH></XDFAXIS>
  </XDFTABLE>
  <XDFCONSTANT uniqueid="rev-limit">
    <title>Rev limiter</title><EMBEDDEDDATA mmedaddress="0x30"
      mmedelementsizebits="16"/><units>RPM</units>
    <MATH equation="X*25"><VAR id="X"/></MATH>
  </XDFCONSTANT>
</XDFFORMAT>
"""


@pytest.fixture
def xdf(tmp_path) -> XdfFile:
    path = tmp_path / "5AM_fixture.xdf"
    path.write_text(XDF_TEXT)
    return XdfFile.from_file(path)


@pytest.fixture
def source(tmp_path) -> FirmwareImage:
    data = bytearray(0x100)
    data[0x20:0x24] = bytes([10, 20, 30, 40])
    data[0x30:0x32] = (340).to_bytes(2, "big")
    image = FirmwareImage(
        bytes(data), ecu_id="5am", region="flash", source="backup",
        identity={"Hardware": "IAW5AMHW610"},
    )
    image.save(tmp_path / "base.bin")
    return image


EVIDENCE = {
    "title": "Documented dyno recommendation",
    "url": "https://example.org/recommendations/griso-stage-one",
    "publisher": "Example workshop",
    "rationale": "Applies to this exact 5AM hardware and exhaust configuration.",
    "quote": "Set the named cell to 5.5 ms after measurement.",
}


def test_inverse_math_quantises_and_refuses_out_of_range():
    assert inverse_math("X*25", 9000, size_bits=16, signed=False) == (360, 9000)
    assert inverse_math("X/10", 5.54, size_bits=8, signed=False, decimalpl=1) == (55, 5.5)
    raw, value = inverse_math("15000000/X", 3000, size_bits=16, signed=False)
    assert raw == 5000 and value == 3000
    with pytest.raises(XdfError, match="cannot be represented"):
        inverse_math("X/10", 1000, size_bits=8, signed=False, decimalpl=1)


def test_apply_changes_writes_only_named_cells_and_keeps_source(xdf, source):
    original = bytes(source.data)
    rendered = xdf.render(source)
    fuel = rendered["tables"][0]
    limiter = rendered["constants"][0]
    tuned, changes = xdf.apply_changes(source, [
        {
            "kind": "table", "id": fuel["id"], "row": 1, "col": 1,
            "expected_raw": fuel["raw_values"][1][1], "value": 5.5,
            "x": fuel["x"][1], "y": fuel["y"][1],
        },
        {
            "kind": "constant", "id": limiter["id"],
            "expected_raw": limiter["raw"], "value": 9000,
        },
    ])
    assert source.data == original, "a build must never mutate its source"
    assert tuned[0x23] == 55
    assert int.from_bytes(tuned[0x30:0x32], "big") == 360
    changed_offsets = {i for i, (a, b) in enumerate(zip(original, tuned)) if a != b}
    assert changed_offsets == {0x23, 0x31}
    assert [change["title"] for change in changes] == ["Main fuel", "Rev limiter"]
    assert changes[0]["image_offset"] == "0x23"


def test_apply_changes_uses_expected_raw_as_an_optimistic_lock(xdf, source):
    with pytest.raises(XdfError, match="source changed"):
        xdf.apply_changes(source, [{
            "kind": "table", "id": "fuel-main", "row": 0, "col": 0,
            "expected_raw": 99, "value": 2.0,
        }])
    with pytest.raises(XdfError, match="more than once"):
        xdf.apply_changes(source, [
            {"kind": "table", "id": "fuel-main", "row": 0, "col": 0,
             "expected_raw": 10, "value": 2.0},
            {"kind": "table", "id": "fuel-main", "row": 0, "col": 0,
             "expected_raw": 10, "value": 2.1},
        ])


def test_build_requires_liability_evidence_and_non_base_opt_in(xdf, source, tmp_path):
    change = [{
        "kind": "table", "id": "fuel-main", "row": 0, "col": 0,
        "expected_raw": 10, "value": 2.0,
    }]
    with pytest.raises(TuningError, match="repeat exactly"):
        build_tune(
            source, xdf, change, recommendation=EVIDENCE,
            acknowledgement="yes", source_is_base_map=True, output_dir=tmp_path,
        )
    with pytest.raises(TuningError, match="inspectable"):
        build_tune(
            source, xdf, change,
            recommendation={**EVIDENCE, "url": "someone told me"},
            acknowledgement=TUNING_ACKNOWLEDGEMENT,
            source_is_base_map=True, output_dir=tmp_path,
        )
    with pytest.raises(TuningError, match="not the protected base map"):
        build_tune(
            source, xdf, change, recommendation=EVIDENCE,
            acknowledgement=TUNING_ACKNOWLEDGEMENT,
            source_is_base_map=False, output_dir=tmp_path,
        )


def test_preview_is_deterministic_and_writes_nothing(xdf, source, tmp_path):
    change = [{
        "kind": "table", "id": "fuel-main", "row": 0, "col": 1,
        "expected_raw": 20, "value": 2.54,
    }]
    before = set(tmp_path.rglob("*"))
    first = preview_tune(
        source, xdf, change, source_is_base_map=True
    )
    second = preview_tune(
        source, xdf, change, source_is_base_map=True
    )
    assert first == second
    assert first["changes"][0]["after"] == 2.5
    assert first["changes"][0]["quantized"] is True
    assert len(first["plan_sha256"]) == 64
    assert set(tmp_path.rglob("*")) == before


def test_build_refuses_when_reviewed_plan_changed(xdf, source, tmp_path):
    with pytest.raises(TuningError, match="reviewed tuning plan"):
        build_tune(
            source, xdf,
            [{"kind": "table", "id": "fuel-main", "row": 0, "col": 0,
              "expected_raw": 10, "value": 2.0}],
            recommendation=EVIDENCE,
            acknowledgement=TUNING_ACKNOWLEDGEMENT,
            source_is_base_map=True,
            expected_plan_sha256="0" * 64,
            output_dir=tmp_path / "outputs",
        )
    assert not (tmp_path / "outputs").exists()


def test_build_creates_a_new_provenance_carrying_image(xdf, source, tmp_path):
    original_path = Path(source.path)
    original_bytes = original_path.read_bytes()
    result = build_tune(
        source, xdf,
        [{"kind": "constant", "id": "rev-limit", "expected_raw": 340,
          "value": 9000}],
        recommendation=EVIDENCE,
        acknowledgement=TUNING_ACKNOWLEDGEMENT,
        source_is_base_map=True,
        output_dir=tmp_path / "outputs",
    )
    output = Path(result["path"])
    assert output.is_file() and output != original_path
    assert original_path.read_bytes() == original_bytes
    assert result["manifest"]["source"]["is_base_map"] is True
    assert result["manifest"]["recommendation"]["status"] == "traceable-not-endorsed"
    assert result["manifest"]["liability_acknowledged"] is True
    assert result["manifest"]["source"]["sha256"] == source.sha256
    sidecar = json.loads(Path(str(output) + ".json").read_text())
    assert sidecar["path"] == str(output)
    assert sidecar["meta"]["tuning_build"]["output_path"] == str(output)
    reopened = FirmwareImage.from_file(output)
    assert reopened.identity["Hardware"] == "IAW5AMHW610"
    assert reopened.meta["tuning_build"]["changes"][0]["after"] == 9000


class TestTuningApi:
    @pytest.fixture
    def api(self, tmp_path, monkeypatch, xdf):
        from guzzionboard import server
        from guzzionboard.workstation import Workstation

        monkeypatch.setattr(server, "available_xdfs", lambda directory=None: [xdf])
        monkeypatch.setattr(
            server, "build_tune",
            partial(build_tune, output_dir=tmp_path / "api-output"),
        )
        return server.Api(Workstation(session_dir=tmp_path / "sessions"))

    def test_map_catalog_advertises_the_advanced_gate(self, api):
        status, payload = api.get_maps({})
        assert status == 200
        assert payload["build"]["acknowledgement"] == TUNING_ACKNOWLEDGEMENT
        assert payload["build"]["requires_recommendation_evidence"] is True

    def test_build_endpoint_returns_named_diff(self, api, source):
        body = {
            "path": source.path,
            "accept_non_base_source": True,
            "xdf": "5AM_fixture.xdf",
            "changes": [{
                "kind": "table", "id": "fuel-main", "row": 0, "col": 1,
                "expected_raw": 20, "value": 2.5,
            }],
            "recommendation": EVIDENCE,
            "acknowledgement": TUNING_ACKNOWLEDGEMENT,
        }
        preview_status, preview = api.post_maps_preview(body)
        assert preview_status == 200
        assert preview["writes_file"] is False
        assert preview["diff"]["identical"] is False
        body["expected_plan_sha256"] = preview["plan_sha256"]
        status, payload = api.post_maps_build(body)
        assert status == 201
        assert Path(payload["path"]).is_file()
        assert payload["diff"]["identical"] is False
        assert payload["diff"]["tables"][0]["title"] == "Main fuel"
        assert payload["manifest"]["plan_sha256"] == preview["plan_sha256"]

    def test_render_hash_locks_bind_preview_and_build(self, api, source, xdf, tmp_path, monkeypatch):
        from guzzionboard import server

        body = {
            "path": source.path, "accept_non_base_source": True,
            "xdf": "5AM_fixture.xdf", "expected_source_sha256": source.sha256,
            "expected_xdf_sha256": xdf.file_sha256,
            "changes": [{"kind": "table", "id": "fuel-main", "row": 0,
                         "col": 1, "expected_raw": 20, "value": 2.5}],
            "recommendation": EVIDENCE, "acknowledgement": TUNING_ACKNOWLEDGEMENT,
        }
        status, preview = api.post_maps_preview(body)
        assert status == 200, preview
        body["expected_plan_sha256"] = preview["plan_sha256"]
        original = Path(source.path).read_bytes()
        changed = bytearray(original)
        changed[0x80] ^= 1  # outside the edited cell; its expected_raw still matches
        Path(source.path).write_bytes(changed)
        for endpoint in (api.post_maps_preview, api.post_maps_build):
            status, result = endpoint(body)
            assert status == 400 and "source image changed" in result["error"]
        assert not list((tmp_path / "api-output").glob("*.bin"))
        Path(source.path).write_bytes(original)
        xdf_path = Path(xdf.path)
        xdf_path.write_text(XDF_TEXT + "\n")  # semantically equivalent, different bytes
        changed_xdf = XdfFile.from_file(xdf_path)
        monkeypatch.setattr(server, "available_xdfs", lambda directory=None: [changed_xdf])
        for endpoint in (api.post_maps_preview, api.post_maps_build):
            status, result = endpoint(body)
            assert status == 400 and "XDF changed" in result["error"]
        assert not list((tmp_path / "api-output").glob("*.bin"))
        # Optional locks preserve the pre-existing API for independent callers.
        unlocked = {k: v for k, v in body.items()
                    if k not in ("expected_source_sha256", "expected_xdf_sha256", "expected_plan_sha256")}
        status, result = api.post_maps_preview(unlocked)
        assert status == 200, result

    def test_build_endpoint_refuses_a_mismatched_xdf(self, api, source, monkeypatch):
        # The source sidecar says 5AM. Once a bench ECU is selected the server
        # enforces that fitment even though a mismatched XDF remains renderable.
        api.ws.select(ecu="7sm", transport="simulator")
        status, payload = api.post_maps_build({
            "path": source.path, "accept_non_base_source": True,
            "xdf": "5AM_fixture.xdf",
            "changes": [{"kind": "table", "id": "fuel-main", "row": 0,
                         "col": 0, "expected_raw": 10, "value": 2.0}],
            "recommendation": EVIDENCE,
            "acknowledgement": TUNING_ACKNOWLEDGEMENT,
        })
        assert status == 400
        assert "mismatched definitions" in payload["error"]

    @pytest.mark.parametrize("make,model,year", [
        ("Honda", "CBR600RR", 2005), ("Suzuki", "SV650AK7", 2007),
        ("Kawasaki", "ER-6n", 2006), ("Triumph", "Daytona 675", 2012),
    ])
    def test_research_only_ecu_cannot_inherit_marelli_xdf(self, api, source, make, model, year):
        api.ws.select(make=make, model=model, year=year)
        status, result = api.post_maps_preview({
            "path": source.path, "xdf": "5AM_fixture.xdf",
            "changes": [{"kind": "table", "id": "fuel-main", "row": 0,
                         "col": 0, "expected_raw": 10, "value": 2.0}],
        })
        assert status == 400
        assert "no supported XDF fitment" in result["error"]

    def test_unknown_source_ecu_cannot_inherit_marelli_xdf(self, api, source):
        source.ecu_id = "unknown-controller"
        from guzzionboard.tuning import TuningError
        with pytest.raises(TuningError, match="source ECU family has no supported XDF"):
            api._check_build_fitment(api._load_xdf("5AM_fixture.xdf"), source)

    @pytest.mark.parametrize("source_id", ["unknown-controller", "honda_cbr600rr_2005", "7sm"])
    def test_selected_ecu_cannot_hide_incompatible_source(self, api, source, source_id):
        api.ws.select(ecu="5am")
        source.ecu_id = source_id
        from guzzionboard.tuning import TuningError
        with pytest.raises(TuningError, match="source ECU"):
            api._check_build_fitment(api._load_xdf("5AM_fixture.xdf"), source)


def test_overlapping_items_cannot_silently_overwrite_edits(xdf, source):
    # A constant can alias a table (including just one byte of a wider value).
    xdf.constants[0].embedded.address = 0x20
    with pytest.raises(XdfError, match="overlapping"):
        xdf.apply_changes(source, [
            {"kind": "table", "id": "fuel-main", "row": 0, "col": 1,
             "expected_raw": 20, "value": 3.0},
            {"kind": "constant", "id": "rev-limit", "expected_raw": 0x0a14,
             "value": 0x0a15 * 25},
        ])
    assert source.data[0x20:0x22] == bytes([10, 20])


def test_research_preview_supports_unrecognized_xdf_without_creating_files(tmp_path, monkeypatch, source):
    import hashlib

    from guzzionboard import server
    from guzzionboard.workstation import Workstation
    xdf_path = tmp_path / 'user_honda_definition.xdf'
    xdf_path.write_text(XDF_TEXT.replace('</XDFFORMAT>', '<XDFCHECKSUM><title>Unknown</title></XDFCHECKSUM></XDFFORMAT>'))
    xdf = XdfFile.from_file(xdf_path)
    monkeypatch.setattr(server, 'available_xdfs', lambda directory=None: [xdf])
    api = server.Api(Workstation(session_dir=tmp_path / 'sessions'))
    api.ws.select(make='Honda', model='CBR600RR', year=2005)
    body = {'path': source.path, 'xdf': xdf_path.name,
            'expected_source_sha256': source.sha256,
            'expected_xdf_sha256': hashlib.sha256(xdf_path.read_bytes()).hexdigest(),
            'changes': [{'kind': 'table', 'id': 'fuel-main', 'row': 0, 'col': 1,
                         'expected_raw': 20, 'value': 2.5}]}
    files_before = sorted(p.name for p in tmp_path.iterdir())
    status, report = api.post_maps_research_preview(body)
    assert status == 200
    assert report['research_only'] and not report['writes_file']
    assert report['declared_checksums'] == ['Unknown']
    assert report['changes'][0]['after_raw'] == 25
    assert not report['diff']['identical']
    assert 'No checksum was applied' in report['warning']
    assert sorted(p.name for p in tmp_path.iterdir()) == files_before
    status, _ = api.post_maps_preview(body)
    assert status == 400, 'research preview does not open the build route'
    for key in ('expected_source_sha256', 'expected_xdf_sha256'):
        status, report = api.post_maps_research_preview({**body, key: '0' * 64})
        assert status == 400 and 'SHA-256 changed' in report['error']
    status, report = api.post_maps_research_preview({**body, 'changes': [{**body['changes'][0], 'expected_raw': 1}]})
    assert status == 400 and 'source changed' in report['error']

@pytest.mark.parametrize('model', ['Ninja ZX-6R (636)', 'Ninja 650 / EX650', 'Z650'])
def test_2026_kawasaki_user_definition_research_preview_never_builds(tmp_path, monkeypatch, source, model):
    import hashlib

    from guzzionboard import server
    from guzzionboard.workstation import Workstation
    xdf_path = tmp_path / 'user_kawasaki_research.xdf'
    xdf_path.write_text(XDF_TEXT)
    xdf = XdfFile.from_file(xdf_path)
    monkeypatch.setattr(server, 'available_xdfs', lambda directory=None: [xdf])
    api = server.Api(Workstation(session_dir=tmp_path / 'sessions'))
    api.ws.select(make='Kawasaki', model=model, year=2026)
    body = {'path': source.path, 'xdf': xdf_path.name,
            'expected_source_sha256': source.sha256,
            'expected_xdf_sha256': hashlib.sha256(xdf_path.read_bytes()).hexdigest(),
            'changes': [{'kind': 'table', 'id': 'fuel-main', 'row': 0, 'col': 1,
                         'expected_raw': 20, 'value': 2.5}]}
    before = sorted(p.name for p in tmp_path.iterdir())
    status, report = api.post_maps_research_preview(body)
    assert status == 200 and report['research_only'] and not report['writes_file']
    assert report['changes'][0]['after_raw'] == 25 and not report['diff']['identical']
    assert sorted(p.name for p in tmp_path.iterdir()) == before
    status, _ = api.post_maps_preview(body)
    assert status == 400


class TestCustomBuildModesAndUnlockedEdits:
    """Custom operator/dyno/log builds without external URLs, plus flag/patch builds."""

    @pytest.mark.parametrize("mode", ["operator", "dyno", "afr-log"])
    def test_custom_modes_build_without_external_url(self, xdf, source, tmp_path, mode):
        plan = preview_tune(
            source, xdf,
            [{"kind": "table", "id": "fuel-main", "row": 0, "col": 0,
              "expected_raw": 10, "value": 2.0}],
            source_is_base_map=True,
        )
        result = build_tune(
            source, xdf,
            [{"kind": "table", "id": "fuel-main", "row": 0, "col": 0,
              "expected_raw": 10, "value": 2.0}],
            recommendation={
                "mode": mode,
                "title": f"{mode.upper()} session run #4",
                "rationale": "Measured steady-state wideband AFR 14.4 vs 13.2 target at 2000 RPM.",
            },
            acknowledgement=TUNING_ACKNOWLEDGEMENT,
            output_dir=tmp_path,
            source_is_base_map=True,
            expected_plan_sha256=plan["plan_sha256"],
        )
        assert result["manifest"]["recommendation"]["mode"] == mode
        assert result["manifest"]["recommendation"]["url"] == ""
        assert result["manifest"]["recommendation"]["status"] == f"{mode}-authored-not-endorsed"
        assert Path(result["path"]).exists()

    def test_custom_mode_still_validates_url_when_supplied_and_rejects_bad_mode(self, xdf, source, tmp_path):
        changes = [{"kind": "table", "id": "fuel-main", "row": 0, "col": 0,
                    "expected_raw": 10, "value": 2.0}]
        with pytest.raises(TuningError, match="http"):
            build_tune(
                source, xdf, changes,
                recommendation={
                    "mode": "dyno",
                    "title": "Dyno pull",
                    "url": "ftp://bad.example/file",
                    "rationale": "Measured steady-state wideband AFR on chassis dyno.",
                },
                acknowledgement=TUNING_ACKNOWLEDGEMENT,
                output_dir=tmp_path,
                source_is_base_map=True,
            )
        with pytest.raises(TuningError, match="mode"):
            build_tune(
                source, xdf, changes,
                recommendation={
                    "mode": "invented",
                    "title": "Invented mode",
                    "rationale": "Measured steady-state wideband AFR on chassis dyno.",
                },
                acknowledgement=TUNING_ACKNOWLEDGEMENT,
                output_dir=tmp_path,
                source_is_base_map=True,
            )

    def test_server_exposes_custom_modes_and_builds_flag_and_patch_changes(self, tmp_path, monkeypatch, source):
        from guzzionboard import server
        from guzzionboard.workstation import Workstation

        rich_xdf = tmp_path / "5AM_fixture.xdf"
        rich_xdf.write_text(
            XDF_TEXT.replace(
                "</XDFFORMAT>",
                """
                <XDFFLAG uniqueid="0xF01">
                  <title>Lambda closed loop switch</title>
                  <EMBEDDEDDATA mmedaddress="0x38" mmedelementsizebits="8" />
                  <mask>0x04</mask>
                </XDFFLAG>
                <XDFPATCH uniqueid="0xP01">
                  <title>Immobiliser bypass patch</title>
                  <XDFPATCHENTRY name="hook" address="0x40" datasize="2" patchdata="9090" basedata="0000" />
                </XDFPATCH>
                </XDFFORMAT>""",
            )
        )
        parsed = XdfFile.from_file(rich_xdf)
        monkeypatch.setattr(server, "available_xdfs", lambda directory=None: [parsed])
        monkeypatch.setattr(
            server, "build_tune",
            partial(build_tune, output_dir=tmp_path / "api-output"),
        )
        api = server.Api(Workstation(session_dir=tmp_path / "sessions"))
        api.ws.select(ecu="5am")

        status, maps_info = api.get_maps({})
        assert status == 200
        assert set(maps_info["build"]["custom_modes"]) == {"operator", "dyno", "afr-log"}

        changes = [
            {"kind": "flag", "id": "0xF01", "expected_raw": 0, "value": True},
            {"kind": "patch", "id": "0xP01", "expected_hex": ["0000"], "value": True},
        ]
        status, preview = api.post_maps_preview({
            "path": source.path, "xdf": rich_xdf.name, "changes": changes,
        })
        assert status == 200, preview
        status, built = api.post_maps_build({
            "path": source.path,
            "xdf": rich_xdf.name,
            "changes": changes,
            "accept_non_base_source": True,
            "expected_plan_sha256": preview["plan_sha256"],
            "acknowledgement": TUNING_ACKNOWLEDGEMENT,
            "recommendation": {
                "mode": "operator",
                "title": "Bench closed-loop & patch test",
                "rationale": "Disable narrowband closed loop for steady-state wideband sweep.",
            },
        })
        assert status == 201, built
        out_img = FirmwareImage.from_file(built["path"])
        assert out_img.data[0x38] == 0x04
        assert out_img.data[0x40:0x42] == b"\x90\x90"


def test_the_plan_says_when_a_definition_labels_a_checksum_it_cannot_compute(
        xdf, source):
    """'No checksum declared' was true of the regions and wrong about the file.

    The fixture declares none, so the sentence stays as it was. What changed is
    that the plan now carries the declarations, so a reader can tell "the file
    says nothing" from "the file says where, and we still cannot compute it".
    """
    from guzzionboard.tuning import checksum_caveat

    plan = preview_tune(
        source, xdf,
        [{"kind": "table", "id": "fuel-main", "row": 0, "col": 1,
          "expected_raw": 20, "value": 2.54}],
        source_is_base_map=True,
    )
    assert plan["checksum_declarations"] == []
    assert any(warning.startswith("No XDF calibration checksum was declared")
               for warning in plan["warnings"])

    labelled = [{
        "kind": "constant", "title": "8F F 9A Complete BIN checksum",
        "address": 0x8FF9A, "size_bits": 16, "description": "",
        "is_complement": False, "complement_of": None,
    }, {
        "kind": "constant", "title": "8F F 9A Complete BIN checksum complement",
        "address": 0x8FF9C, "size_bits": 16, "description": "",
        "is_complement": True, "complement_of": "8F F 9A Complete BIN checksum",
    }]
    caveat = checksum_caveat(labelled)
    assert "0x8FF9A" in caveat
    assert "16-bit" in caveat
    assert "unverified" in caveat
    # The complement is not a second record to recompute.
    assert "0x8FF9C" not in caveat
    assert "No XDF calibration checksum was declared" not in caveat
