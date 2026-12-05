"""Browser research arithmetic remains pinned to the original offline evidence."""
from __future__ import annotations

import importlib.util
import json
import random
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def test_browser_math_matches_research_transcription():
    if not shutil.which("node"):
        pytest.skip("Node.js is required for browser arithmetic tests")
    spec = importlib.util.spec_from_file_location("marelli_evidence", ROOT / "reports/marelli-security/seed_key.py")
    evidence = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(evidence)
    algorithms = {
        "7sm-1": lambda seed: evidence.key_from_seed(seed, 1),
        "7sm-2": lambda seed: evidence.key_from_seed(seed, 2),
        "miug3-writer": evidence.miug3_key_from_seed,
        "5x": evidence.five_x_key_from_seed,
        "mbc1-reader": evidence.mbc1_reader_key_from_seed,
    }
    rng = random.Random(0x7A11)
    seeds = [bytes.fromhex(s) for s in ("00000000", "ffffffff", "12345678", "80008000")]
    seeds += [rng.randbytes(4) for _ in range(1000)]
    cases = [{"seed": seed.hex(), "variant": variant} for variant in algorithms for seed in seeds]
    expected = [algorithms[case["variant"]](bytes.fromhex(case["seed"])).hex() for case in cases]
    run = subprocess.run(["node", "tests/marelli-research-harness.cjs"], cwd=ROOT,
                         input=json.dumps(cases), text=True, capture_output=True, check=True)
    assert json.loads(run.stdout) == expected


def test_panel_is_discoverable_and_explicitly_offline():
    html = (ROOT / "web/index.html").read_text()
    panel = html.split('id="marelliResearchPanel"', 1)[1].split('</article>', 1)[0]
    assert 'data-tool-cat="calibration" data-tool-brand="general"' in panel
    assert 'id="marelli15xDecoded"' in panel
    assert 'Never use these results as flashing authorization' in panel
    assert 'No ECU communication' in panel
    assert '<script src="marelli-research.js"></script>' in html
    assert "selector: '#marelliResearchPanel'" in (ROOT / "web/help-content.js").read_text()
    js = (ROOT / "web/marelli-research.js").read_text()
    for forbidden in ('fetch(', 'XMLHttpRequest', 'localStorage', 'gobDesktop', 'createObjectURL'):
        assert forbidden not in js


def test_browser_panel_interactions():
    if not shutil.which("node"):
        pytest.skip("Node.js is required for browser interaction tests")
    subprocess.run(["node", "tests/marelli-research-ui.cjs"], cwd=ROOT, check=True)


def test_evidence_bundle_is_current_complete_and_text_only():
    spec = importlib.util.spec_from_file_location("marelli_bundle", ROOT / "scripts/build_marelli_evidence.py")
    builder = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(builder)
    bundle_path = ROOT / "web/marelli-evidence.json"
    assert bundle_path.read_text(encoding="utf-8") == builder.build()
    bundle = json.loads(bundle_path.read_text(encoding="utf-8"))
    files = {item["name"]: item for item in bundle["files"]}
    assert {"COVERAGE.md", "MIUG3-orchestration.md", "59m-security-flow.md",
            "15x-file-preparation.md", "seed_key.py", "expanded-provenance.json",
            "verify_7sm_program_loop.py"} <= files.keys()
    assert len(files) > 150
    assert all(Path(name).suffix in {".md", ".json", ".txt", ".py"} for name in files)
    assert all(len(item["sha256"]) == 64 for item in files.values())
    html = (ROOT / "web/index.html").read_text()
    assert '<script src="marelli-evidence.js"></script>' in html
    viewer = (ROOT / "web/marelli-evidence.js").read_text()
    assert 'out.textContent = selected ? selected.text' in viewer
    assert 'innerHTML' not in viewer


def test_evidence_viewer_interactions():
    if not shutil.which("node"):
        pytest.skip("Node.js is required for browser interaction tests")
    subprocess.run(["node", "tests/marelli-evidence-ui.cjs"], cwd=ROOT, check=True)
