# GuzziOnBoard

An open-source, multi-brand motorcycle diagnostics, calibration-research, and workshop workstation. It runs locally on Python with a zero-dependency standard-library backend and web UI, optionally opens in a native desktop window, or runs as an in-browser simulator demo.

- **Version:** `0.5.0` · **Python:** `>= 3.11` (zero mandatory runtime dependencies) · **License:** [AGPL-3.0-only](LICENSE)
- **Catalog:** **842** vehicle entries across **28** makes (**734** unique make/model names, **1990–2027**), **100** ECU profiles, **798** manufacturer-specific reference DTC labels
- **Calibration & tools:** **130** bundled TunerPro `.xdf` definitions (**4,461** tables) + **2** recovered definitions, **50** standalone workshop tools across **20** brand groups, **40** CLI subcommands, **15** offline CAN capture decoders (plus passive RS-485 and K-Line/J1850 log decoding)
- **Safety:** `flash_open = 0` — physical ECU flashing remains **blocked** across every profile. Python wheels, PyInstaller desktop release bundles, and the static site exclude OEM firmware dumps and standalone executables (four legacy research `.bin` fixture images remain in the source repository strictly for automated checksum verification and are excluded from builds and `.assetsignore`)

> **Safety notice — read before connecting to a motorcycle:**
> GuzziOnBoard's hardware integrations have **not been validated on a physical motorcycle** (they are tested against simulators, synthetic wire frames, and recorded captures). A listed make, model, or matching ECU part number is **not** proof of fitment, pinout, protocol compatibility, or write safety. Physical ECU writing remains blocked. Practice in the simulator first. See [docs/PHYSICAL_WRITE_POLICY.md](docs/PHYSICAL_WRITE_POLICY.md) and [SECURITY.md](SECURITY.md).

---

## Live demo & screenshots

- **Project site & browser demo:** `https://ahardkore.github.io/GuzziOnBoard/` (served from [index.html](index.html), guided tour in [web/tour.html](web/tour.html), interactive workstation demo in [web/index.html](web/index.html))
- **Desktop releases:** `https://github.com/ahardkore/GuzziOnBoard/releases` *(pre-built releases may lag the latest source)*

The hosted browser demo shares the exact workstation UI and catalog snapshot ([web/demo-data.json](web/demo-data.json)), but runs entirely against a virtual motorcycle and ECU in your browser tab — nothing in the hosted demo can connect to hardware or upload local files.

---

## Quick start

### Run from source

```bash
git clone https://github.com/ahardkore/GuzziOnBoard.git
cd GuzziOnBoard
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e .                 # zero runtime deps (Python stdlib only)
guzzionboard --selftest          # verify catalog, UI, API, and worker
guzzionboard                     # starts http://127.0.0.1:8000 (simulator needs no hardware)
```

Open `http://127.0.0.1:8000`, pick a motorcycle in the **Garage**, and connect with the built-in simulator.

### Optional extras

| Extra | Command | What it installs |
| --- | --- | --- |
| Hardware adapters | `pip install -e '.[hardware]'` | `pyserial` (K-Line / serial) and `python-can` (CAN) |
| Native desktop window | `pip install -e '.[desktop]'` | `pywebview` (`guzzionboard --desktop` or `guzzionboard-desktop`) |
| Intrepid ICS hardware | `pip install -e '.[intrepid]'` | `python-ics` (optional `python-can` backend) |
| Development & tests | `pip install -e '.[dev]'` | `pytest`, `pytest-xdist`, `ruff`, `mypy`, etc. |
| Packaging | `pip install -e '.[build]'` | `pyinstaller` (desktop bundle scripts in `scripts/`) |

### Common CLI options

```bash
guzzionboard                     # bind 127.0.0.1:8000, simulator ready
guzzionboard --port 8080         # choose another local port
guzzionboard --desktop           # open in a native window (see guzzionboard-desktop --help)
guzzionboard --no-record         # skip writing session logs to ~/.guzzionboard/sessions
guzzionboard --host 0.0.0.0      # non-loopback binds automatically require & generate a session --token
guzzionboard --selftest          # run installation self-test and exit
guzzionboard --version           # print version (0.5.0)
```

See [docs/DESKTOP.md](docs/DESKTOP.md) for desktop app setup, export folder presets, and packaging details.

---

## What GuzziOnBoard includes

| Area | Highlights |
| --- | --- |
| **Garage & Coverage Matrix** | Brand → year → model selector (842 entries, 28 makes, 1990–2027), manual ECU-profile override, 100-profile coverage matrix with transport/confidence/capability gates, safety checklist, ECU part-number research, and optional offline BikeStudio reference subset (260 listings across 32 Honda/Yamaha model groups). |
| **Diagnostics & Live Data** | Identification, live gauge cluster with polling and plotting, fault-code viewer (plus 798 manufacturer-specific reference DTC labels across Indian, Harley-Davidson J1850, Energica, Kawasaki, Moto Guzzi CARC, Honda, CFMoto, VOTOL EM, and Yamaha), guided procedures, service actions, actuator tests, and session recording/replay/export. |
| **ECU Memory & Tune Research** | TunerPro `.xdf` browser and table editor (130 bundled definitions, 4,461 tables), image comparison/diff, staged edits, log-based proposal review, per-make readiness audit (`guzzionboard.tune_readiness`), and checksum inspection/verification/opt-in repair. Physical flashing remains blocked (`flash_open = 0`). |
| **Bus Discovery & Log Decoding** | Passive CAN / K-Line / J1850 / RS-485 capture inspection, bus discovery, and 15 registered offline CAN decoders plus `surron_light_bee_rs485` — zero frames transmitted to the bike. |
| **Workshop Tools Bench (50 tools)** | Standalone utilities organized across 20 brand groups (`General` 26, `Harley-Davidson` 5, `Honda` 2, plus 17 brand/aftermarket groups) with category tabs, search, brand filter, collapsible brand accordions, active-bike quick filter, and persistent Single-Tool Focus mode. |
| **Built-in Help & Equipment Guide** | Offline searchable help center with spotlight search and deep links straight into tools/panels (see [docs/HELP_MODULE.md](docs/HELP_MODULE.md)), plus a neutral in-app hardware/adapter/lead checklist. |

---

## Coverage: what is and isn't enabled

GuzziOnBoard started with Moto Guzzi and now catalogs **28 makes**. What you can actually run depends on the **exact ECU profile**, its **confidence tier**, and whether a **hardware transport** is enabled — every profile stays gated unless evidence exists.

- **Tunable offline (14 makes, 449 models routed to an editable family; 55 named by a definition; 4 covered by applicability):** Aprilia, Buell, Ducati, GasGas, Gilera, Honda, Malaguti, Moto Guzzi, Moto Morini, Piaggio, Scomadi, Suzuki *(authored-only definitions)*, Vespa, Yamaha *(authored-only definitions)*.
- **Startable in tune readiness (16 makes):** the 14 above plus BMW Motorrad and Husqvarna.
- **Physical flashing open (`flash_open`):** **`0`** across all 89 tune-readiness profiles (100 catalog ECU profiles). Only `5am` is listed as a `source_authorizable_profiles` candidate, and hardware writes remain blocked until validated.
- **Unrouted makes:** `0` · **Orphan definitions:** `0`.

| Make | Catalog entries | Readiness profiles | Offline tunable | Notes |
| --- | ---: | ---: | :---: | --- |
| Aprilia | 21 | 5 | Yes | IAW 15P / 5AM / 7SM / MIU G3 definitions & research |
| BMW Motorrad | 11 | 2 | No *(startable)* | Offline K25 11-bit CAN capture decoder (`bmw_r1200gs_k25_can`) |
| Benelli | 8 | 2 | No | Offline Walbro ECUA-1 `.hex` CLI (`walbro-hex`) & research |
| Buell | 2 | 1 | Yes | DDFI / DDFI-2 / DDFI-3 serial & EEPROM research |
| CFMoto | 3 | 2 | No | Bosch MSE6/MSE8 & 450MT offline CAN decoder + 42 candidate DTCs |
| Ducati | 50 | 4 | Yes | Marelli families + offline Panigale Mitsubishi CAN decoder |
| Energica | 1 | 1 | No | Electric; offline BMS/VCU CAN decoder + 154 DTC labels |
| GasGas | 5 | 2 | Yes | Shared Continental M3C / Keihin families |
| Gilera | 5 | 3 | Yes | Shared Piaggio Group Marelli families |
| Harley-Davidson | 170 | 3 | No | Read-only J1850 path, offline HDLAN CAN decoder, Delphi/Centurion tools |
| Honda | 214 | 27 | Yes | PGM-FI / Shindengen / 17 Keihin offline CLI modules + 32 DTC labels |
| Husqvarna | 6 | 3 | No *(startable)* | Keihin KMSK16 KWP2000 & Continental M3C TPI research |
| Indian | 1 | 1 | No | Offline Springfield/TS111 J1939 CAN decoder + 264 SPN/FMI DTCs |
| KTM | 13 | 4 | No | KMSK16, M3C TPI, offline 690 & 1390 CAN decoders, `ktm-hex` CLI |
| Kawasaki | 47 | 9 | No | KDS K-Line research, Ninja 7 Hybrid KWP-on-CAN, offline KDS3 & Ninja 7 CAN decoders + 54 DFI/ABS DTCs |
| Malaguti | 2 | 1 | Yes | Shared Marelli family |
| Mash | 1 | 1 | No | Research / catalog entry (Delphi MT05 tooling available offline) |
| Moto Guzzi | 82 | 10 | Yes | Core Marelli 15M/15RC/5AM/7SM/MIU/11MP catalog (11MP physical blocked) |
| Moto Morini | 6 | 1 | Yes | Shared Marelli family |
| Piaggio | 10 | 3 | Yes | Shared Marelli families |
| Royal Enfield | 3 | 1 | No | Research / catalog entries |
| Scomadi | 1 | 1 | Yes | Shared Marelli family |
| Sur-Ron | 1 | 1 | No | Electric; passive Light Bee RS-485 decoder (`surron_light_bee_rs485`) |
| Suzuki | 20 | 11 | Yes *(authored-only)* | SDS K-Line research + Denso M32R / SH / RH850 offline CLI modules |
| Triumph | 18 | 5 | No | ISO 9141 K-Line research, offline CAN decoder, `triumph-hex` & `sagem-hex` |
| Vespa | 6 | 2 | Yes | Shared Piaggio Group Marelli families |
| Yamaha | 25 | 4 | Yes *(authored-only)* | MT checksum, RH850 Aerox CLI, offline R9 & CP3 CAN decoders + 21 DTCs |
| Zero Motorcycles | 2 | 2 | No | Electric; offline `zero_can` & `zero_sr_battery_can` decoders |

For full per-profile evidence, confidence tiers, and recent audit updates, inspect the live **Coverage Matrix** inside the app or read [docs/CAPABILITY_PARITY.md](docs/CAPABILITY_PARITY.md), [docs/EXTERNAL_MOTORCYCLE_RESEARCH.md](docs/EXTERNAL_MOTORCYCLE_RESEARCH.md), [docs/audits/2026-12-14-tuning-code-research-audit.md](docs/audits/2026-12-14-tuning-code-research-audit.md), and [docs/audits/2026-12-16-missing-bikes-research.md](docs/audits/2026-12-16-missing-bikes-research.md).

---

## Offline ECU editors, checksums & CLI subcommands

Every offline CLI tool works strictly on **user-supplied files** (`inspect`, `verify`, `build`, or `export-xdf`) and never contacts an ECU or external server.

Run `guzzionboard <subcommand> --help` for full usage.

| Subcommand | Scope |
| --- | --- |
| `ecu-checksum` | Multi-brand image checksum `list`, `inspect`, `verify`, or opt-in `repair` (**22** families, **1** verify-only `yamaha_rl78`, **3** program-frame checks) |
| `inspect-ecu-tune` | Read-only PowerTRONIC V4 `.cdat` inspection (no decryption/key recovery or flashing) |
| `aracer-amx` | Offline aRacer RC X-series `.amx`/`.asx` inspect, verify, diff, and bounded build (no keys bundled) |
| `fardriver-heb` | Offline FarDriver 696-byte compact `.heb` parameter backup inspect, verify, diff, and bounded build |
| `votol-ini` | Offline VOTOL EM-series 119-line `.ini` parameter backup inspect, verify, diff, and bounded build |
| `vesc-xml` | Offline VESC Tool `MCConfiguration` / `APPConfiguration` XML inspect, verify, diff, and bounded build |
| `tunerstudio-msq` | Offline TunerStudio `.msq` (MicroSquirt / MegaSquirt / Speeduino / rusEFI) inspect, verify, diff, and bounded build |
| `bazzaz-zfm` | Offline Bazzaz Z-Fi 516-byte `.zfm1` fuel map inspect, verify, diff, and bounded build |
| `canopen-dcf` | Offline CANopen CiA 306 `.dcf` (Sevcon Gen4 / Zero Gen 1–2 / Curtis) inspect, verify, diff, and bounded build |
| `emublack-xml` | Offline ECUMaster EMU / EMU Black `.emub`/`.xml.emub3`/`.emubt` inspect, verify, diff, build, and `.emubt` export |
| `maxxecu-save` | Offline MaxxECU MTune `.MaxxECU-save` XML inspect, verify, diff, and bounded build |
| `triumph-hex` | Triumph Keihin TuneECU `.hex` |
| `ktm-hex` | KTM Keihin TuneECU `.hex` (`hdr[0]=97`) |
| `sagem-hex` | Sagem MC1000/MC2000 TuneECU `.hex` (`hdr[0]=100`) |
| `walbro-hex` | Walbro ECUA-1 (Benelli) TuneECU `.hex` |
| `m3c-tpi` | Continental M3C (250/300 TPI) |
| `delphi-mt05` | Delphi MT05.2 (256 KiB `.bin`) |
| `harley-delphi` | Harley-Davidson Delphi CAN/J1850 & Centurion `.ori` (incl. `extract-raw`) |
| `suzuki-denso`, `suzuki-denso-sh`, `suzuki-denso-rh850` | Suzuki Denso 1 MiB M32R, 256 KiB SH7052/SH7055, and 2 MiB RH850 (`R7F701201`) |
| `yamaha-denso-rh850` | Yamaha 1 MiB padded Denso RH850 (Aerox 155 `BBP-H594A`) |
| `honda-shindengen` | Honda Shindengen ACG V850/RH850 (256/384 KiB, `30400-*`) |
| `honda-keihin-*` *(17 subcommands)* | `k64` (CBR250RR MC51), `mkf` (CBR1000RR SC77), `mge` (VFR1200F SC63), `sc59` (CBR1000RR SC59, 23 IDs), `sc57` (SC57, 9 IDs), `cbr600rr` (PC37/PC40, 8 IDs), `cb650` (7 IDs), `cb500` (9 IDs), `mfn` (CB1000R SC60), `mgm` (CB600F/CBR600F PC41), `mgj` (CBF1000F SC64), `men` (CRF450R PE05), `mkh` (X-ADV 750 RC95), `mjm` (VFR800F RC79), `k61` (BeAT POP eSP), `h8c` (H8/300H, 6 IDs), `m16c` (M16C/R8C, 22 IDs) |

*(Additional offline research helpers such as `buell_ddfi2_tune` and `rusefi_tune` live under `guzzionboard/` and in the workstation's **Tools** bench.)*

---

## Offline passive capture decoders

Registered in `guzzionboard.canlog.OFFLINE_DECODERS` (**15** CAN decoders) — decode captured logs with zero wire writes:

- `bmw_r1200gs_k25_can` · `cfmoto_450mt_can` · `ducati_panigale_mitsubishi` · `energica_bms_can` · `harley_hdlan_community` · `indian_springfield_can` · `kawasaki_kds3_can` · `kawasaki_ninja7_can` · `ktm_1390_can` · `ktm_690_can` · `triumph_can` · `yamaha_cp3_can` · `yamaha_r9_2026` · `zero_can` · `zero_sr_battery_can`
- Plus passive RS-485 capture decoding in `guzzionboard.surron_light_bee_rs485`, and general K-Line / CAN / J1850 log decoding in `guzzionboard.canlog`.

---

## Transports & hardware

Transport modules live in `guzzionboard/transports/`:

| Transport | Backend | Purpose |
| --- | --- | --- |
| `simulator` | Built-in (no deps) | Virtual K-Line/ECU simulator for UI testing and practice |
| `cansim` | Built-in (no deps) | Virtual classic-CAN simulator |
| `kline` | `pyserial` (`[hardware]`) | USB KKL / FTDI K-Line interfaces |
| `can` | `python-can` (`[hardware]`) | SocketCAN, SLCAN, PCAN, and optional Intrepid (`[intrepid]`) |
| `elm_j1850` | `pyserial` (`[hardware]`) | Serial ELM327 interfaces with SAE J1850 VPW support (separate Harley read-only path) |

Open the in-app **Equipment guide** view (and [docs/INTREPID_HARDWARE.md](docs/INTREPID_HARDWARE.md) for Intrepid ICS adapters) for connector, adapter, bench-power, and pinout verification reminders (note: Amazon search links on the in-app Equipment guide and landing page carry an affiliate tag disclosed inline).

---

## Repository layout

```text
guzzionboard/
  __main__.py          # CLI entry point (guzzionboard) and 40 subcommands
  desktop.py           # Optional pywebview desktop launcher (guzzionboard-desktop)
  server.py            # Local HTTP/API server (strips demo scripts automatically)
  catalog/             # vehicles.json (842), dtc_manufacturer.json (798), ecus/*.json (100)
  transports/          # simulator, cansim, kline, can, elm_j1850
  xdfs/                # 130 bundled TunerPro .xdf definitions
  recovered-xdfs/      # 2 recovered .xdf definitions
  *_tune.py            # 35 offline tune/image inspection, build & export modules
  canlog.py            # Passive log parser + 15 registered offline CAN decoders
  tune_readiness.py    # Per-make/per-profile offline tuning readiness report
web/                   # Zero-build-step frontend (index.html, tour.html, styles.css, app.js, tools, demo snapshot)
index.html             # Project landing page
scripts/               # build_demo_data.py, catalog & protocol audits, desktop packaging helpers
tests/                 # 181 pytest modules, 23 Playwright specs (tests/browser/), demo_browser_check.mjs
docs/                  # 175 guides, ECU notes, research write-ups, and dated audits (index: docs/README.md)
LICENSES/              # 48 third-party source license and attribution files
```

---

## Development & verification

```bash
# Python tests (parallel)
pip install -e '.[dev,hardware]'
pytest -q -n auto --dist loadfile

# Lint & installation self-test
ruff check .
python3 -m guzzionboard --selftest

# Catalog, protocol dispatch, and hosted demo-data freshness audits
python3 scripts/audit_guzzionboard_catalog.py .
python3 scripts/audit_guzzionboard_protocol_dispatch.py .
python3 scripts/build_demo_data.py --check   # regenerate after catalog/XDF edits without --check

# Browser checks (Node / Playwright)
npm ci
node tests/demo_browser_check.mjs
npm run test:browser                         # static/hosted demo specs (playwright.config.mjs)
npm run test:browser:desktop                 # local Python server specs (playwright.desktop.config.mjs)
```

Note on the frontend: `web/` uses plain HTML, CSS, and vanilla JavaScript with **no bundler or build step**. Static JSON catalogs (`web/xdf-library.json`, `web/bikestudio-fitment.json`, `web/marelli-evidence.json`, `web/rexxer-reference.json`) are loaded lazily when their tools or matching brands are opened.

---

## Documentation

The full index of all **172** documentation files — including every offline ECU editor guide, protocol note, external source review, and dated research snapshot — lives in **[docs/README.md](docs/README.md)**.

Key starting points:

- [docs/PHYSICAL_WRITE_POLICY.md](docs/PHYSICAL_WRITE_POLICY.md) — Hardware write-gating and safety policy
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — Backend, catalog, and frontend architecture
- [docs/CAPABILITY_PARITY.md](docs/CAPABILITY_PARITY.md) — Per-ECU capability matrix & parity tracking
- [docs/DESKTOP.md](docs/DESKTOP.md) — Desktop app, export presets, and building installers
- [docs/HELP_MODULE.md](docs/HELP_MODULE.md) — Built-in searchable help center and deep links
- [docs/XDF_LIBRARY.md](docs/XDF_LIBRARY.md) — Bundled TunerPro definitions and table metadata
- [docs/ECU_NUMBER_RESEARCH.md](docs/ECU_NUMBER_RESEARCH.md) — Identifier matching and BikeStudio reference limits
- [docs/WORKSHOP_REFERENCE_TOOLS.md](docs/WORKSHOP_REFERENCE_TOOLS.md) — Standalone workshop utilities
- [docs/EXTERNAL_MOTORCYCLE_RESEARCH.md](docs/EXTERNAL_MOTORCYCLE_RESEARCH.md) — Multi-brand upstream sources and attribution
- [docs/audits/2026-12-16-missing-bikes-research.md](docs/audits/2026-12-16-missing-bikes-research.md) — Cross-brand decoder & DTC expansion audit
- [CHANGELOG.md](CHANGELOG.md) · [CONTRIBUTING.md](CONTRIBUTING.md) · [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) · [SECURITY.md](SECURITY.md)

---

## License & third-party notices

GuzziOnBoard is licensed under the **GNU Affero General Public License v3.0 only** ([LICENSE](LICENSE)). Third-party attribution, dataset provenance, and upstream license texts are collected in **[LICENSES/](LICENSES/)** (48 files).
