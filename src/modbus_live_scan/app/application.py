"""Project lifecycle services for the desktop app shell."""

from __future__ import annotations

import errno
import os
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from modbus_live_scan.storage import migration

RX_ONLY_TEXT = "RX-only"
DEFAULT_SERIAL_PROFILE_NAME = "Default 9600 8E1"
_PROJECT_TABLES = frozenset({"schema_version", "projects", "capture_sessions", "map_cells"})


class ProjectDatabaseError(RuntimeError):
    """Raised when a project database path cannot be opened."""


class _ProjectInUseError(ProjectDatabaseError):
    """A different controller holds the project's operating-system lock."""


class _ProjectLock:
    def __init__(self, database_path: Path) -> None:
        self._file = Path(f"{database_path}.lock").open("a+b")
        try:
            if os.name == "nt":
                import msvcrt

                self._file.seek(0)
                msvcrt.locking(self._file.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._file.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            self._file.close()
            if exc.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                raise _ProjectInUseError(
                    f"Project is open in another Modbus Live Scan window: {database_path}"
                ) from exc
            raise

    def close(self) -> None:
        if self._file.closed:
            return
        try:
            self._file.seek(0)
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(self._file.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                fcntl.flock(self._file.fileno(), fcntl.LOCK_UN)
        finally:
            # Keep the file: unlinking it could let another opener lock a different inode.
            self._file.close()


@dataclass(frozen=True, slots=True)
class ProjectWorkspaceState:
    project_path: Path | None
    project_id: int | None
    project_name: str
    schema_version: int | None
    diagnostic: str = ""
    capture_controls_available: bool = False
    rx_only_text: str = RX_ONLY_TEXT

    @property
    def is_project_open(self) -> bool:
        return self.project_path is not None and self.project_id is not None


class ProjectController:
    def __init__(self, clock: Callable[[], str] | None = None) -> None:
        self._clock = clock or _utc_timestamp
        self._state = closed_project_state()
        self._project_lock: _ProjectLock | None = None

    @property
    def state(self) -> ProjectWorkspaceState:
        return self._state

    def create_project(
        self,
        database_path: str | Path,
        *,
        project_name: str | None = None,
    ) -> ProjectWorkspaceState:
        return self._open_database(Path(database_path), project_name=project_name, create=True)

    def open_project(self, database_path: str | Path) -> ProjectWorkspaceState:
        return self._open_database(Path(database_path), project_name=None, create=False)

    def close_project(self) -> ProjectWorkspaceState:
        if self._project_lock is not None:
            self._project_lock.close()
            self._project_lock = None
        self._state = closed_project_state()
        return self._state

    def _open_database(
        self,
        database_path: Path,
        *,
        project_name: str | None,
        create: bool,
    ) -> ProjectWorkspaceState:
        if (
            not create
            and self._state.project_path is not None
            and self._state.project_path.resolve() == database_path.resolve()
        ):
            return self._state
        self.close_project()
        project_lock = None
        try:
            if not create and not database_path.exists():
                raise ProjectDatabaseError(f"database path does not exist: {database_path}")
            _require_project_database_target(database_path, create=create)

            project_lock = _ProjectLock(database_path)
            # Recheck after acquiring the lock: another process may have created
            # the database between the initial read-only guard and acquisition.
            _require_project_database_target(database_path, create=create)

            schema_version = migration.migrate_database(database_path)
            project_id, resolved_project_name = self._ensure_project_workspace(
                database_path,
                project_name=project_name,
            )
        except _ProjectInUseError as exc:
            self._state = closed_project_state(diagnostic=str(exc))
            return self._state
        except (OSError, ProjectDatabaseError, sqlite3.Error, migration.MigrationError) as exc:
            if project_lock is not None:
                project_lock.close()
            self._state = closed_project_state(
                diagnostic=f"Could not open project database: {exc}"
            )
            return self._state

        self._project_lock = project_lock
        self._state = ProjectWorkspaceState(
            project_path=database_path,
            project_id=project_id,
            project_name=resolved_project_name,
            schema_version=schema_version,
            capture_controls_available=True,
        )
        return self._state

    def _ensure_project_workspace(
        self,
        database_path: Path,
        *,
        project_name: str | None,
    ) -> tuple[int, str]:
        with sqlite3.connect(database_path) as conn:
            conn.execute("PRAGMA foreign_keys = ON")
            project_id, resolved_project_name = self._ensure_project(
                conn,
                database_path,
                project_name,
            )
            _ensure_default_serial_profile(conn)
            _close_interrupted_sessions(conn)
            conn.commit()
            return project_id, resolved_project_name

    def _ensure_project(
        self,
        conn: sqlite3.Connection,
        database_path: Path,
        project_name: str | None,
    ) -> tuple[int, str]:
        row = conn.execute(
            "SELECT id, name FROM projects ORDER BY id LIMIT 1"
        ).fetchone()
        if row is not None:
            return int(row[0]), str(row[1])

        timestamp = self._clock()
        resolved_project_name = project_name or database_path.stem
        cursor = conn.execute(
            """
            INSERT INTO projects(name, created_at, updated_at)
            VALUES (?, ?, ?)
            """,
            (resolved_project_name, timestamp, timestamp),
        )
        return int(cursor.lastrowid), resolved_project_name


def closed_project_state(diagnostic: str = "") -> ProjectWorkspaceState:
    return ProjectWorkspaceState(
        project_path=None,
        project_id=None,
        project_name="",
        schema_version=None,
        diagnostic=diagnostic,
        capture_controls_available=False,
    )


def _require_project_database_target(database_path: Path, *, create: bool) -> None:
    """Refuse paths whose existing contents are not ours to migrate."""
    if create and (not database_path.exists() or database_path.stat().st_size == 0):
        return
    if _is_project_database(database_path):
        if create:
            raise ProjectDatabaseError(
                f"project database already exists: {database_path}; use Open Project"
            )
        return
    raise ProjectDatabaseError(f"not a Modbus Live Scan project database: {database_path}")


def _is_project_database(database_path: Path) -> bool:
    if database_path.stat().st_size == 0:
        return False
    conn = sqlite3.connect(str(database_path))
    try:
        conn.execute("PRAGMA query_only = ON")
        tables = {
            str(row[0])
            for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        if not _PROJECT_TABLES <= tables:
            return False
        return migration.schema_version(conn) >= 1
    except sqlite3.DatabaseError:
        return False
    finally:
        conn.close()


def _close_interrupted_sessions(conn: sqlite3.Connection) -> None:
    """Close sessions a crash left open so their evidence can be inspected."""
    conn.execute(
        """
        UPDATE capture_sessions
        SET status = 'interrupted',
            ended_at = COALESCE(
                (
                    SELECT MAX(frame_events.timestamp_end)
                    FROM frame_events
                    WHERE frame_events.session_id = capture_sessions.id
                ),
                started_at
            )
        WHERE ended_at IS NULL
        """
    )


def _ensure_default_serial_profile(conn: sqlite3.Connection) -> None:
    row = conn.execute(
        """
        SELECT id
        FROM serial_profiles
        WHERE baud_rate = 9600
          AND data_bits = 8
          AND parity = 'E'
          AND stop_bits = 1
          AND is_default = 1
        ORDER BY id
        LIMIT 1
        """
    ).fetchone()
    if row is not None:
        return

    conn.execute(
        """
        INSERT INTO serial_profiles(
            name,
            baud_rate,
            data_bits,
            parity,
            stop_bits,
            is_default
        )
        VALUES (?, 9600, 8, 'E', 1, 1)
        """,
        (DEFAULT_SERIAL_PROFILE_NAME,),
    )


def _utc_timestamp() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


__all__ = [
    "ProjectController",
    "ProjectDatabaseError",
    "ProjectWorkspaceState",
    "RX_ONLY_TEXT",
    "closed_project_state",
]
