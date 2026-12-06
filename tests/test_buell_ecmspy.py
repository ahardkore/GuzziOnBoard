"""Tests for the EcmSpy catalog decoders (live frame and EEPROM image).

Three grounds:

* a **catalog census** — every positive ``eeoffsets`` row across all
  fourteen datasets must fit inside its ECM's normal ``size``. That is the
  property which makes direct flat-image indexing safe, and it holds with
  zero violations, so it is pinned rather than assumed;
* **synthetic images** with known bytes at known offsets, which is the
  only way to check scale/translate, DTC bit texts and the page-zero
  end-relative rule without a physical read;
* the **junk filter** — EcmSpy's ``- not found -`` placeholder rows must
  never reach a decoded result, and their count must match the catalog.
"""
from __future__ import annotations

import pytest

from guzzionboard.buell_ecmspy import (
    JUNK_PARAM,
    decode_eeprom,
    decode_payload,
    ecm_row,
    family_of,
    load_catalog,
)


def dataset_for(name: str) -> dict:
    """The dataset table a version decodes against, alias routing included."""
    catalog = load_catalog()
    datasets = catalog["datasets"]
    if name in datasets:
        return datasets[name]
    return datasets[ecm_row(name)["dbfile"]]


# --- the census: positive rows fit the normal pages -------------------------


def test_eeprom_positive_params_fit_the_normal_pages():
    catalog = load_catalog()
    checked = 0
    violations = []
    for ecm in catalog["ecms"]:
        name = ecm["name"]
        normal = int(ecm["size"])
        for row in dataset_for(name)["eeoffsets"]:
            if row.get("name") == JUNK_PARAM:
                continue
            offset = int(row.get("offset") or 0)
            if offset < 0:
                continue
            checked += 1
            if offset + int(row.get("size") or 0) > normal:
                violations.append((name, row.get("name"), offset, row.get("size")))
    # The count is pinned, not bounded. It was `> 4000` while the document
    # claimed a specific 5,030 -- so the document was wrong (the real figure is
    # 5,822) and the test could not notice, because any number above the bound
    # passed. A lower bound is not a pin.
    assert checked == 5822, f"positive-row census changed: {checked}"
    assert violations == []


def test_every_dataset_decodes_cleanly_over_a_full_image():
    """Full-length image: no out-of-bounds, no junk, page zero inferred."""
    catalog = load_catalog()
    seen_junk = 0
    for ecm in catalog["ecms"]:
        name = ecm["name"]
        full = int(ecm["xsize"])
        result = decode_eeprom(name, bytes(full))
        assert result["ecm"] == name
        assert result["page_zero"] is (full > int(ecm["size"]))
        assert result["dropped_junk"] == sum(
            1 for row in dataset_for(name)["eeoffsets"]
            if row.get("name") == JUNK_PARAM
        )
        seen_junk += result["dropped_junk"]
        assert all(p["name"] != JUNK_PARAM for p in result["params"])
        bounded = [
            p for p in result["params"]
            if p.get("unavailable") == "out_of_bounds"
        ]
        assert bounded == [], (name, bounded[:3])
        # Negative rows resolve on the full image, not report missing.
        assert all(
            p.get("unavailable") != "page_zero_missing" for p in result["params"]
        )
    assert seen_junk > 0, "the junk filter never ran"


def test_type_histogram_matches_the_document():
    """The document quotes a type histogram; it must be the real one."""
    from collections import Counter
    catalog = load_catalog()
    hist = Counter()
    for ecm in catalog["ecms"]:
        for row in dataset_for(ecm["name"])["eeoffsets"]:
            if row.get("name") == JUNK_PARAM:
                continue
            hist[row.get("type")] += 1
    assert hist == {"Value": 3836, "Bits": 592, "Table": 717, "Axis": 287,
                    "Map": 261, "Array": 296, "String": 7}, dict(hist)
    assert sum(hist.values()) == 5996


def test_junk_rows_are_dropped_and_counted():
    catalog = load_catalog()
    junk_counts = {
        name: sum(
            1 for row in dataset["eeoffsets"]
            if row.get("name") == JUNK_PARAM
        )
        for name, dataset in catalog["datasets"].items()
    }
    assert sum(junk_counts.values()) == 747
    # BUE1D carries placeholders (including a negative one); decode them away.
    image = bytes(int(ecm_row("BUE1D")["xsize"]))
    result = decode_eeprom("BUE1D", image)
    assert result["dropped_junk"] == junk_counts["BUE1D"] > 0
    assert all(p["name"] != JUNK_PARAM for p in result["params"])


# --- values, bits and the BUEIA synthetic image -----------------------------


def test_decode_eeprom_values_bits_and_junk_filter():
    image = bytearray(1056)
    image[0] = 0x01                     # Stored Error Byte 0: bit 1 set
    image[6:8] = (500).to_bytes(2, "little")   # AFV Rear: 500 * 0.1 = 50.0
    result = decode_eeprom("BUEIA", bytes(image))
    assert result["ecm"] == "BUEIA" and result["family"] == "DDFI"
    assert result["page_zero"] is False
    assert result["dropped_junk"] == 0
    params = {p["name"]: p for p in result["params"]}

    afv = params["AFV Rear"]
    assert afv["value"] == 50.0 and afv["units"] == "Percent"
    assert afv["start"] == 6 and afv["raw"] == 500

    stored = params["Stored Error Byte 0"]
    assert stored["raw"] == 1 and stored["start"] == 0
    assert len(stored["set_bits"]) == 1
    assert stored["set_bits"][0]["bit"] == 1
    assert stored["set_bits"][0]["dtc"] == "14"
    assert stored["set_bits"][0]["text"].startswith("Engine Temperature too low")

    # Bits rows without a frame-table twin report the raw byte only.
    assert params["System Configuration"]["raw"] == 0
    assert params["System Configuration"]["set_bits"] == []


# --- page-zero-relative rows (BUEIB) ---------------------------------------


def test_decode_eeprom_page_zero_relative_rows():
    full = bytearray(1210)              # BUEIB: 1206 normal + 4 page zero
    full[1209] = 0x04                   # last byte: Stored Error Byte 0
    full[1208] = 0xAA                   # Baro Pressure Sensor Stored Value

    result = decode_eeprom("BUEIB", bytes(full))     # page_zero inferred
    assert result["page_zero"] is True
    params = {p["name"]: p for p in result["params"]}
    stored = params["Stored Error Byte 0"]
    assert stored["start"] == 1209 and stored["raw"] == 0x04
    assert stored["set_bits"] == [{
        "bit": 3, "text": "Rear O2 always rich", "dtc": "13",
    }]
    baro = params["Baro Pressure Sensor Stored Value"]
    assert baro["start"] == 1208 and baro["raw"] == 0xAA and baro["value"] == 170.0

    # The same bytes without page zero must not be resolved against the
    # tail of the last normal page — that would read a different variable.
    without = decode_eeprom("BUEIB", bytes(full[:1206]), page_zero=False)
    params = {p["name"]: p for p in without["params"]}
    assert params["Stored Error Byte 0"].get("unavailable") == "page_zero_missing"
    assert params["Baro Pressure Sensor Stored Value"].get("unavailable") == (
        "page_zero_missing"
    )
    assert "start" not in params["Stored Error Byte 0"]
    # Positive rows still decode on the normal-pages image.
    assert params["Baro Pressure Sensor Delay"]["start"] == 241


def test_decode_eeprom_rejects_non_bytes():
    with pytest.raises(ValueError, match="EEPROM image must be bytes"):
        decode_eeprom("BUEIA", "not bytes")


# --- live frame -------------------------------------------------------------


def _frame(payload: bytes) -> bytes:
    """A synthetic DDFI payload of the requested length."""
    return payload


def test_decode_payload_reports_values_and_lists_missing_rows():
    # DDFI frame: params start at frame offset 7 → payload index 0.
    payload = bytearray(91)
    # Find a DDFI param with a known offset to place a value at.
    catalog = load_catalog()
    rows = [
        r for r in catalog["rtdata"]["rtoffsets"]
        if r["ddfi"] == "DDFI" and int(r.get("offset") or 0) >= 7
    ]
    rpm = next(r for r in rows if r["name"] == "Engine Speed")
    assert rpm["units"] == "RPM" and int(rpm["offset"]) == 11
    # payload index = offset - 7
    idx = int(rpm["offset"]) - 7
    payload[idx : idx + 2] = (1234).to_bytes(2, "little")

    result = decode_payload("BUEIA", _frame(bytes(payload)))
    assert result["ecm"] == "BUEIA" and result["family"] == "DDFI"
    assert result["length"] == 91
    params = {p["name"]: p for p in result["params"]}
    assert params["Engine Speed"]["value"] == 1234.0
    assert params["Engine Speed"]["start"] == idx

    # Every row past the frame is listed, not truncated away.
    assert result["missing"], "expected rows past a short frame"
    for entry in result["missing"]:
        assert entry["start"] + entry["size"] > len(payload)
    assert all(p["name"] != JUNK_PARAM for p in result["params"])

    # Fault lists come back with their bit texts.
    assert len(result["stored"]) == 4          # DDFI: bytes 0..3
    assert len(result["flags"]) == 7           # Flags Byte 0..6
    assert all(isinstance(entry["set_bits"], list) for entry in result["stored"])


def test_decode_payload_short_frame_lists_late_fault_bytes_as_absent():
    # A deliberately short payload: the DDFI-3 fault bytes at frame
    # offsets 101..103 sit past the end and must not be invented.
    result = decode_payload("BUEOD", bytes(20))
    assert result["family"] == "DDFI-3"
    assert result["missing"], "late rows must be listed as missing"
    assert all(
        entry["start"] + entry["size"] > 20 for entry in result["missing"]
    )
    for entry in result["current"] + result["stored"]:
        assert entry["raw"] in range(256)


def test_family_and_registry_lookup():
    assert family_of("BUEIB") == "DDFI-2"
    assert family_of("BUEIB XB9 RACEMAPS") == "DDFI-2"
    assert ecm_row("B2RIB")["dbfile"] == "BUEIB"
    with pytest.raises(ValueError, match="No EcmSpy ECM registry entry"):
        ecm_row("ZZZZZ")


def test_decode_blocks_carry_the_source_app_validation_status():
    # Owner's policy (2026-12-04): the tables are EcmSpy's own field-used
    # data, consumed the same way by EcmDroid and XBTune, so the decodes
    # are validated by that field use. Both blocks must name the basis —
    # and an unknown version must not claim it (no decode, no validation).
    frame = decode_payload("BUEIB310 12-11-03", bytes(106))
    image = decode_eeprom("BUEIB", bytes(1206))
    for block in (frame, image):
        status = block["validation"]
        assert "field use" in status
        for app in ("EcmSpy", "EcmDroid", "XBTune"):
            assert app in status
        assert "pinned" in status and "tests" in status
    with pytest.raises(ValueError, match="No EcmSpy ECM registry entry"):
        decode_payload("ZZZZZ", bytes(106))
