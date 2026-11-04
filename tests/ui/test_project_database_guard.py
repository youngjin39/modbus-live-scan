import sqlite3

from modbus_live_scan.app.application import ProjectController
from modbus_live_scan.storage.migration import LATEST_SCHEMA_VERSION, schema_version

_CLOCK = "2026-11-04T00:00:00.000Z"


def _foreign_database(path):
    with sqlite3.connect(path) as conn:
        conn.execute("CREATE TABLE projects (id INTEGER PRIMARY KEY, title TEXT, owner TEXT)")
        conn.execute("INSERT INTO projects(title, owner) VALUES ('Budget', 'finance')")
        conn.commit()
    conn.close()


def _schema_snapshot(path):
    conn = sqlite3.connect(path)
    try:
        return (
            conn.execute("SELECT name, sql FROM sqlite_master ORDER BY name").fetchall(),
            conn.execute("SELECT * FROM projects").fetchall(),
        )
    finally:
        conn.close()


def test_open_project_refuses_foreign_sqlite_database_without_mutating_it(tmp_path):
    db_path = tmp_path / "accounting.db"
    _foreign_database(db_path)
    before = _schema_snapshot(db_path)

    state = ProjectController(clock=lambda: _CLOCK).open_project(db_path)

    assert (
        state.is_project_open,
        state.capture_controls_available,
        "not a modbus live scan project" in state.diagnostic.lower(),
        _schema_snapshot(db_path),
    ) == (False, False, True, before)


def test_new_project_refuses_existing_foreign_sqlite_database(tmp_path):
    db_path = tmp_path / "accounting.db"
    _foreign_database(db_path)
    before = _schema_snapshot(db_path)

    state = ProjectController(clock=lambda: _CLOCK).create_project(db_path)

    assert (state.is_project_open, _schema_snapshot(db_path)) == (False, before)


def test_new_project_refuses_existing_project_database_and_points_to_open(tmp_path):
    db_path = tmp_path / "line_a.sqlite"
    ProjectController(clock=lambda: _CLOCK).create_project(db_path, project_name="Line A")
    before = _schema_snapshot(db_path)

    state = ProjectController(clock=lambda: _CLOCK).create_project(
        db_path,
        project_name="Line B",
    )

    assert (
        state.is_project_open,
        "already exists" in state.diagnostic.lower(),
        "open project" in state.diagnostic.lower(),
        _schema_snapshot(db_path),
    ) == (False, True, True, before)


def test_new_project_accepts_existing_empty_file_chosen_in_save_dialog(tmp_path):
    db_path = tmp_path / "placeholder.sqlite"
    db_path.write_bytes(b"")

    state = ProjectController(clock=lambda: _CLOCK).create_project(db_path)

    conn = sqlite3.connect(db_path)
    try:
        version = schema_version(conn)
    finally:
        conn.close()
    assert (state.is_project_open, version) == (True, LATEST_SCHEMA_VERSION)


def test_open_project_closes_sessions_left_capturing_by_a_crash(tmp_path):
    db_path = tmp_path / "crashed.sqlite"
    state = ProjectController(clock=lambda: _CLOCK).create_project(db_path)
    with sqlite3.connect(db_path) as conn:
        session_id = conn.execute(
            """
            INSERT INTO capture_sessions(project_id, started_at, status)
            VALUES (?, '2026-11-04T01:00:00.000000Z', 'capturing')
            """,
            (state.project_id,),
        ).lastrowid
        conn.execute(
            """
            INSERT INTO frame_events(
                session_id, timestamp_start, timestamp_end, raw_hex, length,
                timing_status, crc_status
            )
            VALUES (?, '2026-11-04T01:00:01.000000Z', '2026-11-04T01:00:01.010000Z',
                    '01', 1, 'complete', 'too_short')
            """,
            (session_id,),
        )
        conn.commit()
    conn.close()

    ProjectController(clock=lambda: _CLOCK).open_project(db_path)

    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            "SELECT status, ended_at FROM capture_sessions WHERE id = ?",
            (session_id,),
        ).fetchone()
    finally:
        conn.close()
    assert row == ("interrupted", "2026-11-04T01:00:01.010000Z")
