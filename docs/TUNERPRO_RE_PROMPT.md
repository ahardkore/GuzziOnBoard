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
  DLLs in vendored `MTX-TPPlugins_Pack_u1J2.zip`; calculator-mode titles in
  string order = XDF `calculationmethod` 0..3 (detect-only / calculate /
  calculate+confirm / debug); HRESULTs `0x80070666`, `0x80070057`,
  `0x80070585`, `0x8007000D`, `0x8007007A`; struct sizes 708 (0x2C4) and 588
  (0x24C); debug log `c:\checksum.log` and its `| ## | DESCRIPTION | … |`
  row format. (`_reference/EXE-RE-REPORT.md` §3; pinned by
  `tests/test_tunerpro_plugins.py`.)
- **Honda XDF pin** `[R]`: `pluginmoduleid 49524f4e-504f-4e59-524b-000000000000`,
  data 0..0x3FFFF, store size 8 bits, store address 0x3FFF8,
  `<calculationmethod>0x0</calculationmethod>` — the only definition in the
  library that declares one.
- **What `guzzionboard/tunerpro.py` deliberately does NOT claim:** SUM1.0's
  stored-field exclusion and byte order; `TPCreatePlugin`/`TPReleasePlugin`
  semantics (`has_tp_factory_abi` is an assertion with no in-tree example).
  `calculate_sum10(image, start, end, size_bits=16)` accumulates and masks —
  nothing more, by design.

## 5. The open questions (the assignment)

Ordered by what they unlock. For each: current state, how to close it, and
what "closed" looks like.

### Q1 — SUM1.0 stored-field semantics (the big one)

- **Question:** when TunerPro's built-in `SUM1.0` calculator computes over
  `[datastart, dataend]` with a stored field at `storeaddress`, is the stored
  field **excluded from its own sum**, and in **what byte order** are the
  summed words and the stored field read?
- **Why it matters:** this is the entire remaining distance between
  `calculate_sum10` (accumulate step only) and a checksum provider that can
  verify a definition's own stored field. `docs/CHECKSUM_PLUGINS.md` says so
  in as many words; `guzzionboard/tunerpro.py`'s module docstring refuses to
  claim it.
- **Anchors:** the string `SUM1.0` in the TunerPro payload (xref → the
  calculator); `calculationmethod` / `XDFCHECKSUM` reader path; the debug-log
  templates already recovered (`32bit sum … %6X + %6X`) show the host printing
  computed vs stored — the code that produces those two numbers is the target.
- **Closed looks like:** byte order + self-exclusion (or the exclusion range)
  stated with VAs, consistent with the Honda pin (a 16-bit LE field near the
  region end), and one of: (a) `calculate_sum10` extended with the confirmed
  semantics **plus** a pinning test, or (b) an explicit written reason it
  still cannot be extended.

### Q2 — `<XDFCHECKSUM calculationmethod>`: the full enum and host behaviour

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

### Q3 — `<XDFTABLE flags>`: whole-binary sweep, then meaning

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

### Q4 — which float bit TunerPro writes

- **Question:** does the XDF writer ever emit `0x08` (MxT's reading) or
  `0x10000` (xdfbinext + romHEX14) in `mmedtypeflags`?
- **Known:** zero bundled items declare either bit; our parser accepts
  `0x10000` and refuses `0x08` loudly (§5 of the gaps doc).
- **Anchors:** the writer's type-flag emission (where `mmedtypeflags` is
  serialised) — the mask constant settles it.
- **Closed looks like:** the constant with its VA; the gaps doc's float-bit
  unknown replaced by that fact (keeping the refusal behaviour unless the
  fact contradicts it).

### Q5 — an item with no `mmedaddress`

- **Question:** what does TunerPro do with an item that declares no address
  — refuse, default to 0, or something else? (Round 3 refused to invent
  `0x0`.)
- **Anchors:** the reader's address-parse path and its null/absent branch.
- **Closed looks like:** the branch behaviour with VAs; our refusal text
  updated only if TunerPro's behaviour is recoverable and safe to mirror as a
  *diagnostic* (never as a silent default).

### Q6 — axis' own data vs linked legend on a dual-source axis

- **Question:** which source does TunerPro's read path prefer when an axis
  has both its own `EMBEDDEDDATA` and an `embedinfo` link whose legend data
  sits elsewhere (74 such axes in the library)?
- **Known:** RomRaider prefers the legend; we prefer the axis and record the
  divergence explicitly (§2 of the gaps doc) — the one deliberate divergence
  from an oracle in this repo.
- **Anchors:** the axis/legend resolution in the XDF reader.
- **Closed looks like:** TunerPro's preference with VAs; our payload note and
  the gaps doc updated to "confirmed divergence" or "correction" accordingly.

### Q7 — what a `1.90`-or-newer definition adds

- **Question:** which fields does the reader handle above format `1.80`
  (the audit currently warns and ignores them)?
- **Anchors:** the version switch (the same switch that produced the
  1.50-vs-1.60 `baseoffset` boundary, §3 of the gaps doc).
- **Closed looks like:** the field list with VAs, or a statement that 6.0.540
  writes at most `1.80` and the warning is the correct terminal behaviour.

### Q8 — the plug-in factory ABI (`TPCreatePlugin` / `TPReleasePlugin`)

- **Question:** does TunerPro's plug-in host actually load modules through
  that pair, with what signatures and calling convention — or is the pair
  absent from 6.0.540?
- **Known:** `has_tp_factory_abi` looks for the two names; no plug-in in the
  vendored pack exports them, so the assertion has no in-tree example and the
  test pins *that fact*.
- **Anchors:** host-side loader (string xref in the TunerPro payload); if
  absent, the negative must be a whole-binary export/string sweep with scope
  stated.
- **Closed looks like:** signatures + VAs, or a scoped absence that lets the
  test pin "not used by 6.0.540" instead of "no example".

### Q9 — the non-debug half of `MMCSGetChecksumInfo`

- **Question:** what struct does the host read back for its verdict (the
  half §11 of the gaps doc did not transcribe), and which fields feed
  "checksum ok"?
- **Known:** the debug half (log path, row format, 15 ME7 rows) `[V]`.
- **Anchors:** `MMCSGetChecksumInfo` in the plug-in pack (all eleven DLLs)
  and its host-side consumer in the TunerPro payload.
- **Closed looks like:** struct layout in order with VAs, sizes cross-checked
  against the 708/588 pre-checks, pinned alongside the existing ABI tests.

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
| Q1 semantics (only if confirmed) | `guzzionboard/tunerpro.py::calculate_sum10` — extend **only** with the confirmed parameters; its docstring and `VALIDATION` text must stop saying "unconfirmed" at the same time; pin in `tests/test_tunerpro_plugins.py` |
| Q8/Q9 | same test file — the factory-absence pin and the ABI struct pins |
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
