"""What can actually be tuned on each motorcycle, and what is missing.

The workstation already ships 128 calibration definitions across 13 brands and a
complete offline tuning stack: render a definition against a dump, edit named
tables, diff, and build an evidence-backed tune file.  What it did not have was
a single place that answered the operator's first question - *for this bike, what
can I edit today, with which definition, which checksum, and what exactly blocks
the flash?*

That question has a short and unglamorous answer for several brands: nothing can
be edited, because no calibration definition exists for that ECU family.  The
point of this module is to say so in the same breath as the brands that do work,
rather than letting a 13-brand library look like 19 brands of support.

Every verdict here is derived from artifacts already in the tree:

* the catalog profiles (``guzzionboard/catalog/ecus``) for transport and gates;
* the bundled definition catalog (``guzzionboard/xdfs``) for what is editable;
* :mod:`guzzionboard.ecu_image_checksums` for which calibration checksum an
  image of that family carries;
* the guided workflow in :mod:`guzzionboard.tune_workflow`.

Nothing here promotes a capability.  The two stage names are deliberately
narrow: ``offline-edit`` means an image can be edited and checksum-repaired on
this machine, and ``flash`` is reported as ``blocked`` whenever the catalog's own
write gate is closed. Reviewed-source session authorization is reported
separately from this default gate and from hardware-test status. A definition
that renders is not a licence to program an ECU.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

from . import ecu_image_checksums, in_image_checksum, maps, resources
from .catalog import ecu_family_document, load_catalog
from .checksums import ChecksumProvider, ChecksumUnavailable

SCHEMA = "guzzionboard.tune-readiness/v1"

#: Stage names, in the order an operator meets them.
STAGES = ("definition", "image", "edit", "checksum", "flash")

#: The catalog profile that a given catalog make routes to for tuning purposes.
#: These are the profiles the *definitions* are authored against; a make missing
#: from this table has no default profile and is reported as unmapped rather
#: than guessed.  Where several profiles fit one make, the entry names the most
#: common one and the alternatives are listed in ``MAKE_ALTERNATE_PROFILES``.
MAKE_PROFILE = {
    "Aprilia": "5am",
    "Benelli": "walbro_ecua1_offline",
    "Buell": "buell_ddfi_eeprom",
    "BMW Motorrad": "mbc1",
    "CFMoto": "cfmoto_bosch_mse6_offline",
    "Ducati": "5am",
    "Energica": "energica_eva_can_research",
    "GasGas": "15p",
    "Gilera": "5am",
    "Harley-Davidson": "harley_delphi_can_uds",
    "Honda": "honda_pgmfi_research",
    "Husqvarna": "mbc1",
    "Indian": "indian_springfield_j1939_research",
    "Kawasaki": "kawasaki_versys650_2012",
    "KTM": "kmsk16_kline_research",
    "Malaguti": "miug3",
    "Mash": "delphi_mt05_kline_research",
    "Moto Guzzi": "5am",
    "Moto Morini": "5am",
    "Piaggio": "miug3",
    "Royal Enfield": "generic_obd_can_11bit",
    "Scomadi": "miug3",
    "Sur-Ron": "surron_light_bee_rs485_research",
    "Suzuki": "suzuki_gsxr1000_2004",
    "Triumph": "triumph_bonneville_865_2009",
    # Vespa's own small-block models split across two families: GTS/GTV/LX/S and
    # the 946/Primavera Sprint run MIU G3 or MIU1 depending on year, and the
    # archive attributes "IAW MIUG Vespa GTS300" files to the Vespa brand.
    "Vespa": "miug3",
    "Yamaha": "yamaha_kline_research",
    "Zero Motorcycles": "zero_can_research",
}

MAKE_ALTERNATE_PROFILES = {
    "Aprilia": ("7sm", "miug3", "15p", "sagem_mc_offline"),
    "Benelli": ("sagem_mc_offline",),
    "BMW Motorrad": ("bmw_r1200gs_k25_can_research",),
    "CFMoto": ("cfmoto_450mt_can_research",),
    "Ducati": ("59m", "15m", "16m"),
    "GasGas": ("continental_m3c_tpi_offline",),
    "Gilera": ("15p", "miu1"),
    # Five more Honda routes: each of these ships a definition whose declared
    # checksum a hash-scoped provider already claims, and each is what the
    # catalogued vehicles point at - but no make was ever wired to them, so
    # CBR500R/CB500F/CB500X 2017-18, CRF110F, Grom 2013-15, Grom SF and the
    # Monkey 125 were unreachable while their capability was already built.
    "Honda": (
        "honda_cb500_mgz_a03", "honda_cbr1000rr_2012_us", "honda_cbr1000rr_mel",
        "honda_cb500_mjw", "honda_crf110f_kyk", "honda_msx125_k26_911",
        "honda_msx125_k26_sf", "honda_z125m_k0f", "honda_shindengen_offline",
        "honda_cbr250rr_k64_offline", "honda_cbr1000rr_mkf_offline",
        "honda_vfr1200f_mge_offline", "honda_cbr1000rr_sc59_offline",
        "honda_cbr1000rr_sc57_offline", "honda_cbr600rr_offline",
        "honda_cb650_offline", "honda_cb500_offline",
        "honda_cb1000r_mfn_offline", "honda_cb600f_mgm_offline",
        "honda_cbf1000f_mgj_offline", "honda_crf450r_men_offline",
        "honda_xadv750_mkh_offline", "honda_vfr800f_mjm_offline",
        "honda_beat_pop_k61_offline", "honda_keihin_h8c_offline",
        "honda_keihin_m16c_offline",
    ),
    "Moto Guzzi": ("7sm", "miug3", "15rc", "15m", "16m", "p8", "p7", "miug4", "11mp"),
    "Piaggio": ("15p", "miu1"),
    "Vespa": ("miu1",),
    "Harley-Davidson": ("harley_j1850_harleydroid", "harley_delphi_offline"),
    "Husqvarna": ("continental_m3c_tpi_offline", "ktm_keihin_offline"),
    "Kawasaki": (
        "kawasaki_er6n_2006", "kawasaki_kds3_can_research",
        "kawasaki_kds_generic_research", "kawasaki_kds_research",
        "kawasaki_ninja650_2023_2026", "kawasaki_ninja7_hybrid",
        "kawasaki_z650_2023_2026", "kawasaki_zx6r_636_2024_2026",
    ),
    "KTM": ("continental_m3c_tpi_offline", "ktm_keihin_offline", "ktm_1390_can_research"),
    "Suzuki": (
        "suzuki_sv650_2003", "suzuki_sv650ak7_2007", "suzuki_dl650_2017_research",
        "suzuki_gsxr600_2011", "suzuki_sds_generic_research",
        "suzuki_sds_gsxr_research", "suzuki_hayabusa_gen2_research",
        "suzuki_denso_sh_offline", "suzuki_denso_m32r_offline",
        "suzuki_denso_rh850_offline",
    ),
    "Triumph": (
        "triumph_can_research", "triumph_daytona_675_2012",
        "triumph_keihin_offline", "sagem_mc_offline",
    ),
    "Yamaha": ("yamaha_denso_rh850_offline", "yamaha_cp3_can_research", "yamaha_r9_can_research"),
    "Zero Motorcycles": ("zero_sr_battery_can_research",),
}

#: Catalog profile -> the family id an in-image-checksum verdict is recorded
#: under.  Explicit for the same reason as ``DEFINITION_FAMILIES``: a fuzzy join
#: would one day attach "no checksum exists" to a family that has one.
#: Kawasaki is deliberately one id: no Kawasaki family has an image to scan, so
#: every Kawasaki profile resolves to the same "have not looked" verdict.
ABSENT_CHECKSUM_FAMILIES = {
    "buell_ddfi_eeprom": "buell_ddfi_eeprom",
    "harley_delphi_can_uds": "harley_delphi_can_uds",
    "harley_j1850_harleydroid": "harley_delphi_can_uds",
    "harley_delphi_offline": "harley_delphi_can_uds",
}
KAWASAKI_CHECKSUM_FAMILY = "kawasaki_all"

#: Definition ``family`` strings (from ``xdfs/catalog.json``) that belong to a
#: catalog profile.  The two vocabularies grew up separately - a definition says
#: "5AM", the catalog says ``5am`` - so the join is explicit and testable
#: instead of fuzzy-matched at runtime, where a near-miss would attach a Ducati
#: definition to a Guzzi profile.
DEFINITION_FAMILIES = {
    "5am": ("5AM",),
    "7sm": ("7SM",),
    "miug3": ("MIUG3",),
    "mbc1": ("MBC1",),
    "p7": ("P7",),
    "p8": ("P8",),
    "15m": ("15M",),
    "15rc": ("15RC",),
    "15p": ("15P",),
    "16m": ("16M",),
    "59m": ("59M",),
    "miu1": ("MIU1",),
    "honda_cb500_mgz_a03": ("CB500-MGZ-A03",),
    "honda_cb500_mjw": ("CB500-MJW",),
    "honda_cbr1000rr_2012_us": ("CBR1000RR-2012-US",),
    "honda_cbr1000rr_mel": ("CBR1000RR-MEL",),
    "honda_crf110f_kyk": ("CRF110F-KYK-D12",),
    "honda_msx125_k26_911": ("MSX125-K26-911",),
    "honda_msx125_k26_sf": ("MSX125-K26-B13", "MSX125-K26-C31"),
    "honda_z125m_k0f": ("Z125M-K0F-A01",),
    # The 13 definitions the archive actually ships, by their own family names.
    # ORPHAN_FAMILIES repeats them so the orphan list stays honest if this join
    # is ever removed; a test pins that the two lists cannot disagree silently.
    "buell_ddfi_eeprom": (
        "BUEIA", "BUEIB", "BUEJA", "BUECB", "BUEGB", "BUEGC", "BUEOD",
        "BUEWD", "BUEYD", "BUEZD", "B3R1D", "B3R2D", "B3R3D",
    ),
    "honda_pgmfi_research": (
        "HONDA-RESEARCH",
        "Honda Keihin VFR MGE-701",
        "Honda Keihin VFR MGE-773",
        "Honda Keihin VFR MGE-D41",
    ),
}

#: Definition families that ship in the library but belong to no catalog profile.
#: Buell is the live example: thirteen BUExxD research adaptations are bundled and
#: the Buell DDFI tool chain is implemented, but ``catalog/vehicles.json`` maps no
#: Buell, so a make-by-make view would otherwise drop all thirteen silently.
#: Reported as an orphan rather than filed under some other make, which would be
#: the more comfortable lie.
#: Empty now that ``buell_ddfi_eeprom`` exists and ``DEFINITION_FAMILIES`` maps
#: the thirteen Buell files onto it.  The dict is kept rather than deleted so the
#: mechanism stays exercised: a definition family with no profile still has to be
#: reported somewhere instead of vanishing from a make-by-make view.
ORPHAN_FAMILIES: dict[str, tuple[str, ...]] = {}

#: The calibration checksum each **Marelli** definition family's images carry, by
#: the algorithm names in :mod:`guzzionboard.ecu_image_checksums`, plus the two
#: family ids whose value travels in the programming frame rather than on disk.
#: This table is not the whole answer: Honda's nine Keihin families are covered by
#: hash-scoped providers that this by-family table cannot express, so a profile is
#: resolved through :func:`checksum_sources` - its definitions' own declared
#: checksum names first, then this table as the family-level fallback.
FAMILY_CHECKSUMS: dict[str, tuple[str, ...]] = {
    "7sm": ("marelli_7sm",),
    "15m": ("marelli_15x",),
    "15rc": ("marelli_15x",),
    "15p": ("marelli_15x",),
    "5am": ("marelli_5x",),
    "59m": ("marelli_5x",),
    "miug3": ("marelli_miug3",),
    "miu1": ("marelli_miu1",),
    # Keihin's modulo-256 tail byte. Mapped here for the one profile whose whole
    # family depends on it: the twelve research definitions under
    # `honda_pgmfi_research` declare no checksum of their own, so the family-level
    # table is the only thing that can make those images editable. The twelve
    # adapted `*_gob.xdf` families are certified by their own hash-scoped
    # providers and never reach this fallback.
    "honda_pgmfi_research": ("honda_keihin",),
    # Dedicated offline container / gated-flat-flash profiles whose shipped
    # in-image checksum family lives in ``ecu_image_checksums.VERIFIERS``
    # (matching ``harley_delphi_offline``, which resolves via
    # ``in_image_checksum.json``). Because these profiles carry no bundled XDF,
    # their ``edit`` stage stays ``unavailable`` and ``tunable_offline`` counts
    # are unchanged; only the ``checksum`` stage stops falsely reporting that no
    # algorithm is implemented.
    "triumph_keihin_offline": ("triumph_keihin_hex",),
    "cfmoto_bosch_mse6_offline": ("bosch_mse6",),
    "sagem_mc_offline": ("sagem_tuneecu_hex",),
    "ktm_keihin_offline": ("ktm_keihin_hex",),
    "walbro_ecua1_offline": ("walbro_tuneecu_hex",),
    "continental_m3c_tpi_offline": ("continental_m3c",),
    "suzuki_denso_sh_offline": ("suzuki_denso_sh",),
    "suzuki_denso_m32r_offline": ("suzuki_denso_m32r",),
    "suzuki_denso_rh850_offline": ("suzuki_denso_rh850",),
    "yamaha_denso_rh850_offline": ("yamaha_denso_rh850",),
    "honda_shindengen_offline": ("honda_shindengen",),
    "honda_cbr250rr_k64_offline": ("honda_keihin",),
    "honda_cbr1000rr_mkf_offline": ("honda_keihin",),
    "honda_vfr1200f_mge_offline": ("honda_keihin",),
    "honda_cbr1000rr_sc59_offline": ("honda_keihin",),
    "honda_cbr1000rr_sc57_offline": ("honda_keihin",),
    "honda_cbr600rr_offline": ("honda_keihin",),
    "honda_cb650_offline": ("honda_keihin",),
    "honda_cb500_offline": ("honda_keihin",),
    "honda_cb1000r_mfn_offline": ("honda_keihin",),
    "honda_cb600f_mgm_offline": ("honda_keihin",),
    "honda_cbf1000f_mgj_offline": ("honda_keihin",),
    "honda_crf450r_men_offline": ("honda_keihin",),
    "honda_xadv750_mkh_offline": ("honda_keihin",),
    "honda_vfr800f_mjm_offline": ("honda_keihin",),
    "honda_beat_pop_k61_offline": ("honda_keihin",),
    "honda_keihin_h8c_offline": ("honda_keihin",),
    "honda_keihin_m16c_offline": ("honda_keihin",),
}

#: Human labels for the brand groups, kept next to the definition catalog's own
#: vocabulary so the readiness view and the map library never disagree.
BRAND_LABELS = dict(maps.BRAND_LABELS)

#: Catalog make name -> the ``brand`` slug the definition catalog uses.  They do
#: not always agree (the library says ``morini`` where the catalog says
#: ``Moto Morini``), and guessing would attach a Ducati definition to a Guzzi.
MAKE_BRAND_SLUG = {
    "Aprilia": "aprilia",
    "BMW Motorrad": "bmw",
    "Ducati": "ducati",
    "GasGas": "gasgas",
    "Gilera": "gilera",
    "Honda": "honda",
    "Husqvarna": "husqvarna",
    "Malaguti": "malaguti",
    "Moto Guzzi": "moto_guzzi",
    "Moto Morini": "morini",
    "Piaggio": "piaggio",
    "Scomadi": "scomadi",
}


def _definition_rows() -> list[dict]:
    """Catalog entries for the bundled definitions, keyed by filename."""
    return list(maps.load_xdf_catalog().values())


def _brand_of(make: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "_", make.lower()).strip("_")
    return slug


def _families_for_profile(profile_id: str) -> tuple[str, ...]:
    return DEFINITION_FAMILIES.get(profile_id, ())


@lru_cache(maxsize=1)
def _bundled_family_index() -> dict[tuple[str, str], list[dict]]:
    """``(brand_label, family)`` → definitions, from the shipped library."""
    index: dict[tuple[str, str], list[dict]] = {}
    for row in _definition_rows():
        brand = str(row.get("brand") or "")
        family = str(row.get("family") or "")
        if not brand or not family:
            continue
        index.setdefault((brand, family), []).append(row)
    return index


def _row_belongs_to_make(row: dict, make: str) -> bool:
    """Whether the definition archive publishes this file for that make."""
    brand = MAKE_BRAND_SLUG.get(make, _brand_of(make))
    if str(row.get("brand") or "") == brand:
        return True
    for used in row.get("used_by") or []:
        if isinstance(used, dict) and str(used.get("brand") or "") == brand:
            return True
    return False


#: Words in a definition's label that describe the archive or the edit scope
#: rather than a motorcycle, so they must not count as naming a model.
_LABEL_NOISE = frozenset(
    "honda ducati moto guzzi aprilia bmw kawasaki suzuki yamaha harley davidson "
    "triumph royal enfield gasgas husqvarna malaguti gilera piaggio vespa scomadi "
    "morini buell research only scoped offline adaptation the and for with "
    "data settings file filename title says verify before use endian "
    "conflicts default".split()
)


def _atoms(text: str) -> frozenset[str]:
    """Alpha/digit runs, so ``750SS``, ``750 SS`` and ``750-SS`` agree.

    Splitting only on non-alphanumerics is not enough: the archive writes
    ``Ducati 750SS`` where the catalog says ``750 SS``, and ``M900`` where it
    says ``Monster 900``. Digit runs are kept (a displacement is part of a
    model name), and letter runs are kept however short, because ``SS`` and
    ``S`` are how the archive distinguishes variants.
    """
    pieces = re.findall(r"[a-z]+|[0-9]+", text.lower())
    return frozenset(p for p in pieces if p not in _LABEL_NOISE)


#: Catalog model name -> the atoms a definition uses for it, where the archive
#: does not spell the model the way the catalog does.  Every entry is taken from
#: a bundled file's own label, not from a guess:
#:
#: * ``Superbike 848`` -> the archive says ``Ducati 848``; "Superbike" is the
#:   catalog's series label and appears in no definition name.
#: * ``Multistrada 1000 DS`` -> ``Ducati MTS1000`` (MTS is Ducati's own code).
#: * ``Monster S2R 800`` -> ``Ducati S2-800R``.
#: * ``Sport 1000`` / ``Paul Smart 1000 LE`` -> ``Ducati SC1000`` (SportClassic),
#:   with the PaulSmart variant named explicitly.
#: * ``749 (IAW 5AM)`` -> the catalog appends the family to disambiguate a model
#:   it lists twice; the definition says ``749``.
#:
#: This table only ever *adds* a name to a search. It cannot make a definition
#: certify a bike: the checksum and the edit gate are unchanged by it.
#: Each entry below is exercised by a bundled definition; a test refuses an
#: alias that matches nothing, so this cannot accumulate wishful mappings.
MODEL_ALIASES: dict[str, tuple[str, ...]] = {
    "Superbike 848": ("848",),
    "Superbike 1098": ("1098",),
    "Superbike 1098R": ("1098r",),
    "Superbike 1198": ("1198",),
    "Multistrada 1000 DS": ("mts1000",),
    "Multistrada 1100": ("mts1100",),
    "Monster S2R 800": ("s2 800r",),
    "Monster S2R 1000": ("s2 1000r",),
    "Sport 1000": ("sc1000",),
    "GT 1000": ("sc1000",),
    "Paul Smart 1000 LE": ("sc1000 paulsmart",),
}


def _name_forms(model: str) -> list[frozenset[str]]:
    """Every atom-set under which a definition might name ``model``.

    Ordered: the model's own name first, then the generic alias, then the
    model's own *described* name.  The last form strips a trailing parenthetical
    something-in-parens - ``V7 III (MIU G3)`` - because that is how the catalog
    disambiguates a model it lists under two families, not part of the name a
    definition would use.
    """
    described = re.sub(r"\s*\([^)]*\)\s*$", "", model)
    raw = [model] + list(MODEL_ALIASES.get(model, ()))
    if described and described != model:
        raw.append(described)
    forms = [frozenset(_atoms(text)) for text in raw]
    return [f for f in forms if f]


def models_named_by_a_definition(profile_id: str, make: str | None = None) -> list[str]:
    """Catalogued models that some shipped definition actually names.

    A profile being editable is a statement about the *family*, not about every
    motorcycle routed to it.  The twelve Honda PGM-FI research definitions and
    their nine adapted cousins name a particular calibration, and the other
    seventy-odd models under that profile have no definition naming them at all.
    Counting them as covered is how "109 editable models" gets said when the
    definitions name twelve.

    Matching is coverage-first: every atom of a name form must appear in one
    definition's label (or its ``used_by`` text).  Whole atoms, never
    substrings, so ``CB500X`` is not credited to a file written for ``CB500F``.

    The direction is *all of the model's name inside the definition's label*,
    not the reverse, because the archive names a series where the catalog lists
    trims: a definition labelled ``V7 III`` covers ``V7 III Stone``, ``V7 III
    Special`` and so on, and one labelled ``RS4 125`` covers the catalog's
    ``RS4 125``.  Requiring the definition's whole label instead would credit
    almost nothing - labels carry part numbers and version stamps.

    Without ``make`` this scans every make catalogued on the profile, because a
    family is shared - the 15M carries both Moto Guzzi and Ducati rows, and a
    make-scoped vehicle query silently dropped the Ducatis.
    """
    return [model for model, how in model_coverage(profile_id, make).items()
            if how == "named"]


#: Words that carry no model identity.  Stripped from an *applicability* claim
#: (a definition's free-text description) before matching, and never from a
#: model's own name - this is only used to loosen prose, never identity.
APPLICABILITY_NOISE = frozenset({
    "and", "are", "based", "ecu", "for", "from", "is", "map", "maps", "not",
    "one", "on", "or", "para", "parameters", "see", "the", "this", "two",
    "values", "with", "xdf", "mg",
})


def _fits_atoms(text: str) -> frozenset[str]:
    """Atoms of a free-text applicability statement.

    A description says "the Norge GT 8V and Stelvio 8V", naming each bike
    without the catalog's displacement - so the rule is coverage over *named
    components*: every word of the model that also appears in the statement
    must appear there, allowing the statement to name the model more loosely.
    """
    return frozenset(a for a in _atoms(text) if a not in APPLICABILITY_NOISE)


def _definition_atom_sets(profile_id: str, make: str | None) -> list[tuple[str, frozenset, frozenset]]:
    """``(definition, name-atoms, applicability-atoms)`` for every definition.

    The two are kept apart on purpose.  A definition's ``label`` and ``used_by``
    text name the calibration it was written for.  Its ``description`` is where
    the archive states what the file *fits* - "This XDF is for the Norge GT 8V
    and Stelvio 8V > 2011" - which is applicability, not identity, and the two
    are not the same claim.
    """
    out: list[tuple[str, frozenset, frozenset]] = []
    for row in definitions_for_profile(profile_id, make):
        name: set[str] = set()
        name |= _atoms(str(row.get("label") or ""))
        for used in row.get("used_by") or []:
            if isinstance(used, dict):
                name |= _atoms(str(used.get("label") or ""))
        fits: set[str] = set()
        try:
            definition = _load_definition(str(row.get("xdf_filename") or ""))
        except (maps.XdfError, KeyError):
            definition = None
        if definition is not None:
            fits |= _fits_atoms(str(getattr(definition, "description", "") or ""))
        out.append((str(row.get("label") or ""), frozenset(name), frozenset(fits)))
    return out


def _states_fit(form: frozenset[str], statement: frozenset[str]) -> bool:
    """Does an applicability statement name this model?

    Deliberately *not* looser than identity matching, after trying to be.  The
    archive writes "Norge GT 8V" where the catalog lists "Norge 1200 GT 8V",
    and allowing a statement to omit the displacement looked right - but it
    also credited "Monster 1000 S" to a **Monster S4** file and "ST4 S" to an
    **ST3 S** one, because one short word in a description is enough to bridge
    two different motorcycles.  A wrong "can open this" is worse than a missed
    one, so a statement has to name the model exactly.

    The floor of two atoms stays: it keeps a bare "Ducati" from claiming a range.
    """
    return len(form) >= 2 and form <= statement


def model_coverage(profile_id: str, make: str | None = None) -> dict[str, str]:
    """Catalogued models this profile can serve, and how it can serve them.

    ``named``      - a definition's label names this calibration
    ``applicable`` - a definition's description says it *fits* this model, but
                     the file is not calibrated to it

    ``applicable`` is a weaker claim and is reported as such: a 5AM definition
    whose description says it fits the Norge GT 8V does not carry that bike's
    calibration, so its tables are the family's layout opened against a binary
    the file does not claim to be.
    """
    catalog = load_catalog()
    atoms = _definition_atom_sets(profile_id, make)
    name_sets = [a for _, a, _ in atoms if a]
    fit_sets = [(label, b) for label, _, b in atoms if b]

    vehicles = [v for v in catalog.vehicles
                if v.ecu == profile_id and (make is None or v.make == make)]
    coverage: dict[str, str] = {}
    for model in sorted({v.model for v in vehicles}):
        forms = _name_forms(model)
        if any(form <= other for form in forms for other in name_sets):
            coverage[model] = "named"
        elif any(_states_fit(form, other) for form in forms
                 for _, other in fit_sets):
            coverage[model] = "applicable"
    return coverage


def definitions_for_profile(profile_id: str, make: str | None = None) -> list[dict]:
    """Bundled definitions authored for a profile's family, optionally per make.

    The family is shared across brands - one 5AM layout is published for Ducati,
    Aprilia and Moto Guzzi - so without ``make`` this is the whole family and a
    per-make view has to filter.  Filtering by the archive's own ``used_by``
    list is what stops "Moto Guzzi: 32 definitions" from counting Ducati files.
    """
    families = _families_for_profile(profile_id)
    rows: list[dict] = []
    for (_brand, family), entries in _bundled_family_index().items():
        if family not in families:
            continue
        rows.extend(
            row for row in entries
            if make is None or _row_belongs_to_make(row, make)
        )
    return sorted(rows, key=lambda row: (
        bool(row.get("research_only")),
        str(row.get("brand") or ""),
        str(row.get("xdf_filename") or ""),
    ))


def _authored_index(directory: str) -> list[dict]:
    """Cache unreviewed definition metadata until the directory contents change."""
    return [dict(row) for row in
            _authored_index_cached(directory, _directory_signature(directory))]


def _directory_signature(directory: str) -> tuple:
    try:
        return tuple(sorted(
            (p.name, p.stat().st_size, p.stat().st_mtime_ns)
            for p in Path(directory).glob("*.[xX][dD][fF]")
        ))
    except OSError:
        return ("<missing>",)


@lru_cache(maxsize=64)
def _authored_index_cached(directory: str, _signature: tuple) -> tuple[dict, ...]:
    rows: list[dict] = []
    for xdf in maps.load_xdfs(directory):
        if not xdf.path:
            continue
        info = maps.fitment(xdf.path)
        rows.append({
            "xdf_filename": Path(xdf.path).name,
            "path": xdf.path,
            "family": str(info.get("family") or ""),
            "profile": xdf.authored_profile,
            "title": xdf.title,
            "tables": len(xdf.tables),
            "brand": info.get("brand", ""),
            "review_status": xdf.review_status,
            "authored": True,
            "recovered": Path(directory) == resources.recovered_xdf_dir(),
            "research_only": False,
            "catalogued": bool(info.get("catalogued")),
            # An unreviewed definition has to declare how much of itself is
            # internally consistent, because nothing else vouches for it.
            "overlaps": len(overlapping_tables(xdf)),
        })
    return tuple(rows)


def _conflict_note(rows: list[dict]) -> str:
    """The sentence a reader needs when a recovered file disagrees with itself.

    Stated next to the stage rather than buried, because "editable offline" over
    a file with colliding tables would otherwise read as more than it is.
    """
    conflicts = sum(row.get("overlaps", 0) for row in rows)
    if not conflicts:
        return ""
    tables = sum(row.get("tables", 0) for row in rows)
    return (
        f"; {conflicts} of its {tables} tables declare windows that collide with "
        "another table's, so those rows cannot all be right - the rest are "
        "internally consistent"
    )


def table_spans(xdf) -> list[tuple[int, int, int, int, str]]:
    """Every addressed table as ``(start, end, rows, cols, title)``, sorted.

    The width of a cell is **per table**: a definition may mix 8- and 16-bit
    elements, and assuming a halfword everywhere invented 205 collisions in a
    file that has none.  The Suzuki GSX-R definition is 567 halfword tables and
    224 byte tables, and once each is measured with its own element size its
    windows tile exactly - Phase 1 ends where Phase 2 begins.  Getting this wrong
    in the conservative direction would have condemned a sound definition, which
    is its own kind of fabrication.
    """
    spans = []
    for table in xdf.tables:
        embedded = table.embedded
        if embedded is None or embedded.address is None:
            continue
        size_bits = embedded.size_bits or xdf.default_size_bits or 8
        size = embedded.rows * embedded.cols * size_bits // 8
        spans.append((embedded.address, embedded.address + size,
                      embedded.rows, embedded.cols, table.title))
    return sorted(spans)


def overlapping_tables(xdf) -> list[str]:
    """Tables whose declared windows collide with another table's.

    A definition can overlap itself legitimately, and getting this test wrong
    would condemn a sound file: consecutive shift-phase curves butt end to end,
    and a sub-map is often a prefix of a larger one.  So two cases are allowed -
    identical grid geometry, and one grid being the other with fewer rows at the
    same column width.  Everything else is a genuine conflict, and a definition
    whose tables disagree about where they live cannot be trusted about any of
    them.

    This is the check that would have caught the withdrawn Yamaha file on the
    day it shipped, where Fuel 0xB18E-0xB3AE contained Start Enrich 0xB39E-0xB5BE
    and no relationship between the two justified it.
    """
    spans = table_spans(xdf)
    conflicts: set[str] = set()
    for index, (start, end, rows, cols, title) in enumerate(spans):
        for (start2, end2, rows2, cols2, title2) in spans[index + 1:]:
            if start2 >= end:
                break
            # Overlap is only legitimate when both start at the same address, so
            # one is a prefix of the other at the same column width (a sub-map
            # carved out of a bigger map).  Two tables of *identical* geometry
            # where the second starts partway into the first are a shifted
            # duplicate, not a prefix - that was the Yamaha file's actual defect
            # (Fuel 0xB18E + 544 bytes against Start Enrich 0xB39E), and an
            # earlier version of this rule waved it through on equal widths.
            if not (start == start2 and cols == cols2):
                conflicts.add(title)
                conflicts.add(title2)
    return sorted(conflicts)


def authored_definitions(profile_id: str) -> list[dict]:
    """Definitions authored for a profile that the archive does not ship.

    Two links, because the tool can have recorded either: the profile id the
    author named (the only one that works for a family with no catalog entry,
    which is exactly where authoring is needed) or, failing that, the definition
    family a catalogued file resolves to.
    """
    families = set(_families_for_profile(profile_id))
    bundled = {
        str(row.get("xdf_filename") or "")
        for row in definitions_for_profile(profile_id)
    }
    out = [
        row
        for directory in _definition_dirs()
        for row in _authored_index(str(directory))
        if row["xdf_filename"] not in bundled
        and (row["profile"] == profile_id or (row["family"] and row["family"] in families))
    ]
    return sorted(out, key=lambda row: (str(row["xdf_filename"]), str(row.get("path") or "")))


def _definition_dirs() -> tuple[Path, ...]:
    """Every directory an unreviewed definition can be read from.

    ``authored-xdfs`` is the per-user tool output; ``recovered-xdfs`` is what
    ships for definitions rebuilt from an attributable dump.  Both are kept out
    of the bundled library for the same reason - neither is reviewed - and both
    are read here so an authored or recovered definition counts the same way.
    """
    return (maps.authored_xdf_dir(), resources.recovered_xdf_dir())


def checksum_families(profile_id: str) -> list[str]:
    """In-image checksum algorithms shipped for a profile, if any."""
    return list(_checksum_families(profile_id))


@lru_cache(maxsize=256)
def _checksum_families(profile_id: str) -> tuple[str, ...]:
    """``FAMILY_CHECKSUMS`` plus anything the registry itself can prove."""

    families = list(FAMILY_CHECKSUMS.get(profile_id, ()))
    # A recorded verdict may name the algorithm family whose checksum this build
    # implements.  The *absent* verdicts name nothing to run, so they add nothing.
    recorded = in_image_checksum.verdict_for(
        ABSENT_CHECKSUM_FAMILIES.get(
            profile_id,
            KAWASAKI_CHECKSUM_FAMILY if profile_id.startswith("kawasaki_") else profile_id,
        )
    )
    if recorded is not None and recorded.algorithm:
        families.append(recorded.algorithm)
    return tuple(families)


@lru_cache(maxsize=1)
def shipped_checksum_providers() -> tuple[ChecksumProvider, ...]:
    """Every in-process checksum provider this build ships, once per process.

    The nine Honda Keihin providers are hash-scoped: each one refuses any image
    whose XDF SHA-256, stock image SHA-256, size or address base is not the single
    pinned combination it was adapted for.  They therefore cannot be selected by
    family name alone - the definition and the image decide - so they are indexed
    here by the checksum *name* each definition declares, which is what a
    definition-level lookup can match deterministically.

    Imported lazily: :mod:`guzzionboard.server` imports this module, and these
    three provider modules are otherwise the server's own concern.
    """
    from . import honda_keihin_offline, honda_mgz, honda_tuning

    return (
        honda_tuning.provider(),
        honda_mgz.provider(),
        *honda_keihin_offline.providers(),
    )


def provider_for_checksum_names(names: list[str]) -> ChecksumProvider | None:
    """The one shipped provider that claims every declared checksum name.

    ``None`` when none matches.  Two providers claiming the same name is a build
    defect rather than a preference, so it is refused instead of guessed:
    :class:`~guzzionboard.checksums.ChecksumUnavailable` is a ``ValueError``.
    """
    declared = [str(name) for name in names if str(name)]
    if not declared:
        return None
    matches = [p for p in shipped_checksum_providers() if p.supports(declared)]
    if len(matches) > 1:
        raise ChecksumUnavailable(
            "more than one shipped checksum provider claims "
            f"{', '.join(declared)}: "
            f"{', '.join(sorted(p.provider_id for p in matches))}"
        )
    return matches[0] if matches else None


def checksum_sources(profile_id: str, definitions: list[dict] | None = None) -> dict:
    """Where a profile's checksum comes from, per definition where that is known.

    A profile can be narrowed by several definitions that declare different
    checksums, so the answer is a list of sources rather than one verdict:

    * ``kind: "provider"`` - a shipped hash-scoped provider claims the checksum
      names that definition declares (the nine Honda Keihin files).  This is the
      stronger case: the build gate takes the provider and fills the slot.
    * ``kind: "in-image"`` - the family's algorithm is implemented in
      :mod:`guzzionboard.ecu_image_checksums`, so a built file can be verified and
      repaired on the local image.
    * ``kind: "program-frame"`` - the family's value is not stored in the image,
      so there is nothing on disk to certify.
    """
    if definitions is None:
        definitions = definitions_for_profile(profile_id)
    sources: list[dict] = []
    for row in definitions:
        try:
            xdf = _load_definition(str(row.get("xdf_filename") or ""))
        except (OSError, maps.XdfError):
            continue          # an unreadable file is reported by the library view
        declared = list(xdf.checksums or ())
        if not declared:
            continue
        provider = provider_for_checksum_names(declared)
        if provider is not None:
            sources.append({
                "kind": "provider",
                "definition": str(row.get("xdf_filename") or ""),
                "declared": declared,
                "provider": provider.provider_id,
                "provider_name": provider.name,
                "verified": bool(provider.verified),
                "note": provider.note,
            })
        else:
            sources.append({
                "kind": "unimplemented",
                "definition": str(row.get("xdf_filename") or ""),
                "declared": declared,
            })
    families = checksum_families(profile_id)
    if families:
        sources.append({
            "kind": "in-image" if any(
                f in ecu_image_checksums.VERIFIERS or f == "yamaha_mt" for f in families
            ) else "program-frame",
            "families": families,
            "definitions": [
                str(row.get("xdf_filename") or "") for row in definitions
                if not _declares_checksum(row)
            ],
        })
    return {"sources": sources}


@lru_cache(maxsize=1)
def _bundled_by_filename() -> dict[str, maps.XdfFile]:
    """The bundled library keyed by filename, parsed once per process."""
    return {
        Path(x.path).name: x for x in maps.load_bundled_xdfs() if x.path
    }


def _load_definition(filename: str) -> maps.XdfFile:
    """One bundled definition by filename."""
    try:
        return _bundled_by_filename()[filename]
    except KeyError:
        raise maps.XdfError(f"{filename!r} is not a bundled definition") from None


def _declares_checksum(row: dict) -> bool:
    try:
        return bool(_load_definition(str(row.get("xdf_filename") or "")).checksums)
    except (OSError, maps.XdfError):
        return False


def _checksum_status(profile_id: str, definitions: list[dict] | None = None) -> dict:
    """The checksum stage, resolved per definition and then per family.

    ``available`` means a *provider* exists that claims the checksum a definition
    actually declares, so the ordinary build gate can fill its slot.  Reporting a
    profile as uncertifiable while nine shipped providers claim its files would be
    the same lie in the other direction, so the provider id is carried in the
    answer and the edit stage reads the same verdict.
    """
    found = checksum_sources(profile_id, definitions)
    sources = found["sources"]
    providers = [s for s in sources if s["kind"] == "provider"]
    in_image = [s for s in sources if s["kind"] == "in-image"]
    frame = [s for s in sources if s["kind"] == "program-frame"]
    unsupported = [s for s in sources if s["kind"] == "unimplemented"]

    if providers:
        declared = sorted({name for s in providers for name in s["declared"]})
        return {
            "stage": "checksum",
            "status": "available",
            "route": "provider",
            # These are the names the definitions declare, not algorithm ids:
            # the provider is hash-scoped, so no algorithm is selected by family.
            "declared": declared,
            "families": [],
            "providers": sorted({s["provider"] for s in providers}),
            "definitions": sorted({s["definition"] for s in providers}),
            "reason": (
                "the shipped hash-scoped provider "
                f"{', '.join(sorted({s['provider'] for s in providers}))} claims "
                f"{', '.join(declared)} for "
                f"{', '.join(sorted({s['definition'] for s in providers}))}; it "
                "refuses any image that is not the pinned original, and it acts "
                "on the local file only"
            ),
            "note": (
                "A matching checksum is not an ECU's acceptance, a signature or a "
                "flash authorization."
            ),
        }
    if in_image:
        families = sorted({f for s in in_image for f in s["families"]})
        return {
            "stage": "checksum",
            "status": "available",
            "route": "in-image",
            "families": families,
            "reason": (
                "edited images can be verified and repaired with the shipped "
                "implementation, on the local file only"
            ),
        }
    if frame:
        families = sorted({f for s in frame for f in s["families"]})
        return {
            "stage": "checksum",
            "status": "report-only",
            "route": "program-frame",
            "families": families,
            "reason": (
                "this family's checksum is sent in the programming frame rather "
                "than stored in the image; there is nothing on disk to verify"
            ),
        }
    if unsupported:
        names = sorted({name for s in unsupported for name in s["declared"]})
        return {
            "stage": "checksum",
            "status": "unavailable",
            "families": [],
            "declared": names,
            "definitions": sorted({s["definition"] for s in unsupported}),
            "reason": (
                f"this definition declares {', '.join(names)}, but no shipped "
                "provider claims that checksum name"
            ),
        }
    # Two different "nothing available" cases read the same to a user and mean
    # opposite things about the hardware.  A family whose images carry no
    # checksum at all needs nothing recomputed after an edit; a family whose
    # images carry one this project has not implemented may well reject the
    # edit.  Only a recorded verdict may claim the first.
    family_key = ABSENT_CHECKSUM_FAMILIES.get(
        profile_id,
        KAWASAKI_CHECKSUM_FAMILY if profile_id.startswith("kawasaki_") else profile_id,
    )
    verdict = in_image_checksum.verdict_for(family_key)
    # A family whose algorithm this build ships was already served by the
    # in-image branch above; reaching here with one recorded would mean
    # ``checksum_families`` and the registry disagreed, and "not implemented
    # here" would then be a plain falsehood.  Say the true thing instead.
    if verdict is not None and verdict.algorithm and not in_image:
        return {
            "stage": "checksum",
            "status": "unavailable",
            "route": "in-image-unrouted",
            "families": [],
            "images_checked": verdict.images_checked,
            "evidence": list(verdict.evidence),
            "limits": list(verdict.limits),
            "reason": (
                f"this build implements the {verdict.family} checksum "
                f"({verdict.algorithm}), but the profile is not routed to it - a "
                "wiring gap here, not a missing algorithm"
            ),
        }
    if verdict is not None and verdict.verdict == "unimplemented" and not verdict.algorithm:
        # A recorded *field exists, algorithm unread* is the honest version of
        # "unavailable": it says a scan is owed rather than that nothing is there.
        return {
            "stage": "checksum",
            "status": "unavailable",
            "route": "recorded-unimplemented",
            "families": [],
            "images_checked": verdict.images_checked,
            "evidence": list(verdict.evidence),
            "limits": list(verdict.limits),
            "reason": (
                "a calibration checksum is evidenced to exist and is not "
                f"implemented here ({verdict.images_checked} images scanned); an "
                "edited image may be rejected by the ECU, and nothing here "
                "certifies one"
            ),
        }
    if verdict is not None and verdict.verdict == "absent":
        return {
            "stage": "checksum",
            "status": "not-applicable",
            "route": "no-in-image-checksum",
            "families": [],
            "images_checked": verdict.images_checked,
            "evidence": list(verdict.evidence),
            "limits": list(verdict.limits),
            "reason": (
                "this hardware stores no calibration checksum inside the image, "
                f"established over {verdict.images_checked} independent images: an "
                "edited image needs nothing recomputed. Nothing in this project "
                "can certify one either - see the limits"
            ),
        }
    return {
        "stage": "checksum",
        "status": "unavailable",
        "families": [],
        "reason": (
            "no in-image checksum algorithm is implemented for this family, "
            "so an edited image cannot be checksum-certified here"
        ),
    }



#: The three families whose checksum is transmitted in the programming frame
#: rather than stored in the image. The label is built from the constants in
#: ``ecu_image_checksums`` rather than restated, because two of the three were
#: wrong when they were hand-written (5AM claimed a range ending at the region
#: end, MIU1 claimed a window one byte short of its own).
_PROGRAM_FRAME_ALGORITHMS = {
    "marelli_5x": (
        f"byte sum 0x{ecu_image_checksums.IAW5X_SUM_START:04X}.."
        + " / ".join(
            f"0x{end:04X}" for end in ecu_image_checksums.IAW5X_SUM_WINDOWS.values()
        )
        + " (31 01 program frame)"
    ),
    "marelli_miu1": (
        f"byte sum 0x{ecu_image_checksums.MIU1_SUM_START:05X}.."
        f"0x{ecu_image_checksums.MIU1_SUM_END:05X} (31 01 program frame)"
    ),
    "marelli_miug3": (
        f"byte sum 0x{ecu_image_checksums.MIUG3_SUM_START:05X}.."
        f"0x{ecu_image_checksums.MIUG3_SUM_END:05X} (31 01 program frame)"
    ),
}


def program_frame_checksum(image: bytes) -> dict:
    """Compute the program-frame checksum for an image, without claiming a verdict.

    Five families store no checksum in the image: the value is computed from the
    flash payload and sent in the ``31 01`` routine-control frame that precedes
    the write. That means the value can be *computed* and shown, but an edited
    image can never be verified offline -- only the ECU can accept or reject the
    frame -- so ``verifiable_offline`` is always ``False`` here and must stay so.

    More than one family can recognise the same bytes. A ``0x50000`` image is a
    valid 5AM window *and* a valid MIU1 window (the latter when it carries the
    MIU1 upload magic), and the two sums differ. Choosing one silently would
    report a number that belongs to a different ECU, so an ambiguous image
    returns every candidate and no ``computed`` value.
    """
    image = bytes(image)
    candidates = []
    for name, fn in ecu_image_checksums.PROGRAM_FRAME_CHECKS.items():
        result = fn(image)
        if not result:
            continue
        records = ecu_image_checksums._records_list(result)
        if not records:
            continue
        candidate = {
            "algorithm": name,
            "label": _PROGRAM_FRAME_ALGORITHMS.get(name, name),
            "verifiable_offline": False,
        }
        first = records[0]
        if isinstance(first, dict):
            candidate["computed"] = first.get("computed")
            candidate["start"] = first.get("start")
            candidate["end"] = first.get("end")
            if first.get("caveat"):
                candidate["caveat"] = first["caveat"]
        candidates.append(candidate)

    if not candidates:
        return {
            "algorithm": None,
            "label": None,
            "computed": None,
            "verifiable_offline": False,
            "candidates": [],
            "reason": (
                "no program-frame family recognises this image, so there is "
                "nothing to compute; an image is only in this route when its "
                "family sends the checksum in the programming frame"
            ),
        }
    if len(candidates) > 1:
        return {
            "algorithm": None,
            "label": None,
            "computed": None,
            "verifiable_offline": False,
            "ambiguous": True,
            "candidates": candidates,
            "reason": (
                "more than one program-frame family recognises these bytes ("
                + ", ".join(str(c["algorithm"]) for c in candidates)
                + ") and their sums differ, so no single value is reported; "
                "the image does not identify its own ECU"
            ),
        }
    only = candidates[0]
    return {
        **only,
        "ambiguous": False,
        "candidates": candidates,
        "reason": (
            "this family's checksum is sent in the programming frame rather "
            "than stored in the image, so the value can be computed and shown "
            "but an edited image cannot be verified offline -- only the ECU "
            "can confirm it, when it accepts or rejects the frame"
        ),
    }


def _write_gate(profile) -> dict:
    memory = profile.memory or {}
    writable = bool(memory.get("write_supported"))
    from .source_tuning import authorization

    source = authorization(profile)
    return {
        "stage": "flash",
        "status": "open" if writable else "blocked",
        "write_supported": writable,
        # Static inventory is not the connected session gate. Eligibility must
        # not be counted as an open gate or hide outstanding readback limits.
        "source_write_authorization": source,
        "session_authorization_available": source["eligible"],
        "reason": ("Closed by default; the reviewed 5am_util flash contract can be "
                   "explicitly authorized in the connected session without a local bench test. "
                   "Engine-off, image, backup and per-write gates still apply; default "
                   "physical readback is incomplete." if source["eligible"] else
                   memory.get("write_blocked_reason")) or (
            "no write path is declared for this profile"
        ),
    }


def profile_readiness(profile_id: str, make: str | None = None) -> dict[str, Any]:
    """One catalog profile, described by what each tuning stage can do.

    ``make`` narrows the definition list to the files the archive publishes for
    that make; the profile's own verdict does not change with it.
    """
    catalog = load_catalog()
    profile = catalog.ecu(profile_id)
    definitions = definitions_for_profile(profile_id, make)
    # The checksum verdict is a property of the profile's family, so it is
    # resolved against every definition for the profile - a per-make view must
    # not change whether an image could be certified.
    checksum = _checksum_status(profile_id, definitions_for_profile(profile_id))

    # Definitions the operator authored for a family with none. They are not
    # bundled and not reviewed, so they are counted apart from the archive's and
    # never dressed up as shipped.
    authored = authored_definitions(profile_id)
    if definitions:
        definition_stage = {
            "stage": "definition",
            "status": "available",
            "definitions": len(definitions),
            "files": sorted({r["xdf_filename"] for r in definitions}),
            "research_only": sum(1 for r in definitions if r.get("research_only")),
            "authored": len(authored),
            "authored_files": [row["xdf_filename"] for row in authored],
        }
    elif authored:
        definition_stage = {
            "stage": "definition",
            "status": "authored-only",
            "definitions": 0,
            "files": [row["xdf_filename"] for row in authored],
            "research_only": 0,
            "authored": len(authored),
            "authored_files": [row["xdf_filename"] for row in authored],
            "table_conflicts": sum(row.get("overlaps", 0) for row in authored),
            "reason": (
                "no reviewed definition ships for this ECU family; the only tables available "
                "come from an authored, unreviewed definition, and every address in "
                "it is the author's claim"
            ) + _conflict_note(authored),
        }
    else:
        definition_stage = {
            "stage": "definition",
            "status": "missing",
            "definitions": 0,
            "files": [],
            "research_only": 0,
            "authored": 0,
            "authored_files": [],
            "reason": (
                "no calibration definition ships for this ECU family; "
                "author one from an attributable dump before any table can be named"
            ),
        }

    readable = bool((profile.memory or {}).get("read_supported"))
    image_stage = {
        "stage": "image",
        "status": "read" if readable else "file-only",
        "read_supported": readable,
        "reason": (
            "the catalog admits a memory read for this profile"
            if readable else
            "no memory read is admitted; an image must come from an external "
            "source and carries no workspace provenance"
        ),
    }

    # A shipped definition needs a checksum path (a provider, an implemented
    # algorithm, or at least a report-only value in the frame). An *authored*
    # definition declares no checksum at all, so the build gate has nothing to
    # fill and the result can only be verified by hand - a weaker case that is
    # labelled ``authored_only`` rather than hidden. It is never granted on top of
    # a shipped definition that is missing its checksum path.
    # ``not-applicable`` is a recorded finding that the hardware stores no
    # checksum, so an edit needs nothing recomputed - not a provider, not an
    # algorithm.  It is admitted here only because a verdict with evidence
    # behind it says so; ``unavailable`` still blocks.
    edit_ok = (
        bool(definitions)
        and checksum["status"] in ("available", "report-only", "not-applicable")
    ) or (bool(authored) and not definitions)
    # An implemented algorithm alone cannot make a profile editable. Conversely,
    # authored-only editing does not establish that an algorithm applies to the
    # image (e.g. an Aerox definition and the Yamaha MT checksum provider).
    checksum_without_definition = (
        checksum["status"] == "available" and not definitions and not authored
        and checksum.get("route") == "in-image"
    )
    checksum_without_definition_reason = (
        f"the {', '.join(checksum.get('families') or [])} checksum is implemented "
        "and would certify an edited file, but no definition names a single table: "
        "there is nothing to edit until an attributable image and a definition "
        "exist. A checksum without a definition is not a tunable bike"
    )
    edit_stage = {
        "stage": "edit",
        "status": "unavailable" if checksum_without_definition else (
            "offline" if edit_ok else "unavailable"),
        "authored_only": bool(authored) and not definitions,
        "reason": (
            checksum_without_definition_reason
            if checksum_without_definition else
            "named tables can be rendered, edited and diffed offline; a built "
            "file is certified by the shipped hash-scoped provider"
            if edit_ok and checksum.get("route") == "provider" else
            "named tables can be rendered, edited and diffed offline; this "
            f"hardware stores no image checksum at all ({checksum['images_checked']} "
            "images checked), so there is nothing to recompute - and nothing "
            "here certifies the result either"
            if edit_ok and checksum["status"] == "not-applicable" else
            "named tables can be rendered, edited and diffed offline; nothing "
            "certifies the result, because this family ships no checksum "
            "implementation and the definition declares none"
            if edit_ok and not checksum["families"] else
            "named tables can be rendered, edited and diffed offline"
            if edit_ok else
            "there is no definition to name a table with"
            if not (definitions or authored) else
            "no checksum path exists, so an edited image could not be certified"
        ),
    }

    stages: list[dict] = [definition_stage, image_stage, edit_stage, checksum, _write_gate(profile)]
    blocked = next((s for s in stages if s["status"] in ("missing", "unavailable", "blocked")), None)
    return {
        "profile": profile_id,
        "family": profile.family,
        "display_name": profile.display_name,
        "transport": profile.transport,
        "confidence": profile.confidence,
        "definitions": definitions,
        "stages": stages,
        # Whether *any* table can be named for this profile - a shipped
        # definition is the ordinary case, authored/recovered counts too.  This
        # is a weaker question than the make-level ``tunable_now``, which also
        # needs the edit stage to be offline; ``editable_offline`` below is the
        # per-profile answer to that stronger one, so the two levels cannot be
        # read against each other and disagree.
        "tunable_now": bool(definitions or authored),
        "editable_offline": edit_stage["status"] == "offline",
        "authored_definitions": authored,
        "first_blocker": (
            {"stage": blocked["stage"], "status": blocked["status"],
             "reason": blocked.get("reason", "")}
            if blocked else None
        ),
    }


def is_editable(profile: dict) -> bool:
    """Whether a per-profile readiness row can actually be edited offline.

    ``definitions`` alone is not enough: a definition names tables, but the edit
    stage needs a checksum path too, and six profiles here (MBC1, 16M, P8, P7,
    MIU1 and Honda's PGM-FI research family) ship definitions without one.  The
    answer is read back from the stages so this predicate and the report cannot
    drift apart - anything else is how a family gets listed as editable while its
    own edit stage says otherwise.
    """
    return any(
        stage["stage"] == "edit" and stage["status"] == "offline"
        for stage in profile.get("stages") or ()
    )


def make_readiness(make: str) -> dict[str, Any]:
    """One catalog make: which profiles it routes to, and what each one can do."""
    catalog = load_catalog()
    primary = MAKE_PROFILE.get(make)
    alternates = MAKE_ALTERNATE_PROFILES.get(make, ())
    models = sorted({v.model for v in catalog.vehicles if v.make == make})
    profile_ids = [p for p in (primary, *alternates) if p]
    profiles = [profile_readiness(p, make) for p in profile_ids]
    with_definitions = [p for p in profiles if p["definitions"]]
    # The profile list cannot say how many ECU families a make spans; where a
    # census is recorded, carry it, so "Kawasaki: 8 profiles" is not read as
    # "eight ECUs, all supported".
    coverage = family_coverage(make)
    # "Startable" is either kind of definition, because the workflow takes both.
    startable = [p for p in profiles if p["definitions"] or p.get("authored_definitions")]
    editable = [p for p in profiles if is_editable(p)]
    return {
        "make": make,
        "brand": _brand_of(make),
        "models": models,
        "model_count": len(models),
        "profiles": profiles,
        "unmapped": not profile_ids,
        # A definition is what makes a make *startable* - the workflow refuses a
        # profile with none - while editing also needs a checksum path.  The two
        # were reported as one number, which counted BMW and Husqvarna as
        # editable offline on the strength of a definition that stops at `edit`.
        "tunable_now": bool(editable),
        "startable": bool(startable),
        # Named apart so the summary can say which makes have tables only because
        # somebody authored them here - a weaker claim than a shipped definition.
        "authored_only_families": [
            p["family"] for p in editable if not p["definitions"]
        ],
        "editable_families": [p["family"] for p in editable],
        "definition_families": [p["family"] for p in with_definitions],
        # Being routed to an editable family and having a definition that names
        # *this* bike are different claims, and only the second one means an
        # operator can open a table for it.  Without this split the report reads
        # as "every model under an editable profile is covered", which counted
        # all 50 Guzzi models on 5AM as editable when the archive's definitions
        # name none of them by model.
        "models_named_by_a_definition": sorted({
            model
            for profile in profiles
            for model in models_named_by_a_definition(profile["profile"], make)
        }),
        "model_count_named_by_a_definition": len({
            model
            for profile in profiles
            for model in models_named_by_a_definition(profile["profile"], make)
        }),
        # A definition whose description says it *fits* a model is not a
        # definition calibrated to it, so these stay out of the count above and
        # are reported on their own.  The distinctions matter because "a table
        # exists for this bike" and "this file was written for this bike" are
        # what an operator would act on differently.
        "models_covered_by_applicability": sorted({
            model
            for profile in profiles
            for model, how in model_coverage(profile["profile"], make).items()
            if how == "applicable"
        }),
        "ecu_families": coverage,
        "blocked_families": [
            {"family": p["family"], "profile": p["profile"],
             "stage": (p["first_blocker"] or {}).get("stage"),
             "reason": (p["first_blocker"] or {}).get("reason", "")}
            # Any family that is not editable is accounted for here, whether or
            # not a definition exists: "routes to a family with no tables at
            # all" is a blocker the report should name, not one it should drop.
            # Gilera's MIU1 profile was previously in none of the three lists,
            # so the report silently lost it.
            for p in profiles
            if not is_editable(p)
        ],
    }


def unmapped_makes() -> list[str]:
    """Makes a visitor will look for that this view cannot route to a profile."""
    catalog = load_catalog()
    return sorted({v.make for v in catalog.vehicles if v.make not in MAKE_PROFILE})


def orphan_definitions() -> list[dict]:
    """Bundled definitions that belong to no profile this catalog maps.

    Computed from the join rather than from a list of known orphans: a family is
    an orphan when it ships and no profile claims it.  That way a family gains or
    loses its profile because the mapping changed, not because somebody
    remembered to edit a constant - the previous version was a hardcoded Buell
    entry and would have kept reporting 13 orphans forever after they had a
    profile, or missed the next family that lost one.
    """
    claimed = {family for families in DEFINITION_FAMILIES.values() for family in families}
    # Kept for a family that has to stay reported even while a mapping exists.
    for families in ORPHAN_FAMILIES.values():
        claimed -= set(families)
    rows = [row for row in _definition_rows()
            if str(row.get("family") or "") not in claimed]
    if not rows:
        return []
    out = []
    for brand in sorted({str(r.get("brand") or "") for r in rows}):
        mine = [r for r in rows if str(r.get("brand") or "") == brand]
        out.append({
            "label": f"{brand.title() or 'Unattributed'} definitions with no ECU profile",
            "families": sorted({str(r.get("family") or "") for r in mine}),
            "definitions": len(mine),
            "files": sorted({str(r.get("xdf_filename") or "") for r in mine}),
            "reason": (
                "these definitions ship and their tool chain is implemented, but "
                "no vehicle mapping ties this make to an ECU profile, so there is "
                "no catalog read/write gate to report against"
            ),
        })
    return out


def family_coverage(make: str) -> dict[str, Any] | None:
    """The recorded ECU-family census for a make, with what it does and does not cover.

    A profile list answers "what can I route to".  It cannot answer "is every ECU
    this make used supported", because one profile can span two decades and three
    silicon vendors.  Where a census is recorded, this restates it next to the
    stages so the two are read together: a family with a readable dump layout is
    one where an operator can get from a dump to an authored definition, and a
    family without one is not.
    """
    document = ecu_family_document(make)
    if document is None:
        return None
    families = []
    for family in document["families"]:
        layout = family.get("dump_layout")
        families.append({
            "id": family["id"],
            "name": family["name"],
            "hardware": family.get("hardware"),
            "confidence": family.get("confidence"),
            "models": list(family.get("models") or []),
            "model_count": len(family.get("models") or []),
            # What an operator can do with a dump of this family today, stated in
            # the same vocabulary the stages use.
            "dump_supported": layout == "denso-lookup",
            "definitions_can_be_authored": layout == "denso-lookup",
            "checksum": family.get("checksum"),
            "limits": list(family.get("limits") or []),
        })
    supported = [f for f in families if f["definitions_can_be_authored"]]
    return {
        "make": make,
        "recorded": True,
        "note": document.get("note", ""),
        "families": families,
        "family_count": len(families),
        "with_readable_dump": len(supported),
        "models_covered_by_a_readable_dump": sum(f["model_count"] for f in supported),
        "disputed": list(document.get("disputed") or []),
        "unresolved_models": next(
            (f["models"] for f in document["families"] if f["id"] == "unresolved"), []
        ),
    }


_CORROBORATION_PATH = (
    Path(__file__).resolve().parent / "catalog" / "vendor_checksum_corroboration.json"
)


@lru_cache(maxsize=1)
def vendor_checksum_corroboration() -> dict[str, Any]:
    """Which third-party tools name a checksum for which family, by family id.

    Keyed by this project's family id, so a caller holding a profile can look up
    whether the trade computes a checksum for it. This is corroboration that a
    checksum *exists and is computed by someone*, and nothing else: the catalog
    it reads supplies no region, algorithm, store address or test vector, and no
    stage of the build consults it. A family present here with ``in_image`` false
    is named by the vendor and still sends its value in the programming frame,
    which is the same split ``FAMILY_CHECKSUMS`` draws.
    """
    try:
        raw = json.loads(_CORROBORATION_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"vendors": [], "families": {}}
    by_family: dict[str, list[dict[str, Any]]] = {}
    for vendor in raw.get("vendors") or ():
        identity = {
            "vendor": vendor.get("vendor"),
            "product": vendor.get("product"),
            "source_module": (vendor.get("source_module") or {}).get("name"),
            "computed_in_installer": bool(vendor.get("computed_in_installer")),
        }
        for entry in vendor.get("families") or ():
            family = entry.get("family")
            if not family:
                continue
            by_family.setdefault(str(family), []).append({
                **identity,
                "vendor_name": entry.get("vendor_name"),
                "in_image": bool(entry.get("in_image")),
            })
    return {"vendors": [v.get("vendor") for v in raw.get("vendors") or ()],
            "families": by_family}


def checksum_corroboration(profile_id: str) -> list[dict[str, Any]]:
    """Third-party corroboration for a profile's family, or an empty list.

    The catalog is keyed by this project's *definition family* id (``7sm``,
    ``5am``, ``15m``), which is also the profile id for those families, so the
    lookup is direct.  ``checksum_families`` is deliberately not used here: it
    answers a different question (which in-image *algorithm* runs) and returns
    names like ``marelli_7sm`` that are not keys in this catalog.
    """
    table = vendor_checksum_corroboration()["families"]
    return [dict(hit, family=profile_id) for hit in table.get(profile_id, ())]


def readiness_report() -> dict[str, Any]:
    """Every make with a profile, with each stage's verdict and blocker.

    The list is the union of the catalogued makes and the makes this module can
    route at all.  They are not the same set, and the difference is a make that
    is invisible: KTM is mapped to ``kmsk16_kline_research`` and reports a real
    blocker, but it has no catalogued vehicles, so a catalog-derived list
    dropped it entirely - the report said "20 makes" while 21 were mapped, and
    the headline arithmetic could not reveal the missing one.  A make that a
    visitor cannot find in the garage still belongs in the readiness report,
    because that is the report that is supposed to say why.
    """
    catalog = load_catalog()
    routed = set(catalog.makes()) | set(MAKE_PROFILE)
    makes = [make_readiness(make) for make in sorted(routed)]
    catalogued_locally = [m for m in makes if m["tunable_now"]]
    startable = [m for m in makes if m["startable"]]
    return {
        "schema": SCHEMA,
        "makes": makes,
        "summary": {
            "makes": len(makes),
            "tunable_offline": len(catalogued_locally),
            "tunable_makes": [m["make"] for m in catalogued_locally],
            # A make whose tables exist only because somebody authored them here
            # is editable, but on a weaker footing than one the archive covers.
            "editable_on_authored_only": [
                m["make"] for m in catalogued_locally if m["authored_only_families"]
            ],
            "startable": len(startable),
            "startable_makes": [m["make"] for m in startable],
            "profiles": len({p["profile"] for m in makes for p in m["profiles"]}),
            "with_definitions": len({
                p["profile"] for m in makes for p in m["profiles"] if p["definitions"]
            }),
            # Routed to an editable family is not the same as having a
            # definition that names the bike. This pair is reported so the
            # first number can never be read as the second.
            "models_routed_to_an_editable_family": sum(
                m["model_count"] for m in catalogued_locally
            ),
            "models_named_by_a_definition": sum(
                m["model_count_named_by_a_definition"] for m in catalogued_locally
            ),
            "models_covered_by_applicability": sum(
                len(m["models_covered_by_applicability"]) for m in catalogued_locally
            ),
            "flash_open": len({
                p["profile"] for m in makes for p in m["profiles"]
                if any(s["stage"] == "flash" and s["status"] == "open" for s in p["stages"])
            }),
            "source_authorizable_profiles": sorted({
                p["profile"] for m in makes for p in m["profiles"]
                if any(s["stage"] == "flash" and s.get("session_authorization_available")
                       for s in p["stages"])
            }),
            "unrouted_makes": unmapped_makes(),
            "orphan_definitions": orphan_definitions(),
        },
        "stages": list(STAGES),
        # Corroboration is reported next to the counts, never folded into them:
        # a vendor naming a family does not make this project compute it, and
        # nothing here changes tunable_offline.
        "checksum_corroboration": {
            family: entries
            for family, entries in vendor_checksum_corroboration()["families"].items()
        },
        # Container-backed offline editors operate outside the flat-binary XDF
        # session workflow and are reported beside the XDF counts, never folded
        # into tunable_offline.
        "container_editors": [
            {
                "id": "triumph-keihin-hex",
                "kind": "container",
                "make": "Triumph",
                "makes": ["Triumph"],
                "label": "Triumph Keihin (TuneECU .hex)",
                "profiles": ["triumph_keihin_offline"],
                "format": "TuneECU 2.5.x .hex (encrypted sparse container, hdr[0]=103)",
                "checksum_family": "triumph_keihin_hex",
                "editable_map_ids": 543,
                "editable_eaddr_rows": [
                    16, 17, 18, 19, 20, 21, 22, 23, 24, 25, 26,
                    27, 28, 30, 32, 33, 34, 35, 36, 37, 38, 39,
                ],
                "bundled_binary_verified_rows": [25],
                "bundled_binary": "guzzionboard/xdfs/triumph/20207Map.hex",
                "xdf_export": True,
                "cli": "python -m guzzionboard triumph-hex",
                "api": "POST /api/tools/triumph-hex",
                "doc": "docs/TRIUMPH_KEIHIN_HEX.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only for 543 of 545 Triumph Keihin (hdr[0]=103) map IDs across "
                    "22 eAddr rows (165 valid_mod=0 in 0x50000..0x60000, 51 valid_mod=0 in "
                    "0x30000..0x40000, and 327 ValidMod != 0 in 0x50000..0x60000 incl. 2012 "
                    "Daytona 675 VIN 381275-564947 eAddr[27] valid_mod=3, Street Triple, "
                    "Speed Triple 1050, Tiger 800, Sprint GT, Rocket III, Daytona 600/650, "
                    "and parallel twins). Only eAddr[25] (23 IDs, e.g. 20207Map.hex) is "
                    "verified against a bundled binary; the remaining 21 rows (520 IDs) are "
                    "synthetic-verified only. Refuses 20256Map (0x02561954), eAddr[29] (1 ID), "
                    "KTM hdr[0]=97, Sagem, and Walbro."
                ),
            },
            {
                "id": "continental-m3c-tpi",
                "kind": "gated-flat-flash",
                "make": "KTM",
                "makes": ["KTM", "Husqvarna", "GasGas"],
                "label": "Continental M3C (250/300 TPI 2020-2023)",
                "profiles": ["continental_m3c_tpi_offline"],
                "format": "256 KiB MC9S12XET256 flat P-Flash .bin (4-layer gated)",
                "checksum_family": "continental_m3c",
                "editable_map_ids": 8,
                "verified_calibration_ids": [
                    "KM557EU2025001",
                    "KM557EU2025002",
                    "KM557EU2125101",
                    "KM557EU2125102",
                    "KM557EU2125103",
                    "KM557EU2125104",
                    "KM555EU2125101",
                    "KM555EU2125103",
                ],
                "editable_maps": ["fuel_1", "fuel_2", "ignition_1", "ignition_2", "oil"],
                "scope_summary": "8 calibration IDs, 5 maps",
                "bundled_binary": None,
                "xdf_export": True,
                "cli": "python -m guzzionboard m3c-tpi",
                "api": "POST /api/tools/m3c-tpi",
                "doc": "docs/M3C_TPI_OFFLINE.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only for the 8 exact 2020-2023 250/300 TPI calibration IDs "
                    "(2020 APP_CRC 0x5196, 2021+ APP_CRC 0xD52F) across 5 verified maps "
                    "(fuel_1, fuel_2, ignition_1, ignition_2, oil), all below 0xAE62. "
                    "Derived clean-room from hardlinetek/OpenM3C@9d175f65 (no license declared; "
                    "no firmware blobs, no flashing code, no static seed/key read). "
                    "No real 256 KiB dump is bundled; tested with synthetic images only."
                ),
            },
            {
                "id": "suzuki-denso-m32r",
                "kind": "descriptor-backed-flash",
                "make": "Suzuki",
                "makes": ["Suzuki"],
                "label": "Suzuki Denso M32R 1 MiB (Hayabusa Gen 2 / B-King / GSX-R K7-L1+)",
                "profiles": ["suzuki_denso_m32r_offline", "suzuki_hayabusa_gen2_research"],
                "format": "1 MiB Renesas M32R flat P-Flash .bin (ECU ID at 0xFFFF0)",
                "checksum_family": "suzuki_denso_m32r",
                "editable_map_ids": 24,
                "checksum_only_ids": ["DJ65SE10", "DJ64SE00"],
                "scope_summary": "24 ECU IDs (20 binary-checked, 4 source-only), 258-282 map slots + 12-13 scalars",
                "bundled_binary": None,
                "xdf_export": True,
                "cli": "python -m guzzionboard suzuki-denso",
                "api": "POST /api/tools/suzuki-denso",
                "doc": "docs/SUZUKI_DENSO_M32R.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; derived clean-room from mkorkalo/BusaECUeditor@0a6088e1 "
                    "(GPL-3.0-or-later) plus M32R ld24 disassembly for GSX-R600/750 STP "
                    "tables, DJ65SE00 +0x14 shifts, and sibling RPM limiters (incl. L1+ "
                    "DJE4SE*/DJF4SE* omitted upstream). No OEM binary is bundled in this "
                    "repository (DJ18SE11 Hayabusa Gen 2 US and 19 sibling B-King / "
                    "GSX-R600/750/1000 IDs were verified offline against external research "
                    "samples not redistributed here; 4 DJ18SE* IDs are source-only). "
                    "Every Denso descriptor pointer, cell width, monotonic axis, and "
                    "scalar hysteresis ordering is verified at runtime. No binary code "
                    "patches or emission opcodes/toggles."
                ),
            },
            {
                "id": "suzuki-denso-sh",
                "kind": "descriptor-backed-flash",
                "make": "Suzuki",
                "makes": ["Suzuki"],
                "label": "Suzuki Denso SH7052/SH7055 256 KiB (Hayabusa Gen 1 & GSX-R1000 K5/K6)",
                "profiles": ["suzuki_denso_sh_offline"],
                "format": "256 KiB Renesas SuperH flat P-Flash .bin (ECU ID at 0x3FFF0)",
                "checksum_family": "suzuki_denso_sh",
                "editable_map_ids": 3,
                "checksum_only_ids": [],
                "scope_summary": (
                    "3 ECU IDs: Hayabusa Gen 1 BB34BB51 (EU) / BB34BB35 (US) "
                    "(49 maps + 14 scalars); GSX-R1000 K5/K6 D47ASE02 "
                    "(61 maps + 10 scalars, raw u8 ignition)"
                ),
                "bundled_binary": None,
                "xdf_export": True,
                "cli": "python -m guzzionboard suzuki-denso-sh",
                "api": "POST /api/tools/suzuki-denso-sh",
                "doc": "docs/SUZUKI_DENSO_SH.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; Hayabusa Gen 1 derived clean-room from "
                    "mkorkalo/BusaECUeditor@0a6088e1 (GPL-3.0-or-later) and GSX-R1000 "
                    "K5/K6 (D47ASE02, 32920-41G00) mapped via SH-2 ROM disassembly. "
                    "No 256 KiB binaries are bundled in this repo; unit tests use "
                    "synthetic fixtures. Whole-image BE16 sum == 0x5AA5 at 0x3FFF8 "
                    "is verified directly in SH-2 ROM machine code (upstream "
                    "BusaECUeditor omits Gen 1 checksum updates). Reads addresses "
                    "from ROM descriptors, avoiding upstream G1/Fuelmap.vb:454 "
                    "(&H2DA6C vs 0x2DAC6) and touches 1 byte for fuel_cut_mode "
                    "(0x29586 on Gen 1 preserving 0x29587; 0x3E40C on D47ASE02 "
                    "preserving 0x3E40D). D47ASE02 ignition remains raw u8 counts "
                    "and enforces inverse-RPM hysteresis ordering. No opcode/bypass "
                    "patches, binary patches, or 1999-2001 16-bit ECUs."
                ),
            },
            {
                "id": "suzuki-denso-rh850",
                "kind": "descriptor-backed-flash",
                "make": "Suzuki",
                "makes": ["Suzuki"],
                "label": "Suzuki Denso RH850 R7F701201 (Hayabusa Gen 3 & GSX-R1000/R M7)",
                "profiles": ["suzuki_denso_rh850_offline"],
                "format": "2 MiB (0x200000) raw P-Flash .bin (Renesas RH850/E1L R7F701201)",
                "checksum_family": "suzuki_denso_rh850",
                "editable_map_ids": 12,
                "scope_summary": (
                    "8 Hayabusa Gen 3 IDs (5JCZSJ00/10/20/30/40/A0/B0/NC0; 43 active maps + 8 rev limiters) and "
                    "4 GSX-R1000/R M7 IDs (8J16ST01/11/21/30; 43 ROM-xref active maps + 22 active "
                    "rev limiters incl. two 4-stage progressive fuel-cut ladders)"
                ),
                "bundled_binary": None,
                "xdf_export": True,
                "cli": "python -m guzzionboard suzuki-denso-rh850",
                "api": "POST /api/tools/suzuki-denso-rh850",
                "doc": "docs/SUZUKI_DENSO_RH850.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; derived clean-room from Gen3-hayabusa-bin-xdf@7fb2e500 (MIT) "
                    "and verified on 12 plaintext external 2 MiB dumps (7 from ApexECUVault@9fb8f2f5 "
                    "MIT plus 5 remaining stock Hayabusa Gen 3 bins from "
                    "Gen-3-hayabusa-binary-and-xdf@69290eff under the standing license policy; "
                    "none bundled; bundled docs/Hayabusa gen 3 stock.bin 5JCXSJ10 has scrambled "
                    "lower flash and is refused). Field 1 CRC-16/CCITT-FALSE (@0x1FFAFE), Field 3a "
                    "sum32le == 0x5AA5A55A (@0x1FFEF8, confirmed in FUN_ram_000279b4), and Field 3b "
                    "sum32be == 0x5AA55AA5 (@0x1FFEFC) verify 12/12. OBD-II CVN constant "
                    "0x1FFED4 is preserved untouched. Bootloader 0x00000..0x0FFFF is unread "
                    "(0xFF), so extra bootloader checks cannot be ruled out. No DTC-mask, "
                    "emissions, speed-limiter, or code-region edits."
                ),
            },
            {
                "id": "yamaha-denso-rh850",
                "kind": "descriptor-backed-flash",
                "make": "Yamaha",
                "makes": ["Yamaha"],
                "label": "Yamaha Denso RH850 1 MiB padded (Aerox 155 VVA Connected BBP-H594A)",
                "profiles": ["yamaha_denso_rh850_offline"],
                "format": "1 MiB (0x100000) padded P-Flash .bin (768 KiB active + 256 KiB 0xFF tail, PBL_RH_TMC_010B_S)",
                "checksum_family": "yamaha_denso_rh850",
                "editable_map_ids": 2,
                "scope_summary": (
                    "2 editable Aerox 155 VVA Connected IDs (BBP-H594A-01 STD 3X30Y051 / BBP1, "
                    "BBP-H594A-11 ABS 3X30Y061 / BBP2; 10 editable 3D maps + 2 rev-limit scalars; "
                    "0xA7800 master table: 77 3D + 159 2D = 236 tables)"
                ),
                "bundled_binary": None,
                "xdf_export": True,
                "cli": "python -m guzzionboard yamaha-denso-rh850",
                "api": "POST /api/tools/yamaha-denso-rh850",
                "doc": "docs/YAMAHA_DENSO_RH850.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; distinct from yamaha_mt. Verified on both public external "
                    "1 MiB padded reads (none bundled) and confirmed directly in RH850 code "
                    "(0x52BE0/0x5D276 and incremental 0x45A8E/0x46532 compute "
                    "sum32be[0x00000..0xBFE00) == 0x5AA55AA5; PBL 0x0531E checks boot stamps "
                    "0xBF9F8/0xBF9FC/0xBFE00 and entry pointer 0xBFDE0; 0x3D4E6 checks p_dup "
                    "mirror at 0xA7BDC; 0x082778 supplies exact 236-table dtypes; 0x311F4 "
                    "drives the progressive rev limiter from 0xA70C4/0xA70C6 + 2D[45]). "
                    "Repairs only the 4 bytes at 0xBFBFC; PBL [0x00000..0x10000) zero-sum "
                    "(@0x0FFFC) is read-only and a non-zero PBL blocks repair. Trimmed "
                    "768 KiB reads are refused. O2/lambda tables, over-rev enrichment gates "
                    "(0xA70D6/0xA70D8), and mislabeled recovered-XDF entries are excluded."
                ),
            },
            {
                "id": "honda-shindengen",
                "kind": "descriptor-backed-flash",
                "make": "Honda",
                "makes": ["Honda"],
                "label": "Honda Shindengen ACG V850/RH850 (30400-*, 256/384 KiB)",
                "profiles": ["honda_shindengen_offline"],
                "format": "256 KiB (0x40000) RH850 or 384 KiB (0x60000) V850 flash .bin",
                "checksum_family": "honda_shindengen",
                "editable_map_ids": 6,
                "scope_summary": (
                    "6 editable stock 30400-* IDs (BeAT 110 eSP K1A-N01/N11/N12 35x29, "
                    "PCX 150 K97G-N01/N31 35x25, Vario 125 K60R-B71 29x25); checksum-only "
                    "for other 256/384 KiB Shindengen dumps carrying a unique slot anchor"
                ),
                "bundled_binary": None,
                "xdf_export": True,
                "cli": "python -m guzzionboard honda-shindengen",
                "api": "POST /api/tools/honda-shindengen",
                "doc": "docs/HONDA_SHINDENGEN.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; distinct from honda_keihin. Verified on 6 public external "
                    "stock dumps (none bundled) and confirmed directly in bootloader + app "
                    "machine code (sum32le[0..len) == 0, 0xA5A5A5A5 @0x10000, bypass byte "
                    "0x10004 == 0x00, 0x5A5A5A5A @len-4). Repairs only the unique 4-byte LE32 "
                    "compensating slot inside app flash; bootloader [0x00000, 0x10000) is "
                    "read-only and non-zero 0x10004 bypass bytes are refused. Fuel/ignition "
                    "stay in raw firmware counts; secondary RPM hysteresis pairs are not "
                    "altered automatically."
                ),
            },
            {
                "id": "honda-keihin-k64",
                "kind": "container",
                "make": "Honda",
                "makes": ["Honda"],
                "label": "Honda Keihin CBR250RR MC51 (38770-K64-*, 1 MiB SH7058)",
                "profiles": ["honda_cbr250rr_k64_offline"],
                "format": "Raw 1 MiB SH7058/SH-2A .bin (half-populated 0x7FFF8 or full 0xFFFF8)",
                "checksum_family": "honda_keihin",
                "editable_map_ids": 3,
                "scope_summary": (
                    "3 verified CBR250RR MC51 stock IDs: 38770-K64-N01 (K64A208, TH, 52 entries), "
                    "38770-K64-N04 (K64A209, ID, 52 entries), and 38770-K64-ND1 (K64J108, SP QS, "
                    "54 entries); fuel, ignition, per-gear ign limits, SOI, 20 TBW maps, rev & "
                    "speed limiters; K64FR04 (R02) and bypass/emissions flags refused"
                ),
                "xdf_export": True,
                "cli": "python -m guzzionboard honda-keihin-k64",
                "api": "POST /api/tools/honda-keihin-k64",
                "doc": "docs/HONDA_KEIHIN_K64.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; reuses honda_keihin single-byte mod-256 repair (0x7FFF8 on "
                    "N01/N04, 0xFFFF8 on ND1). Verified against 3 public external stock dumps "
                    "(none bundled) and SH-2A mov.l xrefs + pointer tables. Bootloader "
                    "[0x00000, 0x08000) is read-only and verified independently (refused if "
                    "sum != 0). Checksum-bypass bit 7 (0x4FEEB/0x500E7/0x6FC0B) must be 0 and "
                    "is never exposed. Excludes emissions/immo/AIS/speed-sensor flags, dead "
                    "cyl 3/4 slots, and damaged K64FR04 (R02). Raw u16be/u8 units except RPM."
                ),
            },
            {
                "id": "honda-keihin-mkf",
                "kind": "container",
                "make": "Honda",
                "makes": ["Honda"],
                "label": "Honda Keihin CBR1000RR SC77 (38770-MKF*, 1 MiB SH7058)",
                "profiles": ["honda_cbr1000rr_mkf_offline"],
                "format": "Raw 1 MiB SH7058/SH-2 .bin (tail-end-8-aaaa checksum @0xFFFF8)",
                "checksum_family": "honda_keihin",
                "editable_map_ids": 4,
                "scope_summary": (
                    "4 verified CBR1000RR SC77 stock calibrations keyed by (sw_id, ecm_id): "
                    "38770-MKF-D43 (MKFA20A, 0102490101, 143 entries), 38770-MKF-L13 (MKFA20A, "
                    "0102480501 — see ECMID conflict note, 143 entries), 38770-MKFA-D72 "
                    "(MKFA209, 0102850111, 143 entries), and 38770-MKF-TK2 (MKFG104, "
                    "0103380D01, 149 entries); 8 fuel, 15 ign, 7 ign gear limits, 8/14 3D ign "
                    "ceilings, 92 active TBW torque-demand maps (5P x 3EB x 6G + N + FB), "
                    "7 torque ceilings, and 6 rev limiters"
                ),
                "xdf_export": True,
                "cli": "python -m guzzionboard honda-keihin-mkf",
                "api": "POST /api/tools/honda-keihin-mkf",
                "doc": "docs/HONDA_KEIHIN_MKF.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; reuses honda_keihin single-byte mod-256 repair at 0xFFFF8. "
                    "Clean-room SH-2 disassembly against 4 public external stock dumps (none "
                    "bundled; no public XDF used). Bootloader [0x00000, 0x08000) is read-only "
                    "and verified independently (halt 0xC301, no bypass; repair refused if "
                    "sum != 0). Checksum-bypass bit 7 (0x7C737/0x7C73B/0x83AAB) must be 0 and "
                    "is never exposed. Excludes unreachable eb4..eb5 TBW slots (EB max=3), "
                    "ECMID bytes, emissions/immo flags, and unverified speed/fan thresholds. "
                    "Raw u16be/u8 units except RPM."
                ),
            },
            {
                "id": "honda-keihin-mge",
                "kind": "container",
                "make": "Honda",
                "makes": ["Honda"],
                "label": "Honda Keihin VFR1200F SC63 (38770-MGE-*, 1 MiB SH7058)",
                "profiles": ["honda_vfr1200f_mge_offline"],
                "format": "Raw 1 MiB SH7058/SH-2 .bin (half-populated, @0x7FFF8, upper 512 KiB 0xFF)",
                "checksum_family": "honda_keihin",
                "editable_map_ids": 3,
                "scope_summary": (
                    "3 verified VFR1200F SC63 stock calibrations: 38770-MGE-701 (MGEA30J, "
                    "0100AA0601, JP), 38770-MGE-773 (MGEA30H, 0100AA0501, NA/EU), and "
                    "38770-MGE-D41 (MGHF503, 4801011901, DE/EU), 51 entries each (8 fuel, "
                    "13 ign, 1 ign fallback, 7 per-gear ign ceilings, 8 TBW target maps, "
                    "8 per-gear ETV RPM ceiling pair tables, 4 rev limiters, 2 speed limiters)"
                ),
                "xdf_export": True,
                "cli": "python -m guzzionboard honda-keihin-mge",
                "api": "POST /api/tools/honda-keihin-mge",
                "doc": "docs/HONDA_KEIHIN_MGE.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; reuses honda_keihin single-byte mod-256 repair at 0x7FFF8 "
                    "(half-tail-end-8-aaaa). Clean-room SH-2 disassembly against the 3 GPL-3.0 "
                    "corpus-pinned stock dumps (plus 2 published modified MGE-773 dumps; none "
                    "bundled). Corrects swapped MAP/TPS axes, transposed 38x7 ign ceiling, "
                    "TBW slot roles, and stale MGE-701 deftitle in the bundled community XDFs. "
                    "Bootloader [0x00000, 0x08000) and upper 512 KiB [0x80000, 0x100000) are "
                    "read-only (halt 0xC301, no bypass). Bypass bit 7 must be 0. Excludes "
                    "Unknown #2 (0x36572/0x3654A/0x39F56), ECGV exhaust valve, ECMID, and emissions/immo flags."
                ),
            },
            {
                "id": "honda-keihin-sc59",
                "kind": "container",
                "make": "Honda",
                "makes": ["Honda"],
                "label": "Honda Keihin CBR1000RR SC59 (38770-MFL/MGP-*, 256 KiB M32R)",
                "profiles": ["honda_cbr1000rr_sc59_offline"],
                "format": "Raw 256 KiB M32R big-endian .bin (@0x3FFF8, tail-end-8-aaaa / tail-end-8-ff)",
                "checksum_family": "honda_keihin",
                "editable_map_ids": 23,
                "scope_summary": (
                    "23 verified CBR1000RR SC59 stock calibrations across 4 firmware layouts "
                    "(15 HondaECU GPL-3.0 + 8 ApexECUVault MIT; corrupted 38770-MFL-631 refused): "
                    "mfl_r1 (13 IDs, 60 entries MS0+MS1), mfl_r2 (3 JP IDs, 60 entries MS0+MS1), "
                    "mgp_r1 (4 IDs, 41 entries MS0+MS1 fuel/staging/rev + shared u16be ign), "
                    "mgp_r2 (3 IDs, 30 entries single map set, u16be MAP axis + u16be ign)"
                ),
                "xdf_export": True,
                "cli": "python -m guzzionboard honda-keihin-sc59",
                "api": "POST /api/tools/honda-keihin-sc59",
                "doc": "docs/HONDA_KEIHIN_SC59.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; reuses honda_keihin single-byte mod-256 repair at 0x3FFF8 "
                    "(tail-end-8-aaaa on MFL, tail-end-8-ff on MGP). Clean-room M32R disassembly; "
                    "no binaries bundled. Coexists with unchanged legacy hash-locked "
                    "honda_cbr1000rr_2012_us / CBR1000RR_2012_US.xdf while correcting its 5 "
                    "structural defects (ign 4 cyl x 3 gear banks, swapped MAP/TPS axes, "
                    "omitted rev/speed companions, transposed HESD). Bootloader [0,0x4000) "
                    "(MFL) or [0,0x6000) (MGP) is read-only (halt 0xC300, no bypass). Bypass "
                    "bit 7 at 0x3FF44 must be 0. Excludes HESD damper, 0x33174/0x37E06 5-col "
                    "tables, auxiliary RPM pair (0x284EA/0x288BA/0x28666/0x257CE), blank "
                    "MGP-rev2 placeholders, idle curves, ECMID, and emissions/exhaust-valve/immo flags."
                ),
            },
            {
                "id": "honda-keihin-sc57",
                "kind": "container",
                "make": "Honda",
                "makes": ["Honda"],
                "label": "Honda Keihin CBR1000RR SC57 (38770-MEL-*, 256 KiB M32R)",
                "profiles": ["honda_cbr1000rr_sc57_offline"],
                "format": "Raw 256 KiB M32R big-endian .bin (@0x3FFFC tail-end-4-ff / @0x3FFF8 tail-end-8-aaaa)",
                "checksum_family": "honda_keihin",
                "editable_map_ids": 9,
                "scope_summary": (
                    "9 verified CBR1000RR SC57 stock calibrations across 2 firmware layouts "
                    "(3 clean HondaECU GPL-3.0 + 9 clean ApexECUVault MIT; corrupted "
                    "38770-MEL-A21 refused): mel_0405 (5 IDs, 70 entries MS0+MS1, dual "
                    "switched TPS fuel banks, 2 ign gear banks, 4 per-cyl 1D fallbacks) "
                    "and mel_0607 (4 IDs, 62 entries MS0+MS1, 1 TPS fuel bank, 3 ign gear "
                    "banks with per-ID/per-map-set thresholds, shared 1D fallback)"
                ),
                "xdf_export": True,
                "cli": "python -m guzzionboard honda-keihin-sc57",
                "api": "POST /api/tools/honda-keihin-sc57",
                "doc": "docs/HONDA_KEIHIN_SC57.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; reuses honda_keihin single-byte mod-256 repair at "
                    "0x3FFFC (tail-end-4-ff, mel_0405) or 0x3FFF8 (tail-end-8-aaaa, "
                    "mel_0607). Clean-room M32R disassembly; no binaries bundled. "
                    "Coexists with unchanged legacy honda_cbr1000rr_mel / "
                    "honda_keihin_offline.py / 38770-MEL.xdf / CBR1000RR_MEL_gob.xdf "
                    "while refusing corrupted 38770-MEL-A21 (8 spurious +0x80 flips "
                    "canceling mod 256) and correcting 6 structural defects (swapped "
                    "TPS/MAP X-axis links, hardcoded gear-bank labels, duplicate staging "
                    "title, omitted ign-cut offset/top-speed/1D fallback, mislabeled "
                    "0x236CA idle curves, exposed 0x3FF41 immo flag). [0,0x4000) boot "
                    "is read-only (expected sum 0xD4 on unified-sum mel_0405; independent "
                    "0x00 halt 0xC300 on mel_0607). Bypass bit 7 at 0x3FF44 must be 0. "
                    "Excludes unused 0xFF pairs 25..28, mel_0607 35x5 pair 32/33, HESD, "
                    "skip bitmasks, ECMID, and emissions/exhaust-valve/immo flags."
                ),
            },
            {
                "id": "honda-keihin-cbr600rr",
                "kind": "container",
                "make": "Honda",
                "makes": ["Honda"],
                "label": "Honda Keihin CBR600RR PC37/PC40/HRC (38770-MEE/MFJ/MJC/N1A-*, 256 KiB M32R)",
                "profiles": ["honda_cbr600rr_offline"],
                "format": (
                    "Raw 256 KiB M32R big-endian .bin (@0x3FFE0 tail-end-32-ff / "
                    "@0x3FFFC tail-end-4-ff / @0x3FFF8 tail-end-8-aaaa & tail-end-8-ff)"
                ),
                "checksum_family": "honda_keihin",
                "editable_map_ids": 9,
                "scope_summary": (
                    "9 verified CBR600RR stock calibrations across 5 firmware layouts "
                    "(4 PC40 HondaECU GPL-3.0 + all 9 ApexECUVault MIT; 4/4 overlap "
                    "byte-identical): mee_0304 (2 IDs, 64 entries MS0+MS1), mee_0506 "
                    "(1 ID, 68 entries MS0+MS1, dual switched TPS fuel banks), mfj "
                    "(3 IDs, 62 entries MS0+MS1, u8 staging, 3 ign gear/TPS banks), "
                    "mjc (2 IDs, 43 entries MS0+MS1 fuel/staging/rev + shared "
                    "u16be ign clamped 0..1024 + shared aux-rev/top-speed), and n1a "
                    "(1 ID 38770-N1A-D11 HRC, 37 entries / 33 tables + 4 consts, "
                    "shared ign thr (4,2,255), no ign_neutral/top-speed)"
                ),
                "xdf_export": True,
                "cli": "python -m guzzionboard honda-keihin-cbr600rr",
                "api": "POST /api/tools/honda-keihin-cbr600rr",
                "doc": "docs/HONDA_KEIHIN_CBR600RR.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; reuses honda_keihin single-byte mod-256 repair at "
                    "0x3FFE0 (mee_0304), 0x3FFFC (mee_0506), or 0x3FFF8 (mfj/mjc). "
                    "Clean-room M32R disassembly; no binaries bundled; zero bundled "
                    "CBR600RR XDFs. Coexists with unchanged read-only live K-Line "
                    "honda_cbr600rr_2005. Bootloader is read-only (expected sum 0x5E "
                    "on unified mee_0304, 0xD4 on unified mee_0506, independent 0x00 "
                    "halt 0xC300 on mfj [0,0x4000) and mjc [0,0x6000)). Bypass bit 7 "
                    "must be 0 (0x21004 on mee_0304, 0x3FF44 otherwise). On mjc, the "
                    "GPIO MS0/MS1 check @0x07E4C hard-codes 0 on both branches so MS1 "
                    "is unselected in stock firmware. Excludes HESD damper, unused "
                    "0xFF pairs, aux curves, skip bitmasks, ECMID, and "
                    "emissions/exhaust-valve/immo (0x3FF41) flags."
                ),
            },
            {
                "id": "honda-keihin-cb650",
                "kind": "container",
                "make": "Honda",
                "makes": ["Honda"],
                "label": "Honda Keihin CB650F/CBR650F & CB650R/CBR650R (38770-MJE/MKN-*, 256/512 KiB MPC560x)",
                "profiles": ["honda_cb650_offline"],
                "format": "Raw 256/512 KiB MPC560x PowerPC VLE big-endian .bin (@0x3FFF8 / @0x7FFF8 tail-end-8-ff)",
                "checksum_family": "honda_keihin",
                "editable_map_ids": 7,
                "scope_summary": (
                    "7 verified CB650/CBR650 stock calibrations across 3 firmware layouts "
                    "(3 MJE-256 HondaECU GPL-3.0 + all 7 ApexECUVault MIT; 3/3 overlap "
                    "byte-identical; 30 entries each): mje_256 (5 IDs MJE-D41/G12/G52/T15/T52, "
                    "256 KiB; G12/G52 reduced-fuel 35 kW; 11900/12000 + 500 RPM), mje_512 "
                    "(1 ID MJE-TB1, 512 KiB; ign thr (3,3); 11900/12000 + 500 RPM), and "
                    "mkn_512 (1 ID MKN-T11, 512 KiB; rpm_35 to 13000; 12900/13000 + 500 RPM)"
                ),
                "xdf_export": True,
                "cli": "python -m guzzionboard honda-keihin-cb650",
                "api": "POST /api/tools/honda-keihin-cb650",
                "doc": "docs/HONDA_KEIHIN_CB650.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; reuses honda_keihin single-byte mod-256 repair at "
                    "0x3FFF8 (256 KiB) or 0x7FFF8 (512 KiB). Clean-room MPC560x PowerPC VLE "
                    "disassembly; no binaries bundled; zero bundled MJE/MKN XDFs (upstream "
                    "16,703-byte MJE/MKN XDFs are generic 29x29 placeholders pointing into "
                    "the bootloader). Coexists with the 7 unchanged honda_pgmfi_research "
                    "Honda 650 rows. Independent 32 KiB bootloader [0,0x8000) is read-only "
                    "(sum 0x00, halt 0xC300); boot bypass byte must be 0 and app bypass "
                    "bit 7 must be 0. 2D ignition output is clamped <= 1024 at runtime "
                    "(stock MJE holds up to 1030 in 3-5 cells/cyl; editor allows 0..1088). "
                    "Excludes disabled 3-state VSS limiter (65533/65534/65535), MAP-mode "
                    "transient fuel-trim RPM cutoff, MKN-T11 14-table HSTC block @0x4D88C, "
                    "axes/pointers/pads, ECMID/bypass, and emissions/immo flags."
                ),
            },
            {
                "id": "honda-keihin-cb500",
                "kind": "container",
                "make": "Honda",
                "makes": ["Honda"],
                "label": "Honda Keihin CB500F/CB500X/CBR500R (38770-MGZ/MJW-*, 256 KiB MPC560x)",
                "profiles": ["honda_cb500_offline"],
                "format": "Raw 256 KiB MPC560x PowerPC VLE big-endian .bin (@0x3FFF8 tail-end-8-ff)",
                "checksum_family": "honda_keihin",
                "editable_map_ids": 9,
                "scope_summary": (
                    "9 verified CB500/CBR500 stock calibrations across 3 firmware layouts "
                    "(7 HondaECU GPL-3.0 + all 9 ApexECUVault MIT; 7/7 overlap byte-identical; "
                    "21 active parallel-twin entries each, dead cyl 3/4 slots excluded): "
                    "mgz (4 IDs MGZ-A03/C02/C03/D02, MGZA401, ign thr (4,1); MGZ-D02 distinct "
                    "gear 2-3 ign ceilings), mjw_r1 (3 IDs MJW-D51/D91/T11, MJWA20B, ign thr "
                    "(1,1); MJW-T11 distinct gear 2-3 ign ceilings), and mjw_r2 (2 IDs "
                    "MJW-AQ1/DR1, MJWA301, tps_25 2..822); 8000/8500 neutral, 8900/9100 main "
                    "+ 500 RPM ign cut offset"
                ),
                "xdf_export": True,
                "cli": "python -m guzzionboard honda-keihin-cb500",
                "api": "POST /api/tools/honda-keihin-cb500",
                "doc": "docs/HONDA_KEIHIN_CB500.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; reuses honda_keihin single-byte mod-256 repair at 0x3FFF8. "
                    "Clean-room MPC560x PowerPC VLE disassembly; no binaries bundled. Coexists "
                    "with untouched honda_cb500_mgz_a03, honda_cb500_mjw, and "
                    "honda_pgmfi_research rows plus untouched bundled 38770-{MGZ,MJW}.xdf / "
                    "CB500_{MGZ_A03,MJW}_gob.xdf (correcting 6 audited defects incl. "
                    "transposed ignition labels, MJW !!Mystery!! overlapping app bypass byte "
                    "0x18BB3, and MJWA20B address shift). Independent 32 KiB bootloader "
                    "[0,0x8000) is read-only (sum 0x00, halt 0xC300); boot bypass byte must be "
                    "0 and app bypass bit 7 must be 0. Excludes dead cyl 3/4 stub slots, "
                    "axes/pointers/pads, ECMID/bypass, auxiliary RPM window 8700/8900 "
                    "(8400/8600), disabled VSS limiter, unverified Idle/Limiter Trim/Unk1* "
                    "tables, and emissions/immo flags."
                ),
            },
            {
                "id": "honda-keihin-mfn",
                "kind": "container",
                "make": "Honda",
                "makes": ["Honda"],
                "label": "Honda Keihin CB1000R SC60 (38770-MFN-D01/F01, 256 KiB M32R)",
                "profiles": ["honda_cb1000r_mfn_offline"],
                "format": "Raw 256 KiB Renesas M32R big-endian .bin (@0x3FFF8 tail-end-8-aaaa)",
                "checksum_family": "honda_keihin",
                "editable_map_ids": 2,
                "scope_summary": (
                    "2 verified CB1000R SC60 stock calibrations (2/2 overlap byte-identical "
                    "between HondaECU GPL-3.0 and ApexECUVault MIT; MFNA108 @0x3FFDE; 25 "
                    "active MS0 entries each): 38770-MFN-D01 (EU/ED full power, ECMID "
                    "01006A0101) and 38770-MFN-F01 (FR 78 kW / 106 ch restricted, ECMID "
                    "01006A0301); 8 u16be fuel, 13 u8 2D ign (thr (5,3), clamped 0..255), "
                    "ign_fallback 35x1 u8, rev_limit_neutral 9400/9700, rev_limit_main "
                    "10600/10700, rev_limit_ign_offset +1000 RPM"
                ),
                "xdf_export": True,
                "cli": "python -m guzzionboard honda-keihin-mfn",
                "api": "POST /api/tools/honda-keihin-mfn",
                "doc": "docs/HONDA_KEIHIN_MFN.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; reuses honda_keihin single-byte mod-256 repair at 0x3FFF8. "
                    "Clean-room Renesas M32R disassembly; no binaries bundled. MS1 is provably "
                    "unreachable (all writes to selector @(0xC2DA, r12) store 0) and kept "
                    "strictly read-only. Coexists with untouched honda_pgmfi_research CB1000R "
                    "row. Independent 16 KiB bootloader [0,0x4000) is read-only (sum 0x00, no "
                    "bypass, fault 0xC300); app/periodic bypass bit 7 @0x3FF44 must be 0. "
                    "Excludes bootloader, MS1, axes/pointers, tail header/SW-ID/checksum, "
                    "MIKRTH/ECMID, config flags 0x3FF40..0x3FF45 (immo 0x3FF41, bypass "
                    "0x3FF44), 5-col aux table 0x346B5, gear/VSS speed-cut block "
                    "0x20A14..0x20A48, aux RPM window 10500/10600, and emissions/exhaust-valve "
                    "flags."
                ),
            },
            {
                "id": "honda-keihin-mgm",
                "kind": "container",
                "make": "Honda",
                "makes": ["Honda"],
                "label": "Honda Keihin CB600F/CBR600F PC41 (38770-MGM-D11, 256 KiB M32R)",
                "profiles": ["honda_cb600f_mgm_offline"],
                "format": "Raw 256 KiB Renesas M32R big-endian .bin (@0x3FFF8 tail-end-8-aaaa)",
                "checksum_family": "honda_keihin",
                "editable_map_ids": 1,
                "scope_summary": (
                    "1 verified CB600F Hornet / CBR600F PC41 stock calibration (byte-identical "
                    "between HondaECU GPL-3.0 and ApexECUVault MIT; 38770-MGM-D11, MGMF101 "
                    "@0x3FFDE, ECMID 0100E00101; 42 active entries: 21 MS0 + 21 MS1, GPIO "
                    "0x800700 bit 4 actively switches selector @(0xC32F, r12)): per map set, "
                    "8 u16be fuel, 6 u8 2D ign (cyl14/cyl23 via [0,1,1,0], thr (3,2), clamped "
                    "0..255), ign_neutral, ign_fallback, rev_limit_main 13400/13500, "
                    "rev_limit_ign_offset +500, speed_limit_enable 3648, top_speed_rpm_cut "
                    "12400, top_speed_rpm_vss_fault 12400 (0xFFFF disables)"
                ),
                "xdf_export": True,
                "cli": "python -m guzzionboard honda-keihin-mgm",
                "api": "POST /api/tools/honda-keihin-mgm",
                "doc": "docs/HONDA_KEIHIN_MGM.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; reuses honda_keihin single-byte mod-256 repair at 0x3FFF8. "
                    "Clean-room Renesas M32R disassembly; no binaries bundled. Both MS0 and "
                    "MS1 are actively switchable (byte-identical in stock) and exposed. "
                    "Coexists with untouched honda_pgmfi_research CB600F rows. Independent "
                    "16 KiB bootloader [0,0x4000) is read-only (sum 0x00, no bypass, fault "
                    "0xC300; byte-identical to MFN); app/periodic bypass bit 7 @0x3FF44 must "
                    "be 0. Excludes bootloader, axes/pointers, all-0xFF ign ceiling maps "
                    "0x39FEE/0x3A359, 5-col aux table 0x3A6E9, disabled soft-cut slots 0-5, "
                    "gear ratios, skip bitmasks, config flags 0x3FF40..0x3FF45, MIKRTH/ECMID, "
                    "and emissions/exhaust-valve flags."
                ),
            },
            {
                "id": "honda-keihin-mgj",
                "kind": "container",
                "make": "Honda",
                "makes": ["Honda"],
                "label": "Honda Keihin CBF1000F SC64 (38770-MGJ-D02, 256 KiB M32R)",
                "profiles": ["honda_cbf1000f_mgj_offline"],
                "format": "Raw 256 KiB Renesas M32R big-endian .bin (@0x3FFF8 tail-end-8-aaaa)",
                "checksum_family": "honda_keihin",
                "editable_map_ids": 1,
                "scope_summary": (
                    "1 verified CBF1000F / CBF1000FA SC64 stock calibration (byte-identical "
                    "between ApexECUVault MIT and aeaphichart/HondaECU-1 GPL-3.0; "
                    "38770-MGJ-D02, MGJA206 @0x3FFDE, ECMID 0100B30101; 25 active entries, "
                    "single map set via direct ld24 addressing, no MS1): 8 u16be fuel, 13 u8 "
                    "2D ign (thr (5,3), clamped 0..255), ign_fallback 35x1 u8, "
                    "rev_limit_neutral 8600/8800, rev_limit_main 10400/10500, "
                    "rev_limit_ign_offset +1000 RPM"
                ),
                "xdf_export": True,
                "cli": "python -m guzzionboard honda-keihin-mgj",
                "api": "POST /api/tools/honda-keihin-mgj",
                "doc": "docs/HONDA_KEIHIN_MGJ.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; reuses honda_keihin single-byte mod-256 repair at 0x3FFF8. "
                    "Clean-room Renesas M32R disassembly; no binaries bundled. Single map set "
                    "with direct ld24 addressing (0x2E200..0x2E2DF and 0x346D3..0x3FF3F erased "
                    "0xFF). Coexists with untouched honda_pgmfi_research CBF1000 row. "
                    "Independent 16 KiB bootloader [0,0x4000) is read-only (sum 0x00, no "
                    "bypass, fault 0xC300); app/periodic bypass bit 7 @0x3FF44 must be 0. "
                    "Excludes bootloader, axes, erased gaps, config flags 0x3FF40..0x3FF45, "
                    "30-byte all-128 block 0x346B5..0x346D2, gear 3-6 speed-cut state machine "
                    "0x1F1EC..0x1F216, MIKRTH/ECMID, and emissions/exhaust-valve flags."
                ),
            },
            {
                "id": "honda-keihin-men",
                "kind": "container",
                "make": "Honda",
                "makes": ["Honda"],
                "label": "Honda Keihin CRF450R PE05 (38770-MEN-E21, 256 KiB half-populated M32R)",
                "profiles": ["honda_crf450r_men_offline"],
                "format": "Raw 256 KiB half-populated Renesas M32R big-endian .bin (@0x1FFFA half-tail-end-6-aaaa)",
                "checksum_family": "honda_keihin",
                "editable_map_ids": 1,
                "scope_summary": (
                    "1 verified 2009 CRF450R PE05 stock calibration (3/3 byte-identical across "
                    "ApexECUVault MIT, HondaECU GPL-3.0, and aeaphichart/HondaECU-1 GPL-3.0; "
                    "38770-MEN-E21, MENL405 @0x1FF74, no MIKRTH/ECMID; 8 active MS0 entries, "
                    "vestigial MS1 read-only): fuel_map & fuel_tps 29x18 u16be, ign_state3/2/1 "
                    "29x18 u8 (2-input debounced state 0x8041EE, clamped 0..255), ign_fallback "
                    "29x1 u8, rev_limit_main 11250/11450 RPM, rev_limit_ign_offset +500 RPM"
                ),
                "xdf_export": True,
                "cli": "python -m guzzionboard honda-keihin-men",
                "api": "POST /api/tools/honda-keihin-men",
                "doc": "docs/HONDA_KEIHIN_MEN.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; reuses honda_keihin single-byte mod-256 repair at 0x1FFFA "
                    "(half-tail-end-6-aaaa; upper 128 KiB [0x20000,0x40000) verified all 0xFF). "
                    "Clean-room Renesas M32R disassembly; no binaries bundled. Enforces all "
                    "three independent zero-sum regions: read-only boot [0,0x4000) (no bypass, "
                    "fault 0xC300), read-only code [0x04000,0x0D000) (fault 0xC300), and cal "
                    "[0x0D000,0x20000); refuses repair if boot or code sum is non-zero or if "
                    "bypass bit 7 @0x042CC is set. Refuses invalid-checksum 38770-EKCJ-J000. "
                    "Selector RAM 0x8041F9 is only written 0, so unreachable MS1 is read-only. "
                    "Coexists with untouched honda_pgmfi_research CRF450R 2009-2013 row."
                ),
            },
            {
                "id": "honda-keihin-mkh",
                "kind": "container",
                "make": "Honda",
                "makes": ["Honda"],
                "label": "Honda Keihin X-ADV 750 RC95 35 kW (38770-MKH-D42, 512 KiB MPC560x)",
                "profiles": ["honda_xadv750_mkh_offline"],
                "format": "Raw 512 KiB Freescale/ST MPC560x PowerPC VLE big-endian .bin (@0x7FFF8 tail-end-8-ff)",
                "checksum_family": "honda_keihin",
                "editable_map_ids": 1,
                "scope_summary": (
                    "1 verified 2018-2019 X-ADV 750 RC95 35 kW stock calibration (3/3 "
                    "byte-identical across ApexECUVault MIT, HondaECU GPL-3.0, and "
                    "aeaphichart/HondaECU-1 GPL-3.0; upstream MKH-D22.bin is also identical; "
                    "38770-MKH-D42, MKHF204\\x00 @0x776C4, no MIKRTH/ECMID; 21 active "
                    "parallel-twin u16be entries): 4 fuel 35x25, ign_fallback 35x1, 2 ign_aux "
                    "35x25, 6 ign_bank_{lo,mid,hi} 35x25 (thr (1,1), clamped <= 1024), 6 "
                    "ign_ceiling_gear1..6 35x1, rev_limit_main 7300/7500 RPM, "
                    "rev_limit_ign_offset +2000 RPM"
                ),
                "xdf_export": True,
                "cli": "python -m guzzionboard honda-keihin-mkh",
                "api": "POST /api/tools/honda-keihin-mkh",
                "doc": "docs/HONDA_KEIHIN_MKH.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; reuses honda_keihin single-byte mod-256 repair at 0x7FFF8. "
                    "Clean-room MPC560x/SPC560x PowerPC VLE disassembly; no binaries bundled. "
                    "Independent 32 KiB bootloader [0,0x8000) is read-only (sum 0x00, boot "
                    "bypass @0x07C42 == 0, fault 0xC300); app bypass bit 7 @0x16954 must be 0. "
                    "Coexists with untouched honda_pgmfi_research X-ADV 750 2017-2020 row. "
                    "Excludes bootloader, axes, pointer tables, trailing 0x0000 pads, config "
                    "flags 0x16950..0x16957, ceiling timers/exit steps, disabled neutral/aux "
                    "limiters 0x6FA20..0x6FA27, aux RPM window 6200/6400 @0x6F6D4, unverified "
                    "0x75124 table, DCT tables, 0x7FFD0 footer, and emissions/immo flags."
                ),
            },
            {
                "id": "honda-keihin-mjm",
                "kind": "container",
                "make": "Honda",
                "makes": ["Honda"],
                "label": "Honda Keihin VFR800F RC79 (38770-MJM-D14, 512 KiB MPC560x)",
                "profiles": ["honda_vfr800f_mjm_offline"],
                "format": "Raw 512 KiB Freescale/ST MPC560x PowerPC VLE big-endian .bin (@0x7FFF8 tail-end-8-ff)",
                "checksum_family": "honda_keihin",
                "editable_map_ids": 1,
                "scope_summary": (
                    "1 verified 2014-2016 VFR800F RC79 stock calibration (38770-MJM-D14, "
                    "MJMA307\\x00 @0x4DE28, ECMID 01017A0103; 50 active V4 VTEC u16be "
                    "entries on 35x25 axes): 2V/4V MAP+TPS fuel, 3 ign banks (2V/4V), "
                    "6 ign_ceiling_gear1..6, rev_limit_main 12100/12300 RPM, "
                    "rev_limit_ign_offset +800 RPM"
                ),
                "xdf_export": True,
                "cli": "python -m guzzionboard honda-keihin-mjm",
                "api": "POST /api/tools/honda-keihin-mjm",
                "doc": "docs/HONDA_KEIHIN_MJM.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; reuses honda_keihin single-byte mod-256 repair at 0x7FFF8. "
                    "Clean-room MPC560x VLE disassembly; no binaries bundled. Independent "
                    "32 KiB bootloader [0,0x8000) is read-only. Excludes bootloader, axes, "
                    "pointer tables, trailing pads, false-positive 0x3CAC0 rev pair, "
                    "VTEC/bypass/config bytes, and emissions/immo flags."
                ),
            },
            {
                "id": "honda-keihin-k61",
                "kind": "container",
                "make": "Honda",
                "makes": ["Honda"],
                "label": "Honda Keihin BeAT POP eSP (30400-K61-601, 256 KiB MPC560x)",
                "profiles": ["honda_beat_pop_k61_offline"],
                "format": "Raw 256 KiB Freescale/ST MPC560x PowerPC VLE big-endian .bin (@0x3FFF8 tail-end-8-ff)",
                "checksum_family": "honda_keihin",
                "editable_map_ids": 1,
                "scope_summary": (
                    "1 verified 2017-2022 BeAT POP eSP stock calibration (30400-K61-601, "
                    "K61A601  @0x3D16C; 7 active single-cylinder u16be entries on 29x25 "
                    "axes): fuel_fallback, fuel_main, fuel_alt, ign_fallback, ign_main, "
                    "rev_limit_main 9400/9500 RPM, rev_limit_ign_offset +1500 RPM"
                ),
                "xdf_export": True,
                "cli": "python -m guzzionboard honda-keihin-k61",
                "api": "POST /api/tools/honda-keihin-k61",
                "doc": "docs/HONDA_KEIHIN_K61.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; reuses honda_keihin single-byte mod-256 repair at 0x3FFF8. "
                    "Clean-room MPC560x VLE disassembly; no binaries bundled. Independent "
                    "32 KiB bootloader [0,0x8000) is read-only. Excludes false-positive "
                    "rev candidates (0x3AF06/0x39750/0x398A4), ACG/ISS/immo/bypass flags."
                ),
            },
            {
                "id": "honda-keihin-h8c",
                "kind": "container",
                "make": "Honda",
                "makes": ["Honda"],
                "label": "Honda Keihin Small-Bike H8/300H (56 KiB, 7 IDs)",
                "profiles": ["honda_keihin_h8c_offline"],
                "format": "Raw 56 KiB Renesas H8/300H big-endian .bin (m16c-cal-tail-0xdfef / 0x7fef)",
                "checksum_family": "honda_keihin",
                "editable_map_ids": 7,
                "scope_summary": (
                    "7 verified 56 KiB H8/300H stock calibrations across 6 SW-IDs and "
                    "2 layouts (CBR150R KPP-602/N02/T03, CBR250R KYJ-922, Scoopy i "
                    "KYT-901, Wave 125i KYL-T01, Wave 110i S3 KWW-601): 29x22/26x18 "
                    "fuel, ign_main (and ign_alt on non-CVT layouts; omitted on "
                    "KYTA101), rev_limit_main"
                ),
                "xdf_export": True,
                "cli": "python -m guzzionboard honda-keihin-h8c",
                "api": "POST /api/tools/honda-keihin-h8c",
                "doc": "docs/HONDA_KEIHIN_H8C.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; reuses legacy ecu_image_checksums layout keys "
                    "m16c-cal-tail-0xdfef / m16c-cal-tail-0x7fef (MCU is Renesas H8/300H). "
                    "No binaries bundled. Excludes unused 0xFF slot 0xAF74..0xB1F2 and "
                    "unreferenced KYTA101 0xACF6. Refuses bad-checksum KYJ-971."
                ),
            },
            {
                "id": "honda-keihin-m16c",
                "kind": "container",
                "make": "Honda",
                "makes": ["Honda"],
                "label": "Honda Keihin Small-Bike M16C/R8C (48/64/96 KiB, 30 IDs)",
                "profiles": ["honda_keihin_m16c_offline"],
                "format": "Raw 48/64/96 KiB Renesas M16C/R8C little-endian .bin (8 KiB boot + cal-tail)",
                "checksum_family": "honda_keihin",
                "editable_map_ids": 30,
                "scope_summary": (
                    "30 verified 48/64/96 KiB M16C/R8C stock calibrations across 15 "
                    "SW-IDs and 8 layouts (9x48K KWWM30B/30D/404, 17x64K "
                    "K03S10A/203/301/K1MA101/K28J103/K45N101/K58M101/K73K101/K76L102, "
                    "4x96K K0FA103/K26P102/K94A102): fuel_tps, ign, inline rev-limit pairs"
                ),
                "xdf_export": True,
                "cli": "python -m guzzionboard honda-keihin-m16c",
                "api": "POST /api/tools/honda-keihin-m16c",
                "doc": "docs/HONDA_KEIHIN_M16C.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; verifies independent 8 KiB boot zero-sum (read-only) "
                    "plus app checksum and M16C opcode anchors. Coexists with untouched "
                    "honda_keihin_offline.py and bundled *_gob.xdf definitions (6 shared "
                    "IDs: K26-911/931/B13/C31, KYK-D12, K0F-A01). K1MA101 tps_29 uses "
                    "non-strict <= (padded tail). KWWM404 rev_limit_fuel_aux @0x54E5 is "
                    "gated on <65000 (active on K26-911 only). KYK-D12 @0x1E93 stays in "
                    "CRF110F_KYK_D12_gob.xdf."
                ),
            },
            {
                "id": "harley-delphi",
                "kind": "container",
                "make": "Harley-Davidson",
                "makes": ["Harley-Davidson"],
                "label": "Harley-Davidson Delphi CAN/J1850 & Centurion .ori",
                "profiles": ["harley_delphi_offline"],
                "format": "Centurion .ori (168,189 B CAN / 67,952 B J1850 / 65,904 B early J1850) or raw CAN (160/16 KiB) / J1850 (64 KiB / 32 KiB early / BLK2) .bin",
                "checksum_family": "harley_delphi",
                "editable_map_ids": 8,
                "scope_summary": (
                    "2 editable CAN cal versions (617: 41000184F, 41000210C, FP3:15T1031900; "
                    "621: 621SGH203-01; 7 tables/scalars), 3 single-sample-verified 2005+ J1850 "
                    "cal versions (9: 34427-10C [7 maps, MAP-indexed VE]; 141: 34232-06 [7 maps, "
                    "TPS-indexed VE]; 127: 127NG002-000 [5 maps, RPM-limit block excluded]), "
                    "and 1 early 2001-2004 J1850 MC68HC912 cal version (105: BHB10503-000, ECM "
                    "32772-01, 65,904 B .ori / 32 KiB raw flash, 7 maps with CPU12-traced "
                    "descriptors & cut/resume rev limiters); checksum-only + raw extraction for "
                    "other matching CAN and J1850 dumps"
                ),
                "bundled_binary": None,
                "xdf_export": True,
                "cli": "python -m guzzionboard harley-delphi",
                "api": "POST /api/tools/harley-delphi",
                "doc": "docs/HARLEY_DELPHI_OFFLINE.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; no customer files, VINs, or binaries bundled. Verified 25/25 "
                    "blocks across 9 external public Centurion .ori files (5 CAN + 3 J1850 + "
                    "1 early J1850). CAN/2005+ J1850 use per-block u16be two's-complement byte "
                    "sum at +0 (outer BLK1 skips nested BLK2; BLK0/BLK6 vectors are strictly "
                    "read-only). Early J1850 (MC68HC912) uses positive u16be byte sum at +1 "
                    "(confirmed in CPU12 ROM 0xF62F..0xF66B); code/vectors [0x1600, 0x8000) "
                    "stay read-only. Centurion header, VIN slots (incl. early J1850 EEPROM "
                    "[0x0928, 0x0939)), config_low, config_mid, and page separators are never "
                    "read and stay byte-identical on repack (and stripped on extract-raw). "
                    "Excludes partial CAN .ori, non-Delphi encrypted .ori, and unverified "
                    "2017+ M8 layouts."
                ),
            },
            {
                "id": "ktm-keihin-hex",
                "kind": "container",
                "make": "KTM",
                "makes": ["KTM", "Husqvarna"],
                "label": "KTM Keihin (LC8 990/1190 RC8, LC4 690 FI & EP, HV16)",
                "profiles": ["ktm_keihin_offline"],
                "format": "TuneECU 2.5.x .hex container (hdr[0]=97, 64/128 KiB cal window)",
                "checksum_family": "ktm_keihin_hex",
                "editable_map_ids": 37,
                "scope_summary": "37 mType IDs across 12 eAddr rows (28 FI + 9 EP, valid_mod=0)",
                "bundled_binary": None,
                "xdf_export": True,
                "cli": "python -m guzzionboard ktm-hex",
                "api": "POST /api/tools/ktm-hex",
                "doc": "docs/KTM_KEIHIN_HEX.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; derived clean-room from AGroupOfBears/OpenShimFTDI@998e2f01 "
                    "(GPL-3.0). Reuses the TuneECU XOR/CBC codec and BE16 MapChecksum math "
                    "cross-checked on bundled Triumph 20207Map.hex, while no real KTM .hex "
                    "binary is bundled (all 37 KTM IDs verified on synthetic fixtures only; "
                    "live_binary_verified=false). Covers 0x30000..0x40000 (11 eAddr rows) and "
                    "0x60000..0x80000 (eAddr[45], 2011+ 1190 RC8 R, including 4x mirrored u8 "
                    "second throttle). Preserves header[4:20] verbatim (ASCII map ID). "
                    "No emissions-device disable toggles (eAddr[33..38]) or K-Line flashing."
                ),
            },
            {
                "id": "sagem-tuneecu-hex",
                "kind": "container",
                "make": "Triumph",
                "makes": ["Triumph", "Aprilia", "Benelli"],
                "label": "Sagem MC1000/MC2000 (Triumph 885/955/TT600/Speed Four, Aprilia ETV/RST1000, Benelli Tornado 900)",
                "profiles": ["sagem_mc_offline"],
                "format": "TuneECU 2.5.x .hex container (hdr[0]=100, 32 KiB cal window 0x08000..0x10000)",
                "checksum_family": "sagem_tuneecu_hex",
                "editable_map_ids": 100,
                "scope_summary": "100 mType IDs across 13 eAddr rows (61 Triumph triple, 8 Triumph four, 19 Aprilia, 12 Benelli; valid_mod=0)",
                "bundled_binary": None,
                "xdf_export": True,
                "cli": "python -m guzzionboard sagem-hex",
                "api": "POST /api/tools/sagem-hex",
                "doc": "docs/SAGEM_TUNEECU_HEX.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; derived clean-room from AGroupOfBears/OpenShimFTDI@998e2f01 "
                    "(GPL-3.0). Reuses the TuneECU XOR/CBC codec and b\"nfo\" framing cross-checked "
                    "on bundled Triumph 20207Map.hex, while no real Sagem .hex binary is bundled "
                    "(all 100 Sagem IDs verified on synthetic fixtures only; live_binary_verified=false). "
                    "2D tables are column-major and multi-byte words are little-endian. Verifies "
                    "header[24:28] against mType seed p6 and the 0x6000..0x7FFF low-firmware byte "
                    "sum; repairs only header[14:16] and the 8-byte dual u32le trailer. Note: "
                    "Aprilia ETV Caponord 1000 and RST Futura 1000 remain catalog-inferred as 16m "
                    "pending verification on real hardware. No emissions-device disable toggles "
                    "(eAddr[33..34]) or K-Line flashing."
                ),
            },
            {
                "id": "delphi-mt05-2",
                "kind": "gated-flat-flash",
                "make": "Mash",
                "makes": ["Mash"],
                "label": "Delphi MT05.2 (256 KiB XC164CS; ht007r1504 / D000101 mapped, generic checksum)",
                "profiles": ["delphi_mt05_kline_research"],
                "format": "256 KiB Infineon XC164CS raw flash .bin (128-slot JMPS gated)",
                "checksum_family": "delphi_mt05_2",
                "editable_map_ids": 1,
                "scope_summary": (
                    "1 mapped firmware (ht007r1504 / D000101, 10 tables: 1x 9x9 candidate "
                    "VE/load + 9 provisional 1D curves); 3-block checksum verify & cal-only "
                    "repair for 256 KiB XC164CS MT05.2"
                ),
                "bundled_binary": None,
                "xdf_export": True,
                "cli": "python -m guzzionboard delphi-mt05",
                "api": "POST /api/tools/delphi-mt05",
                "doc": "docs/DELPHI_MT05_2_OFFLINE.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; derived clean-room from Njavris/m05.2@e71e2432 "
                    "(MIT for original analysis/docs/tools; NOTICE excludes vendor dumps "
                    "and derived tables; no vendor binary bundled). Verified against 4 real "
                    "Mash Black Seven 125 Euro 4 (2018) read dumps (boot 0xEE88, cal 0x8D79, "
                    "app 0x25C2); unflashed (upstream ecu_tool marks calibration writing "
                    "experimental). Fixes upstream ecu_tool main.c:208 app-length bug "
                    "(0x34FFC excluding 0x3FFFC magic instead of 0x34FFE). Repair updates "
                    "only 0x0AFFE and refuses corrupt boot/app or 0xAA00 bypass magic. "
                    "Table editing and XDF export require matching ht007r1504/D000101/28097344 "
                    "IDs and self-describing headers; unmapped MT05.2 builds are checksum-only. "
                    "9 curves and axis bindings are provisional (raw counts / 0-based indices). "
                    "Refuses 128 KiB XC164CM MT05, MT05.3 CAN, and Harley-Davidson Delphi CAN "
                    "(MC9S12XEP768). Adaptation log 0x04000..0x04D00 is preserved verbatim; "
                    "no seed/key unlock or K-Line/CAN flashing."
                ),
            },
            {
                "id": "walbro-tuneecu-hex",
                "kind": "container",
                "make": "Benelli",
                "makes": ["Benelli"],
                "label": "Walbro ECUA-1 (Benelli TnT/Tornado/Tre-K/R160 1130 & TnT/Tre-K 899)",
                "profiles": ["walbro_ecua1_offline"],
                "format": "TuneECU 2.5.x .hex container (hdr[0]=104, 64 KiB cal window 0x10000..0x20000)",
                "checksum_family": "walbro_tuneecu_hex",
                "editable_map_ids": 34,
                "scope_summary": "34 mType IDs across 6 eAddr rows 55..60 and 7 eBloc layouts 60..66 (28 dual-map 1130 + 6 single-map 899; valid_mod=0)",
                "bundled_binary": None,
                "xdf_export": True,
                "cli": "python -m guzzionboard walbro-hex",
                "api": "POST /api/tools/walbro-hex",
                "doc": "docs/WALBRO_ECUA_TUNEECU_HEX.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": (
                    "Offline only; derived clean-room from AGroupOfBears/OpenShimFTDI@998e2f01 "
                    "(GPL-3.0). Reuses the TuneECU XOR/CBC codec and b\"nfo\" framing cross-checked "
                    "on bundled Triumph 20207Map.hex, while no real Walbro .hex binary is bundled "
                    "(all 34 Walbro IDs verified on synthetic fixtures only; live_binary_verified=false). "
                    "2D tables (32x16: F0/I0, plus F1/I1 when has_map1) are column-major and "
                    "multi-byte words are big-endian. Preserves header[0:28] verbatim (typT >= 80 "
                    "does not write header[14:16]) and repairs only the 8-byte dual u32le trailer "
                    "(cal_end split primary; cal_base accepted). The synthesized BE16 0x1FFFE "
                    "flash calibration checksum is computed and reported only (not stored in .hex; "
                    "TuneECU appends it at 0x1FFE0 during flashing). Fixes upstream IMap.cs:1427 "
                    "Map 1 fan-off hysteresis read. No O2-sensor disable switches (eAddr[35..36]), "
                    "seed/key, or K-Line flashing."
                ),
            },
        ],
        # Aftermarket ECU and e-moto controller offline editors operate on
        # standalone user-supplied calibration files outside OEM vehicle rows
        # and are reported beside container_editors, never folded into
        # tunable_offline.
        "aftermarket_editors": [
            {
                "id": "aracer-amx",
                "kind": "aftermarket",
                "label": "aRacer RC X-Series (.amx / .asx)",
                "format": "aRacer RC X-series XML or user-key-encrypted .amx/.asx",
                "checksum_family": None,
                "checksum_status": "none-in-file",
                "cli": "python -m guzzionboard aracer-amx",
                "api": "POST /api/tools/aracer-amx",
                "doc": "docs/ARACER_AMX_OFFLINE.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": "Offline only; encrypted .amx/.asx files require operator-supplied key1/key2 (no keys are bundled or stored).",
            },
            {
                "id": "bazzaz-zfm",
                "kind": "aftermarket",
                "label": "Bazzaz Z-Fi fuel map (.zfm1)",
                "format": "516-byte Bazzaz Z-Fi / Z-Fi TC / Z-Fi QS binary fuel trim grid (36x12)",
                "checksum_family": None,
                "checksum_status": "none-in-file",
                "cli": "python -m guzzionboard bazzaz-zfm",
                "api": "POST /api/tools/bazzaz-zfm",
                "doc": "docs/BAZZAZ_ZFM_OFFLINE.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": "Offline only; no in-file checksum (preserves 15-byte header, 36 zero row separators, and 6-byte trailer verbatim).",
            },
            {
                "id": "canopen-dcf",
                "kind": "aftermarket",
                "label": "CANopen CiA 306 (.dcf — Sevcon Gen4 / Zero / Curtis)",
                "format": "CANopen CiA 306 Device Configuration File (.dcf)",
                "checksum_family": None,
                "checksum_status": "none-in-file",
                "cli": "python -m guzzionboard canopen-dcf",
                "api": "POST /api/tools/canopen-dcf",
                "doc": "docs/CANOPEN_DCF_OFFLINE.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": "Offline only; span-preserving edits on writable VAR objects. Controller 0x5620 CONFIG_CHECKSUM stays read-only.",
            },
            {
                "id": "emublack-xml",
                "kind": "aftermarket",
                "label": "ECUMaster EMU / EMU Black XML (.emub / .xml.emub3 / .emubt)",
                "format": "Plaintext ECUMaster v2 .emub, v3 .xml.emub3, and .emubt table exports",
                "checksum_family": None,
                "checksum_status": "unverified-external-v3",
                "cli": "python -m guzzionboard emublack-xml",
                "api": "POST /api/tools/emublack-xml",
                "doc": "docs/EMUBLACK_XML_OFFLINE.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": "Offline only; refuses encrypted binary .emub3 ZIP archives. On v3 XML, variablesChecksum/tablesChecksum remain read-only.",
            },
            {
                "id": "fardriver-heb",
                "kind": "aftermarket",
                "label": "FarDriver compact parameter backup (.heb)",
                "format": "696-byte Nanjing FarDriver .heb backup (245 typed fields)",
                "checksum_family": None,
                "checksum_status": "preserved-word-0xb9",
                "cli": "python -m guzzionboard fardriver-heb",
                "api": "POST /api/tools/fardriver-heb",
                "doc": "docs/FARDRIVER_HEB_OFFLINE.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": "Offline only; HA80 firmware default gate (opt-in allow_untested_firmware). Word 0xB9 digest preserved untouched.",
            },
            {
                "id": "maxxecu-save",
                "kind": "aftermarket",
                "label": "MaxxECU MTune (.MaxxECU-save)",
                "format": "Plaintext MaxxECU MTune XML calibration file",
                "checksum_family": None,
                "checksum_status": "none-observed",
                "cli": "python -m guzzionboard maxxecu-save",
                "api": "POST /api/tools/maxxecu-save",
                "doc": "docs/MAXXECU_SAVE_OFFLINE.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": "Offline only; refuses encrypted .maxxecu-encrypted-save files and .MaxxECU-Zip-log archives. 4D tables stay read-only.",
            },
            {
                "id": "tunerstudio-msq",
                "kind": "aftermarket",
                "label": "TunerStudio XML (.msq — MicroSquirt / MegaSquirt / Speeduino / rusEFI)",
                "format": "TunerStudio <msq> XML tune file (optional matching .ini)",
                "checksum_family": None,
                "checksum_status": "none-in-file",
                "cli": "python -m guzzionboard tunerstudio-msq",
                "api": "POST /api/tools/tunerstudio-msq",
                "doc": "docs/TUNERSTUDIO_MSQ_OFFLINE.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": "Offline only; span-preserving edits keep pins, trigger geometry, luaScript, checksums, and emissions toggles read-only.",
            },
            {
                "id": "vesc-xml",
                "kind": "aftermarket",
                "label": "VESC Tool XML (MCConfiguration / APPConfiguration)",
                "format": "VESC Tool motor/app XML configuration export",
                "checksum_family": None,
                "checksum_status": "none-in-file",
                "cli": "python -m guzzionboard vesc-xml",
                "api": "POST /api/tools/vesc-xml",
                "doc": "docs/VESC_XML_OFFLINE.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": "Offline only; enforces vescinterface.cpp safety invariants and keeps motor-ID/commutation/kill-switch params read-only.",
            },
            {
                "id": "votol-ini",
                "kind": "aftermarket",
                "label": "VOTOL EM-series parameter backup (.ini)",
                "format": "119-line signed int8 VOTOL / SiAECOSYS EM-series .ini backup",
                "checksum_family": None,
                "checksum_status": "none-in-file",
                "cli": "python -m guzzionboard votol-ini",
                "api": "POST /api/tools/votol-ini",
                "doc": "docs/VOTOL_EM_INI_OFFLINE.md",
                "flash_supported": False,
                "hardware_tested": False,
                "caveat": "Offline only; 55 of 77 fields editable, 16 GPIO ports kept read-only, optional factory_path baseline clamp.",
            },
        ],
        "note": (
            "Offline editing does not guarantee checksum repair for a specific image. "
            "A model routed to an editable family is not necessarily "
            "a model a definition names: 'models_named_by_a_definition' is the "
            "smaller, honest count of bikes with a table to open. "
            "'models_covered_by_applicability' is the weaker tier: a definition "
            "whose own description says it fits the bike, without being "
            "calibrated to it. Flash is blocked "
            "by default where the catalog write gate is closed; reviewed source "
            "eligibility is reported separately and does not require a local bench test. "
            "nothing in this report authorizes a write to an ECU."
        ),
    }


def provider_for_checksums(families: list[str], *, name: str = "builtin-ecu-image-checksum") -> ChecksumProvider:
    """A checksum provider that satisfies the normal tuning build gate.

    The tuning builder refuses a build when the definition declares checksums and
    no provider is selected.  For the families this project implements, the
    provider is the shipped verifier/repairer in
    :mod:`guzzionboard.ecu_image_checksums` - the same code
    ``/api/maps/research-export`` uses - exposed through the ordinary
    :class:`~guzzionboard.checksums.ChecksumProvider` contract so a tune file can
    be built through the one supported path instead of a parallel one.

    It is intentionally named for what it is: a built-in, hash-scoped local
    implementation.  It verifies its own deterministic output on the file; it is
    not a vendor tool and proves nothing about an ECU.
    """
    supported = tuple(f for f in families if f in ecu_image_checksums.REPAIRERS)
    if not supported:
        raise ValueError(
            "no shipped checksum implementation covers "
            f"{', '.join(families) or 'an empty family list'}"
        )

    def update(data: bytes, _context: dict) -> bytes:
        out = data
        for family in supported:
            out = ecu_image_checksums.REPAIRERS[family](out)
        return out

    def verify(data: bytes, _context: dict) -> bool:
        for family in supported:
            records = ecu_image_checksums._records_list(
                ecu_image_checksums.VERIFIERS[family](data)
            )
            if not records or not all(rec.get("ok") for rec in records):
                return False
        return True

    return ChecksumProvider(
        provider_id=name,
        name="Built-in ECU image checksum (offline repair)",
        version="1",
        supported_checksums=supported,
        update_fn=update,
        verify_fn=verify,
        verified=True,
        note=(
            "Repairs only the checksum bytes this family stores in the image, on "
            "the local file. Signatures, bootloader admission and fitment are not "
            "verified."
        ),
        source="guzzionboard/ecu_image_checksums.py",
    )
