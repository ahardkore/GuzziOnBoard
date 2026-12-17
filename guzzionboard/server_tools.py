"""Adapter diagnostics, live bench tools, capture decoders, and export handlers.

Mixed into :class:`guzzionboard.server.Api` alongside ``MapsMixin``,
``ProtocolUpdatesMixin``, and ``OfflineTuneToolsMixin`` so ``server.py`` stays
focused on core lifecycle, diagnostics, routing, and HTTP framing.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import secrets
import time
import xml.etree.ElementTree as ET
from dataclasses import asdict
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import adapter as adapter_mod
from . import (
    bikestudio,
    buell_archive,
    buell_burn,
    buell_ddfi,
    buell_epr,
    canlog,
    ecu_image_checksums,
    harley_hdlan_listen,
    harley_memory,
    j2534,
    jetdrive,
    klinelog,
    logconvert,
    resources,
    rpmsignal,
    rusefi_read,
    rusefi_tune,
    tools,
    tunerpro,
    yamaha_mt03_listen,
)
from .firmware import FirmwareError
from .server_tune_tools import _arg
from .sessionlog import SessionLog
from .tuning import TuningError

if TYPE_CHECKING:
    import threading

    from .firmware import FirmwareImage
    from .workstation import Workstation


class ToolsMixin:
    """Adapter, live-tool, log-analysis, checksum, gearing, and export routes for :class:`Api`."""

    if TYPE_CHECKING:
        ws: Workstation
        _bikestudio_lock: threading.Lock
        _jetdrive_lock: threading.Lock
        _hdlan_lock: threading.Lock
        _yamaha_observation_lock: threading.Lock
        _buell_lock: threading.Lock
        _buell_write_plan: tuple[str, float, buell_burn.Plan] | None
        _buell_read: tuple[str, buell_burn.ReadEvidence] | None
        _buell_writing: threading.Event
        _harley_memory_lock: threading.Lock
        _harley_memory_plan: tuple[str, float, Any] | None
        _harley_memory_read: tuple[str, Any] | None
        _harley_memory_active: threading.Event
        _rusefi_lock: threading.Lock
        _rusefi_active: threading.Event
        _rusefi_read: tuple[str, rusefi_tune.Evidence] | None
        _rusefi_plan: Any

        @staticmethod
        def _int_field(value: object, name: str) -> int: ...

        @staticmethod
        def _float_field(value: object, name: str) -> float: ...

        def _session_path(self, name: str) -> Path: ...

        def _map_source(
            self, body: dict, *, allow_centurion: bool = False
        ) -> tuple[FirmwareImage, bool, dict | None]: ...

    def get_adapter(self, query: dict) -> tuple[int, dict]:
        port = (query.get("port") or [""])[0]
        loopback = (query.get("loopback") or ["0"])[0] == "1"
        report = adapter_mod.check_adapter(port, loopback=loopback)
        return 200, {
            "report": report.as_dict(),
            "text": report.text(),
            "ports": adapter_mod.list_ports(),
        }

    def get_j2534(self, query: dict) -> tuple[int, dict]:
        return 200, j2534.inventory()

    def post_adapter_latency(self, body: dict) -> tuple[int, dict]:
        port = body.get("port", "")
        if not isinstance(port, str):
            return 400, {"error": "'port' must be a string"}
        value = self._int_field(body.get("value", 1), "value")
        ok = adapter_mod.set_latency_timer(port, value)
        return 200, {
            "ok": ok,
            "latency_ms": adapter_mod.read_latency_timer(port),
            "instructions": "" if ok else adapter_mod.latency_fix_instructions(port),
        }

    def post_tools_bikestudio(self, body: dict) -> tuple[int, dict]:
        """Fetch one explicitly requested public source page, never a caller URL."""
        if body.get("confirm_external") is not True:
            return 400, {"error": "Confirm the request to BikeStudio first."}
        if not self._bikestudio_lock.acquire(blocking=False):
            return 409, {"error": "A BikeStudio request is already running."}
        try:
            try:
                return 200, bikestudio.fetch(body.get("kind"), body.get("slug", ""))
            except bikestudio.BikeStudioError as exc:
                return 502, {"error": str(exc)}
        finally:
            self._bikestudio_lock.release()

    def post_tools_jetdrive(self, body: dict) -> tuple[int, dict]:
        """Observe a bounded local Dynojet multicast window, optionally request metadata."""
        if body.get("confirm") is not True:
            return 400, {"error": "Confirm the local dyno network and observation limits."}
        if not self._jetdrive_lock.acquire(blocking=False):
            return 409, {"error": "A JetDrive observation is already running."}
        try:
            return 200, jetdrive.observe(body.get("group"), body.get("interface"), body.get("request_info", False))
        finally:
            self._jetdrive_lock.release()

    def post_tools_tunerpro(self, body: dict) -> tuple[int, dict]:
        """Inspect bounded, user-selected bytes as data; never load or run DLLs."""
        kind, encoded = body.get("kind"), body.get("data_base64")
        if kind not in ("plugin", "adx") or not isinstance(encoded, str):
            return 400, {"error": "Choose a PE32 plug-in or ADX definition and provide file data."}
        limit = 2 * 1024 * 1024
        if len(encoded) > 4 * ((limit + 2) // 3):
            return 400, {"error": "File exceeds the 2 MiB inspection limit."}
        try:
            data = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError):
            return 400, {"error": "File data is not valid base64."}
        if not data or len(data) > limit:
            return 400, {"error": "File must contain 1 byte to 2 MiB."}
        try:
            if kind == "plugin":
                result = asdict(tunerpro.inspect_checksum_abi_bytes(data))
                result["has_tp_factory_abi"] = tunerpro.inspect_pe_exports_bytes(data).has_tp_factory_abi
            else:
                # ElementTree need not process DTDs or entities to summarize ADX.
                # Reject before parsing, including UTF-16/32 encodings containing NUL.
                if b"\x00" in data or re.search(rb"<!\s*(?:DOCTYPE|ENTITY)\b", data, re.I):
                    return 400, {"error": "ADX must be UTF-8 XML without DTD or entity declarations."}
                result = tunerpro.parse_adx_summary(data.decode("utf-8-sig"))
        except (ValueError, ET.ParseError) as exc:
            return 400, {"error": f"Cannot inspect {kind}: {exc}"}
        return 200, {"kind": kind, "sha256": hashlib.sha256(data).hexdigest(), "result": result,
                     "validation": tunerpro.VALIDATION,
                     "note": "Static inspection only; no plug-in execution, checksum verdict or ECU access."}

    def post_tools_buell_ddfi(self, body: dict) -> tuple[int, dict]:
        """Explicit TTL serial Buell version, runtime or bounded EEPROM GET."""
        if body.get("action") in ("archive-publish", "archive-restore"):
            # Local JSON archive round-trip: no port, no confirmation, no ECU.
            try:
                if body.get("action") == "archive-publish":
                    read = buell_epr.load_read(_arg(body, "path"), body.get("ecm_id") or None)
                    saved = buell_archive.publish(read, note=body.get("note") or "")
                    return 200, buell_archive.describe(buell_archive.restore(saved),
                                                       saved_path=saved)
                return 200, buell_archive.describe(buell_archive.restore(_arg(body, "path")))
            except (OSError, ValueError) as exc:
                return 400, {"error": str(exc)}
        if body.get("action") == "import":
            # Offline file import: no port, no confirmation, no ECU contact.
            try:
                read = buell_epr.load_read(_arg(body, "path"), body.get("ecm_id") or None)
                saved = buell_epr.save_import(read)
            except (OSError, ValueError) as exc:
                return 400, {"error": str(exc)}
            return 200, buell_epr.describe(read, saved_path=saved)
        if body.get("confirm") is not True:
            return 400, {"error": "Confirm the Buell ECM, compatible TTL adapter and wiring first."}
        if not self._buell_lock.acquire(blocking=False):
            return 409, {"error": "A Buell operation is already running."}
        try:
            with self.ws._lock:
                if self.ws.service is not None and self.ws.service.connected:
                    return 409, {"error": "Disconnect the current ECU session first."}
                action = body.get("action")
                if action == "prepare-from-read":
                    self._buell_write_plan = None
                    stored, supplied = self._buell_read, body.get("read_token")
                    if not stored or not isinstance(supplied, str) or not secrets.compare_digest(supplied, stored[0]):
                        return 400, {"error": "A current Buell source-layout image read is required; read again."}
                    plan = buell_burn.prepare_from_read(stored[1], body.get("edited_path"))
                    token = secrets.token_urlsafe(32)
                    self._buell_write_plan = (token, time.monotonic() + 300, plan)
                    return 200, {**buell_burn.describe(plan), "token": token, "expires_seconds": 300}
                if action == "prepare-write":
                    self._buell_write_plan = None
                    plan = buell_burn.prepare(body.get("port"), body.get("mode"), body.get("version"),
                                              body.get("original_path"), body.get("edited_path"))
                    token = secrets.token_urlsafe(32)
                    self._buell_write_plan = (token, time.monotonic() + 300, plan)
                    return 200, {**buell_burn.describe(plan), "token": token, "expires_seconds": 300}
                if action == "write":
                    if body.get("confirm_write") is not True:
                        return 400, {"error": "Explicitly confirm the synthetic-tested EEPROM write."}
                    pending = self._buell_write_plan
                    # Single use, including on failed writes: never replay an uncertain SET.
                    self._buell_write_plan = None
                    supplied = body.get("token")
                    if (not pending or not isinstance(supplied, str)
                            or not secrets.compare_digest(supplied, pending[0])
                            or time.monotonic() > pending[1]):
                        return 400, {"error": "Write plan is absent, expired or already used; prepare again."}
                    self._buell_read = None  # Never reuse after any authorized SET attempt.
                    self._buell_writing.set()
                    try:
                        return 200, buell_burn.execute(pending[2])
                    finally:
                        self._buell_writing.clear()
                self._buell_write_plan = None
                self._buell_read = None
                result = buell_ddfi.run(body.get("port"), body.get("mode"), action,
                                        body.get("version"), body.get("page"), body.get("offset"), body.get("length"),
                                        body.get("compare_repeat", False))
                if action == "image":
                    try:
                        evidence = buell_burn.capture_original(body.get("port"), body.get("mode"), result)
                    except OSError as exc:
                        result["write_review_unavailable"] = f"Could not save original image: {exc}"
                    else:
                        read_token = secrets.token_urlsafe(32)
                        self._buell_read = (read_token, evidence)
                        result.update({"read_token": read_token, "original_path": evidence.backup_path,
                                       "original_verified": False,
                                       "map_xdf": buell_burn.MAP_DEFINITIONS[evidence.version[:5]] + "_source_research.xdf"})
                return 200, result
        finally:
            self._buell_lock.release()

    def post_tools_harley_memory(self, body: dict) -> tuple[int, dict]:
        """Explicit opt-in source-scoped Delphi memory research, local only."""
        if body.get("confirm") is not True:
            return 400, {"error": "Confirm the adapter, ECU, opaque auth download and synthetic-only warning."}
        if not self._harley_memory_lock.acquire(blocking=False):
            return 409, {"error": "A Harley memory operation is already running."}
        try:
            with self.ws._lock:
                if self.ws.service is not None and self.ws.service.connected:
                    return 409, {"error": "Disconnect the current ECU session first."}
                action = body.get("action")
                if action == "prepare-from-read":
                    self._harley_memory_plan = None
                    stored = self._harley_memory_read
                    token = body.get("read_token")
                    if (not stored or not isinstance(token, str)
                            or not secrets.compare_digest(token, stored[0])):
                        return 400, {"error": "A current tune or calibration read is required; read again."}
                    plan = harley_memory.prepare_from_read(stored[1], _arg(body, "edited_path"))
                    plan_token = secrets.token_urlsafe(32)
                    self._harley_memory_plan = (plan_token, time.monotonic() + 300, plan)
                    return 200, {**harley_memory.describe(plan), "token": plan_token, "expires_seconds": 300}
                if action == "prepare-write":
                    self._harley_memory_plan = None
                    if body.get("confirm_write") is not True:
                        return 400, {"error": "Confirm the write, unknown checksum and manual engine/power checks."}
                    plan = harley_memory.prepare(body.get("interface"), body.get("channel"),
                        body.get("capture_path"), body.get("identity"),
                        body.get("original_path"), body.get("edited_path"))
                    token = secrets.token_urlsafe(32)
                    self._harley_memory_plan = (token, time.monotonic() + 300, plan)
                    return 200, {**harley_memory.describe(plan), "token": token, "expires_seconds": 300}
                if action == "write":
                    pending = self._harley_memory_plan
                    self._harley_memory_plan = None
                    supplied = body.get("token")
                    if (body.get("confirm_write") is not True or not pending or not isinstance(supplied, str)
                            or not secrets.compare_digest(supplied, pending[0]) or time.monotonic() > pending[1]):
                        return 400, {"error": "Write plan is absent, expired, unconfirmed or already used."}
                    self._harley_memory_read = None  # Never reuse after any authorized attempt.
                    self._harley_memory_active.set()
                    try:
                        return 200, harley_memory.execute(pending[2])
                    finally:
                        self._harley_memory_active.clear()
                self._harley_memory_plan = None
                if action != "read":
                    return 400, {"error": "Unknown Harley memory action."}
                self._harley_memory_read = None
                self._harley_memory_active.set()
                try:
                    result, evidence = harley_memory.read_with_evidence(body.get("interface"), body.get("channel"),
                        body.get("capture_path"), body.get("region"), body.get("compare_repeat", False))
                    if evidence is not None:
                        read_token = secrets.token_urlsafe(32)
                        self._harley_memory_read = (read_token, evidence)
                        result["read_token"] = read_token
                    return 200, result
                finally:
                    self._harley_memory_active.clear()
        finally:
            self._harley_memory_lock.release()

    def post_tools_rusefi_read(self, body: dict) -> tuple[int, dict]:
        """Explicit aftermarket rusEFI reads and separately reviewed calibration burn."""
        if body.get("confirm") is not True:
            return 400, {"error": "Confirm the rusEFI controller, port, wiring and limitations first."}
        action = body.get("action")
        if action not in ("identify", "read", "outputs", "read-calibration", "prepare-calibration", "write-calibration"):
            return 400, {"error": "Select a rusEFI read or reviewed calibration action."}
        if not self._rusefi_lock.acquire(blocking=False):
            return 409, {"error": "A rusEFI operation is already running."}
        try:
            with self.ws._lock:
                if self.ws.service is not None and self.ws.service.connected:
                    return 409, {"error": "Disconnect the current ECU session first."}
                if action == "prepare-calibration":
                    self._rusefi_plan = None
                    stored, supplied = self._rusefi_read, body.get("read_token")
                    if (body.get("confirm_tuning") is not True or not stored or not isinstance(supplied, str)
                            or not secrets.compare_digest(supplied, stored[0])):
                        return 400, {"error": "Confirm tuning risks and read the current calibration first."}
                    plan = rusefi_tune.prepare(stored[1], body.get("edited_path"))
                    token = secrets.token_urlsafe(32)
                    self._rusefi_plan = (token, time.monotonic() + 300, plan)
                    return 200, {**rusefi_tune.describe(plan), "token": token, "expires_seconds": 300}
                if action == "write-calibration":
                    if body.get("confirm_tuning") is not True or body.get("confirm_write") is not True:
                        return 400, {"error": "Explicitly confirm the calibration write and burn."}
                    pending = self._rusefi_plan
                    self._rusefi_plan = None
                    supplied = body.get("token")
                    if (not pending or not isinstance(supplied, str) or not secrets.compare_digest(supplied, pending[0])
                            or time.monotonic() > pending[1]):
                        return 400, {"error": "Plan is absent, expired or already used; read and review again."}
                    self._rusefi_read = None
                    self._rusefi_active.set()
                    try:
                        return 200, rusefi_tune.execute(pending[2])
                    finally:
                        self._rusefi_active.clear()
                self._rusefi_plan = None
                self._rusefi_read = None
                args = (body.get("port"), body.get("baud"))
                if action == "read-calibration":
                    self._rusefi_active.set()
                    try:
                        result, evidence = rusefi_tune.read_original(*args, body.get("ini"))
                        if evidence is not None:
                            token = secrets.token_urlsafe(32)
                            self._rusefi_read = (token, evidence)
                            result["read_token"] = token
                        return 200, result
                    finally:
                        self._rusefi_active.clear()
                if action == "identify":
                    return 200, rusefi_read.run(*args)
                if body.get("signature") is None:
                    return 400, {"error": "Enter the exact signature from your matching rusEFI INI."}
                return 200, rusefi_read.run(*args, body.get("signature"),
                                             body.get("page") if action == "read" else 0,
                                             body.get("offset"), body.get("length"),
                                             kind="page" if action == "read" else "outputs")
        finally:
            self._rusefi_lock.release()

    def post_tools_yamaha_mt03_listen(self, body: dict) -> tuple[int, dict]:
        """Receive one bounded Yamaha dashboard stream window; send no request."""
        if body.get("confirm") is not True:
            return 400, {"error": "Confirm the exact bike, wiring and research limitations first."}
        if not self._yamaha_observation_lock.acquire(blocking=False):
            return 409, {"error": "A Yamaha observation is already running."}
        try:
            # Keep connection/selection changes serialized while this separate
            # receiver owns the port; pyserial exclusivity is cooperative only.
            with self.ws._lock:
                if self.ws.service is not None and self.ws.service.connected:
                    return 409, {"error": "Disconnect the current ECU session before observing Yamaha K-Line."}
                return 200, yamaha_mt03_listen.listen(_arg(body, "port"))
        finally:
            self._yamaha_observation_lock.release()

    def post_tools_harley_hdlan_listen(self, body: dict) -> tuple[int, dict]:
        """Explicit, bounded SocketCAN receive; never submits a CAN frame."""
        if body.get("confirm") is not True:
            return 400, {"error": "Confirm the bus, adapter and research-only limitations first."}
        if not self._hdlan_lock.acquire(blocking=False):
            return 409, {"error": "A CAN observation is already running."}
        try:
            return 200, harley_hdlan_listen.listen(_arg(body, "channel"), body.get("profile", "community"))
        finally:
            self._hdlan_lock.release()

    def post_tools_canlog(self, body: dict) -> tuple[int, dict]:
        """Analyse a passively sniffed CAN capture: which ids are the pair?

        Accepts a file ``path`` (candump, SavvyCAN CSV or CRTD) or pasted
        ``text``. Read-only by construction: it never touches hardware.
        """
        path, text = body.get("path"), body.get("text")
        if path is not None and not isinstance(path, str):
            return 400, {"error": "'path' must be a string"}
        if text is not None and not isinstance(text, str):
            return 400, {"error": "'text' must be a string"}
        if not path and not text:
            return 400, {"error": "a capture 'path' or pasted 'text' is required"}
        try:
            if path:
                result = canlog.analyze_capture_file(
                    path, body.get("filter_ids", ""), body.get("decoder", ""),
                    body.get("byte_stats", False), body.get("monitor_cadence", False))
            else:
                result = canlog.analyze_capture_text(
                    text or "", body.get("filter_ids", ""), body.get("decoder", ""),
                    body.get("byte_stats", False), body.get("monitor_cadence", False))
        except canlog.CanLogError as exc:
            return 400, {"error": str(exc)}
        return 200, result

    def post_tools_klinelog(self, body: dict) -> tuple[int, dict]:
        """Characterise a K-Line capture: which local identifiers answered?

        This is how the 5AM table was built, made repeatable. Give it a tap
        of a diagnostic session (``path`` or pasted ``text``); give it the
        CSV the other tool wrote at the same time (``reference`` /
        ``reference_path``) and the scalings are solved rather than guessed.
        Read-only: it touches files, never hardware.
        """
        path, text = body.get("path"), body.get("text")
        reference_path, reference = body.get("reference_path"), body.get("reference")
        for field_name, value in (
            ("path", path),
            ("text", text),
            ("reference_path", reference_path),
            ("reference", reference),
        ):
            if value is not None and not isinstance(value, str):
                return 400, {"error": f"{field_name!r} must be a string"}
        if not path and not text:
            return 400, {"error": "a capture 'path' or pasted 'text' is required"}
        family = str(body.get("family") or "unknown")
        try:
            if path:
                result = klinelog.analyze_file(
                    path, reference_path or None, family=family)
            else:
                if not reference and reference_path:
                    from pathlib import Path as _Path
                    ref_file = _Path(reference_path)
                    if not ref_file.is_file():
                        return 400, {"error": f"no such reference log: {ref_file}"}
                    reference = ref_file.read_text(encoding="utf-8", errors="replace")
                result = klinelog.analyze(
                    text or "", reference if reference else None, family=family)
        except klinelog.KLineLogError as exc:
            return 400, {"error": str(exc)}
        return 200, result

    def post_tools_z2dif(self, body: dict) -> tuple[int, dict]:
        """Convert a Zeitronix ZT-2 (ZDL) CSV log to LogWorks DIF.

        What the mirrored ZT2CSVToLogWorksDIF tool does — with its documented
        factor-4 timeline error corrected by default (``timeline_factor=1.0``
        reproduces the reference tool's output). Accepts pasted ``text`` or
        a CSV ``path``; strict file-in/text-out, never hardware.
        """
        path, text = body.get("path"), body.get("text")
        if path is not None and not isinstance(path, str):
            return 400, {"error": "'path' must be a string"}
        if text is not None and not isinstance(text, str):
            return 400, {"error": "'text' must be a string"}
        if not path and not text:
            return 400, {"error": "a ZT-2 CSV 'path' or pasted 'text' is required"}
        raw_rate = body.get("sample_rate", logconvert.DEFAULT_SAMPLE_RATE)
        raw_factor = body.get("timeline_factor", logconvert.DEFAULT_TIMELINE_FACTOR)
        if isinstance(raw_rate, bool) or isinstance(raw_factor, bool):
            return 400, {"error": "'sample_rate' and 'timeline_factor' must be numbers"}
        try:
            rate = float(raw_rate)
            factor = float(raw_factor)
            if path:
                source = Path(path).read_text(
                    encoding="utf-8", errors="replace"
                )
            else:
                source = text or ""
            result = logconvert.convert_z2csv_to_dif(
                source, sample_rate=rate, timeline_factor=factor
            )
        except (OSError, logconvert.LogConvertError, ValueError, TypeError) as exc:
            return 400, {"error": str(exc)}
        return 200, result

    def post_tools_rpmsignal(self, body: dict) -> tuple[int, dict]:
        """Render a bench RPM trigger signal to a WAV file.

        What the mirrored RPMSensorEmu does with dedicated hardware, done
        with the sound card everyone has: a crank/cam trigger pattern
        (geometry presets transcribed from the reference tool's config
        files), constant RPM or reference-style batch ramps.
        """
        try:
            raw_pattern = body.get("pattern")
            if raw_pattern:
                if not isinstance(raw_pattern, str):
                    raise ValueError("'pattern' must be a string")
                try:
                    wheel = rpmsignal.PRESETS[raw_pattern.lower()]
                except KeyError:
                    return 400, {
                        "error": f"unknown pattern {raw_pattern!r}",
                        "presets": sorted(rpmsignal.PRESETS),
                    }
            else:
                if "teeth" not in body:
                    raise KeyError("teeth")
                raw_wheel = body.get("wheel", "crankshaft")
                if not isinstance(raw_wheel, str):
                    raise ValueError("'wheel' must be crankshaft or camshaft")
                wheel = rpmsignal.TriggerWheel(
                    self._int_field(body["teeth"], "teeth"),
                    self._int_field(body.get("missing", 0), "missing"),
                    raw_wheel,
                )
                if wheel.wheel not in ("crankshaft", "camshaft"):
                    return 400, {"error": "'wheel' must be crankshaft or camshaft"}
            if body.get("events") is not None:
                events = body["events"]
                if not isinstance(events, list):
                    raise ValueError("'events' must be a list of [duration_ms, rpm] rows")
            else:
                rpm = self._float_field(body.get("rpm", 0), "rpm")
                seconds = self._float_field(body.get("seconds", 0), "seconds")
                if rpm <= 0 or seconds <= 0:
                    return 400, {
                        "error": "pass 'rpm' + 'seconds', or 'events': "
                        "[[duration_ms, rpm (, rpm_end)], ...]"
                    }
                duration_ms = int(round(seconds * 10) * 100)  # 100 ms quanta
                events = [[duration_ms, rpm]]
            raw_name = body.get("name", "")
            if not isinstance(raw_name, str):
                raise ValueError("'name' must be a string")
            result = rpmsignal.generate(
                wheel,
                events,
                sample_rate=self._int_field(
                    body.get("sample_rate", rpmsignal.DEFAULT_SAMPLE_RATE), "sample_rate"
                ),
                duty=self._float_field(body.get("duty", 0.5), "duty"),
                amplitude=self._float_field(body.get("amplitude", 0.7), "amplitude"),
                name=raw_name,
            )
        except (KeyError, TypeError) as exc:
            return 400, {
                "error": f"missing field {exc}; need a preset 'pattern' or "
                "'teeth' (+ 'missing', 'wheel')"
            }
        except (ValueError, OverflowError, rpmsignal.SignalError) as exc:
            return 400, {"error": str(exc)}
        return 200, result

    def post_tools_ecu_checksum(self, body: dict) -> tuple[int, dict]:
        """Inspect or opt-in repair multi-brand ECU image checksums on a local file."""
        try:
            raw_family = body.get("family")
            if raw_family is not None and not isinstance(raw_family, str):
                raise ValueError("'family' must be a string")
            raw_mode = body.get("repair_mode")
            if raw_mode is not None and not isinstance(raw_mode, str):
                raise ValueError("'repair_mode' must be a string")
            image, is_base, _ = self._map_source(body, allow_centurion=True)
            family = (raw_family or "auto").strip()
            repair_mode = (raw_mode or "update").strip()
            matches = ecu_image_checksums.inspect_and_propose(
                image.data, algorithm=family, repair_mode=repair_mode
            )
        except (TuningError, FirmwareError, ValueError, OSError) as exc:
            return 400, {"error": str(exc)}
        if not body.get("repair"):
            return 200, {
                "writes_file": False,
                "source": {
                    "path": image.path, "sha256": image.sha256,
                    "bytes": image.size, "is_base_map": is_base,
                },
                "families": list(ecu_image_checksums.VERIFIERS),
                "verify_only_families": list(ecu_image_checksums.VERIFY_ONLY),
                "matches": matches,
            }
        if body.get("confirm") != "APPLY RESEARCH ECU CHECKSUM":
            return 400, {"error": "pass confirm='APPLY RESEARCH ECU CHECKSUM' to export a repaired research copy"}
        if family in ecu_image_checksums.VERIFY_ONLY:
            return 400, {"error": f"{family} is verify-only; checksum repair is not supported"}
        if not family or family == "auto" or family not in ecu_image_checksums.REPAIRERS:
            return 400, {"error": "an explicit 'family' is required when repair=true"}
        if body.get("expected_source_sha256") != image.sha256:
            return 400, {"error": "source image SHA-256 changed; inspect the image again"}
        match = next((m for m in matches if m["family"] == family), None)
        if match is None or not match.get("repaired_ok") or not match.get("output_sha256"):
            detail = match.get("repair_error") if match else None
            msg = (
                f"image is not recognised as repairable {family}: {detail}"
                if detail
                else f"image is not recognised as repairable {family}"
            )
            return 400, {"error": msg}
        if not match.get("byte_changes"):
            return 400, {"error": f"image already satisfies {family} checksum; no repair needed"}
        if body.get("expected_output_sha256") != match["output_sha256"]:
            return 400, {"error": "repaired output SHA-256 changed; inspect the image again"}
        try:
            repaired = ecu_image_checksums.repair_with_mode(family, image.data, repair_mode)
        except ValueError as exc:
            return 400, {"error": str(exc)}
        out_hash = hashlib.sha256(repaired).hexdigest()
        if out_hash != match["output_sha256"]:
            return 400, {"error": "repaired output verification failed"}
        manifest = {
            "schema": "guzzionboard.ecu-checksum-repair/v1",
            "research_only": True,
            "flash_ready": False,
            "family": family,
            "label": match["label"],
            "tested": match["tested"],
            "warning": f"Not flash-ready: {match['caveat']}",
            "source": {
                "path": image.path, "sha256": image.sha256,
                "bytes": image.size, "is_base_map": is_base,
            },
            "byte_changes": match["byte_changes"],
            "output_sha256": out_hash,
            "upstream_source": match["source"],
        }
        if family == "bosch_mg1":
            manifest["repair_mode"] = repair_mode
        directory = resources.data_root() / "research" / "ecu-checksum"
        directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        stem = f"{family}-repaired-{out_hash[:12]}-{secrets.token_hex(8)}"
        if family in ("triumph_keihin_hex", "ktm_keihin_hex", "sagem_tuneecu_hex", "walbro_tuneecu_hex"):
            ext = ".hex"
        elif family == "harley_delphi" and Path(image.path or "").suffix.lower() == ".ori":
            ext = ".ori"
        else:
            ext = ".bin"
        output = directory / (stem + ext)
        report = directory / (stem + ".json")
        created_output = created_report = False
        try:
            descriptor = os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            created_output = True
            with os.fdopen(descriptor, "wb") as f:
                f.write(repaired)
            descriptor = os.open(report, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            created_report = True
            with os.fdopen(descriptor, "w", encoding="utf-8") as f:
                json.dump(manifest, f, indent=2)
                f.write("\n")
        except OSError as exc:
            if created_output:
                output.unlink(missing_ok=True)
            if created_report:
                report.unlink(missing_ok=True)
            return 400, {"error": str(exc)}
        return 201, {"path": str(output), "manifest_path": str(report), "manifest": manifest}

    def get_gearing(self, query: dict) -> tuple[int, dict]:
        def number(name, default):
            try:
                return float((query.get(name) or [default])[0])
            except (TypeError, ValueError):
                return default

        def floats(name):
            out = []
            for part in str((query.get(name) or [""])[0]).replace(";", ",").split(","):
                part = part.strip()
                if not part:
                    continue
                try:
                    value = float(part)
                except ValueError:
                    continue
                if value > 0:
                    out.append(value)
            return out

        preset = (query.get("preset") or [""])[0]
        preset_data = tools.GEARING_PRESETS.get(preset, {})
        gears = floats("gears") or preset_data.get("gears")
        rpm_values = [int(v) for v in floats("rpm")] or None
        kwargs = {
            "final_drive": number("final_drive", 4.125),
            "tyre": (query.get("tyre") or ["180/55-17"])[0],
            "primary": number("primary", 1.0),
        }
        if gears:
            kwargs["gears"] = gears
        result = tools.Gearing(**kwargs).table(rpm_values)
        if preset and preset_data:
            result["preset"] = preset
            result["max_rpm"] = preset_data.get("max_rpm")
        # the per-model ratio sets read out of the reference app, so the
        # client can offer them without shipping its own copy
        result["presets"] = tools.GEARING_PRESETS
        result["gear_ratios_used"] = gears or tools.Gearing().gears
        return 200, result

    def get_export(self, query: dict) -> tuple[int, dict]:
        """A recorded session as CSV or JSON.

        The CSV is one row per polling sweep, with a units row and the raw
        bytes beside every value - a spreadsheet that still carries its own
        provenance.
        """
        name = (query.get("name") or [""])[0]
        fmt = (query.get("format") or ["csv"])[0]
        if fmt not in tools.EXPORTERS:
            return 400, {"error": f"unknown format {fmt!r}"}
        path = self._session_path(name)
        if path is None:
            return 404, {"error": "no such session"}
        events = list(SessionLog.read(path))
        content = tools.EXPORTERS[fmt](events)
        header_rows = 2 if fmt == "csv" else 1
        return 200, {
            "format": fmt,
            "name": name,
            "filename": f"{Path(name).stem}.{'json' if fmt == 'json' else 'csv'}",
            "rows": max(0, content.count("\n") - header_rows),
            "content": content,
            "csv": content if fmt != "json" else "",
            "note": (
                "One row per polling sweep. The second row carries the units, "
                "and the raw bytes travel with every value."
            ),
        }
