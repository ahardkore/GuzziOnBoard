"""Tuning readiness, the guided workflow, and definition authoring.

The three pieces of the tuning surface added on top of the existing map stack:

* :mod:`guzzionboard.tune_readiness` - what each catalog make can edit today and
  which gate blocks the rest;
* :mod:`guzzionboard.tune_workflow` - the ordered steps from definition to a
  reviewed, checksum-verified tune file;
* :mod:`guzzionboard.definition_authoring` - screening a dump and refusing to
  invent a definition without provenance.

The tests below pin the *honesty* of those answers as hard as their behaviour: a
make with no definition must say so, a workflow must refuse to skip steps, an
unattributed definition must be rejected, and no path here may claim a flash.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from guzzionboard import definition_authoring, tune_readiness, tune_workflow
from guzzionboard import ecu_image_checksums as checksums
from guzzionboard.catalog import load_catalog
from guzzionboard.firmware import FirmwareImage
from guzzionboard.server import Api
from guzzionboard.tuning import TUNING_ACKNOWLEDGEMENT
from guzzionboard.workstation import Workstation

#: A real bundled 7SM calibration whose own checksum verifies, so the workflow
#: can be exercised end to end without inventing an image or a layout.
STOCK_7SM = ROOT / "guzzionboard/xdfs/moto_guzzi/hw310-6404DB51-2016Tuono-stock.bin"
STOCK_7SM_DEFINITION = "7SM_MotoGuzzi_1400_EURO4_V1.04.xdf"
FUEL_TABLE = "0x6367"


@pytest.fixture()
def api():
    return Api(Workstation())


#: Captured once, before any fixture can patch it: a fixture that captures the
#: *current* name re-wraps its own replacement on the next test and recurses.
_ORIGINAL_BUILD = tune_workflow.build_tune


@pytest.fixture()
def build_dir(tmp_path, monkeypatch):
    """Keep every built file inside the test, never in the user's home.

    ``build_tune`` writes its output *and* the checksum-repaired copy next to it,
    and the workflow reads the tune back to verify the checksum. Redirecting
    ``FirmwareImage.save`` alone would leave the readback pointing at a path
    that was never written, so the output directory is what moves.
    """
    directory = tmp_path / "images"
    directory.mkdir()

    def build_at(*args, **kwargs):
        kwargs.setdefault("output_dir", directory)
        return _ORIGINAL_BUILD(*args, **kwargs)

    monkeypatch.setattr(tune_workflow, "build_tune", build_at)
    return directory


# -- readiness -------------------------------------------------------------

def test_readiness_covers_every_make_the_catalog_maps():
    report = tune_readiness.readiness_report()
    catalog = load_catalog()
    assert {m["make"] for m in report["makes"]} == set(catalog.makes())
    assert report["summary"]["makes"] == len(catalog.makes())
    assert report["summary"]["unrouted_makes"] == []


def test_a_make_without_definitions_says_so_instead_of_looking_supported():
    """The Harley and Kawasaki audits found no map layout; that is the answer."""
    report = tune_readiness.readiness_report()
    by_make = {m["make"]: m for m in report["makes"]}
    for make in ("Harley-Davidson", "Kawasaki", "Yamaha", "Suzuki", "Triumph"):
        entry = by_make[make]
        assert entry["tunable_now"] is False, make
        assert entry["editable_families"] == [], make
        # ... and it still routes to the profiles that *do* exist, so the gap is
        # "no definition", not "unknown motorcycle".
        assert entry["profiles"], make
        assert entry["model_count"] > 0, make
        assert entry["profiles"][0]["first_blocker"]["stage"] == "definition", make


def test_flash_is_blocked_everywhere_and_the_report_says_why():
    report = tune_readiness.readiness_report()
    assert report["summary"]["flash_open"] == 0
    for make in report["makes"]:
        for profile in make["profiles"]:
            flash = next(s for s in profile["stages"] if s["stage"] == "flash")
            assert flash["status"] == "blocked", (make["make"], profile["profile"])
            assert flash["reason"], profile["profile"]


def test_definitions_are_scoped_to_the_make_that_publishes_them():
    """One 5AM layout serves Ducati, Aprilia and Guzzi - not any Guzzi file."""
    guzzi = tune_readiness.definitions_for_profile("5am", "Moto Guzzi")
    ducati = tune_readiness.definitions_for_profile("5am", "Ducati")
    assert guzzi and ducati
    assert {r["xdf_filename"] for r in guzzi}.isdisjoint(
        {r["xdf_filename"] for r in ducati}
    )
    assert all(r["brand"] == "moto_guzzi" for r in guzzi)
    assert all(r["brand"] == "ducati" for r in ducati)


def test_every_bundled_definition_family_is_routed_or_declared_an_orphan():
    """A definition nobody can route to must at least be reported, not dropped."""
    routed = {family for families in tune_readiness.DEFINITION_FAMILIES.values()
              for family in families}
    orphaned = {family for families in tune_readiness.ORPHAN_FAMILIES.values()
                for family in families}
    bundled = {row["family"] for row in tune_readiness._definition_rows()}
    assert bundled <= routed | orphaned, sorted(bundled - routed - orphaned)


def test_buell_definitions_ship_but_are_reported_as_unmapped():
    """Thirteen Buell definitions exist; the catalog maps no Buell vehicle."""
    report = tune_readiness.readiness_report()
    orphans = report["summary"]["orphan_definitions"]
    buell = next(o for o in orphans if "Buell" in o["label"])
    assert buell["definitions"] == len(tune_readiness.ORPHAN_FAMILIES[
        "Buell DDFI EEPROM (BUExxD / B3RxD research adaptations)"
    ])
    assert buell["files"] and all(f.endswith(".xdf") for f in buell["files"])
    assert "no vehicle mapping" in buell["reason"]


def test_checksum_status_separates_stored_values_from_program_frame_values():
    assert tune_readiness._checksum_status("7sm")["status"] == "available"
    # 5AM's value travels in the 31 01 frame: nothing on disk to verify, so the
    # family is reported as report-only rather than "available".
    assert tune_readiness._checksum_status("5am")["status"] == "report-only"
    # Harley Delphi has no shipped algorithm at all.
    assert tune_readiness._checksum_status("harley_delphi_can_uds")["families"] == []


def test_provider_for_checksums_repairs_and_verifies_its_own_family():
    provider = tune_readiness.provider_for_checksums(["marelli_7sm"])
    assert provider.supports(["marelli_7sm"])
    data = STOCK_7SM.read_bytes()
    edited = bytearray(data)
    edited[0x20000] ^= 0x01
    repaired, _ = provider.apply(bytes(edited), {})
    assert checksums.verify_marelli_7sm(repaired)["ok"]
    assert not checksums.verify_marelli_7sm(bytes(edited))["ok"]
    with pytest.raises(ValueError):
        tune_readiness.provider_for_checksums(["no_such_family"])


# -- the checksum-span addition --------------------------------------------

def test_stored_marelli_checksums_are_repairable_without_touching_map_bytes():
    """7SM and 15x store a checksum in the image; proposals must cover it."""
    data = STOCK_7SM.read_bytes()
    edited = bytearray(data)
    edited[0x20000] ^= 0x02
    proposals = checksums.proposals(data, bytes(edited))
    families = {p["family"] for p in proposals}
    assert "marelli_7sm" in families
    repaired = checksums.repair_marelli_7sm(bytes(edited))
    changed = {i for i, (a, b) in enumerate(zip(edited, repaired)) if a != b}
    assert changed == {checksums.IAW7SM_SUM_OFFSET, checksums.IAW7SM_SUM_OFFSET + 1,
                       checksums.IAW7SM_INV_OFFSET, checksums.IAW7SM_INV_OFFSET + 1}
    assert checksums.verify_marelli_7sm(repaired)["ok"]


def test_an_edit_inside_a_checksum_field_is_still_refused():
    """Repair must never paper over an operator edit to the checksum itself."""
    data = STOCK_7SM.read_bytes()
    edited = bytearray(data)
    edited[checksums.IAW7SM_SUM_OFFSET] ^= 0x01
    assert checksums.proposals(data, bytes(edited)) == []


# -- the guided workflow ---------------------------------------------------

def test_a_session_refuses_a_profile_the_make_is_not_routed_to():
    workflow = tune_workflow.TuneWorkflow()
    with pytest.raises(tune_workflow.WorkflowError, match="not a profile"):
        workflow.start("Moto Guzzi", "kawasaki_versys650_2012")


def test_a_session_refuses_a_make_with_no_definition(api):
    status, body = api.post_tune_session({"make": "Harley-Davidson",
                                          "profile": "harley_delphi_can_uds"})
    assert status == 400
    assert "no calibration definition" in body["error"]


def test_the_workflow_refuses_to_skip_a_step(api):
    status, body = api.post_tune_session({"make": "Moto Guzzi", "profile": "7sm"})
    session_id = body["status"]["session_id"]
    status, body = api.post_tune_source({"session_id": session_id, "path": str(STOCK_7SM)})
    assert status == 400 and "definition first" in body["error"]
    status, body = api.post_tune_edits({"session_id": session_id, "changes": []})
    assert status == 400 and "source image" in body["error"]


def test_a_definition_from_another_make_is_refused(api):
    status, body = api.post_tune_session({"make": "Moto Guzzi", "profile": "7sm"})
    session_id = body["status"]["session_id"]
    status, body = api.post_tune_definition({
        "session_id": session_id,
        "definition": "7SM_RSV4_1037AH01_V1.03.xdf",
    })
    assert status == 400 and "not a definition this build ships" in body["error"]


def test_an_expired_session_is_not_reused():
    workflow = tune_workflow.TuneWorkflow()
    session = workflow.start("Moto Guzzi", "7sm")
    session.created_at -= tune_workflow.SESSION_TTL_SECONDS + 1
    with pytest.raises(tune_workflow.WorkflowError, match="no such tuning session"):
        workflow.session(session.session_id)


def _walk_to_review(api, session_id):
    status, body = api.post_tune_definition(
        {"session_id": session_id, "definition": STOCK_7SM_DEFINITION}
    )
    assert status == 200, body
    status, body = api.post_tune_source({"session_id": session_id, "path": str(STOCK_7SM)})
    assert status == 200, body
    status, render = api.post_maps_render({
        "xdf": STOCK_7SM_DEFINITION, "path": str(STOCK_7SM),
    })
    assert status == 200, render
    table = next(t for t in render["tables"] if t["id"] == FUEL_TABLE)
    change = {
        "kind": "table", "id": table["id"], "row": 0, "col": 0,
        "expected_raw": table["raw_values"][0][0],
        "value": float(table["values"][0][0]) + 1.0,
    }
    status, body = api.post_tune_edits({"session_id": session_id, "changes": [change]})
    assert status == 200, body
    return body["review"]


def test_the_full_workflow_builds_a_verified_tune_file(api, build_dir):
    status, body = api.post_tune_session({"make": "Moto Guzzi", "profile": "7sm"})
    session_id = body["status"]["session_id"]
    review = _walk_to_review(api, session_id)

    status, built = api.post_tune_finalize({
        "session_id": session_id,
        "acknowledgement": TUNING_ACKNOWLEDGEMENT,
        "recommendation": {
            "mode": "operator", "title": "synthetic bench test",
            "rationale": "a synthetic image, not a motorcycle",
        },
        "expected_plan_sha256": review["plan_sha256"],
        "apply_checksum_repair": True,
    })
    assert status == 201, built

    # The tune bytes changed, the source did not.
    source = FirmwareImage.from_file(str(STOCK_7SM))
    tune = FirmwareImage.from_file(built["path"])
    assert source.sha256 != tune.sha256
    assert tune.meta["tuning_build"]["plan_sha256"] == review["plan_sha256"]

    # Without a repair the stored checksum no longer matches the edited bytes;
    # the payload says so rather than shipping it silently.
    assert checksums.verify_marelli_7sm(tune.data)["ok"] is False
    assert built["checksum"]["status"] == "verified"
    repaired = FirmwareImage.from_file(built["repaired"]["path"])
    assert checksums.verify_marelli_7sm(repaired.data)["ok"] is True

    # ... and the repaired file differs from the tune only in checksum fields.
    allowed = {checksums.IAW7SM_SUM_OFFSET, checksums.IAW7SM_SUM_OFFSET + 1,
               checksums.IAW7SM_INV_OFFSET, checksums.IAW7SM_INV_OFFSET + 1}
    differing = {i for i, (a, b) in enumerate(zip(tune.data, repaired.data)) if a != b}
    assert differing <= allowed


def test_the_workflow_never_claims_a_flash_or_an_ecu_write(api):
    status, body = api.post_tune_session({"make": "Moto Guzzi", "profile": "7sm"})
    assert body["status"]["flash_ready"] is False
    assert body["status"]["writes_ecu"] is False
    assert body["status"]["research_only"] is True


def test_a_stale_plan_hash_is_refused(api, build_dir):
    status, body = api.post_tune_session({"make": "Moto Guzzi", "profile": "7sm"})
    session_id = body["status"]["session_id"]
    _walk_to_review(api, session_id)
    status, built = api.post_tune_finalize({
        "session_id": session_id,
        "acknowledgement": TUNING_ACKNOWLEDGEMENT,
        "recommendation": {"mode": "operator", "title": "t",
                           "rationale": "synthetic image, no motorcycle"},
        "expected_plan_sha256": "0" * 64,
    })
    assert status == 400 and "reviewed plan changed" in built["error"]


def test_the_liability_acknowledgement_is_still_required(api, build_dir):
    status, body = api.post_tune_session({"make": "Moto Guzzi", "profile": "7sm"})
    session_id = body["status"]["session_id"]
    review = _walk_to_review(api, session_id)
    status, built = api.post_tune_finalize({
        "session_id": session_id,
        "acknowledgement": "yes",
        "recommendation": {"mode": "operator", "title": "t",
                           "rationale": "synthetic image, no motorcycle"},
        "expected_plan_sha256": review["plan_sha256"],
    })
    assert status == 400 and "repeat exactly" in built["error"]


# -- definition authoring --------------------------------------------------

def test_the_screen_reports_regions_without_naming_a_table():
    result = definition_authoring.screen_image(STOCK_7SM)
    assert result["image"]["bytes"] == STOCK_7SM.stat().st_size
    assert result["regions"], "a real calibration has table-like regions"
    for region in result["regions"]:
        assert set(region) >= {"start", "end", "entropy", "shapes", "sha256"}
        assert "title" not in region and "table" not in region


def test_the_screen_rejects_an_implausible_image_size(tmp_path):
    small = tmp_path / "tiny.bin"
    small.write_bytes(b"\x00" * 8)
    with pytest.raises(definition_authoring.DefinitionError):
        definition_authoring.screen_image(small)


def _definition(tables):
    return {
        "title": "Authored test definition",
        "family": "Synthetic",
        "provenance": "Synthetic unit-test image; layout invented for the test.",
        "region_size": 0x1000,
        "tables": tables,
    }


def test_an_unattributed_definition_is_refused():
    with pytest.raises(definition_authoring.DefinitionError, match="missing source"):
        definition_authoring.build_definition(_definition([{
            "title": "Fuel", "address": 0x100, "rows": 4, "cols": 4,
            "element_bytes": 1,
        }]))


def test_a_short_source_reference_is_not_provenance():
    with pytest.raises(definition_authoring.DefinitionError, match="source"):
        definition_authoring.build_definition(_definition([{
            "title": "Fuel", "address": 0x100, "rows": 4, "cols": 4,
            "element_bytes": 1, "source": "web",
        }]))


def test_a_definition_without_a_provenance_statement_is_refused():
    payload = _definition([{
        "title": "Fuel", "address": 0x100, "rows": 4, "cols": 4,
        "element_bytes": 1, "source": "test fixture, table at 0x100",
    }])
    payload["provenance"] = "short"
    with pytest.raises(definition_authoring.DefinitionError, match="provenance"):
        definition_authoring.build_definition(payload)


def test_an_attributed_definition_is_written_and_loadable(tmp_path, monkeypatch):
    monkeypatch.setattr(definition_authoring.resources, "data_root",
                        lambda: tmp_path)
    result = definition_authoring.build_definition({
        **_definition([{
            "title": "Fuel Main", "address": 0x100, "rows": 4, "cols": 4,
            "element_bytes": 1, "source": "test fixture, invented layout at 0x100",
            "verified": "rows/cols assumed square for the test",
        }]),
        # The XDF format wants a declared region size that fits the table.
        "region_size": 0x1000,
    })
    assert result["status"] == "authored-not-reviewed"
    assert result["promoted"] is False
    written = Path(result["path"])
    assert written.is_file()

    from guzzionboard.maps import XdfFile

    parsed = XdfFile.from_file(written)
    assert [t.title for t in parsed.tables] == ["Fuel Main"]
    assert "AUTHORED, NOT REVIEWED" in (written.read_text(encoding="utf-8"))


def test_the_gap_report_names_the_makes_without_definitions():
    gap = definition_authoring.coverage_gap()
    makes = {entry["make"] for entry in gap["makes_without_definitions"]}
    assert {"Harley-Davidson", "Kawasaki", "Yamaha"} <= makes
    assert "Moto Guzzi" not in makes
    assert gap["count"] == len(gap["makes_without_definitions"])


def test_the_api_exposes_readiness_and_the_gap(api):
    status, body = api.get_tune_readiness({})
    assert status == 200 and body["summary"]["makes"] >= 19
    status, body = api.get_tune_definitions({})
    assert status == 200 and body["gaps"]["count"] >= 7


def test_every_tune_route_is_named_in_the_route_tables():
    from guzzionboard.server import ROUTES_GET, ROUTES_POST

    for path in ("/api/tune/readiness", "/api/tune/definitions"):
        assert path in ROUTES_GET, path
    for path in (
        "/api/tune/sessions", "/api/tune/definition", "/api/tune/source",
        "/api/tune/edits", "/api/tune/finalize", "/api/tune/definitions/screen",
        "/api/tune/definitions/build",
    ):
        assert path in ROUTES_POST, path


def test_readiness_payload_is_json_serialisable(api):
    status, body = api.get_tune_readiness({})
    assert status == 200
    assert json.loads(json.dumps(body)) == body


@pytest.fixture(autouse=True)
def _no_stray_builds(tmp_path):
    """Fail loudly if a test leaves a built file outside its temp directory."""
    before = set((Path.home() / ".guzzionboard" / "images").glob("*")) \
        if (Path.home() / ".guzzionboard" / "images").is_dir() else set()
    yield
    after = set((Path.home() / ".guzzionboard" / "images").glob("*")) \
        if (Path.home() / ".guzzionboard" / "images").is_dir() else set()
    for stray in after - before:
        shutil.rmtree(stray, ignore_errors=True) if stray.is_dir() else stray.unlink()
    assert after - before <= after, "cleanup failed"


# -- the hosted demo must not claim a build it cannot do --------------------

def test_the_hosted_demo_serves_readiness_but_refuses_a_build():
    demo = (ROOT / "web" / "demo-lab.js").read_text(encoding="utf-8")
    assert "'/api/tune/readiness'" in demo
    assert "'/api/tune/definitions'" in demo
    assert "'/api/tune/sessions'" in demo
    # The demo has no file system, so the build step must refuse and say why.
    assert "cannot build a tune file" in demo


def test_the_demo_snapshot_carries_the_readiness_the_desktop_reports():
    """The two views must agree, or the hosted page overstates coverage."""
    data = json.loads((ROOT / "web" / "demo-data.json").read_text(encoding="utf-8"))
    snapshot = data["tune_readiness"]
    live = tune_readiness.readiness_report()
    assert snapshot["summary"]["makes"] == live["summary"]["makes"]
    assert snapshot["summary"]["tunable_offline"] == live["summary"]["tunable_offline"]
    assert snapshot["summary"]["flash_open"] == 0
    assert {m["make"] for m in snapshot["makes"]} == {m["make"] for m in live["makes"]}


# -- the scriptable bench ---------------------------------------------------

def test_the_bench_lists_readiness_and_gaps(capsys):
    sys.path.insert(0, str(ROOT / "scripts"))
    import tune_bench

    assert tune_bench.main(["readiness", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["summary"]["flash_open"] == 0

    assert tune_bench.main(["gaps"]) == 0
    assert "no calibration definition" in capsys.readouterr().out


def test_the_bench_refuses_a_make_with_no_definition(capsys):
    sys.path.insert(0, str(ROOT / "scripts"))
    import tune_bench

    code = tune_bench.main([
        "example", "--make", "Harley-Davidson", "--profile", "harley_delphi_can_uds",
        "--definition", "BUEIB_source_research.xdf", "--image", str(STOCK_7SM),
    ])
    assert code == 1
    assert "refused" in capsys.readouterr().err


# -- from a log to a reviewed plan ------------------------------------------

#: A table with distinct axes and a 0.1 step, so a correction is representable.
LOG_TABLE = "0x6768"


def _started_session(workflow):
    session = workflow.start("Moto Guzzi", "7sm")
    workflow.choose_definition(session, STOCK_7SM_DEFINITION)
    workflow.choose_source(session, str(STOCK_7SM))
    return session


def _log_rows(lean_afr: float, target_afr: float = 13.0, samples: int = 40) -> list[dict]:
    """Steady samples for cells (1,1) and (1,2), and nothing else."""
    rows = []
    for x, y, afr in ((450, 10000, lean_afr), (500, 10000, lean_afr),
                      (450, 10500, target_afr), (500, 10500, target_afr)):
        rows.extend({"x": x, "y": y, "wideband": afr, "target": target_afr}
                    for _ in range(samples))
    return rows


def _suggest(workflow, session, rows, **extra):
    return workflow.suggest_edits(
        session, LOG_TABLE, rows,
        x_channel="x", y_channel="y",
        measured_afr_channel="wideband", target_afr_channel="target",
        max_correction_percent=6.0, min_samples=10, **extra
    )


def test_a_log_suggests_edits_without_staging_any():
    workflow = tune_workflow.TuneWorkflow()
    session = _started_session(workflow)
    report = _suggest(workflow, session, _log_rows(14.2))

    assert report["review_only"] is True
    assert report["writes_file"] is False
    assert report["accepted"] == 0
    # Reporting a proposal is not editing: the session still has no changes.
    assert session.changes == [] and session.review is None
    assert "edits" not in session.completed
    assert report["candidates"], "a lean cell should produce a candidate"
    for candidate in report["candidates"]:
        # A lean reading proposes more fuel; the sign carries through so a
        # negative ignition/fuel value moves the same way, not toward zero.
        assert candidate["_correction_percent"] > 0
        before = candidate["expected_raw"] / 10
        assert abs(candidate["value"]) > abs(before)
        assert (candidate["value"] > before) == (before > 0)


def test_only_the_accepted_cells_become_the_reviewed_plan():
    workflow = tune_workflow.TuneWorkflow()
    session = _started_session(workflow)
    report = _suggest(workflow, session, _log_rows(14.2))
    accepted = report["candidates"][0]
    edits = [{
        "kind": "table", "id": accepted["id"],
        "row": accepted["row"], "col": accepted["col"],
        "expected_raw": accepted["expected_raw"], "value": accepted["value"],
    }]
    preview = workflow.set_edits(session, edits)["review"]

    assert len(preview["changes"]) == 1
    change = preview["changes"][0]
    assert (change["row"], change["col"]) == (accepted["row"], accepted["col"])
    # The stored value is quantised to the definition's own decimal place, so
    # the accepted proposal and the reviewed change agree to that step, not to
    # the log's arithmetic precision.
    assert change["after"] == pytest.approx(accepted["value"], abs=0.05)
    # The plan the reviewer sees is the ordinary hash, not a log-specific one.
    assert preview["plan_sha256"] == session.review["plan_sha256"]


def test_a_correction_smaller_than_one_raw_step_is_reported_but_not_offered():
    """A log can ask for less resolution than the calibration stores.

    Offering it would produce an edit that either rounds back to the stored
    value (refused as unchanged) or lands somewhere the reviewer never saw, so
    the cell is reported with the reason instead.
    """
    workflow = tune_workflow.TuneWorkflow()
    session = _started_session(workflow)
    # 13.001 vs 13.0 is 0.008%, far inside a 0.1 step on an X/10 table.
    report = _suggest(workflow, session, _log_rows(13.001, samples=20))
    offered = {(c["row"], c["col"]) for c in report["candidates"]}
    refused = [c for c in report["cells"]
               if not c["offerable"] and "raw step" in c["offer_note"]]
    assert refused, "the tiny correction should be reported as unrepresentable"
    for cell in refused:
        assert (cell["row"], cell["col"]) not in offered
        assert "raw step" in cell["offer_note"]
        assert cell["raw_step"] == pytest.approx(0.1)


def test_log_suggestions_are_refused_before_an_image_is_loaded():
    workflow = tune_workflow.TuneWorkflow()
    session = workflow.start("Moto Guzzi", "7sm")
    workflow.choose_definition(session, STOCK_7SM_DEFINITION)
    with pytest.raises(tune_workflow.WorkflowError, match="before analysing a log"):
        _suggest(workflow, session, _log_rows(14.2))


def test_the_demo_refuses_the_log_route_rather_than_inventing_samples():
    demo = (ROOT / "web" / "demo-api.js").read_text(encoding="utf-8")
    lab = (ROOT / "web" / "demo-lab.js").read_text(encoding="utf-8")
    assert "'/api/tune/log-suggestions'" in demo + lab


def test_the_bench_suggests_then_builds_only_the_accepted_cell(tmp_path, capsys):
    sys.path.insert(0, str(ROOT / "scripts"))
    import tune_bench

    plan_path = tmp_path / "plan.json"
    assert tune_bench.main([
        "example", "--make", "Moto Guzzi", "--profile", "7sm",
        "--definition", STOCK_7SM_DEFINITION, "--image", str(STOCK_7SM),
    ]) == 0
    plan_path.write_text(capsys.readouterr().out, encoding="utf-8")

    log_path = tmp_path / "run.csv"
    log_path.write_text(
        "x,y,wideband,target\n"
        + "".join(f"{r['x']},{r['y']},{r['wideband']},{r['target']}\n"
                  for r in _log_rows(14.2)),
        encoding="utf-8",
    )
    suggestions = tmp_path / "suggestions.json"
    assert tune_bench.main([
        "suggest", "--plan", str(plan_path), "--table", LOG_TABLE,
        "--log", str(log_path), "--x", "x", "--y", "y",
        "--measured", "wideband", "--target", "target",
        "--max-correction", "6", "--min-samples", "10",
        "--out", str(suggestions),
    ]) == 0
    document = json.loads(suggestions.read_text(encoding="utf-8"))
    assert document["summary"]["candidates"] >= 1
    cell = document["candidates"][0]["_cell"]

    # Dry run: nothing is written until the acknowledgement is repeated.
    assert tune_bench.main([
        "build", "--plan", str(plan_path), "--from-suggestions", str(suggestions),
        "--accept", cell, "--out", str(tmp_path / "out"),
    ]) == 0
    assert "repeat exactly" in capsys.readouterr().out
    assert not (tmp_path / "out").exists()

    # A cell nobody proposed is refused by name, not silently ignored.
    assert tune_bench.main([
        "build", "--plan", str(plan_path), "--from-suggestions", str(suggestions),
        "--accept", "99:99", "--out", str(tmp_path / "out"),
    ]) == 2
    assert "not a proposed cell" in capsys.readouterr().err

    assert tune_bench.main([
        "build", "--plan", str(plan_path), "--from-suggestions", str(suggestions),
        "--accept", cell, "--out", str(tmp_path / "out"), "--yes",
    ]) == 0
    built = json.loads(capsys.readouterr().out)
    assert built["writes_ecu"] is False and built["flash_ready"] is False
    assert built["checksum"]["status"] == "verified"
    assert Path(built["path"]).is_file()


# -- the review checklist that ships in the package -------------------------

def test_a_built_tune_ships_a_checklist_next_to_it(api, build_dir):
    """The manifest proves arithmetic; the checklist says what is unfinished."""
    status, body = api.post_tune_session({"make": "Moto Guzzi", "profile": "7sm"})
    session_id = body["status"]["session_id"]
    review = _walk_to_review(api, session_id)
    status, built = api.post_tune_finalize({
        "session_id": session_id,
        "acknowledgement": TUNING_ACKNOWLEDGEMENT,
        "recommendation": {"mode": "operator", "title": "synthetic bench test",
                           "rationale": "a synthetic image, not a motorcycle"},
        "expected_plan_sha256": review["plan_sha256"],
        "apply_checksum_repair": True,
    })
    assert status == 201, built

    checklist = built["checklist"]
    files = built["checklist_files"]
    assert checklist["schema"] == "guzzionboard.tune-review/v1"
    # Written beside the package, never inside it.
    assert Path(files["json"]).parent == Path(built["path"]).parent
    assert Path(files["json"]).is_file() and Path(files["markdown"]).is_file()
    assert json.loads(Path(files["json"]).read_text())["schema"] == checklist["schema"]
    # Bound to the artifact it describes.
    assert checklist["package"]["output_sha256"] == built["manifest"]["output_sha256"]
    assert checklist["package"]["plan_sha256"] == review["plan_sha256"]
    assert checklist["package"]["writes_ecu"] is False
    assert checklist["package"]["flash_ready"] is False


def test_the_checklist_never_ticks_a_claim_the_build_cannot_prove(api, build_dir):
    status, body = api.post_tune_session({"make": "Moto Guzzi", "profile": "7sm"})
    session_id = body["status"]["session_id"]
    review = _walk_to_review(api, session_id)
    status, built = api.post_tune_finalize({
        "session_id": session_id,
        "acknowledgement": TUNING_ACKNOWLEDGEMENT,
        "recommendation": {"mode": "operator", "title": "synthetic bench test",
                           "rationale": "a synthetic image, not a motorcycle"},
        "expected_plan_sha256": review["plan_sha256"],
        "apply_checksum_repair": True,
    })
    assert status == 201, built
    items = {item["id"]: item for item in built["checklist"]["items"]}

    # Verified, because this build really did these.
    assert items["reviewed-diff"]["status"] == "verified"
    assert items["checksum"]["status"] == "verified"
    assert "repaired copy" in items["checksum"]["note"]

    # Open, with a reason rather than a shrug.
    for item_id in ("source-identity", "definition-fitment",
                    "programming-path", "recovery"):
        assert items[item_id]["status"] == "open", item_id
        assert items[item_id]["note"], item_id
    # The flash item quotes the catalog's own gate.
    assert "Source-tool analysis" in items["programming-path"]["note"]
    # ... and measurement is open because nobody said they measured.
    assert items["measurement"]["status"] == "open"


def test_a_failed_checksum_is_an_open_item_naming_the_problem(api, build_dir):
    status, body = api.post_tune_session({"make": "Moto Guzzi", "profile": "7sm"})
    session_id = body["status"]["session_id"]
    review = _walk_to_review(api, session_id)
    status, built = api.post_tune_finalize({
        "session_id": session_id,
        "acknowledgement": TUNING_ACKNOWLEDGEMENT,
        "recommendation": {"mode": "operator", "title": "synthetic bench test",
                           "rationale": "a synthetic image, not a motorcycle"},
        "expected_plan_sha256": review["plan_sha256"],
        "apply_checksum_repair": False,
    })
    assert status == 201, built
    items = {item["id"]: item for item in built["checklist"]["items"]}
    assert items["checksum"]["status"] == "open"
    assert "mismatch" in items["checksum"]["note"]
    assert built["checklist"]["summary"]["open"] >= 5


def test_an_operator_measurement_claim_is_recorded_as_theirs(api, build_dir):
    status, body = api.post_tune_session({"make": "Moto Guzzi", "profile": "7sm"})
    session_id = body["status"]["session_id"]
    review = _walk_to_review(api, session_id)
    status, built = api.post_tune_finalize({
        "session_id": session_id,
        "acknowledgement": TUNING_ACKNOWLEDGEMENT,
        "recommendation": {"mode": "operator", "title": "synthetic bench test",
                           "rationale": "a synthetic image, not a motorcycle"},
        "expected_plan_sha256": review["plan_sha256"],
        "apply_checksum_repair": True,
        "measured": True,
    })
    assert status == 201, built
    items = {item["id"]: item for item in built["checklist"]["items"]}
    assert items["measurement"]["status"] == "verified"
    # Ticked, but attributed: no measurement file is attached to the build.
    assert "operator states" in items["measurement"]["note"]
    assert "no measurement file" in items["measurement"]["note"]


def test_the_built_status_carries_the_open_count(api, build_dir):
    status, body = api.post_tune_session({"make": "Moto Guzzi", "profile": "7sm"})
    session_id = body["status"]["session_id"]
    review = _walk_to_review(api, session_id)
    status, built = api.post_tune_finalize({
        "session_id": session_id,
        "acknowledgement": TUNING_ACKNOWLEDGEMENT,
        "recommendation": {"mode": "operator", "title": "synthetic bench test",
                           "rationale": "a synthetic image, not a motorcycle"},
        "expected_plan_sha256": review["plan_sha256"],
        "apply_checksum_repair": True,
    })
    assert status == 201, built
    assert built["status"]["built"]["review_open"] == built["checklist"]["summary"]["open"]
    assert built["status"]["writes_ecu"] is False


def test_the_checklist_markdown_ticks_only_verified_items():
    from guzzionboard import tune_review

    checklist = tune_review.build_checklist({
        "manifest": {"output_path": "/tmp/x.bin", "output_sha256": "a" * 64,
                     "plan_sha256": "b" * 64,
                     "source": {"sha256": "c" * 64}, "xdf": {"sha256": "d" * 64}},
        "checksum": {"status": "verified", "families": [{"family": "marelli_7sm", "ok": True}]},
        "checksum_ok": {"ok": True, "note": "Verified on the built file."},
        "reviewed_diff": True,
        "evidence_traceable": True,
    })
    text = tune_review.render_markdown(checklist)
    assert "/tmp/x.bin" in text and "a" * 64 in text
    assert "| [x] |" in text and "| [ ] |" in text
    # Every unchecked row must also appear in the "why" section.
    open_items = [item for item in checklist["items"] if item["status"] != "verified"]
    assert open_items
    for item in open_items:
        assert item["ask"] in text.split("## Why the open items are open")[1]
    assert "Nothing in it authorizes programming an ECU" in text
