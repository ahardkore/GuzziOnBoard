"""Invariants on the GitHub workflows themselves.

The first guard is shape: a workflow accidentally concatenated with another
would carry two `on:` or two `jobs:` keys, and GitHub reads only one of them.
The second is spend: a `push:` trigger with no filter re-runs the whole matrix
for every branch push, on the same commit a pull request already covers.
"""
from pathlib import Path

WORKFLOWS = Path(__file__).resolve().parents[1] / ".github" / "workflows"


def test_workflows_have_one_top_level_mapping_each():
    for path in WORKFLOWS.glob("*.yml"):
        content = path.read_text(encoding="utf-8")
        for key in ("name:", "on:", "jobs:"):
            assert sum(line.startswith(key) for line in content.splitlines()) == 1, (path, key)


def test_ci_uses_node_22_for_worker_and_browser_tests():
    content = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8")
    assert "node-version: '22'" in content
    assert "pytest -q" in content
    assert "npx playwright test" in content


def test_python_test_jobs_install_virtual_can_dependency():
    for name in ("ci.yml", "desktop-build.yml"):
        assert "pip install -e '.[dev,hardware]'" in (WORKFLOWS / name).read_text(encoding="utf-8")


def test_desktop_release_jobs_bundle_hardware_dependencies():
    workflow = (WORKFLOWS / 'desktop-build.yml').read_text(encoding='utf-8')
    for name in ('windows', 'linux'):
        # Job ordering can evolve; isolate each top-level job by indentation.
        import re
        match = re.search(rf'^  {name}:\n(?:(?!^  [a-zA-Z0-9_-]+:).)*', workflow, re.M | re.S)
        assert match, name
        job = match.group()
        assert 'pyserial python-can' in job
        assert 'packaging/build.py --hardware ' in job
    mac = workflow.split('\n  macos:', 1)[1]
    assert 'pyserial python-can' in mac
    assert 'packaging/build.py --hardware ' in mac

def _trigger_block(lines):
    """The lines belonging to the top-level `on:` mapping, and only those."""
    start = next(i for i, line in enumerate(lines) if line.rstrip() == "on:")
    block = []
    for line in lines[start + 1:]:
        stripped = line.strip()
        if stripped and not line[0].isspace() and not stripped.startswith("#"):
            break  # a sibling top-level key: permissions:, jobs:, ...
        block.append(line)
    return block


def _push_filters(block):
    """The `branches:`/`tags:` lines under `on: push:`, or None if absent."""
    at = next((i for i, line in enumerate(block) if line.rstrip() == "  push:"), None)
    if at is None:
        return None
    filters = []
    for line in block[at + 1:]:
        if line.startswith("    ") and line.strip():
            filters.append(line.strip())
        elif line.strip():
            break  # `  pull_request:` and friends are siblings, not children
    return filters


def test_no_push_trigger_is_left_unscoped():
    """A bare `push:` runs the matrix twice for one commit, and buys nothing.

    Both copies attach to the same SHA, so the second is not extra confidence -
    it is a slower copy of the same answer, and it holds the pull request in
    mergeStateStatus UNSTABLE until it finishes even with every pull-request
    check green. PRs #58 and #59 both hit that; each time the only pending item
    was the push-event copy of `CI - tests` on the identical SHA. Measured over
    the most recent 100 runs, ci.yml spent 9.6 hours of wall-clock on 28 such
    duplicates.

    `push:` is still wanted, but scoped: to main, so merged code is verified on
    its way in, and to release tags. A branch gets CI from a draft pull request.
    """
    seen = {}
    for path in sorted(WORKFLOWS.glob("*.yml")):
        filters = _push_filters(_trigger_block(path.read_text(encoding="utf-8").splitlines()))
        if filters is not None:
            seen[path.name] = filters
    # Without this the loop can pass vacuously if the parse ever stops matching.
    assert seen, "no workflow reported a push trigger; the parse is broken"
    for name, filters in seen.items():
        assert filters, f"{name}: `on: push:` has no branches or tags filter"
        assert any(f.startswith(("branches:", "tags:")) for f in filters), (
            f"{name}: `on: push:` is scoped to {filters}, not to branches or tags"
        )


def test_ci_still_runs_for_main_and_for_release_tags():
    """Scoping must not drop the two push runs that are actually wanted."""
    filters = _push_filters(
        _trigger_block((WORKFLOWS / "ci.yml").read_text(encoding="utf-8").splitlines())
    )
    assert filters is not None
    assert "branches: [main]" in filters
    assert "tags: ['v*']" in filters
