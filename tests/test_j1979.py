"""SAE J1979 Mode 01 scaling: pinned to the catalog and to the source formulas.

Every expectation here is the standard formula, and the values are chosen so a
wrong divide/offset/shift shows up rather than rounding into the same number.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from guzzionboard.protocol import j1979

CATALOG = Path(__file__).resolve().parents[1] / "guzzionboard" / "catalog" / "sae_j1979_decode.json"


def test_catalog_is_well_formed_and_has_no_duplicate_pids():
    raw = json.loads(CATALOG.read_text(encoding="utf-8"))
    pids = [entry["pid"] for entry in raw["pids"]]
    assert len(pids) == len(set(pids))
    assert j1979.supported_pids() == frozenset(pids)


def test_every_catalog_row_matches_its_recorded_source_formula():
    """The table was transcribed; this re-derives each row from its formula.

    ``sae_j1979_decode.json`` carries the arithmetic as fields, and the source
    row it came from is quoted in the audit doc. Rebuilding the formula from the
    fields and comparing with a hand-evaluated reference catches a field edited
    without the others - the failure mode that put -64 on the wrong side of the
    divide for Timing Advance during development.
    """
    references = {
        4: lambda x: x * 100 / 255,
        5: lambda x: x - 40,
        6: lambda x: x * 100 / 128 - 100,
        11: lambda x: x,
        12: lambda x: x / 4,
        13: lambda x: x,
        14: lambda x: x / 2 - 64,
        15: lambda x: x - 40,
        17: lambda x: x * 100 / 255,
        31: lambda x: x,
        47: lambda x: x * 100 / 255,
        51: lambda x: x,
        66: lambda x: x / 1000,
        92: lambda x: x - 40,
        94: lambda x: x / 20,
    }
    table = j1979.decode_table()
    assert set(table) == set(references)
    for pid, reference in references.items():
        entry = table[pid]
        x = 1234
        value = float(x)
        if entry["divisor"]:
            value /= entry["divisor"]
        value += entry["offset"]
        if entry["factor"]:
            value *= entry["factor"]
        assert value == pytest.approx(reference(x)), f"PID 0x{pid:02X} drifted from its formula"


def test_decode_scales_known_values():
    # 0x1AF8 = 6904 counts, quarter-count -> 1726 rpm.
    rpm = j1979.decode_reply(b"\x41\x0c\x1a\xf8")
    assert rpm["value"] == pytest.approx(1726.0)
    assert rpm["unit"] == "RPM"
    assert rpm["raw"] == 6904
    # 0x7B = 123, minus 40 -> 83 C.
    coolant = j1979.decode_reply(b"\x41\x05\x7b")
    assert coolant["value"] == pytest.approx(83.0)
    # Two-byte voltage is millivolts.
    volts = j1979.decode_reply(b"\x41\x42\x30\x39")
    assert volts["value"] == pytest.approx(12.345)


def test_timing_advance_uses_the_offset_not_a_signed_field():
    """0x0E is unsigned with -64 in the formula; reading it signed would agree
    for half the range and be wrong for the rest, so pick a byte above 0x7F."""
    result = j1979.decode_reply(b"\x41\x0e\xc8")
    assert result["raw"] == 200
    assert result["value"] == pytest.approx(200 / 2 - 64)


def test_alternate_units_are_explicit_and_checked():
    celsius = j1979.decode_reply(b"\x41\x05\x7b")
    fahrenheit = j1979.decode_reply(b"\x41\x05\x7b", unit="F")
    assert fahrenheit["unit"] == "F"
    assert fahrenheit["value"] == pytest.approx(181.4)
    assert celsius["value"] == pytest.approx(83.0)
    speed = j1979.decode_reply(b"\x41\x0d\x64", unit="mph")
    assert speed["value"] == pytest.approx(100 * 0.621371)
    # A PID with no such alternate unit must refuse rather than mislabel.
    with pytest.raises(j1979.J1979Error):
        j1979.decode(12, b"\x1a\xf8", unit="mph")


def test_unsupported_pid_and_bad_reply_are_refused():
    with pytest.raises(j1979.J1979Error):
        j1979.decode_reply(b"\x41\x99\x00")
    with pytest.raises(j1979.J1979Error):
        # Negative response, not Mode 01.
        j1979.decode_reply(b"\x7f\x01\x12")
    with pytest.raises(j1979.J1979Error):
        # Wrong payload length for a one-byte PID.
        j1979.decode_reply(b"\x41\x05\x7b\x00")


def test_decode_all_reports_failures_alongside_successes():
    out = j1979.decode_all({
        0x0C: b"\x41\x0c\x1a\xf8",
        0x99: b"\x41\x99\x00",     # not in the table
        0x05: b"\x41\x05",         # truncated
    })
    assert [row["pid"] for row in out["decoded"]] == [0x0C]
    assert {row["pid"] for row in out["skipped"]} == {0x99, 0x05}
    assert "no PID here is claimed" in out["note"]


def test_scaling_does_not_claim_bike_validation():
    """The basis string has to say what the number is and is not."""
    basis = j1979.decode_reply(b"\x41\x0c\x1a\xf8")["basis"]
    assert "SAE J1979" in basis
    assert "not validated" in basis
