# "No checksum" has two meanings, and only one is a gap in this project

`guzzionboard/catalog/in_image_checksum.json` records a verdict per ECU family.
`guzzionboard/in_image_checksum.py` validates those verdicts and reruns the scan
that produced them. `tests/test_in_image_checksum.py` pins both.

## Why the distinction is worth a module

Every tuning stage in this project ends at the same sentence: *nothing certifies
the result*. That sentence was true of two situations that mean opposite things
about the motorcycle.

| Situation | What it means | What it says about this project |
| --- | --- | --- |
| **unimplemented** | the image carries a checksum field and the algorithm is known to exist | a gap here; an edit may be rejected by the ECU |
| **absent** | the hardware stores no calibration checksum at all | nothing to recompute after an edit, and nothing to wait for |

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
   `ecu_image_checksums.py`; do not leave it at `absent`.
4. Run the suite. The validator rejects a record that does not meet its bar, so a
   careless entry fails loudly rather than reading as evidence.
