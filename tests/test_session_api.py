"""The session routes over a real workstation, including the damaged cases.

``/api/sessions`` used to drop a recording whose last line was torn, and
``/api/sessions/replay`` decoded a recording with whatever ECU happened to be
selected at the time - so a Griso recording replayed while a V85 TT was
selected quietly produced the wrong channels. Both are user-visible answers,
so both are tested at the API boundary rather than in the reader alone.
"""
from __future__ import annotations

import json

import pytest

from guzzionboard.server import Api
from guzzionboard.workstation import Workstation

GRISO = {"model": "Griso 1200 8V", "year": 2012, "make": "Moto Guzzi",
         "transport": "simulator"}


def _record(directory, ecu="5am", *, tail="", name="2026-01-01T0900-griso.jsonl"):
    path = directory / name
    events = [
        {"kind": "session_start", "t": 1.0,
         "meta": {"ecu": ecu, "transport": "kline", "mode": "read_only"}},
    ]
    for index in range(4):
        events.append({"kind": "sample", "t": 1.2 + index, "key": "rpm",
                       "value": 1200 + index * 40, "raw": "04b0"})
    events.append({"kind": "session_end", "t": 9.0, "counts": {"sample": 4}})
    with path.open("w", encoding="utf-8") as handle:
        for event in events:
            handle.write(json.dumps(event) + "\n")
        handle.write(tail)
    return path


@pytest.fixture
def api(tmp_path):
    ws = Workstation(record=False)
    ws.session_dir = tmp_path
    try:
        yield Api(ws), tmp_path
    finally:
        ws.disconnect()


def test_a_torn_recording_is_listed_and_its_events_are_readable(api):
    api, directory = api
    _record(directory, tail='{"kind": "sample", "t": 5.0, "key": "rp')

    status, payload = api.get_sessions({})
    assert status == 200
    (entry,) = payload["sessions"]
    assert entry["partial"] is True and entry["corrupt_lines"] == 1

    status, payload = api.get_session_events({"name": [entry["name"]]})
    assert status == 200
    assert payload["partial"] is True
    assert "unreadable" in payload["note"]
    assert payload["total"] == 6            # start, 4 samples, end
    assert all(event.get("kind") for event in payload["events"])


def test_an_intact_recording_carries_no_warning(api):
    api, directory = api
    path = _record(directory)
    status, payload = api.get_session_events({"name": [path.name]})
    assert status == 200 and payload["partial"] is False
    assert "note" not in payload


def test_replay_uses_the_definition_the_recording_names(api):
    """A recording is decoded against its own ECU, not the current selection."""
    api, directory = api
    path = _record(directory, ecu="5am")
    # Select a completely different motorcycle and ECU first: the bug was that
    # the replay happily borrowed this selection's definition.
    api.ws.select(**GRISO)
    assert api.ws.selection.profile.id == "5am"
    other = next(ecu for ecu in api.ws.catalog.ecus if ecu != "5am")
    api.ws.select(model="", year=0, ecu=other, transport="simulator")
    assert api.ws.selection.profile.id != "5am"

    status, payload = api.get_session_replay({"name": [path.name]})
    assert status == 200
    assert payload["definition"]["recorded"] == "5am"
    assert payload["definition"]["used"] == "5am"
    assert payload["definition"]["matched"] is True
    assert "warning" not in payload["definition"]
    assert payload["partial"] is False


def test_replay_says_so_when_the_recorded_ecu_is_not_in_this_catalog(api):
    api, directory = api
    path = _record(directory, ecu="not-a-real-ecu")
    status, payload = api.get_session_replay({"name": [path.name]})
    assert status == 200
    assert payload["definition"]["recorded"] == "not-a-real-ecu"
    assert payload["definition"]["matched"] is False
    assert "catalog" in payload["definition"]["warning"]


def test_a_session_name_cannot_escape_the_session_directory(api):
    api, directory = api
    _record(directory)
    for name in ("../secrets.jsonl", "/etc/passwd", "", "."):
        status, payload = api.get_session_replay({"name": [name]})
        assert status == 404
        status, payload = api.get_session_events({"name": [name]})
        assert status == 404
