# Cross-tool request-frame census (static)

[V] Static sweep of all 20 tool executables mirrored under
`vendor/guzzidiag/tools`. `verify_tool_frames.py` reads each ZIP member, walks
the `.text`/`.code` sections linearly with capstone and lists the immediate byte
stores each call-target function performs into a message buffer.

**Correction.** This paragraph used to also claim "**zero disassembly desync**
for every tool". That number was real but could never be false: capstone decodes
linearly, so each instruction necessarily starts where the previous one ended and
the `desync` counter is structurally always 0. It reported nothing.

The quantity it was standing in for is coverage, and coverage is **not** 100%.
Four tools stop decoding early and the stop is silent:

| tool | section | read | unread |
|---|---|---|---|
| `IAW7SMEEPROMTool` | `.text` | **9.86%** | 93,864 B |
| `IAWMIUG3EEPROMTool` | `.text` | **9.94%** | 93,016 B |
| `IAW5AMEEPROMTool` | `.text` | 88.46% | 11,908 B |
| `IAWMIUG3Writer` | `.text` | 91.08% | 11,924 B |

The cause is a pointer table embedded in the middle of `.text` (at `0x407818` in
the two worst): the sweep hits it, fails to decode, and gives up on the rest of
the section. `verify_disassembly_coverage.py` (67th) now measures this, recovers
the skipped code (more than 31,000 additional instructions in each of the two
worst tools), and asserts that no frame builder sits above any stop. It does not
-- so every finding below survives -- but that was luck rather than design, and
it is now checked instead of assumed.

What is and is not claimed:

* **Claimed:** these are the literal byte values the artifact writes when it
  assembles a request. The first immediate store into the buffer is a KWP2000
  service byte (or, for IAW15x, a declared length followed by the service); the
  skeleton stops at the first computed field and the verifier sets
  `computed_bytes_follow` when the function goes on to compute bytes.
* **Not claimed:** nothing is captured traffic, nothing is executed, and a
  skeleton is not a complete on-wire frame. The final frame bytes depend on the
  arguments the caller supplies.

## Why this exists

`docs/GUZZIDIAG_BINARY_ANALYSIS.md` noted that `IAW15xWriter/Reader` produced
**zero** builders under an immediate-store heuristic. That was a heuristic
limitation, not an absence of a KWP stack: the 15x tools write their frames as
`mov byte [ebp+0], <len> ; mov byte [ebp+1], <service>` into a stack buffer
(`0x402013`, `0x403b94`, `0x4027d6`). The census now models that
**length-prefixed** style, so the 15x family is included instead of skipped.

## Length-prefixed builders (15x family)

| tool | function | declared len | frame |
|---|---|---|---|
| `IAW15xWriter_V0.27` | `0x401FDE` | 4 | `72 04 00 76` |
| `IAW15xWriter_V0.27` | `0x403B49` | 7 | `71` |
| `IAW15xReader_V0.68` | `0x402787` | 7 | `71` |
| `IAW15xWriter_V0.27` | `0x4020B0` | 3 | `30 00 30` |

`0x402787` continues after the immediate stores with the start/end address
bytes, which is why the transcript in `verify_15x_read_builders.py` shows
`07 71 AA BB CC DD` + checksum word: the verifier and the census now agree on
the same builder.

## Service coverage per family (from the census)

| family | tools | memory/upload services present |
|---|---|---|
| 7SM | Writer, Reader, EEPROMTool | `34 36 37` (writer), `35 36` (reader), `34 35 36 37` (EEPROM) |
| 15x | Writer, Reader, EEPROMTool | `71/72` handshake + `30`; no `23/34/35/36/37/3B` immediates |
| 5x / 5AM | Writer, Reader, EEPROMTool | `34 36 37 3B`, `35 36`, `34 35 36` |
| MIU G3 | Writer, Reader, EEPROMTool | `34 36 37 3B`, `35 36`, `34 35 36` |
| MIU1 | Writer, Reader | `34 36 37 3B`, `36` |
| MBC1 | Reader | `35 36` |
| IAWDiag / GuzziDiag / GuzziCanDiag | diagnostics shells | none — their frames are parameterised by tables, not fixed immediates |

The 15x row is the important correction: the family really does use `71`/`72`
handshake and `30` I/O-control frames, and the absence of `34/36/37` immediates
in Writer/Reader means its transfer is not immediate-parameterised the way 7SM's
is. That is consistent with `15x-memory.md` and does not create a new claim.

## Reading the JSON

`tool-frames-results.json` carries, per tool: `sha256`, `instructions`,
`desync`, `function_starts`, `builders`, the `frames` list (function, service,
style, buffer, skeleton, sites) and the image's UTF-16LE string set.
The string sets are there so tool-specific literals (for example
`IAW7SMHW1xx`, `IAW7SMHW3xx`, `IAW7SMHW`) can be cited with a VA without
re-extracting the PE.

## Limits

* Linear sweep only: data embedded inside `.text` between functions can be
  disassembled as instructions. The desync count is 0 because the sweep consumes
  bytes contiguously, not because every byte is known code.
* A service byte found in a function is a *write*, not proof the function is
  reachable or that its caller transmits the buffer.
* No captured frame, ECU, or adapter was used; nothing here confirms that an
  ECU accepts any of these skeletons.
