# Motorcycle installer inventory

**Scope:** static, offline inspection of the two legacy installers and the two
TunerPro 6.0.540 installers in this checkout. None of the installers was
executed, and no network request was made. The legacy extraction script is
`scripts/extract_inno5_installer.py`; it verifies each payload against the
SHA-1 recorded by the installer before writing it to a caller-selected scratch
directory. The TunerPro extraction used a disposable Inno Setup 7 reader based
on the pinned official source-format reference described below; its payloads
were written only to scratch space and were verified against the installer's
SHA-256 location records.

## Extraction verification

| Installer                   | SHA-256                                                            | Inno setup-data signature       | File entries | Stored chunks | SHA-1 result   |
| --------------------------- | ------------------------------------------------------------------ | ------------------------------- | -----------: | ------------: | -------------- |
| `SetupRexxer-EVO-User.exe`  | `0b1b33d5c8d760a10e29d6d45a6bf93d17cef62915e179ca5c5feb178bdd9c0e` | `Inno Setup Setup Data (5.4.2)` |           29 |            28 | 28/28 verified |
| `EcmSpy_Mono_2.0-Setup.exe` | `3c44f9435bcdbf5e4e69326c0a063fb64328db09fc9a793858154b57769f66b7` | `Inno Setup Setup Data (5.5.6)` |           93 |            79 | 79/79 verified |

The older Inno marker is `zlb\x1a`, not a promise that the stream is zlib.
The extractor dispatches the `CompressMethod` from setup metadata: method 1
zlib, method 2 bzip2, method 3 raw LZMA1, and method 4 raw LZMA2. Rexxer uses
method 4 and EcmSpy uses method 2. The location records, rather than a search
for the next marker, define each compressed range.

REA's follow-up managed assembly and payload receipts are recorded in
[`2026-12-08-rea-harley-reference-analysis.md`](2026-12-08-rea-harley-reference-analysis.md),
including the exact `PWGService.dll`, `PWGChecksum.dll`, `Eeprom.dll`, and XML
hashes. The follow-up remained static and did not load or execute an assembly.

The first empty setup record in each installer is not a payload. EcmSpy also
has 13 delete/backup-only installer records with no stored bytes; these are
not missing extraction results.

## Rexxer EVO User payload

The 28 stored files are a managed .NET 4 application and its support files:

- `Rexxer EVO User.exe` is the WinForms user interface.
- `PWGCommand.dll` contains a proprietary PWG device command layer. Static
  metadata names operations such as `Connect`, `IdentifyDevice`,
  `DownloadFile`, `UploadFile`, `DownloadSection`, `UploadSection`,
  `Erase_PWG_GetSeed`, `Erase_PWG_SendKey`, `Open_Read_File`,
  `Open_Write_File`, `Write_File`, and `Write_Section`.
- `HidLibrary.dll` is a USB HID transport helper. This is a device transport,
  not evidence of an ECU-specific Harley wire protocol.
- `PWGResources.dll` contains structures and serializers for vehicle lists,
  ORI/MOD/DIFF/CFG sections, templates, logs, and checksum metadata. It does
  not contain a bundled vehicle database or map definitions in this installer.
- `PWGChecksum.dll` exposes 85 checksum-related method names in static
  metadata (84 unique names). The relevant families include Marelli
  `IAW15M`, `IAW5SM`, `IAW7SM`, Ducati, KTM, Triumph, and several automotive
  Delphi families (`dcm_3_5_ford` and `dcm6_2_vag`). No Harley, Buell, or Moto
  Guzzi-specific checksum method name was found. The presence of a method name
  does not by itself establish that its native provider is present, correct for
  a target image, or safe to use.
- The language files contain generic labels for tuning, calibration, ECU
  information, read/write, bikes, and vehicle lists. They contain no Harley or
  Guzzi calibration data.

Further static .NET metadata in `PWGService.dll` names service-reference
operations for `getseed`, `auth`, `getorifile`, `getcfg`, `unlock`, and
`erase_pwg`, among others. These names reinforce that the application has an
online/device-protected PWG architecture; they are not an authorized Harley
transport specification, and none of these operations was invoked or
reimplemented. The executable's embedded resources are UI/localization and
form resources rather than a vehicle database.

No raw calibration image, `.ori` file, `.bin` map, XDF, or Harley Delphi
vehicle-specific definition is stored in the Rexxer installer. The vehicle,
protocol, and template data appears to be an external/update-managed part of
the proprietary PWG ecosystem; this inventory does not contact it or attempt
to reproduce its authorization service.

## EcmSpy for Mono payload

The 79 stored payloads include the EcmSpy Mono application, Eeprom/map/editor
libraries, serial and FTDI helpers, and XML datasets. The installer metadata
(`files.xml`) identifies the datasets as Buell DDFI/DDFI-2/DDFI-3 families:

- `B2RIB` (Buell factory race ECM)
- `BUE1D`, `BUE2D`, `BUE3D`, `BUECB`, `BUEGB`, `BUEGC`, `BUEIA`, `BUEIB`,
  `BUEKA`, `BUEOD`, `BUEWD`, `BUEYD`, and `BUEZD`
- `B3R1D`, `B3R2D`, and `B3R3D` are alternate names in the metadata for race
  definitions backed by the same dataset files.

The `files.xml` table has 19 ECM rows, all labeled as Buell Street,
ProSeries, OEM, Buell factory race, or EBR race definitions across DDFI,
DDFI-2, and DDFI-3. The XML contains named map/axis metadata, scaling, units,
EEPROM offsets, and runtime/log fields. Static .NET metadata also names
`EepromLibrary.Map`/`MapFile`, `BurnEeprom`, `BurnDiffs`,
`BurnUnsupportedEeprom`, `FetchEeprom`, and `SerialLibrary.SerialLink`, with
an FTDI support assembly. This establishes an active EEPROM/map workflow for
the bundled Buell/EBR datasets only; it is not a Harley-Davidson Delphi
Centurion definition or a portable Harley write protocol. EcmSpy's UI strings
show fuel, timing, lambda, idle, EEPROM, map load/save, and an immediate
map-burn control. No Moto Guzzi dataset is present.

The installer has no stored Harley Delphi calibration region, no Harley XDF,
and no general checksum/signature provider for a Harley Delphi image. The
Buell XML and EcmSpy binaries are not copied into this repository; use the
verified extractor with an authorized local installer if their format needs
further study.

## TunerPro 6.0.540 payloads

The two TunerPro installers are a separate static-inspection result. Their
setup-data signature is `Inno Setup Setup Data (7.0.0.3)`, with
`EncryptionUse=0`. CRCs, 4 KiB setup subchunks, and raw LZMA1 parameters were
validated offline. A disposable reader based on the pinned Inno Setup source
format reference was needed because the repository's Inno Setup 5 reader does
not support this format. The reader also decoded the four RT registry records
using the 30-byte packed `TSetupRegistryEntry` tail, reversed the flagged
call-instruction optimization, and checked every stored payload against its
location-table SHA-256.

| Installer                        | File SHA-256                                                       | Setup records | Stored locations | Payload result         |
| -------------------------------- | ------------------------------------------------------------------ | ------------: | ---------------: | ---------------------- |
| `SetupTunerProFree_v6_0_540.exe` | `de1d9a49873d25ec171092578bafc6d790e584c604afb132f786987b1b980fa5` |            30 |               29 | 29/29 SHA-256 verified |
| `SetupTunerProRT_v6_0_540.exe`   | `741b0a1c3a47e0417bfbb70f1e41c3b6daa47423767962c88a67d1a7e358fd62` |            47 |               46 | 46/46 SHA-256 verified |

The Free setup blocks decompressed to 80,213 and 2,581 bytes. The RT blocks
used for the header/location tables decompressed to 84,325 and 4,094 bytes.
Both installers use the same data base at `0xcda00`, and both parsed headers
ended with zero unparsed bytes. The Free header has no registry entries; the RT
header has four registration/file-association entries and one install-delete
entry. The latter target `.tpk` registration and does not describe an ECU.

Both payload sets contain TunerPro, the help/license files, `XDFEditor.dll`,
`TPChecksumPlugin.dll`, language/type-library files, Microsoft VC runtimes,
two 16 KiB files named `apyp.bin` and `arap.bin`, the `6E.xdf` definition,
and the `16kOn29C256.bsl` and `16kOn29F040.bsl` layout files. RT additionally
contains PromIO, Moates, ADX/scanner, and ELM327 plug-ins, generic sounds,
OBD-II DTC data, and generic data-stream definitions. The RT-only additions
are generic TunerPro hardware/data-acquisition support, not proof of a Harley
transport.

The bundled `6E.xdf` is especially useful negative evidence: its title is
`89 165 ECM 6E And Stuff`, its description identifies a 1989 F-Body, its
binary region is 16 KiB, and its calibration/checksum metadata is for a generic
GM 1227165/`$6E`-style definition. The RT-only `1227165_6E.adx` likewise names
that data stream and depends on the Moates plug-in; the ELM327 definitions are
OBD-II examples. They are not Harley Delphi/J1850 definitions. Byte scans over
all extracted payloads found no `Harley`, `Sportster`, `FatBoy`, `Softail`,
`Buell`, `Moto Guzzi`, `Delphi`, `J1850`, `MT05`, or `Centurion` target asset.
Static PE inspection also keeps the RT hardware boundary separate from a
Harley claim. `TPChecksumPlugin.dll` exports the generic TunerPro checksum API
(`MMCSCalculateChecksum`, information/error-query functions, and the plugin
metadata entry point), but no Harley-specific algorithm name was present.
`TPMoatesEmulatorPlugin.dll` identifies generic Moates/XTronics/MAFTPro and
serial/COM hardware and mentions an 8192-baud cable test; `PromIO.dll` exposes
generic chip-address and buffer UI fields. `ELM327PlugIn.dll` is an OBD-II
Mode 01/PID parser and includes generic diagnostic clear-code strings. These
are hardware or diagnostic surfaces, not a target-specific calibration
read/write or recovery protocol; none was invoked.

The TunerPro executable and editor contain generic `VPW`, XDF, ECM, OBD, and
checksum feature strings, but those strings do not establish vehicle fitment,
protocol ownership, a checksum algorithm, or an authorized flash workflow.

The repository also contains `setup.exe` (SHA-256
`dbf17955a7b604e2f2b5f2e15039f29ffc37ec946421af3a44a25202e6cdf4c5`), which
static .NET metadata identifies as an `FT ECU Inc. Tuning Suite` bootstrapper.
Its strings include update/download/install and version-query method names, but
no Harley target asset was found. It was not executed or contacted, so no
support claim is made from it. The disposable Inno Setup 7 reader and
extracted payloads remain in scratch space; no external payload or scratch
extractor was added to the repository.

## Cross-installer target-term scan

As a final static check, the extracted payloads and `setup.exe` were searched
as bytes and as ASCII, UTF-8, UTF-16LE, and UTF-16BE text for
`Harley`, `Sportster`, `FatBoy`, `Softail`, `Buell`, `Moto Guzzi`, `Delphi`,
`J1850`, `MT05`, and `Centurion`.

- Rexxer produced generic automotive `Delphi` checksum-library names and
  incidental `VPW` UI/resource text, but no Harley/Buell/Guzzi target label.
- EcmSpy produced the explicit Buell dataset labels already described, but no
  Harley, Delphi, J1850, MT05, or Centurion target label.
- TunerPro produced generic `VPW`/OBD/XDF/editor strings, but no motorcycle
  target label.
- `setup.exe` produced none of these target terms.

These are absence-of-observation results, not proof that external update
servers or private/commercial definitions do not exist. They do not clear any
fitment, checksum, authorization, or recovery gate.

## Consequence for a tuner implementation

These installers are evidence for three different product families:

1. Rexxer supplies a proprietary PWG device/database/checksum architecture,
   but not an independently usable Harley/Guzzi calibration definition.
2. EcmSpy supplies Buell DDFI map metadata and a serial/EEPROM workflow, but
   not Harley Delphi or Moto Guzzi support.
3. TunerPro supplies a generic XDF/editor/checksum framework and a bundled
   GM `$6E` example; its generic VPW/OBD features and RT hardware plug-ins do
   not supply a Harley Delphi/J1850 calibration definition.

Therefore the repository does **not** claim a flash-ready Harley or Guzzi
tuner from these installers. A responsible offline editor still needs a
user-supplied, exact-fitment image and definition, independently established
checksum/signature handling, and a reviewable export. Hardware read/write,
opaque authentication, and ECU programming should remain separate capabilities
until exact identity, memory geometry, recovery behavior, and physical
validation are established.

## Next-family handoff: Buell DDFI/EBR

The next brand-family pass is recorded in
[`2026-12-08-buell-ddfi-public-research.md`](2026-12-08-buell-ddfi-public-research.md).
The bundled EcmSpy datasets establish Buell/EBR DDFI selector and map metadata,
but not a Harley-compatible or universal motorcycle programming profile. The
follow-up keeps the source-reported 2005 XB9SX/BUEIB target, EEPROM transfer
code, map definitions, frame XOR, local file CRC, authorization, and recovery
claims in separate evidence categories.
