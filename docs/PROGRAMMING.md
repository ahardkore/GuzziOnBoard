# Reading and writing ECU memory

Policy: [physical writes require explicit end-user acknowledgement](PHYSICAL_WRITE_POLICY.md).
Development authorization never substitutes for runtime consent or validation.

This document covers what GuzziOnBoard does when it touches ECU memory, what
it refuses to do, and exactly which missing piece of information causes each
refusal. Nothing here is aspirational: if the code cannot do something, the
reason is named.

For the reviewed 5AM flash contract, **source documentation can authorize hardware
programming without a GuzziOnBoard bench test**. See [source-backed authorization](SOURCE_BACKED_TUNING.md)
for the implemented opt-in, exact scope and readback limitations.

## The short version

| Operation | State |
|---|---|
| Read flash, IAW 5AM | Source-derived physical partial read attempt, with four blocks filled `FF` rather than read. Requires a SecurityAccess key provider. Synthetic integration tests only; not a verified backup. |
| Read flash, source-listed Honda IDs | Separate ECU-only experimental K-Line read for 60 source-derived ECM ID candidates (and a narrower four-ID CB500F option). Synthetic tests only; security can be rejected or cause lockout, and any output is a research file, not a verified backup. [Details](HONDA_VFR_RESEARCH.md). |
| Read flash, 7SM / 15M / 15RC / MIU G3 | Generic memory framework exists, but these family profiles expose no read capability because session, security, and/or region geometry are incomplete. |
| Read flash, P8 / 16M | Not exposed: no validated in-circuit read sequence is available here. P8 maps commonly live on a socketed EPROM that can be preserved with a programmer. |
| Read EEPROM, non-5AM families | Generic framework only; no incomplete family profile declares a hardware capability. |
| Backup with verification | Simulated flow tested. Physical 5AM partial reads cannot be marked verified backups or stored as base maps. |
| Image validation | Fully working. |
| Write / erase / program | 5AM source-sequence code is simulator-tested, but not a complete physical workflow. Hardware writing is disabled by default, but a separate per-session acknowledgement unlocks the implemented unverified 5AM writer. This is experimental, not physical approval; incomplete readback fails verification and recovery remains unresolved. |
| Write verification by read-back | Simulator-tested; not established on physical GuzziOnBoard integrations. |
| Interrupted-write recovery | Checkpoints and advice exist; actual hardware recovery is not established. |

## Why writing is gated rather than absent

An earlier version of this project refused to write at three separate layers
and described that as a safety feature. That was the wrong call: it is your
motorcycle, the GuzziDiag toolchain has been writing these ECUs for over a
decade, and a tool that cannot restore a backup it took is not a safe tool,
it is an incomplete one.

Writing is now a capability with preconditions rather than a prohibition. The
preconditions are:

1. An implemented, declared writable path exists (or the simulator overlay
   supplies one). Explicit acceptance can authorize the reviewed documented-source
   5AM flash contract without a local bench test. A separate acknowledgement can
   unlock an implemented-but-unverified hardware writer for the session. The on-disk
   catalog is not changed. Acknowledgement is not bench approval.
2. The ECU has been identified and the gate's observed engine state is stopped.
   For 5AM, a fresh `1A 80` response must first match the captured Drawing,
   Hardware, Omologation and Software fields. The mutable Tester field is
   excluded. Changed or unavailable identity revokes stale backup/writer
   authorization; matching labels do not prove a unique physical ECU.
   Running or unknown engine state is refused, including when an older token
   exists. For 5AM, the writer additionally requests a fresh two-byte RPM
   value (`21 30`) under the diagnostic lock after image preflight and before
   entering the programming session. Only exactly zero passes; no reply,
   malformed reply or even cranking-speed nonzero RPM refuses the write.
   This is a point-in-time check, not continuous engine monitoring.
   The writer then refreshes battery voltage using `21 3C`; a failed, malformed
   or below-minimum reading refuses before programming. This applies the
   existing configured voltage minimum and is not continuous power monitoring.
3. A backup exists and was verified by dual read, **or** the operator explicitly
   attested a separately obtained full backup. External attestation is an
   operator assertion, not an acquisition verified by this application.
3b. A **base map** is on file for this exact ECU and is still intact — the
   original verified calibration, kept in `~/.guzzionboard/basemaps/` and
   re-hashed before every write (see *Base maps* below).
4. The image passes every structural check.
5. Battery voltage is observed above 11.5 V.
6. The hardware checklist was accepted.
7. The operator typed the acknowledgement string exactly.
8. The image belongs to the **same hardware family** as the identified ECU —
   the `hardware-family` gate check compares the family digit of the ECU's own
   `IAW..HWnnn` answer against both the provenance identity captured with the
   image *and* the hardware strings embedded in its bytes. Flashing across
   families — an HW1xx image into an HW3xx ECU, or any other mix — bricks the
   ECU, and a file whose family cannot be established is refused rather than
   assumed fine. This check runs on the concrete image inside
   `write_region()`, so it cannot be bypassed by minting the confirmation
   token first, and it is part of the decision the UI renders before the
   confirmation dialog.

Every applicable check must pass before transmission. For the 5AM, upstream
source supports research on the sequence, not a GuzziOnBoard physical approval.
The default physical read remains partial. A readback with any unread synthetic
blocks now leaves a `verify_incomplete` checkpoint and raises verification
failure rather than returning `ok: true, verified: true`. There is no automatic
retry, rollback or recovery. This is stopped-engine programming, not live tuning
while the engine is running.

## Rehearsing the whole thing on the simulator

Because the simulator speaks the real wire protocol and implements the
complete flash cycle — unlock, RequestDownload, TransferData, TransferExit,
read-back — the web UI's entire write flow is exercisable with zero hardware:
check the adapter report, take the two-read backup (the session's own
`.json` sidecar keeps the provenance, and `FirmwareImage.from_file` reads it
back so a file backed up by this tool is flashable back), validate it, type
the acknowledgement, get the token, write, watch the read-back verify. Inside
such a session the capabilities panel says *Write supported: yes (simulated)*
and explains that on real iron the same view stays refused, with reasons.
Two seams make this honest rather than loose: enabling programming moves the
session into programming mode (restored on disable), and the simulated
capability overlay exists only while the simulator session exists —
`tests/test_simulated_flash.py` locks every one of those facts.

## The 5AM read sequence

The following is the beginning of a published `5am_util` transcript. The
physical GuzziOnBoard path sends the baud-switch request from tester `0x01`,
then switches its serial port to 64200 baud after the response. It selects each
16 KiB block separately and reads within a `0x4000..0x7fff` window; it does
not use the simulator's old contiguous bank model:

```
->  81                          StartCommunication
<-  C1 EF 8F                    keybytes
->  10 85                       StartDiagnosticSession, programming
<-  50 85
->  1A 80                       ReadEcuIdentification
<-  5A 80 ...  "96518407B  IAW5AMHW610 ... 2235SF01 ... 5AMQS"
->  10 0C 0C 09                 session + baud switch
<-  50                          tester address is now 0x01, not 0xF1
->  27 01                       SecurityAccess, requestSeed
<-  67 01 27 88 27 89           seed
->  27 02 DA 78 69 27           sendKey
<-  67 02
->  36 11 00 FE 02 01 00        TransferData, select block 0 (source transcript)
<-  76 11 02
->  36 21 00 40 00 20           read 0x20 bytes at 0x004000
<-  76 21 40 00 00 20 FA 00 00 02 FA 00 04 40 ...
```

GuzziOnBoard returns the region beginning with block 1, so its first block
selection differs from this block-0 transcript example.

Two things are worth noticing.

**`10 85` is accepted here but refused during live diagnostics.** The same
request returns NRC 0x22 once an ordinary `10 81` session is running. Both
behaviours are real; the ECU state is what differs. The simulator models
exactly this, and `test_programming_session_is_refused_once_diagnostics_are_running`
pins it down.

**Flash reads use TransferData, a nominally mutating service.** That forced a
change to the frame guard: `session_guard(..., purpose="read")` permits 0x36
without the programming opt-in, while still refusing RequestDownload (0x34)
and WriteMemoryByAddress (0x3D). Reading is not destructive and should not
require the same ceremony as writing.

## The 5AM write sequence

Transcribed from `write_firmware()` in 5am_util's `main.c` (the transcript
only covered reads, which is why the write sub-function used to be marked
`inferred`). The catalog carries every frame as data:

```
->  10 85 03                    programming session; line moves to 38400
<-  50 85
->  83 03 1E 02 0A 14 00        AccessTimingParameter (P2/P3/P4)
<-  C3 03 ...                   tester address stays 0xF1 ...
->  27 01                       ... except here, sent from 0x01
<-  67 01 <seed>
->  27 02 <key>                 the iaw5am-kwp-divmod answer
<-  67 02
->  3B 98 20                    writer record   - MANDATORY
->  3B 99 20 18 01 01           reflash date record
->  31 02 00 40 00 04 FF FF     arm the erase for 0x4000..0x4FFFF
->  33 02                       run the erase  (ECU streams status; wait)
->  34 00 40 00 33 04 C0 00     RequestDownload
->  36 <254 bytes>              TransferData of the ENCODED blob
    ... 1226 chunks, no sub-function ...
->  37                          RequestTransferExit
->  31 01 00 40 00 04 FF FF <sum16>   arm programming with the checksum
->  33 01                       program
```

Three details that are easy to get wrong:

**The upload is not the dump.** The wire payload is
`firmware.iaw5am_upload_blob(image)` — the eight magic bytes `C2 07 16 33 6F
EB B0 1D` followed by every flash byte transformed by an add/rotate/invert
pattern with an 8-byte period. The encoder is byte-verified against a
compiled copy of the original C, and its inverse decodes what the ECU holds
for the read-back verification. The program routine's argument is the plain
`sum16` of the flash payload minus its last two bytes — the ECU decodes
before it checks.

**The records are not optional.** 5am_util's comment is explicit: leave out
the `3B 98 20` writer record and the `3B 99 20` date record, and
RequestDownload fails. The simulator enforces this, and
`test_the_ecu_refuses_a_download_without_the_writer_records` pins it.

**The write session is not the read session.** No `10 0C 0C 09`, no switch
to tester address `0x01`: the session frame `10 85 03` itself moves the line
to 38400, and the tester address stays `0xF1` — except the `27` exchange,
which 5am_util sends from `0x01`. The catalog records all of this; the
simulator reproduces it.

### Region geometry

The region-shaped output spans `0x4000..0x50000`, or 311,296 bytes. The
source reader selects blocks 1 and 6–19 and fills blocks 2–5 with `FF`; those
64 KiB are placeholders, **not captured contents**. Block 0 is not included
in this region-shaped output. Source response metadata has not been shown to
correlate every reply to its requested block/address, so this remains an
experimental partial image, not an attested full read, verified backup, base
map or flash-ready file. It does not generate shared read provenance. Reconnect
after the rate-switched read before another operation. The original upstream reader takes approximately 20 minutes for its full 16-block
attempt; GuzziOnBoard hardware timing has not been measured.

The desktop **Single read** asks for consent to use the source-derived key for
that read only; rejection could cause a SecurityAccess lockout. It does not
change the persistent session key setting or authorize writing. It also offers
an explicit opt-in experiment to attempt blocks 2–5 using the same selector and 32-byte window commands. The
original reference skips them without explaining why; the later onboard-logger
flasher describes them as unserved. Neither their readability nor block
association has been established by GuzziOnBoard. A rejected or malformed response aborts the
whole job, without silently substituting placeholders or saving a successful
file. A successful attempt still produces a research-only image, never a
verified backup or write authorization. After one successful research read,
the desktop pre-fills the Maps image path and a `0x4000` region base without
selecting an XDF or replacing staged edits; the operator must establish
fitment and layout. The source transcript shows one reply
with `40 00 00 20` in the metadata, but this single example does not establish
its meaning for subsequent windows or identify the selected block. The newer
onboard-logger simulator returns fixed metadata for every window. Accordingly,
GuzziOnBoard checks framing, length and subfunction without claiming those
bytes echo offsets. This experiment and the baud-switch correction below have
synthetic tests only; GuzziOnBoard has not tested them on a physical ECU.

The source's write session changes the physical UART to 38400 immediately
after `10 85 03`, before sending timing parameters. The implementation now
performs that switch in order. A later [onboard-logger revision e301fc4](https://github.com/Vasiy/onboard-logger/tree/e301fc40000aad418125ded215a074c25135c327)
(MIT, Copyright 2026 Vasily; `LICENSES/onboard-logger-MIT.txt`) reports that
5am_util completed a write on a real bike and supplies a separate framed
Python flasher whose scripted tests replay its reported trace. Its code awaits
`73 02` following potentially hundreds of `7F 33 78` erase-pending replies,
uses extended-length framing for `37` and `31 01`, and notes final `33 01`
completion may be unconfirmed. GuzziOnBoard's simulator-oriented writer now
handles bounded pending streams without retransmitting, requires positive erase
completion, uses the extended forms, constructs the payload before erase, and
records when an erase may have begun. It treats a missing final positive as
uncertain, not success. These are synthetic-tested adaptations, **not a
GuzziOnBoard hardware test**. The upstream Python flasher was documented as
not yet wired into that project; the reported real write used 5am_util.

The physical writer remains disabled by default but can be explicitly
source-authorized without a local bench prerequisite. A complete acquired backup
and verification loop is still absent: readback after the write-speed session
needs a correctly restarted link and
final program completion is not established for every ECU. Recovery is not
established; do not treat the checkpoint advice as a proven recovery procedure.

## The SecurityAccess key

Service `0x27` is a seed/key challenge. The ECU sends four bytes, the tester
must answer with the right four bytes, and the algorithm is proprietary.

**GuzziOnBoard ships one key algorithm: `iaw5am-kwp-divmod`, transcribed from
`calc_key()` in 5am_util's source** (see `docs/PRIOR_ART.md` 1.1). It
reproduces both pairs published in that tool's transcript exactly:

```
seed 0x27882789 -> key 0xDA786927
seed 0x3CA93CAA -> key 0x0E816927
```

In seed terms (the seed is a 16-bit `X` followed by `X+1`):

```
key = (bswap16(X+1) div 161) << 24 | (bswap16(X) mod 200) << 16 | 0x6927
```

It is registered `verified=False` and never selected automatically. "Working"
means it matches the published pairs and is the algorithm a tool
that reports flashing a Guzzi-fitted IAW 5AM used; **not verified** here means
the GuzziOnBoard integration has not confirmed it on hardware. The 59M is
expected to share it (one family in the GuzziDiag tooling); no claim is made
for the 15x, 7SM or MIU families.

A wrong key is cheap once and expensive repeatedly: most ECUs lock the
security gate after a few failures, some with a timed penalty. So the tool
will not spray guesses at your ECU.

### Using the shipped-but-unverified key anyway

Reads and writes that need SecurityAccess refuse until the operator
explicitly accepts the unverified-key risk for the session. Any one of these
grants it, and every grant is recorded in the safety audit log:

- the **Accept unverified key providers for this session** checkbox under
  **ECU memory → SecurityAccess key providers** in the UI,
- `POST /api/security/unverified` with `{"accept": true}` (or
  `{"accept": false}` to withdraw it),
- the `allow_unverified_keys` flag on `POST /api/programming/enable` when
  opting into programming,
- `gate.accept_unverified_key_risk(True)` or the `allow_unverified_key=True`
  argument when driving the library in-process.

The acceptance is session-scoped and never persisted. Refusals keep saying
exactly how to grant it; nothing retries a rejected key for you.

### Supplying a key provider

If you have legitimately obtained the algorithm for your own ECU, drop a file
into `~/.guzzionboard/keys/`:

```python
ECU_ID = "5am"
NAME = "my-5am-key"
VERIFIED = True          # only if you have tested it on a real ECU
NOTE = "where this came from"

def key(seed: bytes) -> bytes:
    ...
```

It is loaded at startup and appears under **ECU memory → SecurityAccess key
providers**. Providers marked `VERIFIED = False` are never chosen
automatically.

## Image validation

Every check runs before a byte is transmitted.

| Check | Fatal when |
|---|---|
| size | Does not match the declared region exactly. |
| blank | Image is entirely `0x00` or `0xFF`. |
| vector table | No `FA 00 xx xx` interrupt table at offset 0. |
| entropy | Above 7.8 bits/byte **and** no vector table. |
| hardware | Embedded `IAWxxHWnnn` string disagrees with the ECU's. |

The vector-table test is the same idea GuzziDiag's writer uses to reject
encrypted `.ddg` files: a plain image begins with a recognisable jump table,
an encrypted container does not. Entropy alone is only a warning, because a
densely packed image can be legitimately high.

The hardware check is the one that matters most. The 7SM documentation is
blunt: *"Don't flash HW1xx versions in a HW3xx ECU and vice versa. You will
brick your ECU!"* GuzziOnBoard extracts the hardware string from both the ECU
and the image, compares the family digit, and refuses on mismatch. On the write
path this stops being a validator finding and becomes the gate's named
`hardware-family` check (precondition 8 above): it compares against the
provenance identity captured with the image as well as the embedded strings,
either disagreeing is fatal, and the refusal happens before the erase sequence
begins. The hosted demo carries a wrong-family fixture on its virtual bench
(the *wrong-family-demo* image a read leaves behind) so the refusal can be
watched at work: validate it, or aim the write at it — both refuse.

## Backups

A backup is **two full reads that agree byte for byte**. One read over a noisy
K-Line connection is not evidence of anything. If the two reads differ, the
backup is not saved and the error names the likely causes — adapter, ground,
battery — because a link that cannot read reliably must never be used to
write.

Each backup is saved with a JSON sidecar recording the ECU identity, all five
checksum forms, the hardware strings found inside, and the timestamp.

## Base maps

A verified backup proves *this read* worked. It does not prove there is still
a way back next week, after the laptop has been closed and the working
directory tidied. The base map is that guarantee, and it is mandatory:

* the **first** verified backup taken from an ECU is copied into
  `~/.guzzionboard/basemaps/<ecu>_<hardware>_<region>/` automatically, with
  its sidecar, and recorded in `index.json` with its SHA-256;
* later verified backups are filed alongside it as **restore points** — the
  original calibration is never overwritten. Replacing a base map is a
  separate, explicit action, and even then the old one is kept;
* the key is ECU id + hardware string + region, so a base map taken from an
  HW1xx ECU never counts as cover for an HW3xx one;
* before every write the file is **re-hashed**, not merely looked up. A base
  map that was moved, truncated or edited reports as missing and the write is
  refused by the `base-map` gate check;
* nothing in the vault is ever deleted by the application.

The UI exposes this as step 2b in the ECU memory view: one button that takes
the verified backup and files the base map in the same action, a field for
filing an image taken earlier (or by GuzziDiag), and a *Restore base map*
button that loads the stored image into the validate/write fields. Restoring
is an ordinary write — the same gate, acknowledgement and validation apply;
there is no hidden fast path back.

## Writing, step by step

```
check preconditions        gate evaluation, single-use token
hardware-family gate       ECU vs image family, on the concrete file
validate image             fatal findings abort
require verified backup    second, independent check
require intact base map    the vault is re-hashed, not trusted
checkpoint: starting
enter programming session  10 85, then the baud switch
unlock                     27 seed/key
checkpoint: erased         34 RequestDownload, or the family's erase sequence
transfer                   36 blocks
checkpoint: transferred
finalise                   37 RequestTransferExit
read back and compare      full re-read
checkpoint: complete
```

If the read-back does not match, the write is reported as **failed** even
though the ECU said it succeeded, and the error tells you not to power the ECU
down. A checkpoint file in `~/.guzzionboard/images/` records the phase reached,
the backup path, and phase-specific recovery instructions, which the UI shows
on the next connection.

## Hardware notes that actually matter

**Set the FTDI latency timer to 1 ms.** The default is 16 ms. Every block is a
request/response round trip, so 16 ms of dead time per block is the usual
reason a 30 minute read takes hours, and on impatient ECUs it pushes responses
outside the P2 timing window. The **ECU memory → Adapter pre-flight** panel
reads the current value from sysfs on Linux and can set it; elsewhere it tells
you where the setting lives.

**Do not write from a virtual machine.** USB serial timing through a VM is
unreliable, and the adapter check fails outright if it detects one.

**Use a charger.** A 7SM read is about 30 minutes; a backup is two of those.
Pull the headlight fuse or put the battery on a tender.

**Disable screensavers, sleep and virus scanners** for the duration.

## Sources

- `5am_util` by DoI — verified 5AM transcript, bench pinout, region geometry.
  <https://codeberg.org/DoI/5am_util>
- GuzziDiag toolchain changelogs, von-der-salierburg.de — tool inventory,
  per-family coverage, the HW1xx/HW3xx warning, the 1 ms latency requirement,
  the `.ddg` jump-table test, TesterCode `WLoad1039T`.
- ISO 14230-2 and ISO 14230-3 for framing and service semantics.

## What currently prevents a first read?

A diagnostic connection, an ECU memory reader, and an ECU writer are three
separate capabilities. The central safety decision allows `Risk.READ` without
a programming acknowledgement or previous backup. `ProgrammingService.read_region`
then needs an implemented reader and known region, and normally needs identity
and any required ECU security exchange; it does not require a verified backup.
The existing Harley Delphi CAN and J1850 research profiles expose diagnostics,
but neither profile has a calibration/memory reader in the ordinary ProgrammingService workflow.
Their protocol sessions accept only a limited set of diagnostic requests. The
read button is disabled for that missing implementation, not because a previous
backup or write opt-in is required. Removing the flag alone would not supply a
reader, a security exchange, or memory geometry. A separate opt-in Tools panel now attempts the source-scoped Delphi CAN read/write sequence, with a user-provided authentication payload and substantial limitations; see `HARLEY_TUNING.md`.

The write path has additional real restrictions: it requires an implemented and
profile-enabled writer as well as an armed gate, compatible image, verified
backup and other checks. Neither Harley writer nor physical 5AM writing is
currently enabled in this ordinary programming workflow; the separate Delphi
CAN Tools writer is experimental and does not use this gate. One source-scoped tune/calibration read can now automatically supply its research original and open write review; it does not prove completeness and is not freshly reread before that separately confirmed write. See `HARLEY_TUNING.md`. The physical 5AM read is an experimental **partial** read,
not a verified full backup or proof of full tuning. The simulator's generic
`0x23` direct-read model is not the physical 5AM banked reader; the direct
helper now refuses that variant on physical 5AM rather than sending the wrong
command.

Automatic read reporting does not supply a protocol: it is opt-in/configured
and currently accepts only a qualifying complete read using an already declared
reader and exact region geometry, not experimental/partial output. One report
can promote read-level metadata, but it does not create a reader or enable
writing; the hosted service's `read_supported` requirement therefore cannot
bootstrap an undeclared reader. This is a real limitation of the present
workflow, not evidence that all ECUs have already been unlocked.

The write-readiness decision also reports the declared writer and writable
region alongside safety preconditions, and does not mint a confirmation token
if either is unavailable. Previously the standalone gate could report all
policy checks satisfied even when the separate writer flag still blocked the
operation; the final write path nevertheless checked the flag.

## IAW 5AM experimental write builders (2026-11-04)

`guzzionboard/iaw_5am_write.py` builds the full documented 5AM write sequence
as frame BYTES only — every function requires the CONFIRM_TOKEN and nothing
opens a transport or touches an ECU (owner direction: writes = experimental
frame builders / local image patches only):

- `iaw5am_key_from_seed` — SecurityAccess key via the cited `iaw5am-kwp-divmod`
  provider (reproduces both published 5am_util seed/key pairs; `documented`,
  not bench-verified here).
- `write_session_frames` / `security_access_frames` / `identification_frames`
  / `erase_frames` / `download_frame` / `transfer_data_frames` (252-byte
  chunks to fit the KWP length byte) / `program_frames` / `full_write_plan`.
- `patch_local_image` — patches bytes into a local 5AM image copy and returns
  the re-encoded upload blob + checksum16 (`firmware.iaw5am_upload_blob`).

The immobilizer is not in this ECU (it lives in the 5AM-era Guzzi dash) and is
not touched; immobilizer material remains citation-only, legal-use-only.
`write_supported` in the catalog stays `false` against hardware: no verified
complete backup/recovery path exists yet.

## Ducati Panigale V2 dash service-reset builders (2026-11-04)

`guzzionboard/ducati_service_reset.py` — EXPERIMENTAL, token-gated, bytes-only
builders for the dash annual-service-indicator reset confirmed working by
slava-fm/moto-service-tool @ ac39e456 (MIT, `LICENSES/MotoServiceTool-MIT.txt`):
KWP2000-over-CAN to dash 0x7E3 (resp 0x7EB), ISO-TP single frames, payload
sequence transcribed verbatim from `reset-scripts/annual-service-reset.txt`
(`10 01`, `1A 91/93` reads, `31 09 00` routine, `33 09`, `32 09 00`, `3E 00`).
Author-confirmed success on the stated Panigale V2 fitment only — not validated
for other models. Dashboard service reminder only; not an ECU flash; nothing
immobilizer/odometer related. No transport is opened — frame bytes only.
