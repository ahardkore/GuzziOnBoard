"""Offline NLK host-check research, not a protocol or ECU-support implementation.

Based on static CIL observations for ECU Pro 9.2.exe SHA-256
912b89c030af050ff793ec43fe943462312a6442f861d029baa86e3b71e0e295.
This module does not identify devices, accept frames as valid, open ports,
send messages, authorize access, provide live readings, or modify ECU images.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CandidateCheck:
    """Results of two necessary host-side checks, not message validation."""

    length: int
    first_last_complement: bool
    penultimate_sum: bool


def inspect_candidate_checks(data: bytes) -> CandidateCheck:
    """Evaluate common receive checks for a bounded offline synthetic candidate.

    Only the 9- and 53-byte lengths used in the traced host branches are
    accepted here. In the target application these checks are
    performed on parsed hex text; this function assumes an already-decoded byte
    sequence and does not reproduce text parsing or subsequent state checks.
    A returned result, even two True values, is not evidence that a frame is
    genuine, authorized, supported, or accepted by the target as a whole.
    """
    if type(data) is not bytes:
        raise TypeError("candidate must be immutable bytes")
    if len(data) not in (9, 53):
        raise ValueError("only 9- or 53-byte research candidates are supported")
    return CandidateCheck(
        length=len(data),
        first_last_complement=data[0] + data[-1] == 255,
        penultimate_sum=(sum(data[:-2]) & 0xFF) == data[-2],
    )


@dataclass(frozen=True, slots=True)
class A1CandidateFields:
    """Unverified, host-labeled values extracted from an offline candidate."""

    host_rpm_raw: int
    host_ecu_id_raw: int
    flags_raw: int


def decode_a1_candidate(data: bytes) -> A1CandidateFields:
    """Extract selected host-labeled raw fields from a bounded A1 candidate.

    This follows the static proRTuart branch to proRT_Dat only when byte 50
    bit 2 is clear, assuming properly decoded bytes and the traced common
    checks. Other application state, UI side effects and actual device
    semantics are not modeled. These values are not verified physical units,
    a device identity, a valid message, or permission to perform any action.
    """
    checks = inspect_candidate_checks(data)
    if checks.length != 53 or data[0] != 0xA1:
        raise ValueError("expected a 53-byte A1 research candidate")
    if not checks.first_last_complement or not checks.penultimate_sum:
        raise ValueError("candidate does not satisfy the observed host checks")
    if data[50] & 0x04:
        raise ValueError("recording branch is not modeled")
    return A1CandidateFields(
        host_rpm_raw=int.from_bytes(data[6:8], "big"),
        host_ecu_id_raw=data[49],
        flags_raw=data[50],
    )


@dataclass(frozen=True, slots=True)
class A1MotorFieldsCandidate:
    """Four unverified host-labeled values from an offline A1 candidate."""

    host_motor_sum: int
    host_motor_tab: int
    host_motor_auto: int
    host_motor_map: int


def decode_a1_motor_fields_candidate(data: bytes) -> A1MotorFieldsCandidate:
    """Extract selected integer expressions, not real motor measurements.

    Reuses the bounded A1 checks and excludes the recording branch. Host CIL
    applies these expressions only after entering proRT_Dat; full application
    state and real ECU interpretation have not been verified. Never use these
    values to control a motor, certify a device, or approve an ECU write.
    """
    decode_a1_candidate(data)
    return A1MotorFieldsCandidate(
        host_motor_sum=data[38] * 2,
        host_motor_tab=data[39] * 2,
        host_motor_auto=data[40] - 128,
        host_motor_map=data[41],
    )


@dataclass(frozen=True, slots=True)
class OnlineBrandLabelCandidate:
    """Host display label only; never proof of motorcycle or ECU identity."""

    raw_byte: int
    low_nibble: int
    display_label: str


def decode_online_brand_label_candidate(raw_byte: int) -> OnlineBrandLabelCandidate:
    """Interpret one synthetic byte as the traced host display-label switch.

    This does not extract or validate a frame, verify host state, determine a
    motorcycle make/model, or authorize a write. The high nibble is preserved
    in raw_byte but is not interpreted by this label switch. Labels 5..15
    render as the host's literal 'Other'; the original nibble is retained.
    """
    if type(raw_byte) is not int:
        raise TypeError("raw byte must be an integer")
    if not 0 <= raw_byte <= 255:
        raise ValueError("raw byte must be in 0..255")
    labels = ("HONDA", "YAMAHA", "Suzuki", "Benelli", "PIAGGIO")
    nibble = raw_byte & 15
    return OnlineBrandLabelCandidate(
        raw_byte=raw_byte,
        low_nibble=nibble,
        display_label=labels[nibble] if nibble < len(labels) else "Other",
    )


# These five synthetic shapes are traced in the exact build above. This is an
# offline comparison aid, not permission to send or evidence of device support.
_SIMPLE_COMMANDS = frozenset((0x48, 0x5A, 0x77, 0x8B, 0xAB))


def build_simple_command_candidate(command: int) -> bytes:
    """Reproduce a selected host command-buffer shape without using a port.

    State, scheduling, I/O, device behavior, security and all other command
    branches are deliberately out of scope. Do not transmit these bytes.
    """
    if type(command) is not int:
        raise TypeError("command must be an integer")
    if command not in _SIMPLE_COMMANDS:
        raise ValueError("command has no supported simple synthetic trace")
    checksum = (command * 2) & 0xFF
    return bytes((command, command, 0xFF - checksum, checksum, 5))


def serialize_ect_raw_rows_candidate(rows: tuple[tuple[int, ...], ...]) -> bytes:
    """Reorder pre-encoded ECT-grid values in the selected host traversal order.

    Rows are in UI order; each tuple contains only included data columns (the
    UI's column zero is not included). Values must already be encoded bytes. This
    does not implement the target's numeric conversions, colors, dimensions,
    firmware selection, or a complete calibration serializer. The exact host
    traversal was traced for one synthetic grid and a synthetic version 9.0.
    """
    if type(rows) is not tuple or not rows:
        raise ValueError("rows must be a nonempty tuple of nonempty tuples")
    if any(type(row) is not tuple or not row for row in rows):
        raise ValueError("rows must be a nonempty tuple of nonempty tuples")
    width = len(rows[0])
    if any(len(row) != width for row in rows):
        raise ValueError("all rows must have the same width")
    if len(rows) * width > 250:
        raise ValueError("grid contains too many values for the bounded envelope")
    if any(
        type(value) is not int or not 0 <= value <= 255 for row in rows for value in row
    ):
        raise ValueError("each pre-encoded value must be a byte integer")
    return bytes(value for row in reversed(rows) for value in row)


def ect_inj_integer_to_raw_candidate(value: int) -> int:
    """Convert the exactly traced ECT_INJ integer subset to a raw byte.

    Accepts only multiples of 25 between 0 and 175, for which the static CIL
    arithmetic and conversion path was traced with synthetic UI/name stubs.
    Values outside that subset, fractional rounding, actual cell reads, version
    applicability and ECU fitment are not modeled. Unlike the source's
    clamping, this function rejects unsupported or out-of-range inputs.
    """
    if type(value) is not int:
        raise TypeError("value must be an integer")
    if not 0 <= value <= 175 or value % 25:
        raise ValueError("value must be a multiple of 25 from 0 to 175")
    return (value // 25) * 32


def oil_tab_integer_to_raw_candidate(value: int) -> int:
    """Convert an integer in the traced OilTab_PcToEcu B_True=1 subset.

    Only integers 0..16 are accepted. The source clamps outside that range;
    this research helper instead rejects them to avoid silent changes. It does
    not cover fractional float32 values, B_True=0, grid selection or ECU fitment.
    """
    if type(value) is not int:
        raise TypeError("value must be an integer")
    if not 0 <= value <= 16:
        raise ValueError("only integer values from 0 to 16 are modeled")
    return value * 500


def format_to1hex_fragment_candidate(value: int, tx_one_even: int) -> tuple[str, int]:
    """Model one bounded ``to1HEX`` text fragment and accumulator update.

    For nonnegative byte inputs and a byte-sized accumulator, the selected
    V9.2.1.1 and V11.1.6 CIL bodies render a leading space plus two uppercase
    hex digits, and add the input modulo 256 to host field ``txOneEven``.
    This restricted integer model does not reproduce VB/CLR behavior outside
    this subset, assemble a complete frame, or establish a checksum contract.
    """
    if type(value) is not int or type(tx_one_even) is not int:
        raise TypeError("value and accumulator must be integers")
    if not 0 <= value <= 255:
        raise ValueError("value must be a byte integer")
    if not 0 <= tx_one_even <= 255:
        raise ValueError("accumulator must be a byte integer")
    return f" {value:02X}", (tx_one_even + value) & 0xFF


def format_to2hex_fragment_candidate(value: int, tx_one_even: int) -> tuple[str, int]:
    """Model one bounded ``to2HEX`` text fragment and accumulator update.

    For nonnegative 16-bit inputs and a byte-sized accumulator, the selected
    V9.2.1.1 and V11.1.6 CIL bodies render a leading space, the high byte, a
    separator, and the low byte; both bytes contribute to ``txOneEven`` modulo
    256. This is not a runtime CLR reproduction, a complete writer, or a
    validated byte/checksum contract.
    """
    if type(value) is not int or type(tx_one_even) is not int:
        raise TypeError("value and accumulator must be integers")
    if not 0 <= value <= 65535:
        raise ValueError("value must be an unsigned 16-bit integer")
    if not 0 <= tx_one_even <= 255:
        raise ValueError("accumulator must be a byte integer")
    high, low = divmod(value, 256)
    return f" {high:02X} {low:02X}", (tx_one_even + high + low) & 0xFF


def encode_raw_u16_be_candidate(values: tuple[int, ...]) -> bytes:
    """Normalize bounded unsigned values as the high/low split in ``to2HEX``.

    This returns bytes rather than the CIL's space-prefixed text and does not
    update ``txOneEven``, select a grid, convert engineering units, or validate
    that a value is suitable for a device.
    """
    if type(values) is not tuple or not 1 <= len(values) <= 125:
        raise ValueError("values must be a nonempty tuple of at most 125 integers")
    if any(type(value) is not int or not 0 <= value <= 65535 for value in values):
        raise ValueError("each value must be an unsigned 16-bit integer")
    return b"".join(value.to_bytes(2, "big") for value in values)


def build_write_envelope_candidate(page: int, encoded_payload: bytes) -> bytes:
    """Build an offline write-envelope candidate around caller-provided bytes.

    Only pages 0x10, 0x51 through 0x59, and 0x70 are modeled. The host grid
    serializers, payload lengths, numeric units and device applicability are
    not recovered by this helper. Even a correctly formed envelope is not a
    validated or authorized write. The caller must not send it to hardware.
    """
    if type(page) is not int:
        raise TypeError("page must be an integer")
    if page not in (0x10, 0x70) and not 0x51 <= page <= 0x59:
        raise ValueError("page is outside the traced synthetic cases")
    if type(encoded_payload) is not bytes:
        raise TypeError("encoded payload must be immutable bytes")
    if not 1 <= len(encoded_payload) <= 250:
        raise ValueError("payload length must be between 1 and 250")
    prefix = bytes((0xCD, page)) + encoded_payload
    checksum = sum(prefix) & 0xFF
    return prefix + bytes((0xFF - checksum, checksum, len(prefix) + 3))


def build_ect_inj_page_candidate(rows: tuple[tuple[int, ...], ...]) -> bytes:
    """Build one offline page-0x70 candidate using the narrowly traced subset.

    Input rows exclude UI column zero and contain only integer values from
    `ect_inj_integer_to_raw_candidate`'s limited domain. Shape and total size
    are checked before conversion. This does not establish real table layout,
    identity, write authorization, acknowledgement, or ECU compatibility and
    has no I/O. The synthetic UI did not exercise hardware or target runtime.
    """
    serialize_ect_raw_rows_candidate(rows)  # bounded immutable shape/byte check
    encoded = tuple(
        tuple(ect_inj_integer_to_raw_candidate(v) for v in row) for row in rows
    )
    return build_write_envelope_candidate(
        0x70, serialize_ect_raw_rows_candidate(encoded)
    )


def build_af_grid1_v90_page_candidate(
    rows: tuple[tuple[int, ...], ...],
    reference_colors: tuple[tuple[bool, ...], ...],
) -> bytes:
    """Build a limited offline AF grid-1 page candidate for the 9.0 trace.

    Rows omit UI column zero. Each boolean explicitly states whether the cell
    color equals the host's reference color; a non-reference cell serializes
    as zero in the traced pre-9.1 path. Accept only integer inputs 0..25 to
    avoid modeling fractional rounding or host clamping. No UI/color object,
    I/O, ECU identity, table dimensions or authorization is inferred here.
    """
    return _build_af_candidate(rows, reference_colors, 0x51)


def build_af_grid1_v92_page_candidate(
    rows: tuple[tuple[int, ...], ...],
    reference_colors: tuple[tuple[bool, ...], ...],
    page: int,
) -> bytes:
    """Build a narrow offline AF grid-1 candidate for synthetic version 9.2.

    `page` must be 0x52 or 0x53. Both select grid 1 in the traced 9.2 host
    path. Values are integers 0..25; the color mask must explicitly indicate
    equality to the host reference color. Other versions, fractional values,
    actual UI color objects, table dimensions and ECU fitment are not modeled.
    """
    if type(page) is not int:
        raise TypeError("page must be an integer")
    if page not in (0x52, 0x53):
        raise ValueError("only synthetic 9.2 grid-1 pages 0x52 and 0x53 are modeled")
    return _build_af_candidate(rows, reference_colors, page)


def build_af_grid_v92_page_candidate(
    rows: tuple[tuple[int, ...], ...],
    reference_colors: tuple[tuple[bool, ...], ...],
    grid_number: int,
    subpage: int,
) -> bytes:
    """Build a selected synthetic 9.2 AF-grid page, with no device I/O.

    Grid numbers 1..4 and subpages 0..1 map to page 0x50 + 2*grid +
    subpage. Only input integers 0..25 and explicit reference-color masks
    are supported. Bounds, units, actual device state and applicability are
    unknown; the result is an offline candidate, not a verified write.
    """
    if type(grid_number) is not int or type(subpage) is not int:
        raise TypeError("grid number and subpage must be integers")
    if not 1 <= grid_number <= 4 or subpage not in (0, 1):
        raise ValueError("grid number must be 1..4 and subpage must be 0 or 1")
    return _build_af_candidate(rows, reference_colors, 0x50 + 2 * grid_number + subpage)


def _build_af_candidate(
    rows: tuple[tuple[int, ...], ...],
    reference_colors: tuple[tuple[bool, ...], ...],
    page: int,
) -> bytes:
    serialize_ect_raw_rows_candidate(rows)  # validate bounded shape first
    if type(reference_colors) is not tuple or len(reference_colors) != len(rows):
        raise ValueError("reference color mask must match the row shape")
    for row, colors in zip(rows, reference_colors):
        if type(colors) is not tuple or len(colors) != len(row):
            raise ValueError("reference color mask must match the row shape")
        if any(type(color) is not bool for color in colors):
            raise TypeError("reference color entries must be bool")
    if any(value > 25 for row in rows for value in row):
        raise ValueError("AF values must be integers from 0 to 25")

    def encode(value: int, is_reference: bool) -> int:
        if is_reference:
            return value * 10
        if page == 0x51:
            return 0
        return value * 10 + 128 if value <= 12 else value * 10 - 128

    encoded = tuple(
        tuple(encode(value, color) for value, color in zip(row, colors))
        for row, colors in zip(rows, reference_colors)
    )
    payload = serialize_ect_raw_rows_candidate(encoded)
    return build_write_envelope_candidate(page, payload)


def serialize_idle_option_two_row_v92_candidate(values: tuple[int, ...]) -> bytes:
    """Serialize six narrowly traced synthetic idle-option grid positions.

    Values are in host traversal order, not UI row order. Only the tested
    two-row, three-column-groups shape is represented. The first five values
    accept selected trace points; the last accepts exactly 0/25/50/75/100.
    Output is one grid fragment, not a complete page or a device write.
    Other grids in host group 6, real dimensions, ECU compatibility and
    fractional conversions remain unknown.
    """
    if type(values) is not tuple or len(values) != 6:
        raise ValueError("expected exactly six values in a tuple")
    if any(type(value) is not int for value in values):
        raise TypeError("option values must be integers")
    if any(value not in (0, 1, 2, 3, 4, 5, 255, 256, 65535) for value in values[:5]):
        raise ValueError("first five option values must be traced integer samples")
    if values[5] not in (0, 25, 50, 75, 100):
        raise ValueError("last option value must be a traced percentage sample")
    converted = (*values[:5], values[5] * 128 // 100)
    return b"".join(value.to_bytes(2, "big") for value in converted)


def decode_map_motor_fragment_candidate(
    fragment: bytes, rows: int, data_columns: int
) -> tuple[tuple[int, ...], ...]:
    """Decode an isolated synthetic Map_Motor grid fragment, without I/O.

    Only traced shapes 1x1 and 3x2 are accepted. Input bytes are assumed to
    begin at the exact grid payload; source frames, offsets, dimensions, model
    compatibility and application state are not validated. Values are host
    integers in UI row order, not physical units or a validated calibration.
    """
    return _decode_traced_raw_fragment(fragment, rows, data_columns)


def _decode_traced_raw_fragment(
    fragment: bytes, rows: int, data_columns: int
) -> tuple[tuple[int, ...], ...]:
    if type(fragment) is not bytes:
        raise TypeError("fragment must be immutable bytes")
    if type(rows) is not int or type(data_columns) is not int:
        raise TypeError("shape must use integers")
    if (rows, data_columns) not in ((1, 1), (3, 2)):
        raise ValueError("only synthetic shapes 1x1 and 3x2 are modeled")
    if len(fragment) != rows * data_columns:
        raise ValueError("fragment length must exactly match the shape")
    return tuple(
        tuple(fragment[row * data_columns : (row + 1) * data_columns])
        for row in range(rows - 1, -1, -1)
    )


def decode_ect_inj_fragment_candidate(
    fragment: bytes, rows: int, data_columns: int
) -> tuple[tuple[int, ...], ...]:
    """Interpret a narrow synthetic ECT_INJ grid fragment in UI row order.

    Only traced shapes 1x1 and 3x2 and raw values 0,32,...,224 are accepted.
    This does not find bytes in a response, validate frame/state, identify an
    ECU, establish physical units, or authorize a write. UI/name conversion
    stubs and selected versions 9.0/9.2 were used in the CIL traces.
    """
    raw_rows = _decode_traced_raw_fragment(fragment, rows, data_columns)
    if any(value > 224 or value % 32 for row in raw_rows for value in row):
        raise ValueError("ECT_INJ bytes must be traced multiples of 32 up to 224")
    return tuple(tuple(value // 32 * 25 for value in row) for row in raw_rows)


@dataclass(frozen=True, slots=True)
class HostWriteDispatchCandidate:
    """Recorded host-call branch; this is not a GuzziOnBoard write permit.

    ``pro_dgv_enter_flag`` and ``page_argument`` are populated only where the
    selected host dispatcher calls its helper. ``no_uart_refusal`` records
    the host's refusal branch; neither field causes the helper to run.
    """

    ecu_mode: int
    pro_dgv_enter_flag: bool | None
    page_argument: int | None
    confirmation_resource_id: int | None
    no_uart_refusal: bool
    blocked_by: str | None


def _validate_host_mode_candidate(ecu_mode: int) -> None:
    if type(ecu_mode) is not int:
        raise TypeError("ECU_MODE candidate must be an integer")
    if not 0 <= ecu_mode <= 15:
        raise ValueError("ECU_MODE candidate must be in 0..15")


def trace_bulk_writer_dispatch_candidate(
    ecu_mode: int,
    my_ecu_version: int | float,
    login: int,
    *,
    com_ready: bool,
    data_valid: bool,
    password_allowed: bool,
    confirmation_accepted: bool | None = None,
) -> HostWriteDispatchCandidate:
    """Record the selected ``proKeyWriterAll`` caller gates, offline only.

    This models the traced order of three host preflights, the resource-108
    confirmation shown when ``BLogin != 3``, the literal ``ECU_MODE < 4``
    branch, and the version-dependent first page argument. For numeric modes
    0..3, the selected page argument is 17/18/20 as described in
    ``docs/NLK_OFFLINE_RESEARCH.md``. Mode 0 has no ``EcuName`` label case;
    its request branch is a consequence of the literal comparison, not a
    supported device category.

    Only the recorded call to ``proDgvEnter`` is represented. Its UI, further
    preflight, serialization, transport and target response are not run. The
    host confirmation is not GuzziOnBoard's physical-write risk acknowledgement
    and must never be treated as consent or authorization.
    """
    _validate_host_mode_candidate(ecu_mode)
    if type(my_ecu_version) not in (int, float):
        raise TypeError("myEcuVer candidate must be an integer or float")
    if type(my_ecu_version) is float and not math.isfinite(my_ecu_version):
        raise ValueError("myEcuVer candidate must be finite")
    if type(login) is not int:
        raise TypeError("BLogin candidate must be an integer")
    for name, value in (
        ("com_ready", com_ready),
        ("data_valid", data_valid),
        ("password_allowed", password_allowed),
    ):
        if type(value) is not bool:
            raise TypeError(f"{name} candidate must be bool")
    if login == 3 and confirmation_accepted is not None:
        raise ValueError("login category 3 skips the host confirmation prompt")

    for passed, reason in (
        (com_ready, "communications-preflight"),
        (data_valid, "calibration-data-preflight"),
        (password_allowed, "host-password-preflight"),
    ):
        if not passed:
            return HostWriteDispatchCandidate(ecu_mode, None, None, None, False, reason)

    prompt_resource = 108 if login != 3 else None
    if prompt_resource is not None:
        if type(confirmation_accepted) is not bool:
            raise TypeError(
                "a bool confirmation result is required when the host prompt is reached"
            )
        if not confirmation_accepted:
            return HostWriteDispatchCandidate(
                ecu_mode, None, None, prompt_resource, False, "host-confirmation"
            )
    if ecu_mode >= 4:
        return HostWriteDispatchCandidate(
            ecu_mode, None, None, prompt_resource, True, "host-mode-refusal"
        )

    if ecu_mode == 1:
        page = 20 if my_ecu_version >= 9.1 else 18
    else:
        page = 18 if my_ecu_version >= 9.1 else 17
    return HostWriteDispatchCandidate(
        ecu_mode, False, page, prompt_resource, False, None
    )


def trace_single_grid_writer_caller_candidate(
    ecu_mode: int, selected_page: int
) -> HostWriteDispatchCandidate:
    """Record the single-grid toolbar's mode gate with its page getter stubbed.

    The traced caller forwards a synthetic ``RetPageNumber`` result when
    ``ECU_MODE < 4`` and otherwise takes the same host refusal branch. The
    downstream ``proDgvEnter`` gates and all I/O are deliberately not run.
    These numeric host modes do not identify a make, model, ECU or firmware.
    """
    _validate_host_mode_candidate(ecu_mode)
    if type(selected_page) is not int:
        raise TypeError("selected page candidate must be an integer")
    if not 0 <= selected_page <= 255:
        raise ValueError("selected page candidate must be in 0..255")
    if ecu_mode >= 4:
        return HostWriteDispatchCandidate(
            ecu_mode, None, None, None, True, "host-mode-refusal"
        )
    return HostWriteDispatchCandidate(ecu_mode, True, selected_page, None, False, None)


@dataclass(frozen=True, slots=True)
class HostWriteSuffixCheckCandidate:
    """Observed tail fields from an offline host-suffix check candidate."""

    candidate_length: int
    expected_page: int
    marker: int | None
    page: int | None
    host_suffix_matches: bool


def match_write_suffix_candidate(
    data: bytes, expected_page: int
) -> HostWriteSuffixCheckCandidate:
    """Model only the selected final-byte predicate from ``RxWrOkOrErr``.

    The host checks a text buffer's length, derives a byte count and reads the
    final two byte positions. For a well-formed, three-characters-per-byte
    rendering, this bounded helper reduces that selected predicate to a final
    ``0xcd, expected_page`` pair. It bypasses text parsing, framing, checksum,
    transaction correlation, timing and all other receive/state checks. A
    match is a weak host predicate result, **not** a verified ECU acknowledgement
    or proof that any data was written or persisted.
    """
    if type(data) is not bytes:
        raise TypeError("response candidate must be immutable bytes")
    if type(expected_page) is not int:
        raise TypeError("expected page candidate must be an integer")
    if not 0 <= expected_page <= 255:
        raise ValueError("expected page candidate must be in 0..255")
    marker = data[-2] if len(data) >= 2 else None
    page = data[-1] if len(data) >= 2 else None
    return HostWriteSuffixCheckCandidate(
        candidate_length=len(data),
        expected_page=expected_page,
        marker=marker,
        page=page,
        host_suffix_matches=(marker == 0xCD and page == expected_page),
    )


@dataclass(frozen=True, slots=True)
class HostWriteSchedulerStepCandidate:
    """Selected ``0xbc`` host page progression, not device progress."""

    current_page: int
    version: float
    ecu_mode: int
    group: int
    subpage: int
    next_page_argument: int | None
    host_sets_bok: bool


def advance_write_scheduler_candidate(
    current_page: int, my_ecu_version: int | float, ecu_mode: int
) -> HostWriteSchedulerStepCandidate:
    """Apply the bounded 9.0/9.2 ``0xbc`` page arithmetic offline.

    The selected CIL sweep covered pages ``0x10..0xaa``, versions 9.0/9.2 and
    numeric host modes 0/1. This helper accepts only that domain. A returned
    ``next_page_argument`` is merely the argument the host would pass to its
    stubbed ``proDgvEnter`` call. ``host_sets_bok`` records the selected host
    branch after group 10; it is not write or verification success.
    """
    if type(current_page) is not int:
        raise TypeError("current page candidate must be an integer")
    if not 0x10 <= current_page <= 0xAA:
        raise ValueError("current page candidate must be in 0x10..0xaa")
    if type(my_ecu_version) not in (int, float):
        raise TypeError("myEcuVer candidate must be an integer or float")
    if my_ecu_version not in (9.0, 9.2):
        raise ValueError("only the synthetic 9.0 and 9.2 scheduler traces are modeled")
    if type(ecu_mode) is not int:
        raise TypeError("ECU_MODE candidate must be an integer")
    if ecu_mode not in (0, 1):
        raise ValueError("only synthetic ECU_MODE 0 and 1 scheduler traces are modeled")

    group, subpage = divmod(current_page, 16)
    if 7 <= group <= 10:
        group, subpage = group + 1, 0
    elif my_ecu_version >= 9.1:
        if ecu_mode == 1:
            subpage += 1
            if group != 1 or subpage > 5:
                group, subpage = group + 1, 4
        else:
            subpage += 1 if group == 1 else 2
            if subpage >= 10:
                group, subpage = group + 1, 2
    elif ecu_mode == 1:
        group, subpage = group + 1, 2
    else:
        subpage += 1
        if subpage > 4:
            group, subpage = group + 1, 1

    completed_group = group > 10
    return HostWriteSchedulerStepCandidate(
        current_page=current_page,
        version=float(my_ecu_version),
        ecu_mode=ecu_mode,
        group=group,
        subpage=subpage,
        next_page_argument=None if completed_group else group * 16 + subpage,
        host_sets_bok=completed_group,
    )


@dataclass(frozen=True, slots=True)
class HostWriteResponseDispatchCandidate:
    """Recorded state-machine branch; it does not run a write or verify it."""

    state: int
    current_page: int
    suffix_check: HostWriteSuffixCheckCandidate
    pro_dgv_enter_flag: bool | None
    page_argument: int | None
    host_sets_bok: bool


def trace_write_response_dispatch_candidate(
    state: int,
    current_page: int,
    response_candidate: bytes,
    *,
    my_ecu_version: int | float | None = None,
    ecu_mode: int | None = None,
) -> HostWriteResponseDispatchCandidate:
    """Record selected ``RxShuDat`` branches with all device I/O absent.

    A matching tail can record either the selected ``0xcd`` single-grid
    caller or the ``0xbc`` scheduler's next-page argument. A nonmatching tail
    records no transition. ``BOK`` is reported only as the host flag set by the
    selected branch; it must not be read as ECU acknowledgement, successful
    write, complete calibration or persistence. The ``0xbc`` branch is limited
    to the independently traced versions and modes accepted by
    :func:`advance_write_scheduler_candidate`.
    """
    if type(state) is not int:
        raise TypeError("host state candidate must be an integer")
    if state not in (0xCD, 0xBC):
        raise ValueError("only selected host states 0xcd and 0xbc are modeled")
    if type(current_page) is not int:
        raise TypeError("current page candidate must be an integer")
    if not 0 <= current_page <= 255:
        raise ValueError("current page candidate must be in 0..255")

    suffix_check = match_write_suffix_candidate(response_candidate, current_page)
    if not suffix_check.host_suffix_matches:
        return HostWriteResponseDispatchCandidate(
            state, current_page, suffix_check, None, None, False
        )

    if state == 0xCD:
        if my_ecu_version is not None or ecu_mode is not None:
            raise ValueError("version and mode are unused in the selected 0xcd branch")
        if current_page // 16 == 1 and current_page % 2 == 0:
            return HostWriteResponseDispatchCandidate(
                state, current_page, suffix_check, True, current_page + 1, False
            )
        return HostWriteResponseDispatchCandidate(
            state, current_page, suffix_check, None, None, True
        )

    if my_ecu_version is None or ecu_mode is None:
        raise TypeError("the matching 0xbc branch requires version and mode candidates")
    scheduler = advance_write_scheduler_candidate(
        current_page, my_ecu_version, ecu_mode
    )
    return HostWriteResponseDispatchCandidate(
        state,
        current_page,
        suffix_check,
        False if scheduler.next_page_argument is not None else None,
        scheduler.next_page_argument,
        scheduler.host_sets_bok,
    )


@dataclass(frozen=True, slots=True)
class HostTxTimerCandidate:
    """Synthetic ``proTx100ms`` flag effects; no serial operation is run."""

    send_call_recorded: bool
    com_tx_result_stub: bool | None
    com_tx_result_discarded: bool
    current_state_after: int
    switch_mode_after: bool
    b_ready_tx_after: bool


def trace_host_tx_timer_candidate(
    b_ready_tx: bool,
    switch_mode: bool,
    current_state: int,
    temporary_state: int,
    *,
    com_tx_result_stub: bool | None = None,
) -> HostTxTimerCandidate:
    """Model selected ``proTx100ms`` flag order with ``ComTxString`` stubbed.

    When ready, the timer first applies ``CurStateTem`` and clears
    ``SwitchMode`` if that switch is set, calls the serial routine, discards its
    Boolean result, then clears ``B_READY_TX``. This helper records only those
    host-side effects. ``com_tx_result_stub`` is synthetic input; no port is
    opened, no bytes are sent, and clearing the ready flag is not proof of
    delivery or success.
    """
    if type(b_ready_tx) is not bool or type(switch_mode) is not bool:
        raise TypeError("ready and switch candidates must be bool")
    for name, value in (
        ("current_state", current_state),
        ("temporary_state", temporary_state),
    ):
        if type(value) is not int:
            raise TypeError(f"{name} candidate must be an integer")
        if not 0 <= value <= 255:
            raise ValueError(f"{name} candidate must be in 0..255")
    if b_ready_tx:
        if type(com_tx_result_stub) is not bool:
            raise TypeError("a bool ComTxString result stub is required when ready")
    elif com_tx_result_stub is not None:
        raise ValueError("ComTxString is not called when B_READY_TX is clear")

    switched = b_ready_tx and switch_mode
    return HostTxTimerCandidate(
        send_call_recorded=b_ready_tx,
        com_tx_result_stub=com_tx_result_stub,
        com_tx_result_discarded=b_ready_tx,
        current_state_after=temporary_state if switched else current_state,
        switch_mode_after=False if switched else switch_mode,
        b_ready_tx_after=False,
    )


@dataclass(frozen=True, slots=True)
class HostNoDataTimeoutCandidate:
    """Selected ``ComNoDat`` branch after one synthetic timer tick."""

    state: int
    t_no_rx_after_increment: int
    t_no_rx_after: int
    timeout_threshold: float
    timeout_due: bool
    n_no_rt_after: int | None
    action: str
    command_candidate: int | None


def trace_host_no_data_timeout_candidate(
    state: int,
    t_no_rx_before: int,
    timeout_threshold: int | float,
    *,
    n_no_rt_before: int | None = None,
) -> HostNoDataTimeoutCandidate:
    """Model the selected ``ComNoDat`` branch without time or transport I/O.

    ``timeout_threshold`` is a caller-supplied synthetic value for the source
    comparison ``tNoRx > 250 / tmrRxCom.Interval``; timer units and conversion
    semantics are not inferred. The helper records the incremented counter
    used by that strict comparison and the counter left after the selected
    path. On timeout, ``ComNoDat`` calls ``proResetNoUart`` and leaves
    ``tNoRx`` at zero. State ``0x69`` increments ``nNoRT``, records command
    argument ``0x69`` while the count is below two, and records the
    ``proIntoOnline`` path at count two or greater. States 0, 1 and ``0x5a``
    also record that path; other states record no retry in this method. Calls
    and their callees are not executed; no command is built or sent.
    """
    if type(state) is not int:
        raise TypeError("host state candidate must be an integer")
    if not 0 <= state <= 255:
        raise ValueError("host state candidate must be in 0..255")
    if type(t_no_rx_before) is not int:
        raise TypeError("tNoRx candidate must be an integer")
    if not 0 <= t_no_rx_before < 2**31 - 1:
        raise ValueError("tNoRx candidate must be in 0..2^31-2")
    if type(timeout_threshold) not in (int, float):
        raise TypeError("timeout threshold candidate must be numeric")
    try:
        threshold = float(timeout_threshold)
    except OverflowError:
        raise ValueError("timeout threshold candidate must be finite") from None
    if not math.isfinite(threshold):
        raise ValueError("timeout threshold candidate must be finite")
    if threshold <= 0:
        raise ValueError("timeout threshold candidate must be positive")
    if state == 0x69:
        if type(n_no_rt_before) is not int:
            raise TypeError("state 0x69 requires an integer nNoRT candidate")
        if not 0 <= n_no_rt_before < 2**31 - 1:
            raise ValueError("nNoRT candidate must be in 0..2^31-2")
    elif n_no_rt_before is not None:
        raise ValueError("nNoRT candidate is used only for state 0x69")

    t_no_rx_after_increment = t_no_rx_before + 1
    timeout_due = t_no_rx_after_increment > threshold
    t_no_rx_after = 0 if timeout_due else t_no_rx_after_increment
    n_no_rt_after = n_no_rt_before
    command_candidate = None
    if not timeout_due:
        action = "wait"
    elif state == 0x69:
        assert n_no_rt_after is not None
        n_no_rt_after += 1
        if n_no_rt_after < 2:
            action = "request-command-0x69"
            command_candidate = 0x69
        else:
            action = "pro-into-online-path"
    elif state in (0, 1, 0x5A):
        action = "pro-into-online-path"
    else:
        action = "no-retry-in-this-method"

    return HostNoDataTimeoutCandidate(
        state=state,
        t_no_rx_after_increment=t_no_rx_after_increment,
        t_no_rx_after=t_no_rx_after,
        timeout_threshold=threshold,
        timeout_due=timeout_due,
        n_no_rt_after=n_no_rt_after,
        action=action,
        command_candidate=command_candidate,
    )
