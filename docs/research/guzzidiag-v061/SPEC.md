> **Historical research draft — not an implementation specification.** This
> snapshot retains contradictory and superseded statements for traceability.
> The controlling integration notes are [README.md](README.md). In particular:
> `+0x08` is a declared length, not an authoritative wire length; the wire
> framing and accumulator's checksum role are unknown; the 2zlp connect helper
> does not read an echo; `0x33` and `0x34` are not proven part numbers; the
> `dest+4` and `dest+2` paths are distinct; and synthetic section 16 is not
> evidence. The original draft's inferences about ECU family, absence of
> security access and 5AM are not proof. Do not use this draft to send traffic.

# GuzziDiag V0.61 — Transaction Specification (reimplementation-ready)

**Targets.** `GuzziDiag_V0.61.exe` (476,160 B, PE32/i386, no CLR directory) and `GuzziCanDiag_V0.02.exe` (556,544 B, PE32/i386, no CLR directory).

**Purpose.** This document is the implementable counterpart to `REPORT.md`: it states, byte by byte, what `GuzziDiag` puts on the wire, in what order, with what timing, so that an equivalent transaction layer can be coded inside GuzziOnBoard. Descriptive analysis stays in `REPORT.md`; this file is the contract.

**Evidence grading used throughout**

| Grade | Meaning |
|---|---|
| **O** | Observed directly in the disassembly (an instruction, an immediate, an xref). Reproducible by re-reading `disasm61.txt` at the cited address. |
| **D** | Derived from O facts by simple arithmetic/control-flow reasoning (e.g. "the two bytes at `+0x1d`/`+0x1e` are assembled big-endian"). |
| **I** | Inference or hypothesis. Plausible, consistent with the data, but not proven. Must not be coded as if certain. |
| **U** | Unknown / not recoverable from the supplied binaries. Requires an experiment or a different artifact. |

Addresses are absolute VAs in `GuzziDiag_V0.61.exe` unless marked `can:` (GuzziCanDiag) or `file:` (raw file offset). Disassembly line numbers refer to `work/disasm61.txt` / `work/disasm_can.txt`.

**Revision note.** This specification supersedes two statements in `REPORT.md` §3 and §7: (a) the `[0x474384]+0x00` slot is a *payload length*, not a "header/handle slot"; (b) the firmware image is **not** observed to be split into `0x36` (WriteMemoryByAddress) blocks — no `0x36` service byte exists anywhere in the frame builder, and the write path is board-driver-specific (see §7). Everything else in `REPORT.md` remains valid.

---

## 1. Target facts that constrain the implementation

| Fact | Value | Grade |
|---|---|---|
| Serial API access | Static IAT, KERNEL32 slots `0x472b60`–`0x472b80` (ClearCommError, ReadFile, CreateFileW, SetupComm, GetCommState, SetCommState, SetCommTimeouts, WriteFile, EscapeCommFunction) | O |
| Host timer resolution | `timeBeginPeriod` imported from `WINMM.dll`; the read loop polls in 1 ms granularity | O |
| Read timeout | `SetCommTimeouts` with a 100 (`0x64`) and a 10 (`0x0a`) field | O |
| Baud | Generic bring-up selects 1200 baud (`0x4b0`); the type-5 driver opens at `0x28A0` = 10400 baud and the block-5 setup reopens at `0x1E84` = 7812 baud; `0x45e0cc` is a single float constant (`2.0`) used in a control-bit switch, not a divisor table | O/D |
| Handle lifetime | One process-wide port handle at `0x47425c`; `0x4742dc` is the connection state (`0xffffffff` = not connected, `1` = connected) | O |
| Device path | Template at `0x4754f0` / `0x45e0c0` (UTF-16 `\\.\COM…`-style path, `SHELL32.DLL` suffix observed in the template data) | O |
| Frame/transaction struct | 28-byte global at `0x474384` (see §4) | O |

## 2. Port layer (what an implementation must reproduce)

### 2.1 Open / configure (`0x43d4a0`)

```
CreateFileW(path, OPEN_EXISTING, …)                               ; 0x43d505
SetupComm(h, <event count>, <event count>)   ; skipped when size checks fail
                                                                  ; 0x43d533
GetCommState(h, &dcbid)                                           ; 0x43d540
   -> byte size / parity / stop bits copied into the DCB, control
      bits OR-ed from a small integer parameter, float parameter
      classified against 1.0 and 2.0
SetCommState(h, &dcbid)                                           ; 0x43d611
SetCommTimeouts(h, &ct)   ; ct carries 100 (0x64) and 10 (0x0a) fields ; 0x43d639
```

**O (there is no divisor table).** The `fld`/`fucomp` pair at `0x43d54e`–`0x43d5a8` does not index a table. `0x45e0cc` is one float constant, `2.0` (`00 00 00 40` in `.rdata`); the code compares a float parameter against `1.0` (`fld1` at `0x43d55c`) and then against that constant, writing a selector byte (`1` or `2`) to `[esp+0x24]`. The `cmp`/`dec` chain at `0x43d5ad`–`0x43d5c2` is a four-way switch on a small integer parameter (10, 11, 12, 13), whose arms OR bits into the DCB control word (`0x1000` for 10 and 11, `0x2004` for 12, `0x300` for 13). Only the 13-arm does arithmetic: it stores `0x1311` in a 16-bit field and computes `value/10` and `(value/10) × 7` (`0x43d5c4`–`0x43d5e3`). The baud rate itself is the Win32 `DCB.BaudRate` value supplied by the caller (`0x4b0` = 1200 in the generic bring-up, `0x28A0` = 10400 in the type-5 driver); no division table is consulted, and the 10–13 parameter's meaning is not resolved.

`0x43d42d` is the lighter "ensure open" helper: it opens the same path and calls `ClearCommError`, returning the handle (or `0`/`-1` on failure). `0x43d467` is the read helper: ensure open, then `ReadFile(handle, buf, len, &n)`; `0x43d67b` is the write helper: ensure open, then `WriteFile(handle, buf, len, &n)` (four arguments, `ret 0xc`). It returns the port handle on success and `0` on failure — a success flag, not a byte count.

**Reimplementation note.** The tools open lazily on every primitive; there is no single "connect" call that keeps the handle. A reimplementation may open once, but must still purge before each transaction (see §2.3).

### 2.2 Purge / flush (`0x403e43`, `0x40d0db`)

Both wrappers perform the same sequence:

1. Call the purge thunk (`0x4754bc`) with the port handle.
2. Set `[0x474384]+0x04 = 0xffffffff` (clear the error/status field).
3. Call `0x4754c0` with the handle and, on the success path, `[0x474384]+0x04` set to a byte count; repeat until that count is zero.
4. `Sleep(10 ms)` and retry (`0x448c38`).
5. Return 1 on success, 0 on failure. `0x403e43` additionally checks `[0x4742dc] == 1` (connected) and honours the "data available" flag at `0x474258`.

**Caveat on the thunks.** `0x4754bc`, `0x4754c0` and `0x4754c4` are *not* IAT slots; they are globals holding function pointers installed at runtime (the file image contains zeros at those addresses), so their bodies cannot be read statically. Their roles are inferred from call context — `0x4754bc` is always called immediately before a purge-style wait, `0x4754c0` is always called with the port handle and the transaction length just stored at `[0x474384]+0x00`, `0x4754c4` is always called inside a retry loop — and remain an inference rather than an observation. A reimplementation should treat the trio as "purge / transmit / receive" and confirm the mapping against the Win32 API set (`EscapeCommFunction`, `WriteFile`, `ReadFile`) with a live capture.

**O (a second, toggle-style purge).** A separate helper at `0x43d6ee(handle, mode, value)` dispatches on `mode` and, for modes `1`/`2`/`3`, calls `EscapeCommFunction` with a code selected by `value`: mode 1 → `6` (value 0) or `5` (value ≠ 0); mode 2 → `4`/`3`; mode 3 → `9` when `value == 0` and `8` otherwise. In the type-5 driver (`0x41a4fc`) and in the routine at `0x4176xx`, the pair `(3, 1)` → `(3, 0)` is emitted as a *pulse* around waits: `(3,1)`, `Sleep(200)`, `(3,0)`, `Sleep(200)`, `(3,1)`, `Sleep(1400)`, `(3,0)`, `Sleep(200)`. The two codes (`8` and `9`) are therefore used as a matched on/off pair rather than as independent purge requests; codes `8`/`9` are not part of the standard Win32 `EscapeCommFunction` set, which suggests vendor-specific meanings.

The same caveat applies to the delay plumbing: `0x448c38` is a wrapper, not a sleep itself — it guards once and then tail-jumps through the runtime pointer at `0x472b50`. The neighbouring pointer `0x472b54` is called with a port handle plus a millisecond timeout (e.g. `push 8; push ds:0x474248; call ds:0x472b54`), which is consistent with `WaitCommEvent` rather than `Sleep`; its identity is not statically determinable.

The purge runs *before* every request frame (see `0x40391f` → `0x40d0db` in the DID-read path).

### 2.3 Driver object and board-driver table

Serial I/O is wrapped in a small C++-style driver object. Field offsets observed at `0x43ef00`–`0x43f5e4`:

| Offset | Meaning |
|---:|---|
| `+0x00` | OS port handle |
| `+0x04` | device-path string pointer |
| `+0x08` | message-type selector (1, 2, 3 …) |
| `+0x0c` | payload/message parameter |
| `+0x18` | baud/port-settings code (`0xfde9` observed) |
| `+0x1c` | variant selector (1, 2 …) |
| `+0x2c` | flag byte (bit 0, bit 1 tested) |

The object's methods are installed at runtime into a pointer table (`0x475520`–`0x475558`, written by `0x43f65f` and `0x43fd79`). The same table is also used to select a **board/firmware-family driver**: `0x43a9c2` switches on a device-type argument and installs a different set of function pointers into the global driver slots (`0x474254`–`0x474350`). For device type 4 it installs `0x405149` at `0x474318`; for type 5 it installs `0x41a4fc`.

**Consequence (I).** Read and write transactions are *not* one shared code path. The shared parts are the port primitives (§2.1–2.2), the 28-byte transaction struct (§4) and the purge helper; the byte sequences that constitute a "write" differ per board driver. Any reimplementation must therefore be parameterised per ECU family rather than hard-coding one write routine.

## 3. Wire framing — what is actually written

**O.** A request frame is transmitted as a contiguous byte string whose length is held in `[0x474384]+0x08` and whose first byte(s) are stored at `[0x474384]+0x0c` and `+0x0d`. Observed request lengths are 2 (`21 97`, `21 82`, `21 33`, `21 34`, `21 36`, `21 37`) and 3 (`30 10 07`, `30 10 00`, `1a 80` + third byte).

**O.** The transmit call carries the payload length: `0x40391a` pushes `0x2` before calling `0x40d0db`, and `0x403e36` pushes `0x3` before calling `0x403e43`. The length argument and the `[0x474384]+0x00` field set inside those routines agree in every traced call.

**D.** The bytes on the wire are therefore the *payload* (`+0x0c … +0x0c+len-1`), not the 28-byte struct. The struct is a transaction descriptor; only its first `len` payload bytes are written. (This corrects the earlier reading that the whole 28 bytes are sent.)

**O.** A dedicated frame-write helper exists at `0x40aa3d`. Its argument list is not fully recoverable from static analysis, but three facts are clear: (a) a mode argument (the value compared against `2` at `0x40aa5c`) selects a special two-byte path (`0x40aa81`–`0x40ab5d`) in which each payload byte is transformed and accumulated; (b) the `mode == 0` path (`0x40acdc`) sleeps first and then zeroes a byte before writing; (c) any other mode value makes the function return `0` immediately (`0x40aef0`). The buffer handed to `WriteFile` is `dest+4`, i.e. the first four bytes of the caller's buffer are never transmitted (see §7.2). The wrapper's success test is `0x43d67b`'s return value, which is the port handle (nonzero) on success and `0` on failure — not a byte count.

**U.** Whether a trailing checksum/length byte is appended after the payload is not visible: every observed write uses exactly the payload length. If the ECU requires an implicit terminator, it must be supplied by the reader-side framing (see §5.2).

**U (scratch offset).** In the `mode == 2` path the prefix and payload bytes are written at `dest+0x80` (`0x40aa8d`, `0x40aaa2`), while the transmit call still starts at `dest+4` (`0x40ac25`); the intervening loop at `0x40ab8e` does not appear to relocate the block. The exact relationship between the assembly area and the bytes actually transmitted is therefore not resolved, and a reimplementation should not assume a contiguous `dest[0..len]` layout.

## 4. The 28-byte transaction struct at `0x474384`

| Offset | Size | Meaning | Grade |
|---:|---:|---|---|
| `+0x00` | 4 | **Payload length** (set from the `push` argument of the purge/transmit helper; e.g. `0x40d11b: mov [ebp+0x0],eax`) | O |
| `+0x04` | 4 | Error/status code; `0xffffffff` = no error; overwritten with `-103` (`0xffffff9d`) on some failure paths | O |
| `+0x08` | 4 | Declared payload length (2, 3, 1, 0 …) | O |
| `+0x0c` | 1 | First payload byte — service selector | O |
| `+0x0d` | 1 | Second payload byte — DID / sub-function / first argument | O |
| `+0x0e` | 1 | Third payload byte (e.g. `0x07` or `0x00` in `30 10 xx`) | O |
| `+0x10` | 4 | 32-bit argument (often `0xffffffff`) | O |
| `+0x14` | 4 | 32-bit argument (often `0xffffffff`) | O |
| `+0x18` | 4 | Counter / sequence number, incremented per request (`0x40c2be`) | O |
| `+0x1c` | 4 | Length consumed by the write path (`0x40c2f8` copies it) | O |

The two length fields are written at different stages: `+0x08` is set by the frame builders (`0x403907`, `0x40c203`, `0x40f063` …) and `+0x00` is overwritten by the purge/transmit helper with the length argument passed by the caller (`0x40d110`–`0x40d11b`). In every traced call the two agree; `+0x00` is the value actually used at write time.

The struct is zero-filled in the file image (`0x474384` region) and initialised at runtime; it is a global, so a single instance serialises all transactions.

## 5. Request / response encoding

### 5.1 Request encoding (observed frames)

| Frame bytes | Builder | Payload length | Notes |
|---|---|---|---|
| `30 10 07` / `30 10 00` | `0x403e04` (len=3) | 3 | Third byte `0x07` or `0x00`; `0x403e04` is invoked with a flag that selects `0x07` vs `0x00` |
| `1a 80` (+ third byte) | `0x40c213` | 2 or 3 | Poll loop; see §5.4 |
| `21 97` | `0x403901` | 2 | Read DID `0x97` |
| `21 82` | `0x40f04b` | 2 | Presence/status query |
| `21 33` | `0x42a5b9` | 2 | Read DID `0x33` (hardware part number) |
| `21 34` | `0x42a6b5` | 2 | Read DID `0x34` (software part number) |
| `21 36` | `0x40f100` | 2 | Read DID `0x36` (supplier ID) |
| `21 37` | `0x40f207` | 2 | Read DID `0x37` (serial number) |

**D.** `0x21` is used as a *read* selector; the value that follows it is the DID. The same numeric value `0x36` appears as a DID here, so the presence of `0x36` in a frame is not evidence of a write.

**I → D (cross-validated).** The numeric pattern (`0x21` + DID, `0x30` + session, `0x1a` + `0x80`) matches the KWP2000 / ISO 14230-3 service numbering (`0x21` ReadDataByLocalIdentifier, `0x10` StartDiagnosticSession, `0x30` IOControlByLocalId, `0x31` StartRoutineByLocalId, `0x33` RequestRoutineResultsByLocalId, `0x3e` TesterPresent, `0x20` StopDiagnosticSession, `0x81` StartCommunication, `0x82` StopCommunication, `0x83` AccessTimingParameter, `0x1a` ReadEcuIdentification, `0x18` ReadDTCByStatus, `0x14` ClearDiagnosticInformation). The naming is corroborated by an external IAW 5AM capture (§14); the numeric values remain the observed constants, and the 5AM comparison also shows why they should not be assumed portable to a different ECU family.

### 5.2 Response encoding

**O.** Responses are read into a buffer and the tool extracts a 16-bit big-endian value from offsets `+0x1d` and `+0x1e`:

```
403930: movzx ebx,BYTE PTR [ebp+0x1d]
403934: shl    ebx,0x8
403941: or     bl,BYTE PTR [ebp+0x1e]
```

The same pattern is used by `0x40f04b` (`0x40f0b5`: `movzx ebx,[ebp+0x1d]; shl ebx,8; or bl,[ebp+0x1e]`).

**D.** A response therefore carries its payload at a fixed offset of at least `0x1f` bytes from the start of the response buffer, and the *last two bytes* of the payload region are the value. The offset is stable across readers; it is not evidence of a fixed-size envelope. A four-byte response `61 <id> <hi> <lo>` preceded by a length byte would place the value exactly at `+0x1d`/`+0x1e` if the read buffer begins at `frame+0x1a`, which is one reading consistent with the observed arithmetic (§14.1).

**U.** The leading bytes of the response (echo of the request, length, service echo) are not decoded; only the tail is consumed. A search of the whole disassembly finds **no** byte-level comparison of a response's first byte against `0x61`, `0x71`, `0x7f` or `0x40`, i.e. the tool never validates the response service selector. A reimplementation that *does* validate it will therefore reject frames this tool accepts; capturing the raw buffer is still required for any framing check.

### 5.3 Handshake magic (new in this revision)

**O.** Two independent constants appear, and they are the ASCII string `zlp` preceded by a version digit:

* `0x706c7a31` = bytes `31 7a 6c 70` = `"1zlp"`.
* `0x706c7a32` = bytes `32 7a 6c 70` = `"2zlp"`.

**O (transmit).** The connect helper `0x43f574` opens the port (`CreateFileW` at `0x43f594`), writes exactly 4 bytes `2zlp` (`mov DWORD PTR [ebp+0xc],0x706c7a32` at `0x43f5a5`; `WriteFile` at `0x43f5b4` with count `4` at `0x43f5ad`), then waits 28 ms (`0x43f5ba`–`0x43f5c4`). It returns immediately if its first argument (the device path) is null (`0x43f57b`–`0x43f57e`). `0x43f580` is an interior address of this routine, not a separate entry point; it is reached by fall-through from `0x43f57e`.

**O (validate).** `0x43f5e4` opens a file (`CreateFileW` with `GENERIC_READ`, `OPEN_EXISTING`), `ReadFile`s 4 bytes, and compares the 32-bit result against `0x706c7a31` and `0x706c7a32`; anything else is rejected (`0x43f633`).

**O (no read-back).** After the write and the 28 ms wait, `0x43f574` stores the handle into the driver object (`0x43f5d2`–`0x43f5d7`) and returns; no `ReadFile` follows the `2zlp` write on this path. The routine therefore does not verify the ECU's reply — it waits a fixed 28 ms and proceeds. Any echo validation must live in a different caller, and none was located in the traced graph.

**O (container validator).** `0x43f5e4` is not a serial reader. It opens a *file* (`CreateFileW` with `GENERIC_READ` and `OPEN_EXISTING` at `0x43f604`), reads the first 4 bytes into a stack slot (`ReadFile` at `0x43f61d`), and compares them against `0x706c7a31`/`0x706c7a32` (`0x43f623`–`0x43f633`); on success it stores the accepted magic at `[esi+0x14]` of the driver object (`0x43f64c`). The comparison at `0x43f623` is a file-magic test, not a serial echo check.

**D.** The four-byte magic plays two roles: a *handshake token* transmitted on the wire (`2zlp`) and the *container magic* of a firmware image file (validated at `0x43f5e4`). The leading digit is a protocol/format revision; `2` is the revision this build speaks, `1` is accepted for older images. The build does not, however, wait for or compare a reply to `2zlp` in the traced path, so the "the ECU answers with `1zlp`" reading is an expectation of the format rather than a behaviour observed here.

**I.** A plausible wire sequence is: open port → purge → send `2zlp` → read 4-byte echo → (echo must be `1zlp`/`2zlp`) → send request frames. The echo check at `0x43f623` is the strongest evidence for this ordering, but the *reader* side of the handshake (where the echoed 4 bytes are consumed) was not located; it may share `0x43f5e4`'s comparison code.

**O (dispatch path, and why it does not resolve).** The validator is installed in a device-object table (`0x475520`, slot `0x475524`) registered by `0x43f65f` via `0x4402bd(table, 4)`, which copies the table pointer and count into globals `0x4747d0`/`0x4747cc`. Invocation goes through a generic dispatcher `0x4402ef(table, index, a, b, c, d)`, whose only caller is the wrapper `0x44031d`; that wrapper is itself called from exactly two places, both passing *different* tables (`0x467720` at `0x42c9a5`, `0x460ea0` at `0x4327d8`). No static path from `0x43f5e4` to a caller therefore exists in the disassembly — the reader is reached indirectly through the registry, and the registry lookup is not reversible without a live trace.

## 6. Read path — end-to-end sequence

This is the part that is fully recoverable and should be reproduced first; a minimal, untested reference sketch of the frame struct and this transaction lives in `proto.py` (its header states the limits).

1. **Connect** (`0x43d4a0`): open `\\.\COMn`, `SetupComm`, `GetCommState`/`SetCommState` (1200 baud in the generic bring-up; the type-5 driver passes 10400), `SetCommTimeouts(100 ms)`; the connect routine sets the connection-state flag `[0x4742dc] = 1`.
2. **Purge** (`0x403e43` → `0x40d0db`): call the purge thunk (`0x4754bc`), then loop the receive thunk (`0x4754c0`) until the pending-byte count is zero (see the thunk caveat in §2.2).
3. **Build** the frame in `[0x474384]`: `+0x08 = len`, `+0x0c = 0x21`, `+0x0d = DID`.
4. **Transmit** `len` bytes of payload (`21 <DID>`) through the write helper (`0x43d67b` → `WriteFile`).
5. **Receive** the response. In the DID-read path the read happens inside the same helper chain (`0x40d0db` → `0x4754c4`); `0x43d467` is the standalone `ReadFile` wrapper used by the raw-dump routines (e.g. `0x4039a4`, `0x4055xx`).
6. **Extract** the 16-bit big-endian value at `+0x1d`/`+0x1e`; store it in the caller's out-parameter (`[ebp+0x10]`).
7. **Format** the value for display (`0x45ab90` numeric formatting; the call site at `0x403963` passes the 16-bit value).

**Observed read call sites and their semantics**

| DID | Call site | Consumer / meaning | Grade |
|---|---|---|---|
| `0x97` | `0x403901` | Variant/calibration identifier; value formatted into a string | O/I |
| `0x82` | `0x40f04b` | Version/presence query; polled | O/I |
| `0x36` | `0x40f100` | Supplier ID (KWP2000 identification DID) | O/I |
| `0x37` | `0x40f207` | Serial number | O/I |
| `0x33` | `0x42a5b9` | Hardware part number | O/I |
| `0x34` | `0x42a6b5` | Software part number | O/I |

The six identification reads are issued in sequence at startup and are the natural place where a reimplementation should gate "is this the ECU I support" before offering tuning operations.

**O (scaling formulas).** Two of the readers apply an identical affine calibration rather than returning the raw value:

* `0x42a5b9` (DID `0x33`) and `0x42a6b5` (DID `0x34`) both compute `(raw − 0x28) × 0xC8 ÷ 0x96` and store the result at `[0x474384]+0x2c` — i.e. `(raw − 40) × 200 / 150`, a 4:3 ratio with a −40 offset. The byte code is `add ebx,0xffffffd8; imul ebx,ebx,0xc8; mov ecx,0x96; idiv ecx`.
* `0x40f100` (DID `0x36`) instead converts to float (`fild`; `fmul QWORD PTR ds:0x460e48`; `fistp`) and then multiplies by `0xC8` (200). The divisor constant is not visible as a literal; it lives in the float operand at `0x460e48`.

Both formulas are *display* conversions applied after the raw read; they do not change the bytes on the wire, so a reimplementation must reproduce them only if it wants the same numeric presentation. Their identical form for `0x33` and `0x34` suggests the two DIDs report the same quantity on two channels; the mapping to a physical unit is **U**.

**O (rejection rules differ per reader).** `0x36` and `0x58` reject `0xFFFF` and values `<= -1`; `0x82` stores whatever it receives. A generic parser that hard-rejects `0xFFFF` globally would diverge from `0x82`'s behaviour.

### 5.4 The `0x1a 80` exchange — the `0x3d` comparison is not a poll

**O.** `0x40c213` builds `1a 80`, transmits it through `0x403e43` (length 2), then does `mov ebx,eax; cmp ebx,0x3d; jle 0x40c6f9`. `0x40c6f9` is the routine's epilogue (frees two allocations, restores the stack, `ret 0x4`), so the branch is a *return*, not a retry.

**O.** `0x403e43`'s epilogue can only produce three values: `0xffffffff` (skipped because the frame-length sentinel is `0xfffffffd` or the connection state is not `1`, `0x403f1d`), `0` (failure, `0x403ee7`), or `1` (success, `0x403eeb`/`0x403f10`). None exceeds `0x3d`.

**D.** Therefore `cmp ebx,0x3d; jle` is *always taken* on this path: the `1a 80` exchange is followed unconditionally by the epilogue, and the `21 33` / `21 34` identification reads that follow `0x40c2be` are **not reachable** from `0x40c213`. The `0x3d` constant carries no protocol meaning here; it is most likely a leftover comparison from a code path that was compiled out or a template whose other branch was removed.

**U.** Whether the identification reads are issued elsewhere (e.g. from a different caller of `0x40c2be`'s block) is not established. A reimplementation should not encode "poll until > 61"; it should treat `1a 80` as a fire-and-return command.

## 7. Write path

### 7.1 What is observed

**O.** The write-side code is *board-driver specific*. Two drivers install the same control sequence:

* device type 4 → `0x474318 = 0x405149` (`0x43a9dd`);
* a second step-driver routine at `0x4253xx` (same counter/step structure, `cmp ebx,0x5` at `0x425414`) writes the identical `0x0F`/`0xAA`/`0xCC` sequence.

Both contain three single-byte writes issued through the same write helper:

| Sequence | Instruction | Payload | Pacing |
|---|---|---|---|
| 1 | `0x40526a` / `0x425445` | `0x0F` | preceded by `Sleep(0x22b)` = 555 ms |
| 2 | `0x405307` / `0x4254e2` | `0xAA` | preceded by `Sleep` derived from elapsed time |
| 3 | `0x4053a4` / `0x42557f` | `0xCC` | preceded by `Sleep` |

Each is written as one byte (`push 0x1; lea eax,[esp+4]; …; call 0x43d67b`), i.e. `WriteFile(handle, &byte, 1, …)`.

**O.** After the control sequence the driver reads back **350 bytes** (`0x15e`) one byte at a time, formatting each as a two-digit hex value (`0x4601a4` format string) — a verification/diagnostic dump (`0x4055c3` … `0x4056xx`, `0x4056b7` loop).

**O.** A separate routine (`0x40a149` … `0x40a2a0`) performs the same `0x0F`/`0xAA`/`0xCC` sequence but *reads one byte and prints it* on four preceding iterations (`0x40a123` … `0x40a1a4`), i.e. it exercises the same control channel while sampling status.

**O (byte-level exchange).** A different driver routine (`0x41a4fc`, installed for device type 5) contains a byte-at-a-time exchange loop (`0x41a737`–`0x41a80e`):

1. `0x41a737` calls `0x417352` (a small allocate/read helper) and takes the returned byte.
2. If the byte equals `0x55`, the loop re-polls (`0x41a754`, `0x41a775`) and `Sleep(30)` (`0x41a792`) — i.e. `0x55` acts as a continuation/sync byte.
3. Otherwise it `Sleep(30)`, writes **one byte equal to the bitwise complement** of the received byte (`not ebx` at `0x41a7b1`, written through `0x43d67b` with length 1), reads one byte back (`0x43d467`), polls, and `Sleep(100)` (`0x41a804`).

**O (receive sizes).** After each step the tool reads a hard-coded number of bytes: 0x81 (129) after the `0x81` command, 0x3e (62) after `0x3e`, 0x20 (32) after `0x20`, 0x82 (130) after `0x82`. The read size numerically equals the command byte in every case.

**I.** That equality is more likely a coincidence of per-step constants than a length-prefixed protocol (the values are 129/62/32/130, not small framing lengths), but it should not be dismissed without a capture: if the ECU really echoes a length, a reimplementation could use it to size reads dynamically.

**I.** A complement reply plus `0x55` as a keep-alive marker is consistent with a byte-oriented handshake/ack exchange rather than payload transfer; the firmware payload path (if this routine has one) is more likely the block writer at `0x40ac35`. The two mechanisms have not been observed in the same session, so their relationship is unresolved.

**O (the loop's working set is far too small for flash).** The read helper `0x417352` is called with a length of `0x12c` (300 bytes) before the loop and `0x1e` (30 bytes) inside it. A 300-byte working set is three orders of magnitude below the 311,296-byte (0x4C000) flash image used by the 5AM reference and matches the scale of a learned-data/EEPROM region (the 5AM EEPROM holds TPS zero, CO trim, fault memory and immobilizer data). This is consistent with, though not proof of, a byte-wise stored-data write-verify routine rather than a flash transfer.

### 7.2 Firmware image handling

**O.** The write driver opens the selected image file (`CreateFileW` via `0x44b539` with access `0x10002`), queries a size value (`0x43c87e`), allocates a buffer (`0x448b97`) and stores the buffer pointer at `0x474264` (`0x405258`). The image is then processed in blocks; the block counter is kept in `[0x474384]+0x18` (incremented at `0x40c2be`) and a derived value at `[0x474384]+0x2c`.

**O (transform).** Before transmission, a byte-wise transform loop (`0x40aa3d`–`0x40ab5d`) copies source bytes from `[esp+0x30]` (the image buffer) into a destination buffer at `[esp+0x34]+0x80`, accumulating a byte in `[esp+0x14]` (`add ebx,eax` at `0x40ab59`). The loop runs `dec`-style from `[esp+0x34]` down to `[esp+0x10]`.

**O (transmit).** The transformed block is written with a single call: `push [esp+0x34]+4` (destination buffer + 4), `push [esp+0xc]` (byte count), `call 0x43d67b` (`0x40ac35`). A second variant writes `count+2` bytes (`0x40ae4e`), and single-byte writes of 0x0F/0xAA/0xCC bracket the transfer.

**D.** The `dest+4` offset means the block written is not the raw image: four bytes precede the payload inside the destination buffer, i.e. a per-block header of 4 bytes (length/address/sequence) is prepended by the caller. The exact header fields are **U** — the writes that populate `dest[0..3]` were not located in the traced path. §16.1 reconstructs a three-byte prefix (`[0x00]` or `[len]`, `0x10`, service) and would leave the fourth byte unexplained; that reconstruction is not adopted here.

**O (pacing gate).** Immediately after the write, `0x40ac3a`–`0x40ac45` compares the returned value against `dest+4` and only proceeds to the pacing sleep (`500 × (dest+4)` ms) and the read-back when it matches. Since the wrapper returns a port handle, the comparison cannot succeed; the pacing/read-back block at `0x40ac4b`–`0x40ac98` is therefore effectively unreachable in this path. Either the comparison is a latent defect in this build, or the wrapper's return was intended to differ from the value observed here — **U**, and worth resolving before a reimplementation copies the pacing logic.

**O (two header sizes).** A second variant at `0x40ae4e` writes from `dest+2` instead of `dest+4`, so at least two block formats exist: a 4-byte-prefixed one and a 2-byte-prefixed one. Which driver uses which variant is not established.

### 7.3 File container format

**O.** Images are validated by magic only: the first four bytes must be `"1zlp"` or `"2zlp"` (`0x43f623`/`0x43f62c`). Nothing else about the container (header fields, block table, trailer) is decoded by the code paths traced so far.

**U.** Whether the container carries a block table, an address map, a CRC or a signature is not established. The validator `0x43f5e4` reads exactly four bytes and compares them against the two magics; no offset, length or table is parsed anywhere in the traced path. The container is therefore consistent with a flat image behind a four-byte magic, with the per-block prefix generated by the writer (`dest+4`, §7.2) rather than stored in the file. The observed `0x0F`/`0xAA`/`0xCC` sequence and the `dest+4` header are consistent with a proprietary "chunked write" container, but any claim of structure beyond the first four bytes would be speculation.

### 7.4 The write service byte

**O.** No `[0x474384]+0x0c = 0x36` (or any other write-memory service) write exists in the disassembly. The byte values written at `+0xc` are `0x21`, `0x30`, `0x1a`, `0x14`, `0x31`, `0x3e`, `0x18`, `0x81`, `0x82`, `0x83`, `0x33`, `0x10`, `0x20`.

**D.** The write path therefore does not build its frames through the shared `[0x474384]` builder; it either (a) uses a driver-local frame buffer, or (b) sends raw payload bytes with no service selector, relying on the `0x0F`/`0xAA`/`0xCC` control bytes for framing.

**I.** Option (b) is attractive because `0x0F`, `0xAA` and `0xCC` are all non-ASCII and none appears elsewhere in the binary as a data value; they would then be *framing markers* (begin/commit/end) rather than service codes. This is consistent with the observed single-byte writes bracketing a 350-byte read-back.

**U.** The definitive test is a logic-analyzer capture of a flash operation; static analysis alone cannot distinguish (a) from (b).

## 8. Security access

**O.** No `0x27` service byte is ever written to `[0x474384]+0xc` or `+0xd`. The many `push 0x27` sites (`0x40dc7a`, `0x40dcdc`, `0x40e0ca`, `0x40e171`, `0x40ef35`, `0x40ef9a`, `0x4109df`, `0x410c99`, `0x416832`, `0x41695d`, `0x416a3e`, `0x41a383`, `0x41a3b1`, `0x41a3e5`, `0x41dc15`, `0x41dca3`, `0x41dd31`, `0x41dd6f`, `0x41fe66`, `0x41fec8`) are 39-byte buffer sizes, not service IDs.

**D.** Whatever access protection exists is either absent for this firmware family or performed by a driver-local routine that never touches the shared struct.

**U.** A seed/key exchange is not evidenced. If the target ECU requires one, the reimplementation must add it per ECU; the tool's behaviour cannot be inferred from these binaries.

## 9. Integrity / checksum

**O.** Two candidate mechanisms are visible, and neither is confirmed:

1. A byte accumulator in the block transform (`0x40ab59`: `add ebx,eax`, result truncated to a byte and stored in `[esp+0x14]`), i.e. an additive byte sum.
2. A computed 32-bit value at `[0x474384]+0x2c` produced by `imul`+`idiv` (`0x405ae1`: `value × 200 ÷ 1000`, i.e. `value / 5`), i.e. a *scaling*, not a checksum.

**D.** Mechanism 2 is a unit conversion (a ×200/1000 ratio, the same family of display-scaling conversions used elsewhere), so `[0x474384]+0x2c` is **not** a checksum field. Mechanism 1 is consistent with a simple additive checksum but is not tied to any comparison instruction in the traced paths.

**U.** No CRC table (256-entry), no polynomial constant and no `0x07`-style CRC byte was identified. The accumulator is written immediately after the payload in the same buffer, so whether it falls inside the transmitted region depends on the block's declared length, which is not fully resolved (§7.2). A checksum embedded in the 4-byte prefix would likewise explain the `dest+4` offset; both remain untested. The external 5AM reference uses a 16-bit additive image checksum over a fixed region (`image[0x4000 : 0x4FFFE]`), which is a different mechanism from the byte-wide accumulator here; its absence from V0.61 is a real difference, not an analysis gap (§14).

## 10. Timing behaviour (reimplementation-relevant)

| Constant | Value | Where | Grade |
|---|---:|---|---|
| Timer resolution | 1 ms (`timeBeginPeriod`) | WINMM import | O |
| One-time init guard | `[0x475378]` set on first sleep, then tail-jump to `0x472b50` | `0x448c38` | O |
| Read timeout | 100 ms interval | `SetCommTimeouts`, `0x43d639` | O |
| Purge retry sleep | 10 ms | `0x40d18c`, `0x403ef4` |
| Toggle pulse | 200 ms / 1400 ms | `0x4176xx`, `0x41a6xx` around `(3,1)`/`(3,0)` | O |
| Handshake sleep after magic | 28 ms | `0x43f5ba` | O |
| Pre-command sleep | 555 ms (`0x22b`) | `0x40521b` | O |
| `0x3d` comparison | always taken (`0x403e43` returns only `0`, `1`, `0xffffffff`) | `0x40c213` → `0x40c6f9` | O/D |
| Read-back dump | 350 bytes | `0x4055ed` (`0x15e`) | O |
| Data-available flag | `0x474258`, cleared before each transaction | `0x403e43` | O |

The 555 ms and 28 ms sleeps are *protocol pacing*, not UI latency; a reimplementation that omits them risks the ECU timing out mid-transaction.

**O (sleep plumbing).** Every delay in the tool goes through one wrapper at `0x448c38(ms)`: on the *first* call it sets `[0x475378] = 1` (a one-time guard) and then tail-jumps (`jmp DWORD PTR ds:0x472b50`) to the actual sleep routine; later calls skip the guard and jump straight through. The guard is therefore a one-time initialisation step (the WINMM `timeBeginPeriod` import is the natural candidate), not a per-sleep branch. A reimplementation must keep the two behaviours distinct: an unconditional `Sleep(ms)` reproduces the pacing but loses the one-time timer-resolution raise.

## 11. `GuzziCanDiag_V0.02.exe` — what differs

| Aspect | V0.61 (serial) | V0.02 (CAN) | Grade |
|---|---|---|---|
| Transport imports | Full KERNEL32 serial set (`0x472b60`–`0x472b80`) | Named references in `.rdata` to `SetupComm`, `ClearCommError`, `GetCommState`, `SetCommState`, `SetCommTimeouts`, `CreatePipe`, `CreateProcessW`, `TerminateProcess`; `EscapeCommFunction` absent | O (presence) / U (binding and use) |
| Frame struct | `0x474384` | `0x467e90` (same 28-byte shape: `+0xc` service, `+0xd` DID, `+0xe` third byte, `+0x1d`/`+0x1e` value) | O/D |
| Container magic | `1zlp` / `2zlp`, embedded as immediates (`0x43f580` transmits `2zlp`; `0x43f5e4` validates) | Same four-byte magics embedded in `.text` (`1zlp` at file offset `0x2f26`, `2zlp` at `0x2f2f`) | O — shared, not transport-specific |
| Services observed | `0x21`, `0x30`, `0x1a`, `0x31`, `0x3e`, `0x14`, `0x18` | `0x22`, `0x31`, `0x30` (two `0x22` builders: `can:0x46eab8` → `22 10 36`; `can:0x4814ac` → `22 36`) | O |
| Example control frame | — | `31 01 02 21` (`0x47e189`–`0x47e19b`): service `0x31`, DID `0x01`, args `0x02`, `0x21` | O |
| Transport | K-line on `\\.\COMn` | Unresolved: no `ws2_32`, `setupapi` or vendor DLL imports; a delay-import descriptor at `0x4e008` is the fastest lead | O/U |

**O (correction to the import picture).** The CAN build's static import table uses ordinals only, which made the serial layer look absent. Its `.rdata` nonetheless contains a KERNEL32 name table (`Library`, `GetACP`, `GetCPInfo`, `GetCommState`, `GetCommandLineA/W`, … `SetCommState`, `SetCommTimeouts`, `SetupComm`, `CreatePipe`, `CreateProcessW`) — the shape of a delay-import name table. `EscapeCommFunction` is genuinely absent: a byte search for `EscapeCommFunction` returns no hits, unlike the five other serial names. The import picture is therefore closer to V0.61's than the earlier ordinal-only reading suggested; what remains unknown is whether these delay-imported functions are actually called (no thunk-level xrefs are resolved yet) or merely present in the descriptor.

**I.** `31 01 02 21` is a natural carrier for a throttle/actuator control (InputOutputControlByLocalIdentifier with a DID and two argument bytes); the CAN build's use of service `0x22` where V0.61 uses `0x21` suggests a *different service numbering* on the CAN variant, so service codes must not be assumed portable between the two executables.

## 12. Gap register (ranked)

Each item below is completed synthetically in §16; the register stays open in the evidential sense, because a reconstruction is not evidence. The ranking is by how much of the wire contract would change if the item resolved unfavourably.

1. **Write transaction framing** (highest). Determine whether the write path emits service-tagged frames or raw payloads, and what the 4-byte block header contains. Requires either a dynamic capture or a deeper trace of `0x40aa3d`–`0x40ac35` (the destination-buffer prologue). A separate byte-level exchange loop (`0x41a737`–`0x41a80e`) adds a second candidate mechanism whose relationship to the block writer is unknown. The external 5AM capture's `34`/`36`/`37` + 254-byte encrypted-chunk sequence is **not** present in V0.61 (§14), so it cannot be transplanted; the byte-wise `not byte` loop remains the only write mechanism observed.
2. **Response envelope**. Decode the leading bytes of a response (echo, length, service echo) so that a reimplementation can validate framing instead of assuming fixed offsets. A byte-level sweep finds no read of `frame+0x10` … `frame+0x1c` in any DID reader — only the 16-bit tail at `+0x1d`/`+0x1e` is consumed — so the leading bytes are neither parsed nor checked; a reimplementation must either capture them raw or accept that the tool itself does not validate them.
3. **Handshake reader**. The connect helper `0x43f574` writes `2zlp` and waits 28 ms without reading; the only 4-byte magic comparison nearby (`0x43f5e4`) reads a *file*, not a serial port. Either the echo is never consumed on this path, or the reader sits outside the traced call graph.
4. **Integrity**. Decide whether an additive checksum is appended per block (candidate: the accumulator at `[esp+0x14]`). The 5AM reference confirms that additive checksums exist in this family but uses a 16-bit sum over a fixed image region transmitted once in the program routine — a different scope and width from the byte-wide accumulator here (§14).
5. **Security access**. Confirm absence (or locate a driver-local implementation) before offering write operations to a new ECU.
6. **CAN transport**. Resolve the delay-import mechanism and the driver-object construction in `GuzziCanDiag`. The descriptor at `0x4e008` is a zero stub (`grAttrs = 0xc0`, all other fields zero), so it does not name the transport DLL; the real descriptor (or a runtime-constructed one) is still to be located.
7. **DID catalogue completeness**. The sequential DID block `0x62`–`0x7e` (37 identifiers, three references each) strongly suggests a live-data table; mapping each DID to a physical quantity is not derivable from the binary alone.
8. **ECU family identification**. The `31 23` routine selector and the DID map (`0x82`/`0x97` outside the IAW 5AM live range; `0x33`/`0x34` as part numbers rather than coolant/throttle) point away from IAW 5AM, and `31 23` is associated with the same external reference with the 7SM family. The target family is not identified; the 5AM capture (§14) is a protocol-family reference, not a match, and must not be used to relabel the DIDs.

## 13. Feature → protocol mapping (for the GuzziOnBoard backlog)

| Feature | Protocol surface | Status |
|---|---|---|
| ECU identification | `1a 80` (fire-and-return) plus six `21 <DID>` reads: `0x97`, `0x82`, `0x36`, `0x37`, `0x33`, `0x34` | **Specified** (§5.1, §6); `1a 80` confirmed against 5AM §8 (§14) |
| Live-data reads | `21 <DID>` with the DID block `0x62`–`0x7e`; values read as 16-bit BE at `+0x1d`/`+0x1e` | **Specified** (§6), DID semantics **U** |
| Firmware/map read-back (backup) | Same `21 <DID>` read primitive; larger payloads must use the driver-local path | **Partial** — chunk size **U** |
| Firmware/map write (flash) | `0x0F`/`0xAA`/`0xCC` control sequence + block writes of `count` bytes from `dest+4` + 350-byte read-back | **Partial** — service byte and block header **U** (§7) |
| Throttle/TPS relearn | `31 <DID> <arg1> <arg2>` control frame (observed in the CAN build as `31 01 02 21`); V0.61's `0x31` builders pass a single byte | **Candidate** — mapping **I**, not confirmed in V0.61 |
| DTC read / clear | `18` (read by status) and `14` (clear); the 5AM reference maps `18 00 FF 00` and `14 FF 00` onto the same services | **Specified at service level** (§5.1); payload layout **U** |
| Autolearning reset | No dedicated service identified; the routine-control services `0x30`/`0x31` are the only plausible carriers | **U** |
| ECU-specific service set | Service bytes observed: `0x21`, `0x30`, `0x1a`, `0x14`, `0x31`, `0x3e`, `0x18`, `0x33`, `0x10`, `0x20`, `0x81`, `0x82`, `0x83` | **Catalogue** (§5.1); semantics of `0x81/0x82/0x83` **U** |


---

## 14. External cross-reference — the IAW 5AM static capture

**Why this section exists.** The task's secondary question was whether an independently captured 5AM session could close the write-path gaps left by static analysis. Two public repositories were located and read in full:

- **`Vasiy/onboard-logger`**, `docs/PROTOCOL.md` — a frame-by-frame reference for a Magneti Marelli **IAW 5AM (HW610)** on a Moto Guzzi, stated to be "established by observation and verified against a live capture"; `app/kline/kwp2000.py` implements the service layer, `app/kline/fw_codec.py` the seed/key algorithm, upload encoder and image checksum.
- **`ahardkore/GuzziOnBoard`**, `docs/PRIOR_ART.md` §1 and `guzzionboard/catalog/ecus/5am.json` — a transcription of `denandz/5am_util` `main.c` (BSD-3), which supplies the complete flash sequence, `calc_key()`, the 8-byte upload magic and the per-byte transform.

Neither repository is part of `disasm61.txt`; nothing below is evidence *about* GuzziDiag. The comparison is therefore graded **X** (documented in the external source) against the **O/D** grades above, and disagreements are treated as findings rather than errors.

| Aspect | GuzziDiag V0.61 (O/D) | IAW 5AM reference (X) | Verdict |
|---|---|---|---|
| Link layer | `CreateFileW` on `\\\\.\\COMn`, `ReadFile`/`WriteFile`; payload written contiguously; the two-byte path accumulates `0x10 + SID + Σ payload` over the transmitted bytes (§7.2) | Single-wire K-Line, 10400 baud, 8N1, half-duplex; addressed frame `[0x80\|len][0x10][0xF1][DATA…][CS]`, `CS = Σ preceding bytes & 0xFF`; short frame `[len][DATA…][CS]` | Same protocol family; the checksum scopes differ — GuzziDiag's accumulator covers the address byte, service and payload only, while the 5AM reference sums every preceding byte |
| Session bring-up | `81 F1`; `83 03 00 FF 00 FF 00`; `10 81 F1`; `3E F1`; `20 F1`; `82 F1` (`0x41a8fa`–`0x41ac2c`) | `81`; `83 03 00 FF 00 FF 00`; `10 81`; `3E`; `20`; `82` | **Near-identical**, including the five timing parameters byte-for-byte. GuzziDiag appends `0xF1` to every command; in an addressed frame `0xF1` is the tester address, so this is consistent with a short-frame variant that carries the address as the first data byte (I, not proven) |
| Live-data read | `21 <DID>`; 16-bit big-endian extracted at `+0x1d`/`+0x1e` | `21 <rli>` → `61 <rli> <value…>`, value big-endian, 1–3 bytes | Same service; the response layout is consistent with the fixed-offset extraction (see below) |
| Identification | `1a 80` (`0x40c213`), fire-and-return | `1A 80` ReadEcuIdentification, `61 80 <fields>` | Match |
| Actuator control | `30 10 07`/`30 10 00` (`0x403e04`), `30 11 07`/`00` (`0x403f2c`) | `30 <lid> 07` activate / `30 <lid> 00` deactivate; 0x10 = canister purge valve, 0x11 = injector cyl 4 | Match at service level; the actuator IDs also coincide with the 5AM test map |
| Routine control | `31 23` (`0x40418a`) | 5AM TPS reset is `31 21`; the same reference lists `31 23` as the **IAW 7SM** routine selector | **Conflict** — `31 23` points away from 5AM |
| DTC | `18` and `14` service bytes present | `18 00 FF 00` read DTC by status, `14 FF 00` clear | Match at service level |
| Security access | No `0x27` service byte anywhere; `push 0x27` sites are 39-byte sizes | `27 01` seed → `27 02` key; key = `bswap16(X+1)/161` ∥ `bswap16(X) mod 200` ∥ `0x6927` | **Not present** in V0.61's traced driver; the 5AM sequence cannot be assumed absent from the ECU, only from this code path |
| Flash / download | No `0x34`, `0x36` or `0x37` service byte; `0x36` appears only as a DID payload | `34` RequestDownload (`0x4000`, `0x33`, `0x4C000`), `36` TransferData in 254-byte chunks, `37` exit, `31 02`/`33 02` erase, `31 01` program | **Different shape**; the 5AM sequence cannot be transplanted onto V0.61's byte-wise loop, whose 300-byte working set is far below the 311,296-byte flash image (§7.1) |
| Image checksum | Additive accumulator in the block transform (`[esp+0x14]`, byte-wide); `[0x474384]+0x2c` is a scaling | `checksum16 = Σ image[0x4000 : 0x4000+0x4BFFE] mod 2^16`, sent as the last two bytes of the program-routine argument | **Different mechanisms**; GuzziDiag's accumulator is a frame checksum, not the image checksum (§9). The frame checksum itself is `0x10 + SID + Σ payload`, a partial sum rather than the full-frame sum of the 5AM reference |
| Upload encoding | None observed; `1zlp`/`2zlp` container magic | 8-byte magic `C2 07 16 33 6F EB B0 1D` + per-byte add/rotate/invert over an 8-byte period | **Different**; the `1zlp` container is not the 5AM upload blob |
| Container | `1zlp`/`2zlp` magic, nothing else decoded | Full-device 0x50000-byte image; no documented container magic | **Different**; `1zlp` is GuzziDiag's own stored-data format |
| DID set | `0x33`, `0x34`, `0x36`, `0x37`, `0x58`, `0x82`, `0x97` | Live identifiers `0x30`–`0x7F`; `0x33` = coolant temp, `0x34` = throttle angle, `0x36` = constant zero | **Not the same map**; `0x82`/`0x97` lie outside the 5AM range, and `0x33`/`0x34` carry different meanings |

### 14.1 What the comparison confirms

**Service numbering.** The KWP2000 reading that `SPEC.md` §5.1 previously marked only *I* is now cross-validated for `0x21` (ReadDataByLocalIdentifier), `0x30` (IOControlByLocalId), `0x31` (StartRoutineByLocalId), `0x33` (RequestRoutineResultsByLocalId), `0x3e` (TesterPresent), `0x20` (StopDiagnosticSession), `0x81` (StartCommunication), `0x82` (StopCommunication), `0x83` (AccessTimingParameter), `0x1a` (ReadEcuIdentification), `0x10` (StartDiagnosticSession), `0x18` (ReadDTCByStatus) and `0x14` (ClearDiagnosticInformation). The *values* are unchanged; only their names become justified.

**Response layout.** The 5AM short frame `[len][DATA…][CS]` explains why a fixed offset suffices. A four-byte response `61 <id> <hi> <lo>` preceded by a length byte places the value at offsets `+0x1d`/`+0x1e` if the read buffer begins at `frame+0x1a`; the tool's extraction is then simply "the two bytes after the echoed identifier". This does not prove the offset, but it removes the need for a fixed 0x20-byte envelope (§5.2's *D* claim should be read as "a stable offset", not "a fixed-size envelope").

**Checksum scope.** The 5AM reference separates two things GuzziDiag's binary conflates: a *frame* checksum (sum of bytes on the wire) and an *image* checksum (sum over a fixed region, transmitted once in the program routine). GuzziDiag's `[esp+0x14]` accumulator is the first kind; `[0x474384]+0x2c` is neither. The absence of a 16-bit image checksum in V0.61 is therefore a genuine difference, not a gap in the analysis.

### 14.2 What the comparison rules out

**The 5AM flash sequence is not V0.61's write path.** The 5AM path is `34` (RequestDownload) → `36` (254-byte TransferData chunks) → `37` (exit) → `31 01` (program, with checksum16) → `33 01` (execute), preceded by `27 01/02` security access and `3B 98 20`/`3B 99 20` writer/date records. V0.61 contains no `0x27`, `0x34`, `0x36`-as-service or `0x37` byte, and no `0x3B`. Its type-5 driver instead performs a byte-at-a-time `not byte` write with a read-back poll and a `0x55` continuation marker. That is not TransferData; it is more consistent with a byte-wise EEPROM or parameter write (5AM's EEPROM holds learned values, TPS zero, CO trim and fault memory), but the disassembly does not prove it (**I**).

**The `1zlp` container is not the 5AM upload blob.** The 5AM blob begins with `C2 07 16 33 6F EB B0 1D`; GuzziDiag's container begins with `1zlp` or `2zlp`. The two formats share no magic, and GuzziDiag's `2zlp` is *written to the ECU* as a handshake (`0x43f580`), not merely used as a file header — a step with no counterpart in the 5AM sequence.

**The DID map is not 5AM's.** `0x82` and `0x97` are outside 5AM's `0x30`–`0x7F` live range, and `0x33`/`0x34` are part numbers in GuzziDiag but coolant temperature and throttle angle in the 5AM reference. The overlap in `0x36`/`0x37`/`0x58` is suggestive but not probative; `0x36` in particular is a constant-zero identifier in the 5AM map, which is consistent with GuzziDiag's `0x36` reader but does not identify it.

### 14.3 The family question

The `31 23` routine selector is the sharpest discriminator. The 5AM reference assigns `31 21` to the 5AM TPS reset and `31 23` to the **7SM** family; GuzziDiag builds `31 23`. Combined with the DID-map conflict, this suggests V0.61's type-5 driver targets a **7SM-like Marelli ECU**, not an IAW 5AM, and that the 5AM capture is a *protocol-family* reference rather than a direct specification of the target. That is an inference from two independent external/internal correspondences, not a proven identification; it belongs in the gap register (item 8) and should not be used to relabel the DIDs.

### 14.4 Rate plan

The type-5 driver opens at `0x28A0` = **10400 baud**, matching the 5AM initial rate, and the generic bring-up uses 1200 baud (`0x4b0`). The block-5 setup later reopens the port at `0x1E84` = **7812 baud**, which appears in neither the 5AM rate table (10400 / 64200 read / 38400 write) nor the generic 1200-baud path. This is a genuine unresolved discrepancy: either the driver selects a rate the 5AM reference does not document, or `0x1E84` is a divisor-table index rather than a baud value (the `0x43d4a0` prologue compares the argument against a float and selects a table entry, so the interpretation is not settled). It is recorded as **U** rather than asserted either way.

## 15. Evidence index

| Claim | Evidence (V0.61 unless marked) |
|---|---|
| Serial IAT | `0x472b60`–`0x472b80` (see `REPORT.md` §1) |
| Open/configure | `0x43d4a0` (`CreateFileW` `43d505`, `SetupComm` `43d533`, `GetCommState` `43d540`, `SetCommState` `43d611`, `SetCommTimeouts` `43d639`) |
| Read primitive | `0x43d467` (`ReadFile` `43d48c`) |
| Write primitive | `0x43d67b` (`WriteFile` `43d6a0`) |
| Purge | `0x403e43` (`403e72`), `0x40d0db` (`40d10a`, `40d12b`, `40d13f`) |
| Frame struct | `0x474384`; length at `+0x00` (`40d11b`); payload at `+0xc`/`+0xd` (`403910`, `403916`) |
| DID read | `0x403901` (`403907`–`403916`), value extraction `403930`–`403944` |
| `1a 80` exchange | `0x40c213`; the `0x3d` comparison is always taken (`0x40c2b8`) |
| Handshake magic | transmit in `0x43f574` (`43f5a5`, `43f5b4`; `0x43f580` is an interior address); validate file magic in `0x43f5e4` (`43f623`, `43f62c`) |
| Control bytes | `0x40526a`, `0x405307`, `0x4053a4`; `0x425445`, `0x4254e2`, `0x42557f` |
| Read-back dump | `0x4055c3`–`0x4056b7` (350 bytes) |
| Block transform | `0x40aa3d`–`0x40ab5d`; transmit `0x40ac35`, `0x40ae4e` |
| Driver table | `0x43f65f`, `0x43fd79`; device-type dispatch `0x43a9c2` (`0x405149` for type 4) |
| CAN frame struct | `can:0x467e90`; `can:0x4814ac`; `can:0x47e189`–`0x47e19b` |
| CAN delay import | `can:0x4e008` — zero stub (`grAttrs=0xc0`, remaining fields zero); name table in `.rdata` names serial functions |

## 16. Synthetic reconstruction of the open items (grade S)

This section completes the items in the §12 gap register by reconstruction rather than by new evidence. Nothing here upgrades an existing O/D/I/U claim, and nothing here should be read as observed behaviour: each paragraph states the reconstruction, the structural facts it rests on, its confidence, and the observation that would falsify it. Grade **S** marks synthetic reconstruction — plausible, testable, and unverified. Items that the static evidence positively contradicts are marked as not reconstructable rather than filled in.

| Gap | Reconstruction | Confidence | Falsified by |
|---|---|---|---|
| 1. Write framing | Prefix `[len][0x10][SID]` or `[0x00][0x10][SID]`, payload, trailing accumulator | Low–medium | A capture of `21 97` (both candidates are 5 bytes; only the leading byte differs) |
| 2. Response envelope | `[len][0x61][DID][hi][lo][CS]` | Medium | A capture showing no leading length byte |
| 3. Handshake reader | Not reconstructable — the reply is not read | — | Locating a `ReadFile` after `0x43f5b4` elsewhere |
| 4. Integrity | Accumulator is the trailing checksum and is transmitted | Low | A capture showing a byte after the payload that is not the sum |
| 5. Security access | No seed/key exchange exists in this driver | Medium (absence) | A `27` payload frame appearing in a capture |
| 6. CAN transport | Still a virtual COM port via a bridge process | Low | A named CAN DLL or a raw-socket path |
| 8. ECU family | Marelli 7SM-line, not IAW 5AM | Low–medium | A `0x33`/`0x34` part-number string naming the family |

### 16.1 Write framing (gap 1)

Two reconstructions fit every constraint the disassembly fixes: the transmit base is `dest+4`, the payload is assembled immediately after a short prefix, and the accumulator is written after the payload. A second variant transmits from `dest+2` (`0x40ae4e`), so at least two block formats exist (§7.2); the reconstruction below applies to the `dest+4` variant only.

- **S-1a:** `[0x00][0x10][SID][payload…][CS]` — a zero constant, the address byte, the service, the payload, the checksum.
- **S-1b:** `[len][0x10][SID][payload…][CS]` — the payload length in the same first slot.

The `0x10` member is shared with the 5AM addressed frame `[0x80|len][0x10][0xF1]`, where `0x10` is the ECU address; that is the only prefix member with independent support. The two candidates differ only in the first byte, and for a two-byte payload both produce a five-byte frame, so a capture of `21 97` separates them immediately: `00 10 21 97 CS` versus `02 10 21 97 CS`.

One weak hint favours S-1b: in the mode-2 path the first prefix byte appears to be written from the mode argument's own value (`2`), and the mode-2 callers use two-byte payloads, so the first byte would coincide with the length. Against that, the mode-0 path writes a constant `0` rather than a length, which suggests the two paths do not share a prefix shape. I therefore do not adopt either as a protocol fact.

### 16.2 Response envelope (gap 2)

**S-2: `[len][0x61][DID][hi][lo][CS]`, five bytes.** The DID readers extract a 16-bit big-endian value at `frame+0x1d`/`frame+0x1e`. If the read buffer begins at `frame+0x1a` — the offset §14.1's arithmetic assumes — then `buffer[3]` and `buffer[4]` are the value's high and low bytes, which requires exactly two bytes before them: a length and a service. A frame of `[0x61][DID][hi][lo][CS]` would place the value at `buffer[2]`/`buffer[3]` and does not fit the observed offsets; a frame of `[len][0x61][DID][hi][lo][CS]` fits exactly, and matches the 5AM short-frame shape `[len][DATA…][CS]`. The length byte's presence is therefore inferred from the offsets rather than observed.

### 16.3 Integrity (gap 4)

**S-3: the accumulator is the trailing checksum byte and is transmitted.** The count is incremented once more after the payload loop, and the accumulator is written immediately after the payload, which is the shape of a terminating checksum. The arithmetic does not close cleanly — the transmit base is `dest+4` while the mode-0 loop writes payload bytes from `dest+1` — so inclusion is plausible rather than proven; the alternative is that the accumulator is written for logging and excluded from the transmit.

Even under S-3 the checksum is not interchangeable with the 5AM `checksum16`: `0x10 + SID + Σ payload` is a partial sum that omits the format and source bytes, whereas `checksum16` sums every preceding byte. A reimplementation that ports the 5AM routine would produce a byte the ECU rejects.

### 16.4 Security access (gap 5)

**S-4: no seed/key exchange can be reconstructed, and none should be invented.** The only `0x27` sites in the binary are `push 0x27` immediates of 39 bytes (`0x40c2a2`, `0x40c2bb`), which are sizes, not service bytes; there is no two-byte payload frame with `0x27` as service. The absence is structural rather than incidental: a seed/key exchange requires at least two frames plus a response parser, and no such parser exists in the write path. If the target ECU gates writes, the first write step would fail and the driver has no negotiation or retry path — consistent with the routine's fire-and-return shape.

### 16.5 CAN transport (gap 6)

**S-5: the CAN build probably still opens a virtual COM port.** Its `.rdata` names `SetupComm`, `GetCommState`, `SetCommState`, `SetCommTimeouts`, `CreatePipe` and `CreateProcessW`; the pairing of `CreatePipe` with `CreateProcessW` is the shape of a bridge process rather than a raw CAN driver. On that reading the zero delay-import descriptor at `0x4e008` is an artefact of a stripped or ordinal-only import table, not evidence of an absent transport. Confidence is low: no `ws2_32`, `setupapi` or vendor DLL import was found, and the `0x22` service numbering (`22 10 36`) differs from V0.61's `0x21`, which would be a service-layer difference rather than a transport one.

### 16.6 ECU family (gap 8)

**S-6: a Marelli 7SM-line unit rather than IAW 5AM.** The `31 23` routine selector is the discriminator: the 5AM reference assigns `31 21` to the 5AM TPS reset and `31 23` to the 7SM family. The DID map agrees in direction — `0x33` and `0x34` return part numbers rather than coolant temperature and throttle angle, and `0x36` is a read-DID service rather than a live-data identifier. The reconstruction is falsifiable at low cost: `0x33` and `0x34` return part-number strings, so a read of either should name the ECU family and settle the question.

### 16.7 What would convert S into O

| Observation | Converts |
|---|---|
| One capture of `21 97` (five bytes) | S-1a/S-1b (leading byte), S-2 (length byte), S-3 (trailing byte) |
| One capture of any write step | S-3, and the §12 item-1 header question |
| A `27` frame in a capture | S-4 (absence claim) |
| A read of `0x33` or `0x34` | S-6 (ECU family) |
| A named CAN DLL in the import table | S-5 (transport) |

Gap 3 is not reconstructed. The static evidence now says the reply to `2zlp` is not read on the traced path (`0x43f574` writes, waits 28 ms, stores the handle); inventing a reader would be fabrication, and the honest statement is that the handshake is write-only in this build.
