"""Deterministic packaging smoke for bundled app verification."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from modbus_live_scan.app.application import ProjectController
from modbus_live_scan.domain.format_rules import DisplayMode
from modbus_live_scan.domain.map import MapConfidence, MapTable
from modbus_live_scan.export.csv_maps import MapExportSelection, export_selected_maps_csv
from modbus_live_scan.export.jsonl_logs import (
    export_decoded_frame_events_jsonl,
    export_map_update_events_jsonl,
    export_raw_frame_events_jsonl,
    export_transaction_events_jsonl,
)
from modbus_live_scan.storage.map_repository import (
    AnnotationRecord,
    FormatRuleRecord,
    MapCellRecord,
    MapRepository,
)
from modbus_live_scan.storage.session_repository import (
    DecodedFrameRecord,
    RawFrameEventRecord,
    SessionRepository,
    TransactionRecord,
)

_SMOKE_TIME = "2026-06-03T00:00:00.000Z"
_PROJECT_DB = "packaging-smoke.sqlite"
_MAP_CSV = "map.csv"
_RAW_JSONL = "raw-events.jsonl"
_DECODED_JSONL = "decoded-events.jsonl"
_TRANSACTION_JSONL = "transactions.jsonl"
_MAP_UPDATE_JSONL = "map-updates.jsonl"
_SMOKE_ARTIFACTS = (
    _MAP_CSV,
    _RAW_JSONL,
    _DECODED_JSONL,
    _TRANSACTION_JSONL,
    _MAP_UPDATE_JSONL,
)


class PackagingSmokeError(RuntimeError):
    """Raised when the deterministic packaging smoke cannot complete."""


@dataclass(frozen=True, slots=True)
class PackagingSmokeResult:
    project_db_path: Path
    csv_path: Path
    raw_jsonl_path: Path
    decoded_jsonl_path: Path
    transaction_jsonl_path: Path
    map_update_jsonl_path: Path
    project_id: int
    session_id: int


def run_packaging_smoke(output_dir: str | Path) -> PackagingSmokeResult:
    output_path = Path(output_dir)
    try:
        output_path.mkdir(parents=True, exist_ok=True)
        _reset_smoke_outputs(output_path)
    except OSError as exc:
        raise PackagingSmokeError(f"could not prepare smoke output directory: {exc}") from exc

    project_db_path = output_path / _PROJECT_DB
    if project_db_path.exists():
        project_state = ProjectController(clock=_fixed_clock).open_project(project_db_path)
    else:
        project_state = ProjectController(clock=_fixed_clock).create_project(
            project_db_path,
            project_name="Packaging Smoke",
        )
    reopened_state = ProjectController(clock=_fixed_clock).open_project(project_db_path)
    if not project_state.is_project_open or not reopened_state.is_project_open:
        diagnostic = project_state.diagnostic or reopened_state.diagnostic
        raise PackagingSmokeError(f"could not create or open project database: {diagnostic}")

    try:
        with closing(sqlite3.connect(project_db_path)) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            _reset_smoke_project_rows(conn, project_id=reopened_state.project_id)
            project_id, session_id = _seed_smoke_project(conn, project_id=reopened_state.project_id)
            csv_path = output_path / _MAP_CSV
            raw_jsonl_path = output_path / _RAW_JSONL
            decoded_jsonl_path = output_path / _DECODED_JSONL
            transaction_jsonl_path = output_path / _TRANSACTION_JSONL
            map_update_jsonl_path = output_path / _MAP_UPDATE_JSONL

            map_repository = MapRepository(conn)
            session_repository = SessionRepository(conn)
            csv_path.write_text(
                export_selected_maps_csv(
                    map_repository,
                    project_id=project_id,
                    selections=(
                        MapExportSelection(
                            slave_address=17,
                            table_name=MapTable.HOLDING_REGISTERS.value,
                        ),
                    ),
                ),
                encoding="utf-8",
                newline="",
            )
            raw_jsonl_path.write_text(
                export_raw_frame_events_jsonl(
                    session_repository,
                    project_id=project_id,
                    session_id=session_id,
                ),
                encoding="utf-8",
                newline="",
            )
            decoded_jsonl_path.write_text(
                export_decoded_frame_events_jsonl(
                    session_repository,
                    project_id=project_id,
                    session_id=session_id,
                ),
                encoding="utf-8",
                newline="",
            )
            transaction_jsonl_path.write_text(
                export_transaction_events_jsonl(
                    session_repository,
                    project_id=project_id,
                    session_id=session_id,
                ),
                encoding="utf-8",
                newline="",
            )
            map_update_jsonl_path.write_text(
                export_map_update_events_jsonl(
                    conn,
                    project_id=project_id,
                    session_id=session_id,
                ),
                encoding="utf-8",
                newline="",
            )
    except (OSError, sqlite3.Error, RuntimeError) as exc:
        raise PackagingSmokeError(f"packaging smoke failed: {exc}") from exc

    return PackagingSmokeResult(
        project_db_path=project_db_path,
        csv_path=csv_path,
        raw_jsonl_path=raw_jsonl_path,
        decoded_jsonl_path=decoded_jsonl_path,
        transaction_jsonl_path=transaction_jsonl_path,
        map_update_jsonl_path=map_update_jsonl_path,
        project_id=project_id,
        session_id=session_id,
    )


def _seed_smoke_project(conn: sqlite3.Connection, *, project_id: int | None) -> tuple[int, int]:
    if project_id is None:
        raise PackagingSmokeError("project id was not created")

    map_repository = MapRepository(conn)
    session_repository = SessionRepository(conn)
    profile = map_repository.ensure_default_serial_profile()
    session = session_repository.create_capture_session(
        project_id=project_id,
        serial_profile_id=profile.id,
        started_at="2026-06-03T00:00:00.100Z",
        status="packaging_smoke",
    )
    request = session_repository.insert_raw_frame_event(
        RawFrameEventRecord(
            id=0,
            session_id=session.id,
            timestamp_start="2026-06-03T00:00:00.100Z",
            timestamp_end="2026-06-03T00:00:00.110Z",
            raw_hex="1103006B0002C69B",
            length=8,
            timing_status="complete",
            crc_status="valid",
        )
    )
    response = session_repository.insert_raw_frame_event(
        RawFrameEventRecord(
            id=0,
            session_id=session.id,
            timestamp_start="2026-06-03T00:00:00.200Z",
            timestamp_end="2026-06-03T00:00:00.212Z",
            raw_hex="1103041234000062F8",
            length=9,
            timing_status="complete",
            crc_status="valid",
        )
    )
    session_repository.insert_decoded_frame(
        DecodedFrameRecord(
            id=0,
            frame_id=response.id,
            slave_address=17,
            function_code=3,
            direction_inference="response",
            decode_status="valid",
            fields_json='{"shape":"read_registers_response","registers":[4660]}',
            diagnostics_json="[]",
        )
    )
    transaction = session_repository.insert_transaction(
        TransactionRecord(
            id=0,
            session_id=session.id,
            slave_address=17,
            function_code=3,
            request_frame_id=request.id,
            response_frame_id=response.id,
            status="confirmed",
            confidence=MapConfidence.CONFIRMED.value,
            table_name=MapTable.HOLDING_REGISTERS.value,
            start_address=107,
            quantity=1,
            exception_code=None,
        )
    )
    conn.execute(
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
        VALUES (?, ?, 17, 'holding_registers', 107, 4660, 16, 'confirmed', ?, ?)
        """,
        (session.id, transaction.id, response.id, "2026-06-03T00:00:00.300Z"),
    )
    slave_map = map_repository.create_slave_map(
        project_id=project_id,
        slave_address=17,
        created_at=_SMOKE_TIME,
        updated_at=_SMOKE_TIME,
    )
    display_rule = map_repository.create_format_rule(
        FormatRuleRecord(
            id=0,
            project_id=project_id,
            scope_type="cell",
            scope_ref="slave=17;table=holding_registers;address=107",
            display_mode=DisplayMode.HEXADECIMAL.value,
            width_bits=16,
            byte_order="big",
            word_order=None,
            scale=None,
            offset=None,
            unit=None,
        )
    )
    map_repository.upsert_map_cell(
        MapCellRecord(
            id=0,
            slave_map_id=slave_map.id,
            table_name=MapTable.HOLDING_REGISTERS.value,
            address=107,
            raw_value=4660,
            value_width_bits=16,
            confidence=MapConfidence.CONFIRMED.value,
            source_frame_id=response.id,
            last_seen="2026-06-03T00:00:00.300Z",
            format_rule_id=display_rule.id,
        )
    )
    map_repository.upsert_annotation(
        AnnotationRecord(
            id=0,
            project_id=project_id,
            target_type="cell",
            target_ref="slave=17;table=holding_registers;address=107",
            note="Packaging smoke fixture",
            created_at=_SMOKE_TIME,
            updated_at=_SMOKE_TIME,
        )
    )
    session_repository.close_capture_session(
        session.id,
        ended_at="2026-06-03T00:00:00.400Z",
        status="closed",
    )
    conn.commit()
    return project_id, session.id


def _reset_smoke_outputs(output_path: Path) -> None:
    for filename in _SMOKE_ARTIFACTS:
        artifact_path = output_path / filename
        if artifact_path.exists():
            artifact_path.unlink()


def _reset_smoke_project_rows(conn: sqlite3.Connection, *, project_id: int | None) -> None:
    if project_id is None:
        return

    conn.execute("DELETE FROM capture_sessions WHERE project_id = ?", (project_id,))
    conn.execute("DELETE FROM slave_maps WHERE project_id = ?", (project_id,))
    conn.execute("DELETE FROM format_rules WHERE project_id = ?", (project_id,))
    conn.execute("DELETE FROM annotations WHERE project_id = ?", (project_id,))
    conn.commit()


def _fixed_clock() -> str:
    return _SMOKE_TIME


__all__ = [
    "PackagingSmokeError",
    "PackagingSmokeResult",
    "run_packaging_smoke",
]
