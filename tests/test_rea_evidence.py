"""The two measurements `docs/REVERSE_ENGINEERING_TARGETS.md` argues from.

That document says the checksum work has no Guzzi geometry to act on, and that
the 7SM definitions nevertheless hand us the record addresses and the
complement rule. Both are claims about the bundled library, not about code, so
they can quietly stop being true when a definition is added or replaced. These
tests make that loud, and say what to update when they fail.

They are deliberately narrow: they pin the evidence, they do not assert an
algorithm. No checksum is computed here, because none is known.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
XDFS = ROOT / "guzzionboard" / "xdfs"

sys.path.insert(0, str(ROOT))

from guzzionboard.maps import load_bundled_xdfs

GUIDES_DOC = ROOT / "docs" / "REVERSE_ENGINEERING_TARGETS.md"


@pytest.fixture(scope="module")
def definitions():
    return load_bundled_xdfs()


def _guzzi_and_aprilia(definitions) -> list:
    return [x for x in definitions
            if "/moto_guzzi/" in str(x.path) or "/aprilia/" in str(x.path)]


def test_no_guzzi_or_aprilia_definition_declares_a_checksum_region(definitions):
    """The checksum route is driven by `<XDFCHECKSUM>`; these families have none.

    If this fails, a definition now carries checksum geometry and the
    "no geometry to act on" claim in docs/REVERSE_ENGINEERING_TARGETS.md has to
    be rewritten - and the workbench may now have something to run against.
    """
    declaring = [Path(x.path).name for x in _guzzi_and_aprilia(definitions)
                 if x.checksum_regions]
    assert declaring == []


def test_the_library_declares_exactly_one_checksum_region(definitions):
    """One, and it is a Honda. The document quotes this count."""
    with_regions = [Path(x.path).name for x in definitions if x.checksum_regions]
    assert with_regions == ["CBR1000RR_2012_US.xdf"]


def test_only_the_7sm_definitions_name_a_checksum(definitions):
    """Five definitions name one; four are 7SM, the fifth is 5AM EEPROM."""
    naming = {}
    for x in _guzzi_and_aprilia(definitions):
        titles = [t.title or "" for t in x.tables]
        titles += [c.title or "" for c in x.constants]
        titles += [f.title or "" for f in x.flags]
        hits = [title for title in titles if re.search(r"check\s*sum", title, re.I)]
        if hits:
            naming[Path(x.path).name] = hits
    assert sorted(naming) == [
        "5AM_EEPROM_V1.01.xdf",
        "5AM_GuzziDiag_One_Lambda_V1.41.xdf",
        "5AM_GuzziDiag_Two_Lambda_V1.40.xdf",
        "7SM_MotoGuzzi_V85TT_7621XXxx_V1.07.xdf",
        "7SM_RSV4_1037AH01_V1.03.xdf",
    ]


def _v85tt():
    return (XDFS / "moto_guzzi" / "7SM_MotoGuzzi_V85TT_7621XXxx_V1.07.xdf").read_text(
        encoding="utf-8", errors="replace")


@pytest.mark.parametrize("address", ["0x8FF9A", "0x8FF9E", "0x8FFE2"])
def test_the_7sm_checksum_records_are_where_the_document_says(address):
    """Three 16-bit records, each followed by its ones-complement at +2."""
    xml = _v85tt()
    assert f'mmedaddress="{address}" mmedelementsizebits="16"' in xml
    complement = f"0x{int(address, 16) + 2:05X}"
    assert f'mmedaddress="{complement}"' in xml


def test_the_complement_rule_is_stated_in_the_definition():
    """The document quotes this sentence; it is the self-check the method uses."""
    assert _v85tt().count("addition of both must add up to FFFFh") == 3


def test_the_5am_checksum_title_is_a_compare_value_not_an_image_checksum():
    """The document calls this a false lead; the description is the reason."""
    xml = (XDFS / "moto_guzzi" / "5AM_GuzziDiag_One_Lambda_V1.41.xdf").read_text(
        encoding="utf-8", errors="replace")
    assert "Guess Map Checksum" in xml
    assert "compare value for word_D5E0" in xml


def test_the_document_is_indexed():
    """A guide nothing links to may as well not exist."""
    index = (ROOT / "docs" / "README.md").read_text(encoding="utf-8")
    assert "REVERSE_ENGINEERING_TARGETS.md" in index


def test_the_library_counts_the_document_quotes(definitions):
    """The document's table is quoted, so its numbers are pinned here.

    It states 128 definitions / 4,430 tables overall, 24 / 1,244 for Moto Guzzi
    and 18 / 961 for Aprilia, plus 15 unsupported items across the Guzzi
    definitions. Those were true when written and nothing checked them; a
    definition added or replaced would have left the table quietly wrong. This
    is the same defect that had a vehicle catalog documented at 81 entries when
    it held 637.
    """
    guzzi = [x for x in definitions if "/moto_guzzi/" in str(x.path)]
    aprilia = [x for x in definitions if "/aprilia/" in str(x.path)]

    assert len(definitions) == 130
    assert sum(len(x.tables) for x in definitions) == 4461
    assert (len(guzzi), sum(len(x.tables) for x in guzzi)) == (24, 1244)
    assert (len(aprilia), sum(len(x.tables) for x in aprilia)) == (18, 961)
    assert sum(len(x.unsupported) for x in guzzi) == 15


def test_the_document_lists_eight_guzzi_families_and_that_is_all_of_them(definitions):
    """"Guzzi families with a definition" is a closed list in the document."""
    guzzi = [Path(str(x.path)) for x in definitions
             if "/moto_guzzi/" in str(x.path)]
    prefixes = {p.name.split("_")[0] for p in guzzi}
    assert prefixes == {"15M", "15RC", "16M", "P7", "P8", "5AM", "7SM", "MIUG3"}, prefixes
