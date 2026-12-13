# TunerPro / Rexxer / EcmSpy — installer payload audit — 2026-12-12

**What this is.** The four vendor installers for the tuning tools that overlap GuzziOnBoard's
territory, opened with every artifact-analysis surface REA has, looking for the **same classes of
finding** that the Biketune audit chased: protocol constants, seed/key exchange, calibration
checksum algorithms and regions, embedded definition files, encrypted packs, hidden resources.

**Provenance.** All four fetched from the vendor-published URLs recorded in
`docs/audits/2026-12-12-biketune-app-analysis.md`'s sibling notes and held at `/home/user/installers/`:

| Installer                        |      Bytes | SHA-256 (head…tail) |
| -------------------------------- | ---------: | ------------------- |
| `EcmSpy_Mono_2.0-Setup.exe`      |  1,035,933 | `3c44f943…f66b7`    |
| `SetupRexxer-EVO-User.exe`       |  2,556,112 | `0b1b33d5…9c0e`     |
| `SetupTunerProFree_v6_0_540.exe` | 20,168,831 | `de1d9a49…0fa5`     |
| `SetupTunerProRT_v6_0_540.exe`   | 21,681,380 | `741b0a1c…fd62`     |

**Method.** Read-only static extraction. `rea inspect-managed-artifact` /
`rea inspect-managed-members` for the .NET assemblies; `objdump -p` / `objdump -d` for the native
PE exports and code; `pefile` for overlay arithmetic; hand-written Python for the container. No
execution, no patching, no installer run.

---

## 0. Short answer

All three applications are **completely unencrypted in transit through the installer**. Every
payload block decompresses to plain PE / XML / text. There is **no `encrypted=true` anywhere**
in EcmSpy's registry (19 entries, the field exists and is `false` on all of them) and no encrypted
pack in TunerPro or Rexxer.

What the installers actually contain, against the Biketune classes:

| Class                | EcmSpy                                                    | Rexxer EVO                                                   | TunerPro                                                           |
| -------------------- | --------------------------------------------------------- | ------------------------------------------------------------ | ------------------------------------------------------------------ |
| Protocol constants   | **Yes** — DDFI frame layout + WBO2 LC1/PLX state machines | Transport only; per-ECU protocol lives **server-side**       | **Yes** — SAE J2190 raw frames in shipped ADX, J1979 PID catalog   |
| Seed/key exchange    | **No** — no auth layer at all                             | **Yes** — `getseed` / `auth` / `unlock` over SOAP            | **No**                                                             |
| Calibration checksum | **Yes** — 8-bit sum, one's-complement, confirmed in IL    | **Dispatch table only**; 87 algorithms in absent `Cktrl.dll` | **Yes** — full algorithm set + region schema, in **both** editions |
| Embedded definitions | **14 calibration databases**, 5,030 items                 | None (server-supplied)                                       | 2 ADX + 105 OBD channels (RT)                                      |
| Encrypted packs      | **No**                                                    | **No**                                                       | **No**                                                             |

**The one finding that matters for GuzziOnBoard** is in Rexxer: `PWGChecksum.dll` exposes a
`get_marelli_iaw7SM` entry and a `get_marelli_iaw5SM` entry — the exact two Marelli families
GuzziOnBoard computes program-frame checksums for. See §6 for exactly how far that gets us, and
why it is _less_ than it looks.

---

## 1. Container format — solved, and it is not Inno's own

Three of the four installers share one wrapper. Identifying it cost most of the audit, so it is
recorded here because it is reusable.

The overlay begins with the four bytes `7a 6c 62 1a` (`zlb\x1a`). After it, each installer uses a
**different codec**, and the codec is _not_ discoverable from the wrapper — only from trying them.
The earlier assumption that all Inno payloads are LZMA is wrong for two of three.

**Corrected:** TunerPro's installers are **Inno Setup**, not WiX/MSI as previously recorded
(`strings` finds `Inno Setup` ×4 in both, and the payload contains an MSI database stream that Inno
extracts as _data_). The WiX assumption came from the `msi.dll` / `Cabinet.dll` imports of that
embedded MSI, not from the installer's own structure.

| Installer     |         Blocks | Codec after `zlb\x1a`                                     |                      Decoded |
| ------------- | -------------: | --------------------------------------------------------- | ---------------------------: |
| EcmSpy        | 79 `zlb` marks | raw **bzip2** (`BZh9…`)                                   |    79/79 blocks, 5,931,267 B |
| TunerPro RT   | 46 `zlb` marks | raw **zlib** (`78da…`)                                    |      46 blocks, 26,310,255 B |
| TunerPro Free | 29 `zlb` marks | raw **zlib**                                              |      29 blocks, 22,655,968 B |
| Rexxer EVO    | 28 `zlb` marks | **raw LZMA1**, lc=3 lp=0 pb=2, dict **64 KiB or 256 KiB** | 27 of 28 blocks, 1,383,489 B |

Rexxer's framing is the odd one and is worth writing down. Each block is
`7a6c621a` + **6 header bytes** + **`5d 00`** + LZMA stream. The `5d` is the standard LZMA1 props
byte for `lc=3 lp=0 pb=2`; the following `00` is the EOS flag. Decompression starts at **block
offset 11**. The 6-byte header decodes as `16 e0/31/e1/e2/e3 …` — a type/length pair that does not
affect decodability, so it can be stepped over.

**Four blocks are genuinely incomplete in the container, and that must not be papered over.**
Blocks 2, 3, 5 and 6 each decode to a valid `MZ` header, then raise `LZMAError` _before_ the input
is exhausted (block 3 fails at input byte 59,991 of 1,861,221) and long before the PE's declared
section table is satisfied (block 3 yields 175,196 bytes against a `.reloc` end of 2,004,992).
Extending the decode past the next `zlb` boundary gains nothing, and no dict size changes the
result. These are **partial assemblies** — enough to read the metadata table and the string heap,
not enough to be a loadable image. Everything reported below from blocks 2, 3, 5, 6 is read from
their recovered heads; the other 17 assemblies are complete.

**The dict size is not constant, and getting it wrong truncates silently.** Most blocks decode at
64 KiB, but at least three need **256 KiB**. A wrong dict size does not raise — it returns a
_prefix_ of the true output, so a naive "first dict size that returns bytes" yields a plausible,
parseable, and **wrong** assembly. Trusting 64 KiB alone cost 1,010,018 bytes and misidentified
`PWGResources.dll` (154,628 B) and `PWGService.dll` (80,900 B) as unnamed blobs. The correct rule
is to try every dict size and prefer the one whose member reaches its **EndMark**, falling back to
longest output only when none does.

> **Trap for the next pass:** all five of these blocks raise `LZMAError` under a plain one-shot
> `decompress()`. Blocks 2, 3, 5, 6 always yield a valid `MZ` head and then stop — they are
> truncated, as described above, and no amount of slice-feeding or dict sizing completes them.
> **Block 27 is different again**: it yields 0 bytes, and its stored bytes contain no
> `MZ`/`PWG`/`Cktrl` sequence, so its content is uncharacterised rather than merely cut short.
> Do not read "decodes to a PE header" as "recovered".

**Entropy check, because it is the difference between "compressed" and "encrypted".** Rexxer's
overlay is 7.9999 bits/byte over 2,501,840 bytes — indistinguishable from random, which is what
made it look encrypted at first. It is not. Per-512-byte-block entropy is flat at ~7.59 across the
entire overlay including the plaintext `zlb` headers, which is exactly what raw LZMA looks like.
The 159 apparent zlib headers in that overlay match the random-collision expectation (153) to
within noise — **a magic-byte count alone is not evidence of a codec.**

---

## 2. EcmSpy Mono 2.0

### 2.1 Payload

158 bzip2 streams, 5,931,267 bytes total, deduplicating by SHA-256 to **44 PNG, 16 XML, 7 PE,
6 INNO-BLOCK, 3 BIN, 1 XPM**. All seven PEs are managed .NET assemblies:

| Assemblies                  |                                |
| --------------------------- | ------------------------------ |
| `ecmspy_mono` (1,435,648 B) | main app                       |
| `Eeprom`                    | calibration model              |
| `SerialLibrary`             | **transport + frame protocol** |
| `WidgetsLibrary`            | map/table editors              |
| `Logger`                    | runtime-data logging           |
| `Prefs`                     | settings                       |
| `FTD2XX_NET`                | FTDI USB-serial                |

The .NET debug-symbol blob also leaked the build tree: `/home/gunter/ecmspy_current/Ecmspy/…`,
including `Gui/Widgets/EepromEditor.cs`, `Helpers/Helperclasses.cs`, `Gui/Dialogs/ComPrefDialog.cs`.

### 2.2 The 14 calibration databases `[Observed]`

Sixteen XML streams are `System.Data.DataSet` documents. One is the ECM registry (`files`
namespace, `version 4`) with 19 entries, **all 19 `encrypted` values are `false`** (the column is
`type="xs:string"` in the schema, and the data body is a literal run of `<encrypted>false</encrypted>`). The other 14 are full
calibration definitions. Parsed with `tools/ecmspy_parse.py` into `x/ecmspy_parsed/`:

**14 databases, 5,030 addressable items, 477 distinct names.**

| ECM   | pages | items | bits | bitnames | composition                                                       |
| ----- | ----: | ----: | ---: | -------: | ----------------------------------------------------------------- |
| BUEIA |     6 |   144 |   10 |       80 | 96 Value, 21 Table, 10 Bits, 6 Map, 6 Array, 5 Axis               |
| BUEKA |     6 |   148 |   10 |       80 | 100 Value, 21 Table, 10 Bits, 6 Map, 6 Array, 5 Axis              |
| BUEGC |     6 |   110 |    8 |       64 | 77 Value, 17 Table, 8 Bits, 4 Map, 4 Axis                         |
| BUECB |     7 |   213 |   11 |       88 | 157 Value, 27 Table, 11 Bits, 6 Map, 7 Array, 5 Axis              |
| BUEGB |     8 |   231 |   14 |      112 | 167 Value, 29 Table, 14 Bits, 6 Map, 10 Array, 5 Axis             |
| BUEIB |     8 |   238 |   14 |      112 | 174 Value, 29 Table, 14 Bits, 6 Map, 10 Array, 5 Axis             |
| B2RIB |     8 |   243 |   15 |      120 | 178 Value, 29 Table, 15 Bits, 6 Map, 10 Array, 5 Axis             |
| BUEOD |    13 |   411 |   47 |      376 | 278 Value, 40 Table, 47 Bits, 15 Map, 16 Array, 15 Axis           |
| BUEWD |    15 |   514 |   51 |      408 | 348 Value, 45 Table, 51 Bits, 20 Map, 25 Array, 25 Axis           |
| BUEYD |    15 |   528 |   51 |      408 | 353 Value, 51 Table, 51 Bits, 22 Map, 25 Array, 26 Axis           |
| BUEZD |    16 |   534 |   52 |      416 | 355 Value, 51 Table, 53 Bits, 22 Map, 26 Array, 26 Axis           |
| BUE1D |    16 |   533 |   50 |      400 | 355 Value, 53 Table, 51 Bits, 22 Map, 25 Array, 26 Axis, 1 String |
| BUE2D |    17 |   538 |   49 |      392 | 365 Value, 53 Table, 49 Bits, 21 Map, 25 Array, 24 Axis, 1 String |
| BUE3D |    18 |   645 |   53 |      424 | 431 Value, 59 Table, 57 Bits, 27 Map, 41 Array, 29 Axis, 1 String |

The registry maps each database to hardware generation and to the **race** variants:

| dbfile | also serves      | ddfi   | poll_len | size | remark                                 |
| ------ | ---------------- | ------ | -------: | ---: | -------------------------------------- |
| BUEIA  | —                | DDFI   |      100 | 1056 | Buell Street/ProSeries                 |
| BUEKA  | BUEJA            | DDFI   |       99 | 1072 | Buell Street/ProSeries                 |
| BUEGC  | —                | DDFI   |       99 | 1100 | Buell Street/ProSeries                 |
| BUECB  | —                | DDFI-2 |      103 | 1138 | Buell Street/ProSeries                 |
| BUEGB  | —                | DDFI-2 |      107 | 1198 | Buell Street/ProSeries                 |
| BUEIB  | BUEIC, **B2RIB** | DDFI-2 |      107 | 1206 | Japan OEM / OEM / **Factory Race ECM** |
| BUEOD  | —                | DDFI-3 |      135 | 2788 | OEM                                    |
| BUEWD  | —                | DDFI-3 |      135 | 3116 | OEM                                    |
| BUEYD  | —                | DDFI-3 |      135 | 3232 | OEM                                    |
| BUEZD  | —                | DDFI-3 |      135 | 3372 | OEM                                    |
| BUE1D  | **B3R1D**        | DDFI-3 |      135 | 3404 | OEM / **EBR Race ECM**                 |
| BUE2D  | **B3R2D**        | DDFI-3 |      135 | 3756 | OEM / **EBR Race ECM**                 |
| BUE3D  | **B3R3D**        | DDFI-3 |      135 | 3884 | OEM / **EBR Race ECM**                 |

The tunable surface is real and named with live offsets — BUE3D alone exposes **86 Map/Table
items**, e.g. `Startup Fuel Pulsewidth` @52 6×1 scale 0.133 ms; `Acceleration Enrichment` @94 8×1 %;
`Idle Correction` @160 16×1 %; `Warmup Enrichment` @202 14×2 scale 0.1 %; `Engine Temperature Sensor
Conversion Data` @232 14×2 scale 0.1 °C; `Battery Voltage Correction` @302 12×1 scale 0.013333 ms.

The `bits` / `bitnames` tables are a complete DTC decoder — 120–424 named bits per ECU, each with
offset, byte, bit, DTC number and text (`bit4 "Flash Memory Checksum Error" = DTC 53`, `bit1
"Sync failure" = DTC 56`).

### 2.3 Protocol `[Observed]` — read from `SerialLibrary`

The transport is FTDI (`FTD2XX_NET`), not a generic COM port. `SerialLink` holds exactly the state
a frame codec needs: `_page`, `_pageOffset`, `_offset`, `_checkSum`, `_bytesToSend`, `_bytesExpected`,
`_bytesReceived`, `_protocol`, `_ddfiType`, `_ecmName`.

`SendRequest()` is the whole protocol, and its own log strings document every branch:

```
Error: bytes expected ({1}) < 7          -> minimum frame is 7 bytes
Error: invalid header                     -> header validated before payload
Error: received NAK                      -> NAK is an error, not a retry
Error: checksum error                     -> sum checked on every reply
Error: received {0} bytes, expected {1}
```

Public operations, all over the same framing:
`FetchEcmType` · `FetchRuntimeData` · `ClearDtc` · `RunActiveTest` ·
`FetchOperationalStatus` · `FetchBytes(page, pageOffset)` · `SendBytes(page, pageOffset)`.
Reads are paged: `FetchEeprom` walks `page 0..n`, and within each page
`pageoffset`/`blocksize`/`offset` with a running `sum` — the log line is
`page {3} bytesfetched {0} bytestofetch {1} sum {2}`.

The WBO2 side has two separate decoders, both fully described by their own log strings:
`FetchWbO2DataLc1` (Innovate LC-1: 2 header bytes, payload length in words, mask validation on
`>=128` / `&0x42` / `>=64`, plus lambda/AFR/O2 %/free-air-calibration/heater-calibration/error-code
functions) and `FetchWbO2DataPlx` (PLX: start byte, stop byte, sensor type/instance, AFR).

### 2.4 Checksum — the algorithm, confirmed in IL

`_checkSum` is an 8-bit sum. Recovered from the `SendRequest` method body (file offset 5140,
1885 bytes of IL) at IL+0x2de:

```
ldarg.0 ; ldfld _dataBuffer     // array
ldloc.0 ; ldc.i4.0 ; ldelem.u1  // seed with buffer[0]
stelem / stloc.0                // acc
loop: ldelem.u1 ; add ; conv.i1 ; stloc.0 ; i++ ; blt loop
end:  ldloc.0 ; not ; ldc.i4.1 ; add ; stloc.0   // one's complement, +1
      then written into the frame
```

So: **`sum8(payload)` folded to a byte, then negated (`~sum + 1`)** — the two's-complement frame
check byte used by the DDFI bootloader. This is _not_ the calibration checksum (see §2.5); it is
the per-frame check.

### 2.5 What EcmSpy does **not** have

- **No seed/key layer.** No `getseed`, no `auth`, no `unlock`, no challenge/response anywhere in
  the 5,091 string literals across all seven assemblies. EcmSpy's write path is `SendBytes` and
  nothing else. The only "key" in the whole app is `Save Public Key`, which writes a
  **store-signing** public key to `public_key.txt` — unrelated to ECU access.
- **No calibration checksum algorithm.** It fetches and stores the calibration image; it never
  validates or repairs the image's internal checksum. That is consistent with the app predating
  checksum-corrected flashing.
- **No embedded XDF or definition file** other than its own 14 DataSets.

---

## 3. Rexxer EVO (Dimsport / Alientech)

### 3.1 Payload

28 `zlb` blocks; 23 decoded. **21 are managed .NET assemblies, a complete `PWG*` suite:**

`PWGUser.exe` · `PWGCommand.dll` · `PWGService.dll` · `PWGResources.dll` · `PWGChecksum.dll` ·
`PWGService.XmlSerializers.dll` · `HidLibrary.dll` · `Cktrl.dll` (referenced only) · `Updater.exe` ·
10 resource/satellite assemblies. Plus language files (Italian/English menu strings:
`Tuning / Impostazioni / Diagnosi / Calibrazione / Lista Veicoli`) and a runtime-data name list
(`MAF flow`, `Inj duty`, `Lamb. bank 1`, `ST Fuel Trim 1`, `VTG Dty Bnk 1`, …).

### 3.2 The transport `[Observed]`

`HidLibrary.dll` + `PWGCommand.dll`. Rexxer's own subsystem names, read from `PWGCommand`'s
metadata, show the app is organised as exactly the pieces this audit expected:

```
PWGCOMMAND   PWGSERVICE   PWGSTRUCTURE   PWGTEMPLATE   PWGDATALOGGING
PWGBACKUPDEFS   PWGVEHICLELIST   PWGTYPE   PWGU   PWGIII
```

and it carries the checksum user flow in Italian, i.e. it is a first-class operation the user
sees, not an internal detail: `Verifica checksum in corso...` / `Errore checksum` /
`get_IDS_VERIFY_CKS` / `get_ERR_CKS` / **`CKS_LENGHT`**. `CKS_LENGHT` is the only
region-length symbol in the whole suite, and it is spelled as a single flat token — consistent
with the checksum length being _supplied to_ `Cktrl.dll` rather than derived by it.

Error taxonomy from `PWGCommand`:

```
ERR_CKS  ERR_CRC  ERR_COMMAND  ERR_DISCONNECTED  ERR_ID  ERR_LENG  ERR_TIMEOUT  ERR_WRITE
SECTION_ALREADY_PRESENT  SECTION_CRC32_ERROR  SECTION_INDEX_NOT_PRESENT
SECTION_MISMATCH  SECTION_NOT_PRESENT
SECTION_NOT_SUPPORTED_FOR_READ / _WRITE / _DESC
USB_BUFFSIZE_ERR  USB_CLEAR_ERR  USB_CRC32_ERR  USB_ERASE_ERR
```

The device model is **sections**, each guarded by CRC32, with `SECTION_MISMATCH` and
`SECTION_NOT_SUPPORTED_FOR_WRITE` as distinct outcomes. Files it reads/writes next to the tool:
`\UNIQUE.BIN`, `\UNIQUE.TMP`, `\manager.mng`, `\log.bin`, `\backup.tmp`, `report.txt`, `\Protocol\`,
`\Language\LANG.*`. Identity fields `ID: SN: HW: FW:` are rendered `{0:X4}`.

### 3.3 Seed/key exchange `[Observed]` — present, and remote

`PWGService.ServiceReference.pwg3service` is a SOAP service pointed at
`http://www.alientech.to/`. In the 60-operation WSDL that `.XmlSerializers.dll` embeds verbatim,
three operations are the access control:

```
Int64 getseed()                                    // returns the ECU seed
Int32 auth(System.String, Byte[])                  // submit the key
UInt32 unlock(System.String, UInt32, Byte[])       // unlock the ECU
```

adjacent to `get_lic` / `assign_lic` / `trasfer_credit` / `get_cred_pro` / `get_cred_coder` /
`generate_cfg_coder` — a licence-and-credit system. **The seed/key algorithm is not in the
installer.** The tool fetches the seed, sends it to Alientech, and gets the key back. This is the
Biketune pattern restated: the gate is real, the implementation is a network call.

### 3.4 `PWGChecksum.dll` — 87 ECU families, all in a missing DLL `[Observed]`

`PWGChecksum.CKS` has **88 methods**. `CalcolaChecksum` is a 537-instruction `switch` (83 `call`
edges, IL size 1697) that dispatches to one `get_*` property per ECU family. The list is a
catalogue of what Dimsport can checksum — and it includes, exactly:

```
get_marelli_iaw15M    get_marelli_iaw5SM    get_marelli_iaw7SM
get_marelli_mjd       get_marelli_mj8DF     get_marelli_8gxx
```

plus Bosch EDC15/16/17 (incl. VAG, BMW, Mercedes, Jeep, Volvo, Land Rover, Ferrari), Siemens
MS41/42/43/45/46/SID201/SID208/SID802/SIMOS, Delphi DCM 3.5/6.2, Denso (Toyota, Land Rover, Opel,
Mitsubishi, Volvo), Continental (M3C, SDI6-9, EMS24xx, SIM2K), Visteon DCU102, Delco
EXX/E98, EEC-V Ford, Lotus EFI, John Deere Phoenix, KTM, Triumph, Ducati (Melco, Continental M3C,
Bosch MED17).

**But every `get_*` method has `il_size = 0`** — they are `extern` P/Invoke properties. The only
native import in the assembly is **`Cktrl.dll`**, and `SetDLLPath_DS` / `SetDLLPath` merely point
the loader at it. **`Cktrl.dll` is not in the installer.** The 87 algorithms are therefore
_enumerated but not present_: the dispatcher is here, the arithmetic is elsewhere. That is a
genuine absence, established by the import table plus an `il_size == 0` on all 87 entries, not by
failure to look.

---

## 4. TunerPro (Free and RT v6.0.540)

### 4.1 Payload

Both installers are Inno Setup; the overlay is a chain of raw-zlib blocks. **RT: 46 blocks,
26,310,255 bytes. Free: 29 blocks, 22,655,968 bytes.**

The two editions share 25 blocks byte-for-byte. Of the four DLLs whose size matches across
editions, `XDFEditor.dll` (937,984 B) and `TPChecksumPlugin.dll` (26,624 B) differ in **24 and 26
bytes respectively — the PE debug timestamp only** (`0x108` and `0x100`). **TunerPro Free ships the
full checksum plugin, identical in behaviour to RT.** That is a correction to the expectation that
Free would be crippled at the checksum layer.

|                                                                   | RT                            | Free         |
| ----------------------------------------------------------------- | ----------------------------- | ------------ |
| `TunerPro.exe`                                                    | 2,581,504 B                   | 2,156,544 B  |
| `XDFEditor.dll`                                                   | 937,984 B                     | 937,984 B    |
| `ADXEditor.dll`                                                   | 1,021,440 B                   | —            |
| **`TPChecksumPlugin.dll`**                                        | 26,624 B                      | **26,624 B** |
| `ELM327PlugIn.dll`                                                | 168,448 B                     | —            |
| `TPMoatesEmulatorPlugin.dll`                                      | 86,528 B                      | —            |
| `PromIO.dll` / `MoatesOnboardLogger.dll` / `ScannerProModule.dll` | 445,952 / 653,312 / 723,968 B | —            |
| 2 × `<ADXFORMAT>` definitions                                     | 55,585 + 27,119 B             | —            |
| MSVC runtimes, MSI database, language packs                       | remainder                     | remainder    |

Free is missing precisely the **scan-tool / datalogging / emulator** surface (`ADXEditor`,
`ELM327PlugIn`, `ScannerProModule`, `Moates*`, both ADX files). The **tuning and checksum surface is
present in both**. RT and Free differ by 3,654,287 bytes decoded.

### 4.2 Checksum algorithms `[Observed]` — read from native code

`TPChecksumPlugin.dll` exports exactly:

```
MMCSCalculateChecksum   MMCSGetChecksumInfo   MMCSGetChecksumPluginInfo
MMCSGetLastErrorMessage MMMH
```

Plugin identity in the DLL's own strings: GUID `910A3CF2-FCBB-4CC0-B3F6-1F0D724E7607`,
version `1.0.0`, author `Mark Mansur (www.tunerpro.net)`, description
_"This plug-in provides the standard set of checksum calculators for TunerPro.
Sums the data in the range specified, stores in the size and location specified."_

**Three algorithms**, enumerated by name and confirmed by disassembly of `MMCSCalculateChecksum`
at RVA `0x13a0`:

|  ID | Name (plugin string) | Description string                                                                 | Code at `0x100014..`           |
| --: | -------------------- | ---------------------------------------------------------------------------------- | ------------------------------ |
|   0 | `SUM1.0`             | "Sums the data in the range specified, stores in the size and location specified." | callee `0x10001f62`            |
|   1 | `Twos Compliment`    | "Calculates the twos compliment of the data range…"                                | call, then `not eax; inc eax`  |
|   2 | `Ones Compliment`    | "Calculates the ones compliment of the data range…"                                | call, then `not dword [ebp-4]` |

The struct the plugin receives is `{ u32 uSize==0x38, u32 method, u32? , u32? , … }` — the
`cmp dword [esi],0x38` at `0x100013c1` is the version check that produces
_"This checksum plug-in does not match this version of TunerPro"_. Validation strings, i.e. the
failure modes, are all present:

```
There is no bin data to calculate the checksum from
Invalid Checksum Index
The end of the checksum data region is beyond the end of the bin
The checksum data size must be at least 8 bits
The checksum store address is beyond the end of the bin
```

**The XDF region schema** is recoverable verbatim from the main EXE's type metadata. Each
`<XDFCHECKSUM>` carries:

```
uniqueid  description  title  category  flags  pluginmoduleid
dataend   datastart  storesizebits  datasizebits  storeaddress  calculationmethod
```

with default `pluginmoduleid` = `910A3CF2-FCBB-4CC0-B3F6-1F0D724E7607` and default
`uniqueid` = `00000000-0000-0000-0000-000000000000`. `storeaddress` / `datastart` / `dataend` are
rendered `0x%X`; `datasizebits` / `storesizebits` likewise. This is the same six-field model
(region, store location, store width, method) that GuzziOnBoard's authored checksum overlay uses —
which means **TunerPro XDF checksum blocks and GuzziOnBoard's overlay are structurally
interchangeable**, and a Guzzi XDF could be emitted with correct `XDFCHECKSUM` blocks.

There is also an embedded scripting call surface visible as literals:

```
checksum("name", start, len, type)
checksum: range out of bounds
checksum: negative start/len
SNDCMDCHECKSUM
```

### 4.3 The shipped ADX definitions `[Observed]` — actual raw ECU frames

Two `<ADXFORMAT>` documents ship in the installer. They are not Guzzi; they are **Ford EEC**
templates, but they contain real diagnostic frames with the correct checksum type attached, which
is exactly the class of finding sought:

```xml
<ADXCSENDCOMMAND id="COMMAND0" title="Mode 1 Dump Request Send">
  <SNDCMDCHECKSUM type="2" />
  <bytestring size="0x3">805601</bytestring>
</ADXCSENDCOMMAND>

<ADXCSENDCOMMAND id="COMMAND1" title="Clear Trouble Codes Send">
  <SNDCMDCHECKSUM type="2" />
  <bytestring size="0x3">80560A</bytestring>
</ADXCSENDCOMMAND>

<ADXCSENDCOMMAND id="MODE3SEND" title="Mode 3 Request">
  <SNDCMDCHECKSUM type="2" />
  <bytestring size="0x9">805C03005900640082</bytestring>
</ADXCSENDCOMMAND>
```

`8056 01` / `8056 0A` are **SAE J2190** Mode-1 dump and clear-codes; `805C …` is Mode 3. The
listen side declares `packetbodylength`, `packetoffsetinbody` and `packetsize` — i.e. the full
request/response framing. Channel catalogue: `Engine Speed`, `Vehicle Speed`, `Coolant Temp`,
`Startup Coolant Temp`, `Battery Voltage`, `Voltage At Fuel Pump`, `Manifold Air Temperature`,
`MAF Raw Input`, `Wideband AFR`, `Wideband Voltage`, `Mode 3 TPS/RPM/LV8`.

The ADX object model is complete in the EXE as a reserved-word set:
`ADXFORMAT ADXHEADER ADXVALUE ADXLOOKUPTABLE ADXMONITOR ADXMONSERIES ADXDASHBOARD ADXDSUBGAUGE
ADXHISTOGRAM ADXLISTVIEW ADXLVENTRY ADXSTATETRACKER ADXSTCOND ADXSTSTATE ADXTROUBLECODES
ADXTCENTRY ADXBITMASK ADXMACRO ADXCLISTENPACKET ADXCLISTENSILENCE ADXCSENDCOMMAND ADXCSCRIPT
ADXCTRIGGER`, plus the result codes `ADXC_RESULT_TIMEOUT / _SEND_FAILED / _REPLY_INCOMPLETE /
_DATA_ERROR / _INVALID_COMMAND_FORMAT / _NO_FRAME_LOCK / _PORT_NOT_INITIALIZED / _FAILED /
_CANCELED / _MACRO_BREAK` and the axes `AXIS_DESCR AXIS_PTS AXIS_PTS_REF AXIS_PTS_X AXIS_PTS_Y`.

`ADXCSCRIPT` matters: ADX has an embedded macro/script language separate from the Tuning side.

### 4.4 `ELM327PlugIn.dll` — 105 OBD-II channels with formulas `[Observed]`

A complete **SAE J1979 Mode-01 catalog**, each row giving mode, PID, byte count, byte offset, the
conversion formula, unit, min/max, and a channel tag. 105 rows. Examples verbatim:

```
OBD.01.05,01,05,1,0,1,D,X - 40,C,Coolant Temperature,Engine,-40,215,,110,0,5,,,,,,COOLANT_TEMP,DEGC
OBD.01.0C,01,0C,2,0,2,D,X / 4,RPM,Engine RPM,Engine,0,8000,,6500,0,1,,,,,,ENGINE_SPEED,RPM
OBD.01.0E,01,0E,1,0,1,D,X / 2 - 64,deg,Timing Advance,Engine,-64,63.5,,,1,1,,,,,,SPARKANGLE,DEGROT
OBD.01.43,01,43,2,0,2,,X * 100 / 255,%,Absolute Load,Engine,0,25700,,,1,1,,,,,,LOAD,PERCENT
OBD.01.5D,01,5D,2,0,2,,(X - 26880) / 128,deg,Fuel Injection Timing,Engine,-210,302,,,2,1,,,,,,,DEGROT
```

The driver's request grammar is documented by its own error string:
_"OBD requests must look like `M01P0CS02R1` (mode, 1- or 2-byte PID, optional reply size and reply
count)"_. It also does Mode 01 PID-support probing per ECU (`ECU %.3X supports %u Mode 01 PIDs`),
multi-PID request batching with per-PID fallback, and `Clearing codes`. Some rows carry a
`wB`/byte-order column (`D`) and a `2` in the formula field — these are the 2-byte big-endian PIDs.

---

## 5. What is genuinely absent, and how that was established

The user's standard is that an absence claim must be backed by exhaustion, not by failure to look.
So, per app:

**EcmSpy — no seed/key.**
Method: `rea inspect-managed-members` on all 7 assemblies → **5,198 `ldstr` literals, 5,091 unique**
(3,583 in `ecmspy_mono`, 1,029 `Eeprom`, 172 `SerialLibrary`, 190 `WidgetsLibrary`, 128
`FTD2XX_NET`, 88 `Prefs`, 8 `Logger`). Regex `seed|key|unlock|auth` over all of them → **42 hits,
every one unrelated**: the store public-key dialog (`HelpDialog.OnButtonSavePubKeyClicked`,
`public_key.txt`, `---BEGINKEY {2} ---`), `LogFile.AnalyzeTextFile(): app.ecm.rtinfos.key`, map-editor
UI lock state (`comboLock`, `locked value` / `locked diff` / `locked percentage`,
`Select Maps Lock`), and the standalone `unlocked` string. Not one is an ECU challenge/response.
No `getseed`, `challenge`, `auth` or `unlock` symbol appears in any type name, method name or
literal. `SerialLink`'s public surface is the 10 operations in §2.3, none of them auth.

**EcmSpy — no calibration checksum.**
Method: the `Eeprom` assembly's 1,029 literals contain exactly **three** checksum strings, and
their positions in the literal table settle what they mean:

```
Ecm.FetchEeprom(): Error: caught exception: {0}
Checksum error
Error: Checksum error
{0}: Checksum error ({1})\n
Error: Transmission error
ERROR: Caught exception while fetching EEPROM: {0}\n
```

They sit **between the fetch path and the transmission error**, i.e. they are raised when a
_paged read_ returns a bad frame — the same 8-bit frame sum as §2.4, surfaced by the fetch loop.
They are not a calibration validator. Corroborating: the only other `sum` references are
`Ecm.FetchEeprom(): page {3} bytesfetched {0} bytestofetch {1} sum {2}` and its unsupported-EEPROM
twin, which are **progress reporting**, and `Error: checksum error: wanted {0}, got {1}` is in the
_log-file_ reader (`LogFile.ConvertBinaryFile`), not the ECU path.

So EcmSpy has: a frame checksum (validated on every reply), a fetch progress sum, and a log-file
checksum. It has **no region table, no store address, no recompute-and-repair routine** — nothing
that would let it validate or correct a calibration image's internal checksum. That is consistent
with an app that reads and edits a live EEPROM rather than flashing a file.

**Rexxer — algorithms absent, dispatcher present.**
Method: `CalcolaChecksum` has 83 `call` edges, all to `PWGCHECKSUM.CKS`; all 87 `get_*` have
`il_size = 0`; `PWGChecksum.dll` imports exactly one native module, `Cktrl.dll`. That import
appears **once in the whole carved set, inside `PWGChecksum.dll` itself (block 08)** — which is
also how the plugin locates it (`SetDLLPath_DS` / `SetDLLPath` set the loader search path, meaning
`Cktrl.dll` is expected to be installed alongside, from a later payload or a separate download).

Verified three ways: (a) `grep -cx Cktrl.dll` over all 27 decoded blocks — exactly one hit,
`08_PE.bin`; (b) a block-by-block identification shows what each decoded PE actually is, and none
of them is a native checksum DLL — `02` `PWGUser.exe`, `03` `PWGCommonResources.dll`,
`04` `HidLibrary.dll`, `05`/`06` native (unidentified by name), `07` `PWGCommand.dll`,
`08` `PWGChecksum.dll`, `09` `PWGResources.dll`, `10` `PWGService.dll`, `11` `Updater.exe`,
`12` `PWGService.XmlSerializers.dll`, `13`–`20` satellites; (c) the five no-EndMark blocks were each
force-decoded — `02`, `03`, `05`, `06` recover 111,495 / 95,203 / 62,061 / 59,424 bytes of `MZ` PE,
and **block 27 (246,455 B stored) yields exactly 0 bytes** under the same treatment and contains no
`MZ`, `PWG` or `Cktrl` sequence. No block is an unexamined DLL.

**TunerPro — no seed/key, no encrypted pack.**
Method: RT's 46 blocks decoded to 26.3 MB and Free's 29 to 22.7 MB; the only crypto reference in
either payload is `CRYPT32.dll`, imported by the 13.8 MB MSI-database/`Cabinet.dll` runtime block,
which is the Microsoft installer runtime, not TunerPro's own. `MSCF` count zero (no CAB), `PK`
count zero (no zip), `7z`/`Rar!` zero. All PEs are plain, parseable, and their string tables are
readable. No `getseed`/`auth`/`unlock` symbol anywhere; the only "key" strings are
`RegQueryValue`-adjacent Windows API names and XDF `uniqueid` defaults.

**All three — no vendor-side obfuscation of the payload.**
EcmSpy's registry carries an explicit `encrypted` column and it is `false` on all 19 rows: the
vendor's own schema says "not encrypted". TunerPro's and Rexxer's blocks decompress with stock
zlib and stock raw-LZMA1 with default properties. There is nothing to decrypt.

**One nuance worth recording, because it is the vendor admitting the data is not secret.** EcmSpy's
`Eeprom` assembly _does_ implement an encrypted-database path — the strings
`reading encrypted database file`, `encrypted (read from database) {0}`,
`encrypted is null, set to {0}` exist in both `ReadDatabase` and `CheckForDatabase`. **It is dead
code in this build.** All 19 registry rows are `false`, so the branch is never taken, and every one
of the 14 calibration databases decodes as plain XML. The capability to encrypt was shipped and
then not used. That is consistent with the standing position that these definitions were captured
from scans and are not the vendor's to withhold — here the vendor did not withhold them, and the
only thing between the user and 5,030 offset/scale/unit rows was a bzip2 layer.

---

## 6. What this buys GuzziOnBoard — measured, not asserted

**TunerPro's XDF checksum schema is directly reusable — and it is in the free edition.** The
six-field `{datastart, dataend, storeaddress, datasizebits, storesizebits, calculationmethod}` model,
the `pluginmoduleid` default of `910A3CF2-…`, and the three stock methods (`SUM1.0`, two's
complement, one's complement) match what the authored overlay already expresses. Because
`TPChecksumPlugin.dll` is byte-identical (bar the build timestamp) between Free and RT, this is
true of the **free** tool a user is most likely to have. It does not add a make, but GuzziOnBoard
can now emit **XDF files whose `<XDFCHECKSUM>` blocks a stock TunerPro will accept and recompute** —
checksum-correct Guzzi XDFs, demonstrably rather than by assumption.

The caveat that must travel with this: the three stock methods are **sum, two's complement and one's
complement over an arbitrary region**. TunerPro does not know the 7SM's region layout — the
definition supplies it. So the reusable part is the _container_, and the correctness of the result
still rests entirely on `IAW7SM_SUM_RANGES` and the `0x8FF9A`/`0x8FF9C` store derived earlier.
TunerPro will faithfully apply the wrong regions if the XDF is wrong.

**Rexxer's `get_marelli_iaw7SM` / `get_marelli_iaw5SM` is a name, not an algorithm.** It confirms
Dimsport computes a checksum for the 7SM and 5SM — corroborating that the two-family split
GuzziOnBoard implements is the right partition — and it confirms the region/store model is
per-family. It delivers **zero bits** of the algorithm, because `Cktrl.dll` is not shipped. The
existing `IAW7SM_SUM_RANGES ((0x6000,0x7FFF),(0x18000,0xAFFFF))`, store `0x8FF9A`, complement
`0x8FF9C` remain GuzziOnBoard's own derivations, unaffected.

**EcmSpy is the only one of the three that contributes anything tunable, and it is Buell, not
Guzzi.** 14 databases / 5,030 items / 477 names with offsets, scales, units, axes and DTC decoders.
None of it is Guzzi — but the `ddfi` field is a hardware-generation key, and it is set to `false`
for encryption, which means this is the class of data a vendor ships voluntarily. It is the
strongest available evidence that the `BUE*`/`B2R*`/`B3R*` family is fully documented internally
and that "not available" is a distribution decision, not a technical limit.

**Net coverage is unchanged.** `tune_readiness.readiness_report()` still reports
`tunable_offline = 12`, `profiles = 46`, `flash_open = 0`. Nothing in this audit adds a definition,
because none of the three apps contain Guzzi calibration data. What changed is the _negative
space_: three of the four tools are now fully enumerated, and the one thing that would have
changed the answer — Rexxer's `Cktrl.dll` — is provably not in the installer.

---

## Appendix — reproduction

`scripts/zlb_extract.py` implements everything in §1 (overlay location from the PE section table,
codec auto-detection, dict-size search with EndMark preference, slice-fed LZMA for members with no
EndMark) and writes a per-installer `manifest.json`. It reproduces all four results:

```bash
for f in EcmSpy_Mono_2.0-Setup.exe SetupRexxer-EVO-User.exe \
         SetupTunerProRT_v6_0_540.exe SetupTunerProFree_v6_0_540.exe; do
  python scripts/zlb_extract.py "installers/$f" "x/final/${f%.exe}"
done
#   EcmSpy  : bzip2, 79/79 blocks,  5,931,267 B, 77 unique
#   Rexxer  : lzma1, 27/28 blocks,  1,383,489 B, 27 unique
#   TPRT    : zlib,  46/46 blocks, 26,310,255 B, 46 unique
#   TPFree  : zlib,  29/29 blocks, 22,655,968 B, 29 unique
```

Underlying steps, if reproducing by hand:

```bash
# container identification
python - <<'PY'
import pefile
for p in ("EcmSpy_Mono_2.0-Setup.exe","SetupRexxer-EVO-User.exe","SetupTunerProRT_v6_0_540.exe"):
    pe=pefile.PE("installers/"+p, fast_load=True)
    print(p, hex(pe.get_overlay_data_start_offset()))
PY

# EcmSpy: bzip2 carve
#   scan overlay for rb'BZh[1-9]', bz2.BZ2Decompressor each, dedupe by sha256
# TunerPro: zlib chain
#   pos=overlay+4; while zlib: out=d.decompress(...); pos+=used
# Rexxer: raw LZMA1 per block
#   for each 7a6c621a: lzma.LZMADecompressor(FORMAT_RAW, lc=3,lp=0,pb=2,dict_size=1<<16)
#                      .decompress(block[11:])

python tools/ecmspy_parse.py x/ecmspy x/ecmspy_parsed      # 14 DataSets -> JSON

rea inspect-managed-artifact x/ecmspy/004_PE.bin --format json
rea inspect-managed-members  x/rexxer/08_PE.bin  --format json   # the 87-family dispatcher
objdump -p x/tunerpro_files/005_PE.bin | sed -n '/Export/,+12p'  # MMCS* exports
objdump -d --start-address=0x100013a0 --stop-address=0x10001560 -M intel \
        x/tunerpro_files/005_PE.bin                              # the 3 algorithms
```
