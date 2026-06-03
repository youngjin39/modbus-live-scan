"""Read-only session browser state for replay inspection UI binding."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from modbus_live_scan.storage.map_repository import MapCellRecord, MapRepository
from modbus_live_scan.storage.session_repository import (
    CaptureSessionRecord,
    DecodedFrameRecord,
    RawFrameEventRecord,
    SessionRepository,
    TransactionRecord,
)

_SUCCESS_MARKER = "status:success"
_WARNING_MARKER = "status:warning"
_EMPTY_MARKER = "status:empty"
_ERROR_MARKER = "status:error"


@dataclass(frozen=True, slots=True)
class SessionEvidenceCounts:
    raw_frames: int
    decoded_frames: int
    transactions: int
    map_updates: int


@dataclass(frozen=True, slots=True)
class SessionBrowserRow:
    session_id: int
    label: str
    status_text: str
    semantic_marker: str
    started_at: str
    ended_at: str | None
    evidence_counts: SessionEvidenceCounts
    evidence_ref: str
    is_selectable: bool


@dataclass(frozen=True, slots=True)
class SessionBrowserState:
    rows: tuple[SessionBrowserRow, ...]
    status_text: str
    semantic_marker: str


@dataclass(frozen=True, slots=True)
class SessionEvidenceReference:
    evidence_type: str
    record_id: int
    ref: str
    label: str
    status_text: str


@dataclass(frozen=True, slots=True)
class MapComparisonSummary:
    latest_project_cells: int
    selected_session_cells: int
    delta_cells: int
    status_text: str
    semantic_marker: str


@dataclass(frozen=True, slots=True)
class SessionSelection:
    session_id: int | None
    status_text: str
    semantic_marker: str
    evidence_refs: tuple[SessionEvidenceReference, ...]
    map_comparison: MapComparisonSummary


class SessionBrowserService:
    """Read-only session browser boundary for replay-capable UI surfaces."""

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

    def list_sessions(self, *, project_id: int) -> SessionBrowserState:
        rows = tuple(
            _session_row(
                session,
                counts=self._evidence_counts(session.id),
            )
            for session in self._session_repository.list_capture_sessions(
                project_id=project_id,
            )
        )
        if not rows:
            return SessionBrowserState(
                rows=(),
                status_text="No capture sessions found.",
                semantic_marker=_EMPTY_MARKER,
            )

        return SessionBrowserState(
            rows=rows,
            status_text=_capture_session_count_text(len(rows)),
            semantic_marker=_SUCCESS_MARKER,
        )

    def select_session(self, *, project_id: int, session_id: int) -> SessionSelection:
        session = self._project_session(project_id=project_id, session_id=session_id)
        if session is None:
            return SessionSelection(
                session_id=None,
                status_text=f"Session {session_id} was not found in this project.",
                semantic_marker=_ERROR_MARKER,
                evidence_refs=(),
                map_comparison=_empty_map_comparison(),
            )

        if not _is_closed(session):
            return SessionSelection(
                session_id=session.id,
                status_text=(
                    f"Open session: {session.status}; stop capture before replay inspection."
                ),
                semantic_marker=_WARNING_MARKER,
                evidence_refs=(),
                map_comparison=self._map_comparison(
                    project_id=project_id,
                    session_id=session.id,
                ),
            )

        return SessionSelection(
            session_id=session.id,
            status_text=f"Replay evidence ready for Session {session.id}.",
            semantic_marker=_SUCCESS_MARKER,
            evidence_refs=self._evidence_refs(session),
            map_comparison=self._map_comparison(
                project_id=project_id,
                session_id=session.id,
            ),
        )

    def _project_session(
        self,
        *,
        project_id: int,
        session_id: int,
    ) -> CaptureSessionRecord | None:
        for session in self._session_repository.list_capture_sessions(
            project_id=project_id,
        ):
            if session.id == session_id:
                return session
        return None

    def _evidence_counts(self, session_id: int) -> SessionEvidenceCounts:
        return SessionEvidenceCounts(
            raw_frames=len(self._session_repository.list_raw_frame_events(session_id)),
            decoded_frames=len(
                self._session_repository.list_decoded_frames(session_id=session_id)
            ),
            transactions=len(self._session_repository.list_transactions(session_id)),
            map_updates=self._map_update_count(session_id),
        )

    def _map_update_count(self, session_id: int) -> int:
        row = self._connection.execute(
            """
            SELECT COUNT(*)
            FROM map_updates
            WHERE session_id = ?
            """,
            (session_id,),
        ).fetchone()
        return int(row[0])

    def _evidence_refs(
        self,
        session: CaptureSessionRecord,
    ) -> tuple[SessionEvidenceReference, ...]:
        refs = [
            SessionEvidenceReference(
                evidence_type="session",
                record_id=session.id,
                ref=f"session:{session.id}",
                label=f"Session {session.id}",
                status_text="Session metadata",
            )
        ]
        refs.extend(_raw_frame_ref(frame) for frame in self._raw_frames(session.id))
        refs.extend(_decoded_frame_ref(frame) for frame in self._decoded_frames(session.id))
        refs.extend(
            _transaction_ref(transaction)
            for transaction in self._session_repository.list_transactions(session.id)
        )
        refs.extend(_map_update_ref(row) for row in self._map_update_rows(session.id))
        return tuple(refs)

    def _raw_frames(self, session_id: int) -> tuple[RawFrameEventRecord, ...]:
        return self._session_repository.list_raw_frame_events(session_id)

    def _decoded_frames(self, session_id: int) -> tuple[DecodedFrameRecord, ...]:
        return self._session_repository.list_decoded_frames(session_id=session_id)

    def _map_update_rows(self, session_id: int) -> tuple[sqlite3.Row | tuple, ...]:
        rows = self._connection.execute(
            """
            SELECT id
            FROM map_updates
            WHERE session_id = ?
            ORDER BY created_at, id
            """,
            (session_id,),
        ).fetchall()
        return tuple(rows)

    def _map_comparison(
        self,
        *,
        project_id: int,
        session_id: int,
    ) -> MapComparisonSummary:
        latest_cells = self._latest_project_cells(project_id)
        selected_source_ids = {
            frame.id for frame in self._session_repository.list_raw_frame_events(session_id)
        }
        selected_cells = tuple(
            cell
            for cell in latest_cells
            if cell.source_frame_id is not None
            and cell.source_frame_id in selected_source_ids
        )
        return _map_comparison_summary(
            session_id=session_id,
            latest_project_cells=len(latest_cells),
            selected_session_cells=len(selected_cells),
        )

    def _latest_project_cells(self, project_id: int) -> tuple[MapCellRecord, ...]:
        slave_map_ids = tuple(
            row[0]
            for row in self._connection.execute(
                """
                SELECT id
                FROM slave_maps
                WHERE project_id = ?
                ORDER BY slave_address, id
                """,
                (project_id,),
            ).fetchall()
        )
        cells: list[MapCellRecord] = []
        for slave_map_id in slave_map_ids:
            cells.extend(self._map_repository.list_map_cells(slave_map_id))
        return tuple(cells)


def _session_row(
    session: CaptureSessionRecord,
    *,
    counts: SessionEvidenceCounts,
) -> SessionBrowserRow:
    status_text, semantic_marker, is_selectable = _session_status(session)
    return SessionBrowserRow(
        session_id=session.id,
        label=f"Session {session.id}",
        status_text=status_text,
        semantic_marker=semantic_marker,
        started_at=session.started_at,
        ended_at=session.ended_at,
        evidence_counts=counts,
        evidence_ref=f"session:{session.id}",
        is_selectable=is_selectable,
    )


def _session_status(session: CaptureSessionRecord) -> tuple[str, str, bool]:
    if _is_closed(session):
        return f"Closed session: {session.status}", _SUCCESS_MARKER, True
    return (
        f"Open session: {session.status}; replay inspection unavailable until stop.",
        _WARNING_MARKER,
        False,
    )


def _is_closed(session: CaptureSessionRecord) -> bool:
    return session.ended_at is not None


def _capture_session_count_text(count: int) -> str:
    noun = "session" if count == 1 else "sessions"
    return f"{count} capture {noun} found."


def _raw_frame_ref(frame: RawFrameEventRecord) -> SessionEvidenceReference:
    return SessionEvidenceReference(
        evidence_type="raw",
        record_id=frame.id,
        ref=f"raw:{frame.id}",
        label=f"Raw frame {frame.id}",
        status_text=f"CRC {frame.crc_status}; timing {frame.timing_status}",
    )


def _decoded_frame_ref(frame: DecodedFrameRecord) -> SessionEvidenceReference:
    return SessionEvidenceReference(
        evidence_type="decoded",
        record_id=frame.id,
        ref=f"decoded:{frame.id}",
        label=f"Decoded frame {frame.id}",
        status_text=(
            f"Decode {frame.decode_status}; "
            f"slave {frame.slave_address}; function {frame.function_code}"
        ),
    )


def _transaction_ref(transaction: TransactionRecord) -> SessionEvidenceReference:
    return SessionEvidenceReference(
        evidence_type="transaction",
        record_id=transaction.id,
        ref=f"transaction:{transaction.id}",
        label=f"Transaction {transaction.id}",
        status_text=f"{transaction.status}; confidence {transaction.confidence}",
    )


def _map_update_ref(row: sqlite3.Row | tuple) -> SessionEvidenceReference:
    record_id = int(row[0])
    return SessionEvidenceReference(
        evidence_type="map_update",
        record_id=record_id,
        ref=f"map_update:{record_id}",
        label=f"Map update {record_id}",
        status_text="Map update evidence",
    )


def _map_comparison_summary(
    *,
    session_id: int,
    latest_project_cells: int,
    selected_session_cells: int,
) -> MapComparisonSummary:
    delta_cells = latest_project_cells - selected_session_cells
    if latest_project_cells == 0:
        return MapComparisonSummary(
            latest_project_cells=0,
            selected_session_cells=0,
            delta_cells=0,
            status_text="No current project map cells available.",
            semantic_marker=_EMPTY_MARKER,
        )
    if selected_session_cells == 0:
        return MapComparisonSummary(
            latest_project_cells=latest_project_cells,
            selected_session_cells=0,
            delta_cells=latest_project_cells,
            status_text=f"No current map cells are sourced from Session {session_id}.",
            semantic_marker=_WARNING_MARKER,
        )
    return MapComparisonSummary(
        latest_project_cells=latest_project_cells,
        selected_session_cells=selected_session_cells,
        delta_cells=delta_cells,
        status_text=(
            "Selected session accounts for "
            f"{selected_session_cells} of {latest_project_cells} current map cells."
        ),
        semantic_marker=_SUCCESS_MARKER,
    )


def _empty_map_comparison() -> MapComparisonSummary:
    return MapComparisonSummary(
        latest_project_cells=0,
        selected_session_cells=0,
        delta_cells=0,
        status_text="No current project map cells available.",
        semantic_marker=_EMPTY_MARKER,
    )


__all__ = [
    "MapComparisonSummary",
    "SessionBrowserRow",
    "SessionBrowserService",
    "SessionBrowserState",
    "SessionEvidenceCounts",
    "SessionEvidenceReference",
    "SessionSelection",
]
