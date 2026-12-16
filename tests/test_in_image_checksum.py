"""A checksum that does not exist is not the same as one we did not implement.

The evidence bar is the test subject here.  ``absent`` is a claim about another
manufacturer's hardware, so this suite spends most of its effort on the ways a
registry could say it wrongly: on one image, without limits, or on a family
nobody scanned.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from guzzionboard import in_image_checksum, tune_readiness

# -- the registry's own evidence bar ---------------------------------------

def _catalog(tmp_path, monkeypatch, families):
    path = tmp_path / "in_image_checksum.json"
    path.write_text(json.dumps({"schema": "x", "families": families}), encoding="utf-8")
    monkeypatch.setattr(in_image_checksum, "CATALOG", path)


def _row(**overrides):
    row = {
        "family": "f", "verdict": "absent", "images_checked": 2,
        "method": "an exhaustive stored-sum scan over every span of the image",
        "evidence": ["a source"], "limits": ["a stated edge"],
    }
    row.update(overrides)
    return row


def test_the_shipped_registry_validates():
    verdicts = in_image_checksum.load_verdicts()
    assert verdicts
    for verdict in verdicts:
        assert verdict.verdict in in_image_checksum.VERDICTS
        assert verdict.evidence


def test_absent_on_one_image_is_refused(tmp_path, monkeypatch):
    _catalog(tmp_path, monkeypatch, [_row(images_checked=1)])
    with pytest.raises(in_image_checksum.ChecksumEvidenceError, match="at least 2"):
        in_image_checksum.load_verdicts()


def test_absent_without_stated_limits_is_refused(tmp_path, monkeypatch):
    """A claim that nothing exists has to say where it stopped looking."""
    _catalog(tmp_path, monkeypatch, [_row(limits=[])])
    with pytest.raises(in_image_checksum.ChecksumEvidenceError, match="outside the scan"):
        in_image_checksum.load_verdicts()


def test_an_unknown_verdict_word_is_refused(tmp_path, monkeypatch):
    _catalog(tmp_path, monkeypatch, [_row(verdict="verified-absent")])
    with pytest.raises(in_image_checksum.ChecksumEvidenceError, match="not one of"):
        in_image_checksum.load_verdicts()


def test_a_verdict_without_a_method_or_source_is_refused(tmp_path, monkeypatch):
    _catalog(tmp_path, monkeypatch, [_row(method="checked")])
    with pytest.raises(in_image_checksum.ChecksumEvidenceError, match="record how"):
        in_image_checksum.load_verdicts()
    _catalog(tmp_path, monkeypatch, [_row(evidence=[])])
    with pytest.raises(in_image_checksum.ChecksumEvidenceError, match="at least one source"):
        in_image_checksum.load_verdicts()


def test_unimplemented_does_not_need_the_absent_bar(tmp_path, monkeypatch):
    """It is only a claim about this project, so one observation is enough."""
    _catalog(tmp_path, monkeypatch, [
        _row(verdict="unimplemented", images_checked=1, limits=[],
             method="the field is visible and no algorithm here reproduces it")])
    verdicts = in_image_checksum.load_verdicts()
    assert verdicts[0].verdict == "unimplemented"


def test_the_two_verdicts_read_differently_to_a_user(tmp_path, monkeypatch):
    _catalog(tmp_path, monkeypatch, [
        _row(family="a"), _row(family="b", verdict="unimplemented", images_checked=1,
                               limits=[], method="the field is visible and unread")])
    claims = {v.family: v.as_dict()["claim"] for v in in_image_checksum.load_verdicts()}
    assert "needs nothing recomputed" in claims["a"]
    assert "has not implemented" in claims["b"]
    assert claims["a"] != claims["b"]


def test_an_unknown_family_has_no_verdict():
    assert in_image_checksum.verdict_for("no_such_family") is None


# -- the scan itself, on data with a known answer ---------------------------

def _with_trailing_sum(body: bytes) -> bytes:
    return body + bytes([sum(body) & 0xFF])


def test_a_file_that_stores_its_own_byte_sum_is_found():
    body = bytes(range(64)) * 2
    data = _with_trailing_sum(body)
    candidates = in_image_checksum.stored_sum_candidates(data)
    assert (0, len(data) - 1, 1, "sum8") in candidates


def test_geometry_is_keyed_to_the_end_of_the_file():
    """Two different files that share a format must still share the slot."""
    a = _with_trailing_sum(bytes(range(200)))
    b = _with_trailing_sum(bytes(reversed(range(256))) + b"abcd")
    shared = in_image_checksum.shared_geometry([a, b])
    assert (0, 1, 1, "sum8") in shared


def test_the_shared_geometry_scan_needs_two_files():
    with pytest.raises(in_image_checksum.ChecksumEvidenceError, match="at least two"):
        in_image_checksum.shared_geometry([b"\x00" * 16])


def test_random_files_share_more_geometry_than_a_real_pair():
    """The control that makes the Buell negative meaningful.

    Random bytes satisfy the loose stored-sum relation by coincidence; files with
    a real structure satisfy it less often at *shared* geometry.  If this ever
    inverted, the scan would be measuring noise rather than finding fields.
    """
    a = _with_trailing_sum(bytes(range(200)))
    b = _with_trailing_sum(bytes(reversed(range(256))) + b"abcd")
    real = len(in_image_checksum.shared_geometry([a, b]))
    assert in_image_checksum.random_control([a, b]) > real


# -- the Buell verdict, as recorded ----------------------------------------

def test_the_buell_verdict_is_absent_with_two_images_and_stated_limits():
    verdict = in_image_checksum.verdict_for("buell_ddfi_eeprom")
    assert verdict is not None
    assert verdict.verdict == "absent"
    assert verdict.images_checked == 2
    assert len(verdict.limits) >= 3
    joined = " ".join(verdict.limits).lower()
    assert "signature" in joined or "crc" in joined


def test_a_make_whose_hardware_has_no_checksum_is_editable_and_never_flashable():
    report = tune_readiness.make_readiness("Buell")
    profile = report["profiles"][0]
    checksum = next(s for s in profile["stages"] if s["stage"] == "checksum")
    flash = next(s for s in profile["stages"] if s["stage"] == "flash")
    assert checksum["status"] == "not-applicable"
    assert checksum["images_checked"] == 2
    assert checksum["limits"]
    assert profile["tunable_now"] is True
    assert flash["status"] == "blocked"


def test_not_applicable_is_not_reachability_for_a_family_with_no_verdict():
    """Everything else still reads `unavailable`: absence is never assumed."""
    report = tune_readiness.readiness_report()
    for make in report["makes"]:
        for profile in make["profiles"]:
            if profile["profile"] == "buell_ddfi_eeprom":
                continue
            checksum = next(s for s in profile["stages"] if s["stage"] == "checksum")
            assert checksum["status"] != "not-applicable", profile["profile"]


def test_buell_is_a_make_with_models_rather_than_an_orphan():
    report = tune_readiness.readiness_report()
    buell = next(m for m in report["makes"] if m["make"] == "Buell")
    assert buell["models"]
    assert buell["profiles"][0]["definitions"]
    assert report["summary"]["orphan_definitions"] == []


# -- "we have not looked" is a third thing again ---------------------------

def test_a_verdict_with_zero_images_cannot_be_absent(tmp_path, monkeypatch):
    """Scanning nothing is never evidence that nothing exists."""
    _catalog(tmp_path, monkeypatch, [_row(images_checked=0)])
    with pytest.raises(in_image_checksum.ChecksumEvidenceError, match="at least 2"):
        in_image_checksum.load_verdicts()


def test_an_unimplemented_verdict_with_no_image_must_say_how_it_knows(tmp_path, monkeypatch):
    _catalog(tmp_path, monkeypatch, [
        _row(verdict="unimplemented", images_checked=0, limits=[], basis="")])
    with pytest.raises(in_image_checksum.ChecksumEvidenceError, match="basis"):
        in_image_checksum.load_verdicts()
    _catalog(tmp_path, monkeypatch, [
        _row(verdict="unimplemented", images_checked=0, limits=[],
             basis="commercial tools sell checksum correction for this family")])
    assert in_image_checksum.load_verdicts()[0].verdict == "unimplemented"


def test_harley_records_the_algorithm_this_build_ships():
    verdict = in_image_checksum.verdict_for("harley_delphi_can_uds")
    assert verdict.verdict == "unimplemented"
    assert verdict.algorithm == "harley_delphi"
    assert verdict.images_checked == 9
    assert "implemented here (harley_delphi)" in verdict.as_dict()["claim"]
    joined = " ".join(verdict.limits).lower()
    assert "commercial" in joined or "hardware_tested" in joined


def test_kawasaki_is_recorded_as_unscanned_not_absent():
    verdict = in_image_checksum.verdict_for("kawasaki_all")
    assert verdict.verdict == "unimplemented"
    assert verdict.images_checked == 0
    assert any("unproven" in limit.lower() for limit in verdict.limits)


def test_kawasaki_reads_unavailable_and_harley_routes_to_harley_delphi():
    for profile in ("kawasaki_versys650_2012", "kawasaki_zx6r_636_2024_2026"):
        status = tune_readiness._checksum_status(profile)
        assert status["status"] == "unavailable", profile
        assert status["route"] == "recorded-unimplemented", profile
        assert "evidenced to exist" in status["reason"], profile
    for profile in ("harley_delphi_can_uds", "harley_j1850_harleydroid", "harley_delphi_offline"):
        status = tune_readiness._checksum_status(profile)
        assert status["status"] == "available", profile
        assert status["families"] == ["harley_delphi"], profile


def test_the_three_checksum_states_are_all_reachable_and_distinct():
    absent = tune_readiness._checksum_status("buell_ddfi_eeprom")
    unread = tune_readiness._checksum_status("kawasaki_versys650_2012")
    other = tune_readiness._checksum_status("7sm")
    assert {absent["status"], unread["status"], other["status"]} == {
        "not-applicable", "unavailable", "available"}


# -- a family whose algorithm this build ships ----------------------------

def test_yamaha_records_the_algorithm_this_build_ships():
    verdict = in_image_checksum.verdict_for("yamaha_kline_research")
    assert verdict.algorithm == "yamaha_mt"
    assert verdict.images_checked == 0      # upstream's images, not ours
    assert "implemented here (yamaha_mt)" in verdict.as_dict()["claim"]


def test_a_recorded_algorithm_must_be_one_a_verifier_implements(tmp_path, monkeypatch):
    _catalog(tmp_path, monkeypatch, [
        _row(verdict="unimplemented", images_checked=0, algorithm="no_such_family",
             basis="a published algorithm, ported here")])
    with pytest.raises(in_image_checksum.ChecksumEvidenceError, match="not a verifier"):
        in_image_checksum.load_verdicts()


def test_only_an_unimplemented_family_may_record_an_algorithm(tmp_path, monkeypatch):
    """'absent' with an algorithm contradicts itself: one of the two is wrong."""
    _catalog(tmp_path, monkeypatch, [_row(verdict="absent", algorithm="yamaha_mt")])
    with pytest.raises(in_image_checksum.ChecksumEvidenceError, match="only recorded"):
        in_image_checksum.load_verdicts()


def test_yamaha_checksum_stage_is_available_and_in_image():
    status = tune_readiness._checksum_status("yamaha_kline_research")
    assert status["status"] == "available"
    assert status["route"] == "in-image"
    assert status["families"] == ["yamaha_mt"]
    assert "verified and repaired" in status["reason"]


def test_an_implemented_checksum_does_not_make_yamaha_editable():
    """The trap: 'checksum available' must not read as 'tunable bike'.

    Yamaha has a ``yamaha_mt`` verifier the report calls *available*.  That
    reports an algorithm exists; it does not report that it applies to any
    particular image, and on the only Yamaha images reachable it does not even
    run - the verifier rejects an image whose last 16 bytes are not decimal, and
    those images end in erased flash.  So the checksum stage is irrelevant to
    this family's verdict, and the verdict must come from the tables.
    """
    profile = next(p for p in tune_readiness.make_readiness("Yamaha")["profiles"]
                   if p["profile"] == "yamaha_kline_research")
    stages = {s["stage"]: s for s in profile["stages"]}
    assert stages["checksum"]["status"] == "available"
    # Editing rests on tables, and this family's tables are authored-only.
    assert stages["definition"]["status"] == "authored-only"
    assert stages["definition"]["table_conflicts"] == 0
    assert profile["editable_offline"] is True
    assert stages["edit"]["authored_only"] is True

    # And the rule the trap is about, for every family in the report: an
    # available checksum with no tables of any kind is still refused.
    for make in tune_readiness.readiness_report()["makes"]:
        for prof in make["profiles"]:
            st = {s["stage"]: s for s in prof["stages"]}
            if not (prof["definitions"] or prof["authored_definitions"]):
                assert st["edit"]["status"] == "unavailable", prof["profile"]


def test_a_checksum_without_a_definition_is_flagged_for_other_families_too():
    """Yamaha is the first case, not a special case: the rule is structural."""
    for profile in tune_readiness.readiness_report()["makes"]:
        for p in profile["profiles"]:
            checksum = next(s for s in p["stages"] if s["stage"] == "checksum")
            edit = next(s for s in p["stages"] if s["stage"] == "edit")
            # The rule, stated so it holds for every family rather than for the
            # one that motivated it: an edit needs tables, and an *available*
            # checksum only affects families that already have somewhere to
            # write.  A family with a checksum and no tables of any kind is
            # refused; a family that is editable has at least one kind.
            has_tables = bool(p["definitions"] or p["authored_definitions"])
            if checksum["status"] == "available" and not has_tables:
                assert edit["status"] == "unavailable", p["profile"]
            if edit["status"] == "offline":
                assert has_tables, p["profile"]


def test_checksum_families_come_from_the_registry_as_well_as_the_table():
    assert tune_readiness.checksum_families("yamaha_kline_research") == ["yamaha_mt"]
    # A recorded *absence* names no algorithm, so it adds nothing to run.
    assert tune_readiness.checksum_families("buell_ddfi_eeprom") == []
    assert tune_readiness.checksum_families("kawasaki_ninja_400") == []


def test_an_implemented_algorithm_never_reads_as_not_implemented(monkeypatch):
    """If routing ever disagrees with the registry, the reason must not lie.

    ``checksum_families`` and ``_checksum_status`` read the registry through
    different paths, so this pins the invariant they share: a verdict that names
    an algorithm may never be summarised as "not implemented here".
    """
    monkeypatch.setattr(tune_readiness, "checksum_families", lambda _profile: [])
    status = tune_readiness._checksum_status("yamaha_kline_research")
    assert status["status"] == "unavailable"
    assert status["route"] == "in-image-unrouted"
    assert "wiring gap" in status["reason"]
    assert "not implemented" not in status["reason"]


# -- what an algorithm claim does and does not cover -----------------------

def test_covers_sizes_without_an_algorithm_is_refused(tmp_path, monkeypatch):
    """A size is a claim about verification, so it needs something verified."""
    _catalog(tmp_path, monkeypatch, [
        _row(verdict="unimplemented", images_checked=0,
             method="a published algorithm ported and tested synthetically",
             basis="a published algorithm naming five images",
             limits=[], covers_sizes=[1048576])])
    with pytest.raises(in_image_checksum.ChecksumEvidenceError, match="needs an algorithm"):
        in_image_checksum.load_verdicts()


def test_uncovered_without_an_algorithm_is_refused(tmp_path, monkeypatch):
    _catalog(tmp_path, monkeypatch, [
        _row(verdict="unimplemented", images_checked=0,
             method="a published algorithm ported and tested synthetically",
             basis="a published algorithm naming five images",
             limits=[], uncovered=["some other calibration"])])
    with pytest.raises(in_image_checksum.ChecksumEvidenceError, match="without one"):
        in_image_checksum.load_verdicts()
    _catalog(tmp_path, monkeypatch, [
        _row(verdict="unimplemented", images_checked=0,
             method="a published algorithm ported and tested synthetically",
             basis="a published algorithm naming five images",
             limits=[], algorithm="yamaha_mt", uncovered=["some other calibration"])])
    verdict = in_image_checksum.load_verdicts()[0]
    assert verdict.uncovered == ("some other calibration",)


def test_a_negative_size_is_refused(tmp_path, monkeypatch):
    _catalog(tmp_path, monkeypatch, [
        _row(verdict="unimplemented", images_checked=0,
             method="a published algorithm ported and tested synthetically",
             basis="a published algorithm naming five images",
             limits=[], algorithm="yamaha_mt", covers_sizes=[-1])])
    with pytest.raises(in_image_checksum.ChecksumEvidenceError, match="positive byte counts"):
        in_image_checksum.load_verdicts()


def test_the_shipped_yamaha_verdict_admits_what_it_does_not_cover():
    """The one thing that must not be lost: 'Yamaha' is not one checksum.

    ``yamaha_mt`` is verified on the MT family's 1 MiB and 896 KiB images.  The
    Aerox calibration is also 1 MiB and is *refused* by that very rule, so the
    registry has to say so out loud rather than let the size imply coverage.
    """
    verdict = in_image_checksum.verdict_for("yamaha_kline_research")
    assert verdict is not None and verdict.algorithm == "yamaha_mt"
    assert 1048576 in verdict.covers_sizes
    assert verdict.uncovered, "the Aerox case must be recorded as uncovered"
    assert any("Aerox" in item for item in verdict.uncovered)


def test_the_yamaha_rule_refuses_an_image_without_its_software_id_trailer():
    """The mechanism behind the entry above, exercised on synthetic bytes."""
    from guzzionboard import ecu_image_checksums

    # Refusal is reported as None (no verdict at all because there is no trailer),
    # not as False: the rule never got as far as summing anything.
    image = b"\x00" * (1024 * 1024)
    assert ecu_image_checksums.verify_yamaha_mt(image) is None
    # 0xFF fill at the end is the Aerox shape; there is no ID to gate on.
    assert ecu_image_checksums.verify_yamaha_mt(image[:-24] + b"\xff" * 24) is None


def test_checksum_workbench_does_not_claim_implemented_families_are_missing():
    """Implemented workstation families must not be labelled unverified or unimplemented."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    js = (root / "web/checksum-workbench.js").read_text(encoding="utf-8")
    assert "Not verified here." not in js
    assert "not implemented here" not in js.lower()
    assert "/api/tools/ecu-checksum" in js
    assert "ecu-checksum" in js
