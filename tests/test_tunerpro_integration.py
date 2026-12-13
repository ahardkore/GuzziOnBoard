"""End-to-end, data-only use of the uploaded TunerPro inspection patch."""
from __future__ import annotations

import base64
import hashlib
import http.client
import json
import shutil
import subprocess
import threading
import zipfile
from dataclasses import asdict
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from guzzionboard import tunerpro
from guzzionboard.http_policy import guard_for_bind
from guzzionboard.server import Api, make_handler
from guzzionboard.workstation import Workstation

ROOT = Path(__file__).resolve().parents[1]
PACK = ROOT / "MTX-TPPlugins_Pack_u1J2.zip"


def body(kind, data):
    return {"kind": kind, "data_base64": base64.b64encode(data).decode("ascii")}


def test_each_vendor_plugin_inspects_in_memory_without_execution(tmp_path):
    if not PACK.exists():
        pytest.skip("Vendor pack not in checkout")
    api = Api(Workstation(record=False))
    with zipfile.ZipFile(PACK) as archive:
        dlls = [name for name in archive.namelist() if name.lower().endswith('.dll')]
        assert len(dlls) == 11
        for name in dlls:
            data = archive.read(name)
            path = tmp_path / 'plugin.dll'
            path.write_bytes(data)
            expected = asdict(tunerpro.inspect_checksum_abi(path))
            expected['path'] = 'uploaded.dll'
            expected['has_tp_factory_abi'] = tunerpro.inspect_pe_exports(path).has_tp_factory_abi
            status, response = api.post_tools_tunerpro(body('plugin', data))
            assert status == 200
            assert response['result'] == expected
            assert response['sha256'] == hashlib.sha256(data).hexdigest()
            assert 'no plug-in execution' in response['note']


def test_adx_and_refusals():
    api = Api(Workstation(record=False))
    xml = b'<ADXFORMAT version="1"><ADXHEADER><title>Test</title></ADXHEADER><ADXCSENDCOMMAND title="Read"><bytestring>AA BB</bytestring></ADXCSENDCOMMAND></ADXFORMAT>'
    status, response = api.post_tools_tunerpro(body('adx', xml))
    assert status == 200
    assert response['result']['header']['title'] == 'Test'
    assert response['result']['commands'] == [{'title': 'Read', 'bytestring': 'AA BB'}]
    bad_inputs = [
        {'kind': 'other', 'data_base64': 'QQ=='}, {'kind': [], 'data_base64': 'QQ=='},
        {'kind': 'adx', 'data_base64': 'not base64'}, body('adx', b''),
        body('adx', b'<XDF/>'), body('adx', b'\xff'), body('adx', b'<ADXFORMAT>'),
        body('adx', b'<!DOCTYPE ADXFORMAT [<!ENTITY a "hi">]><ADXFORMAT>&a;</ADXFORMAT>'),
        body('adx', '<ADXFORMAT/>'.encode('utf-16')), body('plugin', b'not a dll'),
        body('plugin', b'x' * (2 * 1024 * 1024 + 1)),
    ]
    for request in bad_inputs:
        status, response = api.post_tools_tunerpro(request)
        assert status == 400 and 'error' in response


def test_http_route_respects_token_and_has_no_file_path_access():
    ws = Workstation(record=False)
    guard = guard_for_bind('0.0.0.0', token='test-token')
    server = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(ws, guard=guard))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        request_body = body('adx', b'<ADXFORMAT version="1"/>')
        def request(headers):
            conn = http.client.HTTPConnection(*server.server_address, timeout=5)
            try:
                conn.request('POST', '/api/tools/tunerpro', json.dumps(request_body),
                             headers={'Content-Type': 'application/json', **headers})
                result = conn.getresponse()
                return result.status, json.loads(result.read())
            finally:
                conn.close()
        assert request({})[0] == 403
        status, response = request({'X-GuzziOnBoard-Token': 'test-token'})
        assert status == 200 and response['result']['version'] == '1'
        assert ws.service is None
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
        ws.disconnect()


def test_browser_workflow():
    if not shutil.which('node'):
        pytest.skip('Node.js is required')
    subprocess.run(['node', 'tests/tunerpro-inspect-ui.cjs'], cwd=ROOT, check=True)


def test_complete_buell_decodes_are_available_in_ui():
    if not shutil.which('node'):
        pytest.skip('Node.js is required')
    subprocess.run(['node', 'tests/buell-full-decode-ui.cjs'], cwd=ROOT, check=True)
    html = (ROOT / 'web/index.html').read_text()
    assert 'id="buellRuntimeFull"' in html and 'id="buellImportFull"' in html


def test_rexxer_reference_is_current_and_matches_the_measured_census():
    """The index is rebuilt from the doc and pinned to the DLL's method census.

    83 getters + CalcolaChecksum + SetDLLPath + SetDLLPath_DS + two constructors
    = 88 methods, read from the shipped PWGChecksum.dll (11,782 B, sha256
    d9cb8338...). The previous 108-name table shared no name with this DLL; the
    families it claimed (get_marelli_4aa, get_bosch_motronic_5.2, ...) must stay
    out, including any that only ever existed in that table.
    """
    import importlib.util

    spec = importlib.util.spec_from_file_location('rexxer_index', ROOT / 'scripts/build_rexxer_reference.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    raw = (ROOT / 'web/rexxer-reference.json').read_text(encoding='utf-8')
    assert raw == module.build()
    data = json.loads(raw)
    assert data['getter_count'] == len(data['entries']) == 83
    assert data['method_count'] == 88
    assert len({item['name'] for item in data['entries']}) == 83
    assert data['dll']['bytes'] == 11782
    assert data['dll']['sha256'] == 'd9cb83383923f0be4a75c19f445b5dc844d065bd455552c4d43b135f90d86cd3'
    names = {item['name'] for item in data['entries']}
    # The two Marelli families this project computes program-frame checksums for.
    assert {'get_marelli_iaw7SM', 'get_marelli_iaw5SM'} <= names
    # Names from the withdrawn table must not resurface.
    for stale in ('get_marelli_4aa', 'get_bosch_motronic_5.2', 'get_siemens_simos_3.1'):
        assert stale not in names


def test_rexxer_browser_search():
    if not shutil.which('node'):
        pytest.skip('Node.js is required')
    subprocess.run(['node', 'tests/rexxer-reference-ui.cjs'], cwd=ROOT, check=True)
