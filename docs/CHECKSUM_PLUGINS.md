# Calibration checksum plugins

GuzziOnBoard includes two explicitly selected in-process Honda providers:
CBR1000RR 2012 US / 38770-MGP-A01 and CB500F / CBR500R MGZ-A03. Each is
locked to its specific XDF and original source-image hash; see `XDF_LIBRARY.md`.
Neither applies to other Honda calibrations or brands. Protocol-frame and upload checksums elsewhere in
the project are not interchangeable with calibration checksum fields.

Put trusted Python plugins in `~/.guzzionboard/checksums/`. A plugin defines:

```python
PROVIDER_ID = "owner.algorithm-v1"
NAME = "Documented ECU checksum"
VERSION = "1.0.0"
SUPPORTED_CHECKSUMS = ("Exact XDFCHECKSUM title",)
VERIFIED = False
NOTE = "Algorithm source, test vectors, ECU/software and physical test status"

def update(image: bytes, context: dict) -> bytes:
    # Return same-length bytes. Do not mutate unrelated calibration data.
    ...

def verify(image: bytes, context: dict) -> bool:
    ...
```

## Isolation

The application never imports a local plugin into the server process. Metadata
inspection and every calculation run in a fresh `python -I -S -B` subprocess
with a clean temporary working directory and environment. The worker applies:

- a four-second parent timeout and two-second CPU limit;
- a 256 MiB address-space limit, 1 MiB file-size limit, and low descriptor and
  child-process limits where the operating system supports them;
- an audit hook denying network sockets, subprocess/process creation,
  environment mutation, filesystem writes, and reads outside the plugin file
  and standard-library tree;
- redirected plugin stdout/stderr and a size-limited JSON/base64 protocol;
- two calculations in separate fresh workers, which must produce identical
  bytes, followed by provider verification;
- a plugin-file SHA-256 recheck immediately before execution.

This is strong process/resource containment against mistakes and ordinary
malicious behavior. It is **not** described as a perfect kernel-grade sandbox:
the plugin is still native Python code executed as the workstation user. Only
install code you are willing to trust. A future deployment requiring hostile
multi-tenant plugins should use an OS container/VM with a read-only filesystem
and disabled network namespace.

## Selection and provenance

Providers, including the bundled Honda providers, are never auto-selected. The chosen id must explicitly support every
checksum title declared by the XDF. Preview and build preserve image length,
refuse more than 4096 changed bytes, and record provider id/version/source,
plugin SHA-256, isolation mode, input/output hashes, verification claim, and
every changed byte range. This makes behavior reviewable; it does not prove the
algorithm correct on a physical ECU.

## TunerPro's own plug-in ABI is a different thing

`guzzionboard/tunerpro.py` inspects *TunerPro's* checksum plug-ins: native Win32
DLLs exporting the `MMCS*` ABI, selected from an XDF header's Checksums tab by
plug-in GUID and a calculator index (`calculationmethod`). Those are not GuzziOnBoard
providers and are never loaded, imported or executed here — the export table is
read as data out of a PE32 file. The two systems are not interchangeable: a
TunerPro plug-in has no `PROVIDER_ID`, no `SUPPORTED_CHECKSUMS` and no `VERIFIED`
claim, and a GuzziOnBoard provider cannot be dropped into TunerPro's plug-in
folder.

The Tools → General → TunerPro inspector accepts a user-selected PE32 DLL or
UTF-8 ADX up to 2 MiB and sends it to the connected GuzziOnBoard server for
read-only analysis; it is unavailable in the hosted demo. The returned
SHA-256 identifies the input. The server never loads or executes the DLL.

The ABI facts themselves can be recovered without loading anything:
`guzzionboard/tunerpro.py::inspect_checksum_abi` reads the identity block
(GUID, version, company, name, description — the order the
`MMCSGetChecksumPluginInfo` struct receives them), the four calculator-mode
titles and descriptions, the debug-log path and its row format, the
WIN32-facility HRESULTs and the struct sizes the calculator pre-checks
straight out of the PE32 bytes, and `tests/test_tunerpro_plugins.py` pins
those per-plugin values for all eleven vendored plug-ins. A fact the file
does not carry comes back empty, never as a plausible guess.

These ABI facts are read from TunerPro's own shipped plug-ins — the artifacts
TunerPro itself loads and field-uses — so per the project owner's validation
policy (2026-12-04) they are considered validated (`tunerpro.VALIDATION`).

Since the 6.0.540 setups were unpacked, that status extends to `SUM1.0`'s
arithmetic, which is no longer an unconfirmed half: the stock
`TPChecksumPlugin.dll` inside `SetupTunerProRT_v6_0_540.exe` implements it, and
`MMCSCalculateChecksum` (`0x100013a0`) shows a **word sum over the whole declared
range — the stored field is not excluded from its own sum** — read in the byte
order the caller's flag bit selects, then truncated to 8/16/32 bits and written
back. `guzzionboard/tunerpro.py::calculate_sum10` and `verify_sum10` implement
exactly that, and `tests/test_tunerpro_plugins.py` pins it with hand-computed
vectors.

What that still does not buy is a TunerPro *verdict* for an arbitrary XDF: the
`<XDFCHECKSUM>` element carries no endianness attribute, so which XDF construct
feeds the byte-order bit is unknown, and `verify_sum10` requires the caller to
state the order rather than guess it. These plug-ins also remain distinct from
GuzziOnBoard's own checksum providers — no `PROVIDER_ID`, no
`SUPPORTED_CHECKSUMS`, and still nothing loaded or executed.

See [TunerPro gaps](TUNERPRO_GAPS.md) §11 for the vendored-pack census and §12
for the SUM1.0 and factory findings with their VAs. The installers themselves are
read by `scripts/extract_inno7_installer.py`, which verifies every extracted file
against the installer's own SHA-256 table (46/46 for RT, 29/29 for Free) and never
runs them.
