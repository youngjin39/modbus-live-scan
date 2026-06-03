"""CRC-16 helpers for Modbus RTU frames."""

from __future__ import annotations

CRC_INITIAL_VALUE = 0xFFFF
CRC_POLYNOMIAL = 0xA001
MIN_RTU_FRAME_LENGTH = 4

type BytesLike = bytes | bytearray | memoryview


def compute_crc(data: BytesLike) -> int:
    """Return the Modbus RTU CRC-16/A001 value for bytes before the CRC field."""
    crc = CRC_INITIAL_VALUE

    for byte in bytes(data):
        crc ^= byte
        for _ in range(8):
            if crc & 0x0001:
                crc = (crc >> 1) ^ CRC_POLYNOMIAL
            else:
                crc >>= 1
            crc &= 0xFFFF

    return crc


def crc_bytes(data: BytesLike) -> bytes:
    """Return the RTU CRC field in on-wire little-endian byte order."""
    return compute_crc(data).to_bytes(2, byteorder="little")


def frame_has_valid_crc(frame: BytesLike) -> bool:
    """Return whether a complete RTU frame has a valid trailing CRC field."""
    frame_bytes = bytes(frame)
    if len(frame_bytes) < MIN_RTU_FRAME_LENGTH:
        return False

    payload = frame_bytes[:-2]
    expected_crc = int.from_bytes(frame_bytes[-2:], byteorder="little")
    return compute_crc(payload) == expected_crc
