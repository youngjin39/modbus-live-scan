"""U6-U9: durable cell health through the live receive pipeline."""

from dataclasses import replace

import pytest

from modbus_live_scan.capture.live_capture import LiveCaptureService
from modbus_live_scan.domain.map import MapCellStatus, MapTable
from modbus_live_scan.storage.map_snapshot import load_project_slave_maps
from modbus_live_scan.ui.map_table_model import (
    MapTableColumn,
    MapTableModel,
    ModelRoles,
    ObservedSlavesModel,
)
from tests.integration.test_live_capture_field_defects import (
    _capture,
    _FakeSerial,
    _frame,
    _ManualClock,
    _migrated_connection,
    _timestamp,
)


def _cell(slave_map):
    return slave_map.get_cell(MapTable.HOLDING_REGISTERS, 107)


def _assert_health(slave_map, status, reason, slave_status):
    cell = _cell(slave_map)
    assert (cell.status, cell.error_reason) == (status, reason)
    slaves = ObservedSlavesModel((slave_map,))
    assert slaves.data(slaves.index(0, 0), ModelRoles.StatusRole) == slave_status
    model = MapTableModel(slave_map, MapTable.HOLDING_REGISTERS)
    expected = f"error ({reason})" if reason else status.value
    assert model.index(0, MapTableColumn.STATUS).data() == expected


@pytest.mark.parametrize("row", ["U6", "U7", "U8", "U9"])
def test_cell_health_scenario(row):
    conn, project_id, profile_id = _migrated_connection()
    try:
        _capture(conn, project_id, profile_id,
                 [_frame("1103006B0001"), _frame("1103020102")])
        original = _cell(load_project_slave_maps(conn, project_id=project_id)[0])
        reads = [_frame("1103006B0002"), b""]
        ticks = [0.0, 0.05, 0.08, 0.10]
        if row != "U8":
            ticks = [0.0, 0.05, 0.40, 0.45]
        if row == "U9":
            reads = [_frame("1103006B0001"), _frame("118302"), b""]
            ticks = [0.0, 0.05, 0.10, 0.15, 0.20]
        service = LiveCaptureService(
            database=conn, project_id=project_id, serial_profile_id=profile_id,
            serial=_FakeSerial(reads), clock=_ManualClock(ticks),
            timestamp_formatter=_timestamp, transaction_timeout_seconds=0.2,
        )
        service.start()
        during = service.process_available()
        result = service.stop()
        conn.commit()
        current = _cell(result.slave_maps[17])
        if row == "U8":
            assert current == original
            assert result.slave_maps[17] == during.slave_maps[17]
            assert tuple(tx.status for tx in result.transactions) == ("timeout",)
            return
        if row in {"U6", "U7"}:
            assert current.status == MapCellStatus.ERROR
            assert current.error_reason == "timeout"
            assert replace(current, status=original.status, error_reason=None) == original
            empty = result.slave_maps[17].get_cell(MapTable.HOLDING_REGISTERS, 108)
            assert empty.raw_value is None and empty.status == MapCellStatus.REQUESTED
            _assert_health(result.slave_maps[17], MapCellStatus.ERROR, "timeout", "timeout")
        if row == "U7":
            result = _capture(conn, project_id, profile_id,
                              [_frame("1103006B0001"), _frame("1103020203")])
            assert _cell(result.slave_maps[17]).raw_value.value == 0x0203
            expected = (MapCellStatus.OBSERVED, None, "active")
        elif row == "U9":
            assert current.raw_value == original.raw_value
            expected = (MapCellStatus.ERROR, "exception", "exception")
        else:
            expected = (MapCellStatus.ERROR, "timeout", "timeout")
        _assert_health(result.slave_maps[17], *expected)
        restored = load_project_slave_maps(conn, project_id=project_id)[0]
        _assert_health(restored, *expected)
        assert _cell(restored).raw_value == _cell(result.slave_maps[17]).raw_value
        assert _cell(restored).last_seen_at == _cell(result.slave_maps[17]).last_seen_at
        assert _cell(restored).last_source_frame_id == current.last_source_frame_id or row == "U7"
    finally:
        conn.close()
