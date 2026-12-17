"""The guided tuning stepper's rules, checked without a browser.

`web/tune-workflow.js` answers three questions the page cannot get wrong:

* which step may be pressed next, from a `status` payload alone;
* whether the typed acknowledgement is the exact sentence the gate compares;
* which log proposals a reviewer may turn into edits, and which are refused
  because the calibration cannot store the correction.

The first one matters because the panel is drawn from server state that a
hand-edited or stale payload could contradict. The module mirrors the server's
ordering, so a step is only ever offered when every earlier step is complete -
`tests/test_tune_readiness.py` pins the server side of the same rule.

There is no JavaScript test runner in this repo; this is the harness pattern
`tests/test_axis_weights.py` already uses.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HARNESS = Path(__file__).resolve().parent / "tune-workflow-harness.cjs"

needs_node = pytest.mark.skipif(
    shutil.which("node") is None, reason="node is not installed")


@pytest.fixture(scope="module")
def answers() -> dict:
    if shutil.which("node") is None:  # pragma: no cover - skipped below
        pytest.skip("node is not installed")
    result = subprocess.run(
        ["node", str(HARNESS)], capture_output=True, text=True, timeout=60,
        check=True,
    )
    return json.loads(result.stdout)


@needs_node
def test_no_session_offers_only_the_start_and_claims_nothing(answers):
    none = answers["described"]["none"]
    assert none["canStart"] is True
    assert none["canBuild"] is False
    assert none["states"] == ["locked"] * 5


@needs_node
def test_exactly_one_step_is_current_and_it_is_the_servers_next_step(answers):
    started = answers["described"]["started"]
    assert started["states"] == ["current", "locked", "locked", "locked", "locked"]
    source_done = answers["described"]["source_done"]
    assert source_done["states"] == ["done", "done", "current", "locked", "locked"]


@needs_node
def test_a_build_is_offered_only_after_a_review(answers):
    assert answers["described"]["source_done"]["canBuild"] is False
    assert answers["described"]["review_done"]["canBuild"] is True
    assert answers["described"]["review_done"]["next"] == "finalize"


@needs_node
def test_a_payload_cannot_unlock_a_step_the_server_would_refuse(answers):
    """`completed: ['review']` with nothing before it is not a ready build."""
    lying = answers["described"]["lying"]
    assert lying["canBuild"] is False
    # Nothing before `finalize` is done, so `finalize` cannot be `current`.
    assert lying["states"][4] != "current"
    assert lying["states"] == ["locked"] * 5


@needs_node
def test_a_built_session_reports_the_file_and_says_it_is_not_a_motorcycle(answers):
    built = answers["described"]["built"]
    assert built["next"] is None
    assert built["canBuild"] is False
    assert built["states"] == ["done"] * 5
    text = " ".join(note["text"] for note in built["notes"])
    assert "/tmp/tune.bin" in text
    assert "not a motorcycle" in text
    assert "write" not in text.lower() or "not a motorcycle" in text


@needs_node
def test_quantised_values_are_called_out_in_the_review_notes(answers):
    notes = answers["described"]["review_done"]["notes"]
    quantised = [note for note in notes if "quantised" in note["text"]]
    assert quantised, notes
    assert "1 of 2" in quantised[0]["text"]
    # The plan hash is shown so it can be compared with the server's own.
    assert any(note["kind"] == "plan" and "a" * 16 in note["text"]
               for note in notes)


@needs_node
def test_the_acknowledgement_must_match_exactly_after_trimming(answers):
    verdicts = {row["typed"].strip(): row["accepted"] for row in answers["acks"]}
    assert verdicts["I understand modified maps can damage the engine and accept responsibility"] is True
    assert verdicts["I understand modified maps can damage the engine"] is False
    assert verdicts["I understand modified maps can damage the engine and accept responsibility."] is False
    assert verdicts[""] is False


@needs_node
def test_unrepresentable_log_cells_are_counted_out_loud(answers):
    lean = answers["suggestions"]["lean"]
    assert len(lean["offered"]) == 1
    assert lean["notRepresentable"] == 2
    assert "less than one raw step" in lean["text"]
    empty = answers["suggestions"]["empty"]
    assert empty["offered"] == []
    assert "No sample landed" in empty["text"]
    assert answers["suggestions"]["missing"]["offered"] == []


@needs_node
def test_only_named_cells_become_changes(answers):
    accepted = answers["accepted"]
    assert len(accepted) == 1, accepted
    assert (accepted[0]["row"], accepted[0]["col"]) == (1, 3)
    assert accepted[0]["expected_raw"] == -29
    # The decorated fields the panel uses for display never reach the API.
    assert set(accepted[0]) == {"kind", "id", "row", "col", "expected_raw", "value"}


@needs_node
def test_a_make_with_no_definition_is_never_startable(answers):
    rows = {row["make"]: row for row in answers["readiness"]}
    assert rows["Moto Guzzi"]["startable"] is True
    assert rows["Moto Guzzi"]["editable"] is True
    assert rows["Harley-Davidson"]["startable"] is False
    assert rows["Harley-Davidson"]["editable"] is False
    assert rows["Harley-Davidson"]["firstBlocker"] == "definition"


def test_the_panel_loads_its_module_before_the_app():
    index = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert index.index("tune-workflow.js") < index.index("app.js")
    assert index.index("app.js") < index.index("app-shell.js") < index.index("app-tune-flow.js")
    assert 'id="tuneWorkflowCard"' in index


def test_the_panel_calls_only_routes_the_server_answers():
    """A panel that calls a missing route is a button that always fails."""
    app = (ROOT / "web" / "app-tune-flow.js").read_text(encoding="utf-8")
    from guzzionboard.server import ROUTES_GET, ROUTES_POST

    for route in ("/api/tune/sessions", "/api/tune/definition", "/api/tune/source",
                  "/api/tune/log-suggestions", "/api/tune/edits", "/api/tune/finalize"):
        assert f"'{route}'" in app, route
        assert route in ROUTES_POST, route
    assert "'/api/tune/readiness'" in app
    assert "/api/tune/readiness" in ROUTES_GET


def test_the_panel_says_a_build_is_a_file_not_a_motorcycle():
    app = (ROOT / "web" / "app-tune-flow.js").read_text(encoding="utf-8")
    card = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert "does not write to an ECU" in app
    assert "Nothing here writes to a motorcycle" in card


def test_the_definition_step_offers_an_authored_definition_and_says_what_it_is():
    """Readiness ships `authored_definitions`; the panel must show them apart."""
    source = (ROOT / "web" / "app-tune-flow.js").read_text(encoding="utf-8")
    assert "profile.authored_definitions" in source
    assert "(authored, not reviewed)" in source
    # The caveat is stated in the step, not left to the filename suffix.
    assert "nothing certifies the result" in source


def test_the_start_step_offers_the_makes_readiness_calls_startable():
    """The Start step's own list has to match the summary it printed above it.

    `drawStart` filtered profiles on `definitions` alone, so a make the report
    had just counted as startable (because a definition was authored here)
    produced a make with a row and no option at all: the step looked empty.
    """
    source = (ROOT / "web" / "app-tune-flow.js").read_text(encoding="utf-8")
    start = source.split("function drawStart()", 1)[1].split("async function start()", 1)[0]
    assert "(profile.definitions || []).length" in start
    assert "(profile.authored_definitions || []).length" in start, \
        "the Start dropdown must accept an authored definition too"
    assert "authored here, unreviewed" in start, "and say which options those are"
    # The counts still come from the server, never re-derived here.
    assert "row.startable" in start


def test_the_panel_reports_ecu_families_not_just_profiles():
    """A make with 8 profiles is not a make with 8 supported ECUs.

    The readiness payload carries a per-make family census where one is
    recorded; the panel has to state it, or "3 profiles, 3 tunable" reads as
    total Kawasaki coverage when one family of six can be read at all.
    """
    source = (ROOT / "web" / "app-tune-flow.js").read_text(encoding="utf-8")
    assert "function coverageSummary" in source
    assert "make.ecu_families" in source
    assert "definitions_can_be_authored" in source, "the panel must use the server's verdict"
    assert "ECU `" in source or "ECU families" in source
    # The count of families comes from the census, never from the profile list.
    assert "ecu_families.family_count" in source or "coverage.family_count" in source
