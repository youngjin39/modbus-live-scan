import ast
import inspect
import sqlite3

import pytest

from modbus_live_scan.storage import migration
from modbus_live_scan.storage.migration import (
    LATEST_SCHEMA_VERSION,
    MigrationError,
    migrate_database,
    schema_version,
)

EXPECTED_TABLES = {
    "schema_version",
    "projects",
    "serial_profiles",
    "capture_sessions",
    "frame_events",
    "decoded_frames",
    "transactions",
    "slave_maps",
    "map_cells",
    "format_rules",
    "bit_labels",
    "annotations",
    "map_updates",
}

EXPECTED_INDEXES = {
    "idx_frame_events_session_timestamp": ("session_id", "timestamp_start"),
    "idx_decoded_frames_frame": ("frame_id",),
    "idx_transactions_session_slave_function": (
        "session_id",
        "slave_address",
        "function_code",
    ),
    "idx_slave_maps_project_slave": ("project_id", "slave_address"),
    "idx_map_cells_map_table_address": ("slave_map_id", "table_name", "address"),
    "idx_map_updates_session_transaction": ("session_id", "transaction_id"),
}


def table_names(conn: sqlite3.Connection) -> set[str]:
    rows = conn.execute(
        "select name from sqlite_master where type = 'table' order by name"
    ).fetchall()
    return {row[0] for row in rows}


def schema_snapshot(conn: sqlite3.Connection) -> tuple[tuple[str, str, str], ...]:
    return tuple(
        conn.execute(
            """
            select type, name, sql
            from sqlite_master
            where type in ('table', 'index')
              and name not like 'sqlite_autoindex_%'
            order by type, name
            """
        ).fetchall()
    )


def index_columns(conn: sqlite3.Connection, index_name: str) -> tuple[str, ...]:
    return tuple(row[2] for row in conn.execute(f"pragma index_info({index_name})"))


def column_type(conn: sqlite3.Connection, table_name: str, column_name: str) -> str:
    columns = {
        row[1]: row[2]
        for row in conn.execute(f"pragma table_info({table_name})").fetchall()
    }
    return columns[column_name]


def test_migrate_database_path_creates_initial_schema(tmp_path):
    db_path = tmp_path / "project.sqlite"

    assert migrate_database(db_path) == LATEST_SCHEMA_VERSION

    with sqlite3.connect(db_path) as conn:
        assert (
            schema_version(conn),
            table_names(conn),
            column_type(conn, "frame_events", "raw_hex"),
            column_type(conn, "map_cells", "raw_value"),
        ) == (
            LATEST_SCHEMA_VERSION,
            EXPECTED_TABLES,
            "TEXT",
            "INTEGER",
        )


def test_migrate_database_connection_creates_useful_indexes():
    conn = sqlite3.connect(":memory:")
    try:
        migrate_database(conn)

        assert {
            index_name: index_columns(conn, index_name)
            for index_name in EXPECTED_INDEXES
        } == EXPECTED_INDEXES
    finally:
        conn.close()


def test_migrate_database_is_idempotent_without_schema_drift(tmp_path):
    db_path = tmp_path / "project.sqlite"
    migrate_database(db_path)

    with sqlite3.connect(db_path) as conn:
        first_snapshot = schema_snapshot(conn)

    migrate_database(db_path)

    with sqlite3.connect(db_path) as conn:
        assert (
            schema_version(conn),
            conn.execute("select count(*) from schema_version").fetchone()[0],
            schema_snapshot(conn),
        ) == (LATEST_SCHEMA_VERSION, LATEST_SCHEMA_VERSION, first_snapshot)


def test_migrate_database_rejects_future_schema_version():
    conn = sqlite3.connect(":memory:")
    try:
        conn.executescript(
            """
            create table schema_version (
                version integer primary key,
                applied_at text not null
            );
            insert into schema_version(version, applied_at)
            values (3, '2026-06-03T00:00:00Z');
            """
        )

        with pytest.raises(MigrationError, match="newer schema version"):
            migrate_database(conn)

        assert schema_version(conn) == 3
    finally:
        conn.close()


@pytest.mark.parametrize("invalid_version", [-1, 1.5, "not-an-integer"])
def test_migrate_database_rejects_invalid_existing_schema_version(invalid_version):
    conn = sqlite3.connect(":memory:")
    try:
        conn.execute(
            """
            create table schema_version (
                version,
                applied_at text not null
            )
            """
        )
        conn.execute(
            "insert into schema_version(version, applied_at) values (?, ?)",
            (invalid_version, "2026-06-03T00:00:00Z"),
        )

        with pytest.raises(MigrationError, match="invalid schema version"):
            migrate_database(conn)
    finally:
        conn.close()


def test_storage_migration_imports_only_storage_safe_dependencies():
    tree = ast.parse(inspect.getsource(migration))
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

    assert (
        imported_modules.isdisjoint({"PySide6", "serial"})
        and not any(module.startswith("modbus_live_scan.protocol") for module in imported_modules)
        and not any(module.startswith("modbus_live_scan.domain") for module in imported_modules)
    )
