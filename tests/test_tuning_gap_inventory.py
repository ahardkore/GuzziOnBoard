"""Keep the tuning research inventory aligned with catalog coverage."""
from __future__ import annotations

import collections
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_every_profile_and_catalog_make_is_represented():
    text = (ROOT / "docs/TUNING_GAPS_BY_FAMILY.md").read_text(encoding="utf-8")
    vehicles = json.loads((ROOT / "guzzionboard/catalog/vehicles.json").read_text())["vehicles"]
    rows = dict(re.findall(r"^\| `([^`]+)` \| (.+)$", text, re.MULTILINE))
    profiles = [json.loads(p.read_text()) for p in (ROOT / "guzzionboard/catalog/ecus").glob("*.json")]
    assert set(rows) == {profile["id"] for profile in profiles}
    for profile in profiles:
        row = rows[profile["id"]]
        makes = sorted({v.get("make", "Unknown") for v in vehicles if v.get("ecu") == profile["id"]})
        assert (", ".join(makes) if makes else "ECU-only / no catalog mapping") in row
        read = "yes" if profile.get("memory", {}).get("read_supported") is True else "no / unspecified"
        assert f"| {read} |" in row


def test_xdf_family_inventory_matches_catalog():
    text = (ROOT / "docs/TUNING_GAPS_BY_FAMILY.md").read_text(encoding="utf-8")
    entries = json.loads((ROOT / "guzzionboard/xdfs/catalog.json").read_text())
    counts = collections.Counter((entry["brand"], entry["family"]) for entry in entries)
    for (brand, family), count in counts.items():
        assert f"| {brand} | {family} | {count} |" in text
