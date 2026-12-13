#!/usr/bin/env python3
"""Bundle the measured Rexxer getter table as an explicitly unverified index.

The table in ``docs/REXXER_PWG_RESEARCH.md`` is the getter census read from the
shipped ``PWGChecksum.dll``'s managed metadata (83 getters, plus
``CalcolaChecksum`` / ``SetDLLPath`` / ``SetDLLPath_DS`` / two constructors = 88
methods). It is *names only*: every getter is ``extern`` and the native
``Cktrl.dll`` that implements them is not in the installer, so nothing here is a
supported checksum.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs" / "REXXER_PWG_RESEARCH.md"
OUTPUT = ROOT / "web" / "rexxer-reference.json"

#: Read from the four-PEH census of the shipped DLL; the doc's table is parsed
#: below and cross-checked against these so a bad edit cannot pass silently.
EXPECTED_GETTERS = 83
EXPECTED_METHODS = 88


def build() -> str:
    raw = DOC.read_bytes()
    text = raw.decode("utf-8")

    # The census table is the one introduced by "## The measured census".
    section = text.split("## The measured census", 1)[1].split("## The two that matter", 1)[0]
    entries = []
    for line in section.splitlines():
        parts = line.split("|")
        if len(parts) < 4:
            continue
        vendor = parts[1].strip()
        if not vendor:
            continue
        entries.extend({"vendor": vendor, "name": name} for name in re.findall(r"`(get_[^`]+)`", parts[2]))

    if len(entries) != EXPECTED_GETTERS:
        raise SystemExit(
            f"expected {EXPECTED_GETTERS} getters in {DOC.name}, parsed {len(entries)}; "
            "fix the census table before rebuilding"
        )

    payload = {
        "source": "docs/REXXER_PWG_RESEARCH.md",
        "sha256": hashlib.sha256(raw).hexdigest(),
        "dll": {
            "name": "PWGChecksum.dll",
            "bytes": 11782,
            "sha256": "d9cb83383923f0be4a75c19f445b5dc844d065bd455552c4d43b135f90d86cd3",
        },
        "method_count": EXPECTED_METHODS,
        "getter_count": len(entries),
        "entries": entries,
    }
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n"


if __name__ == "__main__":
    OUTPUT.write_text(build(), encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
