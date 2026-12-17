# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller recipe: the GuzziOnBoard desktop application.

    pyinstaller --noconfirm --clean packaging/guzzionboard.spec

produces, in the dist directory, an on-folder build:

    GuzziOnBoard/
      GuzziOnBoard.exe            the application (windowed; no console)
      GuzziOnBoard-worker.exe     isolated checksum-plugin worker (console)
      web/                        the UI
      guzzionboard/catalog| xdfs  ECU definitions and the XDF library
      vendor/                     mirrored tooling incl. the FTDI CDM bundle
      packaging/icons/            window/app icon

Two executables, on purpose. The checksum worker must run in its own process
(it is how a user-supplied plugin is contained), and a windowed build has no
console to run one in, so a second *console* executable is shipped for it -
built directly from ``guzzionboard/checksum_worker.py``, which is stdlib-only,
so it stays small and does not drag the workstation in with it.

One-folder rather than one-file: a one-file build unpacks the whole 30 MB
bundle into a temporary directory on *every* launch (and every worker call,
which has a 4-second timeout). A folder install is one directory the
uninstaller removes, and starts instantly.

Environment:
    GOB_VERSION   version string for the exe metadata (default: the package's)
    GOB_ICON      path to the .ico (default: packaging/icons/guzzionboard.ico)
"""
import ast
import os
import sys
from pathlib import Path

SPEC_ROOT = Path(SPECPATH).resolve()          # .../packaging
ROOT = SPEC_ROOT.parent                       # the repository root
DIST_NAME = "GuzziOnBoard"


def package_version() -> str:
    text = (ROOT / "guzzionboard" / "__init__.py").read_text(encoding="utf-8")
    for line in text.splitlines():
        if line.startswith("__version__"):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    return "0.0.0"


VERSION = os.environ.get("GOB_VERSION") or package_version()

#: Windows wants an .ico, macOS an .icns, and Linux takes no icon at all (the
#: .desktop entry points at the PNG). Passing the wrong one is an error, not a
#: warning, so the choice is explicit here and overridable for a rebrand.
_ICON_NAMES = {"win32": "guzzionboard.ico", "darwin": "guzzionboard.icns"}
_default_icon = _ICON_NAMES.get(sys.platform)
ICON = Path(
    os.environ.get("GOB_ICON")
    or (SPEC_ROOT / "icons" / _default_icon if _default_icon else SPEC_ROOT / "icons" / "none")
)

# Everything the runtime reads from the bundle. The frozen layout mirrors the
# repository, so `Path(__file__).parent.parent` inside guzzionboard/ resolves
# into the bundle with no special case (see guzzionboard/resources.py).
datas = [
    (str(ROOT / "web"), "web"),
    (str(ROOT / "guzzionboard" / "catalog"), "guzzionboard/catalog"),
    (str(ROOT / "guzzionboard" / "recovered-xdfs"), "guzzionboard/recovered-xdfs"),
    (str(SPEC_ROOT / "icons" / "guzzionboard.png"), "packaging/icons"),
    (str(SPEC_ROOT / "icons" / "guzzionboard.ico"), "packaging/icons"),
]
# Keep raw firmware dumps and standalone third-party executables/DLLs out of
# desktop bundles while preserving definitions, catalogs, licenses, and the
# mirrored FTDI CDM driver ZIP under "guzzionboard/xdfs" and "vendor".
_EXCLUDED_BUNDLE_SUFFIXES = {".bin", ".exe", ".dll", ".msi"}
for _tree_rel in ("guzzionboard/xdfs", "vendor"):
    _tree_root = ROOT / _tree_rel
    for _item in sorted(_tree_root.rglob("*")):
        if _item.is_file() and _item.suffix.lower() not in _EXCLUDED_BUNDLE_SUFFIXES:
            _dest = Path(_tree_rel) / _item.parent.relative_to(_tree_root)
            datas.append((str(_item), str(_dest)))
datas.extend([(str(ROOT / "LICENSE"), "."), (str(ROOT / "LICENSES"), "LICENSES")])
if (ROOT / "README.md").is_file():
    datas.append((str(ROOT / "README.md"), "."))
# Documentation is data, but archives, DLLs and ECU dumps uploaded alongside
# it are not release assets. Include only the text docs and JSON schemas.
for doc in (ROOT / "docs").rglob("*"):
    if doc.is_file() and doc.suffix.lower() in {".md", ".json"}:
        dest = Path("docs") / doc.parent.relative_to(ROOT / "docs")
        datas.append((str(doc), str(dest)))

def offline_decoder_modules() -> list[str]:
    """Read ``OFFLINE_DECODERS`` from ``canlog.py`` without importing the package."""
    tree = ast.parse((ROOT / "guzzionboard" / "canlog.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "OFFLINE_DECODERS" for t in node.targets
        ):
            mapping = ast.literal_eval(node.value)
            if isinstance(mapping, dict) and mapping:
                return sorted({f"guzzionboard.{mod}" for mod in mapping.values()})
    raise RuntimeError("Could not read OFFLINE_DECODERS from guzzionboard/canlog.py")


# Dynamically loaded offline CAN capture decoders and optional hardware
# transports: PyInstaller cannot trace importlib.import_module() calls or
# optional extras, so they must be named here or a frozen build loses them.
hiddenimports = offline_decoder_modules()
if os.environ.get("GOB_WITH_HARDWARE") == "1":
    hiddenimports += ["serial", "serial.tools.list_ports", "can", "can.interfaces",
                      "can.interfaces.virtual", "can.interfaces.socketcan",
                      "can.interfaces.slcan", "can.interfaces.pcan"]

# Never bundle the test suite's browser tooling or other checkouts.
excludes = ["playwright", "pytest", "PIL", "tkinter", "unittest"]

app_analysis = Analysis(
    [str(SPEC_ROOT / "entry_app.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

# The worker is stdlib-only, built from its own source file, and carries no
# application data: it must stay cheap to start.
worker_analysis = Analysis(
    [str(ROOT / "guzzionboard" / "checksum_worker.py")],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
)

app_pyz = PYZ(app_analysis.pure)
worker_pyz = PYZ(worker_analysis.pure)

# Windows version metadata, so the exe has a real name and version in Explorer
# and in the installer's file list.
VERSION_RESOURCE = None
if sys.platform == "win32":
    version_file = SPEC_ROOT / "windows_version_info.txt"
    # Four integers, no more: a version tuple of the wrong length is rejected
    # when the resource is written.
    quad = ", ".join(([part for part in VERSION.split(".") if part] + ["0"] * 4)[:4])
    version_file.write_text(
        f"""# Generated by packaging/guzzionboard.spec - do not edit.
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({quad}),
    prodvers=({quad}),
    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
        StringStruct('CompanyName', 'GuzziOnBoard'),
        StringStruct('FileDescription', 'GuzziOnBoard diagnostic workstation'),
        StringStruct('FileVersion', '{VERSION}'),
        StringStruct('InternalName', 'GuzziOnBoard'),
        StringStruct('OriginalFilename', 'GuzziOnBoard.exe'),
        StringStruct('ProductName', 'GuzziOnBoard'),
        StringStruct('ProductVersion', '{VERSION}'),
        StringStruct('LegalCopyright', 'AGPL-3.0-only (see LICENSE)'),
        StringStruct('Comments', 'Not affiliated with Piaggio, Moto Guzzi, Magneti Marelli or the GuzziDiag author.'),
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""",
        encoding="utf-8",
    )
    VERSION_RESOURCE = str(version_file)

exe_app = EXE(
    app_pyz,
    app_analysis.scripts,
    [],
    exclude_binaries=True,
    name=DIST_NAME,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,              # a windowed application: no console window
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(ICON) if ICON.is_file() else None,
    version=VERSION_RESOURCE,
)

exe_worker = EXE(
    worker_pyz,
    worker_analysis.scripts,
    [],
    exclude_binaries=True,
    name=f"{DIST_NAME}-worker",
    debug=False,
    console=True,               # a filter: stdin/stdout is the protocol
    strip=False,
    upx=False,
    icon=str(ICON) if ICON.is_file() else None,
)

# The default contents directory (_internal/) is kept deliberately. Laying the
# data out beside the executable looks tidier and works on Windows and Linux,
# but on macOS - a case-insensitive filesystem by default - the folder build
# then collides: the executable `GuzziOnBoard` and the data directory
# `guzzionboard` are the same name. The app itself does not care: it resolves
# everything from sys._MEIPASS (see guzzionboard/resources.py).
collect = COLLECT(
    exe_app,
    exe_worker,
    app_analysis.binaries,
    app_analysis.datas,
    worker_analysis.binaries,
    worker_analysis.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name=DIST_NAME,
)

if sys.platform == "darwin":
    # A windowed process needs a real bundle to get focus, a Dock icon and a
    # menu bar. The folder build stays beside it for the worker and for anyone
    # who would rather run the binary directly.
    app_bundle = BUNDLE(
        collect,
        name=f"{DIST_NAME}.app",
        icon=str(ICON) if ICON.is_file() else None,
        bundle_identifier="org.guzzionboard.workstation",
        version=VERSION,
        info_plist={
            "CFBundleName": DIST_NAME,
            "CFBundleDisplayName": DIST_NAME,
            "CFBundleShortVersionString": VERSION,
            "CFBundleVersion": VERSION,
            "LSMinimumSystemVersion": "11.0",
            "LSApplicationCategoryType": "public.app-category.utilities",
            "NSHighResolutionCapable": True,
            "NSRequiresAquaSystemAppearance": False,
            "NSHumanReadableCopyright": (
                "AGPL-3.0-only (see LICENSE). Not affiliated with Piaggio, Moto Guzzi, Magneti "
                "Marelli or the GuzziDiag author."
            ),
        },
    )
