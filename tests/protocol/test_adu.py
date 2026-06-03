import ast
import inspect

import pytest

from modbus_live_scan.protocol import adu
from modbus_live_scan.protocol.adu import (
    AddressClass,
    AduStatus,
    FunctionCodeStatus,
    decode_adu,
)
from modbus_live_scan.protocol.constants import MODBUS_RTU_MAX_ADU_LENGTH
from modbus_live_scan.protocol.crc import crc_bytes


def _frame(payload_before_crc: bytes) -> bytes:
    return payload_before_crc + crc_bytes(payload_before_crc)


def test_valid_adu_extracts_shape_fields_and_crc_field():
    payload_before_crc = bytes.fromhex("11 03 02 00 0A")
    frame = _frame(payload_before_crc)

    shape = decode_adu(frame)

    assert (
        shape.status,
        shape.crc_valid,
        shape.raw_frame,
        shape.payload_before_crc,
        shape.crc,
        shape.slave_address,
        shape.address_class,
        shape.function_code,
        shape.base_function_code,
        shape.pdu,
        shape.data,
    ) == (
        AduStatus.VALID,
        True,
        frame,
        payload_before_crc,
        frame[-2:],
        0x11,
        AddressClass.SLAVE,
        0x03,
        0x03,
        bytes.fromhex("03 02 00 0A"),
        bytes.fromhex("02 00 0A"),
    )


def test_invalid_crc_returns_crc_error_without_raising():
    frame = bytearray(_frame(bytes.fromhex("01 03 02 00 0A")))
    frame[-1] ^= 0x01

    shape = decode_adu(bytes(frame))

    assert (
        shape.status,
        shape.crc_valid,
        shape.slave_address,
        shape.function_code,
        shape.pdu,
    ) == (AduStatus.CRC_ERROR, False, 0x01, 0x03, bytes.fromhex("03 02 00 0A"))


@pytest.mark.parametrize("frame", [b"", b"\x01", b"\x01\x03", b"\x01\x03\x00"])
def test_too_short_adu_returns_too_short_status(frame: bytes):
    shape = decode_adu(frame)

    assert (shape.status, shape.crc_valid, shape.raw_frame, shape.crc) == (
        AduStatus.TOO_SHORT,
        False,
        frame,
        b"",
    )


def test_overlength_adu_returns_overlength_status_without_raising():
    frame = bytes([0x01, 0x03]) + (b"\x00" * (MODBUS_RTU_MAX_ADU_LENGTH - 1))

    shape = decode_adu(frame)

    assert (
        shape.status,
        shape.crc_valid,
        shape.raw_frame,
        shape.slave_address,
        shape.function_code,
    ) == (AduStatus.OVERLENGTH, False, frame, 0x01, 0x03)


@pytest.mark.parametrize(
    ("slave_address", "expected_class", "expected_mappable"),
    [
        (0, AddressClass.BROADCAST, False),
        (1, AddressClass.SLAVE, True),
        (247, AddressClass.SLAVE, True),
        (248, AddressClass.RESERVED, False),
        (255, AddressClass.RESERVED, False),
    ],
)
def test_address_classification_identifies_broadcast_slave_and_reserved_addresses(
    slave_address: int,
    expected_class: AddressClass,
    expected_mappable: bool,
):
    shape = decode_adu(_frame(bytes([slave_address, 0x03, 0x00])))

    assert (shape.address_class, shape.is_mappable_address) == (
        expected_class,
        expected_mappable,
    )


def test_exception_response_function_code_high_bit_is_surfaced():
    shape = decode_adu(_frame(bytes.fromhex("11 83 02")))

    assert (
        shape.status,
        shape.function_code,
        shape.base_function_code,
        shape.is_exception_response,
        shape.function_code_status,
        shape.data,
    ) == (
        AduStatus.VALID,
        0x83,
        0x03,
        True,
        FunctionCodeStatus.KNOWN,
        b"\x02",
    )


def test_unknown_crc_valid_function_code_remains_loggable_shape():
    shape = decode_adu(_frame(bytes.fromhex("11 41 01 02")))

    assert (
        shape.status,
        shape.crc_valid,
        shape.function_code,
        shape.base_function_code,
        shape.function_code_status,
        shape.pdu,
        shape.data,
    ) == (
        AduStatus.VALID,
        True,
        0x41,
        0x41,
        FunctionCodeStatus.UNKNOWN,
        bytes.fromhex("41 01 02"),
        bytes.fromhex("01 02"),
    )


def test_adu_module_has_no_ui_serial_or_storage_imports():
    tree = ast.parse(inspect.getsource(adu))
    imported_roots = {
        alias.name.split(".", maxsplit=1)[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    imported_roots.update(
        node.module.split(".", maxsplit=1)[0]
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    )

    assert imported_roots.isdisjoint({"PySide6", "serial", "sqlite3"})
