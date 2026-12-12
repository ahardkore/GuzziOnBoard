# Biketune — reconstruction and verification plan — 2026-12-12

> **Integration caution:** This imported research is a set of unverified third-party claims; the underlying package, web pages and captures were not available for independent validation here. Static strings do not establish execution order, algorithms, vehicle fitment, signing, or ECU behavior. Do not use this report as a connection or programming procedure. See [integration review](../BIKETUNE_PATCH_INTEGRATION.md) for corrections.

Companion to [`2026-12-12-biketune-app-analysis.md`](2026-12-12-biketune-app-analysis.md).
That document describes what the app is. This one describes **how to reconstruct it**, with
the REA toolchain this repository ships, and — more importantly — what each reconstruction
step is allowed to claim and when it must stop.

The whole point of a reconstruction plan is to keep three things separate that are easy to
confuse: (a) what we observed, (b) what we can rebuild from observation, and (c) what only
the binary or a motorcycle can tell us. The plan below is written so that no step silently
promotes (b) or (c) into (a).

## 1. Reconstruction scope decision

Before running anything, decide what is being reconstructed. The three defensible scopes are
different products and need different evidence:

| Scope                                              | Deliverable                                                                         | Minimum evidence                                                                   | Authority                                                    |
| -------------------------------------------------- | ----------------------------------------------------------------------------------- | ---------------------------------------------------------------------------------- | ------------------------------------------------------------ |
| **A. Behavioural model** (this document's default) | A component map, contracts, state machines and feature matrix that explains the app | Public store/vendor evidence; demo-mode UI; no binary needed for the top-level map | Read-only analysis                                           |
| **B. Protocol reimplementation**                   | A client that can talk to the same bikes over the same adapters                     | A bus capture from a real bike + adapter, or a Binary's protocol layer             | Needs a target and an adapter; write authority is the user's |
| **C. Full reimplementation**                       | A runnable app with the same feature set                                            | All of B, plus the data tables (which are encrypted and server-gated)              | Needs its own datasets; see §7                               |

Writing this down matters because the encrypted library makes scope C **not reachable by
decompilation alone** — the fault-code text, sensor tables, coding schemas and capability
matrices are delivered encrypted and unlocked by App Attest. A clone cannot be produced by
extracting the app; it requires independently sourced automotive data. Say so early.

## 2. Component inventory and required evidence

Each row is a component of the reconstruction, the public evidence that already fixes its
contract, and the evidence still required to implement it faithfully.

| #   | Component                        | Contract fixed by public evidence                                                                                           | Still required                                                                         | REA route                                                            |
| --- | -------------------------------- | --------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------- | -------------------------------------------------------------------- |
| C1  | App shell + navigation           | 3-tab shell + Assist bubble, connection pill, per-feature readiness dots, demo mode (`assets/screens/*.webp`, how-to pages) | Exact route names, state ownership, locked-row behaviour                               | Demo-mode UI enumeration (simulator + native UI bridge)              |
| C2  | Bike profile & capability matrix | Per-model pages give units, free/Pro split, coding availability, adapter requirement (`/bike/<slug>/`)                      | Schema, how 352 models are keyed, how chassis codes map to profiles                    | IPA/APK bundle inventory; asset strings                              |
| C3  | Fault-code registry              | Three fault stores, unit-prefixed codes, plain-language text, shareable report                                              | Actual code→text data, unit addressing, per-store clear commands                       | Encrypted library (blocked) or independent DTC sourcing              |
| C4  | Live-data catalogue              | ~10× values per unit since 1.10, sensor picker, only on-screen values polled                                                | PID/DID tables per ECG, scaling, units                                                 | Binary + bus capture                                                 |
| C5  | Diagnostic transport             | BLE / MFi Classic / TCP; adapter identity shown as `IOS-Vlink`, `vLinker BM-IOS`                                            | GATT service/characteristic UUIDs, MTU handling, port                                  | IPA/APK inventory; bus/network capture                               |
| C6  | Adapter command layer            | AT shell, clone detection, lock-up recovery, protocol profiles per adapter                                                  | Exact AT sequences, timing, retry policy                                               | Bus capture (ble→UART) is the only clean source                      |
| C7  | Framing (ISO-TP / K-line)        | Multi-frame writes required for coding; K-line needs coding-grade adapters for clock writes                                 | Addressing mode per generation, block sizes, timeouts                                  | Bus capture on a known bike                                          |
| C8  | Session/ECU engine               | ECU-aware scanning; per-unit jobs; UDS/KWP/BMW job sets; secure-coding refusal                                              | Service IDs, job encodings, session handling, security access                          | Bus capture + binary                                                 |
| C9  | Service reset                    | Fields, four actions, read-back confirmation                                                                                | Cluster request encoding per generation; date-window validation seen in a G 310 review | Bus capture on one bike; review-driven edge cases                    |
| C10 | Coding pipeline                  | Backup → per-block validate → write → read-back → rollback on refusal; presets; per-unit schema                             | Option→block compilation, checksum/signature handling, Secure Coding 2.0 detection     | Binary + bus capture                                                 |
| C11 | Actuator/guided procedures       | ABS bleed front/rear circuits, DDC/ESA calibration, throttle sync, windscreen, idle                                         | Step state machines and safe ordering                                                  | Binary; vendor guide pages; never guess actuation order              |
| C12 | TPMS                             | Read pressures/status; pair/enter/delete sensor IDs                                                                         | Sensor ID encoding per RDC generation                                                  | Bus capture                                                          |
| C13 | Garage/history/storage           | Local DB; iCloud KVS per-unit coding backup; Drive appDataFolder on Android                                                 | Schema, migration history                                                              | IPA/APK; on-device DB inspection (user's own device)                 |
| C14 | Entitlements                     | StoreKit/Play Billing; non-consumable Pro; platform-specific                                                                | Local caching, offline grace, restore semantics                                        | Binary; store sandbox testing                                        |
| C15 | Library unlock                   | App Attest / Play Integrity gates an encrypted data pack                                                                    | Format, key handling, offline cache policy                                             | Binary (read-only static analysis)                                   |
| C16 | Assist client                    | Chat, photos (4 frames from video), bike-read tools behind an allow-list, anonymous install id, VIN last-7                  | Transport, tool schema, confirm UI, server auth                                        | Traffic capture (mitmproxy) + Mastra API shapes                      |
| C17 | Assist server                    | Mastra deployment at `assist.biketune.app` (Studio gated by sign-in)                                                        | Agent/tool/workflow layout, model routing via OpenRouter, retention                    | Traffic capture + vendor-stated behaviour only; Studio is auth-gated |
| C18 | Telemetry                        | Sentry (+replay 10%/100%), Crashlytics, GA4 (no-IDFA build), EAS Observe                                                    | Init parameters, DSNs, masking config                                                  | Binary: static inspection of SDK config and entitlements             |
| C19 | Localisation                     | 12 languages; adapter messages, fault messages, ABS readings translated                                                     | String catalogue location                                                              | Bundle inventory (`*.lproj`, `values-*`)                             |
| C20 | Design system                    | Dark theme, amber/red semantics, SF-like type, large touch targets                                                          | Tokens, spacing, iconography                                                           | Screenshots + simulator UI tree                                      |

## 3. Evidence ladder

Use the strongest available evidence for each claim, and record which rung produced it.

| Rung | Evidence                                | What it can support                                                                      | What it cannot                                          |
| ---- | --------------------------------------- | ---------------------------------------------------------------------------------------- | ------------------------------------------------------- |
| 0    | Store listing, vendor docs, screenshots | Behavioural model, pricing, feature matrix                                               | Protocol, internals, actual runtime                     |
| 1    | Demo-mode UI tree from a simulator      | Screen inventory, labels, locked states, navigation                                      | Anything requiring a bike                               |
| 2    | Static bundle inspection (IPA/APK)      | Modules, frameworks, permissions, entitlements, SDK config, string tables, asset formats | Live protocol values, server behaviour                  |
| 3    | Bus capture (bike + adapter)            | Exact AT/UDS/KWP bytes for the captured model                                            | Behaviour on other models; safety of untested actuation |
| 4    | Server traffic capture                  | Transport, auth, tool schema, retention                                                  | Server-internal logic                                   |
| 5    | Independent automotive data             | Fault text, coding schemas, sensor tables for a reimplementation                         | That they match Biketune's own tables                   |

A claim at rung 0 must not be written as rung 3, and a single-model rung-3 capture must not be
generalised to the 121-model BMW matrix. Every per-model claim needs its own capture or an
explicit "unverified for other models" note — this is the same rule the vendor applies in its
own "Preview" labelling, and it is the right standard here too.

## 4. Tool routing in this repository

The route below uses REA's shipped commands; consult `docs/` for the authoritative flags and
`rea --help` for the current surface.

```bash
# C2/C5/C13/C15/C16/C18/C19 — static iOS structure (user's own purchased IPA)
rea open-binary /path/to/app.ipa --json
rea project-apple-application-graph '{"inventory_evidence":[<inventory_artifact Evidence>]}'
# Look for: Payload/App.app layout, Hermes/*.framework, Expo modules, native BLE/MFi/TCP
# modules, Firebase*/Sentry* frameworks, UISupportedExternalAccessoryProtocols,
# NSBluetoothAlwaysUsageDescription, and AdSupport.framework (should be absent).

# C5/C18 — Android parity, often the easier static target
rea inspect-android-package /path/to/app.apk --json
# Manifest permissions, SDK config (Firebase/gms), assets, string resources.

# C1 — demo-mode UI enumeration (read-only; simulator)
# Start the app in Demo mode, then use the native UI bridge to dump the element tree per
# screen. No writes, no adapter.

# C3/C4/C6/C7/C8/C9/C10/C11/C12 — protocol truth
# Requires: one known bike + one known adapter + a passive capture point.
# Use bridge/mitmproxy for TCP dongles; for BLE, capture on the host UART side or with a
# dedicated sniffer. Record adapter identity first: the tier gates what the app will attempt.

# C16/C17 — Assist traffic (user's own account, harmless question)
# mitmproxy with the app's certificate; capture: request/response, tool definitions,
# confirmation flow, and what the server echoes back. Do not capture other users' data.
```

Rules that apply to every route above:

- **Read-only first.** No step in this plan requires modifying, patching, or re-signing the
  app. If a step would, it is out of scope for a reconstruction and belongs to a separate,
  explicitly authorised investigation.
- **Own your targets.** IPA/APK of a paid app you purchased, your own device, your own
  account, your own bike. No captured data from other users.
- **Do not redistribute assets.** The library, the screenshots, the bike images and the
  adapter photos are the vendor's. A reconstruction reproduces **behaviour and contracts**,
  not artwork or text.
- **Never guess actuation order.** ABS bleed, suspension calibration and coding writes are
  the three places where a wrong reconstruction damages hardware. If the capture is missing,
  the component is "unknown", not "approximated".

## 5. Contract sketch (what a reimplementation must satisfy)

These are the interfaces the public evidence is sufficient to fix. They are written as
behavioural contracts, not as code, because the byte-level details are not yet known.

**5.1 Session contract**

```text
connect(adapter) -> { adapter_identity, adapter_class, transport }
identify() -> { vin, chassis_code, model_profile, ecu_list, software_levels }
capability(feature) -> Full | Partial | NotSupported
read(feature, target) -> Result<data, TypedError>
write(feature, target, payload) -> Result<Confirmation, TypedError>
```

`TypedError` must distinguish at least: `NoResponse` (ignition off), `BusError` (adapter /
ignition / wrong profile), `RejectedCommand` (clone or unsupported), `UnitRefused` (coding
validation), `Timeout`, `AdapterLost`. The vendor's 1.4 note enumerates the first three
explicitly; the last three follow from the coding and reconnect notes.

**5.2 Write contract** — a write is not complete when bytes are sent:

```text
backup(unit) -> snapshot            # before first write, per unit
for block in plan(unit, settings):
    validate(block) -> accepted | refused
    if refused: restore(snapshot); report(reason)     # automatic rollback
write(block) if accepted
verify(unit) -> confirmed | unconfirmed               # read-back, never assume
```

**5.3 Fault memory contract** — three stores per unit, with per-store clear:

```text
read_faults(unit) -> { current: [], stored: [], events: [] }
clear(unit, store) -> Result<(), TypedError>   # store-scoped, never a blanket wipe
```

**5.4 Assist tool contract** — the least-documented boundary:

```text
tool: read_fault_codes(bike)      confirm_required = true
tool: read_live_value(bike, id)   confirm_required = true
tool: read_service_data(bike)     confirm_required = true
tool: clear_fault_codes(bike)     confirm_required = true   # only write the app performs
# absent by design: service reset, coding, adaptations, actuator tests
```

If a rung-4 capture shows any write tool beyond `clear_fault_codes`, that is a finding worth
publishing — the Terms of Service make a clear claim to the contrary.

## 6. Verification matrix

A reconstruction claim is verified when the check in this table passes. "Blocked" means the
evidence needed is not obtainable without a binary, a bike, or an account.

| Claim                                 | Check                                                                                                                                          | Status                               |
| ------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------ |
| Framework is Expo/React Native        | Bundle contains `ExpoModulesProvider`/`EX*` frameworks or `expo` module record; Hermes binary present                                          | Blocked (no IPA)                     |
| No advertising ID                     | `AdSupport.framework` not linked; binary lacks `ASIdentifierManager` symbols; `$RNFirebaseAnalyticsWithoutAdIdSupport` present in config/plist | Blocked                              |
| BLE + MFi + TCP transports exist      | CoreBluetooth usage strings; `UISupportedExternalAccessoryProtocols`; `Network`/socket symbols                                                 | Blocked                              |
| Library is encrypted and server-gated | Embedded asset is high-entropy/encrypted; App Attest symbol/entitlement present; unlock call at first launch                                   | Blocked                              |
| Three-store fault model               | Bus capture shows distinct read responses per store and a store-scoped clear                                                                   | Blocked (no bike)                    |
| Coding backup/rollback                | Bus capture shows read → write → read-back and a restore write on induced refusal                                                              | Blocked                              |
| Assist backend is Mastra              | Server headers/routes consistent with Mastra; Studio page already observed                                                                     | Partly verified (rung 0: page title) |
| Assist write allow-list               | Capture shows only `clear_fault_codes` as a mutating tool                                                                                      | Blocked (no account)                 |
| 352-model / 7-make inventory          | `bikes.html` counts and per-make sums                                                                                                          | Verified (rung 0)                    |
| 169 = Ducati + Honda + Triumph        | Arithmetic on published counts                                                                                                                 | Verified (rung 0)                    |
| Service-reset read-back               | Capture shows a read after write on a cluster write                                                                                            | Blocked                              |

Only two rows are verified, and both are arithmetic on public pages. That is the honest state
of this analysis — and the reason the plan exists rather than a fabricated protocol spec.

## 7. What cannot be reconstructed from the app

These are the honest limits, and a clone attempt hits them all:

1. **The automotive data.** Fault text, sensor tables, coding option schemas, per-model
   capability matrices. Encrypted, server-unlocked, and in any case derived from BMW workshop
   information. Reimplementing the app is not the same as reimplementing the data, and the
   data is most of the value.
2. **Per-model safety knowledge.** Which coding block is safe to touch on which software
   level, and which actuator sequence is valid for a given ABS generation. This is
   field-verified knowledge accumulated through user reports; it is not in the bundle.
3. **Store and attestation trust.** A reimplementation cannot claim App Attest integrity, and
   cannot legitimately unlock the vendor's library. Any attempt to do so is outside
   reconstruction and into circumvention — do not.
4. **The server-side agent.** Assist's value is the manual corpus plus retrieval plus prompt
   design; a capture reveals the interface, not the corpus.

A legitimate reconstruction therefore targets **scope A** fully, **scope B** for a specific
bike with a capture, and treats **scope C** as a new product that must source its own data.

## 8. Obligation ledger

Each open obligation with its owner, the evidence that closes it, and what must not be claimed
until it closes.

| ID  | Obligation                                                       | Closes with                              | Until then, do not claim                                            |
| --- | ---------------------------------------------------------------- | ---------------------------------------- | ------------------------------------------------------------------- |
| O1  | Confirm framework and JS runtime                                 | Rung 2 bundle inspection                 | "It is React Native" as fact (it is inference from Expo/EAS naming) |
| O2  | Confirm transport implementations                                | Rung 2 (frameworks, plist, entitlements) | "Wi‑Fi port N", "MFi protocol string X"                             |
| O3  | Recover fault-code/clear encodings                               | Rung 3 capture                           | Any protocol byte sequence                                          |
| O4  | Recover service-reset encodings and date rules                   | Rung 3 capture                           | That a back-date is always accepted/rejected                        |
| O5  | Recover coding pipeline behaviour                                | Rung 3 capture with induced refusal      | That rollback works as described beyond the vendor note             |
| O6  | Recover actuator step machines                                   | Rung 3 capture, one procedure at a time  | Any actuation order                                                 |
| O7  | Map Assist transport and tools                                   | Rung 4 capture                           | That the allow-list is client-only or server-only                   |
| O8  | Verify telemetry claims (no IDFA, VIN redaction, replay masking) | Rung 2 + a redacted rung-4 capture       | "No tracking" or "VIN removed" as verified fact                     |
| O9  | Resolve entity/changelog/ToS inconsistencies                     | Fresh store/vendor pages                 | A single authoritative vendor identity                              |
| O10 | Verify per-make coverage claims                                  | Rung 3 per make, or vendor confirmation  | That Ducati/Honda/Triumph work on a given bike                      |

The ledger is deliberately conservative. It is cheaper to leave a row open than to publish a
protocol detail that a rider then trusts while working on brakes.

## 9. Order of work

If this plan is executed, do it in this order — each step makes the next cheaper, and the
first three need nothing but a laptop:

1. **O1/O2** static bundle inventory (iOS + Android). Half a day, closes the framework,
   transport, permissions, SDK and encryption questions.
2. **C1** demo-mode UI enumeration. One session, produces the full screen and state map.
3. **C20** design tokens from screenshots + UI tree. Cheap, and needed for any prototype.
4. **O7** Assist capture with the user's own account. One session, closes the least-documented
   subsystem.
5. **O3/O4** one-bike capture: identify → codes → service reset on a well-understood model
   (an R 1250 GS or a G 310 GS, both heavily represented in reviews).
6. **O5/O6** only after O3/O4 are solid, and never on a bike that is not expendable.
7. **O9/O10** keep current by diffing the store pages and `bikes.html` counts monthly.

Everything that touches the motorcycle stays last, and nothing that touches it is written down
as a recommendation until it has been captured end-to-end.
