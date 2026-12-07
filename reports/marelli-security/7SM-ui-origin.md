# 7SM Writer: UI component map and origin of the optional erase tail

[V] = artifact-checked / isolated synthetic emulation; not ECU acceptance.
[C] = interpretation caveat. Offline evidence only: no dialog was shown, no
PE entrypoint was run, no OS/thread API executed, no ECU was accessed and no
write capability was enabled. Artifact **IAW7SMWriter_V0.08.exe**, SHA256
`e767f594b086140fe48607e5f7f8e9c4f93743fb9d14539187f84b5951957249`
(archive/source identity and PE maps: `expanded-provenance.json`). Exact
instructions: `IAW7SMWriter_V0.08-ui-excerpts.txt`.

## Window and component map (all captions UTF-16LE, verified in image)

The tool creates its form entirely in code (no stored form resource exists in
the PE) with a message-loop main at **0x401000..0x402222**. Window caption:

| Element | Literal | VA |
|---|---|---|
| Window caption | `IAW 7SM Writer V0.08` | 0x42b544 |
| File dialog title | `Choose a file` | 0x42b04a |
| File dialog menu/item | `File` | 0x42bac2 |
| File dialog button | `Load` | 0x42b77c |
| File dialog button | `Cancel` | 0x42b48c |
| Main form button (id 3) | `Click to choose a file` | 0x42b880 |
| Donate element (id 8) | `Click to donate` | 0x42b848 |
| Text field (id 0xa) | `Testercode` | 0x42b96e |
| Field (id 0xb) | name/caption `WLoad1` / `Only 6 characters` | 0x42b0e2 / 0x42b4ac |
| Field (id 0x4) | `KSPY` | 0x42ba76 |
| Notice (id 0x1/0x2) | `Not for sale !` | 0x42bb0e |
| Progress/state texts | `Init Ok` 0x42b804, `Login Ok` 0x42b0d0, `connected` 0x42b6e8, `SET` 0x42b10e, ` ` 0x42b046, empty 0x42b024 | |
| Font | `Arial` | 0x42b1ce |

Component types (edit vs label) are **not statically decidable**: no
component-class RTTI strings exist in the image (creation goes through opaque
class globals such as `ds:0x431148` / `ds:0x431164`). Caption assignment uses
the property helper **0x40dfa3**; identical call shape is used for
`Click to choose a file` (id 3) and `Only 6 characters` (id 0xb).

## Main command/notification dispatcher

Entry region **0x401763..0x401a11**, second level **0x401d57..0x40204d**,
both switching on a stack dword; every branch converges at **0x401a11**
(first level) or the loop tail **0x40204d** (second). The tail at
**0x40204e..0x402085** waits on the worker thread handle `ds:0x42f7b4` via
**0x4084b7**, sets quit flag `ds:0x42f7f4=1`, then jumps back to
**0x401763** when the flag is 0 — this is a message loop, not a straight-line
program start. At exit, the `KSPY` copies in the object are freed
(**0x4020ab..0x4020bc**, via `0x408586`).

| Case | Handler | Observed effect |
|---|---|---|
| 3 (0x4017a7) | disables component 3 (`0x40eb0a(3,0)`), calls **0x406d65(0x42f800)** | creates file-chooser sub-form (`Choose a file`/`File`/`Load`/`Cancel`) |
| 5 (0x4017c5) | disables component 5 (`0x40eb0a(5,0)`) | fills `object+0` from component 4 (`KSPY`), `object+0x6b` from component 0xb (`WLoad1`); creates worker thread |
| 8 (0x40184b) | `0x426e10(0x200)` alloc; `0x40d36b` copy of **0x1c4** bytes from **0x42bde8** | buffer setup on the image-load path |
| 0 (0x401778 je) | falls through to second level | second-level dispatch (1 / 0xe / 0x300 / 0x332c / 0x333c) handles remaining notifications |
| 0x332c (0x401a17) | fields 0x7b/0x7f/0x83/0x87 via **0x40ba62**, then `0x4085b9(obj, [ebp+0x8b])` | string/component bookkeeping |
| 0x10001 (0x401a5d) | component 6 notifications | component-6/2 handlers (`0x410002`/`0x40ead2`), fields 0x8f/0x97 |
| 0x10002 (0x401b34) | component 2 notifications; `0x408ecc` | fields 0x8f/0x97/0x9b/0x9f; focus/visibility handling |

## Case 5 creates the worker that reaches the program scheduler

[V] **0x4085dd(0x42f82c, ds:0x405acc)** at **0x401820..0x401831** registers a
thread object for entry **0x405acc**; **0x40867d(0x42f7b4, 0x20)** at
**0x401836..0x401841** starts/sets it (exact priority argument 0x20
unverified). The worker body at **0x405acc** drives the connection/session
flow: connection gate via **0x404fab** (**0x406730..0x406739**), login stage
displaying `Login Ok` (**0x40673d..0x406742**), `connected` (**0x40602e**),
and calls the program scheduler **0x406aa6** at **0x406771** when the local
gate `[esp+0x28] == 0` and `object+0x73 == 1` (**0x40675c..0x406771**). On the
common tail it sets **object+0x9f = 1** (**0x406782..0x406790**) on the
failed-gate path. UI waits use `0x41566d` with arguments `0xc8` (200) and `0x64` (100) in the worker.

This is the UI→scheduler chain: dialog action → object fields → worker
thread → `0x406aa6` → erase (`31 c4` + optional tail) → image transfer →
`37` transfer exit → program wrapper.

## Origin of the optional erase tail (object+0x6b)

[V] Assigned **only** in case 5 (**0x4017e4..0x40181b**):

1. Component id **0xb** is looked up through the collection
   `ds:0x431164` via **0x41002d(0xb)** (**0x40180d..0x401812**); a virtual
   getter `[ecx+4]->[+0x10]` supplies the value.
2. **0x427e20** copies it into **object+0x6b** (**0x401817..0x40181b**),
   truncating via `[ecx+0x8] - arg` length math.

[V] Read **only** by the erase wrapper at **0x404b9a** → builder
**0x404dc4**; nonempty tails are truncated to at most six UTF-16 code units
(`0x4266b0` path) and encoded via WideCharToMultiByte with mode 0x118
(host ANSI codepage; flag 0x100 suppresses the trailing null), then appended
to `31 c4 start_be24 end_be24`. ASCII inputs were previously verified
byte-exactly; non-ASCII is host-codepage-dependent and untested.

**Conclusion [V]:** the optional erase tail is runtime UI content from
dialog component **0xb** (`WLoad1`, caption `Only 6 characters`) — not from
the image file, the programming object's data fields, firmware, or any
embedded constant. It is whatever component 0xb holds when the program action
runs.

[C] **Direct reading of the caption is ambiguous:** `Only 6 characters` is
consistent with either (a) an operator input field for a ≤6-character tester
code — matching the erase builder's six-unit truncation and the `WLoad1`
name — or (b) a static label whose text is transmitted verbatim (e.g.
`Only 6`). Component classes cannot be resolved statically (no RTTI strings;
creation via opaque class globals), so (a) vs (b) is **unresolved**. Either
way, the wire value is UI-runtime state, never image data. The pre-filled or
default value present on first run cannot be established without running the
form or parsing a (nonexistent) form resource.

Adjacent facts:

- `object+0` receives component id **0x4** (`KSPY`) in the same branch. No
  code path in the located routines reads `object+0`; only the `KSPY` frees
  at **0x4020a5..0x4020bc** touch its neighbours `object+0x8b`/`object+0x9b`
  (the `KSPY` copies stored at **0x401255..0x401267**). Treat `object+0` as
  write-only in located code.
- Component id **0xa** (`Testercode`) is created at **0x4016a2..0x4016b1**
  and is **not** copied into any located programming-object field.
- The startup routine (**0x401228..0x401360**) parses `-c` (**0x42bcb4**) and
  `-f` (**0x42bcba**) tokens against a global string list and uses `SET`
  (**0x42b10e**) as a comparison reference at **0x401511/0x40152f**. Semantics
  unverified; not connected to the erase tail by any located path.
- Case 5 additionally disables component 5 (`0x40eb0a(5, 0)`) before doing
  the above — consistent with disabling the program-start control while a
  run is in progress. Component-role mapping is unverified.

## Verification boundary / status

Static disassembly only (`objdump -d -Mintel`, section-mapped VA decoding).
No component class resolution, no form resource (none exists), no OS/thread
API, no dialog execution, no ECU access. This narrows the 7SM ledger item
"optional erase-field origin / host-codepage non-ASCII behavior" to: **origin
is runtime UI state of component 0xb; encoding is host-ANSI (ASCII-verified);
ecu-side meaning and component semantics remain open.** The image-file decode,
transform and protocol flow are documented separately (FOLLOWUP.md,
7SM-orchestration.md, program-loop reports). Independent acceptance evidence
(identity-tagged session, stock read, accepted capture) remains missing and
is not approximated here.

### Subsequent session-graph analysis

[7SM-session-graph.md](7SM-session-graph.md) pins the invocation bytes cited
above: `push 0x73(%ebp)` at `0x406759`, `jne 0x40677a` at `0x406764`, and
`call 0x406aa6` at `0x406771` — by instruction order the call is gated on
`object+0x73 == 1` alone, while the `[esp+0x28]` test sits at `0x40677b`,
after the call returns and after the skip path joins at `0x40677a`. The
`object+0x9f = 1` common-tail reading (`0x406782..0x406790`) stands.
