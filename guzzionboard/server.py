"""Dependency-free local HTTP API and static file server.

This is the seam the desktop shell sits on: it binds loopback, speaks JSON,
holds exactly one :class:`~guzzionboard.workstation.Workstation`, and does not
care whether the page in front of it is a browser tab
(:mod:`guzzionboard.__main__`) or a native window
(:mod:`guzzionboard.desktop`).
"""
from __future__ import annotations

import base64
import binascii
import gzip
import hashlib
import json
import math
import mimetypes
import os
import re
import secrets
import threading
import time
import traceback
import xml.etree.ElementTree as ET
from dataclasses import asdict
from email.utils import parsedate_to_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import adapter as adapter_mod
from . import (
    bikestudio,
    buell_archive,
    buell_burn,
    buell_ddfi,
    buell_epr,
    canlog,
    definition_authoring,
    ecu_image_checksums,
    harley_hdlan_listen,
    harley_memory,
    honda_checksum_research,
    honda_keihin_offline,
    honda_mgz,
    honda_tuning,
    j2534,
    jetdrive,
    klinelog,
    logconvert,
    procedures,
    replay,
    resources,
    rpmsignal,
    rusefi_read,
    rusefi_tune,
    sessiondiff,
    tools,
    tune_readiness,
    tune_workflow,
    tunerpro,
    yamaha_mt03_listen,
)
from . import confirmations as confirmations_mod
from . import preferences as preferences_mod
from . import protocol_updates as protocol_updates_mod
from .basemap import BaseMapError
from .catalog import CatalogError
from .checksums import (
    PLUGIN_DIR as CHECKSUM_PLUGIN_DIR,
)
from .checksums import (
    ChecksumUnavailable,
)
from .checksums import (
    load_providers as load_local_checksum_providers,
)
from .derived import CHANNELS as DERIVED_CHANNELS
from .derived import Analyzer
from .diagnostics import NotConnected
from .firmware import FirmwareError, FirmwareImage
from .map_analysis import LogAnalysisError, analyze_fuel_log
from .maps import (
    BUNDLED_XDF_DIR,
    XDF_DIR,
    XdfError,
    XdfFile,
    available_xdfs,
    fitment,
    group_xdfs,
    library_payload,
    read_xdf_bytes,
)
from .physical_validation import (
    VALIDATION_DIR as PHYSICAL_VALIDATION_DIR,
)
from .physical_validation import (
    PhysicalValidationError,
)
from .physical_validation import (
    load_manifests as load_physical_validation,
)
from .physical_validation import (
    validate_manifest as validate_physical_manifest,
)
from .programming import ProgrammingError, ProgrammingService
from .protocol.kwp2000 import ProtocolError
from .recommendations import (
    PACKAGE_DIR as RECOMMENDATION_PACKAGE_DIR,
)
from .recommendations import (
    RecommendationPackageError,
)
from .recommendations import (
    load_packages as load_recommendation_packages,
)
from .recommendations import (
    validate_package as validate_recommendation_package,
)
from .safety import SafetyViolation, TokenError
from .security import SecurityUnavailable, describe_all, load_plugins
from .sessionlog import SessionLog
from .transports.base import TransportError, TransportUnavailable
from .transports.simulator import FAULTS as SIM_FAULTS
from .transports.simulator import FAULTS_BY_KEY as SIM_FAULTS_BY_KEY
from .tuning import (
    CUSTOM_RECOMMENDATION_MODES,
    TUNING_ACKNOWLEDGEMENT,
    TuningError,
    build_tune,
    prepare_tune,
)
from .workstation import Workstation


def load_checksum_providers():
    local, errors = load_local_checksum_providers()
    builtins = [honda_tuning.provider(), honda_mgz.provider(), *honda_keihin_offline.providers()]
    builtin_ids = {provider.provider_id for provider in builtins}
    filtered = []
    for item in local:
        if item.provider_id in builtin_ids:
            errors.append({
                "path": item.source,
                "error": "provider id is reserved by the built-in Honda provider",
            })
        else:
            filtered.append(item)
    return [*builtins, *filtered], errors


def checksum_provider_by_id(provider_id: str):
    providers, errors = load_checksum_providers()
    for provider in providers:
        if provider.provider_id == provider_id:
            return provider
    raise ChecksumUnavailable(
        f"no checksum provider with id {provider_id!r}; "
        f"{len(errors)} plugin(s) failed to load"
    )


#: The UI directory. Resolved through :mod:`guzzionboard.resources` so an
#: installed build finds the copy an installer shipped and a source checkout
#: finds the repository one. A broken install is reported when a page is
#: requested rather than at import time.
try:
    WEB_ROOT = resources.web_root()
except resources.BundleIncomplete:  # pragma: no cover - exercised via resources
    WEB_ROOT = resources.bundle_root() / "web"

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json",
    ".svg": "image/svg+xml",
}

#: The request policy (Host, Origin, desktop token) lives in its own module so
#: it can be read without importing the whole API. Re-exported here because
#: this is the name the rest of the app and its tests already use.
from .http_policy import (  # noqa: E402  (after the module docstring block)
    TOKEN_HEADER,
    TOKEN_QUERY,
    RequestGuard,
    _binds_loopback,
    guard_for_bind,
)

#: The workstation page ships with ``web/demo-api.js``, an in-browser stand-in
#: for this server used when the page is hosted statically (GitHub Pages).
#: When *this* process is serving the page there is a real backend, so the
#: body is marked and the shim stands down. One marker, no guessing from
#: hostnames or ports.
LIVE_BACKEND_MARKER = b'<body data-backend="live">'

#: Loaded into the page only when the desktop shell is serving it. It must be
#: in place before ``app.js`` runs: it installs the launch token on every API
#: call and reroutes "save this file" from a browser download to the host.
DESKTOP_BRIDGE_PATH = "/desktop-bridge.js"
DESKTOP_BRIDGE_TAG = b'<script src="/desktop-bridge.js"></script>'
DESKTOP_BODY_TAG = b'<body data-backend="live" data-desktop="1">'


#: The two scripts that implement the hosted demo. Together they are ~380 KiB
#: of browser code that stands down immediately when the real backend is in
#: front of the page (``demo-api.js`` sees the marker below and returns), so a
#: local install should never download them at all.
_DEMO_SCRIPT_TAGS = re.compile(
    rb"[ \t]*<script src=\"demo-(?:api|lab)\.js\"></script>[ \t]*\r?\n?"
)


#: The page is one application, and it may frame nothing and be framed by
#: nothing. ``script-src 'self'`` is deliberately not paired with
#: ``'unsafe-inline'``... except that the app itself is written with inline
#: handlers in places, so the policy keeps inline styles and scripts working
#: while removing remote code and framing. Tightening ``script-src`` further
#: is a separate, testable change (see docs/FRONTEND.md).
SECURITY_HEADERS = {
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": (
        "frame-ancestors 'none'; "
        "object-src 'none'; "
        "base-uri 'none'; "
        "form-action 'self'"
    ),
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
}

#: Static assets are revalidated on every load (cheap: one 304) rather than
#: refetched, because the UI is ~1.5 MiB of JavaScript and CSS.
STATIC_CACHE_CONTROL = "no-cache"

#: Below this size compression costs more than it saves on a loopback socket.
GZIP_MIN_BYTES = 1024


#: A page served from a non-loopback bind has to prove it was given this
#: launch's token (see :func:`guzzionboard.http_policy.guard_for_bind`). The
#: token arrives once in the URL the start-up banner prints; this script moves
#: it into the tab, scrubs it from the address bar, and attaches it to every
#: ``/api/`` call - including the ``sendBeacon`` on unload, which cannot carry
#: a header. Inlined rather than served as a file so a page load cannot race
#: the patch.
TOKEN_BRIDGE_SCRIPT = b"""<script>
/* This workstation is bound to a non-loopback address, so its API requires
   the per-launch token printed in the start-up banner. It is read from the URL
   once, kept for this tab only, and removed from the address bar so it does
   not reach history, a bookmark or a screenshot. See docs/FRONTEND.md. */
(function () {
  'use strict';
  var KEY = 'gobBenchToken';
  var params = new URLSearchParams(window.location.search);
  var fromUrl = params.get('token');
  if (fromUrl) {
    try { window.sessionStorage.setItem(KEY, fromUrl); } catch (e) { /* private mode */ }
    params.delete('token');
    var rest = params.toString();
    window.history.replaceState(
      null, '', window.location.pathname + (rest ? '?' + rest : '') + window.location.hash
    );
  }
  var token = null;
  try { token = window.sessionStorage.getItem(KEY); } catch (e) { token = fromUrl; }
  if (!token) return;
  var realFetch = window.fetch.bind(window);
  window.fetch = function (input, init) {
    if (typeof input !== 'string' || input.indexOf('/api/') !== 0) {
      return realFetch(input, init);
    }
    init = init || {};
    var headers = new Headers(init.headers || {});
    headers.set('X-GuzziOnBoard-Token', token);
    init.headers = headers;
    return realFetch(input, init);
  };
  var realBeacon = navigator.sendBeacon && navigator.sendBeacon.bind(navigator);
  if (realBeacon) {
    navigator.sendBeacon = function (url, data) {
      if (typeof url === 'string' && url.indexOf('/api/') === 0) {
        url += (url.indexOf('?') === -1 ? '?' : '&') + 'token=' + encodeURIComponent(token);
      }
      return realBeacon(url, data);
    };
  }
})();
</script>"""


def add_token_bridge(body: bytes) -> bytes:
    """Install the bench-token bridge ahead of the application scripts."""
    if b"gobBenchToken" in body:
        return body
    if LIVE_BACKEND_MARKER in body:
        return body.replace(LIVE_BACKEND_MARKER,
                            LIVE_BACKEND_MARKER + b"\n" + TOKEN_BRIDGE_SCRIPT, 1)
    return body.replace(b"<body>", b"<body>" + TOKEN_BRIDGE_SCRIPT, 1)


def mark_live_backend(body: bytes) -> bytes:
    """Tag the served workstation page as backed by this process.

    Also drops the two hosted-demo scripts: with a real backend behind the
    page they do nothing but cost every page load ~380 KiB of transfer and
    parse time. The marker stays the single source of truth - the scripts are
    simply not needed where the marker is set.
    """
    if LIVE_BACKEND_MARKER not in body:
        body = body.replace(b"<body>", LIVE_BACKEND_MARKER, 1)
    return _DEMO_SCRIPT_TAGS.sub(b"", body)


def mark_desktop(body: bytes) -> bytes:
    """Tag the page as desktop-hosted and load the bridge ahead of the app."""
    if b'data-desktop="1"' in body:
        return body
    body = mark_live_backend(body)
    body = body.replace(LIVE_BACKEND_MARKER, DESKTOP_BODY_TAG, 1)
    return body.replace(DESKTOP_BODY_TAG, DESKTOP_BODY_TAG + b"\n" + DESKTOP_BRIDGE_TAG, 1)



class JobRunner:
    """One long-running memory operation at a time, with live progress.

    Reading an ECU takes twenty to thirty minutes, so these cannot run inside
    a request. Exactly one job may be in flight: concurrent flash operations
    on one ECU are never something the user meant.
    """

    def __init__(self):
        #: Guards both the thread handle and every mutation of ``_state`` so
        #: the job thread's progress writes are visible to ``status()`` reads
        #: without a torn dict (a job thread and the HTTP handler race here).
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self._state: dict = {"name": None, "state": "idle"}

    def start(self, name: str, fn) -> dict:
        with self._lock:
            if self._thread and self._thread.is_alive():
                raise ProgrammingError(
                    f"{self._state['name']} is still running; wait for it to "
                    "finish or disconnect"
                )
            self._state = {
                "name": name, "state": "running", "started": time.time(),
                "progress": None, "result": None, "error": None,
            }

        def report(progress):
            with self._lock:
                self._state["progress"] = progress.as_dict()

        def target():
            try:
                result = fn(report)
                with self._lock:
                    self._state["result"] = result
                    self._state["state"] = "done"
            except BaseException as exc:
                with self._lock:
                    self._state["error"] = f"{type(exc).__name__}: {exc}"
                    self._state["state"] = "failed"
            finally:
                with self._lock:
                    self._state["finished"] = time.time()

        # The thread handle is published under the same lock ``start`` held, so
        # two concurrent starts cannot both believe they claimed the slot.
        with self._lock:
            self._thread = threading.Thread(target=target, daemon=True, name=name)
            self._thread.start()
            state = dict(self._state)
            state["running"] = True
        return state

    def status(self) -> dict:
        with self._lock:
            state = dict(self._state)
            state["running"] = bool(self._thread and self._thread.is_alive())
        return state


class Api:
    """Route table. Each handler returns ``(status, payload)``.

    ``desktop`` is the shell's bridge object (:class:`guzzionboard.desktop.
    DesktopBridge`) when this process owns a native window, and ``None`` when
    the page was opened in a browser. The desktop routes answer honestly
    either way instead of pretending: a browser session has no host to ask.
    """

    def __init__(self, workstation: Workstation, *, desktop=None):
        self.ws = workstation
        self.desktop = desktop
        #: The guided tuning workflow's sessions. Kept on the Api rather than on
        #: the workstation because a half-finished editing pass is request
        #: state: it has a loaded image, a passed liability acknowledgement and
        #: a reviewed plan hash, none of which belong in the connection state or
        #: in a saved session file.
        self._tune = tune_workflow.TuneWorkflow()
        #: Guards the per-request state below. ``ThreadingHTTPServer`` runs
        #: every request on its own thread, and the page overlaps requests by
        #: design (ribbon buttons, keyboard shortcuts, a status poll every five
        #: seconds), so "one tab, one request at a time" is not an assumption
        #: this object may make. A re-entrant lock keeps handlers that call one
        #: another (``get_live`` -> ``_analysis``) simple.
        self._state_lock = threading.RLock()
        self._prog: ProgrammingService | None = None
        #: Derived channels and plausibility checks keep a short rolling
        #: window, so the analyzer outlives a single request but is thrown
        #: away whenever the underlying conversation changes.
        self._analyzer: Analyzer | None = None
        self._analyzer_for = None
        #: The guided procedure currently being worked through, if any.
        self._run: procedures.ProcedureRun | None = None
        self.jobs = JobRunner()
        self.auto_protocol_updates = None
        self._hdlan_lock = threading.Lock()
        self._yamaha_observation_lock = threading.Lock()
        self._rusefi_lock = threading.Lock()
        self._rusefi_active = threading.Event()
        self._rusefi_read = None
        self._rusefi_plan = None
        self._buell_lock = threading.Lock()
        self._buell_write_plan = None
        self._buell_read = None
        self._buell_writing = threading.Event()
        self._harley_memory_lock = threading.Lock()
        self._harley_memory_plan = None
        self._harley_memory_read = None
        self._harley_memory_active = threading.Event()
        self._jetdrive_lock = threading.Lock()
        self._bikestudio_lock = threading.Lock()

    # -- catalog ----------------------------------------------------------
    def get_catalog(self, query: dict) -> tuple[int, dict]:
        catalog = self.ws.catalog
        return 200, {
            "summary": catalog.summary(),
            "makes": catalog.makes(),
            "models": [
                {
                    "model": model,
                    "variants": [v.as_dict() for v in catalog.find(model)],
                }
                for model in catalog.models()
            ],
            "vehicles": [
                {
                    "make": v.make, "model": v.model,
                    "year_from": v.year_from, "year_to": v.year_to,
                    "ecu": v.ecu,
                }
                for v in catalog.vehicles
            ],
            "ecus": [e.as_dict() for e in catalog.ecus.values()],
        }

    def get_resolve(self, query: dict) -> tuple[int, dict]:
        model = (query.get("model") or [""])[0]
        make = (query.get("make") or [""])[0]
        year = int((query.get("year") or ["0"])[0] or 0)
        matches = self.ws.catalog.find(model, year or None, make)
        return 200, {
            "model": model,
            "make": make,
            "year": year,
            "ambiguous": len(matches) > 1,
            "matches": [
                {**m.as_dict(), "ecu_detail": self.ws.catalog.ecu(m.ecu).as_dict()}
                for m in matches
            ],
        }

    @staticmethod
    def _int_field(value: object, name: str) -> int:
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise ValueError(f"{name!r} must be an integer")
        try:
            return int(value)
        except (ValueError, OverflowError) as exc:
            raise ValueError(f"{name!r} must be an integer") from exc

    @staticmethod
    def _float_field(value: object, name: str) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            raise ValueError(f"{name!r} must be a finite number")
        try:
            out = float(value)
        except ValueError as exc:
            raise ValueError(f"{name!r} must be a finite number") from exc
        if not math.isfinite(out):
            raise ValueError(f"{name!r} must be a finite number")
        return out

    # -- lifecycle --------------------------------------------------------
    def post_select(self, body: dict) -> tuple[int, dict]:
        try:
            text_fields: dict[str, str] = {}
            for field, default in (
                ("model", ""),
                ("ecu", ""),
                ("make", ""),
                ("transport", "simulator"),
                ("device", ""),
                ("can_interface", ""),
                ("can_serial", ""),
            ):
                raw = body.get(field)
                val = default if raw is None else raw
                if not isinstance(val, str):
                    raise ValueError(f"{field!r} must be a string")
                text_fields[field] = val
            raw_year = body.get("year")
            year = 0 if raw_year in (None, "") else self._int_field(raw_year, "year")
            return 200, self.ws.select(
                model=text_fields["model"],
                year=year,
                ecu=text_fields["ecu"],
                make=text_fields["make"],
                transport=text_fields["transport"],
                device=text_fields["device"],
                can_tx_id=body.get("can_tx_id", ""),
                can_rx_id=body.get("can_rx_id", ""),
                can_interface=text_fields["can_interface"],
                can_serial=text_fields["can_serial"],
            )
        except (ValueError, CatalogError) as exc:
            return 400, {"error": str(exc)}

    def post_connect(self, body: dict) -> tuple[int, dict]:
        return 200, self.ws.connect(
            mode=body.get("mode", "simulator"),
            init_method=body.get("init_method"),
        )

    def post_disconnect(self, body: dict) -> tuple[int, dict]:
        return 200, self.ws.disconnect()

    def get_status(self, query: dict) -> tuple[int, dict]:
        return 200, self.ws.status()

    def post_checklist(self, body: dict) -> tuple[int, dict]:
        return 200, self.ws.accept_checklist(bool(body.get("accepted")))

    # -- the desktop shell ------------------------------------------------
    #
    # A window cannot do everything a browser does: `a.download` is off by
    # default, `window.print()` is not implemented by every engine, and a
    # second launch of the installed app should not start a second
    # workstation. These routes are that difference, and only that.

    def get_desktop(self, query: dict) -> tuple[int, dict]:
        if self.desktop is None:
            return 200, {
                "available": False,
                "reason": (
                    "This page was opened in a browser, so there is no host "
                    "shell to ask. Downloads use the browser's own folder."
                ),
            }
        return 200, self.desktop.info()

    def get_desktop_ping(self, query: dict) -> tuple[int, dict]:
        """Cheap liveness probe, used to recognise our own earlier launch."""
        from . import __version__

        return 200, {
            "ok": True,
            "app": resources.APP_NAME,
            "version": __version__,
            "desktop": self.desktop is not None,
        }

    def _require_desktop(self, what: str):
        if self.desktop is None:
            raise ValueError(f"{what} needs the desktop app; this page is in a browser")
        return self.desktop

    def post_desktop_raise(self, body: dict) -> tuple[int, dict]:
        if self.desktop is None:
            return 200, {"ok": False, "reason": "no window to raise (browser session)"}
        return 200, self.desktop.raise_window()

    def post_desktop_save(self, body: dict) -> tuple[int, dict]:
        desktop = self._require_desktop("saving a file next to the app")
        name = body.get("name")
        content = body.get("content")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("'name' is required")
        if not isinstance(content, str):
            raise ValueError("'content' must be a string")
        return 200, desktop.save_text(name, content)

    def post_desktop_save_binary(self, body: dict) -> tuple[int, dict]:
        desktop = self._require_desktop("saving a binary export")
        name, encoded = body.get("name"), body.get("content_base64")
        if not isinstance(name, str) or not name.strip():
            raise ValueError("'name' is required")
        if not isinstance(encoded, str) or len(encoded) > 1398104:
            raise ValueError("binary export must be base64 and at most 1 MiB")
        try:
            data = base64.b64decode(encoded, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("invalid base64 binary export") from exc
        if len(data) > 1024 * 1024:
            raise ValueError("binary export exceeds 1 MiB")
        if base64.b64encode(data).decode("ascii") != encoded:
            raise ValueError("invalid base64 binary export")
        return 200, desktop.save_binary(name, data)

    def post_desktop_print(self, body: dict) -> tuple[int, dict]:
        desktop = self._require_desktop("printing")
        html = body.get("html")
        if not isinstance(html, str) or not html.strip():
            raise ValueError("'html' is required")
        return 200, desktop.print_view(html)

    def post_desktop_open_external(self, body: dict) -> tuple[int, dict]:
        desktop = self._require_desktop("opening a link in your browser")
        return 200, desktop.open_external(str(body.get("url") or ""))

    def post_desktop_open_folder(self, body: dict) -> tuple[int, dict]:
        desktop = self._require_desktop("opening a folder")
        return 200, desktop.open_folder(str(body.get("which") or "exports"))

    def post_desktop_quit(self, body: dict) -> tuple[int, dict]:
        desktop = self._require_desktop("closing the app")
        return 200, desktop.quit()

    # -- workstation preferences ------------------------------------------
    def _default_export_dir(self):
        desk = getattr(self.desktop, "desk", None)
        return getattr(desk, "initial_directory", None) or getattr(desk, "directory", None)

    def get_preferences(self, query: dict) -> tuple[int, dict]:
        return 200, preferences_mod.load(self._default_export_dir())

    def get_preferences_browse(self, query: dict) -> tuple[int, dict]:
        scope = str((query.get("scope") or ["load"])[0])
        preset_id = (query.get("preset_id") or [None])[0]
        return 200, preferences_mod.browse_preset(
            scope,
            str(preset_id) if preset_id else None,
            default_export_dir=self._default_export_dir(),
        )

    def post_preferences(self, body: dict) -> tuple[int, dict]:
        updated = preferences_mod.update(body, default_export_dir=self._default_export_dir())
        if any(k in body for k in ("active_save_preset", "save_presets", "reset")):
            setter = getattr(self.desktop, "set_export_dir", None)
            if callable(setter) and updated.get("active_save_dir"):
                setter(updated["active_save_dir"])
        return 200, updated

    def post_preferences_save_file(self, body: dict) -> tuple[int, dict]:
        name = body.get("name")
        content = body.get("content")
        preset_id = body.get("preset_id")
        if preset_id is not None and not isinstance(preset_id, str):
            raise ValueError("'preset_id' must be a string")
        return 200, preferences_mod.save_to_preset(
            name,
            content,
            preset_id=preset_id,
            default_export_dir=self._default_export_dir(),
        )

    # -- diagnostics ------------------------------------------------------
    def get_identify(self, query: dict) -> tuple[int, dict]:
        return 200, self.ws.require_service().identify().as_dict()

    def _analysis(self) -> Analyzer:
        service = self.ws.require_service()
        with self._state_lock:
            if self._analyzer is None or self._analyzer_for is not service:
                self._analyzer = Analyzer(service.profile)
                self._analyzer_for = service
            return self._analyzer

    def get_live(self, query: dict) -> tuple[int, dict]:
        keys = (query.get("keys") or [""])[0]
        selected = [k for k in keys.split(",") if k] or None
        service = self.ws.require_service()
        # The read itself serialises on the diagnostics session; the analyzer
        # is this object's own state and needs this object's lock.
        samples = service.read_parameters(selected)
        with self._state_lock:
            analysis = self._analysis().update(samples)
        return 200, {
            "at": samples[0].at if samples else 0,
            "samples": [s.as_dict() for s in samples],
            "derived": analysis["derived"],
            "findings": analysis["findings"],
            "analysis_note": (
                "Derived values are computed by the workstation from the "
                "samples above, not read from the ECU. Findings are "
                "interpretations, not measurements."
            ),
        }

    # -- the simulated motorcycle -----------------------------------------
    #
    # Controls for the built-in simulator only. There is deliberately no
    # equivalent for a real bike: nothing here may ever reach down a K-Line.

    def _simulated_ecu(self):
        """The :class:`SimulatedEcu` behind the current connection, if any."""
        service = self.ws.service
        transport = getattr(service, "transport", None) if service else None
        return getattr(transport, "ecu", None)

    def _sim_payload(self, ecu) -> dict:
        return {
            "available": True,
            "transport": self.ws.selection.transport_kind,
            "engine": ecu.engine.as_dict(),
            "faults": [
                {**f.as_dict(), "active": f.key in ecu.engine.faults}
                for f in SIM_FAULTS
            ],
            "comms": {
                "drop_rate": ecu.drop_rate,
                "corrupt_rate": ecu.corrupt_rate,
                "pending_rate": ecu.pending_rate,
                "extra_latency": ecu.extra_latency,
            },
            "dtc_timing": {
                "pending_after": ecu.dtc_pending_after,
                "confirm_after": ecu.dtc_confirm_after,
            },
            "note": (
                "This is the simulated motorcycle, not a setting on a real "
                "one. Seeded faults change the live channels first and mature "
                "into fault memory afterwards."
            ),
        }

    def get_sim(self, query: dict) -> tuple[int, dict]:
        ecu = self._simulated_ecu()
        if ecu is None:
            return 200, {
                "available": False,
                "transport": self.ws.selection.transport_kind,
                "faults": [f.as_dict() for f in SIM_FAULTS],
                "reason": (
                    "Connect with the simulator (or the virtual CAN bus) to "
                    "drive the simulated engine."
                ),
            }
        return 200, self._sim_payload(ecu)

    def post_sim_engine(self, body: dict) -> tuple[int, dict]:
        ecu = self._simulated_ecu()
        if ecu is None:
            return 400, {"error": "not connected to a simulated ECU"}
        engine = ecu.engine
        if "running" in body:
            engine.start() if bool(body["running"]) else engine.stop()
        if "throttle_pct" in body:
            throttle = self._float_field(body["throttle_pct"], "throttle_pct")
            engine.throttle_pct = max(0.0, min(100.0, throttle))
            engine.auto_blip = False
        if "ambient_c" in body:
            engine.ambient_c = max(-30.0, min(55.0, self._float_field(body["ambient_c"], "ambient_c")))
        if "battery_health" in body:
            bh = self._float_field(body["battery_health"], "battery_health")
            engine.battery_health = max(0.5, min(1.1, bh))
        if "in_gear" in body:
            engine.in_gear = bool(body["in_gear"])
        if "auto_blip" in body:
            engine.auto_blip = bool(body["auto_blip"])
        if "advance_s" in body:
            engine.advance(max(0.0, min(3600.0, self._float_field(body["advance_s"], "advance_s"))))
        return 200, self._sim_payload(ecu)

    def post_sim_faults(self, body: dict) -> tuple[int, dict]:
        ecu = self._simulated_ecu()
        if ecu is None:
            return 400, {"error": "not connected to a simulated ECU"}
        if "faults" in body:
            raw_faults = body["faults"]
            if raw_faults is None:
                requested: list[str] = []
            elif isinstance(raw_faults, list) and all(isinstance(k, str) for k in raw_faults):
                requested = list(raw_faults)
            else:
                return 400, {"error": "'faults' must be a list of strings"}
        else:
            requested = list(ecu.engine.faults)
            key = body.get("key")
            if key is not None and not isinstance(key, str):
                return 400, {"error": "'key' must be a string"}
            if key:
                if bool(body.get("active", True)):
                    requested.append(key)
                else:
                    requested = [k for k in requested if k != key]
        unknown = [k for k in requested if k not in SIM_FAULTS_BY_KEY]
        if unknown:
            return 400, {"error": f"unknown fault(s): {', '.join(unknown)}"}
        ecu.engine.set_faults(requested)
        return 200, self._sim_payload(ecu)

    def post_sim_comms(self, body: dict) -> tuple[int, dict]:
        ecu = self._simulated_ecu()
        if ecu is None:
            return 400, {"error": "not connected to a simulated ECU"}
        for key in ("drop_rate", "corrupt_rate", "pending_rate"):
            if key in body:
                setattr(ecu, key, max(0.0, min(1.0, self._float_field(body[key], key))))
        if "extra_latency" in body:
            lat = self._float_field(body["extra_latency"], "extra_latency")
            ecu.extra_latency = max(0.0, min(2.0, lat))
        return 200, self._sim_payload(ecu)

    def get_derived_catalog(self, query: dict) -> tuple[int, dict]:
        return 200, {"channels": [
            {"key": c.key, "name": c.name, "unit": c.unit, "group": c.group,
             "sources": list(c.sources), "note": c.note, "delta": c.delta}
            for c in DERIVED_CHANNELS
        ]}

    def get_parameters(self, query: dict) -> tuple[int, dict]:
        profile = self.ws.selection.profile
        if profile is None:
            return 400, {"error": "no vehicle selected"}
        return 200, {"parameters": [p.as_dict() for p in profile.live_parameters]}

    def get_dtcs(self, query: dict) -> tuple[int, dict]:
        service = self.ws.require_service()
        result = service.read_dtcs()
        decision = service.check_clear_dtcs()
        return 200, {
            **result,
            "context_note": (
                "Observed by the workstation at read time - these ECUs do not "
                "expose an ECU-stored freeze frame, and this is not one."
            ),
            "clear": decision.as_dict(),
        }

    def post_dtcs_clear(self, body: dict) -> tuple[int, dict]:
        return 200, self.ws.require_service().clear_dtcs(body.get("token", ""))

    # -- service actions --------------------------------------------------
    def get_actuators(self, query: dict) -> tuple[int, dict]:
        service = self.ws.require_service()
        out = []
        for actuator in service.profile.actuators:
            decision = service.check_actuator(actuator.key)
            out.append({**actuator.as_dict(), "decision": decision.as_dict()})
        return 200, {"actuators": out, "active": service.active_outputs and {
            k: round(v, 1) for k, v in service.active_outputs.items()
        } or {}}

    def post_actuator_pulse(self, body: dict) -> tuple[int, dict]:
        key = body["key"]
        if not isinstance(key, str):
            return 400, {"error": "'key' must be a string"}
        seconds = body.get("seconds")
        if seconds is not None:
            seconds = self._float_field(seconds, "seconds")
        return 200, self.ws.require_service().pulse_actuator(
            key, body.get("token", ""), seconds
        )

    def post_actuator_release(self, body: dict) -> tuple[int, dict]:
        key = body["key"]
        if not isinstance(key, str):
            return 400, {"error": "'key' must be a string"}
        return 200, self.ws.require_service().release_actuator(key)

    def get_routines(self, query: dict) -> tuple[int, dict]:
        service = self.ws.require_service()
        out = []
        for routine in service.profile.routines:
            decision = service.check_routine(routine.key)
            out.append({**routine.as_dict(), "decision": decision.as_dict()})
        return 200, {"routines": out}

    def post_routine_run(self, body: dict) -> tuple[int, dict]:
        key = body["key"]
        if not isinstance(key, str):
            return 400, {"error": "'key' must be a string"}
        return 200, self.ws.require_service().run_routine(
            key, body.get("token", "")
        )

    # -- discovery --------------------------------------------------------
    def post_discover(self, body: dict) -> tuple[int, dict]:
        service = self.ws.require_service()
        start = self._int_field(body.get("start", 0x30), "start")
        end = self._int_field(body.get("end", 0x7F), "end")
        return 200, service.discover_identifiers(start, end)

    # -- sessions and reports ---------------------------------------------
    def get_sessions(self, query: dict) -> tuple[int, dict]:
        return 200, {"sessions": SessionLog.list_sessions(self.ws.session_dir)}

    def post_sessions_compare(self, body: dict) -> tuple[int, dict]:
        a, b = body.get("a"), body.get("b")
        if not (isinstance(a, str) and a and isinstance(b, str) and b):
            return 400, {"error": "two session names, 'a' and 'b', are required"}
        if a == b:
            return 400, {"error": "pick two different sessions"}
        paths = {}
        for name in (a, b):
            candidate = self._session_path(name)
            if candidate is None:
                return 404, {"error": f"no such session: {name!r}"}
            paths[name] = candidate
        try:
            return 200, sessiondiff.compare(paths[a], paths[b])
        except sessiondiff.SessionDiffError as exc:
            return 400, {"error": str(exc)}

    def get_session_events(self, query: dict) -> tuple[int, dict]:
        name = (query.get("name") or [""])[0]
        path = self._session_path(name)
        if path is None:
            return 404, {"error": "no such session"}
        limit = int((query.get("limit") or ["500"])[0])
        events, corrupt = SessionLog.read_tolerant(path)
        payload = {
            "name": name,
            "total": len(events),
            "events": events[-limit:],
            "partial": corrupt > 0,
            "corrupt_lines": corrupt,
        }
        if corrupt:
            payload["note"] = (
                f"{corrupt} line(s) of this recording are unreadable (a torn "
                "write, usually from an interrupted session). Everything "
                "shown is intact; the file has not been modified."
            )
        return 200, payload

    def _session_path(self, name: str):
        """Resolve a session name inside the session directory, or None.

        The comparison is done on resolved paths so a symlink inside the
        directory that points outside it is refused, not just ``..`` names.
        """
        if not isinstance(name, str) or not name:
            return None
        base = Path(self.ws.session_dir).resolve()
        path = (base / name).resolve()
        if path.parent != base or not path.is_file():
            return None
        return path

    def get_session_replay(self, query: dict) -> tuple[int, dict]:
        """Scrubbable snapshots, with derived values and findings redone."""
        name = (query.get("name") or [""])[0]
        path = self._session_path(name)
        if path is None:
            return 404, {"error": "no such session"}
        events, corrupt = SessionLog.read_tolerant(path)
        # Decode with the definition the session was recorded against, not
        # whatever happens to be selected now: replaying a Griso recording
        # while a V85 TT is selected must not silently re-derive channels
        # from the wrong family.
        recorded = ""
        for event in events:
            if event.get("kind") == "session_start":
                recorded = str((event.get("meta") or {}).get("ecu") or "")
                break
        profile = None
        definition = {"recorded": recorded, "used": "", "matched": False}
        if recorded:
            try:
                profile = self.ws.catalog.ecu(recorded)
                definition["used"] = profile.id
                definition["matched"] = True
            except CatalogError:
                profile = None
        if profile is None:
            current = self.ws.selection.profile
            profile = current
            definition["used"] = current.id if current else ""
        payload = replay.frames(events, profile)
        payload["name"] = name
        payload["definition"] = definition
        if recorded and not definition["matched"]:
            payload["definition"]["warning"] = (
                f"this recording names ECU {recorded!r}, which this catalog "
                "does not have; derived values use the current selection if "
                "there is one"
            )
        payload["partial"] = corrupt > 0
        payload["corrupt_lines"] = corrupt
        return 200, payload

    # -- guided procedures ------------------------------------------------

    def get_procedures(self, query: dict) -> tuple[int, dict]:
        with self._state_lock:
            run = self._run.as_dict() if self._run else None
        return 200, {
            "procedures": procedures.available(self.ws.selection.profile),
            "run": run,
            "note": (
                "A procedure only puts together things the catalog already "
                "describes. Observations are live reads, outputs go through "
                "the safety gate, and the verdict is an interpretation."
            ),
        }

    def post_procedure_start(self, body: dict) -> tuple[int, dict]:
        key = body.get("key", "")
        if not isinstance(key, str):
            return 400, {"error": "'key' must be a string"}
        procedure = procedures.PROCEDURES_BY_KEY.get(key)
        if procedure is None:
            return 400, {"error": f"unknown procedure {key!r}"}
        service = self.ws.require_service()
        missing = procedure.missing_for(service.profile)
        if missing:
            return 400, {"error": "this ECU family is missing: " + ", ".join(missing)}
        with self._state_lock:
            self._run = procedures.ProcedureRun(procedure, service)
            state = self._run.as_dict()
        service.log.action("procedure_start", {"key": key, "name": procedure.name})
        return 200, {"run": state}

    def post_procedure_advance(self, body: dict) -> tuple[int, dict]:
        # Stepping a guided procedure is a read-modify-write on one object:
        # two overlapping advances (a double click, a keyboard repeat) must
        # not both consume the same step.
        with self._state_lock:
            if self._run is None:
                return 400, {"error": "no procedure is running"}
            try:
                state = self._run.advance(body.get("value"))
            except procedures.ProcedureError as exc:
                return 400, {"error": str(exc)}
        if state["status"] in ("done", "blocked"):
            self.ws.require_service().log.action(
                "procedure_end",
                {"key": state["procedure"], "status": state["status"],
                 "verdict": state["verdict"]},
            )
        return 200, {"run": state}

    def post_procedure_abort(self, body: dict) -> tuple[int, dict]:
        with self._state_lock:
            if self._run is None:
                return 400, {"error": "no procedure is running"}
            state = self._run.abort()
        return 200, {"run": state}

    def get_report(self, query: dict) -> tuple[int, dict]:
        report = self.ws.build_report()
        unit = (query.get("temp_unit") or ["C"])[0]
        return 200, {
            "report": report,
            "temp_unit": "F" if unit.upper().startswith("F") else "C",
            "text": self.ws.report_text(report, temp_unit=unit),
        }

    # -- memory and programming ------------------------------------------
    def _programming(self) -> ProgrammingService:
        service = self.ws.require_service()
        with self._state_lock:
            if self._prog is None or self._prog.diag is not service:
                self._prog = ProgrammingService(service)
            return self._prog

    def get_memory(self, query: dict) -> tuple[int, dict]:
        prog = self._programming()
        return 200, {
            "base_map": prog.base_map_status(
                (query.get("region") or ["flash"])[0]
            ),
            "capabilities": prog.capabilities(),
            "job": self.jobs.status(),
            "checkpoints": {
                name: prog.pending_checkpoint(name)
                for name in prog.regions()
            },
            "acknowledgement": self.ws.gate.PROGRAMMING_ACKNOWLEDGEMENT,
            "programming_enabled": self.ws.gate.allow_programming,
            "unverified_keys_accepted": self.ws.gate.allow_unverified_keys,
            "unverified_hardware_writes_enabled": self.ws.gate.allow_unverified_hardware_writes,
            "unverified_writer_acknowledgement": self.ws.gate.UNVERIFIED_WRITER_ACKNOWLEDGEMENT,
            "external_backup_acknowledgement": prog.EXTERNAL_BACKUP_ACKNOWLEDGEMENT,
        }

    def get_memory_progress(self, query: dict) -> tuple[int, dict]:
        return 200, self.jobs.status()

    def post_memory_backup(self, body: dict) -> tuple[int, dict]:
        prog = self._programming()
        region = body.get("region", "flash")
        allow_key = bool(body.get("allow_unverified_key"))
        attempt_skipped = bool(body.get("attempt_5am_skipped_blocks"))
        exp_confirm = bool(body.get("experimental_confirmation"))

        def run(report):
            return prog.backup(
                region,
                progress=report,
                allow_unverified_key=allow_key,
                attempt_5am_skipped_blocks=attempt_skipped,
                experimental_confirmation=exp_confirm,
            )

        return 202, self.jobs.start(f"backup:{region}", run)

    def post_memory_attest_backup(self, body: dict) -> tuple[int, dict]:
        prog = self._programming()
        region = body.get("region", "flash")
        if not isinstance(region, str) or not region.strip():
            return 400, {"error": "'region' must be a non-empty string"}
        path = body.get("path")
        if not isinstance(path, str) or not path.strip():
            return 400, {"error": "a 'path' to a verified full backup file is required"}
        ack = body.get("acknowledgement")
        if ack is not None and not isinstance(ack, str):
            return 400, {"error": "'acknowledgement' must be a string"}
        note = body.get("note")
        if note is not None and not isinstance(note, str):
            return 400, {"error": "'note' must be a string"}
        try:
            result = prog.attest_external_backup(
                path,
                region,
                acknowledgement=ack or "",
                save_base_map=bool(body.get("save_base_map", True)),
                note=note or "",
            )
        except (ProgrammingError, FirmwareError, BaseMapError, OSError) as exc:
            return 400, {"error": str(exc)}
        return 200, result

    # -- base maps (the guaranteed restore image) -------------------------
    def get_basemap(self, query: dict) -> tuple[int, dict]:
        prog = self._programming()
        region = (query.get("region") or ["flash"])[0]
        return 200, {
            "base_map": prog.base_map_status(region),
            "restore": prog.restore_plan(region),
            "vault": prog.vault.all_entries(),
            "directory": str(prog.vault.directory),
        }

    def post_basemap_save(self, body: dict) -> tuple[int, dict]:
        """File an image that is already on disk as this ECU's base map."""
        prog = self._programming()
        region = body.get("region", "flash")
        if not isinstance(region, str) or not region.strip():
            return 400, {"error": "'region' must be a non-empty string"}
        raw_path = body.get("path")
        if raw_path is not None and not isinstance(raw_path, str):
            return 400, {"error": "'path' must be a string"}
        path = raw_path or self.ws.gate.state.backup_path
        if not path or not str(path).strip():
            return 400, {
                "error": "a 'path' to a verified image is required (or take a "
                         "verified backup first, which saves one automatically)"
            }
        note = body.get("note")
        if note is not None and not isinstance(note, str):
            return 400, {"error": "'note' must be a string"}
        if not body.get("verified", True):
            return 400, {"error": "only a verified image can be a base map"}
        try:
            result = prog.save_base_map(
                path, region, replace=bool(body.get("replace")),
                note=note or "",
            )
        except BaseMapError as exc:
            return 400, {"error": str(exc)}
        return 200, {"base_map": prog.base_map_status(region), "result": result}

    def post_basemap_restore(self, body: dict) -> tuple[int, dict]:
        """The plan for putting the base map back.

        It deliberately does not flash anything by itself: restoring runs
        through ``/api/memory/write`` like every other write, with the same
        gate, acknowledgement and validation.
        """
        prog = self._programming()
        region = body.get("region", "flash")
        if not isinstance(region, str) or not region.strip():
            return 400, {"error": "'region' must be a non-empty string"}
        plan = prog.restore_plan(region)
        if not plan.get("ready"):
            return 400, {
                "error": plan.get("reason")
                or "no intact base map on file for this ECU",
                "base_map": plan,
            }
        return 200, {"restore": plan}

    def post_memory_read(self, body: dict) -> tuple[int, dict]:
        prog = self._programming()
        region = body.get("region", "flash")
        if not isinstance(region, str) or not region.strip():
            return 400, {"error": "'region' must be a non-empty string"}

        def run(report):
            research = bool(prog.profile.memory.get("research_read_only"))
            image = prog.read_region(region, progress=report,
                                     experimental_confirmation=body.get("confirm_research_read") is True,
                                     attempt_5am_skipped_blocks=body.get("attempt_5am_skipped_blocks") is True,
                                     allow_unverified_key=(prog.profile.id == "5am" and prog.diag.transport.is_physical
                                                           and body.get("confirm_5am_read_key") is True))
            research = research or image.source == "research-read"
            suffix = f"research-read-{secrets.token_hex(6)}" if research else "read"
            path = image.save(prog.image_dir / f"{prog.profile.id}-{region}-{suffix}.bin")
            return {"path": str(path), "describe": image.describe(), "research_only": research}

        return 202, self.jobs.start(f"read:{region}", run)

    def post_memory_validate(self, body: dict) -> tuple[int, dict]:
        prog = self._programming()
        region = body.get("region", "flash")
        if not isinstance(region, str) or not region.strip():
            return 400, {"error": "'region' must be a non-empty string"}
        path = body.get("path")
        if not isinstance(path, str) or not path.strip():
            return 400, {"error": "a 'path' to an image file is required"}
        try:
            image = FirmwareImage.from_file(path)
        except OSError as exc:
            return 400, {"error": str(exc)}
        return 200, prog.validate(image, region)

    def post_memory_write(self, body: dict) -> tuple[int, dict]:
        prog = self._programming()
        region = body.get("region", "flash")
        if not isinstance(region, str) or not region.strip():
            return 400, {"error": "'region' must be a non-empty string"}
        path, token = body.get("path"), body.get("token")
        if not isinstance(path, str) or not path.strip() or not isinstance(token, str) or not token.strip():
            return 400, {"error": "'path' and 'token' are both required"}
        try:
            image = FirmwareImage.from_file(path)
        except OSError as exc:
            return 400, {"error": str(exc)}
        allow_key = bool(body.get("allow_unverified_key"))

        def run(report):
            return prog.write_region(
                image, token, region, progress=report, allow_unverified_key=allow_key
            )

        return 202, self.jobs.start(f"write:{region}", run)

    def post_memory_check_write(self, body: dict) -> tuple[int, dict]:
        region = body.get("region", "flash")
        if not isinstance(region, str) or not region.strip():
            return 400, {"error": "'region' must be a non-empty string"}
        image = None
        path = body.get("path")
        if path is not None and not isinstance(path, str):
            return 400, {"error": "'path' must be a string"}
        if path:
            # With the candidate image the decision includes the
            # hardware-family check, so a cross-family file (an HW1xx image
            # aimed at an HW3xx ECU, say) is refused before the operator
            # ever reaches the confirmation dialog.
            try:
                image = FirmwareImage.from_file(path)
            except OSError as exc:
                return 400, {"error": str(exc)}
        decision = self._programming().check_write(region, image=image)
        return 200, decision.as_dict()

    # -- maps (TunerPro XDF) -----------------------------------------------
    def get_map_library(self, query: dict) -> tuple[int, dict]:
        """Table-level index of the bundled definitions, for the library finder.

        Reading this never parses an image and never selects a file, so it is
        safe to call before a motorcycle is connected: it is the table of
        contents of the XDF library, not a calibration.
        """
        return 200, library_payload()

    def get_maps(self, query: dict) -> tuple[int, dict]:
        xdfs = available_xdfs()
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
        catalogue = available_xdfs()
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
            path = status.get("path")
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
            providers, provider_errors = load_checksum_providers()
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
                tables[0], body.get("rows"),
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
            record = validate_physical_manifest(body.get("manifest"))
        except (PhysicalValidationError, KeyError, TypeError, ValueError) as exc:
            return 400, {"error": str(exc)}
        return 200, {"valid": True, "record": record}

    def get_recommendation_packages(self, query: dict) -> tuple[int, dict]:
        packages, errors = load_recommendation_packages()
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
            package = validate_recommendation_package(body.get("package"))
        except (RecommendationPackageError, KeyError, TypeError, ValueError) as exc:
            return 400, {"error": str(exc)}
        return 200, {"valid": True, "package": package}

    def get_checksum_providers(self, query: dict) -> tuple[int, dict]:
        providers, errors = load_checksum_providers()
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
            return checksum_provider_by_id(provider_id)
        except ChecksumUnavailable as exc:
            raise TuningError(str(exc)) from exc

    @staticmethod
    def _package_change_identity(change: dict) -> tuple:
        if not isinstance(change, dict):
            raise TuningError("recommendation package change is not an object")
        kind = str(change.get("kind") or "").lower()
        item_id = str(change.get("id") or change.get("item_id") or "")
        if kind == "table":
            return kind, item_id, int(change.get("row")), int(change.get("col"))
        if kind == "axis":
            return kind, item_id, str(change.get("axis") or "").lower(), int(change.get("index"))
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
        packages, errors = load_recommendation_packages()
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
                    actual_raw = float(raw_value)
                    actual_value = float(actual.get("value"))
                except (TypeError, ValueError) as exc:
                    raise TuningError(
                        f"recommendation package change {identity!r} is malformed"
                    ) from exc
                if (not math.isfinite(actual_raw) or not math.isfinite(actual_value)
                        or not math.isclose(actual_raw, float(expected["expected_raw"]), rel_tol=1e-12, abs_tol=1e-12)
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
            candidate, changes = xdf.apply_changes(source, body.get("changes"), address_base=base)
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
            candidate, changes = xdf.apply_changes(source, body.get("changes"), address_base=self._address_base(body))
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
                candidate = bytearray(candidate)
                candidate[checksum["checksum_offset"]] = checksum["after"]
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
                with os.fdopen(descriptor, "w", encoding="utf-8") as f:
                    json.dump(manifest, f, indent=2)
                    f.write("\n")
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
                source, xdf, body.get("changes"),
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
            result = build_tune(
                source,
                xdf,
                body.get("changes"),
                recommendation=body.get("recommendation"),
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
            result = self._tune.set_edits(session, body.get("changes"))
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
            rows = body.get("rows")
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
                recommendation=body.get("recommendation"),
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
            result = definition_authoring.build_definition(body.get("definition"))
        except definition_authoring.DefinitionError as exc:
            return 400, {"error": str(exc)}
        return 201, result

    def post_programming_enable(self, body: dict) -> tuple[int, dict]:
        ack = body.get("acknowledgement")
        if ack is not None and not isinstance(ack, str):
            return 400, {"error": "'acknowledgement' must be a string"}
        self.ws.gate.enable_programming(ack or "")
        if body.get("allow_unverified_keys"):
            self.ws.gate.accept_unverified_key_risk(True)
        if body.get("allow_unverified_hardware_writes"):
            unverified_ack = body.get("unverified_writer_acknowledgement")
            if unverified_ack is not None and not isinstance(unverified_ack, str):
                return 400, {"error": "'unverified_writer_acknowledgement' must be a string"}
            self.ws.gate.enable_unverified_hardware_writes(unverified_ack or "")
        return 200, {
            "programming_enabled": True,
            "unverified_keys_accepted": self.ws.gate.allow_unverified_keys,
            "unverified_hardware_writes_enabled": self.ws.gate.allow_unverified_hardware_writes,
        }

    def post_programming_disable(self, body: dict) -> tuple[int, dict]:
        self.ws.gate.disable_programming()
        return 200, {
            "programming_enabled": False,
            "unverified_hardware_writes_enabled": self.ws.gate.allow_unverified_hardware_writes,
        }

    def post_programming_unlock_writer(self, body: dict) -> tuple[int, dict]:
        ack = body.get("acknowledgement")
        if ack is not None and not isinstance(ack, str):
            return 400, {"error": "'acknowledgement' must be a string"}
        if body.get("basis") == "documented-source":
            with self.ws._lock:
                service = self._programming()
                authorization = service.authorize_source_writer(
                    ack or "", body.get("region", "flash"),
                )
                if body.get("allow_unverified_keys"):
                    self.ws.gate.accept_unverified_key_risk(True)
                return 200, {"source_write_authorization": authorization,
                             "unverified_hardware_writes_enabled": self.ws.gate.allow_unverified_hardware_writes,
                             "unverified_keys_accepted": self.ws.gate.allow_unverified_keys}
        if body.get("basis") not in (None, "unverified"):
            return 400, {"error": "Unknown writer authorization basis"}
        self.ws.gate.enable_unverified_hardware_writes(ack or "")
        if body.get("allow_unverified_keys"):
            self.ws.gate.accept_unverified_key_risk(True)
        return 200, {
            "unverified_hardware_writes_enabled": True,
            "unverified_keys_accepted": self.ws.gate.allow_unverified_keys,
        }

    def post_programming_lock_writer(self, body: dict) -> tuple[int, dict]:
        self.ws.gate.disable_unverified_hardware_writes()
        return 200, {
            "unverified_hardware_writes_enabled": False,
        }

    def get_security(self, query: dict) -> tuple[int, dict]:
        load_plugins()
        return 200, {
            "providers": describe_all(),
            "plugin_dir": str(__import__("guzzionboard.security",
                                         fromlist=["PLUGIN_DIR"]).PLUGIN_DIR),
            "unverified_keys_accepted": self.ws.gate.allow_unverified_keys,
        }

    def post_security_unverified(self, body: dict) -> tuple[int, dict]:
        """The operator's explicit, audited, session-scoped acceptance of key
        providers that are not bench-verified on Guzzi-fitted hardware. This
        is what unblocks 5AM flash reads/writes over HTTP: the refusal message
        from the provider registry points here."""
        accept = bool(body.get("accept"))
        self.ws.gate.accept_unverified_key_risk(accept)
        return 200, {
            "allow_unverified_keys": accept,
            "note": (
                "Session-scoped. The shipped key algorithm matches the "
                "published pairs from the reference tool it was transcribed "
                "from, but it is not bench-verified on a Guzzi-fitted ECU. "
                "Repeated wrong keys can lock the security gate."
            ),
        }


    # -- protocol updates and field confirmations --------------------------
    #: The catalog is data, so a confirmed capability is a data update. A
    #: promotion only ever arrives as a *signed* pack from a key pinned in
    #: advance, is checked against the exact catalog revision it was reviewed
    #: on, and can only grant read-level operations. Everything about that is
    #: visible here rather than implied.
    def get_protocol_updates(self, query: dict) -> tuple[int, dict]:
        status = protocol_updates_mod.status()
        profile = self.ws.selection.profile
        selection = None
        if profile is not None:
            selection = {
                "ecu": profile.id,
                "family": profile.family,
                "confidence": profile.confidence,
                "capabilities": list(profile.capabilities),
                "effective_capabilities": [
                    c for c in profile.capabilities if profile.supports(c)
                ],
                "physical_supported": bool(
                    profile.session.get("physical_supported")
                ),
                "field_confirmation": dict(profile.field_confirmation or {}),
            }
        active = self.ws.log
        session = None
        if active is not None and active.enabled:
            session = {
                "path": str(active.path),
                "hardware": self.ws.selection.transport_kind
                not in confirmations_mod.SIM_TRANSPORTS,
                "counts": active.counts,
            }
        from .read_sharing import status as read_sharing_status
        return 200, {
            "status": status,
            "sharing": read_sharing_status(),
            "automatic": self.auto_protocol_updates.status() if self.auto_protocol_updates else {
                "state": "not_running", "detail": "Automatic checks are not running in this server instance."},
            "selection": selection,
            "session": session,
            "confirmations": confirmations_mod.list_confirmations(),
            "confirmation_dir": str(confirmations_mod.DEFAULT_DIR),
            "install_marker": confirmations_mod.install_marker(
                confirmations_mod.install_id()
            ),
            "submission": {
                "url": confirmations_mod.SUBMIT_URL,
                "template": confirmations_mod.SUBMIT_TEMPLATE,
            },
            "claimable": list(confirmations_mod.BASE_CLAIMS),
            "not_claimable": list(confirmations_mod.NOT_CLAIMABLE),
            "note": (
                "Confirmation bundles stay local unless manually submitted or "
                "automated read sharing is explicitly configured. Published signed "
                "read-level packs are checked when a trusted key is available."
            ),
        }

    def post_protocol_updates_check(self, body: dict) -> tuple[int, dict]:
        """Fetch a pack and describe exactly what applying it would change.

        Fetching is the only step here that touches the network, so it only
        happens when the operator asks for it.
        """
        raw_url = body.get("url")
        if raw_url is not None and not isinstance(raw_url, str):
            return 400, {"error": "'url' must be a string"}
        url = (raw_url or "").strip() or None
        fetch_url = url or os.environ.get("GOB_PROTOCOL_UPDATE_URL") or protocol_updates_mod.DEFAULT_PACK_URL
        envelope = protocol_updates_mod.fetch_pack(url)
        preview = protocol_updates_mod.check_envelope(envelope)
        return 200, {
            "ok": True,
            "url": fetch_url,
            "preview": preview,
            "envelope": envelope,
            "note": (
                "Nothing is applied yet. Applying requires the digest above, "
                "so a stale preview cannot be used for a different pack."
            ),
        }

    def post_protocol_updates_apply(self, body: dict) -> tuple[int, dict]:
        """Apply the exact bytes the caller previewed.

        The envelope comes back with the check response, so the UI hands back
        what it showed the operator rather than fetching whatever is at the URL
        now. A URL is only fetched when the caller explicitly names one, and
        even then the digest has to match it.
        """
        expected = str(body.get("expected_sha256") or "")
        envelope = body.get("envelope")
        if not isinstance(envelope, dict):
            raw_url = body.get("url")
            if raw_url is not None and not isinstance(raw_url, str):
                return 400, {"error": "'url' must be a string"}
            url = (raw_url or "").strip()
            if not url:
                raise ValueError(
                    "apply what you previewed: pass the 'envelope' from the "
                    "check response (or an explicit 'url'). Nothing is fetched "
                    "behind your back to satisfy an apply."
                )
            envelope = protocol_updates_mod.fetch_pack(url)
        from .auto_protocol_updates import UPDATE_LOCK
        with UPDATE_LOCK:
            result = protocol_updates_mod.apply_pack(envelope, expected_sha256=expected)
            result["catalog"] = self.ws.reload_catalog()
        return 200, result

    def post_protocol_updates_revert(self, body: dict) -> tuple[int, dict]:
        from .auto_protocol_updates import UPDATE_LOCK
        with UPDATE_LOCK:
            result = protocol_updates_mod.revert()
            result["catalog"] = self.ws.reload_catalog()
        return 200, result

    def post_protocol_updates_pin_key(self, body: dict) -> tuple[int, dict]:
        from .auto_protocol_updates import UPDATE_LOCK
        with UPDATE_LOCK:
            result = protocol_updates_mod.pin_key(
                str(body.get("key_id") or ""), str(body.get("public_key") or "")
            )
            result["catalog"] = self.ws.reload_catalog()
        return 200, result

    def post_protocol_updates_unpin_key(self, body: dict) -> tuple[int, dict]:
        from .auto_protocol_updates import UPDATE_LOCK
        with UPDATE_LOCK:
            result = protocol_updates_mod.unpin_key(str(body.get("key_id") or ""))
            result["catalog"] = self.ws.reload_catalog()
        return 200, result

    def _session_capture(self) -> bytes:
        """The frozen bytes of the current session log.

        A live session keeps appending, so the capture is cut back to the last
        complete line: a bundle never claims a half-written event.
        """
        log = self.ws.log
        if log is None or not log.enabled:
            return b""
        path = log.path
        if not path.is_file():
            return b""
        data = path.read_bytes()
        if data and not data.endswith(b"\n"):
            cut = data.rfind(b"\n")
            data = data[: cut + 1] if cut >= 0 else b""
        return data

    def post_confirmations_build(self, body: dict) -> tuple[int, dict]:
        """Freeze this session into a bundle the operator can submit."""
        profile = self.ws.selection.profile
        if profile is None:
            raise ValueError("select a motorcycle before building a confirmation")
        transport = self.ws.selection.transport_kind
        if transport in confirmations_mod.SIM_TRANSPORTS:
            raise ValueError(
                "this session runs against the simulator, which cannot confirm "
                "anything about hardware. Connect to the real ECU first."
            )
        capture = self._session_capture()
        if not capture:
            raise ValueError(
                "there is no recorded session to freeze yet; connect, reproduce "
                "the behaviour you are confirming, then build the bundle"
            )
        bundle = confirmations_mod.build_confirmation(
            profile=profile,
            capture=capture,
            transport=transport,
            mode=self.ws.gate.mode.value,
            device_kind=("serial" if transport == "kline" else "can"),
            operator_note=str(body.get("note") or ""),
            disputes=[str(d) for d in (body.get("disputes") or [])],
            include_fitment=bool(body.get("include_fitment")),
        )
        stored = confirmations_mod.save_confirmation(bundle, capture)
        if self.ws.log is not None:
            self.ws.log.action(
                "confirmation",
                {
                    "id": bundle["id"],
                    "claims": sorted(bundle["claims"]),
                    "capture_sha256": bundle["session"]["capture_sha256"],
                    "note": "frozen for submission; not uploaded by the app",
                },
            )
        return 200, {
            "bundle": bundle,
            "stored": stored,
            "submission": confirmations_mod.submission(bundle),
            "note": (
                "Two files are now on this machine: the bundle and its frozen "
                "capture. Attach both to the issue the link opens - nothing is "
                "uploaded by GuzziOnBoard."
            ),
        }

    def post_confirmations_verify(self, body: dict) -> tuple[int, dict]:
        """Recompute a bundle's claims from the capture it names."""
        path = str(body.get("bundle_path") or "").strip()
        if not path:
            latest = confirmations_mod.list_confirmations()
            if not latest:
                raise ValueError("no confirmation bundles are stored on this machine")
            path = latest[0]["path"]
        bundle = confirmations_mod.load_bundle(path)
        directory = Path(path).expanduser().parent
        if body.get("capture_path"):
            capture = Path(str(body["capture_path"])).expanduser().read_bytes()
        else:
            capture = confirmations_mod.capture_for(bundle, directory)
        return 200, {
            "ok": True,
            "bundle_path": path,
            "report": confirmations_mod.verify_confirmation(bundle, capture),
        }

    def post_confirmations_validate(self, body: dict) -> tuple[int, dict]:
        bundle = body.get("bundle")
        if not isinstance(bundle, dict):
            raise ValueError("a 'bundle' object is required")
        return 200, {"ok": True, "bundle": confirmations_mod.validate_bundle(bundle)}

    # -- adapter and tools ------------------------------------------------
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
                    read = buell_epr.load_read(body.get("path"), body.get("ecm_id") or None)
                    saved = buell_archive.publish(read, note=body.get("note") or "")
                    return 200, buell_archive.describe(buell_archive.restore(saved),
                                                       saved_path=saved)
                return 200, buell_archive.describe(buell_archive.restore(body.get("path")))
            except (OSError, ValueError) as exc:
                return 400, {"error": str(exc)}
        if body.get("action") == "import":
            # Offline file import: no port, no confirmation, no ECU contact.
            try:
                read = buell_epr.load_read(body.get("path"), body.get("ecm_id") or None)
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
                    plan = harley_memory.prepare_from_read(stored[1], body.get("edited_path"))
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

    def post_tools_ecu_tune(self, body: dict) -> tuple[int, dict]:
        """Offline calibration inspection only; never opens an ECU transport."""
        from .ecu_tune import inspect_ecu_tune

        if set(body) - {"path", "component_id"}:
            return 400, {"error": "Unknown calibration inspection fields"}
        try:
            return 200, inspect_ecu_tune(body.get("path"), body.get("component_id"))
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_triumph_hex(self, body: dict) -> tuple[int, dict]:
        """Offline Triumph Keihin TuneECU .hex inspection, verify, preview, build, or XDF export."""
        from . import triumph_keihin_tune as tkt

        action = body.get("action") or "inspect"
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
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown triumph-hex action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, tkt.inspect_triumph_hex(body.get("path"), body.get("table"))
            if action == "verify":
                return 200, tkt.verify_triumph_hex(body.get("path"))
            if action == "preview":
                meta, _ = tkt.preview_triumph_hex_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_source_derived_scalars=bool(
                        body.get("allow_source_derived_scalars", False)
                    ),
                )
                return 200, meta
            if action == "build":
                return 200, tkt.export_triumph_hex_build(
                    body.get("path"),
                    body.get("edits"),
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
            return 200, tkt.export_triumph_xdf(body.get("path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_m3c_tpi(self, body: dict) -> tuple[int, dict]:
        """Offline Continental M3C (250/300 TPI) inspect, verify, preview, build, or XDF export."""
        from . import m3c_tpi_tune as mt

        action = body.get("action") or "inspect"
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
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown m3c-tpi action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, mt.inspect_m3c_tpi(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, mt.verify_m3c_tpi(body.get("path"))
            limit_range = body.get("limit_range", "standard")
            if not isinstance(limit_range, str):
                raise ValueError("limit_range must be 'standard' or 'expert'")
            if action == "preview":
                meta, _ = mt.preview_m3c_tpi_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    limit_range=limit_range,
                )
                return 200, meta
            if action == "build":
                return 200, mt.export_m3c_tpi_build(
                    body.get("path"),
                    body.get("edits"),
                    expected_source_sha256=body.get("expected_source_sha256", ""),
                    expected_output_sha256=body.get("expected_output_sha256", ""),
                    confirm=body.get("confirm", ""),
                    limit_range=limit_range,
                )
            title = body.get("title")
            if title is not None and not isinstance(title, str):
                raise ValueError("title must be a string or null")
            return 200, mt.export_m3c_tpi_xdf(body.get("path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_suzuki_denso(self, body: dict) -> tuple[int, dict]:
        """Offline Suzuki 1 MiB Denso M32R inspect, verify, preview, build, or export-xdf."""
        from . import suzuki_denso_tune as sdt

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title", "all_maps"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown suzuki-denso action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, sdt.inspect_suzuki_denso(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, sdt.verify_suzuki_denso(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = sdt.preview_suzuki_denso_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, sdt.export_suzuki_denso_build(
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
            all_maps = body.get("all_maps", False)
            if not isinstance(all_maps, bool):
                raise ValueError("all_maps must be a boolean")
            return 200, sdt.export_suzuki_denso_xdf(
                body.get("path"), title=title, all_maps=all_maps
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_suzuki_denso_sh(self, body: dict) -> tuple[int, dict]:
        """Offline Suzuki 256 KiB Denso SH inspect, verify, preview, build, or export-xdf."""
        from . import suzuki_denso_sh_tune as sdst

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title", "all_maps"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown suzuki-denso-sh action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, sdst.inspect_suzuki_denso_sh(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, sdst.verify_suzuki_denso_sh(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = sdst.preview_suzuki_denso_sh_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, sdst.export_suzuki_denso_sh_build(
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
            all_maps = body.get("all_maps", False)
            if not isinstance(all_maps, bool):
                raise ValueError("all_maps must be a boolean")
            return 200, sdst.export_suzuki_denso_sh_xdf(
                body.get("path"), title=title, all_maps=all_maps
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_suzuki_denso_rh850(self, body: dict) -> tuple[int, dict]:
        """Offline Suzuki 2 MiB Denso RH850 inspect, verify, preview, build, or export-xdf."""
        from . import suzuki_denso_rh850_tune as sdrt

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title", "all_maps"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown suzuki-denso-rh850 action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, sdrt.inspect_suzuki_denso_rh850(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, sdrt.verify_suzuki_denso_rh850(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = sdrt.preview_suzuki_denso_rh850_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, sdrt.export_suzuki_denso_rh850_build(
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
            all_maps = body.get("all_maps", False)
            if not isinstance(all_maps, bool):
                raise ValueError("all_maps must be a boolean")
            return 200, sdrt.export_suzuki_denso_rh850_xdf(
                body.get("path"), title=title, all_maps=all_maps
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_yamaha_denso_rh850(self, body: dict) -> tuple[int, dict]:
        """Offline Yamaha 1 MiB Denso RH850 inspect, verify, preview, build, or export-xdf."""
        from . import yamaha_denso_rh850_tune as ydrt

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title", "all_maps"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown yamaha-denso-rh850 action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, ydrt.inspect_yamaha_denso_rh850(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, ydrt.verify_yamaha_denso_rh850(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = ydrt.preview_yamaha_denso_rh850_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, ydrt.export_yamaha_denso_rh850_build(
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
            all_maps = body.get("all_maps", False)
            if not isinstance(all_maps, bool):
                raise ValueError("all_maps must be a boolean")
            return 200, ydrt.export_yamaha_denso_rh850_xdf(
                body.get("path"), title=title, all_maps=all_maps
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_honda_shindengen(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Shindengen V850/RH850 inspect, verify, preview, build, or export-xdf."""
        from . import honda_shindengen_tune as hst

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title", "all_maps"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown honda-shindengen action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, hst.inspect_honda_shindengen(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, hst.verify_honda_shindengen(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = hst.preview_honda_shindengen_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, hst.export_honda_shindengen_build(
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
            all_maps = body.get("all_maps", False)
            if not isinstance(all_maps, bool):
                raise ValueError("all_maps must be a boolean")
            return 200, hst.export_honda_shindengen_xdf(
                body.get("path"), title=title, all_maps=all_maps
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_honda_keihin_k64(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CBR250RR MC51 (K64) 1 MiB .bin workflow."""
        from . import honda_keihin_k64_tune as hk64t

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown honda-keihin-k64 action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, hk64t.inspect_honda_keihin_k64(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, hk64t.verify_honda_keihin_k64(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = hk64t.preview_honda_keihin_k64_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, hk64t.export_honda_keihin_k64_build(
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
            return 200, hk64t.export_honda_keihin_k64_xdf(body.get("path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_honda_keihin_mkf(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CBR1000RR SC77 (MKF) 1 MiB .bin workflow."""
        from . import honda_keihin_mkf_tune as hmkft

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown honda-keihin-mkf action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, hmkft.inspect_honda_keihin_mkf(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, hmkft.verify_honda_keihin_mkf(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = hmkft.preview_honda_keihin_mkf_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, hmkft.export_honda_keihin_mkf_build(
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
            return 200, hmkft.export_honda_keihin_mkf_xdf(body.get("path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_honda_keihin_mge(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin VFR1200F SC63 (MGE) 1 MiB .bin workflow."""
        from . import honda_keihin_mge_tune as hmget

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown honda-keihin-mge action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, hmget.inspect_honda_keihin_mge(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, hmget.verify_honda_keihin_mge(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = hmget.preview_honda_keihin_mge_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, hmget.export_honda_keihin_mge_build(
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
            return 200, hmget.export_honda_keihin_mge_xdf(body.get("path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_honda_keihin_sc59(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CBR1000RR SC59 (MFL/MGP) 256 KiB .bin workflow."""
        from . import honda_keihin_sc59_tune as hsc59t

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown honda-keihin-sc59 action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, hsc59t.inspect_honda_keihin_sc59(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, hsc59t.verify_honda_keihin_sc59(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = hsc59t.preview_honda_keihin_sc59_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, hsc59t.export_honda_keihin_sc59_build(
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
            return 200, hsc59t.export_honda_keihin_sc59_xdf(body.get("path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_honda_keihin_sc57(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CBR1000RR SC57 (MEL) 256 KiB .bin workflow."""
        from . import honda_keihin_sc57_tune as hsc57t

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown honda-keihin-sc57 action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, hsc57t.inspect_honda_keihin_sc57(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, hsc57t.verify_honda_keihin_sc57(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = hsc57t.preview_honda_keihin_sc57_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, hsc57t.export_honda_keihin_sc57_build(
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
            return 200, hsc57t.export_honda_keihin_sc57_xdf(body.get("path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_honda_keihin_cbr600rr(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CBR600RR (PC37/PC40) 256 KiB .bin workflow."""
        from . import honda_keihin_cbr600rr_tune as hcbr600t

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown honda-keihin-cbr600rr action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, hcbr600t.inspect_honda_keihin_cbr600rr(
                    body.get("path"), body.get("map")
                )
            if action == "verify":
                return 200, hcbr600t.verify_honda_keihin_cbr600rr(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = hcbr600t.preview_honda_keihin_cbr600rr_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, hcbr600t.export_honda_keihin_cbr600rr_build(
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
            return 200, hcbr600t.export_honda_keihin_cbr600rr_xdf(body.get("path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_honda_keihin_cb650(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CB650/CBR650 (MJE/MKN) 256/512 KiB .bin workflow."""
        from . import honda_keihin_cb650_tune as hcb650t

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown honda-keihin-cb650 action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, hcb650t.inspect_honda_keihin_cb650(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, hcb650t.verify_honda_keihin_cb650(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = hcb650t.preview_honda_keihin_cb650_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, hcb650t.export_honda_keihin_cb650_build(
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
            return 200, hcb650t.export_honda_keihin_cb650_xdf(body.get("path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_honda_keihin_cb500(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CB500/CBR500 (MGZ/MJW) 256 KiB .bin workflow."""
        from . import honda_keihin_cb500_tune as hcb500t

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown honda-keihin-cb500 action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, hcb500t.inspect_honda_keihin_cb500(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, hcb500t.verify_honda_keihin_cb500(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = hcb500t.preview_honda_keihin_cb500_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, hcb500t.export_honda_keihin_cb500_build(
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
            return 200, hcb500t.export_honda_keihin_cb500_xdf(body.get("path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_honda_keihin_mfn(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CB1000R SC60 (MFN) 256 KiB .bin workflow."""
        from . import honda_keihin_mfn_tune as hmfnt

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown honda-keihin-mfn action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, hmfnt.inspect_honda_keihin_mfn(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, hmfnt.verify_honda_keihin_mfn(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = hmfnt.preview_honda_keihin_mfn_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, hmfnt.export_honda_keihin_mfn_build(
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
            return 200, hmfnt.export_honda_keihin_mfn_xdf(body.get("path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_honda_keihin_mgm(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CB600F/CBR600F PC41 (MGM) 256 KiB .bin workflow."""
        from . import honda_keihin_mgm_tune as hmgmt

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown honda-keihin-mgm action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, hmgmt.inspect_honda_keihin_mgm(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, hmgmt.verify_honda_keihin_mgm(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = hmgmt.preview_honda_keihin_mgm_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, hmgmt.export_honda_keihin_mgm_build(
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
            return 200, hmgmt.export_honda_keihin_mgm_xdf(body.get("path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_honda_keihin_mgj(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CBF1000F SC64 (MGJ) 256 KiB .bin workflow."""
        from . import honda_keihin_mgj_tune as hmgjt

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown honda-keihin-mgj action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, hmgjt.inspect_honda_keihin_mgj(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, hmgjt.verify_honda_keihin_mgj(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = hmgjt.preview_honda_keihin_mgj_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, hmgjt.export_honda_keihin_mgj_build(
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
            return 200, hmgjt.export_honda_keihin_mgj_xdf(body.get("path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_honda_keihin_men(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin CRF450R PE05 (MEN) 256 KiB half-populated .bin workflow."""
        from . import honda_keihin_men_tune as hment

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown honda-keihin-men action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, hment.inspect_honda_keihin_men(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, hment.verify_honda_keihin_men(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = hment.preview_honda_keihin_men_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, hment.export_honda_keihin_men_build(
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
            return 200, hment.export_honda_keihin_men_xdf(body.get("path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_honda_keihin_mkh(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin X-ADV 750 RC95 (MKH) 512 KiB .bin workflow."""
        from . import honda_keihin_mkh_tune as hmkht

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown honda-keihin-mkh action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, hmkht.inspect_honda_keihin_mkh(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, hmkht.verify_honda_keihin_mkh(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = hmkht.preview_honda_keihin_mkh_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, hmkht.export_honda_keihin_mkh_build(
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
            return 200, hmkht.export_honda_keihin_mkh_xdf(body.get("path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def _post_tools_honda_keihin_family(self, fam: str, body: dict) -> tuple[int, dict]:
        import importlib

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown honda-keihin-{fam} action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        tune = importlib.import_module(f".honda_keihin_{fam}_tune", __package__)
        try:
            if action == "inspect":
                return 200, getattr(tune, f"inspect_honda_keihin_{fam}")(
                    body.get("path"), body.get("map")
                )
            if action == "verify":
                return 200, getattr(tune, f"verify_honda_keihin_{fam}")(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = getattr(tune, f"preview_honda_keihin_{fam}_build")(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, getattr(tune, f"export_honda_keihin_{fam}_build")(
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
            return 200, getattr(tune, f"export_honda_keihin_{fam}_xdf")(
                body.get("path"), title=title
            )
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_honda_keihin_mjm(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin VFR800F RC79 (MJM) 512 KiB .bin workflow."""
        return self._post_tools_honda_keihin_family("mjm", body)

    def post_tools_honda_keihin_k61(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin BeAT POP eSP (K61) 256 KiB .bin workflow."""
        return self._post_tools_honda_keihin_family("k61", body)

    def post_tools_honda_keihin_h8c(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin small-bike H8/300H (56 KiB, 6 IDs) .bin workflow."""
        return self._post_tools_honda_keihin_family("h8c", body)

    def post_tools_honda_keihin_m16c(self, body: dict) -> tuple[int, dict]:
        """Offline Honda Keihin small-bike M16C/R8C (48/64/96 KiB, 22 IDs) .bin workflow."""
        return self._post_tools_honda_keihin_family("m16c", body)

    def post_tools_harley_delphi(self, body: dict) -> tuple[int, dict]:
        """Offline Harley-Davidson Delphi CAN/J1850 & Centurion .ori workflow."""
        from . import harley_delphi_tune as hdt

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown harley-delphi action {action!r}; "
                    "expected inspect, verify, preview, build, extract-raw, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, hdt.inspect_harley_delphi(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, hdt.verify_harley_delphi(body.get("path"))
            if action == "extract-raw":
                return 200, hdt.extract_harley_delphi_raw(
                    body.get("path"), confirm=body.get("confirm", "")
                )
            if action in ("preview", "build"):
                allow_repair = body.get("allow_checksum_repair", False)
                if not isinstance(allow_repair, bool):
                    raise ValueError("allow_checksum_repair must be a boolean")
                if action == "preview":
                    meta, _ = hdt.preview_harley_delphi_build(
                        body.get("path"),
                        body.get("edits", []),
                        expected_source_sha256=body.get("expected_source_sha256"),
                        allow_checksum_repair=allow_repair,
                    )
                    return 200, meta
                return 200, hdt.export_harley_delphi_build(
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
            return 200, hdt.export_harley_delphi_xdf(body.get("path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_ktm_hex(self, body: dict) -> tuple[int, dict]:
        """Offline KTM Keihin TuneECU .hex inspect, verify, preview, build, or export-xdf."""
        from . import ktm_keihin_tune as kkt

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown ktm-hex action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, kkt.inspect_ktm_hex(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, kkt.verify_ktm_hex(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = kkt.preview_ktm_hex_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, kkt.export_ktm_hex_build(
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
            return 200, kkt.export_ktm_xdf(body.get("path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_sagem_hex(self, body: dict) -> tuple[int, dict]:
        """Offline Sagem MC1000/MC2000 TuneECU .hex inspect, verify, preview, build, or export-xdf."""
        from . import sagem_tuneecu_tune as stt

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown sagem-hex action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, stt.inspect_sagem_hex(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, stt.verify_sagem_hex(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = stt.preview_sagem_hex_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, stt.export_sagem_hex_build(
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
            return 200, stt.export_sagem_xdf(body.get("path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_delphi_mt05(self, body: dict) -> tuple[int, dict]:
        """Offline Delphi MT05.2 256 KiB .bin inspect, verify, preview, build, or export-xdf."""
        from . import delphi_mt05_tune as dmt

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
            "export-xdf": {"action", "path", "title"},
        }
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown delphi-mt05 action {action!r}; "
                    "expected inspect, verify, preview, build, or export-xdf"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, dmt.inspect_delphi_mt05(body.get("path"), body.get("map"))
            if action == "verify":
                return 200, dmt.verify_delphi_mt05(body.get("path"))
            allow_repair = body.get("allow_checksum_repair", False)
            if not isinstance(allow_repair, bool):
                raise ValueError("allow_checksum_repair must be a boolean")
            if action == "preview":
                meta, _ = dmt.preview_delphi_mt05_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                return 200, dmt.export_delphi_mt05_build(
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
            return 200, dmt.export_delphi_mt05_xdf(body.get("path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

    def post_tools_aracer_amx(self, body: dict) -> tuple[int, dict]:
        """Offline aRacer RC X-series .amx/.asx inspect, verify, diff, preview, or build."""
        from . import aracer_amx_tune as amxt

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown aracer-amx action {action!r}; "
                    "expected inspect, verify, diff, preview, or build"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
        try:
            if action == "inspect":
                return 200, amxt.inspect_aracer_amx(
                    body.get("path"),
                    table=body.get("table"),
                    control_file=body.get("control_file"),
                    scale_data=body.get("scale_data"),
                    key1=body.get("key1"),
                    key2=body.get("key2"),
                )
            if action == "verify":
                return 200, amxt.verify_aracer_amx(
                    body.get("path"),
                    control_file=body.get("control_file"),
                    scale_data=body.get("scale_data"),
                    key1=body.get("key1"),
                    key2=body.get("key2"),
                )
            if action == "diff":
                return 200, amxt.diff_aracer_amx(
                    body.get("path_a"),
                    body.get("path_b"),
                    control_file=body.get("control_file"),
                    key1=body.get("key1"),
                    key2=body.get("key2"),
                )
            if action == "preview":
                meta, _ = amxt.preview_aracer_amx_build(
                    body.get("path"),
                    body.get("edits", []),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    control_file=body.get("control_file"),
                    key1=body.get("key1"),
                    key2=body.get("key2"),
                    last_save_time=body.get("last_save_time"),
                )
                return 200, meta
            return 200, amxt.export_aracer_amx_build(
                body.get("path"),
                body.get("edits"),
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

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown fardriver-heb action {action!r}; "
                    "expected inspect, verify, diff, preview, or build"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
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

        if not isinstance(body, dict):
            return 400, {"error": "JSON object body required"}
        action = body.get("action")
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
        allowed = allowed_by_action.get(action) if isinstance(action, str) else None
        if allowed is None:
            return 400, {
                "error": (
                    f"Unknown votol-ini action {action!r}; "
                    "expected inspect, verify, diff, preview, or build"
                )
            }
        extra = set(body) - allowed
        if extra:
            return 400, {"error": f"Unknown fields for {action}: {sorted(extra)}"}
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
                return 200, wtt.inspect_walbro_hex(body.get("path"), map_name=body.get("map"))
            if action == "verify":
                return 200, wtt.verify_walbro_hex(body.get("path"))
            if action == "preview":
                allow_repair = body.get("allow_checksum_repair", False)
                if not isinstance(allow_repair, bool):
                    raise ValueError("allow_checksum_repair must be a boolean")
                meta, _ = wtt.preview_walbro_hex_build(
                    body.get("path"),
                    body.get("edits"),
                    expected_source_sha256=body.get("expected_source_sha256"),
                    allow_checksum_repair=allow_repair,
                )
                return 200, meta
            if action == "build":
                allow_repair = body.get("allow_checksum_repair", False)
                if not isinstance(allow_repair, bool):
                    raise ValueError("allow_checksum_repair must be a boolean")
                return 200, wtt.export_walbro_hex_build(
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
            return 200, wtt.export_walbro_xdf(body.get("path"), title=title)
        except (ValueError, OSError) as exc:
            return 400, {"error": str(exc)}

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
                return 200, yamaha_mt03_listen.listen(body.get("port"))
        finally:
            self._yamaha_observation_lock.release()

    def post_tools_harley_hdlan_listen(self, body: dict) -> tuple[int, dict]:
        """Explicit, bounded SocketCAN receive; never submits a CAN frame."""
        if body.get("confirm") is not True:
            return 400, {"error": "Confirm the bus, adapter and research-only limitations first."}
        if not self._hdlan_lock.acquire(blocking=False):
            return 409, {"error": "A CAN observation is already running."}
        try:
            return 200, harley_hdlan_listen.listen(body.get("channel"), body.get("profile", "community"))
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


ROUTES_GET = {
    "/api/catalog": "get_catalog",
    "/api/catalog/resolve": "get_resolve",
    "/api/status": "get_status",
    "/api/identify": "get_identify",
    "/api/live": "get_live",
    "/api/derived": "get_derived_catalog",
    "/api/sim": "get_sim",
    "/api/parameters": "get_parameters",
    "/api/dtcs": "get_dtcs",
    "/api/actuators": "get_actuators",
    "/api/routines": "get_routines",
    "/api/sessions": "get_sessions",
    "/api/sessions/events": "get_session_events",
    "/api/sessions/replay": "get_session_replay",
    "/api/procedures": "get_procedures",
    "/api/report": "get_report",
    "/api/maps": "get_maps",
    "/api/maps/library": "get_map_library",
    "/api/tune/readiness": "get_tune_readiness",
    "/api/tune/definitions": "get_tune_definitions",
    "/api/checksum-providers": "get_checksum_providers",
    "/api/recommendations": "get_recommendation_packages",
    "/api/physical-validation": "get_physical_validation",
    "/api/protocol-updates": "get_protocol_updates",
    "/api/memory": "get_memory",
    "/api/memory/progress": "get_memory_progress",
    "/api/memory/basemap": "get_basemap",
    "/api/security": "get_security",
    "/api/adapter": "get_adapter",
    "/api/adapter/j2534": "get_j2534",
    "/api/tools/gearing": "get_gearing",
    "/api/sessions/export": "get_export",
    "/api/desktop": "get_desktop",
    "/api/desktop/ping": "get_desktop_ping",
    "/api/preferences": "get_preferences",
    "/api/preferences/browse": "get_preferences_browse",
}

ROUTES_POST = {
    "/api/select": "post_select",
    "/api/connect": "post_connect",
    "/api/disconnect": "post_disconnect",
    "/api/checklist": "post_checklist",
    "/api/dtcs/clear": "post_dtcs_clear",
    "/api/actuators/pulse": "post_actuator_pulse",
    "/api/actuators/release": "post_actuator_release",
    "/api/routines/run": "post_routine_run",
    "/api/discover": "post_discover",
    "/api/memory/backup": "post_memory_backup",
    "/api/memory/attest-backup": "post_memory_attest_backup",
    "/api/memory/basemap": "post_basemap_save",
    "/api/memory/basemap/restore": "post_basemap_restore",
    "/api/memory/read": "post_memory_read",
    "/api/memory/validate": "post_memory_validate",
    "/api/memory/write": "post_memory_write",
    "/api/memory/check-write": "post_memory_check_write",
    "/api/maps/render": "post_maps_render",
    "/api/maps/diff": "post_maps_diff",
    "/api/maps/validate-definition": "post_maps_validate_definition",
    "/api/maps/analyze-log": "post_maps_analyze_log",
    "/api/maps/preview": "post_maps_preview",
    "/api/maps/research-preview": "post_maps_research_preview",
    "/api/maps/harley-research-export": "post_maps_harley_research_export",
    "/api/maps/research-export": "post_maps_research_export",
    "/api/maps/build": "post_maps_build",
    "/api/tune/sessions": "post_tune_session",
    "/api/tune/definition": "post_tune_definition",
    "/api/tune/source": "post_tune_source",
    "/api/tune/edits": "post_tune_edits",
    "/api/tune/log-suggestions": "post_tune_log_suggestions",
    "/api/tune/finalize": "post_tune_finalize",
    "/api/tune/definitions/screen": "post_tune_screen",
    "/api/tune/definitions/build": "post_tune_definition_build",
    "/api/recommendations/validate": "post_recommendation_validate",
    "/api/physical-validation/validate": "post_physical_validation_validate",
    "/api/protocol-updates/check": "post_protocol_updates_check",
    "/api/protocol-updates/apply": "post_protocol_updates_apply",
    "/api/protocol-updates/revert": "post_protocol_updates_revert",
    "/api/protocol-updates/pin-key": "post_protocol_updates_pin_key",
    "/api/protocol-updates/unpin-key": "post_protocol_updates_unpin_key",
    "/api/confirmations/build": "post_confirmations_build",
    "/api/confirmations/verify": "post_confirmations_verify",
    "/api/confirmations/validate": "post_confirmations_validate",
    "/api/programming/enable": "post_programming_enable",
    "/api/programming/disable": "post_programming_disable",
    "/api/programming/unlock-writer": "post_programming_unlock_writer",
    "/api/programming/lock-writer": "post_programming_lock_writer",
    "/api/security/unverified": "post_security_unverified",
    "/api/adapter/latency": "post_adapter_latency",
    "/api/tools/canlog": "post_tools_canlog",
    "/api/tools/harley-hdlan-listen": "post_tools_harley_hdlan_listen",
    "/api/tools/jetdrive": "post_tools_jetdrive",
    "/api/tools/bikestudio": "post_tools_bikestudio",
    "/api/tools/buell-ddfi": "post_tools_buell_ddfi",
    "/api/tools/tunerpro": "post_tools_tunerpro",
    "/api/tools/harley-memory": "post_tools_harley_memory",
    "/api/tools/ecu-tune": "post_tools_ecu_tune",
    "/api/tools/triumph-hex": "post_tools_triumph_hex",
    "/api/tools/m3c-tpi": "post_tools_m3c_tpi",
    "/api/tools/suzuki-denso": "post_tools_suzuki_denso",
    "/api/tools/suzuki-denso-sh": "post_tools_suzuki_denso_sh",
    "/api/tools/suzuki-denso-rh850": "post_tools_suzuki_denso_rh850",
    "/api/tools/yamaha-denso-rh850": "post_tools_yamaha_denso_rh850",
    "/api/tools/honda-shindengen": "post_tools_honda_shindengen",
    "/api/tools/honda-keihin-k64": "post_tools_honda_keihin_k64",
    "/api/tools/honda-keihin-mkf": "post_tools_honda_keihin_mkf",
    "/api/tools/honda-keihin-mge": "post_tools_honda_keihin_mge",
    "/api/tools/honda-keihin-sc59": "post_tools_honda_keihin_sc59",
    "/api/tools/honda-keihin-sc57": "post_tools_honda_keihin_sc57",
    "/api/tools/honda-keihin-cbr600rr": "post_tools_honda_keihin_cbr600rr",
    "/api/tools/honda-keihin-cb650": "post_tools_honda_keihin_cb650",
    "/api/tools/honda-keihin-cb500": "post_tools_honda_keihin_cb500",
    "/api/tools/honda-keihin-mfn": "post_tools_honda_keihin_mfn",
    "/api/tools/honda-keihin-mgm": "post_tools_honda_keihin_mgm",
    "/api/tools/honda-keihin-mgj": "post_tools_honda_keihin_mgj",
    "/api/tools/honda-keihin-men": "post_tools_honda_keihin_men",
    "/api/tools/honda-keihin-mkh": "post_tools_honda_keihin_mkh",
    "/api/tools/honda-keihin-mjm": "post_tools_honda_keihin_mjm",
    "/api/tools/honda-keihin-k61": "post_tools_honda_keihin_k61",
    "/api/tools/honda-keihin-h8c": "post_tools_honda_keihin_h8c",
    "/api/tools/honda-keihin-m16c": "post_tools_honda_keihin_m16c",
    "/api/tools/harley-delphi": "post_tools_harley_delphi",
    "/api/tools/ktm-hex": "post_tools_ktm_hex",
    "/api/tools/sagem-hex": "post_tools_sagem_hex",
    "/api/tools/delphi-mt05": "post_tools_delphi_mt05",
    "/api/tools/aracer-amx": "post_tools_aracer_amx",
    "/api/tools/fardriver-heb": "post_tools_fardriver_heb",
    "/api/tools/votol-ini": "post_tools_votol_ini",
    "/api/tools/walbro-hex": "post_tools_walbro_hex",
    "/api/tools/rusefi-read": "post_tools_rusefi_read",
    "/api/tools/yamaha-mt03-listen": "post_tools_yamaha_mt03_listen",
    "/api/tools/klinelog": "post_tools_klinelog",
    "/api/tools/z2dif": "post_tools_z2dif",
    "/api/tools/rpmsignal": "post_tools_rpmsignal",
    "/api/tools/ecu-checksum": "post_tools_ecu_checksum",
    "/api/sessions/compare": "post_sessions_compare",
    "/api/sim/engine": "post_sim_engine",
    "/api/sim/faults": "post_sim_faults",
    "/api/sim/comms": "post_sim_comms",
    "/api/procedures/start": "post_procedure_start",
    "/api/procedures/advance": "post_procedure_advance",
    "/api/procedures/abort": "post_procedure_abort",
    "/api/desktop/raise": "post_desktop_raise",
    "/api/desktop/save": "post_desktop_save",
    "/api/desktop/save-binary": "post_desktop_save_binary",
    "/api/desktop/print": "post_desktop_print",
    "/api/desktop/open-external": "post_desktop_open_external",
    "/api/desktop/open-folder": "post_desktop_open_folder",
    "/api/desktop/quit": "post_desktop_quit",
    "/api/preferences": "post_preferences",
    "/api/preferences/save-file": "post_preferences_save_file",
}


def make_handler(workstation: Workstation, *, guard: RequestGuard | None = None, desktop=None):
    """Build the request handler for one workstation.

    ``guard`` is the loopback policy from :class:`RequestGuard` (the console
    server and the desktop shell both install one); ``desktop`` is the shell's
    bridge object, which also switches on the page marker and the bridge
    script. Both default to off, which is what the test suite wants.
    """
    api = Api(workstation, desktop=desktop)

    class Handler(BaseHTTPRequestHandler):
        server_version = "GuzziOnBoard"
        protocol_version = "HTTP/1.1"

        def log_message(self, *_):
            pass

        # -- helpers ------------------------------------------------------
        def _guard_rejects(self, path: str) -> bool:
            """Apply the loopback policy; answer and return True when refused."""
            if guard is None:
                return False
            query = parse_qs(urlparse(self.path).query)
            decision = guard.check(
                command=self.command,
                path=path,
                host=self.headers.get("Host"),
                origin=self.headers.get("Origin"),
                header_token=self.headers.get(TOKEN_HEADER),
                query_token=(query.get(TOKEN_QUERY) or [None])[0],
            )
            if decision is None:
                return False
            status, message = decision
            self.close_connection = True
            self._json(status, {"error": message, "code": "guard"})
            return True

        def _send(self, status: int, body: bytes, content_type: str, *,
                  cache_control: str = "no-store",
                  extra: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache_control)
            # The Origin check stops cross-origin *calls*; it cannot stop
            # clickjacking, because a framed page makes same-origin calls.
            # The API can pulse actuators and clear faults, so this window
            # must not be embeddable anywhere - including in another page on
            # this same workstation.
            for name, value in SECURITY_HEADERS.items():
                self.send_header(name, value)
            for name, value in (extra or {}).items():
                self.send_header(name, value)
            self.end_headers()
            if self.command == "HEAD":
                return
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                # The page navigated or closed the tab mid-response; nothing to
                # answer and no request to fail, so do not log a traceback.
                self.close_connection = True

        def _json(self, status: int, payload) -> None:
            self._send(
                status,
                json.dumps(payload, default=str).encode("utf-8"),
                "application/json",
            )

        def _dispatch(self, table: dict, name: str, arg) -> None:
            handler = getattr(api, table[name])
            try:
                status, payload = handler(arg)
            except NotConnected as exc:
                status, payload = 409, {"error": str(exc), "code": "not_connected"}
            except SafetyViolation as exc:
                status, payload = 403, {
                    "error": str(exc), "code": "safety",
                    "decision": exc.decision.as_dict(),
                }
            except TokenError as exc:
                status, payload = 403, {"error": str(exc), "code": "token"}
            except PermissionError as exc:
                status, payload = 403, {"error": str(exc), "code": "refused"}
            except (CatalogError, ValueError, KeyError) as exc:
                status, payload = 400, {"error": str(exc), "code": "bad_request"}
            except TransportUnavailable as exc:
                status, payload = 501, {"error": str(exc), "code": "no_driver"}
            except TransportError as exc:
                status, payload = 502, {"error": str(exc), "code": "transport"}
            except ProtocolError as exc:
                status, payload = 502, {"error": str(exc), "code": "protocol"}
            except SecurityUnavailable as exc:
                status, payload = 501, {"error": str(exc), "code": "no_key_provider"}
            except (ProgrammingError, FirmwareError) as exc:
                status, payload = 409, {"error": str(exc), "code": "programming"}
            except Exception:  # pragma: no cover - last resort
                # Log the traceback server-side; never echo internal detail
                # (paths, library messages) back to the caller.
                traceback.print_exc()
                status, payload = 500, {
                    "error": "internal error; see the server log",
                    "code": "internal",
                }
            self._json(status, payload)

        # -- verbs --------------------------------------------------------
        def do_GET(self):
            parsed = urlparse(self.path)
            if self._guard_rejects(parsed.path):
                return
            if parsed.path == DESKTOP_BRIDGE_PATH:
                self._serve_desktop_bridge()
                return
            if parsed.path in ROUTES_GET:
                self._dispatch(ROUTES_GET, parsed.path, parse_qs(parsed.query))
                return
            if parsed.path.startswith("/api/"):
                self._json(404, {"error": f"no route {parsed.path}"})
                return
            self._serve_static(parsed.path)

        def do_HEAD(self):
            """Metadata only, and never a side effect.

            ``HEAD`` used to be ``do_GET()``. That is wrong for this API: a
            ``HEAD /api/live`` performed a full polling sweep and wrote the
            frames and samples into the session log, and ``HEAD`` is sent by
            things nobody controls - link prefetchers, monitoring probes,
            antivirus link scanners, browser extensions. Static files keep
            the GET behaviour (headers are what HEAD is for); API routes
            answer 405 with the methods that do exist.
            """
            parsed = urlparse(self.path)
            if parsed.path.startswith("/api/"):
                allowed = [
                    method
                    for method, table in (("GET", ROUTES_GET), ("POST", ROUTES_POST))
                    if parsed.path in table
                ] or ["GET", "POST"]
                self._send(405, b"", "application/json",
                           extra={"Allow": ", ".join(allowed)})
                return
            self.do_GET()

        def do_POST(self):
            parsed = urlparse(self.path)
            if self._guard_rejects(parsed.path):
                return
            if parsed.path not in ROUTES_POST:
                self.close_connection = True
                self._json(404, {"error": f"no route {parsed.path}"})
                return
            # Close rejected requests: unread bytes must not become a second
            # request on this HTTP/1.1 connection.
            def reject(status, message):
                self.close_connection = True
                self._json(status, {"error": message, "code": "bad_request"})

            if self.headers.get("Transfer-Encoding"):
                reject(400, "Transfer-Encoding is not supported")
                return
            lengths = self.headers.get_all("Content-Length", [])
            if len(lengths) > 1 or (lengths and not re.fullmatch(r"[0-9]+", lengths[0])):
                reject(400, "invalid Content-Length")
                return
            try:
                length = int(lengths[0]) if lengths else 0
            except ValueError:
                reject(400, "invalid Content-Length")
                return
            if length > 16 * 1024 * 1024:
                reject(413, "JSON body exceeds 16 MiB")
                return
            raw = self.rfile.read(length) if length else b"{}"
            def reject_constant(value):
                raise ValueError(f"non-finite JSON number: {value}")

            try:
                body = json.loads(raw, parse_constant=reject_constant)
            except (ValueError, UnicodeError) as exc:
                reject(400, f"bad JSON body: {exc}")
                return
            if not isinstance(body, dict):
                reject(400, "JSON body must be an object")
                return
            self._dispatch(ROUTES_POST, parsed.path, body)

        # -- static -------------------------------------------------------
        def _serve_static(self, path: str) -> None:
            rel = "index.html" if path in ("", "/") else path.lstrip("/")
            target = (WEB_ROOT / rel).resolve()
            try:
                target.relative_to(WEB_ROOT.resolve())
            except ValueError:
                self._send(403, b"forbidden", "text/plain")
                return
            if not target.is_file():
                self._send(404, b"not found", "text/plain")
                return
            suffix = target.suffix
            content_type = CONTENT_TYPES.get(
                suffix, mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            )
            try:
                body = target.read_bytes()
                modified = target.stat().st_mtime
            except OSError:
                self._send(404, b"not found", "text/plain")
                return
            if target.name == "index.html":
                body = mark_live_backend(body)
                if desktop is not None:
                    body = mark_desktop(body)
                elif guard is not None and guard.token:
                    # Bound wider than loopback: the page must carry the token.
                    body = add_token_bridge(body)
            self._send_asset(body, content_type, modified)

        def _send_asset(self, body: bytes, content_type: str, modified: float) -> None:
            """A static asset, revalidated and compressed.

            The UI is ~1.5 MiB of JavaScript and CSS, and every reload used to
            refetch all of it uncompressed (``Cache-Control: no-store``). A
            weak validator plus ``no-cache`` means a reload costs one 304 per
            file, and gzip cuts the first load by roughly 4x on this content.
            """
            digest = hashlib.sha256(body).hexdigest()[:32]
            etag = f'"{digest}"'
            gzip_etag = f'"{digest}-gz"'
            accepts_gzip = "gzip" in (self.headers.get("Accept-Encoding") or "").lower()
            compressible = (
                content_type.startswith("text/")
                or "javascript" in content_type
                or content_type in ("application/json", "image/svg+xml")
            )
            encoded = accepts_gzip and compressible and len(body) >= GZIP_MIN_BYTES
            if encoded:
                body = gzip.compress(body, 6)
            extra = {
                "ETag": gzip_etag if encoded else etag,
                "Last-Modified": self.date_time_string(modified),
                "Vary": "Accept-Encoding",
            }
            if encoded:
                extra["Content-Encoding"] = "gzip"
            if self._is_not_modified(etag, gzip_etag, modified):
                self._send(304, b"", content_type,
                           cache_control=STATIC_CACHE_CONTROL, extra=extra)
                return
            self._send(200, body, content_type,
                       cache_control=STATIC_CACHE_CONTROL, extra=extra)

        def _is_not_modified(self, etag: str, gzip_etag: str, modified: float) -> bool:
            candidates = {
                value.strip().removeprefix("W/")
                for value in (self.headers.get("If-None-Match") or "").split(",")
                if value.strip()
            }
            if candidates:
                return bool(candidates & {etag, gzip_etag})
            since = self.headers.get("If-Modified-Since")
            if not since:
                return False
            try:
                parsed = parsedate_to_datetime(since)
            except (TypeError, ValueError):
                return False
            if parsed is None:
                return False
            return int(modified) <= int(parsed.timestamp())

        def _serve_desktop_bridge(self) -> None:
            """The page's host bridge, generated per launch.

            The token is baked in here rather than put in the URL, so it never
            reaches the address bar, the browser history or a referrer.
            """
            if desktop is None:
                self._send(404, b"not found", "text/plain")
                return
            try:
                body = desktop.bridge_script()
            except Exception as exc:  # a broken install, reported as such
                traceback.print_exc()
                self._send(
                    500,
                    f"the desktop bridge is unavailable: {exc}\n".encode("utf-8"),
                    "text/plain; charset=utf-8",
                )
                return
            self._send(200, body, "text/javascript; charset=utf-8")

    #: The route table, reachable from the outside so the desktop shell can
    #: watch job state (a flash read in flight, before closing the window)
    #: without a second instance of either.
    Handler.api = api
    Handler.workstation = workstation
    return Handler


def serve(host: str = "127.0.0.1", port: int = 8000, *, record: bool = True,
          guard: RequestGuard | None = None, token: str | None = None) -> None:
    workstation = Workstation(record=record)
    summary = workstation.catalog.summary()
    print(f"GuzziOnBoard {workstation.status()['version']}")
    print(
        f"  catalog: {summary['ecu_count']} ECU families, "
        f"{summary['vehicle_count']} model variants, "
        f"{summary['year_range'][0]}-{summary['year_range'][1]}"
    )
    # The console server is still the thing an operator points a browser at,
    # so it gets the same policy the desktop shell uses: a page on another
    # origin cannot reach the motorcycle through it, and a non-loopback bind
    # always mints a token rather than publishing an anonymous API.
    guard = guard_for_bind(host, token=token) if guard is None else guard
    # Flushed: the banner carries the URL (and, on a LAN bind, the token). A
    # stdout that is a pipe - systemd, nohup, a wrapper script - otherwise
    # holds it in a buffer until the process exits, which is exactly when the
    # operator no longer needs it.
    def announce(*lines: str) -> None:
        for line in lines:
            print(line, flush=True)

    if _binds_loopback(host):
        announce(f"  listening on http://{host}:{port}",
                 "  answering loopback names only (127.0.0.1 / localhost); "
                 "other Host headers are refused.")
    else:
        shown = "127.0.0.1" if host in ("0.0.0.0", "::") else host
        announce(
            f"  listening on http://{host}:{port}",
            f"  open http://{shown}:{port}/?token={guard.token} in a browser on this "
            "network.",
            "  this API can pulse actuators and read or write ECU memory, so every "
            "request now needs that token; without it the answer is 403. The page "
            "keeps it for the tab and strips it from the address bar.",
            "  note: the token is on the command line/URL, not a substitute for a "
            "trusted network. Only bind a non-loopback address where you control "
            "who is connected.",
        )
    announce("  simulator mode is the default; no serial port is opened until you ask.")
    handler = make_handler(workstation, guard=guard)
    server = ThreadingHTTPServer((host, port), handler)
    from .auto_protocol_updates import AutoProtocolUpdates
    updates = AutoProtocolUpdates(workstation).start()
    handler.api.auto_protocol_updates = updates
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nshutting down")
    finally:
        updates.stop()
        workstation.disconnect()
        server.server_close()


if __name__ == "__main__":
    serve()
