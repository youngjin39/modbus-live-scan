from __future__ import annotations

import sqlite3
from pathlib import Path

LATEST_SCHEMA_VERSION = 2

_MIGRATION_FILES = {
    1: "001_initial.sql",
    2: "002_response_timeout_and_cell_status.sql",
}


class MigrationError(RuntimeError):
    """Raised when a project database cannot be migrated safely."""


def schema_version(conn: sqlite3.Connection) -> int:
    if not _table_exists(conn, "schema_version"):
        return 0

    rows = conn.execute("SELECT version FROM schema_version").fetchall()
    if not rows:
        return 0

    return max(_parse_schema_version(row[0]) for row in rows)


def migrate_database(database: str | Path | sqlite3.Connection) -> int:
    if isinstance(database, sqlite3.Connection):
        return _migrate_connection(database)

    conn = sqlite3.connect(Path(database))
    try:
        return _migrate_connection(conn)
    finally:
        conn.close()


def _migrate_connection(conn: sqlite3.Connection) -> int:
    conn.execute("PRAGMA foreign_keys = ON")

    current_version = schema_version(conn)
    if current_version > LATEST_SCHEMA_VERSION:
        raise MigrationError(
            "database has newer schema version "
            f"{current_version}; latest supported is {LATEST_SCHEMA_VERSION}"
        )

    for version in range(current_version + 1, LATEST_SCHEMA_VERSION + 1):
        _apply_migration(conn, version)

        applied_version = schema_version(conn)
        if applied_version != version:
            raise MigrationError(
                f"migration {version} completed with schema version {applied_version}"
            )

    return schema_version(conn)


def _apply_migration(conn: sqlite3.Connection, version: int) -> None:
    script = _read_migration(version)
    try:
        conn.executescript(f"BEGIN;\n{script}\nCOMMIT;")
    except sqlite3.Error as exc:
        conn.rollback()
        raise MigrationError(f"migration {version} failed: {exc}") from exc


def _read_migration(version: int) -> str:
    try:
        filename = _MIGRATION_FILES[version]
    except KeyError as exc:
        raise MigrationError(f"missing migration file for schema version {version}") from exc

    path = Path(__file__).with_name("migrations") / filename
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise MigrationError(f"could not read migration {version} from {path}") from exc


def _parse_schema_version(value: object) -> int:
    if isinstance(value, float) and not value.is_integer():
        raise MigrationError(f"invalid schema version {value!r} in schema_version")

    try:
        version = int(value)
    except (TypeError, ValueError) as exc:
        raise MigrationError(f"invalid schema version {value!r} in schema_version") from exc

    if version < 0:
        raise MigrationError(f"invalid schema version {version} in schema_version")
    return version


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None
