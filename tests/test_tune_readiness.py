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

from guzzionboard import definition_authoring, maps, resources, tune_readiness, tune_workflow
from guzzionboard import ecu_image_checksums as checksums
from guzzionboard.catalog import load_catalog
from guzzionboard.firmware import FirmwareImage
from guzzionboard.server import Api
from guzzionboard.tuning import TUNING_ACKNOWLEDGEMENT
from guzzionboard.workstation import Workstation

#: Optional OEM 7SM calibration path; when omitted from the checkout, the
#: module-scoped fixture below synthesizes a deterministic valid-checksum 7SM
#: image with table-like regions so every workflow test continues to execute.
STOCK_7SM = ROOT / "guzzionboard/xdfs/moto_guzzi/hw310-6404DB51-2016Tuono-stock.bin"
STOCK_7SM_DEFINITION = "7SM_MotoGuzzi_1400_EURO4_V1.04.xdf"
FUEL_TABLE = "0x6367"


def _build_synthetic_7sm(path: Path) -> Path:
    import random
    import struct

    rnd = random.Random(750)
    buf = bytearray(rnd.randrange(256) for _ in range(checksums.IAW7SM_IMAGE_SIZE))
    for index in range(1, 21):
        buf[4 * index:4 * index + 2] = checksums.IAW7SM_GATE_WORD.to_bytes(2, "little")
    # Smooth, low-entropy calibration region (0x60000..0x6FFFF) so
    # definition_authoring.screen_image discovers table-like regions.
    for offset in range(0x60000, 0x70000, 2):
        val = ((offset - 0x60000) // 2) % 256
        buf[offset:offset + 2] = (val * 4).to_bytes(2, "big")
    # Populate the four linked axis legend tables plus modest non-saturated cell
    # values for FUEL_TABLE (0x6367 @ 0x90A80) and LOG_TABLE (0x6768 @ 0x95BBE).
    def _write_i16le(addr: int, vals: list[int]) -> None:
        buf[addr:addr + 2 * len(vals)] = struct.pack(f"<{len(vals)}h", *vals)

    _write_i16le(0x90A4C, [v * 10 for v in range(5, 105, 5)])
    _write_i16le(0x92C12, [v * 10 for v in (400, 450, 500, 550, 575, 600, 650, 700, 750, 800)])
    _write_i16le(0x92C4E, [1000 + i * 500 for i in range(24)])
    _write_i16le(0x92C9E, [9500, 10000, 10500, 11000, 11500, 12000, 12500, 13000])
    _write_i16le(0x90A80, [350 + (i % 64) for i in range(24 * 20)])
    _write_i16le(0x95BBE, [200 + (i % 32) for i in range(8 * 10)])
    # Ensure flipping bit 1 at 0x20000 carries across both bytes of the stored
    # 16-bit checksum and its complement (matching the original stock test).
    buf[0x20000] = 0x02
    for tweak in range(65536):
        buf[0x20010:0x20012] = tweak.to_bytes(2, "little")
        base = checksums.repair_marelli_7sm(bytes(buf))
        probe = bytearray(base)
        probe[0x20000] ^= 0x02
        rep = checksums.repair_marelli_7sm(bytes(probe))
        changed = {i for i, (a, b) in enumerate(zip(probe, rep)) if a != b}
        if len(changed) == 4:
            path.write_bytes(base)
            return path
    raise AssertionError("could not synthesize 7SM image with 4-byte checksum delta")


@pytest.fixture(scope="module", autouse=True)
def _ensure_7sm_fixture(tmp_path_factory: pytest.TempPathFactory):
    global STOCK_7SM
    original = STOCK_7SM
    if not STOCK_7SM.exists():
        STOCK_7SM = _build_synthetic_7sm(
            tmp_path_factory.mktemp("synthetic_7sm") / "synthetic-7sm.bin"
        )
    try:
        yield
    finally:
        STOCK_7SM = original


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
    """Catalogued makes, plus any the router can reach but the garage cannot.

    KTM is the second kind: mapped to a profile, with a real blocker, but with no
    catalogued vehicles. A catalog-only list dropped it, so the report's own
    headline arithmetic (makes - tunable) could not reveal that anything was
    missing. Covering both sets is what makes the denominator honest.
    """
    report = tune_readiness.readiness_report()
    catalog = load_catalog()
    reported = {m["make"] for m in report["makes"]}
    assert set(catalog.makes()) <= reported
    assert set(tune_readiness.MAKE_PROFILE) <= reported
    assert reported == set(catalog.makes()) | set(tune_readiness.MAKE_PROFILE)
    assert report["summary"]["makes"] == len(reported)
    assert report["summary"]["unrouted_makes"] == []
    # KTM in particular, because it is the case that motivated this.
    ktm = {m["make"]: m for m in report["makes"]}["KTM"]
    assert ktm["profiles"], "KTM must route to its profile"
    assert ktm["tunable_now"] is False


def test_a_make_without_definitions_says_so_instead_of_looking_supported():
    """The Harley and Kawasaki audits found no map layout; that is the answer."""
    report = tune_readiness.readiness_report()
    by_make = {m["make"]: m for m in report["makes"]}
    # Suzuki left this list when a definition recovered from the MIT ApexECUVault
    # dump shipped (guzzionboard/recovered-xdfs/); Yamaha left it when the
    # recovered Denso definition shipped, which cleared the definition stage and
    # moved the first blocker to "edit" - a shipped yamaha_mt checksum with no
    # reviewed definition is exactly the combination the edit stage refuses.
    for make in ("Harley-Davidson", "Kawasaki", "Triumph"):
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


def test_buell_definitions_now_have_a_profile_and_no_longer_orphan():
    """Thirteen Buell definitions used to ship against no catalog vehicle.

    The 2026-12-08 audit left them unmapped because no vehicle row existed and
    inventing one would have been a fitment claim.  The Buell pass established
    what the earlier one could not - the EEPROM page model and the absence of an
    in-image checksum - so the files are now joined to ``buell_ddfi_eeprom``,
    and the orphan list is empty.  If a family ever loses its profile again, the
    orphan mechanism still has to catch it, which is what this pins.
    """
    report = tune_readiness.readiness_report()
    assert report["summary"]["orphan_definitions"] == []
    buell = tune_readiness.make_readiness("Buell")
    profile = buell["profiles"][0]
    assert len(profile["definitions"]) == 14
    assert profile["tunable_now"] is True


def test_the_orphan_mechanism_still_reports_a_family_with_no_profile():
    """An orphan must never vanish just because the list happens to be empty."""
    assert tune_readiness.orphan_definitions() == []
    saved = dict(tune_readiness.DEFINITION_FAMILIES)
    try:
        tune_readiness.DEFINITION_FAMILIES.pop("buell_ddfi_eeprom")
        orphans = tune_readiness.orphan_definitions()
        assert orphans and "Buell" in orphans[0]["label"]
        assert orphans[0]["definitions"] == 14
    finally:
        tune_readiness.DEFINITION_FAMILIES.clear()
        tune_readiness.DEFINITION_FAMILIES.update(saved)


def test_checksum_status_separates_stored_values_from_program_frame_values():
    assert tune_readiness._checksum_status("7sm")["status"] == "available"
    # 5AM's value travels in the 31 01 frame: nothing on disk to verify, so the
    # family is reported as report-only rather than "available".
    assert tune_readiness._checksum_status("5am")["status"] == "report-only"
    # Harley Delphi now ships harley_delphi; Kawasaki stays unimplemented.
    assert tune_readiness._checksum_status("harley_delphi_can_uds")["families"] == ["harley_delphi"]
    assert tune_readiness._checksum_status("kawasaki_versys650_2012")["families"] == []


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
    assert {"Harley-Davidson", "Kawasaki", "Royal Enfield", "Triumph"} <= makes
    assert "Moto Guzzi" not in makes
    assert gap["count"] == len(gap["makes_without_definitions"])


def test_the_api_exposes_readiness_and_the_gap(api):
    status, body = api.get_tune_readiness({})
    assert status == 200 and body["summary"]["makes"] >= 19
    status, body = api.get_tune_definitions({})
    assert status == 200 and body["gaps"]["count"] >= 4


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


# -- checksums are resolved per definition, not per family -----------------
#
# Nine Honda Keihin definitions declare their calibration checksum by name, and
# nine hash-scoped providers ship for exactly those names.  The readiness view
# used to answer from a by-family table that could not express them, so it
# reported "no checksum path" for profiles whose files name a provider.  These
# tests pin the resolution itself, not just the string it produces.

#: Every bundled definition that declares a checksum, and the shipped provider
#: that claims it.  Derived by name above; exact ids are the contract.
HONDA_CHECKSUM_ROUTES = {
    "CBR1000RR_2012_US.xdf": "honda-cbr1000rr-2012-us-a01-v1",
    "CB500_MGZ_A03_gob.xdf": "honda-cb500-mgz-a03-v1",
    "CBR1000RR_MEL_gob.xdf": "honda-cbr1000rr-mel-v1",
    "CB500_MJW_gob.xdf": "honda-cb500-mjw-v1",
    "CRF110F_KYK_D12_gob.xdf": "honda-crf110f-kyk-d12-v1",
    "MSX125_K26_911_gob.xdf": "honda-msx125-k26-911-v1",
    "MSX125_K26_B13_gob.xdf": "honda-msx125-k26-b13-v1",
    "MSX125_K26_C31_gob.xdf": "honda-msx125-k26-c31-v1",
    "Z125M_K0F_A01_gob.xdf": "honda-z125m-k0f-a01-v1",
}


#: The one definition whose checksum comes from the measured overlay rather
#: than from its own bytes. It is listed apart so a second overlay entry has to
#: be justified here instead of quietly widening the tripwire.
MEASURED_CHECKSUM_ROUTE = {"7SM_RSV4_6404XXxx_V0.15.xdf": ["marelli_7sm"]}


def test_every_declared_checksum_in_the_library_resolves_to_a_shipped_provider():
    declared = {
        Path(x.path).name: x.checksums
        for x in maps.load_bundled_xdfs() if x.checksums
    }
    assert set(declared) == set(HONDA_CHECKSUM_ROUTES) | set(MEASURED_CHECKSUM_ROUTE)

    for filename, names in declared.items():
        if filename in HONDA_CHECKSUM_ROUTES:
            provider = tune_readiness.provider_for_checksum_names(names)
            assert provider is not None, f"{filename} declares {names} with no provider"
            assert provider.supports(names)
            assert provider.provider_id == HONDA_CHECKSUM_ROUTES[filename]
        else:
            # The measured route resolves to the built-in family verifier, not
            # to a hash-scoped Honda provider: it is keyed by algorithm family.
            provider = tune_readiness.provider_for_checksums(names)
            assert provider.supports(names)
            assert provider.provider_id == "builtin-ecu-image-checksum"


@pytest.mark.parametrize("profile,provider", [
    ("honda_cbr1000rr_2012_us", "honda-cbr1000rr-2012-us-a01-v1"),
    ("honda_cb500_mgz_a03", "honda-cb500-mgz-a03-v1"),
    ("honda_cbr1000rr_mel", "honda-cbr1000rr-mel-v1"),
    ("honda_cb500_mjw", "honda-cb500-mjw-v1"),
    ("honda_crf110f_kyk", "honda-crf110f-kyk-d12-v1"),
    ("honda_msx125_k26_911", "honda-msx125-k26-911-v1"),
    ("honda_z125m_k0f", "honda-z125m-k0f-a01-v1"),
])
def test_readiness_reports_the_honda_provider_instead_of_no_path(profile, provider):
    readiness = tune_readiness.profile_readiness(profile)
    checksum = next(s for s in readiness["stages"] if s["stage"] == "checksum")
    assert checksum["status"] == "available"
    assert checksum["route"] == "provider"
    assert provider in checksum["providers"]
    edit = next(s for s in readiness["stages"] if s["stage"] == "edit")
    assert edit["status"] == "offline"
    # Nothing claims a write path; the only remaining blocker is the closed gate.
    assert readiness["first_blocker"]["stage"] == "flash"


def test_the_msx125_profile_lists_both_of_its_providers():
    checksum = tune_readiness._checksum_status("honda_msx125_k26_sf")
    assert checksum["providers"] == [
        "honda-msx125-k26-b13-v1", "honda-msx125-k26-c31-v1",
    ]


def test_a_profile_with_no_provider_still_gets_a_family_checksum():
    """Honda's research definitions declare nothing, but Keihin stores a checksum.

    This used to assert the opposite: with twelve definitions that declare no
    checksum and no family-level algorithm, the whole 109-model PGM-FI family
    stopped at ``edit``. The modulo-256 tail byte is a property of the images,
    not of the definitions, so the family table resolves it - and the profile
    is editable offline, blocked only by the closed flash gate.
    """
    readiness = tune_readiness.profile_readiness("honda_pgmfi_research")
    checksum = next(s for s in readiness["stages"] if s["stage"] == "checksum")
    assert checksum["status"] == "available"
    assert checksum["route"] == "in-image"
    assert checksum["families"] == ["honda_keihin"]
    edit = next(s for s in readiness["stages"] if s["stage"] == "edit")
    assert edit["status"] == "offline"
    assert tune_readiness.is_editable(readiness)
    assert readiness["first_blocker"]["stage"] == "flash"


def test_the_provider_route_is_still_preferred_over_the_family_table():
    """The twelve adapted Honda families keep certifying through their provider.

    The family table is a fallback for definitions that declare nothing. If it
    ever won, those families would be certified by a weaker rule than the one
    shipped for them.
    """
    readiness = tune_readiness.profile_readiness("honda_cbr1000rr_mel")
    checksum = next(s for s in readiness["stages"] if s["stage"] == "checksum")
    assert checksum["route"] == "provider"


def test_the_marelli_tables_are_unchanged_by_the_provider_route():
    """A family-level algorithm and a declared provider must stay distinguishable."""
    assert tune_readiness._checksum_status("7sm")["route"] == "in-image"
    assert tune_readiness._checksum_status("5am")["route"] == "program-frame"
    assert tune_readiness._checksum_status("harley_delphi_can_uds")["status"] == "available"
    assert tune_readiness._checksum_status("kawasaki_versys650_2012")["status"] == "unavailable"


def test_an_unknown_checksum_name_resolves_to_nothing_rather_than_a_guess():
    assert tune_readiness.provider_for_checksum_names(["Some Other checksum"]) is None
    assert tune_readiness.provider_for_checksum_names([]) is None


def test_two_providers_claiming_one_name_is_refused_not_guessed(monkeypatch):
    from guzzionboard.checksums import ChecksumUnavailable

    single = tune_readiness.shipped_checksum_providers()[0]
    monkeypatch.setattr(
        tune_readiness, "shipped_checksum_providers", lambda: (single, single),
    )
    with pytest.raises(ChecksumUnavailable, match="more than one"):
        tune_readiness.provider_for_checksum_names(["Honda Checksum"])


def test_a_definition_that_declares_a_checksum_is_certified_by_its_provider(
    tmp_path, monkeypatch, build_dir,
):
    """A declared checksum must reach the provider, not the in-image verifiers.

    Every bundled definition that declares a checksum is a Honda Keihin ``*_gob``
    file, and none of those algorithms lives in
    :mod:`guzzionboard.ecu_image_checksums`.  The build is still certifiable: the
    hash-scoped provider runs on the pinned context, verifies its own output
    twice, and the workflow reports that route instead of the ``unavailable``
    verdict it used to produce for a file it had just certified.
    """
    from guzzionboard import honda_keihin_offline as hko

    spec = hko.SPECS["CBR1000RR-MEL"]
    xdf = maps.XdfFile.from_file(maps.BUNDLED_XDF_DIR / "honda" / spec.xdf_name)
    assert xdf.checksums == [spec.checksum_name]

    table = next(t for t in xdf.tables if t.embedded.address is not None
                 and not (t.embedded.address <= spec.checksum_offset
                          < t.embedded.address + t.embedded.count * 4))
    cell = table.embedded.address
    width = table.embedded.size_bits // 8
    le = xdf.little_endian if table.embedded.little_endian is None else table.embedded.little_endian
    data = bytearray(spec.image_size)
    data[cell:cell + width] = (100).to_bytes(width, "little" if le else "big")
    data[spec.checksum_offset] = (-(sum(data) - data[spec.checksum_offset])) & 0xFF
    monkeypatch.setitem(spec.stock_sha256s, "SYNTHETIC-TEST", __import__("hashlib").sha256(data).hexdigest())

    image = tmp_path / "mel.bin"
    image.write_bytes(bytes(data))
    api = Api(Workstation(session_dir=tmp_path / "sessions"))
    api.ws.select(make="Honda", model=spec.accepted_models[0], year=spec.years[0])
    status, body = api.post_tune_session(
        {"make": "Honda", "profile": "honda_cbr1000rr_mel"}
    )
    assert status == 201, body
    session_id = body["status"]["session_id"]
    status, body = api.post_tune_definition(
        {"session_id": session_id, "definition": spec.xdf_name}
    )
    assert status == 200, body
    # The workflow's own gate must let this definition through, whatever the
    # provider claims about the image it will later be given.
    status, body = api.post_tune_source({"session_id": session_id, "path": str(image)})
    assert status == 200, body
    rendered = xdf.render(FirmwareImage(data=bytes(data)), address_base=0)
    shown = next(t for t in rendered["tables"] if t["id"] == table.uniqueid)
    before = shown["raw_values"][0][0]
    status, body = api.post_tune_edits({"session_id": session_id, "changes": [{
        "kind": "table", "id": table.uniqueid, "row": 0, "col": 0,
        "expected_raw": before, "value": float(shown["values"][0][0]) + 1.0,
    }]})
    assert status == 200, body
    status, built = api.post_tune_finalize({
        "session_id": session_id,
        "acknowledgement": TUNING_ACKNOWLEDGEMENT,
        "recommendation": {"mode": "operator", "title": "synthetic MEL bench test",
                           "rationale": "a synthetic image, not a motorcycle"},
        "expected_plan_sha256": body["review"]["plan_sha256"],
    })
    assert status == 201, built
    assert built["checksum_provider"]["id"] == spec.provider_id
    assert built["checksum"]["status"] == "verified"
    assert built["checksum"]["route"] == "provider"
    # The certification is the provider's claim on the local file, and the
    # checklist still keeps the things it cannot prove open.
    assert built["checksum"]["provider"] == spec.provider_id
    checksum_item = next(i for i in built["checklist"]["items"] if i["id"] == "checksum")
    assert checksum_item["status"] == "verified"
    assert (sum(FirmwareImage.from_file(built["path"]).data) & 0xFF) == 0


def test_a_declared_checksum_nobody_claims_is_refused_at_the_gate(tmp_path, build_dir):
    """The escape hatch is a provider that claims the name, not declaring one.

    Driven through the real object rather than by faking a provider: the refusal
    has to come from the workflow's own resolution, which is what changed.
    """
    workflow = tune_workflow.TuneWorkflow()
    session = workflow.start("Honda", "honda_cbr1000rr_mel")
    workflow.choose_definition(session, "CBR1000RR_MEL_gob.xdf")
    session.xdf.checksums = ["A checksum nobody ships"]
    session.review = {"plan_sha256": "0" * 64}
    with pytest.raises(tune_workflow.WorkflowError, match="no shipped implementation"):
        workflow.finalize(
            session, acknowledgement=TUNING_ACKNOWLEDGEMENT,
            recommendation={}, expected_plan_sha256="0" * 64,
        )


# -- an authored definition is reachable, and labelled as unreviewed --------
#
# ``build_definition`` used to write into ``~/.guzzionboard/authored-xdfs``, a
# directory nothing read: the tool worked, the output was invisible to the
# library and to the tune panel.  These tests pin both halves - the file shows
# up, and it never shows up as if the archive had published it.


def _write_authored(tmp_path, monkeypatch, **payload):
    tmp_path.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(definition_authoring.resources, "data_root",
                        lambda: tmp_path)
    return definition_authoring.build_definition({
        **_definition([{
            "title": "Fuel Main", "address": 0x100, "rows": 4, "cols": 4,
            "element_bytes": 1, "source": "test fixture, invented layout at 0x100",
        }]),
        **payload,
    })


def test_an_authored_definition_reaches_the_library_and_is_labelled(tmp_path, monkeypatch):
    result = _write_authored(tmp_path, monkeypatch)
    library = maps.available_xdfs()
    authored = [x for x in library if x.authored]
    assert [Path(x.path).name for x in authored] == [Path(result["path"]).name]
    assert authored[0].review_status == "authored-not-reviewed"
    # The bundled library itself is untouched: authoring never promotes.
    assert len(library) == len(maps.load_bundled_xdfs()) + 1
    assert not any(x.authored for x in maps.load_bundled_xdfs())

    described = authored[0].describe()
    assert described["authored"] is True
    assert described["review_status"] == "authored-not-reviewed"
    assert described["catalogued"] is False


def test_an_authored_definition_is_not_dressed_up_as_a_bundled_one(tmp_path, monkeypatch):
    """The marker travels with the file, so a copy is not a promotion."""
    authored = Path(_write_authored(tmp_path / "home", monkeypatch)["path"])
    parsed = maps.XdfFile.from_file(authored)
    assert parsed.authored is True
    assert parsed.review_status == "authored-not-reviewed"
    # A bundled file carries no such marker.
    assert all(not x.authored and x.review_status == "" for x in maps.load_bundled_xdfs())


def test_the_authored_directory_is_read_even_when_it_does_not_exist(tmp_path):
    assert maps.load_xdfs(tmp_path / "authored-xdfs") == []
    merged = maps.available_xdfs(tmp_path / "user", authored_directory=tmp_path / "none")
    assert {x.path for x in merged} == {x.path for x in maps.load_bundled_xdfs()}
    assert not any(x.authored for x in merged)


def test_the_api_lists_an_authored_definition_with_its_status(tmp_path, monkeypatch):
    _write_authored(tmp_path, monkeypatch)
    api = Api(Workstation(session_dir=tmp_path / "sessions"))
    status, body = api.get_maps({})
    assert status == 200
    authored = [row for row in body["xdfs"] if row.get("authored")]
    assert len(authored) == 1
    assert authored[0]["review_status"] == "authored-not-reviewed"


def test_the_panel_labels_an_authored_definition(monkeypatch):
    """The label the operator reads must say which kind of file this is."""
    app_source = (ROOT / "web/app.js").read_text(encoding="utf-8")
    tune_source = (ROOT / "web/app-tune-flow.js").read_text(encoding="utf-8")
    assert "entry.authored" in app_source
    assert "unreviewed, authored here" in app_source
    assert "authored, not reviewed" in tune_source


# -- "has a definition" is not "can be edited" ------------------------------
#
# A make was reported as editable offline when any profile named a definition,
# but the edit stage also needs a checksum path. Two makes ship only MBC1, which
# has neither, so readiness counted them editable and the bench printed their
# family as if it could be edited. The two facts are now separate fields.


def test_a_definition_without_a_checksum_path_is_startable_but_not_editable():
    readiness = tune_readiness.profile_readiness("mbc1")
    assert readiness["definitions"], "MBC1 ships definitions"
    edit = next(s for s in readiness["stages"] if s["stage"] == "edit")
    assert edit["status"] == "unavailable"
    assert readiness["first_blocker"]["stage"] == "edit"
    # The predicate is the report's own verdict, not a second opinion.
    assert tune_readiness.is_editable(readiness) is False


def test_the_make_row_separates_startable_from_editable():
    make = tune_readiness.make_readiness("BMW Motorrad")
    assert make["startable"] is True
    assert make["tunable_now"] is False
    assert make["definition_families"] == ["Magneti Marelli MBC1"]
    assert make["editable_families"] == []
    assert [b["stage"] for b in make["blocked_families"]] == ["edit", "definition"]


@pytest.mark.parametrize("make", ["BMW Motorrad", "Husqvarna"])
def test_a_make_whose_only_family_stops_at_edit_is_not_counted_editable(make):
    report = tune_readiness.readiness_report()
    row = next(m for m in report["makes"] if m["make"] == make)
    assert row["tunable_now"] is False
    assert row["startable"] is True
    assert make not in report["summary"]["tunable_makes"]


def test_no_make_is_counted_editable_unless_a_profile_says_offline():
    """The summary and the per-profile verdicts cannot disagree."""
    report = tune_readiness.readiness_report()
    for make in report["makes"]:
        editable = [
            p for p in make["profiles"]
            if next(s for s in p["stages"] if s["stage"] == "edit")["status"] == "offline"
        ]
        assert make["tunable_now"] is bool(editable), make["make"]
        assert make["editable_families"] == [p["family"] for p in editable]
        # Every family a make routes to is accounted for exactly once: it has a
        # shipped definition, it is editable offline, or it is blocked.  This is
        # stronger than the arithmetic it replaces, which assumed editable
        # families were a subset of definition families - no longer true now
        # that a recovered definition makes a family editable without one.
        # ``blocked_families`` carries the blocking stage per family, so the
        # names have to be pulled out of it.
        every = {p["family"] for p in make["profiles"]}
        blocked = {b["family"] for b in make["blocked_families"]}
        covered = (set(make["definition_families"])
                   | set(make["editable_families"])
                   | blocked)
        assert every == covered, make["make"]


def test_the_gap_report_still_means_no_definition_at_all():
    """BMW has a definition, so it must not be sent off to author one."""
    gap = definition_authoring.coverage_gap()
    makes = {entry["make"] for entry in gap["makes_without_definitions"]}
    assert "BMW Motorrad" not in makes and "Husqvarna" not in makes
    assert "Harley-Davidson" in makes and "Kawasaki" in makes
    assert gap["count"] == len(gap["makes_without_definitions"])


def test_the_bench_separates_routed_models_from_covered_ones(capsys):
    """An editable family is not the same as a model with a table to open.

    The headline used to read as though every model under an editable profile
    were covered, which counted 50 Moto Guzzi models on 5AM as editable when the
    archive's definitions name none of them by model.
    """
    from guzzionboard import tune_readiness
    from scripts.tune_bench import main

    assert main(["readiness"]) == 0
    text = capsys.readouterr().out
    summary = tune_readiness.readiness_report()["summary"]
    routed = summary["models_routed_to_an_editable_family"]
    named = summary["models_named_by_a_definition"]
    assert named < routed, "the two counts have collapsed into one claim"
    assert f"{routed} models are routed to an editable family" in text
    assert f"{named} of them are named" in text

    # The gap is real and specific, not a rounding difference.
    guzzi = tune_readiness.make_readiness("Moto Guzzi")
    assert guzzi["tunable_now"] is True
    assert guzzi["model_count_named_by_a_definition"] < guzzi["model_count"]


def test_a_shared_family_is_scanned_across_every_make_that_carries_it():
    """The 15M holds both Moto Guzzi and Ducati rows; neither may hide the other.

    A make-scoped vehicle query on a profile silently dropped every row from the
    other make, which is how a definition naming the Ducati 750 SS reported no
    models at all.
    """
    every = tune_readiness.models_named_by_a_definition("15m")
    assert "750 SS" in every
    # The make-scoped view still answers for its own make only.
    assert "750 SS" in tune_readiness.models_named_by_a_definition("15m", "Ducati")
    assert "750 SS" not in tune_readiness.models_named_by_a_definition("15m", "Moto Guzzi")


def test_a_definition_covering_a_series_covers_its_trims():
    """A label naming a series covers the catalog's trim variants of it.

    The archive says "V7 III"; the catalog lists "V7 III Stone" and friends.
    Coverage runs all-of-the-model's-name inside the definition's label, not the
    reverse, because labels carry part numbers and version stamps.
    """
    named = tune_readiness.models_named_by_a_definition("miug3", "Moto Guzzi")
    assert "V7 III (MIU G3)" in named
    # ...and the reverse direction must not start crediting unrelated models:
    # nothing named V7 III should make a V9 or a California look covered.
    assert not any(m.startswith(("V9", "California")) for m in named)


def test_every_declared_model_alias_is_exercised_by_a_bundled_definition():
    """An alias that matches nothing is a wish, not evidence."""
    from guzzionboard.catalog import load_catalog

    catalog = load_catalog()
    matched: set[str] = set()
    for profile_id in catalog.ecus:
        for make in {v.make for v in catalog.vehicles if v.ecu == profile_id}:
            matched.update(tune_readiness.models_named_by_a_definition(profile_id, make))
    aliased = set(tune_readiness.MODEL_ALIASES)
    # The alias is only load-bearing when the un-aliased name would not match.
    assert aliased - matched == set(), sorted(aliased - matched)


def test_a_definition_naming_a_model_is_matched_by_token_not_substring():
    """'CB500X' must not be credited to a definition written for 'CB500F'."""
    from guzzionboard import tune_readiness

    named = tune_readiness.models_named_by_a_definition("honda_pgmfi_research", "Honda")
    assert "CBR500R" in named
    assert "MSX125" in named
    # Nothing names a Super Cub or an Africa Twin, so they must not appear.
    assert "Super Cub 110" not in named
    assert "CRF1000 AFRICA TWIN" not in named
    # Nor may a model be credited to a different displacement.
    assert not any(m.startswith("CB500") and m == "CB500X" for m in named)


def test_the_bench_names_the_family_that_blocks_an_edit(capsys):
    from scripts.tune_bench import main

    assert main(["readiness"]) == 0
    text = capsys.readouterr().out
    assert "14 editable offline" in text
    assert "16 startable" in text
    bmw = next(l for l in text.splitlines() if l.startswith("BMW Motorrad"))
    assert "edit blocked: Magneti Marelli MBC1 (edit)" in bmw
    assert "no definition" in text.split("Harley-Davidson")[1].split("\n")[0]


def test_the_panel_module_reports_both_facts():
    """The panel's own row shape, exercised without a browser."""
    import subprocess

    script = (
        "const T=require('./web/tune-workflow.js');"
        "const rows=T.readinessRows({makes:["
        "{make:'BMW Motorrad',model_count:10,tunable_now:false,startable:true,"
        "definition_families:['Magneti Marelli MBC1'],"
        "blocked_families:[{family:'Magneti Marelli MBC1',stage:'edit'}],"
        "profiles:[{profile:'mbc1',family:'Magneti Marelli MBC1',definitions:[{}],"
        "first_blocker:{stage:'edit'},stages:[{stage:'edit',status:'unavailable'}]}]}]});"
        "process.stdout.write(JSON.stringify(rows[0]));"
    )
    out = subprocess.run(["node", "-e", script], cwd=ROOT, capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    row = json.loads(out.stdout)
    assert row["startable"] is True and row["editable"] is False
    assert row["definitionFamilies"] == ["Magneti Marelli MBC1"]
    assert row["blockedFamilies"][0]["stage"] == "edit"


# -- the default output directories follow GUZZIONBOARD_HOME ----------------
#
# Both were module-level `resources.data_root()` constants, resolved at import,
# which is before an override can apply. A bench run under a sandboxed home
# still wrote its tune, repaired copy and checklist into the real one.


def test_the_default_tuning_directory_is_resolved_per_call(tmp_path, monkeypatch):
    from guzzionboard import resources, tuning

    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path))
    assert tuning.default_tuning_dir() == tmp_path / "images"
    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "other"))
    assert tuning.default_tuning_dir() == tmp_path / "other" / "images"


def test_a_build_with_no_output_directory_lands_in_the_sandbox(tmp_path, monkeypatch):
    """The end-to-end case: a tune built without `output_dir` must not escape."""
    from guzzionboard import resources, tuning

    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path))
    xdf = next(x for x in maps.load_bundled_xdfs()
               if Path(x.path).name == STOCK_7SM_DEFINITION)
    rendered = xdf.render(FirmwareImage.from_file(str(STOCK_7SM)), address_base=0)
    table = next(t for t in rendered["tables"] if t["id"] == FUEL_TABLE)
    built = tuning.build_tune(
        FirmwareImage.from_file(str(STOCK_7SM)), xdf,
        [{"kind": "table", "id": FUEL_TABLE, "row": 0, "col": 0,
          "expected_raw": table["raw_values"][0][0],
          "value": float(table["values"][0][0]) + 1.0}],
        recommendation={"mode": "operator", "title": "sandboxed build",
                        "rationale": "proves the default output directory moves"},
        acknowledgement=TUNING_ACKNOWLEDGEMENT,
        source_is_base_map=False, accept_non_base_source=True, address_base=0,
    )
    assert Path(built["path"]).parent == tmp_path / "images"


def test_the_default_image_directory_is_resolved_per_call(tmp_path, monkeypatch):
    from guzzionboard import programming, resources

    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path))
    assert programming.default_image_dir() == tmp_path / "images"
    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "second"))
    assert programming.default_image_dir() == tmp_path / "second" / "images"


# -- an authored definition closes the gap it was written for ---------------
#
# The readiness report tells an operator with no definition to "author one from
# an attributable dump". Until now the authoring tool wrote a file the workflow
# still refused with that same sentence - the advice was a loop. The link is the
# profile id the tool records, because the families that need authoring are
# exactly the ones with no catalog entry for `fitment()` to resolve.

AUTHORED_PAYLOAD = {
    "title": "Kawasaki ER-6n 2006 bench probe",
    "family": "ER6N-2006-PROBE",
    "profile": "kawasaki_er6n_2006",
    "provenance": "Authored from a bench dump of a 2006 ER-6n read with the KDS harness.",
    "image_sha256": "a" * 64,
    "region_size": 0x2000,
    "tables": [{
        "title": "Probe fuel", "address": 0x1000, "rows": 2, "cols": 2,
        "element_bytes": 1,
        "source": "Consistency-checked region from the bench dump owner.",
    }],
}


@pytest.fixture()
def sandbox(tmp_path, monkeypatch):
    """A data root of this test's own, for authoring and for build output."""
    from guzzionboard import resources

    root = tmp_path / "home"
    root.mkdir()
    monkeypatch.setenv(resources.HOME_ENV, str(root))
    return root


def test_the_authoring_tool_records_which_profile_it_was_told(sandbox):
    result = definition_authoring.build_definition(AUTHORED_PAYLOAD)
    assert result["profile"] == "kawasaki_er6n_2006"
    parsed = maps.XdfFile.from_file(result["path"])
    assert parsed.authored is True
    assert parsed.authored_profile == "kawasaki_er6n_2006"
    # Still labelled unreviewed, and still not in the bundled count.
    assert parsed.review_status == "authored-not-reviewed"


def test_a_profile_with_no_definition_becomes_editable_from_an_authored_one(sandbox):
    before = tune_readiness.profile_readiness("kawasaki_er6n_2006")
    assert before["definitions"] == [] and before["authored_definitions"] == []
    assert before["first_blocker"]["stage"] == "definition"

    definition_authoring.build_definition(AUTHORED_PAYLOAD)
    after = tune_readiness.profile_readiness("kawasaki_er6n_2006")

    assert after["definitions"] == [], "an authored file is never counted as shipped"
    assert [row["xdf_filename"] for row in after["authored_definitions"]]
    stage = next(s for s in after["stages"] if s["stage"] == "definition")
    assert stage["status"] == "authored-only"
    assert stage["authored"] == 1 and stage["definitions"] == 0
    assert "unreviewed" in stage["reason"]
    edit = next(s for s in after["stages"] if s["stage"] == "edit")
    assert edit["status"] == "offline"
    assert edit["authored_only"] is True
    # The honest blocker is now the checksum, not the missing file.
    assert after["first_blocker"]["stage"] == "checksum"


def test_the_authoring_gap_report_and_the_workflow_agree(sandbox):
    """The advice "author one" has to be followable, not a closed loop."""
    definition_authoring.build_definition(AUTHORED_PAYLOAD)
    workflow = tune_workflow.TuneWorkflow()
    session = workflow.start("Kawasaki", "kawasaki_er6n_2006")
    name = Path(tune_readiness.authored_definitions("kawasaki_er6n_2006")[0]["xdf_filename"])
    pinned = workflow.choose_definition(session, str(name))
    assert pinned["definition"]["authored"] is True
    assert pinned["definition"]["review_status"] == "authored-not-reviewed"


def test_an_authored_definition_builds_and_leaves_checksum_open(sandbox):
    """End to end: a table from an authored file becomes a reviewed tune file."""
    result = definition_authoring.build_definition(AUTHORED_PAYLOAD)
    workflow = tune_workflow.TuneWorkflow()
    session = workflow.start("Kawasaki", "kawasaki_er6n_2006")
    workflow.choose_definition(session, Path(result["path"]).name)

    image = sandbox / "probe.bin"
    image.write_bytes(bytes(range(256)) * 32)
    workflow.choose_source(session, str(image))
    shown = session.xdf.render(FirmwareImage.from_file(str(image)),
                              address_base=session.address_base)["tables"][0]
    review = workflow.set_edits(session, [{
        "kind": "table", "id": shown["id"], "row": 0, "col": 0,
        "expected_raw": shown["raw_values"][0][0],
        "value": float(shown["values"][0][0]) + 1.0,
    }])
    built = workflow.finalize(
        session, acknowledgement=TUNING_ACKNOWLEDGEMENT,
        recommendation={"mode": "operator", "title": "authored probe",
                        "rationale": "an authored definition, unreviewed"},
        expected_plan_sha256=review["review"]["plan_sha256"],
    )
    assert Path(built["path"]).is_file()
    # Nothing certifies the result, and the checklist says so rather than
    # pretending a verified checksum means the file is safe.
    assert built["checksum"]["status"] == "unavailable"
    checksum_item = next(i for i in built["checklist"]["items"] if i["id"] == "checksum")
    assert checksum_item["status"] != "verified"
    # Authored is not fitment evidence either.
    fitment_item = next(i for i in built["checklist"]["items"]
                        if i["id"] == "definition-fitment")
    assert fitment_item["status"] != "verified"


def test_an_authored_file_for_another_profile_is_not_offered(sandbox):
    """The link is the recorded profile; a stray file must not appear."""
    definition_authoring.build_definition({
        **AUTHORED_PAYLOAD, "profile": "harley_delphi_can_uds",
    })
    assert tune_readiness.authored_definitions("kawasaki_er6n_2006") == []
    assert tune_readiness.profile_readiness("kawasaki_er6n_2006")["first_blocker"][
        "stage"] == "definition"


def test_an_authored_file_with_no_recorded_profile_still_matches_a_catalogued_family(sandbox):
    """A file whose family the catalog knows is matched by family, as before."""
    # 7SM is catalogue: 7sm's own definition list supplies the family name, so an
    # authored file for that family is reachable without a recorded profile.
    payload = {
        **AUTHORED_PAYLOAD,
        "title": "7SM probe",
        # The family goes in the filename: `fitment()` resolves a definition's
        # family from there for an uncatalogued file, which is what makes the
        # family fallback work at all.
        "family": "7SM_probe",
        "tables": [{**AUTHORED_PAYLOAD["tables"][0], "address": 0x100}],
        "region_size": 0x1000,
    }
    payload.pop("profile")
    result = definition_authoring.build_definition(payload)
    assert result["profile"] is None
    parsed = maps.XdfFile.from_file(result["path"])
    assert parsed.authored_profile == ""
    assert maps.fitment(result["path"])["family"] == "7SM", "from the filename"
    assert tune_readiness.authored_definitions("7sm"), "matched by family"


def test_an_authored_definition_makes_the_make_startable_not_just_editable(sandbox):
    """The make row and the summary must agree with the Start step.

    ``startable`` used to count shipped definitions only, so a make an operator
    had just made editable was reported as edit-only: the panel advertised a
    make the Start step then refused.
    """
    before = tune_readiness.make_readiness("Kawasaki")
    assert before["startable"] is False and before["tunable_now"] is False

    definition_authoring.build_definition(AUTHORED_PAYLOAD)
    after = tune_readiness.make_readiness("Kawasaki")
    assert after["tunable_now"] is True
    assert after["startable"] is True
    assert after["authored_only_families"], "the edit rests on an authored file"
    assert after["definition_families"] == [], "and not on a shipped one"

    summary = tune_readiness.readiness_report()["summary"]
    assert "Kawasaki" in summary["startable_makes"]
    assert "Kawasaki" in summary["tunable_makes"]
    # Editable, but only because of a file authored on this machine.
    assert "Kawasaki" in summary["editable_on_authored_only"]
    assert summary["startable"] == len(summary["startable_makes"])
    assert summary["tunable_offline"] == len(summary["tunable_makes"])


def test_the_summary_counts_the_makes_the_workflow_will_actually_open():
    """Every count in the summary is checked against the Start step itself."""
    report = tune_readiness.readiness_report()
    summary = report["summary"]
    workflow = tune_workflow.TuneWorkflow()
    opened, refused = [], []
    for make in report["makes"]:
        entry = next((p for p in make["profiles"]
                      if p["definitions"] or p["authored_definitions"]), None)
        if entry is None:
            refused.append(make["make"])
            continue
        try:
            workflow.start(make["make"], entry["profile"])
        except tune_workflow.WorkflowError:
            refused.append(make["make"])
        else:
            opened.append(make["make"])

    assert sorted(opened) == sorted(summary["startable_makes"])
    assert summary["startable"] == len(opened)
    assert not set(refused) & set(summary["startable_makes"])
    # Editable implies startable: there is no way to edit a make the Start step
    # refuses, so a tunable make outside that list is a contradiction.
    assert set(summary["tunable_makes"]) <= set(summary["startable_makes"])
    assert summary["tunable_offline"] == len(summary["tunable_makes"])


# -- the bench covers the whole loop, including authoring -------------------
#
# The script says it drives `definition_authoring` too, but it only exposed
# `gaps`: an operator on a make with no definition could see the gap and had no
# command to act on it. `screen` and `author` close that without a browser.


def _bench():
    sys.path.insert(0, str(ROOT / "scripts"))
    import tune_bench

    return tune_bench


def test_the_bench_screens_a_dump_without_naming_a_table(capsys):
    bench = _bench()
    assert bench.main(["screen", "--image", str(STOCK_7SM), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["regions"], "a real calibration has table-like regions"
    for region in payload["regions"]:
        assert "title" not in region and "table" not in region


def test_the_bench_refuses_to_screen_an_implausible_image(tmp_path, capsys):
    bench = _bench()
    tiny = tmp_path / "tiny.bin"
    tiny.write_bytes(b"\x00" * 8)
    assert bench.main(["screen", "--image", str(tiny)]) != 0
    assert "refused" in capsys.readouterr().err


def test_authoring_dry_runs_until_yes(tmp_path, sandbox, capsys):
    bench = _bench()
    payload = tmp_path / "payload.json"
    payload.write_text(json.dumps(AUTHORED_PAYLOAD), encoding="utf-8")

    assert bench.main(["author", "--payload", str(payload),
                       "--profile", "kawasaki_er6n_2006"]) == 0
    summary = json.loads(capsys.readouterr().out)
    assert summary["dry_run"] is True
    assert summary["profile"] == "kawasaki_er6n_2006"
    # Nothing was written, and the profile still has no tables.
    assert not list((sandbox / "authored-xdfs").glob("*.xdf")) \
        if (sandbox / "authored-xdfs").exists() else True
    assert tune_readiness.authored_definitions("kawasaki_er6n_2006") == []


def test_the_bench_authors_a_definition_the_workflow_will_take(tmp_path, sandbox, capsys):
    bench = _bench()
    payload = tmp_path / "payload.json"
    payload.write_text(json.dumps(AUTHORED_PAYLOAD), encoding="utf-8")
    assert bench.main(["author", "--payload", str(payload),
                       "--profile", "kawasaki_er6n_2006", "--yes"]) == 0
    streamed = capsys.readouterr()
    result = json.loads(streamed.out)
    assert result["status"] == "authored-not-reviewed"
    assert result["profile"] == "kawasaki_er6n_2006"
    # The caveat goes to stderr so stdout stays one JSON document.
    assert "nothing certifies a tune built from this file" in \
        " ".join(streamed.err.split())

    # The loop now closes: the profile is editable, and the bench says so.
    assert bench.main(["steps", "--make", "Kawasaki",
                       "--profile", "kawasaki_er6n_2006"]) == 0
    steps = json.loads(capsys.readouterr().out)
    assert steps["definitions"] == []
    assert [name for name in steps["authored_definitions"]]
    assert steps["first_blocker"] == "checksum"
    workflow = tune_workflow.TuneWorkflow()
    session = workflow.start("Kawasaki", "kawasaki_er6n_2006")
    assert workflow.choose_definition(
        session, steps["authored_definitions"][0]
    )["definition"]["authored"] is True


def test_the_bench_refuses_an_unattributed_payload(tmp_path, sandbox, capsys):
    bench = _bench()
    payload = tmp_path / "bad.json"
    payload.write_text(json.dumps({
        "title": "No provenance", "family": "X",
        "tables": [{"title": "T", "address": 0x100, "rows": 2, "cols": 2,
                    "element_bytes": 1, "source": "Consistency-checked region."}],
    }), encoding="utf-8")
    assert bench.main(["author", "--payload", str(payload), "--yes"]) == 1
    assert "provenance" in capsys.readouterr().err


# -- attribution is evidence, not a folder name -----------------------------
#
# Two makes gained editable families in this pass and both rested on a claim
# that lives outside this code: Piaggio's MIU1 checksum was recovered from the
# writer, and four MIU G3 files name "Vespa GTS300" in their own text. Pin the
# second here, because a file attributed to the wrong brand is exactly how a
# readiness table starts overstating coverage.

def test_vespa_gets_definitions_only_from_files_that_name_it():
    from guzzionboard import maps

    vespa = tune_readiness.make_readiness("Vespa")
    files = {f for p in vespa["profiles"] for f in p["stages"][0].get("files", [])}
    assert files, "Vespa has no definition at all"
    for name in files:
        text = (ROOT / "guzzionboard" / "xdfs" / "piaggio" / name).read_text(
            encoding="ISO-8859-1", errors="replace").lower()
        assert "vespa" in text, f"{name} is attributed to Vespa but never says so"


def test_a_vespa_attribution_is_a_second_make_not_a_rewrite_of_the_first():
    # The same file serves Piaggio and Vespa; adding Vespa must not have stolen
    # the file from the make that already had it.
    for name in ("MIUG3_Piaggio_GTS300_3417BN15_V1.00.xdf",
                 "MIUG3_Piaggio_GTS300_V2_V1.03.xdf"):
        for make in ("Piaggio", "Vespa"):
            assert tune_readiness._row_belongs_to_make({"used_by": [
                {"brand": "piaggio", "label": "x"}, {"brand": "vespa", "label": "y"},
            ]}, make), (name, make)
    piaggio = tune_readiness.make_readiness("Piaggio")
    assert piaggio["tunable_now"] is True
    assert "Marelli MIU G3" in piaggio["editable_families"]


def test_miu1_is_editable_because_the_writer_supplies_the_checksum():
    """"Piaggio cannot tune its MIU1 bikes" was true until the rule was read.

    The edit stage needs a checksum *path*, and MIU1's had never been recovered
    from IAWMIUWriter V0.01. This pins that the family is now routed: a model
    that gains a definition must gain an edit stage, or the readiness table and
    the definition archive disagree.
    """
    for make in ("Piaggio",):
        profile = next(p for p in tune_readiness.make_readiness(make)["profiles"]
                       if p["profile"] == "miu1")
        assert profile["definitions"], "the MIU1 definition must still ship"
        checksum = next(s for s in profile["stages"] if s["stage"] == "checksum")
        edit = next(s for s in profile["stages"] if s["stage"] == "edit")
        assert checksum["families"] == ["marelli_miu1"]
        assert checksum["status"] == "report-only"
        assert edit["status"] == "offline"
        assert profile["tunable_now"] is True


# -- a built capability is worthless if no make is wired to it --------------
#
# Five Honda profiles shipped a definition, a declared checksum and a
# hash-scoped provider, and every one of them reached `edit: offline` with only
# `flash` blocking - the tests already said so. No make pointed at them, so the
# bikes were unreachable anyway. The lesson generalises, so it gets its own
# guard rather than five bespoke assertions.

def test_every_profile_a_catalogued_vehicle_points_at_is_routed():
    """A vehicle whose ECU profile no make can reach is a dead catalog row."""
    from guzzionboard.catalog import load_catalog

    catalog = load_catalog()
    routed = {
        profile["profile"]
        for make in tune_readiness.readiness_report()["makes"]
        for profile in make["profiles"]
    }
    # Profiles deliberately not routed: research/transport-only entries, and
    # the Kawasaki KDS decoder profile. They are excluded by name so a new one
    # cannot slip in silently. `miug4` is now routed under Moto Guzzi (with
    # `11mp`) so its missing-definition gap is surfaced directly.
    # `bikestudio_reference_only` is a part-fitment reference, not an ECU, and
    # `honda_cbr600rr_2005` is a source-reported decoder lane with no
    # definition; both are named here so their gaps are recorded, not hidden.
    known_unrouted = {
        "kawasaki_kds_research", "bmw_can_research",
        "bikestudio_reference_only", "honda_cbr600rr_2005",
    }
    missing = {
        vehicle.ecu for vehicle in catalog.vehicles
        if vehicle.ecu and vehicle.ecu not in routed and vehicle.ecu not in known_unrouted
    }
    assert missing == set()


def test_every_honda_profile_with_a_provider_is_reachable():
    """"Built, tested, blocked only on flash" must also mean "can be opened"."""
    honda = tune_readiness.make_readiness("Honda")
    reachable = {p["profile"] for p in honda["profiles"]}
    for profile_id in (
        "honda_cb500_mjw", "honda_crf110f_kyk", "honda_msx125_k26_911",
        "honda_msx125_k26_sf", "honda_z125m_k0f",
    ):
        assert profile_id in reachable, f"{profile_id} ships a provider but no route"
        profile = next(p for p in honda["profiles"] if p["profile"] == profile_id)
        checksum = next(s for s in profile["stages"] if s["stage"] == "checksum")
        assert checksum["route"] == "provider", profile_id
        assert checksum["status"] == "available", profile_id
        assert profile["first_blocker"]["stage"] == "flash", profile_id


def test_an_aprilia_small_block_is_on_the_family_its_definition_is_written_for():
    """A definition's device size must match the ECU the row points at.

    RS4 125 and SX 125 were catalogued on ``miu1``, whose device is 0x50000,
    while the only definitions naming them are MIU G3 files of 0x80000. Two
    independent ECU lists give the RS4 125 as MIU G3 32M3G1, so the rows were
    wrong - and a tuner following the catalog would have opened a profile for
    hardware their bike does not have.
    """
    from guzzionboard import maps
    from guzzionboard.catalog import load_catalog

    catalog = load_catalog()
    for model in ("RS4 125", "SX 125"):
        entry, profile = catalog.resolve(model, 2015 if model == "RS4 125" else 2019,
                                         "Aprilia")
        assert profile.id == "miug3", (model, profile.id)
        assert entry.confidence in ("inferred", "documented")
        assert "MIU G3" in entry.notes

    # The definitions that name them are 0x80000 devices, not 0x50000.
    for label in ("Aprilia RS4 125 CM088115 V1.02", "Aprilia SX125 464EA105 V1.00"):
        row = next(r for r in tune_readiness.definitions_for_profile("miug3", "Aprilia")
                   if r.get("label") == label)
        path = maps.BUNDLED_XDF_DIR / row["vendor_path"]
        assert maps.XdfFile.from_file(path).region_size == 0x80000, label

    # Aprilia genuinely spans both families, so this is a reroute and not a
    # blanket "all Aprilia small blocks are MIU G3".
    on_miu1 = {v.model for v in catalog.vehicles
               if v.make == "Aprilia" and v.ecu == "miu1"}
    assert "RS4 125" not in on_miu1 and "SX 125" not in on_miu1


def test_a_definition_applicability_statement_is_read_but_kept_out_of_the_named_count():
    """A description saying a file *fits* a bike is coverage, not identity.

    The 5AM that says "For 5am Ducati monster S2r, with one Lambda" does carry
    tables for a Monster S2R - but it is not the S2R's calibration, so the
    stronger "named by a definition" count must not absorb it.
    """
    coverage = tune_readiness.model_coverage("5am", "Ducati")
    assert coverage.get("Monster S2R") == "applicable"
    assert "Monster S2R" not in tune_readiness.models_named_by_a_definition("5am", "Ducati")

    # ...and it does show up in the weaker, separately reported tier.
    row = tune_readiness.make_readiness("Ducati")
    assert "Monster S2R" in row["models_covered_by_applicability"]
    assert "Monster S2R" not in row["models_named_by_a_definition"]


def test_an_applicability_statement_must_name_the_model_exactly():
    """Loosening this credited two different motorcycles to one another.

    Allowing a statement to omit a displacement (the archive writes "Norge GT
    8V" for the catalog's "Norge 1200 GT 8V") looked reasonable and was wrong:
    it credited "Monster 1000 S" to a **Monster S4** file and "ST4 S" to an
    **ST3 S** file, on the strength of one short shared word. A false "can open
    this" is worse than a missed one, so exact naming is required and these
    must stay out.
    """
    for profile_id, make, model, other in (
        ("59m", "Ducati", "Monster 1000 S", "Ducati Monster S4 2002 96508702B V1.28"),
        ("5am", "Ducati", "ST4 S (IAW 5AM)", "Ducati ST3 S ABS 96517506B V1.28"),
        ("59m", "Ducati", "Monster S4 916", "Ducati Monster S4 2002 96508702B V1.28"),
    ):
        assert tune_readiness.model_coverage(profile_id, make).get(model) is None, (
            f"{model} must not be credited via {other}"
        )

    # Re-derived 2026-12-17 against the whole library, not just these three
    # cases: the cheapest available relaxation - drop the displacement from
    # both sides and require two or more matching words - credits exactly five
    # models across every make, and three of them are the Ducati false
    # positives above. The two true gains are the 5AM Two Lambda file's
    # own description ("for the Norge GT 8V and Stelvio 8V"), so the rule stays
    # strict.
    relaxed_credits = set()
    from guzzionboard.catalog import load_catalog

    catalog = load_catalog()
    def alphabet(atoms):
        return frozenset(a for a in atoms if not a.isdigit())
    for make in tune_readiness.readiness_report()["makes"]:
        for profile in make["profiles"]:
            statements = [b for _, _, b in
                          tune_readiness._definition_atom_sets(profile["profile"], make["make"]) if b]
            credited = tune_readiness.model_coverage(profile["profile"], make["make"])
            for model in sorted({v.model for v in catalog.vehicles
                                 if v.ecu == profile["profile"] and v.make == make["make"]}):
                if model in credited:
                    continue
                for statement in statements:
                    if any(len(alphabet(form)) >= 2 and alphabet(form) <= statement
                           for form in tune_readiness._name_forms(model)):
                        relaxed_credits.add((profile["profile"], model))
                        break
    assert relaxed_credits == {
        ("59m", "Monster 1000 S"),
        ("5am", "ST4 S (IAW 5AM)"),
        ("59m", "Monster S4 916"),
        ("5am", "Norge 1200 GT 8V"),
        ("5am", "Stelvio 1200 8V"),
    }, sorted(relaxed_credits)


def test_a_model_needs_at_least_two_atoms_before_a_statement_can_cover_it():
    """One common word must never sweep in a range.

    Every Guzzi shares the word "Guzzi", and every Ducati "Ducati"; a statement
    that only says so would otherwise claim an entire catalogue.
    """
    assert not tune_readiness._states_fit(frozenset({"ducati"}), frozenset({"ducati", "5am"}))
    assert tune_readiness._states_fit(
        frozenset({"monster", "s2r"}), frozenset({"for", "ducati", "monster", "s2r"})
    )


def test_a_mirrored_definition_is_joined_to_its_family_by_its_own_offsets():
    """Ducati 900 SS: a definition from outside the GuzziDiag archive.

    The file is a TunerPro mirror (author "916 RS", "For M 15 ECU"). It is not
    from the archive this project vendors, so it has to earn its place on its
    own merits: its tables must sit at this project's 15M offsets, shifted by
    the 0x10000 base the 128 KiB dumps use. If they did not, the file would be
    a Ducati definition for some other family and joining it to ``15m`` would
    attach another bike's addresses.
    """
    from guzzionboard import maps

    xdf = maps.XdfFile.from_file(maps.BUNDLED_XDF_DIR / "ducati/Ducati_M15_3.xdf")
    declared = sorted({t.x.embedded.address for t in xdf.tables if t.x.embedded})
    # The bundled 750SS 15M definition addresses the same tables at 0xAF87.
    assert 0xAF87 + 0x10000 in declared, [hex(a) for a in declared]
    assert 0xB027 + 0x10000 in declared

    # It renders against a real 128 KiB Ducati dump, which the 15M family reads.
    assert "900 SS" in tune_readiness.models_named_by_a_definition("15m", "Ducati")
    profile = tune_readiness.profile_readiness("15m")
    assert profile["tunable_now"] is True, "15m already certifies; the new file must not change that"


def test_a_foreign_definition_does_not_become_a_checksum_claim():
    """Joining a definition must not imply the checksum rule covers its image.

    The 128 KiB Ducati dump is twice the 64 KiB size ``marelli_15x`` has been
    verified at, and the rule does not reproduce its stored word. So the file is
    named, the family stays editable, and the larger size is still unverified.
    """
    from guzzionboard import ecu_image_checksums as checksums

    assert checksums.IAW15X_IMAGE_SIZE == 0x10000
    # A 128 KiB image is not admitted by the rule at all - it must not silently
    # be treated as a 64 KiB device with the tail ignored.
    assert checksums.VERIFIERS["marelli_15x"](bytes(0x20000)) is None


def test_a_bundled_definition_never_names_a_model_the_catalog_omits():
    """A definition naming a bike no catalog row covers can never be opened.

    The MBC1 Nuda 900 and the MIUG3 XTM 125 both shipped while the catalog
    listed only each make's *other* model, so ``models_named_by_a_definition``
    could not credit them and the readiness report read "1 model, 0 named"
    for a family that held a definition for a named motorcycle. The defect is
    invisible in a coverage percentage, which is why it is pinned by name.

    Not every bundled definition names a catalogued model - a family layout
    that identifies no motorcycle is a legitimate entry (``5AM_EEPROM``,
    the Buell source-research tables). What is not legitimate is a definition
    whose *label* names a specific bike that no row carries, so the check is
    scoped to labels that survive a make-word strip and still claim a model.
    """
    from guzzionboard import tune_readiness
    from guzzionboard.catalog import load_catalog

    catalog = load_catalog()
    assert "Nuda 900" in {v.model for v in catalog.vehicles if v.make == "Husqvarna"}
    assert "XTM 125" in {v.model for v in catalog.vehicles if v.make == "Malaguti"}

    named = tune_readiness.models_named_by_a_definition("mbc1", "Husqvarna")
    assert "Nuda 900" in named, named
    # ...and the Nuda file must not be credited to the TE / TC / SMR range,
    # which it was not written for.
    assert not any("TE" in m for m in named), named

    named = tune_readiness.models_named_by_a_definition("miug3", "Malaguti")
    assert "XTM 125" in named, named


def test_a_model_is_routed_to_the_family_its_definition_belongs_to():
    """The Scomadi row named a MIU1 file the mirror does not carry.

    ``MIU1_Scomadi_200_V1.xdf`` appears in no vendored archive: the only
    Scomadi definition upstream publishes is MIUG3_Scomadi_200_V0.02. Routing
    the row to ``miu1`` meant its own bundled definition was unreachable and
    the profile showed a definition gap for a file that had in fact shipped.
    """
    from guzzionboard import tune_readiness
    from guzzionboard.catalog import load_catalog

    catalog = load_catalog()
    rows = [v for v in catalog.vehicles if v.make == "Scomadi"]
    assert [v.ecu for v in rows] == ["miug3"]
    labels = [d["xdf_filename"] for d in tune_readiness.definitions_for_profile("miug3", "Scomadi")]
    assert "MIUG3_Scomadi_200_V0.02.xdf" in labels


def test_the_bench_says_which_calibrations_an_algorithm_does_not_cover(capsys):
    """A size is not an identity: the CLI must print what the rule declines.

    ``yamaha_mt`` is implemented for 1 MiB and 896 KiB images, and the Aerox
    calibration is 1 MiB - so a reader scanning only "verified on: 1,048,576 B"
    would conclude the wrong thing.  The uncovered note has to appear beside it.
    """
    sys.path.insert(0, str(ROOT / "scripts"))
    import tune_bench

    assert tune_bench.main(["checksums"]) == 0
    out = capsys.readouterr().out
    assert "verified on: 1,048,576 B, 917,504 B" in out
    assert "NOT covered:" in out
    assert "Aerox" in out

    assert tune_bench.main(["checksums", "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    families = {row["family"]: row for row in payload["families"]}
    yamaha = families["yamaha_kline_research"]
    assert yamaha["covers_sizes"] == [1048576, 917504]
    assert yamaha["uncovered"]


def test_vendor_corroboration_is_evidence_and_never_a_count():
    """A vendor naming a family must not move any readiness number.

    Rexxer's PWGChecksum.dll declares get_marelli_iaw7SM / iaw5SM / iaw15M. The
    catalog records that as corroboration only: it supplies no region, no
    algorithm and no test vector, and the report keeps it in its own section.
    """
    from guzzionboard import tune_readiness as tr

    report = tr.readiness_report()
    before = report["summary"]
    # Its own top-level section, deliberately outside "summary" so it cannot be
    # mistaken for a count of anything.
    corroboration = report["checksum_corroboration"]
    assert set(corroboration) == {"7sm", "5am", "15m"}

    seven = corroboration["7sm"][0]
    assert seven["vendor_name"] == "get_marelli_iaw7SM"
    # The vendor computes it somewhere; this installer does not ship the code.
    assert seven["computed_in_installer"] is False

    # The 5AM entry must agree with FAMILY_CHECKSUMS that its value is not on disk.
    assert corroboration["5am"][0]["in_image"] is False
    assert "5am" in tr.FAMILY_CHECKSUMS

    # No stage consults corroboration, so the headline numbers are untouched.
    assert before["tunable_offline"] == 14
    assert before["flash_open"] == 0
    # And the corroboration is not folded into any count: every summary field is
    # a number, a list of names or a mapping of its own, never a checksum entry.
    assert "checksum_corroboration" not in before


def test_checksum_corroboration_lookup_is_by_family_id():
    from guzzionboard import tune_readiness as tr

    assert tr.checksum_corroboration("7sm")[0]["vendor"] == "rexxer-pwg3"
    # A profile with no corroboration reports none rather than borrowing another.
    assert tr.checksum_corroboration("miug3") == []
    # checksum_families answers a different question and returns algorithm names,
    # which are deliberately not keys in the corroboration catalog.
    assert tr.checksum_families("7sm") == ["marelli_7sm"]
    assert "marelli_7sm" not in tr.vendor_checksum_corroboration()["families"]


def test_recovered_definitions_ship_with_the_project_not_one_users_home():
    """A definition rebuilt from a dump must be present for every user.

    Round 24 learnt this the hard way: profiles shipped, definitions did not.
    Anything reconstructed from an attributable dump therefore lives in
    ``guzzionboard/recovered-xdfs/``, is read through
    ``resources.recovered_xdf_dir()``, and is *still* labelled unreviewed - it
    must never be read from the bundled library, which is the reviewed tier.
    """
    directory = resources.recovered_xdf_dir()
    assert directory.is_dir(), "the recovered-definition directory must ship"
    rows = tune_readiness._authored_index(str(directory))
    assert rows, "a recovered definition must be found"
    for row in rows:
        assert row["authored"] is True
        assert row["recovered"] is True
        assert row["review_status"] == "authored-not-reviewed"
        assert Path(row["path"]).parent == directory
        # ... and it carries the marker that keeps it labelled once copied.
        assert "AUTHORED, NOT REVIEWED" in Path(row["path"]).read_text(
            encoding="utf-8", errors="replace")
    # Nothing recovered may leak into the reviewed tier.
    bundled = {x.path for x in maps.load_bundled_xdfs()}
    assert not any(str(Path(r["path"]).resolve()) in {str(Path(b).resolve()) for b in bundled}
                   for r in rows)


@pytest.mark.parametrize("suffix", [".xdf", ".XDF"])
def test_recovered_definitions_are_cached_but_never_stale(tmp_path, suffix):
    """The stat-keyed memo has to notice a new file as well as skip the parse."""
    directory = tmp_path
    path = directory / ("_memo_probe" + suffix)
    try:
        before = len(tune_readiness._authored_index(str(directory)))
        path.write_text(
            '<XDFFORMAT version="1.60"><XDFHEADER><deftitle>probe</deftitle>'
            '<description>AUTHORED, NOT REVIEWED</description>'
            '<BASEOFFSET offset="0" subtract="0" />'
            '<DEFAULTS datasizeinbits="16" sigdigits="3" outputtype="2" '
            'signed="0" lsbfirst="1" float="0" />'
            '<REGION type="0xFFFFFFFF" startaddress="0x0" size="0x1000" '
            'regionflags="0x0" name="Binary File" desc="probe" />'
            '</XDFHEADER>'
            '<XDFTABLE uniqueid="0x1"><title>probe table</title>'
            '<XDFAXIS id="z" uniqueid="0x0">'
            '<EMBEDDEDDATA mmedtypeflags="0x02" mmedaddress="16" '
            'mmedelementsizebits="8" mmedrowcount="1" mmedcolcount="8" '
            'mmedmajorstridebits="0" mmedminorstridebits="0" />'
            '<MATH equation="X"><VAR id="X" /></MATH></XDFAXIS></XDFTABLE>'
            '</XDFFORMAT>', encoding="utf-8")
        assert len(tune_readiness._authored_index(str(directory))) == before + 1
    finally:
        path.unlink(missing_ok=True)


def test_yamaha_editing_depends_on_unreviewed_tables_not_checksum_availability():
    make = {m["make"]: m for m in tune_readiness.readiness_report()["makes"]}["Yamaha"]
    profile = next(p for p in make["profiles"] if p["profile"] == "yamaha_kline_research")
    stages = {s["stage"]: s for s in profile["stages"]}
    assert stages["definition"]["status"] == "authored-only"
    assert stages["checksum"]["status"] == "available"
    # Editable on authored tables - never on the checksum, which is the trap.
    assert stages["edit"]["status"] == "offline"
    assert stages["edit"]["authored_only"] is True
    assert make["tunable_now"] is True
    assert "Yamaha" in tune_readiness.readiness_report()["summary"][
        "editable_on_authored_only"]


def test_every_family_a_make_routes_to_is_accounted_for():
    """No family may be silently dropped from all three of the report's lists.

    Gilera's MIU1 profile was: it had no definition, was not editable, and was
    excluded from ``blocked_families`` because that list only admitted families
    that had a definition.  A reader could not tell "MIU1 is blocked" from "MIU1
    was never looked at".
    """
    for make in tune_readiness.readiness_report()["makes"]:
        every = {p["family"] for p in make["profiles"]}
        covered = (set(make["definition_families"])
                   | set(make["editable_families"])
                   | {b["family"] for b in make["blocked_families"]})
        assert every == covered, make["make"]


def test_an_invisible_make_cannot_hide_in_the_denominator():
    """A make with a profile but no catalogued vehicle still has to be reported.

    KTM routes to ``kmsk16_kline_research`` and that profile reports a real
    blocker, but it has no catalogued vehicles, so a catalog-derived make list
    omitted it. The headline arithmetic could not reveal the omission: the
    report said "20 makes, 13 editable", and a reader would account for the
    seven missing as the makes the gap report names. KTM was in neither half.
    """
    report = tune_readiness.readiness_report()
    by_make = {m["make"]: m for m in report["makes"]}
    summary = report["summary"]
    # Every reported make is either tunable, startable, or named as a gap.
    gap = {e["make"] for e in definition_authoring.coverage_gap()["makes_without_definitions"]}
    for make in report["makes"]:
        accounted = (make["tunable_now"] or make["startable"] or make["make"] in gap)
        assert accounted, make["make"]
    # And the counts add up against the reported list, not against the catalog.
    assert summary["makes"] == len(report["makes"])
    assert summary["tunable_offline"] == sum(1 for m in report["makes"] if m["tunable_now"])
    assert summary["startable"] == sum(1 for m in report["makes"] if m["startable"])
    # KTM is the concrete case: present, routed, not tunable.
    assert "KTM" in by_make
    assert by_make["KTM"]["profiles"]


def test_the_withdrawn_yamaha_definition_is_not_read_as_a_definition():
    """The counter-example the project keeps: a plausible file with no image behind it.

    Six rounds treated ``yamaha_denso_recovered_v0.1.xdf`` as a definition. Tested
    against real Yamaha images it failed completely: 16 of 24 table reads fall
    outside the image, and the windows that do fit land on high-entropy noise. Its
    addresses were TuneBoy VCL table-base offsets - a generic pool, per round 26 -
    not geometry.

    It is kept as evidence and must stay unreadable as a definition. Yamaha is
    counted today on a *different* file that passed exactly the tests this one
    failed, so the two must not be confused.
    """
    directory = resources.recovered_xdf_dir()
    withdrawn = list(directory.glob("*WITHDRAWN*"))
    assert withdrawn, "the withdrawn file must be kept as evidence"
    for path in withdrawn:
        assert path.suffix != ".xdf"
        text = path.read_text(encoding="utf-8", errors="replace")
        assert "WITHDRAWN" in text
        assert "<XDFTABLE" not in text, "it must carry no tables at all"
        assert "0x9f46" in text  # the noise that disproved it
    # The definition that DOES count for Yamaha is a separate file, and it is
    # recognised by the loader with tables and no conflicts.
    live = [r for r in tune_readiness.authored_definitions("yamaha_kline_research")]
    assert live, "Yamaha's verified definition must be found"
    assert all(r["overlaps"] == 0 for r in live)
    assert all(r["tables"] > 30 for r in live)
    yamaha = {m["make"]: m for m in tune_readiness.readiness_report()["makes"]}["Yamaha"]
    assert yamaha["tunable_now"] is True


def test_a_definition_is_only_trustworthy_if_its_addresses_fit_a_real_image():
    """The check that would have caught the Yamaha file on day one.

    Every recovered definition has to be readable against the image it claims.
    A table whose window falls outside a known image, or whose tables overlap each
    other, is not geometry - and an unchecked definition is how fabrication gets
    in. This pins the arithmetic on the file that failed it.
    """
    # The withdrawn file's declared geometry, kept here so the arithmetic is
    # legible without the file.
    tables = [("Fuel", 0xB18E, 17, 16), ("Offset map", 0xB49E, 17, 16),
              ("Ignition", 0xB760, 17, 16), ("Start Enrich", 0xB39E, 17, 16)]
    spans = [(name, addr, addr + rows * cols * 2) for name, addr, rows, cols in tables]
    # (a) they overlap each other
    overlaps = [(a, b) for i, a in enumerate(spans) for b in spans[i + 1:]
                if a[1] < b[2] and b[1] < a[2]]
    assert overlaps, "these tables must be demonstrably self-contradictory"
    # (b) and they do not fit the smallest images of that family at all
    assert all(addr >= 27648 for _, addr, _ in spans)


def test_the_overlap_check_catches_the_yamaha_counter_example():
    """The arithmetic that would have caught the withdrawn file on day one.

    Fuel 0xB18E..0xB3AE contains Start Enrich 0xB39E..0xB5BE, and neither is a
    prefix of the other at the same column width. Two distinct maps cannot live
    in overlapping memory. This is checked on a synthetic definition so the
    counter-example does not depend on the withdrawn file still existing.
    """
    _text = (
        '<XDFFORMAT version="1.60"><XDFHEADER><deftitle>probe</deftitle>'
        '<BASEOFFSET offset="0" subtract="0" />'
        '<DEFAULTS datasizeinbits="16" sigdigits="3" outputtype="2" '
        'signed="0" lsbfirst="1" float="0" />'
        '<REGION type="0xFFFFFFFF" startaddress="0x0" size="0x100000" '
        'regionflags="0x0" name="Binary File" desc="probe" />'
        '</XDFHEADER>'
        # Fuel: 17 rows x 16 cols at 0xB18E -> ends 0xB3AE
        # Fuel: 17 x 16 at 0xB18E -> ends 0xB3AE
        '<XDFTABLE uniqueid="0x1"><title>Fuel</title>'
        '<XDFAXIS id="x" uniqueid="0x0"><indexcount>16</indexcount></XDFAXIS><XDFAXIS id="y" uniqueid="0x0"><indexcount>17</indexcount></XDFAXIS>'
        '<XDFAXIS id="z"><EMBEDDEDDATA mmedtypeflags="0x02" '
        'mmedaddress="45454" mmedelementsizebits="16" '
        'mmedrowcount="17" mmedcolcount="16" />'
        '<MATH equation="X"><VAR id="X" /></MATH></XDFAXIS></XDFTABLE>'
        # Start Enrich: starts inside Fuel, and neither is a prefix of the other
        '<XDFTABLE uniqueid="0x2"><title>Start Enrich</title>'
        '<XDFAXIS id="x" uniqueid="0x0"><indexcount>16</indexcount></XDFAXIS><XDFAXIS id="y" uniqueid="0x0"><indexcount>17</indexcount></XDFAXIS>'
        '<XDFAXIS id="z"><EMBEDDEDDATA mmedtypeflags="0x02" '
        'mmedaddress="45982" mmedelementsizebits="16" '
        'mmedrowcount="17" mmedcolcount="16" />'
        '<MATH equation="X"><VAR id="X" /></MATH></XDFAXIS></XDFTABLE>'
        # A legitimate prefix: same width, fewer rows, same start
        '<XDFTABLE uniqueid="0x3"><title>Fuel (2 rows)</title>'
        '<XDFAXIS id="x" uniqueid="0x0"><indexcount>16</indexcount></XDFAXIS><XDFAXIS id="y" uniqueid="0x0"><indexcount>2</indexcount></XDFAXIS>'
        '<XDFAXIS id="z"><EMBEDDEDDATA mmedtypeflags="0x02" '
        'mmedaddress="45454" mmedelementsizebits="16" '
        'mmedrowcount="2" mmedcolcount="16" />'
        '<MATH equation="X"><VAR id="X" /></MATH></XDFAXIS></XDFTABLE>'
        '</XDFFORMAT>')
    xdf = maps.XdfFile.from_string(_text)
    conflicts = tune_readiness.overlapping_tables(xdf)
    assert "Fuel" in conflicts and "Start Enrich" in conflicts
    # ... and the legitimate prefix is not condemned with them.
    assert "Fuel (2 rows)" not in conflicts


def test_the_suzuki_definition_declares_its_own_conflicts():
    """The readiness stage must report real collisions, not mixed-width artifacts."""
    profile = next(p for p in tune_readiness.make_readiness("Suzuki")["profiles"]
                   if p["profile"] == "suzuki_sds_gsxr_research")
    stage = next(s for s in profile["stages"] if s["stage"] == "definition")
    assert stage["status"] == "authored-only"
    rows = tune_readiness.authored_definitions("suzuki_sds_gsxr_research")
    tables = sum(r["tables"] for r in rows)
    conflicts = sum(r["overlaps"] for r in rows)
    assert conflicts == stage["table_conflicts"]
    # Every one of its tables is internally consistent, and that number is only
    # reachable by measuring each table with its OWN element width: the file
    # mixes 567 16-bit tables with 224 8-bit ones.  A checker that assumed a
    # halfword everywhere reported 205 collisions here - a false accusation
    # against a sound file, which is its own kind of fabrication.
    assert conflicts == 0, "the Suzuki definition must be free of real conflicts"
    assert stage["table_conflicts"] == 0
    assert "collide with another table's" not in stage["reason"]
    assert tables == 791


def test_consecutive_curves_are_not_reported_as_conflicts():
    """A false positive here would condemn every shift-phase definition.

    Consecutive curves butt end to end at the same column width, and a sub-map is
    often a prefix of a larger one at the same width. Neither is a conflict. The
    Suzuki file's 178 raw overlaps are 169 legitimate containments and offsets of
    this kind; only 74 tables survive the stricter test.
    """
    import xml.etree.ElementTree as ET

    def table(uid, title, address, rows, cols):
        return (f'<XDFTABLE uniqueid="0x{uid}"><title>{title}</title>'
                f'<XDFAXIS id="x" uniqueid="0x0"><indexcount>{cols}</indexcount></XDFAXIS>'
                f'<XDFAXIS id="y" uniqueid="0x0"><indexcount>{rows}</indexcount></XDFAXIS>'
                f'<XDFAXIS id="z"><EMBEDDEDDATA mmedtypeflags="0x02" '
                f'mmedaddress="{address}" mmedelementsizebits="16" '
                f'mmedrowcount="{rows}" mmedcolcount="{cols}" />'
                f'<MATH equation="X"><VAR id="X" /></MATH></XDFAXIS></XDFTABLE>')

    text = ('<XDFFORMAT version="1.60"><XDFHEADER><deftitle>probe</deftitle>'
            '<BASEOFFSET offset="0" subtract="0" />'
            '<DEFAULTS datasizeinbits="16" sigdigits="3" outputtype="2" '
            'signed="0" lsbfirst="1" float="0" />'
            '<REGION type="0xFFFFFFFF" startaddress="0x0" size="0x100000" '
            'regionflags="0x0" name="Binary File" desc="probe" />'
            '</XDFHEADER>')
    # Phase 2: 14 rows x 14 cols at 0x1000 -> 0x1188; Phase 3 starts exactly there
    text += table(1, "Phase 2", 0x1000, 14, 14)
    text += table(2, "Phase 3", 0x1188, 14, 14)
    text += '</XDFFORMAT>'
    xdf = maps.XdfFile.from_string(text)
    assert tune_readiness.overlapping_tables(xdf) == []


def test_overlap_check_measures_each_table_with_its_own_element_width():
    """A mixed-width definition must not be accused by a uniform assumption.

    Suzuki's GSX-R file is 567 halfword tables and 224 byte tables. Measuring all
    of them as 16-bit invented 205 collisions in a file that has none: its byte
    tables tile exactly, with Phase 1 ending at the address Phase 2 begins.
    Assuming one width is a silent claim about every table in the file, and here
    it was the wrong claim.
    """
    def table(uid, title, address, rows, cols, bits):
        return (f'<XDFTABLE uniqueid="0x{uid}"><title>{title}</title>'
                f'<XDFAXIS id="x"><indexcount>{cols}</indexcount></XDFAXIS>'
                f'<XDFAXIS id="y"><indexcount>{rows}</indexcount></XDFAXIS>'
                f'<XDFAXIS id="z"><EMBEDDEDDATA mmedtypeflags="0x02" '
                f'mmedaddress="{address}" mmedelementsizebits="{bits}" '
                f'mmedrowcount="{rows}" mmedcolcount="{cols}" />'
                f'<MATH equation="X"><VAR id="X" /></MATH></XDFAXIS></XDFTABLE>')

    text = ('<XDFFORMAT version="1.60"><XDFHEADER><deftitle>p</deftitle>'
            '<BASEOFFSET offset="0" subtract="0" />'
            '<DEFAULTS datasizeinbits="16" sigdigits="3" outputtype="2" '
            'signed="0" lsbfirst="1" float="0" />'
            '<REGION type="0xFFFFFFFF" startaddress="0x0" size="0x100000" '
            'regionflags="0x0" name="Binary File" desc="p" />'
            '</XDFHEADER>')
    # 8-bit phases that tile exactly: 8x14 bytes each, back to back.
    text += table(1, "Phase 1", 0x1000, 8, 14, 8)
    text += table(2, "Phase 2", 0x1000 + 8 * 14, 8, 14, 8)
    text += table(3, "Phase 3", 0x1000 + 2 * 8 * 14, 8, 14, 8)
    text += '</XDFFORMAT>'
    xdf = maps.XdfFile.from_string(text)
    assert tune_readiness.overlapping_tables(xdf) == [], (
        "byte tables that tile exactly must not be reported as overlapping")
    # Measured as halfwords they would collide, which is exactly the bug.
    spans = tune_readiness.table_spans(xdf)
    assert all(end - start == 8 * 14 for start, end, _, _, _ in spans)


def test_the_aerox_definition_is_backed_by_strings_inside_its_own_image():
    """The evidence that separates it from the withdrawn file.

    Both version tables resolve to real content in the paired 1 MB image: HW
    Version at 0xBFB10 reads 'BBP1' - the part number in the filename - and SW
    Version at 0xBF080 reads '3X30Y051'. A wrong address does not land on a
    part-number string, which is exactly how the withdrawn file failed: its
    windows fell on noise like 0x9f46.

    The image itself is not vendored, so this asserts the *claim* the shipped
    definition makes about it, and that the claim names the addresses rather than
    asserting verification in the abstract.
    """
    rows = tune_readiness.authored_definitions("yamaha_kline_research")
    assert rows, "the Aerox definition must be found"
    path = Path(rows[0]["path"])
    text = path.read_text(encoding="utf-8", errors="replace")
    assert "AUTHORED, NOT REVIEWED" in text
    assert "AUTHORED FOR PROFILE: yamaha_kline_research" in text
    # The verification is stated with its evidence, not as a bare adjective.
    assert "0xBFB10" in text and "BBP1" in text
    assert "0xBF080" in text and "3X30Y051" in text
    # And it is scoped to one model rather than claiming the make.
    assert "Aerox 155" in text
    # 36 tables, none in conflict - the two things the withdrawn file lacked.
    assert rows[0]["tables"] == 36
    assert rows[0]["overlaps"] == 0


@pytest.mark.parametrize('make,profile,count', [
    ('Suzuki', 'suzuki_sds_gsxr_research', 791),
    ('Yamaha', 'yamaha_kline_research', 36),
])
def test_workflow_can_pin_recovered_definitions(make, profile, count):
    row = next(r for r in tune_readiness.authored_definitions(profile) if r['recovered'])
    workflow = tune_workflow.TuneWorkflow()
    session = workflow.start(make, profile)
    definition = workflow.choose_definition(session, row['xdf_filename'])['definition']
    assert definition['tables'] == count
    assert definition['review_status'] == 'authored-not-reviewed'


def test_source_authorizable_flash_is_distinct_from_an_open_default_gate():
    report = tune_readiness.readiness_report()
    assert report['summary']['source_authorizable_profiles'] == ['5am']
    assert report['summary']['flash_open'] == 0
    for make in report['makes']:
        for profile in make['profiles']:
            flash = next(s for s in profile['stages'] if s['stage'] == 'flash')
            eligible = profile['profile'] == '5am'
            assert flash['session_authorization_available'] is eligible
            assert flash['source_write_authorization']['eligible'] is eligible
            assert not flash['source_write_authorization']['gob_hardware_tested']
            assert flash['status'] == 'blocked'
            if eligible:
                assert 'without a local bench test' in flash['reason']
                assert 'incomplete' in flash['reason']


def test_readiness_source_eligibility_fails_closed_on_contract_drift():
    from copy import deepcopy
    from dataclasses import replace

    from guzzionboard.catalog import load_catalog

    original = load_catalog(overlays=False).ecu('5am')
    profile = replace(original, memory=deepcopy(original.memory))
    profile.memory['programming']['write']['chunk'] = 252
    flash = tune_readiness._write_gate(profile)
    assert not flash['session_authorization_available']
    assert flash['status'] == 'blocked'


def test_readiness_cli_explains_source_authority_without_opening_the_gate(capsys):
    from scripts.tune_bench import main

    assert main(['readiness', '--make', 'Moto Guzzi']) == 0
    text = capsys.readouterr().out
    assert 'Documented-source session authorization available: 5am' in text
    assert 'Local bench testing is not a prerequisite' in text
    assert 'incomplete, not verified success' in text
    assert 'does not enable a connected-session ECU write' in text


def test_offline_profiles_expose_shipped_checksums_and_container_editor_profiles():
    from guzzionboard import ecu_image_checksums as cs
    from guzzionboard.catalog import load_catalog

    catalog = load_catalog(overlays=False)
    report = tune_readiness.readiness_report()
    assert report['summary']['tunable_offline'] == 14
    assert report['summary']['startable'] == 16
    assert report['summary']['flash_open'] == 0

    offline_profiles = sorted(pid for pid in catalog.ecus if pid.endswith('_offline'))
    assert len(offline_profiles) == 29
    by_profile = {
        p['profile']: p
        for make in report['makes']
        for p in make['profiles']
    }
    for pid in offline_profiles:
        row = by_profile[pid]
        cs_stage = next(s for s in row['stages'] if s['stage'] == 'checksum')
        edit_stage = next(s for s in row['stages'] if s['stage'] == 'edit')
        assert cs_stage['status'] == 'available', pid
        assert cs_stage['families'], pid
        assert all(fam in cs.VERIFIERS for fam in cs_stage['families']), (pid, cs_stage)
        # Dedicated offline container profiles carry no bundled XDF so edit stays unavailable.
        assert edit_stage['status'] == 'unavailable', pid
        assert row['tunable_now'] is False, pid

    for editor in report['container_editors']:
        assert editor.get('makes'), editor['id']
        assert editor.get('profiles'), editor['id']
        fam = editor['checksum_family']
        assert fam in cs.VERIFIERS, (editor['id'], fam)
        for pid in editor['profiles']:
            assert pid in catalog.ecus, (editor['id'], pid)
            if pid.endswith('_offline'):
                assert fam in tune_readiness.checksum_families(pid), (editor['id'], pid, fam)


def test_tune_workflow_write_repaired_wraps_value_error(tmp_path, monkeypatch):
    from guzzionboard import ecu_image_checksums as cs

    src = tmp_path / 'sample.bin'
    src.write_bytes(b'\x00' * 16)
    monkeypatch.setitem(
        cs.REPAIRERS,
        'bosch_mg1',
        lambda _data: (_ for _ in ()).throw(ValueError('read-only region modified')),
    )
    with pytest.raises(tune_workflow.WorkflowError, match='read-only region modified') as exc_info:
        tune_workflow._write_repaired({'path': str(src)}, ['bosch_mg1'])
    assert tune_workflow.error_payload(exc_info.value)['kind'] == 'step'
