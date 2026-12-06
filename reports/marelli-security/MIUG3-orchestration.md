# MIU G3 Writer 0.06: outer session / erase / status graph

[V] = checked against the named binary this pass (instruction-level static
reading; no transport, OS or ECU path was executed). [C] = correction or
narrowing of an earlier statement. This is offline evidence, not an
executable programming sequence, not a flasher, and not authorization to
access any ECU. All claims are host-side artifact behavior only.

Artifact: **IAWMIUG3Writer_V0.06.exe**, SHA256
`4774de85239504d021a0a9f934e6b04c9f679833f1798b1aa09f721dec2e3248`.
Archive/member hashes, mirror commit/manifest match and PE section maps are
in [expanded-provenance.json](expanded-provenance.json). Exact instructions
for every cited VA are retained in
`IAWMIUG3Writer_V0.06-orchestration-excerpts.txt`.

This closes the "Full writer erase/program/status graph" and
"full prerequisite/status trace" static gap listed as open in
[MIUG3.md](MIUG3.md) and [FOLLOWUP.md](FOLLOWUP.md). It does **not** establish
ECU-side semantics, accepted transactions, physical geometry, or per-variant
applicability.

Citation conventions: instruction ranges are half-open `[first-byte, next-
instruction-start)` intervals; both ends are instruction boundaries in the
disassembly (mechanically checked for this document). Byte ranges in flash
space use the same half-open notation, e.g. `[0xc20000, 0xc80000)` where the
upper bound is derived (`0xc7ffff + 1`); `0xc80000` is **not** a literal in
the binary. Bare `0x…` references are single instruction starts.

## Enclosing function and entry point

[V] The outer session/program orchestrator is the frameless function at
**0x4043d0..0x40526b** (`ret 0x4`). It is not called directly; a UI/command
handler at **0x401875** takes its address with `lea eax,ds:0x4043d0`, passes
it to registration helper **0x4075b7** (result stored at `ds:0x42d4e0`),
then creates the work item with `call 0x407657` (`0x20` as first argument).
This mirrors the 7SM UI→worker→scheduler chain documented in
[7SM-ui-origin.md](7SM-ui-origin.md): the orchestrator runs as an enqueued
callback, never from the message loop.

Frame shape: `push ebp; push ebx; sub esp,0x50`, then `call 0x426800`
(runtime string init) and 0x14 `sub esp,0x4` iterations zeroing 0x50 bytes
of locals. The function is frameless and reads several caller-stack
arguments; the code uses at minimum: `[esp+0x5c]` (main session object,
the `this`-like object used throughout), `[esp+0x60]` and `[esp+0x64]`
(file-info objects), `[esp+0x6c]` (file-info/name object), `[esp+0x74]`
(display object — Hardware/Software block), `[esp+0x7c]` (file-info object
whose `+0x41..+0x44` bytes render the version quad), `[esp+0x78]` (K-line
handle source for the 10400 open), and out-slots `[esp+0x8]`, `[esp+0xc]`,
`[esp+0x28]`, `[esp+0x2c]`, `[esp+0x3c]`. The exact full argument list is
not decoded; field references below are labelled per object.

## Phase 0: K-line open at 10400 and ignition prompt

[V] Prologue stores **0x28a0** (10400) as the baud argument and calls serial
open helper **0x40a74b** at **0x404422** with data bits `0x8`, mode `0x0`,
`1.0f` (0x3f800000), and handle `[ebp+0x0]`, plus `0x100`/`0x100`. On failure
(`je 0x4051df`) the flow jumps to the "Was Not able to open" block
(`0x4294bc`), builds the error dialog and goes to the common tail. Success
falls through to the `0x40a69f`/`0x40a6d9` handshake-settle loop
(`0x404436..0x404456`).

The UI caption **'Switch ignition on.\n'** (`0x4290ea`) is built at
`0x404458..0x4044aa`. At **0x404578** the **'Fast init'** caption
(`0x429186`) is logged and the retry gate begins: five attempts
(`[esp+0x8] = 0x5` at `0x404578..0x404584`), each calling **0x405790**
(`0x404594`) — the fast-init primitive: sleeps `0x12c` (300 ms), spins on
two `0x414486` tick reads until they compare equal, polls with
`0x40a926(1, 3, handle)` and `0x40a926(0, 3, handle)` with tick-delta
branches (`0x19`/`0x32` out-of-band exits), runs the `0x40a69f` settle
loop, then sends the single byte **`81`** (`0x40588e..0x4058b3`, length
`0x1`) and polls with `0x81` requiring a 2-byte reply; on success it
sleeps `0x3c` and returns `1`. Nonzero ends the loop. (Reply/response
semantics of the `0x40a926` probes are not resolved.)
On each miss it calls **0x40c390** with `0x4b0`/`0x320` and sleeps
(decrement at `0x4045b1..0x4045ba`, `0x40c390` call at `0x4045ba..0x4045c9`,
sleep at `0x4045c9..0x4045cf`). Exhaustion
jumps to **0x405100** (early error dialog, below).

On success it logs **'Init Ok'** (`0x429576`, `0x4045f8..0x4045fe`), sleeps
100 ms (`0x404603`), then pushes `0x81` and the remaining retry count into
**0x405908** (`0x40460d..0x404616`) — a builder that emits the two-byte
frame **`10 81`** (`0x40591a..0x40593e`), sends with length `0x2`
(`push 0x2` at `0x405939`), polls with expected first byte `0x10` requiring
poll-return `== 1` (`cmp ebx,0x1` at `0x405978..0x40597b`). The pushed
retry-counter dword (`[esp+0x8]`) becomes the send primitive's first
argument, which `0x402370` never reads; the one slot `0x402370` does read
above its argument block (`[esp+0x44]`) is the builder's zeroed local and
selects between two internal copy calls, not frame content.
Nonzero result logs **'Diagnostic 1 started'** (`0x42913c`, `0x40461f`).
After a 10 ms sleep, display field **'connected'** (`0x429500`,
`0x404634..0x404643`) is stored into object `+0x8b`, window refresh
**0x416909** is called with `0x10002` (`0x404648..0x40465c`), and field
`+0x97` is refreshed via **0x4075a6** (`0x404665`).

## Phase 1: ECU identification gate (`21 80`)

[V] **0x403933** (`0x40467c`) transmits the two bytes **`21 80`**
(`0x403946..0x40396d`), polls with expected first byte `0x21` and requires
a **`0x3e` (62)-byte reply** (`cmp ebx,0x3e` at `0x4039a4..0x4039a7`; the
reply body is copied into the caller-provided output area), then
`0x404681..0x404689` (`and eax,eax` / `je 0x404d3b`) skips the identification body; a
nonzero result sets object `+0x45 = 1` at `0x40468d` and enters the
hardware/software display build (`Hardware:` `0x429748`, `Software:`
`0x4296bc`, `Omologation:` `0x429026`, `Drawing:` `0x429a00`, `File:`
`0x4299f2`, `Date:` `0x4297a4`, `Tester:` `0x429166`, with wide-char
rendering helpers `0x4258e0`/`0x407008`/`0x426660`/`0x426760`/`0x4266a0` and
`0x407042`-adjusted offsets). This display build is cosmetic; the protocol
effect is the `21 80` exchange alone.

## Phase 2: bootloader gate

[V] Two distinct checks guard the diagnostic sequence. They run in order:
the wide-string compare first (any equal result jumps straight to the
confirmation block at `0x404c11`), then the 309/310 generation-boundary
test (mixed-generation → mandatory abort; otherwise no warning at all).

### 2a. Bootloader string compare (`0x407060`)

[V] The orchestrator computes the file/local version into `[esp+0x4c]`
(`0x425470(0x9, [esp+0x48])` → `0x4254c0` chain, `0x404a6a..0x404a8a`),
formats two UTF-16 strings — one from the file-info object
(`[esp+0x6c]` `+0x6f` via `0x4253e0(0x3, 0x3, obj+0x6f)` + `0x426730`),
one from the computed version (`0x4253e0(0x3, 0x3, [esp+0x4c])`,
`0x404a24..0x404a2e`) — converts both with **0x4070b0**
(`0x404a37`, `0x404a40` — both call `0x426f30`) and compares with
**0x407060** (`0x404a47`): a UTF-16LE word-wise compare
(`0x407060..0x407097`) returning **eax=1 iff equal**.

- Equal (`je 0x404c11` at `0x404a4c` taken): the confirmation block runs —
  caption **'!!! Warning !!!'** (`0x42996c`), body **'Are you sure that this
  file fits your ECU?\n'** (`0x429a8c`), **'If unsure press No!'**
  (`0x429114`), display with mode `0x10000` via **0x4168f1**
  (`0x404ce7..0x404d06`), object `+0x7f = 0x34` stored at `0x404ceb`. If
  selector `+0x83 == 0x7` (`0x404d19..0x404d22`), the session is rejected:
  disconnect via **0x404352** (`0x404d28`), **0x40a63e** (`0x404d31`),
  abort tail `0x405242`. Otherwise fall through to the diagnostic phase.
- Not equal: fall through to 2b.

### 2b. Bootloader generation boundary (`0x135`/`0x136`)

[V] The same computed version `[esp+0x4c]` is compared against object
`+0x73` with the constants **0x135 (309)** and **0x136 (310)** at
`0x404a92..0x404aeb`. The predicate
`(this+0x73 < 0x136 && local > 0x135) || (this+0x73 > 0x135 && local < 0x136)`
is "ECU side and file side land on opposite sides of the 309/310 boundary".
When false, control jumps to `0x404c0c → 0x404d3b` (no warning at all).
When true, the **mandatory-abort** block runs at `0x404af1..0x404c07`:
caption **'!!! Warning !!!'** (`0x42996c`), body **'File is for an other
ECU bootloader!\n'** (`0x429a40`) and **'To avoid a bricked ECU,
programming is not allowed.'** (`0x4297dc`), object `+0x7f = 0x30` stored at
`0x404bcb`, display via **0x4168f1** mode `0x10000` (`0x404bdc`), then
disconnect (**0x404352**, `0x404bf9`), **0x40a63e** (`0x404c02`) and the
**abort tail `0x405242`**. There is no confirmation path on this branch:
mismatched 309/310 generations are refused unconditionally.

[C] The exact semantic of the 309/310 boundary (bootloader generation,
hardware revision, protocol level) is not decoded; the comparison constants
and the abort-only wiring are what is evidenced. The provenance of
`[esp+0x48]`/`[esp+0x4c]` (the file-side version) is not fully resolved;
`+0x73` and `+0x6f` are ECU-object fields filled by callers outside this
function. Object `+0x7f` is written twice in this function (`0x30`, `0x34`)
and never read within it — no in-function consumer was located; callee (if
any) is unresolved. Do not infer a meaning for `+0x7f` from the constants.

## Phase 3: diagnostic session at 38400 baud

[V] At `0x404d3b`: sleep `0x32` (50 ms), call **0x404352** (`0x404d49`) —
frame **`20`**, poll expected first byte `0x20`, accepts any nonzero-length
reply — and log **'Diagnostic 1 stopped'**
(`0x4297b2`, `0x404d52`) if nonzero. Sleep `0x64`, then **0x405705**
(`0x404d6b`) — frame **`10 85 03`** (`0x405717..0x405723`), length `0x3`, poll
expected first byte `0x10` requiring poll-return `== 1` — jump to common finish `0x405012` on failure. Otherwise log
**'Diagnostic 2 started'** (`0x4296d2`, `0x404d78..0x404d7e`), close the
low-baud handle (**0x40a63e**, `0x404d87`), and re-open at **0x9600
(38400)** via **0x40a74b** (`0x404dbb`) with `0x1000`/`0x1000` and the same
option bytes. Failure → `0x405012`. Success logs **'Baudrate switched'**
(`0x4298da`, `0x404dcf..0x404dd5`).

[V] **Timing parameters**: **0x405993** (`0x404df7`) transmits
**`83 03 32 01 dc 01 00`** (bytes `0x83, 0x03`, then low bytes of the pushed
args `0x32`, `0x01`, `0xdc`, `0x01`, `0x00` — `0x4059a5..0x4059ed`), sends
with length `0x7` (`push 0x7` at `0x405a13`), polls with expected first
byte `0x83` requiring poll-return `== 1`
(`cmp ebx,0x1` at `0x405a52..0x405a55`). Nonzero result logs **'Timing
parameters set'** (`0x4298ae`, `0x404e00..0x404e06`). The call site pushes
`0x0`, `0x1`, `0xdc`, `0x01`, `0x32` and one further dword read from an
orchestrator stack slot never written in this function (`0x404dda..
0x404df3`); the seven frame bytes observed in the artifact are exactly
`83 03 32 01 dc 01 00`. Do not read them as protocol-semantic beyond
"vendor timing-parameter request".

## Phase 4: security ("login...")

[V] Display caption **'login...'** (`0x4292ce`, `0x404e0f..0x404e1a`).
**0x405d29..0x4060ad** is the login worker (one continuous function,
entered at `0x404e55`). Wiring (this pass confirms the call sites and the
reply-length gates, not new arithmetic):

- the worker body allocates two `0x28`-byte nodes (two
  **0x417bb1** calls at `0x405d51`/`0x405d6f` — args `4, 4, 0x15, 0`),
  initializes a retry counter (`[esp+0x4] = 0xa`), then calls **0x403b3a** at
  `0x405d87`;
- **0x403b3a** (`0x403b3a..0x403c5a`) — the seed-request wrapper: frame
  **`27 01`** (subfunction `0x01` pushed at `0x405d81`), send length `0x2`
  (`push 0x2` at `0x403b62`), poll expected first byte `0x27` requiring
  **5 matching bytes** (`cmp ebx,0x5` at `0x403bd5..0x403bd8`); the four
  reply bytes at `0x42d5d8+0x14d..0x150` are stored into the caller seed
  object at `+0x0/+0x4/+0x8/+0xc` (`0x403be2..0x403c3f`); on zero return
  from the poll, jumps to `0x40606e` (skips the key exchange entirely);
- on nonzero return from the seed request, the reply dwords are formatted
  through `0x4257d0`/`0x407042`/`0x425600`/`0x426660`/`0x426760` (literals
  `0x42909e` '0', `0x429046` 0x20, `0x42909a` '.') — pure display rendering
  of the exchange — then pushed into **0x402955** (send-key) at `0x40605c`
  after a `0x64` sleep (`0x406043`/`0x406048`);
- **0x402955** (`0x402955..0x402a75`) — the send-key wrapper: frame
  **`27 02`** plus the four key bytes from the caller key object
  (`+0x0/+0x4/+0x8/+0xc`, `0x402980..0x4029d0`), send length `0x6`,
  subfunction `0x02` (`0x402974..0x402980`), poll expected first byte
  `0x27` requiring **2 matching bytes** whose second byte must be `0x34`
  (`cmp ebx,0x2` at `0x402a40..0x402a43`, `cmp [ebp+0x14d],0x34` at
  `0x402a4d..0x402a5b` — sets the local `[esp+0x4]=1` only when the second
  reply byte is `0x34` (`0x402a5d..0x402a65`) and returns it in `eax`
  (`0x402a65..0x402a69`); there is no out-param byte write in this path;
  failure (`je 0x40606e`) exits shared;
- on send-key success, `[esp]=1` is set at `0x406065` and control jumps to
  `0x40608d`, which reads `[esp]` into `eax` (return value `1`), calls
  **0x417d04** twice on the two `0x28`-byte nodes, and returns;
- on any failure (`je 0x40606e`): pushes `0x5dc`, calls **0x414527**
  (`0x406073`), decrements the `[esp+0x4]` counter, and if it is nonzero
  jumps back to `0x405d7c` (retry loop, 10 attempts); when it reaches
  zero, falls through to `0x40608d` with `[esp]` still `0` — return value
  `0` and the two nodes released via **0x417d04**;
- **0x403471** (`0x405ef0`) — the key-derivation wrapper around mixing
  routine **0x403218** (previously documented in
  [MIUG3.md](MIUG3.md)); the exact arithmetic is not re-derived here.

Nonzero return logs **'Login Ok'** (`0x4290d0`, `0x404e62`); zero jumps to
the common finish (`je 0x405012` at `0x404e5c`). The exact key-derivation
arithmetic of `0x405d29` was not re-derived here; the wrappers and
encoding remain as documented in
[FOLLOWUP.md](FOLLOWUP.md)/[MIUG3.md](MIUG3.md).

## Phase 5: programming date and tester code (`3b 99`, `3b 98`)

[V] **0x403c5a** (`0x404e82`) formats the current date through
`0x41783d`/`0x417824` with literals `0x429788` (`%yyyy.%mm.%dd`) and
`0x4294e8` (`%yyyy%mm%dd`), extracts four wide-char pairs at offsets
`1, 3, 5, 7` via `0x4253e0`/`0x4254c0`/`0x4070a0`, and builds the
**`3b 99`** frame (`0x403cc7..0x403ccd`) with four trailing bytes, sent
with length `0x6` at `0x403e31..0x403e52`, poll expected first byte `0x3b`
requiring poll-return `== 1` (`cmp ebx,0x1` at `0x403e7f..0x403e82`). Nonzero →
**'Programming date written'** (`0x4292e0`, `0x404e8f`). The date string
provenance (host clock read via `0x41783d` — i.e. `%yyyy.%mm.%dd` formatted
local time) is host-side; no format executes in this analysis.

[V] **0x40375f** (`0x404eaf`) similarly formats a numeric code through
`0x425240`/`0x4252b0`/`0x425390` and `0x4250b0` (special-casing value
`0xa`), producing ten wide-char pairs at offsets `0..9` and assembling the
**`3b 98`** frame (`0x4037ea..0x4037ef`) with ten trailing bytes, sent with
length `0xc` (`push 0xc` at `0x4038cf`), send call at `0x4038e1..0x4038e6`, poll expected first byte `0x3b`
requiring poll-return `== 1` (`cmp ebx,0x1` at `0x40390e..0x403911`). Nonzero →
**'TesterCode written'** (`0x429b32`, `0x404ebc`). The exact byte values in
the frame depend on host date/counter state; they are not asserted.

Both frames use the proprietary `3b` prefix (KWP-style write-by-local-
identifier pattern seen elsewhere in this family, e.g. `33 c4`/`33 c5` in
7SM); they are **not** ISO 14229 services and are not assigned a semantic
name beyond what the tool logs.

## Phase 6: erase (`31 02`)

[V] Caption **'erasing...'** (`0x429a14`, `0x404ecb`). **0x4039ff**
(`0x404f15`) builds through **0x403668** (`0x4039ff → 0x403a1b`):

```
31 02 <BE24 sess+0x55> <BE24 sess+0x59>
```

fixed prefix bytes `0x31, 0x02` (`0x40367a..0x403680`), 24-bit big-endian
copies of the session-object fields `+0x55` (**first**) and `+0x59`
(**second**); the wrapper pushes the `+0x59` copy first and the `+0x55`
copy second, and inside `0x403668` the first field is fed from the `+0x55`
copy and the second from the `+0x59` copy (`0x403684..0x4036f3`). Send
length `0x8`, poll expected first byte `0x31` requiring poll-return `== 1`
(`cmp ebx,0x1` at `0x403744..0x403747`). Single attempt; nonzero on
success.
When object `+0x6b == 1` the wrapper sleeps `0x28` and calls **0x406351**
(`0x403a35..0x403a43`) — which polls through **0x4062f9**, then on a hit
issues `0x416923` with `0xea60` (60000) and posts a `0x10001` event —
consistent with a long bounded wait, not an unbounded spin. Success logs
**'erased!'** (`0x429778`, `0x404f5e..0x404f64`).

## Phase 7: upload (`34 c2 00 00 03 06 00 00`) — scheduler **0x403028**

[V] Caption **'uploading...'** (`0x429344`, `0x404f26`). When object
`+0x6b == 1` (`0x404f73..0x404f82`), the orchestrator calls the documented
program scheduler **0x403028** (`0x404f8c`) with the `[esp+0x60]` object and the
out-slot `[esp+0xc]`; result stored at `[esp+0x2c]`. The scheduler issues
**`34 c2 00 00 03 06 00 00`** (`0xc20000`, mode `0x03`, length
`0xc0000`), then 8-byte/`0x7f`-capacity `36` blocks over
`[0xc20000, 0xc80000)` — see [MIUG3.md](MIUG3.md) and
[PROGRAM-SCHEDULERS.md](PROGRAM-SCHEDULERS.md). Object `+0x68` region/
`+0x4d` source offset handling is unchanged from those reports.

If `[esp+0x28] == 0` (K-line/session state) the flow jumps to the common
finish (`je 0x405012`, `0x404f9b`). Otherwise logs **'uploaded!'**
(`0x4299de`, `0x404f9d..0x404fa3`).

## Phase 8: checksum (`31 01` + 24/24/16)

[V] Caption **'checksum...'** (`0x429730`, `0x404fac`). **0x402bad**
(`0x404ff6`) calls **0x404235** twice (first at `0x402bd2`, retry at
`0x402bda..0x402c17` after `0x64` sleep), building

```
31 01 <BE24 sess+0x55> <BE24 sess+0x59> <BE16 sess+0x5d>
```

(fixed prefix `0x31, 0x01` at `0x404247..0x40424d`), 24-bit big-endian
copies of `+0x55` (first), `+0x59` (second), and a 16-bit big-endian copy
of `+0x5d` (high byte at `0x4042b7..0x4042c3`, low byte at
`0x4042c6..0x4042d5`), send length `0xa` (`push 0xa` at `0x4042e7`),
poll expected first byte `0x31` requiring poll-return `== 1`
(`cmp ebx,0x1` at `0x404326..0x404329`). When object
`+0x6b == 1` and the second call fails, it invokes **0x401f96**
(`0x402c3f..0x402c44`) — same bounded-wait shape as `0x406351` but with
`0x2710` (10000). Nonzero final result logs **'checksum crosschecked'**
(`0x429066`, `0x404fff`) and sets the success flag `[esp+0x3c] = 1`
(`0x40500a`). Zero jumps to the common finish (`je 0x405012`,
`0x404ffd`). This closes the upload→verify chain.

## Phase 9: common finish (`0x405012`) and abort tail (`0x405242`)

[V] `0x405012` (reached from every failure branch and from the success
pad at `0x40500a..0x405011`):

1. sleep `0x64`; disconnect retry via **0x404352** (`20`, `0x405020`);
   nonzero → log **'Diagnostic 2 stopped'** (`0x42928c`, `0x405029`).
2. sleep `0x64`; **0x4022f2** (`0x405042`) — frame **`82`**, poll expected first byte
   `0x82`, accepts any nonzero-length reply (`0x402304..0x40234f`); log **'Communication stopped'** (`0x429704`,
   `0x405047`).
3. Restore display: object `+0x8b` ← **'disconnected'** (`0x4291c4`);
   refresh `0x10002`/`+0x97`. Then, on the success flag: caption
   **'Success'** (`0x429b16`) + **'Programming was successful!'**
   (`0x4291ea`); otherwise **'Error'** (`0x429b26`) + **'Something went
   wrong. Try it again.'** (`0x4293e6`). Both select at
   `0x40508e..0x4050d6`, then fall into the shared caption build at
   `0x4050db`.
4. Shared caption: **'Switch off ignition for\n'** (`0x429ae4`) +
   **'at least 10 seconds.\n'** (`0x42961a`) built with
   `0x426660`/`0x426760`/`0x4266a0`, then `0x4168f1` mode `0x10000` and
   field `+0x87` refresh (`push [ebp+0x87]` at `0x4051c2`, `call 0x4075a6` at `0x4051c8`).

[V] `0x405242` (abort tail) frees four frame slots (`[esp+0x2c]`,
`[esp+0x34]`, `[esp+0x38]`, `[esp+0x30]`) via **0x426860** ×4 and returns;
reached only from `0x404c07` (mandatory bootloader abort) and `0x404d36`
(selector `+0x83 == 7` rejection). It shows no Success/Error/Ignition-off
dialog — the caller is expected to have displayed the warning already.

[V] `0x405100` (early error, reached only from `0x4045f2` on init retry
exhaustion): caption **'Error'** + **'Initialization failed.'** (`0x4290a2`),
then joins the same shared caption/tail at `0x4050db..0x405145`.

## Frame inventory (this artifact)

| Builder VA | Frame bytes | Len | Expects | Logged caption |
|---|---|---|---|---|
| `0x405908` | `10 81` | 2 | `0x10` → len 1 | Diagnostic 1 started (post-init) |
| `0x405705` | `10 85 03` | 3 | `0x10` → len 1 | gate to Diagnostic 2 started |
| `0x405993` | `83 03 32 01 dc 01 00` | 7 | `0x83` → len 1 | Timing parameters set |
| `0x404352` | `20` | 1 | any nonzero reply | Diagnostic 1/2 stopped |
| `0x4022f2` | `82` | 1 | any nonzero reply | Communication stopped |
| `0x403933` | `21 80` | 2 | `0x21` → **len 0x3e** | connected |
| `0x403668` / `0x4039ff` | `31 02 <BE24 sess+0x55> <BE24 sess+0x59>` | 8 | `0x31` → len 1 | erased! |
| `0x404235` / `0x402bad` | `31 01 <BE24 sess+0x55> <BE24 sess+0x59> <BE16 sess+0x5d>` | 10 | `0x31` → len 1 | checksum crosschecked |
| `0x403c5a` | `3b 99 <4 date-derived bytes>` | 6 | `0x3b` → len 1 | Programming date written |
| `0x40375f` | `3b 98 <10 code-derived bytes>` | 12 | `0x3b` → len 1 | TesterCode written |
| `0x403028` | `34 c2 00 00 03 06 00 00` | 8 | (as documented) | uploading.../uploaded! |
| `0x403b3a` / `0x402955` | `27 01` / `27 02 <key>` | 2 / 6 | `0x27` → **len 5 / len 2 (second byte `0x34`)** | login.../Login Ok |
| `0x405790` (fast init) | `81` | 1 | `0x81` → **len 2** | Init Ok |

Notes: this is an inventory of emitted frames, not a protocol claim. The
`10 85 03` and `10 81` pair is consistent with this family's use of `10`
as a KWP-style diagnostic-session service with proprietary subfunctions; no
ISO 14229 semantic is asserted. `83 03 ...` is consistent with the family's
timing-parameter request (same call site pattern in 7SM). `3b xx` writes
match the family's local-identifier write pattern (`33 c4`/`33 c5` reads in
7SM).

## Object field map (as referenced in the orchestrator)

Main session object (`[esp+0x5c]`):

| Offset | Role observed |
|---|---|
| `+0x0` | K-line handle dword (open 10400/`0x28a0`, re-open 38400/`0x9600`); passed as the poll/send transport object into the wrappers |
| `+0x8` | target for the `21 80` identify read (`0x403933` output area) |
| `+0x45` | identify-success flag (set when `21 80` returns nonzero) |
| `+0x55` | BE24 field 1 (erase/checksum range, emitted first) |
| `+0x59` | BE24 field 2 (erase/checksum range, emitted second) |
| `+0x5d` | BE16 field (checksum payload tail) |
| `+0x63` | tester-code parameter (`0x40375f`) |
| `+0x67` | programming-date parameter (`0x403c5a`) |
| `+0x6b` | upload gate: `== 1` runs `0x403028` and enables bounded-wait helpers |
| `+0x73` | ECU bootloader generation (compare vs `0x135`/`0x136`) |
| `+0x77` | caption string (`Info`/`Success`/`Error`/`!!! Warning !!!`) |
| `+0x7b` | body string |
| `+0x7f` | write-only byte pair here (`0x30`/`0x34`); in-function reader not located |
| `+0x83` | selector; `== 7` unconditionally rejects the session |
| `+0x87` | display field refreshed via `0x4075a6` |
| `+0x8b` | caption destination for `0x407008` (`connected`/`disconnected`/…) |
| `+0x97` | display field refreshed via `0x4075a6` (×7) |

Display object (`[esp+0x74]`, Hardware/Software block): `+0x8`, `+0x13`,
`+0x1f`, `+0x2c`, `+0x37` — wide-char version/identifier words.

File-info objects (`[esp+0x60]`, `[esp+0x64]`, `[esp+0x6c]`,
`[esp+0x7c]`): `+0x4`, `+0x6f` — dword fields pushed into the bootloader
boundary compare and the warning dialog; `[esp+0x7c]` `+0x41..+0x44` —
version bytes rendered with `0x4257d0` (with `0x42909e` `0` padding and
`0x429096` `(` / `0x42909a` `.` / `0x429696` `)` separators).

Handle source (`[esp+0x78]`): `+0x0` — K-line handle passed to the 10400
open and reused at the 38400 re-open.

## Cross-family comparison with 7SM

[V] The outer-session shape is shared with the 7SM writer: `0x34`
RequestDownload gate → 38400 re-baud → timing parameters (an analogous
`83 03`-prefixed 7-byte builder at 7SM **0x404be6**, ds:`0x42f8d0`, send
length `0x7`, poll requires return `== 1` — **not** the same VA; the 7SM
payload bytes were not re-verified this pass) → SecurityAccess login → programming
date/tester code writes → erase → conditional upload (`+0x6b == 1`) →
checksum → teardown via `20`/`82`. Differences observed in this artifact:

- 7SM erase is `31 c4` with an optional ≤6-code-unit UI tail
  (see [7SM-orchestration.md](7SM-orchestration.md)); MIU G3 uses `31 02`
  with two BE24 object fields and no tail.
- this artifact's timing frame is `83 03 32 01 dc 01 00` (bytes as
  emitted; the 7SM payload bytes were not re-verified this pass).
- 15x uses the `80`/`55` handshake family instead — a different exchange
  shape ([15x-handshake.md](15x-handshake.md)); do not generalize.

## Limits and open items

- No transport, serial API, clock or UI API was executed; no bytes left the
  host. Isolated synthetic checks of individual builders remain valid only
  as far as their disclosed stubs.
- Helper return polarity was read only through call-site branches
  (`and eax,eax; je/jne`); no helper contract is claimed beyond those
  branches. The poll helper (`0x406559`) returns the number of
  matching bytes received; most wrappers require exactly `1` (the teardown
  pair uses any-nonzero), the seed request requires `5`, the key send
  requires `2` (second byte `0x34`), and the identify request requires
  `0x3e` (62) — asserted as call-site compare instructions only, not as a
  documented API of the helper.
- `0x405d29` (security) call sites are mapped; frames on the wire are the
  documented `27 01`/`27 02` exchange; no new arithmetic claim is made.
- `0x40a74b`, `0x40a69f`, `0x40a6d9`, `0x40a63e`, `0x40c390`, `0x4168f1`,
  `0x416909`, `0x4075a6`, `0x407008`, `0x426xxx` are treated as opaque
  host/UI helpers; Windows API identities are not asserted beyond
  `0x414527 → Sleep` (previously documented in [MIUG3.md](MIUG3.md)).
- The bootloader 309/310 boundary semantics, `+0x6b` provenance outside this
  function, `+0x7f`'s consumer, and the K-line/fast-init electrical
  semantics are unresolved. Physical flash/EEPROM geometry is unchanged and
  remains open.
- Selector `+0x83 == 7` rejection semantics (which display/mode it encodes)
  is not decoded; the reject/disconnect/abort wiring is all that is claimed.
- No independent accepted capture exists for any request in this document;
  nothing here authorizes or describes a real programming session.
- The repository's verification suite (`run_verification.py`) **was re-run**
  for this pass against the `_reference/GuzziOnBoard` mirror present in the
  workspace: exit 0, **70 verifiers plus two inventory/audit checks, all
  byte-for-byte exact matches** (47/47). Per the repository's standing
  caveat, passing is transcription/control-flow evidence under the
  disclosed stubs/models — **not** independent ECU acceptance — and the
  re-run confirms only that the saved evidence still reproduces;
  [verification-summary.json](verification-summary.json) was not
  overwritten by the run.
