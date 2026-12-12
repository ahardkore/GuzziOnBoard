# Biketune (`app.biketune`) — independent app analysis — 2026-12-12

> **Integration caution:** This imported research is a set of unverified third-party claims; the underlying package, web pages and captures were not available for independent validation here. Static strings do not establish execution order, algorithms, vehicle fitment, signing, or ECU behavior. Do not use this report as a connection or programming procedure. See [integration review](../BIKETUNE_PATCH_INTEGRATION.md) for corrections.

Scope: the shipped iOS application `app.biketune` (App Store id `6766461235`), its Android
sibling on Google Play, and the public infrastructure it talks to (`biketune.app`,
`assist.biketune.app`). This is a black-box **reconstruction from public evidence**: store
metadata, vendor documentation, the vendor's own web surface, and the app's screenshots.
No IPA, APK, device, adapter, or network capture was available to this analysis. Every
statement below is labelled by how it is known, and the boundaries of the evidence are
stated in [§16](#16-confidence-and-limitations) rather than hidden.

**What this is not.** It is not a security assessment, a licence to redistribute assets, or
a claim that the app behaves as documented at runtime. It is a map of what the app _is_,
how it is _built_, how its protocol stack must work internally, and which questions only a
binary or a bike can answer.

## Contents

- [1. Summary](#1-summary)
- [2. Evidence base](#2-evidence-base)
- [3. Product model and commercial structure](#3-product-model-and-commercial-structure)
- [4. Feature inventory](#4-feature-inventory)
- [5. Vehicle coverage](#5-vehicle-coverage)
- [6. Adapters, cables, and transports](#6-adapters-cables-and-transports)
- [7. System architecture](#7-system-architecture)
- [8. Diagnostic stack](#8-diagnostic-stack)
- [9. Biketune Assist (LLM subsystem)](#9-biketune-assist-llm-subsystem)
- [10. Data, telemetry, and privacy](#10-data-telemetry-and-privacy)
- [11. Security and trust surface](#11-security-and-trust-surface)
- [12. UX and information architecture](#12-ux-and-information-architecture)
- [13. Version timeline](#13-version-timeline)
- [14. Competitive position](#14-competitive-position)
- [15. Inconsistencies and open questions](#15-inconsistencies-and-open-questions)
- [16. Confidence and limitations](#16-confidence-and-limitations)
- [17. Recommended next evidence](#17-recommended-next-evidence)
- [18. References](#18-references)

## 1. Summary

Biketune is a **motorcycle diagnostic client** for iOS and Android. The phone is the
display and the user interface; an off-the-shelf OBD-II adapter is the physical layer; the
motorcycle's own control units are the diagnostic servers. The app is the equivalent, for a
phone, of a dealer workshop tool: it reads fault memory, streams live measurement values,
resets the service reminder, writes coding, runs adaptations and actuator tests, and reads
tyre-pressure sensors.

The distinguishing product decisions, all `[Observed]` in the store listing and vendor
docs:

| Decision                                | Evidence                                                                                                                                                                                                            |
| --------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **BMW-first, other makes second**       | ~121 BMW models with the full feature set; Ducati/Honda/Triumph are marked _Preview_/_Beta_ with no coding; KTM/GasGas are covered by generic OBD-II only.                                                          |
| **Reading is free, writing is paid**    | Fault codes, live values, programming info, service data and TPMS read-out are free. Service reset, clearing, coding, adaptations, actuator tests, TPMS pairing are a **one-time** $14.99 _Pro_ unlock.             |
| **No subscription for the tool**        | Explicit in the listing: "No subscription needed for the diagnostic tools." The only subscription is the optional AI assistant.                                                                                     |
| **Phone-local diagnostics**             | Garage, sessions, adapter logs and the diagnostic library stay on the device. A server is needed only to unlock the encrypted library (App Attest), for crash/analytics telemetry, and for Assist.                  |
| **LLM assistant as a separate product** | _Biketune Assist_, $4.99/month with a one-week trial, is a chat that quotes the rider's manual with page numbers and can read the bike on request. Server side is a **Mastra** application (`assist.biketune.app`). |
| **Adapter-tier gating**                 | The app deliberately degrades by adapter class: budget BLE dongles get service + codes; "coding-grade" adapters (UCSI-2100, OBDLink CX, vLinker BM+) get coding and every feature.                                  |

Identity and scale `[Observed]`: bundle id `app.biketune`; seller **Enum ehf** on the App
Store (© 2026 Birkir Gudjonsson) and **Liquid ehf** on Google Play and in the Terms of
Service (kt. 491026‑0730, Reykjavík, Iceland); version **1.11** published 2026‑11‑27;
211.7 MB; iOS 16.4+; 12 languages; 4.7★ from 114 ratings; 1K+ Play installs; in‑app
purchases **Biketune Pro $14.99** and **Biketune Assist $4.99**.

## 2. Evidence base

Legend used throughout:

- `[Observed]` — stated by a vendor-controlled or store-controlled page cited here.
- `[Derived]` — arithmetic or direct composition of observed facts.
- `[Inferred]` — the only architecture consistent with the observations, stated as such.
- `[Unknown]` — not established by available evidence.

| Source                                                                         | What it establishes                                                                                                                        | Retrieved  |
| ------------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------ | ---------- |
| App Store product page (`apps.apple.com/us/app/biketune/id6766461235`)         | Description, ratings/reviews, version history, privacy labels, IAP list, languages, size, compatibility                                    | 2026‑12‑12 |
| iTunes Lookup API (`itunes.apple.com/lookup?id=6766461235&country=us`)         | Machine-readable metadata: `bundleId`, `version`, `releaseDate`, `currentVersionReleaseDate`, `fileSizeBytes`, `sellerUrl`, language codes | 2026‑12‑12 |
| Google Play listing (`play.google.com/store/apps/details?id=app.biketune`)     | Android parity, developer entity, data-safety declaration, install count, Wi‑Fi adapter claim                                              | 2026‑12‑12 |
| `biketune.app` (home, features, pricing, FAQ)                                  | Product model, free/Pro/Assist split, demo mode, support-report flow                                                                       | 2026‑12‑12 |
| `biketune.app/bikes.html`, `/bmw/`, `/ktm/`, `/bike/bmw-r1250gs-k50/`          | Model inventory (7 makes, 352 models), per-bike capability matrix and control-unit list                                                    | 2026‑12‑12 |
| `biketune.app/how-to/bmw-r1250gs-coding/`, `how-to/` index                     | Exact in-app navigation for a coding write, adapter requirements, per-bike guide set                                                       | 2026‑12‑12 |
| `biketune.app/compatibility.html`                                              | Adapter ranking, chip families, cable map, per-adapter capability tiers                                                                    | 2026‑12‑12 |
| `biketune.app/changelog.html`                                                  | Vendor-side release history (differs from the App Store's — see §15)                                                                       | 2026‑12‑12 |
| `biketune.app/privacy`, `biketune.app/terms.html`, `biketune.app/support.html` | Processing purposes, SDK inventory, server topology, purchase and refund semantics                                                         | 2026‑12‑12 |
| `assist.biketune.app/`                                                         | Server identity: page title **"Mastra Studio"**, sign-in gate                                                                              | 2026‑12‑12 |
| `biketune.app/sitemap.xml`                                                     | Full public URL graph (how-to and bike pages; no `.well-known` entries)                                                                    | 2026‑12‑12 |
| App marketing screenshots (`assets/screens/*.webp`)                            | Visual design, navigation chrome, fault-code taxonomy, service-reset screen                                                                | 2026‑12‑12 |
| Public protocol literature (Codox, EdiabasLib)                                 | BMW bus and protocol naming used in §8, cited inline                                                                                       | 2026‑12‑12 |

Two vendor-controlled hosts were **not** reachable as documents for this analysis:
`/.well-known/apple-app-site-association` and `/.well-known/assetlinks.json` returned fetch
errors, so universal links and Android app links are `[Unknown]`.

## 3. Product model and commercial structure

Three tiers, `[Observed]` on the pricing section of `biketune.app` and the store listing:

| Tier                | Price                              | Unlocks                                                                                                                                                                                                                                                                                                                                      |
| ------------------- | ---------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Free                | $0                                 | Fault codes with plain-language descriptions and share-as-report, live sensor values, programming info (VIN, I-level, option codes), freeze frame, service data read-out, tyre pressures and sensor status, garage with service/fault history, demo mode, compatibility check, support report                                                |
| **Biketune Pro**    | **$14.99 once**                    | Service reminder reset (date + distance, and the bike clock where the bike needs it), clearing fault codes, coding, adaptations, actuator tests and guided procedures (ABS bleeding, throttle-body sync, suspension/windscreen/idle calibration), TPMS sensor pairing, control-unit browser, live-data charts, data explorer and raw console |
| **Biketune Assist** | **$4.99/month**, first 7 days free | LLM chat grounded in the rider's manual for the exact model, guide library (72 articles), photo questions, and bike reads on request. Separate from Pro; no Family Sharing                                                                                                                                                                   |

`[Derived]` consequences of that structure:

- Pro is a **non-consumable entitlement** bound to the Apple ID / Google account, restorable,
  Family‑Sharing eligible on iOS, and **platform-specific** (a purchase on iPhone does not
  unlock Android). Entitlement state must therefore be read via StoreKit 2 / Play Billing on
  start and cached locally for offline use.
- Assist is an **auto-renewable subscription** whose cost is justified by per-answer
  server inference. Its existence is why the app has an account/session layer at all,
  even though the diagnostic tool can be used without an account.
- Because Assist can read the bike ("asks before it reads"), the app must support a
  **device-side tool execution path driven by a server conversation** — a materially larger
  attack surface than a pure chat client (see §9 and §11).

Support economics `[Observed]`: refunds are store-side; the vendor asks users to send an
in-app compatibility report first, receives a short code, and claims a two-week fix-or-refund
policy. That flow is itself a product feature — the **compatibility check** is a per-feature
self-test against the user's bike and adapter, run before purchase.

## 4. Feature inventory

### 4.1 Diagnostic surface

| Feature                     | Behaviour `[Observed]`                                                                                                                                                                                                                                         | Tier                         |
| --------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------- |
| Fault codes                 | Engine + instrument cluster by default; every unit under Pro. Grouped into **Happening now**, **Stored**, **Events/Info memory**, each with plain-language description and control-unit prefix (e.g. `3A13E1 DME: Clutch switch, implausible switch position`) | Free (read) / Pro (clear)    |
| Fault clearing              | "Clear now empties the store it shows" — clearing targets the fault store presented, not a blanket wipe                                                                                                                                                        | Pro                          |
| Fault reports               | Scan → **Share** → formatted report with bike details (model, VIN, odometer, chassis), codes grouped by unit, descriptions; built on device, shared via system share sheet                                                                                     | Free                         |
| Live data                   | RPM, coolant, intake and oil temperature, lean angle, twist grip, battery voltage and more; ~10× more values per unit since 1.10; metric/imperial; sensor picker; play/pause; only on-screen values are polled                                                 | Free (values) / Pro (charts) |
| Dashboard                   | Curated live gauge set                                                                                                                                                                                                                                         | Free                         |
| Freeze frame                | Standard OBD-II freeze frame, where supported                                                                                                                                                                                                                  | Free                         |
| All sensors                 | Full sensor catalogue per unit, including values that read zero                                                                                                                                                                                                | Free                         |
| Programming info            | VIN, control-unit names, part numbers, software (I-level) history, ECU software history                                                                                                                                                                        | Free                         |
| Service data                | Next service date and distance stored in the cluster, odometer, bike clock                                                                                                                                                                                     | Free (read)                  |
| Service reset               | Set date + distance; sync bike clock to phone; "reset everything"; "update next service mileage/date" individually                                                                                                                                             | Pro                          |
| Tyre pressure               | Read pressures and sensor status; pair/enter/delete sensor IDs                                                                                                                                                                                                 | Free (read) / Pro (pairing)  |
| Coding                      | Plain-language options per unit, presets, backup before write, per-block validation, restore from backup                                                                                                                                                       | Pro, BMW only                |
| Adaptations                 | Read and reset learned values                                                                                                                                                                                                                                  | Pro                          |
| Actuator tests / procedures | ABS bleed (guided, per pump cycle, front and rear circuits), throttle-body sync, DDC/Dynamic ESA suspension calibration, windscreen calibration, idle calibration                                                                                              | Pro                          |
| Control units               | Per-unit browser across the bike; fault codes, live data, coding and tests for each                                                                                                                                                                            | Pro (beyond engine/cluster)  |
| Data explorer + console     | Read any DID/identifier and send raw requests                                                                                                                                                                                                                  | Pro                          |
| ECU software history        | Service/software history per unit                                                                                                                                                                                                                              | Free                         |
| Compatibility check         | Tests each feature on the bike + adapter, returns **Full / Partial / Not supported** per connection                                                                                                                                                            | Free                         |
| Demo mode                   | Simulated BMW S 1000 R (chassis K63) answers on every screen, Pro included; "nothing is written anywhere"                                                                                                                                                      | Free                         |

### 4.2 Non-diagnostic app features

Garage (multiple bikes with service and fault history), trips/ride sessions recorded locally,
shareable fault reports, six alternate app icons (added in 1.11), 12-language UI, adapter
logs, "beta updates" channel toggle, Sign in with Apple (iOS) / Google (Android) for backup,
export/delete-all in Settings, open-source licence list.

## 5. Vehicle coverage

### 5.1 Inventory `[Observed]`

`bikes.html` reports **7 makes, 352 models**. Per-make counts on the same page:

| Make      | Models | Depth of support                                                                         |
| --------- | ------ | ---------------------------------------------------------------------------------------- |
| BMW       | 121    | Full: codes, live data, service reset, coding, adaptations, actuator tests               |
| Ducati    | 67     | Preview/Beta: codes, live data, service functions; **no coding**                         |
| Honda     | 68     | Preview/Beta: codes, live data, adaptations; no coding; needs an STN adapter with K-line |
| KTM       | 57     | Generic OBD-II: codes, live data                                                         |
| Triumph   | 34     | Preview/Beta: codes, live data, adaptations; no coding                                   |
| Husqvarna | 4      | Nuda 900, Nuda 900 R, TR650 Strada, TR650 Terra (BMW-era): codes + ABS brake bleeding    |
| GasGas    | 1      | Generic OBD-II                                                                           |

`[Derived]` two consistency checks that both pass:

- BMW + Husqvarna = 125 (BMW-era Husqvarna is routed through the BMW diagnostic stack).
- Ducati + Honda + Triumph = 67 + 68 + 34 = **169**, which is exactly the "169 more models"
  figure in the 1.11 App Store release notes. KTM + GasGas = 58, the Pierer Mobility pair,
  both carried by standard OBD-II only.

### 5.2 BMW generation coverage `[Observed]`

The listing claims coverage "from the pre-CAN K-line bikes to current models": S 1000 RR/R/XR,
M 1000 R/RR, R 1200/1250/1300 GS and RT, R nineT, R 12, R 18, F 650/700/750/800/850/900,
G 310, K 1200/1300/1600, C and CE scooters, air- and oilhead boxers, and BMW-era Husqvarna.
Changelog adds the 2004–2013 R 1200 generation and pre-2018 F 800 twins over K-line, and
"classic boxers and F-twins".

The per-bike pages expose a capability matrix at model granularity. Example — **R 1250 GS
(K50), 2011–2023**, 11 control units `[Observed]`:

| Area                | Unit (BMW short name)           | Fault codes | Live data | Coding |
| ------------------- | ------------------------------- | ----------- | --------- | ------ |
| Engine              | Engine DME / BMS                | Free        | Free      | Yes    |
| Brakes              | ABS                             | Pro         | Pro       | —      |
| Suspension          | Electronic suspension ESA / DDC | Pro         | Pro       | —      |
| Driver assistance   | Radar ACC                       | Pro         | Pro       | —      |
| Instrument cluster  | KOMBI                           | Free        | Pro       | Yes    |
| Body/chassis        | ZFE / BC                        | Pro         | Pro       | Yes    |
| Function satellite  | FSA                             | Pro         | Pro       | —      |
| Security            | Anti-theft alarm DWA            | Pro         | Pro       | Yes    |
| Immobiliser/keyless | EWS / SLZ                       | Pro         | Pro       | —      |
| Tyres               | RDC (tyre-pressure monitor)     | Pro         | Pro       | Yes    |
| Audio/navigation    | TPM (telematics)                | Pro         | Pro       | —      |

`[Inferred]` from that table: the client is **not** a generic OBD-II scanner with extensions —
it addresses BMW ECUs by their workshop short names and supports BMW-specific coding on
KOMBI, ZFE/BC, DWA+RDC and RDC, i.e. it speaks the manufacturer's diagnostic dialect, not
just ISO 15031/14229.

### 5.3 Coverage caveats `[Observed]`

- **Secure Coding 2.0** excludes coding on the R 1300 range, CE 02 and many 2025 models.
- Coding availability is per unit **and per software level**: a software update can lock a
  unit that was previously codable.
- Several old models are read-only in the matrix (e.g. K 1100/K 1200 LT, R 1100: "Programming
  info: yes", everything else "no" or "Not supported").
- Honda requires an STN-chip adapter with K-line (OBDLink MX+, or LX on Android only).
- Ducati/Honda/Triumph data "comes from workshop tools and is not yet proven on every bike"
  — the vendor states this plainly, which is the honest way to ship a beta dataset.

## 6. Adapters, cables, and transports

### 6.1 Adapter tiers `[Observed]`

| Tier         | Adapters                                                                                                                                        | Capability                                                                                           |
| ------------ | ----------------------------------------------------------------------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------- |
| Coding grade | UniCarScan UCSI‑2100 (WGSoft, BLE), OBDLink CX (STN2310, BLE), OBDLink MX+ (STN2255, Bluetooth Classic/MFi), vLinker BM+ (BLE)                  | Every feature including coding and adaptations                                                       |
| Service      | Veepeak OBDCheck BLE/BLE+ (BLE), Vgate iCar Pro BT4.0 (advertises as `IOS-Vlink`), NEXAS NexLink, vLinker MC+ (BLE + Classic, `vLinker MC-IOS`) | Service reset, fault codes, live data; coding "slow path" on Veepeak, "less tested" on MC+           |
| Not viable   | Unbranded "v1.5"/"v2.1" ELM327 clones                                                                                                           | Often cannot hold a session with a BMW bike                                                          |
| Generic      | Any ELM327-class Wi‑Fi or Bluetooth adapter                                                                                                     | Standard OBD-II on non-BMW makes; Wi‑Fi accepted (a user review reports success with a Wi‑Fi dongle) |

`[Derived]` the ranking is a **throughput** ranking, not a brand ranking. Coding writes are
ISO‑TP multi-frame transfers to a single ECU followed by a read-back; the vendor states this
directly ("coding needs an adapter that sends long messages reliably"). Slow clones drop
frames, so the app must treat adapter identity and measured throughput as inputs to what it
offers on the "compatibility" screen.

### 6.2 Sockets and cables `[Observed]`

| Bike socket                                                      | Converter                                                 | Notes                                                                                                                              |
| ---------------------------------------------------------------- | --------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| BMW round 10-pin (under seat; also some liquid-cooled R 1200 GS) | 10-pin → 16-pin OBD2 cable, wired for both K-line and CAN | On pre-2013 K-line bikes the **clock** write needs a coding-grade adapter and the service date is only right once the clock is set |
| Euro 5 6-pin ISO 19689                                           | 6-pin → 16-pin cable                                      | Adds no features                                                                                                                   |
| Ducati 4-pin / Honda 4-pin and 6-pin                             | 4/6-pin → 16-pin cables                                   | Honda K-line additionally requires an STN adapter                                                                                  |
| Anything else                                                    | 16-pin socket with open pigtail wires                     | Hand-wired using the bike's wiring diagram                                                                                         |

The cable catalogue matters architecturally: it tells us the app assumes **only the ISO
16-pin pinout** and that the bike-side pin mapping (K-line on 7/15, CAN on 6/14, plus
manufacturer-specific pins) is handled by passive cables.

### 6.3 Transport matrix `[Observed + Inferred]`

| Platform | BLE                 | Bluetooth Classic                                                                  | Wi‑Fi                                                                 | Evidence                                                                                                     |
| -------- | ------------------- | ---------------------------------------------------------------------------------- | --------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------ |
| iOS      | Yes (CoreBluetooth) | Yes, **MFi-certified only** (OBDLink MX+; 1.7 "Bluetooth Classic adapters… added") | Yes (user review: Wi‑Fi dongle worked)                                | 1.7 notes; developer reply "The LX can't connect to an iPhone. A Bluetooth LE adapter like your Veepeak can" |
| Android  | Yes                 | Yes                                                                                | Yes (changelog: "Bluetooth LE, classic Bluetooth and Wi‑Fi adapters") | Google Play changelog                                                                                        |

`[Inferred]` the iOS Classic path must use **ExternalAccessory** (MFi protocol strings in
`UISupportedExternalAccessoryProtocols`) because non-MFi SPP dongles are invisible to iOS
third-party apps. The Play listing's separate mention of Wi‑Fi indicates a **Network.framework
/ raw TCP socket** transport on port 35000 (the ELM327 Wi‑Fi convention) or a vendor-specific
port — the port itself is `[Unknown]`.

## 7. System architecture

### 7.1 Component view `[Inferred from observed stack markers]`

```text
┌────────────────────────── phone (React Native / Expo) ──────────────────────────┐
│ UI: Garage · Diagnose · Guides · Assist chat          (dark, 3-tab + Assist)   │
│ ─────────────────────────────────────────────────────────────────────────────  │
│ Domain: bikes/models · capability matrix · fault-code library · coding schema   │
│         encrypted offline library (BMW names, DTC text, sensors, coding opts)  │
│ ─────────────────────────────────────────────────────────────────────────────  │
│ Session: connect · detect bike (VIN/ECU list) · compatibility tier · scan plan  │
│ ─────────────────────────────────────────────────────────────────────────────  │
│ Protocol: ELM327/STN command layer → ISO-TP → UDS / KWP2000 / BMW jobs / OBD-II │
│ ─────────────────────────────────────────────────────────────────────────────  │
│ Transports: BLE GATT · ExternalAccessory (MFi) · TCP (Wi-Fi)                    │
│ Storage: local DB + iCloud KVS (iOS) / Drive appDataFolder (Android)           │
└───────────────┬──────────────────────────────────────────────┬─────────────────┘
                │ adapter (OBD-II)                             │ HTTPS
        ┌───────▼────────┐                       ┌─────────────▼──────────────────┐
        │  motorcycle    │                       │ biketune.app backend           │
        │  ECUs: DME/KOMBI│                      │  · App Attest library unlock   │
        │  ABS/ZFE/DWA/…  │                      │  · support reports + codes     │
        └────────────────┘                      │  · Assist (Mastra agent server)│
                                                │      → OpenRouter → LLM        │
                                                └─────────────┬──────────────────┘
                                                              │ telemetry
                                          Sentry · Firebase Crashlytics · GA4 · EAS Observe
```

### 7.2 Why this shape is the only consistent one

- **React Native/Expo.** The privacy policy names **Expo** EAS Observe for start-up and
  screen-load timings, and references the Firebase config flag
  `$RNFirebaseAnalyticsWithoutAdIdSupport = true`, which is a React Native Firebase build
  setting. The Android and iOS apps share behaviour and release notes. `[Observed]`
- **Native transport modules.** BLE, MFi Classic and TCP cannot come from the managed Expo
  layer; the app must ship config plugins / prebuild native code plus the iOS Bluetooth usage
  description and (Android 11 and older) the location permission that the policy describes.
  `[Inferred]`
- **A protocol engine of their own.** ELM327 adapters expose an AT-command shell over a byte
  stream; the app has to frame ISO‑TP, implement per-ECU diagnostic jobs, and translate the
  results into its own model. The "data explorer / raw console" feature is direct evidence
  that a generic request layer exists beneath the friendly screens. `[Observed + Inferred]`
- **An encrypted, server-unlocked data pack.** The privacy policy states the app "proves to
  our server that it is a genuine, unmodified install" **to unlock the app's encrypted
  diagnostic library**. That is a deliberate anti-redistribution design: the valuable IP
  (fault-code text, sensor tables, coding option schemas, per-model capability matrices) is
  not plainly present in the bundle the user downloads. `[Observed]`
- **An account layer that is optional for diagnostics but required for cloud features.**
  Sign in with Apple on iOS (iCloud key-value store) and Google on Android (hidden
  `appDataFolder` in Drive). Backup is Apple/Google infrastructure, not vendor servers.
  `[Observed]`

### 7.3 Storage and sync `[Observed]`

| Data                                                                                      | Where                                                                         | Sync          |
| ----------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------- | ------------- |
| Garage, adapter pairings, diagnostic read-outs, trips, adapter logs                       | On device                                                                     | Local DB      |
| Bike list, service log, fault-code history, saved adapters, latest coding backup per unit | Private iCloud key-value store (iOS, if signed in)                            | Apple         |
| Same set                                                                                  | Hidden app-data folder of the user's own Google Drive (Android, if signed in) | Google        |
| Assist threads                                                                            | Vendor server, tied to an anonymous install id                                | Vendor        |
| Crash/analytics                                                                           | Sentry / Crashlytics / GA4 / Expo                                             | Vendor + SaaS |

`[Inferred]` the local store is a relational or key-value database (Expo SQLite or a native
DB) because the app supports history, per-bike joins between scans and services, and
server-side "latest coding backup per unit" semantics. The exact engine is `[Unknown]`
without the binary.

### 7.4 Identity and trust boundaries `[Observed + Inferred]`

- **Purchase identity:** StoreKit/Play Billing; no vendor-side account needed.
- **Backup identity:** Apple/Google account, brokered by the platform.
- **Assist identity:** anonymous install identifier on the vendor server; no name or Apple ID
  attached to conversations.
- **Device integrity:** App Attest (iOS) / Play Integrity or Android key attestation
  (Android) is used **as a licence check for the library**, not as an app-wide gate.
  `[Observed]`

This separation is good design and also tells an analyst where to look: the interesting
perimeter is the **library-unlock endpoint** and the **Assist agent**, not the diagnostics.

## 8. Diagnostic stack

### 8.1 Layers `[Inferred, with observed feature constraints]`

| Layer                 | What the app must implement                                                                                                                                                       | Evidence forcing it                                                                                                                              |
| --------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ |
| Physical/transport    | BLE GATT write/notify with MTU handling; MFi SPP; TCP                                                                                                                             | Adapter catalogue; 1.7 Classic support; Wi‑Fi support                                                                                            |
| Adapter command layer | ELM327/STN AT shell: echo/line-feed suppression, protocol selection, header and **extended addressing** (`ATCEA`-class) for BMW CAN, timeouts, retries, "adapter locked" recovery | "Rejected command often means a cheap clone"; auto-reconnect; switching adapters mid-connect; "no response usually means ignition off"           |
| Framing               | ISO 15765-2 (ISO-TP) segmentation for multi-frame requests/responses; K-line framing for pre-CAN bikes                                                                            | "Coding needs an adapter that sends long messages reliably"; clock write needs a coding-grade adapter on K-line                                  |
| Session/application   | BMW UDS services for modern units, KWP2000 for older, BMW job-based sequences for coding/actuators, ISO 15031 (OBD-II) for generic bikes and for the freeze frame                 | Per-unit coding; adaptations; actuator tests; freeze frame; "secure coding" refusals                                                             |
| Presentation          | Bike profile → expected ECU list → scan plan → per-unit capability gating → plain-language model                                                                                  | "Biketune now knows exactly which control units your bike should have and checks only those — one clean pass instead of hammering every address" |

`[Observed]` the BMW protocol names implied by that stack, for orientation: **K-line**
(ISO 9141/KWP 2000, BMW's DS2-era "single-wire" bus, used on air/oilheads and the 2004–2013
R 1200 / pre-2018 F 800 generation), **D-CAN** (ISO 15765-4 on pins 6/14, BMW uses extended
addressing), and **BMW-FAST**, the job/result dialect that BMW's own EDIABAS tooling speaks.
Independent BMW tools document exactly this split: K-line up to ~2007, D-CAN after, with
`ATCEA` extended addressing on CAN; UDS and DoIP for the newest platforms
[3](https://codox.app/), [1](https://github.com/uholeschak/ediabaslib). The app's own
"Unit identification", "I-level" and per-unit job sets sit in that tradition.

### 8.2 Connect and scan sequence `[Observed flow + Inferred implementation]`

1. User plugs in the adapter with ignition **off**; app connects at the transport layer.
2. App requests the adapter's identity and firmware (`ATI`, `AT@1`-class) and classifies it
   into the compatibility tiers of §6.1.
3. User turns ignition on and sets the kill switch to run (documented user step). The app
   verifies battery voltage (the UI shows `12.5 V` next to the connection pill) and that the
   bus answers.
4. **Bike detection:** read VIN and/or the responding ECU set, map chassis code (K63, K50, …)
   to a profile, then poll only the units that profile lists.
5. **Compatibility tier** per feature (Full / Partial / Not supported) is computed and shown;
   unsupported operations are not offered.
6. Scan results populate the Diagnose screen; per-unit reads happen lazily when a unit is
   opened (observed navigation: Diagnose → Control units → unit).

### 8.3 Fault memory model `[Observed]`

Codes are presented in three buckets — **Happening now**, **Stored**, **Events** — with an
icon per severity and a control-unit prefix in the text (`DME:`, `Instrument panel:`,
`Instrument cluster:`). This is the German fault-memory model (current / stored / event
memory), not the OBD-II single-list model, and "Clear now empties the store it shows" means
the client sends the **per-store clear** command rather than a global clear. `[Derived]`
Note `E11480`-style identifiers (instrument-panel hex) alongside `3A13E1` (DME) and classic
`P`-codes for generic OBD-II bikes: a **multi-namespace code registry** with per-unit
description text is required, and it must live in the encrypted library.

### 8.4 Service reset `[Observed]`

Screen fields: odometer, "Service in" distance, "Next service date", "Bike clock", then
actions _Reset everything_ / _Update next service mileage_ / _Update next service date_ /
_Sync bike clock to phone_. `[Derived]` implementation consequences:

- The cluster (KOMBI) stores a **relative** distance-to-service and an absolute date; the app
  converts "next at 17,000 km" against the current odometer.
- The bike clock may need an explicit write for the date to display correctly, which is why
  the screen exposes it — and why pre-2013 K-line bikes may need a coding-grade adapter to
  set it.
- A review reports that back-dating the service date failed and only "today" was accepted
  (`TivoR1`, 2024 G 310 GS); the vendor asked for a report. That is a real-world constraint
  signal: some clusters validate the date window.
- The vendor claims a write is reported honestly when the cluster does not confirm it
  ("…when the cluster doesn't confirm a write, the app tells you honestly instead of
  guessing"), i.e. the app **reads back** after writing rather than assuming success.

### 8.5 Coding pipeline `[Observed]`

The public how-to gives the exact sequence, which is effectively a specification:

1. Ignition off → plug adapter → ignition on + kill switch to run.
2. Diagnose → **Control units** → pick unit.
3. Tap **Coding**: the app checks the unit accepts coding and **takes a backup first**.
4. Change settings (plain-language options, presets).
5. **Write coding** → **Write**.
6. Power-cycle the bike and verify.

Observed safety mechanics layered on top across versions:

| Mechanic                                                         | Version   | Meaning                                                             |
| ---------------------------------------------------------------- | --------- | ------------------------------------------------------------------- |
| Unit version identification before settings are shown            | 1.8       | Reads the ECU's software identity to choose the right coding schema |
| Backup before write, restore from unit screen                    | 1.3 / 1.8 | Backups are per unit, "latest" is what syncs                        |
| Per-block validation, write-next-only-if-accepted                | 1.10      | Streaming chunked writes with a checkpoint per block                |
| Automatic rollback of original coding if a unit refuses a change | 1.10      | Verified rollback path, with a user-facing explanation              |
| Read-back after write                                            | 1.9/1.10  | Confidence rather than fire-and-forget                              |
| Refusal on BMW Secure Coding 2.0 / locked units                  | listing   | Signed-coding check detected per unit                               |

`[Inferred]` the presence of "presets", "plain-language options", and a per-unit schema means
the coding model is a **typed option catalogue** (tire-pressure unit, DRL, turn-signal
comfort, thresholds in bar/psi, heating steps, alarm beep/flash) compiled to per-unit coding
blocks at write time — not free-form hex editing. The "data explorer" and "raw console"
exist for exactly the cases the catalogue does not cover.

### 8.6 Actuator tests and guided procedures `[Observed]`

ABS brake bleeding is a **stateful, guided sequence** with per-pump-cycle prompts for front
and rear circuits; suspension calibration targets DDC/Dynamic ESA; throttle-body sync,
windscreen calibration, idle calibration and unnamed actuator tests are exposed per bike.
`[Derived]` these are step machines that hold a diagnostic session open, actuate, wait, and
expect user confirmation between steps — the riskiest UX in the app, and the reason the Terms
of Service devote their opening section to physical actuation.

### 8.7 Per-make approach `[Inferred from the observed matrix]`

| Make                     | Engine                                                                                 | Coding                      | Confidence                              |
| ------------------------ | -------------------------------------------------------------------------------------- | --------------------------- | --------------------------------------- |
| BMW                      | BMW job/UDS/KWP engine over K-line or D-CAN                                            | Yes, per-unit, BMW-specific | Highest (121 models, 1.0–1.10 maturity) |
| Husqvarna (BMW era)      | BMW-style, 2 models + ABS bleed                                                        | No                          | Medium                                  |
| Ducati / Triumph / Honda | Manufacturer diagnostic protocols over the same adapter (workshop-tool-derived tables) | No                          | Declared Beta                           |
| KTM / GasGas             | ISO 15031 OBD-II + manufacturer PIDs where exposed                                     | No                          | Declared generic                        |

The make split is the clearest evidence that this is a **table-driven diagnostic engine**:
adding a make means adding profiles, ECU lists, code text and job definitions — exactly the
content that lives in the encrypted library.

### 8.8 Checksums: the three places a checksum can gate a connection

This section exists because "the app needs a checksum to talk to some bikes" is a claim that
can mean three different things in this stack, and they live in different layers. They are
listed in the order a connection passes through them.

**A. Per-frame message checksum (K-line buses only).** Every ELM327 dongle is expected to
close a K-line ISO 9141 / ISO 14230 frame with a checksum byte, and the ECU rejects or ignores
frames with a bad one. The standard is a plain **8-bit sum of all preceding bytes, modulo
256**; the ECU's reply frame carries the same field, and validating it is the receiver's job
[5](https://t1.daumcdn.net/cfile/tistory/185AC1204B2741234D), [2](https://nyet.org/cars/info/KWP2000/14230-2s.pdf).
Old BMW bikes (the air/oilheads, Funduros, K 1100/K 1200 RS/LT and other DS2-era machines the
app calls its "dedicated legacy profile") use **DS2** — an _XOR_ checksum over the frame,
`[address][length][data…][xor]` — before they ever speak KWP2000; BMW Motorrad's own
BMS-K-era ECUs then use the ISO 14230 sum [2](http://markgardnergibson.com/BMW/protocol.html),
[1](https://github.com/handmade0octopus/ds2). `[Derived]` On a current ELM327 this is
transparent (the firmware appends CS for `ATSP3/ATSP5`), which is why even a budget dongle can
read codes on a K-line bike. It stops being transparent when the dongle mis-detects the
protocol or when an unbranded clone's firmware mishandles CS — exactly the "cheap clones often
do not connect to BMW bikes" class of failure the vendor documents.

**B. Adapter-clone / long-message gating (CAN buses).** Not a checksum byte, but the app's
own gate: BMW writes over D-CAN need **extended addressing** and multi-frame transfers, and
the vendor states that cheaper clones "skip extended-addressing, so BMW writes will not work
on them" and that coding "needs an adapter that sends long messages reliably"
[3](https://play.google.com/store/apps/details?id=app.biketune). `[Derived]` If a user hears
"the app needs a checksum to connect", this is the more likely real cause: a UDS reply that
fails its frame check or never completes, surfaced by the app as a bus/parse error rather than
a missing checksum.

**C. Coding-data validity (the checksum that genuinely blocks writes).** This is the strongest
sense of the claim and the one Biketune calls **BMW Secure Coding 2.0**. BMW PROTECTED coding
units validate _what_ is written — not just the values but whether the coding data carries the
required cryptographic protection and matches the ECU, its CAFD and its software state; an ECU
can silently refuse coding that fails validation
[4](https://bmwhelper.com/news/bmw-secure-coding-2-what-it-is-why-it-exists-and-how-to-work-with-it).
Observed Biketune behaviour matches the mechanism exactly: coding availability is **per unit and
per software level**, a software update "can lock a unit that was open before", R 1300 range /
CE 02 / many 2025 models are excluded, and 1.10 added a verified read-back plus rollback when
a unit refuses a change. `[Derived]` That refusal path _is_ the app's checksum surface: the
unit validates the block, and the app's job is to generate an acceptably protected block or
report that it cannot.

| Layer                             | Scope                               | Typical symptom                                   | Where it lives                                           |
| --------------------------------- | ----------------------------------- | ------------------------------------------------- | -------------------------------------------------------- |
| A. Frame CS (sum/XOR)             | Every request/response on K-line    | No answer, garbage, intermittent connects         | Adapter firmware, plus the app's K-line protocol profile |
| B. Clone/extended-addressing gate | BMW CAN writes                      | "Not supported" tier, bus errors on cheap dongles | Adapter capability layer of the app                      |
| C. Coding-data validation         | Protected units (Secure Coding 2.0) | Unit refuses write; app rolls back and explains   | Coding layer of the app, per unit/schema                 |

`[Inferred]` for a reconstruction, (A) belongs to the transport profile, (B) to the adapter
capability model of §6.1, and (C) to the coding pipeline of §8.5. Only (C) changes which bikes
can be _written to_; (A) and (B) change whether a session opens at all.

## 9. Biketune Assist (LLM subsystem)

`[Observed]` unless marked.

**Product.** A chat inside the app, plus a guide library (72 articles; search by fault code).
It answers from the rider's manual for the exact BMW model **with the page number**, can
look at a photo (and picks up to four still frames from a video on device), and can read the
bike when asked. In 1.11 it also resets the service reminder with Pro, after confirmation,
and shows findings in a card.

**Topology.**

```text
app ──HTTPS──▶ assist.biketune.app (Mastra agent server) ──▶ OpenRouter ──▶ model
                     │
                     └── threads keyed to an anonymous install id
```

The host serves **Mastra Studio** — the page title is literally "Mastra Studio" and it requires
a sign-in — so the backend is a Mastra (TypeScript agent framework) deployment. Mastra's
documented primitives (agents, tools, workflows, memory, evals) map one-to-one onto what
Assist needs: a tool inventory, per-conversation memory, and evaluation runs against manual
answers [2](https://mastra.ai/docs/studio/deployment), [1](https://ai-tldr.dev/learn/agent-frameworks/lightweight-typed-frameworks/what-is-mastra/).

**Guardrails, as declared by the vendor:**

- Assist "asks before it reads" the bike; reads are explicit, per request.
- "The only thing it can change is clearing fault codes, and only when you ask for it and
  confirm it. It does not perform service resets, coding, adaptations or actuator tests."
  (Service reset is described as arriving with 1.11 under Pro, so the current Terms text lags
  the release notes — see §15.)
- VIN is truncated to its **last seven characters** before being sent.
- Photos are **resized and re-encoded on device**, stripping the camera's location tag; video
  is never uploaded.
- Engine-sound analysis runs **on the phone**; only derived measurements are sent.
- Conversations are stored server-side, tied to an anonymous install id, deletable per
  thread, and "not used to train models".

**`[Inferred]` execution model.** Because the bike is reachable only over Bluetooth from the
phone, any "Assist, read the fault codes" turn must round-trip through the app: the server
proposes a tool call, the app performs the ECU read and returns the result, and the model
answers. That means a **client-side tool executor with its own allow-list** is part of the
attack surface, and the privacy policy's claim that Assist cannot code implies that allow-list
excludes write tools. The transport (SSE, WebSocket, or long-poll) is `[Unknown]`.

**Honesty as a feature.** The vendor documents failure modes explicitly ("Where it has no
figure for your bike it is built to say so instead of supplying one"), publishes a
"wrong answer" support path, and repeats that Assist can be confidently wrong. For a
safety-adjacent domain (torque figures, brake procedures) that framing is appropriate.

## 10. Data, telemetry, and privacy

`[Observed]` from the privacy policy, the App Store privacy labels, and the Play data-safety
declaration. The three sources are broadly consistent.

| Processor / SDK                                 | Purpose                                      | Data                                                                                                                                                                                                                    | Notes                                                                                                                             |
| ----------------------------------------------- | -------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------- |
| Vendor backend                                  | Library unlock (App Attest / Play Integrity) | Device-generated key, integrity verdict                                                                                                                                                                                 | No personal data                                                                                                                  |
| Vendor backend                                  | Support reports (user-initiated)             | Bike model, adapter, app version, recent adapter traffic **which can include VIN and fault codes**                                                                                                                      | Returns a short code                                                                                                              |
| Vendor backend + **OpenRouter**                 | Assist                                       | Messages, photo frames, requested bike readings, last-7 VIN                                                                                                                                                             | Threads stored; no training                                                                                                       |
| **Sentry**                                      | Crashes/errors                               | Stack trace, device/OS/app, short navigation log, recent adapter commands with VIN removed; user id/email/name when signed in; **Session Replay 10% of sessions, 100% of error sessions**                               | Largest single data sink                                                                                                          |
| **Firebase Crashlytics** (Android)              | Crashes                                      | Plus bike model and year                                                                                                                                                                                                |                                                                                                                                   |
| **Firebase Analytics / GA4**                    | Product analytics                            | Coarse events: app opened, onboarding started, bike model selected, adapter connection started/completed, scan started/completed **with fault-code count**, service reset started/completed, purchase started/completed | No-IDFA build (`$RNFirebaseAnalyticsWithoutAdIdSupport`), IDFV install-scoped, no ATT prompt, no names/VIN/plate/GPS/DTC payloads |
| **Expo EAS Observe**                            | Performance                                  | Cold-start and screen-load timings, device model, OS, app version, random install id, server names contacted at startup                                                                                                 |                                                                                                                                   |
| **Apple Search Ads attribution** (`AdServices`) | Campaign attribution                         | Coarse install token → campaign/org/keyword group                                                                                                                                                                       | No IDFA, no ATT                                                                                                                   |
| Apple / Google                                  | Purchases, iCloud / Drive backup             | Entitlement, backup payload                                                                                                                                                                                             | Platform-side                                                                                                                     |

Design observations `[Derived]`:

- The vendor splits **diagnostic privacy** (nothing leaves the phone) from **operational
  telemetry** (crash/analytics), and says so with unusual specificity — including the exact
  Firebase build flag. That specificity is verifiable against a binary and is the strongest
  single claim to check first.
- The **support report is the privacy weak point by design**: it deliberately uploads recent
  adapter traffic, and therefore possibly a VIN and fault codes. It is user-initiated and
  code-mediated, which is a reasonable trade, but it means "we never see your VIN" is true
  only for users who never send a report.
- **Session Replay at 100% of error sessions** on a screen that can show VIN, odometer,
  garage contents and fault text is a material privacy decision. Sentry masks by default, but
  masking rules are configuration, not architecture, and are `[Unknown]` here.
- Play declares "No data shared with third parties" while the privacy policy names Sentry,
  Firebase, Expo, OpenRouter and Apple Search Ads. That is consistent only under Google's
  definition of "shared" (transfer to a third party **for their own use**); processors acting
  on the developer's behalf are excluded. Worth knowing when reading data-safety badges.

## 11. Security and trust surface

Stated as observations plus architectural reasoning; no vulnerabilities are claimed and none
were tested.

| Surface                             | Observation / reasoning                                                                                  | Consequence                                                                                                                                                                                                                                                                             |
| ----------------------------------- | -------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| **Library unlock**                  | App Attest proves a genuine install; the library is encrypted at rest                                    | Content IP (DTC text, coding schemas, capability matrices) is not trivially extractable from the bundle. Attestation raises the cost of cloning the dataset. It does **not** make the app tamper-proof on a jailbroken device (`[Inferred]`, standard App Attest limitation).           |
| **First-launch online requirement** | "The app needs an internet connection the first time you open it. After that, diagnostics work offline." | Deliberate availability trade: if the unlock service is down, new installs cannot diagnose. A user with a dead bike and a new phone is the failure case.                                                                                                                                |
| **Assist server**                   | Mastra Studio is deployed on the same host as the Assist API                                             | Studio exposes agents, workflows and tools, and is gated by a sign-in; agents assume an authentication/authorisation model independent of the app's store entitlement. `[Inferred]` the app must present its own token, because App Store receipt validation does not happen on-device. |
| **Device-side tool execution**      | Assist triggers ECU reads                                                                                | A compromised or replayed conversation could, in principle, drive reads. Writes are excluded by design; `[Unknown]` whether the client allow-list is the only control.                                                                                                                  |
| **Adapter input parsing**           | The app parses a byte stream from an untrusted, user-supplied dongle                                     | Classic parser-exposure surface (lengths, line endings, prompts, firmware quirks). The "clone detection" and recovery features show the vendor treats adapters as hostile-ish.                                                                                                          |
| **Write-path safety**               | Backup → per-block validate → read-back → rollback                                                       | The best-documented safety design in the product. The residual risk is the one the Terms name: a coding write can leave a unit unable to validate its configuration.                                                                                                                    |
| **Third-party SDK data**            | Sentry (with replay), Firebase, Expo, OpenRouter                                                         | Each is an outbound data path with its own credentials baked into the app; `[Unknown]` without the binary.                                                                                                                                                                              |
| **Deep links**                      | No `apple-app-site-association` or `assetlinks.json` could be retrieved                                  | Universal links / app links are `[Unknown]`; if they exist they widen the input surface into the app (`biketune://` handlers).                                                                                                                                                          |
| **Local data at rest**              | Garage and backups on device                                                                             | `[Unknown]` whether iOS Data Protection / Android encrypted storage protects coding backups; nothing in the policy claims encryption.                                                                                                                                                   |

Trust-relevant vendor claims that _are_ checkable later, and therefore worth checking: the
no-IDFA build flag, the absence of `AdSupport.framework`, VIN redaction in crash logs, the
photo re-encode, and network egress destinations. All require the binary or a capture.

## 12. UX and information architecture

`[Observed]` from screenshots and the how-to pages.

- **Shell:** a three-item bottom bar — _Garage_, _Diagnose_, _Guides_ — with the Assist chat
  bubble as a fourth, separate circular control; a floating **connection pill** (adapter name
  - `Disconnect`) sits above the bar and persists across screens, so the session is global,
    not per-screen.
- **Connection state is explicit:** green `Connected` / `Ignition on` / voltage chips in the
  bike header (e.g. `K63` chassis badge). The app surfaces the two facts that actually break
  diagnostics — ignition off, weak battery — before the user opens a feature.
- **Per-feature readiness dots:** green = checked on this bike, grey = not checked yet. This
  is the compatibility check surfaced inline, and it is the single most distinctive UI idea in
  the product: it replaces "it might work" with "we tested it on your bike".
- **Diagnose** is a vertical list of tasks with icons: Fault codes, Dashboard, Live data, All
  sensors, Freeze frame, Programming info, Control units, Tyre pressure. Locked rows are
  upsell entry points.
- **Fault codes** groups by fault store with count summary ("2 fault codes on 2 control units
  · 1 happening now, 1 stored"), per-row severity icon, unit prefix, and a status label.
  Toolbar: filter, share, clear.
- **Service reset** shows current values, then numbered service actions, with the destructive
  one first and separated from the field updates.
- **Visual language:** near-black background, one accent colour (amber/orange for
  diagnostics, red only for destructive actions), large controls, SF-style typography, and
  metric/imperial awareness throughout. The demo bike is a red S 1000 R (`K63`) — a
  deliberate "you are connected to something real" affordance.
- **Localisation:** 12 languages, including Icelandic (the vendor's home market) and Korean
  (added 1.9). Number/date formatting is region-aware ("Dates show in your language and
  region").

`[Derived]` the IA implies a **single global session object** with per-feature capability
flags, and screens that can all be entered in demo mode — a design that is friendly to
reconstruction, because the entire UI tree can be enumerated without a motorcycle.

## 13. Version timeline

`[Observed]` `currentVersionReleaseDate` = 2026‑11‑27, `releaseDate` (first availability) =
2026‑05‑07, `version` = 1.11. The two changelogs disagree on some dates and numbers; the App
Store history is treated as authoritative for iOS and the differences are noted in §15.

| Version | App Store date    | Headline                                                                                                                                                                                                                                        |
| ------- | ----------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1.0     | 2026-04-22 (site) | Codes, live data, freeze frame, programming info; service reset, clear, adaptations, actuator tests with Pro; demo mode and compatibility check                                                                                                 |
| 1.1     | 2026-05-13        | Service reset on hexhead boxers and pre-CAN K-bikes; in-app BLE discovery; auto-reconnect; beta channel                                                                                                                                         |
| 1.2     | 2026-05-20        | Legacy K-bike service reset (MRKOMBI/KWP2000); clock sync; auto-reconnect                                                                                                                                                                       |
| 1.3     | 2026-05-30        | Live engine data, offline library, coding in plain language, ECU-aware scanning, clone detection; M 1000 R, S 1000 XR, R 1300 family                                                                                                            |
| 1.4     | 2026-06-04        | Shareable fault reports, plain-language error messages, more translation                                                                                                                                                                        |
| 1.5     | 2026-06-17        | Guided ABS brake bleeding, equipment/option read-out, clearer actuator tests, faster live data                                                                                                                                                  |
| 1.5.1   | 2026-06-18        | Bug-fix release after a bad build                                                                                                                                                                                                               |
| 1.6     | 2026-06-20        | Stability apology release (public incident acknowledgement)                                                                                                                                                                                     |
| 1.7     | 2026-07-08        | Bluetooth Classic adapters (OBDLink MX+)                                                                                                                                                                                                        |
| 1.8     | 2026-08-06        | Coding redesign (20+ options, presets, backups), better fault docs, adaptations/live-data names, TPMS and actuator redesign, 2024+ F 800 GS                                                                                                     |
| 1.9     | 2026-09-30        | K-line for 2004–2013 R 1200 and pre-2018 F 800, STN service-reset fixes, honest write confirmation, Korean (12 languages)                                                                                                                       |
| 1.10    | 2026-11-05        | Fault-store grouping, ~10× live values + sensor picker, per-block coding validation + rollback, DDC/ESA suspension calibration, TPMS sensor editing, K-line coding/ABS for pre-2013, optional Apple sign-in later, memory/start-up improvements |
| 1.11    | 2026-11-27        | Ducati/Honda/Triumph (169 models, Preview), six alternate app icons, TPMS unit correctness on coded clusters, BMW fault-code description links restored                                                                                         |

`[Derived]` the release cadence (11 feature releases in ~7 months) plus an explicit
apology release is the signature of a **single fast-moving maintainer** with a beta channel
and heavy user-report-driven support, not a large team or a formal QA gate.

## 14. Competitive position

`[Observed]` comparison points, `[Derived]` framing.

|          | Biketune                                       | GS-911 (Hexcode)                        | MotoScan         | BimmerCode/BimmerLink   | Dealer tool        |
| -------- | ---------------------------------------------- | --------------------------------------- | ---------------- | ----------------------- | ------------------ |
| Hardware | Any OBD-II dongle                              | Proprietary interface                   | Any OBD dongle   | Any OBD dongle          | Proprietary        |
| Platform | iPhone + Android                               | Windows/app + Wi-Fi device              | Android + iOS    | iPhone/Android          | Windows            |
| Cost     | Free read; $14.99 once; $4.99/mo optional AI   | Hardware purchase (several hundred USD) | Low-cost app     | Low-cost app            | Per-visit          |
| Strength | Price, UX, LLM help, phone-only                | Deepest, oldest, most trusted           | Cheap, broad BMW | Car focus, coding depth | Authority          |
| Weakness | Young, single maintainer, beta secondary makes | Cost, clunky UX                         | Dated UX         | Not motorcycle-specific | Cost, availability |

The App Store's review corpus is small but unusually specific — a G 310 GS owner resetting the
service reminder with a Veepeak, an R 1200 RT owner cycling ABS with a vLinker, a rider
disabling auto-cancelling indicators via coding — and the developer replies with technical
corrections ("The LX can't connect to an iPhone"). `[Observed]` That pattern (technical
founder, public replies, fast fixes) is consistent with the cadence analysis above and is the
app's main competitive moat besides price.

## 15. Inconsistencies and open questions

These are real, evidenced discrepancies — not nitpicks. Each is a place where the public
story does not yet line up, and each is resolvable with binary or capture evidence.

| #   | Observation                                                                                                                                                                               | Impact                                                                                                             |
| --- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------ |
| 1   | **Entity changes between stores**: App Store seller `Enum ehf` (© Birkir Gudjonsson); Google Play developer `Liquid ehf`; Terms of Service: `Liquid ehf`, kt. 491026‑0730                 | Purchase and support accountability differ by platform; reviewers should know which entity contracts with the user |
| 2   | **"Preview" vs "Beta"**: App Store says Preview, the website badges say Beta                                                                                                              | Cosmetic but signals a documentation split                                                                         |
| 3   | **Changelogs disagree**: site has 1.0–1.8 with different dates (1.1 May 10 vs May 13; 1.3 content differs) and no 1.9–1.11; App Store has 1.0–1.11 with 1.5.1 and 1.6                     | The site changelog is not the iOS record; release notes cannot be used to date features without care               |
| 4   | **Terms of Service lag**: Terms say Assist's only write is fault-code clearing and it "does not perform service resets", while 1.11 notes say Assist resets the service reminder with Pro | Legal text does not describe shipped behaviour; a user reading the Terms gets the wrong safety model               |
| 5   | **First-release date**: iTunes `releaseDate` 2026‑05‑07 vs site "First release 22 April 2026"                                                                                             | Typical review/live-date gap; affects nothing functional                                                           |
| 6   | **Play data safety**: "No data shared with third parties" vs named Sentry/Firebase/Expo/OpenRouter processors                                                                             | Definitional, but materially changes what a reader concludes                                                       |
| 7   | **Assist platform split**: Play listing advertises Assist, while the support page says Assist is "available on iPhone for now, and Android is next"                                       | One of the two is stale                                                                                            |
| 8   | **Support page claims Wi‑Fi adapters generically while iOS Bluetooth Classic is MFi-only**                                                                                                | Users buy the wrong dongle; the vendor documents this only in reply to reviews                                     |
| 9   | **Coding exclusion list changes with model year** (Secure Coding 2.0: R 1300, CE 02, "many 2025 models")                                                                                  | Capability is a moving target tied to BMW software levels                                                          |

Open technical questions that public evidence cannot answer:

1. What exactly is in the encrypted library, and what format/schema (SQLite, JSON, protobuf)?
2. Which UDS services and BMW job set does the client use per generation, and how is
   extended addressing negotiated per adapter?
3. What is the Assist transport, and is the device-side tool allow-list enforced client-side,
   server-side, or both?
4. Does the app validate the App Store receipt locally, server-side, or both?
5. Is the local database encrypted at rest, and are coding backups protected?
6. What are the actual Wi‑Fi port and the MFi protocol string?
7. Which JS runtime ships (Hermes), and how much of the protocol engine is JS vs native?
8. Are universal links / app links configured at all?

## 16. Confidence and limitations

**Strong (multiple independent observations):** product model and tiers; feature inventory;
adapter tiers and cable map; vehicle counts and the 169/352 arithmetic; BMW control-unit
matrix; coding workflow and safety mechanics; SDK inventory and processing purposes; Mastra
backend; 12 languages; version history; real-world review behaviour.

**Moderate (single source or inference from strong signals):** Expo/React Native as the
framework (named in the privacy policy, not in a binary); the per-make protocol split;
encrypted-library contents as "the tables and text"; ISO-TP and AT-shell layers (forced by
the hardware, not observed); the device-side Assist tool executor.

**Weak / unknown:** every byte-level protocol detail; storage engines; transport internals;
security control implementation; entitlement enforcement; session-replay masking; deep-link
configuration; anything about performance or memory beyond vendor claims.

**Not done here:** no IPA/APK acquired, no decompilation, no device or adapter, no packet
capture, no account created, no purchase made, no third-party asset redistributed. Direct
TLS access from the analysis sandbox to arbitrary hosts was blocked, so web evidence was
gathered through the analysis fetch tool and Apple's public lookup API; this is noted because
it bounds what "the site said" can mean.

**Reconstruction status.** This document is a _reconstruction plan at the system level_: it
identifies every component, the contracts between them, and the evidence still required at
each boundary. It is not a runnable reconstruction, and it deliberately does not guess
protocol constants — guessing there is how reverse-engineering documents become wrong.

## 17. Recommended next evidence

Ordered by information gained per unit of effort. All of these are analyses of software the
user is entitled to possess, using REA's own tools; none require modifying the app.

1. **IPA inventory (highest value).** With the user's own purchased IPA:
   `rea open-binary <path.ipa>`, then `project-apple-application-graph` over the inventory
   Evidence. Confirms: Expo/RN bundle layout, Hermes, native BLE/MFi/TCP modules, Firebase
   and Sentry frameworks, `NSBluetoothAlwaysUsageDescription`, MFi protocol strings, embedded
   entitlements, and the presence or absence of `AdSupport.framework` (the no-IDFA claim).
2. **Android APK via the JADX route.** The Play build is reachable with standard tooling and
   is often easier: `rea inspect-android-package` reaches resources, manifest permissions
   (`BLUETOOTH_SCAN/CONNECT`, `ACCESS_FINE_LOCATION`, `INTERNET`), and — critically — strings
   and asset files that the iOS encrypted-library design may leave in plain sight on Android.
3. **Demo-mode UI enumeration.** The app runs every screen without hardware. A simulator run
   plus the native UI bridge yields the complete screen tree, labels, and locked/unlocked
   states — a full IA map without a motorcycle.
4. **Assist traffic capture.** Point a test device at a mitmproxy instance using REA's capture
   tooling, then exercise Assist with a harmless question. Establishes the transport, the
   auth model, the tool-call schema, and what the server sends back — the least-documented
   subsystem in this analysis.
5. **Adapter bus capture.** With a bike and a dongle, log the AT/UDS exchange for identify →
   read codes → reset service on one known model. This converts §8 from inference to
   protocol truth and produces the first public record of the app's K-line behaviour.
6. **Store-API and site diffing.** Version 1.12+ release notes, the `bikes.html` counts, and
   the sitemap are cheap, high-signal change detectors for a single-maintainer product; a
   monthly diff would track capability growth (new makes, Secure Coding changes).

Each item closes specific rows in §15 and specific claims in §11; none of them should be
attempted by distributing the app or its extracted assets.

## 18. References

Primary (vendor / store):

- App Store: https://apps.apple.com/us/app/biketune/id6766461235
- iTunes Lookup API: https://itunes.apple.com/lookup?id=6766461235&country=us
- Google Play: https://play.google.com/store/apps/details?id=app.biketune
- Product site: https://biketune.app/ · bikes https://biketune.app/bikes.html ·
  compatibility https://biketune.app/compatibility.html · changelog
  https://biketune.app/changelog.html · support https://biketune.app/support.html ·
  privacy https://biketune.app/privacy · terms https://biketune.app/terms.html ·
  sitemap https://biketune.app/sitemap.xml
- Bike page example: https://biketune.app/bike/bmw-r1250gs-k50/ ·
  how-to example: https://biketune.app/how-to/bmw-r1250gs-coding/
- Assist host: https://assist.biketune.app/

Secondary (external, for protocol and framework context only):

- [3] Codox, BMW & MINI diagnostics — K-line vs D-CAN, `ATCEA` extended addressing, UDS/DoIP:
  https://codox.app/
- [1] EdiabasLib — BMW EDIABAS protocols (D-CAN, BMW-FAST, KWP2000, DS2):
  https://github.com/uholeschak/ediabaslib
- [2] Mastra Studio deployment documentation: https://mastra.ai/docs/studio/deployment
- [1] Mastra framework overview (agents, tools, workflows, memory, evals):
  https://ai-tldr.dev/learn/agent-frameworks/lightweight-typed-frameworks/what-is-mastra/

Companion documents in this directory:

- [`2026-12-12-biketune-ios-surface.md`](2026-12-12-biketune-ios-surface.md) — App Store
  metadata table and per-version release notes, transcribed for offline reference.
- [`2026-12-12-biketune-reconstruction.md`](2026-12-12-biketune-reconstruction.md) — the
  component-by-component reconstruction plan, required evidence per component, and the
  reconstruction's obligation ledger.
