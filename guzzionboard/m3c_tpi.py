"""Continental M3C (KTM / Husqvarna / GasGas 250 & 300 TPI) offline tuning.

Offline, stdlib-only inspector, verifier, bounded calibration editor, and
TunerPro 1.60 XDF exporter for 256 KiB (``0x40000``) MC9S12XET256 P-Flash
dumps from 2020–2023 KTM / Husqvarna / GasGas 250 and 300 TPI two-strokes.

Four-layer edit gate (every check must pass, otherwise refused unchanged):
  1. Exact 262,144-byte size and exact 14-character ``BIN_CAL_ID`` at
     ``0x68F0..0x68FE`` matching one of the 8 verified calibration IDs.
  2. Stored big-endian program CRC at ``0x0004`` equals the exact family CRC
     (``0x5196`` for ``Sw2020``, ``0xD52F`` for ``Sw2021Plus``).
  3. All Continental M3C ``FFFFFFFF``-prefixed CRC-16/MODBUS descriptors
     re-verify cleanly via :mod:`guzzionboard.ecu_image_checksums`, including
     the program descriptor at ``0x0004``.
  4. Every RPM and load axis of the 5 editable maps is strictly non-decreasing
     with a non-zero span (rejecting erased or misaligned flash).

Only the 5 verified maps (all below ``0xAE62``) may be modified:
  * ``fuel_1`` (``0x8410``), ``fuel_2`` (``0x8578``) — Lambda setpoint, 18×20 ``u8``.
  * ``ignition_1`` (``0x7AA5``), ``ignition_2`` (``0x7CFD``) — Advance, 30×20 ``u8``.
  * ``oil`` (``0xA4C8``) — Oil pump delivery, 6×8 ``u16be`` (cc/h).

Provenance & boundaries
-----------------------
* Map offsets, axis offsets, scaling, calibration IDs, program CRCs, stock-map
  fingerprints, factory file-info values, and two-stroke safety bounds are
  derived clean-room from ``hardlinetek/OpenM3C`` commit
  ``9d175f6565b79bdfdb4e3ec89f118fa3d2ad8be1`` (``crates/m3c-core/src/{lib,maps,checksum}.rs``).
  That repository declares no license and is consulted under this repository's
  standing license policy (see ``docs/EXTERNAL_MOTORCYCLE_RESEARCH.md``).
* Zero firmware blobs, zero J2534/CAN flashing code, and zero ECU security
  keys are imported or read (``0x3FE58..0x3FE5F`` is never accessed).
* No real M3C dump is bundled in this repository; tests use synthetic 256 KiB
  images. Offline only (``flash_ready = False``, ``hardware_tested = False``).
"""
from __future__ import annotations

import hashlib
import math
import struct
from dataclasses import dataclass
from typing import Any
from xml.sax.saxutils import escape as _xml_escape

from . import ecu_image_checksums as _cs

UPSTREAM_SOURCE = (
    "https://github.com/hardlinetek/OpenM3C/"
    "tree/9d175f6565b79bdfdb4e3ec89f118fa3d2ad8be1"
)
UPSTREAM_COMMIT = "9d175f6565b79bdfdb4e3ec89f118fa3d2ad8be1"
UPSTREAM_LICENSE_NOTE = (
    "none declared (consulted under docs/EXTERNAL_MOTORCYCLE_RESEARCH.md standing policy)"
)

FLASH_SIZE = 262_144
EXPECTED_CRC_HEADERS = 4
APP_CRC_OFFSET = 0x0004
APP_CRC_2020 = 0x5196
APP_CRC_2021_PLUS = 0xD52F

BIN_CAL_ID_OFFSET = 0x68F0
BIN_CAL_ID_LEN = 14
BIN_VIN_OFFSET = 0x3A01C
VIN_LEN = 17

# Read-only scalar offsets shared by both Sw2020 and Sw2021Plus (all < 0xAE62).
FAN_OFF_OFFSET = 0xAE19
REV_LIMIT_OFFSETS = (0xAD83, 0xAD87, 0xAD9C, 0xADAE)
COLD_OIL_TEMP_OFFSET = 0xADF1
COLD_OIL_FLOW_OFFSET = 0xADF2
TEMP_OFFSET_C = 40
ENGINE_MINUTES_OFFSETS = (0x3A04E, 0x3A836, 0x3B04E, 0x3B836)
ENGINE_MINUTES_CHECK_BEFORE = 0x14

# Scaling constants.
LAMBDA_PER_RAW = 0.00390625   # 1 / 256
LAMBDA_AT_ZERO = 0.5
IGN_DEG_PER_RAW = 0.46875     # 15 / 32
IGN_DEG_AT_ZERO = -30.0
TPS_DEG_PER_RAW = 0.001953125  # 1 / 512
AIR_MG_PER_RAW = 0.015625     # 1 / 64
OIL_RPM_SCALE = 64.0

# Coarse overlay grid dimensions (Fuel & Ignition: 5 load x 6 RPM; Oil: 6 x 8).
COARSE_LOAD_ROWS = 5
COARSE_RPM_COLS = 6
RPM_NODES = (1500.0, 3000.0, 5000.0, 7000.0, 9000.0, 11000.0)
RPM_LABELS = ("idle", "3k", "5k", "7k", "9k", "11k")
LOAD_LABELS = ("low", "1/4", "1/2", "3/4", "high")

# Two-stroke adjustment limits (from OpenM3C maps.rs).
FUEL_RICH_LIMIT = 30.0
FUEL_LEAN_LIMIT = {"standard": -10.0, "expert": -14.0}
OIL_LESS_LIMIT = {"standard": -10.0, "expert": -28.0}
OIL_MORE_LIMIT = {"standard": 140.0, "expert": 200.0}
IGN_RETARD_LIMIT = -26.0
IGN_ADVANCE_CURVE: dict[str, tuple[tuple[float, float], ...]] = {
    "standard": (
        (5250.0, 10.0),
        (5500.0, 14.0),
        (7000.0, 14.0),
        (7500.0, 10.0),
        (8500.0, 10.0),
        (9000.0, 7.0),
        (9250.0, 3.0),
    ),
    "expert": (
        (5000.0, 15.0),
        (5250.0, 18.0),
        (6000.0, 21.0),
        (7000.0, 21.0),
        (7500.0, 20.0),
        (8000.0, 14.0),
        (8500.0, 12.0),
        (9000.0, 7.0),
        (9250.0, 3.0),
    ),
}
SPIKE_THRESHOLD = {"fuel": 5.0, "oil": 5.0, "ignition": 4.0}


@dataclass(frozen=True)
class SoftwareFamily:
    key: str
    label: str
    app_crc: int


SW_2020 = SoftwareFamily(key="Sw2020", label="2020 TPI software", app_crc=APP_CRC_2020)
SW_2021_PLUS = SoftwareFamily(
    key="Sw2021Plus", label="2021+ TPI software", app_crc=APP_CRC_2021_PLUS
)

VERIFIED_SOFTWARE: dict[str, SoftwareFamily] = {
    "KM557EU2125101": SW_2021_PLUS,
    "KM557EU2125102": SW_2021_PLUS,
    "KM557EU2125103": SW_2021_PLUS,
    "KM557EU2125104": SW_2021_PLUS,
    "KM555EU2125101": SW_2021_PLUS,
    "KM555EU2125103": SW_2021_PLUS,
    "KM557EU2025001": SW_2020,
    "KM557EU2025002": SW_2020,
}

STOCK_MAP_FINGERPRINTS: dict[str, int] = {
    "KM557EU2025001": 0x98F010E5,
    "KM557EU2025002": 0x98F010E5,
    "KM557EU2125101": 0x98F010E5,
    "KM557EU2125102": 0x98F010E5,
    "KM557EU2125103": 0x98F0F83F,
    "KM557EU2125104": 0x98F0F83F,
    "KM555EU2125101": 0xB3DEEC28,
    "KM555EU2125103": 0xB3DE6A8B,
}

# (fan_off_c, fan_on_c, fan_after_c, rev_limit_rpm, cold_oil_below_c)
FACTORY_INFO: dict[str, tuple[int, int, int, int, int | None]] = {
    "KM557EU2025001": (85, 90, 90, 11000, None),
    "KM557EU2025002": (85, 90, 90, 11000, None),
    "KM557EU2125101": (85, 90, 90, 11000, None),
    "KM557EU2125102": (85, 90, 90, 11000, 10),
    "KM557EU2125103": (85, 90, 90, 11000, 10),
    "KM557EU2125104": (85, 90, 90, 10500, 10),
    "KM555EU2125101": (85, 90, 90, 11000, None),
    "KM555EU2125103": (85, 90, 90, 11000, 10),
}


@dataclass(frozen=True)
class AxisSpec:
    offset: int
    count: int
    elem_bytes: int
    scale: float
    unit: str


@dataclass(frozen=True)
class MapSpec:
    name: str
    title: str
    channel: str  # "fuel" | "ignition" | "oil"
    offset: int
    rows: int
    cols: int
    elem_bytes: int
    rpm_is_rows: bool
    rpm_axis: AxisSpec
    load_axis: AxisSpec
    unit: str
    delta_unit: str
    note: str

    @property
    def byte_size(self) -> int:
        return self.rows * self.cols * self.elem_bytes

    @property
    def raw_max(self) -> int:
        return 255 if self.elem_bytes == 1 else 65535

    @property
    def load_count(self) -> int:
        return self.cols if self.rpm_is_rows else self.rows

    @property
    def rpm_count(self) -> int:
        return self.rows if self.rpm_is_rows else self.cols


AXIS_RPM_MAIN = AxisSpec(0x6D85, 30, 2, 1.0, "RPM")
AXIS_RPM_LAMBDA = AxisSpec(0x6E25, 18, 2, 1.0, "RPM")
AXIS_TPS = AxisSpec(0x6F39, 20, 2, TPS_DEG_PER_RAW, "deg")
AXIS_AIR_IGN = AxisSpec(0x6CED, 20, 2, AIR_MG_PER_RAW, "mg/cyc")
AXIS_RPM_OIL = AxisSpec(0x6B19, 8, 1, OIL_RPM_SCALE, "RPM")
AXIS_AIR_OIL = AxisSpec(0x6AD5, 6, 2, AIR_MG_PER_RAW, "mg/cyc")

# Separate per-software tuples even though all 5 verified maps lie below
# 0xAE62 (the 2020 vs 2021+ 1-byte shift begins at 0xAE62).
def _make_standard_maps() -> tuple[MapSpec, ...]:
    return (
        MapSpec(
            name="fuel_1",
            title="Fuel Map 1 (Lambda Setpoint)",
            channel="fuel",
            offset=0x8410,
            rows=18,
            cols=20,
            elem_bytes=1,
            rpm_is_rows=True,
            rpm_axis=AXIS_RPM_LAMBDA,
            load_axis=AXIS_TPS,
            unit="lambda",
            delta_unit="%",
            note="lambda = raw / 256 + 0.5; +X% fuel divides lambda by (1 + X/100).",
        ),
        MapSpec(
            name="fuel_2",
            title="Fuel Map 2 (Lambda Setpoint)",
            channel="fuel",
            offset=0x8578,
            rows=18,
            cols=20,
            elem_bytes=1,
            rpm_is_rows=True,
            rpm_axis=AXIS_RPM_LAMBDA,
            load_axis=AXIS_TPS,
            unit="lambda",
            delta_unit="%",
            note="Map-switch position 2 lambda target; airflow maps are left untouched.",
        ),
        MapSpec(
            name="ignition_1",
            title="Ignition Map 1",
            channel="ignition",
            offset=0x7AA5,
            rows=30,
            cols=20,
            elem_bytes=1,
            rpm_is_rows=True,
            rpm_axis=AXIS_RPM_MAIN,
            load_axis=AXIS_AIR_IGN,
            unit="deg",
            delta_unit="deg",
            note="degrees = raw * 0.46875 - 30 (steps of 0.46875 deg).",
        ),
        MapSpec(
            name="ignition_2",
            title="Ignition Map 2",
            channel="ignition",
            offset=0x7CFD,
            rows=30,
            cols=20,
            elem_bytes=1,
            rpm_is_rows=True,
            rpm_axis=AXIS_RPM_MAIN,
            load_axis=AXIS_AIR_IGN,
            unit="deg",
            delta_unit="deg",
            note="Map-switch position 2 ignition advance; steps of 0.46875 deg.",
        ),
        MapSpec(
            name="oil",
            title="Oil Pump Map",
            channel="oil",
            offset=0xA4C8,
            rows=6,
            cols=8,
            elem_bytes=2,
            rpm_is_rows=False,
            rpm_axis=AXIS_RPM_OIL,
            load_axis=AXIS_AIR_OIL,
            unit="cc/h",
            delta_unit="%",
            note="Unsigned u16be oil delivery in cc/h; 6 load rows x 8 RPM cols.",
        ),
    )


MAPS_BY_SOFTWARE: dict[str, dict[str, MapSpec]] = {
    SW_2020.key: {m.name: m for m in _make_standard_maps()},
    SW_2021_PLUS.key: {m.name: m for m in _make_standard_maps()},
}
MAP_ORDER = ("fuel_1", "fuel_2", "ignition_1", "ignition_2", "oil")

NOT_CLAIMED: dict[str, str] = {
    "ECU physical flashing / J2534": (
        "Offline only. No J2534 or CAN transport is opened, and no physical M3C "
        "ECU has been flashed or tested (gob_hardware_tested=false)."
    ),
    "seed-key / static security key": (
        "The static per-ECU seed/key at 0x3FE58..0x3FE5F is never read, exported, "
        "or computed, and no MC9S12XE RAM loader blob is bundled."
    ),
    "no bundled real binary": (
        "No real 256 KiB M3C dump is bundled in this repository; tests exercise "
        "synthetic 256 KiB images matching the verified geometry and CRCs."
    ),
    "other calibration IDs / 150 TPI / 2018-2019 / Ducati M3C": (
        "Only the 8 exact 2020-2023 250/300 TPI calibration IDs in "
        "VERIFIED_SOFTWARE are accepted; all other M3C dumps are refused."
    ),
    "inferred scalars & shifted 0xAE62+ region": (
        "Scalars above 0xAE62 (which shift by 1 byte between 2020 and 2021+), "
        "airflow maps (0x8A76, 0x9000), retard map (0x9DD8), cycle-skip maps, "
        "and boot pages (0x38000..0x40000) are not edited and stay untouched."
    ),
    "upstream license": UPSTREAM_LICENSE_NOTE,
}


# --- low-level helpers --------------------------------------------------


def _round_half_away(x: float) -> int:
    return int(math.floor(x + 0.5)) if x >= 0.0 else -int(math.floor(-x + 0.5))


def _crc16_modbus_init(data: bytes | bytearray | memoryview, init: int) -> int:
    crc = init & 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = ((crc >> 1) ^ 0xA001) if (crc & 1) else (crc >> 1)
    return crc


def image_fingerprint(data: bytes) -> int:
    """OpenM3C 32-bit split CRC-16/MODBUS fingerprint (init 0xFFFF / 0x1D0F)."""
    if not data:
        return 0
    mid = len(data) // 2
    a = _crc16_modbus_init(data[:mid], 0xFFFF)
    b = _crc16_modbus_init(data[mid:], 0x1D0F)
    return (a << 16) | b


def _read_elem(buf: bytes | bytearray, off: int, elem_bytes: int) -> int:
    return buf[off] if elem_bytes == 1 else (buf[off] << 8) | buf[off + 1]


def _read_axis_raw(buf: bytes | bytearray, axis: AxisSpec) -> list[int] | None:
    if axis.count < 2 or axis.offset + axis.count * axis.elem_bytes > len(buf):
        return None
    vals = [_read_elem(buf, axis.offset + i * axis.elem_bytes, axis.elem_bytes)
            for i in range(axis.count)]
    for prev, cur in zip(vals, vals[1:]):
        if cur < prev:
            return None
    return vals if vals[-1] > vals[0] else None


def extract_cal_id(raw: bytes) -> str:
    if len(raw) < BIN_CAL_ID_OFFSET + BIN_CAL_ID_LEN:
        return ""
    chunk = raw[BIN_CAL_ID_OFFSET : BIN_CAL_ID_OFFSET + BIN_CAL_ID_LEN]
    return chunk.decode("ascii") if all(0x21 <= b <= 0x7E for b in chunk) else ""


def extract_vin(raw: bytes) -> str | None:
    if len(raw) < BIN_VIN_OFFSET + VIN_LEN:
        return None
    chunk = raw[BIN_VIN_OFFSET : BIN_VIN_OFFSET + VIN_LEN]
    return chunk.decode("ascii") if all(0x21 <= b <= 0x7E for b in chunk) else None


def extract_engine_minutes(raw: bytes) -> int | None:
    if len(raw) < FLASH_SIZE:
        return None
    best: int | None = None
    for off in ENGINE_MINUTES_OFFSETS:
        minutes = struct.unpack_from(">H", raw, off)[0]
        check = struct.unpack_from(">H", raw, off - ENGINE_MINUTES_CHECK_BEFORE)[0]
        if minutes != 0xFFFF and minutes + check == 0xFFFF:
            best = minutes if best is None else max(best, minutes)
    return best


def read_file_info(raw: bytes, cal_id: str) -> dict[str, Any] | None:
    if cal_id not in VERIFIED_SOFTWARE or len(raw) < FLASH_SIZE:
        return None
    fan_off = raw[FAN_OFF_OFFSET] - TEMP_OFFSET_C
    fan_on = raw[FAN_OFF_OFFSET + 1] - TEMP_OFFSET_C
    fan_after = raw[FAN_OFF_OFFSET + 2] - TEMP_OFFSET_C
    rev_limit = min(struct.unpack_from(">H", raw, o)[0] for o in REV_LIMIT_OFFSETS)
    cold_temp_raw = raw[COLD_OIL_TEMP_OFFSET]
    cold_flow_raw = struct.unpack_from(">H", raw, COLD_OIL_FLOW_OFFSET)[0]
    cold_on = cold_temp_raw != 0 and cold_flow_raw != 0
    cold_below = (cold_temp_raw - TEMP_OFFSET_C) if cold_on else None
    cold_cc_h = (cold_flow_raw // 256) if cold_on else 0

    f_off, f_on, f_aft, f_rev, f_cold = FACTORY_INFO[cal_id]
    return {
        "fan_off_c": fan_off,
        "fan_on_c": fan_on,
        "fan_after_c": fan_after,
        "rev_limit_rpm": rev_limit,
        "cold_oil_below_c": cold_below,
        "cold_oil_cc_h": cold_cc_h,
        "engine_minutes": extract_engine_minutes(raw),
        "factory_expected": {
            "fan_off_c": f_off,
            "fan_on_c": f_on,
            "fan_after_c": f_aft,
            "rev_limit_rpm": f_rev,
            "cold_oil_below_c": f_cold,
            "cold_oil_cc_h": 255 if f_cold is not None else 0,
        },
        "matches_factory_scalars": (
            fan_off == f_off
            and fan_on == f_on
            and fan_after == f_aft
            and rev_limit == f_rev
            and cold_below == f_cold
        ),
    }


def maps_fingerprint(raw: bytes, sw: SoftwareFamily) -> int:
    specs = MAPS_BY_SOFTWARE[sw.key]
    blob = b"".join(raw[specs[n].offset : specs[n].offset + specs[n].byte_size] for n in MAP_ORDER)
    return image_fingerprint(blob)


# --- two-stroke safety limits & conversion math -------------------------


def min_adjustment(channel: str, limit_range: str = "standard") -> float:
    if limit_range not in ("standard", "expert"):
        raise ValueError(f"limit_range must be 'standard' or 'expert' (got {limit_range!r})")
    if channel == "fuel":
        return FUEL_LEAN_LIMIT[limit_range]
    if channel == "oil":
        return OIL_LESS_LIMIT[limit_range]
    return IGN_RETARD_LIMIT


def max_adjustment(channel: str, rpm: float, limit_range: str = "standard") -> float:
    if limit_range not in ("standard", "expert"):
        raise ValueError(f"limit_range must be 'standard' or 'expert' (got {limit_range!r})")
    if channel == "fuel":
        return FUEL_RICH_LIMIT
    if channel == "oil":
        return OIL_MORE_LIMIT[limit_range]
    curve = IGN_ADVANCE_CURVE[limit_range]
    if rpm <= curve[0][0]:
        return curve[0][1]
    for (r0, a0), (r1, a1) in zip(curve, curve[1:]):
        if rpm <= r1:
            return a0 + (a1 - a0) * (rpm - r0) / (r1 - r0)
    return curve[-1][1]


def raw_to_display(spec: MapSpec, raw_val: int) -> float:
    if spec.channel == "fuel":
        return round(raw_val * LAMBDA_PER_RAW + LAMBDA_AT_ZERO, 4)
    if spec.channel == "ignition":
        return round(raw_val * IGN_DEG_PER_RAW + IGN_DEG_AT_ZERO, 3)
    return float(raw_val)


def _apply_delta_raw(spec: MapSpec, raw_val: int, delta: float) -> tuple[int, bool]:
    if spec.channel == "oil":
        wanted = _round_half_away(raw_val * (1.0 + delta / 100.0))
    elif spec.channel == "ignition":
        wanted = raw_val + _round_half_away(delta / IGN_DEG_PER_RAW)
    else:
        lam = raw_val * LAMBDA_PER_RAW + LAMBDA_AT_ZERO
        target = lam / (1.0 + delta / 100.0)
        wanted = _round_half_away((target - LAMBDA_AT_ZERO) / LAMBDA_PER_RAW)
    clamped = max(0, min(spec.raw_max, wanted))
    return clamped, clamped != wanted


def _raw_change_to_delta(spec: MapSpec, old_raw: int, new_raw: int) -> float | None:
    if spec.channel == "ignition":
        return (new_raw - old_raw) * IGN_DEG_PER_RAW
    if spec.channel == "fuel":
        before = old_raw * LAMBDA_PER_RAW + LAMBDA_AT_ZERO
        after = new_raw * LAMBDA_PER_RAW + LAMBDA_AT_ZERO
        return (before / after - 1.0) * 100.0
    if old_raw == 0:
        return 0.0 if new_raw == 0 else None
    return (new_raw - old_raw) * 100.0 / old_raw


def _rpm_to_grid_norm(rpm: float) -> float:
    last = COARSE_RPM_COLS - 1
    if rpm <= RPM_NODES[0]:
        return 0.0
    if rpm >= RPM_NODES[last]:
        return 1.0
    for i in range(last):
        if rpm <= RPM_NODES[i + 1]:
            t = (rpm - RPM_NODES[i]) / (RPM_NODES[i + 1] - RPM_NODES[i])
            return (i + t) / last
    return 1.0


def _coarse_row_loads(axis: list[float], rows: int) -> list[float]:
    lo, hi = axis[0], axis[-1]
    picked: list[int] = []
    ok = True
    for i in range(rows):
        target = lo + (hi - lo) * i / (rows - 1)
        best = min(range(len(axis)), key=lambda k: abs(axis[k] - target))
        if picked and axis[best] <= axis[picked[-1]]:
            ok = False
            break
        picked.append(best)
    if ok:
        return [axis[i] for i in picked]
    return [lo + (hi - lo) * i / (rows - 1) for i in range(rows)]


def _load_position_norm(row_loads: list[float], load: float) -> float:
    last = len(row_loads) - 1
    if load <= row_loads[0]:
        return 0.0
    for k in range(last):
        if load <= row_loads[k + 1]:
            t = (load - row_loads[k]) / (row_loads[k + 1] - row_loads[k])
            return (k + t) / last
    return 1.0


def _sample_bilinear(grid: list[list[float]], rpm_n: float, load_n: float) -> float:
    rows = len(grid)
    cols = len(grid[0])
    fx = max(0.0, min(1.0, rpm_n)) * (cols - 1)
    fy = max(0.0, min(1.0, load_n)) * (rows - 1)
    x0, y0 = int(fx), int(fy)
    x1, y1 = min(x0 + 1, cols - 1), min(y0 + 1, rows - 1)
    tx, ty = fx - x0, fy - y0
    top = grid[y0][x0] + (grid[y0][x1] - grid[y0][x0]) * tx
    bot = grid[y1][x0] + (grid[y1][x1] - grid[y1][x0]) * tx
    return top + (bot - top) * ty


def _find_spikes(channel: str, grid: list[list[float]]) -> list[list[int]]:
    limit = SPIKE_THRESHOLD[channel]
    rows, cols = len(grid), len(grid[0])
    flagged: set[tuple[int, int]] = set()
    for l_idx in range(rows):
        for r_idx in range(cols):
            val = grid[l_idx][r_idx]
            if r_idx + 1 < cols and abs(val - grid[l_idx][r_idx + 1]) > limit:
                flagged.add((l_idx, r_idx))
                flagged.add((l_idx, r_idx + 1))
            if l_idx + 1 < rows and abs(val - grid[l_idx + 1][r_idx]) > limit:
                flagged.add((l_idx, r_idx))
                flagged.add((l_idx + 1, r_idx))
    return [[l_idx, r_idx] for l_idx, r_idx in sorted(flagged)]


# --- verification & inspection ------------------------------------------


@dataclass(frozen=True)
class VerifyReport:
    ok: bool
    editable: bool
    blocked_reason: str
    size: int
    sha256: str
    cal_id: str
    software: SoftwareFamily | None
    stored_app_crc: int | None
    expected_app_crc: int | None
    app_crc_descriptor_ok: bool
    checksum_records: tuple[dict[str, Any], ...]
    all_checksums_ok: bool
    warnings: tuple[str, ...]
    axes_ok: bool | None
    hardware_tested: bool = False

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "editable": self.editable,
            "blocked_reason": self.blocked_reason,
            "size": self.size,
            "expected_size": FLASH_SIZE,
            "sha256": self.sha256,
            "cal_id": self.cal_id,
            "software": self.software.key if self.software else None,
            "software_label": self.software.label if self.software else None,
            "stored_app_crc": (
                f"0x{self.stored_app_crc:04X}" if self.stored_app_crc is not None else None
            ),
            "expected_app_crc": (
                f"0x{self.expected_app_crc:04X}" if self.expected_app_crc is not None else None
            ),
            "app_crc_descriptor_ok": self.app_crc_descriptor_ok,
            "checksum_family": "continental_m3c",
            "checksum_count": len(self.checksum_records),
            "expected_checksum_count": EXPECTED_CRC_HEADERS,
            "all_checksums_ok": self.all_checksums_ok,
            "checksum_records": list(self.checksum_records),
            "warnings": list(self.warnings),
            "axes_ok": self.axes_ok,
            "flash_ready": False,
            "hardware_tested": self.hardware_tested,
        }


def verify_image(raw: bytes) -> VerifyReport:
    """Run the 4-layer Continental M3C TPI verification gate."""
    data = bytes(raw)
    sha = hashlib.sha256(data).hexdigest()
    size = len(data)
    if size != FLASH_SIZE:
        return VerifyReport(
            ok=False,
            editable=False,
            blocked_reason=f"expected exact 262,144-byte M3C image (got {size} bytes)",
            size=size,
            sha256=sha,
            cal_id="",
            software=None,
            stored_app_crc=None,
            expected_app_crc=None,
            app_crc_descriptor_ok=False,
            checksum_records=(),
            all_checksums_ok=False,
            warnings=(),
            axes_ok=None,
        )

    cal_id = extract_cal_id(data)
    sw = VERIFIED_SOFTWARE.get(cal_id)
    stored_app = struct.unpack_from(">H", data, APP_CRC_OFFSET)[0]
    recs = list(_cs.verify_continental_m3c(data))
    all_cs_ok = bool(recs) and all(bool(r.get("ok")) for r in recs)
    app_rec = next((r for r in recs if r.get("checksum_offset") == APP_CRC_OFFSET), None)
    app_desc_ok = bool(
        app_rec is not None
        and app_rec.get("ok") is True
        and app_rec.get("computed") == stored_app
    )

    warnings: list[str] = []
    if recs and len(recs) != EXPECTED_CRC_HEADERS:
        warnings.append(
            f"found {len(recs)} CRC-16 descriptor(s); stock M3C TPI images normally carry "
            f"{EXPECTED_CRC_HEADERS}"
        )

    axes_ok: bool | None = None
    reason = ""
    if sw is None:
        label = cal_id or "(none)"
        reason = f"calibration ID {label!r} is not in the 8 verified M3C TPI IDs"
    elif stored_app != sw.app_crc:
        reason = (
            f"calibration ID {cal_id} expects {sw.label} program CRC 0x{sw.app_crc:04X}, "
            f"found 0x{stored_app:04X}"
        )
    elif not app_desc_ok:
        reason = (
            f"program CRC descriptor at 0x0004 is missing or fails verification for {sw.label}"
        )
    else:
        bad_map = None
        for name in MAP_ORDER:
            spec = MAPS_BY_SOFTWARE[sw.key][name]
            if _read_axis_raw(data, spec.rpm_axis) is None or _read_axis_raw(
                data, spec.load_axis
            ) is None:
                bad_map = name
                break
        axes_ok = bad_map is None
        if bad_map is not None:
            reason = f"axes for {bad_map!r} are missing or not monotonically rising"
        elif not all_cs_ok:
            reason = "one or more CRC-16/MODBUS descriptors fail verification"

    ok = reason == ""
    return VerifyReport(
        ok=ok,
        editable=ok,
        blocked_reason=reason,
        size=size,
        sha256=sha,
        cal_id=cal_id,
        software=sw,
        stored_app_crc=stored_app,
        expected_app_crc=sw.app_crc if sw else None,
        app_crc_descriptor_ok=app_desc_ok,
        checksum_records=tuple(recs),
        all_checksums_ok=all_cs_ok,
        warnings=tuple(warnings),
        axes_ok=axes_ok,
    )


def inspect_image(
    raw: bytes, path: str = "<bytes>", *, map_name: str | None = None
) -> dict[str, Any]:
    """Inspect a 256 KiB Continental M3C TPI image without modifying anything."""
    data = bytes(raw)
    rep = verify_image(data)
    if map_name is not None and map_name not in MAP_ORDER:
        raise ValueError(f"unknown map {map_name!r}; expected one of {', '.join(MAP_ORDER)}")

    maps_out: dict[str, Any] = {}
    fp: str | None = None
    stock_match: bool | None = None
    if rep.software is not None and rep.axes_ok is not False and len(data) == FLASH_SIZE:
        fp_int = maps_fingerprint(data, rep.software)
        fp = f"0x{fp_int:08X}"
        stock_expected = STOCK_MAP_FINGERPRINTS.get(rep.cal_id)
        stock_match = (fp_int == stock_expected) if stock_expected is not None else None
        for name in MAP_ORDER:
            spec = MAPS_BY_SOFTWARE[rep.software.key][name]
            rpm_raw = _read_axis_raw(data, spec.rpm_axis)
            load_raw = _read_axis_raw(data, spec.load_axis)
            if rpm_raw is None or load_raw is None:
                continue
            raw_grid = [
                [
                    _read_elem(data, spec.offset + (r * spec.cols + c) * spec.elem_bytes,
                               spec.elem_bytes)
                    for c in range(spec.cols)
                ]
                for r in range(spec.rows)
            ]
            flat = [v for row in raw_grid for v in row]
            entry: dict[str, Any] = {
                "name": spec.name,
                "title": spec.title,
                "channel": spec.channel,
                "offset": f"0x{spec.offset:05X}",
                "rows": spec.rows,
                "cols": spec.cols,
                "elem_bytes": spec.elem_bytes,
                "rpm_is_rows": spec.rpm_is_rows,
                "unit": spec.unit,
                "delta_unit": spec.delta_unit,
                "raw_range": [min(flat), max(flat)],
                "display_range": [raw_to_display(spec, min(flat)), raw_to_display(spec, max(flat))],
                "rpm_axis": [round(v * spec.rpm_axis.scale, 2) for v in rpm_raw],
                "load_axis": [round(v * spec.load_axis.scale, 3) for v in load_raw],
                "editable": rep.editable,
                "note": spec.note,
            }
            if map_name == name:
                entry["raw_grid"] = raw_grid
                entry["display_grid"] = [
                    [raw_to_display(spec, v) for v in row] for row in raw_grid
                ]
            maps_out[name] = entry

    return {
        "writes_file": False,
        "path": path,
        "size": rep.size,
        "sha256": rep.sha256,
        "vin": extract_vin(data),
        "cal_id": rep.cal_id,
        "software": rep.software.key if rep.software else None,
        "maps_fingerprint": fp,
        "stock_maps_match": stock_match,
        "file_info": read_file_info(data, rep.cal_id),
        "verification": rep.as_dict(),
        "maps": maps_out,
        "limits": {
            "fuel_pct": {"standard": [FUEL_LEAN_LIMIT["standard"], FUEL_RICH_LIMIT],
                         "expert": [FUEL_LEAN_LIMIT["expert"], FUEL_RICH_LIMIT]},
            "oil_pct": {"standard": [OIL_LESS_LIMIT["standard"], OIL_MORE_LIMIT["standard"]],
                        "expert": [OIL_LESS_LIMIT["expert"], OIL_MORE_LIMIT["expert"]]},
            "ignition_deg_retard": IGN_RETARD_LIMIT,
            "ignition_deg_advance_standard": [list(p) for p in IGN_ADVANCE_CURVE["standard"]],
            "ignition_deg_advance_expert": [list(p) for p in IGN_ADVANCE_CURVE["expert"]],
        },
        "flash_ready": False,
        "hardware_tested": False,
        "upstream_source": UPSTREAM_SOURCE,
        "upstream_license_note": UPSTREAM_LICENSE_NOTE,
        "not_claimed": dict(NOT_CLAIMED),
    }


# --- offline editing ----------------------------------------------------


def _require_finite_num(value: Any, label: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number (got {type(value).__name__})")
    fval = float(value)
    if not math.isfinite(fval):
        raise ValueError(f"{label} must be finite")
    return fval


def _require_strict_int(value: Any, label: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{label} must be an integer (got {type(value).__name__})")
    return value


def _validate_matrix(grid: Any, exp_rows: int, exp_cols: int, label: str) -> list[list[float]]:
    if not isinstance(grid, list) or len(grid) != exp_rows:
        raise ValueError(f"{label} must be a {exp_rows}x{exp_cols} list of numbers")
    out: list[list[float]] = []
    for r, row in enumerate(grid):
        if not isinstance(row, list) or len(row) != exp_cols:
            raise ValueError(f"{label}[{r}] must contain {exp_cols} numbers")
        out.append([_require_finite_num(v, f"{label}[{r}][{c}]") for c, v in enumerate(row)])
    return out


@dataclass(frozen=True)
class BuildResult:
    source_sha256: str
    output_sha256: str
    output_bytes: bytes
    cal_id: str
    software: str
    limit_range: str
    changed_cells: int
    limited_cells: int
    map_summaries: tuple[dict[str, Any], ...]
    spike_warnings: dict[str, list[list[int]]]
    checksum_changes: tuple[dict[str, Any], ...]
    byte_identical_to_source: bool
    stock_maps_match_before: bool | None
    flash_ready: bool = False
    hardware_tested: bool = False

    def metadata_dict(self) -> dict[str, Any]:
        return {
            "source_sha256": self.source_sha256,
            "output_sha256": self.output_sha256,
            "output_size": len(self.output_bytes),
            "cal_id": self.cal_id,
            "software": self.software,
            "limit_range": self.limit_range,
            "changed_cells": self.changed_cells,
            "limited_cells": self.limited_cells,
            "map_summaries": list(self.map_summaries),
            "spike_warnings": self.spike_warnings,
            "checksum_changes": list(self.checksum_changes),
            "byte_identical_to_source": self.byte_identical_to_source,
            "stock_maps_match_before": self.stock_maps_match_before,
            "flash_ready": self.flash_ready,
            "hardware_tested": self.hardware_tested,
            "upstream_source": UPSTREAM_SOURCE,
            "upstream_license_note": UPSTREAM_LICENSE_NOTE,
        }


def apply_edits(
    raw: bytes,
    edits: list[dict[str, Any]],
    *,
    expected_source_sha256: str | None = None,
    limit_range: str = "standard",
) -> BuildResult:
    """Apply bounded ``overlay``, ``detailed``, or ``cell`` edits and repair CRCs."""
    data = bytes(raw)
    src_sha = hashlib.sha256(data).hexdigest()
    if expected_source_sha256 is not None and str(expected_source_sha256).strip() != src_sha:
        raise ValueError(
            f"source SHA-256 mismatch: expected {expected_source_sha256}, got {src_sha}"
        )
    if limit_range not in ("standard", "expert"):
        raise ValueError("limit_range must be 'standard' or 'expert'")
    if not isinstance(edits, list):
        raise ValueError("edits must be a list of edit objects")

    rep = verify_image(data)
    if not rep.editable or rep.software is None:
        raise ValueError(f"edit refused: {rep.blocked_reason}")
    sw = rep.software
    specs = MAPS_BY_SOFTWARE[sw.key]
    stock_before = maps_fingerprint(data, sw) == STOCK_MAP_FINGERPRINTS.get(rep.cal_id)

    checksum_bytes: set[int] = set()
    for rec in rep.checksum_records:
        off = int(rec["checksum_offset"])
        checksum_bytes.update((off, off + 1))

    out = bytearray(data)
    allowed_map_bytes: set[int] = set()
    seen_grid_maps: set[str] = set()
    seen_cell_maps: set[str] = set()
    seen_cells: set[tuple[str, int, int]] = set()
    total_changed = 0
    total_limited = 0
    summaries: dict[str, dict[str, Any]] = {}
    spikes: dict[str, list[list[int]]] = {}

    def _record_cell_write(spec: MapSpec, r: int, c: int, new_raw: int, was_limited: bool) -> None:
        nonlocal total_changed, total_limited
        off = spec.offset + (r * spec.cols + c) * spec.elem_bytes
        old_raw = _read_elem(out, off, spec.elem_bytes)
        for b_off in range(off, off + spec.elem_bytes):
            if b_off in checksum_bytes:
                raise ValueError(f"edit on {spec.name} overlaps checksum byte at 0x{b_off:X}")
        if new_raw == old_raw:
            return
        if spec.elem_bytes == 1:
            out[off] = new_raw
        else:
            struct.pack_into(">H", out, off, new_raw)
        allowed_map_bytes.update(range(off, off + spec.elem_bytes))
        total_changed += 1
        if was_limited:
            total_limited += 1
        s = summaries.setdefault(
            spec.name, {"map": spec.name, "changed_cells": 0, "limited_cells": 0}
        )
        s["changed_cells"] += 1
        if was_limited:
            s["limited_cells"] += 1

    for idx, item in enumerate(edits):
        if not isinstance(item, dict):
            raise ValueError(f"edits[{idx}] must be an object")
        kind = item.get("kind")
        if kind in ("overlay", "detailed"):
            if set(item.keys()) != {"kind", "map", "grid"}:
                raise ValueError(f"edits[{idx}] {kind} edit must have exact keys kind, map, grid")
            name = item["map"]
            if not isinstance(name, str) or name not in specs:
                raise ValueError(f"edits[{idx}] unknown map {name!r}")
            if name in seen_grid_maps or name in seen_cell_maps:
                raise ValueError(f"edits[{idx}] duplicate edit targeting {name!r}")
            seen_grid_maps.add(name)
            spec = specs[name]
            rpm_raw = _read_axis_raw(data, spec.rpm_axis)
            load_raw = _read_axis_raw(data, spec.load_axis)
            assert rpm_raw is not None and load_raw is not None
            rpm_vals = [v * spec.rpm_axis.scale for v in rpm_raw]
            load_vals = [float(v) for v in load_raw]

            if kind == "overlay" and spec.channel != "oil":
                exp_r, exp_c = COARSE_LOAD_ROWS, COARSE_RPM_COLS
            else:
                exp_r, exp_c = spec.load_count, spec.rpm_count
            grid = _validate_matrix(item["grid"], exp_r, exp_c, f"edits[{idx}].grid")

            # Enforce limits explicitly (reject out-of-range rather than silently clamping).
            lo = min_adjustment(spec.channel, limit_range)
            col_rpms = (
                list(RPM_NODES)
                if (kind == "overlay" and spec.channel != "oil")
                else rpm_vals
            )
            for l_i in range(exp_r):
                for r_i in range(exp_c):
                    val = grid[l_i][r_i]
                    hi = max_adjustment(spec.channel, col_rpms[r_i], limit_range)
                    if val < lo - 1e-6 or val > hi + 1e-6:
                        raise ValueError(
                            f"edits[{idx}] {name}[{l_i}][{r_i}]={val} outside {limit_range} "
                            f"range [{lo}, {hi:.2f}] {spec.delta_unit}"
                        )
            if kind == "detailed" or spec.channel == "oil":
                found_spikes = _find_spikes(spec.channel, grid)
                if found_spikes:
                    spikes[name] = found_spikes

            row_loads = _coarse_row_loads(load_vals, COARSE_LOAD_ROWS)
            for r in range(spec.rows):
                for c in range(spec.cols):
                    rpm_i, load_i = (r, c) if spec.rpm_is_rows else (c, r)
                    if kind == "detailed" or spec.channel == "oil":
                        delta = grid[load_i][rpm_i]
                    else:
                        delta = _sample_bilinear(
                            grid,
                            _rpm_to_grid_norm(rpm_vals[rpm_i]),
                            _load_position_norm(row_loads, load_vals[load_i]),
                        )
                    hi_cell = max_adjustment(spec.channel, rpm_vals[rpm_i], limit_range)
                    delta = max(lo, min(hi_cell, delta))
                    if delta == 0.0:
                        continue
                    old_raw = _read_elem(data, spec.offset + (r * spec.cols + c) * spec.elem_bytes,
                                         spec.elem_bytes)
                    new_raw, limited = _apply_delta_raw(spec, old_raw, delta)
                    _record_cell_write(spec, r, c, new_raw, limited)

        elif kind == "cell":
            if set(item.keys()) != {"kind", "map", "row", "col", "raw"}:
                raise ValueError(
                    f"edits[{idx}] cell edit must have exact keys kind, map, row, col, raw"
                )
            name = item["map"]
            if not isinstance(name, str) or name not in specs:
                raise ValueError(f"edits[{idx}] unknown map {name!r}")
            if name in seen_grid_maps:
                raise ValueError(f"edits[{idx}] cannot mix cell and grid edits on {name!r}")
            seen_cell_maps.add(name)
            spec = specs[name]
            r = _require_strict_int(item["row"], f"edits[{idx}].row")
            c = _require_strict_int(item["col"], f"edits[{idx}].col")
            new_raw = _require_strict_int(item["raw"], f"edits[{idx}].raw")
            if not (0 <= r < spec.rows and 0 <= c < spec.cols):
                raise ValueError(f"edits[{idx}] coordinate ({r}, {c}) out of range for {name}")
            if not (0 <= new_raw <= spec.raw_max):
                raise ValueError(
                    f"edits[{idx}] raw value {new_raw} out of range [0, {spec.raw_max}]"
                )
            if (name, r, c) in seen_cells:
                raise ValueError(f"edits[{idx}] duplicate cell {name}[{r}][{c}]")
            seen_cells.add((name, r, c))

            old_raw = _read_elem(data, spec.offset + (r * spec.cols + c) * spec.elem_bytes,
                                 spec.elem_bytes)
            rpm_raw = _read_axis_raw(data, spec.rpm_axis)
            assert rpm_raw is not None
            rpm_val = rpm_raw[r if spec.rpm_is_rows else c] * spec.rpm_axis.scale
            delta_opt = _raw_change_to_delta(spec, old_raw, new_raw)
            if delta_opt is None:
                raise ValueError(
                    f"edits[{idx}] cannot compute percent oil delta from raw 0 at {name}[{r}][{c}]"
                )
            lo = min_adjustment(spec.channel, limit_range)
            hi = max_adjustment(spec.channel, rpm_val, limit_range)
            if delta_opt < lo - 1e-6 or delta_opt > hi + 1e-6:
                raise ValueError(
                    f"edits[{idx}] raw change {old_raw}->{new_raw} ({delta_opt:+.2f} "
                    f"{spec.delta_unit}) exceeds {limit_range} range [{lo}, {hi:.2f}]"
                )
            _record_cell_write(spec, r, c, new_raw, False)
        else:
            raise ValueError(
                f"edits[{idx}] unsupported edit kind {kind!r}; expected overlay, detailed, or cell"
            )

    if total_changed == 0:
        return BuildResult(
            source_sha256=src_sha,
            output_sha256=src_sha,
            output_bytes=data,
            cal_id=rep.cal_id,
            software=sw.key,
            limit_range=limit_range,
            changed_cells=0,
            limited_cells=0,
            map_summaries=(),
            spike_warnings=spikes,
            checksum_changes=(),
            byte_identical_to_source=True,
            stock_maps_match_before=stock_before,
        )

    pre_repair = bytes(out)
    repaired = _cs.repair_continental_m3c(pre_repair)

    # Program CRC at 0x0004 must never move (calibration maps live outside code CRC).
    new_app_crc = struct.unpack_from(">H", repaired, APP_CRC_OFFSET)[0]
    if new_app_crc != sw.app_crc:
        raise ValueError(
            f"edit refused: repair would alter program CRC at 0x0004 "
            f"(0x{sw.app_crc:04X} -> 0x{new_app_crc:04X})"
        )

    allowed = allowed_map_bytes | checksum_bytes
    unexpected = [
        i for i, (a, b) in enumerate(zip(data, repaired, strict=True))
        if a != b and i not in allowed
    ]
    if unexpected:
        raise ValueError(
            f"internal guard: unexpected byte change at 0x{unexpected[0]:05X}"
        )

    after_rep = verify_image(repaired)
    if not after_rep.ok:
        raise ValueError(f"internal guard: repaired image failed verify ({after_rep.blocked_reason})")

    cs_changes: list[dict[str, Any]] = []
    for rec in rep.checksum_records:
        off = int(rec["checksum_offset"])
        if data[off : off + 2] != repaired[off : off + 2]:
            cs_changes.append({
                "offset": f"0x{off:05X}",
                "before": f"0x{struct.unpack_from('>H', data, off)[0]:04X}",
                "after": f"0x{struct.unpack_from('>H', repaired, off)[0]:04X}",
            })

    return BuildResult(
        source_sha256=src_sha,
        output_sha256=hashlib.sha256(repaired).hexdigest(),
        output_bytes=repaired,
        cal_id=rep.cal_id,
        software=sw.key,
        limit_range=limit_range,
        changed_cells=total_changed,
        limited_cells=total_limited,
        map_summaries=tuple(summaries[n] for n in MAP_ORDER if n in summaries),
        spike_warnings=spikes,
        checksum_changes=tuple(cs_changes),
        byte_identical_to_source=False,
        stock_maps_match_before=stock_before,
    )


# --- TunerPro 1.60 XDF export -------------------------------------------


def _xdf_axis_xml(axis_id: str, axis: AxisSpec, equation: str, decimals: int, *, is_row: bool) -> str:
    bits = axis.elem_bytes * 8
    dims = (
        f'mmedrowcount="{axis.count}" mmedcolcount="1"'
        if is_row
        else f'mmedrowcount="1" mmedcolcount="{axis.count}"'
    )
    return "\n".join((
        f'    <XDFAXIS id="{axis_id}" uniqueid="0x0">',
        f'      <EMBEDDEDDATA mmedtypeflags="0x0" mmedaddress="0x{axis.offset:X}" '
        f'mmedelementsizebits="{bits}" {dims} mmedmajorstridebits="{bits}" '
        'mmedminorstridebits="0" />',
        f"      <units>{_xml_escape(axis.unit)}</units>",
        f"      <indexcount>{axis.count}</indexcount>",
        f"      <decimalpl>{decimals}</decimalpl>",
        '      <embedinfo type="1" />',
        f'      <MATH equation="{_xml_escape(equation)}">',
        '        <VAR id="X" />',
        "      </MATH>",
        "    </XDFAXIS>",
    ))


def export_xdf(raw: bytes, *, title: str | None = None) -> str:
    """Emit a TunerPro 1.60 XDF for the 5 verified maps of a validated M3C TPI dump."""
    data = bytes(raw)
    rep = verify_image(data)
    if not rep.editable or rep.software is None:
        raise ValueError(f"XDF export refused: {rep.blocked_reason}")
    sw = rep.software
    specs = MAPS_BY_SOFTWARE[sw.key]
    hdr_title = title or f"Continental M3C TPI {rep.cal_id} ({sw.key}, 5 verified maps)"
    desc = (
        f"Generated offline for verified Continental M3C TPI calibration {rep.cal_id} "
        f"({sw.label}, APP_CRC 0x{sw.app_crc:04X}, source SHA-256 {rep.sha256[:16]}). "
        "Do NOT cross-load between 2020 and 2021+ software. Repair CRC-16/MODBUS "
        "descriptors (continental_m3c) after editing. Offline only; hardware_tested=false. "
        f"Source: {UPSTREAM_SOURCE}."
    )
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        '<XDFFORMAT version="1.60">',
        "  <XDFHEADER>",
        "    <flags>0x1</flags>",
        "    <fileversion>1.0</fileversion>",
        f"    <deftitle>{_xml_escape(hdr_title)}</deftitle>",
        f"    <description>{_xml_escape(desc)}</description>",
        "    <author>GuzziOnBoard (from OpenM3C@9d175f65)</author>",
        '    <BASEOFFSET offset="0" subtract="0" />',
        '    <DEFAULTS datasizeinbits="8" sigdigits="3" outputtype="1" '
        'signed="0" lsbfirst="0" float="0" />',
        f'    <REGION type="0xFFFFFFFF" startaddress="0x0" size="0x{FLASH_SIZE:X}" '
        'regioncolor="0x0" regionflags="0x0" name="P-Flash" desc="MC9S12XET256 256 KiB" />',
        "  </XDFHEADER>",
    ]
    uid = 0x200
    for name in MAP_ORDER:
        uid += 1
        spec = specs[name]
        if spec.channel == "fuel":
            z_eq, z_dec = "X*0.00390625+0.5", 4
            x_xml = _xdf_axis_xml("x", spec.load_axis, "X*0.001953125", 1, is_row=False)
            y_xml = _xdf_axis_xml("y", spec.rpm_axis, "X", 0, is_row=True)
        elif spec.channel == "ignition":
            z_eq, z_dec = "X*0.46875-30", 3
            x_xml = _xdf_axis_xml("x", spec.load_axis, "X*0.015625", 1, is_row=False)
            y_xml = _xdf_axis_xml("y", spec.rpm_axis, "X", 0, is_row=True)
        else:
            z_eq, z_dec = "X", 0
            x_xml = _xdf_axis_xml("x", spec.rpm_axis, "X*64", 0, is_row=False)
            y_xml = _xdf_axis_xml("y", spec.load_axis, "X*0.015625", 1, is_row=True)
        bits = spec.elem_bytes * 8
        stride = spec.cols * bits
        lines.extend((
            f'  <XDFTABLE uniqueid="0x{uid:X}" flags="0x0">',
            f"    <title>{_xml_escape(spec.title)}</title>",
            f"    <description>{_xml_escape(spec.note)}</description>",
            x_xml,
            y_xml,
            '    <XDFAXIS id="z">',
            f'      <EMBEDDEDDATA mmedtypeflags="0x0" mmedaddress="0x{spec.offset:X}" '
            f'mmedelementsizebits="{bits}" mmedrowcount="{spec.rows}" '
            f'mmedcolcount="{spec.cols}" mmedmajorstridebits="{stride}" '
            'mmedminorstridebits="0" />',
            f"      <units>{_xml_escape(spec.unit)}</units>",
            f"      <decimalpl>{z_dec}</decimalpl>",
            "      <outputtype>1</outputtype>",
            f'      <MATH equation="{z_eq}">',
            '        <VAR id="X" />',
            "      </MATH>",
            "    </XDFAXIS>",
            "  </XDFTABLE>",
        ))
    lines.append("</XDFFORMAT>")
    return "\n".join(lines) + "\n"


def format_report(info: dict[str, Any]) -> str:
    v = info["verification"]
    lines = [
        f"{info['path']}  ({info['size']} bytes, sha256 {info['sha256'][:16]})",
        f"  cal_id={info['cal_id'] or '-'}  software={info['software'] or '-'}  "
        f"vin={info['vin'] or '-'}  editable={v['editable']}",
        f"  app_crc={v['stored_app_crc']} (expected {v['expected_app_crc']})  "
        f"checksums={v['checksum_count']} (all_ok={v['all_checksums_ok']})",
        f"  maps_fingerprint={info['maps_fingerprint'] or '-'}  "
        f"stock_maps_match={info['stock_maps_match']}",
    ]
    fi = info.get("file_info")
    if fi:
        lines.append(
            f"  fan={fi['fan_off_c']}/{fi['fan_on_c']}/{fi['fan_after_c']} C  "
            f"rev_limit={fi['rev_limit_rpm']} RPM  "
            f"engine_minutes={fi['engine_minutes']}  "
            f"factory_scalars_match={fi['matches_factory_scalars']}"
        )
    if v["blocked_reason"]:
        lines.append(f"  blocked: {v['blocked_reason']}")
    for m in info["maps"].values():
        lines.append(
            f"  {m['name']:<11} @{m['offset']}  {m['rows']}x{m['cols']}  "
            f"u{m['elem_bytes'] * 8}  range={m['display_range'][0]}..{m['display_range'][1]} "
            f"{m['unit']}"
        )
    lines.append("  hardware_tested=False  flash_ready=False")
    return "\n".join(lines)
