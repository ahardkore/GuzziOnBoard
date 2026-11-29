"""The recommendation-package validator: third-party input, strictly read.

A package is a stranger's claim about how to change a motorcycle's calibration,
dropped as JSON into ``~/.guzzionboard/recommendations``. Nothing here is
trusted, so every field is required, types are checked and provenance has to be
inspectable: a claim without a URL and a rationale is not evidence.

The module is mostly a long series of refusals, and a refusal is only worth
something if it fires. Each test below is one refusal, with the message it is
supposed to produce.
"""
from __future__ import annotations

import copy
import json
import re

import pytest

from guzzionboard import recommendations
from guzzionboard.recommendations import (
    SCHEMA,
    RecommendationPackageError,
    load_packages,
    validate_package,
)

DIGEST = "a" * 64


def package(**overrides) -> dict:
    """A minimal *valid* package; each test breaks exactly one thing."""
    base = {
        "schema": SCHEMA,
        "id": "griso-stage1",
        "version": "1.2.3",
        "title": "Griso stage one",
        "license": "CC-BY-4.0",
        "maintainers": [{"name": "Bench", "url": "https://example.com/bench"}],
        "fitment": {
            "ecu_family": "IAW 5AM",
            "motorcycle": "Griso 1200 8V",
            "hardware": "IAW5AMHW610",
            "configuration": "stock airbox, stock exhaust",
        },
        "xdf": {"filename": "5AM.xdf", "sha256": DIGEST},
        "evidence": [{
            "title": "Dyno sheet",
            "url": "https://example.com/dyno",
            "rationale": "measured on the same motorcycle",
        }],
        "changes": [{
            "kind": "table", "id": "main fuel", "row": 1, "col": 2,
            "expected_raw": 100, "value": 105.5,
        }],
        "validation": {},
    }
    base.update(overrides)
    return base


def broken(mutate) -> dict:
    value = copy.deepcopy(package())
    mutate(value)
    return value


def test_a_complete_package_normalises_and_stays_unendorsed():
    result = validate_package(package(), path="/tmp/x.json")
    assert result["schema"] == SCHEMA
    assert result["status"] == "user-supplied-unendorsed"
    assert result["path"] == "/tmp/x.json"
    assert result["changes"] == [{
        "kind": "table", "id": "main fuel", "row": 1, "col": 2,
        "expected_raw": 100, "value": 105.5,
    }]
    # Absent validation is reported as absent, not as a pass.
    assert result["validation"]["real_ecu"] == {"status": "not-provided", "evidence": []}
    assert result["validation"]["dyno"] == {"status": "not-provided", "evidence": []}


@pytest.mark.parametrize("mutate,message", [
    (lambda p: p.update(schema="something/else"), "schema must be"),
    (lambda p: p.update(id="GRISO"), "lowercase package identifier"),
    (lambda p: p.update(id="x"), "lowercase package identifier"),
    (lambda p: p.update(version="1.2"), "semantic version"),
    (lambda p: p.update(version="one.two.three"), "semantic version"),
    (lambda p: p.update(maintainers=[]), "at least one maintainer"),
    (lambda p: p.update(maintainers=["bench"]), "must be an object"),
    (lambda p: p["maintainers"][0].update(url="ftp://example.com/x"),
     "inspectable HTTP(S) URL"),
    (lambda p: p.pop("fitment"), "fitment is required"),
    (lambda p: p["fitment"].update(configuration="stock"), "fitment configuration"),
    (lambda p: p.pop("xdf"), "xdf identity is required"),
    (lambda p: p["xdf"].update(filename="5AM.bin"), ".xdf filename"),
    (lambda p: p["xdf"].update(sha256="abc"), "64-hex SHA-256"),
    (lambda p: p.update(evidence=[]), "at least one evidence source"),
    (lambda p: p["evidence"].append("https://example.com"), "evidence 1 must be an object"),
    (lambda p: p["evidence"][0].update(sha256="zz"), "evidence 0 SHA-256 is invalid"),
    (lambda p: p["evidence"][0].update(rationale="because"), "evidence 0 rationale"),
    (lambda p: p["evidence"][0].pop("url"), "evidence 0 URL is required"),
    (lambda p: p.update(changes=[]), "at least one explicit change"),
    (lambda p: p["changes"][0].update(kind="vibes"), "invalid kind"),
    (lambda p: p["changes"][0].pop("id"), "change 0 id is required"),
])
def test_a_package_that_cannot_be_inspected_is_refused(mutate, message):
    with pytest.raises(RecommendationPackageError, match=re.escape(message)):
        validate_package(broken(mutate))


def test_a_patch_change_needs_hex_and_a_boolean():
    def as_patch(change):
        change.clear()
        change.update({"kind": "patch", "id": "speed limiter",
                       "expected_hex": ["00ff"], "value": True})

    good = broken(lambda p: as_patch(p["changes"][0]))
    result = validate_package(good)
    assert result["changes"][0]["expected_hex"] == ["00ff"]
    assert result["changes"][0]["value"] is True

    for bad in ({"expected_hex": [], "value": True},
                {"expected_hex": ["0"], "value": True},
                {"expected_hex": ["00ff"], "value": 1}):
        value = broken(lambda p: as_patch(p["changes"][0]))
        value["changes"][0].update(bad)
        with pytest.raises(RecommendationPackageError):
            validate_package(value)


@pytest.mark.parametrize("expected_raw", [-1, 1.5, True, None, "many"])
def test_a_flag_needs_a_non_negative_integer(expected_raw):
    value = broken(lambda p: p["changes"][0].update(
        kind="flag", id="idle trim", expected_raw=expected_raw, value=True))
    with pytest.raises(RecommendationPackageError, match="non-negative integer"):
        validate_package(value)


@pytest.mark.parametrize("field,value", [
    ("expected_raw", float("inf")),
    ("expected_raw", True),
    ("value", float("nan")),
    ("value", True),
])
def test_a_numeric_change_needs_finite_numbers(field, value):
    def mutate(p):
        p["changes"][0]["kind"] = "constant"
        p["changes"][0].pop("row", None)
        p["changes"][0].pop("col", None)
        p["changes"][0][field] = value
    with pytest.raises(RecommendationPackageError, match="finite expected_raw"):
        validate_package(broken(mutate))


def test_a_table_needs_an_integer_cell():
    for patch in ({"row": -1}, {"col": "left"}, {"row": None}):
        value = broken(lambda p: p["changes"][0].update(patch))
        with pytest.raises(RecommendationPackageError):
            validate_package(value)


def test_an_axis_change_needs_a_side_and_an_index():
    def as_axis(change):
        change.pop("row", None)
        change.pop("col", None)
        change.update(kind="axis", axis="x", index=3)

    result = validate_package(broken(lambda p: as_axis(p["changes"][0])))
    assert result["changes"][0]["axis"] == "x"
    assert result["changes"][0]["index"] == 3

    for patch in ({"axis": "z"}, {"index": -1}, {"index": None}):
        value = broken(lambda p: as_axis(p["changes"][0]))
        value["changes"][0].update(patch)
        with pytest.raises(RecommendationPackageError):
            validate_package(value)


def test_two_changes_to_the_same_byte_are_refused():
    def duplicate(p):
        p["changes"].append(copy.deepcopy(p["changes"][0]))
    with pytest.raises(RecommendationPackageError, match="duplicates another change"):
        validate_package(broken(duplicate))


def test_a_validation_claim_without_evidence_is_refused():
    value = broken(lambda p: p.update(validation={"dyno": {"status": "reported"}}))
    with pytest.raises(RecommendationPackageError, match="without evidence URLs"):
        validate_package(value)

    value = broken(lambda p: p.update(validation={"dyno": {"status": "maybe"}}))
    with pytest.raises(RecommendationPackageError, match="validation.dyno.status"):
        validate_package(value)

    value = broken(lambda p: p.update(validation={"dyno": {
        "status": "reported", "evidence": ["https://example.com/sheet"]}}))
    assert validate_package(value)["validation"]["dyno"]["status"] == "reported"


def test_loading_a_directory_separates_the_good_from_the_bad(tmp_path):
    (tmp_path / "good.json").write_text(json.dumps(package()), encoding="utf-8")
    (tmp_path / "broken.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "wrong-schema.json").write_text(
        json.dumps(package(schema="other")), encoding="utf-8")
    # Same id and version as the good one, in a different file: the second file
    # is refused rather than silently shadowing or double-listing the first.
    (tmp_path / "duplicate.json").write_text(json.dumps(package()), encoding="utf-8")

    packages, errors = load_packages(tmp_path)
    assert [p["id"] for p in packages] == ["griso-stage1"]
    assert packages[0]["package_sha256"]
    assert len(errors) == 3
    joined = " ".join(error["error"] for error in errors)
    assert "Expecting property name" in joined or "not json" in joined
    assert "duplicate package" in joined


def test_a_missing_directory_is_not_an_error(tmp_path):
    assert load_packages(tmp_path / "absent") == ([], [])


def test_the_default_directory_is_under_the_user_profile():
    assert recommendations.PACKAGE_DIR.name == "recommendations"
    assert ".guzzionboard" in str(recommendations.PACKAGE_DIR)
