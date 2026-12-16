# Suzuki Denso SH7052/SH7055 256 KiB — offline checksum, editing, and XDF export

GuzziOnBoard includes a clean-room, **offline-only** verifier, checksum repairer,
descriptor-backed map/scalar editor, and TunerPro 1.60 `.xdf` exporter for
256 KiB (`0x40000`) Renesas SuperH (SH7052/SH7055) Suzuki Denso P-Flash `.bin`
dumps (`suzuki_denso_sh`).

* **No ECU flashing or Renesas FDT / FTDI / serial transport.** `flash_ready`
  and `hardware_tested` are both `false`. No physical Suzuki ECU has been
  written by this project.
* **No redistributed firmware binaries or binary code patches.** Upstream stock
  dumps and binary add-ons (`G1BusaShifter2.bin`, etc.) are not bundled. Unit
  tests run strictly on synthetic fixtures.
* **No opcode, antitheft, or emission/sensor-bypass patches.** Only
  descriptor-declared calibration maps, pure calibration scalars (14 on
  Hayabusa Gen 1 `>= 0x28000`; 10 on GSX-R1000 K5/K6 `>= 0x2C000`, all disjoint
  from every descriptor), and the 2-byte `0x3FFF8` checksum word are ever
  modified.

## Provenance

Hayabusa Gen 1 (`BB34BB51`/`BB34BB35`) is derived clean-room from
[mkorkalo/BusaECUeditor](https://github.com/mkorkalo/BusaECUeditor/tree/0a6088e128c1887bb014619a1179b83d26cd3e61)
commit `0a6088e128c1887bb014619a1179b83d26cd3e61` (`GPL-3.0-or-later`; compatible
with this repository's `AGPL-3.0`). GSX-R1000 K5/K6 (`D47ASE02`, `32920-41G00`)
is mapped directly from SH-2 ROM disassembly and literal-pool cross-references.
Verified against three real 256 KiB stock dumps (not redistributed in this
repository):

| ECU ID | Part hint | Model / scope | Reference SHA-256 | `@0x3FFF8` | `sum16` |
| --- | --- | --- | --- | --- | --- |
| `BB34BB51` | `32920-24FG0` | GSX1300R Hayabusa Gen 1 2002–2007 (EU) — **49 maps + 14 scalars** | `295e56a3e724d029c768c260f81f87ef6109991e438a21d240de7178df5c315e` (`G1BusaEUdefault.bin`) | `0x1543` | `0x5AA5` |
| `BB34BB35` | `32920-24FK0` | GSX1300R Hayabusa Gen 1 2002–2007 (US) — **49 maps + 14 scalars** | `b3fd1e6b2adbf6f9af7db528995016c563063e3a697b4609948b1c873dc022f9` (`G1BusaUSdefault.bin`) | `0x2256` | `0x5AA5` |
| `D47ASE02` | `32920-41G00` | GSX-R1000 K5/K6 2005–2006 (SH7055) — **61 maps + 10 scalars** (145 descriptors @ `0x2C000`) | `266a52a9896cf7344a3c413cf157294d5b240e8ee6380967f090cf2fd1a2480a` (`32920-41G00.bin`, pinned in `tests/test_denso_lookup.py`) | `0x271A` | `0x5AA5` |

1999–2001 16-bit Hayabusa ECUs, 1 MiB M32R ECUs (handled by
[SUZUKI_DENSO_M32R.md](SUZUKI_DENSO_M32R.md)), and 2 MiB Gen 3 Hayabusa ECUs
(`32920-10L*`) are refused.

## Checksum (`suzuki_denso_sh`)

Every supported 256 KiB image ends with:

* `0x3FFF0..0x3FFF7`: 8-byte printable ASCII ECU ID
* `0x3FFF8..0x3FFF9`: big-endian 16-bit compensating checksum word
* `0x3FFFA..0x3FFFF`: six `0xFF` bytes

The whole-image unsigned big-endian 16-bit word sum over `0x00000..0x3FFFF`
(including `0x3FFF8`) equals `0x5AA5` mod `0x10000`. Note that upstream
`BusaECUeditor` (`Common/main.vb:794-807, 1159-1179`) does **not** verify or
update `0x3FFF8` on Gen 1 (it writes raw 262,144 bytes for Renesas FDT). The
`0x5AA5` check was verified directly in the SH-2 ROM machine code:

* `BB34BB51` / `BB34BB35` (`0x66EE..0x674E`): sums `[0x00000, 0x28000)` and
  `[0x28000, 0x40000)` into one 16-bit stack accumulator (kicking the WDT at
  `0xFFFFEC10` every 16 KiB) and compares `extu.w` against `0x5AA5` (`0x6740`).
* `D47ASE02` (`0x63E0..0x6440`): identical two-loop sum over `[0x00000, 0x2C000)`
  and `[0x2C000, 0x40000)` compared against `0x5AA5` (`0x6430`).

## Descriptor-backed Gen 1 map layout (49 maps)

`BB34BB51` and `BB34BB35` share byte-identical code (`0x00000..0x28C29`,
`sha256[:16] == 27947a0d30b7e64c`) and contiguous 20-byte
`guzzionboard.denso_lookup` 3-D descriptors inside the `0x28000` lookup table:

* **32 fuel maps** (`0x28304..0x28583`, `kind=0x2A`, `u16be` X/Y/Z, `raw / 24`,
  `scale` bounds `[-30%, +50%]`): Map A (`_a_`) and Map B (`_b_`), each 4
  cylinders (`cyl1..4`):
  * `fuel_iap_{a,b}_cyl{1..4}`: `21×43` (decreasing IAP `raw/256` × RPM `raw/2.56`)
  * `fuel_tps_{a,b}_cyl{1..4}`: `23×43` (increasing TPS `((raw>>8)-55)/201*125` × RPM)
  * `fuel_iap_idle_{a,b}_cyl{1..4}`: `15×8` (decreasing IAP × RPM `600..2000`)
  * `fuel_tps_idle_{a,b}_cyl{1..4}`: `13×8` (increasing TPS × RPM `600..2000`)
* **16 ignition maps** (`0x28818..0x28957`, `kind=0x29`, `u16be` X/Y, `u8` Z,
  `raw * 66 / 256` deg BTDC, `offset` / `cell` delta bound `±39` raw ≈ `±10.05°`):
  `ign_{a,b}_{g1,g2,g34,g56}_{a,b}` (`23×36`, TPS × RPM `800..14800`).
* **1 ignition coil dwell map** (`ign_dwell`, `0x28980`, `z=0x3686E`,
  asymmetric `kind=0x25`, `u8` battery-raw X `83..211` × `u16be` RPM Y
  `800..14400`, `u8` raw dwell Z, `9×18`, `scale` bounds `[-20%, +20%]`,
  `G1/Advsettings.vb:104, 498-520`, stock `z+27 == 101`).

### Upstream `BusaECUeditor` defects avoided

1. **`G1/Fuelmap.vb:454` wrong idle-TPS address (`&H2DA6C` vs `0x2DAC6`):**
   Upstream hardcoded `idle_MapAddr1 = &H2DA6C`, which is `0x5A` bytes early
   and overlaps the tail of `fuel_iap_idle_a_cyl4` (`0x2D9AC..0x2DA9B`) plus
   both axes of `fuel_tps_idle_a_cyl1` (`0x2DA9C..0x2DAC5`). Reading directly
   from `desc@0x283F4` resolves `z = 0x2DAC6` (matching all 48 descriptors).
2. **`G1/Fuelmap.vb:577` row-count clamp:** Upstream clamps `RowCount = 42` on
   43-row main fuel maps (hiding the 13,200 RPM row). GuzziOnBoard reads and
   edits all 43 descriptor-declared rows.
3. **`G1/Limiters.vb:164` 16-bit write over `fuel_cut_mode`:** Upstream called
   `WriteFlashWord(&H29586, &H80)` / `&HFF`, overwriting adjacent byte
   `0x29587` (stock `0x8012` -> `0x0080`). GuzziOnBoard edits only the single
   byte at `0x29586` (`0x80` soft+hard / `0xFF` hard-cut), leaving `0x29587`
   untouched, and flags `limiters_vb_word_write_detected` during `inspect` if
   an input file contains `0x0080` or `0x00FF`.
4. **Excluded `0x32A3F` scalar (`G1/Advsettings.vb:226`):** `0x32A3F` is cell
   `[6]` of the 1×7 2-D descriptor at `0x28708` (`z = 0x32A39`), not a
   standalone scalar, so it is omitted from `GEN1_SCALARS`.

## Pure Gen 1 calibration scalars (14)

* `fuel_rpm_cut_0..5` (`0x29576..0x29580`, `u16be`, `15_000_000 / raw`, `1200..1600`)
* `fuel_cut_mode` (`0x29586`, `u8`, `0x80` soft+hard / `0xFF` hard-cut)
* `iap_tps_switch_tps` (`0x294FC`, `u8`, `55..180`)
* `clt_min` (`0x295DF`, `u8`, `100..230`, `(raw - 32) / 1.8` °C)
* `solenoid_on_low`, `solenoid_on_high`, `solenoid_off_low`, `solenoid_off_high`
  (`0x32C78..0x32C7B`, `u8`, `1..100`, `raw * 100` RPM)
* `clutch_use_neutral_map` (`0x2940C`, `u8`, `0x00` gear maps / `0x01` stock
  neutral maps when clutch pulled, `G1/Advsettings.vb:536`)

## Descriptor-backed GSX-R1000 K5/K6 layout (`D47ASE02`, 61 maps + 10 scalars)

`D47ASE02` (`32920-41G00`, code `0x00000..0x2BFFF`, `sha256[:16] == 63f5530c5a9659af`)
holds 145 contiguous descriptors starting at `0x2C000`. All 61 exposed maps have
direct SH-2 literal-pool cross-references, monotonic axes, zero Z-region
overlaps, and byte-identical Map A / Map B tables on the stock dump (`16/16`
fuel, `14/14` ignition):

* **32 fuel maps** (`0x2C788..0x2CA07`, `kind=0x2A`, `u16be` X/Y/Z, `raw / 24`,
  `scale` bounds `[-30%, +50%]`; dispatch table `0x18774..0x18790` calls
  `cyl1..4` in order, with shared cyl-1 fallback helpers `0x15EEC`/`0x15FA4`):
  * `fuel_iap_{a,b}_cyl{1..4}`: `21×46` (RPM `800..14400`, X-axis identical to Gen 1)
  * `fuel_tps_{a,b}_cyl{1..4}`: `23×46` (RPM `800..14400`, X-axis identical to Gen 1)
  * `fuel_iap_idle_{a,b}_cyl{1..4}`: `15×8` (RPM `600..2000`, X-axis identical to Gen 1)
  * `fuel_tps_idle_{a,b}_cyl{1..4}`: `13×8` (RPM `600..2000`, TPS `14080..18432`)
* **28 ignition maps** (`0x2C1C0..0x2C3EF`, `kind=0x29`, `u16be` X/Y, `u8` Z,
  **raw `u8` counts** — kept unscaled because stock values span `46..250` vs
  Gen 1 `35..136` and the exact degree formula is not verified from hardware;
  `offset` / `cell` delta bound `±39` raw). Selector routines
  `0x10D0E`/`0x1115A`/`0x11596`/`0x119CE` write `0xFFFF8CA8..0xFFFF8CAB`
  (`cyl1..4`), read `0x2CF5D` (stock `0xFF` -> hardware switch
  `0xFFFF8118 & 0x10`), and map gears 1–6 via `0x33D48..0x33D4D`
  (`[1, 1, 2, 2, 3, 3]`):
  * `ign_{a,b}_n_cyl14`, `ign_{a,b}_n_cyl23` (`23×36`, neutral & clutch-in)
  * `ign_{a,b}_{g12,g34,g56}_cyl{1..4}` (`23×36`, RPM `800..14800`)
* **1 ignition coil dwell map** (`ign_dwell`, `0x2C418`, `z=0x33C96`,
  `kind=0x25`, `9×18`, `0/162` byte diffs vs Hayabusa Gen 1 `0x28980`).

### Pure `D47ASE02` calibration scalars (10)

All 10 are disjoint from all 145 descriptors and inside `[0x2C000, 0x3FFF0)`.
The inverse-RPM numerator `15_000_000` is confirmed in SH-2 code at `0x0C640`
(`0xE4E1C000 = 15_000_000 << 8`, identical to Gen 1 `0x08198`), and the 3-mode
state machine (`0xFFFF8E3F`) lives at `0x13CE4..0x13E98`:

* `fuel_rpm_cut_0..3` (`0x3E3FC..0x3E402`, `u16be`, `950..1400`): mode 1
  soft-cut OFF/ON (`1134`/`1132` ≈ `13228`/`13251` RPM) and hard-cut OFF/ON
  (`1130`/`1128` ≈ `13274`/`13298` RPM); enforces `cut_0 > cut_1 >= cut_2 > cut_3`
* `fuel_rpm_cut_4..5` (`0x3E404..0x3E406`, `u16be`, `950..1400`): mode 2
  hard-only OFF/ON (`1132`/`1128` ≈ `13251`/`13298` RPM); enforces `cut_4 > cut_5`
* `fuel_rpm_cut_neutral_off`, `fuel_rpm_cut_neutral_on` (`0x3E408..0x3E40A`,
  `u16be`, `950..1400`): mode 3 (neutral / GPS fault `raw < 44 || >= 248` /
  clutch-in) hard-cut OFF/ON (`1167`/`1163` ≈ `12853`/`12898` RPM); enforces
  `neutral_off > neutral_on`
* `fuel_cut_mode` (`0x3E40C`, `u8`, `0x80` soft+hard / `0xFF` hard-cut; touches
  1 byte only, preserving adjacent `0x3E40D = 0x12`, referenced by 7 SH-2 sites)
* `clutch_use_neutral_map` (`0x33D47`, `u8`, `0x00` gear maps / `0x01` stock
  neutral maps when clutch pulled)

**Excluded on `D47ASE02`:** unlabeled 3-D descriptors (`0x2C74C`, `0x2C760`,
`0x2C774`, `0x2CA08`), global limiter enable (`0x3E40E = 0xFF`),
gear/speed/ignition limiter words (`0x3E410..`), map-bank override
(`0x2CF5D`), ignition mode byte (`0x33D42`), and gear-group selectors
(`0x33D48..0x33D4D`).

## CLI & local API

```bash
python -m guzzionboard suzuki-denso-sh inspect /path/to/g1.bin --text
python -m guzzionboard suzuki-denso-sh verify /path/to/g1.bin
python -m guzzionboard suzuki-denso-sh export-xdf /path/to/g1.bin --out /tmp/g1.xdf --all-maps
python -m guzzionboard suzuki-denso-sh build /path/to/g1.bin \
  --edits '[{"kind":"scale","map":"fuel_tps_a_cyl1","pct":2.0}]' \
  --out /tmp/g1_out.bin
```

Local server route: `POST /api/tools/suzuki-denso-sh` with `action` in
`inspect`, `verify`, `preview`, `build`, or `export-xdf`. `build` requires
`confirm="BUILD RESEARCH SUZUKI DENSO SH BIN"`, `expected_source_sha256`, and
`expected_output_sha256`, writing an exclusive copy plus JSON manifest under
`data_root()/research/suzuki-denso-sh/`. The hosted browser demo returns HTTP
`501` (`demo_local_only`).
