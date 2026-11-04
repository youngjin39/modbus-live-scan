"""Apply decoded transaction facts to immutable slave maps."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import replace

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
from modbus_live_scan.protocol.function_decode import (
    FunctionDecode,
    FunctionDecodeStatus,
    MessageRole,
    ModbusTable,
    ReadBitsResponsePayload,
    ReadRegistersResponsePayload,
    WriteMultipleRequestPayload,
    WriteMultipleResponsePayload,
    WriteSinglePayload,
)
from modbus_live_scan.protocol.transaction_matcher import TransactionFact, TransactionState

_READ_FUNCTION_CODES = frozenset({0x01, 0x02, 0x03, 0x04})
_WRITE_FUNCTION_CODES = frozenset({0x05, 0x06, 0x0F, 0x10})
_REQUEST_CONFIDENCE_BY_STATE = {
    TransactionState.PENDING_REQUEST: MapConfidence.INFERRED,
    TransactionState.TIMEOUT: MapConfidence.UNPAIRED,
}


def apply_transaction_fact(
    slave_map: SlaveMap,
    fact: TransactionFact,
    *,
    request_decode: FunctionDecode | None = None,
    response_decode: FunctionDecode | None = None,
    observed_at: str | None = None,
) -> SlaveMap:
    if fact.dual_shape and fact.state == TransactionState.PENDING_REQUEST:
        return slave_map
    if fact.state == TransactionState.TIMEOUT and fact.stopped:
        return slave_map
    timestamp = observed_at if observed_at is not None else str(fact.timestamp)
    if (
        (_is_read_range_for_slave(slave_map, fact) or _is_write_range_for_slave(slave_map, fact))
        and fact.state == TransactionState.TIMEOUT
    ):
        cells = tuple(
            replace(cell, status=MapCellStatus.ERROR, error_reason="timeout")
            if cell.table == _domain_table(fact.table)
            and fact.start_address <= cell.address < fact.start_address + fact.quantity
            and cell.raw_value is not None
            else cell
            for cell in slave_map.cells
        )
        slave_map = SlaveMap(slave_address=slave_map.slave_address, cells=cells)
    if _is_read_range_for_slave(slave_map, fact):
        if fact.state == TransactionState.CONFIRMED:
            return _apply_confirmed_read_response(slave_map, fact, response_decode, timestamp)
        if fact.state in _REQUEST_CONFIDENCE_BY_STATE:
            return _mark_range(
                slave_map=slave_map,
                fact=fact,
                status=MapCellStatus.REQUESTED,
                confidence=_REQUEST_CONFIDENCE_BY_STATE[fact.state],
                source_frame_id=fact.request_frame_id,
                timestamp=timestamp,
            )
        if fact.state == TransactionState.EXCEPTION:
            return _mark_range(
                slave_map=slave_map,
                fact=fact,
                status=MapCellStatus.ERROR,
                confidence=MapConfidence.INVALID,
                source_frame_id=fact.response_frame_id or fact.request_frame_id,
                timestamp=timestamp,
            )
        return slave_map
    if _is_write_range_for_slave(slave_map, fact):
        if fact.state == TransactionState.CONFIRMED:
            return _apply_confirmed_write(
                slave_map, fact, request_decode, response_decode, timestamp
            )
        if fact.state == TransactionState.EXCEPTION:
            return _mark_range(
                slave_map=slave_map, fact=fact, status=MapCellStatus.ERROR,
                confidence=MapConfidence.INVALID,
                source_frame_id=fact.response_frame_id or fact.request_frame_id,
                timestamp=timestamp,
            )
    return slave_map


def _apply_confirmed_read_response(
    slave_map: SlaveMap,
    fact: TransactionFact,
    response_decode: FunctionDecode | None,
    timestamp: str,
) -> SlaveMap:
    if not _is_decoded_read_response(fact, response_decode):
        return slave_map

    payload = response_decode.payload
    if isinstance(payload, ReadRegistersResponsePayload):
        return _apply_register_values(
            slave_map,
            fact,
            payload.registers,
            timestamp,
            confidence=MapConfidence.CONFIRMED,
        )
    if isinstance(payload, ReadBitsResponsePayload):
        return _apply_bit_values(
            slave_map,
            fact,
            payload.packed_bits,
            timestamp,
            confidence=MapConfidence.CONFIRMED,
        )
    return slave_map


def _apply_confirmed_write(
    slave_map: SlaveMap,
    fact: TransactionFact,
    request_decode: FunctionDecode | None,
    response_decode: FunctionDecode | None,
    timestamp: str,
) -> SlaveMap:
    if not _is_decoded_write_request(fact, request_decode):
        return slave_map
    if not _is_decoded_write_response_echo(fact, request_decode, response_decode):
        return slave_map

    payload = request_decode.payload
    if isinstance(payload, WriteSinglePayload):
        return _apply_single_write_value(slave_map, fact, payload, timestamp)
    if isinstance(payload, WriteMultipleRequestPayload):
        if payload.table == ModbusTable.COILS:
            return _apply_bit_values(
                slave_map,
                fact,
                payload.raw_values,
                timestamp,
                confidence=MapConfidence.INFERRED,
            )
        return _apply_register_values(
            slave_map,
            fact,
            payload.registers,
            timestamp,
            confidence=MapConfidence.INFERRED,
        )
    return slave_map


def _apply_single_write_value(
    slave_map: SlaveMap,
    fact: TransactionFact,
    payload: WriteSinglePayload,
    timestamp: str,
) -> SlaveMap:
    if payload.table == ModbusTable.COILS:
        if payload.coil_state is None:
            return slave_map
        raw_value = RawValue(value=payload.coil_state, value_width=1)
    else:
        raw_value = RawValue(value=payload.value, value_width=16)

    return _with_updated_cells(
        slave_map,
        fact,
        ((payload.address, raw_value),),
        status=MapCellStatus.OBSERVED,
        confidence=MapConfidence.INFERRED,
        source_frame_id=fact.response_frame_id,
        timestamp=timestamp,
    )


def _apply_register_values(
    slave_map: SlaveMap,
    fact: TransactionFact,
    registers: tuple[int, ...],
    timestamp: str,
    *,
    confidence: MapConfidence,
) -> SlaveMap:
    if fact.quantity is None or len(registers) < fact.quantity:
        return slave_map

    return _with_updated_cells(
        slave_map,
        fact,
        (
            (fact.start_address + offset, RawValue(value=value, value_width=16))
            for offset, value in enumerate(registers[: fact.quantity])
        ),
        status=MapCellStatus.OBSERVED,
        confidence=confidence,
        source_frame_id=fact.response_frame_id,
        timestamp=timestamp,
    )


def _apply_bit_values(
    slave_map: SlaveMap,
    fact: TransactionFact,
    packed_bits: bytes,
    timestamp: str,
    *,
    confidence: MapConfidence,
) -> SlaveMap:
    if fact.quantity is None or len(packed_bits) * 8 < fact.quantity:
        return slave_map

    return _with_updated_cells(
        slave_map,
        fact,
        (
            (
                fact.start_address + offset,
                RawValue(value=_packed_bit(packed_bits, offset), value_width=1),
            )
            for offset in range(fact.quantity)
        ),
        status=MapCellStatus.OBSERVED,
        confidence=confidence,
        source_frame_id=fact.response_frame_id,
        timestamp=timestamp,
    )


def _mark_range(
    *,
    slave_map: SlaveMap,
    fact: TransactionFact,
    status: MapCellStatus,
    confidence: MapConfidence,
    source_frame_id: str | None,
    timestamp: str,
) -> SlaveMap:
    return _with_updated_cells(
        slave_map,
        fact,
        ((fact.start_address + offset, None) for offset in range(fact.quantity)),
        status=status,
        confidence=confidence,
        source_frame_id=source_frame_id,
        timestamp=timestamp,
        preserve_raw_value=True,
    )


def _with_updated_cells(
    slave_map: SlaveMap,
    fact: TransactionFact,
    values: Iterable[tuple[int, RawValue | None]],
    *,
    status: MapCellStatus,
    confidence: MapConfidence,
    source_frame_id: str | None,
    timestamp: str,
    preserve_raw_value: bool = False,
) -> SlaveMap:
    """Rebuild the slave map once per transaction instead of once per cell."""
    table = _domain_table(fact.table)
    existing_by_address = {
        cell.address: cell for cell in slave_map.cells if cell.table == table
    }
    updated: dict[int, MapCell] = {}
    for address, raw_value in values:
        existing = updated.get(address) or existing_by_address.get(address)
        if (
            preserve_raw_value
            and status == MapCellStatus.REQUESTED
            and existing is not None
            and existing.raw_value is not None
        ):
            updated[address] = existing
            continue
        updated[address] = MapCell(
            slave_address=slave_map.slave_address,
            table=table,
            address=address,
            raw_value=(
                existing.raw_value if preserve_raw_value and existing is not None else raw_value
            ),
            observed_range=ObservedRange(
                start_address=fact.start_address,
                quantity=fact.quantity,
                source_frame_id=source_frame_id,
            ),
            status=status,
            confidence=confidence,
            first_seen_at=_first_seen(existing, timestamp),
            last_seen_at=timestamp,
            last_source_frame_id=source_frame_id,
            display=existing.display if existing is not None else DisplayMetadata(),
            annotation=existing.annotation if existing is not None else MapAnnotation(),
            error_reason="exception" if status == MapCellStatus.ERROR else None,
        )

    remaining = tuple(
        cell
        for cell in slave_map.cells
        if cell.table != table or cell.address not in updated
    )
    return SlaveMap(
        slave_address=slave_map.slave_address,
        cells=(*remaining, *updated.values()),
    )


def _is_read_range_for_slave(slave_map: SlaveMap, fact: TransactionFact) -> bool:
    return (
        fact.slave_address == slave_map.slave_address
        and fact.function_code in _READ_FUNCTION_CODES
        and fact.table is not None
        and fact.start_address is not None
        and fact.quantity is not None
        and fact.quantity > 0
    )


def _is_write_range_for_slave(slave_map: SlaveMap, fact: TransactionFact) -> bool:
    return (
        fact.slave_address == slave_map.slave_address
        and fact.function_code in _WRITE_FUNCTION_CODES
        and fact.table is not None
        and fact.start_address is not None
        and fact.quantity is not None
        and fact.quantity > 0
    )


def _is_decoded_read_response(
    fact: TransactionFact,
    response_decode: FunctionDecode | None,
) -> bool:
    if response_decode is None:
        return False
    if fact.response_frame_id is None:
        return False
    if response_decode.status != FunctionDecodeStatus.DECODED:
        return False
    if response_decode.role != MessageRole.RESPONSE:
        return False
    if response_decode.base_function_code != fact.function_code:
        return False

    payload = response_decode.payload
    if isinstance(payload, ReadBitsResponsePayload | ReadRegistersResponsePayload):
        return payload.table == fact.table
    return False


def _is_decoded_write_request(
    fact: TransactionFact,
    request_decode: FunctionDecode | None,
) -> bool:
    if request_decode is None:
        return False
    if request_decode.status != FunctionDecodeStatus.DECODED:
        return False
    if request_decode.role != MessageRole.REQUEST:
        return False
    if request_decode.base_function_code != fact.function_code:
        return False

    payload = request_decode.payload
    if isinstance(payload, WriteSinglePayload):
        return (
            payload.table == fact.table
            and payload.address == fact.start_address
            and fact.quantity == 1
        )
    if isinstance(payload, WriteMultipleRequestPayload):
        return (
            payload.table == fact.table
            and payload.start_address == fact.start_address
            and payload.quantity == fact.quantity
        )
    return False


def _is_decoded_write_response_echo(
    fact: TransactionFact,
    request_decode: FunctionDecode,
    response_decode: FunctionDecode | None,
) -> bool:
    if response_decode is None:
        return False
    if fact.response_frame_id is None:
        return False
    if response_decode.status != FunctionDecodeStatus.DECODED:
        return False
    if response_decode.role != MessageRole.RESPONSE:
        return False
    if response_decode.base_function_code != fact.function_code:
        return False

    request_payload = request_decode.payload
    response_payload = response_decode.payload
    if isinstance(request_payload, WriteSinglePayload) and isinstance(
        response_payload,
        WriteSinglePayload,
    ):
        return _write_single_echo_matches(request_payload, response_payload)
    if isinstance(request_payload, WriteMultipleRequestPayload) and isinstance(
        response_payload,
        WriteMultipleResponsePayload,
    ):
        return (
            request_payload.start_address == response_payload.start_address
            and request_payload.quantity == response_payload.quantity
        )
    return False


def _write_single_echo_matches(
    request_payload: WriteSinglePayload,
    response_payload: WriteSinglePayload,
) -> bool:
    return (
        request_payload.table == response_payload.table
        and request_payload.address == response_payload.address
        and request_payload.value == response_payload.value
        and request_payload.coil_state == response_payload.coil_state
    )


def _domain_table(table: ModbusTable) -> MapTable:
    return MapTable(table.value)


def _packed_bit(packed_bits: bytes, bit_offset: int) -> bool:
    return bool(packed_bits[bit_offset // 8] & (1 << (bit_offset % 8)))


def _first_seen(existing: MapCell | None, timestamp: str) -> str:
    if existing is not None and existing.first_seen_at is not None:
        return existing.first_seen_at
    return timestamp


__all__ = ["apply_transaction_fact"]
