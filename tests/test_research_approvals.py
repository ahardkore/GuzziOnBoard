"""A synthetic-scope approval can only ever approve synthetic-scope things."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from guzzionboard import physical_validation, research_approvals
from guzzionboard.catalog import ECU_DIR, load_catalog

APPROVALS = Path(__file__).resolve().parents[1] / "guzzionboard" / "catalog" / "synthetic_approvals.json"


def document() -> dict:
    return json.loads(APPROVALS.read_text())


def test_the_document_loads_and_states_its_scope():
    loaded = research_approvals.load()
    assert loaded["schema"] == research_approvals.SCHEMA
    assert loaded["kind"] == research_approvals.KIND
    assert loaded["write_authorization"] == "refused"
    assert loaded["disclaimer"].startswith("APPROVED FOR SYNTHETIC-OFFLINE USE ONLY")
    assert "not fitment" in loaded["disclaimer"]


def test_every_family_names_a_real_gate_and_what_was_not_tested():
    for row in research_approvals.families():
        assert row["not_tested"], row["family"]
        assert any(term in " ".join(row["not_tested"]).lower()
                   for term in ("ecu", "recovery", "physical", "transport")), row["family"]
        gate = row["offline_evidence"]["gate"]
        assert gate.endswith(".py") and (Path(__file__).resolve().parents[1] / gate).is_file(), gate
        assert row["offline_evidence"]["result"].strip()


def test_listed_profiles_exist_and_never_gain_write_support():
    catalog = load_catalog()
    approved = {profile for row in research_approvals.families() for profile in row["profiles"]}
    assert approved, "the approval has to name at least one catalog profile"
    assert approved <= set(catalog.ecus)
    for profile_id in sorted(approved):
        assert catalog.ecu(profile_id).memory.get("write_supported") is not True, profile_id


def test_named_modules_ship_with_the_package():
    shipped = {path.stem for path in (APPROVALS.parents[1]).glob("*.py")}
    for row in research_approvals.families():
        assert set(row["modules"]) <= shipped, row["family"]


@pytest.mark.parametrize("change", [
    {"kind": "physical"},
    {"write_authorization": "granted"},
    {"write_authorization": "synthetic"},
    {"disclaimer": "trusted"},
    {"scope": ""},
    {"schema": "something-else"},
    {"approved_at": "now"},
])
def test_a_document_that_oversteps_synthetic_scope_is_refused(change):
    body = document()
    body.update(change)
    if change.get("disclaimer") == "trusted":
        body["disclaimer"] = "x" * 200  # long but says nothing about synthetic scope
    with pytest.raises(research_approvals.ApprovalError):
        research_approvals.validate(body)


def test_extra_keys_and_unknown_references_are_refused():
    body = document()
    body["physical_validation"] = {"kind": "real-ecu", "result": "pass"}
    with pytest.raises(research_approvals.ApprovalError):
        research_approvals.validate(body)
    for change in ({"profiles": ["not_a_profile"]}, {"modules": ["no_such_module"]},
                   {"not_tested": []}, {"treated_with": []},
                   {"offline_evidence": {"gate": "x.py"}}):
        body = document()
        body["families"][0] = {**body["families"][0], **change}
        with pytest.raises(research_approvals.ApprovalError):
            research_approvals.validate(body)


def test_a_missing_document_is_an_error_not_an_empty_approval(tmp_path):
    with pytest.raises(research_approvals.ApprovalError):
        research_approvals.load(tmp_path / "missing.json")


def test_the_physical_registry_cannot_ingest_a_synthetic_approval():
    # A synthetic approval has no route into the registry that unlocks real
    # hardware: its kind is not admissible there.
    with pytest.raises(physical_validation.PhysicalValidationError):
        physical_validation.validate_manifest({
            "schema": physical_validation.SCHEMA, "kind": "synthetic-offline",
            "result": "pass", "id": "synthetic-approval",
        })


def test_describe_carries_the_disclaimer_and_the_refusal():
    for family in ("buell-ddfi", "honda-a01", "marelli", "7sm", "buell_ddfi"):
        report = research_approvals.approval_for(family)
        assert report is not None, family
        assert report["state"] == research_approvals.STATE
        assert report["write_authorization"] == "refused"
        assert "SYNTHETIC" in report["disclaimer"]
    assert research_approvals.approval_for("not_a_profile") is None
