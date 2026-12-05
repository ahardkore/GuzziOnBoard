#!/usr/bin/env python3
"""Bundle the reported Rexxer getter table as an explicitly unverified index."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs/REXXER_PWG_RESEARCH.md"
OUTPUT = ROOT / "web/rexxer-reference.json"


def build() -> str:
    raw = DOC.read_bytes()
    text = raw.decode("utf-8")
    section = text.split("| Vendor | Families |", 1)[1].split("## References", 1)[0]
    entries = []
    for line in section.splitlines():
        parts = line.split("|")
        if len(parts) < 4:
            continue
        vendor = parts[1].strip()
        entries.extend({"vendor": vendor, "name": name} for name in re.findall(r"`(get_[^`]+)`", parts[2]))
    return json.dumps({"source": "docs/REXXER_PWG_RESEARCH.md", "sha256": hashlib.sha256(raw).hexdigest(),
                       "reported_prose_count": 84, "table_count": len(entries), "entries": entries},
                      ensure_ascii=False, separators=(",", ":")) + "\n"


if __name__ == "__main__":
    OUTPUT.write_text(build(), encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
