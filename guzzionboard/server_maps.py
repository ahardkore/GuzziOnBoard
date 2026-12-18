"""TunerPro XDF map, validation, and guided-tuning HTTP API handlers.

Mixed into :class:`guzzionboard.server.Api` so every ``Api`` method keeps its
existing name and contract. Calls to ``available_xdfs``, ``build_tune``,
``load_recommendation_packages``, ``load_checksum_providers``, and
``checksum_provider_by_id`` resolve through :mod:`guzzionboard.server` at call
time so module-level monkeypatches on ``guzzionboard.server`` remain honored
without introducing a circular import.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import secrets
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import (
    definition_authoring,
    ecu_image_checksums,
    honda_checksum_research,
    honda_keihin_offline,
    honda_mgz,
    honda_tuning,
    resources,
    tune_readiness,
    tune_workflow,
)
from .catalog import CatalogError
from .checksums import PLUGIN_DIR as CHECKSUM_PLUGIN_DIR
from .checksums import ChecksumUnavailable
from .diagnostics import NotConnected
from .firmware import FirmwareImage
from .map_analysis import LogAnalysisError, analyze_fuel_log
from .maps import (
    BUNDLED_XDF_DIR,
    XDF_DIR,
    XdfError,
    XdfFile,
    fitment,
    group_xdfs,
    library_payload,
    read_xdf_bytes,
)
from .physical_validation import VALIDATION_DIR as PHYSICAL_VALIDATION_DIR
from .physical_validation import PhysicalValidationError
from .physical_validation import load_manifests as load_physical_validation
from .physical_validation import validate_manifest as validate_physical_manifest
from .programming import ProgrammingError
from .recommendations import PACKAGE_DIR as RECOMMENDATION_PACKAGE_DIR
from .recommendations import RecommendationPackageError
from .recommendations import validate_package as validate_recommendation_package
from .server_tune_tools import _arg
from .tuning import (
    CUSTOM_RECOMMENDATION_MODES,
    TUNING_ACKNOWLEDGEMENT,
    TuningError,
    prepare_tune,
)

if TYPE_CHECKING:
    from .programming import ProgrammingService
    from .workstation import Workstation


class MapsMixin:
    """XDF library, rendering, log analysis, and guided-tuning routes for :class:`Api`."""

    if TYPE_CHECKING:
        ws: Workstation
        _tune: tune_workflow.TuneWorkflow

        def _programming(self) -> ProgrammingService: ...

    def get_map_library(self, query: dict) -> tuple[int, dict]:
        """Table-level index of the bundled definitions, for the library finder.

        Reading this never parses an image and never selects a file, so it is
        safe to call before a motorcycle is connected: it is the table of
        contents of the XDF library, not a calibration.
        """
        return 200, library_payload()

    def get_maps(self, query: dict) -> tuple[int, dict]:
        from . import server as _server

        xdfs = _server.available_xdfs()
        described = [x.describe() for x in xdfs]
        # What the bike on the bench is, so the chooser can separate the
        # definitions that belong to it from the ones that do not. A map
        # from the wrong ECU family is not "a slightly wrong map": it is a
        # different calibration layout at the same addresses.
        vehicle = (self.ws.status() or {}).get("selection") or {}
        ecu = vehicle.get("ecu") or {}
        base_map = None
        if self.ws.service is not None:
            try:
                base_map = self._programming().base_map_status("flash")
            except (NotConnected, ProgrammingError):
                base_map = None
        return 200, {
            "directory": str(XDF_DIR),
            "bundled_directory": str(BUNDLED_XDF_DIR),
            "xdfs": described,
            "groups": group_xdfs(described),
            "vehicle": {
                "make": vehicle.get("make", ""),
                "model": vehicle.get("model", ""),
                "ecu_id": ecu.get("id", ""),
                "ecu_family": ecu.get("family", ""),
            },
            "base_map": base_map,
            "build": {
                "available": True,
                "acknowledgement": TUNING_ACKNOWLEDGEMENT,
                "requires_recommendation_evidence": True,
                "custom_modes": list(CUSTOM_RECOMMENDATION_MODES),
                "note": (
                    "Map builds are new files made from a hashed source. External "
                    "recommendations require an HTTP(S) URL; custom operator, dyno "
                    "and wideband AFR-log builds record local rationale and optional "
                    "SHA-256 provenance."
                ),
            },
        }

    def _load_xdf(self, ref: str) -> XdfFile:
        """An XDF from the plugin/bundled directories (by filename or title),
        or a path.

        Filenames are tried first and titles only afterwards, because XDF
        titles are not unique - several unrelated files call themselves
        "15M Marelli". An ambiguous title is refused rather than resolved
        by accident: picking the wrong definition silently mislabels every
        table in the dump.
        """
        if not isinstance(ref, str) or not ref.strip():
            raise XdfError("an 'xdf' (filename, title, or .xdf path) string is required")
        from . import server as _server

        catalogue = _server.available_xdfs()
        for xdf in catalogue:
            if xdf.path and Path(xdf.path).name == ref:
                return xdf
        by_title = [x for x in catalogue if x.title and x.title == ref]
        if len(by_title) == 1:
            return by_title[0]
        if len(by_title) > 1:
            names = ", ".join(sorted(Path(x.path).name for x in by_title))
            raise XdfError(
                f"{ref!r} is the title of {len(by_title)} different "
                f"definitions ({names}); select one by filename"
            )
        if Path(ref).suffix.lower() == ".xdf":
            return XdfFile.from_file(ref)
        raise XdfError(
            f"no XDF named {ref!r} in {XDF_DIR} or {BUNDLED_XDF_DIR}, "
            f"and not a .xdf path either"
        )

    @staticmethod
    def _address_base(body: dict) -> int | None:
        base = body.get("address_base")
        if base in (None, ""):
            return None
        try:
            return int(str(base), 0)
        except ValueError:
            raise XdfError(f"address_base {base!r} is not a number") from None

    @staticmethod
    def _reject_centurion_container(image: FirmwareImage) -> None:
        """Centurion files have not been decoded as raw ECU images."""
        if (Path(image.path or "").suffix.lower() == ".ori"
                or (image.data.startswith(b"Delphi") and image.data[6:7] in (b"\x00", b" "))):
            raise TuningError(
                "Centurion .ori or Delphi-like containers are not raw ECU images; "
                "inspect their header locally instead of rendering or editing them as XDF data"
            )

    def _map_source(
        self, body: dict, *, allow_centurion: bool = False
    ) -> tuple[FirmwareImage, bool, dict | None]:
        """Resolve an explicit image or the protected base-map vault copy."""
        use_base = bool(body.get("use_base_map"))
        status = None
        if use_base:
            region = str(body.get("region") or "flash")
            status = self._programming().base_map_status(region)
            if not status.get("intact"):
                raise TuningError(
                    status.get("reason") or
                    "no intact base map is available for this ECU"
                )
            path: Any = status.get("path")
        else:
            path = body.get("path")
            if not isinstance(path, str) or not path.strip():
                raise TuningError(
                    "an image 'path' is required, or set use_base_map=true"
                )
            # Mark an explicitly named vault file accurately.  Failure to ask
            # the vault (for example while working offline) merely leaves it
            # as a non-base source; it never promotes a file by assumption.
            if self.ws.service is not None:
                try:
                    candidate = self._programming().base_map_status(
                        str(body.get("region") or "flash")
                    )
                    if candidate.get("intact"):
                        left = Path(str(path)).expanduser().resolve()
                        right = Path(str(candidate.get("path"))).expanduser().resolve()
                        if left == right:
                            status = candidate
                except (OSError, NotConnected, ProgrammingError):
                    pass
        try:
            image = FirmwareImage.from_file(path)
            if not allow_centurion:
                self._reject_centurion_container(image)
        except OSError as exc:
            raise TuningError(str(exc)) from exc
        return image, bool(status and status.get("intact")), status

    @staticmethod
    def _family_tokens(value: str) -> set[str]:
        compact = re.sub(r"[^A-Z0-9]", "", str(value or "").upper())
        return set(re.findall(
            r"CBR1000RR2012US|CB500MGZA03|CBR1000RRMEL|CB500MJW|CRF110FKYKD12|MSX125K26911|MSX125K26B13|MSX125K26C31|Z125MK0FA01|MIUG3|MIU1|MBC1|5AM2|5AM|16M|15RC|15M|15P|59M|7SM|5SM|5DM|11MP|P7|P8|BUE(?:IA|IB|JA|KA|CB|GB|GC|OD|WD|YD|ZD|3D)|B3R[123]D",
            compact,
        ))

    def _check_build_fitment(self, xdf: XdfFile, image: FirmwareImage) -> None:
        """A mismatched XDF may be viewed, but it may never build bytes."""
        xdf_info = fitment(xdf.path)
        xdf_family = str(xdf_info.get("family") or "")
        if xdf_info.get("research_only"):
            raise TuningError("this XDF is research-only: rendering and research preview are allowed, but building an image is not")
        if xdf_family == "CBR1000RR-2012-US":
            selection = self.ws.selection
            if (xdf.file_sha256 != honda_tuning.XDF_SHA256
                    or image.sha256 != honda_tuning.SOURCE_SHA256
                    or image.size != honda_tuning.IMAGE_SIZE
                    or selection.make.lower() != "honda"
                    or selection.model != "CBR1000RR (US)"
                    or selection.year != 2012
                    or not selection.profile or selection.profile.id != honda_tuning.ECU_ID
                    or (image.ecu_id and image.ecu_id != honda_tuning.ECU_ID)):
                raise TuningError(
                    "Honda CBR1000RR build requires the 2012 US selection, the "
                    "pinned HondaECU XDF and exact 38770-MGP-A01 original image SHA-256"
                )
            # Carry the scoped ECU identity into any resulting sidecar even if
            # the operator supplied an unlabelled raw image.
            image.ecu_id = honda_tuning.ECU_ID
            return
        if xdf_family == "CB500-MGZ-A03":
            selection = self.ws.selection
            if (xdf.file_sha256 != honda_mgz.XDF_SHA256
                    or image.sha256 != honda_mgz.SOURCE_SHA256
                    or image.size != honda_mgz.IMAGE_SIZE
                    or selection.make.lower() != "honda"
                    or selection.model not in ("CB500F", "CBR500R")
                    or selection.year not in (2013, 2014, 2015, 2016)
                    or not selection.profile or selection.profile.id != honda_mgz.ECU_ID
                    or (image.ecu_id and image.ecu_id != honda_mgz.ECU_ID)):
                raise TuningError(
                    "Honda MGZ-A03 build requires a matching CB500F / CBR500R 2013–2016 selection, "
                    "the pinned adapted XDF and the exact MGZ-A03 original image SHA-256"
                )
            image.ecu_id = honda_mgz.ECU_ID
            return
        if honda_keihin_offline.check_build_fitment(
            xdf_family, xdf.file_sha256, image, self.ws.selection
        ):
            return
        if not xdf_family:
            raise TuningError(
                "this XDF has no cataloged ECU-family fitment; it may be "
                "rendered, but not used to build a flashable image"
            )
        expected: set[str] = set()
        if self.ws.selection.profile is not None:
            # A selected/connected bench is authoritative. An unrecognised
            # research profile must not silently inherit Marelli fitment.
            expected = self._family_tokens(self.ws.selection.profile.family)
            if not expected:
                raise TuningError("selected ECU family has no supported XDF fitment; cannot build or preview a tuning image")
        if image.ecu_id:
            try:
                source_family = self._family_tokens(self.ws.catalog.ecu(image.ecu_id).family)
            except CatalogError:
                source_family = set()
            if not source_family:
                raise TuningError("source ECU family has no supported XDF fitment; cannot build or preview a tuning image")
            if expected and not (expected & source_family):
                raise TuningError("source ECU conflicts with the selected ECU; mismatched definitions cannot build a map")
            expected = source_family if not expected else expected & source_family
        actual = self._family_tokens(xdf_family)
        if expected and not (expected & actual):
            raise TuningError(
                f"the selected XDF is for {xdf_family}, but the source/bench "
                f"ECU is {'/'.join(sorted(expected))}; mismatched definitions "
                "can be rendered for inspection but cannot build a map"
            )

    def post_maps_render(self, body: dict) -> tuple[int, dict]:
        ref = body.get("xdf")
        if not ref:
            return 400, {"error": "an 'xdf' (title or .xdf path) is required"}
        try:
            image, is_base, base_status = self._map_source(body)
            xdf = self._load_xdf(ref)
            render = xdf.render(image, address_base=self._address_base(body))
            render["xdf"]["sha256"] = xdf.file_sha256
        except (XdfError, TuningError, OSError) as exc:
            return 400, {"error": str(exc)}
        return 200, {
            **render,
            "image": image.describe(),
            "source": {
                "path": image.path,
                "sha256": image.sha256,
                "is_base_map": is_base,
                "base_map": base_status,
            },
        }

    def post_maps_diff(self, body: dict) -> tuple[int, dict]:
        a, b, ref = body.get("path_a"), body.get("path_b"), body.get("xdf")
        if not isinstance(a, str) or not a.strip() or not isinstance(b, str) or not b.strip():
            return 400, {"error": "'path_a' and 'path_b' are both required"}
        if not isinstance(ref, str) or not ref.strip():
            return 400, {"error": "an 'xdf' (title or .xdf path) is required"}
        try:
            before, after = FirmwareImage.from_file(a), FirmwareImage.from_file(b)
            self._reject_centurion_container(before)
            self._reject_centurion_container(after)
        except (OSError, TuningError) as exc:
            return 400, {"error": str(exc)}
        try:
            xdf = self._load_xdf(ref)
        except XdfError as exc:
            return 400, {"error": str(exc)}
        try:
            diff = xdf.diff(before, after, address_base=self._address_base(body))
        except XdfError as exc:
            return 400, {"error": str(exc)}
        return 200, {**diff, "image": before.describe()}

    def post_maps_validate_definition(self, body: dict) -> tuple[int, dict]:
        ref = body.get("xdf")
        if not ref:
            return 400, {"error": "an 'xdf' (filename or .xdf path) is required"}
        try:
            xdf = self._load_xdf(ref)
            image = None
            if body.get("path") or body.get("use_base_map"):
                image, _, _ = self._map_source(body)
            report = xdf.validate_definition(
                image, address_base=self._address_base(body)
            )
            from . import server as _server

            providers, provider_errors = _server.load_checksum_providers()
            report["checksum"] = {
                "declared": list(xdf.checksums),
                "declared_regions": [dict(region) for region in xdf.checksum_regions],
                "compatible_providers": [
                    provider.as_dict() for provider in providers
                    if provider.supports(xdf.checksums)
                ],
                "plugin_errors": provider_errors,
                "selection_required": bool(xdf.checksums),
            }
        except (XdfError, TuningError, OSError) as exc:
            return 400, {"error": str(exc)}
        return 200, report

    @staticmethod
    def _check_map_render_hashes(body: dict, image: FirmwareImage, xdf: XdfFile) -> None:
        """Optionally bind an operation to the image and XDF the caller rendered."""
        if body.get("expected_source_sha256") and body["expected_source_sha256"] != image.sha256:
            raise TuningError("source image changed since rendering; render again")
        if body.get("expected_xdf_sha256") and body["expected_xdf_sha256"] != xdf.file_sha256:
            raise TuningError("XDF changed since rendering; render again")

    def post_maps_analyze_log(self, body: dict) -> tuple[int, dict]:
        """Overlay an offline log and propose bounded, non-writing fuel edits."""
        ref = body.get("xdf")
        table_ref = str(body.get("table") or "")
        if not ref or not table_ref:
            return 400, {"error": "'xdf' and 'table' are required"}
        try:
            image, _, _ = self._map_source(body)
            xdf = self._load_xdf(ref)
            self._check_map_render_hashes(body, image, xdf)
            render = xdf.render(image, address_base=self._address_base(body))
            tables = [table for table in render["tables"] if
                      table.get("id") == table_ref or table.get("title") == table_ref]
            if len(tables) != 1:
                raise LogAnalysisError(
                    f"no unique rendered table matches {table_ref!r}"
                )
            target_table_arg = body.get("target_afr_table")
            resolved_target_table = None
            if target_table_arg not in (None, ""):
                if isinstance(target_table_arg, dict):
                    resolved_target_table = target_table_arg
                else:
                    t_ref = str(target_table_arg)
                    matches = [
                        t for t in render["tables"]
                        if t.get("id") == t_ref or t.get("title") == t_ref
                    ]
                    if len(matches) != 1:
                        raise LogAnalysisError(
                            f"no unique rendered target AFR table matches {t_ref!r}"
                        )
                    resolved_target_table = matches[0]
            report = analyze_fuel_log(
                tables[0], _arg(body, "rows"),
                x_channel=str(body.get("x_channel") or ""),
                y_channel=str(body.get("y_channel") or ""),
                measured_afr_channel=str(body.get("measured_afr_channel") or ""),
                target_afr_channel=str(body.get("target_afr_channel") or ""),
                target_afr_constant=body.get("target_afr_constant"),
                target_afr_table=resolved_target_table,
                min_samples=body.get("min_samples", 3),
                max_correction_percent=body.get("max_correction_percent", 10),
                max_afr_stddev=body.get("max_afr_stddev", 0.5),
                time_channel=str(body.get("time_channel") or ""),
                timestamp_unit=str(body.get("timestamp_unit") or "seconds"),
                wideband_delay_ms=body.get("wideband_delay_ms", 0),
                settle_time_ms=body.get("settle_time_ms", 500),
                max_time_gap_ms=body.get("max_time_gap_ms", 250),
                min_cell_duration_ms=body.get("min_cell_duration_ms", 1000),
                max_x_rate_per_s=body.get("max_x_rate_per_s"),
                max_y_rate_per_s=body.get("max_y_rate_per_s"),
                afr_unit=str(body.get("afr_unit") or "afr"),
                stoich_afr=body.get("stoich_afr", 14.7),
                binning_mode=str(body.get("binning_mode") or "nearest"),
            )
        except (XdfError, TuningError, LogAnalysisError, OSError) as exc:
            return 400, {"error": str(exc)}
        return 200, report

    def get_physical_validation(self, query: dict) -> tuple[int, dict]:
        records, errors = load_physical_validation()
        return 200, {
            "directory": str(PHYSICAL_VALIDATION_DIR),
            "records": records,
            "errors": errors,
            "physically_validated": False,
            "complete_evidence_records": sum(
                record.get("result") == "pass"
                and record.get("registry_status") == "evidence-index-locally-complete"
                for record in records
            ),
            "note": (
                "Operator-supplied manifests index evidence but do not create a "
                "GuzziOnBoard certification. This repository bundles no real-ECU "
                "or dyno validation record."
            ),
        }

    def post_physical_validation_validate(self, body: dict) -> tuple[int, dict]:
        try:
            record = validate_physical_manifest(_arg(body, "manifest"))
        except (PhysicalValidationError, KeyError, TypeError, ValueError) as exc:
            return 400, {"error": str(exc)}
        return 200, {"valid": True, "record": record}

    def get_recommendation_packages(self, query: dict) -> tuple[int, dict]:
        from . import server as _server

        packages, errors = _server.load_recommendation_packages()
        return 200, {
            "directory": str(RECOMMENDATION_PACKAGE_DIR),
            "packages": packages,
            "errors": errors,
            "bundled": 0,
            "note": (
                "Packages are user-supplied and unendorsed. No tune values ship "
                "with GuzziOnBoard; package claims still require fitment, source-lock, "
                "evidence, preview, and liability review."
            ),
        }

    def post_recommendation_validate(self, body: dict) -> tuple[int, dict]:
        try:
            package = validate_recommendation_package(_arg(body, "package"))
        except (RecommendationPackageError, KeyError, TypeError, ValueError) as exc:
            return 400, {"error": str(exc)}
        return 200, {"valid": True, "package": package}

    def get_checksum_providers(self, query: dict) -> tuple[int, dict]:
        from . import server as _server

        providers, errors = _server.load_checksum_providers()
        return 200, {
            "directory": str(CHECKSUM_PLUGIN_DIR),
            "providers": [provider.as_dict() for provider in providers],
            "errors": errors,
            "note": (
                "Each built-in Honda provider is restricted to its pinned XDF and source image. "
                "Local plugins run in fresh resource-limited, audit-guarded subprocesses; "
                "they remain local code, and self-verification does not prove "
                "correctness on physical ECU hardware."
            ),
        }

    @staticmethod
    def _checksum_provider(body: dict):
        provider_id = str(body.get("checksum_provider") or "").strip()
        if not provider_id:
            return None
        try:
            from . import server as _server

            return _server.checksum_provider_by_id(provider_id)
        except ChecksumUnavailable as exc:
            raise TuningError(str(exc)) from exc

    @staticmethod
    def _package_change_identity(change: dict) -> tuple:
        if not isinstance(change, dict):
            raise TuningError("recommendation package change is not an object")
        kind = str(change.get("kind") or "").lower()
        item_id = str(change.get("id") or change.get("item_id") or "")
        if kind == "table":
            return kind, item_id, int(_arg(change, "row")), int(_arg(change, "col"))
        if kind == "axis":
            return kind, item_id, str(change.get("axis") or "").lower(), int(_arg(change, "index"))
        if kind in ("constant", "flag", "patch"):
            return kind, item_id
        raise TuningError(f"recommendation package contains unknown change kind {kind!r}")

    def _recommendation_package(
        self, body: dict, xdf: XdfFile, source: FirmwareImage
    ) -> dict | None:
        """Resolve and lock a local recommendation package to this exact plan."""
        ref = body.get("recommendation_package")
        if ref in (None, ""):
            return None
        if not isinstance(ref, dict):
            raise TuningError("recommendation_package must identify a local package")
        package_id = str(ref.get("id") or "").strip()
        version = str(ref.get("version") or "").strip()
        digest = str(ref.get("package_sha256") or "").strip().lower()
        from . import server as _server

        packages, errors = _server.load_recommendation_packages()
        matches = [package for package in packages
                   if package["id"] == package_id and package["version"] == version]
        if len(matches) != 1:
            suffix = f" ({len(errors)} package file(s) failed validation)" if errors else ""
            raise TuningError(
                f"no unique local recommendation package {package_id!r} {version!r}{suffix}"
            )
        package = matches[0]
        if digest != package.get("package_sha256"):
            raise TuningError(
                "recommendation package SHA-256 changed; reload and review it again"
            )
        xdf_path = Path(xdf.path) if xdf.path else None
        if xdf_path is None or not xdf_path.is_file():
            raise TuningError("recommendation packages require a file-backed XDF")
        xdf_digest = hashlib.sha256(xdf_path.read_bytes()).hexdigest()
        if (xdf_path.name != package["xdf"]["filename"]
                or xdf_digest != package["xdf"]["sha256"]):
            raise TuningError(
                "recommendation package XDF filename/SHA-256 does not match "
                "the selected definition"
            )
        package_family = self._family_tokens(package["fitment"]["ecu_family"])
        xdf_family = self._family_tokens(str(fitment(xdf.path).get("family") or ""))
        if not package_family or not xdf_family or not (package_family & xdf_family):
            raise TuningError(
                "recommendation package ECU-family fitment does not match the XDF"
            )
        selection = (self.ws.status() or {}).get("selection") or {}
        selected_bike = re.sub(
            r"[^a-z0-9]", "",
            f"{selection.get('make', '')}{selection.get('model', '')}".lower(),
        )
        package_bike = re.sub(
            r"[^a-z0-9]", "", package["fitment"]["motorcycle"].lower()
        )
        if not selected_bike:
            raise TuningError(
                "recommendation package fitment requires a selected motorcycle"
            )
        if not (selected_bike in package_bike or package_bike in selected_bike):
            raise TuningError(
                "recommendation package motorcycle does not match the current selection"
            )
        hardware_values = [
            str(value) for key, value in (source.identity or {}).items()
            if "hardware" in str(key).lower() and str(value).strip()
        ]
        if not hardware_values and self.ws.service is not None:
            identity = getattr(self.ws.service, "identity", None)
            hardware_values = [
                str(value) for key, value in (getattr(identity, "fields", {}) or {}).items()
                if "hardware" in str(key).lower() and str(value).strip()
            ]
        package_hardware = re.sub(
            r"[^A-Z0-9]", "", package["fitment"]["hardware"].upper()
        )
        known_hardware = [
            re.sub(r"[^A-Z0-9]", "", value.upper()) for value in hardware_values
        ]
        if not package_hardware or not known_hardware:
            raise TuningError(
                "recommendation package fitment requires known source/ECU hardware identity"
            )
        if not any(
            package_hardware in known or known in package_hardware
            for known in known_hardware
        ):
            raise TuningError(
                "recommendation package hardware does not match the source/ECU identity"
            )

        requested = body.get("changes")
        if not isinstance(requested, list) or len(requested) != len(package["changes"]):
            raise TuningError(
                "recommendation package builds must contain exactly the package's changes"
            )
        try:
            incoming = {
                self._package_change_identity(change): change for change in requested
            }
        except (TypeError, ValueError) as exc:
            raise TuningError("recommendation package change coordinates are invalid") from exc
        if len(incoming) != len(requested):
            raise TuningError("recommendation package build contains duplicate changes")
        for expected in package["changes"]:
            identity = self._package_change_identity(expected)
            actual = incoming.get(identity)
            if actual is None:
                raise TuningError(
                    f"recommendation package change {identity!r} is missing"
                )
            exp_kind = expected["kind"]
            if exp_kind == "patch":
                actual_hex = actual.get("expected_hex")
                if (not isinstance(actual_hex, list)
                        or [str(h).strip().lower() for h in actual_hex] != expected["expected_hex"]
                        or not isinstance(actual.get("value"), bool)
                        or actual.get("value") is not expected["value"]):
                    raise TuningError(
                        f"recommendation package change {identity!r} no longer "
                        "matches its source lock and target value"
                    )
            elif exp_kind == "flag":
                raw_value = actual.get("expected_raw")
                try:
                    actual_raw = int(raw_value)
                except (TypeError, ValueError) as exc:
                    raise TuningError(
                        f"recommendation package change {identity!r} is malformed"
                    ) from exc
                if (isinstance(raw_value, bool) or actual_raw != float(raw_value)
                        or actual_raw != expected["expected_raw"]
                        or not isinstance(actual.get("value"), bool)
                        or actual.get("value") is not expected["value"]):
                    raise TuningError(
                        f"recommendation package change {identity!r} no longer "
                        "matches its source lock and target value"
                    )
            else:
                try:
                    raw_value = actual.get("expected_raw")
                    if isinstance(raw_value, bool) or isinstance(actual.get("value"), bool):
                        raise ValueError
                    actual_raw_f = float(raw_value)
                    actual_value = float(actual.get("value"))
                except (TypeError, ValueError) as exc:
                    raise TuningError(
                        f"recommendation package change {identity!r} is malformed"
                    ) from exc
                if (not math.isfinite(actual_raw_f) or not math.isfinite(actual_value)
                        or not math.isclose(actual_raw_f, float(expected["expected_raw"]), rel_tol=1e-12, abs_tol=1e-12)
                        or not math.isclose(
                            actual_value, expected["value"], rel_tol=1e-12, abs_tol=1e-12
                        )):
                    raise TuningError(
                        f"recommendation package change {identity!r} no longer "
                        "matches its source lock and target value"
                    )
        evidence = body.get("recommendation") or {}
        if not any(
            str(evidence.get("title") or "").strip() == source["title"]
            and str(evidence.get("url") or "").strip() == source["url"]
            and str(evidence.get("rationale") or "").strip() == source["rationale"]
            for source in package["evidence"]
        ):
            raise TuningError(
                "recommendation evidence does not match a source in the selected package"
            )
        return {
            key: package[key] for key in (
                "id", "version", "title", "license", "maintainers", "fitment",
                "xdf", "evidence", "validation", "status", "package_sha256",
            )
        }

    def post_maps_research_preview(self, body: dict) -> tuple[int, dict]:
        """Preview user-supplied XDF edits without creating an image or certifying fitment."""
        if not body.get("xdf"):
            return 400, {"error": "an 'xdf' (filename or .xdf path) is required"}
        try:
            source, is_base, _ = self._map_source(body)
            resolved = self._load_xdf(body["xdf"])
            # Parse and fingerprint the same bytes; a definition changing
            # between separate reads must not make the hash describe another file.
            xdf_path = Path(resolved.path)
            xdf_bytes = read_xdf_bytes(xdf_path)
            xdf_hash = hashlib.sha256(xdf_bytes).hexdigest()
            xdf = XdfFile.from_string(xdf_bytes.decode("ISO-8859-1"))
            xdf.path = str(xdf_path)
            if body.get("expected_source_sha256") != source.sha256:
                raise TuningError("source image SHA-256 changed; render it again")
            if body.get("expected_xdf_sha256") != xdf_hash:
                raise TuningError("XDF SHA-256 changed; render it again")
            base = self._address_base(body)
            candidate, changes = xdf.apply_changes(source, _arg(body, "changes"), address_base=base)
            effective_base = xdf.suggest_address_base(source.size) if base is None else base
            diff = xdf.diff(source, candidate, address_base=effective_base)
        except (XdfError, TuningError, OSError) as exc:
            return 400, {"error": str(exc)}
        return 200, {
            "research_only": True, "writes_file": False,
            "source": {"path": source.path, "sha256": source.sha256,
                       "bytes": source.size, "is_base_map": is_base},
            "xdf": {"path": xdf.path, "sha256": xdf_hash, "title": xdf.title},
            "address_base": effective_base, "changes": changes, "diff": diff,
            "candidate_sha256": hashlib.sha256(candidate).hexdigest(),
            "honda_checksum_candidates": honda_checksum_research.proposals(source.data, candidate),
            "ecu_checksum_candidates": ecu_image_checksums.proposals(source.data, candidate),
            "declared_checksums": list(xdf.checksums),
            "warning": ("Research preview only: vehicle/ECU/software fitment and "
                        "checksum correctness are not established. No checksum was "
                        "applied, no image was saved, and this is not a build or "
                        "authorization to program an ECU."),
        }

    def post_maps_harley_research_export(self, body: dict) -> tuple[int, dict]:
        """Export using the one source-described Delphi layout."""
        return self._research_edit_export(body, delphi_layout=True)

    def post_maps_research_export(self, body: dict) -> tuple[int, dict]:
        """Export within an operator-declared file range, without ECU access."""
        return self._research_edit_export(body, delphi_layout=False)

    def _research_edit_export(self, body: dict, *, delphi_layout: bool) -> tuple[int, dict]:
        """Create non-flash-ready bytes; no fitment or checksum is inferred."""
        if body.get("accept_research_only") is not True:
            return 400, {"error": "confirm the output is research-only and not flash-ready"}
        status, preview = self.post_maps_research_preview(body)
        if status != 200:
            return status, preview
        try:
            if body.get("expected_candidate_sha256") != preview["candidate_sha256"]:
                raise TuningError("reviewed candidate changed; preview the edits again")
            source, _, _ = self._map_source(body)
            if source.sha256 != preview["source"]["sha256"]:
                raise TuningError("source image SHA-256 changed; render it again")
            if not 0 < source.size <= 16 * 1024 * 1024:
                raise TuningError("research images must be between 1 byte and 16 MiB")
            if delphi_layout:
                if source.size == 0x4000:
                    start, end, layout = 0, 0x4000, "16 KiB tune"
                elif source.size == 0x28000:
                    start, end, layout = 0x1c000, 0x20000, "160 KiB calibration"
                else:
                    raise TuningError("Delphi research layout requires exactly 16 KiB or 160 KiB")
            else:
                def offset(name: str) -> int:
                    value = body.get(name)
                    text = str(value) if value is not None else ""
                    if (isinstance(value, bool) or len(text) > 16
                            or not re.fullmatch(r"(?:0[xX][0-9a-fA-F]+|[0-9]+)", text)):
                        raise TuningError(f"{name} must be a non-negative decimal or hexadecimal file offset")
                    return int(text, 16 if text.lower().startswith("0x") else 10)
                start, end = offset("region_start"), offset("region_end")
                if not 0 <= start < end <= source.size:
                    raise TuningError("file range must have start < end and fit entirely within the image")
                layout = "operator-declared file range (not verified)"
            resolved = self._load_xdf(body["xdf"])
            info = fitment(resolved.path)
            # Catalogued research-only definitions are useful precisely when a
            # complete hardware validation record does not yet exist. Permit the
            # explicit, range-bounded offline workflow, never the Delphi shortcut
            # or the normal programming/build gate. Fitment remains an operator
            # assertion and the output remains research-only.
            known = info.get("family") or info.get("catalogued") or info.get("research_only")
            if known and (delphi_layout or not info.get("research_only")):
                raise TuningError("use an uncatalogued user-supplied XDF or a catalogued research-only XDF for this research export")
            xdf_bytes = read_xdf_bytes(resolved.path)
            if hashlib.sha256(xdf_bytes).hexdigest() != preview["xdf"]["sha256"]:
                raise TuningError("XDF SHA-256 changed; render it again")
            xdf = XdfFile.from_string(xdf_bytes.decode("ISO-8859-1"))
            candidate, changes = xdf.apply_changes(source, _arg(body, "changes"), address_base=self._address_base(body))
            candidate_hash = hashlib.sha256(candidate).hexdigest()
            if candidate_hash != preview["candidate_sha256"]:
                raise TuningError("reviewed candidate changed; preview the edits again")
            if source.data == candidate:
                raise TuningError("the reviewed edits do not change the source image")
            if source.data[:start] != candidate[:start] or source.data[end:] != candidate[end:]:
                raise TuningError("edits must stay inside the selected file region")
            checksum = None
            ecu_checksum = None
            if body.get("honda_checksum_ecm_id") is not None and body.get("ecu_checksum_family") is not None:
                raise TuningError("choose at most one research checksum candidate per export")
            if body.get("honda_checksum_ecm_id") is not None:
                if delphi_layout or body.get("confirm_honda_checksum") is not True:
                    raise TuningError("explicit Honda research checksum confirmation is required")
                ecm = body.get("honda_checksum_ecm_id")
                if not isinstance(ecm, str):
                    raise TuningError("choose an exact Honda checksum candidate")
                checksum = next((p for p in preview["honda_checksum_candidates"] if p["ecm_id"] == ecm), None)
                if checksum is None:
                    raise TuningError("Honda checksum candidate no longer matches the reviewed source and edits")
                if body.get("expected_checksum_output_sha256") != checksum["output_sha256"]:
                    raise TuningError("corrected output changed; review the Honda checksum preview again")
                if not start <= checksum["checksum_offset"] < end:
                    raise TuningError("Honda checksum byte is outside the selected file region")
                patched = bytearray(candidate)
                patched[checksum["checksum_offset"]] = checksum["after"]
                candidate = bytes(patched)
                candidate_hash = hashlib.sha256(candidate).hexdigest()
                if candidate_hash != checksum["output_sha256"] or sum(candidate) & 255:
                    raise TuningError("Honda checksum output verification failed")
            elif body.get("ecu_checksum_family") is not None:
                if delphi_layout or body.get("confirm_ecu_checksum") is not True:
                    raise TuningError("explicit ECU research checksum confirmation is required")
                fam = body.get("ecu_checksum_family")
                if not isinstance(fam, str):
                    raise TuningError("choose an exact ECU checksum family")
                ecu_checksum = next((p for p in preview["ecu_checksum_candidates"] if p["family"] == fam), None)
                if ecu_checksum is None:
                    raise TuningError("ECU checksum candidate no longer matches the reviewed source and edits")
                if body.get("expected_checksum_output_sha256") != ecu_checksum["output_sha256"]:
                    raise TuningError("corrected output changed; review the ECU checksum preview again")
                if not (start <= ecu_checksum["checksum_start"] and ecu_checksum["checksum_end_exclusive"] <= end):
                    raise TuningError("ECU checksum bytes fall outside the selected file region")
                try:
                    candidate = ecu_image_checksums.REPAIRERS[fam](candidate)
                except ValueError as exc:
                    raise TuningError(str(exc)) from exc
                candidate_hash = hashlib.sha256(candidate).hexdigest()
                rep_recs = ecu_image_checksums._records_list(ecu_image_checksums.VERIFIERS[fam](candidate))
                if candidate_hash != ecu_checksum["output_sha256"] or not rep_recs or not all(r.get("ok") for r in rep_recs):
                    raise TuningError("ECU checksum output verification failed")
            manifest = {
                "schema": "guzzionboard.harley-research-edit/v1" if delphi_layout else "guzzionboard.research-edit/v1",
                "research_only": True, "flash_ready": False,
                "warning": (
                    f"Not flash-ready: {ecu_checksum['caveat']}"
                    if ecu_checksum else
                    "Not flash-ready: only the selected source-described whole-file byte sum was adjusted; fitment, other checksums and signatures are not verified."
                    if checksum else
                    "Not flash-ready: fitment, checksums and signatures are not verified or repaired."
                ),
                "honda_checksum": checksum,
                "ecu_checksum": ecu_checksum,
                "reviewed_candidate_sha256": preview["candidate_sha256"],
                "layout": layout, "region_start": start, "region_end_exclusive": end,
                "region_basis": "source-described" if delphi_layout else "operator-declared-not-verified",
                "source": preview["source"], "xdf": preview["xdf"],
                "address_base": preview["address_base"], "changes": changes,
                "declared_checksums": preview["declared_checksums"],
                "output_sha256": candidate_hash,
            }
            directory = resources.data_root() / "research" / ("harley-delphi" if delphi_layout else "user-defined")
            directory.mkdir(parents=True, exist_ok=True, mode=0o700)
            prefix = "harley" if delphi_layout else "map"
            stem = f"{prefix}-research-{candidate_hash[:12]}-{secrets.token_hex(8)}"
            output = directory / (stem + ".bin")
            report = directory / (stem + ".json")
            # Exclusively create both outputs; never overwrite a source or prior export.
            created_output = created_report = False
            try:
                descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                created_output = True
                with os.fdopen(descriptor, "wb") as f:
                    f.write(candidate)
                descriptor = os.open(report, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                created_report = True
                with os.fdopen(descriptor, "w", encoding="utf-8") as report_file:
                    json.dump(manifest, report_file, indent=2)
                    report_file.write("\n")
            except OSError:
                if created_output:
                    output.unlink(missing_ok=True)
                if created_report:
                    report.unlink(missing_ok=True)
                raise
        except (XdfError, TuningError, OSError, UnicodeError) as exc:
            return 400, {"error": str(exc)}
        return 201, {"path": str(output), "manifest_path": str(report), "manifest": manifest}

    def post_maps_preview(self, body: dict) -> tuple[int, dict]:
        """Quantize and diff staged edits without writing a file."""
        ref = body.get("xdf")
        if not ref:
            return 400, {"error": "an 'xdf' (filename or .xdf path) is required"}
        try:
            source, is_base, _ = self._map_source(body)
            xdf = self._load_xdf(ref)
            self._check_map_render_hashes(body, source, xdf)
            self._check_build_fitment(xdf, source)
            address_base = self._address_base(body)
            package = self._recommendation_package(body, xdf, source)
            tuned_data, plan = prepare_tune(
                source, xdf, _arg(body, "changes"),
                source_is_base_map=is_base,
                address_base=address_base,
                checksum_provider=self._checksum_provider(body),
                recommendation_package=package,
            )
            diff = xdf.diff(source, tuned_data, address_base=address_base)
        except (XdfError, TuningError, OSError) as exc:
            return 400, {"error": str(exc)}
        return 200, {**plan, "diff": diff, "writes_file": False}

    def post_maps_build(self, body: dict) -> tuple[int, dict]:
        """Create a new, provenance-carrying image from explicit XDF edits."""
        ref = body.get("xdf")
        if not ref:
            return 400, {"error": "an 'xdf' (filename or .xdf path) is required"}
        try:
            source, is_base, _ = self._map_source(body)
            xdf = self._load_xdf(ref)
            self._check_map_render_hashes(body, source, xdf)
            self._check_build_fitment(xdf, source)
            package = self._recommendation_package(body, xdf, source)
            from . import server as _server

            result = _server.build_tune(
                source,
                xdf,
                _arg(body, "changes"),
                recommendation=_arg(body, "recommendation"),
                acknowledgement=str(body.get("acknowledgement") or ""),
                source_is_base_map=is_base,
                accept_non_base_source=bool(body.get("accept_non_base_source")),
                address_base=self._address_base(body),
                checksum_provider=self._checksum_provider(body),
                recommendation_package=package,
                expected_plan_sha256=str(body.get("expected_plan_sha256") or ""),
            )
            built = FirmwareImage.from_file(result["path"])
            result["diff"] = xdf.diff(
                source, built, address_base=self._address_base(body)
            )
        except (XdfError, TuningError, OSError) as exc:
            return 400, {"error": str(exc)}
        if self.ws.log is not None:
            self.ws.log.action("map_build", {
                "source_sha256": source.sha256,
                "output_sha256": result["image"]["checksums"]["sha256"],
                "output_path": result["path"],
                "xdf": Path(xdf.path).name,
                "changes": len(result["changes"]),
                "base_map_source": is_base,
                "recommendation": result["manifest"]["recommendation"],
                "recommendation_package": result["manifest"].get("recommendation_package"),
                "liability_acknowledged": True,
            })
        return 201, result

    # -- guided tuning: readiness, then one step at a time ---------------
    def get_tune_readiness(self, query: dict) -> tuple[int, dict]:
        """What each make in the catalog can edit today, and what blocks a flash.

        Read-only and image-free: it joins the catalog, the bundled definition
        library and the shipped checksum implementations. It never opens a
        transport, so it is safe to call before anything is connected - that is
        the point, since the answer decides whether connecting is worth it.
        """
        return 200, tune_readiness.readiness_report()

    def get_tune_definitions(self, query: dict) -> tuple[int, dict]:
        """The definition-coverage gap, make by make, and how to close one."""
        return 200, {
            "gaps": definition_authoring.coverage_gap(),
            "screen_help": (
                "POST an image path to /api/tune/definitions/screen to list the "
                "regions a definition could claim. A region is consistency "
                "evidence, not a table identity."
            ),
            "build_help": (
                "POST /api/tune/definitions/build with per-table provenance to "
                "write an unreviewed .xdf under the user data directory. It is "
                "never added to the bundled library by this API."
            ),
        }

    def post_tune_session(self, body: dict) -> tuple[int, dict]:
        """Open a guided session for one make/profile the readiness view offers."""
        try:
            session = self._tune.start(
                str(body.get("make") or ""), str(body.get("profile") or "")
            )
        except (tune_workflow.WorkflowError, CatalogError) as exc:
            return 400, tune_workflow.error_payload(exc)
        return 201, {"step": "start", "status": session.status()}

    def post_tune_definition(self, body: dict) -> tuple[int, dict]:
        try:
            session = self._tune.session(str(body.get("session_id") or ""))
            result = self._tune.choose_definition(
                session, str(body.get("definition") or "")
            )
        except (tune_workflow.WorkflowError, XdfError, OSError) as exc:
            return 400, tune_workflow.error_payload(exc)
        return 200, result

    def post_tune_source(self, body: dict) -> tuple[int, dict]:
        try:
            session = self._tune.session(str(body.get("session_id") or ""))
            base = body.get("address_base")
            if base is not None and (isinstance(base, bool) or not isinstance(base, int)):
                raise tune_workflow.WorkflowError("address_base must be an integer")
            result = self._tune.choose_source(
                session, str(body.get("path") or ""), address_base=base
            )
        except (tune_workflow.WorkflowError, OSError) as exc:
            return 400, tune_workflow.error_payload(exc)
        return 200, result

    def post_tune_edits(self, body: dict) -> tuple[int, dict]:
        """Validate edits against the loaded image; nothing is written here."""
        try:
            session = self._tune.session(str(body.get("session_id") or ""))
            result = self._tune.set_edits(session, _arg(body, "changes"))
        except (tune_workflow.WorkflowError, TuningError, XdfError) as exc:
            return 400, tune_workflow.error_payload(exc)
        return 200, result

    def post_tune_log_suggestions(self, body: dict) -> tuple[int, dict]:
        """Bin an offline wideband log against one table.  Stages no edit.

        The analysis is the same :func:`guzzionboard.map_analysis.analyze_fuel_log`
        that ``/api/maps/analyze-log`` runs, but scoped to the live session: it
        renders the session's own pinned definition against the session's own
        hashed image, so a suggestion cannot be produced from a different pair
        of files than the one the built tune will use.
        """
        try:
            session = self._tune.session(str(body.get("session_id") or ""))
            rows: Any = body.get("rows")
            if isinstance(rows, str):
                rows = json.loads(rows)
            result = self._tune.suggest_edits(
                session,
                str(body.get("table") or ""),
                rows,
                x_channel=str(body.get("x_channel") or ""),
                y_channel=str(body.get("y_channel") or ""),
                measured_afr_channel=str(body.get("measured_afr_channel") or ""),
                target_afr_channel=str(body.get("target_afr_channel") or ""),
                target_afr_constant=body.get("target_afr_constant"),
                target_afr_table=body.get("target_afr_table") or None,
                min_samples=body.get("min_samples", 3),
                max_correction_percent=body.get("max_correction_percent", 10),
                max_afr_stddev=body.get("max_afr_stddev", 0.5),
                time_channel=str(body.get("time_channel") or ""),
                timestamp_unit=str(body.get("timestamp_unit") or "seconds"),
                wideband_delay_ms=body.get("wideband_delay_ms", 0),
                settle_time_ms=body.get("settle_time_ms", 500),
                max_time_gap_ms=body.get("max_time_gap_ms", 250),
                min_cell_duration_ms=body.get("min_cell_duration_ms", 1000),
                max_x_rate_per_s=body.get("max_x_rate_per_s"),
                max_y_rate_per_s=body.get("max_y_rate_per_s"),
                afr_unit=str(body.get("afr_unit") or "afr"),
                stoich_afr=body.get("stoich_afr", 14.7),
                binning_mode=str(body.get("binning_mode") or "nearest"),
            )
        except (tune_workflow.WorkflowError, XdfError, OSError, ValueError) as exc:
            return 400, tune_workflow.error_payload(exc)
        return 200, result

    def post_tune_finalize(self, body: dict) -> tuple[int, dict]:
        """Build the tune file, through the same gate as /api/maps/build."""
        try:
            session = self._tune.session(str(body.get("session_id") or ""))
            result = self._tune.finalize(
                session,
                acknowledgement=str(body.get("acknowledgement") or ""),
                recommendation=_arg(body, "recommendation"),
                expected_plan_sha256=str(body.get("expected_plan_sha256") or ""),
                accept_non_base_source=bool(body.get("accept_non_base_source", True)),
                apply_checksum_repair=bool(body.get("apply_checksum_repair")),
                # The operator's own statements. Each one can only *open* a
                # checklist item that the build cannot settle - "measured" is
                # the operator saying a wideband/dyno run backed this change,
                # and it is recorded as their statement, not as evidence.
                measured=body.get("measured") is True,
                reviewed_diff=body.get("reviewed_diff") is not False,
            )
        except (tune_workflow.WorkflowError, TuningError, XdfError, OSError) as exc:
            return 400, tune_workflow.error_payload(exc)
        if self.ws.log is not None:
            self.ws.log.action("tune_workflow_finalize", {
                "make": session.make,
                "profile": session.profile,
                "source_sha256": session.source_sha256,
                "output_sha256": result["manifest"]["output_sha256"],
                "output_path": result["path"],
                "xdf": session.definition,
                "changes": len(result["changes"]),
                "liability_acknowledged": True,
                "writes_ecu": False,
            })
        return 201, result

    def post_tune_screen(self, body: dict) -> tuple[int, dict]:
        """List the regions of a dump that a definition could claim."""
        path = body.get("path")
        if not path:
            return 400, {"error": "an image 'path' is required"}
        try:
            return 200, definition_authoring.screen_image(str(path))
        except (definition_authoring.DefinitionError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tune_definition_build(self, body: dict) -> tuple[int, dict]:
        """Write an authored, unreviewed definition; never into the library."""
        try:
            result = definition_authoring.build_definition(_arg(body, "definition"))
        except definition_authoring.DefinitionError as exc:
            return 400, {"error": str(exc)}
        return 201, result
