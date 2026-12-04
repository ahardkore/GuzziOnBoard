# Changelog

Notable changes, newest first. This project does not tag every change; a minor
version bump is a behaviour change worth reading before you connect a bike.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and versions follow [semantic versioning](https://semver.org/). Pre-1.0, a
minor bump may include a breaking change; it is always called out here.

## [Unreleased]

### Added

- **EcmSpy's own databases, extracted from its installer.** The EcmSpy Mono
  payload carries the application's XML databases — 19 ECM registry rows,
  297 live-frame offset rows with 68 fault-bit rows, and 5,030 EEPROM
  parameter rows across fourteen datasets — now bundled as
  `guzzionboard/catalog/ecmspy_buell.json`, byte-reproducibly pinned to the
  installer's SHA-256 by `scripts/extract_ecmspy_catalog.py` (innoextract,
  payload command in its docstring). Two read-only decoders consume it: the
  Buell runtime action attaches EcmSpy's parameter decode with scale and
  translate, current/stored fault bytes and flag bytes with their DTC bit
  texts, and lists every row past the frame as missing instead of
  truncating; `.epr`/hex imports attach the full parameter digest — values,
  table cells, strings, stored-error codes — where page-zero-relative rows
  report `page_zero_missing` rather than reading the wrong variable, and
  all 747 `- not found -` placeholder rows are dropped and counted. Every
  positive row fits its ECM's normal pages, pinned over all 5,030 rows with
  zero violations. See `docs/BUELL_DDFI_RESEARCH.md`.
- **`inspect_checksum_abi`: the MMCS runtime ABI, read as data.** What a
  host would learn from `MMCSGetChecksumPluginInfo` and the debug half of
  `MMCSGetChecksumInfo` — identity block, the four calculator-mode titles
  with descriptions, the `checksum.log` path and row format, the
  WIN32-facility HRESULTs and the two struct sizes the calculator
  pre-checks — recovered from the PE32 bytes without loading the DLL, with
  the per-plugin facts pinned for all eleven vendored MTX plug-ins and
  absent facts reported empty. Nothing is executed; the ABI itself stays
  unimplemented. See `docs/TUNERPRO_GAPS.md` §11.
- **The GuzziDiag writers' checksum algorithms, recovered per family.** The
  closed suite has been shipping in `vendor/guzzidiag/tools/` all along - 23
  archives, each a single PE32 executable - so the question
  [the target list](docs/REVERSE_ENGINEERING_TARGETS.md) put first ("does
  Writer recompute the checksum?") turned out to be answerable here, without
  the owner's machine. It does, and differently in each writer:
  `IAW7SMWriter V0.08` stamps a little-endian 16-bit word sum over
  `0x6000`-`0x7FFF` plus `0x18000`-`0xAFFFF`, decremented by one, at `0x8FF9A`
  with `0xFFFF - sum` at `0x8FF9C`; `IAW5xWriter V0.24` sums bytes
  `0x4000`-`0x3FFFD` or `0x4000`-`0x4FFFD` and sends the value in the program
  frame; `IAWMIUG3Writer V0.06` sums `0x20000`-`0x7FFFF` the same way; and
  `IAW15xWriter V0.27` uses a big-endian word sum at `0xBFFE`, printing
  "Checksum corrected" when it repairs one - that last one is recorded but
  deliberately not implemented, because its range did not survive a second
  reading, and a verifier that can reject a good image is worse than none.
  `ecu_image_checksums.py` gains
  `verify_marelli_7sm` + `repair_marelli_7sm` (the only two-place family) and
  report-only `verify_marelli_5x` / `verify_marelli_miug3`, which compute the
  transmitted value and deliberately return no `ok` verdict because no file
  field holds it. `tests/test_marelli_checksums.py` pins every window,
  including the skipped `0x8000`-`0x17FFF` gap and the fact that the checksum
  words never contribute to their own sum.
- [GuzziDiag binary analysis](docs/GUZZIDIAG_BINARY_ANALYSIS.md): the derived
  algorithms with a code address for each claim, the recovered K-line service
  bytes per writer (`1A`/`20`/`81`/`83`/`27`/`31 C4`/`31 C5`/`36`/`37`), the
  shared 8-step upload transform and its 8-byte magic, and the CAN-era stack.
  It also records what is *not* confirmed - the range boundaries are read from
  `cmp` immediates and loop bounds, so a stock read can still falsify them.
- **MIU G4 and 11MP now name their transport.** `GuzziCanDiag V0.02` is the
  only published tool that talks to these two families, and it is an ELM/STN
  command generator: `ATZ`, `ATE 0`, `ATSP 6`, `ATSH 7A0`, `ATCRA 7A8`, with
  `STP 33` on STN adapters and `ATP2 33` on Vgate. ELM protocol 6 is ISO
  9141-2, **not** ISO 15765-4 - which is why every previous attempt to infer
  ISO-TP addressing failed. The application is KWP2000 (`22`/`2E` by local
  identifier, `31` routine control, `30`/`2F` input-output control, `14`/`18`/
  `19` DTC) with local identifiers `0x30`-`0xA1`. Both catalog entries keep
  `physical_supported: false`, but now for a stated reason: no memory service
  and no scalings, rather than an unknown transport.
- **The reverse-engineering working papers are in the tree, and their checks
  now run in CI.** [docs/re/guzzidiag/](docs/re/guzzidiag/README.md) keeps what the
  analysis above was derived from: one `rea inspect-with-objdump` record for
  each of the 21 analysed executables, the canonicalized evidence bundle, the
  recovered codecs as standalone documented Python (`iaw_codecs.py`), and 16
  checks pinning every window, the upload transform and the complement rule. Two
  recovered things live *only* there: the shared 8-step upload transform, which
  nothing in the app uses yet, and the 15x candidate rule, which is deliberately
  not implemented above. `docs/re/` sits outside pytest's `testpaths`, so
  `tests/test_guzzidiag_codecs.py` collects those 16 checks into the suite
  without moving or duplicating them - and asserts the count, because a gate
  that can narrow silently is not a gate.
- **TunerPro plug-in and `.adx` inspection, read as data.**
  `guzzionboard/tunerpro.py` parses a PE32 export directory without loading the
  DLL, and reads a TunerPro `.adx` acquisition definition - which is not `.xdf`
  and is not treated as one. All eleven DLLs in the vendored
  `MTX-TPPlugins_Pack_u1J2.zip` present the same four `MMCS*` exports under the
  internal name `TPChecksumPlugin.dll`, cross-checked against `objdump -p` and
  `strings`; `tests/test_tunerpro_plugins.py` pins that against the pack when it
  is present and against a synthetic PE when it is not, and covers the module
  completely. PE32+ images are refused by name rather than misread at the PE32
  data-directory offset, and a truncated file names the field that ran off the
  end instead of raising `struct.error`. `calculate_sum10` implements **only**
  the accumulate step of a SUM checksum - a masked byte-range sum - and takes no
  storage address and no byte order, because whether the stored field is
  excluded from its own sum was not confirmed for TunerPro's `SUM1.0`, and a sum
  that silently includes its own stored field is wrong for every region that
  contains it. See [TunerPro gaps](docs/TUNERPRO_GAPS.md) §11. Nothing imports
  the module yet: it is inspection groundwork, not a checksum provider, and it
  makes no image flashable.

### Security

- **The console server binds loopback by default.** `serve()` used `0.0.0.0`,
  so `python -m guzzionboard.server` published an unauthenticated API that can
  drive a connected motorcycle to every machine on the network. Pass `--host`
  to widen it; the startup banner now says plainly what that exposes.
- **A malformed `Origin` header is refused instead of crashing the request.**
  `Origin: http://127.0.0.1:abc/` raised `ValueError` out of the guard (a 500 and
  a traceback per request) rather than returning 403.
- **Small-order Ed25519 public keys are rejected.** The identity point and the
  other cofactor-8 encodings decoded as valid keys, and under the identity key
  a signature verifies for *any* message. `is_public_key` now decodes the point
  rather than checking its length.
- **SecurityAccess key plugins no longer run in the app process.** They were
  `exec_module`-ed into the server, with full access to the session log, the
  filesystem and the network. They now run in a fresh interpreter with resource
  limits and an audit hook (`guzzionboard/key_worker.py`), fingerprinted at load
  and re-checked before every use.
- **Session routes resolve symlinks.** A link inside the session directory
  could read any file the process could read; the parent check is now on
  resolved paths.
- **An unexpected failure no longer echoes internal detail** in the 500 body.
- **XDF equations are no longer evaluated with `eval`.** They are parsed and
  walked against a fixed arithmetic table, so a hole in the allowlist regex is
  no longer code execution.
- **A non-loopback bind is no longer an anonymous API.** It minted nothing, so
  `--host 0.0.0.0` published routes that pulse actuators and read ECU memory to
  every device on the network, protected only by an `Origin` check that no
  non-browser client sends. `guard_for_bind()` now mints a per-launch token (or
  takes `--token`), prints `…?token=…` in the banner, and answers `403` without
  it. The page learns it from that URL, keeps it for the tab and scrubs it from
  the address bar (`TOKEN_BRIDGE_SCRIPT`); `sendBeacon` URLs get it too.
- **The workstation cannot be framed.** Every response now carries
  `X-Frame-Options: DENY`, `Content-Security-Policy: frame-ancestors 'none'`,
  `Referrer-Policy: no-referrer` and `nosniff`. The Origin check stops
  cross-origin *calls*; it cannot stop clickjacking, because a framed page makes
  same-origin calls - and this API can energise actuators and clear faults.
- **`HEAD /api/*` is `405`, not a request.** `do_HEAD` forwarded to `do_GET`, so
  `HEAD /api/live` performed a polling sweep and wrote frames into the session
  log; `HEAD` is sent by prefetchers, monitoring probes and antivirus scanners.
- **CSV exports cannot become spreadsheet formulas.** A cell starting with `=`,
  `+`, `-`, `@`, TAB or CR is prefixed with an apostrophe in
  `guzzionboard/csvsafe.py` and in `web/app.js` (numbers keep their sign).
  Channel names and fault text can come from third-party tables.
- **A protocol-update fetch refuses an HTTPS→HTTP redirect.** `urllib` follows
  it silently, moving the fetch onto cleartext; there is no reason to accept it.

### Changed

- **The TunerPro plug-in ABI findings are marked validated against
  TunerPro's own binaries.** The MMCS ABI contract, the eleven-plugin census
  and the `XDFTABLE flags` round-trip no-op were read directly out of
  TunerPro's shipped plug-in DLLs and executables — the artifacts TunerPro
  itself loads and field-uses — cross-checked with `objdump`/`strings` and
  pinned by tests. Per the project owner's policy (2026-12-04), that counts
  as validation; `tunerpro.VALIDATION` records the basis and the docs say so.
  The policy does not invent what was never recovered: `SUM1.0`'s
  stored-field exclusion and byte order, the `TPCreatePlugin` factory ABI and
  the meaning of the `flags` bits stay unconfirmed, and `calculate_sum10`
  still implements only the accumulate step with no checksum verdict.
- **The EcmSpy decodes are marked validated by source-application field
  use.** The frame and EEPROM tables are EcmSpy's own database content,
  field-used by EcmSpy and by the EcmDroid/XBTune lineage that reads the
  same conventions; per the project owner's policy (2026-12-04), data
  verified in the source applications counts as validated. Both decode
  blocks now carry a `validation` field naming that basis, the Buell panel
  prints it, and the operation footer no longer implies the tables
  themselves are unverified: GuzziOnBoard's serial transport integration
  remains synthetic-tested, and a decode is still a reading aid, not a
  fitment claim, checksum result or flash authorization.
- **The workstation chrome is decluttered.** The hosted-demo disclosure is
  now one honest line that is always visible ("nothing here connects to real
  hardware") with the full detail behind a labelled, remembered toggle; the
  per-view simulation notes keep their bold headline and fold the long tail
  the same way. Views that need a session (Overview, Live data, Fault codes,
  Service actions, Guided tests) show a single "No ECU session open" strip
  with an Open Garage button instead of a screen of inert panels, and it
  disappears the moment a session opens. The Tools quick-jump shows two tidy
  rows with an explicit "Show all N tools" toggle instead of a clipped inner
  scrollbar, the Garage selection guidance folds to one line plus a details
  element, the context bar stays sticky while long views scroll, a back-to-top
  control appears after real scrolling, and narrow layouts get two rows of
  chrome instead of four. No disclosure was removed — only folded.
- Session recording is thread-safe, and sessions are pruned (200 files / 90
  days) so a long-lived install cannot fill the disk.
- `JobRunner` publishes job state under its lock, so a progress write from the
  job thread and a read from the HTTP handler can no longer tear the dict.
- The Host/Origin/token policy moved to `guzzionboard/http_policy.py`, so the
  question "what may reach this API?" is one 149-line file rather than a
  section of the 2,900-line server. `server` re-exports every public name.
- Key plugins and checksum plugins share one isolated worker. A frozen build
  can only ship one console helper, so the previous split would have made key
  plugins unavailable in every installed build.
- `applied.json`, the applied pack and the revocation list are published
  atomically, so a crash mid-write cannot leave an unreadable overlay.
- A read confirmation the relay can never accept is quarantined
  (`*.rejected`) instead of blocking every later report at the head of the
  outbox.
- The hosted demo answers the desktop, J2534, bus-sniffing and research-export
  routes with a specific refusal instead of "no route"; a route-parity test now
  fails when a server route is added without a demo answer.
- The demo snapshot is cached normally instead of refetched on every visit.
- `desktop.log` rotates at 2 MiB.
- **`pip install` now ships the UI.** `web/` lives at the repository root (it is
  also the static site), which a wheel cannot reach; `setup.py` copies it into
  `guzzionboard/web/` at build time and `resources.web_root()` already looked
  there. The wheel used to answer `404` on `/` with every API route working, and
  `--selftest` reported "4 of 25 checks failed". CI now builds the wheel,
  installs it into a clean environment and runs the self-test.
- **A torn session file is listed and readable.** `SessionLog.read_tolerant()`
  skips unparseable lines and reports the count; `/api/sessions`, `/events` and
  `/replay` carry `partial` and `corrupt_lines`, and the UI says so. One bad
  byte used to hide the whole recording behind a 404/500. The strict reader is
  kept for comparison and confirmation, which must not guess.
- **Replay decodes with the definition the recording names.** A Griso recording
  replayed while a V85 TT was selected re-derived channels from the wrong
  family; the answer now carries `definition: {recorded, used, matched,
  warning}`.
- **Static assets are revalidated instead of refetched**, with `ETag`,
  `Last-Modified` and gzip above 1 KiB: a reload is one `304` per file and the
  first load is ~4x smaller (`app.js` 390 KiB → 100 KiB).
- **`Api` state is guarded by one `RLock`.** `ThreadingHTTPServer` runs every
  request on its own thread and the page overlaps requests by design; the
  analyzer, the programming service and the active procedure run were
  read-modify-written without it.
- **`FirmwareImage.save()` publishes atomically and re-hashes the result.** A
  plain `write_bytes` leaves a truncated dump beside a sidecar asserting a hash
  the file does not have; a dump that does not verify now refuses to get one.
- **`catalog.summary()` reports open-ended coverage up to the current year**
  instead of a pinned `2026`, and `tuning.build_tune()` uses
  `resources.unique_path()` instead of an `exists()`-then-write race.
- The start-up banner flushes, so the URL (and a LAN token) is visible under
  systemd/nohup instead of buffered until exit.

### Added

- **A definition that labels a checksum now says where it lives, and the build
  says it cannot compute it.** `XdfFile.checksum_declarations()` reads items an
  author titled "checksum", carries their address, width and description, and
  pairs a "... complement" item with the record one element width before it.
  The 7SM definitions point at their calibration checksums this way -
  `0x8FF9A`/`0x8FF9C`, `0x8FF9E`/`0x8FFA0`, `0x8FFE2`/`0x8FFE4`, each 16-bit,
  each with the definition's own "addition of both must add up to FFFFh" rule -
  while declaring no `<XDFCHECKSUM>` region, which the app had no message for.
  The tuning plan now names those records and says the built image's value was
  not recomputed and is unverified, where it used to say "No XDF calibration
  checksum was declared"; the build preview shows the same warning before a
  plan is accepted. The definition audit reports the addresses too.
- [Reverse engineering targets](docs/REVERSE_ENGINEERING_TARGETS.md): what is
  left to reverse engineer, measured against the 128 bundled definitions, with
  the honest verdicts - the format surface and the four oracles are exhausted,
  and the one high-value target (the Marelli 7SM/5AM/MIU G3 checksum) needs a
  single stock read that the repository will never contain. It also corrects a
  claim in [checksum and decoder evidence](docs/CHECKSUM_AND_DECODER_EVIDENCE.md)
  that 42 Guzzi/Aprilia definitions declared checksum titles; five do. The same
  document now reviews [REA](https://github.com/morluto/rea)'s six skills, which
  moves three closed binaries - TunerPro, GuzziDiag Writer, GuzziDiag - from
  "closed" to "analysable by its owner", and puts one question ahead of the
  checksum work: whether Writer recomputes the checksum itself, since that
  decides whether our gap is validation or flashability. Nothing in REA was run
  here; the document says exactly why (Node too old, no engine, no binary, no
  reachable vendor page) rather than implying a result.
- `docs/TUNERPRO_GAPS.md`: the XDF format surface checked against four
  independent consumers (RomRaider's TunerPro XDF import layer,
  jtownson/xdfbinext, TracqiTechnology/MxT) and against the 128 bundled
  definitions, with every gap marked fixed, latent, ignored-on-purpose or
  unknown - including a `mmedtypeflags` bit `0x02` scare that the four sources
  settled in our favour, and a survey of the repos worth mining next (and the
  ones that are not).
- The unsupported-equation reason now names what an equation asks for that a
  cell cannot supply (`Spark Trim Engine Temperatur B5D7` in
  `15M_GuzziDiag_V2.32.xdf` declares a variable `y`, and calls `if(...)`), so a
  reader can tell an authoring error from a parser gap.
- `XdfFile.checksum_regions`: the declared contents of an `<XDFCHECKSUM>`
  region (plugin module id, covered range, store address, store size bits,
  calculation method), carried as written. See `docs/XDF_LIBRARY.md`.
- `docs/API.md`, generated from the live route table and kept in sync by a test.
- `CONTRIBUTING.md`, `SECURITY.md`, this changelog, and a documentation index.
- `tests/test_trust_boundary.py`: the manifest validator, relay authentication
  and refusal paths tested directly rather than incidentally.
- Accessibility: focus is never removed without a visible replacement,
  map cells and editors carry spoken labels, and motion respects
  `prefers-reduced-motion`.
- CI: Python 3.11/3.12/3.13, `ruff`, coverage, the desktop Playwright gate and a
  demo-parity job. Now also: `node --check` over every `web/*.js`, a wheel job
  that installs the built wheel and runs `--selftest`, and a coverage ratchet
  (`coverage report --fail-under=86`).
- `docs/FRONTEND.md`, `docs/SESSION_FILES.md`, `docs/CATALOG_SCHEMA.md` and
  `docs/TROUBLESHOOTING.md`.
- `tests/test_http_hardening.py` (HEAD, headers, conditional requests, LAN
  token), `tests/test_session_resilience.py`, `tests/test_session_api.py`,
  `tests/test_ack_parity.py` (the acknowledgement text the page types back must
  be the server's), `tests/test_web_sources.py` (the page's script list),
  `tests/test_checksum_provider_contract.py`, `tests/test_recommendations.py`,
  `tests/test_optional_deps.py` and `tests/test_golden_transcript.py` (a pinned
  fast-init/start-communication/identify exchange, byte for byte).

### Fixed

- **The live trace reported three different failures as one.** When a mapped
  table produced no position, the status said the value was "outside their
  defined axes" - even when the axis labels were not numbers (a static `LABEL`
  axis, an empty label) or were not monotonic, cases where the value was never
  the problem and re-checking it fixes nothing. `web/axis-weights.js` answers
  with a status (`exact`, `between`, `outside`, `non-numeric`, `unordered`)
  and the status line names each cause with its count, quoting the offending
  label for the non-numeric case. Labels are parsed as plain decimals only, so
  `""` and `"0x10"` cannot become breakpoints nobody wrote, and a non-monotonic
  axis refuses to interpolate instead of picking one of several pairs that
  bracket the value. Exactly-on and weighted cells render as before.
- **The declared XDF format was never read.** The library spans formats `1.50`
  (44 files), `1.60` (70), `1.70` (13) and `1.80` (1), and the attribute was
  ignored. Measuring it shows the format decides the address-shift dialect:
  every `1.50` file writes `<baseoffset>` as text and every later one writes
  `<BASEOFFSET offset subtract/>`, with no exceptions. The definition audit now
  reports the pairing it read, and warns - without refusing - when a file
  declares a format this app has no evidence for.
- **An item's element width did not inherit `<DEFAULTS datasizeinbits>`.** The
  parser defaulted a missing `mmedelementsizebits` to 8 bits; TunerPro
  inherits the file's declared width, and so do all three independent readers
  checked (`docs/TUNERPRO_GAPS.md`). No bundled definition omits the
  attribute, so nothing in the library was misread - but a user definition
  that relied on the default would have had every item read at a fraction of
  its width, and a write would have left the remaining bytes untouched.
- **An axis with both its own breakpoints and a linked legend reported
  neither.** 180 bundled axes link a legend *and* declare their own address.
  The axis data still wins - it is what the map stores and writes - but the
  ignored legend used to vanish from the payload; `axes.x.legend` /
  `axes.y.legend` now carry `applied: 0` and a reason naming both addresses,
  and the definition audit reports the 74 axes whose two sources are genuinely
  different addresses as an `axis-legend` warning. Where the legend's data is
  the axis' own bytes (106 axes) nothing is reported.
- **An unreadable XDF item did not say what was missing, and the audit did not
  mention it at all.** Twenty-two bundled items carry an `<EMBEDDEDDATA>`
  element with no `mmedaddress`; the parser reported all of them as "no
  embedded data", which sends a maintainer looking for a missing element that
  is right there. It now names the absent `mmedaddress` (or the absent element,
  or the absent z axis), and `validate-definition` reports every dropped item as
  a warning - previously a definition missing two tables validated as
  "structurally usable" with no indication that anything was dropped.
- **Eight tables in the CBR1000RR 2012 US definition could not be edited.**
  `honda/CBR1000RR_2012_US.xdf` gives eight different Cyl tables the declared
  id `0x3268`, so rendering handed out that id eight times: an edit by id
  answered `no table with id or title '0x3268'` and an edit by title answered
  `'Cyl2' names 4 tables; use the item's id` — which was the ambiguous one.
  A duplicated declared id now carries the item's own address
  (`0x3268@0x3AE0E`), and an ambiguous id - or an ambiguous title - names the
  ids that do resolve instead of failing obscurely. The audit reports the
  shared id as a warning. The browser parser disambiguates and answers
  identically.
- **The definition audit said a checksum was declared, not where.** Only
  `honda/CBR1000RR_2012_US.xdf` carries an `<XDFCHECKSUM><REGION>`; its
  `storeaddress`/`dataend` and the adapted HondaECU provider's offset and image
  size are now cross-checked by a test, and the audit reports the declared
  location while stating that a matching name does not prove a provider writes
  there. `POST /api/maps/validate-definition` gains `declared_regions`.
- **The GuzziDiag 16M, P7 and P8 definitions read the wrong addresses.** Those
  three files declare their address shift in the older text form
  (`<baseoffset>-32768</baseoffset>`), which only the v5 attribute form was
  read, so every table address sat outside the `size="0x8000"` / `0x4000`
  region the same file declares: the definition audit reported a fatal
  `region-bounds` finding per table, and rendering worked only when the
  image-size heuristic happened to guess the same shift. Both forms are now
  read, in `maps.py` and in the browser's `demo-lab.js` port, and
  `docs/XDF_LIBRARY.md` records which files depend on it.
- **A failed equation no longer blamed the address base.** Every render error
  ended with "outside this N-byte image … pass `address_base=0x4000`", including
  definition faults such as the 16M `15000000 / X` rev-limit scaling, which has
  no value at a zero cell. Only an out-of-image read now carries the address
  advice; an equation or layout fault reports its own reason.

- **Four of the seven offered offline CAN decoders failed on use.** The capture
  panel listed Kawasaki KDS3, KTM 690, Triumph and Zero SR battery decoders, but
  the server's decoder allowlist only named Ducati, Harley and Yamaha, so picking
  one answered "unknown offline telemetry decoder". The allowlist is now an
  `OFFLINE_DECODERS` table that both validates and dispatches, and a test pins it
  against the `<option>` list so the two cannot drift again.
- **A client that disconnects mid-response no longer logs a traceback.** Writing
  to a closed socket raised `BrokenPipeError` out of the handler; it is now
  treated as the end of that connection.

## [0.4.2]

The previously released state. See the git history and the release notes.
