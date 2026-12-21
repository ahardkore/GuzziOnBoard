## [Unreleased]

## [0.5.0]

### Added

- **Local physical-write authorization policy.** Permits physical-write code and
  acknowledgement gates, with physical use conditional on explicit end-user risk
  acceptance and existing runtime safeguards. Removes the obsolete blanket
  contributor requirement for prior local bench validation; no writer is
  automatically enabled and no hardware-validation claim is added.

- **Offline definitions for Suzuki GSX-R1000 32990-48L00 and Yamaha Aerox 155.**
  These recovered files are unreviewed, separate from the bundled XDF catalog,
  and selectable in the guided workflow. Readiness includes KTM and reports
  table conflicts. A separate Triumph Keihin reader decodes raw fuel and
  ignition tables offline. No ECU write path was enabled.

- **Offline frame checksum comparison and Biketune research review.** Compare a
  selected byte range using sum-8, XOR or CRC-8/SAE-J1850 without ECU I/O. The
  imported research is unverified and its CAN flow-control/K-line conflation is
  corrected in `docs/BIKETUNE_PATCH_INTEGRATION.md`. No vehicle support, coding,
  image-checksum provider or flash path was enabled on these strings alone.

- **A Ducati 900 SS definition and a fuller Buell BUEIA definition, both from the
  same unlicensed GitHub mirror - bundled on the owner's direction.** The policy
  for this is now stated rather than inferred: an upstream repository that
  declares no license is treated as open source here, which is the opposite of
  the usual convention, so it is written down in
  `docs/EXTERNAL_MOTORCYCLE_RESEARCH.md` and `docs/BUELL_DDFI_RESEARCH.md` where
  the two files were previously recorded as deliberately not imported. Author
  attribution (`916 RS` for the Ducati, Gunter Baumann / EcmSpy for the Buell) is
  retained in `PROVENANCE.json` and in each definition's label.

  The Buell file needed two recorded repairs before it would parse: fifteen
  malformed `<max>V</min>` closers, and a missing `</XDFFORMAT>` - the published
  copy is truncated. Both are listed in `PROVENANCE.json` along with the upstream
  hash, so the shipped bytes can always be traced back to what the mirror served.
  It carries 15 named tables at the same `0x1E6`/`0x206` map pair the bundled
  BUEIA research definition uses, so it is the same EEPROM layout, four maps
  instead of four unnamed ones. It is marked research-only like the other
  thirteen Buell definitions, because the profile's write path is closed.

  It is also the library's first `XDFFORMAT version="1.40"` file. That dialect
  declares its address shift as text, like `1.50`, and is now in
  `KNOWN_FORMAT_VERSIONS` with the audit test extended to it.

- **A Ducati 900 SS definition, from outside the archive this project vendors.**
  `guzzionboard/xdfs/ducati/Ducati_M15_3.xdf` - title "Ducati 900 SS M", author
  "916 RS", "For M 15 ECU" - comes from a GitHub TunerPro mirror whose own readme
  says its files were taken from the TunerPro website. It is the first bundled
  definition not sourced from the von-der-salierburg archive, so it earns its
  place on evidence rather than provenance: its tables sit at exactly this
  project's 15M addresses (`0xAF87`, `0xB027`) plus the `0x10000` base the
  128 KiB dumps use, and ScanST independently documents `IAW15M` covering
  "Ducati SSie 750-900". It renders 16 tables against a real 128 KiB 900 SS
  dump, with plausible fuel (37-44) and ignition (32-44 deg) values.

  `Ducati 900 SS` is now named by a definition - 21 Ducati models, 54 across the
  twelve editable makes - with no change to which families are editable, and no
  checksum claim attached to it. The 128 KiB dump is twice the size `marelli_15x`
  has been verified at and the rule does not reproduce its stored word, so that
  size stays unverified and flash stays closed.

### Fixed

- **Three Honda definitions declared a region size ten times too large, and the
  check ran backwards.** `38770-MEL.xdf` and `CBR1000RR_MEL_gob.xdf` write
  `size="0x262144"`; `38770-KYK-D12.xdf` and `CRF110F_KYK_D12_gob.xdf` write
  `0x65536`; `38770-MKE-DataSettings.xdf` writes `0x8192`. Those are decimal
  magnitudes under a hex prefix - 262144 decimal is `0x40000`, a 256 KiB PGM-FI
  calibration, not 2,498,884 bytes. The literal reading made
  `definition_matches_size` say **False for the real 256 KiB MEL image** and
  **True for a 2.5 MB file that does not exist**.

  The files stay byte-identical to the archive - `PROVENANCE.json` is the
  integrity contract and `test_vendored_xdfs_came_out_of_the_mirror_bytes_unchanged`
  enforces it - so the correction lives in `maps._size_int`. It is deliberately
  narrow: a size is reinterpreted only when the digits are decimal, read
  decimally give a power of two of at least 1 KiB, and differ from the literal.
  A genuine `0x100000` or `0xC0000` is returned untouched, and a test scans the
  whole bundled library to assert the correction fires on exactly those five
  files and no others.

### Added

- **A definition's stated applicability is now read, as its own tier.** A
  definition's `<description>` sometimes says outright what the file fits - the
  5AM that reads "For 5am Ducati monster S2r, with one Lambda", the Morini file's
  "Moto Morini Corsaro 1200", the 15M's "MG Quota 1100 ES". Those tables will
  open against those bikes, but the files are family layouts rather than those
  calibrations, so they are reported as **4 models covered by applicability
  only** and kept strictly out of the 53 named ones. The report, the per-make
  rows and `tune_bench readiness` carry both numbers.

  Reading prose needed a rule that was then removed. Letting a statement omit a
  displacement - the archive writes "Norge GT 8V" for the catalog's "Norge 1200
  GT 8V" - read well and credited `Monster 1000 S` to a **Monster S4** file and
  `ST4 S` to an **ST3 S** file, on one shared short word. A false "you can open
  this" is worse than a missed one, so exact naming is required; tests pin both
  the three real matches and the three rejected ones.

- **"Editable" now says how many bikes a definition actually names.** The
  readiness report counted every model routed to an editable profile as covered.
  That read as "50 Moto Guzzi models are editable on 5AM" when the archive's three
  5AM definitions name none of them by model, and as "109 Honda models" when the
  twelve PGM-FI definitions name sixteen. It now reports both numbers -
  **277 models routed to an editable family, 53 named by a shipped definition** -
  in the API payload, the summary line and every per-make row of `tune_bench
  readiness`. Matching is by whole atom against a definition's own
  `label`/`used_by` text, so `CB500X` is not credited to a file written for
  `CB500F`, and it is coverage-first - the model's whole name must fit inside one
  label - because the archive names a series (`V7 III`) where the catalog lists
  trims (`V7 III Stone`). Archive spellings that differ from the catalog's
  (`MTS1000`, `S2-800R`, `SC1000`) are explicit `MODEL_ALIASES` entries, each
  exercised by a bundled file and pinned by a test that fails on an unused alias.

  A make-less query now scans every make catalogued on a family. The 15M carries
  both Moto Guzzi and Ducati rows, and filtering the vehicle query on the ECU
  alone meant the Ducati `750 SS` was invisible from the Guzzi side while the
  definition naming it sat right there.

  This is a reporting fix, not a capability change: nothing became less editable,
  and `flash` stays closed. What it does is stop the summary from being read as a
  claim about specific motorcycles. The gap it exposes is the real one - most
  catalogued models sit on a family this build can certify but have no definition
  naming their calibration, which is a definition problem rather than a checksum
  problem and is now visible as its own number.

- **Two Aprilia 125s were catalogued on the wrong ECU family.** `RS4 125` and
  `SX 125` sat on `miu1` (device 0x50000) while the only definitions that name
  them are MIU G3 files of `0x80000` - so a tuner following the catalog would
  open a profile for hardware the bike does not have, and the definitions were
  unreachable from the models they were written for. Both move to `miug3` at
  `inferred` confidence: an ECU/vehicle type list and a tuning vendor's map list
  independently give the RS4 125 as Magneti Marelli MIU G3 32M3G1, and the two
  bundled RS4 definitions (22 and 89 tables, `0x80000` each) load clean. This is
  a reroute, not a blanket rule - the same sources put Aprilia's Scarabeo 125 on
  MIU1, and Aprilia remains catalogued on both families. `SR Max 300` stays on
  `miu1`: the sources that name the unit there are for the 2022 MY.

- **Honda's PGM-FI family becomes editable offline, from a checksum recovered
  off public factory images.** `honda_pgmfi_research` had twelve bundled definitions
  and no checksum path, so the whole family - BeAT, Wave, Super Cub, PCX,
  Africa Twin, VFR1200, X-ADV, NC750 and 70 more - stopped at `edit`. Every one
  of those definitions declares nothing, so a checksum could only come from the
  family. It does: one byte at end-8 makes a Honda calibration's byte sum zero
  modulo 256. That geometry was already recorded in
  `docs/CHECKSUM_AND_DECODER_EVIDENCE.md` §2.5 for two models and never
  implemented. It is now `honda_keihin` in `ecu_image_checksums`, established on
  **50 of 52 public factory images spanning 25 part numbers and six sizes** (48
  KiB to 1 MiB), read from a GPL-3.0 repository and recorded by identity only in
  `catalog/honda_keihin_corpus.json` - no image is redistributed here.
  Three exceptions are recorded rather than smoothed away: one 1 MiB read sums
  to 201, the two 56 KiB reads are outside the rule's size table, and one
  256 KiB CRF450R carries no identity marker. **A size is not an identity** -
  256 KiB is a Bosch MSE8 block, 512 KiB an MIU G3 device and 1 MiB a Denso
  calibration (the two Hayabusa images in `docs/`), and a blank 0xFF image of
  any of those sizes sums to zero trivially. At those sizes the image must carry
  `MIKRTH` or a `38770-*` part string, so 48 of the 50 conforming images are
  certified and `repair_honda_keihin` returns anything else untouched rather
  than writing into someone else's calibration area. Verified end to end: a real
  `38770-MEL-A21` image renders all 66 tables, edits, builds, and certifies, with
  the built tune differing from the source in the edit and the single checksum
  byte. Honda's nine scoped provider families still certify through their own
  providers; the family table is only the fallback for definitions that declare
  nothing. Flash stays closed everywhere, as before.

### Fixed

- **"Every non-Guzzi row must be `inferred`" is no longer a rule.** It was
  scaffolding from the period when the identifier tables came from a Guzzi
  capture, and it conflated two claims: *how well this project knows an ECU
  family* and *which bikes carry it*. The catalog's own schema already said
  `confidence` is per mapping, independently of the ECU's own confidence. The
  test and the workstation note both enforced the other thing, and the note
  claimed "the identifier tables below were established on another make" even
  when the bike *was* a Moto Guzzi.
  Rows are now graded on their own evidence, in both directions: **22 rows
  across four makes rise to `documented`** where a part number pins the fitment
  (11 Ducatis - five on the 16M incl. the second-injector-stage 916/996, and
  six whose 5AM calibration the definition set names; 9 Hondas on eight
  `38770-*` profiles; the Hayabusa's `32920-15H*` pair; and the Buell XB9SX
  that XBTune names as its only hardware target). Rows documented in the
  catalog go **63 -> 85**. Meanwhile Guzzi rows on `15m`/`15rc`/`miug3`
  stay `inferred` because their fitment is not pinned, and are still demoted
  against a better family. The demotion itself is unchanged and now says what
  it actually knows: it fires on a confidence gap, never on a make, and it
  repeats the row's own caveat in the refusal. A Ducati 748 on the documented
  16M no longer claims to be *less* known than it is; a California on the
  5AM is still demoted, exactly as before. No capability, transport or gate
  moves - editable makes stay at 12 and flash stays closed everywhere.

- **Two BMW scooters were routed to an Aprilia / Moto Guzzi V-twin ECU.** The
  catalog had `BMW C 600 Sport` and `C 650 GT` (2012-15) on `7sm`, which is the
  Marelli unit Guzzi fits to the 1400 and V85 TT; BMW's C-series uses **MBC1**.
  The bundled `MBC1_BMW_C600_V1.01.xdf` names C600 / C650 / GS650 in its own
  description, and public ECU listings agree. Both rows now point at `mbc1` and
  are marked `inferred`, so they are read-only until a capture confirms them. This does not make BMW tunable - `mbc1` still
  blocks at `edit` because its checksum geometry is unpublished - it stops the
  catalog from sending C-series riders to a profile for a different engine.
- **Two bundled definition sets named a bike the catalog did not have.** The
  Gilera **GP 800** (2007-12, 839 cc, IAW 5AM) was covered only by a `GP 800`
  row already on `5am`, but the Ducati **Monster S4 916** (2001-02) - which two
  shipped 59M files are titled for, `Monster S4 2002 96508702B` and
  `Monster S4 28640191B` - had no row at all between the S4R (2003) and the
  air-cooled Monsters. It does now. Gilera also gains `miu1` as a third route
  (routed, no bundled definition, so it blocks at `definition` rather than
  pretending to be flashable). Vehicles **640 -> 641**, Ducati 49 -> 50 models,
  Gilera 5; summary counts unchanged at 12 editable makes.
- A new guard asserts that **all 128 bundled definitions are reachable** from
  the readiness report. An unreachable file is work nobody can open, and that is
  the failure mode the two rows above were part of.

### Added

- **Five Honda bikes that were already built could not be opened.** The
  `honda_cb500_mjw` (CBR500R / CB500F / CB500X 2017-18), `honda_crf110f_kyk`,
  `honda_msx125_k26_911` (Grom 2013-15), `honda_msx125_k26_sf` (Grom SF) and
  `honda_z125m_k0f` (Monkey 125) profiles each shipped a bundled definition, a
  declared checksum and a hash-scoped provider that claims it - and the existing
  tests already asserted each one reaches `edit: offline` with only `flash`
  blocking. No make was wired to any of them, so the catalogued bikes could not
  be started at all. Honda now routes to nine profiles instead of four; the
  capability was never missing, the join was. Profiles carrying a definition:
  **17 → 22**, routes **58 → 63**, editable families under Honda **3 → 8**.
  Two guards added: every profile a catalogued vehicle points at must be
  routed, and every Honda profile with a shipped provider must be reachable.

- **MIU1's calibration checksum, recovered from the writer that flashes it —
  and Vespa becomes a tunable make.** `IAWMIUWriter_V0.01.exe` had shipped in
  `vendor/guzzidiag/tools/` unread; it is now disassembled and the rule
  transcribed: a byte sum of `0x20000`–`0x4FFFD` carried in the `31 01` program
  frame (`0x40599b`–`0x4059d9`, bound at `0x4059a5`, `0x50000` device geometry at
  `0x4055ef`). Same shape as the MIU G3 rule one device size smaller, and the
  three "stop two bytes short of the region end" families now agree. It ships as
  `marelli_miu1`, report-only like `marelli_5x` and `marelli_miug3`: there is no
  stored field to compare against, so it reports the value a writer would send
  and never claims `ok`. Uniquely among the report-only families it can be
  **identified from bytes alone**, because the writer's upload magic is stamped
  at `0x1FFF8` — which it has to be, since `0x50000` is also a valid 5AM size.
  The `miu1` profile is routed to it, so Piaggio's Beverly / MP3 / X7 / X8 /
  Carnaby and Vespa's GTS 250 / GTV / LX are editable rather than blocked.
- **Vespa gets its definitions from files that name it.** Four bundled MIU G3
  files carry `IAW MIUG Vespa GTS300` in their own category text and one is
  titled `GTS300`; they were attributed to Piaggio only, so Vespa — six catalog
  models — had no definition and could not start. They now serve both makes
  (`catalog.json` `used_by`), Vespa gains `miu1` as a second route, and a test
  refuses any file attributed to Vespa that does not say "Vespa" in its own
  bytes. Makes editable offline: **11 → 12**, startable **13 → 14**, routes
  **39 → 58**, and `flash_open` stays **0**.

- **A checksum verdict now has three states, and the middle one is the honest
  one.** Harley-Davidson and Kawasaki were both reading `unavailable`, which
  conflated "a checksum exists and we have not implemented it" with "we have not
  looked at an image at all". Both are now recorded in
  `catalog/in_image_checksum.json` as `unimplemented` with **`images_checked: 0`**
  and a `basis` naming what evidences the field, and the checksum stage reports
  `route: recorded-unimplemented`. The validator refuses `absent` below two
  images, so "scanned nothing" cannot be promoted into "there is nothing" -
  mechanical, not a matter of intent.
- **Yamaha's MT checksum is now implemented, tested, and honestly labelled.** A
  public source registers the MT whole-image checksum (`sum(BE16 words)` equal to
  `0x5AA5` on 1 MiB images, `0xE81F` on the 896 KiB MT-07 2020) as *confirmed* on
  five named images; this project ports it and covers it with 11 tests where the
  family previously had none. Two real defects in the shipped port are fixed:
  `verify_yamaha_mt` compared the **stored word** against the target, so every
  valid image read as broken (the stored word is `target - sum(every other
  word)`; the verifier now reports `computed` and compares against that), and
  `repair_yamaha_mt` raised `KeyError` on an unknown size instead of refusing it.
  The family is recorded with `images_checked: 0` - upstream tested it, this
  project has never seen a Yamaha image - so its checksum stage reads `available`
  while its **edit** stage stays `unavailable`: a checksum without a definition
  is not a tunable bike.
- **Why the one public Delphi checksum does not transfer to Harley.** HUD ECU
  Hacker's author reverse-engineered the Delphi MT05 checksum by hand and
  documents that the Harley unit is a *different* ECU: same-looking case, a
  different processor (MC9S12XEP) and different firmware, which his tool cannot
  flash. So an MT05 algorithm is not evidence about a Harley calibration, and
  this project does not borrow it. Harley stays `unimplemented` with zero images
  scanned rather than being given a checksum it has not earned.
- **`tune_bench.py checksums`** prints every recorded verdict with its evidence
  and its limits - the `<empty>`-free answer to "which families did we actually
  scan for a checksum, and what did the scan find".

- **Buell is no longer an orphan, because its evidence improved.** The 13 Buell
  research definitions shipped against no catalog vehicle, so the readiness view
  counted them as orphans rather than inventing a fitment. The Buell pass
  established the two things the 2026-12-08 audit could not: the EEPROM page
  model (pages 1..N back to back, then page-0 bytes appended - last for BUEIB,
  first for BUE2D), and that **the hardware stores no in-image calibration
  checksum**. The scan tested every span of at least `0x40` bytes in two
  independent images for a stored byte or word sum in both conventions and both
  byte orders, filtered to geometries the two images share, and calibrated the
  result against same-size random data: **340 shared geometries for the real pair
  against 587 for noise**. XBTune's burn path verifies by re-reading, has no
  checksum step, and its only checksum is the frame XOR it documents as weak. So
  `buell_ddfi_eeprom` now exists, two inferred vehicle rows point at it, and the
  orphan list is empty.
- **`not-applicable` is now a checksum verdict, distinct from `unavailable`.** A
  family whose images carry no checksum needs nothing recomputed after an edit; a
  family whose images carry one this project has not implemented may reject the
  edit. `catalog/in_image_checksum.json` records the verdict with its evidence and
  limits, `guzzionboard/in_image_checksum.py` reruns the scan, and the validator
  refuses `absent` on fewer than two images or without stated limits. Buell is
  editable offline as a result; `flash` stays blocked, because no transport is
  implemented and a burn with nothing to verify can only be read back.
- **Orphans are computed, not listed.** `orphan_definitions()` used to read a
  hardcoded Buell entry, which would have kept reporting 13 orphans forever after
  they gained a profile and would have missed the next family that lost one. It
  now derives the answer from the join; a test removes the mapping and checks the
  report comes back.

- **Every changed byte between two images can be located, one site at a time.**
  `guzzionboard/changed_sites.py` and `scripts/tune_bench.py sites` group the
  differences into sites and label each as `calibration` (inside a table the
  descriptors declare), `erased-in-stock` (space the stock image leaves at `0xFF`)
  or `program` (everything else), printing the bytes either side of each change
  for a disassembler or a hex viewer. On the Hayabusa pair that is 27 sites: 0
  calibration, 6 erased-in-stock (1 800 bytes), 21 program (43 bytes). The report
  refuses to interpret what it prints - no instruction set, no function, no
  purpose - because an earlier revision of this project's own notes called four
  of those byte changes "SH-2 opcodes" and disassembling them shows they are not;
  that correction is now recorded in `docs/DYNOAI_AND_UPLOADS.md` and pinned by
  `tests/test_changed_sites.py`. Run and context bytes are kept separate, so
  nearby sites cannot make the same byte count twice.

- **Two unnamed research uploads in this repository are now identified, and one
  of them is not what its filename says.** `docs/STOCK ECU OPEN.bin` and
  `docs/Boost map ON Legacy.bin` both carry a Denso SuperH/M32R descriptor table
  - 311 descriptors at `0x530B8`, 266 of them 3-D, 204 269 cells - and both carry
  `32920-15H1*` / `32920-15H0` at `0x7D0F6`, which public parts listings place on
  the 2008-2020 Suzuki GSX1300R Hayabusa. New `scripts/tune_bench.py pair`
  classifies every changed byte against that table: the files differ in 1 843
  bytes and **none** of them is inside a declared calibration table - five
  2-byte opcode words and a 1 904-byte erased block at `0x55800` are what
  changed. The "boost" file is a code patch, so no XDF for this calibration
  would show the difference, and editing a table in one would not reproduce it.
  Pinned against the committed bytes in `tests/test_hayabusa_research_pair.py`,
  catalogued as `suzuki_hayabusa_gen2_research` (transport `none`, no
  capabilities), and documented in `docs/DENSO_DUMP_TO_DEFINITION.md` and
  `docs/DYNOAI_AND_UPLOADS.md`.
- **A descriptor table can now become an editable draft without inventing a
  name.** `guzzionboard/denso_draft.py` and `scripts/tune_bench.py draft` emit
  every ordered-axis descriptor as a real table: real addresses, real
  breakpoints read out of the image, raw scalings only, and titles that are the
  shape and the address rather than "fuel". The payload is
  `authored-not-reviewed`, `to_xdf()` refuses any stronger confidence, the XDF is
  audited with `xdf_audit` immediately after it is written, and nothing lands in
  the bundled library. `definition_authoring.render_definition()` is the new
  shared validator, so a draft that is only shown and a definition that is
  installed cannot disagree about what is legal.

- **A definition from outside the project can be judged before it is trusted.**
  `guzzionboard/xdf_audit.py` and `scripts/tune_bench.py audit` check a third-party
  XDF for the failures that matter: invented elements, an axis contradicting its
  own data, an extent no image has, and - when given an image - maps that render
  as one repeated value and a rev limiter outside 2 000-20 000 RPM. The verdict is
  `refused`, `structurally-plausible-with-warnings` or `structurally-plausible`;
  it never says "verified", because nothing in the file alone can prove a table is
  fuel. Written because the only public Kawasaki XDF source found
  (`kaivyy/ApexECUVault`) turned out to be fabricated - fifteen `.xdf` files, no
  `.bin` anywhere - and its ZX-6R definition renders 23.13 in all 256 cells of a
  uniform fill while placing a "hard cut rev limiter" at 23 130 RPM. The audit is
  how that was established in a rerunnable way instead of a paragraph of doubt.
  See `docs/XDF_AUDIT.md`.

- **Tuning readiness is now a per-motorcycle answer instead of a 13-brand
  library.** `/api/tune/readiness` joins the catalog, the bundled definitions and
  the shipped checksum implementations into five ordered stages per profile, and
  reports the first stage that blocks: `definition`, `image`, `edit`, `checksum`,
  `flash`. It states the two facts a library view hid - `flash_open: 0` for every
  family, taken from the catalog's own write gate, and thirteen Buell `BUExxD`
  research definitions that ship with **no** vehicle mapping in the catalog, now
  reported as orphans rather than filed under another make. Seven makes
  (Harley-Davidson, Kawasaki, Yamaha, Suzuki, Vespa, Royal Enfield, Triumph) are
  reported as having profiles and no definition, which is what the 2026-12-08
  audits found. Definitions are scoped by the archive's `used_by` list, so a
  make's count no longer includes another brand's files. See
  `docs/TUNING_PER_MOTORCYCLE.md`.
- **A guided offline workflow that cannot skip a step.** `POST /api/tune/sessions`
  then `definition`, `source`, `edits`, `finalize` carries the reviewed hashes
  between steps: it refuses a profile the make is not routed to, a definition
  from another make, edits before an image, a build before a review, a stale plan
  hash, and a build without the exact liability acknowledgement. `finalize` goes
  through the existing `build_tune()`, so the evidence gate and the
  non-base-source opt-in are unchanged, and nothing in it writes to a motorcycle.
- **Checksum certification for the families that store one.** `marelli_7sm`,
  `marelli_15x` and `continental_m3c` now declare their checksum spans, so an
  edited 7SM image is verified and - only on an explicit
  `apply_checksum_repair` - repaired into a **separate** file with both hashes
  recorded. An edit inside a checksum field is still refused. Every bundled XDF
  declares no checksum, so the provider is only passed when the definition
  declares one; otherwise the build runs unmodified and the result is verified
  afterwards, which is what the gate actually permits.
- **A tune can start from a log, and stops at the review.** `POST
  /api/tune/log-suggestions` bins an offline wideband log against one table of the
  session's own pinned definition and hashed image, and returns review-only
  proposals plus the cells it skipped. It stages nothing - no change, no plan hash
  move - and there is no "accept all": a person names `row:col`, those become the
  ordinary edits, and the plan is reviewed and hashed like any other. A
  correction smaller than one raw step is reported as `offerable: false` instead
  of producing an edit that would round back to the value already stored.
  `scripts/tune_bench.py suggest` reads a JSON or CSV log, and `build
  --from-suggestions --accept 1:2,1:3` builds exactly the accepted cells, with the
  evidence recorded as `mode: afr-log`.
- **The guided workflow is a panel, not just an API.** *Firmware → Maps → Guided
  tune workflow* walks definition → image → edits (including accepted log
  proposals) → review → build in the workstation, and states the readiness
  numbers before you start so an untunable bike is a fact on the first line
  instead of a dead end after three steps. The stepper's rules live in
  `web/tune-workflow.js`: a step is only `current` when every earlier step is
  complete in the payload the page received, so a stale `status` cannot unlock a
  button the server would refuse; the build view shows the named diff with each
  cell's before and after value and whether it was quantised; the liability
  acknowledgement is compared before the request; and a finished session says in
  the card that nothing was written to a motorcycle. Pinned by 13
  browser-free rules and a Chromium spec.
- **A build writes a review checklist, not just a tune file.** The manifest proves
  the hashes; `guzzionboard/tune_review.py` writes the other half beside the
  package (`.json` and `.md`): eight items, of which only the four a build can
  actually settle are ever ticked - the reviewed diff, inspectable evidence, the
  checksum, and measurement *when the operator states it*, attributed to them
  because no measurement file is attached. Source identity, definition fitment,
  the programming path and recovery stay open by construction, and the
  programming item quotes the catalog's own closed write-gate reason instead of a
  generic line. `web/tune-workflow.js`'s panel shows the table after a build and
  `tune_bench.py build` prints the open items, so neither can present a verified
  checksum as a finished job.
- **`scripts/tune_bench.py`: the same workflow from a shell.** `readiness`,
  `gaps`, `screen`, `author`, `steps`, `suggest`, `example` and `build` (dry run
  by default; `--yes` writes), for bench runs, review checklists and CI.
  `screen` reports what a dump could support without naming a table, `author`
  writes an unreviewed definition for a named profile, and `steps` lists authored
  definitions apart from the shipped ones.
  `docs/TUNING_PER_MOTORCYCLE.md` documents the five steps and their refusals.
- **A checksum is resolved per definition, so the nine Honda Keihin providers are
  actually reachable.** `tune_readiness.FAMILY_CHECKSUMS` describes only the
  Marelli algorithms, so the `checksum` stage used to answer `unavailable` for
  every Honda profile whose `*_gob.xdf` declares a checksum - even though nine
  hash-scoped providers claim exactly those names and two of them were already
  described as shipped. The stage now reads the definitions' own declarations
  first (`provider_for_checksum_names`) and falls back to the family table, and
  reports `route: provider` with the provider id; the `edit` stage follows the
  same verdict. `tune_workflow` resolves the provider once
  (`_provider_for_declared`) for **both** review and build, so a declared-checksum
  definition can reach review at all, and a build certifies through the provider
  rather than reporting `unavailable` for the file it just verified. A
  declaration no provider claims is still refused, and a profile with no
  declaration (Honda PGM-FI research) keeps its old verdict.
- **Authored definitions are visible, and labelled.** `build_definition()` wrote
  to `~/.guzzionboard/authored-xdfs`, a directory nothing read, so a definition
  the tool accepted never appeared in the map library or the tune panel.
  `available_xdfs()` now reads that directory as a second user source and tags
  every file from it `authored` / `review_status: "authored-not-reviewed"`; the
  same status travels in the XDF's own description marker (so a hand-copied file
  is not laundered into looking bundled), through `XdfFile.describe()` and
  `GET /api/maps`, and into both choosers' labels. Nothing authored this way is
  counted among the bundled definitions or treated as fitment evidence.
- **Definition authoring with a provenance gate, and no invented addresses.**
  `definition_authoring.screen_image` lists regions with table-like entropy and
  the shapes that fit them, and names no table; `build_definition` writes a valid
  XDF 1.60 only when every table carries an address, a shape and a source, and the
  definition carries a provenance statement - and it writes to the user data
  directory as `authored-not-reviewed`, never into the bundled library.

- **Four offline auditors and six standalone analyzers now ship with the tree,
  with the dated reports they produced.** The catalog gap auditor
  (`scripts/audit_guzzionboard_catalog.py`) validates profile ids, required
  objects, write/identity gates, vehicle references and XDF coverage across all
  60 profiles and 637 vehicle mappings; the protocol-dispatch auditor
  (`scripts/audit_guzzionboard_protocol_dispatch.py`) compares catalog
  `session.protocol` values against literal references and session constructors
  in `diagnostics.py`; the AST-only source ledger
  (`scripts/reverse_engineer_guzzionboard_sources.py`) and its reconciler
  (`scripts/reconcile_guzzionboard_source_catalog.py`) cross-check source and
  catalog receipts. All four refuse to overwrite a report, refuse an output
  inside the inspected checkout, and record the commit plus tracked-tree digest
  they ran against. Reports live under `docs/audits/` with their dated
  narratives, indexed from `docs/README.md`.
- **Passive capture analyzers that never open a transport.** `analyze_harley_j1850.py`
  reads saved J1850 text logs, `analyze_harley_uds_capture.py` checks Harley
  CAN/ISO-TP structure and sequence numbers while reporting payload hashes
  rather than bytes, `inspect_harley_delphi.py` and
  `build_harley_evidence_manifest.py` produce privacy-conscious image
  inspections and manifests, `synthetic_kawasaki_lab.py` generates and verifies
  an explicitly invented Kawasaki-shaped fixture, and
  `analyze_kawasaki_capture.py` scores a capture against one named source lane.
  A structurally valid capture or a finished analysis is not ECU fitment,
  authorization, write success or recovery, and every output says so.
- **`scripts/extract_inno5_installer.py` reads the legacy Inno Setup 5
  installers** the Inno Setup 7 reader could not, without executing them:
  LZMA setup blocks, method-dispatched file chunks and SHA-1 verification of
  every extracted file.
- **The auditor test suite runs in CI.** The ten `scripts/test_*.py` modules
  (82 standard-library tests) are run by a new `static` step, so an auditor that
  stops matching its committed report or its contract fails the build instead
  of quietly rotting. See `docs/README.md`.

- **One command restores every pinned research input, and the Honda/A01 gate is
  green from a clean checkout.** `experiments/tuning-installers/restore_research_inputs.py`
  verifies — or, with `--fetch`, downloads through `gh` — all 349 pinned public
  blobs behind the A01/Honda, Marelli, multifamily, ELM and Buell offline checks,
  plus the 13 pinned research XDFs and the reviewed checksum/ELM sources. Every
  byte is checked against its size, SHA-256 and Git blob identity; nothing
  restored is executed or opened as a device. `honda_offline_gate.py` now reports
  **175 planned, 175 run, zero failures/errors/skips**, and the archive's full
  discovery run goes from 37 errors to the ten checks that need a proprietary
  installer. Four vendor installers (`EcmSpy_Mono_2.0-Setup.exe`,
  `SetupRexxer-EVO-User.exe`, `SetupTunerProFree_v6_0_540.exe`,
  `SetupTunerProRT_v6_0_540.exe`) have no public host, so the restorer names them
  as absent (verifying their pinned hashes when a copy exists, and failing on
  `--require-vendor`) rather than substituting a synthetic payload for
  vendor-pinned evidence. See `docs/REA_BUELL_INTEGRATION.md`.

- **Buell DDFI maps decode from the storage the definition declares.** The
  EcmSpy `Map` rows used `elements` as the cell count, but B3R3D/BUE3D declare
  `elements=1` for a whole map, so the entire table was decoded as one enormous
  scalar and the decoder raised `OverflowError` instead of showing values. Cells
  now come from `rows`, `cols`, `elemsize` and the row `skip`, row padding is
  preserved rather than mistaken for cells, and a declaration that does not
  describe the stored bytes is reported as
  `map_storage_declaration_conflict` with the raw bytes retained. The output
  keeps `declared_elements`, `computed_cells` and `element_count_agrees`, so an
  element-count discrepancy stays visible instead of being silently repaired.
  All 19 source layouts are covered by `tests/test_buell_rea_integration.py`.
- **An import selector that contradicts the file is refused, and its provenance
  is described correctly.** A text `.epr`/hex dump carrying its own ECM ID is no
  longer overridden by an explicit `ecm_id`; the two must agree or the import is
  rejected before anything is saved. A binary import selected explicitly now
  says the layout came from the caller's selection, not from the byte count.
- **Explicit `decimalpl=0` survives the shared map path.** `0` is a display
  precision, not an absent one, but `maps.py` and `web/demo-lab.js` both
  collapsed it to "no precision" and printed `0.25` as `0.2`/`0.3`. Zero is now
  distinguished from omission for tables, constants and linked-axis labels, in
  Python and in the browser parser, with parity regressions.
- **The optional REA Buell research archive is included.** All 38
  dependency-closure modules, JSON evidence, the synthetic capture fixture and a
  pinned input-restore recipe live in `experiments/tuning-installers`; the
  source distribution carries the archive, the wheel does not, and
  `ruff.toml` keeps the hash-indexed bytes out of the lint gate. See
  `docs/REA_BUELL_INTEGRATION.md`.

- **Plug-in identity is a GUID, and the `flags` bits have no consumer.**
  Two corrections/additions from the host loader at `0x506740`:

  - The loader resolves all five exports into their own slots —
    `MMCSGetChecksumPluginInfo` `+0x4D0`, `MMCSGetChecksumInfo` `+0x4D4`,
    `MMCSCalculateChecksum` `+0x4D8`, `MMCSGetLastErrorMessage` `+0x4DC`,
    `MMMH` `+0x4E0` — and requires the four `MMCS*` pointers before it will use a
    module (`0x5067ea`–`0x50680d`).
  - The binding test at `0x5068b4`–`0x5068d2` sets `esi = 0xC` and compares
    dwords while `esi` stays non-negative, which is **four** comparisons from
    `+8`, i.e. the whole 16-byte GUID. The earlier note in these files read the
    byte counter as "12 dwords"; that is corrected. `MMCSGetChecksumPluginInfo`
    (`0x10001010`) fills `[0] = 0x2C4`, `+4 = 1`, the GUID at `+8` via
    `UuidFromStringA`, `+0x18 = 3` calculators, then its identity strings — now
    `TP_CHECKSUM_PLUGIN_INFO`, alongside `TP_CHECKSUM_INFO_FIELDS` for the
    `0x24C` description struct (name/description/type id, no verdict).

- **`calculationmethod` is an index, and the "detect-only / calculate /
  confirm" list is retracted.** A plug-in advertises its calculator count at
  `+0x18` and the attribute selects one of them; out of range is `0x80070585`.
  The mode names an earlier revision of the notes listed do not exist in any
  artifact — a keyword sweep of both binaries and the eleven MTX plug-ins only
  matched substrings of `ability` and `tHead`. Corrected in the gaps doc, the
  re-prompt and `_reference/EXE-RE-REPORT.md` §3, and pinned by
  `test_calculation_method_is_a_plug_in_calculator_index`.
- **The fifth export is a handshake, and calculate refuses without it.**
  `MMMH` (`0x10001580`) is called by the host thunk `0x506970` as
  `MMMH(0x1388, host_services, 0)`; the plug-in keeps that pointer at
  `0x10007450` and `MMCSCalculateChecksum` answers `0x80004001` (E_NOTIMPL) at
  `0x10001420` until it is set. Modelling a plug-in host means doing the
  handshake first — now recorded in `TP_PLUGIN_HANDSHAKE` and pinned by
  `test_the_fifth_export_is_a_handshake_calculate_refuses_without`.
- **Fixed: `twos` and `ones` were swapped in `calculate_sum10`.** The
  dispatcher at `0x10001434` sends index 1 (`TWOSCOMP1.0`) to `0x100014bb`,
  which applies `not` *and then* `inc` — two's complement, `~sum + 1` — and
  index 2 (`ONESCOMP1.0`) to `0x1000148b`, which applies `not` alone — one's
  complement, `~sum`. The module had the two transforms the other way round, so
  any definition selecting `TWOSCOMP1.0` was computed with the wrong transform.
  Corrected with the VAs named in the docstring and pinned by
  `test_the_other_two_modes_transform_the_same_accumulator`, which now also
  asserts the index/name table.
- **Q6: the linked-legend population is 3218 axes, and the warning count is 74.**
  A structural census of the 128 bundled definitions (13344 axes) finds 3218
  carrying an `<embedinfo>` link — 2926 `type="3"`, 292 `type="1"` — and no axis
  nesting an `<XDFTABLE>`. The audit's 106/74 split is a narrower runtime
  computation (only legends the parser can actually apply), so the two do not
  conflict; but it means a preference for the link inside TunerPro would affect
  far more axes than the warnings suggest. The read-side consumer was not
  located, so the preference stays unproven and the divergence record stands,
  now with both populations named. Census pinned by a test.
- **The engine has no float bit.** `0x10000` is tested nowhere in either binary;
  the 56 `0x08` sites are the same compiler-library code at the same offsets in
  both images. Neither convention is implemented by 6.0.540, so nothing is
  claimed for either and the loud refusal of `0x08` stays.

  Q3 is closed as a **scoped negative**: the `flags` attribute is read at
  fourteen sites in `XDFEditor.dll` (table branch `0x100a0bfa`) and transported;
  a whole-`.text` sweep of both binaries for immediate tests of 0x10/0x30 finds
  no consumer. The two `test al,0x10` sites in the XDF region of `TunerPro.exe`
  are a file-attribute directory bit (`0x5735b2`) and a draw-mode argument
  (`0x58d05b`), not the item's flags. Stated scope: a mask-free consumer
  (lookup table, shift, whole-value compare) is not excluded, so the parser keeps
  ignoring the attribute and saying so.

- **The XDF reader is name-driven by its wide copies — and it does not refuse a
  missing address.** Correcting an earlier note: the narrow element names in
  either binary belong to writers; `XDFEditor.dll` also carries UTF-16 copies
  (`mmedaddress` `0x100c5a8c`, `mmedtypeflags` `0x100c5a10`,
  `calculationmethod` `0x100c604c`, `storeaddress` `0x100c6030`, `embedinfo`
  `0x100c667c`) which the parse path resolves through `0x100a4d40` — a linear
  scan of the attribute map at document+0x954..0x958 with the wide `strcmp` at
  `[0x100b1594]`.

  From that path:

  - `0x100a4460` reads `<EMBEDDEDDATA>` into the item at +0x00
    (`mmedtypeflags`), +0x04 (`mmedaddress`) and +0x08
    (`mmedelementsizebits`). When an attribute is absent the getter fails and
    the store is simply skipped — no HRESULT, no message, no default written.
    **Q5 is closed:** TunerPro neither refuses an address-less item nor
    distinguishes "absent" from "zero", and its writer omits a zero address
    again. GuzziOnBoard's refusal to invent `0x0` is stricter than the tool, on
    purpose. `XDF_EMBEDDED_DATA_READER_FIELDS` records the offsets.
  - the checksum reader stores `storesizebits` at +0x45C, `storeaddress` at
    +0x454 and `calculationmethod` at **+0x460 verbatim, with no range check**
    (`0x100a2e0e`); `REGION` becomes a 16-byte GUID at +0x234 via
    `UuidFromStringW`, and `pluginmoduleid` a wide string at +0x244. The writer
    formats the same +0x460 back out, so both binaries agree on the layout. The
    bound on `calculationmethod` lives only in the plug-in (`0x80070585` above
    its own list). `XDF_CHECKSUM_READER_FIELDS` records the offsets.
  - `embedinfo` lands at table+0x5EC (type) and +0x5F4 (value), keyed by the
    axis tag `'x'`/`'y'`, i.e. **beside** the axis' own `<EMBEDDEDDATA>` rather
    than replacing it: the file format does not rank the two sources at load
    time. The documented divergence therefore has a reason, and the remaining
    preference question is UI-side. `XDF_EMBEDINFO_FIELDS` records the offsets.
  - `XDF_READER` collects the plumbing addresses so a future pass starts from
    the getter rather than from a string search.

- **The XDF engine's version ceiling is 1.9, and the writer invents no bits.**
  The XDF *reader* is not in `TunerPro.exe` — it is `XDFEditor.dll`, which
  carries every element name and the whole `MMXDF*` object model as RTTI;
  both binaries contain only serialisers. From that:

  - `xdf_version_supported()` and `XDF_FORMAT_VERSION_LIMIT` implement the
    header gate at `0x100a4800`: root tag must be `XDFFORMAT`, `version` is
    parsed with `atof` into document+0x38 and compared with **1.9f**
    (`0x100c7db8`); `jbe` accepts and sets document+0x34 = 1, anything greater
    fails the load with `0x80004005` and "XDF was created with newer version of
    the software." (`0x100c5994`). Every other version branch in the image is a
    *legacy* fixup (1.2, 1.5, 1.6), so nothing is added for newer definitions —
    the audit's warning was right about the fields and wrong about the ceiling.
  - `XDF_EMBEDDED_DATA_FIELDS` records `<EMBEDDEDDATA>` exactly as the writer at
    `0x57d990` emits it: eight attributes in order, `mmedtypeflags` and
    `mmedaddress` as `0x%.2X` **of the object's stored dword**, and each with
    the condition under which the attribute is omitted entirely (`zero` — and
    `one` for `mmedcolcount`). That settles the float-bit question on the write
    side: there is no mask constant, so a definition gets back only the bits it
    declared. The reader's interpretation of those bits stays unknown, and no
    bundled item declares either candidate bit.
  - `XDF_CHECKSUM_ATTRIBUTES` records the `<XDFCHECKSUM>` emission order, and
    `XDF_VERSION_BRANCHES` the seven legacy version comparisons with their
    constants.

  Tests pin the inclusive `<=` rule, the legacy-only branch set, the attribute
  order and the omit rules. Recorded negative, so the next session does not
  repeat it: the literal names `mmedaddress`, `mmedtypeflags`, `EMBEDDEDDATA`,
  `XDFCHECKSUM`, `calculationmethod`, `storeaddress` and `XDFTABLE` occur
  exactly once per binary, always inside a writer — the reader resolves
  attributes through a table or hash dispatch that has not been isolated yet,
  which is why Q2/Q5/Q6 stay open on their reader halves.

- **The 6.0.540 installers can be read, and `SUM1.0` is no longer a guess.**
  `scripts/extract_inno7_installer.py` unpacks an Inno Setup 7.x single-file
  installer without running it (stdlib only: `SetupID` → encryption header →
  the two LZMA blocks → `TSetupFileLocationEntry` table → `zlb`+zlib chunks →
  the per-64 KiB call-instruction inverse) and verifies every extracted file
  against the installer's own `SHA256Sum`. On `SetupTunerProRT_v6_0_540.exe`
  that is 46/46 and on `SetupTunerProFree_v6_0_540.exe` 29/29, with no payload
  committed — only the installer SHA-256 values, in
  `_reference/EXE-RE-REPORT.md` §3a. `tests/test_inno7_extract.py` covers the
  three fragile steps (block framing, LZMA1 framing, the block-relative call
  transform) with hand-built inputs, including a displacement that straddles a
  64 KiB boundary.

  The payload settles the checksum gap `docs/TUNERPRO_GAPS.md` §11 left open.
  The stock `TPChecksumPlugin.dll` (payload SHA-256 `d70a4692…fa5f03de`) sums
  **words** over the **whole declared range — the stored field is not excluded
  from its own sum** — reads them in the byte order a caller flag bit selects
  (`0x100017b3`), transforms the accumulator for the two complement modes
  (`0x100014a6`, `0x100014dc`) and stores only 8/16/32-bit fields
  (`0x1000188a`–`0x100018c7`). Accordingly:

  - `calculate_sum10()` now takes `little_endian=` and `mode=` and returns the
    plug-in's accumulator (`sum`, `twos`, `ones`) instead of a masked byte sum.
    **Behaviour change:** a 16-bit call no longer adds bytes 0x01 + 0x02; it
    adds the word 0x0102, which is what TunerPro does.
  - New `verify_sum10()` compares that value with the field a definition
    stores, reports whether the field was inside the summed range (for the one
    definition in the library that declares a checksum, it is), and returns
    `ok=None` for a store width the plug-in silently ignores.
  - New `TP_CHECKSUM_MODES`, `TP_CHECKSUM_STRUCT_FIELDS`, `TP_CHECKSUM_HRESULTS`
    and the three struct sizes (`0x38` calculate, `0x24C` checksum info,
    `0x2C4` plug-in info), each mapped to the host thunk that pre-writes it.
  - `tests/test_tunerpro_plugins.py` pins all of it with hand-computed vectors,
    including the case that motivated the old refusal: a field inside its own
    range cannot reproduce itself, and the answer now says so instead of
    hedging.

  Still not claimed: which XDF construct supplies the byte-order flag
  (`<XDFCHECKSUM>` has no endianness attribute), any meaning of the flags beyond
  that bit, and anything about ECU acceptance.

- **The plug-in factory question is answered from the host.** `TunerPro.exe`
  resolves `TPCreatePlugin` and `TPReleasePlugin` through `GetProcAddress`
  (`0x4e3c76`/`0x4e3c7e`), calls `TPCreatePlugin` with no arguments
  (`0x4e3cac`) and keeps the object at context `+0x214`; the checksum plug-in
  itself is loaded by path and driven through the five `MMCS*`/`MMMH` exports.
  `docs/TUNERPRO_RE_PROMPT.md` Q1/Q8 are marked closed and Q9 partial, with the
  remaining anchors named.

- **The 7SM writer's admission decision is an API answer.** `iaw7sm_admission()`
  in `guzzionboard/ecu_image_checksums.py` turns the two decisions decoded from
  `IAW7SMWriter_V0.08` into a description of any candidate image: whether the
  size is `0xB0000`, whether the twenty jump-table entries at `4..0x50` whose low
  half-word must be `0x1FA` all pass (with the first failing index), the
  eleven-character hardware label and where it came from (`identification block`
  at `0x8FF60..0x8FFFF`, or the `Boot7SM` banner at `0x5FE0..0x5FFF` with its
  `50`/`64` token), and the program range `[0x6000, 0xAFFFF]` with its word sum.
  `verify_marelli_7sm()` now carries the object as `admission`, and
  `inspect_and_propose()` repeats it at the top level, so
  `POST /api/tools/ecu-checksum` reports *why* the writer would refuse a file and
  not only whether the checksums agree. On the stock Tuono image: size and gate
  pass, label `IAW7SMHW310` from the identification block, program sum `23550`.
  Four known-answer tests cover the gate (`0x1FA` at index 7 fails with
  `first_bad_index` 7; entry 0 is not examined, matching the writer), both label
  sources, the no-label case, and the inspection block appearing for 7SM only.
  This describes a file; it claims nothing about ECU acceptance.

- **The 7SM label finder returns a byte pointer, and the "file too small" dialog
  never appears.** `verify_7sm_finder_and_bounds.py` settles three loose ends.
  `0x404853` converts its needle by a *mode* argument (`0x18`/`2`/`0x19`) and
  walks the image one byte at a time with `CompareMem` (`0x427120`), returning
  the matched pointer or zero — so the hardware fallback's `+8` is eight bytes,
  exactly the `64` of `Boot7SM 64Mz`. `0xB0000` is a `GetMem` allocation at
  `0x401132`, not a check: the file is measured only against its own size, so a
  short file would be prepared from the rest of the buffer, which is why our
  helpers refuse anything that is not exactly `0xB0000`. And "This file is to
  small !!!" (`0x42b5dc`) is unreachable — its only reference tests a flag that
  was set to 1 four instructions earlier. Also pins the `0x34` arguments:
  start `0x6000`, length `0xAA000`, which is the size `iaw7sm_upload_region()`
  encodes.

- **7SM admission is decoded: the writer's own reason to reject a file, and
  where it gets the hardware label.** `verify_7sm_image_admission.py` reads both
  decisions out of `IAW7SMWriter_V0.08` and runs them against the stock Tuono
  image. The plain-image gate (`0x4056c6..0x405715`) requires the low 16 bits of
  the **twenty** jump-table dwords at offsets `4..0x50` to be `0x1FA`; any
  mismatch raises *"This file is not a plain 7SM image! No valid jump table."*
  and clears the write-mode flag at `0x405706`. The stock image passes all
  twenty, and flipping one entry makes it fail. The hardware label at
  `object+0x77` is the eleven characters at the image's `IAW7SMHW` marker inside
  `0x8FF60..0x8FFFF` — `IAW7SMHW310` here — with a `Boot7SM`/`50`/`64` fallback
  for images without one. That also corrects `7SM-session-order.md` §4, which
  claimed the gate checks "only word 1". Static decode plus arithmetic over a
  file; no ECU, adapter or capture.

- **The 7SM file half is closed end to end, and the upload encoding turns out to
  be one we already ship.** `verify_7sm_upload_path.py` decodes the prepare
  routine at `0x4055c2`: open, size, read, size compare, close — four file calls
  and no write, so the writer stamps the checksum and encodes the region in
  memory and never touches your file. It then stamps the checksum (`0x8FF9A` /
  `0x8FF9C`), sums the bytes of `0x6000..0xAFFFF` into `object+0x63` (so the sum
  covers the words just written), records the range and encodes the region with
  `0x403d93`. That byte sum is the third field of the `31 C5` frame, which makes
  the prepare stage the input to the write orchestration rather than a separate
  story. A zero checksum field is left alone: the block is skipped at
  `0x40589e`. The encoding is `iaw5am_encode` — emulating the real routine over
  the stock image matches it on all 696,320 bytes — so `iaw7sm_program_sum()`
  and `iaw7sm_upload_region()` now sit in `guzzionboard/firmware.py`, pinned by
  tests on the stock image and on synthetic data. Static decode plus emulation
  over a file; no ECU, adapter or capture.

- **7SM checksum confirmed against a stock read.**
  `verify_marelli_7sm` reproduces the stored checksum of
  `guzzionboard/xdfs/moto_guzzi/hw310-6404DB51-2016Tuono-stock.bin` (exactly
  `0xB0000` = 720,896 bytes, SHA-256
  `680517fbe4aef526e938bb3e0c2671416d7a673d14f352beceec9f851425fe4a` — a
  public 2016 Tuono V4 HW310/`6404DB51` reader dump linked from ApriliaForum
  t-282399, Google Drive id `1q2G6YMjo4mtQ2Na5NMmwCa10V7BjI2AT`, added to the
  repository in `f9aec2a`): stored `0x8B00` at `0x8FF9A`, complement `0x74FF`
  at `0x8FF9C` (sum `0xFFFF`), zeroed-field LE16 word sum `0x8B01` = stored +
  1. `docs/REVERSE_ENGINEERING_TARGETS.md` §1 moves to "confirmed on one
  stock read; second read outstanding"; `ALGORITHM_METADATA['marelli_7sm']`
  and the GuzziDiag analysis status table updated to match. The second image
  that rules out the alternatives to the `-1` — the gate on repair — is still
  missing.

- **7SM writer session/write-phase graph assembled.**
  `reports/marelli-security/7SM-session-graph.md` ties the existing session,
  orchestration, status-loop, transfer-exit and UI-origin reports into one
  verified control flow for `IAW7SMWriter_V0.08`: the thread session function
  `0x405aca..0x406a24`, the single scheduler call `0x406771` gated on
  `object+0x73 == 1`, every write-phase gate (`34` → erase → prelude → chunk
  loop with its chunk-flag abort before `uploaded!` → `37` → program), both
  wrappers as the polls' only call sites, and the early/late error-class
  parting (`0x40689d` vs `0x406793`). `verify_7sm_session_graph.py` pins 47
  edges and is registered in `run_verification.py`. Stale status prose in
  `docs/7SM_WORKFLOW.md` and the writer row of
  `docs/REVERSE_ENGINEERING_TARGETS.md` corrected to match. Static evidence
  only — no ECU, adapter, or capture was involved.

- **Reader session framing recovered from the five vendored IAW reader
  EXEs.** `docs/PROTOCOL_NOTES.md` gains a code-addressed "Reader-side
  bring-up" section: connect bauds (19200 for IAW15xReader, 10400 for the
  other four, the 10400→38400 re-open only in IAW7SMReader), the 15x
  non-KWP `80`/`55` handshake, the 5x fast (25/50 ms break pulse) vs slow
  (1000 ms break) init choice behind a selector flag, the MIU G3 fast-init
  shape with `10 <sid>`, the MBC1 multi-pulse wake with its `55` greeting
  and complement acknowledgement, and the 7SM wake waveform — plus the
  recovered session request sequences: 7SM `21 b0` → `10 85 07` → 38400
  re-open → `83 03 1e 02 0a 14 00` → `27 01`/`27 02` → `35`/`36 35` reads,
  the 7SM reader's own one's-complement acknowledgement after `55` (shared
  with MBC1), MBC1's `27 09`/`27 0a` security pair (with MIU G3; 5x and 7SM
  use `27 01`/`27 02`), the full per-family `10` session variants (5x
  `10 85` then `10 0c 0c 09`, MIU G3 and MBC1 `10 81`, 7SM `10 85 07`, and
  the hardcoded `10 84 04` shared by 5x, MIU G3 and MBC1).
  `tests/test_protocol_notes_reader_evidence.py` pins every cited address to
  the bytes in the zips and the zips to `expanded-provenance.json`, so the
  section cannot drift from the binaries silently. Static evidence only — no
  ECU, adapter, or capture was involved.

- **The 15x checksum rule is now a verifier.** `verify_marelli_15x` /
  `repair_marelli_15x` land in `guzzionboard/ecu_image_checksums.py` for the
  Magneti Marelli IAW 15M / 15RC / 15P families: a big-endian 16-bit word sum
  over `[bound, 0x10000)` — the bound being the first non-FF byte in
  0x1000..0x3FFF, stored `& 0xFF80` and summed `& 0xFF00` (0x4000 when the
  window is all FF) — compared against the target at 0xBFFC, rewriting only
  the correction at 0xBFFE with the writer's own
  `(old + target - sum) & 0xFFFF`. Recognition requires the exact 0x10000
  size and the `FA 00` cold jump vector at 0xFFFE, which the writer itself
  rejects without; encoded inputs are not decoded. The rule comes from
  isolated Unicorn emulation of `IAW15xWriter_V0.27`'s correction routine
  over synthetic images (24 random + 15 bound cases) and supersedes the old
  static candidate reading — sum over `[0, 0xBFFE)` minus 0xFFFF — which the
  offline codec in `docs/re/guzzidiag/iaw_codecs.py` still carried: that
  candidate is replaced by the emulated rule here too, its three tests
  rewritten (still 16/16). `ALGORITHM_METADATA['marelli_15x']` states
  plainly that no stock 15M/15RC/15P read has confirmed it, exactly as
  7SM/5x/MIU G3 do. Consequences recorded in
  `docs/GUZZIDIAG_BINARY_ANALYSIS.md` §3.1/§6/§7/§9 (both copies), the
  workbench row of `docs/REVERSE_ENGINEERING_TARGETS.md` (now 11
  verify/repair + 2 report-only, pinned by
  `tests/test_marelli_checksums.py`), and `docs/API.md`'s stale "9
  families" is gone.

- **The XDF library table was accurate but only half-pinned.** The sweep over
  "N of M" claims led to `docs/REVERSE_ENGINEERING_TARGETS.md`, whose table
  states 128 definitions / 4,430 tables, 24 / 1,244 for Moto Guzzi, 18 / 961 for
  Aprilia, 15 unsupported items across the Guzzi definitions, and eight Guzzi
  families. All were **correct**, which is the first time in this session a
  swept figure survived unchanged -- but only two rows were pinned by
  `tests/test_rea_evidence.py` (the `<XDFCHECKSUM>` counts). The other four had
  nothing comparing them to the library. All six rows are pinned now, including
  the family list, and the additions were checked to fail when perturbed.

- **Five verifiers emitted `'matches': True` without computing it.** The
  assertions in each were real, so no claim was false -- but the evidence JSON
  stated a match that no code produced, which is the same shape as the `desync`
  counter: a value that cannot be false. All are now bound to the comparison
  (`matches = (actual, observed) == (expected, expected_output)`) and the
  literal is gone. `verify_documented_counts.py` additionally polices this
  across the tree, asserting no `matches`/`verified`/`ok`/`passed` flag is
  written as a literal without an assertion above it.
  While auditing the same class, `verify_mbc1_security_builders.py` turned out
  to have the thinnest evidence in the report -- two emulated cases -- so its
  result now records what those two cases show (the emitted `27` request) and
  what they do not (the seed arithmetic, which `verify_seed_key.py` covers over
  1003 seeds against an independent transcription).

- **The documented frame tables rebuild from the binaries.**
  `verify_documented_builders.py` (69th) decodes each builder the documents name
  and collects the immediate byte stores it makes into its frame buffer, ordered
  by target offset, then asserts the result against the quoted bytes. All four
  Writer helpers in `15x-session-helpers.md` reproduce exactly: `0x40344a` ->
  `03 00 00 00`, `0x4020b0` -> `03 30 00 30`, `0x401fde` -> `04 72 04 00 76`,
  `0x4042d4` -> `03 05 00 05`.
  Two of my own assumptions failed while writing it, and both were recorded
  rather than papered over. The Reader does **not** carry the Writer's helper
  addresses -- decoding them yields no stores at all -- because the document's
  Reader column lists *caller* sites, as its header says; that claim was dropped
  rather than asserted. And a control address I guessed (`0x401000`) produced no
  stores, which says only that it is not a builder, not that the collector
  works; the control is now a known builder paired with a known non-builder.

- **The verifier count was stated as 45 in five places; it is 68.** That is the
  same stale-number defect as the vehicle catalog and the EEPROM census, and it
  had been drifting while every round of this work added verifiers. Rather than
  correct the five by hand, `verify_documented_counts.py` (68th) now counts the
  pairs the runner executes, checks that list against the scripts on disk in
  both directions, and scans every `.md` for statements of a verifier count,
  asserting each agrees.
  It proved itself immediately: adding it to the runner made all five statements
  stale, and it failed with them listed. The count in prose is now derived
  rather than maintained.
  Two scoping details matter. Another sense of "verifier" exists in the tree --
  `ecu_image_checksums.py` has 8 checksum verifiers -- so only statements with
  suite/runner/audit context are matched, and a bare "8 verifiers" is skipped
  rather than flagged. And the sweep asserts it found at least four claims, so a
  broken pattern fails loudly instead of passing vacuously over zero lines.

- **`verify_7sm_session_order.py` asserted only the artifact hash.** It is the
  last verifier in the tree whose only assertion was its SHA256 -- everything it
  reported about the writer's identification layout was unguarded, so a change
  would have printed different JSON and exited 0. Its findings are now
  asserted: the six identity fields in order, the six declared field lengths
  `[11, 11, 10, 6, 9, 6]` summing to 53 bytes, the block-to-block label
  sequence, and the 33 session anchors / 22 status-log entries.
  The assertions also caught an asymmetry worth recording rather than
  smoothing: `Software: ` appears as a *preceding* label but never as a
  *following* one, because that field is read by a different path in the
  orchestrator.

- **Two verifiers asserted nothing, and one test could not fail.** Sweeping for
  the defect class behind the earlier corrections turned up three instances.
  `tests/test_http_hardening.py` had
  `assert once.count(b"gobBenchToken") == once.count(b"gobBenchToken")` in a
  test named "wired only once" -- a literal tautology; the real count is 1.
  `verify_7sm_key_paths.py` and `verify_tool_frames.py` each printed a JSON
  report and exited 0 whatever the numbers said: their only assertions were
  artifact hashes (and none at all, respectively). Both now assert their
  findings -- the writer-only rotation variants, the reader's 16-bit routine,
  the builder counts 313/621/206, GearSpeed building none -- which had been
  reported all along and guarded by nothing.
  Both also carried the `desync` tautology; that counter is replaced by a
  coverage measure, which immediately exposed the EEPROM tool at 20.55% (the
  same truncation `verify_disassembly_coverage.py` documents).

- **"Zero disassembly desync" was a tautology, and coverage is not 100%.**
  The figure was computed as `ins.address != expected`, which cannot be true
  when decoding linearly -- it reported nothing about how much code was read.
  Measured properly, four tools stop decoding early and silently:
  `IAW7SMEEPROMTool` and `IAWMIUG3EEPROMTool` read **9.86%/9.94%** of `.text`
  (93 KB unread each), `IAW5AMEEPROMTool` 88.46% and `IAWMIUG3Writer` 91.08%.
  Cause: a pointer table embedded in `.text` at `0x407818`; the linear sweep
  hits it, fails to decode, and abandons the rest of the section.
  `verify_disassembly_coverage.py` (67th) measures coverage, recovers the skipped
  code (31,865 and 31,562 additional instructions in the worst two), and asserts
  no frame builder sits above any stop. None does, so every census finding
  survives -- but by luck, not design.

- **The no-address guard was porous; it now has negative controls.**
  `verify_documented_frames.py` excuses a forbidden phrase when a nearby line
  looks like a correction, and its allowlist contained ordinary words --
  `'is the one'`, `'refutes'`, `'needs the'`, `'contradict'`. Each of them
  accepts a *live* claim: "The frame builder is the one that sends no address"
  passed as a correction. The allowlist is now only markers that speak about the
  correction itself (`earlier revision`, `was wrong`, `retract`, `quote:`, …),
  and the four sentences that defeated the old guard are kept in the verifier as
  negative controls, so a drift back to permissiveness fails loudly instead of
  reporting green while catching nothing.

- **The MIUG4/11MP "no address window" census is now a verifier, and it
  reproduces exactly.** `verify_miug4_frame_census.py` (66th) re-derives every
  number in `MIUG4-11MP-storeddata.md`: 245 builder blocks, 545 frame-base loads
  all into `ebp`, 0 pushes of the frame base, 684 stores into frame offsets with
  every one a single byte, deepest offset `+0x10`, and exactly four
  register-sourced bytes at the four cited block origins. This is the strongest
  negative claim in the report -- it is what makes "no address window" more than
  an assertion about two functions -- so it should not have rested on prose.
  Two traps worth recording: the builders live in a **separate `.code` section
  at `0x46a000`**, so a `.text`-only sweep finds zero `lea` sites and looks like
  a refutation (that was my first attempt); and blocks must be measured from
  their **own first `lea`**, since `ebp` is reloaded 545 times across 245 blocks,
  so scanning back from a store attributes it to a reload. The not-claimed list
  now says explicitly that a byte-wise bit-at-a-time address is not excluded --
  only the ordinary 4-byte store is.

- **The 19/20 denominator is now pinned by a verifier rather than a paragraph.**
  `verify_tool_population.py` (65th) walks the archive set: 23 archives hold 21
  executables, of which 20 form the population (12 family + 5 no-frame + 3 big)
  and one sits outside it (`RPMSensorEmu`, a bench signal generator); two
  archives carry no PE (an FTDI driver set and a log converter). The
  `no-wide-store` numerator (19) is **read from the store census** rather than
  restated, so it cannot drift from its evidence. The no-PE and
  outside-population claims are tested by opening the archives, not trusted.
  This matters because "19 of 20" and the identity of the twentieth tool are
  load-bearing for every coverage fraction in the report -- and the partition
  had already been misstated once.
- **`GearSpeed` does import `WriteFile`; "opens no serial port" was too loose.**
  The 65th verifier now tests the distinction instead of restating it: GearSpeed
  imports `WriteFile` but none of the eight serial-port APIs, so its writes reach
  a `.ini` file and the log rather than a COM port. The store census asks whether
  a wide store lands in a buffer transmitted to an ECU -- with no port, there is
  no such buffer. Corrected in `COVERAGE.md` and in the census's own `coverage`
  note.

- **The big tools do shift bytes into frames, and the claim that they do not is
  retracted.** `request-surface.md` said the three big tools do not use the
  shift-split mechanism that the family tools use to put an address on the wire.
  `verify_shift_split_address.py` (64th verifier) tests it and finds **GuzziDiag
  has 2 such sites and IAWDiag 3** -- five in total, all of shape `lea ebp,[g];
  mov byte [ebp+0xe],<5|7>; and ebx,0xff; mov byte [ebp+0xf],al; push 4`, i.e.
  one computed byte at `+0xf` of a 4-byte `30 15 <sel> <byte>` frame. Only
  `GuzziCanDiag` has none.
  What survives is the narrower claim the MIU G4 reasoning needs: every big-tool
  split writes a *single* byte, so none assembles a 32-bit address across four
  stores the way `IAWMIUG3Reader` `0x402310` does. The test carries a positive
  control (the documented `0x402310` split) and a negative control (the
  `imul`/`idiv` near-miss at `GuzziCanDiag` `0x42e8f6`), and asserts the byte
  count per site. Counting `sar` alone would not have found this: there are
  271/245/261 of them, almost all fixed-point scaling.

- **`AdapterTest` is a wiring check, not a protocol tool.** Its only send path is
  `0x402e89` -> `0x402e0d` -> `WriteFile`, and what it transmits is the literal
  string `"This is a test!"`; it then waits for an `ff ff ff ff ff ff ff ff`
  echo. `docs/CAPABILITY_PARITY.md` had already classified it as the USB-KKL
  adapter wiring/driver check. This closes the last "no address frame found"
  statement left open by the 62nd verifier: the tool carries no request at all,
  so it cannot carry an address. It also explains why its buffer looked
  string-formatted to a store census -- it is a string, widened by
  `MultiByteToWideChar` before the write, so there is no integer store to
  measure. Of the four serial tools, three send address-bearing frames and the
  fourth sends a fixed test string.

- **Two more address-bearing frames, at sites the census had already counted and
  mislabelled.** The Reader and Writer both send `07 71 <start_be16>
  <end_be16> <sum_be16>` -- an eight-byte range request whose middle four bytes
  are a 16-bit address start and end. Builders `0x4027d2` and `0x403b49`, sends
  `0x402876` and `0x403c38`. Both send sites were already in the byte-store
  census, recorded as a "heap pointer + checksum tail" and a "byte checksum into
  `[ebp+6]`/`[ebp+7]`"; neither label was right. The worked example
  `403b49(0xfa00, 0xffff)` gives `07 71 fa 00 ff ff 03 70`, which checks.
  `AdapterTest` remains the only one of the four with no address-bearing frame
  found. So the question the 62nd verifier left open -- whether an address can
  reach the Reader's and Writer's frames -- is now answered, and the answer is
  yes. `15x-session-helpers.md` and `15x-helper-io.md` had both recorded this
  frame already, making this the third time a census contradicted a document
  that was right.

- **A guard for the failure mode itself: a claim sweep plus a documented-frame
  re-check.** `verify_documented_frames.py` (63rd verifier) exists because the
  same class of error was made twice, and both times the correct answer was
  already in the tree. It re-checks the arithmetic of every address-bearing frame
  the narrative documents record -- the 15x read/write `be16` frames and the
  24-bit `36 21` / `36 35` / `36 23` frames -- and then sweeps every verifier and
  doc for the phrasings that went wrong, failing if one appears without being
  marked as a correction (or as a `not_claimed` disclaimer).
  Clearing that sweep fixed five real instances, three never previously examined:
  `verify_family_request_surface` said "byte stores cannot carry an address" and
  "the shift-split is how an address gets on the wire" in the same breath, and
  did it twice; `MIUG4-11MP-storeddata.md` listed "no request from this program
  carries an address" under **Established**; and the byte-store census
  generalised store width into address carriage. The distinction the verifier
  enforces: a claim about *store width* and a claim about *what is on the wire*
  are different claims, and only the first is settled by counting bytes.

- **A correction: "no wide store" does not mean "no address", and one of these
  tools proves it.** `verify_send_path_store_census.py` (62nd verifier) ran the
  byte-store test over the four serial tools that send without a global frame --
  23 request sites, and at no site is a value wider than one byte written into
  the buffer transmitted. The first version of that finding then concluded the
  coverage number could rise to 19 of 20 PEs, on the reasoning that the
  address-split test had not been run for these tools.
  That reasoning was wrong, and wrong in the direction that flattered the
  number. The split is present throughout, and in `IAW15xEEPROMTool` it is
  carrying an address:

  ```
  read  slice 0x402b5c..0x402c5b :  06 30 <address_be16> 10 <sum_be16>
  write slice 0x40216c..0x40232a :  [count+6] 36 01 <address_be16> <data> <sum_be16>
  ```

  First read request is `06 30 0e 00 10 00 54`, last is `06 30 0f f0 10 01 45`,
  and the sums check. `15x-memory.md` had documented these frames for several
  sessions; the new verifier should have read it before asserting the opposite,
  which is the second time in this programme that a "no X" claim has outrun its
  evidence. So the numbers are now kept apart: **no-wide-store is 19 of 20**,
  while **no-address is not established for these four** -- for the reader,
  writer and `AdapterTest` the split carries a checksum or a record key, checked
  per site, but that is not a whole-tool negative.

- **Per-tool request census for the tools with no global frame, and GearSpeed is
  not an ECU tool.** `verify_no_frame_tools_requests.py` (61st verifier) decodes
  how each of them builds what it sends. `IAW15xReader` uses one
  `(handle, buffer, length)` wrapper at `0x404271` with three request sites and
  `IAW15xWriter` the same convention at `0x4086af` with seven, all byte-built
  from literal prefixes, a one-byte `0x80`, checksum tails split by `sar 8` /
  `and 0xff`, and one variable-length payload. `IAW15xEEPROMTool` instead sends
  **static `.rdata` constants** (`03 34 51 88`, `04 00 06 00 0a`,
  `04 01 03 00 08`, `04 10 00 00 14`) through `0x40565a`.
  `GearSpeed` turned out not to be an ECU tool at all: it imports no serial API,
  loads no library dynamically, and its file I/O serves a `.ini` and a log. It
  is a PureBasic gear-ratio calculator. It stays inside the population of 20 --
  which this entry can now derive instead of asserting: 23 archives, 21
  executables, and **20 = 12 family + 5 no-frame + 3 big**, with
  `RPMSensorEmu_V0.17` the one executable excluded and two archives carrying no
  executable. `verify_family_request_surface.py` now checks that arithmetic
  against the archive set on disk and verifies each exclusion against its import
  table, so the denominator cannot drift the way the prose did. The no-address
  coverage number still does not move -- the census maps send paths, it does not
  yet prove a negative over them.

- **The five "no global frame" tools do send requests — their frames just live
  somewhere else.** `verify_no_frame_tools_transport.py` (60th verifier) pins
  that all five import and call `WriteFile`, and records three concrete frame
  constructions: a heap buffer reached through a pointer
  (`IAW15xReader` `0x401d0a`, byte stores `03 00 00 00` then a 4-byte send), a
  single-byte stack frame (`0x402061`), and an inline send with no wrapper at
  all (`IAW15xEEPROMTool` `0x406325`, length `0x12`).
  This corrects the impression left by the previous entry: "builds no frame in
  a global" does not mean "builds no frame". It still does **not** advance the
  no-address coverage number, which stays **15 of 20 PEs** — a per-family frame
  census for these five was not built, and the verifier says so rather than
  implying otherwise.

- **The no-address census now covers the family tools: 15 of 20 PEs, up from
  3.** `verify_family_request_surface.py` (59th verifier) censuses the 12 family
  tools that build a request frame in a global. Every frame byte is a
  single-byte store at offsets `0xc`-`0x15`, and the address that does go on the
  wire is laid down by `sar 0x10` / `sar 8` / `and 0xff` — **three bytes, not
  four**, which is the real difference from the big tools.
  Two traps made this harder than it looks, both recorded in the verifier. In
  these builds `ebp` is a scratch register (`push ebp` / `pop ebp` around every
  store), so `[ebp+0]` is a *local*, not frame offset zero — a census that
  accepts `disp >= 0` reports one "wide store" in every tool, all of them the
  same idiom recompiled. And `0x402a01` widens received bytes into caller
  variables, which is a parse, not a request.
  The remaining **five PEs are explicitly not covered**: the three 15x tools,
  AdapterTest and GearSpeed build no frame this way. They touch one global as
  scratch state, written with sub-register `pop` and 32-bit `mov`. The earlier
  text said 20 PEs was reachable; it is 15, and the gap is stated.

- **The last open observation from the generic diagnostic tool is closed:
  `push 0xc80002` at `0x46f9fc` is UI text, not a request.** It was carried as
  "unexplained" across several sessions because its value looks like
  `0xc80000 + 2`, and `0xc80000` is the MIU G3 stored-data window end.
  `verify_ui_progress_constant.py` (58th verifier) shows the value never reaches
  a message buffer: it flows through a string-build chain into `0x40fda0`, a
  number-to-text formatter, and its object comes from a lookup with a constant
  key over a fixed `0x34`-byte allocation. It occurs **exactly once in the
  image** — at that push — so there is no byte-wise build and no wide store of
  it anywhere.
  A first draft of this pass also called `0xc00000` (the only other constant of
  that shape) the matching window *start*. The import table refuted it:
  `0x40c4e8` feeds argument 4 of `RegisterClassW`, where it is
  `CS_BYTEALIGNCLIENT`. The verifier pins that through the IAT, and the numeric
  resemblance is now recorded only as a resemblance.

- **Corrected again, and this time the earlier correction was also wrong:
  `0x40c200` is `(key, buffer, length)` and the key is the opened stream.**
  `verify_storeddata_call_contract.py` (57th verifier) resolves the contract on
  one anchored stack model, validated first by requiring each stored-data loop
  body to net exactly zero stack change between its top and its back edge.
  - The recorded signature `(length, object, key)` was a wrong permutation; the
    body null-checks its **second** argument as the buffer, gives the **third**
    to `WriteFile` as `nBytes`, and gives the **first** to `0x4116c7`.
  - The "slot key unresolved" note is now closed: both readers push the pointer
    returned by `0x40c100` as that key. `0x4116c7` accepts a small integer as an
    array index and anything else as a pointer, so a stream object is legal.
  - The cause of two opposite errors is kept in the report because it is
    reusable: `[esp+0xc]` names the record counter at the frame-index push and
    the stream at the write-key push, and those two sites sit at different
    stack depths. Reading either textually yields a plausible answer.

- **Corrected: three API labels in the stored-data report, two of them wrong.**
  `verify_storeddata_io_labels.py` (56th verifier) pins every label to the
  import table instead of to a reading of the call site: `0x45201c` is
  **`CreateFileW`**, not `CreateFileA` (the `W` is what makes the UTF-16
  filename literal coherent); the retry open is `GENERIC_WRITE` + `OPEN_EXISTING`,
  not read-only — `0x40000000` is `GENERIC_WRITE`, a sign-bit slip; and
  `0x4212a0` is a **buffered write helper** (count dispatch into 1/2/3-byte and
  bulk paths, buffer counter at object`+0xc`, `WriteFile` flush, reposition via
  `SetFilePointer(FILE_CURRENT, negative)`), after being called "buffered
  writer", then "seek/truncate", then doubted.
  Also records what stays **unresolved**: `0x40c200`'s third argument is a slot
  key resolved by `0x4116c7` (`map[key]`, not a byte offset), so the report's
  earlier "records land in the file at `index-1`" is downgraded in `COVERAGE.md`
  and the stored-data report rather than asserted.

- **Corrected: the MIUG3 address mechanism is a shift-split, not a body
  builder.** `verify_miug3_address_frame.py` (55th verifier) records how a
  family tool actually gets a 32-bit address onto the wire: `0x402310` takes it
  as one argument and emits `sar ebx,0x10` → frame`+0xe`, `sar ebx,8` → `+0xf`,
  `and ebx,0xff` → `+0x10`, with the selector at `+0xd` and count at `+0x11`,
  sent as a 6-byte frame through `0x401bfe`; the caller sets `0xc00000` and
  steps to `0xc80000` in `0xf0` chunks. This matters because the address arrives
  **one byte at a time from a register** — a store-width census sees only 1-byte
  stores and the request still carries an address. So "no wide frame store" is
  not sufficient on its own for a no-address claim; it must be paired with "no
  shift-split of an address argument".
  The same verifier corrects an earlier claim in `request-surface.md`:
  `0x40458e` is a **receive-side** field/checksum parser (64-bit accumulator,
  case dispatch 1..6 on a loop counter, width bytes `0x10`/`0x7f`/`0x40`/`0xff`
  compared via `cmp ebx,eax`), called with `[frame+0x14c]`, the RX buffer — not
  a TX body builder.

- **Cross-tool request surface: store width, not byte values, decides whether an
  address can be sent.** `verify_tool_request_surface.py` locates the submit
  primitive structurally in the three big tools (2 / 11 / 14 of them in
  GuzziCanDiag / GuzziDiag / IAWDiag) and walks every block that builds a frame
  and submits it — 245 / 354 / 712 blocks — asserting that **none stores more
  than one byte into the frame**. A KWP `23`/`34` needs a 4-byte address in the
  frame, so these three tools cannot express one. Two documented traps:
  GuzziCanDiag's `22 10 34/35/36` are indices in a contiguous `22 10 0x30..0xa1`
  parameter sweep (112 values), not upload/erase/transfer; and `0xc00000` in
  GuzziDiag at `0x448e5e` is an x87 control-word mask, not the MIUG3 read
  window. Family tools are explicitly out of scope — they use a parameter-driven
  body builder (`0x40458e` in IAWMIUG3Reader), which is how their 4-byte windows
  are expressible.

- **MIU G4 and 11MP stored data: the readers are index enumerations, not
  memory reads.** `verify_miug4_storeddata_path.py` decodes both paths in
  `GuzziCanDiag_V0.02.exe` — G4 at `0x4825aa` (`31 01 02 24` count, then
  `31 03 02 24 <index>`) and 11MP split across `0x46cf9c` (`22 10 37` count)
  and `0x46d09a` (`33 24 <index>`, a registered callback rather than a `call`
  target) — appending an index-ordered record stream to
  `_MIUG4_StoredData.bin` and `_11MP_StoredData.bin` with record lengths taken
  from the response. **No request from this program carries an address**: a
  census of all 245 frame builders finds only single-byte frame stores, a
  deepest offset of +0x10, and the frame base loaded into `ebp` alone and never
  pushed as an argument. That is why MIU G4/11MP geometry reads as
  "unrecovered" — there is no window here to recover. The `imul 0xc8` at
  `0x46d021` is a display constant divided by ten, not a 200-byte stride.
  Two sweep traps are documented: continuing the 11MP sweep past its `ret 4`
  invents a `31 24` request from the next function, and a filename-literal
  function may be only the count step. Physical geometry and record semantics
  still need an authorized capture.

- **The 7SM EEPROM tool's key derivation was found — it uses `idiv`, not
  rotations.** `7SM-key-paths.md` recorded the four key bytes as unlocated
  because the tool has no `rol`/`ror`, no block-state global and only
  layout-arithmetic `imul`s. The census was right, the inference was not: the
  derivation is **`0x403d8f`**, called once at `0x403696`, and it reduces two
  16-bit words with `idiv 0xb2` (quotient) and `idiv 0xc8` (remainder) into
  `d0`/`d1`, then emits the constants `0x75 0x31` as `d2`/`d3`.
  `verify_7sm_eeprom_key_math.py` pins the exact instruction sequence and
  matches 131 synthetic 16-byte records against a re-implementation without
  mutating the record. It is **not** seed→key like the writer's
  `0x402caf`/`0x403190` (there is no seed input), and `27 02` does not send
  those constants — it copies its four tail bytes out of the ECU's response
  buffer. ECU acceptance stays unconfirmed.
- **The 15x EEPROM tool's 446/447 discrepancy is arithmetic, not a mystery.**
  `verify_15x_eeprom_message_contract.py` closes the open question recorded in
  `15x-memory.md`: the write loop's first byte is `0xe00` and its last is
  `0xfbe`, and `0xfbe - 0xe00 = 0x1be = 446`. The dialog literal and the
  enqueued `0x1be` are therefore the same last-minus-first expression, while
  the loop still emits 447 inclusive bytes (27×16 + 15). The verifier also
  corrects a transposed field map: the enqueue at `0x402639` is 5-argument
  stdcall, so `0x1be` is the *last* argument and lands in event field
  `+0x18`, not `+0x4` (`+0x4` is `0x10001`). `0x40c116` ends in
  `PostMessageA` to a `PostEventClass` window whose procedure `0x40c066`
  forwards all five fields to `0x40c20a`, and `0x1be` occurs exactly once as
  an instruction immediate in the image — it is a message parameter, not a
  size limit. Vendor intent for the off-by-one and the excluded `0xfbf..0xfff`
  tail stay open.

- **7SM selector semantics and the writer's ordered session flow.** The
  7SM writer's `0x42f80c` selector is now traced end to end: it starts at 1
  before the adapter probe result is tested, stays 1 when the `21 b0`
  firmware-text query answers, and becomes 2 on the `1A 80` identity fallback
  — so **1 = normal startup, 2 = identity fallback**, and the same value picks
  the seed→key arithmetic. `verify_7sm_selector_origin.py` executes only those
  slices plus the `0x1FA` jump-table gate against synthetic memory; the
  accompanying `7SM-session-order.md` records the ordered UI log stream (18
  literals from `File: ` to `programmed!`), the six identity field widths and
  the full request order `27 01 → 27 02 → 81 → 21 b0 → 1A 80 → 10 85 → 83 →
  20 01 → 82 01 → 34 → 36 → 37`. No model or firmware family is named by
  either selector value.
- **15x checksum boundaries decoded, not guessed.** The `FA 00` marker gate,
  the `&0xff80` stored bound followed by the `&0xff00` sum mask, the `0x4000`
  fallback with its `15M` log literal, the `15RC` literal on the scan path, and
  the fact that `0xbffc` is only compared while `0xbffe` is the field rewritten
  on mismatch are all asserted in `verify_15x_checksum_bounds.py` against 15
  synthetic images. The rule stays unimplemented in
  `guzzionboard/ecu_image_checksums.py`: no stock 15M/15RC/15P read exists to
  test it against.
- **7SM key paths: the reader does not corroborate the writer.** A byte-pattern
  and rotation census of Writer 0.08, Reader 0.03 and EEPROMTool 0.01
  (`verify_7sm_key_paths.py`, `7SM-key-paths.md`) shows the writer is the only
  one of the three containing `rol`/`ror` code (6 uses) and the only one where
  both `0x402caf` and `0x403190` are call targets. The reader has **zero**
  rotations, calls `0x403b56` once (`0x403916`, `&key`/`&seed` locals) and mixes
  on a private four-word state at `0x421c20..0x421c26`, so the earlier “also
  found in reader” wording is corrected to “a different algorithm”. The EEPROM
  tool has neither shape; its key arithmetic remains unlocated.
- **Cross-tool request-frame census.** `verify_tool_frames.py` sweeps all 20
  mirrored tool executables with zero disassembly desync and reports every
  function that assembles a frame from immediate stores — including the
  15x `71`/`72`/`30` **length-prefixed** builders that the immediate-store
  heuristic used to miss. This corrects the earlier “IAW15x yields no
  builders” reading: it was a heuristic limit, not an absent KWP stack.
  `tool-frames.md` has the per-family table.
- **EcmSpy's own databases, extracted from its installer.** The EcmSpy Mono
  payload carries the application's XML databases — 19 ECM registry rows,
  297 live-frame offset rows with 68 fault-bit rows, and 5,030 EEPROM
  parameter rows across fourteen datasets — now bundled as
  `guzzionboard/catalog/ecmspy_buell.json`, byte-reproducibly pinned to the
  installer's SHA-256 by `scripts/extract_ecmspy_catalog.py` (innoextract,
  payload command in its docstring). Two read-only decoders consume it: the
  Buell runtime action attaches EcmSpy's parameter decode with scale and
  translate, current/stored fault bytes and flag bytes with their DTC bit
  texts, and lists every row past the frame as missing instead of
  truncating; `.epr`/hex imports attach the full parameter digest — values,
  table cells, strings, stored-error codes — where page-zero-relative rows
  report `page_zero_missing` rather than reading the wrong variable, and
  all 747 `- not found -` placeholder rows are dropped and counted. Every
  positive row fits its ECM's normal pages, pinned over all 5,030 rows with
  zero violations. See `docs/BUELL_DDFI_RESEARCH.md`.
- **`inspect_checksum_abi`: the MMCS runtime ABI, read as data.** What a
  host would learn from `MMCSGetChecksumPluginInfo` and the debug half of
  `MMCSGetChecksumInfo` — identity block, the four calculator-mode titles
  with descriptions, the `checksum.log` path and row format, the
  WIN32-facility HRESULTs and the two struct sizes the calculator
  pre-checks — recovered from the PE32 bytes without loading the DLL, with
  the per-plugin facts pinned for all eleven vendored MTX plug-ins and
  absent facts reported empty. Nothing is executed; the ABI itself stays
  unimplemented. See `docs/TUNERPRO_GAPS.md` §11.
- **The GuzziDiag writers' checksum algorithms, recovered per family.** The
  closed suite has been shipping in `vendor/guzzidiag/tools/` all along - 23
  archives, each a single PE32 executable - so the question
  [the target list](docs/REVERSE_ENGINEERING_TARGETS.md) put first ("does
  Writer recompute the checksum?") turned out to be answerable here, without
  the owner's machine. It does, and differently in each writer:
  `IAW7SMWriter V0.08` stamps a little-endian 16-bit word sum over
  `0x6000`-`0x7FFF` plus `0x18000`-`0xAFFFF`, decremented by one, at `0x8FF9A`
  with `0xFFFF - sum` at `0x8FF9C`; `IAW5xWriter V0.24` sums bytes
  `0x4000`-`0x3FFFD` or `0x4000`-`0x4FFFD` and sends the value in the program
  frame; `IAWMIUG3Writer V0.06` sums `0x20000`-`0x7FFFF` the same way; and
  `IAW15xWriter V0.27` uses a big-endian word sum at `0xBFFE`, printing
  "Checksum corrected" when it repairs one - that last one is recorded but
  deliberately not implemented, because its range did not survive a second
  reading, and a verifier that can reject a good image is worse than none.
  `ecu_image_checksums.py` gains
  `verify_marelli_7sm` + `repair_marelli_7sm` (the only two-place family) and
  report-only `verify_marelli_5x` / `verify_marelli_miug3`, which compute the
  transmitted value and deliberately return no `ok` verdict because no file
  field holds it. `tests/test_marelli_checksums.py` pins every window,
  including the skipped `0x8000`-`0x17FFF` gap and the fact that the checksum
  words never contribute to their own sum.
- [GuzziDiag binary analysis](docs/GUZZIDIAG_BINARY_ANALYSIS.md): the derived
  algorithms with a code address for each claim, the recovered K-line service
  bytes per writer (`1A`/`20`/`81`/`83`/`27`/`31 C4`/`31 C5`/`36`/`37`), the
  shared 8-step upload transform and its 8-byte magic, and the CAN-era stack.
  It also records what is *not* confirmed - the range boundaries are read from
  `cmp` immediates and loop bounds, so a stock read can still falsify them.
- **MIU G4 and 11MP now name their transport.** `GuzziCanDiag V0.02` is the
  only published tool that talks to these two families, and it is an ELM/STN
  command generator: `ATZ`, `ATE 0`, `ATSP 6`, `ATSH 7A0`, `ATCRA 7A8`, with
  `STP 33` on STN adapters and `ATP2 33` on Vgate. ELM protocol 6 is ISO
  9141-2, **not** ISO 15765-4 - which is why every previous attempt to infer
  ISO-TP addressing failed. The application is KWP2000 (`22`/`2E` by local
  identifier, `31` routine control, `30`/`2F` input-output control, `14`/`18`/
  `19` DTC) with local identifiers `0x30`-`0xA1`. Both catalog entries keep
  `physical_supported: false`, but now for a stated reason: no memory service
  and no scalings, rather than an unknown transport.
- **The reverse-engineering working papers are in the tree, and their checks
  now run in CI.** [docs/re/guzzidiag/](docs/re/guzzidiag/README.md) keeps what the
  analysis above was derived from: one `rea inspect-with-objdump` record for
  each of the 21 analysed executables, the canonicalized evidence bundle, the
  recovered codecs as standalone documented Python (`iaw_codecs.py`), and 16
  checks pinning every window, the upload transform and the complement rule. Two
  recovered things live *only* there: the shared 8-step upload transform, which
  nothing in the app uses yet, and the 15x candidate rule, which is deliberately
  not implemented above. `docs/re/` sits outside pytest's `testpaths`, so
  `tests/test_guzzidiag_codecs.py` collects those 16 checks into the suite
  without moving or duplicating them - and asserts the count, because a gate
  that can narrow silently is not a gate.
- **TunerPro plug-in and `.adx` inspection, read as data.**
  `guzzionboard/tunerpro.py` parses a PE32 export directory without loading the
  DLL, and reads a TunerPro `.adx` acquisition definition - which is not `.xdf`
  and is not treated as one. All eleven DLLs in the vendored
  `MTX-TPPlugins_Pack_u1J2.zip` present the same four `MMCS*` exports under the
  internal name `TPChecksumPlugin.dll`, cross-checked against `objdump -p` and
  `strings`; `tests/test_tunerpro_plugins.py` pins that against the pack when it
  is present and against a synthetic PE when it is not, and covers the module
  completely. PE32+ images are refused by name rather than misread at the PE32
  data-directory offset, and a truncated file names the field that ran off the
  end instead of raising `struct.error`. `calculate_sum10` implements **only**
  the accumulate step of a SUM checksum - a masked byte-range sum - and takes no
  storage address and no byte order, because whether the stored field is
  excluded from its own sum was not confirmed for TunerPro's `SUM1.0`, and a sum
  that silently includes its own stored field is wrong for every region that
  contains it. See [TunerPro gaps](docs/TUNERPRO_GAPS.md) §11. Nothing imports
  the module yet: it is inspection groundwork, not a checksum provider, and it
  makes no image flashable.

### Added — synthetic EcmSpy payload so the Buell archive runs without the vendor installer

- `experiments/tuning-installers/synthetic_payload.py` rebuilds only the
  declarations the readers consume (`files.xml`, 13 database XMLs, four primary
  map/axis rows per database) from `buell-layout-evidence.json`,
  `buell-definition-evidence.json` and `buell-database-evidence.json`, into
  `fixtures/synthetic-ecmspy-payload/`. `--check` fails on drift.
- `buell_layout.installer_xml()` falls back to that labelled payload when
  `EcmSpy_Mono_2.0-Setup.exe` is absent; every result carries
  `payload_mode: synthetic-payload` and the unverified installer SHA-256.
- Layout, definition (52 tables / 156 axes / 4 failed checks), database (228 row
  comparisons, 20 differences), map (4 images / 16 maps), compatibility, deep-check
  and text-import evidence all reproduce exactly, comparing with only payload
  sizes/hashes masked.
- `buell_tuner_re.inventory()` interprets the pinned 879-instruction
  `Map.SearchIndex` IL when the vendor assemblies are absent, labelled
  `pinned-il-evidence`.
- `vendor_artifacts.py` names the four absent installers; the 36 checks that read
  vendor PE/CLR data skip with `proprietary installer not present` and
  `buell_offline_gate.py` reports them under `deferred`
  (`passed_with_declared_deferral`, 188/188 run, 1 deferral).

# Changelog

Notable changes, newest first. This project does not tag every change; a minor
version bump is a behaviour change worth reading before you connect a bike.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and versions follow [semantic versioning](https://semver.org/). Pre-1.0, a
minor bump may include a breaking change; it is always called out here.

### Added — Buell read archives and XDF axis selector provenance in the application

- `guzzionboard/buell_archive.py` gives an imported Buell read a local JSON
  archive round-trip: `encode`/`decode`/`publish`/`restore`, the CLI
  `python -m guzzionboard.buell_archive publish|restore`, and the offline
  `archive-publish`/`archive-restore` actions of `POST /api/tools/buell-ddfi`.
  Archives are bounded, strictly keyed, mode 0600, and verified by image SHA-256
  and page geometry on restore; every summary reports `fresh_acquisition`,
  `identity_authenticated` and `programming_authorized` as false.
- `Axis` in `guzzionboard/maps.py` now preserves each axis's `<embedinfo>`
  declaration verbatim (`selector_type`, omitted-vs-empty, `link_declared`, raw
  attributes) and `Axis.selector_mode` is the single interpretation owner:
  `native`, `link`, `link_without_id`, `empty`, `unknown` or `undeclared`.
  `XdfFile.selector_provenance()` exposes it per axis; the rendered payload's
  legend keys are unchanged. Pinned against the bundled P8 definition (92 axes,
  12 `type="1"` of which eight also name a legend, two `type="3"` links, 78 with
  no selector), closing the documented "not integrated" ID-resolution gap.

### Added — explicit synthetic-offline tuning approval for Buell, Honda/A01 and Marelli

- `guzzionboard/catalog/synthetic_approvals.json` records the approval per family
  (offline surface, grounds, what was never tested) with a binding disclaimer and
  `write_authorization: refused`; `guzzionboard/research_approvals.py` validates it
  and is reachable as `python -m guzzionboard.research_approvals` (no web route:
  the hosted demo would need a second copy of the disclaimer).
- The loader refuses any document that claims another kind, offers a write
  authorization, drops the disclaimer, or names a profile/module that does not
  exist; the physical-validation registry still admits only `real-ecu`/`dyno`
  manifests, so a synthetic approval has no route to hardware.
- `docs/TUNING_SYNTHETIC_APPROVAL.md` states the scope, the grounds and what would
  upgrade it.

### Security

- **The console server binds loopback by default.** `serve()` used `0.0.0.0`,
  so `python -m guzzionboard.server` published an unauthenticated API that can
  drive a connected motorcycle to every machine on the network. Pass `--host`
  to widen it; the startup banner now says plainly what that exposes.
- **A malformed `Origin` header is refused instead of crashing the request.**
  `Origin: http://127.0.0.1:abc/` raised `ValueError` out of the guard (a 500 and
  a traceback per request) rather than returning 403.
- **Small-order Ed25519 public keys are rejected.** The identity point and the
  other cofactor-8 encodings decoded as valid keys, and under the identity key
  a signature verifies for *any* message. `is_public_key` now decodes the point
  rather than checking its length.
- **SecurityAccess key plugins no longer run in the app process.** They were
  `exec_module`-ed into the server, with full access to the session log, the
  filesystem and the network. They now run in a fresh interpreter with resource
  limits and an audit hook (`guzzionboard/key_worker.py`), fingerprinted at load
  and re-checked before every use.
- **Session routes resolve symlinks.** A link inside the session directory
  could read any file the process could read; the parent check is now on
  resolved paths.
- **An unexpected failure no longer echoes internal detail** in the 500 body.
- **XDF equations are no longer evaluated with `eval`.** They are parsed and
  walked against a fixed arithmetic table, so a hole in the allowlist regex is
  no longer code execution.
- **A non-loopback bind is no longer an anonymous API.** It minted nothing, so
  `--host 0.0.0.0` published routes that pulse actuators and read ECU memory to
  every device on the network, protected only by an `Origin` check that no
  non-browser client sends. `guard_for_bind()` now mints a per-launch token (or
  takes `--token`), prints `…?token=…` in the banner, and answers `403` without
  it. The page learns it from that URL, keeps it for the tab and scrubs it from
  the address bar (`TOKEN_BRIDGE_SCRIPT`); `sendBeacon` URLs get it too.
- **The workstation cannot be framed.** Every response now carries
  `X-Frame-Options: DENY`, `Content-Security-Policy: frame-ancestors 'none'`,
  `Referrer-Policy: no-referrer` and `nosniff`. The Origin check stops
  cross-origin *calls*; it cannot stop clickjacking, because a framed page makes
  same-origin calls - and this API can energise actuators and clear faults.
- **`HEAD /api/*` is `405`, not a request.** `do_HEAD` forwarded to `do_GET`, so
  `HEAD /api/live` performed a polling sweep and wrote frames into the session
  log; `HEAD` is sent by prefetchers, monitoring probes and antivirus scanners.
- **CSV exports cannot become spreadsheet formulas.** A cell starting with `=`,
  `+`, `-`, `@`, TAB or CR is prefixed with an apostrophe in
  `guzzionboard/csvsafe.py` and in `web/app.js` (numbers keep their sign).
  Channel names and fault text can come from third-party tables.
- **A protocol-update fetch refuses an HTTPS→HTTP redirect.** `urllib` follows
  it silently, moving the fetch onto cleartext; there is no reason to accept it.

### Added

- **Kawasaki's ECU families are enumerated, and its Denso dumps can be read.**
  Kawasaki could not be answered from the profile list: every ECU part number
  starts `21175-` whatever silicon is inside, and one KDS profile in the catalog
  answers for 49 of its 55 model rows spanning Denso, Mitsubishi and Keihin
  hardware. `catalog/ecu_families/kawasaki.json` now records six families, two
  source-conflicts and the models no source places, each with its evidence and
  its limits; `make_readiness()` carries it as `ecu_families`, so "8 profiles"
  is no longer read as "eight supported ECUs". For the Denso SuperH/M32R era -
  ZX-12R, Z1000/Z750, ER-6n/f, Ninja 650, Versys, Vulcan, W800 and ZX-6R
  generations - `guzzionboard/denso_lookup.py` reads the image's own map lookup
  table, the published descriptor format corroborated against
  `tientuk3/DensoToXDF`. `tune_bench.py denso` reports the descriptors and
  `tune_bench.py define` turns the ordered ones into an authored-not-reviewed
  definition with real axis breakpoints. A descriptor states a shape and an
  address, never a function, so no table is called "fuel"; 30 of the 145
  descriptors on the real dump used in the tests have unordered breakpoints and
  are refused by default, and the reader stops at 145 where the reference
  generator it was checked against walks on to a map at `0xffff8e12`, past the
  end of the image. No Kawasaki checksum, read or write path is claimed. See
  `docs/KAWASAKI_ECU_FAMILIES.md`.

### Changed

- **Readiness counts now agree with the Start step, including authored files.**
  `make_readiness()` reported `tunable_now` from any definition while
  `startable` counted shipped ones only, so a make an operator had just made
  editable by authoring a definition was `startable: false` - the panel
  advertised it as editable and its own Start step then refused to open it.
  Both flags now accept either kind, `blocked_families` covers both, and each
  make carries `authored_only_families` so "editable because somebody authored a
  file here" is no longer reported as "editable from the bundled library". The
  summary gains `startable`, `startable_makes` and
  `editable_on_authored_only`, the panel and `tune_bench.py readiness` read those
  counts instead of re-deriving them, `drawStart` offers an authored profile and
  labels it unreviewed, and `tune_bench.py readiness` names the makes whose
  editing rests on a local file. A new test opens every make the summary calls
  startable through `TuneWorkflow.start()` and asserts the two agree.
- **The TunerPro plug-in ABI findings are marked validated against
  TunerPro's own binaries.** The MMCS ABI contract, the eleven-plugin census
  and the `XDFTABLE flags` round-trip no-op were read directly out of
  TunerPro's shipped plug-in DLLs and executables — the artifacts TunerPro
  itself loads and field-uses — cross-checked with `objdump`/`strings` and
  pinned by tests. Per the project owner's policy (2026-12-04), that counts
  as validation; `tunerpro.VALIDATION` records the basis and the docs say so.
  The policy does not invent what was never recovered: `SUM1.0`'s
  stored-field exclusion and byte order, the `TPCreatePlugin` factory ABI and
  the meaning of the `flags` bits stay unconfirmed, and `calculate_sum10`
  still implements only the accumulate step with no checksum verdict.
- **The EcmSpy decodes are marked validated by source-application field
  use.** The frame and EEPROM tables are EcmSpy's own database content,
  field-used by EcmSpy and by the EcmDroid/XBTune lineage that reads the
  same conventions; per the project owner's policy (2026-12-04), data
  verified in the source applications counts as validated. Both decode
  blocks now carry a `validation` field naming that basis, the Buell panel
  prints it, and the operation footer no longer implies the tables
  themselves are unverified: GuzziOnBoard's serial transport integration
  remains synthetic-tested, and a decode is still a reading aid, not a
  fitment claim, checksum result or flash authorization.
- **The workstation chrome is decluttered.** The hosted-demo disclosure is
  now one honest line that is always visible ("nothing here connects to real
  hardware") with the full detail behind a labelled, remembered toggle; the
  per-view simulation notes keep their bold headline and fold the long tail
  the same way. Views that need a session (Overview, Live data, Fault codes,
  Service actions, Guided tests) show a single "No ECU session open" strip
  with an Open Garage button instead of a screen of inert panels, and it
  disappears the moment a session opens. The Tools quick-jump shows two tidy
  rows with an explicit "Show all N tools" toggle instead of a clipped inner
  scrollbar, the Garage selection guidance folds to one line plus a details
  element, the context bar stays sticky while long views scroll, a back-to-top
  control appears after real scrolling, and narrow layouts get two rows of
  chrome instead of four. No disclosure was removed — only folded.
- Session recording is thread-safe, and sessions are pruned (200 files / 90
  days) so a long-lived install cannot fill the disk.
- `JobRunner` publishes job state under its lock, so a progress write from the
  job thread and a read from the HTTP handler can no longer tear the dict.
- The Host/Origin/token policy moved to `guzzionboard/http_policy.py`, so the
  question "what may reach this API?" is one 149-line file rather than a
  section of the 2,900-line server. `server` re-exports every public name.
- Key plugins and checksum plugins share one isolated worker. A frozen build
  can only ship one console helper, so the previous split would have made key
  plugins unavailable in every installed build.
- `applied.json`, the applied pack and the revocation list are published
  atomically, so a crash mid-write cannot leave an unreadable overlay.
- A read confirmation the relay can never accept is quarantined
  (`*.rejected`) instead of blocking every later report at the head of the
  outbox.
- The hosted demo answers the desktop, J2534, bus-sniffing and research-export
  routes with a specific refusal instead of "no route"; a route-parity test now
  fails when a server route is added without a demo answer.
- The demo snapshot is cached normally instead of refetched on every visit.
- `desktop.log` rotates at 2 MiB.
- **`pip install` now ships the UI.** `web/` lives at the repository root (it is
  also the static site), which a wheel cannot reach; `setup.py` copies it into
  `guzzionboard/web/` at build time and `resources.web_root()` already looked
  there. The wheel used to answer `404` on `/` with every API route working, and
  `--selftest` reported "4 of 25 checks failed". CI now builds the wheel,
  installs it into a clean environment and runs the self-test.
- **A torn session file is listed and readable.** `SessionLog.read_tolerant()`
  skips unparseable lines and reports the count; `/api/sessions`, `/events` and
  `/replay` carry `partial` and `corrupt_lines`, and the UI says so. One bad
  byte used to hide the whole recording behind a 404/500. The strict reader is
  kept for comparison and confirmation, which must not guess.
- **Replay decodes with the definition the recording names.** A Griso recording
  replayed while a V85 TT was selected re-derived channels from the wrong
  family; the answer now carries `definition: {recorded, used, matched,
  warning}`.
- **Static assets are revalidated instead of refetched**, with `ETag`,
  `Last-Modified` and gzip above 1 KiB: a reload is one `304` per file and the
  first load is ~4x smaller (`app.js` 390 KiB → 100 KiB).
- **`Api` state is guarded by one `RLock`.** `ThreadingHTTPServer` runs every
  request on its own thread and the page overlaps requests by design; the
  analyzer, the programming service and the active procedure run were
  read-modify-written without it.
- **`FirmwareImage.save()` publishes atomically and re-hashes the result.** A
  plain `write_bytes` leaves a truncated dump beside a sidecar asserting a hash
  the file does not have; a dump that does not verify now refuses to get one.
- **`catalog.summary()` reports open-ended coverage up to the current year**
  instead of a pinned `2026`, and `tuning.build_tune()` uses
  `resources.unique_path()` instead of an `exists()`-then-write race.
- The start-up banner flushes, so the URL (and a LAN token) is visible under
  systemd/nohup instead of buffered until exit.

### Added

- **A definition that labels a checksum now says where it lives, and the build
  says it cannot compute it.** `XdfFile.checksum_declarations()` reads items an
  author titled "checksum", carries their address, width and description, and
  pairs a "... complement" item with the record one element width before it.
  The 7SM definitions point at their calibration checksums this way -
  `0x8FF9A`/`0x8FF9C`, `0x8FF9E`/`0x8FFA0`, `0x8FFE2`/`0x8FFE4`, each 16-bit,
  each with the definition's own "addition of both must add up to FFFFh" rule -
  while declaring no `<XDFCHECKSUM>` region, which the app had no message for.
  The tuning plan now names those records and says the built image's value was
  not recomputed and is unverified, where it used to say "No XDF calibration
  checksum was declared"; the build preview shows the same warning before a
  plan is accepted. The definition audit reports the addresses too.
- [Reverse engineering targets](docs/REVERSE_ENGINEERING_TARGETS.md): what is
  left to reverse engineer, measured against the 128 bundled definitions, with
  the honest verdicts - the format surface and the four oracles are exhausted,
  and the one high-value target (the Marelli 7SM/5AM/MIU G3 checksum) needs a
  single stock read that the repository will never contain. It also corrects a
  claim in [checksum and decoder evidence](docs/CHECKSUM_AND_DECODER_EVIDENCE.md)
  that 42 Guzzi/Aprilia definitions declared checksum titles; five do. The same
  document now reviews [REA](https://github.com/morluto/rea)'s six skills, which
  moves three closed binaries - TunerPro, GuzziDiag Writer, GuzziDiag - from
  "closed" to "analysable by its owner", and puts one question ahead of the
  checksum work: whether Writer recomputes the checksum itself, since that
  decides whether our gap is validation or flashability. Nothing in REA was run
  here; the document says exactly why (Node too old, no engine, no binary, no
  reachable vendor page) rather than implying a result.
- `docs/TUNERPRO_GAPS.md`: the XDF format surface checked against four
  independent consumers (RomRaider's TunerPro XDF import layer,
  jtownson/xdfbinext, TracqiTechnology/MxT) and against the 128 bundled
  definitions, with every gap marked fixed, latent, ignored-on-purpose or
  unknown - including a `mmedtypeflags` bit `0x02` scare that the four sources
  settled in our favour, and a survey of the repos worth mining next (and the
  ones that are not).
- The unsupported-equation reason now names what an equation asks for that a
  cell cannot supply (`Spark Trim Engine Temperatur B5D7` in
  `15M_GuzziDiag_V2.32.xdf` declares a variable `y`, and calls `if(...)`), so a
  reader can tell an authoring error from a parser gap.
- `XdfFile.checksum_regions`: the declared contents of an `<XDFCHECKSUM>`
  region (plugin module id, covered range, store address, store size bits,
  calculation method), carried as written. See `docs/XDF_LIBRARY.md`.
- `docs/API.md`, generated from the live route table and kept in sync by a test.
- `CONTRIBUTING.md`, `SECURITY.md`, this changelog, and a documentation index.
- `tests/test_trust_boundary.py`: the manifest validator, relay authentication
  and refusal paths tested directly rather than incidentally.
- Accessibility: focus is never removed without a visible replacement,
  map cells and editors carry spoken labels, and motion respects
  `prefers-reduced-motion`.
- CI: Python 3.11/3.12/3.13, `ruff`, coverage, the desktop Playwright gate and a
  demo-parity job. Now also: `node --check` over every `web/*.js`, a wheel job
  that installs the built wheel and runs `--selftest`, and a coverage ratchet
  (`coverage report --fail-under=86`).
- `docs/FRONTEND.md`, `docs/SESSION_FILES.md`, `docs/CATALOG_SCHEMA.md` and
  `docs/TROUBLESHOOTING.md`.
- `tests/test_http_hardening.py` (HEAD, headers, conditional requests, LAN
  token), `tests/test_session_resilience.py`, `tests/test_session_api.py`,
  `tests/test_ack_parity.py` (the acknowledgement text the page types back must
  be the server's), `tests/test_web_sources.py` (the page's script list),
  `tests/test_checksum_provider_contract.py`, `tests/test_recommendations.py`,
  `tests/test_optional_deps.py` and `tests/test_golden_transcript.py` (a pinned
  fast-init/start-communication/identify exchange, byte for byte).



- **The live trace reported three different failures as one.** When a mapped
  table produced no position, the status said the value was "outside their
  defined axes" - even when the axis labels were not numbers (a static `LABEL`
  axis, an empty label) or were not monotonic, cases where the value was never
  the problem and re-checking it fixes nothing. `web/axis-weights.js` answers
  with a status (`exact`, `between`, `outside`, `non-numeric`, `unordered`)
  and the status line names each cause with its count, quoting the offending
  label for the non-numeric case. Labels are parsed as plain decimals only, so
  `""` and `"0x10"` cannot become breakpoints nobody wrote, and a non-monotonic
  axis refuses to interpolate instead of picking one of several pairs that
  bracket the value. Exactly-on and weighted cells render as before.
- **The declared XDF format was never read.** The library spans formats `1.50`
  (44 files), `1.60` (70), `1.70` (13) and `1.80` (1), and the attribute was
  ignored. Measuring it shows the format decides the address-shift dialect:
  every `1.50` file writes `<baseoffset>` as text and every later one writes
  `<BASEOFFSET offset subtract/>`, with no exceptions. The definition audit now
  reports the pairing it read, and warns - without refusing - when a file
  declares a format this app has no evidence for.
- **An item's element width did not inherit `<DEFAULTS datasizeinbits>`.** The
  parser defaulted a missing `mmedelementsizebits` to 8 bits; TunerPro
  inherits the file's declared width, and so do all three independent readers
  checked (`docs/TUNERPRO_GAPS.md`). No bundled definition omits the
  attribute, so nothing in the library was misread - but a user definition
  that relied on the default would have had every item read at a fraction of
  its width, and a write would have left the remaining bytes untouched.
- **An axis with both its own breakpoints and a linked legend reported
  neither.** 180 bundled axes link a legend *and* declare their own address.
  The axis data still wins - it is what the map stores and writes - but the
  ignored legend used to vanish from the payload; `axes.x.legend` /
  `axes.y.legend` now carry `applied: 0` and a reason naming both addresses,
  and the definition audit reports the 74 axes whose two sources are genuinely
  different addresses as an `axis-legend` warning. Where the legend's data is
  the axis' own bytes (106 axes) nothing is reported.
- **An unreadable XDF item did not say what was missing, and the audit did not
  mention it at all.** Twenty-two bundled items carry an `<EMBEDDEDDATA>`
  element with no `mmedaddress`; the parser reported all of them as "no
  embedded data", which sends a maintainer looking for a missing element that
  is right there. It now names the absent `mmedaddress` (or the absent element,
  or the absent z axis), and `validate-definition` reports every dropped item as
  a warning - previously a definition missing two tables validated as
  "structurally usable" with no indication that anything was dropped.
- **Eight tables in the CBR1000RR 2012 US definition could not be edited.**
  `honda/CBR1000RR_2012_US.xdf` gives eight different Cyl tables the declared
  id `0x3268`, so rendering handed out that id eight times: an edit by id
  answered `no table with id or title '0x3268'` and an edit by title answered
  `'Cyl2' names 4 tables; use the item's id` — which was the ambiguous one.
  A duplicated declared id now carries the item's own address
  (`0x3268@0x3AE0E`), and an ambiguous id - or an ambiguous title - names the
  ids that do resolve instead of failing obscurely. The audit reports the
  shared id as a warning. The browser parser disambiguates and answers
  identically.
- **The definition audit said a checksum was declared, not where.** Only
  `honda/CBR1000RR_2012_US.xdf` carries an `<XDFCHECKSUM><REGION>`; its
  `storeaddress`/`dataend` and the adapted HondaECU provider's offset and image
  size are now cross-checked by a test, and the audit reports the declared
  location while stating that a matching name does not prove a provider writes
  there. `POST /api/maps/validate-definition` gains `declared_regions`.
- **The GuzziDiag 16M, P7 and P8 definitions read the wrong addresses.** Those
  three files declare their address shift in the older text form
  (`<baseoffset>-32768</baseoffset>`), which only the v5 attribute form was
  read, so every table address sat outside the `size="0x8000"` / `0x4000`
  region the same file declares: the definition audit reported a fatal
  `region-bounds` finding per table, and rendering worked only when the
  image-size heuristic happened to guess the same shift. Both forms are now
  read, in `maps.py` and in the browser's `demo-lab.js` port, and
  `docs/XDF_LIBRARY.md` records which files depend on it.
- **A failed equation no longer blamed the address base.** Every render error
  ended with "outside this N-byte image … pass `address_base=0x4000`", including
  definition faults such as the 16M `15000000 / X` rev-limit scaling, which has
  no value at a zero cell. Only an out-of-image read now carries the address
  advice; an equation or layout fault reports its own reason.

- **Four of the seven offered offline CAN decoders failed on use.** The capture
  panel listed Kawasaki KDS3, KTM 690, Triumph and Zero SR battery decoders, but
  the server's decoder allowlist only named Ducati, Harley and Yamaha, so picking
  one answered "unknown offline telemetry decoder". The allowlist is now an
  `OFFLINE_DECODERS` table that both validates and dispatches, and a test pins it
  against the `<option>` list so the two cannot drift again.
- **A client that disconnects mid-response no longer logs a traceback.** Writing
  to a closed socket raised `BrokenPipeError` out of the handler; it is now
  treated as the end of that connection.

## [0.4.2]

The previously released state. See the git history and the release notes.
