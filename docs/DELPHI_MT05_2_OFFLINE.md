# Delphi MT05.2 (256 KiB XC164CS) — offline verification, editing and XDF export

Offline, local-file-only support for 256 KiB Infineon **XC164CS-32** (C166SV2)
Delphi MT05.2 raw flash dumps (`.bin`), implemented in
`guzzionboard/delphi_mt05.py` and `guzzionboard/delphi_mt05_tune.py`.

**Status:** offline only, `flash_ready=false`, `hardware_tested=false`. No
K-Line (ISO 14230), CAN (ISO 15765), seed/key unlock, or flashing code is
included.

## Provenance and licensing

Derived clean-room from static disassembly and memory-map analysis in
[`Njavris/m05.2`](https://github.com/Njavris/m05.2/tree/e71e243273d5fd626ee296b88c390da58472556c)
(pinned at `e71e243273d5fd626ee296b88c390da58472556c`):

* **MIT License** covers original analysis, documentation, and tools (compatible
  with this project's `AGPL-3.0`).
* Upstream `NOTICE` excludes vendor firmware images, calibration data, Ghidra
  decompiler output, and derived tables. **None of those are bundled or copied
  into this repository.**
* Evidence tier: **static C166SV2 disassembly + 4 real read dumps (unflashed)**
  from a Mash Black Seven 125 Euro 4 (2018). Upstream `tools/ecu_tool/README.md`
  marks calibration writing *experimental*; there is no flashed-and-running
  round-trip report.
* Independently cross-checked partition boundaries against the public
  [HUD ECU Hacker](https://netcult.ch/elmue/HUD%20ECU%20Hacker/) MT05.2
  memory-map documentation.

## Flash layout (262,144 bytes, physical `0xC00000..0xC3FFFF`)

`file_offset = physical_address - 0xC00000`.

| Region | File range | Length | Checksummed | Notes |
| --- | --- | --- | --- | --- |
| `boot` | `0x00000..0x01FFE` | `0x01FFE` | Yes (`0x01FFE`) | Starts with 128× 4-byte `JMPS` (`0xFA`) vector table |
| `boot_ext` | `0x02000..0x04000` | `0x02000` | No | Secondary boot / reserved; preserved verbatim |
| `adaptation_log` | `0x04000..0x04D00` | `0x00D00` | No | Only region differing across the 4 upstream dumps (`0x04600..0x04BFF`); preserved verbatim |
| `config_tail` | `0x04D00..0x05000` | `0x00300` | No | Preserved verbatim |
| `calibration` | `0x05000..0x0AFFE` | `0x05FFE` | Yes (`0x0AFFE`) | Starts with 8-byte ASCII calibration ID (e.g. `D000101 `) |
| `application` | `0x0B000..0x3FFFC` | `0x34FFC` | Yes (`0x3FFFE`) | Entry trampoline at `0x10000` (`0xC10000`); footer at `0x3FFE0..0x3FFFC` |
| `app_magic` | `0x3FFFC..0x3FFFE` | `0x00002` | **No** | LE16; `0xAA00` bypasses boot+app checks in `boot_main` |

## Structural recognition gate

To avoid colliding with other 256 KiB motorcycle ECUs (Honda Keihin, Bosch
MSE8, Continental M3C, Suzuki Denso SH7052) or blank/random files,
`delphi_mt05.is_candidate` requires:

1. Exact size `0x40000` (262,144 bytes).
2. All 128 slots of `0x00000..0x00200` (4-byte stride) begin with `0xFA`
   (`JMPS`), with every non-zero target in segment `0xC0..0xC3` at an even
   offset.
3. Reset vector (`0x00000`) targets `0xC0:offset` with `0x0200 <= offset < 0x1FFE`
   (even).
4. Application trampoline (`0x10000`) is `JMPS` targeting `0xC1..0xC3` at an
   even offset.

## Checksums (`delphi_mt05_2`)

From disassembly of `checksum16_be` (`0xC0037E`), `boot_main` (`0xC00200`), and
`cal_checksum` (`0xC11B9A`):

```python
checksum = sum(struct.unpack_from(f">{(end - start) // 2}H", buf, start)) & 0xFFFF
```

Each 16-bit big-endian word sum is stored as **little-endian** (`<H`):

| Block | Range | End argument in firmware | Stored (LE16) | Verified on Mash dumps |
| --- | --- | --- | --- | --- |
| `boot` | `[0x00000, 0x01FFE)` | `0xC01FFD` (`< end`, step 2) | `0x01FFE` | `0xEE88` |
| `calibration` | `[0x05000, 0x0AFFE)` | `0xC0AFFD` | `0x0AFFE` | `0x8D79` |
| `application` | `[0x0B000, 0x3FFFC)` | `0xC3FFFB` | `0x3FFFE` | `0x25C2` |

* **Upstream bug fixed:** `Njavris/m05.2/tools/ecu_tool/src/main.c:208` passes
  length `0x34FFE` for the application block, erroneously including the
  2-byte magic word at `0x3FFFC` (hidden only when `0x3FFFC == 0x0000`).
  `boot_main` passes `0xC3FFFB` (`0x34FFC` bytes), excluding `0x3FFFC`.
* **Bypass magic (`0x3FFFC == 0xAA00`):** reported explicitly and never
  written. Checksum verification still checks `stored == computed` verbatim;
  repair and editing are refused when `0xAA00` is present.
* **Calibration-only repair:** `repair_checksums` and `REPAIRERS["delphi_mt05_2"]`
  update **only** `0x0AFFE..0x0B000`. If `boot` or `application` does not match,
  repair and editing are refused rather than certifying modified code.

Verified upstream read-dump SHA-256 anchors (none bundled):

| Upstream path | SHA-256 | `boot` / `cal` / `app` | Diff vs `mash_dump.bin` |
| --- | --- | --- | --- |
| `dumps/mash_dump.bin`, `mash_dump_1.bin` | `e413f54ffa1c2c53cedaa603dd9d572e4b5485310d83ab477332efbd933a37d2` | `0xEE88` / `0x8D79` / `0x25C2` | baseline |
| `dumps/mash_dump_05_0_2.bin` | `b67c1d01e07ed8b063c24dcc70a5ca442f1243431846ba1e33b3f7da48356eaf` | `0xEE88` / `0x8D79` / `0x25C2` | `0x04600..0x04BFF` (282 B) |
| `dumps/mash_dump_05_2_2.bin` | `67eb490fed7dcdf20f1f8abe9a0baca5e582d74641cba649ac4e5783ac8b4295` | `0xEE88` / `0x8D79` / `0x25C2` | `0x04600..0x049FF` (192 B) |

## Mapped firmware profile (`ht007r1504` / `D000101` / `28097344`)

Table editing and XDF export are enabled **only** when the image footer/header
IDs match `sw_id="ht007r1504"` (`0x3FFE6`), `cal_id="D000101"` (`0x05000`), and
`hw_id="28097344"` (`0x3FFF4`) **and** every self-describing table header
matches verbatim (Mash Black Seven 125 Euro 4, 2018). Unmapped 256 KiB MT05.2
builds remain checksum-verify/repair-only.

All 10 tables edit strictly as **raw unsigned counts**; header bytes are never
editable. Exported TunerPro 1.60 XDF axes are plain 0-based indices because
exact table-to-axis descriptor bindings (`0x0B50A..0x0B564`, reported read-only)
and engineering units remain unconfirmed.

| Name | Kind | Header | Data | Shape | Caller | Confidence |
| --- | --- | --- | --- | --- | --- | --- |
| `calc_limit2_a` | `tbl8` | `0x0784C` | `0x0784E` | 1×17 u8 (`shift=1`) | `calc_limit2 @0xC201AE` | provisional |
| `calc_limit2_b` | `tbl8` | `0x07860` | `0x07862` | 1×17 u8 (`shift=1`) | `calc_limit2 @0xC201AE` | provisional |
| `calc_limit3_a` | `tbl8` | `0x07874` | `0x07876` | 1×17 u8 (`shift=1`) | `calc_limit3 @0xC202EE` | provisional |
| `calc_limit3_b` | `tbl8` | `0x078D8` | `0x078DA` | 1×6 u8 (`shift=0`) | `calc_limit3 @0xC202EE` | provisional |
| `calc_limit3_c` | `tbl8` | `0x078E2` | `0x078E4` | 1×17 u8 (`shift=0`) | `calc_limit3 @0xC202EE` | provisional |
| `calc_limit_shared` | `tbl16` | `0x07912` | `0x07914` | 1×17 u16 LE | `calc_limit1/2/3` | provisional |
| `ve_load_map` | `tbl2d` | `0x0794A` | `0x0794D` | 9×9 u8 (`shift=1`) | `calc_load @0xC1FD9C` | candidate VE/load |
| `calc_load_a` | `tbl8` | `0x0799E` | `0x079A0` | 1×9 u8 (`shift=0`) | `calc_load @0xC1FD9C` | provisional |
| `calc_load_b` | `tbl8` | `0x079AA` | `0x079AC` | 1×9 u8 (`shift=0`) | `calc_load @0xC1FD9C` | provisional |
| `calc_load_c` | `tbl8` | `0x079B6` | `0x079B8` | 1×17 u8 (`shift=0`) | `calc_load @0xC1FD9C` | provisional |

## CLI and HTTP API

```bash
python -m guzzionboard delphi-mt05 inspect /abs/path/dump.bin --text
python -m guzzionboard delphi-mt05 inspect /abs/path/dump.bin --map ve_load_map
python -m guzzionboard delphi-mt05 verify /abs/path/dump.bin
python -m guzzionboard delphi-mt05 build /abs/path/dump.bin \
  --edits '[{"kind":"cell","map":"ve_load_map","row":0,"col":0,"raw":4}]' \
  --out /abs/path/out.bin --manifest /abs/path/out.json
python -m guzzionboard delphi-mt05 export-xdf /abs/path/dump.bin --out /abs/path/mt05.xdf
```

Edit kinds: `cell` (`map`, `row`, `col`, `raw`), `scale` (`map`, `percent`,
bounded to `±25%`), and `offset` (`map`, `delta_raw`, bounded to `±64` for u8
and `±4096` for u16 LE). Overlapping writes in one request are rejected.

HTTP endpoint: `POST /api/tools/delphi-mt05` with `action` in
`inspect`, `verify`, `preview`, `build`, or `export-xdf`. `build` requires
`confirm="BUILD RESEARCH DELPHI MT05 BIN"`, `expected_source_sha256`, and
`expected_output_sha256`, writing an exclusive copy and JSON manifest under
`data_root()/research/delphi-mt05/`.

## Not claimed / refused

* **128 KiB Delphi MT05 (`XC164CM-16`)** — refused (128 KiB slot offsets are not
  verified on a real dump here).
* **Delphi MT05.3 (CAN, `SPC5634`/`SPC572L`)** — refused.
* **Harley-Davidson Delphi CAN (`MC9S12XEP768`)** — often informally called
  "MT05", but uses completely different hardware, firmware, and wiring (see
  [HARLEY_TUNING.md](HARLEY_TUNING.md)); refused.
* **Unmapped 256 KiB MT05.2 builds** — checksum verification and cal-only
  repair only; table editing and XDF export are refused.
* **Security access (`0x27` `0x1234 -> 0x8474`), flashing, emissions/immobilizer**
  — cited in research docs only; not implemented.
