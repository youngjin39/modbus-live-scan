"""U5 response timeout configuration survives storage and reaches live pairing."""

import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest

from modbus_live_scan.capture.serial_profiles import (
    DEFAULT_SERIAL_PROFILE,
    SerialProfile,
    validate_serial_profile,
)
from modbus_live_scan.storage.migration import MigrationError, migrate_database, schema_version
from modbus_live_scan.ui.capture_runner import CaptureRequest, default_capture_service


@pytest.mark.parametrize("seconds", [0.01, 0.2, 1.0, 60.0])
def test_u5_response_timeout_storage_round_trip(seconds):
    profile = replace(DEFAULT_SERIAL_PROFILE, response_timeout_seconds=seconds)
    assert validate_serial_profile(profile).is_valid
    fields = profile.to_storage_fields()
    assert fields["response_timeout_ms"] == round(seconds * 1000)
    assert SerialProfile.from_storage_fields(fields) == profile


@pytest.mark.parametrize("seconds", [0, 0.009, 60.001, float("nan"), float("inf")])
def test_u5_response_timeout_rejects_invalid_bounds(seconds):
    result = validate_serial_profile(
        replace(DEFAULT_SERIAL_PROFILE, response_timeout_seconds=seconds)
    )
    assert not result.is_valid
    assert [(item.field, item.message) for item in result.diagnostics] == [
        ("response_timeout_seconds", "response_timeout_seconds must be between 0.01 and 60.0")
    ]


def test_u5_migration_upgrades_existing_v1_profile_and_preserves_legacy_cells():
    conn = sqlite3.connect(":memory:")
    initial = Path("src/modbus_live_scan/storage/migrations/001_initial.sql")
    conn.executescript(initial.read_text(encoding="utf-8"))
    conn.execute(
        "INSERT INTO serial_profiles(name, baud_rate, data_bits, parity, stop_bits, is_default) "
        "VALUES ('existing', 9600, 8, 'E', 1, 1)"
    )
    conn.executescript(
        "INSERT INTO projects VALUES (1, 'legacy', 't', 't');"
        "INSERT INTO slave_maps VALUES (1, 1, 1, 't', 't');"
        "INSERT INTO map_cells(slave_map_id, table_name, address, raw_value, "
        "value_width_bits, last_seen, confidence) "
        "VALUES (1, 'holding_registers', 1, 42, 16, 'old', 'confirmed');"
    )
    assert schema_version(conn) == 1
    assert migrate_database(conn) == 2
    assert conn.execute("SELECT response_timeout_ms FROM serial_profiles").fetchone() == (1000,)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(map_cells)")}
    assert {"status", "error_reason"} <= columns
    assert conn.execute(
        "SELECT raw_value, last_seen, confidence, status, error_reason FROM map_cells"
    ).fetchone() == (42, "old", "confirmed", None, None)
    assert migrate_database(conn) == 2
    conn.close()


def test_u5_migration_still_refuses_newer_schema():
    conn = sqlite3.connect(":memory:")
    migrate_database(conn)
    conn.execute("INSERT INTO schema_version VALUES (3, 'future')")
    with pytest.raises(MigrationError, match="newer schema version 3"):
        migrate_database(conn)
    conn.close()


def test_u5_capture_factory_persists_distinct_timeout_and_restores_it(tmp_path):
    conn = sqlite3.connect(":memory:")
    migrate_database(conn)
    profile = replace(DEFAULT_SERIAL_PROFILE, response_timeout_seconds=0.2)
    request = CaptureRequest(tmp_path / "unused.sqlite", 1, "COM7", profile)
    service = default_capture_service(conn, request)
    assert service._transaction_timeout_seconds == 0.2
    stored = conn.execute("SELECT * FROM serial_profiles").fetchone()
    conn.row_factory = sqlite3.Row
    stored = conn.execute("SELECT * FROM serial_profiles WHERE id = ?", (stored[0],)).fetchone()
    assert SerialProfile.from_storage_fields(dict(stored)).response_timeout_seconds == 0.2
    default_capture_service(conn, replace(request, profile=DEFAULT_SERIAL_PROFILE))
    assert conn.execute("SELECT COUNT(*) FROM serial_profiles").fetchone()[0] == 2
    conn.close()
