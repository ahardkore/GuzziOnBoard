# GuzziOnBoard

**A multi-brand motorcycle diagnostics, calibration research and workshop workstation.**

GuzziOnBoard brings a motorcycle garage, diagnostic sessions, ECU map tools and
workshop utilities into one open-source application. It started with Moto Guzzi
and now includes information and workflows for other makes, including Ducati,
Aprilia, Honda, Kawasaki, Triumph, Suzuki, BMW and Harley-Davidson. Coverage is
specific to the ECU, software and operation—not a promise of full support for
every motorcycle from those manufacturers.

[Try the browser demo](https://ahardkore.github.io/GuzziOnBoard/web/index.html) ·
[Visit the project site](https://ahardkore.github.io/GuzziOnBoard/) ·
[Desktop releases](https://github.com/ahardkore/GuzziOnBoard/releases) ·
[Documentation](#documentation)

> **Know the limits before connecting.** The hosted demo is simulated and
> cannot connect to a motorcycle. GuzziOnBoard's hardware integrations have
> not been validated by this project on a physical motorcycle. A supported
> source, a catalog entry or a matching identifier is not proof of compatibility.
> The standard physical ECU flashing path is blocked pending evidence and bench
> confirmation. Separate experimental Buell DDFI, Harley Delphi and rusEFI Tools workflows
> can send writes under explicit confirmation; they are not physically validated
> and can alter an ECU. No OEM firmware is included.

Honda source-scoped research reads, automatic candidate XDF review and offline checksum-copy review are described in [Honda VFR research](docs/HONDA_VFR_RESEARCH.md). GuzziOnBoard has synthetic tests only; no Honda flash writing or recovery is implemented.

## What you can do

- **Explore diagnostics:** select a motorcycle or ECU profile, review the
  evidence and available capabilities, and use supported identification, live
  data, fault or service workflows where the selected profile permits them.
- **Practice without a bike:** use the simulator for diagnostics, fault
  injection, guided tests and a simulated backup/write/verify cycle. The
  hosted workstation runs in the browser with labelled virtual fixtures and
  offers no real-bike transport.
- **Review calibration data:** render and compare bundled or user-supplied
  TunerPro XDF definitions, inspect maps, stage edits, visualize tables and
  analyze logs. Research-only definitions allow preview but block image builds.
  Building an offline file is not the same as writing an ECU.
- **Cross-reference ECU families:** browse model/year entries sharing a catalog
  profile across makes, and source-labelled XDF families, without assuming the
  exact part number or calibration is interchangeable.
- **Investigate ECU numbers:** compare part, hardware and software identifiers
  against a small attributed reference set or a local list. Optional
  MotoBinFiles search links open only when requested; no ECU image is uploaded
  by GuzziOnBoard.
- **Work with captures and records:** inspect CAN and K-Line captures, use
  offline multi-brand decoders, record and compare sessions, and produce
  reports. Workshop tools include service-interval arithmetic, manual-text
  search, gearing, log conversion and a bench signal generator.
- **Find a tool by brand:** the Tools bench groups modules by manufacturer —
  General tools that suit any motorcycle, then Aprilia, Bajaj, BMW, Buell,
  CFMoto, Ducati, Harley-Davidson, Honda, Husqvarna, Indian, Kawasaki, KTM,
  Moto Guzzi, Suzuki, Triumph and Yamaha, plus aftermarket entries for BRT
  Juken, Dynojet and rusEFI. A Brand dropdown narrows the bench, brand and category
  filters combine with the search box, and the same grouping drives the Help
  center's tool directory.
- **Check a file before you trust it:** a checksum workbench finds and repairs a
  stored checksum in a copy of an image, a ROM entropy map shows where the
  tables are, an XDF library finder searches all 128 bundled definitions by
  table, unit or address, a wideband lab converts logged volts to AFR and
  lambda against the controller's own curve, and a J1939/ISO-TP frame lab
  decodes captures and composes KWP2000 requests. All five work offline.
- **Bring your own files:** import TunerStudio/MegaLogViewer `.mlg` logs, read a
  Vector `.dbc` and decode a capture against it, decode OBD-II live data, trouble
  codes and the VIN from an ELM327 transcript or candump capture, and compare two
  tunes constant by constant and cell by cell.
- **Use the desktop or browser interface:** the installed desktop shell and
  local browser workstation share the same application. The static hosted
  demo is useful for exploring the interface without installation.
- **Look anything up in the program:** the Help & guides workspace documents
  every tool, wire protocol, ECU family, checksum concept and workshop
  workflow. `Ctrl`/`Cmd`+`K` searches all of it plus every panel, menu command,
  catalog ECU and bundled XDF, and every article has a `#help/...` permalink.

## Coverage: what is and isn't enabled

| Area | Current scope |
| --- | --- |
| Marelli profiles | A catalog of Moto Guzzi and selected Ducati/Aprilia applications, with capability and confidence gates. The 5AM flash path can be explicitly session-authorized against its reviewed 5am_util contract without a local bench prerequisite. Fresh stable-identity, exact-zero RPM and battery-voltage preflights, compatible image, backup and per-write gates remain. Default readback is partial, so it cannot certify a complete write; GuzziOnBoard hardware-test status remains false. See [source-backed tuning](docs/SOURCE_BACKED_TUNING.md) and the [5AM completion ledger](docs/5AM_COMPLETION.md). |
| Kawasaki, Suzuki and Triumph | Source-informed read-only paths for the 2006 Kawasaki ER-6n, 2012 Versys 650, 2011 Suzuki GSX-R600, a raw snapshot attempt for the 2004 GSX-R1000, Ninja 7 Hybrid 2024+ (CAN), and 2012 Triumph Daytona 675. Another 37 source-listed Kawasaki model labels can attempt raw KDS reads; compatibility is not guaranteed. Sensor interpretations can be uncertain; the GuzziOnBoard integrations have synthetic tests, not physical validation. |
| Kawasaki ZX-6R and 650 | 2024–2026 ZX-6R (636), 2023–2026 Ninja 650 and Z650 research entries and source-labelled ECU-number leads. The Z650 vendor year descriptions conflict. No live diagnostics or flashing are enabled for these entries. |
| Harley-Davidson | Read-only J1850/ELM327 and Delphi CAN identity/raw-DID research profiles; 121 J1850 and 80 CAN source-listed Harley model labels can select those attempts from Garage, plus offline J1850 and best-effort HDLAN capture analysis. Linux SocketCAN can also observe source-scoped Harley HDLAN broadcasts without application CAN transmissions. These diagnostic integrations do not provide fault clearing, memory reading or flashing. A separate experimental Tools panel can use one source-scoped Delphi CAN tune or calibration read to automatically save a research original and open review for a 16 KiB tune write, using a user-supplied authorized authentication capture. It does not re-read the original immediately before writing; checksum, recovery and universal fitment are unknown. Authentication itself sends an opaque download and may alter ECU state. All of these live integrations have synthetic tests only, not hardware testing. Delphi user-XDF research edits are not checksum-verified or flash-ready. |
| Honda | A source-listed PGM-FI K-Line read-only attempt for 76 Honda model labels (tables and compatibility vary; no hardware validation); source-scoped, synthetic-tested live data for the 2005 CBR600RR and an ECU-only CB500F DashBle option (source year/ECU unspecified), with unverified raw ECM ID candidates. An explicitly confirmed experimental ECU-only image-read attempt covers 60 source-derived Honda ECM ID candidates, but has no hardware validation and cannot create a verified backup; other Honda profiles use offline K-Line response decoding and XDF research. Nine narrowly scoped offline checksum builders cover exact source-image/XDF pairs for the CBR1000RR A01 and MEL adaptations, CB500/CBR500R MGZ-A03 and MJW, CRF110F KYK-D12, MSX125 K26-911/B13/C31 and Z125M K0F-A01; readiness names the provider that claims a definition's declared checksum. The MGZ byte order is inferred; none of these builders identifies an ECU or enables flashing. |
| Aftermarket rusEFI | Experimental Tools workflow for one settings-page read, review of an externally edited same-size copy, and separately confirmed RAM write and burn using a matching supported rusEFI INI. This is not stock Harley Delphi or full firmware flashing; it does not decode INI maps, check RPM or prove persistent flash. Synthetic tests only; see [rusEFI research](docs/RUSEFI_AND_POWERVISION_RESEARCH.md). |
| BikeStudio fitment reference | Garage includes an offline, source-linked partial index of 260 Honda/Yamaha ECU part listings and sixteen reference-only model labels, with an optional public model lookup in the local app (synthetic-tested only; live connection not verified). Source years, markets and displacement may be inconsistent; these entries do not imply a shared ECU family, live diagnostics or programming. [Details and source links](docs/BIKESTUDIO_REFERENCE.md). |
| Ducati broadcast observation | A bounded receive-only Linux SocketCAN observer uses existing Ducati Mitsubishi source mappings for the Panigale, Multistrada 1200 and Diavel models named by that source. No diagnostic requests, identification, memory or flashing; synthetic-tested only. |
| Other research | A source-scoped Linux Yamaha MT-03 660 (2010) K-Line dashboard-stream observer is live receive-only. Selected Suzuki and BMW capture decoders, CFMoto checksum inspection, and Yamaha MT and Bajaj RS200 checksum-corrected copies are offline research—not universal diagnostic or tuning support. These integrations have only synthetic tests in this project and do not authorize flashing. |
| CAN and J2534 | Passive capture analysis and virtual CAN rehearsal are available. An opt-in ECU-only generic OBD-II 11-bit CAN profile reads supported standard live PIDs, stored emissions codes and optional Mode 09 VIN/calibration IDs on ECUs that answer it; it is not a vehicle fitment claim and has synthetic/virtual tests only. It cannot read ECU images. Physical MIU G4/11MP sessions remain blocked; J2534 is driver inventory only, not a transport. |

The catalog describes **individual** ECU profiles and their permitted actions.
Vehicle selection, shared ECU families, file sizes and hashes do not by themselves
establish fitment, a safe tune, or permission to program. See
[physical validation](docs/PHYSICAL_VALIDATION.md),
[Harley scope](docs/HARLEY_TUNING.md), and the
[XDF library](docs/XDF_LIBRARY.md) for the details.

## Get started

### Try the browser demo

Open the [hosted workstation](https://ahardkore.github.io/GuzziOnBoard/web/index.html),
select a simulator-supported bike in **Garage**, and connect. The demo runs
locally in the page; its virtual motorcycle, adapter and memory operations are
simulated. Local research tools can process files you choose in the browser.
It cannot communicate with real hardware or run the desktop checksum providers.

### Install the desktop app

Find the available platform builds on the
[releases page](https://github.com/ahardkore/GuzziOnBoard/releases). Releases
may lag the current source branch. Windows, macOS and Linux packaging differ;
Linux builds may open the system browser if a window engine is unavailable.
See [Desktop setup](docs/DESKTOP.md) for installation, exports, troubleshooting
and the installation self-test.

### Run from source

Python 3.11 or newer is required. From a checkout:

```bash
python3 run_server.py
```

Open `http://127.0.0.1:8000`, choose a simulator-supported motorcycle such as
**Moto Guzzi → 2012 → Griso 1200 8V**, and connect in simulator mode. The
server binds to localhost by default.

For the desktop shell or optional hardware transport dependencies:

```bash
python3 -m pip install -e '.[desktop]'   # desktop window, where supported
python3 -m pip install -e '.[hardware]'  # pyserial and python-can
guzzionboard-desktop                     # or: guzzionboard --desktop
guzzionboard-desktop --selftest         # installation check
```

SLCAN USB serial adapters can also be selected for classic CAN in hardware-enabled
desktop builds. Setup and limitations: [EcuBus-Pro research](docs/ECUBUS_PRO_RESEARCH.md).

Intrepid neoVI/ValueCAN is an optional source-run CAN backend; standard desktop
builds do not bundle its runtime. Linux desktop builds can also use an externally
configured Intrepid SocketCAN interface. See [Intrepid hardware](docs/INTREPID_HARDWARE.md)
for setup, licensing and synthetic-test limitations.

Installing hardware dependencies does not enable unsupported protocols or
validate an adapter. Check the exact profile, wiring, operating conditions and
capability gates before connecting.

## Working with maps

In **ECU memory → Maps & tables**, select the applicable definition and a
user-supplied image. Review the displayed fitment, address base, table layout,
unsupported items and checksum requirements before interpreting values. XDF
files are third-party definitions, not firmware; their presence does not prove
they match a particular image. Local XDFs can also be placed in
`~/.guzzionboard/xdfs/`.

The editor supports staged cells, axes, comparisons, portable projects and
review-only log-derived proposals. Where an offline build is allowed, the
workflow requires evidence, a reviewed preview and applicable checksum
handling. Honda's built-in providers are explicitly selected and locked to
specific source images and definitions. Research-only XDFs cannot build
images. None of these steps enables a physical write or validates the tune.
See [XDF library and Honda limitations](docs/XDF_LIBRARY.md),
[checksum providers](docs/CHECKSUM_PLUGINS.md), and
[programming gates](docs/PROGRAMMING.md).

Buell DDFI EEPROM tables decode from the definition's declared rows, columns,
element width and row stride, so a padded map is neither truncated into a scalar
nor given cells it does not own; an import selector that contradicts the file's
own header is refused rather than saved. The [REA Buell integration
handoff](docs/REA_BUELL_INTEGRATION.md) records those fixes, the shared
Python/browser zero-decimal correction and the optional offline evidence
reproduction; none of it authorizes programming or resolves unknown ECU
semantics.

## Safety and privacy

- Do not operate diagnostic or tuning controls while riding. Use suitable
  ventilation, stable power, the correct wiring and qualified supervision.
- Review each capability's evidence and the exact ECU hardware/software; stop
  on unexpected identity, communication, power or checksum results.
- Standard physical flashing is blocked; the separately confirmed experimental
  Buell DDFI EEPROM, Harley Delphi tune-write and rusEFI RAM-write/burn Tools are exceptions, not
  validated flashing workflows. A simulator success does not validate hardware.
  Review their specific warnings, backup limitations and recovery gaps before use.
- Research tools process selected files locally. External links, including
  identifier searches, are optional and send information to the destination
  when opened. Avoid putting VINs or other personal data in search queries.
- Backups, session logs and calibration files may contain sensitive or
  proprietary data. Keep them out of public repositories unless authorized.

## Development and tests

```bash
python3 -m pip install -e '.[hardware,dev]'
python3 -m pytest -q -n auto --dist loadfile
python3 scripts/build_demo_data.py --check

npm ci
npm run test:browser
npm run test:browser:desktop
```

`-n auto --dist loadfile` runs the suite in parallel (about two minutes
instead of four); plain `pytest -q` also works and runs serially. Lint with
`ruff check .` (the rules in `ruff.toml` are a correctness gate, not a style
one).

Run the two Playwright suites sequentially: they share the test-results
folder. After changing catalog data, regenerate the hosted snapshot with
`python3 scripts/build_demo_data.py`. See
[contributing](CONTRIBUTING.md) for what CI checks and why,
[architecture](docs/ARCHITECTURE.md), [desktop packaging](packaging/README.md)
and the [source review](docs/EXTERNAL_MOTORCYCLE_RESEARCH.md).

## Documentation

The full index is [docs/README.md](docs/README.md). The most-used guides:

| Topic | Guide |
| --- | --- |
| Desktop setup and exports | [Desktop application](docs/DESKTOP.md) |
| ECU coverage, evidence and protocols | [Protocol notes](docs/PROTOCOL_NOTES.md) · [Physical validation](docs/PHYSICAL_VALIDATION.md) · [Hosted read sharing](docs/HOSTED_READ_SHARING.md) · [Cloudflare deployment](docs/CLOUDFLARE_DEPLOYMENT.md) |
| XDFs, maps and checksum providers | [XDF library](docs/XDF_LIBRARY.md) · [Checksum plugins](docs/CHECKSUM_PLUGINS.md) |
| ECU number, vehicle research and tuning gaps | [ECU number research](docs/ECU_NUMBER_RESEARCH.md) · [Tuning gaps by family](docs/TUNING_GAPS_BY_FAMILY.md) |
| What can be tuned per make, and what blocks a flash | [Tuning per motorcycle](docs/TUNING_PER_MOTORCYCLE.md) |
| Harley diagnostics and Delphi research | [Harley tuning](docs/HARLEY_TUNING.md) |
| Programming and recovery boundaries | [Programming](docs/PROGRAMMING.md) |
| Workshop utilities and multi-brand sources | [Workshop tools](docs/WORKSHOP_REFERENCE_TOOLS.md) · [External research](docs/EXTERNAL_MOTORCYCLE_RESEARCH.md) · [Source review](docs/EXTERNAL_MOTORCYCLE_RESEARCH.md) |
| Candidate tools, brand and general | [Tool expansion research](docs/TOOL_EXPANSION_RESEARCH.md) |
| Checksum and decoder evidence, with sources and pins | [Checksum & decoder evidence](docs/CHECKSUM_AND_DECODER_EVIDENCE.md) |
| Buell DDFI decode, import identity and the REA research archive | [REA Buell integration](docs/REA_BUELL_INTEGRATION.md) |
| Offline analysis tools (checksums, ROM map, XDF finder, wideband, frames) | [Offline toolkit](docs/OFFLINE_TOOLKIT.md) |
| Log, database, OBD-II and tune-file formats | [Format tools](docs/FORMAT_TOOLS.md) |
| Brand frame decoders (Kawasaki, Suzuki, Triumph, BMW, Ducati, Indian) and IAW image layout | [Brand tools](docs/BRAND_TOOLS.md) |
| KTM / Husqvarna Keihin KMSK16 K-Line decoder, and what its source actually says | [KMSK16 on K-Line](docs/KMSK16_KLINE.md) |
| Injector sizing, dyno correction, fuel blend and lambda | [Bench calculators](docs/BENCH_CALCULATORS.md) |
| In-app help, guides and global search | [Help module](docs/HELP_MODULE.md) |
| Project design and contributions | [Architecture](docs/ARCHITECTURE.md) · [Prior art](docs/PRIOR_ART.md) · [Contributing](CONTRIBUTING.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [Security policy](SECURITY.md) · [Changelog](CHANGELOG.md) |
| The HTTP API, route by route | [API reference](docs/API.md) |

## License and acknowledgements

GuzziOnBoard is licensed under [AGPL-3.0-only](LICENSE). Bundled third-party
code, data and definitions have their own provenance and applicable terms; see
[`LICENSES/`](LICENSES/), [`vendor/`](vendor/) and
[`guzzionboard/xdfs/PROVENANCE.json`](guzzionboard/xdfs/PROVENANCE.json).
Upstream contribution is not required, but applicable source-distribution and
network-use obligations still apply. This independent project is not affiliated
with the motorcycle or ECU manufacturers or the authors of GuzziDiag.


**Suzuki SV650 research:** The desktop includes source-scoped read-only K-Line polling for the 2007 SV650AK7 (candidate sensor conversions) and the 2003–2005 SV650 (raw snapshot only). The upstream AK7 author warns that some conversions are inaccurate; neither integration has been physically tested here. Neither provides ECU memory reading or tuning. See `docs/EXTERNAL_MOTORCYCLE_RESEARCH.md` for sources and limits.

### PowerTRONIC calibration inspection

The **Harley aftermarket .cdat · local tune editor** in Tools provides a fully
local open → inspect → edit → validate → export research-copy loop for aftermarket
files vendor-labelled X440/X440X. It is not stock Harley Delphi tuning. Burning
stays in R-Tune V4; no hardware contact is made by this feature.

Read-only offline `.cdat` inspection is also available through
`python -m guzzionboard inspect-ecu-tune /absolute/path/map.cdat --json`
and the local workstation API. See [format, patch review and limitations](docs/POWERTRONIC_CDAT.md).
Synthetic-tested only; no ECU writes, flashing or fitment verification.

PowerTRONIC and R-Tune names describe format provenance and the vendor workflow;
they are trademarks of their respective owners. No affiliation or endorsement is implied.
