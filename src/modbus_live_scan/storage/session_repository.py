"""SQLite repositories for capture sessions and frame evidence."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, replace
from pathlib import Path

from modbus_live_scan.storage import migration


class SessionRepositoryError(RuntimeError):
    """Raised when session evidence cannot be persisted safely."""


@dataclass(frozen=True, slots=True)
class CaptureSessionRecord:
    id: int
    project_id: int
    serial_profile_id: int | None
    started_at: str
    ended_at: str | None
    status: str


@dataclass(frozen=True, slots=True)
class RawFrameEventRecord:
    id: int
    session_id: int
    timestamp_start: str
    timestamp_end: str
    raw_hex: str
    length: int
    timing_status: str
    crc_status: str


@dataclass(frozen=True, slots=True)
class DecodedFrameRecord:
    id: int
    frame_id: int
    slave_address: int
    function_code: int
    direction_inference: str
    decode_status: str
    fields_json: str
    diagnostics_json: str


@dataclass(frozen=True, slots=True)
class TransactionRecord:
    id: int
    session_id: int
    slave_address: int
    function_code: int
    request_frame_id: int | None
    response_frame_id: int | None
    status: str
    confidence: str
    table_name: str | None
    start_address: int | None
    quantity: int | None
    exception_code: int | None


@dataclass(frozen=True, slots=True)
class MapUpdateRecord:
    id: int
    session_id: int
    transaction_id: int | None
    slave_address: int
    table_name: str
    address: int
    raw_value: int | None
    value_width_bits: int
    confidence: str
    source_frame_id: int | None
    created_at: str


class SessionRepository:
    def __init__(self, database: str | Path | sqlite3.Connection) -> None:
        self._owns_connection = not isinstance(database, sqlite3.Connection)
        if self._owns_connection:
            self._conn = sqlite3.connect(Path(database))
            migration.migrate_database(self._conn)
        else:
            self._conn = database

        self._conn.execute("PRAGMA foreign_keys = ON")
        self._require_current_schema()

    def response_timeout_ms(self, session_id: int) -> int:
        row = self._conn.execute(
            """
            SELECT serial_profiles.response_timeout_ms
            FROM capture_sessions
            LEFT JOIN serial_profiles
              ON serial_profiles.id = capture_sessions.serial_profile_id
            WHERE capture_sessions.id = ?
            """,
            (session_id,),
        ).fetchone()
        return int(row[0]) if row is not None and row[0] is not None else 1000

    def __enter__(self) -> SessionRepository:
        return self

    def __exit__(self, _exc_type, _exc, _traceback) -> None:
        self.close()

    def close(self) -> None:
        if self._owns_connection:
            self._conn.close()

    def create_capture_session(
        self,
        *,
        project_id: int,
        serial_profile_id: int | None,
        started_at: str,
        status: str,
    ) -> CaptureSessionRecord:
        def write() -> CaptureSessionRecord:
            cursor = self._conn.execute(
                """
                INSERT INTO capture_sessions(
                    project_id,
                    serial_profile_id,
                    started_at,
                    ended_at,
                    status
                )
                VALUES (?, ?, ?, NULL, ?)
                """,
                (project_id, serial_profile_id, started_at, status),
            )
            return self._capture_session_by_id(cursor.lastrowid)

        return self._run_write(write)

    def close_capture_session(
        self,
        session_id: int,
        *,
        ended_at: str,
        status: str,
    ) -> CaptureSessionRecord:
        def write() -> CaptureSessionRecord:
            self._conn.execute(
                """
                UPDATE capture_sessions
                SET ended_at = ?, status = ?
                WHERE id = ?
                """,
                (ended_at, status, session_id),
            )
            return self._capture_session_by_id(session_id)

        return self._run_write(write)

    def list_capture_sessions(
        self,
        project_id: int | None = None,
    ) -> tuple[CaptureSessionRecord, ...]:
        if project_id is None:
            rows = self._conn.execute(
                """
                SELECT id, project_id, serial_profile_id, started_at, ended_at, status
                FROM capture_sessions
                ORDER BY started_at, id
                """
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT id, project_id, serial_profile_id, started_at, ended_at, status
                FROM capture_sessions
                WHERE project_id = ?
                ORDER BY started_at, id
                """,
                (project_id,),
            ).fetchall()
        return tuple(_capture_session(row) for row in rows)

    def insert_raw_frame_event(self, record: RawFrameEventRecord) -> RawFrameEventRecord:
        return self.insert_raw_frame_events((record,))[0]

    def insert_raw_frame_events(self, records) -> tuple[RawFrameEventRecord, ...]:
        def write() -> tuple[RawFrameEventRecord, ...]:
            inserted: list[RawFrameEventRecord] = []
            for record in records:
                cursor = self._conn.execute(
                    """
                    INSERT INTO frame_events(
                        session_id,
                        timestamp_start,
                        timestamp_end,
                        raw_hex,
                        length,
                        timing_status,
                        crc_status
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.session_id,
                        record.timestamp_start,
                        record.timestamp_end,
                        record.raw_hex,
                        record.length,
                        record.timing_status,
                        record.crc_status,
                    ),
                )
                inserted.append(self._raw_frame_by_id(cursor.lastrowid))
            return tuple(inserted)

        return self._run_write(write)

    def list_raw_frame_events(self, session_id: int) -> tuple[RawFrameEventRecord, ...]:
        rows = self._conn.execute(
            """
            SELECT id,
                   session_id,
                   timestamp_start,
                   timestamp_end,
                   raw_hex,
                   length,
                   timing_status,
                   crc_status
            FROM frame_events
            WHERE session_id = ?
            ORDER BY timestamp_start, id
            """,
            (session_id,),
        ).fetchall()
        return tuple(_raw_frame(row) for row in rows)

    def insert_decoded_frame(self, record: DecodedFrameRecord) -> DecodedFrameRecord:
        def write() -> DecodedFrameRecord:
            cursor = self._conn.execute(
                """
                INSERT INTO decoded_frames(
                    frame_id,
                    slave_address,
                    function_code,
                    direction_inference,
                    decode_status,
                    fields_json
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    record.frame_id,
                    record.slave_address,
                    record.function_code,
                    record.direction_inference,
                    record.decode_status,
                    _decoded_payload_json(record.fields_json, record.diagnostics_json),
                ),
            )
            return self._decoded_frame_by_id(cursor.lastrowid)

        return self._run_write(write)

    def list_decoded_frames(
        self,
        *,
        session_id: int | None = None,
    ) -> tuple[DecodedFrameRecord, ...]:
        if session_id is None:
            rows = self._conn.execute(
                """
                SELECT id,
                       frame_id,
                       slave_address,
                       function_code,
                       direction_inference,
                       decode_status,
                       fields_json
                FROM decoded_frames
                ORDER BY id
                """
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT decoded_frames.id,
                       decoded_frames.frame_id,
                       decoded_frames.slave_address,
                       decoded_frames.function_code,
                       decoded_frames.direction_inference,
                       decoded_frames.decode_status,
                       decoded_frames.fields_json
                FROM decoded_frames
                JOIN frame_events
                  ON frame_events.id = decoded_frames.frame_id
                WHERE frame_events.session_id = ?
                ORDER BY frame_events.timestamp_start, frame_events.id, decoded_frames.id
                """,
                (session_id,),
            ).fetchall()
        return tuple(_decoded_frame(row) for row in rows)

    def insert_transaction(self, record: TransactionRecord) -> TransactionRecord:
        def write() -> TransactionRecord:
            cursor = self._conn.execute(
                """
                INSERT INTO transactions(
                    session_id,
                    slave_address,
                    function_code,
                    request_frame_id,
                    response_frame_id,
                    status,
                    confidence,
                    table_name,
                    start_address,
                    quantity,
                    exception_code
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.session_id,
                    record.slave_address,
                    record.function_code,
                    record.request_frame_id,
                    record.response_frame_id,
                    record.status,
                    record.confidence,
                    record.table_name,
                    record.start_address,
                    record.quantity,
                    record.exception_code,
                ),
            )
            return self._transaction_by_id(cursor.lastrowid)

        return self._run_write(write)

    def insert_map_update(self, record: MapUpdateRecord) -> MapUpdateRecord:
        def write() -> MapUpdateRecord:
            cursor = self._conn.execute(
                """
                INSERT INTO map_updates(
                    session_id,
                    transaction_id,
                    slave_address,
                    table_name,
                    address,
                    raw_value,
                    value_width_bits,
                    confidence,
                    source_frame_id,
                    created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.session_id,
                    record.transaction_id,
                    record.slave_address,
                    record.table_name,
                    record.address,
                    record.raw_value,
                    record.value_width_bits,
                    record.confidence,
                    record.source_frame_id,
                    record.created_at,
                ),
            )
            return replace(record, id=int(cursor.lastrowid))

        return self._run_write(write)

    def list_transactions(self, session_id: int) -> tuple[TransactionRecord, ...]:
        rows = self._conn.execute(
            """
            SELECT id,
                   session_id,
                   slave_address,
                   function_code,
                   request_frame_id,
                   response_frame_id,
                   status,
                   confidence,
                   table_name,
                   start_address,
                   quantity,
                   exception_code
            FROM transactions
            WHERE session_id = ?
            ORDER BY id
            """,
            (session_id,),
        ).fetchall()
        return tuple(_transaction(row) for row in rows)

    def _capture_session_by_id(self, session_id: int) -> CaptureSessionRecord:
        row = self._conn.execute(
            """
            SELECT id, project_id, serial_profile_id, started_at, ended_at, status
            FROM capture_sessions
            WHERE id = ?
            """,
            (session_id,),
        ).fetchone()
        if row is None:
            raise SessionRepositoryError(f"capture session {session_id} does not exist")
        return _capture_session(row)

    def _raw_frame_by_id(self, frame_id: int) -> RawFrameEventRecord:
        row = self._conn.execute(
            """
            SELECT id,
                   session_id,
                   timestamp_start,
                   timestamp_end,
                   raw_hex,
                   length,
                   timing_status,
                   crc_status
            FROM frame_events
            WHERE id = ?
            """,
            (frame_id,),
        ).fetchone()
        if row is None:
            raise SessionRepositoryError(f"raw frame {frame_id} does not exist")
        return _raw_frame(row)

    def _decoded_frame_by_id(self, decoded_frame_id: int) -> DecodedFrameRecord:
        row = self._conn.execute(
            """
            SELECT id,
                   frame_id,
                   slave_address,
                   function_code,
                   direction_inference,
                   decode_status,
                   fields_json
            FROM decoded_frames
            WHERE id = ?
            """,
            (decoded_frame_id,),
        ).fetchone()
        if row is None:
            raise SessionRepositoryError(f"decoded frame {decoded_frame_id} does not exist")
        return _decoded_frame(row)

    def _transaction_by_id(self, transaction_id: int) -> TransactionRecord:
        row = self._conn.execute(
            """
            SELECT id,
                   session_id,
                   slave_address,
                   function_code,
                   request_frame_id,
                   response_frame_id,
                   status,
                   confidence,
                   table_name,
                   start_address,
                   quantity,
                   exception_code
            FROM transactions
            WHERE id = ?
            """,
            (transaction_id,),
        ).fetchone()
        if row is None:
            raise SessionRepositoryError(f"transaction {transaction_id} does not exist")
        return _transaction(row)

    def _require_current_schema(self) -> None:
        version = migration.schema_version(self._conn)
        if version != migration.LATEST_SCHEMA_VERSION:
            raise SessionRepositoryError(
                f"project database schema version {version} is not supported; "
                f"expected {migration.LATEST_SCHEMA_VERSION}"
            )

    def _run_write(self, write):
        if self._owns_connection:
            self._conn.execute("BEGIN")
            try:
                result = write()
            except (SessionRepositoryError, ValueError, sqlite3.Error):
                self._conn.rollback()
                raise
            self._conn.commit()
            return result

        if self._conn.in_transaction:
            self._conn.execute("SAVEPOINT session_repository_write")
            try:
                result = write()
            except (SessionRepositoryError, ValueError, sqlite3.Error):
                self._conn.execute("ROLLBACK TO session_repository_write")
                self._conn.execute("RELEASE session_repository_write")
                raise
            self._conn.execute("RELEASE session_repository_write")
            return result

        self._conn.execute("BEGIN")
        try:
            return write()
        except (SessionRepositoryError, ValueError, sqlite3.Error):
            self._conn.rollback()
            raise


def _capture_session(row) -> CaptureSessionRecord:
    return CaptureSessionRecord(
        id=row[0],
        project_id=row[1],
        serial_profile_id=row[2],
        started_at=row[3],
        ended_at=row[4],
        status=row[5],
    )


def _raw_frame(row) -> RawFrameEventRecord:
    return RawFrameEventRecord(
        id=row[0],
        session_id=row[1],
        timestamp_start=row[2],
        timestamp_end=row[3],
        raw_hex=row[4],
        length=row[5],
        timing_status=row[6],
        crc_status=row[7],
    )


def _decoded_frame(row) -> DecodedFrameRecord:
    fields_json, diagnostics_json = _decoded_payload_parts(row[6])
    return DecodedFrameRecord(
        id=row[0],
        frame_id=row[1],
        slave_address=row[2],
        function_code=row[3],
        direction_inference=row[4],
        decode_status=row[5],
        fields_json=fields_json,
        diagnostics_json=diagnostics_json,
    )


def _transaction(row) -> TransactionRecord:
    return TransactionRecord(
        id=row[0],
        session_id=row[1],
        slave_address=row[2],
        function_code=row[3],
        request_frame_id=row[4],
        response_frame_id=row[5],
        status=row[6],
        confidence=row[7],
        table_name=row[8],
        start_address=row[9],
        quantity=row[10],
        exception_code=row[11],
    )


def _decoded_payload_json(fields_json: str, diagnostics_json: str) -> str:
    json.loads(fields_json)
    json.loads(diagnostics_json)
    # The v1 schema has one decoded_frames JSON column, so diagnostics travel in it.
    return json.dumps(
        {
            "fields_json": fields_json,
            "diagnostics_json": diagnostics_json,
        },
        separators=(",", ":"),
    )


def _decoded_payload_parts(payload_json: str) -> tuple[str, str]:
    payload = json.loads(payload_json)
    if (
        isinstance(payload, dict)
        and isinstance(payload.get("fields_json"), str)
        and isinstance(payload.get("diagnostics_json"), str)
    ):
        return payload["fields_json"], payload["diagnostics_json"]
    return payload_json, "[]"


__all__ = [
    "CaptureSessionRecord",
    "DecodedFrameRecord",
    "MapUpdateRecord",
    "RawFrameEventRecord",
    "SessionRepository",
    "SessionRepositoryError",
    "TransactionRecord",
]
