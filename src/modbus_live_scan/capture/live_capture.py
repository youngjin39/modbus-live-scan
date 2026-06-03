"""Passive live capture orchestration for fake-serial-testable Modbus RTU sessions."""

from __future__ import annotations

import copy as _copy
import json as _json
import sqlite3 as _sqlite3
import time as _time
from collections.abc import Callable as _Callable
from collections.abc import Mapping as _Mapping
from dataclasses import dataclass
from pathlib import Path as _Path

from modbus_live_scan.capture import serial_profiles as _serial_profiles
from modbus_live_scan.capture import serial_worker as _serial_worker
from modbus_live_scan.domain import map_update as _map_update
from modbus_live_scan.domain.map import MapCell as _MapCell
from modbus_live_scan.domain.map import MapTable as _MapTable
from modbus_live_scan.domain.map import SlaveMap as _SlaveMap
from modbus_live_scan.protocol import adu as _adu
from modbus_live_scan.protocol import constants as _protocol_constants
from modbus_live_scan.protocol import function_decode as _function_decode
from modbus_live_scan.protocol import rtu_frame as _rtu_frame
from modbus_live_scan.protocol import transaction_matcher as _transaction_matcher
from modbus_live_scan.storage import map_repository as _map_repository
from modbus_live_scan.storage import migration as _migration
from modbus_live_scan.storage import session_repository as _session_repository

type Clock = _Callable[[], float]
type TimestampFormatter = _Callable[[float], str]
type Database = str | _Path | _sqlite3.Connection

_BIT_TABLES = frozenset({_MapTable.COILS, _MapTable.DISCRETE_INPUTS})
_MATCHED_STATES = frozenset(
    {
        _transaction_matcher.TransactionState.CONFIRMED,
        _transaction_matcher.TransactionState.EXCEPTION,
    }
)
_SKIPPED_TRANSACTION_STATES = frozenset(
    {
        _transaction_matcher.TransactionState.PENDING_REQUEST,
    }
)


class LiveCaptureError(RuntimeError):
    """Raised when a passive live capture session cannot be orchestrated."""


@dataclass(frozen=True, slots=True)
class LiveCaptureCounters:
    bytes_read: int = 0
    raw_frames: int = 0
    valid_frames: int = 0
    invalid_frames: int = 0
    decoded_frames: int = 0
    transactions: int = 0
    map_updates: int = 0
    map_cells: int = 0


@dataclass(frozen=True, slots=True)
class LiveCaptureResult:
    session_id: int | None
    status: str
    counters: LiveCaptureCounters
    slave_maps: _Mapping[int, _SlaveMap]
    raw_frames: tuple[_session_repository.RawFrameEventRecord, ...] = ()
    decoded_frames: tuple[_session_repository.DecodedFrameRecord, ...] = ()
    transactions: tuple[_session_repository.TransactionRecord, ...] = ()


class LiveCaptureService:
    def __init__(
        self,
        *,
        database: Database,
        project_id: int,
        serial_profile_id: int | None = None,
        serial: _serial_worker.SerialReader | None = None,
        serial_factory: _serial_worker.SerialFactory | None = None,
        port: str | None = None,
        profile: _serial_profiles.SerialProfile = _serial_profiles.DEFAULT_SERIAL_PROFILE,
        clock: Clock = _time.monotonic,
        timestamp_formatter: TimestampFormatter | None = None,
        transaction_timeout_seconds: float = 1.0,
        read_size: int = _serial_worker.DEFAULT_READ_SIZE,
    ) -> None:
        self._owns_connection = not isinstance(database, _sqlite3.Connection)
        if self._owns_connection:
            self._conn = _sqlite3.connect(_Path(database))
            _migration.migrate_database(self._conn)
        else:
            self._conn = database

        self._project_id = project_id
        self._clock = clock
        self._timestamp_formatter = timestamp_formatter or _default_timestamp
        self._transaction_timeout_seconds = transaction_timeout_seconds
        self._profile = profile
        self._session_repo = _session_repository.SessionRepository(self._conn)
        self._map_repo = _map_repository.MapRepository(self._conn)
        if serial_profile_id is None:
            self._serial_profile_id = self._map_repo.ensure_default_serial_profile().id
        else:
            self._serial_profile_id = serial_profile_id
        self._worker = _serial_worker.SerialRxWorker(
            serial=serial,
            serial_factory=serial_factory,
            port=port,
            profile=profile,
            clock=clock,
            read_size=read_size,
        )
        self._session: _session_repository.CaptureSessionRecord | None = None
        self._last_result: LiveCaptureResult | None = None
        self._reset_capture_state()

    def __enter__(self) -> LiveCaptureService:
        return self

    def __exit__(self, _exc_type, _exc, _traceback) -> None:
        self.close()

    def start(self) -> bool:
        if self._session is not None:
            return True

        self._reset_capture_state()
        started_at = self._format_timestamp(float(self._clock()))
        session = self._session_repo.create_capture_session(
            project_id=self._project_id,
            serial_profile_id=self._serial_profile_id,
            started_at=started_at,
            status="capturing",
        )
        if not self._worker.start():
            self._session_repo.close_capture_session(
                session.id,
                ended_at=started_at,
                status="failed",
            )
            self._commit_if_owned()
            return False

        self._session = session
        return True

    def process_available(self, *, max_reads: int | None = None) -> LiveCaptureResult:
        if not self.start():
            msg = "serial worker could not be started"
            raise LiveCaptureError(msg)

        reads = 0
        while max_reads is None or reads < max_reads:
            chunk = self._worker.read_once()
            if chunk is None:
                break
            reads += 1
            self._process_chunk(chunk)

        return self.result()

    def stop(self) -> LiveCaptureResult:
        if self._session is None:
            self._worker.stop()
            return self._last_result or self.result(status="stopped")

        stopped_at = float(self._clock())
        self._flush_pending_frame()
        self._handle_facts(self._matcher.expire(stopped_at))
        self._worker.stop()
        self._session = self._session_repo.close_capture_session(
            self._session.id,
            ended_at=self._format_timestamp(stopped_at),
            status="stopped",
        )
        result = self.result()
        self._session = None
        self._last_result = result
        self._commit_if_owned()
        return result

    def close(self) -> None:
        self.stop()
        self._commit_if_owned()
        if self._owns_connection:
            self._conn.close()

    def result(self, *, status: str | None = None) -> LiveCaptureResult:
        session_id = self._session.id if self._session is not None else None
        result_status = status or (self._session.status if self._session is not None else "idle")
        return LiveCaptureResult(
            session_id=session_id,
            status=result_status,
            counters=LiveCaptureCounters(
                bytes_read=self._bytes_read,
                raw_frames=len(self._raw_frames),
                valid_frames=self._valid_frames,
                invalid_frames=self._invalid_frames,
                decoded_frames=len(self._decoded_frames),
                transactions=len(self._transactions),
                map_updates=self._map_cell_upserts,
                map_cells=sum(len(slave_map.cells) for slave_map in self._slave_maps.values()),
            ),
            slave_maps=dict(self._slave_maps),
            raw_frames=tuple(self._raw_frames),
            decoded_frames=tuple(self._decoded_frames),
            transactions=tuple(self._transactions),
        )

    def _reset_capture_state(self) -> None:
        self._assembler = _rtu_frame.RtuFrameAssembler(_protocol_profile(self._profile))
        self._matcher = _transaction_matcher.TransactionMatcher(
            timeout_seconds=self._transaction_timeout_seconds
        )
        self._decodes_by_frame_id: dict[str, _function_decode.FunctionDecode] = {}
        self._slave_maps: dict[int, _SlaveMap] = {}
        self._raw_frames: list[_session_repository.RawFrameEventRecord] = []
        self._decoded_frames: list[_session_repository.DecodedFrameRecord] = []
        self._transactions: list[_session_repository.TransactionRecord] = []
        self._bytes_read = 0
        self._valid_frames = 0
        self._invalid_frames = 0
        self._map_cell_upserts = 0

    def _process_chunk(self, chunk: _serial_worker.TimestampedByteChunk) -> None:
        self._bytes_read += len(chunk.payload)
        for frame in self._assembler.push(
            chunk.timestamp_monotonic_seconds,
            chunk.payload,
        ):
            self._process_frame(frame)

    def _flush_pending_frame(self) -> None:
        frame = self._assembler.flush()
        if frame is not None:
            self._process_frame(frame)

    def _process_frame(self, frame: _rtu_frame.RtuFrameCandidate) -> None:
        session = self._require_session()
        shape = _adu.decode_adu(frame.payload)
        raw_frame = self._session_repo.insert_raw_frame_event(
            _session_repository.RawFrameEventRecord(
                id=0,
                session_id=session.id,
                timestamp_start=self._format_timestamp(frame.started_at),
                timestamp_end=self._format_timestamp(frame.ended_at),
                raw_hex=frame.payload.hex().upper(),
                length=len(frame.payload),
                timing_status="incomplete" if frame.incomplete else "complete",
                crc_status=shape.status.value,
            )
        )
        self._raw_frames.append(raw_frame)

        if frame.incomplete or shape.status != _adu.AduStatus.VALID:
            self._invalid_frames += 1
            return
        self._valid_frames += 1
        if shape.slave_address is None or shape.function_code is None:
            return

        decoded = self._infer_decode(shape, str(raw_frame.id), frame.ended_at)
        decoded_frame = self._session_repo.insert_decoded_frame(
            _session_repository.DecodedFrameRecord(
                id=0,
                frame_id=raw_frame.id,
                slave_address=shape.slave_address,
                function_code=shape.function_code,
                direction_inference=decoded.role.value,
                decode_status=decoded.status.value,
                fields_json=_fields_json(decoded),
                diagnostics_json=_diagnostics_json(decoded),
            )
        )
        self._decoded_frames.append(decoded_frame)
        self._decodes_by_frame_id[str(raw_frame.id)] = decoded

        observed = _transaction_matcher.ObservedFrame(
            frame_id=str(raw_frame.id),
            timestamp=frame.ended_at,
            slave_address=shape.slave_address,
            decoded=decoded,
            event_id=str(decoded_frame.id),
        )
        self._handle_facts(self._matcher.observe(observed))

    def _infer_decode(
        self,
        shape: _adu.AduShape,
        frame_id: str,
        timestamp: float,
    ) -> _function_decode.FunctionDecode:
        response_decode = _function_decode.decode_function(
            shape,
            _function_decode.MessageRole.RESPONSE,
        )
        if shape.is_exception_response:
            return response_decode

        request_decode = _function_decode.decode_function(
            shape,
            _function_decode.MessageRole.REQUEST,
        )
        if self._response_would_match(
            frame_id=frame_id,
            timestamp=timestamp,
            slave_address=shape.slave_address,
            response_decode=response_decode,
        ):
            return response_decode
        if request_decode.status == _function_decode.FunctionDecodeStatus.DECODED:
            return request_decode
        if response_decode.status == _function_decode.FunctionDecodeStatus.DECODED:
            return response_decode
        return request_decode

    def _response_would_match(
        self,
        *,
        frame_id: str,
        timestamp: float,
        slave_address: int | None,
        response_decode: _function_decode.FunctionDecode,
    ) -> bool:
        if self._matcher.pending_count == 0 or slave_address is None:
            return False
        trial_matcher = _copy.deepcopy(self._matcher)
        facts = trial_matcher.observe(
            _transaction_matcher.ObservedFrame(
                frame_id=frame_id,
                timestamp=timestamp,
                slave_address=slave_address,
                decoded=response_decode,
            )
        )
        return any(fact.state in _MATCHED_STATES for fact in facts)

    def _handle_facts(self, facts: tuple[_transaction_matcher.TransactionFact, ...]) -> None:
        for fact in facts:
            if fact.state in _SKIPPED_TRANSACTION_STATES:
                continue
            transaction = self._insert_transaction(fact)
            if transaction is not None:
                self._transactions.append(transaction)
            self._apply_fact_to_map(fact)

    def _insert_transaction(
        self,
        fact: _transaction_matcher.TransactionFact,
    ) -> _session_repository.TransactionRecord | None:
        session = self._require_session()
        if fact.slave_address is None or fact.function_code is None:
            return None
        return self._session_repo.insert_transaction(
            _session_repository.TransactionRecord(
                id=0,
                session_id=session.id,
                slave_address=fact.slave_address,
                function_code=fact.function_code,
                request_frame_id=_frame_pk(fact.request_frame_id),
                response_frame_id=_frame_pk(fact.response_frame_id),
                status=fact.state.value,
                confidence=_transaction_confidence(fact),
                table_name=fact.table.value if fact.table is not None else None,
                start_address=fact.start_address,
                quantity=fact.quantity,
                exception_code=fact.exception_code,
            )
        )

    def _apply_fact_to_map(self, fact: _transaction_matcher.TransactionFact) -> None:
        if fact.slave_address is None or fact.slave_address == 0:
            return

        previous = self._slave_maps.get(fact.slave_address) or _SlaveMap(
            slave_address=fact.slave_address
        )
        updated = _map_update.apply_transaction_fact(
            previous,
            fact,
            request_decode=_decode_by_optional_id(self._decodes_by_frame_id, fact.request_frame_id),
            response_decode=_decode_by_optional_id(
                self._decodes_by_frame_id,
                fact.response_frame_id,
            ),
            observed_at=self._format_timestamp(fact.timestamp),
        )
        if updated == previous:
            return

        self._slave_maps[fact.slave_address] = updated
        self._persist_changed_map_cells(previous, updated, self._format_timestamp(fact.timestamp))

    def _persist_changed_map_cells(
        self,
        previous: _SlaveMap,
        updated: _SlaveMap,
        observed_at: str,
    ) -> None:
        for cell in updated.cells:
            existing = previous.get_cell(cell.table, cell.address)
            if existing == cell:
                continue
            slave_map = self._ensure_slave_map(cell, observed_at)
            self._map_repo.upsert_map_cell(_map_cell_record(slave_map.id, cell, observed_at))
            self._map_cell_upserts += 1

    def _ensure_slave_map(
        self,
        cell: _MapCell,
        observed_at: str,
    ) -> _map_repository.SlaveMapRecord:
        existing = self._map_repo.get_slave_map(
            project_id=self._project_id,
            slave_address=cell.slave_address,
        )
        if existing is not None:
            return existing
        return self._map_repo.create_slave_map(
            project_id=self._project_id,
            slave_address=cell.slave_address,
            created_at=observed_at,
            updated_at=observed_at,
        )

    def _require_session(self) -> _session_repository.CaptureSessionRecord:
        if self._session is None:
            msg = "capture session is not started"
            raise LiveCaptureError(msg)
        return self._session

    def _format_timestamp(self, value: float) -> str:
        return self._timestamp_formatter(value)

    def _commit_if_owned(self) -> None:
        if self._owns_connection and self._conn.in_transaction:
            self._conn.commit()


def _protocol_profile(
    profile: _serial_profiles.SerialProfile,
) -> _protocol_constants.SerialProfile:
    return _protocol_constants.SerialProfile(
        baud_rate=profile.baud_rate,
        data_bits=profile.data_bits,
        parity=profile.parity,
        stop_bits=profile.stop_bits,
    )


def _fields_json(decoded: _function_decode.FunctionDecode) -> str:
    return _json.dumps(
        {
            "base_function_code": decoded.base_function_code,
            "function_code": decoded.function_code,
            "payload": _payload_json_record(decoded.payload),
            "raw_data_hex": decoded.raw_data.hex().upper(),
            "role": decoded.role.value,
            "shape": decoded.shape.value,
        },
        separators=(",", ":"),
        sort_keys=True,
    )


def _diagnostics_json(decoded: _function_decode.FunctionDecode) -> str:
    return _json.dumps(list(decoded.diagnostics), separators=(",", ":"))


def _payload_json_record(payload: object) -> dict[str, object] | None:
    if payload is None:
        return None
    if isinstance(payload, _function_decode.ReadRequestPayload):
        return {
            "quantity": payload.quantity,
            "start_address": payload.start_address,
            "table": payload.table.value,
        }
    if isinstance(payload, _function_decode.ReadBitsResponsePayload):
        return {
            "bit_count": payload.bit_count,
            "byte_count": payload.byte_count,
            "packed_bits_hex": payload.packed_bits.hex().upper(),
            "table": payload.table.value,
        }
    if isinstance(payload, _function_decode.ReadRegistersResponsePayload):
        return {
            "byte_count": payload.byte_count,
            "registers": list(payload.registers),
            "table": payload.table.value,
        }
    if isinstance(payload, _function_decode.WriteSinglePayload):
        return {
            "address": payload.address,
            "coil_state": payload.coil_state,
            "table": payload.table.value,
            "value": payload.value,
        }
    if isinstance(payload, _function_decode.WriteMultipleRequestPayload):
        return {
            "byte_count": payload.byte_count,
            "quantity": payload.quantity,
            "raw_values_hex": payload.raw_values.hex().upper(),
            "registers": list(payload.registers),
            "start_address": payload.start_address,
            "table": payload.table.value,
        }
    if isinstance(payload, _function_decode.WriteMultipleResponsePayload):
        return {
            "quantity": payload.quantity,
            "start_address": payload.start_address,
        }
    if isinstance(payload, _function_decode.ExceptionPayload):
        return {
            "base_function_code": payload.base_function_code,
            "exception_code": payload.exception_code,
        }
    if isinstance(payload, _function_decode.RawPayload):
        return {"data_hex": payload.data.hex().upper()}
    return None


def _decode_by_optional_id(
    decodes_by_frame_id: _Mapping[str, _function_decode.FunctionDecode],
    frame_id: str | None,
) -> _function_decode.FunctionDecode | None:
    if frame_id is None:
        return None
    return decodes_by_frame_id.get(frame_id)


def _transaction_confidence(fact: _transaction_matcher.TransactionFact) -> str:
    if fact.state == _transaction_matcher.TransactionState.CONFIRMED:
        return "confirmed"
    if fact.state == _transaction_matcher.TransactionState.EXCEPTION:
        return "invalid"
    if fact.state in {
        _transaction_matcher.TransactionState.TIMEOUT,
        _transaction_matcher.TransactionState.ORPHAN_RESPONSE,
    }:
        return "unpaired"
    return "inferred"


def _map_cell_record(
    slave_map_id: int,
    cell: _MapCell,
    observed_at: str,
) -> _map_repository.MapCellRecord:
    return _map_repository.MapCellRecord(
        id=0,
        slave_map_id=slave_map_id,
        table_name=cell.table.value,
        address=cell.address,
        raw_value=_raw_value(cell),
        value_width_bits=_value_width(cell),
        confidence=cell.confidence.value,
        source_frame_id=_frame_pk(cell.last_source_frame_id),
        last_seen=cell.last_seen_at or observed_at,
        format_rule_id=_format_rule_pk(cell),
    )


def _raw_value(cell: _MapCell) -> int | None:
    if cell.raw_value is None:
        return None
    return int(cell.raw_value.value)


def _value_width(cell: _MapCell) -> int:
    if cell.raw_value is not None:
        return cell.raw_value.value_width
    if cell.table in _BIT_TABLES:
        return 1
    return 16


def _format_rule_pk(cell: _MapCell) -> int | None:
    value = cell.display.format_rule_id
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return None


def _frame_pk(frame_id: str | None) -> int | None:
    if frame_id is None:
        return None
    try:
        return int(frame_id)
    except ValueError:
        return None


def _default_timestamp(value: float) -> str:
    return f"{value:.6f}"


__all__ = [
    "LiveCaptureCounters",
    "LiveCaptureError",
    "LiveCaptureResult",
    "LiveCaptureService",
]
