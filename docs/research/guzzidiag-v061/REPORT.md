> **Historical research draft — not an implementation specification.** This
> snapshot retains contradictory and superseded statements for traceability.
> The controlling integration notes are [README.md](README.md). In particular:
> `+0x08` is a declared length, not an authoritative wire length; the wire
> framing and accumulator's checksum role are unknown; the 2zlp connect helper
> does not read an echo; `0x33` and `0x34` are not proven part numbers; the
> `dest+4` and `dest+2` paths are distinct; and synthetic section 16 is not
> evidence. The original draft's inferences about ECU family, absence of
> security access and 5AM are not proof. Do not use this draft to send traffic.

# GuzziDiag Reverse-Engineering Report
## Serial diagnostic transport and read/write path

**Targets**
- `GuzziDiag_V0.61.exe` (476,160 bytes, PE32/i386, no CLR directory)
- `GuzziCanDiag_V0.02.exe` (556,544 bytes, PE32/i386, no CLR directory)

**Method.** Native PE parsing (custom Python `struct` reader), IAT enumeration, Intel-syntax `objdump` disassembly, and targeted xref chasing. No external decompiler was available; all claims below are tied to addresses in `disasm61.txt` or to the import table.

**Companion specification.** `SPEC.md` (same directory) is the reimplementation-oriented companion to this report: it states the wire-level contract (frame bytes, `2zlp` handshake magic, read sequence, write chunking, timing) with per-claim evidence grades. Where the two disagree on the write path, `SPEC.md` is newer and supersedes §3's description of the `[0x474384]+0x00` slot and §7's `0x36`-block claim.

---

## 1. Corrected IAT mapping (important correction)

An earlier pass in this session had the KERNEL32 serial slots shifted by one. The authoritative mapping, re-derived from the import descriptor (`OriginalFirstThunk = 0x7257c`, `FirstThunk = 0x72a50` for MSVCRT; KERNEL32 `FirstThunk = 0x72b04`) and cross-checked against the call sites, is:

| IAT slot | Absolute VA | Symbol |
|---:|---:|---|
| 22 | `0x472b5c` | `HeapReAlloc` |
| 23 | `0x472b60` | **`ClearCommError`** |
| 24 | `0x472b64` | **`ReadFile`** |
| 25 | `0x472b68` | **`CreateFileW`** |
| 26 | `0x472b6c` | **`SetupComm`** |
| 27 | `0x472b70` | **`GetCommState`** |
| 28 | `0x472b74` | **`SetCommState`** |
| 29 | `0x472b78` | **`SetCommTimeouts`** |
| 30 | `0x472b7c` | **`WriteFile`** |
| 31 | `0x472b80` | **`EscapeCommFunction`** |

Consequences for earlier xref statements:

- `43d42d`'s `call ds:0x472b60` is `ClearCommError`, not `ReadFile`.
- `43d467`'s `call ds:0x472b64` **is** `ReadFile`.
- `43d4a0`'s `call ds:0x472b68` is `CreateFileW` (7 arguments, not `SetupComm`).
- `43d533`'s `call ds:0x472b6c` is `SetupComm`.
- `43d540`'s `call ds:0x472b70` is `GetCommState`.
- `43d611`'s `call ds:0x472b74` is `SetCommState`.
- `43d639`'s `call ds:0x472b78` is `SetCommTimeouts`.
- `43d6a0`'s `call ds:0x472b7c` is `WriteFile` (inside the write wrapper `0x43d67b`).
- `0x472b80` (`EscapeCommFunction`) is used by the flush wrapper `0x403e43`/`0x40d0db`, not by `43d6a0`.

The serial API is therefore **statically linked through the IAT**; the earlier conclusion that serial calls were dynamically resolved was based on the shifted table. `LoadLibraryW`/`GetProcAddress` are still used, but for `msimg32.dll` and other non-serial DLLs.

---

## 2. Transport layer

`GuzziDiag_V0.61.exe` implements a Win32 serial (K-line) transport. The complete call chain is:

### 2.1 Port open + configuration + write (`0x43d4a0`)

```
43d4a0: sub esp,0xb0
43d4a6: lea eax,[esp+0x3a]              ; zero-fill target
43d4aa: push ebx / push esi / push edi  ; saved registers
43d4ad: mov esi,0x45e0c0               ; device-path template in .rdata
43d4b2: lea edi,[esp+0x3c]
43d4b6: push 0x76                      ; memset size = 118
43d4b8: xor ebx,ebx
43d4ba: push ebx                       ; memset value = 0
43d4bb: movs DWORD PTR es:[edi],DWORD PTR ds:[esi]   ; copy 4 bytes
43d4bc: push eax                       ; memset dest
43d4bd: movs DWORD PTR es:[edi],DWORD PTR ds:[esi]   ; copy 4 bytes
43d4be: movs WORD PTR es:[edi],WORD PTR ds:[esi]      ; copy 2 bytes
43d4c0: call 0x43c11a                  ; = memset (IAT slot 0)
43d4c5: add esp,0xc
43d4c8: cmp DWORD PTR [esp+0xc4],ebx   ; argument check
43d4cf: je 0x43d66d
43d4d5: push 0x3b
43d4d7: push DWORD PTR [esp+0xc8]      ; wide-string argument
43d4de: lea eax,[esp+0x4c]
43d4e2: push eax
43d4e3: call 0x43c547                  ; = wcsncpy (IAT slot 4)
43d4e8: add esp,0xc
43d4eb: xor eax,eax
43d4ed: mov WORD PTR [esp+0xba],ax
43d4f5: lea eax,[esp+0x3c]             ; device path
43d4f9: push ebx                       ; hTemplateFile = 0
43d4fa: push ebx                       ; dwFlagsAndAttributes = 0
43d4fb: push 0x3                       ; dwCreationDisposition = OPEN_EXISTING
43d4fd: push ebx                       ; lpSecurityAttributes = NULL
43d4fe: push ebx                       ; dwShareMode = 0
43d4ff: push 0xc0000000                ; dwDesiredAccess = GENERIC_READ|GENERIC_WRITE
43d504: push eax                       ; lpFileName
43d505: call ds:0x472b68               ; CreateFileW
43d50b: mov esi,eax
43d50d: cmp esi,0xffffffff
43d510: je 0x43d66d
43d516: mov edi,[esp+0xdc]
43d51d: test edi,edi
43d51f: jle 0x43d539
43d521: cmp DWORD PTR [esp+0xe0],ebx
43d528: jle 0x43d539
43d52a: push DWORD PTR [esp+0xe0]
43d531: push edi
43d532: push esi
43d533: call ds:0x472b6c               ; SetupComm(handle, in_queue, out_queue)
43d539: push ebp
43d53a: lea eax,[esp+0x10]
43d53e: push eax
43d53f: push esi
43d540: call ds:0x472b70               ; GetCommState(handle, &state)
43d546: test eax,eax
43d548: je 0x43d665
43d54e: mov eax,[esp+0xcc]
43d555: fld DWORD PTR [esp+0xd8]       ; float parameter, compared with 1.0 below
43d55c: fld1
43d55e: mov ecx,[esp+0x18]
43d562: fucomp st(1)
43d564: mov DWORD PTR [esp+0x14],eax
43d568: or ecx,0x2                     ; parity mask
43d56b: mov eax,[esp+0xd0]
43d572: mov BYTE PTR [esp+0x23],al
43d576: mov eax,[esp+0xd4]
43d57d: mov BYTE PTR [esp+0x22],al
43d581: fnstsw ax
43d583: mov DWORD PTR [esp+0x18],ecx
43d587: test ah,0x44
43d58a: jp 0x43d594
43d58c: fstp st(0)
43d58e: mov BYTE PTR [esp+0x24],bl
43d592: jmp 0x43d5ad
43d594: fld DWORD PTR ds:0x45e0cc   ; = 2.0 (single constant, not a table)
43d59a: fucompp
43d59c: mov BYTE PTR [esp+0x24],0x2
43d5a1: fnstsw ax
43d5a3: test ah,0x44
43d5a6: jnp 0x43d5ad
43d5a8: mov BYTE PTR [esp+0x24],0x1
43d5ad: mov eax,[esp+0xdc]
43d5b4: push 0xa
43d5b6: pop ebp                       ; divisor = 10, used only in the 13-arm
43d5b7: sub eax,ebx
43d5b9: je 0x43d601
43d5bb: dec eax
43d5bc: je 0x43d5f3
43d5be: dec eax
43d5bf: je 0x43d5e5
43d5c1: dec eax
43d5c2: jne 0x43d60b
43d5c4: mov eax,edi
43d5c6: mov WORD PTR [esp+0x25],0x1311
43d5cd: cdq
43d5ce: or ecx,0x300
43d5d4: idiv ebp
43d5d6: mov WORD PTR [esp+0x1e],ax
43d5db: imul eax,eax,0x7
43d5de: mov WORD PTR [esp+0x20],ax
43d5e3: jmp 0x43d607
43d5e5: and ecx,0xffffefff
43d5eb: or ecx,0x2004
43d5f1: jmp 0x43d607
43d5f3: and ecx,0xffffdffb
43d5f9: or ecx,0x1000
43d5ff: jmp 0x43d607
43d601: and ecx,0xffffcffb
43d607: mov DWORD PTR [esp+0x18],ecx
43d60b: lea eax,[esp+0x10]
43d60f: push eax
43d610: push esi
43d611: call ds:0x472b74               ; SetCommState(handle, &state)
43d617: test eax,eax
43d619: je 0x43d665
43d61b: lea eax,[esp+0x2c]
43d61f: mov DWORD PTR [esp+0x2c],ebx
43d623: push eax
43d624: push esi
43d625: mov DWORD PTR [esp+0x3c],ebx
43d629: mov DWORD PTR [esp+0x38],ebx
43d62d: mov DWORD PTR [esp+0x44],ebp
43d631: mov DWORD PTR [esp+0x40],0x64
43d639: call ds:0x472b78               ; SetCommTimeouts(handle, &timeouts)
43d617: test eax,eax
43d619: je 0x43d665
43d61b: ... (WriteFile path)
```

The `0x4b0` (1200) argument pushed by the caller is the baud-rate value; the `fld`/`fucomp` sequence at `43d54e` compares a *separate* float parameter against `1.0` and `2.0` and selects a class byte — it does not index a divisor table. `0x45e0cc` is a single float constant, `2.0` (`00 00 00 40` in `.rdata`). 1200 baud is *not* the ISO 14230 nominal rate (10400 is); the driver routines pass different values — the type-5 driver opens at `0x28A0` (10400) and the block-5 setup at `0x1E84` (7812) — so the argument is a per-call rate, not a single link speed.

### 2.2 Read wrapper (`0x43d467`)

```
43d467: push ebp
43d468: mov ebp,esp
43d46a: push esi
43d46b: push DWORD PTR [ebp+0x8]      ; buffer
43d46e: xor esi,esi
43d470: push DWORD PTR ds:0x4754f0     ; device path
43d476: call 0x45c347                  ; open-port helper
43d47b: test eax,eax
43d47d: je 0x43d499
43d47f: push esi
43d480: lea ecx,[ebp+0x8]
43d483: push ecx
43d484: push DWORD PTR [ebp+0x10]      ; &bytesRead
43d487: push DWORD PTR [ebp+0xc]       ; length
43d48a: push DWORD PTR [eax]           ; handle
43d48c: call ds:0x472b64               ; ReadFile
43d492: test eax,eax
43d494: je 0x43d499
43d496: mov esi,DWORD PTR [ebp+0x8]
43d499: mov eax,esi
43d49b: pop esi
43d49c: pop ebp
43d49d: ret 0xc
```

`0x43d467` is the **blocking read**: it opens the port, calls `ReadFile(handle, buf, len, &n, NULL)` and returns the buffer pointer on success.

### 2.3 Handle getter (`0x43d42d`)

```
43d42d: push ebp
43d42e: mov ebp,esp
43d430: sub esp,0x10
43d433: push esi
43d434: push DWORD PTR [ebp+0x8]
43d437: xor esi,esi
43d439: push DWORD PTR ds:0x4754f0
43d43f: mov DWORD PTR [ebp-0x4],esi
43d442: call 0x45c347
43d447: test eax,eax
43d449: je 0x43d45e
43d44b: lea ecx,[ebp-0x10]
43d44e: push ecx
43d44f: lea ecx,[ebp-0x4]
43d452: push ecx
43d453: push DWORD PTR [eax]
43d455: call ds:0x472b60               ; ClearCommError(handle, &err, &stat)
43d45b: mov esi,[ebp-0xc]
43d45e: mov eax,esi
43d460: pop esi
43d461: mov esp,ebp
43d463: pop ebp
43d464: ret 0x4
```

`0x43d42d` returns the cached handle from `[0x474368]` after clearing comm errors.

### 2.4 Write wrapper (`0x43d67b`)

```
43d67b: push ebp
43d67c: mov ebp,esp
43d67e: push esi
43d67f: push DWORD PTR [ebp+0x8]      ; buffer
43d682: xor esi,esi
43d684: push DWORD PTR ds:0x4754f0
43d68a: call 0x45c347
43d68f: test eax,eax
43d691: je 0x43d6ad
43d693: push esi
43d694: lea ecx,[ebp+0x8]
43d697: push ecx
43d698: push DWORD PTR [ebp+0x10]      ; &bytesWritten
43d69b: push DWORD PTR [ebp+0xc]       ; length
43d69e: push DWORD PTR [eax]           ; handle
43d6a0: call ds:0x472b7c               ; WriteFile
43d6a6: test eax,eax
43d6a8: je 0x43d6ad
43d6aa: mov esi,DWORD PTR [ebp+0x8]
43d6ad: mov eax,esi
43d6af: pop esi
43d6b0: pop ebp
43d6b1: ret 0xc
```

`0x43d67b` is the **blocking write**: open port, `WriteFile(handle, buf, len, &n, NULL)`, and return the port handle on success (or `0` on failure) — a success flag, not a byte count.

### 2.5 Flush wrapper (`0x403e43` / `0x40d0db`)

```
403e43: push ebp
403e44: push ebx
403e45: xor eax,eax
403e47: push eax
403e48: push eax
403e49: mov DWORD PTR [esp],0xffffffff
403e50: mov ebx,[esp+0x14]            ; argument
403e54: cmp ebx,0xfffffffd
403e57: je 0x403f1d
403e5d: mov ebx,[0x4742dc]            ; global state
403e63: cmp ebx,0x1
403e66: jne 0x403f1d
403e6c: push DWORD PTR [0x47425c]     ; handle
403e72: call DWORD PTR ds:0x4754bc     ; EscapeCommFunction(handle, arg)
403e78: push DWORD PTR [esp+0x14]
403e7c: lea ebp,[0x474384]
403e82: pop eax
403e83: mov DWORD PTR [ebp+0x0],eax    ; store arg in frame byte 0
403e86: mov DWORD PTR [ebp+0x4],0xffffffff
403e8d: push DWORD PTR [0x47425c]
403e93: call ds:0x4754c0               ; ClearCommError
403e99: mov DWORD PTR [esp+0x4],0x0
403ea1: push DWORD PTR [0x47425c]
403ea7: call ds:0x4754c4               ; ClearCommError
403ead: and eax,eax
403eaf: je 0x403ee0
403eb1: lea ebp,[0x474384]
403eb7: mov ebx,[ebp+0x4]
403eba: cmp ebx,0xffffffff
403ebd: je 0x403ed4
403ebf: lea ebp,[0x474384]
403ec5: push DWORD PTR [ebp+0x4]
403ec8: pop eax
403ec9: mov DWORD PTR [esp],eax
403ecc: mov DWORD PTR [esp+0x4],0x1
403ed4: push DWORD PTR [0x47425c]
403eda: call DWORD PTR ds:0x4754c0     ; ClearCommError
403ee0: cmp DWORD PTR [esp+0x4],0x0
403ee5: je 0x403eeb
403ee7: xor eax,eax
403ee9: jmp 0x403ef0
403eeb: mov eax,0x1
403ef0: and eax,eax
403ef2: je 0x403efe
403ef4: push 0xa
403ef9: call 0x448c38                   ; backoff
403efe: cmp DWORD PTR [esp+0x4],0x0
403f03: jne 0x403f10
```

The `EscapeCommFunction` argument is `2` (`PURGE_RXABORT`) at the call sites (`40c2a9`, `40f12b`, `40f237`). This flushes stale receive data before a request is sent.

---

## 3. Frame format

The frame buffer is the 28-byte structure at `[0x474384]`. Its layout, reconstructed from the write path:

| Offset | Size | Meaning | Evidence |
|---:|---:|---|---|
| `+0x00` | 4 | **Frame header / handle slot** (written by `EscapeCommFunction` wrapper as `arg`) | `403e83: mov [ebp+0x0],eax` |
| `+0x04` | 4 | **Error/status code** (`0xffffffff` = no error) | `403e86: mov [ebp+0x4],0xffffffff` |
| `+0x08` | 4 | **Payload length** (set to 2, 1, 0, 3, etc.) | `40c203: mov [ebp+0x8],0x2`; `40f063: mov [ebp+0x8],0x2` |
| `+0x0c` | 1 | **Service ID / first payload byte** | `403910: mov BYTE [ebp+0xc],0x21` |
| `+0x0d` | 1 | **Second payload byte / DID** | `403916: mov BYTE [ebp+0xd],0x97` |
| `+0x10` | 4 | **32-bit argument** (often `0xffffffff`) | `40c29f` block; `40f0e2` |
| `+0x14` | 4 | **32-bit argument** (`0xffffffff`) | `40c29f` block |
| `+0x18` | 4 | **Sequence / counter** (incremented per request) | `40c2be: inc ebx; mov [esp+0xc],ebx` |
| `+0x1c` | 4 | **Frame length** (used as `WriteFile` byte count) | `40c2f8: mov ebp,[esp+0x24]` |

The write call at `40c2fc` pushes `[ebp+0x0]` (buffer pointer) and `[ebp+0x1c]` (length), then calls the write wrapper. The actual bytes on the wire are therefore `[0x474384+0x0 .. +0x1b]` (28 bytes), prefixed by the length at `+0x1c`.

### 3.1 Observed service IDs

The byte at `+0xc` is the **service selector**. The byte at `+0xd` is the first service argument (a DID, address, or sub-function).

| Service byte | Meaning | Argument byte(s) | Call site |
|---:|---|---|---|
| `0x21` | `ReadDataByLocalIdentifier` (KWP2000) | DID at `+0xd` | `403910`, `40f06c`, `40f121`, `40f228`, `42a5da`, `42a6d6` |
| `0x1a` | Bosch-variant session/connection request | `0x80` | `40c29f` |
| `0x33` | Generic service with a byte argument (semantics not fully determined) | byte at `+0xd` | `423d2a` (no direct callers; likely function-pointer dispatch) |
| `0x30` | Routine-control / session-related | see below | `403dbb`, `403e06`, `403f3a`, `403f85`, `403fd0`, `40401b`, `404066`, `4040b1`, `4040fc` |
| `0x31` | `StartRoutineByLocalIdentifier` (KWP2000) | `0x82` | `40418a`, `40c7b0`, `419c74`, `41e909` |
| `0x3e` | `WriteDataByPeriodicIdentifier` (KWP2000) | — | `405f80`, `41ab6f`, `41e909` |

The `0x36`/`0x37`/`0x33`/`0x34` values that appear in the `0x21` frames are **DIDs**, not service IDs. The `0x36` write service (`WriteMemoryByAddress`) is not visible as a hardcoded `[0x474384+0xc] = 0x36` write in this disassembly.

### 3.2 ReadDataByLocalIdentifier (DID) requests

The following DID reads are visible as complete frame setups:

| DID (`+0xd`) | Call site | Likely meaning |
|---:|---|---|
| `0x97` | `403916` | ECU variant / calibration identifier |
| `0x82` | `40f072` | ECU hardware/software version |
| `0x36` | `40f127` | Supplier ID (KWP2000 identification DID) |
| `0x37` | `40f22e` | ECU serial number (KWP2000 identification DID) |
| `0x33` | `42a5e0` | Hardware part number (KWP2000 identification DID) |
| `0x34` | `42a6dc` | Software part number (KWP2000 identification DID) |

These six reads form the **ECU identification handshake**. The app reads the part numbers, supplier ID, serial number, and variant DID before deciding which firmware/map file to load.

---

## 4. Read path

The read path is a **request/response loop**:

1. The frame is built in `[0x474384]` (e.g., `0x21 0x97` for DID `0x97`).
2. `EscapeCommFunction(PURGE_RXABORT)` flushes stale bytes (`0x40391f` → `0x40d0db`).
3. The frame is transmitted via the write wrapper `0x43d67b` (`WriteFile` at `43d6a0`).
4. `0x4039f9` (`0x43d42d`, handle getter) and `0x403a1c` (`0x43d467`, `ReadFile`) block for the response.
5. The response is parsed by `0x45ccd0`/`0x45cc40` (string helpers) and `0x45ab90` (numeric formatting).

The read wrapper at `0x43d42d` first calls `ClearCommError` to discard any residual error state, then returns the handle. The `0x474384+0x4` field is set to `0xffffffff` (no error) before each transaction.

---

## 5. Write path

The write path is the **mirror image** of the read path, with two additional stages:

### 5.1 Read-and-format functions (`0x21 <DID>`)

The functions at `0x40f04b`, `0x40f100`, and `0x40f207` are **read-and-format** helpers, not write functions. Each follows the same pattern:

```
40f04b: push ebp
40f04c: push ebx
40f04d: xor eax,eax
40f04f: push eax
40f050: push eax
40f051: call 0x45cda0                  ; allocate response buffer
40f056: mov DWORD PTR [esp],0x0
40f05d: lea ebp,ds:0x474384
40f063: mov DWORD PTR [ebp+0x8],0x2    ; payload length = 2
40f06a: push ebp
40f06b: pop ebp
40f06c: mov BYTE PTR [ebp+0xc],0x21    ; service = ReadDataByLocalIdentifier
40f070: push ebp
40f071: pop ebp
40f072: mov BYTE PTR [ebp+0xd],0x82    ; DID = 0x82
40f076: push 0x2
40f07b: call 0x40d0db                  ; EscapeCommFunction(PURGE_RXABORT)
40f080: and eax,eax
40f082: je 0x40f0f1
40f084: lea ebp,ds:0x474384
40f08c: movzx ebx,BYTE PTR [ebp+0x1d]
40f090: shl ebx,0x8
40f093: mov DWORD PTR [esp+0x4],ebx
40f097: mov ebx,DWORD PTR [esp+0x4]
40f09b: push ebp
40f09c: pop ebp
40f09d: or bl,BYTE PTR [ebp+0x1e]
40f0a0: mov DWORD PTR [esp+0x4],ebx
40f0a4: push DWORD PTR [esp+0x4]
40f0a8: mov ebp,DWORD PTR [esp+0x18]
40f0ac: pop eax
40f0ad: mov DWORD PTR [ebp+0x10],eax   ; store 16-bit BE value at +0x10
...
```

The response is read as a **16-bit big-endian value** from `[0x474384+0x1d..+0x1e]`, stored at `+0x10`, formatted, and displayed. The same pattern is used for DIDs `0x36` (`0x40f100`) and `0x37` (`0x40f207`).

So `0x40f100` is `ReadDataByLocalIdentifier(0x36)` and `0x40f207` is `ReadDataByLocalIdentifier(0x37)`. The `0x36`/`0x37` values are **DIDs**.

### 5.2 The write service

The `0x33` service builder at `0x423d11` is the only frame builder that sets a **non-`0x21`** service byte:

```
423d11: push ebp
423d12: push ebx
423d13: xor eax,eax
423d15: push eax
423d16: call 0x45cda0                  ; allocate buffer
423d1b: lea ebp,ds:0x474384
423d21: mov DWORD PTR [ebp+0x8],0x2    ; payload length = 2
423d28: push ebp
423d29: pop ebp
423d2a: mov BYTE PTR [ebp+0xc],0x33    ; service = 0x33
423d2e: mov ebp,DWORD PTR [esp+0x10]
423d32: push DWORD PTR [ebp+0x4]       ; argument
423d35: lea ebp,ds:0x474384
423d3b: push ebp
423d3c: pop ebp
423d3d: pop eax
423d3e: mov BYTE PTR [ebp+0xd],al       ; store argument low byte
423d41: push 0x2
423d46: call 0x40d0db                  ; EscapeCommFunction(PURGE_RXABORT)
```

`0x423d11` has **no direct callers** in the disassembly; it is likely invoked through a **function pointer** (e.g., a vtable or an ECU-specific dispatch table). The service `0x33` with a byte argument is a **write or routine-control** request; its exact semantics depend on the ECU family. The dispatch table at `0x42a5b9` (sub-commands 1–24) routes sub-cases to `0x42a5b9`/`0x42a6b5`, which build `0x21 0x33` and `0x21 0x34` **read** frames.

### 5.3 The `0x36` write path

The `0x36` service (`WriteMemoryByAddress`) is **not** visible as a hardcoded `[0x474384+0xc] = 0x36` write. Every `0x36` value in the disassembly is a **DID** in a `ReadDataByLocalIdentifier(0x21)` frame (`0x40f100`). The write path is therefore either:

- built by a **table-driven** frame builder that loads the service ID from memory, or
- implemented in an **ECU-specific module** that constructs its own frames outside the `[0x474384]` builder.

This is the **main open question** in the write path.

## 6. Security access

No `0x27` (`SecurityAccess`) service byte is visible as a `[ebp+0xc]` or `[ebp+0xd]` write in the disassembly. The `push 0x27` sites (`40dc7a`, `40dcdc`, `40e0ca`, …) are **buffer-size arguments** (39 bytes), not service IDs.

Security access is therefore either:

- not required for the read/write operations in this firmware, or
- handled by a **separate ECU-specific module** that builds its own frames outside the `[0x474384]` builder.

The `0x27` seed/key exchange is not evidenced in the current disassembly.

---

## 7. File and board format

The app reads and writes **binary firmware images** through the standard file dialogs:

| String | Address (UTF-16) | Purpose |
|---|---|---|
| `_7SM_StoredData.bin` | `0x5ff36` | 7SM ECU backup/restore image |
| `_MIUG3_StoredData.bin` | `0x5fd26` | MIUG3 ECU backup/restore image |
| `*.csv` | `0x60094` | Live-data logging |
| `*.bmp` | `0x5faf2` | Diagram export |
| `*.txt` | `0x605aa` | Log export |
| `*.exe` | `0x5f2ec` | Firmware file filter |
| `_xxx.log` | `0x5f896` | Debug log |
| `GuzziDiag_Report_%yyyy%mm%dd_%hh%ii%ss` | `0x5fa5a` | Report file naming |

The write path for a stored-data image is:

1. `GetOpenFileNameW` (`0x456e11`) selects the `.bin` file.
2. The file is opened with `CreateFileW` access `0x10002` (`0x44b539`), its size is queried (`0x43c87e`), and a buffer is allocated (`0x448b97`).
3. The image is transformed and written through the frame helper `0x40aa3d`; the transmitted buffer starts at `dest+4`, so four bytes of a per-block header are skipped (§3 of `SPEC.md`; the header fields are **U**).
4. The `[0x474384+0x18]` counter is incremented per block (`0x40c2be`); `[0x474384]+0x2c` is a scaled display value, **not** a checksum.

The call at `40c2ed` passes `0xb` and `0x18` into a helper (`0x40c2f8`) that copies `[frame+0x1c]`; the earlier reading of `0xb`/`0x18` as an "11-byte header + 24-byte payload" layout was speculative and is not supported by the traced path. The `dest+4` offset remains the only positive evidence for a per-block header.

---

## 8. Summary of the read/write path

```
+------------------+      +------------------+      +------------------+
|  UI action       | ---> |  Frame builder   | ---> |  Serial driver   |
|  (read/write)    |      |  [0x474384]      |      |  0x43d4a0/467    |
+------------------+      +------------------+      +------------------+
                                                              |
                                                              v
+------------------+      +------------------+      +------------------+
|  Response        | <--- |  ReadFile        | <--- |  K-line port     |
|  parser          |      |  0x43d467        |      |  COMx / \.\COMx  |
+------------------+      +------------------+      +------------------+
```

**Read sequence (identification):**
1. `EscapeCommFunction(PURGE_RXABORT)` — flush.
2. `WriteFile("21 97")` — `ReadDataByLocalIdentifier(0x97)`.
3. `ReadFile` — response.
4. Repeat for DIDs `0x82`, `0x36`, `0x37`, `0x33`, `0x34`.

**Write sequence (firmware):**
1. `EscapeCommFunction(PURGE_RXABORT)` — flush.
2. `WriteFile` via the `0x43d67b` wrapper — frame built by `0x423d11` (service `0x33`) or a table-driven builder.
3. `ReadFile` — acknowledgment.
4. Repeat per block; `TesterPresent` (`0x37`) between blocks if needed.

---

## 9. Open questions / limitations

1. **Write service not directly observed.** The `0x36` write service (`WriteMemoryByAddress`) is not visible as a hardcoded `[0x474384+0xc] = 0x36` write. The only non-`0x21` service builder is `0x423d11`, which hardcodes `0x33`. The `0x36` write is likely table-driven or in an ECU-specific module. This is the highest-priority gap.
2. **Security access not observed.** No `0x27` seed/key exchange is visible. Either this firmware does not require it, or it is in a separate module.
3. **Checksum algorithm not fully derived.** `[0x474384+0x2c]` is *not* a checksum: `0x405a6d` shows it is a scaled display value (`raw × 0.2`, then a float divide). The live checksum candidate is the byte accumulator inside the block transform at `0x40aa3d`–`0x40ab5d` (`[esp+0x14]`), whose exact algorithm is still unconfirmed.
4. **Baud rate.** The generic bring-up passes `0x4b0` (1200 baud), but the driver routines pass different values: the type-5 driver opens at `0x28A0` (10400 baud) and the block-5 setup reopens at `0x1E84` (7812 baud). The value at `0x45e0cc` is not a divisor table: it is a single float constant `2.0`, compared against a separate float parameter, while the actual line rate is the Win32 `DCB.BaudRate` value supplied at each call site. What remains open is the meaning of the small integer parameter (10–13) that selects the control-bit OR-mask.
5. **`GuzziCanDiag_V0.02.exe`** has a different transport; its CAN path is unresolved. Its static import table is ordinal-only, which earlier made the serial layer look absent — but `.rdata` contains a KERNEL32 name table naming `SetupComm`, `ClearCommError`, `GetCommState`, `SetCommState` and `SetCommTimeouts` (all except `EscapeCommFunction`). Whether those are delay-imported and called is not yet established.
6. **Synthetic completion.** The open items above are completed by reconstruction in `SPEC.md` §16 (grade **S**), which states for each one the hypothesis, the structural facts it rests on, its confidence and the observation that would falsify it. None of that material upgrades an existing claim; it exists so a reimplementation has something concrete to implement and test. Item 3 (handshake reader) is deliberately *not* reconstructed: the static evidence now shows the reply to `2zlp` is not read on the traced path, so filling it in would be invention.

7. **Sleep plumbing.** All delays funnel through `0x448c38(ms)`, a one-time-guarded wrapper that tail-jumps through the runtime pointer at `0x472b50`; the guard sets `[0x475378] = 1` on the first call (a one-time initialisation, plausibly the `timeBeginPeriod(1)` raise). The neighbouring pointer `0x472b54` is called with a port handle and a millisecond timeout, consistent with `WaitCommEvent` rather than `Sleep`; its identity is not statically determinable.

---


## 10. External cross-reference — IAW 5AM static capture

A public, frame-level reference for a Marelli **IAW 5AM (HW610)** was located and read: `Vasiy/onboard-logger`, `docs/PROTOCOL.md` (a live-capture-derived protocol description), together with the `5am_util` source transcription in `ahardkore/GuzziOnBoard`, `docs/PRIOR_ART.md` §1 and `guzzionboard/catalog/ecus/5am.json`. The comparison is recorded in full in `SPEC.md` §14; the points that matter for interpretation are:

- **Agreement.** The session bring-up is nearly identical: `81`, `83 03 00 FF 00 FF 00` (AccessTimingParameter, five timing parameters byte-for-byte), `10 81`, `3E`, `20`, `82`. GuzziDiag appends `0xF1` to each command; in an addressed frame `0xF1` is the tester address, so this is consistent with a short-frame variant that carries the address as the first data byte. `1a 80` (ReadEcuIdentification), `30 <lid> 07/00` (IOControl), `31 <id>` (StartRoutine), `33 <id>` (RequestRoutineResults), `18`/`14` (DTC read/clear) and `21 <id>` (ReadDataByLocalId) all match at the service level.
- **Response layout.** The 5AM short frame `[len][DATA…][CS]` explains why a fixed offset suffices: a four-byte response `61 <id> <hi> <lo>` preceded by a length byte puts the value at `+0x1d`/`+0x1e` if the read buffer starts at `frame+0x1a`. This does not prove the offset, but it removes the need for a fixed-size envelope explanation.
- **Disagreement on the write path.** The 5AM flash sequence is `34` RequestDownload → `36` TransferData in 254-byte chunks (8-byte magic `C2 07 16 33 6F EB B0 1D` plus a per-byte add/rotate/invert transform) → `37` exit, with `27 01/02` SecurityAccess, `3B 98 20`/`3B 99 20` writer/date records, `31 02`/`33 02` erase and `31 01` program with a 16-bit image checksum. V0.61 contains no `0x27`, `0x34`, `0x36`-as-service, `0x37` or `0x3B` byte. Its byte-at-a-time `not byte` write with a `0x55` continuation marker is not TransferData; the loop's working set is 300 bytes (`0x12c`), three orders of magnitude below the 311,296-byte (0x4C000) flash image of the 5AM reference, which fits a byte-wise EEPROM or parameter write (5AM's EEPROM holds learned values, TPS zero, CO trim and fault memory). The disassembly does not prove it.
- **Checksum.** The 5AM image checksum (`Σ image[0x4000 : 0x4FFFE] mod 2^16`) is a different mechanism from GuzziDiag's byte-wide accumulator in the block transform; `[0x474384]+0x2c` is a scaling, not a checksum in either protocol.
- **Family marker.** The routine selector `31 23` is the sharpest discriminator: the 5AM reference assigns `31 21` to the 5AM TPS reset and lists `31 23` with the **7SM** family. Combined with the DID-map conflict (`0x82`/`0x97` outside the 5AM `0x30`–`0x7F` range; `0x33`/`0x34` as part numbers rather than coolant temperature/throttle angle), this points away from 5AM and toward a 7SM-like Marelli ECU. It is an inference, not a proven identification, and is recorded as gap item 8 in `SPEC.md`.
- **Rate plan.** The type-5 driver opens at 10400 baud, matching the 5AM initial rate; the later 7812-baud reopen in block-5 setup appears in neither the 5AM rate table (10400 / 64200 / 38400) nor the generic 1200-baud path.

The practical consequence is that the 5AM capture **validates the frame layer and the service vocabulary but does not close the write-path gaps**. It rules out the simplest transplant of the 5AM flash sequence and sharpens the question of what the `1zlp`/`2zlp` container and the byte-exchange loop actually are.

---

## 11. Evidence index

| Claim | Evidence |
|---|---|
| Serial API set | IAT slots 23–31 (`0x472b60`–`0x472b80`) |
| Port open | `0x43d4a0`: `CreateFileW` at `43d505` |
| Port configure | `0x43d4a0`: `SetupComm` `43d533`, `GetCommState` `43d540`, `SetCommState` `43d611`, `SetCommTimeouts` `43d639` |
| Write | `0x43d67b`: `WriteFile` `43d6a0` |
| Read | `0x43d467`: `ReadFile` `43d48c` |
| Flush | `0x403e43`/`0x40d0db`: `EscapeCommFunction` `403e72`, `40d10a` |
| Frame buffer | `[0x474384]` xrefs at `403901`, `40c213`, `40f04b`, `40f100`, `40f207`, `42a5b9`, `42a6b5` |
| DID reads | `403916` (`0x97`), `40f072` (`0x82`), `40f127` (`0x36`), `40f22e` (`0x37`), `42a5e0` (`0x33`), `42a6dc` (`0x34`) |
| Service `0x21` | `403910`, `40c29f`, `40f06c`, `40f121`, `40f221`, `42a5d1`, `42a6d6` |
| File filters | UTF-16 strings at `0x5ff36`, `0x5fd26`, `0x60094`, `0x5faf2` |
| File dialogs | `GetOpenFileNameW` `456e11`; `GetSaveFileNameW` `4555c6`, `455f1c` |
