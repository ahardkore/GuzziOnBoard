# Agent prompt — reverse-engineering what TunerPro still owes this repository

> **Audience:** an agent (human or AI) with a fresh context, assigned to close
> the TunerPro-side gaps this repository has deliberately left open. Everything
> needed to *scope* the work is here; everything needed to *verify* it is
> cited to a file, a VA, or a test. This prompt does **not** grant permission
> to obtain, extract, or run TunerPro — that is the project owner's decision
> (see §2 and the licence note in `docs/REVERSE_ENGINEERING_TARGETS.md`,
> "What this does not change, and what I could not run").

## 1. Mission

`docs/TUNERPRO_GAPS.md` ends with six stated unknowns and `guzzionboard/tunerpro.py`
ships inspection functions that deliberately stop short of claiming checksum
behaviour. Your job is to recover, from TunerPro's own shipped artefacts, the
answers this repository cannot get from third-party XDF readers — and to land
each answer with VA-level evidence, a pinning test, and an updated gaps
document. Questions that survive your pass must remain on the unknowns list
with the reason they survived. Nothing here may become an ECU claim, a
flashing feature, or a guess.

## 2. Prerequisites (owner-supplied — verify before use)

The artefacts are **not in this repository**. Two workspace resets removed
them; only SHA-256 prefixes survive in `_reference/EXE-RE-REPORT.md` §1.

| File | SHA-256 prefix | Size | Notes |
| --- | --- | --- | --- |
| `SetupTunerProFree_v6_0_540.exe` | `de1d9a49873d25ec…` | 20,168,831 B | Inno Setup; freeware — preferred for evidence |
| `SetupTunerProRT_v6_0_540.exe` | `741b0a1c3a47e041…` | 21,681,380 B | Inno Setup; commercial — owner decides |

- **Ask the owner to place one or both at a path you name.** Recompute
  SHA-256 and confirm the prefix before touching the payload; if it does not
  match, stop and report — do not analyse a file whose identity is unproven.
- **Do not commit the installers** without an explicit owner decision
  (closed-source; RT is commercial). Record full SHAs and payload hashes in a
  provenance note instead (`_reference/` or an `expanded-provenance.json`-style
  entry, matching how `scripts/extract_ecmspy_catalog.py` pins the EcmSpy
  setup).
- **Extraction:** innoextract (mplabsorg fork `34f65747`), recipe in
  `_reference/EXE-RE-REPORT.md` §6 — it was built in this workspace before and
  the recipe is known to work from a clean machine.
- **Toolchain:** `objdump`/`strings` available; Ghidra, IDA, gdb, radare2 are
  **not** installed (`docs/REVERSE_ENGINEERING_TARGETS.md`, "What this does
  not change"). Capstone + pefile are in `.venv/` (see any
  `reports/marelli-security/verify_*.py` for the load pattern).
- Free and RT share 29 payload files (25 byte-identical, 4 differing); RT adds
  17 (`_reference/EXE-RE-REPORT.md` §1). **Diffing those 4 files is itself a
  lead:** it shows which engine is RT-only before you disassemble anything.

## 3. Evidence rules (non-negotiable)

1. **Static only.** No ECU, no serial port, no adapter. Never execute
   TunerPro, its DLLs, or a plug-in to produce a claim. (Behavioural
   questions that static reading cannot close are listed as such in §5 and
   stay open unless the owner separately approves a labelled observation run —
   that approval must be recorded in the report before the run happens.)
2. **VA-level or it did not happen.** Every claim carries the artefact, the
   SHA, and the virtual address (or the string offset) it came from. Window
   limits are part of the claim: a negative found in `0x588000–0x591000`
   stays window-limited until a whole-binary sweep backs it (see Q3).
3. **Labels:** `[V]` verified this session against bytes, `[R]` reconstructed
   from prior verified work (cite the file), `[C]` corrected. Unknowns stay
   unknown — no inference presented as fact.
4. **Owner validation policy** (`docs/TUNERPRO_GAPS.md` §11, 2026-12-04):
   data read from TunerPro's own shipped binaries and definitions counts as
   validated. Findings from third-party readers do not; do not upgrade them.
5. **Explain the whole library.** A reading of an attribute must account for
   every value present in `guzzionboard/xdfs/**` (128 definitions). If it
   cannot, say which values it does not explain.
6. **No flashing code, no transport code, no reconstructed protocol** — this
   repo informs compatibility claims; it does not reimplement TunerPro.

## 4. Already recovered — do not re-derive

- **`<XDFTABLE flags>` round trip is a no-op in 6.0.540** `[R]`: writer stores
  `this+0x234`, writes at VA `0x589890` (`%X`); reader loads at VA
  `0x590d79` / `0x590e2f`; no bit test in `0x588000–0x591000`. Library census:
  `0x0` ×3040, `0x30` ×1349, `0x10` ×7, absent ×52. `<XDFFLAG>` is a separate
  titled bit-toggle (90/128 files). (`docs/TUNERPRO_GAPS.md` §6.)
- **Checksum plug-in ABI** `[V]`: cdecl; four exports
  `MMCSCalculateChecksum`, `MMCSGetChecksumInfo`, `MMCSGetChecksumPluginInfo`,
  `MMCSGetLastErrorMessage`; internal name `TPChecksumPlugin.dll`; eleven
  DLLs in vendored `MTX-TPPlugins_Pack_u1J2.zip`; each plug-in reports its own
  calculator list (count at `+0x18` of the info struct) and `calculationmethod`
  is the index into it — the "detect-only / calculate / confirm / debug" list
  this line used to carry is **retracted**, no artifact contains it; HRESULTs
  `0x80070666`, `0x80070057`,
  `0x80070585`, `0x8007000D`, `0x8007007A`; struct sizes 708 (0x2C4) and 588
  (0x24C); debug log `c:\checksum.log` and its `| ## | DESCRIPTION | … |`
  row format. (`_reference/EXE-RE-REPORT.md` §3; pinned by
  `tests/test_tunerpro_plugins.py`.)
- **Honda XDF pin** `[R]`: `pluginmoduleid 49524f4e-504f-4e59-524b-000000000000`,
  data 0..0x3FFFF, store size 8 bits, store address 0x3FFF8,
  `<calculationmethod>0x0</calculationmethod>` — the only definition in the
  library that declares one.
- **Since closed** (this round): SUM1.0's stored-field exclusion, its word
  width and its byte-order flag, all read from the stock
  `TPChecksumPlugin.dll` the 6.0.540 setups install; and the
  `TPCreatePlugin`/`TPReleasePlugin` factory, read from `TunerPro.exe` itself.
  `calculate_sum10` now takes the byte order and mode, and `verify_sum10`
  compares against the stored field. See §Q1 and §Q8 below.
- **What `guzzionboard/tunerpro.py` still does NOT claim:** which XDF construct
  supplies the calculator's byte-order flag (`<XDFCHECKSUM>` has no endianness
  attribute), and any meaning of the calculation flags beyond that one bit.

## 5. The open questions (the assignment)

Ordered by what they unlock. For each: current state, how to close it, and
what "closed" looks like.

### Q1 — SUM1.0 stored-field semantics — **closed**

- **Question:** when TunerPro's built-in `SUM1.0` calculator computes over
  `[datastart, dataend]` with a stored field at `storeaddress`, is the stored
  field **excluded from its own sum**, and in **what byte order** are the
  summed words and the stored field read?
- **Answer, from `TPChecksumPlugin.dll` (payload SHA-256 `d70a4692…fa5f03de`,
  base `0x10000000`), not from inference:**
  - **Not excluded.** The accumulate loop at `0x10001660` walks the whole
    declared range; nothing clears or skips the bytes at `store_address`. For
    the Honda pin, whose field at `0x3FFF8` sits inside `0..0x3FFFF`, the stored
    value is part of its own sum.
  - **Word sum.** `(size_bits + 7) >> 3` bytes are read per step and the cursor
    advances by `size_bits >> 3`; a trailing element with no room contributes
    zero (`0x10001790`–`0x1000179f`). 32-bit wrap.
  - **Byte order is a caller flag.** Bit 1 of the calc flags (`test bl, 2` at
    `0x100017b3`) selects native/little-endian reads; the store side tests bit 1
    of the store flags at `0x1000188f`/`0x100018a3`, and writes only for 8, 16
    and 32 bits (`0x1000188a`–`0x100018c7`; other widths return `S_OK` and write
    nothing).
  - **Modes 1 and 2 transform the same sum, and the dispatcher says which is
    which**: index 1 (`TWOSCOMP1.0`) goes to `0x100014bb` and runs `not`
    (`0x100014dc`) then `inc` (`0x100014e0`) — `~sum+1`; index 2
    (`ONESCOMP1.0`) goes to `0x1000148b` and runs `not` alone (`0x100014a6`) —
    `~sum`; index 0 falls through to the plain sum at `0x100014f1`. The module
    had the two swapped until the round-12 fix; the test names both VAs.
  - **`MMMH` is a precondition, not decoration**: the host thunk `0x506970`
    calls `MMMH(0x1388, host_services, 0)`, the plug-in stores that pointer at
    `0x10007450` (`0x10001580`), and `MMCSCalculateChecksum` returns
    `0x80004001` at `0x10001420` until it is set.
- **Where the byte-order bit comes from** is still open: the `<XDFCHECKSUM>`
  element the host parses (`XDFCHECKSUM`, `filename`, `pluginmoduleid`,
  `REGION`, `dataend`, `datastart`, `storesizebits`, `datasizebits`,
  `calculationmethod`, `storeaddress`, and the stock GUID
  `910A3CF2-FCBB-4CC0-B3F6-1F0D724E7607` as default module id, all at
  `0x5e5760`+) carries no endianness attribute.
- **Landed as:** `calculate_sum10(..., little_endian=, mode=)` and
  `verify_sum10(...)`, with hand-computed vectors in
  `tests/test_tunerpro_plugins.py`, plus `TP_CHECKSUM_MODES`,
  `TP_CHECKSUM_STRUCT_FIELDS`, `TP_CHECKSUM_HRESULTS` and the three struct
  sizes. `docs/TUNERPRO_GAPS.md` §12 has the table.

### Q2 — `<XDFCHECKSUM calculationmethod>`: the full enum and host behaviour — **closed**

- **Question:** which values exist, and what does TunerPro *do* at each —
  when does it compute only, when does it write the stored field, when does
  it confirm?
- **Known:** mode titles 0..3 from the plug-in pack `[V]` (§4) — that is the
  plug-in calculator's mode list, not proof of the XDF attribute's range.
  The library declares the attribute exactly once (`0x0`, Honda).
- **Anchors:** writer/reader of `<calculationmethod>` (string xref); the
  host-side branch on the value; whether non-plug-in (built-in) methods have
  their own numbering.
- **Closed looks like:** the value set with per-value behaviour and VAs, an
  explicit statement that the library exercises only `0x0`, and no claim
  about values no artefact declares.
- **Round 10:** the element is serialised at `0x5b59e0` in the order `flags`,
  `REGION`, `filename`, `pluginmoduleid`, `dataend`, `datastart`,
  `storesizebits`, `datasizebits`, `calculationmethod`, `storeaddress`, and the
  value is the calculator index the host passes to the plug-in at struct+4
  (§12) — which is why the stock plug-in rejects >2 with `0x80070585`.
- **Round 11:** the reader stores it verbatim at checksum-object +0x460
  (`0x100a2e0e`) with **no range check**; the bound is the plug-in's. The writer
  formats the same +0x460 back out, so both binaries agree on the layout. Still
  and there is no separate "action" enum to find: the detect-only / calculate /
  calculate+confirm list was an artefact of an earlier reading and has been
  retracted (no such strings in either binary or in the eleven MTX plug-ins).
  The library declares `0x0` only.

### Q3 — `<XDFTABLE flags>`: whole-binary sweep, then meaning — **closed as a scoped negative**

- **Question:** is there **any** consumer of the flags field anywhere in
  TunerPro (not just `0x588000–0x591000`), and what do bits 4/5 (`0x30`) and
  bit 4 alone (`0x10`) mean?
- **Known:** round-trip no-op in the sampled window `[R]`; census above; our
  parser ignores the attribute and says so.
- **Anchors:** loads/stores of `this+0x234` and the reader sites
  `0x590d79`/`0x590e2f` — sweep the **whole image** for `0x234(%reg)` traffic
  and for `0x10`/`0x30` immediate tests near table parsing; check whether
  Free and RT differ on any of it (the 4 differing payload files).
- **Closed looks like:** either a consumer with VAs and a bit table that
  explains every census value, or a whole-binary negative (scope stated)
  that retires the window-limited wording in `docs/TUNERPRO_GAPS.md` §6.
- **Round 10:** the parse is in `XDFEditor.dll` (`XDFTABLE` push `0x1009eb19`);
  an offset sweep for `[reg+0x234]` in `TunerPro.exe` returns 143 hits across
  unrelated classes, so it cannot settle the question.
- **Round 12 (closes it, as a negative):** the `flags` attribute is read at
  fourteen sites in the DLL (table branch `0x100a0bfa`) and stored/round-tripped;
  a whole-`.text` sweep of both binaries for immediate bit tests of 0x10/0x30
  finds no consumer of those bits. The only `test al,0x10` sites in the XDF
  region of `TunerPro.exe` are a file-attribute directory bit (`0x5735b2`) and a
  draw-mode argument (`0x58d05b`). Scope: pattern sweep — a mask-free consumer
  (table, shift, whole-value compare) is not excluded. See gaps §13.

### Q4 — which float bit TunerPro writes — **closed**

- **Question:** does the XDF writer ever emit `0x08` (MxT's reading) or
  `0x10000` (xdfbinext + romHEX14) in `mmedtypeflags`?
- **Known:** zero bundled items declare either bit; our parser accepts
  `0x10000` and refuses `0x08` loudly (§5 of the gaps doc).
- **Anchors:** the writer's type-flag emission (where `mmedtypeflags` is
  serialised) — the mask constant settles it.
- **Closed looks like:** the constant with its VA; the gaps doc's float-bit
  unknown replaced by that fact (keeping the refusal behaviour unless the
  fact contradicts it).
- **Answer:** there is no constant. `0x57d990` writes `mmedtypeflags` as
  `0x%.2X` of the object's **stored dword** and omits the attribute entirely
  when it is zero (`0x57d9ca`–`0x57d9f1`), so the writer can only reproduce the
  bits a file declared. The engine's own bit manipulation is limited to the
  pre-1.2 legacy fixups (0x02/0x01/0x04 at `0x100a1fb0`–`0x100a1fdb`). Nothing
  attaches a meaning to 0x08 or 0x10000, and no bundled item declares either.
  The full attribute table is in `docs/TUNERPRO_GAPS.md` §13 and
  `tunerpro.XDF_EMBEDDED_DATA_FIELDS`.
- **Round 12 (closes the read side too):** `0x10000` is tested **nowhere** in
  either binary, and the `0x08` tests are identical compiler-library code at the
  same offsets in both images (stream/codecvt internals, not item logic).
  Neither candidate bit is a 6.0.540 concept, so the loud refusal of `0x08`
  stays and no float bit is claimed.

### Q5 — an item with no `mmedaddress` — **closed**

- **Question:** what does TunerPro do with an item that declares no address
  — refuse, default to 0, or something else? (Round 3 refused to invent
  `0x0`.)
- **Anchors:** the reader's address-parse path and its null/absent branch.
- **Closed looks like:** the branch behaviour with VAs; our refusal text
  updated only if TunerPro's behaviour is recoverable and safe to mirror as a
  *diagnostic* (never as a silent default).
- **Round 10:** the writer never emits `mmedaddress="0x00"` — a zero address is
  written as an absent attribute (`0x57d9f6`–`0x57da23`), so absence is a
  deliberate state.
- **Round 11 (closes it):** the reader `0x100a4460` looks the attribute up and
  **skips the store** when it is absent (`0x100a44c0`), leaving the item's
  constructed value and raising nothing — no HRESULT, no message, no default
  written at parse time. So TunerPro neither refuses the item nor distinguishes
  absent from zero. Our refusal to invent `0x0` is stricter, deliberately.

### Q6 — axis' own data vs linked legend on a dual-source axis — **partial (population corrected)**

- **Question:** which source does TunerPro's read path prefer when an axis
  has both its own `EMBEDDEDDATA` and an `embedinfo` link whose legend data
  sits elsewhere (3218 such axes in the library; 74 of them are the ones the audit flags)?
- **Known:** RomRaider prefers the legend; we prefer the axis and record the
  divergence explicitly (§2 of the gaps doc) — the one deliberate divergence
  from an oracle in this repo.
- **Anchors:** the axis/legend resolution in the XDF reader.
- **Closed looks like:** TunerPro's preference with VAs; our payload note and
  the gaps doc updated to "confirmed divergence" or "correction" accordingly.
- **Round 10:** the `embedinfo` parse site is `0x1009bb66` in `XDFEditor.dll`.
- **Round 11:** the link is stored at table+0x5EC (type) and +0x5F4 (value),
  keyed by the axis tag `'x'`/`'y'` (`0x100a18a4`–`0x100a18d9`) — i.e. beside
  the axis' own `<EMBEDDEDDATA>`, not replacing it. The format does not rank the
  two sources at load time; the preference is a later UI-side decision. The
  documented divergence stands, now with the reason stated.
- **Round 12:** structural census from the files themselves — 13344 axes,
  **3218 with `<embedinfo>`** (2926 `type="3"`, 292 `type="1"`), 5014 mentioning
  `mmedaddress`, none nesting `<XDFTABLE>`. This is a *structural* count and the
  106/74 split in `docs/XDF_LIBRARY.md` is a runtime count of axes whose legend
  the parser can actually apply; the two are not in conflict, but the linked
  population (3218) is far larger than the warning population (74), so if
  TunerPro prefers the link the divergence is broader than the audit says. The
  read-side consumer of the link was not located, so the UI preference remains
  unproven and Q6 stays partial; the census is pinned by a test (§13).

### Q7 — what a `1.90`-or-newer definition adds — **closed**

- **Question:** which fields does the reader handle above format `1.80`
  (the audit currently warns and ignores them)?
- **Anchors:** the version switch (the same switch that produced the
  1.50-vs-1.60 `baseoffset` boundary, §3 of the gaps doc).
- **Closed looks like:** the field list with VAs, or a statement that 6.0.540
  writes at most `1.80` and the warning is the correct terminal behaviour.
- **Answer:** `0x100a4800` in `XDFEditor.dll` requires the root tag
  `XDFFORMAT`, parses `version` with `atof` into document+0x38, and compares it
  with **1.9f** (`0x100c7db8`); `jbe` accepts and sets document+0x34 = 1, above
  that the load **fails** with `0x80004005` and "XDF was created with newer
  version of the software." (`0x100c5994`). Every other version branch in the
  image is a *legacy* fixup (1.2, 1.5, 1.6), so nothing is added for newer
  files — the audit's warning was right about the fields and wrong about the
  ceiling. `tunerpro.xdf_version_supported()` implements the rule.

### Q8 — the plug-in factory ABI — **closed**

- **Question:** does TunerPro's plug-in host actually load modules through
  `TPCreatePlugin`/`TPReleasePlugin`, with what signatures and calling
  convention — or is the pair absent from 6.0.540?
- **Answer:** both names are present in `TunerPro.exe` (RT, `.text` vsize
  `0x1cae27`) and both are resolved through the `GetProcAddress` thunk at
  `[0x5cc238]` inside the factory at `0x4e3c40` (`0x4e3c76`, `0x4e3c7e`); the
  module is loaded through the sibling thunk at `[0x5cc234]`.
  `TPCreatePlugin` is called with **no arguments** (`0x4e3cac`, `call ecx`), and
  the host keeps the returned object at context `+0x214`, the release pointer at
  `+0x210`, the module handle at `+0x208` and the create pointer at `+0x20C`.
- **Consequence for `has_tp_factory_abi`:** the pair *is* used by 6.0.540, and
  no plug-in in the vendored pack exports it — because it is the host's generic
  plug-in path, not the checksum path. The checksum plug-in is loaded by path
  and driven through the five `MMCS*`/`MMMH` exports instead (`0x506740`+,
  names at `0x5d73c4`–`0x5d7430`). The test pins the exported-name behaviour of
  the inspector; the host fact is recorded here and in §12 of the gaps doc.

### Q9 — the non-debug half of `MMCSGetChecksumInfo` — **closed**

- **Question:** what struct does the host read back for its verdict (the
  half §11 of the gaps doc did not transcribe), and which fields feed
  "checksum ok"?
- **Answer, from both sides of the interface:**
  - **`MMCSGetChecksumPluginInfo`** (stock DLL `0x10001010`; host slot `+0x4D0`,
    size pre-written at `0x5062c1`) fills the `0x2C4` struct: `[0] = 0x2C4`,
    `+4 = 1` (interface version), `+8` = 16-byte GUID via
    `UuidFromStringA("910A3CF2-FCBB-4CC0-B3F6-1F0D724E7607")`, `+0x18 = 3`
    (calculator count), then the identity strings (`1.0.0`, author, product,
    description).
  - **The host's binding test** (`0x5068b4`–`0x5068d2`) sets `esi = 0xC` and
    compares dwords while `esi` stays non-negative, which is **four** dwords
    from `+8` on both buffers — i.e. the whole GUID. This supersedes the earlier
    "12 dwords" reading, which mistook the byte counter for a count of dwords.
    A definition is bound to a plug-in by `pluginmoduleid`, and nothing but the
    GUID decides it.
  - **`MMCSGetChecksumInfo`** (stock DLL `0x10001140`, host slot `+0x4D4`)
    consumes the `0x24C` struct: it checks `[0] == 0x24C`, then fills name at
    `+4` (≤0x32), description at `+0x36` (≤0x200), type id at `+0x236` (≤0xF)
    and clears `+0x248`. That is the non-debug half: it is descriptive text plus
    a type id, not a verdict — the "ok" of a checksum comes from
    `MMCSCalculateChecksum`'s stored-field comparison, which is the arithmetic
    settled in §12 of the gaps doc.
- **Pinned by:** `TP_CHECKSUM_PLUGIN_INFO`, `TP_CHECKSUM_INFO_FIELDS` and the
  existing struct sizes in `tests/test_tunerpro_plugins.py`.

### Remaining after round 12

| question | state |
| --- | --- |
| Q1 SUM1.0 arithmetic | closed (§12) |
| Q2 `calculationmethod` | closed: it is the calculator index (0..count-1, plug-in-enforced); the earlier detect/calculate/confirm enum is retracted |
| Q3 `<XDFTABLE flags>` | closed as a scoped negative (§13) |
| Q4 float bit | closed: neither bit is implemented by 6.0.540 (writer copies verbatim; `0x10000` never tested; `0x08` hits are library code) |
| Q5 missing `mmedaddress` | closed (§13) |
| Q6 axis vs legend | partial: 3218 of 13344 axes carry an `<embedinfo>` link (2926 type 3, 292 type 1); no axis nests a table; the UI preference is unproven, so the divergence may be wider than the 74 warning count |
| Q7 version ceiling | closed (§13) |
| Q8 factory ABI | closed (§12) |
| Q9 plug-in identity | closed: the match is the 16-byte GUID at +8 |

### Q10 — behavioural only, owner-approved run required (optional)

Editor `min`/`max` clamping (§8's recorded non-answer) and the axis/legend
preference as *observed* behaviour cannot be settled by static reading if the
code path stays opaque. These stay open until the owner approves a labelled
observation run of TunerPro on a synthetic XDF; the approval, the run, and
the observation are recorded as `[V] from an owner-approved run` and never
mingle with static findings.

## 6. Method (order of operations)

1. Receive the installer(s); verify SHA-256 prefixes (§2); record full hashes.
2. Extract with innoextract (recipe: `_reference/EXE-RE-REPORT.md` §6).
3. Inventory the payload; diff Free vs RT's 4 differing files; identify which
   file carries the XDF writer/reader (known VAs `0x589890`/`0x590d79`/
   `0x590e2f` anchor the search).
4. For each question: start from the string/VA anchors in §5, disassemble
   outward, transcribe with VAs. Use `objdump -d` sweeps; for string xrefs
   decode `mov $imm` targets in Python over the mapped image (the PE VA→file
   offset rule: subtract the image base; see the pitfalls recorded in
   `docs/GUZZIDIAG_BINARY_ANALYSIS.md`).
5. Cross-check every reading against the library census (128 definitions) —
   §3 rule 5.
6. Land the findings (§7), then run the gates (§8).
7. Anything you could not close goes back on the unknowns list with the
   reason and the sweep scope — the gaps doc's final section is the contract.

## 7. Deliverables and landing spots

| Question | Where it lands |
| --- | --- |
| Q1–Q9 findings | `docs/TUNERPRO_GAPS.md` — resolve §6 / §11 bullets in place, rewrite "Unknowns, stated" to keep only what survived; every claim VA-cited |
| Row verdict | `docs/REVERSE_ENGINEERING_TARGETS.md` — the TunerPro row's "Where recorded as unknown" cell (mirror the "**Settled (static)**" pattern used for the reader and writer rows) |
| Q1 semantics (confirmed) | `guzzionboard/tunerpro.py::calculate_sum10` + new `verify_sum10`, with `TP_CHECKSUM_MODES`/`_STRUCT_FIELDS`/`_HRESULTS` and the three struct sizes; docstring and `VALIDATION` updated in the same change; hand-computed vectors in `tests/test_tunerpro_plugins.py` |
| Q8/Q9 | same test file — the ABI constants pin; Q8's host facts land in `docs/TUNERPRO_GAPS.md` §12, Q9's struct/GUID facts in §11 (`TP_CHECKSUM_PLUGIN_INFO`, `TP_CHECKSUM_INFO_FIELDS`, `TP_PLUGIN_HANDSHAKE`) |
| The installers themselves | `scripts/extract_inno7_installer.py` (stdlib-only Inno 7.x reader, SHA-256 per file) + `tests/test_inno7_extract.py` |
| Checksum contract impact | `docs/CHECKSUM_PLUGINS.md` — the SUM1.0 paragraphs (lines ~90–96) must match the new state |
| Provenance | full installer SHAs + payload file hashes + extraction command in `_reference/EXE-RE-REPORT.md` (append a session section) or an `expanded-provenance.json` entry — **not** the installers themselves |
| New verifier (optional) | any new `reports/marelli-security/verify_*.py` must be registered in `run_verification.py`'s `PAIRS` **and** `verify_documented_counts.py`'s exact-count assertion updated in the same change — the audit fails on either omission, by design |
| User-visible summary | `CHANGELOG.md` under `[Unreleased]` if any finding changes behaviour or retires a documented unknown |

## 8. Gates — all must be green before you call it done

```bash
.venv/bin/python reports/marelli-security/run_verification.py /home/user/GuzziOnBoard
.venv/bin/python scripts/build_marelli_evidence.py          # after ANY doc/CHANGELOG edit, BEFORE pytest
.venv/bin/python -m pytest -q -n auto --dist loadfile
.venv/bin/ruff check .
.venv/bin/python scripts/build_demo_data.py --check
```

A doc edit without the evidence rebuild fails pytest on a stale bundle — that
failure mode has already cost one red CI run; do not re-diagnose it.

## 9. Stop conditions — honest failure is a deliverable

- An anchor that does not exist: record the negative **with its scope**
  (whole binary vs window), never widen a window-limited result.
- A question whose answer would require executing TunerPro or an ECU: leave
  it open, state exactly what approval or artefact it needs.
- No speculative bit tables, no "probably", no values invented to complete a
  set. If the enum cannot be completed from bytes, the unknowns list keeps it.
- Nothing in this assignment may add flashing, transport, or live-session
  behaviour to this application. The recovered facts inform whether *TunerPro*
  would accept a file; they do not make this app write to an ECU.
