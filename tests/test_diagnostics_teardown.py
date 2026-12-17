"""Regression tests for DiagnosticsService disconnect teardown safety."""
from __future__ import annotations

from types import SimpleNamespace

from guzzionboard.catalog import load_catalog
from guzzionboard.diagnostics import DiagnosticsService


class _FailingConnection:
    def __init__(self, *, fail: bool = False) -> None:
        self.is_open = True
        self.closed = False
        self._fail = fail

    def close(self) -> None:
        self.closed = True
        if self._fail:
            raise OSError("USB adapter unplugged")
        self.is_open = False


class _RecordingLog:
    def __init__(self) -> None:
        self.events: list[tuple[str, dict]] = []

    def action(self, name: str, payload: dict) -> None:
        self.events.append((name, payload))


def test_disconnect_clears_state_and_gate_even_when_connection_close_raises():
    ecu = load_catalog().ecu("5am")
    gate = SimpleNamespace(state=SimpleNamespace(ecu_hardware="IAW5AMHW610"))
    log = _RecordingLog()
    svc = DiagnosticsService(ecu, object(), gate, log=log)
    conn = _FailingConnection(fail=True)
    svc.connection = conn
    svc.session = SimpleNamespace(close=lambda: None)
    svc.identity = {"drawing": "TEST"}

    assert svc.connected is True
    svc.disconnect()
    assert conn.closed is True
    assert svc.session is None
    assert svc.connection is None
    assert svc.identity is None
    assert svc.connected is False
    assert gate.state.ecu_hardware == ""
    assert log.events == [("disconnect", {"close_error": "USB adapter unplugged"})]


def test_disconnect_clears_state_when_session_and_connection_close_cleanly():
    ecu = load_catalog().ecu("5am")
    gate = SimpleNamespace(state=SimpleNamespace(ecu_hardware="IAW5AMHW610"))
    log = _RecordingLog()
    svc = DiagnosticsService(ecu, object(), gate, log=log)
    conn = _FailingConnection(fail=False)
    closed: list[bool] = []
    svc.connection = conn
    svc.session = SimpleNamespace(close=lambda: closed.append(True))
    svc.identity = {"drawing": "TEST"}

    svc.disconnect()
    assert closed == [True]
    assert conn.closed is True
    assert svc.connected is False
    assert gate.state.ecu_hardware == ""
    assert log.events == [("disconnect", {})]
