"""Bounded, immutable event rows shared by capture and the GUI."""

from __future__ import annotations

from dataclasses import dataclass

from modbus_live_scan.storage.session_repository import (
    DecodedFrameRecord,
    MapUpdateRecord,
    RawFrameEventRecord,
    TransactionRecord,
)

EVENT_ROW_LIMIT = 5000


@dataclass(frozen=True, slots=True)
class EventLogRow:
    timestamp: str = ""
    slave: int | None = None
    function: int | None = None
    status: str = ""
    confidence: str = ""
    summary: str = ""
    evidence_id: str = ""
    raw_hex: str = ""
    crc: str = ""
    timing: str = ""
    direction: str = ""
    table_name: str | None = None
    start_address: int | None = None
    quantity: int = 0


def raw_row(frame: RawFrameEventRecord) -> EventLogRow:
    payload = bytes.fromhex(frame.raw_hex)
    return EventLogRow(
        timestamp=frame.timestamp_start,
        slave=payload[0] if payload else None,
        function=payload[1] if len(payload) > 1 else None,
        status=frame.crc_status,
        confidence="invalid" if frame.crc_status != "valid" else "inferred",
        summary=f"{frame.length} bytes; {frame.timing_status}",
        evidence_id=f"frame:{frame.id}",
        raw_hex=frame.raw_hex,
        crc=frame.crc_status,
        timing=frame.timing_status,
    )


def decoded_row(record: DecodedFrameRecord, timestamp: str) -> EventLogRow:
    return EventLogRow(
        timestamp=timestamp,
        slave=record.slave_address,
        function=record.function_code,
        status=record.decode_status,
        confidence="inferred",
        summary=record.fields_json,
        evidence_id=f"frame:{record.frame_id}",
        direction=record.direction_inference,
    )


def transaction_row(record: TransactionRecord, timestamp: str, diagnostics=()) -> EventLogRow:
    return EventLogRow(
        timestamp=timestamp,
        slave=record.slave_address,
        function=record.function_code,
        status=record.status,
        confidence=record.confidence,
        summary=(
            f"{record.table_name or 'unknown table'}; address {record.start_address}; "
            f"quantity {record.quantity}"
        )
        + (f"; {', '.join(diagnostics)}" if diagnostics else ""),
        evidence_id=f"transaction:{record.id}",
        table_name=record.table_name,
        start_address=record.start_address,
        quantity=record.quantity or 0,
    )


def map_update_row(record: MapUpdateRecord, function: int | None) -> EventLogRow:
    return EventLogRow(
        timestamp=record.created_at,
        slave=record.slave_address,
        function=function,
        status="observed",
        confidence=record.confidence,
        summary=f"{record.table_name} address {record.address}: {record.raw_value}",
        evidence_id=f"transaction:{record.transaction_id}"
        if record.transaction_id
        else f"frame:{record.source_frame_id}",
        table_name=record.table_name,
        start_address=record.address,
        quantity=1,
    )


def diagnostic_rows(
    raw_frames=(), transactions=(), serial_diagnostics=()
) -> tuple[EventLogRow, ...]:
    # Import lazily: live_diagnostics also exposes the capture service's result type.
    from modbus_live_scan.capture.live_diagnostics import (
        _frame_diagnostic_row,
        _serial_diagnostic_row,
        _transaction_diagnostic_row,
    )

    rows = []
    for frame in raw_frames:
        diagnostic = _frame_diagnostic_row(frame)
        if diagnostic is not None:
            source = raw_row(frame)
            rows.append(
                EventLogRow(
                    timestamp=source.timestamp,
                    slave=source.slave,
                    function=source.function,
                    status=diagnostic.status_text,
                    confidence="invalid",
                    summary=diagnostic.display_text,
                    evidence_id=diagnostic.evidence_ref,
                )
            )
    for record, timestamp, extra in transactions:
        diagnostic = _transaction_diagnostic_row(record)
        if diagnostic is not None:
            rows.append(
                EventLogRow(
                    timestamp=timestamp,
                    slave=record.slave_address,
                    function=record.function_code,
                    status=diagnostic.status_text,
                    confidence=record.confidence,
                    summary=diagnostic.display_text + ("; " + ", ".join(extra) if extra else ""),
                    evidence_id=diagnostic.evidence_ref,
                )
            )
    for diagnostic in serial_diagnostics:
        row = _serial_diagnostic_row(diagnostic)
        rows.append(
            EventLogRow(
                status=row.status_text,
                confidence="invalid",
                summary=row.display_text,
                evidence_id=row.evidence_ref,
            )
        )
    return tuple(rows)
