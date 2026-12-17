"""Guard the 25 consolidated offline-tune dispatch handlers in ``server_tune_tools``."""
import ast
import importlib
import inspect
from pathlib import Path
from types import SimpleNamespace

import pytest

from guzzionboard.server import ROUTES_POST, Api
from guzzionboard.server_maps import MapsMixin
from guzzionboard.server_protocol_updates import ProtocolUpdatesMixin
from guzzionboard.server_tools import ToolsMixin
from guzzionboard.server_tune_tools import OfflineTuneToolsMixin, _validate_tool_action
from guzzionboard.workstation import Workstation

# (method_name, slug, fn_stem, module_name, xdf_fn, allow_all_maps)
STANDARD_TUNE_HANDLERS = [
    ("post_tools_suzuki_denso", "suzuki-denso", "suzuki_denso", "suzuki_denso_tune", None, True),
    ("post_tools_suzuki_denso_sh", "suzuki-denso-sh", "suzuki_denso_sh", "suzuki_denso_sh_tune", None, True),
    ("post_tools_suzuki_denso_rh850", "suzuki-denso-rh850", "suzuki_denso_rh850", "suzuki_denso_rh850_tune", None, True),
    ("post_tools_yamaha_denso_rh850", "yamaha-denso-rh850", "yamaha_denso_rh850", "yamaha_denso_rh850_tune", None, True),
    ("post_tools_honda_shindengen", "honda-shindengen", "honda_shindengen", "honda_shindengen_tune", None, True),
    ("post_tools_honda_keihin_k64", "honda-keihin-k64", "honda_keihin_k64", "honda_keihin_k64_tune", None, False),
    ("post_tools_honda_keihin_mkf", "honda-keihin-mkf", "honda_keihin_mkf", "honda_keihin_mkf_tune", None, False),
    ("post_tools_honda_keihin_mge", "honda-keihin-mge", "honda_keihin_mge", "honda_keihin_mge_tune", None, False),
    ("post_tools_honda_keihin_sc59", "honda-keihin-sc59", "honda_keihin_sc59", "honda_keihin_sc59_tune", None, False),
    ("post_tools_honda_keihin_sc57", "honda-keihin-sc57", "honda_keihin_sc57", "honda_keihin_sc57_tune", None, False),
    ("post_tools_honda_keihin_cbr600rr", "honda-keihin-cbr600rr", "honda_keihin_cbr600rr", "honda_keihin_cbr600rr_tune", None, False),
    ("post_tools_honda_keihin_cb650", "honda-keihin-cb650", "honda_keihin_cb650", "honda_keihin_cb650_tune", None, False),
    ("post_tools_honda_keihin_cb500", "honda-keihin-cb500", "honda_keihin_cb500", "honda_keihin_cb500_tune", None, False),
    ("post_tools_honda_keihin_mfn", "honda-keihin-mfn", "honda_keihin_mfn", "honda_keihin_mfn_tune", None, False),
    ("post_tools_honda_keihin_mgm", "honda-keihin-mgm", "honda_keihin_mgm", "honda_keihin_mgm_tune", None, False),
    ("post_tools_honda_keihin_mgj", "honda-keihin-mgj", "honda_keihin_mgj", "honda_keihin_mgj_tune", None, False),
    ("post_tools_honda_keihin_men", "honda-keihin-men", "honda_keihin_men", "honda_keihin_men_tune", None, False),
    ("post_tools_honda_keihin_mkh", "honda-keihin-mkh", "honda_keihin_mkh", "honda_keihin_mkh_tune", None, False),
    ("post_tools_honda_keihin_mjm", "honda-keihin-mjm", "honda_keihin_mjm", "honda_keihin_mjm_tune", None, False),
    ("post_tools_honda_keihin_k61", "honda-keihin-k61", "honda_keihin_k61", "honda_keihin_k61_tune", None, False),
    ("post_tools_honda_keihin_h8c", "honda-keihin-h8c", "honda_keihin_h8c", "honda_keihin_h8c_tune", None, False),
    ("post_tools_honda_keihin_m16c", "honda-keihin-m16c", "honda_keihin_m16c", "honda_keihin_m16c_tune", None, False),
    ("post_tools_ktm_hex", "ktm-hex", "ktm_hex", "ktm_keihin_tune", "export_ktm_xdf", False),
    ("post_tools_sagem_hex", "sagem-hex", "sagem_hex", "sagem_tuneecu_tune", "export_sagem_xdf", False),
    ("post_tools_delphi_mt05", "delphi-mt05", "delphi_mt05", "delphi_mt05_tune", None, False),
]


@pytest.fixture(scope="module")
def api():
    ws = Workstation(record=False)
    yield Api(ws)
    ws.disconnect()


@pytest.fixture(scope="module")
def api_methods():
    mod_path = Path(__file__).resolve().parents[1] / "guzzionboard" / "server_tune_tools.py"
    tree = ast.parse(mod_path.read_text(encoding="utf-8"))
    mixin_cls = next(
        n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "OfflineTuneToolsMixin"
    )
    return {n.name: n for n in mixin_cls.body if isinstance(n, ast.FunctionDef)}


def test_server_statically_mixes_in_offline_tune_tools():
    assert issubclass(Api, (MapsMixin, ProtocolUpdatesMixin, ToolsMixin, OfflineTuneToolsMixin))
    server_path = Path(__file__).resolve().parents[1] / "guzzionboard" / "server.py"
    tree = ast.parse(server_path.read_text(encoding="utf-8"))
    imported = {
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module
    }
    assert {"server_maps", "server_protocol_updates", "server_tools", "server_tune_tools"} <= imported


def test_validate_tool_action_preserves_defaults_and_error_wording():
    allowed = {"inspect": {"action", "path"}, "verify": {"action"}, "build": {"action", "edits"}}
    assert _validate_tool_action("demo", "nope", allowed) == (
        None,
        (400, {"error": "JSON object body required"}),
    )
    assert _validate_tool_action(
        "demo", "nope", allowed, non_dict_error="request body must be a JSON object"
    ) == (None, (400, {"error": "request body must be a JSON object"}))
    assert _validate_tool_action(
        "demo", {}, allowed, require_dict=False, default_action="inspect"
    ) == ("inspect", None)
    assert _validate_tool_action("demo", {"action": "bad"}, allowed) == (
        None,
        (400, {"error": "Unknown demo action 'bad'; expected inspect, verify, or build"}),
    )
    assert _validate_tool_action("demo", {"action": "verify", "z": 1, "a": 2}, allowed) == (
        None,
        (400, {"error": "Unknown fields for verify: ['a', 'z']"}),
    )


@pytest.mark.parametrize(
    "method_name,slug,stem,mod_name,xdf_fn,allow_all_maps",
    STANDARD_TUNE_HANDLERS,
    ids=[h[1] for h in STANDARD_TUNE_HANDLERS],
)
def test_standard_tune_handler_contract(
    api, api_methods, method_name, slug, stem, mod_name, xdf_fn, allow_all_maps
):
    assert f"/api/tools/{slug}" in ROUTES_POST or method_name in ROUTES_POST.values()

    # Keep a static relative import inside every wrapper so PyInstaller bundles
    # all 25 tune modules without hiddenimports entries.
    fn_node = api_methods[method_name]
    static_imports = {
        alias.name
        for stmt in ast.walk(fn_node)
        if isinstance(stmt, ast.ImportFrom) and stmt.level == 1 and stmt.module is None
        for alias in stmt.names
    }
    assert mod_name in static_imports

    # All five target callables resolve on the imported module (and export-xdf
    # accepts all_maps only when declared).
    mod = importlib.import_module(f"guzzionboard.{mod_name}")
    export_xdf_name = xdf_fn or f"export_{stem}_xdf"
    for attr in (
        f"inspect_{stem}",
        f"verify_{stem}",
        f"preview_{stem}_build",
        f"export_{stem}_build",
        export_xdf_name,
    ):
        assert callable(getattr(mod, attr, None)), f"{mod_name}.{attr} missing"
    xdf_params = inspect.signature(getattr(mod, export_xdf_name)).parameters
    assert ("all_maps" in xdf_params) is allow_all_maps

    handler = getattr(api, method_name)
    assert handler("not-a-dict") == (400, {"error": "JSON object body required"})
    assert handler({"action": "bogus"}) == (
        400,
        {
            "error": (
                f"Unknown {slug} action 'bogus'; "
                "expected inspect, verify, preview, build, or export-xdf"
            )
        },
    )
    assert handler({"action": "inspect", "unexpected": 1}) == (
        400,
        {"error": "Unknown fields for inspect: ['unexpected']"},
    )
    assert handler({"action": "preview", "allow_checksum_repair": "yes"}) == (
        400,
        {"error": "allow_checksum_repair must be a boolean"},
    )
    assert handler({"action": "export-xdf", "title": 123}) == (
        400,
        {"error": "title must be a string or null"},
    )
    if allow_all_maps:
        assert handler({"action": "export-xdf", "all_maps": "yes"}) == (
            400,
            {"error": "all_maps must be a boolean"},
        )
    else:
        assert handler({"action": "export-xdf", "all_maps": True}) == (
            400,
            {"error": "Unknown fields for export-xdf: ['all_maps']"},
        )


def test_standard_tune_helper_forwards_arguments_and_wraps_errors():
    calls = []
    stub = SimpleNamespace(
        inspect_demo=lambda path, mp: calls.append(("inspect", path, mp)) or {"ok": "i"},
        verify_demo=lambda path: calls.append(("verify", path)) or {"ok": "v"},
        preview_demo_build=lambda path, edits, **kw: (calls.append(("preview", path, edits, kw)) or {"ok": "p"}, b""),
        export_demo_build=lambda path, edits, **kw: calls.append(("build", path, edits, kw)) or {"ok": "b"},
        export_demo_xdf=lambda path, **kw: calls.append(("xdf", path, kw)) or {"ok": "x"},
    )
    assert Api._post_tools_standard_tune("demo", "demo", stub, {"action": "inspect", "path": "/a", "map": "Fuel"}) == (200, {"ok": "i"})
    assert Api._post_tools_standard_tune("demo", "demo", stub, {"action": "verify"}) == (200, {"ok": "v"})
    assert Api._post_tools_standard_tune("demo", "demo", stub, {"action": "preview", "path": "/a"}) == (200, {"ok": "p"})
    assert Api._post_tools_standard_tune("demo", "demo", stub, {"action": "build", "path": "/a"}) == (200, {"ok": "b"})
    assert Api._post_tools_standard_tune("demo", "demo", stub, {"action": "export-xdf", "path": "/a"}) == (200, {"ok": "x"})
    assert Api._post_tools_standard_tune("demo", "demo", stub, {"action": "export-xdf", "path": "/a", "all_maps": True}, allow_all_maps=True) == (200, {"ok": "x"})
    assert calls == [
        ("inspect", "/a", "Fuel"),
        ("verify", None),
        ("preview", "/a", [], {"expected_source_sha256": None, "allow_checksum_repair": False}),
        ("build", "/a", None, {"expected_source_sha256": "", "expected_output_sha256": "", "confirm": "", "allow_checksum_repair": False}),
        ("xdf", "/a", {"title": None}),
        ("xdf", "/a", {"title": None, "all_maps": True}),
    ]

    def _boom(_path):
        raise OSError("missing file")

    stub.verify_demo = _boom
    assert Api._post_tools_standard_tune("demo", "demo", stub, {"action": "verify", "path": "/nope"}) == (
        400,
        {"error": "missing file"},
    )
