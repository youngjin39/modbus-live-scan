import ast
import inspect
import sqlite3

from modbus_live_scan.domain.format_rules import DisplayMode
from modbus_live_scan.domain.map import MapConfidence, MapTable
from modbus_live_scan.storage import map_repository
from modbus_live_scan.storage.map_repository import (
    AnnotationRecord,
    BitLabelRecord,
    FormatRuleRecord,
    MapCellRecord,
    MapRepository,
)
from modbus_live_scan.storage.migration import migrate_database


def test_slave_map_and_cell_upsert_preserve_raw_display_and_source_evidence():
    conn, project_id, source_frame_id = _migrated_connection_with_frame()
    try:
        repo = MapRepository(conn)
        rule = repo.create_format_rule(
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
                unit="V",
            )
        )
        slave_map = repo.create_slave_map(
            project_id=project_id,
            slave_address=0x11,
            created_at="2026-06-03T00:00:00.000Z",
            updated_at="2026-06-03T00:00:00.000Z",
        )

        inserted = repo.upsert_map_cell(
            MapCellRecord(
                id=0,
                slave_map_id=slave_map.id,
                table_name=MapTable.HOLDING_REGISTERS.value,
                address=0x006B,
                raw_value=0x1234,
                value_width_bits=16,
                confidence=MapConfidence.CONFIRMED.value,
                source_frame_id=source_frame_id,
                last_seen="2026-06-03T00:00:00.250Z",
                format_rule_id=rule.id,
            )
        )
        updated = repo.upsert_map_cell(
            MapCellRecord(
                id=inserted.id,
                slave_map_id=slave_map.id,
                table_name=MapTable.HOLDING_REGISTERS.value,
                address=0x006B,
                raw_value=0x1235,
                value_width_bits=16,
                confidence=MapConfidence.INFERRED.value,
                source_frame_id=source_frame_id,
                last_seen="2026-06-03T00:00:01.250Z",
                format_rule_id=None,
            )
        )

        assert (
            repo.get_slave_map(project_id=project_id, slave_address=0x11),
            repo.list_map_cells(
                slave_map_id=slave_map.id,
                table_name=MapTable.HOLDING_REGISTERS.value,
            ),
        ) == (
            slave_map,
            (updated,),
        )
    finally:
        conn.close()


def test_format_rules_and_bit_labels_round_trip_by_project_scope():
    conn, project_id, _source_frame_id = _migrated_connection_with_frame()
    try:
        repo = MapRepository(conn)
        rule = repo.create_format_rule(
            FormatRuleRecord(
                id=0,
                project_id=project_id,
                scope_type="table",
                scope_ref="slave=17;table=holding_registers",
                display_mode=DisplayMode.BIT_LIST.value,
                width_bits=16,
                byte_order=None,
                word_order=None,
                scale=1.0,
                offset=0.0,
                unit=None,
            )
        )
        run = repo.create_bit_label(
            BitLabelRecord(
                id=0,
                format_rule_id=rule.id,
                bit_index=0,
                label="run",
                zero_text="stopped",
                one_text="running",
            )
        )
        alarm = repo.create_bit_label(
            BitLabelRecord(
                id=0,
                format_rule_id=rule.id,
                bit_index=2,
                label="alarm",
                zero_text=None,
                one_text=None,
            )
        )

        assert (
            repo.list_format_rules(project_id),
            repo.list_bit_labels(rule.id),
        ) == (
            (rule,),
            (run, alarm),
        )
    finally:
        conn.close()


def test_annotations_upsert_by_project_target_without_touching_map_raw_values():
    conn, project_id, source_frame_id = _migrated_connection_with_frame()
    try:
        repo = MapRepository(conn)
        slave_map = repo.create_slave_map(
            project_id=project_id,
            slave_address=0x11,
            created_at="2026-06-03T00:00:00.000Z",
            updated_at="2026-06-03T00:00:00.000Z",
        )
        cell = repo.upsert_map_cell(
            MapCellRecord(
                id=0,
                slave_map_id=slave_map.id,
                table_name=MapTable.COILS.value,
                address=7,
                raw_value=1,
                value_width_bits=1,
                confidence=MapConfidence.CONFIRMED.value,
                source_frame_id=source_frame_id,
                last_seen="2026-06-03T00:00:00.250Z",
                format_rule_id=None,
            )
        )
        first = repo.upsert_annotation(
            AnnotationRecord(
                id=0,
                project_id=project_id,
                target_type="cell",
                target_ref="slave=17;table=coils;address=7",
                note="Pump run command",
                created_at="2026-06-03T00:00:01.000Z",
                updated_at="2026-06-03T00:00:01.000Z",
            )
        )
        updated = repo.upsert_annotation(
            AnnotationRecord(
                id=first.id,
                project_id=project_id,
                target_type="cell",
                target_ref="slave=17;table=coils;address=7",
                note="Pump run feedback",
                created_at="2026-06-03T00:00:02.000Z",
                updated_at="2026-06-03T00:00:02.000Z",
            )
        )

        assert (
            repo.list_annotations(
                project_id,
                target_type="cell",
                target_ref="slave=17;table=coils;address=7",
            ),
            repo.list_map_cells(slave_map.id),
        ) == (
            (
                AnnotationRecord(
                    id=first.id,
                    project_id=project_id,
                    target_type="cell",
                    target_ref="slave=17;table=coils;address=7",
                    note=updated.note,
                    created_at=first.created_at,
                    updated_at=updated.updated_at,
                ),
            ),
            (cell,),
        )
    finally:
        conn.close()


def test_default_serial_profile_is_idempotent_and_exact_9600_8e1():
    conn = sqlite3.connect(":memory:")
    try:
        migrate_database(conn)
        repo = MapRepository(conn)

        first = repo.ensure_default_serial_profile()
        second = repo.ensure_default_serial_profile()

        assert (
            first,
            second,
            repo.get_default_serial_profile(),
        ) == (
            second,
            second,
            second,
        )
        assert (
            second.baud_rate,
            second.data_bits,
            second.parity,
            second.stop_bits,
            second.is_default,
        ) == (9600, 8, "E", 1.0, 1)
    finally:
        conn.close()


def test_owned_database_writes_are_committed(tmp_path):
    db_path = tmp_path / "project.sqlite"
    migrate_database(db_path)
    project_id = _seed_project(db_path)

    with MapRepository(db_path) as repo:
        created = repo.create_slave_map(
            project_id=project_id,
            slave_address=0x11,
            created_at="2026-06-03T00:00:00.000Z",
            updated_at="2026-06-03T00:00:00.000Z",
        )

    with sqlite3.connect(db_path) as conn:
        assert conn.execute("select id from slave_maps").fetchone()[0] == created.id


def test_caller_owned_connection_writes_are_not_committed_unexpectedly(tmp_path):
    db_path = tmp_path / "project.sqlite"
    migrate_database(db_path)
    project_id = _seed_project(db_path)
    conn = sqlite3.connect(db_path)
    try:
        repo = MapRepository(conn)

        repo.create_slave_map(
            project_id=project_id,
            slave_address=0x11,
            created_at="2026-06-03T00:00:00.000Z",
            updated_at="2026-06-03T00:00:00.000Z",
        )

        with sqlite3.connect(db_path) as outside:
            assert (
                conn.in_transaction,
                outside.execute("select count(*) from slave_maps").fetchone()[0],
            ) == (True, 0)
    finally:
        conn.close()


def test_map_repository_imports_only_storage_safe_dependencies():
    tree = ast.parse(inspect.getsource(map_repository))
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
        "pathlib",
        "sqlite3",
        "modbus_live_scan.storage",
    }


def _migrated_connection_with_frame() -> tuple[sqlite3.Connection, int, int]:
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
    session_id = conn.execute(
        """
        insert into capture_sessions(project_id, serial_profile_id, started_at, ended_at, status)
        values (?, ?, '2026-06-03T00:00:00.000Z', null, 'capturing')
        """,
        (project_id, profile_id),
    ).lastrowid
    source_frame_id = conn.execute(
        """
        insert into frame_events(
            session_id,
            timestamp_start,
            timestamp_end,
            raw_hex,
            length,
            timing_status,
            crc_status
        )
        values (
            ?,
            '2026-06-03T00:00:00.100Z',
            '2026-06-03T00:00:00.110Z',
            '1103006B0002C69B',
            8,
            'complete',
            'valid'
        )
        """,
        (session_id,),
    ).lastrowid
    conn.commit()
    return conn, project_id, source_frame_id


def _seed_project(db_path) -> int:
    with sqlite3.connect(db_path) as conn:
        return conn.execute(
            """
            insert into projects(name, created_at, updated_at)
            values ('Plant checkout', '2026-06-03T00:00:00.000Z', '2026-06-03T00:00:00.000Z')
            """
        ).lastrowid
