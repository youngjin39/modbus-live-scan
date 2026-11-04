"""Deterministic replay source for stored Modbus evidence records."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass, replace
from datetime import datetime
from typing import Any

from modbus_live_scan.domain.map import SlaveMap
from modbus_live_scan.domain.map_update import apply_transaction_fact
from modbus_live_scan.protocol.adu import AduStatus, decode_adu
from modbus_live_scan.protocol.direction_inference import infer_decode
from modbus_live_scan.protocol.function_decode import (
    ExceptionPayload,
    FunctionDecode,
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
)
from modbus_live_scan.protocol.transaction_matcher import (
    ObservedFrame,
    TransactionFact,
    TransactionMatcher,
    TransactionState,
)

type ReplayInput = str | Mapping[str, Any]


@dataclass(frozen=True, slots=True)
class ReplayRecord:
    order: int
    sequence: int
    record: Mapping[str, Any]

    @property
    def timestamp(self) -> object:
        return (
            self.record.get("timestamp")
            or self.record.get("captured_at")
            or self.record.get("timestamp_end")
            or self.record.get("timestamp_start")
        )

    @property
    def timestamp_text(self) -> str:
        timestamp = self.timestamp
        if timestamp is None:
            return str(self.sequence)
        return str(timestamp)

    @property
    def sequence_time(self) -> float:
        timestamp = self.timestamp
        if isinstance(timestamp, int | float):
            return float(timestamp)
        return float(self.sequence)

    @property
    def record_id(self) -> str:
        return _record_id(self.record, self.sequence)

    @property
    def kind(self) -> str:
        kind = self.record.get("type")
        if isinstance(kind, str):
            return kind
        return "record"


@dataclass(frozen=True, slots=True)
class ReplayEvent:
    record_id: str
    timestamp: object
    order: int
    kind: str
    record: Mapping[str, Any]


class ReplaySource:
    def __init__(self, records: str | Iterable[ReplayRecord | ReplayInput]) -> None:
        if isinstance(records, str):
            self._records = load_replay_records(records)
        else:
            self._records = tuple(sorted(_ensure_records(records), key=_record_sort_key))
        self._stopped = False

    @classmethod
    def from_jsonl(cls, jsonl: str | Iterable[str]) -> ReplaySource:
        return cls(load_replay_records(jsonl))

    @property
    def stopped(self) -> bool:
        return self._stopped

    def stop(self) -> None:
        self._stopped = True

    def events(self) -> Iterable[ReplayEvent]:
        for replay_record in self._records:
            if self._stopped:
                return
            yield ReplayEvent(
                record_id=replay_record.record_id,
                timestamp=replay_record.timestamp,
                order=replay_record.order,
                kind=replay_record.kind,
                record=replay_record.record,
            )


def load_replay_records(records: str | Iterable[ReplayInput]) -> tuple[ReplayRecord, ...]:
    loaded: list[ReplayRecord] = []
    for sequence, record in enumerate(_iter_record_objects(records)):
        loaded.append(
            ReplayRecord(
                order=_record_order(record, sequence),
                sequence=sequence,
                record=record,
            )
        )
    return tuple(sorted(loaded, key=_record_sort_key))


def replay_to_slave_map(
    records: str | Iterable[ReplayRecord | ReplayInput],
    *,
    slave_address: int,
    initial_map: SlaveMap | None = None,
    response_timeout_seconds: float | None = None,
) -> SlaveMap:
    source = ReplaySource(records)
    slave_map = initial_map if initial_map is not None else SlaveMap(slave_address=slave_address)
    sessions: dict[tuple[object, object], tuple[TransactionMatcher, dict[str, FunctionDecode]]] = {}

    events = tuple(source.events())
    if events and all(_is_transaction_record(event.record) for event in events) and not any(
        event.record.get("request_decode") or event.record.get("response_decode")
        for event in events
    ):
        msg = "Transaction-only logs contain no values; replay a raw or decoded frame log instead."
        raise ValueError(msg)

    for sequence_time, event in enumerate(events):
        session_key = (event.record.get("project_id"), event.record.get("session_id"))
        if session_key not in sessions:
            timeout = response_timeout_seconds
            if timeout is None:
                timeout_ms = event.record.get("response_timeout_ms")
                timeout = float(timeout_ms) / 1000 if timeout_ms is not None else 1.0
            sessions[session_key] = (TransactionMatcher(timeout_seconds=timeout), {})
        matcher, decodes_by_frame_id = sessions[session_key]
        if event.kind == "raw_frame":
            normalized = _raw_frame_event(
                event, matcher, _export_time(event.timestamp, float(sequence_time))
            )
            if normalized is None:
                continue
            event = normalized
        if event.kind in {"raw_frame", "decoded_frame"}:
            sequence_time = _export_time(event.timestamp, float(sequence_time))
        if _is_function_decoded_record(event.record):
            slave_map = _apply_function_decoded_event(
                slave_map,
                event,
                float(sequence_time),
                matcher,
                decodes_by_frame_id,
            )
        elif _is_transaction_record(event.record):
            slave_map = _apply_transaction_record(slave_map, event, float(sequence_time))

    return slave_map


def _apply_function_decoded_event(
    slave_map: SlaveMap,
    event: ReplayEvent,
    sequence_time: float,
    matcher: TransactionMatcher,
    decodes_by_frame_id: dict[str, FunctionDecode],
) -> SlaveMap:
    decoded = function_decode_from_record(event.record)
    frame_id = _frame_id(event.record, event.record_id)
    decodes_by_frame_id[frame_id] = decoded
    frame = ObservedFrame(
        frame_id=frame_id,
        timestamp=sequence_time,
        slave_address=_required_int(event.record, "slave_address"),
        decoded=decoded,
        event_id=event.record_id,
        dual_shape="dual_shape" in decoded.diagnostics,
    )
    updated = slave_map
    for fact in matcher.observe(frame):
        if fact.state == TransactionState.PENDING_REQUEST:
            continue
        updated = apply_transaction_fact(
            updated,
            fact,
            request_decode=_decode_by_optional_id(decodes_by_frame_id, fact.request_frame_id),
            response_decode=_decode_by_optional_id(decodes_by_frame_id, fact.response_frame_id),
            observed_at=str(event.timestamp),
        )
    return updated


def _apply_transaction_record(
    slave_map: SlaveMap,
    event: ReplayEvent,
    sequence_time: float,
) -> SlaveMap:
    fact = transaction_fact_from_record(event.record, timestamp=sequence_time)
    return apply_transaction_fact(
        slave_map,
        fact,
        request_decode=_optional_decode(event.record.get("request_decode")),
        response_decode=_optional_decode(event.record.get("response_decode")),
        observed_at=str(event.timestamp),
    )


def function_decode_from_record(record: Mapping[str, Any]) -> FunctionDecode:
    if record.get("type") == "decoded_frame":
        fields = record.get("fields")
        if not isinstance(fields, Mapping):
            msg = "decoded frame fields must contain the stored decode payload"
            raise ValueError(msg)
        record = {
            **fields,
            "status": record.get("decode_status"),
            "role": record.get("direction_inference"),
            "diagnostics": record.get("diagnostics", ()),
        }
    payload_record = _payload_record(record)
    return FunctionDecode(
        status=FunctionDecodeStatus(_required_string(record, "status")),
        role=MessageRole(_required_string(record, "role")),
        function_code=_optional_int(record.get("function_code")),
        base_function_code=_optional_int(record.get("base_function_code")),
        shape=FunctionShape(_required_string(record, "shape")),
        diagnostics=tuple(_string_sequence(record.get("diagnostics", ()))),
        payload=_function_payload(FunctionShape(_required_string(record, "shape")), payload_record),
        raw_data=_bytes_from_hex(record.get("raw_data_hex") or record.get("raw_data")),
    )


def transaction_fact_from_record(record: Mapping[str, Any], *, timestamp: float) -> TransactionFact:
    table = record.get("table", record.get("table_name"))
    return TransactionFact(
        state=TransactionState(_required_string(record, "status")),
        timestamp=timestamp,
        slave_address=_optional_int(record.get("slave_address")),
        function_code=_optional_int(record.get("function_code")),
        table=ModbusTable(table) if isinstance(table, str) else None,
        start_address=_optional_int(record.get("start_address")),
        quantity=_optional_int(record.get("quantity")),
        request_frame_id=_optional_string(record.get("request_frame_id")),
        response_frame_id=_optional_string(record.get("response_frame_id")),
        exception_code=_optional_int(record.get("exception_code")),
        diagnostics=tuple(_string_sequence(record.get("diagnostics", ()))),
    )


def _function_payload(shape: FunctionShape, payload: Mapping[str, Any] | None) -> object | None:
    if payload is None:
        return None
    if shape == FunctionShape.READ_REQUEST:
        return ReadRequestPayload(
            table=ModbusTable(_required_string(payload, "table")),
            start_address=_required_int(payload, "start_address"),
            quantity=_required_int(payload, "quantity"),
        )
    if shape == FunctionShape.READ_REGISTERS_RESPONSE:
        registers = payload.get("registers", ())
        return ReadRegistersResponsePayload(
            table=ModbusTable(_required_string(payload, "table")),
            byte_count=_required_int(payload, "byte_count"),
            registers=tuple(_int_sequence(registers)),
        )
    if shape == FunctionShape.READ_BITS_RESPONSE:
        return ReadBitsResponsePayload(
            table=ModbusTable(_required_string(payload, "table")),
            byte_count=_required_int(payload, "byte_count"),
            bit_count=_required_int(payload, "bit_count"),
            packed_bits=_payload_bytes(payload, "packed_bits"),
        )
    if shape == FunctionShape.WRITE_SINGLE:
        return WriteSinglePayload(
            table=ModbusTable(_required_string(payload, "table")),
            address=_required_int(payload, "address"),
            value=_required_int(payload, "value"),
            coil_state=_optional_bool(payload.get("coil_state")),
        )
    if shape == FunctionShape.WRITE_MULTIPLE_REQUEST:
        return WriteMultipleRequestPayload(
            table=ModbusTable(_required_string(payload, "table")),
            start_address=_required_int(payload, "start_address"),
            quantity=_required_int(payload, "quantity"),
            byte_count=_required_int(payload, "byte_count"),
            raw_values=_payload_bytes(payload, "raw_values"),
            registers=tuple(_int_sequence(payload.get("registers", ()))),
        )
    if shape == FunctionShape.WRITE_MULTIPLE_RESPONSE:
        return WriteMultipleResponsePayload(
            start_address=_required_int(payload, "start_address"),
            quantity=_required_int(payload, "quantity"),
        )
    if shape == FunctionShape.EXCEPTION_RESPONSE:
        return ExceptionPayload(
            base_function_code=_optional_int(payload.get("base_function_code")),
            exception_code=_optional_int(payload.get("exception_code")),
        )
    if shape == FunctionShape.RAW:
        return RawPayload(data=_payload_bytes(payload, "data"))
    return None


def _optional_decode(value: object) -> FunctionDecode | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        msg = "embedded decode must be a JSON object"
        raise ValueError(msg)
    return function_decode_from_record(value)


def _decode_by_optional_id(
    decodes_by_frame_id: Mapping[str, FunctionDecode],
    frame_id: str | None,
) -> FunctionDecode | None:
    if frame_id is None:
        return None
    return decodes_by_frame_id.get(frame_id)


def _iter_record_objects(records: str | Iterable[ReplayInput]) -> Iterable[Mapping[str, Any]]:
    if isinstance(records, str):
        for line_number, line in enumerate(records.splitlines(), start=1):
            stripped = line.strip()
            if stripped:
                yield _json_line_to_record(stripped, line_number)
        return

    for sequence, record in enumerate(records, start=1):
        if isinstance(record, str):
            yield _json_line_to_record(record, sequence)
        elif isinstance(record, Mapping):
            yield dict(record)
        else:
            msg = f"replay record {sequence} must be a JSON object or JSON string"
            raise ValueError(msg)


def _json_line_to_record(line: str, line_number: int) -> Mapping[str, Any]:
    try:
        record = json.loads(line)
    except json.JSONDecodeError as exc:
        msg = f"replay JSONL line {line_number} is invalid JSON"
        raise ValueError(msg) from exc
    if not isinstance(record, Mapping):
        msg = f"replay JSONL line {line_number} must contain a JSON object"
        raise ValueError(msg)
    return dict(record)


def _ensure_records(records: Iterable[ReplayRecord | ReplayInput]) -> tuple[ReplayRecord, ...]:
    replay_records: list[ReplayRecord] = []
    pending_inputs: list[ReplayInput] = []
    for record in records:
        if isinstance(record, ReplayRecord):
            replay_records.append(record)
        else:
            pending_inputs.append(record)
    return tuple((*replay_records, *load_replay_records(pending_inputs)))


def _record_sort_key(record: ReplayRecord) -> tuple[int, float, str, int, int]:
    timestamp = record.timestamp
    if isinstance(timestamp, int | float):
        return (0, float(timestamp), "", record.order, record.sequence)
    if timestamp is None:
        return (2, float(record.sequence), "", record.order, record.sequence)
    return (1, 0.0, str(timestamp), record.order, record.sequence)


def _record_order(record: Mapping[str, Any], sequence: int) -> int:
    order = record.get("order")
    if isinstance(order, int):
        return order
    return sequence


def _record_id(record: Mapping[str, Any], sequence: int) -> str:
    for key in ("event_id", "record_id", "transaction_id", "frame_id", "id"):
        value = record.get(key)
        if value is not None:
            return str(value)
    return f"replay-{sequence}"


def _is_function_decoded_record(record: Mapping[str, Any]) -> bool:
    return record.get("type") in {"function_decoded", "decoded_function", "decoded_frame"}


def _export_time(timestamp: object, fallback: float) -> float:
    if isinstance(timestamp, int | float):
        return float(timestamp)
    if isinstance(timestamp, str):
        try:
            return datetime.fromisoformat(timestamp).timestamp()
        except ValueError:
            pass
    return fallback


def _raw_frame_event(
    event: ReplayEvent, matcher: TransactionMatcher, timestamp: float,
) -> ReplayEvent | None:
    if event.record.get("timing_status") == "incomplete":
        return None
    adu = decode_adu(_bytes_from_hex(event.record.get("raw_hex")))
    if adu.status != AduStatus.VALID or not adu.is_mappable_address:
        return None
    decoded = infer_decode(matcher, adu, event.record_id, timestamp)
    return replace(
        event,
        record={
            **asdict(decoded),
            "type": "function_decoded",
            "frame_id": event.record_id,
            "slave_address": adu.slave_address,
        },
    )


def _is_transaction_record(record: Mapping[str, Any]) -> bool:
    return record.get("type") in {"transaction", "transaction_fact"}


def _frame_id(record: Mapping[str, Any], fallback: str) -> str:
    source_frame_id = record.get("source_frame_id")
    if source_frame_id is not None:
        return str(source_frame_id)
    return fallback


def _payload_record(record: Mapping[str, Any]) -> Mapping[str, Any] | None:
    payload = record.get("payload")
    if payload is None:
        return None
    if not isinstance(payload, Mapping):
        msg = "function decode payload must be a JSON object"
        raise ValueError(msg)
    return payload


def _payload_bytes(payload: Mapping[str, Any], key: str) -> bytes:
    value = payload.get(key)
    if value is not None:
        return _bytes_from_hex(value)
    return _bytes_from_hex(payload.get(f"{key}_hex"))


def _bytes_from_hex(value: object) -> bytes:
    if value is None:
        return b""
    if isinstance(value, bytes):
        return value
    if isinstance(value, str):
        return bytes.fromhex(value)
    msg = "byte fields must be hex strings"
    raise ValueError(msg)


def _required_string(record: Mapping[str, Any], key: str) -> str:
    value = record.get(key)
    if not isinstance(value, str):
        msg = f"{key} is required"
        raise ValueError(msg)
    return value


def _required_int(record: Mapping[str, Any], key: str) -> int:
    value = record.get(key)
    if not isinstance(value, int):
        msg = f"{key} is required"
        raise ValueError(msg)
    return value


def _optional_int(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, int):
        return value
    msg = "integer field must be an int or null"
    raise ValueError(msg)


def _optional_string(value: object) -> str | None:
    if value is None:
        return None
    return str(value)


def _optional_bool(value: object) -> bool | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    msg = "boolean field must be a bool or null"
    raise ValueError(msg)


def _int_sequence(value: object) -> Iterable[int]:
    if not isinstance(value, Iterable) or isinstance(value, str | bytes):
        msg = "integer sequence field must be a JSON array"
        raise ValueError(msg)
    for item in value:
        if not isinstance(item, int):
            msg = "integer sequence items must be ints"
            raise ValueError(msg)
        yield item


def _string_sequence(value: object) -> Iterable[str]:
    if not isinstance(value, Iterable) or isinstance(value, str | bytes):
        msg = "string sequence field must be a JSON array"
        raise ValueError(msg)
    for item in value:
        if not isinstance(item, str):
            msg = "string sequence items must be strings"
            raise ValueError(msg)
        yield item


__all__ = [
    "ReplayEvent",
    "ReplayRecord",
    "ReplaySource",
    "function_decode_from_record",
    "load_replay_records",
    "replay_to_slave_map",
    "transaction_fact_from_record",
]
