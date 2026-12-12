"""Integration and archive regressions for imported Biketune research."""
import io
import json
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_checksum_panel_is_offline_and_loaded():
    html = (ROOT / 'web/index.html').read_text()
    js = (ROOT / 'web/frame-checksum-research.js').read_text()
    assert 'id="frameChecksumResearch"' in html
    assert 'src="frame-checksum-research.js"' in html
    assert 'or validate an ECU image' in js
    assert all(word not in js for word in ('fetch(', 'XMLHttpRequest', 'localStorage', 'WebSocket'))


def test_hunt_scans_synthetic_nested_bundle(tmp_path):
    apk = io.BytesIO()
    with zipfile.ZipFile(apk, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('assets/index.android.bundle', 'x' * 800 + ' signCodingBlocks checksum ' + 'x' * 800)
    package = tmp_path / 'fixture.xapk'
    with zipfile.ZipFile(package, 'w', zipfile.ZIP_DEFLATED) as archive:
        archive.writestr('base.apk', apk.getvalue())
    result = subprocess.run(['node', 'scripts/biketune-checksum-hunt.mjs', str(package), '--json'],
                            cwd=ROOT, capture_output=True, text=True, check=True)
    report = json.loads(result.stdout)
    assert len(report['archives']) == 2
    assert report['by_signal']['coding-checksum'] == 1
    assert report['by_signal']['coding-block'] == 1
    assert 'base.apk!/assets/index.android.bundle' in report['hits'][0]['file']
