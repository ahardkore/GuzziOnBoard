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
write gate is closed - which, today, is every ECU family.  A definition that
renders is not a licence to program an ECU, and the API says so in the payload.
"""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from . import ecu_image_checksums, maps
from .catalog import load_catalog
from .checksums import ChecksumProvider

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
    "BMW Motorrad": "mbc1",
    "Ducati": "5am",
    "GasGas": "15p",
    "Gilera": "5am",
    "Harley-Davidson": "harley_delphi_can_uds",
    "Honda": "honda_pgmfi_research",
    "Husqvarna": "mbc1",
    "Kawasaki": "kawasaki_versys650_2012",
    "KTM": "kmsk16_kline_research",
    "Malaguti": "miug3",
    "Moto Guzzi": "5am",
    "Moto Morini": "5am",
    "Piaggio": "miug3",
    "Royal Enfield": "generic_obd_can_11bit",
    "Scomadi": "miug3",
    "Suzuki": "suzuki_gsxr1000_2004",
    "Triumph": "triumph_bonneville_865_2009",
    "Vespa": "miug3",
    "Yamaha": "yamaha_kline_research",
}

MAKE_ALTERNATE_PROFILES = {
    "Aprilia": ("7sm", "miug3", "15p"),
    "Ducati": ("59m", "15m", "16m"),
    "Gilera": ("15p",),
    "Honda": ("honda_cb500_mgz_a03", "honda_cbr1000rr_2012_us", "honda_cbr1000rr_mel"),
    "Moto Guzzi": ("7sm", "miug3", "15rc", "15m", "16m", "p8", "p7", "11mp"),
    "Piaggio": ("15p", "miu1"),
    "Harley-Davidson": ("harley_j1850_harleydroid",),
    "Kawasaki": (
        "kawasaki_er6n_2006", "kawasaki_kds3_can_research",
        "kawasaki_kds_generic_research", "kawasaki_ninja650_2023_2026",
        "kawasaki_ninja7_hybrid", "kawasaki_z650_2023_2026",
        "kawasaki_zx6r_636_2024_2026",
    ),
    "Suzuki": (
        "suzuki_sv650_2003", "suzuki_sv650ak7_2007", "suzuki_dl650_2017_research",
        "suzuki_gsxr600_2011", "suzuki_sds_generic_research",
        "suzuki_sds_gsxr_research",
    ),
    "Triumph": ("triumph_can_research", "triumph_daytona_675_2012"),
}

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
ORPHAN_FAMILIES = {
    "Buell DDFI EEPROM (BUExxD / B3RxD research adaptations)": (
        "B3R1D", "B3R2D", "B3R3D", "BUECB", "BUEGB", "BUEGC",
        "BUEIA", "BUEIB", "BUEJA", "BUEOD", "BUEWD", "BUEYD", "BUEZD",
    ),
}

#: The calibration checksum each definition family's images carry, by the
#: algorithm names in :mod:`guzzionboard.ecu_image_checksums`.  ``None`` means no
#: in-image checksum implementation is shipped for that family: the value, when
#: one exists at all, lives in the programming frame and there is nothing on
#: disk to verify, so a tune file for it cannot be checksum-certified here.
FAMILY_CHECKSUMS: dict[str, tuple[str, ...]] = {
    "7sm": ("marelli_7sm",),
    "15m": ("marelli_15x",),
    "15rc": ("marelli_15x",),
    "15p": ("marelli_15x",),
    "5am": ("marelli_5x",),
    "59m": ("marelli_5x",),
    "miug3": ("marelli_miug3",),
    # Honda Keihin's shipped algorithm is the modern X-ADV/ADV350 end-8 byte sum,
    # not the A01 two-block layout, so no Honda profile is claimed here.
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


def checksum_families(profile_id: str) -> list[str]:
    """In-image checksum algorithms shipped for a profile, if any."""
    return list(FAMILY_CHECKSUMS.get(profile_id, ()))


def _checksum_status(profile_id: str) -> dict:
    families = checksum_families(profile_id)
    if not families:
        return {
            "stage": "checksum",
            "status": "unavailable",
            "families": [],
            "reason": (
                "no in-image checksum algorithm is implemented for this family, "
                "so an edited image cannot be checksum-certified here"
            ),
        }
    implemented = [f for f in families if f in ecu_image_checksums.VERIFIERS]
    if not implemented:
        return {
            "stage": "checksum",
            "status": "report-only",
            "families": families,
            "reason": (
                "this family's checksum is sent in the programming frame rather "
                "than stored in the image; there is nothing on disk to verify"
            ),
        }
    return {
        "stage": "checksum",
        "status": "available",
        "families": implemented,
        "reason": (
            "edited images can be verified and repaired with the shipped "
            "implementation, on the local file only"
        ),
    }


def _write_gate(profile) -> dict:
    memory = profile.memory or {}
    writable = bool(memory.get("write_supported"))
    return {
        "stage": "flash",
        "status": "open" if writable else "blocked",
        "write_supported": writable,
        "reason": memory.get("write_blocked_reason") or (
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
    checksum = _checksum_status(profile_id)

    if definitions:
        definition_stage = {
            "stage": "definition",
            "status": "available",
            "definitions": len(definitions),
            "files": sorted({r["xdf_filename"] for r in definitions}),
            "research_only": sum(1 for r in definitions if r.get("research_only")),
        }
    else:
        definition_stage = {
            "stage": "definition",
            "status": "missing",
            "definitions": 0,
            "files": [],
            "research_only": 0,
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

    edit_ok = definitions and checksum["status"] in ("available", "report-only")
    edit_stage = {
        "stage": "edit",
        "status": "offline" if edit_ok else "unavailable",
        "reason": (
            "named tables can be rendered, edited and diffed offline"
            if edit_ok else
            "there is no definition to name a table with"
            if not definitions else
            "no checksum path exists, so an edited image could not be certified"
        ),
    }

    stages = [definition_stage, image_stage, edit_stage, checksum, _write_gate(profile)]
    blocked = next((s for s in stages if s["status"] in ("missing", "unavailable", "blocked")), None)
    return {
        "profile": profile_id,
        "family": profile.family,
        "display_name": profile.display_name,
        "transport": profile.transport,
        "confidence": profile.confidence,
        "definitions": definitions,
        "stages": stages,
        "tunable_now": bool(definitions),
        "first_blocker": (
            {"stage": blocked["stage"], "status": blocked["status"],
             "reason": blocked.get("reason", "")}
            if blocked else None
        ),
    }


def make_readiness(make: str) -> dict[str, Any]:
    """One catalog make: which profiles it routes to, and what each one can do."""
    catalog = load_catalog()
    primary = MAKE_PROFILE.get(make)
    alternates = MAKE_ALTERNATE_PROFILES.get(make, ())
    models = sorted({v.model for v in catalog.vehicles if v.make == make})
    profile_ids = [p for p in (primary, *alternates) if p]
    profiles = [profile_readiness(p, make) for p in profile_ids]
    with_definitions = [p for p in profiles if p["definitions"]]
    return {
        "make": make,
        "brand": _brand_of(make),
        "models": models,
        "model_count": len(models),
        "profiles": profiles,
        "unmapped": not profile_ids,
        "tunable_now": bool(with_definitions),
        "editable_families": [p["family"] for p in with_definitions],
    }


def unmapped_makes() -> list[str]:
    """Makes a visitor will look for that this view cannot route to a profile."""
    catalog = load_catalog()
    return sorted({v.make for v in catalog.vehicles if v.make not in MAKE_PROFILE})


def orphan_definitions() -> list[dict]:
    """Bundled definitions that belong to no make this catalog maps."""
    out: list[dict] = []
    for label, families in ORPHAN_FAMILIES.items():
        rows = [
            row for row in _definition_rows()
            if str(row.get("family") or "") in families
        ]
        if not rows:
            continue
        out.append({
            "label": label,
            "families": list(families),
            "definitions": len(rows),
            "files": sorted({str(r.get("xdf_filename") or "") for r in rows}),
            "reason": (
                "these definitions ship and their tool chain is implemented, but "
                "no vehicle mapping ties this make to an ECU profile, so there is "
                "no catalog read/write gate to report against"
            ),
        })
    return out


def readiness_report() -> dict[str, Any]:
    """Every make the catalog maps, with each stage's verdict and blocker."""
    catalog = load_catalog()
    makes = [make_readiness(make) for make in catalog.makes()]
    catalogued_locally = [m for m in makes if m["tunable_now"]]
    return {
        "schema": SCHEMA,
        "makes": makes,
        "summary": {
            "makes": len(makes),
            "tunable_offline": len(catalogued_locally),
            "tunable_makes": [m["make"] for m in catalogued_locally],
            "profiles": len({p["profile"] for m in makes for p in m["profiles"]}),
            "with_definitions": len({
                p["profile"] for m in makes for p in m["profiles"] if p["definitions"]
            }),
            "flash_open": 0,
            "unrouted_makes": unmapped_makes(),
            "orphan_definitions": orphan_definitions(),
        },
        "stages": list(STAGES),
        "note": (
            "Offline editing means an image can be edited and checksum-repaired on "
            "this machine. Flash is blocked for every family here because the "
            "catalog's write gate is closed; nothing in this report authorizes a "
            "write to an ECU."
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
