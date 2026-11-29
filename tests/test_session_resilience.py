"""A recording that was torn by a power cut is still evidence.

Session files are appended and flushed line by line, so the one thing that will
eventually happen on a real machine is a truncated last line. Before this, one
bad byte made ``SessionLog.read`` raise: the session disappeared from
``/api/sessions``, the events and replay routes answered 500, and twenty
minutes of ECU traffic looked like nothing had been recorded at all.

These tests pin the two halves of the contract: a torn file is listed and
readable with a *reported* corruption count, and the strict reader still
refuses it for the paths that must not guess (comparison, confirmation).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from guzzionboard.sessionlog import SessionLog


def _write(directory, name, events, *, tail=""):
    path = directory / name
    with path.open("w", encoding="utf-8") as handle:
        for event in events:
            handle.write(json.dumps(event) + "\n")
        handle.write(tail)
    return path


def _session(ecu="5am", samples=3, **meta):
    events = [{"kind": "session_start", "t": 1.0,
               "meta": {"ecu": ecu, "transport": "kline", **meta}}]
    for index in range(samples):
        events.append({"kind": "sample", "t": 1.0 + index, "key": "rpm",
                       "value": 1200 + index, "raw": "04b0"})
    events.append({"kind": "session_end", "t": 9.0, "counts": {"sample": samples}})
    return events


def test_a_torn_tail_is_reported_not_hidden(tmp_path):
    good = _write(tmp_path, "good.jsonl", _session())
    torn = _write(tmp_path, "torn.jsonl", _session(samples=2),
                  tail='{"kind": "sample", "t": 5.0, "key": "rp')

    listed = {entry["name"]: entry for entry in SessionLog.list_sessions(tmp_path)}
    assert set(listed) == {good.name, torn.name}

    assert listed["good.jsonl"]["partial"] is False
    assert listed["good.jsonl"]["corrupt_lines"] == 0
    assert listed["good.jsonl"]["counts"]["sample"] == 3

    assert listed["torn.jsonl"]["partial"] is True
    assert listed["torn.jsonl"]["corrupt_lines"] == 1
    # The samples before the tear are still counted, so the list tells the
    # operator how much of the recording survived.
    assert listed["torn.jsonl"]["counts"]["sample"] == 2


def test_the_tolerant_reader_counts_every_kind_of_bad_line(tmp_path):
    path = _write(tmp_path, "mixed.jsonl", _session(), tail="")
    with path.open("a", encoding="utf-8") as handle:
        handle.write("not json at all\n")
        handle.write("[1, 2, 3]\n")          # valid JSON, wrong shape
        handle.write("\n")                    # blank lines are not corruption
    events, corrupt = SessionLog.read_tolerant(path)
    assert corrupt == 2
    assert len(events) == 5                   # start, 3 samples, end


def test_a_tolerant_read_never_rewrites_the_recording(tmp_path):
    torn = _write(tmp_path, "torn.jsonl", _session(), tail='{"kind": "sam')
    before = torn.read_bytes()
    SessionLog.read_tolerant(torn)
    assert torn.read_bytes() == before, "reading a recording must not edit it"


def test_the_strict_reader_still_refuses_a_torn_file(tmp_path):
    """Comparison and confirmation must not silently compare half a log."""
    torn = _write(tmp_path, "torn.jsonl", _session(), tail='{"kind": "sam')
    with pytest.raises(json.JSONDecodeError):
        list(SessionLog.read(torn))


def test_a_file_that_vanishes_mid_listing_is_skipped_not_fatal(tmp_path, monkeypatch):
    """Pruning runs on a timer, so a glob can name a file that is already gone."""
    _write(tmp_path, "kept.jsonl", _session())
    _write(tmp_path, "gone.jsonl", _session())
    real = SessionLog.read_tolerant

    def read_tolerant(path):
        if Path(str(path)).name == "gone.jsonl":
            raise FileNotFoundError(path)
        return real(path)

    monkeypatch.setattr(SessionLog, "read_tolerant", staticmethod(read_tolerant))
    listed = SessionLog.list_sessions(tmp_path)
    assert [entry["name"] for entry in listed] == ["kept.jsonl"]


def test_an_empty_directory_and_a_missing_one_both_list_nothing(tmp_path):
    assert SessionLog.list_sessions(tmp_path) == []
    assert SessionLog.list_sessions(tmp_path / "does-not-exist") == []
