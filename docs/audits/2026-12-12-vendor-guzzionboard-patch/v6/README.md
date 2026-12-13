# GuzziOnBoard patch v6

Two commits on top of v5 (`e8c4490`, itself on `5e21e5c`). Apply in order:

```
git am -3 0001-*.patch 0002-*.patch
```

Verified by a fresh tree: `git archive e8c4490 | tar -x`, `git am -3`, then
`HEAD^{tree}` compared against the source — both `97728276…`.

Full suite: **2,594 passed, 7 skipped in 419.44 s** (v5 was 2,584 passed; +10
are the new tests, no regressions).

## 1. `in_image_checksum` — a search that cannot be run should say so

`stored_sum_candidates` was rewritten from O(n²) `start × end` enumeration to a
residue lookup, and it is _exact_: byte-identical to a preserved quadratic
reference across randomised trials and pinned by a test on four seeds.

What that work exposed is that exactness is not the binding constraint — the
**answer** is quadratic. The relation only constrains a residue, so for a real
image nearly every `start` qualifies. Measured:

| buffer                  | `minimum_span` | candidates | time         |
| ----------------------- | -------------- | ---------- | ------------ |
| 16 KiB                  | `0x40`         | 4,270,000  | 1.9 s        |
| 16 KiB                  | `0x8000`       | 0          | 0.48 s       |
| 16 KiB (`sum16le` only) | `0x40`         | 14,604     | 0.14 s       |
| 128 KiB                 | `0x8000`       | —          | killed (OOM) |

So the API now makes the failure diagnosable instead of fatal:

- **`limit=`** on the generator and both wrappers raises
  `ChecksumEvidenceError("more than N stored-sum candidates; raise
  minimum_span or narrow algorithms")` rather than being OOM-killed.
- **`starts=`** restricts the region base and is applied _before_ a candidate is
  counted or de-duplicated. This is the change that makes a real image
  searchable at all: with the base pinned, a 128 KiB two-image intersection
  completes in ~50 s, where the unqualified scan cannot complete.
- **`shared_geometry`** takes `starts` / `algorithms` / `limit` and streams its
  intersection instead of materialising a set per file.

Ten tests cover this, including a planted byte sum recovered from two
genuinely different 128 KiB images, and the restricted search agreeing with the
unrestricted one on the planted field.

### Honest scope

This is a _search_, not a discovery: it reports where a sum-shaped field could
be, and needs other evidence to say which one a format really uses. The one
concrete win this round is that it can no longer hang a machine or a CI job. Do
not read it as "1 MiB scans are now feasible" — they are not, and the docstring
says so.

## 2. `docs/NEW_TARGETS_2026-12-12.md` — second pass, archives opened

The first pass read the loose files in `Targets/` and left the multi-part
archives closed. This pass reassembles and opens them, so nothing in the target
set is now unexamined. **No new algorithm**, but three prior beliefs corrected:

- **VCM Suite** was recorded as having an encrypted start header. That was a
  consequence of a missing part: with all 16 parts the archive opens and lists a
  WiX MSI. The wall moved rather than vanished — `cab1.cab` / `cab2.cab` are
  high-entropy from byte 0, and `cab1` is exactly 10,000,000 B where the archive
  declares 116,496,891, so this copy is truncated.
- **`2003_xb9_stock.txt`** is 3,558 B in `Targets/` versus 1,138 B previously
  read, which looked like repaired truncation. It is not: the data is still
  1,138 bytes, with rows 3 and 6 stopping at 90 and 24.
- **`BUE2D_…xpr`** was grouped with the aftermarket `.MaxxECUsave` XML. It is
  binary, and `BUE2D.xml`'s page table accounts for its length exactly
  (40 + 14×256 + 172 = 3,796). The geometry is now known — and with it known,
  byte / LE16 / BE16 sums over all 153 page boundaries and the full CRC-16
  catalogue are all negative. The `8B FF 74 FF` once read as a checksum pair is
  the page-0 header tail after the calibration ID `M31EC332`.

And one thing strengthened rather than added: the 7SM Tuono image in `Targets/`
is byte-identical to the copy already vendored (SHA-256 `680517fb…`), so it adds
no coverage — but its two checksum words were reproduced by an implementation
that does not reuse the module (`0x8B00` / `0x74FF`, ranges `0x6000..0x7FFF` +
`0x18000..0xAFFFF`, sum − 1, checksum words read as zero, gate word `0x1FA`,
label `IAW7SMHW310`). That is the strongest confirmation of the 7SM rule
available, on real hardware data.

## Coverage

**Unchanged, deliberately: `tunable_offline` is 13 before and after, and
`readiness_report()` reports 13.** Nothing merged this round can verify a family
that could not already be verified — the 7SM image is a duplicate and the rest is
either closed, truncated or for aftermarket hardware. `docs/NEW_TARGETS_2026-12-12.md`
records what is left and what must not be retried.
