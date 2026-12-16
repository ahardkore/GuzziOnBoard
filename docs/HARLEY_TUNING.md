# Harley Delphi tuning research

## Source and fitment

[HarleyECUTool, in rob9206/lawflo, commit
`6255518dc9118d960efa42d6d9dc975926bbd579`](https://github.com/rob9206/lawflo/tree/6255518dc9118d960efa42d6d9dc975926bbd579/ZOOSH_ECU-main/HarleyECUTool)
describes Delphi ECUs in roughly 2014–2020 models. It describes a 160 KiB
calibration read at `0x7D8000` and a 16 KiB tune at offset `0x1C000`
(corresponding to read address `0x7F4000` and source-reported write address
`0x4000`). The repository has an example calibration and extracted tune;
we compared the bytes and confirmed that the example's 16 KiB region matches
its extracted file exactly. No firmware, customer files, VINs or authentication
payloads are distributed here. That one example does not establish compatibility
of the mapping with every Harley model, ECU, or software revision.

The source also describes CAN/ISO-TP read and write tooling. Its wiring
instructions differ between the ECU Dump and ECU Tool subprojects, and the
sample dump metadata leaves part number and serial blank. It uses a
capture-derived authentication payload of unknown cross-ECU compatibility; its SHA-256 verification is a file
integrity check, not a documented calibration checksum algorithm. Source code
has an MIT text **and** a personal/educational-only disclaimer; no code or
firmware was copied from it. Another source,
[Harley-Davidson-TC265](https://github.com/jakka351/Harley-Davidson-TC265/tree/f4aa1e3197da9d21e95b90cf7dc762c694410356),
notes security, secondary bootloader and read/write services but does not
provide complete steps in its README and has no detected license.

## Using the workspace

In **Tools → Harley Delphi offline calibration-region workspace**, explicitly
select this layout, choose a raw 160 KiB calibration or 16 KiB tune, and
inspect it locally. Optionally select a second file of either size to compare
tune-relative byte ranges. For a 160 KiB first file the tool can export a new
16 KiB research copy, with both the source and region SHA-256 displayed. You
can also select a 16 KiB replacement as the second file, explicitly confirm
it is the intended replacement, inspect the differences, and export a new
160 KiB research calibration with only the tune region replaced. Source,
replacement, and output hashes are displayed; neither input is modified. This
does not verify that the replacement originated from the source calibration.
The desktop host saves exports without overwriting an existing file; the
browser downloads them. Files are processed in the
page, not uploaded to a remote service; the desktop export is sent only to the
local host. Tool containers such as Centurion `.ori` are not interpreted.

**This is not full Harley tuning.** File size and SHA-256 do not identify a
bike or establish calibration integrity, compatible table definitions,
checksums, signatures or a safe tune. The exported region has no checksum
correction, and must not be treated as flash-ready. This feature does not send
frames, read or write a physical ECU, or bypass existing programming gates.
A matching definition, ECU-specific authentication/session implementation,
calibration checksum/signature handling, robust read-back and recovery behavior
are still needed for an integrated tuning and programming workflow.

## Editing a user-supplied Delphi definition (local workstation)

A separate research export is now available through **Firmware → Maps & tables**.
It uses an XDF you provide and does not assert that its labels, scaling, byte
order or fitment are correct. No Harley XDF or tune values are bundled.

1. Put your XDF in `~/.guzzionboard/xdfs/` and click **Reload**. Clear **Only
   definitions for this ECU** if it does not appear. Supply the absolute path to
   a raw 16 KiB tune or 160 KiB calibration. Obtain these separately: the
   experimental live memory panel can obtain a source-scoped read. The XDF must describe the
   selected file and be uncatalogued; other catalogued families and definitions
   marked research-only cannot use this export.
2. Check the displayed XDF address base. It is subtracted from XDF addresses to
   locate bytes in the file. Blank uses a generic guess, **not** a Harley-specific
   detection: enter the base required by your definition, then re-render. Neither
   matching size nor an in-range table proves the definition matches the ECU.
3. Stage your edits and choose **Preview edits for research**. After reviewing
   the values and hashes, select **Export reviewed Delphi research copy** and
   accept the warning. This option is local-only, not in the hosted demo. The
   server recomputes the candidate from the hashed source and XDF, verifies it
   matches the reviewed hash, and refuses edits outside the described 16 KiB tune
   region. It creates new files under `~/.guzzionboard/research/harley-delphi/`
   (or the configured app data directory): an image and a separate JSON manifest
   with hashes, offset, declared checksum names and edits. Neither input is changed.

For other user-supplied image sizes (up to 16 MiB), the same preview also
provides **Export within my file range**. Enter the beginning and exclusive
end as file offsets (decimal or hexadecimal), not device addresses. Both the
range and XDF are operator assertions. The tool verifies every changed byte is
inside that range and records it as **operator-declared, not verified**; it does
not claim the range is a calibration region. These exports are saved under
`research/user-defined` in the application data directory. This can support
research on other Harley layouts or other makes, but it does not establish
which ECU or motorcycle they belong to.

This is **synthetic-tested**, not tested on a Harley. The exported copy is not
flash-ready: no checksum or signature is checked or repaired, no matching is
certified, and it provides no ECU security, memory read, write, recovery or tuning
verification. This export is separate from the experimental live memory panel. The scope is the published layout, not every Harley. It does not
relax the separate programming gates or override a catalogued XDF's restrictions.

## Additional diagnostic capture profiles

[HarleyDroid EVO](https://github.com/QuickosssLabs/HarleyDroidEVO/tree/668b63efc05977eb65cb8e84e597ae2205355d4c)
provides J1850 diagnostics and a separately documented, **best-effort**,
passive CAN/HDLAN telemetry decoder. Copyright (C) 2010–2012 Stelian Pop
and (C) 2026 Quickosss; GPL-3.0-or-later. The adapted code is included in
the AGPL combined work; see `LICENSES/HarleyDroidEVO-GPL-3.0.txt` and
provide corresponding source and applicable license terms when distributing
or offering the combined work over a network. Contributing upstream is not
required.

* **Tools → Multi-brand offline capture research → Harley J1850** decodes
  complete CRC-valid frames. HarleyDroid reports trial-and-error captures on
  Harley bikes, notably Sportster; this integration has not been tested on a
  bike. VIN, part number and calibration ID are shown as individual fragments,
  not assembled across unrelated captures. DTC current/historic status is not
  assigned: the original and EVO versions interpret the address differently.
  The original README describes temperature as Fahrenheit, whereas the code
  and EVO use raw minus 40 °C. Gear is raw only because the original documented
  lookup differs from the implemented shift count. The EVO test calls bytes
  `41 51` C1151, but its code's packed-code conversion gives C0151; this
  implementation follows that conversion (`51 51` gives C1151).
* **Discovery → CAN identifier discovery → Harley HDLAN community** decodes
  the source's speed, odometer, temperature, clutch, neutral and tentative RPM
  candidates from captured standard data frames. The source explicitly says
  the layout is best-effort and varies with model/year; no gear estimation is
  included. Both capture tools preserve raw bytes, are opt-in, and do not
  connect, transmit, identify the bike, read faults live, or clear them.

The separate [2017 XL1200X Sportster Forty Eight CAN research](https://github.com/earnaz/Harley-Davidson-CAN-Bus/tree/835a1bccb1cdee0369e120f4a134fbb0bde3564d)
reports some matching IDs, but is not a blanket fitment claim. Neither
capture profile enables Harley tuning or memory programming.


## Live J1850 diagnostics (desktop and local workstation)

The separate **Harley J1850 / HarleyDroid (read-only research)** profile
implements a narrow live diagnostic path based on the same pinned GPL
HarleyDroid EVO source. In Garage, select a source-listed Harley model/year or clear the model and choose the ECU-only override, then choose **Harley J1850
(ELM327 serial)** and **read-only**, and enter the explicitly addressed
serial port. [Dynojet’s J1850 product list](https://www.dynojet.com/harley-davidson-power-vision-delphi-j1850-black-1/) lists these model/years for fuel-injected Delphi ECUs; it does not establish compatibility of our separate integration. Some years may include carbureted or different-ECU variants: verify the bike, fuel injection, ECU and wiring. These vehicle attempts are synthetic-tested only and not hardware-verified. Install `pip install -e '.[hardware]'` if the ELM transport is
unavailable. The ELM327 serial interface is configured at **38400 baud**,
8N1; paired Bluetooth serial ports can be used if the operating system exposes
them as a serial device. Raw Wi-Fi ELM sockets and J2534 are not implemented.
Use the correct adapter, diagnostic connector, wiring and power supply for
the particular bike; source projects do not establish universal fitment.

ELM initialization selects VPW with headers on. Setup confirms the **adapter**,
not a responding ECU. Identification requests only the source-defined part
number, calibration ID, VIN and software-level fragments; an identity is shown
only when at least one complete CRC-valid field is returned. Live RPM, speed
and candidate engine temperature come from bounded passive monitor windows;
missing or corrupt frames are shown as missing, never reused as fresh values.
The temperature unit differs between original source documentation and code;
treat it as a candidate. DTC requests target the source's ECM, ABS and TSM
addresses. The display identifies which modules responded, and does not infer
that missing modules are clean or label a fault current/historic. For matching
codes it also displays a source-labelled reference description from the
HarleyDroid EVO English DTC list (167 codes, GPL-3.0-or-later); descriptions
are leads, not verified fitment or a diagnosis. Unknown codes remain unlabeled. A verified
response with a zero code is not a complete health assessment.

The transport allows only its fixed setup, the named identity/DTC requests and
passive monitoring; no generic frame send, fault clearing, output control, memory
read or programming is available. It closes the link when the adapter loses
its prompt. These tests use synthetic adapter responses; this integration has
**not been tested on physical hardware**. The source reports model-dependent
behavior, notably Sportster, and CAN/HDLAN bikes require a different path.
Do not connect this profile to a model without confirming the actual bus and
adapter wiring.

## Definitions and commercial alternatives

[OldSkullTuning](https://oldskulltuning.com/tunerpro-maps-for-all-harley-davidson-with-ecu-delphi/)
advertises Harley Delphi J1850 and CAN XDF definitions. These are commercial
third-party definitions; they are not bundled and the seller's coverage claims
have not been validated by this project. The existing map editor can inspect
user-supplied XDFs, but merely loading one does not establish that it matches a
particular ECU/image or enable flashing. [BitBox Harley-Davidson Delphi
Module](https://chiptuningshop.com/product/bitbox-harley-davidson-delphi-module/)
advertises reading, writing and checksum correction for MT05 CAN and VooDoo CAN;
it is a separate commercial tool, not an algorithm or protocol implementation
provided here.

**Why no public MT05 checksum helps.** The one public reverse engineering of a
Delphi motorcycle checksum that this project found is HUD ECU Hacker's, whose
author states plainly that the Harley unit is *not* an MT05: it looks the same
from outside, uses a different processor (MC9S12XEP) and different firmware, and
his tool cannot flash it. So the MT05 algorithm - even where a tool implements
it - is not transferable evidence for a Harley calibration checksum, and this
project does not treat it as one. `catalog/in_image_checksum.json` therefore
records Harley as `unimplemented` with **zero images scanned**: the field is
evidenced by the commercial correction features, the algorithm is unread, and
absence is explicitly unproven. Neither establishes a reusable checksum algorithm for the
HarleyECUTool 16 KiB region. The local checksum-plugin framework is available
for a suitable user-supplied provider, but no Harley calibration checksum
provider or validated matching Harley definition is bundled.

## Live CAN broadcast observation (local Linux workstation)

**Discovery → Harley HDLAN · live CAN observation** reads bounded two-second
windows from an existing Linux SocketCAN interface after explicit confirmation.
Configure the correct bitrate and adapter/wiring in the operating system first;
the application neither configures the interface nor sends CAN frames. A normal
CAN controller may still electrically acknowledge traffic: if true silent bus
monitoring is required, configure and verify the adapter/controller's
listen-only mode independently. Adapter support and permissions vary; this
feature is unavailable in the hosted demo and is not an ELM327 CAN session.
Stopping the monitor prevents further windows; an already-running window can
take up to two seconds to finish and its result is discarded. The monitor also
stops when the page is hidden or its interface/profile changes. It keeps only
the most recent matching frame per ID in each window and never carries a missing
value forward. Raw bytes remain visible.

Two explicit mapping choices are supplied:

* **HarleyDroid HDLAN community** uses the GPL best-effort candidate mappings
  already described above. Speed, odometer, temperature, clutch, neutral and
  tentative RPM depend on model and year, and these broadcasts do not identify
  the bike. No gear is estimated.
* **2017 XL1200X Sportster** follows reported observations in
  [earnaz/Harley-Davidson-CAN-Bus at 835a1bcc](https://github.com/earnaz/Harley-Davidson-CAN-Bus/tree/835a1bccb1cdee0369e120f4a134fbb0bde3564d),
  copyright 2023 Chrisisbrown, MIT (`LICENSES/Harley-Sportster-CAN-MIT.txt`).
  It exposes raw throttle-frame and battery-frame bytes and narrowly recognized
  switch/stand patterns, not percentages, volts or complete switch semantics.
  Unknown patterns stay unknown. The source reports observations on one bike;
  selecting this option is a user assertion, not vehicle detection.

These are passive candidate broadcasts, not verified instrumentation, and must
not be used for riding or safety decisions. No fault queries, ECU memory,
security, calibration writing or other diagnostic requests are sent. This
integration has synthetic tests only, with no physical Harley testing.

## Live Delphi CAN identity and raw DID research

In Garage, select a source-listed Harley model/year, or use the ECU-only override **Harley Delphi CAN (identity research)**. Select CAN and read-only mode, and specify a CAN channel. [Dynojet lists these models](https://www.dynojet.com/harley-davidson-power-vision-delphi-can-black-1/) for its Delphi CAN product; that fitment list does not establish that this separate implementation or its fixed DIDs work on any particular motorcycle. This integration is synthetic-tested only. On Linux use an
already configured SocketCAN channel such as `can0`; for a PCAN adapter use a
python-can PCAN channel such as `PCAN_USBBUS1` with its driver installed.
The profile is restricted to 500 kbit/s, physical `0x7E0`/`0x7E8` and zero
padding. The DID source describes Delphi ECUs approximately 2014–2020; Dynojet’s product fitments include additional 2011–2013 and 2021–2022 models. Those extra model-years use the same experimental default-session requests, with no GuzziOnBoard hardware validation; ECU protocol and response layouts may differ. Selection does not establish the actual ECU or software revision.

The connection requires a matching `3E 00` / `7E 00` tester-present response;
that confirms only a responder. The Identify action attempts the source's
five fixed identity DIDs (`F1EA`, `F1ED`, `F1F5`, `F1F2`, `F1EF`), displaying
successful responses as **raw candidates**. The source's example metadata
has blank part and serial fields and its tool reads DIDs after authentication;
this default-session attempt can be refused or time out. A negative or absent
reply is not a confirmed identity. Successful candidate values are not used
as the programming gate's identified or hardware evidence. DIDs and session
logs may contain sensitive identification information.

The Live view offers four fixed raw DIDs (`0100`–`0103`) observed in a source
capture. Their units and semantics are unknown, so the app shows only the raw
bytes and their big-endian integer representation. Each has the captured length
checked; no sensor interpretation or safety state is inferred. Other arbitrary
DIDs, security, session changes, resets, fault clear, memory operations and
writes are refused by this identity session. The separate Tools memory panel uses an opaque,
vehicle-specific transfer payload sent using **RequestDownload (`34`) and
TransferData (`36`)**, not merely a passive read. We do not treat that as
read-only and do not claim a payload works across Harleys. The separate opt-in Tools panel sends a user-supplied capture-derived payload.
The published sample does not establish target identity, firmware compatibility
or checksum/recovery requirements for a safe flash. This integration has
synthetic tests only and has not been tested on physical hardware.


## Centurion files from the supplied tuning collection

[Performance-Harley-Davidson-Tuning at a3250e4](https://github.com/aaronlumen/Performance-Harley-Davidson-Tuning/tree/a3250e460e1781b8f594e1b400e5a05058d23534)
contains customer-associated Centurion `.ori` files and a GPL-3.0 license. It
contains no XDFs or complete ECU communication implementation. We reviewed
14 distinct `.ori` byte sequences: 11 begin with a Delphi-like header and three
do not. Two bounded header slots at file offsets `0x3E` and `0x52` sometimes
contain plausible part and calibration strings; these are **candidate fields**,
not an official format specification. Blank, binary and unrecognized slots
stay unknown. A missing header does not establish whether a file is encrypted,
corrupt, or a different version. No customer files, VINs, registration files,
tune bytes, or source executable code from that collection are bundled.

**Tools → Harley Centurion · local header research** inspects only the first
98 bytes of one or two locally selected files, displays the two candidate
slots, and compares them where both are available. It does not read the observed VIN field, display or send filenames, write a file, interpret calibration values,
or connect to a motorcycle. Candidate fields are unverified and could themselves contain sensitive data; review them before sharing. The XDF map render/build/diff endpoints refuse
`.ori` files and Delphi-like containers, including a recognized header renamed
to `.bin`: their internal tune layout has not been decoded. File name or two
matching candidate fields are not enough to establish matching hardware,
software, checksum, tune applicability, or flash readiness. Tests use synthetic
headers; the source reports dyno work but does not establish GuzziOnBoard's
integration or any universal Harley fitment.

## Offline Delphi CAN/J1850 & Centurion `.ori` verifier/editor (2026-12-16)

For the separate offline-only workflow covering `168,189` B CAN, `67,952` B
J1850, and `65,904` B early J1850 (`32772-01`, `MC68HC912`) Centurion `.ori`
containers plus raw unpacked CAN (`160` / `16` KiB) and J1850 (`64` KiB / `32`
KiB early flash / `BLK2`) dumps — including the `harley_delphi` per-block
`u16be` byte-sum checksum (25/25 blocks across 9 external files, none bundled;
two's-complement at `+0` for CAN/2005+ J1850, positive `+sum8` at `+1` for early
J1850), privacy-preserving raw calibration extraction (`extract-raw`), and
bounded `BLK2` editing + `.xdf` export for CAN `cal_version` `617`/`621`
(7 maps each), single-sample 2005+ J1850 `cal_version` `9`/`141` (7 maps) and
`127` (5 maps), and early J1850 `cal_version` `105` (`BHB10503-000`, 7 maps) — see [HARLEY_DELPHI_OFFLINE.md](HARLEY_DELPHI_OFFLINE.md)
(`harley_delphi_offline`, `POST /api/tools/harley-delphi`,
`python -m guzzionboard harley-delphi`). The generic `/api/maps/*` endpoints
above continue to refuse `.ori` containers verbatim; `flash_ready=false`,
`hardware_tested=false`.

## Buell DDFI live EEPROM research

A separate Buell TTL-serial tool can identify compatible DDFI ECMs, read
source-described EEPROM images, edit fuel/spark maps and explicitly write the
changed normal-page map/axis bytes. It is **synthetic-tested only**, not stock
Harley J1850 or full firmware flashing. See
[BUELL_DDFI_RESEARCH.md](BUELL_DDFI_RESEARCH.md) for limitations, pre-write
backup, readback, potential partial writes, adapter and permissions.

## DynoAI and Power Vision PVV

The desktop can observe bounded JetDrive multicast windows and edit a local
user-supplied numeric PVV XML copy. The integrations were synthetic-tested;
JetDrive data is unauthenticated and no physical dyno or ECU was tested. PVV
export does not verify fitment, checksum, vendor acceptance or safe flashing.
See [DYNOAI_AND_UPLOADS.md](DYNOAI_AND_UPLOADS.md).

## Aftermarket rusEFI and Power Vision

The rusEFI source includes a Harley engine configuration for its **own**
aftermarket controllers, not a stock Delphi flash solution. The desktop has an
explicit, synthetic-tested rusEFI signature / bounded page and live output read
in Tools, plus a separately confirmed experimental page-zero calibration writer
for supported matching INIs. It is not a stock Harley ECU writer. The Power Vision article concerns the
handheld tuner's USB file protocol, not the motorcycle ECU. See
[RUSEFI_AND_POWERVISION_RESEARCH.md](RUSEFI_AND_POWERVISION_RESEARCH.md) for
usage, testing and protocol limitations.

## Flashing research leads and gaps

[BitBox's Harley-Davidson Delphi module](https://www.bitsoftware.com/bitbox/catalog/13)
reports read, write and automatic checksum handling for several **distinct**
ECUs (including MT05 CAN, VooDoo CAN and MT21M TC265). Its capability listing
is not a programming specification, source code, or permission to reuse its
algorithms. [OldSkullTuning's Delphi XDF list](https://oldskulltuning.com/tunerpro-maps-for-all-harley-davidson-with-ecu-delphi/)
reports J1850 and CAN map coverage; the separate
[TC265 listing](https://oldskulltuning.com/harley-davidson-my2021-ecu-delphi-tc265-remap-with-tunerpro/)
notes tables vary by software and calibration number. These sources motivate
support for user-supplied definitions, not automatic fitment or write protocols.

[HOSSTune's author described an open-source Harley programming project](https://www.1130cc.com/threads/any-open-source-delphi-software-yet.141387/),
but its original `ToBeFrank/HOSSTune` GitHub repository returned 404 during this
review and we could not inspect its code, license, ECU coverage or captures.
A legitimately obtained source archive with its license would be useful to
investigate; no HOSSTune code is included here.

[HUD ECU Hacker](https://netcult.ch/elmue/HUD%20ECU%20Hacker/) explicitly
states its generic Delphi MT05/MT05.2 flasher cannot flash the externally
similar Harley MT05, which uses different hardware, firmware and wiring. Do
not infer Harley flashing support from the non-Harley MT05 protocol. The
source-described HarleyECUTool CAN sequence is narrower: it requires an
ECU-specific opaque authentication payload and the public material does not
establish a reusable calibration checksum or a complete, supported recovery
path. The separate experimental live panel now implements a source-scoped attempt, not universal support; see below.


## Experimental live Delphi CAN memory panel

**Tools → Harley Delphi CAN · experimental live memory** is an opt-in local
path for the narrower lawflo Delphi CAN sequence; this GuzziOnBoard
implementation has synthetic tests only, **no physical adapter or motorcycle
test**. It is separate from the Garage identity profile and the ordinary
programming workflow. It does not change profile support flags or publish a
read as independently verified evidence. Other Harley protocols, years,
ECUs and adapters are not automatically covered.

1. Install the hardware extra, configure a 500 kbit/s SocketCAN interface,
   or explicitly choose an SLCAN serial device or PCAN USB channel (which
   requires the PCAN Basic driver). Disconnect other diagnostic or
   tuning sessions. Confirm compatible ECU, diagnostic connector and wiring,
   ignition on, engine stopped and stable power. The source projects have
   conflicting wiring notes; verify against the actual motorcycle.
2. Provide an **authorized** local capture text file from the source's CAN
   capture format, or a raw **2006-byte** payload. A capture must contain a
   complete, sequential `36 01` transfer after the address-zero download and
   its ECU acknowledgement; differing accepted payloads in one file are
   rejected as ambiguous. The app computes the 2-byte seed key itself; users
   do not need to generate it locally. No capture, payload or key is bundled.
   A payload may be bound to a particular ECU, VIN or license; source tests do
   not establish universality. Using any third-party material requires rights.
3. Select a region and read. The application sends `10 03` on functional
   `0x7DF`, security access and an opaque **download to address zero**. That
   authentication transfer may itself change ECU state even during a read.
   Afterward it retrieves source-defined 256-byte blocks, checks the response
   length, format and echoed address, and can repeat the read. The two trailing
   response bytes have unknown semantics and are not checked. No partial read
   is returned or padded with `FF` on error. The 16 KiB tune is the
   source-described calibration slice at `0x7F4000`; a calibration read is
   160 KiB from `0x7D8000`. Two additional source-defined configuration regions
   are also available. A successful **single** tune or calibration read now
   automatically saves its 16 KiB tune (or source-described tune slice) as a
   local, single-read research original and opens the write-review panel. If
   saving fails, the read can still be saved manually but write review is not
   enabled. Configuration reads do not enable tune review. The original is not
   independently verified and is not promoted to general programming evidence.
4. Choose a separately edited 16 KiB target. The Maps research export accepts
   an XDF supplied by the user; no matching Harley definition is bundled. The
   server uses its own immutable read snapshot, capture bytes and identity,
   not a browser-supplied original or identity, and displays the changes and
   hashes. The read snapshot remains in memory until another read, a write
   attempt or app restart; a prepared write plan expires after five minutes.
   Confirm engine stopped, correct ECU, sustained power and that the ECU and
   tune have not changed since the read **manually**; there is no automatic
   RPM check. After explicit final confirmation the app checks its saved
   original, reconnects and compares three raw identity DIDs. **It does not
   reread the tune before writing.** DIDs may not uniquely identify the ECU,
   so an ECU swap or tune change since the original read may go undetected.
   It sends the source-described 16 KiB download to `0x4000`, transfers 64
   blocks with acknowledgements, then reauthenticates and reads back. A failure
   after download is attempted is an uncertain ECU state, not automatically
   retried or reset. The legacy local API path using an independently supplied
   original retains its two pre-write reads; it is not the desktop's one-read
   workflow.

**Limitations:** No ECU checksum/signature algorithm, checksum correction,
recovery mechanism or comprehensive fitment verification is established.
The entire tune is written, including unchanged bytes. A readback match does
not validate a checksum, trailer, data semantics or ability to start. Never
interpret an interrupted transfer as a rollback. Opaque authentication may
change state even if a tune download has not yet been sent. Backups and raw
identity DIDs can contain sensitive data; keep them private. The source writer
does not send a transfer-exit command, and this implementation does not invent
one. Source-reported behavior is not hardware validation of GuzziOnBoard.

### Single-read tune handoff to Maps

A successful tune or calibration read saves the 16 KiB tune slice and enables
**Open saved tune in Maps**. The operator must choose and render a matching
user-supplied XDF; raw DIDs do not establish a definition. Existing staged map
edits are not discarded. After editing, the Delphi research-copy export fills
its path back into the current Harley write-review panel only if the original
path/hash and read are still current. A concurrently changed edited-path field
is preserved. The exported image and manifest remain research-only; no checksum
is repaired and no write occurs during handoff. The separate write review and
explicit confirmation still apply, including the single-read, identity,
checksum, power, uncertain-state and recovery limitations above. The browser
workflow is synthetic-tested with a mocked ECU API, not a physical Harley.

## Aftermarket `.cdat` local tune editor

Tools → **Harley aftermarket .cdat · local tune editor** implements the offline
open → decode → inspect → edit → validate → export-private-copy loop. Scope is
PowerTRONIC V4 aftermarket files vendor-labelled for **X440/X440X**, not stock
Harley Delphi or other Harley models. The reference corpus filename reported by
the source research is `Harley-Davidson-440_440X-WithoutQS.cdat`; it is not bundled
here. Files contain no model-year or fitment identifiers, and filename labels do
not establish fitment or quickshifter state.

Tables, index vectors and scalar cells are editable as raw decimal strings, with
before/after review and schema validation. The browser processes selected files
locally without uploading them. Export produces a separate research copy and
never overwrites the imported file. No serial/CAN connection, ECU writes or OEM
flash path is involved; burning stays in the vendor's R-Tune V4 USB workflow.
See [format, editor behavior and limits](POWERTRONIC_CDAT.md). This path is separate
from the J1850 diagnostics, Delphi CAN and XDF research workflows above.
