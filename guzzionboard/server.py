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
import re
import secrets as secrets
import threading
import time
import traceback
from email.utils import parsedate_to_datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import (
    buell_burn,
    honda_keihin_offline,
    honda_mgz,
    honda_tuning,
    procedures,
    replay,
    resources,
    rusefi_tune,
    sessiondiff,
    tune_workflow,
)
from . import j2534 as j2534
from . import preferences as preferences_mod
from .basemap import BaseMapError
from .catalog import CatalogError
from .checksums import (
    ChecksumUnavailable,
)
from .checksums import (
    load_providers as load_local_checksum_providers,
)
from .derived import CHANNELS as DERIVED_CHANNELS
from .derived import Analyzer
from .diagnostics import DiagnosticsService, NotConnected
from .firmware import FirmwareError, FirmwareImage
from .maps import available_xdfs as available_xdfs
from .programming import ProgrammingError, ProgrammingService
from .protocol.kwp2000 import ProtocolError
from .recommendations import (
    load_packages as load_recommendation_packages,  # noqa: F401
)
from .safety import SafetyViolation, TokenError
from .security import SecurityUnavailable, describe_all, load_plugins
from .server_maps import MapsMixin
from .server_protocol_updates import ProtocolUpdatesMixin
from .server_tools import ToolsMixin
from .server_tune_tools import OfflineTuneToolsMixin, _arg
from .sessionlog import SessionLog
from .transports.base import TransportError, TransportUnavailable
from .transports.simulator import FAULTS as SIM_FAULTS
from .transports.simulator import FAULTS_BY_KEY as SIM_FAULTS_BY_KEY
from .tuning import build_tune as build_tune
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

    def __init__(self) -> None:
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


class Api(MapsMixin, ProtocolUpdatesMixin, ToolsMixin, OfflineTuneToolsMixin):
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
        self._analyzer_for: DiagnosticsService | None = None
        #: The guided procedure currently being worked through, if any.
        self._run: procedures.ProcedureRun | None = None
        self.jobs = JobRunner()
        self.auto_protocol_updates = None
        self._hdlan_lock = threading.Lock()
        self._yamaha_observation_lock = threading.Lock()
        self._rusefi_lock = threading.Lock()
        self._rusefi_active = threading.Event()
        self._rusefi_read: tuple[str, rusefi_tune.Evidence] | None = None
        self._rusefi_plan: Any = None
        self._buell_lock = threading.Lock()
        self._buell_write_plan: tuple[str, float, buell_burn.Plan] | None = None
        self._buell_read: tuple[str, buell_burn.ReadEvidence] | None = None
        self._buell_writing = threading.Event()
        self._harley_memory_lock = threading.Lock()
        self._harley_memory_plan: tuple[str, float, Any] | None = None
        self._harley_memory_read: tuple[str, Any] | None = None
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
        name = _arg(body, "name")
        content = _arg(body, "content")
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
    # XDF map, validation, and guided-tuning handlers (get_map_library through
    # post_tune_definition_build) live in server_maps.MapsMixin.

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
    # Signed protocol-update and field-confirmation handlers live in
    # server_protocol_updates.ProtocolUpdatesMixin.

    # -- adapter and tools ------------------------------------------------
    # Adapter diagnostics, live/bench tools, capture decoders, gearing, and
    # export handlers live in server_tools.ToolsMixin; stateless offline ECU
    # tune-file handlers live in server_tune_tools.OfflineTuneToolsMixin.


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
    "/api/tools/vesc-xml": "post_tools_vesc_xml",
    "/api/tools/tunerstudio-msq": "post_tools_tunerstudio_msq",
    "/api/tools/bazzaz-zfm": "post_tools_bazzaz_zfm",
    "/api/tools/canopen-dcf": "post_tools_canopen_dcf",
    "/api/tools/emublack-xml": "post_tools_emublack_xml",
    "/api/tools/maxxecu-save": "post_tools_maxxecu_save",
    "/api/tools/walbro-hex": "post_tools_walbro_hex",
    "/api/tools/yamaha-rl78": "post_tools_yamaha_rl78",
    "/api/tools/romraider-xml": "post_tools_romraider_xml",
    "/api/tools/hex-image": "post_tools_hex_image",
    "/api/tools/asam-a2l": "post_tools_asam_a2l",
    "/api/tools/denso-draft": "post_tools_denso_draft",
    "/api/tools/winols-csv": "post_tools_winols_csv",
    "/api/tools/xdf-tools": "post_tools_xdf_tools",
    "/api/tools/bin-patch": "post_tools_bin_patch",
    "/api/tools/offline-editors": "post_tools_offline_editors",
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
        api: Api
        workstation: Workstation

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
                query_token=next(iter(query.get(TOKEN_QUERY) or ()), None),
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
