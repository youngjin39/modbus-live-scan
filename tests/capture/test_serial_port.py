import sys
import types

import pytest

from modbus_live_scan.capture import serial_port
from modbus_live_scan.capture.serial_port import open_rx_serial_port


class _FakePySerial:
    instances: list["_FakePySerial"] = []

    def __init__(self) -> None:
        self.events: list[tuple[str, object]] = []
        self.write_calls = 0
        _FakePySerial.instances.append(self)

    def __setattr__(self, name, value):
        if name not in {"events", "write_calls"}:
            self.events.append((name, value))
        object.__setattr__(self, name, value)

    def open(self) -> None:
        self.events.append(("open", None))

    def read(self, size: int) -> bytes:
        return b"\x01" * min(size, 2)

    def close(self) -> None:
        self.events.append(("close", None))

    def write(self, _data: bytes) -> int:
        self.write_calls += 1
        raise AssertionError("capture must stay RX-only")


@pytest.fixture
def fake_pyserial(monkeypatch):
    _FakePySerial.instances = []
    module = types.ModuleType("serial")
    module.Serial = _FakePySerial
    monkeypatch.setitem(sys.modules, "serial", module)
    return _FakePySerial


def test_open_rx_serial_port_deasserts_rts_and_dtr_before_open(fake_pyserial):
    port = open_rx_serial_port(
        port="COM7",
        baudrate=19200,
        bytesize=8,
        parity="E",
        stopbits=1.0,
        timeout=0.1,
    )
    handle = fake_pyserial.instances[0]
    names = [name for name, _value in handle.events]
    settings = dict(handle.events)

    assert (
        settings["port"],
        settings["baudrate"],
        settings["bytesize"],
        settings["parity"],
        settings["stopbits"],
        settings["rts"],
        settings["dtr"],
        names.index("rts") < names.index("open"),
        names.index("dtr") < names.index("open"),
        port.read(8),
    ) == ("COM7", 19200, 8, "E", 1, False, False, True, True, b"\x01\x01")


def test_open_rx_serial_port_exposes_only_read_and_close(fake_pyserial):
    port = open_rx_serial_port(
        port="COM7",
        baudrate=9600,
        bytesize=8,
        parity="E",
        stopbits=1.0,
        timeout=0.1,
    )
    port.close()

    public = {name for name in dir(port) if not name.startswith("_")}
    handle = fake_pyserial.instances[0]
    assert (public, handle.events[-1], handle.write_calls) == (
        {"read", "close"},
        ("close", None),
        0,
    )


def test_open_rx_serial_port_requires_a_selected_port(fake_pyserial):
    with pytest.raises(ValueError, match="COM port"):
        open_rx_serial_port(
            port=None,
            baudrate=9600,
            bytesize=8,
            parity="E",
            stopbits=1.0,
            timeout=0.1,
        )
    assert fake_pyserial.instances == []


def test_serial_port_module_source_has_no_write_calls():
    source = open(serial_port.__file__, encoding="utf-8").read()
    assert (".write(" in source, "send" in source.lower()) == (False, False)


@pytest.mark.parametrize(
    ("baudrate", "parity", "expected"),
    [(9600, "E", 0.0017), (1200, "N", 0.0125), (115200, "E", 0.001)],
)
def test_open_rx_serial_port_returns_reads_at_the_end_of_each_burst(
    fake_pyserial,
    baudrate,
    parity,
    expected,
):
    open_rx_serial_port(
        port="COM7",
        baudrate=baudrate,
        bytesize=8,
        parity=parity,
        stopbits=1.0,
        timeout=0.1,
    )
    handle = fake_pyserial.instances[0]
    names = [name for name, _value in handle.events]

    assert (
        round(dict(handle.events)["inter_byte_timeout"], 4),
        names.index("inter_byte_timeout") < names.index("open"),
    ) == (expected, True)
