"""Modbus RTU protocol constants used by the passive observer."""

from __future__ import annotations

from dataclasses import dataclass

MODBUS_RTU_MAX_ADU_LENGTH = 256
MODBUS_BROADCAST_ADDRESS = 0
MODBUS_SLAVE_ADDRESS_MIN = 1
MODBUS_SLAVE_ADDRESS_MAX = 247
MODBUS_RESERVED_ADDRESS_MIN = 248


@dataclass(frozen=True, slots=True)
class SerialProfile:
    baud_rate: int
    data_bits: int
    parity: str
    stop_bits: int


DEFAULT_SERIAL_PROFILE = SerialProfile(
    baud_rate=9600,
    data_bits=8,
    parity="E",
    stop_bits=1,
)
