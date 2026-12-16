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

    hd_cmd = commands.add_parser(
        "harley-delphi",
        help="offline Harley-Davidson Delphi CAN/J1850 & Centurion .ori inspect, verify, build, extract-raw, or XDF export",
    )
    hd_sub = hd_cmd.add_subparsers(dest="harley_delphi_action", required=True)

    hd_inspect = hd_sub.add_parser(
        "inspect", help="read-only inspection (VIN slot and opaque config pages are never read)"
    )
    hd_inspect.add_argument("path", help="local Centurion .ori or raw Delphi CAN/J1850 .bin path")
    hd_inspect.add_argument("--map", dest="map_name", help="include full grid for one map (CAN 617/621)")
    hd_inspect.add_argument("--text", action="store_true", help="emit human-readable summary")

    hd_verify = hd_sub.add_parser("verify", help="verify headers, per-block u16be checksums, and CAN 617/621 layout")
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
    return parser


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
