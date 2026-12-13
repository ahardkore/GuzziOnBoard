"""SAE J1979 Mode 01 scaling, so a raw OBD reply becomes a number with a unit.

The generic OBD paths in this package (``obd_can``, ``triumph_daytona``) return
the ECU's reply bytes and nothing more. That is deliberate - they are read-only
and they do not claim a bike-specific calibration - but it means a caller gets
``b'\\x41\\x05\\x7b'`` where an operator wants "83 °C". This module supplies the
missing step and only that step.

The table is ``catalog/sae_j1979_decode.json``, whose values are the published
SAE J1979 / ISO 15031-5 scalings. It was transcribed from the 105-channel
catalog embedded in TunerPro RT 6.0.540's ``ELM327PlugIn.dll`` and every row
here was checked against that module's own formula string before being trusted.
Every entry is therefore *standard*, not vendor-specific: nothing here is a
Marelli, Keihin or Delphi interpretation.

What this does **not** do, and must not be read as doing:

* It does not assert that a given motorcycle answers a given PID. Support comes
  from the ECU's own Mode 01 bitmap, and a PID an ECU does not list is reported
  as unsupported rather than decoded.
* It does not validate the scaling against a bike. A value decoded here is the
  standard formula applied to the bytes the ECU sent; whether the sensor behind
  it reads true is a separate question this module cannot answer.
* It does not make any family tunable or flashable. ``tune_readiness`` is
  untouched by design.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

CATALOG_PATH = Path(__file__).resolve().parent.parent / "catalog" / "sae_j1979_decode.json"

MODE_01_POSITIVE = 0x41


class J1979Error(ValueError):
    """A reply that cannot be decoded against the table."""


@lru_cache(maxsize=1)
def decode_table() -> dict[int, dict[str, Any]]:
    """The Mode 01 scaling table, keyed by PID."""
    raw = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    return {int(entry["pid"]): entry for entry in raw.get("pids") or ()}


@lru_cache(maxsize=1)
def alternate_units() -> dict[int, list[dict[str, Any]]]:
    """Secondary units per PID, keyed by PID."""
    raw = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    out: dict[int, list[dict[str, Any]]] = {}
    for entry in raw.get("alternate_units") or ():
        out.setdefault(int(entry["pid"]), []).append(entry)
    return out


def supported_pids(table: dict[int, dict[str, Any]] | None = None) -> frozenset[int]:
    """PIDs this module can scale."""
    return frozenset((table or decode_table()).keys())


def _field(raw: bytes, entry: dict[str, Any]) -> int:
    """The PID's numeric field, big-endian, sign-extended per the table."""
    size = int(entry["bytes"])
    if len(raw) != size:
        raise J1979Error(
            f"PID 0x{int(entry['pid']):02X} expects {size} payload byte(s), got {len(raw)}"
        )
    return int.from_bytes(raw, "big", signed=not entry["unsigned"])


def decode(pid: int, payload: bytes, *, unit: str | None = None) -> dict[str, Any]:
    """Scale one Mode 01 payload.

    ``payload`` is the PID's data bytes only - the ``41 <pid>`` prefix is the
    caller's problem, and :func:`decode_reply` handles the whole reply.

    Returns a dict carrying the value, its unit, the raw field and the formula
    as text, so a display can show what was done rather than only the answer.
    ``unit`` selects a secondary unit from the catalog and raises if that PID has
    none, instead of silently returning the primary unit under the wrong name.
    """
    table = decode_table()
    entry = table.get(pid)
    if entry is None:
        raise J1979Error(f"PID 0x{pid:02X} has no scaling in the J1979 table")
    value = float(_field(payload, entry))
    formula = "X"
    if entry["divisor"]:
        value /= float(entry["divisor"])
        formula = f"X / {entry['divisor']:g}"
    if entry["offset"]:
        value += float(entry["offset"])
        formula += f" {'+' if entry['offset'] > 0 else '-'} {abs(entry['offset']):g}"
    if entry["factor"]:
        value *= float(entry["factor"])
        formula += f" * {entry['factor']:g}"

    chosen_unit = entry["unit"]
    if unit is not None and unit != entry["unit"]:
        for alt in alternate_units().get(pid, ()):
            if alt["unit"] == unit:
                value = value * float(alt["factor"]) + float(alt["offset_after"])
                chosen_unit = unit
                formula += f" -> {unit} (* {alt['factor']:g}"
                if alt["offset_after"]:
                    formula += f" + {alt['offset_after']:g}"
                formula += ")"
                break
        else:
            raise J1979Error(f"PID 0x{pid:02X} has no conversion to {unit!r}")

    return {
        "pid": pid,
        "name": entry["name"],
        "value": value,
        "unit": chosen_unit,
        "raw": _field(payload, entry),
        "bytes": entry["bytes"],
        "formula": formula,
        "basis": "SAE J1979 Mode 01 scaling, transcribed from TunerPro's ELM327 channel catalog; "
                 "applied to the bytes the ECU sent, not validated against the sensor",
    }


def decode_reply(reply: bytes, *, unit: str | None = None) -> dict[str, Any]:
    """Scale a complete ``41 <pid> <data...>`` Mode 01 reply."""
    reply = bytes(reply)
    if len(reply) < 2:
        raise J1979Error("Mode 01 reply is too short to carry a service and PID")
    if reply[0] != MODE_01_POSITIVE:
        raise J1979Error(f"expected a 0x{MODE_01_POSITIVE:02X} Mode 01 reply, got 0x{reply[0]:02X}")
    return decode(reply[1], reply[2:], unit=unit)


def decode_all(replies: dict[int, bytes], *, unit: str | None = None) -> dict[str, Any]:
    """Decode many replies, reporting what could not be decoded instead of raising.

    A scan of a real bike will meet PIDs the table does not cover and replies an
    ECU truncated. Losing the whole scan to one of those would be worse than
    reporting it, so each failure is recorded against its PID.
    """
    decoded: list[dict[str, Any]] = []
    skipped: list[dict[str, Any]] = []
    for pid, reply in sorted(replies.items()):
        try:
            decoded.append(decode_reply(reply, unit=unit))
        except J1979Error as error:
            skipped.append({"pid": pid, "reason": str(error)})
    return {
        "decoded": decoded,
        "skipped": skipped,
        "note": "values are the standard Mode 01 scalings applied to received bytes; "
                "no PID here is claimed to be answered correctly by any particular ECU",
    }
