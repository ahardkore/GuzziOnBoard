"""The Kawasaki ECU-family census: complete, sourced, and allowed to say "no".

Kawasaki is the case the catalog's own structure cannot answer.  All 21175- part
numbers look alike whatever silicon is inside, and one KDS profile in this
catalog answers for 49 models spanning Denso, Mitsubishi and Keihin hardware, so
"does this project support Kawasaki's ECUs" cannot be read off the profile list.

``catalog/ecu_families/kawasaki.json`` states the census instead, and these tests
pin the three properties that make it trustworthy:

* every model the catalog carries for Kawasaki is accounted for - either placed
  in a family or explicitly listed as unresolved;
* a family that claims a dump layout names one this project actually implements,
  and a family that has none says so rather than being quietly omitted; and
* a disagreement between sources is recorded as a disagreement.  A census that
  resolves conflicts by preference is worse than no census, because it looks
  like evidence.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from guzzionboard import denso_lookup
from guzzionboard.catalog import ecu_family_document, load_catalog


@pytest.fixture(scope="module")
def census():
    document = ecu_family_document("Kawasaki")
    assert document is not None, "Kawasaki has a recorded family census"
    return document


@pytest.fixture(scope="module")
def kawasaki_models():
    catalog = load_catalog()
    return sorted({vehicle.model for vehicle in catalog.vehicles
                   if vehicle.make == "Kawasaki"})


# -- the mapping is complete ------------------------------------------------

def test_the_census_only_lists_makes_it_belongs_to(census):
    assert census["make"] == "Kawasaki"
    assert census["schema"] == "guzzionboard.ecu-families/v1"


def test_every_kawasaki_model_in_the_catalog_is_accounted_for(census, kawasaki_models):
    named = {model for family in census["families"] for model in family["models"]}
    missing = [model for model in kawasaki_models if model not in named]
    assert not missing, f"these catalog models are in no family and not unresolved: {missing}"


def test_a_model_is_placed_in_exactly_one_family(census):
    seen: dict[str, str] = {}
    for family in census["families"]:
        for model in family["models"]:
            assert model not in seen, (
                f"{model!r} is listed in both {seen.get(model)!r} and {family['id']!r}; "
                "a model that belongs to two families belongs in 'disputed'"
            )
            seen[model] = family["id"]


def test_every_disputed_model_is_named_and_explained(census):
    for dispute in census["disputed"]:
        assert dispute["models"], "a dispute without models is not a dispute"
        assert len(dispute["sources"]) >= 2, "a dispute needs at least two sources"
        assert dispute["effect"], "a dispute must say what the reader should conclude"
        for model in dispute["models"]:
            # Disputed models may be absent from every family, or listed under the
            # family the primary source supports - but they must be one of those.
            families = [f["id"] for f in census["families"] if model in f["models"]]
            assert families in ([], ["mitsubishi_mh8xxx"]) or dispute["claim"] == "ECU family"


def test_the_unresolved_family_carries_no_evidence_it_does_not_have(census):
    unresolved = next(f for f in census["families"] if f["id"] == "unresolved")
    assert unresolved["hardware"] is None
    assert unresolved["evidence"] == []
    assert unresolved["dump_layout"] is None


# -- a family's claims match the code ---------------------------------------

def test_a_family_that_claims_a_dump_layout_names_one_that_exists(census):
    claimed = [f for f in census["families"] if f["dump_layout"]]
    assert claimed, "at least one family should have a readable layout by now"
    for family in claimed:
        assert family["dump_layout"] == "denso-lookup", (
            f"{family['id']} claims a layout this project does not implement"
        )
        assert hasattr(denso_lookup, "describe")
        assert family["evidence"], "a claimed layout must cite its evidence"


def test_every_family_states_what_it_cannot_do(census):
    for family in census["families"]:
        assert family["limits"], f"{family['id']} claims support with no stated limits"
        assert family["confidence"] in {
            "source-reported", "vendor-listed", "unknown",
        }, f"{family['id']} has an unclassified confidence"


def test_no_family_claims_a_checksum_this_project_cannot_calculate(census):
    """The catalog refuses an invented checksum; so must the census."""
    for family in census["families"]:
        assert family["checksum"] in {"not established", "in-image", "program-frame"}, (
            f"{family['id']} claims checksum {family['checksum']!r}"
        )
        if family["checksum"] != "not established":
            # Nothing here implements a Kawasaki checksum yet; if that changes the
            # claim needs a provider, and this assertion is the reminder.
            from guzzionboard import ecu_image_checksums

            assert any("kawasaki" in name.lower() or "denso" in name.lower()
                       for name in ecu_image_checksums.REPAIRERS), (
                f"{family['id']} claims a checksum with no repairer behind it"
            )


def test_the_census_names_the_hardware_split_it_exists_to_explain(census):
    """The point of the document: one part-number prefix, three silicon vendors."""
    hardware = {family["hardware"] for family in census["families"] if family["hardware"]}
    assert {"Denso", "Mitsubishi Electric"} <= hardware
    prefixes = {tuple(family["part_prefixes"]) for family in census["families"]
                if family["part_prefixes"]}
    assert prefixes == {("21175-",)}, "Kawasaki's prefix is shared by every ECU"


def test_the_census_is_json_serialisable_and_stable(census):
    again = ecu_family_document("Kawasaki")
    assert json.dumps(census["families"], sort_keys=True) == json.dumps(
        again["families"], sort_keys=True)
    assert census["path"].endswith("ecu_families/kawasaki.json")


def test_a_make_with_no_recorded_census_says_so_instead_of_guessing():
    assert ecu_family_document("Moto Guzzi") is None
    assert ecu_family_document("Kawasaki") is not None


# -- the census is carried by the readiness report --------------------------

def test_readiness_carries_the_census_beside_the_profile_list():
    """Three profiles and three supported ECUs are different claims."""
    from guzzionboard import tune_readiness

    row = tune_readiness.make_readiness("Kawasaki")
    coverage = row["ecu_families"]
    assert coverage is not None and coverage["recorded"] is True
    assert coverage["family_count"] == 7
    assert any(f["id"] == "denso_68hc916_zx12r" for f in coverage["families"])
    assert coverage["with_readable_dump"] == 1, (
        "one family has a public dump layout; the rest must not be counted")
    supported = [f for f in coverage["families"] if f["definitions_can_be_authored"]]
    assert [f["id"] for f in supported] == ["denso_superh_2000s"]
    assert coverage["models_covered_by_a_readable_dump"] == sum(
        len(f["models"]) for f in supported)
    assert coverage["unresolved_models"], "unresolved models are carried, not hidden"
    assert len(coverage["disputed"]) == 2


def test_a_make_with_no_census_reports_none_rather_than_zero_coverage():
    """``None`` means "not recorded"; ``0`` would read as "nothing supported"."""
    from guzzionboard import tune_readiness

    assert tune_readiness.make_readiness("Moto Guzzi")["ecu_families"] is None


def test_the_report_stays_json_serialisable_with_the_census_attached():
    import json

    from guzzionboard import tune_readiness

    payload = tune_readiness.readiness_report()
    json.dumps(payload)
    kawasaki = next(m for m in payload["makes"] if m["make"] == "Kawasaki")
    assert kawasaki["ecu_families"]["family_count"] == 7


def test_a_calibration_lead_is_not_a_second_placement(census, kawasaki_models):
    """Diagnostics evidence places a model; a vendor lead about its image does not.

    Four models would otherwise appear under two families - "the KDS profile
    answers for it" and "a vault catalogues its image as Keihin/Denso" are
    different claims. Only one may decide placement.
    """
    placed = {model: family["id"] for family in census["families"]
              for model in family["models"]}
    for family in census["families"]:
        for lead in family.get("leads") or ():
            assert lead not in family["models"], (
                f"{lead!r} is both placed in and a lead of {family['id']!r}")
            assert lead in placed, f"{lead!r} is a lead but placed nowhere"
            assert family.get("leads_note"), (
                f"{family['id']} lists leads without saying what they are")
    assert set(kawasaki_models) >= {
        lead for family in census["families"] for lead in family.get("leads") or ()
    }


def test_the_census_records_the_memory_path_this_project_does_not_use(census):
    """A 0x23 read exists in a source; the census has to say it is not evidenced here.

    uronour's tool implements ReadMemoryByAddress for its Suzuki target and
    states it does not work on a Kawasaki ECU outside boot/flash mode. Recording
    the absence is the point: a future reader must not assume a K-Line memory
    read is available because a KDS session is.
    """
    mitsubishi = next(f for f in census["families"]
                      if f["id"] == "mitsubishi_mh8xxx")
    joined = " ".join(mitsubishi["evidence"])
    assert "ReadMemoryByAddress" in joined or "0x23" in joined
    assert "does not work outside boot/flash mode" in joined
    # And nothing in the census claims a memory read for any family.
    for family in census["families"]:
        assert "memory read" not in " ".join(family.get("evidence") or []).lower() \
            or "no memory read" in " ".join(family.get("evidence") or []).lower()
