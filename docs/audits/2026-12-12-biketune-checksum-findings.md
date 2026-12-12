# Biketune checksum findings — from the shipped 1.11.0 bundle — 2026-12-12

> **Integration caution:** This imported research is a set of unverified third-party claims; the underlying package, web pages and captures were not available for independent validation here. Static strings do not establish execution order, algorithms, vehicle fitment, signing, or ECU behavior. Do not use this report as a connection or programming procedure. See [integration review](../BIKETUNE_PATCH_INTEGRATION.md) for corrections.

**What this is.** Static findings from the real, verified Android build of Biketune 1.11.0,
answering the question "the app requires a checksum to connect to certain motorcycles."
Everything below is quoted from the shipped artifact, not inferred from documentation.

**Provenance.** XAPK `Biketune_1.11.0_APKPure.xapk`, 187,277,340 bytes, SHA-256
`0fc53c2b5f33f945c6dea2fb5739e0432c98a5048d6d567af01fe1d54e1a7c43` — **matches the hash published
by APKPure** before the bundle was opened. Inner `app.biketune.apk` (126 MB) contains
`assets/index.android.bundle` (15.9 MB), the **unencrypted React Native JavaScript bundle**.
The per-make data packs (`assets_library_packs_*db.enc`) remain encrypted; the code does not.

**Method.** Read-only static string extraction from the JS bundle. No execution, no patching,
no emulator. Quoted strings are the app's own literals.

---

## 1. What the strings can and cannot establish

The imported report attributes several strings to a static Android bundle. We have not
independently inspected the artifact or its provenance. Even if present, literals establish
neither execution order nor the vehicle, transport, algorithm or branch in which they run.

## 2. Adapter commands are not K-line checksum evidence

`ATFCSM0`, `ATFCSH` and `ATFCSD` configure CAN ISO-TP flow control, not K-line
checksums. On ELM327, mode 0 is automatic flow control, not user-defined mode. A
contiguous list of commands does not establish a connection sequence, and no claim is made
that these commands fix K-line connections. `ATSP5` selects ISO 9141-2 on a standard ELM;
a string mentioning its rejection does not prove runtime behavior on an adapter.

## 3. Identification is not session initiation

KWP service `1A` is Read ECU Identification; `10` is Start Diagnostic Session and `81`
is StartCommunication. Strings alone do not prove when, or on which bike, these are sent.
Frame checksums and ECU image checksums are separate concerns.

## 4. Coding validation remains unknown

Names such as `signCodingBlocks`, `signAddresses` and error text referring to validation
signatures are leads only. They do not establish signature format, whether the app or ECU
computes it, write order, rollback behavior, or equivalence with BMW Secure Coding 2.0.
No signing, coding or programming implementation follows from these strings.

## 5. Reported checksum annotations (unverified)

Distinct from the write signature, the bundle ships **diagnostic-table annotations** for
_checksummed sensor/actuator payloads_:

| Literal                                                                                                | Applies to                                   |
| ------------------------------------------------------------------------------------------------------ | -------------------------------------------- |
| `CRC8_SAE_J1850 checksum over D0 to D6 (see Key tab)`                                                  | Ducati (Panigale V4 MotoGP/SBK WCRC context) |
| `CRC8_SAE_J1850 checksum over D1 to D7 (see Key tab)`                                                  | Ducati, second layout                        |
| `CRC8_SAE_J1850 checksum over D1 to D7 (see Key tab)` (alt phrasing, `awesome checksum over D1 to D7`) | repeated in the table metadata               |

`[Derived]` So for **Ducati** the app documents `CRC8_SAE_J1850` over a 7-byte window, with the
byte offset varying by record layout (`D0–D6` vs `D1–D7`), and a "Key tab" the user is told to
consult. This is a _data_ checksum in the diagnostic tables, not the K-line frame checksum and
not the coding signature — a third, separate thing.

> **Note on the algorithm latitude:** `CRC8_SAE_J1850` conventionally uses polynomial `0x1D`
> with init `0xFF` and final XOR `0xFF`. That is the standard meaning of the name; the exact
> parameters used by Biketune are **not established** by strings alone and must be confirmed
> from the encrypted packs or a bus capture.

## 6. Evidence boundary

The reported annotations are leads for offline comparison, not proof of ECU payload layouts,
parameters, or vehicle support. The independently implemented frame calculator in
[the integration review](../BIKETUNE_PATCH_INTEGRATION.md) deliberately leaves all byte
positions and the algorithm to the user and never alters an image.

## 7. What remains unknown

- The **encrypted packs** (`hondadb.enc` 41 MB, `ducatidb.enc` 13.7 MB, `bmwdb.enc` 13.5 MB,
  `triumphdb.enc` 2.8 MB, `keysv2db.enc` 1.4 MB) were not decrypted; they hold the fault text,
  sensor tables and coding schemas. Strings in the JS bundle _describe_ their contents, but the
  data itself is gated (§11 of the analysis).
- Whether `signCodingBlocks` **computes** or merely **places** the signature page. The strings
  show it requires page addresses; they do not prove a local signing algorithm. A bus capture of
  one coding write would settle it.
- Exact `CRC8_SAE_J1850` parameters as used in the Ducati tables.
- The `K0\d\d` regexes in the reply validators suggest **adapter-internal key/baud codes**; their
  meaning was not resolved.

## 8. Reproduction

```bash
# parts on main (Targets/ + root), 13 volumes, 115.1 MB packed
python3 -c "import py7zr; py7zr.SevenZipFile('full.7z').extractall('out')"
sha256sum out/biketune.xapk     # must equal 0fc53c2b...4e1a7c43
unzip -p out/biketune.xapk app.biketune.apk > app.apk
unzip -p app.apk assets/index.android.bundle > bundle.js   # 15.9 MB, plaintext
grep -o 'ATFCSD[0-9A-F]*' bundle.js                          # CAN flow-control lead
grep -o 'signCodingBlocks[^"]*' bundle.js                    # signature-page gate
grep -o 'CRC8_SAE_J1850[^"]*' bundle.js                      # data checksums
```

## 9. Standing caveats

This is analysis of **your own copy** for **understanding and repair** — not for circumventing
BMW's coding protection. The precise coding validation mechanism and runtime behavior are not established. The encrypted packs are the vendor's IP and were not touched.
