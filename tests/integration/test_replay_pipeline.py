import ast
import inspect
import json

import pytest

from modbus_live_scan.capture import replay_source
from modbus_live_scan.capture.replay_source import (
    ReplaySource,
    load_replay_records,
    replay_to_slave_map,
)
from modbus_live_scan.domain.map import (
    MapConfidence,
    MapTable,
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
    ReadRegistersResponsePayload,
    WriteSinglePayload,
)
from modbus_live_scan.protocol.transaction_matcher import TransactionFact, TransactionState


def test_jsonl_records_replay_in_timestamp_then_order_sequence():
    jsonl = "\n".join(
        json.dumps(record)
        for record in (
            _function_record("late", timestamp="2026-06-03T00:00:00.300Z", order=1),
            _function_record("same-later", timestamp="2026-06-03T00:00:00.100Z", order=2),
            _function_record("same-earlier", timestamp="2026-06-03T00:00:00.100Z", order=1),
        )
    )

    events = tuple(ReplaySource.from_jsonl(jsonl).events())

    assert tuple(event.record_id for event in events) == ("same-earlier", "same-later", "late")


def test_function_decode_replay_updates_map_like_direct_transaction_application():
    records = [
        _read_response_record(),
        _write_response_record(),
        _read_request_record(),
        _write_request_record(),
    ]

    jsonl = "\n".join(json.dumps(record) for record in records)

    actual = replay_to_slave_map(jsonl, slave_address=0x11)
    expected = apply_transaction_fact(
        SlaveMap(slave_address=0x11),
        _read_fact(),
        response_decode=_read_response_decode(),
        observed_at="2026-06-03T00:00:00.200Z",
    )
    expected = apply_transaction_fact(
        expected,
        _write_fact(),
        request_decode=_write_request_decode(role=MessageRole.REQUEST),
        response_decode=_write_request_decode(role=MessageRole.RESPONSE),
        observed_at="2026-06-03T00:00:00.400Z",
    )

    assert actual == expected


def test_transaction_records_with_embedded_decodes_replay_to_slave_map():
    records = [
        {
            "type": "transaction",
            "event_id": "txn-read",
            "timestamp": "2026-06-03T00:00:00.200Z",
            "status": "confirmed",
            "slave_address": 0x11,
            "function_code": 0x03,
            "table": "holding_registers",
            "start_address": 0x006B,
            "quantity": 2,
            "request_frame_id": "req-read",
            "response_frame_id": "rsp-read",
            "response_decode": _read_response_payload_record(),
        },
        {
            "type": "transaction",
            "event_id": "txn-write",
            "timestamp": "2026-06-03T00:00:00.400Z",
            "status": "confirmed",
            "slave_address": 0x11,
            "function_code": 0x06,
            "table": "holding_registers",
            "start_address": 0x002A,
            "quantity": 1,
            "request_frame_id": "req-write",
            "response_frame_id": "rsp-write",
            "request_decode": _write_payload_record(role="request"),
            "response_decode": _write_payload_record(role="response"),
        },
    ]

    replayed = replay_to_slave_map(records, slave_address=0x11)

    assert (
        replayed.get_cell(MapTable.HOLDING_REGISTERS, 0x006B).raw_value,
        replayed.get_cell(MapTable.HOLDING_REGISTERS, 0x006C).raw_value,
        replayed.get_cell(MapTable.HOLDING_REGISTERS, 0x002A).raw_value,
        replayed.get_cell(MapTable.HOLDING_REGISTERS, 0x002A).confidence,
    ) == (
        RawValue(value=0x000A, value_width=16),
        RawValue(value=0x0102, value_width=16),
        RawValue(value=0x1234, value_width=16),
        MapConfidence.INFERRED,
    )


def test_replay_source_stop_prevents_remaining_events_without_mutating_emitted_events():
    source = ReplaySource(
        load_replay_records([_function_record("first"), _function_record("next")])
    )
    events = source.events()
    first = next(events)

    source.stop()

    assert (first.record_id, tuple(events), source.stopped) == ("first", (), True)


def test_invalid_jsonl_line_raises_replay_boundary_error():
    with pytest.raises(ValueError, match="invalid JSON"):
        load_replay_records('{"type":"function_decoded"')


def test_replay_source_imports_no_ui_serial_or_pyserial_modules():
    tree = ast.parse(inspect.getsource(replay_source))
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

    assert imported_roots.isdisjoint({"PySide6", "serial", "pyserial"})


def _function_record(
    record_id: str,
    *,
    timestamp: str = "2026-06-03T00:00:00.100Z",
    order: int = 1,
) -> dict[str, object]:
    return {
        "type": "function_decoded",
        "event_id": record_id,
        "timestamp": timestamp,
        "order": order,
        "source_frame_id": record_id,
        "slave_address": 0x11,
        "status": "decoded",
        "role": "request",
        "function_code": 0x03,
        "base_function_code": 0x03,
        "shape": "read_request",
        "diagnostics": [],
        "raw_data_hex": "006B0002",
        "payload": {
            "table": "holding_registers",
            "start_address": 0x006B,
            "quantity": 2,
        },
    }


def _read_request_record() -> dict[str, object]:
    return {
        "type": "function_decoded",
        "event_id": "evt-req-read",
        "timestamp": "2026-06-03T00:00:00.100Z",
        "source_frame_id": "req-read",
        "slave_address": 0x11,
        "status": "decoded",
        "role": "request",
        "function_code": 0x03,
        "base_function_code": 0x03,
        "shape": "read_request",
        "diagnostics": [],
        "raw_data_hex": "006B0002",
        "payload": {
            "table": "holding_registers",
            "start_address": 0x006B,
            "quantity": 2,
        },
    }


def _read_response_record() -> dict[str, object]:
    return {
        "type": "function_decoded",
        "event_id": "evt-rsp-read",
        "timestamp": "2026-06-03T00:00:00.200Z",
        "source_frame_id": "rsp-read",
        "slave_address": 0x11,
        "status": "decoded",
        "role": "response",
        "function_code": 0x03,
        "base_function_code": 0x03,
        "shape": "read_registers_response",
        "diagnostics": [],
        "raw_data_hex": "04000A0102",
        "payload": _read_response_payload_record()["payload"],
    }


def _write_request_record() -> dict[str, object]:
    record = _write_payload_record(role="request")
    record.update(
        {
            "type": "function_decoded",
            "event_id": "evt-req-write",
            "timestamp": "2026-06-03T00:00:00.300Z",
            "source_frame_id": "req-write",
            "slave_address": 0x11,
        }
    )
    return record


def _write_response_record() -> dict[str, object]:
    record = _write_payload_record(role="response")
    record.update(
        {
            "type": "function_decoded",
            "event_id": "evt-rsp-write",
            "timestamp": "2026-06-03T00:00:00.400Z",
            "source_frame_id": "rsp-write",
            "slave_address": 0x11,
        }
    )
    return record


def _read_fact() -> TransactionFact:
    return TransactionFact(
        state=TransactionState.CONFIRMED,
        timestamp=2.0,
        slave_address=0x11,
        function_code=0x03,
        table=ModbusTable.HOLDING_REGISTERS,
        start_address=0x006B,
        quantity=2,
        request_frame_id="req-read",
        response_frame_id="rsp-read",
    )


def _write_fact() -> TransactionFact:
    return TransactionFact(
        state=TransactionState.CONFIRMED,
        timestamp=4.0,
        slave_address=0x11,
        function_code=0x06,
        table=ModbusTable.HOLDING_REGISTERS,
        start_address=0x002A,
        quantity=1,
        request_frame_id="req-write",
        response_frame_id="rsp-write",
    )


def _read_response_decode() -> FunctionDecode:
    return FunctionDecode(
        status=FunctionDecodeStatus.DECODED,
        role=MessageRole.RESPONSE,
        function_code=0x03,
        base_function_code=0x03,
        shape=FunctionShape.READ_REGISTERS_RESPONSE,
        diagnostics=(),
        payload=ReadRegistersResponsePayload(
            table=ModbusTable.HOLDING_REGISTERS,
            byte_count=4,
            registers=(0x000A, 0x0102),
        ),
        raw_data=bytes.fromhex("04000A0102"),
    )


def _write_request_decode(*, role: MessageRole) -> FunctionDecode:
    return FunctionDecode(
        status=FunctionDecodeStatus.DECODED,
        role=role,
        function_code=0x06,
        base_function_code=0x06,
        shape=FunctionShape.WRITE_SINGLE,
        diagnostics=(),
        payload=WriteSinglePayload(
            table=ModbusTable.HOLDING_REGISTERS,
            address=0x002A,
            value=0x1234,
            coil_state=None,
        ),
        raw_data=bytes.fromhex("002A1234"),
    )


def _read_response_payload_record() -> dict[str, object]:
    return {
        "status": "decoded",
        "role": "response",
        "function_code": 0x03,
        "base_function_code": 0x03,
        "shape": "read_registers_response",
        "diagnostics": [],
        "raw_data_hex": "04000A0102",
        "payload": {
            "table": "holding_registers",
            "byte_count": 4,
            "registers": [0x000A, 0x0102],
        },
    }


def _write_payload_record(*, role: str) -> dict[str, object]:
    return {
        "status": "decoded",
        "role": role,
        "function_code": 0x06,
        "base_function_code": 0x06,
        "shape": "write_single",
        "diagnostics": [],
        "raw_data_hex": "002A1234",
        "payload": {
            "table": "holding_registers",
            "address": 0x002A,
            "value": 0x1234,
            "coil_state": None,
        },
    }
