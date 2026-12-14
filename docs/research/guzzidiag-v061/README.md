# GuzziDiag V0.61: offline research integration

This patch preserves the prior static-analysis work and exposes a small,
**offline-only** research API. It is not a working diagnostic protocol, a
simulator, or a vehicle programming implementation. It neither registers a
catalog profile nor opens a port. In particular it does not authorize writes,
change the safety gate, or send the `2zlp` token. Do not substitute an
assumed frame format or the 5AM protocol to fill the remaining gaps.

## Evidence and scope

Grades: **O** = instruction observed; **D** = arithmetic/control-flow
inference; **I** = interpretation; **U** = unresolved; **X** = external,
not evidence of this target; **S** = synthetic hypothesis, not evidence.
Absolute addresses below refer to the extracted PE32 executable, SHA-256
`383b19a49be006189e650711fe296b5edd0169d0e5205d470e378f04bafa0b31`,
inside `vendor/guzzidiag/tools/GuzziDiag_V0.61.zip` (SHA-256
`9f1b945dafa33c42c3646a76003b350a0310b96b665ef595daf8f9e64d32789d`).
This patch contains no executable or capture. Tests are synthetic, not hardware
validation. The CAN build was not subjected to the pending differential pass.

* **O:** Various builders store `21 <identifier>` in descriptor fields;
  traced identifiers are `33`, `34`, `36`, `37`, `58`, `82` and `97`
  (for example `0x403901`, `0x40f04b`, `0x42a5b9`). The service-byte
  interpretation is **I/X**. Values' physical meanings are **U**. These are
  descriptor payloads, not proven complete wire frames.
* **O/D:** Traced readers combine bytes at descriptor offsets `+0x1d` and
  `+0x1e` as a big-endian word (`0x403930`–`0x403944`). These are not proven
  offsets within a wire response. Response envelope, status, integrity and
  correlation remain **U**.
* **O:** `0x43f5e4` reads and compares four bytes from a file against `1zlp`
  and `2zlp`. Only the magic comparison is reproduced; a match does **not**
  validate the rest of an image, its compatibility, or its safety to use.
* **O:** `0x43f574` opens a handle, writes four bytes `2zlp`, waits 28 ms,
  stores the handle and returns without a `ReadFile` on that traced path. The
  path and meaning of that write, any echo, and ECU connection state are not
  established by this observation. It is not modeled as a live handshake.
* **O/D:** The mode-2 path in `0x40aa3d` accumulates bytes starting at `0x10`.
  Its scratch buffer and transmit pointer have different offsets; the
  accumulator's wire placement, inclusion and role as checksum are **U**.
  The `dest+4` and `dest+2` transmission paths are distinct. The helper
  `0x43d67b` returns a handle/success indication, not a write byte count;
  descriptor `+0x08` is a declared length, not a wire-length authority.
* **O/D:** Separate traced serial configurations include 10400 and 7812 baud;
  they are not an established end-to-end rate sequence for every ECU. The
  constant at `0x45e0cc` is `2.0f`, not a divisor table.
* **U:** Complete wire framing, response envelope, integrity, write service
  and block fields, security-access coverage, CAN transport and ECU family.
  Absence from a traced path is not proof of absence elsewhere. The related
  5AM material is **X** and its seed/key, DIDs and flash sequence must not be
  transplanted. The 7SM identification is an **S/I** hypothesis, not fact.

The historical [SPEC draft](SPEC.md) and [report draft](REPORT.md)
are included to preserve the full analysis, including synthetic alternatives
and disassembly addresses. **They contain contradictory and superseded claims**;
this README controls the integration boundary. In particular do not follow
claims in the drafts that exact wire bytes, a frame checksum, a reply to 2zlp,
a part-number meaning for identifiers `33`/`34`, or a complete ECU family
identification have been established. The proposed synthetic layouts are
experiments to falsify, not supported packet formats. The older `proto.py`
sketch was intentionally not integrated: it assumes an unproven wire format,
response length and purge behavior.

## Offline API and tests

`guzzionboard.protocol.guzzidiag_v061_research` exposes:

* `local_identifier_payload(did)` — the two observed descriptor payload bytes,
  restricted to traced identifiers; not a packet encoder.
* `descriptor_value(snapshot)` — the two-byte descriptor extraction; not a
  response parser, validity check or interpretation.
* `container_magic(prefix)` — the four-byte file magic comparison only.
* `mode2_accumulator(data)` — the observed arithmetic only, not a checksum.

Run without a serial device:

```sh
python -m unittest discover -s tests -p 'test_guzzidiag_v061_research.py'
```

Before a hardware implementation is considered, capture both directions for
identified targets, map descriptors to actual reads and writes, verify length,
checksums and error handling, reconcile all variants and independently review
the authorization/safety boundary. A local synthetic test cannot establish
vehicle compatibility. No live hardware test was performed for this patch.
