"""The transport contract: methods, headers, caching, tokens, export safety.

These are the properties a browser or a probe depends on, and none of them is
visible from the ``Api`` object: ``HEAD`` being side-effect free, the security
headers that stop this window being framed, conditional requests so a reload is
not a megabyte, the token a LAN bind requires, and CSV cells that a spreadsheet
cannot execute. They are tested through a real socket on purpose - the thing
being tested *is* the HTTP exchange.
"""
from __future__ import annotations

import gzip
import http.client
import json
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest

from guzzionboard import csvsafe
from guzzionboard.http_policy import guard_for_bind
from guzzionboard.server import make_handler
from guzzionboard.workstation import Workstation

#: A Griso 1200 8V 2012 with the 5AM ECU - the same pairing the demo uses, so a
#: reader comparing this file to ``web/demo-data.json`` sees the same bike.
GRISO = {"model": "Griso 1200 8V", "year": 2012, "make": "Moto Guzzi",
         "transport": "simulator"}


@pytest.fixture
def bench():
    """A live loopback workstation, exactly as ``guzzionboard`` starts it."""
    ws = Workstation(record=False)
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(ws))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server, ws
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
        ws.disconnect()


def request(server, method, path, body=None, headers=None):
    conn = http.client.HTTPConnection(*server.server_address, timeout=30)
    try:
        payload = json.dumps(body).encode() if body is not None else None
        merged = {"Content-Type": "application/json"}
        merged.update(headers or {})
        conn.request(method, path, body=payload, headers=merged)
        response = conn.getresponse()
        return response.status, dict(response.getheaders()), response.read()
    finally:
        conn.close()


def connect(server):
    status, _, _ = request(server, "POST", "/api/select", GRISO)
    assert status == 200
    status, _, _ = request(server, "POST", "/api/connect", {"mode": "simulator"})
    assert status == 200


# --------------------------------------------------------------- HEAD is free
def test_head_on_an_api_route_is_405_and_never_touches_the_ecu(bench):
    """``HEAD`` must not be a free poll.

    It used to be ``do_GET``, so ``HEAD /api/live`` performed a full polling
    sweep and wrote frames and samples into the session log. ``HEAD`` is sent
    by link prefetchers, monitoring probes, antivirus scanners and browser
    extensions - none of which asked for a read - so the side effect has to be
    impossible rather than unlikely.
    """
    server, ws = bench
    connect(server)
    before = dict(ws.log.counts)

    status, headers, body = request(server, "HEAD", "/api/live")
    assert status == 405
    assert "GET" in headers.get("Allow", "")
    assert body == b""
    assert dict(ws.log.counts) == before, "HEAD /api/live performed ECU I/O"

    # A second, differently shaped route proves the rule is about the method
    # and not about one handler.
    status, headers, _ = request(server, "HEAD", "/api/session/summary")
    assert status in (404, 405)          # no such route: 404 is honest, 405 fine
    status, headers, _ = request(server, "HEAD", "/api/status")
    assert status == 405 and "GET" in headers["Allow"]
    assert dict(ws.log.counts) == before


def test_head_on_a_static_asset_returns_the_headers_without_the_body(bench):
    server, _ = bench
    status, headers, body = request(server, "HEAD", "/app.js")
    assert status == 200 and body == b""
    assert int(headers["Content-Length"]) > 100_000


# ------------------------------------------------------------ the browser box
def test_responses_cannot_be_framed_and_do_not_leak_the_referrer(bench):
    """Clickjacking, the one browser attack the Origin check cannot stop.

    A framed page makes *same-origin* calls, so the guard sees a legitimate
    request. The only defence is not being frameable, and the API behind this
    page can pulse actuators and clear fault codes.
    """
    server, _ = bench
    for method, path in (("GET", "/api/status"), ("GET", "/")):
        status, headers, _ = request(server, method, path)
        assert status == 200
        assert headers["X-Frame-Options"] == "DENY"
        assert "frame-ancestors 'none'" in headers["Content-Security-Policy"]
        assert headers["Referrer-Policy"] == "no-referrer"
        assert headers["X-Content-Type-Options"] == "nosniff"


def test_the_live_page_does_not_ship_the_demo_simulators(bench):
    """~380 KiB of demo JavaScript is dead weight in a live session."""
    server, _ = bench
    _, headers, body = request(server, "GET", "/")
    if headers.get("Content-Encoding") == "gzip":
        body = gzip.decompress(body)
    assert b'<script src="demo-api.js">' not in body
    assert b'<script src="demo-lab.js">' not in body
    assert b'data-backend="live"' in body


# -------------------------------------------------------------- static caching
def test_static_assets_revalidate_with_etags_instead_of_refetching(bench):
    server, _ = bench
    status, headers, first = request(server, "GET", "/app.js",
                                     headers={"Accept-Encoding": "gzip"})
    assert status == 200
    assert headers["Cache-Control"] == "no-cache"
    assert headers["Content-Encoding"] == "gzip"
    assert len(first) < 200_000          # 390 KiB of source, ~100 KiB sent
    etag = headers["ETag"]

    status, _, body = request(server, "GET", "/app.js",
                              headers={"If-None-Match": etag})
    assert status == 304 and body == b""


def test_a_compressed_asset_is_readable_when_the_client_does_not_accept_gzip(bench):
    server, _ = bench
    _, headers, body = request(server, "GET", "/app.js", headers={"Accept-Encoding": ""})
    assert "Content-Encoding" not in headers
    assert body.startswith(b"/*") or b"function" in body


# --------------------------------------------------------------- LAN binds
def test_a_non_loopback_bind_refuses_an_anonymous_api_call():
    guard = guard_for_bind("0.0.0.0")
    ws = Workstation(record=False)
    server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(ws, guard=guard))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        status, _, _ = request(server, "GET", "/api/status")
        assert status == 403
        status, _, _ = request(server, "GET", f"/api/status?token={guard.token}")
        assert status == 200
        # The page the banner points at carries the bridge that installs it.
        status, _, page = request(server, "GET", f"/?token={guard.token}")
        assert status == 200 and b"gobBenchToken" in page
    finally:
        server.shutdown()
        server.server_close()
        thread.join()
        ws.disconnect()


def test_a_loopback_bind_stays_frictionless():
    """No token, no query string, no change for the single-laptop case."""
    assert guard_for_bind("127.0.0.1").token is None
    assert guard_for_bind("localhost").token is None


# ----------------------------------------------------------------- CSV safety
@pytest.mark.parametrize("hostile", ["=cmd|' /C calc'!A0", "@SUM(A1)", "\t=1",
                                     "+HYPERLINK(\"http://x\")", "-1+1", "+nan", "+1_000", "-12 "])
def test_exported_cells_cannot_become_spreadsheet_formulas(hostile):
    assert csvsafe.cell(hostile).startswith("'")


@pytest.mark.parametrize("number", ["-12.5", "+3", "-0.25", "1e-3"])
def test_numbers_keep_their_sign_through_the_export(number):
    """A temperature column must still import as numbers."""
    assert csvsafe.cell(number) == number


def test_the_replay_csv_neutralises_hostile_channel_names():
    from guzzionboard.replay import to_csv

    text = to_csv([{"t": 1.0, "kind": "sample", "key": "=HYPERLINK(\"http://x\")",
                    "value": "@x", "unit": "V", "raw": "00"}])
    assert "'=HYPERLINK" in text
    assert "'@x" in text


def test_the_browser_and_the_server_agree_on_csv_escaping():
    """``web/app.js`` mirrors :mod:`guzzionboard.csvsafe`; keep them in step."""
    source = Path(__file__).resolve().parents[1] / "web/app.js"
    text = source.read_text(encoding="utf-8")
    assert "csvsafe.py" in text, "app.js lost the pointer to the Python rule"
    assert "numeric" in text and "'${s}" in text


def test_a_reload_with_a_date_revalidates_to_304(bench):
    """``If-Modified-Since`` is the other half of the conditional contract.

    A client that keeps only the date (curl -z, some proxies) must still get a
    304 rather than the whole file.
    """
    import email.utils

    server, _ = bench
    _, headers, _ = request(server, "GET", "/styles.css")
    since = headers["Last-Modified"]
    as_tuple = email.utils.parsedate_to_datetime(since).timestamp()
    stamp = email.utils.formatdate(as_tuple, usegmt=True)
    status, _, body = request(server, "GET", "/styles.css",
                              headers={"If-Modified-Since": stamp})
    assert status == 304 and body == b""

    # An unparseable date is ignored, not fatal.
    status, _, body = request(server, "GET", "/styles.css",
                              headers={"If-Modified-Since": "the day before yesterday"})
    assert status == 200 and body


def test_binary_assets_are_served_uncompressed(bench):
    """Compressing an already-compressed image wastes time to add bytes."""
    server, _ = bench
    shots = sorted((Path(__file__).resolve().parents[1] / "web/shots").glob("*.png"))
    if not shots:
        pytest.skip("no binary assets in web/shots")
    status, headers, body = request(server, "GET", f"/shots/{shots[0].name}",
                                    headers={"Accept-Encoding": "gzip"})
    assert status == 200
    assert "Content-Encoding" not in headers
    assert headers["Cache-Control"] == "no-cache"


def test_a_static_path_outside_the_web_tree_is_refused(bench):
    server, _ = bench
    for path in ("/../guzzionboard/server.py", "/%2e%2e/setup.py", "/missing.js"):
        status, _, _ = request(server, "GET", path)
        assert status in (403, 404), path


def test_an_unknown_api_path_answers_404_and_head_answers_405(bench):
    server, _ = bench
    status, _, _ = request(server, "GET", "/api/not-a-route")
    assert status == 404
    status, headers, _ = request(server, "HEAD", "/api/not-a-route")
    assert status == 405
    # Both methods are offered when the path is not in either table.
    assert "GET" in headers["Allow"] and "POST" in headers["Allow"]


def test_the_token_bridge_is_wired_only_once():
    from guzzionboard.server import add_token_bridge

    page = b'<html><body data-backend="live"><script src="app.js"></script></body></html>'
    once = add_token_bridge(page)
    assert b"gobBenchToken" in once
    # "wired only once" has to mean a count. This assertion previously compared
    # the expression to itself and could never fail; the real count is 1.
    assert once.count(b"gobBenchToken") == 1
    assert add_token_bridge(once) == once, "injecting twice must be a no-op"
    assert add_token_bridge(once).count(b"gobBenchToken") == 1

    plain = b"<html><body><p>no marker here</p></body></html>"
    bridged = add_token_bridge(plain)
    assert b"gobBenchToken" in bridged and b"<body>" in bridged
