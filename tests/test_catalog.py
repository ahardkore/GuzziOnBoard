"""Catalog integrity: the data is the product, so it gets validated."""
from pathlib import Path

import pytest

from guzzionboard.catalog import (
    CONFIDENCE_LEVELS,
    CatalogError,
    confidence_rank,
    load_catalog,
    meets,
)


@pytest.fixture(scope="module")
def catalog():
    return load_catalog()


def test_vehicle_catalog_size_matches_the_documented_figure():
    """`docs/ARCHITECTURE.md` quotes the vehicle-catalog size and its makes.

    It said "81 model variants" long after the catalog had grown to 637 across
    19 makes, because nothing compared the document to the data. Pin both.
    """
    from collections import Counter
    catalog = load_catalog()
    assert len(catalog.vehicles) == 842
    make = Counter(v.make for v in catalog.vehicles)
    assert len(make) == 28, sorted(make)
    assert make["Moto Guzzi"] == 101
    assert make["Kawasaki"] == 56
    assert make["Harley-Davidson"] == 207
    assert make["Honda"] == 247
    assert make["CFMoto"] == 3
    assert make["Energica"] == 1
    assert make["Indian"] == 1
    assert make["Sur-Ron"] == 1
    assert make["Zero Motorcycles"] == 2


def test_catalog_loads_every_ecu_family(catalog):
    assert set(catalog.ecus) >= {
        "p8", "16m", "15m", "15rc", "59m", "5am", "7sm", "miug3",
        "miug4", "11mp", "mana_tcu",
    }


def test_coverage_spans_the_last_25_model_years(catalog):
    summary = catalog.summary()
    low, high = summary["year_range"]
    assert low <= 2000 and high >= 2025
    # Every model year in the window has at least one mapped motorcycle.
    for year in range(2000, 2026):
        assert any(v.covers(year) for v in catalog.vehicles), f"no coverage for {year}"


def test_every_vehicle_points_at_a_known_ecu(catalog):
    for vehicle in catalog.vehicles:
        assert vehicle.ecu in catalog.ecus


def test_confidence_levels_are_from_the_declared_vocabulary(catalog):
    for profile in catalog.ecus.values():
        assert profile.confidence in CONFIDENCE_LEVELS
        for param in profile.parameters:
            assert param.confidence in CONFIDENCE_LEVELS
        for actuator in profile.actuators:
            assert actuator.confidence in CONFIDENCE_LEVELS
        for routine in profile.routines:
            assert routine.confidence in CONFIDENCE_LEVELS
    for vehicle in catalog.vehicles:
        assert vehicle.confidence in CONFIDENCE_LEVELS


def test_confidence_ranking_orders_correctly():
    assert confidence_rank("verified-capture") < confidence_rank("documented")
    assert confidence_rank("documented") < confidence_rank("inferred")
    assert meets("verified-bench") and meets("documented")
    assert not meets("inferred") and not meets("unknown")


def test_low_confidence_families_cannot_offer_control_actions(catalog):
    for profile in catalog.ecus.values():
        if profile.confidence in ("inferred", "unknown"):
            assert not profile.supports("actuators")
            assert not profile.supports("dtc_clear")
            # Catalogued observations remain usable in simulation/replay;
            # the physical_supported boundary is enforced separately.
            if "identify" in profile.capabilities:
                assert profile.supports("identify")


def test_unvalidated_family_transports_are_explicitly_blocked(catalog):
    blocked = {"p8", "15m", "15rc", "59m", "miug3", "miug4", "11mp", "mana_tcu"}
    for ecu_id in blocked:
        session = catalog.ecu(ecu_id).session
        assert session["physical_supported"] is False
        assert session["physical_blocked_reason"]

    # These are the non-5AM families with a family-specific primary framing
    # definition or raw physical-address capture in the evidence bundle.
    assert catalog.ecu("16m").session.get("physical_supported", True)
    assert catalog.ecu("7sm").session.get("physical_supported", True)


def test_local_identifiers_are_unique_within_a_family(catalog):
    for profile in catalog.ecus.values():
        ids = [p.local_id for p in profile.parameters]
        if profile.id == "suzuki_gsxr600_2011":
            # Eight independent channels share one 21 08 sensor snapshot.
            assert len(ids) == 8 and set(ids) == {0x08}
        elif profile.id == "suzuki_sv650ak7_2007":
            assert len(ids) == 6 and set(ids) == {0x08}
        elif profile.id == "honda_cbr600rr_2005":
            # Channels share the source-specific 71 10 and 71 D1 tables.
            assert len(ids) == 9 and ids.count(0x10) == 7 and ids.count(0xD1) == 2
        elif profile.id == "honda_cb500f_dashble":
            assert len(ids) == 9 and ids.count(0x11) == 7 and ids.count(0xD1) == 2
        elif profile.id == "honda_ctx700_minidash":
            assert len(ids) == 10 and ids.count(0x11) == 8 and ids.count(0xD1) == 2
        elif profile.id == "honda_pgmfi_research":
            assert len(ids) == 18 and all(ids.count(table) == 3 for table in (0x10, 0x11, 0x17))
        else:
            assert len(ids) == len(set(ids)), f"{profile.id} has duplicate local ids"
        keys = [p.key for p in profile.parameters]
        assert len(keys) == len(set(keys))
        act = [a.local_id for a in profile.actuators]
        assert len(act) == len(set(act)), f"{profile.id} has duplicate actuator ids"


def test_dangerous_actuators_carry_a_warning(catalog):
    for profile in catalog.ecus.values():
        for actuator in profile.actuators:
            if actuator.group in ("fuelling", "ignition") or "pump" in actuator.key:
                assert actuator.warning, f"{profile.id}:{actuator.key} needs a warning"
            assert actuator.max_pulse_s <= 30


def test_every_family_declares_its_sources(catalog):
    for profile in catalog.ecus.values():
        assert profile.sources, f"{profile.id} has no provenance"
        assert profile.notes


def test_memory_writing_is_only_claimed_where_the_protocol_is_verified(catalog):
    """Writing is no longer blocked by policy - it is gated on evidence.

    A family may declare ``write_supported`` only once its programming block
    is marked ``verified-*``. Anything less and it must carry a reason saying
    what is missing, so the refusal is actionable rather than dogmatic.
    """
    for profile in catalog.ecus.values():
        memory = profile.memory or {}
        confidence = memory.get("programming", {}).get("confidence", "")
        if memory.get("write_supported"):
            assert confidence.startswith("verified"), (
                f"{profile.id} claims write support on a "
                f"{confidence or 'missing'} programming definition"
            )
            assert "memory_write" in profile.capabilities
        else:
            assert memory.get("write_blocked_reason"), (
                f"{profile.id} refuses writes without saying why"
            )
            assert "memory_write" not in profile.capabilities


def test_readable_families_declare_region_geometry_or_refuse(catalog):
    """A read path must either know its geometry or admit that it does not."""
    for profile in catalog.ecus.values():
        memory = profile.memory or {}
        if not memory.get("read_supported"):
            continue
        assert memory.get("programming", {}).get("protocol"), profile.id
        for name, region in memory.get("regions", {}).items():
            if not region.get("size"):
                assert region.get("note"), (
                    f"{profile.id}:{name} has no size and no explanation"
                )


def test_5am_scalings_match_the_verified_capture(catalog):
    p = catalog.ecu("5am")
    assert p.parameter("rpm").local_id == 0x30
    assert p.parameter("coolant_temp").bias == -40
    assert p.parameter("throttle").scale == 0.1
    assert p.parameter("injection_ms").scale == 0.001
    assert p.parameter("battery").scale == 0.1
    integrator = p.parameter("lambda_int_f")
    assert integrator.signed and integrator.length == 2
    assert p.actuator("fuel_pump").local_id == 5
    assert p.actuator("coil_rear").local_id == 3
    assert p.routine("tps_reset").service == 0x31
    assert p.routine("tps_reset").local_id == 0x21
    assert p.memory["image_size"] == 327680


def test_dead_identifiers_are_excluded_from_live_polling(catalog):
    p = catalog.ecu("5am")
    assert any(x.dead for x in p.parameters)
    assert all(not x.dead for x in p.live_parameters)


def test_shared_sae_dtc_table_is_merged_into_every_family(catalog):
    for profile in catalog.ecus.values():
        assert profile.dtc_descriptions.get("P0130")
        assert profile.dtc_descriptions.get("P0335")


def test_running_changes_resolve_to_the_narrower_window(catalog):
    # The V11 moved 15M -> 15RC during 2002.
    assert catalog.ambiguous("V11 Sport", 2002)
    _, profile = catalog.resolve("V11 Sport", 2001)
    assert profile.id == "15m"
    _, profile = catalog.resolve("V11 Sport", 2005)
    assert profile.id == "15rc"


def test_resolution_covers_a_representative_bike_from_each_era(catalog):
    expected = {
        ("California EV", 1999): "15m",
        ("V7 Classic", 2010): "15rc",
        ("Griso 1200 8V", 2012): "5am",
        ("Stelvio 1200", 2009): "5am",
        ("V7 II Stone", 2016): "miug3",
        ("California 1400 Touring", 2015): "7sm",
        ("V7 III Stone", 2018): "miug3",
        ("V7 850 Stone", 2023): "miug4",
        ("V7 850 Stone", 2025): "11mp",
        ("V7 Sport", 2025): "11mp",
        ("Bellagio 940", 2010): "5am",
        ("MGS-01 Corsa", 2005): "15m",
        ("Stelvio", 2025): "11mp",
        ("Nevada Classic 750", 2013): "miug3",
        ("V9 Bobber", 2022): "miug4",
        ("V85 TT Travel", 2020): "7sm",
        ("V100 Mandello", 2023): "11mp",
    }
    for (model, year), ecu_id in expected.items():
        _, profile = catalog.resolve(model, year)
        assert profile.id == ecu_id, f"{model} {year} -> {profile.id}, want {ecu_id}"


def test_unknown_vehicle_raises_rather_than_guessing(catalog):
    with pytest.raises(CatalogError):
        catalog.resolve("Ducati Monster", 2015)
    with pytest.raises(CatalogError):
        catalog.ecu("not-an-ecu")


# -- cross-brand coverage (Ducati, Aprilia) ---------------------------------


def test_cross_brand_makes_are_present(catalog):
    assert set(catalog.makes()) == {
        "Aprilia", "Benelli", "BMW Motorrad", "Buell", "CFMoto", "Ducati",
        "Energica", "GasGas", "Gilera", "Harley-Davidson", "Honda",
        "Husqvarna", "Indian", "Kawasaki", "KTM", "Malaguti", "Mash",
        "Moto Guzzi", "Moto Morini", "Piaggio", "Royal Enfield", "Scomadi",
        "Sur-Ron", "Suzuki", "Triumph", "Vespa", "Yamaha", "Zero Motorcycles",
    }


def test_brand_year_model_selection_cascade(catalog):
    """Garage search is brand first, then year, then that year's models."""
    # Second step: a brand only offers years it has catalogued models for.
    assert catalog.years("Triumph") == list(range(1999, 2022))
    assert catalog.years("Mash") == [2018]
    assert catalog.years("KTM") == list(range(2005, 2016)) + list(range(2020, 2027))
    assert 2012 in catalog.years("Moto Guzzi")
    assert 2012 in catalog.years("honda")  # make matching is case-insensitive
    assert catalog.years("No Such Brand") == []
    # Gap years must not be offered even when neighbouring years are (KTM has
    # no catalogued model for 2016-2019; Kawasaki 2021-2022 is covered only by
    # the Concours 14 / 1400GTR offline broadcast reference row).
    assert 2016 not in catalog.years("KTM") and 2019 not in catalog.years("KTM")
    assert catalog.models("Kawasaki", 2021) == ["Concours 14 / 1400GTR"]
    assert catalog.models("Kawasaki", 2022) == ["Concours 14 / 1400GTR"]

    # Third step: only the models catalogued for the chosen brand + year.
    assert "Griso 1200 8V" in catalog.models("Moto Guzzi", 2012)
    assert "Griso 1200 8V" not in catalog.models("Moto Guzzi", 1992)
    assert "Griso 1200 8V" not in catalog.models("Honda", 2012)
    # A model with a year gap disappears for the gap years and returns after.
    assert "ADV 160" in catalog.models("Honda", 2026)
    assert "ADV 160" not in catalog.models("Honda", 2024)
    # Every model offered for a year resolves for that brand + year.
    for make, year in (("Moto Guzzi", 2012), ("Honda", 2014), ("Triumph", 2012)):
        for model in catalog.models(make, year):
            assert catalog.find(model, year, make), (make, model, year)
    # Without a year the historical brand-wide listing is unchanged.
    assert "Griso 1200 8V" in catalog.models("Moto Guzzi")


def test_a_vehicle_row_is_graded_on_fitment_not_on_whose_bike_it_is(catalog):
    """Provenance is not a budget of trust that Moto Guzzi owns.

    This test used to assert that every non-Guzzi row is ``inferred`` or
    ``unknown``, because the identifier tables were captured in a Guzzi
    context. That reasoning conflated two separate claims: *how well this
    project knows an ECU family*, and *how well it knows which bikes carry it*.
    ``CATALOG_SCHEMA.md`` already states the correct rule - ``confidence`` is
    per mapping, independently of the ECU's own confidence - and a Ducati 748
    on a documented 16M is no less documented for being a Ducati.

    So the catalog is allowed to disagree with a family in both directions:
    the 15M family is ``inferred`` over the California yet five Ducatis earn
    ``documented`` on the 16M. What is *not* allowed is a row whose grade no
    longer matches the evidence in its own note, or a row that is barely a
    row at all.
    """
    cross = [v for v in catalog.vehicles if v.make != "Moto Guzzi"]
    assert len(cross) >= 30

    # A row on a family shared with another make says how far its own
    # evidence goes - that is the hazard the old rule was reaching for, and it
    # is tested by name below.

    # Both directions of the independence rule are exercised, so neither a
    # blanket cap nor a blanket promotion can pass unnoticed.
    assert any(
        confidence_rank(v.confidence) < confidence_rank(catalog.ecus[v.ecu].confidence)
        for v in catalog.vehicles
    ), "no row outranks its family; a blanket cap may have crept back in"
    assert any(
        confidence_rank(v.confidence) > confidence_rank(catalog.ecus[v.ecu].confidence)
        for v in catalog.vehicles
    ), "no row is more cautious than its family; the demotion path is untested"

    # The specific rows the rule used to forbid, now graded on their evidence.
    documented_across_makes = {
        ("Ducati", "748"), ("Ducati", "916"), ("Ducati", "996"),
        ("Honda", "CRF110F (KYK-D12)"), ("Suzuki", "GSX1300R Hayabusa"),
        ("Buell", "XB9SX"),
    }
    graded = {(v.make, v.model) for v in catalog.vehicles if v.confidence == "documented"}
    assert documented_across_makes <= graded, documented_across_makes - graded


def test_every_row_on_a_shared_family_says_whose_evidence_it_is(catalog):
    """Rows reaching across makes must say how far their own evidence goes.

    The 5AM, 16M and MBC1 families are fitted by more than one make. A row
    that shares a family and says nothing would let a Guzzi-derived reading be
    mistaken for a Ducati one, which is the real hazard - not the make name.
    """
    shared = {
        ecu for ecu in catalog.ecus
        if len({v.make for v in catalog.vehicles if v.ecu == ecu}) > 1
    }
    assert shared, "no family is shared between makes any more; this guard is stale"
    for vehicle in catalog.vehicles:
        if vehicle.ecu in shared:
            assert vehicle.notes.strip(), (vehicle.make, vehicle.model, vehicle.ecu)


def test_find_scopes_by_make(catalog):
    # the same model name may exist under different makes one day
    assert catalog.find("748", 2000, "Ducati")
    assert not catalog.find("748", 2000, "Moto Guzzi")
    # 916: P8 for the early cars, 16M for the later ones
    early = catalog.resolve("916", 1995, "Ducati")
    later = catalog.resolve("916", 1997, "Ducati")
    assert early[1].id == "p8" and later[1].id == "16m"


def test_the_59m_family_is_an_honest_placeholder(catalog):
    profile = catalog.ecu("59m")
    assert profile.confidence == "unknown"
    assert not profile.parameters and not profile.actuators
    assert not profile.memory.get("read_supported")
    # Compatibility evidence is not enough to publish any operation.
    assert profile.capabilities == ()


def test_common_motorcycle_coverage_2026_11(catalog):
    """Royal Enfield 650 twins get the documented standard-OBD path; the common
    Yamahas get an honest zero-capability research placeholder."""
    for model in ("Interceptor 650", "Continental GT 650", "Super Meteor 650"):
        entries = catalog.find(model, 2024, "Royal Enfield")
        assert entries and entries[0].ecu == "generic_obd_can_11bit", model
        assert entries[0].confidence == "unknown"
    for model, year in (("MT-07", 2020), ("MT-09", 2019), ("MT-10", 2022),
                        ("YZF-R1", 2022), ("YZF-R6", 2019), ("XSR700", 2018),
                        ("Tracer 700", 2018), ("Tracer 900 GT", 2021), ("MT-03", 2018)):
        entries = catalog.find(model, year, "Yamaha")
        assert entries and entries[0].ecu == "yamaha_kline_research", model
    placeholder = catalog.ecu("yamaha_kline_research")
    assert placeholder.confidence == "unknown"
    assert placeholder.capabilities == ()
    assert placeholder.session["physical_supported"] is False
    for model, year in (("R 1250 GS", 2021), ("R 1300 GS", 2024), ("S 1000 RR", 2022),
                        ("R nineT", 2018), ("G 310 R", 2020)):
        entries = catalog.find(model, year, "BMW Motorrad")
        assert entries and entries[0].ecu == "bmw_can_research", model
    bmw = catalog.ecu("bmw_can_research")
    assert bmw.confidence == "unknown" and bmw.capabilities == ()
    assert bmw.session["physical_supported"] is False
    for model, year in (("V-Strom DL1000", 2015), ("GSX-S750", 2021),
                        ("Bandit 650", 2010), ("Z900", 2019), ("Z400", 2019)):
        make = "Suzuki" if model != "Z900" and model != "Z400" else "Kawasaki"
        assert catalog.find(model, year, make), model


def test_manufacturer_dtc_dictionary_loads_into_profiles():
    from guzzionboard import catalog as catalog_mod
    catalog_mod.load_catalog.cache_clear()
    cat = catalog_mod.load_catalog()
    mfr = catalog_mod._load_json(catalog_mod.CATALOG_DIR / "dtc_manufacturer.json")["codes"]
    assert len(mfr) >= 50
    assert mfr["HONDA:1-1"].startswith("Sensor MAP") and "P0107" in mfr["HONDA:1-1"]
    assert mfr["YAMAHA:12"].startswith("Sensor CKP") and "P0335" in mfr["YAMAHA:12"]
    profile = cat.ecu("7sm")   # has dtc_read capability -> descriptions merged
    assert profile.dtc_descriptions.get("HONDA:1-1") == mfr["HONDA:1-1"]
    from guzzionboard import cfmoto_450mt_can as cf
    for code, desc in cf.CLUSTER_DTC_DESCRIPTIONS.items():
        assert mfr[f"CFMOTO-450MT-CLU:{code}"] == desc
    for code, desc in cf.ABS_DTC_DESCRIPTIONS.items():
        assert mfr[f"CFMOTO-450MT-ABS:{code}"] == desc
    from guzzionboard import harley_dtc_descriptions as hd
    for code, desc in hd.DESCRIPTIONS.items():
        assert mfr[f"HARLEY-J1850:{code}"] == desc
    from guzzionboard import votol_ini
    for mask, name in votol_ini.FAULT_BITS.items():
        assert mfr[f"VOTOL-EM:0x{mask:08X}"].startswith(f"{name} ")


def test_the_summary_reports_open_ended_coverage_up_to_this_year():
    """A pinned literal here went stale every January.

    ``summary()['year_range']`` is shown in the UI and printed in the start-up
    banner as "the catalog covers 1995-2026". Open-ended entries ("2020-") were
    reported up to a hard-coded 2026, so the banner and the API understated the
    catalog from the first day of the next model year.
    """
    from datetime import date

    from guzzionboard.catalog import load_catalog

    catalog = load_catalog()
    summary = catalog.summary()
    expected = max((v.year_to or date.today().year) for v in catalog.vehicles)
    assert summary["year_range"][1] == expected
    assert summary["year_range"][1] >= date.today().year
    assert summary["year_range"][0] == min(v.year_from for v in catalog.vehicles)


# -- catalog rows added because a bundled definition already named the bike --
#
# Two vehicles were missing from this catalog while the definition archive
# already carried their calibration: a Gilera GP 800 with an IAW 5AM
# definition, and the 2001-02 Ducati Monster S4 that two 59M files are titled
# for. Both entries rest on a file in the tree naming the bike, not on a guess.

def test_every_bundled_definition_family_has_a_vehicle_for_the_make_it_names():
    """A bundled XDF with no vehicle row is work nobody can reach."""
    from guzzionboard import tune_readiness

    catalog = load_catalog()
    paired = {
        ("Gilera", "5am"), ("Ducati", "59m"),
    }
    for make, ecu in paired:
        assert any(v.make == make and v.ecu == ecu for v in catalog.vehicles), (make, ecu)
        profile = next(p for p in tune_readiness.make_readiness(make)["profiles"]
                       if p["profile"] == ecu)
        assert profile["definitions"], f"{make}/{ecu} has a vehicle but no definition"


def test_every_bundled_definition_is_reachable_from_some_make():
    """Every definition shipped is reachable: an unreachable one is dead weight.

    This is the join the Gilera GP 800 and Ducati Monster S4 rows were added to
    fix - and the check that would have caught them, because a bundled file
    whose family no vehicle maps to is work nobody can open.
    """
    from guzzionboard import maps, tune_readiness

    reachable = {
        name
        for make in tune_readiness.readiness_report()["makes"]
        for profile in make["profiles"]
        for name in (profile["stages"][0].get("files") or ())
    }
    bundled = {Path(x.path).name for x in maps.load_bundled_xdfs()}
    assert bundled - reachable == set()


def test_a_newly_added_row_does_not_outrank_the_family_it_points_at():
    """Rows added from a definition or a public listing are ``inferred`` fitments.

    Not because of the make, but because a document naming a bike proves which
    ECU family belongs in it, not that this project has exercised that bike.
    """
    rows = (
        ("Ducati", "Monster S4 916", 2002),
        ("BMW Motorrad", "C 600 Sport", 2013),
        ("BMW Motorrad", "C 650 GT", 2013),
    )
    catalog = load_catalog()
    for make, model, year in rows:
        found = catalog.find(model, year, make)
        assert found, (make, model, year)
        vehicle = found[0]
        assert vehicle.confidence in ("inferred", "unknown"), (
            make, model, vehicle.confidence
        )


def test_moto_guzzi_fitment_displacements_and_tps_regressions(catalog):
    """Pin the Moto Guzzi catalog facts corrected in the full-family audit."""
    assert not catalog.find("1000 S i.e.", 1991, "Moto Guzzi")
    assert not catalog.find("Stelvio 1200 (2024)", 2024, "Moto Guzzi")

    bellagio, _ = catalog.resolve("Bellagio 940", 2010, "Moto Guzzi")
    assert (bellagio.ecu, bellagio.tps, bellagio.displacement) == ("5am", "PF3C", "936")

    for model in ("Griso 1200 8V", "Norge 1200 GT 8V", "1200 Sport 8V", "Stelvio 1200 8V NTX"):
        v, _ = catalog.resolve(model, 2012, "Moto Guzzi")
        assert (v.ecu, v.tps) == ("5am", "PF2C"), (model, v.ecu, v.tps)

    for model in ("V7 III Stone", "V7 III Special", "V7 III Racer", "V7 III Carbon"):
        v, _ = catalog.resolve(model, 2019, "Moto Guzzi")
        assert (v.ecu, v.displacement) == ("miug3", "744"), model

    cali_p7, _ = catalog.resolve("California III i.e.", 1991, "Moto Guzzi")
    cali_p8, _ = catalog.resolve("California III i.e.", 1993, "Moto Guzzi")
    quota_p7, _ = catalog.resolve("Quota 1000", 1992, "Moto Guzzi")
    quota_p8, _ = catalog.resolve("Quota 1000", 1995, "Moto Guzzi")
    assert (cali_p7.ecu, cali_p7.displacement) == ("p7", "949")
    assert (cali_p8.ecu, cali_p8.displacement) == ("p8", "949")
    assert (quota_p7.ecu, quota_p7.displacement) == ("p7", "949")
    assert (quota_p8.ecu, quota_p8.displacement) == ("p8", "949")
    assert not catalog.find("California III i.e.", 1995, "Moto Guzzi")

    for model in ("California Aluminium", "California Titanium", "V11 Ballabio", "California Vintage"):
        yr = 2008 if model == "California Vintage" else 2004
        v, _ = catalog.resolve(model, yr, "Moto Guzzi")
        assert (v.ecu, v.tps) == ("15rc", "PF3C"), model

    for model in ("Daytona RS", "V10 Centauro"):
        v, _ = catalog.resolve(model, 1998, "Moto Guzzi")
        assert (v.ecu, v.tps) == ("16m", "PF09"), model

    assert not catalog.find("V85 Strada", 2023, "Moto Guzzi")
    strada, _ = catalog.resolve("V85 Strada", 2024, "Moto Guzzi")
    assert strada.ecu == "11mp"
    assert catalog.resolve("V85 TT", 2020, "Moto Guzzi")[0].ecu == "7sm"
    assert catalog.resolve("V85 TT", 2021, "Moto Guzzi")[0].ecu == "11mp"

    # Every Moto Guzzi ECU JSON has no stale GuzziCanDiag.zip / 1000 S i.e. reference.
    for ecu_id in ("miug4", "11mp"):
        sources = " ".join(catalog.ecu(ecu_id).sources)
        assert "GuzziCanDiag_V0.02.zip" in sources
        assert "GuzziCanDiag.zip" not in sources
    assert "1000 S" not in " ".join(v.model for v in catalog.vehicles if v.make == "Moto Guzzi")

    breva_1200, _ = catalog.resolve("Breva 1200", 2008, "Moto Guzzi")
    assert (breva_1200.ecu, breva_1200.displacement, breva_1200.tps) == ("5am", "1151", "PF1C")
    norge_gtl, _ = catalog.resolve("Norge 1200 GTL", 2008, "Moto Guzzi")
    assert (norge_gtl.ecu, norge_gtl.tps) == ("5am", "PF1C")
    assert not catalog.find("Norge 1200 GTL", 2012, "Moto Guzzi")
