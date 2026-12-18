"""Console entry point: ``guzzionboard`` and ``python -m guzzionboard``.

    guzzionboard [--host H] [--port N] [--no-record]

Only the standard library is needed for simulator mode. Hardware transports
need the optional extras (``pip install -e '.[hardware]'``). The server binds
locally by default: this is a tool for one laptop and one motorcycle.
"""
from __future__ import annotations

import argparse
import sys


def build_parser() -> argparse.ArgumentParser:
    from . import __version__

    parser = argparse.ArgumentParser(
        prog="guzzionboard",
        description=(
            "GuzziOnBoard - a multi-brand motorcycle diagnostics, calibration "
            "research and workshop workstation. Coverage varies by ECU and operation."
        ),
        epilog=(
            "quick start:\n"
            "  guzzionboard                 start the workstation (simulator mode needs no hardware)\n"
            "  guzzionboard --port 8080     same, on another port\n"
            "  guzzionboard --desktop       same, in a native window (pywebview)\n"
            "  guzzionboard --selftest      check this installation and exit\n"
            "\n"
            "then open http://127.0.0.1:8000, pick a motorcycle in the Garage\n"
            "and connect. For a real bike:\n"
            "  pip install -e '.[hardware]'   pyserial (K-Line) + python-can (CAN)\n"
            "\n"
            "runs the tests with:  pip install -e '.[dev]' && pytest"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--host", default="127.0.0.1",
        help="bind address (default: 127.0.0.1 - keep it local)",
    )
    parser.add_argument(
        "--port", type=int, default=8000,
        help="port to listen on (default: 8000)",
    )
    parser.add_argument(
        "--no-record", action="store_true",
        help="do not write session logs to ~/.guzzionboard/sessions",
    )
    parser.add_argument(
        "--token",
        default=None,
        help=(
            "session token for /api/ requests; required automatically (and "
            "generated) when --host is not a loopback address, so a workshop "
            "LAN never exposes an anonymous API"
        ),
    )
    parser.add_argument(
        "--desktop", action="store_true",
        help="open the workstation in a native desktop window instead of a browser "
             "(see guzzionboard-desktop for window options)",
    )
    parser.add_argument(
        "--selftest", action="store_true",
        help="check this installation (catalog, UI, API, worker) and exit",
    )
    parser.add_argument(
        "--version", action="version",
        version=f"%(prog)s {__version__}",
    )
    commands = parser.add_subparsers(dest="command")
    inspect = commands.add_parser("inspect-ecu-tune", help="read-only PowerTRONIC V4 .cdat inspection")
    inspect.add_argument("path", help="absolute local calibration path")
    inspect.add_argument("--component-id")
    inspect.add_argument("--json", action="store_true", help="emit JSON (also the default)")

    th = commands.add_parser(
        "triumph-hex",
        help="offline Triumph Keihin TuneECU .hex inspect, verify, build, or XDF export",
    )
    th_sub = th.add_subparsers(dest="triumph_action", required=True)

    th_inspect = th_sub.add_parser("inspect", help="read-only inspection of a TuneECU .hex file")
    th_inspect.add_argument("path", help="local .hex path")
    th_inspect.add_argument("--table", help="include full grid for one table (e.g. F1, I1, AFR)")
    th_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    th_verify = th_sub.add_parser("verify", help="verify 4-point checksums on a TuneECU .hex file")
    th_verify.add_argument("path", help="local .hex path")

    th_build = th_sub.add_parser(
        "build",
        help="apply JSON calibration edits and write a checksum-updated offline copy",
    )
    th_build.add_argument("path", help="source local .hex path")
    th_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    th_build.add_argument("--out", help="destination .hex path (omit to preview without writing)")
    th_build.add_argument("--manifest", help="optional destination JSON manifest path")
    th_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    th_build.add_argument(
        "--allow-source-derived-scalars",
        action="store_true",
        help="permit scalar edits on non-eAddr[25] rows without a bundled binary",
    )
    th_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    th_xdf = th_sub.add_parser(
        "export-xdf",
        help="export a 64 KiB calibration .bin and matching TunerPro 1.60 .xdf",
    )
    th_xdf.add_argument("path", help="source local .hex path")
    th_xdf.add_argument("--output-dir", required=True, help="directory for .xdf and .bin outputs")
    th_xdf.add_argument("--title", help="optional XDF definition title")
    th_xdf.add_argument("--force", action="store_true", help="overwrite existing .xdf/.bin files")

    m3 = commands.add_parser(
        "m3c-tpi",
        help="offline Continental M3C (250/300 TPI) inspect, verify, build, or XDF export",
    )
    m3_sub = m3.add_subparsers(dest="m3c_action", required=True)

    m3_inspect = m3_sub.add_parser("inspect", help="read-only inspection of a 256 KiB M3C .bin")
    m3_inspect.add_argument("path", help="local 256 KiB .bin path")
    m3_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    m3_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    m3_verify = m3_sub.add_parser("verify", help="run 4-layer gate and CRC-16/MODBUS verify")
    m3_verify.add_argument("path", help="local 256 KiB .bin path")

    m3_build = m3_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a CRC-16/MODBUS-repaired offline copy",
    )
    m3_build.add_argument("path", help="source local 256 KiB .bin path")
    m3_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    m3_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    m3_build.add_argument("--manifest", help="optional destination JSON manifest path")
    m3_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    m3_build.add_argument(
        "--limit-range",
        choices=("standard", "expert"),
        default="standard",
        help="two-stroke delta limit profile (default: standard)",
    )
    m3_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    m3_xdf = m3_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf for the 5 verified M3C TPI maps",
    )
    m3_xdf.add_argument("path", help="source local 256 KiB .bin path")
    m3_xdf.add_argument("--out", required=True, help="destination .xdf path")
    m3_xdf.add_argument("--title", help="optional XDF definition title")
    m3_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    sd = commands.add_parser(
        "suzuki-denso",
        help="offline Suzuki 1 MiB Denso M32R inspect, verify, build, or XDF export",
    )
    sd_sub = sd.add_subparsers(dest="suzuki_action", required=True)

    sd_inspect = sd_sub.add_parser("inspect", help="read-only inspection of a 1 MiB Suzuki .bin")
    sd_inspect.add_argument("path", help="local 1 MiB .bin path")
    sd_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    sd_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    sd_verify = sd_sub.add_parser("verify", help="verify ECU ID, descriptors, and 0x5AA5 checksum")
    sd_verify.add_argument("path", help="local 1 MiB .bin path")

    sd_build = sd_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a 0xFFFF8 checksum-updated offline copy",
    )
    sd_build.add_argument("path", help="source local 1 MiB .bin path")
    sd_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    sd_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    sd_build.add_argument("--manifest", help="optional destination JSON manifest path")
    sd_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    sd_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose 0xFFFF8 checksum is already stale",
    )
    sd_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    sd_xdf = sd_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from validated runtime Denso descriptors",
    )
    sd_xdf.add_argument("path", help="source local 1 MiB .bin path")
    sd_xdf.add_argument("--out", required=True, help="destination .xdf path")
    sd_xdf.add_argument("--title", help="optional XDF definition title")
    sd_xdf.add_argument(
        "--all-maps",
        action="store_true",
        help="include all unique descriptor maps instead of the compact Mode A / MS0 subset",
    )
    sd_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    sdsh = commands.add_parser(
        "suzuki-denso-sh",
        help="offline Suzuki 256 KiB Denso SH7052/SH7055 inspect, verify, build, or XDF export",
    )
    sdsh_sub = sdsh.add_subparsers(dest="suzuki_sh_action", required=True)

    sdsh_inspect = sdsh_sub.add_parser("inspect", help="read-only inspection of a 256 KiB Suzuki SH .bin")
    sdsh_inspect.add_argument("path", help="local 256 KiB .bin path")
    sdsh_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    sdsh_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    sdsh_verify = sdsh_sub.add_parser("verify", help="verify ECU ID, descriptors, and 0x5AA5 checksum")
    sdsh_verify.add_argument("path", help="local 256 KiB .bin path")

    sdsh_build = sdsh_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a 0x3FFF8 checksum-updated offline copy",
    )
    sdsh_build.add_argument("path", help="source local 256 KiB .bin path")
    sdsh_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    sdsh_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    sdsh_build.add_argument("--manifest", help="optional destination JSON manifest path")
    sdsh_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    sdsh_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose 0x3FFF8 checksum is already stale",
    )
    sdsh_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    sdsh_xdf = sdsh_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from validated runtime Denso descriptors",
    )
    sdsh_xdf.add_argument("path", help="source local 256 KiB .bin path")
    sdsh_xdf.add_argument("--out", required=True, help="destination .xdf path")
    sdsh_xdf.add_argument("--title", help="optional XDF definition title")
    sdsh_xdf.add_argument(
        "--all-maps",
        action="store_true",
        help="include all 49 Map A + Map B + dwell tables instead of the 25 compact subset",
    )
    sdsh_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    sdrh = commands.add_parser(
        "suzuki-denso-rh850",
        help="offline Suzuki 2 MiB Denso RH850 (R7F701201) inspect, verify, build, or XDF export",
    )
    sdrh_sub = sdrh.add_subparsers(dest="suzuki_rh850_action", required=True)

    sdrh_inspect = sdrh_sub.add_parser("inspect", help="read-only inspection of a 2 MiB Suzuki RH850 .bin")
    sdrh_inspect.add_argument("path", help="local 2 MiB .bin path")
    sdrh_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    sdrh_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    sdrh_verify = sdrh_sub.add_parser("verify", help="verify ECU ID, plaintext region, descriptors, and F1/F3 checksums")
    sdrh_verify.add_argument("path", help="local 2 MiB .bin path")

    sdrh_build = sdrh_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write an F1/F3 checksum-updated offline copy (CVN untouched)",
    )
    sdrh_build.add_argument("path", help="source local 2 MiB .bin path")
    sdrh_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    sdrh_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    sdrh_build.add_argument("--manifest", help="optional destination JSON manifest path")
    sdrh_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    sdrh_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a plaintext source file whose F1/F3 checksums are already stale",
    )
    sdrh_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    sdrh_xdf = sdrh_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from validated runtime RH850 inline LE descriptors",
    )
    sdrh_xdf.add_argument("path", help="source local 2 MiB .bin path")
    sdrh_xdf.add_argument("--out", required=True, help="destination .xdf path")
    sdrh_xdf.add_argument("--title", help="optional XDF definition title")
    sdrh_xdf.add_argument(
        "--all-maps",
        action="store_true",
        help="include all 43 active tables (incl. ETV PWR 2/3) instead of the 29 compact subset",
    )
    sdrh_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    ydrh = commands.add_parser(
        "yamaha-denso-rh850",
        help="offline Yamaha 1 MiB padded Denso RH850 (Aerox 155 BBP-H594A) inspect, verify, build, or XDF export",
    )
    ydrh_sub = ydrh.add_subparsers(dest="yamaha_rh850_action", required=True)

    ydrh_inspect = ydrh_sub.add_parser("inspect", help="read-only inspection of a 1 MiB Yamaha RH850 .bin")
    ydrh_inspect.add_argument("path", help="local 1 MiB .bin path")
    ydrh_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    ydrh_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    ydrh_verify = ydrh_sub.add_parser("verify", help="verify SW/HW ID, PBL zero-sum, boot stamps, 0xBFBFC sum32be, and map headers")
    ydrh_verify.add_argument("path", help="local 1 MiB .bin path")

    ydrh_build = ydrh_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a 0xBFBFC checksum-updated offline copy (PBL read-only)",
    )
    ydrh_build.add_argument("path", help="source local 1 MiB .bin path")
    ydrh_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    ydrh_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    ydrh_build.add_argument("--manifest", help="optional destination JSON manifest path")
    ydrh_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    ydrh_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose 0xBFBFC word is stale (PBL must still sum to 0)",
    )
    ydrh_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    ydrh_xdf = ydrh_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from validated runtime inline 3D headers",
    )
    ydrh_xdf.add_argument("path", help="source local 1 MiB .bin path")
    ydrh_xdf.add_argument("--out", required=True, help="destination .xdf path")
    ydrh_xdf.add_argument("--title", help="optional XDF definition title")
    ydrh_xdf.add_argument(
        "--all-maps",
        action="store_true",
        help="include all 10 candidate tables (incl. pressure_1/2) instead of the 8 core fuel/ignition tables",
    )
    ydrh_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    hs_cmd = commands.add_parser(
        "honda-shindengen",
        help="offline Honda Shindengen ACG V850/RH850 (256/384 KiB, 30400-*) inspect, verify, build, or XDF export",
    )
    hs_sub = hs_cmd.add_subparsers(dest="honda_shindengen_action", required=True)

    hs_inspect = hs_sub.add_parser("inspect", help="read-only inspection of a Honda Shindengen .bin")
    hs_inspect.add_argument("path", help="local 256 KiB / 384 KiB .bin path")
    hs_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    hs_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    hs_verify = hs_sub.add_parser("verify", help="verify envelope, 0x10004 bypass flag, sum32le==0, slot anchor, and map pointers")
    hs_verify.add_argument("path", help="local 256 KiB / 384 KiB .bin path")

    hs_build = hs_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a sum32le-repaired offline copy (bootloader read-only)",
    )
    hs_build.add_argument("path", help="source local 256 KiB / 384 KiB .bin path")
    hs_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    hs_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    hs_build.add_argument("--manifest", help="optional destination JSON manifest path")
    hs_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    hs_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose compensating LE32 slot is stale",
    )
    hs_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    hs_xdf = hs_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from firmware-referenced addresses",
    )
    hs_xdf.add_argument("path", help="source local 256 KiB / 384 KiB .bin path")
    hs_xdf.add_argument("--out", required=True, help="destination .xdf path")
    hs_xdf.add_argument("--title", help="optional XDF definition title")
    hs_xdf.add_argument(
        "--all-maps",
        action="store_true",
        help="include research-only trim_3d and aux_u16_3d tables in addition to core fuel/ignition/rev-limit tables",
    )
    hs_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    hk64_cmd = commands.add_parser(
        "honda-keihin-k64",
        help="offline Honda Keihin CBR250RR MC51 (1 MiB, 38770-K64-N01/N04/ND1) inspect, verify, build, or XDF export",
    )
    hk64_sub = hk64_cmd.add_subparsers(dest="honda_keihin_k64_action", required=True)

    hk64_inspect = hk64_sub.add_parser("inspect", help="read-only inspection of a Honda Keihin K64 1 MiB .bin")
    hk64_inspect.add_argument("path", help="local 1 MiB .bin path")
    hk64_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    hk64_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    hk64_verify = hk64_sub.add_parser(
        "verify",
        help="verify envelope, boot/app byte sums, bypass bit 7, SH-2A mov.l xrefs, and pointer tables",
    )
    hk64_verify.add_argument("path", help="local 1 MiB .bin path")

    hk64_build = hk64_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a honda_keihin-repaired offline copy (bootloader read-only)",
    )
    hk64_build.add_argument("path", help="source local 1 MiB .bin path")
    hk64_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    hk64_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    hk64_build.add_argument("--manifest", help="optional destination JSON manifest path")
    hk64_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    hk64_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose application checksum byte is stale",
    )
    hk64_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    hk64_xdf = hk64_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from SH-2A-verified addresses",
    )
    hk64_xdf.add_argument("path", help="source local 1 MiB .bin path")
    hk64_xdf.add_argument("--out", required=True, help="destination .xdf path")
    hk64_xdf.add_argument("--title", help="optional XDF definition title")
    hk64_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    hmkf_cmd = commands.add_parser(
        "honda-keihin-mkf",
        help="offline Honda Keihin CBR1000RR SC77 (1 MiB, 38770-MKF-D43/L13/TK2, MKFA-D72) inspect, verify, build, or XDF export",
    )
    hmkf_sub = hmkf_cmd.add_subparsers(dest="honda_keihin_mkf_action", required=True)

    hmkf_inspect = hmkf_sub.add_parser("inspect", help="read-only inspection of a Honda Keihin MKF 1 MiB .bin")
    hmkf_inspect.add_argument("path", help="local 1 MiB .bin path")
    hmkf_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    hmkf_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    hmkf_verify = hmkf_sub.add_parser(
        "verify",
        help="verify envelope, boot/app byte sums, bypass bit 7, ECMID, SH-2 mov.l xrefs, and pointer tables",
    )
    hmkf_verify.add_argument("path", help="local 1 MiB .bin path")

    hmkf_build = hmkf_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a honda_keihin-repaired offline copy (bootloader read-only)",
    )
    hmkf_build.add_argument("path", help="source local 1 MiB .bin path")
    hmkf_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    hmkf_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    hmkf_build.add_argument("--manifest", help="optional destination JSON manifest path")
    hmkf_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    hmkf_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose application checksum byte is stale",
    )
    hmkf_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    hmkf_xdf = hmkf_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from SH-2-verified addresses",
    )
    hmkf_xdf.add_argument("path", help="source local 1 MiB .bin path")
    hmkf_xdf.add_argument("--out", required=True, help="destination .xdf path")
    hmkf_xdf.add_argument("--title", help="optional XDF definition title")
    hmkf_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    hmge_cmd = commands.add_parser(
        "honda-keihin-mge",
        help="offline Honda Keihin VFR1200F SC63 (1 MiB, 38770-MGE-701/773/D41) inspect, verify, build, or XDF export",
    )
    hmge_sub = hmge_cmd.add_subparsers(dest="honda_keihin_mge_action", required=True)

    hmge_inspect = hmge_sub.add_parser("inspect", help="read-only inspection of a Honda Keihin MGE 1 MiB .bin")
    hmge_inspect.add_argument("path", help="local 1 MiB .bin path")
    hmge_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    hmge_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    hmge_verify = hmge_sub.add_parser(
        "verify",
        help="verify envelope, upper 0xFF half, boot/app sums, bypass bit 7, ECMID, SH-2 mov.l xrefs, and pointer tables",
    )
    hmge_verify.add_argument("path", help="local 1 MiB .bin path")

    hmge_build = hmge_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a honda_keihin-repaired offline copy (bootloader read-only)",
    )
    hmge_build.add_argument("path", help="source local 1 MiB .bin path")
    hmge_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    hmge_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    hmge_build.add_argument("--manifest", help="optional destination JSON manifest path")
    hmge_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    hmge_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose application checksum byte is stale",
    )
    hmge_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    hmge_xdf = hmge_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from SH-2-verified addresses",
    )
    hmge_xdf.add_argument("path", help="source local 1 MiB .bin path")
    hmge_xdf.add_argument("--out", required=True, help="destination .xdf path")
    hmge_xdf.add_argument("--title", help="optional XDF definition title")
    hmge_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    hsc59_cmd = commands.add_parser(
        "honda-keihin-sc59",
        help="offline Honda Keihin CBR1000RR SC59 (256 KiB M32R, 23 MFL/MGP IDs) inspect, verify, build, or XDF export",
    )
    hsc59_sub = hsc59_cmd.add_subparsers(dest="honda_keihin_sc59_action", required=True)

    hsc59_inspect = hsc59_sub.add_parser("inspect", help="read-only inspection of a Honda Keihin SC59 256 KiB .bin")
    hsc59_inspect.add_argument("path", help="local 256 KiB .bin path")
    hsc59_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    hsc59_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    hsc59_verify = hsc59_sub.add_parser(
        "verify",
        help="verify envelope, boot/app sums, bypass bit 7, (sw_id, ecm_id), M32R ld24 xrefs, and pointer tables",
    )
    hsc59_verify.add_argument("path", help="local 256 KiB .bin path")

    hsc59_build = hsc59_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a honda_keihin-repaired offline copy (bootloader read-only)",
    )
    hsc59_build.add_argument("path", help="source local 256 KiB .bin path")
    hsc59_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    hsc59_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    hsc59_build.add_argument("--manifest", help="optional destination JSON manifest path")
    hsc59_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    hsc59_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose application checksum byte is stale",
    )
    hsc59_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    hsc59_xdf = hsc59_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from M32R-verified addresses",
    )
    hsc59_xdf.add_argument("path", help="source local 256 KiB .bin path")
    hsc59_xdf.add_argument("--out", required=True, help="destination .xdf path")
    hsc59_xdf.add_argument("--title", help="optional XDF definition title")
    hsc59_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    hsc57_cmd = commands.add_parser(
        "honda-keihin-sc57",
        help="offline Honda Keihin CBR1000RR SC57 (256 KiB M32R, 9 MEL IDs) inspect, verify, build, or XDF export",
    )
    hsc57_sub = hsc57_cmd.add_subparsers(dest="honda_keihin_sc57_action", required=True)

    hsc57_inspect = hsc57_sub.add_parser("inspect", help="read-only inspection of a Honda Keihin SC57 256 KiB .bin")
    hsc57_inspect.add_argument("path", help="local 256 KiB .bin path")
    hsc57_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    hsc57_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    hsc57_verify = hsc57_sub.add_parser(
        "verify",
        help="verify envelope, boot/app sums, bypass bit 7, (sw_id, ecm_id), M32R ld24 xrefs, and pointer tables",
    )
    hsc57_verify.add_argument("path", help="local 256 KiB .bin path")

    hsc57_build = hsc57_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a honda_keihin-repaired offline copy (bootloader read-only)",
    )
    hsc57_build.add_argument("path", help="source local 256 KiB .bin path")
    hsc57_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    hsc57_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    hsc57_build.add_argument("--manifest", help="optional destination JSON manifest path")
    hsc57_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    hsc57_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose checksum byte is stale (bootloader read-only)",
    )
    hsc57_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    hsc57_xdf = hsc57_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from M32R-verified addresses",
    )
    hsc57_xdf.add_argument("path", help="source local 256 KiB .bin path")
    hsc57_xdf.add_argument("--out", required=True, help="destination .xdf path")
    hsc57_xdf.add_argument("--title", help="optional XDF definition title")
    hsc57_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    hcbr600_cmd = commands.add_parser(
        "honda-keihin-cbr600rr",
        help="offline Honda Keihin CBR600RR PC37/PC40 (256 KiB M32R, 8 MEE/MFJ/MJC IDs) inspect, verify, build, or XDF export",
    )
    hcbr600_sub = hcbr600_cmd.add_subparsers(dest="honda_keihin_cbr600rr_action", required=True)

    hcbr600_inspect = hcbr600_sub.add_parser(
        "inspect", help="read-only inspection of a Honda Keihin CBR600RR 256 KiB .bin"
    )
    hcbr600_inspect.add_argument("path", help="local 256 KiB .bin path")
    hcbr600_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    hcbr600_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    hcbr600_verify = hcbr600_sub.add_parser(
        "verify",
        help="verify envelope, boot/app sums, bypass bit 7, (sw_id, ecm_id), M32R ld24 xrefs, and pointer tables",
    )
    hcbr600_verify.add_argument("path", help="local 256 KiB .bin path")

    hcbr600_build = hcbr600_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a honda_keihin-repaired offline copy (bootloader read-only)",
    )
    hcbr600_build.add_argument("path", help="source local 256 KiB .bin path")
    hcbr600_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    hcbr600_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    hcbr600_build.add_argument("--manifest", help="optional destination JSON manifest path")
    hcbr600_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    hcbr600_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose checksum byte is stale (bootloader read-only)",
    )
    hcbr600_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    hcbr600_xdf = hcbr600_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from M32R-verified addresses",
    )
    hcbr600_xdf.add_argument("path", help="source local 256 KiB .bin path")
    hcbr600_xdf.add_argument("--out", required=True, help="destination .xdf path")
    hcbr600_xdf.add_argument("--title", help="optional XDF definition title")
    hcbr600_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    hcb650_cmd = commands.add_parser(
        "honda-keihin-cb650",
        help="offline Honda Keihin CB650/CBR650 (256/512 KiB MPC560x, 7 MJE/MKN IDs) inspect, verify, build, or XDF export",
    )
    hcb650_sub = hcb650_cmd.add_subparsers(dest="honda_keihin_cb650_action", required=True)

    hcb650_inspect = hcb650_sub.add_parser(
        "inspect", help="read-only inspection of a Honda Keihin CB650/CBR650 256/512 KiB .bin"
    )
    hcb650_inspect.add_argument("path", help="local 256/512 KiB .bin path")
    hcb650_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    hcb650_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    hcb650_verify = hcb650_sub.add_parser(
        "verify",
        help="verify envelope, boot/app sums, bypass flags, (size, sw_id, ecm_id), VLE code words, and pointer tables",
    )
    hcb650_verify.add_argument("path", help="local 256/512 KiB .bin path")

    hcb650_build = hcb650_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a honda_keihin-repaired offline copy (bootloader read-only)",
    )
    hcb650_build.add_argument("path", help="source local 256/512 KiB .bin path")
    hcb650_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    hcb650_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    hcb650_build.add_argument("--manifest", help="optional destination JSON manifest path")
    hcb650_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    hcb650_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose checksum byte is stale (bootloader read-only)",
    )
    hcb650_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    hcb650_xdf = hcb650_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from MPC560x VLE-verified addresses",
    )
    hcb650_xdf.add_argument("path", help="source local 256/512 KiB .bin path")
    hcb650_xdf.add_argument("--out", required=True, help="destination .xdf path")
    hcb650_xdf.add_argument("--title", help="optional XDF definition title")
    hcb650_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    hcb500_cmd = commands.add_parser(
        "honda-keihin-cb500",
        help="offline Honda Keihin CB500/CBR500 (256 KiB MPC560x, 9 MGZ/MJW IDs) inspect, verify, build, or XDF export",
    )
    hcb500_sub = hcb500_cmd.add_subparsers(dest="honda_keihin_cb500_action", required=True)

    hcb500_inspect = hcb500_sub.add_parser(
        "inspect", help="read-only inspection of a Honda Keihin CB500/CBR500 256 KiB .bin"
    )
    hcb500_inspect.add_argument("path", help="local 256 KiB .bin path")
    hcb500_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    hcb500_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    hcb500_verify = hcb500_sub.add_parser(
        "verify",
        help="verify envelope, boot/app sums, bypass flags, (sw_id, ecm_id), VLE code words, and pointer tables",
    )
    hcb500_verify.add_argument("path", help="local 256 KiB .bin path")

    hcb500_build = hcb500_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a honda_keihin-repaired offline copy (bootloader read-only)",
    )
    hcb500_build.add_argument("path", help="source local 256 KiB .bin path")
    hcb500_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    hcb500_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    hcb500_build.add_argument("--manifest", help="optional destination JSON manifest path")
    hcb500_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    hcb500_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose checksum byte is stale (bootloader read-only)",
    )
    hcb500_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    hcb500_xdf = hcb500_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from MPC560x VLE-verified addresses",
    )
    hcb500_xdf.add_argument("path", help="source local 256 KiB .bin path")
    hcb500_xdf.add_argument("--out", required=True, help="destination .xdf path")
    hcb500_xdf.add_argument("--title", help="optional XDF definition title")
    hcb500_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    hmfn_cmd = commands.add_parser(
        "honda-keihin-mfn",
        help="offline Honda Keihin CB1000R SC60 (256 KiB M32R, 38770-MFN-D01/F01) inspect, verify, build, or XDF export",
    )
    hmfn_sub = hmfn_cmd.add_subparsers(dest="honda_keihin_mfn_action", required=True)

    hmfn_inspect = hmfn_sub.add_parser(
        "inspect", help="read-only inspection of a Honda Keihin CB1000R SC60 256 KiB .bin"
    )
    hmfn_inspect.add_argument("path", help="local 256 KiB .bin path")
    hmfn_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    hmfn_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    hmfn_verify = hmfn_sub.add_parser(
        "verify",
        help="verify envelope, boot/app sums, bypass flag, (sw_id, ecm_id), M32R code words, and pointer pairs",
    )
    hmfn_verify.add_argument("path", help="local 256 KiB .bin path")

    hmfn_build = hmfn_sub.add_parser(
        "build",
        help="apply bounded JSON MS0 edits and write a honda_keihin-repaired offline copy (bootloader & MS1 read-only)",
    )
    hmfn_build.add_argument("path", help="source local 256 KiB .bin path")
    hmfn_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    hmfn_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    hmfn_build.add_argument("--manifest", help="optional destination JSON manifest path")
    hmfn_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    hmfn_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose checksum byte is stale (bootloader read-only)",
    )
    hmfn_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    hmfn_xdf = hmfn_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from M32R-verified MS0 addresses",
    )
    hmfn_xdf.add_argument("path", help="source local 256 KiB .bin path")
    hmfn_xdf.add_argument("--out", required=True, help="destination .xdf path")
    hmfn_xdf.add_argument("--title", help="optional XDF definition title")
    hmfn_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    hmgm_cmd = commands.add_parser(
        "honda-keihin-mgm",
        help="offline Honda Keihin CB600F/CBR600F PC41 (256 KiB M32R, 38770-MGM-D11) inspect, verify, build, or XDF export",
    )
    hmgm_sub = hmgm_cmd.add_subparsers(dest="honda_keihin_mgm_action", required=True)

    hmgm_inspect = hmgm_sub.add_parser(
        "inspect", help="read-only inspection of a Honda Keihin CB600F/CBR600F PC41 256 KiB .bin"
    )
    hmgm_inspect.add_argument("path", help="local 256 KiB .bin path")
    hmgm_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    hmgm_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    hmgm_verify = hmgm_sub.add_parser(
        "verify",
        help="verify envelope, boot/app sums, bypass flag, (sw_id, ecm_id), M32R code words, and MS0/MS1 pointer pairs",
    )
    hmgm_verify.add_argument("path", help="local 256 KiB .bin path")

    hmgm_build = hmgm_sub.add_parser(
        "build",
        help="apply bounded JSON MS0/MS1 edits and write a honda_keihin-repaired offline copy (bootloader read-only)",
    )
    hmgm_build.add_argument("path", help="source local 256 KiB .bin path")
    hmgm_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    hmgm_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    hmgm_build.add_argument("--manifest", help="optional destination JSON manifest path")
    hmgm_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    hmgm_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose checksum byte is stale (bootloader read-only)",
    )
    hmgm_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    hmgm_xdf = hmgm_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from M32R-verified MS0/MS1 addresses",
    )
    hmgm_xdf.add_argument("path", help="source local 256 KiB .bin path")
    hmgm_xdf.add_argument("--out", required=True, help="destination .xdf path")
    hmgm_xdf.add_argument("--title", help="optional XDF definition title")
    hmgm_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    hmgj_cmd = commands.add_parser(
        "honda-keihin-mgj",
        help="offline Honda Keihin CBF1000F SC64 (256 KiB M32R, 38770-MGJ-D02) inspect, verify, build, or XDF export",
    )
    hmgj_sub = hmgj_cmd.add_subparsers(dest="honda_keihin_mgj_action", required=True)

    hmgj_inspect = hmgj_sub.add_parser(
        "inspect", help="read-only inspection of a Honda Keihin CBF1000F SC64 256 KiB .bin"
    )
    hmgj_inspect.add_argument("path", help="local 256 KiB .bin path")
    hmgj_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    hmgj_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    hmgj_verify = hmgj_sub.add_parser(
        "verify",
        help="verify envelope, boot/app sums, bypass flag, (sw_id, ecm_id), erased gaps, and M32R code words",
    )
    hmgj_verify.add_argument("path", help="local 256 KiB .bin path")

    hmgj_build = hmgj_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a honda_keihin-repaired offline copy (bootloader read-only)",
    )
    hmgj_build.add_argument("path", help="source local 256 KiB .bin path")
    hmgj_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    hmgj_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    hmgj_build.add_argument("--manifest", help="optional destination JSON manifest path")
    hmgj_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    hmgj_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose checksum byte is stale (bootloader read-only)",
    )
    hmgj_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    hmgj_xdf = hmgj_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from M32R-verified direct-addressed tables",
    )
    hmgj_xdf.add_argument("path", help="source local 256 KiB .bin path")
    hmgj_xdf.add_argument("--out", required=True, help="destination .xdf path")
    hmgj_xdf.add_argument("--title", help="optional XDF definition title")
    hmgj_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    hmen_cmd = commands.add_parser(
        "honda-keihin-men",
        help="offline Honda Keihin CRF450R PE05 (256 KiB half-populated M32R, 38770-MEN-E21) inspect, verify, build, or XDF export",
    )
    hmen_sub = hmen_cmd.add_subparsers(dest="honda_keihin_men_action", required=True)

    hmen_inspect = hmen_sub.add_parser(
        "inspect", help="read-only inspection of a Honda Keihin CRF450R PE05 256 KiB .bin"
    )
    hmen_inspect.add_argument("path", help="local 256 KiB .bin path")
    hmen_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    hmen_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    hmen_verify = hmen_sub.add_parser(
        "verify",
        help="verify envelope, 3-region boot/code/cal sums, upper 0xFF half, bypass flag, SW ID, and M32R code words",
    )
    hmen_verify.add_argument("path", help="local 256 KiB .bin path")

    hmen_build = hmen_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a honda_keihin-repaired offline copy (boot & [0x4000,0xD000) code read-only)",
    )
    hmen_build.add_argument("path", help="source local 256 KiB .bin path")
    hmen_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    hmen_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    hmen_build.add_argument("--manifest", help="optional destination JSON manifest path")
    hmen_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    hmen_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose checksum byte is stale (boot & code read-only)",
    )
    hmen_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    hmen_xdf = hmen_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from M32R-verified active MS0 tables",
    )
    hmen_xdf.add_argument("path", help="source local 256 KiB .bin path")
    hmen_xdf.add_argument("--out", required=True, help="destination .xdf path")
    hmen_xdf.add_argument("--title", help="optional XDF definition title")
    hmen_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    hmkh_cmd = commands.add_parser(
        "honda-keihin-mkh",
        help="offline Honda Keihin X-ADV 750 RC95 (512 KiB MPC560x, 38770-MKH-D42) inspect, verify, build, or XDF export",
    )
    hmkh_sub = hmkh_cmd.add_subparsers(dest="honda_keihin_mkh_action", required=True)

    hmkh_inspect = hmkh_sub.add_parser(
        "inspect", help="read-only inspection of a Honda Keihin X-ADV 750 RC95 512 KiB .bin"
    )
    hmkh_inspect.add_argument("path", help="local 512 KiB .bin path")
    hmkh_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    hmkh_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    hmkh_verify = hmkh_sub.add_parser(
        "verify",
        help="verify envelope, boot/app sums, bypass flags, SW ID, pads, pointer tables, and MPC560x VLE code words",
    )
    hmkh_verify.add_argument("path", help="local 512 KiB .bin path")

    hmkh_build = hmkh_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a honda_keihin-repaired offline copy (bootloader read-only)",
    )
    hmkh_build.add_argument("path", help="source local 512 KiB .bin path")
    hmkh_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    hmkh_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    hmkh_build.add_argument("--manifest", help="optional destination JSON manifest path")
    hmkh_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    hmkh_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose checksum byte is stale (bootloader read-only)",
    )
    hmkh_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    hmkh_xdf = hmkh_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from MPC560x VLE-verified tables",
    )
    hmkh_xdf.add_argument("path", help="source local 512 KiB .bin path")
    hmkh_xdf.add_argument("--out", required=True, help="destination .xdf path")
    hmkh_xdf.add_argument("--title", help="optional XDF definition title")
    hmkh_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    hmjm_cmd = commands.add_parser(
        "honda-keihin-mjm",
        help="offline Honda Keihin VFR800F RC79 (512 KiB MPC560x, 38770-MJM-D14) inspect, verify, build, or XDF export",
    )
    hmjm_sub = hmjm_cmd.add_subparsers(dest="honda_keihin_mjm_action", required=True)
    hmjm_inspect = hmjm_sub.add_parser(
        "inspect", help="read-only inspection of a Honda Keihin VFR800F RC79 512 KiB .bin"
    )
    hmjm_inspect.add_argument("path", help="local 512 KiB .bin path")
    hmjm_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    hmjm_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")
    hmjm_verify = hmjm_sub.add_parser(
        "verify",
        help="verify envelope, boot/app sums, bypass flags, SW ID, ECMID, pointer tables, and MPC560x VLE code words",
    )
    hmjm_verify.add_argument("path", help="local 512 KiB .bin path")
    hmjm_build = hmjm_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a honda_keihin-repaired offline copy (bootloader read-only)",
    )
    hmjm_build.add_argument("path", help="source local 512 KiB .bin path")
    hmjm_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    hmjm_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    hmjm_build.add_argument("--manifest", help="optional destination JSON manifest path")
    hmjm_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    hmjm_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose checksum byte is stale (bootloader read-only)",
    )
    hmjm_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")
    hmjm_xdf = hmjm_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from MPC560x VLE-verified VFR800F tables",
    )
    hmjm_xdf.add_argument("path", help="source local 512 KiB .bin path")
    hmjm_xdf.add_argument("--out", required=True, help="destination .xdf path")
    hmjm_xdf.add_argument("--title", help="optional XDF definition title")
    hmjm_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    hk61_cmd = commands.add_parser(
        "honda-keihin-k61",
        help="offline Honda Keihin BeAT POP eSP (256 KiB MPC560x, 30400-K61-601) inspect, verify, build, or XDF export",
    )
    hk61_sub = hk61_cmd.add_subparsers(dest="honda_keihin_k61_action", required=True)
    hk61_inspect = hk61_sub.add_parser(
        "inspect", help="read-only inspection of a Honda Keihin BeAT POP eSP 256 KiB .bin"
    )
    hk61_inspect.add_argument("path", help="local 256 KiB .bin path")
    hk61_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    hk61_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")
    hk61_verify = hk61_sub.add_parser(
        "verify",
        help="verify envelope, boot/app sums, bypass flags, SW ID, pads, and MPC560x VLE code words",
    )
    hk61_verify.add_argument("path", help="local 256 KiB .bin path")
    hk61_build = hk61_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a honda_keihin-repaired offline copy (bootloader read-only)",
    )
    hk61_build.add_argument("path", help="source local 256 KiB .bin path")
    hk61_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    hk61_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    hk61_build.add_argument("--manifest", help="optional destination JSON manifest path")
    hk61_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    hk61_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose checksum byte is stale (bootloader read-only)",
    )
    hk61_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")
    hk61_xdf = hk61_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from MPC560x VLE-verified BeAT POP tables",
    )
    hk61_xdf.add_argument("path", help="source local 256 KiB .bin path")
    hk61_xdf.add_argument("--out", required=True, help="destination .xdf path")
    hk61_xdf.add_argument("--title", help="optional XDF definition title")
    hk61_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    hh8c_cmd = commands.add_parser(
        "honda-keihin-h8c",
        help="offline Honda Keihin small-bike H8/300H (56 KiB, 6 IDs) inspect, verify, build, or XDF export",
    )
    hh8c_sub = hh8c_cmd.add_subparsers(dest="honda_keihin_h8c_action", required=True)
    hh8c_inspect = hh8c_sub.add_parser(
        "inspect", help="read-only inspection of a Honda Keihin H8/300H 56 KiB .bin"
    )
    hh8c_inspect.add_argument("path", help="local 56 KiB .bin path")
    hh8c_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    hh8c_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")
    hh8c_verify = hh8c_sub.add_parser(
        "verify",
        help="verify envelope, checksum, SW ID, axes, and H8/300H code-word anchors",
    )
    hh8c_verify.add_argument("path", help="local 56 KiB .bin path")
    hh8c_build = hh8c_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a honda_keihin-repaired offline copy",
    )
    hh8c_build.add_argument("path", help="source local 56 KiB .bin path")
    hh8c_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    hh8c_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    hh8c_build.add_argument("--manifest", help="optional destination JSON manifest path")
    hh8c_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    hh8c_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose checksum byte is stale",
    )
    hh8c_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")
    hh8c_xdf = hh8c_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from H8/300H-verified tables",
    )
    hh8c_xdf.add_argument("path", help="source local 56 KiB .bin path")
    hh8c_xdf.add_argument("--out", required=True, help="destination .xdf path")
    hh8c_xdf.add_argument("--title", help="optional XDF definition title")
    hh8c_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    hm16_cmd = commands.add_parser(
        "honda-keihin-m16c",
        help="offline Honda Keihin small-bike M16C/R8C (48/64/96 KiB, 22 IDs) inspect, verify, build, or XDF export",
    )
    hm16_sub = hm16_cmd.add_subparsers(dest="honda_keihin_m16c_action", required=True)
    hm16_inspect = hm16_sub.add_parser(
        "inspect", help="read-only inspection of a Honda Keihin M16C/R8C 48/64/96 KiB .bin"
    )
    hm16_inspect.add_argument("path", help="local 48/64/96 KiB .bin path")
    hm16_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    hm16_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")
    hm16_verify = hm16_sub.add_parser(
        "verify",
        help="verify envelope, 8 KiB boot/app checksums, bypass flags, SW ID, axes, and M16C opcode anchors",
    )
    hm16_verify.add_argument("path", help="local 48/64/96 KiB .bin path")
    hm16_build = hm16_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a honda_keihin-repaired offline copy (bootloader read-only)",
    )
    hm16_build.add_argument("path", help="source local 48/64/96 KiB .bin path")
    hm16_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    hm16_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    hm16_build.add_argument("--manifest", help="optional destination JSON manifest path")
    hm16_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    hm16_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose checksum byte is stale (bootloader read-only)",
    )
    hm16_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")
    hm16_xdf = hm16_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf from M16C/R8C-verified tables",
    )
    hm16_xdf.add_argument("path", help="source local 48/64/96 KiB .bin path")
    hm16_xdf.add_argument("--out", required=True, help="destination .xdf path")
    hm16_xdf.add_argument("--title", help="optional XDF definition title")
    hm16_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    hd_cmd = commands.add_parser(
        "harley-delphi",
        help="offline Harley-Davidson Delphi CAN/J1850 & Centurion .ori inspect, verify, build, extract-raw, or XDF export",
    )
    hd_sub = hd_cmd.add_subparsers(dest="harley_delphi_action", required=True)

    hd_inspect = hd_sub.add_parser(
        "inspect", help="read-only inspection (VIN slot and opaque config pages are never read)"
    )
    hd_inspect.add_argument("path", help="local Centurion .ori or raw Delphi CAN/J1850 .bin path")
    hd_inspect.add_argument("--map", dest="map_name", help="include full grid for one map (editable CAN/J1850 profiles)")
    hd_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    hd_verify = hd_sub.add_parser("verify", help="verify headers, per-block u16be checksums, and CAN/J1850 layouts")
    hd_verify.add_argument("path", help="local Centurion .ori or raw Delphi CAN/J1850 .bin path")

    hd_build = hd_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a checksum-repaired offline copy (BLK0/BLK6 read-only)",
    )
    hd_build.add_argument("path", help="source local Centurion .ori or raw Delphi CAN/J1850 .bin path")
    hd_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    hd_build.add_argument("--out", help="destination .ori/.bin path (omit to preview without writing)")
    hd_build.add_argument("--manifest", help="optional destination JSON manifest path")
    hd_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    hd_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose BLK1/BLK2 checksum is stale (BLK0/BLK6 stays read-only)",
    )
    hd_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    hd_extract = hd_sub.add_parser(
        "extract-raw",
        help="unpack raw calibration .bin from a Centurion .ori (strips header/VIN/config_low/config_mid)",
    )
    hd_extract.add_argument("path", help="source local Centurion .ori path")
    hd_extract.add_argument("--out", required=True, help="destination raw .bin path")
    hd_extract.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    hd_xdf = hd_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf for verified CAN 617/621 raw calibration/tune offsets",
    )
    hd_xdf.add_argument("path", help="source local Centurion .ori or raw CAN .bin path")
    hd_xdf.add_argument("--out", required=True, help="destination .xdf path")
    hd_xdf.add_argument("--title", help="optional XDF definition title")
    hd_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    ktm = commands.add_parser(
        "ktm-hex",
        help="offline KTM Keihin TuneECU .hex (hdr[0]=97) inspect, verify, build, or XDF export",
    )
    ktm_sub = ktm.add_subparsers(dest="ktm_action", required=True)

    ktm_inspect = ktm_sub.add_parser("inspect", help="read-only inspection of a KTM .hex file")
    ktm_inspect.add_argument("path", help="local TuneECU .hex path")
    ktm_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    ktm_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    ktm_verify = ktm_sub.add_parser("verify", help="verify eBloc layout, footer, firmware, and trailer sums")
    ktm_verify.add_argument("path", help="local TuneECU .hex path")

    ktm_build = ktm_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a checksum-updated offline KTM .hex copy",
    )
    ktm_build.add_argument("path", help="source local TuneECU .hex path")
    ktm_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    ktm_build.add_argument("--out", help="destination .hex path (omit to preview without writing)")
    ktm_build.add_argument("--manifest", help="optional destination JSON manifest path")
    ktm_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    ktm_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose calibration footer or trailer is stale",
    )
    ktm_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    ktm_xdf = ktm_sub.add_parser(
        "export-xdf",
        help="export the 64/128 KiB calibration .bin and matching TunerPro 1.60 .xdf",
    )
    ktm_xdf.add_argument("path", help="source local TuneECU .hex path")
    ktm_xdf.add_argument("--out-dir", required=True, help="destination directory for .xdf and .bin")
    ktm_xdf.add_argument("--title", help="optional XDF definition title")
    ktm_xdf.add_argument("--force", action="store_true", help="overwrite existing .xdf/.bin files")

    sagem = commands.add_parser(
        "sagem-hex",
        help="offline Sagem MC1000/MC2000 TuneECU .hex (hdr[0]=100) inspect, verify, build, or XDF export",
    )
    sagem_sub = sagem.add_subparsers(dest="sagem_action", required=True)

    sagem_inspect = sagem_sub.add_parser("inspect", help="read-only inspection of a Sagem .hex file")
    sagem_inspect.add_argument("path", help="local TuneECU .hex path")
    sagem_inspect.add_argument("--map", dest="map_name", help="include full grid for one map")
    sagem_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    sagem_verify = sagem_sub.add_parser("verify", help="verify eBloc layout, p6 seed, low-firmware sum, header[14:16], and trailer sums")
    sagem_verify.add_argument("path", help="local TuneECU .hex path")

    sagem_build = sagem_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a checksum-updated offline Sagem .hex copy",
    )
    sagem_build.add_argument("path", help="source local TuneECU .hex path")
    sagem_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    sagem_build.add_argument("--out", help="destination .hex path (omit to preview without writing)")
    sagem_build.add_argument("--manifest", help="optional destination JSON manifest path")
    sagem_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    sagem_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose header[14:16] or trailer is stale",
    )
    sagem_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    sagem_xdf = sagem_sub.add_parser(
        "export-xdf",
        help="export the 32 KiB calibration .bin and matching TunerPro 1.60 .xdf",
    )
    sagem_xdf.add_argument("path", help="source local TuneECU .hex path")
    sagem_xdf.add_argument("--out-dir", required=True, help="destination directory for .xdf and .bin")
    sagem_xdf.add_argument("--title", help="optional XDF definition title")
    sagem_xdf.add_argument("--force", action="store_true", help="overwrite existing .xdf/.bin files")

    mt05 = commands.add_parser(
        "delphi-mt05",
        help="offline Delphi MT05.2 256 KiB .bin inspect, verify, build, or XDF export",
    )
    mt05_sub = mt05.add_subparsers(dest="mt05_action", required=True)

    mt05_inspect = mt05_sub.add_parser("inspect", help="read-only inspection of a 256 KiB MT05.2 .bin")
    mt05_inspect.add_argument("path", help="local 256 KiB .bin path")
    mt05_inspect.add_argument("--map", dest="map_name", help="include full grid for one table")
    mt05_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    mt05_verify = mt05_sub.add_parser("verify", help="verify XC164CS layout, 0x3FFFC magic, and 3 block checksums")
    mt05_verify.add_argument("path", help="local 256 KiB .bin path")

    mt05_build = mt05_sub.add_parser(
        "build",
        help="apply bounded JSON raw edits and write a 0x0AFFE checksum-updated offline copy",
    )
    mt05_build.add_argument("path", help="source local 256 KiB .bin path")
    mt05_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    mt05_build.add_argument("--out", help="destination .bin path (omit to preview without writing)")
    mt05_build.add_argument("--manifest", help="optional destination JSON manifest path")
    mt05_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    mt05_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose calibration checksum at 0x0AFFE is stale",
    )
    mt05_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    mt05_xdf = mt05_sub.add_parser(
        "export-xdf",
        help="export a TunerPro 1.60 .xdf for a verified Delphi MT05.2 profile",
    )
    mt05_xdf.add_argument("path", help="source local 256 KiB .bin path")
    mt05_xdf.add_argument("--out", required=True, help="destination .xdf path")
    mt05_xdf.add_argument("--title", help="optional XDF definition title")
    mt05_xdf.add_argument("--force", action="store_true", help="overwrite an existing .xdf file")

    amx_cmd = commands.add_parser(
        "aracer-amx",
        help="offline aRacer RC X-series .amx/.asx inspect, verify, diff, or bounded build (no keys bundled)",
    )
    amx_sub = amx_cmd.add_subparsers(dest="amx_action", required=True)

    def _add_amx_common(p):
        p.add_argument("--control-file", help="optional user-supplied ControlFile_*.xml path")
        p.add_argument(
            "--key1-env", default="ARACER_KEY1",
            help="env var holding optional user-supplied key1 (default: ARACER_KEY1)",
        )
        p.add_argument(
            "--key2-env", default="ARACER_KEY2",
            help="env var holding optional user-supplied key2 (default: ARACER_KEY2)",
        )
        p.add_argument(
            "--key-file",
            help="optional local JSON file {\"key1\": \"...\", \"key2\": \"...\"} for encrypted containers",
        )

    amx_inspect = amx_sub.add_parser("inspect", help="read-only inspection of an aRacer .amx/.asx file")
    amx_inspect.add_argument("path", help="local .amx/.asx/.amx2/.asx2/.a4x/.azr/.sxs/.amg/.am6 path")
    amx_inspect.add_argument("--table", help="include full grid for one table (name or absid)")
    amx_inspect.add_argument("--scale-data", help="optional user-supplied ScaleData.xml path")
    amx_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")
    _add_amx_common(amx_inspect)

    amx_verify = amx_sub.add_parser("verify", help="verify XML structure and optional ControlFile consistency")
    amx_verify.add_argument("path", help="local .amx/.asx tune path")
    amx_verify.add_argument("--scale-data", help="optional user-supplied ScaleData.xml path")
    _add_amx_common(amx_verify)

    amx_diff = amx_sub.add_parser("diff", help="compare two aRacer tune files")
    amx_diff.add_argument("path_a", help="first local tune path")
    amx_diff.add_argument("path_b", help="second local tune path")
    _add_amx_common(amx_diff)

    amx_build = amx_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a span-preserving offline copy",
    )
    amx_build.add_argument("path", help="source local tune path")
    amx_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    amx_build.add_argument("--out", help="destination tune path (omit to preview without writing)")
    amx_build.add_argument("--manifest", help="optional destination JSON manifest path")
    amx_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    amx_build.add_argument("--last-save-time", help="optional 'YYYY-MM-DD HH:MM:SS' header update")
    amx_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")
    _add_amx_common(amx_build)

    fd_cmd = commands.add_parser(
        "fardriver-heb",
        help="offline FarDriver 696-byte compact .heb inspect, verify, diff, or bounded build",
    )
    fd_sub = fd_cmd.add_subparsers(dest="fd_action", required=True)

    fd_inspect = fd_sub.add_parser("inspect", help="read-only inspection of a FarDriver 696-byte .heb file")
    fd_inspect.add_argument("path", help="local .heb path")
    fd_inspect.add_argument("--kind", help="optional field kind filter (e.g. setting, identity, calibration)")
    fd_inspect.add_argument("--editable-only", action="store_true", help="show only allowlisted editable fields")
    fd_inspect.add_argument("--factory", dest="factory_path", help="optional factory baseline .heb path")
    fd_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    fd_verify = fd_sub.add_parser("verify", help="verify compact 696-byte layout and firmware tag")
    fd_verify.add_argument("path", help="local .heb path")
    fd_verify.add_argument("--factory", dest="factory_path", help="optional factory baseline .heb path")

    fd_diff = fd_sub.add_parser("diff", help="compare two FarDriver 696-byte .heb files")
    fd_diff.add_argument("path_a", help="first local .heb path")
    fd_diff.add_argument("path_b", help="second local .heb path")

    fd_build = fd_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write an offline 696-byte .heb copy (0xB9 untouched)",
    )
    fd_build.add_argument("path", help="source local .heb path")
    fd_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    fd_build.add_argument("--out", help="destination .heb path (omit to preview without writing)")
    fd_build.add_argument("--manifest", help="optional destination JSON manifest path")
    fd_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    fd_build.add_argument("--factory", dest="factory_path", help="optional factory baseline .heb path")
    fd_build.add_argument(
        "--allow-untested-firmware",
        action="store_true",
        help="opt in to editing non-HA80 compact .heb firmware tags after plausibility checks",
    )
    fd_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    vt_cmd = commands.add_parser(
        "votol-ini",
        help="offline VOTOL EM-series 119-line .ini inspect, verify, diff, or bounded build",
    )
    vt_sub = vt_cmd.add_subparsers(dest="vt_action", required=True)

    vt_inspect = vt_sub.add_parser("inspect", help="read-only inspection of a VOTOL EM .ini file")
    vt_inspect.add_argument("path", help="local .ini path")
    vt_inspect.add_argument("--group", help="optional field group filter (e.g. current, gears, throttle)")
    vt_inspect.add_argument("--editable-only", action="store_true", help="show only allowlisted editable fields")
    vt_inspect.add_argument("--ports", dest="include_ports", action="store_true", help="include 16 GPIO ports")
    vt_inspect.add_argument("--factory", dest="factory_path", help="optional factory baseline .ini path")
    vt_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    vt_verify = vt_sub.add_parser("verify", help="verify 119-line signed int8 layout and invariants")
    vt_verify.add_argument("path", help="local .ini path")
    vt_verify.add_argument("--factory", dest="factory_path", help="optional factory baseline .ini path")

    vt_diff = vt_sub.add_parser("diff", help="compare two VOTOL EM .ini files")
    vt_diff.add_argument("path_a", help="first local .ini path")
    vt_diff.add_argument("path_b", help="second local .ini path")

    vt_build = vt_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a byte-preserving offline .ini copy",
    )
    vt_build.add_argument("path", help="source local .ini path")
    vt_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    vt_build.add_argument("--out", help="destination .ini path (omit to preview without writing)")
    vt_build.add_argument("--manifest", help="optional destination JSON manifest path")
    vt_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    vt_build.add_argument("--factory", dest="factory_path", help="optional factory baseline .ini path")
    vt_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    vx_cmd = commands.add_parser(
        "vesc-xml",
        help="offline VESC Tool MCConfiguration/APPConfiguration XML inspect, verify, diff, or build",
    )
    vx_sub = vx_cmd.add_subparsers(dest="vx_action", required=True)

    vx_inspect = vx_sub.add_parser("inspect", help="read-only inspection of a VESC XML file")
    vx_inspect.add_argument("path", help="local VESC .xml path")
    vx_inspect.add_argument("--group", help="optional parameter group filter (e.g. limits_current, foc)")
    vx_inspect.add_argument("--editable-only", action="store_true", help="show only editable parameters")
    vx_inspect.add_argument("--schema", dest="schema_path", help="optional parameters_{mc,app}conf.xml")
    vx_inspect.add_argument("--factory", dest="factory_path", help="optional factory baseline .xml")
    vx_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    vx_verify = vx_sub.add_parser("verify", help="verify VESC XML structure and safety invariants")
    vx_verify.add_argument("path", help="local VESC .xml path")
    vx_verify.add_argument("--schema", dest="schema_path", help="optional parameters_{mc,app}conf.xml")
    vx_verify.add_argument("--factory", dest="factory_path", help="optional factory baseline .xml")

    vx_diff = vx_sub.add_parser("diff", help="compare two VESC XML files")
    vx_diff.add_argument("path_a", help="first local .xml path")
    vx_diff.add_argument("path_b", help="second local .xml path")

    vx_build = vx_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a span-preserving offline VESC XML copy",
    )
    vx_build.add_argument("path", help="source local VESC .xml path")
    vx_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of {name, value}")
    vx_build.add_argument("--out", help="destination .xml path (omit to preview without writing)")
    vx_build.add_argument("--manifest", help="optional destination JSON manifest path")
    vx_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    vx_build.add_argument("--schema", dest="schema_path", help="optional parameters_{mc,app}conf.xml")
    vx_build.add_argument("--factory", dest="factory_path", help="optional factory baseline .xml")
    vx_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    msq_cmd = commands.add_parser(
        "tunerstudio-msq",
        help="offline TunerStudio .msq (MicroSquirt/MegaSquirt/Speeduino/rusEFI) inspect, verify, diff, or build",
    )
    msq_sub = msq_cmd.add_subparsers(dest="msq_action", required=True)

    msq_inspect = msq_sub.add_parser("inspect", help="read-only inspection of a TunerStudio .msq file")
    msq_inspect.add_argument("path", help="local .msq path")
    msq_inspect.add_argument("--constant", dest="constant_name", help="include full values for one constant")
    msq_inspect.add_argument("--page", type=int, help="optional 0-based page number filter")
    msq_inspect.add_argument("--kind", choices=("scalar", "string", "vector", "matrix"), help="filter by kind")
    msq_inspect.add_argument("--editable-only", action="store_true", help="show only editable constants")
    msq_inspect.add_argument("--ini", dest="ini_path", help="optional TunerStudio .ini definition")
    msq_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    msq_verify = msq_sub.add_parser("verify", help="verify MSQ XML structure, shapes, and optional INI")
    msq_verify.add_argument("path", help="local .msq path")
    msq_verify.add_argument("--ini", dest="ini_path", help="optional TunerStudio .ini definition")

    msq_diff = msq_sub.add_parser("diff", help="compare two TunerStudio .msq files")
    msq_diff.add_argument("path_a", help="first local .msq path")
    msq_diff.add_argument("path_b", help="second local .msq path")

    msq_build = msq_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a span-preserving offline .msq copy",
    )
    msq_build.add_argument("path", help="source local .msq path")
    msq_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    msq_build.add_argument("--out", help="destination .msq path (omit to preview without writing)")
    msq_build.add_argument("--manifest", help="optional destination JSON manifest path")
    msq_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    msq_build.add_argument("--ini", dest="ini_path", help="optional TunerStudio .ini definition")
    msq_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    bz_cmd = commands.add_parser(
        "bazzaz-zfm",
        help="offline Bazzaz Z-Fi 516-byte .zfm1 fuel map inspect, verify, diff, or build",
    )
    bz_sub = bz_cmd.add_subparsers(dest="bz_action", required=True)

    bz_inspect = bz_sub.add_parser("inspect", help="read-only inspection of a Bazzaz .zfm1 file")
    bz_inspect.add_argument("path", help="local .zfm1 path")
    bz_inspect.add_argument("--no-grid", dest="no_grid", action="store_true", help="omit 36x12 grid from JSON")
    bz_inspect.add_argument("--outlier-threshold", type=int, default=10, help="neighbor delta flag threshold (default 10)")
    bz_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    bz_verify = bz_sub.add_parser("verify", help="verify 516-byte Bazzaz .zfm1 layout and range")
    bz_verify.add_argument("path", help="local .zfm1 path")
    bz_verify.add_argument("--outlier-threshold", type=int, default=10, help="neighbor delta flag threshold (default 10)")

    bz_diff = bz_sub.add_parser("diff", help="compare two Bazzaz .zfm1 files")
    bz_diff.add_argument("path_a", help="first local .zfm1 path")
    bz_diff.add_argument("path_b", help="second local .zfm1 path")

    bz_build = bz_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write an offline .zfm1 copy",
    )
    bz_build.add_argument("path", help="source local .zfm1 path")
    bz_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    bz_build.add_argument("--out", help="destination .zfm1 path (omit to preview without writing)")
    bz_build.add_argument("--manifest", help="optional destination JSON manifest path")
    bz_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    bz_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    dcf_cmd = commands.add_parser(
        "canopen-dcf",
        help="offline CANopen CiA 306 .dcf (Sevcon Gen4 / Zero / Curtis) inspect, verify, diff, or build",
    )
    dcf_sub = dcf_cmd.add_subparsers(dest="dcf_action", required=True)

    dcf_inspect = dcf_sub.add_parser("inspect", help="read-only inspection of a CANopen .dcf file")
    dcf_inspect.add_argument("path", help="local .dcf path")
    dcf_inspect.add_argument("--id", dest="object_id", help="inspect one object (e.g. 6076, 4611sub4, 4611:4)")
    dcf_inspect.add_argument("--category", help="filter by ;SEVCONFIELD CATEGORY")
    dcf_inspect.add_argument("--search", help="case-insensitive substring match on id/name/symbol")
    dcf_inspect.add_argument("--editable-only", action="store_true", help="show only editable objects")
    dcf_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    dcf_verify = dcf_sub.add_parser("verify", help="verify CiA 306 .dcf structure, types, and limits")
    dcf_verify.add_argument("path", help="local .dcf path")

    dcf_diff = dcf_sub.add_parser("diff", help="compare two CANopen .dcf files")
    dcf_diff.add_argument("path_a", help="first local .dcf path")
    dcf_diff.add_argument("path_b", help="second local .dcf path")

    dcf_build = dcf_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a byte-span-preserving offline .dcf copy",
    )
    dcf_build.add_argument("path", help="source local .dcf path")
    dcf_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    dcf_build.add_argument("--out", help="destination .dcf path (omit to preview without writing)")
    dcf_build.add_argument("--manifest", help="optional destination JSON manifest path")
    dcf_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    dcf_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    emu_cmd = commands.add_parser(
        "emublack-xml",
        help="offline ECUMaster EMU / EMU Black .emub/.xml.emub3/.emubt inspect, verify, diff, build, or export-emubt",
    )
    emu_sub = emu_cmd.add_subparsers(dest="emu_action", required=True)

    emu_inspect = emu_sub.add_parser("inspect", help="read-only inspection of a plaintext ECUMaster XML file")
    emu_inspect.add_argument("path", help="local .emub, .xml.emub3, or .emubt path")
    emu_inspect.add_argument("--symbol", help="include full values for one variable or table")
    emu_inspect.add_argument("--kind", choices=("variable", "table"), help="filter by symbol kind")
    emu_inspect.add_argument("--search", help="case-insensitive substring match on symbol name")
    emu_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    emu_verify = emu_sub.add_parser("verify", help="verify ECUMaster XML structure and sign-magnitude hex tables")
    emu_verify.add_argument("path", help="local .emub, .xml.emub3, or .emubt path")

    emu_diff = emu_sub.add_parser("diff", help="compare two plaintext ECUMaster XML files")
    emu_diff.add_argument("path_a", help="first local XML path")
    emu_diff.add_argument("path_b", help="second local XML path")

    emu_build = emu_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a span-preserving offline XML copy",
    )
    emu_build.add_argument("path", help="source local XML path")
    emu_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    emu_build.add_argument("--out", help="destination path (omit to preview without writing)")
    emu_build.add_argument("--manifest", help="optional destination JSON manifest path")
    emu_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    emu_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    emu_exp = emu_sub.add_parser(
        "export-emubt",
        help="export one or more tables as a double-quoted .emubt import file",
    )
    emu_exp.add_argument("path", help="source local .emub, .xml.emub3, or .emubt path")
    emu_exp.add_argument("--table", dest="tables", action="append", required=True, help="table symbol name (repeatable)")
    emu_exp.add_argument("--out", required=True, help="destination .emubt path")
    emu_exp.add_argument("--edits", help="optional JSON file or inline JSON list of edits applied before export")
    emu_exp.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    mx_cmd = commands.add_parser(
        "maxxecu-save",
        help="offline MaxxECU MTune .MaxxECU-save XML inspect, verify, diff, or build",
    )
    mx_sub = mx_cmd.add_subparsers(dest="mx_action", required=True)

    mx_inspect = mx_sub.add_parser("inspect", help="read-only inspection of a .MaxxECU-save XML file")
    mx_inspect.add_argument("path", help="local .MaxxECU-save path")
    mx_inspect.add_argument("--name", help="include full values for one setting or DynamicTable")
    mx_inspect.add_argument("--kind", choices=("setting", "table"), help="filter by item kind")
    mx_inspect.add_argument("--search", help="case-insensitive substring match on name")
    mx_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    mx_verify = mx_sub.add_parser("verify", help="verify .MaxxECU-save XML structure, encoding, and tables")
    mx_verify.add_argument("path", help="local .MaxxECU-save path")

    mx_diff = mx_sub.add_parser("diff", help="compare two .MaxxECU-save XML files")
    mx_diff.add_argument("path_a", help="first local .MaxxECU-save path")
    mx_diff.add_argument("path_b", help="second local .MaxxECU-save path")

    mx_build = mx_sub.add_parser(
        "build",
        help="apply bounded JSON edits and write a span-preserving offline .MaxxECU-save copy",
    )
    mx_build.add_argument("path", help="source local .MaxxECU-save path")
    mx_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    mx_build.add_argument("--out", help="destination .MaxxECU-save path (omit to preview without writing)")
    mx_build.add_argument("--manifest", help="optional destination JSON manifest path")
    mx_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    mx_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    whex = commands.add_parser(
        "walbro-hex",
        help="offline Walbro ECUA-1 (Benelli) TuneECU .hex inspect, verify, build, or XDF export",
    )
    whex_sub = whex.add_subparsers(dest="whex_action", required=True)

    whex_inspect = whex_sub.add_parser("inspect", help="read-only inspection of a Walbro TuneECU .hex")
    whex_inspect.add_argument("path", help="local .hex path")
    whex_inspect.add_argument("--map", dest="map_name", help="include full grid for one table (e.g. F0)")
    whex_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    whex_verify = whex_sub.add_parser("verify", help="verify framing, eBloc layout, and dual u32le trailer")
    whex_verify.add_argument("path", help="local .hex path")

    whex_build = whex_sub.add_parser(
        "build",
        help="apply bounded JSON raw edits and write a trailer-repaired offline .hex copy",
    )
    whex_build.add_argument("path", help="source local .hex path")
    whex_build.add_argument("--edits", required=True, help="JSON file or inline JSON list of edits")
    whex_build.add_argument("--out", help="destination .hex path (omit to preview without writing)")
    whex_build.add_argument("--manifest", help="optional destination JSON manifest path")
    whex_build.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    whex_build.add_argument(
        "--allow-checksum-repair",
        action="store_true",
        help="allow editing/repairing a source file whose 8-byte trailer checksum is stale",
    )
    whex_build.add_argument("--force", action="store_true", help="overwrite an existing --out file")

    whex_xdf = whex_sub.add_parser(
        "export-xdf",
        help="export the 64 KiB calibration .bin (0x10000..0x20000) and matching TunerPro 1.60 .xdf",
    )
    whex_xdf.add_argument("path", help="source local .hex path")
    whex_xdf.add_argument("--out-dir", required=True, help="destination directory for .bin and .xdf")
    whex_xdf.add_argument("--title", help="optional XDF definition title")
    whex_xdf.add_argument("--force", action="store_true", help="overwrite existing .bin/.xdf files")

    yrl = commands.add_parser(
        "yamaha-rl78",
        help="read-only Yamaha RL78/F13 R5F10PLH 27,648 B slice verify, inspect, or XDF export",
    )
    yrl_sub = yrl.add_subparsers(dest="yrl_action", required=True)
    yrl_ver = yrl_sub.add_parser("verify", help="verify header checksum and duplicated pointer directory")
    yrl_ver.add_argument("path", help="source local 27,648-byte .bin path")
    yrl_ins = yrl_sub.add_parser("inspect", help="list all inline tables or dump one table's axes and raw cells")
    yrl_ins.add_argument("path", help="source local 27,648-byte .bin path")
    yrl_ins.add_argument("--map", dest="map_name", help="optional table name (e.g. map3d_000, curve2d_000)")
    yrl_xdf = yrl_sub.add_parser("export-xdf", help="export a read-only-inspection TunerPro 1.60 .xdf")
    yrl_xdf.add_argument("path", help="source local 27,648-byte .bin path")
    yrl_xdf.add_argument("--out", help="destination .xdf path (defaults to research folder)")
    yrl_xdf.add_argument("--title", help="optional XDF definition title")
    yrl_xdf.add_argument("--install-to-user-xdfs", action="store_true", help="write into ~/.guzzionboard/xdfs/ so Maps & tables lists it")
    yrl_xdf.add_argument("--force", action="store_true", help="overwrite existing .xdf file")

    rrp = commands.add_parser(
        "romraider-xml",
        help="clean-room RomRaider ECU XML inspect, ROM identify, or TunerPro 1.60 XDF export",
    )
    rrp_sub = rrp.add_subparsers(dest="rr_action", required=True)
    rrp_ins = rrp_sub.add_parser("inspect", help="list ROM entries or resolve one xmlid with inheritance")
    rrp_ins.add_argument("path", help="source local RomRaider .xml path")
    rrp_ins.add_argument("--xmlid", help="optional ROM xmlid to resolve")
    rrp_ins.add_argument("--search", help="optional substring filter when listing ROMs")
    rrp_ins.add_argument("--limit", type=int, default=200, help="maximum rows to return (default 200)")
    rrp_id = rrp_sub.add_parser("identify", help="match a local ROM binary against internalidaddress entries")
    rrp_id.add_argument("path", help="source local RomRaider .xml path")
    rrp_id.add_argument("image_path", help="local ROM .bin path to identify")
    rrp_xdf = rrp_sub.add_parser("export-xdf", help="convert one ROM from a RomRaider XML into TunerPro 1.60 .xdf")
    rrp_xdf.add_argument("path", help="source local RomRaider .xml path")
    rrp_xdf.add_argument("--xmlid", help="ROM xmlid (optional when the XML defines only one ROM)")
    rrp_xdf.add_argument("--out", help="destination .xdf path (defaults to research folder)")
    rrp_xdf.add_argument("--title", help="optional XDF definition title")
    rrp_xdf.add_argument("--install-to-user-xdfs", action="store_true", help="write into ~/.guzzionboard/xdfs/ so Maps & tables lists it")
    rrp_xdf.add_argument("--force", action="store_true", help="overwrite existing .xdf file")
    rrp_fx = rrp_sub.add_parser("from-xdf", help="convert a local TunerPro .xdf (plain or encrypted) to RomRaider XML")
    rrp_fx.add_argument("path", help="source local .xdf path")
    rrp_fx.add_argument("--xmlid", help="optional ROM xmlid")
    rrp_fx.add_argument("--make", help="optional make metadata")
    rrp_fx.add_argument("--model", help="optional model metadata")
    rrp_fx.add_argument("--memmodel", help="optional RomRaider memmodel (e.g. SH7058; omit to keep per-table endian)")
    rrp_fx.add_argument("--filesize", help="optional filesize label (e.g. 512KB)")
    rrp_fx.add_argument("--internalidaddress", help="optional internalidaddress (hex)")
    rrp_fx.add_argument("--internalidstring", help="optional internalidstring")
    rrp_fx.add_argument("--out", help="destination .xml path (defaults to research folder)")
    rrp_fx.add_argument("--force", action="store_true", help="overwrite existing .xml file")

    hip = commands.add_parser(
        "hex-image",
        help="Intel HEX / Motorola S-Record <-> flat binary inspect, convert, or diff",
    )
    hip_sub = hip.add_subparsers(dest="hi_action", required=True)
    hip_ins = hip_sub.add_parser("inspect", help="verify record checksums and list address segments")
    hip_ins.add_argument("path", help="local Intel HEX or Motorola S-Record path")
    hip_tb = hip_sub.add_parser("to-bin", help="flatten Intel HEX / S-Record into a contiguous .bin")
    hip_tb.add_argument("path", help="local Intel HEX or Motorola S-Record path")
    hip_tb.add_argument("--out", help="destination .bin path (defaults to research folder)")
    hip_tb.add_argument("--base", help="base address (hex or decimal; default: lowest record)")
    hip_tb.add_argument("--size", help="output window size in bytes (hex or decimal; default: span)")
    hip_tb.add_argument("--fill", type=lambda s: int(s, 0), default=0xFF, help="gap fill byte (default 0xFF)")
    hip_tb.add_argument("--force", action="store_true", help="overwrite existing .bin")
    hip_fb = hip_sub.add_parser("from-bin", help="encode a flat .bin to Intel HEX or Motorola S-Record")
    hip_fb.add_argument("path", help="local flat .bin path")
    hip_fb.add_argument("--format", default="ihex", choices=("ihex", "s19", "s28", "s37"), help="output format")
    hip_fb.add_argument("--out", help="destination output path (defaults to research folder)")
    hip_fb.add_argument("--base", default="0", help="base address (hex or decimal; default 0)")
    hip_fb.add_argument("--bytes-per-line", type=int, default=16, help="payload bytes per record (1..64)")
    hip_fb.add_argument("--skip-fill", type=lambda s: int(s, 0), help="omit records consisting solely of this byte")
    hip_fb.add_argument("--force", action="store_true", help="overwrite existing file")
    hip_df = hip_sub.add_parser("diff", help="compare two Intel HEX / S-Record / .bin files by address")
    hip_df.add_argument("path", help="first file path")
    hip_df.add_argument("other_path", help="second file path")
    hip_df.add_argument("--base", help="optional base address override")
    hip_df.add_argument("--fill", type=lambda s: int(s, 0), default=0xFF, help="gap fill byte (default 0xFF)")
    hip_df.add_argument("--limit", type=int, default=200, help="max differing bytes listed")
    hip_sl = hip_sub.add_parser("slice", help="extract a [start, end) or [start, start+length) window to flat .bin")
    hip_sl.add_argument("path", help="source .bin / HEX / S-Record path")
    hip_sl.add_argument("--start", required=True, help="start address (hex/dec)")
    hip_sl.add_argument("--end", help="exclusive end address (hex/dec)")
    hip_sl.add_argument("--length", help="slice length in bytes (hex/dec)")
    hip_sl.add_argument("--base", help="optional base address override")
    hip_sl.add_argument("--fill", type=lambda s: int(s, 0), default=0xFF, help="gap fill byte (default 0xFF)")
    hip_sl.add_argument("--out", help="destination .bin path (defaults to research folder)")
    hip_sl.add_argument("--force", action="store_true", help="overwrite existing file")
    hip_mg = hip_sub.add_parser("merge", help="merge 2..16 .bin / HEX / S-Record files (path[@base])")
    hip_mg.add_argument("inputs", nargs="+", help="2..16 input files, optionally suffixed with @0xBASE")
    hip_mg.add_argument("--format", default="bin", choices=["bin", "ihex", "s19", "s28", "s37"])
    hip_mg.add_argument("--base", help="optional output base address (<= lowest input address)")
    hip_mg.add_argument("--fill", type=lambda s: int(s, 0), default=0xFF, help="gap fill byte (default 0xFF)")
    hip_mg.add_argument("--allow-overlap", action="store_true", help="allow later inputs to overwrite differing bytes")
    hip_mg.add_argument("--bytes-per-line", type=int, default=16, help="payload bytes per record (1..64)")
    hip_mg.add_argument("--skip-fill", type=lambda s: int(s, 0), help="omit all-fill records when writing HEX/SREC")
    hip_mg.add_argument("--out", help="destination file path (defaults to research folder)")
    hip_mg.add_argument("--force", action="store_true", help="overwrite existing file")

    a2p = commands.add_parser(
        "asam-a2l",
        help="clean-room ASAM MCD-2 MC (ASAP2 .a2l) inspect or TunerPro 1.60 XDF export",
    )
    a2p_sub = a2p.add_subparsers(dest="a2l_action", required=True)
    a2p_ins = a2p_sub.add_parser("inspect", help="summarise segments, groups, and CHARACTERISTIC entries")
    a2p_ins.add_argument("path", help="local .a2l path")
    a2p_ins.add_argument("--search", help="optional substring filter")
    a2p_ins.add_argument("--group", help="optional GROUP/FUNCTION filter")
    a2p_ins.add_argument("--limit", type=int, default=200, help="max rows returned")
    a2p_xdf = a2p_sub.add_parser("export-xdf", help="convert A2L VALUE/VAL_BLK/CURVE/MAP items to .xdf")
    a2p_xdf.add_argument("path", help="local .a2l path")
    a2p_xdf.add_argument("--out", help="destination .xdf path (defaults to research folder)")
    a2p_xdf.add_argument("--base-offset", default="0", help="ECU base address subtracted from item addresses (hex/dec)")
    a2p_xdf.add_argument("--image", help="optional paired flat .bin image to resolve dynamic NO_AXIS_PTS_X/Y counts")
    a2p_xdf.add_argument("--search", help="optional substring filter")
    a2p_xdf.add_argument("--group", help="optional GROUP/FUNCTION filter")
    a2p_xdf.add_argument("--title", help="optional XDF definition title")
    a2p_xdf.add_argument("--limit", type=int, default=2000, help="max items exported")
    a2p_xdf.add_argument("--install-to-user-xdfs", action="store_true", help="write into ~/.guzzionboard/xdfs/")
    a2p_xdf.add_argument("--force", action="store_true", help="overwrite existing .xdf")
    a2p_fx = a2p_sub.add_parser("from-xdf", help="export a TunerPro .xdf to ASAM MCD-2 MC 1.51 .a2l")
    a2p_fx.add_argument("path", help="local .xdf path (plain or encrypted)")
    a2p_fx.add_argument("--out", help="destination .a2l path (defaults to research folder)")
    a2p_fx.add_argument("--project", help="optional A2L PROJECT identifier")
    a2p_fx.add_argument("--module", help="optional A2L MODULE identifier")
    a2p_fx.add_argument("--base-offset", default="0", help="ECU base address added to XDF addresses (hex/dec)")
    a2p_fx.add_argument("--force", action="store_true", help="overwrite existing .a2l")

    ddp = commands.add_parser(
        "denso-draft",
        help="Denso SuperH/M32R descriptor-table scan, stock/edited compare, or draft XDF export",
    )
    ddp_sub = ddp.add_subparsers(dest="dd_action", required=True)
    ddp_sc = ddp_sub.add_parser("scan", help="locate the descriptor table and list discovered table shapes")
    ddp_sc.add_argument("path", help="local flat Denso .bin path")
    ddp_sc.add_argument("--position", help="optional explicit descriptor table offset (hex/dec)")
    ddp_sc.add_argument("--limit", type=int, default=500, help="max entries listed")
    ddp_cp = ddp_sub.add_parser("compare", help="diff two equal-size Denso dumps against descriptor spans")
    ddp_cp.add_argument("path", help="stock .bin path")
    ddp_cp.add_argument("other_path", help="edited .bin path")
    ddp_cp.add_argument("--position", help="optional explicit descriptor table offset (hex/dec)")
    ddp_st = ddp_sub.add_parser("sites", help="group changed bytes between two Denso dumps into classified sites")
    ddp_st.add_argument("path", help="stock .bin path")
    ddp_st.add_argument("other_path", help="edited .bin path")
    ddp_st.add_argument("--position", help="optional explicit descriptor table offset (hex/dec)")
    ddp_st.add_argument("--gap", type=int, default=4, help="merge changed runs separated by <= gap bytes (0..256)")
    ddp_xdf = ddp_sub.add_parser("export-xdf", help="emit an unreviewed shape-and-address draft .xdf")
    ddp_xdf.add_argument("path", help="local flat Denso .bin path")
    ddp_xdf.add_argument("--profile", default="denso_draft_unidentified", help="profile label")
    ddp_xdf.add_argument("--family", default="Denso SuperH/M32R (draft)", help="ECU family label")
    ddp_xdf.add_argument("--provenance", default="Local user-supplied dump descriptor scan (unreviewed, unnamed)", help="provenance string")
    ddp_xdf.add_argument("--title", help="optional XDF title")
    ddp_xdf.add_argument("--position", help="optional explicit descriptor table offset (hex/dec)")
    ddp_xdf.add_argument("--max-tables", type=int, default=512, help="max tables to emit (1..512)")
    ddp_xdf.add_argument("--out", help="destination .xdf path (defaults to research folder)")
    ddp_xdf.add_argument("--install-to-user-xdfs", action="store_true", help="write into ~/.guzzionboard/xdfs/")
    ddp_xdf.add_argument("--force", action="store_true", help="overwrite existing .xdf")
    ddp_in = ddp_sub.add_parser("scan-inline", help="scan an image window for interleaved inline descriptors (e.g. Denso RH850)")
    ddp_in.add_argument("path", help="local flat Denso .bin path")
    ddp_in.add_argument("--start", default="0", help="inclusive scan start offset (hex/dec, default 0)")
    ddp_in.add_argument("--end", help="exclusive scan end offset (hex/dec, default file size)")
    ddp_in.add_argument("--byteorder", default="little", choices=["little", "big"], help="descriptor byte order (default little)")
    ddp_in.add_argument("--min-axis", type=int, default=2, help="minimum axis length (default 2)")
    ddp_in.add_argument("--max-axis", type=int, default=64, help="maximum axis length (default 64)")
    ddp_in.add_argument("--allow-unordered", action="store_true", help="include candidates with non-monotonic axes")
    ddp_in.add_argument("--allow-unaligned", action="store_true", help="allow unaligned 16-bit pointers")
    ddp_in.add_argument("--limit", type=int, default=500, help="max entries listed")
    ddp_in.add_argument("--export-xdf", action="store_true", help="emit an unreviewed draft .xdf from inline candidates")
    ddp_in.add_argument("--profile", default="denso_rh850_inline_unidentified")
    ddp_in.add_argument("--family", default="Denso RH850 inline (draft)")
    ddp_in.add_argument("--provenance", default="Local user-supplied dump inline descriptor scan (unreviewed, unnamed)")
    ddp_in.add_argument("--title", help="optional draft XDF title")
    ddp_in.add_argument("--max-tables", type=int, default=512)
    ddp_in.add_argument("--out", help="destination .xdf path (defaults to research folder)")
    ddp_in.add_argument("--install-to-user-xdfs", action="store_true")
    ddp_in.add_argument("--force", action="store_true")

    wcp = commands.add_parser(
        "winols-csv",
        help="WinOLS semicolon map-list CSV <-> TunerPro 1.60 XDF inspection and conversion",
    )
    wcp_sub = wcp.add_subparsers(dest="wc_action", required=True)
    wcp_in = wcp_sub.add_parser("inspect", help="inspect a local WinOLS map-list CSV")
    wcp_in.add_argument("path", help="local .csv path")
    wcp_in.add_argument("--search", help="optional substring filter")
    wcp_in.add_argument("--folder", help="optional exact FolderName filter")
    wcp_xdf = wcp_sub.add_parser("to-xdf", help="convert a WinOLS map-list CSV to draft TunerPro 1.60 .xdf")
    wcp_xdf.add_argument("path", help="local .csv path")
    wcp_xdf.add_argument("--base-offset", default="0", help="ECU base address subtracted from addresses (hex/dec)")
    wcp_xdf.add_argument("--search", help="optional substring filter")
    wcp_xdf.add_argument("--folder", help="optional FolderName filter")
    wcp_xdf.add_argument("--title", help="optional XDF title")
    wcp_xdf.add_argument("--max-items", type=int, default=2000, help="max items exported")
    wcp_xdf.add_argument("--out", help="destination .xdf path")
    wcp_xdf.add_argument("--install-to-user-xdfs", action="store_true", help="write into ~/.guzzionboard/xdfs/")
    wcp_xdf.add_argument("--force", action="store_true", help="overwrite existing .xdf")
    wcp_csv = wcp_sub.add_parser("from-xdf", help="export a local TunerPro .xdf to WinOLS map-list CSV")
    wcp_csv.add_argument("path", help="local .xdf path")
    wcp_csv.add_argument("--out", help="destination .csv path")
    wcp_csv.add_argument("--force", action="store_true", help="overwrite existing .csv")

    xtp = commands.add_parser(
        "xdf-tools",
        help="local XDF audit, decrypt, structural diff, byte-exact relocator, and SUM1.0 verify",
    )
    xtp_sub = xtp.add_subparsers(dest="xt_action", required=True)
    xtp_au = xtp_sub.add_parser("audit", help="audit a local .xdf (optionally against a binary image)")
    xtp_au.add_argument("path", help="local .xdf path")
    xtp_au.add_argument("--image", help="optional .bin image path")
    xtp_au.add_argument("--address-base", default="0", help="base offset when checking against image (hex/dec)")
    xtp_di = xtp_sub.add_parser("decrypt-inspect", help="check whether a local .xdf is plain XML or encrypted")
    xtp_di.add_argument("path", help="local .xdf path")
    xtp_de = xtp_sub.add_parser("decrypt", help="decrypt an encrypted .xdf into a new file")
    xtp_de.add_argument("path", help="local encrypted .xdf path")
    xtp_de.add_argument("--password", help="optional custom password (defaults to built-in public seed)")
    xtp_de.add_argument("--out", help="destination .xdf path")
    xtp_de.add_argument("--install-to-user-xdfs", action="store_true", help="write into ~/.guzzionboard/xdfs/")
    xtp_de.add_argument("--force", action="store_true", help="overwrite existing .xdf")
    xtp_df = xtp_sub.add_parser("diff", help="structurally diff two local .xdf files")
    xtp_df.add_argument("path", help="left .xdf path")
    xtp_df.add_argument("other_path", help="right .xdf path")
    xtp_df.add_argument("--limit", type=int, default=500, help="max items listed per category")
    xtp_rl = xtp_sub.add_parser("relocate", help="relocate unique byte-exact XDF tables to another ROM image")
    xtp_rl.add_argument("path", help="source .xdf path")
    xtp_rl.add_argument("source_image", help="source .bin image matching the XDF")
    xtp_rl.add_argument("target_image", help="target .bin image to search")
    xtp_rl.add_argument("--source-base", default="0", help="source base offset (hex/dec)")
    xtp_rl.add_argument("--target-base", default="0", help="target base offset (hex/dec)")
    xtp_rl.add_argument("--min-bytes", type=int, default=16, help="minimum table payload bytes (4..4096)")
    xtp_rl.add_argument("--min-distinct-bytes", type=int, default=4, help="minimum distinct byte values (1..256)")
    xtp_rl.add_argument("--export-xdf", action="store_true", help="emit review-only draft .xdf of unique hits")
    xtp_rl.add_argument("--out", help="destination .xdf path")
    xtp_rl.add_argument("--install-to-user-xdfs", action="store_true", help="write into ~/.guzzionboard/xdfs/")
    xtp_rl.add_argument("--force", action="store_true", help="overwrite existing .xdf")
    xtp_sm = xtp_sub.add_parser("verify-sum10", help="verify TunerPro SUM1.0 / TWOSCOMP1.0 / ONESCOMP1.0 range")
    xtp_sm.add_argument("image", help="local .bin image path")
    xtp_sm.add_argument("--data-start", required=True, help="inclusive start offset (hex/dec)")
    xtp_sm.add_argument("--data-end", required=True, help="inclusive end offset (hex/dec)")
    xtp_sm.add_argument("--store-address", required=True, help="stored checksum offset (hex/dec)")
    xtp_sm.add_argument("--data-size-bits", type=int, default=16)
    xtp_sm.add_argument("--store-size-bits", type=int, default=16)
    xtp_sm.add_argument("--little-endian", action="store_true")
    xtp_sm.add_argument("--mode", default="sum", choices=["sum", "twos", "ones"])
    xtp_ev = xtp_sub.add_parser("export-values", help="render calibrated table and constant values for .xdf + .bin to CSV")
    xtp_ev.add_argument("path", help="local .xdf path (plain or encrypted)")
    xtp_ev.add_argument("image", help="local .bin image path")
    xtp_ev.add_argument("--address-base", default="0", help="optional image base offset (hex/dec)")
    xtp_ev.add_argument("--table", help="optional single table title or id to export as a plain 2D grid")
    xtp_ev.add_argument("--no-constants", action="store_true", help="omit the constants section in multi-table CSV")
    xtp_ev.add_argument("--tag", default="values", help="filename tag for default research output")
    xtp_ev.add_argument("--out", help="destination .csv path (defaults to research folder)")
    xtp_ev.add_argument("--force", action="store_true", help="overwrite existing .csv file")
    xtp_di = xtp_sub.add_parser("diff-images", help="compare two equal-size .bin images through a local .xdf")
    xtp_di.add_argument("path", help="local .xdf path (plain or encrypted)")
    xtp_di.add_argument("source_image", help="stock/before .bin path")
    xtp_di.add_argument("target_image", help="edited/after .bin path")
    xtp_di.add_argument("--address-base", help="optional image base offset override (hex/dec)")
    xtp_vc = xtp_sub.add_parser("verify-checksums", help="verify declared <XDFCHECKSUM>/<REGION> entries against a .bin")
    xtp_vc.add_argument("path", help="local .xdf path (plain or encrypted)")
    xtp_vc.add_argument("image", help="local .bin image path")
    xtp_vc.add_argument("--endian", choices=["little", "big"], help="explicit byte order (never guessed from XDF)")
    xtp_vc.add_argument("--data-size-bits", type=int, choices=[8, 16, 32], help="override element width when omitted by <REGION>")
    xtp_vc.add_argument("--address-base", default="0", help="optional image base offset (hex/dec)")
    xtp_mg = xtp_sub.add_parser("merge", help="merge an overlay .xdf into a base .xdf without overwriting either input")
    xtp_mg.add_argument("path", help="base local .xdf path (plain or encrypted)")
    xtp_mg.add_argument("other_path", help="overlay local .xdf path (plain or encrypted)")
    xtp_mg.add_argument("--on-conflict", default="skip", choices=["skip", "replace", "rename", "error"])
    xtp_mg.add_argument("--title", help="optional merged <deftitle>")
    xtp_mg.add_argument("--install", action="store_true", help="install merged XDF into user library")
    xtp_mg.add_argument("--out", help="destination .xdf path (defaults to research folder)")
    xtp_mg.add_argument("--force", action="store_true", help="overwrite existing output")
    xtp_rc = xtp_sub.add_parser("repair-checksums", help="recalculate disjoint stock SUM1.0/TWOSCOMP1.0/ONESCOMP1.0 <XDFCHECKSUM> regions")
    xtp_rc.add_argument("path", help="local .xdf path (plain or encrypted)")
    xtp_rc.add_argument("image", help="local .bin image path")
    xtp_rc.add_argument("--endian", required=True, choices=["little", "big"], help="explicit byte order (never guessed)")
    xtp_rc.add_argument("--data-size-bits", type=int, choices=[8, 16, 32], help="override element width when omitted by <REGION>")
    xtp_rc.add_argument("--address-base", default="0", help="optional image base offset (hex/dec)")
    xtp_rc.add_argument("--dry-run", action="store_true", help="compute without writing an output file")
    xtp_rc.add_argument("--expected-image-sha256", help="required when writing (matches source image SHA-256)")
    xtp_rc.add_argument("--confirm", help="must be 'REPAIR RESEARCH XDF CHECKSUM' when writing")
    xtp_rc.add_argument("--out", help="destination .bin path (defaults to research folder)")
    xtp_rc.add_argument("--force", action="store_true", help="overwrite existing output")

    bpp = commands.add_parser(
        "bin-patch",
        help="create, inspect, preview-apply, or apply gob-json/IPS/IPS32 binary patches",
    )
    bpp_sub = bpp.add_subparsers(dest="bp_action", required=True)
    bpp_cr = bpp_sub.add_parser("create", help="create a binary patch between source and target images")
    bpp_cr.add_argument("path", help="source .bin path")
    bpp_cr.add_argument("other_path", help="target .bin path")
    bpp_cr.add_argument("--format", default="gob-json", choices=["gob-json", "ips", "ips32", "bps", "xdf-patch"])
    bpp_cr.add_argument("--note", default="", help="optional note (gob-json)")
    bpp_cr.add_argument("--out", help="destination patch path")
    bpp_cr.add_argument("--force", action="store_true", help="overwrite existing patch")
    bpp_in = bpp_sub.add_parser("inspect", help="inspect a local patch file")
    bpp_in.add_argument("patch_path", help="local patch path")
    bpp_in.add_argument("--patch-index", type=int, help="0-based <XDFPATCH> index when XDF has multiple patches")
    bpp_in.add_argument("--patch-name", help="exact <XDFPATCH> title when XDF has multiple patches")
    bpp_pv = bpp_sub.add_parser("preview-apply", help="dry-run applying a patch in memory")
    bpp_pv.add_argument("path", help="source .bin path")
    bpp_pv.add_argument("patch_path", help="local patch path")
    bpp_pv.add_argument("--reverse", action="store_true", help="reverse a gob-json or xdf-patch")
    bpp_pv.add_argument("--patch-index", type=int, help="0-based <XDFPATCH> index when XDF has multiple patches")
    bpp_pv.add_argument("--patch-name", help="exact <XDFPATCH> title when XDF has multiple patches")
    bpp_ap = bpp_sub.add_parser("apply", help="apply a patch and write a new research copy")
    bpp_ap.add_argument("path", help="source .bin path")
    bpp_ap.add_argument("patch_path", help="local patch path")
    bpp_ap.add_argument("--expected-source-sha256", required=True)
    bpp_ap.add_argument("--expected-output-sha256", required=True)
    bpp_ap.add_argument("--confirm", required=True, help="must be 'APPLY RESEARCH BINARY PATCH'")
    bpp_ap.add_argument("--reverse", action="store_true", help="reverse a gob-json or xdf-patch")
    bpp_ap.add_argument("--patch-index", type=int, help="0-based <XDFPATCH> index when XDF has multiple patches")
    bpp_ap.add_argument("--patch-name", help="exact <XDFPATCH> title when XDF has multiple patches")
    bpp_ap.add_argument("--out", help="destination .bin path (defaults to research folder)")
    bpp_ap.add_argument("--force", action="store_true", help="overwrite existing output")

    oep = commands.add_parser(
        "offline-editors",
        help="list all offline tune-file editors or auto-detect which editor matches a local file",
    )
    oep_sub = oep.add_subparsers(dest="oe_action", required=True)
    oep_sub.add_parser("list", help="print the unified OEM, aftermarket, and utility offline editor catalog")
    oep_det = oep_sub.add_parser("detect", help="read-only auto-detect matching offline editor(s) for a local file")
    oep_det.add_argument("path", help="local tune/firmware/XML file path")

    ec = commands.add_parser(
        "ecu-checksum",
        help="offline multi-brand ECU image checksum list, inspect, verify, or opt-in repair",
    )
    ec_sub = ec.add_subparsers(dest="ec_action", required=True)

    ec_sub.add_parser("list", help="list registered in-image, verify-only, and program-frame checksum families")

    ec_inspect = ec_sub.add_parser(
        "inspect",
        help="inspect a local ECU image (raw .bin, TuneECU .hex, or Centurion .ori) without writing",
    )
    ec_inspect.add_argument("path", help="local image path")
    ec_inspect.add_argument("--family", default="auto", help="checksum family id (default: auto)")
    ec_inspect.add_argument(
        "--repair-mode",
        default="update",
        choices=("update", "keep"),
        help="repair proposal mode ('keep' is explicit opt-in for --family bosch_mg1 only)",
    )

    ec_verify = ec_sub.add_parser(
        "verify",
        help="verify a local ECU image (exit 0 when matched and all checksums pass, 1 otherwise)",
    )
    ec_verify.add_argument("path", help="local image path")
    ec_verify.add_argument("--family", default="auto", help="checksum family id (default: auto)")

    ec_repair = ec_sub.add_parser(
        "repair",
        help="write a checksum-repaired offline copy for an explicit repairable family (never in place)",
    )
    ec_repair.add_argument("path", help="source local image path")
    ec_repair.add_argument("--family", required=True, help="explicit repairable checksum family id")
    ec_repair.add_argument("--out", required=True, help="destination file path (must differ from source)")
    ec_repair.add_argument(
        "--repair-mode",
        default="update",
        choices=("update", "keep"),
        help="repair mode ('keep' is explicit opt-in for --family bosch_mg1 only)",
    )
    ec_repair.add_argument("--manifest", help="optional destination JSON manifest path")
    ec_repair.add_argument("--expected-source-sha256", help="pin expected SHA-256 of source file")
    ec_repair.add_argument("--force", action="store_true", help="overwrite existing --out/--manifest")
    return parser


def _run_ecu_checksum(args: argparse.Namespace) -> int:
    import hashlib
    import json
    import os
    from pathlib import Path
    from typing import Any

    from . import ecu_image_checksums as cs
    from .ecu_tune import _read_stable
    from .triumph_keihin_tune import _write_output

    if args.ec_action == "list":
        payload: dict[str, Any] = {
            "families": list(cs.VERIFIERS),
            "verify_only_families": list(cs.VERIFY_ONLY),
            "program_frame_checks": list(cs.PROGRAM_FRAME_CHECKS),
            "repair_modes": {"bosch_mg1": list(cs.BOSCH_MG1_REPAIR_MODES)},
            "metadata": cs.ALGORITHM_METADATA,
        }
        print(json.dumps(payload, indent=2, ensure_ascii=True))
        return 0

    try:
        abs_src = os.path.abspath(args.path)
        family = str(args.family or "auto").strip()
        repair_mode = str(getattr(args, "repair_mode", "update") or "update").strip()

        if args.ec_action == "repair":
            if family in cs.VERIFY_ONLY:
                raise ValueError(f"{family} is verify-only; checksum repair is not supported")
            if not family or family == "auto" or family not in cs.REPAIRERS:
                raise ValueError(f"an explicit repairable --family is required (got {family!r})")

        data = _read_stable(Path(abs_src))
        src_sha = hashlib.sha256(data).hexdigest()
        matches = cs.inspect_and_propose(data, algorithm=family, repair_mode=repair_mode)

        if args.ec_action in ("inspect", "verify"):
            out_payload: dict[str, Any] = {
                "writes_file": False,
                "source": {"path": abs_src, "sha256": src_sha, "bytes": len(data)},
                "families": list(cs.VERIFIERS),
                "verify_only_families": list(cs.VERIFY_ONLY),
                "matches": matches,
            }
            print(json.dumps(out_payload, indent=2, ensure_ascii=True))
            if args.ec_action == "verify":
                return 0 if matches and all(m.get("ok") for m in matches) else 1
            return 0

        expected = args.expected_source_sha256
        if expected is not None and expected.strip().lower() != src_sha:
            raise ValueError("source image SHA-256 mismatch; inspect the image again")

        match = next((m for m in matches if m["family"] == family), None)
        if match is None or not match.get("repaired_ok") or not match.get("output_sha256"):
            detail = match.get("repair_error") if match else None
            msg = (
                f"image is not recognised as repairable {family}: {detail}"
                if detail
                else f"image is not recognised as repairable {family}"
            )
            raise ValueError(msg)
        if not match.get("byte_changes"):
            raise ValueError(f"image already satisfies {family} checksum; no repair needed")

        abs_out = os.path.abspath(args.out)
        real_src = os.path.realpath(abs_src)
        real_out = os.path.realpath(abs_out)
        if real_out == real_src:
            raise ValueError("refusing to overwrite the source image in place")

        dst = Path(abs_out)
        man: Path | None = None
        if args.manifest is not None:
            abs_man = os.path.abspath(args.manifest)
            real_man = os.path.realpath(abs_man)
            if real_man in (real_src, real_out):
                raise ValueError("--manifest must differ from both source and --out")
            man = Path(abs_man)
            if man.is_symlink():
                raise ValueError(f"refusing to write manifest through symlink: {man}")
            if man.exists() and man.is_dir():
                raise ValueError(f"manifest path is a directory: {man}")
            if not args.force and man.exists():
                raise ValueError(f"manifest path already exists: {man}")

        repaired = cs.repair_with_mode(family, data, repair_mode)
        out_hash = hashlib.sha256(repaired).hexdigest()
        if out_hash != match["output_sha256"]:
            raise ValueError("repaired output verification failed")

        manifest: dict[str, Any] = {
            "schema": "guzzionboard.ecu-checksum-repair/v1",
            "research_only": True,
            "flash_ready": False,
            "family": family,
            "label": match["label"],
            "tested": match["tested"],
            "warning": f"Not flash-ready: {match['caveat']}",
            "source": {"path": abs_src, "sha256": src_sha, "bytes": len(data)},
            "byte_changes": match["byte_changes"],
            "output_sha256": out_hash,
            "upstream_source": match["source"],
        }
        if family == "bosch_mg1":
            manifest["repair_mode"] = repair_mode

        dst.parent.mkdir(parents=True, exist_ok=True)
        _write_output(dst, repaired, force=args.force)

        result: dict[str, Any] = {
            "writes_file": True,
            "output_path": str(dst),
            "manifest": manifest,
        }
        if man is not None:
            man.parent.mkdir(parents=True, exist_ok=True)
            _write_output(
                man,
                (json.dumps(manifest, indent=2, ensure_ascii=True) + "\n").encode("utf-8"),
                force=args.force,
            )
            result["manifest_path"] = str(man)
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    except (ValueError, OSError) as exc:
        print(f"ECU checksum command failed: {exc}", file=sys.stderr)
        return 2


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.command == "inspect-ecu-tune":
        import json

        from .ecu_tune import inspect_ecu_tune

        try:
            result = inspect_ecu_tune(args.path, args.component_id)
        except (ValueError, OSError) as exc:
            print(f"Calibration inspection failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "triumph-hex":
        import json
        import os

        from . import triumph_keihin_tune as tkt

        abs_path = os.path.abspath(args.path)
        try:
            if args.triumph_action == "inspect":
                if args.text:
                    from pathlib import Path

                    from .ecu_tune import _read_stable
                    from .xdfs.triumph import triumph_keihin as tk

                    print(tk.format_report(tk.read_image(_read_stable(Path(abs_path)), abs_path)))
                    return 0
                result = tkt.inspect_triumph_hex(abs_path, args.table)
            elif args.triumph_action == "verify":
                result = tkt.verify_triumph_hex(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["checksums"]["ok"] else 1
            elif args.triumph_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = tkt.preview_triumph_hex_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_source_derived_scalars=args.allow_source_derived_scalars,
                    )
                else:
                    result = tkt.write_triumph_hex_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_source_derived_scalars=args.allow_source_derived_scalars,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = tkt.export_triumph_xdf(
                    abs_path,
                    output_dir=os.path.abspath(args.output_dir),
                    title=args.title,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Triumph .hex command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "m3c-tpi":
        import json
        import os

        from . import m3c_tpi as m3c
        from . import m3c_tpi_tune as mt

        abs_path = os.path.abspath(args.path)
        try:
            if args.m3c_action == "inspect":
                result = mt.inspect_m3c_tpi(abs_path, args.map_name)
                if args.text:
                    print(m3c.format_report(result))
                    return 0
            elif args.m3c_action == "verify":
                result = mt.verify_m3c_tpi(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.m3c_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = mt.preview_m3c_tpi_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        limit_range=args.limit_range,
                    )
                else:
                    result = mt.write_m3c_tpi_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        limit_range=args.limit_range,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = mt.export_m3c_tpi_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"M3C TPI command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "suzuki-denso":
        import json
        import os

        from . import suzuki_denso as sd_mod
        from . import suzuki_denso_tune as sdt

        abs_path = os.path.abspath(args.path)
        try:
            if args.suzuki_action == "inspect":
                result = sdt.inspect_suzuki_denso(abs_path, args.map_name)
                if args.text:
                    print(sd_mod.format_report(result))
                    return 0
            elif args.suzuki_action == "verify":
                result = sdt.verify_suzuki_denso(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.suzuki_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = sdt.preview_suzuki_denso_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = sdt.write_suzuki_denso_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = sdt.export_suzuki_denso_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    all_maps=args.all_maps,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Suzuki Denso command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "suzuki-denso-sh":
        import json
        import os

        from . import suzuki_denso_sh as sds_mod
        from . import suzuki_denso_sh_tune as sdst

        abs_path = os.path.abspath(args.path)
        try:
            if args.suzuki_sh_action == "inspect":
                result = sdst.inspect_suzuki_denso_sh(abs_path, args.map_name)
                if args.text:
                    print(sds_mod.format_report(result))
                    return 0
            elif args.suzuki_sh_action == "verify":
                result = sdst.verify_suzuki_denso_sh(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.suzuki_sh_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = sdst.preview_suzuki_denso_sh_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = sdst.write_suzuki_denso_sh_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = sdst.export_suzuki_denso_sh_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    all_maps=args.all_maps,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Suzuki Denso SH command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "suzuki-denso-rh850":
        import json
        import os

        from . import suzuki_denso_rh850 as sdr_mod
        from . import suzuki_denso_rh850_tune as sdrt

        abs_path = os.path.abspath(args.path)
        try:
            if args.suzuki_rh850_action == "inspect":
                result = sdrt.inspect_suzuki_denso_rh850(abs_path, args.map_name)
                if args.text:
                    print(sdr_mod.format_report(result))
                    return 0
            elif args.suzuki_rh850_action == "verify":
                result = sdrt.verify_suzuki_denso_rh850(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.suzuki_rh850_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = sdrt.preview_suzuki_denso_rh850_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = sdrt.write_suzuki_denso_rh850_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = sdrt.export_suzuki_denso_rh850_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    all_maps=args.all_maps,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Suzuki Denso RH850 command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "yamaha-denso-rh850":
        import json
        import os

        from . import yamaha_denso_rh850 as ydr_mod
        from . import yamaha_denso_rh850_tune as ydrt

        abs_path = os.path.abspath(args.path)
        try:
            if args.yamaha_rh850_action == "inspect":
                result = ydrt.inspect_yamaha_denso_rh850(abs_path, args.map_name)
                if args.text:
                    print(ydr_mod.format_report(result))
                    return 0
            elif args.yamaha_rh850_action == "verify":
                result = ydrt.verify_yamaha_denso_rh850(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.yamaha_rh850_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = ydrt.preview_yamaha_denso_rh850_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = ydrt.write_yamaha_denso_rh850_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = ydrt.export_yamaha_denso_rh850_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    all_maps=args.all_maps,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Yamaha Denso RH850 command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "honda-shindengen":
        import json
        import os

        from . import honda_shindengen as hs_mod
        from . import honda_shindengen_tune as hst

        abs_path = os.path.abspath(args.path)
        try:
            if args.honda_shindengen_action == "inspect":
                result = hst.inspect_honda_shindengen(abs_path, args.map_name)
                if args.text:
                    print(hs_mod.format_report(result))
                    return 0
            elif args.honda_shindengen_action == "verify":
                result = hst.verify_honda_shindengen(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.honda_shindengen_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = hst.preview_honda_shindengen_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = hst.write_honda_shindengen_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = hst.export_honda_shindengen_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    all_maps=args.all_maps,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Honda Shindengen command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "honda-keihin-k64":
        import json
        import os

        from . import honda_keihin_k64 as hk64_mod
        from . import honda_keihin_k64_tune as hk64t

        abs_path = os.path.abspath(args.path)
        try:
            if args.honda_keihin_k64_action == "inspect":
                result = hk64t.inspect_honda_keihin_k64(abs_path, args.map_name)
                if args.text:
                    print(hk64_mod.format_report(result))
                    return 0
            elif args.honda_keihin_k64_action == "verify":
                result = hk64t.verify_honda_keihin_k64(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.honda_keihin_k64_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = hk64t.preview_honda_keihin_k64_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = hk64t.write_honda_keihin_k64_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = hk64t.export_honda_keihin_k64_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Honda Keihin K64 command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "honda-keihin-mkf":
        import json
        import os

        from . import honda_keihin_mkf as hmkf_mod
        from . import honda_keihin_mkf_tune as hmkft

        abs_path = os.path.abspath(args.path)
        try:
            if args.honda_keihin_mkf_action == "inspect":
                result = hmkft.inspect_honda_keihin_mkf(abs_path, args.map_name)
                if args.text:
                    print(hmkf_mod.format_report(result))
                    return 0
            elif args.honda_keihin_mkf_action == "verify":
                result = hmkft.verify_honda_keihin_mkf(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.honda_keihin_mkf_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = hmkft.preview_honda_keihin_mkf_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = hmkft.write_honda_keihin_mkf_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = hmkft.export_honda_keihin_mkf_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Honda Keihin MKF command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "honda-keihin-mge":
        import json
        import os

        from . import honda_keihin_mge as hmge_mod
        from . import honda_keihin_mge_tune as hmget

        abs_path = os.path.abspath(args.path)
        try:
            if args.honda_keihin_mge_action == "inspect":
                result = hmget.inspect_honda_keihin_mge(abs_path, map_name=args.map_name)
                if args.text:
                    print(hmge_mod.format_report(result))
                    return 0
            elif args.honda_keihin_mge_action == "verify":
                result = hmget.verify_honda_keihin_mge(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.honda_keihin_mge_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = hmget.preview_honda_keihin_mge_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = hmget.write_honda_keihin_mge_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = hmget.export_honda_keihin_mge_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Honda Keihin MGE command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "honda-keihin-sc59":
        import json
        import os

        from . import honda_keihin_sc59 as hsc59_mod
        from . import honda_keihin_sc59_tune as hsc59t

        abs_path = os.path.abspath(args.path)
        try:
            if args.honda_keihin_sc59_action == "inspect":
                result = hsc59t.inspect_honda_keihin_sc59(abs_path, map_name=args.map_name)
                if args.text:
                    print(hsc59_mod.format_report(result))
                    return 0
            elif args.honda_keihin_sc59_action == "verify":
                result = hsc59t.verify_honda_keihin_sc59(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.honda_keihin_sc59_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = hsc59t.preview_honda_keihin_sc59_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = hsc59t.write_honda_keihin_sc59_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = hsc59t.export_honda_keihin_sc59_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Honda Keihin SC59 command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "honda-keihin-sc57":
        import json
        import os

        from . import honda_keihin_sc57 as hsc57_mod
        from . import honda_keihin_sc57_tune as hsc57t

        abs_path = os.path.abspath(args.path)
        try:
            if args.honda_keihin_sc57_action == "inspect":
                result = hsc57t.inspect_honda_keihin_sc57(abs_path, map_name=args.map_name)
                if args.text:
                    print(hsc57_mod.format_report(result))
                    return 0
            elif args.honda_keihin_sc57_action == "verify":
                result = hsc57t.verify_honda_keihin_sc57(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.honda_keihin_sc57_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = hsc57t.preview_honda_keihin_sc57_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = hsc57t.write_honda_keihin_sc57_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = hsc57t.export_honda_keihin_sc57_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Honda Keihin SC57 command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "honda-keihin-cbr600rr":
        import json
        import os

        from . import honda_keihin_cbr600rr as hcbr600_mod
        from . import honda_keihin_cbr600rr_tune as hcbr600t

        abs_path = os.path.abspath(args.path)
        try:
            if args.honda_keihin_cbr600rr_action == "inspect":
                result = hcbr600t.inspect_honda_keihin_cbr600rr(abs_path, map_name=args.map_name)
                if args.text:
                    print(hcbr600_mod.format_report(result))
                    return 0
            elif args.honda_keihin_cbr600rr_action == "verify":
                result = hcbr600t.verify_honda_keihin_cbr600rr(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.honda_keihin_cbr600rr_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = hcbr600t.preview_honda_keihin_cbr600rr_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = hcbr600t.write_honda_keihin_cbr600rr_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = hcbr600t.export_honda_keihin_cbr600rr_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Honda Keihin CBR600RR command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "honda-keihin-cb650":
        import json
        import os

        from . import honda_keihin_cb650 as hcb650_mod
        from . import honda_keihin_cb650_tune as hcb650t

        abs_path = os.path.abspath(args.path)
        try:
            if args.honda_keihin_cb650_action == "inspect":
                result = hcb650t.inspect_honda_keihin_cb650(abs_path, map_name=args.map_name)
                if args.text:
                    print(hcb650_mod.format_report(result))
                    return 0
            elif args.honda_keihin_cb650_action == "verify":
                result = hcb650t.verify_honda_keihin_cb650(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.honda_keihin_cb650_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = hcb650t.preview_honda_keihin_cb650_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = hcb650t.write_honda_keihin_cb650_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = hcb650t.export_honda_keihin_cb650_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Honda Keihin CB650 command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "honda-keihin-cb500":
        import json
        import os

        from . import honda_keihin_cb500 as hcb500_mod
        from . import honda_keihin_cb500_tune as hcb500t

        abs_path = os.path.abspath(args.path)
        try:
            if args.honda_keihin_cb500_action == "inspect":
                result = hcb500t.inspect_honda_keihin_cb500(abs_path, map_name=args.map_name)
                if args.text:
                    print(hcb500_mod.format_report(result))
                    return 0
            elif args.honda_keihin_cb500_action == "verify":
                result = hcb500t.verify_honda_keihin_cb500(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.honda_keihin_cb500_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = hcb500t.preview_honda_keihin_cb500_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = hcb500t.write_honda_keihin_cb500_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = hcb500t.export_honda_keihin_cb500_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Honda Keihin CB500 command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "honda-keihin-mfn":
        import json
        import os

        from . import honda_keihin_mfn as hmfn_mod
        from . import honda_keihin_mfn_tune as hmfnt

        abs_path = os.path.abspath(args.path)
        try:
            if args.honda_keihin_mfn_action == "inspect":
                result = hmfnt.inspect_honda_keihin_mfn(abs_path, map_name=args.map_name)
                if args.text:
                    print(hmfn_mod.format_report(result))
                    return 0
            elif args.honda_keihin_mfn_action == "verify":
                result = hmfnt.verify_honda_keihin_mfn(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.honda_keihin_mfn_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = hmfnt.preview_honda_keihin_mfn_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = hmfnt.write_honda_keihin_mfn_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = hmfnt.export_honda_keihin_mfn_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Honda Keihin MFN command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "honda-keihin-mgm":
        import json
        import os

        from . import honda_keihin_mgm as hmgm_mod
        from . import honda_keihin_mgm_tune as hmgmt

        abs_path = os.path.abspath(args.path)
        try:
            if args.honda_keihin_mgm_action == "inspect":
                result = hmgmt.inspect_honda_keihin_mgm(abs_path, map_name=args.map_name)
                if args.text:
                    print(hmgm_mod.format_report(result))
                    return 0
            elif args.honda_keihin_mgm_action == "verify":
                result = hmgmt.verify_honda_keihin_mgm(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.honda_keihin_mgm_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = hmgmt.preview_honda_keihin_mgm_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = hmgmt.write_honda_keihin_mgm_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = hmgmt.export_honda_keihin_mgm_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Honda Keihin MGM command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "honda-keihin-mgj":
        import json
        import os

        from . import honda_keihin_mgj as hmgj_mod
        from . import honda_keihin_mgj_tune as hmgjt

        abs_path = os.path.abspath(args.path)
        try:
            if args.honda_keihin_mgj_action == "inspect":
                result = hmgjt.inspect_honda_keihin_mgj(abs_path, map_name=args.map_name)
                if args.text:
                    print(hmgj_mod.format_report(result))
                    return 0
            elif args.honda_keihin_mgj_action == "verify":
                result = hmgjt.verify_honda_keihin_mgj(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.honda_keihin_mgj_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = hmgjt.preview_honda_keihin_mgj_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = hmgjt.write_honda_keihin_mgj_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = hmgjt.export_honda_keihin_mgj_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Honda Keihin MGJ command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "honda-keihin-men":
        import json
        import os

        from . import honda_keihin_men as hmen_mod
        from . import honda_keihin_men_tune as hment

        abs_path = os.path.abspath(args.path)
        try:
            if args.honda_keihin_men_action == "inspect":
                result = hment.inspect_honda_keihin_men(abs_path, map_name=args.map_name)
                if args.text:
                    print(hmen_mod.format_report(result))
                    return 0
            elif args.honda_keihin_men_action == "verify":
                result = hment.verify_honda_keihin_men(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.honda_keihin_men_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = hment.preview_honda_keihin_men_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = hment.write_honda_keihin_men_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = hment.export_honda_keihin_men_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Honda Keihin MEN command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "honda-keihin-mkh":
        import json
        import os

        from . import honda_keihin_mkh as hmkh_mod
        from . import honda_keihin_mkh_tune as hmkht

        abs_path = os.path.abspath(args.path)
        try:
            if args.honda_keihin_mkh_action == "inspect":
                result = hmkht.inspect_honda_keihin_mkh(abs_path, map_name=args.map_name)
                if args.text:
                    print(hmkh_mod.format_report(result))
                    return 0
            elif args.honda_keihin_mkh_action == "verify":
                result = hmkht.verify_honda_keihin_mkh(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.honda_keihin_mkh_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = hmkht.preview_honda_keihin_mkh_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = hmkht.write_honda_keihin_mkh_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = hmkht.export_honda_keihin_mkh_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Honda Keihin MKH command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command in (
        "honda-keihin-mjm",
        "honda-keihin-k61",
        "honda-keihin-h8c",
        "honda-keihin-m16c",
    ):
        import importlib
        import json
        import os

        fam = args.command.rsplit("-", 1)[1]
        core = importlib.import_module(f".honda_keihin_{fam}", __package__)
        tune = importlib.import_module(f".honda_keihin_{fam}_tune", __package__)
        action = getattr(args, f"honda_keihin_{fam}_action")
        abs_path = os.path.abspath(args.path)
        try:
            if action == "inspect":
                result = getattr(tune, f"inspect_honda_keihin_{fam}")(
                    abs_path, map_name=args.map_name
                )
                if args.text:
                    print(core.format_report(result))
                    return 0
            elif action == "verify":
                result = getattr(tune, f"verify_honda_keihin_{fam}")(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = getattr(tune, f"preview_honda_keihin_{fam}_build")(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = getattr(tune, f"write_honda_keihin_{fam}_file")(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = getattr(tune, f"export_honda_keihin_{fam}_xdf")(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Honda Keihin {fam.upper()} command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "harley-delphi":
        import json
        import os

        from . import harley_delphi as hd_mod
        from . import harley_delphi_tune as hdt

        abs_path = os.path.abspath(args.path)
        try:
            if args.harley_delphi_action == "inspect":
                result = hdt.inspect_harley_delphi(abs_path, args.map_name)
                if args.text:
                    print(hd_mod.format_report(result))
                    return 0
            elif args.harley_delphi_action == "verify":
                result = hdt.verify_harley_delphi(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.harley_delphi_action == "extract-raw":
                result = hdt.extract_harley_delphi_raw(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    force=args.force,
                )
            elif args.harley_delphi_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = hdt.preview_harley_delphi_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = hdt.write_harley_delphi_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = hdt.export_harley_delphi_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Harley Delphi command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "ktm-hex":
        import json
        import os

        from . import ktm_keihin as kk_mod
        from . import ktm_keihin_tune as kkt

        abs_path = os.path.abspath(args.path)
        try:
            if args.ktm_action == "inspect":
                result = kkt.inspect_ktm_hex(abs_path, args.map_name)
                if args.text:
                    print(kk_mod.format_report(result))
                    return 0
            elif args.ktm_action == "verify":
                result = kkt.verify_ktm_hex(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.ktm_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = kkt.preview_ktm_hex_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = kkt.write_ktm_hex_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = kkt.export_ktm_xdf(
                    abs_path,
                    output_dir=os.path.abspath(args.out_dir),
                    title=args.title,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"KTM Keihin command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "sagem-hex":
        import json
        import os

        from . import sagem_tuneecu as st_mod
        from . import sagem_tuneecu_tune as stt

        abs_path = os.path.abspath(args.path)
        try:
            if args.sagem_action == "inspect":
                result = stt.inspect_sagem_hex(abs_path, args.map_name)
                if args.text:
                    print(st_mod.format_report(result))
                    return 0
            elif args.sagem_action == "verify":
                result = stt.verify_sagem_hex(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.sagem_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = stt.preview_sagem_hex_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = stt.write_sagem_hex_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = stt.export_sagem_xdf(
                    abs_path,
                    output_dir=os.path.abspath(args.out_dir),
                    title=args.title,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Sagem TuneECU command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "delphi-mt05":
        import json
        import os

        from . import delphi_mt05 as mt05_mod
        from . import delphi_mt05_tune as dmt

        abs_path = os.path.abspath(args.path)
        try:
            if args.mt05_action == "inspect":
                result = dmt.inspect_delphi_mt05(abs_path, args.map_name)
                if args.text:
                    print(mt05_mod.format_report(result))
                    return 0
            elif args.mt05_action == "verify":
                result = dmt.verify_delphi_mt05(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.mt05_action == "build":
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                if args.out is None:
                    result, _ = dmt.preview_delphi_mt05_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = dmt.write_delphi_mt05_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = dmt.export_delphi_mt05_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out),
                    title=args.title,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Delphi MT05.2 command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "aracer-amx":
        import json
        import os

        from . import aracer_amx as amx_mod
        from . import aracer_amx_tune as amxt

        try:
            k1 = os.environ.get(args.key1_env) if args.key1_env else None
            k2 = os.environ.get(args.key2_env) if args.key2_env else None
            if args.key_file:
                with open(os.path.abspath(args.key_file), encoding="utf-8") as kfh:
                    kd = json.load(kfh)
                if not isinstance(kd, dict):
                    raise ValueError("key file must be a JSON object with key1 and key2")
                k1 = kd.get("key1")
                k2 = kd.get("key2")
            cf = os.path.abspath(args.control_file) if args.control_file else None
            if args.amx_action == "inspect":
                sd = os.path.abspath(args.scale_data) if args.scale_data else None
                result = amxt.inspect_aracer_amx(
                    os.path.abspath(args.path),
                    table=args.table,
                    control_file=cf,
                    scale_data=sd,
                    key1=k1,
                    key2=k2,
                )
                if args.text:
                    print(amx_mod.format_report(result))
                    return 0
            elif args.amx_action == "verify":
                sd = os.path.abspath(args.scale_data) if args.scale_data else None
                result = amxt.verify_aracer_amx(
                    os.path.abspath(args.path),
                    control_file=cf,
                    scale_data=sd,
                    key1=k1,
                    key2=k2,
                )
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.amx_action == "diff":
                result = amxt.diff_aracer_amx(
                    os.path.abspath(args.path_a),
                    os.path.abspath(args.path_b),
                    control_file=cf,
                    key1=k1,
                    key2=k2,
                )
            else:
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                abs_path = os.path.abspath(args.path)
                if args.out is None:
                    result, _ = amxt.preview_aracer_amx_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        control_file=cf,
                        key1=k1,
                        key2=k2,
                        last_save_time=args.last_save_time,
                    )
                else:
                    result = amxt.write_aracer_amx_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        control_file=cf,
                        key1=k1,
                        key2=k2,
                        last_save_time=args.last_save_time,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
        except (ValueError, OSError) as exc:
            print(f"aRacer AMX command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "fardriver-heb":
        import json
        import os

        from . import fardriver_heb as fd_mod
        from . import fardriver_heb_tune as fdt

        try:
            fp = os.path.abspath(args.factory_path) if getattr(args, "factory_path", None) else None
            if args.fd_action == "inspect":
                result = fdt.inspect_fardriver_heb(
                    os.path.abspath(args.path),
                    kind=args.kind,
                    editable_only=args.editable_only,
                    factory_path=fp,
                )
                if args.text:
                    print(fd_mod.format_report(result))
                    return 0
            elif args.fd_action == "verify":
                result = fdt.verify_fardriver_heb(os.path.abspath(args.path), factory_path=fp)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.fd_action == "diff":
                result = fdt.diff_fardriver_heb(
                    os.path.abspath(args.path_a), os.path.abspath(args.path_b)
                )
            else:
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                abs_path = os.path.abspath(args.path)
                if args.out is None:
                    result, _ = fdt.preview_fardriver_heb_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        factory_path=fp,
                        allow_untested_firmware=args.allow_untested_firmware,
                    )
                else:
                    result = fdt.write_fardriver_heb_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        factory_path=fp,
                        allow_untested_firmware=args.allow_untested_firmware,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
        except (ValueError, OSError) as exc:
            print(f"FarDriver HEB command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "votol-ini":
        import json
        import os

        from . import votol_ini as vt_mod
        from . import votol_ini_tune as vit

        try:
            fp = os.path.abspath(args.factory_path) if getattr(args, "factory_path", None) else None
            if args.vt_action == "inspect":
                result = vit.inspect_votol_ini(
                    os.path.abspath(args.path),
                    group=args.group,
                    editable_only=args.editable_only,
                    include_ports=args.include_ports,
                    factory_path=fp,
                )
                if args.text:
                    print(vt_mod.format_report(result))
                    return 0
            elif args.vt_action == "verify":
                result = vit.verify_votol_ini(os.path.abspath(args.path), factory_path=fp)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            elif args.vt_action == "diff":
                result = vit.diff_votol_ini(
                    os.path.abspath(args.path_a), os.path.abspath(args.path_b)
                )
            else:
                raw_spec = args.edits
                if os.path.isfile(raw_spec):
                    with open(raw_spec, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(raw_spec)
                abs_path = os.path.abspath(args.path)
                if args.out is None:
                    result, _ = vit.preview_votol_ini_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        factory_path=fp,
                    )
                else:
                    result = vit.write_votol_ini_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        factory_path=fp,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
        except (ValueError, OSError) as exc:
            print(f"VOTOL INI command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "vesc-xml":
        import json
        import os

        from . import vesc_xml as vx_mod
        from . import vesc_xml_tune as vxt

        try:
            sp = os.path.abspath(args.schema_path) if getattr(args, "schema_path", None) else None
            fp = os.path.abspath(args.factory_path) if getattr(args, "factory_path", None) else None
            if args.vx_action == "inspect":
                result = vxt.inspect_vesc_xml_file(
                    os.path.abspath(args.path),
                    group=args.group,
                    editable_only=args.editable_only,
                    schema_path=sp,
                    factory_path=fp,
                )
                if args.text:
                    print(vx_mod.format_inspect_text(result))
                    return 0
            elif args.vx_action == "verify":
                result = vxt.verify_vesc_xml_file(
                    os.path.abspath(args.path), schema_path=sp, factory_path=fp
                )
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["ok"] else 1
            elif args.vx_action == "diff":
                result = vxt.diff_vesc_xml_files(
                    os.path.abspath(args.path_a), os.path.abspath(args.path_b)
                )
            else:
                edits = vx_mod.load_edits_arg(args.edits)
                abs_path = os.path.abspath(args.path)
                if args.out is None:
                    result, _ = vxt.preview_vesc_xml_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        schema_path=sp,
                        factory_path=fp,
                    )
                else:
                    result = vxt.write_vesc_xml_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        schema_path=sp,
                        factory_path=fp,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
        except (ValueError, OSError) as exc:
            print(f"VESC XML command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "tunerstudio-msq":
        import json
        import os

        from . import tunerstudio_msq as tm_mod
        from . import tunerstudio_msq_tune as tmt

        try:
            ip = os.path.abspath(args.ini_path) if getattr(args, "ini_path", None) else None
            if args.msq_action == "inspect":
                result = tmt.inspect_msq_file(
                    os.path.abspath(args.path),
                    constant_name=args.constant_name,
                    page=args.page,
                    kind=args.kind,
                    editable_only=args.editable_only,
                    ini_path=ip,
                )
                if args.text:
                    print(tm_mod.format_inspect_text(result))
                    return 0
            elif args.msq_action == "verify":
                result = tmt.verify_msq_file(os.path.abspath(args.path), ini_path=ip)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["ok"] else 1
            elif args.msq_action == "diff":
                result = tmt.diff_msq_files(
                    os.path.abspath(args.path_a), os.path.abspath(args.path_b)
                )
            else:
                edits = tm_mod.load_edits_arg(args.edits)
                abs_path = os.path.abspath(args.path)
                if args.out is None:
                    result, _ = tmt.preview_msq_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        ini_path=ip,
                    )
                else:
                    result = tmt.write_msq_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        ini_path=ip,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
        except (ValueError, OSError) as exc:
            print(f"TunerStudio MSQ command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "bazzaz-zfm":
        import json
        import os

        from . import bazzaz_zfm as bz_mod
        from . import bazzaz_zfm_tune as bzt

        try:
            if args.bz_action == "inspect":
                result = bzt.inspect_zfm_file(
                    os.path.abspath(args.path),
                    include_grid=not args.no_grid,
                    outlier_threshold=args.outlier_threshold,
                )
                if args.text:
                    print(bz_mod.format_inspect_text(result))
                    return 0
            elif args.bz_action == "verify":
                result = bzt.verify_zfm_file(
                    os.path.abspath(args.path),
                    outlier_threshold=args.outlier_threshold,
                )
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["ok"] else 1
            elif args.bz_action == "diff":
                result = bzt.diff_zfm_files(
                    os.path.abspath(args.path_a), os.path.abspath(args.path_b)
                )
            else:
                edits = bz_mod.load_edits_arg(args.edits)
                abs_path = os.path.abspath(args.path)
                if args.out is None:
                    result, _ = bzt.preview_zfm_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                    )
                else:
                    result = bzt.write_zfm_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
        except (ValueError, OSError) as exc:
            print(f"Bazzaz Z-Fi command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "canopen-dcf":
        import json
        import os

        from . import canopen_dcf as dcf_mod
        from . import canopen_dcf_tune as dcft

        try:
            if args.dcf_action == "inspect":
                result = dcft.inspect_dcf_file(
                    os.path.abspath(args.path),
                    object_id=args.object_id,
                    category=args.category,
                    search=args.search,
                    editable_only=args.editable_only,
                )
                if args.text:
                    print(dcf_mod.format_inspect_text(result))
                    return 0
            elif args.dcf_action == "verify":
                result = dcft.verify_dcf_file(os.path.abspath(args.path))
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["ok"] else 1
            elif args.dcf_action == "diff":
                result = dcft.diff_dcf_files(
                    os.path.abspath(args.path_a), os.path.abspath(args.path_b)
                )
            else:
                edits = dcf_mod.load_edits_arg(args.edits)
                abs_path = os.path.abspath(args.path)
                if args.out is None:
                    result, _ = dcft.preview_dcf_build(
                        abs_path, edits, expected_source_sha256=args.expected_source_sha256
                    )
                else:
                    result = dcft.write_dcf_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
        except (ValueError, OSError) as exc:
            print(f"CANopen DCF command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "emublack-xml":
        import json
        import os

        from . import emublack_xml as emu_mod
        from . import emublack_xml_tune as emut

        try:
            if args.emu_action == "inspect":
                result = emut.inspect_emublack_file(
                    os.path.abspath(args.path),
                    symbol=args.symbol,
                    kind=args.kind,
                    search=args.search,
                )
                if args.text:
                    print(emu_mod.format_inspect_text(result))
                    return 0
            elif args.emu_action == "verify":
                result = emut.verify_emublack_file(os.path.abspath(args.path))
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["ok"] else 1
            elif args.emu_action == "diff":
                result = emut.diff_emublack_files(
                    os.path.abspath(args.path_a), os.path.abspath(args.path_b)
                )
            elif args.emu_action == "export-emubt":
                edits = emu_mod.load_edits_arg(args.edits) if args.edits else None
                result = emut.export_emubt_file(
                    os.path.abspath(args.path),
                    list(args.tables),
                    output_path=os.path.abspath(args.out),
                    edits=edits,
                    force=args.force,
                )
            else:
                edits = emu_mod.load_edits_arg(args.edits)
                abs_path = os.path.abspath(args.path)
                if args.out is None:
                    result, _ = emut.preview_emublack_build(
                        abs_path, edits, expected_source_sha256=args.expected_source_sha256
                    )
                else:
                    result = emut.write_emublack_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
        except (ValueError, OSError) as exc:
            print(f"ECUMaster XML command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "maxxecu-save":
        import json
        import os

        from . import maxxecu_save as mx_mod
        from . import maxxecu_save_tune as mxt

        try:
            if args.mx_action == "inspect":
                result = mxt.inspect_maxxecu_file(
                    os.path.abspath(args.path),
                    name=args.name,
                    kind=args.kind,
                    search=args.search,
                )
                if args.text:
                    print(mx_mod.format_inspect_text(result))
                    return 0
            elif args.mx_action == "verify":
                result = mxt.verify_maxxecu_file(os.path.abspath(args.path))
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["ok"] else 1
            elif args.mx_action == "diff":
                result = mxt.diff_maxxecu_files(
                    os.path.abspath(args.path_a), os.path.abspath(args.path_b)
                )
            else:
                edits = mx_mod.load_edits_arg(args.edits)
                abs_path = os.path.abspath(args.path)
                if args.out is None:
                    result, _ = mxt.preview_maxxecu_build(
                        abs_path, edits, expected_source_sha256=args.expected_source_sha256
                    )
                else:
                    result = mxt.write_maxxecu_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
        except (ValueError, OSError) as exc:
            print(f"MaxxECU save command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "walbro-hex":
        import json
        import os

        from . import walbro_tuneecu as wt
        from . import walbro_tuneecu_tune as wtt

        try:
            abs_path = os.path.abspath(args.path)
            if args.whex_action == "inspect":
                info = wtt.inspect_walbro_hex(abs_path, map_name=args.map_name)
                if args.text:
                    print(wt.format_report(info))
                else:
                    print(json.dumps(info, indent=2, ensure_ascii=True))
                return 0
            if args.whex_action == "verify":
                result = wtt.verify_walbro_hex(abs_path)
                print(json.dumps(result, indent=2, ensure_ascii=True))
                return 0 if result["verification"]["ok"] else 1
            if args.whex_action == "build":
                edits_arg = args.edits
                if os.path.isfile(edits_arg):
                    with open(edits_arg, encoding="utf-8") as fh:
                        edits = json.load(fh)
                else:
                    edits = json.loads(edits_arg)
                if args.out is None:
                    result, _ = wtt.preview_walbro_hex_build(
                        abs_path,
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                    )
                else:
                    result = wtt.write_walbro_hex_file(
                        abs_path,
                        os.path.abspath(args.out),
                        edits,
                        expected_source_sha256=args.expected_source_sha256,
                        allow_checksum_repair=args.allow_checksum_repair,
                        force=args.force,
                        manifest_path=os.path.abspath(args.manifest) if args.manifest else None,
                    )
            else:
                result = wtt.export_walbro_xdf(
                    abs_path,
                    output_dir=os.path.abspath(args.out_dir),
                    title=args.title,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Walbro .hex command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(result, indent=2, ensure_ascii=True))
        return 0
    if args.command == "ecu-checksum":
        return _run_ecu_checksum(args)
    if args.command == "yamaha-rl78":
        import json
        import os

        from . import yamaha_rl78_tune as yrt

        try:
            abs_path = os.path.abspath(args.path)
            if args.yrl_action == "verify":
                res = yrt.verify_yamaha_rl78_file(abs_path)
            elif args.yrl_action == "inspect":
                res = yrt.inspect_yamaha_rl78_file(abs_path, table_name=args.map_name)
            else:
                res = yrt.export_yamaha_rl78_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out) if args.out else None,
                    title=args.title,
                    install_to_user_xdfs=bool(args.install_to_user_xdfs),
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Yamaha RL78 command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(res, indent=2, ensure_ascii=True))
        return 0 if (args.yrl_action != "verify" or res.get("ok")) else 1
    if args.command == "romraider-xml":
        import json
        import os

        from . import romraider_xml as rr

        try:
            abs_path = os.path.abspath(args.path)
            if args.rr_action == "inspect":
                res = rr.inspect_romraider_file(
                    abs_path, xmlid=args.xmlid, search=args.search, limit=args.limit
                )
            elif args.rr_action == "identify":
                res = rr.identify_romraider_image(abs_path, os.path.abspath(args.image_path))
            elif args.rr_action == "from-xdf":
                res = rr.export_xdf_to_romraider_xml(
                    abs_path,
                    xmlid=args.xmlid,
                    make=args.make,
                    model=args.model,
                    memmodel=args.memmodel,
                    filesize=args.filesize,
                    internalidaddress=args.internalidaddress,
                    internalidstring=args.internalidstring,
                    output_path=os.path.abspath(args.out) if args.out else None,
                    force=args.force,
                )
            else:
                res = rr.export_romraider_xdf(
                    abs_path,
                    xmlid=args.xmlid,
                    output_path=os.path.abspath(args.out) if args.out else None,
                    title=args.title,
                    install_to_user_xdfs=bool(args.install_to_user_xdfs),
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"RomRaider XML command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(res, indent=2, ensure_ascii=True))
        return 0
    if args.command == "hex-image":
        import json
        import os

        from . import hex_image as hi

        try:
            if args.hi_action == "merge":
                items = []
                for spec in args.inputs:
                    if "@" in spec and not os.path.exists(spec):
                        fp, bstr = spec.rsplit("@", 1)
                        items.append({"path": os.path.abspath(fp), "base_address": bstr})
                    else:
                        items.append({"path": os.path.abspath(spec)})
                res = hi.merge_hex_images(
                    items,
                    fill_byte=args.fill,
                    output_format=args.format,
                    base_address=args.base,
                    allow_overlap=bool(args.allow_overlap),
                    bytes_per_line=args.bytes_per_line,
                    skip_fill=args.skip_fill,
                    output_path=os.path.abspath(args.out) if args.out else None,
                    force=args.force,
                )
            elif args.hi_action == "slice":
                res = hi.slice_hex_image(
                    os.path.abspath(args.path),
                    start=args.start,
                    end=args.end,
                    length=args.length,
                    base_address=args.base,
                    fill_byte=args.fill,
                    output_path=os.path.abspath(args.out) if args.out else None,
                    force=args.force,
                )
            else:
                abs_path = os.path.abspath(args.path)
            if args.hi_action in ("merge", "slice"):
                pass
            elif args.hi_action == "inspect":
                res = hi.inspect_hex_file(abs_path)
            elif args.hi_action == "to-bin":
                res = hi.convert_hex_to_bin(
                    abs_path,
                    output_path=os.path.abspath(args.out) if args.out else None,
                    base_address=args.base,
                    size=args.size,
                    fill_byte=args.fill,
                    force=args.force,
                )
            elif args.hi_action == "from-bin":
                res = hi.convert_bin_to_hex(
                    abs_path,
                    fmt=args.format,
                    output_path=os.path.abspath(args.out) if args.out else None,
                    base_address=args.base,
                    bytes_per_line=args.bytes_per_line,
                    skip_fill=args.skip_fill,
                    force=args.force,
                )
            else:
                res = hi.diff_hex_images(
                    abs_path,
                    os.path.abspath(args.other_path),
                    base_address=args.base,
                    fill_byte=args.fill,
                    limit=args.limit,
                )
        except (ValueError, OSError) as exc:
            print(f"Hex image command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(res, indent=2, ensure_ascii=True))
        return 0
    if args.command == "asam-a2l":
        import json
        import os

        from . import asam_a2l as a2l

        try:
            abs_path = os.path.abspath(args.path)
            if args.a2l_action == "inspect":
                res = a2l.inspect_a2l_file(
                    abs_path, search=args.search, group=args.group, limit=args.limit
                )
            elif args.a2l_action == "from-xdf":
                res = a2l.export_xdf_to_a2l(
                    abs_path,
                    project=args.project,
                    module=args.module,
                    base_offset=args.base_offset,
                    output_path=os.path.abspath(args.out) if args.out else None,
                    force=args.force,
                )
            else:
                res = a2l.export_a2l_xdf(
                    abs_path,
                    output_path=os.path.abspath(args.out) if args.out else None,
                    base_offset=args.base_offset,
                    search=args.search,
                    group=args.group,
                    title=args.title,
                    limit=args.limit,
                    image_path=os.path.abspath(args.image) if args.image else None,
                    install_to_user_xdfs=bool(args.install_to_user_xdfs),
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"ASAM A2L command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(res, indent=2, ensure_ascii=True))
        return 0
    if args.command == "denso-draft":
        import json
        import os

        from . import denso_draft_tune as ddt

        try:
            abs_path = os.path.abspath(args.path)
            if args.dd_action == "scan":
                res = ddt.scan_denso_file(abs_path, position=args.position, limit=args.limit)
            elif args.dd_action == "scan-inline":
                res = ddt.scan_denso_inline(
                    abs_path,
                    start=args.start,
                    end=args.end,
                    byteorder=args.byteorder,
                    min_axis=args.min_axis,
                    max_axis=args.max_axis,
                    require_ordered=not bool(args.allow_unordered),
                    require_aligned_pointers=not bool(args.allow_unaligned),
                    limit=args.limit,
                    export_xdf=bool(args.export_xdf),
                    profile=args.profile,
                    family=args.family,
                    provenance=args.provenance,
                    title=args.title,
                    max_tables=args.max_tables,
                    output_path=os.path.abspath(args.out) if args.out else None,
                    install_to_user_xdfs=bool(args.install_to_user_xdfs),
                    force=args.force,
                )
            elif args.dd_action == "compare":
                res = ddt.compare_denso_files(
                    abs_path, os.path.abspath(args.other_path), position=args.position
                )
            elif args.dd_action == "sites":
                res = ddt.describe_denso_sites(
                    abs_path, os.path.abspath(args.other_path), position=args.position, gap=args.gap
                )
            else:
                res = ddt.export_denso_draft_xdf(
                    abs_path,
                    profile=args.profile,
                    family=args.family,
                    provenance=args.provenance,
                    title=args.title,
                    position=args.position,
                    max_tables=args.max_tables,
                    output_path=os.path.abspath(args.out) if args.out else None,
                    install_to_user_xdfs=bool(args.install_to_user_xdfs),
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Denso draft command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(res, indent=2, ensure_ascii=True))
        return 0
    if args.command == "winols-csv":
        import json
        import os

        from . import winols_csv as wc

        try:
            abs_path = os.path.abspath(args.path)
            if args.wc_action == "inspect":
                res = wc.inspect_winols_csv(abs_path, search=args.search, folder=args.folder)
            elif args.wc_action == "to-xdf":
                res = wc.export_winols_csv_to_xdf(
                    abs_path,
                    base_offset=args.base_offset,
                    search=args.search,
                    folder=args.folder,
                    title=args.title,
                    max_items=args.max_items,
                    output_path=os.path.abspath(args.out) if args.out else None,
                    install_to_user_xdfs=bool(args.install_to_user_xdfs),
                    force=args.force,
                )
            else:
                res = wc.export_xdf_to_winols_csv(
                    abs_path,
                    output_path=os.path.abspath(args.out) if args.out else None,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"WinOLS CSV command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(res, indent=2, ensure_ascii=True))
        return 0
    if args.command == "xdf-tools":
        import json
        import os

        from . import xdf_tools as xt

        try:
            if args.xt_action == "audit":
                res = xt.audit_xdf_file(
                    os.path.abspath(args.path),
                    image_path=os.path.abspath(args.image) if args.image else None,
                    address_base=args.address_base,
                )
            elif args.xt_action == "decrypt-inspect":
                res = xt.inspect_xdf_encryption(os.path.abspath(args.path))
            elif args.xt_action == "decrypt":
                res = xt.decrypt_xdf_file(
                    os.path.abspath(args.path),
                    password=args.password,
                    output_path=os.path.abspath(args.out) if args.out else None,
                    install_to_user_xdfs=bool(args.install_to_user_xdfs),
                    force=args.force,
                )
            elif args.xt_action == "diff":
                res = xt.diff_xdf_files(
                    os.path.abspath(args.path),
                    os.path.abspath(args.other_path),
                    limit=args.limit,
                )
            elif args.xt_action == "relocate":
                res = xt.relocate_xdf_tables(
                    os.path.abspath(args.path),
                    os.path.abspath(args.source_image),
                    os.path.abspath(args.target_image),
                    source_base=args.source_base,
                    target_base=args.target_base,
                    min_bytes=args.min_bytes,
                    min_distinct_bytes=args.min_distinct_bytes,
                    export_xdf=bool(args.export_xdf),
                    output_path=os.path.abspath(args.out) if args.out else None,
                    install_to_user_xdfs=bool(args.install_to_user_xdfs),
                    force=args.force,
                )
            elif args.xt_action == "diff-images":
                res = xt.diff_xdf_images(
                    os.path.abspath(args.path),
                    os.path.abspath(args.source_image),
                    os.path.abspath(args.target_image),
                    address_base=args.address_base,
                )
            elif args.xt_action == "verify-checksums":
                res = xt.verify_xdf_checksums(
                    os.path.abspath(args.path),
                    os.path.abspath(args.image),
                    little_endian=(None if args.endian is None else args.endian == "little"),
                    data_size_bits=args.data_size_bits,
                    address_base=args.address_base,
                )
            elif args.xt_action == "merge":
                res = xt.merge_xdf_files(
                    os.path.abspath(args.path),
                    os.path.abspath(args.other_path),
                    on_conflict=args.on_conflict,
                    title=args.title,
                    install_to_user_xdfs=bool(args.install),
                    output_path=os.path.abspath(args.out) if args.out else None,
                    force=args.force,
                )
            elif args.xt_action == "repair-checksums":
                res = xt.repair_xdf_checksums(
                    os.path.abspath(args.path),
                    os.path.abspath(args.image),
                    little_endian=(args.endian == "little"),
                    data_size_bits=args.data_size_bits,
                    address_base=args.address_base,
                    dry_run=bool(args.dry_run),
                    expected_image_sha256=args.expected_image_sha256,
                    confirm=args.confirm,
                    output_path=os.path.abspath(args.out) if args.out else None,
                    force=args.force,
                )
            elif args.xt_action == "export-values":
                res = xt.export_xdf_values_csv(
                    os.path.abspath(args.path),
                    os.path.abspath(args.image),
                    address_base=args.address_base,
                    table=args.table,
                    include_constants=not bool(args.no_constants),
                    output_path=os.path.abspath(args.out) if args.out else None,
                    force=args.force,
                    tag=args.tag,
                )
            else:
                res = xt.verify_xdf_sum10(
                    os.path.abspath(args.image),
                    data_start=args.data_start,
                    data_end=args.data_end,
                    store_address=args.store_address,
                    data_size_bits=args.data_size_bits,
                    store_size_bits=args.store_size_bits,
                    little_endian=bool(args.little_endian),
                    mode=args.mode,
                )
        except (ValueError, OSError) as exc:
            print(f"XDF tools command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(res, indent=2, ensure_ascii=True))
        return 0
    if args.command == "bin-patch":
        import json
        import os

        from . import bin_patch as bp

        try:
            if args.bp_action == "create":
                res = bp.create_bin_patch(
                    os.path.abspath(args.path),
                    os.path.abspath(args.other_path),
                    fmt=args.format,
                    note=args.note,
                    output_path=os.path.abspath(args.out) if args.out else None,
                    force=args.force,
                )
            elif args.bp_action == "inspect":
                res = bp.inspect_bin_patch(
                    os.path.abspath(args.patch_path),
                    patch_index=args.patch_index,
                    patch_name=args.patch_name,
                )
            elif args.bp_action == "preview-apply":
                res = bp.preview_apply_bin_patch(
                    os.path.abspath(args.path),
                    os.path.abspath(args.patch_path),
                    reverse=bool(args.reverse),
                    patch_index=args.patch_index,
                    patch_name=args.patch_name,
                )
            else:
                res = bp.apply_bin_patch(
                    os.path.abspath(args.path),
                    os.path.abspath(args.patch_path),
                    expected_source_sha256=args.expected_source_sha256,
                    expected_output_sha256=args.expected_output_sha256,
                    confirm=args.confirm,
                    reverse=bool(args.reverse),
                    patch_index=args.patch_index,
                    patch_name=args.patch_name,
                    output_path=os.path.abspath(args.out) if args.out else None,
                    force=args.force,
                )
        except (ValueError, OSError) as exc:
            print(f"Binary patch command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(res, indent=2, ensure_ascii=True))
        return 0
    if args.command == "offline-editors":
        import json
        import os

        from . import offline_editors as oe

        try:
            if args.oe_action == "list":
                res = oe.editor_catalog()
            else:
                res = oe.detect_offline_editor(os.path.abspath(args.path))
        except (ValueError, OSError) as exc:
            print(f"Offline editors command failed: {exc}", file=sys.stderr)
            return 2
        print(json.dumps(res, indent=2, ensure_ascii=True))
        return 0
    if args.desktop or args.selftest:
        # Both live in the desktop module, which owns the window, the export
        # folder and the installation checks. Imported here so the browser
        # entry point stays free of them.
        from .desktop import main as desktop_main

        forwarded = [f"--host={args.host}", f"--port={args.port}"]
        if args.no_record:
            forwarded.append("--no-record")
        if args.selftest:
            forwarded = ["--selftest", f"--host={args.host}"]
        return desktop_main(forwarded)

    from .server import serve

    serve(host=args.host, port=args.port, record=not args.no_record,
          token=args.token)
    return 0


if __name__ == "__main__":
    sys.exit(main())
