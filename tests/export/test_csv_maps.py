import ast
import csv
import inspect
import io
import sqlite3

from modbus_live_scan.domain.format_rules import DisplayMode
from modbus_live_scan.domain.map import MapConfidence, MapTable
from modbus_live_scan.export import csv_maps
from modbus_live_scan.export.csv_maps import (
    CSV_MAP_HEADER,
    MapExportSelection,
    export_selected_maps_csv,
)
from modbus_live_scan.storage.map_repository import (
    AnnotationRecord,
    BitLabelRecord,
    FormatRuleRecord,
    MapCellRecord,
    MapRepository,
)
from modbus_live_scan.storage.migration import migrate_database


def test_export_selected_table_rows_are_ordered_and_spreadsheet_readable():
    conn, project_id, source_frame_id = _migrated_connection_with_frame()
    try:
        repo = MapRepository(conn)
        slave_map = repo.create_slave_map(
            project_id=project_id,
            slave_address=17,
            created_at="2026-06-03T00:00:00.000Z",
            updated_at="2026-06-03T00:00:00.000Z",
        )
        bit_rule = repo.create_format_rule(
            FormatRuleRecord(
                id=0,
                project_id=project_id,
                scope_type="cell",
                scope_ref="slave=17;table=holding_registers;address=107",
                display_mode=DisplayMode.BIT_LIST.value,
                width_bits=16,
                byte_order=None,
                word_order=None,
                scale=None,
                offset=None,
                unit=None,
            )
        )
        repo.create_bit_label(
            BitLabelRecord(
                id=0,
                format_rule_id=bit_rule.id,
                bit_index=0,
                label="run",
                zero_text="stopped",
                one_text="running",
            )
        )
        repo.create_bit_label(
            BitLabelRecord(
                id=0,
                format_rule_id=bit_rule.id,
                bit_index=2,
                label="fault",
                zero_text=None,
                one_text=None,
            )
        )
        hex_rule = repo.create_format_rule(
            FormatRuleRecord(
                id=0,
                project_id=project_id,
                scope_type="cell",
                scope_ref="slave=17;table=holding_registers;address=108",
                display_mode=DisplayMode.HEXADECIMAL.value,
                width_bits=16,
                byte_order="big",
                word_order=None,
                scale=None,
                offset=None,
                unit="V",
            )
        )
        repo.upsert_map_cell(
            MapCellRecord(
                id=0,
                slave_map_id=slave_map.id,
                table_name=MapTable.COILS.value,
                address=3,
                raw_value=1,
                value_width_bits=1,
                confidence=MapConfidence.CONFIRMED.value,
                source_frame_id=source_frame_id,
                last_seen="2026-06-03T00:00:00.200Z",
                format_rule_id=None,
            )
        )
        repo.upsert_map_cell(
            MapCellRecord(
                id=0,
                slave_map_id=slave_map.id,
                table_name=MapTable.HOLDING_REGISTERS.value,
                address=108,
                raw_value=0x1234,
                value_width_bits=16,
                confidence=MapConfidence.CONFIRMED.value,
                source_frame_id=source_frame_id,
                last_seen="2026-06-03T00:00:00.300Z",
                format_rule_id=hex_rule.id,
            )
        )
        repo.upsert_map_cell(
            MapCellRecord(
                id=0,
                slave_map_id=slave_map.id,
                table_name=MapTable.HOLDING_REGISTERS.value,
                address=106,
                raw_value=42,
                value_width_bits=16,
                confidence=MapConfidence.INFERRED.value,
                source_frame_id=None,
                last_seen="2026-06-03T00:00:00.100Z",
                format_rule_id=None,
            )
        )
        repo.upsert_map_cell(
            MapCellRecord(
                id=0,
                slave_map_id=slave_map.id,
                table_name=MapTable.HOLDING_REGISTERS.value,
                address=107,
                raw_value=5,
                value_width_bits=16,
                confidence=MapConfidence.CONFIRMED.value,
                source_frame_id=source_frame_id,
                last_seen="2026-06-03T00:00:00.250Z",
                format_rule_id=bit_rule.id,
            )
        )
        repo.upsert_annotation(
            AnnotationRecord(
                id=0,
                project_id=project_id,
                target_type="cell",
                target_ref="slave=17;table=holding_registers;address=107",
                note="Pump status word",
                created_at="2026-06-03T00:00:01.000Z",
                updated_at="2026-06-03T00:00:01.000Z",
            )
        )

        output = export_selected_maps_csv(
            repo,
            project_id=project_id,
            selections=(
                MapExportSelection(
                    slave_address=17,
                    table_name=MapTable.HOLDING_REGISTERS.value,
                ),
            ),
        )

        rows = list(csv.DictReader(io.StringIO(output)))
        assert (CSV_MAP_HEADER, rows) == (
            [
                "slave_address",
                "table_name",
                "address",
                "raw_value",
                "display_value",
                "display_mode",
                "bit_labels",
                "confidence",
                "source_frame_id",
                "last_seen",
                "annotation_note",
            ],
            [
                {
                    "slave_address": "17",
                    "table_name": "holding_registers",
                    "address": "106",
                    "raw_value": "42",
                    "display_value": "42",
                    "display_mode": "raw",
                    "bit_labels": "",
                    "confidence": "inferred",
                    "source_frame_id": "",
                    "last_seen": "2026-06-03T00:00:00.100Z",
                    "annotation_note": "",
                },
                {
                    "slave_address": "17",
                    "table_name": "holding_registers",
                    "address": "107",
                    "raw_value": "5",
                    "display_value": "0:run=1, 2:fault=1",
                    "display_mode": "bit_list",
                    "bit_labels": "0:run[0=stopped|1=running];2:fault",
                    "confidence": "confirmed",
                    "source_frame_id": str(source_frame_id),
                    "last_seen": "2026-06-03T00:00:00.250Z",
                    "annotation_note": "Pump status word",
                },
                {
                    "slave_address": "17",
                    "table_name": "holding_registers",
                    "address": "108",
                    "raw_value": "4660",
                    "display_value": "0x1234",
                    "display_mode": "hexadecimal",
                    "bit_labels": "",
                    "confidence": "confirmed",
                    "source_frame_id": str(source_frame_id),
                    "last_seen": "2026-06-03T00:00:00.300Z",
                    "annotation_note": "",
                },
            ],
        )
    finally:
        conn.close()


def test_export_all_selected_tables_returns_header_only_for_missing_maps():
    conn, project_id, _source_frame_id = _migrated_connection_with_frame()
    try:
        repo = MapRepository(conn)

        output = export_selected_maps_csv(
            repo,
            project_id=project_id,
            selections=(MapExportSelection(slave_address=99),),
        )

        assert output == ",".join(CSV_MAP_HEADER) + "\r\n"
    finally:
        conn.close()


def test_bit_label_meanings_are_sorted_escaped_and_preserve_missing_and_empty_text():
    labels = (
        BitLabelRecord(0, 1, 3, "plain", None, None),
        BitLabelRecord(0, 1, 1, "Fault", "Normal", "Fault"),
        BitLabelRecord(0, 1, 2, "a;:[|]=\\\n", "", None),
        BitLabelRecord(0, 1, 0, "ready", None, "yes\r"),
    )

    assert csv_maps._bit_label_text(labels) == (
        "0:ready[1=yes\\r];1:Fault[0=Normal|1=Fault];"
        "2:a\\;\\:\\[\\|\\]\\=\\\\\\n[0=];3:plain"
    )


def test_csv_map_export_imports_only_csv_domain_and_storage_boundaries():
    tree = ast.parse(inspect.getsource(csv_maps))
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
        "collections.abc",
        "csv",
        "dataclasses",
        "io",
        "modbus_live_scan.domain.format_rules",
        "modbus_live_scan.domain.map",
        "modbus_live_scan.storage.map_repository",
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
