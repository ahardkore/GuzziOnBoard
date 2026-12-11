# "No checksum" has two meanings, and only one is a gap in this project

`guzzionboard/catalog/in_image_checksum.json` records a verdict per ECU family.
`guzzionboard/in_image_checksum.py` validates those verdicts and reruns the scan
that produced them. `tests/test_in_image_checksum.py` pins both.

## Why the distinction is worth a module

Every tuning stage in this project ends at the same sentence: *nothing certifies
the result*. That sentence was true of two situations that mean opposite things
about the motorcycle.

There are **three** states, not two, and the middle one is the one people
overclaim in both directions:

| State | What it means | What it says about this project |
| --- | --- | --- |
| **unimplemented** | a checksum is evidenced to exist; its algorithm is not implemented here | a gap here; an edit may be rejected by the ECU |
| **unscanned** | nobody has put an image in front of the scan - not "no checksum", just "have not looked" | a scan is owed, and absence is unproven |
| **absent** | the hardware stores no calibration checksum at all | nothing to recompute after an edit, and nothing to wait for |

The registry spells `unscanned` as `unimplemented` with `images_checked: 0` and a
`basis` stating what the evidence for the field's existence is. It is kept
separate from `absent` mechanically, not by good intentions: the validator
refuses `absent` on fewer than two images, so "we scanned nothing" can never be
promoted into "there is nothing". As of 2026-12-09 the three states are:

| Family | State | Images scanned | Algorithm shipped |
| --- | --- | --- | --- |
| `buell_ddfi_eeprom` | absent | 2 | - |
| `harley_delphi_can_uds` | unimplemented (commercial tools sell correction; HUD ECU Hacker's own page distinguishes the Harley MC9S12XEP unit from the MT05 it *did* crack) | 0 | - |
| `kawasaki_all` | unimplemented (no Kawasaki image exists in this project or in any public source it found) | 0 | - |
| `yamaha_kline_research` | unimplemented *in the registry's sense* - see below | 0 | `yamaha_mt` |

The Yamaha row is the odd one and needs its own paragraph. Upstream
[NetworkDir/moto-ecu-checksum](https://github.com/NetworkDir/moto-ecu-checksum)
registers its Yamaha MT algorithm as **`status: "confirmed"`** on five named
images (MT-25 2019 `BS81_128C8000`, MT-07 2014-16 `MT07A04E`, MT-07 2020 896 KiB
`B342_120C4580`, MT-07 2021 `BAT1_12464001`, MT-09 SP 2019 `MT09045A`), and this
project ships a port of it (`verify_yamaha_mt` / `repair_yamaha_mt`, pinned by
`tests/test_yamaha_mt_checksum.py`). The registry still says `unimplemented`
because a verdict row answers one question only: *did we implement this, and on
what did we check it?* The `images_checked: 0` is not a downgrade, it is the
truth - upstream tested the algorithm, this project has never scanned a Yamaha
image, and the repo it came from **contains no images at all**.

So `Verdict` carries an `algorithm` field, set only where a verifier actually
exists in `ecu_image_checksums.VERIFIERS` (the validator checks that name), and
only on an `unimplemented` row - `absent` plus an algorithm would contradict
itself. That field is what turns the checksum stage from `unavailable` to
`available / in-image` for Yamaha. It is deliberately *not* a fourth verdict
word: the vocabulary describes evidence about the hardware, and "we wrote code"
is evidence about this repository.

Reporting both as `unavailable` hides the first behind the second. Worse, it
flattens a safety difference: a family with an unverified checksum field can
*reject* an edit, while a family with no field cannot be *verified* to accept one.
Those are different risks, and an operator reading one word cannot tell which
they are facing.

## The evidence bar

`absent` is a claim about somebody else's hardware, so it needs more than one
observation. The validator refuses a record unless:

- it names at least **two independent images** (`MIN_IMAGES_FOR_ABSENT`);
- it states its own **limits** - a claim that nothing exists has to say where it
  stopped looking;
- it records **how** the verdict was reached, and at least one **source**.

`unimplemented` needs one observation and no limits, because it is only a claim
about this repository.

## The scan

Two failures make a checksum scan lie in the direction of "nothing here":

1. **One image.** Any single file satisfies a loose stored-sum relation somewhere
   by chance - the first pass over the Buell pair produced 25 409 candidates on
   one 1 206-byte file.
2. **One convention.** Some families store the sum of the bytes *before* the
   field; others store a value that makes the whole span, field included, come to
   zero. An early version of this scan tested only the second and would have
   reported "no checksum" when it meant "no checksum of that shape". Both are now
   tested, in both byte orders, with 16-bit word sums and byte sums.

The filter is **cross-image agreement**: re-key every candidate relative to its
own file's end and keep only the geometries two independently sized images share.
Then calibrate the result against same-size random bytes. A real stored field
should beat noise; the Buell pair does not.

```
$ python3 - <<'EOF'
from guzzionboard import in_image_checksum as ic
A = open("BUEIB.eeprom", "rb").read()
B = open("BUE2D.eeprom", "rb").read()
print(len(ic.shared_geometry([A, B])), ic.random_control([A, B]))
EOF
340 587
```

Fewer shared geometries than random data is the finding, and it is a finding
about the *hardware*, not a failure of the scan: nothing survives a test that
noise also fails.

## What the verdict changes, and what it does not

A shipped algorithm does not make a family tunable either, and that is the trap
Yamaha set. Its checksum stage reads `available`, and its **edit** stage still
reads `unavailable`, because no definition names a single Yamaha table: there is
nothing to edit and therefore nothing for the checksum to certify. `tunable_now`
stays `false` and the first blocker stays `definition`. The rule is structural,
not special-cased - a test walks every profile and refuses any edit stage that is
`offline` without definitions behind it.

For `buell_ddfi_eeprom` the readiness checksum stage now reads `not-applicable`
with `images_checked: 2` and the recorded limits, and the edit stage reports that
there is nothing to recompute. Buell moves from *orphan definitions* to a real
make with a profile.

`flash` stays `blocked`, and that is the part to read twice. No transport is
implemented, no ECM was read or written to produce this verdict, and a burn that
cannot be checksum-verified has only one verification available to it: reading it
back. The upstream tool that does write these ECUs does exactly that, and says so.

## Adding a verdict

1. Scan at least two independent images of the family, with the code in
   `in_image_checksum.py`, and run the random control.
2. If nothing survives, record `absent` with `images_checked`, `method`,
   `evidence` and the **limits** - CRC placed at a fixed interior offset, sums
   over spans that do not end at the field, and cryptographic signatures are all
   outside this scan and belong in that list.
3. If something survives, record `unimplemented` and implement the algorithm in
   `ecu_image_checksums.py`; do not leave it at `absent`. Name the verifier in the
   row's `algorithm` field only once it is registered - until then the family
   stays `unavailable`, because a sentence is not a verifier.
4. If the algorithm comes from a published implementation instead of your own
   scan, say so in `method` and keep `images_checked: 0`. Somebody else's tested
   images are not your evidence, and the claim text has to be able to say both
   "implemented here" and "never confirmed on a file we hold".
5. Run the suite. The validator rejects a record that does not meet its bar, so a
   careless entry fails loudly rather than reading as evidence.
