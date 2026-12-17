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
