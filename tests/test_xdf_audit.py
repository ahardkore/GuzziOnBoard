"""Auditing a definition nobody vouched for.

The bundled library and the authoring path both carry provenance.  A file
downloaded from elsewhere does not, and the question that has to be answerable is
"does this describe a real image, or does it only look like it does?"

The fixtures here are the real files this project examined: two Kawasaki
"definitions" published in a large public calibration vault under an MIT licence.
One of them is structurally invalid XDF; the other parses cleanly and is still
indefensible, because it renders plausible fuel numbers from a uniform byte.  Both
properties are pinned, because a check that only catches the obviously broken file
would miss the dangerous one.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from guzzionboard import maps, xdf_audit

#: The "master tuning definition" for a ZX-6R 636 from ApexECUVault
#: (kaivyy/ApexECUVault, MIT).  Reproduced here as the smallest possible
#: equivalent rather than copied: what matters is the *shape* the audit reacts
#: to - invented items at round addresses, a little-endian header, a limiter at a
#: round address - and each of those is stated explicitly below.
SYNTHETIC_XDF = """<?xml version="1.0" encoding="utf-8"?>
<XDFFORMAT version="1.60"><XDFHEADER><flags>0x0</flags>
<description>Synthetic stand-in for a downloaded definition</description>
<BASEOFFSET offset="0" subtract="0" />
<DEFAULTS datasizeinbits="16" sigdigits="2" outputtype="1" signed="0" lsbfirst="1" float="0" />
</XDFHEADER>
<XDFTABLE uniqueid="0x2000" flags="0x0"><title>Main Fuel Map</title>
<XDFAXIS id="x" uniqueid="0x0"><indexcount>16</indexcount><units>TPS %</units>
<embedinfo _type="1" /><datatype>0</datatype><unittype>0</unittype>
<LABEL index="0" value="0.0" /><MATH equation="X" /></XDFAXIS>
<XDFAXIS id="y" uniqueid="0x0"><indexcount>16</indexcount><units>RPM</units>
<embedinfo _type="1" /><datatype>0</datatype><unittype>0</unittype>
<LABEL index="0" value="800" /><MATH equation="X" /></XDFAXIS>
<XDFAXIS id="z"><EMBEDDEDDATA mmedaddress="0x42000" mmedelementsizebits="16"
mmedrowcount="16" mmedcolcount="16" mmedmajorstridebits="256" mmedminorstridebits="0"
mmedtypeflags="0x0" /><units>ms</units><decimalpl>3</decimalpl>
<MATH equation="X/1000"><VAR id="X" /></MATH></XDFAXIS></XDFTABLE>
<XDFCONSTANT uniqueid="0x6000" flags="0x0"><title>Fuel Rev Limiter (Hard Cut)</title>
<EMBEDDEDDATA mmedaddress="0x45000" mmedelementsizebits="16" mmedtypeflags="0x0" />
<units>RPM</units><MATH equation="X"><VAR id="X" /></MATH></XDFCONSTANT>
</XDFFORMAT>
"""

#: A definition that would be defensible: big-endian (as Denso SuperH is), a map
#: whose cells vary, and a limiter at a real redline.
GOOD_XDF = SYNTHETIC_XDF.replace('lsbfirst="1"', 'lsbfirst="0"')

#: The "GENERATIONAL_..." files in that vault use EMBEDDED, datasizeinbits inside
#: an axis, and a non-ASCII attribute name.  None of those exist in XDF.  That
#: file is not even well-formed XML, so the two failure modes are separated here:
#: MALFORMED_XDF is the real file's shape, INVENTED_TAGS_XDF is its content with
#: the corrupted attribute name repaired, so the element check is exercised on a
#: file the XML parser accepts.
MALFORMED_XDF = """<?xml version="1.0" encoding="utf-8"?>
<XDFFORMAT version="1.60"><XDFHEADER><BASEOFFSET offset="0" subtract="0" />
<DEFAULTS datasizeinbits="16" sig扩大="0" outputtype="1" signed="0" />
</XDFHEADER><XDFTABLE uniqueid="0x1000"><title>Base Fuel Injection Map</title>
<XDFAXIS id="z" uniqueid="0x0"><EMBEDDED type="1" count="520" address="0x30100" />
<datasizeinbits>16</datasizeinbits><MATH equation="X*0.005" /></XDFAXIS>
</XDFTABLE></XDFFORMAT>
"""

INVENTED_TAGS_XDF = MALFORMED_XDF.replace('sig扩大="0"', 'sigdigits="0"')


def _write(tmp_path: Path, text: str, name: str = "definition.xdf") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def _image(tmp_path: Path, size: int, fill: int) -> Path:
    path = tmp_path / f"image_{size:x}_{fill:02x}.bin"
    path.write_bytes(bytes([fill]) * size)
    return path


def _varying_image(tmp_path: Path, size: int = 0x80000) -> Path:
    """A real-ish image: every byte differs, and the limiter is near redline."""
    data = bytearray((index * 37 + 11) & 0xFF for index in range(size))
    # 13500 RPM as a big-endian 16-bit word at the limiter's address.
    data[0x45000:0x45002] = (13500).to_bytes(2, "big")
    path = tmp_path / "varying.bin"
    path.write_bytes(bytes(data))
    return path


# -- structure --------------------------------------------------------------

def test_a_definition_with_invented_elements_is_refused(tmp_path):
    report = xdf_audit.audit_xdf(_write(tmp_path, INVENTED_TAGS_XDF))
    assert xdf_audit.verdict(report) == "refused"
    codes = {finding["code"] for finding in report["findings"]}
    assert "unknown-elements" in codes
    unknown = next(f for f in report["findings"] if f["code"] == "unknown-elements")
    assert any("<EMBEDDED>" in item for item in unknown["items"]), \
        "the invented element must be named"
    # <datasizeinbits> is a real XDF element name, so it is not "unknown" - it is
    # in the wrong place here (an axis child where XDF wants an attribute on
    # EMBEDDEDDATA), which no element scan can call invented.


def test_an_xdf_that_is_not_even_well_formed_xml_is_refused_without_crashing(tmp_path):
    """The published file's own shape: a corrupted attribute name breaks XML."""
    report = xdf_audit.audit_xdf(_write(tmp_path, MALFORMED_XDF))
    assert xdf_audit.verdict(report) == "refused"
    codes = {finding["code"] for finding in report["findings"]}
    assert "unparseable" in codes
    # The element scan needs an XML tree, so it must not claim to have run.
    assert "unknown-elements" not in codes


def test_a_file_the_reader_cannot_load_says_so_and_stops(tmp_path):
    broken = _write(tmp_path, "<XDFFORMAT><XDFHEADER>", "broken.xdf")
    report = xdf_audit.audit_xdf(broken)
    assert report["parsed"] is False
    assert {"unparseable", "no-items"} <= {f["code"] for f in report["findings"]}


def test_the_audit_decodes_a_file_exactly_as_the_reader_does(tmp_path):
    """An audit that reports 'unparseable' on a loadable file is worse than none."""
    path = _write(tmp_path, SYNTHETIC_XDF)
    assert maps.XdfFile.from_file(path)          # the reader accepts it
    report = xdf_audit.audit_xdf(path)
    assert report["parsed"] is True
    assert "unparseable" not in {f["code"] for f in report["findings"]}


def test_a_definition_that_needs_more_image_than_a_flash_can_hold_is_flagged(tmp_path):
    huge = SYNTHETIC_XDF.replace('mmedaddress="0x42000"', 'mmedaddress="0x4200000"')
    report = xdf_audit.audit_xdf(_write(tmp_path, huge))
    assert "implausible-extent" in {f["code"] for f in report["findings"]}


def test_axis_and_data_disagreement_is_reported(tmp_path):
    """The reader trusts the axis count, so the audit has to state the mismatch.

    ``XdfFile`` deliberately adopts the axis count when an item omits or
    contradicts it ("the x axis knows"), which is right for rendering and hides a
    definition that disagrees with itself. The audit reports it rather than letting
    the repair pass silently.
    """
    narrowed = SYNTHETIC_XDF.replace(
        '<XDFAXIS id="y" uniqueid="0x0"><indexcount>16</indexcount>',
        '<XDFAXIS id="y" uniqueid="0x0"><indexcount>20</indexcount>')
    report = xdf_audit.audit_xdf(_write(tmp_path, narrowed))
    finding = next(f for f in report["findings"] if f["code"] == "inconsistent-dimensions")
    assert "20 breakpoints" in finding["items"][0]
    assert "16 rows" in finding["items"][0]


def test_a_little_endian_header_is_noted_as_evidence_of_other_hardware(tmp_path):
    report = xdf_audit.audit_xdf(_write(tmp_path, SYNTHETIC_XDF))
    order = next(f for f in report["findings"] if f["code"] == "byte-order")
    assert "little" in order["detail"] and "big-endian" in order["detail"]
    assert report["byte_order"] == "little"


# -- against an image --------------------------------------------------------

def test_a_definition_pointing_at_a_uniform_image_is_refused(tmp_path):
    """The dangerous case: every value is plausible and every one is meaningless.

    A 16-bit table at a round address over a uniform fill renders 23.13 ms in
    every cell - inside a fuel table's range, produced by a byte that means
    nothing.  The renderer is right; the definition is not.
    """
    report = xdf_audit.audit_against_image(
        _write(tmp_path, SYNTHETIC_XDF), _image(tmp_path, 0x80000, 0x5A))
    assert xdf_audit.verdict(report) == "refused"
    flat = next(f for f in report["findings"] if f["code"] == "flat-tables")
    assert "256 cells all equal" in flat["items"][0]


def test_a_defined_rev_limiter_at_an_empty_word_is_refused(tmp_path):
    """65535 is not a redline; it is an erased flash word."""
    path = _write(tmp_path, SYNTHETIC_XDF)
    data = bytearray((index * 37 + 11) & 0xFF for index in range(0x80000))
    data[0x45000:0x45002] = b"\xff\xff"
    image = tmp_path / "erased.bin"
    image.write_bytes(bytes(data))
    report = xdf_audit.audit_against_image(path, image)
    assert "landmark-implausible" in {f["code"] for f in report["findings"]}
    assert report["landmarks"][0]["plausible"] is False


def test_a_limiter_near_redline_is_only_one_anchor_not_a_verdict(tmp_path):
    report = xdf_audit.audit_against_image(
        _write(tmp_path, GOOD_XDF), _varying_image(tmp_path))
    assert report["landmarks"][0]["plausible"] is True
    note = next(f for f in report["findings"] if f["code"] == "landmark-plausible")
    assert "not a review" in note["detail"]
    # Passing every check still does not say the tables are fuel.
    assert xdf_audit.verdict(report) != "verified"
    assert "structurally-plausible" in xdf_audit.verdict(report)


def test_an_image_too_small_for_the_definition_is_refused(tmp_path):
    report = xdf_audit.audit_against_image(
        _write(tmp_path, SYNTHETIC_XDF), _image(tmp_path, 0x40000, 0x00))
    codes = {f["code"] for f in report["findings"]}
    assert "image-too-small" in codes
    assert "render-errors" in codes


def test_the_report_is_json_serialisable(tmp_path):
    report = xdf_audit.audit_against_image(
        _write(tmp_path, SYNTHETIC_XDF), _image(tmp_path, 0x80000, 0x5A))
    json.dumps(report)
    assert report["schema"] == "guzzionboard.xdf-audit/v1"
    assert report["mode"] == "structure+image"


def test_the_audit_never_claims_a_definition_is_verified(tmp_path):
    """The vocabulary is the safety property: plausible, never verified."""
    every_verdict = set()
    for text in (SYNTHETIC_XDF, GOOD_XDF, INVENTED_TAGS_XDF):
        every_verdict.add(xdf_audit.verdict(xdf_audit.audit_xdf(_write(tmp_path, text))))
    every_verdict.add(xdf_audit.verdict(xdf_audit.audit_against_image(
        _write(tmp_path, GOOD_XDF), _varying_image(tmp_path))))
    assert "verified" not in every_verdict
    assert every_verdict <= {"refused", "structurally-plausible",
                             "structurally-plausible-with-warnings"}


# -- the bench exposes the same judgement -----------------------------------

def _bench():
    sys.path.insert(0, str(ROOT / "scripts"))
    import tune_bench

    return tune_bench


def test_the_bench_refuses_a_definition_that_cannot_be_trusted(tmp_path, capsys):
    bench = _bench()
    xdf = _write(tmp_path, SYNTHETIC_XDF)
    image = _image(tmp_path, 0x80000, 0x5A)

    code = bench.main(["audit", "--xdf", str(xdf), "--image", str(image)])
    streamed = capsys.readouterr()
    assert code == 1
    assert "refused" in streamed.out
    assert "flat-tables" in streamed.out
    assert "Do not edit a calibration with it" in streamed.out


def test_the_bench_says_plausible_is_not_verified(tmp_path, capsys):
    bench = _bench()
    assert bench.main(["audit", "--xdf", str(_write(tmp_path, GOOD_XDF)),
                       "--image", str(_varying_image(tmp_path))]) == 0
    out = capsys.readouterr().out
    assert "Structurally plausible, not verified" in out
    assert "verified" not in out.split("Structurally plausible")[0]


def test_the_bench_emits_one_json_document(tmp_path, capsys):
    bench = _bench()
    xdf = _write(tmp_path, SYNTHETIC_XDF)
    assert bench.main(["audit", "--xdf", str(xdf), "--json"]) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["schema"] == "guzzionboard.xdf-audit/v1"
    assert payload["verdict"] == "structurally-plausible"
