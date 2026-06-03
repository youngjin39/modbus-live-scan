"""Modbus RTU ADU/PDU shape decoding."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from modbus_live_scan.protocol.constants import (
    MODBUS_BROADCAST_ADDRESS,
    MODBUS_RESERVED_ADDRESS_MIN,
    MODBUS_RTU_MAX_ADU_LENGTH,
    MODBUS_SLAVE_ADDRESS_MAX,
    MODBUS_SLAVE_ADDRESS_MIN,
)
from modbus_live_scan.protocol.crc import MIN_RTU_FRAME_LENGTH, frame_has_valid_crc

type BytesLike = bytes | bytearray | memoryview

KNOWN_FUNCTION_CODES = frozenset(
    {
        0x01,
        0x02,
        0x03,
        0x04,
        0x05,
        0x06,
        0x07,
        0x08,
        0x0B,
        0x0C,
        0x0F,
        0x10,
        0x11,
        0x14,
        0x15,
        0x16,
        0x17,
        0x18,
        0x2B,
    }
)


class AduStatus(StrEnum):
    VALID = "valid"
    CRC_ERROR = "crc_error"
    TOO_SHORT = "too_short"
    OVERLENGTH = "overlength"


class AddressClass(StrEnum):
    BROADCAST = "broadcast"
    SLAVE = "slave"
    RESERVED = "reserved"


class FunctionCodeStatus(StrEnum):
    KNOWN = "known"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class AduShape:
    raw_frame: bytes
    payload_before_crc: bytes
    crc: bytes
    status: AduStatus
    crc_valid: bool
    slave_address: int | None
    address_class: AddressClass | None
    is_mappable_address: bool
    function_code: int | None
    base_function_code: int | None
    function_code_status: FunctionCodeStatus | None
    is_exception_response: bool
    pdu: bytes
    data: bytes


def decode_adu(frame: BytesLike) -> AduShape:
    frame_bytes = bytes(frame)

    if len(frame_bytes) < MIN_RTU_FRAME_LENGTH:
        return _build_shape(
            raw_frame=frame_bytes,
            payload_before_crc=frame_bytes,
            crc=b"",
            status=AduStatus.TOO_SHORT,
            crc_valid=False,
        )

    if len(frame_bytes) > MODBUS_RTU_MAX_ADU_LENGTH:
        return _build_shape(
            raw_frame=frame_bytes,
            payload_before_crc=frame_bytes[:-2],
            crc=frame_bytes[-2:],
            status=AduStatus.OVERLENGTH,
            crc_valid=False,
        )

    payload_before_crc = frame_bytes[:-2]
    crc = frame_bytes[-2:]
    crc_valid = frame_has_valid_crc(frame_bytes)
    status = AduStatus.VALID if crc_valid else AduStatus.CRC_ERROR

    return _build_shape(
        raw_frame=frame_bytes,
        payload_before_crc=payload_before_crc,
        crc=crc,
        status=status,
        crc_valid=crc_valid,
    )


def _build_shape(
    *,
    raw_frame: bytes,
    payload_before_crc: bytes,
    crc: bytes,
    status: AduStatus,
    crc_valid: bool,
) -> AduShape:
    slave_address = payload_before_crc[0] if payload_before_crc else None
    function_code = payload_before_crc[1] if len(payload_before_crc) >= 2 else None
    address_class = _classify_address(slave_address)
    is_exception_response = _is_exception_response(function_code)
    base_function_code = _base_function_code(function_code, is_exception_response)

    return AduShape(
        raw_frame=raw_frame,
        payload_before_crc=payload_before_crc,
        crc=crc,
        status=status,
        crc_valid=crc_valid,
        slave_address=slave_address,
        address_class=address_class,
        is_mappable_address=address_class == AddressClass.SLAVE,
        function_code=function_code,
        base_function_code=base_function_code,
        function_code_status=_function_code_status(base_function_code),
        is_exception_response=is_exception_response,
        pdu=payload_before_crc[1:],
        data=payload_before_crc[2:],
    )


def _classify_address(slave_address: int | None) -> AddressClass | None:
    if slave_address is None:
        return None
    if slave_address == MODBUS_BROADCAST_ADDRESS:
        return AddressClass.BROADCAST
    if MODBUS_SLAVE_ADDRESS_MIN <= slave_address <= MODBUS_SLAVE_ADDRESS_MAX:
        return AddressClass.SLAVE
    if slave_address >= MODBUS_RESERVED_ADDRESS_MIN:
        return AddressClass.RESERVED
    return None


def _is_exception_response(function_code: int | None) -> bool:
    return function_code is not None and bool(function_code & 0x80)


def _base_function_code(
    function_code: int | None,
    is_exception_response: bool,
) -> int | None:
    if function_code is None:
        return None
    if is_exception_response:
        return function_code & 0x7F
    return function_code


def _function_code_status(base_function_code: int | None) -> FunctionCodeStatus | None:
    if base_function_code is None:
        return None
    if base_function_code in KNOWN_FUNCTION_CODES:
        return FunctionCodeStatus.KNOWN
    return FunctionCodeStatus.UNKNOWN


__all__ = [
    "AddressClass",
    "AduShape",
    "AduStatus",
    "FunctionCodeStatus",
    "decode_adu",
]
