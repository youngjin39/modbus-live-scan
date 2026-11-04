"""Passive live capture orchestration for fake-serial-testable Modbus RTU sessions."""

from __future__ import annotations

import json as _json
import sqlite3 as _sqlite3
import time as _time
from collections import deque as _deque
from collections.abc import Callable as _Callable
from collections.abc import Mapping as _Mapping
from dataclasses import dataclass, replace
from datetime import UTC as _UTC
from datetime import datetime as _datetime
from pathlib import Path as _Path

from modbus_live_scan.capture import event_rows as _event_rows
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
from modbus_live_scan.protocol.direction_inference import infer_decode
from modbus_live_scan.storage import map_repository as _map_repository
from modbus_live_scan.storage import map_snapshot as _map_snapshot
from modbus_live_scan.storage import migration as _migration
from modbus_live_scan.storage import session_repository as _session_repository

type Clock = _Callable[[], float]
type TimestampFormatter = _Callable[[float], str]
type Database = str | _Path | _sqlite3.Connection

_BIT_TABLES = frozenset({_MapTable.COILS, _MapTable.DISCRETE_INPUTS})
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
        retain_events: bool = True,
        timing_tolerance_seconds: float = 0.0,
    ) -> None:
        self._retain_events = retain_events
        self._timing_tolerance_seconds = timing_tolerance_seconds
        self._owns_connection = not isinstance(database, _sqlite3.Connection)
        if self._owns_connection:
            self._conn = _sqlite3.connect(_Path(database))
            _migration.migrate_database(self._conn)
        else:
            self._conn = database

        self._project_id = project_id
        self._clock = clock
        self._timestamp_formatter = timestamp_formatter or _monotonic_utc_formatter()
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
        self._failure: str | None = None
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
        self._failure = None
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

    def process_available(
        self,
        *,
        max_reads: int | None = None,
        include_events: bool = True,
    ) -> LiveCaptureResult:
        if not self.start():
            msg = "serial worker could not be started"
            raise LiveCaptureError(msg)

        reads = 0
        while max_reads is None or reads < max_reads:
            diagnostic_count = len(self._worker.diagnostics)
            chunk = self._worker.read_once()
            if chunk is None:
                self._record_read_failure(diagnostic_count)
                self._complete_idle_line()
                break
            reads += 1
            self._process_chunk(chunk)

        return self.result(include_events=include_events)

    @property
    def failure(self) -> str | None:
        return self._failure

    def fail(self, message: str) -> None:
        """Record a capture failure before closing the session."""
        if self._failure is None:
            self._failure = message

    @property
    def serial_diagnostics(self) -> tuple[_serial_worker.SerialWorkerDiagnostic, ...]:
        return self._worker.diagnostics

    def drain_raw_frames(self) -> tuple[_session_repository.RawFrameEventRecord, ...]:
        """Return raw frames stored since the previous drain."""
        frames = tuple(self._undrained_raw_frames)
        self._undrained_raw_frames.clear()
        return frames

    def drain_decoded_frames(self) -> tuple[_event_rows.EventLogRow, ...]:
        rows = tuple(self._undrained_decoded_frames)
        self._undrained_decoded_frames.clear()
        return rows

    def drain_transactions(self) -> tuple[_event_rows.EventLogRow, ...]:
        rows = tuple(self._undrained_transactions)
        self._undrained_transactions.clear()
        return rows

    def drain_map_updates(self) -> tuple[_event_rows.EventLogRow, ...]:
        rows = tuple(self._undrained_map_updates)
        self._undrained_map_updates.clear()
        return rows

    def drain_diagnostics(self) -> tuple[_event_rows.EventLogRow, ...]:
        serial = self._worker.diagnostics[self._serial_diagnostics_drained:]
        self._serial_diagnostics_drained += len(serial)
        self._undrained_diagnostics.extend(
            replace(row, timestamp=self._format_timestamp(diagnostic.timestamp_monotonic_seconds))
            for diagnostic in serial
            for row in _event_rows.diagnostic_rows(serial_diagnostics=(diagnostic,))
        )
        rows = tuple(self._undrained_diagnostics)
        self._undrained_diagnostics.clear()
        return rows

    def stop(self) -> LiveCaptureResult:
        if self._session is None:
            self._worker.stop()
            return self._last_result or self.result(status="stopped")

        stopped_at = float(self._clock())
        try:
            self._flush_pending_frame()
            self._handle_facts(self._matcher.expire(stopped_at, all_pending=True))
        except _sqlite3.Error as exc:
            # Pending evidence could not be saved; still release the port and close the session.
            self.fail(f"could not save pending evidence: {exc}")
        finally:
            self._worker.stop()
        self._session = self._session_repo.close_capture_session(
            self._session.id,
            ended_at=self._format_timestamp(stopped_at),
            status="error" if self._failure is not None else "stopped",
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

    def result(
        self,
        *,
        status: str | None = None,
        include_events: bool = True,
    ) -> LiveCaptureResult:
        session_id = self._session.id if self._session is not None else None
        result_status = status or (self._session.status if self._session is not None else "idle")
        return LiveCaptureResult(
            session_id=session_id,
            status=result_status,
            counters=LiveCaptureCounters(
                bytes_read=self._bytes_read,
                raw_frames=self._raw_frame_count,
                valid_frames=self._valid_frames,
                invalid_frames=self._invalid_frames,
                decoded_frames=self._decoded_frame_count,
                transactions=self._transaction_count,
                map_updates=self._map_cell_upserts,
                map_cells=sum(len(slave_map.cells) for slave_map in self._slave_maps.values()),
            ),
            slave_maps=dict(self._slave_maps),
            raw_frames=tuple(self._raw_frames) if include_events else (),
            decoded_frames=tuple(self._decoded_frames) if include_events else (),
            transactions=tuple(self._transactions) if include_events else (),
        )

    def _reset_capture_state(self) -> None:
        # Two maximum frames fit, so a request merged with a 256-byte response can still
        # be separated by CRC instead of being cut at 256 bytes.
        self._assembler = _rtu_frame.RtuFrameAssembler(
            _protocol_profile(self._profile),
            timing_tolerance_seconds=self._timing_tolerance_seconds,
            max_candidate_length=2 * _protocol_constants.MODBUS_RTU_MAX_ADU_LENGTH,
        )
        self._character_seconds = _rtu_frame.character_time_seconds(
            _protocol_profile(self._profile)
        )
        self._last_byte_at: float | None = None
        self._matcher = _transaction_matcher.TransactionMatcher(
            timeout_seconds=self._transaction_timeout_seconds
        )
        self._decodes_by_frame_id: dict[str, _function_decode.FunctionDecode] = {}
        self._slave_maps: dict[int, _SlaveMap] = {
            slave_map.slave_address: slave_map
            for slave_map in _map_snapshot.load_project_slave_maps(
                self._conn, project_id=self._project_id
            )
        }
        self._raw_frames: list[_session_repository.RawFrameEventRecord] = []
        self._decoded_frames: list[_session_repository.DecodedFrameRecord] = []
        self._transactions: list[_session_repository.TransactionRecord] = []
        self._undrained_raw_frames = _deque(maxlen=_event_rows.EVENT_ROW_LIMIT)
        self._undrained_decoded_frames = _deque(maxlen=_event_rows.EVENT_ROW_LIMIT)
        self._undrained_transactions = _deque(maxlen=_event_rows.EVENT_ROW_LIMIT)
        self._undrained_map_updates = _deque(maxlen=_event_rows.EVENT_ROW_LIMIT)
        self._undrained_diagnostics = _deque(maxlen=_event_rows.EVENT_ROW_LIMIT)
        self._serial_diagnostics_drained = 0
        self._raw_frame_count = 0
        self._decoded_frame_count = 0
        self._transaction_count = 0
        self._bytes_read = 0
        self._valid_frames = 0
        self._invalid_frames = 0
        self._map_cell_upserts = 0

    def _record_read_failure(self, diagnostic_count: int) -> None:
        for diagnostic in self._worker.diagnostics[diagnostic_count:]:
            if diagnostic.phase == "read":
                self._failure = f"serial read failed: {diagnostic.message}"
                return

    def _complete_idle_line(self) -> None:
        now = float(self._clock())
        frame = self._assembler.flush_if_idle(now)
        if frame is not None:
            self._process_candidate(frame)
        self._handle_facts(self._matcher.expire(now))

    def _process_chunk(self, chunk: _serial_worker.TimestampedByteChunk) -> None:
        # A read returns just after its last byte arrived, and earlier bytes came in at
        # the line rate, so place each byte back in time before measuring t1.5/t3.5 gaps.
        self._bytes_read += len(chunk.payload)
        last_byte_at = chunk.timestamp_monotonic_seconds
        first_byte_at = last_byte_at - (len(chunk.payload) - 1) * self._character_seconds
        if self._last_byte_at is not None:
            first_byte_at = max(first_byte_at, self._last_byte_at)
        self._last_byte_at = max(last_byte_at, first_byte_at)
        for frame in self._assembler.push(
            first_byte_at,
            chunk.payload,
            byte_interval_seconds=(last_byte_at - first_byte_at) / (len(chunk.payload) - 1)
            if len(chunk.payload) > 1
            else 0.0,
        ):
            self._process_candidate(frame)

    def _flush_pending_frame(self) -> None:
        frame = self._assembler.flush()
        if frame is not None:
            self._process_candidate(frame)

    def _process_candidate(self, candidate: _rtu_frame.RtuFrameCandidate) -> None:
        for frame in _rtu_frame.split_crc_delimited_frames(candidate):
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
        self._raw_frame_count += 1
        self._undrained_raw_frames.append(raw_frame)
        self._undrained_diagnostics.extend(_event_rows.diagnostic_rows(raw_frames=(raw_frame,)))
        if self._retain_events:
            self._raw_frames.append(raw_frame)

        if frame.incomplete or shape.status != _adu.AduStatus.VALID:
            self._invalid_frames += 1
            return
        self._valid_frames += 1
        if shape.slave_address is None or shape.function_code is None:
            return

        decoded = infer_decode(self._matcher, shape, str(raw_frame.id), frame.ended_at)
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
        self._decoded_frame_count += 1
        self._undrained_decoded_frames.append(
            _event_rows.decoded_row(decoded_frame, raw_frame.timestamp_start)
        )
        if self._retain_events:
            self._decoded_frames.append(decoded_frame)
        self._decodes_by_frame_id[str(raw_frame.id)] = decoded

        observed = _transaction_matcher.ObservedFrame(
            frame_id=str(raw_frame.id),
            timestamp=frame.ended_at,
            slave_address=shape.slave_address,
            decoded=decoded,
            event_id=str(decoded_frame.id),
            dual_shape="dual_shape" in decoded.diagnostics,
        )
        self._handle_facts(self._matcher.observe(observed))

    def _handle_facts(self, facts: tuple[_transaction_matcher.TransactionFact, ...]) -> None:
        for fact in facts:
            if fact.state in _SKIPPED_TRANSACTION_STATES:
                self._apply_fact_to_map(fact, transaction_id=None)
                continue
            transaction = self._insert_transaction(fact)
            if transaction is not None:
                self._transaction_count += 1
                timestamp = self._format_timestamp(fact.timestamp)
                self._undrained_transactions.append(
                    _event_rows.transaction_row(transaction, timestamp, fact.diagnostics)
                )
                self._undrained_diagnostics.extend(_event_rows.diagnostic_rows(
                    transactions=((transaction, timestamp, fact.diagnostics),)
                ))
                if self._retain_events:
                    self._transactions.append(transaction)
            self._apply_fact_to_map(
                fact,
                transaction_id=transaction.id if transaction is not None else None,
            )
            # A resolved fact no longer needs the decodes of its frames.
            for frame_id in (fact.request_frame_id, fact.response_frame_id):
                if frame_id is not None:
                    self._decodes_by_frame_id.pop(frame_id, None)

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

    def _apply_fact_to_map(
        self,
        fact: _transaction_matcher.TransactionFact,
        *,
        transaction_id: int | None,
    ) -> None:
        if fact.slave_address is None or not (
            _protocol_constants.MODBUS_SLAVE_ADDRESS_MIN
            <= fact.slave_address
            <= _protocol_constants.MODBUS_SLAVE_ADDRESS_MAX
        ):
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
        self._persist_changed_map_cells(
            previous,
            updated,
            self._format_timestamp(fact.timestamp),
            log_transaction_id=(
                transaction_id
                if fact.state == _transaction_matcher.TransactionState.CONFIRMED
                else None
            ),
            function_code=fact.function_code,
            log_update=fact.state == _transaction_matcher.TransactionState.CONFIRMED,
            count_update=fact.state != _transaction_matcher.TransactionState.PENDING_REQUEST,
        )

    def _persist_changed_map_cells(
        self,
        previous: _SlaveMap,
        updated: _SlaveMap,
        observed_at: str,
        *,
        log_transaction_id: int | None,
        function_code: int | None,
        log_update: bool,
        count_update: bool,
    ) -> None:
        session = self._require_session()
        previous_cells = {cell.identity: cell for cell in previous.cells}
        for cell in updated.cells:
            if previous_cells.get(cell.identity) == cell:
                continue
            slave_map = self._ensure_slave_map(cell, observed_at)
            record = _map_cell_record(slave_map.id, cell, observed_at)
            self._map_repo.upsert_map_cell(record, preserve_display=True)
            if count_update:
                self._map_cell_upserts += 1
            if log_update:
                update = self._session_repo.insert_map_update(
                    _session_repository.MapUpdateRecord(
                        id=0,
                        session_id=session.id,
                        transaction_id=log_transaction_id,
                        slave_address=cell.slave_address,
                        table_name=record.table_name,
                        address=record.address,
                        raw_value=record.raw_value,
                        value_width_bits=record.value_width_bits,
                        confidence=record.confidence,
                        source_frame_id=record.source_frame_id,
                        created_at=observed_at,
                    )
                )

                self._undrained_map_updates.append(
                    _event_rows.map_update_row(update, function_code)
                )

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
        status=cell.status.value,
        error_reason=cell.error_reason,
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


def _monotonic_utc_formatter() -> TimestampFormatter:
    """Format monotonic clock readings as ISO-8601 UTC wall-clock timestamps."""
    wall_offset = _time.time() - _time.monotonic()

    def format_timestamp(value: float) -> str:
        moment = _datetime.fromtimestamp(wall_offset + value, tz=_UTC)
        return moment.strftime("%Y-%m-%dT%H:%M:%S.%fZ")

    return format_timestamp


__all__ = [
    "LiveCaptureCounters",
    "LiveCaptureError",
    "LiveCaptureResult",
    "LiveCaptureService",
]
