#!/usr/bin/env python3
"""Regenerate guzzionboard/catalog/ecmspy_buell.json from the EcmSpy installer.

EcmSpy Mono ships its XML databases inside an Inno Setup 5.5.6 archive; the
catalog in this repository was extracted from that payload and is pinned to
one exact installer by SHA-256. This script turns an extracted payload back
into the catalog byte-for-byte, and refuses any other installer.

The payload layout the catalog was built from:

    innoextract -I app EcmSpy_Mono_2.0-Setup.exe     # or extract everything
    # -> app/files.xml, app/rtdata.xml and the 14 dataset XMLs

Usage:

    python3 scripts/extract_ecmspy_catalog.py \
        --setup /path/EcmSpy_Mono_2.0-Setup.exe \
        --app   /path/extracted/app

`--app` points at a directory already extracted with innoextract (any
release that reads Inno Setup 5.5.6 works; the catalog itself was built
with the mplabsorg fork at 34f65747). The output defaults to this
repository's catalog path; `--output` overrides it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DEFAULT_OUTPUT = REPO / "guzzionboard" / "catalog" / "ecmspy_buell.json"

#: SHA-256 of EcmSpy_Mono_2.0-Setup.exe (Inno Setup 5.5.6, payload dated
#: 2014-01-26). The catalog is only regenerated from this exact installer.
SETUP_SHA256 = "3c44f9435bcdbf5e4e69326c0a063fb64328db09fc9a793858154b57769f66b7"

#: The fourteen dataset XMLs that carry ``eeoffsets`` tables.
DATASETS = (
    "B2RIB", "BUE1D", "BUE2D", "BUE3D", "BUECB", "BUEGB", "BUEGC",
    "BUEIA", "BUEIB", "BUEKA", "BUEOD", "BUEWD", "BUEYD", "BUEZD",
)


def rows(path: Path, tag: str) -> list[dict[str, str]]:
    """All data rows named ``tag``, in document order, as plain dicts.

    The schema block at the top of each DataSet is skipped; everything else
    is an element whose children are the columns.
    """
    root = ET.parse(path).getroot()
    out: list[dict[str, str]] = []
    for element in root:
        name = element.tag.split("}")[-1]
        if name.lower() == "schema":
            continue
        if name == tag:
            out.append({
                child.tag.split("}")[-1]: (child.text or "")
                for child in element
            })
    return out


def build_catalog(setup: Path, app: Path) -> dict:
    digest = hashlib.sha256(setup.read_bytes()).hexdigest()
    if digest != SETUP_SHA256:
        raise SystemExit(
            f"refusing to extract: {setup.name} has SHA-256 {digest}, "
            f"expected {SETUP_SHA256}"
        )
    if not app.is_dir():
        raise SystemExit(f"payload not extracted: {app} is missing")

    file_rows = rows(app / "files.xml", "file")
    ecm_rows = rows(app / "files.xml", "ecm")
    rtdata = {
        "rtoffsets": rows(app / "rtdata.xml", "rtoffsets"),
        "bits": rows(app / "rtdata.xml", "bits"),
        "bitnames": rows(app / "rtdata.xml", "bitnames"),
    }
    datasets: dict[str, dict[str, object]] = {}
    for name in DATASETS:
        path = app / f"{name}.xml"
        if not path.is_file():
            raise SystemExit(f"missing dataset XML: {path}")
        datasets[name] = {
            "eeprom": rows(path, "eeprom"),
            "pages": rows(path, "pages"),
            "eeoffsets": rows(path, "eeoffsets"),
            "bits": rows(path, "bits"),
            "bitnames": rows(path, "bitnames"),
        }

    return {
        "source": {
            "installer": setup.name,
            "setup_sha256": digest,
            "inno_setup_version": "5.5.6",
            "payload": "app/files.xml, app/rtdata.xml and the 14 dataset XMLs",
            "extracted_with": (
                "innoextract (mplabsorg fork, commit 34f65747); regenerate "
                "with scripts/extract_ecmspy_catalog.py"
            ),
            "note": (
                "Data extracted from the EcmSpy installer for research; "
                "the rows are EcmSpy's own database content. See "
                "docs/BUELL_DDFI_RESEARCH.md for provenance and limits."
            ),
        },
        "file_version": file_rows[0].get("version", "") if file_rows else "",
        "ecms": ecm_rows,
        "datasets": datasets,
        "rtdata": rtdata,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--setup", required=True, type=Path,
                        help="path to EcmSpy_Mono_2.0-Setup.exe")
    parser.add_argument("--app", required=True, type=Path,
                        help="directory holding the extracted app/*.xml payload")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT,
                        help="catalog JSON to write")
    args = parser.parse_args()

    catalog = build_catalog(args.setup, args.app)
    text = json.dumps(catalog, sort_keys=True, separators=(",", ":")) + "\n"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(text, encoding="utf-8")
    print(
        f"wrote {args.output} ({len(text)} bytes): "
        f"{len(catalog['ecms'])} ECMs, {len(catalog['datasets'])} datasets, "
        f"{sum(len(d['eeoffsets']) for d in catalog['datasets'].values())} "
        f"eeoffsets rows, {len(catalog['rtdata']['rtoffsets'])} frame rows"
    )


if __name__ == "__main__":
    main()
