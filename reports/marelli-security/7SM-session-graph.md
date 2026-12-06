# 7SM Writer 0.08 — integrated session and write-phase graph

**Status:** complete static control-flow assembly of the session, write phase,
wrappers, and error paths. **Scope:** `IAW7SMWriter_V0.08.exe` only, read out of
the SHA-pinned `vendor/guzzidiag/tools/IAW7SMWriter_V0.08.zip`.

**Verification boundary [V]:** this report is produced entirely by static
disassembly of the vendored binary. No ECU is attached, no serial port is
opened, no vendor executable runs, and none of the frames described here has
been observed in a live session. The graph is the *host program's* control
flow, not a captured transcript, and it does not claim the ECU accepts any of
it. Prose confidence markers follow
`docs/PROTOCOL_NOTES.md` §2: `[V]` = directly observed bytes, `[C]` =
derived, `[R]` = read from the tool's own UI text.

## What this report adds

The individual pieces already existed as separate reports — session order
(`7SM-session-order.md`), orchestration and the optional erase tail
(`7SM-orchestration.md`), both status pollers (`7SM-status-loops.md`),
transfer exit (`7SM-transfer-exit.md`), and the UI→worker→scheduler chain
(`7SM-ui-origin.md`). None of them, and no verifier until now, checked that
those pieces *assemble into one control flow*: that the thread function calls
each session step at the documented site, that every scheduler gate jumps
where the reports say, that the wrappers are the only poll call sites, and
that the two error classes part where the bytes say they do. This report is
that assembly, and `verify_7sm_session_graph.py` pins all 47 of its edges.

## Terminology (and one reading correction)

Three long functions are involved; the older reports label them differently,
so this report fixes its terms first:

| Term here | Range / entry | Called by | Older labels |
|---|---|---|---|
| **prep function** | `0x4055c2..0x405ac9`, entry `0x4055c2` | `0x401f47` (single call) | inside `7SM-session-order.md`'s "orchestrator" `0x4055c2..0x406347` |
| **thread session function** | `0x405aca..0x406a24`, entry `0x405acc` | CreateThread (below) | `7SM-ui-origin.md`'s "worker body"; `7SM-session-order.md`'s "orchestrator" |
| **program scheduler** | `0x406aa6..0x406d62`, entry `0x406aa6` | `0x406771` only | `7SM-session-order.md`'s "worker"; `7SM-ui-origin.md`'s "program scheduler" |

**Thread origin [V]:** `7SM-ui-origin.md` §"Case 5" pins
`0x4085dd(0x42f82c, ds:0x405acc)` at `0x401820..0x401831` registering thread
entry `0x405acc`, started at `0x401836..0x401841`; case 5 also fills
`object+0` (component 4) and `object+0x6b` (component 0xb) before the thread
starts. The prep function is *not* on that path: its only caller in the whole
binary is `0x401f47` [V] (call-target census).

**One reading to set straight [V]:** `7SM-ui-origin.md` (line ~69) phrases the
scheduler invocation as requiring "the local gate `[esp+0x28] == 0` **and**
`object+0x73 == 1` (`0x40675c..0x406771`)". The bytes in that cited range test
only `object+0x73`: `push 0x73(%ebp)` at `0x406759`, `cmp $1` / `jne 0x40677a`
at `0x40675c..0x406764`, then the two argument pushes and `call 0x406aa6` at
`0x406771`. The `[esp+0x28]` test sits at `0x40677b`, *after* the call returns
and *after* the skip path joins at `0x40677a`. Both statements describe the
same tail; the instruction order pinned here is the finer one.

## The session flow (thread session function `0x405aca..0x406a24`)

Every step below is a call edge verified by `verify_7sm_session_graph.py`
unless marked otherwise.

### Phase A — transport and adapter

1. [V] Serial open at **`0x405b21` → `0x40b81e`** with `push $0x28a0` (10400)
   at `0x405b0d`; failure jumps to **`0x406989`** (error class 1, below).
2. [V] Probe loop: retry wrapper `0x4025f4` called at **`0x405cf4`**, with
   backoff pushes of `0x320` (800 ms) at `0x405d1a` and `0x4b0` (1200 ms) at
   `0x405d1f`.
3. [V] Adapter probe `81` wrapper `0x404a29` called at **`0x405f64`**, retries
   100/300 ms (`0x64` at `0x405f8a`, `0x12c` at `0x405f8f`); failure reaches
   **`0x40689f`** (error class 1).
4. [R] **`Init Ok`** pushed at `0x406022`.

### Phase B — identification and session

5. [V] `21 b0` request `0x406fae` called at **`0x406094`**; `je 0x406582`
   falls through `0x406588` to the fallback:
6. [V] `1A 80` request `0x403b27` called at **`0x406594`**.
7. [R] The six identity fields (`Drawing: `, `Hardware: `, `Software: `,
   `Omologation: `, `Serial: `, `Tester: `) are logged at `0x406161..0x406368`
   (`7SM-session-order.md`).
8. [V] `10 85` request `0x40717c` called at **`0x40660d`**;
   `je 0x40689d` on failure (error class 1) — the gate `7SM-session-order.md`
   describes.
9. [R] **`Diagnostic started`** pushed at `0x406620`.

### Phase C — baud switch, timing, security

10. [V] Sleep 100 ms (`push $0x64` at `0x40662b`), then serial reopen at
    **`0x40666a` → `0x40b81e`** with `push $0x9600` (38400) at `0x406656`;
    failure `je 0x406793` (error class 2).
11. [R] **`Baudrate switched`** pushed at `0x406684`; Sleep 500 ms at
    `0x4066a4`.
12. [V] Timing request `83` wrapper `0x404be6` called at **`0x4066d0`**; its
    result gates only the following log (`je 0x4066e4`), not the flow — the
    paths rejoin regardless. [R] **`Timing parameters set`** pushed at
    `0x4066df`; Sleep 500 ms at `0x406726`.
13. [V] Security function `0x404fab` called at **`0x406734`** (its internals —
    `27 01` `0x404cc0` at `0x40500d`, `27 02` `0x403673` at `0x40530a`,
    `1A 80`, `10 85` — are `7SM-session-order.md`); failure `je 0x406793`
    (error class 2). [R] **`Login Ok`** pushed at `0x406743`; Sleep 100 ms at
    `0x406746`.

### Phase D — admission gate and the scheduler call

14. [V] `push 0x73(%ebp)` at **`0x406759`**; `cmp $1` / `jne 0x40677a` at
    `0x40675c..0x406764`: **if `object+0x73 != 1` the scheduler call is
    skipped entirely.** This is the same admission flag
    `7SM-session-order.md` §4 pins (prep clears it with
    `movl $0,0x73(%ebp)` at **`0x40562a`** before the plain-image jump-table
    gate re-checks it).
15. [V] On `object+0x73 == 1`: two pushes (`0x8c(%ebp)`, `0x90(%ebp)`) and
    **`call 0x406aa6` at `0x406771`** — the *only* call site of the program
    scheduler in the binary.
16. [V] Both paths join: `pop %eax` at `0x40677a` (undoing the flag push),
    then `cmpl $0,0x28(%esp)` at **`0x40677b`**: zero → `je 0x406793`
    straight into the common stop; nonzero → `movl $1,0x9f(%ebp)` at
    `0x406789` and fall into the same stop. The `0x28(%esp)` slot's only
    stores in the thread session are `0x405cf9` (probe loop) and `0x405f69`
    (adapter probe) [V]; what the flow intends the local to mean *here* is
    **[C] not pinned** — `7SM-ui-origin.md` calls it "the local gate", and it
    also documents the `object+0x9f = 1` tail (`0x406782..0x406790`) and the
    later test at `0x40681c`.

### Phase E — graceful stop (the common tail)

17. [V] **`0x406793`**: Sleep 100 ms, `20 01` stop-service `0x403c1c` at
    **`0x4067a1`**, [R] **`Diagnostic stopped`** at `0x4067b0`, `82 01`
    stop-comm `0x405366` at **`0x4067c3`**, [R] **`Communication stopped`**
    at `0x4067ce`. This tail runs for every late-phase outcome: security
    failure, scheduler return (success *or* failure), scheduler skipped, and
    baud-reopen failure all reach `0x406793`.

## The program scheduler (`0x406aa6..0x406d62`)

Ordered gates, all [V] and all verified:

1. **Prologue** zeroes eight stack dwords (`0x406ab0..0x406ab8`) —
   initialization, not a condition.
2. **`34` request-download `0x404551`** at `0x406ad2` with range pushes
   `0x6000` / `$1` / `0xaa000` at `0x406ac9..0x406acf` (range
   `[0x6000, +0xaa000)` per `7SM-session-order.md`); `jle 0x406d56` failure
   exit.
3. Sleep 50 ms (`0x406ae7`), then the **erase wrapper `0x404b8c`** at
   `0x406b35`; `je 0x406d56` on failure. On success [R] **`erased!`** logged
   at `0x406b48`, Sleep 100 ms at `0x406b59`.
4. **Prelude `36` `0x404820`** at `0x406bd3` (fixed eight-byte block,
   `7SM-orchestration.md`); `je 0x406d56` on failure.
5. **Chunk loop** `0x406bf5..0x406cad`:
   - length clamp `min(len, −cursor + 0xb0000)` at `0x406c01..0x406c13`
     (flash end `0xb0000`, `7SM-orchestration.md`);
   - per-chunk `36` builder `0x4029e1` at `0x406c2a`; failure
     `je 0x406c7b` sets **`movl $1,0x1c(%esp)` at `0x406c7b`** — a *flag*,
     not an abort: the loop runs out normally (backedge `je 0x406bf5` at
     `0x406cad`);
   - cursor advance at `0x406c33`, Sleep 50 ms at `0x406c8d`, stop when
     `ebx ≥ 0xaffff` or the flag is set.
6. On loop exit, **`movl $1,0x42f7e8` at `0x406cb3`** (global completion
   marker; its readers are not pinned here [C]).
7. **`37` transfer-exit `0x406a27`** at `0x406cc1`; `je 0x406d56` on failure.
8. **Chunk-flag gate** at `0x406cce..0x406ce0`: `cmpl $0,0x1c(%esp)`,
   nonzero → `je 0x406d56` — **a failed chunk exits here, before any success
   log**.
9. [R] **`uploaded!`** logged at `0x406ce8`, Sleep 100 ms at `0x406d29`.
10. **Program wrapper `0x404f4f`** at `0x406d3b`; `je 0x406d56` on failure.
11. [R] **`programmed!`** logged at `0x406d4a`; `ret` at `0x406d62`.
12. **Failure exit `0x406d56`** returns without a log; the thread session
    then runs the graceful stop (Phase E).

## The two wrappers and their polls

Both wrappers take two stack arguments and end `ret $8` [V].

- **Erase wrapper `0x404b8c`** [V]: builds `31 c4` through builder `0x404dc4`
  called at `0x404baf` (arguments include `object+0x6b`, the optional UI
  erase tail — `7SM-ui-origin.md` §"erase tail"); send failure `je 0x404bd7`
  returns without polling. Then `push 0x73(%ebp)` / `cmp $1` / `jne 0x404bd6`
  at `0x404bbb..0x404bc7` — the wrapper re-checks the same admission flag
  before polling (defensive: the scheduler only runs when it is already 1).
  Poll `0x4023e1` called at **`0x404bcd`**.
- **Program wrapper `0x404f4f`** [V]: builds `31 c5` through builder `0x407058`
  called at `0x404f74` (arguments include the `object+0x63` word per
  `7SM-orchestration.md`); send failure `je 0x404f9c` returns; the same
  `object+0x73` gate at `0x404f81..0x404f8c`; poll `0x402aba` called at
  **`0x404f92`**.

**Poll call-site census [V]:** `0x4023e1` is called *only* from `0x404bcd`
and `0x402aba` *only* from `0x404f92` (full-binary call-target sweep). Their
internals — service `33 c4` / `33 c5` built by `0x403615` (callers
`0x402455` / `0x402b2e`), the 60000 ms signed deadline, the −2/21 resend
policy, and the wrong-selector terminal condition — are
`7SM-status-loops.md` and are not restated here.

## Error paths — two classes that part where the bytes say

**Class 1 — early failures do *not* stop the services** [V]:
serial-open failure `0x406989`, adapter-probe failure `0x40689f`, and
`10 85` / probe failures via `0x40689d` (`jmp 0x4068ed`) all run the error box
(`0x408008` helper with strings `0x42bd02` / `0x42b0a2`) plus cleanup
(including `0x40b66e` at `0x406982`) and reach the function end — **without**
the `20 01` / `82 01` sequence.

**Class 2 — late failures take the graceful stop** [V]: baud-reopen failure,
security failure, a failed or skipped scheduler, and every scheduler-internal
failure exit (`0x406d56` → return) reach **`0x406793`** and run `20 01` +
`82 01` as in Phase E.

The parting point is the session gate: `je 0x40689d` at `0x406614` before
`Diagnostic started`, versus `je 0x406793` at `0x40673b` (security) and
`0x406780` (post-scheduler join) after it.

## Verification

```
python reports/marelli-security/verify_7sm_session_graph.py /path/to/GuzziOnBoard
```

- Artifact: `vendor/guzzidiag/tools/IAW7SMWriter_V0.08.zip`, member
  `IAW7SMWriter_V0.08.exe`, SHA-256
  `e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249`
  (asserted by the script before any instruction is decoded).
- 47 checks: every call edge, every gate jump, and the four instruction-byte
  pins quoted above; results in `7sm-session-graph-results.json`, registered
  in `run_verification.py`.
- The script is static-only: it decodes bytes, it does not execute them.

## Limits — what this report does not claim

- No ECU-side semantics: whether the ECU accepts `34`/`36`/`37`/`31 c4`/`31 c5`
  or how it answers `33 c4`/`33 c5` is not established here (nor anywhere in
  this tree — `verify_documented_frames` and the provenance audits cover only
  the frames the *documents* quote).
- No live capture backs any path; retries, backoffs, and logs are what the
  code *does*, not evidence of what happened on a bus.
- `0x42f7e8`'s readers, the meaning of `0x28(%esp)` at `0x40677b`, and the
  exact argument list of the scheduler call are left open ([C]/[O]).
- The reader side (five IAW*Reader binaries) is `docs/PROTOCOL_NOTES.md` §4;
  this report is writer-side only and must not be cited as reader evidence.

## Provenance

- `expanded-provenance.json` (artifact, source commit, byte-verified member
  and zip hashes).
- Sibling reports: `7SM-session-order.md`, `7SM-orchestration.md`,
  `7SM-status-loops.md`, `7SM-transfer-exit.md`, `7SM-status-integration.md`,
  `7SM-ui-origin.md`, `7SM-receive-parser.md`, `7SM-block-ack.md`,
  `7SM-key-paths.md`.
- Claim pins: `docs/GUZZIDIAG_BINARY_ANALYSIS.md` §2 (service-byte table and
  `0x403fdd` transmit helper) and `docs/PROTOCOL_NOTES.md` §4.
