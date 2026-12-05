#!/usr/bin/env python3
"""Bundle the text-only Marelli research evidence for the offline workstation.

The evidence files are authoritative and never rewritten. No executable binary
is included; scripts and disassembly are displayed as inert text. Historical
reports retain their own corrections and are not rewritten as current claims.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "reports" / "marelli-security"
OUTPUT = ROOT / "web" / "marelli-evidence.json"
ALLOWED = {".md", ".json", ".txt", ".py"}


def build() -> str:
    files = []
    for path in sorted(SOURCE.iterdir(), key=lambda p: p.name.lower()):
        if not path.is_file() or path.suffix not in ALLOWED:
            continue
        content = path.read_bytes()
        files.append({"name": path.name, "sha256": hashlib.sha256(content).hexdigest(),
                      "text": content.decode("utf-8")})
    return json.dumps({"source": "reports/marelli-security", "files": files}, ensure_ascii=False,
                      separators=(",", ":")) + "\n"


if __name__ == "__main__":
    OUTPUT.write_text(build(), encoding="utf-8")
    print(f"Wrote {OUTPUT.relative_to(ROOT)}")
