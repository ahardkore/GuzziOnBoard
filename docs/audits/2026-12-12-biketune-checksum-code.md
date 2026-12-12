# Finding the checksum code in Biketune

> **Integration caution:** This imported research is a set of unverified third-party claims; the underlying package, web pages and captures were not available for independent validation here. Static strings do not establish execution order, algorithms, vehicle fitment, signing, or ECU behavior. Do not use this report as a connection or programming procedure. See [integration review](../BIKETUNE_PATCH_INTEGRATION.md) for corrections.

Companion to [`2026-12-12-biketune-app-analysis.md`](2026-12-12-biketune-app-analysis.md)
§8.8. This is the practical answer to "the app needs a checksum to connect to some bikes —
where is that code?" It contains the two tools you need, in order, and the rule for deciding
which checksum you are actually looking for.

## First: decide which checksum you mean

The stack has three independent checksum-like gates, and they fail differently. Guessing wrong
sends you into the wrong file for a day.

| If the symptom is…                                              | You are looking for…                                    | Risk of confusion                                                                |
| --------------------------------------------------------------- | ------------------------------------------------------- | -------------------------------------------------------------------------------- |
| A K-line bike never answers, or answers garbage                 | **A. Frame checksum** (sum/XOR)                         | Low — this lives in the adapter and the K-line profile                           |
| A cheap dongle works for reads but BMW writes "not supported"   | **B. Adapter gate** (extended addressing / multi-frame) | Medium — no checksum byte is involved, despite the symptom                       |
| A write is attempted and the unit refuses or the app rolls back | **C. Coding-data validation** (Secure Coding 2.0)       | High — this is the one people call "the checksum", and it is the interesting one |

Details and protocol background are in §8.8. If you are not sure, run the hunt below and read
what it finds — the signal names tell you which of the three you hit.

## Step 1 — get a readable copy of the app

Static text search needs the package bytes. You must supply your own copy.

- **Android (best first target):** an `.xapk` / `.apk` you own. The hunt now takes the `.xapk`
  directly — no manual extraction — and reports package identity, ABIs, assets and every
  signal inside the nested APKs.
- **iOS:** only from a device you own, with your own Apple ID. An `.ipa` is a zip:
  `unzip -q app.ipa -d app/`. **App Store IPAs are FairPlay-encrypted**, so the Mach-O binary
  will not yield readable strings until it is decrypted by a tool on a jailbroken device —
  which is out of scope for this guide. The JS/assets may still be readable.

Do not proceed if you do not own a copy. Do not redistribute what you extract.

### Handling package files

Use only a copy you are authorized to inspect. Keep third-party packages and extracted
assets local; do not commit them to this repository or redistribute them. Availability and
licensing are not established by the imported report.

## Step 2 — run the static hunt

```bash
node scripts/biketune-checksum-hunt.mjs /abs/path/to/Biketune_1.11.0_APKPure.xapk
node scripts/biketune-checksum-hunt.mjs /abs/path/to/Biketune_1.11.0_APKPure.xapk --json > hits.json
```

The `.xapk` route needs no manual extraction. A plain `.apk`, `.ipa` or an already-extracted
directory works the same way. `--json` gives per-signal counts plus the full hit list; use it
when the console output truncates at eight hits per signal.

It walks the tree, scans text-like files, and ranks hits by how directly they answer the
question. Signal names map to the table above:

| Signal            | Meaning                                         | Next step                                          |
| ----------------- | ----------------------------------------------- | -------------------------------------------------- |
| `coding-checksum` | checksum/CRC math in the bundle                 | Open the hit; look at what calls it before a write |
| `secure-coding`   | Secure Coding 2.0 / signature-required path     | This is gate **C**; trace the refusal branch       |
| `ds2-xor`         | DS2 XOR framing                                 | Gate **A** for old BMWs; compare to `ds2Checksum`  |
| `k-line`          | KWP / ISO 14230 / ISO 9141 / BMW-FAST profile   | Gate **A** for the whole legacy profile            |
| `adapter-framing` | ELM327 AT commands, extended addressing, ISO-TP | Gate **B**; the adapter capability model           |
| `coding-block`    | coding pipeline, CAFD/NCD terminology           | The context around gate **C**                      |

A hit is a **lead, not proof**. Confirm by following the call site to the write, not by the
identifier's name.

## Step 3 — prove the algorithm with the toolkit

When the hunt shows a checksum function, reproduce it and check it against known-good frames
before you trust your reading:

```bash
node scripts/biketune-checksums.mjs --selftest
node scripts/biketune-checksums.mjs --k-line 81 12 f1 81 05   # ISO 14230 sum
node scripts/biketune-checksums.mjs --ds2 12 05 04 01         # DS2 XOR
```

The two primitives are the published standards:

- **K-line (ISO 9141-2 / ISO 14230-2):** 8-bit sum of all preceding bytes, modulo 256.
- **BMW DS2:** XOR of all preceding bytes, over `[address][length][data…]`.

If the extracted code does something _else_ — a CRC, a table lookup, a keyed hash — that is a
finding worth recording, and it points at gate **C**, not **A**. Do not "fix" the code to
match the standard; record the difference.

## Step 4 — confirm behaviour without a bike

The app has a demo mode that runs every screen with a simulated bike. Use it to confirm which
gate is being hit: a locked or failing write in demo mode is produced by the app's own coding
layer, so the error you see names the layer. This is read-only and needs no adapter.

## What this will not get you

- **The contents of the encrypted library.** It is downloaded and unlocked after App Attest, so
  a static search of the shipped bundle will not find the fault text, sensor tables, coding
  schemas or capability matrices. That is design, not an oversight (§11).
- **A working write path on a protected unit.** Knowing the checksum does not make a Secure
  Coding 2.0 unit accept data; it validates cryptographic protection and vehicle context (§8.8
  gate C).
- **Protocol constants for a bike you have not captured.** One bike's capture is one bike.

## Ethics and scope

These tools read, compute and report. They do not patch, re-sign, or bypass anything. Find the
checksum to **understand and reconstruct behaviour** and to fix your own adapter problems — not
to circumvent BMW's coding protection or to redistribute the vendor's data. If a step would
require defeating a protection measure, stop; that is outside this analysis.

## Suggested order if you have one evening

1. Extract the Android APK and run the hunt. Close the framework/transport/encryption questions.
2. Run `--selftest`, then compare the bundle's checksum functions to the two primitives.
3. Open the `secure-coding` hits and read the refusal branch — that is the code you are
   actually curious about.
4. Only then, if you want protocol truth for a specific bike, capture one session on your own
   bike and adapter (§17, item 5 of the analysis).
