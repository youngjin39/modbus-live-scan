import ast
import inspect

import pytest

from modbus_live_scan.domain import map_update
from modbus_live_scan.domain.map import (
    DisplayMetadata,
    MapAnnotation,
    MapCell,
    MapCellStatus,
    MapConfidence,
    MapTable,
    ObservedRange,
    RawValue,
    SlaveMap,
)
from modbus_live_scan.domain.map_update import apply_transaction_fact
from modbus_live_scan.protocol.function_decode import (
    FunctionDecode,
    FunctionDecodeStatus,
    FunctionShape,
    MessageRole,
    ModbusTable,
    WriteMultipleRequestPayload,
    WriteMultipleResponsePayload,
    WriteSinglePayload,
)
from modbus_live_scan.protocol.transaction_matcher import TransactionFact, TransactionState


def test_confirmed_write_single_coil_updates_observed_inferred_cell_with_source_frame_id():
    updated = apply_transaction_fact(
        SlaveMap(slave_address=0x11),
        _write_fact(
            table=ModbusTable.COILS,
            function_code=0x05,
            start_address=0x0013,
            quantity=1,
            response_frame_id="rsp-coil-write",
        ),
        request_decode=_single_write_decode(
            role=MessageRole.REQUEST,
            function_code=0x05,
            table=ModbusTable.COILS,
            address=0x0013,
            value=0xFF00,
            coil_state=True,
        ),
        response_decode=_single_write_decode(
            role=MessageRole.RESPONSE,
            function_code=0x05,
            table=ModbusTable.COILS,
            address=0x0013,
            value=0xFF00,
            coil_state=True,
        ),
        observed_at="2026-06-03T00:00:00.100Z",
    )

    cell = updated.get_cell(MapTable.COILS, 0x0013)
    assert (
        cell.raw_value,
        cell.observed_range,
        cell.status,
        cell.confidence,
        cell.last_seen_at,
        cell.last_source_frame_id,
    ) == (
        RawValue(value=True, value_width=1),
        ObservedRange(start_address=0x0013, quantity=1, source_frame_id="rsp-coil-write"),
        MapCellStatus.OBSERVED,
        MapConfidence.INFERRED,
        "2026-06-03T00:00:00.100Z",
        "rsp-coil-write",
    )


def test_confirmed_write_single_register_updates_holding_register_with_16_bit_raw_value():
    updated = apply_transaction_fact(
        SlaveMap(slave_address=0x11),
        _write_fact(
            table=ModbusTable.HOLDING_REGISTERS,
            function_code=0x06,
            start_address=0x002A,
            quantity=1,
            response_frame_id="rsp-register-write",
        ),
        request_decode=_single_write_decode(
            role=MessageRole.REQUEST,
            function_code=0x06,
            table=ModbusTable.HOLDING_REGISTERS,
            address=0x002A,
            value=0x1234,
            coil_state=None,
        ),
        response_decode=_single_write_decode(
            role=MessageRole.RESPONSE,
            function_code=0x06,
            table=ModbusTable.HOLDING_REGISTERS,
            address=0x002A,
            value=0x1234,
            coil_state=None,
        ),
        observed_at="2026-06-03T00:00:00.150Z",
    )

    cell = updated.get_cell(MapTable.HOLDING_REGISTERS, 0x002A)
    assert (cell.raw_value, cell.status, cell.confidence) == (
        RawValue(value=0x1234, value_width=16),
        MapCellStatus.OBSERVED,
        MapConfidence.INFERRED,
    )


def test_confirmed_write_multiple_coils_updates_requested_quantity_from_packed_bits_only():
    updated = apply_transaction_fact(
        SlaveMap(slave_address=0x11),
        _write_fact(
            table=ModbusTable.COILS,
            function_code=0x0F,
            start_address=0x0013,
            quantity=10,
            response_frame_id="rsp-multi-coil-write",
        ),
        request_decode=_multiple_write_request_decode(
            function_code=0x0F,
            table=ModbusTable.COILS,
            start_address=0x0013,
            quantity=10,
            raw_values=bytes.fromhex("CD 01"),
            registers=(),
        ),
        response_decode=_multiple_write_response_decode(
            function_code=0x0F,
            start_address=0x0013,
            quantity=10,
        ),
        observed_at="2026-06-03T00:00:00.200Z",
    )

    assert (
        tuple(
            updated.get_cell(MapTable.COILS, address).raw_value
            for address in range(0x0013, 0x001D)
        ),
        updated.get_cell(MapTable.COILS, 0x001D),
        updated.get_cell(MapTable.COILS, 0x0013).confidence,
    ) == (
        (
            RawValue(value=True, value_width=1),
            RawValue(value=False, value_width=1),
            RawValue(value=True, value_width=1),
            RawValue(value=True, value_width=1),
            RawValue(value=False, value_width=1),
            RawValue(value=False, value_width=1),
            RawValue(value=True, value_width=1),
            RawValue(value=True, value_width=1),
            RawValue(value=True, value_width=1),
            RawValue(value=False, value_width=1),
        ),
        None,
        MapConfidence.INFERRED,
    )


def test_confirmed_write_multiple_registers_updates_one_cell_per_register():
    updated = apply_transaction_fact(
        SlaveMap(slave_address=0x11),
        _write_fact(
            table=ModbusTable.HOLDING_REGISTERS,
            function_code=0x10,
            start_address=0x0001,
            quantity=2,
            response_frame_id="rsp-multi-register-write",
        ),
        request_decode=_multiple_write_request_decode(
            function_code=0x10,
            table=ModbusTable.HOLDING_REGISTERS,
            start_address=0x0001,
            quantity=2,
            raw_values=bytes.fromhex("00 0A 01 02"),
            registers=(0x000A, 0x0102),
        ),
        response_decode=_multiple_write_response_decode(
            function_code=0x10,
            start_address=0x0001,
            quantity=2,
        ),
        observed_at="2026-06-03T00:00:00.250Z",
    )

    assert tuple(
        (
            updated.get_cell(MapTable.HOLDING_REGISTERS, address).raw_value,
            updated.get_cell(MapTable.HOLDING_REGISTERS, address).status,
            updated.get_cell(MapTable.HOLDING_REGISTERS, address).last_source_frame_id,
        )
        for address in range(0x0001, 0x0003)
    ) == (
        (
            RawValue(value=0x000A, value_width=16),
            MapCellStatus.OBSERVED,
            "rsp-multi-register-write",
        ),
        (
            RawValue(value=0x0102, value_width=16),
            MapCellStatus.OBSERVED,
            "rsp-multi-register-write",
        ),
    )


def test_confirmed_fact_with_mismatched_write_echo_does_not_update_cells():
    updated = apply_transaction_fact(
        SlaveMap(slave_address=0x11),
        _write_fact(
            table=ModbusTable.HOLDING_REGISTERS,
            function_code=0x06,
            start_address=0x002A,
            quantity=1,
            response_frame_id="rsp-mismatch",
        ),
        request_decode=_single_write_decode(
            role=MessageRole.REQUEST,
            function_code=0x06,
            table=ModbusTable.HOLDING_REGISTERS,
            address=0x002A,
            value=0x1234,
            coil_state=None,
        ),
        response_decode=_single_write_decode(
            role=MessageRole.RESPONSE,
            function_code=0x06,
            table=ModbusTable.HOLDING_REGISTERS,
            address=0x002A,
            value=0x5678,
            coil_state=None,
        ),
    )

    assert updated.cells == ()


@pytest.mark.parametrize(
    "state",
    [
        TransactionState.ORPHAN_RESPONSE,
        TransactionState.AMBIGUOUS,
        TransactionState.TIMEOUT,
        TransactionState.BROADCAST_REQUEST,
    ],
)
def test_non_confirmed_write_facts_do_not_create_observed_values(state: TransactionState):
    updated = apply_transaction_fact(
        SlaveMap(slave_address=0x11),
        _write_fact(
            state=state,
            table=ModbusTable.COILS,
            function_code=0x05,
            start_address=0x0013,
            quantity=1,
            response_frame_id="not-confirmed",
        ),
        request_decode=_single_write_decode(
            role=MessageRole.REQUEST,
            function_code=0x05,
            table=ModbusTable.COILS,
            address=0x0013,
            value=0xFF00,
            coil_state=True,
        ),
        response_decode=_single_write_decode(
            role=MessageRole.RESPONSE,
            function_code=0x05,
            table=ModbusTable.COILS,
            address=0x0013,
            value=0xFF00,
            coil_state=True,
        ),
    )

    assert updated.cells == ()


def test_malformed_write_request_decode_does_not_update_cells():
    updated = apply_transaction_fact(
        SlaveMap(slave_address=0x11),
        _write_fact(
            table=ModbusTable.COILS,
            function_code=0x0F,
            start_address=0x0013,
            quantity=10,
            response_frame_id="rsp-invalid-request",
        ),
        request_decode=_multiple_write_request_decode(
            status=FunctionDecodeStatus.MALFORMED,
            function_code=0x0F,
            table=ModbusTable.COILS,
            start_address=0x0013,
            quantity=10,
            raw_values=b"\xCD",
            registers=(),
        ),
        response_decode=_multiple_write_response_decode(
            function_code=0x0F,
            start_address=0x0013,
            quantity=10,
        ),
    )

    assert updated.cells == ()


def test_write_update_preserves_existing_annotation_and_display_metadata():
    existing = MapCell(
        slave_address=0x11,
        table=MapTable.HOLDING_REGISTERS,
        address=0x002A,
        raw_value=RawValue(value=0xFFFF, value_width=16),
        status=MapCellStatus.OBSERVED,
        confidence=MapConfidence.CONFIRMED,
        first_seen_at="2026-06-03T00:00:00.000Z",
        display=DisplayMetadata(format_rule_id="hex-16", address_style="pdu"),
        annotation=MapAnnotation(name="Speed command", note="Keep user note"),
    )
    updated = apply_transaction_fact(
        SlaveMap(slave_address=0x11).with_cell(existing),
        _write_fact(
            table=ModbusTable.HOLDING_REGISTERS,
            function_code=0x06,
            start_address=0x002A,
            quantity=1,
            response_frame_id="rsp-preserve",
        ),
        request_decode=_single_write_decode(
            role=MessageRole.REQUEST,
            function_code=0x06,
            table=ModbusTable.HOLDING_REGISTERS,
            address=0x002A,
            value=0x1234,
            coil_state=None,
        ),
        response_decode=_single_write_decode(
            role=MessageRole.RESPONSE,
            function_code=0x06,
            table=ModbusTable.HOLDING_REGISTERS,
            address=0x002A,
            value=0x1234,
            coil_state=None,
        ),
        observed_at="2026-06-03T00:00:00.300Z",
    )

    cell = updated.get_cell(MapTable.HOLDING_REGISTERS, 0x002A)
    assert (
        cell.raw_value,
        cell.first_seen_at,
        cell.last_seen_at,
        cell.display,
        cell.annotation,
    ) == (
        RawValue(value=0x1234, value_width=16),
        "2026-06-03T00:00:00.000Z",
        "2026-06-03T00:00:00.300Z",
        DisplayMetadata(format_rule_id="hex-16", address_style="pdu"),
        MapAnnotation(name="Speed command", note="Keep user note"),
    )


def test_map_update_module_has_no_ui_serial_or_storage_imports_for_write_path():
    tree = ast.parse(inspect.getsource(map_update))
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


def _write_fact(
    *,
    table: ModbusTable,
    function_code: int,
    start_address: int,
    quantity: int,
    state: TransactionState = TransactionState.CONFIRMED,
    request_frame_id: str | None = "req-write",
    response_frame_id: str | None = None,
) -> TransactionFact:
    return TransactionFact(
        state=state,
        timestamp=0.25,
        slave_address=0x11,
        function_code=function_code,
        table=table,
        start_address=start_address,
        quantity=quantity,
        request_frame_id=request_frame_id,
        response_frame_id=response_frame_id,
    )


def _single_write_decode(
    *,
    role: MessageRole,
    function_code: int,
    table: ModbusTable,
    address: int,
    value: int,
    coil_state: bool | None,
) -> FunctionDecode:
    return FunctionDecode(
        status=FunctionDecodeStatus.DECODED,
        role=role,
        function_code=function_code,
        base_function_code=function_code,
        shape=FunctionShape.WRITE_SINGLE,
        diagnostics=(),
        payload=WriteSinglePayload(
            table=table,
            address=address,
            value=value,
            coil_state=coil_state,
        ),
        raw_data=b"",
    )


def _multiple_write_request_decode(
    *,
    function_code: int,
    table: ModbusTable,
    start_address: int,
    quantity: int,
    raw_values: bytes,
    registers: tuple[int, ...],
    status: FunctionDecodeStatus = FunctionDecodeStatus.DECODED,
) -> FunctionDecode:
    return FunctionDecode(
        status=status,
        role=MessageRole.REQUEST,
        function_code=function_code,
        base_function_code=function_code,
        shape=FunctionShape.WRITE_MULTIPLE_REQUEST,
        diagnostics=(),
        payload=WriteMultipleRequestPayload(
            table=table,
            start_address=start_address,
            quantity=quantity,
            byte_count=len(raw_values),
            raw_values=raw_values,
            registers=registers,
        ),
        raw_data=b"",
    )


def _multiple_write_response_decode(
    *,
    function_code: int,
    start_address: int,
    quantity: int,
) -> FunctionDecode:
    return FunctionDecode(
        status=FunctionDecodeStatus.DECODED,
        role=MessageRole.RESPONSE,
        function_code=function_code,
        base_function_code=function_code,
        shape=FunctionShape.WRITE_MULTIPLE_RESPONSE,
        diagnostics=(),
        payload=WriteMultipleResponsePayload(
            start_address=start_address,
            quantity=quantity,
        ),
        raw_data=b"",
    )
