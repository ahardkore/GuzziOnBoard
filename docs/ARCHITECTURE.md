# Architecture

Each layer has one job and one rule it is not allowed to break. This document
describes what is implemented, not what is planned.

```text
web/                               UI — no framework, no build step
  │  fetch() JSON
  ▼
guzzionboard/http_policy.py        Host / Origin / desktop-token policy
  ▼
guzzionboard/server.py             local HTTP API + static files
  ▼
guzzionboard/workstation.py        selection, session lifecycle, reports
  ▼
guzzionboard/diagnostics.py        identify / live / DTC / actuators / discovery
  ├── safety.py                    preconditions, tokens, audit
  ├── catalog/                     ECU + vehicle definitions (JSON)
  ├── protocol/kwp2000.py          framing, services, NRC, session
  ├── protocol/isotp.py            ISO 15765-2 segmentation
  └── transports/                  simulator.py | kline.py | can.py
```

---

## The request policy

Three checks decide whether a request reaches the API, and they live in one
short module (`http_policy.py`) rather than inside the 2,900-line server:

1. **Host** must be a name this process was bound to. Loopback binds answer
   only `127.0.0.1`, `localhost` and `::1`; a request arriving as
   `workshop-laptop:8000` on a loopback bind is a DNS-rebinding attempt.
2. **Origin**, when a browser sends one, must be this same workstation (same
   host alias, same port). This is the check that stops another page you have
   open from pulsing an actuator. A *malformed* Origin is a refusal — reading
   `.port` out of `http://host:abc/` raises, and that exception used to escape
   the guard as a 500.
3. **Token**, inside the desktop shell only: every `/api/` call must carry the
   token that launch generated.

No Origin at all (curl, the self-test, the test suite) is allowed on purpose:
the policy exists to stop browsers, not to lock the operator out. The console
server therefore relies on binding loopback, which is why `serve()` defaults to
`127.0.0.1` and a wider bind is an explicit, warned-about choice.

Plugin code is the other place where "who is allowed to do what" is decided:

| Plugin kind | Runs | Containment |
| --- | --- | --- |
| Calibration checksum (`~/.guzzionboard/checksums`) | `checksum_worker.py` | fresh `python -I -S -B`, rlimits, audit hook, 4 s timeout, deterministic double-run |
| SecurityAccess key (`~/.guzzionboard/keys`) | `key_worker.py` | the same worker harness, plus a SHA-256 re-check before every use |

Both send one JSON request over a pipe and get one JSON answer back. The key
worker is deliberately narrower: a key function takes a seed (≤ 8 bytes) and
returns ≤ 16 bytes, so nothing else crosses the boundary.

## Transports

**Rule: a transport moves framed bytes and knows nothing about motorcycles.**

```python
Transport.open() -> Connection
Transport.initialize(connection, method=...) -> InitResult
Connection.write(bytes)
Connection.read_frame(timeout) -> bytes     # b"" on timeout
Connection.close()
```

Three implementations:

| | File | State |
|---|---|---|
| `SimulatorTransport` | `simulator.py` | Complete, drives the test suite |
| `KLineTransport` | `kline.py` | Written, untested on hardware |
| `CanTransport` | `can.py` | Generic ISO-TP mechanics written; no physical ECU profile is enabled without validated bitrate, identifiers, addressing, and application protocol |

`pyserial` and `python-can` are imported lazily, so the simulator and the tests
run on a machine with no drivers installed. A missing driver raises
`TransportUnavailable` with the install command in the message.

`read_frame` uses the KWP2000 length field rather than a timeout heuristic, so
a frame is consumed exactly, not guessed at. `InitResult` says whether the
transport already completed the handshake and retains any pre-session request
and response bytes. This matters on K-Line: fast init includes a validated
StartCommunication exchange, while the simulator leaves that frame to
`KWP2000Session`. The explicit flag prevents a duplicate hardware `0x81` and
lets the early exchange enter the same raw-frame log. See
[`HANDSHAKE_PROTOCOLS.md`](HANDSHAKE_PROTOCOLS.md).

### The simulator is a transport, not a mock

This is the most important design decision in the project. `SimulatedEcu`
accepts **encoded frames**, validates their checksums, dispatches on the real
service IDs, answers the catalog's local identifiers through a small physical
engine model, and returns genuine negative response codes — including
reproducing the IAW 5AM's rejection of session `0x85`.

It can also inject failures: dropped responses, corrupted checksums, injected
`responsePending`, and added latency. The error paths are therefore tested, not
hoped for.

Consequence: simulated and real sessions run **identical** code from
`KWP2000Session` upwards.

---

## Protocol

**Rule: never silently interpret an unknown byte as a value.**

`protocol/kwp2000.py` owns framing, checksums, the service enum, negative
response codes, DTC decoding and the stateful session. It is transport
agnostic and has no imports from the layers above.

`KWP2000Session` handles request/response correlation, verifies that a response
answers the request that was sent, retries `responsePending`, and raises rather
than returning a plausible-looking wrong number. Every frame is handed to an
`on_frame` callback in both directions for the session log.

`protocol/isotp.py` implements ISO 15765-2 segmentation and reassembly with no
CAN library import, so it is unit testable on its own.

---

## Capability catalog

**Rule: adding a motorcycle is a data change, not a code change.**

`catalog/ecus/*.json` — one versioned document per ECU family holding the
transport parameters, session bring-up, identification layout, live parameters
(local id, offset, length, endianness, sign, scale, bias, state enums), the
actuator map, routines, memory limits, declared capabilities and **sources**.

`catalog/vehicles.json` — **842 model variants across 28 makes** (Honda 247,
Harley-Davidson 207, Moto Guzzi 101, Kawasaki 56, Ducati 53, Suzuki 27, Yamaha 25, Aprilia 21,
Triumph 18, KTM 13, BMW Motorrad 11, Piaggio 10, Benelli 8, Husqvarna 6,
Moto Morini 6, Vespa 6, GasGas 5, Gilera 5, CFMoto 3, Royal Enfield 3, Buell 2, Malaguti 2,
Zero Motorcycles 2, Energica 1, Indian 1, Mash 1, Scomadi 1, Sur-Ron 1) mapped to families with year windows, displacement, TPS
type and per-model warnings. One hundred and one of the variants are Moto Guzzi's own
and the rest come from the other makes the catalog now covers; Guzzi changed ECUs
as running changes, so overlapping entries are expected within that group too.
`Catalog.resolve` prefers the narrower window and `Catalog.ambiguous` lets the UI
say so out loud.

This paragraph used to say "81 model variants", which was the Moto Guzzi-only
figure from before the multi-make expansion, left in place as the catalog grew to
637. No test compared the two, which is why it survived.

`catalog/dtc_sae.json` — shared SAE J2012 table merged into every family and
overridable per family.

Nothing in the protocol or UI layers may hardcode a local identifier, a scaling
factor or an actuator number. Tests enforce uniqueness of identifiers, presence
of provenance, presence of warnings on dangerous actuators, and that no family
enables memory writing.

### Confidence gating

Every definition carries a confidence level. `EcuProfile.supports()` returns
`False` for control capabilities below `documented`, so an `inferred` family
degrades to identification, DTCs and the read-only discovery sweep. This is
asserted in `tests/test_catalog.py`, not merely documented.

### Field evidence and updates

**Rule: evidence may only ever widen a catalog, never the safety gate.**

`confirmations.py` freezes a real session (raw frames, decoded samples, safety
decisions) into a bundle with claim digests, a catalog fingerprint and an
anonymous install marker; `protocol_updates.py` turns a quorum of independent
bundles into a signed promotion that either an install applies against a pinned
key or a maintainer commits to `catalog/ecus/*.json` for the next release. Both
routes carry identical promotions.

The layer boundaries are enforced, not documented:

* a promotion may open a physical session, grant a read-level capability, mark
  observed parameters `verified-bench` and attach provenance — the effect
  allowlist in `protocol_updates.EFFECT_TARGETS` is the whole vocabulary, and
  the words for writing, erasing, programming, actuators and routines are
  rejected anywhere in an effect;
* a family's overall `confidence` is never touched, so `safety.py`'s gate and
  the confidence rules above cannot be widened by an update;
* a promotion the definitions cannot carry out (a live parameter the family
  does not declare) is refused at sign time and at apply time rather than
  silently doing nothing;
* simulated sessions never become evidence, and writing is never a claimable
  operation.

See [`PROTOCOL_UPDATES.md`](PROTOCOL_UPDATES.md) for the lifecycle, the review
checklist and the threat model.

---

## Safety

**Rule: refusing has to be the easy path.**

Three independent layers:

1. **Capability + confidence** in the catalog (above).
2. **`SafetyGate.evaluate()`** returns a `Decision` listing every named check
   with pass/fail and a human-readable reason. Checks include mode, declared
   capability, definition confidence, ECU identified, engine state *observed*,
   battery voltage, checklist acceptance and — for writes, evaluated on the
   concrete candidate image — `hardware-family`, which refuses any image whose
   captured provenance or embedded `IAW..HWnnn` strings belong to a different
   hardware family than the identified ECU (flashing across families bricks
   the ECU; the 7SM documentation says so in exactly those words). An allowed
   decision mints a single-use token bound to that operation and expiring
   after 120 s.
3. **`SafetyGate.session_guard()`** is installed as the KWP2000 session's
   `write_guard`. A state-changing service that is not explicitly armed for the
   current operation never reaches the transport — calling a service method
   directly does not bypass it. Programming services are blocked even when
   armed, unless `allow_programming` is set at the build level.

Supporting properties:

- Engine state is only ever set from an observed value
  (`DiagnosticsService._update_inferred_state`). Unknown is not "probably off".
- Actuator deadlines are owned by this software, clamped by the catalog, and
  released on expiry, on disconnect and on teardown, because IAW ECUs have no
  output timer.
- Every control decision, allowed or refused, is appended to an audit log that
  ships in the exported report.

---

## Session recording

**Rule: a decoded value is only trustworthy if the bytes behind it were kept.**

Newline-delimited JSON, one file per session, holding `frame` (raw hex, both
directions), `sample` (key, local id, raw bytes, decoded value, unit),
`action`, `safety` and `error` events. Recordings are the input for fixing a
decoder without owning the bike that produced the fault, and for contributing
new catalog entries.

Session files are gitignored. They can contain a VIN-adjacent ECU serial.

---

## What is deliberately absent

- **ECU writing / flashing.** No fixtures, no bench-tested recovery, no
  power-loss handling. Blocked in the catalog, the gate and the frame guard.
- **Automatic ECU detection by probing.** Guessing a protocol by writing to an
  unknown bus is how things go wrong; the operator picks, and the catalog warns
  when a model/year is ambiguous.
- **A second implementation of anything.** The desktop application
  (:mod:`guzzionboard.desktop`) is a window, a loopback server, a place to put
  saved files and a single-instance record. It cannot open a serial port, and
  every diagnostic action still goes through the same gate, catalog and frame
  guard as the browser version. What it replaces is *launching a server and
  remembering a URL*, nothing else. See `docs/DESKTOP.md`.


## The memory and programming layer

Added after the project's scope widened from "diagnostics only" to full
parity with the GuzziDiag toolchain, including its readers, writers and
EEPROM tools.

```
guzzionboard/firmware.py      image container, checksums, structural
                              validation, hardware-compatibility, diffing.
                              Pure data. Never touches a transport.

guzzionboard/maps.py          XDF render/diff/structural audit plus bounded
                              table, constant and embedded-axis encoding.
                              Changes carry expected raw values, so they cannot
                              drift onto a different source image.

guzzionboard/map_analysis.py  pure offline AFR-log binning and bounded,
                              review-only fuel proposals. Never writes images.

guzzionboard/tuning.py        non-destructive map previews/builds: quantised
                              plans, source/XDF/output/plan hashes,
                              recommendation evidence, liability opt-in and a
                              complete exact-change manifest. No tune values.

guzzionboard/checksums.py     explicit local checksum-plugin contract. Exact
                              supported XDF titles, deterministic update,
                              verification, plugin hash and byte-range audit;
                              no bundled calibration checksum algorithm.

guzzionboard/recommendations.py
                              strict local third-party recommendation package
                              registry with fitment/XDF/raw/evidence locks. No
                              bundled package and no community endorsement.

guzzionboard/physical_validation.py
                              operator evidence-manifest registry with local
                              artifact hash checks. An evidence index is never
                              promoted to core certification.

guzzionboard/security.py      SecurityAccess key providers: an interface, a
                              registry, a file-based plugin loader. Ships no
                              working algorithm for any Guzzi ECU.

guzzionboard/programming.py   the state machine: session -> unlock -> read /
                              erase -> transfer -> program -> verify, with
                              progress reporting and on-disk checkpoints.

guzzionboard/adapter.py       pre-flight checks on the interface itself,
                              including the FTDI latency timer.

guzzionboard/tools.py         standalone calculators and log exporters.
```

Three rules keep this layer honest.

**Validation is pure.** `firmware.py` imports nothing from the transport or
diagnostics layers, so an image can be checked without a motorcycle, and the
checks are trivially unit testable.

**Geometry comes from the catalog, never from a guess.** A region with an
uncaptured size refuses to be read and says so. The alternative — reading some
plausible default length — produces a file that looks like a backup and is
not one.

**Reading and writing are separated at the frame guard.** The IAW families
read flash with TransferData (0x36), which is nominally a mutating service.
`SafetyGate.session_guard(..., purpose="read")` permits that specific use
without the programming opt-in, while still refusing RequestDownload (0x34)
and WriteMemoryByAddress (0x3D). Without that split, either reads would
require the write ceremony or writes would inherit the read's permissions.

### Long operations and the HTTP seam

A flash read is twenty to thirty minutes, and a verified backup is two of
those. `server.JobRunner` runs one memory operation at a time on a background
thread; the UI polls `/api/memory/progress` for phase, byte counts and an ETA.
One job at a time is a deliberate constraint: concurrent flash operations on a
single ECU are never what anybody meant.

## The hosted demo (a second implementation of the API seam)

The UI in `web/` is a plain page talking to `/api` over `fetch`. That seam has
two implementations:

| | `guzzionboard/server.py` | `web/demo-api.js` + `web/demo-lab.js` |
|---|---|---|
| Served by | `python -m guzzionboard` (browser) or the installed app's window | GitHub Pages, a static file host |
| Runs in | a local Python process | the browser tab |
| Speaks | the real KWP2000/ISO-TP stack through a transport | the catalog, the engine model and the safety gate, ported |
| Raw bytes | encoded, checksummed, sent, received | reconstructed from the catalog scaling (labelled as a demo) |
| ECU memory | read over the wire, ~20 minutes a pass | a synthesised image in a virtual filesystem, ~3 seconds a pass, labelled time-compressed |
| Maps & tables | TunerPro XDFs parsed by `maps.py` | the same bundled XDFs parsed by a port of `maps.py`, proven identical by the test suite |
| Sessions | JSONL files under `~/.guzzionboard/sessions` | in-tab recordings plus two pre-recorded ones, same replay/export/compare code paths |
| Guided tests | real observation windows | the same steps and verdicts, windows compressed ~8x against the engine model |
| Tools | read and write files | the same arithmetic over pasted text and browser downloads |
| Connector / adapter setup | physical serial and CAN hardware | labelled in-tab connector and adapter fixtures; no real-bike transport option or browser hardware permission |
| Saved files | browser download, or the export folder when the desktop app is the host | browser download |

Why a second implementation exists: GitHub Pages has no process to run, and a
diagnostic tool nobody can try is a diagnostic tool nobody adopts. Why it is
not allowed to drift:

* **The catalog is exported, never retyped.** `scripts/build_demo_data.py`
  dumps the same `as_dict()` payloads the Python API returns into
  `web/demo-data.json`. `tests/test_demo_mode.py` regenerates it and fails on
  any difference, so adding an ECU updates the demo or breaks the build.
* **The gate is ported with its vocabulary intact.** The browser evaluates the
  same named checks (`mode`, `capability`, `definition-confidence`,
  `identified`, `engine-off`/`engine-running`), mints the same single-use
  confirmation token and keeps the same audit list. A refusal in the demo
  reads exactly like a refusal from the real tool, because it is the same
  policy.
* **Every stand-in is announced.** `demo-lab.js` simulates a flash read, map
  render, guided test, connector, and adapter; every payload carries
  `simulated: true` with a note saying what was invented and by how much time
  was compressed. The hosted page omits physical transports entirely and
  never requests Web Serial, WebUSB, CAN, or local-filesystem access. The
  installed application keeps the real controls.
* **The ports are checked against the originals, not eyeballed.** The XDF
  parser, the gearing arithmetic, the DIF conversion, the hashes and the WAV
  renderer are ports; `tests/test_demo_mode.py` renders three bundled
  definitions with both implementations and fails on any difference, down to
  Python's `%g` rounding.
* **One switch, no guessing.** `server.mark_live_backend()` rewrites the
  served page's `<body>` to `data-backend="live"`; the shim returns
  immediately when it sees that. Hostnames, ports and protocol sniffing play
  no part, so running the real workstation on a LAN address cannot
  accidentally land you in the demo.

`tests/demo_browser_check.mjs` drives both scripts through a whole session
under Node (resolve → select → connect → identify → live → DTC read/clear
with tokens → blocked and unblocked actuator → fault seeding → discovery
sweep → key-provider opt-in → backup, validate, arm programming, write and
verify → render and diff maps → replay, export and compare sessions →
report → a guided test to its verdict → every tool → the comms sliders
spoiling the simulated wire → virtual connector and adapter pre-flight), and
`tests/demo_xdf_parity.mjs` renders a definition the browser's way so the
Python side can compare. `tests/test_demo_mode.py` runs both when Node is
available.

## The desktop shell (a window on the same seam)

`guzzionboard/desktop.py` is what the installed application adds: a native
window (pywebview) on the loopback server, an export folder, a printable
snapshot route, and a single-instance record. It is deliberately the thinnest
possible layer — it can open no port, and it implements no ECU-facing action.

| Piece | Rule it obeys |
|---|---|
| `desktop.DesktopApp` | Owns the process: binds loopback, serves, opens the window, shuts down in order (window, server, ECU, actuators) |
| `desktop.ExportDesk` | Writes what a browser would have downloaded. Never overwrites; sanitises every name it is handed |
| `desktop.DesktopBridge` | Answers the `/api/desktop/*` routes. No path or folder name from the page is used directly |
| `server.RequestGuard` | Host, Origin and (desktop only) token checks on every request |
| `desktop.InstanceDirectory` | Believes a record only after the port answers the app's own ping with the recorded token |
| `web/desktop-bridge.js` | Injected only when this process serves the page: installs the token, re-routes downloads and printing |
| `resources.py` | The only module that knows a bundle from a checkout |

**How a build gets there.** `packaging/` is the only place that knows about
PyInstaller and installers. The spec lays the frozen folder out so that the
bundle root mirrors this repository (`web/`, `guzzionboard/catalog`,
`guzzionboard/xdfs`, `vendor/`), which is what lets `resources.py` resolve
paths the same way installed or not; `build.py` refuses to finish unless the
artifact passes the same `--selftest` a user can run; and
`.github/workflows/desktop-build.yml` runs that on each platform's own runner,
then installs what it built — the Windows setup, silently, and the Linux
`install.sh` — and starts the installed application. None of it is part of the
runtime: there is one code path, and it does not know which one it is in.

The window is optional: no engine, no display, or a failure to create one
leaves the server and the page, and says why. `tests/test_desktop.py` covers
the guard, the routes, the record, the export desk and the bridge script;
`guzzionboard/selftest.py` checks a *built* artifact, which is the only way to
catch data that never made it into a bundle.

That script-level harness is complemented by `tests/browser/map-editor.spec.mjs`.
Playwright runs the static workstation in Chromium and exercises real focus,
keyboard, pointer, modal, file, download, clipboard, local-storage, SVG and
class-state behavior. It covers the protected-base editor, transforms and
project round-trips, explicit live-channel mappings, and time-aware log
analysis; `npm run test:browser` is therefore the browser-level editor gate,
not a synonym for the Node API harness.
