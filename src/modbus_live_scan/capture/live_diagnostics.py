"""UI-ready live capture diagnostics records without UI runtime dependencies."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from modbus_live_scan.capture.live_capture import LiveCaptureCounters, LiveCaptureResult
from modbus_live_scan.capture.serial_worker import SerialWorkerDiagnostic
from modbus_live_scan.storage.session_repository import (
    RawFrameEventRecord,
    SessionRepository,
    TransactionRecord,
)

_INFO = "info"
_SUCCESS = "success"
_WARNING = "warning"
_ERROR = "error"

_INFO_MARKER = "status:info"
_SUCCESS_MARKER = "status:success"
_WARNING_MARKER = "status:warning"
_ERROR_MARKER = "status:error"

_CONFIRMED_TRANSACTION_STATUSES = frozenset({"confirmed"})
_ERROR_TRANSACTION_STATUSES = frozenset({"exception"})


@dataclass(frozen=True, slots=True)
class LiveDiagnosticRow:
    display_text: str
    status_text: str
    severity: str
    semantic_marker: str
    evidence_ref: str


@dataclass(frozen=True, slots=True)
class CounterRow:
    label: str
    value: int
    display_text: str
    status_text: str
    severity: str
    semantic_marker: str
    evidence_ref: str


@dataclass(frozen=True, slots=True)
class LiveDiagnosticSummary:
    status_text: str
    semantic_marker: str
    counters: tuple[CounterRow, ...]
    diagnostics: tuple[LiveDiagnosticRow, ...]


def build_live_diagnostics(
    result: LiveCaptureResult,
    *,
    serial_diagnostics: Iterable[SerialWorkerDiagnostic] = (),
    session_repository: SessionRepository | None = None,
    session_id: int | None = None,
) -> LiveDiagnosticSummary:
    resolved_session_id = session_id if session_id is not None else result.session_id
    raw_frames = _raw_frame_records(
        result,
        session_repository=session_repository,
        session_id=resolved_session_id,
    )
    transactions = _transaction_records(
        result,
        session_repository=session_repository,
        session_id=resolved_session_id,
    )

    diagnostics = (
        *_serial_diagnostic_rows(serial_diagnostics),
        *_frame_diagnostic_rows(raw_frames),
        *_transaction_diagnostic_rows(transactions),
    )
    counters = _counter_rows(result.counters)
    status_text, semantic_marker = _summary_status(counters, diagnostics)
    return LiveDiagnosticSummary(
        status_text=status_text,
        semantic_marker=semantic_marker,
        counters=counters,
        diagnostics=diagnostics,
    )


def _raw_frame_records(
    result: LiveCaptureResult,
    *,
    session_repository: SessionRepository | None,
    session_id: int | None,
) -> tuple[RawFrameEventRecord, ...]:
    if session_repository is None or session_id is None:
        return result.raw_frames
    return session_repository.list_raw_frame_events(session_id)


def _transaction_records(
    result: LiveCaptureResult,
    *,
    session_repository: SessionRepository | None,
    session_id: int | None,
) -> tuple[TransactionRecord, ...]:
    if session_repository is None or session_id is None:
        return result.transactions
    return session_repository.list_transactions(session_id)


def _serial_diagnostic_rows(
    diagnostics: Iterable[SerialWorkerDiagnostic],
) -> tuple[LiveDiagnosticRow, ...]:
    return tuple(_serial_diagnostic_row(diagnostic) for diagnostic in diagnostics)


def _serial_diagnostic_row(diagnostic: SerialWorkerDiagnostic) -> LiveDiagnosticRow:
    phase = _slug(diagnostic.phase)
    phase_text = phase.replace("_", " ")
    return LiveDiagnosticRow(
        display_text=(
            f"Serial {phase_text} error: {diagnostic.error_type} - {diagnostic.message}"
        ),
        status_text=f"serial_{phase}_error",
        severity=_ERROR,
        semantic_marker=_ERROR_MARKER,
        evidence_ref=f"serial:{phase}",
    )


def _frame_diagnostic_rows(
    frames: Iterable[RawFrameEventRecord],
) -> tuple[LiveDiagnosticRow, ...]:
    rows = []
    for frame in frames:
        row = _frame_diagnostic_row(frame)
        if row is not None:
            rows.append(row)
    return tuple(rows)


def _frame_diagnostic_row(frame: RawFrameEventRecord) -> LiveDiagnosticRow | None:
    has_crc_error = frame.crc_status != "valid"
    has_timing_error = frame.timing_status != "complete"
    if not has_crc_error and not has_timing_error:
        return None
    if has_crc_error and has_timing_error:
        return LiveDiagnosticRow(
            display_text=(
                f"Frame {frame.id} CRC/timing error: CRC {frame.crc_status}; "
                f"timing {frame.timing_status}; raw {frame.raw_hex}"
            ),
            status_text="frame_crc_timing_error",
            severity=_ERROR,
            semantic_marker=_ERROR_MARKER,
            evidence_ref=f"frame:{frame.id}",
        )
    if has_crc_error:
        return LiveDiagnosticRow(
            display_text=(
                f"Frame {frame.id} CRC error: {frame.crc_status}; "
                f"timing {frame.timing_status}; raw {frame.raw_hex}"
            ),
            status_text="frame_crc_error",
            severity=_ERROR,
            semantic_marker=_ERROR_MARKER,
            evidence_ref=f"frame:{frame.id}",
        )
    return LiveDiagnosticRow(
        display_text=(
            f"Frame {frame.id} timing warning: {frame.timing_status}; "
            f"CRC {frame.crc_status}; raw {frame.raw_hex}"
        ),
        status_text="frame_timing_error",
        severity=_WARNING,
        semantic_marker=_WARNING_MARKER,
        evidence_ref=f"frame:{frame.id}",
    )


def _transaction_diagnostic_rows(
    transactions: Iterable[TransactionRecord],
) -> tuple[LiveDiagnosticRow, ...]:
    rows = []
    for transaction in transactions:
        row = _transaction_diagnostic_row(transaction)
        if row is not None:
            rows.append(row)
    return tuple(rows)


def _transaction_diagnostic_row(
    transaction: TransactionRecord,
) -> LiveDiagnosticRow | None:
    if transaction.status in _CONFIRMED_TRANSACTION_STATUSES:
        return None

    severity = _transaction_severity(transaction.status)
    return LiveDiagnosticRow(
        display_text=_transaction_display_text(transaction),
        status_text=f"transaction_{_slug(transaction.status)}",
        severity=severity,
        semantic_marker=_semantic_marker(severity),
        evidence_ref=f"transaction:{transaction.id}",
    )


def _transaction_display_text(transaction: TransactionRecord) -> str:
    message = (
        f"Transaction {transaction.id} {_slug(transaction.status).replace('_', ' ')}: "
        f"slave {transaction.slave_address} function {transaction.function_code}; "
        f"confidence {transaction.confidence}"
    )
    if transaction.exception_code is not None:
        return f"{message}; exception {transaction.exception_code}"
    return message


def _transaction_severity(status: str) -> str:
    if status in _ERROR_TRANSACTION_STATUSES:
        return _ERROR
    return _WARNING


def _counter_rows(counters: LiveCaptureCounters) -> tuple[CounterRow, ...]:
    return (
        _counter_row(
            label="Bytes",
            value=counters.bytes_read,
            singular="byte",
            plural="bytes",
            status_text="bytes_read",
            severity=_INFO,
        ),
        _counter_row(
            label="Valid frames",
            value=counters.valid_frames,
            singular="valid frame",
            plural="valid frames",
            status_text="valid_frames",
            severity=_SUCCESS if counters.valid_frames else _INFO,
        ),
        _counter_row(
            label="Invalid frames",
            value=counters.invalid_frames,
            singular="invalid frame",
            plural="invalid frames",
            status_text="invalid_frames",
            severity=_ERROR if counters.invalid_frames else _SUCCESS,
        ),
        _counter_row(
            label="Transactions",
            value=counters.transactions,
            singular="transaction",
            plural="transactions",
            status_text="transactions",
            severity=_INFO,
        ),
        _counter_row(
            label="Map updates",
            value=counters.map_updates,
            singular="map update",
            plural="map updates",
            status_text="map_updates",
            severity=_SUCCESS if counters.map_updates else _INFO,
        ),
    )


def _counter_row(
    *,
    label: str,
    value: int,
    singular: str,
    plural: str,
    status_text: str,
    severity: str,
) -> CounterRow:
    return CounterRow(
        label=label,
        value=value,
        display_text=f"{value} {_plural(value, singular, plural)}",
        status_text=status_text,
        severity=severity,
        semantic_marker=_semantic_marker(severity),
        evidence_ref="capture:counters",
    )


def _summary_status(
    counters: tuple[CounterRow, ...],
    diagnostics: tuple[LiveDiagnosticRow, ...],
) -> tuple[str, str]:
    severities = tuple(row.severity for row in diagnostics) + tuple(
        row.severity for row in counters
    )
    if _ERROR in severities:
        return "live_capture_error", _ERROR_MARKER
    if _WARNING in severities:
        return "live_capture_warning", _WARNING_MARKER
    if _SUCCESS in severities:
        return "live_capture_ok", _SUCCESS_MARKER
    return "live_capture_idle", _INFO_MARKER


def _semantic_marker(severity: str) -> str:
    if severity == _ERROR:
        return _ERROR_MARKER
    if severity == _WARNING:
        return _WARNING_MARKER
    if severity == _SUCCESS:
        return _SUCCESS_MARKER
    return _INFO_MARKER


def _plural(value: int, singular: str, plural: str) -> str:
    if value == 1:
        return singular
    return plural


def _slug(value: str) -> str:
    return value.strip().lower().replace(" ", "_").replace("-", "_")


__all__ = [
    "CounterRow",
    "LiveDiagnosticRow",
    "LiveDiagnosticSummary",
    "build_live_diagnostics",
]
