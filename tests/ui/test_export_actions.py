import ast
import csv
import inspect
import io
import json
import sqlite3
from dataclasses import dataclass

import pytest

from modbus_live_scan.domain.format_rules import DisplayMode
from modbus_live_scan.domain.map import MapConfidence, MapTable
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
from modbus_live_scan.storage.map_repository import (
    AnnotationRecord,
    FormatRuleRecord,
    MapCellRecord,
    MapRepository,
)
from modbus_live_scan.storage.migration import migrate_database
from modbus_live_scan.storage.session_repository import (
    DecodedFrameRecord,
    RawFrameEventRecord,
    SessionRepository,
    TransactionRecord,
)
from modbus_live_scan.ui import export_actions
from modbus_live_scan.ui.export_actions import (
    ExportActionService,
    UnsupportedExportAction,
)


def test_map_csv_export_action_returns_deterministic_selected_table_output():
    conn, ids = _migrated_workspace()
    try:
        service = _service(conn)

        result = service.map_csv(
            project_id=ids.project_id,
            slave_address=17,
            table_name=MapTable.HOLDING_REGISTERS.value,
        )

        expected = export_selected_maps_csv(
            MapRepository(conn),
            project_id=ids.project_id,
            selections=(
                MapExportSelection(
                    slave_address=17,
                    table_name=MapTable.HOLDING_REGISTERS.value,
                ),
            ),
        )
        assert (
            result.content,
            result.format,
            result.export_type,
            result.log_type,
            result.status_text,
            result.semantic_marker,
            list(csv.DictReader(io.StringIO(result.content))),
        ) == (
            expected,
            "csv",
            "map_csv",
            None,
            "CSV export complete.",
            "status:success",
            [
                {
                    "slave_address": "17",
                    "table_name": "holding_registers",
                    "address": "107",
                    "raw_value": "4660",
                    "display_value": "0x1234",
                    "display_mode": "hexadecimal",
                    "bit_labels": "",
                    "confidence": "confirmed",
                    "source_frame_id": str(ids.response_frame_id),
                    "last_seen": "2026-06-03T00:00:00.300Z",
                    "annotation_note": "Pump output register",
                }
            ],
        )
    finally:
        conn.close()


def test_jsonl_action_routes_all_supported_log_types_to_existing_exporters():
    conn, ids = _migrated_workspace()
    try:
        service = _service(conn)

        results = {
            log_type: service.jsonl(
                project_id=ids.project_id,
                session_id=ids.session_id,
                log_type=log_type,
            )
            for log_type in ("raw", "decoded", "transaction", "map_update")
        }

        expected_content = {
            "raw": export_raw_frame_events_jsonl(
                SessionRepository(conn),
                project_id=ids.project_id,
                session_id=ids.session_id,
            ),
            "decoded": export_decoded_frame_events_jsonl(
                SessionRepository(conn),
                project_id=ids.project_id,
                session_id=ids.session_id,
            ),
            "transaction": export_transaction_events_jsonl(
                SessionRepository(conn),
                project_id=ids.project_id,
                session_id=ids.session_id,
            ),
            "map_update": export_map_update_events_jsonl(
                conn,
                project_id=ids.project_id,
                session_id=ids.session_id,
            ),
        }
        assert (
            {key: result.content for key, result in results.items()},
            tuple(result.format for result in results.values()),
            tuple(result.semantic_marker for result in results.values()),
            tuple(
                json.loads(result.content.splitlines()[0])["type"]
                for result in results.values()
            ),
        ) == (
            expected_content,
            ("jsonl", "jsonl", "jsonl", "jsonl"),
            ("status:success", "status:success", "status:success", "status:success"),
            ("raw_frame", "decoded_frame", "transaction", "map_update"),
        )
    finally:
        conn.close()


def test_diagnostics_summary_rows_expose_evidence_warnings_and_export_results():
    conn, ids = _migrated_workspace()
    try:
        service = _service(conn)
        export_result = service.map_csv(
            project_id=ids.project_id,
            slave_address=17,
            table_name=MapTable.HOLDING_REGISTERS.value,
        )

        rows = service.diagnostics_summary(
            project_id=ids.project_id,
            session_id=ids.session_id,
            export_results=(export_result,),
        )

        assert tuple(
            (row.display_text, row.status_text, row.semantic_marker, row.evidence_ref)
            for row in rows
        ) == (
            (
                "Invalid frame 3: CRC invalid; timing complete; raw 1103006B0002FFFF",
                "invalid_frame",
                "status:error",
                "frame:3",
            ),
            (
                "Transaction 2 warning: timeout; confidence unpaired; slave 17 function 3",
                "transaction_warning",
                "status:warning",
                "transaction:2",
            ),
            (
                "CSV export complete.",
                "export_complete",
                "status:success",
                "export:map_csv",
            ),
        )
    finally:
        conn.close()


def test_rx_only_status_text_is_available_from_action_boundary():
    conn, _ids = _migrated_workspace()
    try:
        service = _service(conn)

        assert (
            service.rx_only_status_text,
            service.rx_only_status.status_text,
            service.rx_only_status.semantic_marker,
        ) == ("RX-only", "RX-only", "status:rx-only")
    finally:
        conn.close()


def test_unsupported_export_or_log_type_raises_clear_diagnostics():
    conn, ids = _migrated_workspace()
    try:
        service = _service(conn)

        with pytest.raises(UnsupportedExportAction) as log_error:
            service.jsonl(
                project_id=ids.project_id,
                session_id=ids.session_id,
                log_type="live_capture",
            )
        with pytest.raises(UnsupportedExportAction) as export_error:
            service.export("serial_tx", project_id=ids.project_id)

        assert (
            log_error.value.diagnostic.display_text,
            log_error.value.diagnostic.status_text,
            log_error.value.diagnostic.semantic_marker,
            log_error.value.diagnostic.evidence_ref,
            export_error.value.diagnostic.display_text,
            export_error.value.diagnostic.status_text,
            export_error.value.diagnostic.semantic_marker,
            export_error.value.diagnostic.evidence_ref,
        ) == (
            "Unsupported JSONL log type: live_capture",
            "unsupported_log_type",
            "status:error",
            "export:jsonl:live_capture",
            "Unsupported export type: serial_tx",
            "unsupported_export_type",
            "status:error",
            "export:serial_tx",
        )
    finally:
        conn.close()


def test_export_actions_import_boundary_excludes_live_runtime_and_widgets():
    imported_modules = _imported_modules(export_actions)
    imported_roots = {module.split(".", maxsplit=1)[0] for module in imported_modules}
    source = inspect.getsource(export_actions)

    assert (
        imported_roots.isdisjoint(
            {"serial", "pyserial", "PySide6", "threading", "concurrent"}
        ),
        not any(module.startswith("modbus_live_scan.capture") for module in imported_modules),
        not any(module.startswith("modbus_live_scan.protocol") for module in imported_modules),
        "PySide6.QtWidgets" not in imported_modules,
        "QFileDialog" not in source,
    ) == (True, True, True, True, True)


@dataclass(frozen=True, slots=True)
class _WorkspaceIds:
    project_id: int
    session_id: int
    response_frame_id: int


def _service(conn: sqlite3.Connection) -> ExportActionService:
    return ExportActionService(
        map_repository=MapRepository(conn),
        session_repository=SessionRepository(conn),
        connection=conn,
    )


def _imported_modules(module) -> set[str]:
    tree = ast.parse(inspect.getsource(module))
    imported_modules = {
        alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
    }
    imported_modules.update(
        node.module
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module is not None
    )
    return imported_modules


def _migrated_workspace() -> tuple[sqlite3.Connection, _WorkspaceIds]:
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    migrate_database(conn)
    project_id = conn.execute(
        """
        INSERT INTO projects(name, created_at, updated_at)
        VALUES ('Plant checkout', '2026-06-03T00:00:00.000Z', '2026-06-03T00:00:00.000Z')
        """
    ).lastrowid
    profile_id = conn.execute(
        """
        INSERT INTO serial_profiles(name, baud_rate, data_bits, parity, stop_bits, is_default)
        VALUES ('COM3 9600 8E1', 9600, 8, 'E', 1, 1)
        """
    ).lastrowid
    session_id = conn.execute(
        """
        INSERT INTO capture_sessions(project_id, serial_profile_id, started_at, ended_at, status)
        VALUES (?, ?, '2026-06-03T00:00:00.000Z', NULL, 'capturing')
        """,
        (project_id, profile_id),
    ).lastrowid

    session_repo = SessionRepository(conn)
    request = session_repo.insert_raw_frame_event(
        RawFrameEventRecord(
            id=0,
            session_id=session_id,
            timestamp_start="2026-06-03T00:00:00.100Z",
            timestamp_end="2026-06-03T00:00:00.110Z",
            raw_hex="1103006B0002C69B",
            length=8,
            timing_status="complete",
            crc_status="valid",
        )
    )
    response = session_repo.insert_raw_frame_event(
        RawFrameEventRecord(
            id=0,
            session_id=session_id,
            timestamp_start="2026-06-03T00:00:00.200Z",
            timestamp_end="2026-06-03T00:00:00.212Z",
            raw_hex="110304000A010265F8",
            length=9,
            timing_status="complete",
            crc_status="valid",
        )
    )
    session_repo.insert_raw_frame_event(
        RawFrameEventRecord(
            id=0,
            session_id=session_id,
            timestamp_start="2026-06-03T00:00:00.220Z",
            timestamp_end="2026-06-03T00:00:00.230Z",
            raw_hex="1103006B0002FFFF",
            length=8,
            timing_status="complete",
            crc_status="invalid",
        )
    )
    session_repo.insert_decoded_frame(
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
    confirmed = session_repo.insert_transaction(
        TransactionRecord(
            id=0,
            session_id=session_id,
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
    session_repo.insert_transaction(
        TransactionRecord(
            id=0,
            session_id=session_id,
            slave_address=17,
            function_code=3,
            request_frame_id=request.id,
            response_frame_id=None,
            status="timeout",
            confidence=MapConfidence.UNPAIRED.value,
            table_name=MapTable.HOLDING_REGISTERS.value,
            start_address=108,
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
        (session_id, confirmed.id, response.id, "2026-06-03T00:00:00.300Z"),
    )

    map_repo = MapRepository(conn)
    slave_map = map_repo.create_slave_map(
        project_id=project_id,
        slave_address=17,
        created_at="2026-06-03T00:00:00.000Z",
        updated_at="2026-06-03T00:00:00.000Z",
    )
    hex_rule = map_repo.create_format_rule(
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
    map_repo.upsert_map_cell(
        MapCellRecord(
            id=0,
            slave_map_id=slave_map.id,
            table_name=MapTable.HOLDING_REGISTERS.value,
            address=107,
            raw_value=0x1234,
            value_width_bits=16,
            confidence=MapConfidence.CONFIRMED.value,
            source_frame_id=response.id,
            last_seen="2026-06-03T00:00:00.300Z",
            format_rule_id=hex_rule.id,
        )
    )
    map_repo.upsert_annotation(
        AnnotationRecord(
            id=0,
            project_id=project_id,
            target_type="cell",
            target_ref="slave=17;table=holding_registers;address=107",
            note="Pump output register",
            created_at="2026-06-03T00:00:01.000Z",
            updated_at="2026-06-03T00:00:01.000Z",
        )
    )
    conn.commit()
    return conn, _WorkspaceIds(
        project_id=project_id,
        session_id=session_id,
        response_frame_id=response.id,
    )
