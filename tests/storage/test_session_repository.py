import ast
import inspect
import json
import sqlite3

from modbus_live_scan.storage import session_repository
from modbus_live_scan.storage.migration import migrate_database
from modbus_live_scan.storage.session_repository import (
    DecodedFrameRecord,
    RawFrameEventRecord,
    SessionRepository,
    TransactionRecord,
)


def test_capture_session_can_be_created_listed_and_closed_in_owned_database(tmp_path):
    db_path = tmp_path / "project.sqlite"
    migrate_database(db_path)
    project_id, profile_id = _seed_project(db_path)

    with SessionRepository(db_path) as repo:
        opened = repo.create_capture_session(
            project_id=project_id,
            serial_profile_id=profile_id,
            started_at="2026-06-03T00:00:00.000Z",
            status="capturing",
        )
        closed = repo.close_capture_session(
            opened.id,
            ended_at="2026-06-03T00:00:10.000Z",
            status="stopped",
        )
        listed = repo.list_capture_sessions(project_id)

    with sqlite3.connect(db_path) as conn:
        assert (
            listed,
            conn.execute(
                "select status, ended_at from capture_sessions where id = ?",
                (opened.id,),
            ).fetchone(),
        ) == (
            (
                closed,
            ),
            ("stopped", "2026-06-03T00:00:10.000Z"),
        )


def test_raw_frame_events_round_trip_in_timestamp_then_row_id_order():
    conn, project_id, profile_id = _migrated_connection()
    try:
        repo = SessionRepository(conn)
        session = repo.create_capture_session(
            project_id=project_id,
            serial_profile_id=profile_id,
            started_at="2026-06-03T00:00:00.000Z",
            status="capturing",
        )

        repo.insert_raw_frame_events(
            (
                RawFrameEventRecord(
                    id=0,
                    session_id=session.id,
                    timestamp_start="2026-06-03T00:00:02.000Z",
                    timestamp_end="2026-06-03T00:00:02.012Z",
                    raw_hex="1103006B00037687",
                    length=8,
                    timing_status="complete",
                    crc_status="valid",
                ),
                RawFrameEventRecord(
                    id=0,
                    session_id=session.id,
                    timestamp_start="2026-06-03T00:00:01.000Z",
                    timestamp_end="2026-06-03T00:00:01.010Z",
                    raw_hex="1103006B0002C69B",
                    length=8,
                    timing_status="gap_split",
                    crc_status="valid",
                ),
                RawFrameEventRecord(
                    id=0,
                    session_id=session.id,
                    timestamp_start="2026-06-03T00:00:02.000Z",
                    timestamp_end="2026-06-03T00:00:02.006Z",
                    raw_hex="110304000A010265F8",
                    length=9,
                    timing_status="complete",
                    crc_status="valid",
                ),
            )
        )

        assert tuple(frame.raw_hex for frame in repo.list_raw_frame_events(session.id)) == (
            "1103006B0002C69B",
            "1103006B00037687",
            "110304000A010265F8",
        )
    finally:
        conn.close()


def test_decoded_frames_preserve_fields_and_diagnostics_json_text_by_session():
    conn, project_id, profile_id = _migrated_connection()
    try:
        repo = SessionRepository(conn)
        session = repo.create_capture_session(
            project_id=project_id,
            serial_profile_id=profile_id,
            started_at="2026-06-03T00:00:00.000Z",
            status="capturing",
        )
        frame = repo.insert_raw_frame_event(
            RawFrameEventRecord(
                id=0,
                session_id=session.id,
                timestamp_start="2026-06-03T00:00:01.000Z",
                timestamp_end="2026-06-03T00:00:01.010Z",
                raw_hex="110304000A010265F8",
                length=9,
                timing_status="complete",
                crc_status="valid",
            )
        )

        decoded = repo.insert_decoded_frame(
            DecodedFrameRecord(
                id=0,
                frame_id=frame.id,
                slave_address=0x11,
                function_code=0x03,
                direction_inference="response",
                decode_status="malformed",
                fields_json='{"shape":"read_registers_response","registers":[10,258]}',
                diagnostics_json='["odd_register_byte_count"]',
            )
        )

        assert (
            repo.list_decoded_frames(session_id=session.id),
            json.loads(
                conn.execute(
                    "select fields_json from decoded_frames where id = ?",
                    (decoded.id,),
                ).fetchone()[0]
            ),
        ) == (
            (
                decoded,
            ),
            {
                "fields_json": '{"shape":"read_registers_response","registers":[10,258]}',
                "diagnostics_json": '["odd_register_byte_count"]',
            },
        )
    finally:
        conn.close()


def test_transactions_preserve_frame_references_status_confidence_and_range_metadata():
    conn, project_id, profile_id = _migrated_connection()
    try:
        repo = SessionRepository(conn)
        session = repo.create_capture_session(
            project_id=project_id,
            serial_profile_id=profile_id,
            started_at="2026-06-03T00:00:00.000Z",
            status="capturing",
        )
        request = repo.insert_raw_frame_event(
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
        response = repo.insert_raw_frame_event(
            RawFrameEventRecord(
                id=0,
                session_id=session.id,
                timestamp_start="2026-06-03T00:00:00.200Z",
                timestamp_end="2026-06-03T00:00:00.212Z",
                raw_hex="110304000A010265F8",
                length=9,
                timing_status="complete",
                crc_status="valid",
            )
        )

        transaction = repo.insert_transaction(
            TransactionRecord(
                id=0,
                session_id=session.id,
                slave_address=0x11,
                function_code=0x03,
                request_frame_id=request.id,
                response_frame_id=response.id,
                status="confirmed",
                confidence="confirmed",
                table_name="holding_registers",
                start_address=0x006B,
                quantity=2,
                exception_code=None,
            )
        )

        assert repo.list_transactions(session.id) == (transaction,)
    finally:
        conn.close()


def test_caller_owned_connection_writes_are_not_committed_unexpectedly(tmp_path):
    db_path = tmp_path / "project.sqlite"
    migrate_database(db_path)
    project_id, profile_id = _seed_project(db_path)
    conn = sqlite3.connect(db_path)
    try:
        repo = SessionRepository(conn)
        session = repo.create_capture_session(
            project_id=project_id,
            serial_profile_id=profile_id,
            started_at="2026-06-03T00:00:00.000Z",
            status="capturing",
        )
        conn.commit()

        repo.insert_raw_frame_event(
            RawFrameEventRecord(
                id=0,
                session_id=session.id,
                timestamp_start="2026-06-03T00:00:01.000Z",
                timestamp_end="2026-06-03T00:00:01.010Z",
                raw_hex="1103006B0002C69B",
                length=8,
                timing_status="complete",
                crc_status="valid",
            )
        )

        with sqlite3.connect(db_path) as outside:
            assert (
                conn.in_transaction,
                outside.execute("select count(*) from frame_events").fetchone()[0],
            ) == (True, 0)
    finally:
        conn.close()


def test_session_repository_imports_only_storage_safe_dependencies():
    tree = ast.parse(inspect.getsource(session_repository))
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
        "pathlib",
        "sqlite3",
        "modbus_live_scan.storage",
    }


def _migrated_connection() -> tuple[sqlite3.Connection, int, int]:
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    migrate_database(conn)
    project_id = conn.execute(
        """
        insert into projects(name, created_at, updated_at)
        values ('Plant checkout', '2026-06-03T00:00:00.000Z', '2026-06-03T00:00:00.000Z')
        """
    ).lastrowid
    profile_id = conn.execute(
        """
        insert into serial_profiles(name, baud_rate, data_bits, parity, stop_bits, is_default)
        values ('COM3 9600 8E1', 9600, 8, 'E', 1, 1)
        """
    ).lastrowid
    conn.commit()
    return conn, project_id, profile_id


def _seed_project(db_path) -> tuple[int, int]:
    with sqlite3.connect(db_path) as conn:
        project_id = conn.execute(
            """
            insert into projects(name, created_at, updated_at)
            values ('Plant checkout', '2026-06-03T00:00:00.000Z', '2026-06-03T00:00:00.000Z')
            """
        ).lastrowid
        profile_id = conn.execute(
            """
            insert into serial_profiles(name, baud_rate, data_bits, parity, stop_bits, is_default)
            values ('COM3 9600 8E1', 9600, 8, 'E', 1, 1)
            """
        ).lastrowid
    return project_id, profile_id
