import ast
import inspect
from dataclasses import replace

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
    ReadBitsResponsePayload,
    ReadRegistersResponsePayload,
)
from modbus_live_scan.protocol.transaction_matcher import TransactionFact, TransactionState


def test_confirmed_register_response_updates_cells_and_preserves_metadata():
    existing_cell = MapCell(
        slave_address=0x11,
        table=MapTable.HOLDING_REGISTERS,
        address=0x006B,
        raw_value=RawValue(value=0xFFFF, value_width=16),
        status=MapCellStatus.OBSERVED,
        confidence=MapConfidence.CONFIRMED,
        first_seen_at="2026-06-03T00:00:00.000Z",
        display=DisplayMetadata(format_rule_id="hex-16", address_style="pdu"),
        annotation=MapAnnotation(name="Speed command", note="Keep user note"),
    )
    slave_map = SlaveMap(slave_address=0x11).with_cell(existing_cell)

    updated = apply_transaction_fact(
        slave_map,
        _read_fact(
            table=ModbusTable.HOLDING_REGISTERS,
            function_code=0x03,
            start_address=0x006B,
            quantity=2,
            response_frame_id="rsp-registers",
        ),
        response_decode=_register_response(
            table=ModbusTable.HOLDING_REGISTERS,
            function_code=0x03,
            registers=(0x000A, 0x0102),
        ),
        observed_at="2026-06-03T00:00:00.250Z",
    )

    assert (
        slave_map.get_cell(MapTable.HOLDING_REGISTERS, 0x006B).raw_value,
        updated.get_cell(MapTable.HOLDING_REGISTERS, 0x006B).raw_value,
        updated.get_cell(MapTable.HOLDING_REGISTERS, 0x006C).raw_value,
        updated.get_cell(MapTable.HOLDING_REGISTERS, 0x006B).observed_range,
        updated.get_cell(MapTable.HOLDING_REGISTERS, 0x006B).status,
        updated.get_cell(MapTable.HOLDING_REGISTERS, 0x006B).confidence,
        updated.get_cell(MapTable.HOLDING_REGISTERS, 0x006B).first_seen_at,
        updated.get_cell(MapTable.HOLDING_REGISTERS, 0x006B).last_seen_at,
        updated.get_cell(MapTable.HOLDING_REGISTERS, 0x006B).last_source_frame_id,
        updated.get_cell(MapTable.HOLDING_REGISTERS, 0x006B).display,
        updated.get_cell(MapTable.HOLDING_REGISTERS, 0x006B).annotation,
    ) == (
        RawValue(value=0xFFFF, value_width=16),
        RawValue(value=0x000A, value_width=16),
        RawValue(value=0x0102, value_width=16),
        ObservedRange(start_address=0x006B, quantity=2, source_frame_id="rsp-registers"),
        MapCellStatus.OBSERVED,
        MapConfidence.CONFIRMED,
        "2026-06-03T00:00:00.000Z",
        "2026-06-03T00:00:00.250Z",
        "rsp-registers",
        DisplayMetadata(format_rule_id="hex-16", address_style="pdu"),
        MapAnnotation(name="Speed command", note="Keep user note"),
    )


@pytest.mark.parametrize(
    ("table", "function_code"),
    [
        (ModbusTable.COILS, 0x01),
        (ModbusTable.DISCRETE_INPUTS, 0x02),
    ],
)
def test_confirmed_bit_response_expands_packed_bits_to_requested_quantity(
    table: ModbusTable,
    function_code: int,
):
    updated = apply_transaction_fact(
        SlaveMap(slave_address=0x11),
        _read_fact(
            table=table,
            function_code=function_code,
            start_address=0x0013,
            quantity=10,
            response_frame_id="rsp-bits",
        ),
        response_decode=_bits_response(
            table=table,
            function_code=function_code,
            packed_bits=bytes.fromhex("CD 01"),
        ),
        observed_at="2026-06-03T00:00:00.300Z",
    )
    domain_table = MapTable(table.value)

    assert (
        tuple(
            updated.get_cell(domain_table, address).raw_value
            for address in range(0x0013, 0x001D)
        ),
        updated.get_cell(domain_table, 0x001D),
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
    )


@pytest.mark.parametrize(
    ("state", "expected_confidence"),
    [
        (TransactionState.PENDING_REQUEST, MapConfidence.INFERRED),
        (TransactionState.TIMEOUT, MapConfidence.UNPAIRED),
    ],
)
def test_read_request_facts_mark_requested_only_cells(
    state: TransactionState,
    expected_confidence: MapConfidence,
):
    updated = apply_transaction_fact(
        SlaveMap(slave_address=0x11),
        _read_fact(
            state=state,
            table=ModbusTable.INPUT_REGISTERS,
            function_code=0x04,
            start_address=0x0020,
            quantity=3,
            request_frame_id="req-inputs",
        ),
        observed_at="2026-06-03T00:00:00.100Z",
    )

    assert tuple(
        (
            updated.get_cell(MapTable.INPUT_REGISTERS, address).raw_value,
            updated.get_cell(MapTable.INPUT_REGISTERS, address).status,
            updated.get_cell(MapTable.INPUT_REGISTERS, address).confidence,
            updated.get_cell(MapTable.INPUT_REGISTERS, address).last_source_frame_id,
        )
        for address in range(0x0020, 0x0023)
    ) == (
        (None, MapCellStatus.REQUESTED, expected_confidence, "req-inputs"),
        (None, MapCellStatus.REQUESTED, expected_confidence, "req-inputs"),
        (None, MapCellStatus.REQUESTED, expected_confidence, "req-inputs"),
    )


@pytest.mark.parametrize("state", [TransactionState.PENDING_REQUEST, TransactionState.TIMEOUT])
def test_unanswered_read_preserves_existing_value_provenance(state):
    existing = MapCell(
        slave_address=0x11,
        table=MapTable.HOLDING_REGISTERS,
        address=0x006B,
        raw_value=RawValue(value=258, value_width=16),
        observed_range=ObservedRange(start_address=0x006B, quantity=1, source_frame_id="rsp"),
        status=MapCellStatus.OBSERVED,
        confidence=MapConfidence.CONFIRMED,
        first_seen_at="first",
        last_seen_at="response-time",
        last_source_frame_id="rsp",
    )
    updated = apply_transaction_fact(
        SlaveMap(slave_address=0x11).with_cell(existing),
        _read_fact(
            state=state,
            table=ModbusTable.HOLDING_REGISTERS,
            function_code=0x03,
            start_address=0x006B,
            quantity=2,
            request_frame_id="unanswered",
        ),
        observed_at="stop-time",
    )

    expected = (
        replace(existing, status=MapCellStatus.ERROR, error_reason="timeout")
        if state == TransactionState.TIMEOUT else existing
    )
    assert updated.get_cell(MapTable.HOLDING_REGISTERS, 0x006B) == expected
    assert updated.get_cell(MapTable.HOLDING_REGISTERS, 0x006C).raw_value is None
    assert updated.get_cell(MapTable.HOLDING_REGISTERS, 0x006C).status == MapCellStatus.REQUESTED


def test_exception_fact_marks_explicit_range_error_without_confirmed_values():
    updated = apply_transaction_fact(
        SlaveMap(slave_address=0x11),
        _read_fact(
            state=TransactionState.EXCEPTION,
            table=ModbusTable.HOLDING_REGISTERS,
            function_code=0x03,
            start_address=0x006B,
            quantity=2,
            request_frame_id="req-registers",
            response_frame_id="rsp-exception",
            exception_code=0x02,
        ),
        observed_at="2026-06-03T00:00:00.400Z",
    )

    assert tuple(
        (
            updated.get_cell(MapTable.HOLDING_REGISTERS, address).raw_value,
            updated.get_cell(MapTable.HOLDING_REGISTERS, address).status,
            updated.get_cell(MapTable.HOLDING_REGISTERS, address).confidence,
            updated.get_cell(MapTable.HOLDING_REGISTERS, address).last_source_frame_id,
        )
        for address in range(0x006B, 0x006D)
    ) == (
        (None, MapCellStatus.ERROR, MapConfidence.INVALID, "rsp-exception"),
        (None, MapCellStatus.ERROR, MapConfidence.INVALID, "rsp-exception"),
    )


@pytest.mark.parametrize(
    "state",
    [
        TransactionState.ORPHAN_RESPONSE,
        TransactionState.AMBIGUOUS,
        TransactionState.BROADCAST_REQUEST,
    ],
)
def test_unpaired_or_ambiguous_transaction_facts_do_not_create_observed_values(
    state: TransactionState,
):
    updated = apply_transaction_fact(
        SlaveMap(slave_address=0x11),
        _read_fact(
            state=state,
            table=ModbusTable.COILS,
            function_code=0x01,
            start_address=0x0013,
            quantity=1,
            response_frame_id="not-confirmed",
        ),
        response_decode=_bits_response(
            table=ModbusTable.COILS,
            function_code=0x01,
            packed_bits=b"\x01",
        ),
        observed_at="2026-06-03T00:00:00.500Z",
    )

    assert updated.cells == ()


def test_map_update_module_has_no_ui_serial_or_storage_imports():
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


def _read_fact(
    *,
    table: ModbusTable,
    function_code: int,
    start_address: int,
    quantity: int,
    state: TransactionState = TransactionState.CONFIRMED,
    request_frame_id: str | None = "req-read",
    response_frame_id: str | None = None,
    exception_code: int | None = None,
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
        exception_code=exception_code,
    )


def _register_response(
    *,
    table: ModbusTable,
    function_code: int,
    registers: tuple[int, ...],
) -> FunctionDecode:
    return FunctionDecode(
        status=FunctionDecodeStatus.DECODED,
        role=MessageRole.RESPONSE,
        function_code=function_code,
        base_function_code=function_code,
        shape=FunctionShape.READ_REGISTERS_RESPONSE,
        diagnostics=(),
        payload=ReadRegistersResponsePayload(
            table=table,
            byte_count=len(registers) * 2,
            registers=registers,
        ),
        raw_data=b"",
    )


def _bits_response(
    *,
    table: ModbusTable,
    function_code: int,
    packed_bits: bytes,
) -> FunctionDecode:
    return FunctionDecode(
        status=FunctionDecodeStatus.DECODED,
        role=MessageRole.RESPONSE,
        function_code=function_code,
        base_function_code=function_code,
        shape=FunctionShape.READ_BITS_RESPONSE,
        diagnostics=(),
        payload=ReadBitsResponsePayload(
            table=table,
            byte_count=len(packed_bits),
            bit_count=len(packed_bits) * 8,
            packed_bits=packed_bits,
        ),
        raw_data=b"",
    )


def test_full_2000_coil_read_on_large_map_updates_in_bounded_time():
    import time

    slave_map = SlaveMap(slave_address=0x11)
    response = _bits_response(
        table=ModbusTable.COILS,
        function_code=0x01,
        packed_bits=bytes([0xA5] * 250),
    )
    started = time.perf_counter()
    for start_address in (0, 2000, 0):
        slave_map = apply_transaction_fact(
            slave_map,
            _read_fact(
                table=ModbusTable.COILS,
                function_code=0x01,
                start_address=start_address,
                quantity=2000,
                response_frame_id="rsp-read",
            ),
            response_decode=response,
        )
    elapsed = time.perf_counter() - started

    assert (len(slave_map.cells), elapsed < 0.5) == (4000, True)
