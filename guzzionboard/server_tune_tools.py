"""Stateless offline ECU tune-file HTTP API handlers.

Mixed into :class:`guzzionboard.server.Api` so ``server.py`` stays focused on
live workstation state, XDF/tuning workflows, routing, and HTTP framing while
every ``Api.post_tools_*`` endpoint keeps its existing name and contract.

Each handler imports its target tune module lazily with a static relative
``from . import`` so startup stays cheap and PyInstaller still discovers every
module automatically.
"""
from __future__ import annotations

from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from typing import Any


def _arg(payload: dict[Any, Any], key: str) -> Any:
    """Return an unvalidated JSON payload field, preserving ``None`` for callee checks."""
    return payload.get(key)


def _validate_tool_action(
    slug: str,
    body: Any,
    allowed_by_action: Mapping[str, AbstractSet[str]],
    *,
    require_dict: bool = True,
    default_action: str | None = None,
    non_dict_error: str = "JSON object body required",
) -> tuple[str, None] | tuple[None, tuple[int, dict]]:
    """Validate an offline-tune tool request's action and allowed top-level fields."""
    if require_dict and not isinstance(body, dict):
        return None, (400, {"error": non_dict_error})
    action = body.get("action")
    if default_action is not None:
        action = action or default_action
    allowed = allowed_by_action.get(action) if isinstance(action, str) else None
    if allowed is None:
        keys = list(allowed_by_action)
        expected = ", ".join(keys[:-1]) + f", or {keys[-1]}" if len(keys) > 1 else keys[0]
        return None, (
            400,
            {"error": f"Unknown {slug} action {action!r}; expected {expected}"},
        )
    extra = set(body) - allowed
    if extra:
        return None, (400, {"error": f"Unknown fields for {action}: {sorted(extra)}"})
    assert isinstance(action, str)
    return action, None


class OfflineTuneToolsMixin:
    """Offline inspect/verify/diff/preview/build/export-xdf endpoints for :class:`Api`."""

    def post_tools_ecu_tune(self, body: dict) -> tuple[int, dict]:
        """Offline calibration inspection only; never opens an ECU transport."""
        from .ecu_tune import inspect_ecu_tune

        if set(body) - {"path", "component_id"}:
            return 400, {"error": "Unknown calibration inspection fields"}
        try:
            return 200, inspect_ecu_tune(_arg(body, "path"), body.get("component_id"))
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_triumph_hex(self, body: dict) -> tuple[int, dict]:
        """Offline Triumph Keihin TuneECU .hex inspection, verify, preview, build, or XDF export."""
        from . import triumph_keihin_tune as tkt

        allowed_by_action = {
            "inspect": {"action", "path", "table"},
            "verify": {"action", "path"},
            "preview": {
                "action",
                "path",
                "edits",
                "expected_source_sha256",
                "allow_source_derived_scalars",
            },
            "build": {
                "action",
                "path",
                "edits",
                "expected_source_sha256",
                "expected_output_sha256",
                "confirm",
                "allow_source_derived_scalars",
            },
            "export-xdf": {"action", "path", "title"},
        }
        action, err = _validate_tool_action(
            "triumph-hex", body, allowed_by_action, require_dict=False, default_action="inspect"
        )
        if err is not None:
            return err
        try:
            if action == "inspect":
                return 200, tkt.inspect_triumph_hex(_arg(body, "path"), body.get("table"))
            if action == "verify":
                return 200, tkt.verify_triumph_hex(_arg(body, "path"))
            if action == "preview":
                meta, _ = tkt.preview_triumph_hex_build(
                    _arg(body, "path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_source_derived_scalars=bool(
                        body.get("allow_source_derived_scalars", False)
                    ),
                )
                return 200, meta
            if action == "build":
                return 200, tkt.export_triumph_hex_build(
                    _arg(body, "path"),
                    _arg(body, "edits"),
                    expected_source_sha256=body.get("expected_source_sha256", ""),
                    expected_output_sha256=body.get("expected_output_sha256", ""),
                    confirm=body.get("confirm", ""),
                    allow_source_derived_scalars=bool(
                        body.get("allow_source_derived_scalars", False)
                    ),
                )
            title = body.get("title")
            if title is not None and not isinstance(title, str):
                raise ValueError("title must be a string or null")
            return 200, tkt.export_triumph_xdf(_arg(body, "path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_m3c_tpi(self, body: dict) -> tuple[int, dict]:
        """Offline Continental M3C (250/300 TPI) inspect, verify, preview, build, or XDF export."""
        from . import m3c_tpi_tune as mt

        allowed_by_action = {
            "inspect": {"action", "path", "map"},
            "verify": {"action", "path"},
            "preview": {
                "action",
                "path",
                "edits",
                "expected_source_sha256",
                "limit_range",
            },
            "build": {
                "action",
                "path",
                "edits",
                "expected_source_sha256",
                "expected_output_sha256",
                "confirm",
                "limit_range",
            },
            "export-xdf": {"action", "path", "title"},
        }
        action, err = _validate_tool_action(
            "m3c-tpi", body, allowed_by_action, require_dict=False, default_action="inspect"
        )
        if err is not None:
            return err
        try:
            if action == "inspect":
                return 200, mt.inspect_m3c_tpi(_arg(body, "path"), body.get("map"))
            if action == "verify":
                return 200, mt.verify_m3c_tpi(_arg(body, "path"))
            limit_range = body.get("limit_range", "standard")
            if not isinstance(limit_range, str):
                raise ValueError("limit_range must be 'standard' or 'expert'")
            if action == "preview":
                meta, _ = mt.preview_m3c_tpi_build(
                    _arg(body, "path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    limit_range=limit_range,
                )
                return 200, meta
            if action == "build":
                return 200, mt.export_m3c_tpi_build(
                    _arg(body, "path"),
                    _arg(body, "edits"),
                    expected_source_sha256=body.get("expected_source_sha256", ""),
                    expected_output_sha256=body.get("expected_output_sha256", ""),
                    confirm=body.get("confirm", ""),
                    limit_range=limit_range,
                )
            title = body.get("title")
            if title is not None and not isinstance(title, str):
                raise ValueError("title must be a string or null")
            return 200, mt.export_m3c_tpi_xdf(_arg(body, "path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    @staticmethod
    def _post_tools_standard_tune(
        slug: str,
        stem: str,
        module: Any,
        body: dict,
        *,
        xdf_fn: str | None = None,
        allow_all_maps: bool = False,
    ) -> tuple[int, dict]:
        """Dispatch the standard offline inspect/verify/preview/build/export-xdf contract.

        Callers pass a lazily imported module object using a static ``from . import``
        so startup stays cheap while PyInstaller still discovers every tune module.
        """
        export_xdf_fields = (
            {"action", "path", "title", "all_maps"}
            if allow_all_maps
            else {"action", "path", "title"}
        )
        allowed_by_action = {
            "inspect": {"action", "path", "map"},
            "verify": {"action", "path"},
            "preview": {
                "action",
                "path",
                "edits",
                "expected_source_sha256",
                "allow_checksum_repair",
            },
            "build": {
                "action",
                "path",
                "edits",
                "expected_source_sha256",
                "expected_output_sha256",
                "confirm",
                "allow_checksum_repair",
            },
            "export-xdf": export_xdf_fields,
        }
        action, err = _validate_tool_action(slug, body, allowed_by_action)
        if err is not None:
            return err
        try:
            if action == "inspect":
                return 200, getattr(module, f"inspect_{stem}")(
                    body.get("path"), body.get("map")
                )
            if action == "verify":
                return 200, getattr(module, f"verify_{stem}")(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = getattr(module, f"preview_{stem}_build")(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, getattr(module, f"export_{stem}_build")(
                    body.get("path"),
                    body.get("edits"),
                    expected_source_sha256=body.get("expected_source_sha256", ""),
                    expected_output_sha256=body.get("expected_output_sha256", ""),
                    confirm=body.get("confirm", ""),
                    allow_checksum_repair=allow_repair,
                )
            title = body.get("title")
            if title is not None and not isinstance(title, str):
                raise ValueError("title must be a string or null")
            export_xdf = getattr(module, xdf_fn or f"export_{stem}_xdf")
            if allow_all_maps:
                all_maps = body.get("all_maps", False)
                if not isinstance(all_maps, bool):
                    raise ValueError("all_maps must be a boolean")
                return 200, export_xdf(body.get("path"), title=title, all_maps=all_maps)
            return 200, export_xdf(body.get("path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_suzuki_denso(self, body: dict) -> tuple[int, dict]:
        """Offline Suzuki 1 MiB Denso M32R inspect, verify, preview, build, or export-xdf."""
        from . import suzuki_denso_tune as mod

        return self._post_tools_standard_tune(
            "suzuki-denso", "suzuki_denso", mod, body, allow_all_maps=True
        )

    def post_tools_suzuki_denso_sh(self, body: dict) -> tuple[int, dict]:
        """Offline Suzuki 256 KiB Denso SH inspect, verify, preview, build, or export-xdf."""
        from . import suzuki_denso_sh_tune as mod

        return self._post_tools_standard_tune(
            "suzuki-denso-sh", "suzuki_denso_sh", mod, body, allow_all_maps=True
        )

    def post_tools_suzuki_denso_rh850(self, body: dict) -> tuple[int, dict]:
        """Offline Suzuki 2 MiB Denso RH850 inspect, verify, preview, build, or export-xdf."""
        from . import suzuki_denso_rh850_tune as mod

        return self._post_tools_standard_tune(
            "suzuki-denso-rh850", "suzuki_denso_rh850", mod, body, allow_all_maps=True
        )

    def post_tools_yamaha_denso_rh850(self, body: dict) -> tuple[int, dict]:
        """Offline Yamaha 1 MiB Denso RH850 inspect, verify, preview, build, or export-xdf."""
        from . import yamaha_denso_rh850_tune as mod

        return self._post_tools_standard_tune(
            "yamaha-denso-rh850", "yamaha_denso_rh850", mod, body, allow_all_maps=True
        )

    def post_tools_honda_shindengen(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Shindengen V850/RH850 inspect, verify, preview, build, or export-xdf."""
        from . import honda_shindengen_tune as mod

        return self._post_tools_standard_tune(
            "honda-shindengen", "honda_shindengen", mod, body, allow_all_maps=True
        )

    def post_tools_honda_keihin_k64(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CBR250RR MC51 (K64) 1 MiB .bin workflow."""
        from . import honda_keihin_k64_tune as mod

        return self._post_tools_standard_tune("honda-keihin-k64", "honda_keihin_k64", mod, body)

    def post_tools_honda_keihin_mkf(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CBR1000RR SC77 (MKF) 1 MiB .bin workflow."""
        from . import honda_keihin_mkf_tune as mod

        return self._post_tools_standard_tune("honda-keihin-mkf", "honda_keihin_mkf", mod, body)

    def post_tools_honda_keihin_mge(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin VFR1200F SC63 (MGE) 1 MiB .bin workflow."""
        from . import honda_keihin_mge_tune as mod

        return self._post_tools_standard_tune("honda-keihin-mge", "honda_keihin_mge", mod, body)

    def post_tools_honda_keihin_sc59(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CBR1000RR SC59 (MFL/MGP) 256 KiB .bin workflow."""
        from . import honda_keihin_sc59_tune as mod

        return self._post_tools_standard_tune("honda-keihin-sc59", "honda_keihin_sc59", mod, body)

    def post_tools_honda_keihin_sc57(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CBR1000RR SC57 (MEL) 256 KiB .bin workflow."""
        from . import honda_keihin_sc57_tune as mod

        return self._post_tools_standard_tune("honda-keihin-sc57", "honda_keihin_sc57", mod, body)

    def post_tools_honda_keihin_cbr600rr(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CBR600RR (PC37/PC40) 256 KiB .bin workflow."""
        from . import honda_keihin_cbr600rr_tune as mod

        return self._post_tools_standard_tune(
            "honda-keihin-cbr600rr", "honda_keihin_cbr600rr", mod, body
        )

    def post_tools_honda_keihin_cb650(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CB650/CBR650 (MJE/MKN) 256/512 KiB .bin workflow."""
        from . import honda_keihin_cb650_tune as mod

        return self._post_tools_standard_tune("honda-keihin-cb650", "honda_keihin_cb650", mod, body)

    def post_tools_honda_keihin_cb500(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CB500/CBR500 (MGZ/MJW) 256 KiB .bin workflow."""
        from . import honda_keihin_cb500_tune as mod

        return self._post_tools_standard_tune("honda-keihin-cb500", "honda_keihin_cb500", mod, body)

    def post_tools_honda_keihin_mfn(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CB1000R SC60 (MFN) 256 KiB .bin workflow."""
        from . import honda_keihin_mfn_tune as mod

        return self._post_tools_standard_tune("honda-keihin-mfn", "honda_keihin_mfn", mod, body)

    def post_tools_honda_keihin_mgm(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CB600F/CBR600F PC41 (MGM) 256 KiB .bin workflow."""
        from . import honda_keihin_mgm_tune as mod

        return self._post_tools_standard_tune("honda-keihin-mgm", "honda_keihin_mgm", mod, body)

    def post_tools_honda_keihin_mgj(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CBF1000F SC64 (MGJ) 256 KiB .bin workflow."""
        from . import honda_keihin_mgj_tune as mod

        return self._post_tools_standard_tune("honda-keihin-mgj", "honda_keihin_mgj", mod, body)

    def post_tools_honda_keihin_men(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CRF450R PE05 (MEN) 256 KiB half-populated .bin workflow."""
        from . import honda_keihin_men_tune as mod

        return self._post_tools_standard_tune("honda-keihin-men", "honda_keihin_men", mod, body)

    def post_tools_honda_keihin_mkh(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin X-ADV 750 RC95 (MKH) 512 KiB .bin workflow."""
        from . import honda_keihin_mkh_tune as mod

        return self._post_tools_standard_tune("honda-keihin-mkh", "honda_keihin_mkh", mod, body)

    def post_tools_honda_keihin_mjm(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin VFR800F RC79 (MJM) 512 KiB .bin workflow."""
        from . import honda_keihin_mjm_tune as mod

        return self._post_tools_standard_tune("honda-keihin-mjm", "honda_keihin_mjm", mod, body)

    def post_tools_honda_keihin_k61(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin BeAT POP eSP (K61) 256 KiB .bin workflow."""
        from . import honda_keihin_k61_tune as mod

        return self._post_tools_standard_tune("honda-keihin-k61", "honda_keihin_k61", mod, body)

    def post_tools_honda_keihin_h8c(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin small-bike H8/300H (56 KiB, 6 IDs) .bin workflow."""
        from . import honda_keihin_h8c_tune as mod

        return self._post_tools_standard_tune("honda-keihin-h8c", "honda_keihin_h8c", mod, body)

    def post_tools_honda_keihin_m16c(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin small-bike M16C/R8C (48/64/96 KiB, 22 IDs) .bin workflow."""
        from . import honda_keihin_m16c_tune as mod

        return self._post_tools_standard_tune("honda-keihin-m16c", "honda_keihin_m16c", mod, body)

    def post_tools_harley_delphi(self, body: dict) -> tuple[int, dict]:
        """Offline Harley-Davidson Delphi CAN/J1850 & Centurion .ori workflow."""
        from . import harley_delphi_tune as hdt

        allowed_by_action = {
            "inspect": {"action", "path", "map"},
            "verify": {"action", "path"},
            "preview": {
                "action",
                "path",
                "edits",
                "expected_source_sha256",
                "allow_checksum_repair",
            },
            "build": {
                "action",
                "path",
                "edits",
                "expected_source_sha256",
                "expected_output_sha256",
                "confirm",
                "allow_checksum_repair",
            },
            "extract-raw": {"action", "path", "confirm"},
            "export-xdf": {"action", "path", "title"},
        }
        action, err = _validate_tool_action("harley-delphi", body, allowed_by_action)
        if err is not None:
            return err
        try:
            if action == "inspect":
                return 200, hdt.inspect_harley_delphi(_arg(body, "path"), body.get("map"))
            if action == "verify":
                return 200, hdt.verify_harley_delphi(_arg(body, "path"))
            if action == "extract-raw":
                return 200, hdt.extract_harley_delphi_raw(
                    _arg(body, "path"), confirm=body.get("confirm", "")
                )
            if action in ("preview", "build"):
                allow_repair = body.get("allow_checksum_repair", False)
                if not isinstance(allow_repair, bool):
                    raise ValueError("allow_checksum_repair must be a boolean")
                if action == "preview":
                    meta, _ = hdt.preview_harley_delphi_build(
                        _arg(body, "path"),
                        body.get("edits", []),
                        expected_source_sha256=body.get("expected_source_sha256"),
                        allow_checksum_repair=allow_repair,
                    )
                    return 200, meta
                return 200, hdt.export_harley_delphi_build(
                    _arg(body, "path"),
                    _arg(body, "edits"),
                    expected_source_sha256=body.get("expected_source_sha256", ""),
                    expected_output_sha256=body.get("expected_output_sha256", ""),
                    confirm=body.get("confirm", ""),
                    allow_checksum_repair=allow_repair,
                )
            title = body.get("title")
            if title is not None and not isinstance(title, str):
                raise ValueError("title must be a string or null")
            return 200, hdt.export_harley_delphi_xdf(_arg(body, "path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_ktm_hex(self, body: dict) -> tuple[int, dict]:
        """Offline KTM Keihin TuneECU .hex inspect, verify, preview, build, or export-xdf."""
        from . import ktm_keihin_tune as mod

        return self._post_tools_standard_tune("ktm-hex", "ktm_hex", mod, body, xdf_fn="export_ktm_xdf")

    def post_tools_sagem_hex(self, body: dict) -> tuple[int, dict]:
        """Offline Sagem MC1000/MC2000 TuneECU .hex inspect, verify, preview, build, or export-xdf."""
        from . import sagem_tuneecu_tune as mod

        return self._post_tools_standard_tune(
            "sagem-hex", "sagem_hex", mod, body, xdf_fn="export_sagem_xdf"
        )

    def post_tools_delphi_mt05(self, body: dict) -> tuple[int, dict]:
        """Offline Delphi MT05.2 256 KiB .bin inspect, verify, preview, build, or export-xdf."""
        from . import delphi_mt05_tune as mod

        return self._post_tools_standard_tune("delphi-mt05", "delphi_mt05", mod, body)

    def post_tools_aracer_amx(self, body: dict) -> tuple[int, dict]:
        """Offline aRacer RC X-series .amx/.asx inspect, verify, diff, preview, or build."""
        from . import aracer_amx_tune as amxt

        allowed_by_action = {
            "inspect": {"action", "path", "table", "control_file", "scale_data", "key1", "key2"},
            "verify": {"action", "path", "control_file", "scale_data", "key1", "key2"},
            "diff": {"action", "path_a", "path_b", "control_file", "key1", "key2"},
            "preview": {
                "action", "path", "edits", "expected_source_sha256",
                "control_file", "key1", "key2", "last_save_time",
            },
            "build": {
                "action", "path", "edits", "expected_source_sha256",
                "expected_output_sha256", "confirm",
                "control_file", "key1", "key2", "last_save_time",
            },
        }
        action, err = _validate_tool_action("aracer-amx", body, allowed_by_action)
        if err is not None:
            return err
        try:
            if action == "inspect":
                return 200, amxt.inspect_aracer_amx(
                    _arg(body, "path"),
                    table=body.get("table"),
                    control_file=body.get("control_file"),
                    scale_data=body.get("scale_data"),
                    key1=body.get("key1"),
                    key2=body.get("key2"),
                )
            if action == "verify":
                return 200, amxt.verify_aracer_amx(
                    _arg(body, "path"),
                    control_file=body.get("control_file"),
                    scale_data=body.get("scale_data"),
                    key1=body.get("key1"),
                    key2=body.get("key2"),
                )
            if action == "diff":
                return 200, amxt.diff_aracer_amx(
                    _arg(body, "path_a"),
                    _arg(body, "path_b"),
                    control_file=body.get("control_file"),
                    key1=body.get("key1"),
                    key2=body.get("key2"),
                )
            if action == "preview":
                meta, _ = amxt.preview_aracer_amx_build(
                    _arg(body, "path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    control_file=body.get("control_file"),
                    key1=body.get("key1"),
                    key2=body.get("key2"),
                    last_save_time=body.get("last_save_time"),
                )
                return 200, meta
            return 200, amxt.export_aracer_amx_build(
                _arg(body, "path"),
                _arg(body, "edits"),
                expected_source_sha256=body.get("expected_source_sha256", ""),
                expected_output_sha256=body.get("expected_output_sha256", ""),
                confirm=body.get("confirm", ""),
                control_file=body.get("control_file"),
                key1=body.get("key1"),
                key2=body.get("key2"),
                last_save_time=body.get("last_save_time"),
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_fardriver_heb(self, body: dict) -> tuple[int, dict]:
        """Offline FarDriver 696-byte .heb inspect, verify, diff, preview, or build."""
        from . import fardriver_heb_tune as fdt

        allowed_by_action = {
            "inspect": {"action", "path", "kind", "editable_only", "factory_path"},
            "verify": {"action", "path", "factory_path"},
            "diff": {"action", "path_a", "path_b"},
            "preview": {
                "action", "path", "edits", "expected_source_sha256",
                "factory_path", "allow_untested_firmware",
            },
            "build": {
                "action", "path", "edits", "expected_source_sha256",
                "expected_output_sha256", "confirm",
                "factory_path", "allow_untested_firmware",
            },
        }
        action, err = _validate_tool_action("fardriver-heb", body, allowed_by_action)
        if err is not None:
            return err
        try:
            if action == "inspect":
                return 200, fdt.inspect_fardriver_heb(
                    body.get("path"),  # type: ignore[arg-type]
                    kind=body.get("kind"),
                    editable_only=body.get("editable_only", False),
                    factory_path=body.get("factory_path"),
                )
            if action == "verify":
                return 200, fdt.verify_fardriver_heb(
                    body.get("path"),  # type: ignore[arg-type]
                    factory_path=body.get("factory_path"),
                )
            if action == "diff":
                return 200, fdt.diff_fardriver_heb(
                    body.get("path_a"),  # type: ignore[arg-type]
                    body.get("path_b"),  # type: ignore[arg-type]
                )
            if action == "preview":
                meta, _ = fdt.preview_fardriver_heb_build(
                    body.get("path"),  # type: ignore[arg-type]
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    factory_path=body.get("factory_path"),
                    allow_untested_firmware=body.get("allow_untested_firmware", False),
                )
                return 200, meta
            return 200, fdt.export_fardriver_heb_build(
                body.get("path"),  # type: ignore[arg-type]
                body.get("edits"),  # type: ignore[arg-type]
                expected_source_sha256=body.get("expected_source_sha256", ""),
                expected_output_sha256=body.get("expected_output_sha256", ""),
                confirm=body.get("confirm", ""),
                factory_path=body.get("factory_path"),
                allow_untested_firmware=body.get("allow_untested_firmware", False),
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_votol_ini(self, body: dict) -> tuple[int, dict]:
        """Offline VOTOL EM 119-line .ini inspect, verify, diff, preview, or build."""
        from . import votol_ini_tune as vit

        allowed_by_action = {
            "inspect": {"action", "path", "group", "editable_only", "include_ports", "factory_path"},
            "verify": {"action", "path", "factory_path"},
            "diff": {"action", "path_a", "path_b"},
            "preview": {
                "action", "path", "edits", "expected_source_sha256", "factory_path",
            },
            "build": {
                "action", "path", "edits", "expected_source_sha256",
                "expected_output_sha256", "confirm", "factory_path",
            },
        }
        action, err = _validate_tool_action("votol-ini", body, allowed_by_action)
        if err is not None:
            return err
        try:
            if action == "inspect":
                return 200, vit.inspect_votol_ini(
                    body.get("path"),  # type: ignore[arg-type]
                    group=body.get("group"),
                    editable_only=body.get("editable_only", False),
                    include_ports=body.get("include_ports", False),
                    factory_path=body.get("factory_path"),
                )
            if action == "verify":
                return 200, vit.verify_votol_ini(
                    body.get("path"),  # type: ignore[arg-type]
                    factory_path=body.get("factory_path"),
                )
            if action == "diff":
                return 200, vit.diff_votol_ini(
                    body.get("path_a"),  # type: ignore[arg-type]
                    body.get("path_b"),  # type: ignore[arg-type]
                )
            if action == "preview":
                meta, _ = vit.preview_votol_ini_build(
                    body.get("path"),  # type: ignore[arg-type]
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    factory_path=body.get("factory_path"),
                )
                return 200, meta
            return 200, vit.export_votol_ini_build(
                body.get("path"),  # type: ignore[arg-type]
                body.get("edits"),  # type: ignore[arg-type]
                expected_source_sha256=body.get("expected_source_sha256", ""),
                expected_output_sha256=body.get("expected_output_sha256", ""),
                confirm=body.get("confirm", ""),
                factory_path=body.get("factory_path"),
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_vesc_xml(self, body: dict) -> tuple[int, dict]:
        """Offline inspect, verify, diff, preview, or build for VESC Tool XML files."""
        from . import vesc_xml_tune as vxt

        allowed_by_action = {
            "inspect": {
                "action", "path", "group", "editable_only", "schema_path", "factory_path",
            },
            "verify": {"action", "path", "schema_path", "factory_path"},
            "diff": {"action", "path_a", "path_b"},
            "preview": {
                "action", "path", "edits", "expected_source_sha256",
                "schema_path", "factory_path",
            },
            "build": {
                "action", "path", "edits", "expected_source_sha256",
                "expected_output_sha256", "confirm", "schema_path", "factory_path",
            },
        }
        action, err = _validate_tool_action(
            "vesc-xml", body, allowed_by_action, non_dict_error="request body must be a JSON object"
        )
        if err is not None:
            return err
        try:
            if action == "inspect":
                return 200, vxt.inspect_vesc_xml_file(
                    body.get("path"),  # type: ignore[arg-type]
                    group=body.get("group"),
                    editable_only=body.get("editable_only", False),
                    schema_path=body.get("schema_path"),
                    factory_path=body.get("factory_path"),
                )
            if action == "verify":
                return 200, vxt.verify_vesc_xml_file(
                    body.get("path"),  # type: ignore[arg-type]
                    schema_path=body.get("schema_path"),
                    factory_path=body.get("factory_path"),
                )
            if action == "diff":
                return 200, vxt.diff_vesc_xml_files(
                    body.get("path_a"),  # type: ignore[arg-type]
                    body.get("path_b"),  # type: ignore[arg-type]
                )
            if action == "preview":
                meta, _ = vxt.preview_vesc_xml_build(
                    body.get("path"),  # type: ignore[arg-type]
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    schema_path=body.get("schema_path"),
                    factory_path=body.get("factory_path"),
                )
                return 200, meta
            return 200, vxt.export_vesc_xml_build(
                body.get("path"),  # type: ignore[arg-type]
                body.get("edits"),  # type: ignore[arg-type]
                expected_source_sha256=body.get("expected_source_sha256", ""),
                expected_output_sha256=body.get("expected_output_sha256", ""),
                confirm=body.get("confirm", ""),
                schema_path=body.get("schema_path"),
                factory_path=body.get("factory_path"),
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_tunerstudio_msq(self, body: dict) -> tuple[int, dict]:
        """Offline inspect, verify, diff, preview, or build for TunerStudio .msq files."""
        from . import tunerstudio_msq_tune as tmt

        allowed_by_action = {
            "inspect": {
                "action", "path", "constant", "page", "kind", "editable_only", "ini_path",
            },
            "verify": {"action", "path", "ini_path"},
            "diff": {"action", "path_a", "path_b"},
            "preview": {"action", "path", "edits", "expected_source_sha256", "ini_path"},
            "build": {
                "action", "path", "edits", "expected_source_sha256",
                "expected_output_sha256", "confirm", "ini_path",
            },
        }
        action, err = _validate_tool_action(
            "tunerstudio-msq", body, allowed_by_action, non_dict_error="request body must be a JSON object"
        )
        if err is not None:
            return err
        try:
            if action == "inspect":
                return 200, tmt.inspect_msq_file(
                    body.get("path"),  # type: ignore[arg-type]
                    constant_name=body.get("constant"),
                    page=body.get("page"),
                    kind=body.get("kind"),
                    editable_only=body.get("editable_only", False),
                    ini_path=body.get("ini_path"),
                )
            if action == "verify":
                return 200, tmt.verify_msq_file(
                    body.get("path"),  # type: ignore[arg-type]
                    ini_path=body.get("ini_path"),
                )
            if action == "diff":
                return 200, tmt.diff_msq_files(
                    body.get("path_a"),  # type: ignore[arg-type]
                    body.get("path_b"),  # type: ignore[arg-type]
                )
            if action == "preview":
                meta, _ = tmt.preview_msq_build(
                    body.get("path"),  # type: ignore[arg-type]
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    ini_path=body.get("ini_path"),
                )
                return 200, meta
            return 200, tmt.export_msq_build(
                body.get("path"),  # type: ignore[arg-type]
                body.get("edits"),  # type: ignore[arg-type]
                expected_source_sha256=body.get("expected_source_sha256", ""),
                expected_output_sha256=body.get("expected_output_sha256", ""),
                confirm=body.get("confirm", ""),
                ini_path=body.get("ini_path"),
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_bazzaz_zfm(self, body: dict) -> tuple[int, dict]:
        """Offline inspect, verify, diff, preview, or build for Bazzaz Z-Fi .zfm1 maps."""
        from . import bazzaz_zfm_tune as bzt

        allowed_by_action = {
            "inspect": {"action", "path", "include_grid", "outlier_threshold"},
            "verify": {"action", "path", "outlier_threshold"},
            "diff": {"action", "path_a", "path_b"},
            "preview": {"action", "path", "edits", "expected_source_sha256"},
            "build": {
                "action", "path", "edits", "expected_source_sha256",
                "expected_output_sha256", "confirm",
            },
        }
        action, err = _validate_tool_action(
            "bazzaz-zfm", body, allowed_by_action, non_dict_error="request body must be a JSON object"
        )
        if err is not None:
            return err
        try:
            if action == "inspect":
                return 200, bzt.inspect_zfm_file(
                    body.get("path"),  # type: ignore[arg-type]
                    include_grid=body.get("include_grid", True),
                    outlier_threshold=body.get("outlier_threshold", 10),
                )
            if action == "verify":
                return 200, bzt.verify_zfm_file(
                    body.get("path"),  # type: ignore[arg-type]
                    outlier_threshold=body.get("outlier_threshold", 10),
                )
            if action == "diff":
                return 200, bzt.diff_zfm_files(
                    body.get("path_a"),  # type: ignore[arg-type]
                    body.get("path_b"),  # type: ignore[arg-type]
                )
            if action == "preview":
                meta, _ = bzt.preview_zfm_build(
                    body.get("path"),  # type: ignore[arg-type]
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                )
                return 200, meta
            return 200, bzt.export_zfm_build(
                body.get("path"),  # type: ignore[arg-type]
                body.get("edits"),  # type: ignore[arg-type]
                expected_source_sha256=body.get("expected_source_sha256", ""),
                expected_output_sha256=body.get("expected_output_sha256", ""),
                confirm=body.get("confirm", ""),
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_canopen_dcf(self, body: dict) -> tuple[int, dict]:
        """Offline inspect, verify, diff, preview, or build for CANopen CiA 306 .dcf files."""
        from . import canopen_dcf_tune as dcft

        allowed_by_action = {
            "inspect": {"action", "path", "object_id", "category", "search", "editable_only"},
            "verify": {"action", "path"},
            "diff": {"action", "path_a", "path_b"},
            "preview": {"action", "path", "edits", "expected_source_sha256"},
            "build": {
                "action", "path", "edits", "expected_source_sha256",
                "expected_output_sha256", "confirm",
            },
        }
        action, err = _validate_tool_action(
            "canopen-dcf", body, allowed_by_action, non_dict_error="request body must be a JSON object"
        )
        if err is not None:
            return err
        try:
            if action == "inspect":
                return 200, dcft.inspect_dcf_file(
                    body.get("path"),  # type: ignore[arg-type]
                    object_id=body.get("object_id"),
                    category=body.get("category"),
                    search=body.get("search"),
                    editable_only=body.get("editable_only", False),
                )
            if action == "verify":
                return 200, dcft.verify_dcf_file(body.get("path"))  # type: ignore[arg-type]
            if action == "diff":
                return 200, dcft.diff_dcf_files(
                    body.get("path_a"),  # type: ignore[arg-type]
                    body.get("path_b"),  # type: ignore[arg-type]
                )
            if action == "preview":
                meta, _ = dcft.preview_dcf_build(
                    body.get("path"),  # type: ignore[arg-type]
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                )
                return 200, meta
            return 200, dcft.export_dcf_build(
                body.get("path"),  # type: ignore[arg-type]
                body.get("edits"),  # type: ignore[arg-type]
                expected_source_sha256=body.get("expected_source_sha256", ""),
                expected_output_sha256=body.get("expected_output_sha256", ""),
                confirm=body.get("confirm", ""),
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_emublack_xml(self, body: dict) -> tuple[int, dict]:
        """Offline inspect, verify, diff, preview, build, or export-emubt for ECUMaster XML."""
        from . import emublack_xml_tune as emut

        allowed_by_action = {
            "inspect": {"action", "path", "symbol", "kind", "search"},
            "verify": {"action", "path"},
            "diff": {"action", "path_a", "path_b"},
            "preview": {"action", "path", "edits", "expected_source_sha256"},
            "build": {
                "action", "path", "edits", "expected_source_sha256",
                "expected_output_sha256", "confirm",
            },
            "export-emubt": {"action", "path", "tables", "edits", "confirm"},
        }
        action, err = _validate_tool_action(
            "emublack-xml", body, allowed_by_action, non_dict_error="request body must be a JSON object"
        )
        if err is not None:
            return err
        try:
            if action == "inspect":
                return 200, emut.inspect_emublack_file(
                    body.get("path"),  # type: ignore[arg-type]
                    symbol=body.get("symbol"),
                    kind=body.get("kind"),
                    search=body.get("search"),
                )
            if action == "verify":
                return 200, emut.verify_emublack_file(body.get("path"))  # type: ignore[arg-type]
            if action == "diff":
                return 200, emut.diff_emublack_files(
                    body.get("path_a"),  # type: ignore[arg-type]
                    body.get("path_b"),  # type: ignore[arg-type]
                )
            if action == "preview":
                meta, _ = emut.preview_emublack_build(
                    body.get("path"),  # type: ignore[arg-type]
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                )
                return 200, meta
            if action == "export-emubt":
                return 200, emut.export_emubt_file(
                    body.get("path"),  # type: ignore[arg-type]
                    body.get("tables"),  # type: ignore[arg-type]
                    edits=body.get("edits"),
                    confirm=body.get("confirm"),
                )
            return 200, emut.export_emublack_build(
                body.get("path"),  # type: ignore[arg-type]
                body.get("edits"),  # type: ignore[arg-type]
                expected_source_sha256=body.get("expected_source_sha256", ""),
                expected_output_sha256=body.get("expected_output_sha256", ""),
                confirm=body.get("confirm", ""),
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_maxxecu_save(self, body: dict) -> tuple[int, dict]:
        """Offline inspect, verify, diff, preview, or build for MaxxECU .MaxxECU-save XML."""
        from . import maxxecu_save_tune as mxt

        allowed_by_action = {
            "inspect": {"action", "path", "name", "kind", "search"},
            "verify": {"action", "path"},
            "diff": {"action", "path_a", "path_b"},
            "preview": {"action", "path", "edits", "expected_source_sha256"},
            "build": {
                "action", "path", "edits", "expected_source_sha256",
                "expected_output_sha256", "confirm",
            },
        }
        action, err = _validate_tool_action(
            "maxxecu-save", body, allowed_by_action, non_dict_error="request body must be a JSON object"
        )
        if err is not None:
            return err
        try:
            if action == "inspect":
                return 200, mxt.inspect_maxxecu_file(
                    body.get("path"),  # type: ignore[arg-type]
                    name=body.get("name"),
                    kind=body.get("kind"),
                    search=body.get("search"),
                )
            if action == "verify":
                return 200, mxt.verify_maxxecu_file(body.get("path"))  # type: ignore[arg-type]
            if action == "diff":
                return 200, mxt.diff_maxxecu_files(
                    body.get("path_a"),  # type: ignore[arg-type]
                    body.get("path_b"),  # type: ignore[arg-type]
                )
            if action == "preview":
                meta, _ = mxt.preview_maxxecu_build(
                    body.get("path"),  # type: ignore[arg-type]
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                )
                return 200, meta
            return 200, mxt.export_maxxecu_build(
                body.get("path"),  # type: ignore[arg-type]
                body.get("edits"),  # type: ignore[arg-type]
                expected_source_sha256=body.get("expected_source_sha256", ""),
                expected_output_sha256=body.get("expected_output_sha256", ""),
                confirm=body.get("confirm", ""),
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_walbro_hex(self, body: dict) -> tuple[int, dict]:
        """Offline inspect, verify, preview, build, or XDF export for Walbro ECUA-1 .hex."""
        from . import walbro_tuneecu_tune as wtt

        if not isinstance(body, dict):
            return 400, {"error": "request body must be a JSON object"}
        action = body.get("action")
        allowed = {
            "inspect": {"action", "path", "map"},
            "verify": {"action", "path"},
            "preview": {"action", "path", "edits", "expected_source_sha256", "allow_checksum_repair"},
            "build": {
                "action",
                "path",
                "edits",
                "expected_source_sha256",
                "expected_output_sha256",
                "confirm",
                "allow_checksum_repair",
            },
            "export-xdf": {"action", "path", "title"},
        }
        if not isinstance(action, str) or action not in allowed:
            return 400, {"error": "action must be one of inspect, verify, preview, build, export-xdf"}
        extra = set(body.keys()) - allowed[action]
        if extra:
            return 400, {"error": f"unexpected field(s) for action {action!r}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, wtt.inspect_walbro_hex(_arg(body, "path"), map_name=body.get("map"))
            if action == "verify":
                return 200, wtt.verify_walbro_hex(_arg(body, "path"))
            if action == "preview":
                allow_repair = body.get("allow_checksum_repair", False)
                if not isinstance(allow_repair, bool):
                    raise ValueError("allow_checksum_repair must be a boolean")
                meta, _ = wtt.preview_walbro_hex_build(
                    _arg(body, "path"),
                    _arg(body, "edits"),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                allow_repair = body.get("allow_checksum_repair", False)
                if not isinstance(allow_repair, bool):
                    raise ValueError("allow_checksum_repair must be a boolean")
                return 200, wtt.export_walbro_hex_build(
                    _arg(body, "path"),
                    _arg(body, "edits"),
                    expected_source_sha256=body.get("expected_source_sha256", ""),
                    expected_output_sha256=body.get("expected_output_sha256", ""),
                    confirm=body.get("confirm", ""),
                    allow_checksum_repair=allow_repair,
                )
            title = body.get("title")
            if title is not None and not isinstance(title, str):
                raise ValueError("title must be a string or null")
            return 200, wtt.export_walbro_xdf(_arg(body, "path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_yamaha_rl78(self, body: dict[str, Any]) -> tuple[int, Any]:
        """Strictly read-only Yamaha RL78/F13 R5F10PLH slice inspector & XDF export."""
        from . import yamaha_rl78_tune as yrt

        action = body.get("action")
        allowed_by_action: dict[str, set[str]] = {
            "verify": {"action", "path"},
            "inspect": {"action", "path", "map"},
            "export-xdf": {"action", "path", "title", "install_to_user_xdfs"},
        }
        if not isinstance(action, str) or action not in allowed_by_action:
            return 400, {"error": "action must be one of: verify, inspect, export-xdf (read-only)"}
        extra = set(body.keys()) - allowed_by_action[action]
        if extra:
            return 400, {"error": f"unexpected field(s) for action {action!r}: {sorted(extra)}"}
        try:
            if action == "verify":
                return 200, yrt.verify_yamaha_rl78_file(_arg(body, "path"))
            if action == "inspect":
                return 200, yrt.inspect_yamaha_rl78_file(_arg(body, "path"), table_name=body.get("map"))
            return 200, yrt.export_yamaha_rl78_xdf(
                _arg(body, "path"),
                title=body.get("title"),
                install_to_user_xdfs=body.get("install_to_user_xdfs", False),
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_romraider_xml(self, body: dict[str, Any]) -> tuple[int, Any]:
        """Read-only RomRaider / EcuFlash XML inspector, ROM matcher, and XDF converter."""
        from . import romraider_xml as rr

        action = body.get("action")
        allowed_by_action: dict[str, set[str]] = {
            "inspect": {"action", "path", "xmlid", "search", "limit"},
            "identify": {"action", "path", "image_path"},
            "export-xdf": {"action", "path", "xmlid", "title", "install_to_user_xdfs"},
            "from-xdf": {
                "action", "path", "xmlid", "make", "model", "memmodel",
                "filesize", "internalidaddress", "internalidstring",
            },
        }
        if not isinstance(action, str) or action not in allowed_by_action:
            return 400, {"error": "action must be one of: inspect, identify, export-xdf, from-xdf"}
        extra = set(body.keys()) - allowed_by_action[action]
        if extra:
            return 400, {"error": f"unexpected field(s) for action {action!r}: {sorted(extra)}"}
        try:
            if action == "inspect":
                limit = body.get("limit", 200)
                return 200, rr.inspect_romraider_file(
                    _arg(body, "path"),
                    xmlid=body.get("xmlid"),
                    search=body.get("search"),
                    limit=limit,
                )
            if action == "identify":
                return 200, rr.identify_romraider_image(_arg(body, "path"), _arg(body, "image_path"))
            if action == "from-xdf":
                return 200, rr.export_xdf_to_romraider_xml(
                    _arg(body, "path"),
                    xmlid=body.get("xmlid"),
                    make=body.get("make"),
                    model=body.get("model"),
                    memmodel=body.get("memmodel"),
                    filesize=body.get("filesize"),
                    internalidaddress=body.get("internalidaddress"),
                    internalidstring=body.get("internalidstring"),
                )
            return 200, rr.export_romraider_xdf(
                _arg(body, "path"),
                xmlid=body.get("xmlid"),
                title=body.get("title"),
                install_to_user_xdfs=body.get("install_to_user_xdfs", False),
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_hex_image(self, body: dict[str, Any]) -> tuple[int, Any]:
        """Intel HEX / Motorola S-Record <-> flat binary inspect, convert, and diff."""
        from . import hex_image as hi

        action = body.get("action")
        allowed_by_action: dict[str, set[str]] = {
            "inspect": {"action", "path"},
            "to-bin": {"action", "path", "base_address", "size", "fill_byte"},
            "from-bin": {"action", "path", "format", "base_address", "bytes_per_line", "skip_fill"},
            "diff": {"action", "path", "other_path", "base_address", "fill_byte", "limit"},
            "slice": {"action", "path", "start", "end", "length", "base_address", "fill_byte"},
            "merge": {
                "action", "inputs", "path", "other_path", "other_base_address",
                "base_address", "fill_byte", "format", "output_format",
                "allow_overlap", "bytes_per_line", "skip_fill",
            },
        }
        if not isinstance(action, str) or action not in allowed_by_action:
            return 400, {"error": "action must be one of: inspect, to-bin, from-bin, diff, slice, merge"}
        extra = set(body.keys()) - allowed_by_action[action]
        if extra:
            return 400, {"error": f"unexpected field(s) for action {action!r}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, hi.inspect_hex_file(_arg(body, "path"))
            if action == "to-bin":
                return 200, hi.convert_hex_to_bin(
                    _arg(body, "path"),
                    base_address=body.get("base_address"),
                    size=body.get("size"),
                    fill_byte=body.get("fill_byte", 0xFF),
                )
            if action == "from-bin":
                return 200, hi.convert_bin_to_hex(
                    _arg(body, "path"),
                    fmt=body.get("format", "ihex"),
                    base_address=body.get("base_address", 0),
                    bytes_per_line=body.get("bytes_per_line", 16),
                    skip_fill=body.get("skip_fill"),
                )
            if action == "slice":
                raw_start = body.get("start")
                start_val: int | str = 0 if raw_start is None else raw_start
                return 200, hi.slice_hex_image(
                    _arg(body, "path"),
                    start=start_val,
                    end=body.get("end"),
                    length=body.get("length"),
                    base_address=body.get("base_address"),
                    fill_byte=body.get("fill_byte", 0xFF),
                )
            if action == "merge":
                inputs = body.get("inputs")
                if inputs is None:
                    p1 = _arg(body, "path")
                    p2 = _arg(body, "other_path")
                    inputs = [
                        {"path": p1, "base_address": body.get("base_address")},
                        {"path": p2, "base_address": body.get("other_base_address")},
                    ]
                return 200, hi.merge_hex_images(
                    inputs,
                    fill_byte=body.get("fill_byte", 0xFF),
                    output_format=str(body.get("output_format") or body.get("format") or "bin"),
                    base_address=body.get("base_address") if body.get("inputs") is not None else None,
                    allow_overlap=bool(body.get("allow_overlap", False)),
                    bytes_per_line=body.get("bytes_per_line", 16),
                    skip_fill=body.get("skip_fill"),
                )
            return 200, hi.diff_hex_images(
                _arg(body, "path"),
                _arg(body, "other_path"),
                base_address=body.get("base_address"),
                fill_byte=body.get("fill_byte", 0xFF),
                limit=body.get("limit", 200),
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_asam_a2l(self, body: dict[str, Any]) -> tuple[int, Any]:
        """ASAM MCD-2 MC (ASAP2 .a2l) inspector and TunerPro 1.60 XDF exporter."""
        from . import asam_a2l as a2l

        action = body.get("action")
        allowed_by_action: dict[str, set[str]] = {
            "inspect": {"action", "path", "search", "group", "limit"},
            "export-xdf": {
                "action", "path", "image_path", "base_offset", "search", "group",
                "title", "limit", "install_to_user_xdfs",
            },
            "from-xdf": {"action", "path", "project", "module", "base_offset"},
        }
        if not isinstance(action, str) or action not in allowed_by_action:
            return 400, {"error": "action must be one of: inspect, export-xdf, from-xdf"}
        extra = set(body.keys()) - allowed_by_action[action]
        if extra:
            return 400, {"error": f"unexpected field(s) for action {action!r}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, a2l.inspect_a2l_file(
                    _arg(body, "path"),
                    search=body.get("search"),
                    group=body.get("group"),
                    limit=body.get("limit", 200),
                )
            if action == "from-xdf":
                return 200, a2l.export_xdf_to_a2l(
                    _arg(body, "path"),
                    project=body.get("project"),
                    module=body.get("module"),
                    base_offset=body.get("base_offset", 0),
                )
            return 200, a2l.export_a2l_xdf(
                _arg(body, "path"),
                base_offset=body.get("base_offset", 0),
                search=body.get("search"),
                group=body.get("group"),
                title=body.get("title"),
                limit=body.get("limit", 2000),
                image_path=body.get("image_path") or None,
                install_to_user_xdfs=body.get("install_to_user_xdfs", False),
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_denso_draft(self, body: dict[str, Any]) -> tuple[int, Any]:
        """Denso SuperH/M32R descriptor-table scanner, pair diff, and draft XDF exporter."""
        from . import denso_draft_tune as ddt

        action = body.get("action")
        allowed_by_action: dict[str, set[str]] = {
            "scan": {"action", "path", "position", "limit"},
            "scan-inline": {
                "action", "path", "start", "end", "byteorder", "min_axis", "max_axis",
                "require_ordered", "require_aligned_pointers", "limit",
                "export_xdf", "profile", "family", "provenance", "title",
                "max_tables", "install_to_user_xdfs",
            },
            "compare": {"action", "path", "other_path", "position"},
            "sites": {"action", "path", "other_path", "position", "gap"},
            "export-xdf": {
                "action", "path", "profile", "family", "provenance", "title",
                "position", "max_tables", "install_to_user_xdfs",
            },
        }
        if not isinstance(action, str) or action not in allowed_by_action:
            return 400, {"error": "action must be one of: scan, scan-inline, compare, sites, export-xdf"}
        extra = set(body.keys()) - allowed_by_action[action]
        if extra:
            return 400, {"error": f"unexpected field(s) for action {action!r}: {sorted(extra)}"}
        try:
            if action == "scan":
                return 200, ddt.scan_denso_file(
                    _arg(body, "path"),
                    position=body.get("position"),
                    limit=body.get("limit", 500),
                )
            if action == "scan-inline":
                return 200, ddt.scan_denso_inline(
                    _arg(body, "path"),
                    start=body.get("start", 0),
                    end=body.get("end"),
                    byteorder=str(body.get("byteorder") or "little"),
                    min_axis=body.get("min_axis", 2),
                    max_axis=body.get("max_axis", 64),
                    require_ordered=body.get("require_ordered", True),
                    require_aligned_pointers=body.get("require_aligned_pointers", True),
                    limit=body.get("limit", 500),
                    export_xdf=body.get("export_xdf", False),
                    profile=body.get("profile", "denso_rh850_inline_unidentified"),
                    family=body.get("family", "Denso RH850 inline (draft)"),
                    provenance=body.get(
                        "provenance",
                        "Local user-supplied dump inline descriptor scan (unreviewed, unnamed)",
                    ),
                    title=body.get("title"),
                    max_tables=body.get("max_tables", 512),
                    install_to_user_xdfs=body.get("install_to_user_xdfs", False),
                )
            if action == "compare":
                return 200, ddt.compare_denso_files(
                    _arg(body, "path"),
                    _arg(body, "other_path"),
                    position=body.get("position"),
                )
            if action == "sites":
                return 200, ddt.describe_denso_sites(
                    _arg(body, "path"),
                    _arg(body, "other_path"),
                    position=body.get("position"),
                    gap=body.get("gap", 4),
                )
            return 200, ddt.export_denso_draft_xdf(
                _arg(body, "path"),
                profile=body.get("profile", "denso_draft_unidentified"),
                family=body.get("family", "Denso SuperH/M32R (draft)"),
                provenance=body.get(
                    "provenance",
                    "Local user-supplied dump descriptor scan (unreviewed, unnamed)",
                ),
                title=body.get("title"),
                position=body.get("position"),
                max_tables=body.get("max_tables", 512),
                install_to_user_xdfs=body.get("install_to_user_xdfs", False),
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_winols_csv(self, body: dict[str, Any]) -> tuple[int, Any]:
        """WinOLS map-list CSV ↔ TunerPro 1.60 XDF inspection and conversion."""
        from . import winols_csv as wc

        action = body.get("action")
        allowed_by_action: dict[str, set[str]] = {
            "inspect": {"action", "path", "search", "folder"},
            "to-xdf": {
                "action", "path", "base_offset", "search", "folder", "title",
                "max_items", "install_to_user_xdfs", "tag",
            },
            "from-xdf": {"action", "path", "tag"},
        }
        if not isinstance(action, str) or action not in allowed_by_action:
            return 400, {"error": "action must be one of: inspect, to-xdf, from-xdf"}
        extra = set(body.keys()) - allowed_by_action[action]
        if extra:
            return 400, {"error": f"unexpected field(s) for action {action!r}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, wc.inspect_winols_csv(
                    _arg(body, "path"),
                    search=body.get("search"),
                    folder=body.get("folder"),
                )
            if action == "to-xdf":
                if not isinstance(body.get("install_to_user_xdfs", False), bool):
                    return 400, {"error": "install_to_user_xdfs must be a boolean"}
                return 200, wc.export_winols_csv_to_xdf(
                    _arg(body, "path"),
                    base_offset=body.get("base_offset", 0),
                    search=body.get("search"),
                    folder=body.get("folder"),
                    title=body.get("title"),
                    max_items=body.get("max_items", 2000),
                    install_to_user_xdfs=body.get("install_to_user_xdfs", False),
                    tag=str(body.get("tag") or "winols-csv"),
                )
            return 200, wc.export_xdf_to_winols_csv(
                _arg(body, "path"),
                tag=str(body.get("tag") or "xdf-export"),
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_xdf_tools(self, body: dict[str, Any]) -> tuple[int, Any]:
        """Local XDF audit, decrypt, diff, byte-exact relocator, and SUM1.0 verify."""
        from . import xdf_tools as xt

        action = body.get("action")
        allowed_by_action: dict[str, set[str]] = {
            "audit": {"action", "path", "image_path", "address_base"},
            "decrypt-inspect": {"action", "path"},
            "decrypt": {"action", "path", "password", "install_to_user_xdfs", "tag"},
            "diff": {"action", "path", "other_path", "limit"},
            "merge": {"action", "path", "other_path", "on_conflict", "title", "install_to_user_xdfs", "tag"},
            "relocate": {
                "action", "path", "source_image_path", "target_image_path",
                "source_base", "target_base", "min_bytes", "min_distinct_bytes",
                "max_hits", "export_xdf", "install_to_user_xdfs", "tag",
            },
            "verify-sum10": {
                "action", "image_path", "path", "data_start", "data_end",
                "store_address", "data_size_bits", "store_size_bits",
                "little_endian", "mode",
            },
            "export-values": {
                "action", "path", "image_path", "address_base",
                "table", "include_constants", "tag",
            },
            "diff-images": {
                "action", "path", "source_image_path", "target_image_path", "address_base",
            },
            "verify-checksums": {
                "action", "path", "image_path", "little_endian", "data_size_bits", "address_base",
            },
            "repair-checksums": {
                "action", "path", "image_path", "little_endian", "data_size_bits",
                "address_base", "dry_run", "expected_image_sha256", "confirm", "tag",
            },
        }
        if not isinstance(action, str) or action not in allowed_by_action:
            return 400, {"error": "action must be one of: audit, decrypt-inspect, decrypt, diff, merge, relocate, verify-sum10, export-values, diff-images, verify-checksums, repair-checksums"}
        extra = set(body.keys()) - allowed_by_action[action]
        if extra:
            return 400, {"error": f"unexpected field(s) for action {action!r}: {sorted(extra)}"}
        try:
            if action == "audit":
                return 200, xt.audit_xdf_file(
                    _arg(body, "path"),
                    image_path=body.get("image_path") or None,
                    address_base=body.get("address_base", 0),
                )
            if action == "decrypt-inspect":
                return 200, xt.inspect_xdf_encryption(_arg(body, "path"))
            if action == "decrypt":
                if not isinstance(body.get("install_to_user_xdfs", False), bool):
                    return 400, {"error": "install_to_user_xdfs must be a boolean"}
                return 200, xt.decrypt_xdf_file(
                    _arg(body, "path"),
                    password=body.get("password"),
                    install_to_user_xdfs=body.get("install_to_user_xdfs", False),
                    tag=str(body.get("tag") or "decrypted"),
                )
            if action == "merge":
                if not isinstance(body.get("install_to_user_xdfs", False), bool):
                    return 400, {"error": "install_to_user_xdfs must be a boolean"}
                return 200, xt.merge_xdf_files(
                    _arg(body, "path"),
                    _arg(body, "other_path"),
                    on_conflict=str(body.get("on_conflict") or "skip"),
                    title=(str(body["title"]) if body.get("title") is not None else None),
                    install_to_user_xdfs=body.get("install_to_user_xdfs", False),
                    tag=str(body.get("tag") or "merged"),
                )
            if action == "diff":
                return 200, xt.diff_xdf_files(
                    _arg(body, "path"),
                    _arg(body, "other_path"),
                    limit=int(body.get("limit", 500)),
                )
            if action == "relocate":
                for bkey in ("export_xdf", "install_to_user_xdfs"):
                    if not isinstance(body.get(bkey, False), bool):
                        return 400, {"error": f"{bkey} must be a boolean"}
                return 200, xt.relocate_xdf_tables(
                    _arg(body, "path"),
                    _arg(body, "source_image_path"),
                    _arg(body, "target_image_path"),
                    source_base=body.get("source_base", 0),
                    target_base=body.get("target_base", 0),
                    min_bytes=int(body.get("min_bytes", 16)),
                    min_distinct_bytes=int(body.get("min_distinct_bytes", 4)),
                    max_hits=int(body.get("max_hits", 10)),
                    export_xdf=body.get("export_xdf", False),
                    install_to_user_xdfs=body.get("install_to_user_xdfs", False),
                    tag=str(body.get("tag") or "relocated"),
                )
            if action == "export-values":
                return 200, xt.export_xdf_values_csv(
                    _arg(body, "path"),
                    _arg(body, "image_path"),
                    address_base=body.get("address_base", 0),
                    table=body.get("table") or None,
                    include_constants=bool(body.get("include_constants", True)),
                    tag=str(body.get("tag") or "values"),
                )
            if action == "diff-images":
                return 200, xt.diff_xdf_images(
                    _arg(body, "path"),
                    _arg(body, "source_image_path"),
                    _arg(body, "target_image_path"),
                    address_base=body.get("address_base"),
                )
            if action == "verify-checksums":
                return 200, xt.verify_xdf_checksums(
                    _arg(body, "path"),
                    _arg(body, "image_path"),
                    little_endian=body.get("little_endian"),
                    data_size_bits=body.get("data_size_bits"),
                    address_base=body.get("address_base", 0),
                )
            if action == "repair-checksums":
                return 200, xt.repair_xdf_checksums(
                    _arg(body, "path"),
                    _arg(body, "image_path"),
                    little_endian=body.get("little_endian"),
                    data_size_bits=body.get("data_size_bits"),
                    address_base=body.get("address_base", 0),
                    dry_run=body.get("dry_run", False),
                    expected_image_sha256=body.get("expected_image_sha256"),
                    confirm=body.get("confirm"),
                    tag=str(body.get("tag") or "repaired"),
                )
            img = body.get("image_path") or body.get("path")
            if not img:
                return 400, {"error": "image_path is required for verify-sum10"}
            return 200, xt.verify_xdf_sum10(
                str(img),
                data_start=_arg(body, "data_start"),
                data_end=_arg(body, "data_end"),
                store_address=_arg(body, "store_address"),
                data_size_bits=int(body.get("data_size_bits", 16)),
                store_size_bits=int(body.get("store_size_bits", 16)),
                little_endian=bool(body.get("little_endian", False)),
                mode=str(body.get("mode") or "sum"),
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_bin_patch(self, body: dict[str, Any]) -> tuple[int, Any]:
        """Create, inspect, preview-apply, and apply gob-json/IPS/IPS32 binary patches."""
        from . import bin_patch as bp

        action = body.get("action")
        allowed_by_action: dict[str, set[str]] = {
            "create": {"action", "path", "other_path", "format", "note", "tag"},
            "inspect": {"action", "patch_path", "path", "patch_index", "patch_name"},
            "preview-apply": {"action", "path", "patch_path", "other_path", "reverse", "patch_index", "patch_name"},
            "apply": {
                "action", "path", "patch_path", "other_path", "reverse",
                "patch_index", "patch_name",
                "expected_source_sha256", "expected_output_sha256", "confirm", "tag",
            },
        }
        if not isinstance(action, str) or action not in allowed_by_action:
            return 400, {"error": "action must be one of: create, inspect, preview-apply, apply"}
        extra = set(body.keys()) - allowed_by_action[action]
        if extra:
            return 400, {"error": f"unexpected field(s) for action {action!r}: {sorted(extra)}"}
        try:
            if action == "create":
                return 200, bp.create_bin_patch(
                    _arg(body, "path"),
                    _arg(body, "other_path"),
                    fmt=str(body.get("format") or "gob-json"),
                    note=str(body.get("note") or ""),
                    tag=str(body.get("tag") or "patch"),
                )
            if action == "inspect":
                pp = body.get("patch_path") or body.get("path")
                if not pp:
                    return 400, {"error": "patch_path is required for inspect"}
                return 200, bp.inspect_bin_patch(
                    str(pp),
                    patch_index=body.get("patch_index"),
                    patch_name=body.get("patch_name"),
                )
            if not isinstance(body.get("reverse", False), bool):
                return 400, {"error": "reverse must be a boolean"}
            pp = body.get("patch_path") or body.get("other_path")
            if not pp:
                return 400, {"error": "patch_path is required"}
            if action == "preview-apply":
                return 200, bp.preview_apply_bin_patch(
                    _arg(body, "path"),
                    str(pp),
                    reverse=body.get("reverse", False),
                    patch_index=body.get("patch_index"),
                    patch_name=body.get("patch_name"),
                )
            return 200, bp.apply_bin_patch(
                _arg(body, "path"),
                str(pp),
                expected_source_sha256=body.get("expected_source_sha256"),
                expected_output_sha256=body.get("expected_output_sha256"),
                confirm=body.get("confirm"),
                reverse=body.get("reverse", False),
                patch_index=body.get("patch_index"),
                patch_name=body.get("patch_name"),
                tag=str(body.get("tag") or "patched"),
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_offline_editors(self, body: dict[str, Any]) -> tuple[int, Any]:
        """List unified offline tune editors or auto-detect a local file's editor."""
        from . import offline_editors as oe

        action = body.get("action")
        allowed_by_action: dict[str, set[str]] = {
            "list": {"action"},
            "detect": {"action", "path"},
        }
        if not isinstance(action, str) or action not in allowed_by_action:
            return 400, {"error": "action must be one of: list, detect"}
        extra = set(body.keys()) - allowed_by_action[action]
        if extra:
            return 400, {"error": f"unexpected field(s) for action {action!r}: {sorted(extra)}"}
        try:
            if action == "list":
                return 200, oe.editor_catalog()
            return 200, oe.detect_offline_editor(_arg(body, "path"))
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

