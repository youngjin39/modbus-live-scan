"""Semantic decoders for supported Modbus public function shapes."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from modbus_live_scan.protocol.adu import (
    AduShape,
    AduStatus,
    FunctionCodeStatus,
)


class MessageRole(StrEnum):
    REQUEST = "request"
    RESPONSE = "response"


class ModbusTable(StrEnum):
    COILS = "coils"
    DISCRETE_INPUTS = "discrete_inputs"
    HOLDING_REGISTERS = "holding_registers"
    INPUT_REGISTERS = "input_registers"


class FunctionDecodeStatus(StrEnum):
    DECODED = "decoded"
    MALFORMED = "malformed"
    INVALID_ADU = "invalid_adu"
    UNSUPPORTED = "unsupported"
    UNKNOWN = "unknown"


class FunctionShape(StrEnum):
    RAW = "raw"
    READ_REQUEST = "read_request"
    READ_BITS_RESPONSE = "read_bits_response"
    READ_REGISTERS_RESPONSE = "read_registers_response"
    WRITE_SINGLE = "write_single"
    WRITE_MULTIPLE_REQUEST = "write_multiple_request"
    WRITE_MULTIPLE_RESPONSE = "write_multiple_response"
    EXCEPTION_RESPONSE = "exception_response"


@dataclass(frozen=True, slots=True)
class ReadRequestPayload:
    table: ModbusTable
    start_address: int
    quantity: int


@dataclass(frozen=True, slots=True)
class ReadBitsResponsePayload:
    table: ModbusTable
    byte_count: int
    bit_count: int
    packed_bits: bytes


@dataclass(frozen=True, slots=True)
class ReadRegistersResponsePayload:
    table: ModbusTable
    byte_count: int
    registers: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class WriteSinglePayload:
    table: ModbusTable
    address: int
    value: int
    coil_state: bool | None


@dataclass(frozen=True, slots=True)
class WriteMultipleRequestPayload:
    table: ModbusTable
    start_address: int
    quantity: int
    byte_count: int
    raw_values: bytes
    registers: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class WriteMultipleResponsePayload:
    start_address: int
    quantity: int


@dataclass(frozen=True, slots=True)
class ExceptionPayload:
    base_function_code: int | None
    exception_code: int | None


@dataclass(frozen=True, slots=True)
class RawPayload:
    data: bytes


type FunctionPayload = (
    ExceptionPayload
    | RawPayload
    | ReadBitsResponsePayload
    | ReadRegistersResponsePayload
    | ReadRequestPayload
    | WriteMultipleRequestPayload
    | WriteMultipleResponsePayload
    | WriteSinglePayload
)


@dataclass(frozen=True, slots=True)
class FunctionDecode:
    status: FunctionDecodeStatus
    role: MessageRole
    function_code: int | None
    base_function_code: int | None
    shape: FunctionShape
    diagnostics: tuple[str, ...]
    payload: FunctionPayload | None
    raw_data: bytes


_READ_TABLES = {
    0x01: ModbusTable.COILS,
    0x02: ModbusTable.DISCRETE_INPUTS,
    0x03: ModbusTable.HOLDING_REGISTERS,
    0x04: ModbusTable.INPUT_REGISTERS,
}
_READ_BIT_FUNCTIONS = frozenset({0x01, 0x02})
_READ_REGISTER_FUNCTIONS = frozenset({0x03, 0x04})
_SUPPORTED_FUNCTIONS = frozenset({0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x0F, 0x10})
_COIL_ON_VALUE = 0xFF00
_COIL_OFF_VALUE = 0x0000
_ADDRESS_SPACE = 0x10000
_MAX_READ_BITS = 2000
_MAX_READ_REGISTERS = 125
_MAX_WRITE_COILS = 1968
_MAX_WRITE_REGISTERS = 123


def decode_function(adu: AduShape, role: MessageRole) -> FunctionDecode:
    if adu.status != AduStatus.VALID:
        return _decode(
            adu=adu,
            role=role,
            status=FunctionDecodeStatus.INVALID_ADU,
            shape=FunctionShape.RAW,
            diagnostics=("invalid_adu", adu.status.value),
        )

    base_function_code = adu.base_function_code
    if adu.is_exception_response:
        return _decode_exception_response(adu, role)

    if adu.function_code_status == FunctionCodeStatus.UNKNOWN:
        return _raw_diagnostic(
            adu,
            role,
            FunctionDecodeStatus.UNKNOWN,
            "unknown_function_code",
        )

    if base_function_code not in _SUPPORTED_FUNCTIONS:
        return _raw_diagnostic(
            adu,
            role,
            FunctionDecodeStatus.UNSUPPORTED,
            "unsupported_function_code",
        )

    if base_function_code in _READ_TABLES:
        return _decode_read(adu, role, base_function_code)
    if base_function_code in {0x05, 0x06}:
        return _decode_write_single(adu, role, base_function_code)
    if base_function_code in {0x0F, 0x10}:
        return _decode_write_multiple(adu, role, base_function_code)

    return _raw_diagnostic(
        adu,
        role,
        FunctionDecodeStatus.UNSUPPORTED,
        "unsupported_function_code",
    )


def _decode_read(
    adu: AduShape,
    role: MessageRole,
    function_code: int,
) -> FunctionDecode:
    table = _READ_TABLES[function_code]
    if role == MessageRole.REQUEST:
        return _decode_read_request(adu, role, table)
    if function_code in _READ_BIT_FUNCTIONS:
        return _decode_read_bits_response(adu, role, table)
    return _decode_read_registers_response(adu, role, table)


def _decode_read_request(
    adu: AduShape,
    role: MessageRole,
    table: ModbusTable,
) -> FunctionDecode:
    if len(adu.data) != 4:
        return _malformed(adu, role, FunctionShape.READ_REQUEST, "payload_length_mismatch")

    payload = ReadRequestPayload(
        table=table,
        start_address=_uint16(adu.data, 0),
        quantity=_uint16(adu.data, 2),
    )
    max_quantity = (
        _MAX_READ_BITS
        if table in {ModbusTable.COILS, ModbusTable.DISCRETE_INPUTS}
        else _MAX_READ_REGISTERS
    )
    diagnostics = _range_diagnostics(payload.start_address, payload.quantity, max_quantity)
    if diagnostics:
        return _decode(
            adu=adu,
            role=role,
            status=FunctionDecodeStatus.MALFORMED,
            shape=FunctionShape.READ_REQUEST,
            diagnostics=diagnostics,
            payload=payload,
        )
    return _decode(
        adu=adu,
        role=role,
        status=FunctionDecodeStatus.DECODED,
        shape=FunctionShape.READ_REQUEST,
        payload=payload,
    )


def _decode_read_bits_response(
    adu: AduShape,
    role: MessageRole,
    table: ModbusTable,
) -> FunctionDecode:
    if len(adu.data) < 1:
        return _malformed(adu, role, FunctionShape.READ_BITS_RESPONSE, "payload_length_mismatch")

    byte_count = adu.data[0]
    packed_bits = adu.data[1:]
    payload = ReadBitsResponsePayload(
        table=table,
        byte_count=byte_count,
        bit_count=byte_count * 8,
        packed_bits=packed_bits,
    )
    if byte_count != len(packed_bits):
        return _malformed(
            adu,
            role,
            FunctionShape.READ_BITS_RESPONSE,
            "byte_count_mismatch",
            payload,
        )

    return _decode(
        adu=adu,
        role=role,
        status=FunctionDecodeStatus.DECODED,
        shape=FunctionShape.READ_BITS_RESPONSE,
        payload=payload,
    )


def _decode_read_registers_response(
    adu: AduShape,
    role: MessageRole,
    table: ModbusTable,
) -> FunctionDecode:
    if len(adu.data) < 1:
        return _malformed(
            adu,
            role,
            FunctionShape.READ_REGISTERS_RESPONSE,
            "payload_length_mismatch",
        )

    byte_count = adu.data[0]
    register_bytes = adu.data[1:]
    diagnostics: tuple[str, ...] = ()
    if byte_count != len(register_bytes):
        diagnostics = _append_diagnostic(diagnostics, "byte_count_mismatch")
    if byte_count % 2:
        diagnostics = _append_diagnostic(diagnostics, "odd_register_byte_count")

    payload = ReadRegistersResponsePayload(
        table=table,
        byte_count=byte_count,
        registers=_register_values(register_bytes) if not diagnostics else (),
    )
    if diagnostics:
        return _decode(
            adu=adu,
            role=role,
            status=FunctionDecodeStatus.MALFORMED,
            shape=FunctionShape.READ_REGISTERS_RESPONSE,
            diagnostics=diagnostics,
            payload=payload,
        )

    return _decode(
        adu=adu,
        role=role,
        status=FunctionDecodeStatus.DECODED,
        shape=FunctionShape.READ_REGISTERS_RESPONSE,
        payload=payload,
    )


def _range_diagnostics(start_address: int, quantity: int, max_quantity: int) -> tuple[str, ...]:
    if not 1 <= quantity <= max_quantity:
        return ("quantity_out_of_range",)
    if start_address + quantity > _ADDRESS_SPACE:
        return ("address_range_overflow",)
    return ()


def _decode_write_single(
    adu: AduShape,
    role: MessageRole,
    function_code: int,
) -> FunctionDecode:
    shape = FunctionShape.WRITE_SINGLE
    if len(adu.data) != 4:
        return _malformed(adu, role, shape, "payload_length_mismatch")

    address = _uint16(adu.data, 0)
    value = _uint16(adu.data, 2)
    if function_code == 0x05:
        coil_state = _coil_state(value)
        payload = WriteSinglePayload(
            table=ModbusTable.COILS,
            address=address,
            value=value,
            coil_state=coil_state,
        )
        if coil_state is None:
            return _malformed(adu, role, shape, "invalid_coil_value", payload)
        return _decode(
            adu=adu,
            role=role,
            status=FunctionDecodeStatus.DECODED,
            shape=shape,
            payload=payload,
        )

    payload = WriteSinglePayload(
        table=ModbusTable.HOLDING_REGISTERS,
        address=address,
        value=value,
        coil_state=None,
    )
    return _decode(
        adu=adu,
        role=role,
        status=FunctionDecodeStatus.DECODED,
        shape=shape,
        payload=payload,
    )


def _decode_write_multiple(
    adu: AduShape,
    role: MessageRole,
    function_code: int,
) -> FunctionDecode:
    if role == MessageRole.RESPONSE:
        return _decode_write_multiple_response(adu, role)
    if function_code == 0x0F:
        return _decode_write_multiple_coils_request(adu, role)
    return _decode_write_multiple_registers_request(adu, role)


def _decode_write_multiple_coils_request(
    adu: AduShape,
    role: MessageRole,
) -> FunctionDecode:
    shape = FunctionShape.WRITE_MULTIPLE_REQUEST
    if len(adu.data) < 5:
        return _malformed(adu, role, shape, "payload_length_mismatch")

    start_address = _uint16(adu.data, 0)
    quantity = _uint16(adu.data, 2)
    byte_count = adu.data[4]
    raw_values = adu.data[5:]
    diagnostics = _byte_count_diagnostics(
        declared_byte_count=byte_count,
        actual_byte_count=len(raw_values),
        expected_byte_count=(quantity + 7) // 8,
    ) + _range_diagnostics(start_address, quantity, _MAX_WRITE_COILS)
    payload = WriteMultipleRequestPayload(
        table=ModbusTable.COILS,
        start_address=start_address,
        quantity=quantity,
        byte_count=byte_count,
        raw_values=raw_values,
        registers=(),
    )
    return _decode_multiple_request_result(adu, role, diagnostics, payload)


def _decode_write_multiple_registers_request(
    adu: AduShape,
    role: MessageRole,
) -> FunctionDecode:
    shape = FunctionShape.WRITE_MULTIPLE_REQUEST
    if len(adu.data) < 5:
        return _malformed(adu, role, shape, "payload_length_mismatch")

    start_address = _uint16(adu.data, 0)
    quantity = _uint16(adu.data, 2)
    byte_count = adu.data[4]
    raw_values = adu.data[5:]
    diagnostics = _byte_count_diagnostics(
        declared_byte_count=byte_count,
        actual_byte_count=len(raw_values),
        expected_byte_count=quantity * 2,
    ) + _range_diagnostics(start_address, quantity, _MAX_WRITE_REGISTERS)
    if byte_count % 2:
        diagnostics = _append_diagnostic(diagnostics, "odd_register_byte_count")

    payload = WriteMultipleRequestPayload(
        table=ModbusTable.HOLDING_REGISTERS,
        start_address=start_address,
        quantity=quantity,
        byte_count=byte_count,
        raw_values=raw_values,
        registers=_register_values(raw_values),
    )
    return _decode_multiple_request_result(adu, role, diagnostics, payload)


def _decode_multiple_request_result(
    adu: AduShape,
    role: MessageRole,
    diagnostics: tuple[str, ...],
    payload: WriteMultipleRequestPayload,
) -> FunctionDecode:
    status = FunctionDecodeStatus.MALFORMED if diagnostics else FunctionDecodeStatus.DECODED
    return _decode(
        adu=adu,
        role=role,
        status=status,
        shape=FunctionShape.WRITE_MULTIPLE_REQUEST,
        diagnostics=diagnostics,
        payload=payload,
    )


def _decode_write_multiple_response(adu: AduShape, role: MessageRole) -> FunctionDecode:
    shape = FunctionShape.WRITE_MULTIPLE_RESPONSE
    if len(adu.data) != 4:
        return _malformed(adu, role, shape, "payload_length_mismatch")

    payload = WriteMultipleResponsePayload(
        start_address=_uint16(adu.data, 0),
        quantity=_uint16(adu.data, 2),
    )
    max_quantity = _MAX_WRITE_COILS if adu.function_code == 0x0F else _MAX_WRITE_REGISTERS
    diagnostics = _range_diagnostics(payload.start_address, payload.quantity, max_quantity)
    if diagnostics:
        return _decode(
            adu=adu,
            role=role,
            status=FunctionDecodeStatus.MALFORMED,
            shape=shape,
            diagnostics=diagnostics,
            payload=payload,
        )
    return _decode(
        adu=adu,
        role=role,
        status=FunctionDecodeStatus.DECODED,
        shape=shape,
        payload=payload,
    )


def _decode_exception_response(adu: AduShape, role: MessageRole) -> FunctionDecode:
    shape = FunctionShape.EXCEPTION_RESPONSE
    exception_code = adu.data[0] if len(adu.data) == 1 else None
    payload = ExceptionPayload(
        base_function_code=adu.base_function_code,
        exception_code=exception_code,
    )
    if len(adu.data) != 1:
        return _malformed(adu, role, shape, "payload_length_mismatch", payload)

    return _decode(
        adu=adu,
        role=role,
        status=FunctionDecodeStatus.DECODED,
        shape=shape,
        payload=payload,
    )


def _raw_diagnostic(
    adu: AduShape,
    role: MessageRole,
    status: FunctionDecodeStatus,
    diagnostic: str,
) -> FunctionDecode:
    return _decode(
        adu=adu,
        role=role,
        status=status,
        shape=FunctionShape.RAW,
        diagnostics=(diagnostic,),
        payload=RawPayload(data=adu.data),
    )


def _malformed(
    adu: AduShape,
    role: MessageRole,
    shape: FunctionShape,
    diagnostic: str,
    payload: FunctionPayload | None = None,
) -> FunctionDecode:
    return _decode(
        adu=adu,
        role=role,
        status=FunctionDecodeStatus.MALFORMED,
        shape=shape,
        diagnostics=(diagnostic,),
        payload=payload,
    )


def _decode(
    *,
    adu: AduShape,
    role: MessageRole,
    status: FunctionDecodeStatus,
    shape: FunctionShape,
    diagnostics: tuple[str, ...] = (),
    payload: FunctionPayload | None = None,
) -> FunctionDecode:
    return FunctionDecode(
        status=status,
        role=role,
        function_code=adu.function_code,
        base_function_code=adu.base_function_code,
        shape=shape,
        diagnostics=diagnostics,
        payload=payload,
        raw_data=adu.data,
    )


def _uint16(data: bytes, offset: int) -> int:
    return int.from_bytes(data[offset : offset + 2], byteorder="big")


def _register_values(data: bytes) -> tuple[int, ...]:
    return tuple(_uint16(data, offset) for offset in range(0, len(data) - 1, 2))


def _coil_state(value: int) -> bool | None:
    if value == _COIL_ON_VALUE:
        return True
    if value == _COIL_OFF_VALUE:
        return False
    return None


def _byte_count_diagnostics(
    *,
    declared_byte_count: int,
    actual_byte_count: int,
    expected_byte_count: int,
) -> tuple[str, ...]:
    diagnostics: tuple[str, ...] = ()
    if declared_byte_count != actual_byte_count:
        diagnostics = _append_diagnostic(diagnostics, "byte_count_mismatch")
    if declared_byte_count != expected_byte_count:
        diagnostics = _append_diagnostic(diagnostics, "byte_count_mismatch")
    return diagnostics


def _append_diagnostic(
    diagnostics: tuple[str, ...],
    diagnostic: str,
) -> tuple[str, ...]:
    if diagnostic in diagnostics:
        return diagnostics
    return (*diagnostics, diagnostic)


__all__ = [
    "ExceptionPayload",
    "FunctionDecode",
    "FunctionDecodeStatus",
    "FunctionPayload",
    "FunctionShape",
    "MessageRole",
    "ModbusTable",
    "RawPayload",
    "ReadBitsResponsePayload",
    "ReadRegistersResponsePayload",
    "ReadRequestPayload",
    "WriteMultipleRequestPayload",
    "WriteMultipleResponsePayload",
    "WriteSinglePayload",
    "decode_function",
]
