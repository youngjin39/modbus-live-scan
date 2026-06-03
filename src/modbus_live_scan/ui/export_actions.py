"""Replay-safe export actions and diagnostics summaries for UI binding."""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from dataclasses import dataclass

from modbus_live_scan.export.csv_maps import (
    MapExportSelection,
    export_selected_maps_csv,
)
from modbus_live_scan.export.jsonl_logs import (
    export_decoded_frame_events_jsonl,
    export_map_update_events_jsonl,
    export_raw_frame_events_jsonl,
    export_transaction_events_jsonl,
)
from modbus_live_scan.storage.map_repository import MapRepository
from modbus_live_scan.storage.session_repository import SessionRepository

RX_ONLY_STATUS_TEXT = "RX-only"
_SUCCESS_MARKER = "status:success"
_WARNING_MARKER = "status:warning"
_ERROR_MARKER = "status:error"
_RX_ONLY_MARKER = "status:rx-only"
_SUPPORTED_LOG_TYPES = ("raw", "decoded", "transaction", "map_update")


@dataclass(frozen=True, slots=True)
class ActionStatus:
    status_text: str
    semantic_marker: str


@dataclass(frozen=True, slots=True)
class DiagnosticRow:
    display_text: str
    status_text: str
    semantic_marker: str
    evidence_ref: str


@dataclass(frozen=True, slots=True)
class ExportActionResult:
    content: str
    format: str
    export_type: str
    log_type: str | None
    status_text: str
    semantic_marker: str
    diagnostics: tuple[DiagnosticRow, ...] = ()


class UnsupportedExportAction(ValueError):
    def __init__(self, diagnostic: DiagnosticRow) -> None:
        self.diagnostic = diagnostic
        super().__init__(diagnostic.display_text)


class ExportActionService:
    """Read-only action boundary for replay/project export UI controls."""

    def __init__(
        self,
        *,
        map_repository: MapRepository,
        session_repository: SessionRepository,
        connection: sqlite3.Connection,
    ) -> None:
        self._map_repository = map_repository
        self._session_repository = session_repository
        self._connection = connection

    @property
    def rx_only_status_text(self) -> str:
        return RX_ONLY_STATUS_TEXT

    @property
    def rx_only_status(self) -> ActionStatus:
        return ActionStatus(
            status_text=RX_ONLY_STATUS_TEXT,
            semantic_marker=_RX_ONLY_MARKER,
        )

    def export(self, export_type: str, **kwargs) -> ExportActionResult:
        if export_type == "map_csv":
            return self.map_csv(
                project_id=kwargs["project_id"],
                slave_address=kwargs["slave_address"],
                table_name=kwargs.get("table_name"),
            )
        if export_type == "jsonl":
            return self.jsonl(
                project_id=kwargs["project_id"],
                session_id=kwargs["session_id"],
                log_type=kwargs["log_type"],
            )
        raise UnsupportedExportAction(_unsupported_export_type(export_type))

    def map_csv(
        self,
        *,
        project_id: int,
        slave_address: int,
        table_name: str | None = None,
    ) -> ExportActionResult:
        content = export_selected_maps_csv(
            self._map_repository,
            project_id=project_id,
            selections=(
                MapExportSelection(
                    slave_address=slave_address,
                    table_name=table_name,
                ),
            ),
        )
        return ExportActionResult(
            content=content,
            format="csv",
            export_type="map_csv",
            log_type=None,
            status_text="CSV export complete.",
            semantic_marker=_SUCCESS_MARKER,
        )

    def jsonl(
        self,
        *,
        project_id: int,
        session_id: int,
        log_type: str,
    ) -> ExportActionResult:
        if log_type not in _SUPPORTED_LOG_TYPES:
            raise UnsupportedExportAction(_unsupported_log_type(log_type))

        content = _jsonl_content(
            self._session_repository,
            self._connection,
            project_id=project_id,
            session_id=session_id,
            log_type=log_type,
        )
        return ExportActionResult(
            content=content,
            format="jsonl",
            export_type="jsonl",
            log_type=log_type,
            status_text=_jsonl_status_text(log_type),
            semantic_marker=_SUCCESS_MARKER,
        )

    def diagnostics_summary(
        self,
        *,
        project_id: int,
        session_id: int,
        export_results: Iterable[ExportActionResult] = (),
    ) -> tuple[DiagnosticRow, ...]:
        rows: list[DiagnosticRow] = []
        if _session_belongs_to_project(
            self._session_repository,
            project_id=project_id,
            session_id=session_id,
        ):
            rows.extend(_invalid_frame_rows(self._session_repository, session_id))
            rows.extend(_transaction_warning_rows(self._session_repository, session_id))

        rows.extend(_export_result_rows(export_results))
        return tuple(rows)


def _jsonl_content(
    session_repository: SessionRepository,
    connection: sqlite3.Connection,
    *,
    project_id: int,
    session_id: int,
    log_type: str,
) -> str:
    if log_type == "raw":
        return export_raw_frame_events_jsonl(
            session_repository,
            project_id=project_id,
            session_id=session_id,
        )
    if log_type == "decoded":
        return export_decoded_frame_events_jsonl(
            session_repository,
            project_id=project_id,
            session_id=session_id,
        )
    if log_type == "transaction":
        return export_transaction_events_jsonl(
            session_repository,
            project_id=project_id,
            session_id=session_id,
        )
    return export_map_update_events_jsonl(
        connection,
        project_id=project_id,
        session_id=session_id,
    )


def _jsonl_status_text(log_type: str) -> str:
    labels = {
        "raw": "Raw",
        "decoded": "Decoded",
        "transaction": "Transaction",
        "map_update": "Map update",
    }
    return f"{labels[log_type]} JSONL export complete."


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


def _invalid_frame_rows(
    repository: SessionRepository,
    session_id: int,
) -> tuple[DiagnosticRow, ...]:
    rows = []
    for frame in repository.list_raw_frame_events(session_id):
        if frame.crc_status == "valid" and frame.timing_status == "complete":
            continue
        rows.append(
            DiagnosticRow(
                display_text=(
                    f"Invalid frame {frame.id}: CRC {frame.crc_status}; "
                    f"timing {frame.timing_status}; raw {frame.raw_hex}"
                ),
                status_text="invalid_frame",
                semantic_marker=_ERROR_MARKER,
                evidence_ref=f"frame:{frame.id}",
            )
        )
    return tuple(rows)


def _transaction_warning_rows(
    repository: SessionRepository,
    session_id: int,
) -> tuple[DiagnosticRow, ...]:
    rows = []
    for transaction in repository.list_transactions(session_id):
        if transaction.status == "confirmed" and transaction.confidence == "confirmed":
            continue
        rows.append(
            DiagnosticRow(
                display_text=(
                    f"Transaction {transaction.id} warning: {transaction.status}; "
                    f"confidence {transaction.confidence}; "
                    f"slave {transaction.slave_address} function {transaction.function_code}"
                ),
                status_text="transaction_warning",
                semantic_marker=_WARNING_MARKER,
                evidence_ref=f"transaction:{transaction.id}",
            )
        )
    return tuple(rows)


def _export_result_rows(
    export_results: Iterable[ExportActionResult],
) -> tuple[DiagnosticRow, ...]:
    return tuple(
        DiagnosticRow(
            display_text=result.status_text,
            status_text=_export_status_text(result.semantic_marker),
            semantic_marker=result.semantic_marker,
            evidence_ref=_export_evidence_ref(result),
        )
        for result in export_results
    )


def _export_status_text(semantic_marker: str) -> str:
    if semantic_marker == _SUCCESS_MARKER:
        return "export_complete"
    if semantic_marker == _WARNING_MARKER:
        return "export_warning"
    return "export_error"


def _export_evidence_ref(result: ExportActionResult) -> str:
    if result.log_type is None:
        return f"export:{result.export_type}"
    return f"export:{result.export_type}:{result.log_type}"


def _unsupported_log_type(log_type: str) -> DiagnosticRow:
    return DiagnosticRow(
        display_text=f"Unsupported JSONL log type: {log_type}",
        status_text="unsupported_log_type",
        semantic_marker=_ERROR_MARKER,
        evidence_ref=f"export:jsonl:{log_type}",
    )


def _unsupported_export_type(export_type: str) -> DiagnosticRow:
    return DiagnosticRow(
        display_text=f"Unsupported export type: {export_type}",
        status_text="unsupported_export_type",
        semantic_marker=_ERROR_MARKER,
        evidence_ref=f"export:{export_type}",
    )


__all__ = [
    "ActionStatus",
    "DiagnosticRow",
    "ExportActionResult",
    "ExportActionService",
    "RX_ONLY_STATUS_TEXT",
    "UnsupportedExportAction",
]
