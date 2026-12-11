# Tuning, per motorcycle: what is editable, what blocks the flash, and how to build a tune

GuzziOnBoard can edit a calibration image offline for twelve of the nineteen makes
its catalog maps - 130 bundled definitions, 4,461 tables, a complete render/edit/
diff/build stack - and it can prove the resulting file's checksum for the families
whose checksum lives *in* the image. It cannot program any of those ECUs, and this
document exists mainly to keep those two sentences from being read as one.

The 2026-12-08 public-research audits
([index](../README.md#brand-public-research-audits-dated-2026-12-08-research-only))
examined the brands this project had no definitions for. For each - Harley-Davidson,
Kawasaki, Yamaha, Suzuki, Triumph - they found diagnostic protocols, passive
telemetry and identity, and concluded the public record does **not** establish a map
layout or a certifiable checksum. So there is no Harley fuel table here, and this
document says that on the first page rather than on the eleventh.

## The readiness view

`GET /api/tune/readiness` (or `python3 scripts/tune_bench.py readiness --verbose`)
joins three things that had no single join before:

| Join | Source | Answers |
| --- | --- | --- |
| make → ECU profiles | `catalog/vehicles.json`, `catalog/ecus/*.json` | which family a bike is |
| profile → definition | `xdfs/catalog.json` (`family`, `used_by`) | which tables can be named |
| profile → checksum | `guzzionboard/ecu_image_checksums.py` | which edited images can be certified |

Each profile is reported as five ordered stages, and the first stage that is not
`satisfied` is the answer to "why can't I tune this one":

| Stage | `available`/`open` means | Otherwise |
| --- | --- | --- |
| `definition` | the family has bundled tables | `missing`: no definition ships |
| `image` | a memory read is admitted (`read`) or a file is used (`file-only`) | never blocked; provenance is weaker without a read |
| `edit` | named tables can be rendered, edited and diffed | `unavailable`: nothing to name a table with |
| `checksum` | a shipped provider claims the checksum the definitions declare (`available`, `route: provider`), an algorithm is implemented for the family (`available`, `route: in-image`), or the value is program-frame only (`report-only`) | `unavailable` |
| `flash` | the catalog's write gate is open (**currently never**) | `blocked`, with the catalog's own reason |

Two facts the report states out loud:

- **`flash_open: 0`.** Every family's `memory.write_supported` is `false`, and the
  endpoint reports that from the catalog rather than from a hardcoded constant -
  if a family's gate is ever opened, this table changes by itself.
- **Thirteen definitions are orphans.** The Buell `BUExxD`/`B3RxD` research
  adaptations ship and their DDFI tool chain is implemented, but
  `catalog/vehicles.json` maps no Buell vehicle, so there is no profile to attach a
  read or write gate to. They are reported under `orphan_definitions` rather than
  filed under another make.

Definitions are scoped by the archive's own `used_by` list: one 5AM layout is
published for Ducati, Aprilia, Moto Guzzi, Gilera and Moto Morini, so a make-by-make
view that ignored `used_by` would say "Moto Guzzi: 32 definitions" and count Ducati
files.

## The guided workflow

Five steps, each carrying the previous one's hashes, over `POST /api/tune/*` or the
`tune_bench.py` commands below. The order is enforced by the server, not by the UI:

```text
POST /api/tune/sessions     {make, profile}          -> session_id
POST /api/tune/definition   {session_id, definition} -> exact XDF bytes + SHA-256
POST /api/tune/source       {session_id, path}       -> image SHA-256, address base
POST /api/tune/log-suggestions {session_id, table, rows, channels} -> proposals
POST /api/tune/edits        {session_id, changes}    -> reviewed plan SHA-256
POST /api/tune/finalize     {session_id, ...}        -> tune file + manifest
```

### Starting from a log instead of intuition

`POST /api/tune/log-suggestions` bins an offline wideband log against **one table
of the session's own pinned definition**, rendered against the session's own hashed
image. It returns the cells it binned, the samples it skipped and why, and a
candidate edit per cell whose measured/target AFR ratio is outside the raw step
the calibration can actually store.

It stages nothing. `session.changes` stays empty, the plan hash does not move, and
the response says `review_only: true`, `writes_file: false`, `accepted: 0`. The
candidate becomes an edit only when a person names `row:col` and sends those cells
to `/api/tune/edits` - after which the plan is the ordinary plan, reviewed and
hashed exactly like a hand-typed change. There is no "accept all".

A correction smaller than one raw step is reported but not offered
(`offerable: false` with `offer_note`): applying it would either round back to the
stored value and be refused as unchanged, or land somewhere the reviewer was never
shown. On the bundled 7SM fuel table the step is 1 raw unit per 0.1 displayed, so
a 0.05% AFR error is simply below what the calibration stores.

The same code path answers `scripts/tune_bench.py suggest`, which reads a JSON
array or a headed CSV export:

```bash
python3 scripts/tune_bench.py suggest --plan plan.json --table "Ignition Main" \
    --log run.csv --x rpm --y map --measured wideband --target target \
    --time time --wideband-delay-ms 120 --max-correction 6 \
    --out suggestions.json
python3 scripts/tune_bench.py build --plan plan.json \
    --from-suggestions suggestions.json --accept 1:2,1:3 --yes
```

`--accept` is required and each cell must exist in the suggestions file; anything
else is refused by name with the cells that were offered. The recommendation
evidence is then recorded as `mode: afr-log` with the accepted-versus-declined
counts in the rationale, so the manifest says where the numbers came from.

What each step refuses, and why it matters:

- a `profile` the readiness view does not route that make to (a Kawasaki profile
  under Moto Guzzi), or a make with no definition at all, with the blocker quoted;
- a definition from another make that happens to share the ECU family - the case
  where a wrong chooser silently relabels every table in a dump;
- edits before a source image, a source before a definition, a build before a
  review (`"review the edits before building"`);
- a build whose `expected_plan_sha256` no longer matches, i.e. a plan reviewed
  against different bytes;
- a build without the exact liability acknowledgement, which is still
  `TUNING_ACKNOWLEDGEMENT` in `guzzionboard/tuning.py` - the workflow never
  replaces or weakens it.

Nothing in the session writes to a motorcycle. `finalize` calls the same
`build_tune()` the map builder uses, so it inherits the evidence requirement, the
non-base-source opt-in and the "source is never overwritten" rule.

## Checksums: three routes, decided by the definition and the family

`prepare_tune()` refuses a checksum provider when the XDF declares no checksum, and
requires one when it does. Which route applies is a fact about the definition, not a
preference, and the workflow resolves it in one place (`_provider_for_declared`)
so review and build cannot disagree:

1. **Declared checksum, shipped provider.** Nine Honda Keihin definitions declare
   their checksum by name, and nine hash-scoped providers claim exactly those
   names (`honda-cbr1000rr-2012-us-a01-v1`, `honda-cb500-mgz-a03-v1`,
   `honda-cbr1000rr-mel-v1`, `honda-cb500-mjw-v1`, `honda-crf110f-kyk-d12-v1`,
   `honda-msx125-k26-{911,b13,c31}-v1`, `honda-z125m-k0f-a01-v1`). The provider is
   passed as an ordinary `ChecksumProvider`, so the build gate is satisfied by the
   supported path - and it refuses any image that is not the pinned original. A
   declaration no shipped provider claims is still refused at the gate.
2. **Undeclared checksum, implemented family.** The provider slot stays empty (a
   provider for an undeclared checksum is the "unscoped plugin write" the gate
   refuses). The built file is then *verified*; a mismatch is reported with
   `repair_available: true`, and only an explicit `apply_checksum_repair` writes the
   repaired bytes - as a separate file, with both hashes recorded.
3. **Undeclared checksum, program-frame value.** 5AM, 59M and MIU G3 hold the value
   in the `31 01` frame, so there is nothing on disk to verify and the stage reports
   `report-only`.

Readiness answers the same question per definition: a profile whose files name a
provider reports `available` with `route: provider` and the provider id, instead of
the old `unavailable` verdict from a by-family table that could not express them.

A checksum that verifies is a fact about a local file. It is not an ECU's
acceptance, a signature, or permission to flash; every payload says so.

To make route 2 possible the checksum spans in
`guzzionboard/ecu_image_checksums.py` now cover the families that store their value:
`marelli_7sm` (sum + complement pair), `marelli_15x` (the correction word; the target
is a constant the writer compares against, never a value it sets) and
`continental_m3c` (the CRC-16 word). An edit *inside* a checksum field is still
refused, so a repair can never paper over an operator's change to the checksum.

## The review checklist in the package

A build is a **package**, not a file: the tune, its manifest, the checksum-repaired
copy when one was requested, and a review checklist written beside them as
`<name>-review-checklist.json` and `.md`. The manifest proves the arithmetic -
source, definition, plan and output hashes. The checklist answers the other
question, what is still unfinished, and its items are facts about *that* build:

| Item | Verified when | Why it can stay open |
| --- | --- | --- |
| reviewed diff | the plan was previewed | a hash is not a reading |
| evidence | the manifest carries an inspectable recommendation | traceable is not endorsed |
| checksum | the built file (or the repaired copy) verifies | arithmetic is not fitment |
| measurement | the operator explicitly states they measured it — recorded as their statement, with no measurement file attached | an unmeasured correction is a hypothesis |
| source identity | never, by a build | which ECU a dump came from is an identity claim |
| definition fitment | never, by a build | a definition matches family and size, not software |
| programming path | never, in this build | the catalog's write gate is closed; the item quotes the catalog's own reason |
| recovery | never | no recovery sequence or bench-confirmed admission exists |

Only items the build actually proves are ticked. `finalize` takes `measured` (the
operator's statement) and `reviewed_diff`, and nothing else: there is no request
field that can tick source identity, fitment, the programming path or recovery.
The scratch number is in `status.built.review_open`, so the page can say
"5 of 8 open" without re-reading the file.

## The workstation panel

The same five steps are a card in **Firmware → Maps**: *Guided tune workflow*.
It opens by stating the readiness numbers, then shows the stepper. The stepper's
rules live in `web/tune-workflow.js`, not in the DOM, so the page and the tests
read the same answer:

- exactly one step is `current`, and only when every earlier step is complete in
  the payload the page actually received - a stale or hand-edited `status` cannot
  light up a button the server would refuse;
- the build view carries the review: every changed cell with its before and after
  value, the plan hash, and whether the value was quantised to the step the
  definition can store;
- the acknowledgement is compared locally before the request, because a near-miss
  is the most likely wasted click in the flow;
- a finished session shows the file, its hashes and the checksum verdict, and
  says in that card that nothing was written to a motorcycle.

The log step takes a CSV or JSON file chosen with a file picker - the browser
cannot read a path on its own, and the panel does not pretend it can. Ticked
proposals are staged through `/api/tune/edits` exactly as typed ones are.

Pinned by `tests/test_tune_workflow_ui.py` (13 rules, no browser needed) and
`tests/browser/tune-workflow.spec.mjs` (the panel in Chromium against the hosted
demo, where the workflow routes are refused by design).

## The scriptable bench

```bash
python3 scripts/tune_bench.py readiness --verbose        # what can be tuned, and why not
python3 scripts/tune_bench.py gaps                       # makes with no definition
python3 scripts/tune_bench.py steps --make "Moto Guzzi" --profile 7sm
python3 scripts/tune_bench.py example --make "Moto Guzzi" --profile 7sm \
    --definition 7SM_MotoGuzzi_1400_EURO4_V1.04.xdf --image stock.bin > plan.json
python3 scripts/tune_bench.py build --plan plan.json             # prints the reviewed plan
python3 scripts/tune_bench.py build --plan plan.json --yes       # writes the tune file
```

`suggest` turns a log into review-only proposals; `build --from-suggestions
--accept` builds only the cells a reviewer named. `build` without `--yes` is a dry
run: it prints the plan hash, the source hash, the output hash and the
acknowledgement, and writes nothing. `--yes` is the confirmation
step, not a bypass - the acknowledgement still has to match exactly in the code path
that builds.

## Authoring a definition for a make that has none

Seven makes have profiles and vehicle mappings but no definition:
Harley-Davidson (170 models), Kawasaki (46), Yamaha (21), Suzuki (13), Vespa (6),
Royal Enfield (3) and Triumph (2). `definition_authoring` provides the two honest
tools for closing that gap and deliberately not the third:

**Kawasaki is the one brand where the gap is partially closed, and only for one
family.** Its Denso SuperH/M32R era states its own table boundaries in a map
lookup table, which `guzzionboard/denso_lookup.py` reads
(`tune_bench.py denso` / `define`) - so a dump of that family reaches an authored
definition without anyone inventing an address. Its RH850, Mitsubishi and Keihin
families do not, and its families are enumerated in
[Kawasaki ECU families](KAWASAKI_ECU_FAMILIES.md) rather than being averaged into
one number.

- **`screen_image()` / `POST /api/tune/definitions/screen`** lists the regions of a
  dump with table-like entropy and the shapes that would fit them. It reports
  `start`, `end`, `entropy` and candidate `(rows, cols, element_bytes)` - and never
  a title. A region is consistency evidence, not a table identity, and no auditor
  found one.
- **`build_definition()` / `POST /api/tune/definitions/build`** writes a valid
  XDF 1.60 file - but only when every table carries an `address`, `rows`, `cols`,
  `element_bytes` and a `source` of at least a sentence, plus a definition-level
  provenance statement. The output is written to `~/.guzzionboard/authored-xdfs`,
  labelled `authored-not-reviewed`, and is never added to the bundled library by
  the API. The map library and the tune panel read that directory as a second user
  source, so an authored definition is reachable without a copy step - and it
  carries `authored: true` / `review_status: "authored-not-reviewed"` in every
  listing, a marker in its description that survives being copied out of the
  directory, and an explicit "(authored, not reviewed)" label in the choosers.
  Reachable is not endorsed: nothing authored this way is counted among the
  bundled definitions or treated as fitment evidence.
- **An authored definition closes the gap it was written for.** The readiness
  report tells an operator with no definition to "author one from an attributable
  dump", so a file produced that way has to be usable or the advice is a loop.
  Record the profile when you author it (`"profile": "kawasaki_er6n_2006"` in the
  build payload, written into the file as `AUTHORED FOR PROFILE:`), and that
  profile's `definition` stage changes from `missing` to **`authored-only`** -
  never `available` - with the file listed under `authored_definitions` and the
  edit stage marked `authored_only: true`. Because such a file declares no
  checksum, nothing certifies the result: the next blocker becomes `checksum` and
  the review checklist leaves it open. The make becomes both `startable` and
  `tunable_now`, and reports the family under `authored_only_families`; the
  summary counts it under `editable_on_authored_only`, so a reader can tell
  "editable because this machine authored a file" from "editable from the
  bundled library" without diffing the counts. Without a recorded profile the file is
  matched by the definition family in its filename, which only works for a
  family the catalog already knows.
- **It does not invent addresses.** That is the third thing, and it is absent on
  purpose: a fabricated address renders plausible numbers from whatever bytes sit
  there, which is worse than an empty library.

**Closing the loop from a shell.** `tune_bench.py gaps` names the makes with no
definition, and the two commands beside it are what an operator does next:

- `screen --image dump.bin` lists regions with table-like structure, their
  entropy and the shapes that would fit them - and never a title, because a
  region is consistency evidence, not a table identity.
- `author --payload authored.json [--profile <profile>] [--yes]` writes the
  definition, dry-running unless `--yes`. Naming the profile is what turns that
  profile's `definition` stage into `authored-only`; the checksum stage still
  blocks, and `steps` lists the file under `authored_definitions` rather than
  among the shipped ones.

Covered by `tests/test_tune_readiness.py`, including the refusals: an unattributed
table, a two-word "source", a definition with no provenance, an expired session, a
stale plan hash, a missing acknowledgement, a log analysed before an image is
loaded, and a cell accepted that the log never proposed.

## What is still missing

| Gap | Consequence |
| --- | --- |
| No definition for 7 makes | no tables to edit, whatever the protocol supports |
| 13 Buell definitions with no vehicle mapping | edit path exists, no catalog gate to report against |
| No read for most families | an image must come from elsewhere and carries no workspace provenance |
| No in-image checksum implementation for 5AM/59M/MIU G3 | the value travels in the 31 01 frame; a tune file cannot be certified here |
| Write gate closed everywhere | nothing here flashes; see [programming](PROGRAMMING.md) and [physical validation](PHYSICAL_VALIDATION.md) |
