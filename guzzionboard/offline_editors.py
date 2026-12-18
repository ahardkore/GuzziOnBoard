"""Unified offline tune-file editor catalog and bounded read-only auto-detector.

Aggregates the 29 OEM ECU editors and 9 aftermarket/e-moto editors published by
:func:`guzzionboard.tune_readiness.readiness_report`, plus the read-only
``yamaha-rl78`` slice inspector/XDF exporter and the ``romraider-xml``
definition converter, into one descriptor list for the UI, API, and CLI.

:func:`detect_offline_editor` performs a symlink-safe, bounded read (max 16 MiB
for XML definitions, 8 MiB for tune/firmware files) and only invokes existing
verifiers whose declared container/flash size or header signature matches the
file, so detection stays fast and never writes to disk or opens an ECU.
"""
from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from .ecu_tune import _read_stable
from .romraider_xml import _read_bounded_xml
from .triumph_keihin_tune import _require_abs_path

# Per-slug UI metadata (actions, default inspect selector field, edit hints,
# confirm phrase). Kept in one place so the browser workbench never hardcodes
# 40 divergent handler schemas.
_EDITOR_UI_META: dict[str, dict[str, Any]] = {
    "triumph-keihin-hex": {
        "actions": ["verify", "inspect", "preview", "build", "export-xdf"],
        "item_param": "table",
        "supports_all_maps": False,
        "supports_checksum_repair": False,
        "extensions": [".hex"],
        "confirm_build": "BUILD RESEARCH TRIUMPH HEX",
        "edit_hint": '[{"kind": "table", "name": "F1", "row": 0, "col": 0, "raw": 330}]',
        "edit_schema": {"cell": "tuneecu_table", "scalar": "kind_scalar_raw"},
    },
    "continental-m3c-tpi": {
        "actions": ["verify", "inspect", "preview", "build", "export-xdf"],
        "item_param": "map",
        "supports_all_maps": False,
        "supports_checksum_repair": True,
        "extensions": [".bin"],
        "confirm_build": "BUILD RESEARCH M3C TPI BIN",
        "edit_hint": '[{"kind": "cell", "map": "oil", "row": 0, "col": 0, "raw": 220}]',
        "edit_schema": {"cell": "kind_cell_map_raw"},
    },
    "harley-delphi": {
        "actions": ["verify", "inspect", "preview", "build", "export-xdf", "extract-raw"],
        "item_param": "map",
        "supports_all_maps": False,
        "supports_checksum_repair": True,
        "extensions": [".bin", ".ori"],
        "confirm_build": "BUILD RESEARCH HARLEY DELPHI IMAGE",
        "confirm_extract": "EXTRACT RESEARCH HARLEY DELPHI RAW",
        "edit_hint": '[{"kind": "cell", "map": "ve_front_tps", "row": 0, "col": 0, "raw": 100}]',
        "edit_schema": {"cell": "kind_cell_map_raw"},
    },
    "aracer-amx": {
        "actions": ["verify", "inspect", "diff", "preview", "build"],
        "item_param": "table",
        "extensions": [".amx", ".asx", ".xml"],
        "confirm_build": "BUILD RESEARCH ARACER AMX FILE",
        "has_aracer_keys": True,
        "edit_hint": '[{"kind": "cell", "table": "Fuel_Main", "row": 0, "col": 0, "raw": 100}]',
        "edit_schema": {"cell": "kind_cell_table_raw"},
    },
    "bazzaz-zfm": {
        "actions": ["verify", "inspect", "diff", "preview", "build"],
        "item_param": None,
        "extensions": [".zfm1", ".zfm"],
        "confirm_build": "BUILD RESEARCH BAZZAZ ZFM FILE",
        "edit_hint": '[{"rpm": 6000, "tps": 40, "value": 3}]',
        "edit_schema": {"cell": "bazzaz_rpm_tps"},
    },
    "canopen-dcf": {
        "actions": ["verify", "inspect", "diff", "preview", "build"],
        "item_param": "object_id",
        "extensions": [".dcf"],
        "confirm_build": "BUILD RESEARCH CANOPEN DCF FILE",
        "edit_hint": '[{"id": "6076", "value": 150.0}]',
        "edit_schema": {"scalar": "id_value"},
    },
    "emublack-xml": {
        "actions": ["verify", "inspect", "diff", "preview", "build", "export-emubt"],
        "item_param": "symbol",
        "extensions": [".emub", ".xml.emub3", ".emubt", ".xml"],
        "confirm_build": "BUILD RESEARCH EMUBLACK XML FILE",
        "confirm_emubt": "EXPORT RESEARCH EMUBLACK EMUBT FILE",
        "edit_hint": '[{"kind": "variable", "name": "rpmLimit", "value": 7200}]',
        "edit_schema": {"cell": "nested_cells_table", "scalar": "kind_variable_value"},
    },
    "fardriver-heb": {
        "actions": ["verify", "inspect", "diff", "preview", "build"],
        "item_param": None,
        "extensions": [".heb"],
        "confirm_build": "BUILD RESEARCH FARDRIVER HEB FILE",
        "edit_hint": '[{"field": "throttle_accel_step", "value": 65}]',
        "edit_schema": {"scalar": "field_value"},
    },
    "maxxecu-save": {
        "actions": ["verify", "inspect", "diff", "preview", "build"],
        "item_param": "name",
        "extensions": [".MaxxECU-save", ".xml"],
        "confirm_build": "BUILD RESEARCH MAXXECU SAVE FILE",
        "edit_hint": '[{"kind": "setting", "name": "Fan Ctrl Temp", "value": 88}]',
        "edit_schema": {"cell": "nested_cells_table", "scalar": "kind_setting_value"},
    },
    "tunerstudio-msq": {
        "actions": ["verify", "inspect", "diff", "preview", "build"],
        "item_param": "constant",
        "extensions": [".msq"],
        "confirm_build": "BUILD RESEARCH TUNERSTUDIO MSQ FILE",
        "edit_hint": '[{"name": "veTable", "row": 0, "col": 0, "value": 50.1}]',
        "edit_schema": {"cell": "name_row_col_value", "scalar": "name_value"},
    },
    "vesc-xml": {
        "actions": ["verify", "inspect", "diff", "preview", "build"],
        "item_param": None,
        "extensions": [".xml"],
        "confirm_build": "BUILD RESEARCH VESC XML FILE",
        "edit_hint": '[{"name": "l_current_max", "value": 160}]',
        "edit_schema": {"scalar": "name_value"},
    },
    "votol-ini": {
        "actions": ["verify", "inspect", "diff", "preview", "build"],
        "item_param": None,
        "extensions": [".ini"],
        "confirm_build": "BUILD RESEARCH VOTOL INI FILE",
        "edit_hint": '[{"field": "busbar_current_a", "value": 45}]',
        "edit_schema": {"scalar": "field_value"},
    },
}

_ALL_MAPS_IDS = frozenset({
    "suzuki-denso-m32r",
    "suzuki-denso-sh",
    "suzuki-denso-rh850",
    "yamaha-denso-rh850",
    "honda-shindengen",
})

_STD_CONFIRM: dict[str, str] = {
    "suzuki-denso-m32r": "BUILD RESEARCH SUZUKI DENSO BIN",
    "suzuki-denso-sh": "BUILD RESEARCH SUZUKI DENSO SH BIN",
    "suzuki-denso-rh850": "BUILD RESEARCH SUZUKI DENSO RH850 BIN",
    "yamaha-denso-rh850": "BUILD RESEARCH YAMAHA DENSO RH850 BIN",
    "honda-shindengen": "BUILD RESEARCH HONDA SHINDENGEN BIN",
    "honda-keihin-k64": "BUILD RESEARCH HONDA KEIHIN K64 BIN",
    "honda-keihin-mkf": "BUILD RESEARCH HONDA KEIHIN MKF BIN",
    "honda-keihin-mge": "BUILD RESEARCH HONDA KEIHIN MGE BIN",
    "honda-keihin-sc59": "BUILD RESEARCH HONDA KEIHIN SC59 BIN",
    "honda-keihin-sc57": "BUILD RESEARCH HONDA KEIHIN SC57 BIN",
    "honda-keihin-cbr600rr": "BUILD RESEARCH HONDA KEIHIN CBR600RR BIN",
    "honda-keihin-cb650": "BUILD RESEARCH HONDA KEIHIN CB650 BIN",
    "honda-keihin-cb500": "BUILD RESEARCH HONDA KEIHIN CB500 BIN",
    "honda-keihin-mfn": "BUILD RESEARCH HONDA KEIHIN MFN BIN",
    "honda-keihin-mgm": "BUILD RESEARCH HONDA KEIHIN MGM BIN",
    "honda-keihin-mgj": "BUILD RESEARCH HONDA KEIHIN MGJ BIN",
    "honda-keihin-men": "BUILD RESEARCH HONDA KEIHIN MEN BIN",
    "honda-keihin-mkh": "BUILD RESEARCH HONDA KEIHIN MKH BIN",
    "honda-keihin-mjm": "BUILD RESEARCH HONDA KEIHIN MJM BIN",
    "honda-keihin-k61": "BUILD RESEARCH HONDA KEIHIN K61 BIN",
    "honda-keihin-h8c": "BUILD RESEARCH HONDA KEIHIN H8C BIN",
    "honda-keihin-m16c": "BUILD RESEARCH HONDA KEIHIN M16C BIN",
    "ktm-keihin-hex": "BUILD RESEARCH KTM KEIHIN HEX",
    "sagem-tuneecu-hex": "BUILD RESEARCH SAGEM HEX",
    "delphi-mt05-2": "BUILD RESEARCH DELPHI MT05 BIN",
    "walbro-tuneecu-hex": "BUILD RESEARCH WALBRO HEX",
}

UTILITY_EDITORS: tuple[dict[str, Any], ...] = (
    {
        "id": "yamaha-rl78",
        "group": "utility",
        "kind": "read-only-inspector",
        "make": "Yamaha",
        "makes": ["Yamaha"],
        "label": "Yamaha RL78/F13 R5F10PLH 27,648 B (read-only & XDF export)",
        "format": "27,648-byte (0x6C00) RL78/F13 calibration slice (flash base 0x3000)",
        "checksum_family": "yamaha_rl78",
        "checksum_status": "verify-only",
        "xdf_export": True,
        "supports_install_xdf": True,
        "editable": False,
        "actions": ["verify", "inspect", "export-xdf"],
        "item_param": "map",
        "extensions": [".bin"],
        "api": "POST /api/tools/yamaha-rl78",
        "cli": "python -m guzzionboard yamaha-rl78",
        "doc": "docs/CHECKSUM_AND_DECODER_EVIDENCE.md",
        "flash_supported": False,
        "hardware_tested": False,
        "scope_summary": (
            "Any valid 27,648 B R5F10PLH slice (verified on 12 unique dumps: "
            "Grande B8A0/A1/B0/B1, MX King 2PV1/BKV1/B5V0, WR155 B3M0, MT-15 "
            "B8D0/BHM0, YZF-R125 B5G0; 491 3D + 1,143 2D = 1,634 inline tables)"
        ),
        "caveat": (
            "Strictly read-only (verify, inspect, and TunerPro 1.60 .xdf export). "
            "Editing and checksum repair are refused because the trailing 0x6BFE "
            "word (compensation word vs secondary checksum) is unproven without a "
            "full 192 KiB bootloader ROM. Axes are signed i16le; Z cells are "
            "exported as raw unsigned counts without inferred names or units."
        ),
    },
    {
        "id": "romraider-xml",
        "group": "utility",
        "kind": "definition-converter",
        "make": "Multi-brand",
        "makes": [],
        "label": "RomRaider & EcuFlash XML inspector & XDF converter",
        "format": "RomRaider / EcuFlash <roms>/<rom> XML <-> TunerPro 1.60 .xdf",
        "checksum_family": None,
        "checksum_status": "not-applicable",
        "xdf_export": True,
        "supports_install_xdf": True,
        "editable": False,
        "actions": ["inspect", "identify", "export-xdf", "from-xdf"],
        "item_param": "xmlid",
        "extensions": [".xml"],
        "api": "POST /api/tools/romraider-xml",
        "cli": "python -m guzzionboard romraider-xml",
        "doc": "docs/OFFLINE_TOOLKIT.md",
        "flash_supported": False,
        "hardware_tested": False,
        "scope_summary": (
            "Resolves multi-level <rom base='...'> inheritance and EcuFlash "
            "sibling <include> files (address, elements, checksummodule, scaling), "
            "identifies a ROM binary by internalidaddress/internalidstring, and "
            "emits TunerPro 1.60 .xdf. Unsupported storage types and flipx/flipy "
            "tables are skipped and listed transparently."
        ),
        "caveat": (
            "Clean-room definition conversion only; does not bundle any RomRaider "
            "or EcuFlash XML files, compute ECU checksums, or open a ROM binary "
            "for writing. <include> lookups are confined to regular sibling .xml "
            "files in the same directory. Verify every converted table before use."
        ),
    },
    {
        "id": "asam-a2l",
        "group": "utility",
        "kind": "definition-converter",
        "make": "Multi-brand",
        "makes": [],
        "label": "ASAM MCD-2 MC (.a2l) inspector & XDF converter",
        "format": "ASAP2 / ASAM MCD-2 MC .a2l <-> TunerPro 1.60 .xdf",
        "checksum_family": None,
        "checksum_status": "not-applicable",
        "xdf_export": True,
        "supports_install_xdf": True,
        "supports_a2l_opts": True,
        "supports_image_path": True,
        "editable": False,
        "actions": ["inspect", "export-xdf", "from-xdf"],
        "item_param": None,
        "extensions": [".a2l"],
        "api": "POST /api/tools/asam-a2l",
        "cli": "python -m guzzionboard asam-a2l",
        "doc": "docs/OFFLINE_TOOLKIT.md",
        "flash_supported": False,
        "hardware_tested": False,
        "scope_summary": (
            "Clean-room stdlib parser for VALUE, VAL_BLK, CURVE, and MAP "
            "CHARACTERISTICs with IDENTICAL, LINEAR, and linear RAT_FUNC "
            "COMPU_METHODs, COM_AXIS (AXIS_PTS_REF), FIX_AXIS, and fixed-length "
            "STD_AXIS layouts, GROUP categories, and optional base_offset rebase "
            "(Bosch, Marelli, Continental, Keihin, Delphi A2L files)."
        ),
        "caveat": (
            "Clean-room conversion only; no A2L files are bundled. Dynamic inline "
            "NO_AXIS_PTS layouts, quadratic RAT_FUNC, FORM, 3D+ cuboids, 64-bit "
            "integers, ASCII, and CURVE_AXIS/RES_AXIS are skipped and listed in "
            "skipped_items rather than approximated."
        ),
    },
    {
        "id": "hex-image",
        "group": "utility",
        "kind": "format-converter",
        "make": "Multi-brand",
        "makes": [],
        "label": "Intel HEX & Motorola S-Record <-> flat .bin converter",
        "format": "ASCII Intel HEX (.hex/.ihex) & Motorola S-Record (.s19/.s28/.s37/.mot/.srec) <-> .bin",
        "checksum_family": None,
        "checksum_status": "per-record-checksum",
        "xdf_export": False,
        "supports_hex_opts": True,
        "editable": False,
        "actions": ["inspect", "to-bin", "from-bin", "diff", "slice", "merge"],
        "item_param": None,
        "extensions": [".hex", ".ihex", ".s19", ".s28", ".s37", ".srec", ".mot", ".bin"],
        "api": "POST /api/tools/hex-image",
        "cli": "python -m guzzionboard hex-image",
        "doc": "docs/OFFLINE_TOOLKIT.md",
        "flash_supported": False,
        "hardware_tested": False,
        "scope_summary": (
            "Verifies every record checksum, maps contiguous segments, converts "
            "bench-flasher dumps (Renesas FDT/RFP, Piasini, KTAG, Flash Magic) "
            "to flat .bin with fill byte & window bounds, exports .bin back to "
            "I32HEX or S19/S28/S37, and diffs .hex/.srec/.bin by address."
        ),
        "caveat": (
            "Distinct from obfuscated binary TuneECU .hex containers (handled by "
            "triumph-hex, ktm-hex, sagem-hex, walbro-hex). Overlapping records "
            "are refused; outputs are bounded to 16 MiB."
        ),
    },
    {
        "id": "denso-draft",
        "group": "utility",
        "kind": "definition-converter",
        "make": "Multi-brand",
        "makes": ["Kawasaki", "Suzuki", "Yamaha"],
        "label": "Denso descriptor scanner (SuperH/M32R & RH850 inline) & draft XDF",
        "format": "Denso BE lookup table or LE inline RH850 descriptors (.bin) -> draft .xdf",
        "checksum_family": None,
        "checksum_status": "not-applicable",
        "xdf_export": True,
        "supports_install_xdf": True,
        "supports_denso_opts": True,
        "editable": False,
        "actions": ["scan", "scan-inline", "compare", "sites", "export-xdf"],
        "item_param": None,
        "extensions": [".bin"],
        "api": "POST /api/tools/denso-draft",
        "cli": "python -m guzzionboard denso-draft",
        "doc": "docs/OFFLINE_TOOLKIT.md",
        "flash_supported": False,
        "hardware_tested": False,
        "scope_summary": (
            "Locates the Denso SuperH/M32R (approx. 2000-2010) descriptor lookup "
            "table in a user-supplied dump, diffs stock vs edited dumps against "
            "declared table spans, and emits an unreviewed shape-and-address-only "
            "draft TunerPro 1.60 .xdf (authored-not-reviewed)."
        ),
        "caveat": (
            "Never invents map names, scaling, fitment, or checksums. `scan` "
            "covers big-endian SuperH/M32R contiguous lookup tables; `scan-inline` "
            "covers interleaved little-endian Renesas RH850 descriptors. Does not "
            "apply to 16-bit 68HC916 ECUs."
        ),
    },
    {
        "id": "winols-csv",
        "group": "utility",
        "kind": "definition-converter",
        "make": "Multi-brand",
        "makes": ["Multi-brand"],
        "label": "WinOLS map-list CSV ↔ TunerPro XDF",
        "format": "WinOLS semicolon map-list CSV (.csv) ↔ TunerPro 1.60 .xdf",
        "checksum_family": None,
        "checksum_status": "not-applicable",
        "xdf_export": True,
        "supports_install_xdf": True,
        "supports_winols_opts": True,
        "editable": False,
        "actions": ["inspect", "to-xdf", "from-xdf"],
        "item_param": None,
        "extensions": [".csv", ".xdf"],
        "api": "POST /api/tools/winols-csv",
        "cli": "python -m guzzionboard winols-csv",
        "doc": "docs/OFFLINE_TOOLKIT.md",
        "flash_supported": False,
        "hardware_tested": False,
        "scope_summary": (
            "Inspects WinOLS semicolon-delimited map-list CSVs (Name;IdName;FolderName;...), "
            "converts linear tables and constants to draft TunerPro 1.60 .xdf (with optional "
            "install into user xdfs/), and exports local .xdf definitions back to WinOLS CSV."
        ),
        "caveat": (
            "Rows with bReciprocal=1, non-zero SkipBytes/LineSkipBytes, eBits, unknown DataOrg, "
            "or backwards/additive/subtractive axes are skipped explicitly rather than guessed. "
            "No checksum plugin or ECU fitment is inferred."
        ),
    },
    {
        "id": "xdf-tools",
        "group": "utility",
        "kind": "definition-utility",
        "make": "Multi-brand",
        "makes": ["Multi-brand"],
        "label": "XDF audit, decrypt, diff, relocator & SUM1.0",
        "format": "TunerPro .xdf audit / decrypt / structural diff / byte-exact relocate / SUM1.0",
        "checksum_family": None,
        "checksum_status": "verify-only",
        "xdf_export": True,
        "supports_install_xdf": True,
        "supports_xdf_tools_opts": True,
        "editable": False,
        "actions": ["audit", "decrypt-inspect", "decrypt", "diff", "merge", "diff-images", "relocate", "verify-sum10", "verify-checksums", "repair-checksums", "export-values"],
        "item_param": None,
        "extensions": [".xdf", ".bin"],
        "api": "POST /api/tools/xdf-tools",
        "cli": "python -m guzzionboard xdf-tools",
        "doc": "docs/OFFLINE_TOOLKIT.md",
        "flash_supported": False,
        "hardware_tested": False,
        "scope_summary": (
            "Audits any local .xdf (optionally against a .bin image), checks or decrypts encrypted "
            ".xdf files (built-in public seed or caller password), structurally diffs two .xdf "
            "definitions, relocates unique byte-exact table payloads across ROM revisions into an "
            "unreviewed draft .xdf, and verifies TunerPro SUM1.0 / TWOSCOMP1.0 / ONESCOMP1.0 ranges."
        ),
        "caveat": (
            "Relocation requires exact, unique byte matches above the min-bytes and distinct-byte "
            "floors; ambiguous or uniform tables are never auto-picked. SUM1.0 verification matches "
            "TPChecksumPlugin.dll semantics (stored word is NOT excluded from the summed range)."
        ),
    },
    {
        "id": "bin-patch",
        "group": "utility",
        "kind": "binary-utility",
        "make": "Multi-brand",
        "makes": ["Multi-brand"],
        "label": "Binary patch (gob-json, IPS/IPS32, BPS, XDFPATCH)",
        "format": "SHA-256-pinned .gobpatch.json (reversible) / .ips / .ips32 / CRC-32 .bps / TunerPro <XDFPATCH> .xdf",
        "checksum_family": None,
        "checksum_status": "not-applicable",
        "xdf_export": False,
        "supports_bin_patch_opts": True,
        "editable": False,
        "actions": ["create", "inspect", "preview-apply", "apply"],
        "item_param": None,
        "extensions": [".gobpatch.json", ".ips", ".ips32", ".bps", ".xdf", ".bin"],
        "api": "POST /api/tools/bin-patch",
        "cli": "python -m guzzionboard bin-patch",
        "doc": "docs/OFFLINE_TOOLKIT.md",
        "flash_supported": False,
        "hardware_tested": False,
        "scope_summary": (
            "Creates, inspects, previews, and applies binary delta patches so calibration edits "
            "can be shared without redistributing OEM firmware. Default gob-json pins source and "
            "target SHA-256 and supports reverse=true; IPS and IPS32 are also supported."
        ),
        "caveat": (
            "Apply requires exact confirmation phrase 'APPLY RESEARCH BINARY PATCH' and matching "
            "preview SHA-256 digests, writes a new copy, and performs NO ECU checksum repair. "
            "IPS/IPS32 carry no pre-image hashes and cannot be reversed."
        ),
    },
)


def _enrich_editor(entry: dict[str, Any], group: str) -> dict[str, Any]:
    eid = str(entry["id"])
    enriched = dict(entry)
    enriched["group"] = group
    if eid in _EDITOR_UI_META:
        enriched.update(_EDITOR_UI_META[eid])
    elif group == "oem":
        is_hex = eid.endswith("-hex")
        enriched.update({
            "actions": ["verify", "inspect", "preview", "build", "export-xdf"],
            "item_param": "map",
            "supports_all_maps": eid in _ALL_MAPS_IDS,
            "supports_checksum_repair": True,
            "extensions": [".hex"] if is_hex else [".bin"],
            "confirm_build": _STD_CONFIRM.get(eid, ""),
            "edit_hint": (
                '[{"kind": "table", "name": "F1", "row": 0, "col": 0, "raw": 512}]'
                if is_hex
                else '[{"kind": "cell", "map": "fuel_main", "row": 0, "col": 0, "raw": 1000}]'
            ),
            "edit_schema": (
                {"cell": "tuneecu_table", "scalar": "kind_scalar_raw"}
                if is_hex
                else {"cell": "kind_cell_map_raw", "scalar": "kind_scalar_raw"}
            ),
        })
    enriched.setdefault("editable", group in ("oem", "aftermarket"))
    return enriched


def editor_catalog() -> dict[str, Any]:
    """Return the unified catalog of offline OEM, aftermarket, and utility tools."""
    from .tune_readiness import readiness_report

    rep = readiness_report()
    oem = [_enrich_editor(e, "oem") for e in rep.get("container_editors", [])]
    aftermarket = [_enrich_editor(e, "aftermarket") for e in rep.get("aftermarket_editors", [])]
    utilities = [dict(e) for e in UTILITY_EDITORS]
    editors = oem + aftermarket + utilities
    return {
        "schema": "guzzionboard.offline-editors/v1",
        "counts": {
            "total": len(editors),
            "oem": len(oem),
            "aftermarket": len(aftermarket),
            "utility": len(utilities),
            "oem_editable_map_ids": sum(int(e.get("editable_map_ids") or 0) for e in oem),
        },
        "editors": editors,
    }


def _try_verify(
    matches: list[dict[str, Any]],
    editor_id: str,
    api: str,
    fn: Any,
    *args: Any,
    confidence: str = "verified",
    reason: str = "",
) -> None:
    try:
        res = fn(*args)
    except Exception:
        return
    if res is None:
        return
    if not isinstance(res, dict) and callable(getattr(res, "as_dict", None)):
        res = res.as_dict()
    ok: bool
    summary: dict[str, Any] = {}
    if isinstance(res, dict):
        nested = res.get("verification") if isinstance(res.get("verification"), dict) else None
        cs_box = res.get("checksums") if isinstance(res.get("checksums"), dict) else None
        if nested is not None:
            ok = bool(nested.get("ok") or nested.get("layout_ok") or nested.get("structure_ok") or nested.get("profile"))
            summary = {k: nested[k] for k in ("ok", "ecu_id", "sw_id", "map_number", "profile_id", "cal_id") if k in nested and not isinstance(nested[k], (dict, list))}
        elif cs_box is not None:
            ok = bool(cs_box.get("ok") or cs_box.get("hdr_type") is not None or cs_box.get("map_number"))
            summary = {k: cs_box[k] for k in ("ok", "map_number", "hdr_type", "ident", "typ_t") if k in cs_box and not isinstance(cs_box[k], (dict, list))}
        else:
            ok = bool(res.get("ok") or res.get("structure_ok") or res.get("layout_ok") or res.get("profile_id") or res.get("ecu_id") or res.get("sw_id"))
            summary = {k: res[k] for k in ("ok", "cal_id", "ecu_id", "sw_id", "profile_id", "format", "firmware", "kind", "map_number") if k in res and not isinstance(res[k], (dict, list))}
    else:
        ok = bool(getattr(res, "ok", False) or getattr(res, "layout_ok", False) or getattr(res, "profile", None) is not None)
        for attr in ("ecu_id", "sw_id", "map_number", "profile_id", "cal_id", "ok"):
            val = getattr(res, attr, None)
            if val is not None and not isinstance(val, (dict, list)):
                summary[attr] = val
    if not ok:
        return
    matches.append({
        "id": editor_id,
        "api": api,
        "confidence": confidence,
        "reason": reason or f"Matched {editor_id} verifier.",
        "summary": summary,
    })


_VOTOL_LINE_RE = re.compile(rb"^(?:\s*-\d{1,3}\s*|\s*\d{1,3}\s*)$")


def detect_offline_editor(path: str) -> dict[str, Any]:
    """Identify which offline editor(s) recognise a local file (read-only)."""
    abs_path = _require_abs_path(path)
    p = Path(abs_path)
    ext = p.suffix.lower()
    raw = _read_bounded_xml(p) if ext in (".xml", ".msq", ".emub", ".emub3", ".emubt", ".maxxecu-save", ".dcf", ".ini", ".a2l", ".ihex", ".s19", ".s28", ".s37", ".srec", ".mot") else _read_stable(p)
    size = len(raw)
    sha256 = hashlib.sha256(raw).hexdigest()
    matches: list[dict[str, Any]] = []
    head = raw[:4096]
    head_l = head.lstrip()

    # 0. ASCII Intel HEX, Motorola S-Record, and ASAM MCD-2 MC (.a2l)
    if b"\x00" not in head[:256]:
        from . import hex_image as hi
        ascii_fmt = hi.detect_ascii_format(head)
        if ascii_fmt is not None or ext in (".ihex", ".s19", ".s28", ".s37", ".srec", ".mot"):
            try:
                hi_parsed = hi.parse_hex_or_srec(hi._read_bounded_text(p) if size >= 8 * 1024 * 1024 else raw)
                matches.append({
                    "id": "hex-image",
                    "api": "POST /api/tools/hex-image",
                    "confidence": "verified",
                    "reason": f"{hi_parsed.fmt} ({hi_parsed.record_count} records, {len(hi_parsed.segments)} segment(s)).",
                    "summary": {"format": hi_parsed.fmt, "payload_bytes": hi_parsed.total_payload_bytes},
                })
            except Exception:
                pass
        if ext == ".a2l" or b"/begin PROJECT" in head or b"/begin MODULE" in head or b"ASAP2_VERSION" in head:
            from . import asam_a2l as a2l
            try:
                ap = a2l.parse_a2l(raw)
                matches.append({
                    "id": "asam-a2l",
                    "api": "POST /api/tools/asam-a2l",
                    "confidence": "verified",
                    "reason": f"ASAM MCD-2 MC (.a2l): {len(ap.characteristics)} characteristics.",
                    "summary": {"characteristics": len(ap.characteristics), "project": ap.project_name},
                })
            except Exception:
                pass

        if ext == ".csv" or b"Name;IdName;FolderName" in head:
            from . import winols_csv as wc
            if wc.is_winols_csv(raw):
                try:
                    wp = wc.parse_winols_csv(raw)
                    matches.append({
                        "id": "winols-csv",
                        "api": "POST /api/tools/winols-csv",
                        "confidence": "verified",
                        "reason": f"WinOLS map-list CSV ({len(wp.entries)} entries, {len(wp.folders)} folders).",
                        "summary": {"entries": len(wp.entries), "folders": len(wp.folders)},
                    })
                except Exception:
                    pass
    from . import bin_patch as bp
    pfmt = bp.detect_patch_format(raw)
    if pfmt is not None:
        try:
            pp = bp.parse_patch(raw, allow_multi_inspect=True)
            reason = (
                f"Binary patch ({pfmt.upper()}, {len(pp.available_patches)} <XDFPATCH> blocks)."
                if len(pp.available_patches) > 1
                else f"Binary patch ({pfmt.upper()}, {len(pp.hunks)} hunk(s))."
            )
            matches.append({
                "id": "bin-patch",
                "api": "POST /api/tools/bin-patch",
                "confidence": "verified",
                "reason": reason,
                "summary": {
                    "format": pfmt,
                    "hunks": len(pp.hunks),
                    "patch_count": len(pp.available_patches) or 1,
                    "reversible": pfmt == "gob-json" or (pfmt == "xdf-patch" and bool(pp.hunks) and all(h.before is not None for h in pp.hunks)),
                },
            })
        except Exception:
            pass
    if ext == ".xdf":
        from . import xdf_decrypt as xd
        enc = xd.is_encrypted(raw)
        if enc or xd.is_plain_xdf(raw):
            matches.append({
                "id": "xdf-tools",
                "api": "POST /api/tools/xdf-tools",
                "confidence": "verified",
                "reason": "Encrypted TunerPro .xdf (audit/decrypt/diff/relocate)." if enc else "Plain TunerPro .xdf (audit/diff/relocate/WinOLS CSV export).",
                "summary": {"encrypted": enc},
            })

    # 1. XML / text / INI formats
    if head_l.startswith((b"<", b"\xef\xbb\xbf<", b"\xff\xfe<\x00", b"\xfe\xff\x00<")) or ext in (".xml", ".msq", ".emub", ".emub3", ".emubt", ".maxxecu-save"):
        sample = head
        if head.startswith((b"\xff\xfe", b"\xfe\xff")):
            try:
                sample = raw[:8192].decode("utf-16").encode("utf-8", errors="ignore")
            except UnicodeDecodeError:
                sample = head
        low = sample.lower()
        if b"<msq" in low or ext == ".msq":
            from . import tunerstudio_msq as tm
            _try_verify(matches, "tunerstudio-msq", "POST /api/tools/tunerstudio-msq", tm.verify_msq, raw, reason="TunerStudio <msq> XML.")
        if b"<mcconfiguration" in low or b"<appconfiguration" in low:
            from . import vesc_xml as vx
            _try_verify(matches, "vesc-xml", "POST /api/tools/vesc-xml", vx.verify_vesc_xml, raw, reason="VESC Tool XML configuration.")
        if b"<maxxecu" in low or b"<ecusettings" in low or ext == ".maxxecu-save":
            from . import maxxecu_save as mx
            _try_verify(matches, "maxxecu-save", "POST /api/tools/maxxecu-save", mx.verify_maxxecu_save, raw, reason="MaxxECU MTune XML save.")
        if b"<project" in low or b"<variables" in low or ext in (".emub", ".emub3", ".emubt"):
            from . import emublack_xml as emu
            _try_verify(matches, "emublack-xml", "POST /api/tools/emublack-xml", emu.verify_emublack_xml, raw, reason="ECUMaster EMU / EMU Black XML.")
        if b"<roms" in low or b"<rom " in low or b"<rom>" in low:
            from . import romraider_xml as rr
            try:
                defs = rr.parse_romraider_xml(raw)
                matches.append({
                    "id": "romraider-xml",
                    "api": "POST /api/tools/romraider-xml",
                    "confidence": "verified",
                    "reason": f"RomRaider ECU XML ({len(defs.roms)} ROM entry/entries).",
                    "summary": {"rom_count": len(defs.roms)},
                })
            except Exception:
                pass
        if ext in (".amx", ".asx") or b"aracer" in low or b"<map" in low:
            matches.append({
                "id": "aracer-amx",
                "api": "POST /api/tools/aracer-amx",
                "confidence": "hint",
                "reason": "Possible aRacer .amx/.asx file (encrypted files require user-supplied keys).",
                "summary": {},
            })

    if ext == ".dcf" or (b"[fileinfo]" in head.lower() and b"[deviceinfo]" in head.lower()):
        from . import canopen_dcf as dcf
        _try_verify(matches, "canopen-dcf", "POST /api/tools/canopen-dcf", dcf.verify_dcf, raw, reason="CANopen CiA 306 .dcf.")

    if ext == ".ini" or (size <= 2048 and len(raw.splitlines()) == 119 and _VOTOL_LINE_RE.match(raw.splitlines()[0])):
        from . import votol_ini as vi
        _try_verify(matches, "votol-ini", "POST /api/tools/votol-ini", vi.verify_ini, raw, reason="VOTOL EM-series 119-line .ini.")

    if ext in (".amx", ".asx") and not any(m["id"] == "aracer-amx" for m in matches):
        matches.append({
            "id": "aracer-amx",
            "api": "POST /api/tools/aracer-amx",
            "confidence": "hint",
            "reason": "aRacer file extension (.amx/.asx); supply key1/key2 if encrypted.",
            "summary": {},
        })

    # 2. Exact small binary formats
    if size == 516:
        from . import bazzaz_zfm as bz
        _try_verify(matches, "bazzaz-zfm", "POST /api/tools/bazzaz-zfm", bz.verify_zfm, raw, reason="Bazzaz Z-Fi 516-byte .zfm1 fuel map.")
    if size == 696:
        from . import fardriver_heb as fd
        _try_verify(matches, "fardriver-heb", "POST /api/tools/fardriver-heb", fd.verify_heb, raw, reason="FarDriver 696-byte .heb backup.")
    if size == 0x6C00:
        from . import yamaha_rl78 as rl78
        _try_verify(matches, "yamaha-rl78", "POST /api/tools/yamaha-rl78", rl78.verify_slice, raw, reason="Yamaha RL78/F13 27,648-byte slice (read-only).")

    # 3. TuneECU .hex containers (hdr[0] = 97 KTM, 100/102 Sagem, 103 Triumph, 104 Walbro)
    if ext == ".hex" or (size >= 32 and b"nfo" in raw[:512]):
        from . import ktm_keihin, sagem_tuneecu, triumph_keihin_tune, walbro_tuneecu
        _try_verify(matches, "triumph-keihin-hex", "POST /api/tools/triumph-hex", triumph_keihin_tune.verify_triumph_hex, abs_path, reason="Triumph Keihin TuneECU .hex.")
        _try_verify(matches, "ktm-keihin-hex", "POST /api/tools/ktm-hex", ktm_keihin.verify_checksums, raw, reason="KTM Keihin TuneECU .hex.")
        _try_verify(matches, "sagem-tuneecu-hex", "POST /api/tools/sagem-hex", sagem_tuneecu.verify_checksums, raw, reason="Sagem MC1000/MC2000 TuneECU .hex.")
        _try_verify(matches, "walbro-tuneecu-hex", "POST /api/tools/walbro-hex", walbro_tuneecu.verify_checksums, raw, reason="Walbro ECUA-1 TuneECU .hex.")

    # 4. Size-bucketed OEM flat flash / Centurion .ori
    if size in (0xC000, 0x10000, 0x18000):
        from . import honda_keihin_m16c
        _try_verify(matches, "honda-keihin-m16c", "POST /api/tools/honda-keihin-m16c", honda_keihin_m16c.verify_image, raw, reason="Honda Keihin M16C/R8C flash.")
    if size == 0xE000:
        from . import honda_keihin_h8c
        _try_verify(matches, "honda-keihin-h8c", "POST /api/tools/honda-keihin-h8c", honda_keihin_h8c.verify_image, raw, reason="Honda Keihin H8/300H 56 KiB flash.")
    if size == 0x40000:
        from . import (
            delphi_mt05,
            honda_keihin_cb500,
            honda_keihin_cb650,
            honda_keihin_cbr600rr,
            honda_keihin_k61,
            honda_keihin_men,
            honda_keihin_mfn,
            honda_keihin_mgj,
            honda_keihin_mgm,
            honda_keihin_sc57,
            honda_keihin_sc59,
            honda_shindengen,
            m3c_tpi,
            suzuki_denso_sh,
        )
        for eid, slug, mod, label in (
            ("continental-m3c-tpi", "m3c-tpi", m3c_tpi, "Continental M3C TPI"),
            ("delphi-mt05-2", "delphi-mt05", delphi_mt05, "Delphi MT05.2"),
            ("suzuki-denso-sh", "suzuki-denso-sh", suzuki_denso_sh, "Suzuki Denso SH7052/SH7055"),
            ("honda-shindengen", "honda-shindengen", honda_shindengen, "Honda Shindengen"),
            ("honda-keihin-sc59", "honda-keihin-sc59", honda_keihin_sc59, "Honda Keihin SC59"),
            ("honda-keihin-sc57", "honda-keihin-sc57", honda_keihin_sc57, "Honda Keihin SC57"),
            ("honda-keihin-cbr600rr", "honda-keihin-cbr600rr", honda_keihin_cbr600rr, "Honda Keihin CBR600RR"),
            ("honda-keihin-cb650", "honda-keihin-cb650", honda_keihin_cb650, "Honda Keihin CB650"),
            ("honda-keihin-cb500", "honda-keihin-cb500", honda_keihin_cb500, "Honda Keihin CB500"),
            ("honda-keihin-mfn", "honda-keihin-mfn", honda_keihin_mfn, "Honda Keihin CB1000R MFN"),
            ("honda-keihin-mgm", "honda-keihin-mgm", honda_keihin_mgm, "Honda Keihin CB600F MGM"),
            ("honda-keihin-mgj", "honda-keihin-mgj", honda_keihin_mgj, "Honda Keihin CBF1000F MGJ"),
            ("honda-keihin-men", "honda-keihin-men", honda_keihin_men, "Honda Keihin CRF450R MEN"),
            ("honda-keihin-k61", "honda-keihin-k61", honda_keihin_k61, "Honda Keihin BeAT POP K61"),
        ):
            _try_verify(matches, eid, f"POST /api/tools/{slug}", mod.verify_image, raw, reason=f"{label} 256 KiB flash.")
    if size == 0x60000:
        from . import honda_shindengen
        _try_verify(matches, "honda-shindengen", "POST /api/tools/honda-shindengen", honda_shindengen.verify_image, raw, reason="Honda Shindengen 384 KiB flash.")
    if size == 0x80000:
        from . import honda_keihin_cb650, honda_keihin_mjm, honda_keihin_mkh
        for eid, slug, mod, label in (
            ("honda-keihin-cb650", "honda-keihin-cb650", honda_keihin_cb650, "Honda Keihin CB650"),
            ("honda-keihin-mkh", "honda-keihin-mkh", honda_keihin_mkh, "Honda Keihin X-ADV 750 MKH"),
            ("honda-keihin-mjm", "honda-keihin-mjm", honda_keihin_mjm, "Honda Keihin VFR800F MJM"),
        ):
            _try_verify(matches, eid, f"POST /api/tools/{slug}", mod.verify_image, raw, reason=f"{label} 512 KiB flash.")
    if size == 0x100000:
        from . import (
            honda_keihin_k64,
            honda_keihin_mge,
            honda_keihin_mkf,
            suzuki_denso,
            yamaha_denso_rh850,
        )
        for eid, slug, mod, label in (
            ("suzuki-denso-m32r", "suzuki-denso", suzuki_denso, "Suzuki Denso M32R"),
            ("yamaha-denso-rh850", "yamaha-denso-rh850", yamaha_denso_rh850, "Yamaha Denso RH850"),
            ("honda-keihin-k64", "honda-keihin-k64", honda_keihin_k64, "Honda Keihin CBR250RR K64"),
            ("honda-keihin-mkf", "honda-keihin-mkf", honda_keihin_mkf, "Honda Keihin CBR1000RR MKF"),
            ("honda-keihin-mge", "honda-keihin-mge", honda_keihin_mge, "Honda Keihin VFR1200F MGE"),
        ):
            _try_verify(matches, eid, f"POST /api/tools/{slug}", mod.verify_image, raw, reason=f"{label} 1 MiB flash.")
    if size == 0x200000:
        from . import suzuki_denso_rh850
        _try_verify(matches, "suzuki-denso-rh850", "POST /api/tools/suzuki-denso-rh850", suzuki_denso_rh850.verify_image, raw, reason="Suzuki Denso RH850 2 MiB flash.")
    if ext == ".ori" or size in (0x80000, 0x100000, 0x200000) or (size >= 0x40000 and ext == ".bin"):
        from . import harley_delphi
        if hasattr(harley_delphi, "verify_image"):
            _try_verify(matches, "harley-delphi", "POST /api/tools/harley-delphi", harley_delphi.verify_image, raw, reason="Harley-Davidson Delphi image / Centurion .ori.")

    # 5. Generic Denso SuperH/M32R descriptor-table hint when no exact OEM verifier matched
    if not matches and size in (0x40000, 0x80000, 0x100000, 0x200000) and ext == ".bin":
        from . import denso_lookup
        try:
            pos = denso_lookup.find_lookup_table(raw)
            matches.append({
                "id": "denso-draft",
                "api": "POST /api/tools/denso-draft",
                "confidence": "hint",
                "reason": f"Candidate Denso SuperH/M32R descriptor table at 0x{pos:X} (unidentified, draft XDF only).",
                "summary": {"lookup_table_offset": f"0x{pos:X}"},
            })
        except Exception:
            pass

    return {
        "writes_file": False,
        "path": abs_path,
        "bytes": size,
        "sha256": sha256,
        "matches": matches,
    }
