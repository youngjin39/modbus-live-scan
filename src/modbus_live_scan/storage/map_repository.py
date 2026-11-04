"""SQLite repositories for observed maps, annotations, and project settings."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from pathlib import Path

from modbus_live_scan.storage import migration

DEFAULT_SERIAL_PROFILE_NAME = "Default 9600 8E1"


class MapRepositoryError(RuntimeError):
    """Raised when map or settings state cannot be persisted safely."""


@dataclass(frozen=True, slots=True)
class SlaveMapRecord:
    id: int
    project_id: int
    slave_address: int
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class MapCellRecord:
    id: int
    slave_map_id: int
    table_name: str
    address: int
    raw_value: int | None
    value_width_bits: int
    confidence: str
    source_frame_id: int | None
    last_seen: str
    format_rule_id: int | None = None
    status: str | None = None
    error_reason: str | None = None


@dataclass(frozen=True, slots=True)
class FormatRuleRecord:
    id: int
    project_id: int
    scope_type: str
    scope_ref: str
    display_mode: str
    width_bits: int | None
    byte_order: str | None
    word_order: str | None
    scale: float | None
    offset: float | None
    unit: str | None


@dataclass(frozen=True, slots=True)
class BitLabelRecord:
    id: int
    format_rule_id: int
    bit_index: int
    label: str
    zero_text: str | None
    one_text: str | None


@dataclass(frozen=True, slots=True)
class AnnotationRecord:
    id: int
    project_id: int
    target_type: str
    target_ref: str
    note: str
    created_at: str
    updated_at: str


@dataclass(frozen=True, slots=True)
class SerialProfileRecord:
    id: int
    name: str
    baud_rate: int
    data_bits: int
    parity: str
    stop_bits: float
    is_default: int
    response_timeout_ms: int = 1000


class MapRepository:
    def __init__(self, database: str | Path | sqlite3.Connection) -> None:
        self._owns_connection = not isinstance(database, sqlite3.Connection)
        if self._owns_connection:
            self._conn = sqlite3.connect(Path(database))
            migration.migrate_database(self._conn)
        else:
            self._conn = database

        self._conn.execute("PRAGMA foreign_keys = ON")
        self._require_current_schema()

    def __enter__(self) -> MapRepository:
        return self

    def __exit__(self, _exc_type, _exc, _traceback) -> None:
        self.close()

    def close(self) -> None:
        if self._owns_connection:
            self._conn.close()

    def create_slave_map(
        self,
        *,
        project_id: int,
        slave_address: int,
        created_at: str,
        updated_at: str,
    ) -> SlaveMapRecord:
        def write() -> SlaveMapRecord:
            cursor = self._conn.execute(
                """
                INSERT INTO slave_maps(project_id, slave_address, created_at, updated_at)
                VALUES (?, ?, ?, ?)
                """,
                (project_id, slave_address, created_at, updated_at),
            )
            return self._slave_map_by_id(cursor.lastrowid)

        return self._run_write(write)

    def get_slave_map(
        self,
        *,
        project_id: int,
        slave_address: int,
    ) -> SlaveMapRecord | None:
        row = self._conn.execute(
            """
            SELECT id, project_id, slave_address, created_at, updated_at
            FROM slave_maps
            WHERE project_id = ? AND slave_address = ?
            """,
            (project_id, slave_address),
        ).fetchone()
        if row is None:
            return None
        return _slave_map(row)

    def upsert_map_cell(
        self, record: MapCellRecord, *, preserve_display: bool = False,
    ) -> MapCellRecord:
        def write() -> MapCellRecord:
            self._conn.execute(
                """
                INSERT INTO map_cells(
                    slave_map_id,
                    table_name,
                    address,
                    raw_value,
                    value_width_bits,
                    last_seen,
                    source_frame_id,
                    confidence,
                    format_rule_id,
                    status,
                    error_reason
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(slave_map_id, table_name, address)
                DO UPDATE SET
                    raw_value = COALESCE(excluded.raw_value, map_cells.raw_value),
                    value_width_bits = CASE
                        WHEN excluded.raw_value IS NULL THEN map_cells.value_width_bits
                        ELSE excluded.value_width_bits
                    END,
                    last_seen = CASE
                        WHEN excluded.raw_value IS NULL
                         AND map_cells.raw_value IS NOT NULL
                         AND excluded.confidence != 'invalid'
                        THEN map_cells.last_seen
                        ELSE excluded.last_seen
                    END,
                    source_frame_id = CASE
                        WHEN excluded.raw_value IS NULL
                         AND map_cells.raw_value IS NOT NULL
                         AND excluded.confidence != 'invalid'
                        THEN map_cells.source_frame_id
                        ELSE excluded.source_frame_id
                    END,
                    confidence = CASE
                        WHEN excluded.raw_value IS NULL
                         AND map_cells.raw_value IS NOT NULL
                         AND excluded.confidence != 'invalid'
                        THEN map_cells.confidence
                        ELSE excluded.confidence
                    END,
                    format_rule_id = CASE WHEN ? THEN map_cells.format_rule_id
                        ELSE COALESCE(excluded.format_rule_id, map_cells.format_rule_id) END,
                    status = COALESCE(excluded.status, CASE
                        WHEN excluded.confidence = 'invalid' THEN 'error'
                        WHEN COALESCE(excluded.raw_value, map_cells.raw_value) IS NOT NULL
                        THEN 'observed' ELSE 'requested' END),
                    error_reason = excluded.error_reason
                """,
                (
                    record.slave_map_id,
                    record.table_name,
                    record.address,
                    record.raw_value,
                    record.value_width_bits,
                    record.last_seen,
                    record.source_frame_id,
                    record.confidence,
                    record.format_rule_id,
                    record.status,
                    record.error_reason,
                    preserve_display,
                ),
            )
            return self._map_cell_by_identity(
                slave_map_id=record.slave_map_id,
                table_name=record.table_name,
                address=record.address,
            )

        return self._run_write(write)

    def attach_cell_format_rule(
        self, *, project_id: int, slave_address: int, table_name: str,
        address: int, format_rule_id: int,
    ) -> None:
        """Change user-owned display state without writing captured evidence."""
        def write() -> None:
            cursor = self._conn.execute(
                """UPDATE map_cells SET format_rule_id = ?
                WHERE slave_map_id IN (
                    SELECT id FROM slave_maps WHERE project_id = ? AND slave_address = ?
                ) AND table_name = ? AND address = ?""",
                (format_rule_id, project_id, slave_address, table_name, address),
            )
            if cursor.rowcount != 1:
                raise MapRepositoryError("Selected map cell no longer exists")
        self._run_write(write)

    def list_map_cells(
        self,
        slave_map_id: int,
        table_name: str | None = None,
    ) -> tuple[MapCellRecord, ...]:
        if table_name is None:
            rows = self._conn.execute(
                """
                SELECT id,
                       slave_map_id,
                       table_name,
                       address,
                       raw_value,
                       value_width_bits,
                       confidence,
                       source_frame_id,
                       last_seen,
                       format_rule_id, status, error_reason
                FROM map_cells
                WHERE slave_map_id = ?
                ORDER BY table_name, address, id
                """,
                (slave_map_id,),
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT id,
                       slave_map_id,
                       table_name,
                       address,
                       raw_value,
                       value_width_bits,
                       confidence,
                       source_frame_id,
                       last_seen,
                       format_rule_id, status, error_reason
                FROM map_cells
                WHERE slave_map_id = ? AND table_name = ?
                ORDER BY address, id
                """,
                (slave_map_id, table_name),
            ).fetchall()
        return tuple(_map_cell(row) for row in rows)

    def create_format_rule(self, record: FormatRuleRecord) -> FormatRuleRecord:
        def write() -> FormatRuleRecord:
            cursor = self._conn.execute(
                """
                INSERT INTO format_rules(
                    project_id,
                    scope_type,
                    scope_ref,
                    display_mode,
                    width_bits,
                    byte_order,
                    word_order,
                    scale,
                    offset,
                    unit
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    record.project_id,
                    record.scope_type,
                    record.scope_ref,
                    record.display_mode,
                    record.width_bits,
                    record.byte_order,
                    record.word_order,
                    record.scale,
                    record.offset,
                    record.unit,
                ),
            )
            return self._format_rule_by_id(cursor.lastrowid)

        return self._run_write(write)

    def list_format_rules(
        self,
        project_id: int,
        *,
        scope_type: str | None = None,
        scope_ref: str | None = None,
    ) -> tuple[FormatRuleRecord, ...]:
        if scope_type is None and scope_ref is None:
            rows = self._conn.execute(
                """
                SELECT id,
                       project_id,
                       scope_type,
                       scope_ref,
                       display_mode,
                       width_bits,
                       byte_order,
                       word_order,
                       scale,
                       offset,
                       unit
                FROM format_rules
                WHERE project_id = ?
                ORDER BY scope_type, scope_ref, id
                """,
                (project_id,),
            ).fetchall()
        elif scope_ref is None:
            rows = self._conn.execute(
                """
                SELECT id,
                       project_id,
                       scope_type,
                       scope_ref,
                       display_mode,
                       width_bits,
                       byte_order,
                       word_order,
                       scale,
                       offset,
                       unit
                FROM format_rules
                WHERE project_id = ? AND scope_type = ?
                ORDER BY scope_ref, id
                """,
                (project_id, scope_type),
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT id,
                       project_id,
                       scope_type,
                       scope_ref,
                       display_mode,
                       width_bits,
                       byte_order,
                       word_order,
                       scale,
                       offset,
                       unit
                FROM format_rules
                WHERE project_id = ? AND scope_type = ? AND scope_ref = ?
                ORDER BY id
                """,
                (project_id, scope_type, scope_ref),
            ).fetchall()
        return tuple(_format_rule(row) for row in rows)

    def create_bit_label(self, record: BitLabelRecord) -> BitLabelRecord:
        def write() -> BitLabelRecord:
            cursor = self._conn.execute(
                """
                INSERT INTO bit_labels(
                    format_rule_id,
                    bit_index,
                    label,
                    zero_text,
                    one_text
                )
                VALUES (?, ?, ?, ?, ?)
                """,
                (
                    record.format_rule_id,
                    record.bit_index,
                    record.label,
                    record.zero_text,
                    record.one_text,
                ),
            )
            return self._bit_label_by_id(cursor.lastrowid)

        return self._run_write(write)

    def list_bit_labels(self, format_rule_id: int) -> tuple[BitLabelRecord, ...]:
        rows = self._conn.execute(
            """
            SELECT id, format_rule_id, bit_index, label, zero_text, one_text
            FROM bit_labels
            WHERE format_rule_id = ?
            ORDER BY bit_index, id
            """,
            (format_rule_id,),
        ).fetchall()
        return tuple(_bit_label(row) for row in rows)

    def upsert_annotation(self, record: AnnotationRecord) -> AnnotationRecord:
        def write() -> AnnotationRecord:
            row = self._conn.execute(
                """
                SELECT id
                FROM annotations
                WHERE project_id = ? AND target_type = ? AND target_ref = ?
                ORDER BY id
                LIMIT 1
                """,
                (record.project_id, record.target_type, record.target_ref),
            ).fetchone()
            if row is None:
                cursor = self._conn.execute(
                    """
                    INSERT INTO annotations(
                        project_id,
                        target_type,
                        target_ref,
                        note,
                        created_at,
                        updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record.project_id,
                        record.target_type,
                        record.target_ref,
                        record.note,
                        record.created_at,
                        record.updated_at,
                    ),
                )
                return self._annotation_by_id(cursor.lastrowid)

            self._conn.execute(
                """
                UPDATE annotations
                SET note = ?, updated_at = ?
                WHERE id = ?
                """,
                (record.note, record.updated_at, row[0]),
            )
            return self._annotation_by_id(row[0])

        return self._run_write(write)

    def list_annotations(
        self,
        project_id: int,
        *,
        target_type: str | None = None,
        target_ref: str | None = None,
    ) -> tuple[AnnotationRecord, ...]:
        if target_type is None and target_ref is None:
            rows = self._conn.execute(
                """
                SELECT id, project_id, target_type, target_ref, note, created_at, updated_at
                FROM annotations
                WHERE project_id = ?
                ORDER BY target_type, target_ref, id
                """,
                (project_id,),
            ).fetchall()
        elif target_ref is None:
            rows = self._conn.execute(
                """
                SELECT id, project_id, target_type, target_ref, note, created_at, updated_at
                FROM annotations
                WHERE project_id = ? AND target_type = ?
                ORDER BY target_ref, id
                """,
                (project_id, target_type),
            ).fetchall()
        else:
            rows = self._conn.execute(
                """
                SELECT id, project_id, target_type, target_ref, note, created_at, updated_at
                FROM annotations
                WHERE project_id = ? AND target_type = ? AND target_ref = ?
                ORDER BY id
                """,
                (project_id, target_type, target_ref),
            ).fetchall()
        return tuple(_annotation(row) for row in rows)

    def ensure_default_serial_profile(self) -> SerialProfileRecord:
        existing = self.get_default_serial_profile()
        if existing is not None:
            return existing

        def write() -> SerialProfileRecord:
            cursor = self._conn.execute(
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
            return self._serial_profile_by_id(cursor.lastrowid)

        return self._run_write(write)

    def ensure_serial_profile(
        self,
        *,
        name: str,
        baud_rate: int,
        data_bits: int,
        parity: str,
        stop_bits: float,
        response_timeout_ms: int = 1000,
    ) -> SerialProfileRecord:
        """Return the stored profile with these settings, adding one if needed."""
        row = self._conn.execute(
            """
            SELECT id, name, baud_rate, data_bits, parity, stop_bits, is_default,
                   response_timeout_ms
            FROM serial_profiles
            WHERE baud_rate = ? AND data_bits = ? AND parity = ? AND stop_bits = ?
              AND response_timeout_ms = ?
            ORDER BY is_default DESC, id
            LIMIT 1
            """,
            (baud_rate, data_bits, parity.upper(), float(stop_bits), response_timeout_ms),
        ).fetchone()
        if row is not None:
            return _serial_profile(row)

        def write() -> SerialProfileRecord:
            cursor = self._conn.execute(
                """
                INSERT INTO serial_profiles(
                    name,
                    baud_rate,
                    data_bits,
                    parity,
                    stop_bits,
                    is_default,
                    response_timeout_ms
                )
                VALUES (?, ?, ?, ?, ?, 0, ?)
                """,
                (name, baud_rate, data_bits, parity.upper(), float(stop_bits), response_timeout_ms),
            )
            return self._serial_profile_by_id(cursor.lastrowid)

        return self._run_write(write)

    def get_default_serial_profile(self) -> SerialProfileRecord | None:
        row = self._conn.execute(
            """
            SELECT id, name, baud_rate, data_bits, parity, stop_bits, is_default,
                   response_timeout_ms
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
        if row is None:
            return None
        return _serial_profile(row)

    def _slave_map_by_id(self, slave_map_id: int) -> SlaveMapRecord:
        row = self._conn.execute(
            """
            SELECT id, project_id, slave_address, created_at, updated_at
            FROM slave_maps
            WHERE id = ?
            """,
            (slave_map_id,),
        ).fetchone()
        if row is None:
            raise MapRepositoryError(f"slave map {slave_map_id} does not exist")
        return _slave_map(row)

    def _map_cell_by_identity(
        self,
        *,
        slave_map_id: int,
        table_name: str,
        address: int,
    ) -> MapCellRecord:
        row = self._conn.execute(
            """
            SELECT id,
                   slave_map_id,
                   table_name,
                   address,
                   raw_value,
                   value_width_bits,
                   confidence,
                   source_frame_id,
                   last_seen,
                   format_rule_id, status, error_reason
            FROM map_cells
            WHERE slave_map_id = ? AND table_name = ? AND address = ?
            """,
            (slave_map_id, table_name, address),
        ).fetchone()
        if row is None:
            raise MapRepositoryError(
                f"map cell {slave_map_id}:{table_name}:{address} does not exist"
            )
        return _map_cell(row)

    def _format_rule_by_id(self, format_rule_id: int) -> FormatRuleRecord:
        row = self._conn.execute(
            """
            SELECT id,
                   project_id,
                   scope_type,
                   scope_ref,
                   display_mode,
                   width_bits,
                   byte_order,
                   word_order,
                   scale,
                   offset,
                   unit
            FROM format_rules
            WHERE id = ?
            """,
            (format_rule_id,),
        ).fetchone()
        if row is None:
            raise MapRepositoryError(f"format rule {format_rule_id} does not exist")
        return _format_rule(row)

    def _bit_label_by_id(self, bit_label_id: int) -> BitLabelRecord:
        row = self._conn.execute(
            """
            SELECT id, format_rule_id, bit_index, label, zero_text, one_text
            FROM bit_labels
            WHERE id = ?
            """,
            (bit_label_id,),
        ).fetchone()
        if row is None:
            raise MapRepositoryError(f"bit label {bit_label_id} does not exist")
        return _bit_label(row)

    def _annotation_by_id(self, annotation_id: int) -> AnnotationRecord:
        row = self._conn.execute(
            """
            SELECT id, project_id, target_type, target_ref, note, created_at, updated_at
            FROM annotations
            WHERE id = ?
            """,
            (annotation_id,),
        ).fetchone()
        if row is None:
            raise MapRepositoryError(f"annotation {annotation_id} does not exist")
        return _annotation(row)

    def _serial_profile_by_id(self, serial_profile_id: int) -> SerialProfileRecord:
        row = self._conn.execute(
            """
            SELECT id, name, baud_rate, data_bits, parity, stop_bits, is_default,
                   response_timeout_ms
            FROM serial_profiles
            WHERE id = ?
            """,
            (serial_profile_id,),
        ).fetchone()
        if row is None:
            raise MapRepositoryError(f"serial profile {serial_profile_id} does not exist")
        return _serial_profile(row)

    def _require_current_schema(self) -> None:
        version = migration.schema_version(self._conn)
        if version != migration.LATEST_SCHEMA_VERSION:
            raise MapRepositoryError(
                f"project database schema version {version} is not supported; "
                f"expected {migration.LATEST_SCHEMA_VERSION}"
            )

    def _run_write(self, write):
        if self._owns_connection:
            self._conn.execute("BEGIN")
            try:
                result = write()
            except (MapRepositoryError, ValueError, sqlite3.Error):
                self._conn.rollback()
                raise
            self._conn.commit()
            return result

        if self._conn.in_transaction:
            self._conn.execute("SAVEPOINT map_repository_write")
            try:
                result = write()
            except (MapRepositoryError, ValueError, sqlite3.Error):
                self._conn.execute("ROLLBACK TO map_repository_write")
                self._conn.execute("RELEASE map_repository_write")
                raise
            self._conn.execute("RELEASE map_repository_write")
            return result

        self._conn.execute("BEGIN")
        try:
            return write()
        except (MapRepositoryError, ValueError, sqlite3.Error):
            self._conn.rollback()
            raise


def _slave_map(row) -> SlaveMapRecord:
    return SlaveMapRecord(
        id=row[0],
        project_id=row[1],
        slave_address=row[2],
        created_at=row[3],
        updated_at=row[4],
    )


def _map_cell(row) -> MapCellRecord:
    return MapCellRecord(
        id=row[0],
        slave_map_id=row[1],
        table_name=row[2],
        address=row[3],
        raw_value=row[4],
        value_width_bits=row[5],
        confidence=row[6],
        source_frame_id=row[7],
        last_seen=row[8],
        format_rule_id=row[9],
        status=row[10],
        error_reason=row[11],
    )


def _format_rule(row) -> FormatRuleRecord:
    return FormatRuleRecord(
        id=row[0],
        project_id=row[1],
        scope_type=row[2],
        scope_ref=row[3],
        display_mode=row[4],
        width_bits=row[5],
        byte_order=row[6],
        word_order=row[7],
        scale=row[8],
        offset=row[9],
        unit=row[10],
    )


def _bit_label(row) -> BitLabelRecord:
    return BitLabelRecord(
        id=row[0],
        format_rule_id=row[1],
        bit_index=row[2],
        label=row[3],
        zero_text=row[4],
        one_text=row[5],
    )


def _annotation(row) -> AnnotationRecord:
    return AnnotationRecord(
        id=row[0],
        project_id=row[1],
        target_type=row[2],
        target_ref=row[3],
        note=row[4],
        created_at=row[5],
        updated_at=row[6],
    )


def _serial_profile(row) -> SerialProfileRecord:
    return SerialProfileRecord(
        id=row[0],
        name=row[1],
        baud_rate=row[2],
        data_bits=row[3],
        parity=row[4],
        stop_bits=row[5],
        is_default=row[6],
        response_timeout_ms=row[7],
    )


__all__ = [
    "AnnotationRecord",
    "BitLabelRecord",
    "DEFAULT_SERIAL_PROFILE_NAME",
    "FormatRuleRecord",
    "MapCellRecord",
    "MapRepository",
    "MapRepositoryError",
    "SerialProfileRecord",
    "SlaveMapRecord",
]
