"""Exercise malformed requests through the real HTTP handler."""
import http.client
import json
import threading
from http.server import ThreadingHTTPServer

import pytest

from guzzionboard.server import ROUTES_POST, make_handler
from guzzionboard.workstation import Workstation


@pytest.fixture
def server():
    ws = Workstation(record=False)
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(ws))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()
    thread.join()
    ws.disconnect()


@pytest.mark.parametrize("body,headers,status", [
    (b"{}", {"Content-Length": "-1"}, 400),
    (b"{}", {"Content-Length": "no"}, 400),
    (b"", {"Content-Length": str(17 * 1024 * 1024)}, 413),
    (b"null", {}, 400),
    (b"[]", {}, 400),
    (b'"text"', {}, 400),
    (b"\xff", {}, 400),
    (b'{"value": NaN}', {}, 400),
    (b"{}", {"Transfer-Encoding": "chunked"}, 400),
])
def test_invalid_request_is_rejected(server, body, headers, status):
    conn = http.client.HTTPConnection(*server.server_address, timeout=3)
    try:
        conn.request("POST", "/api/disconnect", body=body, headers=headers)
        response = conn.getresponse()
        assert response.status == status
        assert b"error" in response.read()
    finally:
        conn.close()


def test_the_map_library_route_lists_the_bundled_definitions(server):
    """GET /api/maps/library is read-only and needs no vehicle or adapter."""
    conn = http.client.HTTPConnection(*server.server_address, timeout=30)
    try:
        conn.request("GET", "/api/maps/library")
        response = conn.getresponse()
        payload = json.loads(response.read())
    finally:
        conn.close()
    assert response.status == 200
    assert payload["definitions"] == len(payload["xdfs"]) >= 121
    assert payload["tables"] >= 4000
    first = payload["xdfs"][0]
    assert first["brand"] and first["tables"]
    assert {"title", "address", "rows", "cols"} <= set(first["tables"][0])


def _post_json(server: ThreadingHTTPServer, path: str, body: dict) -> tuple[int, dict]:
    raw = json.dumps(body).encode("utf-8")
    host = server.server_address[0]
    port = server.server_address[1]
    conn = http.client.HTTPConnection(str(host), int(port), timeout=10)
    try:
        conn.request(
            "POST",
            path,
            body=raw,
            headers={"Content-Type": "application/json", "Content-Length": str(len(raw))},
        )
        response = conn.getresponse()
        return response.status, json.loads(response.read())
    finally:
        conn.close()


def test_non_string_and_unhashable_fields_return_400_not_500(server, tmp_path):
    """Malformed JSON field types must be rejected as 400 (or 403 for null ack), never 500."""
    dummy = tmp_path / "sample.bin"
    dummy.write_bytes(b"\x00" * 64)
    missing = tmp_path / "missing.bin"
    d = str(dummy)

    cases: list[tuple[str, dict, int]] = [
        ("/api/maps/validate-definition", {"xdf": 123}, 400),
        ("/api/maps/validate-definition", {"xdf": "   "}, 400),
        ("/api/maps/render", {"path": d, "xdf": 123}, 400),
        ("/api/maps/diff", {"path_a": 123, "path_b": d, "xdf": "15M_GuzziDiag_V2.32.xdf"}, 400),
        ("/api/maps/diff", {"path_a": d, "path_b": 123, "xdf": "15M_GuzziDiag_V2.32.xdf"}, 400),
        ("/api/maps/diff", {"path_a": d, "path_b": d, "xdf": 123}, 400),
        ("/api/maps/preview", {"path": d, "xdf": 123}, 400),
        ("/api/maps/build", {"path": d, "xdf": 123}, 400),
        ("/api/maps/analyze-log", {"path": d, "xdf": 123, "table": "t"}, 400),
        ("/api/maps/research-preview", {"path": d, "xdf": 123}, 400),
        ("/api/maps/research-export", {"accept_research_only": True, "path": d, "xdf": 123}, 400),
        ("/api/programming/enable", {"acknowledgement": 123}, 400),
        ("/api/programming/enable", {"acknowledgement": None}, 403),
        ("/api/programming/unlock-writer", {"acknowledgement": 123}, 400),
        ("/api/protocol-updates/check", {"url": 123}, 400),
        ("/api/protocol-updates/apply", {"url": 123}, 400),
        ("/api/tools/canlog", {"path": 123}, 400),
        ("/api/tools/canlog", {"text": 123}, 400),
        ("/api/tools/klinelog", {"path": 123}, 400),
        ("/api/tools/klinelog", {"path": d, "reference_path": 123}, 400),
        ("/api/tools/z2dif", {"path": 123}, 400),
        ("/api/tools/z2dif", {"text": "t,rpm\n0,1000\n", "sample_rate": ["a"]}, 400),
        ("/api/tools/z2dif", {"text": "t,rpm\n0,1000\n", "timeline_factor": True}, 400),
        ("/api/tools/ecu-checksum", {"path": d, "family": 123}, 400),
        ("/api/tools/ecu-checksum", {"path": d, "repair_mode": ["keep"]}, 400),
    ]
    for route, body, expected in cases:
        status, data = _post_json(server, route, body)
        assert status == expected, f"{route} {body!r} -> {status} {data!r}"
        assert "error" in data

    # All 38 offline container-editor routes reject unhashable actions with 400.
    non_honda = {
        "/api/tools/triumph-hex",
        "/api/tools/m3c-tpi",
        "/api/tools/suzuki-denso",
        "/api/tools/suzuki-denso-sh",
        "/api/tools/suzuki-denso-rh850",
        "/api/tools/yamaha-denso-rh850",
        "/api/tools/honda-shindengen",
        "/api/tools/harley-delphi",
        "/api/tools/ktm-hex",
        "/api/tools/sagem-hex",
        "/api/tools/delphi-mt05",
        "/api/tools/aracer-amx",
        "/api/tools/fardriver-heb",
        "/api/tools/votol-ini",
        "/api/tools/vesc-xml",
        "/api/tools/tunerstudio-msq",
        "/api/tools/bazzaz-zfm",
        "/api/tools/canopen-dcf",
        "/api/tools/emublack-xml",
        "/api/tools/maxxecu-save",
        "/api/tools/walbro-hex",
    }
    honda = {r for r in ROUTES_POST if r.startswith("/api/tools/honda-keihin-")}
    assert len(non_honda) == 21 and len(honda) == 17
    for route in sorted(non_honda | honda):
        for bad_action in (["inspect"], {"a": 1}):
            status, data = _post_json(server, route, {"action": bad_action})
            assert status == 400, f"{route} action={bad_action!r} -> {status} {data!r}"
            assert "error" in data

    # Connected simulator routes reject bad path/region/token/missing file as 400.
    assert _post_json(server, "/api/select", {"ecu": "5am"})[0] == 200
    assert _post_json(server, "/api/connect", {"transport": "simulator"})[0] == 200
    connected_cases: list[tuple[str, dict]] = [
        ("/api/memory/check-write", {"path": 123}),
        ("/api/memory/check-write", {"region": ["a"]}),
        ("/api/memory/validate", {"path": 123}),
        ("/api/memory/validate", {"path": d, "region": ["a"]}),
        ("/api/memory/write", {"path": 123, "token": "tok"}),
        ("/api/memory/write", {"path": str(missing), "token": "tok"}),
        ("/api/memory/write", {"path": d, "token": 123}),
        ("/api/memory/write", {"path": d, "token": "tok", "region": ["a"]}),
        ("/api/memory/read", {"region": ["a"]}),
        ("/api/memory/attest-backup", {"path": 123}),
        ("/api/memory/attest-backup", {"path": d, "region": ["a"]}),
        ("/api/memory/attest-backup", {"path": d, "acknowledgement": 123}),
        ("/api/memory/basemap", {"path": 123}),
        ("/api/memory/basemap", {"path": d, "region": ["a"]}),
        ("/api/memory/basemap/restore", {"region": ["a"]}),
    ]
    for route, body in connected_cases:
        status, data = _post_json(server, route, body)
        assert status == 400, f"{route} {body!r} -> {status} {data!r}"
        assert "error" in data

    # Session, simulator, discovery, procedure, adapter, and actuator/routine validation.
    extra_cases: list[tuple[str, dict, int]] = [
        ("/api/sim/engine", {"throttle_pct": ["a"]}, 400),
        ("/api/sim/engine", {"ambient_c": None}, 400),
        ("/api/sim/engine", {"battery_health": True}, 400),
        ("/api/sim/engine", {"advance_s": {"s": 1}}, 400),
        ("/api/sim/faults", {"faults": 123}, 400),
        ("/api/sim/faults", {"faults": "abc"}, 400),
        ("/api/sim/faults", {"faults": [None]}, 400),
        ("/api/sim/faults", {"faults": [{"k": 1}]}, 400),
        ("/api/sim/faults", {"key": ["a"]}, 400),
        ("/api/sim/faults", {"key": 123}, 400),
        ("/api/sim/comms", {"drop_rate": ["a"]}, 400),
        ("/api/sim/comms", {"extra_latency": None}, 400),
        ("/api/discover", {"start": ["a"]}, 400),
        ("/api/discover", {"end": None}, 400),
        ("/api/discover", {"end": True}, 400),
        ("/api/procedures/start", {"key": ["a"]}, 400),
        ("/api/procedures/start", {"key": {"a": 1}}, 400),
        ("/api/sessions/compare", {"a": 123, "b": "x"}, 400),
        ("/api/sessions/compare", {"a": ["x"], "b": "y"}, 400),
        ("/api/sessions/compare", {"a": "x", "b": {"y": 1}}, 400),
        ("/api/adapter/latency", {"value": ["a"]}, 400),
        ("/api/adapter/latency", {"value": None}, 400),
        ("/api/adapter/latency", {"value": True}, 400),
        ("/api/adapter/latency", {"port": 123, "value": 1}, 400),
        ("/api/actuators/pulse", {"key": ["a"]}, 400),
        ("/api/actuators/pulse", {"key": "fuel_pump", "seconds": ["a"]}, 400),
        ("/api/actuators/pulse", {"key": "fuel_pump", "seconds": True}, 400),
        ("/api/actuators/release", {"key": ["a"]}, 400),
        ("/api/routines/run", {"key": ["a"]}, 400),
        # Unhashable confirmation tokens must return 403 TokenError, not 500 TypeError.
        ("/api/dtcs/clear", {"token": ["a"]}, 403),
        ("/api/dtcs/clear", {"token": {"a": 1}}, 403),
        ("/api/actuators/pulse", {"key": "fuel_pump", "token": ["a"]}, 403),
        ("/api/routines/run", {"key": "tps_reset", "token": ["a"]}, 403),
    ]
    for route, body, expected in extra_cases:
        status, data = _post_json(server, route, body)
        assert status == expected, f"{route} {body!r} -> {status} {data!r}"
        assert "error" in data

    # Disconnect and verify /api/select rejects non-string/non-int field types with 400.
    assert _post_json(server, "/api/disconnect", {})[0] == 200
    for body in (
        {"ecu": ["5am"]},
        {"ecu": {"id": "5am"}},
        {"ecu": "5am", "year": ["2006"]},
        {"ecu": "5am", "year": True},
        {"model": 123, "year": 2005},
        {"model": ["a"], "year": 2005},
        {"model": "Griso 1100", "year": 2006, "make": 123},
        {"ecu": "5am", "transport": 123},
        {"ecu": "5am", "device": 123},
    ):
        status, data = _post_json(server, "/api/select", body)
        assert status == 400, f"/api/select {body!r} -> {status} {data!r}"
        assert "error" in data

    # /api/tools/rpmsignal rejects bools, huge float overflow, and wrong types with 400.
    for body in (
        {"pattern": ["60-2"], "rpm": 1000, "seconds": 0.1},
        {"teeth": True, "rpm": 1000, "seconds": 0.1},
        {"teeth": 36, "missing": False, "rpm": 1000, "seconds": 0.1},
        {"teeth": 36, "wheel": 123, "rpm": 1000, "seconds": 0.1},
        {"teeth": 36, "rpm": True, "seconds": 0.1},
        {"teeth": 36, "rpm": 1000, "seconds": 1e308},
        {"teeth": 36, "rpm": 1000, "seconds": 0.1, "sample_rate": True},
        {"teeth": 36, "rpm": 1000, "seconds": 0.1, "name": ["bad"]},
        {"teeth": 36, "events": "not-a-list"},
    ):
        status, data = _post_json(server, "/api/tools/rpmsignal", body)
        assert status == 400, f"/api/tools/rpmsignal {body!r} -> {status} {data!r}"
        assert "error" in data
