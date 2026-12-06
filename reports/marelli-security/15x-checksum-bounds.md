# 15x checksum: bound selection decoded statically

[V] `IAW15xWriter_V0.27.exe`, SHA256
`69efcb0fd137931e660fd378a3c568a2cf668b14a9af6521c274ed13f521c022`.
Verifier: `verify_15x_checksum_bounds.py` → `15x-checksum-bounds-results.json`.

`REPORT.md #15m--15rc--15p-15x-writer` and `docs/GUZZIDIAG_BINARY_ANALYSIS.md`
§3.1 already state the arithmetic and the double alignment. This file records
the three things that were still guesswork in prose and are now asserted:

## 1. Marker gate (`0x40377a..0x4037c3`)

The image word at `0xfffe` is read with the byte reader `0x4230d0` and compared
against `0xFA` twice. On mismatch the writer calls `0x403f20` first (repair),
then re-reads and compares again. The sum below therefore runs on an image whose
`FA 00` marker has been validated, not assumed.

## 2. Bound selection (`0x4037d4..0x403842`)

```
0x4037d4  cursor := 0x1000
0x4037de  loop while cursor <= 0x3fff
0x4037f5    byte := image[cursor]
0x4037fc    if byte != 0xff -> found
0x403833      cursor += 1        (0x403804: found = cursor & 0xff80)
0x403839  store field +0xc := found & 0xff80   (0x403808-0x403814)
0x403848  if field == 0 -> field := 0x4000     (and log "15M" @0x42735a)
0x4038af  sum start = field & 0xff00           (0x4038b2)
```

So there are two alignments, and the second one is what the sum actually uses:
scan result `& 0xff80` is stored in the object, and the sum loop masks it again
with `& 0xff00`. A scan that stops at `0x1080` stores `0x1080` and sums from
`0x1000`.

The model strings are part of the evidence: `15M` (`0x42735a`) is logged on the
`0x4000` fallback path, `15RC` (`0x42775e`) on the scan path. That is the
writer's own naming of which variant it is treating the file as — it still is
not proof of physical fitment for a given ECU.

## 3. Repair vs compare (`0x403903..0x40399b`)

```
0x403903  computed := word-sum (16 bit)
0x40390c  if computed == image[0xbffc:0xbffe] -> skip everything
0x403914  log "Checksum corrected" (0x427506)
0x403926  old := image[0xbffe:0xc000]        (big-endian)
0x403950  new := old + stored_target - computed
0x40397b  image[0xbffe] := new >> 8
0x403999  image[0xbfff] := new & 0xff
```

`0xbffc`/`0xbffd` is only ever **compared**; `0xbffe`/`0xbfff` is the field the
writer rewrites, and the log line appears only when the two disagreed. That
matches the arithmetic in `verify_15x_checksum.py` and adds the missing
"when is the correction written" condition.

## Verifier cases

Fifteen synthetic images (five `0xff` prefix lengths × three images) are summed
by the verifier's own model, patched into the isolated emulation of
`0x40389a..0x40399e`, and the resulting correction word is compared with
`old + target - sum`. Every case matches, including the `0x1080`-stored /
`0x1000`-summed case that distinguishes `&0xff80` from `&0xff00`.

## Limits

* Synthetic images only. No stock 15M/15RC/15P read exists, so the rule is
  transcribed, not confirmed.
* The `0x403f20` marker-repair routine is invoked but not emulated here; only
  its call site is asserted.
* Nothing establishes whether all three variants (15M / 15RC / 15P) share this
  build path; `15RC`/`15M` are the two literals the writer itself logs.
