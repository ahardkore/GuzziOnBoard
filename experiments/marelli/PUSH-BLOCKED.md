# GuzziOnBoard work is ready but could not be pushed

Branch `arena/890f51b0-guzzionboard` in the GuzziOnBoard clone at `/home/user/gob`
(rebuild it with `experiments/marelli/rebuild-gob.sh`; that path is outside the
workspace and is lost whenever the sandbox resets)
has one squashed commit on top of `1370a0dc6abdeb14d1bcab07ab0755fabd849d01`:

```
5482730  (squashed; one commit on top of 1370a0d)
```

The GitHub token in this sandbox is read-only for `ahardkore/GuzziOnBoard`:
`git push` returns `403 Permission to ahardkore/GuzziOnBoard.git denied`, and the
REST API refuses to create a ref (`403 Resource not accessible by integration`)
even though `GET /repos/...` reports `push: true`. Nothing was lost; the work is
preserved two ways:

* `experiments/marelli/guzzionboard-selector-15x-frames.patch` — full `git am`-able
  patch of the single commit (6,857,419 bytes; verified: applies onto 1370a0d and
  reproduces the same tree `9738c52`, suite green).
* `experiments/marelli/guzzionboard-update-NO-GENERATED.patch` — 564,860-byte
  variant with `web/marelli-evidence.json` and
  `reports/marelli-security/tool-frames-results.json` omitted, for use if the
  full patch exceeds an upload limit. It applies cleanly onto 1370a0d, but the
  tree is then **not** identical.

  **Recovery order matters** and was verified end to end in a clean clone:
  `run_verification.py` *reads* `tool-frames-results.json` as expected evidence
  rather than generating it, so running it first fails with
  `FileNotFoundError` and, if you then just rebuild the bundle, you get a
  2.5 MB file instead of 3.1 MB. The working order is

  ```
  python3 reports/marelli-security/verify_tool_frames.py . \
      > reports/marelli-security/tool-frames-results.json
  python3 reports/marelli-security/run_verification.py .
  python3 scripts/build_marelli_evidence.py
  ```

  Done in that order the bundle is byte-identical to the committed one
  (sha256 verified).
* `/home/user/gob` — the full clone with the branch checked out (ephemeral; not
  part of the REA snapshot).

The full patch is 6,764,579 bytes because it carries the regenerated
`web/marelli-evidence.json` (3,376,191 B) and the 500,677-byte census JSON
`reports/marelli-security/tool-frames-results.json`, which the bundle embeds.
Both are build outputs of `scripts/build_marelli_evidence.py` and
`verify_tool_frames.py`; dropping them and regenerating is safe if the patch has
to travel through a size limit.

Review state at the time of the block: `run_verification.py` green on all **69**
verifier pairs with byte-exact stdout, `tests/test_marelli_research_panel.py`
5 passed, and the full pytest suite 2100 passed / 1 skipped.

The 61st verifier is the per-tool census the 60th deferred, and it changes what
the group *is*. `IAW15xReader` and `IAW15xWriter` share one
`(handle, buffer, length)` convention (`0x404271`, `0x4086af`) and build their
frames bytewise from literal prefixes, a lone `0x80`, checksum tails split by
`sar 8` / `and 0xff`, and one variable-length payload.
`IAW15xEEPROMTool` instead sends **static `.rdata` constants**, four of them, and
three other frame-shaped constants in the same table go to `memcmp` rather than
to a send. `AdapterTest` sends through `0x402e0d` from a frame a formatter builds
just before the call. **`GearSpeed` is not an ECU tool**: it imports no serial
API, loads no library dynamically, and its file I/O serves a `.ini` and a log --
it is a PureBasic gear-ratio calculator, so the honest denominator is 19, not 20.
The coverage number still does not move; mapping the send paths is the input the
no-address census needs, not the census itself.

The 62nd verifier runs the byte-store test over the send paths the 61st
enumerated: 23 request sites, and **no site writes more than one byte into the
buffer it transmits** -- literal `mov byte [ebp+n],imm` frames, four `.rdata`
constants assembled at compile time, and a `mov [eax],cl; ret 8` helper for the
dynamic ones. `AdapterTest` is string-formatted, and `0x4093ce`, which the 61st
called a frame builder, is a `jmp` thunk to the `strcat` import.

**Its first conclusion was wrong and is corrected in the same commit.** It
claimed the no-address coverage could rise to 19 of 20 because the address-split
test "had not been run" for these tools. The split is present throughout, and in
`IAW15xEEPROMTool` it carries an address:

```
read  0x402b5c..0x402c5b : 06 30 <addr_be16> 10 <sum_be16>
write 0x40216c..0x40232a : [count+6] 36 01 <addr_be16> <data> <sum_be16>
```

First read `06 30 0e 00 10 00 54`, last `06 30 0f f0 10 01 45`, sums checked.
`15x-memory.md` had documented these for several sessions -- the verifier should
have read it first. So the numbers are now kept apart: **no-wide-store is 19 of
20 PEs**, while **no-address is not established for these four**. For the reader,
writer and `AdapterTest` the split carries a checksum or record key, verified per
site, but that is not a whole-tool negative.

The same commit fixes the denominator rather than restating it. The population of
20 is 12 family + 3 big + 5 no-frame; that is now checked against the archive set
on disk, and each excluded archive (RPMSensorEmu, CDM, ZT2CSV) is verified
against its import table or its absence of an executable. The previous message
here said the honest denominator was 19 -- that was wrong about the derivation,
not about GearSpeed.

The 63rd verifier is a guard rather than a new finding, because the same mistake
had now been made twice and both times the correct answer was already elsewhere
in the tree. `verify_documented_frames.py` re-checks the arithmetic of every
address-bearing frame the narrative docs record (the 15x `be16` read/write
frames, the 24-bit `36 21` / `36 35` / `36 23` frames) and then sweeps every
verifier and document for the phrasings that went wrong, failing unless the line
is marked as a correction or as a `not_claimed` disclaimer.

Clearing that sweep fixed five real instances, three of which had never been
examined: the family verifier asserted "byte stores cannot carry an address" and
"the shift-split is how an address gets on the wire" in a single breath (twice,
in its docstring and its conclusion string); `MIUG4-11MP-storeddata.md` listed
"no request from this program carries an address" under **Established**; and the
byte-store census generalised store width into address carriage. The remaining
hits are the correction quotes themselves and two `not_claimed` disclaimers,
which are the correct form.

The rule now written into the verifier: a claim about store width and a claim
about what is on the wire are different claims, and only the first is settled by
counting bytes.

The next commit closes the question the 62nd verifier left open, and the answer
is the opposite of what the census assumed: the Reader and Writer **both send an
address**. They emit `07 71 <start_be16> <end_be16> <sum_be16>`, an eight-byte
range request, from builders `0x4027d2` and `0x403b49` at sends `0x402876` and
`0x403c38`. Both send sites were already counted by the census and both were
mislabelled -- one as an "8-byte frame, checksum tail", the other as a "byte
checksum into `[ebp+6]`/`[ebp+7]`". The stores at `[ebp+2..5]` are the address
range; only the last two bytes are the sum. The worked example
`403b49(0xfa00, 0xffff)` gives `07 71 fa 00 ff ff 03 70`, which checks.

That is the third time a census contradicted a document that was right:
`15x-session-helpers.md` and `15x-helper-io.md` had both recorded the frame.
The guard now carries it and also flags the "checksum tail" mislabel.
`AdapterTest` is the only one of the four with no address frame found.

The next commit closes the last open "no address frame found" statement, and
again the census was the thing that was wrong. `AdapterTest` has one send path --
`0x402e89` -> `0x402e0d` -> `WriteFile` -- and what it transmits is the literal
string **`"This is a test!"`**, after which it waits for an
`ff ff ff ff ff ff ff ff` echo. It is the USB-KKL wiring/driver check that
`docs/CAPABILITY_PARITY.md` already names, so the address question never arises:
it carries no request. That also explains why a store-width census read it as
"string-formatted" -- it is a string, widened by `MultiByteToWideChar` before the
write, so there is no integer store to measure.

Two counts that had been conflated are now separate: this tool has one **send**
and zero **request** sites. Comparing those directly is what caught the 61st and
62nd verifiers disagreeing, and the cross-check now asserts the difference
explicitly rather than tolerating it.

Of the four serial tools, three send address-bearing frames and the fourth sends
a fixed test string -- which is the opposite of the "no address" reading the
coverage arithmetic had been built on.

The 64th verifier tests the claim the whole `no-address` argument had rested on,
and retracts part of it. `request-surface.md` said none of the three big tools
shifts an address into a frame -- the mechanism the family tools use. Tested
rather than assumed: **GuzziDiag has 2 such sites and IAWDiag 3**, all writing one
computed byte at `+0xf` of a 4-byte `30 15 <sel> <byte>` frame. Only
`GuzziCanDiag` has none.

What survives is narrower, and it is now a count rather than a characterisation
-- the same statement shape that had already failed four times. **The big-tool
splits contribute 8 bits each**; `IAWMIUG3Reader`'s `0x402310` contributes **24**
(three stores at `+0xe`/`+0xf`/`+0x10` from one argument, masks `0xffff` then
`0xff`).

    GuzziCanDiag   0 bits, no split
    GuzziDiag      8 bits, one byte at +0xf, 4-byte frame, 2 sites
    IAWDiag        8 bits, one byte at +0xf, 4-byte frame, 3 sites
    IAWMIUG3Reader 24 bits, +0xe/+0xf/+0x10 from one argument

Eight bits cannot express an address; twenty-four can and do. The verifier
asserts frame length and store offset per site, so the claim cannot drift back
into prose.

Two things made this findable. It carries a positive control (the documented
`0x402310` split at `+0xe`/`+0xf`/`+0x10`) and a negative control (the
`imul`/`idiv` near-miss at `GuzziCanDiag` `0x42e8f6`), so it cannot pass by being
blind. And it follows rather than counts: these tools hold 271/245/261 `sar`
instructions, almost all fixed-point scaling, and the five real sites appear only
once the test also demands a `lea ebp,[imm]` frame base in the same straight run.

The 65th verifier pins the denominator every coverage fraction in the report is
written against, because that partition had already been misstated once and is
load-bearing arithmetic. 23 archives hold 21 executables; 20 form the population
(12 family + 5 no-frame + 3 big) and one sits outside it (`RPMSensorEmu`, a bench
signal generator driving a phonic wheel, not an ECU). Two archives carry no PE:
an FTDI driver set and a log converter. The `no-wide-store` numerator is read
from the store census rather than restated, so it cannot drift from its evidence,
and the no-PE claims are tested by opening the archives.

The 19/20 resolves as 12 family + 3 big + 4 no-frame tools, with `GearSpeed` the
twentieth because it opens no serial port -- a negative from the import table,
not from a store census, and labelled that way rather than folded in.

One further correction, in the same family as the rest: the population verifier
had said `GearSpeed` "opens no serial port, so it has no transmitted buffer."
The second clause is false -- it imports `WriteFile`. What it does not import is
any of the eight serial-port APIs, so its writes reach a `.ini` file and the log
rather than a COM port. That is the correct reason, and it is now tested by
reading the import table in both directions.

The 66th verifier takes the strongest negative in the report -- the MIUG4/11MP
census that makes "no address window" more than a claim about two functions --
and reproduces every number in it: 245 builder blocks, 545 frame-base loads all
into `ebp`, 0 pushes of the frame base, 684 stores into frame offsets with all
684 a single byte, deepest offset `+0x10`, and exactly four register-sourced
bytes at the four cited block origins.

Two traps produced a wrong answer on the first attempt, and both looked like
refutations rather than bugs. The builders live in a **separate `.code` section
at `0x46a000`**, so a `.text`-only sweep finds zero `lea ebp,[0x467e90]`. And
blocks must run from their **own first `lea`**: `ebp` is reloaded 545 times
across 245 blocks, so scanning back from a store names a reload (`0x479cdd`
rather than the document's `0x479cc6`).

The same round closed a hole in the guard that is supposed to protect these
claims. `verify_documented_frames.py` excused a forbidden phrase when a nearby
line looked like a correction, and its allowlist contained ordinary words --
`is the one`, `refutes`, `needs the`, `contradict`. Each accepts a live claim:
"The frame builder is the one that sends no address" passed as a correction. The
allowlist now holds only markers that speak about the correction itself, and the
four sentences that defeated the old guard are kept as negative controls, so a
drift back to permissiveness fails loudly instead of reporting green.

The 67th verifier came from looking at the one headline number nobody had
questioned: "zero disassembly desync for every tool". It is a tautology. Capstone
decodes linearly, so each instruction necessarily starts where the previous one
ended and the counter cannot be non-zero. It measured nothing.

Coverage, which is what it stood in for, is much worse than the report implied:

    IAW7SMEEPROMTool   .text   9.86%   93,864 bytes unread
    IAWMIUG3EEPROMTool .text   9.94%   93,016 bytes unread
    IAW5AMEEPROMTool   .text  88.46%
    IAWMIUG3Writer     .text  91.08%

The cause is a pointer table embedded in `.text` at `0x407818`: the linear sweep
hits it, fails to decode, and silently abandons the rest of the section. Two
EEPROM tools that send address-bearing frames were therefore mostly unexamined.
Desync recovery brings every section to 100% and adds 31,865 and 31,562
instructions in the worst two. No frame builder sits above any stop, so every
census finding survives -- but by luck, not design, and that is now asserted.

Two more documented counts turned out to be wrong, and both were wrong in a way
no test could catch.

`docs/BUELL_DDFI_RESEARCH.md` said the EEPROM catalog census covers "all 5,030
rows" with a type histogram of Value 3,434 / Bits 441 / Table 525 / Axis 205 /
Map 189 / Array 232 / String 4. The real figures are **5,822** positive rows and
**3,836 / 592 / 717 / 287 / 261 / 296 / 7**. The test asserted `checked > 4000`
-- a lower bound, so any count above 4,000 passed and the prose was free to
disagree with the code.

`docs/DYNOAI_AND_UPLOADS.md` said the Harley DTC table has "178 entries and 175
distinct code strings. Three codes have multiple entries; one is the nonstandard
string `P691`." All four clauses are wrong: **167 entries, 154 distinct, six
shared strings** (`ECU Internal Fault` shared by nine), and **`P691` is not in
the table**. `tests/test_harley_j1850.py` had asserted `len(DESCRIPTIONS) == 167`
and passing all along -- so the document was contradicting its own test, and
nothing compared the two.

A third stale count: `docs/ARCHITECTURE.md` described `catalog/vehicles.json` as
"81 model variants". It holds **637, across 19 makes** -- Moto Guzzi 84,
Harley-Davidson 207, Honda 129, and so on. The 81 was the Moto Guzzi-only figure
from before the multi-make expansion and was never revisited. Pinned now,
including the make count and three per-make counts.

`TOOL_EXPANSION_RESEARCH.md`'s "46 tools in 20 brand groups" is arithmetically
right (23 general + 23 brand = 46) but reads like an off-by-one, because the
sentence did not say the general tools were one of the groups; the list has 19
brands. Reworded so the total can be checked against the list.

Checked and left alone, because they match the verifier output exactly:
COVERAGE's 15-of-20, and the family tools' "three bytes, not four" (24 bits
across `+0xe`/`+0xf`/`+0x10`, against 8 bits in the big tools).

Sweeping for the defect class behind those corrections -- a thing that exists to
catch a problem and cannot -- turned up three more.

`tests/test_http_hardening.py`, in a test named "wired only once", asserted
`once.count(b"gobBenchToken") == once.count(b"gobBenchToken")`. A literal
tautology: the real count is 1.

`verify_7sm_key_paths.py` asserted only the artifact hash; its findings (writer
has both rotation variants, reader only the 16-bit routine, EEPROM tool neither)
were reported and guarded by nothing. `verify_tool_frames.py` had no assertion at
all -- and it is the verifier that produced the "zero desync" figure.

Replacing the desync counter in both with a real coverage measure immediately
exposed `IAW7SMEEPROMTool` at 20.55%, the same truncation the coverage verifier
documents. That is the check working, not failing. The harness also refused to
overwrite two stale evidence files -- "do not overwrite evidence to hide a
regression" -- which is the behaviour one wants from it.

The sweep for guards that cannot fail then closed the last gap of that kind:
`verify_7sm_session_order.py` was the only verifier in the tree whose sole
assertion was its SHA256. Everything it reported about the 7SM writer's
identification layout was unguarded. Its findings are asserted now -- six
identity fields in order, declared lengths `[11, 11, 10, 6, 9, 6]` summing to 53
bytes, 33 session anchors, 22 status-log entries -- and the assertions surfaced an
asymmetry worth keeping: `Software: ` is a *preceding* label but never a
*following* one, because that field is read by a different path.

The verifier count itself was the next stale number: five documents said quote:
"45 verifiers" long after the suite had grown past it. Correcting five by hand would
have lasted one round, so `verify_documented_counts.py` (68th) counts the pairs
the runner executes, checks that list against the scripts on disk in both
directions, and scans every `.md` for a stated verifier count. It proved itself
immediately -- registering it made the count 68 and the verifier failed with all
five stale statements listed.

Two scoping decisions avoid the vacuous pass this report keeps running into:
"verifier" has another sense in the tree (`ecu_image_checksums.py` has 8) so only
statements with suite/runner/audit context match, and the sweep asserts it found
at least four claims so a broken pattern fails instead of passing over zero lines.

The 69th verifier rebuilds the documented frame tables from the binaries. All
four Writer helpers in `15x-session-helpers.md` reproduce exactly -- `0x40344a` ->
`03 00 00 00`, `0x4020b0` -> `03 30 00 30`, `0x401fde` -> `04 72 04 00 76`,
`0x4042d4` -> `03 05 00 05`.

Two of my own assumptions failed while writing it. The Reader does **not** carry
the Writer's helper addresses -- decoding them yields no stores at all -- because
the document's Reader column lists *caller* sites, as its header says; I read it
as builder entries and was a step from reporting a refutation. That claim was
dropped and the negative recorded. A control address I guessed (`0x401000`)
produced nothing either, which says only that it is not a builder; the control is
now a known builder paired with a known non-builder.

Five verifiers emitted `'matches': True` as a literal without computing it. The
assertions above each were real, so no claim was false -- but the evidence JSON
stated a match that no code produced, the same shape as the `desync` counter.
All are bound to their comparison now, and `verify_documented_counts.py` polices
the whole tree for literal `matches`/`verified`/`ok`/`passed` flags.

The 48 Unicorn verifiers were the one evidence class not yet audited, and
`verify_seed_key.py` is the strongest thing in the report: 1003 seeds, 1000 of
them random, emulated against an independent Python transcription carrying its
own hardcoded constants. `verify_mbc1_security_builders.py` is the thinnest at
two emulated cases; its result now states what those cases show and what they do
not.

The final sweep over "N of M" claims reached
`docs/REVERSE_ENGINEERING_TARGETS.md`, whose XDF-library table states 128
definitions / 4,430 tables, 24 / 1,244 for Moto Guzzi, 18 / 961 for Aprilia, 15
unsupported items and eight Guzzi families. **Every figure is correct** -- the
only swept table in this session that survived unchanged -- but only two of its
six rows were pinned, so a definition added or replaced would have left the rest
quietly wrong. That is precisely what happened to the vehicle catalog, documented
at 81 entries when it held 637. All six rows are pinned, and the new tests were
perturbed to confirm they fail when the expectation changes.

Content added since the first block: nineteen verifiers and their evidence.
`verify_15x_eeprom_message_contract.py` reconciles the 446/447 wording
(`0xfbe-0xe00=0x1be=446`) and corrects a transposed event-field map in
`15x-memory.md`; `verify_7sm_eeprom_key_math.py` locates the 7SM EEPROM tool's
`idiv`-based key derivation at `0x403d8f`, which the earlier rotation census
had recorded as unlocated; `verify_miug4_storeddata_path.py` decodes the MIU G4
(`0x4825aa`) and 11MP (`0x46cf9c` count step, `0x46d09a` record loop reached as
a registered callback) stored-data readers; and `verify_tool_request_surface.py`
records that the same three big tools cannot put an address on the wire at all
(0 wide frame stores across 1,311 submitting blocks).

The 55th verifier corrects a claim made by the 54th. `0x40458e` was described
as a parameter-driven body builder; it is a receive-side field/checksum parser
called with the RX buffer at `frame+0x14c`. The actual address mechanism is a
shift-split: `0x402310` takes a 32-bit address and emits `sar ebx,0x10`→`+0xe`,
`sar ebx,8`→`+0xf`, `and ebx,0xff`→`+0x10`, selector `+0xd`, count `+0x11`,
6-byte frame via `0x401bfe`, with the caller setting `0xc00000` and stepping to
`0xc80000` in `0xf0` chunks. This weakens the *sufficiency* of the store-width
argument (an address can arrive one byte at a time), so `request-surface.md`
now pairs the two tests explicitly. The three big tools have neither mechanism,
so their conclusions are unchanged.

The 56th verifier is an audit of the *labels* rather than of the byte counts,
because the byte counts have been right every time and the labels have not.
It pins three API names to the import table: `0x45201c` is `CreateFileW` (not
`CreateFileA`), the retry open is `GENERIC_WRITE`+`OPEN_EXISTING` (not
read-only; `0x40000000` is write, which was a sign-bit slip), and `0x4212a0` is
a buffered write helper (after being called a buffered writer, then a
seek/truncate helper, then doubted). It also records as **unresolved** which
slot key the readers pass to `0x40c200`; the earlier "records land at index-1"
claim is downgraded rather than kept.

The 57th verifier closes that downgrade, and corrects the guess made in its
place. `0x40c200` is `(key, buffer, length)`, and both readers pass the pointer
returned by `0x40c100` as the key -- the stream they opened, not the record
index. The reason both earlier readings were wrong is worth keeping:
`[esp+0xc]` names the record counter at the frame-index push and the stream at
the write-key push, and the two sites sit at different stack depths. The
verifier resolves every stack reference against one anchored depth model and
validates the model first, by requiring each loop body to net zero stack change
between its top and its back edge.

The 58th verifier closes the last carried observation, the `push 0xc80002` at
`0x46f9fc`: it is UI text formatted by `0x40fda0`, not a request that bypasses
the builders, and it occurs exactly once in the image. A draft claim that the
nearby `0xc00000` was the matching window start was refuted by the import table
-- it is `CS_BYTEALIGNCLIENT` in a `RegisterClassW` call -- so only the numeric
resemblance is recorded now.

The 59th verifier extends the no-address census from the three big tools to the
family tools: **15 of 20 PEs** now have a positive no-address-write result.
Family frames are also pure byte stores, and the address arrives one byte per
store via `sar 0x10` / `sar 8` / `and 0xff` -- three bytes, not four. Five PEs
(the three 15x tools, AdapterTest, GearSpeed) are explicitly **not** covered;
they build no frame in a global, and the verifier says so rather than letting
the 20-PE impression stand.

The 60th verifier then shows that those five *do* send requests -- all five
import and call `WriteFile`, and their frames are built bytewise in a heap
buffer, a stack local, or handed straight to an inline send. The frames sit at a
different address in every tool, which is why the global census could not see
them. This does not move the coverage number: it stays **15 of 20**, because a
per-family frame census for those five was not built.

The last commit on the branch is a **correction** to the one before it: the
first pass attributed the `_11MP_StoredData.bin` literal to `0x46cf9c` and read
the G4 count request as `31 03 02 24` with the count at `+0x1f`. Both were
wrong, and the corrected verifier now asserts the right values. It also adds the
evidence the "no address window" claim needed: across all 245 frame builders in
the binary, every frame store is a single byte, the deepest offset touched is
`+0x10`, the frame base is only ever loaded into `ebp` (545/545) and is never
pushed as an argument (0). A KWP read needs a 4-byte address in the frame, and
no such store exists. That is a scope-reducing finding, not a blocker: it moves
the geometry obligation to an authorized memory-service definition or capture.

To finish: push the branch with a token that has `contents: write`, then open the
PR against `main`.
