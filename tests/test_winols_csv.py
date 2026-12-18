"""Tests for guzzionboard.winols_csv (WinOLS semicolon CSV <-> TunerPro 1.60 XDF)."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from guzzionboard import maps, resources, winols_csv
from guzzionboard.server import ROUTES_POST
from guzzionboard.server_tune_tools import OfflineTuneToolsMixin


def _sample_csv() -> bytes:
    header = ";".join(winols_csv.WINOLS_HEADER)
    idx = {k: i for i, k in enumerate(winols_csv.WINOLS_HEADER)}

    def row(**kw: str) -> str:
        r = [""] * len(winols_csv.WINOLS_HEADER)
        for k, v in kw.items():
            r[idx[k]] = v
        return ";".join(r)

    rows = [
        header,
        row(
            Name="Rev Limit", IdName="NMAX", FolderName="Limiters", Type="eEinzel",
            DataOrg="eHiLo", bSigned="0", Columns="1", Rows="1", Precision="0",
            **{
                "Fieldvalues.Unit": "RPM",
                "Fieldvalues.Factor": "0.25",
                "Fieldvalues.Offset": "0",
                "Fieldvalues.StartAddr": "$10010",
            },
        ),
        row(
            Name="Fuel Map", IdName="KFFUEL", FolderName="Fuel", Type="eZweidim",
            DataOrg="eLoHi", bSigned="0", Columns="3", Rows="2", Precision="2",
            **{
                "Fieldvalues.Unit": "ms",
                "Fieldvalues.Factor": "0.000061035156",
                "Fieldvalues.Offset": "1.5",
                "Fieldvalues.StartAddr": "$10100",
                "AxisX.Unit": "RPM", "AxisX.Factor": "10", "AxisX.Offset": "0",
                "AxisX.DataSrc": "eRom", "AxisX.DataAddr": "$10080", "AxisX.DataOrg": "eLoHi",
                "AxisY.Unit": "%", "AxisY.Factor": "1", "AxisY.Offset": "0",
                "AxisY.DataSrc": "eDataSrcNone", "AxisY.DataAddr": "$0",
            },
        ),
        row(
            Name="Inverse Map", IdName="KFINV", FolderName="Fuel", Type="eZweidimInverse",
            DataOrg="eByte", bSigned="1", Columns="2", Rows="2", Precision="1",
            **{
                "Fieldvalues.Unit": "deg",
                "Fieldvalues.Factor": "0.75",
                "Fieldvalues.Offset": "-22.5",
                "Fieldvalues.StartAddr": "$10200",
            },
        ),
        # Skipped: reciprocal
        row(
            Name="Recip Skip", IdName="REC1", FolderName="Skip", Type="eEinzel",
            DataOrg="eHiLo", bReciprocal="1", Columns="1", Rows="1",
            **{"Fieldvalues.StartAddr": "$10300", "Fieldvalues.Factor": "1", "Fieldvalues.Offset": "0"},
        ),
        # Skipped: non-zero SkipBytes
        row(
            Name="Strided Skip", IdName="STR1", FolderName="Skip", Type="eEindim",
            DataOrg="eByte", SkipBytes="1", Columns="4", Rows="1",
            **{"Fieldvalues.StartAddr": "$10310", "Fieldvalues.Factor": "1", "Fieldvalues.Offset": "0"},
        ),
        # Skipped: additive axis
        row(
            Name="AddAxis Skip", IdName="ADD1", FolderName="Skip", Type="eEindim",
            DataOrg="eByte", Columns="4", Rows="1",
            **{
                "Fieldvalues.StartAddr": "$10320", "Fieldvalues.Factor": "1", "Fieldvalues.Offset": "0",
                "AxisX.DataSrc": "eEpromAdd", "AxisX.DataAddr": "$10330", "AxisX.DataOrg": "eByte",
            },
        ),
    ]
    return ("\r\n".join(rows) + "\r\n").encode("latin-1")


def test_parse_convert_and_roundtrip(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "gobhome"))
    raw = _sample_csv()
    # Fix typo helper check: ensure Fieldvalues__ isn't in header
    assert winols_csv.is_winols_csv(raw)
    csv_path = tmp_path / "mappack.csv"
    csv_path.write_bytes(raw)

    info = winols_csv.inspect_winols_csv(str(csv_path))
    assert info["writes_file"] is False
    assert info["total_entries"] == 6
    assert info["convertible_constants"] == 1
    assert info["convertible_tables"] == 2
    assert info["skipped_count"] == 3

    exp = winols_csv.export_winols_csv_to_xdf(str(csv_path), base_offset="0x10000", install_to_user_xdfs=True)
    assert exp["writes_file"] is True
    assert exp["installed_to_user_xdfs"] is True
    xdf_path = Path(exp["xdf_path"])
    assert xdf_path.parent == tmp_path / "gobhome" / "xdfs"
    xf = maps.XdfFile.from_string(xdf_path.read_text("utf-8"))
    assert len(xf.constants) == 1
    assert xf.constants[0].embedded.address == 0x10
    assert len(xf.tables) == 2
    fuel = next(t for t in xf.tables if t.title == "Fuel Map")
    assert fuel.embedded.address == 0x100
    assert fuel.embedded.little_endian is True
    assert fuel.x is not None and fuel.x.embedded is not None and fuel.x.embedded.address == 0x80
    assert "e-" not in (fuel.math or "")
    inv = next(t for t in xf.tables if t.title == "Inverse Map")
    assert inv.embedded.column_major is True
    assert inv.embedded.signed is True

    # Round-trip XDF -> WinOLS CSV
    back = winols_csv.export_xdf_to_winols_csv(str(xdf_path))
    assert back["exported_items"] == 3
    back_parsed = winols_csv.parse_winols_csv(Path(back["csv_path"]).read_bytes())
    assert len(back_parsed.entries) == 3
    fuel_b = next(e for e in back_parsed.entries if e.name == "Fuel Map")
    assert fuel_b.address == 0x100 and fuel_b.data_org == "eLoHi"
    assert fuel_b.axis_x.address == 0x80 and fuel_b.axis_x.source == "eRom"


def test_winols_csv_safety_api_cli(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv(resources.HOME_ENV, str(tmp_path / "gobhome"))
    assert "/api/tools/winols-csv" in ROUTES_POST
    csv_path = tmp_path / "ok.csv"
    csv_path.write_bytes(_sample_csv())

    link = tmp_path / "link.csv"
    link.symlink_to(csv_path)
    with pytest.raises(winols_csv.WinolsCsvError):
        winols_csv.inspect_winols_csv(str(link))

    bad = tmp_path / "bad.csv"
    bad.write_text("col1,col2\n1,2\n", encoding="utf-8")
    with pytest.raises(winols_csv.WinolsCsvError):
        winols_csv.inspect_winols_csv(str(bad))

    api_obj = OfflineTuneToolsMixin()
    code, res = api_obj.post_tools_winols_csv({"action": "inspect", "path": str(csv_path)})
    assert code == 200 and res["total_entries"] == 6
    code, _ = api_obj.post_tools_winols_csv({"action": "inspect", "path": str(csv_path), "bogus": 1})
    assert code == 400
    code, _ = api_obj.post_tools_winols_csv({"action": "to-xdf", "path": str(csv_path), "install_to_user_xdfs": "yes"})
    assert code == 400

    proc = subprocess.run(
        [sys.executable, "-m", "guzzionboard", "winols-csv", "inspect", str(csv_path)],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0
    assert json.loads(proc.stdout)["convertible_tables"] == 2


def test_winols_csv_european_decimal_comma() -> None:
    """Single decimal commas inside ';'-delimited WinOLS CSVs parse as floats."""
    assert winols_csv._parse_float("0,75", 1.0) == pytest.approx(0.75)
    assert winols_csv._parse_float("-22,5", 0.0) == pytest.approx(-22.5)
    with pytest.raises(winols_csv.WinolsCsvError):
        winols_csv._parse_float("1,2,3", 1.0)


def test_winols_csv_from_xdf_contiguous_stride_and_inherited_endian():
    from guzzionboard import maps
    from guzzionboard import winols_csv as wc

    xdf_xml = '''<?xml version="1.0" encoding="utf-8"?>
<XDFFORMAT version="1.60">
  <XDFHEADER><deftitle>Inh</deftitle>
    <DEFAULTS datasizeinbits="8" signed="0" lsbfirst="1" float="0" />
    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x100" name="Flash" />
  </XDFHEADER>
  <XDFTABLE uniqueid="0x1"><title>T1</title>
    <XDFAXIS id="x"><indexcount>2</indexcount></XDFAXIS>
    <XDFAXIS id="y"><indexcount>2</indexcount></XDFAXIS>
    <XDFAXIS id="z"><EMBEDDEDDATA mmedaddress="0x10" mmedelementsizebits="16" mmedrowcount="2" mmedcolcount="2" mmedmajorstridebits="32" />
      <MATH equation="X"><VAR id="X" /></MATH></XDFAXIS>
  </XDFTABLE>
</XDFFORMAT>'''
    csv_bytes, meta = wc.convert_xdf_to_winols_csv(maps.XdfFile.from_string(xdf_xml))
    assert meta["exported_items"] == 1 and b"eLoHi" in csv_bytes
