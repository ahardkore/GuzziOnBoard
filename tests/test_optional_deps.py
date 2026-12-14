"""Optional dependencies stay optional, and fail like a sentence.

``pyserial`` and ``python-can`` are extras: the catalog, the protocol decoders
and most of the API work without them. The transport factories import their
backend lazily for exactly that reason, so this module checks that the factory
is callable with neither backend installed and that a bad device produces a
message, not a traceback from inside a dependency.
"""
from __future__ import annotations

import sys

import pytest

from guzzionboard.transports import TransportError, kline_transport


def test_the_kline_factory_does_not_import_pyserial_at_module_import():
    """Importing the transports package must not drag in serial support."""
    import guzzionboard.transports as transports

    assert callable(transports.kline_transport)
    # `serial` may already be imported by another test; what matters is that
    # the factory exists without it and that the module does not import it at
    # the top level (it would then be in sys.modules as a side effect of the
    # package import itself).
    source = (transports.__file__ and open(transports.__file__, encoding="utf-8").read()) or ""
    assert "import serial" not in source


def test_a_device_that_cannot_be_opened_says_which_device():
    pytest.importorskip("serial", reason="Device-open behavior requires optional pyserial")
    with pytest.raises(TransportError, match="cannot open"):
        kline_transport(device="/dev/guzzionboard-does-not-exist").open()


def test_a_missing_backend_is_reported_as_unavailable_not_as_a_crash(monkeypatch):
    """With pyserial absent, opening says so instead of raising ImportError."""
    import builtins

    from guzzionboard.transports import TransportUnavailable
    from guzzionboard.transports import kline as kline_module

    real_import = builtins.__import__

    def no_serial(name, *args, **kwargs):
        if name == "serial":
            raise ImportError("No module named 'serial'")
        return real_import(name, *args, **kwargs)

    monkeypatch.delitem(sys.modules, "serial", raising=False)
    monkeypatch.setattr(builtins, "__import__", no_serial)
    transport = kline_module.KLineTransport(device="/dev/null")
    with pytest.raises(TransportUnavailable):
        transport.open()
