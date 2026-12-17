"""K-Line (ISO 9141 / ISO 14230) transport over an FTDI-style USB serial cable.

Hardware expectations
---------------------
The cable must contain an L9637D-class K-Line transceiver; the FTDI TXD pin
never drives K-Line directly. On the Moto Guzzi 3-pin or OBD-style diagnostic
connector, K-Line is a single bidirectional wire, so *everything the tester
sends is echoed back on RX before the ECU answers*. That echo is read and
discarded here, which is the single most common reason a hand-rolled K-Line
tool "sees no response".

Initialisation
--------------
``fast``  idle high, pull K-Line low 25 ms (serial BREAK), release at the
          50 ms mark, then send and validate StartCommunication (0x81).
``slow``  idle high, bit-bang a 5-baud address byte (0x33 for the catalogued
          IAW ECUs), then complete the 0x55/KW1/KW2/complement handshake.
``auto``  try fast first; after failure wait long enough for a slow-init ECU
          to abandon the partial address it may have seen, then try slow.
``legacy-iaw-16m``  receive the ECU's 1200-baud key-on code, send ``0F AA CC``,
          then switch to the legacy one-byte protocol at 7680 baud.
``legacy-iaw-direct``  switch directly to 7680-baud one-byte diagnostics as
          documented by the automotive IAW-04K source; the Moto Guzzi P8
          profile remains physically blocked because that application was not
          established for it.

The application above this transport selects KWP2000 or the legacy Marelli
one-byte message layer from the validated initialization result. A slow-init
response with ISO 9141-2 keywords is identified and reported, but deliberately
not accepted as a KWP link: ISO 9141 uses a different header and service set.

``pyserial`` is imported lazily so the simulator and the test-suite keep
working on a machine with no drivers installed.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any

from ..protocol.kwp2000 import ProtocolError, decode_frame, frame_length
from .base import (
    Connection,
    InitResult,
    Transport,
    TransportError,
    TransportUnavailable,
)

#: Baud rates worth probing when a vehicle's rate is not known from the catalog.
CANDIDATE_BAUDS = (10400, 9600, 15625, 19200, 4800)

#: ISO 9141 / KWP2000 wake-up addresses seen on Magneti Marelli IAW ECUs.
ADDRESS_OBD = 0x33
ADDRESS_IAW = 0x10

# ISO 14230-2 initialisation timing.  See docs/HANDSHAKE_PROTOCOLS.md.
W5_IDLE_S = 0.300
FAST_LOW_S = 0.025
FAST_TOTAL_S = 0.050
FAST_RESPONSE_TIMEOUT_S = 1.000
SLOW_BIT_S = 0.200
SLOW_SYNC_TIMEOUT_S = 0.600
W4_REPLY_S = 0.030

# Marelli IAW 16F/1.6M passive diagnostic initialisation. The ECU emits its
# six-byte ISO code at 1200 baud after key-on. The tester waits at least
# 500 ms, sends 0F AA CC about 110 ms apart, then changes to the diagnostic
# rate. 7812.5 is nominal; 7680 is the field-tested conventional UART setting.
LEGACY_INIT_BAUD = 1200
LEGACY_COMM_BAUD = 7680
LEGACY_ISO_LENGTH = 6
LEGACY_AFTER_ISO_S = 0.500
LEGACY_INIT_GAP_S = 0.110
LEGACY_WAKE_TIMEOUT_S = 8.0

# If fast init wakes a 5-baud-only ECU, it can spend two seconds trying to
# parse the pulse as an address, then W1 + W5.  Starting slow init after only
# 300 ms (the old behaviour) can therefore fail forever.
AUTO_FALLBACK_DELAY_S = 2.600

# ISO 9141-2's two legislated keyword pairs.  Every other keyword pair is
# reported as KWP2000 here; the Marelli pair observed by this project is EA 8F.
_ISO9141_KEYWORDS = {(0x08, 0x08), (0x94, 0x94)}


def keyword_protocol(kw1: int, kw2: int) -> str:
    """Classify the protocol selected by a 5-baud keyword exchange."""
    return "iso9141-2" if (kw1, kw2) in _ISO9141_KEYWORDS else "iso14230"


def _require_serial():
    try:
        import serial
    except ImportError as exc:  # pragma: no cover - depends on the host
        raise TransportUnavailable(
            "pyserial is not installed. Install the hardware extra:\n"
            "    pip install -e '.[hardware]'"
        ) from exc
    return serial


@dataclass
class KLineConnection(Connection):
    """A framed, echo-cancelling view of one serial port."""

    port: Any                        # serial.Serial
    echo: bool = True
    inter_byte_delay: float = 0.005  # P4min, ISO 14230-2
    #: Collected for the session log: bytes the cable echoed back at us.
    last_echo: bytes = b""

    def set_baudrate(self, baud: int) -> None:
        """Switch an already-open UART after an ECU acknowledges its new rate."""
        self.port.baudrate = baud

    def write(self, data: bytes) -> None:
        self.port.reset_input_buffer()
        if self.inter_byte_delay > 0:
            # Some IAW ECUs drop bytes sent back-to-back by a fast USB UART.
            for byte in data:
                self.port.write(bytes([byte]))
                self.port.flush()
                time.sleep(self.inter_byte_delay)
        else:
            self.port.write(data)
            self.port.flush()
        if self.echo:
            self._consume_echo(data)

    def _consume_echo(self, sent: bytes) -> None:
        deadline = time.monotonic() + 0.5 + len(sent) * self.inter_byte_delay
        seen = bytearray()
        while len(seen) < len(sent) and time.monotonic() < deadline:
            chunk = self.port.read(len(sent) - len(seen))
            if chunk:
                seen += chunk
        self.last_echo = bytes(seen)
        if seen and seen != sent:
            raise TransportError(
                f"K-Line echo mismatch: sent {sent.hex(' ')}, echoed {seen.hex(' ')}. "
                "Check the transceiver and the ground connection."
            )

    def read_frame(self, timeout: float) -> bytes:
        """Read exactly one KWP2000 frame using its own length field."""
        deadline = time.monotonic() + timeout
        buffer = bytearray()
        while time.monotonic() < deadline:
            needed = frame_length(buffer)
            if needed is not None and len(buffer) >= needed:
                return bytes(buffer[:needed])
            want = 1 if needed is None else needed - len(buffer)
            chunk = self.port.read(max(1, want))
            if chunk:
                buffer += chunk
            else:
                time.sleep(0.002)
        needed = frame_length(buffer)
        if needed is not None and len(buffer) >= needed:
            return bytes(buffer[:needed])
        return bytes(buffer) if buffer else b""

    def read_iso9141_burst(self, timeout: float, *, gap: float = 0.060, limit: int = 512) -> bytes:
        """ISO 9141 has no frame length: collect a bounded burst until quiet."""
        previous_timeout = self.port.timeout
        data = bytearray()
        try:
            self.port.timeout = timeout
            byte = self.port.read(1)
            if not byte:
                return b""
            data += byte
            self.port.timeout = gap
            while len(data) < limit:
                byte = self.port.read(1)
                if not byte:
                    return bytes(data)
                data += byte
            raise TransportError("ISO 9141 burst exceeded the frame limit")
        finally:
            self.port.timeout = previous_timeout

    def read_bytes(self, size: int, timeout: float) -> bytes:
        """Read raw bytes without applying KWP's frame-length rules."""
        deadline = time.monotonic() + timeout
        buffer = bytearray()
        while len(buffer) < size and time.monotonic() < deadline:
            chunk = self.port.read(size - len(buffer))
            if chunk:
                buffer += chunk
            else:
                time.sleep(0.002)
        return bytes(buffer)

    def close(self) -> None:
        try:
            self.port.close()
        except Exception:  # pragma: no cover - best effort on teardown
            pass

    @property
    def is_open(self) -> bool:
        return bool(getattr(self.port, "is_open", False))


@dataclass
class KLineTransport(Transport):
    """Serial K-Line transport."""

    device: str = "/dev/ttyUSB0"
    baud: int = 10400
    echo: bool = True
    inter_byte_delay: float = 0.005
    read_timeout: float = 0.1
    name: str = field(default="kline", init=False)
    is_physical: bool = field(default=True, init=False)

    def open(self) -> KLineConnection:
        serial = _require_serial()
        try:
            port = serial.Serial(
                self.device,
                baudrate=self.baud,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=self.read_timeout,
                write_timeout=2.0,
            )
        except Exception as exc:
            raise TransportError(f"cannot open {self.device}: {exc}") from exc
        return KLineConnection(
            port=port, echo=self.echo, inter_byte_delay=self.inter_byte_delay
        )

    # -- wake-up ----------------------------------------------------------
    def initialize(
        self,
        connection: Any,
        *,
        method: str = "fast",
        address: int = ADDRESS_OBD,
        fast_target: int | None = None,
        tester_address: int = 0xF1,
        fast_functional: bool = True,
        legacy_wakeup_timeout: float = LEGACY_WAKE_TIMEOUT_S,
        legacy_comm_baud: int = LEGACY_COMM_BAUD,
        **_,
    ) -> InitResult:
        """Run one of the standard K-Line handshakes.

        The aliases are accepted for API clients, while result names remain the
        stable ``fast``/``slow`` vocabulary used by the UI and session logs.
        """
        aliases = {
            "fast": "fast", "kwp-fast": "fast", "iso14230-fast": "fast",
            "slow": "slow", "5baud": "slow", "5-baud": "slow",
            "kwp-slow": "slow", "iso14230-slow": "slow",
            "auto": "auto",
            "legacy-iaw-16m": "legacy-iaw-16m",
            "legacy-16m": "legacy-iaw-16m",
            "legacy-iaw-direct": "legacy-iaw-direct",
            "kawasaki-er6n": "kawasaki-er6n",
            "honda-cbr600rr-2005": "honda-cbr600rr-2005",
            "honda-cb500f-dashble": "honda-cb500f-dashble",
            "honda-ctx700-minidash": "honda-ctx700-minidash",
            "honda-pgmfi-research": "honda-pgmfi-research",
            "honda-pgmfi-flash-research": "honda-pgmfi-flash-research",
            "aster-versys-2012": "aster-versys-2012",
            "kawasaki-kds-research": "kawasaki-kds-research",
            "aster-gsxr600-2011": "aster-gsxr600-2011",
            "suzuki-gsxr1000-2004": "suzuki-gsxr1000-2004",
            "suzuki-sds-gsxr-research": "suzuki-sds-gsxr-research",
            "suzuki-sv650-2003": "suzuki-sv650-2003",
            "suzuki-sv650ak7-2007": "suzuki-sv650ak7-2007",
            "triumph-daytona-2012": "triumph-daytona-2012",
            "generic-obd-iso9141-kline": "generic-obd-iso9141-kline",
        }
        selected = aliases.get(str(method).strip().lower())
        if selected is None:
            raise ValueError(
                f"unknown init method {method!r}; use auto, fast, slow, "
                "legacy-iaw-16m or legacy-iaw-direct"
            )
        if selected == "triumph-daytona-2012":
            attempts = []
            for index in range(6):
                result = self._slow_init(connection, 0x33, bit_time=0.196,
                    idle=3.0 if index == 0 else 6.0, sync_timeout=1.5, allow_iso9141=True)
                attempts.append(f"slow 0x33 try {index + 1}/6: {result.detail}")
                if result.ok:
                    break
            result.attempts = attempts
            return result
        if selected == "generic-obd-iso9141-kline":
            # Legislated OBD path: 5-baud address 0x33, then accept either
            # ISO 9141-2 keyword pair (08 08 or 94 94) at 10400 baud.
            return self._slow_init(connection, ADDRESS_OBD, allow_iso9141=True)
        if selected in ("honda-cbr600rr-2005", "honda-cb500f-dashble", "honda-ctx700-minidash", "honda-pgmfi-research", "honda-pgmfi-flash-research"):
            return self._honda_init(connection, selected)
        if selected in ("aster-versys-2012", "kawasaki-kds-research", "aster-gsxr600-2011", "suzuki-gsxr1000-2004", "suzuki-sv650ak7-2007", "suzuki-sv650-2003", "suzuki-sds-gsxr-research"):
            return self._fast_init(connection, target=0x11 if selected in ("aster-versys-2012", "kawasaki-kds-research") else 0x12,
                                   source=0xF1, functional=False, paced=True, idle=6.0 if selected in ("suzuki-sv650ak7-2007", "suzuki-sv650-2003") else 1.0)
        if selected == "kawasaki-er6n":
            return self._fast_init(connection, target=0x11, source=0xF1,
                                   functional=False, paced=True)
        if selected == "legacy-iaw-16m":
            return self._legacy_iaw_16m_init(
                connection,
                wakeup_timeout=float(legacy_wakeup_timeout),
                comm_baud=int(legacy_comm_baud),
            )
        if selected == "legacy-iaw-direct":
            return self._legacy_iaw_direct_init(
                connection, comm_baud=int(legacy_comm_baud)
            )
        for value, label in ((address, "5-baud address"),
                             (fast_target if fast_target is not None else address,
                              "fast-init target"),
                             (tester_address, "tester address")):
            if not 0 <= int(value) <= 0xFF:
                raise ValueError(f"{label} must be one byte")

        target = address if fast_target is None else fast_target
        if selected == "fast":
            return self._fast_init(
                connection, target=target, source=tester_address,
                functional=fast_functional,
            )
        if selected == "slow":
            return self._slow_init(connection, address)

        attempts = []
        result = self._fast_init(
            connection, target=target, source=tester_address,
            functional=fast_functional,
        )
        attempts.append(f"fast: {result.detail}")
        if result.ok:
            result.attempts = attempts
            return result

        # A 25 ms low pulse also looks like the beginning of a 5-baud address.
        # Some slow-only ECUs do not reject it until a full 2 s address window
        # has elapsed.  ISO/VW guidance therefore requires 2.6 s before the
        # fallback, not the 300 ms W5 wait alone.
        time.sleep(AUTO_FALLBACK_DELAY_S)
        result = self._slow_init(connection, address)
        attempts.append(f"slow: {result.detail}")
        result.attempts = attempts
        return result

    def _honda_init(self, connection: KLineConnection, method: str) -> InitResult:
        """Source-specific 70 ms wake, not ISO 14230 fast init."""
        port = connection.port
        port.break_condition = True
        try:
            time.sleep(0.070)
        finally:
            port.break_condition = False
        time.sleep(0.130 if method == "honda-cb500f-dashble" else 0.120)
        wake = bytes.fromhex("fe 04 ff ff")
        connection.write(wake)
        time.sleep(0.050 if method == "honda-cb500f-dashble" else 0.200)
        request = bytes.fromhex("72 05 00 f0 99")
        connection.write(request)
        response = connection.read_bytes(4, 1.0)
        ok = response == bytes.fromhex("02 04 00 fa")
        return InitResult(ok=ok, method=method, baud=self.baud,
                          protocol="honda-cbr600rr", handshake_complete=ok,
                          detail="Honda initialization " + ("accepted" if ok else "response mismatch"),
                          request=request, response=response, prelude=(wake,))

    def _legacy_iaw_16m_init(
        self,
        connection: KLineConnection,
        *,
        wakeup_timeout: float = LEGACY_WAKE_TIMEOUT_S,
        comm_baud: int = LEGACY_COMM_BAUD,
    ) -> InitResult:
        """Enter IAW-16F/1.6M passive diagnostics without inventing KWP."""
        if wakeup_timeout <= 0:
            raise ValueError("legacy wake-up timeout must be positive")
        if comm_baud <= 0:
            raise ValueError("legacy communication baud must be positive")

        port = connection.port
        port.break_condition = False
        port.baudrate = LEGACY_INIT_BAUD

        # Do not reset the input buffer here: the ECU emits the ISO code on
        # key-on and it may already be waiting when initialize() starts.
        wake = connection.read_bytes(LEGACY_ISO_LENGTH, wakeup_timeout)
        if len(wake) != LEGACY_ISO_LENGTH:
            return InitResult(
                ok=False,
                method="legacy-iaw-16m",
                baud=LEGACY_INIT_BAUD,
                protocol="legacy-iaw",
                detail=(
                    "expected the six-byte 1200-baud ECU key-on code; cycle "
                    f"the ignition after connecting (got {wake.hex(' ') or 'nothing'})"
                ),
                response=wake,
            )
        if wake[0] != 0x55:
            return InitResult(
                ok=False,
                method="legacy-iaw-16m",
                baud=LEGACY_INIT_BAUD,
                protocol="legacy-iaw",
                detail=f"legacy key-on code has no 0x55 sync: {wake.hex(' ')}",
                response=wake,
            )

        expected_checksum = sum(wake[:5]) & 0xFF
        checksum_note = (
            ""
            if wake[5] == expected_checksum
            else (
                f" (warning: key-on byte 6 is 0x{wake[5]:02X}, expected "
                f"0x{expected_checksum:02X} = sum of first five bytes)"
            )
        )

        time.sleep(LEGACY_AFTER_ISO_S)
        init_request = bytes.fromhex("0F AA CC")
        for index, byte in enumerate(init_request):
            connection.write(bytes([byte]))
            if index + 1 < len(init_request):
                time.sleep(LEGACY_INIT_GAP_S)

        # The ECU does not acknowledge the sequence. Leave enough time for
        # the mode change, discard any adapter residue, then change UART rate.
        time.sleep(0.150)
        port.reset_input_buffer()
        port.baudrate = comm_baud
        return InitResult(
            ok=True,
            method="legacy-iaw-16m",
            baud=comm_baud,
            protocol="legacy-iaw",
            handshake_complete=True,
            request=init_request,
            response=wake,
            detail=(
                f"received key-on code {wake.hex(' ')}{checksum_note}; sent "
                f"0F AA CC at 1200 baud and switched to {comm_baud} baud"
            ),
        )

    def _legacy_iaw_direct_init(
        self, connection: KLineConnection, *, comm_baud: int = LEGACY_COMM_BAUD
    ) -> InitResult:
        """Select direct one-byte diagnostics used by documented IAW-04K/P8."""
        if comm_baud <= 0:
            raise ValueError("legacy communication baud must be positive")
        port = connection.port
        port.break_condition = False
        port.reset_input_buffer()
        port.baudrate = comm_baud
        return InitResult(
            ok=True,
            method="legacy-iaw-direct",
            baud=comm_baud,
            protocol="legacy-iaw",
            handshake_complete=True,
            detail=f"selected direct legacy one-byte diagnostics at {comm_baud} baud",
        )

    @staticmethod
    def _request_start_communication(target: int, source: int, functional: bool) -> bytes:
        # Fast init's first message must have target + source and no extra
        # length byte.  C1 is functional addressing; 81 is physical.
        request = bytes([0xC1 if functional else 0x81, target, source, 0x81])
        return request + bytes([sum(request) & 0xFF])

    def _fast_init(
        self,
        connection: KLineConnection,
        *,
        target: int = ADDRESS_OBD,
        source: int = 0xF1,
        functional: bool = True,
        paced: bool = False,
        idle: float = W5_IDLE_S,
    ) -> InitResult:
        """Idle, send the 25/25 ms wake pattern, then validate 0xC1."""
        port = connection.port
        port.break_condition = False
        port.reset_input_buffer()
        time.sleep(idle)

        # Schedule the two edges against one clock.  Chaining two relative
        # sleeps lets scheduler delay accumulate and can move tWUP outside its
        # narrow 49..51 ms standard window.
        start = time.monotonic()
        port.break_condition = True
        time.sleep(max(0.0, start + FAST_LOW_S - time.monotonic()))
        port.break_condition = False
        time.sleep(max(0.0, start + FAST_TOTAL_S - time.monotonic()))

        request = self._request_start_communication(target, source, functional)
        if paced:
            connection.write(request)
        else:
            port.write(request)
            port.flush()
            if connection.echo:
                connection._consume_echo(request)

        reply = connection.read_frame(FAST_RESPONSE_TIMEOUT_S)
        if not reply:
            return InitResult(
                ok=False, method="fast", baud=self.baud, protocol="iso14230",
                detail="no answer to StartCommunication",
                request=request,
            )

        try:
            frame = decode_frame(reply)
        except ProtocolError as exc:
            return InitResult(
                ok=False, method="fast", baud=self.baud, protocol="iso14230",
                detail=f"invalid StartCommunication response: {exc}",
                request=request, response=reply,
            )

        if frame.is_negative:
            nrc = frame.nrc if frame.nrc is not None else 0
            return InitResult(
                ok=False, method="fast", baud=self.baud, protocol="iso14230",
                detail=f"StartCommunication rejected with NRC 0x{nrc:02X}",
                request=request, response=reply,
            )
        if frame.service != 0xC1 or len(frame.payload) < 3:
            return InitResult(
                ok=False, method="fast", baud=self.baud, protocol="iso14230",
                detail=(
                    "expected StartCommunication positive response C1 + two "
                    f"key bytes, got {frame.payload.hex(' ') or 'empty payload'}"
                ),
                request=request, response=reply,
            )
        if frame.target is not None and frame.target != source:
            return InitResult(
                ok=False, method="fast", baud=self.baud, protocol="iso14230",
                detail=(
                    f"StartCommunication response targets 0x{frame.target:02X}, "
                    f"not tester 0x{source:02X}"
                ),
                request=request, response=reply,
            )

        keys = (frame.payload[1], frame.payload[2])
        protocol = keyword_protocol(*keys)
        if protocol != "iso14230":
            return InitResult(
                ok=False, method="fast", key_bytes=keys, baud=self.baud,
                protocol=protocol,
                detail=(
                    f"ECU selected {protocol} with keywords {keys[0]:02X} "
                    f"{keys[1]:02X}; this workstation speaks KWP2000"
                ),
                request=request, response=reply,
            )
        return InitResult(
            ok=True,
            method="fast",
            key_bytes=keys,
            baud=self.baud,
            protocol=protocol,
            handshake_complete=True,
            detail=f"validated StartCommunication response: {reply.hex(' ')}",
            request=request,
            response=reply,
        )

    def _slow_init(self, connection: KLineConnection, address: int, *,
                   bit_time: float = SLOW_BIT_S, idle: float = W5_IDLE_S,
                   sync_timeout: float = SLOW_SYNC_TIMEOUT_S,
                   allow_iso9141: bool = False) -> InitResult:
        """Bit-bang the address at 5 baud and validate every handshake byte."""
        port = connection.port
        port.break_condition = False
        port.reset_input_buffer()
        time.sleep(idle)

        # Start bit (low), 8 data bits LSB first, stop bit (high).
        pattern = [0] + [(address >> i) & 1 for i in range(8)] + [1]
        start = time.monotonic()
        for index, bit in enumerate(pattern):
            port.break_condition = bit == 0
            # Absolute scheduling: sleep() drift would break the 200 ms budget.
            target = start + (index + 1) * bit_time
            while True:
                remaining = target - time.monotonic()
                if remaining <= 0:
                    break
                time.sleep(min(remaining, 0.005))
        port.break_condition = False

        if allow_iso9141:
            port.reset_input_buffer()  # bit-banged break edges can leave junk
        sync = b""
        deadline = time.monotonic() + sync_timeout
        while time.monotonic() < deadline and len(sync) < 3:
            chunk = port.read(3 - len(sync))
            if chunk:
                sync += chunk
        if len(sync) < 3 or sync[0] != 0x55:
            return InitResult(
                ok=False, method="slow", baud=self.baud,
                detail=f"no 0x55 sync (got {sync.hex(' ') or 'nothing'})",
            )

        kw1, kw2 = sync[1], sync[2]
        protocol = keyword_protocol(kw1, kw2)
        inverted_kw2 = bytes([(~kw2) & 0xFF])
        time.sleep(W4_REPLY_S)
        port.write(inverted_kw2)
        port.flush()
        if connection.echo:
            echoed = port.read(1)
            if echoed and echoed != inverted_kw2:
                return InitResult(
                    ok=False, method="slow", key_bytes=(kw1, kw2),
                    baud=self.baud, protocol=protocol,
                    detail=(
                        f"inverted-key echo mismatch: sent {inverted_kw2.hex()}, "
                        f"got {echoed.hex()}"
                    ),
                )

        confirm = port.read(1)
        expected = (~address) & 0xFF
        if not confirm or confirm[0] != expected:
            return InitResult(
                ok=False,
                method="slow",
                key_bytes=(kw1, kw2),
                baud=self.baud,
                protocol=protocol,
                detail=(
                    f"keybytes {kw1:02X} {kw2:02X}, address echo "
                    f"{confirm.hex() or 'none'} (expected {expected:02X})"
                ),
            )
        if protocol != "iso14230" and not (allow_iso9141 and (kw1, kw2) in _ISO9141_KEYWORDS):
            return InitResult(
                ok=False,
                method="slow",
                key_bytes=(kw1, kw2),
                baud=self.baud,
                protocol=protocol,
                detail=(
                    f"valid {protocol} 5-baud handshake ({kw1:02X} {kw2:02X}), "
                    "but this workstation's message layer is KWP2000/ISO 14230"
                ),
            )
        return InitResult(
            ok=True,
            method="slow",
            key_bytes=(kw1, kw2),
            baud=self.baud,
            protocol=protocol,
            handshake_complete=True,
            detail=(
                f"validated 5-baud handshake: keybytes {kw1:02X} {kw2:02X}, "
                f"address complement {confirm.hex()}"
            ),
        )

    # -- discovery --------------------------------------------------------
    @staticmethod
    def list_ports() -> list[dict]:
        """Enumerate candidate serial adapters, newest FTDI first."""
        try:
            from serial.tools import list_ports
        except ImportError:
            return []
        found = []
        for port in list_ports.comports():
            found.append(
                {
                    "device": port.device,
                    "description": port.description,
                    "manufacturer": port.manufacturer or "",
                    "serial_number": port.serial_number or "",
                    "vid": port.vid,
                    "pid": port.pid,
                    "likely_kline": bool(
                        port.manufacturer and "FTDI" in port.manufacturer.upper()
                    ),
                }
            )
        found.sort(key=lambda p: not p["likely_kline"])
        return found
