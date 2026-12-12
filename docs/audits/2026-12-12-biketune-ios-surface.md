# Biketune (iOS) — store surface and metadata reference — 2026-12-12

> **Integration caution:** This imported research is a set of unverified third-party claims; the underlying package, web pages and captures were not available for independent validation here. Static strings do not establish execution order, algorithms, vehicle fitment, signing, or ECU behavior. Do not use this report as a connection or programming procedure. See [integration review](../BIKETUNE_PATCH_INTEGRATION.md) for corrections.

Companion to [`2026-12-12-biketune-app-analysis.md`](2026-12-12-biketune-app-analysis.md).
This file is a working reference: machine and human store facts, the per-version release-note
gist, the review corpus summary, and the cross-store differences. It records what the stores
say on 2026-12-12 so later changes can be diffed against it. Marketing prose is summarised,
not reproduced; short quotations are used where the exact wording matters.

## 1. Machine-readable identity

From `itunes.apple.com/lookup?id=6766461235&country=us` `[Observed]`:

| Field                                | Value                                                              |
| ------------------------------------ | ------------------------------------------------------------------ |
| `trackName`                          | Biketune                                                           |
| `trackId`                            | 6766461235                                                         |
| `bundleId`                           | `app.biketune`                                                     |
| `version`                            | 1.11                                                               |
| `currentVersionReleaseDate`          | 2026-11-27T17:53:11Z                                               |
| `releaseDate`                        | 2026-05-07T07:00:00Z                                               |
| `fileSizeBytes`                      | 211,691,520 (211.7 MB)                                             |
| `minimumOsVersion`                   | 16.4                                                               |
| `sellerName` / `artistName`          | Enum ehf                                                           |
| `artistId`                           | 1650944094                                                         |
| `sellerUrl`                          | https://biketune.app                                               |
| `primaryGenreName` / `genreIds`      | Utilities / 6002                                                   |
| `price` / `currency`                 | 0.00 / USD (free with IAP)                                         |
| `averageUserRatingForCurrentVersion` | 4.7368 (114 ratings)                                               |
| `trackContentRating`                 | 4+                                                                 |
| `languageCodesISO2A`                 | NL, EN, FR, DE, IS, IT, JA, KO, PL, PT, RU, ES                     |
| `supportedDevices`                   | iPhone 5s → iPhone 18 class, all iPads, iPod touch 6/7 (universal) |
| `features`                           | `iosUniversal`                                                     |
| `isVppDeviceBasedLicensingEnabled`   | true                                                               |

`[Observed]` supplemental from the App Store page:

| Field                 | Value                                                                                                                 |
| --------------------- | --------------------------------------------------------------------------------------------------------------------- |
| Seller / copyright    | Enum ehf · © 2026 Birkir Gudjonsson                                                                                   |
| Category / age        | Utilities · 4+                                                                                                        |
| Languages (display)   | English + 11 more (Dutch, French, German, Icelandic, Italian, Japanese, Korean, Polish, Portuguese, Russian, Spanish) |
| Compatibility         | iOS/iPadOS 16.4+, macOS 12.0+ on M1+, visionOS 1.0+ (designed for iPad; not verified for macOS)                       |
| In-app purchases      | **Biketune Pro — $14.99**, **Biketune Assist — $4.99**                                                                |
| Family Sharing        | Supported (Pro; Assist is excluded)                                                                                   |
| Accessibility         | "The developer has not yet indicated which accessibility features this app supports"                                  |
| Related apps carousel | GS-911wifi, MotoScan, MotoPhix, AdMore Connect, SCHUBERTH SC2, Tech-Air, LookOver                                     |

## 2. Cross-store developer identity `[Observed]`

|                | App Store         | Google Play                                                                                                                        |
| -------------- | ----------------- | ---------------------------------------------------------------------------------------------------------------------------------- |
| Developer name | Enum ehf          | Liquid ehf                                                                                                                         |
| Developer id   | 1650944094        | 6492253436214116437                                                                                                                |
| Category       | Utilities         | Auto & Vehicles                                                                                                                    |
| Installs       | —                 | 1K+                                                                                                                                |
| Last update    | 1.11, 2026-11-27  | listed 2026-11-26                                                                                                                  |
| Rating         | 4.7 (114)         | not shown in fetched page                                                                                                          |
| Content rating | 4+                | Everyone                                                                                                                           |
| Data safety    | label table below | "No data shared with third parties"; collects personal info, financial info + 5 others; encrypted in transit; deletion requestable |

The Terms of Service names **Liquid ehf** (kt. 491026‑0730, Reykjavík) as the contracting
entity, which matches the Play developer, not the App Store seller. See analysis §15 item 1.

## 3. iOS privacy labels `[Observed]`

**Data linked to you**, purpose _App Functionality_:

| Category     | Data types                           |
| ------------ | ------------------------------------ |
| Purchases    | Purchase history                     |
| Contact info | Email address, name                  |
| User content | Photos or videos, other user content |
| Identifiers  | User ID                              |
| Diagnostics  | Crash data, performance data         |

**Data not linked to you**, purpose _Analytics_: usage data → product interaction.

These labels correspond to Sign in with Apple (contact info), Assist (photos, content),
Sentry/Firebase (diagnostics), GA4 (product interaction) and StoreKit (purchases). The
labels do **not** mention "other diagnostic data" even though support reports can carry VIN
and fault codes — presumably because that upload is user-initiated and transient.

## 4. Feature claims (listing, summarised)

**Free:** engine and instrument-cluster fault codes with plain-language descriptions and a
shareable mechanic report; live sensor values in metric or imperial; programming info (VIN,
control-unit names, part numbers); next service date and distance; tyre pressures and sensor
status; garage with service and fault history; compatibility check; demo mode.

**Pro (one-time):** service reset including bike clock; clearing codes; coding with plain
language options (units, DRL, TPMS thresholds) and a pre-write backup; adaptations; guided
procedures (ABS bleeding, throttle-body sync, suspension/windscreen calibration, actuator
tests); TPMS sensor pairing; every control unit.

**Assist (subscription):** manual-grounded chat with page citations for the exact BMW model;
reads fault codes and live values; asks before touching the bike; monthly with first week
free.

**Bikes claimed:** BMW from pre-CAN K-line to current — S 1000 RR/R/XR, M 1000 R/RR,
R 1200/1250/1300 GS and RT, R nineT, R 12, R 18, F 650/700/750/800/850/900, G 310,
K 1200/1300/1600, C and CE scooters, air/oilhead boxers, BMW-era Husqvarna. Coding excluded
on **BMW Secure Coding 2.0** (R 1300 range, CE 02, many 2025 models). Ducati, Honda and
Triumph (Preview, 169 models) get codes, live data and service functions, no coding.

**Adapters claimed:** coding-grade = UniCarScan UCSI‑2100, OBDLink CX, OBDLink MX+,
vLinker BM+; service-grade = most BLE adapters (Veepeak OBDCheck BLE+, Vgate iCar Pro,
vLinker MC+); clones often fail on BMW; round 10-pin socket needs a 10→16-pin cable.

**Privacy claim (verbatim, worth checking against a binary):** "Your garage, sessions and
adapter logs stay on your phone… No advertising SDKs and no cross-app tracking." and "The app
needs an internet connection the first time you open it. After that, diagnostics work
offline."

**Disclaimer:** not affiliated with BMW Motorrad, Ducati, Honda or Triumph; model and
chassis names describe compatibility only.

## 5. Release-note gist, iOS (1.0 → 1.11)

App Store dates are authoritative here. Each row is the substance of the note, condensed.

| v     | Date       | Substance                                                                                                                                                                                                                                                                                                                                                                                                                                                                       |
| ----- | ---------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1.11  | 2026-11-27 | Ducati/Honda/Triumph added (169 models, "Preview", workshop-tool-derived, unproven on every bike); six alternate app icons; TPMS unit correctness on coded clusters; BMW fault-code description links restored                                                                                                                                                                                                                                                                  |
| 1.10  | 2026-11-05 | Fault codes grouped into Happening now / Stored / Info memory; "Clear now empties the store it shows"; ~10× live values per unit + sensor picker; per-block coding validation with automatic restore of original coding on refusal; DDC/Dynamic ESA suspension calibration; TPMS pair/enter/delete; coding and live data for pre-2013 K-line; optional Apple sign-in later in Settings → Account for iCloud backup; adapters show photo + capability; less memory, faster start |
| 1.9   | 2026-09-30 | K-line support for 2004–2013 R 1200 (GS/RT/R/ST/S) and pre-2018 F 800 (round-plug cable required); service-reset fixes on OBDLink MX+/STN; date and clock writes fixed; honest failure when cluster does not confirm a write; Korean added (12 languages); first-launch blank-page bug fixed; vLinker MC+ verified on a real bike                                                                                                                                               |
| 1.8   | 2026-08-06 | Coding redesigned: 20+ options, presets, safer editing, backups; fault codes gain detailed documentation; adaptations and live data show proper names/units; TPMS, actuator tests and ECU software history redesigned; 2024+ F 800 GS supported; reliability and performance work                                                                                                                                                                                               |
| 1.7   | 2026-07-08 | Bluetooth Classic adapters (OBDLink MX+ and other compatible) alongside BLE                                                                                                                                                                                                                                                                                                                                                                                                     |
| 1.6   | 2026-06-20 | Public apology for a regression shipped in the previous build; stability fix; "should not have made it into production"                                                                                                                                                                                                                                                                                                                                                         |
| 1.5.1 | 2026-06-18 | Incident-fix release                                                                                                                                                                                                                                                                                                                                                                                                                                                            |
| 1.5   | 2026-06-17 | Guided brake bleeding with step-by-step pump-cycle prompts; equipment configuration read-out (factory options); clearer actuator-test names; live data faster with smarter polling, pause/play; broader bike coverage                                                                                                                                                                                                                                                           |
| 1.4   | 2026-06-04 | Share a scan as a clean readable report (bike details, VIN, odometer, chassis, codes by unit with status and description; built on device, shared via system sheet); plain-language error guidance (no response = ignition off; bus error = adapter/ignition/wrong profile; rejected command = clone that cannot keep up) with technical detail one tap away; more translation across 11 languages                                                                              |
| 1.3   | 2026-05-30 | Live engine data (RPM, coolant, intake and oil temperature, lean angle, twist grip, metric/imperial); offline library of model names, fault descriptions, sensor lists and coding options; coding in plain language with TPMS thresholds in bar or psi; ECU-aware scanning (only units the bike has); clone detection, adapter switching mid-connect, lock-up recovery; M 1000 R, S 1000 XR, R 1300 family; tidier year ranges                                                  |
| 1.2   | 2026-05-20 | Service reset for legacy BMW K-bikes (MRKOMBI / KWP2000): clock sync, next service date, mileage, reset-everything; automatic Bluetooth reconnect with "Reconnecting…" indicator; over-the-air update cadence with beta channel; one-tap BLE scan                                                                                                                                                                                                                               |
| 1.1   | 2026-05-13 | Service reset on hexhead boxers and pre-CAN K-bikes; find a BLE adapter inside the app; reconnect when the adapter drops; turn on beta updates in Settings → About                                                                                                                                                                                                                                                                                                              |
| 1.0   | 2026-04/05 | Fault codes, live data, freeze frame and programming info for BMW and OBD-II bikes; service reset, fault clearing, adaptations and actuator tests with Pro; demo mode and compatibility check                                                                                                                                                                                                                                                                                   |

`[Observed]` two notes that matter architecturally:

- The 1.4 note contains the best public description of the **error taxonomy** (no response →
  ignition; bus error → adapter/ignition/profile; rejected command → clone). A reconstruction
  should treat these three classes as first-class typed errors.
- The 1.9 note's "the app tells you honestly instead of guessing" and the 1.10 "writes your
  original coding back and tells you what happened" are **verification-after-write** semantics,
  not best-effort writes.

## 6. Site changelog vs store changelog `[Observed]`

The website changelog (last fetched 2026-12-12) covers "1.0" through "1.8" plus an Android
entry, and **omits 1.9, 1.10 and 1.11**. Its dates and contents differ from the App Store for
1.1 and 1.2 (e.g. site 1.2 is "Refreshed design and languages · 19 May 2026"; App Store 1.2
is the legacy K-bike service reset). The site also groups 1.8 as "July to September 2026".
The site's Android section describes Google sign-in → Drive backup, BLE/classic/Wi‑Fi
adapters and separate Pro purchases per platform.

Practical rule for future work: **use the App Store history for iOS facts, the Play listing
for Android facts, and the site only for product positioning.**

## 7. Review corpus summary `[Observed]`

Five reviews visible on the listing page, all with developer replies. Themes, not verbatim:

| Reviewer       | Bike            | Content                                                                                                                                     | Developer reply gist                                                                                                 |
| -------------- | --------------- | ------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| Les Hall       | G 310 GS        | Tried an OBDLink **LX** first; it did not work with iOS; a cheap Veepeak BLE dongle worked and the app then ran the service reset           | "The LX can't connect to an iPhone. A Bluetooth LE adapter like your Veepeak can."                                   |
| TivoR1         | 2024 G 310 GS   | Reset service date and mileage with an old **Wi‑Fi** Foseal dongle; could not back-date the service date (error), only "today" was accepted | "Try the earlier date again on the latest version. If it fails, send a compatibility report from Settings, Adapter…" |
| bitter printer | BMW             | Praised power and simplicity; disabled **comfort turn-signal auto-cancel** via coding; praised support                                      | Confirms the coding change works                                                                                     |
| EntraCO        | BMW (two bikes) | Bought to cycle ABS modules during brake flush; got more than expected; likes phone-only workflow                                           | —                                                                                                                    |
| piewars123     | 2014 R 1200 RT  | vLinker + OBD adapter; cycled ABS during a brake flush and reset the service reminder; cheaper than GS-911                                  | Thanks; notes the adapter/bike detail helps other RT owners                                                          |

`[Derived]` what these reviews establish that the marketing does not:

1. **Wi‑Fi dongles work on iOS** (contradicting the adapter guide's BLE/Classic framing).
2. **OBDLink LX does not work on iPhone** (BLE vs Classic/SPP confusion is the single most
   common buyer error).
3. **Date validation exists** on at least the G 310 cluster — a back-dated service can be
   rejected.
4. **Coding changes have real user-visible outcomes** (auto-cancelling indicators disabled),
   matching the "Timed Turn-Signal Cancel / Comfort Turn Signal" options listed on the
   R 1250 GS coding page.
5. **ABS cycling during a brake flush is a mainstream use case**, not a niche one.

## 8. Android build surface (APKPure mirror, 1.11.0)

`[Observed]` on 2026-12-12 from the APKPure listing for `app.biketune`. Useful because the
Android build exposes manifest facts the iOS listing cannot, and because it publishes the
integrity values needed to check any supplied package.

| Field                 | Value                                                              |
| --------------------- | ------------------------------------------------------------------ |
| Version / size / date | 1.11.0 · 178.6 MB · 2026-12-08                                     |
| Architecture          | `arm64-v8a` only (no armeabi or x86 splits listed)                 |
| Package               | `app.biketune`                                                     |
| Signature (SHA-1)     | `ec8199c77d25a2d21cb0dc40e1e04127eec56a67`                         |
| XAPK SHA-256          | `0fc53c2b5f33f945c6dea2fb5739e0432c98a5048d6d567af01fe1d54e1a7c43` |
| APK SHA-1             | `a864b384b823a894194f2d38a256f5e48e18d0f6`                         |
| App licence           | "Required" — `com.android.vending.CHECK_LICENSE` is declared       |

Version history with sizes `[Observed]`: 1.9.1 = 151.7 MB (2026-10-16), 1.10.0 = 162.1 MB
(2026-11-10), 1.11.0 = 178.6 MB (2026-12-08). `[Derived]` +27 MB across two releases is
consistent with shipping the 169-model Ducati/Honda/Triumph dataset in 1.11.

**The 40 declared permissions, grouped by what they imply** `[Derived]`:

| Cluster         | Permissions                                                                                   | Reading                                                                                |
| --------------- | --------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------- |
| Bluetooth       | `BLUETOOTH`, `BLUETOOTH_ADMIN`, `BLUETOOTH_SCAN`, `BLUETOOTH_CONNECT`                         | Both legacy and Android 12+ BLE/Classic paths; matches the BLE + Classic adapter claim |
| Network         | `INTERNET`, `ACCESS_NETWORK_STATE`, `CHANGE_NETWORK_STATE`                                    | Library unlock, telemetry, Assist; Wi‑Fi adapter sockets                               |
| Continuity      | `FOREGROUND_SERVICE`, `WAKE_LOCK`, `RECEIVE_BOOT_COMPLETED`, `POST_NOTIFICATIONS`             | Explains the 1.7 claim that trips and garage changes save while the phone is locked    |
| Assist media    | `CAMERA`, `MODIFY_AUDIO_SETTINGS`                                                             | Photo/video questions and the engine-sound recording path                              |
| Legacy storage  | `READ_EXTERNAL_STORAGE`, `WRITE_EXTERNAL_STORAGE`                                             | Pre-scoped-storage file handling (reports, exports)                                    |
| UI              | `VIBRATE`, `SYSTEM_ALERT_WINDOW`                                                              | Haptics; the overlay permission is the one to explain — see below                      |
| Identity        | `USE_BIOMETRIC`, `USE_FINGERPRINT`                                                            | An app-lock feature that the store copy never mentions                                 |
| Billing/push    | `com.android.vending.BILLING`, `c2dm.permission.RECEIVE`, `BIND_GET_INSTALL_REFERRER_SERVICE` | Pro purchase, FCM, install attribution                                                 |
| Launcher badges | Samsung, HTC, Sony, Huawei, Oppo, `me.everything` badge permissions                           | A notification-badge helper library, not product behaviour                             |
| Framework       | `app.biketune.DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION`                                       | React Native / Expo internal receiver guard; corroborates the Expo inference in §7.2   |

**Two things worth flagging** `[Derived]`:

1. `SYSTEM_ALERT_WINDOW` is unusual for a diagnostic app and is not explained by any public
   feature description. It permits drawing over other apps. Plausibly a live-data overlay or a
   debug tool from a bundled library; `[Unknown]` without the binary, and worth resolving before
   repeating the "no cross-app tracking" framing as a complete statement about the Android build.
2. `CHECK_LICENSE` plus APKPure's "licence required" note means the Android build performs a Play
   licensing check, independently of the App Attest path used for the iOS library unlock. So the
   two platforms gate differently: Attest/Integrity for data, licensing for purchase.

**Store-date discrepancy** `[Observed]`: the same 1.11.0 build is dated 2026-11-27 on the App
Store, 2026-11-26 on Google Play, and 2026-12-08 on APKPure. The mirror date is a republication
date, not a release; see §15 item 3 for the broader changelog divergence.

## 9. Store-page details worth re-checking later

- The "What's New" block and the version-history block can diverge; both were read here and
  agree on 1.11.
- The listing's accessibility row is still empty — unusual for a v1.11 app with 4.7 stars.
- The related-apps carousel (GS-911wifi, MotoScan, MotoPhix) is a useful proxy for the
  competitive set the store itself considers closest.
- App Store promotional text can be A/B-tested and change without a version bump; diff the
  description, not just the version number.
