"""Read-only JSONL export for stored Modbus event logs."""

from __future__ import annotations

import json
import sqlite3

from modbus_live_scan.storage.session_repository import (
    DecodedFrameRecord,
    RawFrameEventRecord,
    SessionRepository,
    TransactionRecord,
)


def export_raw_frame_events_jsonl(
    repository: SessionRepository,
    *,
    project_id: int,
    session_id: int,
) -> str:
    if not _session_belongs_to_project(
        repository,
        project_id=project_id,
        session_id=session_id,
    ):
        return ""

    timeout_ms = repository.response_timeout_ms(session_id)
    records = (
        {**_raw_frame_json(project_id=project_id, frame=frame), "response_timeout_ms": timeout_ms}
        for frame in repository.list_raw_frame_events(session_id)
    )
    return _jsonl(records)


def export_decoded_frame_events_jsonl(
    repository: SessionRepository,
    *,
    project_id: int,
    session_id: int,
) -> str:
    if not _session_belongs_to_project(
        repository,
        project_id=project_id,
        session_id=session_id,
    ):
        return ""

    timeout_ms = repository.response_timeout_ms(session_id)
    raw_frames = {frame.id: frame for frame in repository.list_raw_frame_events(session_id)}
    records = (
        {
            **_decoded_frame_json(
                project_id=project_id,
                session_id=session_id,
                frame=frame,
                raw_frame=raw_frames[frame.frame_id],
            ),
            "response_timeout_ms": timeout_ms,
        }
        for frame in repository.list_decoded_frames(session_id=session_id)
    )
    return _jsonl(records)


def export_transaction_events_jsonl(
    repository: SessionRepository,
    *,
    project_id: int,
    session_id: int,
) -> str:
    if not _session_belongs_to_project(
        repository,
        project_id=project_id,
        session_id=session_id,
    ):
        return ""

    records = (
        _transaction_json(project_id=project_id, transaction=transaction)
        for transaction in repository.list_transactions(session_id)
    )
    return _jsonl(records)


def export_map_update_events_jsonl(
    connection: sqlite3.Connection,
    *,
    project_id: int,
    session_id: int,
) -> str:
    rows = connection.execute(
        """
        SELECT map_updates.id,
               capture_sessions.project_id,
               map_updates.session_id,
               map_updates.transaction_id,
               map_updates.slave_address,
               map_updates.table_name,
               map_updates.address,
               map_updates.raw_value,
               map_updates.value_width_bits,
               map_updates.confidence,
               map_updates.source_frame_id,
               map_updates.created_at
        FROM map_updates
        JOIN capture_sessions
          ON capture_sessions.id = map_updates.session_id
        WHERE capture_sessions.project_id = ?
          AND map_updates.session_id = ?
        ORDER BY map_updates.created_at, map_updates.id
        """,
        (project_id, session_id),
    ).fetchall()
    records = (_map_update_json(row) for row in rows)
    return _jsonl(records)


def _raw_frame_json(
    *,
    project_id: int,
    frame: RawFrameEventRecord,
) -> dict[str, object]:
    return {
        "type": "raw_frame",
        "project_id": project_id,
        "session_id": frame.session_id,
        "frame_id": frame.id,
        "timestamp_start": frame.timestamp_start,
        "timestamp_end": frame.timestamp_end,
        "raw_hex": frame.raw_hex,
        "length": frame.length,
        "timing_status": frame.timing_status,
        "crc_status": frame.crc_status,
    }


def _decoded_frame_json(
    *,
    project_id: int,
    session_id: int,
    frame: DecodedFrameRecord,
    raw_frame: RawFrameEventRecord,
) -> dict[str, object]:
    return {
        "type": "decoded_frame",
        "project_id": project_id,
        "session_id": session_id,
        "decoded_frame_id": frame.id,
        "frame_id": frame.frame_id,
        "timestamp_start": raw_frame.timestamp_start,
        "timestamp_end": raw_frame.timestamp_end,
        "slave_address": frame.slave_address,
        "function_code": frame.function_code,
        "direction_inference": frame.direction_inference,
        "decode_status": frame.decode_status,
        "fields": json.loads(frame.fields_json),
        "diagnostics": json.loads(frame.diagnostics_json),
    }


def _transaction_json(
    *,
    project_id: int,
    transaction: TransactionRecord,
) -> dict[str, object]:
    return {
        "type": "transaction",
        "project_id": project_id,
        "session_id": transaction.session_id,
        "transaction_id": transaction.id,
        "slave_address": transaction.slave_address,
        "function_code": transaction.function_code,
        "request_frame_id": transaction.request_frame_id,
        "response_frame_id": transaction.response_frame_id,
        "status": transaction.status,
        "confidence": transaction.confidence,
        "table": transaction.table_name,
        "start_address": transaction.start_address,
        "quantity": transaction.quantity,
        "exception_code": transaction.exception_code,
    }


def _map_update_json(row) -> dict[str, object]:
    return {
        "type": "map_update",
        "project_id": row[1],
        "session_id": row[2],
        "update_id": row[0],
        "transaction_id": row[3],
        "slave_address": row[4],
        "table": row[5],
        "address": row[6],
        "raw_value": row[7],
        "value_width_bits": row[8],
        "confidence": row[9],
        "source_frame_id": row[10],
        "created_at": row[11],
    }


def _jsonl(records) -> str:
    return "".join(
        f"{json.dumps(record, ensure_ascii=False, separators=(',', ':'))}\n" for record in records
    )


def _session_belongs_to_project(
    repository: SessionRepository,
    *,
    project_id: int,
    session_id: int,
) -> bool:
    return any(
        session.id == session_id
        for session in repository.list_capture_sessions(project_id=project_id)
    )


__all__ = [
    "export_decoded_frame_events_jsonl",
    "export_map_update_events_jsonl",
    "export_raw_frame_events_jsonl",
    "export_transaction_events_jsonl",
]
