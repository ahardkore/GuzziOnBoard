# Honda Shindengen ACG V850/RH850 (`30400-*`, offline only)

Offline inspection, checksum verification/repair, bounded calibration editing,
and TunerPro 1.60 `.xdf` export for 256 KiB Renesas RH850 (`SH850T01R100_PV103`)
and 384 KiB Renesas V850 (`SV850T06C121RV101`) Honda Shindengen ACG/PGM-FI
`.bin` dumps (`guzzionboard/honda_shindengen.py`,
`guzzionboard/honda_shindengen_tune.py`).

**Status:** offline only (`flash_ready=false`, `hardware_tested=false`). No ECU
transport, flashing path, or seed/key algorithm is implemented, and no firmware
binaries are bundled. Distinct from `honda_keihin` (single-byte modulo-256 sum
on Keihin `38770-*` and `30400-K61-601` PowerPC BAM dumps).

## Verified stock reference images

All six dumps were checked offline from the pinned MIT mirror
`kaivyy/ApexECUVault@9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b` (none bundled):

| Part number | Model | MCU / Size | ECMID | Cal rev | Slot | Stored `u32le` | SHA-256 | MD5 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `30400-K1A-N01` | BeAT 110 eSP (CBS) | RH850 / 256 KiB | `01037A0000` | `0F01` | `0x3BF1C` | `0x65861AD5` | `5ee9a7e786bca8c469747ae35be0875605aa50476163b11c0fe8955aaa09ac75` | `3302e568cfffa84c36ef463c4a759d88` |
| `30400-K1A-N11` | BeAT 110 eSP (CBS-ISS / Deluxe) | RH850 / 256 KiB | `0103790000` | `0F01` | `0x3BF1C` | `0x570B70F8` | `8bc79882a7e8f45dd64f6bbc67438282c575af415211efe7f1ae3f526d239a3d` | `b98710752a3dba49cb3b938b0f20d6af` |
| `30400-K1A-N12` | BeAT 110 eSP (CBS-ISS / Deluxe) | RH850 / 256 KiB | `0103790000` | `0F02` | `0x3BF1C` | `0xE84D17E0` | `e6a3dc2202d08beaae0ac6bdd461f2b30bfe4a8973c1439f8da4921c7adaea15` | `d170bbb3c338fb4e7b6a9070d8c9b3a6` |
| `30400-K97G-N01` | PCX 150 CBS | V850 / 384 KiB | `0102C70000` | `0F01` | `0x1C33C` | `0xEF1F5F7E` | `0c2c0ca4767e2dc6310eb4a7076161c844b56990a55273e3600dc90447de68de` | `58a174dea9f7980b4025d60dc03af71e` |
| `30400-K97G-N31` | PCX 150 ABS | V850 / 384 KiB | `0103470000` | `0F01` | `0x1C354` | `0x1D0E4D7B` | `717bfc2d4d695da5bca6297e92fa626be6724d791af914cd19b464a652a9e8f8` | `5215fec0e7ee8e5875bf402e11a04784` |
| `30400-K60R-B71` | Vario 125 eSP | V850 / 384 KiB | `0103090000` | `0F01` | `0x1BF70` | `0xF53370FC` | `8beede78b26ef2fb515efe1736131657208ca5dbbeb31ed5495ac304cd35baf1` | `adf476ba9c89765108e3542399829453` |

## Checksum algorithm (`honda_shindengen`)

Confirmed directly in both bootloader and application startup 16-word-unrolled
loops (`K1A` boot `0x0140A..0x014B6` with `r28 = 0x40000` at `0x008EC`, app
`0x140B0..0x14132` with `0x10004` check at `0x14122`; `PCX-N01` boot
`0x04DB8..0x04EA8`, app `0x180CC..0x1813C` with `0x10004` check at `0x1813C`):

1. **Envelope:** size in `{0x40000, 0x60000}`, Renesas `jr32` reset vector
   (`0x02E0`) at `0x00000` targeting `(0x0400, 0x10000)`, `u32le(0x10000) ==
   0xA5A5A5A5`, `u32le(len - 4) == 0x5A5A5A5A`, and a valid `SH850`/`SV850` boot
   stamp or `91 91 0D 00` banner marker in `[0x0400, 0x2000)`.
2. **Bypass flag (read-only gate):** `raw[0x10004]` must be `0x00`. Non-zero
   values bypass firmware verification on the ECU; this tool reports `ok=false`
   and refuses to repair or write bypasses.
3. **Whole-image LE32 zero-sum:** `sum32le(raw[0 : len(raw)]) == 0x00000000`
   modulo `2^32`.
4. **Compensating slot anchor:** the 4-byte-aligned `u32le` slot has no direct
   code pointer and shifts between variants. It is located by matching the unique
   calibration trailer structure inside `[0x10008, len - 32)`:
   `00 00 [u32le slot] d0 07 <u16> <u16 x> <u16 2x> <u16> 01 00 <u16> <6 B opaque> 0f <ver> ee 00`.
   Between `30400-K1A-N11` and `30400-K1A-N12` (209 differing bytes), the
   outside-slot `u32le` delta (`0x6EBE5918`) and slot delta at `0x3BF1C`
   (`0x9141A6E8`) sum to `0` modulo `2^32`.
5. **OBD-II CVN (not a stored checksum):** `PCX-N01` routine `0x36C3C`
   (`sum16 +/- xor16`) populates a live OBD-II Mode `09` PID `06` response buffer
   (`0x49 0x06 0x01` + 4 bytes, caller `0x34B08..0x34B60`), not a stored-checksum
   gate.

Read-only bootloader bytes (`[0x00000, 0x10000)`) are never modified, and
`ecu_image_checksums.proposals()` declines to propose repairs if any byte below
`0x10005` or inside the 4-byte trailer magic changed. Bootloader constants at
`id_offset + 4 .. id_offset + 10`, the 6 paired bytes at `slot + 18 .. slot + 24`,
and XOR-`0xFF` boot strings are treated as opaque protected bytes and never
exposed. Unregistered 256/384 KiB Shindengen dumps with a unique slot anchor are
supported for checksum verification and repair only (table editing is refused).

## Firmware-referenced calibration tables

Every 2D/1D table and both shared axes are checked against the exact `mov imm32,
rN` instruction operand loading its address in application code (`K1A` `35 x 29`,
`PCX150` `35 x 25` with the last 6 RPM breakpoints padded at `9600`, `Vario 125`
`29 x 25`).

| Table | Type / Unit | K1A (`35x29`) | PCX-N01 (`35x25`) | PCX-N31 (`35x25`) | Vario-B71 (`29x25`) |
| --- | --- | --- | --- | --- | --- |
| `tps_axis` (shared, `X * 100/1024` %) | `u16le` | `0x39BFE` (29) | `0x19634` (25) | `0x19644` (25) | `0x1A6D0` (25) |
| `rpm_axis` (shared, 1 RPM/LSB) | `u16le` | `0x39C38` (35, `900..9200`) | `0x19666` (35, `900..9600`) | `0x19676` (35, `900..9600`) | `0x1A702` (29, `900..9850`) |
| `fuel_primary` | `u16le` raw | `0x3815E` | `0x196AC` | `0x196BC` | `0x19208` |
| `fuel_secondary` | `u16le` raw | `0x3894C` | `0x19D82` | `0x19D92` | `0x197B2` |
| `fuel_fallback_rpm` | `u16le` raw (1D) | `0x3913A` | — | — | `0x19D5C` |
| `ignition_primary` | `u8` raw | `0x39CA1` | `0x1A47B` | `0x1A48B` | `0x1A759` |
| `ignition_secondary` | `u8` raw | `0x3A098` | — | — | — |
| `ignition_fallback_rpm` | `u8` raw (1D) | `0x39C7E` | `0x1A458` | `0x1A468` | `0x1A73C` |
| `rev_limit_primary` `[resume, cut]` | `u16le` RPM (1x2) | `0x37E18` (`9100/9200`) | `0x1890A` (`9400/9600`) | `0x1891A` (`9400/9600`) | `0x18F30` (`9850/10200`) |
| `trim_3d` (`--all-maps`, `X / 128`) | `u8` ratio | `0x3A83C` | `0x1AA66` | `0x1AA76` | `0x1AC4C` |
| `aux_u16_3d` (`--all-maps`) | `u16le` raw | `0x3AD2E` | `0x1B252` (all 0) | `0x1B268` (all 0) | `0x1AFE4` |

### Limits and caveats

- **Raw units:** fuel (`u16le`), ignition (`u8`, higher = more advance; stock
  idle counts are `77` on K1A and `91` on PCX/Vario; max-RPM WOT counts are
  `145`/`141`/`142`), and `aux_u16_3d` stay in raw firmware counts rather than
  guessing unverified timer divisors or degree offsets.
- **Secondary rev-limiter pairs:** only `rev_limit_primary` (referenced in both
  fuel-cut and ignition code) is editable (`4000 <= resume < cut <= 15000`, min
  `50` RPM hysteresis, max `+-2000` RPM step per build). Auxiliary RPM hysteresis
  pairs (`K1A` `0x37F02`/`0x38078`, `PCX-N01` `0x18A02`/`0x18B74`/`0x1920C`,
  `PCX-N31` `0x18A12`, `Vario-B71` `0x18FF2`/`0x19122`/`0x1A34E`) are not edited
  automatically.
- **Edit bounds:** `cell` / `scale` allow up to `+-15%` (min `+-5` raw counts for
  `cell`); `ignition` `cell` / `offset` allow up to `+-20` raw `u8` counts.

## CLI and HTTP API

```bash
python -m guzzionboard honda-shindengen inspect /abs/path/stock.bin --text
python -m guzzionboard honda-shindengen inspect /abs/path/stock.bin --map fuel_primary
python -m guzzionboard honda-shindengen verify /abs/path/stock.bin
python -m guzzionboard honda-shindengen build /abs/path/stock.bin \
  --edits '[{"kind":"scale","map":"fuel_primary","pct":2.0},{"kind":"rev_limit","resume_rpm":9400,"cut_rpm":9600}]' \
  --out /abs/path/mod.bin --manifest /abs/path/mod.json
python -m guzzionboard honda-shindengen export-xdf /abs/path/stock.bin --out /abs/path/ecu.xdf
```

HTTP endpoint: `POST /api/tools/honda-shindengen` (`action`: `inspect`, `verify`,
`preview`, `build`, `export-xdf`; local workstation only — hosted demo returns
`501`). `build` requires `confirm="BUILD RESEARCH HONDA SHINDENGEN BIN"`,
`expected_source_sha256`, and `expected_output_sha256`, writing an exclusive
`0600` copy and JSON manifest under `data_root()/research/honda-shindengen/`.
