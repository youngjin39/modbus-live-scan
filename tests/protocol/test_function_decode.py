import ast
import inspect

import pytest

from modbus_live_scan.protocol import function_decode
from modbus_live_scan.protocol.adu import decode_adu
from modbus_live_scan.protocol.crc import crc_bytes
from modbus_live_scan.protocol.function_decode import (
    ExceptionPayload,
    FunctionDecodeStatus,
    FunctionShape,
    MessageRole,
    ModbusTable,
    RawPayload,
    ReadBitsResponsePayload,
    ReadRegistersResponsePayload,
    ReadRequestPayload,
    WriteMultipleRequestPayload,
    WriteMultipleResponsePayload,
    WriteSinglePayload,
    decode_function,
)


def _frame(payload_before_crc: bytes) -> bytes:
    return payload_before_crc + crc_bytes(payload_before_crc)


def _decode(payload_before_crc: bytes, role: MessageRole):
    return decode_function(decode_adu(_frame(payload_before_crc)), role)


@pytest.mark.parametrize(
    ("function_code", "expected_table"),
    [
        (0x01, ModbusTable.COILS),
        (0x02, ModbusTable.DISCRETE_INPUTS),
        (0x03, ModbusTable.HOLDING_REGISTERS),
        (0x04, ModbusTable.INPUT_REGISTERS),
    ],
)
def test_read_request_shapes_expose_table_start_address_and_quantity(
    function_code: int,
    expected_table: ModbusTable,
):
    result = _decode(bytes([0x11, function_code, 0x00, 0x6B, 0x00, 0x03]), MessageRole.REQUEST)

    assert (
        result.status,
        result.shape,
        result.payload,
        result.diagnostics,
    ) == (
        FunctionDecodeStatus.DECODED,
        FunctionShape.READ_REQUEST,
        ReadRequestPayload(
            table=expected_table,
            start_address=0x006B,
            quantity=3,
        ),
        (),
    )


@pytest.mark.parametrize(
    ("function_code", "expected_table"),
    [
        (0x01, ModbusTable.COILS),
        (0x02, ModbusTable.DISCRETE_INPUTS),
    ],
)
def test_read_bit_response_shapes_expose_packed_bytes_and_counts(
    function_code: int,
    expected_table: ModbusTable,
):
    result = _decode(bytes([0x11, function_code, 0x02, 0xCD, 0x01]), MessageRole.RESPONSE)

    assert result.payload == ReadBitsResponsePayload(
        table=expected_table,
        byte_count=2,
        bit_count=16,
        packed_bits=bytes.fromhex("CD 01"),
    )


@pytest.mark.parametrize(
    ("function_code", "expected_table"),
    [
        (0x03, ModbusTable.HOLDING_REGISTERS),
        (0x04, ModbusTable.INPUT_REGISTERS),
    ],
)
def test_read_register_response_shapes_expose_register_values(
    function_code: int,
    expected_table: ModbusTable,
):
    result = _decode(
        bytes([0x11, function_code, 0x04, 0x00, 0x0A, 0x01, 0x02]),
        MessageRole.RESPONSE,
    )

    assert (
        result.status,
        result.shape,
        result.payload,
    ) == (
        FunctionDecodeStatus.DECODED,
        FunctionShape.READ_REGISTERS_RESPONSE,
        ReadRegistersResponsePayload(
            table=expected_table,
            byte_count=4,
            registers=(0x000A, 0x0102),
        ),
    )


@pytest.mark.parametrize(
    ("payload_before_crc", "expected_diagnostic"),
    [
        (bytes.fromhex("11 03 04 00 0A"), "byte_count_mismatch"),
        (bytes.fromhex("11 04 03 00 0A 01"), "odd_register_byte_count"),
    ],
)
def test_read_register_response_rejects_mismatched_or_odd_byte_counts(
    payload_before_crc: bytes,
    expected_diagnostic: str,
):
    result = _decode(payload_before_crc, MessageRole.RESPONSE)

    assert (result.status, expected_diagnostic in result.diagnostics) == (
        FunctionDecodeStatus.MALFORMED,
        True,
    )


@pytest.mark.parametrize("role", [MessageRole.REQUEST, MessageRole.RESPONSE])
def test_write_single_coil_shapes_expose_target_address_and_official_value(role: MessageRole):
    result = _decode(bytes.fromhex("11 05 00 13 FF 00"), role)

    assert result.payload == WriteSinglePayload(
        table=ModbusTable.COILS,
        address=0x0013,
        value=0xFF00,
        coil_state=True,
    )


@pytest.mark.parametrize("role", [MessageRole.REQUEST, MessageRole.RESPONSE])
def test_write_single_register_shapes_expose_target_address_and_value(role: MessageRole):
    result = _decode(bytes.fromhex("11 06 00 2A 12 34"), role)

    assert result.payload == WriteSinglePayload(
        table=ModbusTable.HOLDING_REGISTERS,
        address=0x002A,
        value=0x1234,
        coil_state=None,
    )


def test_write_single_coil_diagnoses_invalid_coil_value_without_crashing():
    result = _decode(bytes.fromhex("11 05 00 13 12 34"), MessageRole.REQUEST)

    assert (
        result.status,
        result.payload,
        "invalid_coil_value" in result.diagnostics,
    ) == (
        FunctionDecodeStatus.MALFORMED,
        WriteSinglePayload(
            table=ModbusTable.COILS,
            address=0x0013,
            value=0x1234,
            coil_state=None,
        ),
        True,
    )


def test_write_multiple_coils_request_exposes_range_counts_and_raw_value_bytes():
    result = _decode(bytes.fromhex("11 0F 00 13 00 0A 02 CD 01"), MessageRole.REQUEST)

    assert result.payload == WriteMultipleRequestPayload(
        table=ModbusTable.COILS,
        start_address=0x0013,
        quantity=10,
        byte_count=2,
        raw_values=bytes.fromhex("CD 01"),
        registers=(),
    )


def test_write_multiple_registers_request_exposes_register_values():
    result = _decode(bytes.fromhex("11 10 00 01 00 02 04 00 0A 01 02"), MessageRole.REQUEST)

    assert result.payload == WriteMultipleRequestPayload(
        table=ModbusTable.HOLDING_REGISTERS,
        start_address=0x0001,
        quantity=2,
        byte_count=4,
        raw_values=bytes.fromhex("00 0A 01 02"),
        registers=(0x000A, 0x0102),
    )


@pytest.mark.parametrize(
    "payload_before_crc",
    [
        bytes.fromhex("11 0F 00 13 00 0A 01 CD"),
        bytes.fromhex("11 10 00 01 00 02 02 00 0A"),
    ],
)
def test_write_multiple_request_diagnoses_byte_count_mismatch(payload_before_crc: bytes):
    result = _decode(payload_before_crc, MessageRole.REQUEST)

    assert (result.status, "byte_count_mismatch" in result.diagnostics) == (
        FunctionDecodeStatus.MALFORMED,
        True,
    )


@pytest.mark.parametrize("function_code", [0x0F, 0x10])
def test_write_multiple_response_shapes_expose_start_address_and_quantity(function_code: int):
    result = _decode(
        bytes([0x11, function_code, 0x00, 0x13, 0x00, 0x0A]),
        MessageRole.RESPONSE,
    )

    assert result.payload == WriteMultipleResponsePayload(
        start_address=0x0013,
        quantity=10,
    )


def test_exception_responses_expose_base_function_code_and_exception_code():
    result = _decode(bytes.fromhex("11 83 02"), MessageRole.RESPONSE)

    assert (
        result.status,
        result.shape,
        result.payload,
    ) == (
        FunctionDecodeStatus.DECODED,
        FunctionShape.EXCEPTION_RESPONSE,
        ExceptionPayload(base_function_code=0x03, exception_code=0x02),
    )


@pytest.mark.parametrize(
    ("payload_before_crc", "expected_status", "expected_diagnostic"),
    [
        (bytes.fromhex("11 07 12"), FunctionDecodeStatus.UNSUPPORTED, "unsupported_function_code"),
        (bytes.fromhex("11 41 01 02"), FunctionDecodeStatus.UNKNOWN, "unknown_function_code"),
    ],
)
def test_unsupported_or_unknown_valid_adu_remains_loggable(
    payload_before_crc: bytes,
    expected_status: FunctionDecodeStatus,
    expected_diagnostic: str,
):
    result = _decode(payload_before_crc, MessageRole.REQUEST)

    assert (
        result.status,
        result.payload,
        expected_diagnostic in result.diagnostics,
    ) == (
        expected_status,
        RawPayload(data=decode_adu(_frame(payload_before_crc)).data),
        True,
    )


def test_invalid_adu_produces_invalid_adu_diagnostic_not_semantic_decode():
    frame = bytearray(_frame(bytes.fromhex("11 03 02 00 0A")))
    frame[-1] ^= 0x01

    result = decode_function(decode_adu(bytes(frame)), MessageRole.RESPONSE)

    assert (
        result.status,
        result.shape,
        result.payload,
        result.diagnostics,
    ) == (
        FunctionDecodeStatus.INVALID_ADU,
        FunctionShape.RAW,
        None,
        ("invalid_adu", "crc_error"),
    )


def test_function_decode_module_has_no_ui_serial_or_storage_imports():
    tree = ast.parse(inspect.getsource(function_decode))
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


@pytest.mark.parametrize(
    ("payload_before_crc", "diagnostic"),
    [
        (bytes.fromhex("010300000000"), "quantity_out_of_range"),
        (bytes.fromhex("01030000007E"), "quantity_out_of_range"),
        (bytes.fromhex("0101000007D1"), "quantity_out_of_range"),
        (bytes.fromhex("01032000FFFF"), "quantity_out_of_range"),
        (bytes.fromhex("0103FFFF0002"), "address_range_overflow"),
        (bytes.fromhex("0102FFF00020"), "address_range_overflow"),
    ],
)
def test_read_request_outside_modbus_quantity_or_address_limits_is_malformed(
    payload_before_crc,
    diagnostic,
):
    decoded = _decode(payload_before_crc, MessageRole.REQUEST)

    assert (decoded.status, diagnostic in decoded.diagnostics) == (
        FunctionDecodeStatus.MALFORMED,
        True,
    )


@pytest.mark.parametrize(
    "payload_before_crc",
    [
        bytes.fromhex("0103000A007D"),
        bytes.fromhex("0101000007D0"),
        bytes.fromhex("0103FFFF0001"),
    ],
)
def test_read_request_at_modbus_limits_stays_decoded(payload_before_crc):
    assert _decode(payload_before_crc, MessageRole.REQUEST).status == (
        FunctionDecodeStatus.DECODED
    )


@pytest.mark.parametrize(
    ("payload_before_crc", "role"),
    [
        (bytes.fromhex("0110FFFF00020400010002"), MessageRole.REQUEST),
        (bytes.fromhex("0110FFFF0002"), MessageRole.RESPONSE),
        (bytes.fromhex("010F000000000100"), MessageRole.REQUEST),
        (bytes.fromhex("01100000007C"), MessageRole.RESPONSE),
    ],
)
def test_write_multiple_outside_modbus_limits_is_malformed(payload_before_crc, role):
    assert _decode(payload_before_crc, role).status == FunctionDecodeStatus.MALFORMED
