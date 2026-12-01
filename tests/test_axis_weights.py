"""The live trace's axis answer, and the three failures it used to merge.

Before this module, the map live trace reported one thing for three unrelated
problems: "received values outside their defined axes". A reader whose axis
labels are not numbers (a static LABEL axis, an empty label) was told to look
at their value, which is the wrong thing to fix. `web/axis-weights.js` answers
with a status, and `web/app.js` names each cause.

There is no JavaScript test runner in this repo; the harness pattern is the
one `test_demo_mode.py` and `test_kmsk16.py` already use.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HARNESS = Path(__file__).resolve().parent / "axis-weights-harness.mjs"

needs_node = pytest.mark.skipif(
    shutil.which("node") is None, reason="node is not installed")


@pytest.fixture(scope="module")
def answers() -> list[dict]:
    if shutil.which("node") is None:  # pragma: no cover - skipped below
        pytest.skip("node is not installed")
    result = subprocess.run(
        ["node", str(HARNESS)], capture_output=True, text=True, timeout=60,
        check=True,
    )
    return json.loads(result.stdout)


def answer(rows: list[dict], labels: list, value: float) -> dict:
    for row in rows:
        if row["labels"] == labels and row["value"] == value:
            return row
    raise AssertionError(f"the harness asked no question about {labels} at {value}")


@needs_node
def test_a_value_on_a_breakpoint_is_that_cell(answers):
    row = answer(answers, [0, 100, 200], 100)
    assert row["status"] == "exact"
    assert row["parts"] == [{"index": 1, "weight": 1}]


@needs_node
@pytest.mark.parametrize("labels,value", [
    ([0, 100, 200], 150),   # ascending
    ([200, 100, 0], 150),   # descending axes are common in BIN tables
    ([0, 1], 0.5),
    ([-20, -10], -15),      # negative breakpoints survive the string test
])
def test_a_value_between_breakpoints_splits_the_weight(answers, labels, value):
    row = answer(answers, labels, value)
    assert row["status"] == "between"
    first, second = [part["index"] for part in row["parts"]]
    assert second == first + 1, "weights sit on two neighbouring cells"
    assert min(labels[first], labels[second]) <= value <= max(labels[first], labels[second])
    assert row["weightSum"] == pytest.approx(1.0)
    assert {round(part["weight"], 6) for part in row["parts"]} == {0.5}


@needs_node
def test_weights_sum_to_one_and_stay_positive(answers):
    for row in answers:
        if row["status"] not in {"exact", "between"}:
            assert row["parts"] == [], f"{row['labels']} carried weights"
            continue
        assert row["weightSum"] == pytest.approx(1.0), row["labels"]
        assert row["minWeight"] >= 0, row["labels"]


@needs_node
@pytest.mark.parametrize("labels,value", [
    ([0, 100, 200], 250),
    ([0, 100, 200], -5),
    ([5], 6),
])
def test_a_value_past_the_end_is_outside_not_non_numeric(answers, labels, value):
    row = answer(answers, labels, value)
    assert row["status"] == "outside"
    assert row["parts"] == []
    assert "outside the axis range" in row["detail"]


@needs_node
@pytest.mark.parametrize("labels,value", [
    (["0", "A", "F"], 1),          # a LABEL axis, or a draft definition
    (["", "10"], 5),               # an empty label
    (["0x10", "0x20"], 16),        # Number("0x10") is 16: nobody wrote that
    ([], 0),                       # no labels at all
])
def test_labels_that_are_not_numbers_are_named_as_such(answers, labels, value):
    row = answer(answers, labels, value)
    assert row["status"] == "non-numeric"
    assert row["parts"] == []


@needs_node
def test_the_offending_label_is_quoted(answers):
    assert '"A"' in answer(answers, ["0", "A", "F"], 1)["detail"]


@needs_node
def test_a_non_monotonic_axis_refuses_to_guess(answers):
    """0, 200, 100 brackets 150 on three pairs; any pick would be invented."""
    row = answer(answers, [0, 200, 100], 150)
    assert row["status"] == "unordered"
    assert row["parts"] == []
    assert "not monotonic" in row["detail"]


@needs_node
def test_duplicate_breakpoints_do_not_divide_by_zero(answers):
    row = answer(answers, [0, 0, 100], 50)
    assert row["status"] == "between"
    assert row["weightSum"] == pytest.approx(1.0)
    flat = answer(answers, [5, 5], 5)
    assert flat["status"] == "exact"
    assert flat["parts"] == [{"index": 0, "weight": 1}]


@needs_node
def test_a_single_cell_axis_is_exact_only_at_its_own_value(answers):
    assert answer(answers, [5], 5)["status"] == "exact"
    assert answer(answers, [5], 6)["status"] == "outside"


def test_the_page_loads_the_module_before_the_app():
    index = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    assert 'src="axis-weights.js"' in index
    assert index.index('src="axis-weights.js"') < index.index('src="app.js"')


def test_the_live_trace_actually_uses_it():
    """Loaded but unused is a feature that quietly died."""
    app = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
    assert "AxisWeights.of(" in app
    for status in ("non-numeric", "unordered", "outside"):
        assert f"'{status}'" in app, status
    # The three causes must stay distinguishable in the sentence a reader sees.
    assert "not numbers" in app
    assert "not monotonic" in app
