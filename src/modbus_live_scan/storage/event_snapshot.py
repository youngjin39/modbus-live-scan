"""Bounded latest-session evidence snapshots for idle project opening."""

import json

from modbus_live_scan.capture.event_rows import (
    EVENT_ROW_LIMIT,
    decoded_row,
    diagnostic_rows,
    map_update_row,
    raw_row,
    transaction_row,
)
from modbus_live_scan.storage.session_repository import (
    MapUpdateRecord,
    RawFrameEventRecord,
    TransactionRecord,
    _decoded_frame,
    _decoded_payload_parts,
)


def load_latest_event_rows(conn, project_id, *, limit=EVENT_ROW_LIMIT):
    rows = {kind: () for kind in ("raw", "decoded", "transactions", "map_updates", "diagnostics")}
    session = conn.execute(
        "SELECT id FROM capture_sessions WHERE project_id = ? "
        "ORDER BY started_at DESC, id DESC LIMIT 1",
        (project_id,),
    ).fetchone()
    if session is None:
        return rows
    session_id = session[0]
    raw = tuple(
        RawFrameEventRecord(*row)
        for row in reversed(
            conn.execute(
                "SELECT * FROM frame_events WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        )
    )
    decoded = conn.execute(
        "SELECT d.*, f.timestamp_start FROM decoded_frames d JOIN frame_events f "
        "ON f.id = d.frame_id WHERE f.session_id = ? ORDER BY d.id DESC LIMIT ?",
        (session_id, limit),
    ).fetchall()

    def recent_transactions(diagnostic_only=False):
        condition = " AND t.status != 'confirmed'" if diagnostic_only else ""
        return conn.execute(
            "SELECT t.*, COALESCE(r.timestamp_start, q.timestamp_start, s.started_at), "
            "d.fields_json FROM transactions t JOIN capture_sessions s ON s.id=t.session_id "
            "LEFT JOIN frame_events q ON q.id=t.request_frame_id "
            "LEFT JOIN frame_events r ON r.id=t.response_frame_id "
            "LEFT JOIN decoded_frames d ON d.frame_id=t.response_frame_id "
            "WHERE t.session_id=?" + condition + " ORDER BY t.id DESC LIMIT ?",
            (session_id, limit),
        ).fetchall()

    def transaction_records(records):
        result = []
        for row in reversed(records):
            extra = ()
            if row[-1] is not None:
                _fields, diagnostics = _decoded_payload_parts(row[-1])
                extra = tuple(json.loads(diagnostics))
            result.append((TransactionRecord(*row[:-2]), row[-2], extra))
        return tuple(result)

    transactions = recent_transactions()
    updates = conn.execute(
        "SELECT m.*, t.function_code FROM map_updates m "
        "LEFT JOIN transactions t ON t.id=m.transaction_id "
        "WHERE m.session_id=? ORDER BY m.id DESC LIMIT ?",
        (session_id, limit),
    ).fetchall()
    tx = transaction_records(transactions)
    rows["raw"] = tuple(raw_row(frame) for frame in raw)
    rows["decoded"] = tuple(
        decoded_row(_decoded_frame(row[:-1]), row[-1]) for row in reversed(decoded)
    )
    rows["transactions"] = tuple(transaction_row(*record) for record in tx)
    rows["map_updates"] = tuple(
        map_update_row(MapUpdateRecord(*row[:-1]), row[-1]) for row in reversed(updates)
    )
    invalid = tuple(
        RawFrameEventRecord(*row)
        for row in reversed(
            conn.execute(
                "SELECT * FROM frame_events WHERE session_id=? AND "
                "(crc_status != 'valid' OR timing_status != 'complete') ORDER BY id DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        )
    )
    diagnostics = diagnostic_rows(
        raw_frames=invalid, transactions=transaction_records(recent_transactions(True))
    )
    rows["diagnostics"] = tuple(sorted(diagnostics, key=lambda row: row.timestamp))[-limit:]
    return rows
