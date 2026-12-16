"""Offline verifier, checksum repairer, editor, and XDF exporter for Suzuki
2 MiB Denso RH850 (``R7F701201``) ``.bin`` P-Flash reads.

Covers Euro 5 / Euro 5+ Suzuki 2 MiB (``0x200000``) Renesas RH850 images:

* **Editable (12 ECU IDs, descriptor-backed):**
  - GSX1300R Hayabusa Gen 3 — all 8 factory calibrations ``5JCZSJ00``
    (``32990-10L0*``), ``5JCZSJ10`` (``32990-10L1*``), ``5JCZSJ20``
    (``32990-10L2*``), ``5JCZSJ30`` (``32990-10L3*``), ``5JCZSJ40``
    (``32990-10L4*``), ``5JCZSJA0`` (``32920-10LA*``), ``5JCZSJB0``
    (``32920-10LB*``), and ``5JCZSNC0`` (``32920-10LC*``) — 43 active maps
    (29 compact + 14 ETV PWR 2/3) validated at runtime via
    :mod:`guzzionboard.denso_lookup` little-endian inline descriptors, plus
    8 pure rev-limiter calibration scalars (``0x1542C4..0x1542D3``).
  - GSX-R1000 / GSX-R1000R M7 ``8J16ST01`` (``32990-48L00``), ``8J16ST11``
    (``32990-48L10`` US), ``8J16ST21`` (``32990-48L20`` EU), and ``8J16ST30``
    (``32990-48L30``) — 43 active maps (29 compact + 14 ETV PWR 2/3) plus
    22 active rev-limiter scalars (``0x154C14..0x154C33`` two 4-stage
    progressive ``(OFF, ON)`` fuel-cut ladders + ``0x154C38..0x154C43`` three
    single-pair limiters), all independently verified via RH850 ROM code
    cross-references and disassembly against ``5JCZSJ10`` (identical
    ``0x10000..0x150000`` code and identical 791/791 inline LE descriptors
    across all 4 IDs). The factory-disabled single in-gear slot
    ``0x154C34..0x154C37`` (``25400/25500 RPM``), the mode-select / warm-up /
    GPS-window gate constants (``0x154DC9..0x154DCC``, ``0x1743B2..0x1743C9``),
    and the remaining 748 unlabeled descriptors stay unedited.
* **Read-only scrambled dump (1 ECU ID):** ``5JCXSJ10`` (e.g. the repo-bundled
  ``docs/Hayabusa gen 3 stock.bin``, SHA-256 ``7e6d1145...``), whose lower flash
  ``0x00000..0x0BDC97`` is scrambled/encrypted (entropy ~7.997) while
  ``0x150000+`` is plaintext (748 inline LE descriptors). Reported honestly as
  ``code_region_plaintext=False`` / ``ok=False`` and never modified by repair.

Checksums (``suzuki_denso_rh850``)
----------------------------------
Verified across all 12 plaintext factory reads (none bundled in this repo) and
cross-checked in the RH850 ROM of ``5JCZSJ10``:

1. **Field 1 (``0x1FFAF4``, 12 B):** ``[start=0x10000:u32le][end=0x1FFAFB:u32le]``
   ``[pad=0x0000:u16][crc16:u16be]``. ``crc16`` is ``CRC-16/CCITT-FALSE``
   (poly ``0x1021``, init ``0xFFFF``, non-reflected, xorout ``0x0000``) over
   ``buf[0x10000:0x1FFAFC]``, stored big-endian at ``0x1FFAFE``.
2. **Field 3a (``0x1FFEF8``, ``u32le``):** inside the 16-byte descriptor at
   ``0x1FFEF0`` (``[0x10000:u32le][0x1FFEF7:u32le][w0:u32le][w1:u32be]``,
   pointed to from ``0x142510`` in both Hayabusa Gen 3 and GSX-R1000 M7).
   ``sum32le(buf[0x10000:0x1FFEFC]) & 0xFFFFFFFF == 0x5AA5A55A``. Verified in
   ``FUN_ram_000279b4`` (sets fault ``0x102`` on mismatch).
3. **Field 3b (``0x1FFEFC``, ``u32be``):**
   ``sum32be(buf[0x10000:0x1FFF00]) & 0xFFFFFFFF == 0x5AA55AA5``, computed
   *after* writing Field 1 and Field 3a (verified 12/12 on plaintext reads).

**OBD-II CVN constant (``0x1FFED4``, ``u16le``):** read by ``FUN_ram_00056c14``
together with a ``CRC-16/XMODEM`` (``0x1021`` table at ``0x150064`` on Hayabusa
Gen 3, ``0x1501CE`` on GSX-R1000 M7) starting at ``0x00000`` (including the
unread ``0x00000..0x0FFFF`` bootloader) to compute and cache the 32-bit SAE
J1979 Mode 09 PID 06 CVN. This module **never modifies ``0x1FFED4``** (no CVN
spoofing) and reports its value read-only.

Provenance & limits
-------------------
Clean-room derivation using ``clintchipley21-ui/Gen3-hayabusa-bin-xdf`` commit
``7fb2e500ba7c50b06e09b7294e5f9025667688bf`` (MIT, ``Copyright (c) 2024
DanCycles`` — excluding the paid-origin ``Suzuki-GSXR1300-32910-10LX0.xdf``),
``kaivyy/ApexECUVault`` commit ``9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b``
(MIT, for offline verification of ``5JCZSJ10``/``JB0``/``NC0`` and
``8J16ST01``/``11``/``21``/``30``; no images bundled),
``clintchipley21-ui/Gen-3-hayabusa-binary-and-xdf`` commit
``69290effd3191f0321b8c8358e01f8d661c7c877`` (no license stated; consulted
under this repository's standing license policy in
``docs/EXTERNAL_MOTORCYCLE_RESEARCH.md`` strictly to fetch and externally
verify the 5 remaining unmodified stock 2 MiB Hayabusa Gen 3 ``.bin`` reads
``5JCZSJ00``/``20``/``30``/``40``/``A0`` — no code, decompilation, XDF, or
binary is copied or bundled; ``5JCZSJ10.bin`` cross-checks byte-identical to
the ``ApexECUVault`` copy), and independent binary analysis.

Offline only: ``flash_ready = False``, ``hardware_tested = False``. No OBD/CAN
transport, no seed/key, no DTC-mask or emissions toggles, and no code-region
(``< 0x150000``) edits are permitted. Because standard 2 MiB reads leave the
``0x00000..0x0FFFF`` bootloader erased ``0xFF``, this module cannot prove from
the dump alone that the bootloader performs no additional check beyond Field 1
and Field 3.
"""
from __future__ import annotations

import binascii
import hashlib
import math
import struct
from collections import Counter
from dataclasses import dataclass
from typing import Any

from . import denso_lookup as _dl

UPSTREAM_COMMIT = "7fb2e500ba7c50b06e09b7294e5f9025667688bf"
UPSTREAM_SOURCE = (
    f"https://github.com/clintchipley21-ui/Gen3-hayabusa-bin-xdf/tree/{UPSTREAM_COMMIT}"
)
UPSTREAM_LICENSE = "MIT"
VAULT_COMMIT = "9fb8f2f511bbd6db9794d3b4a580bcb22df09b0b"
EXT_STOCK_COMMIT = "69290effd3191f0321b8c8358e01f8d661c7c877"
EXT_STOCK_IDS: frozenset[str] = frozenset({
    "5JCZSJ00",
    "5JCZSJ20",
    "5JCZSJ30",
    "5JCZSJ40",
    "5JCZSJA0",
})

FLASH_SIZE = 0x200000  # 2 MiB (2,097,152 bytes)
BOOT_END = 0x10000
CAL_START = 0x150000
CAL_END = 0x1FF000

HDR_ID_OFFSET = 0x1FFAE4
HDR_ID_LEN = 11

F1_DESC_OFFSET = 0x1FFAF4
F1_START = 0x00010000
F1_END_INCL = 0x001FFAFB
F1_END_EXCL = F1_END_INCL + 1
F1_CRC_OFFSET = 0x1FFAFE

MAGIC_OFFSETS = (0x1FFBFC, 0x1FFE00)
MAGIC_BYTES = b"\x5A\xA5\xA5\x5A"

ECU_ID_OFFSET = 0x1FFCD0
ECU_ID_LEN = 8

CVN_OFFSET = 0x1FFED4
CVN_LEN = 2

F3_DESC_OFFSET = 0x1FFEF0
F3_START = 0x00010000
F3_END_INCL = 0x001FFEF7
F3_END_EXCL = F3_END_INCL + 1
F3_W0_OFFSET = 0x1FFEF8
F3_W1_OFFSET = 0x1FFEFC
F3_TAIL_ONE_OFFSET = 0x1FFF00
F3_W0_TARGET = 0x5AA5A55A
F3_W1_TARGET = 0x5AA55AA5

CHECKSUM_SPANS: tuple[tuple[int, int], ...] = (
    (F1_CRC_OFFSET, 2),
    (F3_W0_OFFSET, 8),
)
_CHECKSUM_BYTES: frozenset[int] = frozenset(
    pos for start, length in CHECKSUM_SPANS for pos in range(start, start + length)
)

CODE_ENTROPY_SAMPLE_START = 0x10000
CODE_ENTROPY_SAMPLE_END = 0x20000
CODE_ENTROPY_MAX_PLAINTEXT = 7.5

RPM_SCALE = 2.56  # exact 64/25 (raw / 2.56 = RPM)
RPM_MIN = 4000
RPM_MAX = 13500
GSXR_M7_RPM_MAX = 16500
RPM_RAW_MIN = int(round(RPM_MIN * RPM_SCALE))  # 10240
RPM_RAW_MAX = int(round(RPM_MAX * RPM_SCALE))  # 34560

IGN_DEG_PER_RAW = 90.0 / 256.0  # 0.3515625
IGN_RAW_ZERO_OFFSET = 64
IGN_DEG_BASE = 7.0
IGN_DELTA_MAX = 20  # ~7.03 deg BTDC

SCALE_PCT_MAX = 25.0
CELL_SMALL_ABS_MARGIN = 500  # allows tuning low-value ETV/fuel cells near 0

_W0_WORD_COUNT = (F3_END_EXCL - F3_START) // 4
_W1_WORD_COUNT = (F3_W1_OFFSET - F3_START) // 4
_W0_UNPACK = struct.Struct(f"<{_W0_WORD_COUNT}I")
_W1_UNPACK = struct.Struct(f">{_W1_WORD_COUNT}I")


@dataclass(frozen=True)
class MapSpec:
    name: str
    category: str  # "fuel_iap" | "fuel_tps" | "ign" | "ign_dwell" | "etv"
    desc_offset: int
    kind: int
    cols: int
    rows: int
    x_decreasing: bool
    x_unit: str
    z_unit: str
    compact: bool


@dataclass(frozen=True)
class ScalarSpec:
    name: str
    offset: int
    note: str
    pair_key: str
    is_on: bool


@dataclass(frozen=True)
class EcuProfile:
    ecu_id: str
    family: str
    model: str
    part_hint: str
    evidence: str
    maps: dict[str, MapSpec]
    scalars: dict[str, ScalarSpec]
    rpm_min: int = RPM_MIN
    rpm_max: int = RPM_MAX
    scalar_chains: tuple[tuple[str, tuple[str, ...]], ...] = ()


@dataclass(frozen=True)
class ResolvedMap:
    spec: MapSpec
    entry: _dl.MapEntry

    @property
    def elem_bytes(self) -> int:
        return self.entry.z_bits // 8

    @property
    def byte_size(self) -> int:
        return self.entry.z_bytes


def _build_rh850_maps(
    *,
    iap_base: int,
    iap_cyl_stride: int,
    iap_neutral_base: int,
    tps_base: int,
    tps_cyl_stride: int,
    tps_neutral_base: int,
    ign_base: int,
    dwell_offsets: tuple[int, int],
    etv_base: int,
) -> dict[str, MapSpec]:
    items: list[MapSpec] = []
    # 4 active in-gear + 4 neutral IAP fuel maps (30x50 u16le)
    for cyl in range(4):
        items.append(MapSpec(
            f"fuel_iap_cyl{cyl + 1}", "fuel_iap", iap_base + cyl * iap_cyl_stride,
            0x2A, 30, 50, True, "raw", "raw", True,
        ))
    for cyl in range(4):
        items.append(MapSpec(
            f"fuel_iap_neutral_cyl{cyl + 1}", "fuel_iap", iap_neutral_base + cyl * 0x58,
            0x2A, 30, 50, True, "raw", "raw", True,
        ))
    # 4 active in-gear + 4 neutral TPS fuel maps (26x50 u16le)
    for cyl in range(4):
        items.append(MapSpec(
            f"fuel_tps_cyl{cyl + 1}", "fuel_tps", tps_base + cyl * tps_cyl_stride,
            0x2A, 26, 50, False, "raw", "raw", True,
        ))
    for cyl in range(4):
        items.append(MapSpec(
            f"fuel_tps_neutral_cyl{cyl + 1}", "fuel_tps", tps_neutral_base + cyl * 0x50,
            0x2A, 26, 50, False, "raw", "raw", True,
        ))
    # 4 ignition advance maps (23x39 u8 Z, u16le X/Y, stride 0x1C)
    for cyl in range(4):
        items.append(MapSpec(
            f"ign_adv_cyl{cyl + 1}", "ign", ign_base + cyl * 0x1C,
            0x29, 23, 39, False, "raw", "deg BTDC", True,
        ))
    # 2 ignition dwell maps (9x20 u16le, voltage x RPM)
    for idx, off in enumerate(dwell_offsets, start=1):
        items.append(MapSpec(
            f"ign_dwell_{idx}", "ign_dwell", off,
            0x2A, 9, 20, False, "V", "raw", True,
        ))
    # 21 ETV target-throttle maps (PWR 1..3 x Neutral + Gears 1..6, 23x39 u16le, stride 0x1C)
    gears = ("n", "g1", "g2", "g3", "g4", "g5", "g6")
    slot = 0
    for pwr in (1, 2, 3):
        for g in gears:
            items.append(MapSpec(
                f"etv_pwr{pwr}_{g}", "etv", etv_base + slot * 0x1C,
                0x2A, 23, 39, False, "raw", "raw", pwr == 1,
            ))
            slot += 1
    return {m.name: m for m in items}


GEN3_MAPS: dict[str, MapSpec] = _build_rh850_maps(
    iap_base=0x155A40,
    iap_cyl_stride=6 * 0x58,
    iap_neutral_base=0x156280,
    tps_base=0x1563D8,
    tps_cyl_stride=6 * 0x50,
    tps_neutral_base=0x156B58,
    ign_base=0x1831E8,
    dwell_offsets=(0x183044, 0x183060),
    etv_base=0x18F344,
)

# Verified via RH850 ROM code xrefs across all 4 identical-code 8J16ST* dumps:
#   IAP fuel ptr tables 0x1560E4 (code 0x4CAE2), 0x1560F4 (code 0x4CB20);
#   TPS fuel ptr tables 0x156104 (code 0x4CB84), 0x156114 (code 0x4CBC2);
#   Ignition advance 0x167BE8 + ptr table 0x1674F8 (code 0x5978A, identical to Gen 3 0x526A8);
#   Ignition dwell 0x167A44/0x167A60 (code 0x5659E, identical to Gen 3 0x4F3D0);
#   ETV target 0x174738 + 42-entry 7x6 ptr table 0x192BA8 (code 0x8BE3E == Gen 3 0x7C4E0;
#   modes 1..3 active with regional US/EU diffs in g1..g6, modes 4..6 all zero).
GSXR_M7_MAPS: dict[str, MapSpec] = _build_rh850_maps(
    iap_base=0x157084,
    iap_cyl_stride=0x58,
    iap_neutral_base=0x1571E4,
    tps_base=0x15733C,
    tps_cyl_stride=0x50,
    tps_neutral_base=0x15747C,
    ign_base=0x167BE8,
    dwell_offsets=(0x167A44, 0x167A60),
    etv_base=0x174738,
)

GEN3_SCALARS: dict[str, ScalarSpec] = {
    s.name: s
    for s in (
        ScalarSpec(
            "rev_limit_fuel_off", 0x1542C4,
            "In-gear fuel-cut rev limiter resume (OFF); stock 11100 RPM (raw 28416).",
            "in_gear_fuel", False,
        ),
        ScalarSpec(
            "rev_limit_fuel_on", 0x1542C6,
            "In-gear fuel-cut rev limiter trigger (ON, FUN_2C652); stock 11200 RPM (raw 28672).",
            "in_gear_fuel", True,
        ),
        ScalarSpec(
            "rev_limit_neutral_fuel_off", 0x1542C8,
            "Neutral/clutch-in fuel-cut rev limiter resume (OFF); stock 10700 RPM (raw 27392).",
            "neutral_fuel", False,
        ),
        ScalarSpec(
            "rev_limit_neutral_fuel_on", 0x1542CA,
            "Neutral/clutch-in fuel-cut rev limiter trigger (ON); stock 10800 RPM (raw 27648).",
            "neutral_fuel", True,
        ),
        ScalarSpec(
            "rev_limit_neutral_alt_fuel_off", 0x1542CC,
            "Alternate neutral/clutch-in fuel-cut resume (OFF); stock 10700 RPM (raw 27392).",
            "neutral_alt_fuel", False,
        ),
        ScalarSpec(
            "rev_limit_neutral_alt_fuel_on", 0x1542CE,
            "Alternate neutral/clutch-in fuel-cut trigger (ON); stock 10800 RPM (raw 27648).",
            "neutral_alt_fuel", True,
        ),
        ScalarSpec(
            "rev_limit_ign_off", 0x1542D0,
            "Ignition-cut backstop rev limiter resume (OFF); stock 11900 RPM (raw 30464).",
            "ign_backstop", False,
        ),
        ScalarSpec(
            "rev_limit_ign_on", 0x1542D2,
            "Ignition-cut backstop rev limiter trigger (ON); stock 12000 RPM (raw 30720).",
            "ign_backstop", True,
        ),
    )
}

def _build_prog_scalars(
    prefix: str,
    pair_prefix: str,
    base: int,
    label: str,
    stock_pairs: tuple[tuple[int, int], ...],
) -> tuple[ScalarSpec, ...]:
    items: list[ScalarSpec] = []
    for stage, (off_raw, on_raw) in enumerate(stock_pairs, start=1):
        off_addr = base + (stage - 1) * 4
        on_addr = off_addr + 2
        pk = f"{pair_prefix}_s{stage}"
        role = "full fuel cut" if stage == 4 else f"partial-cut stage {stage}"
        items.append(ScalarSpec(
            f"{prefix}_s{stage}_off", off_addr,
            f"{label} stage {stage} resume (OFF, {stage}->{stage - 1}, 0x{off_addr:X}); "
            f"stock {off_raw / RPM_SCALE:.1f} RPM (raw {off_raw}).",
            pk, False,
        ))
        items.append(ScalarSpec(
            f"{prefix}_s{stage}_on", on_addr,
            f"{label} stage {stage} trigger (ON, {stage - 1}->{stage}, {role}, 0x{on_addr:X}); "
            f"stock {on_raw / RPM_SCALE:.1f} RPM (raw {on_raw}).",
            pk, True,
        ))
    return tuple(items)


# Verified by RH850 disassembly of 0x2BEFA..0x2C3EC and 0x2C7AC..0x2C82C across all
# four identical-code 8J16ST* dumps vs 5JCZSJ10 (Hayabusa Gen 3):
#   - 0x2BF72 checks GPS voltage (-0x5C60[r4]) against 6 [lo, hi] gear windows at
#     0x1743B2..0x1743C9 (plus 0x174487==0x80 and fault getter 0x85DBE==0) -> bit 3.
#   - 0x2C048 reads mode byte ROM[0x154DC9] (0x80 on M7 -> mode=1 progressive when
#     bit 3 == 1; 0x00 at Gen 3 0x154447 -> mode=2 single-pair). When bit 3 == 0 for
#     >= ROM[0x154DCA] (75) ticks (neutral/between gears/GPS fault; also init @0x2BF60),
#     mode transitions to 3 (single-pair hard cut).
#   - 0x2C350 gates bit 4 of 0xFEBF5E96 on coolant-temp hysteresis ROM[0x154DCB/CC]
#     (64/85 = 0.0/13.1 C at raw/1.6 - 40), post-crank delay vs 13-pt 1-D descriptor
#     0x150B68, and fault getter 0x36C34==0: bit 4==1 selects warm, bit 4==0 cold.
#   - 0x2C088 (warm, 0x154C14..23) and 0x2C12A (cold, 0x154C24..33) run a 4-stage
#     (OFF, ON) hysteresis ladder writing stage in 0..4 to 0xFEBF5E8C (0x2C7AC arbiter:
#     stage 4 or single-pair bit0/bit1 -> full fuel cut; stages 1..3 -> partial cut,
#     pattern-indexed at 0x53024). The mode=2 slot 0x154C34/36 holds disabled sentinels
#     0xFE00/0xFF00 (25400/25500 RPM) and stays withheld.
_GSXR_M7_PROG_WARM = _build_prog_scalars(
    "rev_limit_prog", "prog", 0x154C14,
    "In-gear warm progressive fuel-cut (mode 1, 0x2C088)",
    ((36847, 36848), (36849, 36850), (36851, 36923), (36995, 37138)),
)
_GSXR_M7_PROG_COLD = _build_prog_scalars(
    "rev_limit_prog_cold", "prog_cold", 0x154C24,
    "In-gear cold/warmup progressive fuel-cut (mode 1, 0x2C12A)",
    ((25343, 25344), (25345, 25346), (25347, 25413), (25464, 25600)),
)
GSXR_M7_SCALAR_CHAINS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("prog_fuel", tuple(s.name for s in _GSXR_M7_PROG_WARM)),
    ("prog_cold_fuel", tuple(s.name for s in _GSXR_M7_PROG_COLD)),
)
GSXR_M7_SCALARS: dict[str, ScalarSpec] = {
    s.name: s
    for s in (
        *_GSXR_M7_PROG_WARM,
        *_GSXR_M7_PROG_COLD,
        ScalarSpec(
            "rev_limit_neutral_fuel_off", 0x154C38,
            "Neutral/fallback warm single-pair fuel-cut resume (OFF, mode 3, @0x2C216; "
            "matches Gen 3 0x1542C8); stock 14205.1 RPM (raw 36365).",
            "neutral_fuel", False,
        ),
        ScalarSpec(
            "rev_limit_neutral_fuel_on", 0x154C3A,
            "Neutral/fallback warm single-pair fuel-cut trigger (ON, mode 3, @0x2C21A; "
            "matches Gen 3 0x1542CA); stock 14244.9 RPM (raw 36467).",
            "neutral_fuel", True,
        ),
        ScalarSpec(
            "rev_limit_neutral_alt_fuel_off", 0x154C3C,
            "Neutral/fallback cold/warmup single-pair fuel-cut resume (OFF, mode 3, "
            "@0x2C250; matches Gen 3 0x1542CC); stock 9946.9 RPM (raw 25464).",
            "neutral_alt_fuel", False,
        ),
        ScalarSpec(
            "rev_limit_neutral_alt_fuel_on", 0x154C3E,
            "Neutral/fallback cold/warmup single-pair fuel-cut trigger (ON, mode 3, "
            "@0x2C254; matches Gen 3 0x1542CE); stock 10000.0 RPM (raw 25600).",
            "neutral_alt_fuel", True,
        ),
        ScalarSpec(
            "rev_limit_ign_off", 0x154C40,
            "Ignition-cut backstop rev limiter resume (OFF, @0x2C284; matches "
            "Gen 3 0x1542D0); stock 14648.0 RPM (raw 37499).",
            "ign_backstop", False,
        ),
        ScalarSpec(
            "rev_limit_ign_on", 0x154C42,
            "Ignition-cut backstop rev limiter trigger (ON, @0x2C290; matches "
            "Gen 3 0x1542D2); stock 14705.9 RPM (raw 37647).",
            "ign_backstop", True,
        ),
    )
}

PROFILES: dict[str, EcuProfile] = {
    p.ecu_id: p
    for p in (
        EcuProfile(
            "5JCZSJ00", "hayabusa_gen3",
            "GSX1300R Hayabusa Gen 3 (2021-2026)", "32990-10L0*",
            "real-dump-verified-unbundled", GEN3_MAPS, GEN3_SCALARS,
        ),
        EcuProfile(
            "5JCZSJ10", "hayabusa_gen3",
            "GSX1300R Hayabusa Gen 3 (2021-2026)", "32990-10L1*",
            "real-dump-verified-unbundled", GEN3_MAPS, GEN3_SCALARS,
        ),
        EcuProfile(
            "5JCZSJ20", "hayabusa_gen3",
            "GSX1300R Hayabusa Gen 3 (2021-2026)", "32990-10L2*",
            "real-dump-verified-unbundled", GEN3_MAPS, GEN3_SCALARS,
        ),
        EcuProfile(
            "5JCZSJ30", "hayabusa_gen3",
            "GSX1300R Hayabusa Gen 3 (2021-2026)", "32990-10L3*",
            "real-dump-verified-unbundled", GEN3_MAPS, GEN3_SCALARS,
        ),
        EcuProfile(
            "5JCZSJ40", "hayabusa_gen3",
            "GSX1300R Hayabusa Gen 3 (2021-2026)", "32990-10L4*",
            "real-dump-verified-unbundled", GEN3_MAPS, GEN3_SCALARS,
        ),
        EcuProfile(
            "5JCZSJA0", "hayabusa_gen3",
            "GSX1300R Hayabusa Gen 3 (2021-2026)", "32920-10LA*",
            "real-dump-verified-unbundled", GEN3_MAPS, GEN3_SCALARS,
        ),
        EcuProfile(
            "5JCZSJB0", "hayabusa_gen3",
            "GSX1300R Hayabusa Gen 3 (2021-2026)", "32920-10LB*",
            "real-dump-verified-unbundled", GEN3_MAPS, GEN3_SCALARS,
        ),
        EcuProfile(
            "5JCZSNC0", "hayabusa_gen3",
            "GSX1300R Hayabusa Gen 3 (2021-2026)", "32920-10LC*",
            "real-dump-verified-unbundled", GEN3_MAPS, GEN3_SCALARS,
        ),
        EcuProfile(
            "8J16ST01", "gsxr1000_m7",
            "GSX-R1000 / GSX-R1000R M7 (2026-2027)", "32990-48L00",
            "real-dump-verified-unbundled", GSXR_M7_MAPS, GSXR_M7_SCALARS,
            rpm_max=GSXR_M7_RPM_MAX, scalar_chains=GSXR_M7_SCALAR_CHAINS,
        ),
        EcuProfile(
            "8J16ST11", "gsxr1000_m7",
            "GSX-R1000 / GSX-R1000R M7 (2026-2027)", "32990-48L10 (US)",
            "real-dump-verified-unbundled", GSXR_M7_MAPS, GSXR_M7_SCALARS,
            rpm_max=GSXR_M7_RPM_MAX, scalar_chains=GSXR_M7_SCALAR_CHAINS,
        ),
        EcuProfile(
            "8J16ST21", "gsxr1000_m7",
            "GSX-R1000 / GSX-R1000R M7 (2026-2027)", "32990-48L20 (EU)",
            "real-dump-verified-unbundled", GSXR_M7_MAPS, GSXR_M7_SCALARS,
            rpm_max=GSXR_M7_RPM_MAX, scalar_chains=GSXR_M7_SCALAR_CHAINS,
        ),
        EcuProfile(
            "8J16ST30", "gsxr1000_m7",
            "GSX-R1000 / GSX-R1000R M7 (2026-2027)", "32990-48L30",
            "real-dump-verified-unbundled", GSXR_M7_MAPS, GSXR_M7_SCALARS,
            rpm_max=GSXR_M7_RPM_MAX, scalar_chains=GSXR_M7_SCALAR_CHAINS,
        ),
    )
}

CHECKSUM_ONLY_MODELS: dict[str, str] = {}

SCRAMBLED_KNOWN_MODELS: dict[str, str] = {
    "5JCXSJ10": "GSX1300R Hayabusa Gen 3 (32990-10L1*, scrambled lower-flash read)",
}

CHECKSUM_KNOWN_IDS: frozenset[str] = frozenset(
    set(PROFILES) | set(CHECKSUM_ONLY_MODELS) | set(SCRAMBLED_KNOWN_MODELS)
)

NOT_CLAIMED: dict[str, str] = {
    "no flashing or hardware test": (
        "Offline only (flash_ready=False, hardware_tested=False). No OBD/UDS/CAN "
        "transport, seed/key unlock, or Renesas programming path is implemented."
    ),
    "bootloader unread (0x00000..0x0FFFF)": (
        "Standard 2 MiB OBD/bench reads leave 0x00000..0x0FFFF erased 0xFF. "
        "Field 3a (0x1FFEF8, 0x5AA5A55A) is confirmed directly in ROM code "
        "(FUN_ram_000279b4); Field 1 (0x1FFAFE) and Field 3b (0x1FFEFC, "
        "0x5AA55AA5) verify 12/12 on plaintext factory reads, but the unread "
        "bootloader cannot be disassembled here to rule out extra checks."
    ),
    "CVN 0x1FFED4 preserved untouched": (
        "0x1FFED4 (u16le) is the SAE J1979 Mode 09 PID 06 CVN adjustment "
        "constant read by FUN_ram_00056c14 over 0x00000..0x1FFED3. It is "
        "reported read-only and never modified or spoofed."
    ),
    "no emissions, DTC-mask, speed-limiter, or code-region edits": (
        "DTC enable masks, O2/PAIR/EVAP switches, top-speed limiters, inactive "
        "blend/spare fuel slots (40 stock-duplicate tables), and all bytes "
        "outside 0x150000..0x1FF000 are excluded. The paid-origin "
        "Suzuki-GSXR1300-32910-10LX0.xdf, custom race/speed-density builds, "
        "and upstream XDF/decompiled files from Gen-3-hayabusa-binary-and-xdf "
        "are not used."
    ),
    "GSX-R1000 M7 (8J16ST*) withheld rev-cut & remaining descriptors": (
        "32990-48L00/10/20/30 enable editing only for the 43 ROM-xref-verified "
        "active maps and 22 active rev-limiter scalars (two 4-stage progressive "
        "OFF/ON fuel-cut ladders at 0x154C14..0x154C33 plus three single-pair "
        "limiters at 0x154C38..0x154C43, all disjoint from the 791 descriptors). "
        "The factory-disabled single in-gear slot 0x154C34..0x154C37 "
        "(25400/25500 RPM sentinel), the mode-select/debounce/ECT-gate bytes "
        "(0x154DC9..0x154DCC), the warm-up delay table (0x150B68), the 6 GPS "
        "gear-voltage windows (0x1743B2..0x1743C9), the 21 all-zero ETV mode "
        "4..6 slots, and the remaining 748 unlabeled descriptors are excluded."
    ),
    "unbundled binaries & other RH850 IDs": (
        "Only docs/Hayabusa gen 3 stock.bin (5JCXSJ10, scrambled lower flash) "
        "is bundled in this repo. Plaintext reads (all 8 Hayabusa Gen 3 "
        "5JCZSJ00/10/20/30/40/A0/B0/NC0 plus 4 GSX-R1000 M7 8J16ST*) are "
        "verified externally without bundling. Unchecked IDs (e.g. GSX-S1000, "
        "DR-Z4S) and container-wrapped reads (e.g. 5JCUSJ40.ori) are refused."
    ),
}


# --- checksum & plaintext helpers ---------------------------------------


def _shannon_entropy(chunk: bytes) -> float:
    n = len(chunk)
    if n == 0:
        return 0.0
    counts = Counter(chunk)
    return -sum((c / n) * math.log2(c / n) for c in counts.values())


def crc16_ccitt_false(data: bytes | bytearray | memoryview) -> int:
    """CRC-16/CCITT-FALSE (poly 0x1021, init 0xFFFF, non-reflected, xorout 0)."""
    return int(binascii.crc_hqx(data, 0xFFFF)) & 0xFFFF


def _is_ascii_id(chunk: bytes) -> bool:
    return all(0x21 <= b <= 0x7E for b in chunk)


def extract_ecu_id(raw: bytes | bytearray | memoryview) -> str:
    if len(raw) != FLASH_SIZE:
        return ""
    chunk = bytes(raw[ECU_ID_OFFSET : ECU_ID_OFFSET + ECU_ID_LEN])
    return chunk.decode("ascii") if _is_ascii_id(chunk) else ""


def extract_header_id(raw: bytes | bytearray | memoryview) -> str:
    if len(raw) != FLASH_SIZE:
        return ""
    chunk = bytes(raw[HDR_ID_OFFSET : HDR_ID_OFFSET + HDR_ID_LEN])
    return chunk.decode("ascii") if _is_ascii_id(chunk) else ""


def has_trailer_structure(raw: bytes | bytearray | memoryview) -> bool:
    """Check the fixed 32-byte structural trailer at ``0x1FFAF4..0x1FFF04``."""
    if len(raw) != FLASH_SIZE:
        return False
    buf = memoryview(raw)
    for off in MAGIC_OFFSETS:
        if bytes(buf[off : off + 4]) != MAGIC_BYTES:
            return False
    f1_start, f1_end, f1_pad = struct.unpack_from("<IIH", buf, F1_DESC_OFFSET)
    if (f1_start, f1_end, f1_pad) != (F1_START, F1_END_INCL, 0):
        return False
    f3_start, f3_end = struct.unpack_from("<II", buf, F3_DESC_OFFSET)
    if (f3_start, f3_end) != (F3_START, F3_END_INCL):
        return False
    if struct.unpack_from("<I", buf, F3_TAIL_ONE_OFFSET)[0] != 1:
        return False
    return bool(extract_ecu_id(buf))


def is_candidate(raw: bytes | bytearray | memoryview) -> bool:
    if not has_trailer_structure(raw):
        return False
    eid = extract_ecu_id(raw)
    if eid not in CHECKSUM_KNOWN_IDS:
        return False
    return len(set(bytes(raw[F1_START : F1_START + 0x100]))) > 1


def code_region_status(raw: bytes | bytearray | memoryview) -> tuple[bool, bool, float]:
    """Return ``(plaintext_ok, boot_erased_ff, entropy_0x10000)``."""
    buf = bytes(raw)
    boot_ff = buf[:BOOT_END] == b"\xFF" * BOOT_END
    ent = _shannon_entropy(buf[CODE_ENTROPY_SAMPLE_START:CODE_ENTROPY_SAMPLE_END])
    non_blank = len(set(buf[F1_START : F1_START + 0x100])) > 1
    return (boot_ff and non_blank and ent < CODE_ENTROPY_MAX_PLAINTEXT), boot_ff, round(ent, 3)


def checksum_record(raw: bytes | bytearray | memoryview) -> dict[str, Any] | None:
    """Verify Field 1 (CRC-16) and Field 3a/3b (sum32le/be) on a 2 MiB RH850 dump."""
    if not is_candidate(raw):
        return None
    buf = bytes(raw)
    eid = extract_ecu_id(buf)
    plaintext, boot_ff, ent = code_region_status(buf)

    f1_stored = struct.unpack_from(">H", buf, F1_CRC_OFFSET)[0]
    f1_computed = crc16_ccitt_false(memoryview(buf)[F1_START:F1_END_EXCL])
    f1_ok = f1_stored == f1_computed

    w0_stored = struct.unpack_from("<I", buf, F3_W0_OFFSET)[0]
    w1_stored = struct.unpack_from(">I", buf, F3_W1_OFFSET)[0]

    w0_body_cur = sum(_W0_UNPACK.unpack_from(buf, F3_START)) & 0xFFFFFFFF
    w0_sum_cur = (w0_body_cur + w0_stored) & 0xFFFFFFFF
    w0_ok = w0_sum_cur == F3_W0_TARGET

    w1_body_cur = sum(_W1_UNPACK.unpack_from(buf, F3_START)) & 0xFFFFFFFF
    w1_sum_cur = (w1_body_cur + w1_stored) & 0xFFFFFFFF
    w1_ok = w1_sum_cur == F3_W1_TARGET

    # Compute the exact post-repair Field 3 words assuming Field 1 is updated first.
    if f1_ok and w0_ok:
        w0_computed = w0_stored
        w1_computed = (F3_W1_TARGET - w1_body_cur) & 0xFFFFFFFF
    else:
        old_f1_le = struct.unpack_from("<I", buf, 0x1FFAFC)[0]
        new_f1_bytes = buf[0x1FFAFC:0x1FFAFE] + struct.pack(">H", f1_computed)
        new_f1_le = struct.unpack("<I", new_f1_bytes)[0]
        w0_body_new = (w0_body_cur - old_f1_le + new_f1_le) & 0xFFFFFFFF
        w0_computed = (F3_W0_TARGET - w0_body_new) & 0xFFFFFFFF

        old_f1_be = struct.unpack_from(">I", buf, 0x1FFAFC)[0]
        new_f1_be = struct.unpack(">I", new_f1_bytes)[0]
        old_w0_be = struct.unpack_from(">I", buf, F3_W0_OFFSET)[0]
        new_w0_be = struct.unpack(">I", struct.pack("<I", w0_computed))[0]
        w1_body_new = (w1_body_cur - old_f1_be + new_f1_be - old_w0_be + new_w0_be) & 0xFFFFFFFF
        w1_computed = (F3_W1_TARGET - w1_body_new) & 0xFFFFFFFF

    cvn = struct.unpack_from("<H", buf, CVN_OFFSET)[0]
    prof = PROFILES.get(eid)
    model = (
        prof.model
        if prof is not None
        else CHECKSUM_ONLY_MODELS.get(eid) or SCRAMBLED_KNOWN_MODELS.get(eid, "")
    )
    ok = plaintext and f1_ok and w0_ok and w1_ok
    rec: dict[str, Any] = {
        "algorithm": "suzuki_denso_rh850",
        "ecu_id": eid,
        "header_id": extract_header_id(buf),
        "model": model,
        "checksum_offset": F1_CRC_OFFSET,
        "checksum_spans": [[s, ln] for s, ln in CHECKSUM_SPANS],
        "code_region_plaintext": plaintext,
        "boot_region_erased_ff": boot_ff,
        "code_entropy_0x10000": ent,
        "field1_crc_offset": F1_CRC_OFFSET,
        "field1_stored": f1_stored,
        "field1_computed": f1_computed,
        "field1_ok": f1_ok,
        "field3_w0_offset": F3_W0_OFFSET,
        "field3_w0_stored": w0_stored,
        "field3_w0_computed": w0_computed,
        "field3_w0_sum": w0_sum_cur,
        "field3_w0_target": F3_W0_TARGET,
        "field3_w0_ok": w0_ok,
        "field3_w1_offset": F3_W1_OFFSET,
        "field3_w1_stored": w1_stored,
        "field3_w1_computed": w1_computed,
        "field3_w1_sum": w1_sum_cur,
        "field3_w1_target": F3_W1_TARGET,
        "field3_w1_ok": w1_ok,
        "cvn_offset": CVN_OFFSET,
        "cvn_constant": cvn,
        "cvn_untouched": True,
        "stored": f1_stored,
        "computed": f1_computed,
        "ok": ok,
    }
    if not plaintext:
        rec["note"] = (
            "lower flash 0x00000..0x0FFFF is not erased 0xFF or code entropy "
            f"({ent}) indicates a scrambled/encrypted read; repair is refused"
        )
    return rec


def repair_checksum(raw: bytes | bytearray | memoryview) -> bytes:
    """Repair Field 1 (``0x1FFAFE``), Field 3a (``0x1FFEF8``), and Field 3b (``0x1FFEFC``).

    Refuses (returns input unchanged) on non-matching images or scrambled
    non-plaintext reads. Never modifies ``0x1FFED4`` (OBD-II CVN constant).
    """
    buf = bytes(raw)
    rec = checksum_record(buf)
    if rec is None or not rec["code_region_plaintext"] or rec["ok"]:
        return buf
    out = bytearray(buf)
    f1 = crc16_ccitt_false(memoryview(out)[F1_START:F1_END_EXCL])
    struct.pack_into(">H", out, F1_CRC_OFFSET, f1)
    w0_body = sum(_W0_UNPACK.unpack_from(out, F3_START)) & 0xFFFFFFFF
    w0 = (F3_W0_TARGET - w0_body) & 0xFFFFFFFF
    struct.pack_into("<I", out, F3_W0_OFFSET, w0)
    w1_body = sum(_W1_UNPACK.unpack_from(out, F3_START)) & 0xFFFFFFFF
    w1 = (F3_W1_TARGET - w1_body) & 0xFFFFFFFF
    struct.pack_into(">I", out, F3_W1_OFFSET, w1)
    return bytes(out)


# --- descriptor resolution & scaling ------------------------------------


def _read_elem(data: bytes | bytearray, off: int, elem_bytes: int) -> int:
    if elem_bytes == 1:
        return data[off]
    return int(struct.unpack_from("<H", data, off)[0])


def _write_elem(out: bytearray, off: int, elem_bytes: int, value: int) -> None:
    if elem_bytes == 1:
        out[off] = value
    else:
        struct.pack_into("<H", out, off, value)


def _round_half_away(value: float) -> int:
    if value >= 0.0:
        return int(math.floor(value + 0.5))
    return int(math.ceil(value - 0.5))


def raw_to_display(category: str, raw: int) -> float | int:
    if category == "ign":
        return round((raw - IGN_RAW_ZERO_OFFSET) * IGN_DEG_PER_RAW + IGN_DEG_BASE, 2)
    return raw


def _axis_x_display(category: str, raw: int) -> float | int:
    if category == "ign_dwell":
        return round(raw / 51.2, 2)
    return raw


def _axis_y_display(raw: int) -> float:
    return round(raw / RPM_SCALE, 1)


def _resolve_maps(
    data: bytes, map_specs: dict[str, MapSpec] = GEN3_MAPS
) -> tuple[dict[str, ResolvedMap], str]:
    resolved: dict[str, ResolvedMap] = {}
    z_spans: list[tuple[int, int, str]] = []
    for name, spec in map_specs.items():
        try:
            entry = _dl.read_entry(data, spec.desc_offset, byteorder="little")
        except _dl.DensoLayoutError as exc:
            return {}, f"descriptor {name} @0x{spec.desc_offset:X}: {exc}"
        if data[spec.desc_offset + 3] != 0 or data[spec.desc_offset + 16 : spec.desc_offset + 20] != b"\x00\x00\x00\x00":
            return {}, f"descriptor {name} @0x{spec.desc_offset:X} has non-zero padding"
        if entry.kind != spec.kind:
            return {}, (
                f"descriptor {name} @0x{spec.desc_offset:X} kind 0x{entry.kind:02X} "
                f"!= expected 0x{spec.kind:02X}"
            )
        if (entry.cols, entry.rows) != (spec.cols, spec.rows):
            return {}, (
                f"descriptor {name} @0x{spec.desc_offset:X} shape "
                f"{entry.cols}x{entry.rows} != expected {spec.cols}x{spec.rows}"
            )
        if entry.y_address is None or entry.y_bits is None:
            return {}, f"descriptor {name} @0x{spec.desc_offset:X} is not 3-D"
        for label, addr, width, count in (
            ("x", entry.x_address, entry.x_bits // 8, entry.cols),
            ("y", entry.y_address, entry.y_bits // 8, entry.rows),
            ("z", entry.z_address, entry.z_bits // 8, entry.cells),
        ):
            if width == 2 and addr & 1:
                return {}, f"descriptor {name} {label} pointer 0x{addr:X} is misaligned"
            if not (CAL_START <= addr and addr + count * width <= CAL_END):
                return {}, (
                    f"descriptor {name} {label} range 0x{addr:X}..0x{addr + count * width:X} "
                    "is outside calibration region 0x150000..0x1FF000"
                )
        axes = _dl.check_axes(data, entry, byteorder="little")
        if not axes["ordered"]:
            return {}, f"descriptor {name} @0x{spec.desc_offset:X} has non-monotonic axis"
        x_dir = axes["axes"]["x"]["direction"]
        want_x = "falling" if spec.x_decreasing else "rising"
        if x_dir != want_x:
            return {}, f"descriptor {name} x axis direction {x_dir!r} != {want_x!r} (not monotonic)"
        if axes["axes"]["y"]["direction"] != "rising":
            return {}, f"descriptor {name} y axis is not monotonically rising"
        resolved[name] = ResolvedMap(spec=spec, entry=entry)
        z_spans.append((entry.z_address, entry.z_address + entry.z_bytes, name))

    z_spans.sort()
    for (a_lo, a_hi, a_name), (b_lo, _, b_name) in zip(z_spans, z_spans[1:]):
        if a_hi > b_lo:
            return {}, (
                f"map {a_name} (0x{a_lo:X}..0x{a_hi:X}) overlaps {b_name} (0x{b_lo:X})"
            )
    return resolved, ""


def _descriptor_summary(data: bytes) -> dict[str, Any]:
    entries = _dl.scan_inline_entries(data, start=CAL_START, end=CAL_END, byteorder="little")
    three_d = sum(1 for e in entries if e.is_3d)
    spans = sorted({(e.z_address, e.z_address + e.z_bytes) for e in entries})
    overlap = any(a_hi > b_lo for (_, a_hi), (b_lo, _) in zip(spans, spans[1:]))
    return {
        "scan_window": f"0x{CAL_START:06X}..0x{CAL_END:06X}",
        "descriptors": len(entries),
        "maps_3d": three_d,
        "maps_2d": len(entries) - three_d,
        "unique_data_regions": len(spans),
        "overlapping_data": overlap,
    }


def _format_checksum_dict(rec: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {
        "algorithm": "suzuki_denso_rh850",
        "code_region_plaintext": bool(rec["code_region_plaintext"]),
        "boot_region_erased_ff": bool(rec["boot_region_erased_ff"]),
        "code_entropy_0x10000": rec["code_entropy_0x10000"],
        "field1": {
            "offset": f"0x{F1_CRC_OFFSET:06X}",
            "range": f"0x{F1_START:06X}..0x{F1_END_INCL:06X}",
            "stored": f"0x{rec['field1_stored']:04X}",
            "computed": f"0x{rec['field1_computed']:04X}",
            "ok": bool(rec["field1_ok"]),
        },
        "field3_w0": {
            "offset": f"0x{F3_W0_OFFSET:06X}",
            "range": f"0x{F3_START:06X}..0x{F3_END_INCL:06X}",
            "stored": f"0x{rec['field3_w0_stored']:08X}",
            "computed": f"0x{rec['field3_w0_computed']:08X}",
            "sum32le": f"0x{rec['field3_w0_sum']:08X}",
            "target": f"0x{F3_W0_TARGET:08X}",
            "ok": bool(rec["field3_w0_ok"]),
        },
        "field3_w1": {
            "offset": f"0x{F3_W1_OFFSET:06X}",
            "range": f"0x{F3_START:06X}..0x{F3_W1_OFFSET - 1:06X}",
            "stored": f"0x{rec['field3_w1_stored']:08X}",
            "computed": f"0x{rec['field3_w1_computed']:08X}",
            "sum32be": f"0x{rec['field3_w1_sum']:08X}",
            "target": f"0x{F3_W1_TARGET:08X}",
            "ok": bool(rec["field3_w1_ok"]),
        },
        "cvn_0x1ffed4": {
            "offset": f"0x{CVN_OFFSET:06X}",
            "value": f"0x{rec['cvn_constant']:04X}",
            "untouched": True,
        },
        "ok": bool(rec["ok"]),
    }
    if "note" in rec:
        out["note"] = rec["note"]
    return out


# --- verification & inspection ------------------------------------------


@dataclass(frozen=True)
class VerifyReport:
    ok: bool
    layout_ok: bool
    editable: bool
    blocked_reason: str
    size: int
    sha256: str
    ecu_id: str
    header_id: str
    profile: EcuProfile | None
    checksum: dict[str, Any] | None
    map_count: int
    hardware_tested: bool = False

    def as_dict(self) -> dict[str, Any]:
        model = (
            self.profile.model
            if self.profile is not None
            else CHECKSUM_ONLY_MODELS.get(self.ecu_id)
            or SCRAMBLED_KNOWN_MODELS.get(self.ecu_id)
        )
        evidence = (
            self.profile.evidence
            if self.profile is not None
            else (
                "checksum-only"
                if self.ecu_id in CHECKSUM_ONLY_MODELS
                else "scrambled-read-only"
                if self.ecu_id in SCRAMBLED_KNOWN_MODELS
                else None
            )
        )
        return {
            "ok": self.ok,
            "layout_ok": self.layout_ok,
            "editable": self.editable,
            "blocked_reason": self.blocked_reason,
            "size": self.size,
            "expected_size": FLASH_SIZE,
            "sha256": self.sha256,
            "ecu_id": self.ecu_id,
            "header_id": self.header_id,
            "family": self.profile.family if self.profile else None,
            "model": model,
            "part_hint": self.profile.part_hint if self.profile else None,
            "evidence": evidence,
            "checksum": _format_checksum_dict(self.checksum) if self.checksum else None,
            "map_count": self.map_count,
            "flash_ready": False,
            "hardware_tested": self.hardware_tested,
        }


def verify_image(raw: bytes) -> VerifyReport:
    """Validate size, trailer, known ECU ID, plaintext code region, checksums, and maps."""
    data = bytes(raw)
    sha = hashlib.sha256(data).hexdigest()
    size = len(data)
    if size != FLASH_SIZE:
        return VerifyReport(
            False, False, False,
            f"expected exact 2,097,152-byte (2 MiB) image (got {size} bytes)",
            size, sha, "", "", None, None, 0,
        )
    eid = extract_ecu_id(data)
    hdr = extract_header_id(data)
    if not has_trailer_structure(data):
        return VerifyReport(
            False, False, False,
            "missing Suzuki RH850 trailer (0x5AA5A55A magics, Field 1/3 range descriptors, or ASCII ID)",
            size, sha, eid, hdr, None, None, 0,
        )
    cs_rec = checksum_record(data)
    if cs_rec is None:
        return VerifyReport(
            False, False, False,
            f"ECU ID {eid!r} is not in the supported Suzuki Denso RH850 list (or image is blank)",
            size, sha, eid, hdr, None, None, 0,
        )
    if not cs_rec["code_region_plaintext"]:
        return VerifyReport(
            False, False, False,
            (
                f"ECU ID {eid!r} has non-plaintext lower flash "
                f"(boot_erased_ff={cs_rec['boot_region_erased_ff']}, "
                f"entropy={cs_rec['code_entropy_0x10000']}); "
                "checksum verification and editing require a plaintext 2 MiB read"
            ),
            size, sha, eid, hdr, None, cs_rec, 0,
        )
    prof = PROFILES.get(eid)
    if prof is None:
        return VerifyReport(
            False, False, False,
            f"ECU ID {eid!r} supports checksum verification only (map layout not enabled for editing)",
            size, sha, eid, hdr, None, cs_rec, 0,
        )
    resolved, err = _resolve_maps(data, prof.maps)
    if err:
        return VerifyReport(False, False, False, err, size, sha, eid, hdr, prof, cs_rec, 0)
    cs_ok = bool(cs_rec["ok"])
    if cs_ok:
        reason = ""
    else:
        bad = [
            lbl
            for lbl, flag in (
                ("Field 1 @0x1FFAFE", cs_rec["field1_ok"]),
                ("Field 3a @0x1FFEF8", cs_rec["field3_w0_ok"]),
                ("Field 3b @0x1FFEFC", cs_rec["field3_w1_ok"]),
            )
            if not flag
        ]
        reason = f"checksum mismatch: {', '.join(bad)}"
    return VerifyReport(
        ok=cs_ok, layout_ok=True, editable=cs_ok, blocked_reason=reason,
        size=size, sha256=sha, ecu_id=eid, header_id=hdr,
        profile=prof, checksum=cs_rec, map_count=len(resolved),
    )


def inspect_image(
    raw: bytes, path: str = "<bytes>", *, map_name: str | None = None
) -> dict[str, Any]:
    """Read-only inspection of a Suzuki 2 MiB Denso RH850 image."""
    data = bytes(raw)
    rep = verify_image(data)
    maps_out: dict[str, Any] = {}
    scalars_out: dict[str, Any] = {}
    desc_summary: dict[str, Any] | None = None

    if rep.profile is not None and rep.layout_ok:
        resolved, _ = _resolve_maps(data, rep.profile.maps)
        if map_name is not None and map_name not in resolved:
            raise ValueError(f"unknown map {map_name!r} for {rep.ecu_id}")
        for name, rm in resolved.items():
            e, sp = rm.entry, rm.spec
            raw_grid = [
                [
                    _read_elem(data, e.z_address + (r * e.cols + c) * rm.elem_bytes, rm.elem_bytes)
                    for c in range(e.cols)
                ]
                for r in range(e.rows)
            ]
            flat = [v for row in raw_grid for v in row]
            item: dict[str, Any] = {
                "name": name,
                "category": sp.category,
                "desc_offset": f"0x{e.offset:06X}",
                "z_offset": f"0x{e.z_address:06X}",
                "rows": e.rows,
                "cols": e.cols,
                "elem_bytes": rm.elem_bytes,
                "unit": sp.z_unit,
                "raw_range": [min(flat), max(flat)],
                "display_range": [
                    raw_to_display(sp.category, min(flat)),
                    raw_to_display(sp.category, max(flat)),
                ],
                "compact": sp.compact,
            }
            if map_name == name:
                assert e.y_address is not None and e.y_bits is not None
                x_raw = [
                    _read_elem(data, e.x_address + i * (e.x_bits // 8), e.x_bits // 8)
                    for i in range(e.cols)
                ]
                y_raw = [
                    _read_elem(data, e.y_address + i * (e.y_bits // 8), e.y_bits // 8)
                    for i in range(e.rows)
                ]
                item["x_axis"] = [_axis_x_display(sp.category, v) for v in x_raw]
                item["y_axis"] = [_axis_y_display(v) for v in y_raw]
                item["raw_grid"] = raw_grid
                item["display_grid"] = [
                    [raw_to_display(sp.category, v) for v in row] for row in raw_grid
                ]
            maps_out[name] = item

        for sname, sc in rep.profile.scalars.items():
            rv = _read_elem(data, sc.offset, 2)
            scalars_out[sname] = {
                "offset": f"0x{sc.offset:06X}",
                "elem_bytes": 2,
                "raw": rv,
                "rpm": round(rv / RPM_SCALE, 1),
                "note": sc.note,
            }
    elif rep.ecu_id in (set(CHECKSUM_ONLY_MODELS) | set(SCRAMBLED_KNOWN_MODELS)) and len(data) == FLASH_SIZE:
        desc_summary = _descriptor_summary(data)

    return {
        "writes_file": False,
        "path": path,
        "verification": rep.as_dict(),
        "descriptor_summary": desc_summary,
        "scalars": scalars_out,
        "map_count": len(maps_out),
        "maps": maps_out,
        "flash_ready": False,
        "hardware_tested": False,
        "upstream_source": UPSTREAM_SOURCE,
        "upstream_license": UPSTREAM_LICENSE,
        "not_claimed": dict(NOT_CLAIMED),
    }


# --- offline editing ----------------------------------------------------


def _require_int(val: Any, label: str) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"{label} must be an integer (got {type(val).__name__})")
    return val


def _require_num(val: Any, label: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"{label} must be a number (got {type(val).__name__})")
    fv = float(val)
    if not math.isfinite(fv):
        raise ValueError(f"{label} must be finite")
    return fv


def _cs_tag(rec: dict[str, Any]) -> str:
    return (
        f"F1=0x{rec['field1_stored']:04X} "
        f"W0=0x{rec['field3_w0_stored']:08X} "
        f"W1=0x{rec['field3_w1_stored']:08X}"
    )


@dataclass(frozen=True)
class BuildResult:
    source_sha256: str
    output_sha256: str
    output_bytes: bytes
    ecu_id: str
    model: str
    changed_bytes: int
    changed_cells: int
    changed_scalars: int
    checksum_before: str
    checksum_after: str
    checksum_updated: bool
    cvn_preserved: bool
    byte_identical_to_source: bool
    flash_ready: bool = False
    hardware_tested: bool = False

    def metadata_dict(self) -> dict[str, Any]:
        return {
            "source_sha256": self.source_sha256,
            "output_sha256": self.output_sha256,
            "output_size": len(self.output_bytes),
            "ecu_id": self.ecu_id,
            "model": self.model,
            "changed_bytes": self.changed_bytes,
            "changed_cells": self.changed_cells,
            "changed_scalars": self.changed_scalars,
            "checksum_before": self.checksum_before,
            "checksum_after": self.checksum_after,
            "checksum_updated": self.checksum_updated,
            "cvn_preserved": self.cvn_preserved,
            "byte_identical_to_source": self.byte_identical_to_source,
            "flash_ready": self.flash_ready,
            "hardware_tested": self.hardware_tested,
        }


def apply_edits(
    raw: bytes,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    allow_checksum_repair: bool = False,
) -> BuildResult:
    """Apply bounded edits to a validated plaintext Suzuki Denso RH850 2 MiB image."""
    data = bytes(raw)
    src_sha = hashlib.sha256(data).hexdigest()
    if expected_source_sha256 is not None and src_sha != expected_source_sha256.strip():
        raise ValueError(
            f"source SHA-256 mismatch: expected {expected_source_sha256}, got {src_sha}"
        )
    if not isinstance(edits, list):
        raise ValueError("edits must be a list of edit objects")

    rep = verify_image(data)
    if not rep.layout_ok or rep.profile is None or rep.checksum is None:
        raise ValueError(f"edit refused: {rep.blocked_reason}")
    if not rep.ok and not allow_checksum_repair:
        raise ValueError(
            f"edit refused: {rep.blocked_reason} "
            "(pass allow_checksum_repair=True to explicitly repair stale checksums)"
        )

    prof = rep.profile
    resolved, _ = _resolve_maps(data, prof.maps)
    rpm_raw_min = int(round(prof.rpm_min * RPM_SCALE))
    rpm_raw_max = int(round(prof.rpm_max * RPM_SCALE))
    out = bytearray(data)
    touched: set[int] = set()
    changed_cells = 0
    changed_scalars = 0

    def _claim(off: int, length: int, label: str) -> None:
        span = set(range(off, off + length))
        if span & touched:
            raise ValueError(f"overlapping edit touching {label} at 0x{off:X}")
        touched.update(span)

    for idx, ed in enumerate(edits):
        if not isinstance(ed, dict):
            raise ValueError(f"edit[{idx}] must be a JSON object")
        kind = ed.get("kind")
        if kind == "cell":
            extra = set(ed) - {"kind", "map", "row", "col", "raw"}
            if extra:
                raise ValueError(f"edit[{idx}] unknown cell fields: {sorted(extra)}")
            rm = resolved.get(ed.get("map"))  # type: ignore[arg-type]
            if rm is None:
                raise ValueError(f"edit[{idx}] unknown map {ed.get('map')!r}")
            row = _require_int(ed.get("row"), f"edit[{idx}].row")
            col = _require_int(ed.get("col"), f"edit[{idx}].col")
            new_raw = _require_int(ed.get("raw"), f"edit[{idx}].raw")
            if not (0 <= row < rm.entry.rows and 0 <= col < rm.entry.cols):
                raise ValueError(f"edit[{idx}] ({row},{col}) outside {rm.entry.rows}x{rm.entry.cols}")
            max_raw = (1 << (rm.elem_bytes * 8)) - 1
            if not (0 <= new_raw <= max_raw):
                raise ValueError(f"edit[{idx}].raw {new_raw} outside 0..{max_raw}")
            off = rm.entry.z_address + (row * rm.entry.cols + col) * rm.elem_bytes
            old_raw = _read_elem(out, off, rm.elem_bytes)
            if rm.spec.category == "ign":
                if abs(new_raw - old_raw) > IGN_DELTA_MAX:
                    raise ValueError(
                        f"edit[{idx}] ignition delta {new_raw - old_raw:+d} exceeds ±{IGN_DELTA_MAX}"
                    )
            else:
                margin = max(int(math.ceil(old_raw * SCALE_PCT_MAX / 100.0)), CELL_SMALL_ABS_MARGIN)
                if abs(new_raw - old_raw) > margin:
                    raise ValueError(
                        f"edit[{idx}] delta {new_raw - old_raw:+d} exceeds ±{margin} "
                        f"(±{SCALE_PCT_MAX:.0f}% / min ±{CELL_SMALL_ABS_MARGIN})"
                    )
            _claim(off, rm.elem_bytes, f"{rm.spec.name}[{row},{col}]")
            if new_raw != old_raw:
                _write_elem(out, off, rm.elem_bytes, new_raw)
                changed_cells += 1

        elif kind == "scale":
            extra = set(ed) - {"kind", "map", "pct"}
            if extra:
                raise ValueError(f"edit[{idx}] unknown scale fields: {sorted(extra)}")
            rm = resolved.get(ed.get("map"))  # type: ignore[arg-type]
            if rm is None:
                raise ValueError(f"edit[{idx}] unknown map {ed.get('map')!r}")
            if rm.spec.category == "ign":
                raise ValueError(f"edit[{idx}] use kind='offset' on ignition maps, not 'scale'")
            pct = _require_num(ed.get("pct"), f"edit[{idx}].pct")
            if not (-SCALE_PCT_MAX <= pct <= SCALE_PCT_MAX):
                raise ValueError(f"edit[{idx}].pct {pct} outside ±{SCALE_PCT_MAX:.0f}%")
            _claim(rm.entry.z_address, rm.byte_size, rm.spec.name)
            factor = 1.0 + pct / 100.0
            max_raw = (1 << (rm.elem_bytes * 8)) - 1
            for i in range(rm.entry.cells):
                off = rm.entry.z_address + i * rm.elem_bytes
                old_raw = _read_elem(out, off, rm.elem_bytes)
                new_raw = max(0, min(max_raw, _round_half_away(old_raw * factor)))
                if new_raw != old_raw:
                    _write_elem(out, off, rm.elem_bytes, new_raw)
                    changed_cells += 1

        elif kind == "offset":
            extra = set(ed) - {"kind", "map", "delta_raw"}
            if extra:
                raise ValueError(f"edit[{idx}] unknown offset fields: {sorted(extra)}")
            rm = resolved.get(ed.get("map"))  # type: ignore[arg-type]
            if rm is None:
                raise ValueError(f"edit[{idx}] unknown map {ed.get('map')!r}")
            if rm.spec.category != "ign":
                raise ValueError(f"edit[{idx}] kind='offset' is allowed on ignition maps only")
            delta = _require_int(ed.get("delta_raw"), f"edit[{idx}].delta_raw")
            if not (-IGN_DELTA_MAX <= delta <= IGN_DELTA_MAX):
                raise ValueError(f"edit[{idx}].delta_raw {delta} exceeds ±{IGN_DELTA_MAX}")
            _claim(rm.entry.z_address, rm.byte_size, rm.spec.name)
            for i in range(rm.entry.cells):
                off = rm.entry.z_address + i
                old_raw = out[off]
                new_raw = max(0, min(255, old_raw + delta))
                if new_raw != old_raw:
                    out[off] = new_raw
                    changed_cells += 1

        elif kind == "scalar":
            extra = set(ed) - {"kind", "name", "raw", "rpm"}
            if extra:
                raise ValueError(f"edit[{idx}] unknown scalar fields: {sorted(extra)}")
            if ("raw" in ed) == ("rpm" in ed):
                raise ValueError(f"edit[{idx}] scalar edit must specify exactly one of 'raw' or 'rpm'")
            sc = prof.scalars.get(ed.get("name"))  # type: ignore[arg-type]
            if sc is None:
                raise ValueError(f"edit[{idx}] unknown scalar {ed.get('name')!r}")
            if "rpm" in ed:
                rpm_val = _require_num(ed["rpm"], f"edit[{idx}].rpm")
                if not (prof.rpm_min <= rpm_val <= prof.rpm_max):
                    raise ValueError(
                        f"edit[{idx}].rpm {rpm_val} outside {prof.rpm_min}..{prof.rpm_max}"
                    )
                new_raw = _round_half_away(rpm_val * RPM_SCALE)
            else:
                new_raw = _require_int(ed["raw"], f"edit[{idx}].raw")
            if not (rpm_raw_min <= new_raw <= rpm_raw_max):
                raise ValueError(
                    f"edit[{idx}].raw {new_raw} outside {rpm_raw_min}..{rpm_raw_max} "
                    f"({prof.rpm_min}..{prof.rpm_max} RPM)"
                )
            _claim(sc.offset, 2, sc.name)
            old_raw = _read_elem(out, sc.offset, 2)
            if new_raw != old_raw:
                _write_elem(out, sc.offset, 2, new_raw)
                changed_scalars += 1
        else:
            raise ValueError(
                f"edit[{idx}] unknown kind {kind!r}; expected cell, scale, offset, or scalar"
            )

    # Enforce strict OFF < ON hysteresis on every editable rev-limiter pair.
    pairs: dict[str, dict[bool, int]] = {}
    for sc in prof.scalars.values():
        pairs.setdefault(sc.pair_key, {})[sc.is_on] = _read_elem(out, sc.offset, 2)
    for pair_key, vals in pairs.items():
        if vals[False] >= vals[True]:
            raise ValueError(
                f"rev-limiter hysteresis invalid for {pair_key}: "
                f"OFF ({vals[False] / RPM_SCALE:.1f} RPM) must be < "
                f"ON ({vals[True] / RPM_SCALE:.1f} RPM)"
            )

    # Enforce non-decreasing stage boundaries across progressive rev-cut ladders
    # (s1_off < s1_on <= s2_off < s2_on <= s3_off < s3_on <= s4_off < s4_on).
    for chain_name, names in prof.scalar_chains:
        cvals = [_read_elem(out, prof.scalars[n].offset, 2) for n in names]
        for i in range(1, len(cvals) - 1, 2):
            if cvals[i] > cvals[i + 1]:
                raise ValueError(
                    f"rev-limiter stage ordering invalid for {chain_name}: "
                    f"{names[i]} ({cvals[i] / RPM_SCALE:.1f} RPM) must be <= "
                    f"{names[i + 1]} ({cvals[i + 1] / RPM_SCALE:.1f} RPM)"
                )

    repaired = repair_checksum(out)
    after_rec = checksum_record(repaired)
    if after_rec is None or not after_rec["ok"]:
        raise ValueError("internal error: post-repair checksum verification failed")
    if repaired[CVN_OFFSET : CVN_OFFSET + CVN_LEN] != data[CVN_OFFSET : CVN_OFFSET + CVN_LEN]:
        raise ValueError("internal error: CVN constant 0x1FFED4 was unexpectedly modified")
    if repaired[:BOOT_END] != data[:BOOT_END]:
        raise ValueError("internal error: bootloader region 0x00000..0x0FFFF changed")

    diff_offsets = {i for i, (a, b) in enumerate(zip(data, repaired)) if a != b}
    if not diff_offsets <= (touched | _CHECKSUM_BYTES):
        raise ValueError("internal error: unexpected bytes changed outside edited/checksum spans")

    cs_before = _cs_tag(rep.checksum)
    cs_after = _cs_tag(after_rec)
    return BuildResult(
        source_sha256=src_sha,
        output_sha256=hashlib.sha256(repaired).hexdigest(),
        output_bytes=repaired,
        ecu_id=prof.ecu_id,
        model=prof.model,
        changed_bytes=len(diff_offsets),
        changed_cells=changed_cells,
        changed_scalars=changed_scalars,
        checksum_before=cs_before,
        checksum_after=cs_after,
        checksum_updated=cs_before != cs_after,
        cvn_preserved=True,
        byte_identical_to_source=repaired == data,
    )


# --- TunerPro 1.60 XDF export -------------------------------------------


def _xml_escape(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _xdf_axis_xml(
    axis_id: str,
    addr: int,
    count: int,
    bits: int,
    unit: str,
    equation: str,
    dec: int,
) -> str:
    # mmedtypeflags="0x02" selects unsigned little-endian (LSB first).
    return "\n".join((
        f'    <XDFAXIS id="{axis_id}" uniqueid="0x0">',
        f'      <EMBEDDEDDATA mmedtypeflags="0x02" mmedaddress="0x{addr:X}" '
        f'mmedelementsizebits="{bits}" mmedcolcount="{count}" '
        'mmedmajorstridebits="0" mmedminorstridebits="0" />',
        f"      <indexcount>{count}</indexcount>",
        f"      <units>{_xml_escape(unit)}</units>",
        f"      <decimalpl>{dec}</decimalpl>",
        "      <outputtype>1</outputtype>",
        f'      <MATH equation="{equation}"><VAR id="X" /></MATH>',
        "    </XDFAXIS>",
    ))


def export_xdf(raw: bytes, *, title: str | None = None, all_maps: bool = False) -> str:
    """Emit a TunerPro 1.60 XDF from validated runtime descriptors of an RH850 image."""
    data = bytes(raw)
    rep = verify_image(data)
    if not rep.layout_ok or rep.profile is None:
        raise ValueError(f"XDF export refused: {rep.blocked_reason}")
    prof = rep.profile
    resolved, _ = _resolve_maps(data, prof.maps)
    hdr_title = title or f"Suzuki Denso RH850 {prof.ecu_id} - {prof.model}"
    prov_suffix = (
        f"Source: {UPSTREAM_SOURCE} ({UPSTREAM_LICENSE})"
        + (
            f" + RH850 ROM xref against ApexECUVault@{VAULT_COMMIT[:8]} (MIT)."
            if prof.family == "gsxr1000_m7"
            else (
                " + stock bin verified against "
                f"Gen-3-hayabusa-binary-and-xdf@{EXT_STOCK_COMMIT[:8]} "
                "(no license stated; standing policy, stock bin only)."
                if prof.ecu_id in EXT_STOCK_IDS
                else "."
            )
        )
    )
    desc = (
        f"Generated offline from validated RH850 inline LE Denso descriptors for "
        f"{prof.ecu_id} ({prof.model}, {prof.part_hint}, SHA-256 {rep.sha256[:16]}). "
        "Repair Field 1 (0x1FFAFE CRC-16/CCITT-FALSE), Field 3a (0x1FFEF8 sum32le=0x5AA5A55A), "
        "and Field 3b (0x1FFEFC sum32be=0x5AA55AA5) via suzuki_denso_rh850 after editing; "
        "leave OBD-II CVN constant 0x1FFED4 untouched. Offline only; hardware_tested=false. "
        f"{prov_suffix}"
    )
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<XDFFORMAT version="1.60">',
        "  <XDFHEADER>",
        "    <flags>0x1</flags>",
        "    <fileversion>1.0</fileversion>",
        f"    <deftitle>{_xml_escape(hdr_title)}</deftitle>",
        f"    <description>{_xml_escape(desc)}</description>",
        f"    <author>GuzziOnBoard (from Gen3-hayabusa-bin-xdf@{UPSTREAM_COMMIT[:8]}, {UPSTREAM_LICENSE})</author>",
        '    <BASEOFFSET offset="0" subtract="0" />',
        '    <DEFAULTS datasizeinbits="16" sigdigits="2" outputtype="1" '
        'signed="0" lsbfirst="1" float="0" />',
        f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{FLASH_SIZE:X}" '
        'regioncolor="0x0" regionflags="0x0" name="P-Flash" desc="Renesas RH850 R7F701201 2 MiB" />',
        "  </XDFHEADER>",
    ]
    uid = 0x700
    for rm in resolved.values():
        sp, e = rm.spec, rm.entry
        if not all_maps and not sp.compact:
            continue
        assert e.y_address is not None and e.y_bits is not None
        uid += 1
        z_eq, z_dec = ("(X-64)*0.3515625+7", 2) if sp.category == "ign" else ("X", 0)
        x_eq, x_dec = ("X/51.2", 2) if sp.category == "ign_dwell" else ("X", 0)
        bits = rm.elem_bytes * 8
        stride = e.cols * bits
        lines.extend((
            f'  <XDFTABLE uniqueid="0x{uid:X}" flags="0x0">',
            f"    <title>{_xml_escape(sp.name)}</title>",
            f"    <description>desc 0x{e.offset:06X}, data 0x{e.z_address:06X}</description>",
            _xdf_axis_xml("x", e.x_address, e.cols, e.x_bits, sp.x_unit, x_eq, x_dec),
            _xdf_axis_xml("y", e.y_address, e.rows, e.y_bits, "RPM", "X/2.56", 0),
            '    <XDFAXIS id="z">',
            f'      <EMBEDDEDDATA mmedtypeflags="0x02" mmedaddress="0x{e.z_address:X}" '
            f'mmedelementsizebits="{bits}" mmedrowcount="{e.rows}" '
            f'mmedcolcount="{e.cols}" mmedmajorstridebits="{stride}" mmedminorstridebits="0" />',
            f"      <units>{_xml_escape(sp.z_unit)}</units>",
            f"      <decimalpl>{z_dec}</decimalpl>",
            "      <outputtype>1</outputtype>",
            f'      <MATH equation="{z_eq}"><VAR id="X" /></MATH>',
            "    </XDFAXIS>",
            "  </XDFTABLE>",
        ))
    for sc in prof.scalars.values():
        uid += 1
        lines.extend((
            f'  <XDFCONSTANT uniqueid="0x{uid:X}" flags="0x0">',
            f"    <title>{_xml_escape(sc.name)}</title>",
            f"    <description>{_xml_escape(sc.note)}</description>",
            f'    <EMBEDDEDDATA mmedtypeflags="0x02" mmedaddress="0x{sc.offset:X}" '
            'mmedelementsizebits="16" mmedmajorstridebits="0" mmedminorstridebits="0" />',
            "    <units>RPM</units>",
            "    <decimalpl>0</decimalpl>",
            "    <outputtype>1</outputtype>",
            '    <MATH equation="X/2.56"><VAR id="X" /></MATH>',
            "  </XDFCONSTANT>",
        ))
    lines.append("</XDFFORMAT>")
    return "\n".join(lines) + "\n"


def format_report(info: dict[str, Any]) -> str:
    v = info["verification"]
    cs = v.get("checksum") or {}
    lines = [
        f"{info['path']}  ({v['size']} bytes, sha256 {v['sha256'][:16]})",
        f"  ecu_id={v['ecu_id'] or '-'}  header={v['header_id'] or '-'}  "
        f"model={v['model'] or '-'}  evidence={v['evidence'] or '-'}",
        f"  layout_ok={v['layout_ok']}  maps={v['map_count']}  editable={v['editable']}",
    ]
    if cs:
        f1 = cs["field1"]
        w0 = cs["field3_w0"]
        w1 = cs["field3_w1"]
        cvn = cs["cvn_0x1ffed4"]
        lines.append(
            f"  plaintext={cs['code_region_plaintext']} "
            f"(boot_ff={cs['boot_region_erased_ff']}, ent={cs['code_entropy_0x10000']})  "
            f"F1={f1['stored']}/{f1['computed']}({f1['ok']})  "
            f"W0={w0['stored']}/{w0['computed']}({w0['ok']})  "
            f"W1={w1['stored']}/{w1['computed']}({w1['ok']})  "
            f"CVN@0x1FFED4={cvn['value']}(untouched)"
        )
    if v["blocked_reason"]:
        lines.append(f"  blocked: {v['blocked_reason']}")
    ds = info.get("descriptor_summary")
    if ds:
        lines.append(
            f"  inline LE descriptors ({ds['scan_window']}): {ds['descriptors']} "
            f"({ds['maps_3d']} 3-D, {ds['maps_2d']} 2-D, overlap={ds['overlapping_data']})"
        )
    lines.append("  hardware_tested=False  flash_ready=False")
    return "\n".join(lines)
