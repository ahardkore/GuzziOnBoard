"""A pinned wire transcript, byte for byte.

Everything else in the suite asserts about *values*: identification fields,
decoded parameters, refusals. Those tests stay green through a change in frame
construction - a different checksum, a lost address byte, a padding change -
because a simulator that reads its own writer agrees with itself.

This module pins the bytes of one exchange instead: fast initialisation, start
communication, identify, and the ECU's reply, exactly as they appear in the
session log. It is a regression pin, not a compatibility claim: it says "this is
what the app sent on this date", and changing it is a deliberate act that wants
a real capture beside it (see docs/PHYSICAL_VALIDATION.md).
"""
from __future__ import annotations

import pytest

from guzzionboard.sessionlog import SessionLog
from guzzionboard.workstation import Workstation

#: The exchange, in order, as ``(direction, hex)``. Platform-independent: the
#: simulator is deterministic, so a difference here is a code change.
GOLDEN = [
    ("tx", "81 10 f1 81 03"),                       # fast init, 5-baud pattern
    ("rx", "83 f1 10 c1 ea 8f be"),                 # keybytes + checksum
    ("tx", "87 10 f1 83 03 00 ff 00 ff 00 0c"),     # start communication
    ("rx", "82 f1 10 c3 03 49"),
    ("tx", "82 10 f1 1a 80 1d"),                    # read identification
    ("rx", "b9 f1 10 5a 80 43 4d 30 37 31 32 30 31 20 20 20 49 41 57 35 41 4d "
           "48 57 36 31 30 35 41 4d 32 45 43 20 20 20 20 20 31 32 30 36 4c 41 "
           "30 32 20 20 20 44 33 30 30 37 33 20 20 20 20 20 9f"),
]

#: What those bytes mean. If the layout changes, both lists change together.
IDENTITY = {
    "Drawing": "CM071201",
    "Hardware": "IAW5AMHW610",
    "Omologation": "5AM2EC",
    "Software": "1206LA02",
    "Tester": "D30073",
}


@pytest.fixture
def transcript(tmp_path):
    ws = Workstation(session_dir=tmp_path / "sessions")
    try:
        ws.select(model="Griso 1200 8V", year=2012, make="Moto Guzzi",
                  transport="simulator")
        ws.connect(mode="simulator")
        ws.require_service().identify()
        yield ws
    finally:
        ws.disconnect()


def test_the_first_frames_are_the_pinned_ones(transcript):
    frames = [event for event in SessionLog.read(transcript.log.path)
              if event.get("kind") == "frame"]
    actual = [(event["dir"], event["hex"]) for event in frames[:len(GOLDEN)]]
    assert actual == GOLDEN


def test_the_identify_reply_decodes_to_the_pinned_identity(transcript):
    identity = transcript.require_service().identify()
    fields = getattr(identity, "fields", identity)
    for key, value in IDENTITY.items():
        assert fields[key] == value, key


def test_every_frame_carries_a_valid_kwp2000_checksum(transcript):
    """The last byte of every frame is the sum of the ones before it."""
    frames = [event for event in SessionLog.read(transcript.log.path)
              if event.get("kind") == "frame"]
    assert frames
    for event in frames:
        raw = bytes.fromhex(event["hex"].replace(" ", ""))
        if len(raw) < 3:
            continue
        assert sum(raw[:-1]) & 0xFF == raw[-1], event["hex"]


def test_the_simulator_never_answers_an_identity_it_was_not_asked_for(transcript):
    """An unsolicited reply would mean the simulator, not the app, is driving."""
    frames = [event for event in SessionLog.read(transcript.log.path)
              if event.get("kind") == "frame"]
    assert frames[0]["dir"] == "tx", "the tester speaks first"
    for index, event in enumerate(frames):
        if event["dir"] == "rx":
            assert index and frames[index - 1]["dir"] == "tx", (
                f"two replies in a row at {index}: {event['hex']}"
            )
