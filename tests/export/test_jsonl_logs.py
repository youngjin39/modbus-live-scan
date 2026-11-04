import ast
import inspect
import json
import sqlite3

from modbus_live_scan.export import jsonl_logs
from modbus_live_scan.export.jsonl_logs import (
    export_decoded_frame_events_jsonl,
    export_map_update_events_jsonl,
    export_raw_frame_events_jsonl,
    export_transaction_events_jsonl,
)
from modbus_live_scan.storage.migration import migrate_database
from modbus_live_scan.storage.session_repository import (
    DecodedFrameRecord,
    RawFrameEventRecord,
    SessionRepository,
    TransactionRecord,
)


def test_session_event_logs_export_as_compact_deterministic_jsonl():
    conn, project_id, session_id = _migrated_connection_with_session()
    try:
        repo = SessionRepository(conn)
        request, response = _insert_request_response_frames(repo, session_id)
        decoded = repo.insert_decoded_frame(
            DecodedFrameRecord(
                id=0,
                frame_id=response.id,
                slave_address=17,
                function_code=3,
                direction_inference="response",
                decode_status="valid",
                fields_json='{"shape":"read_registers_response","registers":[10,258]}',
                diagnostics_json='["odd_register_byte_count"]',
            )
        )
        transaction = repo.insert_transaction(
            TransactionRecord(
                id=0,
                session_id=session_id,
                slave_address=17,
                function_code=3,
                request_frame_id=request.id,
                response_frame_id=response.id,
                status="confirmed",
                confidence="confirmed",
                table_name="holding_registers",
                start_address=107,
                quantity=2,
                exception_code=None,
            )
        )

        raw_output = export_raw_frame_events_jsonl(
            repo,
            project_id=project_id,
            session_id=session_id,
        )
        decoded_output = export_decoded_frame_events_jsonl(
            repo,
            project_id=project_id,
            session_id=session_id,
        )
        transaction_output = export_transaction_events_jsonl(
            repo,
            project_id=project_id,
            session_id=session_id,
        )

        assert (
            raw_output,
            decoded_output,
            transaction_output,
        ) == (
            (
                '{"type":"raw_frame","project_id":1,"session_id":1,"frame_id":1,'
                '"timestamp_start":"2026-06-03T00:00:00.100Z",'
                '"timestamp_end":"2026-06-03T00:00:00.110Z",'
                '"raw_hex":"1103006B0002C69B","length":8,'
                '"timing_status":"complete","crc_status":"valid","response_timeout_ms":1000}\n'
                '{"type":"raw_frame","project_id":1,"session_id":1,"frame_id":2,'
                '"timestamp_start":"2026-06-03T00:00:00.200Z",'
                '"timestamp_end":"2026-06-03T00:00:00.212Z",'
                '"raw_hex":"110304000A010265F8","length":9,'
                '"timing_status":"complete","crc_status":"valid","response_timeout_ms":1000}\n'
            ),
            (
                '{"type":"decoded_frame","project_id":1,"session_id":1,'
                f'"decoded_frame_id":{decoded.id},"frame_id":2,'
                '"timestamp_start":"2026-06-03T00:00:00.200Z",'
                '"timestamp_end":"2026-06-03T00:00:00.212Z",'
                '"slave_address":17,"function_code":3,'
                '"direction_inference":"response","decode_status":"valid",'
                '"fields":{"shape":"read_registers_response","registers":[10,258]},'
                '"diagnostics":["odd_register_byte_count"],"response_timeout_ms":1000}\n'
            ),
            (
                '{"type":"transaction","project_id":1,"session_id":1,'
                f'"transaction_id":{transaction.id},"slave_address":17,'
                '"function_code":3,"request_frame_id":1,"response_frame_id":2,'
                '"status":"confirmed","confidence":"confirmed",'
                '"table":"holding_registers","start_address":107,'
                '"quantity":2,"exception_code":null}\n'
            ),
        )
    finally:
        conn.close()


def test_map_update_logs_export_from_sqlite_connection_in_created_order():
    conn, project_id, session_id = _migrated_connection_with_session()
    try:
        repo = SessionRepository(conn)
        _request, response = _insert_request_response_frames(repo, session_id)
        transaction = repo.insert_transaction(
            TransactionRecord(
                id=0,
                session_id=session_id,
                slave_address=17,
                function_code=3,
                request_frame_id=None,
                response_frame_id=response.id,
                status="confirmed",
                confidence="confirmed",
                table_name="holding_registers",
                start_address=107,
                quantity=2,
                exception_code=None,
            )
        )
        first_update_id = conn.execute(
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
            VALUES (?, ?, 17, 'holding_registers', 108, 258, 16, 'confirmed', ?, ?)
            """,
            (session_id, transaction.id, response.id, "2026-06-03T00:00:00.300Z"),
        ).lastrowid
        second_update_id = conn.execute(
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
            VALUES (?, NULL, 17, 'holding_registers', 107, 10, 16, 'inferred', NULL, ?)
            """,
            (session_id, "2026-06-03T00:00:00.250Z"),
        ).lastrowid

        output = export_map_update_events_jsonl(
            conn,
            project_id=project_id,
            session_id=session_id,
        )

        assert output == (
            '{"type":"map_update","project_id":1,"session_id":1,'
            f'"update_id":{second_update_id},"transaction_id":null,'
            '"slave_address":17,"table":"holding_registers","address":107,'
            '"raw_value":10,"value_width_bits":16,"confidence":"inferred",'
            '"source_frame_id":null,"created_at":"2026-06-03T00:00:00.250Z"}\n'
            '{"type":"map_update","project_id":1,"session_id":1,'
            f'"update_id":{first_update_id},"transaction_id":{transaction.id},'
            '"slave_address":17,"table":"holding_registers","address":108,'
            '"raw_value":258,"value_width_bits":16,"confidence":"confirmed",'
            f'"source_frame_id":{response.id},'
            '"created_at":"2026-06-03T00:00:00.300Z"}\n'
        )
    finally:
        conn.close()


def test_empty_jsonl_exports_return_empty_string():
    conn, project_id, session_id = _migrated_connection_with_session()
    try:
        repo = SessionRepository(conn)

        assert (
            export_raw_frame_events_jsonl(
                repo,
                project_id=project_id,
                session_id=session_id,
            ),
            export_decoded_frame_events_jsonl(
                repo,
                project_id=project_id,
                session_id=session_id,
            ),
            export_transaction_events_jsonl(
                repo,
                project_id=project_id,
                session_id=session_id,
            ),
            export_map_update_events_jsonl(
                conn,
                project_id=project_id,
                session_id=session_id,
            ),
        ) == ("", "", "", "")
    finally:
        conn.close()


def test_project_selector_excludes_session_logs_from_other_projects():
    conn, project_id, session_id = _migrated_connection_with_session()
    try:
        repo = SessionRepository(conn)
        _request, response = _insert_request_response_frames(repo, session_id)
        repo.insert_decoded_frame(
            DecodedFrameRecord(
                id=0,
                frame_id=response.id,
                slave_address=17,
                function_code=3,
                direction_inference="response",
                decode_status="valid",
                fields_json='{"shape":"read_registers_response","registers":[10]}',
                diagnostics_json="[]",
            )
        )
        transaction = repo.insert_transaction(
            TransactionRecord(
                id=0,
                session_id=session_id,
                slave_address=17,
                function_code=3,
                request_frame_id=None,
                response_frame_id=response.id,
                status="confirmed",
                confidence="confirmed",
                table_name="holding_registers",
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
            VALUES (?, ?, 17, 'holding_registers', 107, 10, 16, 'confirmed', ?, ?)
            """,
            (session_id, transaction.id, response.id, "2026-06-03T00:00:00.250Z"),
        )
        other_project_id = conn.execute(
            """
            INSERT INTO projects(name, created_at, updated_at)
            VALUES ('Other plant', '2026-06-03T01:00:00.000Z', '2026-06-03T01:00:00.000Z')
            """
        ).lastrowid

        assert (
            project_id,
            export_raw_frame_events_jsonl(
                repo,
                project_id=other_project_id,
                session_id=session_id,
            ),
            export_decoded_frame_events_jsonl(
                repo,
                project_id=other_project_id,
                session_id=session_id,
            ),
            export_transaction_events_jsonl(
                repo,
                project_id=other_project_id,
                session_id=session_id,
            ),
            export_map_update_events_jsonl(
                conn,
                project_id=other_project_id,
                session_id=session_id,
            ),
        ) == (1, "", "", "", "")
    finally:
        conn.close()


def test_each_jsonl_line_is_valid_json_object():
    conn, project_id, session_id = _migrated_connection_with_session()
    try:
        repo = SessionRepository(conn)
        _insert_request_response_frames(repo, session_id)

        output = export_raw_frame_events_jsonl(
            repo,
            project_id=project_id,
            session_id=session_id,
        )

        assert all(isinstance(json.loads(line), dict) for line in output.splitlines())
    finally:
        conn.close()


def test_jsonl_log_export_imports_only_json_dataclasses_sqlite_and_storage():
    tree = ast.parse(inspect.getsource(jsonl_logs))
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

    assert imported_modules <= {
        "__future__",
        "dataclasses",
        "json",
        "sqlite3",
        "modbus_live_scan.storage.session_repository",
    }


def _insert_request_response_frames(
    repo: SessionRepository,
    session_id: int,
):
    request = repo.insert_raw_frame_event(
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
    response = repo.insert_raw_frame_event(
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
    return request, response


def _migrated_connection_with_session() -> tuple[sqlite3.Connection, int, int]:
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
    conn.commit()
    return conn, project_id, session_id
