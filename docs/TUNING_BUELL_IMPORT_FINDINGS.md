# Buell offline image admission: incomplete reads and narrowed text values

2026-12-07. Static installer analysis plus an isolated offline stream reference.
No vendor method, installer, ECU transport or downloaded program was executed.
The reference opens only the caller-selected local input read-only, reports JSON
to stdout and does not modify images. The application independently enforces the
same admission rule at its own import boundary: ``guzzionboard/buell_epr.load_read``
refuses an image whose byte count does not match a declared page geometry (and a
text dump whose pages are short, duplicated or out of range) instead of accepting
a short read, so nothing is padded or silently truncated.

## 1. Binary import discards the actual read count

The SHA-pinned EcmSpy installer and `Eeprom.dll` identities and selected method
bodies are retained in [evidence.json](../experiments/tuning-installers/evidence.json).
IL offsets include the method header, consistent with prior reports.

`EepromFile.ReadBinary`, token `0x06000023`, RVA `0x25f4`:

| Offset | Observation |
| --- | --- |
| `0x0039–0x003e` | Copies stream length into `_length` |
| `0x006a–0x0096` | Rejects a zero-length file |
| `0x0099–0x00a4` | Allocates `_dataBuffer` using `_length` |
| `0x00aa–0x00b2` | Sets `_dataSize` from the allocated buffer length |
| `0x00cc` | Calls `System.IO.Stream.Read(byte[], int, int)` |
| `0x00d1` | Discards the returned byte count with `pop` |
| `0x00d2` | Leaves to normal completion at `0x0148` |

There is no retry-to-fill loop or equality check against the returned count.
The count is lost at the producing boundary; later buffer length cannot recover
it. A positive short read can leave the remaining new-array bytes at zero while
`_dataSize` still describes the entire requested extent. The method does reject
empty files and catches exceptions: this is not a claim that it accepts every
invalid file. Whether a concrete platform/FileStream produces a short read on
this path was not exercised. The modeled counterexample establishes the logic
hazard, not a Windows runtime reproduction.

The caller `Ecm.ReadFile`, token `0x060000fe`, RVA `0x967c`, calls `ReadBinary`
at `0x00c5`, then sets `_fromFile` true at `0x00cb–0x00cc` without receiving an
actual byte count. This flag is source state, not an integrity verdict. The
already documented hard-coded `OpenOrCreate`/`ReadWrite` opener is unchanged;
this reference instead opens its input `rb` and never creates a missing image.

## 2. Text import narrows a parsed integer to a byte

`EepromFile.ReadText`, token `0x06000024`, RVA `0x2784`:

- `0x027a` supplies NumberStyles `515` (hex plus leading/trailing whitespace).
- `0x027f` calls member reference `0x0a000024`, `System.Int16.Parse`.
  Direct metadata inspection resolves that owner; signature hex `0002060e1169`.
- `0x0290–0x0292` loads the parsed value, applies unchecked `conv.u1`, and stores
  it into the byte array. There is no intervening byte-range guard.

Thus a representable hexadecimal Int16 token such as `0100` can narrow from 256
to byte 0. This is distinct from rejecting malformed/non-numeric text or checking
the total number of bytes: the method has count checks at `0x02c6` and `0x032f`,
but they do not restore the lost numeric range. No vendor runtime execution was
used to claim reproduction. A future text importer should use a format-defined
byte grammar/range, not silently normalize over-wide tokens. This pass does not
add a second text-format implementation.

## 3. Bounded complete-read reference

[`buell_image_read.py`](../experiments/tuning-installers/buell_image_read.py)
owns one interpretation only: **does this offline binary stream contain exactly
the caller-supplied expected number of bytes through EOF?** It does not infer an
ECU family or duplicate the layout/snapshot analyzers.

- Repeats short positive reads until the selected extent is filled; then checks
  EOF. It never trusts file length metadata or pads absent bytes.
- Rejects early EOF, extra data, I/O failure (including failure during the final
  EOF check), and invalid/non-binary producer results.
- Bounds expected length to 65,536 bytes as a local resource policy, not a
  discovered ECU limit. Reads at most 4,096 bytes per call and observes at most
  one byte beyond the selected extent. Invalid extents are rejected before reads.
- Returns immutable bytes only after complete acceptance; failures carry a code
  and observed-byte count, not a partial image. No shared previous-result slot.
- The function leaves caller-owned streams open. The CLI owns its read-only file
  handle, closes it before reporting success, and emits only extent/hash facts.
- A blocking read can still block: no timing, concurrent-file consistency,
  acquisition freshness, physical durability or independent verification claim.

The short-read test uses the synthetic `ABCDEFGH` input. A one-shot read with
three-byte delivery into an eight-byte new buffer yields `ABC` followed by five
zero bytes; the stricter reference collects all eight actual bytes. Other tests
cover empty/truncated/excess input, malformed producer output, resource bounds,
late errors, immutable prior results, CLI exit codes, missing files and no writes.
This synthetic stream is not an ECU or vendor emulator.

### Real cached-input CLI checks performed

```sh
python3 experiments/tuning-installers/buell_image_read.py \
  _reference/tuning/buell-search/downloads/kz6fittycent/XBTune/tests/fixtures/owner/BUEIB_xbtune.xpr \
  --expected-size 1210
python3 experiments/tuning-installers/buell_image_read.py \
  _reference/tuning/buell-search/downloads/ecmdroid/ecmdroid/app/src/androidTest/resources/BUEIB.eeprom \
  --expected-size 1210
```

The owner fixture passed the selected 1,210-byte extent and retained SHA-256
`9893eedaf637109c9ff6d69d7f6d266c8ab39ae1208f7a0147ffcd0d4359bd0f`.
The 1,206-byte EcmDroid fixture was rejected with `premature_eof`, observed 1,206,
exit 1: no four-byte extra region was invented. That fixture is not universally
invalid; it simply does not satisfy the explicitly selected extended extent.
Raw owner bytes are not republished. Acquisition/provenance limitations remain
those in the [capture search](BUELL_CAPTURE_REPOSITORY_SEARCH.md).

## 4. Integrity disposition

The selected binary import method supplies no calibration-checksum verification;
its normal completion is not such a proof. The newly traced text method likewise
shows parsing, selection and counts, not a recovered integrity algorithm. This
is a claim about these examined methods, **not** exhaustive proof that no other
host method or controller validates a checksum/signature. An accepted length,
SHA-256, transport XOR and successful readback are separate facts; none alone
establishes image applicability, authentic controller state or calibration safety.

The reference always reports `identity_authenticated`,
`calibration_integrity_verified`, `full_firmware_proven` and
`programming_authorized` as false. Its expected extent is explicitly caller
supplied. The checksum-algorithm gap is still open; adding a guessed checksum
would weaken rather than close it. No vendor/upstream fix or capability gate was
changed. The [full-family ledger](TUNING_BUELL_COMPLETION_STATUS.md) remains binding.

## Verification and cost

**101 tests pass**: two new real-artifact regression tests and ten new offline
stream/CLI tests. All seven saved inventories/outputs match regeneration. Python
compilation, local report links and whitespace checks pass. The known dnfile
warning remains visible when emitted by the full test run.

Fresh-wrapper CLI on warm cached owner input: wall **0.037 s**, CPU **0.036 s**,
peak child RSS **15,296 KiB** (`wait4`). No equivalent-work baseline or cold run;
agent token costs and process-family memory beyond this non-spawning child are
unmeasured. No performance improvement is claimed.
