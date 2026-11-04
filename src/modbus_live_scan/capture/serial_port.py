"""Receive-only pyserial adapter for passive live capture."""

from __future__ import annotations

from typing import Any

_FIXED_TIMING_BAUD_THRESHOLD = 19200
_MIN_INTER_BYTE_TIMEOUT_SECONDS = 0.001


class RxOnlySerialPort:
    """Expose only read and close from an opened pyserial port."""

    __slots__ = ("_handle",)

    def __init__(self, handle: Any) -> None:
        self._handle = handle

    def read(self, size: int) -> bytes:
        return bytes(self._handle.read(size))

    def close(self) -> None:
        self._handle.close()


def open_rx_serial_port(
    *,
    port: str | None,
    baudrate: int,
    bytesize: int,
    parity: str,
    stopbits: float,
    timeout: float,
) -> RxOnlySerialPort:
    """Open a COM port for passive receive with RTS and DTR deasserted.

    RS-485 adapters that switch their line driver from RTS must stay in receive
    mode, so both control lines are set before the port opens.
    """
    if not port:
        msg = "COM port is not selected"
        raise ValueError(msg)

    import serial as pyserial

    handle = pyserial.Serial()
    handle.port = port
    handle.baudrate = baudrate
    handle.bytesize = bytesize
    handle.parity = parity
    handle.stopbits = 1.5 if stopbits == 1.5 else int(stopbits)
    handle.timeout = timeout
    handle.inter_byte_timeout = _inter_byte_timeout_seconds(baudrate, bytesize, parity, stopbits)
    handle.rts = False
    handle.dtr = False
    handle.open()
    return RxOnlySerialPort(handle)


def _inter_byte_timeout_seconds(
    baudrate: int,
    bytesize: int,
    parity: str,
    stopbits: float,
) -> float:
    """Return a read as soon as the line is quiet for t1.5, so its time marks the last byte.

    Windows serial timeouts have 1 ms resolution, which is also the floor here.
    """
    if baudrate > _FIXED_TIMING_BAUD_THRESHOLD:
        return _MIN_INTER_BYTE_TIMEOUT_SECONDS
    bits = 1 + bytesize + (0 if parity.upper() == "N" else 1) + stopbits
    return max(_MIN_INTER_BYTE_TIMEOUT_SECONDS, 1.5 * bits / baudrate)


__all__ = ["RxOnlySerialPort", "open_rx_serial_port"]
