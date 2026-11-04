import sqlite3
from dataclasses import replace

from modbus_live_scan.domain.map import MapCellStatus, MapConfidence, MapTable, RawValue
from modbus_live_scan.storage.map_repository import MapCellRecord, MapRepository
from modbus_live_scan.storage.map_snapshot import load_project_slave_maps
from modbus_live_scan.storage.migration import migrate_database


def test_timeout_status_round_trip_keeps_coalesced_value_provenance_and_clears_on_value():
    conn = sqlite3.connect(":memory:")
    try:
        migrate_database(conn)
        project_id = conn.execute(
            "INSERT INTO projects(name, created_at, updated_at) VALUES ('p', 't', 't')"
        ).lastrowid
        repo = MapRepository(conn)
        slave = repo.create_slave_map(project_id=project_id, slave_address=17,
                                      created_at="t", updated_at="t")
        original = MapCellRecord(
            id=0, slave_map_id=slave.id, table_name="holding_registers", address=107,
            raw_value=258, value_width_bits=16, confidence="confirmed",
            source_frame_id=None, last_seen="original", status="observed",
        )
        repo.upsert_map_cell(original)
        timed_out = repo.upsert_map_cell(replace(
            original, raw_value=None, last_seen="timeout", confidence="unpaired",
            status="error", error_reason="timeout",
        ))
        restored = load_project_slave_maps(conn, project_id=project_id)[0].cells[0]
        assert (timed_out.raw_value, timed_out.confidence, timed_out.last_seen) == (
            258, "confirmed", "original",
        )
        assert (restored.status, restored.error_reason, restored.raw_value.value) == (
            MapCellStatus.ERROR, "timeout", 258,
        )
        repo.upsert_map_cell(replace(original, raw_value=259, last_seen="new"))
        restored = load_project_slave_maps(conn, project_id=project_id)[0].cells[0]
        assert (restored.status, restored.error_reason, restored.raw_value.value) == (
            MapCellStatus.OBSERVED, None, 259,
        )
    finally:
        conn.close()


def test_load_project_slave_maps_rebuilds_domain_maps_from_stored_cells():
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON")
    migrate_database(conn)
    project_id = conn.execute(
        "INSERT INTO projects(name, created_at, updated_at) VALUES ('p', 't', 't')"
    ).lastrowid
    other_project_id = conn.execute(
        "INSERT INTO projects(name, created_at, updated_at) VALUES ('q', 't', 't')"
    ).lastrowid
    repo = MapRepository(conn)
    for owner, slave_address in ((project_id, 17), (project_id, 3), (other_project_id, 9)):
        slave_map = repo.create_slave_map(
            project_id=owner,
            slave_address=slave_address,
            created_at="t",
            updated_at="t",
        )
        repo.upsert_map_cell(
            MapCellRecord(
                id=0,
                slave_map_id=slave_map.id,
                table_name="holding_registers",
                address=107,
                raw_value=258 if slave_address == 17 else None,
                value_width_bits=16,
                confidence="confirmed" if slave_address == 17 else "unpaired",
                source_frame_id=None,
                last_seen="2026-11-04T00:00:01.000000Z",
            )
        )
    conn.commit()

    maps = load_project_slave_maps(conn, project_id=project_id)
    observed = maps[1].get_cell(MapTable.HOLDING_REGISTERS, 107)
    requested = maps[0].get_cell(MapTable.HOLDING_REGISTERS, 107)

    assert (
        tuple(slave_map.slave_address for slave_map in maps),
        observed.raw_value,
        observed.status,
        observed.confidence,
        observed.last_seen_at,
        requested.raw_value,
        requested.status,
        requested.confidence,
    ) == (
        (3, 17),
        RawValue(value=258, value_width=16),
        MapCellStatus.OBSERVED,
        MapConfidence.CONFIRMED,
        "2026-11-04T00:00:01.000000Z",
        None,
        MapCellStatus.REQUESTED,
        MapConfidence.UNPAIRED,
    )
